"""单位/量纲系统回归(docs/DESIGN.md §4 的 L2 前提:量纲错误必须毫秒级失败)。"""
from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from harness import Ctx  # noqa: E402


@case("units_parse_quantity", timeout=60.0)
def t_parse_quantity(t: Ctx):
    """带单位字符串 -> SI 数值 + 量纲向量。"""
    from simspace.units import parse_quantity
    q = parse_quantity("40 N*m")
    t.close(q.value, 40.0, "40 N*m 的数值", abs_tol=1e-12)
    q2 = parse_quantity("2.5 kg")
    t.close(q2.value, 2.5, "2.5 kg 的数值", abs_tol=1e-12)
    q3 = parse_quantity("100 mm")
    t.close(q3.value, 0.1, "100 mm 的 SI 数值", abs_tol=1e-12)
    q4 = parse_quantity("90 deg")
    t.close(q4.value, 1.5707963267948966, "90 deg 的弧度值", abs_tol=1e-12)
    q5 = parse_quantity("0.5")
    t.close(q5.value, 0.5, "无量纲数值", abs_tol=1e-12)
    t.ok(q5.dimensionless, "裸数值应是无量纲", "")


@case("units_dimension_vectors", timeout=60.0)
def t_dimension_vectors(t: Ctx):
    """量纲向量:力的组合、幂次、量纲一致性判定。"""
    from simspace.units import (
        DIMENSIONLESS, L, M, T, dim_div, dim_eq, dim_mul, dim_pow, dim_str, parse_unit,
    )
    force = dim_mul(M, dim_div(L, dim_pow(T, 2)))
    torque = dim_mul(M, dim_mul(dim_pow(L, 2), dim_pow(T, -2)))
    t.ok(dim_eq(force, (1.0, 1.0, -2.0, 0.0, 0.0, 0.0, 0.0)), f"力的量纲: {dim_str(force)}", "")
    t.ok(dim_eq(torque, (2.0, 1.0, -2.0, 0.0, 0.0, 0.0, 0.0)), f"力矩的量纲: {dim_str(torque)}", "")
    t.ok(not dim_eq(force, torque), "力与力矩不应同量纲", "")
    d, _scale = parse_unit("N*m")
    t.ok(dim_eq(d, torque), f"N*m 的量纲: {dim_str(d)}", "")
    d2, _ = parse_unit("kg*m^2/s^2")
    t.ok(dim_eq(d2, torque), f"kg*m^2/s^2 的量纲: {dim_str(d2)}", "")
    d1, _ = parse_unit("1")
    t.ok(dim_eq(d1, DIMENSIONLESS), "1 应无量纲", "")


@case("units_dim_str_stable", timeout=60.0)
def t_dim_str(t: Ctx):
    """dim_str 的输出是**基线的一部分**:诊断信息里会出现它,不能随意改。"""
    from simspace.units import dim_str, parse_unit
    for unit, expect in (("N", "m*kg/s^2"), ("N*m", "m^2*kg/s^2"), ("m/s^2", "m/s^2"),
                          ("kg/m^3", "kg/m^3"), ("rad", "1"), ("1", "1")):
        d, _ = parse_unit(unit)
        t.eq(dim_str(d), expect, f"dim_str({unit})")


@case("units_rejects_unknown_unit", timeout=60.0)
def t_unknown_unit(t: Ctx):
    """未知单位必须报错(而不是悄悄当无量纲)。"""
    from simspace.units import parse_quantity, parse_unit
    try:
        parse_unit("furlong")
        t.fail("未知单位应抛 ValueError")
    except ValueError:
        pass
    try:
        parse_quantity("3 furlong")
        t.fail("未知单位应抛 ValueError")
    except ValueError:
        pass


@case("units_scale_factors", timeout=60.0)
def t_scale_factors(t: Ctx):
    """单位换算系数必须正确(否则物理量全错但测试可能仍"通过")。"""
    from simspace.units import parse_quantity
    cases = [("1 g", 1e-3), ("1 cm", 1e-2), ("1 km", 1e3), ("1 ms", 1e-3),
             ("1 min", 60.0), ("1 h", 3600.0), ("1 kPa", 1e3), ("1 MPa", 1e6),
             ("1 rpm", 1.0 / 60.0)]
    for text, expect in cases:
        q = parse_quantity(text)
        t.close(q.value, expect, f"{text} 的 SI 数值", abs_tol=1e-15, rel_tol=1e-12)
