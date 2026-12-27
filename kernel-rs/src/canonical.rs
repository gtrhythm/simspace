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

/// 与 [`canonical_hash`] 同口径,但渲染时**跳过顶层指定键**
/// (信封签发:先去 `kernel_issued` 再哈希 ⇒ 不需要为此深克隆整信封)。
pub fn canonical_hash_skipping_top(value: &Json, skip_key: &str) -> String {
    sha256_hex(canonical_json_skipping_top(value, skip_key).as_bytes())
}

fn canonical_json_skipping_top(value: &Json, skip_key: &str) -> String {
    let mut out = String::new();
    match value {
        Json::Obj(items) => {
            let mut sorted: Vec<&(String, Json)> = items.iter().collect();
            sorted.sort_by(|a, b| a.0.cmp(&b.0));
            out.push('{');
            let mut emitted = 0usize; // ★ 按实际写出数计逗号(跳过首个键不能留前导逗号)
            for (key, item) in sorted {
                if key == skip_key {
                    continue;
                }
                if emitted > 0 {
                    out.push(',');
                }
                emitted += 1;
                write_string(key, &mut out);
                out.push(':');
                write_value(item, &mut out);
            }
            out.push('}');
        }
        _ => write_value(value, &mut out),
    }
    out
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
        Json::Raw(text) => {
            // ★ P5(工单):预渲染块**就地**解析并按规范形写出 —— 与
            //   `json::normalize(&value)` 之后再 canonical **逐字节等价**
            //   (normalize 的定义就是"Raw ⇒ parse ⇒ 递归处理";解析失败同样保留原文)。
            //   ⇒ `canonical_hash(&body)` 不再需要先 `normalize` ⇒ 免掉整信封深克隆
            //   与中间树(kernel_issue 的热路径;工单 §3 P5)。
            match crate::json::parse(text) {
                Ok(parsed) => write_value(&parsed, out),
                Err(_) => out.push_str(text),
            }
        }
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

// ---- 单元测试(纯函数的边界用例) ----------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keys_are_sorted_by_code_point() {
        let value = crate::jobj! {
            "b" => Json::from_i64(1),
            "a" => Json::from_i64(2),
        };
        assert_eq!(canonical_json(&value), "{\"a\":2,\"b\":1}");
    }

    #[test]
    fn floats_are_written_as_fixed_point_strings() {
        let value = Json::Num(0.5);
        assert_eq!(canonical_json(&value), "\"0.50000000000000000\"");
    }

    #[test]
    fn hash_is_stable_and_key_order_independent() {
        let left = crate::jobj! {
            "a" => Json::from_i64(1),
            "b" => Json::from_i64(2),
        };
        let right = crate::jobj! {
            "b" => Json::from_i64(2),
            "a" => Json::from_i64(1),
        };
        assert_eq!(canonical_hash(&left), canonical_hash(&right));
        assert_eq!(canonical_hash(&left).len(), 64);
    }

    #[test]
    fn different_content_gives_different_hash() {
        let left = crate::jobj! { "a" => Json::from_i64(1) };
        let right = crate::jobj! { "a" => Json::from_i64(2) };
        assert_ne!(canonical_hash(&left), canonical_hash(&right));
    }
}
