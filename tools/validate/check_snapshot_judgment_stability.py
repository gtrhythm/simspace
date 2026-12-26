#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""★ **D1 机检**:重生成 conformance 快照后,**判定结论必须逐字段没变**。

> 为什么要有它:性能施工单(ADR-0074 那轮)的 **P1b** 让 `scope_skip` 事件"只在进入跳过集时发"
> ⇒ ⇒ **信封字节必然变**(17 个快照)⇒ 施工单 §2 的「D1 × D6 交互」条款要求:
> **变了字节的地方必须重生成快照,并说清"哪些变了、为什么"**。
> ⇒ 这个脚本把"说清"变成**可复算的机检**:把新旧快照逐字段对账,只允许事件流变少。

判据(逐条):
  1. `records` / `status` / `exit_code` / `provenance` ⇒ **逐字节相同**(判定结论与出处不变);
  2. `summary` ⇒ 逐字节相同,**但 `budget_used.wall_seconds` 豁免**(墙钟,随机器负载浮动;
     conformance 自己的比对口径也把这类"易变量"豁免);
  3. `events` ⇒ **只允许 `scope_skip` 变少**;其余事件种类的条数必须不变;
  4. `kernel_issued` ⇒ 变了是**预期**(它是信封的签发哈希)⇒ 脚本会点名,不放过。

用法:
    python3 tools/validate/check_snapshot_judgment_stability.py            # 与 HEAD 比
    python3 tools/validate/check_snapshot_judgment_stability.py --base HEAD~1
退出码:0 = 全绿;1 = 有红项(逐条打印原因)。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
SNAP_REL = "conformance/snapshots"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True).stdout


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def summary_norm(sm) -> str:
    sm = json.loads(json.dumps(sm))
    bu = sm.get("budget_used")
    if isinstance(bu, dict):
        bu.pop("wall_seconds", None)   # 墙钟 = 易变量,豁免
    return canon(sm)


def main() -> int:
    ap = argparse.ArgumentParser(description="D1:快照判定结论稳定性对账")
    ap.add_argument("--base", default="HEAD", help="对账基准(默认 HEAD)")
    args = ap.parse_args()

    changed = [p for p in git("diff", "--name-only", "--", SNAP_REL).split() if p]
    if not changed:
        print("没有已改动的快照 ⇒ 无需对账(全绿)")
        return 0
    print("已改动的快照数:%d · 基准:%s" % (len(changed), args.base))
    bad = []
    for rel in changed:
        path = os.path.join(ROOT, rel)
        new = json.load(open(path, encoding="utf-8"))
        old_raw = git("show", "%s:%s" % (args.base, rel))
        if not old_raw.strip():
            bad.append((rel, "基准里没有这个快照(新增)"))
            continue
        old = json.loads(old_raw)
        for key in ("records", "status", "exit_code", "provenance"):
            if canon(new.get(key)) != canon(old.get(key)):
                bad.append((rel, "%s 变了 ⇒ 判定结论/出处被改动" % key))
        if summary_norm(new.get("summary")) != summary_norm(old.get("summary")):
            bad.append((rel, "summary 变了(除 wall_seconds 外)⇒ 判定结论被改动"))
        co = Counter(e.get("kind") for e in old.get("events") or [])
        cn = Counter(e.get("kind") for e in new.get("events") or [])
        for kind in set(co) | set(cn):
            if kind == "scope_skip":
                continue
            if co.get(kind, 0) != cn.get(kind, 0):
                bad.append((rel, "事件种类 %s 条数 %s → %s ⇒ 不许变(只许 scope_skip 变少)"
                            % (kind, co.get(kind, 0), cn.get(kind, 0))))
        if cn.get("scope_skip", 0) > co.get("scope_skip", 0):
            bad.append((rel, "scope_skip 反而变多 %s → %s" % (co.get("scope_skip", 0), cn.get("scope_skip", 0))))
        wo = ((old.get("summary") or {}).get("budget_used") or {}).get("wall_seconds")
        wn = ((new.get("summary") or {}).get("budget_used") or {}).get("wall_seconds")
        print("  %-46s 判定四键同=%s · scope_skip %s→%s · 墙钟 %s→%s · 签发值变=%s" % (
            os.path.basename(rel),
            all(canon(new.get(k)) == canon(old.get(k)) for k in ("records", "status", "exit_code", "provenance")),
            co.get("scope_skip", 0), cn.get("scope_skip", 0), wo, wn,
            "是" if new.get("kernel_issued") != old.get("kernel_issued") else "否"))
    print()
    if bad:
        print("★ 红项 %d 条:" % len(bad))
        for rel, why in bad[:60]:
            print("   ✗", os.path.basename(rel), "—", why)
        return 1
    print("★ 全绿:判定四键 + summary(除墙钟)逐字节未变;events 只有 scope_skip 变少;签发值变化已记录。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
