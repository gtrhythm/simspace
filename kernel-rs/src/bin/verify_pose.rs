//! `verify_pose` —— **帧交接契约 FHC-1 的校验器**(契约的机器可读形式)。
//!
//! ## 做什么
//!
//! 读一个或多个交接面文件(`simspace-frame-handoff/1.0`)⇒ 按契约逐条检查 ⇒
//! 给出**稳定的错误码**与**可机检的对照值**(`expected` / `actual`)。
//!
//! ## 为什么要有它
//!
//! * 契约写在文档里 ⇒ **必须有一个能跑的尺子**,否则"遵守契约"只是说法。
//! * 错误对象与内核同风格(见 [`docs/design/render-handoff-and-robustness.md`](../../docs/design/render-handoff-and-robustness.md) §6.2)⇒ 渲染层与物理层用同一套口径。
//! * **不猜、不补**:缺字段就是缺字段(`MISSING_FIELD`),类型错就是类型错(`TYPE_ERROR`)。
//!   未知字段**接受但记录**(`unknown_fields`)—— 对齐"前向兼容 + 不静默"。
//!
//! ## 错误码
//!
//! | 码 | 含义 |
//! |---|---|
//! | `PARSE_ERROR` | 文件不是合法 JSON |
//! | `UNSUPPORTED_FORMAT` | `format` 不认识 |
//! | `MISSING_FIELD` | 缺必需字段 |
//! | `TYPE_ERROR` | 字段类型不对 |
//! | `PARAM_OUT_OF_RANGE` | 数值越界(如分辨率 ≤ 0) |
//! | `DIRECTION_NOT_UNIT` | 四元数不是单位四元数 |
//! | `DUPLICATE_PART_ID` | 同一个 `part_id` 出现两次 |
//! | `DEGENERATE_POSE_UNDECLARED` | 有非有限位姿,但没在 `degenerate_parts` 里声明 |
//! | `STEP_REGRESSION` | 步号倒退 |
//!
//! ## 用法
//!
//! ```text
//! verify_pose <file.json> [file2.json …]      # 校验一个或多个文件
//! verify_pose --dir <目录>                     # 校验目录下全部 frame_*.json(按步号排序)
//! ```
//!
//! 退出码:`0` 全部通过 · `1` 有致命问题 · `2` 用法错。

use std::path::PathBuf;

use simspace_kernel::json::{self, Json};

/// 契约名(渲染层只认它)。
const FORMAT: &str = "simspace-frame-handoff/1.0";

/// 一条问题。
struct Issue {
    code: &'static str,
    path: String,
    message: String,
    expected: Option<String>,
    actual: Option<String>,
}

impl Issue {
    fn new(code: &'static str, path: &str, message: impl Into<String>) -> Issue {
        Issue {
            code,
            path: path.to_string(),
            message: message.into(),
            expected: None,
            actual: None,
        }
    }

    fn with_values(
        code: &'static str,
        path: &str,
        message: impl Into<String>,
        expected: impl Into<String>,
        actual: impl Into<String>,
    ) -> Issue {
        Issue {
            code,
            path: path.to_string(),
            message: message.into(),
            expected: Some(expected.into()),
            actual: Some(actual.into()),
        }
    }
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut files: Vec<PathBuf> = Vec::new();
    let mut index = 0usize;
    while index < args.len() {
        match args[index].as_str() {
            "--dir" => {
                index += 1;
                let dir = match args.get(index) {
                    Some(value) => PathBuf::from(value),
                    None => {
                        eprintln!("用法错:--dir 后面要有路径");
                        return std::process::ExitCode::from(2);
                    }
                };
                let entries = match std::fs::read_dir(&dir) {
                    Ok(entries) => entries,
                    Err(err) => {
                        eprintln!("读不了目录 {}:{err}", dir.display());
                        return std::process::ExitCode::from(1);
                    }
                };
                for entry in entries.flatten() {
                    let path = entry.path();
                    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
                    if name.ends_with(".json") && name.starts_with("frame_") {
                        files.push(path);
                    }
                }
                files.sort();
            }
            other => files.push(PathBuf::from(other)),
        }
        index += 1;
    }
    if files.is_empty() {
        eprintln!("用法错:至少给一个交接面文件(或 --dir <目录>)");
        return std::process::ExitCode::from(2);
    }

    let mut issues: Vec<Issue> = Vec::new();
    let mut unknown: Vec<String> = Vec::new();
    let mut previous_step: Option<i64> = None;

    for file in &files {
        let text = match std::fs::read_to_string(file) {
            Ok(text) => text,
            Err(err) => {
                issues.push(Issue::new(
                    "PARSE_ERROR",
                    &file.display().to_string(),
                    format!("读不到文件:{err}"),
                ));
                continue;
            }
        };
        let value = match json::parse(&text) {
            Ok(value) => value,
            Err(err) => {
                issues.push(Issue::new(
                    "PARSE_ERROR",
                    &file.display().to_string(),
                    format!("不是合法 JSON:{err}"),
                ));
                continue;
            }
        };
        let mut file_issues = Vec::new();
        let mut file_unknown: Vec<String> = Vec::new();
        let step = verify_frame(&value, &file.display().to_string(), &mut file_issues, &mut file_unknown);
        if let Some(step) = step {
            if let Some(previous) = previous_step {
                if step < previous {
                    file_issues.push(Issue::with_values(
                        "STEP_REGRESSION",
                        "$.step",
                        "步号倒退",
                        format!("≥ {previous}"),
                        format!("{step}"),
                    ));
                }
            }
            previous_step = Some(step);
        }
        issues.extend(file_issues);
        unknown.extend(file_unknown);
    }

    for issue in &issues {
        eprintln!(
            "[{code}] {path} · {message}{values}",
            code = issue.code,
            path = issue.path,
            message = issue.message,
            values = match (&issue.expected, &issue.actual) {
                (Some(expected), Some(actual)) => format!(" · 期望:{expected} · 实际:{actual}"),
                _ => String::new(),
            }
        );
    }
    for name in &unknown {
        eprintln!("[NOTE] 未知字段(接受但记录):{name}");
    }

    if issues.is_empty() {
        println!("✓ {} 个交接面文件全部符合 {FORMAT}", files.len());
        return std::process::ExitCode::SUCCESS;
    }
    eprintln!("✗ {} 个问题(致命)", issues.len());
    std::process::ExitCode::from(1)
}

/// 校验一帧;返回该帧的步号(能读到的话)。
fn verify_frame(
    value: &Json,
    path: &str,
    issues: &mut Vec<Issue>,
    unknown: &mut Vec<String>,
) -> Option<i64> {
    // ---- format ----
    match value.get("format").and_then(|v| v.as_str()) {
        Some(FORMAT) => {}
        Some(other) => {
            issues.push(Issue::with_values(
                "UNSUPPORTED_FORMAT",
                "$.format",
                "format 不认识",
                FORMAT,
                other,
            ));
            return None;
        }
        None => {
            issues.push(Issue::new("MISSING_FIELD", "$.format", "缺 format"));
            return None;
        }
    }

    // ---- 顶层必需字段 ----
    let step = match value.get("step") {
        None => {
            issues.push(Issue::new("MISSING_FIELD", "$.step", "缺 step"));
            None
        }
        Some(item) => match item.as_i64() {
            Some(step) => Some(step),
            None => {
                issues.push(Issue::new("TYPE_ERROR", "$.step", "step 不是整数"));
                None
            }
        },
    };
    if value.get("time_s").and_then(|v| v.as_f64()).is_none() {
        issues.push(Issue::new("TYPE_ERROR", "$.time_s", "time_s 不是数字"));
    }
    if value.get("space_id").and_then(|v| v.as_str()).is_none() {
        issues.push(Issue::new("MISSING_FIELD", "$.space_id", "缺 space_id"));
    }
    for key in ["definition_hash", "state_hash"] {
        match value.get(key).and_then(|v| v.as_str()) {
            Some(text) if text.contains(':') => {}
            Some(other) => issues.push(Issue::with_values(
                "TYPE_ERROR",
                &format!("$.{key}"),
                "哈希应写成 `<算法>:<十六进制>`",
                "algo:hex",
                other,
            )),
            None => issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("$.{key}"),
                format!("缺 {key}"),
            )),
        }
    }

    // ---- 完整性 ----
    let mut declared_degenerate: Vec<String> = Vec::new();
    match value.get("completeness") {
        None => issues.push(Issue::new("MISSING_FIELD", "$.completeness", "缺 completeness")),
        Some(completeness) => {
            let status = completeness.get("status").and_then(|v| v.as_str()).unwrap_or("");
            if !matches!(status, "complete" | "partial" | "failed") {
                issues.push(Issue::with_values(
                    "TYPE_ERROR",
                    "$.completeness.status",
                    "完整性状态不在词汇表里",
                    "complete|partial|failed",
                    status,
                ));
            }
            for key in ["missing_parts", "degenerate_parts", "notes"] {
                match completeness.get(key) {
                    None => issues.push(Issue::new(
                        "MISSING_FIELD",
                        &format!("$.completeness.{key}"),
                        format!("缺 {key}"),
                    )),
                    Some(list) => match list.as_arr() {
                        None => issues.push(Issue::new(
                            "TYPE_ERROR",
                            &format!("$.completeness.{key}"),
                            format!("{key} 不是数组"),
                        )),
                        Some(items) => {
                            if key == "degenerate_parts" {
                                for item in items {
                                    if let Some(text) = item.as_str() {
                                        declared_degenerate.push(text.to_string());
                                    }
                                }
                            }
                        }
                    },
                }
            }
        }
    }

    // ---- 相机 ----
    match value.get("camera") {
        None => issues.push(Issue::new("MISSING_FIELD", "$.camera", "缺 camera")),
        Some(camera) => {
            if camera.get("member_id").and_then(|v| v.as_str()).is_none() {
                issues.push(Issue::new("MISSING_FIELD", "$.camera.member_id", "缺相机成员 id"));
            }
            match camera.get("intrinsics") {
                None => issues.push(Issue::new(
                    "MISSING_FIELD",
                    "$.camera.intrinsics",
                    "缺内参",
                )),
                Some(intrinsics) => {
                    for (key, positive) in [
                        ("resolution_x_px", true),
                        ("resolution_y_px", true),
                        ("pixel_size_um", true),
                        ("lens_focal_len_m", true),
                    ] {
                        match intrinsics.get(key).and_then(|v| v.as_f64()) {
                            None => issues.push(Issue::new(
                                "MISSING_FIELD",
                                &format!("$.camera.intrinsics.{key}"),
                                format!("缺内参 {key}"),
                            )),
                            Some(number) => {
                                if positive && !(number > 0.0) {
                                    issues.push(Issue::with_values(
                                        "PARAM_OUT_OF_RANGE",
                                        &format!("$.camera.intrinsics.{key}"),
                                        "内参必须为正",
                                        "> 0",
                                        format!("{number}"),
                                    ));
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- 装配件 ----
    let mut seen: Vec<String> = Vec::new();
    match value.get("parts") {
        None => issues.push(Issue::new("MISSING_FIELD", "$.parts", "缺 parts")),
        Some(parts) => match parts.as_arr() {
            None => issues.push(Issue::new("TYPE_ERROR", "$.parts", "parts 不是数组")),
            Some(items) => {
                for (index, item) in items.iter().enumerate() {
                    let base = format!("$.parts[{index}]");
                    let part_id = match item.get("part_id").and_then(|v| v.as_str()) {
                        Some(text) => text.to_string(),
                        None => {
                            issues.push(Issue::new(
                                "MISSING_FIELD",
                                &format!("{base}.part_id"),
                                "缺 part_id",
                            ));
                            continue;
                        }
                    };
                    if seen.contains(&part_id) {
                        issues.push(Issue::with_values(
                            "DUPLICATE_PART_ID",
                            &format!("{base}.part_id"),
                            "同一个 part_id 出现两次",
                            "唯一",
                            part_id.clone(),
                        ));
                    }
                    seen.push(part_id.clone());
                    for key in ["member_id", "geometry_ref"] {
                        if item.get(key).and_then(|v| v.as_str()).is_none() {
                            issues.push(Issue::new(
                                "MISSING_FIELD",
                                &format!("{base}.{key}"),
                                format!("缺 {key}"),
                            ));
                        }
                    }
                    for key in ["visible", "decorative"] {
                        if item.get(key).and_then(|v| v.as_bool()).is_none() {
                            issues.push(Issue::new(
                                "TYPE_ERROR",
                                &format!("{base}.{key}"),
                                format!("{key} 不是布尔"),
                            ));
                        }
                    }
                    // ---- 位姿 ----
                    let mut degenerate = false;
                    match item.get("pose") {
                        None => issues.push(Issue::new(
                            "MISSING_FIELD",
                            &format!("{base}.pose"),
                            "缺 pose",
                        )),
                        Some(pose) => {
                            match pose.get("position").and_then(|v| v.as_arr()) {
                                None => issues.push(Issue::new(
                                    "MISSING_FIELD",
                                    &format!("{base}.pose.position"),
                                    "缺 position",
                                )),
                                Some(values) => {
                                    if values.len() != 3 {
                                        issues.push(Issue::with_values(
                                            "TYPE_ERROR",
                                            &format!("{base}.pose.position"),
                                            "position 必须三个数",
                                            "3",
                                            format!("{}", values.len()),
                                        ));
                                    }
                                    for (axis, value) in values.iter().enumerate() {
                                        match value.as_f64() {
                                            None => issues.push(Issue::new(
                                                "TYPE_ERROR",
                                                &format!("{base}.pose.position[{axis}]"),
                                                "位置分量不是数字",
                                            )),
                                            Some(number) => {
                                                if !number.is_finite() {
                                                    degenerate = true;
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            match pose.get("orientation").and_then(|v| v.as_arr()) {
                                None => issues.push(Issue::new(
                                    "MISSING_FIELD",
                                    &format!("{base}.pose.orientation"),
                                    "缺 orientation(四元数)",
                                )),
                                Some(values) => {
                                    if values.len() != 4 {
                                        issues.push(Issue::with_values(
                                            "TYPE_ERROR",
                                            &format!("{base}.pose.orientation"),
                                            "四元数必须四个数",
                                            "4",
                                            format!("{}", values.len()),
                                        ));
                                    } else {
                                        let mut sum = 0.0_f64;
                                        for value in values {
                                            sum += value.as_f64().unwrap_or(f64::NAN).powi(2);
                                        }
                                        if sum.is_finite() && (sum - 1.0).abs() > 1.0e-6 {
                                            issues.push(Issue::with_values(
                                                "DIRECTION_NOT_UNIT",
                                                &format!("{base}.pose.orientation"),
                                                "四元数不是单位四元数",
                                                "模长 1",
                                                format!("{sum:.9}"),
                                            ));
                                        }
                                    }
                                }
                            }
                        }
                    }
                    // ---- 声明为病态的件**不得**同时出现在 parts[] 里(新规则)----
                    if declared_degenerate.contains(&part_id) {
                        issues.push(Issue::with_values(
                            "DEGENERATE_POSE_UNDECLARED",
                            &format!("{base}.part_id"),
                            "该件已声明为病态,就不该出现在 parts[] 里",
                            "不出现在 parts[]",
                            part_id.clone(),
                        ));
                    }
                    // ---- 病态位姿必须声明(不许静默)----
                    if degenerate {
                        if !declared_degenerate.contains(&part_id) {
                            issues.push(Issue::with_values(
                                "DEGENERATE_POSE_UNDECLARED",
                                &format!("{base}.pose.position"),
                                "位姿含非有限量,但没在 completeness.degenerate_parts 里声明",
                                "已声明",
                                part_id.clone(),
                            ));
                        }
                        if item.get("visible").and_then(|v| v.as_bool()) == Some(true) {
                            issues.push(Issue::with_values(
                                "DEGENERATE_POSE_UNDECLARED",
                                &format!("{base}.visible"),
                                "位姿病态却标成 visible",
                                "false",
                                "true",
                            ));
                        }
                    }
                }
            }
        },
    }

    // ---- 未知字段:接受但记录(前向兼容 + 不静默)----
    if let Some(items) = value.as_obj() {
        for (key, _) in items {
            if !matches!(
                key.as_str(),
                "format" | "step" | "time_s" | "space_id" | "definition_hash" | "state_hash"
                    | "completeness" | "camera" | "parts" | "environment" | "notes"
            ) && !key.starts_with("x-")
            {
                unknown.push(format!("{path}:{key}"));
            }
        }
    }

    step
}
