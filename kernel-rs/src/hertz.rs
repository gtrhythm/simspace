//! **Hertz 线接触闭式** —— L3 接触的**物理内核（第一片）**。
//!
//! ★ **为什么做这一片**：标杆算例组 M（`tools/validate/benchmark_cam.py`）已经给出
//!   **权威值 + 逐字出处**（MDPI 两篇开放论文 + AmesWeb 公式页）：
//!   - Ciulli et al. 2019（*Lubricants* 7(4)29）：凸轮曲率半径 14 mm / 轴宽 8 mm /
//!     载荷 30 N ⇒ Hertz 接触带宽 **66 µm**、压力 **73 MPa**；
//!   - Kang et al. 2023（*Machines* 11(2)150）：式(27)–(31) ⇒ `τ_max` 在 **0.786 b** 深处、
//!     `τ_max/σ_max = 0.304`；材料 210 GPa / ν=0.30；几何 `b_r = 23 mm`、`f_r = 15 mm`。
//!   ⇒ 本模块**照抄权威的公式与口径**，并把**权威值直接写成单元测试**：
//!   内核侧只要这组断言绿 ⇒ 「L3 物理」不再是"文献里的说法"，而是**可复算的代码**。
//!
//! ★ **口径（两条，已在 benchmark M 里对拍过）**：
//!   ① **相对半径用外切口径** `1/R' = 1/R₁ + 1/R₂`（差号口径 `1/R₁ − 1/R₂` 只适用**内凹座**）；
//!      `R₂ = ∞` ⇒ 平面。权威式(28) 与 AmesWeb 的"直径带号"都指向外切。
//!   ② **接触面积 `A = 2b·L`**（不是 `b·L`）⇒ `p_max/(F/A) = 4/π` 才自洽。
//!
//! ★ **边界（诚实）**：本模块**只算接触力学**；它**还没有**接到 `settings.contact`
//!   （内核的接触扩展挂载点）与判据链 ⇒ **L3 仍然是"不可见"**，
//!   只差"把结果挂进模型 + 进判据"这一步（见台账 §4 与 roadmap §7 的 P9）。

/// 约化模量 `E'`（Pa）：`1/E' = (1−ν₁²)/E₁ + (1−ν₂²)/E₂`。
pub fn reduced_modulus(e1: f64, nu1: f64, e2: f64, nu2: f64) -> f64 {
    1.0 / ((1.0 - nu1 * nu1) / e1 + (1.0 - nu2 * nu2) / e2)
}

/// 相对（等效）曲率半径 `R'`（m，**外切口径**）：`1/R' = 1/R₁ + 1/R₂`；`r₂ = ∞` ⇒ 平面。
pub fn relative_radius(r1: f64, r2: f64) -> f64 {
    let c1 = 1.0 / r1;
    let c2 = if r2.is_infinite() { 0.0 } else { 1.0 / r2 };
    1.0 / (c1 + c2)
}

/// 接触半宽 `b`（m）：`b = sqrt(4 F R' / (π L E'))`。
pub fn contact_half_width(f_n: f64, length: f64, r_prime: f64, e_prime: f64) -> f64 {
    (4.0 * f_n * r_prime / (std::f64::consts::PI * length * e_prime)).sqrt()
}

/// 最大接触压力 `p_max`（Pa）：`p_max = 2F / (π b L)`。
pub fn max_pressure(f_n: f64, b: f64, length: f64) -> f64 {
    2.0 * f_n / (std::f64::consts::PI * b * length)
}

/// 接触面积 `A`（m²）：`A = 2b·L`（接触带宽 `2b` × 接触长度 `L`）。
pub fn contact_area(b: f64, length: f64) -> f64 {
    2.0 * b * length
}

/// 表面下深度 `z` 处的主应力 `(σ_x, σ_y, σ_z)`（Pa）——**与 AmesWeb 逐字对应**。
///
/// ★ 注意：AmesWeb 的 `σ_x` 是**轴向**、`σ_y` 是**周向**（与 Johnson 教材的命名相反）
///   ⇒ 本模块**保持与权威一致**，以便逐字对照。
#[allow(clippy::too_many_arguments)]
pub fn contact_stress_at_depth(p_max: f64, nu: f64, z: f64, b: f64) -> (f64, f64, f64) {
    let t = (z / b).abs();
    let s = (1.0 + t * t).sqrt();
    let s_x = -2.0 * nu * p_max * (s - t);
    let s_y = -p_max * ((1.0 + 2.0 * t * t) / s - 2.0 * t);
    let s_z = -p_max / s;
    (s_x, s_y, s_z)
}

/// 深度 `z` 处的最大剪应力（Tresca 口径，Pa）：`max(|σ_x−σ_z|, |σ_y−σ_z|)/2`。
pub fn max_shear_at_depth(p_max: f64, nu: f64, z: f64, b: f64) -> f64 {
    let (sx, sy, sz) = contact_stress_at_depth(p_max, nu, z, b);
    ((sx - sz).abs()).max((sy - sz).abs()) / 2.0
}

/// von Mises 等效应力（Pa）。
pub fn von_mises(sx: f64, sy: f64, sz: f64) -> f64 {
    (0.5 * ((sx - sy).powi(2) + (sy - sz).powi(2) + (sz - sx).powi(2))).sqrt()
}

/// 体内**最大剪应力**及其深度：先在 `0..4b` 上扫描，再在峰值附近做黄金分割细化。
///
/// ⇒ 返回 `(τ_max, z)`；权威值：`τ_max` 出现在 **`0.786 b`** 深处（Kang 2023 式(31)）。
pub fn max_shear_depth(p_max: f64, nu: f64, b: f64) -> (f64, f64) {
    let n = 4001usize;
    let z_max = 4.0 * b;
    let step = z_max / (n - 1) as f64;
    let mut best_t = -1.0f64;
    let mut best_z = 0.0f64;
    for i in 0..n {
        let z = i as f64 * step;
        let t = max_shear_at_depth(p_max, nu, z, b);
        if t > best_t {
            best_t = t;
            best_z = z;
        }
    }
    refine_max(p_max, nu, b, best_z, step, true)
}

/// 体内**最大 von Mises** 及其深度。
pub fn max_von_mises_depth(p_max: f64, nu: f64, b: f64) -> (f64, f64) {
    let n = 4001usize;
    let z_max = 4.0 * b;
    let step = z_max / (n - 1) as f64;
    let mut best_v = -1.0f64;
    let mut best_z = 0.0f64;
    for i in 0..n {
        let z = i as f64 * step;
        let (sx, sy, sz) = contact_stress_at_depth(p_max, nu, z, b);
        let v = von_mises(sx, sy, sz);
        if v > best_v {
            best_v = v;
            best_z = z;
        }
    }
    refine_max(p_max, nu, b, best_z, step, false)
}

/// 黄金分割细化（与 tools 层参考实现 `tools/cam_contact.py::_refine_max` 同算法）。
fn refine_max(p_max: f64, nu: f64, b: f64, z0: f64, step: f64, shear: bool) -> (f64, f64) {
    let f = |z: f64| -> f64 {
        let (sx, sy, sz) = contact_stress_at_depth(p_max, nu, z, b);
        if shear {
            ((sx - sz).abs()).max((sy - sz).abs()) / 2.0
        } else {
            von_mises(sx, sy, sz)
        }
    };
    let mut lo = (z0 - step).max(0.0);
    let mut hi = z0 + step;
    let gr = (5.0f64.sqrt() - 1.0) / 2.0;
    let mut c = hi - gr * (hi - lo);
    let mut d = lo + gr * (hi - lo);
    for _ in 0..80 {
        if f(c) > f(d) {
            hi = d;
            d = c;
            c = hi - gr * (hi - lo);
        } else {
            lo = c;
            c = d;
            d = lo + gr * (hi - lo);
        }
    }
    let z = 0.5 * (lo + hi);
    (f(z), z)
}

/// 一条 Hertz 线接触的**结果**（全部 SI）。
#[derive(Debug, Clone, Copy)]
pub struct ContactPoint {
    pub normal_force: f64,
    pub contact_length: f64,
    pub relative_radius: f64,
    pub reduced_modulus: f64,
    pub contact_half_width: f64,
    pub contact_width: f64,
    pub contact_area: f64,
    pub p_max: f64,
    pub tau_max: f64,
    pub tau_max_depth: f64,
    pub von_mises: f64,
}

/// **一条 Hertz 线接触的完整求解**（带号曲率 ⇒ 内凹座自动变号）。
///
/// * `curv_a` / `curv_b`：**带号曲率**（1/m；平面 ⇒ 0；凹 ⇒ 负）⇒ 外切口径 `1/R' = κ_a + κ_b`；
/// * 相对曲率**为 0**（平面-平面）⇒ Hertz 线接触**退化** ⇒ 返回 `Err`（**不编数**）。
///
/// ★ 这条函数是 `le.hertz_contact@1.0`（`settings.contact` 挂载点）的**纯核**：
///   扩展只做"读槽 → 调它 → 出 contacts"，物理全在这里 ⇒ **可被单元测试直接打靶**。
pub fn hertz_line_contact_point(
    force: f64,
    length: f64,
    curv_a: f64,
    curv_b: f64,
    e_a: f64,
    nu_a: f64,
    e_b: f64,
    nu_b: f64,
) -> Result<ContactPoint, String> {
    if force <= 0.0 {
        return Err("法向力不为正 ⇒ 没有接触".to_string());
    }
    if length <= 0.0 {
        return Err("接触长度不为正".to_string());
    }
    if e_a <= 0.0 || e_b <= 0.0 {
        return Err("弹性模量不为正".to_string());
    }
    let curv = curv_a + curv_b;
    if curv.abs() < 1e-12 {
        return Err("相对曲率为 0(平面-平面)⇒ Hertz 线接触退化 ⇒ 不可判".to_string());
    }
    let r_prime = 1.0 / curv;
    let e_prime = reduced_modulus(e_a, nu_a, e_b, nu_b);
    let b = contact_half_width(force, length, r_prime.abs(), e_prime);
    let p_max = max_pressure(force, b, length);
    let area = contact_area(b, length);
    let (tau_max, z) = max_shear_depth(p_max, nu_a, b);
    let (sx, sy, sz) = contact_stress_at_depth(p_max, nu_a, z, b);
    Ok(ContactPoint {
        normal_force: force,
        contact_length: length,
        relative_radius: r_prime,
        reduced_modulus: e_prime,
        contact_half_width: b,
        contact_width: 2.0 * b,
        contact_area: area,
        p_max,
        tau_max,
        tau_max_depth: z,
        von_mises: von_mises(sx, sy, sz),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// ★ **权威①**：Ciulli E., Pugliese G., Fazzolari F., "Film Thickness and Shape Evaluation
    ///   in a Cam-Follower Line Contact with Digital Image Processing", *Lubricants* 2019, 7(4), 29
    ///   (MDPI OA, DOI 10.3390/lubricants7040029)
    ///   URL: https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf
    ///   HTTP 200 · 访问 2026-12-04
    ///   逐字："…steel cam having a curvature radius of 14 mm, an axial width of 8 mm …
    ///   The cam was loaded against the disc using a load of 30 N, producing a Hertzian contact
    ///   width and pressure equal to 66 µm and 73 MPa respectively."
    #[test]
    fn ciulli_2019_case_reproduces_the_published_width_and_pressure() {
        // 该论文**没有公布材料弹性常数** ⇒ 其 66 µm/73 MPa 对应的 E' 只能由它自身的数字反推
        // （反推值 6.13820717e10 Pa）⇒ 这里验的是"**回代**能不能复现权威值"。
        let f_n = 30.0;
        let length = 0.008;
        let r_prime = relative_radius(0.014, f64::INFINITY); // 凸轮基圆 vs 玻璃盘(平面)
        let e_prime = 6.13820717e10_f64;
        let b = contact_half_width(f_n, length, r_prime, e_prime);
        let p_max = max_pressure(f_n, b, length);
        assert!(
            (b - 33.0e-6).abs() < 33.0e-6 * 1e-9,
            "接触半宽应回代出 33 µm(=权威带宽 66 µm 的一半),实得 {:e}",
            b
        );
        assert!(
            (p_max - 72.343156e6).abs() < 72.343156e6 * 1e-8,
            "p_max 回代值,实得 {:e}",
            p_max
        );
        // ★ 权威公布的是 73 MPa(取整级)⇒ 容差 1 MPa
        assert!(
            (p_max - 73.0e6).abs() <= 1.0e6,
            "回代的 p_max 应落在权威公布的 73 MPa 的 1 MPa 内,实得 {:e}",
            p_max
        );
    }

    /// ★ **权威②**：Kang Y.-H., Huang H.-C., Yang B.-Y., "Optimal Design and Dynamic Analysis
    ///   of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker", *Machines* 2023,
    ///   11(2), 150 (MDPI OA, DOI 10.3390/machines11020150)
    ///   URL: https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf
    ///   HTTP 200 · 访问 2026-12-04
    ///   逐字："radius of base circle of the cam was 23=b_r mm, radius of the roller follower was 15=f_r mm"；
    ///   "Young's modulus 210 GPa … Poisson's ratio 0.30"；式(28) `1/ρ_e = 1/ρ_c + 1/ρ_r`；
    ///   式(30) `σ_max = 2F_n/(π b l)`；式(31) `τ_max/σ_max = 0.304`、`τ_max` 在 `0.786 b` 深处。
    #[test]
    fn kang_2023_case_reproduces_the_published_geometry_and_constants() {
        let r_cam = 0.023_f64; // b_r = 23 mm
        let r_roller = 0.015_f64; // f_r = 15 mm
        let e1 = 210.0e9_f64;
        let nu1 = 0.30_f64;

        // 外切口径：1/R' = 1/23mm + 1/15mm ⇒ R' = 9.07894737 mm
        let r_prime = relative_radius(r_cam, r_roller);
        assert!(
            (r_prime - 0.00907894737).abs() < 0.00907894737 * 1e-9,
            "相对半径,实得 {:e}",
            r_prime
        );
        // 约化模量：同钢同压 ⇒ E' = E/(2(1−ν²)) = 1.15384615e11 Pa
        let e_prime = reduced_modulus(e1, nu1, e1, nu1);
        assert!(
            (e_prime - 1.15384615e11).abs() < 1.15384615e11 * 1e-8,
            "约化模量,实得 {:e}",
            e_prime
        );
        // 式(27)：b = sqrt(4 F R'/(π l E'))（F=1000 N, l=20 mm 的测试点）
        let b = contact_half_width(1000.0, 0.020, r_prime, e_prime);
        assert!(
            (b - 7.07756485e-5).abs() < 7.07756485e-5 * 1e-8,
            "接触半宽,实得 {:e}",
            b
        );
        // 式(30)：σ_max = 2F/(π b l)
        let sigma_max = max_pressure(1000.0, b, 0.020);
        assert!(
            (sigma_max - 4.49744924e8).abs() < 4.49744924e8 * 1e-8,
            "最大接触压力,实得 {:e}",
            sigma_max
        );
        // 式(31)：τ_max 出现在 0.786 b 深处；τ_max/σ_max = 0.304(权威取整级)
        let (tau_max, z) = max_shear_depth(sigma_max, nu1, b);
        assert!(
            (z / b - 0.786).abs() < 1e-3,
            "最大剪应力深度应是 0.786 b,实得 {:e}",
            z / b
        );
        assert!(
            (tau_max / sigma_max - 0.304).abs() < 5e-3,
            "τ_max/σ_max 应在权威常数 0.304 的 5e-3 内,实得 {:e}",
            tau_max / sigma_max
        );
    }

    /// ★ **权威③**：AmesWeb "Formulas for Contact Stress Calculations"
    ///   URL: https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx
    ///   HTTP 200 · 访问 2026-12-04
    ///   逐字："b = √((2F/πl)·[(1−ν₁²)/E₁+(1−ν₂²)/E₂]/(1/d₁+1/d₂))"、"p_max = 2F/(πbl)"、
    ///   "σ_x = −2νp_max[√(1+z²/b²)−|z|/b]"、"σ_y = −p_max[(1+2z²/b²)/√(1+z²/b²)−2|z|/b]"、
    ///   "σ_z = −p_max/√(1+z²/b²)"、"For a plane surface, use d = ∞"。
    #[test]
    fn amesweb_cylindrical_formulas_are_reproduced() {
        let f_n = 30.0;
        let length = 0.008;
        let e1 = 210.0e9_f64;
        let nu1 = 0.30_f64;
        let e_prime = reduced_modulus(e1, nu1, e1, nu1);
        let b = contact_half_width(f_n, length, relative_radius(0.014, f64::INFINITY), e_prime);
        assert!(
            (b - 2.40691502e-5).abs() < 2.40691502e-5 * 1e-8,
            "接触半宽,实得 {:e}",
            b
        );
        let p_max = max_pressure(f_n, b, length);
        assert!(
            (p_max - 9.91860586e7).abs() < 9.91860586e7 * 1e-8,
            "p_max,实得 {:e}",
            p_max
        );
        let z = 0.786 * b;
        let (sx, sy, sz) = contact_stress_at_depth(p_max, nu1, z, b);
        assert!(
            (sx - (-2.89182567e7)).abs() < 2.89182567e7 * 1e-6,
            "σ_x,实得 {:e}",
            sx
        );
        assert!(
            (sy - (-1.84131972e7)).abs() < 1.84131972e7 * 1e-6,
            "σ_y,实得 {:e}",
            sy
        );
        assert!(
            (sz - (-7.79809918e7)).abs() < 7.79809918e7 * 1e-6,
            "σ_z,实得 {:e}",
            sz
        );
    }

    /// ★ 口径②：接触面积 `A = 2b·L` ⇒ `p_max/(F/A) = 4/π`（**自洽性**断言）。
    #[test]
    fn mean_pressure_ratio_is_four_over_pi() {
        let f_n = 30.0;
        let length = 0.008;
        let b = contact_half_width(f_n, length, 0.014, 1.15384615e11);
        let area = contact_area(b, length);
        let mean_p = f_n / area;
        let p_max = max_pressure(f_n, b, length);
        assert!(
            (p_max / mean_p - 4.0 / std::f64::consts::PI).abs() < 1e-12,
            "p_max/(F/A) 应恒为 4/π,实得 {:e}",
            p_max / mean_p
        );
    }

    /// ★ 口径①：`R₂ = ∞`（平面）⇒ 相对半径 = `R₁`（外切口径下平面不贡献曲率）。
    #[test]
    fn plane_surface_contributes_no_curvature() {
        let r = relative_radius(0.014, f64::INFINITY);
        assert!((r - 0.014).abs() < 1e-15, "平面时 R' 应等于 R₁,实得 {:e}", r);
    }

    /// ★ **扩展纯核**的端到端自检：带号曲率 ⇒ 与权威算例**逐位一致**。
    ///
    /// 用权威②的算例（Kang 2023 的式(27)–(31)）：凸轮 `b_r=23 mm` 与滚子 `f_r=15 mm`
    /// ⇒ κ_a = 1/0.023、κ_b = 1/0.015；载荷 1000 N、接触长度 20 mm、同钢(210 GPa/0.30)。
    #[test]
    fn extension_core_matches_the_authority_case() {
        let point = hertz_line_contact_point(
            1000.0,
            0.020,
            1.0 / 0.023,
            1.0 / 0.015,
            210.0e9,
            0.30,
            210.0e9,
            0.30,
        )
        .expect("权威算例应可算");
        assert!(
            (point.contact_half_width - 7.07756485e-5).abs() < 7.07756485e-5 * 1e-8,
            "接触半宽,实得 {:e}",
            point.contact_half_width
        );
        assert!(
            (point.p_max - 4.49744924e8).abs() < 4.49744924e8 * 1e-8,
            "p_max,实得 {:e}",
            point.p_max
        );
        assert!(
            (point.tau_max_depth / point.contact_half_width - 0.786).abs() < 1e-3,
            "τ_max 深度,实得 {:e}",
            point.tau_max_depth / point.contact_half_width
        );
        assert!(
            (point.tau_max / point.p_max - 0.304).abs() < 5e-3,
            "τ_max/σ_max,实得 {:e}",
            point.tau_max / point.p_max
        );
    }

    /// ★ **退化必须"判不了"而不是编数**：平面-平面 ⇒ `Err`。
    #[test]
    fn flat_against_flat_is_unresolved_not_a_made_up_number() {
        let result = hertz_line_contact_point(1000.0, 0.020, 0.0, 0.0, 210.0e9, 0.30, 210.0e9, 0.30);
        assert!(result.is_err(), "平面-平面 ⇒ 必须判不了");
    }
}
