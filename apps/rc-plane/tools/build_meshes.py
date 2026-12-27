#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_meshes.py —— rc-plane 板件网格导出器(E2 · 几何通道)。

★ 几何真源 = 源树 `design/parts.json`(2D 轮廓:rect 圆角/多边形 + 缺口 + 孔),
  解释器**直接 import 源树 lib**(parts_geom 的轮廓机械 + build_cad.part_profile)
  ⇒ 轮廓与 DXF/STEP 同一份真源,不二次实现。
★ 三角化口径(手写,零第三方依赖;后来人复核用):
  ① 上/下端盖:外环 + 孔环做「桥接」(每个孔按 max-x 与外环横向搭桥)后**耳切**;
  ② 侧壁:外环与每个孔环各成一圈竖壁(孔是通孔 ⇒ 有内壁,体积才对);
  ③ 单位 mm → m;part-local;厚 3 mm 沿 z。
★ 确定性:provenance 无时间戳/随机序;created = 固定日期 ⇒ 过 check_geometry_determinism。
★ 体账:mesh 体积(散度定理)对账 bom 净面积×厚(mesh-reconciliation.json,Δ% ≤ 1%)。
"""
import json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SRC = os.environ.get("RC_PLANE_SRC", "/simspace-root/projects/simspace-apps/rc-plane")
sys.path.insert(0, os.path.join(SRC, "lib"))
sys.path.insert(0, SRC)
from parts_geom import Part  # noqa: E402  (源树轮廓机械;只读 import;Part(raw) 展开
#   rect 圆角/缺口/多边形 ⇒ .outline 点列)
from build_cad import part_profile  # noqa: E402(外环 + 孔环点列)

DAY = "2026-12-28"
ARC_SEG = 8
HOLE_SEG = 24
THICK = None  # 逐件取 parts.json thickness_mm


def ear_clip(poly):
    """多边形耳切(poly 逆时针;返回三角形索引列表)。O(n²) 但 n<200。"""
    n = len(poly)
    idx = list(range(n))

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def same(a, b):
        return abs(a[0] - b[0]) <= 1e-9 and abs(a[1] - b[1]) <= 1e-9

    def inside_tri(a, b, c, p):
        # ★ 严格内部才算阻挡:边界上的点(含桥接孪生点/近共线采样)不构成阻挡
        #   —— 否则长耳三角形的边擦过弧采样点 ⇒ 全部耳被误拒 ⇒ 卡死。
        if same(p, a) or same(p, b) or same(p, c):
            return False
        d1 = cross(a, b, p); d2 = cross(b, c, p); d3 = cross(c, a, p)
        return d1 > 1e-9 and d2 > 1e-9 and d3 > 1e-9

    tris = []
    guard = 0
    while len(idx) > 3 and guard < 100000:
        guard += 1
        n = len(idx)
        clipped = False
        for k in range(n):
            i0, i1, i2 = idx[k], idx[(k + 1) % n], idx[(k + 2) % n]
            a, b, c = poly[i0], poly[i1], poly[i2]
            cr = cross(a, b, c)
            if abs(cr) <= 1e-9:
                # ★ 退化耳(桥接产生的**重复顶点**/共线采样):剪掉中点、不出三角形
                #   —— 不剪的话桥接零宽缝会卡死耳切 ⇒ 这是桥接法的标准配套。
                idx.pop((k + 1) % n)
                clipped = True
                break
            if cr < 0:
                continue  # 非凸耳(逆时针口径)
            if any(inside_tri(a, b, c, poly[i]) for j, i in enumerate(idx)
                   if j not in (k, (k + 1) % n, (k + 2) % n)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            clipped = True
            break
        if not clipped:
            raise RuntimeError("ear_clip 卡死(非简单多边形?)顶点 %d" % len(idx))
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def _pip(poly, p):
    """even-odd 射线法:点是否在环内(环集上的孔测试用)。
    ★ 边界上的点判定不稳定 ⇒ 桥接采样点取段内 5%~95%,避开端点。"""
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if xi > x:
                inside = not inside
    return inside


def _seg_visible(poly, holes, a, b):
    """线段 a→b 是否「全程在材料内」:16 个采样点都要在外环内、且不在任何孔内。"""
    for k in range(1, 16):
        t = 0.05 + 0.9 * k / 16.0
        p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        if not _pip(poly, p):
            return False
        for h in holes:
            if _pip(h, p):
                return False
    return True


def bridge_holes(outer, holes, part_debug=""):
    """孔环逐个与外环「搭桥」(标准多环三角化预处理)。

    ★ 桥接对选择:**可见性检验**(不是 max-x 启发式 —— 桨叶那种窄件上,
      max-x 桥会穿出材料 ⇒ 多边形自交 ⇒ 耳切卡死)。候选对 = 外环顶点 × 孔顶点,
      按**距离升序**,取第一个通过 16 点采样检验的对;孔环按其桥点 x 降序处理。"""
    rings = [list(outer)]
    holes = sorted(holes, key=lambda h: max(p[0] for p in h), reverse=True)
    for hole in holes:
        poly = rings[0]
        best = None
        for bi in range(len(poly)):
            for hi in range(len(hole)):
                d2 = (poly[bi][0] - hole[hi][0]) ** 2 + (poly[bi][1] - hole[hi][1]) ** 2
                if best is None or d2 < best[0]:
                    best = (d2, bi, hi)
        _, bi, hi = best
        if not _seg_visible(poly, [h for h in holes if h is not hole], poly[bi], hole[hi]):
            raise RuntimeError("桥接对不可见(%s)" % (part_debug,))
        spliced = (list(poly[: bi + 1]) + [poly[bi]] + list(hole[hi:]) + hole[: hi + 1]
                   + [hole[hi]] + list(poly[bi:]))
        rings[0] = spliced
    return rings[0]


def build_mesh(part_raw):
    part = Part(part_raw)
    thick = float(part_raw["thickness_mm"])
    outer, hole_pairs = part_profile(part)
    outer = [tuple(map(float, p)) for p in outer]
    holes = [[tuple(map(float, q)) for q in ring] for (ring, _c) in hole_pairs]
    z0, z1 = 0.0, thick / 1000.0

    # ---- 扫描带分解(y-levels = 全部顶点 y;带内区域 = 外环区间 − 孔区间)----
    def intervals_at(ring, ym):
        xs = []
        n = len(ring)
        for i in range(n):
            (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % n]
            if (y0 <= ym) != (y1 <= ym):
                t = (ym - y0) / (y1 - y0)
                xs.append(x0 + t * (x1 - x0))
        xs.sort()
        return [(xs[k], xs[k + 1]) for k in range(0, len(xs) - 1, 2)]

    def subtract(base, cuts):
        cuts = sorted(cuts)  # ★ 多孔时必须整体有序(逐孔有序 ≠ 全局有序)
        for (c0, c1) in cuts:
            nxt = []
            for (a, b) in base:
                if c1 <= a or c0 >= b:
                    nxt.append((a, b)); continue
                if a < c0:
                    nxt.append((a, min(c0, b)))
                if b > c1:
                    nxt.append((max(c1, a), b))
            base = nxt
        return [(a, b) for (a, b) in base if b - a > 1e-12]

    ys = sorted({p[1] for p in outer} | {q[1] for h in holes for q in h})
    # 各带区域清单(供带间差分定 y 向外表面)
    band_regions = []
    for k in range(len(ys) - 1):
        ya, yb = ys[k], ys[k + 1]
        if yb - ya <= 1e-12:
            band_regions.append([]); continue
        ym = (ya + yb) / 2.0
        base = intervals_at(outer, ym)
        cuts = []
        for h in holes:
            cuts += intervals_at(h, ym)
        band_regions.append(subtract(base, cuts))
    verts = []
    tris = []

    def vi(p):
        # ★ 无全局去重(每个小棱柱自成封闭体 ⇒ 定向绝不互相污染);入参一律**米**(mm 侧除算见调用点)
        p = (round(p[0], 9), round(p[1], 9), round(p[2], 9))
        verts.append(p)
        return len(verts) - 1

    def quad_wall(p0, p1, p2, p3):
        """四边形两面片:p0→p1 方向 × +z ⇒ 外法向。"""
        a, b, c, d = vi(p0), vi(p1), vi(p2), vi(p3)
        tris.append((a, b, c))
        tris.append((a, c, d))

    def y_face(y, xa, xb, outward_down):
        """y 向外表面:outward_down=True ⇒ 外法向 −y;False ⇒ +y。"""
        XA, XB = xa / 1000.0, xb / 1000.0
        Y = y / 1000.0
        if outward_down:
            quad_wall((XA, Y, z0), (XB, Y, z0), (XB, Y, z1), (XA, Y, z1))
        else:
            quad_wall((XB, Y, z0), (XA, Y, z0), (XA, Y, z1), (XB, Y, z1))

    for k in range(len(ys) - 1):
        ya, yb = ys[k], ys[k + 1]
        if yb - ya <= 1e-12:
            continue
        ym = (ya + yb) / 2.0
        regions = band_regions[k]
        below = band_regions[k - 1] if k > 0 else []
        above = band_regions[k + 1] if k + 1 < len(ys) - 1 else []
        # ★ 带间差分定 y 向外表面:本带有、下带没有 ⇒ 材料在上 ⇒ 外法向 −y;
        #   本带有、上带没有 ⇒ 材料在下 ⇒ 外法向 +y;反差(下有上无/上有下无)同理。
        for (a, b) in subtract(regions, below):
            y_face(ya, a, b, True)
        for (a, b) in subtract(below, regions):
            y_face(ya, a, b, False)
        for (a, b) in subtract(regions, above):
            y_face(yb, a, b, False)
        for (a, b) in subtract(above, regions):
            y_face(yb, a, b, True)
        for (xa, xb) in regions:
            XA, XB = xa / 1000.0, xb / 1000.0   # mm → m
            YA, YB = ya / 1000.0, yb / 1000.0
            A0 = (XA, YA, z0); B0 = (XB, YA, z0)
            A1 = (XA, YB, z1); B1 = (XB, YB, z1)
            A0t = (XA, YA, z1); B0t = (XB, YA, z1)
            # 端盖(上 +z:CCW;下 −z:反向)
            a, b, c, d = vi(A0t), vi(B0t), vi(B1), vi(A1)
            tris.append((a, b, c)); tris.append((a, c, d))
            a, b, c, d = vi(A0), vi(B0), vi((XB, YB, z0)), vi((XA, YB, z0))
            tris.append((a, c, b)); tris.append((a, d, c))
            # 侧壁:x=xb(+x 出面)与 x=xa(−x 出面)
            quad_wall((XB, YA, z0), (XB, YB, z0), (XB, YB, z1), (XB, YA, z1))
            quad_wall((XA, YB, z0), (XA, YA, z0), (XA, YA, z1), (XA, YB, z1))
    # 法线(逐面累加)
    normals = [[0.0, 0.0, 0.0] for _ in verts]
    for (a, b, c) in tris:
        va, vb, vc = verts[a], verts[b], verts[c]
        ux, uy, uz = vb[0] - va[0], vb[1] - va[1], vb[2] - va[2]
        wx, wy, wz = vc[0] - va[0], vc[1] - va[1], vc[2] - va[2]
        fn = (uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx)
        ln = math.sqrt(fn[0] ** 2 + fn[1] ** 2 + fn[2] ** 2) or 1.0
        fn = [f / ln for f in fn]
        for x in (a, b, c):
            normals[x][0] += fn[0]; normals[x][1] += fn[1]; normals[x][2] += fn[2]
    for nrm in normals:
        ln = math.sqrt(nrm[0] ** 2 + nrm[1] ** 2 + nrm[2] ** 2) or 1.0
        nrm[0] /= ln; nrm[1] /= ln; nrm[2] /= ln
    # 体积(散度定理)
    vol = 0.0
    for (a, b, c) in tris:
        va, vb, vc = verts[a], verts[b], verts[c]
        vol += (va[0] * (vb[1] * vc[2] - vb[2] * vc[1])
                - va[1] * (vb[0] * vc[2] - vb[2] * vc[0])
                + va[2] * (vb[0] * vc[1] - vb[1] * vc[0])) / 6.0
        # (m³ ⇒ mm³ 在调用处 ×1e9)
    vol_mm3 = abs(vol) * 1e9
    mesh = {
        "format": "simspace-mesh/1.0",
        "id": "asset://mesh/%s" % part_raw["id"],
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": [[round(x, 9), round(y, 9), round(z, 9)] for (x, y, z) in verts],
        "triangles": [list(t) for t in tris],
        "normals": [[round(v[0], 9), round(v[1], 9), round(v[2], 9)] for v in normals],
        "provenance": {
            "author": "programmatic",
            "created": DAY,
            "source": "design/parts.json part_profile(源树 lib 逐字 import;轮廓与 DXF 同真源)",
            "triangulation": "y-扫描带分解:区域 = 外环区间 − 孔区间(带内线性;孔天然支持;零第三方依赖)",
            "part_id": part_raw["id"],
            "thickness_mm": thick,
        },
    }
    return mesh, vol_mm3


def main():
    doc = json.load(open(os.path.join(SRC, "design", "parts.json"), encoding="utf-8"))
    bom_csv = os.path.join(SRC, "artifacts", "bom", "rc-plane-bom.csv")
    bom_area = {}
    for line in open(bom_csv, encoding="utf-8").read().splitlines()[1:]:
        cells = line.split(",")
        if len(cells) > 3 and cells[0] not in ("合计", ""):
            bom_area[cells[0]] = float(cells[3])
    out_dir = os.path.join(APP, "assets", "meshes")
    os.makedirs(out_dir, exist_ok=True)
    import hashlib
    rows = []
    for part_raw in doc["parts"]:
        mesh, vol_mm3 = build_mesh(part_raw)
        part = {"id": part_raw["id"], "thickness_mm": part_raw["thickness_mm"]}
        path = os.path.join(out_dir, part["id"] + ".mesh.json")
        text = json.dumps(mesh, ensure_ascii=False, indent=1) + "\n"
        with open(path, "w") as f:
            f.write(text)
        area = bom_area.get(part["id"])
        delta = None
        if area:
            brep = area * float(part["thickness_mm"])
            delta = round(abs(vol_mm3 - brep) / brep * 100.0, 4)
        rows.append({
            "part_id": part["id"], "make": "自制",
            "mesh_volume_mm3": round(vol_mm3, 6),
            "bom_area_mm2": area, "delta_percent": delta,
            "pass": (delta is not None and delta <= 1.0),
            "vertices": len(mesh["vertices"]), "triangles": len(mesh["triangles"]),
            "mesh_sha256_16": hashlib.sha256(text.encode()).hexdigest()[:16],
        })
        print(f"  {part['id']}: vol={vol_mm3:.3f} mm³ Δ={delta}% 顶点 {len(mesh['vertices'])}")
    recon = {
        "schema": "rc-plane-mesh-reconciliation/1.0",
        "generated": DAY,
        "tolerance_percent": 1.0,
        "rows": rows,
    }
    with open(os.path.join(APP, "assets", "mesh-reconciliation.json"), "w") as f:
        json.dump(recon, f, ensure_ascii=False, indent=1); f.write("\n")
    fails = [r["part_id"] for r in rows if not r["pass"]]
    print("✓ %d 件网格;体账超差:%s" % (len(rows), fails or "无"))


if __name__ == "__main__":
    main()
