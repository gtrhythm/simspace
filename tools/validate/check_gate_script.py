#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**门禁脚本自检 G1–G2** —— 抓「门禁项其实没跑」这一类**静默失效**。

★ **为什么要有**：本轮真抓到过一个**假绿** —— 标杆算例的两个门禁项被放进了另一个项的
  `bash -c '…'` 块里 ⇒ 子 shell 里 `run` 这个函数**不存在** ⇒ 报 `run: command not found`，
  而那两行又在 `set -e` **之前** ⇒ 块内继续跑完 ⇒ **该项照样显示绿**，但**那两个门禁项根本没跑**。
  ⇒ 静默失效是最危险的一种"看起来对"。本机检把这类失效变成硬红：

| 编号 | 断言 |
|---|---|
| **G1** | `tools/check_all.sh` 里**不得**在 `bash -c '…'` 块内出现门禁项级别的 `run` 调用（嵌套即失效） |
| **G2** | 本轮各门禁项的日志里**不得**出现 `command not found` / `not found` 之类的壳层报错 |

用法: python3 tools/validate/check_gate_script.py [--logs <目录>]
退出码: 0 全绿 · 1 有红项
"""
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
GATE = os.path.join(ROOT, "tools", "check_all.sh")


def check_nested_runs():
    """G1：门禁项不得嵌在 `bash -c '…'` 块里（子 shell 里没有 `run` 函数 ⇒ 静默失效）。"""
    bad = []
    in_block = False
    for i, line in enumerate(open(GATE, encoding="utf-8"), 1):
        stripped = line.strip()
        if not in_block:
            # ★ 只有"**跨行**的块"才需要盯着(单行块 `bash -c '…'` 在同一行就结束了)
            if re.search(r"bash -c\s*'", line) and not stripped.endswith("'"):
                in_block = True
            continue
        # 块内（到行尾的引号为止）
        if re.match(r"^run\s", stripped):
            bad.append((i, stripped))
        if stripped.endswith("'"):
            in_block = False
    return bad


def check_logs(logs_dir):
    """G2：各门禁项日志里不得出现壳层的 `command not found`。"""
    bad = []
    if not os.path.isdir(logs_dir):
        return bad
    for f in sorted(os.listdir(logs_dir)):
        if not f.endswith(".log"):
            continue
        p = os.path.join(logs_dir, f)
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if "command not found" in line:
                bad.append((f, i, line.strip()[:160]))
    return bad


def main():
    args = sys.argv[1:]
    logs = args[args.index("--logs") + 1] if "--logs" in args else "/tmp/check_all_logs"
    print("== 门禁脚本自检(G1–G2:抓静默失效)==")
    bad = 0
    nested = check_nested_runs()
    if nested:
        bad += 1
        for i, text in nested:
            print("      ✗ G1 第 %d 行:门禁项被嵌在 bash -c 块里 ⇒ 子 shell 里 run 不存在 ⇒ **该项不会跑**" % i)
            print("         %s" % text[:120])
    else:
        print("      ✓ G1 门禁项都在顶层(没有嵌在 bash -c 块里)")
    logs_bad = check_logs(logs)
    if logs_bad:
        bad += 1
        for f, i, line in logs_bad:
            print("      ✗ G2 %s 第 %d 行:%s" % (f, i, line))
    else:
        print("      ✓ G2 各门禁项日志里没有壳层报错(%s)" % logs)
    print("\n结果:%s" % ("全绿" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
