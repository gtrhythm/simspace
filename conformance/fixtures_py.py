"""夹具扩展库 `conf-v1` 的 **Python 参考实现**。

规格:[`../fixtures.md`](../fixtures.md) —— **这是规格的一部分,不是测试的私货**。
Rust 侧有一份同规格的实现([`../../kernel-rs/src/fixtures.rs`](../../kernel-rs/src/fixtures.rs));
两边产出的信封必须**逐字段相同**(差分对拍)。

**纪律**:本文件**只实现规格**;不改内核语义。内核需要暴露的东西(读槽的声明顺序)
以**加字段**的方式补上,不动任何判定逻辑。
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kernel.definitions import MODE_MEMBER, MODE_PAIR  # noqa: E402
from kernel.extensions import Extension, Registry  # noqa: E402

FIXTURE_SET = "conf-v1"


# ---- M-1 行为库 -------------------------------------------------------------


class SeatShift(Extension):
    """`asm.seat_shift@1.0` —— 成员级:就位微移。

    ``seat_shift = 1.0e-7 / max(stiffness / 1.0e6, 1.0)``
    """

    def __init__(self) -> None:
        super().__init__("asm.seat_shift", "1.0")

    def run_time(self, ctx):
        stiffness = float(ctx.view.value("stiffness", MODE_MEMBER))
        shift = 1.0e-7 / max(stiffness / 1.0e6, 1.0)
        return {"writes": [{"name": "seat_shift", "mode": MODE_MEMBER, "value": shift}]}


def _plate_of(ctx) -> str:
    """在成员对里找出"板"那一半(靠自报属性 part_role)。"""
    for member in ctx.target[1]:
        if ctx.view.value("part_role", MODE_MEMBER, member=member) == "plate":
            return member
    raise KeyError("成员对里没有 part_role=plate 的成员")


class Preload(Extension):
    """`asm.preload@1.0` —— 成员对级:预紧。"""

    def __init__(self) -> None:
        super().__init__("asm.preload", "1.0")

    def run_time(self, ctx):
        nominal = float(ctx.view.value("nominal_gap", MODE_PAIR))
        plate = _plate_of(ctx)
        stiffness = float(ctx.view.value("stiffness", MODE_MEMBER, member=plate))
        seat = float(ctx.view.value("seat_shift", MODE_MEMBER, member=plate))
        gap = nominal + seat
        force = stiffness * gap
        return {
            "writes": [
                {"name": "gap", "mode": MODE_PAIR, "value": gap},
                {"name": "preload_force", "mode": MODE_PAIR, "value": force},
            ]
        }


class ContactEval(Extension):
    """`asm.contact_eval@1.0` —— 成员对级:接触。"""

    def __init__(self) -> None:
        super().__init__("asm.contact_eval", "1.0")

    def run_time(self, ctx):
        gap = float(ctx.view.value("gap", MODE_PAIR))
        limit = float(ctx.view.value("contact_limit", MODE_PAIR))
        preload = float(ctx.view.value("preload_force", MODE_PAIR))
        in_contact = gap <= limit
        return {
            "writes": [
                {"name": "contact_state", "mode": MODE_PAIR, "value": 1 if in_contact else 0},
                {"name": "contact_area", "mode": MODE_PAIR, "value": 3.14e-4 if in_contact else 0.0},
                {"name": "normal_force", "mode": MODE_PAIR, "value": preload if in_contact else 0.0},
            ]
        }


class Friction(Extension):
    """`asm.friction@1.0` —— 成员对级:摩擦。"""

    def __init__(self) -> None:
        super().__init__("asm.friction", "1.0")

    def run_time(self, ctx):
        state = float(ctx.view.value("contact_state", MODE_PAIR))
        target = float(ctx.view.value("target_friction", MODE_PAIR))
        coeff = target if state >= 1.0 else 0.0
        slip = float(ctx.view.value("slip", MODE_PAIR)) + 1.0e-6
        return {
            "writes": [
                {"name": "friction_coeff", "mode": MODE_PAIR, "value": coeff},
                {"name": "slip", "mode": MODE_PAIR, "value": slip},
            ]
        }


class ContactDefinition(Extension):
    """`asm.contact@1.0` —— 外部接触定义。"""

    def __init__(self) -> None:
        super().__init__("asm.contact", "1.0")

    def run_time(self, ctx):
        gap = float(ctx.view.value("gap", MODE_PAIR))
        limit = float(ctx.view.value("contact_limit", MODE_PAIR))
        if gap > limit:
            return {"contacts": []}
        return {"contacts": [{"point": {"kind": "face", "gap": gap}}]}


class GapCriterion(Extension):
    """`asm.gap_criterion@1.0` —— 判据:接触面容差(一次只判一个面)。"""

    def __init__(self) -> None:
        super().__init__("asm.gap_criterion", "1.0")

    def run_time(self, ctx):
        value = float(ctx.view.value("gap", MODE_PAIR))
        threshold = float(ctx.params["threshold"]["value"])
        cap = ctx.params.get("margin_cap")
        margin = threshold - value
        saturated = False
        if cap is not None and margin > float(cap):
            margin = float(cap)
            saturated = True
        ok = value <= threshold
        return {
            "conclusion": "成立" if ok else "不成立",
            "witness": {
                "quantity": "gap",
                "value": value,
                "threshold": threshold,
                "margin": margin,
                "margin_saturated": saturated,
            },
        }


class AggregateCriterion(Extension):
    """`asm.aggregate_criterion@1.0` —— **反面判据**:想把 20 个面压成一个数。

    能力式供给下它**拿不到**别的面的量 ⇒ 机制上做不出聚合(C2-B5 的防回归)。
    """

    def __init__(self) -> None:
        super().__init__("asm.aggregate_criterion", "1.0")

    def run_time(self, ctx):
        other = ("pair", ("bolt_01", "plate_01"))
        value = float(ctx.view.value("gap", MODE_PAIR, owner=other))
        return {
            "conclusion": "成立" if value <= 0.0005 else "不成立",
            "witness": {
                "quantity": "gap",
                "value": value,
                "threshold": 0.0005,
                "margin": 0.0005 - value,
                "margin_saturated": False,
            },
        }


# ---- 通用件 -----------------------------------------------------------------


class Setter(Extension):
    """`conf.setter@1.0` —— 把每一个声明的写槽写成常量 1.0。"""

    def __init__(self) -> None:
        super().__init__("conf.setter", "1.0")

    def run_time(self, ctx):
        writes = []
        for name, mode in ctx.declared_writes:
            writes.append({"name": name, "mode": mode, "value": 1.0})
        return {"writes": writes}


class SetterZero(Extension):
    """`conf.setter_zero@1.0` —— 把每一个声明的写槽写成常量 0.0。"""

    def __init__(self) -> None:
        super().__init__("conf.setter_zero", "1.0")

    def run_time(self, ctx):
        writes = []
        for name, mode in ctx.declared_writes:
            writes.append({"name": name, "mode": mode, "value": 0.0})
        return {"writes": writes}


class Toggle(Extension):
    """`conf.toggle@1.0` —— ``connected = 1 - connected``。"""

    def __init__(self) -> None:
        super().__init__("conf.toggle", "1.0")

    def run_time(self, ctx):
        old = float(ctx.view.value("connected", MODE_MEMBER))
        return {"writes": [{"name": "connected", "mode": MODE_MEMBER, "value": 1 - old}]}


class GreedyCriterion(Extension):
    """`conf.criterion@1.0` —— 通用判据(第一个读槽 vs 阈值)。"""

    def __init__(self) -> None:
        super().__init__("conf.criterion", "1.0")

    def run_time(self, ctx):
        declared = ctx.view.declared_reads
        if not declared:
            raise ValueError("判据没有声明读集")
        name, mode = declared[0]
        value = float(ctx.view.value(name, mode))
        threshold = float(ctx.params["threshold"]["value"])
        margin = threshold - value
        return {
            "conclusion": "成立" if value <= threshold else "不成立",
            "witness": {
                "quantity": name,
                "value": value,
                "threshold": threshold,
                "margin": margin,
                "margin_saturated": False,
            },
        }


class LoadTime(Extension):
    """`conf.load_time@1.0` —— 装载期扩展:产出一个成员 + 一个属性。"""

    def __init__(self) -> None:
        super().__init__("conf.load_time", "1.0")

    def load_time(self, params: Dict[str, Any], ctx) -> Dict[str, Any]:
        return {
            "members": [
                {
                    "id": "gen_box",
                    "pose": {"position": [0.0, 0.0, 0.0]},
                    "env_accept": ["inertial"],
                    "vars": {"slot": {"dim": "m", "value": 0.0}},
                }
            ],
            "attributes": [
                {
                    "name": "gen_limit",
                    "owner": {"member": "gen_box"},
                    "dim": "m",
                    "value": 1.0,
                    "source": {"id": "conf.load_time", "version": "1.0"},
                }
            ],
        }


# ---- 会犯错的扩展 -----------------------------------------------------------


class Overreach(Extension):
    """`conf.overreach@1.0` —— 读**没声明**的量 ⇒ `UNDECLARED_READ`。"""

    def __init__(self) -> None:
        super().__init__("conf.overreach", "1.0")

    def run_time(self, ctx):
        ctx.view.value("label", MODE_MEMBER)
        return {"writes": [{"name": "slot", "mode": MODE_MEMBER, "value": 1.0}]}


class CrossTarget(Extension):
    """`conf.cross_target@1.0` —— 读**别的目标**的量 ⇒ `CROSS_TARGET_READ`。

    读集必须是**成员级**的:它去读**另一个成员**(`m_other`)的同一个量。
    """

    def __init__(self) -> None:
        super().__init__("conf.cross_target", "1.0")

    def run_time(self, ctx):
        name, mode = ctx.view.declared_reads[0]
        ctx.view.value(name, mode, member="m_other")
        return {
            "writes": [
                {"name": n, "mode": m, "value": 1.0} for n, m in ctx.declared_writes
            ]
        }


class DeclaredNoWrite(Extension):
    """`conf.declared_no_write@1.0` —— 声明写却不写 ⇒ `WRITE_NOT_PERFORMED`。"""

    def __init__(self) -> None:
        super().__init__("conf.declared_no_write", "1.0")

    def run_time(self, ctx):
        return {"writes": []}


class UndeclaredWrite(Extension):
    """`conf.undeclared_write@1.0` —— 写**没声明**的量 ⇒ `UNDECLARED_WRITE`。"""

    def __init__(self) -> None:
        super().__init__("conf.undeclared_write", "1.0")

    def run_time(self, ctx):
        return {
            "writes": [
                {"name": "slot", "mode": MODE_MEMBER, "value": 1.0},
                {"name": "label", "mode": MODE_MEMBER, "value": "x"},
            ]
        }


class CrossTargetWrite(Extension):
    """`conf.cross_target_write@1.0` —— 写**别的目标** ⇒ `CROSS_TARGET_WRITE`。"""

    def __init__(self) -> None:
        super().__init__("conf.cross_target_write", "1.0")

    def run_time(self, ctx):
        return {
            "writes": [
                {"name": "slot", "mode": MODE_MEMBER, "value": 1.0},
                {"name": "slot", "mode": MODE_MEMBER, "value": 1.0, "owner": "m_other"},
            ]
        }


class Crash(Extension):
    """`conf.crash@1.0` —— 直接崩 ⇒ 崩溃分类(不是资源失败)。"""

    def __init__(self) -> None:
        super().__init__("conf.crash", "1.0")

    def run_time(self, ctx):
        raise RuntimeError("扩展故意崩了")


class BadResult(Extension):
    """`conf.bad_result@1.0` —— 返回值不是对象 ⇒ `BAD_EXTENSION_RESULT`。"""

    def __init__(self) -> None:
        super().__init__("conf.bad_result", "1.0")

    def run_time(self, ctx):
        return ["not", "a", "mapping"]


# ---- 会犯错的判据 -----------------------------------------------------------


class CrashCriterion(Extension):
    """`conf.crash_criterion@1.0` —— 判据自身崩了 ⇒ 该条判为 ERROR,进程正常退出。"""

    def __init__(self) -> None:
        super().__init__("conf.crash_criterion", "1.0")

    def run_time(self, ctx):
        raise ValueError("判据写错了")


class BadCriterion(Extension):
    """`conf.bad_criterion@1.0` —— 返回不合法结论。"""

    def __init__(self) -> None:
        super().__init__("conf.bad_criterion", "1.0")

    def run_time(self, ctx):
        return {"conclusion": "也许", "witness": {"quantity": "slot", "value": 1.0,
                                                  "threshold": 1.0, "margin": 0.0}}


class NoWitness(Extension):
    """`conf.no_witness@1.0` —— 有结论没见证点。"""

    def __init__(self) -> None:
        super().__init__("conf.no_witness", "1.0")

    def run_time(self, ctx):
        return {"conclusion": "成立"}


class WitnessOutside(Extension):
    """`conf.witness_outside@1.0` —— 见证点引用读集外的量。"""

    def __init__(self) -> None:
        super().__init__("conf.witness_outside", "1.0")

    def run_time(self, ctx):
        return {
            "conclusion": "成立",
            "witness": {"quantity": "not_in_reads", "value": 1.0,
                        "threshold": 1.0, "margin": 0.0},
        }


class ForeignCriterion(Extension):
    """`conf.foreign_criterion@1.0` —— 试图读**别的作用对象**的量。"""

    def __init__(self) -> None:
        super().__init__("conf.foreign_criterion", "1.0")

    def run_time(self, ctx):
        other = ("pair", ("bolt_01", "plate_01"))
        value = float(ctx.view.value("gap", MODE_PAIR, owner=other))
        return {
            "conclusion": "成立",
            "witness": {"quantity": "gap", "value": value,
                        "threshold": 1.0, "margin": 1.0 - value},
        }


# ---- 会犯错的接触定义 -------------------------------------------------------


class UnresolvedContact(Extension):
    """`conf.unresolved_contact@1.0` —— 给一个未解析的接触点。"""

    def __init__(self) -> None:
        super().__init__("conf.unresolved_contact", "1.0")

    def run_time(self, ctx):
        slot = float(ctx.view.value("pair_slot", MODE_PAIR))
        if slot > 0:
            return {"contacts": []}
        return {"contacts": [{"point": {"kind": "face", "value": slot}, "unresolved": True}]}


class PairContact(Extension):
    """`conf.pair_contact@1.0` —— 槽值 ≤ 0 ⇒ 接触(给一个接触点)。"""

    def __init__(self) -> None:
        super().__init__("conf.pair_contact", "1.0")

    def run_time(self, ctx):
        slot = float(ctx.view.value("pair_slot", MODE_PAIR))
        if slot > 0:
            return {"contacts": []}
        return {"contacts": [{"point": {"kind": "face", "value": slot}}]}


class BadContactResult(Extension):
    """`conf.bad_contact_result@1.0` —— ``contacts`` 不是列表。"""

    def __init__(self) -> None:
        super().__init__("conf.bad_contact_result", "1.0")

    def run_time(self, ctx):
        return {"contacts": "not-a-list"}


# ---- 注册表 -----------------------------------------------------------------


def make_registry() -> Registry:
    """`conf-v1` 的全部夹具。**两份实现必须产出同样的信封。**"""
    registry = Registry()
    for ext in (
        SeatShift(),
        Preload(),
        ContactEval(),
        Friction(),
        ContactDefinition(),
        GapCriterion(),
        AggregateCriterion(),
        Setter(),
        SetterZero(),
        Toggle(),
        GreedyCriterion(),
        LoadTime(),
        Overreach(),
        CrossTarget(),
        DeclaredNoWrite(),
        UndeclaredWrite(),
        CrossTargetWrite(),
        Crash(),
        BadResult(),
        CrashCriterion(),
        BadCriterion(),
        NoWitness(),
        WitnessOutside(),
        ForeignCriterion(),
        UnresolvedContact(),
        PairContact(),
        BadContactResult(),
    ):
        registry.register(ext)
    return registry
