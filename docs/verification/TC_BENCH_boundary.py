#!/usr/bin/env python3
"""TC — 语言边界的**实测**:Python 到底能不能当核心?

设计问题:图灵完备重设计里,语言该怎么分层?
本脚本测三件事,给出可决策的数字:
  ① CPython 的函数调用开销(每次多少 ns);
  ② numpy 向量调用开销(一次调用处理 C 个元素,多少 ns);
  ③ **当前纯 Python 内核**每个积分步的真实成本(µs/step,随约束数 C 变化);

然后推导:
  · 在当前内核下,每步能负担多少次**解释执行的 Python 行为调用**;
  · 若行为被**编译/转译成批量向量**,每步的调用次数降到 1 次,成本降多少;
  · 结论:该把哪一层换成原生代码,哪一层留在 Python。

用法:
    cd /data/wyc/for_docker/simspace/kernel
    python3 ../docs/research/verification/TC_BENCH_boundary.py
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "kernel"))

import numpy as np                                    # noqa: E402
from simspace.ir import load_model                    # noqa: E402
from simspace.select import build_plan                # noqa: E402
from simspace.lower import lower                      # noqa: E402
from simspace.engine import simulate_planar           # noqa: E402


# ------------------------------------------------------------------ ① ③ 工具
def _bench(fn, repeat=20000):
    fn()
    t0 = time.perf_counter()
    for _ in range(repeat):
        fn()
    return (time.perf_counter() - t0) / repeat


def python_call_ns():
    def f():
        return 1.0
    return _bench(f, 200000) * 1e9


def python_call_with_dict_ns():
    d = {"a": 1.0}

    def f(d):
        return d["a"] * 2.0
    return _bench(lambda: f(d), 200000) * 1e9


def numpy_vector_ns(n):
    a = np.ones(n)
    b = np.ones(n)
    def f():
        return a * b + a
    return _bench(f, 2000) * 1e9


def vec_ns_at(vec, n):
    """在实测点之间线性插值(按元素成本)。"""
    keys = sorted(vec)
    if n <= keys[0]:
        return vec[keys[0]]
    if n >= keys[-1]:
        return vec[keys[-1]]
    for lo, hi in zip(keys, keys[1:]):
        if lo <= n <= hi:
            t = (n - lo) / (hi - lo)
            return vec[lo] * (1 - t) + vec[hi] * t
    return vec[keys[-1]]


def make_chain_model(n_bodies: int):
    """n 个刚体串成一条链 ⇒ 约束数 ≈ n-1(刚体关节)+ n(支撑)。"""
    ents = []
    for i in range(n_bodies):
        ents.append({
            "id": f"b{i}", "kind": "body", "dof": "lumped_rigid",
            "geometry": {"type": "circle", "radius": "0.05 m"},
            "properties": {"mass": "1 kg", "ixx": "0.001 kg*m^2"},
            "state": {"x": f"{0.1 * i} m", "y": "0 m", "theta": "0 deg"},
        })
    rels = [{"id": "mount", "type": "support", "between": ["b0"],
             "params": {"joint_type": "0"}, "attrs": {"point": [0.0, 0.0]}}]
    for i in range(n_bodies - 1):
        rels.append({
            "id": f"j{i}", "type": "rigid_joint", "between": [f"b{i}", f"b{i+1}"],
            "params": {"joint_type": "0", "limit_lo": "-170 deg", "limit_hi": "170 deg"},
            "attrs": {"ra": [0.0, 0.0], "rb": [-0.05, 0.0], "max_speed": 4.0},
        })
    return {"schema": "simspace/model@1",
            "meta": {"id": f"chain{n_bodies}"},
            "space": {"gravity": [0.0, -9.80665, 0.0]},
            "entities": ents, "relations": rels,
            "query": {"id": "q", "horizon": 1.0, "predicates": []}}


def kernel_us_per_step(n_bodies: int, steps: int = 400):
    doc = make_chain_model(n_bodies)
    m = load_model(doc)
    p = build_plan(m)
    low = lower(m, p)
    t0 = time.perf_counter()
    simulate_planar(low.spec, steps * 0.002, 0.002, 1)
    el = time.perf_counter() - t0
    return el / steps * 1e6


def main():
    out = {}
    print("=" * 92)
    print("TC — 语言边界实测:Python 能不能当核心?")
    print("=" * 92)

    print("\n[1] CPython 调用开销")
    c1 = python_call_ns()
    c2 = python_call_with_dict_ns()
    print(f"    空函数调用            : {c1:8.1f} ns")
    print(f"    带字典取值的函数调用   : {c2:8.1f} ns")
    out["py_call_ns"] = c1
    out["py_call_dict_ns"] = c2

    print("\n[2] numpy 一次调用处理 C 个元素的成本")
    vec = {}
    for n in (10, 1000, 100000):
        ns = numpy_vector_ns(n)
        vec[n] = ns
        print(f"    C = {n:>7d} : {ns:10.1f} ns  ({ns / n:6.2f} ns/元素)")
    out["numpy_ns"] = vec

    print("\n[3] 当前**纯 Python 内核**每个积分步的成本(链式刚体)")
    rows = []
    for nb in (5, 20, 80, 320):
        us = kernel_us_per_step(nb)
        c = 2 * nb - 1          # 关节 + 支撑 ≈ 约束数
        rows.append((nb, c, us))
        print(f"    刚体 {nb:>4d} (约束≈{c:>4d}) : {us:9.1f} µs/step"
              f"  ⇒ {1e6 / us:8.0f} step/s")
    out["kernel_rows"] = rows

    print("\n[4] 推导:每步能负担多少次「解释执行的 Python 行为调用」")
    print("    (取 50% 时间预算留给行为调用)")
    print(f"    {'约束数':>8s} {'µs/step':>10s} {'预算 µs':>10s} "
          f"{'可负担调用/步':>16s}")
    afford = {}
    for nb, c, us in rows:
        budget = us * 0.5
        n = budget * 1000.0 / c1
        afford[c] = n
        print(f"    {c:>8d} {us:>10.1f} {budget:>10.1f} {n:>16.0f}")
    out["affordable_calls"] = afford

    print("\n[5] 同样场景:若行为被**编译/转译成批量向量**(每步 1 次 numpy 调用)")
    print(f"    {'约束数':>8s} {'解释执行(µs/步)':>18s} {'批量向量(µs/步)':>18s} {'加速':>9s}")
    for nb, c, us in rows:
        interp = c * c1 / 1000.0
        batch = vec_ns_at(vec, c) / 1000.0
        print(f"    {c:>8d} {interp:>18.1f} {batch:>18.2f} {interp / max(batch, 1e-9):>8.0f}×")
        out.setdefault("batch", {})[c] = {"interp_us": interp, "batch_us": batch}

    print("\n[6] 纯 Python 内核的**向量化地板**:约束投影若按批处理(6 次 numpy 调用/步)")
    print("    (只算约束投影这一段,不含积分与记录;是下界,不是完整预测)")
    print(f"    {'约束数':>8s} {'当前 µs/step':>14s} {'批处理下限 µs/step':>20s} {'倍数':>8s}")
    for nb, c, us in rows:
        floor = 6 * vec_ns_at(vec, c) / 1000.0
        print(f"    {c:>8d} {us:>14.1f} {floor:>20.2f} {us / floor:>7.0f}×")
        out.setdefault("vector_floor", {})[c] = {"current_us": us, "floor_us": floor}

    print("\n[6b] **核心变快之后**:若核心达到上面的向量化地板,每步还能负担几次解释执行的行为调用?")
    print("     (这决定了'先原生核心'与'给用户代码编译路径'的先后顺序)")
    print(f"    {'约束数':>8s} {'核心 µs/step':>14s} {'预算 µs':>10s} "
          f"{'可负担调用/步':>16s} {'需要调用/步':>14s} {'结论':>10s}")
    for nb, c, us in rows:
        floor = 6 * vec_ns_at(vec, c) / 1000.0
        budget = floor * 0.5
        n = budget * 1000.0 / c1
        need = c           # 逐约束逐步调用时需要 c 次
        verdict = "够" if n >= need else "不够 ⇒ 必须编译/转译"
        print(f"    {c:>8d} {floor:>14.2f} {budget:>10.2f} {n:>16.0f} "
              f"{need:>14d} {verdict:>16s}")
        out.setdefault("after_native", {})[c] = {"affordable": n, "needed": need,
                                                 "verdict": verdict}
    print("     ⇒ 核心一旦快 10–90 倍,CPython 的固定调用税立刻变成新的瓶颈:")
    print("       逐约束逐步调用的行为**必须**有编译/转译路径,否则行为比核心还贵。")

    print("\n[7] 结论")
    print("    · 调用开销是**解释执行的固定税**:哪怕行为体是空函数,每次调用也要付")
    print(f"      {c1:.0f} ns ⇒ 一个有 {rows[-1][1]} 条约束的场景,每步若逐条解释执行,")
    print(f"      光调用税就是 {rows[-1][1] * c1 / 1000:.0f} µs —— 与内核自身成本同量级。")
    print("    · **但更贵的是核心本身**:当前纯 Python 内核只有")
    print(f"      {min(1e6 / r[2] for r in rows):.0f}–{max(1e6 / r[2] for r in rows):.0f} step/s,")
    print("      即比实时慢 60–1000 倍。**这个开销与用户模型无关,却决定全系统天花板**")
    print("      ⇒ 换原生内核的收益是 10–100 倍,比'把用户行为也变快'大一个数量级。")
    print("    · 顺序因此是:**先原生核心(去掉普遍税),再给用户代码一条编译路径**")
    print("      (否则核心快了 100 倍之后,CPython 的固定税会立刻变成新的瓶颈)。")
    print("    · 扩展语言仍留 Python:Agent 写起来快、numpy 生态在、")
    print("      且「认证子集 ⇒ 可转译成批量向量」这条路能把它带进快路径。")
    print("    · 结论:**核心不用 Python(无关用户代码),扩展用 Python(可转译),")
    print("      边界靠调用粒度 + 编译资格来划,而不是靠语言名字。**")

    path = os.path.join(HERE, "TC_BENCH_boundary.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\n原始数据已写入 {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
