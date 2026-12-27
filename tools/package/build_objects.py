#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**对象生成器** —— 把「零件」提升为**一等对象**,并**从真几何派生**它的描述。

★ **为什么需要(2026-12-23)**:用户诉求「**主 session 指定唯一的一个对象** ⇒ CAD/渲染/
  设计图/2D/各格式/拼接/装配/说明书**全部从它导出**」⇒ ⇒ 前提是**「对象」得先存在**。
  ⇒ 而 ADR-0065/0066 实测:「件」的身份/位置/尺寸**分散在三个文件各写一遍**
  ⇒ ⇒ 本脚本**生成**一份对象描述 ⇒ **手写只保留颜色与语义**。

★ **生成什么(每台一份 `artifacts/<app>/objects.json`)**:
  一个对象 = **一个零件(part)**:
    · `object_id`   : part_id(= 规范几何资产的 stem ⇒ 身份**自洽**)
    · `member_id`   : 归属(来自 visual-map;**当前唯一的手写来源** ⇒ 已登记)
    · `geometry`    : **规范几何基准**路径 `assets/meshes/<part_id>.mesh.json`
                       ⇒ ★ 形状的唯一真源(ADR-0066 决策 1)
    · `world_position_m` : **与渲染器同口径**(`obs.rs:2166-2175`):
                       `world = 空间成员 pose.position + visual-map 的零件 offset`
    · `size_m`      : **从网格包围盒算**(★ 不读手写的 size —— telehand/lab 根本没有手写 size)
    · `color`       : visual-map 的颜色(手写来源)
    · `provenance`  : 每个字段的**出处**(机器可追 ⇒ 单一真源清单可对账)

★ **纪律**:
  · **不新增系统概念**:这是**系统外**的对象清单(与 ADR-0065 决策 1「先在系统外做生成器」一致)
  · 本脚本**只读**既有资产 + **只写** `artifacts/<app>/objects.json`
  · 位置口径**必须与渲染器一致** ⇒ 否则「同一对象不同表示」又漂了

用法: python3 tools/package/build_objects.py [--app <app>] [--check]
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import hashlib
import json

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def mesh_bbox(path):
    """规范网格的包围盒与计数(★ 形状真值 ⇒ 尺寸的唯一来源)。"""
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    vs = d.get("vertices") or []
    if not vs:
        return None
    xs = [v[0] for v in vs]
    ys = [v[1] for v in vs]
    zs = [v[2] for v in vs]
    return {"size_m": [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)],
            "center_m": [(max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, (max(zs) + min(zs)) / 2],
            "vertices": len(vs), "triangles": len(d.get("triangles") or [])}


def build(app):
    base = os.path.join(ROOT, "apps", app)
    _sp, _st = space_file_for(ROOT, app)
    if _sp is None:
        raise SystemExit("没有 %s 的空间定义文件(清单 space_file 段未登记 / 磁盘上没有)" % app)
    space = json.load(open(_sp, encoding="utf-8"))
    vm = json.load(open(os.path.join(base, "catalog", "visual-map.json"), encoding="utf-8"))
    pose = {m.get("id"): ((m.get("pose") or {}).get("position") or [0.0, 0.0, 0.0])
            for m in (space.get("members") or [])}
    objs = []
    skipped = []
    for p in (vm.get("parts") or []):
        pid = p.get("part_id")
        if not pid:
            continue
        mesh_rel = f"assets/meshes/{pid}.mesh.json"
        mesh_abs = os.path.join(base, mesh_rel)
        if not os.path.exists(mesh_abs):
            skipped.append({"part_id": pid, "reason": "缺规范几何资产"})
            continue
        bb = mesh_bbox(mesh_abs)
        if bb is None:
            skipped.append({"part_id": pid, "reason": "网格无顶点"})
            continue
        mid = p.get("member_id")
        mp = pose.get(mid) or [0.0, 0.0, 0.0]
        off = p.get("offset") or [0.0, 0.0, 0.0]
        world = [mp[i] + off[i] for i in range(3)]
        # ★★ **anchor 口径(2026-12-24 修正)**:渲染器 `obs.rs::resolve_parts` 的最后一步是
        #   「按 anchor 定中心」—— `anchor == "base"` 表示 offset 是**底面**位置,
        #   渲染器会把 z 抬 `size[2]/2` 变成**中心**。
        #   ⇒ 对象层原先只做 `mp + off` ⇒ **base 件的位置比渲染器低 size[2]/2**
        #     (coffee 10/30 · telehand 18/83 · lab 15/15 · laser 19/23 件受影响)
        #   ⇒ ⇒ 照抄渲染器口径(逐位一致)⇒ 位置唯一真源收敛到对象层。
        anchor = p.get("anchor", "center")
        if anchor == "base":
            world[2] += bb["size_m"][2] / 2.0
        objs.append({
            "object_id": pid,
            "member_id": mid,
            "geometry": mesh_rel,
            "geometry_sha256": sha256(mesh_abs),
            "world_position_m": world,
            "size_m": bb["size_m"],
            "local_center_m": bb["center_m"],
            "color": p.get("color"),
            "role": p.get("role"),
            "provenance": {
                "geometry": "assets/meshes/<part_id>.mesh.json(规范几何基准 · 唯一形状真源)",
                "geometry_sha256": "该资产文件的字节哈希(资产换了 ⇒ 门禁红 ⇒ 不许悄悄换几何)",
                "size_m": "从规范网格包围盒算(★ 不读手写 size)",
                "world_position_m": "空间成员 pose.position + visual-map parts[].offset"
                                     " + (anchor=='base' 时 size_m[2]/2 的 z 抬升)"
                                     " ⇒ ★ 与渲染器 obs.rs::resolve_parts 同口径",
                "color": "visual-map parts[].color",
                "member_id": "visual-map parts[].member_id(★ 当前唯一手写来源 · 已登记)",
                "generated_by": "tools/package/build_objects.py",
            },
            "mesh_stats": {"vertices": bb["vertices"], "triangles": bb["triangles"]},
        })
    return {"schema": "simspace-objects/1.0", "app": app,
            "note": "★ 由 tools/package/build_objects.py **生成** ⇒ 手写只保留颜色与语义;"
                    "形状的唯一真源 = 规范几何基准;位置与渲染器同口径",
            "objects": objs, "skipped": skipped}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    ap.add_argument("--check", action="store_true", help="只比��不写")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 对象生成器(零件 → 一等对象描述)==")
    for app in apps:
        data = build(app)
        # ★ **对象清单是新的真源层文件** ⇒ ⇒ 必须进版本控制 ⇒ ⇒ 放**真源目录**
        #   `apps/<app>/catalog/`(与 visual-map.json 并列)⇒ ⇒ 不放 artifacts/(被 gitignore)
        out = os.path.join(ROOT, "apps", app, "catalog", "objects.json")
        if not args.check:
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=1, sort_keys=True)
                fh.write("\n")
        tris = sum(o["mesh_stats"]["triangles"] for o in data["objects"])
        print(f"  {app:24s} 对象 {len(data['objects']):3d} 个 · 三角面合计 {tris:7d} · 跳过 {len(data['skipped'])}"
              f" ⇒ {os.path.relpath(out, ROOT)}")
        for sk in data["skipped"][:4]:
            print(f"      跳过 {sk['part_id']}: {sk['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
