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
        ("conf.bad_result", "1.0", ext::SIMSPACE_CALL_FUNCTION, simspace_fx_bad_result),
        ("conf.crash_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_crash_criterion),
        ("conf.bad_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_bad_criterion),
        ("conf.no_witness", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_no_witness),
        ("conf.witness_outside", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_witness_outside),
        ("conf.foreign_criterion", "1.0", ext::SIMSPACE_CALL_CRITERION, simspace_fx_foreign_criterion),
        ("conf.unresolved_contact", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_unresolved_contact),
        ("conf.pair_contact", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_pair_contact),
        ("conf.bad_contact_result", "1.0", ext::SIMSPACE_CALL_CONTACT, simspace_fx_bad_contact_result),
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
