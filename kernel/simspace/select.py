"""目标导向的实现选择(goal-directed model selection)。

核心问题:一个关系有一组实现候选,从最便宜的到最贵的。
调度器要回答的是:**判定这些谓词,最低需要哪一档?**

规则:
  1. 候选必须支持两端实体的自由度剖面;
  2. 候选必须能产出谓词需要的可观测量;
  3. 在满足 1、2 的候选里选成本最低的;
  4. 若没有任何候选能产出所需可观测量 → 谓词判为 UNKNOWN,并给出"升到哪一档"的建议。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .ir import Model, Predicate
from .registry import RELATION_TYPES, Impl, RelationType


@dataclass
class Selection:
    relation: str
    impl: Optional[str]
    tier: int
    reason: str
    alternatives: List[str] = field(default_factory=list)
    missing_provides: List[str] = field(default_factory=list)
    cost: float = 0.0

    def to_json(self):
        return {
            "relation": self.relation, "impl": self.impl, "tier": self.tier,
            "reason": self.reason, "alternatives": self.alternatives,
            "missing_provides": self.missing_provides, "cost": self.cost,
        }


@dataclass
class Plan:
    selections: Dict[str, Selection] = field(default_factory=dict)
    predicate_needs: Dict[str, Set[str]] = field(default_factory=dict)
    unsatisfied: List[Dict[str, Any]] = field(default_factory=list)
    total_cost: float = 0.0
    notes: List[str] = field(default_factory=list)

    def to_json(self):
        return {
            "selections": {k: v.to_json() for k, v in self.selections.items()},
            "predicate_needs": {k: sorted(v) for k, v in self.predicate_needs.items()},
            "unsatisfied": self.unsatisfied,
            "total_cost": self.total_cost,
            "notes": self.notes,
        }


# 谓词指标 -> 需要哪些可观测量。这里是内置探针表;未知指标允许自由取名。
# 关系类型 -> 该关系上哪些指标是"本关系提供"的。
_METRIC_PROVIDER: Dict[str, List[str]] = {
    "transmission": ["ratio", "ratio_error", "jam", "torque_out", "speed_out", "wear_rate"],
    "contact": ["normal_force", "friction_capacity", "slip_margin", "slip", "penetration"],
    "rigid_joint": ["joint_margin", "reach_error", "torque", "reaction_torque"],
    "actuation": ["applied_torque", "current", "power"],
    "sensor": ["value"],
    "elastic": ["force", "extension"],
    "support": ["reaction_force"],
    "thermal_link": ["heat_flow", "temperature"],
    "electrical_link": ["current", "voltage"],
    "fluid_coupling": ["drag_force", "lift_force"],
}


def _propagate_dynamic(model: Model, plan: Plan) -> None:
    """把"需要动力学"沿共享实体的连通分量传播。

    物理直觉:关节的静态档和传动的动力学档不能混用 ——
    若传动要算卡死,它两端的轴承也必须是动力学铰接,否则模型不自洽。
    """
    # 关系邻接(共享实体即相邻)
    rids = list(model.relations)
    adj: Dict[str, Set[str]] = {r: set() for r in rids}
    for i, a in enumerate(rids):
        for b in rids[i + 1:]:
            if set(model.relations[a].between) & set(model.relations[b].between):
                adj[a].add(b)
                adj[b].add(a)

    # 连通分量
    seen: Set[str] = set()
    comps: List[List[str]] = []
    for r in rids:
        if r in seen:
            continue
        stack = [r]
        comp = []
        seen.add(r)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nb in adj[cur]:
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        comps.append(comp)

    for comp in comps:
        def _is_dyn(rid):
            sel = plan.selections.get(rid)
            if sel is None or sel.impl is None:
                return False
            rt = RELATION_TYPES.get(model.relations[rid].type)
            if rt is None:
                return False
            impl = rt.impl(sel.impl)
            return bool(impl and impl.dynamic)

        need_dyn = any(_is_dyn(r) for r in comp)
        if not need_dyn:
            continue
        for r in comp:
            sel = plan.selections.get(r)
            if sel is None or sel.impl is None or _is_dyn(r):
                continue
            rel = model.relations[r]
            rt = RELATION_TYPES.get(rel.type)
            if rt is None:
                continue
            dyn = [i for i in rt.implementations if i.dynamic]
            if not dyn:
                continue          # 该类型没有动力学实现(如 support),保持静态
            best = min(dyn, key=lambda i: (i.tier, i.cost))
            plan.selections[r] = Selection(
                r, best.id, best.tier,
                f"同一运动链上存在动力学关系,本关系同步提升到 {best.id}",
                alternatives=sel.alternatives, cost=best.cost)
            plan.notes.append(f"关系 {r} 因动力学一致性提升到 {best.id}")


def _metrics_of(pred: Predicate) -> List[str]:
    """从谓词表达式里抽取指标名。"""
    from .certificate import parse_assertion
    a = parse_assertion(pred.expr)
    return [t.metric for t in a.terms]


def _needed_by_relations(model: Model, metrics: List[str]) -> List[str]:
    out = []
    for rid, rel in model.relations.items():
        prov = _METRIC_PROVIDER.get(rel.type, [])
        if any(m in prov for m in metrics):
            out.append(rid)
    return out


def build_plan(model: Model) -> Plan:
    plan = Plan()
    if model.query is None:
        return plan

    # 1) 谓词 -> 需要哪些关系提供的可观测量
    for p in model.query.predicates:
        metrics = _metrics_of(p)
        rels = set(p.depends_on) | set(_needed_by_relations(model, metrics))
        plan.predicate_needs[p.id] = set(metrics)
        plan.predicate_needs.setdefault("__rels__" + p.id, set())
        p._rels = rels  # type: ignore[attr-defined]

    # 2) 逐关系选实现
    for rid, rel in model.relations.items():
        rt = RELATION_TYPES.get(rel.type)
        if rt is None:
            continue
        dofs = set()
        for eid in rel.between:
            e = model.entity(eid)
            if e is not None:
                dofs.add(e.dof)

        cands = [i for i in rt.implementations
                 if dofs.issubset(set(i.dof_support))]
        if not cands:
            plan.selections[rid] = Selection(rid, None, 99,
                                             f"没有实现支持自由度剖面 {sorted(dofs)}",
                                             missing_provides=[])
            continue

        # 显式偏好优先
        if rel.impl_pref:
            preferred = [i for i in cands if i.id in rel.impl_pref]
            order = {v: k for k, v in enumerate(rel.impl_pref)}
            preferred.sort(key=lambda i: order.get(i.id, 999))
            if preferred:
                cands = preferred + [c for c in cands if c not in preferred]

        # 该关系上被谓词需要的可观测量
        needed: Set[str] = set()
        for p in model.query.predicates:
            if rid in getattr(p, "_rels", set()):
                needed.update(_metrics_of(p))

        floor = model.query.min_fidelity
        cands = sorted(cands, key=lambda i: (i.tier, i.cost))

        chosen = None
        for i in cands:
            if i.tier < floor:
                continue
            if needed and not needed.issubset(set(i.provides)):
                continue
            chosen = i
            break

        if chosen is None:
            # 找一个能覆盖最多需求的最贵候选,并记录缺口
            best = max(cands, key=lambda i: len(needed & set(i.provides))) if cands else None
            if best is None:
                plan.selections[rid] = Selection(rid, None, 99, "无可用实现")
                continue
            missing = sorted(needed - set(best.provides))
            plan.selections[rid] = Selection(
                rid, best.id, best.tier,
                f"低保真实现 {best.id} 缺少可观测量 {missing},谓词只能判为 UNKNOWN",
                alternatives=[i.id for i in cands], missing_provides=missing, cost=best.cost)
            plan.total_cost += best.cost
            for p in model.query.predicates:
                if rid in getattr(p, "_rels", set()) and missing:
                    plan.unsatisfied.append({
                        "predicate": p.id, "relation": rid,
                        "missing": missing,
                        "hint": f"关系 {rid} 需要能产出 {missing} 的实现;"
                                f"当前最高档 {best.id} 也不支持",
                    })
            continue

        plan.selections[rid] = Selection(
            rid, chosen.id, chosen.tier,
            f"满足谓词所需可观测量 {sorted(needed) or '(无)'} 的最低成本实现",
            alternatives=[i.id for i in cands], cost=chosen.cost)
        plan.total_cost += chosen.cost

    # 3) 动态性传播:同一运动链上,只要有一个关系需要动力学,整链都需要
    _propagate_dynamic(model, plan)

    # 4) 提示
    tiers = [s.tier for s in plan.selections.values() if s.impl]
    if tiers:
        plan.notes.append(f"保真度阶梯: 最低 tier={min(tiers)}, 最高 tier={max(tiers)}")
    if plan.unsatisfied:
        plan.notes.append(f"{len(plan.unsatisfied)} 个谓词无法在当前实现集下判定")
    return plan
