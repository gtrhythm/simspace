#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""挂接树作者（真源 authoring）—— 为缺挂接树的应用**按工程拓扑**补出父子关系。

> 依据：挂接树 = 装配的**结构真源**（谁装在谁上面）。父件一动，子件跟随。
> 口径：**offset = 子件世界位姿 − 父件世界位姿**（米），frame="base"（父件基座系）。
> ⇒ 累计出来的世界位姿**必须与既有视觉布局一致**（本脚本自检，偏差 > 0.1mm 即失败）。

工程拓扑（本脚本显式声明，不猜）：
  laser-engraver(龙门激光): bench(根) → frame → {axis_x, axis_y, axis_z, axis_a} → head(装在 Z 轴上)
                             frame → {camera, projector, cal_target} ; bench → workpiece
  lab-thermal(机架实验台):  rack_01(根) → 其余设备/传感器/相机

用法: python3 tools/authoring/attach_trees.py --app laser-engraver [--space <file>] [--check]
      --check 只验证不写。
"""
import argparse
import json
import os
import sys

ROOT = "/opt/simspace"

# 工程拓扑：子 → 父（None = 根）
TOPOLOGY = {
    "laser-engraver": {
        "bench": None,
        "frame": "bench",
        "axis_x": "frame",
        "axis_y": "frame",
        "axis_z": "frame",
        "axis_a": "frame",
        "head": "axis_z",
        "camera": "frame",
        "projector": "frame",
        "cal_target": "frame",
        "workpiece": "bench",
    },
    "lab-thermal": {
        "rack_01": None,
        "power_01": "rack_01",
        "fan_01": "rack_01",
        "exhaust_fan_01": "rack_01",
        "heater_01": "rack_01",
        "chiller_01": "rack_01",
        "dev_01": "rack_01",
        "dev_02": "rack_01",
        "dev_03": "rack_01",
        "dev_04": "rack_01",
        "sensor_01": "dev_01",
        "sensor_02": "dev_02",
        "sensor_03": "dev_03",
        "sensor_04": "dev_04",
        "camera": "rack_01",
    },
}


def world_positions(app):
    """成员的视觉布局世界位姿(米)——来自 visual-map(视觉层与装配层同口径)。"""
    vm = json.load(open(os.path.join(ROOT, "apps", app, "catalog", "visual-map.json"), encoding="utf-8"))
    pos = {}
    for p in vm.get("parts", []):
        mid = p.get("member_id")
        off = p.get("offset") or [0, 0, 0]
        if mid and mid not in pos:
            pos[mid] = [float(x) for x in off]
    return pos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--space")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    app = args.app
    space_path = args.space or os.path.join(ROOT, "apps", app, "space", f"{app}.json")
    if not os.path.exists(space_path):
        cand = [p for p in os.listdir(os.path.join(ROOT, "apps", app, "space")) if p.endswith(".json")]
        space_path = os.path.join(ROOT, "apps", app, "space", cand[0])
    topo = TOPOLOGY.get(app)
    if not topo:
        print(f"attach_trees: {app} 无工程拓扑声明(不猜) ⇒ 退出")
        return 2

    space = json.load(open(space_path, encoding="utf-8"))
    pos = world_positions(app)
    members = {m["id"]: m for m in space.get("members", [])}

    # ---- 算每个成员的父与 offset（子世界 − 父世界）----
    plan = {}
    for mid, parent in topo.items():
        if mid not in members:
            print(f"attach_trees: {app} 成员 {mid} 不在空间里 ⇒ 拓扑声明过期")
            return 2
        if parent is None:
            plan[mid] = None
            continue
        if mid not in pos or parent not in pos:
            print(f"attach_trees: {app} {mid}/{parent} 缺视觉位姿 ⇒ 无法算 offset")
            return 2
        off = [round(pos[mid][i] - pos[parent][i], 6) for i in range(3)]
        plan[mid] = (parent, off)

    # ---- 自检:累计世界位姿必须回到视觉布局(偏差 ≤ 0.1mm)----
    def world_of(mid, depth=0):
        p = plan.get(mid)
        if p is None:
            # 根件的世界位姿 = 它的视觉布局位置(整台机器放在哪)
            return list(pos.get(mid, [0.0, 0.0, 0.0]))
        parent, off = p
        w = world_of(parent, depth + 1)
        return [w[i] + off[i] for i in range(3)]

    bad = []
    for mid, p in plan.items():
        if p is None:
            continue
        w = world_of(mid)
        for i in range(3):
            if abs(w[i] - pos[mid][i]) > 0.0001:
                bad.append(f"{mid}: 累计世界位姿 {w} ≠ 视觉布局 {pos[mid]}")
                break

    # ---- 写入空间(真源)----
    if not args.check:
        for mid, p in plan.items():
            if p is None:
                continue
            parent, off = p
            members[mid]["attrs"]["geometry.placement"] = {
                "dim": None,
                "value": {"parent": parent, "frame": "base", "offset": off},
                "source": {"id": f"{app}.attach-tree-v1", "version": "1.0"},
            }
        # ★ 保持原文件缩进风格(避免整文件重排 ⇒ diff 只剩新增字段)
        raw = open(space_path, encoding="utf-8").read()
        indent = 1
        for line in raw.split("\n")[1:6]:
            if line.strip():
                indent = len(line) - len(line.lstrip(" "))
                break
        with open(space_path, "w", encoding="utf-8") as fh:
            json.dump(space, fh, ensure_ascii=False, indent=indent)
            fh.write("\n")

    n = sum(1 for v in plan.values() if v is not None)
    print(
        f"attach_trees: {app} · 成员 {len(plan)} · 挂接 {n} · 根 "
        f"{[k for k, v in plan.items() if v is None]}"
        + (f" · 对账偏差 {len(bad)}" + (f": {bad[:3]}" if bad else "") if bad else " · 对账通过")
        + ("（--check，未写）" if args.check else " · 已写入空间定义")
    )
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
