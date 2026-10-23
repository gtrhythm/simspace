"""作用域谓词:只读、能声明自己读了哪些量、能求值成集合。

设计依据:``docs/design/system-anatomy.md`` §10 第 2 条(谓词表达式的形式:
"必须只读 · 必须能声明它读哪些量 · 必须能求值成集合")·
``docs/design/implementation-spec.md`` §4 A-4(作用域求值与冻结)。

谓词表达式是**纯 JSON 树**(段内开放、可机读 ⇒ Agent 能直接写):

.. code-block:: json

    {"op": "and", "args": [
        {"op": "eq", "read": {"name": "contact_state", "mode": "pair"}, "value": 1},
        {"op": "in_group", "group": "flange"}
    ]}

支持算子:``always`` · ``and`` · ``or`` · ``not`` · ``eq`` · ``ne`` · ``lt`` ·
``le`` · ``gt`` · ``ge`` · ``in_group``。

**纪律**:
* 谓词**不写状态**(求值器只拿到只读的取值函数);
* 谓词读到的量**必须**在函数的读集里 ⇒ 装载期报错(A-1 第 4 步);
* 谓词求值**不产生新的依赖边** —— 依赖图建在读集上,谓词读集是读集的子集。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Sequence

from .definitions import MODE_MEMBER, QuantityKey

_OPS = {
    "always", "and", "or", "not",
    "eq", "ne", "lt", "le", "gt", "ge",
    "in_group",
}

_COMPARATORS = {
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "lt": lambda a, b: a < b,
    "le": lambda a, b: a <= b,
    "gt": lambda a, b: a > b,
    "ge": lambda a, b: a >= b,
}


class PredicateError(ValueError):
    """谓词表达式不合法。"""


def predicate_reads(expr: Any) -> List[QuantityKey]:
    """收集谓词读到的量(去重、保持出现顺序)。"""
    out: List[QuantityKey] = []
    _walk_reads(expr, out)
    return out


def _walk_reads(expr: Any, out: List[QuantityKey]) -> None:
    if not isinstance(expr, dict):
        raise PredicateError(f"谓词节点必须是对象: {expr!r}")
    op = expr.get("op")
    if op not in _OPS:
        raise PredicateError(f"未知谓词算子: {op!r}")
    if op in ("and", "or"):
        args = expr.get("args")
        if not isinstance(args, list) or not args:
            raise PredicateError(f"{op} 需要非空的 args 列表")
        for arg in args:
            _walk_reads(arg, out)
    elif op == "not":
        if "arg" not in expr:
            raise PredicateError("not 需要 arg")
        _walk_reads(expr["arg"], out)
    elif op in _COMPARATORS:
        read = expr.get("read")
        if not isinstance(read, dict) or "name" not in read:
            raise PredicateError(f"{op} 需要 read: {{name, mode}}")
        key = (str(read["name"]), str(read.get("mode", MODE_MEMBER)))
        if key not in out:
            out.append(key)
        if "value" not in expr:
            raise PredicateError(f"{op} 需要 value")


def validate_predicate(expr: Any) -> None:
    """装载期校验(顺带收集读集)。"""
    predicate_reads(expr)


def evaluate_predicate(expr: Any, read: Callable[[str, str], Any], groups: Sequence[str]) -> bool:
    """求值。``read(name, mode)`` 只读地取当前作用对象的量。"""
    op = expr["op"]
    if op == "always":
        return True
    if op == "and":
        return all(evaluate_predicate(a, read, groups) for a in expr["args"])
    if op == "or":
        return any(evaluate_predicate(a, read, groups) for a in expr["args"])
    if op == "not":
        return not evaluate_predicate(expr["arg"], read, groups)
    if op == "in_group":
        return str(expr["group"]) in groups
    if op in _COMPARATORS:
        spec = expr["read"]
        name = str(spec["name"])
        mode = str(spec.get("mode", MODE_MEMBER))
        value = read(name, mode)
        return bool(_COMPARATORS[op](value, expr["value"]))
    raise PredicateError(f"未知谓词算子: {op!r}")


def always() -> Dict[str, Any]:
    """恒真谓词(显式写出来,不靠缺省)。"""
    return {"op": "always"}
