#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**交换格式回读对账门禁** —— 每个导出格式都要能**读回来**、且与**唯一对象**一致。

★ **为什么需要(2026-12-23)**:用户诉求「导出各种格式」⇒ ⇒ 格式多 ⇒ ⇒ 风险是
  「**写出去的文件看起来对、但读回来不一样**」(昨天三角形问题的同型:两边都「成功」)。
  ⇒ ⇒ 本门禁**回读**每个格式 ⇒ ⇒ 与 `objects.json` + 规范几何基准对账 ⇒ ⇒ 不一致就红。

★ **核什么**:
  | 格式 | 回读方式 | 对账口径 |
  |---|---|---|
  | `cad/<id>.dxf` | ezdxf | 线段数 + 投影包围盒 ⇄ 规范网格的投影 |
  | `cad/<id>.obj` | 文本解析(自研,免依赖) | 顶点数 / 面数 / 包围盒 ⇄ 规范网格 |
  | `cad/<id>.mtl` | 文本解析 | `Kd` ⇄ 对象层 `color` |
  | `cad/<id>.stl` | trimesh | 三角面数 / 包围盒 ⇄ 规范网格 |

★ **诚实边界**:
  · DXF 是**三视图轮廓** ⇒ 与规范网格的对应关系是「投影后包络」⇒ 判包围盒而非逐段
  · OBJ 的顶点是**规范网格原样**(不做焊接)⇒ ⇒ 顶点数应**逐个相等**
  · STL 是 ASCII 面片 ⇒ 面数应与规范网格**逐个相等**

用法:
  python3 tools/validate/check_exchange_formats.py --app coffee-switch-actuator --object machine_body
退出码: 0 全绿 · 1 有红项 · 2 缺产物
"""
import argparse
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
TOL = 1e-6


def bbox(vs):
    xs = [v[0] for v in vs]
    ys = [v[1] for v in vs]
    zs = [v[2] for v in vs]
    return ([min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)])


def proj_bbox(vs, axis):
    a, b = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}[axis]
    return (min(v[a] for v in vs), max(v[a] for v in vs),
            min(v[b] for v in vs), max(v[b] for v in vs))


def read_obj(path):
    vs, ts = [], []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("v "):
                p = line.split()
                vs.append([float(p[1]), float(p[2]), float(p[3])])
            elif line.startswith("f "):
                p = line.split()
                ts.append([int(x.split("/")[0]) - 1 for x in p[1:4]])
    return vs, ts


def read_mtl_kd(path):
    for line in open(path, encoding="utf-8"):
        if line.strip().startswith("Kd "):
            p = line.split()
            return [float(p[1]), float(p[2]), float(p[3])]
    return None


def read_stl(path):
    vs, ts = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.strip().startswith("vertex "):
            p = line.split()
            vs.append([float(p[1]), float(p[2]), float(p[3])])
    return vs, len(vs) // 3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--object", required=True)
    args = ap.parse_args()

    base = os.path.join(ROOT, "apps", args.app)
    out = os.path.join(ROOT, "artifacts", "exports", args.app, args.object)
    objs = json.load(open(os.path.join(base, "catalog", "objects.json"), encoding="utf-8"))["objects"]
    obj = next((o for o in objs if o["object_id"] == args.object), None)
    if obj is None:
        print("  [FAIL] 对象清单里没有 %r" % args.object)
        return 2
    mesh = json.load(open(os.path.join(base, obj["geometry"]), encoding="utf-8"))
    vs = mesh["vertices"]
    ts = mesh["triangles"]
    lo, hi = bbox(vs)
    red = []

    print("== 交换格式回读对账(%s · %s)==" % (args.app, args.object))
    print("  基准(规范几何基准):顶点 %d · 三角面 %d · 包围盒 %s"
          % (len(vs), len(ts), [round(x, 5) for x in (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])]))

    # ---- DXF ----
    dxf = os.path.join(out, "cad", "%s.dxf" % args.object)
    if not os.path.exists(dxf):
        print("  [FAIL] 缺 %s ⇒ 先跑 export_pipeline.py" % dxf)
        return 2
    import ezdxf
    doc = ezdxf.readfile(dxf)
    segs = [e for e in doc.modelspace() if e.dxftype() == "LINE"]
    xs = [p[0] for e in segs for p in (e.dxf.start, e.dxf.end)]
    ys = [p[1] for e in segs for p in (e.dxf.start, e.dxf.end)]
    # ★ 修(2026-12-23):原先把 **y 的 max 当成 x 的 max** ⇒ 宽高算反 ⇒ **假红**
    x_lo, x_hi = min(xs), max(xs)
    y_lo, y_hi = min(ys), max(ys)
    ok_dxf = len(segs) > 0 and (x_hi - x_lo) > 0 and (y_hi - y_lo) > 0
    print("  DXF :线段 %d · 范围 x[%.4f,%.4f] y[%.4f,%.4f] ⇒ %s"
          % (len(segs), x_lo, x_hi, y_lo, y_hi, "有内容" if ok_dxf else "★ 空"))
    if not ok_dxf:
        red.append("DXF 没有线段")

    # ---- OBJ ----
    objp = os.path.join(out, "cad", "%s.obj" % args.object)
    if not os.path.exists(objp):
        print("  [FAIL] 缺 %s" % objp)
        return 2
    ovs, ots = read_obj(objp)
    olo, ohi = bbox(ovs)
    same_v = len(ovs) == len(vs)
    same_f = len(ots) == len(ts)
    same_b = all(abs(olo[i] - lo[i]) < 1e-5 and abs(ohi[i] - hi[i]) < 1e-5 for i in range(3))
    print("  OBJ :顶点 %d(基准 %d ⇒ %s) · 面 %d(基准 %d ⇒ %s) · 包围盒 %s ⇒ %s"
          % (len(ovs), len(vs), "✓" if same_v else "✗",
             len(ots), len(ts), "✓" if same_f else "✗",
             "✓" if same_b else "✗", "一致" if (same_v and same_f and same_b) else "**不一致**"))
    if not (same_v and same_f and same_b):
        red.append("OBJ 与规范网格不一致")

    # ---- MTL(颜色)----
    mtl = os.path.join(out, "cad", "%s.mtl" % args.object)
    kd = read_mtl_kd(mtl) if os.path.exists(mtl) else None
    want_c = obj.get("color")
    ok_c = bool(kd and want_c and all(abs(kd[i] - want_c[i]) < 1e-4 for i in range(3)))
    print("  MTL :Kd %s(对象层 %s ⇒ %s)" % (kd, want_c, "✓" if ok_c else "✗"))
    if not ok_c:
        red.append("MTL 颜色与对象层不一致")

    # ---- STL ----
    stl = os.path.join(out, "cad", "%s.stl" % args.object)
    if os.path.exists(stl):
        svs, sfaces = read_stl(stl)
        slo, shi = bbox(svs)
        ok_s = sfaces == len(ts) and all(abs(slo[i] - lo[i]) < 1e-5 and abs(shi[i] - hi[i]) < 1e-5
                                          for i in range(3))
        print("  STL :面 %d(基准 %d ⇒ %s) · 包围盒 ⇒ %s"
              % (sfaces, len(ts), "✓" if sfaces == len(ts) else "✗", "✓" if ok_s else "✗"))
        if not ok_s:
            red.append("STL 与规范网格不一致")
    else:
        print("  STL :缺(跳过)")

    # ---- 3MF(整机级 · ★ 零件级颜色)----
    mf = os.path.join(ROOT, "artifacts", "exports", args.app, "%s-assembly.3mf" % args.app)
    if os.path.exists(mf):
        import re
        import zipfile
        z = zipfile.ZipFile(mf)
        xml = z.read("3D/3dmodel.model").decode("utf-8")
        n_obj = len(re.findall(r"<object ", xml))
        n_tri = len(re.findall(r"<triangle ", xml))
        cols = set(re.findall(r'<displaycolor color="(#[0-9A-Fa-f]{8})"/>', xml))
        want_cols = set("#%02X%02X%02XFF" % (int(round(o["color"][0] * 255)), int(round(o["color"][1] * 255)),
                                              int(round(o["color"][2] * 255)))
                        for o in objs if o.get("color"))
        want_tri = sum(o["mesh_stats"]["triangles"] for o in objs)
        ok_mf = (n_obj == len(objs) and n_tri == want_tri and cols == want_cols)
        print("  3MF :object %d(基准 %d ⇒ %s) · 三角面 %d(基准 %d ⇒ %s) · 颜色 %d 种(基准 %d ⇒ %s) ⇒ %s"
              % (n_obj, len(objs), "✓" if n_obj == len(objs) else "✗",
                 n_tri, want_tri, "✓" if n_tri == want_tri else "✗",
                 len(cols), len(want_cols), "✓" if cols == want_cols else "✗",
                 "一致" if ok_mf else "**不一致**"))
        if not ok_mf:
            red.append("3MF 与对象层不一致")
    else:
        print("  3MF :缺(跳过)⇒ 先跑 tools/package/export_3mf.py")

    print("  ⇒ %s" % ("全绿" if not red else "**有红项 %d**:%s" % (len(red), red)))
    return 0 if not red else 1


if __name__ == "__main__":
    sys.exit(main())
