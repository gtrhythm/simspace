"""`simspace.tests` —— 让 `python -m simspace.tests.run_tests` 可用。

回归用例的实际源码放在 kernel/tests/(任务要求的目录布局:
run_tests.py / cases/ / baseline/),这里只把该目录挂进包的搜索路径,
避免同一份用例出现两份拷贝。
"""
from __future__ import annotations

import os

_KERNEL_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_TESTS_DIR = os.path.join(_KERNEL_DIR, "tests")

if os.path.isdir(_TESTS_DIR) and _TESTS_DIR not in __path__:
    __path__.append(_TESTS_DIR)
