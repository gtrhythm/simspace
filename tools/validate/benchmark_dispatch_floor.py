#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**调用地板基准**(`benchmark_dispatch_floor.py`)—— 量"框架每次扩展调用要花多少",
以及"这花的钱里有多少是**模型自己的算术**"。

★ **为什么需要这个脚本**:要回答"加一个张量计算/代码生成工具能不能给物理模型计算
  提效",必须先把**每步的时间花在哪**量出来,而不是猜。本脚本用**合成空间**
  (临时目录,绝不写进 `apps/*/space/`)把两件事分开:

  ① **地板**:一个**体只有一次除法**的成员级模型(`asm.seat_shift`),
     64 个成员 ⇒ 量"框架一次调用 + 一次记账"的固定成本;
  ② **槽位标度**:同一个模型、**声明写槽数**从 1 增到 65 ⇒ 量
     "每(声明槽位 × 目标)"的边际成本。

  ⇒ **结论口径**:若"每(槽位×目标)"的边际成本 ≈ 10 ns 量级,而库里模型的算术是
     "几十条标量指令"(≈ 10 ns),那么**每步的物理时间里,真正属于算术的占比极小**
     ⇒ **算术层的优化器(包括张量/向量化代码生成)对当前库基本没有作用对象**;
     真正的杠杆在**调用次数**与**记账形态**。

★ **纪律**:
  - 只**读**仓库里的 `kernel-rs/target/release/perf_probe`(已编译的探针)与
    `apps/*/run/out/*.request.json`(既有请求文件)⇒ 不碰生产空间;
  - 合成空间只写临时目录(`--workdir`,默认 `/tmp/simspace-dispatch-floor`);
  - 输出是**测量**,不是判据 ⇒ **不进总闸**(与 `tools/validate/benchmark_*.py`
    里的其它基准脚本同口径:量,不判)。

用法:
    python3 tools/validate/benchmark_dispatch_floor.py                 # 打印表
    python3 tools/validate/benchmark_dispatch_floor.py --out /tmp/x.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROBE = os.path.join(ROOT, "kernel-rs", "target", "release", "perf_probe")

# 既有基线请求(用来对照"真空间"的每调用成本)
BASELINES = [
    ("laser", os.path.join(ROOT, "apps", "laser-engraver", "run", "out", "open-loop.request.json")),
    ("telehand", os.path.join(ROOT, "apps", "telehand", "run", "out", "A-baseline.assist_gain_ok.request.json")),
]


def _settings() -> dict:
    return {
        "frame": {"name": "dispatch_floor", "units": {"length": "m"}},
        "env_assumptions": [{"id": "inertial"}],
        "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.001, "reason": "合成探针"}],
        "budget": {"max_steps": 100000, "max_substeps": 10000000},
        "record_policy": {"mode": "full", "block_size": 16},
        "read_ledger": {"max_entries": 32},
        "seed": 20261212,
        "parallel": {"units": 1},
    }


def build_space(n_members: int, n_extra_writes: int) -> dict:
    """成员级合成空间:两个函数。

    * `init`(`conf.setter@1.0`)—— **只写不算**:写 `stiffness` + N 个填充量;
    * `seat_shift`(`asm.seat_shift@1.0`)—— **体只有一次除法**:`1e-7 / max(k/1e6, 1)`。

    ⇒ `n_extra_writes` 只改变**声明槽位数**,不改变算术量 ⇒ 差值即"槽位边际成本"。
    """
    members = []
    for i in range(n_members):
        vars_ = {
            "stiffness": {"dim": "N/m", "value": 1.0e7},
            "seat_shift": {"dim": "m", "value": 0.0},
        }
        for k in range(n_extra_writes):
            vars_[f"pad{k:03d}"] = {"dim": None, "value": 0.0}
        members.append(
            {
                "id": f"m{i:03d}",
                "pose": {"position": [0.0, 0.0, 0.0]},
                "env_accept": ["inertial"],
                "groups": ["g"],
                "vars": vars_,
            }
        )
    init_writes = [{"name": "stiffness", "mode": "member"}] + [
        {"name": f"pad{k:03d}", "mode": "member"} for k in range(n_extra_writes)
    ]
    return {
        "members": members,
        "functions": [
            {
                "id": "init",
                "impl": {"id": "conf.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "in_group", "group": "g"}},
                "reads": [],
                "writes": init_writes,
                "time_scope": "always",
                "failure_policy": "abort",
            },
            {
                "id": "seat_shift",
                "impl": {"id": "asm.seat_shift", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "in_group", "group": "g"}},
                "reads": [{"name": "stiffness", "mode": "member"}],
                "writes": [{"name": "seat_shift", "mode": "member"}],
                "time_scope": "always",
                "failure_policy": "abort",
            },
        ],
        "settings": _settings(),
    }


def run_probe(request: dict, workdir: str, tag: str, steps: int, repeats: int) -> dict:
    req_path = os.path.join(workdir, f"{tag}.request.json")
    out_path = os.path.join(workdir, f"{tag}.perf.json")
    with open(req_path, "w", encoding="utf-8") as fh:
        json.dump(request, fh)
    proc = subprocess.run(
        [PROBE, "--request", req_path, "--steps", str(steps), "--repeats", str(repeats),
         "--out", out_path],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()
        raise RuntimeError(f"{tag}: perf_probe 失败: {tail[-1] if tail else '(无输出)'}")
    with open(out_path, encoding="utf-8") as fh:
        return json.load(fh)


def _fit_slope(points) -> float:
    """用最小二乘拟合 `ns/call = a + b * (声明写槽数)` ⇒ b = 每槽位边际成本(ns)。"""
    n = len(points)
    if n < 2:
        return 0.0
    sx = sum(p[0] for p in points)
    sy = sum(p[1] for p in points)
    sxx = sum(p[0] * p[0] for p in points)
    sxy = sum(p[0] * p[1] for p in points)
    denom = n * sxx - sx * sx
    if denom == 0:
        return 0.0
    return (n * sxy - sx * sy) / denom


def main() -> int:
    ap = argparse.ArgumentParser(description="量:每次扩展调用的地板成本 + 每槽位边际成本")
    ap.add_argument("--steps", type=int, default=200)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--members", type=int, default=64)
    ap.add_argument("--workdir", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    if not os.path.exists(PROBE):
        print(f"探针不存在:{PROBE}(先编译:~/.cargo/bin/cargo build --release --manifest-path kernel-rs/Cargo.toml)",
              file=sys.stderr)
        return 2

    workdir = args.workdir or tempfile.mkdtemp(prefix="simspace-dispatch-floor-")
    os.makedirs(workdir, exist_ok=True)
    report: dict = {"schema": "simspace-dispatch-floor/1.0", "workdir": workdir,
                     "members": args.members, "steps": args.steps, "repeats": args.repeats}

    print("== 合成探针(成员级;体只有一次除法) ==")
    print("声明写槽/成员 | hot ms/step | ns/call | 边际(每槽位)")
    points = []
    for nw in (0, 4, 16, 64):
        req = {"space_id": f"dispatch_floor_{nw}", "definition": build_space(args.members, nw)}
        data = run_probe(req, workdir, f"floor_{nw}", args.steps, args.repeats)
        res = data["results"]
        ns_call = res["hot_loop"]["ns_per_call"]
        points.append((nw + 1, ns_call))
        print(f"{nw + 1:>13} | {res['hot_loop']['per_step_ms']:>11.6f} | {ns_call:>8.1f} |")
    slope = _fit_slope(points)
    intercept = points[0][1] - slope * points[0][0]
    print(f"\n拟合:ns/call ≈ {intercept:.1f} + {slope:.1f} × (声明写槽数)")
    print(f"⇒ 每调用固定 ≈ {intercept:.1f} ns;每(声明槽位)边际 ≈ {slope:.1f} ns")
    report["floor"] = {"points_ns_per_call": points, "fixed_ns_per_call": intercept,
                        "marginal_ns_per_declared_slot": slope}

    print("\n== 既有真空间(对照) ==")
    real = []
    for name, path in BASELINES:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            req = json.load(fh)
        data = run_probe(req, workdir, f"real_{name}", args.steps, args.repeats)
        res = data["results"]
        adv = res["advance"]["per_step_ms"]
        hot = res["hot_loop"]["per_step_ms"]
        fix = res["fixed_overhead"]
        print(f"{name:>9}: advance={adv:.6f} ms/step · hot={hot:.6f} ({hot / adv * 100:.1f}%) · "
              f"固定={fix['per_step_ms']:.6f} ({fix['fraction_of_advance'] * 100:.1f}%) · "
              f"{res['hot_loop']['calls_per_step']:.0f} 调用/步 · {res['hot_loop']['ns_per_call']:.1f} ns/调用")
        real.append({"space": name, "advance_ms": adv, "hot_ms": hot,
                     "hot_fraction": hot / adv, "fixed_ms": fix["per_step_ms"],
                     "fixed_fraction": fix["fraction_of_advance"],
                     "calls_per_step": res["hot_loop"]["calls_per_step"],
                     "ns_per_call": res["hot_loop"]["ns_per_call"]})
    report["real_spaces"] = real

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
        print(f"\n写出:{args.out}")
    if not args.workdir:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
