//! SimSpace 内核(Rust)—— 命令行入口。
//!
//! 用法:
//!
//! ```text
//! simspace-kernel --request <file.json> --envelope [--registry <dir>]
//! ```
//!
//! 退出码就是四态:0 成立 · 1 不成立 · 2 非法定义 · 3 预算耗尽(判不了)· 4 崩溃。
//!
//! 依据:ADR-0040(内核 = Rust;扩展边界 = 稳定 C ABI)· ADR-0043(外部扩展的装载面)·
//! [`../../conformance/envelope.md`](../../conformance/envelope.md)(信封契约)。
//!
//! ⚠ 本文件是**薄壳**:只做参数解析 + 调 [`simspace_kernel::envelope::run_request`] + 退出码。

use std::process::ExitCode;

use simspace_kernel::{envelope, ext, json};

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    let mut request_path: Option<String> = None;
    let mut registry_dir: Option<String> = None;
    let mut machine_readable = false;
    let mut index = 1;
    while index < args.len() {
        match args[index].as_str() {
            "--request" => {
                index += 1;
                if index >= args.len() {
                    eprintln!("--request 需要一个文件路径");
                    return ExitCode::from(2);
                }
                request_path = Some(args[index].clone());
            }
            "--registry" => {
                index += 1;
                if index >= args.len() {
                    eprintln!("--registry 需要一个目录路径");
                    return ExitCode::from(2);
                }
                registry_dir = Some(args[index].clone());
            }
            "--envelope" => machine_readable = true,
            "--version" => {
                println!("simspace-kernel {} (abi {})", env!("CARGO_PKG_VERSION"), ext::SIMSPACE_ABI_VERSION);
                return ExitCode::SUCCESS;
            }
            "--help" | "-h" => {
                println!("用法:simspace-kernel --request <file.json> [--envelope] [--registry <目录>]");
                return ExitCode::SUCCESS;
            }
            other => {
                eprintln!("不认识的参数:{}", other);
                return ExitCode::from(2);
            }
        }
        index += 1;
    }

    let path = match request_path {
        Some(path) => path,
        None => {
            eprintln!("用法:simspace-kernel --request <file.json> [--envelope] [--registry <目录>]");
            return ExitCode::from(2);
        }
    };
    let text = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(err) => {
            eprintln!("读不到请求文件:{}", err);
            return ExitCode::from(2);
        }
    };
    let request = match json::parse(&text) {
        Ok(request) => request,
        Err(err) => {
            eprintln!("请求文件不是合法 JSON:{}", err);
            return ExitCode::from(2);
        }
    };

    // ★ `--registry`:**纯增** —— 内核自带的注册项一个不少,外部扩展追加(ADR-0043)。
    //   不给 `--registry` ⇒ 用内核自带的那份 ⇒ **信封与改前逐字节相同**。
    let envelope = match registry_dir {
        None => envelope::run_request(&request),
        Some(dir) => {
            let (registry, loaded) =
                match simspace_kernel::registry::build_registry_with_externals(std::path::Path::new(
                    &dir,
                )) {
                    Ok(pair) => pair,
                    Err(err) => {
                        eprintln!("装不了外部扩展:{}", err);
                        return ExitCode::from(2);
                    }
                };
            let mut envelope = envelope::run_request_with(&request, &registry);
            // 装了哪些外部扩展 ⇒ 进信封的 `probes`(**可复核**:证据里看得见是谁跑的)。
            envelope::attach_external_extensions(&mut envelope, &loaded);
            envelope
        }
    };
    let exit_code = envelope
        .get("exit_code")
        .and_then(|v| v.as_i64())
        .unwrap_or(0);
    if machine_readable {
        println!("{}", json::to_string_pretty(&envelope));
    } else {
        print_text(&envelope);
    }
    ExitCode::from(exit_code.clamp(0, 255) as u8)
}

fn print_text(envelope: &json::Json) {
    let status = envelope.get("status").and_then(|v| v.as_str()).unwrap_or("");
    let time = envelope.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0);
    let step = envelope.get("step").and_then(|v| v.as_i64()).unwrap_or(0);
    println!("状态:{}  时刻:{}  步:{}", status, time, step);
    println!("{}", "-".repeat(78));
    if let Some(records) = envelope.get("records").and_then(|v| v.as_arr()) {
        for record in records {
            let witness = record.get("witness").cloned().unwrap_or(json::Json::obj());
            let get = |key: &str| {
                witness
                    .get(key)
                    .map(|v| match v {
                        json::Json::Str(text) => text.clone(),
                        other => json::to_string(other),
                    })
                    .unwrap_or_default()
            };
            println!(
                "{:<4} {:<10} {}={} 阈值={} 裕度={} (触顶={}) 单位={}",
                record
                    .get("conclusion")
                    .and_then(|v| v.as_str())
                    .unwrap_or(""),
                get("target"),
                get("quantity"),
                get("value"),
                get("threshold"),
                get("margin"),
                get("margin_saturated"),
                get("dimension"),
            );
        }
    }
    println!("{}", "-".repeat(78));
    if let Some(summary) = envelope.get("summary") {
        println!(
            "三态计数:{}",
            json::to_string(summary.get("conclusion_counts").unwrap_or(&json::Json::obj()))
        );
        println!(
            "失败分类:{}",
            json::to_string(summary.get("failure_classes").unwrap_or(&json::Json::obj()))
        );
    }
    println!("退出码:{}", envelope.get("exit_code").and_then(|v| v.as_i64()).unwrap_or(0));
}
