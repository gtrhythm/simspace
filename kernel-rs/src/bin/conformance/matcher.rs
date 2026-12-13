//! 跑测器的**匹配语义** —— 照 [`conformance/run.py`](../../../conformance/run.py) 逐条搬。
//!
//! ⚠ 这里的每一条规则都**不能走样**:跑测器走样 ⇒ 套件**假绿**。
//! 四条最容易错的:
//! * 对象是**子集**匹配(期望里没写的键**不比**);
//! * 数组:期望项都带 `key` ⇒ 按 `key` 配对;否则按位置比且**长度必须相等**;
//! * 布尔**不等于**数字(`True == 1` 是 Python 的陷阱);
//! * `$exists: false` 表示"**不许有**这个键"。

use simspace_kernel::json::Json;

use crate::regex;

/// 差分对拍/快照比对时**允许不同**的路径(与语义无关的易变量)。
/// `*` 匹配一段(不含点)—— 台账里每个变体的 `wall_seconds` 都在这一类里。
pub const VOLATILE_PATHS: &[&str] = &[
    "$.summary.budget_used.wall_seconds",
    "$.probes.performance",
    "$.probes.hot_loop",
    "$.probes.ledger.budget_used.*.wall_seconds",
    // ★ `kernel_issued` = 信封内容(含上面那些**易变量**)的签名 ⇒ **逐次运行都不同**
    //   ⇒ 它**不能**当"内容一致"的判据(否则 conformance 永远红)⇒ 列为易变量。
    //   ★ 语义一致性由**其余字段逐字段比对**保证(这才是快照比对的真判据)。
    "$.kernel_issued",
];

/// 错误信封的**全部**字段(常设检查:有错误信封的用例必须逐字段钉住)。
pub const ERROR_FIELDS: [&str; 7] = [
    "category",
    "code",
    "location",
    "reason",
    "witness",
    "suggestion",
    "detail",
];

// ---- Python 口径的 repr / str(失配明细里要用) --------------------------------

/// 浮点的 Python `repr` 口径(最短往返 + 指数写法与 Python 一致)。
pub fn py_float_repr(value: f64) -> String {
    if value.is_nan() {
        return "nan".to_string();
    }
    if value.is_infinite() {
        return if value > 0.0 { "inf" } else { "-inf" }.to_string();
    }
    if value == 0.0 {
        return if value.is_sign_negative() {
            "-0.0".to_string()
        } else {
            "0.0".to_string()
        };
    }
    // Rust 的 `{:e}` 给的是**最短往返**的科学写法("4.999e-4")⇒ 拆成尾数与指数。
    let scientific = format!("{:e}", value);
    let (mantissa, exponent) = scientific
        .split_once('e')
        .unwrap_or((scientific.as_str(), "0"));
    let exponent: i32 = exponent.parse().unwrap_or(0);
    let negative = mantissa.starts_with('-');
    let digits: String = mantissa.chars().filter(|c| c.is_ascii_digit()).collect();
    let digits = digits.trim_end_matches('0');
    let digits = if digits.is_empty() { "0" } else { digits };
    let sign = if negative { "-" } else { "" };
    // Python:指数 < -4 或 ≥ 16 ⇒ 科学写法;否则定点写法。
    if exponent < -4 || exponent >= 16 {
        let head = &digits[..1];
        let tail = if digits.len() > 1 { &digits[1..] } else { "" };
        let tail = if tail.is_empty() {
            String::new()
        } else {
            format!(".{}", tail)
        };
        let exp_sign = if exponent < 0 { '-' } else { '+' };
        format!("{}{}e{}{}{:02}", sign, head, tail, exp_sign, exponent.abs())
    } else {
        let point = exponent + 1; // 小数点前有几位
        let mut out = String::new();
        if point <= 0 {
            out.push_str("0.");
            for _ in 0..(-point) {
                out.push('0');
            }
            out.push_str(digits);
        } else if (point as usize) >= digits.len() {
            out.push_str(digits);
            for _ in 0..(point as usize - digits.len()) {
                out.push('0');
            }
            out.push_str(".0");
        } else {
            out.push_str(&digits[..point as usize]);
            out.push('.');
            out.push_str(&digits[point as usize..]);
        }
        format!("{}{}", sign, out)
    }
}

/// Python 的 `str()` 口径(用于"把值取成字符串"的场合)。
pub fn py_str(value: &Json) -> String {
    match value {
        Json::Null => "None".to_string(),
        Json::Bool(true) => "True".to_string(),
        Json::Bool(false) => "False".to_string(),
        Json::Int(i) => i.to_string(),
        Json::Num(n) => py_float_repr(*n),
        Json::Str(s) => s.clone(),
        other => py_repr(other),
    }
}

/// Python 的 `repr()` 口径(失配明细里显示值)。
pub fn py_repr(value: &Json) -> String {
    match value {
        Json::Null => "None".to_string(),
        Json::Bool(true) => "True".to_string(),
        Json::Bool(false) => "False".to_string(),
        Json::Int(i) => i.to_string(),
        Json::Num(n) => py_float_repr(*n),
        Json::Str(s) => py_repr_str(s),
        Json::Arr(items) => {
            let parts: Vec<String> = items.iter().map(py_repr).collect();
            format!("[{}]", parts.join(", "))
        }
        Json::Obj(items) => {
            let parts: Vec<String> = items
                .iter()
                .map(|(key, item)| format!("{}: {}", py_repr_str(key), py_repr(item)))
                .collect();
            format!("{{{}}}", parts.join(", "))
        }
        Json::Raw(text) => text.clone(),
    }
}

fn py_repr_str(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::new();
    out.push(quote);
    for c in text.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => {
                out.push('\\');
                out.push(c);
            }
            c if (c as u32) < 0x20 => out.push_str(&format!("\\x{:02x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

// ---- 相等 -------------------------------------------------------------------

/// 值的相等:**布尔与数字要分开**(Python 的 `True == 1` 是陷阱);数字按数值比。
pub fn equal(left: &Json, right: &Json) -> bool {
    match (left, right) {
        (Json::Bool(a), Json::Bool(b)) => a == b,
        (Json::Bool(_), _) | (_, Json::Bool(_)) => false,
        (Json::Int(a), Json::Int(b)) => a == b,
        (Json::Int(a), Json::Num(b)) | (Json::Num(b), Json::Int(a)) => (*a as f64) == *b,
        (Json::Num(a), Json::Num(b)) => a == b,
        (Json::Str(a), Json::Str(b)) => a == b,
        (Json::Null, Json::Null) => true,
        (Json::Arr(a), Json::Arr(b)) => {
            a.len() == b.len() && a.iter().zip(b.iter()).all(|(x, y)| equal(x, y))
        }
        (Json::Obj(a), Json::Obj(b)) => {
            if a.len() != b.len() {
                return false;
            }
            a.iter().all(|(key, value)| match right.get(key) {
                Some(other) => equal(value, other),
                None => false,
            })
        }
        _ => false,
    }
}

/// **严格**相等(键集合也要一样)—— 错误明细的逐字段比对用它。
pub fn deep_equal(left: &Json, right: &Json) -> bool {
    match (left, right) {
        (Json::Obj(a), Json::Obj(b)) => {
            if a.len() != b.len() {
                return false;
            }
            a.iter().all(|(key, value)| match right.get(key) {
                Some(other) => deep_equal(value, other),
                None => false,
            })
        }
        (Json::Arr(a), Json::Arr(b)) => {
            a.len() == b.len() && a.iter().zip(b.iter()).all(|(x, y)| deep_equal(x, y))
        }
        _ => equal(left, right),
    }
}

/// JSON 值的类型名(与 Python `_type_name` 同名同义)。
pub fn type_name(value: &Json) -> &'static str {
    match value {
        Json::Null => "null",
        Json::Bool(_) => "boolean",
        Json::Int(_) | Json::Num(_) => "number",
        Json::Str(_) => "string",
        Json::Arr(_) => "array",
        Json::Obj(_) => "object",
        Json::Raw(_) => "unknown",
    }
}

/// 数值口径(Python 里 `bool` 也是 `int` ⇒ `$gte`/`$lte` 对布尔按数看)。
fn as_number(value: &Json) -> Option<f64> {
    match value {
        Json::Int(i) => Some(*i as f64),
        Json::Num(n) => Some(*n),
        Json::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
        _ => None,
    }
}

// ---- 派生视图 ----------------------------------------------------------------

/// 信封 + 派生字段 ⇒ 期望要匹配的那棵树。
pub fn build_view(envelope: &Json) -> Json {
    let mut view = envelope.clone();
    let records: Vec<Json> = envelope
        .get("records")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();

    view.set("records_count", Json::from_i64(records.len() as i64));
    view.set(
        "records",
        Json::Arr(records.iter().map(record_view).collect()),
    );

    // 槽位的并集 + "每条记录的槽位是否一样"
    let mut slots: Vec<String> = Vec::new();
    let mut uniform = true;
    for record in &records {
        let names: Vec<String> = record
            .as_obj()
            .map(|items| items.iter().map(|(key, _)| key.clone()).collect())
            .unwrap_or_default();
        let same = !slots.is_empty() && names.len() == slots.len()
            && names.iter().all(|name| slots.iter().any(|s| s == name));
        if !same {
            uniform = false;
        }
        for name in names {
            if !slots.iter().any(|s| *s == name) {
                slots.push(name);
            }
        }
    }
    slots.sort();
    view.set(
        "record_slots",
        Json::Arr(slots.iter().map(|s| Json::Str(s.clone())).collect()),
    );
    view.set("record_slots_uniform", Json::Bool(uniform));

    // 三态计数(键固定为三个;其它结论会追加新键)
    let mut counts: Vec<(String, i64)> = vec![
        ("成立".to_string(), 0),
        ("不成立".to_string(), 0),
        ("判不了".to_string(), 0),
    ];
    for record in &records {
        let conclusion = record.get("conclusion");
        let key = match conclusion {
            Some(Json::Str(text)) => text.clone(),
            Some(other) => py_str(other),
            None => "None".to_string(),
        };
        match counts.iter_mut().find(|(name, _)| *name == key) {
            Some(entry) => entry.1 += 1,
            None => counts.push((key, 1)),
        }
    }
    view.set(
        "conclusion_counts",
        Json::Obj(
            counts
                .into_iter()
                .map(|(name, count)| (name, Json::from_i64(count)))
                .collect(),
        ),
    );

    let summary = envelope.get("summary").cloned().unwrap_or(Json::obj());
    let failures: Vec<Json> = summary
        .get("failures")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    view.set("failure_codes", sorted_unique_strings(&failures, "code"));
    view.set(
        "failure_categories",
        sorted_unique_strings(&failures, "category"),
    );

    let events: Vec<Json> = envelope
        .get("events")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    view.set("events_count", Json::from_i64(events.len() as i64));
    view.set(
        "event_kinds",
        Json::Arr(
            events
                .iter()
                .map(|event| Json::Str(py_str(event.get("kind").unwrap_or(&Json::Null))))
                .collect(),
        ),
    );

    let order: Vec<Json> = envelope
        .get("execution_order")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    let mut functions: Vec<String> = Vec::new();
    for entry in &order {
        let name = py_str(entry.get("function").unwrap_or(&Json::Null));
        if !functions.contains(&name) {
            functions.push(name);
        }
    }
    view.set(
        "execution_order_functions",
        Json::Arr(functions.iter().map(|s| Json::Str(s.clone())).collect()),
    );
    view.set("execution_order_length", Json::from_i64(order.len() as i64));

    let degradations = summary
        .get("degradations")
        .and_then(|v| v.as_arr())
        .map(|v| v.len())
        .unwrap_or(0);
    view.set("degradations_count", Json::from_i64(degradations as i64));

    let mut probes = envelope.get("probes").cloned().unwrap_or(Json::obj());
    let snapshots = probes
        .get("snapshots")
        .and_then(|v| v.as_arr())
        .map(|v| v.len())
        .unwrap_or(0);
    view.set("snapshots_count", Json::from_i64(snapshots as i64));

    let state_records = probes.get("state_records").and_then(|v| v.as_arr()).cloned();
    if let Some(records) = state_records {
        let mapped: Vec<Json> = records
            .iter()
            .map(|record| {
                let mut copy = record.clone();
                let key = format!(
                    "{}@{}",
                    py_str(record.get("name").unwrap_or(&Json::Null)),
                    py_str(record.get("owner").unwrap_or(&Json::Null))
                );
                copy.set("key", Json::Str(key));
                copy
            })
            .collect();
        probes.set("state_records", Json::Arr(mapped));
        view.set("probes", probes.clone());
    }

    add_ledger_view(&mut view, probes.get("ledger"));
    view
}

/// 记录视图:把见证点里的 `target` 提到记录顶层(并给一个 `key`)。
fn record_view(record: &Json) -> Json {
    let mut out = record.clone();
    let witness = record.get("witness").cloned().unwrap_or(Json::obj());
    let target = witness.get("target").cloned();
    if let Some(target) = target {
        if !target.is_null() {
            out.set("target", target.clone());
            out.set("key", target);
        }
    }
    out
}

fn sorted_unique_strings(items: &[Json], key: &str) -> Json {
    let mut names: Vec<String> = Vec::new();
    for item in items {
        let name = py_str(item.get(key).unwrap_or(&Json::Null));
        if !names.contains(&name) {
            names.push(name);
        }
    }
    names.sort();
    Json::Arr(names.into_iter().map(Json::Str).collect())
}

/// **批量台账**的派生视图(让期望好写;字段都是从台账算出来的)。
fn add_ledger_view(view: &mut Json, ledger: Option<&Json>) {
    let ledger = match ledger {
        Some(ledger) if matches!(ledger, Json::Obj(_)) => ledger,
        _ => return,
    };
    let rows: Vec<Json> = ledger
        .get("rows")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    let unjudged: Vec<Json> = ledger
        .get("unjudged")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();
    let variants: Vec<Json> = ledger
        .get("variants")
        .and_then(|v| v.as_arr())
        .cloned()
        .unwrap_or_default();

    let mut top_keys: Vec<String> = ledger
        .as_obj()
        .map(|items| items.iter().map(|(key, _)| key.clone()).collect())
        .unwrap_or_default();
    top_keys.sort();
    view.set(
        "ledger_top_keys",
        Json::Arr(top_keys.iter().map(|s| Json::Str(s.clone())).collect()),
    );
    view.set("ledger_rows_count", Json::from_i64(rows.len() as i64));
    view.set("ledger_unjudged_count", Json::from_i64(unjudged.len() as i64));
    view.set("ledger_variants_count", Json::from_i64(variants.len() as i64));
    view.set(
        "ledger_variant_ids",
        Json::Arr(
            variants
                .iter()
                .map(|item| item.get("id").cloned().unwrap_or(Json::Null))
                .collect(),
        ),
    );

    let row_keys = keys_of(rows.first());
    let unjudged_keys = keys_of(unjudged.first());
    view.set(
        "ledger_row_keys",
        Json::Arr(row_keys.iter().map(|s| Json::Str(s.clone())).collect()),
    );
    view.set(
        "ledger_unjudged_keys",
        Json::Arr(unjudged_keys.iter().map(|s| Json::Str(s.clone())).collect()),
    );
    view.set(
        "ledger_rows_uniform",
        Json::Bool(rows.iter().all(|row| keys_of(Some(row)) == row_keys)),
    );
    view.set(
        "ledger_unjudged_uniform",
        Json::Bool(
            unjudged
                .iter()
                .all(|item| keys_of(Some(item)) == unjudged_keys),
        ),
    );
    view.set(
        "ledger_rows_have_conclusion_and_ref",
        Json::Bool(rows.iter().all(|row| {
            truthy(row.get("conclusion")) && truthy(row.get("record_ref"))
        })),
    );
    view.set(
        "ledger_unjudged_have_no_conclusion",
        Json::Bool(unjudged.iter().all(|item| item.get("conclusion").is_none())),
    );

    let mut counts: Vec<(String, i64)> = Vec::new();
    for row in &rows {
        let key = py_str(row.get("conclusion").unwrap_or(&Json::Null));
        match counts.iter_mut().find(|(name, _)| *name == key) {
            Some(entry) => entry.1 += 1,
            None => counts.push((key, 1)),
        }
    }
    view.set(
        "ledger_conclusion_counts",
        Json::Obj(
            counts
                .into_iter()
                .map(|(name, count)| (name, Json::from_i64(count)))
                .collect(),
        ),
    );

    let mut reasons: Vec<String> = Vec::new();
    for item in &unjudged {
        let reason = py_str(item.get("reason").unwrap_or(&Json::Null));
        if !reasons.contains(&reason) {
            reasons.push(reason);
        }
    }
    reasons.sort();
    view.set(
        "ledger_unjudged_reasons",
        Json::Arr(reasons.into_iter().map(Json::Str).collect()),
    );

    let mut record_counts: Vec<(String, i64)> = Vec::new();
    if let Some(Json::Obj(items)) = ledger.get("records") {
        for (name, value) in items {
            let count = value.as_arr().map(|v| v.len()).unwrap_or(0);
            record_counts.push((py_str(&Json::Str(name.clone())), count as i64));
        }
    }
    view.set(
        "ledger_record_counts",
        Json::Obj(
            record_counts
                .into_iter()
                .map(|(name, count)| (name, Json::from_i64(count)))
                .collect(),
        ),
    );

    let params_hashes: Vec<String> = variants
        .iter()
        .map(|item| py_str(item.get("params_hash").unwrap_or(&Json::Null)))
        .collect();
    let hashes: Vec<String> = variants
        .iter()
        .map(|item| py_str(item.get("hash").unwrap_or(&Json::Null)))
        .collect();
    view.set(
        "ledger_distinct_params_hashes",
        Json::from_i64(distinct_count(&params_hashes) as i64),
    );
    view.set(
        "ledger_distinct_hashes",
        Json::from_i64(distinct_count(&hashes) as i64),
    );
}

fn distinct_count(items: &[String]) -> usize {
    let mut seen: Vec<&String> = Vec::new();
    for item in items {
        if !seen.iter().any(|s| *s == item) {
            seen.push(item);
        }
    }
    seen.len()
}

fn keys_of(value: Option<&Json>) -> Vec<String> {
    let mut keys = match value {
        Some(value) => value
            .as_obj()
            .map(|items| items.iter().map(|(key, _)| key.clone()).collect())
            .unwrap_or_default(),
        None => Vec::new(),
    };
    keys.sort();
    keys
}

/// Python 的"真值"口径(空串/零/空容器为假)。
fn truthy(value: Option<&Json>) -> bool {
    match value {
        None | Some(Json::Null) => false,
        Some(Json::Bool(b)) => *b,
        Some(Json::Int(i)) => *i != 0,
        Some(Json::Num(n)) => *n != 0.0,
        Some(Json::Str(s)) => !s.is_empty(),
        Some(Json::Arr(items)) => !items.is_empty(),
        Some(Json::Obj(items)) => !items.is_empty(),
        Some(Json::Raw(_)) => true,
    }
}

// ---- 匹配器 -----------------------------------------------------------------

/// 期望 vs 实际 ⇒ 失配说明列表(空 = 匹配)。
pub fn match_expect(expected: &Json, actual: &Json) -> Vec<String> {
    let mut problems = Vec::new();
    match_into(expected, actual, "$", &mut problems);
    problems
}

fn match_into(expected: &Json, actual: &Json, path: &str, problems: &mut Vec<String>) {
    match expected {
        Json::Obj(items) => {
            if has_directive(expected) {
                check_directives(expected, actual, path, problems);
            }
            for (key, want) in items {
                if key.starts_with('$') {
                    continue;
                }
                let actual_value = match actual {
                    Json::Obj(_) => actual.get(key),
                    _ => None,
                };
                let actual_value = match actual_value {
                    Some(value) => value,
                    None => {
                        problems.push(format!("{}.{} 缺失(实际没有这个键)", path, key));
                        continue;
                    }
                };
                if let Json::Obj(inner) = want {
                    if inner.iter().any(|(k, v)| k == "$exists" && *v == Json::Bool(false)) {
                        problems.push(format!("{}.{} 不该存在", path, key));
                        continue;
                    }
                }
                match_into(want, actual_value, &format!("{}.{}", path, key), problems);
            }
        }
        Json::Arr(expected_items) => {
            let actual_items = match actual {
                Json::Arr(items) => items,
                _ => {
                    problems.push(format!(
                        "{} 期望数组,实际是 {}",
                        path,
                        type_name(actual)
                    ));
                    return;
                }
            };
            if expected_items.is_empty() {
                if !actual_items.is_empty() {
                    problems.push(format!(
                        "{} 期望空数组,实际有 {} 项",
                        path,
                        actual_items.len()
                    ));
                }
                return;
            }
            let keyed = expected_items.iter().all(|item| {
                matches!(item, Json::Obj(inner) if inner.iter().any(|(k, _)| k == "key"))
            });
            if keyed {
                let mut index: Vec<(String, usize)> = Vec::new();
                for (position, item) in actual_items.iter().enumerate() {
                    if let Json::Obj(inner) = item {
                        if let Some(key) = inner.iter().find(|(k, _)| k == "key").map(|(_, v)| v) {
                            let key = py_str(key);
                            if !index.iter().any(|(name, _)| *name == key) {
                                index.push((key, position));
                            }
                        }
                    }
                }
                for item in expected_items {
                    let want_key = py_str(item.get("key").unwrap_or(&Json::Null));
                    match index.iter().find(|(name, _)| *name == want_key) {
                        Some((_, position)) => {
                            let mut body = item.clone();
                            if let Json::Obj(inner) = &mut body {
                                inner.retain(|(key, _)| key != "key");
                            }
                            match_into(
                                &body,
                                &actual_items[*position],
                                &format!("{}[key={}]", path, want_key),
                                problems,
                            );
                        }
                        None => problems.push(format!(
                            "{} 里找不到 key={} 的项",
                            path, want_key
                        )),
                    }
                }
                return;
            }
            if expected_items.len() != actual_items.len() {
                problems.push(format!(
                    "{} 长度不符:期望 {},实际 {}",
                    path,
                    expected_items.len(),
                    actual_items.len()
                ));
                return;
            }
            for (index, item) in expected_items.iter().enumerate() {
                match_into(
                    item,
                    &actual_items[index],
                    &format!("{}[{}]", path, index),
                    problems,
                );
            }
        }
        _ => {
            if !equal(expected, actual) {
                problems.push(format!(
                    "{} 值不符:期望 {},实际 {}",
                    path,
                    py_repr(expected),
                    py_repr(actual)
                ));
            }
        }
    }
}

fn has_directive(value: &Json) -> bool {
    match value {
        Json::Obj(items) => items.iter().any(|(key, _)| key.starts_with('$')),
        _ => false,
    }
}

fn check_directives(expected: &Json, actual: &Json, path: &str, problems: &mut Vec<String>) {
    if let Some(want) = expected.get("$type") {
        let got = type_name(actual);
        if py_str(want) != got {
            problems.push(format!(
                "{} 类型不符:期望 {},实际 {}",
                path,
                py_str(want),
                got
            ));
        }
    }
    if let Some(want) = expected.get("$len") {
        let length = match actual {
            Json::Arr(items) => Some(items.len()),
            Json::Str(text) => Some(text.chars().count()),
            _ => None,
        };
        match length {
            None => problems.push(format!("{} 不是数组/字符串,不能测长度", path)),
            Some(length) => {
                let want = as_number(want).unwrap_or(-1.0) as i64;
                if length as i64 != want {
                    problems.push(format!(
                        "{} 长度不符:期望 {},实际 {}",
                        path, want, length
                    ));
                }
            }
        }
    }
    if let Some(want) = expected.get("$contains") {
        match actual {
            Json::Arr(items) => {
                if let Json::Arr(wanted) = want {
                    for item in wanted {
                        if !items.iter().any(|candidate| equal(item, candidate)) {
                            problems.push(format!("{} 不包含 {}", path, py_repr(item)));
                        }
                    }
                }
            }
            _ => problems.push(format!("{} 不是数组,不能测包含", path)),
        }
    }
    if let Some(want) = expected.get("$gte") {
        let actual_number = as_number(actual);
        let ok = match (actual_number, as_number(want)) {
            (Some(a), Some(b)) => a >= b,
            _ => false,
        };
        if !ok {
            problems.push(format!(
                "{} 不满足 >= {}(实际 {})",
                path,
                py_repr(want),
                py_repr(actual)
            ));
        }
    }
    if let Some(want) = expected.get("$lte") {
        let actual_number = as_number(actual);
        let ok = match (actual_number, as_number(want)) {
            (Some(a), Some(b)) => a <= b,
            _ => false,
        };
        if !ok {
            problems.push(format!(
                "{} 不满足 <= {}(实际 {})",
                path,
                py_repr(want),
                py_repr(actual)
            ));
        }
    }
    if let Some(want) = expected.get("$ne") {
        if equal(want, actual) {
            problems.push(format!("{} 不该等于 {}", path, py_repr(want)));
        }
    }
    if let Some(want) = expected.get("$matches") {
        let matched = match actual {
            Json::Str(text) => match regex::search(&py_str(want), text) {
                Ok(found) => found,
                Err(err) => {
                    problems.push(format!("{} 正则不合法:{}", path, err));
                    false
                }
            },
            _ => false,
        };
        if !matched {
            problems.push(format!("{} 不匹配正则 {}", path, py_repr(want)));
        }
    }
    if let Some(want) = expected.get("$any_of") {
        let ok = match want {
            Json::Arr(items) => items.iter().any(|item| equal(item, actual)),
            _ => false,
        };
        if !ok {
            problems.push(format!("{} 不在候选 {} 里", path, py_repr(want)));
        }
    }
}

// ---- 逐字段差异(重复跑的漂移 / 快照比对) ---------------------------------------

/// 易变量路径?(`*` 匹配一段,不含点)
pub fn is_volatile(path: &str) -> bool {
    for pattern in VOLATILE_PATHS {
        if pattern.contains('*') {
            if match_segments(pattern, path) {
                return true;
            }
            continue;
        }
        if path == *pattern || path.starts_with(&format!("{}.", pattern)) {
            return true;
        }
    }
    false
}

/// `*` 匹配一段(不含点)—— 与 Python 的 `[^.]*` 同口径。
fn match_segments(pattern: &str, path: &str) -> bool {
    let parts: Vec<&str> = pattern.split('*').collect();
    if parts.len() == 1 {
        return pattern == path;
    }
    let mut rest = path;
    if !rest.starts_with(parts[0]) {
        return false;
    }
    rest = &rest[parts[0].len()..];
    for (index, part) in parts.iter().enumerate().skip(1) {
        if index == parts.len() - 1 {
            // 末段:必须**正好**收尾
            if !rest.ends_with(part) || rest.len() < part.len() {
                return false;
            }
            let head = &rest[..rest.len() - part.len()];
            if head.contains('.') {
                return false;
            }
            return true;
        }
        match rest.find(part) {
            Some(position) => {
                let head = &rest[..position];
                if head.contains('.') {
                    return false;
                }
                rest = &rest[position + part.len()..];
            }
            None => return false,
        }
    }
    true
}

/// 两个信封的逐字段差异。**任何差异都是语义漂移,必须查清。**
pub fn diff(left: &Json, right: &Json) -> Vec<String> {
    let mut problems = Vec::new();
    diff_into(left, right, "$", &mut problems);
    problems
}

fn diff_into(left: &Json, right: &Json, path: &str, problems: &mut Vec<String>) {
    if is_volatile(path) {
        return;
    }
    match (left, right) {
        (Json::Obj(a), Json::Obj(b)) => {
            let mut keys: Vec<String> = a.iter().map(|(key, _)| key.clone()).collect();
            for (key, _) in b {
                if !keys.iter().any(|k| k == key) {
                    keys.push(key.clone());
                }
            }
            keys.sort();
            for key in keys {
                let left_value = left.get(&key);
                let right_value = right.get(&key);
                match (left_value, right_value) {
                    (Some(left_value), Some(right_value)) => {
                        diff_into(left_value, right_value, &format!("{}.{}", path, key), problems)
                    }
                    (None, Some(_)) => problems.push(format!("{}.{} 只在右边有", path, key)),
                    (Some(_), None) => problems.push(format!("{}.{} 只在左边有", path, key)),
                    (None, None) => {}
                }
            }
        }
        (Json::Arr(a), Json::Arr(b)) => {
            if a.len() != b.len() {
                problems.push(format!(
                    "{} 长度不同:左边 {},右边 {}",
                    path,
                    a.len(),
                    b.len()
                ));
                return;
            }
            for (index, (left_item, right_item)) in a.iter().zip(b.iter()).enumerate() {
                diff_into(left_item, right_item, &format!("{}[{}]", path, index), problems);
            }
        }
        _ => {
            if !equal(left, right) {
                problems.push(format!(
                    "{} 值不同:左边 {},右边 {}",
                    path,
                    py_repr(left),
                    py_repr(right)
                ));
            }
        }
    }
}

// ---- 错误明细的常设检查 -------------------------------------------------------

/// **常设检查**:有错误信封的用例 ⇒ 整个 `error` 对象必须被期望**逐字段**钉住。
pub fn check_error_detail(case: &Json, envelope: &Json) -> Vec<String> {
    let error = match envelope.get("error") {
        Some(Json::Null) | None => return Vec::new(),
        Some(error) => error,
    };
    let expect = case.get("expect").and_then(|value| value.get("error"));
    let expect = match expect {
        Some(value @ Json::Obj(_)) => value,
        _ => {
            return vec![
                "用例有错误信封,但期望里没有 `error` 对象(错误明细必须逐字段钉住)".to_string(),
            ]
        }
    };
    let present: Vec<&String> = match expect {
        Json::Obj(items) => items.iter().map(|(key, _)| key).collect(),
        _ => Vec::new(),
    };
    let missing: Vec<&str> = ERROR_FIELDS
        .iter()
        .filter(|field| !present.iter().any(|key| key.as_str() == **field))
        .copied()
        .collect();
    if !missing.is_empty() {
        return vec![format!(
            "期望的 `error` 缺字段:{}(位置/原因/建议/细节都要钉住)",
            missing.join(", ")
        )];
    }
    if !deep_equal(expect, error) {
        return vec![format!(
            "错误明细与期望不一致:期望 {},实际 {}",
            py_repr(expect),
            py_repr(error)
        )];
    }
    Vec::new()
}
