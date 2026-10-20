#!/usr/bin/env python3
"""SimSpace 内核回归测试 runner —— 纯标准库实现(不引 pytest 等外部依赖)。

入口:
    python3 -m simspace.tests.run_tests              # 全部用例
    python3 kernel/tests/run_tests.py                # 同上(直接跑脚本)
    python3 -m simspace.tests.run_tests --filter arm # 只跑名字含 "arm" 的用例
    python3 -m simspace.cli selftest                 # 内核 CLI 里的等价入口

约定:
    * 输出 "N passed, M failed",有失败时退出码非 0。
    * 单个用例超过 60s 判失败(超时信息里带用例名)。
    * 用例之间互不依赖(每个用例自己准备数据)。
    * 断言失败打印 "期望 vs 实际" + 可定位上下文(run_id / 谓词名 / 可观测量名)。
"""
from __future__ import annotations

import argparse
import importlib
import os
import pkgutil
import signal
import sys
import time
import traceback

_HERE = os.path.dirname(os.path.abspath(__file__))
_KERNEL = os.path.dirname(_HERE)
for _p in (_HERE, _KERNEL):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import CASES, Case  # noqa: E402
from harness import Ctx, TestFailure  # noqa: E402


# ------------------------------------------------------------------ 超时
class _Timeout(Exception):
    pass


def _alarm_handler(signum, frame):
    raise _Timeout()


def _install_timeout(seconds: float):
    """返回 (是否可用, 恢复函数)。POSIX 下用 SIGALRM 实现单用例超时。"""
    if seconds <= 0 or not hasattr(signal, "SIGALRM"):
        return False, lambda: None
    try:
        old = signal.signal(signal.SIGALRM, _alarm_handler)
    except (ValueError, OSError):
        return False, lambda: None
    signal.setitimer(signal.ITIMER_REAL, seconds)

    def restore():
        signal.setitimer(signal.ITIMER_REAL, 0)
        try:
            signal.signal(signal.SIGALRM, old)
        except (ValueError, OSError):
            pass

    return True, restore


# ------------------------------------------------------------------ 发现
def discover() -> None:
    """导入 cases/ 下的全部用例模块,填充 CASES 注册表。"""
    import cases as cases_pkg
    for _, mod_name, _ in pkgutil.iter_modules(cases_pkg.__path__):
        if mod_name.startswith("_"):
            continue
        importlib.import_module(f"cases.{mod_name}")


# ------------------------------------------------------------------ 执行
class _Result:
    def __init__(self, name: str):
        self.name = name
        self.passed = False
        self.failed = False
        self.error = ""
        self.elapsed = 0.0
        self.timed_out = False


def run_case(c: Case, verbose: bool = False) -> _Result:
    r = _Result(c.name)
    t0 = time.perf_counter()
    has_timeout, restore = _install_timeout(c.timeout)
    try:
        c.fn(Ctx(c.name))
        r.passed = True
    except _Timeout:
        r.failed = True
        r.timed_out = True
        r.error = f"用例超时(>{c.timeout:g}s)"
    except TestFailure as e:
        r.failed = True
        r.error = str(e)
    except Exception as e:  # 未预期的异常:也算失败,并保留栈
        r.failed = True
        r.error = f"{type(e).__name__}: {e}"
        if verbose:
            r.error += "\n" + traceback.format_exc()
    finally:
        restore()
    r.elapsed = time.perf_counter() - t0
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="simspace.selftest",
                                 description="SimSpace 内核回归自测")
    ap.add_argument("--filter", default="", help="只跑名字包含该子串的用例(不区分大小写)")
    ap.add_argument("--update-baseline", action="store_true",
                    help="用当前行为重写 kernel/tests/baseline/*.json")
    ap.add_argument("--list", action="store_true", help="只列出用例,不执行")
    ap.add_argument("-v", "--verbose", action="store_true", help="失败时打印完整栈")
    ap.add_argument("--quiet", action="store_true", help="只输出汇总")
    args = ap.parse_args(argv)

    discover()

    if args.update_baseline:
        from cases.scenarios import update_baselines
        n = update_baselines()
        if not args.quiet:
            print(f"已更新 {n} 个基线快照 -> kernel/tests/baseline/")
        return 0

    selected = [c for c in CASES
                if (not args.filter) or (args.filter.lower() in c.name.lower())]

    if args.list:
        for c in CASES:
            mark = "*" if c in selected else " "
            print(f"{mark} {c.name:52s} {c.doc}")
        print(f"\n共 {len(CASES)} 个用例,筛选后 {len(selected)} 个")
        return 0

    if not selected:
        print(f"没有用例匹配 --filter {args.filter!r}(共 {len(CASES)} 个用例)", file=sys.stderr)
        return 2

    results = []
    t_start = time.perf_counter()
    for c in selected:
        r = run_case(c, verbose=args.verbose)
        results.append(r)
        if not args.quiet:
            if r.passed:
                print(f"  PASS  {c.name:52s} {r.elapsed * 1000:8.1f} ms")
            else:
                print(f"  FAIL  {c.name:52s} {r.elapsed * 1000:8.1f} ms")
                for line in r.error.splitlines():
                    print(f"        {line}")

    n_pass = sum(1 for r in results if r.passed)
    n_fail = sum(1 for r in results if r.failed)
    total = time.perf_counter() - t_start
    print(f"\n{n_pass} passed, {n_fail} failed  (共 {len(results)} 个用例, "
          f"{total * 1000:.0f} ms)")
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
