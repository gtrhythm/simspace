//! SimSpace 内核(Rust)—— 库目标。
//!
//! 依据:ADR-0040(内核 = Rust;扩展边界 = 稳定 C ABI)·
//! [`../../conformance/envelope.md`](../../conformance/envelope.md)(信封契约)。
//!
//! **内核零第三方依赖**(ADR-0040)⇒ JSON 读写用本 crate 自己的 [`json`]。
//!
//! 二进制目标:
//! * `simspace-kernel`(`src/main.rs`)—— 内核 CLI(薄壳:只做参数解析 + 调 [`envelope::run_request`]);
//! * `conformance`(`src/bin/conformance.rs`)—— 验收套件的**跑测器**;
//! * `gen_cases`(`src/bin/gen_cases.rs`)—— 验收用例的**生成器**。

pub mod canonical;
pub mod contact;
pub mod criteria;
pub mod cs_v1;
pub mod definitions;
pub mod envelope;
pub mod errors;
pub mod ext;
pub mod fixtures;
pub mod formula;
pub mod graph;
pub mod hertz;
pub mod profiling;
pub mod models;
pub mod interfaces;
pub mod json;
pub mod laser;
pub mod le_v1;
pub mod loader;
pub mod machine_layout;
pub mod predicates;
pub mod records;
pub mod registry;
pub mod runtime;
pub mod scenario;
pub mod sha256;
pub mod state;
pub mod text;
pub mod units;
