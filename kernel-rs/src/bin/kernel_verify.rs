//! P12 · kernel-verify:验签工具(task-29 · ADR-0053 草案)。
//!
//! 用法:
//!   kernel-verify <envelope.json>            验签(绿/红)
//!   kernel-verify --selftest                 自检(含反例:手改一字节 ⇒ 红)
//!
//! 验签逻辑 = kernel-rs 内的 kernel_verify(盐不出 crate;这里只调公开 API)。

use simspace_kernel::envelope;
use simspace_kernel::json;
use simspace_kernel::json::Json;

fn main() -> std::process::ExitCode {
    if std::env::args().nth(1) == Some("--selftest".to_string()) {
        return run_selftest();
    }
    let path = match std::env::args().nth(1) {
        Some(p) => p,
        None => {
            eprintln!("用法:kernel-verify <envelope.json> | --selftest");
            return std::process::ExitCode::from(2);
        }
    };
    let text = match std::fs::read_to_string(&path) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("读不到 {path}:{e}");
            return std::process::ExitCode::from(2);
        }
    };
    let env = match json::parse(&text) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("JSON 解析失败:{e}");
            return std::process::ExitCode::from(2);
        }
    };
    // 支持单信封对象或信封数组(run_batch 输出数组)
    let envelopes: Vec<Json> = match env.as_arr() {
        Some(arr) => arr.to_vec(),
        None => vec![env],
    };
    let mut bad = 0usize;
    for (i, e) in envelopes.iter().enumerate() {
        let label = if envelopes.len() == 1 { path.clone() } else { format!("{path}[{i}]") };
        if let Err(reason) = envelope::kernel_verify(e) {
            println!("FAIL  {label}:{reason}");
            bad += 1;
        } else {
            println!("PASS  {label}:kernel_issued 验签通过(信封确由内核签发且未被改)");
        }
    }
    return if bad == 0 { std::process::ExitCode::SUCCESS } else { std::process::ExitCode::from(1) };
    #[allow(unreachable_code)]
    match envelope::kernel_verify(&env) {
        Ok(()) => {
            println!("PASS  {path}:kernel_issued 验签通过(信封确由内核签发且未被改)");
            std::process::ExitCode::SUCCESS
        }
        Err(reason) => {
            println!("FAIL  {path}:{reason}");
            std::process::ExitCode::from(1)
        }
    }
}

fn run_selftest() -> std::process::ExitCode {
    let mut pass = 0u32;
    let mut fail = 0u32;
    let mut chk = |name: &str, cond: bool| {
        if cond { println!("PASS  {name}"); pass += 1; }
        else { println!("FAIL  {name}"); fail += 1; }
    };
    // 正例:内核真跑一份请求 ⇒ 验签通过
    let request = json::parse(
        r#"{"space_id":"kv","definition":{
            "members":[{"id":"m","pose":{"position":[0,0,0]},"attrs":{}}],
            "quantities":[{"id":"q","kind":"member","type":"number","initial":0}],
            "functions":[]}}"#,
    ).unwrap();
    let env = envelope::run_request(&request);
    chk("内核产信封含 kernel_issued", env.get("kernel_issued").is_some());
    chk("正例验签通过", envelope::kernel_verify(&env).is_ok());

    // 反例 1:手改信封一字节(status 改一个字)⇒ 红
    let mut tampered = env.clone();
    tampered.set("status", Json::from_str("ZRunning"));
    chk("反例1 手改 status ⇒ 红", envelope::kernel_verify(&tampered).is_err());

    // 反例 2:改一个判定记录/数字 ⇒ 红
    let mut tampered2 = env.clone();
    tampered2.set("time", Json::from_f64(12345.0));
    chk("反例2 手改 time ⇒ 红", envelope::kernel_verify(&tampered2).is_err());

    // 反例 3:删掉签发字段(伪装非内核产物)⇒ 红
    let mut tampered3 = env.clone();
    if let Json::Obj(pairs) = &mut tampered3 {
        pairs.retain(|(k, _)| k != "kernel_issued");
    }
    chk("反例3 缺签发字段 ⇒ 红", envelope::kernel_verify(&tampered3).is_err());

    // 反例 4:手写形似信封(自造签发值)⇒ 红(不经内核造不出签)
    let fake = json::parse(
        r#"{"status":"done","kernel_issued":"deadbeef"}"#,
    ).unwrap();
    chk("反例4 手写形似 JSON ⇒ 红", envelope::kernel_verify(&fake).is_err());

    println!("selftest:{pass} pass · {fail} fail");
    if fail == 0 { std::process::ExitCode::SUCCESS } else { std::process::ExitCode::from(1) }
}
