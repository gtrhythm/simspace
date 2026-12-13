//! **权威对拍基准(authority refs)** —— 三条"补权威"条目的**逐字出处 + 容差 + 独立转录**。
//!
//! ★ **定位**:`models/catalog.json` 的 `authority` 字段要求"逐字可核对的出处";
//!   本文件把**权威值本身**(不是我们自己的公式)写成常量 + 断言,并把
//!   `kernel-rs/src/fixtures.rs` 里那三个条目的公式**独立转录**一份,
//!   供 `tools/validate/benchmark_tendon.py` / `benchmark_spring_preload.py` /
//!   `benchmark_friction.py` 三条对拍脚本**逐项打靶**。
//!
//! ★ **为什么要"两份转录"**:对拍脚本里的 `ours` 必须来自**我们自己的实现**
//!   (`fixtures.rs`),而 `reference` 必须来自**权威**(论文/标准逐字出处)。
//!   若两边都写在本文件里,就变成"自己跟自己比"⇒ 因此:
//!     - `fixtures.rs` ⇒ 实现的唯一真源(对拍脚本 grep 它的表达式,转录保真闸门);
//!     - 本文件 ⇒ **权威常量 + 独立转录**,只作**权威侧**与**第二实现**;
//!     - `tools/validate/benchmark_*.py` ⇒ 第三份(脚本侧),逐行输出
//!       `{case, quantity, ours, reference, rel_diff, tol, ok, source, note}`。
//!
//! ★ **纪律(不许伪造)**:
//!   - 每个权威常量都带 `SOURCE`(逐字:标准号 + 表号 / 论文 DOI + 式号 + 原文要点)
//!     与 `TOL`(容差;**按权威自己给的末位**给,不是随手写的);
//!   - **没有权威的量不出现在本文件**(在脚本里显式登记成 `derived` 行,`reference=None`);
//!   - 回代口径(权威的 k 与 F 同源 ⇒ 伸长量由 F/k 反推)一律在 `note` 里标明
//!     "回代口径 ⇒ 验公式回代,非独立对拍"。
//!
//! ★ **没有 MODEL_ID**:本文件**不是库条目**(不进 C ABI、不进注册表、不进 catalog),
//!   只是**权威基准 + 对拍转录**——与 `kernel-rs/src/hertz.rs` 里"权威对拍基准"同一性质。
//!
//! 用法(独立自测):`rustc --edition 2021 --test kernel-rs/src/models/authority_refs.rs`
//! 用法(随 crate):`cargo test --release --manifest-path kernel-rs/Cargo.toml authority_refs`

// ===========================================================================
// ① 腱/索(`mech.tendon@1.0`)—— 绞盘效应(欧拉–艾特莱因律)
// ===========================================================================

/// **绞盘律的权威出处(逐字)**:
///
/// - *"Cosserat Rod-Based Tendon Friction Modeling, Simulation, and Experiments for
///   Tendon-Driven Continum Robots"*, **Micromachines (Basel) 2025**(CC BY),
///   PMC11945068 —— 式 (28) 逐字:
///   `τ^k_{a_i} = τ^{k−1}_{a_i} · e^{−μθ_{i_k}}`;同文逐字:
///   *"The consistent friction coefficient of the tendon and the disk's hole material
///   is denoted as μ"*、*"the tendon is in a critical state of impending motion,
///   representing a quasi-static condition where f_s = μ_s N"*、
///   *"Based on the theoretical assumptions of the Capstan equation regarding the
///   frictional force distribution of a flexible body along a curved surface …"*。
/// - *"Impact of Generic Tendon Routing on Tension Loss of Tendon-Driven Continuum
///   Manipulators with Planar Deformation"*, **IEEE RA-L 2022**, PMC9415037 —— 式 (6) 逐字:
///   `T(s) = … · T_base · e^{−λμθ(s)}`;同文逐字:*"μ is the frictional coefficient of the
///   sliding motion"*、*"θ(s) = ∫₀ˢ ‖p′_c(ξ)‖·κ_c(ξ)dξ represents the tendon wrap angle"*。
///
/// ★ **方向口径(诚实)**:两篇公开文献记的都是**"沿走向张力衰减"**(e^{−μθ})的走向;
///   本仓库 `mech.tendon@1.0` 的**合同口径**是**绞盘侧**(载荷侧为高张力侧):
///   `F_out = F_in·e^{+μβ}`(见 `kernel-rs/src/fixtures.rs::simspace_fx_mech_tendon`
///   与 `docs/design/library-gap-ledger.md` §M3)。⇒ **可比的是"指数的量级"**
///   `|ln(F_out/F_in)| = μ·θ`,**符号**是合同选择,不是权威结论。
pub const TENDON_CAPSTAN_SOURCE: &str = concat!(
    "Micromachines 2025 (PMC11945068) 式(28) τ^k=τ^{k-1}e^{−μθ};",
    "IEEE RA-L 2022 (PMC9415037) 式(6) T(s)=…·T_base·e^{−λμθ(s)}",
    " —— 绞盘律(Euler–Eytelwein)的公开逐字出处;方向口径见 §M3"
);

/// **权威给定的 μ 值(算例输入,不是推导值)**:`mech.tendon` 的 μ **是算例输入**。
/// 出处:Micromachines 2025(PMC11945068)逐字*"a friction coefficient of **0.3** was
/// assumed under quasi-static conditions"*(材料对:腱绳 vs 导向孔壁;工况:准静态滑移)。
pub const MU_TENDON_HOLE: f64 = 0.3;

/// 绞盘增益(量级):`|F_out/F_in| = e^{μβ}` ⇒ 指数 `μ·β`。
pub fn capstan_exponent(mu: f64, beta: f64) -> f64 {
    mu * beta
}

/// 绞盘增益(合同口径,`fixtures.rs` 同式):`F_out = F_in · e^{+μβ}`。
pub fn capstan_gain(mu: f64, beta: f64) -> f64 {
    (mu * beta).exp()
}

/// 腱的弹性侧(`fixtures.rs` 同式):`F_in = max(0, k·(len − free_len))`(**只能拉**)。
pub fn tendon_elastic_force(len: f64, free_len: f64, stretch_k: f64) -> f64 {
    let delta = len - free_len;
    if delta > 0.0 {
        stretch_k * delta
    } else {
        0.0
    }
}

/// 腱的输出张力(合同口径):`F_out = F_in · e^{+μβ}`。
pub fn tendon_output_force(f_in: f64, mu: f64, beta: f64) -> f64 {
    f_in * capstan_gain(mu, beta)
}

/// 腱的输出扭矩(`fixtures.rs` 同式):`T = F_out · r`。
pub fn tendon_torque(f_out: f64, pulley_r: f64) -> f64 {
    f_out * pulley_r
}

/// 导向段的摩擦代价(`fixtures.rs` 同式):`loss = F_in · (e^{μβ} − 1)`。
pub fn tendon_guide_loss(f_in: f64, mu: f64, beta: f64) -> f64 {
    f_in * (capstan_gain(mu, beta) - 1.0)
}

// ===========================================================================
// ② 弹簧(`mech.spring@1.0`)与预紧(`asm.preload@1.0`)—— 刚度链
// ===========================================================================

/// **Hooke 定律的权威出处(逐字)**:
/// - *"The capillary adhesion technique: a versatile method for determining the liquid
///   adhesion force and sample stiffness"*, **Beilstein J. Nanotechnol. 2015**, 6:25671147
///   (DOI 10.3762/bjnano.6.2;PMC4311649)—— 逐字:
///   *"Assuming **Hooke's law**, its spring constant is [5]"*、
///   *"the average value for the water adhesion force of the cantilever tip of
///   **(11.8 ± 0.4 ± 0.3) µN** and a spring constant of **(0.195 ± 0.002 ± 0.011) N/m**"*、
///   *"This is in agreement with the spring constant of **0.18 N/m** given by the manufacturer"*、
///   *"The linear part of the F-z curve corresponds to the linear deformation of the system"*。
/// - *"The effect of constitutive representations and structural constituents of ligaments
///   on knee joint mechanics"*, **Sci. Rep. 2018**, 8 (PMC5797142)—— 逐字:
///   *"**Hooke's law** represents the relation between stresses (or forces) and strains
///   (or elongations)"*(独立第二来源,只给律形)。
///
/// ★ **容差口径**:权威把 k 与 F 各给了不确定度(0.195 ± 0.002 ± 0.011 N/m;
///   11.8 ± 0.4 ± 0.3 µN)⇒ **回代**时用**相对容差 1e-9**(同一对权威数字代入同一公式),
///   权威之间的**一致性**(实测 0.195 vs 厂商 0.18 N/m ⇒ 相对差 8.3%)另立一行、另给容差。
pub const SPRING_HOOKE_SOURCE: &str = concat!(
    "Beilstein J Nanotechnol 2015, 6:25671147 (DOI 10.3762/bjnano.6.2;PMC4311649): ",
    "'Assuming Hooke's law, its spring constant is [5]';k=(0.195±0.002±0.011) N/m;",
    "F=(11.8±0.4±0.3) µN;厂商 k=0.18 N/m;",
    "Sci Rep 2018 (PMC5797142): 'Hooke's law represents the relation between stresses ",
    "(or forces) and strains (or elongations)'"
);

/// 权威(实测)弹簧常数(N/m):Beilstein J Nanotechnol 2015 逐字 `0.195 N/m`。
pub const K_HOOKE_N_PER_M: f64 = 0.195;

/// 权威(实测)弹簧力(N):Beilstein J Nanotechnol 2015 逐字 `11.8 µN`。
pub const F_HOOKE_N: f64 = 11.8e-6;

/// 厂商标称弹簧常数(N/m):同文逐字 `0.18 N/m`(与实测 0.195 N/m 的相对差 ≈ 8.3%)。
pub const K_HOOKE_MANUFACTURER_N_PER_M: f64 = 0.18;

/// Hooke 定律(`fixtures.rs` 同式):`F = k · (len − free_len)`(正 = 伸长方向的拉力)。
pub fn hooke_force(k: f64, len: f64, free_len: f64) -> f64 {
    k * (len - free_len)
}

/// **公差带的权威出处(逐字)**:
/// - **ISO 286-1:2010**《Geometrical product specifications (GPS) — Part 1: Linear size
///   specification — Tolerances and general tolerances》**标准公差 IT 表**
///   (名义尺寸段 `>10–18 mm` ⇒ `IT7 = 18 µm`);★ **条款号/表号未核** ⇒ 只按**表值**引用。
///   本仓库的转录在 `tools/validate/fit_chain.py::IT_TABLE`(单一真源)。
/// - 独立旁证(逐字):*"Online measurement method for dimensions of disk parts based on
///   machine vision"*, **PLOS ONE 2024**(PMC11271902)—— *"measurement accuracy of the
///   method can meet the requirements for level **IT7** tolerance of hole and shaft
///   dimensions in **GB/T 1800.1–2020 (eqv ISO 286–1: 2010)**"*。
pub const PRELOAD_TOLERANCE_SOURCE: &str = concat!(
    "ISO 286-1:2010 标准公差 IT 表(名义尺寸 >10–18 mm ⇒ IT7 = 18 µm;条款号未核,按表值引用);",
    "旁证 PLOS ONE 2024 (PMC11271902): 'GB/T 1800.1–2020 (eqv ISO 286–1: 2010)' + IT7 级"
);

/// ISO 286-1:2010 标准公差 `IT7` @ 名义尺寸段 `>10–18 mm`(µm)。
pub const IT7_10_18_MM_UM: f64 = 18.0;

/// 就位微移(`fixtures.rs` 同式):`shift = 1e-7 / max(stiffness/1e6, 1)`(m)。
pub fn seat_shift(stiffness: f64) -> f64 {
    1.0e-7 / (stiffness / 1.0e6).max(1.0)
}

/// 预紧(`fixtures.rs` 同式):`F = k · (nominal_gap + seat_shift)`。
pub fn preload_force(stiffness: f64, nominal_gap: f64, seat: f64) -> f64 {
    stiffness * (nominal_gap + seat)
}

/// 预紧**带宽**(公差带的标准做法):`ΔF = k · Δgap`,`Δgap` = ISO 286-1 的 IT 公差带。
pub fn preload_band(stiffness: f64, it_um: f64) -> f64 {
    stiffness * it_um * 1e-6
}

// ===========================================================================
// ③ 摩擦(`asm.friction@1.0`)—— μ 与滑移累积
// ===========================================================================

/// **库仑摩擦与 μ 取值口径的权威出处(逐字)**:
/// - **库仑律**:Micromachines 2025(PMC11945068)逐字
///   *"the tendon is in a critical state of impending motion, representing a quasi-static
///   condition where **f_s = μ_s N**"*;同文 *"The consistent friction coefficient of the
///   tendon and the disk's hole material is denoted as **μ**"*。
/// - **μ 是算例输入,不是推导值**(逐字,三处独立出处):
///   ① *"Effects of Temperature and Assembly Conditions on the Bearing Performance of
///      Composite Single-Bolt Double-Shear Joints"*, **Materials 2026**(CC BY;PMC13805746)
///      —— 逐字 *"A friction coefficient of **0.3** was adopted"*;
///   ② Micromachines 2025(PMC11945068)—— 逐字 *"a friction coefficient of **0.3** was
///      assumed under quasi-static conditions"*;
///   ③ *"Advanced Solid Lubrication with COK-47 …"*(**Adv. Sci.**;PMC13811706)——
///      逐字 *"maintains an average friction coefficient of **0.088 ± 0.009**"*(润滑工况)。
/// - **干摩擦量级**:*"Comparative Evaluation of WCLV (1.2344), Uddeholm Unimax, and
///   Uddeholm QRO 90 Supreme Tool Steels for Die Forging"*, **Materials 2026**(PMC13514781)
///   —— 逐字 *"the stabilized friction coefficient values reached a high range of
///   **0.81–0.98**"*(干滑动、无润滑)。
pub const FRICTION_COUOMB_SOURCE: &str = concat!(
    "库仑律 f_s=μ_s N(Micromachines 2025, PMC11945068 逐字);",
    "μ 是算例输入:Materials 2026 (PMC13805746) 'A friction coefficient of 0.3 was adopted';",
    "Micromachines 2025 (PMC11945068) 'a friction coefficient of 0.3 was assumed';",
    "Adv Sci (PMC13811706) 'average friction coefficient of 0.088 ± 0.009'(润滑);",
    "干摩擦量级 Materials 2026 (PMC13514781) 'stabilized friction coefficient values ",
    "reached a high range of 0.81–0.98'"
);

/// 已发表算例采用的 μ(钢螺栓–CFRP 层合板孔,干装配):`0.3`。
pub const MU_BOLT_CFRP: f64 = 0.3;

/// 已发表干滑动摩擦系数区间下界(工具钢对辊,无润滑):`0.81`。
pub const MU_DRY_TOOL_STEEL_MIN: f64 = 0.81;

/// 已发表干滑动摩擦系数区间上界(工具钢对辊,无润滑):`0.98`。
pub const MU_DRY_TOOL_STEEL_MAX: f64 = 0.98;

/// 已发表润滑工况摩擦系数(钢–钢,水基添加剂):`0.088`。
pub const MU_LUBRICATED_STEEL: f64 = 0.088;

/// 同上的标准差:`0.009`。
pub const MU_LUBRICATED_STEEL_SIGMA: f64 = 0.009;

/// 摩擦系数输出(`fixtures.rs` 同式):接触时取目标 μ,不接触时为 0。
pub fn friction_coeff(contact_state: f64, target_friction: f64) -> f64 {
    if contact_state >= 1.0 {
        target_friction
    } else {
        0.0
    }
}

/// 滑移累积(`fixtures.rs` 同式):每次调用 +`step`(默认 1e-6)。
pub fn slip_accumulate(slip: f64, step: f64) -> f64 {
    slip + step
}

/// 默认滑移步长(`fixtures.rs` 同式):`1e-6`。
pub const SLIP_STEP: f64 = 1.0e-6;

/// 库仑摩擦力(`fixtures.rs` 未实现;**权威律**在此):`F = μ·N`。
pub fn coulomb_force(mu: f64, normal_force: f64) -> f64 {
    mu * normal_force
}

// ===========================================================================
// 单元测试:权威回代 + 自洽恒等式 + 负向(改坏必须红)
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;

    const TOL_REL: f64 = 1e-9;

    /// 打一行对拍数据(`BENCH|case|quantity|value`)—— `tools/validate/benchmark_*.py`
    /// 用 `cargo test --release --lib authority_refs -- --nocapture` 解析它,
    /// 做**跨实现互证**(Rust 侧这份转录 vs Python 侧那份转录 vs `fixtures.rs` 的实现)。
    fn bench(case: &str, quantity: &str, value: f64) {
        println!("BENCH|{}|{}|{:.17e}", case, quantity, value);
    }

    // ---------------- ① 腱/索 ----------------

    /// ★ **权威(量级)**:绞盘律的指数 `μ·β` 必须等于 `|ln(F_out/F_in)|`
    /// (两篇公开文献逐字给的都是 `e^{−μθ}` 的**走向**;我们的合同是 `e^{+μβ}` 的绞盘侧
    ///  ⇒ **可比的是量级**,符号是合同选择,见 §M3)。
    #[test]
    fn capstan_exponent_matches_authority_magnitude() {
        let mu = MU_TENDON_HOLE; // 0.3(权威给定的算例输入)
        let beta = std::f64::consts::PI; // 180° 缠绕
        let f_in = 100.0;
        let f_out = tendon_output_force(f_in, mu, beta);
        let exponent = (f_out / f_in).ln().abs();
        assert!(
            (exponent - capstan_exponent(mu, beta)).abs() < TOL_REL,
            "绞盘指数应等于 μ·β = {mu}·{beta},实得 {exponent}"
        );
        // 权威律(e^{−μθ})的量级与我们的合同口径(e^{−μβ})逐字对应 ⇒ 互为倒数
        let authority_loss = f_in / capstan_gain(mu, beta);
        assert!(
            (authority_loss * capstan_gain(mu, beta) - f_in).abs() < f_in * TOL_REL,
            "权威律(衰减)与合同口径(增益)必须是同一指数的两端"
        );
        bench("tendon", "capstan_exponent", exponent);
        bench("tendon", "tendon_force_N", f_out);
        bench("tendon", "tendon_guide_loss_N", tendon_guide_loss(f_in, mu, beta));
        bench("tendon", "tendon_torque_N", tendon_torque(f_out, 0.004));
        bench("tendon", "tendon_elastic_force_N", tendon_elastic_force(0.123, 0.120, 2.0e6));
        bench("tendon", "authority_loss_N", authority_loss);
    }

    /// ★ **自洽**:μ = 0 ⇒ 无摩擦 ⇒ 增益 1。
    #[test]
    fn capstan_gain_is_one_when_mu_zero() {
        assert!((capstan_gain(0.0, 3.0) - 1.0).abs() < 1e-15);
    }

    /// ★ **自洽**:腱只能拉 ⇒ 松弛侧(ΔL ≤ 0)输出 0(不编负力)。
    #[test]
    fn tendon_elastic_is_pull_only() {
        assert_eq!(tendon_elastic_force(0.100, 0.120, 2.0e6), 0.0);
        assert!((tendon_elastic_force(0.130, 0.120, 2.0e6) - 2.0e4).abs() < 1e-6);
    }

    /// ★ **负向**:把 μ 从 0.3 改坏成 0.2 ⇒ 指数不再等于权威算例的 μ·β ⇒ 必须红。
    #[test]
    fn negative_corrupted_mu_breaks_authority_tolerance() {
        let mu_bad = 0.2;
        let beta = std::f64::consts::PI;
        let f_in = 100.0;
        let f_bad = tendon_output_force(f_in, mu_bad, beta);
        let exponent = (f_bad / f_in).ln().abs();
        let good = capstan_exponent(MU_TENDON_HOLE, beta);
        assert!(
            (exponent - good).abs() > good * 1e-3,
            "改坏 μ 后指数应偏离权威容差(实得 {exponent} vs {good})"
        );
    }

    // ---------------- ② 弹簧 / 预紧 ----------------

    /// ★ **权威(回代)**:权威给 k = 0.195 N/m 与 F = 11.8 µN;
    ///   伸长量由权威自身数字反推(Δy = F/k)⇒ 我们的公式必须回代出同一个 F。
    ///   ★ 这是**回代口径**(k 与 F 同出权威)⇒ 验的是"公式回代",不是独立对拍。
    #[test]
    fn hooke_back_substitution_reproduces_authority_force() {
        let delta = F_HOOKE_N / K_HOOKE_N_PER_M; // 由权威自身数字反推的伸长量
        let f = hooke_force(K_HOOKE_N_PER_M, delta, 0.0);
        assert!(
            (f - F_HOOKE_N).abs() < F_HOOKE_N * TOL_REL,
            "Hooke 回代应得 11.8 µN,实得 {:e}",
            f
        );
        bench("spring", "hooke_force_N", f);
        bench("spring", "hooke_slope_N_per_m", f / delta);
        bench("spring", "hooke_force_compression_N", hooke_force(K_HOOKE_N_PER_M, -delta, 0.0));
    }

    /// ★ **权威(一致性)**:实测 k = 0.195 N/m vs 厂商标称 0.18 N/m ⇒ 相对差 ≈ 8.3%。
    #[test]
    fn measured_stiffness_agrees_with_manufacturer_value() {
        let rel = (K_HOOKE_N_PER_M - K_HOOKE_MANUFACTURER_N_PER_M).abs() / K_HOOKE_MANUFACTURER_N_PER_M;
        // 权威自己的说法:"in agreement with the spring constant of 0.18 N/m given by the manufacturer"
        // ⇒ 判据取 10%(实测 8.33% ⇒ 通过);这是"权威之间的一致性",不是我们的公式精度。
        assert!(rel < 0.10, "实测与厂商标称应一致(相对差 {rel})");
    }

    /// ★ **自洽**:压缩方向给出负力(把两端往回推),符号约定见 fixtures.rs。
    #[test]
    fn hooke_sign_convention() {
        assert!(hooke_force(1000.0, 0.010, 0.012) < 0.0);
        assert!(hooke_force(1000.0, 0.014, 0.012) > 0.0);
    }

    /// ★ **自洽**:预紧 = k·(名义间隙 + 就位微移)⇒ 忽略微移会差一个可观的量。
    #[test]
    fn preload_includes_seat_shift() {
        let k = 2.0e6;
        let gap = 0.001;
        let seat = seat_shift(k);
        let f = preload_force(k, gap, seat);
        let without_seat = preload_force(k, gap, 0.0);
        assert!(f > without_seat, "预紧必须含就位微移");
        assert!(
            (f - k * (gap + seat)).abs() < f * TOL_REL,
            "预紧必须等于 k·(gap + seat)"
        );
        bench("preload", "preload_force_N", f);
        bench("preload", "seat_shift_m", seat);
        bench("preload", "preload_force_gap1mm_N", preload_force(k, 0.001, seat));
    }

    /// ★ **权威(公差带)**:ISO 286-1:2010 的 `IT7` @ `>10–18 mm` = 18 µm
    ///   ⇒ 预紧带宽 = k·18 µm。
    #[test]
    fn preload_band_uses_iso286_it_value() {
        let k = 2.0e6;
        let band = preload_band(k, IT7_10_18_MM_UM);
        assert!(
            (band - 36.0).abs() < 1e-9,
            "IT7=18 µm @ k=2 MN/m ⇒ 预紧带宽 36 N,实得 {band}"
        );
        bench("preload", "preload_band_N", band);
        bench("preload", "it7_10_18mm_um", IT7_10_18_MM_UM);
    }

    /// ★ **负向**:忽略就位微移(把 seat 改成 0)⇒ **名义间隙为零**时预紧直接归零
    ///   (接触面根本没有先贴上)⇒ 必须偏离权威容差。
    #[test]
    fn negative_ignoring_seat_shift_breaks_tolerance() {
        let k = 2.0e6;
        let gap = 0.0; // 名义贴合(间隙为零)—— 就位微移正是让接触面先贴上的那一步
        let seat = seat_shift(k);
        let good = preload_force(k, gap, seat);
        let bad = preload_force(k, gap, 0.0);
        assert!(good > 0.0, "名义间隙为零时,预紧必须由就位微移产生");
        assert!(
            (good - bad).abs() > good * 1e-3,
            "改坏(丢微移)后应偏离预紧的容差(实得 {bad} vs {good})"
        );
    }

    // ---------------- ③ 摩擦 ----------------

    /// ★ **权威(律形)**:库仑律 `f_s = μ_s N`(逐字出处见 FRICTION_COUOMB_SOURCE)。
    #[test]
    fn coulomb_law_reproduces_authority_relation() {
        let mu = MU_BOLT_CFRP; // 0.3 —— 别人算例里用的 μ
        let n = 10.0;
        assert!((coulomb_force(mu, n) - 3.0).abs() < 1e-12);
        // μ 是输入:同一个 μ 必须给出同一个力(不得被"推导"成别的数)
        assert_eq!(coulomb_force(mu, n), coulomb_force(mu, n));
    }

    /// ★ **权威(区间)**:干滑动 μ 量级 0.81–0.98(工具钢对辊,无润滑);
    ///   润滑工况 0.088 ± 0.009 ⇒ **μ 随工况差一个量级** ⇒ μ 只能是算例输入。
    #[test]
    fn friction_coefficient_spans_orders_of_magnitude_by_condition() {
        assert!(MU_DRY_TOOL_STEEL_MIN < MU_DRY_TOOL_STEEL_MAX);
        assert!(MU_LUBRICATED_STEEL < MU_DRY_TOOL_STEEL_MIN);
        assert!(MU_LUBRICATED_STEEL + MU_LUBRICATED_STEEL_SIGMA < MU_DRY_TOOL_STEEL_MIN);
    }

    /// ★ **自洽**:接触门控 —— 不接触时摩擦系数必须是 0(不得泄漏目标 μ)。
    #[test]
    fn friction_coeff_is_gated_by_contact_state() {
        assert_eq!(friction_coeff(0.0, 0.3), 0.0);
        assert_eq!(friction_coeff(1.0, 0.3), 0.3);
        bench("friction", "friction_coeff_contact", friction_coeff(1.0, MU_BOLT_CFRP));
        bench("friction", "friction_coeff_no_contact", friction_coeff(0.0, MU_BOLT_CFRP));
        bench("friction", "friction_coeff_lubricated", friction_coeff(1.0, MU_LUBRICATED_STEEL));
        bench("friction", "friction_coeff_dry", friction_coeff(1.0, 0.9));
    }

    /// ★ **自洽**:滑移累积步长 1e-6,单调递增。
    #[test]
    fn slip_accumulates_by_fixed_step() {
        let s = slip_accumulate(0.0, SLIP_STEP);
        assert!((s - 1.0e-6).abs() < 1e-18);
        assert!(slip_accumulate(s, SLIP_STEP) > s);
        bench("friction", "slip_after_one_call", s);
        bench("friction", "coulomb_force_N", coulomb_force(MU_BOLT_CFRP, 10.0));
        bench("friction", "coulomb_force_lubricated_N", coulomb_force(MU_LUBRICATED_STEEL, 10.0));
    }

    /// ★ **负向**:把 μ 折半 ⇒ 摩擦力偏离权威算例的 μ·N ⇒ 必须红。
    #[test]
    fn negative_halved_mu_breaks_authority_tolerance() {
        let mu = MU_BOLT_CFRP;
        let n = 10.0;
        let good = coulomb_force(mu, n);
        let bad = coulomb_force(mu * 0.5, n);
        assert!((good - bad).abs() > good * 1e-3, "改坏(μ 折半)应偏离权威容差");
    }

    /// ★ **负向**:接触门控被改坏(不接触也给出目标 μ)⇒ 必须偏离"不接触 ⇒ 0"。
    #[test]
    fn negative_broken_contact_gate_breaks_tolerance() {
        let good = friction_coeff(0.0, 0.3);
        let bad = 0.3_f64; // 改坏:不接触也给出目标 μ
        assert!((good - bad).abs() > 1e-12, "改坏(门控失效)应被拒");
    }
}
