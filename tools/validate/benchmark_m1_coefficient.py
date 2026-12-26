#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""★ **M1 系数复测**:"每步固定开销随 函数数×成员数 增长"的系数(µs/(函数·成员))。

> **为什么要有它**:`docs/design/perf-baseline.md` §6.3 的 M1 行原写 **0.46 µs/(函数·成员)**
> (原始出处:2026-12-12 合成扫描 · 1 成员×8 函数 = 19.9 µs/步 · 64 成员×8 函数 = 235.6 µs/步);
> 那次测量在 `runtime.rs:107-117` 的「**作用域序预计算**」落地**之前** ⇒ 台账 §3z 记的是
> "尚未量收益 ⇒ 不宣称提速数字"。
> 2026-12-26 本工具给出**可复现**的优化后数值 ⇒ **那条悬账可以收口**。

口径(与原测同构 ⇒ 可比):
  · 合成空间:`tools/validate/benchmark_dispatch_floor.py` 自己写的 `floor_*.request.json`
    (空间里固定 **8 个函数**;`--members N` 控制成员数;`floor_0` = 每成员 1 个声明写槽);
  · 量:**每步固定开销** = `perf_probe` 的 `advance.per_step_ms − hot_loop.per_step_ms`;
  · 抗抖动:同一配置跑 `--rounds` 轮**取最小**(机器是共享机 ⇒ 噪声 ±8%);
  · 两个口径都报:**斜率** (b−a)/((64−1)×8) 与 **平均** b/(8×64)。

用法:
    python3 tools/validate/benchmark_m1_coefficient.py [--rounds 3]
退出码 0 = 测到了;1 = 读不到(会说明是哪个点)。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
PROBE = os.path.join(ROOT, "kernel-rs", "target", "release", "perf_probe")
BUILDER = os.path.join(ROOT, "tools", "validate", "benchmark_dispatch_floor.py")
WORK = {"1": "/tmp/m1_coef_m1", "64": "/tmp/m1_coef_m64"}


def build(members: int) -> dict:
    wd = WORK[str(members)]
    subprocess.run([sys.executable, BUILDER, "--members", str(members), "--workdir", wd],
                   cwd=ROOT, capture_output=True, text=True)
    out = {}
    for n in sorted(os.listdir(wd)):
        if n.endswith(".request.json"):
            out[n] = os.path.join(wd, n)
    return out


def fixed_overhead_us(path: str):
    r = subprocess.run([PROBE, "--request", path, "--steps", "200", "--repeats", "3"],
                       cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    d = json.loads(r.stdout)["results"]
    return (d["advance"]["per_step_ms"] - d["hot_loop"]["per_step_ms"]) * 1000.0


def best_of(path: str, rounds: int):
    vals = [fixed_overhead_us(path) for _ in range(rounds)]
    vals = [v for v in vals if v is not None]
    return min(vals) if vals else None


def main() -> int:
    ap = argparse.ArgumentParser(description="M1 系数复测(每步固定开销)")
    ap.add_argument("--rounds", type=int, default=3, help="每点跑几轮取最小(默认 3)")
    args = ap.parse_args()

    if not os.path.isfile(PROBE):
        print("找不到 %s ⇒ 先 build release" % PROBE, file=sys.stderr)
        return 1
    print("== M1 系数复测(每步固定开销,µs/步;轮数 %d 取最小)== " % args.rounds)
    rows = {}
    for members in (1, 64):
        for name, path in build(members).items():
            if not name.startswith("floor_"):
                continue
            v = best_of(path, args.rounds)
            rows[(members, name)] = v
            print("  members=%-3d %-24s 固定开销 = %s"
                  % (members, name, ("%.2f µs/步" % v) if v is not None else "(读不到)"))
    k0 = "floor_0.request.json"
    a, b = rows.get((1, k0)), rows.get((64, k0))
    if a is None or b is None:
        print("\n(主口径两个点读不到 ⇒ 无法给系数)", file=sys.stderr)
        return 1
    slope = (b - a) / ((64 - 1) * 8)
    avg = b / (8 * 64)
    print()
    print("★ 主口径(floor_0:每成员 1 个声明写槽 · 8 函数):")
    print("   1 成员 × 8 函数  ⇒ %.2f µs/步" % a)
    print("   64 成员 × 8 函数 ⇒ %.2f µs/步" % b)
    print("   斜率口径 (b−a)/((64−1)×8) = %.3f µs/(函数·成员)" % slope)
    print("   平均口径 b/(8×64)           = %.3f µs/(函数·成员)" % avg)
    print("   对照原文(2026-12-12,优化前):19.9 / 235.6 µs/步 ⇒ 0.46(平均口径)")
    print("   ⇒ 优化后 vs 优化前(平均口径):%.3f vs 0.46 ⇒ %s"
          % (avg, ("降 %.0f%%" % (100 * (1 - avg / 0.46))) if avg < 0.46
             else ("升 %.0f%%" % (100 * (avg / 0.46 - 1)))))
    print("   ⇒ 机器是共享机(噪声 ±8%)⇒ 跨机器绝对值不可比;引用请连同本命令一起给。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
