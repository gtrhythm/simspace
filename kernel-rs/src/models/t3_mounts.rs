//! **T3 挂载点**(tier = T3)—— "框架算不了"的一等状态(ADR-0058)。
//!
//! ★ **定位**:本文件**不实现任何求解器**。它只声明**四条"框架算不了、但工程要算"的物理**
//!   在库里的**位置**:每个挂载点说清
//!     ① 这条属于哪个物理域、要交给**哪个外部求解器**;
//!     ② 框架**期望**外部求解器读什么、写什么(输入输出契约);
//!     ③ 框架**目前怎么拒绝它**(supported=false + 理由)—— 不许静默给 0。
//!
//! ★ **为什么不进 C ABI / 不进注册表**:T3 条目是**挂载点**,不是可调用条目
//!   ⇒ 它们**不注册**(`fixtures.rs::make_registry()` 里没有它们)⇒ 调用方拿不到
//!   "看起来能跑、其实判不了"的物理(ADR-0054 §3.4 的同一纪律)。
//!
//! ★ **机检**:catalog 侧(`tools/model_catalog.py --validate`)核对
//!   `tier=T3 ⇒ supported=false + supported_reason + authority`，
//!   并且 `kind=primitive` 的条目必须在 `kernel-rs/src/models/*.rs` 里找到 `MODEL_ID`
//!   (本文件提供)⇒ **空头支票无处可藏**。
//!
//! ★ **权威口径**(逐字出处见各条目的 `authority` 字段与
//!   `docs/design/model-library/t3-mounts.md`):
//!   - `lubrication.ehl_film`   —— EHL 油膜/最小油膜厚度(点接触)
//!   - `impact.impact_response` —— 冲击/互补接触响应(手册 §6 D-5 明确不支持的那一档)
//!   - `modal.free_vibration`   —— 模态/自由振动(固有频率与振型)
//!   - `fem.structural_elastic` —— 结构弹性/有限元(位移·应力·反力)
//!
//! 用法(独立自测):`rustc --edition 2021 --test kernel-rs/src/models/t3_mounts.rs`
//! 用法(随 crate):`cargo test --release --manifest-path kernel-rs/Cargo.toml t3_mounts`

/// 一条 **T3 挂载点**的契约(框架**期望**外部求解器做什么)。
///
/// ★ 这里**没有求解器**:`solve` 恒为 `None` —— 挂载点的语义就是
///   "框架算不了;要算请找外部求解器,并按 `reads`/`writes` 对接"。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct MountContract {
    /// 条目 id(与 `models/catalog.json` 一致)。
    pub id: &'static str,
    /// 所属物理域(catalog 的 `domain`)。
    pub domain: &'static str,
    /// 要交给的**外部求解器**(人可读的判据名)。
    pub external_solver: &'static str,
    /// 框架期望外部求解器**读**的量。
    pub reads: &'static [&'static str],
    /// 框架期望外部求解器**写**的量。
    pub writes: &'static [&'static str],
    /// 框架**目前怎么拒绝它**(catalog 的 `supported_reason` 同义)。
    pub refusal: &'static str,
}

impl MountContract {
    /// 挂载点**没有**框架内解 ⇒ 恒为 `None`(这是"框架算不了"的机器可读形态)。
    pub fn solve(&self) -> Option<&'static str> {
        None
    }
}

/// `lubrication.ehl_film@1.0` —— EHL 油膜/最小油膜厚度(点接触)。
///
/// ★ 外部求解器:**EHL 求解器**(点接触最小油膜厚度;权威口径见下)。
/// ★ 权威(逐字):J. Mech. Behav. Biomed. Mater. 2026(PMC13814368)式 (4) 逐字
///   `h = 4.177·U^0.6·η0·R'^(2/3)·E'^(-7/15)·W^(2/15)`(文中注明引 Liu et al. 2007 / Hooke 1977);
///   另:Lubricants 2019, 7(4):29(DOI 10.3390/lubricants7040029;Ciulli et al.)的油膜厚度数字图像实测。
/// ★ ★ **ISO 15242 / 15243 在线未核到全文** ⇒ 不作权威行(只登记为待核)。
pub const EHL_FILM: MountContract = MountContract {
    id: "lubrication.ehl_film",
    domain: "fluid",
    external_solver: "EHL 求解器(点接触最小油膜厚度;ISO 15242/15243 未核 ⇒ 以公开文献口径为准)",
    reads: &[
        "normal_force",
        "contact_geometry",
        "lubricant_viscosity",
        "entrainment_velocity",
        "reduced_modulus",
        "temperature",
    ],
    writes: &["film_thickness", "min_film_thickness", "lambda_ratio"],
    refusal: "框架没有 EHL 求解器(无油膜厚度模型、无 λ 比判据)⇒ 显式拒绝,不得静默给 0",
};

/// `impact.impact_response@1.0` —— 冲击/互补接触响应。
///
/// ★ 外部求解器:**冲击/互补接触求解器**(显式积分或实验对标)。
/// ★ 权威(逐字):NASA-STD-7002B w/CHANGE 1《PAYLOAD TEST REQUIREMENTS》§4.2.4 逐字
///   *"Shock testing is performed to verify that the hardware will function as intended after being
///   exposed to the shock environment."*、*"[PTR 14] … the qualification level shall be 1.4 times
///   the flight-limit level at the hardware interface, applied once in each of three axes."*
pub const IMPACT_RESPONSE: MountContract = MountContract {
    id: "impact.impact_response",
    domain: "contact",
    external_solver: "冲击/互补接触求解器(NASA-STD-7002B §4.2.4 的冲击环境口径)",
    reads: &[
        "impact_velocity",
        "contact_stiffness",
        "effective_mass",
        "damping_ratio",
        "shock_spectrum",
    ],
    writes: &[
        "peak_force",
        "contact_impulse",
        "contact_duration",
        "absorbed_energy",
    ],
    refusal: "手册 §6 D-5 明确不支持冲击;框架没有互补接触模型 ⇒ 显式拒绝,不得用静态刚度冒充",
};

/// `modal.free_vibration@1.0` —— 模态/自由振动。
///
/// ★ 外部求解器:**模态求解器**(特征方程 `det(K − ω²M) = 0`)。
/// ★ 权威(逐字):NASA-STD-7002B w/CHANGE 1 §4.2.5 逐字
///   *"[PTR 15] Modal survey testing shall be performed for all hardware that has significant modes
///   in the frequency range of the launch vehicle CLA"*、*"Modal survey testing is performed to
///   ensure that the mathematical model is sufficiently accurate for load and deflection predictions."*
pub const MODAL_FREE_VIBRATION: MountContract = MountContract {
    id: "modal.free_vibration",
    domain: "elastic",
    external_solver: "模态求解器(特征方程;结果须能对模态试验:NASA-STD-7002B §4.2.5)",
    reads: &[
        "mass_matrix",
        "stiffness_matrix",
        "damping_matrix",
        "boundary_conditions",
        "interface_stiffness",
    ],
    writes: &["natural_frequencies", "mode_shapes", "modal_effective_mass"],
    refusal: "框架没有质量/刚度矩阵装配器与特征值求解器 ⇒ 显式拒绝,不得用静力学刚度冒充固有频率",
};

/// `fem.structural_elastic@1.0` —— 结构弹性/有限元。
///
/// ★ 外部求解器:**FEM 求解器**(刚度矩阵 + 线性方程组;结果须可验证)。
/// ★ 权威(逐字):NASA-STD-7009B《STANDARD FOR MODELS AND SIMULATIONS》§4.2.3 逐字
///   *"[M&S 15] The M&S shall be verified."*、*"[M&S 16] A record of the domain of verification
///   of the verified M&S shall be maintained."*、定义逐字 *"Verification: The process of determining
///   the extent to which an M&S is compliant with its requirements and specifications as detailed in
///   its conceptual models, mathematical models, or other constructs."*
pub const FEM_STRUCTURAL_ELASTIC: MountContract = MountContract {
    id: "fem.structural_elastic",
    domain: "elastic",
    external_solver: "FEM 求解器(刚度矩阵/线性方程组;模型须经验证:NASA-STD-7009B §4.2.3)",
    reads: &[
        "mesh",
        "material_model",
        "boundary_conditions",
        "applied_loads",
        "contact_interface",
    ],
    writes: &["displacements", "stresses", "strains", "reaction_forces"],
    refusal: "框架没有网格/材料装配器与单元库 ⇒ 显式拒绝,不得用单点刚度冒充 FEM 结果",
};

/// 全部 T3 挂载点(catalog 的四条 `tier=T3` 条目一一对应)。
pub const ALL_MOUNTS: &[MountContract] = &[
    EHL_FILM,
    IMPACT_RESPONSE,
    MODAL_FREE_VIBRATION,
    FEM_STRUCTURAL_ELASTIC,
];

// ---------------------------------------------------------------------------
// 条目身份(catalog 的第二条腿)
// ---------------------------------------------------------------------------

/// ★ `MODEL_ID` 在这里的含义:**"这条挂载点有登记"**,**不是**"这条已实现"。
///   `tools/model_catalog.py` / `tools/validate/check_library_truth.py` 用它证明
///   "T3 条目不是空头支票"(条目在 `models/` 里真有一条登记),但它**没有**任何求解器。
pub const MODEL_ID_EHL_FILM: &str = "lubrication.ehl_film";
pub const MODEL_ID_IMPACT: &str = "impact.impact_response";
pub const MODEL_ID_MODAL: &str = "modal.free_vibration";
pub const MODEL_ID_FEM: &str = "fem.structural_elastic";

// ===========================================================================
// 单元测试:挂载点的契约必须自洽(不许出现"空头支票")
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_mount_declares_a_contract() {
        assert_eq!(ALL_MOUNTS.len(), 4);
        for m in ALL_MOUNTS {
            assert!(!m.id.is_empty(), "挂载点必须有 id");
            assert!(!m.domain.is_empty(), "挂载点必须有物理域");
            assert!(!m.external_solver.is_empty(), "挂载点必须说清交给哪个外部求解器");
            assert!(!m.reads.is_empty(), "挂载点必须说清期望外部求解器读什么");
            assert!(!m.writes.is_empty(), "挂载点必须说清期望外部求解器写什么");
            assert!(!m.refusal.is_empty(), "挂载点必须说清框架目前怎么拒绝它");
        }
    }

    #[test]
    fn mounts_have_no_framework_side_solution() {
        for m in ALL_MOUNTS {
            assert!(m.solve().is_none(), "T3 挂载点**没有**框架内解(T3 = 框架算不了)");
        }
    }

    #[test]
    fn model_ids_match_the_contracts() {
        assert_eq!(MODEL_ID_EHL_FILM, EHL_FILM.id);
        assert_eq!(MODEL_ID_IMPACT, IMPACT_RESPONSE.id);
        assert_eq!(MODEL_ID_MODAL, MODAL_FREE_VIBRATION.id);
        assert_eq!(MODEL_ID_FEM, FEM_STRUCTURAL_ELASTIC.id);
    }

    #[test]
    fn reads_and_writes_do_not_overlap() {
        for m in ALL_MOUNTS {
            for r in m.reads {
                assert!(
                    !m.writes.contains(r),
                    "{}(读量与写量重名 ⇒ 量名空间冲突): {r}",
                    m.id
                );
            }
        }
    }
}
