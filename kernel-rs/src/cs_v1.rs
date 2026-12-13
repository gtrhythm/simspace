//! 咖啡机开关执行器的行为库 `cs-v1`(3 个函数)。
//!
//! 契约:[`../../apps/coffee-switch-actuator/MODEL.md`](../../apps/coffee-switch-actuator/MODEL.md)
//! §3(行为语义)· §4(判据)· §8(口径统一与差异登记)。
//! 落地稿:[`../../docs/design/model-library/coffee-behaviors.md`](../../docs/design/model-library/coffee-behaviors.md)
//! (每个行为做到哪一步、哪些是 derived、哪些是**显式登记的缺口**)。
//!
//! ⚠ **框架一行没改**:这一段只是**多注册了几个外部程序**(行为库是外置的)——
//! 与 `le-v1`(激光雕刻机)· `mech-v1`(TeleHand)同一套路。
//!
//! ## 三个行为各自的"做到哪一步"
//!
//! | 行为 | 作用域 | 状态 | 备注 |
//! |---|---|---|---|
//! | `cs.supply@2.0` | 对级 `ble_power` | **全算出来** | 四个量都是**闭式**的(§3.3)⇒ 与 `tools/budget.py` 同式、异路 |
//! | `cs.mount@2.0` | 对级 `bracket_machine` | **全算出来** | 闭式(§3.2)⇒ 与 `tools/budget.py` 同式、异路 |
//! | `cs.actuate@2.0` | 对级 `drive_machine` | **力学闭环算出来(内部自积分)** | 速度环/蠕行/电机/传动/出力上限/越峰/堵转(§3.1 ①–⑨) |
//!
//! ## ★ "口径差异"(运行期取值 ≠ `tools/budget.py` 取值)—— 2026-12-12 起只剩两条
//!
//! 脚本是**独立路径**(Python · 外部算式),运行期是**内核里的 Rust 扩展** ⇒
//! 两者**不是"自己跟自己比"**。历史上有三条,第一条(D2:最坏值不进模型)已随
//! G-1 闭合(读集里本就声明了 `span_max` / `detent_force_max`,现在**真读真用**):
//!
//! 1. ~~`span_max` / `detent_force_max` 不在读集里~~ ⇒ **已闭合(G-1)**:行程预算
//!    与力窗口改按**最坏**值算,与 `tools/budget.py` 的 `plan()` 同口径。
//! 2. **限流电流的取用**:脚本先把**反解出的**限流电流代回再仿真;
//!    运行期用**空间里声明的** `i_limit` 仿真,`i_limit_set` 只作为**设计建议**产出
//!    (判据 C10 判的就是它)⇒ 动态量(动作时间/峰值力)有差。
//! 3. **"滑架没在动"的门槛**:脚本用 2% 空载线速度;运行期用空间 `params` 里的
//!    `stall_omega_frac`(15% **指令**速度)—— 15% 若取"空载速度的比例",
//!    蠕行段(12% 指令速度)会被**误判成堵转** ⇒ 只能取"指令速度的比例"。
//!
//! ## 数值域
//!
//! 写出的每个值都必须是**有限数**(ADR-0041)⇒ 写之前统一查;
//! 参数坏了(除零、负值)⇒ **返回错误码 + 结构化错误**,不写非有限值。

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::Json;
use crate::jobj;

const TWO_PI: f64 = 2.0 * std::f64::consts::PI;

/// 内部积分步长(s)—— 与 `tools/budget.py` 的 `simulate(dt=0.0002)` 同口径。
const SIM_DT: f64 = 0.0002;
/// 内部积分上限(s)—— 与 `tools/budget.py` 的 `t_max=4.0` 同口径。
const SIM_T_MAX: f64 = 4.0;

// ---- 辅助 -------------------------------------------------------------------

fn set_message(outcome: &mut SimspaceOutcome, text: &str) {
    let leaked = CString::new(text).unwrap_or_default();
    outcome.message = leaked.into_raw();
}

fn set_error(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = crate::json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.error_json = leaked.into_raw();
}

/// 结构化错误(与 `le-v1` / `mech-v1` 同一形状)。
fn cs_error(
    outcome: &mut SimspaceOutcome,
    code: &str,
    location: &str,
    reason: &str,
    suggestion: &str,
) {
    set_error(
        outcome,
        &jobj! {
            "code" => Json::from_str(code),
            "location" => Json::from_str(location),
            "reason" => Json::from_str(reason),
            "suggestion" => Json::from_str(suggestion),
            "detail" => Json::Null,
        },
    );
}

/// 读槽的下标(按名字);没声明 ⇒ `UNDECLARED_READ`。
fn need_read(view: &ExtView, name: &str) -> Result<usize, i32> {
    view.find_read(name)
        .ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
}

/// 写槽的下标(按名字);没声明 ⇒ `UNDECLARED_WRITE`。
fn need_write(view: &ExtView, name: &str) -> Result<usize, i32> {
    view.find_write(name)
        .ok_or(ext::SIMSPACE_ERR_UNDECLARED_WRITE)
}

/// 成员对作用域里,成员级读槽的**两片**布局:先所有目标的第一个成员,再所有目标的第二个成员。
///
/// ★ 框架把成员对按 **id 字典序** 规范 ⇒ `ble_power` 的半 0 = `ble`、半 1 = `power`;
///   `drive_machine` 的半 0 = `drive`、半 1 = `machine`;
///   `bracket_machine` 的半 0 = `bracket`、半 1 = `machine`。
fn member_offset(view: &ExtView, target: usize, which: usize) -> usize {
    let count = view.target_count();
    if which == 0 {
        target
    } else {
        count + target
    }
}

/// 写一个量并检查它是不是有限数(ADR-0041)。
fn write_finite(
    view: &ExtView,
    slot: usize,
    target: usize,
    value: f64,
) -> Result<(), i32> {
    if !value.is_finite() {
        return Err(ext::SIMSPACE_ERR_NON_FINITE_VALUE);
    }
    view.write_value(slot, target, value)
}

/// 读一个成员级数值属性(半 0 / 半 1)。
fn read_at(view: &ExtView, slot: usize, at: usize) -> Result<f64, i32> {
    view.read_value(slot, at)
}

// ---------------------------------------------------------------------------
// `cs.supply@2.0` —— 指令与电(对级 `ble_power`)
// ---------------------------------------------------------------------------

/// `cs.supply@2.0` —— 成员对级(`ble`,`power`):指令延迟 · 单次能耗 · 平均电流 · 续航。
///
/// 语义(MODEL.md §3.3,逐条与 `tools/budget.py` 的 `supply()` 同式):
/// ① `latency = (conn_interval_ms + app_latency_ms) / 1000`(s)—— 连接间隔 + 手机 App 侧延迟;
/// ② `energy_action = v_in · i_run · t_action / converter_eff`(J)—— 单次动作从适配器取的能量;
/// ③ `avg_current = i_run · t_action · actions_per_day / 86400 + i_sleep`(A)—— 日均电流;
/// ④ `battery_days = capacity_ah / avg_current / 24`(天)—— 续航。
///
/// ★ **输入源**:`actions_per_day`(使用强度假设)与 `app_latency_ms`(App 侧延迟假设)
///   标了 `kind: "input"` ⇒ 外部给定、只读、不需要写者(ADR-0059)。
/// ★ **G-5 已闭合(2026-12-12)**:`i_active`(BLE 活动期电流,声明在读集)真读真用
///   ⇒ 日均电流计入活动期项(占空比 = t_action·actions_per_day/86400)。
///   仍缺:BLE **全天**连接的真实占空比曲线没有权威数据 ⇒ 建模选择已登记(落地稿)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_cs_supply(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);

    // —— 读槽(成员级:半 0 = ble,半 1 = power)——
    let conn_slot = match need_read(&view, "conn_interval_ms") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let app_slot = match need_read(&view, "app_latency_ms") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let sleep_slot = match need_read(&view, "i_sleep") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let v_in_slot = match need_read(&view, "v_in") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let i_run_slot = match need_read(&view, "i_run") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let t_action_slot = match need_read(&view, "t_action") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let per_day_slot = match need_read(&view, "actions_per_day") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let cap_slot = match need_read(&view, "capacity_ah") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let eff_slot = match need_read(&view, "converter_eff") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    // ★ G-5(2026-12-12):BLE **活动期**电流 —— 读集里本就声明了,现在真读真用。
    let i_active_slot = match need_read(&view, "i_active") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    // —— 写槽(对级)——
    let w_latency = match need_write(&view, "latency") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_energy = match need_write(&view, "energy_action") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_avg = match need_write(&view, "avg_current") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_days = match need_write(&view, "battery_days") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    for target in 0..view.target_count() {
        let ble = member_offset(&view, target, 0);
        let power = member_offset(&view, target, 1);

        let conn_ms = match read_at(&view, conn_slot, ble) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let app_ms = match read_at(&view, app_slot, ble) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let i_sleep = match read_at(&view, sleep_slot, ble) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let i_active = match read_at(&view, i_active_slot, ble) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let v_in = match read_at(&view, v_in_slot, power) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let i_run = match read_at(&view, i_run_slot, power) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let t_action = match read_at(&view, t_action_slot, power) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let per_day = match read_at(&view, per_day_slot, power) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let capacity = match read_at(&view, cap_slot, power) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let efficiency = match read_at(&view, eff_slot, power) {
            Ok(value) => value,
            Err(code) => return code,
        };

        if efficiency <= 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/converter_eff",
                "变换效率必须为正(否则单次能耗算不出来)",
                "把 converter_eff 设成真实的变换效率(0…1)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if capacity <= 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/capacity_ah",
                "电池容量必须为正(否则续航算不出来)",
                "把 capacity_ah 设成电池的实测容量(Ah)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if i_run < 0.0 || t_action < 0.0 || per_day < 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/i_run",
                "电流/动作时长/使用强度不能为负",
                "检查 i_run · t_action · actions_per_day 的取值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        // ① 指令延迟(s)
        let latency = (conn_ms + app_ms) / 1000.0;
        // ② 单次动作的能量(J)
        let energy = v_in * i_run * t_action / efficiency;
        // ③ 日均电流(A)—— ★ G-5:计入 BLE **活动期**项。
        //    口径:BLE 在**动作期间活跃**(每次动作 = 电机跑 t_action,BLE 同期收发)
        //    ⇒ 活动期项 = i_active · t_action · per_day / 86400,与动作期项同占空比;
        //    非动作期只有睡眠电流 i_sleep。这是**建模选择**(BLE 全天连接的占空比没有
        //    权威曲线 ⇒ 显式登记,见落地稿),不是测量值。
        let duty = t_action * per_day / 86400.0;
        let avg = i_run * duty + i_active * duty + i_sleep;
        // ④ 续航(天)
        let days = capacity / avg / 24.0;

        if write_finite(&view, w_latency, target, latency).is_err()
            || write_finite(&view, w_energy, target, energy).is_err()
            || write_finite(&view, w_avg, target, avg).is_err()
            || write_finite(&view, w_days, target, days).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_message(
        &mut *outcome,
        "cs.supply@2.0:延迟/单次能耗/日均电流/续航(四项闭式)",
    );
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// `cs.mount@2.0` —— 夹持与漆面(对级 `bracket_machine`)
// ---------------------------------------------------------------------------

/// `cs.mount@2.0` —— 成员对级(`bracket`,`machine`):胶垫力 · 压强 · 变形 · 夹持余量。
///
/// 语义(MODEL.md §3.2,逐条与 `tools/budget.py` 的 `mounting()` 同式):
/// ① `pad_force = clamp_force / pad_count`(N)—— 单个胶垫吃到的力;
/// ② `pad_press = pad_force / pad_area`(Pa)—— 胶垫压强(判漆面);
/// ③ `pad_deflect = pad_force / pad_k`(m)—— 胶垫压缩量;
/// ④ `grip_margin = μ · clamp_force / grip_need`(无量纲)—— 夹持摩擦 ≥ 机构反力的余量。
///
/// ★ **G-2 已闭合(2026-12-12)**:脚本的 `grip_need` 两档口径(有几何限位 ⇒ 只需兜住
///   **残余**反力 `grip_need_residual`)现在真读真用 —— `geom_stop` 与
///   `grip_need_residual` 都在读集里,实现按两档算,与脚本同口径。
/// ★ **缺口**:真实 μ(T)(温度相关的摩擦系数)与胶垫的**滞回/蠕变**没有权威数据 ⇒ 只算线性弹性。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_cs_mount(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);

    // —— 读槽(成员级:半 0 = bracket)——
    let count_slot = match need_read(&view, "pad_count") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let k_slot = match need_read(&view, "pad_k") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let area_slot = match need_read(&view, "pad_area") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let clamp_slot = match need_read(&view, "clamp_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let limit_slot = match need_read(&view, "paint_press_limit") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let mu_slot = match need_read(&view, "mu") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let need_slot = match need_read(&view, "grip_need") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    // ★ G-2(2026-12-12):几何限位档的两个量 —— 读集里本就声明了,现在**真读真用**:
    //   有几何限位(geom_stop ≥ 0.5)⇒ 摩擦只需兜住**残余**反力(grip_need_residual),
    //   与 `tools/budget.py` 的 `mounting()` 同口径(两档)。
    let geom_stop_slot = match need_read(&view, "geom_stop") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let residual_slot = match need_read(&view, "grip_need_residual") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    // —— 写槽(对级)——
    let w_deflect = match need_write(&view, "pad_deflect") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_force = match need_write(&view, "pad_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_press = match need_write(&view, "pad_press") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_margin = match need_write(&view, "grip_margin") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    for target in 0..view.target_count() {
        let bracket = member_offset(&view, target, 0);

        let pad_count = match read_at(&view, count_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pad_k = match read_at(&view, k_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pad_area = match read_at(&view, area_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let clamp_force = match read_at(&view, clamp_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let press_limit = match read_at(&view, limit_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mu = match read_at(&view, mu_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let grip_need = match read_at(&view, need_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let geom_stop = match read_at(&view, geom_stop_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let grip_need_residual = match read_at(&view, residual_slot, bracket) {
            Ok(value) => value,
            Err(code) => return code,
        };

        if press_limit <= 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/paint_press_limit",
                "漆面压强上限必须为正(否则漆面判据没有意义)",
                "把 paint_press_limit 设成漆面的实测许用压强(Pa)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if pad_area <= 0.0 || pad_k <= 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/pad_area",
                "胶垫承压面积与刚度必须为正",
                "检查 pad_area(㎡)与 pad_k(N/m)的取值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if grip_need <= 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/grip_need",
                "夹持必须抗住的反力必须为正",
                "检查 grip_need(N)的取值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        // ① 单个胶垫吃到的力
        let pad_force = clamp_force / pad_count.max(1.0);
        // ② 压强(判漆面)
        let pad_press = pad_force / pad_area;
        // ③ 压缩量
        let pad_deflect = pad_force / pad_k;
        // ④ 夹持余量(摩擦 ≥ 反力)—— ★ G-2:两档口径(与 budget.py 同式):
        //    有几何限位(geom_stop ≥ 0.5)⇒ 只需兜住残余反力 grip_need_residual;
        //    无限位 ⇒ 保守档,兜住全额 grip_need。
        let need = if geom_stop >= 0.5 {
            let r = if grip_need_residual > 0.0 {
                grip_need_residual
            } else {
                grip_need
            };
            r
        } else {
            grip_need
        };
        let grip_margin = mu * clamp_force / need;

        if write_finite(&view, w_force, target, pad_force).is_err()
            || write_finite(&view, w_press, target, pad_press).is_err()
            || write_finite(&view, w_deflect, target, pad_deflect).is_err()
            || write_finite(&view, w_margin, target, grip_margin).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_message(
        &mut *outcome,
        "cs.mount@2.0:胶垫力/压强/变形/夹持余量(四项闭式)",
    );
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// `cs.actuate@2.0` —— 力学闭环(对级 `drive_machine`)
// ---------------------------------------------------------------------------

/// 传动族。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Mech {
    Belt,
    Rack,
    Screw,
    Crank,
    Sector,
    Tongue,
}

fn parse_mech(text: &str) -> Option<Mech> {
    match text {
        "belt" => Some(Mech::Belt),
        "rack" => Some(Mech::Rack),
        "screw" => Some(Mech::Screw),
        "crank" => Some(Mech::Crank),
        "sector" => Some(Mech::Sector),
        "tongue" => Some(Mech::Tongue),
        _ => None,
    }
}

/// 驱动总成的参数(全部来自 `drive` 成员的属性)。
#[derive(Clone, Copy)]
struct Drive {
    kind: Mech,
    eta_gear: f64,
    eta_mech: f64,
    rpm_free: f64,
    tau_stall_out: f64,
    pulley_r: f64,
    pitch_r: f64,
    lead: f64,
    crank_r: f64,
    tongue_r: f64,
    stroke: f64,
    spring_k: f64,
    preload: f64,
    spring_travel_max: f64,
    park_lift: f64,
    clearance: f64,
    v_nom: f64,
    r_arm: f64,
    i_stall: f64,
    i_free: f64,
    i_limit: f64,
    inertia: f64,
    motor_dc: bool,
    cmd: f64,
}

/// 机器侧(波形面)的参数(全部来自 `machine` 成员的属性)。
#[derive(Clone, Copy)]
struct Machine {
    span: f64,
    span_max: f64,
    detent_force: f64,
    detent_force_max: f64,
    peak_width: f64,
    slope_force: f64,
    overrun: f64,
    force_break: f64,
    misfit_dx: f64,
    /// 故障注入输入位(G-8 · ADR-0059 `kind:"input"`):≥0.5 = 开关卡死。
    /// 口径与 `tools/budget.py --jam` 同式:脱扣阻力 → 1e6 N(永远翻不过去)。
    jammed: bool,
}

impl Machine {
    /// 本帧有效的脱扣阻力(卡死注入 ⇒ 1e6;正常 ⇒ 标称值)。
    /// ★ 波形面**物理**仍按标称 `detent_force` 叙述;`detent_force_max`(最坏 8 N)
    ///   只进**预算与窗口**(G-1),不进逐帧力学 —— 与 `tools/budget.py` 同口径。
    fn detent_eff(&self) -> f64 {
        if self.jammed {
            1.0e6
        } else {
            self.detent_force
        }
    }
}

/// 空间 `params`(`cs.actuate` 的四个)。
#[derive(Clone, Copy)]
struct ActParams {
    stall_omega_frac: f64,
    stall_hold_s: f64,
    timeout_s: f64,
    ramp_s: f64,
}

/// 位移与力臂(`x(θ)` 与 `m(θ)`)—— MODEL.md §3.1 ④。
fn mechanism(kind: Mech, theta: f64, d: &Drive) -> (f64, f64) {
    match kind {
        Mech::Crank => (d.crank_r * theta.sin(), d.crank_r * theta.cos()),
        Mech::Screw => (d.lead * theta / TWO_PI, d.lead / TWO_PI),
        Mech::Sector | Mech::Rack => (d.pitch_r * theta, d.pitch_r),
        Mech::Belt => (d.pulley_r * theta, d.pulley_r),
        Mech::Tongue => (d.tongue_r * theta, d.tongue_r),
    }
}

/// 位移 → 电机角(用于算工作点的力臂)。
fn x_to_theta(kind: Mech, x: f64, d: &Drive) -> f64 {
    match kind {
        Mech::Crank => (x / d.crank_r).clamp(-1.0, 1.0).asin(),
        Mech::Screw => x * TWO_PI / d.lead,
        Mech::Sector | Mech::Rack => x / d.pitch_r,
        Mech::Belt => x / d.pulley_r,
        Mech::Tongue => x / d.tongue_r,
    }
}

/// 传动空载线速度(m/s)—— 与 `tools/budget.py` 的 `mech_speed()` 同口径。
///
/// ★ 当前实现**不用**它("滑架没在动"的门槛按**指令速度**取,见 `simulate()`),
///   留在这儿是为了口径可对照(脚本用空载速度的 2%,见落地稿 §2 D1)。
#[allow(dead_code)]
fn mech_speed(kind: Mech, rpm_out: f64, d: &Drive) -> f64 {
    let theta_rate = rpm_out * TWO_PI / 60.0;
    linear_speed(kind, theta_rate, d)
}

/// 给定**电机角速度**时的线速度(m/s)。
fn linear_speed(kind: Mech, omega: f64, d: &Drive) -> f64 {
    match kind {
        Mech::Crank => d.crank_r * omega * (55.0f64.to_radians()).cos(),
        Mech::Screw => d.lead * omega / TWO_PI,
        Mech::Sector | Mech::Rack => d.pitch_r * omega,
        Mech::Belt => d.pulley_r * omega,
        Mech::Tongue => d.tongue_r * omega,
    }
}

/// 整段行程上的**最小力臂**(曲柄的力臂随行程变小 ⇒ 安全上界取它)。
fn arm_over_travel(kind: Mech, x_max: f64, d: &Drive) -> f64 {
    let mut arm = f64::INFINITY;
    for i in 0..=80 {
        let x = x_max * i as f64 / 80.0;
        let (_, a) = mechanism(kind, x_to_theta(kind, x, d), d);
        arm = arm.min(a.abs());
    }
    if arm.is_finite() {
        arm
    } else {
        1e-6
    }
}

/// 波形面的阻力曲线:MODEL.md §3.1 ②。
/// `F(x) = F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`,`d` = 到最近一个峰的距离。
fn waveform_resist(m: &Machine, x: f64) -> f64 {
    let peak_w = m.peak_width.max(1e-9);
    let d = (x - m.span / 2.0).abs().min((x + m.span / 2.0).abs());
    let detent = m.detent_eff();
    m.slope_force + (detent - m.slope_force) * (1.0 - d / peak_w).max(0.0)
}

/// 一次动作的结果。
struct Action {
    flipped: bool,
    stall: bool,
    peak_force: f64,
    residual: f64,
    action_time: f64,
    f_cap: f64,
    force_margin: f64,
    force_margin_worst: f64,
    stroke_needed: f64,
    stroke_available: f64,
    stroke_slack: f64,
    i_limit_ratio: f64,
    i_limit_set: f64,
    final_x: f64,
    final_force: f64,
    final_omega: f64,
    final_current: f64,
    phase: f64,
    switch_state: f64,
}

/// 跑一次动作(接近 → 越峰翻档 → 回谷底)—— MODEL.md §3.1 的 ①–⑨。
///
/// ★ **内部自积分**:一次调用 = 一整段动作(空间的 `cmd_target` 语义就是"装载期覆盖
///   ⇒ 一个变体 = 一次动作")⇒ 步长与上限取 `tools/budget.py` 的同口径(`SIM_DT` / `SIM_T_MAX`)。
fn simulate(d: &Drive, m: &Machine, p: &ActParams) -> Action {
    let omega_free = d.rpm_free * TWO_PI / 60.0;
    // 输出侧力矩常数(与 tau_stall_out / i_stall 自洽;**不是**属性 `k_t`——
    // 那个是电机侧的常数,与减速后的输出不自洽 ⇒ 不用它,见落地稿的口径差异)。
    let kt = d.tau_stall_out / d.i_stall.max(1e-9);
    let tau_max = d.tau_stall_out * (d.i_limit / d.i_stall.max(1e-9)).min(1.0);
    let _v_no_load = mech_speed(d.kind, d.rpm_free, d);
    // 机械封顶(限动簧压到底)
    let f_mech_cap = d.preload + d.spring_k * d.spring_travel_max;
    let arm_full = arm_over_travel(d.kind, d.stroke / 2.0, d);
    let f_cap_motor = tau_max * d.eta_gear * d.eta_mech / arm_full.max(1e-6);
    let f_cap = f_cap_motor.min(f_mech_cap);

    // —— 需要的一次行程(G-1:按**最坏**跨度 `span_max` 算;与 budget.py `plan()` 同式)——
    //   一侧 = 最坏半跨 + 峰半宽 + 越峰余量 + 安装误差;往返 ×2。
    let side = m.span_max / 2.0 + m.peak_width / 2.0 + m.overrun + m.misfit_dx.abs();
    let stroke_needed = 2.0 * side;

    // —— 反解限流电流(把出力上限顶到力窗口的中点)——
    //   ★ G-1:窗口下限用**最坏**脱扣阻力 `detent_force_max`(8 N)—— 读集里有,真读真用。
    let f_lo = m.detent_force_max.max(1e-9);
    let f_hi = 0.6 * m.force_break;
    let f_target = (f_lo * f_hi).max(1e-9).sqrt();
    let per_amp = (d.tau_stall_out / d.i_stall.max(1e-9)) * d.eta_gear * d.eta_mech
        / arm_full.max(1e-6);
    let i_limit_set = f_target / per_amp.max(1e-12);

    let mut theta = 0.0f64;
    let mut omega = 0.0f64;
    let mut x = 0.0f64;
    let mut x_prev = 0.0f64;
    let direction = if d.cmd > 0.0 {
        1.0
    } else if d.cmd < 0.0 {
        -1.0
    } else {
        0.0
    };
    let mut phase = 0u8; // 0 = 接近 · 1 = 回谷底 · 2 = 完成 · 3 = 堵转保护
    let mut flipped = false;
    let mut peak_force = 0.0f64;
    let mut stall_flag = false;
    let mut stall_hold = 0.0f64;
    let mut action_time: Option<f64> = None;
    let mut t = 0.0f64;
    let mut steps = (SIM_T_MAX / SIM_DT) as i64;
    // 堵转保持时间:直流按空间声明的 `stall_hold_ms`;步进/舵机给更长的窗口(同 `tools/budget.py`)。
    let stall_hold_limit = if d.motor_dc {
        p.stall_hold_s
    } else {
        p.stall_hold_s.max(0.25)
    };
    let kv = d.inertia / SIM_DT;
    let omega_return = omega_free * 0.3;
    let ke = (d.v_nom - d.i_free * d.r_arm) / omega_free.max(1e-9);
    let mut last_force = 0.0f64;
    let final_current;

    while t < SIM_T_MAX && steps > 0 {
        steps -= 1;

        // ---- ① 控制器(速度环 + 蠕行)----
        let omega_cmd = if phase == 0 {
            let ramp = (t / p.ramp_s).min(1.0);
            let near_peak = (m.span / 2.0 - x.abs()) < m.peak_width;
            let cmd = direction * omega_free * if near_peak { 0.12 } else { 0.5 };
            (cmd, ramp)
        } else if phase == 1 {
            if x.abs() <= 2e-4 {
                (0.0, 1.0)
            } else {
                (-x.signum() * omega_return.min(x.abs() / (2.0 * SIM_DT)), 1.0)
            }
        } else {
            (0.0, 1.0)
        };
        let tau_cmd = kv * (omega_cmd.0 - omega) * omega_cmd.1;

        // ---- ② 波形面的阻力(负载)----
        let need_force = if direction != 0.0 && phase == 0 {
            if x.abs() < d.clearance {
                d.preload
            } else {
                waveform_resist(m, x)
            }
        } else {
            0.0
        };

        // ---- ③ 电机(直流:摩擦地板;步进/舵机:恒扭矩 + 限流)----
        let cap_mag = if d.motor_dc {
            (kt * (d.i_limit - d.i_free * omega.abs() / omega_free.max(1e-9))).max(0.0)
        } else {
            tau_max * (1.0 - omega.abs() / omega_free.max(1e-9)).max(0.0)
        };
        let tau_applied = tau_cmd.clamp(-cap_mag, cap_mag) * d.eta_gear;

        // ---- ④ 传动(位移与力臂)----
        let (_, arm_raw) = mechanism(d.kind, theta, d);
        let arm = arm_raw.abs().max(1e-6);
        let tau_load = need_force * arm;
        let net = tau_applied - tau_load / d.eta_mech.max(1e-6);
        omega += (net / d.inertia.max(1e-9)) * SIM_DT;
        theta += omega * SIM_DT;

        // ---- ⑥ 实际接触力 = min(开关阻力, 机构出力, 机械封顶)----
        let capability = tau_applied.abs() * d.eta_mech / arm;
        let force = need_force.min(capability).min(f_mech_cap);
        last_force = force;

        let (x_new, _) = mechanism(d.kind, theta, d);
        // ★ **不遮蔽**外层的 `x`:波形面阻力(`need_force`)要用**上一轮**的 `x` 算
        //   ⇒ 遮蔽会让阻力永远按 x=0 算(只剩预压)⇒ 越峰永远不成立。
        x = x_new;
        if x > d.stroke / 2.0 {
            x = d.stroke / 2.0;
            omega = 0.0;
        } else if x < -d.stroke / 2.0 {
            x = -d.stroke / 2.0;
            omega = 0.0;
        }

        // ---- ⑦ 越峰 ⇒ 翻档 ⇒ 固件立刻回谷底 ----
        if phase == 0 && direction != 0.0 && direction * x >= m.span / 2.0 && force >= 0.9 * m.detent_eff()
        {
            flipped = true;
            phase = 1;
        }
        if force > peak_force {
            peak_force = force;
        }

        // ---- ⑨ 堵转判据:"在使劲(电流被顶在限流)而且没在动" ----
        if phase == 0 && direction != 0.0 {
            // ★ "没在动"的门槛取**指令速度**的比例(`stall_omega_frac`):
            //   若取"空载速度的比例",蠕行段(12% 指令速度)会被**误判成堵转**。
            let v_cmd_omega = if (m.span / 2.0 - x.abs()) < m.peak_width {
                0.12
            } else {
                0.5
            } * omega_free;
            let v_cmd_linear = linear_speed(d.kind, v_cmd_omega, d);
            let moved = (x - x_prev).abs() / SIM_DT >= p.stall_omega_frac * v_cmd_linear;
            let saturated = if d.motor_dc {
                let v_app = direction * d.v_nom;
                let i_dem = ((v_app - omega * ke) / d.r_arm.max(1e-6)).abs();
                i_dem >= 0.95 * d.i_limit
            } else {
                true
            };
            let stalled = saturated && !moved;
            if stalled {
                stall_hold += SIM_DT;
                if stall_hold >= stall_hold_limit {
                    stall_flag = true;
                    phase = 3;
                    break;
                }
            } else {
                stall_hold = 0.0;
            }
        }
        x_prev = x;

        // ---- ⑧ 保护:超时 ----
        if t > p.timeout_s && phase == 0 {
            stall_flag = true;
            phase = 3;
            break;
        }

        // ---- 回谷底完成 ----
        if phase == 1 && x.abs() <= 2e-4 && omega.abs() < 0.05 * omega_free {
            phase = 2;
            action_time = Some(t);
            break;
        }

        t += SIM_DT;
    }

    let action_time = action_time.unwrap_or(t);
    // 动作结束时的电机电流:动作正常结束 ⇒ 电机停 ⇒ 0;
    // 靠堵转/超时收尾 ⇒ 电机**还顶在限流上** ⇒ 取那一刻的**需求电流**。
    final_current = if stall_flag && direction != 0.0 && d.motor_dc {
        ((direction * d.v_nom - omega * ke) / d.r_arm.max(1e-6)).abs()
    } else {
        0.0
    };

    // —— 残余力:停在谷底时压指还压不压着开关(抬起 ⇒ 零受力)——
    let residual = if d.park_lift > 0.0 {
        0.0
    } else if direction != 0.0 {
        m.slope_force
    } else {
        0.0
    };

    let switch_state = if flipped && direction < 0.0 { 1.0 } else { 0.0 };

    Action {
        flipped,
        stall: stall_flag,
        peak_force,
        residual,
        action_time,
        f_cap,
        // ★ task-55(2026-12-12)口径拆分:
        //   `force_margin` = **标称**口径 (f_cap − detent_force)/detent_force(与 budget.py
        //   的 `force_margin` 同名同义);`force_margin_worst` = **最坏**口径的比值
        //   (f_cap − detent_force_max)/detent_force_max —— 与 budget.py:430 的
        //   `force_margin_worst` 同量同单位同口径(★ budget 的实形是**比值**,不是绝对 N;
        //   任务描述里"绝对余量 [N]"与 budget.py 实现不符 ⇒ 以 budget.py 实现为准,已登记)。
        force_margin: if m.detent_force > 0.0 {
            (f_cap - m.detent_force) / m.detent_force
        } else {
            0.0
        },
        force_margin_worst: if m.detent_force_max > 0.0 {
            (f_cap - m.detent_force_max) / m.detent_force_max
        } else {
            0.0
        },
        stroke_needed,
        stroke_available: d.stroke,
        stroke_slack: d.stroke - stroke_needed,
        // ★ task-55:i_limit_ok 判据的基准量(比值;i_free=0 ⇒ 退化 0,写侧有限值口径)
        i_limit_ratio: if d.i_free > 0.0 {
            i_limit_set / (d.i_free * 1.1)
        } else {
            0.0
        },
        i_limit_set,
        final_x: x,
        final_force: last_force,
        final_omega: omega,
        final_current,
        phase: match phase {
            0 => 0.0,
            1 => 1.0,
            2 => 2.0,
            _ => 3.0,
        },
        switch_state,
    }
}

/// `cs.actuate@2.0` —— 成员对级(`drive`,`machine`):力学闭环(越峰翻档 · 出力上限 · 堵转保护)。
///
/// 语义(MODEL.md §3.1,逐步可复核):
/// ① **速度环 + 蠕行**:正常段半速接近;离峰还有 `peak_width` 时降到 12% 速度"蠕行越峰";
/// ② **波形面阻力**:`F(x) = F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`;
/// ③ **电机**:直流 `τ = K_t·(I_limit − I_free·ω/ω_free)`(摩擦地板);步进/舵机恒扭矩 + 限流;
/// ④ **传动**:`x(θ)` 与**力臂** `m(θ)`(同步带/齿条 `m=r` · 丝杠 `m=L/2π` · 曲柄 `m=r·cosθ`);
/// ⑤ **出力上限**:`F_cap = min(η_gear·η_mech·τ_max/m_min, F_mech)`,`F_mech = preload + k·限动簧`;
/// ⑥ **实际接触力**:`F = min(波形面阻力, 机构出力, 机械封顶)`;
/// ⑦ **越峰翻档**:滑块越过峰**且**力到了门槛 ⇒ 状态翻转 ⇒ 固件立刻回谷底;
/// ⑧ **三道保护**:限流(力上限)· 行程终点(机械限位)· 堵转/超时;
/// ⑨ **堵转判据**:"电流被顶在限流值上"**而且**"滑架没在动"。
///
/// ★ **缺口**(诚实登记,见落地稿;G-1/G-8 已于 2026-12-12 闭合):
///   · ~~`span_max` / `detent_force_max`~~ **G-1 已闭合**:行程预算与力窗口按**最坏**值算;
///   · 真实 μ(T)、压指与波形面的**接触力学**(摩擦/爬坡)没有权威数据 ⇒ 波形面阻力是**唯象**曲线;
///   · ~~空间的 `cmd_target` 只表达"一次动作"~~ **G-8 已闭合**:`switch_jammed`
///     (`kind:"input"`,ADR-0059)故障注入输入位进场 ⇒ ⑧⑨ 两道闸运行期**可触发**
///     (口径与 `tools/budget.py --jam` 同式:脱扣阻力 → 1e6 N)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_cs_actuate(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);

    // —— 读槽(成员级:半 0 = drive,半 1 = machine)——
    let mech_slot = match need_read(&view, "mech") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let motor_slot = match need_read(&view, "motor_kind") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let numeric = [
        "eta_gear",
        "eta_mech",
        "rpm_free",
        "tau_stall_out",
        "pulley_r",
        "pitch_r",
        "lead",
        "crank_r",
        "tongue_r",
        "stroke",
        "spring_k",
        "preload",
        "spring_travel_max",
        "park_lift",
        "clearance",
        "v_nom",
        "r_arm",
        "i_stall",
        "i_free",
        "i_limit",
        "inertia",
        "cmd_target",
    ];
    let mut drive_slots = [usize::MAX; 22];
    for (index, name) in numeric.iter().enumerate() {
        drive_slots[index] = match need_read(&view, name) {
            Ok(slot) => slot,
            Err(code) => return code,
        };
    }
    let machine_numeric = [
        "span",
        "span_max",
        "detent_force",
        "detent_force_max",
        "peak_width",
        "slope_force",
        "overrun",
        "force_break",
        "misfit_dx",
        "switch_jammed",
    ];
    let mut machine_slots = [usize::MAX; 10];
    for (index, name) in machine_numeric.iter().enumerate() {
        machine_slots[index] = match need_read(&view, name) {
            Ok(slot) => slot,
            Err(code) => return code,
        };
    }

    // —— 写槽(对级,17 个)——
    let write_names = [
        "carriage_pos",
        "contact_force",
        "switch_state",
        "flip_margin",
        "peak_force",
        "residual_force",
        "stall_flag",
        "action_time",
        "damage_risk",
        "phase",
        "motor_i",
        "motor_omega",
        "stroke_needed",
        "stroke_available",
        "stroke_slack",
        "f_cap",
        "force_margin",
        "force_margin_worst",
        "i_limit_set",
        "i_limit_ratio",
    ];
    let mut write_slots = [usize::MAX; 20];
    for (index, name) in write_names.iter().enumerate() {
        write_slots[index] = match need_write(&view, name) {
            Ok(slot) => slot,
            Err(code) => return code,
        };
    }

    // —— `params`(空间声明的四个)——
    let params = match view.params() {
        Ok(value) => value,
        Err(code) => return code,
    };
    let param_of = |name: &str, fallback: f64| -> f64 {
        params
            .get(name)
            .and_then(|item| item.as_f64())
            .unwrap_or(fallback)
    };
    let act_params = ActParams {
        stall_omega_frac: param_of("stall_omega_frac", 0.15),
        stall_hold_s: param_of("stall_hold_ms", 60.0) / 1000.0,
        timeout_s: param_of("timeout_s", 1.5),
        ramp_s: param_of("ramp_s", 0.05),
    };
    let _ = act_params.stall_hold_s; // 保留:堵转保持时间按电机种类分档(见 simulate)

    for target in 0..view.target_count() {
        let drive_at = member_offset(&view, target, 0);
        let machine_at = member_offset(&view, target, 1);

        let mech_text = match view.read_text(mech_slot, drive_at) {
            Ok(text) => text,
            Err(code) => return code,
        };
        let kind = match parse_mech(&mech_text) {
            Some(kind) => kind,
            None => {
                cs_error(
                    &mut *outcome,
                    "BAD_RESULT",
                    "reads/mech",
                    &format!("不认识的传动:{}", mech_text),
                    "传动只能是 belt · rack · screw · crank · sector · tongue",
                );
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
        };
        let motor_text = match view.read_text(motor_slot, drive_at) {
            Ok(text) => text,
            Err(code) => return code,
        };

        let mut value = [0.0f64; 22];
        for index in 0..numeric.len() {
            value[index] = match read_at(&view, drive_slots[index], drive_at) {
                Ok(item) => item,
                Err(code) => return code,
            };
        }
        let mut mvalue = [0.0f64; 10];
        for index in 0..machine_numeric.len() {
            mvalue[index] = match read_at(&view, machine_slots[index], machine_at) {
                Ok(item) => item,
                Err(code) => return code,
            };
        }

        let drive = Drive {
            kind,
            eta_gear: value[0],
            eta_mech: value[1],
            rpm_free: value[2],
            tau_stall_out: value[3],
            pulley_r: value[4],
            pitch_r: value[5],
            lead: value[6],
            crank_r: value[7],
            tongue_r: value[8],
            stroke: value[9],
            spring_k: value[10],
            preload: value[11],
            spring_travel_max: value[12],
            park_lift: value[13],
            clearance: value[14],
            v_nom: value[15],
            r_arm: value[16],
            i_stall: value[17],
            i_free: value[18],
            i_limit: value[19],
            inertia: value[20],
            motor_dc: motor_text == "dc",
            cmd: value[21],
        };
        let machine = Machine {
            span: mvalue[0],
            span_max: mvalue[1],
            detent_force: mvalue[2],
            detent_force_max: mvalue[3],
            peak_width: mvalue[4],
            slope_force: mvalue[5],
            overrun: mvalue[6],
            force_break: mvalue[7],
            misfit_dx: mvalue[8],
            jammed: mvalue[9] >= 0.5,
        };

        if drive.stroke <= 0.0 || drive.inertia <= 0.0 {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/stroke",
                "行程与转动惯量必须为正",
                "检查 stroke(m)与 inertia(kg·m²)的取值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if machine.span <= 0.0
            || machine.span_max <= 0.0
            || machine.detent_force <= 0.0
            || machine.detent_force_max <= 0.0
            || machine.force_break <= 0.0
        {
            cs_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/span",
                "波形面跨度(标称与最坏)、脱扣阻力(标称与最坏)、断裂力必须为正",
                "检查 span · span_max · detent_force · detent_force_max · force_break 的取值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        let action = simulate(&drive, &machine, &act_params);

        // —— 写(对级,17 个)——
        let damage_risk = if machine.force_break > 0.0 {
            action.peak_force / machine.force_break
        } else {
            0.0
        };
        let flip_margin = if action.flipped { 1.0 } else { 0.0 };
        let stall_flag = if action.stall { 1.0 } else { 0.0 };
        let values = [
            action.final_x,          // carriage_pos
            action.final_force,       // contact_force
            action.switch_state,      // switch_state
            flip_margin,               // flip_margin
            action.peak_force,         // peak_force
            action.residual,           // residual_force
            stall_flag,                // stall_flag
            action.action_time,        // action_time
            damage_risk,               // damage_risk
            action.phase,              // phase
            action.final_current,      // motor_i
            action.final_omega,        // motor_omega
            action.stroke_needed,      // stroke_needed
            action.stroke_available,   // stroke_available
            action.stroke_slack,       // stroke_slack
            action.f_cap,              // f_cap
            action.force_margin,       // force_margin
            action.force_margin_worst, // force_margin_worst
            action.i_limit_set,        // i_limit_set
            action.i_limit_ratio,      // i_limit_ratio
        ];
        for (index, item) in values.iter().enumerate() {
            if write_finite(&view, write_slots[index], target, *item).is_err() {
                return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
            }
        }
    }
    set_message(
        &mut *outcome,
        "cs.actuate@2.0:一次动作的整段评估(内部自积分 · 速度环/蠕行/出力上限/越峰/堵转)",
    );
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// 单元测试(**真实装载空间文件并跑内核**)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use crate::envelope;
    use crate::fixtures;
    use crate::json;

    /// 空间定义(内嵌 ⇒ 测试不依赖工作目录)。
    const SPACE: &str = include_str!("../../apps/coffee-switch-actuator/space/cs-actuator.json");

    fn definition() -> Json {
        json::parse(SPACE).expect("空间定义是合法 JSON")
    }

    /// 跑一次内核(1 步)⇒ 运行期的对级量。
    fn run(params: &str) -> Vec<(String, String, f64)> {
        let request = json::parse(&format!(
            r#"{{"space_id":"coffee-switch-actuator","definition":{},"steps":1,"params":{},"probes":["state_records"]}}"#,
            SPACE, params
        ))
        .expect("请求是合法 JSON");
        let registry = fixtures::make_registry();
        let envelope = envelope::run_request_with(&request, &registry);
        assert_eq!(
            envelope.get("status").and_then(|v| v.as_str()),
            Some("normal"),
            "装载/运行失败:{}",
            json::to_string_pretty(&envelope)
        );
        let probes = envelope.get("probes").expect("请求里有 probes");
        let records = probes
            .get("state_records")
            .and_then(|v| v.as_arr())
            .expect("state_records 探针有记录");
        let mut out = Vec::new();
        for record in records {
            if record.get("owner_kind").and_then(|v| v.as_str()) != Some("pair") {
                continue;
            }
            out.push((
                record.get("target_id").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                record.get("name").and_then(|v| v.as_str()).unwrap_or("").to_string(),
                record.get("value").and_then(|v| v.as_f64()).unwrap_or(0.0),
            ));
        }
        out
    }

    fn value_of(rows: &[(String, String, f64)], pair: &str, name: &str) -> f64 {
        rows.iter()
            .find(|(p, n, _)| p == pair && n == name)
            .map(|(_, _, v)| *v)
            .unwrap_or_else(|| panic!("运行期没有产出 {}.{}", pair, name))
    }

    /// `cs.supply@2.0` —— 四项闭式(MODEL.md §3.3)。
    #[test]
    fn supply_computes_four_closed_form_quantities() {
        let rows = run("{}");
        let latency = value_of(&rows, "ble_power", "latency");
        let energy = value_of(&rows, "ble_power", "energy_action");
        let avg = value_of(&rows, "ble_power", "avg_current");
        let days = value_of(&rows, "ble_power", "battery_days");
        // 延迟 = (30 + 120) ms / 1000
        assert!((latency - 0.15).abs() < 1e-12, "latency={}", latency);
        // 单次能耗 = 9 V × 0.45 A × 0.6 s / 0.85
        assert!((energy - 9.0 * 0.45 * 0.6 / 0.85).abs() < 1e-12, "energy={}", energy);
        // 日均电流 = 动作期(0.45×0.6×12/86400)+ BLE 活动期(G-5:0.015×0.6×12/86400)+ 睡眠 2e-5
        let avg_expect = 0.45 * 0.6 * 12.0 / 86400.0 + 0.015 * 0.6 * 12.0 / 86400.0 + 2.0e-5;
        assert!((avg - avg_expect).abs() < 1e-15, "avg={}", avg);
        // 续航 = 2 Ah / 日均电流 / 24
        assert!((days - 2.0 / avg / 24.0).abs() < 1e-6, "days={}", days);
    }

    /// `cs.mount@2.0` —— 四项闭式(MODEL.md §3.2)。
    #[test]
    fn mount_computes_four_closed_form_quantities() {
        let rows = run("{}");
        assert!((value_of(&rows, "bracket_machine", "pad_force") - 6.0).abs() < 1e-12);
        assert!((value_of(&rows, "bracket_machine", "pad_press") - 40000.0).abs() < 1e-6);
        assert!((value_of(&rows, "bracket_machine", "pad_deflect") - 0.1).abs() < 1e-12);
        // 夹持余量(G-2):空间里有几何限位(geom_stop=1)⇒ 按残余反力档 2.5 N 算
        //   = μ·clamp/grip_need_residual = 0.8×12/2.5 = 3.84(与 budget.py 同口径)
        let grip = value_of(&rows, "bracket_machine", "grip_margin");
        assert!((grip - 0.8 * 12.0 / 2.5).abs() < 1e-12, "grip={}", grip);
    }

    /// ★ G-1(2026-12-12):行程预算与力窗口按**最坏**值算。
    #[test]
    fn actuate_plans_on_worst_case_values() {
        let rows = run("{}");
        // 最坏跨度 20 mm ⇒ side = 10+1+1+1.5 = 13.5 mm ⇒ stroke_needed = 0.027 m
        // (旧口径按标称 18 mm 算 ⇒ 0.025 m ⇒ 已废弃)
        let needed = value_of(&rows, "drive_machine", "stroke_needed");
        assert!((needed - 0.027).abs() < 1e-12, "stroke_needed={}", needed);
        // ★ task-55 口径拆分:force_margin = 标称比值 (9.5−3.5)/3.5 = 1.7142857…;
        //   force_margin_worst = 最坏比值 (9.5−8)/8 = 0.1875(与 budget.py:430 同口径)
        let margin = value_of(&rows, "drive_machine", "force_margin");
        assert!((margin - (9.5 - 3.5) / 3.5).abs() < 1e-12, "force_margin={}", margin);
        let worst = value_of(&rows, "drive_machine", "force_margin_worst");
        assert!((worst - (9.5 - 8.0) / 8.0).abs() < 1e-12, "force_margin_worst={}", worst);
    }

    /// ★ G-8(2026-12-12):故障注入输入位 `switch_jammed` ⇒ ⑧堵转保护闸运行期触发。
    #[test]
    fn jammed_switch_trips_stall_protection() {
        let rows = run(r#"{"switch_jammed@member:machine":1.0}"#);
        assert_eq!(value_of(&rows, "drive_machine", "flip_margin"), 0.0, "卡死 ⇒ 翻不过去");
        assert_eq!(value_of(&rows, "drive_machine", "stall_flag"), 1.0, "卡死 ⇒ 堵转保护必须停");
        assert_eq!(value_of(&rows, "drive_machine", "phase"), 3.0, "卡死 ⇒ 相位 = 堵转保护");
        assert_eq!(value_of(&rows, "drive_machine", "residual_force"), 0.0, "停机后抬起 ⇒ 残余力 0");
    }

    /// `cs.actuate@2.0` —— 方案 A:越峰成功 · 不堵转 · 出力上限 9.5 N(机械封顶)。
    #[test]
    fn actuate_flips_the_switch_without_stalling() {
        let rows = run("{}");
        assert_eq!(value_of(&rows, "drive_machine", "flip_margin"), 1.0, "应当越峰");
        assert_eq!(value_of(&rows, "drive_machine", "stall_flag"), 0.0, "不应当堵转");
        assert_eq!(value_of(&rows, "drive_machine", "phase"), 2.0, "应当完成");
        assert_eq!(value_of(&rows, "drive_machine", "residual_force"), 0.0, "抬起 ⇒ 残余力 0");
        // 出力上限 = min(η_gear·η_mech·τ_max/m_min, preload + k·限动簧) = 9.5 N(机械封顶)
        assert!((value_of(&rows, "drive_machine", "f_cap") - 9.5).abs() < 1e-12);
        // 峰值接触力 = 脱扣阻力附近(唯象曲线)
        let peak = value_of(&rows, "drive_machine", "peak_force");
        assert!(peak > 3.0 && peak < 3.5, "peak={}", peak);
        // 动作时间在 0.3–1.5 s(判据 C5 的上限内)
        let t = value_of(&rows, "drive_machine", "action_time");
        assert!(t > 0.3 && t < 1.5, "action_time={}", t);
    }

    /// ★ **负向**:输入源(`actions_per_day`)不可被行为写 ⇒ 装载期必须红。
    #[test]
    fn input_source_cannot_be_written() {
        let raw = definition();
        // 给 `supply` 的写集塞一个输入源 ⇒ 装载期必须报 INPUT_SOURCE_WRITE。
        let functions = raw
            .get("functions")
            .and_then(|v| v.as_arr())
            .expect("空间定义有函数段")
            .clone();
        let mut patched = definition();
        let mut items = Vec::new();
        for function in functions {
            if function.get("id").and_then(|v| v.as_str()) == Some("supply") {
                let mut writes = function
                    .get("writes")
                    .and_then(|v| v.as_arr())
                    .cloned()
                    .unwrap_or_default();
                writes.push(json::parse(r#"{"mode":"member","name":"actions_per_day"}"#).unwrap());
                let mut copy = function.clone();
                copy.set("writes", Json::Arr(writes));
                items.push(copy);
            } else {
                items.push(function);
            }
        }
        patched.set("functions", Json::Arr(items));
        let registry = fixtures::make_registry();
        let error = crate::loader::load_space(&patched, &registry, "coffee-switch-actuator")
            .err()
            .expect("写了输入源 ⇒ 装载期必须红");
        assert!(
            error.reason.contains("输入源只读"),
            "错误码/说明不对:{}",
            error.reason
        );
    }

    /// ★ **负向**:曲柄方案 E(行程不够)⇒ 运行期**不得**判"越峰成功"。
    #[test]
    fn crank_variant_does_not_flip() {
        let rows = run(
            r#"{"mech@member:drive":"crank","stroke@member:drive":0.013,"cmd_target@member:drive":1.0}"#,
        );
        assert_eq!(
            value_of(&rows, "drive_machine", "flip_margin"),
            0.0,
            "行程不够 ⇒ 越不过峰"
        );
    }
}
