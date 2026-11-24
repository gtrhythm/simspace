//! `material_dsl_core` —— **材质 DSL `material-dsl/1.0` 的核心逻辑**(校验 · lint · 断言 · 编译)。
//!
//! ## 做什么
//!
//! 1. **校验**:结构是否符合 `material-dsl/1.0`(字段、类型、量纲、封闭词汇表);
//! 2. **lint**:十条机检项(规格见 [`docs/design/material-dsl-spec.md`](../../../docs/design/material-dsl-spec.md) §11.3);
//! 3. **断言**:材质自带的**可机检断言**(方向一致、密度一致、取值区间…);
//! 4. **编译**:把 DSL **编译成既有渲染器的材质绑定**(旧 `materials[]` 形态)
//!    ⇒ 迁移可以做到**逐字节一致**(旧路径与新路径渲出来的帧必须一字不差)。
//!
//! ## 为什么不直接写"新渲染器"
//!
//! 因为**图案函数本身已经是确定性的**(定点整数 · 盒投影 · 固定遍历序),
//! 真正缺的是**外面那层**:封闭词汇表 / 成本预算 / 断言 / 跨后端中间表示。
//! ⇒ DSL 的定位是**源**;渲染器内部把 DSL **编译**成既有实现 ⇒ 迁移零风险、逐字节可证。
//!
//! ## 编译口径(逐字节一致的关键)
//!
//! | DSL | 旧绑定 | 说明 |
//! |---|---|---|
//! | `density`(每米多少格,单位 1/m) | `uv_scale` | **同一个数**,不做倒数换算 ⇒ 浮点零误差 |
//! | `pattern` | `texture` | 八个图案与旧实现一一对应 |
//! | `base.base_color` / `base.base_color_b` | `color_a` / `color_b` | 图案在两色之间混合 |
//!
//! ★ 本文件是**模块**(不是二进制入口)⇒ 校验器 CLI(`../material_dsl.rs`)与
//!   光栅化器(`../cprime_raster.rs`)**共用同一份**解析/lint/编译逻辑
//!   ⇒ "模型能生成的材质"与"渲染器吃的材质"**不可能各说各话**。

use simspace_kernel::json::{self, Json};
use simspace_kernel::jobj;

// ★ 图案的确定性实现(与光栅化器同源)—— 断言要**真的采样**,不能只是看参数。
#[allow(dead_code)]
// ★ 细节贴图类型住在 crate 根(`tex`)⇒ 材质 DSL 与渲染核心**共用同一份类型**。
pub use crate::tex;

/// 读一张**细节贴图**资产(`simspace-tex/1.0`,**二进制**:一行 JSON 头 + 裸 RGB 字节)。
///
/// ★ 放在**共享模块**里 ⇒ 两个后端(光栅化 / 光追)读的是**同一份代码**。
/// ★ 契约破坏 ⇒ 明确报错(不许静默回落成"没有细节")。
pub fn read_detail_asset(path: &std::path::Path) -> Result<tex::DetailTexture, String> {
    let bytes = std::fs::read(path)
        .map_err(|err| format!("读不到细节贴图 {}:{err}", path.display()))?;
    let newline = bytes
        .iter()
        .position(|byte| *byte == b'\n')
        .ok_or_else(|| format!("{}:没有头(找不到换行)", path.display()))?;
    let header_text = std::str::from_utf8(&bytes[..newline])
        .map_err(|err| format!("{}:头不是 UTF-8:{err}", path.display()))?;
    let header = json::parse(header_text)
        .map_err(|err| format!("{}:头不是合法 JSON:{err}", path.display()))?;
    let format = header
        .get("format")
        .and_then(|v| v.as_str())
        .ok_or_else(|| format!("{}:缺 format", path.display()))?;
    if format != "simspace-tex/1.0" {
        return Err(format!(
            "{}:format = {format:?} ≠ simspace-tex/1.0",
            path.display()
        ));
    }
    let width = header
        .get("width")
        .and_then(|v| v.as_i64())
        .ok_or_else(|| format!("{}:缺 width", path.display()))? as usize;
    let height = header
        .get("height")
        .and_then(|v| v.as_i64())
        .ok_or_else(|| format!("{}:缺 height", path.display()))? as usize;
    let channels: Vec<String> = header
        .get("channels")
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str().map(|text| text.to_string()))
                .collect()
        })
        .unwrap_or_else(|| vec!["albedo".to_string()]);
    let pixels = width * height;
    let mut roughness_len = 0usize;
    let mut metallic_len = 0usize;
    let mut normal_len = 0usize;
    for channel in &channels {
        match channel.as_str() {
            "albedo" => {}
            "roughness" => roughness_len = pixels,
            "metallic" => metallic_len = pixels,
            "normal" => normal_len = pixels * 3,
            other => {
                return Err(format!(
                    "{}:未知通道 {other:?}(只认识 albedo / roughness / metallic / normal)",
                    path.display()
                ))
            }
        }
    }
    let albedo_len = pixels * 3;
    let expected = albedo_len + roughness_len + metallic_len + normal_len;
    let body = &bytes[newline + 1..];
    if body.len() != expected {
        return Err(format!(
            "{}:像素字节数 {} ≠ 期望 {}",
            path.display(),
            body.len(),
            expected
        ));
    }
    let mut data: Vec<[u8; 3]> = Vec::with_capacity(pixels);
    for chunk in body[..albedo_len].chunks_exact(3) {
        data.push([chunk[0], chunk[1], chunk[2]]);
    }
    let roughness = if roughness_len > 0 {
        Some(body[albedo_len..albedo_len + roughness_len].to_vec())
    } else {
        None
    };
    let metallic = if metallic_len > 0 {
        Some(
            body[albedo_len + roughness_len..albedo_len + roughness_len + metallic_len].to_vec(),
        )
    } else {
        None
    };
    let normal = if normal_len > 0 {
        let mut out: Vec<[u8; 3]> = Vec::with_capacity(pixels);
        for chunk in body[albedo_len + roughness_len + metallic_len..].chunks_exact(3) {
            out.push([chunk[0], chunk[1], chunk[2]]);
        }
        Some(out)
    } else {
        None
    };
    tex::DetailTexture::with_channels(width, height, data, roughness, normal)
        .and_then(|texture| texture.with_metallic(metallic))
        .map_err(|err| format!("{}:{}", path.display(), err))
}

use tex::{Material, Residual, Texture};

/// 契约名。
pub const FORMAT: &str = "material-dsl/1.0";

/// 参数的取值形态。
#[derive(Clone, Copy, PartialEq)]
pub enum Kind {
    /// 一个数(可正可负)。
    Number,
    /// 一个正数。
    Positive,
    /// 一个二维数组(两个正数)或一个正数。
    Density,
    /// 一个三维向量(单位化)。
    Direction,
    /// 0…1 的比例。
    Ratio,
}

/// 一个图案的**封闭参数表**(参数名 ⇒ 形态)。
///
/// ★ 封闭 = 参数**不多不少**:多一个 ⇒ 拒收(不许静默忽略);少一个 ⇒ 拒收。
///   这条是"模型生成的材质能被信任"的最低条件(见规格 §11.3 L2)。
pub fn pattern_params(pattern: &str) -> Option<Vec<(&'static str, Kind)>> {
    let table: Vec<(&'static str, Kind)> = match pattern {
        "checker" | "stripe" | "gradient" | "rings" => vec![("density", Kind::Density)],
        "brushed" => vec![("density", Kind::Density), ("scratch_density", Kind::Positive)],
        "wood" => vec![("density", Kind::Density), ("rings_per_cell", Kind::Positive)],
        "hex" => vec![("density", Kind::Density), ("cell_ratio", Kind::Positive)],
        "perforated" => vec![("density", Kind::Density), ("hole_ratio", Kind::Positive)],
        "value_noise" => vec![
            ("density", Kind::Density),
            ("octaves", Kind::Positive),
            ("seed", Kind::Number),
        ],
        "worley" => vec![("density", Kind::Density), ("seed", Kind::Number)],
        "fbm_ridged" => vec![
            ("density", Kind::Density),
            ("octaves", Kind::Positive),
            ("seed", Kind::Number),
        ],
        "curl" => vec![("density", Kind::Density), ("seed", Kind::Number)],
        _ => return None,
    };
    Some(table)
}

/// 图案的**成本单位**(规格 §11.1)。
pub fn pattern_cost(pattern: &str, params: &Json) -> i64 {
    let number = |key: &str, fallback: f64| -> f64 {
        params.get(key).and_then(|v| v.as_f64()).unwrap_or(fallback)
    };
    match pattern {
        "checker" | "stripe" | "gradient" => 1,
        "rings" => 2,
        "brushed" => 3,
        "hex" => 3,
        "wood" => 6,
        "perforated" => 4,
        "value_noise" => 2 * number("octaves", 1.0).max(1.0) as i64,
        "worley" => 8,
        "fbm_ridged" => 3 * number("octaves", 1.0).max(1.0) as i64,
        "curl" => 8,
        _ => 0,
    }
}

/// 证据轨 / 展示轨的成本上限(规格 §11.2)。
pub const BUDGET_EVIDENCE: i64 = 24;
pub const BUDGET_DISPLAY: i64 = 96;

/// 一条问题。
pub struct Issue {
    pub code: String,
    pub path: String,
    pub message: String,
}

impl Issue {
    pub fn new(code: &str, path: &str, message: impl Into<String>) -> Issue {
        Issue {
            code: code.to_string(),
            path: path.to_string(),
            message: message.into(),
        }
    }
}

/// 一份材质(解析后的)。
pub struct MaterialDsl {
    pub id: String,
    pub version: String,
    pub base: Json,
    pub layers: Vec<Json>,
    pub colors: Option<([f64; 3], [f64; 3])>,
    pub bindings: Vec<String>,
    pub provenance: Json,
    pub unknown: Vec<String>,
    pub raw: Json,
}

/// 解析一份 DSL。
pub fn parse_dsl(value: &Json, path: &str, issues: &mut Vec<Issue>) -> Option<MaterialDsl> {
    let known_top = [
        "format",
        "id",
        "version",
        "base",
        "structure",
        "evolution",
        "residual",
        "notes",
        "provenance",
        "bindings",
        "assertions",
    ];
    let mut unknown: Vec<String> = Vec::new();
    if let Some(items) = value.as_obj() {
        for (key, _) in items {
            if !known_top.contains(&key.as_str()) && !key.starts_with("x-") {
                unknown.push(key.clone());
            }
        }
    }
    match value.get("format").and_then(|v| v.as_str()) {
        Some(FORMAT) => {}
        Some(other) => {
            issues.push(Issue::new(
                "UNSUPPORTED_FORMAT",
                &format!("{path}:$.format"),
                format!("format = {other:?} ≠ {FORMAT}"),
            ));
            return None;
        }
        None => {
            issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.format"),
                "缺 format",
            ));
            return None;
        }
    }
    let id = match value.get("id").and_then(|v| v.as_str()) {
        Some(text) => text.to_string(),
        None => {
            issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.id"),
                "缺 id",
            ));
            return None;
        }
    };
    let version = value
        .get("version")
        .and_then(|v| v.as_str())
        .unwrap_or("0.0.0")
        .to_string();
    let base = match value.get("base") {
        Some(base) => base.clone(),
        None => {
            issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.base"),
                "缺 base",
            ));
            Json::obj()
        }
    };
    let mut layers: Vec<Json> = Vec::new();
    if let Some(structure) = value.get("structure") {
        match structure.get("layers").and_then(|v| v.as_arr()) {
            Some(items) => layers = items.clone(),
            None => issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.structure.layers"),
                "缺 layers(没有 structure 时可省)",
            )),
        }
    }
    let colors = match base.get("base_color").and_then(|v| v.as_arr()) {
        Some(values) if values.len() == 3 => {
            let a = [
                values[0].as_f64().unwrap_or(0.0),
                values[1].as_f64().unwrap_or(0.0),
                values[2].as_f64().unwrap_or(0.0),
            ];
            let b = match base.get("base_color_b").and_then(|v| v.as_arr()) {
                Some(other) if other.len() == 3 => [
                    other[0].as_f64().unwrap_or(0.0),
                    other[1].as_f64().unwrap_or(0.0),
                    other[2].as_f64().unwrap_or(0.0),
                ],
                _ => a,
            };
            Some((a, b))
        }
        _ => {
            issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.base.base_color"),
                "缺 base_color(三个 0…1 的线性值)",
            ));
            None
        }
    };
    let bindings = value
        .get("bindings")
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str().map(|text| text.to_string()))
                .collect()
        })
        .unwrap_or_default();
    let provenance = value.get("provenance").cloned().unwrap_or_else(Json::obj);
    Some(MaterialDsl {
        id,
        version,
        base,
        layers,
        colors,
        bindings,
        provenance,
        unknown,
        raw: value.clone(),
    })
}

// ===========================================================================
// lint(十条)
// ===========================================================================

pub fn lint(dsl: &MaterialDsl, path: &str, issues: &mut Vec<Issue>) {
    // L6 · 层 id 唯一
    let mut seen: Vec<String> = Vec::new();
    for (index, layer) in dsl.layers.iter().enumerate() {
        let base = format!("{path}:$.structure.layers[{index}]");
        let id = layer.get("id").and_then(|v| v.as_str()).unwrap_or("");
        if id.is_empty() {
            issues.push(Issue::new("MISSING_FIELD", &format!("{base}.id"), "缺层 id"));
        } else if seen.contains(&id.to_string()) {
            issues.push(Issue::new(
                "DUPLICATE_LAYER_ID",
                &format!("{base}.id"),
                format!("层 id 重复:{id}"),
            ));
        } else {
            seen.push(id.to_string());
        }
        // L1 · 图案在词汇表里
        let pattern = match layer.get("pattern").and_then(|v| v.as_str()) {
            Some(text) => text.to_string(),
            None => {
                issues.push(Issue::new(
                    "MISSING_FIELD",
                    &format!("{base}.pattern"),
                    "缺 pattern",
                ));
                continue;
            }
        };
        let table = match pattern_params(&pattern) {
            Some(table) => table,
            None => {
                issues.push(Issue::new(
                    "UNKNOWN_PATTERN",
                    &format!("{base}.pattern"),
                    format!("图案 {pattern:?} 不在词汇表里"),
                ));
                continue;
            }
        };
        // L2 · 参数**不多不少**
        let params = layer.get("params").cloned().unwrap_or_else(Json::obj);
        let given: Vec<String> = params
            .as_obj()
            .map(|items| items.iter().map(|(key, _)| key.clone()).collect())
            .unwrap_or_default();
        for (name, _) in &table {
            if !given.iter().any(|key| key == name) {
                issues.push(Issue::new(
                    "UNKNOWN_PARAM",
                    &format!("{base}.params.{name}"),
                    format!("图案 {pattern} 缺必需参数 {name}"),
                ));
            }
        }
        for name in &given {
            if !table.iter().any(|(key, _)| key == name) {
                issues.push(Issue::new(
                    "UNKNOWN_PARAM",
                    &format!("{base}.params.{name}"),
                    format!("图案 {pattern} 没有这个参数 {name}(参数表封闭)"),
                ));
            }
        }
        // L3 · 取值形态与范围
        for (name, kind) in &table {
            let value = match params.get(name) {
                Some(value) => value,
                None => continue,
            };
            match kind {
                Kind::Number | Kind::Positive | Kind::Ratio => match value.as_f64() {
                    None => issues.push(Issue::new(
                        "PARAM_OUT_OF_RANGE",
                        &format!("{base}.params.{name}"),
                        "不是数字",
                    )),
                    Some(number) => {
                        if *kind == Kind::Positive && !(number > 0.0) {
                            issues.push(Issue::new(
                                "PARAM_OUT_OF_RANGE",
                                &format!("{base}.params.{name}"),
                                format!("必须为正,实际 {number}"),
                            ));
                        }
                        if *kind == Kind::Ratio && !(0.0..=1.0).contains(&number) {
                            issues.push(Issue::new(
                                "PARAM_OUT_OF_RANGE",
                                &format!("{base}.params.{name}"),
                                format!("必须落在 0…1,实际 {number}"),
                            ));
                        }
                    }
                },
                Kind::Density => match density_of(value) {
                    None => issues.push(Issue::new(
                        "PARAM_OUT_OF_RANGE",
                        &format!("{base}.params.{name}"),
                        "必须是正数或两个正数的数组(每米多少格)",
                    )),
                    Some(pair) => {
                        if !(pair[0] > 0.0 && pair[1] > 0.0) {
                            issues.push(Issue::new(
                                "PARAM_OUT_OF_RANGE",
                                &format!("{base}.params.{name}"),
                                "密度必须为正",
                            ));
                        }
                    }
                },
                Kind::Direction => match value.as_arr() {
                    None => issues.push(Issue::new(
                        "TYPE_ERROR",
                        &format!("{base}.params.{name}"),
                        "方向必须是三个数",
                    )),
                    Some(values) => {
                        if values.len() != 3 {
                            issues.push(Issue::new(
                                "TYPE_ERROR",
                                &format!("{base}.params.{name}"),
                                "方向必须是三个数",
                            ));
                            continue;
                        }
                        let mut sum = 0.0;
                        for item in values {
                            sum += item.as_f64().unwrap_or(0.0).powi(2);
                        }
                        if (sum - 1.0).abs() > 1.0e-6 {
                            issues.push(Issue::new(
                                "DIRECTION_NOT_UNIT",
                                &format!("{base}.params.{name}"),
                                format!("方向向量必须单位化(模长 {sum:.9})"),
                            ));
                        }
                    }
                },
            }
        }
    }

    // L5 · 成本预算
    let mut cost = 0i64;
    for layer in &dsl.layers {
        let pattern = layer.get("pattern").and_then(|v| v.as_str()).unwrap_or("");
        let params = layer.get("params").cloned().unwrap_or_else(Json::obj);
        cost += pattern_cost(pattern, &params);
    }
    if cost > BUDGET_EVIDENCE {
        issues.push(Issue::new(
            "BUDGET_EXCEEDED",
            &format!("{path}:$"),
            format!(
                "成本 {cost} > 证据轨上限 {BUDGET_EVIDENCE}(展示轨上限 {BUDGET_DISPLAY})"
            ),
        ));
    }

    // L7 · 不许有时间源/随机源(静态扫描)
    let text = json::to_string(&dsl.raw);
    for needle in ["\"time\"", "\"rand\"", "\"random\"", "\"clock\""] {
        if text.contains(needle) {
            issues.push(Issue::new(
                "NONDETERMINISTIC_SOURCE",
                &format!("{path}:$"),
                format!("出现 {needle} ⇒ 破坏可复现"),
            ));
        }
    }

    // L11 · **细节层**(`residual` 段):声明要合法
    if let Some(residual) = dsl.raw.get("residual") {
        let source = residual.get("source").and_then(|v| v.as_str()).unwrap_or("");
        if source.is_empty() {
            issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.residual.source"),
                "细节层必须写 source(资产 id)",
            ));
        }
        if let Some(mode) = residual.get("mode").and_then(|v| v.as_str()) {
            if !matches!(mode, "multiply" | "overlay" | "add") {
                issues.push(Issue::new(
                    "UNKNOWN_PARAM",
                    &format!("{path}:$.residual.mode"),
                    format!("混合方式 {mode:?} 不认识(只认识 multiply / overlay / add)"),
                ));
            }
        }
        if let Some(strength) = residual.get("strength").and_then(|v| v.as_f64()) {
            if !(0.0..=1.0).contains(&strength) {
                issues.push(Issue::new(
                    "PARAM_OUT_OF_RANGE",
                    &format!("{path}:$.residual.strength"),
                    format!("强度必须落在 0…1,实际 {strength}"),
                ));
            }
        }
    }

    // L10 · 出处完整
    let kind = dsl
        .provenance
        .get("kind")
        .and_then(|v| v.as_str())
        .unwrap_or("");
    if kind.is_empty() {
        issues.push(Issue::new(
            "PROVENANCE_INCOMPLETE",
            &format!("{path}:$.provenance.kind"),
            "缺 provenance.kind",
        ));
    }
    if kind == "model_generated" && dsl.provenance.get("generator").is_none() {
        issues.push(Issue::new(
            "PROVENANCE_INCOMPLETE",
            &format!("{path}:$.provenance.generator"),
            "model_generated ⇒ 必须写 generator(谁生成、怎么评的、花了多少预算)",
        ));
    }
    for key in ["license", "author", "created"] {
        if dsl.provenance.get(key).and_then(|v| v.as_str()).is_none() {
            issues.push(Issue::new(
                "PROVENANCE_INCOMPLETE",
                &format!("{path}:$.provenance.{key}"),
                format!("缺 provenance.{key}"),
            ));
        }
    }

    // 未知字段:接受但记录(前向兼容 + 不静默)
    for key in &dsl.unknown {
        eprintln!("[NOTE] {path}:未知字段(接受但记录):{key}");
    }
}

/// 密度参数 ⇒ `[u, v]`(每米多少格);标量 ⇒ 两个方向相同。
pub fn density_of(value: &Json) -> Option<[f64; 2]> {
    match value {
        Json::Num(number) => {
            if *number > 0.0 {
                Some([*number, *number])
            } else {
                None
            }
        }
        other => {
            let items = other.as_arr()?;
            if items.len() != 2 {
                return None;
            }
            let u = items[0].as_f64()?;
            let v = items[1].as_f64()?;
            if u > 0.0 && v > 0.0 {
                Some([u, v])
            } else {
                None
            }
        }
    }
}

// ===========================================================================
// 编译(DSL ⇒ 旧材质绑定)
// ===========================================================================

/// 编译结果:一个装配件的材质绑定。
pub struct Binding {
    pub part_id: String,
    pub texture: Texture,
    pub uv_scale: [f64; 2],
    pub color_a: [f64; 3],
    pub color_b: [f64; 3],
    pub source_id: String,
    pub source_version: String,
    pub note: String,
}

pub fn compile(dsl: &MaterialDsl, path: &str, issues: &mut Vec<Issue>) -> Vec<Binding> {
    let mut out: Vec<Binding> = Vec::new();
    if dsl.bindings.is_empty() {
        issues.push(Issue::new(
            "MISSING_FIELD",
            &format!("{path}:$.bindings"),
            "这份材质没有绑定任何装配件(bindings 为空)",
        ));
        return out;
    }
    let (color_a, color_b) = match dsl.colors {
        Some(colors) => colors,
        None => return out,
    };
    // 只支持**单层**结构:多层的合成语义还没在渲染器里实现 ⇒ 明确拒收(不半吊子)。
    if dsl.layers.len() > 1 {
        issues.push(Issue::new(
            "UNSUPPORTED_MULTI_LAYER",
            &format!("{path}:$.structure.layers"),
            "目前只支持单层结构(多层合成语义尚未在渲染器实现)",
        ));
        return out;
    }
    let layer = match dsl.layers.first() {
        Some(layer) => layer.clone(),
        None => {
            issues.push(Issue::new(
                "MISSING_FIELD",
                &format!("{path}:$.structure.layers"),
                "缺结构层",
            ));
            return out;
        }
    };
    let pattern = layer.get("pattern").and_then(|v| v.as_str()).unwrap_or("");
    let texture = match Texture::parse(pattern) {
        Some(texture) => texture,
        None => {
            issues.push(Issue::new(
                "UNKNOWN_PATTERN",
                &format!("{path}:$.structure.layers[0].pattern"),
                format!("图案 {pattern:?} 还没有对应的确定性实现"),
            ));
            return out;
        }
    };
    let params = layer.get("params").cloned().unwrap_or_else(Json::obj);
    let density = match density_of(params.get("density").unwrap_or(&Json::Null)) {
        Some(pair) => pair,
        None => {
            issues.push(Issue::new(
                "PARAM_OUT_OF_RANGE",
                &format!("{path}:$.structure.layers[0].params.density"),
                "缺合法密度",
            ));
            return out;
        }
    };
    let note = dsl
        .raw
        .get("notes")
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|item| item.as_str())
                .collect::<Vec<_>>()
                .join(" · ")
        })
        .unwrap_or_default();
    for part_id in &dsl.bindings {
        out.push(Binding {
            part_id: part_id.clone(),
            texture,
            uv_scale: density,
            color_a,
            color_b,
            source_id: format!("material-dsl:{}", dsl.id),
            source_version: dsl.version.clone(),
            note: note.clone(),
        });
    }
    out
}

/// 编译成**渲染器可直接吃的**材质(与 `cprime_tex::Material` 同形)。
/// 从 DSL 的 `residual` 段读出**细节层**声明。
pub fn residual_of(dsl: &MaterialDsl) -> Option<Residual> {
    let residual = dsl.raw.get("residual")?;
    let source = residual.get("source")?.as_str()?.to_string();
    let mode = residual
        .get("mode")
        .and_then(|v| v.as_str())
        .unwrap_or("multiply")
        .to_string();
    let strength = residual
        .get("strength")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.35)
        .clamp(0.0, 1.0);
    let scale = residual
        .get("scale")
        .and_then(|v| v.as_f64())
        .unwrap_or(120.0)
        .max(1.0);
    // ★ 两个"强度"是**观感参数**(细节层对粗糙度/法线的影响)⇒ 默认 0(不扰动)。
    let roughness_strength = residual
        .get("roughness_strength")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.0)
        .clamp(0.0, 1.0);
    let normal_strength = residual
        .get("normal_strength")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.0)
        .clamp(0.0, 2.0);
    // ★ **金属度**的调制强度(细节图的金属度 − 0.5)乘上它;缺省 0 ⇒ 不改金属度(旧行为)。
    let metallic_strength = residual
        .get("metallic_strength")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.0)
        .clamp(0.0, 1.0);
    Some(Residual {
        source,
        mode,
        strength,
        scale,
        roughness_strength,
        normal_strength,
        metallic_strength,
    })
}

pub fn compile_to_materials(dsl: &MaterialDsl, path: &str, issues: &mut Vec<Issue>) -> Vec<Material> {
    let metallic = dsl
        .base
        .get("metallic")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.0);
    let roughness = dsl
        .base
        .get("roughness")
        .and_then(|v| v.as_f64())
        .unwrap_or(0.5);
    // ★ **基色取哪儿**:material(材质本色)/ part(装配件漆色)。
    let color_source = dsl
        .base
        .get("color_source")
        .and_then(|v| v.as_str())
        .unwrap_or("material")
        .to_string();
    compile(dsl, path, issues)
        .into_iter()
        .map(|binding| Material {
            part_id: binding.part_id,
            texture: binding.texture,
            uv_scale: binding.uv_scale,
            color_a: Material::to_u8(binding.color_a),
            color_b: Material::to_u8(binding.color_b),
            source_id: binding.source_id,
            source_version: binding.source_version,
            note: binding.note,
            metallic,
            roughness,
            residual: residual_of(dsl),
            color_source: color_source.clone(),
        })
        .collect()
}

// ===========================================================================
// 断言
// ===========================================================================

pub fn check_assertions(dsl: &MaterialDsl, path: &str, issues: &mut Vec<Issue>) {
    let list = match dsl.raw.get("assertions").and_then(|v| v.as_arr()) {
        Some(items) => items.clone(),
        None => return,
    };
    let bindings = compile(dsl, path, &mut Vec::new());
    let binding = match bindings.first() {
        Some(binding) => binding,
        None => {
            issues.push(Issue::new(
                "ASSERTION_FAILED",
                &format!("{path}:$.assertions"),
                "断言没法跑(材质编译不出来)",
            ));
            return;
        }
    };
    // 采样用的材质(与渲染器同款)。
    let material = Material {
        part_id: binding.part_id.clone(),
        texture: binding.texture,
        uv_scale: binding.uv_scale,
        color_a: Material::to_u8(binding.color_a),
        color_b: Material::to_u8(binding.color_b),
        source_id: binding.source_id.clone(),
        source_version: binding.source_version.clone(),
        note: binding.note.clone(),
        metallic: 0.0,
        residual: None,
        color_source: "material".to_string(),
        roughness: 0.5,
    };
    for (index, item) in list.iter().enumerate() {
        let base = format!("{path}:$.assertions[{index}]");
        let kind = item.get("type").and_then(|v| v.as_str()).unwrap_or("");
        match kind {
            "value_range" | "mean_in_range" => {
                let (min, mean) = sample_luminance(&material);
                let lo = item.get("min").and_then(|v| v.as_f64()).unwrap_or(0.0);
                let hi = item.get("max").and_then(|v| v.as_f64()).unwrap_or(1.0);
                let value = if kind == "value_range" { min } else { mean };
                if value < lo - 1.0e-9 || value > hi + 1.0e-9 {
                    issues.push(Issue::new(
                        "ASSERTION_FAILED",
                        &base,
                        format!("{kind} 不成立:实测 {value:.6} 不在 [{lo}, {hi}](亮度 0…1)"),
                    ));
                }
            }
            "density" => {
                // 期望值可以是标量(各向同性)或 [u, v](各向异性)。
                let expect = match item.get("expect") {
                    Some(value) => match value.as_arr() {
                        Some(items) if items.len() == 2 => Some([
                            items[0].as_f64().unwrap_or(0.0),
                            items[1].as_f64().unwrap_or(0.0),
                        ]),
                        _ => value.as_f64().map(|number| [number, number]),
                    },
                    None => None,
                };
                let actual = item
                    .get("layer")
                    .and_then(|v| v.as_str())
                    .and_then(|layer_id| {
                        dsl.layers.iter().find(|layer| {
                            layer.get("id").and_then(|v| v.as_str()) == Some(layer_id)
                        })
                    })
                    .and_then(|layer| layer.get("params"))
                    .and_then(|params| params.get("density"))
                    .and_then(density_of);
                match (expect, actual) {
                    (Some(expect), Some(actual)) => {
                        if (expect[0] - actual[0]).abs() > 1.0e-9
                            || (expect[1] - actual[1]).abs() > 1.0e-9
                        {
                            issues.push(Issue::new(
                                "ASSERTION_FAILED",
                                &base,
                                format!(
                                    "密度不符:期望 [{}, {}],实际 [{}, {}]",
                                    expect[0], expect[1], actual[0], actual[1]
                                ),
                            ));
                        }
                    }
                    _ => issues.push(Issue::new(
                        "ASSERTION_FAILED",
                        &base,
                        "密度断言跑不了(找不到层或密度)",
                    )),
                }
            }
            "direction_orthogonal" => {
                let a = item
                    .get("a")
                    .and_then(|v| v.as_str())
                    .and_then(|name| {
                        dsl.layers.iter().find(|layer| {
                            layer.get("id").and_then(|v| v.as_str()) == Some(name)
                        })
                    })
                    .and_then(|layer| layer.get("params"))
                    .and_then(|params| params.get("direction"))
                    .and_then(|v| v.as_arr())
                    .map(|values| {
                        [
                            values[0].as_f64().unwrap_or(0.0),
                            values[1].as_f64().unwrap_or(0.0),
                            values[2].as_f64().unwrap_or(0.0),
                        ]
                    });
                let b = item.get("b").and_then(|v| v.as_arr()).map(|values| {
                    [
                        values[0].as_f64().unwrap_or(0.0),
                        values[1].as_f64().unwrap_or(0.0),
                        values[2].as_f64().unwrap_or(0.0),
                    ]
                });
                match (a, b) {
                    (Some(a), Some(b)) => {
                        let dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
                        if dot.abs() > 1.0e-6 {
                            issues.push(Issue::new(
                                "ASSERTION_FAILED",
                                &base,
                                format!("两个方向不垂直(点积 {dot:.9})"),
                            ));
                        }
                    }
                    _ => issues.push(Issue::new(
                        "ASSERTION_FAILED",
                        &base,
                        "方向断言跑不了(找不到层或方向)",
                    )),
                }
            }
            "anisotropy_present" => {
                let min = item.get("min").and_then(|v| v.as_f64()).unwrap_or(0.0);
                let actual = dsl
                    .base
                    .get("anisotropy")
                    .and_then(|v| v.as_f64())
                    .unwrap_or(0.0);
                if actual < min {
                    issues.push(Issue::new(
                        "ASSERTION_FAILED",
                        &base,
                        format!("各向异性 {actual} < 要求的 {min}"),
                    ));
                }
            }
            other => issues.push(Issue::new(
                "UNSUPPORTED_ASSERTION",
                &base,
                format!("断言类型 {other:?} 还没实现(不许静默放过)"),
            )),
        }
    }
}

/// 在确定性网格上采样 ⇒ (最小亮度, 平均亮度)。
pub fn sample_luminance(material: &Material) -> (f64, f64) {
    let mut min = 1.0_f64;
    let mut sum = 0.0_f64;
    let mut count = 0usize;
    let normals = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];
    for normal in normals {
        for i in 0..32 {
            for j in 0..32 {
                let p = [i as f64 / 32.0 * 0.5, j as f64 / 32.0 * 0.5, 0.25];
                let color = tex::sample(material, p, normal);
                let luma = (color[0] as f64 * 0.2126
                    + color[1] as f64 * 0.7152
                    + color[2] as f64 * 0.0722)
                    / 255.0;
                if luma < min {
                    min = luma;
                }
                sum += luma;
                count += 1;
            }
        }
    }
    (min, if count == 0 { 0.0 } else { sum / count as f64 })
}

/// 供 CLI 用:把编译结果转成 JSON 绑定。
pub fn binding_to_json(binding: &Binding) -> Json {
    let mut entry = Json::obj();
    entry.set("part_id", Json::from_str(&binding.part_id));
    entry.set("texture", Json::from_str(binding.texture.as_str()));
    entry.set(
        "uv_scale",
        Json::arr(vec![
            Json::from_f64(binding.uv_scale[0]),
            Json::from_f64(binding.uv_scale[1]),
        ]),
    );
    entry.set(
        "params",
        jobj! {
            "color_a" => Json::arr(vec![
                Json::from_f64(binding.color_a[0]),
                Json::from_f64(binding.color_a[1]),
                Json::from_f64(binding.color_a[2]),
            ]),
            "color_b" => Json::arr(vec![
                Json::from_f64(binding.color_b[0]),
                Json::from_f64(binding.color_b[1]),
                Json::from_f64(binding.color_b[2]),
            ]),
        },
    );
    entry.set(
        "source",
        jobj! {
            "id" => Json::from_str(&binding.source_id),
            "version" => Json::from_str(&binding.source_version),
        },
    );
    if !binding.note.is_empty() {
        entry.set("note", Json::from_str(&binding.note));
    }
    entry
}
