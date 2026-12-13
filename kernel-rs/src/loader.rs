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
//!
//! ★ **输入源**(M1 · [ADR-0059](../../docs/adr/0059-input-source-slot.md)):
//! **顶层段不加**(五段白名单是契约,`conformance/snapshots/` 逐字钉着它)
//! ⇒ 输入源写在**属性条目**里,用**可选**的 `kind: "input"` 标注
//! ⇒ **不写 `kind` 的属性行为逐字不变**(纯增 · 零破坏)。
//! 语义:外部给定 · 只读 · **不需要写者** · 能进读集 · 不参与依赖图。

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

/// **输入源**的标注值(属性条目上的 `kind` 字段)—— ADR-0059。
///
/// `kind: "input"` ⇒ 这个量是**输入源**:外部给定、只读、不需要写者。
pub const INPUT_SOURCE_KIND: &str = "input";

pub fn load_space(
    definition: &Json,
    registry: &Registry,
    space_id: &str,
) -> Result<Space> {
    let mut loader = Loader {
        registry,
        names: NameTable::default(),
        diagnostics: Vec::new(),
        input_sources: HashSet::new(),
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
    /// **输入源**的量键集合(ADR-0059)—— 装载期用来判"写了输入源"。
    ///
    /// ★ **只在装载期用**:`QuantityDecl` 没有新增字段(不动数据模型 ⇒ 既有空间逐字不变)
    /// ⇒ 输入源在**运行期**与属性同形(只读常量)。⇒ "输入 vs 常量"的区分落在**定义层**。
    input_sources: HashSet<QuantityKey>,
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
        let (mut members, member_index) = self.parse_members(&members_raw, &env_map)?;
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
        let (mut functions, mut function_index) = self.parse_functions(root, &quantity_index)?;
        let (criteria, criterion_index) = self.parse_criteria(root)?;

        // ★ **装载期执行挂接**(第四层:零件接口 / 类型)
        //   成员声明了类型 ⇒ 按绑定表**自动生成**函数声明 ⇒ 与手写函数**合并**进同一张表。
        //   ⇒ 合并之后,依赖图 / 写者唯一 / 层冲突的**既有检查照常生效**
        //     (写同一个量 ⇒ `DUPLICATE_WRITER` 必红 · 成环 ⇒ `DEPENDENCY_CYCLE` 必红)。
        //   ⇒ 不写 `type` 的成员**不挂任何东西** ⇒ **现有空间逐字节不变**;
        //     空间还可以用 `settings.auto_attach: false` 整个关掉。
        let attached = self.attach_functions(
            raw_settings,
            &members_raw,
            &mut members,
            &member_index,
            &quantities,
            &quantity_index,
            &pairs,
            &pair_members,
            &functions,
        )?;
        for function in attached {
            function_index.insert(function.id.clone(), functions.len() as u32);
            functions.push(function);
        }

        // 5) 命名与作用域:重名 ⇒ 确定诊断
        self.build_names(&members, &functions, &criteria)?;

        // 6) 读写集完整性 → 依赖图 → 写者唯一 → 层冲突
        self.check_function_sets(&functions, &quantity_index, &quantities)?;
        self.check_criterion_sets(&criteria, &quantity_index, &quantities)?;
        let graph = DependencyGraph::build(&functions, &self.names)?;
        // ★ **接触扩展的写集也算"写者"**：接触结果落成状态量 ⇒ 那些对级量有写者
        //   （否则装载期会报 NO_WRITER ⇒ 声明了也写不进去）。
        let contact_writes: Vec<QuantityKey> = settings
            .contact
            .as_ref()
            .map(|spec| spec.writes.clone())
            .unwrap_or_default();
        self.check_writers(&functions, &quantities, &contact_writes)?;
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
                let writes = self.parse_quantity_list(
                    value.get("writes").cloned().unwrap_or(Json::Arr(Vec::new())),
                    "settings/contact/writes",
                )?;
                Some(ContactSpec {
                    r#impl: implementation,
                    reads,
                    writes,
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
                    // ★ **成员变量不许标成输入源**(ADR-0059):变量 = 状态 = 有唯一写者;
                    //   输入源 = 外部给定的只读量 ⇒ 二者互斥 ⇒ 标错了就当场报错(不静默忽略)。
                    if decl_raw.get("kind").is_some() {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &format!("{}/kind", where_),
                            "成员变量不能标成输入源",
                        )
                        .with_suggestion(
                            "输入源是外部给定的只读量(写在属性条目上);成员变量要有唯一写者",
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
                    // ★ **输入源标注**(ADR-0059):`kind: "input"` ⇒ 外部给定的只读量。
                    let is_input = parse_attr_kind(decl_raw.get("kind"), &where_)?;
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
                    if is_input {
                        self.input_sources.insert(key);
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
            // ★ **输入源标注**(ADR-0059):`kind: "input"` ⇒ 外部给定的只读量。
            let is_input = parse_attr_kind(item.get("kind"), &where_)?;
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
            if is_input {
                self.input_sources.insert(key);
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
        contact_writes: &[QuantityKey],
    ) -> Result<()> {
        let mut writers: HashMap<QuantityKey, Vec<String>> = HashMap::new();
        for function in functions {
            for qkey in &function.writes {
                writers.entry(*qkey).or_default().push(function.id.clone());
            }
        }
        // ★ 接触扩展(`settings.contact`)也是写者 ⇒ 接触结果能落成状态量。
        for qkey in contact_writes {
            writers
                .entry(*qkey)
                .or_default()
                .push("settings/contact".to_string());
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
                // ★ **输入源不可被写**(ADR-0059):输入源是**外部给定**的量
                //   ⇒ 它不是"某个行为写的量" ⇒ 任何行为写它都是错的 ⇒ 装载期必红。
                //   (落点在 `ATTRIBUTE_WRITE` **之前** ⇒ 输入源报的是**更具体**的码。)
                if self.input_sources.contains(qkey) {
                    return Err(definition_error(
                        "INPUT_SOURCE_WRITE",
                        &format!("functions/{}/writes", function.id),
                        format!(
                            "输入源只读,不能写:{}@{}",
                            self.names.get(qkey.name),
                            qkey.mode.as_str()
                        ),
                    )
                    .with_suggestion(
                        "输入源是外部给定的量;要让它随行为变化,就把它声明成成员变量(有唯一写者)",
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

    // ==================================================================
    // 装载期执行挂接(第四层:零件接口 / 类型层)
    // ==================================================================
    //
    // ★ **这一节解决什么**:ADR-0055 的零件接口/类型层原本是**数据 + 机检**
    //   ⇒「零件声明类型 ⇒ 库条目自动挂上」只是**示意**,零件仍要手写 `functions[]`。
    //   ⇒ 本节把它变成**装载期真的执行**:成员**声明了类型** ⇒ 查绑定表
    //   (`crate::interfaces::BINDINGS`,`models/interfaces.json` 的 Rust 孪生)
    //   ⇒ 按该类型可用的库条目**自动生成函数声明**(作用域 / 谓词 / 读写集
    //   按「接口需求」填)⇒ 与空间里**手写**的函数**合并**进同一张表。
    //
    // ★ **纪律(不可绕过)**:
    //   - **不改扩展 C ABI / 不改三动作与装载两阶段的既有语义**:
    //     挂接只是**装载期多生成几条函数声明** ⇒ 运行期调用协议一字未动;
    //   - **ADR-0057 的两条硬边界照常生效**(挂接**不绕过**):
    //     写集不相交即可共存 · **写同一个量 ⇒ `DUPLICATE_WRITER` 必红**
    //     · **成环 ⇒ `DEPENDENCY_CYCLE` 必红**
    //     ⇒ 因为生成的函数与手写函数**合并进同一张表** ⇒ 依赖图 / 写者唯一
    //     的既有检查**照常**跑在合并后的表上;
    //   - **默认不改变任何现有空间的行为**:不写 `type` 的成员**不挂任何东西**;
    //     空间还可以用 `settings.auto_attach: false` 整个关掉。
    //
    // ★ **挂接的判据(缺一即红 —— 不做"静默少挂")**:
    //   - 类型 id 必须在接口表里(否则 `UNKNOWN_PART_TYPE`);
    //   - 绑定表里的条目必须在库清单里、且必须是**函数**(否则 `ATTACH_ENTRY_MISSING`);
    //   - 成员级条目:声明该类型的**每个成员**都必须拥有该条目的全部成员级量
    //     (否则 `ATTACH_INTERFACE_INCOMPLETE` ⇒ 点名缺哪个量);
    //   - 对级条目:空间里必须存在**满足接口需求的成员对**
    //     (否则 `ATTACH_NO_TARGET_PAIR` ⇒ 点名缺哪个量);
    //   - 与手写函数**写集重叠** ⇒ `DUPLICATE_WRITER`(点名是哪个已有函数)。

    /// 挂接开关的设置键(空间级):`settings.auto_attach`。
    ///
    /// * 缺省 ⇒ **开**(但只有**声明了类型**的成员才会挂东西 ⇒ 现有空间不受影响);
    /// * `false` ⇒ **关**(整个空间不挂接)。
    pub const AUTO_ATTACH_KEY: &str = "auto_attach";

    /// 自动挂接生成的函数 id 前缀(便于人一眼看出"这条函数是挂接来的")。
    pub const ATTACH_ID_PREFIX: &str = "attach.";

    /// 挂接给声明类型的成员加的**分组标记**(谓词 `in_group` 用它圈定作用对象)。
    pub const ATTACH_GROUP_PREFIX: &str = "attach:";

    /// 装载期执行挂接:返回**新生成**的函数声明(手写的不动)。
    #[allow(clippy::too_many_arguments)]
    fn attach_functions(
        &mut self,
        raw_settings: &Json,
        members_raw: &[Json],
        members: &mut Vec<Member>,
        member_index: &HashMap<String, u32>,
        quantities: &[QuantityDecl],
        quantity_index: &HashMap<QuantityKey, u32>,
        pairs: &HashMap<OwnerKey, String>,
        pair_members: &[(u32, u32)],
        hand_written: &[FunctionDecl],
    ) -> Result<Vec<FunctionDecl>> {
        // ---- 0) 开关 --------------------------------------------------------
        let enabled = match raw_settings.get(Loader::AUTO_ATTACH_KEY) {
            None | Some(Json::Null) => true,
            Some(Json::Bool(flag)) => *flag,
            Some(_) => {
                return Err(definition_error(
                    "BAD_VALUE",
                    &format!("settings/{}", Loader::AUTO_ATTACH_KEY),
                    "auto_attach 必须是布尔值(true / false)",
                ))
            }
        };
        if !enabled {
            return Ok(Vec::new());
        }

        // ---- 1) 收集类型承诺(一个成员可承诺**多个类型**;每个类型可只承诺**部分条目**)--
        let mut declarations: Vec<TypeDeclaration> = Vec::new();
        for item in members_raw.iter() {
            let member_id = match item.get("id").and_then(|v| v.as_str()) {
                Some(id) => id.to_string(),
                None => continue,
            };
            let promises = match declared_part_types(item, &member_id)? {
                Some(list) => list,
                None => continue,
            };
            let member = match member_index.get(&member_id) {
                Some(index) => *index,
                None => continue,
            };
            for promise in promises {
                let type_id = promise.type_id;
                if !crate::interfaces::is_known_type(&type_id) {
                    let mut known: Vec<String> = crate::interfaces::INTERFACES
                        .iter()
                        .map(|itf| itf.id.to_string())
                        .collect();
                    known.sort();
                    return Err(definition_error(
                        "UNKNOWN_PART_TYPE",
                        &format!("members/{}/type", member_id),
                        format!("未知的零件类型:{}", type_id),
                    )
                    .with_suggestion(format!("类型表只有:{}", known.join(", ")))
                    .with_detail(crate::jobj! {
                        "member" => Json::from_str(&member_id),
                        "type" => Json::from_str(&type_id),
                        "known" => Json::Arr(known.iter().map(|k| Json::from_str(k)).collect()),
                    }));
                }
                // ★ 承诺的条目必须**属于这个类型**(否则红:不许承诺类型表里没有的条目)
                if let Some(entries) = &promise.entries {
                    let known: Vec<String> = crate::interfaces::bindings_for(&type_id)
                        .iter()
                        .map(|binding| binding.ref_text())
                        .collect();
                    for entry in entries {
                        if !known.iter().any(|item| item == entry) {
                            return Err(definition_error(
                                "ATTACH_ENTRY_UNKNOWN",
                                &format!("members/{}/type", member_id),
                                format!(
                                    "类型 {} 没有绑定条目 {} ⇒ 不能承诺它",
                                    type_id, entry
                                ),
                            )
                            .with_suggestion(format!(
                                "类型 {} 可承诺的条目:{}",
                                type_id,
                                known.join(", ")
                            ))
                            .with_detail(crate::jobj! {
                                "member" => Json::from_str(&member_id),
                                "type" => Json::from_str(&type_id),
                                "entry" => Json::from_str(entry),
                                "known" => Json::Arr(known.iter().map(|k| Json::from_str(k)).collect()),
                            }));
                        }
                    }
                }
                // 同一个成员对同一个类型只承诺一次(重复写不改变语义)
                if declarations
                    .iter()
                    .any(|declaration| declaration.member == member && declaration.type_id == type_id)
                {
                    continue;
                }
                declarations.push(TypeDeclaration {
                    member,
                    member_id: member_id.clone(),
                    type_id,
                    entries: promise.entries,
                });
            }
        }
        if declarations.is_empty() {
            return Ok(Vec::new());
        }

        // ---- 2) 按类型分组(声明顺序 ⇒ 报错顺序稳定)------------------------
        let mut type_order: Vec<String> = Vec::new();
        for declaration in &declarations {
            if !type_order.contains(&declaration.type_id) {
                type_order.push(declaration.type_id.clone());
            }
        }

        // ---- 3) 逐类型逐条目生成函数声明 ------------------------------------
        let mut generated: Vec<FunctionDecl> = Vec::new();
        for type_id in &type_order {
            for binding in crate::interfaces::bindings_for(type_id) {
                // ★ **承诺了该条目的成员**(ADR-0060):承诺整个类型 ⇒ 全部条目;
                //   只承诺部分条目 ⇒ 只有列出的条目挂得到。
                let members_of_type: Vec<u32> = declarations
                    .iter()
                    .filter(|declaration| &declaration.type_id == type_id)
                    .filter(|declaration| match &declaration.entries {
                        None => true,
                        Some(entries) => entries.iter().any(|item| item == &binding.ref_text()),
                    })
                    .map(|declaration| declaration.member)
                    .collect();
                if members_of_type.is_empty() {
                    // 没人承诺这个条目 ⇒ 不生成函数(不生成"空挂接")
                    continue;
                }
                let entry = match crate::fixtures::library_entry(binding.entry_id, binding.entry_version) {
                    Some(entry) => entry,
                    None => {
                        return Err(definition_error(
                            "ATTACH_ENTRY_MISSING",
                            &format!("members/{}/type", type_id),
                            format!(
                                "类型 {} 绑定的库条目 {}@{} 不在库清单里",
                                type_id, binding.entry_id, binding.entry_version
                            ),
                        )
                        .with_detail(crate::jobj! {
                            "type" => Json::from_str(type_id),
                            "entry" => Json::from_str(&binding.ref_text()),
                        }))
                    }
                };
                if entry.kind != crate::ext::SIMSPACE_CALL_FUNCTION {
                    return Err(definition_error(
                        "ATTACH_ENTRY_KIND",
                        &format!("members/{}/type", type_id),
                        format!(
                            "类型 {} 绑定的库条目 {}@{} 不是函数(不能挂接)",
                            type_id, binding.entry_id, binding.entry_version
                        ),
                    ));
                }
                let function = match entry.scope {
                    "member" => self.attach_member_function(
                        type_id,
                        &entry,
                        &members_of_type,
                        members,
                        quantities,
                        quantity_index,
                    )?,
                    "pair" => self.attach_pair_function(
                        type_id,
                        &entry,
                        &members_of_type,
                        &declarations,
                        members,
                        quantities,
                        quantity_index,
                        pairs,
                        pair_members,
                    )?,
                    other => {
                        return Err(definition_error(
                            "ATTACH_ENTRY_SCOPE",
                            &format!("members/{}/type", type_id),
                            format!(
                                "类型 {} 绑定的库条目 {}@{} 的作用域是 {},不能挂接(只支持 member / pair)",
                                type_id, binding.entry_id, binding.entry_version, other
                            ),
                        ))
                    }
                };
                // ★ 与**手写**函数写集重叠 ⇒ `DUPLICATE_WRITER`(点名是哪个已有函数)
                if let Some(conflict) = find_write_conflict(&function, hand_written) {
                    return Err(definition_error(
                        "DUPLICATE_WRITER",
                        &format!("functions/{}", function.id),
                        format!(
                            "自动挂接的函数({} · 类型 {})与空间里手写的函数 {} 写同一个量 {}@{}",
                            function.id,
                            type_id,
                            conflict.0,
                            self.names.get(conflict.1.name),
                            conflict.1.mode.as_str()
                        ),
                    )
                    .with_suggestion("写者唯一(ADR-0057):要合并贡献请折进一个函数 + 一步延迟")
                    .with_detail(crate::jobj! {
                        "attached_function" => Json::from_str(&function.id),
                        "type" => Json::from_str(type_id),
                        "handwritten_function" => Json::from_str(conflict.0),
                        "quantity" => Json::from_str(&format!(
                            "{}@{}",
                            self.names.get(conflict.1.name),
                            conflict.1.mode.as_str()
                        )),
                    }));
                }
                generated.push(function);
            }
        }
        Ok(generated)
    }

    /// **成员级**条目 ⇒ 生成一条 member 作用域的函数声明。
    #[allow(clippy::too_many_arguments)]
    fn attach_member_function(
        &mut self,
        type_id: &str,
        entry: &crate::fixtures::LibraryEntry,
        members_of_type: &[u32],
        members: &mut Vec<Member>,
        quantities: &[QuantityDecl],
        quantity_index: &HashMap<QuantityKey, u32>,
    ) -> Result<FunctionDecl> {
        let where_ = format!("members/{}/type", type_id);
        // ---- 读集 / 写集(归属模式来自**类型量表**)---------------------------
        let reads = self.attach_quantity_list(type_id, entry.reads.unwrap_or(&[]), &where_)?;
        let writes = self.attach_quantity_list(type_id, entry.writes.unwrap_or(&[]), &where_)?;
        // ---- 接口需求:声明该类型的每个成员都必须拥有这些量 -----------------
        for member in members_of_type {
            for qkey in reads.iter().chain(writes.iter()) {
                let owner = OwnerKey::member(*member);
                if !owns_quantity(quantities, quantity_index, *qkey, &owner) {
                    let text = format!(
                        "{}@{}",
                        self.names.get(qkey.name),
                        qkey.mode.as_str()
                    );
                    let member_id = members[*member as usize].id.clone();
                    return Err(definition_error(
                        "ATTACH_INTERFACE_INCOMPLETE",
                        &format!("members/{}/vars", member_id),
                        format!(
                            "成员 {} 声明了类型 {},但没有声明量 {} ⇒ 条目 {}@{} 的接口需求不满足",
                            member_id,
                            type_id,
                            text,
                            entry.id,
                            entry.version
                        ),
                    )
                    .with_suggestion("补齐该量(成员变量或属性),或去掉这个类型的声明")
                    .with_detail(crate::jobj! {
                        "member" => Json::from_str(&member_id),
                        "type" => Json::from_str(type_id),
                        "entry" => Json::from_str(&format!("{}@{}", entry.id, entry.version)),
                        "quantity" => Json::from_str(&text),
                    }));
                }
                // 写集里的量必须是**成员变量**(属性只读)
                if writes.contains(qkey) {
                    if let Some(qid) = quantity_index.get(qkey) {
                        if quantities[*qid as usize].is_attribute {
                            let text = format!(
                                "{}@{}",
                                self.names.get(qkey.name),
                                qkey.mode.as_str()
                            );
                            let member_id = members[*member as usize].id.clone();
                            return Err(definition_error(
                                "ATTACH_INTERFACE_INCOMPLETE",
                                &format!("members/{}/attrs", member_id),
                                format!(
                                    "条目 {}@{} 要写 {},但它在成员 {} 上是属性(只读)",
                                    entry.id, entry.version, text, member_id
                                ),
                            ));
                        }
                    }
                }
            }
        }
        // ---- 谓词:只作用在**承诺了该条目**的成员上 -------------------------
        //   ★ 分组名带**条目 id**(ADR-0060):同一个类型里,承诺不同条目的成员
        //     必须落进**不同的组** ⇒ 否则"只承诺部分条目"会串味。
        let group = format!("{}{}.{}", Loader::ATTACH_GROUP_PREFIX, type_id, entry.id);
        for member in members_of_type {
            let member_id = members[*member as usize].id.clone();
            if !members[*member as usize].groups.contains(&group) {
                members[*member as usize].groups.push(group.clone());
            }
            let _ = member_id;
        }
        let predicate = crate::jobj! {
            "op" => Json::from_str("in_group"),
            "group" => Json::from_str(&group),
        };
        let scope_raw = crate::jobj! {
            "kind" => Json::from_str("member"),
            "predicate" => predicate,
        };
        let scope = self.parse_scope(&scope_raw, &format!("{}/scope", where_))?;
        self.build_attached_function(type_id, entry, scope, reads, writes, quantity_index)
    }

    /// **对级**条目 ⇒ 生成一条 pair 作用域的函数声明(作用在满足接口需求的成员对上)。
    #[allow(clippy::too_many_arguments)]
    fn attach_pair_function(
        &mut self,
        type_id: &str,
        entry: &crate::fixtures::LibraryEntry,
        members_of_type: &[u32],
        declarations: &[TypeDeclaration],
        members: &mut Vec<Member>,
        quantities: &[QuantityDecl],
        quantity_index: &HashMap<QuantityKey, u32>,
        pairs: &HashMap<OwnerKey, String>,
        pair_members: &[(u32, u32)],
    ) -> Result<FunctionDecl> {
        let where_ = format!("members/{}/type", type_id);
        let reads = self.attach_quantity_list(type_id, entry.reads.unwrap_or(&[]), &where_)?;
        let writes = self.attach_quantity_list(type_id, entry.writes.unwrap_or(&[]), &where_)?;
        // ---- 候选成员对:空间里已声明的成员对(含声明该类型的成员)----------
        let mut candidates: Vec<OwnerKey> = pairs
            .keys()
            .copied()
            .filter(|owner| owner.mode == Mode::Pair)
            .collect();
        candidates.sort_by_key(|owner| {
            let (a, b) = pair_members[owner.index as usize];
            (members[a as usize].id.clone(), members[b as usize].id.clone())
        });
        let mut qualifying: Vec<OwnerKey> = Vec::new();
        let mut rejected: Vec<(String, Vec<String>)> = Vec::new();
        for owner in candidates {
            let (a, b) = pair_members[owner.index as usize];
            if !members_of_type.contains(&a) && !members_of_type.contains(&b) {
                continue; // 这对成员与该类型无关 ⇒ 不是它的作用对象
            }
            let mut missing: Vec<String> = Vec::new();
            for qkey in reads.iter().chain(writes.iter()) {
                let owned = match qkey.mode {
                    Mode::Pair => owns_quantity(quantities, quantity_index, *qkey, &owner),
                    // 对级函数读成员级量 ⇒ **两片布局**(两半各一个槽)⇒ 至少一半拥有即可
                    Mode::Member => {
                        owns_quantity(quantities, quantity_index, *qkey, &OwnerKey::member(a))
                            || owns_quantity(quantities, quantity_index, *qkey, &OwnerKey::member(b))
                    }
                };
                if !owned {
                    missing.push(format!(
                        "{}@{}",
                        self.names.get(qkey.name),
                        qkey.mode.as_str()
                    ));
                }
            }
            if missing.is_empty() {
                qualifying.push(owner);
            } else {
                let text = format!(
                    "{}+{}",
                    members[a as usize].id, members[b as usize].id
                );
                rejected.push((text, missing));
            }
        }
        if qualifying.is_empty() {
            let mut detail_pairs: Vec<Json> = Vec::new();
            for (text, missing) in &rejected {
                detail_pairs.push(crate::jobj! {
                    "pair" => Json::from_str(text),
                    "missing" => Json::Arr(missing.iter().map(|m| Json::from_str(m)).collect()),
                });
            }
            let mut owned: Vec<String> = Vec::new();
            for declaration in declarations {
                if &declaration.type_id == type_id && members_of_type.contains(&declaration.member) {
                    owned.push(declaration.member_id.clone());
                }
            }
            return Err(definition_error(
                "ATTACH_NO_TARGET_PAIR",
                &where_,
                format!(
                    "类型 {} 绑定的对级条目 {}@{} 在空间里**没有满足接口需求的成员对**",
                    type_id, entry.id, entry.version
                ),
            )
            .with_suggestion("给这对成员声明该条目要的对级量,或去掉这个类型的声明")
            .with_detail(crate::jobj! {
                "type" => Json::from_str(type_id),
                "entry" => Json::from_str(&format!("{}@{}", entry.id, entry.version)),
                "members" => Json::Arr(owned.iter().map(|m| Json::from_str(m)).collect()),
                "pairs" => Json::Arr(detail_pairs),
            }));
        }
        // ---- 谓词:「拥有这些对级量」的成员对才是作用对象 --------------------
        //   (谓词读的量必须在读集里 ⇒ 取该条目的**对级读集**;
        //    "拥有"用 `ne null` 表达:值非空 ⇒ 成立;不拥有 ⇒ 读不到 ⇒ 跳过。)
        let mut args: Vec<Json> = Vec::new();
        for qkey in reads.iter() {
            if qkey.mode != Mode::Pair {
                continue;
            }
            let read_spec = crate::jobj! {
                "name" => Json::from_str(self.names.get(qkey.name)),
                "mode" => Json::from_str("pair"),
            };
            args.push(crate::jobj! {
                "op" => Json::from_str("ne"),
                "read" => read_spec,
                "value" => Json::Null,
            });
        }
        let predicate = match args.len() {
            0 => crate::jobj! { "op" => Json::from_str("always") },
            1 => args.remove(0),
            _ => crate::jobj! {
                "op" => Json::from_str("and"),
                "args" => Json::Arr(args),
            },
        };
        let scope_raw = crate::jobj! {
            "kind" => Json::from_str("pair"),
            "predicate" => predicate,
        };
        let scope = self.parse_scope(&scope_raw, &format!("{}/scope", where_))?;
        let _ = members;
        self.build_attached_function(type_id, entry, scope, reads, writes, quantity_index)
    }

    /// 条目的量名列表 ⇒ **类型量表**给出的归属模式(并检查归属自洽)。
    fn attach_quantity_list(
        &mut self,
        type_id: &str,
        names: &[&str],
        where_: &str,
    ) -> Result<Vec<QuantityKey>> {
        let mut out: Vec<QuantityKey> = Vec::new();
        for name in names {
            let scope = match crate::interfaces::quantity_scope(type_id, name) {
                Some(scope) => scope,
                None => {
                    return Err(definition_error(
                        "ATTACH_INTERFACE_MISMATCH",
                        where_,
                        format!("条目要用的量 {} 不在类型 {} 的量表里", name, type_id),
                    ))
                }
            };
            let mode = Mode::parse(scope).unwrap_or(Mode::Member);
            let key = QuantityKey {
                name: self.names.intern(name),
                mode,
            };
            if !out.contains(&key) {
                out.push(key);
            }
        }
        Ok(out)
    }

    /// 组装一条**挂接生成**的函数声明。
    fn build_attached_function(
        &mut self,
        type_id: &str,
        entry: &crate::fixtures::LibraryEntry,
        scope: Scope,
        reads: Vec<QuantityKey>,
        writes: Vec<QuantityKey>,
        quantity_index: &HashMap<QuantityKey, u32>,
    ) -> Result<FunctionDecl> {
        let id = format!(
            "{}{}.{}",
            Loader::ATTACH_ID_PREFIX,
            entry.id,
            type_id
        );
        let read_qids: Vec<u32> = reads
            .iter()
            .filter_map(|qkey| quantity_index.get(qkey).copied())
            .collect();
        let write_qids: Vec<u32> = writes
            .iter()
            .filter_map(|qkey| quantity_index.get(qkey).copied())
            .collect();
        Ok(FunctionDecl {
            id,
            r#impl: ImplRef {
                id: entry.id.to_string(),
                version: entry.version.to_string(),
                deployment: "inproc".to_string(),
            },
            scope,
            reads,
            writes,
            read_qids,
            write_qids,
            time_scope: Vec::new(),
            res: None,
            step_req: None,
            failure_policy: "abort".to_string(),
            params: Json::obj(),
        })
    }

}

/// 一条**类型声明**:某个成员声明了某个零件类型。
struct TypeDeclaration {
    /// 成员下标。
    member: u32,
    /// 成员 id(报错时点名)。
    member_id: String,
    /// 类型 id。
    type_id: String,
    /// ★ **承诺的条目**(ADR-0060):`None` = 承诺该类型的**全部**条目;
    /// `Some(list)` = 只承诺**列出的**那些条目(`id@version` 文本)。
    entries: Option<Vec<String>>,
}

/// 成员对**某个类型**的承诺(ADR-0060)。
struct TypePromise {
    /// 类型 id。
    type_id: String,
    /// 承诺的条目(`id@version`);`None` = 该类型的**全部**条目。
    entries: Option<Vec<String>>,
}

/// 成员是否**拥有**某个量(归属键 → 量)。
fn owns_quantity(
    quantities: &[QuantityDecl],
    quantity_index: &HashMap<QuantityKey, u32>,
    qkey: QuantityKey,
    owner: &OwnerKey,
) -> bool {
    match quantity_index.get(&qkey) {
        Some(qid) => quantities[*qid as usize].owners.contains(owner),
        None => false,
    }
}

/// 两条函数写集是否重叠 ⇒ 返回(已有函数 id, 重叠的量)。
fn find_write_conflict<'a>(
    attached: &FunctionDecl,
    hand_written: &'a [FunctionDecl],
) -> Option<(&'a str, QuantityKey)> {
    for function in hand_written {
        for qkey in &function.writes {
            if attached.writes.contains(qkey) {
                return Some((function.id.as_str(), *qkey));
            }
        }
    }
    None
}

/// 成员声明的类型(**成员级 `type` 字段**)。
///
/// ★ **只认成员级的 `type`** —— **不认 `attrs.type`**:
///   `attrs` 是**开放的属性命名空间**,仓库里已有成员用它记别的东西
///   (`apps/telehand/space/telehand.json` 的三个相机成员写的是 `attrs.type = "rgb"`
///   —— 相机类型,不是零件接口类型)⇒ 占用 `attrs.type` 会**破坏既有空间**。
///   ⇒ 声明写法:**成员级** `"type": "rotary_axis"`。
///
/// ★ 两个写法(成员级 / 属性级)给的是**同一个意思**;都写且不一致 ⇒ 报错(不猜哪个对)。
/// 成员声明的**类型承诺**(ADR-0060)。
///
/// ★ 三种写法(纯增 ⇒ 旧写法逐字不变):
///
/// | 写法 | 含义 |
/// |---|---|
/// | `"type": "rotary_axis"` | 一个类型 ⇒ 承诺该类型的**全部**条目(旧口径) |
/// | `"type": ["rotary_axis", "heat_source"]` | **多个类型** ⇒ 承诺集合 = 各类型全部条目的并集(ADR-0057 形态 A 的**声明侧**) |
/// | `"type": {"rotary_axis": ["gear.rotary_drive"]}` | 类型 + **只承诺列出的条目**(缺口 ⑨ 的补法) |
///
/// ⇒ 返回 `None` = 该成员**没声明类型**(⇒ 什么都不挂)。
fn declared_part_types(item: &Json, member_id: &str) -> Result<Option<Vec<TypePromise>>> {
    let raw = match item.get("type") {
        None | Some(Json::Null) => return Ok(None),
        Some(value) => value,
    };
    let where_ = format!("members/{}/type", member_id);
    match raw {
        Json::Str(text) => Ok(Some(vec![TypePromise {
            type_id: text.clone(),
            entries: None,
        }])),
        Json::Arr(items) => {
            if items.is_empty() {
                return Err(definition_error(
                    "BAD_VALUE",
                    &where_,
                    "type 数组是空的 ⇒ 要么不写 type,要么至少写一个类型",
                ));
            }
            let mut out: Vec<TypePromise> = Vec::new();
            for entry in items {
                let text = match entry.as_str() {
                    Some(text) => text,
                    None => {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &where_,
                            "type 数组的每一项都必须是字符串(类型 id)",
                        ))
                    }
                };
                out.push(TypePromise {
                    type_id: text.to_string(),
                    entries: None,
                });
            }
            Ok(Some(out))
        }
        Json::Obj(items) => {
            let mut out: Vec<TypePromise> = Vec::new();
            for (type_id, value) in items {
                let list = match value.as_arr() {
                    Some(list) => list,
                    None => {
                        return Err(definition_error(
                            "BAD_VALUE",
                            &where_,
                            format!(
                                "type 对象里 {} 的值必须是数组(要承诺的条目 id@version)",
                                type_id
                            ),
                        ))
                    }
                };
                if list.is_empty() {
                    return Err(definition_error(
                        "BAD_VALUE",
                        &where_,
                        format!(
                            "type 对象里 {} 的条目列表是空的 ⇒ 要么不声明这个类型,要么至少承诺一个条目",
                            type_id
                        ),
                    ));
                }
                let mut entries: Vec<String> = Vec::new();
                for entry in list {
                    let text = match entry.as_str() {
                        Some(text) => text,
                        None => {
                            return Err(definition_error(
                                "BAD_VALUE",
                                &where_,
                                format!("type 对象里 {} 的条目引用必须是字符串(id@version)", type_id),
                            ))
                        }
                    };
                    if !entries.iter().any(|item| item == text) {
                        entries.push(text.to_string());
                    }
                }
                out.push(TypePromise {
                    type_id: type_id.clone(),
                    entries: Some(entries),
                });
            }
            Ok(Some(out))
        }
        _ => Err(definition_error(
            "BAD_VALUE",
            &where_,
            "type 必须是字符串(类型 id) / 字符串数组(多个类型) / 对象(类型 → 要承诺的条目)",
        )),
    }
}

// ---- 辅助 -------------------------------------------------------------------

/// ★ **输入源标注**(ADR-0059)—— 属性条目上的**可选** `kind` 字段。
///
/// | `kind` | 含义 |
/// |---|---|
/// | 不写 | 普通属性(装配/选型常量)—— **旧口径,行为逐字不变** |
/// | `"input"` | **输入源**:外部给定、**只读**、**不需要写者**、能进读集、不参与依赖图 |
/// | 其它值 | 报错(`BAD_VALUE`)—— 不静默忽略 |
///
/// ⇒ 返回 `true` = 这是**输入源**。
fn parse_attr_kind(raw: Option<&Json>, where_: &str) -> Result<bool> {
    let raw = match raw {
        None | Some(Json::Null) => return Ok(false),
        Some(value) => value,
    };
    let text = raw.as_str().unwrap_or("");
    if text == INPUT_SOURCE_KIND {
        return Ok(true);
    }
    Err(
        definition_error("BAD_VALUE", &format!("{}/kind", where_), format!("未知的 kind:{}", text))
            .with_suggestion(format!(
                "kind 只能是 {:?}(= 输入源);不写就是普通属性",
                INPUT_SOURCE_KIND
            ))
            .with_detail(crate::jobj! { "kind" => Json::from_str(text) }),
    )
}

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

    // ==================================================================
    // 输入源(ADR-0059)
    // ==================================================================

    /// 一条**最小空间定义**:一个成员 `m0`(一个变量 `slot`)+ 一个属性 `limit`。
    ///
    /// | 参数 | 含义 |
    /// |---|---|
    /// | `kind` | 属性条目上的 `kind` 字段(`None` / `"input"` / 其它值) |
    /// | `writes_limit` | 行为是否**试图写** `limit` |
    /// | `kind_on_var` | 是否把 `kind` 标在**成员变量**上(标错 ⇒ 必红) |
    fn input_source_space(
        kind: Option<&str>,
        writes_limit: bool,
        kind_on_var: bool,
    ) -> Json {
        let mut attr_items: Vec<(String, Json)> = vec![
            ("name".to_string(), Json::from_str("limit")),
            (
                "owner".to_string(),
                crate::jobj! { "member" => Json::from_str("m0") },
            ),
            ("dim".to_string(), Json::from_str("m")),
            ("value".to_string(), Json::from_f64(1.0)),
        ];
        if let Some(kind) = kind {
            attr_items.push(("kind".to_string(), Json::from_str(kind)));
        }
        attr_items.push((
            "source".to_string(),
            crate::jobj! {
                "id" => Json::from_str("conf.src"),
                "version" => Json::from_str("1.0"),
            },
        ));

        let mut var_items: Vec<(String, Json)> =
            vec![("dim".to_string(), Json::from_str("m"))];
        if kind_on_var {
            var_items.push(("kind".to_string(), Json::from_str(INPUT_SOURCE_KIND)));
        }
        var_items.push(("value".to_string(), Json::from_f64(0.0)));

        let mut writes: Vec<Json> = vec![crate::jobj! {
            "name" => Json::from_str("slot"),
            "mode" => Json::from_str("member"),
        }];
        if writes_limit {
            writes.push(crate::jobj! {
                "name" => Json::from_str("limit"),
                "mode" => Json::from_str("member"),
            });
        }

        crate::jobj! {
            "members" => Json::Arr(vec![crate::jobj! {
                "id" => Json::from_str("m0"),
                "pose" => crate::jobj! {
                    "position" => Json::Arr(vec![
                        Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0)
                    ]),
                },
                "env_accept" => Json::Arr(vec![Json::from_str("inertial")]),
                "vars" => Json::Obj(vec![(
                    "slot".to_string(),
                    Json::Obj(var_items),
                )]),
                "attrs" => Json::Obj(vec![(
                    "label".to_string(),
                    crate::jobj! {
                        "dim" => Json::Null,
                        "value" => Json::from_str("x"),
                        "source" => crate::jobj! {
                            "id" => Json::from_str("conf.src"),
                            "version" => Json::from_str("1.0"),
                        },
                    },
                )]),
            }]),
            "functions" => Json::Arr(vec![crate::jobj! {
                "id" => Json::from_str("setter"),
                "impl" => crate::jobj! {
                    "id" => Json::from_str("conf.setter"),
                    "version" => Json::from_str("1.0"),
                },
                "scope" => crate::jobj! {
                    "kind" => Json::from_str("member"),
                    "predicate" => crate::jobj! { "op" => Json::from_str("always") },
                },
                "reads" => Json::Arr(vec![crate::jobj! {
                    "name" => Json::from_str("limit"),
                    "mode" => Json::from_str("member"),
                }]),
                "writes" => Json::Arr(writes),
                "time_scope" => Json::from_str("always"),
                "failure_policy" => Json::from_str("abort"),
            }]),
            "attributes" => Json::Arr(vec![Json::Obj(attr_items)]),
            "criteria" => Json::Arr(Vec::new()),
            "settings" => crate::jobj! {
                "frame" => crate::jobj! {
                    "name" => Json::from_str("conf_frame"),
                    "units" => crate::jobj! { "length" => Json::from_str("m") },
                },
                "env_assumptions" => Json::Arr(vec![crate::jobj! {
                    "id" => Json::from_str("inertial"),
                }]),
                "step_requests" => Json::Arr(vec![crate::jobj! {
                    "from" => Json::from_f64(0.0),
                    "to" => Json::from_f64(1.0),
                    "max_step" => Json::from_f64(0.1),
                    "reason" => Json::from_str("调用方"),
                }]),
                "budget" => crate::jobj! {
                    "max_steps" => Json::from_i64(10),
                    "max_substeps" => Json::from_i64(100),
                },
                "record_policy" => crate::jobj! {
                    "mode" => Json::from_str("full"),
                    "block_size" => Json::from_i64(8),
                },
                "read_ledger" => crate::jobj! { "max_entries" => Json::from_i64(16) },
                "seed" => Json::from_i64(1),
                "parallel" => crate::jobj! { "units" => Json::from_i64(1) },
            },
        }
    }

    /// 装载一个定义 ⇒ 期望**失败** ⇒ 给出错误码(`Space` 不实现 `Debug` ⇒ 不能用 `expect_err`)。
    fn load_error_code(definition: &Json) -> String {
        let registry = crate::fixtures::make_registry();
        match load_space(definition, &registry, "test") {
            Ok(_) => panic!("这条定义本该装载失败"),
            Err(err) => err.code,
        }
    }

    /// ★ **输入源能进读集、不需要写者、不参与依赖图**(ADR-0059)。
    ///
    /// 旧口径下"只被读、没被写的量"要么是属性(只读常量)、要么报 `NO_WRITER` ⇒
    /// **没有"外部给定、不是任何行为算出来的量"这个位置** ⇒ 这就是 M1 的缺口。
    #[test]
    fn input_source_is_readable_without_a_writer() {
        let definition = input_source_space(Some(INPUT_SOURCE_KIND), false, false);
        let registry = crate::fixtures::make_registry();
        let space = load_space(&definition, &registry, "test").expect("输入源空间必须能装载");
        // 读集解析成功 ⇒ 不再报 `UNDECLARED_READ`。
        let limit = space.names.lookup("limit").expect("量 limit 已声明");
        let key = QuantityKey {
            name: limit,
            mode: Mode::Member,
        };
        assert!(
            space.quantity_index.contains_key(&key),
            "输入源必须在量的索引里(读集要能引用它)"
        );
        // **没有写者**(它不是"某个行为写的量")⇒ 不参与"一个量一个写者"的竞争。
        assert!(
            !space.graph.writers.contains_key(&key),
            "输入源不在依赖图的写者表里 ⇒ 不参与依赖图"
        );
        // 值在只读常量的槽里(运行期与属性同形)。
        let decl = &space.quantities[space.quantity_index[&key] as usize];
        assert!(decl.is_attribute, "输入源在运行期是只读常量");
    }

    /// ★ **输入源不可被写**(写了要红)—— 装载期必红,码比属性更具体。
    #[test]
    fn writing_an_input_source_is_rejected() {
        let definition = input_source_space(Some(INPUT_SOURCE_KIND), true, false);
        let registry = crate::fixtures::make_registry();
        let code = load_error_code(&definition);
        assert_eq!(code, "INPUT_SOURCE_WRITE", "码:{}", code);
    }

    /// **普通属性(没有 `kind`)的行为逐字不变**:写它仍然报 `ATTRIBUTE_WRITE`。
    #[test]
    fn writing_a_plain_attribute_still_reports_attribute_write() {
        let definition = input_source_space(None, true, false);
        let registry = crate::fixtures::make_registry();
        let code = load_error_code(&definition);
        assert_eq!(code, "ATTRIBUTE_WRITE", "码:{}", code);
    }

    /// 写了 `kind` 但值不认识 ⇒ 报错(不静默忽略)。
    #[test]
    fn unknown_kind_is_rejected() {
        let definition = input_source_space(Some("output"), false, false);
        let registry = crate::fixtures::make_registry();
        let code = load_error_code(&definition);
        assert_eq!(code, "BAD_VALUE", "码:{}", code);
    }

    /// **成员变量不许标成输入源**(变量 = 状态 = 有唯一写者;输入源 = 只读)。
    #[test]
    fn input_kind_on_a_member_variable_is_rejected() {
        let definition = input_source_space(Some(INPUT_SOURCE_KIND), false, true);
        let registry = crate::fixtures::make_registry();
        let code = load_error_code(&definition);
        assert_eq!(code, "BAD_VALUE", "码:{}", code);
    }

    /// **不写 `kind` 的属性逐字不变**:普通属性照常能装载。
    #[test]
    fn plain_attribute_behaviour_is_unchanged() {
        let definition = input_source_space(None, false, false);
        let registry = crate::fixtures::make_registry();
        let space = load_space(&definition, &registry, "test").expect("普通属性空间必须能装载");
        assert_eq!(space.quantities.len(), 3, "三个量:slot · label · limit");
    }

    // ==================================================================
    // 装载期执行挂接(第四层)
    // ==================================================================

    /// 仓库里**现有的全部空间定义**(挂接必须对它们**零影响**)。
    const EXISTING_SPACES: [&str; 8] = [
        "../apps/coffee-switch-actuator/space/cs-actuator.json",
        "../apps/lab-thermal/space/lab-thermal.json",
        "../apps/laser-engraver/space/gear-train-A-mesh.json",
        "../apps/laser-engraver/space/gear-train-A.json",
        "../apps/laser-engraver/space/joint-friction-heat.json",
        "../apps/laser-engraver/space/le-engraver.json",
        "../apps/laser-engraver/space/le-material-law.json",
        "../apps/telehand/space/telehand.json",
    ];

    /// 读一个空间定义文件(仓库根的相对路径)。
    fn read_space(relative: &str) -> Json {
        let text = std::fs::read_to_string(relative)
            .unwrap_or_else(|err| panic!("读不到空间定义 {}:{}", relative, err));
        crate::json::parse(&text).expect("空间定义必须是合法 JSON")
    }

    /// 把 `settings.auto_attach` 设成 `false`(**装载期挂接开关**)。
    fn set_auto_attach(definition: &mut Json, flag: bool) {
        let mut settings = match definition.get("settings") {
            Some(value) => value.clone(),
            None => panic!("空间定义没有 settings 段"),
        };
        let items = match settings.as_obj_mut() {
            Some(items) => items,
            None => panic!("settings 段必须是对象"),
        };
        let mut found = false;
        for (key, value) in items.iter_mut() {
            if key == "auto_attach" {
                *value = Json::Bool(flag);
                found = true;
            }
        }
        if !found {
            items.push(("auto_attach".to_string(), Json::Bool(flag)));
        }
        definition.set("settings", settings);
    }

    /// 删掉某个成员的某个属性(测试用)。
    fn drop_member_attr(definition: &mut Json, member_id: &str, attr: &str) {
        let members = match definition.get("members") {
            Some(Json::Arr(items)) => items.clone(),
            _ => panic!("空间定义没有 members 段"),
        };
        let mut out: Vec<Json> = Vec::new();
        for mut member in members {
            if member.get("id").and_then(|v| v.as_str()) == Some(member_id) {
                if let Some(Json::Obj(attrs)) = member.get("attrs").cloned() {
                    let kept: Vec<(String, Json)> =
                        attrs.into_iter().filter(|(key, _)| key != attr).collect();
                    member.set("attrs", Json::Obj(kept));
                }
            }
            out.push(member);
        }
        definition.set("members", Json::Arr(out));
    }

    /// 改某个成员声明的类型(测试用)。
    fn set_member_type(definition: &mut Json, member_id: &str, type_id: &str) {
        set_member_type_json(definition, member_id, Json::from_str(type_id));
    }

    /// 改某个成员声明的类型(测试用):`type_json` 可以是**字符串 / 数组 / 对象**(ADR-0060)。
    fn set_member_type_json(definition: &mut Json, member_id: &str, type_json: Json) {
        let members = match definition.get("members") {
            Some(Json::Arr(items)) => items.clone(),
            _ => panic!("空间定义没有 members 段"),
        };
        let mut out: Vec<Json> = Vec::new();
        for mut member in members {
            if member.get("id").and_then(|v| v.as_str()) == Some(member_id) {
                member.set("type", type_json.clone());
            }
            out.push(member);
        }
        definition.set("members", Json::Arr(out));
    }

    /// 造一个**成员变量**条目(测试用)。
    fn var(dim: &str, value: f64) -> Json {
        crate::jobj! {
            "dim" => Json::from_str(dim),
            "value" => Json::from_f64(value),
        }
    }

    /// 造一个**成员属性**条目(测试用;属性只读 ⇒ 输入量用属性)。
    fn attr(dim: &str, value: f64) -> Json {
        crate::jobj! {
            "dim" => Json::from_str(dim),
            "value" => Json::from_f64(value),
            "source" => crate::jobj! {
                "id" => Json::from_str("test.parts"),
                "version" => Json::from_str("1.0"),
            },
        }
    }

    /// 造一个**挂在成员对上的变量**条目(测试用)。
    fn var_on_pair(dim: &str, value: f64, pair: &[&str], id: &str) -> Json {
        crate::jobj! {
            "owner" => crate::jobj! {
                "pair" => Json::Arr(pair.iter().map(|m| Json::from_str(m)).collect()),
                "id" => Json::from_str(id),
            },
            "dim" => Json::from_str(dim),
            "value" => Json::from_f64(value),
        }
    }

    /// 造一个**挂在成员对上的属性**条目(测试用;对级输入量用属性)。
    fn attr_on_pair(dim: &str, value: f64, pair: &[&str], id: &str) -> Json {
        crate::jobj! {
            "owner" => crate::jobj! {
                "pair" => Json::Arr(pair.iter().map(|m| Json::from_str(m)).collect()),
                "id" => Json::from_str(id),
            },
            "dim" => Json::from_str(dim),
            "value" => Json::from_f64(value),
            "source" => crate::jobj! {
                "id" => Json::from_str("test.parts"),
                "version" => Json::from_str("1.0"),
            },
        }
    }

    /// 造一个**多类型**的最小空间(ADR-0060 测试用):
    /// 一个成员同时承诺 `rotary_axis` 与 `heat_source`(两个类型的**全部**条目)。
    fn multi_type_space() -> Json {
        // ---- 成员级量:rotary_axis(theta/omega)+ heat_source(12 个) ----------
        // ★ 写者唯一的口径:**被写的量是变量**、**只读的量是属性**。
        let mut shaft_vars: Vec<(String, Json)> = Vec::new();
        for (name, dim) in [
            ("theta", "1"),
            ("head_temp", "K"),
            ("beam_power", "W"),
            ("tilt_x", "1"),
            ("tilt_y", "1"),
        ] {
            shaft_vars.push((name.to_string(), var(dim, 1.0)));
        }
        let mut shaft_attrs: Vec<(String, Json)> = Vec::new();
        for (name, dim) in [
            ("omega", "s^-1"),
            ("laser_power", "W"),
            ("duty", "1"),
            ("thermal_res", "K/W"),
            ("thermal_tau", "s"),
            ("ambient_temp", "K"),
            ("derate_start", "K"),
            ("derate_span", "K"),
            ("tilt_coef", "K^-1"),
        ] {
            shaft_attrs.push((name.to_string(), attr(dim, 1.0)));
        }
        // ---- 对级量:mech.motor 的 7 个读量(属性)+ 4 个写量(变量)-------------
        let mut motor_vars: Vec<(String, Json)> = Vec::new();
        for (name, dim) in [
            ("motor_torque", "N*m"),
            ("motor_current", "A"),
            ("motor_omega_actual", "s^-1"),
            ("motor_stalled", "1"),
        ] {
            motor_vars.push((
                name.to_string(),
                var_on_pair(dim, 0.0, &["shaft", "motor_body"], "motor_pair"),
            ));
        }
        let mut motor_attrs: Vec<(String, Json)> = Vec::new();
        for (name, dim) in [
            ("motor_omega", "s^-1"),
            ("motor_voltage", "kg*m^2/(A*s^3)"),
            ("motor_kv", "kg*m^2/(A*s^2)"),
            ("motor_r", "kg*m^2/(A^2*s^3)"),
            ("limit_current", "A"),
            ("stall_torque", "N*m"),
            ("gear_ratio", "1"),
        ] {
            motor_attrs.push((
                name.to_string(),
                attr_on_pair(dim, 1.0, &["shaft", "motor_body"], "motor_pair"),
            ));
        }
        // ---- 成员 ----------------------------------------------------------
        let shaft = crate::jobj! {
            "id" => Json::from_str("shaft"),
            "type" => Json::Arr(vec![Json::from_str("rotary_axis"), Json::from_str("heat_source")]),
            "pose" => crate::jobj! {
                "position" => Json::Arr(vec![Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0)]),
            },
            "vars" => Json::Obj(shaft_vars),
            "attrs" => Json::Obj(shaft_attrs),
        };
        let motor_body = crate::jobj! {
            "id" => Json::from_str("motor_body"),
            "pose" => crate::jobj! {
                "position" => Json::Arr(vec![Json::from_f64(0.1), Json::from_f64(0.0), Json::from_f64(0.0)]),
            },
            "vars" => Json::Obj(motor_vars),
            "attrs" => Json::Obj(motor_attrs),
        };
        crate::jobj! {
            "members" => Json::Arr(vec![shaft, motor_body]),
            "functions" => Json::Arr(Vec::new()),
            "attributes" => Json::Arr(Vec::new()),
            "criteria" => Json::Arr(Vec::new()),
            "settings" => crate::jobj! {
                "frame" => crate::jobj! {
                    "name" => Json::from_str("multi_type"),
                    "units" => crate::jobj! { "length" => Json::from_str("m") },
                },
                "env_assumptions" => Json::Arr(Vec::new()),
                "step_requests" => Json::Arr(vec![crate::jobj! {
                    "from" => Json::from_f64(0.0),
                    "to" => Json::from_f64(1.0),
                    "max_step" => Json::from_f64(0.1),
                    "reason" => Json::from_str("多类型挂接测试"),
                }]),
                "budget" => crate::jobj! {
                    "max_steps" => Json::from_i64(10),
                    "max_substeps" => Json::from_i64(100),
                },
                "record_policy" => crate::jobj! {
                    "mode" => Json::from_str("full"),
                    "block_size" => Json::from_i64(16),
                },
                "read_ledger" => crate::jobj! { "max_entries" => Json::from_i64(32) },
            },
        }
    }

    /// 装载结果的**指纹**(成员 / 分组 / 量 / 函数 / 判据)⇒ **逐字段**可比。
    fn fingerprint(space: &Space) -> String {
        let mut out = String::new();
        for member in &space.members {
            out.push_str(&format!(
                "member {} groups={:?} pose={:?}\n",
                member.id, member.groups, member.pose.position
            ));
        }
        for decl in &space.quantities {
            out.push_str(&format!(
                "quantity {}@{} attr={} owners={:?} dim={:?}\n",
                space.names.get(decl.key.name),
                decl.key.mode.as_str(),
                decl.is_attribute,
                decl.owners,
                decl.dim_text
            ));
        }
        for function in &space.functions {
            out.push_str(&format!(
                "function {} impl={}@{} scope={} reads={:?} writes={:?}\n",
                function.id,
                function.r#impl.id,
                function.r#impl.version,
                function.scope.kind.as_str(),
                function
                    .reads
                    .iter()
                    .map(|q| format!("{}@{}", space.names.get(q.name), q.mode.as_str()))
                    .collect::<Vec<_>>(),
                function
                    .writes
                    .iter()
                    .map(|q| format!("{}@{}", space.names.get(q.name), q.mode.as_str()))
                    .collect::<Vec<_>>(),
            ));
        }
        for criterion in &space.criteria {
            out.push_str(&format!("criterion {}\n", criterion.id));
        }
        out
    }

    /// ★ **现有空间逐字段不变**:挂接开着与**挂接关掉**(`settings.auto_attach: false`)
    ///   装出来的空间**必须完全一样** ⇒ 挂接对没有类型声明的空间是**空操作**。
    ///
    /// ★ 口径:两个空间**都装不上**(预先就坏的)时,断言**错误码与原因也一模一样**
    ///   ⇒ 挂接没有改变任何东西(既有缺陷照旧,不掩盖也不新增)。
    #[test]
    fn existing_spaces_are_byte_for_byte_unchanged_by_the_attach() {
        let registry = crate::fixtures::make_registry();
        for path in EXISTING_SPACES {
            let raw = read_space(path);
            let mut off = raw.clone();
            set_auto_attach(&mut off, false);
            let with_attach = load_space(&raw, &registry, "existing");
            let without = load_space(&off, &registry, "existing");
            match (with_attach, without) {
                (Ok(a), Ok(b)) => {
                    assert_eq!(
                        fingerprint(&a),
                        fingerprint(&b),
                        "空间 {}:挂接开关改变了装载结果 ⇒ 现有空间的行为变了",
                        path
                    );
                    assert!(
                        !a.functions
                            .iter()
                            .any(|f| f.id.starts_with(Loader::ATTACH_ID_PREFIX)),
                        "空间 {} 不该有挂接生成的函数(它没声明类型)",
                        path
                    );
                }
                (Err(a), Err(b)) => {
                    assert_eq!(a.code, b.code, "空间 {}:挂接改变了装载结果", path);
                    assert_eq!(a.reason, b.reason, "空间 {}:挂接改变了装载结果", path);
                }
                (a, b) => panic!(
                    "空间 {}:挂接开关改变了装载结果(一成一败):{:?} / {:?}",
                    path,
                    a.err().map(|e| e.code),
                    b.err().map(|e| e.code)
                ),
            }
        }
    }

    /// ★ **样例空间**:只声明了类型 ⇒ 装载后**自动**挂上 `gear.rotary_drive` 与 `mech.motor`。
    #[test]
    fn the_sample_space_gets_its_physics_attached() {
        let registry = crate::fixtures::make_registry();
        let raw = read_space("../apps/laser-engraver/demos/auto-attach-axis.json");
        let space = load_space(&raw, &registry, "auto-attach-axis")
            .expect("样例空间必须能装载");
        let ids: Vec<&str> = space.functions.iter().map(|f| f.id.as_str()).collect();
        assert!(
            ids.contains(&"attach.gear.rotary_drive.rotary_axis"),
            "应当挂上 gear.rotary_drive,实得 {:?}",
            ids
        );
        assert!(
            ids.contains(&"attach.mech.motor.rotary_axis"),
            "应当挂上 mech.motor,实得 {:?}",
            ids
        );
        assert_eq!(space.functions.len(), 2, "样例空间只有两条挂接函数");
        // 成员级那条:读 theta/omega,写 theta
        let drive = space
            .function("attach.gear.rotary_drive.rotary_axis")
            .expect("挂接的驱动函数");
        assert_eq!(drive.scope.kind, Mode::Member);
        let reads: Vec<String> = drive
            .reads
            .iter()
            .map(|q| space.quantity_text(q))
            .collect();
        let writes: Vec<String> = drive
            .writes
            .iter()
            .map(|q| space.quantity_text(q))
            .collect();
        assert_eq!(reads, vec!["theta@member".to_string(), "omega@member".to_string()]);
        assert_eq!(writes, vec!["theta@member".to_string()]);
        // 对级那条:读 7 个电机量,写 4 个电机量
        let motor = space
            .function("attach.mech.motor.rotary_axis")
            .expect("挂接的电机函数");
        assert_eq!(motor.scope.kind, Mode::Pair);
        assert_eq!(motor.reads.len(), 7);
        assert_eq!(motor.writes.len(), 4);
        // 承诺了条目的成员被加进了**挂接分组**(谓词靠它圈定作用对象)
        // ★ 分组名带**条目 id**(ADR-0060):承诺不同条目的成员落进不同的组。
        let spindle = space
            .member_index
            .get("spindle")
            .map(|index| &space.members[*index as usize])
            .expect("spindle 成员");
        assert!(
            spindle
                .groups
                .iter()
                .any(|g| g == "attach:rotary_axis.gear.rotary_drive"),
            "承诺了 gear.rotary_drive 的成员应当被加进对应挂接分组,实得 {:?}",
            spindle.groups
        );
    }

    /// 造一个**只含一个成员**的最小空间(ADR-0060 测试用):
    /// 成员的 `type` 由调用方给,成员级量由 `vars` 给(名字 + 量纲)。
    fn minimal_space_with_type(type_json: Json, vars: &[(&str, &str)], attrs: &[(&str, &str)]) -> Json {
        let mut items: Vec<(String, Json)> = Vec::new();
        for (name, dim) in vars {
            items.push((name.to_string(), var(dim, 0.0)));
        }
        let mut attr_items: Vec<(String, Json)> = Vec::new();
        for (name, dim) in attrs {
            attr_items.push((name.to_string(), attr(dim, 1.0)));
        }
        let member = crate::jobj! {
            "id" => Json::from_str("shaft"),
            "type" => type_json,
            "pose" => crate::jobj! {
                "position" => Json::Arr(vec![Json::from_f64(0.0), Json::from_f64(0.0), Json::from_f64(0.0)]),
            },
            "vars" => Json::Obj(items),
            "attrs" => Json::Obj(attr_items),
        };
        crate::jobj! {
            "members" => Json::Arr(vec![member]),
            "functions" => Json::Arr(Vec::new()),
            "attributes" => Json::Arr(Vec::new()),
            "criteria" => Json::Arr(Vec::new()),
            "settings" => crate::jobj! {
                "env_assumptions" => Json::Arr(Vec::new()),
                "step_requests" => Json::Arr(Vec::new()),
                "budget" => crate::jobj! { "max_steps" => Json::from_i64(1) },
                "record_policy" => crate::jobj! {
                    "mode" => Json::from_str("full"),
                    "block_size" => Json::from_i64(16),
                },
                "read_ledger" => crate::jobj! { "max_entries" => Json::from_i64(8) },
            },
        }
    }

    /// ★ **多类型声明**(ADR-0060):一个成员可以同时承诺**多个类型**。
    ///
    /// ★ 口径:承诺集合 = 各类型**全部**条目的并集 ⇒ 每个类型各自挂自己的函数;
    ///   "写者唯一""依赖无环"等既有检查照常跑在合并后的表上。
    #[test]
    fn a_member_can_declare_several_types() {
        let registry = crate::fixtures::make_registry();
        let raw = multi_type_space();
        let space =
            load_space(&raw, &registry, "multi-type").expect("多类型空间必须能装载");
        let ids: Vec<&str> = space.functions.iter().map(|f| f.id.as_str()).collect();
        for expected in [
            "attach.gear.rotary_drive.rotary_axis",
            "attach.mech.motor.rotary_axis",
            "attach.le.laser_heat.heat_source",
            "attach.le.gantry_tilt.heat_source",
        ] {
            assert!(
                ids.contains(&expected),
                "应当挂上 {},实得 {:?}",
                expected,
                ids
            );
        }
    }

    /// ★ **只承诺部分条目**(ADR-0060 · 缺口 ⑨ 的补法):
    ///   `{"rotary_axis": ["gear.rotary_drive@1.0"]}` ⇒ 只挂那一条;
    ///   同类型的其它条目(mech.motor)**不挂**,**也不要求**它的接口量
    ///   (本空间压根没有电机量,却装得上 ⇒ 证明"没承诺 = 不要")。
    #[test]
    fn a_member_can_promise_only_some_entries() {
        let registry = crate::fixtures::make_registry();
        let raw = minimal_space_with_type(
            crate::jobj! {
                "rotary_axis" => Json::Arr(vec![Json::from_str("gear.rotary_drive@1.0")]),
            },
            &[("theta", "1")],
            &[("omega", "s^-1")],
        );
        let space =
            load_space(&raw, &registry, "subset").expect("只承诺一条的空间必须能装载");
        let ids: Vec<&str> = space.functions.iter().map(|f| f.id.as_str()).collect();
        assert!(
            ids.contains(&"attach.gear.rotary_drive.rotary_axis"),
            "承诺的那一条应当被挂上,实得 {:?}",
            ids
        );
        assert!(
            !ids.contains(&"attach.mech.motor.rotary_axis"),
            "没承诺的条目不该被挂上,实得 {:?}",
            ids
        );
    }

    /// ★ **承诺类型表里没有的条目 ⇒ 红**(`ATTACH_ENTRY_UNKNOWN`)。
    #[test]
    fn an_entry_outside_the_type_is_red() {
        let registry = crate::fixtures::make_registry();
        let raw = minimal_space_with_type(
            crate::jobj! {
                "rotary_axis" => Json::Arr(vec![Json::from_str("contact.stiffness@1.0")]),
            },
            &[("theta", "1")],
            &[("omega", "s^-1")],
        );
        let err = match load_space(&raw, &registry, "subset-bad") {
            Ok(_) => panic!("承诺了不属于该类型的条目 ⇒ 应当报红"),
            Err(err) => err,
        };
        assert_eq!(err.code, "ATTACH_ENTRY_UNKNOWN", "实得 {}", err.code);
    }

    /// ★ **空的承诺列表 ⇒ 红**(`BAD_VALUE`):要么不声明这个类型,要么至少承诺一条。
    #[test]
    fn an_empty_promise_list_is_red() {
        let registry = crate::fixtures::make_registry();
        let raw = minimal_space_with_type(
            crate::jobj! {
                "rotary_axis" => Json::Arr(Vec::new()),
            },
            &[("theta", "1")],
            &[("omega", "s^-1")],
        );
        let err = match load_space(&raw, &registry, "subset-empty") {
            Ok(_) => panic!("空的承诺列表 ⇒ 应当报红"),
            Err(err) => err,
        };
        assert_eq!(err.code, "BAD_VALUE", "实得 {}", err.code);
    }

    /// ★ **空的类型数组 ⇒ 红**(`BAD_VALUE`):要么不写 `type`,要么至少写一个类型
    ///   (不许"写了个空数组却什么都没挂"——那是静默少挂)。
    #[test]
    fn an_empty_type_array_is_red() {
        let registry = crate::fixtures::make_registry();
        let raw = minimal_space_with_type(
            Json::Arr(Vec::new()),
            &[("theta", "1")],
            &[("omega", "s^-1")],
        );
        let err = match load_space(&raw, &registry, "empty-types") {
            Ok(_) => panic!("空的类型数组 ⇒ 应当报红"),
            Err(err) => err,
        };
        assert_eq!(err.code, "BAD_VALUE", "实得 {}", err.code);
    }

    /// ★ **关掉挂接** ⇒ 不再生成任何挂接函数。
    ///
    /// ★ 口径:样例空间里的成员变量(theta 等)**本来就靠挂接来的函数写**
    ///   ⇒ 关掉挂接后它**装不上**(NO_WRITER)—— 那正说明"挂接没发生"。
    ///   ⇒ 这里另用一条**最小空间**(声明了类型但没有成员变量):
    ///   开着 ⇒ 报 `ATTACH_INTERFACE_INCOMPLETE`(接口需求不满足);
    ///   关着 ⇒ 装得上且**一条函数都没有** ⇒ 开关真的关掉了挂接。
    #[test]
    fn auto_attach_can_be_switched_off() {
        let registry = crate::fixtures::make_registry();
        let raw = read_space("../apps/laser-engraver/demos/auto-attach-axis.json");
        let mut off = raw.clone();
        set_auto_attach(&mut off, false);
        let err = match load_space(&off, &registry, "auto-attach-axis") {
            Ok(_) => panic!("关掉挂接后样例空间不该装得上(它的变量靠挂接来的函数写)"),
            Err(err) => err,
        };
        assert_eq!(
            err.code, "NO_WRITER",
            "关掉挂接 ⇒ 报'没有写者'(说明挂接没发生),实得 {}",
            err.code
        );
        // 最小空间:声明了类型、但没有成员变量
        let minimal = crate::json::parse(
            r#"{
              "members": [
                {"id": "spindle", "type": "rotary_axis",
                 "pose": {"position": [0.0, 0.0, 0.0]}}
              ],
              "functions": [],
              "attributes": [],
              "criteria": [],
              "settings": {
                "env_assumptions": [],
                "step_requests": [],
                "budget": {"max_steps": 1},
                "record_policy": {"mode": "full", "block_size": 16},
                "read_ledger": {"max_entries": 8}
              }
            }"#,
        )
        .expect("最小空间是合法 JSON");
        // 开着 ⇒ 接口需求不满足 ⇒ 红
        let err = match load_space(&minimal, &registry, "minimal") {
            Ok(_) => panic!("开着挂接时,接口需求不满足必须报红"),
            Err(err) => err,
        };
        assert_eq!(err.code, "ATTACH_INTERFACE_INCOMPLETE", "码:{}", err.code);
        // 关着 ⇒ 装得上,且一条函数都没有
        let mut minimal_off = minimal;
        set_auto_attach(&mut minimal_off, false);
        let space = load_space(&minimal_off, &registry, "minimal").expect("关掉挂接后应当装得上");
        assert!(
            space.functions.is_empty(),
            "关掉挂接 ⇒ 一条函数都不该有,实得 {:?}",
            space.functions.iter().map(|f| &f.id).collect::<Vec<_>>()
        );
    }

    /// ★ **冲突必红**:类型声明挂上来的函数与**手写**函数写同一个量 ⇒ `DUPLICATE_WRITER`
    ///   (点名是哪个已有函数)。
    #[test]
    fn attach_conflicting_with_a_handwritten_function_is_red() {
        let registry = crate::fixtures::make_registry();
        let mut raw = read_space("../apps/laser-engraver/demos/auto-attach-axis.json");
        // 手写一条也写 theta@member 的函数 ⇒ 与挂接的 gear.rotary_drive 撞车
        let mut functions = match raw.get("functions") {
            Some(Json::Arr(items)) => items.clone(),
            _ => Vec::new(),
        };
        {
            let items = &mut functions;
            let manual = crate::jobj! {
                "id" => Json::from_str("manual_drive"),
                "impl" => crate::jobj! {
                    "id" => Json::from_str("gear.rotary_drive"),
                    "version" => Json::from_str("1.0"),
                },
                "scope" => crate::jobj! { "kind" => Json::from_str("member") },
                "reads" => Json::Arr(vec![
                    crate::jobj! { "name" => Json::from_str("theta"), "mode" => Json::from_str("member") },
                ]),
                "writes" => Json::Arr(vec![
                    crate::jobj! { "name" => Json::from_str("theta"), "mode" => Json::from_str("member") },
                ]),
            };
            items.push(manual);
        }
        raw.set("functions", Json::Arr(functions));
        let err = match load_space(&raw, &registry, "auto-attach-axis") {
            Ok(_) => panic!("写集重叠必须报红"),
            Err(err) => err,
        };
        assert_eq!(err.code, "DUPLICATE_WRITER", "码:{}", err.code);
        assert!(
            err.reason.contains("manual_drive"),
            "必须点名是哪个已有函数,实得:{}",
            err.reason
        );
        assert!(
            err.reason.contains("attach.gear.rotary_drive.rotary_axis"),
            "必须点名是挂接来的函数,实得:{}",
            err.reason
        );
    }

    /// ★ **接口需求不满足必红**:声明了类型却没声明该条目要的量 ⇒ `ATTACH_INTERFACE_INCOMPLETE`。
    #[test]
    fn incomplete_interface_is_red() {
        let registry = crate::fixtures::make_registry();
        let mut raw = read_space("../apps/laser-engraver/demos/auto-attach-axis.json");
        // 把 spindle 的 omega 属性删掉 ⇒ gear.rotary_drive 的接口需求不满足
        drop_member_attr(&mut raw, "spindle", "omega");
        let err = match load_space(&raw, &registry, "auto-attach-axis") {
            Ok(_) => panic!("接口需求不满足必须报红"),
            Err(err) => err,
        };
        assert_eq!(
            err.code, "ATTACH_INTERFACE_INCOMPLETE",
            "码:{} · 原因:{}",
            err.code, err.reason
        );
        assert!(
            err.reason.contains("omega"),
            "必须点名缺哪个量,实得:{}",
            err.reason
        );
    }

    /// ★ **未知类型必红**:声明了接口表里没有的类型 ⇒ `UNKNOWN_PART_TYPE`。
    #[test]
    fn unknown_part_type_is_red() {
        let registry = crate::fixtures::make_registry();
        let mut raw = read_space("../apps/laser-engraver/demos/auto-attach-axis.json");
        set_member_type(&mut raw, "spindle", "no_such_type");
        let err = match load_space(&raw, &registry, "auto-attach-axis") {
            Ok(_) => panic!("未知类型必须报红"),
            Err(err) => err,
        };
        assert_eq!(err.code, "UNKNOWN_PART_TYPE", "码:{}", err.code);
    }
}
