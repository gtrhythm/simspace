//! 批量台账 → 一行一个变体的表(开发/报告用的小工具)。
//!
//! 用法:`ledger_table <信封.json>`
//! 读 `simspace-kernel --envelope` 的输出,打印 `probes.ledger` 的逐变体结论。

use simspace_kernel::json::{self, Json};

fn text(value: Option<&Json>) -> String {
    match value {
        Some(Json::Str(text)) => text.clone(),
        Some(Json::Null) | None => "-".to_string(),
        Some(other) => json::to_string(other),
    }
}

fn number(value: Option<&Json>) -> Option<f64> {
    match value {
        Some(Json::Num(number)) => Some(*number),
        Some(Json::Int(number)) => Some(*number as f64),
        _ => None,
    }
}

fn main() -> std::process::ExitCode {
    let path = match std::env::args().nth(1) {
        Some(path) => path,
        None => {
            eprintln!("用法:ledger_table <信封.json>");
            return std::process::ExitCode::from(2);
        }
    };
    let raw = match std::fs::read_to_string(&path) {
        Ok(raw) => raw,
        Err(err) => {
            eprintln!("读不到 {}:{}", path, err);
            return std::process::ExitCode::from(2);
        }
    };
    let envelope = match json::parse(&raw) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("不是合法 JSON:{}", err);
            return std::process::ExitCode::from(2);
        }
    };
    let ledger = envelope
        .get("probes")
        .and_then(|probes| probes.get("ledger"))
        .cloned()
        .unwrap_or(Json::Null);
    let variants = ledger
        .get("variants")
        .and_then(|variants| variants.as_arr())
        .cloned()
        .unwrap_or_default();
    let records = ledger.get("records").cloned().unwrap_or(Json::Null);
    if variants.is_empty() {
        eprintln!("这个信封里没有台账(probes.ledger.variants 是空的)");
        return std::process::ExitCode::from(3);
    }
    println!(
        "{:<16} {:<8} {:<14} {:<14} {:<14} {}",
        "变体", "结论", "量", "值", "阈值", "裕度"
    );
    println!("{}", "-".repeat(92));
    for variant in &variants {
        let id = text(variant.get("id"));
        let rows = records.get(&id).and_then(|rows| rows.as_arr()).cloned();
        let rows = match rows {
            Some(rows) if !rows.is_empty() => rows,
            _ => {
                println!(
                    "{:<16} {:<8} {:<14} {:<14} {:<14} {}",
                    id,
                    "未判",
                    "-",
                    "-",
                    "-",
                    "-"
                );
                continue;
            }
        };
        for row in &rows {
            let witness = row.get("witness");
            let quantity = witness.and_then(|w| w.get("quantity"));
            let value = witness.and_then(|w| number(w.get("value")));
            let threshold = witness.and_then(|w| number(w.get("threshold")));
            let margin = witness.and_then(|w| number(w.get("margin")));
            println!(
                "{:<16} {:<8} {:<14} {:<14} {:<14} {}",
                id,
                text(row.get("conclusion")),
                quantity
                    .map(|q| text(Some(q)))
                    .unwrap_or_else(|| "-".to_string()),
                value.map(|v| format!("{:.6e}", v)).unwrap_or_else(|| "-".into()),
                threshold.map(|v| format!("{:.6e}", v)).unwrap_or_else(|| "-".into()),
                margin.map(|v| format!("{:.6e}", v)).unwrap_or_else(|| "-".into()),
            );
        }
    }
    std::process::ExitCode::SUCCESS
}
