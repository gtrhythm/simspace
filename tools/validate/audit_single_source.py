#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**单一真源审计** —— 列出「同一个事实被写在几个地方」+ 哪些地方**对不上**。

★ **为什么需要(2026-12-22)**:用户的核心诉求是「**所有渲染 / CAD / 动画等展示,
  都是我们的同一个模型映射到的结果**」⇒ ⇒ 要达成它,先得知道现在**哪些事实不唯一**
  ⇒ ⇒ 本脚本把每个事实的**来源清单**与**一致性判定**逐条打出来(机器读,防漂)。

★ **审哪些事实**(每项都列出「来源」与「判定」):
  A 归属(identity)   : 件 → 成员 映射
  B 位置(position)   : 件 在世界里的位置
  C 尺寸(size)       : 件 有多大
  D 形状(shape)      : 件 的几何从哪来(几个独立来源?)
  E 颜色(color)      : 件 是什么颜色
  F 时间/运动(motion): 跑哪些时刻 / 哪些件在动
  G 相机(camera)     : 从哪看

用法:
  python3 tools/validate/audit_single_source.py [--app <app>] [--json <报告>]
退出码: 0 = 审计完成(**不一致只是登记,不由本脚本判红**;判红交给专门的门禁)
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import json
import math

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def audit_app(app):
    out = {"app": app}
    base = os.path.join(ROOT, "apps", app)
    _sp, _st = space_file_for(ROOT, app)
    space = load(_sp) or {} if _sp else {}
    vm = load(os.path.join(base, "catalog", "visual-map.json")) or {}
    pm = load(os.path.join(base, "catalog", "part_members.json")) or {}
    csg = load(os.path.join(ROOT, "artifacts", app, "csg-tree.json")) or {}
    motions = load(os.path.join(base, "run", "out", "dynamic-cad", "motion",
                                "motion-manifest.json")) or {}
    members = {m.get("id"): m for m in (space.get("members") or [])}
    parts = vm.get("parts") or []
    vparts = {p.get("part_id"): p for p in parts}

    # ---- A 归属:三处各写一遍 ----
    pm_rows = (pm if isinstance(pm, list)
               else (pm.get("assignments") or pm.get("parts") or pm.get("rows") or []))
    pm_map = {r.get("part_id"): r.get("member_id") for r in pm_rows}
    pm_confirmed = sum(1 for r in pm_rows if r.get("confirmed") is True)
    a = {
        "sources": {
            "归属表 part_members.json": len(pm_rows),
            "视觉映射表 visual-map.parts[].member_id": sum(1 for p in parts if p.get("member_id")),
            "资产树 csg-tree.members[]": len(csg.get("members") or []),
            "空间定义 members[]": len(members),
        },
        "pm_confirmed": pm_confirmed,
        "pm_counts": pm.get("counts") if isinstance(pm, dict) else None,
        "in_pm_not_in_vm": sorted(set(pm_map) - set(vparts)),
        "in_vm_not_in_pm": len(set(vparts) - set(pm_map)),
        "pm_vs_vm_disagree": sorted(k for k in set(pm_map) & set(vparts)
                                    if pm_map[k] and vparts[k].get("member_id")
                                    and pm_map[k] != vparts[k].get("member_id")),
        "vm_member_not_in_space": sorted({p.get("member_id") for p in parts
                                          if p.get("member_id") and p.get("member_id") not in members}),
    }
    out["A_identity"] = a

    # ---- B 位置:visual-map offset vs 空间成员 pose vs csg-tree placement ----
    b_rows = []
    for pid, p in sorted(vparts.items()):
        mid = p.get("member_id")
        if not mid:
            continue
        off = p.get("offset") or [0, 0, 0]
        m = members.get(mid) or {}
        pose = (m.get("pose") or {}).get("position") or [0, 0, 0]
        # 成员级声明尺寸(空间里)与 visual-map 的 size
        gx = ((m.get("attrs") or {}).get("geom_size_x") or {}).get("value")
        gy = ((m.get("attrs") or {}).get("geom_size_y") or {}).get("value")
        gz = ((m.get("attrs") or {}).get("geom_size_z") or {}).get("value")
        sz = p.get("size") or [0, 0, 0]
        size_conflict = []
        for i, (gv, sv, nm) in enumerate([(gx, sz[0], "x"), (gy, sz[1], "y"), (gz, sz[2], "z")]):
            if gv is not None and sv and abs(float(gv) - float(sv)) > 1e-9:
                size_conflict.append(f"{nm}: 空间成员 {gv} vs visual-map {sv}")
        if any(abs(float(pose[i]) - float(off[i])) > 1e-9 for i in range(3)):
            b_rows.append({"part": pid, "member": mid,
                           "visual_offset": off, "member_pose": pose,
                           "kind": "位置两处不同"})
        if size_conflict:
            b_rows.append({"part": pid, "member": mid,
                           "size_conflicts": size_conflict,
                           "kind": "尺寸两处不同(成员包络 vs 零件)"})
    out["B_position_size"] = {"conflicts": len(b_rows), "rows": b_rows[:40]}

    # ---- C 尺寸:visual-map size vs 网格资产包围盒(真几何) ----
    c_rows = []
    for pid, p in sorted(vparts.items()):
        f = os.path.join(base, "assets", "meshes", "%s.mesh.json" % pid)
        if not os.path.exists(f):
            continue
        mesh = load(f) or {}
        vs = mesh.get("vertices") or []
        if not vs:
            continue
        if vs and isinstance(vs[0], (list, tuple)):     # 嵌套 [[x,y,z],…]
            xs = [v[0] for v in vs]; ys = [v[1] for v in vs]; zs = [v[2] for v in vs]
        else:                                           # 扁平 [x,y,z,…]
            xs, ys, zs = vs[0::3], vs[1::3], vs[2::3]
        bb = [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)]
        sz = p.get("size") or [0, 0, 0]
        if all(sz) and any(abs(float(sz[i]) - bb[i]) > 1e-6 for i in range(3)):
            c_rows.append({"part": pid, "visual_size": [round(x, 5) for x in sz],
                           "mesh_bbox": [round(x, 5) for x in bb],
                           "diff": [round(sz[i] - bb[i], 5) for i in range(3)]})
    out["C_size_vs_mesh"] = {"conflicts": len(c_rows), "rows": c_rows[:30]}

    # ---- D 形状:每个件的形状有几个独立来源 ----
    d = {"网格资产 assets/meshes/<part>.mesh.json": len(
        [f for f in os.listdir(os.path.join(base, "assets", "meshes"))
         if f.endswith(".mesh.json")]) if os.path.isdir(os.path.join(base, "assets", "meshes")) else 0,
        "资产树 csg-tree(几何算子)": len(csg.get("members") or []),
        "面片档 STL(artifacts/<app>/mesh)": len(
            [f for f in os.listdir(os.path.join(ROOT, "artifacts", app, "mesh"))
             if f.endswith(".stl")]) if os.path.isdir(os.path.join(ROOT, "artifacts", app, "mesh")) else 0,
        "精确档 STEP(OCCT 从算子重建)": 1 if os.path.exists(
            os.path.join(ROOT, "artifacts", app, "assembly-exact.step")) else 0,
        "平面档 STEP(Rust 发射器写面片)": 1 if os.path.exists(
            os.path.join(ROOT, "artifacts", app, "assembly.step")) else 0,
        "动态 CAD GLB(网格+位姿另生成)": 1 if os.path.exists(
            os.path.join(base, "run", "out", "dynamic-cad", "animation.glb")) else 0,
    }
    out["D_shape_sources"] = d

    # ---- E 颜色 ----
    mat_dir = os.path.join(base, "materials")
    lights = vm.get("lights") or {}
    e = {"visual-map.parts[].color": sum(1 for p in parts if p.get("color")),
         "材质 DSL 目录": len(os.listdir(mat_dir)) if os.path.isdir(mat_dir) else 0,
         "视觉映射表 lights 段": len(lights) if isinstance(lights, dict) else (len(lights) if isinstance(lights, list) else 0)}
    out["E_color"] = e

    # ---- F 时间/运动 ----
    sr = (space.get("settings") or {}).get("step_requests") or []
    dyn = vm.get("dynamics") or {}
    out["F_motion"] = {
        "空间 step_requests": [{"from": s.get("from"), "to": s.get("to"),
                                "max_step": s.get("max_step")} for s in sr],
        "视觉映射表 dynamics 条目": len(dyn if isinstance(dyn, list) else dyn.get("parts") or []),
        "动态 CAD 位姿清单 poses": len(motions.get("poses") or []),
        "逐姿态 STEP 文件": len([f for f in os.listdir(
            os.path.join(base, "run", "out", "dynamic-cad", "motion"))
            if f.endswith(".step")]) if os.path.isdir(
            os.path.join(base, "run", "out", "dynamic-cad", "motion")) else 0,
    }

    # ---- G 相机 ----
    shots = load(os.path.join(base, "catalog", "shots.json")) or {}
    out["G_camera"] = {
        "机位表 shots.json 机位数": len(shots.get("shots") or {}),
        "空间里的相机成员": sorted(m["id"] for m in (space.get("members") or [])
                                    if "camera" in m["id"] or "cam" in m["id"]),
        "视觉映射表 members 段里的相机": [m.get("member_id") for m in (vm.get("members") or [])
                                          if "camera" in str(m.get("member_id"))],
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 单一真源审计(列出每个事实被写在几个地方 + 哪些对不上)==")
    results = []
    for app in apps:
        r = audit_app(app)
        results.append(r)
        print(f"\n--- {app}")
        a = r["A_identity"]
        print("  A 归属:来源 " + " · ".join("%s=%d" % (k, v) for k, v in a["sources"].items()))
        print(f"     归属表 {sum(a['sources'].values()) and ''}条数/已确认 {a['pm_confirmed']}"
              f" · 归属表有而 visual-map 无 {len(a['in_pm_not_in_vm'])}"
              f" · visual-map 有而归属表无 {a['in_vm_not_in_pm']}"
              f" · 两处归属不一致 {len(a['pm_vs_vm_disagree'])}"
              f" · visual-map 引用了空间里没有的成员 {len(a['vm_member_not_in_space'])}")
        b = r["B_position_size"]
        print(f"  B 位置/尺寸:visual-map ↔ 空间成员 两处不同的条目 {b['conflicts']} 条")
        c = r["C_size_vs_mesh"]
        print(f"  C 尺寸 ↔ 网格资产包围盒:不一致 {c['conflicts']} 条")
        print("  D 形状的独立来源: " + " · ".join("%s=%d" % (k, v) for k, v in r["D_shape_sources"].items()))
        print("  E 颜色来源: " + " · ".join("%s=%d" % (k, v) for k, v in r["E_color"].items()))
        f = r["F_motion"]
        print("  F 运动: 空间 step_requests=%d · visual-map dynamics=%d · 位姿清单=%d · 逐姿态 STEP=%d"
              % (len(f["空间 step_requests"]), f["视觉映射表 dynamics 条目"],
                 f["动态 CAD 位姿清单 poses"], f["逐姿态 STEP 文件"]))
        g = r["G_camera"]
        print("  G 相机: 机位表=%d · 空间相机成员=%s · visual-map 相机条目=%s"
              % (g["机位表 shots.json 机位数"], g["空间里的相机成员"], g["视觉映射表 members 段里的相机"]))
    if args.json:
        p = os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-single-source-audit/1.0", "apps": results},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("\n报告:%s" % args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
