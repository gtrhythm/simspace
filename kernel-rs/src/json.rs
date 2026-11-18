//! 最小 JSON 实现(内核**零第三方依赖** ⇒ 自己写)。
//!
//! 只做内核需要的事:**解析** + **序列化**。
//! 序列化时**对象键保持插入顺序**(与 Python `dict` 一致)—— 信封的字段顺序因此可复核。
//!
//! 数值:`f64` 用 Rust 的最短往返表示(`{}` 格式化);`i64` 用整数文本。

use std::collections::BTreeMap;
use std::fmt::Write as _;

#[derive(Clone, Debug, PartialEq)]
pub enum Json {
    Null,
    Bool(bool),
    Int(i64),
    Num(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
    /// **预渲染**的 JSON 片段(输出时原样写出)—— 热路径上避免逐字段建树。
    Raw(String),
}

impl Json {
    pub fn obj() -> Json {
        Json::Obj(Vec::new())
    }

    pub fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Obj(items) => items.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    pub fn set(&mut self, key: &str, value: Json) {
        if let Json::Obj(items) = self {
            for item in items.iter_mut() {
                if item.0 == key {
                    item.1 = value;
                    return;
                }
            }
            items.push((key.to_string(), value));
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            Json::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Json::Int(i) => Some(*i as f64),
            Json::Num(n) => Some(*n),
            Json::Bool(b) => Some(if *b { 1.0 } else { 0.0 }),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            Json::Int(i) => Some(*i),
            Json::Num(n) => Some(*n as i64),
            Json::Bool(b) => Some(if *b { 1 } else { 0 }),
            _ => None,
        }
    }

    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Json::Bool(b) => Some(*b),
            _ => None,
        }
    }

    pub fn as_arr(&self) -> Option<&Vec<Json>> {
        match self {
            Json::Arr(items) => Some(items),
            _ => None,
        }
    }

    pub fn as_obj_mut(&mut self) -> Option<&mut Vec<(String, Json)>> {
        match self {
            Json::Obj(items) => Some(items),
            _ => None,
        }
    }

    pub fn as_obj(&self) -> Option<&Vec<(String, Json)>> {
        match self {
            Json::Obj(items) => Some(items),
            _ => None,
        }
    }

    pub fn is_null(&self) -> bool {
        matches!(self, Json::Null)
    }

    /// 直接写一段预渲染的 JSON(热路径:快照的分片记录)。
    pub fn raw(text: String) -> Json {
        Json::Raw(text)
    }

    /// 便捷构造
    pub fn from_f64(v: f64) -> Json {
        Json::Num(v)
    }

    pub fn from_i64(v: i64) -> Json {
        Json::Int(v)
    }

    pub fn from_str(v: &str) -> Json {
        Json::Str(v.to_string())
    }

    pub fn arr(items: Vec<Json>) -> Json {
        Json::Arr(items)
    }
}

/// 便捷宏:构造对象
#[macro_export]
macro_rules! jobj {
    ($($k:expr => $v:expr),* $(,)?) => {{
        let mut items: Vec<(String, $crate::json::Json)> = Vec::new();
        $( items.push(($k.to_string(), $v)); )*
        $crate::json::Json::Obj(items)
    }};
}

// ---- 解析 -------------------------------------------------------------------

pub fn parse(text: &str) -> Result<Json, String> {
    let bytes: Vec<char> = text.chars().collect();
    let mut parser = Parser { chars: &bytes, pos: 0 };
    parser.skip_ws();
    let value = parser.value()?;
    parser.skip_ws();
    if parser.pos != parser.chars.len() {
        return Err("JSON 后面还有内容".to_string());
    }
    Ok(value)
}

struct Parser<'a> {
    chars: &'a [char],
    pos: usize,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> Option<char> {
        self.chars.get(self.pos).copied()
    }

    fn skip_ws(&mut self) {
        while let Some(c) = self.peek() {
            if c == ' ' || c == '\t' || c == '\n' || c == '\r' {
                self.pos += 1;
            } else {
                break;
            }
        }
    }

    fn expect(&mut self, c: char) -> Result<(), String> {
        if self.peek() == Some(c) {
            self.pos += 1;
            Ok(())
        } else {
            Err(format!("JSON 里期待 {:?},实际 {:?}", c, self.peek()))
        }
    }

    fn literal(&mut self, word: &str) -> Result<(), String> {
        for expected in word.chars() {
            if self.peek() != Some(expected) {
                return Err(format!("JSON 里期待字面量 {:?}", word));
            }
            self.pos += 1;
        }
        Ok(())
    }

    fn value(&mut self) -> Result<Json, String> {
        match self.peek() {
            None => Err("JSON 意外结束".to_string()),
            Some('{') => self.object(),
            Some('[') => self.array(),
            Some('"') => Ok(Json::Str(self.string()?)),
            Some('t') => {
                self.literal("true")?;
                Ok(Json::Bool(true))
            }
            Some('f') => {
                self.literal("false")?;
                Ok(Json::Bool(false))
            }
            Some('n') => {
                self.literal("null")?;
                Ok(Json::Null)
            }
            Some(_) => self.number(),
        }
    }

    fn object(&mut self) -> Result<Json, String> {
        self.expect('{')?;
        let mut items: Vec<(String, Json)> = Vec::new();
        self.skip_ws();
        if self.peek() == Some('}') {
            self.pos += 1;
            return Ok(Json::Obj(items));
        }
        loop {
            self.skip_ws();
            let key = self.string()?;
            self.skip_ws();
            self.expect(':')?;
            self.skip_ws();
            let value = self.value()?;
            items.push((key, value));
            self.skip_ws();
            match self.peek() {
                Some(',') => {
                    self.pos += 1;
                }
                Some('}') => {
                    self.pos += 1;
                    break;
                }
                other => return Err(format!("JSON 对象里期待 ',' 或 '}}',实际 {:?}", other)),
            }
        }
        Ok(Json::Obj(items))
    }

    fn array(&mut self) -> Result<Json, String> {
        self.expect('[')?;
        let mut items: Vec<Json> = Vec::new();
        self.skip_ws();
        if self.peek() == Some(']') {
            self.pos += 1;
            return Ok(Json::Arr(items));
        }
        loop {
            self.skip_ws();
            items.push(self.value()?);
            self.skip_ws();
            match self.peek() {
                Some(',') => {
                    self.pos += 1;
                }
                Some(']') => {
                    self.pos += 1;
                    break;
                }
                other => return Err(format!("JSON 数组里期待 ',' 或 ']',实际 {:?}", other)),
            }
        }
        Ok(Json::Arr(items))
    }

    fn string(&mut self) -> Result<String, String> {
        self.expect('"')?;
        let mut out = String::new();
        loop {
            let c = self.peek().ok_or("JSON 字符串意外结束")?;
            self.pos += 1;
            match c {
                '"' => break,
                '\\' => {
                    let esc = self.peek().ok_or("JSON 转义意外结束")?;
                    self.pos += 1;
                    match esc {
                        '"' => out.push('"'),
                        '\\' => out.push('\\'),
                        '/' => out.push('/'),
                        'b' => out.push('\u{8}'),
                        'f' => out.push('\u{c}'),
                        'n' => out.push('\n'),
                        'r' => out.push('\r'),
                        't' => out.push('\t'),
                        'u' => {
                            let mut code = 0u32;
                            for _ in 0..4 {
                                let digit = self.peek().ok_or("JSON \\u 转义不完整")?;
                                self.pos += 1;
                                code = code * 16
                                    + digit
                                        .to_digit(16)
                                        .ok_or_else(|| "JSON \\u 转义不是十六进制".to_string())?;
                            }
                            if (0xD800..0xDC00).contains(&code) {
                                // 代理对
                                if self.peek() == Some('\\') {
                                    self.pos += 1;
                                    if self.peek() == Some('u') {
                                        self.pos += 1;
                                        let mut low = 0u32;
                                        for _ in 0..4 {
                                            let digit = self.peek().ok_or("JSON \\u 转义不完整")?;
                                            self.pos += 1;
                                            low = low * 16
                                                + digit.to_digit(16).ok_or_else(|| {
                                                    "JSON \\u 转义不是十六进制".to_string()
                                                })?;
                                        }
                                        let combined =
                                            0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                                        out.push(char::from_u32(combined).ok_or("JSON 代理对无效")?);
                                        continue;
                                    }
                                }
                                out.push('\u{FFFD}');
                            } else {
                                out.push(char::from_u32(code).unwrap_or('\u{FFFD}'));
                            }
                        }
                        other => return Err(format!("JSON 未知转义 {:?}", other)),
                    }
                }
                other => out.push(other),
            }
        }
        Ok(out)
    }

    fn number(&mut self) -> Result<Json, String> {
        let start = self.pos;
        if self.peek() == Some('-') {
            self.pos += 1;
        }
        let mut is_float = false;
        while let Some(c) = self.peek() {
            match c {
                '0'..='9' => self.pos += 1,
                '.' | 'e' | 'E' | '+' | '-' => {
                    is_float = true;
                    self.pos += 1;
                }
                _ => break,
            }
        }
        let text: String = self.chars[start..self.pos].iter().collect();
        if text.is_empty() {
            // 裸的 `NaN` / `Infinity` **不是合法 JSON**(ADR-0041)⇒ 说清楚是哪一种。
            let rest: String = self.chars[self.pos..].iter().take(8).collect();
            for token in ["NaN", "Infinity"] {
                if rest.starts_with(token) {
                    return Err(format!("JSON 数字{}: {}", ERR_NON_FINITE, token));
                }
            }
            return Err("JSON 里没有数字".to_string());
        }
        if !is_float {
            if let Ok(v) = text.parse::<i64>() {
                return Ok(Json::Int(v));
            }
        }
        text.parse::<f64>()
            .map_err(|_| format!("JSON 数字不合法: {:?}", text))
            .and_then(|number| {
                // **数值域**(ADR-0041):`1e400` 这类写法会解析成 Inf ⇒ 不许进内核
                // (非有限值会让整份信封变成非法 JSON)。
                if number.is_finite() {
                    Ok(Json::Num(number))
                } else {
                    Err(format!("JSON 数字不是有限数: {:?}", text))
                }
            })
    }
}

// ---- 序列化 -----------------------------------------------------------------

/// 解析错误文案里的**非有限值**标记 —— 裸的 `NaN` / `Infinity` 不是合法 JSON(ADR-0041)。
pub const ERR_NON_FINITE: &str = "不是有限数";

pub fn to_string(value: &Json) -> String {
    let mut out = String::new();
    write_value(value, &mut out, None, 0);
    out
}

/// 写一个浮点数(热路径:分片记录的**值**;与 `to_string` 逐字一致)。
pub fn write_number(value: f64, out: &mut String) {
    write_number_inner(value, out)
}
pub fn to_string_pretty(value: &Json) -> String {
    let mut out = String::new();
    write_value(value, &mut out, Some(2), 0);
    out
}

/// **键按码点升序**的漂亮打印(快照层用 —— 同一份内容永远写出同一个文件)。
pub fn to_string_pretty_sorted(value: &Json) -> String {
    let mut out = String::new();
    write_value_sorted(value, &mut out, Some(2), 0);
    out
}

fn write_value_sorted(value: &Json, out: &mut String, indent: Option<usize>, depth: usize) {
    match value {
        Json::Obj(items) => {
            if items.is_empty() {
                out.push_str("{}");
                return;
            }
            let mut sorted: Vec<&(String, Json)> = items.iter().collect();
            sorted.sort_by(|a, b| a.0.cmp(&b.0));
            out.push('{');
            for (index, (key, item)) in sorted.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_newline_indent(out, indent, depth + 1);
                write_string(key, out);
                out.push(':');
                if indent.is_some() {
                    out.push(' ');
                }
                write_value_sorted(item, out, indent, depth + 1);
            }
            write_newline_indent(out, indent, depth);
            out.push('}');
        }
        other => write_value(other, out, indent, depth),
    }
}

/// 规范化:把**预渲染**的 `Raw` 片段换成真正的树。
///
/// 快照层要用:内核信封里有 `Json::Raw`(分片记录的热路径),而快照文件是**解析后**
/// 的普通树 ⇒ 两边必须先归一到同一种形态才能逐字段比。
pub fn normalize(value: &Json) -> Json {
    match value {
        Json::Raw(text) => match parse(text) {
            Ok(parsed) => normalize(&parsed),
            Err(_) => value.clone(),
        },
        Json::Arr(items) => Json::Arr(items.iter().map(normalize).collect()),
        Json::Obj(items) => Json::Obj(
            items
                .iter()
                .map(|(key, item)| (key.clone(), normalize(item)))
                .collect(),
        ),
        other => other.clone(),
    }
}

fn write_value(value: &Json, out: &mut String, indent: Option<usize>, depth: usize) {
    match value {
        Json::Null => out.push_str("null"),
        Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::Int(i) => {
            let _ = write!(out, "{}", i);
        }
        Json::Num(n) => write_number(*n, out),
        Json::Str(s) => write_string(s, out),
        Json::Arr(items) => {
            if items.is_empty() {
                out.push_str("[]");
                return;
            }
            out.push('[');
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_newline_indent(out, indent, depth + 1);
                write_value(item, out, indent, depth + 1);
            }
            write_newline_indent(out, indent, depth);
            out.push(']');
        }
        Json::Raw(text) => out.push_str(text),
        Json::Obj(items) => {
            if items.is_empty() {
                out.push_str("{}");
                return;
            }
            out.push('{');
            for (index, (key, item)) in items.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_newline_indent(out, indent, depth + 1);
                write_string(key, out);
                out.push(':');
                if indent.is_some() {
                    out.push(' ');
                }
                write_value(item, out, indent, depth + 1);
            }
            write_newline_indent(out, indent, depth);
            out.push('}');
        }
    }
}

fn write_newline_indent(out: &mut String, indent: Option<usize>, depth: usize) {
    if let Some(width) = indent {
        out.push('\n');
        for _ in 0..(width * depth) {
            out.push(' ');
        }
    }
}

/// 浮点文本:**最短往返**表示(Rust 的 `{}` 就是)。
/// 与 Python 的 `repr` 略有差别(指数写法),但差分对拍比的是**解析后的数值**,不是文本。
fn write_number_inner(value: f64, out: &mut String) {
    if value.is_nan() {
        out.push_str("NaN");
        return;
    }
    if value.is_infinite() {
        out.push_str(if value > 0.0 { "Infinity" } else { "-Infinity" });
        return;
    }
    if value == value.trunc() && value.abs() < 1e16 {
        let _ = write!(out, "{:.1}", value);
    } else {
        let _ = write!(out, "{}", value);
    }
}

/// 写一个 JSON 字符串(带引号)—— 公开给热路径的预渲染用。
pub fn write_json_string(text: &str, out: &mut String) {
    write_string(text, out)
}

fn write_string(text: &str, out: &mut String) {
    out.push('"');
    // 快路径:**没有要转义的字符** ⇒ 直接拷(热路径:分片记录里全是这种)
    if text
        .bytes()
        .all(|b| b >= 0x20 && b != b'"' && b != b'\\')
    {
        out.push_str(text);
        out.push('"');
        return;
    }
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => {
                let _ = write!(out, "\\u{:04x}", c as u32);
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

/// 排序后的键视图(规范化 JSON 用)
pub fn sorted_items(items: &[(String, Json)]) -> BTreeMap<&str, &Json> {
    let mut map = BTreeMap::new();
    for (key, value) in items {
        map.insert(key.as_str(), value);
    }
    map
}

// ---- 单元测试(纯函数的边界用例) ----------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_and_keeps_key_order() {
        let value = parse(r#"{"b":1,"a":2}"#).expect("合法 JSON");
        let items = value.as_obj().expect("是对象");
        assert_eq!(items[0].0, "b");
        assert_eq!(items[1].0, "a");
    }

    #[test]
    fn rejects_trailing_content() {
        assert!(parse("{} {}").is_err());
        assert!(parse("{\"a\":}").is_err());
        assert!(parse("[1,]").is_err());
    }

    #[test]
    fn integers_and_floats_are_distinct_but_comparable() {
        let value = parse("{\"i\":1,\"f\":1.0}").expect("合法 JSON");
        assert_eq!(value.get("i"), Some(&Json::Int(1)));
        assert_eq!(value.get("f"), Some(&Json::Num(1.0)));
        assert_eq!(value.get("i").unwrap().as_f64(), Some(1.0));
    }

    #[test]
    fn escapes_round_trip() {
        let value = parse(r#"{"s":"行\n\"制\"😀"}"#).expect("合法 JSON");
        let text = value.get("s").and_then(|v| v.as_str()).expect("是字符串");
        assert_eq!(text, "行\n\"制\"😀");
        let rendered = to_string(&value);
        assert_eq!(parse(&rendered).expect("再解析"), value);
    }

    #[test]
    fn pretty_sorted_is_stable_whatever_the_key_order() {
        let left = parse(r#"{"b":1,"a":{"d":2,"c":3}}"#).expect("合法 JSON");
        let right = parse(r#"{"a":{"c":3,"d":2},"b":1}"#).expect("合法 JSON");
        assert_eq!(
            to_string_pretty_sorted(&left),
            to_string_pretty_sorted(&right)
        );
    }

    #[test]
    fn rejects_non_finite_numbers() {
        // 数值域(ADR-0041):`1e400` 会被 f64 解析成 Inf ⇒ 必须拒收。
        assert!(parse("1e400").is_err());
        assert!(parse("-1e400").is_err());
        assert!(parse("{\"x\":1e400}").is_err());
        // 有限的大数照常收。
        assert!(parse("1e300").is_ok());
    }

    #[test]
    fn normalize_expands_pre_rendered_fragments() {
        let value = Json::Arr(vec![Json::raw("{\"x\":1}".to_string())]);
        let normalized = normalize(&value);
        let items = normalized.as_arr().expect("是数组");
        assert_eq!(items[0].get("x"), Some(&Json::Int(1)));
    }
}
