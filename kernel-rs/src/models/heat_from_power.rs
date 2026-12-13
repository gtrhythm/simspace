//! **摩擦生热原语**(`heat.from_power@1.0`)—— 物理模型库 · thermal 域的
//! 「**功率 → 温升**」这条链(此前库里只有 `le.laser_heat@1.0` 的**一阶热滞后 + 降额**,
//! **没有**"功率进、温升出"这条)。
//!
//! ## 定位(为什么是这个缺口)
//!
//! 任务书给的是**多物理耦合组合件**:宏观运动 + 摩擦损失 + 摩擦生热 + 弹性形变。
//! 前两件库里已有(`le.gcode_motion` / `gear.rotary_drive` 给滑移速度;
//! `asm.friction` 给 μ 与滑移累积;`mech.gear_ratio` / `mech.bend_loss` 给传动损耗),
//! 弹性形变只有**接触点层面**的 `contact.stiffness`(k = πE′L/2,见
//! [`contact_stiffness.rs`](./contact_stiffness.rs)),
//! **缺的正是中间那一步**:摩擦功 → 温升。本文件补这一条。
//!
//! ## 律(唯一的新内容)
//!
//! ```text
//! ΔT = P · dt / (m · c)
//! ```
//!
//! * `P` [W] —— 进入该节点的**净热功率**(摩擦生热为正;允许负 = 散热);
//! * `m` [kg] —— 节点的**等效质量**;
//! * `c` [J/(kg·K)] —— **比热**;
//! * `dt` [s] —— 步长;
//! * `ΔT` [K] —— 一步的温升。
//!
//! ★ **这套装机代数不是新的**:本仓库**已有同一套能量平衡**——`conf.air_flow@1.0`
//!   (规格 [`../../../../conformance/fixtures.md`](../../../../conformance/fixtures.md) §7.3)
//!   的 `temp_rise += air_dt · core_heat / (ρ · path_flow · cp)`
//!   = `ΔT = P·dt/(ṁ·cp)`(对**流动介质**:ṁ = ρ·Q)。
//!   ⇒ 本条目把它用到**固体节点**上:流动介质把质量**带走**(ṁ 是流率),
//!   固体节点把质量**留在原地**(m 是节点质量)⇒ 分母从 `ṁ·cp` 变成 `m·c`,
//!   并且**没有对流项**(没有"上一帧的温升被流出去"这一项)⇒ 节点温度是**累积量**。
//!   出处:**derived(本仓库自有的能量平衡口径)· 固体节点的特化不是文献权威**。
//!
//! ★ **量纲口径**(`kernel-rs/src/units.rs`):`W = kg·m²/s³`、`J = kg·m²/s²`、`K` 是基单位
//!   ⇒ `P·dt/(m·c) = (kg·m²/s³·s)/(kg·(J/(kg·K))) = J/(J/K) = K` ✓ **量纲自洽**。
//!
//! ★ **常数热容 ⇒ 每步精确**:本条目假定 `m`、`c` 在一步内不变(集中参数)
//!   ⇒ 恒定功率下 `T(t) = T₀ + P·t/(m·c)` 是**精确的解析闭式**(不是一阶近似)⇒ 可对拍。
//!
//! ## 反馈圈(μ(T) ↔ T ↔ P_f)与**一步延迟**(MODEL.md §0 C6)
//!
//! 真实耦合是:`T ↑ ⇒ μ(T) ↓ ⇒ P_f ↓ ⇒ T 涨得慢`。这条圈在框架里**必然成环**
//! (装载期 `DEPENDENCY_CYCLE`)⇒ 按 C6 必须**折进一个 pair 作用域行为 + 一步延迟**。
//! 本文件的做法(与 `apps/laser-engraver/space/gear-train-A-mesh.json` 的 `theta_used` 同构):
//!
//! * 温度 `temp@pair` 是**状态量,自读自写**;
//! * **滞后寄存器** `temp_lag@pair` 在本帧末写入"本帧算出的温度",
//!   下一帧开头读它算 μ ⇒ **μ 的输入永远落后温度整整一帧**;
//! * 于是依赖图上"读 temp_lag(旧) → 写 temp(新)"**不构成环**。
//!
//! ★ **代价(诚实记账,见 `docs/design/model-library/joint-coupling.md`)**:
//!   一步延迟 = **数值滞后**(μ 落后真实温度一帧)+ **数值扩散**(反馈被抹平)。
//!   ⇒ 本模型**不是瞬时耦合**;瞬时耦合**未覆盖**。
//!
//! ## 显式不支持
//!
//! * 冲击 / 换向瞬态(手册 §6 D-5);
//! * 结构挠曲与载荷分配(轴/梁的柔度 ⇒ k 只有**接触点层面**的 `contact.stiffness`);
//! * EHL 润滑(流体膜的承载与摩擦);热传导/对流(节点与外界之间**没有热阻**,只有内生功率);
//! * 真实 μ(T) 的温度依赖 —— 本条目给的是**线性代理**,系数是**模型设定**,标 derived。
//!
//! ## 接线(需要 lead 落的行,本文件不改共享文件)
//!
//! ```text
//! // kernel-rs/src/models/mod.rs: pub mod heat_from_power;      ← 本次已加(唯一一行)
//! // kernel-rs/src/fixtures.rs make_registry() 的 entries 表追加:
//! ("heat.from_power", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::heat_from_power::simspace_fx_heat_from_power),
//! ```
//!
//! 空间:`apps/laser-engraver/space/joint-friction-heat.json`
//! (四角色挂在一个成员对上:宏观运动 → 摩擦 → 接触力 → 生热)。

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::{self, Json};

// ---------------------------------------------------------------------------
// 纯物理(无 ABI;Python 镜像 tools/validate/benchmark_joint.py 逐式对应)
// ---------------------------------------------------------------------------

/// 模型条目身份(模型库 catalog 用;kind=primitive · tier=T2 · domain=thermal · scope=pair)。
pub const MODEL_ID: &str = "heat.from_power";
pub const MODEL_VERSION: &str = "1.0";

/// **温升原语**:`ΔT = P·dt/(m·c)`(常数热容 ⇒ 每步精确)。
///
/// * `power_w` [W]:进入节点的净热功率(**允许为负** = 散热;符号约定:正 = 进热);
/// * `mass_kg` [kg]:节点的等效质量(必须 > 0);
/// * `specific_heat` [J/(kg·K)]:比热(必须 > 0);
/// * `dt_s` [s]:步长(必须 ≥ 0;dt = 0 ⇒ ΔT = 0)。
///
/// ★ **退化/非物理输入一律 `Err`(不编数)**:`m ≤ 0`、`c ≤ 0`、`dt < 0`、非有限数。
pub fn temperature_rise(
    power_w: f64,
    mass_kg: f64,
    specific_heat: f64,
    dt_s: f64,
) -> Result<f64, String> {
    if !mass_kg.is_finite() || !(mass_kg > 0.0) {
        return Err("等效质量必须为正且有限(否则热容 m·c 无定义)".to_string());
    }
    if !specific_heat.is_finite() || !(specific_heat > 0.0) {
        return Err("比热必须为正且有限(否则热容 m·c 无定义)".to_string());
    }
    if !power_w.is_finite() {
        return Err("功率不是有限数".to_string());
    }
    if !dt_s.is_finite() || dt_s < 0.0 {
        return Err("步长必须非负且有限".to_string());
    }
    let rise = power_w * dt_s / (mass_kg * specific_heat);
    if !rise.is_finite() {
        return Err("温升不是有限数(数值不可判)".to_string());
    }
    Ok(rise)
}

/// **一阶热容节点走一步**的结果(全部 SI)。
#[derive(Debug, Clone, Copy)]
pub struct HeatStep {
    /// 步前的节点温度(K)
    pub temperature_before: f64,
    /// 步后的节点温度(K)
    pub temperature_after: f64,
    /// 一步的温升(K)= `P·dt/(m·c)`
    pub rise: f64,
    /// 这一步进账的能量(J)= `P·dt`
    pub energy_in: f64,
    /// 节点热容(J/K)= `m·c`
    pub heat_capacity: f64,
}

/// **一阶热容节点走一步**:读旧温度、加温升、给出能量账。
///
/// 恒等式(能量自检):`energy_in == heat_capacity · rise`(浮点意义下)。
pub fn integrate_heat_step(
    temperature_k: f64,
    power_w: f64,
    mass_kg: f64,
    specific_heat: f64,
    dt_s: f64,
) -> Result<HeatStep, String> {
    if !temperature_k.is_finite() {
        return Err("节点温度不是有限数".to_string());
    }
    let rise = temperature_rise(power_w, mass_kg, specific_heat, dt_s)?;
    let heat_capacity = mass_kg * specific_heat;
    Ok(HeatStep {
        temperature_before: temperature_k,
        temperature_after: temperature_k + rise,
        rise,
        energy_in: power_w * dt_s,
        heat_capacity,
    })
}

/// **有效摩擦系数**(温度依赖):`μ_eff = μ_base + β·(T − T_ref)`。
///
/// * `mu_base` —— 基准摩擦系数(库里 `asm.friction@1.0` 的 `target_friction` 口径:
///   接触时取目标摩擦,**不接触时为 0**);
/// * `mu_temp_coeff` β [1/K] —— **温度敏感系数**;
/// * `temp_k` —— 该 μ 所对应的温度(K);
/// * `temp_ref_k` —— 参考温度(K)(β 在此温度处为零效应)。
///
/// ★ **无接触 ⇒ 无摩擦界面 ⇒ 温度修正不适用**:`mu_base ≤ 0` 时返回 0
///   (不做"负摩擦系数 ⇒ 负功率 ⇒ 制冷"那种胡话)。
///
/// ★ **derived · 出处待核**:真实的 μ(T) 取决于润滑状态、材料与表面,不是常数,
///   也没有一个可引的"标准曲线"⇒ 本条目只给一个**线性代理**,
///   **系数是模型设定**,不主张任何权威出处。
///   (与 `contact.stiffness` 的 δ/k 同款记账:derived 就写 derived。)
pub fn friction_coefficient(
    mu_base: f64,
    mu_temp_coeff: f64,
    temp_k: f64,
    temp_ref_k: f64,
) -> f64 {
    if mu_base <= 0.0 {
        return 0.0;
    }
    mu_base + mu_temp_coeff * (temp_k - temp_ref_k)
}

/// **摩擦功率**:`P_f = μ_eff · N · |v_slip|`(W;**恒为非负** ⇒ 摩擦只会生热)。
///
/// * `mu_eff` —— 有效摩擦系数(无量纲);
/// * `normal_force` N —— 法向接触力(来自 `N = k·δ`);
/// * `slip_speed` m/s —— **滑移速度**(相对滑动速度;取绝对值 ⇒ 方向无关)。
pub fn friction_power(mu_eff: f64, normal_force: f64, slip_speed: f64) -> f64 {
    mu_eff * normal_force * slip_speed.abs()
}

/// **接触力**:`N = k·δ`(k 取 `contact.stiffness` 的 `k = πE′L/2`)。
///
/// * `stiffness` k [N/m] —— 接触刚度(`contact.stiffness` 的闭式);
/// * `approach` δ [m] —— 法向压平量(局部口径:`δ = 2F/(πE′L)`)。
///
/// ★ 口径提醒:`contact.stiffness` 给的是**局部压平刚度**(不含结构柔度)
///   ⇒ 这里的 N 是**接触点层面**的力,**不是**轴/梁挠曲后的载荷分配结果。
pub fn contact_force(stiffness: f64, approach: f64) -> f64 {
    stiffness * approach
}

// ---------------------------------------------------------------------------
// 扩展面(heat.from_power@1.0 —— pair 作用域:摩擦生热 + μ(T) 反馈)
// ---------------------------------------------------------------------------

fn set_result(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.result_json = leaked.into_raw();
}

fn set_message(outcome: &mut SimspaceOutcome, text: &str) {
    let leaked = CString::new(text).unwrap_or_default();
    outcome.message = leaked.into_raw();
}

/// `heat.from_power@1.0` —— **成员对级**:摩擦生热(功率 → 温升)+ μ(T) 反馈(一步延迟)。
///
/// * 读集(member):`cmd_vel`(两片:两个成员的滑移速度 ⇒ 差值 = 相对滑移速度);
///   读集(pair):`friction_coeff` `normal_force` `temp` `temp_lag` `mass`
///   `specific_heat` `temp_ref` `mu_temp_coeff` `pair_role`;
/// * 写集(pair):`temp` `temp_rise` `friction_power` `mu_eff` `temp_lag`。
///
/// 逐步语义:
/// ① `v_slip = |cmd_vel(a) − cmd_vel(b)|`(成员对作用域里读成员级量 ⇒ 两片);
/// ② `μ_eff = μ_base + β·(T_lag − T_ref)` —— ★ **用滞后寄存器里的温度(上一帧末)**;
/// ③ `P_f = μ_eff·N·|v_slip|`(N 来自 `asm.contact_eval`,μ_base 来自 `asm.friction`);
/// ④ `ΔT = P_f·dt/(m·c)`;
/// ⑤ `T ← T + ΔT`;`temp_lag ← T`(本帧末发布 ⇒ 下一帧的 μ 用它 ⇒ **落后一帧**)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_heat_from_power(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let read = |name: &str| -> Result<usize, i32> {
        view.find_read(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
    };
    let write = |name: &str| -> Result<usize, i32> {
        view.find_write(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_WRITE)
    };
    let vel_slot = match read("cmd_vel") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let mu_slot = match read("friction_coeff") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let force_slot = match read("normal_force") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let temp_slot = match read("temp") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let lag_slot = match read("temp_lag") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let mass_slot = match read("mass") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let heat_slot = match read("specific_heat") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let ref_slot = match read("temp_ref") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let beta_slot = match read("mu_temp_coeff") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_temp = match write("temp") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_rise = match write("temp_rise") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_power = match write("friction_power") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_mu = match write("mu_eff") {
        Ok(v) => v,
        Err(code) => return code,
    };
    let w_lag = match write("temp_lag") {
        Ok(v) => v,
        Err(code) => return code,
    };

    let dt = view.step();
    let count = view.target_count();
    for target in 0..count {
        // ★ 成员对作用域里读成员级量 ⇒ **两片**(先第一个成员,再第二个)。
        let vel_a = match view.read_value(vel_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let vel_b = match view.read_value(vel_slot, count + target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let mu_base = match view.read_value(mu_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let normal_force = match view.read_value(force_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let temperature = match view.read_value(temp_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let temperature_lag = match view.read_value(lag_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let mass = match view.read_value(mass_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let specific_heat = match view.read_value(heat_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let temp_ref = match view.read_value(ref_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let mu_temp_coeff = match view.read_value(beta_slot, target) {
            Ok(v) => v,
            Err(code) => return code,
        };

        // ① 相对滑移速度(两片之差 ⇒ 与成员的先后无关)
        let slip_speed = (vel_a - vel_b).abs();
        // ② 有效摩擦系数:**用滞后寄存器里的温度**(落后一帧;C6)
        let mu_eff = friction_coefficient(mu_base, mu_temp_coeff, temperature_lag, temp_ref);
        if !mu_eff.is_finite() {
            set_message(&mut *outcome, "有效摩擦系数不是有限数");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if mu_eff < 0.0 {
            set_message(&mut *outcome, "有效摩擦系数为负(μ(T) 的温度系数取反了?)⇒ 不可判");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        // ③ 摩擦功率
        let power = friction_power(mu_eff, normal_force, slip_speed);
        // ④ 温升(退化输入 ⇒ Err 不编数)
        let rise = match temperature_rise(power, mass, specific_heat, dt) {
            Ok(value) => value,
            Err(reason) => {
                set_message(&mut *outcome, &reason);
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
        };
        let temperature_after = temperature + rise;
        // ⑤ 写回(统一写,写掩码必须全置位)
        if view.write_value(w_temp, target, temperature_after).is_err()
            || view.write_value(w_rise, target, rise).is_err()
            || view.write_value(w_power, target, power).is_err()
            || view.write_value(w_mu, target, mu_eff).is_err()
            // ★ 滞后寄存器:发布**本帧末**的温度 ⇒ 下一帧的 μ 用它(落后一帧)
            || view.write_value(w_lag, target, temperature_after).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// 测试:① 解析闭式对照 · ② 零功率 · ③ 退化输入 · ④ 能量自检 ·
//       ⑤ μ(T) 滞后闭环的**仿射递推闭式** · ⑥ 空间文件真装载真跑
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::envelope;
    use crate::fixtures;
    use crate::ext::Registry;

    const TOL_REL: f64 = 1e-12;

    /// 对拍用的算例参数(与 `tools/validate/benchmark_joint.py` **逐字同源**)。
    const CASE_POWER_W: f64 = 12.5;
    const CASE_MASS_KG: f64 = 0.02;
    const CASE_HEAT_J_PER_KG_K: f64 = 460.0;
    const CASE_DT_S: f64 = 1.0e-3;
    const CASE_STEPS: usize = 2000;

    /// μ(T) 滞后闭环算例(与 benchmark 同源)。
    const CASE_MU_BASE: f64 = 0.15;
    const CASE_MU_BETA: f64 = -1.0e-2;
    /// **强温度耦合**算例的 β(让「一步延迟」的效应可分辨;见 `bench_emit_rows` 的说明)。
    const CASE_STRONG_BETA: f64 = -0.5;
    const CASE_T_REF_K: f64 = 293.15;
    const CASE_T0_K: f64 = 293.15;
    const CASE_FORCE_N: f64 = 108.84743764638598;
    const CASE_SLIP_M_PER_S: f64 = 0.05;

    /// ★ **① 恒定功率下 T 线性上升**(解析对照:`T(t) = T₀ + P·t/(m·c)`)。
    #[test]
    fn constant_power_rises_linearly_against_closed_form() {
        let mut temperature = CASE_T0_K;
        for _ in 0..CASE_STEPS {
            let step = integrate_heat_step(
                temperature,
                CASE_POWER_W,
                CASE_MASS_KG,
                CASE_HEAT_J_PER_KG_K,
                CASE_DT_S,
            )
            .expect("合法输入应可算");
            temperature = step.temperature_after;
        }
        let t = CASE_DT_S * CASE_STEPS as f64;
        let closed = CASE_T0_K + CASE_POWER_W * t / (CASE_MASS_KG * CASE_HEAT_J_PER_KG_K);
        assert!(
            (temperature - closed).abs() <= closed.abs() * TOL_REL,
            "恒定功率下温升应等于解析闭式 {closed},实得 {temperature}"
        );
    }

    /// ★ **② 零功率 ⇒ 温度不变**。
    #[test]
    fn zero_power_leaves_temperature_untouched() {
        let mut temperature = CASE_T0_K;
        for _ in 0..CASE_STEPS {
            let step = integrate_heat_step(
                temperature,
                0.0,
                CASE_MASS_KG,
                CASE_HEAT_J_PER_KG_K,
                CASE_DT_S,
            )
            .expect("零功率是合法输入");
            assert_eq!(step.rise, 0.0, "零功率 ⇒ 温升必须是 0");
            temperature = step.temperature_after;
        }
        assert_eq!(temperature, CASE_T0_K, "零功率 ⇒ 温度不变");
    }

    /// ★ **③ 非法输入 ⇒ 报错不给数**(c ≤ 0、m ≤ 0、dt < 0、非有限数)。
    #[test]
    fn illegal_inputs_are_refused_not_answered() {
        // c ≤ 0
        assert!(temperature_rise(10.0, 1.0, 0.0, 0.1).is_err());
        assert!(temperature_rise(10.0, 1.0, -460.0, 0.1).is_err());
        // m ≤ 0
        assert!(temperature_rise(10.0, 0.0, 460.0, 0.1).is_err());
        assert!(temperature_rise(10.0, -1.0, 460.0, 0.1).is_err());
        // dt < 0 / 非有限
        assert!(temperature_rise(10.0, 1.0, 460.0, -0.1).is_err());
        assert!(temperature_rise(f64::NAN, 1.0, 460.0, 0.1).is_err());
        assert!(temperature_rise(10.0, f64::INFINITY, 460.0, 0.1).is_err());
        // 合法边界:dt = 0 ⇒ ΔT = 0(不是错)
        assert_eq!(temperature_rise(10.0, 1.0, 460.0, 0.0).expect("dt=0 合法"), 0.0);
    }

    /// ★ **④ 能量自检**:`P·dt == m·c·ΔT`(逐步都成立)。
    #[test]
    fn energy_balance_holds_step_by_step() {
        let step = integrate_heat_step(
            CASE_T0_K,
            CASE_POWER_W,
            CASE_MASS_KG,
            CASE_HEAT_J_PER_KG_K,
            CASE_DT_S,
        )
        .expect("合法输入应可算");
        assert!(
            (step.energy_in - step.heat_capacity * step.rise).abs()
                <= step.energy_in.abs() * TOL_REL,
            "能量不守恒:{} vs {}",
            step.energy_in,
            step.heat_capacity * step.rise
        );
    }

    /// ★ **⑤ μ(T) 滞后闭环 ⇒ 仿射递推的**解析闭式**。
    ///
    /// 递推(一步延迟:`μ_n` 用 `T_{n-1}`):
    /// ```text
    /// μ_n = μ_base + β·(T_{n-1} − T_ref)
    /// T_n = T_{n-1} + γ·μ_n ,  γ = N·|v|·dt/(m·c)
    /// ```
    /// ⇒ 仿射:`T_n = a·T_{n-1} + b`,`a = 1 + γβ`、`b = γ(μ_base − β·T_ref)`
    /// ⇒ 不动点 `T_* = T_ref − μ_base/β` ⇒ **闭式** `T_n = T_* + (T₀ − T_*)·a^n`。
    #[test]
    fn lagged_mu_loop_matches_affine_closed_form() {
        let gamma = CASE_FORCE_N * CASE_SLIP_M_PER_S * CASE_DT_S
            / (CASE_MASS_KG * CASE_HEAT_J_PER_KG_K);
        let a = 1.0 + gamma * CASE_MU_BETA;
        let fixed = CASE_T_REF_K - CASE_MU_BASE / CASE_MU_BETA;
        let closed = fixed + (CASE_T0_K - fixed) * a.powi(CASE_STEPS as i32);

        // 逐帧复算(与扩展面同一套代数:μ 用**上一帧末**的温度)
        let mut temperature = CASE_T0_K;
        let mut lag = CASE_T0_K;
        let mut energy = 0.0;
        let mut mu_last = 0.0;
        for _ in 0..CASE_STEPS {
            let mu_eff = friction_coefficient(CASE_MU_BASE, CASE_MU_BETA, lag, CASE_T_REF_K);
            let power = friction_power(mu_eff, CASE_FORCE_N, CASE_SLIP_M_PER_S);
            let step = integrate_heat_step(
                temperature,
                power,
                CASE_MASS_KG,
                CASE_HEAT_J_PER_KG_K,
                CASE_DT_S,
            )
            .expect("合法输入应可算");
            energy += step.energy_in;
            temperature = step.temperature_after;
            lag = step.temperature_after;
            mu_last = mu_eff;
        }
        assert!(
            (temperature - closed).abs() <= closed.abs() * 1e-10,
            "滞后闭环应落在仿射递推闭式 {closed} 上,实得 {temperature}"
        );
        // 能量守恒(闭环):ΣP·dt == m·c·(T_n − T₀)
        let energy_from_temp = (CASE_MASS_KG * CASE_HEAT_J_PER_KG_K) * (temperature - CASE_T0_K);
        assert!(
            (energy - energy_from_temp).abs() <= energy.abs() * 1e-10,
            "闭环能量不守恒:{energy} vs {energy_from_temp}"
        );
        // 末帧的 μ 也是闭式(用 T_{n-1})
        let t_prev = fixed + (CASE_T0_K - fixed) * a.powi(CASE_STEPS as i32 - 1);
        let mu_closed = friction_coefficient(CASE_MU_BASE, CASE_MU_BETA, t_prev, CASE_T_REF_K);
        assert!(
            (mu_last - mu_closed).abs() <= mu_closed.abs() * 1e-10,
            "末帧 μ 应等于闭式 {mu_closed},实得 {mu_last}"
        );
    }

    /// ★ **⑥ 空间文件真装载真跑**(不经 fixtures.rs —— 在测试里自己注册,语义与
    ///   fixtures.rs 待接线的那一行**逐字一致**)。
    #[test]
    fn space_loads_and_runs() {
        let text = include_str!("../../../apps/laser-engraver/space/joint-friction-heat.json");
        let request = json::parse(&format!(
            r#"{{"space_id":"joint-friction-heat","definition":{},"steps":2000,"judge":{{"criterion":"joint_temp_ok","targets":["joint_pair"]}}}}"#,
            text
        ))
        .expect("请求(空间文件内嵌)是合法 JSON");
        let mut registry = fixtures::make_registry();
        // ★ 与 fixtures.rs 待接线的那一行**逐字一致**(接线后这几行可删,语义不变)
        registry.register(crate::ext::Registration {
            id: "heat.from_power".to_string(),
            version: "1.0".to_string(),
            kind: ext::SIMSPACE_CALL_FUNCTION,
            func: simspace_fx_heat_from_power,
            summary: String::new(),
        });
        let envelope = envelope::run_request_with(&request, &registry);
        assert_eq!(
            envelope.get("status").and_then(|v| v.as_str()),
            Some("normal"),
            "装载/运行失败:{}",
            json::to_string_pretty(&envelope)
        );
        let records = envelope.get("records").and_then(|v| v.as_arr()).unwrap();
        assert_eq!(records.len(), 1, "应出一条判定");
        let conclusion = records[0].get("conclusion").and_then(|v| v.as_str()).unwrap_or("");
        assert_eq!(conclusion, "成立", "判据不成立:{}", json::to_string_pretty(&records[0]));
    }

    /// ★ **⑦ 空间跑出来的耦合关系必须自洽**(三件事同时成立,才算这套组合件真跑对了):
    ///
    /// ① **能量账**:末帧的温升 `temp_rise` 必须等于 `P_f·dt/(m·c)`;
    /// ② **滞后关系**:末帧的 `mu_eff` 必须等于 `μ0 + β·(temp_lag − T_ref)`
    ///    ⇒ **μ 的输入确实是滞后寄存器里的温度**(一步延迟的可核对证据);
    /// ③ **反馈真的发生了**:温度涨了 ⇒ μ 真的降了(否则这条链只是"算了个数")。
    #[test]
    fn space_run_keeps_coupling_self_consistent() {
        let text = include_str!("../../../apps/laser-engraver/space/joint-friction-heat.json");
        let request = json::parse(&format!(
            r#"{{"space_id":"joint-friction-heat","definition":{},"steps":2000,"probes":["state_records"]}}"#,
            text
        ))
        .expect("请求(空间文件内嵌)是合法 JSON");
        let mut registry = fixtures::make_registry();
        registry.register(crate::ext::Registration {
            id: "heat.from_power".to_string(),
            version: "1.0".to_string(),
            kind: ext::SIMSPACE_CALL_FUNCTION,
            func: simspace_fx_heat_from_power,
            summary: String::new(),
        });
        let envelope = envelope::run_request_with(&request, &registry);
        assert_eq!(
            envelope.get("status").and_then(|v| v.as_str()),
            Some("normal"),
            "装载/运行失败:{}",
            json::to_string_pretty(&envelope)
        );
        let records = envelope
            .get("probes")
            .and_then(|p| p.get("state_records"))
            .and_then(|v| v.as_arr())
            .expect("信封里有 state_records 探针")
            .clone();
        let pair_value = |name: &str| -> f64 {
            records
                .iter()
                .find(|r| {
                    r.get("name").and_then(|v| v.as_str()) == Some(name)
                        && r.get("owner_kind").and_then(|v| v.as_str()) == Some("pair")
                })
                .and_then(|r| r.get("value"))
                .and_then(|v| v.as_f64())
                .unwrap_or_else(|| panic!("state_records 里没有对级量 {name}"))
        };
        let temp = pair_value("temp");
        let temp_lag = pair_value("temp_lag");
        let temp_rise = pair_value("temp_rise");
        let power = pair_value("friction_power");
        let mu_eff = pair_value("mu_eff");
        let mu_base = pair_value("friction_coeff");
        let normal_force = pair_value("normal_force");

        // ① 能量账:ΔT == P·dt/(m·c)
        let capacity = CASE_MASS_KG * CASE_HEAT_J_PER_KG_K;
        let expected_rise = power * CASE_DT_S / capacity;
        assert!(
            (temp_rise - expected_rise).abs() <= expected_rise.abs() * 1e-9,
            "末帧温升应等于 P·dt/(m·c) = {expected_rise},实得 {temp_rise}"
        );
        // ② 滞后关系:μ_eff == μ_base + β·(temp_lag − T_ref)
        let expected_mu = friction_coefficient(mu_base, CASE_MU_BETA, temp_lag, CASE_T_REF_K);
        assert!(
            (mu_eff - expected_mu).abs() <= expected_mu.abs() * 1e-9,
            "末帧 μ 应由**滞后寄存器**算出 {expected_mu},实得 {mu_eff}"
        );
        // ③ 反馈真的发生了:温度涨了 ⇒ μ 降了
        assert!(temp > CASE_T0_K, "温度应比初值高(有摩擦生热),实得 {temp}");
        assert!(
            mu_eff < mu_base,
            "温度上升 ⇒ μ 应下降(反馈链生效),μ0 = {mu_base} vs μ_eff = {mu_eff}"
        );
        assert!(
            normal_force > 0.0,
            "接触力应为正(N = k·δ),实得 {normal_force}"
        );
        println!(
            "SPACE|temp_K|{:.17e}\nSPACE|temp_lag_K|{:.17e}\nSPACE|mu_eff|{:.17e}\nSPACE|friction_power_W|{:.17e}\nSPACE|normal_force_N|{:.17e}",
            temp, temp_lag, mu_eff, power, normal_force
        );
    }

    /// ★ **⑧ 空间文件里的接触刚度 k == `contact.stiffness` 的闭式 `πE′L/2`**
    /// (出处链:k 的来源必须能被复算,不能只是一句声明)。
    #[test]
    fn space_stiffness_matches_contact_stiffness_closed_form() {        use crate::models::contact_stiffness::stiffness_closed_form;
        let text = include_str!("../../../apps/laser-engraver/space/joint-friction-heat.json");
        let space = json::parse(text).expect("空间文件是合法 JSON");
        let members = space.get("members").and_then(|v| v.as_arr()).unwrap();
        let plate = members
            .iter()
            .find(|m| m.get("id").and_then(|v| v.as_str()) == Some("plate"))
            .expect("空间里有 plate 成员");
        let stiffness = plate
            .get("attrs")
            .and_then(|a| a.get("stiffness"))
            .and_then(|s| s.get("value"))
            .and_then(|v| v.as_f64())
            .expect("plate 上有 stiffness 属性");
        // 空间里声明的 E′ 与 L(闭式 k = πE′L/2)
        let e_prime = 1.15384615e11_f64;
        let length = 0.020_f64;
        let expected = stiffness_closed_form(length, e_prime);
        assert!(
            (stiffness - expected).abs() <= expected.abs() * 1e-12,
            "空间里的 k 应等于 contact.stiffness 的闭式 {expected},实得 {stiffness}"
        );
    }

    /// ★ **⑧ 对拍行输出**(给 `tools/validate/benchmark_joint.py` 解析:
    /// `BENCH|<case>|<quantity>|<value>`;值用 17 位有效数字 ⇒ Python 侧逐位复算)。
    #[test]
    fn bench_emit_rows() {
        // ---- 算例 A:恒定功率 ----
        let mut temperature = CASE_T0_K;
        let mut energy = 0.0;
        for _ in 0..CASE_STEPS {
            let step = integrate_heat_step(
                temperature,
                CASE_POWER_W,
                CASE_MASS_KG,
                CASE_HEAT_J_PER_KG_K,
                CASE_DT_S,
            )
            .expect("合法输入应可算");
            energy += step.energy_in;
            temperature = step.temperature_after;
        }
        emit("const_power", "temp_final_K", temperature);
        emit("const_power", "energy_in_J", energy);
        emit("const_power", "heat_capacity_J_per_K", CASE_MASS_KG * CASE_HEAT_J_PER_KG_K);

        // ---- 算例 B:零功率 ----
        let step_zero = integrate_heat_step(
            CASE_T0_K,
            0.0,
            CASE_MASS_KG,
            CASE_HEAT_J_PER_KG_K,
            CASE_DT_S,
        )
        .expect("零功率是合法输入");
        emit("zero_power", "temp_rise_K", step_zero.rise);
        emit("zero_power", "temp_after_K", step_zero.temperature_after);

        // ---- 算例 C:μ(T) 滞后闭环 ----
        let mut temperature = CASE_T0_K;
        let mut lag = CASE_T0_K;
        let mut energy = 0.0;
        let mut mu_last = 0.0;
        let mut power_last = 0.0;
        for _ in 0..CASE_STEPS {
            let mu_eff = friction_coefficient(CASE_MU_BASE, CASE_MU_BETA, lag, CASE_T_REF_K);
            let power = friction_power(mu_eff, CASE_FORCE_N, CASE_SLIP_M_PER_S);
            let step = integrate_heat_step(
                temperature,
                power,
                CASE_MASS_KG,
                CASE_HEAT_J_PER_KG_K,
                CASE_DT_S,
            )
            .expect("合法输入应可算");
            energy += step.energy_in;
            temperature = step.temperature_after;
            lag = step.temperature_after;
            mu_last = mu_eff;
            power_last = power;
        }
        emit("lagged_mu_loop", "temp_final_K", temperature);
        emit("lagged_mu_loop", "mu_final", mu_last);
        emit("lagged_mu_loop", "friction_power_final_W", power_last);
        emit("lagged_mu_loop", "energy_in_J", energy);

        // ---- 算例 C2:**强温度耦合**(β = −0.5 /K)⇒ 一步延迟的效应可分辨 ----
        //
        // 为什么要另给一个算例:在 β = −0.01 /K(空间里的设定)下,
        // 「一步延迟」与「瞬时耦合(代数圈当场解开)」的差别只有 ~3.5e-9 相对量级
        // ——**低于本模型的实际分辨力** ⇒ 那个工况**分不出**有没有延迟。
        // 强耦合算例把效应放大到 ~1e-7 相对量级 ⇒ 对拍脚本的负向测试
        // (B)「假装成瞬时耦合 ⇒ 必须被抓住」才有意义。
        let mut temperature = CASE_T0_K;
        let mut lag = CASE_T0_K;
        let mut mu_last = 0.0;
        for _ in 0..CASE_STEPS {
            let mu_eff = friction_coefficient(CASE_MU_BASE, CASE_STRONG_BETA, lag, CASE_T_REF_K);
            let power = friction_power(mu_eff, CASE_FORCE_N, CASE_SLIP_M_PER_S);
            let step = integrate_heat_step(
                temperature,
                power,
                CASE_MASS_KG,
                CASE_HEAT_J_PER_KG_K,
                CASE_DT_S,
            )
            .expect("合法输入应可算");
            temperature = step.temperature_after;
            lag = step.temperature_after;
            mu_last = mu_eff;
        }
        emit("strong_coupling", "temp_final_K", temperature);
        emit("strong_coupling", "mu_final", mu_last);

        // ---- 算例 D:接触力 N = k·δ ----
        let k = crate::models::contact_stiffness::stiffness_closed_form(0.020, 1.15384615e11);
        emit("contact_force", "stiffness_k_N_per_m", k);
        emit("contact_force", "normal_force_N", contact_force(k, 3.0e-8));
    }

    /// 打一行对拍数据(`BENCH|case|quantity|value`)。
    fn emit(case: &str, quantity: &str, value: f64) {
        println!("BENCH|{}|{}|{:.17e}", case, quantity, value);
    }
}
