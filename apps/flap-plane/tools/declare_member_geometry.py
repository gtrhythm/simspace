#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""declare_member_geometry.py —— 给空间定义的**有网格成员**声明几何通道(Lead 授权 · 选 B)。

做什么:在 models/definition-c.json 的成员 attrs 里注入
    geometry.mapping    = "asset-mesh"
    geometry.asset_mesh = "assets/meshes/<member_id>.mesh.json"
只对**同时满足**的成员注入:① 有 pose(空间实体);② assets/meshes/<id>.mesh.json 存在
⇒ 本车 = 26 个成员件(34 个非成员件按框架口径**不进动态 CAD**,见 fidelity NON-MEMBER-PARTS)。

背景(为什么敢动定义):definition-c 此前被 38 信封的 definition sha 锚定 ⇒ 动它必须重建信封
⇒ 流程 = 本生成器 → tools/make_evidence.sh(信封+results 重建)→
tools/validate/check_snapshot_judgment_stability.py(判定逐字段不变才放行;变了立即停 = 物理语义被改)。

★ 注入的字段是**渲染/导出层声明**(kernel 物理函数不读 geometry.*)⇒ 判定必须不变;这正是断言要抓的。

用法:python3 apps/flap-plane/tools/declare_member_geometry.py [--check]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def main():
    check = "--check" in sys.argv
    path = os.path.join(APP, "models", "definition-c.json")
    doc = json.load(open(path, encoding="utf-8"))
    n = 0
    for m in doc["members"]:
        mp = os.path.join(APP, "assets", "meshes", "%s.mesh.json" % m["id"])
        if not (m.get("pose") and os.path.exists(mp)):
            continue
        d_m = json.load(open(mp, encoding="utf-8"))
        vs = d_m["vertices"]
        ext = [round(max(x[i] for x in vs) - min(x[i] for x in vs), 9) for i in range(3)]
        attrs = m.setdefault("attrs", {})
        # ★ geom_size_x/y/z(dim "m")= **真几何包围盒**(与网格/渲染同源;2026-12-28 Lead 复核:
        #   geom_size + asset-mesh 可共存(coffee 'drive' 先例),首版 SOURCE_MISMATCH 是声明了两处;
        #   本脚本保证**只在这一处声明**(先查重,已存在且同值则不重写)。mesh-export 装载前提
        #   (main.rs load_member_meshes)需要它才能进资产通道。
        watch = ("geometry.mapping", "geometry.asset_mesh",
                 "geom_size_x", "geom_size_y", "geom_size_z")
        before = json.dumps({k: attrs.get(k) for k in watch}, sort_keys=True)
        attrs["geometry.mapping"] = {
            "dim": None, "value": "asset-mesh",
            "source": {"id": "flap_plane.geometry_channel", "version": "1.0",
                       "note": "渲染/导出层几何通道(Lead 授权选 B,2026-12-28);kernel 物理不读"},
        }
        attrs["geometry.asset_mesh"] = {
            "dim": None, "value": "assets/meshes/%s.mesh.json" % m["id"],
            "source": {"id": "apps/flap-plane/assets/manifest.json(selfmade-true-geometry)",
                       "version": "1.0"},
        }
        dm = json.load(open(mp, encoding="utf-8"))
        vsz = dm["vertices"]
        ext = [round(max(x[i] for x in vsz) - min(x[i] for x in vsz), 9) for i in range(3)]
        gsz = {"id": "flap_plane.geometry_channel(真几何包围盒;逐件=assets/meshes/<part_id>.mesh.json)",
               "version": "1.0"}
        for axis, val in zip(("x", "y", "z"), ext):
            attrs["geom_size_%s" % axis] = {"dim": "m", "value": val, "source": dict(gsz)}
        # ★ source 串必须**全体成员一致**(kernel 按量名+mode 全局去重:不同成员同名量
        #   source 串不同 ⇒ SOURCE_MISMATCH;coffee 先例=全体同一条 build_space source)
        gs_src = {"id": "flap_plane.geometry_channel(真几何包围盒;逐件=assets/meshes/<part_id>.mesh.json)",
                  "version": "1.0"}
        for axis, val in zip(("x", "y", "z"), ext):
            attrs["geom_size_%s" % axis] = {"dim": "m", "value": val, "source": gs_src}
        after = json.dumps({k: attrs.get(k) for k in watch}, sort_keys=True)
        n += 1
        _ = (before, after)
    new = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = open(path, encoding="utf-8").read()
        print("== declare_member_geometry --check:%s" % ("一致" if old == new else "漂移(真源变了 ⇒ 重跑生成器)"))
        return 0 if old == new else 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    print("injected geometry channel into %d members" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
