//! 激光雕刻机的行为库 `le-v1`(6 个函数 + 1 个判据)。
//!
//! 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9 —— **规格的一部分**。
//! 模型契约:[`../../apps/laser-engraver/MODEL.md`](../../apps/laser-engraver/MODEL.md)(§2 行为 · §3 闭环的逐步语义)。
//!
//! ⚠ **框架一行没改**:这一段只是**多注册了几个外部程序**(行为库是外置的)——
//! 与"散热器 + 风扇"那一轮同一套路([`fixtures.rs`](./fixtures.rs) §7)。
//!
//! ## 为什么闭环是**一个**函数
//!
//! 框架的依赖图**必须无环**(成环 = 装载期错误 `DEPENDENCY_CYCLE`);
//! 物理上的"测量 → 校正 → 运动"在同一个空间里**必然成环**
//! ⇒ 只能把三者**合进一个行为**,并在函数内部显式做**一步延迟**
//! (`cal_corr` 用**上一轮**的值)。见 MODEL.md §0 C6 与 §2.5。

use std::ffi::CString;

use crate::ext::{self, ExtView, SimspaceCallCtx, SimspaceOutcome};
use crate::json::Json;
use crate::jobj;

// ---- 辅助 -------------------------------------------------------------------

fn set_result(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = crate::json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.result_json = leaked.into_raw();
}

fn set_message(outcome: &mut SimspaceOutcome, text: &str) {
    let leaked = CString::new(text).unwrap_or_default();
    outcome.message = leaked.into_raw();
}

/// 读槽的下标(按名字);找不到 ⇒ None。
fn read_slot(view: &ExtView, name: &str) -> Option<usize> {
    view.find_read(name)
}

/// 写槽的下标(按名字)。
fn write_slot(view: &ExtView, name: &str) -> Option<usize> {
    view.find_write(name)
}

/// 成员对作用域里,成员级读槽的**两片**布局:先第一个成员,再第二个。
///
/// ★ 布局由**框架**定(先所有目标的第一个成员,再所有目标的第二个成员)——
/// **不是**"作用对象标识里第几个是谁"。
fn member_offset(view: &ExtView, target: usize, which: usize) -> usize {
    let count = view.target_count();
    if which == 0 {
        target
    } else {
        count + target
    }
}

// ---- 确定性伪噪声(确定性:同参数 ⇒ 同一信封) ---------------------------------

/// **确定性伪噪声**:`hash01(作用对象标识, 时刻, 盐值)` ⇒ `[0, 1)`。
///
/// ★ **不是真随机**:框架要求"同参数 ⇒ 同一信封 ⇒ 可复核"(MODEL.md §0 C8)。
/// 哈希用 **FNV-1a 64 位**(5 行可复算):把 `作用对象标识` 的 UTF-8 字节、
/// 时刻的 IEEE-754 位(小端 8 字节)、盐值依次混进去。
fn hash01(id: &str, time: f64, salt: u64) -> f64 {
    const OFFSET: u64 = 0xcbf2_9ce4_8422_2325;
    const PRIME: u64 = 0x0000_0100_0000_01b3;
    let mut hash: u64 = OFFSET;
    for byte in id.as_bytes() {
        hash ^= *byte as u64;
        hash = hash.wrapping_mul(PRIME);
    }
    let bits = time.to_bits();
    for index in 0..8 {
        hash ^= ((bits >> (8 * index)) & 0xff) as u64;
        hash = hash.wrapping_mul(PRIME);
    }
    hash ^= salt;
    hash = hash.wrapping_mul(PRIME);
    // 取高 53 位 ⇒ 均匀落在 [0, 1)
    ((hash >> 11) as f64) * (1.0 / 9_007_199_254_740_992.0)
}

/// **伪噪声的形状**:三个不同盐值的 `hash01` 求和再减 1.5。
///
/// ⇒ `u ∈ [-1.5, +1.5]`、`E[u] = 0`、`sd(u) = 0.5`(三个独立均匀分布之和)。
/// 乘上 σ 之后**幅度约 ±1.5σ**(MODEL.md §3 第七步)。
fn pseudo_noise(id: &str, time: f64, salt: u64) -> f64 {
    let sum = hash01(id, time, salt) + hash01(id, time, salt ^ 0x9e37_79b9_7f4a_7c15)
        + hash01(id, time, salt ^ 0xbf58_476d_1ce4_e5b9);
    sum - 1.5
}

// ---- le.gcode_motion@1.0 —— 轨迹生成(梯形速度剖面) ---------------------------

/// `le.gcode_motion@1.0` —— 成员级:按路点生成一条**梯形速度剖面**的轨迹。
///
/// * 读集:`pos_target@member` `cmd_vel@member` `prog_index@member`
///   + 属性 `max_speed` `max_accel` `lead` `steps_per_rev` `microsteps` `travel`;
/// * 写集:`pos_target@member` `cmd_vel@member` `prog_index@member`;
/// * `params`:`{"program": {"x": [...], "y": [...], "z": [...], "a": [...]}}`
///   —— 每条轴一串**路点**;★ 路点给的是**行程的比例**(0…1),由该轴自己的
///   `travel` 属性换算成绝对位置(A 轴按"参考半径处的弧长"计量)。
///
/// 语义(逐条对上 MODEL.md §2.1):
/// ① 按 `target_id` 取本轴的 `program` 串(先试完整标识 `axis_x`,再试短名 `x`);
/// ② `prog_index` 指向当前路点;③ 梯形速度剖面;
/// ④ `pos_target ← pos_target + v·dt`;⑤ 到位 ⇒ `prog_index += 1`、`v ← 0`;
/// ⑥ 路点走完 ⇒ `pos_target` 停在最后一个路点、`v ← 0`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_gcode_motion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let pos_slot = match read_slot(&view, "pos_target") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let vel_slot = match read_slot(&view, "cmd_vel") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let index_slot = match read_slot(&view, "prog_index") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let max_speed_slot = match read_slot(&view, "max_speed") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let max_accel_slot = match read_slot(&view, "max_accel") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let lead_slot = match read_slot(&view, "lead") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let steps_slot = match read_slot(&view, "steps_per_rev") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let micro_slot = match read_slot(&view, "microsteps") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    // ★ `travel`:路点比例 → 绝对位置的换算因子(换行程不用改刀路)
    let travel_slot = read_slot(&view, "travel");
    let write_pos = match write_slot(&view, "pos_target") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_vel = match write_slot(&view, "cmd_vel") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_index = match write_slot(&view, "prog_index") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };

    let dt = view.step();
    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };
    let program = params.get("program").cloned();

    for target in 0..view.target_count() {
        let target_id = view.target_id(target);
        let mut pos = match view.read_value(pos_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mut vel = match view.read_value(vel_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mut index = match view.read_value(index_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let max_speed = match view.read_value(max_speed_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let max_accel = match view.read_value(max_accel_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let lead = match view.read_value(lead_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let steps = match view.read_value(steps_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let micro = match view.read_value(micro_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        // **步距**(运动分辨率):q = lead / (steps_per_rev · microsteps)
        let q = if steps * micro != 0.0 {
            lead / (steps * micro)
        } else {
            0.0
        };

        // ★ 路点比例 → 绝对位置(按本轴的行程)
        let scale = match travel_slot {
            Some(slot) => match view.read_value(slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            },
            None => 1.0,
        };
        let waypoints: Vec<f64> = program_waypoints(program.as_ref(), &target_id)
            .into_iter()
            .map(|fraction| fraction * scale)
            .collect();
        if waypoints.is_empty() {
            // 没有程序 ⇒ 这条轴不动
            vel = 0.0;
        } else if dt > 0.0 {
            let mut current = if index < 0.0 { 0 } else { index as usize };
            if current >= waypoints.len() {
                // ⑥ 路点走完 ⇒ 停在最后一个路点、速度归零
                pos = waypoints[waypoints.len() - 1];
                vel = 0.0;
            } else {
                let goal = waypoints[current];
                let delta = goal - pos;
                if delta.abs() < q / 2.0 {
                    // ⑤ 到位 ⇒ 换下一个路点、速度归零
                    current += 1;
                    index = current as f64;
                    vel = 0.0;
                } else {
                    // ③ 梯形速度剖面(带符号的写法)
                    let dir = if delta > 0.0 { 1.0 } else { -1.0 };
                    let accel_step = max_accel * dt;
                    if vel * dir < 0.0 {
                        // 换向 ⇒ 先把速度往 0 拉(**不越过 0**)
                        vel = if vel.abs() <= accel_step {
                            0.0
                        } else {
                            vel - vel.signum() * accel_step
                        };
                    } else {
                        vel += dir * accel_step;
                    }
                    if vel.abs() > max_speed {
                        vel = dir * max_speed;
                    }
                    // 减速限:不许越过目标(⇒ 正好落在这个路点上)
                    let limit = delta.abs() / dt;
                    if vel.abs() > limit {
                        vel = dir * limit;
                    }
                    // ④ 走一步
                    pos += vel * dt;
                }
            }
        }
        if view.write_value(write_pos, target, pos).is_err()
            || view.write_value(write_vel, target, vel).is_err()
            || view.write_value(write_index, target, index).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// 从 `params.program` 里取本轴的路点串。
///
/// 先按**作用对象标识**找(`axis_x`),找不到再按**短名**找(`x`)——
/// 两种写法都认,省得调用方在"用标识"和"用字母"之间纠结。
fn program_waypoints(program: Option<&Json>, target_id: &str) -> Vec<f64> {
    let program = match program {
        Some(value) => value,
        None => return Vec::new(),
    };
    let items = match program.as_obj() {
        Some(items) => items,
        None => return Vec::new(),
    };
    let mut raw = items
        .iter()
        .find(|(key, _)| key.as_str() == target_id)
        .map(|(_, value)| value.clone());
    if raw.is_none() {
        if let Some(position) = target_id.rfind('_') {
            let short = &target_id[position + 1..];
            raw = items
                .iter()
                .find(|(key, _)| key.as_str() == short)
                .map(|(_, value)| value.clone());
        }
    }
    let raw = match raw {
        Some(value) => value,
        None => return Vec::new(),
    };
    match raw.as_arr() {
        Some(list) => list.iter().filter_map(|value| value.as_f64()).collect(),
        None => Vec::new(),
    }
}

// ---- le.laser_heat@1.0 —— 激光头/机架/投影头的热状态 ---------------------------

/// 三个**温度量**的名字(热函数按名字认写槽)。
const TEMP_NAMES: [&str; 3] = ["head_temp", "projector_temp", "frame_temp"];

/// `le.laser_heat@1.0` —— 成员级:一阶滞后(`T ← T + (dt/τ)·(T_ss - T)`)。
///
/// * 读集:与写槽**同名**的温度量 + 属性 `laser_power` `duty` `thermal_res` `thermal_tau` `ambient_temp`;
/// * 写集:`head_temp@member` / `projector_temp@member` / `frame_temp@member`
///   —— **写集里有哪些就更新哪些**(定义里按零件分开声明,见 `laser.rs`)。
///
/// 语义(MODEL.md §2.2):
/// ① `P_eff = laser_power · duty`(W);② `T_ss = ambient_temp + P_eff · R_th`,
/// `R_th` = `thermal_res`(K/W)、`τ` = `thermal_tau`(s);
/// ③ **机架与投影头按各自的热阻/时间常数同样更新**(各自声明自己的 `thermal_res`/`thermal_tau`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_laser_heat(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let power_slot = match read_slot(&view, "laser_power") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let duty_slot = match read_slot(&view, "duty") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let resistance_slot = match read_slot(&view, "thermal_res") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let tau_slot = match read_slot(&view, "thermal_tau") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let ambient_slot = match read_slot(&view, "ambient_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    // 热降额的阈值与跨度(属性;没声明 ⇒ 不降额)。
    let derate_start_slot = read_slot(&view, "derate_start");
    let derate_span_slot = read_slot(&view, "derate_span");
    // `beam_power`:**降额之后**的光功率(W)—— 材料模型读它。
    let beam_power_write = write_slot(&view, "beam_power");

    // 写集里出现的温度量(名字 → 写槽下标)。
    let mut targets: Vec<(String, usize, usize)> = Vec::new();
    for name in TEMP_NAMES {
        let write = match write_slot(&view, name) {
            Some(slot) => slot,
            None => continue,
        };
        let read = match read_slot(&view, name) {
            Some(slot) => slot,
            None => {
                set_message(&mut *outcome, "热函数要写的温度量没有同名读槽");
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        };
        targets.push((name.to_string(), read, write));
    }
    if targets.is_empty() {
        set_message(&mut *outcome, "热函数的写集里没有温度量");
        return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
    }

    let dt = view.step();
    for target in 0..view.target_count() {
        let power = match view.read_value(power_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let duty = match view.read_value(duty_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let resistance = match view.read_value(resistance_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tau = match view.read_value(tau_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let ambient = match view.read_value(ambient_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let p_eff = power * duty;
        let t_ss = ambient + p_eff * resistance;
        for (_, read, write) in &targets {
            let temperature = match view.read_value(*read, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let next = if tau > 0.0 {
                temperature + (dt / tau) * (t_ss - temperature)
            } else {
                temperature
            };
            if view.write_value(*write, target, next).is_err() {
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
        // ★ **热降额**:头过热 ⇒ 实际打到工件上的功率下降(真实激光源的行为)。
        //   `beam_power = laser_power · duty · derate(head_temp)`;
        //   `derate = 1` 直到 `head_temp` 超过 `derate_start`,再用 `derate_span` 线性降到 0。
        if let Some(slot) = beam_power_write {
            let head_temp = match read_slot(&view, "head_temp") {
                Some(read) => match view.read_value(read, target) {
                    Ok(value) => value,
                    Err(code) => return code,
                },
                None => ambient,
            };
            let derate_start = match derate_start_slot {
                Some(read) => match view.read_value(read, target) {
                    Ok(value) => value,
                    Err(code) => return code,
                },
                None => f64::INFINITY,
            };
            let derate_span = match derate_span_slot {
                Some(read) => match view.read_value(read, target) {
                    Ok(value) => value,
                    Err(code) => return code,
                },
                None => 0.0,
            };
            let derate = if derate_span > 0.0 && head_temp > derate_start {
                (1.0 - (head_temp - derate_start) / derate_span).max(0.0)
            } else {
                1.0
            };
            if view.write_value(slot, target, p_eff * derate).is_err() {
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- le.gantry_tilt@1.0 —— 机架热倾斜(真值) -----------------------------------

/// `le.gantry_tilt@1.0` —— 成员级:机架受热 ⇒ 头相对床面倾斜。
///
/// * 读集:`head_temp@member` + 属性 `ambient_temp` `tilt_coef`;
/// * 写集:`tilt_x@member` `tilt_y@member`;
/// * 语义:`tilt_x = tilt_coef · (head_temp - ambient_temp)`;`tilt_y` 同理
///   (两个方向各自一个系数时用 `tilt_coef` 同一个)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_gantry_tilt(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let temp_slot = match read_slot(&view, "head_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let ambient_slot = match read_slot(&view, "ambient_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let coef_slot = match read_slot(&view, "tilt_coef") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let write_x = match write_slot(&view, "tilt_x") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_y = match write_slot(&view, "tilt_y") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let temperature = match view.read_value(temp_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let ambient = match view.read_value(ambient_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let coef = match view.read_value(coef_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tilt = coef * (temperature - ambient);
        if view.write_value(write_x, target, tilt).is_err()
            || view.write_value(write_y, target, tilt).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- le.projector_pose@1.0 —— 投影头的姿态测量(校正链的上游) ------------------

/// `le.projector_pose@1.0` —— **成员对级**:投影头测出**激光头歪了多少**。
///
/// ★ **为什么是成员对**:投影头装在**固定机架**上,测的是**头**的姿态
/// ⇒ 它读头的变量、把自己的测量**写回头上** ⇒ 跨成员的影响
/// ⇒ 框架的原生归属键 = 成员对(头 × 投影头)。
///
/// * 读集:成员级(两片布局 —— 先头的、再投影头的)
///   头那半:`tilt_x` `tilt_y` `ambient_temp` `span`;
///   投影头那半:`projector_temp` `proj_installed` `proj_sigma` `proj_tilt_bias` `proj_tilt_drift`;
/// * 写集:成员级 `tilt_meas_x` `tilt_meas_y` —— **写在头那半**(头拥有它们)。
///
/// 语义(MODEL.md §2.4):
/// ① **`proj_installed == 0`(没装投影头)⇒ `tilt_meas_x = tilt_meas_y = 0`**
///    (姿态未知,机器并不知道自己歪了);
/// ② 装了 ⇒ `tilt_meas_x = tilt_x + 噪声(σ = proj_sigma) + 投影头自己的偏置`、
///    `tilt_meas_y` 同理;偏置 = `proj_tilt_bias + proj_tilt_drift·(projector_temp − ambient_temp)`;
/// ③ 偏置里的第二项就是**投影头随机架热膨胀一起漂**的那个量 —— 它是二阶误差。
///
/// ★ **这一条就是"有没有投影头"的差别**:装了 ⇒ 头知道自己歪了多少
/// ⇒ 标定能把倾斜偏置**消掉**(减到投影头自己的偏置为止);没装 ⇒ 偏置整个留在误差里。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_projector_pose(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let installed_slot = match read_slot(&view, "proj_installed") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let sigma_slot = match read_slot(&view, "proj_sigma") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let bias_slot = match read_slot(&view, "proj_tilt_bias") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let drift_slot = match read_slot(&view, "proj_tilt_drift") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let ambient_slot = match read_slot(&view, "ambient_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let span_slot = match read_slot(&view, "span") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let role_slot = match read_slot(&view, "part_role") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };

    // 写集里出现的量(名字 → 写槽)
    let tilt_x = read_slot(&view, "tilt_x");
    let tilt_y = read_slot(&view, "tilt_y");
    // ★ **热节点只有一个**(`head_temp`)—— MODEL.md §7「取舍 T3」:
    //   机架与投影头的温升用**等效热阻/时间常数**折进**头**的这一个节点
    //   ⇒ 投影头的温度漂移修正读的是**头那半的 `head_temp`**,不是投影头自己的温度。
    //
    // ★ **旧实现查的是 `projector_temp` —— 而空间里根本没有这个量**
    //   (投影头成员没有温度量)⇒ `read_slot` 返回 None ⇒ 回落 `ambient`
    //   ⇒ `own_bias = bias + drift·(ambient − ambient) = bias`
    //   ⇒ **`proj_tilt_drift` 这一项一直是 0**(死物理)。
    //   ⇒ 该缺陷由 **ADR-0061 的读侧对账**抓出(声明了 `head_temp` 却从没读过它)。
    //   ⇒ MODEL.md §2.4 的语义写的也是 `proj_tilt_drift·(head_temp − ambient_temp)`。
    let thermal_node_temp = read_slot(&view, "head_temp");

    let write_meas_x = write_slot(&view, "tilt_meas_x");
    let write_meas_y = write_slot(&view, "tilt_meas_y");

    let time = view.time();
    let count = view.target_count();
    for target in 0..count {
        // ---- 找两半:按**角色**(不靠"第一个/第二个"的字面顺序) ----
        let first = member_offset(&view, target, 0);
        let second = member_offset(&view, target, 1);
        let (head_at, proj_at) = if view
            .read_text_equals(role_slot, first, "head")
            .unwrap_or(false)
            && view
                .read_text_equals(role_slot, second, "projector")
                .unwrap_or(false)
        {
            (first, second)
        } else if view
            .read_text_equals(role_slot, second, "head")
            .unwrap_or(false)
            && view
                .read_text_equals(role_slot, first, "projector")
                .unwrap_or(false)
        {
            (second, first)
        } else {
            set_message(&mut *outcome, "成员对里没有 part_role=head / part_role=projector 的两半");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        };
        // ★ **写回的位置**:member 级量在成员对作用域里是"两片"
        //   ⇒ 第 0 片 = 第一个成员、第 `count` 片 = 第二个成员。
        let head_write = if head_at == first { target } else { count + target };
        let proj_write = if proj_at == first { target } else { count + target };

        let installed = match view.read_value(installed_slot, proj_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let sigma = match view.read_value(sigma_slot, proj_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let bias = match view.read_value(bias_slot, proj_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let drift = match view.read_value(drift_slot, proj_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let ambient = match view.read_value(ambient_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let span = match view.read_value(span_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let _ = span;
        let target_id = view.target_id(target);

        let mut failed = false;
        // ① 没装投影头 ⇒ 姿态未知
        if installed == 0.0 {
            if let Some(slot) = write_meas_x {
                failed |= view.write_value(slot, head_write, 0.0).is_err();
            }
            if let Some(slot) = write_meas_y {
                failed |= view.write_value(slot, head_write, 0.0).is_err();
            }
        } else {
            // ② 姿态测量(= 真值 + 噪声 + 投影头自己的偏置)
            //    ★ 偏置 = `proj_tilt_bias + proj_tilt_drift·(head_temp − ambient_temp)`
            //      (MODEL.md §2.4)—— 温度取**共享热节点**(头那半)。
            let projector_temperature = match thermal_node_temp {
                Some(read) => match view.read_value(read, head_at) {
                    Ok(value) => value,
                    Err(code) => return code,
                },
                None => ambient,
            };
            let own_bias = bias + drift * (projector_temperature - ambient);
            if let Some(slot) = write_meas_x {
                let truth = match tilt_x {
                    Some(read) => match view.read_value(read, head_at) {
                        Ok(value) => value,
                        Err(code) => return code,
                    },
                    None => 0.0,
                };
                let noise = sigma * pseudo_noise(&target_id, time, 1);
                failed |= view.write_value(slot, head_write, truth + noise + own_bias).is_err();
            }
            if let Some(slot) = write_meas_y {
                let truth = match tilt_y {
                    Some(read) => match view.read_value(read, head_at) {
                        Ok(value) => value,
                        Err(code) => return code,
                    },
                    None => 0.0,
                };
                let noise = sigma * pseudo_noise(&target_id, time, 2);
                failed |= view.write_value(slot, head_write, truth + noise + own_bias).is_err();
            }
        }
        let _ = proj_write;
        if failed {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- le.laser_cut@1.0 —— 材料响应(能量 → 切缝/刻深/分辨率) --------------------

/// `le.laser_cut@1.0` —— **成员对级**:头在工件上切一刀。
///
/// ★ **为什么是成员对**:能量密度同时取决于**头**(功率/占空比/光斑/进给)
/// 与**工件**(吸收率/厚度/能量阈值/切缝系数)⇒ 这是**跨成员的影响**
/// ⇒ 框架的原生归属键就是**声明的关系对**(头,工件)。
/// 好处:属性**不用复制**、一条覆盖就能改功率(MODEL.md §5)。
///
/// * 读集(成员级):头那一半 `laser_power` `duty` `beam_dia` `feed_rate`;
///   工件那一半 `absorbance` `thickness` `engrave_energy` `cut_energy` `kerf_factor`;
/// * 写集(对级):`energy_density@pair` `engrave_res@pair` `kerf@pair` `mark_depth@pair`。
///
/// 语义(MODEL.md §2.6):
/// ① `E = laser_power · duty · absorbance / (feed_rate · beam_dia)`(J/m²);
/// ② `engrave_res = max(beam_dia, kerf)`;③ `kerf = beam_dia · kerf_factor · sqrt(max(0, E / cut_energy))`;
/// ④ `mark_depth = thickness · min(1, E / engrave_energy)`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_laser_cut(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    // ★ 读 **`beam_power`**(而不是 `laser_power` + `duty`):
    //   `beam_power` 是**热降额之后**的光功率(由 `le.laser_heat` 写)⇒
    //   ① 材料模型用的是"真正打到工件上的功率";② 与 `le.laser_heat` 形成
    //   **真实的依赖**(激光热 ⇒ 降额 ⇒ 能量)⇒ 两者不在同一层 ⇒ 不触发
    //   框架的"同层读写集相交"检查。
    let power_slot = match read_slot(&view, "beam_power") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let beam_slot = match read_slot(&view, "beam_dia") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let feed_slot = match read_slot(&view, "feed_rate") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let absorbance_slot = match read_slot(&view, "absorbance") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let thickness_slot = match read_slot(&view, "thickness") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let engrave_slot = match read_slot(&view, "engrave_energy") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cut_slot = match read_slot(&view, "cut_energy") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let kerf_factor_slot = match read_slot(&view, "kerf_factor") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let write_density = match write_slot(&view, "energy_density") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_resolution = match write_slot(&view, "engrave_res") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_kerf = match write_slot(&view, "kerf") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_depth = match write_slot(&view, "mark_depth") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };

    // ★ 成员对作用域里读成员级量 = **两片**:先第一个成员(头),再第二个成员(工件)。
    //   ⇒ 按 `member_offset` 取对应那一片(与 `conf.channel` 同一个坑)。
    for target in 0..view.target_count() {
        let head = member_offset(&view, target, 0);
        let work = member_offset(&view, target, 1);
        let power = match view.read_value(power_slot, head) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let beam = match view.read_value(beam_slot, head) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let feed = match view.read_value(feed_slot, head) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let absorbance = match view.read_value(absorbance_slot, work) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let thickness = match view.read_value(thickness_slot, work) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let engrave_energy = match view.read_value(engrave_slot, work) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cut_energy = match view.read_value(cut_slot, work) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let kerf_factor = match view.read_value(kerf_factor_slot, work) {
            Ok(value) => value,
            Err(code) => return code,
        };

        // ① 能量密度(J/m²)
        let density = if feed * beam != 0.0 {
            power * absorbance / (feed * beam)
        } else {
            0.0
        };
        // ③ 切缝(m)
        let kerf = if cut_energy > 0.0 {
            beam * kerf_factor * (density / cut_energy).max(0.0).sqrt()
        } else {
            0.0
        };
        // ② 雕刻分辨率 = max(光斑, 切缝)
        let resolution = beam.max(kerf);
        // ④ 刻深(m)
        let depth = if engrave_energy > 0.0 {
            thickness * (density / engrave_energy).min(1.0)
        } else {
            0.0
        };

        if view.write_value(write_density, target, density).is_err()
            || view.write_value(write_resolution, target, resolution).is_err()
            || view.write_value(write_kerf, target, kerf).is_err()
            || view.write_value(write_depth, target, depth).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- le.support_contact@1.0 —— 支撑关系(机架 × 台面) --------------------------

/// `le.support_contact@1.0` —— **成员对级**:机架坐在台面上(支撑关系)。
///
/// ★ **为什么是成员对**:间隙与承压都同时取决于**机架**(底面高度、重量)与**台面**
///   (顶面高度、承重、摩擦)⇒ 这是**跨成员的影响** ⇒ 框架的原生归属键就是
///   **声明的关系对**(机架,台面)⇒ 与 (轴,头)、(头,工件) 同一形状。
///
/// * 读集(成员级):机架那一半 `base_z` `mass`;
///   台面那一半 `support_top_z` `load_capacity` `mu_support`;属性 `part_role`;
/// * 写集(对级):`seat_gap` `bearing_margin` `mu_pair`。
///
/// 语义:
/// ① `seat_gap = support_top_z - base_z`(m;0 = 贴合,>0 = 悬空/落不实)
/// ② `bearing_margin = load_capacity - mass · g`(N;≥0 = 台面扛得住)
/// ③ `mu_pair = mu_support`(声明的摩擦系数)
///
/// ★ **诚实边界**:本函数**不解接触动力学** —— 间隙与承压都是**声明出来的装配事实**
///   (底面高度、重量、承重、摩擦系数都是属性)⇒ 它做的是"把装配事实**变成可判据的量**",
///   不是"算出会怎么塌"。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_support_contact(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let base_z_slot = match read_slot(&view, "base_z") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let mass_slot = match read_slot(&view, "mass") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let top_z_slot = match read_slot(&view, "support_top_z") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let capacity_slot = match read_slot(&view, "load_capacity") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let mu_slot = match read_slot(&view, "mu_support") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };

    // ---- L3 接触输入(★**可选**:没声明就用缺省 ⇒ 老空间照旧能跑) ----
    //   机架那一半:脚长 / 脚棱圆角 / 机架材料;台面那一半:台面材料。
    //   ⇒ 脚棱圆角与平面台面构成**线接触**(1/R' = κ_a + κ_b,带号)。
    let foot_length_slot = read_slot(&view, "foot_length");
    let foot_radius_slot = read_slot(&view, "foot_edge_radius");
    let frame_modulus_slot = read_slot(&view, "frame_modulus");
    let frame_poisson_slot = read_slot(&view, "frame_poisson");
    let top_modulus_slot = read_slot(&view, "top_modulus");
    let top_poisson_slot = read_slot(&view, "top_poisson");
    let write_gap = match write_slot(&view, "seat_gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_margin = match write_slot(&view, "bearing_margin") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_mu = match write_slot(&view, "mu_pair") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_violation = match write_slot(&view, "bearing_violation") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };

    // ---- L3 接触输入的**对级写槽**(可选:空间没声明就不写) ----
    let write_contact_force = write_slot(&view, "contact_force");
    let write_contact_length = write_slot(&view, "contact_length");
    let write_curvature_a = write_slot(&view, "curvature_a");
    let write_curvature_b = write_slot(&view, "curvature_b");
    let write_modulus_a = write_slot(&view, "modulus_a");
    let write_poisson_a = write_slot(&view, "poisson_a");
    let write_modulus_b = write_slot(&view, "modulus_b");
    let write_poisson_b = write_slot(&view, "poisson_b");

    // ★ 标准重力(m/s²)—— 承压 = 质量 × g。
    const GRAVITY: f64 = 9.806_65;

    for target in 0..view.target_count() {
        let first = member_offset(&view, target, 0);
        let second = member_offset(&view, target, 1);
        // ★ 两半**按成员对声明的顺序**—— 框架把成员对按 **id 字典序** 规范
        //   ⇒ 这一对是 `["bench","frame"]` ⇒ **半 0 = 台面,半 1 = 机架**。
        //   ★ 与 `le.laser_cut` 同一套办法(它靠 owner 键的 pair 数组定顺序)。
        //   ★ **不读 `part_role`**:那是别的行为也读的量 ⇒ 同层读写集相交 ⇒ 装载期报
        //     `LAYER_CONFLICT` ⇒ 支撑关系要么读它、要么就进不了同层。
        //   ★ 读错半边会**立刻报错**(槽位不存在)⇒ 不会静默算出错的数。
        let (support_at, frame_at) = (first, second);

        let base_z = match view.read_value(base_z_slot, frame_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mass = match view.read_value(mass_slot, frame_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let support_top_z = match view.read_value(top_z_slot, support_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let capacity = match view.read_value(capacity_slot, support_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mu = match view.read_value(mu_slot, support_at) {
            Ok(value) => value,
            Err(code) => return code,
        };

        // ---- L3 接触输入(缺省:脚长 0 / 无圆角 ⇒ 平面-平面 ⇒ 扩展会报"不可判") ----
        let mut contact_inputs = [0.0f64; 6];
        let input_slots = [
            foot_length_slot,
            foot_radius_slot,
            frame_modulus_slot,
            frame_poisson_slot,
            top_modulus_slot,
            top_poisson_slot,
        ];
        for (index, slot) in input_slots.iter().enumerate() {
            let at = if index < 4 { frame_at } else { support_at };
            let value = match slot {
                Some(slot) => match view.read_value(*slot, at) {
                    Ok(value) => value,
                    Err(code) => return code,
                },
                None => 0.0,
            };
            contact_inputs[index] = value;
        }
        let foot_length = contact_inputs[0];
        let foot_edge_radius = contact_inputs[1];
        let frame_modulus = contact_inputs[2];
        let frame_poisson = contact_inputs[3];
        let top_modulus = contact_inputs[4];
        let top_poisson = contact_inputs[5];

        // ① 间隙(m):台面顶面高于机架底面 = 悬空。
        let gap = support_top_z - base_z;
        // ② 承压裕度(N):台面承重 − 机器自重。
        let margin = capacity - mass * GRAVITY;
        // ③ 这一对上的摩擦系数。
        // ② 承压**违规量**(N):台面扛不住的部分(0 = 扛得住)。
        //   ★ 用"违规量"而不是"裕度"⇒ 判据一律是"越小越好、≤ 阈值"⇒ 口径统一。
        let violation = (mass * GRAVITY - capacity).max(0.0);
        if view.write_value(write_gap, target, gap).is_err()
            || view.write_value(write_margin, target, margin).is_err()
            || view.write_value(write_violation, target, violation).is_err()
            || view.write_value(write_mu, target, mu).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }

        // ★ **L3 接触输入**:法向力 = 机架自重;接触长度 = 脚长;
        //   曲率:脚棱圆角(带号)与**平面台面**(κ=0);材料:机架与台面。
        //   ⇒ `le.hertz_contact` 扩展据此算 Hertz 线接触(见 kernel-rs/src/hertz.rs)。
        let contact_force = mass * GRAVITY;
        let curvature_a = if foot_edge_radius > 0.0 {
            1.0 / foot_edge_radius
        } else {
            0.0
        };
        let curvature_b = 0.0;   // 台面顶面 = 平面
        let mut write_opt = |slot: Option<usize>, value: f64| -> bool {
            match slot {
                Some(slot) => view.write_value(slot, target, value).is_ok(),
                None => true,   // 空间没声明 ⇒ 不写(不算错)
            }
        };
        if !write_opt(write_contact_force, contact_force)
            || !write_opt(write_contact_length, foot_length)
            || !write_opt(write_curvature_a, curvature_a)
            || !write_opt(write_curvature_b, curvature_b)
            || !write_opt(write_modulus_a, frame_modulus)
            || !write_opt(write_poisson_a, frame_poisson)
            || !write_opt(write_modulus_b, top_modulus)
            || !write_opt(write_poisson_b, top_poisson)
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- le.axis_closed_loop@1.0 —— 轴的闭环(运动 + 观测 + 校正) -------------------

/// `le.axis_closed_loop@1.0` —— **成员对级**:头沿这条轴的运动学闭环。
///
/// ★ **这个函数是整套模型的核心**,也是**框架约束的直接后果**(MODEL.md §0 C6):
/// 它把"运动—观测—校正"合成一个行为,并在内部做**一步延迟**
/// (`cal_corr` 用**上一轮**的值)。
///
/// * 读集:对级 `pos_act` `pos_prev` `backlash_err` `lost_err` `cal_corr` `cal_dist` `dir_state`
///   + 属性 `cal_interval`;
///   成员级(轴那一半)`pos_target` `cmd_vel` + 属性 `lead` `steps_per_rev` `microsteps`
///   `backlash` `pitch_err_ppm` `thermal_coeff` `axial_compliance` `cut_force`
///   `holding_torque` `tilt_coupling` `travel`;
///   成员级(头那一半)`head_temp` `tilt_x` `tilt_meas_x` + 属性 `ambient_temp` `cam_sigma`;
/// * 写集:对级 `pos_act` `pos_prev` `backlash_err` `pitch_err` `thermal_err` `defl_err`
///   `lost_err` `tilt_err` `err_total` `cam_obs` `cal_corr` `cal_new` `cal_resid`
///   `cal_dist` `dir_state`。
///
/// 逐步语义见 MODEL.md §3(本实现逐条对上)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_axis_closed_loop(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);

    // ---- 对级读槽 ----
    let pos_act_slot = match read_slot(&view, "pos_act") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let backlash_read = match read_slot(&view, "backlash_err") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let lost_read = match read_slot(&view, "lost_err") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cal_corr_slot = match read_slot(&view, "cal_corr") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cal_dist_slot = match read_slot(&view, "cal_dist") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let dir_slot = match read_slot(&view, "dir_state") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let interval_slot = match read_slot(&view, "cal_interval") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };

    // ---- 成员级读槽(轴那一半 / 头那一半) ----
    let role_slot = match read_slot(&view, "part_role") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let pos_target_slot = match read_slot(&view, "pos_target") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cmd_vel_slot = match read_slot(&view, "cmd_vel") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let head_temp_slot = match read_slot(&view, "head_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let tilt_x_slot = match read_slot(&view, "tilt_x") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let tilt_meas_slot = match read_slot(&view, "tilt_meas_x") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let ambient_slot = match read_slot(&view, "ambient_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cam_sigma_slot = match read_slot(&view, "cam_sigma") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let lead_slot = match read_slot(&view, "lead") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let steps_slot = match read_slot(&view, "steps_per_rev") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let micro_slot = match read_slot(&view, "microsteps") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let backlash_attr = match read_slot(&view, "backlash") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let pitch_ppm_slot = match read_slot(&view, "pitch_err_ppm") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let thermal_coeff_slot = match read_slot(&view, "thermal_coeff") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let compliance_slot = match read_slot(&view, "axial_compliance") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cut_force_slot = match read_slot(&view, "cut_force") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let holding_slot = match read_slot(&view, "holding_torque") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let coupling_slot = match read_slot(&view, "tilt_coupling") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let travel_slot = match read_slot(&view, "travel") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };

    // ---- 对级写槽(名字 → 槽下标;顺序与下面的 `values` 数组一一对应) ----
    const WRITE_NAMES: [&str; 17] = [
        "pos_act",
        "pos_prev",
        "backlash_err",
        "pitch_err",
        "thermal_err",
        "defl_err",
        "lost_err",
        "tilt_err",
        "err_total",
        "err_abs",
        "cam_obs",
        "cal_corr",
        "cal_new",
        "cal_resid",
        "cal_dist",
        "dir_state",
        "cal_temp",
    ];
    let mut write_slots: Vec<usize> = Vec::with_capacity(WRITE_NAMES.len());
    for name in WRITE_NAMES {
        match write_slot(&view, name) {
            Some(slot) => write_slots.push(slot),
            None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
        }
    }

    let dt = view.step();
    let time = view.time();

    for target in 0..view.target_count() {
        // ---- 找两半:按**角色**(不靠"第一个/第二个"的字面顺序) ----
        let axis_half = member_offset(&view, target, 0);
        let head_half = member_offset(&view, target, 1);
        let role_a = view
            .read_text_equals(role_slot, axis_half, "axis")
            .unwrap_or(false);
        let role_b = view
            .read_text_equals(role_slot, head_half, "head")
            .unwrap_or(false);
        let (axis_at, head_at) = if role_a && role_b {
            (axis_half, head_half)
        } else if view
            .read_text_equals(role_slot, head_half, "axis")
            .unwrap_or(false)
            && view
                .read_text_equals(role_slot, axis_half, "head")
                .unwrap_or(false)
        {
            (head_half, axis_half)
        } else {
            set_message(&mut *outcome, "成员对里没有 part_role=axis / part_role=head 的两半");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        };

        // ---- 第一步:全部先读进局部变量 ----
        let pos_target = match view.read_value(pos_target_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let _cmd_vel = match view.read_value(cmd_vel_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let head_temp = match view.read_value(head_temp_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tilt_x = match view.read_value(tilt_x_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tilt_meas_x = match view.read_value(tilt_meas_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let ambient = match view.read_value(ambient_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cam_sigma = match view.read_value(cam_sigma_slot, head_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cal_corr_old = match view.read_value(cal_corr_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cal_dist_old = match view.read_value(cal_dist_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let backlash_old = match view.read_value(backlash_read, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let lost_old = match view.read_value(lost_read, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let dir_old = match view.read_value(dir_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pos_act_old = match view.read_value(pos_act_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cal_interval = match view.read_value(interval_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cal_temp_delta = match read_slot(&view, "cal_temp_delta") {
            Some(slot) => match view.read_value(slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            },
            None => 0.0,
        };
        let cal_temp_old = match read_slot(&view, "cal_temp") {
            Some(slot) => match view.read_value(slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            },
            None => 0.0,
        };
        let lead = match view.read_value(lead_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let steps = match view.read_value(steps_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let micro = match view.read_value(micro_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let backlash = match view.read_value(backlash_attr, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pitch_ppm = match view.read_value(pitch_ppm_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let thermal_coeff = match view.read_value(thermal_coeff_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let compliance = match view.read_value(compliance_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cut_force = match view.read_value(cut_force_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let holding_torque = match view.read_value(holding_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let coupling = match view.read_value(coupling_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let travel = match view.read_value(travel_slot, axis_at) {
            Ok(value) => value,
            Err(code) => return code,
        };

        // 运动分辨率 q = lead / (steps_per_rev · microsteps)
        let q = if steps * micro != 0.0 {
            lead / (steps * micro)
        } else {
            0.0
        };

        // ---- 第二步:驱动位置(校正加在命令上) ----
        let mut pos_drive = pos_target + cal_corr_old;
        // ★ **行程限制**:机器走不出 `travel`(行程范围取 `[0, travel]`)
        //   ⇒ 越界时轴停在那儿,而命令还在往前 ⇒ 误差一直涨 ⇒ 判据**不成立**。
        //   (MODEL.md §2.5 的读集里有 `travel`,但 §3 的逐步语义没写它怎么用 ——
        //    这里补上,否则"越界"这件事在模型里根本没有表示。)
        // ★ **限位时不做标定回写**:轴顶在限位上时,观测反映的是"限位"而不是"误差"
        //   ⇒ 拿它去改校正量会让校正量**发散**(每标一次多累积一份限位偏差)。
        let mut clamped = false;
        if travel > 0.0 {
            if pos_drive > travel {
                pos_drive = travel;
                clamped = true;
            } else if pos_drive < 0.0 {
                pos_drive = 0.0;
                clamped = true;
            }
        }

        // ---- 第三步:失动量(方向性滞后,一步一更新) ----
        let d = pos_drive - pos_act_old;
        let (backlash_new, dir_new_state) = if d.abs() > 0.0 {
            let dir_new = if d > 0.0 { 1.0 } else { -1.0 };
            let backlash_new = if dir_new != dir_old {
                // 换向 ⇒ 间隙重新张开
                backlash * dir_new
            } else {
                backlash_old - dir_new * backlash_old.abs().min(d.abs())
            };
            (backlash_new, dir_new)
        } else {
            (backlash_old, dir_old)
        };

        // ---- 第四步:各误差项 ----
        let pitch_err = pitch_ppm * 1e-6 * pos_drive;
        let thermal_err = thermal_coeff * (head_temp - ambient) * pos_drive;
        let defl_err = compliance * cut_force;
        // ★ `tilt_err` = **机架倾斜造成的等效落点偏差**(只作**报告量**,不进位置方程 ——
        //   理由见第七步:倾斜是**观测**的偏置,不是位置的偏置)。
        let tilt_err = coupling * tilt_x;
        // 需要的力矩超过保持力矩 ⇒ 失步,每个子步丢一个步距
        let needed_torque = cut_force.abs() * lead / (2.0 * std::f64::consts::PI);
        let lost_err = if needed_torque > holding_torque {
            lost_old - q
        } else {
            lost_old
        };

        // ---- 第五步:实际位置 ----
        // ★ **倾斜不在这里**:头的倾斜让**相机看到的**位置偏了 `coupling·θ`
        //   (相机分不清"平移"和"歪了")⇒ 它是**观测的偏置**(第七步),不是位置的偏置。
        //   位置方程里只放**机械**误差(失动量 / 导程 / 热伸长 / 挠曲 / 失步)。
        let pos_act_new = pos_drive - backlash_new - pitch_err - thermal_err - defl_err + lost_err;

        // ---- 第六步:总误差(雕刻落点误差) ----
        let err_total_new = pos_act_new - pos_target;

        // ---- 第七步:相机观测(头的相机看固定靶标) ----
        let target_id = view.target_id(target);
        let noise = cam_sigma * pseudo_noise(&target_id, time, 7);
        // ★ **倾斜让相机的推断偏了 `coupling·θ`**:头歪了 ⇒ 靶标在像面上的位置偏了
        //   `coupling·θ` ⇒ 机器**分不清"头平移了"和"头歪了"** ⇒ 这个偏置必须被投影头
        //   提供的独立姿态测量扣掉,否则它会以"位置误差"的名义进入校正。
        let cam_obs_new = pos_act_new + noise + coupling * tilt_x;

        // ---- 第八步:标定(距离或温度触发 ⇒ 校正对下一轮生效) ----
        let moved = (pos_act_new - pos_act_old).abs();
        let mut cal_dist_new = cal_dist_old + moved;
        // ★ **两个触发条件**(真实机器的 SOP 就是这两个):
        //   ① **距离**:每走 `cal_interval` 毫米重标一次(导程误差累积的兜底);
        //   ② **温度**:温升超过 `cal_temp_delta` K 重标一次(热漂移的兜底)
        //      —— ★ 光有①不够:机器**停下来**继续发热时,误差照样长(而①不触发)。
        //   `cal_temp_delta <= 0` ⇒ 关掉温度触发(开环对照用)。
        let temp_drift = (head_temp - cal_temp_old).abs();
        let triggered = !clamped
            && (cal_dist_new >= cal_interval
                || (cal_temp_delta > 0.0 && temp_drift >= cal_temp_delta));
        let (cal_new, cal_resid_new) = if triggered {
            // ① 扣掉**已知的姿态偏置**(投影头测到的 `θ_meas`)⇒ 得到"扣掉偏置后的观测";
            // ② **累积**:校正量是"命令偏移",新的校正 = 旧的校正 - 本次观测到的偏移
            //    (控制器知道它自己命令了多少 ⇒ 能反解出机械误差,并把它补进命令)
            //    ⇒ 这一条是"消除累积误差"能成立的关键:**不累积就会来回振荡**。
            let observed = cam_obs_new - coupling * tilt_meas_x;
            let cal = cal_corr_old - (observed - pos_target);
            cal_dist_new = 0.0;
            let residual = noise.abs() + (coupling * (tilt_x - tilt_meas_x)).abs();
            (cal, residual)
        } else {
            let residual = (cam_obs_new - pos_act_new).abs();
            (cal_corr_old, residual)
        };
        let cal_corr_new = cal_new;
        // ★ 记下**这次标定时的温度** ⇒ 下次用"温升"触发
        let cal_temp_new = if triggered { head_temp } else { cal_temp_old };

        // ---- 第九步:统一写回 ----
        let values: [f64; 17] = [
            pos_act_new,
            pos_act_old,
            backlash_new,
            pitch_err,
            thermal_err,
            defl_err,
            lost_err,
            tilt_err,
            err_total_new,
            // ★ `err_abs`:**总误差的绝对值**。
            //   框架的 `agg: "max"` 是对**有符号**的值取最大 ⇒ 直接拿 `err_total`
            //   求最大会把"一直是负偏差"的情况放过(负数取最大 = 接近 0)⇒
            //   另写一个**非负**的量,`max` 才等于"全程最大误差的绝对值"。
            err_total_new.abs(),
            cam_obs_new,
            cal_corr_new,
            cal_new,
            cal_resid_new,
            cal_dist_new,
            dir_new_state,
            cal_temp_new,
        ];
        for (position, slot) in write_slots.iter().enumerate() {
            if view.write_value(*slot, target, values[position]).is_err() {
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- le.abs_criterion@1.0 —— 判据:绝对值上限 ---------------------------------

/// `le.abs_criterion@1.0` —— 判据:**绝对值上限**。
///
/// * 读集:由**声明**决定(取**第一个**读槽);
/// * 语义:`value = |第一个读槽的值|`;`threshold = params.threshold.value`;
///   `margin = threshold - value`;`conclusion = 成立 if value <= threshold else 不成立`;
/// * 见证点:`{quantity: 第一个读槽的量名, value: **绝对值**, threshold, margin, margin_saturated: false}`。
///
/// > **为什么要有它**:`conf.criterion` 判的是 `value <= threshold`(**有符号**)
/// ⇒ 负的误差会被放过。误差类判据必须先取绝对值。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_abs_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() == 0 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let (name, _) = view.read_ref(0);
    let raw = match view.read_value(0, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let value = raw.abs();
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
            },
        },
    );
    ext::SIMSPACE_OK
}

// ---- le.hertz_contact@1.0 —— 接触扩展(L3) ---------------------------------

/// `le.hertz_contact@1.0` —— **接触扩展**（`settings.contact` 的挂载点）：
/// 对每个候选对做 **Hertz 线接触**闭式计算 ⇒ 接触带宽 / 最大压力 / 最大剪应力 / von Mises。
///
/// ★ **这是内核里第一个真正算接触力学的扩展**（以前只有"间隙/承载"这种**装配事实**）。
///
/// * 读集（每个候选对一组）：`contact_force`(N) · `contact_length`(m) ·
///   `curvature_a`/`curvature_b`(1/m，**带号**) · `modulus_a`/`modulus_b`(Pa) ·
///   `poisson_a`/`poisson_b`(-)
/// * 口径：**外切** `1/R' = κ_a + κ_b`（带号曲率 ⇒ 内凹座自动变号）；
///   相对曲率为 0（平面-平面）⇒ Hertz 线接触**退化** ⇒ 报 `unresolved`（**不编数**）。
/// * 物理与**权威值**的对拍在 [`crate::hertz`]（MDPI 开放论文 + AmesWeb，见那里的单元测试）。
///   ⇒ 本扩展只做「读槽 → 调纯核 → 出 contacts」，物理**不在这里**。
///
/// ★ **诚实边界**：本扩展**只算接触力学**；接触结果**不进判据链**
///   （`settings.contact` 路径的扩展**没有写槽**）⇒ 结论仍只能从信封的接触证据里读。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_le_hertz_contact(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let force_slot = match read_slot(&view, "contact_force") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let length_slot = match read_slot(&view, "contact_length") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let curv_a_slot = match read_slot(&view, "curvature_a") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let curv_b_slot = match read_slot(&view, "curvature_b") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let modulus_a_slot = match read_slot(&view, "modulus_a") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let poisson_a_slot = match read_slot(&view, "poisson_a") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let modulus_b_slot = match read_slot(&view, "modulus_b") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let poisson_b_slot = match read_slot(&view, "poisson_b") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };

    let slots = [
        force_slot,
        length_slot,
        curv_a_slot,
        curv_b_slot,
        modulus_a_slot,
        poisson_a_slot,
        modulus_b_slot,
        poisson_b_slot,
    ];

    // ---- 写槽(可选)：空间声明了 `settings.contact.writes` ⇒ 结果**落成状态量** ⇒ 判据读得到 ----
    let write_p_max = write_slot(&view, "contact_p_max");
    let write_contact_width = write_slot(&view, "contact_width");
    let write_tau_max = write_slot(&view, "contact_tau_max");
    let write_von_mises = write_slot(&view, "contact_von_mises");
    let mut contacts: Vec<Json> = Vec::new();
    for target in 0..view.target_count() {
        let mut values = [0.0f64; 8];
        for (index, slot) in slots.iter().enumerate() {
            values[index] = match view.read_value(*slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
        }
        match crate::hertz::hertz_line_contact_point(
            values[0],
            values[1],
            values[2],
            values[3],
            values[4],
            values[5],
            values[6],
            values[7],
        ) {
            Ok(point) => {
                // ★ 先把结果写进**声明的写槽** ⇒ 内核随后把它们落成状态量。
                let mut put = |slot: Option<usize>, value: f64| -> bool {
                    match slot {
                        Some(slot) => view.write_value(slot, target, value).is_ok(),
                        None => true,
                    }
                };
                put(write_p_max, point.p_max);
                put(write_contact_width, point.contact_width);
                put(write_tau_max, point.tau_max);
                put(write_von_mises, point.von_mises);
                let mut detail = Json::obj();
                detail.set("normal_force", Json::from_f64(point.normal_force));
                detail.set("contact_length", Json::from_f64(point.contact_length));
                detail.set("relative_radius", Json::from_f64(point.relative_radius));
                detail.set("reduced_modulus", Json::from_f64(point.reduced_modulus));
                detail.set("contact_half_width", Json::from_f64(point.contact_half_width));
                detail.set("contact_width", Json::from_f64(point.contact_width));
                detail.set("contact_area", Json::from_f64(point.contact_area));
                detail.set("p_max", Json::from_f64(point.p_max));
                detail.set("tau_max", Json::from_f64(point.tau_max));
                detail.set("tau_max_depth", Json::from_f64(point.tau_max_depth));
                detail.set("von_mises", Json::from_f64(point.von_mises));
                let mut entry = Json::obj();
                entry.set("target", Json::from_i64(target as i64));
                entry.set("point", detail);
                entry.set("unresolved", Json::Bool(false));
                contacts.push(entry);
            }
            Err(reason) => {
                // ★ 算不出来 ⇒ **报 unresolved**（不编数）⇒ 内核会把它算进"不可判"的接触。
                let mut detail = Json::obj();
                detail.set("reason", Json::from_str(&reason));
                let mut entry = Json::obj();
                entry.set("target", Json::from_i64(target as i64));
                entry.set("point", detail);
                entry.set("unresolved", Json::Bool(true));
                contacts.push(entry);
            }
        }
    }
    set_result(
        &mut *outcome,
        &jobj! {
            "contacts" => Json::Arr(contacts),
        },
    );
    ext::SIMSPACE_OK
}
