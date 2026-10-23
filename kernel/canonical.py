"""规范化 JSON(跨语言可比的口径)—— 出处哈希的输入。

规格:[`../../conformance/envelope.md`](../../conformance/envelope.md) §5.2。
Rust 侧有**逐字对应**的实现([`../../kernel-rs/src/canonical.rs`](../../kernel-rs/src/canonical.rs))。

规则(两边逐字实现):

1. 对象键**按码点升序**排序(UTF-8 字节序 == 码点序);
2. 分隔符**不带空格**;
3. 字符串转义与 Python ``json.dumps(ensure_ascii=False)`` 一致
   (只转义 ``"`` ``\\`` 与 ``< 0x20`` 的控制字符;``\\b \\f \\n \\r \\t`` 用短写,其余 ``\\u00xx``;
   不转义 ``/``;非 ASCII 原样输出);
4. 整数 → 十进制整数文本;
5. **浮点数 → JSON 字符串**,内容是 ``f"{x:.17f}"``
   (定点 17 位小数)—— 绕开两门语言各自的浮点文本格式差异;
6. ``null`` / ``true`` / ``false`` 同 JSON。

**为什么浮点要变成字符串**:Python 的 ``repr(1e-7)`` 是 ``"1e-07"``,Rust 的 ``{}`` 是 ``"0.0000001"``
—— 同一��数,两种文本 ⇒ 哈希不可能逐位相同。定点 17 位两边都做到"正确舍入",
所以它是一个**跨语言稳定**的表示。
"""

from __future__ import annotations

import hashlib
from typing import Any

_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}


def escape_string(text: str) -> str:
    """JSON 字符串转义(ensure_ascii=False 的口径)。"""
    out = ['"']
    for char in text:
        escaped = _ESCAPES.get(char)
        if escaped is not None:
            out.append(escaped)
        elif ord(char) < 0x20:
            out.append("\\u%04x" % ord(char))
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def canonical_json(value: Any) -> str:
    """规范化 JSON 文本。"""
    out: list = []
    _write(value, out)
    return "".join(out)


def _write(value: Any, out: list) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, str):
        out.append(escape_string(value))
    elif isinstance(value, int):
        out.append(str(int(value)))
    elif isinstance(value, float):
        out.append(escape_string("%.17f" % value))
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for index, item in enumerate(value):
            if index:
                out.append(",")
            _write(item, out)
        out.append("]")
    elif isinstance(value, dict):
        out.append("{")
        for index, key in enumerate(sorted(value, key=lambda k: str(k))):
            if index:
                out.append(",")
            out.append(escape_string(str(key)))
            out.append(":")
            _write(value[key], out)
        out.append("}")
    else:
        raise TypeError("不可序列化的值类型: %r" % (type(value),))


def canonical_hash(value: Any) -> str:
    """规范化 JSON 的 SHA-256(十六进制小写)。"""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
