//! P4 · 性能基线(**常设**工具,可重复固定负载)—— "真实高速"的可核对口径。
//!
//! ★ 对照两个口径(docs/design/perf-baseline.md 是唯一口径文档):
//! * `advance` —— **整步**(子步 × 行为 + 快照 + 接触 + 事件 + 台账)—— **套件量的是这个**;
//! * `hot_loop` —— 只量子步 × 行为(每步固定开销剔掉)。
//! ⇒ 两者之差 = **每步固定开销**(与规模无关的那部分)。
//!
//! ## 可重复性(固定负载)
//!
//! 固定 request(缺省 = laser `open-loop.request.json`)· 固定步数 · 固定重复次数;
//! 每次重复用**全新 Run**(装载一次,求值多次);输出 **JSON**(供 `tools/perf_gate.sh`
//! 做"基线存在 + schema 完整 + 自洽"门禁 —— **门禁不设绝对速度阈值**(机器差异大 ⇒
//! 阈值即噪声,这条纪律在口径文档里)。
//!
//! ## 用法
//!
//! ```text
//! perf_probe [--request <request.json>] [--steps 200] [--repeats 5] [--out <baseline.json>]
//! ```
//!
//! 环境信息(rustc 版本 / 构建档位 / OS / arch)写进输出的 `env` 段 —— 数字必须与机器/构建
//! 同框才有意义;刷新基线的命令与时机见 docs/design/perf-baseline.md。

use std::process::Command;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use simspace_kernel::json::{self, Json};
use simspace_kernel::sha256::sha256_hex;
use simspace_kernel::{fixtures, loader, runtime::Run};

const SCHEMA: &str = "simspace-perf-baseline/1.0";

fn jobj(pairs: Vec<(&str, Json)>) -> Json {
    let mut o = Json::obj();
    for (k, v) in pairs {
        o.set(k, v);
    }
    o
}

fn s(v: &str) -> Json {
    Json::from_str(v)
}

fn f(v: f64) -> Json {
    Json::from_f64(v)
}

fn i(v: i64) -> Json {
    Json::from_i64(v)
}

fn iso_now() -> String {
    // 无第三方库 ⇒ 记 Unix 秒 + 由秒换算 UTC ISO(纯算法,足够基线登记用)
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let days = secs / 86400;
    let rem = secs % 86400;
    let (hh, mm, ss) = (rem / 3600, (rem % 3600) / 60, rem % 60);
    // civil-from-days(Howard Hinnant 算法)
    let z = days as i64 + 719_468;
    let era = z / 146_097;
    let doe = z % 146_097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    format!("{y:04}-{m:02}-{d:02}T{hh:02}:{mm:02}:{ss:02}Z")
}

fn rustc_version() -> String {
    // rustc 常不在默认 PATH(rustup 装在 ~/.cargo/bin)⇒ 逐个候选探测
    let home = std::env::var("HOME").unwrap_or_default();
    for cand in [
        "rustc".to_string(),
        format!("{home}/.cargo/bin/rustc"),
        "/usr/local/cargo/bin/rustc".to_string(),
    ] {
        if let Ok(o) = Command::new(&cand).arg("--version").output() {
            if let Ok(x) = String::from_utf8(o.stdout) {
                let x = x.trim().to_string();
                if !x.is_empty() {
                    return x;
                }
            }
        }
    }
    "unknown(rustc 不在候选路径)".into()
}

fn run_steps(run: &mut Run, steps: usize, hot_only: bool) -> Result<(usize, i64), String> {
    // 返回 (实际步数, 行为调用累计)。advance 返回 advanced=false ⇒ 预算/终止,如实记实际步数。
    let mut done = 0usize;
    let mut calls = 0i64;
    for _ in 0..steps {
        if hot_only {
            let r = run.hot_loop(None).map_err(|e| e.to_string())?;
            calls += r.get("executed_calls").and_then(|v| v.as_i64()).unwrap_or(0);
        } else {
            let r = run.advance(None).map_err(|e| e.to_string())?;
            if !r.get("advanced").and_then(|v| v.as_bool()).unwrap_or(false) {
                break; // 运行终止(预算/状态)⇒ 实际步数如实记录
            }
            calls += r
                .get("executed_calls")
                .and_then(|v| v.as_i64())
                .unwrap_or(0);
        }
        done += 1;
    }
    Ok((done, calls))
}

fn main() {
    let mut request_path =
        "apps/laser-engraver/run/out/open-loop.request.json".to_string();
    let mut steps = 200usize;
    let mut repeats = 5usize;
    let mut out_path: Option<String> = None;
    let mut phases = false;
    let mut args = std::env::args().skip(1);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--request" => request_path = args.next().expect("--request 缺值"),
            "--steps" => steps = args.next().expect("--steps 缺值").parse().expect("steps 非数字"),
            "--repeats" => {
                repeats = args.next().expect("--repeats 缺值").parse().expect("repeats 非数字")
            }
            "--out" => out_path = Some(args.next().expect("--out 缺值")),
            "--phases" => phases = true,
            other => {
                eprintln!("未知参数 {other}");
                eprintln!("用法:perf_probe [--request <request.json>] [--steps N] [--repeats N] [--out <baseline.json>]");
                std::process::exit(2);
            }
        }
    }
    if steps == 0 || repeats == 0 {
        eprintln!("steps/repeats 必须 > 0");
        std::process::exit(2);
    }
    #[cfg(not(feature = "profiling"))]
    if phases {
        eprintln!("[profiling] --phases 需要 profiling 构建:cargo build --release --manifest-path kernel-rs/Cargo.toml --features profiling");
        std::process::exit(2);
    }
    #[cfg(feature = "profiling")]
    if phases {
        // ★ 留痕:这是**测量跑**(计时只读,信封字节不变;但别拿它当结果跑)
        println!("[profiling] 测量跑:六相计时已开启(feature profiling)");
    }

    // ---- 装载(一次;重复用全新 Run)----
    let text = std::fs::read_to_string(&request_path).expect("读不到请求文件");
    let request = json::parse(&text).expect("请求文件不是合法 JSON");
    let definition = request.get("definition").expect("请求里没有 definition");
    let space_id = request
        .get("space_id")
        .and_then(|v| v.as_str())
        .unwrap_or("space")
        .to_string();
    let registry = fixtures::make_registry();
    let space = loader::load_space(definition, &registry, &space_id).expect("装载失败");
    let members = space.members.len() as i64;
    let functions = space.functions.len() as i64;
    let criteria = space.criteria.len() as i64;
    let quantities = space.quantities.len() as i64;
    let pairs = space.pairs.len() as i64;

    // ---- 预热(1 次整步,丢弃;不计入)----
    {
        let mut warm = Run::new(&space, &registry, Json::obj(), Json::obj());
        warm.advance(None).expect("预热 advance 失败");
    }

    // ---- advance(整步)× repeats 次 × steps 步 ----
    let mut advance_ms = 0.0f64;
    let mut advance_steps = 0usize;
    let mut advance_calls = 0i64;
    #[cfg(feature = "profiling")]
    let mut phase_ns = [0u64; 16];
    #[cfg(feature = "profiling")]
    let mut attempts = [0u64; 16];
    for _ in 0..repeats {
        #[cfg(feature = "profiling")]
        {
            simspace_kernel::profiling::take_report(); // 清零 ⇒ 各轮不串账
            simspace_kernel::profiling::reset_attempts();
        }
        let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
        let started = Instant::now();
        let (done, calls) = run_steps(&mut run, steps, false).expect("advance 失败");
        advance_ms += started.elapsed().as_secs_f64() * 1000.0;
        advance_steps += done;
        advance_calls += calls;
        #[cfg(feature = "profiling")]
        {
            let rep = simspace_kernel::profiling::take_report();
            for (i, v) in rep.iter().enumerate() {
                phase_ns[i] += *v;
            }
            let att = simspace_kernel::profiling::attempts();
            for (i, v) in att.iter().enumerate() {
                attempts[i] += *v;
            }
        }
    }

    #[cfg(feature = "profiling")]
    if phases {
        let total: u64 = phase_ns.iter().sum();
        let run_ns = advance_ms.max(1e-9) * 1.0e6; // 整个测量窗(repeats×steps)的 advance 纳秒
        let per_step_ns = |ns: u64| ns as f64 / 1.0e6 / advance_steps.max(1) as f64;
        println!("[profiling] 六相占比(advance 共 {} 步;窗口 = 全部 repeats):", advance_steps);
        let attempts = simspace_kernel::profiling::attempts();
        let render = simspace_kernel::profiling::render_stats();
        let mut required_missing: Vec<usize> = Vec::new();
        for (i, name) in simspace_kernel::profiling::PHASE_NAMES.iter().enumerate() {
            let required = simspace_kernel::profiling::REQUIRED_PHASES.contains(&(i as u8));
            if attempts[i] == 0 {
                if required {
                    required_missing.push(i);
                    println!("  {:<2} {}  **未采集 ⚠(必须集相位却没有被采到 ⇒ 门禁红)**", i, name);
                } else {
                    println!("  {:<2} {}  (未采集:该负载本来不走这条路径)", i, name);
                }
                continue;
            }
            let share = 100.0 * phase_ns[i] as f64 / run_ns;
            println!(
                "  {:<2} {}  占整步 {:.1}%  ({:.6} ms/步)  [ns={} · 采样={}]",
                i,
                name,
                share,
                per_step_ns(phase_ns[i]),
                phase_ns[i],
                attempts[i]
            );
        }
        println!(
            "  快照序列化细分:字节 {} · 调用 {} ⇒ {}/字节 = {:.2} ns(对账「格式化 vs 组装」口径)",
            render.0,
            render.1,
            if render.1 > 0 {
                format!("{:.2}", render.0 as f64 / render.1 as f64)
            } else {
                "n/a".to_string()
            },
            1.0
        );
        if !required_missing.is_empty() {
            println!(
                "[profiling] ✗ 必须集相位未被采到:{:?} ⇒ 仪表自检红(恒 0 与未采集必须可区分)",
                required_missing
            );
            std::process::exit(1);
        }
        println!(
            "  六相合计占整步 {:.1}%(其余 = 行为调用、scope_enter/exit 事件、作用域冻结、判据等;判据求值发生在信封构建 judge,不在 advance 窗口 ⇒ 另见 no_criteria 消融臂)",
            100.0 * total as f64 / run_ns
        );
    }

    // ---- hot_loop(只量子步 × 行为)× repeats 次 × steps 步 ----
    let mut hot_ms = 0.0f64;
    let mut hot_steps = 0usize;
    let mut hot_calls = 0i64;
    let mut substeps_total = 0i64;
    for _ in 0..repeats {
        let mut run = Run::new(&space, &registry, Json::obj(), Json::obj());
        let started = Instant::now();
        let (done, calls) = run_steps(&mut run, steps, true).expect("hot_loop 失败");
        hot_ms += started.elapsed().as_secs_f64() * 1000.0;
        hot_steps += done;
        hot_calls += calls;
        // 子步数(取自最后一次 hot_loop 的 plan;各步相同 ⇒ 记均值口径)
        let mut probe = Run::new(&space, &registry, Json::obj(), Json::obj());
        if let Ok(r) = probe.hot_loop(None) {
            substeps_total += r.get("substeps").and_then(|v| v.as_i64()).unwrap_or(0);
        }
    }

    // ---- 派生口径 ----
    let per_step_advance = if advance_steps > 0 { advance_ms / advance_steps as f64 } else { 0.0 };
    let per_step_hot = if hot_steps > 0 { hot_ms / hot_steps as f64 } else { 0.0 };
    let overhead = per_step_advance - per_step_hot;
    let overhead_frac = if per_step_advance > 0.0 { overhead / per_step_advance } else { 0.0 };
    let calls_per_step = if advance_steps > 0 {
        advance_calls as f64 / advance_steps as f64
    } else {
        0.0
    };
    let hot_calls_per_step = if hot_steps > 0 {
        hot_calls as f64 / hot_steps as f64
    } else {
        0.0
    };
    let ns_per_call = if hot_calls > 0 {
        hot_ms * 1.0e6 / hot_calls as f64
    } else {
        0.0
    };

    let report = jobj(vec![
        ("schema", s(SCHEMA)),
        ("generated_at", s(&iso_now())),
        ("generator", s("kernel-rs/src/bin/perf_probe.rs")),
        ("command", s(&std::env::args().collect::<Vec<_>>().join(" "))),
        ("env", jobj(vec![
            ("rustc", s(&rustc_version())),
            ("profile", s(if cfg!(debug_assertions) { "debug" } else { "release" })),
            ("os", s(std::env::consts::OS)),
            ("arch", s(std::env::consts::ARCH)),
        ])),
        ("load", jobj(vec![
            ("request", s(&request_path)),
            ("request_sha256", s(&sha256_hex(text.as_bytes()))),
            ("space_id", s(&space_id)),
            ("members", i(members)),
            ("functions", i(functions)),
            ("criteria", i(criteria)),
            ("quantities", i(quantities)),
            ("pairs", i(pairs)),
        ])),
        ("params", jobj(vec![
            ("steps", i(steps as i64)),
            ("repeats", i(repeats as i64)),
            ("warmup_steps", i(1)),
        ])),
        ("results", jobj(vec![
            ("advance", jobj(vec![
                ("total_ms", f(advance_ms)),
                ("steps_measured", i(advance_steps as i64)),
                ("per_step_ms", f(per_step_advance)),
                ("calls_per_step", f(calls_per_step)),
            ])),
            ("hot_loop", jobj(vec![
                ("total_ms", f(hot_ms)),
                ("steps_measured", i(hot_steps as i64)),
                ("per_step_ms", f(per_step_hot)),
                ("calls_per_step", f(hot_calls_per_step)),
                ("ns_per_call", f(ns_per_call)),
                ("substeps_per_step", f(
                    if repeats > 0 { substeps_total as f64 / repeats as f64 } else { 0.0 })),
            ])),
            ("fixed_overhead", jobj(vec![
                ("per_step_ms", f(overhead)),
                ("fraction_of_advance", f(overhead_frac)),
                ("definition", s("advance.per_step_ms − hot_loop.per_step_ms(口径见 docs/design/perf-baseline.md §2)")),
            ])),
        ])),
    ]);

    let rendered = {
        // 输出 = 规范化 JSON(键码点升序 · 与内核同口径),便于门禁逐字段读
        json::to_string_pretty_sorted(&report)
    };
    println!("{rendered}");
    if let Some(out) = out_path {
        std::fs::write(&out, rendered + "\n").expect("写基线失败");
        eprintln!("基线已写出:{out}");
    }
}
