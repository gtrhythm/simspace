//! `material_dsl` —— **材质 DSL 的命令行入口**(校验 · lint · 断言 · 编译)。
//!
//! ```text
//! material_dsl validate <file.material.json>…   # 结构 + lint + 断言
//! material_dsl compile  <file.material.json>…   # 输出旧材质绑定 JSON(渲染器可吃)
//! material_dsl list     <目录>                  # 列目录里的材质与检查结果
//! ```
//!
//! 退出码:`0` 全过 · `1` 有问题 · `2` 用法错。
//!
//! 规格:[`docs/design/material-dsl-spec.md`](../../docs/design/material-dsl-spec.md)。

use std::path::PathBuf;

use simspace_kernel::json::{self, Json};

#[path = "material_dsl/core.rs"]
#[allow(dead_code)]
mod core;

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() < 2 {
        return usage();
    }
    let command = args[0].clone();
    let files: Vec<PathBuf> = args[1..].iter().map(PathBuf::from).collect();
    if files.is_empty() {
        return usage();
    }
    match command.as_str() {
        "validate" => run_validate(&files),
        "compile" => run_compile(&files),
        "list" => run_list(&files),
        _ => usage(),
    }
}

fn usage() -> std::process::ExitCode {
    eprintln!(
        "用法:\n\
         \x20 material_dsl validate <file.material.json>…\n\
         \x20 material_dsl compile  <file.material.json>…\n\
         \x20 material_dsl list     <目录>"
    );
    std::process::ExitCode::from(2)
}

fn run_validate(files: &[PathBuf]) -> std::process::ExitCode {
    let mut issues: Vec<core::Issue> = Vec::new();
    for file in files {
        let path = file.display().to_string();
        let text = match std::fs::read_to_string(file) {
            Ok(text) => text,
            Err(err) => {
                issues.push(core::Issue::new("PARSE_ERROR", &path, format!("读不到:{err}")));
                continue;
            }
        };
        let value = match json::parse(&text) {
            Ok(value) => value,
            Err(err) => {
                issues.push(core::Issue::new("PARSE_ERROR", &path, format!("不是合法 JSON:{err}")));
                continue;
            }
        };
        let mut parse_issues: Vec<core::Issue> = Vec::new();
        let dsl = match core::parse_dsl(&value, &path, &mut parse_issues) {
            Some(dsl) => {
                issues.extend(parse_issues);
                dsl
            }
            None => {
                issues.extend(parse_issues);
                continue;
            }
        };
        core::lint(&dsl, &path, &mut issues);
        core::check_assertions(&dsl, &path, &mut issues);
    }
    for issue in &issues {
        eprintln!(
            "[{code}] {path} · {message}",
            code = issue.code,
            path = issue.path,
            message = issue.message
        );
    }
    if issues.is_empty() {
        println!("✓ {} 份材质全部通过(结构 + lint + 断言)", files.len());
        return std::process::ExitCode::SUCCESS;
    }
    eprintln!("✗ {} 个问题", issues.len());
    std::process::ExitCode::from(1)
}

fn run_compile(files: &[PathBuf]) -> std::process::ExitCode {
    let mut issues: Vec<core::Issue> = Vec::new();
    let mut bindings: Vec<Json> = Vec::new();
    for file in files {
        let path = file.display().to_string();
        let text = match std::fs::read_to_string(file) {
            Ok(text) => text,
            Err(err) => {
                issues.push(core::Issue::new("PARSE_ERROR", &path, format!("读不到:{err}")));
                continue;
            }
        };
        let value = match json::parse(&text) {
            Ok(value) => value,
            Err(err) => {
                issues.push(core::Issue::new("PARSE_ERROR", &path, format!("不是合法 JSON:{err}")));
                continue;
            }
        };
        let mut parse_issues: Vec<core::Issue> = Vec::new();
        let dsl = match core::parse_dsl(&value, &path, &mut parse_issues) {
            Some(dsl) => {
                issues.extend(parse_issues);
                dsl
            }
            None => {
                issues.extend(parse_issues);
                continue;
            }
        };
        core::lint(&dsl, &path, &mut issues);
        for binding in core::compile(&dsl, &path, &mut issues) {
            bindings.push(core::binding_to_json(&binding));
        }
    }
    for issue in &issues {
        eprintln!(
            "[{code}] {path} · {message}",
            code = issue.code,
            path = issue.path,
            message = issue.message
        );
    }
    if issues.is_empty() {
        let mut out = Json::obj();
        out.set("materials", Json::arr(bindings));
        println!("{}", json::to_string_pretty(&out));
        return std::process::ExitCode::SUCCESS;
    }
    eprintln!("✗ {} 个问题(未产出)", issues.len());
    std::process::ExitCode::from(1)
}

fn run_list(files: &[PathBuf]) -> std::process::ExitCode {
    let mut count = 0usize;
    for file in files {
        let path = file.display().to_string();
        let text = match std::fs::read_to_string(file) {
            Ok(text) => text,
            Err(_) => continue,
        };
        let value = match json::parse(&text) {
            Ok(value) => value,
            Err(_) => continue,
        };
        let mut issues: Vec<core::Issue> = Vec::new();
        if let Some(dsl) = core::parse_dsl(&value, &path, &mut issues) {
            core::lint(&dsl, &path, &mut issues);
            let patterns: Vec<String> = dsl
                .layers
                .iter()
                .filter_map(|layer| layer.get("pattern").and_then(|v| v.as_str()))
                .map(|text| text.to_string())
                .collect();
            println!(
                "{} · {} · 图层 {} · 绑定 {}",
                dsl.id,
                path,
                patterns.join("+"),
                dsl.bindings.join(",")
            );
            count += 1;
        }
    }
    println!("—— 共 {count} 份材质");
    std::process::ExitCode::SUCCESS
}
