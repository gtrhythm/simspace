//! 装载期(A-1):五段解析 · 命名与作用域 · 未知顶层段报错 · 量纲检查 · 读写集完整性。
//!
//! 与 Python 参考实现([`../../kernel/loader.py`](../../kernel/loader.py))**逐条对应**
//! (错误码、检查顺序、诊断文案都一样)—— 这是差分对拍能过的前提。
//!
//! **全部失败都是结构化错误**(分类 + 位置 + 原因 + 建议),不是"跑起来才发现"。
//!
//! 顶层五段(白名单,**段内开放**):
//! `members` · `functions` · `attributes` · `criteria` · `settings`
//! ⇒ 出现白名单以外的顶层段 ⇒ 装载期报错。

use std::collections::{HashMap, HashSet};

use crate::definitions::*;
use crate::errors::{definition_error, Result, StructuredError};
use crate::ext::{self, Registry};
use crate::graph::DependencyGraph;
use crate::json::Json;
use crate::predicates::{self, Pred};
use crate::units::{self, Dimension, Value};

/// 顶层段白名单(未知顶层段 ⇒ 装载期报错)
pub const TOP_LEVEL_SECTIONS: [&str; 5] = [
    "members",
    "functions",
    "attributes",
    "criteria",
    "settings",
];

pub fn load_space(
    definition: &Json,
    registry: &Registry,
    space_id: &str,
) -> Result<Space> {
    let mut loader = Loader {
        registry,
        names: NameTable::default(),
        diagnostics: Vec::new(),
    };
    loader.load(definition, space_id)
}

// ---- 装载期的参数覆盖(A-10 / anatomy §3.6) ----------------------------------
//
// **覆盖只在装载期做**:运行期属性只读 ⇒ 覆盖 = 生成一份新的具体定义(新的 Space)。
// 覆盖**只改属性值** ⇒ 读写集不变 ⇒ **依赖图可以复用**(anatomy §3.6 第 3 条)。
//
// 覆盖键的写法:**(量名, 归属键)** —— 也就是状态寻址唯一的说法(逐量交换用的也是它):
//     `<量名>@<归属模式>:<作用对象标识>`   例:`nominal_gap@pair:face_03`

/// 覆盖键的写法(写进错误信息里)
pub const OVERRIDE_KEY_HINT: &str = "<量名>@<归属模式>:<作用对象标识>";

/// 把一条覆盖的键拆成 `(量名, 归属模式, 作用对象标识)`。
///
/// * `:` 取**第一个** —— 作用对象标识由外部给定,可能带 `:`;
/// * `@` 取**最后一个** —— 量名可能带 `@`;
/// * 归属模式只有 `member` / `pair` 两种。
pub fn parse_override_key(key: &str, where_: &str) -> Result<(String, Mode, String)> {
    let bad_key = || {
        definition_error(
            "OVERRIDE_BAD_KEY",
            where_,
            format!("覆盖键必须写成 {}:{}", OVERRIDE_KEY_HINT, key),
        )
        .with_suggestion("例:nominal_gap@pair:face_03")
        .with_detail(crate::jobj! { "key" => Json::from_str(key) })
    };
    let (spec, target) = match key.split_once(':') {
        Some((s, t)) => (s, t),
        None => return Err(bad_key()),
    };
    if target.is_empty() {
        return Err(bad_key());
    }
    let (name, mode) = match spec.rsplit_once('@') {
        Some((n, m)) => (n, m),
        None => return Err(bad_key()),
    };
    if name.is_empty() || mode.is_empty() {
        return Err(bad_key());
    }
    let parsed = match Mode::parse(mode) {
        Some(m) => m,
        None => {
            return Err(
                definition_error(
                    "OVERRIDE_BAD_KEY",
                    where_,
                    format!("归属模式只有 member / pair:{}", mode),
                )
                .with_detail(crate::jobj! {
                    "key" => Json::from_str(key),
                    "mode" => Json::from_str(mode),
                }),
            )
        }
    };
    Ok((name.to_string(), parsed, target.to_string()))
}

/// 覆盖值的类型必须与属性现在的类型相容。
fn check_override_value(
    current: Option<&Value>,
    new_value: &Json,
    where_: &str,
    quantity: &str,
    target: &str,
) -> Result<()> {
    let numeric_new = matches!(new_value, Json::Int(_) | Json::Num(_));
    let ok = match current {
        Some(Value::Text(_)) => matches!(new_value, Json::Str(_)),
        Some(Value::Num(_)) | Some(Value::Int(_)) => numeric_new,
        Some(Value::List(_)) => false,
        None => numeric_new || matches!(new_value, Json::Str(_)),
    };
    if ok {
        return Ok(());
    }
    Err(
        definition_error(
            "OVERRIDE_BAD_VALUE",
            where_,
            format!("覆盖值与属性 {} 现在的类型不相容", quantity),
        )
        .with_detail(crate::jobj! {
            "quantity" => Json::from_str(quantity),
            "target" => Json::from_str(target),
        }),
    )
}

/// **装载期**把覆盖套到属性值上 ⇒ 生成一份新的 Space。
///
/// * 覆盖**只改属性值** ⇒ 读写集不变 ⇒ 依赖图可复用(共享,不是重建);
/// * 属性仍然**只读** —— 运行期写属性照样报错(不变量 2);
/// * 覆盖值进出处 ⇒ 换覆盖 ⇒ 出处必不同(G-2)。
pub fn apply_overrides(space: &Space, overrides: &Json, where_: &str) -> Result<Space> {
    let items = match overrides {
        Json::Obj(items) => items,
        Json::Null => return Ok(space.clone()),
        _ => {
            return Err(definition_error(
                "BAD_SECTION",
                where_,
                "覆盖必须是一个对象",
            ))
        }
    };
    if items.is_empty() {
        return Ok(space.clone());
    }
    let mut new_space = space.clone();
    // 键排序 ⇒ 报错顺序稳定(两套实现逐字一致)
    let mut keys: Vec<&String> = items.iter().map(|(k, _)| k).collect();
    keys.sort();
    for key in keys {
        let value = items
            .iter()
            .find(|(k, _)| k == key)
            .map(|(_, v)| v)
            .expect("键来自 items");
        let (name, mode, target) = parse_override_key(key, where_)?;
        let quantity = format!("{}@{}", name, mode.as_str());
        let name_id = match space.names.lookup(&name) {
            Some(id) => id,
            None => {
                return Err(definition_error(
                    "OVERRIDE_UNKNOWN_QUANTITY",
                    where_,
                    format!("没有这个量:{}", quantity),
                )
                .with_detail(crate::jobj! { "quantity" => Json::from_str(&quantity) }))
            }
        };
        let qkey = QuantityKey { name: name_id, mode };
        let qid = match space.quantity_index.get(&qkey) {
            Some(qid) => *qid,
            None => {
                return Err(definition_error(
                    "OVERRIDE_UNKNOWN_QUANTITY",
                    where_,
                    format!("没有这个量:{}", quantity),
                )
                .with_detail(crate::jobj! { "quantity" => Json::from_str(&quantity) }))
            }
        };
        if !space.quantities[qid as usize].is_attribute {
            return Err(definition_error(
                "OVERRIDE_NOT_ATTRIBUTE",
                where_,
                format!("覆盖只能改属性值:{} 是成员变量", quantity),
            )
            .with_suggestion("参数是属性;运行期要变的量必须是成员变量(有唯一写者)")
            .with_detail(crate::jobj! { "quantity" => Json::from_str(&quantity) }));
        }
        let owner = match space.target_by_id(&target) {
            Some(owner) => owner,
            None => {
                return Err(definition_error(
                    "OVERRIDE_UNKNOWN_TARGET",
                    where_,
                    format!("作用对象标识不存在:{}", target),
                )
                .with_suggestion("作用对象标识必须外部给定(A20)")
                .with_detail(crate::jobj! { "target" => Json::from_str(&target) }))
            }
        };
        if owner.mode != mode {
            return Err(definition_error(
                "OVERRIDE_UNKNOWN_TARGET",
                where_,
                format!("作用对象 {} 不是 {} 级的", target, mode.as_str()),
            )
            .with_detail(crate::jobj! {
                "target" => Json::from_str(&target),
                "mode" => Json::from_str(mode.as_str()),
                "owner_mode" => Json::from_str(owner.mode.as_str()),
            }));
        }
        let uid = space.owner_uid(&owner);
        let current = space.quantities[qid as usize].attribute_values.get(&uid);
        check_override_value(current, value, where_, &quantity, &target)?;
        let new_value = Value::from_json(value).unwrap_or(Value::Num(0.0));
        new_space.quantities[qid as usize]
            .attribute_values
            .insert(uid, new_value);
    }
    Ok(new_space)
}

struct Loader<'a> {
    registry: &'a Registry,
    names: NameTable,
    diagnostics: Vec<Json>,
}

/// 装载过程中的中间产物。
struct Parsed {
    settings: Settings,
    members: Vec<Member>,
    member_index: HashMap<String, u32>,
    quantities: Vec<QuantityDecl>,
    quantity_index: HashMap<QuantityKey, u32>,
    functions: Vec<FunctionDecl>,
    function_index: HashMap<String, u32>,
    criteria: Vec<CriterionDecl>,
    criterion_index: HashMap<String, u32>,
    env_assumptions: Vec<EnvAssumption>,
    pairs: HashMap<OwnerKey, String>,
    pair_order: Vec<OwnerKey>,
    pair_members: Vec<(u32, u32)>,
    pair_lookup: HashMap<(u32, u32), u32>,
}

impl<'a> Loader<'a> {
    fn load(&mut self, definition: &Json, space_id: &str) -> Result<Space> {
        let root = match definition {
            Json::Obj(items) => items,
            _ => {
                return Err(definition_error(
                    "BAD_DEFINITION",
                    "<root>",
                    "定义必须是一个对象(纯 JSON)",
                ))
            }
        };

        // 1) 未知顶层段 ⇒ 报错(C2-B3 的防回归)
        let mut unknown: Vec<String> = root
            .iter()
            .map(|(key, _)| key.clone())
            .filter(|key| !TOP_LEVEL_SECTIONS.contains(&key.as_str()))
            .collect();
        unknown.sort();
        if !unknown.is_empty() {
            return Err(definition_error(
                "UNKNOWN_TOP_LEVEL_SECTION",
                "<root>",
                format!("未知的顶层段:{}", unknown.join(", ")),
            )
            .with_suggestion(format!(
                "顶层只有五段:{};段内字段开放",
                TOP_LEVEL_SECTIONS.join(", ")
            ))
            .with_detail(crate::jobj! {
                "unknown" => Json::Arr(unknown.iter().map(|u| Json::from_str(u)).collect()),
                "allowed" => Json::Arr(
                    TOP_LEVEL_SECTIONS.iter().map(|s| Json::from_str(s)).collect()
                ),
            }));
        }

        // 2) 设置段
        let raw_settings = root
            .iter()
            .find(|(key, _)| key == "settings")
            .map(|(_, value)| value)
            .ok_or_else(|| {
                definition_error(
                    "MISSING_SECTION",
                    "settings",
                    "缺少『设置』段",
                )
                .with_suggestion("设置段是必填的(步长请求/预算/记录策略/读账阈值)")
            })?;
        if !matches!(raw_settings, Json::Obj(_)) {
            return Err(definition_error("BAD_SECTION", "settings", "『设置』段必须是对象"));
        }

        // 3) 装载期扩展:先跑,产出定义
        let (members_raw, attributes_raw) = self.run_load_time(raw_settings, root)?;

        // 4) 解析
        let settings = self.parse_settings(raw_settings)?;
        let mut env_map: HashMap<String, EnvAssumption> = HashMap::new();
        for env in &settings.env_assumptions {
            env_map.insert(env.id.clone(), env.clone());
        }
        let (members, member_index) = self.parse_members(&members_raw, &env_map)?;
        let mut env_assumptions = settings.env_assumptions.clone();
        for env in env_assumptions.iter_mut() {
            let mut accepted: Vec<String> = members
                .iter()
                .filter(|m| m.env_accept.iter().any(|e| e == &env.id))
                .map(|m| m.id.clone())
                .collect();
            accepted.sort();
            env.members_accept = accepted;
        }

        let (quantities, quantity_index, pairs, pair_members, pair_lookup) =
            self.parse_quantities(&members, &member_index, &members_raw, &attributes_raw)?;
        let (functions, function_index) = self.parse_functions(root, &quantity_index)?;
        let (criteria, criterion_index) = self.parse_criteria(root)?;

        // 5) 命名与作用域:重名 ⇒ 确定诊断
        self.build_names(&members, &functions, &criteria)?;

        // 6) 读写集完整性 → 依赖图 → 写者唯一 → 层冲突
        self.check_function_sets(&functions, &quantity_index, &quantities)?;
        self.check_criterion_sets(&criteria, &quantity_index, &quantities)?;
        let graph = DependencyGraph::build(&functions, &self.names)?;
        self.check_writers(&functions, &quantities)?;
        let violations = graph.layer_violations(&functions);
        if let Some((f1, f2, common)) = violations.first() {
            let names: Vec<String> = common
                .iter()
                .map(|q| {
                    format!("{}@{}", self.names.get(q.name), q.mode.as_str())
                })
                .collect();
            return Err(definition_error(
                "LAYER_CONFLICT",
                &format!("functions/{}", functions[*f1].id),
                format!(
                    "同层的两个行为读写集相交:{} 与 {} 共有 {}",
                    functions[*f1].id,
                    functions[*f2].id,
                    names.join(", ")
                ),
            )
            .with_detail(crate::jobj! {
                "pair" => Json::Arr(vec![
                    Json::from_str(&functions[*f1].id),
                    Json::from_str(&functions[*f2].id),
                ]),
                "quantities" => Json::Arr(names.iter().map(|n| Json::from_str(n)).collect()),
            }));
        }

        let mut pair_order: Vec<OwnerKey> = pairs.keys().copied().collect();
        pair_order.sort_by_key(|owner| pairs.get(owner).cloned().unwrap_or_default());

        // 作用域枚举的顺序:按**归属键文本**(成员对 = "第一个+第二个")—— 装载期算好
        let mut pair_scope_order: Vec<(String, OwnerKey)> = pairs
            .keys()
            .map(|owner| {
                let (a, b) = pair_members[owner.index as usize];
                let text = format!(
                    "{}+{}",
                    members[a as usize].id, members[b as usize].id
                );
                (text, *owner)
            })
            .collect();
        pair_scope_order.sort_by(|a, b| a.0.cmp(&b.0));
        let pair_scope_order: Vec<OwnerKey> =
            pair_scope_order.into_iter().map(|(_, owner)| owner).collect();

        Ok(Space {
            id: space_id.to_string(),
            names: self.names.clone(),
            members,
            member_index,
            quantities,
            quantity_index,
            functions,
            function_index,
            criteria,
            criterion_index,
            env_assumptions,
            pairs,
            pair_order,
            pair_scope_order,
            pair_members,
            pair_lookup,
            settings,
            graph: std::sync::Arc::new(graph),
            registry: self.registry.clone(),
        })
    }

    // -- 装载期扩展 ---------------------------------------------------------

    fn run_load_time(
        &mut self,
        settings_raw: &Json,
        root: &[(String, Json)],
    ) -> Result<(Vec<Json>, Vec<Json>)> {
        let entries = settings_raw
            .get("load_time")
            .cloned()
            .unwrap_or(Json::Arr(Vec::new()));
        let list = match entries {
            Json::Arr(items) => items,
            Json::Null => Vec::new(),
            _ => {
                return Err(definition_error(
                    "BAD_SECTION",
                    "settings/load_time",
                    "load_time 必须是列表",
                ))
            }
        };
        let mut members_raw: Vec<Json> = root
            .iter()
            .find(|(key, _)| key == "members")
            .map(|(_, value)| value.as_arr().cloned().unwrap_or_default())
            .unwrap_or_default();
        let mut attributes_raw: Vec<Json> = root
            .iter()
            .find(|(key, _)| key == "attributes")
            .map(|(_, value)| value.as_arr().cloned().unwrap_or_default())
            .unwrap_or_default();

        for (index, entry) in list.iter().enumerate() {
            let where_ = format!("settings/load_time[{}]", index);
            let impl_json = match entry.get("impl") {
                Some(value) => value,
                None => {
                    return Err(definition_error(
                        "BAD_SECTION",
                        &where_,
                        "装载期扩展声明必须有 impl",
                    ))
                }
            };
            let implementation = self.parse_impl(impl_json, &format!("{}/impl", where_))?;
            let registration = match self.registry.get(&implementation.id, &implementation.version) {
                Some(registration) => registration.clone(),
                None => {
                    return Err(definition_error(
                        "EXTENSION_NOT_REGISTERED",
                        &format!("extension/{}@{}", implementation.id, implementation.version),
                        format!(
                            "扩展 {}@{} 没有注册",
                            implementation.id, implementation.version
                        ),
                    )
                    .with_suggestion("扩展的发现与装载归调用方"))
                }
            };
            let params = entry.get("params").cloned().unwrap_or(Json::obj());
            let params_text = crate::json::to_string(&params);
            let input = ext::CallInput {
                kind: ext::SIMSPACE_CALL_LOAD,
                time: 0.0,
                step: 0.0,
                macro_step: 0.0,
                target_ids: Vec::new(),
                member_a: Vec::new(),
                member_b: Vec::new(),
                target_kinds: Vec::new(),
                reads: Vec::new(),
                writes: Vec::new(),
                read_slots: Vec::new(),
                write_slots: Vec::new(),
                params: Some(params_text),
            };
            let mut call = ext::PreparedCall::from_input(input);
            let result = ext::invoke(&registration, &mut call);
            if result.status != ext::SIMSPACE_OK {
                return Err(extension_status_error(
                    result.status,
                    &format!("extension/{}", implementation.id),
                    result.message.as_deref(),
                    result.error.as_ref(),
                ));
            }
            let produced = result.result.unwrap_or(Json::obj());
            if let Some(items) = produced.get("members").and_then(|v| v.as_arr()) {
                members_raw.extend(items.iter().cloned());
            }
            if let Some(items) = produced.get("attributes").and_then(|v| v.as_arr()) {
                attributes_raw.extend(items.iter().cloned());
            }
            if let Some(vars) = produced.get("vars").and_then(|v| v.as_obj()) {
                for (member_id, member_vars) in vars {
                    for member in members_raw.iter_mut() {
                        if member.get("id").and_then(|v| v.as_str()) == Some(member_id.as_str()) {
                            let mut merged = member
                                .get("vars")
                                .and_then(|v| v.as_obj().cloned())
                                .unwrap_or_default();
                            if let Some(extra) = member_vars.as_obj() {
                                for (key, value) in extra {
                                    if let Some(slot) =
                                        merged.iter_mut().find(|(k, _)| k == key)
                                    {
                                        slot.1 = value.clone();
                                    } else {
                                        merged.push((key.clone(), value.clone()));
                                    }
                                }
                            }
                            member.set("vars", Json::Obj(merged));
                        }
                    }
                }
            }
        }
        Ok((members_raw, attributes_raw))
    }

    // -- 设置段 -------------------------------------------------------------

    fn parse_settings(&mut self, raw: &Json) -> Result<Settings> {
        let mut envs: Vec<EnvAssumption> = Vec::new();
        for (index, item) in array_of(raw, "env_assumptions", "settings")?
            .iter()
            .enumerate()
        {
            let loc = format!("settings/env_assumptions[{}]", index);
            let id = match item.get("id") {
                Some(value) => value.as_str().unwrap_or("").to_string(),
                None => {
                    return Err(definition_error("BAD_SECTION", &loc, "环境假设必须有 id"))
                }
            };
            envs.push(EnvAssumption {
                id,
                description: item
                    .get("description")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string(),
                members_accept: Vec::new(),
            });
        }

        let mut step_requests: Vec<StepRequest> = Vec::new();
        for (index, item) in array_of(raw, "step_requests", "settings")?
            .iter()
            .enumerate()
        {
            step_requests.push(self.parse_step_request(
                item,
                &format!("settings/step_requests[{}]", index),
            )?);
        }

        let budget_raw = match raw.get("budget") {
            Some(value) => value,
            None => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    "settings/budget",
                    "缺少预算:必须显式给出上限(步数/时长/调用次数)",
                )
                .with_suggestion("预算不许有默认值"))
            }
        };
        if !matches!(budget_raw, Json::Obj(_)) {
            return Err(definition_error(
                "BAD_SECTION",
                "settings/budget",
                "预算必须是对象",
            ));
        }
        let budget = Budget {
            max_steps: optional_int(budget_raw, "max_steps", "settings/budget")?,
            max_wall_seconds: optional_number(budget_raw, "max_wall_seconds", "settings/budget")?,
            max_extension_calls: optional_int(
                budget_raw,
                "max_extension_calls",
                "settings/budget",
            )?,
            max_substeps: optional_int(budget_raw, "max_substeps", "settings/budget")?,
        };
        if budget.is_empty() {
            return Err(definition_error(
                "MISSING_FIELD",
                "settings/budget",
                "预算至少要给出一条上限(max_steps / max_wall_seconds / max_extension_calls)",
            ));
        }

        let policy_raw = match raw.get("record_policy") {
            Some(value) => value,
            None => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    "settings/record_policy",
                    "缺少记录策略:U-4 未决,**不许写默认值**",
                )
                .with_suggestion("显式给出 {\"mode\": \"full|delta|sampled|key_events\", \"block_size\": N}"))
            }
        };
        if !matches!(policy_raw, Json::Obj(_)) {
            return Err(definition_error(
                "BAD_SECTION",
                "settings/record_policy",
                "记录策略必须是对象",
            ));
        }
        let mode = match policy_raw.get("mode") {
            Some(value) => value.as_str().unwrap_or("").to_string(),
            None => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    "settings/record_policy",
                    "记录策略必须显式给出 mode",
                ))
            }
        };
        if !["full", "delta", "sampled", "key_events"].contains(&mode.as_str()) {
            return Err(definition_error(
                "BAD_VALUE",
                "settings/record_policy/mode",
                format!("未知的记录策略:{}", mode),
            )
            .with_detail(crate::jobj! {
                "allowed" => Json::Arr(vec![
                    Json::from_str("full"), Json::from_str("delta"),
                    Json::from_str("sampled"), Json::from_str("key_events"),
                ]),
            }));
        }
        let block_size = required_int(policy_raw, "block_size", "settings/record_policy")?;
        if block_size <= 0 {
            return Err(definition_error(
                "BAD_VALUE",
                "settings/record_policy/block_size",
                "block_size 必须为正",
            ));
        }
        let mut sample_every: Option<usize> = None;
        if mode == "sampled" {
            let every = required_int(policy_raw, "sample_every", "settings/record_policy")?;
            if every <= 0 {
                return Err(definition_error(
                    "BAD_VALUE",
                    "settings/record_policy/sample_every",
                    "sample_every 必须为正",
                ));
            }
            sample_every = Some(every as usize);
        }
        let record_policy = RecordPolicy {
            mode,
            block_size: block_size as usize,
            sample_every,
        };

        let ledger_raw = match raw.get("read_ledger") {
            Some(value) => value,
            None => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    "settings/read_ledger",
                    "缺少读账阈值:U-5 未决,**不许写默认值**",
                )
                .with_suggestion("显式给出 {\"max_entries\": N}"))
            }
        };
        if !matches!(ledger_raw, Json::Obj(_)) {
            return Err(definition_error(
                "BAD_SECTION",
                "settings/read_ledger",
                "读账阈值必须是对象",
            ));
        }
        let max_entries = required_int(ledger_raw, "max_entries", "settings/read_ledger")?;
        if max_entries <= 0 {
            return Err(definition_error(
                "BAD_VALUE",
                "settings/read_ledger/max_entries",
                "max_entries 必须为正",
            ));
        }
        let read_ledger = ReadLedger {
            max_entries: max_entries as usize,
        };

        let contact = match raw.get("contact") {
            None | Some(Json::Null) => None,
            Some(value) => {
                if !matches!(value, Json::Obj(_)) || value.get("impl").is_none() {
                    return Err(definition_error(
                        "BAD_SECTION",
                        "settings/contact",
                        "接触定义必须有 impl",
                    ));
                }
                let implementation =
                    self.parse_impl(value.get("impl").unwrap(), "settings/contact/impl")?;
                let reads = self.parse_quantity_list(
                    value.get("reads").cloned().unwrap_or(Json::Arr(Vec::new())),
                    "settings/contact/reads",
                )?;
                Some(ContactSpec {
                    r#impl: implementation,
                    reads,
                })
            }
        };

        Ok(Settings {
            frame: raw.get("frame").cloned().unwrap_or(Json::obj()),
            env_assumptions: envs,
            step_requests,
            budget,
            record_policy,
            read_ledger,
            seed: raw.get("seed").and_then(|v| v.as_i64()),
            parallel: raw.get("parallel").cloned().unwrap_or(Json::obj()),
            contact,
            params: raw.get("params").cloned().unwrap_or(Json::obj()),
        })
    }

    fn parse_step_request(&self, item: &Json, where_: &str) -> Result<StepRequest> {
        if !matches!(item, Json::Obj(_)) {
            return Err(definition_error("BAD_SECTION", where_, "步长请求必须是对象"));
        }
        for key in ["from", "to", "max_step", "reason"] {
            if item.get(key).is_none() {
                return Err(definition_error(
                    "MISSING_FIELD",
                    where_,
                    format!("步长请求缺少 {}", key),
                ));
            }
        }
        let start = item.get("from").and_then(|v| v.as_f64());
        let end = item.get("to").and_then(|v| v.as_f64());
        let max_step = item.get("max_step").and_then(|v| v.as_f64());
        let (start, end, max_step) = match (start, end, max_step) {
            (Some(a), Some(b), Some(c)) => (a, b, c),
            _ => {
                return Err(definition_error(
                    "BAD_VALUE",
                    where_,
                    "步长请求的 from/to/max_step 必须是数值",
                ))
            }
        };
        if max_step <= 0.0 {
            return Err(definition_error(
                "BAD_VALUE",
                &format!("{}/max_step", where_),
                "步长上限必须为正",
            ));
        }
        if end <= start {
            return Err(definition_error(
                "BAD_VALUE",
                where_,
                "步长请求的区间必须 from < to",
            ));
        }
        Ok(StepRequest {
            start,
            end,
            max_step,
            reason: item
                .get("reason")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
        })
    }

    // -- 成员段 -------------------------------------------------------------

    fn parse_members(
        &mut self,
        raw: &[Json],
        env_map: &HashMap<String, EnvAssumption>,
    ) -> Result<(Vec<Member>, HashMap<String, u32>)> {
        let mut members: Vec<Member> = Vec::new();
        let mut index: HashMap<String, u32> = HashMap::new();
        for (position, item) in raw.iter().enumerate() {
            let where_ = format!("members[{}]", position);
            if !matches!(item, Json::Obj(_)) {
                return Err(definition_error("BAD_SECTION", &where_, "成员必须是对象"));
            }
            let id = match item.get("id").and_then(|v| v.as_str()) {
                Some(id) => id.to_string(),
                None => {
                    return Err(definition_error(
                        "MISSING_FIELD",
                        &where_,
                        "成员必须有 id(身份)",
                    ))
                }
            };
            if index.contains_key(&id) {
                return Err(definition_error(
                    "DUPLICATE_NAME",
                    &where_,
                    format!("成员 id 重名:{}", id),
                )
                .with_detail(crate::jobj! { "name" => Json::from_str(&id) }));
            }
            let pose = self.parse_pose(item.get("pose"), &format!("{}/pose", where_))?;
            let env_accept: Vec<String> = match item.get("env_accept") {
                None | Some(Json::Null) => Vec::new(),
                Some(Json::Arr(items)) => {
                    items.iter().map(|v| v.as_str().unwrap_or("").to_string()).collect()
                }
                Some(_) => {
                    return Err(definition_error(
                        "BAD_SECTION",
                        &format!("{}/env_accept", where_),
                        "env_accept 必须是列表",
                    ))
                }
            };
            for env_id in &env_accept {
                if !env_map.contains_key(env_id) {
                    let mut declared: Vec<String> = env_map.keys().cloned().collect();
                    declared.sort();
                    return Err(definition_error(
                        "UNKNOWN_ENV_ASSUMPTION",
                        &format!("{}/env_accept", where_),
                        format!("成员接受了未声明的环境假设:{}", env_id),
                    )
                    .with_detail(crate::jobj! {
                        "env" => Json::from_str(env_id),
                        "declared" => Json::Arr(declared.iter().map(|d| Json::from_str(d)).collect()),
                    }));
                }
            }
            let groups: Vec<String> = match item.get("groups") {
                None | Some(Json::Null) => Vec::new(),
                Some(Json::Arr(items)) => {
                    items.iter().map(|v| v.as_str().unwrap_or("").to_string()).collect()
                }
                Some(_) => {
                    return Err(definition_error(
                        "BAD_SECTION",
                        &format!("{}/groups", where_),
                        "groups 必须是列表",
                    ))
                }
            };
            let bounds = self.parse_bounds(item.get("bounds"), &format!("{}/bounds", where_))?;
            index.insert(id.clone(), members.len() as u32);
            members.push(Member {
                id,
                pose,
                env_accept,
                bounds,
                groups,
            });
        }
        Ok((members, index))
    }

    fn parse_pose(&self, raw: Option<&Json>, where_: &str) -> Result<Pose> {
        let raw = match raw {
            None | Some(Json::Null) => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    where_,
                    "成员必须有位姿(即使只是采样点)",
                )
                .with_suggestion("位姿是必填的(anatomy §2.4 第 3 条)"))
            }
            Some(value) => value,
        };
        if !matches!(raw, Json::Obj(_)) {
            return Err(definition_error("BAD_SECTION", where_, "位姿必须是对象"));
        }
        let position = match raw.get("position") {
            Some(value) => value,
            None => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    where_,
                    "位姿缺少 position",
                ))
            }
        };
        let position = match position.as_arr() {
            Some(items) if items.len() == 3 => {
                let mut out = [0.0f64; 3];
                for (index, item) in items.iter().enumerate() {
                    match item.as_f64() {
                        Some(value) => out[index] = value,
                        None => {
                            return Err(definition_error(
                                "BAD_VALUE",
                                &format!("{}/position", where_),
                                "position 必须是 3 个分量",
                            ))
                        }
                    }
                }
                out
            }
            _ => {
                return Err(definition_error(
                    "BAD_VALUE",
                    &format!("{}/position", where_),
                    "position 必须是 3 个分量",
                ))
            }
        };
        let orientation = match raw.get("orientation") {
            None | Some(Json::Null) => None,
            Some(value) => match value.as_arr() {
                Some(items) if items.len() == 4 => {
                    let mut out = [0.0f64; 4];
                    for (index, item) in items.iter().enumerate() {
                        match item.as_f64() {
                            Some(value) => out[index] = value,
                            None => {
                                return Err(definition_error(
                                    "BAD_VALUE",
                                    &format!("{}/orientation", where_),
                                    "orientation 必须是 4 个分量(四元数)",
                                ))
                            }
                        }
                    }
                    Some(out)
                }
                _ => {
                    return Err(definition_error(
                        "BAD_VALUE",
                        &format!("{}/orientation", where_),
                        "orientation 必须是 4 个分量(四元数)",
                    ))
                }
            },
        };
        Ok(Pose {
            position,
            orientation,
        })
    }

    fn parse_bounds(&self, raw: Option<&Json>, where_: &str) -> Result<Option<Bounds>> {
        match raw {
            None | Some(Json::Null) => Ok(None),
            Some(value) => {
                if !matches!(value, Json::Obj(_)) {
                    return Err(definition_error(
                        "BAD_SECTION",
                        where_,
                        "包围信息必须是对象",
                    ));
                }
                if value.get("center").is_none() || value.get("radius").is_none() {
                    return Err(definition_error(
                        "MISSING_FIELD",
                        where_,
                        "包围信息需要 center 与 radius",
                    ));
                }
                let center = match value.get("center").and_then(|v| v.as_arr()) {
                    Some(items) if items.len() == 3 => {
                        let mut out = [0.0f64; 3];
                        for (index, item) in items.iter().enumerate() {
                            match item.as_f64() {
                                Some(value) => out[index] = value,
                                None => {
                                    return Err(definition_error(
                                        "BAD_VALUE",
                                        &format!("{}/center", where_),
                                        "center 必须是 3 个分量",
                                    ))
                                }
                            }
                        }
                        out
                    }
                    _ => {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}/center", where_),
                            "center 必须是 3 个分量",
                        ))
                    }
                };
                let radius = match value.get("radius").and_then(|v| v.as_f64()) {
                    Some(radius) => radius,
                    None => {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}/radius", where_),
                            "包围信息的 center/radius 必须是数值",
                        ))
                    }
                };
                Ok(Some(Bounds { center, radius }))
            }
        }
    }

    // -- 量(成员变量 + 属性) ------------------------------------------------

    #[allow(clippy::type_complexity)]
    fn parse_quantities(
        &mut self,
        members: &[Member],
        member_index: &HashMap<String, u32>,
        members_raw: &[Json],
        attributes_raw: &[Json],
    ) -> Result<(
        Vec<QuantityDecl>,
        HashMap<QuantityKey, u32>,
        HashMap<OwnerKey, String>,
        Vec<(u32, u32)>,
        HashMap<(u32, u32), u32>,
    )> {
        let mut quantities: Vec<QuantityDecl> = Vec::new();
        let mut quantity_index: HashMap<QuantityKey, u32> = HashMap::new();
        let mut pairs: HashMap<OwnerKey, String> = HashMap::new();
        let mut pair_members: Vec<(u32, u32)> = Vec::new();
        let mut pair_lookup: HashMap<(u32, u32), u32> = HashMap::new();
        let mut seen_owners: HashSet<(QuantityKey, OwnerKey)> = HashSet::new();
        let member_count = members.len() as u64;

        for member_raw in members_raw {
            let mid = match member_raw.get("id").and_then(|v| v.as_str()) {
                Some(id) => id.to_string(),
                None => continue,
            };
            let member_slot = match member_index.get(&mid) {
                Some(index) => *index,
                None => continue,
            };

            if let Some(vars) = member_raw.get("vars").and_then(|v| v.as_obj()) {
                for (name, decl_raw) in vars {
                    let where_ = format!("members/{}/vars/{}", mid, name);
                    if !matches!(decl_raw, Json::Obj(_)) {
                        return Err(definition_error(
                            "BAD_SECTION",
                            &where_,
                            "成员变量声明必须是对象",
                        ));
                    }
                    let (owner, mode, target_id) = self.parse_owner(
                        decl_raw.get("owner"),
                        Some(&mid),
                        &where_,
                        members,
                        member_index,
                        &mut pair_members,
                        &mut pair_lookup,
                    )?;
                    let dim = self.parse_dim(decl_raw.get("dim"), &format!("{}/dim", where_))?;
                    let key = QuantityKey {
                        name: self.names.intern(name),
                        mode,
                    };
                    self.check_duplicate_quantity(
                        &quantity_index, &quantities, key, false, &where_,
                    )?;
                    self.check_new_instance(
                        &mut seen_owners,
                        key,
                        owner,
                        &where_,
                        members,
                    )?;
                    let initial = decl_raw
                        .get("value")
                        .and_then(Value::from_json)
                        .unwrap_or(Value::Num(0.0));
                    let qid = self.declare_quantity(
                        &mut quantities,
                        &mut quantity_index,
                        key,
                        dim,
                        decl_raw.get("writer").and_then(|v| v.as_str()),
                        decl_raw.get("keep").and_then(|v| v.as_bool()),
                        None,
                        false,
                        &where_,
                    )?;
                    let uid = owner_uid(member_count, &owner);
                    if matches!(initial, Value::Text(_)) {
                        quantities[qid as usize].text_kind = true;
                    }
                    quantities[qid as usize].initial_values.insert(uid, initial);
                    quantities[qid as usize].owners.push(owner);
                    if mode == Mode::Pair {
                        self.register_pair(&mut pairs, &owner, target_id.as_deref(), &where_)?;
                    }
                    let _ = member_slot;
                }
            }
            if let Some(attrs) = member_raw.get("attrs").and_then(|v| v.as_obj()) {
                for (name, decl_raw) in attrs {
                    let where_ = format!("members/{}/attrs/{}", mid, name);
                    if !matches!(decl_raw, Json::Obj(_)) {
                        return Err(definition_error(
                            "BAD_SECTION",
                            &where_,
                            "属性声明必须是对象",
                        ));
                    }
                    let (owner, mode, target_id) = self.parse_owner(
                        decl_raw.get("owner"),
                        Some(&mid),
                        &where_,
                        members,
                        member_index,
                        &mut pair_members,
                        &mut pair_lookup,
                    )?;
                    let dim = self.parse_dim(decl_raw.get("dim"), &format!("{}/dim", where_))?;
                    let key = QuantityKey {
                        name: self.names.intern(name),
                        mode,
                    };
                    self.check_duplicate_quantity(
                        &quantity_index, &quantities, key, true, &where_,
                    )?;
                    self.check_new_instance(
                        &mut seen_owners,
                        key,
                        owner,
                        &where_,
                        members,
                    )?;
                    let source = self.parse_source(decl_raw.get("source"), &where_)?;
                    let value = decl_raw
                        .get("value")
                        .and_then(Value::from_json)
                        .unwrap_or(Value::Num(0.0));
                    let qid = self.declare_quantity(
                        &mut quantities,
                        &mut quantity_index,
                        key,
                        dim,
                        None,
                        None,
                        Some(source),
                        true,
                        &where_,
                    )?;
                    let uid = owner_uid(member_count, &owner);
                    if matches!(value, Value::Text(_)) {
                        quantities[qid as usize].text_kind = true;
                    }
                    quantities[qid as usize].attribute_values.insert(uid, value);
                    quantities[qid as usize].owners.push(owner);
                    if mode == Mode::Pair {
                        self.register_pair(&mut pairs, &owner, target_id.as_deref(), &where_)?;
                    }
                }
            }
        }

        // 顶层『属性』段
        for (position, item) in attributes_raw.iter().enumerate() {
            let where_ = format!("attributes[{}]", position);
            if !matches!(item, Json::Obj(_)) {
                return Err(definition_error("BAD_SECTION", &where_, "属性必须是对象"));
            }
            let name = match item.get("name").and_then(|v| v.as_str()) {
                Some(name) => name.to_string(),
                None => {
                    return Err(definition_error("BAD_SECTION", &where_, "属性必须有 name"))
                }
            };
            let (owner, mode, target_id) = self.parse_owner(
                item.get("owner"),
                None,
                &where_,
                members,
                member_index,
                &mut pair_members,
                &mut pair_lookup,
            )?;
            let key = QuantityKey {
                name: self.names.intern(&name),
                mode,
            };
            self.check_duplicate_quantity(
                &quantity_index, &quantities, key, true, &where_,
            )?;
            self.check_new_instance(&mut seen_owners, key, owner, &where_, members)?;
            let dim = self.parse_dim(item.get("dim"), &format!("{}/dim", where_))?;
            let source = self.parse_source(item.get("source"), &where_)?;
            let value = item
                .get("value")
                .and_then(Value::from_json)
                .unwrap_or(Value::Num(0.0));
            let qid = self.declare_quantity(
                &mut quantities,
                &mut quantity_index,
                key,
                dim,
                None,
                None,
                Some(source),
                true,
                &where_,
            )?;
            let uid = owner_uid(member_count, &owner);
            if matches!(value, Value::Text(_)) {
                quantities[qid as usize].text_kind = true;
            }
            quantities[qid as usize].attribute_values.insert(uid, value);
            quantities[qid as usize].owners.push(owner);
            if mode == Mode::Pair {
                self.register_pair(&mut pairs, &owner, target_id.as_deref(), &where_)?;
            }
        }

        Ok((
            quantities,
            quantity_index,
            pairs,
            pair_members,
            pair_lookup,
        ))
    }

    #[allow(clippy::too_many_arguments)]
    fn declare_quantity(
        &mut self,
        quantities: &mut Vec<QuantityDecl>,
        quantity_index: &mut HashMap<QuantityKey, u32>,
        key: QuantityKey,
        dim: Option<Dimension>,
        writer: Option<&str>,
        keep: Option<bool>,
        source: Option<(String, String)>,
        is_attribute: bool,
        where_: &str,
    ) -> Result<u32> {
        let text = format!("{}@{}", self.names.get(key.name), key.mode.as_str());
        if let Some(qid) = quantity_index.get(&key).copied() {
            let existing = &quantities[qid as usize];
            if existing.dim.is_none() && dim.is_some() {
                quantities[qid as usize].dim = dim.clone();
                quantities[qid as usize].dim_text = dim.as_ref().map(|d| d.text().to_string());
            } else if let (Some(a), Some(b)) = (&existing.dim, &dim) {
                if !a.compatible_with(b) {
                    return Err(definition_error(
                        "DIMENSION_MISMATCH",
                        where_,
                        format!(
                            "同一个量 {} 被声明成了两种不相容的量纲:{} 与 {}",
                            text,
                            a.text(),
                            b.text()
                        ),
                    ));
                }
            }
            if let Some(writer) = writer {
                match &quantities[qid as usize].writer {
                    None => quantities[qid as usize].writer = Some(writer.to_string()),
                    Some(existing) if existing != writer => {
                        return Err(definition_error(
                            "WRITER_MISMATCH",
                            where_,
                            format!(
                                "同一个量 {} 被声明了两个写者:{} 与 {}",
                                text, existing, writer
                            ),
                        ))
                    }
                    Some(_) => {}
                }
            }
            if let Some(keep) = keep {
                match quantities[qid as usize].keep {
                    None => quantities[qid as usize].keep = Some(keep),
                    Some(existing) if existing != keep => {
                        return Err(definition_error(
                            "KEEP_MISMATCH",
                            where_,
                            format!("同一个量 {} 的『是否记录』声明不一致", text),
                        ))
                    }
                    Some(_) => {}
                }
            }
            if let Some(source) = source {
                match &quantities[qid as usize].source {
                    None => quantities[qid as usize].source = Some(source),
                    Some(existing) if *existing != source => {
                        return Err(definition_error(
                            "SOURCE_MISMATCH",
                            where_,
                            format!("同一个量 {} 被声明了两个来源", text),
                        ))
                    }
                    Some(_) => {}
                }
            }
            return Ok(qid);
        }
        let qid = quantities.len() as u32;
        quantities.push(QuantityDecl {
            key,
            dim: dim.clone(),
            dim_text: dim.as_ref().map(|d| d.text().to_string()),
            writer: writer.map(|w| w.to_string()),
            keep,
            source,
            is_attribute,
            text_kind: false,
            initial_values: HashMap::new(),
            attribute_values: HashMap::new(),
            owners: Vec::new(),
        });
        quantity_index.insert(key, qid);
        Ok(qid)
    }

    /// 同一个 (量名, 归属模式) **不能既是成员变量又是属性**(两个命名空间)。
    fn check_duplicate_quantity(
        &self,
        quantity_index: &HashMap<QuantityKey, u32>,
        quantities: &[QuantityDecl],
        key: QuantityKey,
        is_attribute: bool,
        where_: &str,
    ) -> Result<()> {
        if let Some(qid) = quantity_index.get(&key) {
            let decl = &quantities[*qid as usize];
            if decl.is_attribute != is_attribute {
                return Err(definition_error(
                    "DUPLICATE_QUANTITY",
                    where_,
                    format!(
                        "量 {} 重复声明",
                        format!("{}@{}", self.names.get(key.name), key.mode.as_str())
                    ),
                )
                .with_detail(crate::jobj! {
                    "quantity" => Json::from_str(&format!(
                        "{}@{}", self.names.get(key.name), key.mode.as_str()
                    )),
                }));
            }
        }
        Ok(())
    }

    fn check_new_instance(
        &self,
        seen: &mut HashSet<(QuantityKey, OwnerKey)>,
        key: QuantityKey,
        owner: OwnerKey,
        where_: &str,
        members: &[Member],
    ) -> Result<()> {
        if !seen.insert((key, owner)) {
            return Err(definition_error(
                "DUPLICATE_QUANTITY",
                where_,
                format!(
                    "量 {} 在归属键 {} 上重复声明",
                    format!("{}@{}", self.names.get(key.name), key.mode.as_str()),
                    owner_text_of(members, &owner)
                ),
            ));
        }
        Ok(())
    }

    fn register_pair(
        &self,
        pairs: &mut HashMap<OwnerKey, String>,
        owner: &OwnerKey,
        target_id: Option<&str>,
        where_: &str,
    ) -> Result<()> {
        let target_id = match target_id {
            Some(id) if !id.is_empty() => id.to_string(),
            _ => {
                return Err(definition_error(
                    "MISSING_TARGET_ID",
                    where_,
                    "成员对的归属键必须带一个**外部给定**的标识(A20)",
                )
                .with_suggestion("作用对象标识由外部给定且在批量内稳定;系统不现造"))
            }
        };
        if let Some(existing) = pairs.get(owner) {
            if existing != &target_id {
                return Err(definition_error(
                    "INCONSISTENT_TARGET_ID",
                    where_,
                    format!("同一个成员对给了两个标识:{} 与 {}", existing, target_id),
                ));
            }
        }
        pairs.insert(*owner, target_id);
        Ok(())
    }

    #[allow(clippy::too_many_arguments)]
    fn parse_owner(
        &mut self,
        raw: Option<&Json>,
        default_member: Option<&str>,
        where_: &str,
        members: &[Member],
        member_index: &HashMap<String, u32>,
        pair_members: &mut Vec<(u32, u32)>,
        pair_lookup: &mut HashMap<(u32, u32), u32>,
    ) -> Result<(OwnerKey, Mode, Option<String>)> {
        // 1) 归属键的形状
        enum Spec {
            Member(String),
            Pair(String, String),
        }
        let spec: Spec = match raw {
            None | Some(Json::Null) => match default_member {
                Some(member) => Spec::Member(member.to_string()),
                None => {
                    return Err(definition_error(
                        "MISSING_FIELD",
                        &format!("{}/owner", where_),
                        "必须有归属键(owner):一个成员 或 一对成员",
                    ))
                }
            },
            Some(Json::Str(text)) => Spec::Member(text.clone()),
            Some(value) if matches!(value, Json::Obj(_)) => {
                if let Some(pair) = value.get("pair") {
                    let items = pair.as_arr().cloned().unwrap_or_default();
                    if items.len() != 2 {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}/owner/pair", where_),
                            "pair 必须是两个成员 id",
                        ));
                    }
                    let a = items[0].as_str().unwrap_or("").to_string();
                    let b = items[1].as_str().unwrap_or("").to_string();
                    if a == b {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}/owner/pair", where_),
                            "成员对的两个成员不能相同",
                        ));
                    }
                    let target_id = value
                        .get("id")
                        .and_then(|v| v.as_str())
                        .map(|s| s.to_string());
                    return self.resolve_pair(
                        &a, &b, target_id, where_, member_index, pair_members, pair_lookup,
                    );
                }
                if let Some(member) = value.get("member").and_then(|v| v.as_str()) {
                    Spec::Member(member.to_string())
                } else {
                    return Err(definition_error(
                        "BAD_SECTION",
                        &format!("{}/owner", where_),
                        "owner 必须是 {member:…} 或 {pair: […], id:…}",
                    ));
                }
            }
            Some(_) => {
                return Err(definition_error(
                    "BAD_SECTION",
                    &format!("{}/owner", where_),
                    "owner 必须是字符串或对象",
                ))
            }
        };
        match spec {
            Spec::Member(id) => {
                let index = match member_index.get(&id) {
                    Some(index) => *index,
                    None => {
                        return Err(definition_error(
                            "UNKNOWN_MEMBER",
                            &format!("{}/owner", where_),
                            format!("归属键指向不存在的成员:{}", id),
                        )
                        .with_detail(crate::jobj! { "member" => Json::from_str(&id) }))
                    }
                };
                Ok((OwnerKey::member(index), Mode::Member, None))
            }
            Spec::Pair(a, b) => self.resolve_pair(
                &a, &b, None, where_, member_index, pair_members, pair_lookup,
            ),
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn resolve_pair(
        &self,
        a: &str,
        b: &str,
        target_id: Option<String>,
        where_: &str,
        member_index: &HashMap<String, u32>,
        pair_members: &mut Vec<(u32, u32)>,
        pair_lookup: &mut HashMap<(u32, u32), u32>,
    ) -> Result<(OwnerKey, Mode, Option<String>)> {
        let ia = match member_index.get(a) {
            Some(index) => *index,
            None => {
                return Err(definition_error(
                    "UNKNOWN_MEMBER",
                    &format!("{}/owner", where_),
                    format!("归属键指向不存在的成员:{}", a),
                )
                .with_detail(crate::jobj! { "member" => Json::from_str(a) }))
            }
        };
        let ib = match member_index.get(b) {
            Some(index) => *index,
            None => {
                return Err(definition_error(
                    "UNKNOWN_MEMBER",
                    &format!("{}/owner", where_),
                    format!("归属键指向不存在的成员:{}", b),
                )
                .with_detail(crate::jobj! { "member" => Json::from_str(b) }))
            }
        };
        // 成员对按 **id 字典序** 规范(与 Python 的 pair_owner 一致)
        let (x, y) = if a <= b { (ia, ib) } else { (ib, ia) };
        let index = match pair_lookup.get(&(x, y)) {
            Some(index) => *index,
            None => {
                let index = pair_members.len() as u32;
                pair_members.push((x, y));
                pair_lookup.insert((x, y), index);
                index
            }
        };
        Ok((OwnerKey::pair(index), Mode::Pair, target_id))
    }

    fn parse_dim(&self, raw: Option<&Json>, where_: &str) -> Result<Option<Dimension>> {
        match raw {
            None | Some(Json::Null) => Ok(None),
            Some(value) => {
                let text = value.as_str().unwrap_or("");
                units::parse_dimension(Some(text)).map_err(|err| {
                    definition_error("BAD_DIMENSION", where_, format!("量纲无法解析:{}", err))
                })
            }
        }
    }

    fn parse_source(&self, raw: Option<&Json>, where_: &str) -> Result<(String, String)> {
        let source = match raw {
            Some(value) if matches!(value, Json::Obj(_)) => value,
            _ => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    &format!("{}/source", where_),
                    "属性必须有来源(扩展身份 + 版本)",
                ))
            }
        };
        let id = source.get("id").and_then(|v| v.as_str());
        let version = source.get("version").and_then(|v| v.as_str());
        match (id, version) {
            (Some(id), Some(version)) => Ok((id.to_string(), version.to_string())),
            _ => Err(definition_error(
                "MISSING_FIELD",
                &format!("{}/source", where_),
                "属性必须有来源(扩展身份 + 版本)",
            )),
        }
    }

    // -- 函数段 -------------------------------------------------------------

    fn parse_functions(
        &mut self,
        root: &[(String, Json)],
        quantity_index: &HashMap<QuantityKey, u32>,
    ) -> Result<(Vec<FunctionDecl>, HashMap<String, u32>)> {
        let list = match root.iter().find(|(key, _)| key == "functions") {
            Some((_, Json::Arr(items))) => items.clone(),
            Some((_, Json::Null)) | None => Vec::new(),
            Some(_) => {
                return Err(definition_error(
                    "BAD_SECTION",
                    "functions",
                    "『函数』段必须是列表",
                ))
            }
        };
        let mut functions: Vec<FunctionDecl> = Vec::new();
        let mut index: HashMap<String, u32> = HashMap::new();
        for (position, item) in list.iter().enumerate() {
            let where_ = format!("functions[{}]", position);
            if !matches!(item, Json::Obj(_)) {
                return Err(definition_error("BAD_SECTION", &where_, "函数必须是对象"));
            }
            for key in ["id", "impl", "scope", "reads", "writes"] {
                if item.get(key).is_none() {
                    return Err(definition_error(
                        "MISSING_FIELD",
                        &where_,
                        format!("函数缺少 {}", key),
                    ));
                }
            }
            let id = item.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
            if index.contains_key(&id) {
                return Err(definition_error(
                    "DUPLICATE_NAME",
                    &where_,
                    format!("函数 id 重名:{}", id),
                ));
            }
            let implementation = self.parse_impl(item.get("impl").unwrap(), &format!("{}/impl", where_))?;
            let scope = self.parse_scope(item.get("scope").unwrap(), &format!("{}/scope", where_))?;
            let reads = self.parse_quantity_list(
                item.get("reads").cloned().unwrap_or(Json::Null),
                &format!("{}/reads", where_),
            )?;
            let writes = self.parse_quantity_list(
                item.get("writes").cloned().unwrap_or(Json::Null),
                &format!("{}/writes", where_),
            )?;
            let time_scope = self.parse_time_scope(
                item.get("time_scope"),
                &format!("{}/time_scope", where_),
            )?;
            let res = item.get("res").and_then(|v| v.as_str()).map(|s| s.to_string());
            let step_req = match item.get("step_req") {
                None | Some(Json::Null) => None,
                Some(value) => Some(self.parse_step_request(value, &format!("{}/step_req", where_))?),
            };
            let failure_policy = item
                .get("failure_policy")
                .and_then(|v| v.as_str())
                .unwrap_or("abort")
                .to_string();
            if !["abort", "continue"].contains(&failure_policy.as_str()) {
                return Err(definition_error(
                    "BAD_VALUE",
                    &format!("{}/failure_policy", where_),
                    format!("未知的失败策略:{}", failure_policy),
                )
                .with_detail(crate::jobj! {
                    "allowed" => Json::Arr(vec![
                        Json::from_str("abort"), Json::from_str("continue"),
                    ]),
                }));
            }
            index.insert(id.clone(), functions.len() as u32);
            let read_qids = reads
                .iter()
                .filter_map(|qkey| quantity_index.get(qkey).copied())
                .collect();
            let write_qids = writes
                .iter()
                .filter_map(|qkey| quantity_index.get(qkey).copied())
                .collect();
            functions.push(FunctionDecl {
                id,
                r#impl: implementation,
                scope,
                reads,
                writes,
                read_qids,
                write_qids,
                time_scope,
                res,
                step_req,
                failure_policy,
                params: item.get("params").cloned().unwrap_or(Json::obj()),
            });
        }
        Ok((functions, index))
    }

    fn parse_impl(&self, raw: &Json, where_: &str) -> Result<ImplRef> {
        if !matches!(raw, Json::Obj(_)) {
            return Err(definition_error(
                "MISSING_FIELD",
                where_,
                "实现引用必须有 id 与 version",
            ));
        }
        let id = raw.get("id").and_then(|v| v.as_str());
        let version = raw.get("version").and_then(|v| v.as_str());
        let (id, version) = match (id, version) {
            (Some(id), Some(version)) => (id.to_string(), version.to_string()),
            _ => {
                return Err(definition_error(
                    "MISSING_FIELD",
                    where_,
                    "实现引用必须有 id 与 version",
                ))
            }
        };
        let deployment = raw
            .get("deployment")
            .and_then(|v| v.as_str())
            .unwrap_or("inproc")
            .to_string();
        if !["inproc", "ipc", "remote"].contains(&deployment.as_str()) {
            return Err(definition_error(
                "BAD_VALUE",
                &format!("{}/deployment", where_),
                format!("未知的部署形态:{}", deployment),
            )
            .with_detail(crate::jobj! {
                "allowed" => Json::Arr(vec![
                    Json::from_str("inproc"), Json::from_str("ipc"), Json::from_str("remote"),
                ]),
            }));
        }
        Ok(ImplRef {
            id,
            version,
            deployment,
        })
    }

    fn parse_scope(&mut self, raw: &Json, where_: &str) -> Result<Scope> {
        if !matches!(raw, Json::Obj(_)) {
            return Err(definition_error("BAD_SECTION", where_, "作用域必须是对象"));
        }
        let kind_text = raw.get("kind").and_then(|v| v.as_str()).unwrap_or("member");
        let kind = Mode::parse(kind_text).ok_or_else(|| {
            definition_error(
                "BAD_VALUE",
                &format!("{}/kind", where_),
                format!("未知的作用对象类别:{}", kind_text),
            )
            .with_detail(crate::jobj! {
                "allowed" => Json::Arr(vec![
                    Json::from_str("member"), Json::from_str("pair"),
                ]),
            })
        })?;
        let predicate = raw.get("predicate").cloned().unwrap_or_else(|| {
            crate::jobj! { "op" => Json::from_str("always") }
        });
        let compiled = predicates::compile(&predicate, &mut self.names).map_err(|err| {
            definition_error(
                "BAD_PREDICATE",
                &format!("{}/predicate", where_),
                format!("作用域谓词不合法:{}", err),
            )
        })?;
        Ok(Scope {
            kind,
            predicate: compiled,
        })
    }

    fn parse_time_scope(
        &self,
        raw: Option<&Json>,
        where_: &str,
    ) -> Result<Vec<(f64, f64)>> {
        match raw {
            None | Some(Json::Null) => Ok(Vec::new()),
            Some(Json::Str(text)) if text == "always" => Ok(Vec::new()),
            Some(Json::Arr(items)) => {
                let mut out = Vec::new();
                for (index, item) in items.iter().enumerate() {
                    let items = item.as_arr().cloned().unwrap_or_default();
                    if items.len() != 2 {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}[{}]", where_, index),
                            "时间区间必须是 [from, to]",
                        ));
                    }
                    let start = items[0].as_f64();
                    let end = items[1].as_f64();
                    let (start, end) = match (start, end) {
                        (Some(a), Some(b)) => (a, b),
                        _ => {
                            return Err(definition_error(
                                "BAD_VALUE",
                                &format!("{}[{}]", where_, index),
                                "时间区间端点必须是数值",
                            ))
                        }
                    };
                    if end <= start {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}[{}]", where_, index),
                            "时间区间必须 from < to",
                        ));
                    }
                    out.push((start, end));
                }
                Ok(out)
            }
            Some(_) => Err(definition_error(
                "BAD_SECTION",
                where_,
                "时间作用域必须是区间列表或 'always'",
            )),
        }
    }

    fn parse_quantity_list(
        &mut self,
        raw: Json,
        where_: &str,
    ) -> Result<Vec<QuantityKey>> {
        let list = match raw {
            Json::Null => return Ok(Vec::new()),
            Json::Arr(items) => items,
            _ => {
                return Err(definition_error(
                    "BAD_SECTION",
                    where_,
                    "读集/写集必须是列表",
                ))
            }
        };
        let mut out: Vec<QuantityKey> = Vec::new();
        for (index, item) in list.iter().enumerate() {
            let loc = format!("{}[{}]", where_, index);
            let (name, mode) = match item {
                Json::Str(text) => (text.clone(), Mode::Member),
                Json::Obj(_) => {
                    let name = match item.get("name") {
                        Some(value) => value.as_str().unwrap_or("").to_string(),
                        None => {
                            return Err(definition_error(
                                "MISSING_FIELD",
                                &loc,
                                "读集/写集条目必须有 name",
                            ))
                        }
                    };
                    let mode_text = item
                        .get("mode")
                        .and_then(|v| v.as_str())
                        .unwrap_or("member");
                    let mode = Mode::parse(mode_text).ok_or_else(|| {
                        definition_error(
                            "BAD_VALUE",
                            &format!("{}/mode", loc),
                            format!("未知的归属模式:{}", mode_text),
                        )
                        .with_detail(crate::jobj! {
                            "allowed" => Json::Arr(vec![
                                Json::from_str("member"), Json::from_str("pair"),
                            ]),
                        })
                    })?;
                    (name, mode)
                }
                _ => {
                    return Err(definition_error(
                        "BAD_SECTION",
                        &loc,
                        "读集/写集条目必须是字符串或对象",
                    ))
                }
            };
            let key = QuantityKey {
                name: self.names.intern(&name),
                mode,
            };
            if out.contains(&key) {
                return Err(definition_error(
                    "DUPLICATE_ENTRY",
                    &loc,
                    format!(
                        "读集/写集里有重复项:{}@{}",
                        name,
                        mode.as_str()
                    ),
                ));
            }
            out.push(key);
        }
        Ok(out)
    }

    // -- 判据段 -------------------------------------------------------------

    fn parse_criteria(
        &mut self,
        root: &[(String, Json)],
    ) -> Result<(Vec<CriterionDecl>, HashMap<String, u32>)> {
        let list = match root.iter().find(|(key, _)| key == "criteria") {
            Some((_, Json::Arr(items))) => items.clone(),
            Some((_, Json::Null)) | None => Vec::new(),
            Some(_) => {
                return Err(definition_error(
                    "BAD_SECTION",
                    "criteria",
                    "『判据』段必须是列表",
                ))
            }
        };
        let mut criteria: Vec<CriterionDecl> = Vec::new();
        let mut index: HashMap<String, u32> = HashMap::new();
        for (position, item) in list.iter().enumerate() {
            let where_ = format!("criteria[{}]", position);
            if !matches!(item, Json::Obj(_)) {
                return Err(definition_error("BAD_SECTION", &where_, "判据必须是对象"));
            }
            for key in ["id", "impl", "reads", "window", "agg"] {
                if item.get(key).is_none() {
                    return Err(definition_error(
                        "MISSING_FIELD",
                        &where_,
                        format!("判据缺少 {}", key),
                    ));
                }
            }
            let id = item.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
            if index.contains_key(&id) {
                return Err(definition_error(
                    "DUPLICATE_NAME",
                    &where_,
                    format!("判据 id 重名:{}", id),
                ));
            }
            let implementation =
                self.parse_impl(item.get("impl").unwrap(), &format!("{}/impl", where_))?;
            let reads = self.parse_quantity_list(
                item.get("reads").cloned().unwrap_or(Json::Null),
                &format!("{}/reads", where_),
            )?;
            let window = self.parse_window(item.get("window").unwrap(), &format!("{}/window", where_))?;
            let agg = item.get("agg").and_then(|v| v.as_str()).unwrap_or("").to_string();
            if !["max", "min", "last", "mean", "percentile"].contains(&agg.as_str()) {
                return Err(definition_error(
                    "BAD_VALUE",
                    &format!("{}/agg", where_),
                    format!("未知的聚合方式:{}", agg),
                )
                .with_detail(crate::jobj! {
                    "allowed" => Json::Arr(vec![
                        Json::from_str("max"), Json::from_str("min"), Json::from_str("last"),
                        Json::from_str("mean"), Json::from_str("percentile"),
                    ]),
                }));
            }
            let params = item.get("params").cloned().unwrap_or(Json::obj());
            let threshold = match params.get("threshold") {
                None | Some(Json::Null) => None,
                Some(value) => {
                    if !matches!(value, Json::Obj(_)) || value.get("value").is_none() {
                        return Err(definition_error(
                            "BAD_SECTION",
                            &format!("{}/params/threshold", where_),
                            "threshold 必须写成 {'value':…, 'dim':…}",
                        ));
                    }
                    Some(value.clone())
                }
            };
            index.insert(id.clone(), criteria.len() as u32);
            criteria.push(CriterionDecl {
                id,
                r#impl: implementation,
                reads,
                window,
                agg,
                params,
                threshold,
            });
        }
        Ok((criteria, index))
    }

    fn parse_window(&self, raw: &Json, where_: &str) -> Result<Window> {
        let raw = match raw {
            Json::Str(text) => crate::jobj! { "kind" => Json::from_str(text) },
            Json::Obj(_) => raw.clone(),
            _ => {
                return Err(definition_error(
                    "BAD_SECTION",
                    where_,
                    "取值口径必须给出 kind(final/full/interval)",
                ))
            }
        };
        let kind = match raw.get("kind").and_then(|v| v.as_str()) {
            Some(kind) => kind.to_string(),
            None => {
                return Err(definition_error(
                    "BAD_SECTION",
                    where_,
                    "取值口径必须给出 kind(final/full/interval)",
                ))
            }
        };
        if !["final", "full", "interval"].contains(&kind.as_str()) {
            return Err(definition_error(
                "BAD_VALUE",
                &format!("{}/kind", where_),
                format!("未知的窗口:{}", kind),
            )
            .with_detail(crate::jobj! {
                "allowed" => Json::Arr(vec![
                    Json::from_str("final"), Json::from_str("full"), Json::from_str("interval"),
                ]),
            }));
        }
        let start = raw
            .get("from")
            .or_else(|| raw.get("start"))
            .and_then(|v| v.as_f64());
        let end = raw
            .get("to")
            .or_else(|| raw.get("end"))
            .and_then(|v| v.as_f64());
        if kind == "interval" && (start.is_none() || end.is_none()) {
            return Err(definition_error(
                "MISSING_FIELD",
                where_,
                "interval 窗口必须给出 from/to",
            ));
        }
        Ok(Window { kind, start, end })
    }

    // -- 命名与作用域 -------------------------------------------------------

    fn build_names(
        &self,
        members: &[Member],
        functions: &[FunctionDecl],
        criteria: &[CriterionDecl],
    ) -> Result<()> {
        let mut names: HashMap<String, String> = HashMap::new();
        let mut collisions: Vec<String> = Vec::new();
        for (kind, table) in [
            ("member", members.iter().map(|m| m.id.clone()).collect::<Vec<_>>()),
            (
                "function",
                functions.iter().map(|f| f.id.clone()).collect::<Vec<_>>(),
            ),
            (
                "criterion",
                criteria.iter().map(|c| c.id.clone()).collect::<Vec<_>>(),
            ),
        ] {
            for name in table {
                if names.contains_key(&name) {
                    collisions.push(format!("{}({} 与 {})", name, names[&name], kind));
                } else {
                    names.insert(name, kind.to_string());
                }
            }
        }
        if !collisions.is_empty() {
            collisions.sort();
            return Err(definition_error(
                "DUPLICATE_NAME",
                "<names>",
                format!("命名空间里重名:{}", collisions.join(", ")),
            )
            .with_suggestion("名字在空间内唯一;深层命名用点分(库.组件.端口)")
            .with_detail(crate::jobj! {
                "collisions" => Json::Arr(collisions.iter().map(|c| Json::from_str(c)).collect()),
            }));
        }
        Ok(())
    }

    // -- 写者唯一 + 读写集完整性 -------------------------------------------

    fn check_writers(
        &self,
        functions: &[FunctionDecl],
        quantities: &[QuantityDecl],
    ) -> Result<()> {
        let mut writers: HashMap<QuantityKey, Vec<String>> = HashMap::new();
        for function in functions {
            for qkey in &function.writes {
                writers.entry(*qkey).or_default().push(function.id.clone());
            }
        }
        let mut ids: Vec<usize> = (0..quantities.len()).collect();
        ids.sort_by_key(|index| (quantities[*index].key.name, quantities[*index].key.mode));
        for index in ids {
            let decl = &quantities[index];
            if decl.is_attribute {
                continue;
            }
            let mut who = writers.get(&decl.key).cloned().unwrap_or_default();
            who.sort();
            let text = format!("{}@{}", self.names.get(decl.key.name), decl.key.mode.as_str());
            if who.is_empty() {
                return Err(definition_error(
                    "NO_WRITER",
                    &format!("members/{}", self.names.get(decl.key.name)),
                    format!("成员变量 {} 没有写者", text),
                )
                .with_suggestion("成员变量必须有唯一写者;不变的量请声明成属性")
                .with_detail(crate::jobj! { "quantity" => Json::from_str(&text) }));
            }
            if who.len() > 1 {
                return Err(definition_error(
                    "DUPLICATE_WRITER",
                    &format!("members/{}", self.names.get(decl.key.name)),
                    format!("成员变量 {} 有多个写者:{}", text, who.join(", ")),
                )
                .with_detail(crate::jobj! {
                    "quantity" => Json::from_str(&text),
                    "writers" => Json::Arr(who.iter().map(|w| Json::from_str(w)).collect()),
                }));
            }
            if let Some(declared) = &decl.writer {
                if declared != &who[0] {
                    return Err(definition_error(
                        "WRITER_MISMATCH",
                        &format!("members/{}", self.names.get(decl.key.name)),
                        format!(
                            "成员变量 {} 声明的写者是 {},但实际写它的是 {}",
                            text, declared, who[0]
                        ),
                    )
                    .with_detail(crate::jobj! {
                        "declared" => Json::from_str(declared),
                        "actual" => Json::from_str(&who[0]),
                    }));
                }
            }
        }
        Ok(())
    }

    fn check_function_sets(
        &self,
        functions: &[FunctionDecl],
        quantity_index: &HashMap<QuantityKey, u32>,
        quantities: &[QuantityDecl],
    ) -> Result<()> {
        for function in functions {
            for qkey in &function.reads {
                if !quantity_index.contains_key(qkey) {
                    return Err(definition_error(
                        "UNDECLARED_READ",
                        &format!("functions/{}/reads", function.id),
                        format!(
                            "读集里有没声明的量:{}@{}",
                            self.names.get(qkey.name),
                            qkey.mode.as_str()
                        ),
                    )
                    .with_suggestion("读也要声明(写侧对账的另一半)")
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&format!(
                            "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                        )),
                    }));
                }
            }
            for qkey in &function.writes {
                if !quantity_index.contains_key(qkey) {
                    return Err(definition_error(
                        "UNDECLARED_WRITE",
                        &format!("functions/{}/writes", function.id),
                        format!(
                            "写集里有没声明的量:{}@{}",
                            self.names.get(qkey.name),
                            qkey.mode.as_str()
                        ),
                    )
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&format!(
                            "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                        )),
                    }));
                }
                let decl = &quantities[quantity_index[qkey] as usize];
                if decl.is_attribute {
                    return Err(definition_error(
                        "ATTRIBUTE_WRITE",
                        &format!("functions/{}/writes", function.id),
                        format!(
                            "属性只读,不能写:{}@{}",
                            self.names.get(qkey.name),
                            qkey.mode.as_str()
                        ),
                    )
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&format!(
                            "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                        )),
                    }));
                }
            }
            let pred_reads = match &function.scope.predicate {
                Pred::Always => Vec::new(),
                pred => pred.read_set(),
            };
            for qkey in &pred_reads {
                if !function.reads.contains(qkey) {
                    return Err(definition_error(
                        "PREDICATE_READ_NOT_DECLARED",
                        &format!("functions/{}/scope/predicate", function.id),
                        format!(
                            "作用域谓词读了没声明的量:{}@{}",
                            self.names.get(qkey.name),
                            qkey.mode.as_str()
                        ),
                    )
                    .with_suggestion("谓词读的量必须写进函数的读集")
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&format!(
                            "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                        )),
                    }));
                }
                if qkey.mode != function.scope.kind {
                    return Err(definition_error(
                        "PREDICATE_MODE_MISMATCH",
                        &format!("functions/{}/scope/predicate", function.id),
                        format!(
                            "作用域谓词读了 {}@{},与作用域类别({})不符",
                            self.names.get(qkey.name),
                            qkey.mode.as_str(),
                            function.scope.kind.as_str()
                        ),
                    )
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&format!(
                            "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                        )),
                        "scope_kind" => Json::from_str(function.scope.kind.as_str()),
                    }));
                }
            }
            // ★ **跨归属模式读**(ADR-0044):member 作用域的函数**不得**读 pair 级的量。
            //
            // 反方向**合法**:pair 作用域读 member 级量是"两片布局"的正常用法(见 `slot_plan`)。
            //
            // 为什么必须堵:member 作用域在运行期**拿不到** pair 级量 ⇒ 该槽的所有索引都是 `NONE`
            // ⇒ `ext::gather` 把 `NONE` 填成 **0.0** ⇒ 扩展拿到的是**静默的 0**,
            // 而真值不是 0 ⇒ 判据照样出"成立",**证据是错的**(ADR-0044 §子类 A)。
            //
            // 落点:**每个函数循环的最末尾**(在 `PREDICATE_MODE_MISMATCH` 之后)
            // ⇒ `load-predicate-mode-mismatch` 仍然报 `PREDICATE_MODE_MISMATCH`(逐字不变)。
            if function.scope.kind == Mode::Member {
                for qkey in &function.reads {
                    if qkey.mode == Mode::Pair {
                        return Err(definition_error(
                            "FUNCTION_READ_MODE_MISMATCH",
                            &format!("functions/{}/reads", function.id),
                            format!(
                                "member 作用域的函数读了 pair 级的量:{}@{}",
                                self.names.get(qkey.name),
                                qkey.mode.as_str()
                            ),
                        )
                        .with_suggestion(
                            "member 作用域拿不到 pair 级的量;要读它就把作用域改成 pair,或改读 member 级的量",
                        )
                        .with_detail(crate::jobj! {
                            "quantity" => Json::from_str(&format!(
                                "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                            )),
                            "scope_kind" => Json::from_str(function.scope.kind.as_str()),
                        }));
                    }
                }
            }
            // ★ **公式输入的量纲**(X2):`params.inputs.<变量>.dim` 声明的量纲
            //   必须与**那个量在定义层声明的量纲**是**同一个单位**。
            //   —— 公式把值按**它自己声明的单位**解释 ⇒ 单位差一个 10^k 就会算错。
            //   ⇒ 同一套机制(与判据阈值对读集量纲的检查同源):分类 `definition` · 码 `DIMENSION_MISMATCH`。
            if let Some(inputs) = function.params.get("inputs").and_then(|value| value.as_obj()) {
                for (variable, spec) in inputs.clone() {
                    let quantity_name = spec.get("quantity").and_then(|value| value.as_str());
                    let quantity_name = match quantity_name {
                        Some(name) => name,
                        None => continue,
                    };
                    let declared = match spec.get("dim").and_then(|value| value.as_str()) {
                        Some(text) => text,
                        None => continue,
                    };
                    let declared_dim = match crate::units::parse_dimension(Some(declared)) {
                        Ok(Some(dim)) => dim,
                        _ => continue,
                    };
                    // 找那个量在定义层声明的量纲(按名字 + 读集里的归属模式)
                    let mut found: Option<&QuantityDecl> = None;
                    for qkey in &function.reads {
                        if self.names.get(qkey.name) != quantity_name {
                            continue;
                        }
                        if let Some(qid) = quantity_index.get(qkey).copied() {
                            found = quantities.get(qid as usize);
                            break;
                        }
                    }
                    let decl = match found {
                        Some(decl) => decl,
                        None => continue,
                    };
                    let decl_dim = match &decl.dim {
                        Some(dim) => dim,
                        None => continue,
                    };
                    if !decl_dim.same_unit_as(&declared_dim) {
                        return Err(definition_error(
                            "DIMENSION_MISMATCH",
                            &format!("functions/{}/params/inputs/{}", function.id, variable),
                            format!(
                                "公式输入 {} 的量纲 {} 与 {} 在定义层声明的 {} 不是同一个单位",
                                variable,
                                declared_dim.text(),
                                quantity_name,
                                decl_dim.text()
                            ),
                        )
                        .with_suggestion("把公式输入的 dim 改成定义层声明的那个单位")
                        .with_detail(crate::jobj! {
                            "variable" => Json::from_str(&variable),
                            "quantity" => Json::from_str(quantity_name),
                            "declared_dim" => Json::from_str(declared_dim.text()),
                            "quantity_dim" => Json::from_str(decl_dim.text()),
                        }));
                    }
                }
            }
        }
        Ok(())
    }

    fn check_criterion_sets(
        &self,
        criteria: &[CriterionDecl],
        quantity_index: &HashMap<QuantityKey, u32>,
        quantities: &[QuantityDecl],
    ) -> Result<()> {
        for criterion in criteria {
            for qkey in &criterion.reads {
                if !quantity_index.contains_key(qkey) {
                    return Err(definition_error(
                        "UNDECLARED_READ",
                        &format!("criteria/{}/reads", criterion.id),
                        format!(
                            "读集里有没声明的量:{}@{}",
                            self.names.get(qkey.name),
                            qkey.mode.as_str()
                        ),
                    )
                    .with_detail(crate::jobj! {
                        "quantity" => Json::from_str(&format!(
                            "{}@{}", self.names.get(qkey.name), qkey.mode.as_str()
                        )),
                    }));
                }
            }
            if let Some(threshold) = &criterion.threshold {
                if let Some(dim_text) = threshold.get("dim").and_then(|v| v.as_str()) {
                    let threshold_dim = units::parse_dimension(Some(dim_text))
                        .map_err(|err| {
                            definition_error(
                                "BAD_DIMENSION",
                                &format!("criteria/{}/params/threshold", criterion.id),
                                format!("量纲无法解析:{}", err),
                            )
                        })?;
                    if let Some(threshold_dim) = threshold_dim {
                        for qkey in &criterion.reads {
                            let decl = &quantities[quantity_index[qkey] as usize];
                            let decl_dim = match &decl.dim {
                                Some(dim) => dim,
                                None => continue,
                            };
                            if !decl_dim.compatible_with(&threshold_dim) {
                                let quantity_text = format!(
                                    "{}@{}",
                                    self.names.get(qkey.name),
                                    qkey.mode.as_str()
                                );
                                return Err(definition_error(
                                    "DIMENSION_MISMATCH",
                                    &format!("criteria/{}/params/threshold", criterion.id),
                                    format!(
                                        "量纲不匹配:阈值 {} 与 {}({}) 不相容",
                                        threshold_dim.text(),
                                        quantity_text,
                                        decl_dim.text()
                                    ),
                                )
                                .with_suggestion("量纲只在定义层检查:请把单位改成相容的")
                                .with_detail(crate::jobj! {
                                    "threshold" => Json::from_str(threshold_dim.text()),
                                    "quantity" => Json::from_str(&quantity_text),
                                    "quantity_dim" => Json::from_str(decl_dim.text()),
                                }));
                            }
                        }
                    }
                }
            }
        }
        Ok(())
    }
}

// ---- 辅助 -------------------------------------------------------------------

fn array_of(raw: &Json, key: &str, where_: &str) -> Result<Vec<Json>> {
    match raw.get(key) {
        None | Some(Json::Null) => Ok(Vec::new()),
        Some(Json::Arr(items)) => Ok(items.clone()),
        Some(_) => Err(definition_error(
            "BAD_SECTION",
            &format!("{}/{}", where_, key),
            "必须是列表",
        )),
    }
}

fn required_int(raw: &Json, key: &str, where_: &str) -> Result<i64> {
    match raw.get(key) {
        None => Err(definition_error(
            "MISSING_FIELD",
            where_,
            format!("缺少 {}", key),
        )),
        Some(value) => value.as_i64().ok_or_else(|| {
            definition_error("BAD_VALUE", &format!("{}/{}", where_, key), format!("{} 必须是整数", key))
        }),
    }
}

fn optional_int(raw: &Json, key: &str, where_: &str) -> Result<Option<i64>> {
    match raw.get(key) {
        None | Some(Json::Null) => Ok(None),
        Some(value) => Ok(Some(value.as_i64().ok_or_else(|| {
            definition_error(
                "BAD_VALUE",
                &format!("{}/{}", where_, key),
                format!("{} 必须是整数", key),
            )
        })?)),
    }
}

fn optional_number(raw: &Json, key: &str, where_: &str) -> Result<Option<f64>> {
    match raw.get(key) {
        None | Some(Json::Null) => Ok(None),
        Some(value) => Ok(Some(value.as_f64().ok_or_else(|| {
            definition_error(
                "BAD_VALUE",
                &format!("{}/{}", where_, key),
                format!("{} 必须是数值", key),
            )
        })?)),
    }
}

/// 归属键的全局号(成员在前,成员对在后)。
fn owner_uid(member_count: u64, owner: &OwnerKey) -> u64 {
    match owner.mode {
        Mode::Member => owner.index as u64,
        Mode::Pair => member_count + owner.index as u64,
    }
}

/// 归属键的文本形式(装载期用:成员对的两半还没进空间)。
fn owner_text_of(members: &[Member], owner: &OwnerKey) -> String {
    match owner.mode {
        Mode::Member => members[owner.index as usize].id.clone(),
        Mode::Pair => format!("{}+{}", owner.index, owner.index),
    }
}

/// ABI 状态码 ⇒ 结构化错误(扩展自己报错时的口径)。
///
/// 扩展可以在 `error_json` 里给出**完整的结构化错误**(码 · 位置 · 原因 · 建议 · 细节);
/// 没给的话,内核按状态码补一个默认的。
pub fn extension_status_error(
    status: i32,
    location: &str,
    message: Option<&str>,
    detail_error: Option<&Json>,
) -> StructuredError {
    if let Some(detail) = detail_error {
        let code = detail
            .get("code")
            .and_then(|v| v.as_str())
            .unwrap_or("EXTENSION_ERROR")
            .to_string();
        let loc = detail
            .get("location")
            .and_then(|v| v.as_str())
            .unwrap_or(location)
            .to_string();
        let reason = detail
            .get("reason")
            .and_then(|v| v.as_str())
            .unwrap_or("扩展返回了错误")
            .to_string();
        let category = if status == ext::SIMSPACE_ERR_CRASH {
            crate::errors::CATEGORY_CRASH
        } else {
            crate::errors::CATEGORY_DEFINITION
        };
        let mut error = StructuredError::new(category, &code, &loc, reason);
        if let Some(suggestion) = detail.get("suggestion").and_then(|v| v.as_str()) {
            error = error.with_suggestion(suggestion);
        }
        if let Some(detail) = detail.get("detail") {
            error = error.with_detail(detail.clone());
        }
        if let Some(witness) = detail.get("witness") {
            error = error.with_witness(witness.clone());
        }
        return error;
    }
    let reason = message.unwrap_or("扩展返回了错误").to_string();
    match status {
        ext::SIMSPACE_ERR_UNDECLARED_READ => definition_error("UNDECLARED_READ", location, reason),
        ext::SIMSPACE_ERR_CROSS_TARGET_READ => {
            definition_error("CROSS_TARGET_READ", location, reason)
        }
        ext::SIMSPACE_ERR_MODE_MISMATCH => definition_error("MODE_MISMATCH", location, reason),
        ext::SIMSPACE_ERR_AMBIGUOUS_MEMBER => {
            definition_error("AMBIGUOUS_MEMBER", location, reason)
        }
        ext::SIMSPACE_ERR_NO_WINDOW_DATA => definition_error("NO_WINDOW_DATA", location, reason),
        ext::SIMSPACE_ERR_UNDECLARED_WRITE => {
            definition_error("UNDECLARED_WRITE", location, reason)
        }
        ext::SIMSPACE_ERR_CROSS_TARGET_WRITE => {
            definition_error("CROSS_TARGET_WRITE", location, reason)
        }
        ext::SIMSPACE_ERR_CRASH => crate::errors::crash_error("EXTENSION_ERROR", location, reason),
        ext::SIMSPACE_ERR_BAD_RESULT => definition_error("BAD_EXTENSION_RESULT", location, reason),
        ext::SIMSPACE_ERR_CRITERION_ERROR => {
            definition_error("CRITERION_ERROR", location, reason)
        }
        ext::SIMSPACE_ERR_BAD_CONCLUSION => {
            definition_error("BAD_CRITERION_RESULT", location, reason)
        }
        ext::SIMSPACE_ERR_MISSING_WITNESS => {
            definition_error("MISSING_WITNESS", location, reason)
        }
        ext::SIMSPACE_ERR_INCOMPLETE_WITNESS => {
            definition_error("INCOMPLETE_WITNESS", location, reason)
        }
        ext::SIMSPACE_ERR_WITNESS_OUTSIDE => {
            definition_error("WITNESS_OUTSIDE_READS", location, reason)
        }
        // 扩展自己发现数值坏了 ⇒ 返回非 0 状态(ADR-0041)。
        ext::SIMSPACE_ERR_NON_FINITE_VALUE => {
            definition_error("NON_FINITE_VALUE", location, reason)
        }
        _ => definition_error("BAD_EXTENSION_RESULT", location, reason),
    }
}

// ---- 单元测试(白盒) ----------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    /// 白盒 3(原 Python `test_colon_is_taken_at_the_first_occurrence`):
    /// 作用对象标识里带冒号**不许被截断** ⇒ `:` 取第一个。
    #[test]
    fn colon_is_taken_at_the_first_occurrence() {
        let (name, mode, target) =
            parse_override_key("gap@member:urn:face:03", "<request>/params").expect("键是合法的");
        assert_eq!(name, "gap");
        assert_eq!(mode, Mode::Member);
        assert_eq!(target, "urn:face:03");
    }

    /// 白盒 4(原 Python `test_at_is_taken_at_the_last_occurrence`):
    /// 量名里带 `@`**不许被截断** ⇒ `@` 取最后一个。
    #[test]
    fn at_is_taken_at_the_last_occurrence() {
        let (name, mode, target) =
            parse_override_key("we@ird@pair:face_01", "<request>/params").expect("键是合法的");
        assert_eq!(name, "we@ird");
        assert_eq!(mode, Mode::Pair);
        assert_eq!(target, "face_01");
    }

    /// 键缺了量名或归属模式 ⇒ 结构化错误(不是静默放过)。
    #[test]
    fn malformed_key_is_rejected() {
        for key in [
            "nominal_gap",
            "nominal_gap:face_01",
            "@pair:face_01",
            "gap@weird:face_01",
        ] {
            let err = parse_override_key(key, "<request>/params")
                .expect_err("坏键必须被拒");
            assert_eq!(err.code, "OVERRIDE_BAD_KEY", "键 {}", key);
        }
    }
}
