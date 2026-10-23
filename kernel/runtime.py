"""运行期:时间步循环 · 步长合并 · 作用域冻结 · 拓扑序调用 · 接触 · 判定 · 产物。

设计依据:``docs/design/implementation-spec.md`` §4 A-3/A-4/A-5/A-8/A-9/A-13/A-16 ·
``docs/design/system-anatomy.md`` §4.1(三个动作)· §5.2(时间结构)· §6(并行层:本轮只留接口)。

**三个动作**就是全部对外接口:
* :meth:`Run.advance` —— **推进一步**(有副作用、不幂等);
* :meth:`Run.contacts` —— **求接触**(只读、幂等、不写状态);
* :meth:`Run.judge` —— **出判定**(只读、逐作用对象、一对象一条)。

本轮**不做**:批量台账(M2)· 并行切分(M3)· 续算复核(M4)· 跨机(M5)——
但接口留好:作用对象标识外部给定(A20)· 读写集装载期可判定(A19)。
"""

from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .contact import evaluate_contacts
from .criteria import evaluate_criterion
from .definitions import (
    MODE_MEMBER,
    FunctionDecl,
    OwnerKey,
    Space,
    StepRequest,
    member_owner,
    owner_text,
)
from .errors import (
    EXIT_CRASH,
    EXIT_INVALID,
    EXIT_NOT_HELD,
    EXIT_OK,
    EXIT_UNKNOWN,
    STATUS_BUDGET,
    STATUS_CRASH,
    STATUS_INVALID,
    STATUS_NORMAL,
    StructuredError,
    crash_error,
    definition_error,
    resource_error,
)
from .extensions import Registry, invoke_runtime
from .predicates import evaluate_predicate
from .records import (
    CONC_HELD,
    JudgementRecord,
    build_provenance,
    build_summary,
    make_uncovered,
)
from .state import (
    EV_CONTACT_ESTABLISHED,
    EV_CONTACT_LOST,
    EV_CONTACT_UNRESOLVED,
    EV_FAILURE,
    EV_JUDGEMENT,
    EV_SCOPE_ENTER,
    EV_SCOPE_EXIT,
    EV_STEP_BEGIN,
    EV_STEP_END,
    EV_TRUNCATION,
    StateStore,
)


class Run:
    """一次运行 = 一个 Space 定义的一次执行。**与 Space 隔离**(anatomy §1)。"""

    def __init__(
        self,
        space: Space,
        registry: Optional[Registry] = None,
        params: Optional[Dict[str, Any]] = None,
        external_slots: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.space = space
        self.registry = registry or space.registry or Registry()
        self.params = dict(space.settings.params)
        if params:
            self.params.update(params)
        self.state = StateStore(space, space.settings.record_policy)
        self._tracked = self._collect_tracked()
        self.state.initialise(self._tracked)
        for name, value in (external_slots or {}).items():
            self.state.put_external(name, value)

        self.time = 0.0
        self.step = 0
        self.status = STATUS_NORMAL
        self.failures: List[Dict[str, Any]] = []
        self.degradations: List[str] = []
        self.records: List[JudgementRecord] = []
        self.execution_order: List[Tuple[str, str]] = []
        self.step_sequence: List[float] = []
        self._evaluated_criteria: set = set()
        self._unresolved_contacts: List[str] = []
        self._last_contacts: List[str] = []
        self._extension_calls = 0
        self._wall_start = time.monotonic()

    # -- 内部 ---------------------------------------------------------------

    def _collect_tracked(self) -> set:
        """需要留历史的量 = 判据读集的并集(读账的来源)。"""
        tracked = set()
        for crit in self.space.criteria.values():
            tracked.update(crit.reads)
        return tracked

    def _wall_used(self) -> float:
        return time.monotonic() - self._wall_start

    def _budget_exhausted(self) -> Optional[StructuredError]:
        budget = self.space.settings.budget
        if budget.max_steps is not None and self.step >= budget.max_steps:
            return resource_error(
                "BUDGET_STEPS",
                f"run/step={self.step}",
                f"步数预算耗尽(上限 {budget.max_steps})",
                witness={"step": self.step, "limit": budget.max_steps},
            )
        if budget.max_wall_seconds is not None and self._wall_used() > budget.max_wall_seconds:
            return resource_error(
                "BUDGET_WALL",
                f"run/step={self.step}",
                f"时长预算耗尽(上限 {budget.max_wall_seconds}s)",
                witness={"elapsed": self._wall_used(), "limit": budget.max_wall_seconds},
            )
        if budget.max_extension_calls is not None and self._extension_calls >= budget.max_extension_calls:
            return resource_error(
                "BUDGET_CALLS",
                f"run/step={self.step}",
                f"调用次数预算耗尽(上限 {budget.max_extension_calls})",
                witness={"calls": self._extension_calls, "limit": budget.max_extension_calls},
            )
        return None

    def _truncate(self, err: StructuredError) -> None:
        """结构化截断:运行状态 = 预算耗尽,**不是**"跑完没通过"。"""
        self.status = STATUS_BUDGET
        self.failures.append(err.to_dict())
        self.state.append_event(
            EV_TRUNCATION, self.time, self.step, {"reason": err.reason, "code": err.code}
        )

    # -- 动作一:推进一步 ---------------------------------------------------

    def advance(self, dt: Optional[float] = None) -> Dict[str, Any]:
        """推进一步。**有副作用、不幂等。**"""
        if self.status in (STATUS_BUDGET, STATUS_CRASH, STATUS_INVALID):
            return {
                "advanced": False,
                "reason": f"运行已终止(状态={self.status})",
                "time": self.time,
                "step": self.step,
            }
        exhausted = self._budget_exhausted()
        if exhausted is not None:
            self._truncate(exhausted)
            return {
                "advanced": False,
                "reason": exhausted.reason,
                "time": self.time,
                "step": self.step,
            }

        plan = self._plan_step(dt)
        self.state.append_event(
            EV_STEP_BEGIN,
            self.time,
            self.step,
            {"macro_step": plan["macro_step"], "substeps": plan["substeps"]},
        )

        # 作用域冻结:步初求值一次,步内不再求值(拓扑变化下一步才生效)
        scopes = self._freeze_scopes(self.time)
        for fid, targets in sorted(scopes.items()):
            if not targets:
                continue
            self.state.append_event(
                EV_SCOPE_ENTER,
                self.time,
                self.step,
                {"function": fid, "targets": [self.space.target_id_of(o) for o in targets]},
            )

        executed = 0
        truncated = False
        executed, truncated = self._run_substeps(plan, scopes)
        if truncated:
            return self._finish_step(plan, executed, scopes, truncated=True)

        # 步末:接触求值(只读)→ 事件;历史;快照
        self._record_contacts()
        self.state.record_history(self.time + plan["macro_step"])
        self.time += plan["macro_step"]
        self.step += 1
        self.step_sequence.append(plan["macro_step"])
        self.state.append_event(EV_STEP_END, self.time, self.step, {"macro_step": plan["macro_step"]})
        self.state.snapshot(self.time, self.step)
        return self._finish_step(plan, executed, scopes, truncated=False)

    def _run_substeps(
        self, plan: Dict[str, Any], scopes: Dict[str, List[OwnerKey]]
    ) -> Tuple[int, bool]:
        """子步 × 行为 的调用循环(**热路径的主体**)。

        `advance` 与性能探针 `hot_loop` **共用**这一段 ⇒ 两者的口径一致。
        """
        executed = 0
        sub_time = self.time
        for index in range(plan["substeps"]):
            sub_size = plan["substep_size"]
            if index == plan["substeps"] - 1:
                sub_size = self.time + plan["macro_step"] - sub_time
            for fid in plan["order"]:
                fn = self.space.functions[fid]
                targets = scopes.get(fid) or []
                for owner in targets:
                    if not self._invoke(fn, owner, sub_time, sub_size):
                        return executed, True
                    executed += 1
            sub_time += sub_size
        return executed, False

    def hot_loop(self, dt: Optional[float] = None) -> Dict[str, Any]:
        """**只量子步循环**(性能探针 `hot_loop` 用):作用域冻结 + 子步 × 行为的调用循环。

        **不做**:步事件 · 接触求值 · 历史记录 · 快照 ——
        这几样是"**每步的固定开销**",把它们剔掉才看得出**算法本身**的成本。
        ⚠ 这是**测量口径**,不是新的对外动作(对外仍然只有三个动作)。
        """
        plan = self._plan_step(dt)
        scopes = self._freeze_scopes(self.time)
        executed, _truncated = self._run_substeps(plan, scopes)
        return {"executed_calls": executed, "substeps": plan["substeps"]}

    def _finish_step(
        self,
        plan: Dict[str, Any],
        executed: int,
        scopes: Dict[str, List[OwnerKey]],
        truncated: bool,
    ) -> Dict[str, Any]:
        for fid, targets in sorted(scopes.items()):
            if targets:
                self.state.append_event(
                    EV_SCOPE_EXIT, self.time, self.step, {"function": fid, "count": len(targets)}
                )
        return {
            "advanced": not truncated,
            "time": self.time,
            "step": self.step,
            "macro_step": plan["macro_step"],
            "substep_size": plan["substep_size"],
            "substeps": plan["substeps"],
            "executed_calls": executed,
            "refusals": list(plan["refusals"]),
            "status": self.status,
        }

    # -- A-3 步长合并与细分 -------------------------------------------------

    def _plan_step(self, dt: Optional[float]) -> Dict[str, Any]:
        """合并步长请求 ⇒ 细分方案(或拒绝并说明原因)。

        规则:**请求是上限;系统可更细、不得更粗**。
        """
        t = self.time
        refusals: List[str] = []
        caller_requests: List[StepRequest] = [
            r for r in self.space.settings.step_requests if r.covers(t)
        ]
        if dt is not None:
            if dt <= 0:
                raise definition_error("BAD_STEP", "run/advance", "步长必须为正")
            caller_requests.append(StepRequest(t, t + dt, dt, "调用方步长请求"))
        if not caller_requests:
            raise definition_error(
                "NO_STEP_REQUEST",
                "run/advance",
                f"时刻 {t} 没有覆盖它的步长请求",
                suggestion="设置段里给 step_requests,或调用 advance(dt)",
            )
        macro = min(min(r.max_step, r.end - t) for r in caller_requests)
        if macro <= 0:
            raise definition_error("BAD_STEP", "run/advance", f"时刻 {t} 的步长上限不大于 0")

        # 函数级请求(细化)—— 区间没覆盖本步 ⇒ 拒绝并说明原因
        sub = macro
        for fid in sorted(self.space.functions):
            fn = self.space.functions[fid]
            req = fn.step_req
            if req is None or not fn.active_at(t):
                continue
            if req.start > t + 1e-12 or req.end < t + macro - 1e-12:
                refusals.append(
                    f"步长请求被拒:函数 {fid} 的步长需求(区间 {req.start}~{req.end},"
                    f"上限 {req.max_step})未覆盖本步区间[{t},{t + macro}]"
                )
                continue
            sub = min(sub, req.max_step)
        if sub <= 0:
            refusals.append("步长请求被拒:细分步长不大于 0")
            sub = macro

        count = max(1, int(math.ceil(macro / sub - 1e-9)))
        limit = self.space.settings.budget.max_substeps
        if limit is not None and count > limit:
            refusals.append(
                f"步长请求被拒:细分次数 {count} 超出预算 max_substeps={limit}"
            )
            count = max(1, limit)
        substep_size = macro / count
        for refusal in refusals:
            if refusal not in self.degradations:
                self.degradations.append(refusal)
        return {
            "macro_step": macro,
            "substep_size": substep_size,
            "substeps": count,
            "refusals": refusals,
            "order": list(self.space.graph.order),
        }

    # -- A-4 作用域求值与冻结 -----------------------------------------------

    def _freeze_scopes(self, t: float) -> Dict[str, List[OwnerKey]]:
        scopes: Dict[str, List[OwnerKey]] = {}
        for fid in sorted(self.space.functions):
            fn = self.space.functions[fid]
            if not fn.active_at(t):
                continue
            if fn.scope.kind == MODE_MEMBER:
                candidates: List[OwnerKey] = [member_owner(m) for m in sorted(self.space.members)]
            else:
                candidates = sorted(self.space.pairs.keys(), key=owner_text)
            selected: List[OwnerKey] = []
            for owner in candidates:
                ok, reason = self._predicate_holds(fn, owner)
                if ok:
                    selected.append(owner)
                elif reason:
                    self.state.append_event(
                        "scope_skip",
                        t,
                        self.step,
                        {"function": fid, "target": owner_text(owner), "reason": reason},
                    )
            scopes[fid] = selected
        return scopes

    def _predicate_holds(self, fn: FunctionDecl, owner: OwnerKey) -> Tuple[bool, Optional[str]]:
        def read(name: str, mode: str) -> Any:
            return self.state.read(name, mode, owner)

        groups: Sequence[str] = ()
        if owner[0] == MODE_MEMBER:
            groups = self.space.members[owner[1]].groups
        try:
            return bool(evaluate_predicate(fn.scope.predicate, read, groups)), None
        except KeyError as exc:
            return False, f"作用域谓词读的量在该作用对象上不存在:{exc}"
        except StructuredError:
            raise
        except Exception as exc:  # 谓词自身出错
            err = definition_error(
                "PREDICATE_ERROR",
                f"functions/{fn.id}",
                f"作用域谓词求值失败:{type(exc).__name__}: {exc}",
            )
            self._record_failure(err)
            return False, err.reason

    # -- A-5 单步执行 -------------------------------------------------------

    def _invoke(self, fn: FunctionDecl, owner: OwnerKey, t: float, sub_size: float) -> bool:
        """调用一次扩展。返回 False 表示运行已终止(中止策略)。"""
        exhausted = self._budget_exhausted()
        if exhausted is not None:
            self._truncate(exhausted)
            return False
        ext = self.registry.get(fn.impl)
        members = [owner[1]] if owner[0] == MODE_MEMBER else list(owner[1])
        try:
            invoke_runtime(
                space=self.space,
                ext=ext,
                fn_id=fn.id,
                declared_writes=fn.writes,
                allowed_reads=fn.reads,
                owner=owner,
                members=members,
                state=self.state,
                time=t,
                step=sub_size,
                macro_step=sub_size,
                external=self.state.external_slots,
            )
        except StructuredError as exc:
            return self._handle_failure(fn, owner, exc)
        except Exception as exc:
            err = crash_error(
                "EXTENSION_ERROR",
                f"functions/{fn.id}@{owner_text(owner)}",
                f"扩展实现抛出异常:{type(exc).__name__}: {exc}",
                witness={"time": t, "target": owner_text(owner)},
            )
            return self._handle_failure(fn, owner, err)
        self._extension_calls += 1
        self.execution_order.append((fn.id, self.space.target_id_of(owner)))
        return True

    def _handle_failure(self, fn: FunctionDecl, owner: OwnerKey, err: StructuredError) -> bool:
        """扩展失败:记录(成员/步/函数/原因),按声明策略中止或继续。"""
        self._record_failure(err)
        self.state.append_event(
            EV_FAILURE,
            self.time,
            self.step,
            {
                "function": fn.id,
                "target": owner_text(owner),
                "category": err.category,
                "code": err.code,
                "reason": err.reason,
            },
        )
        if self.status == STATUS_NORMAL:
            self.status = STATUS_INVALID if err.category == "definition" else STATUS_CRASH
        if fn.failure_policy == "abort":
            return False
        return True

    def _record_failure(self, err: StructuredError) -> None:
        self.failures.append(err.to_dict())

    # -- 接触 ---------------------------------------------------------------

    def _record_contacts(self) -> None:
        """步末求接触(只读)并把建立/消失写进事件流。"""
        if self.space.settings.contact is None:
            return
        try:
            result = evaluate_contacts(self.space, self.registry, self.state)
        except StructuredError as exc:
            self._record_failure(exc)
            self.status = STATUS_CRASH if exc.category == "crash" else STATUS_INVALID
            return
        current = sorted(entry["target_id"] for entry in result["pairs"])
        previous = self._last_contacts
        for target in current:
            if target not in previous:
                self.state.append_event(
                    EV_CONTACT_ESTABLISHED, self.time, self.step, {"target": target}
                )
        for target in previous:
            if target not in current:
                self.state.append_event(EV_CONTACT_LOST, self.time, self.step, {"target": target})
        for entry in result["unresolved"]:
            label = f"{entry['target_id']}:{entry['point'].get('kind', 'contact')}"
            self.state.append_event(
                EV_CONTACT_UNRESOLVED, self.time, self.step, {"target": entry["target_id"]}
            )
            if label not in self._unresolved_contacts:
                self._unresolved_contacts.append(label)
        self._last_contacts = current

    def contacts(self) -> Dict[str, Any]:
        """**求接触**:只读、幂等、不写状态。"""
        result = evaluate_contacts(self.space, self.registry, self.state)
        current = sorted(entry["target_id"] for entry in result["pairs"])
        previous = self._last_contacts
        result["established"] = [t for t in current if t not in previous]
        result["lost"] = [t for t in previous if t not in current]
        result["target_ids"] = current
        return result

    # -- 动作三:出判定 -----------------------------------------------------

    def judge(self, criterion_id: str, target_ids: Sequence[str]) -> List[JudgementRecord]:
        """**出判定**:逐作用对象,一个对象一条记录(**不聚合、不抽样**)。"""
        criterion = self.space.criteria.get(criterion_id)
        if criterion is None:
            raise definition_error(
                "UNKNOWN_CRITERION",
                f"criteria/{criterion_id}",
                f"没有这个判据:{criterion_id}",
                detail={"available": sorted(self.space.criteria)},
            )
        unevaluated = sorted(set(self.space.criteria) - self._evaluated_criteria - {criterion_id})
        records: List[JudgementRecord] = []
        for target_id in target_ids:
            owner = self.space.target_by_id(target_id)
            if owner is None:
                raise definition_error(
                    "UNKNOWN_TARGET",
                    f"judge/{criterion_id}",
                    f"作用对象标识不存在:{target_id}",
                    suggestion="作用对象标识必须外部给定(A20)",
                    detail={"target": target_id},
                )
            extra = {
                "unevaluated_criteria": unevaluated,
                "unsatisfied_step_requests": list(self.degradations),
                "unresolved_contact_events": list(self._unresolved_contacts),
            }
            if self.status == STATUS_BUDGET:
                record = self._truncated_record(criterion, target_id, extra)
            else:
                record, err = evaluate_criterion(
                    self.space,
                    self.registry,
                    criterion,
                    owner,
                    target_id,
                    self.state.history,
                    self.time,
                    extra,
                )
                if err is not None:
                    self._record_failure(err)
                    if self.status == STATUS_NORMAL:
                        self.status = STATUS_INVALID
            records.append(record)
            self.state.append_event(
                EV_JUDGEMENT,
                self.time,
                self.step,
                {
                    "criterion": criterion_id,
                    "target": target_id,
                    "conclusion": record.conclusion,
                },
            )
        self._evaluated_criteria.add(criterion_id)
        self.records.extend(records)
        return records

    def _truncated_record(
        self, criterion: Any, target_id: str, extra: Dict[str, List[str]]
    ) -> JudgementRecord:
        from .records import make_dependency, make_witness

        return JudgementRecord(
            "判不了",
            make_witness(
                time=self.time,
                target=target_id,
                quantity="(未判定)",
                mode="",
                value=None,
                threshold=None,
                margin=None,
                margin_saturated=False,
                dimension="未声明量纲",
            ),
            make_dependency(
                definition=criterion.id,
                parameters=criterion.params,
                extension={"id": criterion.impl.id, "version": criterion.impl.version},
                window={},
            ),
            make_uncovered(
                unevaluated_criteria=extra["unevaluated_criteria"],
                unsatisfied_step_requests=extra["unsatisfied_step_requests"]
                + ["运行被截断(预算耗尽):系统没能把这次判定跑完"],
                unresolved_contact_events=extra["unresolved_contact_events"],
            ),
        )

    # -- 产物 ---------------------------------------------------------------

    def summary(self) -> Dict[str, Any]:
        """运行级摘要:三态计数 · 失败分类 · 预算消耗 · 未覆盖条数 · 下一步提示。"""
        uncovered_count = 0
        for record in self.records:
            uncovered = record.uncovered
            uncovered_count += (
                len(uncovered.get("unevaluated_criteria", []))
                + len(uncovered.get("unsatisfied_step_requests", []))
                + len(uncovered.get("unresolved_contact_events", []))
            )
        return build_summary(
            status=self.status,
            records=self.records,
            failures=self.failures,
            budget_used={
                "steps": self.step,
                "extension_calls": self._extension_calls,
                "wall_seconds": round(self._wall_used(), 6),
                "time": self.time,
            },
            budget_limits=self.space.settings.budget.to_dict(),
            uncovered_count=uncovered_count,
            degradations=self.degradations,
        )

    def provenance(self) -> Dict[str, Any]:
        """出处:定义身份 · 扩展身份与版本 · 参数 · 种子 · 步长序列 · 记录策略 · 并行配置。"""
        extensions: List[Dict[str, str]] = []
        for fn in self.space.functions.values():
            identity = {"id": fn.impl.id, "version": fn.impl.version}
            if identity not in extensions:
                extensions.append(identity)
        for crit in self.space.criteria.values():
            identity = {"id": crit.impl.id, "version": crit.impl.version}
            if identity not in extensions:
                extensions.append(identity)
        if self.space.settings.contact is not None:
            identity = {
                "id": self.space.settings.contact["impl"]["id"],
                "version": self.space.settings.contact["impl"]["version"],
            }
            if identity not in extensions:
                extensions.append(identity)
        return build_provenance(
            space_id=self.space.id,
            definition_id=self.space.id,
            extensions=extensions,
            params=self.params,
            seed=self.space.settings.seed,
            step_sequence=self.step_sequence,
            record_policy=self.space.settings.record_policy.to_dict(),
            parallel=self.space.settings.parallel,
            read_ledger=self.space.settings.read_ledger.to_dict(),
        )

    def exit_code(self) -> int:
        """四类退出码(C2-B8):正常 / 预算耗尽 / 非法定义 / 崩溃。"""
        if self.status == STATUS_INVALID:
            return EXIT_INVALID
        if self.status == STATUS_BUDGET:
            return EXIT_UNKNOWN
        if self.status == STATUS_CRASH:
            return EXIT_CRASH
        if not self.records:
            return EXIT_OK
        return EXIT_OK if all(r.conclusion == CONC_HELD for r in self.records) else EXIT_NOT_HELD
