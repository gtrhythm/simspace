"""数值与单位的表示(实现期选择 T0-2)。

设计依据:``docs/design/system-anatomy.md`` §10 第 1、3 条
(宿主语言与数值表示 / 位姿·姿态·单位的编码)· ``docs/design/implementation-spec.md`` §4 A-14
(定义层量纲相容性检查)· ``docs/REQUIREMENTS.md`` SP-28(量纲只在定义层)。

本模块落成三件事:

1. **标量 / 向量 / 数组的编码** —— 纯 Python 标量与序列;``json`` 可往返。
   数组用 ``list``(等长)表示,不引入 numpy 依赖(内核不因数值库而绑死;
   numpy 属"宿主运行时"的事,扩展可以用,内核不要求)。
2. **量纲挂在量上** —— ``Dimension`` = 基单位指数向量 + 换算比例。
   量纲只存在于**定义层**:程序内的裸数字没有量纲,证据里标"未声明量纲"。
3. **相容性** —— 两个量只有指数向量相同才相容;比例不同只是单位不同
   (m 与 mm 相容),指数不同则**装载期报错**。

被什么约束住:
* 状态必须**按归属键可分片、可序列化、可逐量交换** ⇒ 量纲与值都必须是
  可 JSON 化的纯数据。
* "程序内裸数字的静态拦截"明确**不支持**(SP-28)⇒ 本模块不提供裸数字检测,
  只提供"没有声明量纲"这一事实的记录方式。
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

# ---- 基单位 ----------------------------------------------------------------

#: 空间基准单位集里的基单位名 -> (量纲名称, 中文)
BASE_UNITS: Dict[str, str] = {
    "m": "length",
    "kg": "mass",
    "s": "time",
    "A": "current",
    "K": "temperature",
    "mol": "substance",
    "cd": "luminous",
}

#: 常用导出单位 -> (基单位表达式, 比例)
DERIVED_UNITS: Dict[str, Tuple[str, float]] = {
    "N": ("kg*m/s^2", 1.0),
    "J": ("kg*m^2/s^2", 1.0),
    "W": ("kg*m^2/s^3", 1.0),
    "Pa": ("kg/(m*s^2)", 1.0),
    "Hz": ("1/s", 1.0),
    "L": ("m^3", 1e-3),
}

#: 前缀 -> 比例
PREFIXES: Dict[str, float] = {
    "Y": 1e24, "Z": 1e21, "E": 1e18, "P": 1e15, "T": 1e12, "G": 1e9, "M": 1e6,
    "k": 1e3, "h": 1e2, "da": 1e1,
    "d": 1e-1, "c": 1e-2, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15,
    "a": 1e-18, "z": 1e-21, "y": 1e-24,
}

#: 无量纲的写法
DIMENSIONLESS = "1"

#: 证据里对"没有声明量纲"的量写的标记(SP-28 的另一半)
UNDECLARED_DIMENSION = "未声明量纲"


class DimensionError(ValueError):
    """量纲字符串不可解析。"""


class Dimension:
    """量纲 = 基单位指数向量 + 换算比例。

    * ``exponents``: ``{基单位: 指数}``(无量纲为空 dict);
    * ``scale``: 该单位的数值 × scale = 基单位下的数值(如 mm 的 scale=1e-3)。

    不可变、可哈希、可 JSON 化 —— 因为它要挂在量上,而量要能序列化。
    """

    __slots__ = ("_exponents", "_scale", "_text")

    def __init__(self, exponents: Dict[str, int], scale: float = 1.0, text: Optional[str] = None) -> None:
        self._exponents = dict(sorted(exponents.items()))
        self._scale = float(scale)
        self._text = text if text is not None else _render(self._exponents, self._scale)

    # -- 构造 ---------------------------------------------------------------

    @classmethod
    def parse(cls, text: str) -> "Dimension":
        """解析量纲字符串。

        支持:``1`` · ``m`` · ``mm`` · ``m/s`` · ``kg*m/s^2`` · ``N`` · ``kg*m^2/s^3``。
        """
        if text is None:
            raise DimensionError("量纲不能为 None")
        raw = text.strip()
        if raw in ("", "1", "-"):
            return cls({}, 1.0, DIMENSIONLESS)
        exps, scale = _parse_expression(raw, raw)
        return cls(exps, scale, raw)

    # -- 性质 ---------------------------------------------------------------

    @property
    def exponents(self) -> Dict[str, int]:
        return dict(self._exponents)

    @property
    def scale(self) -> float:
        return self._scale

    @property
    def text(self) -> str:
        return self._text

    def is_dimensionless(self) -> bool:
        return not any(self._exponents.values())

    def compatible_with(self, other: "Dimension") -> bool:
        """相容 = 指数向量相同(单位不同无妨:m 与 mm 相容)。"""
        return self._exponents == other._exponents

    def to_base(self, value: float) -> float:
        return value * self._scale

    def from_base(self, value_base: float) -> float:
        return value_base / self._scale

    def convert(self, value: float, to: "Dimension") -> float:
        if not self.compatible_with(to):
            raise DimensionError(f"量纲不相容: {self.text} → {to.text}")
        return self.to_base(value) / to.scale

    def to_dict(self) -> Dict[str, Any]:
        return {"exponents": self._exponents, "scale": self._scale, "text": self._text}

    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, Dimension)
            and other._exponents == self._exponents
            and math.isclose(other._scale, self._scale, rel_tol=1e-12)
        )

    def __hash__(self) -> int:
        return hash((tuple(self._exponents.items()), round(self._scale, 15)))

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"Dimension({self._text!r})"


def _render(exponents: Dict[str, int], scale: float) -> str:
    if not any(exponents.values()):
        return DIMENSIONLESS
    parts = []
    for base, exp in sorted(exponents.items()):
        parts.append(base if exp == 1 else f"{base}^{exp}")
    return "*".join(parts)


def _split_power(factor: str) -> Tuple[str, int]:
    if "^" in factor:
        name, _, power = factor.partition("^")
        try:
            return name.strip(), int(power)
        except ValueError:
            raise DimensionError(f"因子 {factor!r} 的指数不是整数")
    return factor, 1


def _parse_expression(raw: str, whole: str) -> Tuple[Dict[str, int], float]:
    """把 ``a*b/c^d`` 解析成 (指数向量, 换算比例)。"""
    exps: Dict[str, int] = {}
    scale = 1.0
    parts = raw.split("/")
    for index, part in enumerate(parts):
        sign = 1 if index == 0 else -1
        part = part.strip().strip("()").strip()
        if not part:
            raise DimensionError(f"量纲 {whole!r} 解析失败:空的除数项")
        for factor in part.split("*"):
            factor = factor.strip().strip("()").strip()
            if not factor:
                raise DimensionError(f"量纲 {whole!r} 解析失败:空的因子")
            name, power = _split_power(factor)
            unit_exps, unit_scale = _unit_exponents(name)
            for base, exp in unit_exps.items():
                exps[base] = exps.get(base, 0) + sign * exp * power
            scale *= unit_scale ** (sign * power)
    return exps, scale


def _unit_exponents(name: str) -> Tuple[Dict[str, int], float]:
    """单位名 -> (指数向量, 比例)。"""
    if name in BASE_UNITS:
        return {name: 1}, 1.0
    if name in DERIVED_UNITS:
        expr, factor = DERIVED_UNITS[name]
        exps, _ = _parse_expression(expr, expr)
        return exps, factor
    # 前缀 + 基单位(或导出单位)
    for plen in (2, 1):
        if len(name) <= plen:
            continue
        prefix, rest = name[:plen], name[plen:]
        if prefix in PREFIXES and rest in BASE_UNITS:
            return {rest: 1}, PREFIXES[prefix]
    if len(name) > 1:
        prefix, rest = name[0], name[1:]
        if prefix in PREFIXES and rest in DERIVED_UNITS:
            expr, factor = DERIVED_UNITS[rest]
            exps, _ = _parse_expression(expr, expr)
            return exps, PREFIXES[prefix] * factor
    raise DimensionError(f"未知单位 {name!r}")


def parse_dimension(text: Optional[str]) -> Optional[Dimension]:
    """``None`` 或空串 ⇒ 没有声明量纲(程序内裸数字的合法状态)。"""
    if text is None:
        return None
    if isinstance(text, Dimension):
        return text
    if not str(text).strip():
        return None
    return Dimension.parse(str(text))


def dimension_text(dim: Optional[Dimension]) -> str:
    """证据里写量纲用的文本;没声明 ⇒ ``未声明量纲``。"""
    return dim.text if dim is not None else UNDECLARED_DIMENSION


# ---- 值的编码 ---------------------------------------------------------------

SCALAR = "scalar"
VECTOR = "vector"
ARRAY = "array"
TEXT = "text"


def value_kind(value: Any) -> str:
    if isinstance(value, bool):
        return SCALAR
    if isinstance(value, (int, float)):
        return SCALAR
    if isinstance(value, str):
        return TEXT
    if isinstance(value, (list, tuple)):
        if value and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            return VECTOR if len(value) <= 3 else ARRAY
        return ARRAY
    return TEXT


def encode_value(value: Any) -> Any:
    """把值编码成 JSON 可往返的纯数据(元组 ⇒ 列表)。"""
    if isinstance(value, tuple):
        return [encode_value(v) for v in value]
    if isinstance(value, list):
        return [encode_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): encode_value(v) for k, v in value.items()}
    if isinstance(value, (int, float, str, bool)) or value is None:
        return value
    raise TypeError(f"不可序列化的值类型: {type(value)!r}")


def decode_value(value: Any) -> Any:
    """与 :func:`encode_value` 对称(元组还原为列表,便于比较)。"""
    return value


def numeric(value: Any) -> float:
    """取数值(标量或长度为 1 的序列);不可用时抛错。"""
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, (list, tuple)) and len(value) == 1 and isinstance(value[0], (int, float)):
        return float(value[0])
    raise TypeError(f"不是数值: {value!r}")


def is_finite_number(value: Any) -> bool:
    try:
        return math.isfinite(numeric(value))
    except (TypeError, ValueError):
        return False
