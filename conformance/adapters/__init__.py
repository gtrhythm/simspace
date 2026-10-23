"""适配器:把一份请求交给**某个内核实现**,拿回**同一个信封**。

> **用例本身与语言无关**;适配器是"怎么把请求交给某个实现"。

| 适配器 | 交给谁 | 怎么交 |
|---|---|---|
| [`python_ref.py`](./python_ref.py) | Python 语义参考实现(`kernel/`) | 进程内调用 |
| [`rust_kernel.py`](./rust_kernel.py) | Rust 内核二进制 | `--request <file> --envelope` |

两边必须产出**逐字段相同**的信封 —— 那是差分对拍要查的东西。
"""

from __future__ import annotations

from typing import Any, Dict


class Adapter:
    """适配器接口。"""

    name = "abstract"

    def run(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """跑一份请求 ⇒ 返回信封(字典)。"""
        raise NotImplementedError

    def available(self) -> bool:
        """这个适配器现在能用吗(比如 Rust 二进制还没编)。"""
        return True


def get_adapter(name: str) -> Adapter:
    if name == "python_ref":
        from . import python_ref

        return python_ref.PythonRefAdapter()
    if name == "rust_kernel":
        from . import rust_kernel

        return rust_kernel.RustKernelAdapter()
    raise KeyError("没有这个适配器: %r" % (name,))
