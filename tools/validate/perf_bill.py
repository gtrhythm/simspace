#!/usr/bin/env python3
"""**每步成本账单**(perf bill)—— 用**消融法**把一个时间步的每一毫秒归因。

> **为什么有它**:仓库已有一份 `docs/design/perf-baseline.md`,但它只给了
> "advance / hot_loop / 固定开销"三个口径,**没有回答"剩下的是什么"**。
> 本脚本用**四组消融**把整步拆成可归因的账单:
>
> | 消融 | 手段 | 归因出 |
> |---|---|---|
> | `no_hertz` | 把 `foot_edge_radius` 置 0 ⇒ Hertz 在 4001 点扫描**之前**退出(`hertz.rs:184-187`) | **Hertz 峰值剪应力数值搜索** |
> | `no_snapshot` | `record_policy → sampled(every=N)` ⇒ 快照几乎不生成 | **快照渲染** |
> | `no_skip` | 给所有成员对补上角色属性(值不匹配)⇒ 谓词读**成功** ⇒ **0 个 `scope_skip` 事件**,而**选中的目标集逐字相同** | **`scope_skip` 事件流** |
> | `no_l3` | 去掉 `settings.contact` + 依赖它的判据 + 只有它写的 4 个 var | **整个 L3 接触子系统** |
>
> ★ **只读**:本脚本只读仓库、只往 `/tmp` 写;**不碰仓库任何文件**。
> ★ **消融的等价性**:每个消融都**逐字保持语义**(`no_skip` 会核对第 0 步每个函数选中的
>   目标集合完全相同;`no_hertz` 只让 Hertz **拒绝**而不是算错)。
> ⇒ 因此 Δ 是**纯成本差**,不是"跑得更少所以更快"的假账。

用法:
    python3 tools/validate/perf_bill.py                      # 两个负载都测,打印账单
    python3 tools/validate/perf_bill.py --repeats 3          # 少跑几遍(机器吵时)
    python3 tools/validate/perf_bill.py --only laser         # 只测一个
    python3 tools/validate/perf_bill.py --out /tmp/bill.json  # 落 JSON

★ **读数纪律**(照 ADR-0042 决策四):机器噪声大时**取多次的最小值**,不要取平均;
  每个消融的 Δ 必须在**两个独立会话**里复现才算数。
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PROBE = os.path.join(ROOT, "kernel-rs", "target", "release", "perf_probe")
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")

LOADS = {
    "laser": "apps/laser-engraver/run/out/open-loop.request.json",
    "telehand": "apps/telehand/run/out/A-baseline.assist_gain_ok.request.json",
}


# ---------------------------------------------------------------- 读数


def measure(request_path: str, steps: int, repeats: int) -> dict | None:
    """跑一次 perf_probe,取结果;失败返回 None(不是 0)。"""
    if not os.path.isfile(PROBE):
        return None
    proc = subprocess.run(
        [PROBE, "--request", request_path, "--steps", str(steps), "--repeats", str(repeats)],
        capture_output=True, text=True, cwd=ROOT,
    )
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    r = data["results"]
    return {
        "advance": r["advance"]["per_step_ms"],
        "hot": r["hot_loop"]["per_step_ms"],
        "fixed": r["fixed_overhead"]["per_step_ms"],
        "calls_per_step": r["advance"]["calls_per_step"],
    }


def best_of(path: str, steps: int, repeats: int, rounds: int) -> dict | None:
    """同一变体跑 `rounds` 次,取 advance 最小的那次(抗机器抖动)。"""
    best = None
    for _ in range(rounds):
        m = measure(path, steps, repeats)
        if m is None:
            return None
        if best is None or m["advance"] < best["advance"]:
            best = m
    return best


# ---------------------------------------------------------------- 消融构造


def _pair_role_attrs(space: dict) -> list:
    """收集所有 `*_role` 属性的 (名字 → source),供 no_skip 复用同一 source。"""
    src = {}
    for a in space.get("attributes", []):
        name = a.get("name", "")
        if name.endswith("_role"):
            src.setdefault(name, a.get("source"))
    return src


def ab_no_hertz(req: dict) -> dict:
    """让 Hertz 在 4001 点扫描之前就退出(相对曲率归零)。"""
    out = copy.deepcopy(req)
    for m in out["definition"]["members"]:
        a = m.get("attrs") or {}
        if "foot_edge_radius" in a:
            a["foot_edge_radius"]["value"] = 0.0
    return out


def ab_no_snapshot(req: dict, every: int = 1000) -> dict:
    """快照几乎不生成 ⇒ 差值 = 快照渲染成本。"""
    out = copy.deepcopy(req)
    out["definition"]["settings"]["record_policy"] = {
        "mode": "sampled", "block_size": 16, "sample_every": every,
    }
    return out


def ab_no_skip(req: dict) -> dict:
    """0 个 `scope_skip` 事件,而**选中的目标集逐字相同**。

    ★ 陷阱:补的属性必须**复用原属性的 `source`** —— 否则装载期报
      `SOURCE_MISMATCH`("同一个量 X 被声明了两个来源")。
    """
    out = copy.deepcopy(req)
    space = out["definition"]
    attrs = space.get("attributes", [])
    pair_of, roles_by_pair, src_of = {}, {}, {}
    for a in attrs:
        owner = a.get("owner") or {}
        if "pair" not in owner:
            continue
        pid = owner["id"]
        pair_of[pid] = owner["pair"]
        roles_by_pair.setdefault(pid, set())
        if a["name"].endswith("_role"):
            roles_by_pair[pid].add(a["name"])
            src_of.setdefault(a["name"], a.get("source"))
    added = []
    for pid, members in pair_of.items():
        for name in sorted(src_of):
            if name in roles_by_pair[pid]:
                continue
            added.append({
                "name": name, "owner": {"id": pid, "pair": members},
                "dim": None, "value": "none", "source": src_of[name],
            })
    space.setdefault("attributes", []).extend(added)
    return out


def ab_no_l3(req: dict) -> dict:
    """去掉整个 L3 接触子系统。

    ★ 陷阱:必须同时去掉 ① `settings.contact` ② 依赖它的判据
      ③ **只有它写的** 4 个 var —— 否则报 `NO_WRITER`。
    """
    out = copy.deepcopy(req)
    space = out["definition"]
    space["settings"].pop("contact", None)
    space["criteria"] = [
        c for c in space.get("criteria", [])
        if c.get("id") != "contact_pressure_below_tensile_ok"
    ]
    drop = {"contact_p_max", "contact_width", "contact_tau_max", "contact_von_mises"}
    for m in space["members"]:
        for n in drop:
            (m.get("vars") or {}).pop(n, None)
    return out


ABLATIONS = {
    "no_hertz": ab_no_hertz,
    "no_snapshot": ab_no_snapshot,
    "no_skip": ab_no_skip,
    "no_l3": ab_no_l3,
}

# 每个消融归因出哪一笔(用于打印账单)
ATTR = {
    "no_hertz": ("Hertz 峰值剪应力扫描", "接触子系统内"),
    "no_snapshot": ("快照渲染", "固定开销"),
    "no_skip": ("scope_skip 事件流", "hot_loop 内"),
    "no_l3": ("整个 L3 接触子系统", "固定开销"),
}


# ---------------------------------------------------------------- 等价性核对


def scope_targets(request_path: str) -> dict | None:
    """取第 0 步每个函数选中的目标集合(用于核对消融的等价性)。"""
    if not os.path.isfile(KERNEL):
        return None
    proc = subprocess.run(
        [KERNEL, "--request", request_path, "--envelope"],
        capture_output=True, text=True, cwd=ROOT,
    )
    if proc.returncode != 0:
        return None
    try:
        env = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None
    out = {}
    for e in env.get("events", []):
        if e.get("kind") == "scope_enter" and e.get("step") == 0:
            out.setdefault(e["payload"]["function"], []).append(
                tuple(sorted(e["payload"]["targets"])))
    return {k: sorted(v) for k, v in out.items()}


def event_census(request_path: str) -> dict | None:
    """每步的事件构成。"""
    env = None
    if os.path.isfile(KERNEL):
        proc = subprocess.run(
            [KERNEL, "--request", request_path, "--envelope"],
            capture_output=True, text=True, cwd=ROOT,
        )
        if proc.returncode == 0:
            try:
                env = json.loads(proc.stdout)
            except json.JSONDecodeError:
                env = None
    if env is None:
        return None
    steps = max(1, len([e for e in env.get("events", []) if e.get("kind") == "step_begin"]))
    c = Counter(e.get("kind") for e in env.get("events", []))
    return {k: round(v / steps, 2) for k, v in sorted(c.items())}


# ---------------------------------------------------------------- 主流程


def run_load(name: str, path: str, steps: int, repeats: int, rounds: int, work: str) -> dict:
    with open(os.path.join(ROOT, path)) as fh:
        base_req = json.load(fh)

    results = {"load": name, "request": path, "variants": {}}

    base_file = os.path.join(work, f"{name}_base.json")
    with open(base_file, "w") as fh:
        json.dump(base_req, fh, ensure_ascii=False)
    base = best_of(base_file, steps, repeats, rounds)
    if base is None:
        print(f"[SKIP] {name}: perf_probe 读不到(先 build release)", file=sys.stderr)
        return {}
    results["variants"]["base"] = base

    # 事件构成 + 第 0 步目标集(基线)
    results["events_per_step"] = event_census(base_file)
    base_targets = scope_targets(base_file)

    for key, fn in ABLATIONS.items():
        variant = fn(base_req)
        vfile = os.path.join(work, f"{name}_{key}.json")
        with open(vfile, "w") as fh:
            json.dump(variant, fh, ensure_ascii=False)
        m = best_of(vfile, steps, repeats, rounds)
        if m is None:
            results["variants"][key] = None
            continue
        m["delta_advance"] = base["advance"] - m["advance"]
        m["delta_hot"] = base["hot"] - m["hot"]
        m["delta_fixed"] = base["fixed"] - m["fixed"]
        if key == "no_skip":
            t = scope_targets(vfile)
            m["targets_identical"] = (base_targets is not None and t == base_targets)
            m["events_per_step"] = event_census(vfile)
        if key == "no_l3":
            m["events_per_step"] = event_census(vfile)
        results["variants"][key] = m

    return results


def print_bill(res: dict) -> None:
    name = res.get("load")
    if not name:
        return
    base = res["variants"]["base"]
    print(f"\n=== {name} ===  advance {base['advance']:.4f} ms/步 · "
          f"hot {base['hot']:.4f} · fixed {base['fixed']:.4f} "
          f"({100 * base['fixed'] / max(base['advance'], 1e-9):.1f}%) · "
          f"{base['calls_per_step']:.0f} 调用/步")
    ev = res.get("events_per_step")
    if ev:
        print("  事件/步: " + " · ".join(f"{k}={v}" for k, v in ev.items()))
    print(f"  {'消融':<14}{'Δadvance':>11}{'占比':>8}   归因")
    for key in ABLATIONS:
        m = res["variants"].get(key)
        if m is None:
            print(f"  {key:<14}{'(读不到)':>11}")
            continue
        d = m["delta_advance"]
        pct = 100 * d / max(base["advance"], 1e-9)
        label, bucket = ATTR[key]
        extra = ""
        if key == "no_skip":
            extra = "  [目标集逐字相同: %s]" % ("是" if m.get("targets_identical") else "**否**")
            ev = m.get("events_per_step") or {}
            if "scope_skip" in ev:
                extra += f"  [变体 scope_skip/步 = {ev['scope_skip']}]"
        print(f"  {key:<14}{d:>10.4f}m{pct:>7.1f}%   {label}({bucket}){extra}")
    print("  ★ 若某个 Δ 与本单 §1.2 的登记值差得多,**先看 rounds 够不够**(机器共享 ⇒ 至少 3)。")


def main() -> int:
    ap = argparse.ArgumentParser(description="每步成本账单(消融法)")
    ap.add_argument("--repeats", type=int, default=5, help="perf_probe 每次的重复数")
    ap.add_argument("--rounds", type=int, default=4,
                    help="同一变体跑几遍取最小(★ 机器共享时**至少 3**;"
                         "实测同一消融在 rounds=1 与 rounds=9 之间的 Δ 能差 2 倍以上)")
    ap.add_argument("--steps", type=int, default=200, help="perf_probe 的步数")
    ap.add_argument("--only", choices=sorted(LOADS), help="只测一个负载")
    ap.add_argument("--out", help="把结果写成 JSON")
    args = ap.parse_args()

    if not os.path.isfile(PROBE):
        print(f"找不到 {PROBE}\n"
              f"先编:cd kernel-rs && cargo build --release "
              f"(cargo 可能不在 PATH:export PATH=\"$HOME/.cargo/bin:$PATH\")",
              file=sys.stderr)
        return 2

    work = tempfile.mkdtemp(prefix="perf_bill_")
    out = {}
    try:
        for name, path in LOADS.items():
            if args.only and args.only != name:
                continue
            res = run_load(name, path, args.steps, args.repeats, args.rounds, work)
            if res:
                out[name] = res
                print_bill(res)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if args.out:
        with open(args.out, "w") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        print(f"\n已写 {args.out}")

    print("\n★ 纪律:Δ 必须在**两个独立会话**里复现才算数;跨机器绝对值不可比。")
    print("★ 本脚本只读仓库、只往 /tmp 写。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
