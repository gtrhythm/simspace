//! **接触刚度 k = F/δ**(T1 闭式)—— 物理模型库 · contact 域的缺口原语(task-45)。
//!
//! ★ **定位**:补上 [`docs/design/model-library.md`](/opt/simspace/docs/design/model-library.md)
//!   §3 contact 域缺口清单里的第一条"**接触刚度 k=F/δ**"⇒ 这是"齿轮载荷分配"链的第一环
//!   (先知道一个齿咬合多硬,才谈得上两个齿怎么分力)。
//!
//! ★ **口径(与 `kernel-rs/src/hertz.rs` 完全一致,逐函数复用,不另起炉灶)**:
//!   ① 外切相对曲率 `1/R' = 1/R₁ + 1/R₂`(`R₂ = ∞` ⇒ 平面);
//!   ② 约化模量 `1/E' = (1−ν₁²)/E₁ + (1−ν₂²)/E₂`;
//!   ③ 接触半宽 `b = √(4F R'/(π E' L))`;
//!   ④ 接触面积 `A = 2b·L`,`p_max = 2F/(π b L)`,`p_max/(F/A) = 4/π`。
//!
//! ★ **律(本模块新增的唯一内容,T1 闭式)**:
//!   ```text
//!   δ = b² / (2R') = 2F / (π E' L)        —— 法向接近量(局部压平口径,见下)
//!   k = F / δ      = π E' L / 2           —— 接触刚度(N/m)
//!   ```
//!   **推导**(不是抄结论;每步都只用到上面①–④):
//!   1. 两外切圆柱未变形时,偏移 `x` 处的间隙 `g(x) = x²·(1/R₁ + 1/R₂)/2 = x²/(2R')`
//!      (抛物线近似,精确到二阶 —— 这是 Hertz 理论自己的几何假设);
//!   2. 刚体贴近 `δ` 后,接触区定义为变形后间隙非负:`δ − g(x) ≥ 0`,`|x| ≤ b`;
//!   3. 接触边缘 `x = ±b` 是边界 ⇒ 变形后间隙恰为 0 ⇒ `δ = g(b) = b²/(2R')`;
//!   4. 代入 hertz.rs 的 `b² = 4F R'/(π E' L)` ⇒ `δ = 2F/(π E' L)`;
//!   5. ⇒ `k = F/δ = π E' L / 2`(闭式;且在此口径下**与 R'、F 无关** —— 见下"为什么")。
//!
//! ★ **出处(诚实)**:第 1–3 步是 Hertz 线接触几何的**直接推论**(本仓库 derived);
//!   Johnson《Contact Mechanics》§5.3 线接触一章讨论同一几何关系与法向接近量,
//!   但**所用版本/式号未核** ⇒ 全文标 **"derived · 出处待核"**,不编式号。
//!
//! ★ **为什么这个 k 与 R'、F 无关(物理含义,不是巧合)**:`b ∝ √(F R')` ⇒ 几何压平量
//!   `δ = b²/(2R') ∝ F` —— 载荷加倍,接触区加宽 √2,压平量恰好加倍 ⇒ 局部口径下接触是
//!   **线性弹簧**(k 只吃 `E'` 和 `L`)。**非线性藏在远场项里**:完整法向接近量(轴心到轴心)
//!   还包含一个**对数远场项**,它依赖位移参考架、本质发散(2D 弹性的著名性质),
//!   ⇒ **不在本条目内**(见落地稿"未建模"节);本条目给的是**无歧义、可对拍、T1 闭式**的局部刚度。
//!
//! ★ **接线状态(2026-12-12 · 已接线)**:本模块已在 crate 内
//!   (`kernel-rs/src/models/mod.rs` ⇒ `pub mod contact_stiffness;`),
//!   并且**有了 C-ABI 入口** `contact.stiffness@1.0`
//!   (`simspace_fx_contact_stiffness`)⇒ 它**能被挂接调用**
//!   (注册项在 `kernel-rs/src/fixtures.rs::make_registry()`)。
//!   ⇒ 自测:`cargo test --manifest-path kernel-rs/Cargo.toml contact_stiffness`。

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::Json;

// ---------------------------------------------------------------------------
// hertz.rs 复用(单一真源):内核里 `use crate::hertz`。
// ---------------------------------------------------------------------------

use crate::hertz::{self, contact_half_width, max_pressure};

/// 模型条目身份(模型库 catalog 用;kind=contact · tier=T1 · domain=contact · scope=pair)。
pub const MODEL_ID: &str = "contact.stiffness";
pub const MODEL_VERSION: &str = "1.0";

/// 接触刚度模型的一条**解**(全部 SI)。
#[derive(Debug, Clone, Copy)]
pub struct ContactStiffness {
    pub normal_force: f64,
    pub contact_length: f64,
    pub relative_radius: f64,
    pub reduced_modulus: f64,
    /// 接触半宽 b(m;hertz.rs 同式)
    pub half_width: f64,
    /// 法向接近量 δ(m;局部压平口径 δ = b²/(2R') = 2F/(πE'L))
    pub approach: f64,
    /// 接触刚度 k = F/δ(N/m;= π E' L / 2)
    pub stiffness: f64,
    /// 最大接触压力(Pa;hertz.rs 同式,便于同一行内对拍 4/π 自洽)
    pub p_max: f64,
}

/// **接触刚度求解**(T1 闭式;口径与 `kernel-rs/src/hertz.rs` 完全一致)。
///
/// * `r_prime`:`relative_radius(r1, r2)` 的结果(**外切口径**);平面-平面 ⇒ 0 ⇒ Hertz 退化,
///   本函数与 hertz.rs 一样**返回 Err(不编数)**;
/// * 退化/非物理输入(力/长度/模量非正)一律 `Err`。
pub fn contact_stiffness(
    f_n: f64,
    length: f64,
    r_prime: f64,
    e_prime: f64,
) -> Result<ContactStiffness, String> {
    if !(f_n > 0.0) {
        return Err("法向力不为正 ⇒ 没有接触".to_string());
    }
    if !(length > 0.0) {
        return Err("接触长度不为正".to_string());
    }
    if !(e_prime > 0.0) {
        return Err("约化模量不为正".to_string());
    }
    if !(r_prime > 0.0) {
        return Err("相对曲率半径不为正(平面-平面 ⇒ R'=0 ⇒ Hertz 线接触退化 ⇒ 不可判)".to_string());
    }
    // ① b:与 hertz.rs 同式(单一真源,逐字复用)
    let b = contact_half_width(f_n, length, r_prime, e_prime);
    // ② δ:局部压平口径 δ = b²/(2R');代数上恒等于 2F/(πE'L)(两式都在测试里对拍)
    let approach = b * b / (2.0 * r_prime);
    // ③ k = F/δ(定义;闭式 πE'L/2 在测试里回代)
    let k = f_n / approach;
    // ④ p_max:同一行内可直接做 4/π 自洽对拍
    let p_max = max_pressure(f_n, b, length);
    Ok(ContactStiffness {
        normal_force: f_n,
        contact_length: length,
        relative_radius: r_prime,
        reduced_modulus: e_prime,
        half_width: b,
        approach,
        stiffness: k,
        p_max,
    })
}

/// **闭式直取**(不经 b):`k = π E' L / 2` —— 与 `contact_stiffness(...).stiffness` 恒等
/// (测试逐位对拍;两条路必须一个数,这就是"T1 闭式"的含义)。
pub fn stiffness_closed_form(length: f64, e_prime: f64) -> f64 {
    std::f64::consts::PI * e_prime * length / 2.0
}

// ---------------------------------------------------------------------------
// contact.stiffness@1.0 —— C-ABI 入口(成员对级)
// ---------------------------------------------------------------------------

/// `contact.stiffness@1.0` —— 成员对级:Hertz 线接触 ⇒ 接触刚度 `k = F/δ`(N/m)。
///
/// * 读集(pair):`contact_force`(法向力,N)· `contact_length`(接触长度,m)·
///   `curvature_a`/`curvature_b`(外切相对曲率 1/R,m⁻¹)·
///   `modulus_a`/`modulus_b`(弹性模量,Pa)· `poisson_a`/`poisson_b`(泊松比,无量纲);
/// * 写集(pair):`contact_stiffness`(接触刚度,N/m);
/// * 口径与本模块的纯函数**同源**(中间量 `b`/`p_max` 复用 `crate::hertz`——单一真源);
/// * 退化(力/长度/模量/曲率非正)⇒ **判不了**(结构化错误),**不编数**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_contact_stiffness(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let slots = |name: &str| -> Result<usize, i32> {
        view.find_read(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
    };
    let force_slot = match slots("contact_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let length_slot = match slots("contact_length") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let curvature_a_slot = match slots("curvature_a") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let curvature_b_slot = match slots("curvature_b") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let modulus_a_slot = match slots("modulus_a") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let modulus_b_slot = match slots("modulus_b") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let poisson_a_slot = match slots("poisson_a") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let poisson_b_slot = match slots("poisson_b") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let write_slot = match view.find_write("contact_stiffness") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let read = |slot: usize| -> Result<f64, i32> { view.read_value(slot, target) };
        let force = match read(force_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let length = match read(length_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let curvature_a = match read(curvature_a_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let curvature_b = match read(curvature_b_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let modulus_a = match read(modulus_a_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let modulus_b = match read(modulus_b_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let poisson_a = match read(poisson_a_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let poisson_b = match read(poisson_b_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        // 曲率给的是 1/R ⇒ R' = 1/(1/R₁ + 1/R₂)(外切口径;平面 ⇒ 曲率 0 ⇒ 退化)
        let curvature_sum = curvature_a + curvature_b;
        if !(curvature_sum > 0.0) {
            return contact_stiffness_error(
                &mut *outcome,
                "外切相对曲率不为正(平面-平面 ⇒ Hertz 线接触退化 ⇒ 不可判)",
            );
        }
        let r_prime = 1.0 / curvature_sum;
        let e_prime = hertz::reduced_modulus(modulus_a, poisson_a, modulus_b, poisson_b);
        let solution = match contact_stiffness(force, length, r_prime, e_prime) {
            Ok(solution) => solution,
            Err(reason) => return contact_stiffness_error(&mut *outcome, &reason),
        };
        if view
            .write_value(write_slot, target, solution.stiffness)
            .is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// 扩展的返回值(必须是对象)。
fn set_result(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = crate::json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.result_json = leaked.into_raw();
}

/// **判不了**的结构化错误(退化输入 ⇒ 不编数)。
fn contact_stiffness_error(outcome: &mut SimspaceOutcome, reason: &str) -> i32 {
    let error = crate::jobj! {
        "code" => Json::from_str("BAD_RESULT"),
        "location" => Json::from_str("reads/contact_force"),
        "reason" => Json::from_str(reason),
        "suggestion" => Json::from_str("检查接触输入(法向力/接触长度/曲率/模量/泊松比)"),
        "detail" => Json::Null,
    };
    let text = crate::json::to_string(&error);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.error_json = leaked.into_raw();
    ext::SIMSPACE_ERR_BAD_RESULT
}

// ---------------------------------------------------------------------------
// 单元测试(权威对拍 + derived 显式登记)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    // ★ `relative_radius` 住在 `hertz` 里;父模块的 `use` 是私有的 ⇒ `use super::*` 带不进来
    //   (2026-12-11 编译修复:一行 import,语义零变化)。
    use crate::hertz::relative_radius;

    const TOL_REL: f64 = 1e-9;

    /// ★ **权威可对拍**①:Ciulli et al. 2019(*Lubricants* 7(4)29,MDPI OA,
    ///   DOI 10.3390/lubricants7040029,访问 2026-12-04,HTTP 200)逐字:
    ///   "steel cam having a curvature radius of 14 mm, an axial width of 8 mm …
    ///    load of 30 N, producing a Hertzian contact width and pressure equal to
    ///    **66 µm and 73 MPa** respectively."
    ///   论文未公布弹性常数 ⇒ E' 只能由它自身数字反推(6.13820717e10 Pa,与 hertz.rs 同值)⇒
    ///   本断言验的是"**我们的公式回代权威值**"(回代口径,hertz.rs 已有同类)。
    #[test]
    fn ciulli_2019_back_substitution_reproduces_width_and_pressure() {
        let f_n = 30.0_f64;
        let length = 0.008_f64;
        let r_prime = relative_radius(0.014, f64::INFINITY); // 凸轮基圆 vs 平盘(外切口径)
        let e_prime = 6.13820717e10_f64;
        let s = contact_stiffness(f_n, length, r_prime, e_prime).expect("权威算例应可算");
        assert!(
            (2.0 * s.half_width - 66.0e-6).abs() < 66.0e-6 * TOL_REL,
            "接触带宽应回代出 66 µm,实得 {:e}",
            2.0 * s.half_width
        );
        // 权威"73 MPa"是取整级 ⇒ 用它自己的回代精确值 72.343156 MPa 对齐(hertz.rs 同口径)
        assert!(
            (s.p_max - 72.343156e6).abs() < 72.343156e6 * TOL_REL,
            "p_max 回代值,实得 {:e}",
            s.p_max
        );
    }

    /// ★ **权威可对拍**②:`p_max/(F/A) = 4/π` 自洽(口径② `A = 2b·L`;hertz.rs 已有同类断言,
    ///   本模块从自己的解出发再验一遍 —— 这条的自洽性与 δ/k 无关,是接触面积口径本身的)。
    #[test]
    fn mean_pressure_ratio_is_four_over_pi() {
        let f_n = 30.0_f64;
        let length = 0.008_f64;
        let s = contact_stiffness(f_n, length, 0.014, 6.13820717e10).expect("可算");
        let area = 2.0 * s.half_width * length; // A = 2b·L(口径②)
        let ratio = s.p_max / (f_n / area);
        assert!(
            (ratio - 4.0 / std::f64::consts::PI).abs() < 1e-12,
            "p_max/(F/A) 应恒为 4/π,实得 {:e}",
            ratio
        );
    }

    /// ★ **derived(无权威值)**:δ 与 k 本身没有权威数字(Ciulli 论文不公布弹性常数,
    ///   其他文献的"法向接近量"口径含参考架依赖的远场项,不构成同口径权威值)
    ///   ⇒ 这里只断言**闭式与定义互相自洽**,标注"derived · 出处待核(Johnson §5.3)"。
    #[test]
    fn approach_and_stiffness_are_self_consistent_derived() {
        let e_prime = 6.13820717e10_f64;
        let length = 0.008_f64;
        for (f_n, r_prime) in [(30.0, 0.014), (1000.0, 1.0 / (1.0 / 0.023 + 1.0 / 0.015))] {
            let s = contact_stiffness(f_n, length, r_prime, e_prime).expect("可算");
            // δ 两种写法恒等:b²/(2R') == 2F/(πE'L)
            let delta_direct = 2.0 * f_n / (std::f64::consts::PI * e_prime * length);
            assert!(
                (s.approach - delta_direct).abs() < delta_direct * 1e-12,
                "δ 两式应恒等,实得 {:e} vs {delta_direct:e}",
                s.approach
            );
            // k 两种写法恒等:F/δ == πE'L/2
            let k_closed = stiffness_closed_form(length, e_prime);
            assert!(
                (s.stiffness - k_closed).abs() < k_closed * 1e-12,
                "k 两式应恒等,实得 {:e} vs {k_closed:e}",
                s.stiffness
            );
        }
    }

    /// ★ **derived(口径性质,非权威断言)**:局部压平口径下 k 与 R' 无关、与 F 无关(线性弹簧)。
    ///   物理原因写在模块头;远场对数项不在本口径内 ⇒ 该性质**只在局部口径成立**,如实标注。
    #[test]
    fn local_flattening_stiffness_is_linear_in_force_and_radius_free() {
        let e_prime = 1.15384615e11_f64; // 钢-钢 210 GPa / ν=0.30(hertz.rs 同值)
        let length = 0.020_f64;
        let k1 = contact_stiffness(1000.0, length, 0.007, e_prime)
            .expect("可算")
            .stiffness;
        let k2 = contact_stiffness(4000.0, length, 1.0 / (1.0 / 0.023 + 1.0 / 0.015), e_prime)
            .expect("可算")
            .stiffness;
        assert!(
            (k1 - k2).abs() < k1 * 1e-12 && (k1 - stiffness_closed_form(length, e_prime)).abs() < k1 * 1e-12,
            "局部口径 k 应与 F、R' 无关(= πE'L/2),实得 {k1:e} vs {k2:e}"
        );
    }

    /// ★ **退化必须"判不了"而不是编数**:平面-平面(R'=0)⇒ Err(与 hertz.rs 同纪律)。
    #[test]
    fn flat_against_flat_is_unresolved_not_a_made_up_number() {
        assert!(contact_stiffness(1000.0, 0.02, 0.0, 1.15e11).is_err());
        assert!(contact_stiffness(0.0, 0.02, 0.014, 1.15e11).is_err());
        assert!(contact_stiffness(1000.0, 0.0, 0.014, 1.15e11).is_err());
        assert!(contact_stiffness(1000.0, 0.02, 0.014, 0.0).is_err());
    }
}
