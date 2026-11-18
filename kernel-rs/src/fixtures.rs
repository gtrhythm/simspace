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
        ("le.abs_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, crate::le_v1::simspace_fx_le_abs_criterion),
    ];
    for (id, version, kind, func) in entries {
        registry.register(Registration {
            id: id.to_string(),
            version: version.to_string(),
            kind,
            func,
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
