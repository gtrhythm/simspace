//! 运行期:时间步循环 · 步长合并 · 作用域冻结 · 单步执行 · 判定 · 接触 · 摘要 · 出处。
//!
//! 与 Python 参考实现([`../../kernel/runtime.py`](../../kernel/runtime.py))**语义一致**;
//! **一处机制升级**(ADR-0040):扩展调用是**批处理**(一次调用处理整个作用域),
//! 批处理失败时**退回逐目标调用** ⇒ 失败集合与顺序与逐目标调用一致。
//!
//! 三个动作(对外接口就这三个):**推进一步** · **求接触** · **出判定**。

use std::collections::{HashMap, HashSet};
use std::ffi::CString;

use crate::contact;
use crate::criteria::{self, Extra};
use crate::definitions::{FunctionDecl, Mode, OwnerKey, QuantityKey, Space};
use crate::errors::{
    crash_error, definition_error, resource_error, Result, StructuredError, CATEGORY_DEFINITION,
    EXIT_CRASH, EXIT_INVALID, EXIT_NOT_HELD, EXIT_OK, EXIT_UNKNOWN, STATUS_BUDGET,
    STATUS_CRASH, STATUS_INVALID, STATUS_NORMAL,
};
use crate::ext::{self, Registry};
use crate::json::Json;
use crate::jobj;
use crate::records::{
    build_provenance, build_summary, JudgementRecord, CONC_HELD, CONC_UNKNOWN,
};
use crate::state::{StateStore, NONE};

pub const EV_STEP_BEGIN: &str = "step_begin";
pub const EV_STEP_END: &str = "step_end";
pub const EV_SCOPE_ENTER: &str = "scope_enter";
pub const EV_SCOPE_EXIT: &str = "scope_exit";
pub const EV_SCOPE_SKIP: &str = "scope_skip";
pub const EV_FAILURE: &str = "failure";
pub const EV_CONTACT_ESTABLISHED: &str = "contact_established";
pub const EV_CONTACT_LOST: &str = "contact_lost";
pub const EV_CONTACT_UNRESOLVED: &str = "contact_unresolved";
pub const EV_JUDGEMENT: &str = "judgement";
pub const EV_TRUNCATION: &str = "truncation";

/// **作用域表**(作用域冻结时建一次;步内复用)。
///
/// 目标标识 / 成员名 / 量名 / 指针表 —— 这些**步内不变** ⇒ C 字符串**建一次**;
/// 每步会变的只有槽里的值 ⇒ 用**取数计划**就地刷新(零分配)。
struct ScopeEntry {
    targets: Vec<OwnerKey>,
    call: ext::PreparedCall,
}


/// 一次运行(与空间隔离)。
pub struct Run<'a> {
    pub space: &'a Space,
    pub registry: &'a Registry,
    pub params: Json,
    pub state: StateStore,
    pub time: f64,
    pub step: i64,
    pub status: &'static str,
    pub failures: Vec<Json>,
    pub degradations: Vec<String>,
    pub records: Vec<JudgementRecord>,
    /// 执行顺序(**函数下标, 归属键全局号**)—— 不存字符串(热路径:每步几十万条)。
    pub execution_order: Vec<(u32, u64)>,
    pub step_sequence: Vec<f64>,
    evaluated_criteria: HashSet<String>,
    unresolved_contacts: Vec<String>,
    last_contacts: Vec<String>,
    extension_calls: i64,
    wall_start: std::time::Instant,
    /// 作用域表(**跨步复用**):目标没变 ⇒ 预备好的调用直接拿来用)
    scopes: HashMap<usize, ScopeEntry>,
    /// ★ P1b:已发过 `EV_SCOPE_SKIP` 的 (函数, 作用对象) ⇒ 跳过集是空间的常量
    ///   (静态谓词读的全是冻结属性),**只在进入跳过集时发一次**;
    ///   变量谓词仍每步重算(拓扑变化 ⇒ 目标变化 ⇒ 语义不变,只是事件不再每步重发)。
    ///   值 = 最近一次发的理由(理由变了 ⇒ 视为重新进入,再发一次)。
    skip_reported: HashMap<(usize, u64), String>,
    /// 接触候选(只取决于空间 ⇒ 算一次)
    contact_candidates: Option<contact::CandidateSet>,
    /// ★ **成员作用域的候选顺序**(按成员名排序)—— **跨步恒定** ⇒ 只算一次。
    ///
    /// ★ **为什么**(实测:`docs/design/perf-baseline.md` §6.3 **M1**):
    ///   作用域冻结每步要把**全体成员按名字排序**一遍(旧写法)⇒ 每步 O(函数数 × 成员数 × log)
    ///   次**字符串比较** ⇒ 实测每步固定开销里最大的一块(telehand:9 函数 × 84 成员)。
    ///   ⇒ 顺序是**空间的常量** ⇒ 算一次、每步复用 ⇒ **输出顺序逐字不变**(同一个序)。
    member_scope_order: Vec<OwnerKey>,
    /// ★ **函数下标的执行顺序**(按函数 id 排序)—— 同样**跨步恒定** ⇒ 只算一次。
    function_order: Vec<usize>,
}

impl<'a> Run<'a> {
    pub fn new(
        space: &'a Space,
        registry: &'a Registry,
        params: Json,
        external_slots: Json,
    ) -> Run<'a> {
        let mut state = StateStore::new(space, space.settings.record_policy.clone());
        let mut tracked: Vec<QuantityKey> = Vec::new();
        for criterion in &space.criteria {
            for qkey in &criterion.reads {
                if !tracked.contains(qkey) {
                    tracked.push(*qkey);
                }
            }
        }
        state.initialise(space, &tracked);
        if let Json::Obj(items) = external_slots {
            for (key, value) in items {
                state.put_external(&key, value);
            }
        }
        // ★ **跨步恒定的两个顺序**:成员作用域候选序(按成员名)· 函数执行序(按函数 id)
        //   ⇒ 每步不再重排(实测依据:`docs/design/perf-baseline.md` §6.3 M1)。
        let mut member_scope_order: Vec<OwnerKey> =
            (0..space.members.len() as u32).map(OwnerKey::member).collect();
        member_scope_order.sort_by(|a, b| {
            space
                .member_name(a.index)
                .cmp(space.member_name(b.index))
        });
        let mut function_order: Vec<usize> = (0..space.functions.len()).collect();
        function_order.sort_by(|a, b| space.functions[*a].id.cmp(&space.functions[*b].id));
        Run {
            space,
            registry,
            params,
            state,
            time: 0.0,
            step: 0,
            status: STATUS_NORMAL,
            failures: Vec::new(),
            degradations: Vec::new(),
            records: Vec::new(),
            execution_order: Vec::new(),
            step_sequence: Vec::new(),
            evaluated_criteria: HashSet::new(),
            unresolved_contacts: Vec::new(),
            last_contacts: Vec::new(),
            extension_calls: 0,
            wall_start: std::time::Instant::now(),
            scopes: HashMap::new(),
            skip_reported: HashMap::new(),
            contact_candidates: None,
            member_scope_order,
            function_order,
        }
    }

    fn wall_used(&self) -> f64 {
        self.wall_start.elapsed().as_secs_f64()
    }

    fn budget_exhausted(&self) -> Option<StructuredError> {
        let budget = &self.space.settings.budget;
        if let Some(limit) = budget.max_steps {
            if self.step >= limit {
                return Some(
                    resource_error(
                        "BUDGET_STEPS",
                        &format!("run/step={}", self.step),
                        format!("步数预算耗尽(上限 {})", limit),
                    )
                    .with_witness(jobj! {
                        "step" => Json::from_i64(self.step),
                        "limit" => Json::from_i64(limit),
                    }),
                );
            }
        }
        if let Some(limit) = budget.max_wall_seconds {
            let used = self.wall_used();
            if used > limit {
                return Some(
                    resource_error(
                        "BUDGET_WALL",
                        &format!("run/step={}", self.step),
                        format!("时长预算耗尽(上限 {}s)", limit),
                    )
                    .with_witness(jobj! {
                        "elapsed" => Json::from_f64(used),
                        "limit" => Json::from_f64(limit),
                    }),
                );
            }
        }
        if let Some(limit) = budget.max_extension_calls {
            if self.extension_calls >= limit {
                return Some(
                    resource_error(
                        "BUDGET_CALLS",
                        &format!("run/step={}", self.step),
                        format!("调用次数预算耗尽(上限 {})", limit),
                    )
                    .with_witness(jobj! {
                        "calls" => Json::from_i64(self.extension_calls),
                        "limit" => Json::from_i64(limit),
                    }),
                );
            }
        }
        None
    }

    fn truncate(&mut self, error: StructuredError) {
        self.status = STATUS_BUDGET;
        self.failures.push(error.to_json());
        self.state.append_event(
            EV_TRUNCATION,
            self.time,
            self.step,
            jobj! {
                "reason" => Json::from_str(&error.reason),
                "code" => Json::from_str(&error.code),
            },
        );
    }

    // -- 动作一:推进一步 ---------------------------------------------------

    pub fn advance(&mut self, dt: Option<f64>) -> Result<Json> {
        if self.status == STATUS_BUDGET
            || self.status == STATUS_CRASH
            || self.status == STATUS_INVALID
        {
            return Ok(jobj! {
                "advanced" => Json::Bool(false),
                "reason" => Json::from_str(&format!("运行已终止(状态={})", self.status)),
                "time" => Json::from_f64(self.time),
                "step" => Json::from_i64(self.step),
            });
        }
        if let Some(exhausted) = self.budget_exhausted() {
            let reason = exhausted.reason.clone();
            self.truncate(exhausted);
            return Ok(jobj! {
                "advanced" => Json::Bool(false),
                "reason" => Json::from_str(&reason),
                "time" => Json::from_f64(self.time),
                "step" => Json::from_i64(self.step),
            });
        }

        let plan = self.plan_step(dt)?;
        self.state.append_event(
            EV_STEP_BEGIN,
            self.time,
            self.step,
            jobj! {
                "macro_step" => Json::from_f64(plan.macro_step),
                "substeps" => Json::from_i64(plan.substeps),
            },
        );

        // 作用域冻结:步初求值一次,步内不再求值(拓扑变化下一步才生效)
        // 作用域表**跨步复用**:目标没变 ⇒ 预备好的调用不重建
        let mut scopes = std::mem::take(&mut self.scopes);
        crate::phase_time!(crate::profiling::PH_FREEZE, {
            self.freeze_scopes(self.time, &mut scopes)?
        });
        let mut scope_ids: Vec<usize> = scopes.keys().copied().collect();
        scope_ids.sort_by(|a, b| self.space.functions[*a].id.cmp(&self.space.functions[*b].id));
        for fid in &scope_ids {
            let entry = &scopes[fid];
            if entry.targets.is_empty() {
                continue;
            }
            let ids: Vec<Json> = entry
                .targets
                .iter()
                .map(|owner| Json::from_str(&self.space.target_id_of(owner)))
                .collect();
            self.state.append_event(
                EV_SCOPE_ENTER,
                self.time,
                self.step,
                jobj! {
                    "function" => Json::from_str(&self.space.functions[*fid].id),
                    "targets" => Json::Arr(ids),
                },
            );
        }

        let (executed, truncated) = self.run_substeps(&plan, &mut scopes, &scope_ids);

        if !truncated {
            // 步末:接触求值(只读)→ 事件;历史;快照
            self.record_contacts();
            self.state
                .record_history(self.space, self.time + plan.macro_step);
            self.time += plan.macro_step;
            self.step += 1;
            self.step_sequence.push(plan.macro_step);
            self.state.append_event(
                EV_STEP_END,
                self.time,
                self.step,
                jobj! { "macro_step" => Json::from_f64(plan.macro_step) },
            );
            self.state.snapshot(self.space, self.time, self.step);
        }

        // 收尾:作用域退出事件
        for fid in &scope_ids {
            let entry = &scopes[fid];
            if !entry.targets.is_empty() {
                self.state.append_event(
                    EV_SCOPE_EXIT,
                    self.time,
                    self.step,
                    jobj! {
                        "function" => Json::from_str(&self.space.functions[*fid].id),
                        "count" => Json::from_i64(entry.targets.len() as i64),
                    },
                );
            }
        }

        // 作用域表放回去(下一步复用)
        self.scopes = scopes;

        Ok(jobj! {
            "advanced" => Json::Bool(!truncated),
            "time" => Json::from_f64(self.time),
            "step" => Json::from_i64(self.step),
            "macro_step" => Json::from_f64(plan.macro_step),
            "substep_size" => Json::from_f64(plan.substep_size),
            "substeps" => Json::from_i64(plan.substeps),
            "executed_calls" => Json::from_i64(executed),
            "refusals" => Json::Arr(plan.refusals.iter().map(|r| Json::from_str(r)).collect()),
            "status" => Json::from_str(self.status),
        })
    }

    // -- A-3 步长合并与细分 -------------------------------------------------

    /// 子步 × 行为 的调用循环(**热路径的主体**)。
    ///
    /// `advance` 与性能探针 `hot_loop` **共用**这一段 ⇒ 两者的口径一致。
    fn run_substeps(
        &mut self,
        plan: &Plan,
        scopes: &mut std::collections::HashMap<usize, ScopeEntry>,
        _scope_ids: &[usize],
    ) -> (i64, bool) {
        let mut executed = 0i64;
        let mut sub_time = self.time;
        let mut truncated = false;
        'outer: for index in 0..plan.substeps {
            let mut sub_size = plan.substep_size;
            if index == plan.substeps - 1 {
                sub_size = self.time + plan.macro_step - sub_time;
            }
            for fid in &plan.order {
                let entry = match scopes.get_mut(fid) {
                    Some(entry) => entry,
                    None => continue,
                };
                if entry.targets.is_empty() {
                    continue;
                }
                if !self.invoke(*fid, entry, sub_time, sub_size) {
                    truncated = true;
                    break 'outer;
                }
                executed += entry.targets.len() as i64;
            }
            sub_time += sub_size;
        }
        (executed, truncated)
    }

    /// **只量子步循环**(性能探针 `hot_loop` 用):作用域冻结 + 子步 × 行为的调用循环。
    ///
    /// **不做**:步事件 · 接触求值 · 历史记录 · 快照 ——
    /// 这几样是"**每步的固定开销**",把它们剔掉才看得出**算法本身**的成本。
    /// ⚠ 这是**测量口径**,不是新的对外动作(对外仍然只有三个动作)。
    pub fn hot_loop(&mut self, dt: Option<f64>) -> Result<Json> {
        let plan = self.plan_step(dt)?;
        let mut scopes = std::mem::take(&mut self.scopes);
        crate::phase_time!(crate::profiling::PH_FREEZE, {
            self.freeze_scopes(self.time, &mut scopes)?
        });
        let mut scope_ids: Vec<usize> = scopes.keys().copied().collect();
        scope_ids.sort_by(|a, b| self.space.functions[*a].id.cmp(&self.space.functions[*b].id));
        let (executed, _truncated) = self.run_substeps(&plan, &mut scopes, &scope_ids);
        self.scopes = scopes;
        Ok(jobj! {
            "executed_calls" => Json::from_i64(executed),
            "substeps" => Json::from_i64(plan.substeps as i64),
        })
    }

    fn plan_step(&mut self, dt: Option<f64>) -> Result<Plan> {
        let t = self.time;
        let mut refusals: Vec<String> = Vec::new();
        let mut caller_requests: Vec<crate::definitions::StepRequest> = self
            .space
            .settings
            .step_requests
            .iter()
            .filter(|request| request.covers(t))
            .cloned()
            .collect();
        if let Some(dt) = dt {
            if dt <= 0.0 {
                return Err(definition_error("BAD_STEP", "run/advance", "步长必须为正"));
            }
            caller_requests.push(crate::definitions::StepRequest {
                start: t,
                end: t + dt,
                max_step: dt,
                reason: "调用方步长请求".to_string(),
            });
        }
        if caller_requests.is_empty() {
            return Err(definition_error(
                "NO_STEP_REQUEST",
                "run/advance",
                format!(
                    "时刻 {} 没有覆盖它的步长请求",
                    crate::units::py_repr(t)
                ),
            )
            .with_suggestion("设置段里给 step_requests,或调用 advance(dt)"));
        }
        let mut macro_step = f64::INFINITY;
        for request in &caller_requests {
            macro_step = macro_step.min(request.max_step.min(request.end - t));
        }
        if macro_step <= 0.0 {
            return Err(definition_error(
                "BAD_STEP",
                "run/advance",
                format!(
                    "时刻 {} 的步长上限不大于 0",
                    crate::units::py_repr(t)
                ),
            ));
        }

        let mut sub = macro_step;
        let mut function_ids: Vec<usize> = (0..self.space.functions.len()).collect();
        function_ids.sort_by(|a, b| {
            self.space.functions[*a].id.cmp(&self.space.functions[*b].id)
        });
        for fid in function_ids {
            let function = &self.space.functions[fid];
            let request = match &function.step_req {
                Some(request) => request,
                None => continue,
            };
            if !function.active_at(t) {
                continue;
            }
            if request.start > t + 1e-12 || request.end < t + macro_step - 1e-12 {
                refusals.push(format!(
                    "步长请求被拒:函数 {} 的步长需求(区间 {}~{},上限 {})未覆盖本步区间[{},{}]",
                    function.id,
                    crate::units::py_repr(request.start),
                    crate::units::py_repr(request.end),
                    crate::units::py_repr(request.max_step),
                    crate::units::py_repr(t),
                    crate::units::py_repr(t + macro_step)
                ));
                continue;
            }
            sub = sub.min(request.max_step);
        }
        if sub <= 0.0 {
            refusals.push("步长请求被拒:细分步长不大于 0".to_string());
            sub = macro_step;
        }
        let mut count = ((macro_step / sub - 1e-9).ceil() as i64).max(1);
        if let Some(limit) = self.space.settings.budget.max_substeps {
            if count > limit {
                refusals.push(format!(
                    "步长请求被拒:细分次数 {} 超出预算 max_substeps={}",
                    count, limit
                ));
                count = limit.max(1);
            }
        }
        let substep_size = macro_step / count as f64;
        for refusal in &refusals {
            if !self.degradations.contains(refusal) {
                self.degradations.push(refusal.clone());
            }
        }
        Ok(Plan {
            macro_step,
            substep_size,
            substeps: count,
            refusals,
            order: self.space.graph.order.clone(),
        })
    }

    // -- A-4 作用域求值与冻结 -----------------------------------------------

    fn freeze_scopes(
        &mut self,
        t: f64,
        scopes: &mut HashMap<usize, ScopeEntry>,
    ) -> Result<()> {
        // ★ 顺序**跨步恒定** ⇒ 用预先算好的(不再每步重排;实测依据 perf-baseline §6.3 M1)
        let function_ids: Vec<usize> = self.function_order.clone();
        for fid in function_ids {
            let function = &self.space.functions[fid];
            if !function.active_at(t) {
                continue;
            }
            let candidates: Vec<OwnerKey> = match function.scope.kind {
                // ★ 成员作用域候选序:**按成员名排序,只算一次**(`Run::new`)。
                Mode::Member => self.member_scope_order.clone(),
                Mode::Pair => self.space.pair_scope_order(),
            };
            let mut selected: Vec<OwnerKey> = Vec::new();
            for owner in candidates {
                match crate::phase_time!(crate::profiling::PH_PREDICATE, {
                    self.predicate_holds(function, &owner)
                }) {
                    (true, _) => selected.push(owner),
                    (false, Some(reason)) => {
                        // ★ P1b:**只在进入跳过集时发一次**(理由变了 ⇒ 视为重新进入)。
                        //   之前每步、每个被跳过的候选都重发同一理由 ⇒ telehand 395 事件/步
                        //   全是同一常量的重复记账(工单 §1.2:no_skip 消融 67.6%)。
                        //   跳过**判定**仍每步做(变量谓词语义不变)⇒ 目标集与原来逐字一致。
                        let key = (fid, self.space.owner_uid(&owner));
                        if self
                            .skip_reported
                            .get(&key)
                            .map(|prev| prev != &reason)
                            .unwrap_or(true)
                        {
                            self.skip_reported.insert(key, reason.clone());
                            self.state.append_event(
                                EV_SCOPE_SKIP,
                                t,
                                self.step,
                                jobj! {
                                    "function" => Json::from_str(&function.id),
                                    "target" => Json::from_str(&self.space.owner_text(&owner)),
                                    "reason" => Json::from_str(&reason),
                                },
                            );
                        }
                    }
                    (false, None) => {}
                }
            }
            // **预备好的调用**:C 字符串与指针表建一次(跨步复用;目标没变就不重建)
            let reuse = scopes
                .get(&fid)
                .map(|entry| entry.targets == selected)
                .unwrap_or(false);
            if reuse {
                // ★ P3:这里原来的 `refresh(&self.state)` 是**死工** ——
                //   `PreparedCall::new` 已经 gather 过一次(含 static_slot),
                //   而 `invoke_batch` 在调用前**无条件再 refresh 一次**并写满每一个位置,
                //   冻结时的这份结果根本没人读。删掉(工单 §3 P3)。
            } else {
                let call = crate::phase_time!(crate::profiling::PH_GLOBAL_SLOT_PREP, {
                    self.build_prepared(function, &selected)?
                });
                scopes.insert(fid, ScopeEntry { targets: selected, call });
            }
        }
        // 不再活跃的函数 ⇒ 从作用域表里拿掉
        scopes.retain(|fid, _| self.space.functions[*fid].active_at(t));
        Ok(())
    }

    fn predicate_holds(
        &mut self,
        function: &FunctionDecl,
        owner: &OwnerKey,
    ) -> (bool, Option<String>) {
        let groups: &[String] = match owner.mode {
            Mode::Member => &self.space.members[owner.index as usize].groups,
            Mode::Pair => &[],
        };
        // ★ P1a:"不拥有"是**否定答案**不是错误 ⇒ 走 `read_by_qid` 的 `Option` 读法,
        //   **不构造** `StructuredError`(旧路径每次不拥有读要建完整结构化错误 ≈ 9 次堆分配,
        //   而 telehand 每步 395 次 ⇒ 全是白扔的理由串)。理由串**只在真的要发事件时**拼一次。
        let mut not_owned_qkey: Option<QuantityKey> = None;
        let state = &self.state;
        let quantity_index = &self.space.quantity_index;
        let space_ref: &crate::definitions::Space = self.space;
        let mut read = |qkey: &QuantityKey| -> std::result::Result<Json, crate::predicates::PredError> {
            match quantity_index.get(qkey) {
                // 未声明 ⇒ 定义错误(写错了),不是"不拥有"
                None => Err(crate::predicates::PredError::Other(format!(
                    "量 {} 未声明",
                    space_ref.quantity_text(qkey)
                ))),
                Some(qid) => match state.read_by_qid(space_ref, *qid as usize, owner) {
                    Some(value) => Ok(value.to_json()),
                    // ★ 不拥有 ⇒ 否定答案;理由串延迟到发事件时再拼(P1a 的全部意义)
                    None => {
                        not_owned_qkey = Some(qkey.clone());
                        Err(crate::predicates::PredError::NotOwned(String::new()))
                    }
                },
            }
        };
        let eval_result =
            crate::predicates::evaluate(&function.scope.predicate, &mut read, groups);
        match eval_result {
            Ok(holds) => (holds, None),
            Err(crate::predicates::PredError::NotOwned(_)) => {
                let reason = match not_owned_qkey.take() {
                    Some(qkey) => format!(
                        "作用域谓词读的量在该作用对象上不存在:量 {} 不属于 {}",
                        self.space.quantity_text(&qkey),
                        self.space.owner_text(owner)
                    ),
                    None => "作用域谓词读的量在该作用对象上不存在".to_string(),
                };
                (false, Some(reason))
            }
            Err(crate::predicates::PredError::Other(reason)) => {
                let err = definition_error(
                    "PREDICATE_ERROR",
                    &format!("functions/{}", function.id),
                    format!("作用域谓词求值失败:{}", reason),
                );
                self.record_failure(&err);
                (false, Some(err.reason))
            }
        }
    }

    // -- A-5 单步执行 -------------------------------------------------------

    /// 调用扩展(批处理整个作用域;失败时退回逐目标调用)。
    fn invoke(
        &mut self,
        fid: usize,
        entry: &mut ScopeEntry,
        t: f64,
        sub_size: f64,
    ) -> bool {
        let function = &self.space.functions[fid];
        if let Some(exhausted) = self.budget_exhausted() {
            self.truncate(exhausted);
            return false;
        }
        let registration = match self
            .registry
            .get(&function.r#impl.id, &function.r#impl.version)
        {
            Some(registration) => registration.clone(),
            None => {
                let err = definition_error(
                    "EXTENSION_NOT_REGISTERED",
                    &format!("extension/{}", function.r#impl.id),
                    format!(
                        "扩展 {}@{} 没有注册",
                        function.r#impl.id, function.r#impl.version
                    ),
                );
                let targets = entry.targets.clone();
                return self.handle_failure(function, &targets, err);
            }
        };

        // 批处理
        match self.invoke_batch(&registration, function, entry, t, sub_size) {
            Ok(()) => {
                // 记账按**逻辑调用次数**(每个作用对象一次)⇒ 与逐目标调用同口径
                self.extension_calls += entry.targets.len() as i64;
                for owner in &entry.targets {
                    self.execution_order
                        .push((fid as u32, self.space.owner_uid(owner)));
                }
                true
            }
            Err(err) => {
                // 批处理失败 ⇒ 退回逐目标调用(语义与逐目标调用一致)
                let targets = entry.targets.clone();
                self.invoke_per_target(fid, &registration, function, &targets, t, sub_size, err)
            }
        }
    }

    /// ★ **读侧对账**(ADR-0061):声明读集 − (**用到** ∪ **作用域谓词消费**)。
    ///
    /// ★ **"用到"= 取过值(`read_mask`) ∨ 解析过槽(`resolve_mask`)**
    /// —— 后者让**条件读**(只在某个分支里才取值)不被误判成"声明了没用"
    /// (实测:`le.projector_pose` 的 `tilt_x`/`tilt_y` 只在"装了投影头"分支里取值)。
    ///
    /// ★ **为什么豁免「谓词读」**——这是**先审检查本身**的结果:
    /// 框架**自己**的契约就写着"**谓词读的量必须写进函数的读集**"
    /// (`loader.rs` 的 `PREDICATE_READ_NOT_DECLARED` ⇒ 装载期就红)
    /// ⇒ 谓词读的量是被**框架**消费的(用来圈定作用对象)⇒ **不是"声明了没用"**。
    /// ⇒ 没有这条豁免,合法的谓词读会被误判成洞(实测会误判 `conf.claim` / `conf.hold`
    /// / `conf.work` / `le.laser_heat` 四个行为)。
    ///
    /// ⇒ 剩下的才是真洞:**扩展自己声明了却既不取值也不找槽** —— 咖啡机 cs-v1 的
    /// `span_max` / `detent_force_max` 正是这一类(已登记为 G-1);
    /// `le.projector_pose` 声明 `head_temp` 却去找不存在的 `projector_temp`
    /// ⇒ **投影头温度漂移修正项一直是 0**(真缺陷,已由本机制抓出)。
    fn unread_reads(&self, function: &FunctionDecl, used_mask: u64) -> Vec<String> {
        let predicate_reads = function.scope.predicate.read_set();
        unused_read_indices(&function.reads, used_mask, &predicate_reads)
            .into_iter()
            .map(|index| self.space.quantity_text(&function.reads[index]))
            .collect()
    }

    fn invoke_batch(
        &mut self,
        registration: &ext::Registration,
        function: &FunctionDecl,
        entry: &mut ScopeEntry,
        t: f64,
        sub_size: f64,
    ) -> Result<()> {
        // 刷新槽里的值(**就地改写;零分配**)
        crate::phase_time!(crate::profiling::PH_GLOBAL_SLOT_PREP, {
            entry.call.refresh(&self.state)
        });
        entry.call.set_time(t, sub_size, sub_size);
        let result = ext::invoke(registration, &mut entry.call);
        if result.status != ext::SIMSPACE_OK {
            return Err(crate::loader::extension_status_error(
                result.status,
                &format!("function/{}", function.id),
                result.message.as_deref(),
                result.error.as_ref(),
            ));
        }
        // 返回值必须是对象(与 Python 参考实现同序:先看返回值,再看写侧对账)
        if let Some(value) = &result.result {
            if !matches!(value, Json::Obj(_)) {
                return Err(definition_error(
                    "BAD_EXTENSION_RESULT",
                    &format!("function/{}", function.id),
                    "扩展返回值必须是字典",
                ));
            }
        } else if let Some(parse_error) = &result.result_parse_error {
            // 返回值**不是合法 JSON**(ADR-0041:裸的 `NaN` / `Infinity`)⇒ 明着报。
            return Err(definition_error(
                "NON_FINITE_RESULT",
                &format!("function/{}", function.id),
                format!("扩展返回值里有非有限值(不是合法 JSON):{}", parse_error),
            ));
        }
        // 写侧对账(按写掩码)
        let mut missing: Vec<String> = Vec::new();
        for (index, qkey) in function.writes.iter().enumerate() {
            if result.write_mask & (1u64 << index) == 0 {
                missing.push(self.space.quantity_text(qkey));
            }
        }
        if !missing.is_empty() {
            return Err(definition_error(
                "WRITE_NOT_PERFORMED",
                &format!("function/{}", function.id),
                format!("声明写 {} 却没写", missing.join(", ")),
            )
            .with_suggestion("写侧对账:声明写 X 必须真写 X")
            .with_detail(crate::jobj! {
                "missing" => Json::Arr(missing.iter().map(|m| Json::from_str(m)).collect()),
            }));
        }
        // ★ **读侧对账**(ADR-0061):声明读集 − (扩展实际消费 ∪ 作用域谓词消费) ⇒ 非空 ⇒ 红。
        //   与写侧**同形** ⇒ 读集从"许愿清单"变成"契约"。
        let unread = self.unread_reads(function, result.read_mask | result.resolve_mask);
        if !unread.is_empty() {
            return Err(definition_error(
                "READ_NOT_PERFORMED",
                &format!("function/{}", function.id),
                format!("声明读 {} 却没读", unread.join(", ")),
            )
            .with_suggestion("读侧对账:声明读 X 必须真读 X")
            .with_detail(crate::jobj! {
                "missing" => Json::Arr(unread.iter().map(|m| Json::from_str(m)).collect()),
            }));
        }
        // 应用写
        // **数值域**(ADR-0041):扩展写出的每个值都必须是有限数 —— **先全查后全写**
        // ⇒ 那次写**不生效**(不是"写了一半")。
        let mut slot_values: Vec<&[f64]> = Vec::with_capacity(function.writes.len());
        for index in 0..function.writes.len() {
            slot_values.push(entry.call.write_values(index));
        }
        if let Some(err) = non_finite_write_error(self.space, function, &slot_values, &entry.targets)
        {
            return Err(err);
        }
        for (index, qkey) in function.writes.iter().enumerate() {
            let qid = function.write_qids[index] as usize;
            let values = slot_values[index];
            let count = entry.targets.len();
            for (position, owner) in entry.targets.iter().enumerate() {
                // ★ **pair 作用域写 member 级量 ⇒ 两片写回**(读侧的镜像)。
                //   槽是"先所有目标的第一个成员、再所有目标的第二个成员"⇒
                //   第 `position` 片写第一个成员、第 `count + position` 片写第二个成员。
                //   (写侧以前按"每个目标一个值"写回 ⇒ member 级量被写到**成员对**头上
                //    ⇒ 槽找不到 ⇒ `QUANTITY_NOT_OWNED` ⇒ 跨成员的写根本写不出去。)
                if qkey.mode == Mode::Member && function.scope.kind == Mode::Pair {
                    let mut owned = 0usize;
                    for which in 0..2 {
                        let slot_position = which * count + position;
                        if slot_position >= values.len() {
                            continue;
                        }
                        let member_owner = self.member_owner_at(owner, which);
                        // ★ **只写"这个成员真的拥有这个量"的那一半** ——
                        //   读侧的"缺席 ⇒ 占位"在这里的镜像(ADR-0046 决策二)。
                        //   两半都不拥有 ⇒ 这个量对这一对**不存在** ⇒ 结构化错误。
                        if self.state.slot_index(qid, &member_owner) == crate::state::NONE {
                            continue;
                        }
                        owned += 1;
                        if let Err(err) = self.state.write_num_by_qid(
                            self.space,
                            qid,
                            qkey,
                            &member_owner,
                            values[slot_position],
                        ) {
                            return Err(err);
                        }
                    }
                    if owned == 0 {
                        return Err(crate::errors::definition_error(
                            "QUANTITY_NOT_OWNED",
                            &format!("state/{}", self.space.quantity_text(qkey)),
                            format!(
                                "量 {} 不属于成员对 {} 的任何一个成员",
                                self.space.quantity_text(qkey),
                                self.space.owner_text(owner)
                            ),
                        ));
                    }
                    continue;
                }
                if position >= values.len() {
                    continue;
                }
                if let Err(err) = self.state.write_num_by_qid(self.space, qid, qkey, owner, values[position]) {
                    return Err(err);
                }
            }
        }
        Ok(())
    }

    fn invoke_per_target(
        &mut self,
        fid: usize,
        registration: &ext::Registration,
        function: &FunctionDecl,
        targets: &[OwnerKey],
        t: f64,
        sub_size: f64,
        batch_error: StructuredError,
    ) -> bool {
        let _ = batch_error;
        for owner in targets {
            let mut call = match self.build_prepared(function, std::slice::from_ref(owner)) {
                Ok(call) => call,
                Err(err) => return self.handle_failure(function, targets, err),
            };
            call.set_time(t, sub_size, sub_size);
            let result = ext::invoke(registration, &mut call);
            if result.status != ext::SIMSPACE_OK {
                let default_location = if result.status == ext::SIMSPACE_ERR_CRASH {
                    format!("functions/{}@{}", function.id, self.space.owner_text(owner))
                } else {
                    format!("function/{}", function.id)
                };
                let err = crate::loader::extension_status_error(
                    result.status,
                    &default_location,
                    result.message.as_deref(),
                    result.error.as_ref(),
                );
                if !self.handle_failure(function, std::slice::from_ref(owner), err) {
                    return false;
                }
                continue;
            }
            if let Some(value) = &result.result {
                if !matches!(value, Json::Obj(_)) {
                    let err = definition_error(
                        "BAD_EXTENSION_RESULT",
                        &format!("function/{}", function.id),
                        "扩展返回值必须是字典",
                    );
                    if !self.handle_failure(function, std::slice::from_ref(owner), err) {
                        return false;
                    }
                    continue;
                }
            } else if let Some(parse_error) = &result.result_parse_error {
                let err = definition_error(
                    "NON_FINITE_RESULT",
                    &format!("function/{}", function.id),
                    format!("扩展返回值里有非有限值(不是合法 JSON):{}", parse_error),
                );
                if !self.handle_failure(function, std::slice::from_ref(owner), err) {
                    return false;
                }
                continue;
            }
            let mut missing: Vec<String> = Vec::new();
            for (index, qkey) in function.writes.iter().enumerate() {
                if result.write_mask & (1u64 << index) == 0 {
                    missing.push(self.space.quantity_text(qkey));
                }
            }
            if !missing.is_empty() {
                let err = definition_error(
                    "WRITE_NOT_PERFORMED",
                    &format!("function/{}", function.id),
                    format!("声明写 {} 却没写", missing.join(", ")),
                )
                .with_suggestion("写侧对账:声明写 X 必须真写 X")
                .with_detail(crate::jobj! {
                    "missing" => Json::Arr(missing.iter().map(|m| Json::from_str(m)).collect()),
                });
                if !self.handle_failure(function, std::slice::from_ref(owner), err) {
                    return false;
                }
                continue;
            }
            // ★ **读侧对账**(ADR-0061):与写侧**同形** ⇒ 声明读却没读 ⇒ 红。
            let unread = self.unread_reads(function, result.read_mask | result.resolve_mask);
            if !unread.is_empty() {
                let err = definition_error(
                    "READ_NOT_PERFORMED",
                    &format!("function/{}", function.id),
                    format!("声明读 {} 却没读", unread.join(", ")),
                )
                .with_suggestion("读侧对账:声明读 X 必须真读 X")
                .with_detail(crate::jobj! {
                    "missing" => Json::Arr(unread.iter().map(|m| Json::from_str(m)).collect()),
                });
                if !self.handle_failure(function, std::slice::from_ref(owner), err) {
                    return false;
                }
                continue;
            }
            let mut slot_values: Vec<&[f64]> = Vec::with_capacity(function.writes.len());
            for index in 0..function.writes.len() {
                slot_values.push(call.write_values(index));
            }
            if let Some(err) =
                non_finite_write_error(self.space, function, &slot_values, std::slice::from_ref(owner))
            {
                // 那次写**不生效**;失败按 `failure_policy` 处理(与别的错误同一口径)。
                if !self.handle_failure(function, std::slice::from_ref(owner), err) {
                    return false;
                }
                continue;
            }
            for (index, qkey) in function.writes.iter().enumerate() {
                let qid = function.write_qids[index] as usize;
                let values = slot_values[index];
                if values.is_empty() {
                    continue;
                }
                if let Err(err) = self.state.write_num_by_qid(self.space, qid, qkey, owner, values[0]) {
                    self.handle_failure(function, std::slice::from_ref(owner), err);
                    return false;
                }
            }
            self.extension_calls += 1;
            self.execution_order
                .push((fid as u32, self.space.owner_uid(owner)));
        }
        true
    }

    /// 构造一次**预备好的调用**(作用域冻结时建一次;步内复用)。
    fn build_prepared(
        &self,
        function: &FunctionDecl,
        targets: &[OwnerKey],
    ) -> Result<ext::PreparedCall> {
        let scope_kind = function.scope.kind;
        let mut read_plans: Vec<ext::SlotPlan> = Vec::new();
        let mut reads: Vec<(String, String)> = Vec::new();
        for (index, qkey) in function.reads.iter().enumerate() {
            reads.push((
                self.space.names.get(qkey.name).to_string(),
                qkey.mode.as_str().to_string(),
            ));
            let qid = function.read_qids[index] as usize;
            read_plans.push(self.slot_plan(*qkey, qid, scope_kind, targets));
        }
        let mut write_plans: Vec<ext::SlotPlan> = Vec::new();
        let mut writes: Vec<(String, String)> = Vec::new();
        for (index, qkey) in function.writes.iter().enumerate() {
            writes.push((
                self.space.names.get(qkey.name).to_string(),
                qkey.mode.as_str().to_string(),
            ));
            let qid = function.write_qids[index] as usize;
            write_plans.push(self.slot_plan(*qkey, qid, scope_kind, targets));
        }
        let mut target_ids: Vec<CString> = Vec::with_capacity(targets.len());
        let mut member_a: Vec<CString> = Vec::with_capacity(targets.len());
        let mut member_b: Vec<CString> = Vec::with_capacity(targets.len());
        for owner in targets {
            target_ids.push(cstring(&self.space.target_id_of(owner)));
            match owner.mode {
                Mode::Member => {
                    member_a.push(cstring(self.space.member_name(owner.index)));
                    member_b.push(CString::default());
                }
                Mode::Pair => {
                    let (a, b) = self.space.pair_members[owner.index as usize];
                    member_a.push(cstring(self.space.member_name(a)));
                    member_b.push(cstring(self.space.member_name(b)));
                }
            }
        }
        let target_kinds: Vec<Mode> = targets.iter().map(|owner| owner.mode).collect();
        // ★ 函数的**参数表**交给扩展(X2:声明式公式的公式/参数/量纲都在这儿)
        //   —— 原样传(扩展自己解释),内核**不解释公式**(⇒ 换实现只改 `impl.id` 一行)。
        let params = if function.params.as_obj().map(|items| items.is_empty()).unwrap_or(true) {
            None
        } else {
            Some(crate::json::to_string(&function.params))
        };
        Ok(ext::PreparedCall::new(
            ext::CallSpec {
                kind: ext::SIMSPACE_CALL_FUNCTION,
                target_ids,
                member_a,
                member_b,
                target_kinds,
                reads,
                writes,
                read_plans,
                write_plans,
                params,
            },
            &self.state,
        ))
    }

    /// 一个槽的**取数计划**(作用域冻结时算一次)。
    ///
    /// * 归属模式与作用域类别**相同** ⇒ 每个目标一个值;
    /// * 作用域是成员对、量是成员级 ⇒ **两片**(先这对的第一个成员,再第二个)——
    ///   这是"成员对作用域里读成员级量"的唯一定义(成员由外部给定,不是常量);
    /// * 其余 ⇒ 全 0(数值槽)。
    fn slot_plan(
        &self,
        qkey: QuantityKey,
        qid: usize,
        scope_kind: Mode,
        targets: &[OwnerKey],
    ) -> ext::SlotPlan {
        let mut indices: Vec<u32> = Vec::new();
        if qkey.mode == scope_kind {
            // 每个目标一个值
            for owner in targets {
                indices.push(self.state.slot_index(qid, owner));
            }
        } else if qkey.mode == Mode::Member && scope_kind == Mode::Pair {
            // **两片布局**:先所有目标的第一个成员,再所有目标的第二个成员
            for which in 0..2 {
                for owner in targets {
                    let member_owner = self.member_owner_at(owner, which);
                    indices.push(self.state.slot_index(qid, &member_owner));
                }
            }
        } else {
            // 归属模式不匹配 ⇒ 没有值
            for _ in targets {
                indices.push(NONE);
            }
            return ext::SlotPlan {
                qid,
                indices,
                text: false,
                static_slot: self.space.quantities[qid].is_attribute,
            };
        }
        // 文本槽 ⇔ 这个量是文本 **且** 至少有一个位置真的有值
        let text = self.space.quantities[qid].text_kind
            && indices.iter().any(|&index| index != NONE);
        ext::SlotPlan {
            qid,
            indices,
            text,
            // ★ P2:冻结属性 ⇒ static_slot(见 ext.rs SlotPlan 字段注)
            static_slot: self.space.quantities[qid].is_attribute,
        }
    }

    /// 归属键的第 ``which`` 个成员(成员作用域只有第一个)。
    fn member_owner_at(&self, owner: &OwnerKey, which: usize) -> OwnerKey {
        match owner.mode {
            Mode::Member => OwnerKey::member(owner.index),
            Mode::Pair => {
                let (a, b) = self.space.pair_members[owner.index as usize];
                OwnerKey::member(if which == 0 { a } else { b })
            }
        }
    }

    fn handle_failure(
        &mut self,
        function: &FunctionDecl,
        targets: &[OwnerKey],
        error: StructuredError,
    ) -> bool {
        self.record_failure(&error);
        let target = targets
            .first()
            .map(|owner| self.space.owner_text(owner))
            .unwrap_or_default();
        self.state.append_event(
            EV_FAILURE,
            self.time,
            self.step,
            jobj! {
                "function" => Json::from_str(&function.id),
                "target" => Json::from_str(&target),
                "category" => Json::from_str(error.category),
                "code" => Json::from_str(&error.code),
                "reason" => Json::from_str(&error.reason),
            },
        );
        if self.status == STATUS_NORMAL {
            self.status = if error.category == CATEGORY_DEFINITION {
                STATUS_INVALID
            } else {
                STATUS_CRASH
            };
        }
        function.failure_policy != "abort"
    }

    fn record_failure(&mut self, error: &StructuredError) {
        self.failures.push(error.to_json());
    }

    // -- 接触 ---------------------------------------------------------------

    fn record_contacts(&mut self) {
        crate::phase_time!(crate::profiling::PH_CONTACT_RUNTIME, {
        if self.space.settings.contact.is_none() {
            return;
        }
        // ★ **落成状态量**：接触结果写进空间声明的对级量 ⇒ **判据读得到**
        //   （写槽机制与普通行为一样 ⇒ C ABI 不变 ⇒ 只扩了"接触路径"这一种用法）。
        let result = contact::evaluate_contacts_and_commit(
            self.space,
            self.registry,
            &mut self.state,
            &mut self.contact_candidates,
        );
        let result = match result {
            Ok(result) => result,
            Err(exc) => {
                self.record_failure(&exc);
                self.status = if exc.category == crate::errors::CATEGORY_CRASH {
                    STATUS_CRASH
                } else {
                    STATUS_INVALID
                };
                return;
            }
        };
        let current: Vec<String> = result
            .get("pairs")
            .and_then(|v| v.as_arr())
            .map(|pairs| {
                let mut ids: Vec<String> = pairs
                    .iter()
                    .filter_map(|entry| {
                        entry.get("target_id").and_then(|v| v.as_str()).map(|s| s.to_string())
                    })
                    .collect();
                ids.sort();
                ids
            })
            .unwrap_or_default();
        // 两个列表都**有序** ⇒ 归并求差(不是 O(n²) 的 contains)
        let previous = std::mem::take(&mut self.last_contacts);
        let mut established: Vec<&String> = Vec::new();
        let mut lost: Vec<&String> = Vec::new();
        {
            let mut left = 0usize;
            let mut right = 0usize;
            while left < current.len() && right < previous.len() {
                match current[left].cmp(&previous[right]) {
                    std::cmp::Ordering::Less => {
                        established.push(&current[left]);
                        left += 1;
                    }
                    std::cmp::Ordering::Greater => {
                        lost.push(&previous[right]);
                        right += 1;
                    }
                    std::cmp::Ordering::Equal => {
                        left += 1;
                        right += 1;
                    }
                }
            }
            while left < current.len() {
                established.push(&current[left]);
                left += 1;
            }
            while right < previous.len() {
                lost.push(&previous[right]);
                right += 1;
            }
        }
        crate::phase_time!(crate::profiling::PH_EVENTS, {
            for target in &established {
                self.state.append_event(
                    EV_CONTACT_ESTABLISHED,
                    self.time,
                    self.step,
                    jobj! { "target" => Json::from_str(target) },
                );
            }
            for target in &lost {
                self.state.append_event(
                    EV_CONTACT_LOST,
                    self.time,
                    self.step,
                    jobj! { "target" => Json::from_str(target) },
                );
            }
        });
        crate::phase_time!(crate::profiling::PH_EVENTS, {
        if let Some(unresolved) = result.get("unresolved").and_then(|v| v.as_arr()) {
            for entry in unresolved {
                let target_id = entry
                    .get("target_id")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string();
                let kind = entry
                    .get("point")
                    .and_then(|p| p.get("kind"))
                    .and_then(|v| v.as_str())
                    .unwrap_or("contact")
                    .to_string();
                let label = format!("{}:{}", target_id, kind);
                self.state.append_event(
                    EV_CONTACT_UNRESOLVED,
                    self.time,
                    self.step,
                    jobj! { "target" => Json::from_str(&target_id) },
                );
                if !self.unresolved_contacts.contains(&label) {
                    self.unresolved_contacts.push(label);
                }
            }
        }
        });
        self.last_contacts = current;
        })
    }

    /// **求接触**:只读、幂等、不写状态。
    pub fn contacts(&self) -> Result<Json> {
        let mut cache = self.contact_candidates.clone();
        let result = contact::evaluate_contacts_cached(
            self.space,
            self.registry,
            &self.state,
            &mut cache,
        )?;
        let current: Vec<String> = result
            .get("pairs")
            .and_then(|v| v.as_arr())
            .map(|pairs| {
                let mut ids: Vec<String> = pairs
                    .iter()
                    .filter_map(|entry| {
                        entry.get("target_id").and_then(|v| v.as_str()).map(|s| s.to_string())
                    })
                    .collect();
                ids.sort();
                ids
            })
            .unwrap_or_default();
        let previous = &self.last_contacts;
        let established: Vec<Json> = current
            .iter()
            .filter(|t| !previous.contains(t))
            .map(|t| Json::from_str(t))
            .collect();
        let lost: Vec<Json> = previous
            .iter()
            .filter(|t| !current.contains(t))
            .map(|t| Json::from_str(t))
            .collect();
        let mut result = result;
        result.set("established", Json::Arr(established));
        result.set("lost", Json::Arr(lost));
        result.set(
            "target_ids",
            Json::Arr(current.iter().map(|t| Json::from_str(t)).collect()),
        );
        Ok(result)
    }

    // -- 动作三:出判定 -----------------------------------------------------

    pub fn judge(&mut self, criterion_id: &str, target_ids: &[String]) -> Result<Vec<JudgementRecord>> {
        let criterion = match self.space.criterion(criterion_id) {
            Some(criterion) => criterion.clone(),
            None => {
                let mut available: Vec<String> =
                    self.space.criteria.iter().map(|c| c.id.clone()).collect();
                available.sort();
                return Err(definition_error(
                    "UNKNOWN_CRITERION",
                    &format!("criteria/{}", criterion_id),
                    format!("没有这个判据:{}", criterion_id),
                )
                .with_detail(crate::jobj! {
                    "available" => Json::Arr(available.iter().map(|a| Json::from_str(a)).collect()),
                }));
            }
        };
        let mut unevaluated: Vec<String> = self
            .space
            .criteria
            .iter()
            .map(|c| c.id.clone())
            .filter(|id| id != criterion_id && !self.evaluated_criteria.contains(id))
            .collect();
        unevaluated.sort();
        unevaluated.dedup();

        let mut records: Vec<JudgementRecord> = Vec::new();
        for target_id in target_ids {
            let owner = match self.space.target_by_id(target_id) {
                Some(owner) => owner,
                None => {
                    return Err(definition_error(
                        "UNKNOWN_TARGET",
                        &format!("judge/{}", criterion_id),
                        format!("作用对象标识不存在:{}", target_id),
                    )
                    .with_suggestion("作用对象标识必须外部给定(A20)")
                    .with_detail(crate::jobj! {
                        "target" => Json::from_str(target_id),
                    }))
                }
            };
            let extra = Extra {
                unevaluated_criteria: unevaluated.clone(),
                unsatisfied_step_requests: self.degradations.clone(),
                unresolved_contact_events: self.unresolved_contacts.clone(),
            };
            let record = if self.status == STATUS_BUDGET {
                self.truncated_record(&criterion, target_id, &extra)
            } else {
                let outcome = crate::phase_time!(crate::profiling::PH_CRITERIA, {
                    criteria::evaluate_criterion(
                        self.space,
                        self.registry,
                        &criterion,
                        &owner,
                        target_id,
                        &self.state,
                        self.time,
                        &extra,
                    )
                });
                if let Some(error) = outcome.error {
                    self.record_failure(&error);
                    if self.status == STATUS_NORMAL {
                        self.status = STATUS_INVALID;
                    }
                }
                outcome.record
            };
            records.push(record.clone());
            self.state.append_event(
                EV_JUDGEMENT,
                self.time,
                self.step,
                jobj! {
                    "criterion" => Json::from_str(criterion_id),
                    "target" => Json::from_str(target_id),
                    "conclusion" => Json::from_str(&record.conclusion),
                },
            );
        }
        self.evaluated_criteria.insert(criterion_id.to_string());
        self.records.extend(records.iter().cloned());
        Ok(records)
    }

    fn truncated_record(
        &self,
        criterion: &crate::definitions::CriterionDecl,
        target_id: &str,
        extra: &Extra,
    ) -> JudgementRecord {
        let witness = crate::records::make_witness(
            self.time,
            target_id,
            "(未判定)",
            Json::Null,
            Json::Null,
            Json::Null,
            false,
            crate::units::UNDECLARED_DIMENSION,
            "",
        );
        let dependency = crate::records::make_dependency(
            &criterion.id,
            &criterion.params,
            &criterion.r#impl.id,
            &criterion.r#impl.version,
            Json::obj(),
        );
        let mut requests = extra.unsatisfied_step_requests.clone();
        requests.push("运行被截断(预算耗尽):系统没能把这次判定跑完".to_string());
        let uncovered = crate::records::make_uncovered(
            extra.unevaluated_criteria.clone(),
            requests,
            extra.unresolved_contact_events.clone(),
        );
        JudgementRecord::new(CONC_UNKNOWN, witness, dependency, uncovered)
    }

    // -- 产物 ---------------------------------------------------------------

    pub fn summary(&self) -> Json {
        let mut uncovered_count = 0usize;
        for record in &self.records {
            let uncovered = &record.uncovered;
            for key in [
                "unevaluated_criteria",
                "unsatisfied_step_requests",
                "unresolved_contact_events",
            ] {
                uncovered_count += uncovered
                    .get(key)
                    .and_then(|v| v.as_arr())
                    .map(|items| items.len())
                    .unwrap_or(0);
            }
        }
        let budget_used = jobj! {
            "steps" => Json::from_i64(self.step),
            "extension_calls" => Json::from_i64(self.extension_calls),
            "wall_seconds" => Json::from_f64((self.wall_used() * 1e6).round() / 1e6),
            "time" => Json::from_f64(self.time),
        };
        build_summary(
            self.status,
            &self.records,
            &self.failures,
            &budget_used,
            &self.space.settings.budget.to_json(),
            uncovered_count,
            &self.degradations,
        )
    }

    pub fn provenance(&self) -> Json {
        let mut extensions: Vec<(String, String)> = Vec::new();
        for function in &self.space.functions {
            let identity = (
                function.r#impl.id.clone(),
                function.r#impl.version.clone(),
            );
            if !extensions.contains(&identity) {
                extensions.push(identity);
            }
        }
        for criterion in &self.space.criteria {
            let identity = (
                criterion.r#impl.id.clone(),
                criterion.r#impl.version.clone(),
            );
            if !extensions.contains(&identity) {
                extensions.push(identity);
            }
        }
        if let Some(contact) = &self.space.settings.contact {
            let identity = (contact.r#impl.id.clone(), contact.r#impl.version.clone());
            if !extensions.contains(&identity) {
                extensions.push(identity);
            }
        }
        build_provenance(
            &self.space.id,
            &self.space.id,
            &extensions,
            &self.params,
            self.space.settings.seed,
            &self.step_sequence,
            &record_policy_json(&self.space.settings.record_policy),
            &self.space.settings.parallel,
            &read_ledger_json(&self.space.settings.read_ledger),
        )
    }

    /// 四类退出码(C2-B8):正常 / 预算耗尽 / 非法定义 / 崩溃。
    pub fn exit_code(&self) -> i32 {
        if self.status == STATUS_INVALID {
            return EXIT_INVALID;
        }
        if self.status == STATUS_BUDGET {
            return EXIT_UNKNOWN;
        }
        if self.status == STATUS_CRASH {
            return EXIT_CRASH;
        }
        if self.records.is_empty() {
            return EXIT_OK;
        }
        if self.records.iter().all(|r| r.conclusion == CONC_HELD) {
            EXIT_OK
        } else {
            EXIT_NOT_HELD
        }
    }
}

/// **数值域**(ADR-0041):扩展写出的每个值都必须是**有限数**。
///
/// 非有限 ⇒ **违约** ⇒ 那次写**不生效** + 结构化错误(分类 `definition` ⇒ 退出码 2)。
/// 位置写清"量@归属键";原因写清"谁写的、哪个量、什么值";见证点带上同样的三项。
///
/// ⚠ 与聚合侧的 `NON_FINITE_HISTORY` **分开**:这里的责任人就是**本次调用**。
fn non_finite_write_error(
    space: &Space,
    function: &FunctionDecl,
    slot_values: &[&[f64]],
    owners: &[OwnerKey],
) -> Option<StructuredError> {
    for (index, qkey) in function.writes.iter().enumerate() {
        let values = match slot_values.get(index) {
            Some(values) => *values,
            None => continue,
        };
        for (position, owner) in owners.iter().enumerate() {
            let value = match values.get(position) {
                Some(value) => *value,
                None => continue,
            };
            if value.is_finite() {
                continue;
            }
            let quantity = space.quantity_text(qkey);
            let owner_text = space.owner_text(owner);
            return Some(
                definition_error(
                    "NON_FINITE_VALUE",
                    &format!("state/{}@{}", quantity, owner_text),
                    format!(
                        "扩展写了非有限值:{}@{} = {}",
                        quantity,
                        owner_text,
                        crate::units::non_finite_text(value)
                    ),
                )
                .with_suggestion("扩展自己发现数值坏了就返回非 0 状态,不要把非有限值写出来")
                .with_witness(jobj! {
                    "function" => Json::from_str(&function.id),
                    "quantity" => Json::from_str(&quantity),
                    "owner" => Json::from_str(&owner_text),
                    "value" => Json::from_str(crate::units::non_finite_text(value)),
                })
                .with_detail(jobj! {
                    "function" => Json::from_str(&function.id),
                    "quantity" => Json::from_str(&quantity),
                    "owner" => Json::from_str(&owner_text),
                    "value" => Json::from_str(crate::units::non_finite_text(value)),
                }),
            );
        }
    }
    None
}

/// 一步的方案。
pub struct Plan {
    pub macro_step: f64,
    pub substep_size: f64,
    pub substeps: i64,
    pub refusals: Vec<String>,
    pub order: Vec<usize>,
}

fn record_policy_json(policy: &crate::definitions::RecordPolicy) -> Json {
    let mut items: Vec<(String, Json)> = vec![
        ("mode".to_string(), Json::from_str(&policy.mode)),
        ("block_size".to_string(), Json::from_i64(policy.block_size as i64)),
    ];
    if let Some(every) = policy.sample_every {
        items.push(("sample_every".to_string(), Json::from_i64(every as i64)));
    }
    Json::Obj(items)
}

fn read_ledger_json(ledger: &crate::definitions::ReadLedger) -> Json {
    jobj! { "max_entries" => Json::from_i64(ledger.max_entries as i64) }
}

/// C 字符串(内部有 NUL ⇒ 截断;ABI 的指针**步内稳定**)。
pub(crate) fn cstring(text: &str) -> CString {
    CString::new(text).unwrap_or_default()
}

/// ★ **读侧对账的纯判定**(ADR-0061):哪些声明读**没用上**。
///
/// * `reads` —— 函数的声明读集(顺序 = 槽下标);
/// * `used_mask` —— 第 i 位 = 第 i 条声明读**被用到**(取过值 ∨ 解析过槽);
/// * `predicate_reads` —— **作用域谓词**读到的量(框架消费 ⇒ 不算"没用")。
///
/// ⇒ 返回**没用上**的读集下标(顺序与 `reads` 一致)。
pub fn unused_read_indices(
    reads: &[crate::definitions::QuantityKey],
    used_mask: u64,
    predicate_reads: &[crate::definitions::QuantityKey],
) -> Vec<usize> {
    let mut unused: Vec<usize> = Vec::new();
    for (index, qkey) in reads.iter().enumerate() {
        if used_mask & (1u64 << index) != 0 {
            continue; // 扩展用到过(取值或解析槽)
        }
        if predicate_reads.contains(qkey) {
            continue; // 框架(作用域谓词)消费过
        }
        unused.push(index);
    }
    unused
}

#[cfg(test)]
mod read_reconcile_tests {
    use super::*;
    use crate::definitions::{Mode, QuantityKey};

    fn key(name: u32) -> QuantityKey {
        QuantityKey { name, mode: Mode::Member }
    }

    /// ★ **读侧对账**(ADR-0061)的三条判据,白盒逐条钉住:
    /// ① 用到(取值 ∨ 解析槽)⇒ 不算没用;
    /// ② **作用域谓词**读过 ⇒ 不算没用(框架消费);
    /// ③ 都没 ⇒ 算没用(⇒ 运行期报红 `READ_NOT_PERFORMED`)。
    #[test]
    fn unused_reads_follows_used_and_predicate() {
        let reads = vec![key(0), key(1), key(2), key(3)];
        // ① 只"用"了第 0 条(位 0)
        assert_eq!(unused_read_indices(&reads, 0b0001, &[]), vec![1, 2, 3]);
        // ② 第 1 条是谓词读的 ⇒ 豁免
        assert_eq!(unused_read_indices(&reads, 0b0001, &[key(1)]), vec![2, 3]);
        // ③ 第 2 条也被用到 ⇒ 也不在结果里
        assert_eq!(unused_read_indices(&reads, 0b0101, &[key(1)]), vec![3]);
        // 全部用到 ⇒ 没有没用上的
        assert!(unused_read_indices(&reads, 0b1111, &[]).is_empty());
    }

    /// ★ **掩码位与槽下标同序**——`runtime.rs` 建读槽时按 `function.reads` 的顺序推
    /// ⇒ 第 i 位**就是**第 i 条声明读 ⇒ 对账不会错位。
    #[test]
    fn mask_bits_align_with_read_order() {
        let reads = vec![key(0), key(1)];
        // 只用到第 1 条(位 1)⇒ 没用上的是第 0 条
        assert_eq!(unused_read_indices(&reads, 0b10, &[]), vec![0]);
    }
}
