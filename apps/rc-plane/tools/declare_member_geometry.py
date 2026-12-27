#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""declare_member_geometry.py —— 给 rc-plane 空间成员声明几何通道(E2;照 flap 同名工具体例)。

注入三样(Lead 2026-12-28 配方,mesh-export 与内核都吃这套;coffee `drive` 成员是现成先例):
    geom_size_x/y/z (dim="m", source=rc_plane.geometry_channel)
    geometry.mapping = "asset-mesh"
    geometry.asset_mesh = "assets/meshes/<member>.mesh.json"
★ geom_size 口径 = **真几何包围盒**(mesh bbox,逐件从 .mesh.json 现算)——
  与网格/渲染一致,理由写进 source.note;四台/小车同体例。
★ 只对「有 pose 且 assets/meshes/<id>.mesh.json 存在」的成员注入。
★ 目标文件 = run/out/*.request.json(装配产物,勿手改;assemble_request --check 会重组装对账)。
"""
import json, glob, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SRC = os.environ.get("RC_PLANE_SRC", "/simspace-root/projects/simspace-apps/rc-plane")
MESH_DIR = os.path.join(APP, "assets", "meshes")


# ★ 成员 → 零件网格映射:E1 期间成员名 = 装配件名(带 _01 后缀/复合件),1:1 对上的先给;
#   复合件(fuse_01 = 6 张机身板)与外购件(motor/servo/shaft)⇒ 无网格 = 如实不声明(gaps 登记)。
MEMBER_MESH = {
    "prop_01": "prop_01",
    "wing_l_01": "wing_l",
    "wing_r_01": "wing_r",
    "elev_l_01": "elev_l",
    "elev_r_01": "elev_r",
    "rud_01": "rud_01",
}


def geom_bbox(member_id):
    mid = MEMBER_MESH.get(member_id)
    p = os.path.join(MESH_DIR, (mid or member_id) + ".mesh.json")
    if not os.path.exists(p):
        return None
    m = json.load(open(p, encoding="utf-8"))
    xs = [v[0] for v in m["vertices"]]; ys = [v[1] for v in m["vertices"]]; zs = [v[2] for v in m["vertices"]]
    return (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))


def inject(doc):
    n = 0
    for m in doc.get("definition", doc).get("members", []):
        bbox = geom_bbox(m["id"])
        if not (m.get("pose") and bbox):
            continue
        attrs = m.setdefault("attrs", {})
        attrs["geometry.mapping"] = {
            "dim": None, "value": "asset-mesh",
            "source": {"id": "rc_plane.geometry_channel", "version": "1.0",
                       "note": "渲染/导出层几何通道(E2;kernel 物理不读)"},
        }
        attrs["geometry.asset_mesh"] = {
            "dim": None, "value": "assets/meshes/%s.mesh.json" % m["id"],
            "source": {"id": "apps/rc-plane/assets/meshes(源树 design/parts.json 2.5D 真源)",
                       "version": "1.0"},
        }
        for axis, size in zip(("x", "y", "z"), bbox):
            attrs["geom_size_" + axis] = {
                "dim": "m", "value": round(size, 9),
                "source": {"id": "rc_plane.geometry_channel", "version": "1.0",
                           "note": "真几何包围盒(mesh bbox;与网格/渲染一致;coffee drive 先例体例)"},
            }
        n += 1
    return n


def main():
    check = "--check" in sys.argv
    total = 0
    bad = 0
    for path in sorted(glob.glob(os.path.join(APP, "run", "out", "*.request.json"))):
        doc = json.load(open(path, encoding="utf-8"))
        n = inject(doc)
        total += n
        text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
        if check:
            old = open(path, encoding="utf-8").read()
            if old != text:
                print("✗", os.path.basename(path)); bad += 1
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
    if check:
        print("✓ 全部带几何声明(成员 %d 个;漂移文件 %d)" % (total, bad))
        return 1 if bad else 0
    print("injected geometry into %d members across 15 requests" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
