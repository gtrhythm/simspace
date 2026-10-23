"""适配器:Python 语义参考实现。

**它是尺子的一边**(差分对拍)。它的定位见
[`../../docs/design/implementation-m1.md`](../../docs/design/implementation-m1.md) §11:
**语义参考实现**,不是正式内核。

本适配器**不改动内核语义**;它把请求交给**内核自己的信封实现**
([`../../kernel/envelope.py`](../../kernel/envelope.py))—— 与 CLI 共用同一份口径。
"""

from __future__ import annotations

import os
import sys
from typing import Any, Dict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from conformance import fixtures_py  # noqa: E402
from kernel.envelope import run_request  # noqa: E402


class PythonRefAdapter:
    """把请求交给 Python 参考实现。"""

    name = "python_ref"

    def available(self) -> bool:
        return True

    def run(self, request: Dict[str, Any]) -> Dict[str, Any]:
        return run_request(request, fixtures_py.make_registry())
