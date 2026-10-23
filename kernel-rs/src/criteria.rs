//! 判定求值(A-9):逐作用对象 · 三态 · **恰好四槽**。
//!
//! 与 Python 参考实现([`../../kernel/criteria.py`](../../kernel/criteria.py))**逐条对应**。
//!
//! 规则:
//! 1. **一次判定 = 一个作用对象 ⇒ 一条记录**;作用对象标识由**外部给定**且稳定(A20);
//! 2. 判据**内部不得把多个对象压成一个数** —— 机制上做不到(视图绑在它正在判定的那一个对象上);
//! 3. 结论三态:成立 / 不成立 / **判不了**;
//! 4. 见证点:时刻 · 作用对象标识 · 量值 · 阈值 · 裕度(含是否触顶);
//! 5. 依赖:定义 · 参数 · 扩展身份 · **实际读到的窗口**;
//! 6. 未覆盖:固定边界声明 + 未求值判据 + 未满足步长请求 + 未解析接触事件;
//! 7. **不聚合、不抽样**。

use crate::definitions::{CriterionDecl, Mode, OwnerKey, QuantityKey, Space};
use crate::errors::{definition_error, Result, StructuredError};
use crate::ext::{self, Registry};
use crate::json::Json;
use crate::jobj;
use crate::records::{
    make_dependency, make_uncovered, make_witness, JudgementRecord, CONC_HELD, CONC_NOT_HELD,
    CONC_UNKNOWN,
};
use crate::state::StateStore;
use crate::units;

/// 按判据声明的聚合方式求一个值。**聚合只在窗口内做,不在对象间做。**
pub fn aggregate(values: &[Json], agg: &str, params: &Json) -> Result<Json> {
    let numbers: Vec<f64> = values
        .iter()
        .map(|value| value.as_f64())
        .collect::<Option<Vec<f64>>>()
        .ok_or_else(|| definition_error("BAD_VALUE", "criterion", "窗口里的值不是数值"))?;
    if numbers.is_empty() {
        return Err(definition_error("EMPTY_WINDOW", "criterion", "窗口内没有数据"));
    }
    match agg {
        "max" => Ok(Json::from_f64(
            numbers.iter().copied().fold(f64::NEG_INFINITY, f64::max),
        )),
        "min" => Ok(Json::from_f64(
            numbers.iter().copied().fold(f64::INFINITY, f64::min),
        )),
        "last" => Ok(Json::from_f64(numbers[numbers.len() - 1])),
        "mean" => Ok(Json::from_f64(numbers.iter().sum::<f64>() / numbers.len() as f64)),
        "percentile" => {
            let p = params
                .get("percentile")
                .and_then(|v| v.as_f64())
                .unwrap_or(95.0);
            let mut ordered = numbers.clone();
            ordered.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
            if ordered.len() == 1 {
                return Ok(Json::from_f64(ordered[0]));
            }
            let rank = (ordered.len() - 1) as f64 * (p / 100.0);
            let low = rank.floor() as usize;
            let high = std::cmp::min(low + 1, ordered.len() - 1);
            let frac = rank - low as f64;
            Ok(Json::from_f64(
                ordered[low] * (1.0 - frac) + ordered[high] * frac,
            ))
        }
        other => Err(definition_error(
            "BAD_AGG",
            "criterion",
            format!("未知的聚合方式:{}", other),
        )),
    }
}

/// 窗口内的条目。
fn window_entries(
    history: &[(f64, Json)],
    window: &crate::definitions::Window,
) -> Result<Vec<(f64, Json)>> {
    match window.kind.as_str() {
        "final" => Ok(history.last().cloned().into_iter().collect()),
        "full" => Ok(history.to_vec()),
        "interval" => {
            let lo = window.start.unwrap_or(f64::NEG_INFINITY);
            let hi = window.end.unwrap_or(f64::INFINITY);
            Ok(history
                .iter()
                .filter(|(t, _)| *t >= lo && *t <= hi)
                .cloned()
                .collect())
        }
        other => Err(definition_error(
            "BAD_WINDOW",
            "criterion",
            format!("未知的窗口:{}", other),
        )),
    }
}

/// 把阈值换算到**判据主读集的单位** —— 判据拿到的是同单位的数。
pub fn effective_params(space: &Space, criterion: &CriterionDecl) -> Json {
    let mut params = criterion.params.clone();
    let threshold = match criterion.params.get("threshold") {
        Some(value) if matches!(value, Json::Obj(_)) => value.clone(),
        _ => return params,
    };
    let mut primary = None;
    for qkey in &criterion.reads {
        if let Some(dim) = space.dimension_of(qkey) {
            primary = Some(dim.clone());
            break;
        }
    }
    let primary = match primary {
        Some(dim) => dim,
        None => return params,
    };
    let dim_text = match threshold.get("dim").and_then(|v| v.as_str()) {
        Some(text) => text.to_string(),
        None => return params,
    };
    let threshold_dim = match units::parse_dimension(Some(&dim_text)) {
        Ok(Some(dim)) => dim,
        _ => return params,
    };
    if !threshold_dim.compatible_with(&primary) {
        return params;
    }
    let value = match threshold.get("value").and_then(|v| v.as_f64()) {
        Some(value) => value,
        None => return params,
    };
    let converted = match threshold_dim.convert(value, &primary) {
        Ok(value) => value,
        Err(_) => return params,
    };
    let mut new_threshold = threshold.clone();
    new_threshold.set("value", Json::from_f64(converted));
    new_threshold.set("dim", Json::from_str(primary.text()));
    params.set("threshold", new_threshold);
    params
}

/// 一次判定的产出:记录 + (可选的)结构化错误。
pub struct CriterionOutcome {
    pub record: JudgementRecord,
    pub error: Option<StructuredError>,
}

/// 对一个作用对象求值一次 ⇒ 一条判定记录。
#[allow(clippy::too_many_arguments)]
pub fn evaluate_criterion(
    space: &Space,
    registry: &Registry,
    criterion: &CriterionDecl,
    owner: &OwnerKey,
    target_id: &str,
    state: &StateStore,
    time_now: f64,
    extra: &Extra,
) -> CriterionOutcome {
    let mut values: Vec<(QuantityKey, Json)> = Vec::new();
    let mut series: Vec<(QuantityKey, Vec<(f64, Json)>)> = Vec::new();
    let mut entries: Vec<(f64, Json)> = Vec::new();

    for qkey in &criterion.reads {
        if qkey.mode == Mode::Member && owner.mode == Mode::Pair {
            return unknown_outcome(
                criterion,
                target_id,
                time_now,
                extra,
                "读集与作用对象类别不符",
                definition_error(
                    "READ_MODE_MISMATCH",
                    &format!("criteria/{}", criterion.id),
                    format!(
                        "判据读的是成员级量 {},作用对象却是成员对",
                        space.quantity_text(qkey)
                    ),
                )
                .with_suggestion("判据的读集按 (量名, 归属模式) 声明;要判成员对就读成员对级的量"),
            );
        }
        if qkey.mode == Mode::Pair && owner.mode == Mode::Member {
            return unknown_outcome(
                criterion,
                target_id,
                time_now,
                extra,
                "读集与作用对象类别不符",
                definition_error(
                    "READ_MODE_MISMATCH",
                    &format!("criteria/{}", criterion.id),
                    format!(
                        "判据读的是成员对级量 {},作用对象却是成员",
                        space.quantity_text(qkey)
                    ),
                ),
            );
        }
        let history = state.history(space, qkey, owner);
        let history_json: Vec<(f64, Json)> = history
            .into_iter()
            .map(|(t, value)| (t, value.to_json()))
            .collect();
        let window_entries = match window_entries(&history_json, &criterion.window) {
            Ok(entries) => entries,
            Err(err) => {
                return unknown_outcome(
                    criterion,
                    target_id,
                    time_now,
                    extra,
                    "窗口内没有数据",
                    err,
                )
            }
        };
        if window_entries.is_empty() {
            return unknown_outcome(
                criterion,
                target_id,
                time_now,
                extra,
                "窗口内没有数据",
                definition_error(
                    "EMPTY_WINDOW",
                    &format!("criteria/{}", criterion.id),
                    format!(
                        "判据的窗口 {} 内没有 {} 的数据",
                        criterion.window.kind,
                        space.quantity_text(qkey)
                    ),
                ),
            );
        }
        let raw: Vec<Json> = window_entries.iter().map(|(_, v)| v.clone()).collect();
        let aggregated = match aggregate(&raw, &criterion.agg, &criterion.params) {
            Ok(value) => value,
            Err(err) => {
                return unknown_outcome(
                    criterion,
                    target_id,
                    time_now,
                    extra,
                    "窗口内没有数据",
                    err,
                )
            }
        };
        values.push((*qkey, aggregated));
        series.push((*qkey, window_entries.clone()));
        entries.extend(window_entries);
    }

    let witness_time = entries
        .last()
        .map(|(t, _)| *t)
        .unwrap_or(time_now);

    // 能力式供给:视图绑在**这一个**作用对象上 ⇒ 一次调用只给这一个目标
    let params = effective_params(space, criterion);
    let registration = match registry.get(&criterion.r#impl.id, &criterion.r#impl.version) {
        Some(registration) => registration.clone(),
        None => {
            return unknown_outcome(
                criterion,
                target_id,
                witness_time,
                extra,
                "判据执行失败",
                definition_error(
                    "EXTENSION_NOT_REGISTERED",
                    &format!("extension/{}", criterion.r#impl.id),
                    format!("扩展 {}@{} 没有注册", criterion.r#impl.id, criterion.r#impl.version),
                ),
            )
        }
    };

    let read_slots: Vec<ext::SlotData> = values
        .iter()
        .map(|(_, value)| match value {
            Json::Str(text) => ext::SlotData::text(vec![text.clone()]),
            other => ext::SlotData::Num(vec![other.as_f64().unwrap_or(0.0)]),
        })
        .collect();

    let members = members_of(space, owner);
    let (member_a, member_b) = if members.len() >= 2 {
        (
            crate::runtime::cstring(&members[0]),
            crate::runtime::cstring(&members[1]),
        )
    } else {
        (
            crate::runtime::cstring(members.first().map(|s| s.as_str()).unwrap_or("")),
            std::ffi::CString::default(),
        )
    };
    let input = ext::CallInput {
        kind: ext::SIMSPACE_CALL_CRITERION,
        time: witness_time,
        step: 0.0,
        macro_step: 0.0,
        target_ids: vec![crate::runtime::cstring(target_id)],
        member_a: vec![member_a],
        member_b: vec![member_b],
        target_kinds: vec![owner.mode],
        reads: criterion
            .reads
            .iter()
            .map(|qkey| {
                (
                    space.names.get(qkey.name).to_string(),
                    qkey.mode.as_str().to_string(),
                )
            })
            .collect(),
        writes: Vec::new(),
        read_slots,
        write_slots: Vec::new(),
        params: Some(crate::json::to_string(&params)),
    };
    let mut call = ext::PreparedCall::from_input(input);
    let result = ext::invoke(&registration, &mut call);
    if result.status != ext::SIMSPACE_OK {
        let err = crate::loader::extension_status_error(
            result.status,
            &format!("criteria/{}", criterion.id),
            result.message.as_deref(),
            result.error.as_ref(),
        );
        let brief = result
            .message
            .clone()
            .unwrap_or_else(|| err.reason.clone());
        return unknown_outcome(
            criterion,
            target_id,
            witness_time,
            extra,
            &format!("判据执行失败:{}", brief),
            err,
        );
    }
    let raw = match result.result {
        Some(value) => value,
        None => {
            let err = definition_error(
                "BAD_EXTENSION_RESULT",
                &format!("criteria/{}", criterion.id),
                "判据返回值必须是对象",
            );
            return unknown_outcome(
                criterion,
                target_id,
                witness_time,
                extra,
                "判据执行失败",
                err,
            );
        }
    };

    let conclusion = raw.get("conclusion").and_then(|v| v.as_str()).unwrap_or("");
    if ![
        CONC_HELD,
        CONC_NOT_HELD,
        CONC_UNKNOWN,
    ]
    .contains(&conclusion)
    {
        let err = definition_error(
            "BAD_CRITERION_RESULT",
            &format!("criteria/{}", criterion.id),
            format!(
                "判据返回的结论不合法:{}",
                units::py_repr_str(conclusion)
            ),
        )
        .with_detail(crate::jobj! {
            "allowed" => Json::Arr(vec![
                Json::from_str(CONC_HELD), Json::from_str(CONC_NOT_HELD), Json::from_str(CONC_UNKNOWN),
            ]),
        });
        return unknown_outcome(
            criterion,
            target_id,
            witness_time,
            extra,
            "判据返回的结论不合法",
            err,
        );
    }

    let witness_raw = match raw.get("witness") {
        Some(value) if matches!(value, Json::Obj(_)) => value.clone(),
        _ => {
            let err = definition_error(
                "MISSING_WITNESS",
                &format!("criteria/{}", criterion.id),
                "判据没有给出见证点(结论必须带证据)",
            );
            return unknown_outcome(
                criterion,
                target_id,
                witness_time,
                extra,
                "判据没有给出见证点",
                err,
            );
        }
    };
    let missing: Vec<&str> = ["quantity", "value", "threshold", "margin"]
        .iter()
        .filter(|key| witness_raw.get(key).is_none())
        .copied()
        .collect();
    if !missing.is_empty() {
        let err = definition_error(
            "INCOMPLETE_WITNESS",
            &format!("criteria/{}", criterion.id),
            format!("见证点缺字段:{}", missing.join(", ")),
        );
        return unknown_outcome(
            criterion,
            target_id,
            witness_time,
            extra,
            &format!("见证点缺字段:{}", missing.join(", ")),
            err,
        );
    }
    let quantity = witness_raw
        .get("quantity")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();
    if !criterion
        .reads
        .iter()
        .any(|qkey| space.names.get(qkey.name) == quantity)
    {
        let err = definition_error(
            "WITNESS_OUTSIDE_READS",
            &format!("criteria/{}", criterion.id),
            format!("见证点引用的量 {} 不在判据的读集里", quantity),
        );
        return unknown_outcome(
            criterion,
            target_id,
            witness_time,
            extra,
            "见证点引用了读集外的量",
            err,
        );
    }
    let mode = criterion
        .reads
        .iter()
        .find(|qkey| space.names.get(qkey.name) == quantity)
        .map(|qkey| qkey.mode)
        .unwrap_or(Mode::Member);
    let qkey = QuantityKey {
        name: space.names.lookup(&quantity).unwrap_or(0),
        mode,
    };
    let dim = space.dimension_of(&qkey);

    let witness = make_witness(
        witness_time,
        target_id,
        &quantity,
        witness_raw.get("value").cloned().unwrap_or(Json::Null),
        witness_raw.get("threshold").cloned().unwrap_or(Json::Null),
        witness_raw.get("margin").cloned().unwrap_or(Json::Null),
        witness_raw
            .get("margin_saturated")
            .and_then(|v| v.as_bool())
            .unwrap_or(false),
        &units::dimension_text(dim),
        mode.as_str(),
    );
    let dependency = make_dependency(
        &criterion.id,
        &criterion.params,
        &criterion.r#impl.id,
        &criterion.r#impl.version,
        window_summary(space, &series),
    );
    let uncovered = make_uncovered(
        extra.unevaluated_criteria.clone(),
        extra.unsatisfied_step_requests.clone(),
        extra.unresolved_contact_events.clone(),
    );
    CriterionOutcome {
        record: JudgementRecord::new(conclusion, witness, dependency, uncovered),
        error: None,
    }
}

/// 归属键的成员。
fn members_of(space: &Space, owner: &OwnerKey) -> Vec<String> {
    match owner.mode {
        Mode::Member => vec![space.member_name(owner.index).to_string()],
        Mode::Pair => {
            let (a, b) = space.pair_members[owner.index as usize];
            vec![
                space.member_name(a).to_string(),
                space.member_name(b).to_string(),
            ]
        }
    }
}

/// 第四槽的附加内容。
pub struct Extra {
    pub unevaluated_criteria: Vec<String>,
    pub unsatisfied_step_requests: Vec<String>,
    pub unresolved_contact_events: Vec<String>,
}

/// 判不了时的记录(证据仍然完整)。
fn unknown_outcome(
    criterion: &CriterionDecl,
    target_id: &str,
    time_now: f64,
    extra: &Extra,
    reason: &str,
    error: StructuredError,
) -> CriterionOutcome {
    let witness = make_witness(
        time_now,
        target_id,
        "(未判定)",
        Json::Null,
        Json::Null,
        Json::Null,
        false,
        units::UNDECLARED_DIMENSION,
        "",
    );
    let dependency = make_dependency(
        &criterion.id,
        &criterion.params,
        &criterion.r#impl.id,
        &criterion.r#impl.version,
        Json::obj(),
    );
    let mut requests = extra.unsatisfied_step_requests.clone();
    requests.push(reason.to_string());
    let uncovered = make_uncovered(
        extra.unevaluated_criteria.clone(),
        requests,
        extra.unresolved_contact_events.clone(),
    );
    CriterionOutcome {
        record: JudgementRecord::new(CONC_UNKNOWN, witness, dependency, uncovered),
        error: Some(error),
    }
}

/// 第三槽里的"实际读到的窗口"(读侧账)。
fn window_summary(
    space: &Space,
    series: &[(QuantityKey, Vec<(f64, Json)>)],
) -> Json {
    let mut sorted: Vec<&(QuantityKey, Vec<(f64, Json)>)> = series.iter().collect();
    sorted.sort_by_key(|(qkey, _)| (space.names.get(qkey.name).to_string(), qkey.mode));
    let mut items: Vec<(String, Json)> = Vec::new();
    for (qkey, entries) in sorted {
        items.push((
            space.quantity_text(qkey),
            jobj! {
                "mode" => Json::from_str(qkey.mode.as_str()),
                "entries" => Json::Arr(entries.iter().map(|(t, v)| jobj! {
                    "time" => Json::from_f64(*t),
                    "value" => v.clone(),
                }).collect()),
                "count" => Json::from_i64(entries.len() as i64),
            },
        ));
    }
    Json::Obj(items)
}
