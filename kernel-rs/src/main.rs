//! SimSpace 内核(Rust)—— 命令行入口。
//!
//! 用法:
//!
//! ```text
//! simspace-kernel --request <file.json> --envelope [--registry <dir>]
//! simspace-kernel --library list|describe|search|manifest|check|usage [...]
//! ```
//!
//! 退出码就是四态:0 成立 · 1 不成立 · 2 非法定义 · 3 预算耗尽(判不了)· 4 崩溃。
//!
//! 依据:ADR-0040(内核 = Rust;扩展边界 = 稳定 C ABI)· ADR-0043(外部扩展的装载面)·
//! [`../../conformance/envelope.md`](../../conformance/envelope.md)(信封契约)·
//! [`../../docs/design/agent-library-query-surface.md`](../../docs/design/agent-library-query-surface.md)
//! (库查询面 + 按条目实际调用台账)。
//!
//! ⚠ 本文件是**薄壳**:只做参数解析 + 调 [`simspace_kernel::envelope::run_request`] + 退出码。

use std::process::ExitCode;

use simspace_kernel::{envelope, ext, json};
use simspace_kernel::fixtures;

const USAGE: &str = "\
用法:
  simspace-kernel --request <file.json> [--envelope] [--registry <目录>]
  simspace-kernel --library list [--json]              列出库里有什么(每条一句话描述)
  simspace-kernel --library describe <id[@版本]> [--json]
  simspace-kernel --library search <串> [--json]        检索(id / 描述 / 读写集)
  simspace-kernel --library manifest [--json]           机读清单(含 manifest_hash)
  simspace-kernel --library check                      注册表 ⇄ 清单 逐条对账(机检)
  simspace-kernel --library usage --request <file.json> [--json]
                                                      按条目的**实际调用台账** + 声明对账";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    let mut request_path: Option<String> = None;
    let mut registry_dir: Option<String> = None;
    let mut machine_readable = false;
    let mut library_command: Option<String> = None;
    let mut library_args: Vec<String> = Vec::new();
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
            "--library" => {
                index += 1;
                if index >= args.len() {
                    eprintln!("--library 需要一个子命令(list|describe|search|manifest|check|usage)");
                    return ExitCode::from(2);
                }
                library_command = Some(args[index].clone());
            }
            "--envelope" => machine_readable = true,
            "--json" => machine_readable = true,
            "--version" => {
                println!("simspace-kernel {} (abi {})", env!("CARGO_PKG_VERSION"), ext::SIMSPACE_ABI_VERSION);
                return ExitCode::SUCCESS;
            }
            "--help" | "-h" => {
                println!("{}", USAGE);
                return ExitCode::SUCCESS;
            }
            other => {
                // `--library` 的**位置参数**(describe 的 id、search 的串)——不是错误。
                if library_command.is_some() {
                    library_args.push(other.to_string());
                } else {
                    eprintln!("不认识的参数:{}", other);
                    return ExitCode::from(2);
                }
            }
        }
        index += 1;
    }

    // ★ `--library`:查询面(纯增)—— 不带 `--request` 也能用。
    if let Some(command) = library_command {
        return run_library(&command, &library_args, machine_readable, request_path, registry_dir);
    }

    let path = match request_path {
        Some(path) => path,
        None => {
            eprintln!("{}", USAGE);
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

// =============================================================================
// 库查询面(`--library`)
// =============================================================================
//
// ★ **纯增**:内核语义零改动;既有命令与信封**逐字节不变**。
// ★ 描述面来自 [`fixtures::library_manifest`] —— **唯一真源**;
//   注册表的 `Registration.summary` 从同一张表取 ⇒ 两者不会漂。

/// 一条库条目的**机读形态**。
fn library_entry_json(entry: &fixtures::LibraryEntry) -> json::Json {
    use json::Json;
    let reads = match entry.reads {
        Some(names) => Json::Arr(names.iter().map(|name| Json::from_str(name)).collect()),
        None => Json::Null,
    };
    let writes = match entry.writes {
        Some(names) => Json::Arr(names.iter().map(|name| Json::from_str(name)).collect()),
        None => Json::Null,
    };
    let mut obj = Json::obj();
    obj.set("id", Json::from_str(entry.id));
    obj.set("version", Json::from_str(entry.version));
    obj.set("kind", Json::from_i64(entry.kind as i64));
    obj.set("kind_name", Json::from_str(fixtures::library_kind_name(entry.kind)));
    obj.set("summary", Json::from_str(entry.summary));
    obj.set("scope", Json::from_str(entry.scope));
    obj.set("reads", reads);
    obj.set("writes", writes);
    obj.set("spec", Json::from_str(entry.spec));
    obj
}

/// 清单的**规范化 JSON**(指纹的口径:键按码点升序、无多余空白)。
fn manifest_payload(entries: &[fixtures::LibraryEntry]) -> json::Json {
    let mut payload = json::Json::obj();
    payload.set("format", json::Json::from_str("simspace-library/1.0"));
    payload.set(
        "entries",
        json::Json::Arr(entries.iter().map(library_entry_json).collect()),
    );
    payload
}

fn run_library(
    command: &str,
    args: &[String],
    machine_readable: bool,
    request_path: Option<String>,
    registry_dir: Option<String>,
) -> ExitCode {
    use json::Json;
    let entries = fixtures::library_manifest();
    let registry = match registry_dir {
        None => fixtures::make_registry(),
        Some(ref dir) => {
            match simspace_kernel::registry::build_registry_with_externals(std::path::Path::new(dir)) {
                Ok((registry, _)) => registry,
                Err(err) => {
                    eprintln!("装不了外部扩展:{}", err);
                    return ExitCode::from(2);
                }
            }
        }
    };
    match command {
        "list" => {
            if machine_readable {
                let mut list = Json::obj();
                list.set("count", Json::from_i64(entries.len() as i64));
                list.set(
                    "entries",
                    Json::Arr(entries.iter().map(library_entry_json).collect()),
                );
                println!("{}", json::to_string_pretty(&list));
            } else {
                for entry in &entries {
                    println!(
                        "{:<28} {:<9} {}",
                        format!("{}@{}", entry.id, entry.version),
                        fixtures::library_kind_name(entry.kind),
                        entry.summary
                    );
                }
                println!("{}", "-".repeat(78));
                println!("共 {} 条(描述面 = `simspace-library/1.0`)", entries.len());
            }
            ExitCode::SUCCESS
        }
        "describe" => {
            let wanted = match args.first() {
                Some(text) => text.clone(),
                None => {
                    eprintln!("--library describe 需要一个 id(或 id@版本)");
                    return ExitCode::from(2);
                }
            };
            let (want_id, want_version) = match wanted.split_once('@') {
                Some((id, version)) => (id.to_string(), Some(version.to_string())),
                None => (wanted.clone(), None),
            };
            let found: Vec<&fixtures::LibraryEntry> = entries
                .iter()
                .filter(|entry| {
                    entry.id == want_id
                        && match &want_version {
                            None => true,
                            Some(version) => entry.version == *version,
                        }
                })
                .collect();
            if found.is_empty() {
                eprintln!("库里没有这条:{}", wanted);
                return ExitCode::from(1);
            }
            if machine_readable {
                let mut list = Json::obj();
                list.set(
                    "entries",
                    Json::Arr(found.iter().map(|entry| library_entry_json(entry)).collect()),
                );
                println!("{}", json::to_string_pretty(&list));
            } else {
                for entry in found {
                    println!("{}@{}", entry.id, entry.version);
                    println!("  类型     : {}", fixtures::library_kind_name(entry.kind));
                    println!("  描述     : {}", entry.summary);
                    println!("  适用范围 : {}", entry.scope);
                    match entry.reads {
                        Some(names) => println!("  读集     : {}", names.join(" ")),
                        None => println!("  读集     : (由空间定义声明)"),
                    }
                    match entry.writes {
                        Some(names) => println!("  写集     : {}", names.join(" ")),
                        None => println!("  写集     : (由空间定义声明)"),
                    }
                    println!(
                        "  规格出处 : {}",
                        if entry.spec.is_empty() {
                            "⚠ 无规格(注册表与 conformance/fixtures.md 漂移)"
                        } else {
                            entry.spec
                        }
                    );
                }
            }
            ExitCode::SUCCESS
        }
        "search" => {
            let keyword = match args.first() {
                Some(text) => text.to_lowercase(),
                None => {
                    eprintln!("--library search 需要一个检索串");
                    return ExitCode::from(2);
                }
            };
            let hits: Vec<&fixtures::LibraryEntry> = entries
                .iter()
                .filter(|entry| {
                    let haystack = format!(
                        "{}@{} {} {} {}",
                        entry.id,
                        entry.version,
                        entry.summary,
                        entry.reads.map(|names| names.join(" ")).unwrap_or_default(),
                        entry.writes.map(|names| names.join(" ")).unwrap_or_default(),
                    )
                    .to_lowercase();
                    haystack.contains(&keyword)
                })
                .collect();
            if machine_readable {
                let mut list = Json::obj();
                list.set("query", Json::from_str(&keyword));
                list.set("count", Json::from_i64(hits.len() as i64));
                list.set(
                    "entries",
                    Json::Arr(hits.iter().map(|entry| library_entry_json(entry)).collect()),
                );
                println!("{}", json::to_string_pretty(&list));
            } else if hits.is_empty() {
                // ★ **查不到不是错误** —— 与讨论稿 §6 P1 的验收口径一致。
                println!("没有命中:{}", keyword);
            } else {
                for entry in &hits {
                    println!(
                        "{:<28} {:<9} {}",
                        format!("{}@{}", entry.id, entry.version),
                        fixtures::library_kind_name(entry.kind),
                        entry.summary
                    );
                }
                println!("{}", "-".repeat(78));
                println!("命中 {} 条", hits.len());
            }
            ExitCode::SUCCESS
        }
        "manifest" => {
            let payload = manifest_payload(&entries);
            let hash = simspace_kernel::canonical::canonical_hash(&payload);
            let mut out = payload.clone();
            out.set("manifest_hash", Json::from_str(&hash));
            out.set("count", Json::from_i64(entries.len() as i64));
            println!("{}", json::to_string_pretty_sorted(&out));
            ExitCode::SUCCESS
        }
        "check" => {
            // ★ **机检**:注册表 ⇄ 清单 逐条对账(注册表多 / 清单多 / kind 不符 / 描述为空)。
            // ★ 并且:**规格漂移**由 `conformance/fixtures.md` **实测**得出
            //   (不是靠清单里手写的 `spec` 字段自证)⇒ 清单字段与规格文件必须对上。
            let mut problems: Vec<String> = Vec::new();
            let mut drift: Vec<String> = Vec::new();
            let registry_entries = registry.entries();
            for registration in &registry_entries {
                match fixtures::library_entry(&registration.id, &registration.version) {
                    None => problems.push(format!(
                        "注册表有、清单没有:{}@{}",
                        registration.id, registration.version
                    )),
                    Some(entry) => {
                        if entry.kind != registration.kind {
                            problems.push(format!(
                                "kind 不一致:{}@{} 注册表={} 清单={}",
                                registration.id,
                                registration.version,
                                fixtures::library_kind_name(registration.kind),
                                fixtures::library_kind_name(entry.kind)
                            ));
                        }
                        if registration.summary != entry.summary {
                            problems.push(format!(
                                "描述不一致:{}@{}",
                                registration.id, registration.version
                            ));
                        }
                        if entry.summary.is_empty() {
                            problems.push(format!(
                                "描述面是空的:{}@{}",
                                registration.id, registration.version
                            ));
                        }
                    }
                }
            }
            for entry in &entries {
                if registry.get(entry.id, entry.version).is_none() {
                    problems.push(format!(
                        "清单有、注册表没有:{}@{}",
                        entry.id, entry.version
                    ));
                }
            }
            // ---- 规格漂移:拿 `conformance/fixtures.md` **实测** ----
            let spec_path = find_repo_root()
                .map(|root| root.join("conformance").join("fixtures.md"));
            let spec_text = spec_path
                .as_ref()
                .and_then(|path| std::fs::read_to_string(path).ok());
            if let Some(text) = &spec_text {
                for entry in &entries {
                    let present = spec_has_entry(text, entry.id, entry.version);
                    if present && entry.spec.is_empty() {
                        problems.push(format!(
                            "清单说『无规格』,但规格文件里有这条:{}@{}",
                            entry.id, entry.version
                        ));
                    }
                    if !present && !entry.spec.is_empty() {
                        problems.push(format!(
                            "清单说规格在 {},但规格文件里查不到:{}@{}",
                            entry.spec, entry.id, entry.version
                        ));
                    }
                    if !present {
                        drift.push(format!(
                            "{}@{} —— 注册表里有,conformance/fixtures.md 里**没有条目**",
                            entry.id, entry.version
                        ));
                    }
                }
            }
            let mut report = Json::obj();
            report.set("registry_entries", Json::from_i64(registry_entries.len() as i64));
            report.set("manifest_entries", Json::from_i64(entries.len() as i64));
            report.set("problems", Json::Arr(problems.iter().map(|p| Json::from_str(p)).collect()));
            report.set("spec_drift", Json::Arr(drift.iter().map(|p| Json::from_str(p)).collect()));
            report.set(
                "spec_file_checked",
                match &spec_text {
                    Some(_) => Json::Bool(true),
                    None => Json::Bool(false),
                },
            );
            report.set("ok", Json::Bool(problems.is_empty()));
            println!("{}", json::to_string_pretty(&report));
            if problems.is_empty() {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(1)
            }
        }
        "usage" => {
            // ★ **按条目的实际调用台账** + **声明台账 ⇄ 实际调用**的对账。
            let path = match request_path {
                Some(path) => path,
                None => {
                    eprintln!("--library usage 需要 --request <文件>");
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
            ext::ledger::reset();
            let envelope = match registry_dir {
                None => envelope::run_request(&request),
                Some(ref dir) => {
                    let (registry, _loaded) =
                        match simspace_kernel::registry::build_registry_with_externals(
                            std::path::Path::new(dir),
                        ) {
                            Ok(pair) => pair,
                            Err(err) => {
                                eprintln!("装不了外部扩展:{}", err);
                                return ExitCode::from(2);
                            }
                        };
                    envelope::run_request_with(&request, &registry)
                }
            };
            let ledger = ext::ledger::snapshot();
            // **声明台账** = 出处里的 `extensions`(定义里声明的 `impl` 引用)。
            let declared: Vec<(String, String)> = envelope
                .get("provenance")
                .and_then(|value| value.get("extensions"))
                .and_then(|value| value.as_arr())
                .map(|items| {
                    items
                        .iter()
                        .map(|item| {
                            (
                                item.get("id")
                                    .and_then(|v| v.as_str())
                                    .unwrap_or("")
                                    .to_string(),
                                item.get("version")
                                    .and_then(|v| v.as_str())
                                    .unwrap_or("")
                                    .to_string(),
                            )
                        })
                        .collect()
                })
                .unwrap_or_default();
            let mut called = Vec::new();
            for entry in &ledger {
                called.push(entry);
            }
            let mut unused: Vec<String> = Vec::new();
            for (id, version) in &declared {
                let hits = ledger
                    .iter()
                    .find(|entry| entry.id == *id && entry.version == *version)
                    .map(|entry| entry.calls)
                    .unwrap_or(0);
                if hits == 0 {
                    unused.push(format!("{}@{}", id, version));
                }
            }
            let mut undeclared: Vec<String> = Vec::new();
            for entry in &ledger {
                let key = (entry.id.clone(), entry.version.clone());
                if !declared.contains(&key) {
                    undeclared.push(format!("{}@{}", entry.id, entry.version));
                }
            }
            let mut report = Json::obj();
            report.set(
                "declared",
                Json::Arr(
                    declared
                        .iter()
                        .map(|(id, version)| {
                            let mut item = Json::obj();
                            item.set("id", Json::from_str(id));
                            item.set("version", Json::from_str(version));
                            item
                        })
                        .collect(),
                ),
            );
            report.set(
                "called",
                Json::Arr(
                    called
                        .iter()
                        .map(|entry| {
                            let mut item = Json::obj();
                            item.set("id", Json::from_str(&entry.id));
                            item.set("version", Json::from_str(&entry.version));
                            item.set(
                                "kind",
                                Json::from_str(fixtures::library_kind_name(entry.kind)),
                            );
                            item.set("calls", Json::from_i64(entry.calls as i64));
                            item.set("failures", Json::from_i64(entry.failures as i64));
                            item
                        })
                        .collect(),
                ),
            );
            report.set(
                "declared_but_unused",
                Json::Arr(unused.iter().map(|text| Json::from_str(text)).collect()),
            );
            report.set(
                "called_but_undeclared",
                Json::Arr(undeclared.iter().map(|text| Json::from_str(text)).collect()),
            );
            report.set(
                "run_exit_code",
                Json::from_i64(
                    envelope
                        .get("exit_code")
                        .and_then(|v| v.as_i64())
                        .unwrap_or(0),
                ),
            );
            println!("{}", json::to_string_pretty(&report));
            ExitCode::SUCCESS
        }
        other => {
            eprintln!("不认识的 --library 子命令:{}\n{}", other, USAGE);
            ExitCode::from(2)
        }
    }
}

/// 仓库根(向上找 `conformance/` 目录)—— 用来定位 `conformance/fixtures.md`。
///
/// 找不到 ⇒ 返回 `None` ⇒ `--library check` 跳过"规格实测"那一段
/// (**如实标注** `spec_file_checked: false`,不装作查过了)。
fn find_repo_root() -> Option<std::path::PathBuf> {
    let mut current = std::env::current_dir().ok();
    while let Some(dir) = current {
        if dir.join("conformance").join("cases").is_dir() {
            return Some(dir);
        }
        current = dir.parent().map(|parent| parent.to_path_buf());
    }
    None
}

/// 规格文件里**有没有这条**(`id@version` 优先;退化到"`id`"出现在代码段里)。
fn spec_has_entry(text: &str, id: &str, version: &str) -> bool {
    if text.contains(&format!("{}@{}", id, version)) {
        return true;
    }
    text.contains(&format!("`{}`", id))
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
