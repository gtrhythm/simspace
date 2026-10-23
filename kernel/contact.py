"""接触求值(A-6):两段式 —— 候选筛选(系统) → 精确求值(外部接触定义)。

设计依据:``docs/design/implementation-spec.md`` §4 A-6 · ``docs/design/system-anatomy.md`` §7(内核动作)·
``docs/REQUIREMENTS.md`` SP-25 · ADR-0035(接触是内核动作,定义来自外部)。

两段:
1. **候选筛选(系统)**:用成员**自报**的包围信息做空间索引 ⇒ 候选对。
   * **没有包围信息 ⇒ 永远进候选**(正确但慢);系统**不校验**自报数据;
2. **精确求值(外部)**:对候选对调用接触定义 ⇒ 接触对集合 + 见证点。

不变量:
* 接触求值**不写状态**(纯只读、幂等);
* **场不参与接触**(SP-34)—— 场只是普通成员;
* 返回**集合**(1:1 与 1:N 同一机制):一个候选对可以给出多个接触点;
* 接触历史由**外部**维护成成员变量(归属键 = 成员对)—— 系统不记关系史。
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

from .definitions import ImplRef, Space
from .errors import StructuredError, crash_error, definition_error
from .extensions import CallContext, ScopeView


def candidate_pairs(space: Space) -> List[Any]:
    """候选筛选(系统侧):用成员自报的包围信息。

    * 两个都有包围信息 ⇒ 球体相交才算候选;
    * 任何一个没有 ⇒ **永远进候选**(正确但慢)。
    """
    members = sorted(space.members)
    out: List[Any] = []
    for i, a in enumerate(members):
        for b in members[i + 1:]:
            ma, mb = space.members[a], space.members[b]
            if ma.bounds is None or mb.bounds is None:
                out.append((a, b))
                continue
            distance = math.dist(ma.bounds.center, mb.bounds.center)
            if distance <= (ma.bounds.radius + mb.bounds.radius):
                out.append((a, b))
    return out


def evaluate_contacts(space: Space, registry: Any, state: Any) -> Dict[str, Any]:
    """求接触:返回接触对集合 + 见证点(**不写状态**)。"""
    contact_spec = space.settings.contact
    if contact_spec is None:
        return {"pairs": [], "witnesses": [], "unresolved": [], "candidates": 0}

    impl = ImplRef(
        id=str(contact_spec["impl"]["id"]),
        version=str(contact_spec["impl"]["version"]),
        deployment=str(contact_spec["impl"].get("deployment", "inproc")),
    )
    ext = registry.get(impl)
    allowed = tuple(contact_spec.get("reads", []))
    if not allowed:
        raise definition_error(
            "CONTACT_READS_EMPTY",
            "settings/contact",
            "接触定义必须声明它读哪些量",
            suggestion="接触定义是外部函数:它读什么必须写出来",
        )

    candidates = candidate_pairs(space)
    contact_pairs: List[Dict[str, Any]] = []
    witnesses: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    for a, b in candidates:
        owner = ("pair", tuple(sorted((a, b))))
        members = [a, b]
        view = ScopeView(space, allowed, owner, members, state)
        ctx = CallContext(owner, view, 0.0, 0.0, 0.0, None)
        try:
            result = ext.run_time(ctx)
        except StructuredError:
            raise
        except Exception as exc:
            raise crash_error(
                "CONTACT_ERROR",
                f"contact/{a}+{b}",
                f"接触定义抛出异常:{type(exc).__name__}: {exc}",
            )
        if not isinstance(result, dict):
            raise definition_error(
                "BAD_EXTENSION_RESULT", f"contact/{a}+{b}", "接触定义返回值必须是字典"
            )
        points = result.get("contacts", [])
        if not isinstance(points, list):
            raise definition_error(
                "BAD_EXTENSION_RESULT", f"contact/{a}+{b}", "接触定义的 contacts 必须是列表"
            )
        for point in points:
            entry = {
                "pair": [a, b],
                "target_id": space.target_id_of(owner),
                "point": point.get("point", {}),
                "unresolved": bool(point.get("unresolved", False)),
            }
            contact_pairs.append(entry)
            witnesses.append(entry)
            if entry["unresolved"]:
                unresolved.append(entry)
    return {
        "pairs": contact_pairs,
        "witnesses": witnesses,
        "unresolved": unresolved,
        "candidates": len(candidates),
    }
