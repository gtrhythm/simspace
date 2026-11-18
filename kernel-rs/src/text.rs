//! 文本值:可廉价克隆 + **稳定的** NUL 结尾指针(给 C ABI 用)。
//!
//! 状态里的文本用 `Arc<CStr>` 存 ⇒
//! * 克隆只是**引用计数**(`Arc`),不分配;
//! * 指针在值的生命期内**稳定** ⇒ 封送到 C ABI 时**不用再分配 C 字符串**。
//!
//! 这是 M1-R 性能差距的第二个主因(文本量处理):原先是
//! `String → CString → String → CString` 四次分配,现在**零分配**。

use std::ffi::{c_char, CStr, CString};
use std::sync::{Arc, OnceLock};

/// 文本值(可廉价克隆;指针稳定)。
pub type TextValue = Arc<CStr>;

/// 造一个文本值。
pub fn text_value(text: &str) -> TextValue {
    Arc::from(CString::new(text).unwrap_or_default().into_boxed_c_str())
}

/// **缺席位**的占位文本(空串)—— **全局共享** ⇒ 零分配。
///
/// 用途:文本槽的"两片布局"**保持位置**(ADR-0044 §子类 B)——
/// 某个成员**没有**这个文本属性时,该位置填这个占位(而不是被**压缩掉**),
/// 否则后面的成员会整体前移 ⇒ 扩展读到了**别人的值**。
///
/// ⇒ 这个占位**只用来占位置**;对外一律通过 `ptr = NULL` 表达"没有值"。
pub fn empty_text() -> TextValue {
    static EMPTY: OnceLock<TextValue> = OnceLock::new();
    EMPTY.get_or_init(|| text_value("")).clone()
}

/// 文本值的 C 字符串指针(NUL 结尾;生命周期跟着值走)。
pub fn text_ptr(text: &TextValue) -> *const c_char {
    let cstr: &CStr = &**text;
    cstr.as_ptr()
}

/// C 字符串指针与 Rust 字符串是否相等(**不分配**)。
pub fn c_ptr_eq(ptr: *const c_char, text: &str) -> bool {
    if ptr.is_null() {
        return false;
    }
    unsafe { CStr::from_ptr(ptr) }.to_bytes() == text.as_bytes()
}
