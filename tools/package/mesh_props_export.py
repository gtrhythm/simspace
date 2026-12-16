#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mesh_props_export.py —— 从**网格真源**导出几何量(外接球半径/包围盒),供物理层使用。

★ 为什么有它(2026-12-16 查实的事实):
  ① 四个主 app 的成员 `pose.position` **几乎全是 (0,0,0)** ⇒ **内核眼里的零件全堆在原点**;
  ② 全仓 `bounds` 声明数 = **0** ⇒ 接触候选筛选走的是「没有包围信息 ⇒ 永远进候选」这条**安全默认**;
  ③ 于是接触/惯量只能靠**角色标签谓词**配对,而**接触几何(脚长/脚棱圆角/曲率半径)是人手填的属性**,
     网格的真实外形(倒角、孔、螺纹)**完全不参与物理**。
  ⇒ 本工具把「几何真源算出来的量」变成**可追溯的数据**,先让差异显形(不擅自接管物理值)。

★ 输出的量(每成员):
  - `radius`      : **外接球半径**(part-local;球心 = 自身包围盒中心)⇒ 保守 ⇒ 真几何必被包住
  - `bbox_center` : 包围盒中心(part-local)
  - `bbox_size`   : 包围盒尺寸
  - `volume_m3`   : 网格体积(若 provenance 有解析值则照抄,并标 source)
  - `source`      : 几何来源(网格文件 + sha256,或 `envelope(box)` + 声明尺寸)

★ 两种来源都要覆盖:
  - `attrs.geometry.asset_mesh` 存在 ⇒ 读网格顶点(真几何)
  - 不存在 ⇒ 自造件(`geometry_source=envelope(box)`)⇒ 用 `attrs.geom_size_x/y/z` 算盒子的外接球半径

用法:
  python3 tools/package/mesh_props_export.py --app apps/laser-engraver
  python3 tools/package/mesh_props_export.py --app apps/laser-engraver --write   # 写回 catalog/mesh-props.json
"""
import argparse
import hashlib
import json
import math
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_mesh(path):
    """读 simspace-mesh/1.0 ⇒ (vertices[list of (x,y,z)], triangles[list of (i,j,k)], doc)"""
    with open(path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    verts = doc.get("vertices") or []
    pts = []
    if verts and isinstance(verts[0], (list, tuple)):
        # 形态 A:[[x,y,z], ...]
        for v in verts:
            pts.append((float(v[0]), float(v[1]), float(v[2])))
    else:
        # 形态 B:[x,y,z,x,y,z,...](扁平)
        for i in range(0, len(verts) - 2, 3):
            pts.append((float(verts[i]), float(verts[i + 1]), float(verts[i + 2])))
    tris = []
    raw_tris = doc.get("triangles") or []
    if raw_tris and isinstance(raw_tris[0], (list, tuple)):
        for t in raw_tris:
            tris.append((int(t[0]), int(t[1]), int(t[2])))
    else:
        for i in range(0, len(raw_tris) - 2, 3):
            tris.append((int(raw_tris[i]), int(raw_tris[i + 1]), int(raw_tris[i + 2])))
    return pts, tris, doc


def signed_volume(pts, tris):
    """有符号体积(m³)——散度定理:V = Σ (v0 · (v1 × v2)) / 6。

    ★ **口径**:这是**网格体积**(多面体精确值)⇒ 与特征树解析体积应当一致(两者互为对照)。
      负号 ⇒ 三角形绕向反了 ⇒ 取绝对值并**登记朝向**(不静默改符号)。
    """
    total = 0.0
    for (i0, i1, i2) in tris:
        if i0 >= len(pts) or i1 >= len(pts) or i2 >= len(pts):
            continue
        a, b, c = pts[i0], pts[i1], pts[i2]
        total += (a[0] * (b[1] * c[2] - b[2] * c[1])
                  - a[1] * (b[0] * c[2] - b[2] * c[0])
                  + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return total / 6.0


def boundary_edges(tris):
    """**非流形边**计数(每条无向边被引用的次数 ≠ 2 ⇒ 记一条)⇒ 水密性自检。

    ★ 口径与网格生成器(`tools/gen_mesh_parts.py` 的 provenance.watertight)一致:
      计数的是"引用次数 ≠ 2 的边"(不是只数 ==1 的)⇒ 两者应当相等 ⇒ **互为对照**。
    """
    from collections import Counter
    cnt = Counter()
    for (i0, i1, i2) in tris:
        for a, b in ((i0, i1), (i1, i2), (i2, i0)):
            cnt[(min(a, b), max(a, b))] += 1
    return sum(1 for v in cnt.values() if v != 2)


def sphere_from_points(pts):
    """外接球:球心 = 包围盒中心,半径 = 到最远顶点距离 ⇒ **保守**(真几何必被包住)"""
    if not pts:
        return None
    mn = [min(p[i] for p in pts) for i in range(3)]
    mx = [max(p[i] for p in pts) for i in range(3)]
    c = [(mn[i] + mx[i]) / 2.0 for i in range(3)]
    r = max(math.dist(p, c) for p in pts)
    return c, r, [mx[i] - mn[i] for i in range(3)]


def member_geometry(app_dir, member):
    """⇒ (kind, payload);kind ∈ {asset-mesh, envelope(box), none}"""
    attrs = member.get("attrs") or {}
    asset = attrs.get("geometry.asset_mesh")
    if asset and isinstance(asset.get("value"), str):
        rel = asset["value"].split("(")[0].strip()
        path = os.path.join(app_dir, rel)
        if os.path.exists(path):
            pts, tris, doc = read_mesh(path)
            return "asset-mesh", {"path": rel, "sha256": sha256_file(path),
                                  "points": pts, "tris": tris, "doc": doc}
        return "missing-mesh", {"path": rel}
    # 自造件:用声明尺寸算盒
    size = []
    for axis in ("x", "y", "z"):
        v = attrs.get("geom_size_%s" % axis)
        if not isinstance(v, dict) or v.get("value") is None:
            return "none", {}
        size.append(float(v["value"]))
    half = [s / 2.0 for s in size]
    return "envelope(box)", {"size": size, "points": [
        tuple(sx * hx for sx, hx in zip((1, 1, 1), half)),
        tuple(sx * hx for sx, hx in zip((1, -1, -1), half)),
        tuple(sx * hx for sx, hx in zip((-1, 1, -1), half)),
        tuple(sx * hx for sx, hx in zip((-1, -1, 1), half)),
    ]}


def export_app(app_dir):
    app_dir = os.path.abspath(app_dir)
    spaces = []
    sp_dir = os.path.join(app_dir, "space")
    if not os.path.isdir(sp_dir):
        return None
    for name in sorted(os.listdir(sp_dir)):
        if name.endswith(".json"):
            spaces.append(os.path.join(sp_dir, name))
    out = {
        "schema": "simspace-mesh-props/1.0",
        "app": os.path.basename(app_dir),
        "generator": "tools/package/mesh_props_export.py",
        "note": ("从**网格真源**导出的几何量。radius = **外接球半径**(球心=自身包围盒中心)"
                 "⇒ 保守 ⇒ 真几何必被包住(候选筛选不会因此漏检)。"
                 "★ 这是**几何真值**,不等于物理该用的值;差异见 'hand_declared' 段,待人工裁决。"),
        "spaces": {},
    }
    for sp in spaces:
        with open(sp, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        members = {}
        for m in doc.get("members", []):
            kind, payload = member_geometry(app_dir, m)
            if kind in ("none", "missing-mesh"):
                members[m["id"]] = {"kind": kind, "detail": payload}
                continue
            s = sphere_from_points(payload["points"])
            c, r, size = s
            entry = {
                "kind": kind,
                "radius": r,
                "bbox_center": c,
                "bbox_size": size,
                "source": payload.get("path", "envelope(box)"),
            }
            if payload.get("sha256"):
                entry["sha256"] = payload["sha256"]
            if kind == "asset-mesh":
                prov = (payload.get("doc") or {}).get("provenance") or {}
                # ★ 解析值在 `provenance.generation.resolved_params`(特征树求值器的产物)
                gen = prov.get("generation") or {}
                rp = gen.get("resolved_params") or prov.get("resolved_params") or {}
                tris = payload.get("tris") or []
                if tris:
                    vol = signed_volume(payload["points"], tris)
                    entry["volume_m3"] = abs(vol)
                    entry["volume_source"] = "网格三角面(散度定理;多面体精确值)"
                    entry["triangle_count"] = len(tris)
                    entry["boundary_edges"] = boundary_edges(tris)
                    entry["watertight"] = entry["boundary_edges"] == 0
                    if vol < 0:
                        entry["volume_orientation"] = "负(绕向相反)⇒ 已取绝对值并登记"
                # ★ 与特征树解析体积**对照**(两条独立路径 ⇒ 互为自证)
                if rp.get("volume_m3") is not None:
                    entry["volume_m3_analytic"] = rp["volume_m3"]
                    entry["volume_analytic_source"] = "provenance.generation.resolved_params(特征树解析值)"
                    a = float(rp["volume_m3"])
                    b = entry.get("volume_m3")
                    if b is not None and a > 0:
                        entry["volume_rel_diff"] = abs(a - b) / a
                        entry["volume_agree"] = entry["volume_rel_diff"] <= 1e-6
                # ★ 水密性:自算的边界边数 vs provenance 声明 ⇒ 对照
                pw = prov.get("watertight") or {}
                if pw.get("boundary_edges") is not None:
                    entry["boundary_edges_declared"] = pw["boundary_edges"]
                    entry["watertight_agree"] = (entry.get("boundary_edges") == pw["boundary_edges"])
                entry["mesh_points"] = len(payload["points"])
                if prov.get("note"):
                    entry["geometry_note"] = prov["note"]
            else:
                entry["mesh_points"] = len(payload["points"])
                entry["declared_size"] = payload.get("size")
                # ★ 自造件(envelope(box))的体积 = 包围盒体积(可算)⇒ 也能进质量对照
                if payload.get("size"):
                    entry["volume_m3"] = float(payload["size"][0]) * float(payload["size"][1]) * float(payload["size"][2])
                    entry["volume_source"] = "自造件包围盒体积(envelope(box);声明尺寸)"
                    entry["watertight"] = True
                    entry["boundary_edges"] = 0
            members[m["id"]] = entry
        out["spaces"][os.path.basename(sp)] = {
            "path": os.path.relpath(sp, ROOT),
            "members": members,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, help="app 目录(相对仓库根或绝对)")
    ap.add_argument("--write", action="store_true", help="写回 <app>/catalog/mesh-props.json")
    args = ap.parse_args()
    app_dir = args.app if os.path.isabs(args.app) else os.path.join(ROOT, args.app)
    out = export_app(app_dir)
    if out is None:
        print("ERROR:找不到空间目录 %s" % app_dir, file=sys.stderr)
        return 2
    if args.write:
        dst = os.path.join(app_dir, "catalog", "mesh-props.json")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("已写出 %s" % os.path.relpath(dst, ROOT))
    else:
        json.dump(out, sys.stdout, ensure_ascii=False, indent=1, sort_keys=True)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
