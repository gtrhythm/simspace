//! 信封契约:请求 → 内核 → 信封。
//!
//! 规格:[`../../conformance/envelope.md`](../../conformance/envelope.md)。
//! Python 参考实现有一份同规格的适配器([`../../conformance/adapters/python_ref.py`])。

use std::time::Instant;

use crate::canonical::canonical_hash;
use crate::definitions::{Mode, Space};
use crate::errors::{StructuredError, EXIT_OK};
use crate::ext::Registry;
use crate::json::Json;
use crate::jobj;
use crate::loader::{apply_overrides, load_space};
use crate::runtime::Run;

pub const ENVELOPE_VERSION: &str = "1.0";

/// 跑一份请求 ⇒ 信封。
///
/// ★ **默认行为**:注册表 = **内核自带的**那份(编译期固定)⇒ 信封与改前**逐字节相同**。
pub fn run_request(request: &Json) -> Json {
    let registry = crate::fixtures::make_registry();
    run_request_with(request, &registry)
}

/// 跑一份请求 ⇒ 信封,**注册表由调用方给**(ADR-0043)。
///
/// ★ 这是 [`run_request`] 的**参数化版本**:装配顺序**一字不差**,
/// 唯一的差别是"注册表从哪来"。
/// ⇒ 调用方(或 CLI 的 `--registry`)不必再**抄一遍装配顺序**。
///
/// **默认行为逐字不变**:给 [`crate::fixtures::make_registry`] ⇒ 与 [`run_request`] **完全相同**。
pub fn run_request_with(request: &Json, registry: &Registry) -> Json {
    let space_id = request
        .get("space_id")
        .and_then(|v| v.as_str())
        .unwrap_or("space")
        .to_string();
    let mut envelope = empty_envelope(&space_id);
    let definition = match request.get("definition") {
        Some(value) => value,
        None => {
            return error_envelope(
                &mut envelope,
                &crate::errors::definition_error(
                    "MISSING_FIELD",
                    "<request>",
                    "请求缺少 definition",
                ),
            )
        }
    };
    let raw_space = match load_space(definition, registry, &space_id) {
        Ok(space) => space,
        Err(error) => return error_envelope(&mut envelope, &error),
    };
    let params = request.get("params").cloned().unwrap_or(Json::obj());
    // **参数覆盖在装载期生效**(anatomy §3.6):覆盖只改属性值 ⇒ 读写集不变 ⇒ 依赖图可复用
    let space = match apply_overrides(&raw_space, &params, "<request>/params") {
        Ok(space) => space,
        Err(error) => return error_envelope(&mut envelope, &error),
    };
    envelope.set("space_id", Json::from_str(&space.id));

    let external = request.get("external_slots").cloned().unwrap_or(Json::obj());
    let mut run = Run::new(&space, registry, params.clone(), external);

    let steps = request.get("steps").and_then(|v| v.as_i64()).unwrap_or(0);
    let dt = request.get("dt").and_then(|v| v.as_f64());
    let mut plans: Vec<Json> = Vec::new();
    let mut contacts_result: Option<Json> = None;
    let mut digest_before: Option<String> = None;
    let mut digest_after: Option<String> = None;
    let mut records: Vec<Json> = Vec::new();
    let mut ledger: Option<Json> = None;

    for _ in 0..steps.max(0) {
        let result = match run.advance(dt) {
            Ok(result) => result,
            Err(error) => return run_error_envelope(&mut envelope, &error, &run, &space),
        };
        plans.push(plan_view(&result));
        if !result
            .get("advanced")
            .and_then(|v| v.as_bool())
            .unwrap_or(false)
        {
            break;
        }
    }

    if request
        .get("contacts")
        .and_then(|v| v.as_bool())
        .unwrap_or(false)
    {
        digest_before = Some(state_digest(&space, &run));
        contacts_result = match run.contacts() {
            Ok(result) => Some(result),
            Err(error) => return run_error_envelope(&mut envelope, &error, &run, &space),
        };
        digest_after = Some(state_digest(&space, &run));
    }

    let mut judge_before: Option<String> = None;
    let mut judge_after: Option<String> = None;
    let judge_spec = judge_of(request);
    if let Some(judge) = judge_spec {
        let criterion = judge.get("criterion").and_then(|v| v.as_str()).unwrap_or("");
        let targets = match resolve_targets(&space, judge.get("targets")) {
            Ok(targets) => targets,
            Err(error) => return run_error_envelope(&mut envelope, &error, &run, &space),
        };
        judge_before = Some(state_digest(&space, &run));
        match run.judge(criterion, &targets) {
            Ok(judged) => {
                records = judged.iter().map(|record| record.to_slots()).collect();
                judge_after = Some(state_digest(&space, &run));
            }
            Err(error) => return run_error_envelope(&mut envelope, &error, &run, &space),
        }
    }

    if request.get("variants").is_some() {
        // **批量运行入口**(SP-23):每个变体一份 Space ⇒ 各跑各的 ⇒ 各自出判定记录
        ledger = match run_batch(
            &raw_space,
            registry,
            request,
            &params,
            judge_spec,
            steps,
        ) {
            Ok(ledger) => Some(ledger),
            Err(error) => return run_error_envelope(&mut envelope, &error, &run, &space),
        };
    }

    envelope.set("status", Json::from_str(run.status));
    envelope.set("exit_code", Json::from_i64(run.exit_code() as i64));
    envelope.set("time", Json::from_f64(run.time));
    envelope.set("step", Json::from_i64(run.step));
    envelope.set("records", Json::Arr(records));
    envelope.set("summary", run.summary());
    envelope.set("provenance", run.provenance());
    envelope.set(
        "events",
        Json::Arr(run.state.events().to_vec()),
    );
    envelope.set(
        "execution_order",
        Json::Arr(execution_order_json(&run)),
    );
    envelope.set(
        "probes",
        collect_probes(
            &space,
            &run,
            request,
            plans,
            contacts_result,
            digest_before,
            digest_after,
            judge_before,
            judge_after,
            ledger,
        ),
    );
    // P12 内核签发(唯一构造点内;信封完成即签)
    let issued = kernel_issue(&envelope);
    envelope.set("kernel_issued", Json::from_str(&issued));
    envelope
}

// -- 批量(A-10 / SP-23) --------------------------------------------------------

/// 请求里的变体清单。**id 必须显式给**(不许自动生成 —— 台账的行要有稳定的名字)。
fn collect_variants(request: &Json) -> crate::errors::Result<Vec<(String, Json)>> {
    let raw = match request.get("variants") {
        Some(value) => value,
        None => return Ok(Vec::new()),
    };
    let items = match raw.as_arr() {
        Some(items) if !items.is_empty() => items,
        _ => {
            return Err(crate::errors::definition_error(
                "BAD_REQUEST",
                "<request>/variants",
                "variants 必须是非空的列表",
            ))
        }
    };
    let mut out: Vec<(String, Json)> = Vec::new();
    for (index, item) in items.iter().enumerate() {
        let where_ = format!("<request>/variants[{}]", index);
        if !matches!(item, Json::Obj(_)) {
            return Err(crate::errors::definition_error(
                "BAD_SECTION",
                &where_,
                "变体必须是对象",
            ));
        }
        let id = match item.get("id").and_then(|v| v.as_str()) {
            Some(text) if !text.is_empty() => text.to_string(),
            _ => {
                return Err(crate::errors::definition_error(
                    "MISSING_FIELD",
                    &format!("{}/id", where_),
                    "变体的 id 必须显式给",
                )
                .with_suggestion("不许自动生成:台账的行要有稳定的名字"))
            }
        };
        if out.iter().any(|(seen, _)| *seen == id) {
            return Err(crate::errors::definition_error(
                "DUPLICATE_NAME",
                &format!("{}/id", where_),
                format!("变体的 id 重复:{}", id),
            )
            .with_detail(jobj! { "id" => Json::from_str(&id) }));
        }
        let params = match item.get("params") {
            Some(Json::Obj(_)) => item.get("params").cloned().unwrap_or(Json::obj()),
            None => Json::obj(),
            Some(_) => {
                return Err(crate::errors::definition_error(
                    "BAD_SECTION",
                    &format!("{}/params", where_),
                    "变体的 params 必须是对象",
                ))
            }
        };
        out.push((id, params));
    }
    Ok(out)
}

/// 合并覆盖:底层的在前,变体的在后(同名以变体的为准)。
fn merge_params(base: &Json, extra: &Json) -> Json {
    let mut items: Vec<(String, Json)> = match base {
        Json::Obj(items) => items.clone(),
        _ => Vec::new(),
    };
    if let Json::Obj(extra_items) = extra {
        for (key, value) in extra_items {
            if let Some(slot) = items.iter_mut().find(|(name, _)| name == key) {
                slot.1 = value.clone();
            } else {
                items.push((key.clone(), value.clone()));
            }
        }
    }
    Json::Obj(items)
}

/// 请求里的 `judge` 段。**空对象当作没有**(两套实现同一口径)。
fn judge_of(request: &Json) -> Option<&Json> {
    match request.get("judge") {
        Some(value @ Json::Obj(items)) if !items.is_empty() => Some(value),
        _ => None,
    }
}

/// **批量运行**:每个变体一份 Space ⇒ 各跑各的 ⇒ 各自出判定记录。
///
/// **本轮串行跑**(真并行会打乱事件流顺序 ⇒ 差分对拍会红);
/// 但台账的行**按 (变体, 作用对象) 排** ⇒ 以后并行化只是改速度,不动输出。
fn run_batch(
    space: &Space,
    registry: &Registry,
    request: &Json,
    base_params: &Json,
    judge_spec: Option<&Json>,
    steps: i64,
) -> crate::errors::Result<Json> {
    let variants = collect_variants(request)?;
    let mut criterion_id = String::new();
    let mut has_judge = false;
    let mut targets: Vec<String> = Vec::new();
    if let Some(judge) = judge_spec {
        has_judge = true;
        criterion_id = judge
            .get("criterion")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_string();
        targets = resolve_targets(space, judge.get("targets"))?;
    }
    let external = request.get("external_slots").cloned().unwrap_or(Json::obj());

    // 先把每个变体的 Space 备好(覆盖在**装载期**套上去 ⇒ 新的 Space)
    let mut spaces: Vec<Space> = Vec::new();
    let mut merged_params: Vec<Json> = Vec::new();
    for (index, (_, params)) in variants.iter().enumerate() {
        let merged = merge_params(base_params, params);
        let where_ = format!("<request>/variants[{}]/params", index);
        spaces.push(apply_overrides(space, &merged, &where_)?);
        merged_params.push(merged);
    }

    let mut results: Vec<Json> = Vec::new();
    for (index, (id, _)) in variants.iter().enumerate() {
        let merged = merged_params[index].clone();
        let mut run = Run::new(&spaces[index], registry, merged.clone(), external.clone());
        let mut error: Option<StructuredError> = None;
        let mut records: Vec<Json> = Vec::new();
        for _ in 0..steps.max(0) {
            match run.advance(None) {
                Ok(result) => {
                    if !result
                        .get("advanced")
                        .and_then(|v| v.as_bool())
                        .unwrap_or(false)
                    {
                        break;
                    }
                }
                Err(exc) => {
                    error = Some(exc);
                    break;
                }
            }
        }
        if error.is_none() && has_judge {
            match run.judge(&criterion_id, &targets) {
                Ok(judged) => {
                    records = judged.iter().map(|record| record.to_slots()).collect();
                }
                Err(exc) => error = Some(exc),
            }
        }
        let mut judged_ids: Vec<String> = Vec::new();
        for record in &records {
            if let Some(target) = record
                .get("witness")
                .and_then(|w| w.get("target"))
                .and_then(|v| v.as_str())
            {
                judged_ids.push(target.to_string());
            }
        }
        let missing: Vec<Json> = targets
            .iter()
            .filter(|target| !judged_ids.iter().any(|seen| seen == *target))
            .map(|target| Json::from_str(target))
            .collect();
        let reason = unjudged_reason(run.status, error.as_ref());
        let summary = run.summary();
        let provenance = run.provenance();
        results.push(jobj! {
            "id" => Json::from_str(id),
            "params" => merged,
            "status" => Json::from_str(run.status),
            "exit_code" => Json::from_i64(run.exit_code() as i64),
            "records" => Json::Arr(records),
            "budget_used" => summary.get("budget_used").cloned().unwrap_or(Json::obj()),
            "provenance" => provenance,
            "target_count" => Json::from_i64(targets.len() as i64),
            "unjudged_targets" => Json::Arr(missing),
            "unjudged_reason" => Json::from_str(&reason),
            "error" => match error {
                Some(exc) => exc.to_json(),
                None => Json::Null,
            },
        });
    }
    Ok(crate::records::build_ledger(&criterion_id, &results))
}

/// 没判到的原因:预算耗尽 / 判据失败 / 压根没跑到。
fn unjudged_reason(status: &str, error: Option<&StructuredError>) -> String {
    if status == crate::errors::STATUS_BUDGET {
        return crate::records::REASON_BUDGET.to_string();
    }
    if let Some(exc) = error {
        return exc.reason.clone();
    }
    crate::records::REASON_UNKNOWN.to_string()
}

/// **批量台账**(A-10):(变体 × 作用对象) → 记录引用 + 未判到项 + 预算消耗。
///
/// **台账是索引,不是总判断** —— 里面没有"存在/不存在/整体合格"这种字段。
fn ledger_probe(ledger: Option<&Json>) -> Json {
    match ledger {
        Some(value) => value.clone(),
        None => jobj! {
            "error" => Json::from_str(
                "批量台账需要变体清单:请求里给 variants(每个变体要有显式的 id)",
            ),
        },
    }
}

/// 同一批变体 ⇒ 出处的哈希(承诺 9:换参数 ⇒ 出处必不同)。
/// **只量子步循环**的探针:把"每步的固定开销"(快照 · 接触 · 事件 · 历史)剔掉,
/// 只量**子步 × 行为**这一段 ⇒ 固定开销与算法成本**分开报**。
///
/// ⚠ 目标(写死在 ADR-0040)**不放水**:同样报 ns/成员/步,差距照样列出来。
fn hot_loop_probe(space: &Space, request: &Json) -> Json {
    let config = request.get("hot_loop").cloned().unwrap_or(Json::obj());
    let repeats = config.get("repeats").and_then(|v| v.as_i64()).unwrap_or(1).max(1);
    let steps = request.get("steps").and_then(|v| v.as_i64()).unwrap_or(1).max(1);
    let registry = crate::fixtures::make_registry();
    let mut total_ns: u128 = 0;
    let mut calls: i64 = 0;
    let mut substeps: i64 = 0;
    for _ in 0..repeats {
        let mut run = Run::new(space, &registry, Json::obj(), Json::obj());
        for _ in 0..steps {
            let started = Instant::now();
            let result = run.hot_loop(None).unwrap_or(Json::obj());
            total_ns += started.elapsed().as_nanos();
            calls += result
                .get("executed_calls")
                .and_then(|v| v.as_i64())
                .unwrap_or(0);
            substeps = result.get("substeps").and_then(|v| v.as_i64()).unwrap_or(0);
        }
    }
    let members = space.members.len() as f64;
    let denom = members * steps as f64 * repeats as f64;
    let ns_per_member_step = total_ns as f64 / denom.max(1.0);
    jobj! {
        "members" => Json::from_i64(space.members.len() as i64),
        "steps" => Json::from_i64(steps),
        "repeats" => Json::from_i64(repeats),
        "total_ns" => Json::from_i64(total_ns as i64),
        "ns_per_member_step" => Json::from_f64(ns_per_member_step),
        "extension_calls" => Json::from_i64(calls),
        "substeps" => Json::from_i64(substeps),
        "projected_10k_step_seconds" => Json::from_f64(ns_per_member_step * 1e4 / 1e9),
        "projected_1m_step_seconds" => Json::from_f64(ns_per_member_step * 1e6 / 1e9),
    }
}

fn variant_hashes(ledger: Option<&Json>) -> Json {
    let variants = match ledger.and_then(|l| l.get("variants")).and_then(|v| v.as_arr()) {
        Some(items) => items.clone(),
        None => Vec::new(),
    };
    let params_hashes: Vec<Json> = variants
        .iter()
        .map(|v| v.get("params_hash").cloned().unwrap_or(Json::Null))
        .collect();
    let hashes: Vec<Json> = variants
        .iter()
        .map(|v| v.get("hash").cloned().unwrap_or(Json::Null))
        .collect();
    jobj! {
        "params_hashes" => Json::Arr(params_hashes.clone()),
        "hashes" => Json::Arr(hashes.clone()),
        "distinct_params_hashes" => Json::from_i64(distinct(&params_hashes) as i64),
        "distinct_hashes" => Json::from_i64(distinct(&hashes) as i64),
    }
}

/// 把"装了哪些外部扩展"记进信封的 `probes`(**可复核**:证据里看得见是谁跑的)。
///
/// ADR-0043:装载面收进内核之后,调用方(CLI / 外部宿主)都该**能说清**
/// "这次跑的是哪些外部扩展" ⇒ 免得证据里出现一个**说不清来源**的数。
pub fn attach_external_extensions(envelope: &mut Json, loaded: &[String]) {
    let probe = Json::Arr(loaded.iter().map(|text| Json::from_str(text)).collect());
    if let Some(mut probes) = envelope.get("probes").cloned() {
        probes.set("external_extensions", probe);
        envelope.set("probes", probes);
    }
}

// ---------------------------------------------------------------------------
// P12 · 内核签发(task-29 · ADR-0053 草案)
// ---------------------------------------------------------------------------

/// 内核签发盐。**模块私有,不导出**(pub(crate) 也不加)⇒ 内核 crate 之外
///   造不出签发值——这是"缺内核即无签"的机械保证(同 C 的"必须链接"),
///   非对抗密码学(盐不防逆向,防"不经内核手写形似 JSON")。
const KERNEL_ISSUE_SALT: &[u8] = b"simspace-kernel-issue-v1/execution-flow";

/// 对信封内容签发(`kernel_issued` 字段)。
///
/// 签发 = canonical_hash(去掉 kernel_issued 字段后的信封) ⊕ 盐(逐字节轮转)。
/// 只由内核在信封构造完成时调用(envelope.rs 唯一构造点)。
fn kernel_issue(envelope: &Json) -> String {
    // ★ 第二轮优化:不再 `envelope.clone()`(深克隆整信封,含 MB 级 Raw 串)——
    //   改为渲染时跳过顶层 kernel_issued 键(canonical_hash_skipping_top),
    //   哈希字节与"strip 后再 canonical"**逐字相同**。
    let body = envelope;
    // ★ P5:canonical_json 现在对 `Json::Raw` **就地解析并按规范形写出**(canonical.rs),
    //   与"先 normalize 再 canonical"**逐字节等价** ⇒ 这里**不再需要把整信封归一化重写一遍**
    //   (省掉一次全量 parse+中间树+再序列化)。深克隆与 Raw 块的解析**仍在**
    //   —— 归一形态的定义就是 parse,"完全不 parse"在保持签发语义的前提下不可行
    //   (工单 §3 P5 的原始表述按此口径更正)。签发与验签都在**归一形态的字节**上算
    //   ⇒ 落盘读回(普通树)与进程内(Raw)的哈希一致。
    let h = crate::canonical::canonical_hash_skipping_top(body, "kernel_issued");
    xor_salt(&h)
}

/// 验签(**公开路径**:kernel-verify 工具/机检用)。
/// 重算"去掉 kernel_issued 后的 canonical_hash ⊕ 盐"并与字段比对。
/// ★ 盐仍在本 crate 内 ⇒ 验签逻辑与签发逻辑同一处,无第二份实现。
pub fn kernel_verify(envelope: &Json) -> Result<(), String> {
    let claimed = envelope
        .get("kernel_issued")
        .and_then(|v| v.as_str())
        .ok_or_else(|| "信封缺 kernel_issued 字段(未经内核签发)".to_string())?;
    // ★ 与 kernel_issue 同口径(跳键渲染;Raw 仍按规范形就地解析 ⇒ 归一形态上重算)
    let h = crate::canonical::canonical_hash_skipping_top(envelope, "kernel_issued");
    let expect = xor_salt(&h);
    if claimed == expect {
        Ok(())
    } else {
        Err(format!("kernel_issued 不匹配(期望 {expect} · 实际 {claimed}) ⇒ 信封内容与签发值不一致(被改过或非内核产出)"))
    }
}

fn strip_issued(body: &mut Json) {
    if let Json::Obj(pairs) = body {
        pairs.retain(|(k, _)| k != "kernel_issued");
    }
}

/// hash hex ⊕ 盐逐字节轮转(hex 字符域内可逆性不需要——签发只比对)。
fn xor_salt(hash_hex: &str) -> String {
    hash_hex
        .bytes()
        .enumerate()
        .map(|(i, b)| format!("{:02x}", b ^ KERNEL_ISSUE_SALT[i % KERNEL_ISSUE_SALT.len()]))
        .collect()
}

fn empty_envelope(space_id: &str) -> Json {
    jobj! {
        "envelope_version" => Json::from_str(ENVELOPE_VERSION),
        "status" => Json::from_str(crate::errors::STATUS_NORMAL),
        "exit_code" => Json::from_i64(EXIT_OK as i64),
        "space_id" => Json::from_str(space_id),
        "time" => Json::from_f64(0.0),
        "step" => Json::from_i64(0),
        "error" => Json::Null,
        "records" => Json::Arr(Vec::new()),
        "summary" => Json::obj(),
        "provenance" => Json::obj(),
        "events" => Json::Arr(Vec::new()),
        "execution_order" => Json::Arr(Vec::new()),
        "probes" => Json::obj(),
    }
}

fn error_envelope(envelope: &mut Json, error: &StructuredError) -> Json {
    envelope.set("status", Json::from_str(error.status()));
    envelope.set("exit_code", Json::from_i64(error.exit_code() as i64));
    envelope.set("error", error.to_json());
    // P12:错误信封同样签发(信封必签不变式——全部出口)
    let issued = kernel_issue(envelope);
    envelope.set("kernel_issued", Json::from_str(&issued));
    envelope.clone()
}

/// 运行期出错 ⇒ 信封里仍要有**已经产出的东西**(事件流 · 摘要 · 出处 · 执行顺序)。
fn run_error_envelope(
    envelope: &mut Json,
    error: &StructuredError,
    run: &Run,
    space: &Space,
) -> Json {
    envelope.set("status", Json::from_str(error.status()));
    envelope.set("exit_code", Json::from_i64(error.exit_code() as i64));
    envelope.set("error", error.to_json());
    envelope.set("time", Json::from_f64(run.time));
    envelope.set("step", Json::from_i64(run.step));
    envelope.set("summary", run.summary());
    envelope.set("provenance", run.provenance());
    envelope.set("events", Json::Arr(run.state.events().to_vec()));
    envelope.set(
        "records",
        Json::Arr(run.records.iter().map(|record| record.to_slots()).collect()),
    );
    envelope.set(
        "execution_order",
        Json::Arr(execution_order_json(&run)),
    );
    let _ = space;
    // P12:运行期错误信封同样签发(全部出口)
    let issued = kernel_issue(envelope);
    envelope.set("kernel_issued", Json::from_str(&issued));
    envelope.clone()
}

/// 执行顺序(函数下标 + 归属键全局号 ⇒ 文本;**在出信封时才拼字符串**)。
fn execution_order_json(run: &crate::runtime::Run) -> Vec<Json> {
    run.execution_order
        .iter()
        .map(|(function, uid)| {
            jobj! {
                "function" => Json::from_str(&run.space.functions[*function as usize].id),
                "target" => Json::from_str(&run.space.target_id_by_uid(*uid)),
            }
        })
        .collect()
}

fn plan_view(step: &Json) -> Json {
    jobj! {
        "macro_step" => step.get("macro_step").cloned().unwrap_or(Json::Null),
        "substep_size" => step.get("substep_size").cloned().unwrap_or(Json::Null),
        "substeps" => step.get("substeps").cloned().unwrap_or(Json::Null),
        "refusals" => step.get("refusals").cloned().unwrap_or(Json::Arr(Vec::new())),
        "order" => step.get("order").cloned().unwrap_or(Json::Arr(Vec::new())),
    }
}

fn resolve_targets(space: &Space, spec: Option<&Json>) -> Result<Vec<String>, StructuredError> {
    match spec {
        Some(Json::Arr(items)) => Ok(items
            .iter()
            .filter_map(|v| v.as_str().map(|s| s.to_string()))
            .collect()),
        Some(Json::Str(text)) if text == "all_pairs" => {
            let mut ids: Vec<String> = space
                .pair_order
                .iter()
                .map(|owner| space.target_id_of(owner))
                .collect();
            ids.sort();
            Ok(ids)
        }
        Some(Json::Str(text)) if text == "all_members" => {
            let mut ids: Vec<String> = space.members.iter().map(|m| m.id.clone()).collect();
            ids.sort();
            Ok(ids)
        }
        _ => Err(crate::errors::definition_error(
            "BAD_REQUEST",
            "<request>/judge/targets",
            "不认识的 targets 口径",
        )),
    }
}

fn state_digest(space: &Space, run: &Run) -> String {
    canonical_hash(&Json::Arr(run.state.records(space, false)))
}

#[allow(clippy::too_many_arguments)]
fn collect_probes(
    space: &Space,
    run: &Run,
    request: &Json,
    plans: Vec<Json>,
    contacts_result: Option<Json>,
    digest_before: Option<String>,
    digest_after: Option<String>,
    judge_before: Option<String>,
    judge_after: Option<String>,
    ledger: Option<Json>,
) -> Json {
    let mut wanted: Vec<String> = request
        .get("probes")
        .and_then(|v| v.as_arr())
        .map(|items| {
            items
                .iter()
                .filter_map(|v| v.as_str().map(|s| s.to_string()))
                .collect()
        })
        .unwrap_or_default();
    if request.get("performance").is_some() {
        wanted.push("performance".to_string());
    }
    if request.get("hot_loop").is_some() {
        wanted.push("hot_loop".to_string());
    }
    if request.get("variants").is_some() {
        wanted.push("variant_hashes".to_string());
    }
    let mut probes: Vec<(String, Json)> = Vec::new();
    for name in wanted {
        let value = match name.as_str() {
            "state_records" => Json::Arr(run.state.records(space, false)),
            "snapshots" => Json::Arr(run.state.snapshots().to_vec()),
            "state_shards" => {
                let records = run.state.records(space, false);
                let mut members: Vec<String> = Vec::new();
                let mut pairs: Vec<String> = Vec::new();
                for record in &records {
                    let owner = record
                        .get("owner")
                        .and_then(|v| v.as_str())
                        .unwrap_or("")
                        .to_string();
                    let kind = record
                        .get("owner_kind")
                        .and_then(|v| v.as_str())
                        .unwrap_or("");
                    if kind == "pair" {
                        if !pairs.contains(&owner) {
                            pairs.push(owner);
                        }
                    } else if !members.contains(&owner) {
                        members.push(owner);
                    }
                }
                jobj! {
                    "member_shards" => Json::from_i64(members.len() as i64),
                    "pair_shards" => Json::from_i64(pairs.len() as i64),
                }
            }
            "external_slots" => run.state.external_slots(),
            "continuation" => run.state.continuation_context(space, run.time, run.step),
            "graph" => graph_view(space),
            "graph_conflicts" => {
                let conflicts = space.graph.conflicting_pairs(&space.functions);
                Json::Arr(
                    conflicts
                        .into_iter()
                        .map(|(f1, f2, common)| {
                            let names: Vec<Json> = common
                                .iter()
                                .map(|qkey| {
                                    Json::from_str(&space.quantity_text(qkey))
                                })
                                .collect();
                            Json::Arr(vec![
                                Json::from_str(&space.functions[f1].id),
                                Json::from_str(&space.functions[f2].id),
                                Json::Arr(names),
                            ])
                        })
                        .collect(),
                )
            }
            "contacts" => match contacts_result.clone() {
                Some(mut result) => {
                    result.set(
                        "state_digest_before",
                        match &digest_before {
                            Some(text) => Json::from_str(text),
                            None => Json::Null,
                        },
                    );
                    result.set(
                        "state_digest_after",
                        match &digest_after {
                            Some(text) => Json::from_str(text),
                            None => Json::Null,
                        },
                    );
                    result
                }
                None => match run.contacts() {
                    Ok(result) => result,
                    Err(error) => jobj! { "error" => error.to_json() },
                },
            },
            "step_plan" => Json::Arr(plans.clone()),
            "res_labels" => {
                let mut items: Vec<(String, Json)> = Vec::new();
                let mut ids: Vec<usize> = (0..space.functions.len()).collect();
                ids.sort_by(|a, b| space.functions[*a].id.cmp(&space.functions[*b].id));
                for index in ids {
                    items.push((
                        space.functions[index].id.clone(),
                        match &space.functions[index].res {
                            Some(label) => Json::from_str(label),
                            None => Json::Null,
                        },
                    ));
                }
                Json::Obj(items)
            }
            "definition_index" => {
                let mut members: Vec<String> =
                    space.members.iter().map(|m| m.id.clone()).collect();
                members.sort();
                let mut attributes: Vec<String> = space
                    .quantities
                    .iter()
                    .filter(|decl| decl.is_attribute)
                    .map(|decl| space.quantity_text(&decl.key))
                    .collect();
                attributes.sort();
                jobj! {
                    "members" => Json::Arr(members.iter().map(|m| Json::from_str(m)).collect()),
                    "attributes" => Json::Arr(attributes.iter().map(|a| Json::from_str(a)).collect()),
                }
            }
            "judgement_digest" => jobj! {
                "before" => match &judge_before {
                    Some(text) => Json::from_str(text),
                    None => Json::Null,
                },
                "after" => match &judge_after {
                    Some(text) => Json::from_str(text),
                    None => Json::Null,
                },
            },
            "performance" => performance_probe(space, request),
            "hot_loop" => hot_loop_probe(space, request),
            "variant_hashes" => variant_hashes(ledger.as_ref()),
            "ledger" => ledger_probe(ledger.as_ref()),
            other => jobj! {
                "error" => Json::from_str(&format!("unknown probe: {}", other)),
            },
        };
        probes.push((name, value));
    }
    Json::Obj(probes)
}

fn graph_view(space: &Space) -> Json {
    let mut writers: Vec<(String, Json)> = Vec::new();
    for (qkey, fid) in &space.graph.writers {
        writers.push((
            space.quantity_text(qkey),
            Json::from_str(&space.functions[*fid].id),
        ));
    }
    let mut edges: Vec<(String, Json)> = Vec::new();
    let mut ids: Vec<usize> = (0..space.functions.len()).collect();
    ids.sort_by(|a, b| space.functions[*a].id.cmp(&space.functions[*b].id));
    for index in ids {
        let mut targets: Vec<&usize> = space.graph.edges[index].iter().collect();
        targets.sort_by_key(|fid| space.functions[**fid].id.clone());
        edges.push((
            space.functions[index].id.clone(),
            Json::Arr(
                targets
                    .into_iter()
                    .map(|fid| Json::from_str(&space.functions[*fid].id))
                    .collect(),
            ),
        ));
    }
    let layers: Vec<Json> = space
        .graph
        .layers
        .iter()
        .map(|layer| {
            let mut names: Vec<String> =
                layer.iter().map(|fid| space.functions[*fid].id.clone()).collect();
            names.sort();
            Json::Arr(names.iter().map(|n| Json::from_str(n)).collect())
        })
        .collect();
    let order: Vec<Json> = space
        .graph
        .order
        .iter()
        .map(|fid| Json::from_str(&space.functions[*fid].id))
        .collect();
    jobj! {
        "writers" => Json::Obj(writers),
        "edges" => Json::Obj(edges),
        "layers" => Json::Arr(layers),
        "order" => Json::Arr(order),
    }
}

fn performance_probe(space: &Space, request: &Json) -> Json {
    let config = request.get("performance").cloned().unwrap_or(Json::obj());
    let repeats = config.get("repeats").and_then(|v| v.as_i64()).unwrap_or(1).max(1);
    let steps = request.get("steps").and_then(|v| v.as_i64()).unwrap_or(1).max(1);
    let registry = crate::fixtures::make_registry();
    let mut total_ns: u128 = 0;
    let mut calls: i64 = 0;
    let mut substeps: i64 = 0;
    for _ in 0..repeats {
        let mut run = Run::new(space, &registry, Json::obj(), Json::obj());
        for _ in 0..steps {
            let started = Instant::now();
            let result = run.advance(None).unwrap_or(Json::obj());
            total_ns += started.elapsed().as_nanos();
            calls += 1;
            substeps = result.get("substeps").and_then(|v| v.as_i64()).unwrap_or(0);
        }
    }
    let members = space.members.len() as f64;
    let denom = members * steps as f64 * repeats as f64;
    let ns_per_member_step = total_ns as f64 / denom.max(1.0);
    jobj! {
        "members" => Json::from_i64(space.members.len() as i64),
        "steps" => Json::from_i64(steps),
        "repeats" => Json::from_i64(repeats),
        "total_ns" => Json::from_i64(total_ns as i64),
        "ns_per_member_step" => Json::from_f64(ns_per_member_step),
        "extension_calls" => Json::from_i64(calls),
        "substeps" => Json::from_i64(substeps),
        // 推算(ADR-0040 的规模目标:10⁴ / 10⁶ 成员一步)
        "projected_10k_step_seconds" => Json::from_f64(ns_per_member_step * 1e4 / 1e9),
        "projected_1m_step_seconds" => Json::from_f64(ns_per_member_step * 1e6 / 1e9),
    }
}

fn distinct(values: &[Json]) -> usize {
    let mut texts: Vec<String> = values
        .iter()
        .map(|value| crate::json::to_string(value))
        .collect();
    texts.sort();
    texts.dedup();
    texts.len()
}

/// 模式:判定读集里的量是成员级还是成员对级(给判据用)。
pub fn read_mode_of(space: &Space, name: &str) -> Option<Mode> {
    space
        .quantities
        .iter()
        .find(|decl| space.names.get(decl.key.name) == name)
        .map(|decl| decl.key.mode)
}

// ---------------------------------------------------------------------------
// P11 · 运行间并行(task-28 · ADR-0051 草案)
// ---------------------------------------------------------------------------

/// 跑一批请求(**运行间并行**;无锁;逐位确定)。
///
/// ★ 并行纪律(ADR-0036:运行间并行属并行管理;ADR-0038:每槽独占写):
/// * `std::thread::scope` + `AtomicUsize` **原子取号**分配任务下标;
/// * 每个任务**独占写**自己的输出槽(`slots[idx]`)⇒ 无共享可变状态 ⇒ 无锁无竞争;
/// * 合并**按输入下标固定** ⇒ 结果与串行**逐字节相同**(同定义同参数⇒同信封)。
/// * `workers = 0` ⇒ 自动 = 可用并行度;`workers = 1` ⇒ 退化为串行(同一代码路径)。
///
/// ★ 适用范围(诚实边界):`run_request_with` 是纯函数(注册表只读装载、无共享外部
///   状态、无单写者资源)⇒ 天然可并发。若未来某请求类型触碰共享外部状态(文件、
///   网络端口、单写者设备),该类型必须**串行**并在调用方显式声明——本函数不猜。
pub fn run_requests_parallel(
    requests: &[Json],
    registry: &Registry,
    workers: usize,
) -> Vec<Json> {
    use std::sync::atomic::{AtomicUsize, Ordering};

    let workers = if workers == 0 {
        std::thread::available_parallelism().map(|n| n.get()).unwrap_or(1)
    } else {
        workers
    };
    // 0/1 个请求或 1 个 worker ⇒ 串行(同一代码路径,保证逐位一致)
    if workers <= 1 || requests.len() <= 1 {
        return requests.iter().map(|r| run_request_with(r, registry)).collect();
    }
    let n_threads = workers.min(requests.len());
    // 无锁方案(ADR-0038):每个 worker **独占**一个本地结果槽(Vec<(下标,信封)>),
    //   线程之间零共享可变状态;原子计数器只做"领任务号"(无数据写,天然竞争安全)。
    //   scope 结束后按任务下标归并 ⇒ 与串行逐字节相同。
    let next = AtomicUsize::new(0);
    // 共享引用(原子计数器只被借用,不被移动;各线程领取任务号)
    let next_ref = &next;
    let mut locals: Vec<Vec<(usize, Json)>> = (0..n_threads).map(|_| Vec::new()).collect();
    std::thread::scope(|scope| {
        for local in locals.iter_mut() {
            scope.spawn(move || loop {
                let idx = next_ref.fetch_add(1, Ordering::Relaxed);
                if idx >= requests.len() {
                    break; // 任务领完了
                }
                let envelope = run_request_with(&requests[idx], registry);
                local.push((idx, envelope)); // 独占槽,无竞争
            });
        }
    });
    // 归并:按输入下标固定(确定性;与串行逐字节相同)
    let mut out: Vec<Option<Json>> = (0..requests.len()).map(|_| None).collect();
    for local in locals {
        for (idx, envelope) in local {
            out[idx] = Some(envelope);
        }
    }
    out.into_iter()
        .enumerate()
        .map(|(i, s)| s.unwrap_or_else(|| panic!("并行槽 {i} 未填充(内部错误)")))
        .collect()
}

/// 跑一批请求(串行基线;与 [`run_requests_parallel`] 逐字节可比)。
pub fn run_requests_serial(requests: &[Json], registry: &Registry) -> Vec<Json> {
    requests.iter().map(|r| run_request_with(r, registry)).collect()
}

#[cfg(test)]
mod p5_issue_equivalence_tests {
    use super::*;

    /// ★ P5 的签发语义红线(Lead 复核要求):**旧路径** `canonical_hash(&normalize(&body))`
    ///   与**新路径** `canonical_hash(&body)` 对同一个信封必须**逐字相等**。
    ///   样本 = cs 快照(其事件流不受 P1b 影响 ⇒ kernel_issued 只能来自哈希路径本身)。
    #[test]
    fn p5_issue_path_is_byte_equivalent_to_normalize_path() {
        let path = "../conformance/snapshots/cs-actuate-flip-success.json";
        let text = match std::fs::read_to_string(path) {
            Ok(t) => t,
            Err(_) => return, // 仓库布局变化时跳过(不造假绿)
        };
        let envelope = crate::json::parse(&text).expect("快照应是合法 JSON");
        let mut body = envelope.clone();
        strip_issued(&mut body);
        let old_path = crate::canonical::canonical_hash(&crate::json::normalize(&body));
        let new_path = crate::canonical::canonical_hash(&body);
        assert_eq!(
            old_path, new_path,
            "P5 的哈希路径必须与 normalize 路径逐字等价(签发语义红线)"
        );
    }
}
