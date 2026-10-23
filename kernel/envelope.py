"""内核信封:请求 → 内核 → 信封。

**这是内核对外的 JSON 契约**(见 [`../../conformance/envelope.md`](../../conformance/envelope.md)):
CLI(`python3 -m kernel --request … --envelope`)与验收套件的 Python 适配器
**共用这一份实现** ⇒ 不会出现"CLI 与套件口径不一样"。

⚠ 本模块**不改动内核语义**;它只是把内核的公开接口**装配成信封**。
"""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from kernel import new_run
from kernel.definitions import quantity_text
from kernel.errors import (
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
    definition_error,
)
from kernel.loader import apply_overrides, load_space
from kernel.records import build_ledger

ENVELOPE_VERSION = "1.0"


def _status_of(error: StructuredError) -> str:
    if error.category == "resource":
        return STATUS_BUDGET
    if error.category == "crash":
        return STATUS_CRASH
    return STATUS_INVALID


def run_request(request: Dict[str, Any], registry: Any) -> Dict[str, Any]:
    """跑一份请求 ⇒ 信封。

    `registry` 由调用方给(扩展的发现与装载归调用方)。
    """
    envelope = _empty_envelope(request)
    definition = request.get("definition")
    space_id = str(request.get("space_id") or "space")
    base_params = request.get("params") or {}
    try:
        raw_space = load_space(definition, registry=registry, space_id=space_id)
        # **参数覆盖在装载期生效**(anatomy §3.6):覆盖只改属性值 ⇒ 读写集不变 ⇒ 依赖图可复用
        space = apply_overrides(raw_space, base_params, "<request>/params")
    except StructuredError as exc:
        return _error_envelope(envelope, exc)

    run = new_run(
        space,
        registry=registry,
        params=base_params,
        external_slots=request.get("external_slots") or {},
    )
    envelope["space_id"] = space.id

    steps = int(request.get("steps") or 0)
    plans: List[Dict[str, Any]] = []
    contacts_result = None
    digest_before = None
    digest_after = None
    digest_before_judge = None
    digest_after_judge = None
    records: List[Any] = []
    ledger: Optional[Dict[str, Any]] = None
    try:
        for _ in range(max(0, steps)):
            result = run.advance()
            plans.append(_plan_of(result))
            if not result.get("advanced"):
                break
        if request.get("contacts"):
            digest_before = _state_digest(run.state.records())
            contacts_result = run.contacts()
            digest_after = _state_digest(run.state.records())
        judge_spec = request.get("judge")
        if judge_spec:
            targets = _resolve_targets(space, judge_spec.get("targets"))
            digest_before_judge = _state_digest(run.state.records())
            records = run.judge(str(judge_spec["criterion"]), targets)
            digest_after_judge = _state_digest(run.state.records())
        if request.get("variants") is not None:
            # **批量运行入口**(SP-23):每个变体一份 Space ⇒ 各跑各的 ⇒ 各自出判定记录
            ledger = _run_batch(
                raw_space, registry, request, base_params, judge_spec, steps
            )
    except StructuredError as exc:
        return _error_envelope(envelope, exc, run=run, records=records)

    envelope["status"] = run.status
    envelope["exit_code"] = run.exit_code()
    envelope["time"] = run.time
    envelope["step"] = run.step
    envelope["records"] = [rec.to_slots() for rec in records]
    envelope["summary"] = run.summary()
    envelope["provenance"] = run.provenance()
    envelope["events"] = run.state.events
    envelope["execution_order"] = [
        {"function": fid, "target": tid} for fid, tid in run.execution_order
    ]
    envelope["probes"] = _collect_probes(
        space,
        run,
        request,
        plans,
        contacts_result,
        digest_before,
        digest_after,
        digest_before_judge,
        digest_after_judge,
        ledger,
    )
    return envelope


# -- 批量(A-10 / SP-23) --------------------------------------------------------


def _collect_variants(request: Dict[str, Any]) -> List[Dict[str, Any]]:
    """请求里的变体清单。**id 必须显式给**(不许自动生成 —— 台账的行要有稳定的名字)。"""
    raw = request.get("variants")
    if raw is None:
        return []
    if not isinstance(raw, list) or not raw:
        raise definition_error(
            "BAD_REQUEST", "<request>/variants", "variants 必须是非空的列表"
        )
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for index, item in enumerate(raw):
        where = f"<request>/variants[{index}]"
        if not isinstance(item, dict):
            raise definition_error("BAD_SECTION", where, "变体必须是对象")
        if "id" not in item or not str(item["id"]):
            raise definition_error(
                "MISSING_FIELD",
                where + "/id",
                "变体的 id 必须显式给",
                suggestion="不许自动生成:台账的行要有稳定的名字",
            )
        vid = str(item["id"])
        if vid in seen:
            raise definition_error(
                "DUPLICATE_NAME", where + "/id", f"变体的 id 重复:{vid}", detail={"id": vid}
            )
        seen.add(vid)
        params = item.get("params") or {}
        if not isinstance(params, dict):
            raise definition_error("BAD_SECTION", where + "/params", "变体的 params 必须是对象")
        out.append({"id": vid, "params": dict(params)})
    return out


def _run_batch(
    space: Any,
    registry: Any,
    request: Dict[str, Any],
    base_params: Dict[str, Any],
    judge_spec: Optional[Dict[str, Any]],
    steps: int,
) -> Dict[str, Any]:
    """**批量运行**:每个变体一份 Space ⇒ 各跑各的 ⇒ 各自出判定记录。

    **本轮串行跑**(真并行会打乱事件流顺序 ⇒ 差分对拍会红);
    但台账的行**按 (变体, 作用对象) 排** ⇒ 以后并行化只是改速度,不动输出。
    """
    variants = _collect_variants(request)
    criterion_id = ""
    targets: List[str] = []
    if judge_spec:
        criterion_id = str(judge_spec.get("criterion") or "")
        targets = _resolve_targets(space, judge_spec.get("targets"))
    external_slots = request.get("external_slots") or {}

    results: List[Dict[str, Any]] = []
    for index, variant in enumerate(variants):
        vid = variant["id"]
        merged = dict(base_params)
        merged.update(variant["params"])
        vspace = apply_overrides(
            space, merged, f"<request>/variants[{index}]/params"
        )
        run = new_run(
            vspace, registry=registry, params=merged, external_slots=external_slots
        )
        error: Optional[StructuredError] = None
        records: List[Any] = []
        try:
            for _ in range(max(0, steps)):
                result = run.advance()
                if not result.get("advanced"):
                    break
            if judge_spec:
                records = run.judge(criterion_id, targets)
        except StructuredError as exc:
            error = exc
        judged_ids = {
            (rec.witness or {}).get("target") for rec in records
        }
        missing = [target for target in targets if target not in judged_ids]
        results.append(
            {
                "id": vid,
                "params": merged,
                "status": run.status,
                "exit_code": run.exit_code(),
                "records": [rec.to_slots() for rec in records],
                "budget_used": run.summary().get("budget_used") or {},
                "provenance": run.provenance(),
                "target_count": len(targets),
                "unjudged_targets": missing,
                "error": error.to_dict() if error is not None else None,
            }
        )
    return build_ledger(criterion_id, results)


# -- 辅助 ---------------------------------------------------------------------


def _empty_envelope(request: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "envelope_version": ENVELOPE_VERSION,
        "status": STATUS_NORMAL,
        "exit_code": EXIT_OK,
        "space_id": str(request.get("space_id") or "space"),
        "time": 0.0,
        "step": 0,
        "error": None,
        "records": [],
        "summary": {},
        "provenance": {},
        "events": [],
        "execution_order": [],
        "probes": {},
    }


def _error_envelope(
    envelope: Dict[str, Any],
    exc: StructuredError,
    run: Any = None,
    records: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    envelope["status"] = _status_of(exc)
    envelope["exit_code"] = exc.exit_code
    envelope["error"] = exc.to_dict()
    if run is not None:
        envelope["time"] = run.time
        envelope["step"] = run.step
        envelope["summary"] = run.summary()
        envelope["provenance"] = run.provenance()
        envelope["events"] = run.state.events
        envelope["execution_order"] = [
            {"function": fid, "target": tid} for fid, tid in run.execution_order
        ]
        if records:
            envelope["records"] = [rec.to_slots() for rec in records]
    return envelope


def _resolve_targets(space: Any, spec: Any) -> List[str]:
    if isinstance(spec, list):
        return [str(t) for t in spec]
    if spec == "all_pairs":
        return sorted(space.target_id_of(owner) for owner in space.pairs)
    if spec == "all_members":
        return sorted(space.members)
    raise definition_error(
        "BAD_REQUEST", "<request>/judge/targets", "不认识的 targets 口径"
    )


def _plan_of(step: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "macro_step": step.get("macro_step"),
        "substep_size": step.get("substep_size"),
        "substeps": step.get("substeps"),
        "refusals": list(step.get("refusals") or []),
        "order": list(step.get("order") or []),
    }


def _state_digest(records: List[Dict[str, Any]]) -> str:
    """状态记录的摘要(跨实现可比 ⇒ 用规范化 JSON)。"""
    from kernel.canonical import canonical_hash

    return canonical_hash(records)


def _collect_probes(
    space: Any,
    run: Any,
    request: Dict[str, Any],
    plans: List[Dict[str, Any]],
    contacts_result: Optional[Dict[str, Any]],
    digest_before: Optional[str],
    digest_after: Optional[str],
    judge_before: Optional[str] = None,
    judge_after: Optional[str] = None,
    ledger: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    wanted = list(request.get("probes") or [])
    if request.get("performance"):
        wanted.append("performance")
    if request.get("hot_loop"):
        wanted.append("hot_loop")
    if request.get("variants") is not None:
        wanted.append("variant_hashes")
    probes: Dict[str, Any] = {}
    for name in wanted:
        if name == "state_records":
            probes[name] = run.state.records()
        elif name == "snapshots":
            probes[name] = run.state.snapshots
        elif name == "state_shards":
            member_shards = set()
            pair_shards = set()
            for rec in run.state.records():
                if rec["owner_kind"] == "pair":
                    pair_shards.add(rec["owner"])
                else:
                    member_shards.add(rec["owner"])
            probes[name] = {
                "member_shards": len(member_shards),
                "pair_shards": len(pair_shards),
            }
        elif name == "external_slots":
            probes[name] = run.state.external_slots
        elif name == "continuation":
            probes[name] = run.state.continuation_context(run.time, run.step)
        elif name == "graph":
            probes[name] = space.graph.to_dict()
        elif name == "graph_conflicts":
            probes[name] = [
                [f1, f2, [quantity_text(q) for q in common]]
                for f1, f2, common in space.graph.conflicting_pairs()
            ]
        elif name == "contacts":
            if contacts_result is None:
                try:
                    probes[name] = run.contacts()
                except StructuredError as exc:
                    probes[name] = {"error": exc.to_dict()}
            else:
                result = dict(contacts_result)
                result["state_digest_before"] = digest_before
                result["state_digest_after"] = digest_after
                probes[name] = result
        elif name == "judgement_digest":
            probes[name] = {"before": judge_before, "after": judge_after}
        elif name == "step_plan":
            probes[name] = plans
        elif name == "res_labels":
            probes[name] = {fid: fn.res for fid, fn in sorted(space.functions.items())}
        elif name == "definition_index":
            probes[name] = {
                "members": sorted(space.members),
                "attributes": sorted(quantity_text(q) for q in space.attributes),
            }
        elif name == "performance":
            probes[name] = _performance_probe(space, request)
        elif name == "hot_loop":
            probes[name] = _hot_loop_probe(space, request)
        elif name == "variant_hashes":
            probes[name] = _variant_hashes(ledger)
        elif name == "ledger":
            probes[name] = _ledger_probe(ledger)
        else:
            probes[name] = {"error": "unknown probe: %s" % (name,)}
    return probes


def _hot_loop_probe(space: Any, request: Dict[str, Any]) -> Dict[str, Any]:
    """**只量子步循环**:把"每步的固定开销"(快照 · 接触 · 事件 · 历史)剔掉,
    只量**子步 × 行为**这一段 ⇒ 固定开销与算法成本**分开报**。

    ⚠ 目标(写死在 ADR-0040)**不放水**:同样报 ns/成员/步,差距照样列出来。
    """
    config = request.get("hot_loop") or {}
    repeats = int(config.get("repeats") or 1)
    steps = int(request.get("steps") or 1)
    members = len(space.members)
    registry = _registry_of(request)
    total_ns = 0
    calls = 0
    substeps = 0
    for _ in range(max(1, repeats)):
        run = new_run(space, registry=registry)
        for _ in range(max(1, steps)):
            started = time.perf_counter_ns()
            result = run.hot_loop()
            total_ns += time.perf_counter_ns() - started
            calls += int(result.get("executed_calls") or 0)
            substeps = int(result.get("substeps") or 0)
    denom = float(max(1, members * max(1, steps) * max(1, repeats)))
    ns_per_member_step = total_ns / denom
    return {
        "members": members,
        "steps": steps,
        "repeats": repeats,
        "total_ns": total_ns,
        "ns_per_member_step": ns_per_member_step,
        "extension_calls": calls,
        "substeps": substeps,
        "projected_10k_step_seconds": ns_per_member_step * 1e4 / 1e9,
        "projected_1m_step_seconds": ns_per_member_step * 1e6 / 1e9,
    }


def _ledger_probe(ledger: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """**批量台账**(A-10):(变体 × 作用对象) → 记录引用 + 未判到项 + 预算消耗。

    **台账是索引,不是总判断** —— 里面没有"存在/不存在/整体合格"这种字段。
    """
    if ledger is None:
        return {
            "error": "批量台账需要变体清单:请求里给 variants(每个变体要有显式的 id)"
        }
    return ledger


def _variant_hashes(ledger: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """同一批变体 ⇒ 出处的哈希(承诺 9:换参数 ⇒ 出处必不同)。"""
    if ledger is None:
        return {
            "params_hashes": [],
            "hashes": [],
            "distinct_params_hashes": 0,
            "distinct_hashes": 0,
        }
    variants = ledger.get("variants") or []
    params_hashes = [item.get("params_hash") for item in variants]
    hashes = [item.get("hash") for item in variants]
    return {
        "params_hashes": params_hashes,
        "hashes": hashes,
        "distinct_params_hashes": len({str(h) for h in params_hashes}),
        "distinct_hashes": len({str(h) for h in hashes}),
    }


def _performance_probe(space: Any, request: Dict[str, Any]) -> Dict[str, Any]:
    """测**热路径**(只测 advance),不含判定与信封序列化。"""
    config = request.get("performance") or {}
    repeats = int(config.get("repeats") or 1)
    steps = int(request.get("steps") or 1)
    members = len(space.members)
    registry = _registry_of(request)
    total_ns = 0
    calls = 0
    substeps = 0
    for _ in range(max(1, repeats)):
        run = new_run(space, registry=registry)
        for _ in range(max(1, steps)):
            started = time.perf_counter_ns()
            result = run.advance()
            total_ns += time.perf_counter_ns() - started
            calls += 1
            substeps = int(result.get("substeps") or 0)
    denom = float(max(1, members * max(1, steps) * max(1, repeats)))
    ns_per_member_step = total_ns / denom
    return {
        "members": members,
        "steps": steps,
        "repeats": repeats,
        "total_ns": total_ns,
        "ns_per_member_step": ns_per_member_step,
        "extension_calls": calls,
        "substeps": substeps,
        # 推算(ADR-0040 的规模目标:10⁴ / 10⁶ 成员一步)
        "projected_10k_step_seconds": ns_per_member_step * 1e4 / 1e9,
        "projected_1m_step_seconds": ns_per_member_step * 1e6 / 1e9,
    }


def _registry_of(request: Dict[str, Any]) -> Any:
    """请求里可以带 ``registry``(扩展模块的导入路径)—— 扩展的发现与装载归调用方。"""
    modules = request.get("registry")
    if not modules:
        from kernel import scenario

        return scenario.make_registry()
    registry = None
    for path in modules:
        module = __import__(path, fromlist=["make_registry"])
        part = module.make_registry()
        if registry is None:
            registry = part
        else:
            for ext in part.all():
                registry.register(ext)
    return registry
