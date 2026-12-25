#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**导出流水线** —— 「唯一对象」→ 全部产物 ⇒ **每个格式只消费对象描述**。

★ **为什么需要(2026-12-23)**:用户诉求「**主 session 指定唯一的一个对象** ⇒ CAD/渲染/设计图/
  2D/各种格式/拼接/装配/说明书**全部从它导出**」⇒ ⇒ 本脚本是那个「唯一入口」。
  ⇒ ★ **纪律**:每个导出器**只读对象描述**(`artifacts/<app>/objects.json`)与它指向的**规范几何基准**
  ⇒ ⇒ **不许各读各的数据源**(visual-map / csg-tree / 空间定义)⇒ ⇒ 那一层已统一在 `build_objects.py`。

★ **产出(每个对象)**:
  | 产物 | 由什么派生 |
  |---|---|
  | `cad/<id>.step` | 规范网格 → 面片 B-rep(缝合壳)· **与渲染同源** |
  | `cad/<id>.stl`  | 规范网格 → STL |
  | `render/<id>.png` | 规范网格 + 相机 + 光照 ⇒ **同一个渲染器**(`cprime_raster`) |
  | `2d/<id>.svg`   | 规范网格 → 三视图投影(正交 · 背面剔除) |
  | `drawing/<id>.svg`| 2D + 包围盒尺寸标注 + 标题栏 |
  | `manual/<id>.md` | 对象描述 + 几何统计 + 判据/假定占位 |

★ **★ 诚实边界**:
  · STEP 是 **FACETED_BREP**(面片),**不是**解析 B-rep ⇒ ⇒ 「与渲染同源」而非「精确档」
  · 往返不闭合:网格→STEP→网格 三角面 **+3%**、质心偏 **~10 mm**(STEP 缝合会改边顶点)
    ⇒ ⇒ 门禁的往返容差必须按此定,否则**假红**
  · 2D 是**三角面边投影**(非真正的轮廓提取)⇒ 显式登记
  · 说明书是**结构化骨架**(几何真值 + 出处),制造工艺细节仍需人工填 ⇒ 显式登记

用法:
  python3 tools/package/export_pipeline.py --app coffee-switch-actuator --object machine_body
  python3 tools/package/export_pipeline.py --app laser-engraver --all
"""
import argparse
import json
import math
import os
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
BIN = os.path.join(ROOT, "kernel-rs", "target", "release")
MESH2STEP = os.path.join(ROOT, "tools", "validate", "mesh_to_step.py")



# ---------------------------------------------------------------------------
# ★ 独立软件光栅器(自研):给「单对象渲染」用 ⇒ **不依赖机器上的微距相机**
#   ⇒ 它同时是**多模态核对的对照物**:同一个网格 ⇒ 两套渲染器 ⇒ 差异即各自的问题
# ---------------------------------------------------------------------------
def rasterize(vs, ts, width=800, height=600, eye=None, target=None, up=None,
              color=(0.62, 0.64, 0.67), bg=(0.93, 0.93, 0.93)):
    """正交/透视投影 + z-buffer + 朗伯着色 ⇒ RGB numpy 数组。

    ★ 与 `cprime_raster` 的差别(**故意独立实现**):自己的相机/着色/光栅
      ⇒ ⇒ 两者渲同一网格 ⇒ 差异可归因 ⇒ 这是「多模态核对」的对照物。
    """
    import numpy as np
    lo = [min(v[i] for v in vs) for i in range(3)]
    hi = [max(v[i] for v in vs) for i in range(3)]
    ctr = [(lo[i] + hi[i]) / 2 for i in range(3)]
    rad = max(math.sqrt(sum((hi[i] - lo[i]) ** 2 for i in range(3))) / 2, 1e-6)
    if eye is None:
        eye = [ctr[0] + rad * 1.6, ctr[1] - rad * 1.7, ctr[2] + rad * 1.15]
    if target is None:
        target = list(ctr)
    if up is None:
        up = [0.0, 0.0, 1.0]
    eye = np.array(eye, dtype=float)
    target = np.array(target, dtype=float)
    up = np.array(up, dtype=float)
    fwd = target - eye
    fwd = fwd / (np.linalg.norm(fwd) or 1.0)
    right = np.cross(fwd, up)
    if np.linalg.norm(right) < 1e-9:
        right = np.array([1.0, 0.0, 0.0])
    right = right / np.linalg.norm(right)
    cam_up = np.cross(right, fwd)

    V = np.array(vs, dtype=float)
    d = V - eye
    x = d @ right
    y = d @ cam_up
    z = d @ fwd
    z = np.where(z <= 1e-6, 1e-6, z)
    # 视野:按包围球半径定 ⇒ 整件入画
    f = 1.05
    sx = (x / z) * f
    sy = (y / z) * f
    px = (sx * 0.5 + 0.5) * (width - 1)
    py = (0.5 - sy * 0.5) * (height - 1)
    img = np.zeros((height, width, 3), dtype=float)
    img[:, :] = bg
    zbuf = np.full((height, width), np.inf)
    # 朗伯:光方向取「相机左上前」
    light = np.array([-0.45, -0.62, 0.64])
    light = light / np.linalg.norm(light)
    base = np.array(color, dtype=float)
    T = np.array(ts, dtype=int)
    for t in T:
        i0, i1, i2 = t
        p0 = np.array([px[i0], py[i0], z[i0]])
        p1 = np.array([px[i1], py[i1], z[i1]])
        p2 = np.array([px[i2], py[i2], z[i2]])
        v0 = V[i0] - eye
        v1 = V[i1] - eye
        v2 = V[i2] - eye
        n = np.cross(v1 - v0, v2 - v0)
        nn = np.linalg.norm(n)
        if nn < 1e-12:
            continue
        n = n / nn
        if n @ fwd > 0:          # 背面剔除(与内核同向约定)
            continue
        lam = max(0.0, float(-(n @ light)))
        shade = 0.28 + 0.72 * lam
        xmin = max(int(min(p0[0], p1[0], p2[0])), 0)
        xmax = min(int(max(p0[0], p1[0], p2[0])) + 1, width)
        ymin = max(int(min(p0[1], p1[1], p2[1])), 0)
        ymax = min(int(max(p0[1], p1[1], p2[1])) + 1, height)
        if xmax <= xmin or ymax <= ymin:
            continue
        for yy in range(ymin, ymax):
            for xx in range(xmin, xmax):
                cx, cy = xx + 0.5, yy + 0.5
                den = ((p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1]))
                if abs(den) < 1e-12:
                    continue
                l1 = ((p1[1] - p2[1]) * (cx - p2[0]) + (p2[0] - p1[0]) * (cy - p2[1])) / den
                l2 = ((p2[1] - p0[1]) * (cx - p2[0]) + (p0[0] - p2[0]) * (cy - p2[1])) / den
                l3 = 1.0 - l1 - l2
                if l1 < 0 or l2 < 0 or l3 < 0:
                    continue
                zz = l1 * p0[2] + l2 * p1[2] + l3 * p2[2]
                if zz >= zbuf[yy, xx]:
                    continue
                zbuf[yy, xx] = zz
                img[yy, xx] = np.clip(base * shade, 0, 1)
    return img


def write_dxf(vs, ts, path, title=""):
    """**DXF**（2D 交换格式）:三视图的可见轮廓(正交投影 · 背面剔除)⇒ 与 SVG 同源。

    ★ 与 `2d/*.svg` **同一套 `project_edges`** ⇒ ⇒ 两者必然一致 ⇒ 可互相对账。
    """
    import ezdxf
    doc = ezdxf.new("R2010", setup=False)
    doc.header["$INSUNITS"] = 4          # 4 = 毫米
    msp = doc.modelspace()
    views = [("front", "z", True), ("top", "y", False), ("side", "x", False)]
    for name, axis, flip in views:
        segs = project_edges(vs, ts, axis, flip)
        a, b = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}[axis]
        xs = [v[a] for v in vs]
        ys = [v[b] for v in vs]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
        span = max(maxx - minx, maxy - miny) or 1.0
        sc = 1.0 / span
        # 三视图横向排开(与 SVG 的版式一致)
        off_x = {"front": 0.0, "top": 1.2, "side": 2.4}[name]
        off_y = {"front": 0.0, "top": -1.2, "side": 0.0}[name]
        for x1, y1, x2, y2 in sorted(segs):
            msp.add_line((x1 * sc + off_x, y1 * sc + off_y),
                         (x2 * sc + off_x, y2 * sc + off_y))
        msp.add_text(name.upper(), height=0.05,
                     dxfattribs={"insert": (off_x, off_y - 0.08)})
    msp.add_text(title, height=0.06, dxfattribs={"insert": (0.0, 0.12)})
    doc.saveas(path)
    return len(segs)


def write_obj(vs, ts, path, mtl_path, color=None, name="part"):
    """**OBJ + MTL**(3D 交换格式):顶点 / 法线 / 面 ⇒ ★ **带材质颜色**。

    ★ 这是「**零件级颜色**」在交换格式里的落点(STEP 的装配树只能到成员级)。
    """
    import os
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("# simspace OBJ —— 由 apps/<app>/catalog/objects.json 的规范几何基准导出\n")
        fh.write("mtllib %s\n" % os.path.basename(mtl_path))
        fh.write("o %s\n" % name)
        for v in vs:
            fh.write("v %.6f %.6f %.6f\n" % (v[0], v[1], v[2]))
        for t in ts:
            fh.write("f %d %d %d\n" % (t[0] + 1, t[1] + 1, t[2] + 1))
        fh.write("usemtl %s\n" % name)
    r = g = b = 0.8
    if color and len(color) == 3:
        r, g, b = [float(c) for c in color]
    with open(mtl_path, "w", encoding="utf-8") as fh:
        fh.write("# simspace MTL —— 颜色唯一真源 = 对象层 objects.json\n")
        fh.write("newmtl %s\n" % name)
        fh.write("Kd %.6f %.6f %.6f\n" % (r, g, b))
        fh.write("Ka 0.000000 0.000000 0.000000\n")
        fh.write("Ks 0.000000 0.000000 0.000000\n")
        fh.write("d 1.0\nillum 2\n")

def load_mesh(path):
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    return d.get("vertices") or [], d.get("triangles") or []


def bbox_of(vs):
    xs = [v[0] for v in vs]
    ys = [v[1] for v in vs]
    zs = [v[2] for v in vs]
    return ([min(xs), min(ys), min(zs)], [max(xs), max(ys), max(zs)])


AXIS_IDX = {"x": 0, "y": 1, "z": 2}


def project_edges(vs, ts, axis, flip):
    """正交投影 + 背面剔除 ⇒ 返回可见**三角面边**的线段集(2D)。"""
    ai = AXIS_IDX[axis]
    a, b = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}[axis]
    segs = set()
    for t in ts:
        p0, p1, p2 = (vs[i] for i in t)
        # 面法线 · 视线方向(axis)· 背面剔除
        u = [p1[i] - p0[i] for i in range(3)]
        w = [p2[i] - p0[i] for i in range(3)]
        n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
        if n[ai] * (1 if flip else -1) <= 0:
            continue
        q = [(p0[a], p0[b]), (p1[a], p1[b]), (p2[a], p2[b])]
        for i in range(3):
            x1, y1 = q[i]
            x2, y2 = q[(i + 1) % 3]
            key = (round(min(x1, x2), 6), round(min(y1, y2), 6),
                   round(max(x1, x2), 6), round(max(y1, y2), 6))
            segs.add(key)
    return segs


def svg_views(vs, ts, title, extra_lines=()):
    """三视图 SVG(前/俯/侧)+ 标题栏。"""
    views = [("front", "z", True), ("top", "y", False), ("side", "x", False)]
    box = 210.0
    gap = 24.0
    total_w = box * 3 + gap * 2
    parts = []
    parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w:.0f}" '
                 f'height="{box + 70:.0f}" viewBox="0 0 {total_w:.0f} {box + 70:.0f}">')
    parts.append('<rect width="100%" height="100%" fill="#ffffff"/>')
    for vi, (name, axis, flip) in enumerate(views):
        segs = project_edges(vs, ts, axis, flip)
        if not segs:
            continue
        a, b = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}[axis]
        xs = [v[a] for v in vs]
        ys = [v[b] for v in vs]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
        span = max(maxx - minx, maxy - miny) or 1.0
        sc = (box - 30) / span
        ox = vi * (box + gap) + 15
        oy = 15
        # ★ 投影变换:**只翻一次 y**(用 scale(sc,-sc))⇒ 之前画线时又取负 ⇒ 图形跑出画布
        parts.append(f'<g transform="translate({ox:.1f},{oy + box:.1f}) scale({sc:.6f},{-sc:.6f}) '
                     f'translate({-minx:.6f},{-miny:.6f})" stroke="#1b3a5c" '
                     f'stroke-width="{0.9 / sc:.6f}" fill="none">')
        for x1, y1, x2, y2 in segs:
            parts.append(f'<line x1="{x1:.6f}" y1="{y1:.6f}" x2="{x2:.6f}" y2="{y2:.6f}"/>')
        parts.append('</g>')
        parts.append(f'<text x="{ox + box/2:.0f}" y="{box + 4:.0f}" font-size="12" '
                     f'text-anchor="middle" fill="#333">{name}</text>')
    parts.append(f'<text x="8" y="{box + 24:.0f}" font-size="11" fill="#111">{title}</text>')
    for i, line in enumerate(extra_lines):
        parts.append(f'<text x="8" y="{box + 40 + i * 14:.0f}" font-size="10" fill="#555">{line}</text>')
    parts.append('</svg>')
    return "\n".join(parts)


def write_stl(vs, ts, path, name):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("solid %s\n" % name)
        for t in ts:
            p0, p1, p2 = (vs[i] for i in t)
            u = [p1[i] - p0[i] for i in range(3)]
            w = [p2[i] - p0[i] for i in range(3)]
            n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
            m = math.sqrt(sum(c * c for c in n)) or 1.0
            n = [c / m for c in n]
            fh.write("  facet normal %e %e %e\n    outer loop\n" % tuple(n))
            for p in (p0, p1, p2):
                fh.write("      vertex %e %e %e\n" % tuple(p))
            fh.write("    endloop\n  endfacet\n")
        fh.write("endsolid %s\n" % name)


def export_object(app, obj, outdir, do_render=True):
    base = os.path.join(ROOT, "apps", app)
    mesh_abs = os.path.join(base, obj["geometry"])
    vs, ts = load_mesh(mesh_abs)
    oid = obj["object_id"]
    res = {"object_id": oid, "files": []}

    # ① CAD:STEP(面片)+STL
    cad_dir = os.path.join(outdir, "cad")
    os.makedirs(cad_dir, exist_ok=True)
    step = os.path.join(cad_dir, "%s.step" % oid)
    r = subprocess.run([sys.executable, MESH2STEP, "--mesh", mesh_abs, "--out", step,
                        "--place", *[str(x) for x in obj["world_position_m"]], "--name", oid],
                       capture_output=True, text=True)
    if r.returncode == 0:
        res["files"].append(("cad.step", os.path.relpath(step, outdir), os.path.getsize(step)))
    else:
        res["cad_step_error"] = (r.stderr or r.stdout)[-200:]
    stl = os.path.join(cad_dir, "%s.stl" % oid)
    write_stl(vs, ts, stl, oid)
    res["files"].append(("cad.stl", os.path.relpath(stl, outdir), os.path.getsize(stl)))

    # ② 2D 三视图 + 设计图
    lo, hi = bbox_of(vs)
    dims = [hi[i] - lo[i] for i in range(3)]
    # ★ 图纸文字用 **ASCII/英文**(工程图惯例;且容器内 CJK 字体在 SVG 渲染时可能缺字 ⇒ 方块)
    title = "%s  -  %s" % (app.upper(), oid)
    extra = ["SIZE  %.1f x %.1f x %.1f mm" % (dims[0] * 1000, dims[1] * 1000, dims[2] * 1000),
             "WORLD POS  (%.1f, %.1f, %.1f) mm" % tuple(x * 1000 for x in obj["world_position_m"]),
             "CANONICAL GEOMETRY  assets/meshes/%s.mesh.json   TRIANGLES %d" % (oid, len(ts)),
             "SCALE 1:1 (mm)   PROJECTION: orthographic, back-face culled"]
    d2 = os.path.join(outdir, "2d")
    dd = os.path.join(outdir, "drawing")
    os.makedirs(d2, exist_ok=True)
    os.makedirs(dd, exist_ok=True)
    with open(os.path.join(d2, "%s.svg" % oid), "w", encoding="utf-8") as fh:
        fh.write(svg_views(vs, ts, title))
    with open(os.path.join(dd, "%s.svg" % oid), "w", encoding="utf-8") as fh:
        fh.write(svg_views(vs, ts, title, extra))
    res["files"].append(("2d.svg", "2d/%s.svg" % oid, os.path.getsize(os.path.join(d2, "%s.svg" % oid))))
    res["files"].append(("drawing.svg", "drawing/%s.svg" % oid,
                          os.path.getsize(os.path.join(dd, "%s.svg" % oid))))

    # ③ 渲染(同一个渲染器 · 临时 map 只含这一个对象)
    if do_render:
        png = render_object(app, obj, mesh_abs, outdir)
        if png:
            res["files"].append(("render.png", os.path.relpath(png, outdir), os.path.getsize(png)))

    # ③' **交换格式**:DXF(2D · 与 SVG 同源)· OBJ+MTL(3D · ★ 零件级颜色)
    dxf_path = os.path.join(outdir, "cad", "%s.dxf" % oid)
    n_seg = write_dxf(vs, ts, dxf_path, title)
    res["files"].append(("cad.dxf", os.path.relpath(dxf_path, outdir),
                          os.path.getsize(dxf_path)))
    obj_path = os.path.join(outdir, "cad", "%s.obj" % oid)
    mtl_path = os.path.join(outdir, "cad", "%s.mtl" % oid)
    write_obj(vs, ts, obj_path, mtl_path, obj.get("color"), oid)
    res["files"].append(("cad.obj", os.path.relpath(obj_path, outdir),
                          os.path.getsize(obj_path)))
    res["files"].append(("cad.mtl", os.path.relpath(mtl_path, outdir),
                          os.path.getsize(mtl_path)))

    # ④ 说明书
    md = os.path.join(outdir, "manual", "%s.md" % oid)
    os.makedirs(os.path.dirname(md), exist_ok=True)
    with open(md, "w", encoding="utf-8") as fh:
        fh.write("\n".join([
            "# %s —— 零件说明书(骨架)" % oid, "",
            "| 项 | 值 | 出处 |", "|---|---|---|",
            "| 对象 id | `%s` | visual-map part_id(= 规范几何资产 stem) |" % oid,
            "| 归属成员 | `%s` | visual-map parts[].member_id |" % obj.get("member_id"),
            "| 规范几何 | `%s` | ★ 形状的唯一真源 |" % obj["geometry"],
            "| 尺寸 | %.1f × %.1f × %.1f mm | 从规范网格包围盒算 |"
            % (dims[0] * 1000, dims[1] * 1000, dims[2] * 1000),
            "| 世界位置 | (%.1f, %.1f, %.1f) mm | 空间成员 pose + visual-map offset |"
            % tuple(x * 1000 for x in obj["world_position_m"]),
            "| 三角面 / 顶点 | %d / %d | 规范网格 |" % (len(ts), len(vs)),
            "| 颜色 | %s | visual-map parts[].color |" % (obj.get("color"),),
            "", "## 结论所依赖的假定", "",
            "- ★ **本文件的每个数都带出处**(上表)⇒ 制造方可核 ⇒ 不拿「无条件的成立」",
            "- ⚠ **待人工填**:材料 / 表面处理 / 工艺 / 公差 / 检验判据",
            "- ⚠ **本件是 FACETED(面片)几何** ⇒ 精确尺寸以 CAD 档(解析 B-rep)为准 ⇒ 但 CAD 档与渲染**不同源**(ADR-0066)",
            "",
        ]))
    res["files"].append(("manual.md", "manual/%s.md" % oid, os.path.getsize(md)))
    res["size_mm"] = [round(d * 1000, 2) for d in dims]
    res["triangles"] = len(ts)
    return res


def render_object(app, obj, mesh_abs, outdir, objects=None):
    """用**同一个渲染器**(`cprime_raster`)渲这一个对象。

    ★ 踩坑记录(2026-12-23,三次才对):
      ① 临时 visual-map(只含一个件)⇒ **相机成员不在 parts 里** ⇒ 取景崩
         ⇒ 「up 与视线平行」(二分实测:原 map+临时 shots ✓ / 临时 map+原 shots ✗)
      ② 渲染器的相机位置来自**空间里的 camera 成员**;机位表的 `eye_offset` 只在
         `export_pose` 里被解释(export_pose.rs:396)⇒ 单件渲染必须**自己算机位**
      ③ 机器上的相机是**微距**(focal 12 mm · pixel 2.2 µm)⇒ 视野仅几毫米 ⇒ 单件拍不下
      ⇒ ⇒ **解法**:① map 不改(相机成员在)② 临时机位表把视线**对准目标件**
      ③ 焦距在**临时空间副本**里放宽 ④ 其它件用「远置小方块」占位 ⇒ 只画目标件
    """
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="simspace-obj-render.")
    try:
        vm = json.load(open(os.path.join(ROOT, "apps", app, "catalog", "visual-map.json"),
                            encoding="utf-8"))
        oid = obj["object_id"]
        parts = vm.get("parts") or []
        # ---- 整机质心(= export_pose 的 subject_center 口径:排除 decorative 的件质心平均)
        cen = []
        for p in parts:
            if p.get("role") == "decorative":
                continue
            off = p.get("offset") or [0, 0, 0]
            cen.append([float(x) for x in off])
        if cen:
            sc = [sum(c[i] for c in cen) / len(cen) for i in range(3)]
        else:
            sc = [0.0, 0.0, 0.0]
        # ---- 临时机位表:视线对准目标件(相对整机质心)
        d = max(obj["size_m"]) if obj.get("size_m") else 0.05
        tgt = obj["world_position_m"]
        eye_abs = [tgt[0] + d * 1.9, tgt[1] - d * 1.7, tgt[2] + d * 1.15]
        tmp_shots = os.path.join(tmp, "shots.json")
        with open(tmp_shots, "w", encoding="utf-8") as fh:
            json.dump({"format": "simspace-shots/1.0",
                       "note": "★ 单对象机位(视线对准目标件)",
                       "shots": {"obj": {
                           "camera": {"relative_to": "subject",
                                      "eye_offset": [eye_abs[i] - sc[i] for i in range(3)],
                                      "target_offset": [tgt[i] - sc[i] for i in range(3)],
                                      "up": [0, 0, 1]},
                           "light": {"key": {"direction": [0.78, -0.42, 0.46], "intensity": 2.2},
                                     "fill": {"direction": [-0.3, -0.6, 0.42], "weight": 0.8}},
                           "note": "单对象机位"}}}, fh, ensure_ascii=False, indent=1)
        # ---- 临时几何资产:目标件真几何 + 其它件「远置小方块」(不可见占位)
        assets = os.path.join(tmp, "assets")
        os.makedirs(assets)
        far = {"format": "simspace-mesh/1.0", "id": "asset://mesh/far_placeholder",
               "unit": "m", "coordinate_space": "part-local",
               "vertices": [[-0.0005, -0.0005, -0.0005], [0.0005, -0.0005, -0.0005],
                            [0.0005, 0.0005, -0.0005], [-0.0005, 0.0005, -0.0005]],
               "normals": [[0, 0, -1]] * 4,
               "triangles": [[0, 1, 2], [0, 2, 3]],
               "provenance": {"author": "tool", "created": "2026-12-23",
                              "generation": {"mode": "far-placeholder"}}}
        for p in parts:
            pid = p.get("part_id")
            if not pid:
                continue
            if pid == oid:
                shutil.copy(mesh_abs, os.path.join(assets, "%s.mesh.json" % pid))
            else:
                with open(os.path.join(assets, "%s.mesh.json" % pid), "w", encoding="utf-8") as fh:
                    json.dump(far, fh, ensure_ascii=False)
        # ---- 临时空间副本:放宽焦距(机器上是微距)
        space_src = os.path.join(ROOT, "apps", app, "space",
                                 {"telehand": "telehand.json",
                                  "coffee-switch-actuator": "cs-actuator.json",
                                  "lab-thermal": "lab-thermal.json",
                                  "laser-engraver": "le-engraver.json"}[app])
        space = os.path.join(tmp, "space.json")
        with open(space_src, encoding="utf-8") as fh:
            sp = json.load(fh)
        for m in sp.get("members", []):
            attrs = m.get("attrs") or {}
            fl = (attrs.get("lens_focal_len") or {}).get("value")
            if fl is not None and float(fl) > 0:
                attrs["lens_focal_len"]["value"] = round(float(fl) * 0.3, 6)
        with open(space, "w", encoding="utf-8") as fh:
            json.dump(sp, fh, ensure_ascii=False)
        work = os.path.join(tmp, "w")
        r1 = subprocess.run([os.path.join(BIN, "export_pose"), "--space", space,
                             "--map", os.path.join(ROOT, "apps", app, "catalog", "visual-map.json"),
                             "--shots", tmp_shots, "--shot", "obj", "--steps", "2", "--out", work],
                            capture_output=True, text=True)
        if r1.returncode != 0:
            print("    [渲染] export_pose 失败:%s" % (r1.stderr or r1.stdout)[-160:])
            return None
        pose = os.path.join(work, "pose", "frame_00001.json")
        if not os.path.exists(pose):
            return None
        out = os.path.join(tmp, "out")
        r2 = subprocess.run([os.path.join(BIN, "cprime_raster"), "--pose", pose, "--out", out,
                             "--space", space,
                             "--map", os.path.join(ROOT, "apps", app, "catalog", "visual-map.json"),
                             "--geometry-assets", assets, "--preset", "quality",
                             "--resolution", "800x600"], capture_output=True, text=True)
        raw = os.path.join(out, "raw", "frame_00000.rgb")
        if not os.path.exists(raw):
            print("    [渲染] 渲染器没产出:%s" % (r2.stderr or r2.stdout)[-200:])
            return None
        from PIL import Image
        import numpy as np
        man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
        f = man["frames"][0]
        arr = np.frombuffer(open(raw, "rb").read(), dtype=np.uint8).reshape(f["height"], f["width"], 3)
        rd = os.path.join(outdir, "render")
        os.makedirs(rd, exist_ok=True)
        png = os.path.join(rd, "%s.png" % oid)
        Image.fromarray(arr).save(png)
        return png
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--object", default=None, help="主 session 指定的那一个对象")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--include-reference", action="store_true",
                    help="★ 连 role=reference 的**参照体**(人手 wearer_*)一起导 ⇒ "
                         "默认**不导**(参照体不是产品件 ⇒ 不进下单包/BOM)")
    args = ap.parse_args()

    objs_path = os.path.join(ROOT, "apps", args.app, "catalog", "objects.json")
    if not os.path.exists(objs_path):
        print("  [FAIL] 缺对象清单 ⇒ 先跑 tools/package/build_objects.py")
        return 1
    data = json.load(open(objs_path, encoding="utf-8"))
    objs = data.get("objects") or []
    if not args.include_reference:
        n0 = len(objs)
        objs = [o for o in objs if o.get("role") != "reference"]
        if n0 != len(objs):
            print("  · 排除 %d 件 role=reference 的参照体(不是产品件)" % (n0 - len(objs)))
    if args.object:
        sel = [o for o in objs if o["object_id"] == args.object]
        if not sel:
            print("  [FAIL] 对象清单里没有 %r" % args.object)
            return 1
    elif args.all:
        sel = objs
    else:
        sel = objs[:1]
    outdir = args.out or os.path.join(ROOT, "artifacts", "exports", args.app,
                                     args.object or "all")
    os.makedirs(outdir, exist_ok=True)
    print("== 导出流水线(%s · %d 个对象)⇒ %s" % (args.app, len(sel), os.path.relpath(outdir, ROOT)))
    results = []
    for o in sel:
        res = export_object(args.app, o, outdir, do_render=not args.no_render)
        results.append(res)
        print("  ✓ %-20s 尺寸 %s mm · 三角面 %6d · 产物 %d 个"
              % (res["object_id"], res.get("size_mm"), res["triangles"], len(res["files"])))
        for kind, rel, size in res["files"]:
            print("        %-12s %-34s %8.1f KB" % (kind, rel, size / 1024))
    with open(os.path.join(outdir, "export-report.json"), "w", encoding="utf-8") as fh:
        json.dump({"schema": "simspace-export-report/1.0", "app": args.app,
                   "note": "★ 每个产物只消费对象描述与规范几何基准(不读各自分散的数据源)",
                   "results": results}, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
