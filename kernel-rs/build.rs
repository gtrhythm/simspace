//! 构建脚本 —— 让内核 CLI **导出动态符号**。
//!
//! 背景:外部扩展(`.so`)由 `dlopen` 装入(ADR-0043)⇒ 它要能**回调**内核的
//! 能力通道(`simspace_ctx_read_value` / `simspace_ctx_params` / ...)。
//! 这些函数在内核里是 `#[no_mangle]`(外部可见),但链接进二进制后
//! **默认不进动态符号表** ⇒ dlopen 的扩展解析不到 ⇒
//! "undefined symbol: simspace_ctx_params"。
//!
//! ⇒ 加 `-Wl,--export-dynamic`(把全局符号放进 .dynsym)。
//! ★ 这**只影响内核这几个二进制的链接方式**,**不改动任何 ABI 符号的语义**
//!   (公开头文件 `simspace_ext.h` 一个字节没动)。
//!
//! (同样的做法在 `projects/laptop-cooler/fea/ext/host/build.rs` 里已经有了 ——
//!  那次是因为"扩展的装载归调用方";现在装载面收进内核 ⇒ 内核 CLI 自己也要能当宿主。)

fn main() {
    println!("cargo:rustc-link-arg-bins=-Wl,--export-dynamic");
    println!("cargo:rerun-if-changed=build.rs");
}
