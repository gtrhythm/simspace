//! 判定记录(恰好四槽)· 出处 · 运行级摘要。
//!
//! 依据:`implementation-spec.md` §3.7(判定记录 = 四槽)· §3.8(出处)· §4 A-9 / A-13 ·
//! ADR-0035(第四槽只说"系统没做什么")· ADR-0037(四槽固定)。
//!
//! **恰好四槽是结构性的**:`JudgementRecord` 只有四个字段 ⇒ 编译期就不可能有第五槽。

use crate::canonical::canonical_hash;
use crate::json::Json;
use crate::jobj;

pub const CONC_HELD: &str = "成立";
pub const CONC_NOT_HELD: &str = "不成立";
pub const CONC_UNKNOWN: &str = "判不了";

pub const CONCLUSIONS: [&str; 3] = [CONC_HELD, CONC_NOT_HELD, CONC_UNKNOWN];

/// 第四槽的固定边界声明(逐条与 Python 参考实现一致)。
pub const BOUNDARY_STATEMENTS: [&str; 6] = [
    "系统不核验物理正确性:物理模型的正确性由外部承担",
    "系统不核验连续性与逼近误差(那是外部函数的性质)",
    "系统不为第三方几何的正确性背书,只记录它是谁写的",
    "系统不拦截程序内的裸数字:证据中量纲标为『未声明量纲』的量,其单位未在定义层声明",
    "系统不提供跨机事务性/回滚/跨机全局顺序:一致性只到通信点",
    "系统不做冲击/互补接触求解:未解析的接触事件列在本槽",
];

/// 判定记录:**恰好四槽**。
#[derive(Clone, Debug)]
pub struct JudgementRecord {
    pub conclusion: String,
    pub witness: Json,
    pub dependency: Json,
    pub uncovered: Json,
}

impl JudgementRecord {
    pub fn new(
        conclusion: &str,
        witness: Json,
        dependency: Json,
        uncovered: Json,
    ) -> JudgementRecord {
        JudgementRecord {
            conclusion: conclusion.to_string(),
            witness,
            dependency,
            uncovered,
        }
    }

    /// 四个槽(顺序固定)。
    pub fn to_slots(&self) -> Json {
        jobj! {
            "conclusion" => Json::from_str(&self.conclusion),
            "witness" => self.witness.clone(),
            "dependency" => self.dependency.clone(),
            "uncovered" => self.uncovered.clone(),
        }
    }

    /// 见证点里的作用对象标识(给批测台账索引用)。
    pub fn target(&self) -> Option<String> {
        self.witness
            .get("target")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string())
    }
}

/// 第二槽:时刻 · 作用对象标识 · 量值 · 阈值 · 裕度(含是否触顶)。
#[allow(clippy::too_many_arguments)]
pub fn make_witness(
    time: f64,
    target: &str,
    quantity: &str,
    value: Json,
    threshold: Json,
    margin: Json,
    margin_saturated: bool,
    dimension: &str,
    mode: &str,
) -> Json {
    jobj! {
        "time" => Json::from_f64(time),
        "target" => Json::from_str(target),
        "quantity" => Json::from_str(quantity),
        "mode" => Json::from_str(mode),
        "value" => value,
        "threshold" => threshold,
        "margin" => margin,
        "margin_saturated" => Json::Bool(margin_saturated),
        "dimension" => Json::from_str(dimension),
    }
}

/// 第四槽:只装"系统没做什么"。
pub fn make_uncovered(
    unevaluated_criteria: Vec<String>,
    unsatisfied_step_requests: Vec<String>,
    unresolved_contact_events: Vec<String>,
) -> Json {
    jobj! {
        "boundary" => Json::Arr(
            BOUNDARY_STATEMENTS.iter().map(|s| Json::from_str(s)).collect()
        ),
        "unevaluated_criteria" => Json::Arr(
            unevaluated_criteria.iter().map(|s| Json::from_str(s)).collect()
        ),
        "unsatisfied_step_requests" => Json::Arr(
            unsatisfied_step_requests.iter().map(|s| Json::from_str(s)).collect()
        ),
        "unresolved_contact_events" => Json::Arr(
            unresolved_contact_events.iter().map(|s| Json::from_str(s)).collect()
        ),
    }
}

/// 第三槽:依赖(定义 · 参数 · 扩展身份 · 实际读到的窗口)。
pub fn make_dependency(
    definition: &str,
    parameters: &Json,
    extension_id: &str,
    extension_version: &str,
    window: Json,
) -> Json {
    jobj! {
        "definition" => Json::from_str(definition),
        "parameters" => parameters.clone(),
        "extension" => jobj! {
            "id" => Json::from_str(extension_id),
            "version" => Json::from_str(extension_version),
        },
        "window" => window,
    }
}

/// 出处:定义身份 · 扩展身份与版本 · 参数 · 种子 · 步长序列 · 记录策略 · 并行配置。
///
/// **换参数 ⇒ 出处必不同**(G-2):参数参与哈希。
/// 哈希口径是**跨语言契约**(规范化 JSON):见 `conformance/envelope.md` §5.2。
pub fn build_provenance(
    space_id: &str,
    definition_id: &str,
    extensions: &[(String, String)],
    params: &Json,
    seed: Option<i64>,
    step_sequence: &[f64],
    record_policy: &Json,
    parallel: &Json,
    read_ledger: &Json,
) -> Json {
    let payload = jobj! {
        "space_id" => Json::from_str(space_id),
        "definition_id" => Json::from_str(definition_id),
        "extensions" => Json::Arr(
            extensions.iter().map(|(id, version)| jobj! {
                "id" => Json::from_str(id),
                "version" => Json::from_str(version),
            }).collect()
        ),
        "params" => params.clone(),
        "seed" => match seed {
            Some(value) => Json::from_i64(value),
            None => Json::Null,
        },
        "step_sequence" => Json::Arr(step_sequence.iter().map(|v| Json::from_f64(*v)).collect()),
        "record_policy" => record_policy.clone(),
        "parallel" => parallel.clone(),
        "read_ledger" => read_ledger.clone(),
    };
    let hash = canonical_hash(&payload);
    let params_hash = canonical_hash(params);
    jobj! {
        "space_id" => Json::from_str(space_id),
        "definition_id" => Json::from_str(definition_id),
        "extensions" => payload.get("extensions").cloned().unwrap_or(Json::Arr(Vec::new())),
        "params" => params.clone(),
        "seed" => payload.get("seed").cloned().unwrap_or(Json::Null),
        "step_sequence" => payload.get("step_sequence").cloned().unwrap_or(Json::Arr(Vec::new())),
        "record_policy" => record_policy.clone(),
        "parallel" => parallel.clone(),
        "read_ledger" => read_ledger.clone(),
        "hash" => Json::from_str(&hash),
        "params_hash" => Json::from_str(&params_hash),
    }
}

// ---- 批量台账(A-10) ----------------------------------------------------------
//
// **台账是索引,不是总判断**(ADR-0037):它只给
// "(变体 × 作用对象) → 记录引用 + 未判到项 + 预算消耗",
// **不给**"存在/不存在/整体合格"这种跨运行的总判断 —— 那是调用方在台账上组装的事。
//
// 行的排法:**按 (变体, 作用对象) 排** ⇒ 同一批变体跑几遍都逐行一样
// ⇒ 以后改成几个一起跑,输出不用动、差分对拍不会红。

/// 未判到项的原因(固定文案 —— 两套实现逐字一致)
pub const REASON_BUDGET: &str = "运行被截断(预算耗尽):系统没能把这次判定跑完";
pub const REASON_UNKNOWN: &str = "判不了:这次判定没能给出结论(见该条记录的第四槽)";

fn variant_id(variant: &Json) -> String {
    variant
        .get("id")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string()
}

fn variant_str<'a>(variant: &'a Json, key: &str) -> &'a str {
    variant.get(key).and_then(|v| v.as_str()).unwrap_or("")
}

/// 批量台账。
///
/// 每个变体一项:`{id, params, status, exit_code, records, budget_used, provenance,
/// target_count, unjudged_targets, unjudged_reason, error}`。
///
/// 输出:`variants` · `rows`(判到了的)· `unjudged`(没判到的)· `budget_used` · `records`。
pub fn build_ledger(criterion_id: &str, variants: &[Json]) -> Json {
    let mut ordered: Vec<&Json> = variants.iter().collect();
    ordered.sort_by(|a, b| variant_id(a).cmp(&variant_id(b)));

    let mut variant_meta: Vec<Json> = Vec::new();
    let mut rows: Vec<(String, String, Json)> = Vec::new();
    let mut unjudged: Vec<(String, String, Json)> = Vec::new();
    let mut budget_used: Vec<(String, Json)> = Vec::new();
    let mut records_map: Vec<(String, Json)> = Vec::new();

    for variant in ordered {
        let vid = variant_id(variant);
        let records: Vec<Json> = variant
            .get("records")
            .and_then(|v| v.as_arr())
            .cloned()
            .unwrap_or_default();
        let reason = variant_str(variant, "unjudged_reason").to_string();
        let mut judged: i64 = 0;
        for (index, record) in records.iter().enumerate() {
            let conclusion = record.get("conclusion").and_then(|v| v.as_str()).unwrap_or("");
            let target = record
                .get("witness")
                .and_then(|w| w.get("target"))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let reference = jobj! {
                "variant" => Json::from_str(&vid),
                "index" => Json::from_i64(index as i64),
            };
            if conclusion == CONC_HELD || conclusion == CONC_NOT_HELD {
                rows.push((
                    vid.clone(),
                    target.clone(),
                    jobj! {
                        "variant" => Json::from_str(&vid),
                        "target" => Json::from_str(&target),
                        "criterion" => Json::from_str(criterion_id),
                        "conclusion" => Json::from_str(conclusion),
                        "record_ref" => reference,
                    },
                ));
                judged += 1;
            } else {
                // "判不了" **不进 conclusion** —— 它落进未判到项(不许被算成"不成立")
                unjudged.push((
                    vid.clone(),
                    target.clone(),
                    jobj! {
                        "variant" => Json::from_str(&vid),
                        "target" => Json::from_str(&target),
                        "criterion" => Json::from_str(criterion_id),
                        "reason" => Json::from_str(&reason),
                        "record_ref" => reference,
                    },
                ));
            }
        }
        let missing: Vec<Json> = variant
            .get("unjudged_targets")
            .and_then(|v| v.as_arr())
            .cloned()
            .unwrap_or_default();
        for target in &missing {
            let target_text = target.as_str().unwrap_or("");
            unjudged.push((
                vid.clone(),
                target_text.to_string(),
                jobj! {
                    "variant" => Json::from_str(&vid),
                    "target" => Json::from_str(target_text),
                    "criterion" => Json::from_str(criterion_id),
                    "reason" => Json::from_str(&reason),
                    "record_ref" => Json::Null,
                },
            ));
        }
        let provenance = variant.get("provenance").cloned().unwrap_or(Json::obj());
        variant_meta.push(jobj! {
            "id" => Json::from_str(&vid),
            "params" => variant.get("params").cloned().unwrap_or(Json::obj()),
            "params_hash" => provenance.get("params_hash").cloned().unwrap_or(Json::Null),
            "hash" => provenance.get("hash").cloned().unwrap_or(Json::Null),
            "status" => variant.get("status").cloned().unwrap_or(Json::Null),
            "exit_code" => variant.get("exit_code").cloned().unwrap_or(Json::Null),
            "target_count" => variant.get("target_count").cloned().unwrap_or(Json::Null),
            "judged_count" => Json::from_i64(judged),
            "unjudged_count" => Json::from_i64(missing.len() as i64 + (records.len() as i64 - judged)),
        });
        budget_used.push((
            vid.clone(),
            variant.get("budget_used").cloned().unwrap_or(Json::obj()),
        ));
        records_map.push((vid.clone(), Json::Arr(records)));
    }

    rows.sort_by(|a, b| (&a.0, &a.1).cmp(&(&b.0, &b.1)));
    unjudged.sort_by(|a, b| (&a.0, &a.1).cmp(&(&b.0, &b.1)));

    jobj! {
        "variants" => Json::Arr(variant_meta),
        "rows" => Json::Arr(rows.into_iter().map(|(_, _, row)| row).collect()),
        "unjudged" => Json::Arr(unjudged.into_iter().map(|(_, _, row)| row).collect()),
        "budget_used" => Json::Obj(budget_used),
        "records" => Json::Obj(records_map),
    }
}

/// 运行级摘要:三态计数 · 失败分类 · 预算消耗 · 未覆盖条数 · 下一步提示。
pub fn build_summary(
    status: &str,
    records: &[JudgementRecord],
    failures: &[Json],
    budget_used: &Json,
    budget_limits: &Json,
    uncovered_count: usize,
    degradations: &[String],
) -> Json {
    let mut counts: Vec<(String, Json)> = CONCLUSIONS
        .iter()
        .map(|c| (c.to_string(), Json::from_i64(0)))
        .collect();
    let mut per_criterion: Vec<(String, Json)> = Vec::new();
    for record in records {
        for item in counts.iter_mut() {
            if item.0 == record.conclusion {
                let value = item.1.as_i64().unwrap_or(0) + 1;
                item.1 = Json::from_i64(value);
            }
        }
        let cid = record
            .dependency
            .get("definition")
            .and_then(|v| v.as_str())
            .unwrap_or("?")
            .to_string();
        match per_criterion.iter_mut().find(|item| item.0 == cid) {
            Some(bucket) => {
                for item in bucket.1.as_obj_mut().unwrap() {
                    if item.0 == record.conclusion {
                        let value = item.1.as_i64().unwrap_or(0) + 1;
                        item.1 = Json::from_i64(value);
                    }
                }
            }
            None => {
                let mut bucket: Vec<(String, Json)> = CONCLUSIONS
                    .iter()
                    .map(|c| (c.to_string(), Json::from_i64(0)))
                    .collect();
                for item in bucket.iter_mut() {
                    if item.0 == record.conclusion {
                        item.1 = Json::from_i64(1);
                    }
                }
                per_criterion.push((cid, Json::Obj(bucket)));
            }
        }
    }
    let mut failure_classes: Vec<(String, Json)> = Vec::new();
    for failure in failures {
        let category = failure
            .get("category")
            .and_then(|v| v.as_str())
            .unwrap_or("?");
        let code = failure.get("code").and_then(|v| v.as_str()).unwrap_or("?");
        let key = format!("{}/{}", category, code);
        match failure_classes.iter_mut().find(|item| item.0 == key) {
            Some(item) => {
                let value = item.1.as_i64().unwrap_or(0) + 1;
                item.1 = Json::from_i64(value);
            }
            None => failure_classes.push((key, Json::from_i64(1))),
        }
    }
    let unknown = counts
        .iter()
        .find(|item| item.0 == CONC_UNKNOWN)
        .and_then(|item| item.1.as_i64())
        .unwrap_or(0);
    let not_held = counts
        .iter()
        .find(|item| item.0 == CONC_NOT_HELD)
        .and_then(|item| item.1.as_i64())
        .unwrap_or(0);
    let mut hints: Vec<String> = Vec::new();
    if status == "budget" {
        hints.push("预算耗尽:本次结论为『判不了』;要拿到结论请放宽预算或减少步长请求".to_string());
    }
    if unknown > 0 {
        hints.push(format!("有 {} 条判不了:先看第四槽的未覆盖声明", unknown));
    }
    if not_held > 0 {
        hints.push(format!("有 {} 条不成立:按见证点定位到具体作用对象", not_held));
    }
    if !degradations.is_empty() {
        hints.push(format!(
            "有 {} 条步长请求被拒:结论强度下降,细节见未覆盖槽",
            degradations.len()
        ));
    }
    if hints.is_empty() {
        hints.push(
            "本次运行没有降级;若要更细的结论,看第三槽的依赖与第四槽的未覆盖".to_string(),
        );
    }
    jobj! {
        "status" => Json::from_str(status),
        "conclusion_counts" => Json::Obj(counts),
        "conclusion_counts_by_criterion" => Json::Obj(per_criterion),
        "failures" => Json::Arr(failures.to_vec()),
        "failure_classes" => Json::Obj(failure_classes),
        "budget_used" => budget_used.clone(),
        "budget_limits" => budget_limits.clone(),
        "uncovered_count" => Json::from_i64(uncovered_count as i64),
        "degradations" => Json::Arr(degradations.iter().map(|s| Json::from_str(s)).collect()),
        "next_hint" => Json::from_str(&hints.join(" | ")),
    }
}

// ---- 单元测试(白盒) ----------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    /// 白盒 1(原 Python `test_no_fifth_slot` · `test_fifth_slot_cannot_be_written` ·
    /// `test_fifth_slot_in_a_dict_is_rejected` · `test_missing_slot_is_rejected`):
    /// **恰好四槽**。
    ///
    /// Rust 侧"写第五个槽"本来就是**编译期**做不到(`JudgementRecord` 只有四个字段)
    /// ⇒ 这条把它**钉成可执行的断言**。
    #[test]
    fn record_has_exactly_four_slots() {
        let record = JudgementRecord::new(CONC_HELD, Json::obj(), Json::obj(), Json::obj());
        let slots = record.to_slots();
        let keys: Vec<&str> = slots
            .as_obj()
            .expect("槽是对象")
            .iter()
            .map(|(key, _)| key.as_str())
            .collect();
        assert_eq!(keys, vec!["conclusion", "witness", "dependency", "uncovered"]);
        let mut sorted = keys.clone();
        sorted.sort();
        assert_eq!(
            sorted,
            vec!["conclusion", "dependency", "uncovered", "witness"]
        );
        assert_eq!(slots.as_obj().expect("槽是对象").len(), 4);
    }

    /// 白盒 2(原 Python `test_unknown_conclusion_goes_to_unjudged`):
    /// "判不了"落进 `unjudged`、**不进** `rows`。
    #[test]
    fn unknown_conclusion_goes_to_unjudged() {
        let variant = jobj! {
            "id" => Json::from_str("v"),
            "status" => Json::from_str("budget"),
            "records" => Json::Arr(vec![jobj! {
                "conclusion" => Json::from_str(CONC_UNKNOWN),
                "witness" => jobj! { "target" => Json::from_str("t1") },
            }]),
            "unjudged_targets" => Json::Arr(Vec::new()),
            "budget_used" => Json::obj(),
        };
        let ledger = build_ledger("c", &[variant]);
        let rows = ledger.get("rows").and_then(|v| v.as_arr()).expect("台账有 rows");
        assert!(rows.is_empty(), "判不了不许进 rows");
        let unjudged = ledger
            .get("unjudged")
            .and_then(|v| v.as_arr())
            .expect("台账有 unjudged");
        assert_eq!(unjudged.len(), 1);
        assert!(
            unjudged[0].get("conclusion").is_none(),
            "未判到项不许带 conclusion"
        );
    }
}

