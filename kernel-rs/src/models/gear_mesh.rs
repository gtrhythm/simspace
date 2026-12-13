//! **物理模型库 · 齿轮啮合组合件(`gear.mesh_contact@1.0`)** —— 库里的**第一组组合件**。
//!
//! 「组合件」= 从库里取若干原语(渐开线几何 · Hertz 线接触 · 对级量),挂在**一个成员对**上,
//! 构成一个可跑、可对拍的场景模型。本文件是那一组的 Rust 实现 + 单元测试(测试里**真实装载**
//! 空间文件并跑内核,见文末 `#[cfg(test)]`)。
//!
//! ## 模型契约(与 [`gear-mesh.md`](../../../docs/design/model-library/gear-mesh.md) 同一份口径)
//!
//! * **空间**:`apps/laser-engraver/space/gear-train-A-mesh.json`
//!   (单级直齿轮外啮合;两个成员 `gear1`/`gear2`,一个对 `gear_pair`)。
//! * **成员属性**(只读;SI,MODEL.md C1):`z`(齿数)· `module`(模数,m)·
//!   `pressure_angle`(压力角,rad)· `profile_shift`(变位系数)· `face_width`(齿宽,m)·
//!   `young_modulus`(Pa)· `poisson` · `drive_torque`(N·m,仅驱动轮声明)。
//! * **成员状态**:`theta`(转角,rad)· `omega`(角速度,rad/s)—— 由 `gear.rotary_drive@1.0`
//!   按恒速驱动积分。
//! * **对级量**(挂在 `(gear1,gear2)` 上,由 `gear.mesh_contact@1.0` 写):
//!   `mesh_phase`(啮合相位,0…1)· `contact_s`(接触点沿啮合线的滚切坐标,m)·
//!   `contact_x`/`contact_y`(接触点世界坐标,m)· `normal_force`(法向接触力,N)·
//!   `rho_prime`(相对曲率半径,m)· `p_max`(最大接触压力,Pa)· `eps_alpha`(接触比)·
//!   `contact_stiffness`(接触刚度,N/m;**接口未接**,值恒 0)· `theta_used`(一步延迟的滞后寄存器)。
//! * **判据**:`gear.mesh_ok`(接触比 ε_α ≥ 1;KHK §3.3 实践判据)·
//!   `gear.contact_pressure_ok`(p_max ≤ 代理上限;阈值是 **S45C 抗拉强度量级代理**
//!   —— KHK Gear Materials 表 9.1 的 690 N/mm² ⇒ 结论只说明"没超过抗拉强度量级",
//!   **不等于接触安全**,许用接触压力尚无权威出处)。
//!
//! ## 一步延迟纪律(MODEL.md §0 C6)
//!
//! 相位/接触点用**上一帧**的转角:`theta_used@pair` 是本行为自己写的滞后寄存器 ——
//! 每步先读它的旧值算相位,再写入当前角。依赖图上"读 θ(旧) → 写 θ(新)"不构成环;
//! 将来若接触力反馈进驱动角,这个布局保证装载期仍无 `DEPENDENCY_CYCLE`。
//!
//! ## 物理(全部来自在册资产,**零新公式**)
//!
//! * 渐开线啮合几何(接触比/啮合线/节点):与 [`tools/gear_design.py`](../../../tools/gear_design.py)
//!   `mesh_analysis` 同一套标准公式(切点 T 到节点 P 的距离 = r_b·tanα_w;KHK §3.3);
//!   对拍:[`tools/validate/benchmark_gear_mesh.py`](../../../tools/validate/benchmark_gear_mesh.py)。
//! * Hertz 线接触:`crate::hertz` —— **外切口径** `1/R' = 1/ρ₁ + 1/ρ₂`
//!   与面积 `A = 2b·L`(benchmark M 已对拍 Ciulli 2019 / Kang 2023)。
//! * 接触点处的曲率半径:渐开线在滚切坐标 λ 处 ρ = √(r_b² + λ²)(节点处 ρ = r·sinα_w)。
//!
//! ## 显式不支持(docs/design/model-library/gear-mesh.md §5 有全表)
//!
//! 齿面接触斑沿接触线的积分 · 轴挠曲/支承刚度(载荷分配)· 润滑(EHL)· 冲击/换向瞬态
//! (手册 §6 D-5 明确不支持)。接触刚度留接口、值恒 0、`contact_stiffness_supported=false`。
//!
//! ## 接线(需要 lead 落的行,本文件不改共享文件)
//!
//! ```text
//! // kernel-rs/src/lib.rs:      pub mod models;   // 新建 kernel-rs/src/models/mod.rs: pub mod gear_mesh;
//! // kernel-rs/src/fixtures.rs make_registry() 的 entries 表追加:
//! ("gear.rotary_drive", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gear_mesh::simspace_fx_gear_rotary_drive),
//! ("gear.mesh_contact", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gear_mesh::simspace_fx_gear_mesh_contact),
//! ("gear.mesh_ok", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::models::gear_mesh::simspace_fx_gear_mesh_ok),
//! ("gear.contact_pressure_ok", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::models::gear_mesh::simspace_fx_gear_contact_pressure_ok),
//! ```

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::hertz;
use crate::json::{self, Json};
use crate::jobj;

// ---------------------------------------------------------------------------
// 纯物理(无 ABI;Python 镜像 tools/validate/benchmark_gear_mesh.py 逐式对应)
// ---------------------------------------------------------------------------

/// 渐开线函数 `inv(α) = tan α − α`(与 `gear_design.inv` 同式)。
pub fn involute(alpha: f64) -> f64 {
    alpha.tan() - alpha
}

/// **根切界限齿数**:`z_min = 2·ha* / sin²α`(KHK §3.5:α=20° ⇒ 17.10;实践取 17)。
pub fn z_min(ha_star: f64, alpha: f64) -> f64 {
    2.0 * ha_star / alpha.sin().powi(2)
}

/// 啮合几何(单级外啮合;公式与 `tools/gear_design.py::mesh_analysis` 逐式对应;
/// 权威:KHK Gears · Gear Technical Reference §3.3,其表 3.1 引 JIS B 1701-2:1999)。
#[derive(Clone, Debug)]
pub struct MeshGeometry {
    pub rb1: f64,
    pub rb2: f64,
    pub ra1: f64,
    pub ra2: f64,
    /// 标准中心距 + 变位修正(m)
    pub a: f64,
    /// 路径啮合角 α_w(rad)
    pub alpha_w: f64,
    /// 切点 T1 → 节点 P 的距离(m)= rb1·tanα_w
    pub t1p: f64,
    /// 节点 P → 切点 T2 的距离(m)= rb2·tanα_w
    pub pt2: f64,
    /// 啮合起点长度(小轮齿顶侧到节点,m)= √(ra1²−rb1²) − t1p
    pub path_of_approach: f64,
    /// 啮合终点长度(节点到大轮齿顶侧,m)= √(ra2²−rb2²) − pt2
    pub path_of_recess: f64,
    /// 基圆齿距 p_b = π·m·cosα(m)
    pub base_pitch: f64,
    /// 啮合线全长 T1→T2(m)= (rb1+rb2)·tanα_w = a·sinα_w
    pub line_of_action: f64,
    /// 接触比 ε_α =(pa + pr)/p_b
    pub eps_alpha: f64,
}

/// 由成员属性算啮合几何。`module` 单位 m(SI);`alpha` 单位 rad。
pub fn mesh_geometry(
    z1: f64,
    z2: f64,
    module: f64,
    alpha: f64,
    x1: f64,
    x2: f64,
) -> MeshGeometry {
    let r1 = module * z1 / 2.0;
    let r2 = module * z2 / 2.0;
    let rb1 = r1 * alpha.cos();
    let rb2 = r2 * alpha.cos();
    let ra1 = r1 + module + x1 * module; // ha* = 1(标准齿)
    let ra2 = r2 + module + x2 * module;
    let a = (r1 + r2) + (x1 + x2) * module; // gear_design.mesh_analysis 的 a
    let a0 = r1 + r2;
    let alpha_w = (a0 * alpha.cos() / a).acos().clamp(-1.0, 1.0);
    let t1p = rb1 * alpha_w.tan();
    let pt2 = rb2 * alpha_w.tan();
    let g1_tip = (ra1 * ra1 - rb1 * rb1).max(0.0).sqrt();
    let g2_tip = (ra2 * ra2 - rb2 * rb2).max(0.0).sqrt();
    let pa = g1_tip - t1p;
    let pr = g2_tip - pt2;
    let base_pitch = std::f64::consts::PI * module * alpha.cos();
    let line_of_action = (rb1 + rb2) * alpha_w.tan();
    MeshGeometry {
        rb1,
        rb2,
        ra1,
        ra2,
        a,
        alpha_w,
        t1p,
        pt2,
        path_of_approach: pa,
        path_of_recess: pr,
        base_pitch,
        line_of_action,
        eps_alpha: (pa + pr) / base_pitch,
    }
}

/// **相位 → 接触点在啮合线上的位置**:
/// `phase ∈ [0,1]`(0 = 啮合起点/小轮齿顶侧)⇒ `s = (t1p − pa) + phase·(pa + pr)`,
/// `s` 是从切点 T1 量的滚切坐标(m)。"θ → 相位"在 [`mesh_phase_of`]。
pub fn contact_position(phase: f64, geo: &MeshGeometry) -> (f64, f64) {
    let phase = phase.clamp(0.0, 1.0);
    let path = geo.path_of_approach + geo.path_of_recess;
    let s = (geo.t1p - geo.path_of_approach) + phase * path;
    (s, phase)
}

/// **θ → 相位**:小轮转过一个齿距角 2π/z1 ⇒ 啮合循环走一整圈。
/// 只取小数部分(周期性);方向约定:ω1 > 0(小轮逆时针)⇒ 相位随时间增大。
pub fn mesh_phase_of(theta_used: f64, z1: f64) -> f64 {
    if z1 <= 0.0 {
        return 0.0;
    }
    let pitch_angle = 2.0 * std::f64::consts::PI / z1;
    let mut phase = theta_used / pitch_angle;
    phase -= phase.floor();
    if phase < 0.0 {
        phase += 1.0;
    }
    phase
}

/// **接触点世界坐标**(模型约定,写进契约节):
/// 小轮心 = 原点,大轮心 = (a, 0),节点 P = (r1, 0);
/// 啮合线过 P,方向(自 T1 侧指向 T2 侧)取 `(sinα_w, cosα_w)`
/// —— 即压力角是啮合线与**节公切线**的夹角(KHK §3.3 的定义)。
/// 返回接触点 `(x, y)`(m)。
pub fn contact_point(s: f64, r1: f64, geo: &MeshGeometry) -> (f64, f64) {
    let px = r1;
    let py = 0.0;
    let d = s - geo.t1p;
    (px + d * geo.alpha_w.sin(), py + d * geo.alpha_w.cos())
}

/// **接触点处的相对曲率半径**。渐开线的曲率半径 = 该点的**滚切距离**
/// (ρ = r_b·tanα_点 = λ;节点处 ρ = r·sinα_w)⇒ ρ₁ = s、ρ₂ = L_a − s;
/// 外切口径 `1/R' = 1/ρ₁ + 1/ρ₂`(与 `hertz::relative_radius` 同一口径;
/// 对拍:benchmark_gear_mesh.py 的 Hertz 权威行 + 本文件节点交叉核对测试)。
pub fn rho_prime_at(s: f64, geo: &MeshGeometry) -> f64 {
    let s2 = geo.line_of_action - s;
    hertz::relative_radius(s.max(1e-12), s2.max(1e-12))
}

/// **法向接触力**(由小轮驱动转矩):`F_n = T / r_b1`(转矩沿基圆切向传递)。
pub fn normal_force(drive_torque: f64, rb1: f64) -> f64 {
    if rb1 <= 0.0 {
        return 0.0;
    }
    drive_torque / rb1
}

/// **Hertz 最大接触压力**(Pa)—— `hertz` 口径:外切 R' · 面积 A = 2b·L。
/// 返回 `(b, p_max)`(半宽 m · 压力 Pa)。
pub fn hertz_pressure(
    f_n: f64,
    face_width: f64,
    r_prime: f64,
    e1: f64,
    nu1: f64,
    e2: f64,
    nu2: f64,
) -> (f64, f64) {
    let e_prime = hertz::reduced_modulus(e1, nu1, e2, nu2);
    let b = hertz::contact_half_width(f_n, face_width, r_prime, e_prime);
    let p_max = hertz::max_pressure(f_n, b, face_width);
    (b, p_max)
}

// ---- 扩展辅助(与 le_v1 同套路;CString 泄漏即结果移交,框架侧回收) ----------------

fn set_result(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.result_json = leaked.into_raw();
}

fn set_message(outcome: &mut SimspaceOutcome, text: &str) {
    let leaked = CString::new(text).unwrap_or_default();
    outcome.message = leaked.into_raw();
}

// ---------------------------------------------------------------------------
// gear.rotary_drive@1.0 —— 恒速驱动(成员级)
// ---------------------------------------------------------------------------

/// `gear.rotary_drive@1.0` —— 成员级:θ ← θ + ω·dt(恒速;ω 由成员变量给)。
/// * 读集:`theta@member` `omega@member`;写集:`theta@member`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_gear_rotary_drive(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let theta_slot = match view.find_read("theta") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let omega_slot = match view.find_read("omega") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let write_theta = match view.find_write("theta") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let dt = view.step();
    for target in 0..view.target_count() {
        let theta = match view.read_value(theta_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let omega = match view.read_value(omega_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if view.write_value(write_theta, target, theta + omega * dt).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// gear.mesh_contact@1.0 —— 啮合接触(pair 作用域;一步延迟)
// ---------------------------------------------------------------------------

/// `gear.mesh_contact@1.0` —— pair 作用域(`gear1,gear2`):读两轮属性与**上一帧**转角,
/// 写对级量(相位/接触点/法向力/压力/接触比)。
///
/// * 读集(member):`theta` `z` `module` `pressure_angle` `profile_shift` `face_width`
///   `young_modulus` `poisson` `drive_torque`;读集(pair):`theta_used`(自读,滞后寄存器);
/// * 写集(pair):`mesh_phase` `contact_s` `contact_x` `contact_y` `normal_force`
///   `rho_prime` `p_max` `eps_alpha` `contact_stiffness` `theta_used`;
/// * **一步延迟**:相位由 `theta_used` 的**旧值**算;算完把当前 θ 写进 `theta_used`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_gear_mesh_contact(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.target_count() == 0 {
        return ext::SIMSPACE_ERR_NO_WINDOW_DATA;
    }
    // 槽位(名字唯一;pair 作用域里 member 读槽由框架排成两片)
    let slots = |name: &str| -> Result<usize, i32> {
        view.find_read(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
    };
    let theta_slot = match slots("theta") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let z_slot = match slots("z") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let module_slot = match slots("module") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let alpha_slot = match slots("pressure_angle") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let x_slot = match slots("profile_shift") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let width_slot = match slots("face_width") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let e_slot = match slots("young_modulus") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let nu_slot = match slots("poisson") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let torque_slot = match slots("drive_torque") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let theta_used_slot = match slots("theta_used") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let wslot = |name: &str| -> Result<usize, i32> {
        view.find_write(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_WRITE)
    };
    let w_phase = match wslot("mesh_phase") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_s = match wslot("contact_s") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_x = match wslot("contact_x") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_y = match wslot("contact_y") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_force = match wslot("normal_force") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_rho = match wslot("rho_prime") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_p = match wslot("p_max") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_eps = match wslot("eps_alpha") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_k = match wslot("contact_stiffness") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_used = match wslot("theta_used") {
        Ok(v) => v,
        Err(code) => return code,
    };

    for target in 0..view.target_count() {
        // ★ 两片布局(member 级读槽):先所有目标的第一个成员,再第二个。
        //   (与 le_v1::member_offset 同一约定。)
        let count = view.target_count();
        let slice = |slot: usize, which: usize| -> Result<f64, i32> {
            let index = if which == 0 { target } else { count + target };
            view.read_value(slot, index)
        };
        let theta1 = match slice(theta_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let theta2 = match slice(theta_slot, 1) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let z1 = match slice(z_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let z2 = match slice(z_slot, 1) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let module = match slice(module_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let alpha = match slice(alpha_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let x1 = match slice(x_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let x2 = match slice(x_slot, 1) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let width = match slice(width_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let e1 = match slice(e_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let e2 = match slice(e_slot, 1) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let nu1 = match slice(nu_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let nu2 = match slice(nu_slot, 1) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let torque = match slice(torque_slot, 0) {
            Ok(v) => v,
            Err(code) => return code,
        };
        // ★ 一步延迟:用 **旧**的 theta_used 算相位;旧值取不到(首步)⇒ 用 0。
        let theta_used_old = match view.read_value(theta_used_slot, target) {
            Ok(v) => v,
            // 首步还没写过 ⇒ 视为 0(自读自写量,装载期允许初值)
            Err(_) => 0.0,
        };
        // θ2 由运动学比给(θ2 = −θ1·z1/z2;外啮合反向)—— 交叉核对用,不进相位:
        let kinematic_theta2 = -theta1 * z1 / z2.max(1.0);
        let _ = (theta2, kinematic_theta2);
        let geo = mesh_geometry(z1, z2, module, alpha, x1, x2);
        let phase = mesh_phase_of(theta_used_old, z1);
        let (s, phase) = contact_position(phase, &geo);
        let (cx, cy) = contact_point(s, module * z1 / 2.0, &geo);
        let f_n = normal_force(torque, geo.rb1);
        let r_prime = rho_prime_at(s, &geo);
        let (_b, p_max) = hertz_pressure(f_n, width, r_prime, e1, nu1, e2, nu2);

        // 写对级量(写槽按 target 序;pair 作用域每目标一片)
        if view.write_value(w_phase, target, phase).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_s, target, s).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_x, target, cx).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_y, target, cy).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_force, target, f_n).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_rho, target, r_prime).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_p, target, p_max).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if view.write_value(w_eps, target, geo.eps_alpha).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        // ★ 接触刚度:**接口未接**(P1 未就绪)⇒ 恒 0,消费方不得使用
        //   (docs/design/model-library/gear-mesh.md §5 unsupported 表)。
        if view.write_value(w_k, target, 0.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        // 滞后寄存器:把**当前**角存起来,给下一步用(一步延迟纪律,C6)。
        if view.write_value(w_used, target, theta1).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// 判据(pair 作用域;三态结论 + 见证点,与 le.abs_criterion 同套路)
// ---------------------------------------------------------------------------

/// 通用"越小越好"判据体:`value ≤ threshold ⇒ 成立`。
unsafe fn criterion_below(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
    quantity_note: &str,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() == 0 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let (name, _) = view.read_ref(0);
    let value = match view.read_value(0, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };
    let threshold = match params
        .get("threshold")
        .and_then(|item| item.get("value"))
        .and_then(|value| value.as_f64())
    {
        Some(value) => value,
        None => return ext::SIMSPACE_ERR_BAD_RESULT,
    };
    let margin = threshold - value;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if value <= threshold { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(margin),
                "margin_saturated" => Json::Bool(false),
                "note" => Json::from_str(quantity_note),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `gear.mesh_ok@1.0` —— 啮合是否成立:`eps_alpha@pair ≥ 1`(KHK §3.3:ε_α 是啮合线
/// 路径长 / 基圆齿距,实践上 ε_α ≥ 1;判据写成 margin = ε_α − 1 ≥ 0)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_gear_mesh_ok(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() == 0 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let (name, _) = view.read_ref(0);
    let eps = match view.read_value(0, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let margin = eps - 1.0;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if margin >= 0.0 { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(eps),
                "threshold" => Json::from_f64(1.0),
                "margin" => Json::from_f64(margin),
                "margin_saturated" => Json::Bool(margin < 1e-12),
                "note" => Json::from_str("接触比 ε_α ≥ 1(KHK Gears · Gear Technical Reference §3.3;表 3.1 引 JIS B 1701-2:1999);marginsaturated ⇒ 刚好连续啮合的边界"),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `gear.contact_pressure_ok@1.0` —— `p_max@pair ≤ threshold`。
/// ★ **阈值性质必须写清**:threshold 用 S45C **抗拉强度下限 690 N/mm²**
/// (KHK Gear Materials 表 9.1)作**代理上限** ⇒ 结论只说明"没超过抗拉强度量级",
/// **不等于接触安全**(许用接触压力尚无权威出处;见 fidelity.json
/// contact_pressure_below_tensile_ok 的同口径声明)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_gear_contact_pressure_ok(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    unsafe {
        criterion_below(
            ctx,
            outcome,
            "代理上限(KHK Gear Materials 表 9.1:S45C 抗拉强度下限 690 N/mm²)—— 只说明未超抗拉强度量级,不等于接触安全",
        )
    }
}

// ---------------------------------------------------------------------------
// 测试:纯物理对拍 + **真实装载空间文件跑内核**(不经 lib.rs/fixtures.rs ——
//   在测试里自己把注册项追加进 Registry,接线语义与 fixtures.rs 的那四行一致)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::envelope;
    use crate::fixtures;
    use crate::ext::Registry;

    const ALPHA: f64 = 20.0 * std::f64::consts::PI / 180.0;
    /// 权威出处(KHK §3.3/§3.5,表 3.1 引 JIS B 1701-2:1999)
    const SRC_KHK: &str = "KHK Gears · Gear Technical Reference (khkgears.net; 表 3.1 引 JIS B 1701-2:1999)";

    fn geo_fixture() -> MeshGeometry {
        // 夹具对:z=17/43,m=2 mm,α=20°,x=0(与空间文件一致)
        mesh_geometry(17.0, 43.0, 0.002, ALPHA, 0.0, 0.0)
    }

    #[test]
    fn z_min_matches_khk() {
        // KHK §3.5:α=20° ⇒ 不根切最少齿数 17.10(ha*=1)⇒ 实践取 17
        let z = z_min(1.0, ALPHA);
        assert!((z - 17.10).abs() < 5e-3, "z_min = {z}");
        assert!((z - 17.097).abs() < 1e-3, "z_min 精确值 {z}");
    }

    #[test]
    fn eps_alpha_matches_python_mirror() {
        // 与 tools/gear_design.py::mesh_analysis 同式的镜像值(z=17/43,m=2 mm,α=20°,x=0,
        // ra = r + m(标准齿 ha*=1)):
        // a=60 mm;pb=5.904262868 mm;t1p=5.814342437 mm;pt2=14.706866163 mm;
        // √(ra1²−rb1²)=10.286232447 mm ⇒ pa=4.471890011 mm;√(ra2²−rb2²)=19.806360401 mm
        // ⇒ pr=5.099494238 mm;ε_α = 1.621097242(Python 镜像实算;benchmark_gear_mesh.py G2 同源)
        let g = geo_fixture();
        assert!((g.a - 0.060).abs() < 1e-12);
        assert!((g.base_pitch - 0.005904262868187098).abs() < 1e-12);
        assert!(
            (g.t1p - 0.005814342436536369).abs() < 1e-12,
            "t1p = {}",
            g.t1p
        );
        assert!(
            (g.pt2 - 0.014706866163003756).abs() < 1e-12,
            "pt2 = {}",
            g.pt2
        );
        assert!(
            (g.path_of_approach - 0.004471890011221543).abs() < 1e-12,
            "pa = {}",
            g.path_of_approach
        );
        assert!(
            (g.path_of_recess - 0.005099494238051875).abs() < 1e-12,
            "pr = {}",
            g.path_of_recess
        );
        assert!(
            (g.eps_alpha - 1.6210972415955986).abs() < 1e-9,
            "ε_α = {}(镜像 1.621097242)",
            g.eps_alpha
        );
        // 接触比 ≥ 1 的判据边界(权威:实践上 ε_α ≥ 1)
        assert!(g.eps_alpha >= 1.0);
    }

    #[test]
    fn hertz_matches_authority_case() {
        // 权威②:Kang et al. 2023(Machines 11(2)150)式(27)/(30):
        //   b_r=23 mm vs f_r=15 mm ⇒ R'=9.07894737 mm;E=210 GPa ν=0.30 ⇒
        //   E'=E/(2(1−ν²))=1.15384615e11 Pa;F=1000 N、l=20 mm ⇒
        //   b=7.07756485e-5 m、σ_max=4.49744924e8 Pa(hertz.rs 单元测试同源)
        let r_prime = hertz::relative_radius(0.023, 0.015);
        let (b, p) = hertz_pressure(1000.0, 0.020, r_prime, 210e9, 0.30, 210e9, 0.30);
        assert!((b - 7.07756485e-5).abs() <= 7.07756485e-5 * 1e-8, "b = {b:e}");
        assert!((p - 4.49744924e8).abs() <= 4.49744924e8 * 1e-8, "p_max = {p:e}");
    }

    #[test]
    fn contact_point_at_pitch_is_on_line_of_centers_offset() {
        // 节点处(s = t1p)接触点应与节点 P 重合(契约节的方向约定下 d=0)
        let g = geo_fixture();
        let (x, y) = contact_point(g.t1p, 0.002 * 17.0 / 2.0, &g);
        assert!((x - 0.017).abs() < 1e-12 && y.abs() < 1e-12);
        // 节点处的相对曲率半径 = a·sinα_w 的串并联 ≈ r1·sinα(口径交叉核对)
        let r_prime_pitch = rho_prime_at(g.t1p, &g);
        let r1 = 0.002 * 17.0 / 2.0;
        let r2 = 0.002 * 43.0 / 2.0;
        let expect = hertz::relative_radius(r1 * ALPHA.sin(), r2 * ALPHA.sin());
        assert!(
            (r_prime_pitch - expect).abs() < 1e-15,
            "节点 R' 两种口径不一致:{r_prime_pitch} vs {expect}"
        );
    }

    #[test]
    fn phase_wraps_per_tooth_pitch() {
        // 相位以小轮齿距角 2π/z1 为周期:θ = 0 与 θ = 2π/z1 同相位
        let p0 = mesh_phase_of(0.0, 17.0);
        let p1 = mesh_phase_of(2.0 * std::f64::consts::PI / 17.0, 17.0);
        assert!(p0.abs() < 1e-12 && (p1 - p0).abs() < 1e-12);
    }

    /// **真实装载 + 真跑**:把本文件的四个注册项追加进内核注册表(与 fixtures.rs
    /// 待接线的那四行**逐字一致**)⇒ 装载空间文件 ⇒ 跑内核 ⇒ 出判定。
    #[test]
    fn space_loads_and_runs() {
        let text = include_str!(
            "../../../apps/laser-engraver/space/gear-train-A-mesh.json"
        );
        let request = json::parse(&format!(
            r#"{{"space_id":"gear-train-A-mesh","definition":{},"steps":200,"probes":["state_records"]}}"#,
            text
        ))
        .expect("请求(空间文件内嵌)是合法 JSON");
        let mut registry = fixtures::make_registry();
        // ★ 与 fixtures.rs 待接线的四行**逐字一致**(接线后这几行可删,语义不变)
        type Fn = unsafe extern "C" fn(*const SimspaceCallCtx, *mut SimspaceOutcome) -> i32;
        let table: [(&str, i32, Fn); 4] = [
            ("gear.rotary_drive", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_gear_rotary_drive),
            ("gear.mesh_contact", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_gear_mesh_contact),
            ("gear.mesh_ok", ext::SIMSPACE_CALL_CRITERION, simspace_fx_gear_mesh_ok),
            ("gear.contact_pressure_ok", ext::SIMSPACE_CALL_CRITERION, simspace_fx_gear_contact_pressure_ok),
        ];
        for (id, kind, func) in table {
            registry.register(sim_reg(id, "1.0", kind, func));
        }
        // 跑两遍,各出一条判定(判据按请求的 judge 段选一)
        let mut all_conclusions: Vec<(String, String)> = Vec::new();
        for criterion in ["mesh_ok", "contact_pressure_ok"] {
            let judged = json::parse(&format!(
                r#"{{"space_id":"gear-train-A-mesh","definition":{},"steps":200,"judge":{{"criterion":"{}","targets":["gear_pair"]}}}}"#,
                text, criterion
            ))
            .expect("请求是合法 JSON");
            let envelope = envelope::run_request_with(&judged, &registry);
            assert_eq!(
                envelope.get("status").and_then(|v| v.as_str()),
                Some("normal"),
                "装载/运行失败({}):{}",
                criterion,
                json::to_string_pretty(&envelope)
            );
            let records = envelope.get("records").and_then(|v| v.as_arr()).unwrap();
            assert_eq!(records.len(), 1, "{} 应出一条判定", criterion);
            for r in records {
                all_conclusions.push((
                    r.get("witness")
                        .and_then(|w| w.get("target"))
                        .and_then(|t| t.as_str())
                        .unwrap_or("")
                        .to_string(),
                    r.get("conclusion")
                        .and_then(|c| c.as_str())
                        .unwrap_or("")
                        .to_string(),
                ));
            }
        }
        for (target, conclusion) in &all_conclusions {
            assert_eq!(conclusion, "成立", "判据 {target} 不成立(全部结论见 all_conclusions)");
        }
    }

    fn sim_reg(
        id: &str,
        version: &str,
        kind: i32,
        func: unsafe extern "C" fn(*const SimspaceCallCtx, *mut SimspaceOutcome) -> i32,
    ) -> crate::ext::Registration {
        crate::ext::Registration {
            id: id.to_string(),
            version: version.to_string(),
            kind,
            func,
            summary: String::new(),
        }
    }
}
