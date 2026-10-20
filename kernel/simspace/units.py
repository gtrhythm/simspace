"""量纲与单位系统。

所有量都带量纲向量 [L, M, T, I, Θ, N, J] (长度/质量/时间/电流/温度/物质的量/光度)。
量纲不一致在 L2 静态检查中直接报错 —— 这是"单位错误毫秒级失败"的来源。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

Dim = Tuple[float, float, float, float, float, float, float]

DIMENSIONLESS: Dim = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
L: Dim = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
M: Dim = (0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0)
T: Dim = (0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0)
I: Dim = (0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
THETA: Dim = (0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0)
N: Dim = (0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)
J: Dim = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)


def dim_mul(a: Dim, b: Dim) -> Dim:
    return tuple(x + y for x, y in zip(a, b))


def dim_div(a: Dim, b: Dim) -> Dim:
    return tuple(x - y for x, y in zip(a, b))


def dim_pow(a: Dim, n: float) -> Dim:
    return tuple(x * n for x in a)


def dim_eq(a: Dim, b: Dim, tol: float = 1e-9) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def dim_str(d: Dim) -> str:
    if dim_eq(d, DIMENSIONLESS):
        return "1"
    names = ["m", "kg", "s", "A", "K", "mol", "cd"]
    num, den = [], []
    for v, n in zip(d, names):
        if abs(v) < 1e-9:
            continue
        if v > 0:
            num.append(n if abs(v - 1) < 1e-9 else f"{n}^{v:g}")
        else:
            den.append(n if abs(v + 1) < 1e-9 else f"{n}^{-v:g}")
    if not num and not den:
        return "1"
    s = "*".join(num) if num else "1"
    if den:
        s += "/" + "*".join(den)
    return s


# unit token -> (dim, scale-to-SI)
_UNIT_TABLE: Dict[str, Tuple[Dim, float]] = {
    "1": (DIMENSIONLESS, 1.0),
    "": (DIMENSIONLESS, 1.0),
    "rad": (DIMENSIONLESS, 1.0),
    "deg": (DIMENSIONLESS, math.pi / 180.0),
    "r": (DIMENSIONLESS, 1.0),
    "m": (L, 1.0),
    "mm": (L, 1e-3),
    "cm": (L, 1e-2),
    "km": (L, 1e3),
    "kg": (M, 1.0),
    "g": (M, 1e-3),
    "mg": (M, 1e-6),
    "t": (M, 1e3),
    "s": (T, 1.0),
    "ms": (T, 1e-3),
    "us": (T, 1e-6),
    "ns": (T, 1e-9),
    "min": (T, 60.0),
    "h": (T, 3600.0),
    "A": (I, 1.0),
    "K": (THETA, 1.0),
    "mol": (N, 1.0),
    "cd": (J, 1.0),
    "N": (dim_mul(M, dim_div(L, dim_pow(T, 2))), 1.0),
    "Pa": (dim_div(M, dim_mul(L, dim_pow(T, 2))), 1.0),
    "kPa": (dim_div(M, dim_mul(L, dim_pow(T, 2))), 1e3),
    "MPa": (dim_div(M, dim_mul(L, dim_pow(T, 2))), 1e6),
    "GPa": (dim_div(M, dim_mul(L, dim_pow(T, 2))), 1e9),
    "J": (dim_mul(M, dim_mul(dim_pow(L, 2), dim_pow(T, -2))), 1.0),
    "kJ": (dim_mul(M, dim_mul(dim_pow(L, 2), dim_pow(T, -2))), 1e3),
    "W": (dim_mul(M, dim_div(dim_pow(L, 2), T)), 1.0),
    "kW": (dim_mul(M, dim_div(dim_pow(L, 2), T)), 1e3),
    "V": (dim_div(dim_mul(M, dim_pow(L, 2)), dim_mul(T, I)), 1.0),
    "mV": (dim_div(dim_mul(M, dim_pow(L, 2)), dim_mul(T, I)), 1e-3),
    "C": (dim_mul(I, T), 1.0),
    "Ohm": (dim_div(dim_mul(M, dim_pow(L, 2)), dim_mul(dim_pow(T, 3), dim_pow(I, 2))), 1.0),
    "Hz": (dim_pow(T, -1), 1.0),
    "rpm": (dim_pow(T, -1), 1.0 / 60.0),
}


@dataclass(frozen=True)
class Quantity:
    """带量纲的量。value 已换算成 SI 基本单位。"""
    value: float
    dim: Dim

    def __post_init__(self):
        object.__setattr__(self, "value", float(self.value))
        object.__setattr__(self, "dim", tuple(self.dim))

    @property
    def dimensionless(self) -> bool:
        return dim_eq(self.dim, DIMENSIONLESS)

    def to_si(self, target: Dim) -> "Quantity":
        """把有量纲的值当作目标量纲使用（调用方需自行确认量纲一致）。"""
        return Quantity(self.value, target)

    def __repr__(self):
        return f"Quantity({self.value:g} {dim_str(self.dim)})"

    def as_json(self):
        return {"value": self.value, "dim": list(self.dim), "dim_str": dim_str(self.dim)}


def parse_unit(unit: str) -> Tuple[Dim, float]:
    """解析单位字符串 -> (量纲, 换算系数)。

    支持: "N*m", "kg/m^3", "N*m/rad", "m/s^2", "40 N*m" 中的单位部分。
    """
    if unit is None:
        return DIMENSIONLESS, 1.0
    s = unit.strip()
    if s == "":
        return DIMENSIONLESS, 1.0
    # 允许 "40 N*m" 这种把数值写在前面的写法
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(.*)$", s)
    prefix_num = 1.0
    if m:
        prefix_num = float(m.group(1))
        s = m.group(2).strip()
    if s == "":
        return DIMENSIONLESS, prefix_num

    tokens = re.split(r"([*/])", s)
    dim = DIMENSIONLESS
    scale = 1.0
    sign = 1.0
    expect_num = True
    for tok in tokens:
        if tok == "*":
            sign = 1.0
            expect_num = True
            continue
        if tok == "/":
            sign = -1.0
            expect_num = True
            continue
        if not tok:
            continue
        d, sc, exp = _parse_token(tok)
        if sign > 0:
            dim = dim_mul(dim, dim_pow(d, exp))
            scale *= sc ** exp
        else:
            dim = dim_div(dim, dim_pow(d, exp))
            scale *= sc ** (-exp)
    return dim, scale * prefix_num


def _parse_token(tok: str) -> Tuple[Dim, float, float]:
    """解析单个单位 token -> (量纲, 比例, 指数)。"""
    tok = tok.strip()
    exp = 1.0
    if "^" in tok:
        tok, _, e = tok.partition("^")
        tok = tok.strip()
        try:
            exp = float(e)
        except ValueError:
            exp = 1.0
    if tok in _UNIT_TABLE:
        d, sc = _UNIT_TABLE[tok]
        return d, sc, exp
    # 形如 "m2" / "m3" / "s-1"
    m = re.match(r"^([A-Za-zµ]+)([+-]?\d+)$", tok)
    if m:
        base, e = m.group(1), float(m.group(2))
        if base in _UNIT_TABLE:
            d, sc = _UNIT_TABLE[base]
            return d, sc, exp * e
    if tok in _UNIT_TABLE:
        d, sc = _UNIT_TABLE[tok]
        return d, sc, exp
    raise ValueError(f"未知单位: {tok!r}")


def parse_quantity(text, default_dim: Optional[Dim] = None) -> Quantity:
    """解析 "40 N*m" / "0.98" / 3.5 -> Quantity。"""
    if isinstance(text, (int, float)):
        dim = default_dim or DIMENSIONLESS
        return Quantity(float(text), dim)
    s = str(text).strip()
    if s == "":
        dim = default_dim or DIMENSIONLESS
        return Quantity(0.0, dim)
    num, _, unit = s.partition(" ")
    try:
        value = float(num)
    except ValueError:
        # 没有数值部分，整串当单位
        dim, scale = parse_unit(s)
        return Quantity(1.0 * scale, dim)
    unit = unit.strip()
    if unit == "":
        dim = default_dim or DIMENSIONLESS
        return Quantity(value, dim)
    dim, scale = parse_unit(unit)
    return Quantity(value * scale, dim)


def q(x, unit: str) -> Quantity:
    """便捷构造: q(40, "N*m")"""
    dim, scale = parse_unit(unit)
    return Quantity(float(x) * scale, dim)


def check_dim(value: Quantity, expected: Dim, tol: float = 1e-9) -> bool:
    return dim_eq(value.dim, expected, tol)


def fmt_q(value: Quantity, unit: str) -> str:
    dim, scale = parse_unit(unit)
    return f"{value.value / scale:g} {unit}"
