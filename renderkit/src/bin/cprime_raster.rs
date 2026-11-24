//! `cprime_raster` —— **证据轨渲染后端**的**薄壳**。
//!
//! ★ 实现住在**库**里([`renderkit::obs`])⇒ 本文件只做一件事:把 `main` 转交给库。
//!   ⇒ 别的宿主程序(引擎、流水线、测试)可以**直接调库**,不必起子进程。
//!
//! 用法:见 `renderkit::obs::run_cli` 的说明(与历史版本一致)。

use std::process::ExitCode;

fn main() -> ExitCode {
    renderkit::obs::run_cli()
}
