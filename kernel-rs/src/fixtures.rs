//! 夹具扩展库 `conf-v1` 的 **Rust 实现**。
//!
//! 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) —— **规格的一部分**。
//! Python 侧有一份同规格的实现([`../../conformance/fixtures_py.py`](../../conformance/fixtures_py.py));
//! 两边产出的信封必须**逐字段相同**(差分对拍)。
//!
//! **只能通过 C ABI 进入内核** —— 这正是 ADR-0040 §2 的"扩展边界 = 稳定 C ABI"。

use std::ffi::CString;

use crate::ext::{
    self, ExtView, Registration, Registry, SimspaceCallCtx, SimspaceOutcome,
};
use crate::json::Json;
use crate::jobj;
use crate::units::Dimension;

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

/// 设置**结构化错误**(码 · 位置 · 原因 · 建议 · 细节)—— 与 Python 参考实现逐字一致。
fn set_error(outcome: &mut SimspaceOutcome, value: &Json) {
    let text = crate::json::to_string(value);
    let leaked = CString::new(text).unwrap_or_default();
    outcome.error_json = leaked.into_raw();
}

/// 读槽的下标(按名字);找不到 ⇒ None。
fn read_slot(view: &ExtView, name: &str) -> Option<usize> {
    view.find_read(name)
}

/// 写槽的下标(按名字)。
fn write_slot(view: &ExtView, name: &str) -> Option<usize> {
    view.find_write(name)
}

/// 写一个声明过的写槽(全部目标)。
fn write_all(view: &ExtView, slot: usize, value: f64) -> Result<(), i32> {
    for target in 0..view.target_count() {
        view.write_value(slot, target, value)?;
    }
    Ok(())
}

/// 成员对作用域里,成员级读槽的**两片**布局:先第一个成员,再第二个。
fn member_offset(view: &ExtView, target: usize, which: usize) -> usize {
    let count = view.target_count();
    if which == 0 {
        target
    } else {
        count + target
    }
}

// ---- M-1 行为库 -------------------------------------------------------------

/// `asm.seat_shift@1.0` —— 成员级:就位微移。
///
/// `seat_shift = 1.0e-7 / max(stiffness / 1.0e6, 1.0)`
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_seat_shift(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let stiffness_slot = match read_slot(&view, "stiffness") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let seat_slot = match write_slot(&view, "seat_shift") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let stiffness = match view.read_value(stiffness_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let shift = 1.0e-7 / (stiffness / 1.0e6).max(1.0);
        if view.write_value(seat_slot, target, shift).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `asm.preload@1.0` —— 成员对级:预紧。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_preload(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let nominal_slot = match read_slot(&view, "nominal_gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let stiffness_slot = match read_slot(&view, "stiffness") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let seat_slot = match read_slot(&view, "seat_shift") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let role_slot = match read_slot(&view, "part_role") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let gap_slot = match write_slot(&view, "gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let force_slot = match write_slot(&view, "preload_force") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let count = view.target_count();
    for target in 0..count {
        // 板 = 成员对里 part_role == "plate" 的那一半
        // (**直接比对字节;不建字符串** —— 热路径)
        let role_a = view
            .read_text_equals(role_slot, target, "plate")
            .unwrap_or(false);
        let role_b = view
            .read_text_equals(role_slot, member_offset(&view, target, 1), "plate")
            .unwrap_or(false);
        let which = if role_a {
            0
        } else if role_b {
            1
        } else {
            set_message(&mut *outcome, "成员对里没有 part_role=plate 的成员");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        };
        let offset = member_offset(&view, target, which);
        let nominal = match view.read_value(nominal_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let stiffness = match view.read_value(stiffness_slot, offset) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let seat = match view.read_value(seat_slot, offset) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let gap = nominal + seat;
        let force = stiffness * gap;
        if view.write_value(gap_slot, target, gap).is_err()
            || view.write_value(force_slot, target, force).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `asm.contact_eval@1.0` —— 成员对级:接触。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_contact_eval(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let gap_slot = match read_slot(&view, "gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let preload_slot = match read_slot(&view, "preload_force") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let limit_slot = match read_slot(&view, "contact_limit") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let state_slot = match write_slot(&view, "contact_state") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let area_slot = match write_slot(&view, "contact_area") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let force_slot = match write_slot(&view, "normal_force") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let gap = match view.read_value(gap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let limit = match view.read_value(limit_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let preload = match view.read_value(preload_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let in_contact = gap <= limit;
        let state = if in_contact { 1.0 } else { 0.0 };
        let area = if in_contact { 3.14e-4 } else { 0.0 };
        let force = if in_contact { preload } else { 0.0 };
        if view.write_value(state_slot, target, state).is_err()
            || view.write_value(area_slot, target, area).is_err()
            || view.write_value(force_slot, target, force).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `asm.friction@1.0` —— 成员对级:摩擦。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_friction(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let state_slot = match read_slot(&view, "contact_state") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let target_slot = match read_slot(&view, "target_friction") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let slip_slot = match read_slot(&view, "slip") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let coeff_slot = match write_slot(&view, "friction_coeff") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_slip = match write_slot(&view, "slip") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let state = match view.read_value(state_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let target_friction = match view.read_value(target_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let slip = match view.read_value(slip_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let coeff = if state >= 1.0 { target_friction } else { 0.0 };
        if view.write_value(coeff_slot, target, coeff).is_err()
            || view.write_value(write_slip, target, slip + 1.0e-6).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `asm.contact@1.0` —— 外部接触定义。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_contact(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let gap_slot = match read_slot(&view, "gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let limit_slot = match read_slot(&view, "contact_limit") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let mut contacts: Vec<Json> = Vec::new();
    for target in 0..view.target_count() {
        let gap = match view.read_value(gap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let limit = match view.read_value(limit_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if gap > limit {
            continue;
        }
        contacts.push(jobj! {
            "target" => Json::from_i64(target as i64),
            "point" => jobj! {
                "kind" => Json::from_str("face"),
                "gap" => Json::from_f64(gap),
            },
        });
    }
    set_result(&mut *outcome, &jobj! { "contacts" => Json::Arr(contacts) });
    ext::SIMSPACE_OK
}

/// `asm.gap_criterion@1.0` —— 判据:接触面容差(一次只判一个面)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_gap_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let gap_slot = match read_slot(&view, "gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let value = match view.read_value(gap_slot, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };
    let threshold = match params
        .get("threshold")
        .and_then(|t| t.get("value"))
        .and_then(|v| v.as_f64())
    {
        Some(value) => value,
        None => return ext::SIMSPACE_ERR_BAD_RESULT,
    };
    let cap = params.get("margin_cap").and_then(|v| v.as_f64());
    let mut margin = threshold - value;
    let mut saturated = false;
    if let Some(cap) = cap {
        if margin > cap {
            margin = cap;
            saturated = true;
        }
    }
    let conclusion = if value <= threshold { "成立" } else { "不成立" };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(conclusion),
            "witness" => jobj! {
                "quantity" => Json::from_str("gap"),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(margin),
                "margin_saturated" => Json::Bool(saturated),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `asm.aggregate_criterion@1.0` —— **反面判据**:想把 20 个面压成一个数。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aggregate_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let gap_slot = match read_slot(&view, "gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    // 试图读**别的**作用对象的量 ⇒ 能力式供给必须挡住
    if let Err(code) = view.request_read("gap", "pair", None, Some("bolt_01+plate_01")) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("CROSS_TARGET_READ"),
                "location" => Json::from_str("view/gap@pair"),
                "reason" => Json::from_str("扩展试图读别的作用对象的量:bolt_01+plate_01"),
                "suggestion" => Json::from_str("一次判定只针对一个作用对象;聚合归调用方"),
                "detail" => jobj! {
                    "bound" => Json::from_str(&view.owner_text()),
                    "requested" => Json::from_str("bolt_01+plate_01"),
                },
            },
        );
        return code;
    }
    let value = match view.read_value(gap_slot, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if value <= 0.0005 { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str("gap"),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(0.0005),
                "margin" => Json::from_f64(0.0005 - value),
                "margin_saturated" => Json::Bool(false),
            },
        },
    );
    ext::SIMSPACE_OK
}

// ---- 通用件 -----------------------------------------------------------------

/// `conf.setter@1.0` —— 把每一个声明的写槽写成常量 1.0。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_setter(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for index in 0..view.write_count() {
        if write_all(&view, index, 1.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.setter_zero@1.0` —— 把每一个声明的写槽写成常量 0.0。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_setter_zero(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for index in 0..view.write_count() {
        if write_all(&view, index, 0.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.toggle@1.0` —— `connected = 1 - connected`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_toggle(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let connected_slot = match read_slot(&view, "connected") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let write_slot = match write_slot(&view, "connected") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let old = match view.read_value(connected_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if view.write_value(write_slot, target, 1.0 - old).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.criterion@1.0` —— 通用判据(第一个读槽 vs 阈值)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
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
        .and_then(|t| t.get("value"))
        .and_then(|v| v.as_f64())
    {
        Some(value) => value,
        None => return ext::SIMSPACE_ERR_BAD_RESULT,
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if value <= threshold { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(threshold - value),
                "margin_saturated" => Json::Bool(false),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `conf.load_time@1.0` —— 装载期扩展:产出一个成员 + 一个属性。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_load_time(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    let member = jobj! {
        "id" => Json::from_str("gen_box"),
        "pose" => jobj! {
            "position" => Json::Arr(vec![
                Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0),
            ]),
        },
        "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
        "vars" => jobj! {
            "slot" => jobj! {
                "dim" => Json::from_str("m"),
                "value" => Json::from_f64(0.0),
            },
        },
    };
    let attribute = jobj! {
        "name" => Json::from_str("gen_limit"),
        "owner" => jobj! { "member" => Json::from_str("gen_box") },
        "dim" => Json::from_str("m"),
        "value" => Json::from_f64(1.0),
        "source" => jobj! {
            "id" => Json::from_str("conf.load_time"),
            "version" => Json::from_str("1.0"),
        },
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "members" => Json::Arr(vec![member]),
            "attributes" => Json::Arr(vec![attribute]),
        },
    );
    ext::SIMSPACE_OK
}

// ---- 会犯错的扩展 -----------------------------------------------------------

/// `conf.overreach@1.0` —— 读没声明的量 ⇒ `UNDECLARED_READ`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_overreach(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let mut allowed: Vec<Json> = (0..view.read_count())
        .map(|index| Json::from_str(&view.read_text_of(index)))
        .collect();
    allowed.sort_by_key(|value| value.as_str().unwrap_or("").to_string());
    if let Err(code) = view.request_read("label", "member", None, None) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("UNDECLARED_READ"),
                "location" => Json::from_str("view/label@member"),
                "reason" => Json::from_str("扩展读了它没声明的量:label@member"),
                "suggestion" => Json::from_str("能力式供给:未声明的量拿不到;请把它加进函数的读集"),
                "detail" => jobj! {
                    "quantity" => Json::from_str("label@member"),
                    "allowed" => Json::Arr(allowed),
                },
            },
        );
        return code;
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.cross_target@1.0` —— 读别的作用对象的量 ⇒ `CROSS_TARGET_READ`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_cross_target(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() == 0 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let (name, mode) = view.read_ref(0);
    if let Err(code) = view.request_read(&name, &mode, Some("m_other"), None) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("CROSS_TARGET_READ"),
                "location" => Json::from_str(&format!("view/{}@{}", name, mode)),
                "reason" => Json::from_str("扩展试图读别的成员的量:m_other"),
                "detail" => jobj! {
                    "bound" => Json::from_str(&view.owner_text()),
                    "requested" => Json::from_str("m_other"),
                },
            },
        );
        return code;
    }
    for index in 0..view.write_count() {
        if write_all(&view, index, 1.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.declared_no_write@1.0` —— 声明写却不写 ⇒ `WRITE_NOT_PERFORMED`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_declared_no_write(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.declared_no_read@1.0` —— 声明读 X 却**既不取值也不找槽** ⇒ `READ_NOT_PERFORMED`。
///
/// ★ **写侧是干净的**(把声明写的都写了)⇒ 写侧对账放行 ⇒ 红的只可能是**读侧对账**。
/// ★ 这就是写侧 `conf.declared_no_write` 的**读侧对偶**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_declared_no_read(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    // ★ **不碰任何读槽**(既不 `find_read` 也不 `read_value`)⇒ 读侧对账会红。
    for index in 0..view.write_count() {
        if write_all(&view, index, 1.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.undeclared_write@1.0` —— 写没声明的量 ⇒ `UNDECLARED_WRITE`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_undeclared_write(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for index in 0..view.write_count() {
        if write_all(&view, index, 1.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    if let Err(code) = view.request_write("label", "member", 0, 1.0) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("UNDECLARED_WRITE"),
                "reason" => Json::from_str("写了没声明的量:label@member"),
                "detail" => jobj! {
                    "undeclared" => Json::Arr(vec![Json::from_str("label@member")]),
                },
            },
        );
        return code;
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.cross_target_write@1.0` —— 写不属于本次作用域的量 ⇒ `CROSS_TARGET_WRITE`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_cross_target_write(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for index in 0..view.write_count() {
        if write_all(&view, index, 1.0).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    // 目标下标越界 ⇒ 写了不属于本次作用域的量
    if let Err(code) = view.request_write("slot", "member", view.target_count(), 1.0) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("CROSS_TARGET_WRITE"),
                "reason" => Json::from_str("扩展写了不属于本次作用对象的量:m_other"),
                "detail" => jobj! {
                    "bound" => Json::from_str(&view.owner_text()),
                    "written" => Json::from_str("m_other"),
                },
            },
        );
        return code;
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.crash@1.0` —— 直接崩 ⇒ 崩溃分类。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_crash(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    set_error(
        &mut *outcome,
        &jobj! {
            "code" => Json::from_str("EXTENSION_ERROR"),
            "reason" => Json::from_str("扩展实现抛出异常:RuntimeError: 扩展故意崩了"),
            "witness" => jobj! {
                "time" => Json::from_f64(view.time()),
                "target" => Json::from_str(&view.target_id(0)),
            },
        },
    );
    ext::SIMSPACE_ERR_CRASH
}

/// `conf.non_finite@1.0` —— **写非有限值**(违约)⇒ 内核必须报错,不许静默收。
///
/// 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) —— 规格的一部分。
///
/// ⚠ 它**故意**违约:写 NaN 到每一个声明的写槽 ⇒ 触发 ADR-0041 的**写侧**诊断
/// (`NON_FINITE_VALUE` · 分类 `definition` ⇒ 退出码 2)⇒ **那次写不生效**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_non_finite(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for index in 0..view.write_count() {
        if write_all(&view, index, f64::NAN).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.non_finite_result@1.0` —— 判据的返回值里有**非有限值**(裸 `NaN`)⇒ 内核拒收。
///
/// 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) —— 规格的一部分。
///
/// ⚠ 它**故意**违约:见证点里写一个裸的 `NaN` ⇒ 整个返回值**不是合法 JSON**
/// ⇒ 内核拒收(ADR-0041)⇒ 结论落**判不了**,**信封仍然是合法 JSON**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_non_finite_result(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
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
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str("成立"),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(1.0),
                // 0/0 ⇒ NaN ⇒ 写出来是裸的 `NaN` ⇒ **不是合法 JSON**
                "margin" => Json::from_f64(f64::NAN),
                "margin_saturated" => Json::Bool(false),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `conf.bad_result@1.0` —— 返回值不是对象 ⇒ `BAD_EXTENSION_RESULT`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_bad_result(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    let text = CString::new("[\"not\",\"a\",\"mapping\"]").unwrap_or_default();
    (*outcome).result_json = text.into_raw();
    ext::SIMSPACE_OK
}

// ---- 会犯错的判据 -----------------------------------------------------------

/// `conf.crash_criterion@1.0` —— 判据自身崩了。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_crash_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    set_message(&mut *outcome, "判据写错了");
    set_error(
        &mut *outcome,
        &jobj! {
            "code" => Json::from_str("CRITERION_ERROR"),
            "reason" => Json::from_str("判据实现抛出异常:ValueError: 判据写错了"),
            "suggestion" => Json::from_str("判据写错是『错误』,不是『不成立』"),
        },
    );
    ext::SIMSPACE_ERR_CRITERION_ERROR
}

/// `conf.bad_criterion@1.0` —— 返回不合法结论。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_bad_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str("也许"),
            "witness" => jobj! {
                "quantity" => Json::from_str("slot"),
                "value" => Json::from_f64(1.0),
                "threshold" => Json::from_f64(1.0),
                "margin" => Json::from_f64(0.0),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `conf.no_witness@1.0` —— 有结论没见证点。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_no_witness(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    set_result(&mut *outcome, &jobj! { "conclusion" => Json::from_str("成立") });
    ext::SIMSPACE_OK
}

/// `conf.witness_outside@1.0` —— 见证点引用读集外的量。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_witness_outside(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str("成立"),
            "witness" => jobj! {
                "quantity" => Json::from_str("not_in_reads"),
                "value" => Json::from_f64(1.0),
                "threshold" => Json::from_f64(1.0),
                "margin" => Json::from_f64(0.0),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `conf.foreign_criterion@1.0` —— 试图读别的作用对象的量。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_foreign_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let gap_slot = match read_slot(&view, "gap") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    if let Err(code) = view.request_read("gap", "pair", None, Some("bolt_01+plate_01")) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("CROSS_TARGET_READ"),
                "location" => Json::from_str("view/gap@pair"),
                "reason" => Json::from_str("扩展试图读别的作用对象的量:bolt_01+plate_01"),
                "suggestion" => Json::from_str("一次判定只针对一个作用对象;聚合归调用方"),
                "detail" => jobj! {
                    "bound" => Json::from_str(&view.owner_text()),
                    "requested" => Json::from_str("bolt_01+plate_01"),
                },
            },
        );
        return code;
    }
    let value = match view.read_value(gap_slot, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str("成立"),
            "witness" => jobj! {
                "quantity" => Json::from_str("gap"),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(1.0),
                "margin" => Json::from_f64(1.0 - value),
            },
        },
    );
    ext::SIMSPACE_OK
}

// ---- 会犯错的接触定义 -------------------------------------------------------

/// `conf.unresolved_contact@1.0` —— 给一个未解析的接触点。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_unresolved_contact(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let slot = match read_slot(&view, "pair_slot") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let mut contacts: Vec<Json> = Vec::new();
    for target in 0..view.target_count() {
        let value = match view.read_value(slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if value > 0.0 {
            continue;
        }
        contacts.push(jobj! {
            "target" => Json::from_i64(target as i64),
            "point" => jobj! {
                "kind" => Json::from_str("face"),
                "value" => Json::from_f64(value),
            },
            "unresolved" => Json::Bool(true),
        });
    }
    set_result(&mut *outcome, &jobj! { "contacts" => Json::Arr(contacts) });
    ext::SIMSPACE_OK
}

/// `conf.pair_contact@1.0` —— 槽值 ≤ 0 ⇒ 接触。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_pair_contact(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let slot = match read_slot(&view, "pair_slot") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let mut contacts: Vec<Json> = Vec::new();
    for target in 0..view.target_count() {
        let value = match view.read_value(slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if value > 0.0 {
            continue;
        }
        contacts.push(jobj! {
            "target" => Json::from_i64(target as i64),
            "point" => jobj! {
                "kind" => Json::from_str("face"),
                "value" => Json::from_f64(value),
            },
        });
    }
    set_result(&mut *outcome, &jobj! { "contacts" => Json::Arr(contacts) });
    ext::SIMSPACE_OK
}

/// `conf.bad_contact_result@1.0` —— `contacts` 不是列表。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_bad_contact_result(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let _ = ctx;
    set_result(&mut *outcome, &jobj! { "contacts" => Json::from_str("not-a-list") });
    ext::SIMSPACE_OK
}

// ---- 散热器 + 风扇的行为库(走查手册主线 B) ------------------------------------
//
// 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §7 —— 规格的一部分。
//
// ⚠ **框架一行没改**:这一段只是**多注册了几个外部程序**(行为库是外置的)。

/// 风扇风量系数:m^3/s per (1/s)(`conf.fan_curve`)。
const FAN_K_CURVE: f64 = 0.01;

/// 风扇压升系数:Pa*s^2 per (1/s)^2(`conf.fan_curve`)。
const FAN_K_FAN: f64 = 0.02;

/// `conf.fan_curve@1.0` —— 风扇曲线:转速 ⇒ 风量 / 压升。
///
/// `fan_flow = k_curve * rpm`;`fan_dp = k_fan * rpm^2`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_fan_curve(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let rpm_slot = match read_slot(&view, "rpm") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let flow_slot = match write_slot(&view, "fan_flow") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let dp_slot = match write_slot(&view, "fan_dp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let rpm = match view.read_value(rpm_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let flow = FAN_K_CURVE * rpm;
        let dp = FAN_K_FAN * rpm * rpm;
        if view.write_value(flow_slot, target, flow).is_err()
            || view.write_value(dp_slot, target, dp).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.channel@1.0` —— 风道:压差 ⇒ 流量。
///
/// `path_dp = fan_dp`(成员对里 **`part_role == "fan"`** 的那一半);`path_flow = path_dp / channel_R`。
///
/// ⚠ **为什么按 `part_role` 找、而不是"取第一个成员"**:
/// 成员对按 **id 字典序**规范(`core_01` < `fan_01` ⇒ 前者是 `member_a`)——
/// "第一个成员"由**名字**决定,不由声明顺序决定 ⇒ 按角色找才稳。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_channel(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let dp_slot = match read_slot(&view, "fan_dp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let role_slot = match read_slot(&view, "part_role") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let resistance_slot = match read_slot(&view, "channel_R") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let out_dp_slot = match write_slot(&view, "path_dp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let flow_slot = match write_slot(&view, "path_flow") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let count = view.target_count();
    for target in 0..count {
        // 成员级读槽在成员对作用域里是**两片**:先所有目标的第一个成员,再第二个成员。
        let role_a = view.read_text_equals(role_slot, target, "fan").unwrap_or(false);
        let role_b = view
            .read_text_equals(role_slot, member_offset(&view, target, 1), "fan")
            .unwrap_or(false);
        let which = if role_a {
            0
        } else if role_b {
            1
        } else {
            set_message(&mut *outcome, "成员对里没有 part_role=fan 的成员");
            return ext::SIMSPACE_ERR_BAD_RESULT;
        };
        let offset = member_offset(&view, target, which);
        let dp = match view.read_value(dp_slot, offset) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let resistance = match view.read_value(resistance_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let flow = if resistance == 0.0 { 0.0 } else { dp / resistance };
        if view.write_value(out_dp_slot, target, dp).is_err()
            || view.write_value(flow_slot, target, flow).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.air_flow@1.0` —— 一维平流:风速松弛 + 热平衡(温升)。
///
/// ① `v_up = path_flow / path_area`;② `v ← v + air_dt * (v_up - v) / path_length`;
/// ③ `temp_rise ← temp_rise + air_dt * core_heat / (rho * path_flow * cp)`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_air_flow(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let flow_slot = match read_slot(&view, "path_flow") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let speed_slot = match read_slot(&view, "v") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let dt_slot = match read_slot(&view, "air_dt") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let length_slot = match read_slot(&view, "path_length") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let area_slot = match read_slot(&view, "path_area") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let heat_slot = match read_slot(&view, "core_heat") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let rho_slot = match read_slot(&view, "rho") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cp_slot = match read_slot(&view, "cp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let rise_slot = match read_slot(&view, "temp_rise") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let write_speed_slot = match write_slot(&view, "v") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let write_rise_slot = match write_slot(&view, "temp_rise") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let flow = match view.read_value(flow_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let speed = match view.read_value(speed_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let dt = match view.read_value(dt_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let length = match view.read_value(length_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let area = match view.read_value(area_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let heat = match view.read_value(heat_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rho = match view.read_value(rho_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cp = match view.read_value(cp_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let upstream = if area == 0.0 { 0.0 } else { flow / area };
        let next_speed = if length == 0.0 {
            speed
        } else {
            speed + dt * (upstream - speed) / length
        };
        let capacity = rho * flow * cp;
        let rise = match view.read_value(rise_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let next_rise = if capacity == 0.0 { 0.0 } else { rise + dt * heat / capacity };
        if view.write_value(write_speed_slot, target, next_speed).is_err()
            || view.write_value(write_rise_slot, target, next_rise).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.fan_force@1.0` —— 抽风力:局部风速 ⇒ 叶片受力。
///
/// `blade_load = cd * rho * blade_area * v^2`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_fan_force(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let speed_slot = match read_slot(&view, "v") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let cd_slot = match read_slot(&view, "cd") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let rho_slot = match read_slot(&view, "rho") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let area_slot = match read_slot(&view, "blade_area") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let load_slot = match write_slot(&view, "blade_load") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    for target in 0..view.target_count() {
        let speed = match view.read_value(speed_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cd = match view.read_value(cd_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rho = match view.read_value(rho_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let area = match view.read_value(area_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let load = cd * rho * area * speed * speed;
        if view.write_value(load_slot, target, load).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `conf.min_criterion@1.0` —— 判据:**下限**(值 ≥ 阈值 ⇒ 成立)。
///
/// `margin = value - threshold`;`conclusion = 成立 if value >= threshold else 不成立`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_min_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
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
        .and_then(|t| t.get("value"))
        .and_then(|v| v.as_f64())
    {
        Some(value) => value,
        None => return ext::SIMSPACE_ERR_BAD_RESULT,
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if value >= threshold { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(value - threshold),
                "margin_saturated" => Json::Bool(false),
            },
        },
    );
    ext::SIMSPACE_OK
}

// ---- 邻座互热(非局部 · 配方①) -------------------------------------------------
//
// 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §7.8 —— 规格的一部分。
//
// ⚠ **本夹具里没有常量**:数值(`core_temp` · `coupling`)全在**定义**里(属性 · 只读)。

/// `conf.cross_heat@1.0` —— 邻座互热(声明期关系对上的跨成员影响)。
///
/// ① `cross_heat = coupling * |core_temp[a] - core_temp[b]|`;
/// ② `cross_heat_total ← cross_heat_total + cross_heat`(逐对累计 = 关系级历史)。
///
/// ⚠ **成员对作用域里读成员级量 = 两片**:先所有目标的**第一个**成员,再所有目标的**第二个**成员
/// ⇒ 按 `member_offset` 取对应那一片(与 `conf.channel` 同一个坑)。
///
/// ⚠ **用绝对值** ⇒ 与成员对的排序无关(成员对按 id 字典序规范:`core_01` 是第一个)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_cross_heat(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let temp_slot = match read_slot(&view, "core_temp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let coupling_slot = match read_slot(&view, "coupling") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let total_read_slot = match read_slot(&view, "cross_heat_total") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let heat_slot = match write_slot(&view, "cross_heat") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let total_write_slot = match write_slot(&view, "cross_heat_total") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let count = view.target_count();
    for target in 0..count {
        let temp_a = match view.read_value(temp_slot, member_offset(&view, target, 0)) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let temp_b = match view.read_value(temp_slot, member_offset(&view, target, 1)) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let coupling = match view.read_value(coupling_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let heat = coupling * (temp_a - temp_b).abs();
        let total = match view.read_value(total_read_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if view.write_value(heat_slot, target, heat).is_err()
            || view.write_value(total_write_slot, target, total + heat).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- 训练结构 M0(提案规格) ---------------------------------------------------
//
// 规格:[`../../docs/design/cell-training/fixtures-spec.md`](../../docs/design/cell-training/fixtures-spec.md)
// —— **提案**,未进 conformance/fixtures.md。
//
// ⚠ 与提案规格的偏离(实跑结论,详见 docs/design/cell-training/run-report.md):
// ① 配方②(成员作用域一次拿全部声明对)在内核取数计划里取不到值
//    (`slot_plan`:pair 量在 member 作用域 ⇒ 全 NONE)⇒ 介质物理与电导可塑性
//    **熔进一个成员作用域函数** `sub.training_step`(自边在依赖图里被跳过 ⇒ 声明环合法);
// ② `sub.clamp_protocol` 不再写 `err`(读 s ⇒ 与 training_step 成环)—— err 由 training_step 写;
// ③ 配对级 g/corr/dw_total/g_sat 由 `sub.conductance_report`(成员对作用域)从端口镜像出来,
//    专供判据与证据(判定对象与被判定者仍分离:可塑性在 training_step,报告函数不做物理)。
//
// ★ 端口命名法:一对 (a, b)(id 字典序,a = member_a)⇒ 成员级端口量
//   `gsp_a__b`(电导)· `csp_a__b`(相关性 EMA)· `dwp_a__b`(累计|Δg|)· `ssp_a__b`(触顶 0/1),
//   **两个端点都声明且值恒相同**(各自从相同的冻结读片算出 ⇒ 确定性一致)。
//   逐对参数同法:`kp_a__b`(kappa)· `rp_a__b`(rho)· `bp_a__b`(corr_baseline)·
//   `np_a__b`(g_min)· `xp_a__b`(g_max)—— 端点各存一份相同副本。
// ★ 夹具里没有常量:全部数值在定义的属性里。

/// `sub.clamp_protocol@1.0` —— 钳制协议(方波;协议表 = 模式串 + 周期 + 幅值,全是属性)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_sub_clamp_protocol(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let amp_slot = match read_slot(&view, "clamp_amp") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let period_slot = match read_slot(&view, "clamp_period") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let pattern_slot = match read_slot(&view, "clamp_pattern") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let clamp_slot = match write_slot(&view, "clamp_i") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let t = view.time();
    for target in 0..view.target_count() {
        let amp = match view.read_value(amp_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let period = match view.read_value(period_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pattern = match view.read_text(pattern_slot, target) {
            Ok(text) => text,
            Err(code) => return code,
        };
        if pattern.is_empty() || !pattern.chars().all(|c| c == '0' || c == '1') {
            set_message(
                &mut *outcome,
                "clamp_pattern 为空串或含 \"0\"/\"1\" 之外的字符",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let k = if t < 0.0 || period <= 0.0 {
            0i64
        } else {
            (t / period).floor() as i64
        };
        let byte = pattern.as_bytes()[(k as usize) % pattern.len()];
        // sub-v2:保持窗口(可选属性 hold_from/hold_to)内钳制强制为 0 —— 撤输入是保持段定义。
        let in_hold = match (
            sub_optional_value(&view, "hold_from", target),
            sub_optional_value(&view, "hold_to", target),
        ) {
            (Some(hf), Some(ht)) => t >= hf && t < ht,
            _ => false,
        };
        let value = if in_hold {
            0.0
        } else if byte == b'1' {
            amp
        } else {
            0.0
        };
        if view.write_value(clamp_slot, target, value).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// 训练结构共用的端口/参数命名法(一对 (a,b) ⇒ 量名后缀 "a__b")。
fn sub_pair_suffix(view: &ExtView, target: usize) -> String {
    let a = view.member(target, 0).unwrap_or_default();
    let b = view.member(target, 1).unwrap_or_default();
    format!("{}__{}", a, b)
}

/// 在成员作用域里按 id 找目标下标(小规模 O(n²);M0 = 12 个成员)。
fn sub_member_index(view: &ExtView, id: &str) -> Option<usize> {
    (0..view.target_count()).find(|&index| view.target_id(index) == id)
}

/// 解析 nbr_map(分号分隔的邻居 id 表)。
fn sub_parse_neighbors(text: &str) -> Vec<&str> {
    text.split(';')
        .map(|entry| entry.trim())
        .filter(|entry| !entry.is_empty())
        .collect()
}

// ---- sub-v2:非生物介质路线的三个物理效应(保持衰减 / 器件方差 / 运行期噪声) ----
// 只在**声明了保持窗口**(hold_from + hold_to 属性)的定义里生效;
// M0 旧定义不声明这些量 ⇒ 走原路径,逐位复现(回归验证见 routes-report.md)。
// 零依赖纪律:确定性散列用 FNV-1a + xorshift64*,无第三方库、无外部熵源。

/// FNV-1a 64 位(确定性;同 seed 同 key ⇒ 同值)。
fn sub_hash_bytes(seed: u64, key: &[u8]) -> u64 {
    let mut h: u64 = seed ^ 0xcbf2_9ce4_8422_2325;
    for &b in key {
        h ^= b as u64;
        h = h.wrapping_mul(0x0000_0100_0000_01b3);
    }
    h
}

/// xorshift64* ⇒ [0,1) 均匀。
fn sub_hash_uniform(h: u64) -> f64 {
    let mut x = h;
    x ^= x >> 12;
    x = x.wrapping_mul(0x2545_F491_4F6C_DD1D);
    x ^= x >> 25;
    x ^= x >> 27;
    ((x >> 11) as f64) / ((1u64 << 53) as f64)
}

/// [-1,1) 零均值符号均匀量(seed 固定 ⇒ 每对器件方差固定;key 含时刻 ⇒ 每步换新)。
fn sub_uniform_signed(seed: u64, key: &[u8]) -> f64 {
    2.0 * sub_hash_uniform(sub_hash_bytes(seed, key)) - 1.0
}

/// 读可选的成员属性(未声明 ⇒ None;读集没声明就**不去要**,这是能力式供给的正用)。
fn sub_optional_value(view: &ExtView, name: &str, target: usize) -> Option<f64> {
    view.find_read(name)
        .and_then(|slot| view.read_value(slot, target).ok())
}

/// `sub.training_step@1.0` —— 介质信号弛豫 + 电导可塑性(**熔进一个成员作用域调用**)。
///
/// 一次调用处理全部成员;邻居求和在扩展内部按 nbr_map 做(配方②的可行形态:
/// "一次调用内全局计算"—— 成员对数据经**端口量**进来,框架不做邻接计算)。
/// 语义(全部数值来自属性,夹具无常量):
///   ① 逐对(端口读冻结副本,两端各自算出相同结果):
///      corr' = (1−rho)·corr + rho·(s_a·s_b)
///      g_raw = g + kappa·(corr' − corr_baseline);g = min(max(g_raw, g_min), g_max)
///      g_sat = (g_raw ≠ g);dw' = dw + |g − g_prev|
///   ② 逐成员:drive = (Σ_p g_p·(s_j − s_i) + clamp_i) / g_ref_i
///      s' = s + (Δt / tau)·(drive − s)(一阶 Euler;发散经数值域契约报错,不 clamp)
///   ③ err = (part_role == "output") ? |s' − target_v| : 0
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_sub_training_step(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let s_slot = match read_slot(&view, "s") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let clamp_slot = match read_slot(&view, "clamp_i") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let tau_slot = match read_slot(&view, "tau") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let gref_slot = match read_slot(&view, "g_ref") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let nbr_slot = match read_slot(&view, "nbr_map") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let role_slot = match read_slot(&view, "part_role") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let target_slot = match read_slot(&view, "target_v") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
    };
    let s_write = match write_slot(&view, "s") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let err_write = match write_slot(&view, "err") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let dt = view.step();
    let t = view.time();
    let count = view.target_count();
    // 先读冻结全片、算好全部新值,再统一写回(读槽是步初冻结的独立缓冲 ⇒
    // 第一遍里写端口不影响后续读;两端各自写出相同的端口值 ⇒ 无写冲突)。
    let mut new_s: Vec<f64> = Vec::with_capacity(count);
    let mut new_err: Vec<f64> = Vec::with_capacity(count);
    for target in 0..count {
        let s_i = match view.read_value(s_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let clamp_i = match view.read_value(clamp_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tau = match view.read_value(tau_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let g_ref = match view.read_value(gref_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let my_id = view.target_id(target);
        let nbr_text = match view.read_text(nbr_slot, target) {
            Ok(text) => text,
            Err(code) => return code,
        };
        // ---- sub-v2 可选物理参数(全部"未声明 ⇒ 中性";M0 旧定义不声明 ⇒ 原路径逐位不变) ----
        let hold_from = sub_optional_value(&view, "hold_from", target);
        let hold_to = sub_optional_value(&view, "hold_to", target);
        let extended = hold_from.is_some() && hold_to.is_some();
        let in_hold = extended && t >= hold_from.unwrap() && t < hold_to.unwrap();
        let ret_tau = sub_optional_value(&view, "ret_tau", target);
        let ret_base = sub_optional_value(&view, "ret_base", target);
        let dev_sigma = sub_optional_value(&view, "dev_sigma", target)
            .unwrap_or(0.0)
            .clamp(0.0, 1.0e6);
        let noise_eta = sub_optional_value(&view, "noise_eta", target);
        let write_limit = sub_optional_value(&view, "write_limit", target);
        let dev_seed = sub_optional_value(&view, "dev_seed", target)
            .unwrap_or(0.0)
            .to_bits();
        let mut sum = 0.0f64;
        for nbr_id in sub_parse_neighbors(&nbr_text) {
            let nbr_index = match sub_member_index(&view, nbr_id) {
                Some(index) => index,
                None => {
                    set_message(
                        &mut *outcome,
                        &format!("nbr_map 引用了不存在的成员:{}", nbr_id),
                    );
                    return ext::SIMSPACE_ERR_BAD_RESULT;
                }
            };
            let s_j = match view.read_value(s_slot, nbr_index) {
                Ok(value) => value,
                Err(code) => return code,
            };
            // 规范对:a = id 字典序较小者(与 conductance_report 的命名同一规则)
            let (a, b): (&str, &str) = if my_id.as_str() < nbr_id {
                (my_id.as_str(), nbr_id)
            } else {
                (nbr_id, my_id.as_str())
            };
            let suffix = format!("{}__{}", a, b);
            let g_slot = match read_slot(&view, &format!("gsp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let corr_slot = match read_slot(&view, &format!("csp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let dw_slot = match read_slot(&view, &format!("dwp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let kappa_slot = match read_slot(&view, &format!("kp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let rho_slot = match read_slot(&view, &format!("rp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let base_slot = match read_slot(&view, &format!("bp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let gmin_slot = match read_slot(&view, &format!("np_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            let gmax_slot = match read_slot(&view, &format!("xp_{}", suffix)) {
                Some(slot) => slot,
                None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
            };
            // 端口与逐对参数都读**自己这一份**副本(两端副本恒相同 ⇒ 确定性一致)
            let g = match view.read_value(g_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let corr = match view.read_value(corr_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let dw = match view.read_value(dw_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let kappa = match view.read_value(kappa_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let rho = match view.read_value(rho_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let baseline = match view.read_value(base_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let g_min = match view.read_value(gmin_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let g_max = match view.read_value(gmax_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            // ① 电导演化(介质物理,不是学习算法:只依赖两端信号的局部量)
            let s_nbr = match view.read_value(s_slot, nbr_index) {
                Ok(value) => value,
                Err(code) => return code,
            };
            // 保持段快照端口(rsp/rms;仅扩展模式声明与读写;进入保持窗口首步拍下 g)
            let (mut rsp, mut rms) = if extended {
                let rs = match read_slot(&view, &format!("rsp_{}", suffix)) {
                    Some(slot) => slot,
                    None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
                };
                let ms = match read_slot(&view, &format!("rms_{}", suffix)) {
                    Some(slot) => slot,
                    None => return ext::SIMSPACE_ERR_UNDECLARED_READ,
                };
                let r = match view.read_value(rs, target) {
                    Ok(value) => value,
                    Err(code) => return code,
                };
                let m = match view.read_value(ms, target) {
                    Ok(value) => value,
                    Err(code) => return code,
                };
                (r, m)
            } else {
                (0.0, 1.0)
            };
            let new_corr = if in_hold {
                // 保持段:无写入信号 ⇒ 相关迹不动
                corr
            } else {
                (1.0 - rho) * corr + rho * (s_i * s_nbr)
            };
            let new_g;
            let new_dw;
            let new_sat;
            if in_hold {
                // 保持物理:g 向保持基线衰减(τ_ret)+ 运行期噪声(每步换新、同 seed 可复现);
                // 写入门控关死 ⇒ 可塑性项不参与。快照只在首步拍(g_pre_retention)。
                if rms < 0.5 {
                    rsp = g;
                    rms = 1.0;
                }
                let base = ret_base.unwrap_or(g_min);
                let decay = match ret_tau {
                    Some(tr) if tr > 0.0 => (dt / tr) * (base - g),
                    _ => 0.0,
                };
                let noise = match noise_eta {
                    Some(eta) => {
                        eta * sub_uniform_signed(dev_seed, format!("{}@{}", suffix, t.to_bits()).as_bytes())
                    }
                    None => 0.0,
                };
                let raw = g + decay + noise;
                new_g = raw.min(g_max).max(g_min);
                new_sat = if raw != new_g { 1.0 } else { 0.0 };
                new_dw = dw;
            } else {
                // 训练物理:写入门控(两端信号乘积低于阈值 ⇒ 器件不写入;未声明 ⇒ 恒开)
                let gate = match view.find_read(&format!("wp_{}", suffix)) {
                    Some(slot) => {
                        let wp = match view.read_value(slot, target) {
                            Ok(value) => value,
                            Err(code) => return code,
                        };
                        if s_i * s_nbr > wp {
                            1.0
                        } else {
                            0.0
                        }
                    }
                    None => 1.0,
                };
                // 器件方差:每对固定 u_pair(由 dev_seed 与对名决定;装载期等价,运行期不变)
                let u_pair = if dev_sigma != 0.0 {
                    sub_uniform_signed(dev_seed, suffix.as_bytes())
                } else {
                    0.0
                };
                let kappa_eff = kappa * (1.0 + dev_sigma * u_pair);
                let mut upd = gate * kappa_eff * (new_corr - baseline);
                if let Some(eta) = noise_eta {
                    upd += eta
                        * sub_uniform_signed(dev_seed, format!("{}#{}", suffix, t.to_bits()).as_bytes());
                }
                if let Some(wl) = write_limit {
                    upd = upd.clamp(-wl, wl);
                }
                let g_raw = g + upd;
                let mut g2 = g_raw;
                if let Some(tr) = ret_tau {
                    if tr > 0.0 {
                        let base = ret_base.unwrap_or(g_min);
                        g2 += (dt / tr) * (base - g2);
                    }
                }
                new_g = g2.min(g_max).max(g_min);
                new_sat = if g_raw != new_g { 1.0 } else { 0.0 };
                new_dw = dw + (new_g - g).abs();
            }
            // 写**自己这一份**端口副本(对端在其自己的迭代里写出相同的值)
            let mut writes: Vec<(String, f64)> = vec![
                (format!("gsp_{}", suffix), new_g),
                (format!("csp_{}", suffix), new_corr),
                (format!("dwp_{}", suffix), new_dw),
                (format!("ssp_{}", suffix), new_sat),
            ];
            if extended {
                writes.push((format!("rsp_{}", suffix), rsp));
                writes.push((format!("rms_{}", suffix), rms));
            }
            for (name, value) in writes {
                let slot = match write_slot(&view, &name) {
                    Some(slot) => slot,
                    None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
                };
                if view.write_value(slot, target, value).is_err() {
                    return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
                }
            }
            sum += new_g * (s_nbr - s_i);
        }
        let drive = (sum + clamp_i) / g_ref;
        // 保持段:钳制已撤(0)、信号弛豫比保持快 ≥6 个量级 ⇒ 准静态假设:s 取唯一不动点 0。
        // (这是**声明的多速率建模假设**,写进 routes-report.md;不声明保持窗口的旧定义不走此支。)
        let value = if in_hold {
            0.0
        } else {
            s_i + (dt / tau) * (drive - s_i)
        };
        let role_output = view
            .read_text_equals(role_slot, target, "output")
            .unwrap_or(false);
        let err = if role_output {
            let target_v = match view.read_value(target_slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            (value - target_v).abs()
        } else {
            0.0
        };
        new_s.push(value);
        new_err.push(err);
    }
    // 统一写回(第二遍:端口更新需要冻结的旧值,已在第一遍全部读过)
    for target in 0..count {
        if view.write_value(s_write, target, new_s[target]).is_err()
            || view.write_value(err_write, target, new_err[target]).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `sub.conductance_report@1.0` —— 端口镜像 → 配对级量(专供判据与证据;**不做物理**)。
///
/// 逐对:读两端端口的 a 侧副本,写 `g` · `dw_total` · `g_sat`(配对级,写者唯一)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_sub_conductance_report(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let g_write = match write_slot(&view, "g") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let dw_write = match write_slot(&view, "dw_total") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    let sat_write = match write_slot(&view, "g_sat") {
        Some(slot) => slot,
        None => return ext::SIMSPACE_ERR_UNDECLARED_WRITE,
    };
    // sub-v2(可选):保持漂移见证量 g_drift = |g − g_pre_retention|。
    // 仅当调用方声明了该配对级写槽(route 定义)且保持快照端口存在时才写;旧定义不声明 ⇒ 不触。
    let drift_write = view.find_write("g_drift");
    for target in 0..view.target_count() {
        let suffix = sub_pair_suffix(&view, target);
        let g = match view
            .find_read(&format!("gsp_{}", suffix))
            .ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
            .and_then(|slot| view.read_value(slot, target))
        {
            Ok(value) => value,
            Err(code) => return code,
        };
        let dw = match view
            .find_read(&format!("dwp_{}", suffix))
            .ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
            .and_then(|slot| view.read_value(slot, target))
        {
            Ok(value) => value,
            Err(code) => return code,
        };
        let sat = match view
            .find_read(&format!("ssp_{}", suffix))
            .ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
            .and_then(|slot| view.read_value(slot, target))
        {
            Ok(value) => value,
            Err(code) => return code,
        };
        if view.write_value(g_write, target, g).is_err()
            || view.write_value(dw_write, target, dw).is_err()
            || view.write_value(sat_write, target, sat).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
        if let Some(slot) = drift_write {
            let rsp = match view
                .find_read(&format!("rsp_{}", suffix))
                .and_then(|s| view.read_value(s, target).ok())
            {
                Some(value) => value,
                None => g, // 无快照 ⇒ 漂移按 0 报
            };
            let rms = match view
                .find_read(&format!("rms_{}", suffix))
                .and_then(|s| view.read_value(s, target).ok())
            {
                Some(value) => value,
                None => 0.0,
            };
            let drift = if rms >= 0.5 { (g - rsp).abs() } else { 0.0 };
            if view.write_value(slot, target, drift).is_err() {
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- 库清单(描述面的**唯一真源**) --------------------------------------------
//
// ★ **为什么在这里**:注册表与描述面**必须是同一份东西** —— 分开放就会漂
//   (讨论稿 §1.3 ⑥ 已经点了名:注册表与 `conformance/fixtures.md` 漂了 5 条)。
// ⇒ 本表是**数据**,不是代码;查询面(`--library`)只读它。
// ⇒ 机检:`simspace-kernel --library check`(注册表 ⇄ 清单 逐条对账)。
//
// ★ **格式**:`simspace-library/1.0` 的一行(见 `docs/design/agent-library-query-surface.md` §2)。
// | 字段 | 含义 |
// |---|---|
// | `id` / `version` | 条目身份 |
// | `kind` | function / criterion / contact / load |
// | `summary` | ★ **一句话描述**("能干什么")—— 2026-11-23 之前**这个面不存在** |
// | `scope` | 适用范围:member / pair / mixed / declaration(由声明决定) |
// | `reads` / `writes` | 该条目**通常**读写的量;`None` ⇒ **由空间定义声明**(故意违约的夹具) |
// | `spec` | 规格出处(`conformance/fixtures.md` 的锚点);空串 ⇒ **无规格**(漂移) |

/// 一条库条目的描述面。
#[derive(Clone, Copy, Debug)]
pub struct LibraryEntry {
    pub id: &'static str,
    pub version: &'static str,
    pub kind: i32,
    pub summary: &'static str,
    pub scope: &'static str,
    pub reads: Option<&'static [&'static str]>,
    pub writes: Option<&'static [&'static str]>,
    pub spec: &'static str,
}

/// kind 的**机器可读名字**(查询面用)。
pub fn library_kind_name(kind: i32) -> &'static str {
    match kind {
        ext::SIMSPACE_CALL_FUNCTION => "function",
        ext::SIMSPACE_CALL_CRITERION => "criterion",
        ext::SIMSPACE_CALL_CONTACT => "contact",
        ext::SIMSPACE_CALL_LOAD => "load",
        _ => "unknown",
    }
}

/// **库清单**(全部条目,按 `id` 排序)。
///
/// ★ 这是**描述面的唯一真源** —— 注册表的 `Registration.summary` 从这里取。
pub fn library_manifest() -> Vec<LibraryEntry> {
    vec![
        // ---- `asm.*`:M-1 拼接装配件(7 条)--------------------------------
        LibraryEntry { id: "asm.seat_shift", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员级:就位微移(按刚度算一个纳米级偏移,让接触面先贴上)",
            scope: "member", reads: Some(&["stiffness"]), writes: Some(&["seat_shift"]), spec: "§1.1" },
        LibraryEntry { id: "asm.preload", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员对级:预紧(名义间隙 + 就位微移 ⇒ 初始接触力)",
            scope: "pair", reads: Some(&["nominal_gap", "stiffness", "seat_shift", "part_role"]),
            writes: Some(&["gap", "preload_force"]), spec: "§1.2" },
        LibraryEntry { id: "asm.contact_eval", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员对级:接触判定(间隙 ≤ 接触容差 ⇒ 接触/接触面积/法向力)",
            scope: "pair", reads: Some(&["gap", "preload_force", "contact_limit"]),
            writes: Some(&["contact_state", "contact_area", "normal_force"]), spec: "§1.3" },
        LibraryEntry { id: "asm.friction", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员对级:摩擦系数(接触时取目标摩擦)+ 滑移累积",
            scope: "pair", reads: Some(&["contact_state", "target_friction", "slip"]),
            writes: Some(&["friction_coeff", "slip"]), spec: "§1.4" },
        LibraryEntry { id: "asm.contact", version: "1.0", kind: ext::SIMSPACE_CALL_CONTACT,
            summary: "外部接触定义:给出一个接触点(无接触则不给)",
            scope: "pair", reads: Some(&["gap", "contact_limit"]), writes: None, spec: "§1.5" },
        LibraryEntry { id: "asm.gap_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:接触面容差(间隙 ≤ 阈值)",
            scope: "pair", reads: Some(&["gap"]), writes: None, spec: "§1.6" },
        LibraryEntry { id: "asm.aggregate_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "反面判据:跨作用对象读间隙(必被能力式供给挡下 ⇒ 判不了)",
            scope: "pair", reads: Some(&["gap"]), writes: None, spec: "§1.7" },
        // ---- `conf.*`:通用件 + 会犯错的扩展(30 条)----------------------
        LibraryEntry { id: "conf.setter", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "通用写者:把声明的写槽全部目标写成 1.0",
            scope: "declaration", reads: None, writes: None, spec: "§2.1" },
        LibraryEntry { id: "conf.setter_zero", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "通用写者:把声明的写槽全部目标写成 0.0(⚠ 无规格:注册表与规格漂移)",
            scope: "declaration", reads: None, writes: None, spec: "" },
        LibraryEntry { id: "conf.toggle", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "反复连断:connected 在 0/1 之间翻转",
            scope: "member", reads: Some(&["connected"]), writes: Some(&["connected"]), spec: "§2.2" },
        LibraryEntry { id: "conf.criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "通用判据:第一个读槽的值 ≤ 阈值",
            scope: "declaration", reads: None, writes: None, spec: "§2.3" },
        LibraryEntry { id: "conf.load_time", version: "1.0", kind: ext::SIMSPACE_CALL_LOAD,
            summary: "装载期扩展:产出一个带变量与属性的成员",
            scope: "declaration", reads: None, writes: None, spec: "§2.4" },
        LibraryEntry { id: "conf.overreach", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:越权读(读别的作用对象的量 ⇒ CROSS_TARGET_READ)",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.cross_target", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:跨目标读",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.declared_no_write", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:声明写 X 却没写 X(写侧对账 ⇒ WRITE_NOT_PERFORMED)",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.declared_no_read", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:声明读 X 却既不取值也不找槽(读侧对账 ⇒ READ_NOT_PERFORMED)",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.undeclared_write", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:写没在写集里声明的量",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.cross_target_write", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:写别的作用对象",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.crash", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:崩溃",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.non_finite", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:写非有限值(NaN)",
            scope: "declaration", reads: None, writes: None, spec: "§3" },
        LibraryEntry { id: "conf.non_finite_result", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "会犯错的判据:返回非有限值",
            scope: "declaration", reads: None, writes: None, spec: "§4" },
        LibraryEntry { id: "conf.bad_result", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "会犯错的扩展:返回值不是对象",
            scope: "declaration", reads: None, writes: None, spec: "§4" },
        LibraryEntry { id: "conf.crash_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "会犯错的判据:崩溃",
            scope: "declaration", reads: None, writes: None, spec: "§4" },
        LibraryEntry { id: "conf.bad_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "会犯错的判据:返回的结论不合法",
            scope: "declaration", reads: None, writes: None, spec: "§4" },
        LibraryEntry { id: "conf.no_witness", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "会犯错的判据:不给见证点",
            scope: "declaration", reads: None, writes: None, spec: "§4" },
        LibraryEntry { id: "conf.witness_outside", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "会犯错的判据:见证点引用读集外的量",
            scope: "declaration", reads: None, writes: None, spec: "§4" },
        LibraryEntry { id: "conf.foreign_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "会犯错的判据:读别的作用对象",
            scope: "pair", reads: Some(&["gap"]), writes: None, spec: "§4" },
        LibraryEntry { id: "conf.unresolved_contact", version: "1.0", kind: ext::SIMSPACE_CALL_CONTACT,
            summary: "会犯错的接触定义:给出无法解析的接触",
            scope: "pair", reads: Some(&["pair_slot"]), writes: None, spec: "§5" },
        LibraryEntry { id: "conf.pair_contact", version: "1.0", kind: ext::SIMSPACE_CALL_CONTACT,
            summary: "会犯错的接触定义:把成员对当接触点(⚠ 无规格:注册表与 conformance/fixtures.md 漂移)",
            scope: "pair", reads: Some(&["pair_slot"]), writes: None, spec: "" },
        LibraryEntry { id: "conf.bad_contact_result", version: "1.0", kind: ext::SIMSPACE_CALL_CONTACT,
            summary: "会犯错的接触定义:返回值不是集合",
            scope: "declaration", reads: None, writes: None, spec: "§5" },
        LibraryEntry { id: "conf.fan_curve", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "风扇曲线:转速 ⇒ 风量 / 压升",
            scope: "pair", reads: Some(&["rpm"]), writes: Some(&["fan_flow", "fan_dp"]), spec: "§7.1" },
        LibraryEntry { id: "conf.channel", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "风道:压差 ⇒ 流量(风阻关系)",
            scope: "pair", reads: Some(&["fan_dp", "part_role", "channel_R"]), writes: Some(&["path_dp", "path_flow"]), spec: "§7.2" },
        LibraryEntry { id: "conf.air_flow", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "一维平流:风速 + 温升",
            scope: "pair", reads: Some(&["path_flow", "v", "air_dt", "path_length", "path_area", "core_heat", "rho", "cp", "temp_rise"]), writes: Some(&["v", "temp_rise"]), spec: "§7.3" },
        LibraryEntry { id: "conf.fan_force", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "抽风力:局部风速 ⇒ 叶片受力",
            scope: "pair", reads: Some(&["v", "cd", "rho", "blade_area"]), writes: Some(&["blade_load"]), spec: "§7.4" },
        LibraryEntry { id: "conf.min_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:下限(值 ≥ 阈值)",
            scope: "declaration", reads: None, writes: None, spec: "§7.5" },
        LibraryEntry { id: "conf.cross_heat", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "邻座互热:声明期关系对上的跨成员影响",
            scope: "pair", reads: Some(&["core_temp", "coupling", "cross_heat_total"]),
            writes: Some(&["cross_heat", "cross_heat_total"]), spec: "§7.8" },
        LibraryEntry { id: "conf.formula", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "声明式公式:场景 JSON 里直接写公式 + 参数表 + 量纲(★ 读集/写集由空间给定 ⇒ 清单里记 null)",
            scope: "declaration", reads: None, writes: None, spec: "§8" },
        LibraryEntry { id: "conf.formula_rounded", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "同一个公式的另一个实现(结果四舍五入到 3 位小数)—— 证明『换实现只改 impl.id』(★ 读集/写集由空间给定 ⇒ 清单里记 null)",
            scope: "declaration", reads: None, writes: None, spec: "§8.5" },
        // ---- `sub.*`:训练结构 M0(3 条 · ⚠ 无规格)-------------------------
        LibraryEntry { id: "sub.clamp_protocol", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "训练结构:端口钳制协议(⚠ 无规格:注册表与 conformance/fixtures.md 漂移)",
            scope: "pair", reads: Some(&["clamp_amp", "clamp_period", "clamp_pattern"]), writes: Some(&["clamp_i"]), spec: "" },
        LibraryEntry { id: "sub.training_step", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "训练结构:一步训练更新(⚠ 无规格:规格文件写的是 sub.diffuse_signal / sub.conductance_plasticity)",
            scope: "pair", reads: Some(&["s", "clamp_i", "tau", "g_ref", "nbr_map", "part_role", "target_v"]), writes: Some(&["s", "err"]), spec: "" },
        LibraryEntry { id: "sub.conductance_report", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "训练结构:端口镜像 ⇒ 配对级电导报告(⚠ 无规格:注册表与 conformance/fixtures.md 漂移)",
            scope: "pair", reads: None, writes: Some(&["g", "dw_total", "g_sat"]), spec: "" },
        // ---- `le.*`:激光雕刻机(8 条)--------------------------------------
        LibraryEntry { id: "le.gcode_motion", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "轨迹生成:按路点走一条梯形速度剖面",
            scope: "member", reads: Some(&["pos_target", "cmd_vel", "prog_index", "max_speed", "max_accel", "lead", "steps_per_rev", "microsteps", "travel"]),
            writes: Some(&["pos_target", "cmd_vel", "prog_index"]), spec: "§9.1" },
        LibraryEntry { id: "le.laser_heat", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "一阶滞后热状态 + 热降额",
            scope: "member", reads: Some(&["laser_power", "duty", "thermal_res", "thermal_tau", "ambient_temp", "derate_start", "derate_span", "head_temp"]), writes: Some(&["head_temp", "beam_power"]), spec: "§9.2" },
        LibraryEntry { id: "le.gantry_tilt", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "机架热倾斜(真值)",
            scope: "member", reads: Some(&["head_temp", "ambient_temp", "tilt_coef"]), writes: Some(&["tilt_x", "tilt_y"]), spec: "§9.3" },
        LibraryEntry { id: "le.projector_pose", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "投影头测头的姿态(带噪声与偏置;热漂移项读共享热节点 head_temp —— 投影头自身没有温度量)",
            scope: "pair", reads: Some(&["proj_installed", "proj_sigma", "proj_tilt_bias", "proj_tilt_drift", "ambient_temp", "span", "part_role", "tilt_x", "tilt_y", "head_temp"]),
            writes: Some(&["tilt_meas_x", "tilt_meas_y"]), spec: "§9.4" },
        LibraryEntry { id: "le.axis_closed_loop", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "轴的闭环:运动 + 观测 + 标定校正(一步延迟)",
            scope: "pair", reads: Some(&["pos_act", "backlash_err", "lost_err", "cal_corr", "cal_dist", "dir_state", "cal_interval", "part_role", "pos_target", "cmd_vel", "head_temp", "tilt_x", "tilt_meas_x", "ambient_temp", "cam_sigma", "lead", "steps_per_rev", "microsteps", "backlash", "pitch_err_ppm", "thermal_coeff", "axial_compliance", "cut_force", "holding_torque", "tilt_coupling", "travel", "cal_temp_delta", "cal_temp"]),
            writes: Some(&["pos_act", "pos_prev", "backlash_err", "pitch_err", "thermal_err", "defl_err", "lost_err", "tilt_err", "err_total", "err_abs", "cam_obs", "cal_corr", "cal_new", "cal_resid", "cal_dist", "dir_state", "cal_temp"]), spec: "§9.5" },
        LibraryEntry { id: "le.laser_cut", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "材料响应:能量 ⇒ 切缝 / 刻深 / 分辨率",
            scope: "pair", reads: Some(&["beam_power", "beam_dia", "feed_rate", "absorbance", "thickness", "engrave_energy", "cut_energy", "kerf_factor"]),
            writes: Some(&["energy_density", "engrave_res", "kerf", "mark_depth"]), spec: "§9.6" },
        LibraryEntry { id: "le.support_contact", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "支撑关系:机架 × 台面的接触(与 (轴,头) 同一形状的第三对;★ 后 6 个读量是 L3 接触输入:脚长/脚棱圆角/机架与台面材料(空间没声明就不读,取缺省);规格见 conformance/store-checks.md §41)",
            scope: "pair", reads: Some(&["base_z", "mass", "support_top_z", "load_capacity", "mu_support", "foot_length", "foot_edge_radius", "frame_modulus", "frame_poisson", "top_modulus", "top_poisson"]),
            writes: Some(&["seat_gap", "bearing_margin", "mu_pair", "bearing_violation", "contact_force", "contact_length", "curvature_a", "curvature_b", "modulus_a", "poisson_a", "modulus_b", "poisson_b"]), spec: "conformance/store-checks.md" },
        // ★ **L3 接触扩展**(settings.contact 的挂载点)—— 内核里第一个真算接触力学的扩展。
        LibraryEntry { id: "le.hertz_contact", version: "1.0", kind: ext::SIMSPACE_CALL_CONTACT,
            summary: "接触扩展(L3):Hertz 线接触闭式(带宽/最大压力/最大剪应力/von Mises)· 权威对拍见 kernel-rs/src/hertz.rs",
            scope: "pair", reads: Some(&["contact_force", "contact_length", "curvature_a", "curvature_b", "modulus_a", "poisson_a", "modulus_b", "poisson_b"]),
            writes: None, spec: "" },
        LibraryEntry { id: "le.abs_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:绝对值上限(|值| ≤ 阈值)",
            scope: "declaration", reads: None, writes: None, spec: "§9.7" },
        // ---- `mech.*`:TeleHand 穿戴式操纵端(11 条 · §11)-------------------
        LibraryEntry { id: "mech.revolute", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "转动副:积分 + 限位钳位(半隐式欧拉)",
            scope: "pair",
            reads: Some(&["joint_angle", "joint_rate", "applied_torque", "inertia", "damping", "limit_low", "limit_high"]),
            writes: Some(&["joint_angle", "joint_rate", "joint_torque", "at_limit"]), spec: "§11.1" },
        LibraryEntry { id: "mech.gear_ratio", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "传动:比 + 效率 + 换向回差(状态量 last_dir 自读自写)",
            scope: "pair",
            reads: Some(&["shaft_angle_in", "shaft_rate_in", "shaft_torque_in", "ratio", "efficiency", "backlash", "last_dir"]),
            writes: Some(&["shaft_angle_out", "shaft_rate_out", "shaft_torque_out", "trans_loss", "last_dir"]), spec: "§11.2" },
        LibraryEntry { id: "mech.tendon", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "腱/索:弹性 + 绞盘效应(F_out = F_in·e^{μβ})",
            scope: "pair",
            reads: Some(&["tendon_len", "tendon_stretch_k", "pulley_r", "wrap_angle", "friction_coef"]),
            writes: Some(&["tendon_force", "tendon_torque", "guide_loss"]), spec: "§11.3" },
        LibraryEntry { id: "mech.spring", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "线性弹簧:F = k(L − L0)(正 = 伸长方向的拉力)",
            scope: "pair", reads: Some(&["spring_len", "free_len", "spring_k"]),
            writes: Some(&["spring_force"]), spec: "§11.4" },
        LibraryEntry { id: "mech.overrunning_clutch", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "单向离合:同号才传力,异号传 0(★ 人不被顶手)",
            scope: "pair", reads: Some(&["shaft_torque", "assist_torque", "clutch_capacity"]),
            writes: Some(&["clutch_torque", "clutch_state"]), spec: "§11.5" },
        LibraryEntry { id: "mech.motor", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "直流电机:力矩-转速 + 限流 + 堵转",
            scope: "pair",
            reads: Some(&["motor_omega", "motor_voltage", "motor_kv", "motor_r", "gear_ratio", "limit_current", "stall_torque"]),
            writes: Some(&["motor_torque", "motor_current", "motor_omega_actual", "motor_stalled"]), spec: "§11.6" },
        LibraryEntry { id: "mech.finger_pad", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "指垫:法向接触(串联刚度)+ 摩擦粘滑(pad_slip 自读自写)",
            scope: "pair",
            reads: Some(&["pad_gap", "pad_stiffness", "object_stiffness", "pad_friction_coef", "pad_slip"]),
            writes: Some(&["pad_force", "pad_contact", "pad_slip", "pad_shear"]), spec: "§11.7" },
        LibraryEntry { id: "mech.freeze", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "预算冻结通道:把外部算好的量从『属性』搬进『状态』(同名对应搬运;读缺失写 0)",
            scope: "pair",
            reads: Some(&["angle_err_deg_in", "assist_gain_in", "backlash_deg_in", "energy_J_in",
                          "loss_frac_in", "tension_var_in", "tip_force_N_in"]),
            writes: Some(&["angle_err_deg", "assist_gain", "backlash_deg", "energy_J",
                           "loss_frac", "tension_var", "tip_force_N"]), spec: "§11.9" },
        LibraryEntry { id: "mech.bend_loss", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "弯折节点:绞盘损耗(取『单位节段长度』口径 ⇒ 可按弯折角分组取证)",
            scope: "pair", reads: Some(&["wrap_angle", "friction_coef", "tendon_force", "seg_len"]),
            writes: Some(&["bend_loss", "bend_angle"]), spec: "§11.8" },
        LibraryEntry { id: "mech.range_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:区间(min ≤ 值 ≤ max)",
            scope: "declaration", reads: None, writes: None, spec: "§11.10" },
        LibraryEntry { id: "mech.fidelity_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:保真度(|误差| ≤ 阈值)",
            scope: "declaration", reads: None, writes: None, spec: "§11.11" },
        LibraryEntry { id: "mech.ratio_criterion", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:助力增益(增益 ≥ 阈值)",
            scope: "declaration", reads: None, writes: None, spec: "§11.12" },
        // ---- 判据类入库(2026-12-27 · 第三轮 B 项;兄弟树原型,规格 §13.1/§13.2)----
        LibraryEntry { id: "mech.check_balance", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:静力平衡(|Σ法向力 − 总重|/总重 ≤ 容差)",
            scope: "declaration", reads: None, writes: None, spec: "§13.1" },
        LibraryEntry { id: "aero.check_cg", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:配平(弦长比 ≥ 最小 且 在弦内 且 高于推力线)",
            scope: "declaration", reads: None, writes: None, spec: "§13.2" },
        // ---- 第三轮 B② · 库外私有扩展提升(2026-12-27;规格 §13.4–§13.9;mech.dyn 未移植见 §13.3)----
        LibraryEntry { id: "mech.gravity", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "重力:weight_N = m[kg]·g(逐件质量 × g_nominal)",
            scope: "member", reads: Some(&["mass_g_raw", "g_nominal"]), writes: Some(&["weight_N"]), spec: "§13.4" },
        LibraryEntry { id: "mech.publish", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "发布:第 i 读槽 → 第 i 写槽(把注入属性发布成成员变量,判据才能读;槽数无关;读集 = 生产两处声明并集 61)",
            scope: "member", reads: Some(&["total_weight_N_src", "cg_x_mm_src", "cg_y_mm_src", "cg_z_mm_src", "in_torque_chain_ok_value", "in_torque_chain_ok_limit", "in_motor_margin_ok_value", "in_motor_margin_ok_limit", "in_flap_amplitude_ok_value", "in_flap_amplitude_ok_lo", "in_flap_amplitude_ok_hi", "in_flap_amplitude_ok_limit", "in_prop_clearance_ok_value", "in_prop_clearance_ok_limit", "in_ground_balance_ok_value", "in_sum_normal_N", "in_ground_total_weight_N", "in_balance_tol", "in_wheel_load_ok_value", "in_wheel_load_ok_limit", "in_tip_ok_value", "in_tip_ok_limit", "in_battery_fit_ok_value", "in_battery_fit_ok_limit", "in_battery_supply_ok_value", "in_battery_supply_ok_limit", "in_battery_cg_ok_value", "in_battery_cg_ok_limit", "in_mass_ok_value", "in_mass_ok_limit", "in_gear_mesh_ok_value", "in_gear_ratio_obs_limit", "in_gear_tooth_force_limit_N", "in_no_slip_max_ratio", "in_battery_usable_J", "in_motor_current_limit_A", "in_mesh_knock_rate_max", "in_backlash_limit_m", "in_crank_rate_limit", "in_crown_slip_tol", "in_car_moves_min_m", "in_cut_env_max_m", "in_cut_env_limit_m", "in_nest_sheet_count", "in_nest_sheet_count_max", "in_nest_ratio", "in_nest_ratio_min", "in_sheet_th_m", "in_sheet_th_limit_m", "in_glue_mismatch_count", "in_glue_mismatch_limit", "in_glue_count", "in_joint_fit_worst_excess_m", "in_joint_fit_limit_m", "in_flap_cg_arm_m", "in_crank_r_m", "in_joint_total_weight_N", "in_dowel_worst_play_m", "in_dowel_play_limit_m", "in_bearing_max_gap_m", "in_bearing_gap_limit_m"]), writes: Some(&["total_weight_N", "cg_x_mm", "cg_y_mm", "cg_z_mm", "torque_chain_ok_value", "torque_chain_ok_limit", "motor_margin_ok_value", "motor_margin_ok_limit", "flap_amplitude_ok_value", "flap_amplitude_ok_lo", "flap_amplitude_ok_hi", "flap_amplitude_ok_limit", "prop_clearance_ok_value", "prop_clearance_ok_limit", "ground_balance_ok_value", "sum_normal_N", "ground_total_weight_N", "balance_tol", "wheel_load_ok_value", "wheel_load_ok_limit", "tip_ok_value", "tip_ok_limit", "battery_fit_ok_value", "battery_fit_ok_limit", "battery_supply_ok_value", "battery_supply_ok_limit", "battery_cg_ok_value", "battery_cg_ok_limit", "mass_ok_value", "mass_ok_limit", "gear_mesh_ok_value", "gear_ratio_obs_limit", "gear_tooth_force_limit_N", "no_slip_max_ratio", "battery_usable_J", "motor_current_limit_A", "mesh_knock_rate_max", "backlash_limit_m", "crank_rate_limit", "crown_slip_tol", "car_moves_min_m", "cut_env_max_m", "cut_env_limit_m", "nest_sheet_count", "nest_sheet_count_max", "nest_ratio", "nest_ratio_min", "sheet_th_m", "sheet_th_limit_m", "glue_mismatch_count", "glue_mismatch_limit", "glue_count", "joint_fit_worst_excess_m", "joint_fit_limit_m", "flap_cg_arm_m", "crank_r_m", "joint_total_weight_N", "dowel_worst_play_m", "dowel_play_limit_m", "bearing_max_gap_m", "bearing_gap_limit_m"]), spec: "§13.5" },
        LibraryEntry { id: "contact.hertz", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "Hertz 点/线接触:法向刚度·阻尼·法向力·接触斑·p_max(零常数,输入全为注入属性)",
            scope: "pair",
            reads: Some(&["contact_normal_load_N", "contact_mode", "contact_type", "radius_1_m",
                           "radius_2_m", "contact_length_m", "E_1_Pa", "nu_1", "E_2_Pa", "nu_2",
                           "contact_effective_mass_kg", "contact_dampratio", "contact_interference_m",
                           "contact_stress_factor", "mesh_face_flag"]),
            writes: Some(&["contact_stiffness_N_per_m", "contact_damping_Ns_per_m",
                            "contact_normal_force_N", "contact_patch_area_m2",
                            "contact_pressure_Pa", "contact_engaged"]), spec: "§13.6" },
        LibraryEntry { id: "joint.demand", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "塔柱外载需求分配:翼反力/曲柄反力按载荷路径系数分到各面(判定台格汇总)",
            scope: "member",
            reads: Some(&["flap_T_react_l", "flap_T_react_r", "joint_total_weight_N",
                           "load_torque_Nm", "theta_crank_l", "flap_cg_arm_m", "crank_r_m",
                           "face_ax_c_wl", "face_ax_c_wr", "face_ax_c_w", "face_ax_c_cy", "face_ax_c_cz",
                           "face_lat_c_wl", "face_lat_c_wr", "face_lat_c_w", "face_lat_c_cy", "face_lat_c_cz"]),
            writes: Some(&["face_ax_load_N", "face_lat_load_N", "face_total_load_N"]), spec: "§13.7" },
        LibraryEntry { id: "joint.face", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "逐面多面接触求解:压紧力/抗拔容量/滑移容量/需求/状态码(槽底/侧面两口径)",
            scope: "pair",
            reads: Some(&["gap", "preload_force", "contact_state", "face_ax_load_N", "face_lat_load_N",
                           "face_share_ax", "face_share_lat", "face_area_m2", "face_mu",
                           "face_sigma_pull_Pa", "face_sigma_bear_Pa", "face_role_code",
                           "face_interference_m", "friction_coeff", "face_flag"]),
            writes: Some(&["face_press_N", "face_capacity_N", "face_slip_capacity_N",
                            "face_demand_N", "face_slip_demand_N", "face_state"]), spec: "§13.8" },
        LibraryEntry { id: "joint.face_hold", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:逐面未脱开且未滑移(demand ≤ cap 且 slip_dem ≤ slip_cap 且已压紧)",
            scope: "pair",
            reads: Some(&["face_demand_N", "face_capacity_N", "face_slip_demand_N",
                           "face_slip_capacity_N", "contact_state"]), writes: None, spec: "§13.9" },
        LibraryEntry { id: "mech.dyn", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "整车涌现动力学:传动链(5 刚体+4 柔性啮合)+ 四杆翼 + 轮地 + 电气(单 target;验收 = 场景级跨实现对拍)",
            scope: "member",
            reads: Some(&["theta_A", "omega_A", "theta_B", "omega_B", "theta_C", "omega_C", "theta_E", "omega_E", "theta_W", "omega_W", "x_body", "v_body", "energy_J", "motor_V_supply", "motor_k_t", "motor_R_w", "motor_gearhead", "J_A", "J_B", "J_C", "J_E", "J_W", "flap_T_react_l", "flap_T_react_r", "mesh_backlash_j", "mesh_k_spur", "mesh_c_spur", "mesh_k_crown", "mesh_c_crown", "mesh_eff_spur", "mesh_eff_crown", "mesh_r_pin", "mesh_r_gear", "mesh_r_crown", "mesh_r_wgear", "wheel_R", "mu_roll", "mu_ground", "ground_N_left", "ground_N_right", "body_mass_kg", "ground_slip_ref_v", "flapl_r", "flapl_L", "flapl_e", "flapl_hy", "flapl_hz", "J_wing_l", "flapr_r", "flapr_L", "flapr_e", "flapr_hy", "flapr_hz", "J_wing_r", "slip_abs_max", "mesh_force_peak", "motor_current_peak", "mesh_knock_count", "omega_e_steady", "gear_ratio_obs", "steady_time_s", "T_wing_gravity_peak", "mesh_contact_1", "mesh_contact_2", "mesh_contact_3", "mesh_contact_4", "mesh_tooth_force_peak", "backlash_obs", "mesh_knock_rate", "crown_torque_demand", "crown_slip", "crown_T_max", "slip_abs_max_steady"]),
            writes: None, spec: "§13.11" },
        LibraryEntry { id: "mech.check_le", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:value ≤ threshold(witness 带 sense=−1;兄弟树原型 §13.12)",
            scope: "pair", reads: Some(&["value", "threshold"]), writes: None, spec: "§13.12" },
        LibraryEntry { id: "mech.check_ge", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:value ≥ threshold(witness 带 sense=+1)",
            scope: "pair", reads: Some(&["value", "threshold"]), writes: None, spec: "§13.12" },
        LibraryEntry { id: "mech.check_eq", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:|value − threshold| ≤ 1%·|threshold| + 1e-9(witness 带 tolerance)",
            scope: "pair", reads: Some(&["value", "threshold"]), writes: None, spec: "§13.12" },
        // ---- E1 · rc-plane 面族(§13.13;别名注册同函数指针)----
        LibraryEntry { id: "aero.surface", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "舵面 1 自由度动力学 → 舵机负载(伺服=位置弹簧;aero.rudder 同实现别名)",
            scope: "member",
            reads: Some(&["theta_elev", "omega_elev", "elev_cmd_rad", "elev_J_kgm2", "elev_k_servo",
                           "elev_c_damp", "elev_moment_coeff", "elev_hinge_friction_Nm", "elev_horn_ratio"]),
            writes: Some(&["theta_elev", "omega_elev", "servo_load_Nm"]), spec: "§13.13" },
        LibraryEntry { id: "aero.rudder", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "方向舵(= aero.surface 同实现别名;读集同名 rudder_*)",
            scope: "member", reads: None, writes: None, spec: "§13.13" },
        LibraryEntry { id: "aero.surface_peak", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "舵机负载轨迹峰值 next = max(load, peak)(aero.rudder_peak 同实现别名)",
            scope: "pair", reads: Some(&["servo_load_Nm", "servo_load_peak_Nm"]),
            writes: Some(&["servo_load_peak_Nm"]), spec: "§13.13" },
        LibraryEntry { id: "aero.rudder_peak", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "方向舵峰值(= aero.surface_peak 同实现别名)",
            scope: "pair", reads: None, writes: None, spec: "§13.13" },
        LibraryEntry { id: "aero.publish", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "发布通道(= mech.publish 同实现别名)",
            scope: "member", reads: None, writes: None, spec: "§13.13" },
        LibraryEntry { id: "aero.check_le", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:≤(= mech.check_le 同实现别名)",
            scope: "pair", reads: Some(&["value", "threshold"]), writes: None, spec: "§13.13" },
        LibraryEntry { id: "aero.check_ge", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:≥(= mech.check_ge 同实现别名)",
            scope: "pair", reads: Some(&["value", "threshold"]), writes: None, spec: "§13.13" },
        LibraryEntry { id: "aero.check_eq", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:≈(= mech.check_eq 同实现别名)",
            scope: "pair", reads: Some(&["value", "threshold"]), writes: None, spec: "§13.13" },
        LibraryEntry { id: "aero.check_servo", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "判据:舵机负载 load×SF ≤ 额定(witness 带 safety_factor)",
            scope: "pair", reads: Some(&["servo_load_peak_Nm", "servo_T_rated_Nm", "servo_safety_factor"]),
            writes: None, spec: "§13.13" },
        // ---- `mech.*` 穿戴态运动链(2026-12-26;ADR-0073)------------------------
        LibraryEntry { id: "mech.joint_command", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "外生关节运动指令:按时间剖面给关节角/角速度(手的运动是输入)",
            scope: "pair",
            reads: Some(&["cmd_angle_start", "cmd_angle_end", "cmd_t_start", "cmd_t_end", "cmd_shape", "cmd_full_deg"]),
            writes: Some(&["joint_angle_cmd", "joint_rate_cmd", "motion_ratio"]), spec: "§11.13" },
        LibraryEntry { id: "mech.finger_drive", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "主端指令桥:手指关节角 ⇒ 传动级输入轴角(传动比由 mech.gear_ratio 施加一次)",
            scope: "pair",
            reads: Some(&["joint_angle_cmd", "joint_rate_cmd"]),
            writes: Some(&["shaft_angle_in", "shaft_rate_in"]), spec: "§11.14" },
        LibraryEntry { id: "mech.finger_load", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "主端载荷链:人力(代理)→ 关节力矩 → 索张力 → 远端指尖力(照抄 budget.py S2–S9 口径)",
            scope: "pair",
            reads: Some(&["shaft_angle_out", "shaft_full_deg", "tip_force_target", "human_force_max",
                          "finger_len", "finger_radius", "drum_radius", "link_efficiency", "cmd_drum_radius",
                          "cable_mu", "cable_wrap_deg", "remote_mu", "remote_wrap_deg",
                          "spool_radius", "tendon_arm", "remote_finger_len", "force_stage"]),
            writes: Some(&["joint_torque_cmd", "rope_tension", "shaft_torque_dyn",
                           "cmd_tension", "tendon_tension", "tip_force_dyn", "tip_force_ratio"]), spec: "§11.15" },
        LibraryEntry { id: "mech.ballistic", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "自由抛体/落体:重力 + 初速(**闭式**,无阻力;ADR-0074)",
            scope: "pair",
            reads: Some(&["gravity", "launch_vx", "launch_vy", "launch_vz"]),
            writes: Some(&["pos_x", "pos_y", "pos_z", "vel_x", "vel_y", "vel_z",
                           "flight_time", "landing_x", "landing_y", "range_m"]), spec: "§11.19" },
        LibraryEntry { id: "mech.push_slide", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "水平面推力 ⇒ 库仑摩擦滑移(静/动;T2 逐帧;ADR-0074)",
            scope: "pair",
            reads: Some(&["push_force", "mass", "mu_static", "mu_kinetic", "gravity",
                          "slide_position", "slide_velocity"]),
            writes: Some(&["slide_position", "slide_velocity", "moved",
                           "net_force", "friction_force", "normal_force"]), spec: "§11.20" },
        LibraryEntry { id: "gear.rotary_drive", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "物理模型库组合件:单级直齿轮啮合(见 docs/design/model-library/gear-mesh.md)",
            scope: "member", reads: Some(&["theta", "omega"]), writes: Some(&["theta"]), spec: "docs/design/model-library/gear-mesh.md" },
        LibraryEntry { id: "gear.mesh_contact", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "物理模型库组合件:单级直齿轮啮合(见 docs/design/model-library/gear-mesh.md)",
            scope: "pair", reads: Some(&["theta", "z", "module", "pressure_angle", "profile_shift", "face_width", "young_modulus", "poisson", "drive_torque", "theta_used", "pair_role"]), writes: Some(&["mesh_phase", "contact_s", "contact_x", "contact_y", "normal_force", "rho_prime", "p_max", "eps_alpha", "contact_stiffness", "theta_used"]), spec: "docs/design/model-library/gear-mesh.md" },
        LibraryEntry { id: "gear.mesh_ok", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "物理模型库组合件:单级直齿轮啮合(见 docs/design/model-library/gear-mesh.md)",
            scope: "member", reads: Some(&["eps_alpha"]), writes: Some(&[]), spec: "docs/design/model-library/gear-mesh.md" },
        LibraryEntry { id: "gear.contact_pressure_ok", version: "1.0", kind: ext::SIMSPACE_CALL_CRITERION,
            summary: "物理模型库组合件:单级直齿轮啮合(见 docs/design/model-library/gear-mesh.md)",
            scope: "member", reads: Some(&["p_max"]), writes: Some(&[]), spec: "docs/design/model-library/gear-mesh.md" },
        LibraryEntry { id: "heat.from_power", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "摩擦生热原语(T2):P = μ_eff·N·|v_slip|(P 内部导出,不读外部功率)⇒ ΔT = P·dt/(m·c);μ_eff = μ₀ + β·(temp_lag − temp_ref) 一步延迟(固体节点集中热容;见 docs/design/model-library/joint-coupling.md)",
            scope: "pair", reads: Some(&["cmd_vel", "friction_coeff", "normal_force", "temp", "temp_lag", "mass", "specific_heat", "temp_ref", "mu_temp_coeff"]),
            writes: Some(&["temp", "temp_lag", "temp_rise", "friction_power", "mu_eff"]), spec: "docs/design/model-library/joint-coupling.md" },
        // ---- 两条**库原语**的 C-ABI 入口(2026-12-12 补)----------------------
        //
        // ★ 这两条原先是 `kind=primitive`(**没有 extern "C"** ⇒ 挂接调不到它们):
        //   算法内核在 `kernel-rs/src/models/{contact_stiffness,declared_law}.rs`,
        //   现在各补了一个 C-ABI 入口 ⇒ 进注册表、进清单 ⇒ **能挂接调用**。
        // ★ catalog 侧(`models/catalog.json`,Lead 共享文件)的 `kind` 需由 Lead
        //   从 `primitive` 改成 `function`(`tools/model_catalog.py --validate` 核对两边一致)。
        LibraryEntry { id: "contact.stiffness", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "接触刚度原语(库内纯函数 + C-ABI 入口):Hertz 线接触 ⇒ δ=b²/(2R′)=2F/(πE′L) ⇒ k=F/δ=πE′L/2(N/m);口径逐函数复用 kernel-rs/src/hertz.rs",
            scope: "pair", reads: Some(&["contact_force", "contact_length", "curvature_a", "curvature_b", "modulus_a", "poisson_a", "modulus_b", "poisson_b"]),
            writes: Some(&["contact_stiffness"]), spec: "docs/design/model-library/contact-stiffness.md" },
        LibraryEntry { id: "aero.prop", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "桨推力/扭矩(闭式 T1):T=K_T·ω²、τ=K_Q·ω²(桨系数外注,K_T/K_Q 已吸收 ρ/D;ADR-0075)",
            scope: "member", reads: Some(&["prop_omega", "prop_K_T", "prop_K_Q"]),
            writes: Some(&["prop_thrust", "prop_torque"]), spec: "docs/adr/0075-aero-propulsion.md" },
        LibraryEntry { id: "aero.drive", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "电机-桨转速积分(T2 半隐式欧拉):T_m(ω)=k_t(V−k_t·ω)/R ⇒ J·α=T_m−K_Q·ω²(ADR-0075)",
            scope: "member", reads: Some(&["prop_theta", "prop_omega", "motor_V_supply", "motor_k_t", "motor_R_w", "J_total", "prop_K_Q", "energy_J"]),
            writes: Some(&["prop_theta", "prop_omega", "motor_current", "motor_torque", "electrical_power", "energy_J"]), spec: "docs/adr/0075-aero-propulsion.md" },
        LibraryEntry { id: "law.material_energy", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "声明式公式律(库内纯函数 + C-ABI 入口):公式串(空间声明)+ 参数表(带量纲属性)⇒ 求值(零 loader 改动)",
            scope: "member", reads: Some(&["beam_power", "absorbance", "feed_rate", "beam_dia", "thickness", "engrave_energy", "cut_energy", "kerf_factor"]),
            writes: Some(&["energy_density", "mark_depth", "kerf"]), spec: "docs/design/model-library/declared-laws.md" },
        LibraryEntry { id: "gas.lumped_flow", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "0-D 集总气路(T2 逐帧积分):可压缩薄板孔口流量 + 质量守恒(见 docs/design/model-library/fluids.md)",
            scope: "pair", reads: Some(&["p_supply", "v_tank", "v_line", "temp", "a_in", "a_out", "cd_in", "cd_out", "gamma", "r_spec", "p_ref", "t_ref", "q_demand"]),
            writes: Some(&["v_gas", "m_line", "p_tank", "m_gas", "p_line", "p_tank_lag", "p_line_lag"]), spec: "docs/design/model-library/fluids.md" },
        // ---- 材料去除族(ADR-0064 §4 A 族:8 现象 · 5 个案例)-------------------
        //
        // ★ `mat.removal@1.0`:Archard 磨损律 + 粘附转移 + 碎屑(T2 逐帧积分)
        //   ⇒ 激光切屑/橡皮磨削/铅笔石墨转移/胎面磨损/海绵磨损 共用一个条目。
        //   ★ **无逐字权威出处**(经典工程模型)⇒ `authority = null`。
        LibraryEntry { id: "mat.removal", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "材料去除+转移+碎屑(Archard 磨损律,T2 逐帧积分):ΔV=k·F·v·dt/H ⇒ 转移(粘附)/碎屑/磨损深度;状态量 removed_volume 自读自写(累计);不改几何(几何演化属机制缺口)",
            scope: "pair",
            reads: Some(&["wear_normal_force", "slip_velocity", "hardness", "wear_coefficient", "adhesion_coefficient", "density", "wear_contact_area", "removed_volume", "transferred_mass"]),
            writes: Some(&["removed_volume", "transferred_mass", "debris_volume", "wear_depth"]),
            spec: "docs/design/model-library/mat-removal.md" },
        // ---- 塑性本构(ADR-0064 §4 B 族:3 现象 · 3 个案例)---------------------
        //
        // ★ `mat.constitutive@1.0`:1D 刚塑性 + 线性各向同性硬化(T2 逐帧积分)
        //   ⇒ 框架的弹性**只有线性**(mech.spring)⇒ 一切「被压出痕」的物理都表达不了。
        //   ★ **无逐字权威出处**(教科书模型)⇒ `authority = null`。
        LibraryEntry { id: "mat.constitutive", version: "1.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "塑性本构(1D 刚塑性+线性各向同性硬化,T2 逐帧积分):σ_trial=E(ε−εp);|σ|>σy ⇒ Δεp=(|σ_trial|−σy)/H·dt ⇒ 残余塑性应变+累积塑性应变;状态量自读自写(路径依赖)",
            scope: "pair",
            reads: Some(&["total_strain", "elastic_modulus", "yield_stress", "hardening_modulus", "plastic_strain", "accumulated_plastic_strain"]),
            writes: Some(&["plastic_strain", "accumulated_plastic_strain", "elastic_strain", "stress"]),
            spec: "docs/design/model-library/mat-constitutive.md" },
        // ---- 行为库 `cs-v1`(咖啡机开关执行器;2026-12-12)----------------------
        //
        // 契约:`apps/coffee-switch-actuator/MODEL.md` §3(行为语义)· §4(判据)· §8(口径差异登记)。
        // 落地稿:`docs/design/model-library/coffee-behaviors.md`(做到哪一步 · derived · 显式缺口)。
        LibraryEntry { id: "cs.actuate", version: "2.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员对级(drive×machine):力学闭环(速度环/蠕行/波形面阻力/出力上限/越峰翻档/堵转保护)",
            scope: "pair", reads: Some(&["actuation_role", "mech", "eta_gear", "eta_mech", "rpm_free", "tau_stall_out", "pulley_r", "pitch_r", "lead",
                "crank_r", "tongue_r", "stroke", "spring_k", "preload", "spring_travel_max", "park_lift", "clearance",
                "v_nom", "r_arm", "i_stall", "i_free", "i_limit", "inertia", "motor_kind", "cmd_target", "span", "span_max",
                "detent_force", "detent_force_max", "peak_width", "slope_force", "overrun", "force_break", "misfit_dx",
                "switch_jammed"]),
            writes: Some(&["carriage_pos", "contact_force", "switch_state", "flip_margin", "peak_force", "residual_force", "stall_flag",
                "action_time", "damage_risk", "phase", "motor_i", "motor_omega", "stroke_needed", "stroke_available",
                "stroke_slack", "f_cap", "force_margin", "force_margin_worst", "i_limit_set", "i_limit_ratio"]),
            spec: "docs/design/model-library/coffee-behaviors.md" },
        LibraryEntry { id: "cs.mount", version: "2.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员对级(bracket×machine):夹持与漆面(胶垫力/压强/变形/夹持余量)",
            scope: "pair", reads: Some(&["mounting_role", "geom_stop", "grip_need_residual", "pad_count", "pad_k", "pad_area", "clamp_force",
                "paint_press_limit", "mu", "grip_need"]),
            writes: Some(&["pad_deflect", "pad_force", "pad_press", "grip_margin"]),
            spec: "docs/design/model-library/coffee-behaviors.md" },
        LibraryEntry { id: "cs.supply", version: "2.0", kind: ext::SIMSPACE_CALL_FUNCTION,
            summary: "成员对级(ble×power):指令延迟/单次能耗/日均电流/续航(四项闭式)",
            scope: "pair", reads: Some(&["supply_role", "conn_interval_ms", "app_latency_ms", "i_active", "i_sleep", "v_in", "capacity_ah",
                "converter_eff", "i_run", "t_action", "actions_per_day"]),
            writes: Some(&["latency", "avg_current", "battery_days", "energy_action"]),
            spec: "docs/design/model-library/coffee-behaviors.md" },
    ]
}

/// 清单里的一条(按 `id@version` 查)。
pub fn library_entry(id: &str, version: &str) -> Option<LibraryEntry> {
    library_manifest()
        .into_iter()
        .find(|entry| entry.id == id && entry.version == version)
}

// ---- 注册表 -----------------------------------------------------------------
/// `conf-v1` 的注册表。**两份实现必须产出同样的信封。**
pub fn make_registry() -> Registry {
    let mut registry = Registry::new();
    let entries: Vec<(&str, &str, i32, ext::SimspaceExtFn)> = vec![
        ("asm.seat_shift", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_seat_shift),
        ("asm.preload", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_preload),
        ("asm.contact_eval", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_contact_eval),
        ("asm.friction", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_friction),
        ("asm.contact", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_contact),
        ("asm.gap_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_gap_criterion),
        ("asm.aggregate_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_aggregate_criterion),
        ("conf.setter", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_setter),
        ("conf.setter_zero", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_setter_zero),
        ("conf.toggle", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_toggle),
        ("conf.criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_criterion),
        ("conf.load_time", "1.0", ext::SIMSPACE_CALL_LOAD, simspace_fx_load_time),
        ("conf.overreach", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_overreach),
        ("conf.cross_target", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_cross_target),
        ("conf.declared_no_write", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_declared_no_write),
        ("conf.declared_no_read", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_declared_no_read),
        ("conf.undeclared_write", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_undeclared_write),
        ("conf.cross_target_write", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_cross_target_write),
        ("conf.crash", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_crash),
        ("conf.non_finite", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_non_finite),
        ("conf.non_finite_result", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_non_finite_result),
        ("conf.bad_result", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_bad_result),
        ("conf.crash_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_crash_criterion),
        ("conf.bad_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_bad_criterion),
        ("conf.no_witness", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_no_witness),
        ("conf.witness_outside", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_witness_outside),
        ("conf.foreign_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_foreign_criterion),
        ("conf.unresolved_contact", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_unresolved_contact),
        ("conf.pair_contact", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_pair_contact),
        ("conf.bad_contact_result", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_bad_contact_result),
        ("conf.fan_curve", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_fan_curve),
        ("conf.channel", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_channel),
        ("conf.air_flow", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_air_flow),
        ("conf.fan_force", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_fan_force),
        ("conf.min_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_min_criterion),
        ("conf.cross_heat", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_cross_heat),
        // ---- 训练结构 M0 的行为库 `sub-v1`(提案,未进 conformance/fixtures.md) ----
        ("sub.clamp_protocol", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_sub_clamp_protocol),
        ("sub.training_step", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_sub_training_step),
        ("sub.conductance_report", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_sub_conductance_report),
        ("conf.formula", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_formula),
        ("conf.formula_rounded", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_formula_rounded),
        // ---- 激光雕刻机的行为库 `le-v1`(走查手册主线 C) ----
        //
        // 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9 —— 规格的一部分。
        // 模型契约:[`../../apps/laser-engraver/MODEL.md`](../../apps/laser-engraver/MODEL.md)。
        ("le.gcode_motion", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_gcode_motion),
        ("le.laser_heat", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_laser_heat),
        ("le.gantry_tilt", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_gantry_tilt),
        ("le.projector_pose", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_projector_pose),
        ("le.laser_cut", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_laser_cut),
        ("le.axis_closed_loop", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_axis_closed_loop),
        // ★ **支撑关系**(机架 × 台面)—— 与 (轴,头)、(头,工件) 同一形状的第三对。
        ("le.support_contact", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::le_v1::simspace_fx_le_support_contact),
        // ★ **L3 接触扩展**(settings.contact 的挂载点)
        ("le.hertz_contact", "1.0", ext::SIMSPACE_CALL_CONTACT, crate::le_v1::simspace_fx_le_hertz_contact),
        ("gas.lumped_flow", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gas_lumped::simspace_fx_gas_lumped_flow),
        ("mat.removal", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::mat_removal::simspace_fx_mat_removal),
        ("mat.constitutive", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::mat_constitutive::simspace_fx_mat_constitutive),
        ("heat.from_power", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::heat_from_power::simspace_fx_heat_from_power),
        ("gear.contact_pressure_ok", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::models::gear_mesh::simspace_fx_gear_contact_pressure_ok),
        ("gear.mesh_ok", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::models::gear_mesh::simspace_fx_gear_mesh_ok),
        ("gear.mesh_contact", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gear_mesh::simspace_fx_gear_mesh_contact),
        ("gear.rotary_drive", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::gear_mesh::simspace_fx_gear_rotary_drive),
        // ★ 两条**库原语**的 C-ABI 入口(2026-12-12 补)—— 原先 `kind=primitive`(调不到);
        //   算法内核仍在 `kernel-rs/src/models/`,这里只加**入口**。
        ("contact.stiffness", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::contact_stiffness::simspace_fx_contact_stiffness),
        ("aero.prop", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_aero_prop),
        ("aero.drive", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_aero_drive),
        ("law.material_energy", "1.0", ext::SIMSPACE_CALL_FUNCTION, crate::models::declared_law::simspace_fx_law_material_energy),
        ("le.abs_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::le_v1::simspace_fx_le_abs_criterion),
        // ---- 行为库 `mech-v1`(TeleHand 穿戴式操纵端;§11)-------------------
        //
        // 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §11 —— 规格的一部分。
        // 契约:[`../../apps/telehand/ARCHITECTURE.md`](../../apps/telehand/ARCHITECTURE.md) §4。
        ("mech.revolute", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_revolute),
        ("mech.gear_ratio", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_gear_ratio),
        ("mech.tendon", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_tendon),
        ("mech.spring", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_spring),
        ("mech.overrunning_clutch", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_overrunning_clutch),
        ("mech.motor", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_motor),
        ("mech.finger_pad", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_finger_pad),
        ("mech.bend_loss", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_bend_loss),
        // ★ **预算冻结通道**(外部算式算预算 ⇒ 冻结值进定义 ⇒ 判据判定)——
        //   解决"判据读属性 ⇒ EMPTY_WINDOW / 读变量 ⇒ NO_WRITER"这一对死结。
        ("mech.freeze", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_freeze),
        ("mech.range_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_range_criterion),
        ("mech.fidelity_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_fidelity_criterion),
        ("mech.ratio_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_ratio_criterion),
        ("mech.check_balance", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_balance),
        ("aero.check_cg", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_aero_check_cg),
        ("mech.gravity", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_gravity),
        ("mech.publish", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_publish),
        ("contact.hertz", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_contact_hertz),
        ("joint.demand", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_joint_demand),
        ("joint.face", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_joint_face),
        ("joint.face_hold", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_joint_face_hold),
        ("mech.dyn", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_dyn),
        ("mech.check_le", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_le),
        ("mech.check_ge", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_ge),
        ("mech.check_eq", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_eq),
        // ---- E1 · rc-plane 入列:aero 面族(别名注册同函数指针 ⇒ 共用实现可见,不复制逻辑)----
        ("aero.surface", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_aero_surface),
        ("aero.rudder", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_aero_surface),
        ("aero.surface_peak", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_aero_surface_peak),
        ("aero.rudder_peak", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_aero_surface_peak),
        ("aero.publish", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_publish),
        ("aero.check_le", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_le),
        ("aero.check_ge", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_ge),
        ("aero.check_eq", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_mech_check_eq),
        ("aero.check_servo", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_aero_check_servo),
        // ---- 穿戴态运动链(2026-12-26;ADR-0073)--------------------------------
        //   「手怎么动」是**外生输入**(神经肌肉系统不在框架内)⇒ 指令剖面模型;
        //   「手动了设备怎么跟」= 主端指令桥;「功能怎么随动」= 主端载荷链。
        ("mech.joint_command", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_joint_command),
        ("mech.finger_drive", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_finger_drive),
        ("mech.finger_load", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_finger_load),
        // ---- 重力与平面运动(2026-12-26 · ADR-0074)---------------------------
        ("mech.ballistic", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_ballistic),
        ("mech.push_slide", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_mech_push_slide),
        // ---- 行为库 `cs-v1`(咖啡机开关执行器;2026-12-12)----------------------
        //
        // 契约:`apps/coffee-switch-actuator/MODEL.md` §3 · 落地稿:`docs/design/model-library/coffee-behaviors.md`。
        ("cs.actuate", "2.0", ext::SIMSPACE_CALL_FUNCTION, crate::cs_v1::simspace_fx_cs_actuate),
        ("cs.mount", "2.0", ext::SIMSPACE_CALL_FUNCTION, crate::cs_v1::simspace_fx_cs_mount),
        ("cs.supply", "2.0", ext::SIMSPACE_CALL_FUNCTION, crate::cs_v1::simspace_fx_cs_supply),
    ];
    for (id, version, kind, func) in entries {
        // ★ **描述面从清单取**(单一真源 ⇒ 注册表与清单不会漂)。
        //   清单里没有 ⇒ 描述留空(`--library check` 会把它报出来)。
        let summary = library_entry(id, version)
            .map(|entry| entry.summary.to_string())
            .unwrap_or_default();
        registry.register(Registration {
            id: id.to_string(),
            version: version.to_string(),
            kind,
            func,
            summary,
        });
    }
    registry
}

// ---- 声明式公式(材质律作为**函数**) -------------------------------------------

/// `conf.formula@1.0` —— **声明式公式**:场景 JSON 里直接写公式 + 参数表 + 量纲。
///
/// ★ 这是 ADR-0034 §2"材料…作为里面的**函数**来存在"的落地(X2):
/// **材质律不用再折成通用函数的参数** —— 一条滤材压降律、一条风机自由风量律、
/// 一条区域收敛律,都是**一条公式**。
///
/// ## 参数表(`params`)
///
/// ```jsonc
/// {
///   "formula": "k * (v / v_ref) ^ n",
///   "k": 30.0, "v_ref": 0.6, "n": 1.7,          // 数值常量(无量纲)
///   "inputs": { "v": { "quantity": "face_velocity", "mode": "pair", "dim": "m/s" } },
///   "output": { "quantity": "filter_dp", "mode": "pair", "dim": "Pa" }
/// }
/// ```
///
/// * `formula` —— 公式文本(语法见 [`crate::formula`]);
/// * `inputs` —— 变量名 ⇒ **输入量**({quantity, mode, dim});
/// * `output` —— 输出量({quantity, mode, dim});
/// * 其余的数值参数 ⇒ **常量**(无量纲)。
///
/// ## 语义
///
/// * **一次调用 = 整个作用域目标集**(ADR-0040)⇒ 公式对**整批目标**求值;
/// * **量纲校验**:沿途带着量纲算 ⇒ 结果量纲与 `output.dim` **必须相容**,
///   不相容 ⇒ 结构化错误 `DIMENSION_MISMATCH`;
/// * **数值域**:结果必须有限(ADR-0041);
/// * **能力式供给**:只读**声明过的**量(读集里没有 ⇒ `UNDECLARED_READ`);
/// * **写侧对账**:声明写 X 必须真写 X。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_formula(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    run_formula(ctx, &mut *outcome, None)
}

/// `conf.formula_rounded@1.0` —— **同一个公式的另一个实现**(结果四舍五入到 3 位小数)。
///
/// ★ 存在的意义:**证明"换实现只改 `impl.id` 一行"**(ADR-0034 §2)
/// —— 见证点随之改变,而**信封里看得出用的是哪个实现**(`provenance.extensions`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_formula_rounded(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    run_formula(ctx, &mut *outcome, Some(3))
}

/// 公式实现的**内核**(`digits` = 结果四舍五入到几位;`None` = 不舍入)。
unsafe fn run_formula(
    ctx: *const SimspaceCallCtx,
    outcome: &mut SimspaceOutcome,
    digits: Option<i32>,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };

    // ---- 参数表 ----
    let formula_text = match params.get("formula").and_then(|value| value.as_str()) {
        Some(text) => text.to_string(),
        None => {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("BAD_RESULT"),
                    "location" => Json::from_str("params/formula"),
                    "reason" => Json::from_str("公式实现没有拿到公式文本"),
                    "suggestion" => Json::from_str("params 里要有 formula"),
                    "detail" => Json::Null,
                },
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    let formula = match crate::formula::Formula::parse(&formula_text) {
        Ok(formula) => formula,
        Err(reason) => {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("BAD_RESULT"),
                    "location" => Json::from_str("params/formula"),
                    "reason" => Json::from_str(&reason),
                    "suggestion" => Json::from_str("检查公式的写法"),
                    "detail" => jobj! { "formula" => Json::from_str(&formula_text) },
                },
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };

    // ---- 输入量:{quantity, mode, dim} ----
    let mut bindings: std::collections::BTreeMap<String, crate::formula::Binding> =
        std::collections::BTreeMap::new();
    let mut input_slots: Vec<(String, usize, usize)> = Vec::new(); // 变量名 · 槽下标 · 目标下标
    let inputs: Vec<(String, Json)> = match params.get("inputs").and_then(|value| value.as_obj()) {
        Some(items) => items.clone(),
        None => Vec::new(),
    };
    for (name, spec) in inputs {
        let quantity = spec.get("quantity").and_then(|value| value.as_str()).unwrap_or("");
        let mode = spec.get("mode").and_then(|value| value.as_str()).unwrap_or("member");
        let dim_text = spec.get("dim").and_then(|value| value.as_str());
        let dim = match crate::units::parse_dimension(dim_text) {
            Ok(Some(dim)) => dim,
            Ok(None) => {
                set_error(
                    &mut *outcome,
                    &jobj! {
                        "code" => Json::from_str("DIMENSION_MISMATCH"),
                        "location" => Json::from_str(&format!("params/inputs/{}/dim", name)),
                        "reason" => Json::from_str(&format!("输入量 {} 没有声明量纲", name)),
                        "suggestion" => Json::from_str("每个输入量都要声明 dim"),
                        "detail" => jobj! { "variable" => Json::from_str(&name) },
                    },
                );
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
            Err(reason) => {
                set_error(
                    &mut *outcome,
                    &jobj! {
                        "code" => Json::from_str("DIMENSION_MISMATCH"),
                        "location" => Json::from_str(&format!("params/inputs/{}/dim", name)),
                        "reason" => Json::from_str(&reason),
                        "suggestion" => Json::from_str("量纲写错了"),
                        "detail" => jobj! { "variable" => Json::from_str(&name) },
                    },
                );
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
        };
        let slot = match view.find_read(quantity) {
            Some(slot) => slot,
            None => {
                set_error(
                    &mut *outcome,
                    &jobj! {
                        "code" => Json::from_str("UNDECLARED_READ"),
                        "location" => Json::from_str(&format!("view/{}@{}", quantity, mode)),
                        "reason" => Json::from_str(&format!(
                            "公式要读的量 {}@{} 没在读集里",
                            quantity, mode
                        )),
                        "suggestion" => Json::from_str("能力式供给:把它加进函数的读集"),
                        "detail" => jobj! {
                            "quantity" => Json::from_str(quantity),
                            "mode" => Json::from_str(mode),
                        },
                    },
                );
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        };
        bindings.insert(
            name.clone(),
            crate::formula::Binding {
                value: 0.0,
                dim,
                known: false,
            },
        );
        input_slots.push((name, slot, 0));
    }

    // ---- 常量 ----
    // * `params.constants.<名> = {value, dim}` ⇒ **带量纲的常量**(材质律的系数就在这儿);
    // * 其余的数值参数 ⇒ **无量纲**常量。
    if let Some(items) = params.get("constants").and_then(|value| value.as_obj()).cloned() {
        for (key, spec) in items {
            let number = match spec.get("value").and_then(|value| value.as_f64()) {
                Some(number) => number,
                None => continue,
            };
            let dim = match crate::units::parse_dimension(
                spec.get("dim").and_then(|value| value.as_str()),
            ) {
                Ok(Some(dim)) => dim,
                Ok(None) => Dimension::dimensionless(),
                Err(reason) => {
                    set_error(
                        &mut *outcome,
                        &jobj! {
                            "code" => Json::from_str("DIMENSION_MISMATCH"),
                            "location" => Json::from_str(&format!("params/constants/{}/dim", key)),
                            "reason" => Json::from_str(&reason),
                            "suggestion" => Json::from_str("量纲写错了"),
                            "detail" => jobj! { "variable" => Json::from_str(&key) },
                        },
                    );
                    return ext::SIMSPACE_ERR_BAD_RESULT;
                }
            };
            // 值按**它自己的单位**解释 ⇒ 换算成基单位再算
            bindings.insert(
                key.clone(),
                crate::formula::Binding {
                    value: dim.to_base(number),
                    dim,
                    known: true,
                },
            );
        }
    }
    if let Some(items) = params.as_obj().cloned() {
        for (key, value) in items {
            if key == "formula"
                || key == "inputs"
                || key == "output"
                || key == "constants"
            {
                continue;
            }
            if let Some(number) = value.as_f64() {
                bindings.insert(key.clone(), crate::formula::Binding::constant(number));
            }
        }
    }

    // ---- 输出量 ----
    let output: Json = match params.get("output").cloned() {
        Some(value) if matches!(value, Json::Obj(_)) => value,
        _ => {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("BAD_RESULT"),
                    "location" => Json::from_str("params/output"),
                    "reason" => Json::from_str("公式实现没有拿到输出量"),
                    "suggestion" => Json::from_str("params 里要有 output"),
                    "detail" => Json::Null,
                },
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    let output_quantity = output
        .get("quantity")
        .and_then(|value| value.as_str())
        .unwrap_or("");
    let output_dim = match crate::units::parse_dimension(
        output.get("dim").and_then(|value| value.as_str()),
    ) {
        Ok(Some(dim)) => dim,
        _ => {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("DIMENSION_MISMATCH"),
                    "location" => Json::from_str("params/output/dim"),
                    "reason" => Json::from_str("输出量没有声明量纲"),
                    "suggestion" => Json::from_str("output 里要有 dim"),
                    "detail" => Json::Null,
                },
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    let output_slot = match view.find_write(output_quantity) {
        Some(slot) => slot,
        None => {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("UNDECLARED_WRITE"),
                    "location" => Json::from_str(&format!("view/{}", output_quantity)),
                    "reason" => Json::from_str(&format!(
                        "公式要写的量 {} 没在写集里",
                        output_quantity
                    )),
                    "suggestion" => Json::from_str("把它加进函数的写集"),
                    "detail" => jobj! { "quantity" => Json::from_str(output_quantity) },
                },
            );
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    };

    // ---- 量纲分析:结果的量纲必须与 output.dim **相容** ----
    let result_dim = match formula.analyze(&bindings) {
        Ok(dim) => dim,
        Err(reason) => {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("DIMENSION_MISMATCH"),
                    "location" => Json::from_str("params/formula"),
                    "reason" => Json::from_str(&reason),
                    "suggestion" => Json::from_str("公式的量纲算不通"),
                    "detail" => jobj! { "formula" => Json::from_str(&formula_text) },
                },
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    if !result_dim.compatible_with(&output_dim) {
        set_error(
            &mut *outcome,
            &jobj! {
                "code" => Json::from_str("DIMENSION_MISMATCH"),
                "location" => Json::from_str("params/output/dim"),
                "reason" => Json::from_str(&format!(
                    "公式的结果量纲 {} 与声明的 {} 不相容",
                    result_dim.text(),
                    output_dim.text()
                )),
                "suggestion" => Json::from_str("改公式或改 output.dim,让两者相容"),
                "detail" => jobj! {
                    "formula" => Json::from_str(&formula_text),
                    "result_dim" => Json::from_str(result_dim.text()),
                    "declared_dim" => Json::from_str(output_dim.text()),
                },
            },
        );
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }

    // ---- 一次调用 = 整个作用域目标集(ADR-0040):对**整批目标**求值 ----
    let count = view.target_count();
    for target in 0..count {
        let mut scoped = bindings.clone();
        for (name, slot, _) in &input_slots {
            let value = match view.read_value(*slot, target) {
                Ok(value) => value,
                Err(code) => return code,
            };
            let binding = scoped.get(name).cloned().unwrap_or_else(|| {
                crate::formula::Binding::constant(0.0)
            });
            scoped.insert(
                name.clone(),
                crate::formula::Binding {
                    // 值按**它自己的单位**解释 ⇒ 换算成基单位再算
                    value: binding.dim.to_base(value),
                    dim: binding.dim,
                    known: true,
                },
            );
        }
        let evaluated = match formula.evaluate(&scoped) {
            Ok(value) => value,
            Err(reason) => {
                set_error(
                    &mut *outcome,
                    &jobj! {
                        "code" => Json::from_str("BAD_RESULT"),
                        "location" => Json::from_str("params/formula"),
                        "reason" => Json::from_str(&reason),
                        "suggestion" => Json::from_str("检查公式与输入值"),
                        "detail" => jobj! {
                            "formula" => Json::from_str(&formula_text),
                            "target" => Json::from_str(&format!("{}", target)),
                        },
                    },
                );
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
        };
        if !evaluated.number.is_finite() {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("NON_FINITE_VALUE"),
                    "location" => Json::from_str("params/formula"),
                    "reason" => Json::from_str("公式的结果不是有限数"),
                    "suggestion" => Json::from_str("ADR-0041:结果必须有限"),
                    "detail" => jobj! {
                        "formula" => Json::from_str(&formula_text),
                        "target" => Json::from_str(&format!("{}", target)),
                    },
                },
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        // 结果从**基单位**换算回 output.dim 的单位
        let mut written = output_dim.from_base(evaluated.number);
        if let Some(digits) = digits {
            let factor = 10f64.powi(digits);
            written = (written * factor).round() / factor;
        }
        if !written.is_finite() {
            set_error(
                &mut *outcome,
                &jobj! {
                    "code" => Json::from_str("NON_FINITE_VALUE"),
                    "location" => Json::from_str("params/formula"),
                    "reason" => Json::from_str("公式换算到声明单位后不是有限数"),
                    "suggestion" => Json::from_str("ADR-0041:结果必须有限"),
                    "detail" => Json::Null,
                },
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        if view.write_value(output_slot, target, written).is_err() {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// =============================================================================
// 行为库 `mech-v1`(TeleHand 穿戴式操纵端)—— 8 个函数 + 3 个判据
// =============================================================================
//
// 规格:[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §11 —— **规格的一部分**。
// 契约:[`../../apps/telehand/ARCHITECTURE.md`](../../apps/telehand/ARCHITECTURE.md) §4。
//
// ★ **全部 11 条都是成员对级(`pair`)** —— 框架的归属键只有成员级与成员对级两种。
// ★ **两条"状态量"自读自写**:
//   `mech.gear_ratio` 的 `last_dir`(换向方向)与 `mech.finger_pad` 的 `pad_slip`(累积滑移)
//   都是"上一次的值"⇒ 必须**同时**出现在读集与写集里
//   —— 与 `le.gcode_motion` 的 `prog_index` 同款(不新增系统概念)。
// ★ **框架一行没改**:这一段只是**多注册了几个外部程序**(行为库是外置的)。
//
// ---- 失败分类(统一口径) --------------------------------------------------
//
// | 码 | 何时 | 责任 |
// |---|---|---|
// | `UNDECLARED_READ` | 读集里少一个量 | **定义**(调用方) |
// | `UNDECLARED_WRITE` | 写集里少一个量 | **定义**(调用方) |
// | `BAD_RESULT` | 参数/状态非法(惯量 ≤ 0、限位反了、效率越界、缺 `params`…) | **行为**(本文件的实现) |
// | `NON_FINITE_VALUE` | 算出来的数不是有限数(ADR-0041) | **行为** |
//
// =============================================================================

/// 取一个**必读**槽的下标(缺 ⇒ `UNDECLARED_READ`)。
fn need_read(view: &ExtView, name: &str) -> Result<usize, i32> {
    view.find_read(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_READ)
}

/// ★ 多应用同名异槽的解决口:按**候选名序**找第一个存在的读槽
///   (ADR-0075 的测试空间与 rc-plane 生产空间的槽名不同 ⇒ 库条目读集 = 并集,
///    运行期按空间声明绑定 ⇒ 这只是槽解析,零语义)。
fn need_read_any(view: &ExtView, names: &[&str]) -> Result<usize, i32> {
    for n in names {
        if let Some(idx) = view.find_read(n) {
            return Ok(idx);
        }
    }
    Err(ext::SIMSPACE_ERR_UNDECLARED_READ)
}

/// 同上(写槽)。
fn need_write_any(view: &ExtView, names: &[&str]) -> Result<usize, i32> {
    for n in names {
        if let Some(idx) = view.find_write(n) {
            return Ok(idx);
        }
    }
    Err(ext::SIMSPACE_ERR_UNDECLARED_WRITE)
}

/// 取一个**必写**槽的下标(缺 ⇒ `UNDECLARED_WRITE`)。
fn need_write(view: &ExtView, name: &str) -> Result<usize, i32> {
    view.find_write(name).ok_or(ext::SIMSPACE_ERR_UNDECLARED_WRITE)
}

/// 结构化错误(码 · 位置 · 原因 · 建议)—— 与 `conf.*` 同一套口径。
fn mech_error(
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

/// ---- `mech.revolute@1.0` —— 转动副(积分 + 限位钳位) -----------------------

/// `mech.revolute@1.0` —— 成员对级:转动副。
///
/// 语义(逐步可复核):
/// ① `τ_net = applied_torque − damping · joint_rate`(阻尼力矩只影响加速度);
/// ② `α = τ_net / inertia`(惯量必须 > 0);
/// ③ **半隐式欧拉**:`ω' = joint_rate + α·dt`、`θ_raw = joint_angle + ω'·dt`;
/// ④ 限位:`θ' = clamp(θ_raw, limit_low, limit_high)`;**被钳 ⇒ `ω' = 0`、`at_limit = 1`**;
/// ⑤ 写回:`joint_angle ← θ'`、`joint_rate ← ω'`、`joint_torque ← applied_torque`、`at_limit`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_revolute(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let angle_slot = match need_read(&view, "joint_angle") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rate_slot = match need_read(&view, "joint_rate") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let torque_slot = match need_read(&view, "applied_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let inertia_slot = match need_read(&view, "inertia") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let damping_slot = match need_read(&view, "damping") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let low_slot = match need_read(&view, "limit_low") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let high_slot = match need_read(&view, "limit_high") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_angle = match need_write(&view, "joint_angle") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_rate = match need_write(&view, "joint_rate") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write(&view, "joint_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_limit = match need_write(&view, "at_limit") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    let dt = view.step();
    for target in 0..view.target_count() {
        let angle = match view.read_value(angle_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rate = match view.read_value(rate_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let applied = match view.read_value(torque_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let inertia = match view.read_value(inertia_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let damping = match view.read_value(damping_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let low = match view.read_value(low_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let high = match view.read_value(high_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if inertia <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/inertia",
                "转动副的惯量必须为正",
                "把 inertia 设成实际惯量(> 0)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if low > high {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/limit_low",
                "限位区间反了:limit_low > limit_high",
                "交换两个限位值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let net = applied - damping * rate;
        let alpha = net / inertia;
        let rate_new = rate + alpha * dt;
        let angle_raw = angle + rate_new * dt;
        let clamped = angle_raw < low || angle_raw > high;
        let angle_new = if clamped {
            if angle_raw < low {
                low
            } else {
                high
            }
        } else {
            angle_raw
        };
        let rate_final = if clamped { 0.0 } else { rate_new };
        let at_limit = if clamped { 1.0 } else { 0.0 };
        if write_finite(&view, w_angle, target, angle_new).is_err()
            || write_finite(&view, w_rate, target, rate_final).is_err()
            || write_finite(&view, w_torque, target, applied).is_err()
            || write_finite(&view, w_limit, target, at_limit).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.gear_ratio@1.0` —— 传动比 + 效率 + 换向回差 ---------------------

/// `mech.gear_ratio@1.0` —— 成员对级:传动(比 · 效率 · 换向回差)。
///
/// 语义:
/// ① `dir = sign(shaft_rate_in)`(为 0 ⇒ 沿用 `last_dir`);
/// ② **换向判定**:`dir ≠ 0` 且 `last_dir ≠ 0` 且 `dir ≠ last_dir` ⇒ **换向**;
/// ③ 换向时输出**落后**一个回差:`shaft_angle_out = shaft_angle_in·ratio − backlash·last_dir`;
///    不换向时:`shaft_angle_out = shaft_angle_in·ratio`;
/// ④ `shaft_rate_out = shaft_rate_in · ratio`;
/// ⑤ `shaft_torque_out = shaft_torque_in · ratio · efficiency`;
/// ⑥ `trans_loss = |shaft_angle_in·ratio − shaft_angle_out|`(**回差**造成的角损失,rad);
/// ⑦ `last_dir ← dir`(自读自写)。
///
/// ★ **回差的量纲**:输出侧角度(rad)。**往返回差 = 换向步与下一正常步的输出角之差 = `backlash`**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_gear_ratio(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let angle_slot = match need_read(&view, "shaft_angle_in") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rate_slot = match need_read(&view, "shaft_rate_in") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let torque_slot = match need_read(&view, "shaft_torque_in") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let ratio_slot = match need_read(&view, "ratio") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let efficiency_slot = match need_read(&view, "efficiency") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let backlash_slot = match need_read(&view, "backlash") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let last_dir_slot = match need_read(&view, "last_dir") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_angle = match need_write(&view, "shaft_angle_out") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_rate = match need_write(&view, "shaft_rate_out") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write(&view, "shaft_torque_out") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_loss = match need_write(&view, "trans_loss") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_dir = match need_write(&view, "last_dir") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    for target in 0..view.target_count() {
        let angle_in = match view.read_value(angle_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rate_in = match view.read_value(rate_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let torque_in = match view.read_value(torque_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let ratio = match view.read_value(ratio_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let efficiency = match view.read_value(efficiency_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let backlash = match view.read_value(backlash_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let last_raw = match view.read_value(last_dir_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if efficiency < 0.0 || efficiency > 1.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/efficiency",
                "效率必须落在 [0, 1]",
                "把 efficiency 设成 0…1 之间的数",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        // 方向:本步的运动方向(为 0 ⇒ 沿用上一次)
        let dir = if rate_in > 0.0 {
            1.0
        } else if rate_in < 0.0 {
            -1.0
        } else {
            0.0
        };
        let last = if last_raw > 0.0 {
            1.0
        } else if last_raw < 0.0 {
            -1.0
        } else {
            0.0
        };
        let effective_dir = if dir != 0.0 { dir } else { last };
        // 换向:输入方向与上一次**相反**
        let reversed = effective_dir != 0.0 && last != 0.0 && effective_dir != last;
        let lag_dir = if reversed { last } else { 0.0 };
        let ideal = angle_in * ratio;
        let angle_out = ideal - backlash * lag_dir;
        let rate_out = rate_in * ratio;
        let torque_out = torque_in * ratio * efficiency;
        let loss = (ideal - angle_out).abs();
        if write_finite(&view, w_angle, target, angle_out).is_err()
            || write_finite(&view, w_rate, target, rate_out).is_err()
            || write_finite(&view, w_torque, target, torque_out).is_err()
            || write_finite(&view, w_loss, target, loss).is_err()
            || write_finite(&view, w_dir, target, effective_dir).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.tendon@1.0` —— 弹性 + 绞盘效应 -----------------------------------

/// `mech.tendon@1.0` —— 成员对级:腱/索(弹性 + 绞盘效应)。
///
/// 语义:
/// ① `ΔL = tendon_len − params.free_len`(索的伸长量);
/// ② `F_in = max(0, tendon_stretch_k · ΔL)`(索**只能拉**,松弛 ⇒ 0);
/// ③ **绞盘效应**:`F_out = F_in · e^{μ·β}`(`β = wrap_angle` rad,`μ = friction_coef`);
/// ④ `tendon_force = F_out`;⑤ `tendon_torque = F_out · pulley_r`;
/// ⑥ `guide_loss = F_in · (e^{μ·β} − 1)`(导向段的摩擦代价,N)。
///
/// ★ **合同口径**:`F_out = F_in·e^{μβ}`(ARCHITECTURE §4)—— 绞盘把**载荷侧**的力
///   放大成**驱动侧**要出的力(小卷筒半径 ⇒ 大张力)。
///   ⚠ 另一种读法("护套索传力**衰减** ⇒ `F_out = F_in·e^{−μβ}`")在本项目里**更接近物理**;
///   契约与物理的这一处张力记在 `docs/design/library-gap-ledger.md`。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_tendon(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let len_slot = match need_read(&view, "tendon_len") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let stretch_slot = match need_read(&view, "tendon_stretch_k") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let pulley_slot = match need_read(&view, "pulley_r") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let wrap_slot = match need_read(&view, "wrap_angle") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let friction_slot = match need_read(&view, "friction_coef") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_force = match need_write(&view, "tendon_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write(&view, "tendon_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_loss = match need_write(&view, "guide_loss") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };
    let free_len = match params.get("free_len").and_then(|value| value.as_f64()) {
        Some(value) => value,
        None => {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "params/free_len",
                "mech.tendon 需要 params.free_len(索的自由长度)",
                "在函数的 params 里写 free_len(米)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };

    for target in 0..view.target_count() {
        let len = match view.read_value(len_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let stretch_k = match view.read_value(stretch_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pulley_r = match view.read_value(pulley_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let wrap = match view.read_value(wrap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let friction = match view.read_value(friction_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if stretch_k < 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/tendon_stretch_k",
                "索的轴向刚度不能为负",
                "把 tendon_stretch_k 设成 ≥ 0 的数",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let delta = len - free_len;
        let f_in = if delta > 0.0 { stretch_k * delta } else { 0.0 };
        let capstan = (friction * wrap).exp();
        let f_out = f_in * capstan;
        let torque = f_out * pulley_r;
        let guide_loss = f_in * (capstan - 1.0);
        if write_finite(&view, w_force, target, f_out).is_err()
            || write_finite(&view, w_torque, target, torque).is_err()
            || write_finite(&view, w_loss, target, guide_loss).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.spring@1.0` —— 线性弹簧 -----------------------------------------

/// `mech.spring@1.0` —— 成员对级:线性弹簧。
///
/// 语义:`spring_force = spring_k · (spring_len − free_len)`。
///
/// ★ **符号约定**:**正 = 伸长方向的拉力**;压缩时结果为负(表示"把两端往回推")。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_spring(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let len_slot = match need_read(&view, "spring_len") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let free_slot = match need_read(&view, "free_len") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let k_slot = match need_read(&view, "spring_k") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_force = match need_write(&view, "spring_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    for target in 0..view.target_count() {
        let len = match view.read_value(len_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let free_len = match view.read_value(free_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let k = match view.read_value(k_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if k < 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/spring_k",
                "弹簧刚度不能为负",
                "把 spring_k 设成 ≥ 0 的数",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let force = k * (len - free_len);
        if write_finite(&view, w_force, target, force).is_err() {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.overrunning_clutch@1.0` —— 单向(超越)离合 -------------------------

/// `mech.overrunning_clutch@1.0` —— 成员对级:单向离合(助力只加力、不夺权)。
///
/// 语义(★ 安全项):
/// ① `assist_torque == 0` ⇒ `clutch_torque = 0`、`clutch_state = 0`(空闲);
/// ② **同号**(`shaft_torque · assist_torque > 0`)**或人手没出力**(`shaft_torque == 0`)
///    ⇒ **传力**:`clutch_torque = sign(assist_torque) · min(|assist_torque|, clutch_capacity)`、
///    `clutch_state = 1`(容量以上 ⇒ 打滑,传 `clutch_capacity`);
/// ③ **异号**(人手与助力反向)⇒ **传 0**、`clutch_state = 2`(**超越**:离合打滑,人不被顶手)。
///
/// ★ `clutch_state`:`0` = 空闲 · `1` = 啮合(传力)· `2` = 超越(传 0,★ 安全态)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_overrunning_clutch(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let shaft_slot = match need_read(&view, "shaft_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let assist_slot = match need_read(&view, "assist_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let capacity_slot = match need_read(&view, "clutch_capacity") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write(&view, "clutch_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_state = match need_write(&view, "clutch_state") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    for target in 0..view.target_count() {
        let shaft = match view.read_value(shaft_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let assist = match view.read_value(assist_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let capacity = match view.read_value(capacity_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if capacity < 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/clutch_capacity",
                "离合容量不能为负",
                "把 clutch_capacity 设成 ≥ 0 的数",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let sign = if assist > 0.0 {
            1.0
        } else if assist < 0.0 {
            -1.0
        } else {
            0.0
        };
        let (torque, state) = if assist == 0.0 {
            (0.0, 0.0)
        } else if shaft == 0.0 || shaft * assist > 0.0 {
            // 同向(或人手没出力)⇒ 传力,不超过容量
            (sign * assist.abs().min(capacity), 1.0)
        } else {
            // ★ 异向 ⇒ 超越 ⇒ 传 0(人不被顶手)
            (0.0, 2.0)
        };
        if write_finite(&view, w_torque, target, torque).is_err()
            || write_finite(&view, w_state, target, state).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.motor@1.0` —— 直流电机(力矩-转速 + 限流 + 堵转) ------------------

/// `mech.motor@1.0` —— 成员对级:直流电机(减速后输出)。
///
/// 语义:
/// ① 反电动势 `e = motor_kv · motor_omega`(V);
/// ② 电流 `I_raw = (motor_voltage − e) / motor_r`;**限流**:`I = clamp(I_raw, ±limit_current)`;
/// ③ 输出力矩 `motor_torque = stall_torque · (I / limit_current) · gear_ratio`(N·m);
/// ④ 实际转速 `motor_omega_actual = (motor_voltage − I·motor_r) / motor_kv`;
/// ⑤ **堵转/限流**标志 `motor_stalled = 1` 当 `|I_raw| ≥ limit_current`。
///
/// ★ 未限流时 ④ 精确还原 `motor_omega`(`I = I_raw` ⇒ `(V − I·R)/kv = e/kv = motor_omega`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_motor(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let omega_slot = match need_read(&view, "motor_omega") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let voltage_slot = match need_read(&view, "motor_voltage") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let kv_slot = match need_read(&view, "motor_kv") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let r_slot = match need_read(&view, "motor_r") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let gear_slot = match need_read(&view, "gear_ratio") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let limit_slot = match need_read(&view, "limit_current") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let stall_slot = match need_read(&view, "stall_torque") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write_any(&view, &["motor_torque", "motor_torque_Nm"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_current = match need_write_any(&view, &["motor_current", "motor_current_A"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_omega = match need_write(&view, "motor_omega_actual") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_stalled = match need_write(&view, "motor_stalled") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    for target in 0..view.target_count() {
        let omega = match view.read_value(omega_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let voltage = match view.read_value(voltage_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let kv = match view.read_value(kv_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let resistance = match view.read_value(r_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let gear = match view.read_value(gear_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let limit_value = match view.read_value(limit_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let stall = match view.read_value(stall_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if kv <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/motor_kv",
                "电机的 kv 必须为正",
                "把 motor_kv 设成实际反电动势常数(rad/s per V)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if resistance <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/motor_r",
                "电机的内阻必须为正",
                "把 motor_r 设成实际内阻(Ω)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if limit_value <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/limit_current",
                "限流值必须为正",
                "把 limit_current 设成实际的限流值(A)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let back_emf = kv * omega;
        let current_raw = (voltage - back_emf) / resistance;
        let current = current_raw.clamp(-limit_value, limit_value);
        let torque = stall * (current / limit_value) * gear;
        let omega_actual = (voltage - current * resistance) / kv;
        let stalled = if current_raw.abs() >= limit_value {
            1.0
        } else {
            0.0
        };
        if write_finite(&view, w_torque, target, torque).is_err()
            || write_finite(&view, w_current, target, current).is_err()
            || write_finite(&view, w_omega, target, omega_actual).is_err()
            || write_finite(&view, w_stalled, target, stalled).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.finger_pad@1.0` —— 指垫接触 + 摩擦滑移 ---------------------------

/// `mech.finger_pad@1.0` —— 成员对级:指垫接触(法向 + 切向粘滑)。
///
/// 语义:
/// ① 接触 `pad_contact = 1` 当 `pad_gap ≤ 0`;穿透量 `δ = max(0, −pad_gap)`;
/// ② **串联刚度** `k_eff = 1 / (1/pad_stiffness + 1/object_stiffness)`;
/// ③ `pad_force = pad_contact · k_eff · δ`(N);
/// ④ 切向能力 `shear_cap = pad_friction_coef · pad_force`;需求 `T = params.tangential_load`(N,默认 0);
/// ⑤ **粘**(`T ≤ shear_cap`)⇒ `pad_shear = T`、`pad_slip` 不变;
///    **滑**(`T > shear_cap`)⇒ `pad_shear = shear_cap`、`pad_slip += params.slip_rate · dt`(m/s 默认 0)。
///
/// ★ `pad_slip` **自读自写**(累积切向滑移,m)。
/// ★ **摩擦系数叫 `pad_friction_coef`,不叫 `friction_coef`** —— 两个理由:
///   ① **物理上不同**:橡胶指垫 ↔ 物体的摩擦 ≠ PTFE 外管 ↔ 钢内丝的摩擦(索行为用的是 `friction_coef`);
///   ② **框架规矩**:同层两个行为的读写集**不能相交**(**读读也算相交** ⇒ `LAYER_CONFLICT`)
///      ⇒ 索行为与指垫行为**不能共用同名读量**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_finger_pad(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let gap_slot = match need_read(&view, "pad_gap") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let pad_k_slot = match need_read(&view, "pad_stiffness") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let obj_k_slot = match need_read(&view, "object_stiffness") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let friction_slot = match need_read(&view, "pad_friction_coef") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let slip_slot = match need_read(&view, "pad_slip") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_force = match need_write(&view, "pad_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_contact = match need_write(&view, "pad_contact") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_slip = match need_write(&view, "pad_slip") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_shear = match need_write(&view, "pad_shear") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };
    let tangential_load = params
        .get("tangential_load")
        .and_then(|value| value.as_f64())
        .unwrap_or(0.0);
    let slip_rate = params
        .get("slip_rate")
        .and_then(|value| value.as_f64())
        .unwrap_or(0.0);
    let dt = view.step();

    for target in 0..view.target_count() {
        let gap = match view.read_value(gap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let pad_k = match view.read_value(pad_k_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let obj_k = match view.read_value(obj_k_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let friction = match view.read_value(friction_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let slip = match view.read_value(slip_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if pad_k <= 0.0 || obj_k <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/pad_stiffness",
                "指垫与物体的刚度都必须为正",
                "把 pad_stiffness / object_stiffness 设成实际刚度(N/m)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let contact = if gap <= 0.0 { 1.0 } else { 0.0 };
        let penetration = if gap < 0.0 { -gap } else { 0.0 };
        let k_eff = 1.0 / (1.0 / pad_k + 1.0 / obj_k);
        let force = contact * k_eff * penetration;
        let shear_cap = friction * force;
        let (shear, slip_new) = if contact == 0.0 {
            (0.0, slip)
        } else if tangential_load <= shear_cap {
            (tangential_load, slip)
        } else {
            (shear_cap, slip + slip_rate * dt)
        };
        if write_finite(&view, w_force, target, force).is_err()
            || write_finite(&view, w_contact, target, contact).is_err()
            || write_finite(&view, w_slip, target, slip_new).is_err()
            || write_finite(&view, w_shear, target, shear).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// ---- `mech.bend_loss@1.0` —— 弯折节点损耗 -----------------------------------

/// `mech.bend_loss@1.0` —— 成员对级:弯折节点的损耗(可按弯折角分组取证)。
///
/// 语义:
/// ① `bend_angle = wrap_angle`(该节点的弯折角,rad);
/// ② 绞盘损耗 `F_in · (e^{μ·β} − 1)`(N);
/// ③ **`bend_loss` 取"单位节段长度"口径**(N/m):`bend_loss = F_in · (e^{μ·β} − 1) / seg_len`
///    ⇒ 臂上各节点**按长度加权求和**即得整臂沿程损耗。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_bend_loss(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let wrap_slot = match need_read(&view, "wrap_angle") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let friction_slot = match need_read(&view, "friction_coef") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let force_slot = match need_read(&view, "tendon_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let seg_slot = match need_read(&view, "seg_len") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_loss = match need_write(&view, "bend_loss") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_angle = match need_write(&view, "bend_angle") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    for target in 0..view.target_count() {
        let wrap = match view.read_value(wrap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let friction = match view.read_value(friction_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let force = match view.read_value(force_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let seg_len = match view.read_value(seg_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if seg_len <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/seg_len",
                "节段长度必须为正",
                "把 seg_len 设成实际节段长度(m)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let loss = force * ((friction * wrap).exp() - 1.0) / seg_len;
        if write_finite(&view, w_loss, target, loss).is_err()
            || write_finite(&view, w_angle, target, wrap).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- `mech.freeze@1.0` —— 预算冻结通道(属性 → 变量) --------------------------

/// `mech.freeze@1.0` —— 成员对级:**预算冻结通道**(把外部算好的量从"属性"搬进"状态")。
///
/// ## ★ 为什么需要它(库机制在本项目里的用法范例)
///
/// 本项目的力学流程是:**外部算式算预算 ⇒ 冻结值进空间定义 ⇒ 内核判据判定**。
/// 但框架有两条硬规矩把这条路堵住了(都是**实测**出来的):
///
/// | 规矩 | 报错码 | 后果 |
/// |---|---|---|
/// | 判据读的量若是**属性** ⇒ 判据窗口里没有数据 | `EMPTY_WINDOW` | 判不了 |
/// | 判据读的量若是**成员变量** ⇒ 必须有唯一写者 | `NO_WRITER` | 装载期就报错 |
///
/// ⇒ 于是需要一条**"属性 → 变量"的搬运行为** —— 这就是本条。
///
/// ## 语义
///
/// * **同名对应搬运**:`<名>_in` → `<名>`(7 对:`angle_err_deg` `assist_gain` `backlash_deg`
///   `energy_J` `loss_frac` `tension_var` `tip_force_N`);
/// * **逐目标**写(一次调用 = 整个作用域目标集);
/// * ★ **读缺失 ⇒ 该槽写 `0.0`,不失败**(读槽没声明、或该目标上没值 ⇒ 写 0.0);
/// * ★ **写槽没声明 ⇒ 跳过**(只写定义里声明了的那几个 ⇒ 框架的写侧对账照旧管住"声明写 X 必须真写 X")。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_freeze(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    /// (读名, 写名)—— 搬运表。
    const PAIRS: [(&str, &str); 7] = [
        ("angle_err_deg_in", "angle_err_deg"),
        ("assist_gain_in", "assist_gain"),
        ("backlash_deg_in", "backlash_deg"),
        ("energy_J_in", "energy_J"),
        ("loss_frac_in", "loss_frac"),
        ("tension_var_in", "tension_var"),
        ("tip_force_N_in", "tip_force_N"),
    ];
    for target in 0..view.target_count() {
        for (read_name, write_name) in PAIRS.iter() {
            // 读:没声明读槽 ⇒ 0.0;声明了但这个目标上没值 ⇒ 0.0(不失败)。
            let mut value = 0.0;
            if let Some(slot) = view.find_read(read_name) {
                if let Ok(found) = view.read_value(slot, target) {
                    value = found;
                }
            }
            // 写:没声明写槽 ⇒ 跳过(定义只声明它要的那几个)。
            if let Some(slot) = view.find_write(write_name) {
                if write_finite(&view, slot, target, value).is_err() {
                    return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
                }
            }
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- `mech.joint_command@1.0` —— 外生关节运动指令(按时间剖面) ---------------

/// `mech.joint_command@1.0` —— 成员对级:**外生关节运动指令**。
///
/// ## 语义(逐步可复核)
///
/// ① `t = view.time()`(**子步的起始时刻**——内核把当前子步的起始时间传给扩展);
/// ② 剖面参数:`u = (t − cmd_t_start) / (cmd_t_end − cmd_t_start)`;
///    `t ≤ cmd_t_start` ⇒ `u = 0`;`t ≥ cmd_t_end` ⇒ `u = 1`;
/// ③ 形状:`cmd_shape = 0` ⇒ 线性(`u`);`cmd_shape = 1` ⇒ 平滑阶跃(`3u² − 2u³`);
/// ④ `joint_angle_cmd = cmd_angle_start + (cmd_angle_end − cmd_angle_start)·u`;
/// ⑤ `joint_rate_cmd = (cmd_angle_end − cmd_angle_start)·du/dt`(剖面端点外为 0)。
///
/// ## ★ 两条口径声明
///
/// * **角度单位 = 度**:本空间的角度量纲约定是「度」(见 `apps/telehand/MODEL.md` 量表)
///   ⇒ 模型凡是要弧度的地方**自己换算**(`π/180`)。
/// * **这是外生输入**:「手怎么动」由场景给定,**不**由动力学算出来
///   ——人的神经肌肉系统不在本框架内(登记于 `docs/design/library-gap-ledger.md`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_joint_command(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let start_slot = match need_read(&view, "cmd_angle_start") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let end_slot = match need_read(&view, "cmd_angle_end") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let t0_slot = match need_read(&view, "cmd_t_start") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let t1_slot = match need_read(&view, "cmd_t_end") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let shape_slot = match need_read(&view, "cmd_shape") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let full_slot = match need_read(&view, "cmd_full_deg") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_angle = match need_write(&view, "joint_angle_cmd") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_rate = match need_write(&view, "joint_rate_cmd") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_ratio = match need_write(&view, "motion_ratio") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    let t = view.time();
    for target in 0..view.target_count() {
        let a0 = match view.read_value(start_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let a1 = match view.read_value(end_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let t0 = match view.read_value(t0_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let t1 = match view.read_value(t1_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let shape = match view.read_value(shape_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let full_deg = match view.read_value(full_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if !(t1 > t0) {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/cmd_t_end",
                "运动剖面的时间窗必须是正区间(cmd_t_end > cmd_t_start)",
                "把 cmd_t_end 设成比 cmd_t_start 大的时刻",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let span = a1 - a0;
        let (u, du) = if t <= t0 {
            (0.0, 0.0)
        } else if t >= t1 {
            (1.0, 0.0)
        } else {
            let raw = (t - t0) / (t1 - t0);
            let shaped = if shape >= 0.5 {
                // 平滑阶跃:3u² − 2u³ ⇒ 端点一阶导为 0(启停不跳变)
                (3.0 * raw * raw - 2.0 * raw * raw * raw, 6.0 * raw - 6.0 * raw * raw)
            } else {
                (raw, 1.0)
            };
            (shaped.0, shaped.1 / (t1 - t0))
        };
        let angle = a0 + span * u;
        let rate = span * du;
        if !(full_deg > 0.0) {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/cmd_full_deg",
                "指令行程角必须为正",
                "把 cmd_full_deg 设成该关节的满行程角(度)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        // ★ 「运动确实发生了吗」的可机检量:指令角占满行程的比例(0…1)
        let ratio = (angle.abs() / full_deg).min(1.0);
        if write_finite(&view, w_angle, target, angle).is_err()
            || write_finite(&view, w_rate, target, rate).is_err()
            || write_finite(&view, w_ratio, target, ratio).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- `mech.finger_drive@1.0` —— 手指关节角 → 输出轴角(主端指令桥) -----------

/// `mech.finger_drive@1.0` —— 成员对级:**主端指令桥**(手指关节角 → 传动级输入轴角)。
///
/// ## 语义
///
/// ① `shaft_angle_in = joint_angle_cmd`;
/// ② `shaft_rate_in = joint_rate_cmd`。
///
/// ## ★ 口径(踩过的坑,写在这里免得再踩)
///
/// * **本条不乘传动比**:传动比 `ratio` 由**下游的 `mech.gear_ratio`** 施加一次
///   (`shaft_angle_out = shaft_angle_in · ratio`)。若本条再乘一次 ⇒ 比值被乘两遍
///   (实测:`ratio = 0.6` 的拇指 ⇒ 输出轴角少了 0.36 倍)⇒ **本条是适配器,不是传动级**。
/// * ★ `ratio` 的物理含义 = `Δθ_shaft / Δθ_finger` = `r_finger / r_shaft`(绳传动:降速、力矩放大 `1/ratio`)。
///   校验:`travel_by_finger_deg`(`hand.shaft`)= 85° × ratio ⇒ 与本链自洽。
/// * **角度单位 = 度**(与空间的角度约定一致;见 `mech.joint_command@1.0`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_finger_drive(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let angle_slot = match need_read(&view, "joint_angle_cmd") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rate_slot = match need_read(&view, "joint_rate_cmd") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_angle = match need_write(&view, "shaft_angle_in") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_rate = match need_write(&view, "shaft_rate_in") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    for target in 0..view.target_count() {
        let angle = match view.read_value(angle_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rate = match view.read_value(rate_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if write_finite(&view, w_angle, target, angle).is_err()
            || write_finite(&view, w_rate, target, rate).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- `mech.finger_load@1.0` —— 主端载荷链(人力 → 索张力 → 远端指尖力) ------

/// `mech.finger_load@1.0` —— 成员对级:**主端载荷链**(人力 → 索张力 → 远端指尖力)。
///
/// ## 语义(逐级照抄 `apps/telehand/tools/budget.py` 的 S2–S9 口径)
///
/// ① **人力代理**:握力随输出轴转角线性上升
///    `u = clamp(|shaft_angle_out| / cmd_full_deg, 0, 1)`;`F_human = human_force_max · u`;
///    (`cmd_full_deg` = 满行程时的输出轴角;`human_force_max` = 人的指尖力上限)
/// ② `M_joint = F_human · finger_len` ⇒ `joint_torque_cmd`(MCP 关节力矩);
/// ③ `T_rope = M_joint / finger_radius` ⇒ `rope_tension`(指节绳张力);
/// ④ `τ_shaft = T_rope · drum_radius · link_efficiency` ⇒ `shaft_torque_dyn`;
/// ⑤ `T_cmd = τ_shaft / cmd_drum_radius` ⇒ `cmd_tension`(指令索张力);
/// ⑥ `T_tendon = T_cmd / (e^{μ_arm·β_arm} · e^{μ_rem·β_rem})` ⇒ `tendon_tension`;
///    (绞盘**只减不增**:臂内绕行 + 远端腱导向)
/// ⑦ `F_tip = T_tendon · (tendon_arm / remote_finger_len) · force_stage` ⇒ `tip_force_dyn`。
///
/// ## ★ 三条口径声明
///
/// * **助力不在本条里**:助力带/离合那一级(预算 S4)是**准静态叠加**,与手的时变动作
///   不是同一个量纲口径 ⇒ 本条只算「人力链」;助力增益仍由预算轨判(登记为已知缺口)。
/// * **人力代理是契约,不是生理模型**:`F_human` 与角度的线性关系是**声明的人手代理**,
///   用来把「手在动」变成「链上有力」;真实的人机关系需要外部求解器(框架 T3)。
/// * **摩擦只减不增**:与 `budget.py` S6/S7 同一口径(曾写成乘法导致张力反增,已修正)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_finger_load(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let shaft_slot = match need_read(&view, "shaft_angle_out") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let full_slot = match need_read(&view, "shaft_full_deg") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let target_slot = match need_read(&view, "tip_force_target") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let fmax_slot = match need_read(&view, "human_force_max") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let flen_slot = match need_read(&view, "finger_len") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let frad_slot = match need_read(&view, "finger_radius") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let drum_slot = match need_read(&view, "drum_radius") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let eff_slot = match need_read(&view, "link_efficiency") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let cmd_drum_slot = match need_read(&view, "cmd_drum_radius") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let arm_mu_slot = match need_read(&view, "cable_mu") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let arm_wrap_slot = match need_read(&view, "cable_wrap_deg") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rem_mu_slot = match need_read(&view, "remote_mu") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rem_wrap_slot = match need_read(&view, "remote_wrap_deg") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let spool_slot = match need_read(&view, "spool_radius") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let arm_slot = match need_read(&view, "tendon_arm") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rlen_slot = match need_read(&view, "remote_finger_len") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let stage_slot = match need_read(&view, "force_stage") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    let w_torque = match need_write(&view, "joint_torque_cmd") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_rope = match need_write(&view, "rope_tension") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_shaft = match need_write(&view, "shaft_torque_dyn") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_cmd = match need_write(&view, "cmd_tension") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_tendon = match need_write(&view, "tendon_tension") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_tip = match need_write(&view, "tip_force_dyn") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_ratio = match need_write(&view, "tip_force_ratio") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    for target in 0..view.target_count() {
        let shaft_deg = match view.read_value(shaft_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let full_deg = match view.read_value(full_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let f_max = match view.read_value(fmax_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let finger_len = match view.read_value(flen_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let finger_r = match view.read_value(frad_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let drum_r = match view.read_value(drum_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let eff = match view.read_value(eff_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let cmd_r = match view.read_value(cmd_drum_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let arm_mu = match view.read_value(arm_mu_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let arm_wrap = match view.read_value(arm_wrap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rem_mu = match view.read_value(rem_mu_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rem_wrap = match view.read_value(rem_wrap_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let spool_r = match view.read_value(spool_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tendon_arm = match view.read_value(arm_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let remote_len = match view.read_value(rlen_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let stage = match view.read_value(stage_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let tip_target = match view.read_value(target_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };

        if !(full_deg > 0.0) {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/shaft_full_deg",
                "满行程角必须为正",
                "把 shaft_full_deg 设成该指的满行程输出轴角(度)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !(tip_target > 0.0) {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/tip_force_target",
                "指尖力目标必须为正",
                "把 tip_force_target 设成该档位的目标指尖力(N)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !(finger_r > 0.0) || !(cmd_r > 0.0) || !(remote_len > 0.0) {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/finger_radius",
                "有效半径 / 卷筒半径 / 远端指长必须为正",
                "把 finger_radius、cmd_drum_radius、remote_finger_len 设成实际值(> 0)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if !(eff > 0.0) || eff > 1.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/link_efficiency",
                "传动效率必须落在 (0, 1]",
                "把 link_efficiency 设成实际效率",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        // ① 人力代理(线性)
        let u = (shaft_deg.abs() / full_deg).min(1.0);
        let f_human = f_max * u;
        // ②③ 关节力矩 → 指节绳张力
        let m_joint = f_human * finger_len;
        let t_rope = m_joint / finger_r;
        // ④ 输出轴力矩(绳传动:降速 ⇒ 力矩放大)
        let tau_shaft = t_rope * drum_r * eff;
        // ⑤ 指令索张力
        let t_cmd = tau_shaft / cmd_r;
        // ⑥ 绞盘损耗(只减不增)
        let arm_gain = (arm_mu * arm_wrap.to_radians()).exp();
        let rem_gain = (rem_mu * rem_wrap.to_radians()).exp();
        let t_tendon = t_cmd / (arm_gain * rem_gain);
        // ⑦ 远端指尖力(F = T·ρ/L)
        let f_tip = t_tendon * (tendon_arm / remote_len) * stage;
        // ★ 与目标的可比量(档位无关 ⇒ 判据阈值可以跨档复用)
        let f_ratio = f_tip / tip_target;

        if write_finite(&view, w_torque, target, m_joint).is_err()
            || write_finite(&view, w_rope, target, t_rope).is_err()
            || write_finite(&view, w_shaft, target, tau_shaft).is_err()
            || write_finite(&view, w_cmd, target, t_cmd).is_err()
            || write_finite(&view, w_tendon, target, t_tendon).is_err()
            || write_finite(&view, w_tip, target, f_tip).is_err()
            || write_finite(&view, w_ratio, target, f_ratio).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- 重力与平面运动(2026-12-26 · ADR-0074)-----------------------------------

/// `mech.ballistic@1.0` —— 成员对级:自由抛体/落体(**闭式**,无阻力)。
///
/// 语义(发射点在原点、+z 向上、发射时刻 `t = 0`):
/// ① `pos_x = v_x0·t`、`pos_y = v_y0·t`、`pos_z = v_z0·t − ½·g·t²`;
/// ② `vel_x = v_x0`、`vel_y = v_y0`、`vel_z = v_z0 − g·t`;
/// ③ 回到发射平面的**飞行时间** `flight_time = 2·v_z0/g`(`v_z0 ≤ 0` ⇒ `0`:向下发射即落地);
/// ④ **落点** `landing_x = v_x0·flight_time`、`landing_y = v_y0·flight_time`;
/// ⑤ **射程** `range_m = √(landing_x² + landing_y²)`。
///
/// ★ **闭式 ⇒ 不是积分器**:每步按 `t` 重算同一条抛物线 ⇒ **逐帧结果与步长无关**
///   (⇒ 与 `mech.push_slide` 的 T2 逐帧积分正好构成对照:一个与步长无关,一个依赖步长)。
/// ★ **本条目只覆盖无阻力**:阻力项让质量进入 `β = k/m`,且命中时间变成**超越方程**
///   ⇒ 不在 T1 闭式档 ⇒ 另立条目(ADR-0074 §后果)。
/// ★ **扩展写接口是标量** ⇒ 向量量拆成分量(`pos_x/pos_y/pos_z` · `vel_x/vel_y/vel_z`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_ballistic(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let g_slot = match need_read(&view, "gravity") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let vx_slot = match need_read(&view, "launch_vx") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let vy_slot = match need_read(&view, "launch_vy") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let vz_slot = match need_read(&view, "launch_vz") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_px = match need_write(&view, "pos_x") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_py = match need_write(&view, "pos_y") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_pz = match need_write(&view, "pos_z") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_vx = match need_write(&view, "vel_x") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_vy = match need_write(&view, "vel_y") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_vz = match need_write(&view, "vel_z") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_ft = match need_write(&view, "flight_time") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_lx = match need_write(&view, "landing_x") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_ly = match need_write(&view, "landing_y") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_rng = match need_write(&view, "range_m") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    let t = view.time();
    for target in 0..view.target_count() {
        let g = match view.read_value(g_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let vx0 = match view.read_value(vx_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let vy0 = match view.read_value(vy_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let vz0 = match view.read_value(vz_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if g <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/gravity",
                "重力加速度必须为正",
                "把 gravity 设成实际重力加速度(> 0)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let pos_x = vx0 * t;
        let pos_y = vy0 * t;
        let pos_z = vz0 * t - 0.5 * g * t * t;
        let vel_z = vz0 - g * t;
        let flight_time = if vz0 > 0.0 { 2.0 * vz0 / g } else { 0.0 };
        let landing_x = vx0 * flight_time;
        let landing_y = vy0 * flight_time;
        let range_m = (landing_x * landing_x + landing_y * landing_y).sqrt();
        if write_finite(&view, w_px, target, pos_x).is_err()
            || write_finite(&view, w_py, target, pos_y).is_err()
            || write_finite(&view, w_pz, target, pos_z).is_err()
            || write_finite(&view, w_vx, target, vx0).is_err()
            || write_finite(&view, w_vy, target, vy0).is_err()
            || write_finite(&view, w_vz, target, vel_z).is_err()
            || write_finite(&view, w_ft, target, flight_time).is_err()
            || write_finite(&view, w_lx, target, landing_x).is_err()
            || write_finite(&view, w_ly, target, landing_y).is_err()
            || write_finite(&view, w_rng, target, range_m).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

/// `mech.push_slide@1.0` —— 成员对级:被推物体在水平面上的滑移(**库仑摩擦**,静/动)。
///
/// 语义(每步,`dt = view.step()`;x 沿推力方向):
/// ① 法向载荷 `N = m·g`(水平面、无其它竖向力)⇒ `normal_force = N`;
/// ② **静摩擦**:静止时若 `|F| ≤ μ_s·N` ⇒ **不动**(`v = 0`、位置不变、净力 = 0);
/// ③ 起动/滑行:`a = sign(F)·(|F| − μ_k·N)/m`;**半隐式欧拉** `v' = v + a·dt`、`x' = x + v'·dt`;
/// ④ `v'` 变号 ⇒ 回到静止判定(若 `|F| ≤ μ_s·N` ⇒ 钳到 `0` 并判为静止;否则立即反向起动);
/// ⑤ 写回:`slide_position`、`slide_velocity`、`moved`(0/1 · 当前是否在滑移)、
///    `net_force`(外力 − 摩擦力)、`friction_force`(实际摩擦力大小)。
///
/// ★ **滑块口径**:轮子当滑块 ⇒ 真实小车的**滚动阻力更小** ⇒ 位移是**乐观上界**。
/// ★ **T2 ⇒ 位移依赖步长**(半隐式欧拉一阶)⇒ 判据要用**解析解**对照并写明步长。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_push_slide(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let f_slot = match need_read(&view, "push_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let m_slot = match need_read(&view, "mass") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let ms_slot = match need_read(&view, "mu_static") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let mk_slot = match need_read(&view, "mu_kinetic") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let g_slot = match need_read(&view, "gravity") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let x_slot = match need_read(&view, "slide_position") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let v_slot = match need_read(&view, "slide_velocity") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_x = match need_write(&view, "slide_position") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_v = match need_write(&view, "slide_velocity") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_moved = match need_write(&view, "moved") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_net = match need_write(&view, "net_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_fric = match need_write(&view, "friction_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_norm = match need_write(&view, "normal_force") {
        Ok(slot) => slot,
        Err(code) => return code,
    };

    const V_EPS: f64 = 1e-12;
    let dt = view.step();
    for target in 0..view.target_count() {
        let f = match view.read_value(f_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mass = match view.read_value(m_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mu_s = match view.read_value(ms_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let mu_k = match view.read_value(mk_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let g = match view.read_value(g_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let x = match view.read_value(x_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let v = match view.read_value(v_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if mass <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/mass",
                "被推物体的质量必须为正",
                "把 mass 设成实际质量(> 0)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if g <= 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/gravity",
                "重力加速度必须为正",
                "把 gravity 设成实际重力加速度(> 0)",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if mu_s < 0.0 || mu_k < 0.0 {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/mu_static",
                "摩擦系数不能为负",
                "把 mu_static / mu_kinetic 设成非负的摩擦系数",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        if mu_s < mu_k {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "reads/mu_static",
                "静摩擦系数必须不小于动摩擦系数(mu_static ≥ mu_kinetic)",
                "把 mu_static 改成不小于 mu_kinetic 的值",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }

        let normal = mass * g;
        let f_static_max = mu_s * normal;
        let f_kinetic = mu_k * normal;
        let sign_f = if f > 0.0 {
            1.0
        } else if f < 0.0 {
            -1.0
        } else {
            0.0
        };

        let (x_new, v_new, friction, net, moved);
        if v.abs() <= V_EPS {
            // 静止:静摩擦能顶住 ⇒ 不动;顶不住 ⇒ 起动
            if f.abs() <= f_static_max {
                x_new = x;
                v_new = 0.0;
                friction = f.abs();
                net = 0.0;
                moved = 0.0;
            } else {
                let a = sign_f * (f.abs() - f_kinetic) / mass;
                v_new = a * dt;
                x_new = x + v_new * dt;
                friction = f_kinetic;
                net = f - sign_f * f_kinetic;
                moved = 1.0;
            }
        } else {
            // 滑行中:动摩擦**逆着速度**
            let dir = if v > 0.0 { 1.0 } else { -1.0 };
            let a = (f - dir * f_kinetic) / mass;
            let v_raw = v + a * dt;
            if v_raw * v <= 0.0 {
                // 速度变号 ⇒ 停下并重新判静摩擦
                if f.abs() <= f_static_max {
                    x_new = x;
                    v_new = 0.0;
                    friction = f.abs();
                    net = 0.0;
                    moved = 0.0;
                } else {
                    let a2 = sign_f * (f.abs() - f_kinetic) / mass;
                    v_new = a2 * dt;
                    x_new = x + v_new * dt;
                    friction = f_kinetic;
                    net = f - sign_f * f_kinetic;
                    moved = 1.0;
                }
            } else {
                v_new = v_raw;
                x_new = x + v_new * dt;
                friction = f_kinetic;
                net = f - dir * f_kinetic;
                moved = 1.0;
            }
        }

        if write_finite(&view, w_x, target, x_new).is_err()
            || write_finite(&view, w_v, target, v_new).is_err()
            || write_finite(&view, w_moved, target, moved).is_err()
            || write_finite(&view, w_net, target, net).is_err()
            || write_finite(&view, w_fric, target, friction).is_err()
            || write_finite(&view, w_norm, target, normal).is_err()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// `aero.prop@1.0` —— 桨的推力与扭矩(**纯闭式**,T1;ADR-0075)
// ---------------------------------------------------------------------------
//
// 来源:兄弟树 `/simspace-root/projects/simspace-apps/flap-plane/ext/aero_ext.c`
// 的 `aero_prop`(注册项 `aero.prop@1.0`,aero_ext.c:497;实现 :146-186)。
// 物理式(逐字同源):
//   推力 `T = K_T·ω²`、负载扭矩 `τ = K_Q·ω²`(桨系数模型
//   `T = C_T·ρ·n²·D⁴`、`τ = C_Q·ρ·n²·D⁵/(2π)`,n = ω/2π ⇒ 折成 ω 的二次式,
//   **K_T/K_Q 已把 ρ(空气密度)与 D(桨径)吸收进系数** ⇒ 是**外注的数值化
//   系数,不是物理属性** —— 口径在 ADR-0075 与 fixtures.md §11.21 声明)。
// 量纲:ω [s^-1] ⇒ K_T = N/(s^-1)² = N·s²(kg·m);K_Q = N·m·s²(kg·m²)。
//
// 读集(member):`prop_omega` `prop_K_T` `prop_K_Q`;
// 写集(member):`prop_thrust` [N] `prop_torque` [N·m]。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aero_prop(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let omega_slot = match need_read_any(&view, &["prop_omega", "omega_prop"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let kt_slot = match need_read_any(&view, &["prop_K_T", "prop_k_t"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let kq_slot = match need_read_any(&view, &["prop_K_Q"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_thrust = match need_write_any(&view, &["prop_thrust", "thrust_N"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write_any(&view, &["prop_torque", "prop_torque_Nm"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    for target in 0..view.target_count() {
        let omega = match view.read_value(omega_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let kt = match view.read_value(kt_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let kq = match view.read_value(kq_slot, target) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if !omega.is_finite() || !kt.is_finite() || !kq.is_finite() {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        let thrust = kt * omega * omega;
        let torque = kq * omega * omega;
        if !thrust.is_finite() || !torque.is_finite() {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        if view.write_value(w_thrust, target, thrust).is_err()
            || view.write_value(w_torque, target, torque).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---------------------------------------------------------------------------
// `aero.drive@1.0` —— 电机-桨转速积分(**有状态累积**,T2;ADR-0075)
// ---------------------------------------------------------------------------
//
// 来源:兄弟树 `aero_ext.c` 的 `aero_drive`(注册项 `aero.drive@1.0`,aero_ext.c:496;
// 实现 :69-137)。体例先例:`gear.rotary_drive@1.0`(θ/ω 状态累积)与
// `mech.motor@1.0`(直流电机转矩-转速),**不构成新系统概念**。
// 物理式(逐字同源):
//   ① 电机稳态转矩-转速直线:`I = (V − k_t·ω)/R`,`T_m = k_t·I`
//      (标准直流电机稳态特性,V [V] · k_t [N·m/A] · R [Ω]);
//   ② 桨负载扭矩:`τ = K_Q·ω²`(与 aero.prop 同口径);
//   ③ 转动方程 + **半隐式欧拉**(ω 先更新、θ 用**新** ω):
//      `α = (T_m − τ)/J`,`ω' = ω + α·dt`,`θ' = θ + ω'·dt`;
//   ④ 能量累积:`P = V·I`,`E' = E + P·dt`。
// 失败:任一输入非有限,或 `J ≤ 0` / `R ≤ 0` / `k_t ≤ 0` ⇒ NON_FINITE_VALUE。
//
// 读集(member):`prop_theta` `prop_omega` `motor_V_supply` `motor_k_t`
//   `motor_R_w` `J_total` `prop_K_Q` `energy_J`;
// 写集(member):`prop_theta` `prop_omega` `motor_current` [A] `motor_torque` [N·m]
//   `electrical_power` [W] `energy_J` [J]。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aero_drive(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let theta_slot = match need_read_any(&view, &["prop_theta", "theta_prop"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let omega_slot = match need_read_any(&view, &["prop_omega", "omega_prop"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let volt_slot = match need_read_any(&view, &["motor_V_supply"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let kt_slot = match need_read_any(&view, &["motor_k_t"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let rw_slot = match need_read_any(&view, &["motor_R_w"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let inertia_slot = match need_read_any(&view, &["J_total", "J_total_kgm2"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let kq_slot = match need_read_any(&view, &["prop_K_Q"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let energy_slot = match need_read(&view, "energy_J") {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_theta = match need_write_any(&view, &["prop_theta", "theta_prop"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_omega = match need_write_any(&view, &["prop_omega", "omega_prop"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_current = match need_write_any(&view, &["motor_current", "motor_current_A"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_torque = match need_write_any(&view, &["motor_torque", "motor_torque_Nm"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_power = match need_write_any(&view, &["electrical_power", "elec_power_W"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let w_energy = match need_write_any(&view, &["energy_J"]) {
        Ok(slot) => slot,
        Err(code) => return code,
    };
    let dt = view.step();
    for target in 0..view.target_count() {
        let read = |slot: usize| -> Result<f64, i32> { view.read_value(slot, target) };
        let theta = match read(theta_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let omega = match read(omega_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let volt = match read(volt_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let kt = match read(kt_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let rw = match read(rw_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let inertia = match read(inertia_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let kq = match read(kq_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        let energy = match read(energy_slot) {
            Ok(value) => value,
            Err(code) => return code,
        };
        if !theta.is_finite()
            || !omega.is_finite()
            || !volt.is_finite()
            || !kt.is_finite()
            || !rw.is_finite()
            || !inertia.is_finite()
            || !kq.is_finite()
            || !energy.is_finite()
            || inertia <= 0.0
            || rw <= 0.0
            || kt <= 0.0
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        // ① 电机稳态转矩-转速直线
        let current = (volt - kt * omega) / rw;
        let torque_motor = kt * current;
        // ② 桨负载扭矩
        let torque_prop = kq * omega * omega;
        // ③ 半隐式欧拉(ω 先更新、θ 用新 ω)
        let alpha = (torque_motor - torque_prop) / inertia;
        let omega_new = omega + alpha * dt;
        let theta_new = theta + omega_new * dt;
        // ④ 能量累积
        let power = volt * current;
        let energy_new = energy + power * dt;
        if !omega_new.is_finite()
            || !theta_new.is_finite()
            || !current.is_finite()
            || !power.is_finite()
            || !energy_new.is_finite()
        {
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        if view.write_value(w_theta, target, theta_new).is_err()
            || view.write_value(w_omega, target, omega_new).is_err()
            || view.write_value(w_current, target, current).is_err()
            || view.write_value(w_torque, target, torque_motor).is_err()
            || view.write_value(w_power, target, power).is_err()
            || view.write_value(w_energy, target, energy_new).is_err()
        {
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}

// ---- 判据 -------------------------------------------------------------------

/// `mech.range_criterion@1.0` —— 区间判据(`min ≤ value ≤ max`)。
///
/// 读集:由声明决定(取**第一个**读槽的值)。
/// `params`:`{"min": {"value": …}, "max": {"value": …}}`。
///
/// ⚠ 内核**只**把 `params.threshold` 换算到主读集的单位 ⇒ **`min`/`max` 必须自己写成同单位**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_range_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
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
    let min = match params.get("min").and_then(|v| v.get("value")).and_then(|v| v.as_f64()) {
        Some(value) => value,
        None => {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "params/min",
                "区间判据需要 params.min.value",
                "在判据的 params 里写 min",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    let max = match params.get("max").and_then(|v| v.get("value")).and_then(|v| v.as_f64()) {
        Some(value) => value,
        None => {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "params/max",
                "区间判据需要 params.max.value",
                "在判据的 params 里写 max",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    if min > max {
        mech_error(
            &mut *outcome,
            "BAD_RESULT",
            "params/min",
            "区间反了:min > max",
            "交换 min 与 max",
        );
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    // 裕度:区间外 = 越界的距离(负);区间内 = 到最近边界的距离(非负)
    let (threshold, margin) = if value < min {
        (min, value - min)
    } else if value > max {
        (max, max - value)
    } else {
        let low_gap = value - min;
        let high_gap = max - value;
        if low_gap <= high_gap {
            (min, low_gap)
        } else {
            (max, high_gap)
        }
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(
                if value >= min && value <= max { "成立" } else { "不成立" }
            ),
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

/// `mech.fidelity_criterion@1.0` —— 保真度判据(`|误差| ≤ 阈值`)。
///
/// 读集:由声明决定(取**第一个**读槽的值 = 误差,rad)。
/// `params`:`{"threshold": {"value": …, "dim": …}}`(内核会把阈值换算到主读集的单位)。
///
/// ⚠ **与 `le.abs_criterion` 语义重复** —— 库里没有"语义别名/派生"的机制
///   ⇒ 同一条语义被复制了两份(记在 `docs/design/library-gap-ledger.md`)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_fidelity_criterion(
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
    let params = match view.params() {
        Ok(params) => params,
        Err(code) => return code,
    };
    let threshold = match params
        .get("threshold")
        .and_then(|t| t.get("value"))
        .and_then(|v| v.as_f64())
    {
        Some(value) => value,
        None => {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "params/threshold",
                "保真度判据需要 params.threshold.value",
                "在判据的 params 里写 threshold",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    let value = raw.abs();
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(
                if value <= threshold { "成立" } else { "不成立" }
            ),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(threshold - value),
                "margin_saturated" => Json::Bool(false),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `mech.ratio_criterion@1.0` —— 助力增益判据(`增益 ≥ 阈值`)。
///
/// 读集:由声明决定(取**第一个**读槽的值 = 增益,无量纲)。
/// `params`:`{"threshold": {"value": …}}`(内核会把阈值换算到主读集的单位)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_ratio_criterion(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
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
        .and_then(|t| t.get("value"))
        .and_then(|v| v.as_f64())
    {
        Some(value) => value,
        None => {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "params/threshold",
                "增益判据需要 params.threshold.value",
                "在判据的 params 里写 threshold",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
    };
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(
                if value >= threshold { "成立" } else { "不成立" }
            ),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(value - threshold),
                "margin_saturated" => Json::Bool(false),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `mech.check_balance@1.0` —— 地面法向力之和 vs 总重(相对残差 ≤ 容差)。
///
/// ★ 兄弟树原型:flap-plane/ext/mech_ext.c:821(2026-12-27 入库;语义逐行对齐)。
/// 读集:`[Σ法向力, 总重, 容差]`(都是**成员变量**,由外部算好/publish)。
/// 数学:`rel = |ΣN − W| / W;成立 ⇔ rel ≤ tol`;裕度 = tol − rel。
/// 手算核对:ΣN=980 N,W=1000 N,tol=0.05 ⇒ rel=0.02 ⇒ 成立,margin=0.03。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_check_balance(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() < 3 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let (name, _) = view.read_ref(0);
    let sum_n = match view.read_value(0, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let w_tot = match view.read_value(1, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let tol = match view.read_value(2, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    if !sum_n.is_finite() || !w_tot.is_finite() || !tol.is_finite() || w_tot <= 0.0 || tol < 0.0 {
        mech_error(
            &mut *outcome,
            "NON_FINITE_VALUE",
            "check_balance/reads",
            "输入非有限数(或总重非正、容差为负)",
            "检查 ΣN / 总重 / 容差的值",
        );
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    let rel = (sum_n - w_tot).abs() / w_tot;
    let margin = tol - rel;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if rel <= tol { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(rel),
                "threshold" => Json::from_f64(tol),
                "margin" => Json::from_f64(margin),
                "tolerance_rel" => Json::from_f64(tol),
                "sum_normal_N" => Json::from_f64(sum_n),
                "total_weight_N" => Json::from_f64(w_tot),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `aero.check_cg@1.0` —— 配平判据(三个条件同时成立:弦长比 + 在弦内 + 高于推力线)。
///
/// ★ 兄弟树原型:rc-plane/ext/aero_ext.c:375(2026-12-27 入库;语义逐行对齐)。
/// 读集:`[重心弦长比, 最小弦长比, 在弦内(0/1), 高于推力线(mm)]`。
/// 数学:`成立 ⇔ frac ≥ min_frac 且 in_chord ≥ 0.5 且 above > 0`;
/// 见证裕度取**最紧**的一项(在弦内不成立 ⇒ −1;高于推力线不成立 ⇒ −|above|)。
/// 手算核对:frac=0.35,min=0.25,in=1,above=12 ⇒ 成立,margin=0.10。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aero_check_cg(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() < 4 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let (name, _) = view.read_ref(0);
    let frac = match view.read_value(0, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let min_frac = match view.read_value(1, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let in_chord = match view.read_value(2, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    let above = match view.read_value(3, 0) {
        Ok(value) => value,
        Err(code) => return code,
    };
    if ![frac, min_frac, in_chord, above].iter().all(|v| v.is_finite()) {
        mech_error(
            &mut *outcome,
            "NON_FINITE_VALUE",
            "check_cg/reads",
            "输入非有限数",
            "检查四个读槽的值",
        );
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    let ok = (frac >= min_frac) && (in_chord >= 0.5) && (above > 0.0);
    let mut margin = frac - min_frac;
    if in_chord < 0.5 {
        margin = -1.0;
    }
    if above <= 0.0 && margin > -1.0 {
        margin = -above.abs();
    }
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if ok { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&name),
                "value" => Json::from_f64(frac),
                "threshold" => Json::from_f64(min_frac),
                "margin" => Json::from_f64(margin),
                "cg_in_wing_chord" => Json::from_i64(if in_chord >= 0.5 { 1 } else { 0 }),
                "cg_above_thrust_mm" => Json::from_f64(above),
            },
        },
    );
    ext::SIMSPACE_OK
}

// ===========================================================================
// ★ 第三轮 B② · 库外私有扩展提升进主库(2026-12-27;C ABI 零改动)
//    原型:flap-plane/ext/{mech_ext.c, joint_ext.c} · contact-family-ext/contact_ext.c
//    移植纪律:语义逐行对齐 C 原型;槽序 = 定义 reads/writes 顺序。
//    mech.dyn(468 行整车物理主循环)本轮**未移植** —— 见 §13.3/回执的显式登记。
// ===========================================================================

/// `mech.gravity@1.0` —— 重力:`weight_N = m[kg]·g`(原型 mech_ext.c:702;36 行)。
/// 读集:`[mass_g_raw(克), g_nominal(m/s²)]`;写集:`[weight_N]`(与生产空间 declaration-c 逐名对齐)。
/// 数学:`weight = (mass_g_raw × 1e-3)·g_nominal`。手算:500 克 × 9.81 ⇒ 4.905 N。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_gravity(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for target in 0..view.target_count() {
        let mass_g_raw = match view.read_value(0, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        let g = match view.read_value(1, target) {
            Ok(v) => v,
            Err(code) => return code,
        };
        if !mass_g_raw.is_finite() || !g.is_finite() || mass_g_raw < 0.0 || g <= 0.0 {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "mech.gravity/reads",
                "输入不是有限数(或质量为负、g 非正)",
                "检查质量与 g 的值",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        let weight = (mass_g_raw * 1e-3) * g;
        if !weight.is_finite() {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "mech.gravity/weight",
                "weight_N 非有限数",
                "检查质量与 g 的量级",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        if view.write_value(0, target, weight).is_err() {
            mech_error(
                &mut *outcome,
                "UNDECLARED_WRITE",
                "mech.gravity/writes",
                "写槽不可用",
                "检查写槽声明",
            );
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    ext::SIMSPACE_OK
}

/// `mech.publish@1.0` —— 把**注入的属性**发布成**成员变量**(原型 mech_ext.c:876;36 行)。
/// 通用实现:第 i 个读槽 → 第 i 个写槽(同名同序,由模型保证);被发布的值必须有限。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_publish(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let n = view.read_count().min(view.write_count());
    if n > 64 {
        mech_error(
            &mut *outcome,
            "BAD_RESULT",
            "mech.publish/slots",
            "发布槽超过 64",
            "减少发布槽数量",
        );
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    for target in 0..view.target_count() {
        for i in 0..n {
            let v = match view.read_value(i, target) {
                Ok(v) => v,
                Err(_) => {
                    mech_error(
                        &mut *outcome,
                        "UNDECLARED_READ",
                        "mech.publish/reads",
                        "读槽不可用",
                        "检查读槽声明",
                    );
                    return ext::SIMSPACE_ERR_UNDECLARED_READ;
                }
            };
            if !v.is_finite() {
                mech_error(
                    &mut *outcome,
                    "NON_FINITE_VALUE",
                    "mech.publish/values",
                    "被发布的量不是有限数",
                    "检查被发布的量",
                );
                return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
            }
            if view.write_value(i, target, v).is_err() {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_WRITE",
                    "mech.publish/writes",
                    "写槽不可用",
                    "检查写槽声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    ext::SIMSPACE_OK
}

/// `contact.hertz@1.0` —— Hertz 点/线接触:刚度·阻尼·法向力·接触斑·p_max
/// (原型 contact-family-ext/contact_ext.c:78;143 行;零常数,输入全为注入属性)。
/// 物理:E* = 1/[(1−ν₁²)/E₁+(1−ν₂²)/E₂];1/R* = 1/R₁+1/R₂(0=平面);
///   点接触 F=(4/3)E*√R*·δ^1.5,k=2E*√(R*δ),A=πa²,p=1.5F/A;
///   线接触 F=(π/4)E*L·δ,k=(π/4)E*L,A=2bL,p=2F/(πbL);
///   阻尼(Kelvin–Voigt)c=2ζ√(k·m_eff);口径系数乘在压强上。
/// 手算核对(用例 contact-hertz-point):钢-钢 E₁=E₂=210 GPa、ν=0.3、R*=0.01 m、
///   δ=1e-4 m ⇒ E*=115.38 GPa;F=(4/3)·E*·√R*·δ^1.5 ⇒ 48.6 N 级;k≈…
///   (用例内按同一公式断言,比对 C 原型同输入输出)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_contact_hertz(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    const CH_LOAD: usize = 0;
    const CH_MODE: usize = 1;
    const CH_TYPE: usize = 2;
    const CH_R1: usize = 3;
    const CH_R2: usize = 4;
    const CH_LEN: usize = 5;
    const CH_E1: usize = 6;
    const CH_NU1: usize = 7;
    const CH_E2: usize = 8;
    const CH_NU2: usize = 9;
    const CH_MEFF: usize = 10;
    const CH_ZETA: usize = 11;
    const CH_INTERF: usize = 12;
    const CH_FACTOR: usize = 13;
    let view = ExtView::new(&*ctx);
    for target in 0..view.target_count() {
        let mut v = [0.0f64; 14];
        for (i, slot) in v.iter_mut().enumerate() {
            match view.read_value(i, target) {
                Ok(value) => *slot = value,
                Err(_) => {
                    mech_error(
                        &mut *outcome,
                        "UNDECLARED_READ",
                        "contact.hertz/reads",
                        "读槽不可用(contact.hertz 的读集)",
                        "检查读槽声明",
                    );
                    return ext::SIMSPACE_ERR_UNDECLARED_READ;
                }
            }
        }
        if v.iter().any(|x| !x.is_finite()) {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "contact.hertz/reads",
                "输入不是有限数",
                "检查读集的值",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        let (load, mode, ctype, r1, r2, len) =
            (v[CH_LOAD], v[CH_MODE], v[CH_TYPE], v[CH_R1], v[CH_R2], v[CH_LEN]);
        let (e1, nu1, e2, nu2, meff, zeta, interference, factor) =
            (v[CH_E1], v[CH_NU1], v[CH_E2], v[CH_NU2], v[CH_MEFF], v[CH_ZETA], v[CH_INTERF], v[CH_FACTOR]);
        if !(e1 > 0.0) || !(e2 > 0.0) || !(0.0..1.0).contains(&nu1) || !(0.0..1.0).contains(&nu2)
            || r1 < 0.0 || r2 < 0.0 || meff < 0.0 || zeta < 0.0 || interference < 0.0 || factor < 0.0
        {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "contact.hertz/params",
                "材料/几何/阻尼参数非法(E>0,0≤ν<1,R≥0,m_eff≥0,ζ≥0)",
                "检查材料与几何参数",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let is_line = ctype >= 1.0;
        if is_line && !(len > 0.0) {
            mech_error(
                &mut *outcome,
                "BAD_RESULT",
                "contact.hertz/length",
                "线接触必须给有效接触长度 contact_length_m",
                "补 contact_length_m",
            );
            return ext::SIMSPACE_ERR_BAD_RESULT;
        }
        let e_star = 1.0 / ((1.0 - nu1 * nu1) / e1 + (1.0 - nu2 * nu2) / e2);
        let mut inv_r = 0.0;
        if r1 > 0.0 { inv_r += 1.0 / r1; }
        if r2 > 0.0 { inv_r += 1.0 / r2; }
        let r_star = if inv_r > 0.0 { 1.0 / inv_r } else { 0.0 };
        let mut delta = 0.0f64;
        let mut force = 0.0f64;
        let mut engaged = false;
        if mode < 0.5 {
            delta = interference;
            engaged = delta > 0.0;
        } else {
            force = if load > 0.0 { load } else { 0.0 };
            engaged = force > 0.0;
        }
        let mut k = 0.0f64;
        let mut area = 0.0f64;
        let mut pressure = 0.0f64;
        if engaged {
            if !(r_star > 0.0) {
                mech_error(
                    &mut *outcome,
                    "BAD_RESULT",
                    "contact.hertz/curvature",
                    "Hertz 接触需要曲率:至少一侧半径 > 0",
                    "给 R₁ 或 R₂ 一个正值",
                );
                return ext::SIMSPACE_ERR_BAD_RESULT;
            }
            if !is_line {
                if mode < 0.5 {
                    force = (4.0 / 3.0) * e_star * r_star.sqrt() * delta.powf(1.5);
                } else {
                    delta = (3.0 * force / (4.0 * e_star * r_star.sqrt())).powf(2.0 / 3.0);
                }
                let a = (r_star * delta).sqrt();
                k = 2.0 * e_star * (r_star * delta).sqrt();
                area = std::f64::consts::PI * a * a;
                pressure = if area > 0.0 { 1.5 * force / area } else { 0.0 };
            } else {
                if mode < 0.5 {
                    force = (std::f64::consts::PI / 4.0) * e_star * len * delta;
                } else {
                    delta = 4.0 * force / (std::f64::consts::PI * e_star * len);
                }
                let b = (r_star * delta).sqrt();
                k = (std::f64::consts::PI / 4.0) * e_star * len;
                area = 2.0 * b * len;
                pressure = if b > 0.0 && len > 0.0 {
                    2.0 * force / (std::f64::consts::PI * b * len)
                } else {
                    0.0
                };
            }
        }
        pressure *= factor;
        let damping = if k > 0.0 && meff > 0.0 && zeta > 0.0 {
            2.0 * zeta * (k * meff).sqrt()
        } else {
            0.0
        };
        if ![k, damping, force, area, pressure].iter().all(|x| x.is_finite()) {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "contact.hertz/outputs",
                "算出来的量非有限数",
                "检查输入量级",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        for (slot, value) in [
            k, damping, force, area, pressure,
            if engaged { 1.0 } else { 0.0 },
        ]
        .iter()
        .enumerate()
        {
            if view.write_value(slot, target, *value).is_err() {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_WRITE",
                    "contact.hertz/writes",
                    "写槽不可用",
                    "检查写槽声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    ext::SIMSPACE_OK
}

/// `joint.demand@1.0` —— 塔柱外载需求分配(原型 joint_ext.c:382;91 行;成员对作用域)。
/// 判定台 = 目标 id `judge_01`(按 id 认,不靠下标)。运行期通道(全部取自判定台):
///   0 flap_T_react_l 1 flap_T_react_r 2 total_weight_N 3 load_torque_Nm
///   4 theta_crank_l 5 flap_cg_arm_m 6 crank_r_m;逐目标读**载荷路径系数** 7..16。
/// 数学:翼反力 F = −T/力臂(向上+);曲柄当量切向力 = T/曲柄半径,按 θ 分解 Y/Z;
///   每面 ax = Σ ax_c[k]·chan[k],lat = Σ lat_c[k]·chan[k];判定台格 = 各面合计。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_joint_demand(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let targets = view.target_count();
    let mut judge: Option<usize> = None;
    for t in 0..targets {
        // ★ 判定台按**第一个成员 id** 认(与 C 原型 ctx->target_ids 语义对齐:
        //   成员对作用域里 target 的首个成员名;pair 目标 id 是 "a+b" 拼串,不含裸成员名)
        let is_judge = view.member(t, 0).as_deref() == Some("judge_01")
            || view.target_id(t).split('+').next() == Some("judge_01");
        if is_judge {
            judge = Some(t);
            break;
        }
    }
    let judge = match judge {
        Some(j) => j,
        None => {
            mech_error(
                &mut *outcome,
                "AMBIGUOUS_MEMBER",
                "joint.demand/scope",
                "作用域里没有判定台(judge_01)—— 运行期通道读不到",
                "把判定台成员放进本作用域",
            );
            return ext::SIMSPACE_ERR_AMBIGUOUS_MEMBER;
        }
    };
    let mut ch = [0.0f64; 7];
    for (i, slot) in ch.iter_mut().enumerate() {
        match view.read_value(i, judge) {
            Ok(v) => *slot = v,
            Err(_) => {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_READ",
                    "joint.demand/reads",
                    "读槽不可用(判定台)",
                    "检查判定台的运行期通道声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        }
    }
    let arm = ch[5];
    let wing_l = if arm > 0.0 { -ch[0] / arm } else { 0.0 };
    let wing_r = if arm > 0.0 { -ch[1] / arm } else { 0.0 };
    let crank_f = if ch[6] > 0.0 { ch[3] / ch[6] } else { 0.0 };
    let th = ch[4];
    let crank_y = -crank_f * th.sin();
    let crank_z = crank_f * th.cos();
    let chan = [wing_l, wing_r, ch[2], crank_y, crank_z];
    let mut sum_total = 0.0f64;
    for t in 0..targets {
        let mut coef = [0.0f64; 10];
        for (i, slot) in coef.iter_mut().enumerate() {
            match view.read_value(7 + i, t) {
                Ok(v) => *slot = v,
                Err(_) => {
                    mech_error(
                        &mut *outcome,
                        "UNDECLARED_READ",
                        "joint.demand/coef",
                        "读槽不可用(载荷路径系数)",
                        "检查系数声明(载体自己的;判定台没有 ⇒ 0)",
                    );
                    return ext::SIMSPACE_ERR_UNDECLARED_READ;
                }
            }
        }
        let mut ax = 0.0f64;
        let mut lat = 0.0f64;
        for k in 0..5 {
            ax += coef[k] * chan[k];
            lat += coef[5 + k] * chan[k];
        }

        let (mut ax_out, mut lat_out, mut total_out) = (ax, lat, 0.0f64);
        if t == judge {
            ax_out = 0.0;
            lat_out = 0.0;
        }
        sum_total += total_out;
        let _ = total_out;
        for (slot, value) in [(0usize, ax_out), (1, lat_out), (2, total_out)] {
            if view.write_value(slot, t, value).is_err() {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_WRITE",
                    "joint.demand/writes",
                    "写槽不可用",
                    "检查写槽声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    if view.write_value(2, judge, sum_total).is_err() {
        mech_error(
            &mut *outcome,
            "UNDECLARED_WRITE",
            "joint.demand/writes",
            "写槽不可用(判定台总量)",
            "检查写槽声明",
        );
        return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
    }
    ext::SIMSPACE_OK
}

/// `joint.face@1.0` —— 逐面多面接触求解(原型 joint_ext.c:383;133 行;成员对作用域)。
/// 读槽:0 gap 1 preload_force 2 contact_state(装配链)3 face_ax_load_N
///   4 face_lat_load_N 5..9 face_share_ax/lat/area/mu/sigma_pull/sigma_bear/role_code/interference
///   (逐行对齐原型 JF_* 序;成员级读槽取**第一片** = 下标 t)
/// 数学:压紧 = gap≤0 且 contact≥1;压紧力 = min(|preload|, σ_承压·面积);
///   槽底面:拉脱容量 = σ_拉脱·面积、承压容量 = σ_承压·面积;侧面:均取承压;
///   滑移容量 = μ_eff·压紧力(μ_eff = 运行期摩擦,0 则回落注入 μ);
///   状态码:0 未接触 / 1 压紧 / 2 脱开 / 3 滑移。
/// 手算核对(用例 joint-face-hold):面积 2e-4 m²、σ_pull=80 MPa ⇒ cap=16000 N;
///   demand(ax·份额)=4000 N ≤ cap 且 slip 容量 8000 N ≥ 6000 N 且已压紧 ⇒ hold 成立。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_joint_face(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    const JF_GAP: usize = 0;
    const JF_PRELOAD: usize = 1;
    const JF_CONTACT: usize = 2;
    const JF_AXLOAD: usize = 3;
    const JF_LATLOAD: usize = 4;
    const JF_SHARE_AX: usize = 5;
    const JF_SHARE_LAT: usize = 6;
    const JF_AREA: usize = 7;
    const JF_MU: usize = 8;
    const JF_SIG_PULL: usize = 9;
    const JF_SIG_BEAR: usize = 10;
    const JF_ROLE: usize = 11;
    const JF_INTERF: usize = 12;
    const JF_MU_RT: usize = 13;
    let view = ExtView::new(&*ctx);
    for t in 0..view.target_count() {
        let mut v = [0.0f64; 14];
        for (i, slot) in v.iter_mut().enumerate() {
            match view.read_value(i, t) {
                Ok(value) => *slot = value,
                Err(_) => {
                    mech_error(
                        &mut *outcome,
                        "UNDECLARED_READ",
                        "joint.face/reads",
                        "读槽不可用(装配链/面几何)",
                        "检查读槽声明",
                    );
                    return ext::SIMSPACE_ERR_UNDECLARED_READ;
                }
            }
        }
        let (gap, preload, contact, ax, lat) =
            (v[JF_GAP], v[JF_PRELOAD], v[JF_CONTACT], v[JF_AXLOAD], v[JF_LATLOAD]);
        let (s_ax, s_lat, area, mu, sig_pull, sig_bear, role, mu_rt) =
            (v[JF_SHARE_AX], v[JF_SHARE_LAT], v[JF_AREA], v[JF_MU], v[JF_SIG_PULL], v[JF_SIG_BEAR], v[JF_ROLE], v[JF_MU_RT]);
        if ![gap, preload, contact, ax, lat, s_ax, s_lat, area, mu, sig_pull, sig_bear, role, mu_rt]
            .iter()
            .all(|x| x.is_finite())
            || area < 0.0 || mu < 0.0 || s_ax < 0.0 || s_lat < 0.0
        {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "joint.face/reads",
                "输入不是有限数(或面积/摩擦/份额为负)",
                "检查注入几何与材料",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        let pressed = gap <= 0.0 && contact >= 1.0;
        let press_elastic = preload.abs();
        let press_cap = sig_bear * area;
        let mut press = press_elastic.min(press_cap);
        let tension: f64;
        let mut compression: f64;
        let tangent: f64;
        let mut cap_sep: f64;
        let mut cap_bear: f64;
        if role < 0.5 {
            // 槽底(法向 = 装配轴):轴向拉拔 = 脱开风险;横向 = 摩擦滑移
            let ax_f = ax * s_ax;
            tension = if ax_f > 0.0 { ax_f } else { 0.0 };
            compression = if ax_f < 0.0 { -ax_f } else { 0.0 };
            tangent = lat.abs() * s_lat;
            cap_sep = sig_pull * area;
            cap_bear = sig_bear * area;
        } else {
            // 侧面(法向 = 榫宽方向):横向压紧(承压);轴向拉拔 = 摩擦滑移
            compression = lat.abs() * s_lat;
            tangent = if ax > 0.0 { ax * s_ax } else { 0.0 };
            cap_sep = sig_bear * area;
            cap_bear = sig_bear * area;
            tension = 0.0;
        }
        // 没压上 ⇒ 该面不承载:抗拔容量 = 0
        if !pressed {
            cap_sep = 0.0;
            cap_bear = 0.0;
            press = 0.0;
        }
        let sep_margin = if tension > 0.0 { cap_sep - tension } else { cap_bear - compression };
        let mu_eff = if mu_rt > 0.0 { mu_rt } else { mu };
        let slip_cap = mu_eff * press;
        let slip_margin = slip_cap - tangent;
        let state = if !pressed {
            0.0
        } else if sep_margin < 0.0 {
            2.0
        } else if slip_margin < 0.0 {
            3.0
        } else {
            1.0
        };
        let capacity = cap_sep;
        let demand = tension;
        let slip_demand = tangent;
        if ![press, capacity, slip_cap, demand, slip_demand].iter().all(|x| x.is_finite()) {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "joint.face/outputs",
                "算出来的量非有限数",
                "检查输入量级",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        for (slot, value) in [
            (0usize, press),
            (1, capacity),
            (2, slip_cap),
            (3, demand),
            (4, slip_demand),
            (5, state),
        ] {
            if view.write_value(slot, t, value).is_err() {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_WRITE",
                    "joint.face/writes",
                    "写槽不可用",
                    "检查写槽声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    ext::SIMSPACE_OK
}

/// `joint.face_hold@1.0` —— 逐面判定:未脱开且未滑移 ⇒ 成立
/// (原型 joint_ext.c:384;36 行;成员对作用域;一次判一个面,汇总在调用方)。
/// 读槽:0 face_demand_N 1 face_capacity_N 2 face_slip_demand_N
///       3 face_slip_capacity_N 4 contact_state。
/// 数学:成立 ⇔ demand ≤ cap 且 slip_dem ≤ slip_cap 且 contact ≥ 1;margin = min(两裕度)。
/// 手算核对(用例 joint-face-hold):4000 ≤ 16000、6000 ≤ 8000、contact=1
///   ⇒ 成立;margin = min(12000, 2000) = **2000 N**。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_joint_face_hold(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    if view.read_count() < 5 {
        return ext::SIMSPACE_ERR_BAD_RESULT;
    }
    let demand = match view.read_value(0, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let cap = match view.read_value(1, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let slip_dem = match view.read_value(2, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let slip_cap = match view.read_value(3, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let contact = match view.read_value(4, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    if ![demand, cap, slip_dem, slip_cap, contact].iter().all(|x| x.is_finite()) {
        mech_error(
            &mut *outcome,
            "NON_FINITE_VALUE",
            "joint.face_hold/reads",
            "非有限数",
            "检查五个读槽",
        );
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    let sep_margin = cap - demand;
    let slip_margin = slip_cap - slip_dem;
    let margin = sep_margin.min(slip_margin);
    let ok = demand <= cap && slip_dem <= slip_cap && contact >= 1.0;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if ok { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str("face_demand_N"),
                "value" => Json::from_f64(demand),
                "threshold" => Json::from_f64(cap),
                "margin" => Json::from_f64(margin),
                "slip_demand_N" => Json::from_f64(slip_dem),
                "slip_capacity_N" => Json::from_f64(slip_cap),
                "contact_state" => Json::from_f64(contact),
                "sense" => Json::from_f64(-1.0),
            },
        },
    );
    ext::SIMSPACE_OK
}

// ===========================================================================
// ★ `mech.dyn@1.0` —— 传动链 + 四杆翼 + 轮地 + 电气的**涌现动力学**(约束级)
//    第三轮 B② · 从兄弟树 mech_ext.c:228–906(468 行)**逐行移植**(2026-12-27)。
//    验收口径 = 场景级跨实现对拍(A=Rust 主库 / B=C 原型 .so;cross_impl_parity)。
//
// ★ 架构(照抄原型头注释):ABI 下 member 函数读不到别的成员 ⇒ 跨成员耦合状态
//   必须同成员承载;作用域 = powertrain 组(只有 judge_01)。内核函数依赖无环
//   ⇒ 四杆(mech.flap)与传动链合成一个函数。
// ★ 传动链:5 刚体(A 电机转子/B 中间/C 输出/E 曲柄/W 轮)+ 4 柔性啮合(rack 坐标、
//   单边带隙 j/2、隐式后向欧拉接触求解、冠级容量钳位);速比**涌现**而非声明
//   (电机→E = 3³ = 27;电机→W = 27×10/12)。
// ★ target 语义:scope = member + predicate in_group massive ⇒ **只有整车成员跑 dyn**
//   (5 刚体是该成员实例的内部状态;单 target 实现)。
// ===========================================================================

/// C 原型 `fourbar_phi`(mech_ext.c:60):两圆求交解翼臂方向角;z 较大的一支。
fn fourbar_phi(theta: f64, r: f64, l: f64, e: f64, hy: f64, hz: f64) -> Option<f64> {
    let (px, pz) = (r * theta.cos(), r * theta.sin());
    let (dx, dz) = (hy - px, hz - pz);
    let a2 = dx * dx + dz * dz;
    if !(a2 > 0.0) { return None; }
    let len = a2.sqrt();
    let b = (a2 + l * l - e * e) / (2.0 * len);
    let h2 = l * l - b * b;
    if h2 < 0.0 { return None; }
    let (ux, uz) = (dx / len, dz / len);
    let h = h2.sqrt();
    let (q1x, q1z) = (px + b * ux - h * uz, pz + b * uz + h * ux);
    let (q2x, q2z) = (px + b * ux + h * uz, pz + b * uz - h * ux);
    let (qx, qz) = if q1z >= q2z { (q1x, q1z) } else { (q2x, q2z) };
    if !qx.is_finite() || !qz.is_finite() { return None; }
    Some((qz - hz).atan2(qx - hy))
}


    // ---- mech.dyn 57 写槽序(= C DW_* 序;见 fixtures.md §13.10 表)----
    const DW_THETA_A: usize = 0;  const DW_OMEGA_A: usize = 1;
    const DW_THETA_B: usize = 2;  const DW_OMEGA_B: usize = 3;
    const DW_THETA_C: usize = 4;  const DW_OMEGA_C: usize = 5;
    const DW_THETA_E: usize = 6;  const DW_OMEGA_E: usize = 7;
    const DW_THETA_W: usize = 8;  const DW_OMEGA_W: usize = 9;
    const DW_XBODY: usize = 10;   const DW_VBODY: usize = 11;
    const DW_ENERGY: usize = 12;  const DW_CURRENT: usize = 13;
    const DW_TORQUE: usize = 14;  const DW_POWER: usize = 15;
    const DW_CRANK_L: usize = 16; const DW_CRANK_R: usize = 17;
    const DW_SLIP: usize = 18;    const DW_NORMAL_L: usize = 19;
    const DW_NORMAL_R: usize = 20; const DW_FRICTION: usize = 21;
    const DW_TRACTION: usize = 22;
    const DW_GAP1: usize = 23; const DW_GAP2: usize = 24;
    const DW_GAP3: usize = 25; const DW_GAP4: usize = 26;
    const DW_TAU1: usize = 27; const DW_TAU2: usize = 28;
    const DW_TAU3: usize = 29; const DW_TAU4: usize = 30;
    const DW_LOAD: usize = 31;
    const DW_WTHETA_L: usize = 32; const DW_WOMEGA_L: usize = 33;
    const DW_TREACT_L2: usize = 34; const DW_MU_L: usize = 35;
    const DW_WTHETA_R: usize = 36; const DW_WOMEGA_R: usize = 37;
    const DW_TREACT_R2: usize = 38; const DW_MU_R: usize = 39;
    const DW_SLIPABSMAX: usize = 40; const DW_FORCEPEAK: usize = 41;
    const DW_IPEAK: usize = 42; const DW_KNOCK: usize = 43;
    const DW_OMEGASTEADY: usize = 44; const DW_RATIOOBS: usize = 45;
    const DW_STEADYT: usize = 46;
    const DW_CONTACT1: usize = 47; const DW_CONTACT2: usize = 48;
    const DW_CONTACT3: usize = 49; const DW_CONTACT4: usize = 50;
    const DW_FORCEPEAK_TOOTH: usize = 51; const DW_BACKLASH_OBS: usize = 52;
    const DW_KNOCKRATE: usize = 53;
    const DW_CDEMAND: usize = 54; const DW_CSLIP: usize = 55;
    const DW_SLIPABSMAX_STEADY: usize = 56; // 尾槽(框架声明后才写;写掩码按声明置位)

/// `mech.dyn@1.0` LibraryEntry(读集 = 生产 declaration-c 73 名,逐序;§13.10 表)

#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_dyn(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    // ---- 读槽序(= 生产 declaration-c 顺序;与 C 枚举 D_* 逐序 1:1,表见 §13.10)----
    const D_THETA_A: usize = 0;  const D_OMEGA_A: usize = 1;
    const D_THETA_B: usize = 2;  const D_OMEGA_B: usize = 3;
    const D_THETA_C: usize = 4;  const D_OMEGA_C: usize = 5;
    const D_THETA_E: usize = 6;  const D_OMEGA_E: usize = 7;
    const D_THETA_W: usize = 8;  const D_OMEGA_W: usize = 9;
    const D_XBODY: usize = 10;   const D_VBODY: usize = 11;
    const D_ENERGY: usize = 12;  const D_VOLT: usize = 13;
    const D_KT: usize = 14;      const D_RW: usize = 15;
    const D_GEARHEAD: usize = 16;
    const D_JA: usize = 17;      const D_JB: usize = 18;
    const D_JC: usize = 19;      const D_JE: usize = 20;
    const D_JW: usize = 21;
    const D_TREACT_L: usize = 22; const D_TREACT_R: usize = 23;
    const D_JBACK: usize = 24;
    const D_KSPUR: usize = 25;   const D_CSPUR: usize = 26;
    const D_KCFRIC: usize = 27;  const D_CCFRIC: usize = 28;
    const D_ETAS: usize = 29;    const D_ETAC: usize = 30;
    const D_RPIN: usize = 31;    const D_RGEAR: usize = 32;
    const D_RCROWN: usize = 33;  const D_RWGEAR: usize = 34;
    const D_RWHEEL: usize = 35;
    const D_MUROLL: usize = 36;  const D_MUGROUND: usize = 37;
    const D_NLEFT: usize = 38;   const D_NRIGHT: usize = 39;
    const D_MASSTOT: usize = 40; const D_VREF: usize = 41;
    const D_FL_RL: usize = 42;   const D_FL_LL: usize = 43;
    const D_FL_EL: usize = 44;   const D_FL_HYL: usize = 45;
    const D_FL_HZL: usize = 46;  const D_JWINGL: usize = 47;
    const D_FL_RR: usize = 48;   const D_FL_LR: usize = 49;
    const D_FL_ER: usize = 50;   const D_FL_HYR: usize = 51;
    const D_FL_HZR: usize = 52;  const D_JWINGR: usize = 53;
    const D_SLIPABSMAX: usize = 54;   const D_FORCEPEAK: usize = 55;
    const D_IPEAK: usize = 56;        const D_KNOCK: usize = 57;
    const D_OMEGASTEADY: usize = 58;  const D_RATIOOBS: usize = 59;
    const D_STEADYT: usize = 60;      const D_TGRAV: usize = 61;
    const D_CONTACT1: usize = 62; const D_CONTACT2: usize = 63;
    const D_CONTACT3: usize = 64; const D_CONTACT4: usize = 65;
    const D_FORCEPEAK_TOOTH: usize = 66; const D_BACKLASH_OBS: usize = 67;
    const D_KNOCKRATE: usize = 68;
    const D_CDEMAND: usize = 69; const D_CSLIP: usize = 70;
    const D_TMAX: usize = 71;
    const D_SLIPABSMAX_STEADY: usize = 72;
    const D_BASE_COUNT: usize = 72; // 框架基线 72;steady 槽 = 73(尾部追加)

    let view = ExtView::new(&*ctx);
    let dt = if view.step() > 0.0 { view.step() } else { view.macro_step() };

    // ---- ABI 兼容(原样移植):基线读 72;steady 读槽仅在框架声明了(读数 73)才读 ----
    if view.read_count() < D_BASE_COUNT {
        mech_error(
            &mut *outcome,
            "UNDECLARED_READ",
            "mech.dyn/reads",
            "读槽不可用",
            "检查 73 读声明",
        );
        return ext::SIMSPACE_ERR_UNDECLARED_READ;
    }
    let has_steady_read = view.read_count() > D_SLIPABSMAX_STEADY;
    let has_steady_write = view.write_count() > DW_SLIPABSMAX_STEADY;
    let _ = has_steady_write;

    let mut v = [0.0f64; D_BASE_COUNT];
    for (i, slot) in v.iter_mut().enumerate() {
        match view.read_value(i, 0) {
            Ok(value) => *slot = value,
            Err(_) => {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_READ",
                    "mech.dyn/reads",
                    "读槽不可用",
                    "检查 73 读声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        }
    }
    let mut slip_abs_max_steady = 0.0f64;
    if has_steady_read {
        match view.read_value(D_SLIPABSMAX_STEADY, 0) {
            Ok(value) => slip_abs_max_steady = value,
            Err(_) => {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_READ",
                    "mech.dyn/steady",
                    "稳态窗滑移累加器读槽不可用",
                    "框架需声明该成员变量",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        }
    }

    // ---- 五个刚体:角度 / 角速度 / 转动惯量 ----
    let mut th = [v[D_THETA_A], v[D_THETA_B], v[D_THETA_C], v[D_THETA_E], v[D_THETA_W]];
    let mut om = [v[D_OMEGA_A], v[D_OMEGA_B], v[D_OMEGA_C], v[D_OMEGA_E], v[D_OMEGA_W]];
    let j = [v[D_JA], v[D_JB], v[D_JC], v[D_JE], v[D_JW]];
    let mut tau = [0.0f64; 5];

    let volt = v[D_VOLT];
    let kt = v[D_KT];
    let rw = v[D_RW];
    let gh = v[D_GEARHEAD];
    let j2 = 0.5 * v[D_JBACK];
    let r_w = v[D_RWHEEL];
    let mu_r = v[D_MUROLL];
    let mu_g = v[D_MUGROUND];
    let n_l = v[D_NLEFT];
    let n_r = v[D_NRIGHT];
    let n_tot = n_l + n_r;
    let m_tot = v[D_MASSTOT];
    let v_ref = v[D_VREF];

    // ---- P-G2 涌现预测累加器(读回上一拍;本拍更新后写回)----
    let mut slip_abs_max = v[D_SLIPABSMAX];
    let mut force_peak = v[D_FORCEPEAK];
    let mut i_peak = v[D_IPEAK];
    let mut knock_count = v[D_KNOCK];
    let mut omega_steady = v[D_OMEGASTEADY];
    let mut ratio_obs = v[D_RATIOOBS];
    let mut steady_t = v[D_STEADYT];
    let t_grav_peak = v[D_TGRAV];
    let mut force_peak_t = v[D_FORCEPEAK_TOOTH];
    let mut backlash_obs = v[D_BACKLASH_OBS];
    let cprev = [v[D_CONTACT1], v[D_CONTACT2], v[D_CONTACT3], v[D_CONTACT4]];
    let mut crown_demand = v[D_CDEMAND];
    let mut crown_slip = v[D_CSLIP];
    let crown_tmax = v[D_TMAX];

    // ---- 输入体检(与原型逐条同)----
    let finite_ok = th.iter().all(|x| x.is_finite()) && om.iter().all(|x| x.is_finite())
        && v[D_XBODY].is_finite() && v[D_VBODY].is_finite() && v[D_ENERGY].is_finite()
        && volt.is_finite() && kt.is_finite() && rw.is_finite() && gh.is_finite()
        && j.iter().all(|x| x.is_finite()) && v[D_JBACK].is_finite()
        && v[D_KSPUR].is_finite() && v[D_CSPUR].is_finite()
        && v[D_KCFRIC].is_finite() && v[D_CCFRIC].is_finite()
        && v[D_ETAS].is_finite() && v[D_ETAC].is_finite()
        && v[D_RPIN].is_finite() && v[D_RGEAR].is_finite()
        && v[D_RCROWN].is_finite() && v[D_RWGEAR].is_finite()
        && r_w.is_finite() && mu_r.is_finite() && mu_g.is_finite()
        && n_l.is_finite() && n_r.is_finite() && m_tot.is_finite() && v_ref.is_finite()
        && slip_abs_max.is_finite() && force_peak.is_finite() && i_peak.is_finite()
        && knock_count.is_finite() && omega_steady.is_finite() && ratio_obs.is_finite()
        && steady_t.is_finite() && t_grav_peak.is_finite()
        && cprev.iter().all(|x| x.is_finite())
        && crown_demand.is_finite() && crown_slip.is_finite() && crown_tmax.is_finite()
        && crown_tmax > 0.0 && crown_demand >= 0.0
        && rw > 0.0 && kt > 0.0 && gh > 0.0 && r_w > 0.0 && m_tot > 0.0 && v_ref > 0.0
        && v[D_JBACK] >= 0.0 && v[D_ETAS] > 0.0 && v[D_ETAC] > 0.0
        && v[D_KSPUR] >= 0.0 && v[D_KCFRIC] >= 0.0
        && slip_abs_max >= 0.0 && force_peak >= 0.0 && i_peak >= 0.0
        && force_peak_t >= 0.0 && backlash_obs >= 0.0
        && knock_count >= 0.0 && steady_t >= 0.0 && t_grav_peak >= 0.0
        && j.iter().all(|x| *x > 0.0);
    if !finite_ok {
        mech_error(
            &mut *outcome,
            "NON_FINITE_VALUE",
            "mech.dyn/reads",
            "输入不是有限数(或惯量/半径/μ 非正、载荷为负)",
            "检查驱动链参数",
        );
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }

    // ---- ① 电机(外购件:电气特性 + 内置减速箱)----
    let omega_rotor = om[0] / gh;
    let current = (volt - kt * omega_rotor) / rw;
    let torque_motor = kt * current;
    tau[0] += torque_motor;

    // ---- ② 四杆(曲柄-连杆-翼):左右反相 180°;翼的惯性反力矩 ----
    let mut wtheta = [0.0f64; 2];
    let mut womega = [0.0f64; 2];
    let mut wmu = [180.0f64; 2];
    let mut treact_side = [0.0f64; 2];
    let (eps, eps2) = (1e-6f64, 1e-4f64);
    for sd in 0..2usize {
        let fr = if sd == 0 { v[D_FL_RL] } else { v[D_FL_RR] };
        let fl = if sd == 0 { v[D_FL_LL] } else { v[D_FL_LR] };
        let fe = if sd == 0 { v[D_FL_EL] } else { v[D_FL_ER] };
        let fhy = if sd == 0 { v[D_FL_HYL] } else { v[D_FL_HYR] };
        let fhz = if sd == 0 { v[D_FL_HZL] } else { v[D_FL_HZR] };
        let jw = if sd == 0 { v[D_JWINGL] } else { v[D_JWINGR] };
        let thc = if sd == 0 { th[3] } else { th[3] + std::f64::consts::PI };
        if !fr.is_finite() || !fl.is_finite() || !fe.is_finite() || !fhy.is_finite()
            || !fhz.is_finite() || !jw.is_finite() || fr <= 0.0 || fl <= 0.0
            || fe <= 0.0 || jw < 0.0
        {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "mech.dyn/fourbar",
                "四杆参数不是有限数(或 r/L/e 非正)",
                "检查四杆几何",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        let mut bad = false;
        let mut phi = 0.0f64;
        let mut phi0 = 0.0f64;
        let mut phi_p = 0.0f64;
        let mut phi_m = 0.0f64;
        if fourbar_phi(thc, fr, fl, fe, fhy, fhz).is_none()
            || fourbar_phi(0.0, fr, fl, fe, fhy, fhz).is_none()
        {
            bad = true;
        }
        if !bad {
            phi = fourbar_phi(thc, fr, fl, fe, fhy, fhz).unwrap();
            phi0 = fourbar_phi(0.0, fr, fl, fe, fhy, fhz).unwrap();
            if fourbar_phi(thc + eps, fr, fl, fe, fhy, fhz).is_none()
                || fourbar_phi(thc - eps, fr, fl, fe, fhy, fhz).is_none()
            {
                bad = true;
            }
        }
        if !bad {
            phi_p = fourbar_phi(thc + eps, fr, fl, fe, fhy, fhz).unwrap();
            phi_m = fourbar_phi(thc - eps, fr, fl, fe, fhy, fhz).unwrap();
            let mut beta = phi - phi0;
            if beta > std::f64::consts::PI { beta -= 2.0 * std::f64::consts::PI; }
            if beta < -std::f64::consts::PI { beta += 2.0 * std::f64::consts::PI; }
            let dbeta = (phi_p - phi_m) / (2.0 * eps);
            let mut d2beta = 0.0f64;
            let p2 = fourbar_phi(thc + eps2, fr, fl, fe, fhy, fhz);
            let m2 = fourbar_phi(thc - eps2, fr, fl, fe, fhy, fhz);
            if let (Some(p2v), Some(m2v)) = (p2, m2) {
                let mut b_p = p2v - phi0;
                let mut b_m = m2v - phi0;
                if b_p > std::f64::consts::PI { b_p -= 2.0 * std::f64::consts::PI; }
                if b_p < -std::f64::consts::PI { b_p += 2.0 * std::f64::consts::PI; }
                if b_m > std::f64::consts::PI { b_m -= 2.0 * std::f64::consts::PI; }
                if b_m < -std::f64::consts::PI { b_m += 2.0 * std::f64::consts::PI; }
                d2beta = (b_p - 2.0 * beta + b_m) / (eps2 * eps2);
            }
            let beta_ddot = d2beta * om[3] * om[3];
            let mut tr = -jw * beta_ddot * dbeta;
            // P-G2 §5.4:重力力矩项 T_grav = ±T_peak·sin(β)(左右反相;∝ 翼质量)
            tr += if sd == 0 { -1.0 } else { 1.0 } * t_grav_peak * beta.sin();
            let px = fr * thc.cos();
            let pz = fr * thc.sin();
            let qx = fhy + fe * phi.cos();
            let qz = fhz + fe * phi.sin();
            let (v1x, v1z) = (px - qx, pz - qz);
            let (v2x, v2z) = (fhy - qx, fhz - qz);
            let (n1, n2) = ((v1x * v1x + v1z * v1z).sqrt(), (v2x * v2x + v2z * v2z).sqrt());
            if n1 > 0.0 && n2 > 0.0 {
                let mut c = (v1x * v2x + v1z * v2z) / (n1 * n2);
                if c > 1.0 { c = 1.0; }
                if c < -1.0 { c = -1.0; }
                wmu[sd] = c.acos() * 180.0 / std::f64::consts::PI;
            }
            wtheta[sd] = beta;
            womega[sd] = dbeta * om[3];
            treact_side[sd] = tr;
            tau[3] += tr; // 翼的惯性反力矩作用在 E 轴(曲柄轴)
        }
    }
    let _ = wmu;

    // ---- ③ 四个柔性啮合(rack 坐标、单边带隙)----
    let up = [0usize, 1, 2, 3];
    let dn = [1usize, 2, 3, 4];
    let mut ru = [0.0f64; 4];
    let mut rd = [0.0f64; 4];
    let mut kk = [0.0f64; 4];
    let mut cc = [0.0f64; 4];
    let mut ee = [0.0f64; 4];
    for i in 0..3 {
        ru[i] = v[D_RPIN];
        rd[i] = v[D_RGEAR];
        kk[i] = v[D_KSPUR];
        cc[i] = v[D_CSPUR];
        ee[i] = v[D_ETAS];
    }
    ru[3] = v[D_RCROWN];
    rd[3] = v[D_RWGEAR];
    kk[3] = v[D_KCFRIC];
    cc[3] = v[D_CCFRIC];
    ee[3] = v[D_ETAC];

    let mut gapv = [0.0f64; 4];
    let mut tauv = [0.0f64; 4];
    let mut uuv = [0.0f64; 4];
    let mut load_motor = 0.0f64;
    for i in 0..4usize {
        let a = up[i];
        let b = dn[i];
        let u = th[a] * ru[i] - th[b] * rd[i];
        let ud = om[a] * ru[i] - om[b] * rd[i];
        uuv[i] = u;
        let mut delta = u;
        let mut f = 0.0f64;
        // 齿条等效逆质量:K = r₁²/J₁ + η·r₂²/J₂(下游侧带效率)
        let big_k = ru[i] * ru[i] / j[a] + ee[i] * rd[i] * rd[i] / j[b];
        if u > j2 || u < -j2 {
            delta = if u > 0.0 { u - j2 } else { u + j2 };
            // ★ 隐式(后向欧拉)接触求解:接触模态无条件稳定(P-G1b)
            let num = kk[i] * delta + (kk[i] * dt + cc[i]) * ud;
            let den = 1.0 + dt * big_k * (kk[i] * dt + cc[i]);
            f = num / den;
            if f * delta < 0.0 { f = 0.0; } // 单边:只能推不能拉
        }
        let f_raw = f;
        if i == 3 {
            // P-G6b 冠级容量钳位(销-槽承载;保持符号)
            let f_cap = crown_tmax / rd[3];
            if f.abs() > f_cap {
                f = if f > 0.0 { f_cap } else { -f_cap };
            }
            let demand = f_raw.abs() * rd[3];
            if demand > crown_demand {
                crown_demand = demand;
            }
        }
        gapv[i] = delta;
        tauv[i] = f;
        tau[a] -= f * ru[i];
        tau[b] += f * rd[i] * ee[i];
        if i == 0 {
            load_motor = f * ru[i];
        }
    }

    // ---- ④ 轮地(正则化库仑摩擦)+ 滚动阻力 ----
    let v_wheel = om[4] * r_w;
    let v_body = v[D_VBODY];
    let v_slip = v_wheel - v_body;
    let f_ground = -mu_g * n_tot * (v_slip / v_ref).tanh();
    let t_roll = -mu_r * n_tot * r_w * if om[4] >= 0.0 { 1.0 } else { -1.0 };
    tau[4] += f_ground * r_w + t_roll;

    // ---- ⑤ 积分(半隐式:先 ω 后 θ)----
    for i in 0..5usize {
        om[i] += (tau[i] / j[i]) * dt;
        th[i] += om[i] * dt;
    }
    let a_body = -f_ground / m_tot;
    let v_body_new = v_body + a_body * dt;
    let x_body_new = v[D_XBODY] + v_body_new * dt;

    // ---- ⑥ 电气量 ----
    let power = volt * current;
    let energy_new = v[D_ENERGY] + power * dt;

    // ---- ⑦ 观测量 ----
    let v_wheel_new = om[4] * r_w;
    let v_slip_new = v_wheel_new - v_body_new;
    let mut denom = v_wheel_new.abs();
    if v_body_new.abs() > denom { denom = v_body_new.abs(); }
    if denom < 1e-9 { denom = 1e-9; }
    let slip = v_slip_new / denom;
    let traction = mu_g * n_tot;
    let crank_l = th[3];
    let crank_r = th[3] + std::f64::consts::PI;

    // ---- ⑧ P-G2 涌现预测累加器 ----
    if slip.abs() > slip_abs_max {
        slip_abs_max = slip.abs();
    }
    // P-G10d:稳态窗(t ≥ 2 s)|slip| 运行最大(全程值保留并继续发布,诚实上报)
    if has_steady_read && view.time() >= 2.0 && slip.abs() > slip_abs_max_steady {
        slip_abs_max_steady = slip.abs();
    }
    let mut cnow = [0.0f64; 4];
    for i in 0..4usize {
        if tauv[i].abs() > force_peak { force_peak = tauv[i].abs(); }
        // 三级正齿啮合的接触力峰值 = 齿根弯曲载荷;冠级(摩擦)单列
        if i < 3 && tauv[i].abs() > force_peak_t { force_peak_t = tauv[i].abs(); }
        cnow[i] = if uuv[i].abs() > j2 { 1.0 } else { 0.0 };
        // 观测背隙:脱开态 |u| 最大 ×2(从接触动力学反解)
        if cnow[i] < 0.5 {
            let ob = 2.0 * gapv[i].abs();
            if ob > backlash_obs { backlash_obs = ob; }
        }
        if cnow[i] > 0.5 && cprev[i] < 0.5 {
            knock_count += 1.0;
        }
    }
    let knock_rate = if view.time() > 1e-9 { knock_count / view.time() } else { 0.0 };
    // 电机电流峰值:稳态窗(t ≥ 2 s;起步堵转电流是定义性伪值 ⇒ 剔出判定窗)
    if view.time() >= 2.0 && current.abs() > i_peak {
        i_peak = current.abs();
    }
    if view.time() >= 2.0 {
        let w = dt;
        let t_new = steady_t + w;
        let w_e = om[3];
        // 观测减速比 = ω_A/ω_E(与判据阈值同口径)
        let ratio = if om[3].abs() > 1e-9 { om[0] / om[3] } else { ratio_obs };
        omega_steady += (w_e - omega_steady) * (w / t_new);
        ratio_obs += (ratio - ratio_obs) * (w / t_new);
        // P-G6b 冠级轮速比亏欠(带符号;理想 = ω_E·ru[3]/rd[3])
        let w_ideal = om[3] * ru[3] / rd[3];
        let cdef = if w_ideal.abs() > 1e-9 { (w_ideal - om[4]) / w_ideal } else { 0.0 };
        crown_slip += (cdef - crown_slip) * (w / t_new);
        steady_t = t_new;
    }

    // ---- 出口体检 ----
    let out_ok = th.iter().all(|x| x.is_finite()) && om.iter().all(|x| x.is_finite())
        && x_body_new.is_finite() && v_body_new.is_finite() && energy_new.is_finite()
        && current.is_finite() && torque_motor.is_finite() && power.is_finite()
        && slip.is_finite() && gapv.iter().all(|x| x.is_finite())
        && tauv.iter().all(|x| x.is_finite()) && load_motor.is_finite()
        && crank_l.is_finite() && crank_r.is_finite()
        && wtheta.iter().all(|x| x.is_finite()) && womega.iter().all(|x| x.is_finite())
        && treact_side.iter().all(|x| x.is_finite())
        && [slip_abs_max, force_peak, i_peak, knock_count, knock_rate,
            force_peak_t, backlash_obs, omega_steady, ratio_obs, steady_t,
            crown_demand, crown_slip, slip_abs_max_steady].iter().all(|x| x.is_finite());
    if !out_ok {
        mech_error(
            &mut *outcome,
            "NON_FINITE_VALUE",
            "mech.dyn/integration",
            "积分出非有限数",
            "检查步长与参数量级",
        );
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }

    // ---- 57 写槽(ABI 兼容原样:基线 56 + steady 尾槽按框架声明与否)----
    let outs: [(usize, f64); 56] = [
        (0, th[0]), (1, om[0]), (2, th[1]), (3, om[1]), (4, th[2]), (5, om[2]),
        (6, th[3]), (7, om[3]), (8, th[4]), (9, om[4]),
        (10, x_body_new), (11, v_body_new), (12, energy_new),
        (13, current), (14, torque_motor), (15, power),
        (16, crank_l), (17, crank_r), (18, slip),
        (19, n_l), (20, n_r), (21, f_ground), (22, traction),
        (23, gapv[0]), (24, gapv[1]), (25, gapv[2]), (26, gapv[3]),
        (27, tauv[0]), (28, tauv[1]), (29, tauv[2]), (30, tauv[3]),
        (31, load_motor),
        (32, wtheta[0]), (33, womega[0]), (34, treact_side[0]), (35, wmu[0]),
        (36, wtheta[1]), (37, womega[1]), (38, treact_side[1]), (39, wmu[1]),
        (40, slip_abs_max), (41, force_peak), (42, i_peak), (43, knock_count),
        (44, omega_steady), (45, ratio_obs), (46, steady_t),
        (47, cnow[0]), (48, cnow[1]), (49, cnow[2]), (50, cnow[3]),
        (51, force_peak_t), (52, backlash_obs), (53, knock_rate),
        (54, crown_demand), (55, crown_slip),
    ];
    for (slot, value) in outs.iter() {
        if view.write_value(*slot, 0, *value).is_err() {
            mech_error(
                &mut *outcome,
                "UNDECLARED_WRITE",
                "mech.dyn/writes",
                "写槽不可用",
                "检查 57 写声明",
            );
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    // P-G10d steady 写槽(框架声明后才写;未声明跳过 ⇒ 与现框架逐位一致)
    if has_steady_write {
        if view.write_value(DW_SLIPABSMAX_STEADY, 0, slip_abs_max_steady).is_err() {
            mech_error(
                &mut *outcome,
                "UNDECLARED_WRITE",
                "mech.dyn/writes",
                "稳态窗滑移累加器写槽不可用",
                "框架需声明该成员变量",
            );
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    ext::SIMSPACE_OK
}

/// `mech.check_le@1.0` —— 判据:value ≤ threshold(原型 mech_ext.c:753;witness 带 sense=−1)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_check_le(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let value = match view.read_value(0, 0) { Ok(v) => v, Err(c) => return c };
    let threshold = match view.read_value(1, 0) { Ok(v) => v, Err(c) => return c };
    if !value.is_finite() || !threshold.is_finite() {
        mech_error(&mut *outcome, "NON_FINITE_VALUE", "mech.check_le/reads", "非有限数", "检查读槽");
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if value <= threshold { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&view.read_ref(0).0),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(threshold - value),
                "sense" => Json::from_f64(-1.0),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `mech.check_ge@1.0` —— 判据:value ≥ threshold(原型 mech_ext.c:769;witness 带 sense=+1)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_check_ge(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let value = match view.read_value(0, 0) { Ok(v) => v, Err(c) => return c };
    let threshold = match view.read_value(1, 0) { Ok(v) => v, Err(c) => return c };
    if !value.is_finite() || !threshold.is_finite() {
        mech_error(&mut *outcome, "NON_FINITE_VALUE", "mech.check_ge/reads", "非有限数", "检查读槽");
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if value >= threshold { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&view.read_ref(0).0),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(value - threshold),
                "sense" => Json::from_f64(1.0),
            },
        },
    );
    ext::SIMSPACE_OK
}

/// `mech.check_eq@1.0` —— 判据:|value − threshold| ≤ 1%·|threshold| + 1e-9
/// (原型 mech_ext.c:785;witness 带 tolerance)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_mech_check_eq(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let value = match view.read_value(0, 0) { Ok(v) => v, Err(c) => return c };
    let threshold = match view.read_value(1, 0) { Ok(v) => v, Err(c) => return c };
    if !value.is_finite() || !threshold.is_finite() {
        mech_error(&mut *outcome, "NON_FINITE_VALUE", "mech.check_eq/reads", "非有限数", "检查读槽");
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    let tol = threshold.abs() * 0.01 + 1e-9;
    let diff = value - threshold;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if diff.abs() <= tol { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&view.read_ref(0).0),
                "value" => Json::from_f64(value),
                "threshold" => Json::from_f64(threshold),
                "margin" => Json::from_f64(tol - diff.abs()),
                "tolerance" => Json::from_f64(tol),
            },
        },
    );
    ext::SIMSPACE_OK
}

// ===========================================================================
// ★ E1 · rc-plane 入列:aero 面族提升(2026-12-28;C ABI 零改动)
//    原型:rc-plane/ext/aero_ext.c。别名注册(aero.rudder = surface 同实现、
//    aero.rudder_peak = surface_peak 同实现、aero.check_le/ge/eq = mech.check_le/ge/eq
//    同函数指针)⇒ 登记面可见共用实现,不复制逻辑。
// ===========================================================================

/// `aero.surface@1.0` —— 舵面 1 自由度动力学 → 舵机负载
/// (原型 aero_ext.c:187;读 9 写 3;伺服=位置弹簧,气动/铰链摩擦为阻力)。
/// 数学:α = [k·(cmd−θ) − c·ω − cm·θ − fric]/J;半隐式积分(先 ω 后 θ);
///   舵机负载 = |cm·θ|/摇臂比 + 摩擦。手算核对(用例 aero-surface-servo):
///   θ=0.1、cmd=0.3、k=0.5、c=0.02、cm=0.02、fric=0.005、J=1e-4、ratio=2、dt=0.1
///   ⇒ α = (0.5·0.2 − 0 − 0.002 − 0.005)/1e-4 = 930;ω₁=93;θ₁=0.1+93×0.1=9.4;
///   load = |0.002|/2 + 0.005 = 0.006。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aero_surface(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    const S_THETA: usize = 0;
    const S_OMEGA: usize = 1;
    const S_CMD: usize = 2;
    const S_J: usize = 3;
    const S_K: usize = 4;
    const S_C: usize = 5;
    const S_CM: usize = 6;
    const S_FRIC: usize = 7;
    const S_RATIO: usize = 8;
    let view = ExtView::new(&*ctx);
    for target in 0..view.target_count() {
        let mut v = [0.0f64; 9];
        for (i, slot) in v.iter_mut().enumerate() {
            match view.read_value(i, target) {
                Ok(value) => *slot = value,
                Err(_) => {
                    mech_error(
                        &mut *outcome,
                        "UNDECLARED_READ",
                        "aero.surface/reads",
                        "读槽不可用",
                        "检查舵面读槽声明",
                    );
                    return ext::SIMSPACE_ERR_UNDECLARED_READ;
                }
            }
        }
        let (theta, omega, cmd, j, k_servo, c_damp, cm, fric, ratio) =
            (v[S_THETA], v[S_OMEGA], v[S_CMD], v[S_J], v[S_K], v[S_C], v[S_CM], v[S_FRIC], v[S_RATIO]);
        if ![theta, omega, cmd, j, k_servo, c_damp, cm, fric, ratio].iter().all(|x| x.is_finite())
            || j <= 0.0 || ratio <= 0.0
        {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "aero.surface/reads",
                "输入不是有限数(或 J/力臂比 非正)",
                "检查舵面参数",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        let m_aero = cm * theta;
        let alpha = (k_servo * (cmd - theta) - c_damp * omega - m_aero - fric) / j;
        let omega_new = omega + alpha * dt_of(&view);
        let theta_new = theta + omega_new * dt_of(&view);
        let load = m_aero.abs() / ratio + fric;
        if !theta_new.is_finite() || !omega_new.is_finite() || !load.is_finite() {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "aero.surface/integration",
                "积分出非有限数",
                "检查步长与刚度量级",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        for (slot, value) in [(0usize, theta_new), (1, omega_new), (2, load)] {
            if view.write_value(slot, target, value).is_err() {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_WRITE",
                    "aero.surface/writes",
                    "写槽不可用",
                    "检查写槽声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    ext::SIMSPACE_OK
}

fn dt_of(view: &ExtView<'_>) -> f64 {
    let s = view.step();
    if s > 0.0 { s } else { view.macro_step() }
}

/// `aero.surface_peak@1.0` —— 舵机负载的**轨迹峰值**(原型 aero_ext.c:262;读 2 写 1;
/// next = max(load, peak) —— 动态判据看最坏值)。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aero_surface_peak(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for target in 0..view.target_count() {
        let load = match view.read_value(0, target) {
            Ok(v) => v,
            Err(_) => {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_READ",
                    "aero.surface_peak/reads",
                    "读槽不可用",
                    "检查负载/峰值声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        };
        let peak = match view.read_value(1, target) {
            Ok(v) => v,
            Err(_) => {
                mech_error(
                    &mut *outcome,
                    "UNDECLARED_READ",
                    "aero.surface_peak/reads",
                    "读槽不可用",
                    "检查负载/峰值声明",
                );
                return ext::SIMSPACE_ERR_UNDECLARED_READ;
            }
        };
        let next = if load > peak { load } else { peak };
        if !next.is_finite() {
            mech_error(
                &mut *outcome,
                "NON_FINITE_VALUE",
                "aero.surface_peak/peak",
                "峰值非有限数",
                "检查负载轨迹",
            );
            return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
        }
        if view.write_value(0, target, next).is_err() {
            mech_error(
                &mut *outcome,
                "UNDECLARED_WRITE",
                "aero.surface_peak/writes",
                "写槽不可用",
                "检查写槽声明",
            );
            return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
        }
    }
    ext::SIMSPACE_OK
}

/// `aero.check_servo@1.0` —— 舵机负载判据:载荷×安全系数 ≤ 额定
/// (原型 aero_ext.c:467 附近;读 3;witness 带 safety_factor)。
/// 手算核对(用例 aero-servo-negative):load=0.02、rated=0.015、SF=2
///   ⇒ need=0.04 > rated ⇒ **不成立**(负控),margin=−0.025。
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_aero_check_servo(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    let load = match view.read_value(0, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let rated = match view.read_value(1, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let sf = match view.read_value(2, 0) {
        Ok(v) => v,
        Err(code) => return code,
    };
    if !load.is_finite() || !rated.is_finite() || !sf.is_finite() {
        mech_error(
            &mut *outcome,
            "NON_FINITE_VALUE",
            "aero.check_servo/reads",
            "非有限数",
            "检查负载/额定/安全系数",
        );
        return ext::SIMSPACE_ERR_NON_FINITE_VALUE;
    }
    let need = load * sf;
    let margin = rated - need;
    set_result(
        &mut *outcome,
        &jobj! {
            "conclusion" => Json::from_str(if rated >= need { "成立" } else { "不成立" }),
            "witness" => jobj! {
                "quantity" => Json::from_str(&view.read_ref(0).0),
                "value" => Json::from_f64(load),
                "threshold" => Json::from_f64(need),
                "margin" => Json::from_f64(margin),
                "safety_factor" => Json::from_f64(sf),
            },
        },
    );
    ext::SIMSPACE_OK
}
