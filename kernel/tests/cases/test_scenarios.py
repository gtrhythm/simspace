"""场景级回归:每个场景一个用例,断言 plan/run 与基线快照完全一致。

覆盖:
  * 5 个既有场景(gear_pair / gear_jam / robot_arm / robot_arm_dynamic / robot_pick_cloth)
  * 1 个"预期失败"对照场景(robot_arm_dynamic_saturated)
"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from cases.scenarios import SCENARIO_NAMES, compare_to_baseline  # noqa: E402


def _make(name: str):
    def fn(t):
        compare_to_baseline(t, name)
    fn.__doc__ = f"场景 {name}:plan/run 结果与基线快照一致"
    return fn


for _name in SCENARIO_NAMES:
    # 60s 预算:最慢的 robot_pick_cloth 实测 ~37 s(本地)/ ~25 s(容器)
    case(f"scenario_{_name}", timeout=60.0)(_make(_name))
