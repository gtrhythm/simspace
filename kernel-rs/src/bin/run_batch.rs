//! P11 · 运行间并行批量入口(task-28 · ADR-0051 草案)。
//!
//! 用法:
//!   run_batch --requests <file.json> [--workers N] [--out <file>]
//!   run_batch --batch <dir>           [--workers N] [--out <file>]
//!
//! `--requests` 文件 = JSON **数组**(每元素一份完整请求,与单跑格式一致);
//! `--batch` 目录 = 目录下按文件名排序的 *.json 每文件一份请求。
//! 输出 = 信封 JSON 数组(与输入等长、按输入顺序)。
//!
//! ★ 并行纪律(f-assembly-spec §13:唯一执行模型):
//! * 每个任务都是**完整的** `envelope::run_request_with` 调用(同一套函数/同一 ABI),
//!   不是任何"快速路径";
//! * 无锁(ADR-0038):每 worker 独占本地结果槽,原子计数器只领任务号;
//! * 合并按输入下标固定 ⇒ **与串行逐字节相同**(--verify-serial 实测)。

use std::time::Instant;

use simspace_kernel::json::{self, Json};
use simspace_kernel::{envelope, fixtures};

fn main() -> std::process::ExitCode {
    let mut requests_path = String::new();
    let mut batch_dir = String::new();
    let mut workers = 0usize;
    let mut out_path = String::new();
    let mut verify_serial = false;

    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--requests" => requests_path = args.next().unwrap_or_default(),
            "--batch" => batch_dir = args.next().unwrap_or_default(),
            "--workers" => workers = args.next().and_then(|v| v.parse().ok()).unwrap_or(0),
            "--out" => out_path = args.next().unwrap_or_default(),
            "--verify-serial" => verify_serial = true,
            other => {
                eprintln!("不认识的参数:{other}");
                return std::process::ExitCode::from(2);
            }
        }
    }

    // ---- 装载请求 ----
    let request_texts: Vec<(String, String)> = if !requests_path.is_empty() {
        let text = match std::fs::read_to_string(&requests_path) {
            Ok(t) => t,
            Err(e) => { eprintln!("读不到 {requests_path}:{e}"); return std::process::ExitCode::from(2); }
        };
        let arr = match json::parse(&text) {
            Ok(items) => match items.as_arr() {
                Some(a) => a.to_vec(),
                None => { eprintln!("{requests_path} 顶层不是数组"); return std::process::ExitCode::from(2); }
            },
            Ok(_) => { eprintln!("{requests_path} 顶层不是数组"); return std::process::ExitCode::from(2); }
            Err(e) => { eprintln!("{requests_path} JSON 解析失败:{e}"); return std::process::ExitCode::from(2); }
        };
        (0..arr.len()).map(|i| (format!("{requests_path}[{i}]"), json::to_string(&arr[i]))).collect()
    } else if !batch_dir.is_empty() {
        let mut paths: Vec<String> = match std::fs::read_dir(&batch_dir) {
            Ok(rd) => rd
                .filter_map(|e| e.ok())
                .map(|e| e.path())
                .filter(|p| p.extension().map(|x| x == "json").unwrap_or(false))
                .map(|p| p.to_string_lossy().to_string())
                .collect(),
            Err(e) => { eprintln!("读不到 {batch_dir}:{e}"); return std::process::ExitCode::from(2); }
        };
        paths.sort(); // 文件名序 = 确定顺序
        let mut out = Vec::new();
        for p in &paths {
            match std::fs::read_to_string(p) {
                Ok(t) => out.push((p.clone(), t)),
                Err(e) => { eprintln!("读不到 {p}:{e}"); return std::process::ExitCode::from(2); }
            }
        }
        out
    } else {
        eprintln!("缺 --requests 或 --batch");
        return std::process::ExitCode::from(2);
    };

    if request_texts.is_empty() {
        eprintln!("0 份请求"); return std::process::ExitCode::from(2);
    }
    let requests: Vec<Json> = request_texts
        .iter()
        .map(|(_, t)| json::parse(t).expect("请求 JSON 解析失败"))
        .collect();

    let registry = fixtures::make_registry();

    // ---- 并行执行 ----
    let started = Instant::now();
    let envelopes = envelope::run_requests_parallel(&requests, &registry, workers);
    let parallel_elapsed = started.elapsed();

    // ---- 可选:串行逐字节对照(验收条件③)----
    if verify_serial {
        let s_started = Instant::now();
        let serial = envelope::run_requests_serial(&requests, &registry);
        let serial_elapsed = s_started.elapsed();
        let par_text: Vec<String> = envelopes.iter().map(|e| json::to_string(&json::normalize(e))).collect();
        let ser_text: Vec<String> = serial.iter().map(|e| json::to_string(&json::normalize(e))).collect();
        let identical = par_text == ser_text;
        println!(
            "一致性:并行 vs 串行逐字节 {}",
            if identical { "相同 ✓" } else { "**不同 ✗**" }
        );
        println!("耗时:并行 {parallel_elapsed:?} · 串行 {serial_elapsed:?}");
        if !identical {
            // 找出第一处不同(诊断)
            for (i, (p, s)) in par_text.iter().zip(ser_text.iter()).enumerate() {
                if p != s {
                    eprintln!("第 {i} 份信封不同");
                    break;
                }
            }
            return std::process::ExitCode::from(1);
        }
    } else {
        println!("耗时:并行 {parallel_elapsed:?}");
    }

    println!(
        "run_batch:{} 份请求 · workers {} ⇒ {} 份信封",
        requests.len(),
        workers,
        envelopes.len()
    );

    // ---- 输出 ----
    let arr = Json::Arr(envelopes);
    let text = json::to_string_pretty_sorted(&arr) + "\n";
    if out_path.is_empty() {
        print!("{text}");
    } else {
        if let Some(parent) = std::path::Path::new(&out_path).parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        std::fs::write(&out_path, text).expect("写输出");
        println!("信封数组 ⇒ {out_path}");
    }
    std::process::ExitCode::SUCCESS
}
