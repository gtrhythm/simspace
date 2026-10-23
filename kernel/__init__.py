"""SimSpace 内核 —— 面向 Agent 的多保真仿真运行时(M1 竖切)。

这是**第一次实现**。范围:M0 规格 → M1 竖切。

入口:

.. code-block:: python

    from kernel import load_space, new_run
    from kernel import scenario

    space = load_space(scenario.make_definition(), registry=scenario.make_registry())
    run = new_run(space)
    run.advance()
    records = run.judge("gap_within_tolerance", scenario.face_ids())
    print(run.summary())

三个动作(对外接口就这三个):
**推进一步**(:meth:`Run.advance`)· **求接触**(:meth:`Run.contacts`)· **出判定**(:meth:`Run.judge`)。

边界(不做):acausal 代数求解 · 冲击/互补接触求解 · 静态全函数性检查 ·
锁/互斥/事务 · 场求解器/插值核/网格生成 · 跨机事务与回滚 · 守恒账本 ·
批次级局部重算 · 场景级聚合结论。
"""

from .definitions import Space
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
    CapabilityError,
    ContractError,
    StructuredError,
)
from .extensions import Extension, Registry
from .loader import load_space
from .records import (
    BOUNDARY_STATEMENTS,
    CONC_HELD,
    CONC_NOT_HELD,
    CONC_UNKNOWN,
    JudgementRecord,
)
from .runtime import Run

__all__ = [
    "load_space",
    "new_run",
    "Space",
    "Run",
    "Registry",
    "Extension",
    "StructuredError",
    "ContractError",
    "CapabilityError",
    "JudgementRecord",
    "CONC_HELD",
    "CONC_NOT_HELD",
    "CONC_UNKNOWN",
    "BOUNDARY_STATEMENTS",
    "STATUS_NORMAL",
    "STATUS_BUDGET",
    "STATUS_INVALID",
    "STATUS_CRASH",
    "EXIT_OK",
    "EXIT_NOT_HELD",
    "EXIT_INVALID",
    "EXIT_UNKNOWN",
    "EXIT_CRASH",
]

__version__ = "0.1.0-m1"


def new_run(
    space: Space,
    registry: Registry = None,
    params: dict = None,
    external_slots: dict = None,
) -> Run:
    """开一次运行(**与空间隔离**):同一份定义可以跑很多次。"""
    return Run(space, registry=registry, params=params, external_slots=external_slots)
