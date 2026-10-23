//! 规范化 JSON(跨语言可比的口径)—— 出处哈希的输入。
//!
//! 规格:[`../../conformance/envelope.md`](../../conformance/envelope.md) §5.2。
//! Python 侧有**逐字对应**的实现([`../../kernel/canonical.py`](../../kernel/canonical.py))。
//!
//! 规则:键按码点升序 · 分隔符不带空格 · 字符串转义同 Python `json.dumps(ensure_ascii=False)`
//! · 整数十进制 · **浮点 → 字符串**(定点 17 位小数)· null/true/false 同 JSON。

use crate::json::Json;
use crate::sha256::sha256_hex;

pub fn canonical_json(value: &Json) -> String {
    let mut out = String::new();
    write_value(value, &mut out);
    out
}

pub fn canonical_hash(value: &Json) -> String {
    sha256_hex(canonical_json(value).as_bytes())
}

fn write_value(value: &Json, out: &mut String) {
    match value {
        Json::Null => out.push_str("null"),
        Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::Int(i) => out.push_str(&i.to_string()),
        Json::Num(n) => {
            let text = format!("{:.17}", n);
            write_string(&text, out);
        }
        Json::Str(s) => write_string(s, out),
        Json::Raw(text) => out.push_str(text),
        Json::Arr(items) => {
            out.push('[');
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_value(item, out);
            }
            out.push(']');
        }
        Json::Obj(items) => {
            let mut sorted: Vec<&(String, Json)> = items.iter().collect();
            sorted.sort_by(|a, b| a.0.cmp(&b.0));
            out.push('{');
            for (index, (key, item)) in sorted.iter().enumerate() {
                if index > 0 {
                    out.push(',');
                }
                write_string(key, out);
                out.push(':');
                write_value(item, out);
            }
            out.push('}');
        }
    }
}

fn write_string(text: &str, out: &mut String) {
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                out.push_str(&format!("\\u{:04x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out.push('"');
}
