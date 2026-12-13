//! 数值与单位的表示(T0-2 的 Rust 落法)。
//!
//! 与 Python 参考实现([`../../kernel/units.py`](../../kernel/units.py))**逐值等价**:
//! 同样的基单位集 · 同样的前缀表 · 同样的相容性判据(指数向量相同即相容)· 同样的换算。
//!
//! 量纲**只存在于定义层**(SP-28):程序内的裸数字不拦,只在证据里标"未声明量纲"。

use std::collections::BTreeMap;

use crate::json::Json;

pub const DIMENSIONLESS: &str = "1";
pub const UNDECLARED_DIMENSION: &str = "未声明量纲";

/// 基单位 → 量纲名
pub const BASE_UNITS: [(&str, &str); 7] = [
    ("m", "length"),
    ("kg", "mass"),
    ("s", "time"),
    ("A", "current"),
    ("K", "temperature"),
    ("mol", "substance"),
    ("cd", "luminous"),
];

/// 导出单位 → (基单位表达式, 比例)
pub const DERIVED_UNITS: [(&str, (&str, f64)); 6] = [
    ("N", ("kg*m/s^2", 1.0)),
    ("J", ("kg*m^2/s^2", 1.0)),
    ("W", ("kg*m^2/s^3", 1.0)),
    ("Pa", ("kg/(m*s^2)", 1.0)),
    ("Hz", ("1/s", 1.0)),
    ("L", ("m^3", 1e-3)),
];

/// 前缀 → 比例
pub const PREFIXES: [(&str, f64); 20] = [
    ("Y", 1e24),
    ("Z", 1e21),
    ("E", 1e18),
    ("P", 1e15),
    ("T", 1e12),
    ("G", 1e9),
    ("M", 1e6),
    ("k", 1e3),
    ("h", 1e2),
    ("da", 1e1),
    ("d", 1e-1),
    ("c", 1e-2),
    ("m", 1e-3),
    ("u", 1e-6),
    ("n", 1e-9),
    ("p", 1e-12),
    ("f", 1e-15),
    ("a", 1e-18),
    ("z", 1e-21),
    ("y", 1e-24),
];

#[derive(Clone, Debug, PartialEq)]
pub struct Dimension {
    /// 基单位指数向量(有序)
    exponents: Vec<(String, i32)>,
    /// 该单位的数值 × scale = 基单位下的数值
    scale: f64,
    /// 原始文本(证据里写出来的样子)
    text: String,
}

impl Dimension {
    pub fn dimensionless() -> Dimension {
        Dimension {
            exponents: Vec::new(),
            scale: 1.0,
            text: DIMENSIONLESS.to_string(),
        }
    }

    pub fn parse(text: &str) -> Result<Dimension, String> {
        let raw = text.trim();
        if raw.is_empty() || raw == "1" || raw == "-" {
            return Ok(Dimension::dimensionless());
        }
        let (exponents, scale) = parse_expression(raw, raw)?;
        Ok(Dimension {
            exponents,
            scale,
            text: raw.to_string(),
        })
    }

    pub fn text(&self) -> &str {
        &self.text
    }

    pub fn scale(&self) -> f64 {
        self.scale
    }

    pub fn exponents(&self) -> &[(String, i32)] {
        &self.exponents
    }

    /// 相容 = 指数向量相同(单位不同无妨:m 与 mm 相容)。
    pub fn compatible_with(&self, other: &Dimension) -> bool {
        self.exponents == other.exponents
    }

    /// **同一个单位**(指数向量相同 **且** 比例相同):m 与 mm **不是**同一个单位。
    ///
    /// 公式的输入声明用这个判据(比 [`compatible_with`](Self::compatible_with) 严):
    /// 值是按**声明的单位**解释的 ⇒ 比例不同就会差一个 10^k。
    pub fn same_unit_as(&self, other: &Dimension) -> bool {
        self.compatible_with(other) && self.scale == other.scale
    }

    /// 量纲相乘(指数相加 · 比例相乘)。
    pub fn multiply(&self, other: &Dimension) -> Dimension {
        Dimension {
            exponents: merge_exponents(&self.exponents, &other.exponents, 1),
            scale: self.scale * other.scale,
            text: format!("({})·({})", self.text, other.text),
        }
    }

    /// 量纲相除(指数相减 · 比例相除)。
    pub fn divide(&self, other: &Dimension) -> Dimension {
        Dimension {
            exponents: merge_exponents(&self.exponents, &other.exponents, -1),
            scale: self.scale / other.scale,
            text: format!("({})/({})", self.text, other.text),
        }
    }

    /// 量纲的整数次幂(指数相乘 · 比例相乘)。
    pub fn power(&self, exponent: i32) -> Dimension {
        Dimension {
            exponents: self
                .exponents
                .iter()
                .map(|(name, value)| (name.clone(), value * exponent))
                .collect(),
            scale: self.scale.powi(exponent),
            text: format!("({})^{}", self.text, exponent),
        }
    }

    /// 这个量纲是不是**无量纲**。
    pub fn is_dimensionless(&self) -> bool {
        self.exponents.is_empty()
    }

    /// 量纲的**平方根**(指数取半)。
    ///
    /// 指数必须是**偶数**(否则开不出量纲)⇒ 失败返回 `Err`。
    pub fn root(&self) -> Result<Dimension, String> {
        if self.exponents.iter().any(|(_, exponent)| exponent % 2 != 0) {
            return Err(format!("{} 开不了方(指数不是偶数)", self.text));
        }
        Ok(Dimension {
            exponents: self
                .exponents
                .iter()
                .map(|(name, exponent)| (name.clone(), exponent / 2))
                .collect(),
            scale: self.scale.sqrt(),
            text: format!("√({})", self.text),
        })
    }

    pub fn to_base(&self, value: f64) -> f64 {
        value * self.scale
    }

    pub fn from_base(&self, value_base: f64) -> f64 {
        value_base / self.scale
    }

    pub fn convert(&self, value: f64, to: &Dimension) -> Result<f64, String> {
        if !self.compatible_with(to) {
            return Err(format!("量纲不相容: {} → {}", self.text, to.text));
        }
        Ok(self.to_base(value) / to.scale)
    }
}

/// 解析量纲字符串;`None` 或空串 ⇒ 没有声明量纲。
pub fn parse_dimension(text: Option<&str>) -> Result<Option<Dimension>, String> {
    match text {
        None => Ok(None),
        Some(raw) => {
            if raw.trim().is_empty() {
                Ok(None)
            } else {
                Ok(Some(Dimension::parse(raw)?))
            }
        }
    }
}

/// 证据里写量纲用的文本;没声明 ⇒ `未声明量纲`。
pub fn dimension_text(dim: Option<&Dimension>) -> String {
    match dim {
        Some(d) => d.text().to_string(),
        None => UNDECLARED_DIMENSION.to_string(),
    }
}

/// 两个指数向量按 `sign` 合并(`+1` 相加 · `-1` 相减)。
fn merge_exponents(
    left: &[(String, i32)],
    right: &[(String, i32)],
    sign: i32,
) -> Vec<(String, i32)> {
    let mut merged: Vec<(String, i32)> = Vec::with_capacity(left.len() + right.len());
    let mut push = |name: &str, value: i32| {
        if value == 0 {
            return;
        }
        match merged.iter_mut().find(|(existing, _)| existing == name) {
            Some(entry) => entry.1 += value,
            None => merged.push((name.to_string(), value)),
        }
    };
    for (name, value) in left {
        push(name, *value);
    }
    for (name, value) in right {
        push(name, sign * *value);
    }
    // 指数归零的项要**去掉**(否则 `m/s ÷ m/s` 会留下 [m:0, s:0] ⇒ 不算"无量纲")
    merged.retain(|(_, value)| *value != 0);
    merged.sort_by(|a, b| a.0.cmp(&b.0));
    merged
}

fn split_power(factor: &str) -> Result<(String, i32), String> {
    if let Some((name, power)) = factor.split_once('^') {
        let power: i32 = power
            .trim()
            .parse()
            .map_err(|_| format!("因子 {:?} 的指数不是整数", factor))?;
        Ok((name.trim().to_string(), power))
    } else {
        Ok((factor.to_string(), 1))
    }
}

fn parse_expression(raw: &str, whole: &str) -> Result<(Vec<(String, i32)>, f64), String> {
    let mut exponents: BTreeMap<String, i32> = BTreeMap::new();
    let mut scale = 1.0f64;
    for (index, part) in raw.split('/').enumerate() {
        let sign = if index == 0 { 1 } else { -1 };
        let part = part.trim().trim_matches(|c| c == '(' || c == ')').trim();
        if part.is_empty() {
            return Err(format!("量纲 {:?} 解析失败:空的除数项", whole));
        }
        for factor in part.split('*') {
            let factor = factor.trim().trim_matches(|c| c == '(' || c == ')').trim();
            if factor.is_empty() {
                return Err(format!("量纲 {:?} 解析失败:空的因子", whole));
            }
            let (name, power) = split_power(factor)?;
            let (unit_exponents, unit_scale) = unit_exponents(&name)?;
            for (base, exp) in unit_exponents {
                let entry = exponents.entry(base).or_insert(0);
                *entry += sign * exp * power;
            }
            scale *= unit_scale.powi(sign * power);
        }
    }
    let list: Vec<(String, i32)> = exponents.into_iter().collect();
    Ok((list, scale))
}

fn unit_exponents(name: &str) -> Result<(Vec<(String, i32)>, f64), String> {
    if BASE_UNITS.iter().any(|(unit, _)| *unit == name) {
        return Ok((vec![(name.to_string(), 1)], 1.0));
    }
    if let Some((_, (expr, factor))) = DERIVED_UNITS.iter().find(|(unit, _)| *unit == name) {
        let (exponents, _) = parse_expression(expr, expr)?;
        return Ok((exponents, *factor));
    }
    // ★ 2026-12-09 补：**一转(revolution) = 无量纲计数** ⇒ `m/rev` ⇒ m(每转的米数 = 导程)
    //   触发:coffee 空间 `drive.lead` 的量纲写作 "m/rev" ⇒ 装载期报"未知单位 rev" ⇒ 空间装不进来。
    //   注:不能放进 DERIVED_UNITS —— 那张表的基表达式要走 parse_expression ⇒ "1" 解析不了 ⇒ 故在此特判为无量纲。
    if name == "rev" {
        return Ok((Vec::new(), 1.0));
    }
    // 前缀 + 基单位
    let chars: Vec<char> = name.chars().collect();
    for plen in [2usize, 1usize] {
        if chars.len() <= plen {
            continue;
        }
        let prefix: String = chars[..plen].iter().collect();
        let rest: String = chars[plen..].iter().collect();
        if let Some((_, scale)) = PREFIXES.iter().find(|(p, _)| *p == prefix) {
            if BASE_UNITS.iter().any(|(unit, _)| *unit == rest) {
                return Ok((vec![(rest, 1)], *scale));
            }
        }
    }
    // 前缀 + 导出单位
    if chars.len() > 1 {
        let prefix: String = chars[..1].iter().collect();
        let rest: String = chars[1..].iter().collect();
        if let Some((_, scale)) = PREFIXES.iter().find(|(p, _)| *p == prefix) {
            if let Some((_, (expr, factor))) = DERIVED_UNITS.iter().find(|(unit, _)| *unit == rest) {
                let (exponents, _) = parse_expression(expr, expr)?;
                return Ok((exponents, scale * factor));
            }
        }
    }
    Err(format!("未知单位 {:?}", name))
}

/// Python 风格的浮点文本(诊断文案要与参考实现逐字一致)。
pub fn py_repr(value: f64) -> String {
    if value.is_nan() {
        return "nan".to_string();
    }
    if value.is_infinite() {
        return if value > 0.0 { "inf" } else { "-inf" }.to_string();
    }
    if value == value.trunc() && value.abs() < 1e16 {
        return format!("{:.1}", value);
    }
    let magnitude = value.abs();
    if magnitude != 0.0 && (magnitude < 1e-4 || magnitude >= 1e16) {
        let text = format!("{:e}", value);
        if let Some((mantissa, exponent)) = text.split_once('e') {
            if let Ok(exponent) = exponent.parse::<i32>() {
                return format!("{}e{:+03}", mantissa, exponent);
            }
        }
        return text;
    }
    format!("{}", value)
}

/// Python 风格的字符串 repr(诊断文案要与参考实现逐字一致)。
pub fn py_repr_str(text: &str) -> String {
    let quote = if text.contains('\'') && !text.contains('"') {
        '"'
    } else {
        '\''
    };
    let mut out = String::with_capacity(text.len() + 2);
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
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

// ---- 值的编码 ---------------------------------------------------------------

/// **非有限值的文本**(ADR-0041 数值域契约):`NaN` / `Infinity` / `-Infinity`。
///
/// ⚠ 必须是**字符串**而不是裸字面量 —— 裸的 `NaN` / `Infinity` **不是合法 JSON**
/// ⇒ 让整份信封读不回来(ADR-0041 §3)。
pub fn non_finite_text(value: f64) -> &'static str {
    if value.is_nan() {
        "NaN"
    } else if value > 0.0 {
        "Infinity"
    } else {
        "-Infinity"
    }
}

/// 状态里存的值。**与 Python 参考实现一一对应**。
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    Num(f64),
    Int(i64),
    Text(String),
    List(Vec<f64>),
}

impl Value {
    pub fn to_json(&self) -> Json {
        match self {
            Value::Num(v) => Json::from_f64(*v),
            Value::Int(v) => Json::from_i64(*v),
            Value::Text(v) => Json::from_str(v),
            Value::List(items) => {
                Json::Arr(items.iter().map(|v| Json::from_f64(*v)).collect())
            }
        }
    }

    pub fn from_json(value: &Json) -> Option<Value> {
        match value {
            Json::Int(v) => Some(Value::Int(*v)),
            Json::Num(v) => Some(Value::Num(*v)),
            Json::Str(v) => Some(Value::Text(v.clone())),
            Json::Bool(v) => Some(Value::Int(if *v { 1 } else { 0 })),
            Json::Arr(items) => {
                let mut numbers = Vec::with_capacity(items.len());
                for item in items {
                    numbers.push(item.as_f64()?);
                }
                Some(Value::List(numbers))
            }
            _ => None,
        }
    }

    pub fn numeric(&self) -> Option<f64> {
        match self {
            Value::Num(v) => Some(*v),
            Value::Int(v) => Some(*v as f64),
            Value::Text(_) => None,
            Value::List(items) if items.len() == 1 => Some(items[0]),
            Value::List(_) => None,
        }
    }
}

// ---- 单元测试(纯函数的边界用例) ----------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dimensionless_is_the_empty_expression() {
        let dim = Dimension::parse("1").expect("1 是无量纲");
        assert_eq!(dim.exponents().len(), 0);
        assert_eq!(dim.scale(), 1.0);
        assert_eq!(dim.text(), "1");
        assert!(dim.compatible_with(&Dimension::dimensionless()));
    }

    #[test]
    fn prefixes_scale_the_unit() {
        let mm = Dimension::parse("mm").expect("mm 是长度");
        let m = Dimension::parse("m").expect("m 是长度");
        assert!(mm.compatible_with(&m), "mm 与 m 相容");
        assert!((mm.scale() - 1e-3).abs() < 1e-15);
        // 换算:1 mm = 0.001 m
        let converted = mm.convert(1.0, &m).expect("相容 ⇒ 可换算");
        assert!((converted - 1e-3).abs() < 1e-15);
        let back = m.convert(converted, &mm).expect("相容 ⇒ 可换算");
        assert!((back - 1.0).abs() < 1e-12);
    }

    #[test]
    fn derived_units_have_the_right_dimension() {
        let newton = Dimension::parse("N").expect("N 是力");
        let explicit = Dimension::parse("kg*m/s^2").expect("显式表达式能解析");
        let metre = Dimension::parse("m").expect("m 是长度");
        let second = Dimension::parse("s").expect("s 是时间");
        assert!(newton.compatible_with(&explicit), "N 与 kg*m/s^2 同量纲");
        assert!(!newton.compatible_with(&metre));
        assert!(!newton.compatible_with(&second));
    }

    #[test]
    fn incompatible_dimensions_are_refused() {
        let metre = Dimension::parse("m").expect("m 是长度");
        let second = Dimension::parse("s").expect("s 是时间");
        let err = metre.convert(1.0, &second).expect_err("量纲不相容");
        assert!(err.contains("不相容"), "错误要说清:{}", err);
    }

    #[test]
    fn undeclared_dimension_is_marked() {
        assert_eq!(dimension_text(None), UNDECLARED_DIMENSION);
        assert_eq!(
            dimension_text(Some(&Dimension::parse("m").expect("m 是长度"))),
            "m"
        );
    }

    #[test]
    fn parse_dimension_distinguishes_absent_from_empty() {
        assert!(parse_dimension(None).expect("None 不是错").is_none());
        assert!(parse_dimension(Some("  ")).expect("空串不是错").is_none());
        assert!(parse_dimension(Some("m")).expect("m 能解析").is_some());
    }
}
