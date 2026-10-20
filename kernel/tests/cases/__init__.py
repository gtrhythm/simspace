"""回归用例的注册表。

用例模块放在 kernel/tests/cases/ 下,每个模块用 `@case(...)` 注册若干函数。
用例函数签名固定为 `fn(t: Ctx)`,`t` 是断言器(见 harness.Ctx)。
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import Callable, List, Optional

try:
    from harness import Ctx  # noqa: F401  (重新导出,便于用例统一 import)
except ImportError:  # 直接 import cases 时自举路径
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from harness import Ctx  # noqa: F401

DEFAULT_TIMEOUT = 60.0


@dataclass
class Case:
    name: str
    fn: Callable[[Ctx], None]
    timeout: float = DEFAULT_TIMEOUT
    doc: str = ""
    tags: List[str] = field(default_factory=list)


CASES: List[Case] = []


def case(name: str, timeout: float = DEFAULT_TIMEOUT, tags: Optional[List[str]] = None):
    """注册一个回归用例。name 必须全局唯一。"""

    def deco(fn: Callable[[Ctx], None]) -> Callable[[Ctx], None]:
        for c in CASES:
            if c.name == name:
                raise ValueError(f"重复的用例名: {name}")
        CASES.append(Case(name=name, fn=fn, timeout=timeout,
                          doc=(fn.__doc__ or "").strip().splitlines()[0] if fn.__doc__ else "",
                          tags=list(tags or [])))
        return fn

    return deco
