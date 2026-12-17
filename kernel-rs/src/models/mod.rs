//! **物理模型库**(`models`)—— 组合件与原语的 Rust 实现层。
//!
//! 每个组合件 = 库里若干原语挂到一个成员对/成员上,构成可跑、可对拍的场景模型;
//! 规格与对拍见 [`../../docs/design/model-library/`](../../docs/design/model-library/)。
//!
//! ⚠ 本模块**不改框架**:实现与 `le_v1` 同一套外部程序 ABI,注册项由
//! `fixtures.rs::make_registry()`(接线时)追加。

pub mod gear_mesh;

pub mod contact_stiffness;

/// **权威对拍基准**(`authority_refs`)—— 三条"补权威"条目的逐字出处常量 +
/// 独立转录(不进 C ABI、不进注册表、不进 catalog;只作权威侧与第二实现)。
pub mod authority_refs;

/// **T3 挂载点**(`t3_mounts`)—— "框架算不了"的一等状态(ADR-0058):
/// 四条物理(EHL 油膜 / 冲击 / 模态 / FEM)在库里的**位置** + 输入输出契约;
/// **不实现任何求解器**,不进 C ABI、不进注册表。
pub mod t3_mounts;

pub mod declared_law;

pub mod heat_from_power;

pub mod gas_lumped;

/// **材料去除 + 转移 + 碎屑**(`mat.removal@1.0`)—— ADR-0064 八案例反推出的
/// 「A 材料去除+转移」族(8 现象 · 5 个案例)· Archard 磨损律(T2 逐帧积分)。
pub mod mat_removal;

/// **塑性本构**(`mat.constitutive@1.0`)—— ADR-0064 八案例反推出的
/// 「B 塑性/黏弹本构」族(3 现象 · 3 个案例)· 1D 刚塑性 + 线性各向同性硬化(T2 逐帧积分)。
pub mod mat_constitutive;
