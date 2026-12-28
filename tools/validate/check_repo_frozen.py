#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**仓库冻结检查** —— 总闸跑批期间**不许有新提交落进来**。

★ **为什么有这道检查(2026-12-29 r97 实测)**:
  r97 跑出 `PASS=69 FAIL=2`,两个红项是「精确档 + 登记表」⇒ **归因:同一个根因「selfcheck 有红」**
  ⇒ 而 selfcheck 之所以红,是因为**跑批期间有三个 README 提交落进了分支**
  (`b5f309b3` / `a657308f` / `455bbf9e` · 自检项数因此 421→429)
  ⇒ ⇒ 门禁读到的**半新半旧的世界** ⇒ 两个门禁读 `overview.md` 里那个自检项数 ⇒ 判红
  ⇒ ⇒ 重跑这两项:全绿 ⇒ ⇒ **与产品无关,是「跑批期间改了仓」**
  ⇒ ⇒ 这条纪律**写在 AGENTS.md 里**(「总闸运行期间不改仓库」)但**没有机器拦它**
  ⇒ ⇒ ⇒ 本检查把它变成**机器可判定**:起跑记 HEAD,收尾核对;动过 ⇒ 判红**并点名是哪几个提交**。

★ **口径**:
  ① 起跑时把 `git rev-parse HEAD` 写进 `--start-file`;
  ② 收尾时比当前 HEAD ⇒ 相同 ⇒ 绿;不同 ⇒ **红** + 打印 `start..now` 的提交清单;
  ③ **只查 HEAD(提交),不查工作树脏不脏** —— 因为门禁自己会重算派生产物
     (部分派生产物是**入库的**,如 `apps/<app>/catalog/objects.json`)⇒ 工作树变脏是**正常的**;
  ④ 不是 git 仓库 / 起跑记录不存在 ⇒ **跳过 + 点名**(不判红)⇒ 交付副本/演练副本照样能跑。

用法: python3 tools/validate/check_repo_frozen.py --start-file <路径>
退出码: 0 = 绿(或跳过); 1 = 跑批期间落了新提交
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys


def git(*args, cwd):
    try:
        p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    except OSError:
        return None
    if p.returncode != 0:
        return None
    return p.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-file", required=True)
    ap.add_argument("--root", default=".")
    args = ap.parse_args()

    cwd = os.path.abspath(args.root)
    now = git("rev-parse", "HEAD", cwd=cwd)
    if now is None:
        print("跳过:不是 git 仓库(或 git 不可用)⇒ 本门禁不覆盖(点名,不判红)")
        return 0

    if not os.path.exists(args.start_file):
        print("跳过:没有起跑记录 %s ⇒ 本门禁不覆盖(点名,不判红)" % args.start_file)
        return 0

    with open(args.start_file, "r", encoding="utf-8") as fh:
        start = fh.read().strip()
    if not start:
        print("跳过:起跑记录为空 ⇒ 本门禁不覆盖(点名,不判红)")
        return 0

    if start == now:
        print("仓库冻结 ✓(跑批期间 HEAD 未变:%s)" % now[:12])
        return 0

    log = git("log", "--oneline", "%s..%s" % (start, now), cwd=cwd) or "(取不到提交清单)"
    print("✗ 仓库在跑批期间被改了 ⇒ 本轮总闸的结果**不可信**(读到了半新半旧的世界)")
    print("  起跑 HEAD:%s" % start[:12])
    print("  收尾 HEAD:%s" % now[:12])
    print("  期间落进来的提交:")
    for line in log.splitlines():
        print("    · " + line)
    print("  ⇒ 处置:把上面这些提交挪出跑批窗口再重跑一轮 ⇒ "
          "纪律见 AGENTS.md「总闸运行期间不改仓库」")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
