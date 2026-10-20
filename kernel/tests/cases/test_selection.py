"""选档行为回归:实现选择的三条规则。

1. **默认选最便宜的**能满足谓词需求的实现(目标导向)。
2. **显式偏好优先**:`impl_pref` 指定的实现在满足硬性要求(tier 下限 / 可观测量覆盖)时优先被选。
   —— 这条曾经是 **bug**:偏好被 `sorted(cands, key=(tier, cost))` 抹掉,用户写了偏好也不生效,
   而 run.py 的归因还在建议用户"用 impl_pref 选更高保真度的实现" ⇒ 建议无效。
3. **偏好不绕过硬性要求**:偏好的实现若产不出谓词所需的可观测量,不能被选中;
   应回落到可用实现,或在都不满足时给出精确的 UNKNOWN。
"""
from __future__ import annotations

import copy
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from harness import Ctx, load_scenario, set_relation_param  # noqa: E402


def _plan(doc):
    from simspace.run import plan_document
    return plan_document(doc)


def _impl_of(plan, rid):
    sel = plan["plan"]["selections"].get(rid) or {}
    return sel.get("impl")


@case("selection_default_is_cheapest_that_provides", timeout=60.0)
def t_default(t: Ctx):
    """默认:选能满足谓词需求的最低成本实现。"""
    plan = _plan(load_scenario("gear_pair"))
    t.eq(_impl_of(plan, "gearAB"), "mesh_tooth",
         "gear_pair 默认应选 mesh_tooth(谓词需要 jam/ratio_error/torque_out)", "场景=gear_pair")
    t.ok("tier" in (plan["plan"]["selections"]["gearAB"] or {}),
         "选择记录里应带 tier", "场景=gear_pair")


@case("selection_honors_impl_pref", timeout=60.0)
def t_honors_pref(t: Ctx):
    """显式偏好优先:impl_pref 指定的实现应被选中(前提:它满足硬性要求)。

    见证:robot_arm 默认选 `analytic_constraint`(t0,运动学档);
    显式偏好 `penalty_joint`(t2,动力学档)后,引擎应从 kinematic 变成 planar
    —— **偏好可以把模型推到更高保真度**,这是"用户能指挥调度器"的能力。
    """
    doc = load_scenario("robot_arm")
    p0 = _plan(doc)
    t.eq(_impl_of(p0, "j1"), "analytic_constraint",
         "默认应选最便宜的 analytic_constraint", "场景=robot_arm")
    t.eq(p0.get("engine"), "kinematic", "默认引擎应为运动学档", "场景=robot_arm")

    for r in doc["relations"]:
        if r["id"] == "j1":
            r["impl_pref"] = ["penalty_joint"]
    p1 = _plan(doc)
    t.eq(_impl_of(p1, "j1"), "penalty_joint",
         "impl_pref 指定的实现应被选中", "场景=robot_arm + impl_pref=[penalty_joint]")
    t.eq(p1.get("engine"), "planar",
         "偏好动力学实现后,引擎应随之变成 planar(动态档)", "场景=robot_arm + impl_pref")


@case("selection_pref_cannot_bypass_hard_requirements", timeout=60.0)
def t_pref_not_bypass(t: Ctx):
    """偏好不绕过硬性要求:产不出所需观测量的实现不能被选中。"""
    doc = load_scenario("gear_pair")
    for r in doc["relations"]:
        if r["id"] == "gearAB":
            # analytic_ratio(t0) 产不出 jam / ratio_error / torque_out
            r["impl_pref"] = ["analytic_ratio"]
    plan = _plan(doc)
    impl = _impl_of(plan, "gearAB")
    t.ne(impl, "analytic_ratio",
         "偏好一个产不出所需观测量的实现,不应被选中(否则判定会缺量)", "场景=gear_pair")
    t.eq(impl, "mesh_tooth",
         "应回落到能覆盖全部需求的实现", "场景=gear_pair + impl_pref=[analytic_ratio]")
    t.ok(plan.get("ok") is True, "偏好不应导致静态检查失败", "场景=gear_pair")


@case("selection_unknown_impl_pref_is_L1_error", timeout=60.0)
def t_unknown_pref(t: Ctx):
    """偏好指向未注册实现 → L1 / UNKNOWN_IMPLEMENTATION(不静默忽略)。"""
    from simspace.run import plan_document
    doc = load_scenario("gear_pair")
    for r in doc["relations"]:
        if r["id"] == "gearAB":
            r["impl_pref"] = ["quantum_gear"]
    plan = plan_document(doc)
    t.eq(plan.get("ok"), False, "应被静态检查拦下", "场景=gear_pair")
    codes = [(d.get("level"), d.get("code")) for d in plan.get("diagnostics", [])]
    t.ok(("L1", "UNKNOWN_IMPLEMENTATION") in codes,
         f"应报 L1/UNKNOWN_IMPLEMENTATION,实际: {codes}", "场景=gear_pair")


@case("selection_same_question_same_tier_choice", timeout=60.0)
def t_same_choice(t: Ctx):
    """同一问题在多次 plan 中必须给出同样的选择(确定性)。"""
    doc = load_scenario("robot_arm")
    a = _plan(copy.deepcopy(doc))
    b = _plan(copy.deepcopy(doc))
    t.eq(a["plan"]["selections"], b["plan"]["selections"],
         "同一模型两次 plan 的选择应完全一致", "场景=robot_arm")
