"""测试用的公共件:小定义 + 扩展。

纪律:测试要**能证伪** —— 写成"若 X 不成立则测试失败"的形式,
不是"跑通即过"。

术语来源:``docs/design/implementation-plan.md`` §5(10 条设计承诺)。
"""

from __future__ import annotations

import copy
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kernel.definitions import MODE_MEMBER  # noqa: E402
from kernel.extensions import Extension, Registry  # noqa: E402

SOURCE = {"id": "test.src", "version": "1.0"}


# ---- 扩展 -------------------------------------------------------------------


class ValueExtension(Extension):
    """把 ``value`` 写进 ``slot``;``read_slot`` 决定它读不读那个量。"""

    def __init__(self, extension_id: str, value: float = 1.0, read_slot: Optional[str] = None,
                 omit_write: bool = False, extra_read: Optional[str] = None,
                 read_member: Optional[str] = None,
                 raise_error: bool = False) -> None:
        super().__init__(extension_id, "1.0")
        self.value = value
        self.read_slot = read_slot
        self.omit_write = omit_write
        self.extra_read = extra_read
        self.read_member = read_member
        self.raise_error = raise_error

    def run_time(self, ctx):
        if self.raise_error:
            raise RuntimeError("扩展故意崩了")
        reads = {}
        if self.read_slot:
            reads[self.read_slot] = ctx.view.value(self.read_slot, MODE_MEMBER)
        if self.read_member:
            # 读**别的成员**的量 ⇒ 能力式供给必须挡住
            ctx.view.value(self.read_slot or "slot", MODE_MEMBER, member=self.read_member)
        if self.extra_read:
            # 读**没声明**的量 ⇒ 能力式供给必须挡住
            ctx.view.value(self.extra_read, MODE_MEMBER)
        writes = []
        if not self.omit_write:
            writes.append({"name": "slot", "mode": MODE_MEMBER, "value": self.value})
        return {"writes": writes, "consumed": sorted(reads)}


class ScriptedExtension(Extension):
    """按脚本写的扩展:读哪些量、写哪些量、写成什么值。

    ``value`` 可以是常数,也可以是 ``callable(ctx, old_value)``。
    ``log`` 用来记调用序列(验证顺序与作用域冻结)。
    """

    def __init__(
        self,
        extension_id: str,
        reads: Sequence[Tuple[str, str]] = (),
        writes: Sequence[Tuple[str, str]] = (),
        value: Any = 1.0,
        log: Optional[List[Any]] = None,
        version: str = "1.0",
    ) -> None:
        super().__init__(extension_id, version)
        self.reads = list(reads)
        self.writes = list(writes)
        self.value = value
        self.log = log

    def run_time(self, ctx):
        old = None
        for name, mode in self.reads:
            old = ctx.view.value(name, mode)
        if self.log is not None:
            self.log.append(("call", self.id, ctx.target))
        out = []
        for name, mode in self.writes:
            if callable(self.value):
                new = self.value(ctx, old)
            else:
                new = self.value
            out.append({"name": name, "mode": mode, "value": new})
        return {"writes": out}


class GreedyCriterion(Extension):
    """判据:把 ``quantity`` 与阈值比一比。"""

    def __init__(self, extension_id: str = "test.criterion", quantity: str = "slot",
                 mode: str = MODE_MEMBER) -> None:
        super().__init__(extension_id, "1.0")
        self.quantity = quantity
        self.mode = mode

    def run_time(self, ctx):
        value = float(ctx.view.value(self.quantity, self.mode))
        threshold = float(ctx.params["threshold"]["value"])
        margin = threshold - value
        return {
            "conclusion": "成立" if value <= threshold else "不成立",
            "witness": {
                "quantity": self.quantity,
                "value": value,
                "threshold": threshold,
                "margin": margin,
                "margin_saturated": False,
            },
        }


class CrashCriterion(Extension):
    """判据自己崩了 ⇒ 该条判为 ERROR,进程正常退出。"""

    def __init__(self) -> None:
        super().__init__("test.crash_criterion", "1.0")

    def run_time(self, ctx):
        raise ValueError("判据写错了")


class ForeignReadCriterion(Extension):
    """判据试图读**别的**作用对象的量 ⇒ 能力式供给必须挡住(C2-B5 的防回归)。"""

    def __init__(self, other_owner: Tuple[str, Tuple[str, str]]) -> None:
        super().__init__("test.foreign_criterion", "1.0")
        self.other_owner = other_owner

    def run_time(self, ctx):
        value = float(ctx.view.value("slot", MODE_MEMBER, owner=self.other_owner))
        return {
            "conclusion": "成立",
            "witness": {
                "quantity": "slot",
                "value": value,
                "threshold": 1.0,
                "margin": 1.0 - value,
                "margin_saturated": False,
            },
        }


# ---- 小定义 -----------------------------------------------------------------


def minimal_definition(
    members: int = 2,
    steps: int = 1,
    max_steps: int = 10,
    max_substeps: int = 100,
    record_mode: str = "full",
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """一个最小的空间:``members`` 个成员,一个函数写 ``slot``,一个判据读它。"""
    definition: Dict[str, Any] = {
        "members": [
            {
                "id": f"m{index}",
                "pose": {"position": [float(index), 0.0, 0.0]},
                "env_accept": ["inertial"],
                "vars": {"slot": {"dim": "m", "value": 0.0}},
                "attrs": {"label": {"dim": None, "value": "x", "source": SOURCE}},
            }
            for index in range(members)
        ],
        "functions": [
            {
                "id": "setter",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [],
                "writes": [{"name": "slot", "mode": "member"}],
                "time_scope": "always",
                "failure_policy": "abort",
            }
        ],
        "attributes": [
            {
                "name": "limit",
                "owner": {"member": "m0"},
                "dim": "m",
                "value": 1.0,
                "source": SOURCE,
            }
        ],
        "criteria": [
            {
                "id": "slot_ok",
                "impl": {"id": "test.criterion", "version": "1.0"},
                "reads": [{"name": "slot", "mode": "member"}],
                "window": {"kind": "final"},
                "agg": "last",
                "params": {"threshold": {"value": 1.0, "dim": "m"}},
            }
        ],
        "settings": {
            "frame": {"name": "test_frame", "units": {"length": "m"}},
            "env_assumptions": [{"id": "inertial"}],
            "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "测试"}],
            "budget": {"max_steps": max_steps, "max_substeps": max_substeps},
            "record_policy": {"mode": record_mode, "block_size": 8},
            "read_ledger": {"max_entries": 16},
            "seed": 1,
            "parallel": {"units": 1},
        },
    }
    if extra:
        for key, value in extra.items():
            if isinstance(value, list):
                definition[key] = definition.get(key, []) + value
            else:
                definition[key] = value
    return definition


def minimal_registry(**kwargs: Any) -> Registry:
    registry = Registry()
    registry.register(ValueExtension("test.setter", value=kwargs.pop("value", 0.5), **kwargs))
    registry.register(GreedyCriterion())
    registry.register(CrashCriterion())
    return registry


def clone(definition: Dict[str, Any]) -> Dict[str, Any]:
    return copy.deepcopy(definition)
