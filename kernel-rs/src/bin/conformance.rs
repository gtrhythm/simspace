//! 跑测器:语言中立的验收套件(**纯 Rust**)。
//!
//! ```text
//! conformance                      # 跑全部用例,对 Rust 内核
//! conformance --case m1-20-faces   # 只跑 id 里含这个串的用例
//! conformance --verbose            # 打印失配细节
//! conformance --json               # 机读报告
//! conformance --list               # 只列用例
//! ```
//!
//! 退出码:0 = 全绿;1 = 有用例没过(或性能差距另计)。
//!
//! 依据:[`../../../conformance/run.py`](../../../conformance/run.py)(原 Python 跑测器 ——
//! **匹配语义逐条照它搬**;M2-C 之后它已退役)·
//! [`../../../docs/design/cleanup-rust-only.md`](../../../docs/design/cleanup-rust-only.md)(纯 Rust 化)。

// 跑测器的两个部件(放在 `conformance/` 子目录里;`#[path]` 是因为 bin crate
// 的模块根是 `src/bin/`,不是 `src/bin/conformance/`)。
#[path = "conformance/matcher.rs"]
mod matcher;
#[path = "conformance/regex.rs"]
mod regex;

use std::path::{Path, PathBuf};
use std::process::Command;

use matcher::{build_view, check_error_detail, diff, match_expect};
use simspace_kernel::json::{self, Json};

const USAGE: &str = "用法:conformance [--case <串>] [--verbose|-v] [--json] [--list]\n\
                     \x20                [--snapshots <目录>] [--update-snapshots]";

/// 内核二进制的名字(与 `[[bin]] name = "simspace-kernel"` 对齐)。
const KERNEL_BIN: &str = "simspace-kernel";

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut case_filter: Option<String> = None;
    let mut verbose = false;
    let mut as_json = false;
    let mut list_only = false;
    let mut snapshots_dir: Option<PathBuf> = None;
    let mut update_snapshots = false;

    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--case" => {
                index += 1;
                if index >= args.len() {
                    eprintln!("--case 需要一个字符串");
                    return std::process::ExitCode::from(2);
                }
                case_filter = Some(args[index].clone());
            }
            "--verbose" | "-v" => verbose = true,
            "--json" => as_json = true,
            "--list" => list_only = true,
            "--snapshots" => {
                index += 1;
                if index >= args.len() {
                    eprintln!("--snapshots 需要一个目录路径");
                    return std::process::ExitCode::from(2);
                }
                snapshots_dir = Some(PathBuf::from(args[index].clone()));
            }
            "--update-snapshots" => update_snapshots = true,
            "--adapter" => {
                index += 1;
                let name = args.get(index).cloned().unwrap_or_default();
                eprintln!("{}", removed_adapter_message(&name));
                return std::process::ExitCode::from(2);
            }
            "--diff" => {
                eprintln!("{}", removed_diff_message());
                return std::process::ExitCode::from(2);
            }
            "--help" | "-h" => {
                println!("{}", USAGE);
                return std::process::ExitCode::SUCCESS;
            }
            other => {
                eprintln!("不认识的参数:{}\n{}", other, USAGE);
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }

    let root = find_repo_root();
    let cases_dir = root.join("conformance").join("cases");
    let cases = load_cases(&cases_dir, case_filter.as_deref());

    if list_only {
        for case in &cases {
            println!("{:<44} {}", case.id, case.title);
        }
        return std::process::ExitCode::SUCCESS;
    }

    let binary = kernel_binary(&root);
    if !binary.is_file() {
        eprintln!(
            "找不到 Rust 内核二进制:{}",
            binary.display()
        );
        eprintln!("先编一个:cargo build --release --manifest-path kernel-rs/Cargo.toml");
        return std::process::ExitCode::from(1);
    }

    let snapshots_dir = snapshots_dir
        .unwrap_or_else(|| root.join("conformance").join("snapshots"));

    let mut results: Vec<Outcome> = Vec::new();
    for case in &cases {
        let mut outcome = run_case(case, &binary);
        outcome.gaps = check_budgets(case, &outcome.envelope);
        if update_snapshots {
            match write_snapshot(&snapshots_dir, &case.id, &outcome.envelope) {
                Ok(()) => {}
                Err(err) => outcome.problems.push(format!("快照写不出去:{}", err)),
            }
        } else {
            outcome.problems.extend(compare_snapshot(&snapshots_dir, &case.id, &outcome.envelope));
        }
        results.push(outcome);
    }

    let failed: Vec<&Outcome> = results.iter().filter(|r| !r.ok()).collect();
    let gapped: Vec<&Outcome> = results.iter().filter(|r| !r.gaps.is_empty()).collect();

    if as_json {
        let report = jobj! {
            "adapter" => Json::Str("rust_kernel".to_string()),
            "total" => Json::from_i64(results.len() as i64),
            "failed" => Json::from_i64(failed.len() as i64),
            "gaps" => Json::from_i64(gapped.len() as i64),
            "cases" => Json::Arr(results.iter().map(|r| jobj! {
                "id" => Json::Str(r.case_id.clone()),
                "ok" => Json::Bool(r.ok()),
                "problems" => Json::Arr(r.problems.iter().map(|p| Json::Str(p.clone())).collect()),
                "gaps" => Json::Arr(r.gaps.iter().map(|g| Json::Str(g.clone())).collect()),
            }).collect()),
        };
        println!("{}", json::to_string_pretty(&report));
    } else {
        for result in &results {
            let mark = if !result.ok() {
                "FAIL"
            } else if !result.gaps.is_empty() {
                "GAP"
            } else {
                "PASS"
            };
            println!("{:<4} {:<44} {}", mark, result.case_id, result.title);
            if !result.ok() && verbose {
                for problem in &result.problems {
                    println!("      · {}", problem);
                }
            }
        }
        println!("{}", "-".repeat(78));
        println!(
            "Rust 内核:{}/{} 通过",
            results.len() - failed.len(),
            results.len()
        );
        if update_snapshots {
            println!(
                "快照已更新 {} 个 → {}",
                results.len(),
                snapshots_dir.display()
            );
        } else {
            println!("快照比对:{} 个(逐字段;易变量豁免)", results.len());
        }
        if !gapped.is_empty() {
            println!();
            println!("⚠ **性能差距**(目标写死在 ADR-0040,不放水):");
            for result in &gapped {
                for gap in &result.gaps {
                    println!("  · {}:{}", result.case_id, gap);
                }
            }
            println!("  ⇒ 差距已记录;见 docs/design/implementation-r1.md §6 的差距分析与下一步。");
        }
    }

    if failed.is_empty() {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::from(1)
    }
}

fn removed_adapter_message(name: &str) -> String {
    if name == "python_ref" {
        format!(
            "适配器 `python_ref` **已移除**:Python 参考实现已退役(M2-C 纯 Rust 化)。\n\
             现在只有 Rust 内核一个实现 —— 直接跑 `conformance` 即可。\n\
             依据:docs/design/cleanup-rust-only.md §3 Step 6–8。"
        )
    } else if name == "rust_kernel" {
        format!(
            "参数 `--adapter` **已移除**:只剩 Rust 内核一个实现。\n\
             直接跑 `conformance` 即可(等价于旧的 `--adapter rust_kernel`)。"
        )
    } else {
        format!(
            "参数 `--adapter` **已移除**:现在只有 Rust 内核一个实现(没有 `{}` 这个适配器)。\n\
             直接跑 `conformance` 即可。",
            name
        )
    }
}

fn removed_diff_message() -> String {
    format!(
        "参数 `--diff` **已移除**:差分对拍已退役(M2-C 纯 Rust 化 —— 只剩一套实现)。\n\
         它的位置由**快照层**(逐字段比对 + 易变量豁免)接管。\n\
         依据:docs/design/cleanup-rust-only.md §2.1。"
    )
}

// ---- 目录定位 ----------------------------------------------------------------

fn find_repo_root() -> PathBuf {
    if let Ok(cwd) = std::env::current_dir() {
        if let Some(root) = search_up(&cwd) {
            return root;
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            if let Some(root) = search_up(dir) {
                return root;
            }
        }
    }
    PathBuf::from(".")
}

fn search_up(start: &Path) -> Option<PathBuf> {
    let mut current = Some(start);
    while let Some(dir) = current {
        if dir.join("conformance").join("cases").is_dir() {
            return Some(dir.to_path_buf());
        }
        current = dir.parent();
    }
    None
}

fn kernel_binary(root: &Path) -> PathBuf {
    if let Ok(path) = std::env::var("SIMSPACE_KERNEL_BIN") {
        return PathBuf::from(path);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let candidate = dir.join(KERNEL_BIN);
            if candidate.is_file() {
                return candidate;
            }
        }
    }
    root.join("kernel-rs")
        .join("target")
        .join("release")
        .join(KERNEL_BIN)
}

// ---- 用例 -------------------------------------------------------------------

struct Case {
    id: String,
    title: String,
    request: Json,
    expect: Json,
    /// 原始用例(错误明细的常设检查要读 `case.expect.error`)。
    raw: Json,
    repeat: i64,
}

fn load_cases(cases_dir: &Path, case_filter: Option<&str>) -> Vec<Case> {
    let mut names: Vec<String> = Vec::new();
    if let Ok(entries) = std::fs::read_dir(cases_dir) {
        for entry in entries.flatten() {
            let name = entry.file_name().to_string_lossy().to_string();
            if name.ends_with(".json") {
                names.push(name);
            }
        }
    }
    names.sort();
    let mut cases = Vec::new();
    for name in names {
        let path = cases_dir.join(&name);
        let text = match std::fs::read_to_string(&path) {
            Ok(text) => text,
            Err(err) => {
                eprintln!("读不到用例文件 {}:{}", path.display(), err);
                continue;
            }
        };
        let case = match json::parse(&text) {
            Ok(case) => case,
            Err(err) => {
                eprintln!("用例文件 {} 不是合法 JSON:{}", path.display(), err);
                continue;
            }
        };
        let id = case.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
        if let Some(filter) = case_filter {
            if !id.contains(filter) {
                continue;
            }
        }
        let title = case.get("title").and_then(|v| v.as_str()).unwrap_or("").to_string();
        let request = case.get("request").cloned().unwrap_or(Json::obj());
        let expect = case.get("expect").cloned().unwrap_or(Json::obj());
        let repeat = case
            .get("repeat")
            .and_then(|v| v.as_i64())
            .unwrap_or(1)
            .max(1);
        cases.push(Case {
            id,
            title,
            request,
            expect,
            raw: case,
            repeat,
        });
    }
    cases
}

// ---- 跑 ---------------------------------------------------------------------

struct Outcome {
    case_id: String,
    title: String,
    problems: Vec<String>,
    envelope: Json,
    gaps: Vec<String>,
}

impl Outcome {
    fn ok(&self) -> bool {
        self.problems.is_empty()
    }
}

fn run_case(case: &Case, binary: &Path) -> Outcome {
    let mut envelopes: Vec<Json> = Vec::new();
    for _ in 0..case.repeat {
        match run_kernel(binary, &case.request) {
            Ok(envelope) => envelopes.push(envelope),
            Err(err) => {
                return Outcome {
                    case_id: case.id.clone(),
                    title: case.title.clone(),
                    problems: vec![format!("适配器抛异常:\n{}", err)],
                    envelope: Json::obj(),
                    gaps: Vec::new(),
                }
            }
        }
    }
    let envelope = envelopes[0].clone();

    // 期望里的 `probes.budgets` 不是信封的一部分 ⇒ 比之前先摘掉。
    let mut expect = case.expect.clone();
    if let Some(probes) = expect.get("probes").cloned() {
        if matches!(probes, Json::Obj(_)) {
            let mut kept = probes.clone();
            if let Json::Obj(items) = &mut kept {
                items.retain(|(key, _)| key != "budgets");
            }
            expect.set("probes", kept);
        }
    }

    let view = build_view(&envelope);
    let mut problems = match_expect(&expect, &view);
    problems.extend(check_error_detail(&case.raw, &envelope));
    for index in 1..envelopes.len() {
        let drift = diff(&envelopes[0], &envelopes[index]);
        if !drift.is_empty() {
            let head: Vec<String> = drift.iter().take(5).cloned().collect();
            problems.push(format!(
                "第 {} 次跑与第 1 次跑的信封不同(可复核性被破):{}",
                index + 1,
                head.join("; ")
            ));
        }
    }

    Outcome {
        case_id: case.id.clone(),
        title: case.title.clone(),
        problems,
        envelope,
        gaps: Vec::new(),
    }
}

fn run_kernel(binary: &Path, request: &Json) -> Result<Json, String> {
    let text = json::to_string(request);
    let path = std::env::temp_dir().join(format!(
        "simspace-request-{}-{}.json",
        std::process::id(),
        text.len()
    ));
    std::fs::write(&path, text).map_err(|err| format!("写临时请求文件失败:{}", err))?;
    let output = Command::new(binary)
        .arg("--request")
        .arg(&path)
        .arg("--envelope")
        .output();
    let _ = std::fs::remove_file(&path);
    let output = output.map_err(|err| format!("跑内核失败:{}", err))?;
    let stdout = String::from_utf8_lossy(&output.stdout).trim().to_string();
    if stdout.is_empty() {
        return Err(format!(
            "Rust 内核没有输出(退出码 {}):{}",
            output.status.code().unwrap_or(-1),
            String::from_utf8_lossy(&output.stderr).trim()
        ));
    }
    // **常设机制检查**(ADR-0041 §3):信封**永远是合法 JSON** ——
    // 裸的 `NaN` / `Infinity` 不是合法 JSON ⇒ 见到就直接报错。
    // 这是**机制保证**,不是"我们记得检查"。
    if let Some(token) = scan_non_finite_literal(&stdout) {
        return Err(format!(
            "信封里有裸的非有限值字面量({}):JSON 不合法(ADR-0041)",
            token
        ));
    }
    let envelope = json::parse(&stdout).map_err(|err| format!("内核输出不是合法 JSON:{}", err))?;
    if let Some(code) = envelope.get("exit_code").and_then(|v| v.as_i64()) {
        let actual = output.status.code().unwrap_or(-1) as i64;
        if code != actual {
            return Err(format!(
                "Rust 内核的退出码({})与信封里的 exit_code({})不一致",
                actual, code
            ));
        }
    }
    Ok(envelope)
}

// ---- 快照层(逐字段的金标) ----------------------------------------------------

/// **常设检查**:JSON 文本里出现**裸的** `NaN` / `Infinity` ⇒ 信封不合法。
///
/// 裸字面量不是合法 JSON ⇒ 解析器读不回来 ⇒ 这份信封**没有价值**。
/// 扫描时**跳过字符串字面量**(字符串里写着 "NaN" 是合法的)。
fn scan_non_finite_literal(text: &str) -> Option<String> {
    let bytes = text.as_bytes();
    let mut index = 0usize;
    while index < bytes.len() {
        match bytes[index] {
            b'"' => {
                index += 1;
                while index < bytes.len() {
                    match bytes[index] {
                        b'\\' => index += 2,
                        b'"' => {
                            index += 1;
                            break;
                        }
                        _ => index += 1,
                    }
                }
            }
            b'N' if text[index..].starts_with("NaN") => return Some("NaN".to_string()),
            b'I' if text[index..].starts_with("Infinity") => return Some("Infinity".to_string()),
            _ => index += 1,
        }
    }
    None
}

/// 快照文件路径:`<目录>/<用例 id>.json`。
fn snapshot_path(snapshots_dir: &Path, case_id: &str) -> PathBuf {
    snapshots_dir.join(format!("{}.json", case_id))
}

/// 写快照:该用例的**完整信封**(规范化 · 键按码点升序 · 漂亮打印)。
///
/// ⚠ 快照是"金标",不是"正确答案" —— 它会把**当前的 bug** 也冻进去
/// ⇒ 写完必须**人工评审**。
fn write_snapshot(snapshots_dir: &Path, case_id: &str, envelope: &Json) -> Result<(), String> {
    std::fs::create_dir_all(snapshots_dir)
        .map_err(|err| format!("建不了快照目录 {}:{}", snapshots_dir.display(), err))?;
    let normalized = json::normalize(envelope);
    let mut text = json::to_string_pretty_sorted(&normalized);
    text.push('\n');
    let path = snapshot_path(snapshots_dir, case_id);
    std::fs::write(&path, text).map_err(|err| format!("写不了快照 {}:{}", path.display(), err))
}

/// 比快照:**逐字段**相等(易变量豁免 —— 与差分对拍同一套 `VOLATILE_PATHS`)。
fn compare_snapshot(snapshots_dir: &Path, case_id: &str, envelope: &Json) -> Vec<String> {
    let path = snapshot_path(snapshots_dir, case_id);
    let text = match std::fs::read_to_string(&path) {
        Ok(text) => text,
        Err(err) => {
            return vec![format!(
                "快照缺失或读不到:{}:{}",
                path.display(),
                err
            )]
        }
    };
    let snapshot = match json::parse(&text) {
        Ok(value) => value,
        Err(err) => return vec![format!("快照不是合法 JSON:{}:{}", path.display(), err)],
    };
    let normalized = json::normalize(envelope);
    let drift = diff(&snapshot, &normalized);
    if drift.is_empty() {
        return Vec::new();
    }
    let head: Vec<String> = drift.iter().take(5).cloned().collect();
    let mut problems = vec![format!(
        "与快照不一致(信封变了):{}",
        head.join("; ")
    )];
    if drift.len() > 5 {
        problems.push(format!("(还有 {} 处差异)", drift.len() - 5));
    }
    problems
}

/// 性能预算:**写死在 ADR-0040**,达不到就报差距(不放水)。
fn check_budgets(case: &Case, envelope: &Json) -> Vec<String> {
    let mut problems = Vec::new();
    let budgets = case
        .expect
        .get("probes")
        .and_then(|value| value.get("budgets"))
        .cloned();
    let budget = match budgets {
        Some(Json::Obj(items)) => items
            .iter()
            .find(|(key, _)| key == "rust_kernel")
            .map(|(_, value)| value.clone()),
        _ => None,
    };
    let budget = match budget {
        Some(value) => value,
        None => return problems,
    };
    let perf = envelope
        .get("probes")
        .and_then(|value| value.get("performance"))
        .cloned()
        .unwrap_or(Json::obj());
    let measured = match perf.get("ns_per_member_step") {
        Some(value) => value.as_f64(),
        None => None,
    };
    let measured = match measured {
        Some(value) => value,
        None => {
            problems.push("性能探针缺失:测不到每成员每步的纳秒数".to_string());
            return problems;
        }
    };
    let limit = budget.as_f64().unwrap_or(0.0);
    if measured > limit {
        problems.push(format!(
            "性能差距:实测 {:.1} ns/成员/步 > 预算 {:.1} ns/成员/步(ADR-0040 的目标不放水)",
            measured, limit
        ));
    }
    problems
}

use simspace_kernel::jobj;
