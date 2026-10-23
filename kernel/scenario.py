"""M-1 拼接装配件(20 个接触面):竖切场景的定义 + 外部扩展。

场景来源:[``docs/CASES.md``](../../docs/CASES.md) §8 M-1(拼接装配件的构建与验证)。

**这个竖切踩到四类东西**:成员 + 属性(几何/公差/材料)+ 函数(预紧/接触/摩擦)+ 判据,
并且有**一条现成的反例**(旧框架 C2-B5:两个抓取只夹住一个却给另一个发 PASS)
⇒ 一条用例同时验收"表达力"和"证据不塌缩"。

结构:

.. code-block:: text

    20 个接触面 face_01 … face_20
      每个面 = 一对成员(plate_XX + bolt_XX) ⇒ 成员对级量(归属键 = 成员对)
    函数:seat_shift(成员级) → preload(成员对级) → contact_eval(成员对级) → friction(成员对级)
    判据:gap_within_tolerance —— **逐接触面**一条记录 ⇒ 20 个面 = 20 条记录

**装配语义(基准/公差链/过盈顺序)全部在外部**:这里只有一个"名义间隙 + 公差"的
最简模型;真实模型由调用方替换扩展即可,**系统不因此获得"装配"这个概念**。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .definitions import MODE_MEMBER, MODE_PAIR
from .extensions import Extension, Registry

FACE_COUNT = 20


# ---- 外部扩展(物理在外部,系统只管顺序/供给/对账) ---------------------------


def _plate_of(ctx) -> str:
    """在成员对里找出"板"那一半(靠自报属性 part_role)。"""
    for member in ctx.target[1]:
        if ctx.view.value("part_role", MODE_MEMBER, member=member) == "plate":
            return member
    raise KeyError("成员对里没有 part_role=plate 的成员")


class SeatShiftExtension(Extension):
    """成员级:装配后的就位微移(唯一给"成员级作用域"上链路的函数)。"""

    def __init__(self) -> None:
        super().__init__("asm.seat_shift", "1.0")

    def run_time(self, ctx):
        stiffness = ctx.view.value("stiffness", MODE_MEMBER)
        shift = 1.0e-7 / max(float(stiffness) / 1.0e6, 1.0)
        return {"writes": [{"name": "seat_shift", "mode": MODE_MEMBER, "value": shift}]}


class PreloadExtension(Extension):
    """成员对级:预紧 —— 写入间隙与预紧力。"""

    def __init__(self) -> None:
        super().__init__("asm.preload", "1.0")

    def run_time(self, ctx):
        nominal = ctx.view.value("nominal_gap", MODE_PAIR)
        plate = _plate_of(ctx)
        stiffness = ctx.view.value("stiffness", MODE_MEMBER, member=plate)
        seat = ctx.view.value("seat_shift", MODE_MEMBER, member=plate)
        gap = float(nominal) + float(seat)
        force = float(stiffness) * gap
        return {
            "writes": [
                {"name": "gap", "mode": MODE_PAIR, "value": gap},
                {"name": "preload_force", "mode": MODE_PAIR, "value": force},
            ]
        }


class ContactEvalExtension(Extension):
    """成员对级:接触 —— 写入接触状态、接触面积、法向力。"""

    def __init__(self) -> None:
        super().__init__("asm.contact_eval", "1.0")

    def run_time(self, ctx):
        gap = ctx.view.value("gap", MODE_PAIR)
        limit = ctx.view.value("contact_limit", MODE_PAIR)
        preload = ctx.view.value("preload_force", MODE_PAIR)
        in_contact = float(gap) <= float(limit)
        return {
            "writes": [
                {"name": "contact_state", "mode": MODE_PAIR, "value": 1 if in_contact else 0},
                {"name": "contact_area", "mode": MODE_PAIR, "value": 3.14e-4 if in_contact else 0.0},
                {"name": "normal_force", "mode": MODE_PAIR, "value": float(preload) if in_contact else 0.0},
            ]
        }


class FrictionExtension(Extension):
    """成员对级:摩擦 —— 写入摩擦系数与滑移。"""

    def __init__(self) -> None:
        super().__init__("asm.friction", "1.0")

    def run_time(self, ctx):
        state = ctx.view.value("contact_state", MODE_PAIR)
        target = ctx.view.value("target_friction", MODE_PAIR)
        coeff = float(target) if float(state) >= 1.0 else 0.0
        slip = ctx.view.value("slip", MODE_PAIR) + 1.0e-6
        return {
            "writes": [
                {"name": "friction_coeff", "mode": MODE_PAIR, "value": coeff},
                {"name": "slip", "mode": MODE_PAIR, "value": slip},
            ]
        }


class ContactDefinitionExtension(Extension):
    """外部接触定义(求接触的精确求值那一半)。"""

    def __init__(self) -> None:
        super().__init__("asm.contact", "1.0")

    def run_time(self, ctx):
        gap = ctx.view.value("gap", MODE_PAIR)
        limit = ctx.view.value("contact_limit", MODE_PAIR)
        if float(gap) > float(limit):
            return {"contacts": []}
        return {"contacts": [{"point": {"kind": "face", "gap": float(gap)}}]}


class GapCriterionExtension(Extension):
    """判据:接触面容差 —— **一次只判一个面**。"""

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


class AggregatingCriterionExtension(Extension):
    """**反面判据**:想把 20 个面压成"最大间隙"一个数。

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


def make_registry() -> Registry:
    registry = Registry()
    for ext in (
        SeatShiftExtension(),
        PreloadExtension(),
        ContactEvalExtension(),
        FrictionExtension(),
        ContactDefinitionExtension(),
        GapCriterionExtension(),
        AggregatingCriterionExtension(),
    ):
        registry.register(ext)
    return registry


# ---- 定义 -------------------------------------------------------------------


def _face_pair(index: int) -> Tuple[str, str, str]:
    plate = f"plate_{index:02d}"
    bolt = f"bolt_{index:02d}"
    return plate, bolt, f"face_{index:02d}"


#: 成员对级量:(名字, 量纲, 初值)
PAIR_VARS = (
    ("gap", "m", 0.0),
    ("preload_force", "N", 0.0),
    ("contact_state", None, 0),
    ("contact_area", "m^2", 0.0),
    ("normal_force", "N", 0.0),
    ("friction_coeff", None, 0.0),
    ("slip", "m", 0.0),
)

#: 成员对级属性:(名字, 量纲, 值)
PAIR_ATTRS = (
    ("nominal_gap", "m", 0.0),
    ("tolerance", "m", 0.0005),
    ("target_friction", None, 0.3),
    ("contact_limit", "m", 0.001),
    ("material", None, "steel"),
)


def make_definition(
    faces: int = FACE_COUNT,
    bad_face: Optional[int] = None,
    extra_criterion: bool = False,
    aggregate_criterion: bool = False,
    max_steps: int = 10,
    max_substeps: int = 100,
) -> Dict[str, Any]:
    """M-1 的定义。

    * ``bad_face`` —— 故意让某个面的名义间隙超差(用于"只有那 1 条不成立");
    * ``extra_criterion`` —— 追加摩擦判据(记录数 = 判据数 × 作用对象数);
    * ``aggregate_criterion`` —— 把判据换成"想聚合"的那个(必须被拒)。
    """
    members: List[Dict[str, Any]] = []
    attributes: List[Dict[str, Any]] = []
    for index in range(1, faces + 1):
        plate, bolt, face = _face_pair(index)
        x = 0.1 * index
        plate_entry = {
            "id": plate,
            "pose": {"position": [x, 0.0, 0.0]},
            "env_accept": ["inertial"],
            "groups": ["flange", "plate"],
            "bounds": {"center": [x, 0.0, 0.0], "radius": 0.02},
            "vars": {"seat_shift": {"dim": "m", "value": 0.0}},
            "attrs": {
                "stiffness": {
                    "dim": "N/m",
                    "value": 1.0e6,
                    "source": {"id": "asm.cad", "version": "1.0"},
                },
                "part_role": {
                    "dim": None,
                    "value": "plate",
                    "source": {"id": "asm.cad", "version": "1.0"},
                },
            },
        }
        bolt_entry = {
            "id": bolt,
            "pose": {"position": [x, 0.0, 0.01]},
            "env_accept": ["inertial"],
            "groups": ["bolt"],
            "bounds": {"center": [x, 0.0, 0.01], "radius": 0.01},
            "vars": {"seat_shift": {"dim": "m", "value": 0.0}},
            "attrs": {
                "stiffness": {
                    "dim": "N/m",
                    "value": 5.0e5,
                    "source": {"id": "asm.cad", "version": "1.0"},
                },
                "part_role": {
                    "dim": None,
                    "value": "bolt",
                    "source": {"id": "asm.cad", "version": "1.0"},
                },
            },
        }
        pair = {"pair": [plate, bolt], "id": face}
        for name, dim, value in PAIR_VARS:
            plate_entry["vars"][name] = {"dim": dim, "value": value, "owner": dict(pair)}
        nominal = 0.002 if (bad_face is not None and index == bad_face) else 0.0
        for name, dim, value in PAIR_ATTRS:
            if name == "nominal_gap":
                value = nominal
            attributes.append(
                {
                    "name": name,
                    "owner": dict(pair),
                    "dim": dim,
                    "value": value,
                    "source": {"id": "asm.cad", "version": "1.0"},
                }
            )
        members.append(plate_entry)
        members.append(bolt_entry)

    functions: List[Dict[str, Any]] = [
        {
            "id": "seat_shift",
            "impl": {"id": "asm.seat_shift", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "stiffness", "mode": "member"}],
            "writes": [{"name": "seat_shift", "mode": "member"}],
            "time_scope": "always",
            "failure_policy": "abort",
        },
        {
            "id": "preload",
            "impl": {"id": "asm.preload", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [
                {"name": "nominal_gap", "mode": "pair"},
                {"name": "stiffness", "mode": "member"},
                {"name": "seat_shift", "mode": "member"},
                {"name": "part_role", "mode": "member"},
            ],
            "writes": [
                {"name": "gap", "mode": "pair"},
                {"name": "preload_force", "mode": "pair"},
            ],
            "time_scope": "always",
            "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "预紧需要更细的子步"},
            "failure_policy": "abort",
        },
        {
            "id": "contact_eval",
            "impl": {"id": "asm.contact_eval", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [
                {"name": "gap", "mode": "pair"},
                {"name": "preload_force", "mode": "pair"},
                {"name": "contact_limit", "mode": "pair"},
            ],
            "writes": [
                {"name": "contact_state", "mode": "pair"},
                {"name": "contact_area", "mode": "pair"},
                {"name": "normal_force", "mode": "pair"},
            ],
            "time_scope": "always",
            "failure_policy": "abort",
        },
        {
            "id": "friction",
            "impl": {"id": "asm.friction", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [
                {"name": "contact_state", "mode": "pair"},
                {"name": "target_friction", "mode": "pair"},
                {"name": "slip", "mode": "pair"},
            ],
            "writes": [
                {"name": "friction_coeff", "mode": "pair"},
                {"name": "slip", "mode": "pair"},
            ],
            "time_scope": "always",
            "failure_policy": "abort",
        },
    ]

    criteria: List[Dict[str, Any]] = [
        {
            "id": "gap_within_tolerance",
            "impl": {
                "id": "asm.aggregate_criterion" if aggregate_criterion else "asm.gap_criterion",
                "version": "1.0",
            },
            "reads": [{"name": "gap", "mode": "pair"}],
            "window": {"kind": "final"},
            "agg": "max",
            "params": {"threshold": {"value": 0.0005, "dim": "m"}},
        }
    ]
    if extra_criterion:
        criteria.append(
            {
                "id": "friction_within_design",
                "impl": {"id": "asm.gap_criterion", "version": "1.0"},
                "reads": [{"name": "friction_coeff", "mode": "pair"}],
                "window": {"kind": "final"},
                "agg": "max",
                "params": {"threshold": {"value": 0.3, "dim": None}},
            }
        )

    return {
        "members": members,
        "functions": functions,
        "attributes": attributes,
        "criteria": criteria,
        "settings": {
            "frame": {
                "name": "assembly_frame",
                "units": {"length": "m", "time": "s", "mass": "kg"},
            },
            "env_assumptions": [{"id": "inertial", "description": "牛顿惯性系"}],
            "step_requests": [
                {"from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "调用方:装配检查"}
            ],
            "budget": {"max_steps": max_steps, "max_substeps": max_substeps},
            "record_policy": {"mode": "full", "block_size": 16},
            "read_ledger": {"max_entries": 32},
            "seed": 20261022,
            "parallel": {"units": 1},
            "contact": {
                "impl": {"id": "asm.contact", "version": "1.0"},
                "reads": [
                    {"name": "gap", "mode": "pair"},
                    {"name": "contact_limit", "mode": "pair"},
                ],
            },
        },
    }


def face_ids(faces: int = FACE_COUNT) -> List[str]:
    """外部给定的作用对象标识(A20):face_01 … face_20。"""
    return [f"face_{i:02d}" for i in range(1, faces + 1)]
