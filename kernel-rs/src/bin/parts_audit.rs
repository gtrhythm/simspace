//! 零件对账:模型属性 ↔ 零件目录。
//!
//! 读三份文件:
//!   ① **空间定义**(由 [`simspace_kernel::laser`] 现场构造 —— 与仿真跑的是同一份);
//!   ② **零件目录**(`apps/laser-engraver/catalog/parts.json`);
//!   ③ **映射表**(`apps/laser-engraver/catalog/model-map.json`:属性 → 条目 → 规格字段 → 档位)。
//!
//! 对每个属性做一次比对,把结果分成三档:
//!
//! | 档 | 含义 |
//! |---|---|
//! | **对得上** | 模型的值与目录里那条规格**在容差内一致**(厂商标称) |
//! | **推导/设计** | 不做自动比对(推导值或选型决定)—— **必须写清依据**(映射表里的 `note`) |
//! | ⚠ **对不上** | 自动比对**不通过** ⇒ 模型的值与目录对不上 ⇒ 停下来修 |
//!
//! 用法:
//! ```text
//! parts_audit --catalog <parts.json> --map <model-map.json> [--report <audit.md>]
//! ```
//! 退出码:`0` 没有"对不上";`1` 有对不上(逐条列出来);`2` 用法/文件错。

use std::collections::BTreeMap;

use simspace_kernel::json::{self, Json};
use simspace_kernel::laser::{laser_engraver_definition, LaserOptions};

/// 从定义里抽出"属性名 → 值列表"(一个属性名可能在多个成员/对上出现)。
fn collect_attributes(definition: &Json) -> BTreeMap<String, Vec<Json>> {
    let mut out: BTreeMap<String, Vec<Json>> = BTreeMap::new();
    let mut push = |name: &str, value: Json, out: &mut BTreeMap<String, Vec<Json>>| {
        out.entry(name.to_string()).or_default().push(value);
    };
    if let Some(members) = definition.get("members").and_then(|m| m.as_arr()) {
        for member in members {
            if let Some(attrs) = member.get("attrs").and_then(|a| a.as_obj()) {
                for (name, spec) in attrs {
                    if let Some(value) = spec.get("value") {
                        push(name, value.clone(), &mut out);
                    }
                }
            }
        }
    }
    if let Some(attributes) = definition.get("attributes").and_then(|a| a.as_arr()) {
        for attribute in attributes {
            if let (Some(name), Some(value)) = (
                attribute.get("name").and_then(|v| v.as_str()),
                attribute.get("value"),
            ) {
                push(name, value.clone(), &mut out);
            }
        }
    }
    out
}

/// 从目录里抽出"条目 id → specs"。
fn collect_catalog(catalog: &Json) -> BTreeMap<String, Json> {
    let mut out = BTreeMap::new();
    if let Some(categories) = catalog.get("categories").and_then(|c| c.as_arr()) {
        for category in categories {
            if let Some(items) = category.get("items").and_then(|i| i.as_arr()) {
                for item in items {
                    if let (Some(id), Some(specs)) = (
                        item.get("id").and_then(|v| v.as_str()),
                        item.get("specs"),
                    ) {
                        out.insert(id.to_string(), specs.clone());
                    }
                }
            }
        }
    }
    out
}

fn as_number(value: &Json) -> Option<f64> {
    match value {
        Json::Int(number) => Some(*number as f64),
        Json::Num(number) => Some(*number),
        _ => None,
    }
}

fn text_of(value: &Json) -> String {
    match value {
        Json::Str(text) => text.clone(),
        other => json::to_string(other),
    }
}

/// 一条映射的比对结果。
struct Outcome {
    attr: String,
    grade: String,
    status: &'static str,
    detail: String,
    note: String,
    sources: Vec<String>,
}

fn main() -> std::process::ExitCode {
    let mut catalog_path = String::new();
    let mut map_path = String::new();
    let mut report_path = String::new();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut index = 0;
    while index < args.len() {
        match args[index].as_str() {
            "--catalog" => {
                index += 1;
                catalog_path = args.get(index).cloned().unwrap_or_default();
            }
            "--map" => {
                index += 1;
                map_path = args.get(index).cloned().unwrap_or_default();
            }
            "--report" => {
                index += 1;
                report_path = args.get(index).cloned().unwrap_or_default();
            }
            other => {
                eprintln!("不认识的参数:{other}");
                eprintln!(
                    "用法:parts_audit --catalog <parts.json> --map <model-map.json> [--report <audit.md>]"
                );
                return std::process::ExitCode::from(2);
            }
        }
        index += 1;
    }
    if catalog_path.is_empty() || map_path.is_empty() {
        eprintln!("用法:parts_audit --catalog <parts.json> --map <model-map.json> [--report <audit.md>]");
        return std::process::ExitCode::from(2);
    }
    let read = |path: &str| -> Result<Json, String> {
        let text = std::fs::read_to_string(path).map_err(|err| err.to_string())?;
        json::parse(&text).map_err(|err| err.to_string())
    };
    let catalog = match read(&catalog_path) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("读不到目录 {catalog_path}:{err}");
            return std::process::ExitCode::from(2);
        }
    };
    let map = match read(&map_path) {
        Ok(value) => value,
        Err(err) => {
            eprintln!("读不到映射表 {map_path}:{err}");
            return std::process::ExitCode::from(2);
        }
    };
    let definition = laser_engraver_definition(&LaserOptions::default());
    let attributes = collect_attributes(&definition);
    let specs_by_entry = collect_catalog(&catalog);

    let mappings = match map.get("mappings").and_then(|m| m.as_arr()) {
        Some(list) => list.clone(),
        None => {
            eprintln!("映射表里没有 mappings 列表");
            return std::process::ExitCode::from(2);
        }
    };

    let mut outcomes: Vec<Outcome> = Vec::new();
    for entry in &mappings {
        let attr = entry
            .get("attr")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        let grade = entry
            .get("grade")
            .and_then(|v| v.as_str())
            .unwrap_or("estimate")
            .to_string();
        let note = entry
            .get("note")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        let sources: Vec<String> = entry
            .get("sources")
            .and_then(|v| v.as_arr())
            .map(|list| {
                list.iter()
                    .filter_map(|item| item.as_str().map(|text| text.to_string()))
                    .collect()
            })
            .unwrap_or_default();
        let check = match entry.get("check") {
            Some(check) => check.clone(),
            None => Json::Null,
        };
        let check_type = check.get("type").and_then(|v| v.as_str()).unwrap_or("note");

        // ★ 模型里的这个属性,有几个不同的值?(同名属性在多个成员上应当同值)
        let values = attributes.get(&attr).cloned().unwrap_or_default();
        let distinct: Vec<Json> = {
            let mut list: Vec<Json> = Vec::new();
            for value in &values {
                if !list.iter().any(|other| text_of(other) == text_of(value)) {
                    list.push(value.clone());
                }
            }
            list
        };
        if values.is_empty() {
            outcomes.push(Outcome {
                attr,
                grade,
                status: "对不上",
                detail: "模型里没有这个属性(映射表写了,但定义里没有)".to_string(),
                note,
                sources,
            });
            continue;
        }
        let auto = check_type != "note";
        if distinct.len() > 1 && !auto {
            // 同名多值对"推导/设计"类属性是**预期的**(例如四条轴的 travel 各不相同、
            // part_role 每个零件不同)⇒ 不算错,但要写进备注。
            outcomes.push(Outcome {
                attr,
                grade,
                status: "推导/设计",
                detail: format!(
                    "模型里有 {} 个不同的值:{}",
                    distinct.len(),
                    distinct
                        .iter()
                        .map(text_of)
                        .collect::<Vec<String>>()
                        .join(" / ")
                ),
                note,
                sources,
            });
            continue;
        }
        if distinct.len() > 1 && auto {
            outcomes.push(Outcome {
                attr,
                grade,
                status: "对不上",
                detail: format!(
                    "同名属性在模型里有 {} 个不同的值(自动比对的属性必须同值):{}",
                    distinct.len(),
                    distinct
                        .iter()
                        .map(text_of)
                        .collect::<Vec<String>>()
                        .join(" / ")
                ),
                note,
                sources,
            });
            continue;
        }
        let model_value = &distinct[0];

        if check_type == "note" {
            outcomes.push(Outcome {
                attr,
                grade,
                status: "推导/设计",
                detail: "不做自动比对(依据见备注)".to_string(),
                note,
                sources,
            });
            continue;
        }

        let entry_id = check.get("entry").and_then(|v| v.as_str()).unwrap_or("");
        let spec_name = check.get("spec").and_then(|v| v.as_str()).unwrap_or("");
        let scale = check
            .get("scale")
            .and_then(as_number)
            .unwrap_or(1.0);
        if check_type == "tokens" {
            // 模型里的文本是**记号**(birch_plywood / 4040-6063 / aluminum_6063),
            // 目录里是**条目 id + 规格文本**(中文为主)⇒ 每个记号都要在其中出现。
            let normalize = |text: &str| -> String {
                text.to_lowercase()
                    .chars()
                    .map(|c| if c == '-' || c == ' ' { '_' } else { c })
                    .collect()
            };
            let specs_text = specs_by_entry
                .get(entry_id)
                .map(|specs| json::to_string(specs))
                .unwrap_or_default();
            let haystack = format!("{} {}", normalize(entry_id), normalize(&specs_text));
            let mut missing: Vec<String> = Vec::new();
            if let Some(tokens) = check.get("tokens").and_then(|v| v.as_arr()) {
                for token in tokens {
                    let needle = normalize(&text_of(token));
                    if !haystack.contains(&needle) {
                        missing.push(needle);
                    }
                }
            }
            outcomes.push(Outcome {
                attr,
                grade,
                status: if missing.is_empty() { "对得上" } else { "对不上" },
                detail: if missing.is_empty() {
                    format!("记号都能在条目 {entry_id} 里找到")
                } else {
                    format!("条目 {entry_id} 里找不到记号:{}", missing.join(" / "))
                },
                note,
                sources,
            });
            continue;
        }
        if check_type == "id_token" {
            let normalize = |text: &str| -> String {
                text.to_lowercase()
                    .chars()
                    .map(|c| if c == '-' || c == ' ' { '_' } else { c })
                    .collect()
            };
            let needle = normalize(&text_of(model_value));
            let haystack = normalize(entry_id);
            let ok = haystack.contains(&needle) || needle.contains(&haystack);
            outcomes.push(Outcome {
                attr,
                grade,
                status: if ok { "对得上" } else { "对不上" },
                detail: format!("模型记号「{needle}」 vs 条目 id「{haystack}」"),
                note,
                sources,
            });
            continue;
        }
        let specs = match specs_by_entry.get(entry_id) {
            Some(specs) => specs.clone(),
            None => {
                outcomes.push(Outcome {
                    attr,
                    grade,
                    status: "对不上",
                    detail: format!("目录里没有条目 {entry_id}"),
                    note,
                    sources,
                });
                continue;
            }
        };
        let spec_value = match specs.get(spec_name) {
            Some(value) => value.clone(),
            None => {
                outcomes.push(Outcome {
                    attr,
                    grade,
                    status: "对不上",
                    detail: format!("条目 {entry_id} 里没有规格字段 {spec_name}"),
                    note,
                    sources,
                });
                continue;
            }
        };

        let (status, detail) = match check_type {
            "eq" => {
                let tol = check.get("rel_tol").and_then(as_number).unwrap_or(1e-9);
                match (as_number(model_value), as_number(&spec_value)) {
                    (Some(model), Some(spec)) => {
                        let expected = spec * scale;
                        let ok = (expected - model).abs() <= tol * expected.abs().max(1e-12);
                        (
                            if ok { "对得上" } else { "对不上" },
                            format!(
                                "模型 {model:e} vs 目录 {spec:e} × {scale:e} = {expected:e}"
                            ),
                        )
                    }
                    _ => (
                        "对不上",
                        format!(
                            "模型值 {} 与目录值 {} 不是数字",
                            text_of(model_value),
                            text_of(&spec_value)
                        ),
                    ),
                }
            }
            "le" => match (as_number(model_value), as_number(&spec_value)) {
                (Some(model), Some(spec)) => (
                    if model <= spec { "对得上" } else { "对不上" },
                    format!("模型 {model:e} ≤ 目录上限 {spec:e}?"),
                ),
                _ => ("对不上", "不是数字".to_string()),
            },
            "in_range" => match spec_value.as_arr() {
                Some(list) if list.len() == 2 => {
                    let lo = as_number(&list[0]).unwrap_or(f64::NAN) * scale;
                    let hi = as_number(&list[1]).unwrap_or(f64::NAN) * scale;
                    let model = as_number(model_value).unwrap_or(f64::NAN);
                    let ok = model >= lo && model <= hi;
                    (
                        if ok { "对得上" } else { "对不上" },
                        format!("模型 {model:e} ∈ [{lo:e}, {hi:e}]?"),
                    )
                }
                _ => (
                    "对不上",
                    format!("目录字段 {} 不是 [lo, hi]", spec_name),
                ),
            },
            "in_list" => match spec_value.as_arr() {
                Some(list) => {
                    let model = as_number(model_value).unwrap_or(f64::NAN);
                    let items: Vec<f64> = list.iter().filter_map(as_number).map(|v| v * scale).collect();
                    let ok = items.iter().any(|item| (item - model).abs() <= 1e-12 * model.abs().max(1.0));
                    let listed: Vec<String> =
                        items.iter().map(|item| format!("{item:e}")).collect();
                    (
                        if ok { "对得上" } else { "对不上" },
                        format!("模型 {model:e} ∈ [{}]?", listed.join(", ")),
                    )
                }
                None => ("对不上", format!("目录字段 {spec_name} 不是列表")),
            },
            "contains" => {
                let haystack = text_of(&spec_value);
                let needle = text_of(model_value);
                let ok = haystack.contains(&needle) || needle.contains(&haystack);
                (
                    if ok { "对得上" } else { "对不上" },
                    format!("模型「{needle}」 vs 目录「{haystack}」"),
                )
            }
            other => ("对不上", format!("未知的比对方式:{other}")),
        };

        outcomes.push(Outcome {
            attr,
            grade,
            status,
            detail,
            note,
            sources,
        });
    }

    // ---- 输出 ----
    let mut mismatched: Vec<&Outcome> = outcomes.iter().filter(|o| o.status == "对不上").collect();
    let nominal = outcomes.iter().filter(|o| o.status == "对得上").count();
    let derived = outcomes
        .iter()
        .filter(|o| o.status == "推导/设计")
        .count();
    println!("属性条目:{}", outcomes.len());
    println!("  对得上(厂商标称):{nominal}");
    println!("  推导/设计:{derived}");
    println!("  ⚠ 对不上:{}", mismatched.len());
    for outcome in &mismatched {
        println!(
            "    ⚠ {} —— {}",
            outcome.attr, outcome.detail
        );
    }

    if !report_path.is_empty() {
        let mut report = String::new();
        report.push_str("# 零件对账报告(模型属性 ↔ 零件目录)\n\n");
        report.push_str(
            "> **生成物**:`kernel-rs/src/bin/parts_audit.rs` 自动生成(别手改)。\n\
             > 数据来源:[`model-map.json`](./model-map.json)(映射)· [`parts.json`](./parts.json)(目录)·\n\
             > 空间定义(与仿真跑的是同一份,由 `laser::laser_engraver_definition` 现场构造)。\n\n",
        );
        report.push_str(&format!(
            "**结论**:属性条目 {} 条 —— 对得上(厂商标称)**{nominal}** · 推导/设计 **{derived}** · ⚠ 对不上 **{}**\n\n",
            outcomes.len(),
            mismatched.len()
        ));
        report.push_str("| 属性 | 档位 | 比对 | 目录条目 | 依据 / 备注 |\n|---|---|---|---|---|\n");
        for outcome in &outcomes {
            let entries = if outcome.sources.is_empty() {
                "—".to_string()
            } else {
                outcome
                    .sources
                    .iter()
                    .map(|id| format!("`{id}`"))
                    .collect::<Vec<String>>()
                    .join(" · ")
            };
            let note = if outcome.note.is_empty() {
                outcome.detail.clone()
            } else {
                outcome.note.clone()
            };
            report.push_str(&format!(
                "| `{}` | {} | {} | {} | {} |\n",
                outcome.attr,
                outcome.grade,
                outcome.status,
                entries,
                note.replace('|', "/")
            ));
        }
        report.push_str("\n---\n\n");
        report.push_str(
            "> **档位**:`nominal` 厂商标称 · `derived` 由标称值推导(备注里有算式)· \
             `estimate` 工程估算(备注里有理由与保守方向)· `design` 选型决定。\n",
        );
        if let Err(err) = std::fs::write(&report_path, report) {
            eprintln!("写不了报告 {report_path}:{err}");
            return std::process::ExitCode::from(2);
        }
        println!("报告写好了:{report_path}");
    }

    if mismatched.is_empty() {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::from(1)
    }
}
