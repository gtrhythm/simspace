#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跑全部测试(只用标准库,不需要 pytest)。

用法::

    python3 tests/run_tests.py            # 全部
    python3 tests/run_tests.py test_m1    # 只跑某几个模块

退出码:0 = 全过;1 = 有失败。
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    loader = unittest.TestLoader()
    if argv:
        suite = unittest.TestSuite()
        for name in argv:
            suite.addTests(loader.loadTestsFromName(name))
    else:
        suite = loader.discover(start_dir=HERE, pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
