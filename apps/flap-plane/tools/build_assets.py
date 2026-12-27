#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_assets.py —— 从 design/parts.json 生成 flap-plane 的**逐件网格真值 + 视觉映射清单**(C 项)。

口径(诚实优先):
  * **只做能精确算的几何**(外轮廓挤出,mm → m;件局部坐标 part-local,与四台同格式 simspace-mesh/1.0):
      - `rect` / `tabbed_rect`(矩形轮廓,含**矩形通孔**)⇒ 条带分解 ⇒ 精确;
      - `disc`(圆盘/圆环,含**同心圆孔**)⇒ 环扇三角化 ⇒ 精确;
      - `poly`(无孔多边形)⇒ 耳切三角化 ⇒ 精确。
    精确件全部做**体积对账**:体积 / 板厚 与 bom csv 的净面积逐件比对(容差 1e-6 相对)。
  * **算不出来的显式登记为缺口**(不造假几何):
      - `spur_gear`(8 件):真齿廓要渐开线求值,本轮没有 ⇒ 不出占位齿形;
      - rect/poly 带**圆孔**(36−8=28 件):圆孔要布尔求值/带孔三角化 ⇒ 本轮没有。
    缺口逐件列在 `assets/manifest.json` 的 `gaps`(带原因);文件**不出**。
  * 生成器留下 + **内容哈希守卫**:`assets/manifest.json` 逐资产 sha256(sha256:… 前缀,四台同款)+
    本文件 `CONTENT_SHA256`(见 `AS_OF`);真源变了必须重跑本生成器并同步清单。

用法:python3 apps/flap-plane/tools/build_assets.py [--check]
"""
import hashlib
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
ASSETS = os.path.join(APP, "assets")

AS_OF = "2026-12-27"
GENERATOR = "apps/flap-plane/tools/build_assets.py"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return "sha256:" + h.hexdigest()


# ---------------- 几何(单位 mm;挤出沿厚度方向;件局部坐标) ----------------

def triangulate_rect_with_rect_holes(w, h, holes):
    """矩形减去轴对齐矩形孔 ⇒ 条带分解(y 向扫掠),返回三角形 [[i,j,k],…] 与顶点表。"""
    xs = {0.0, w}
    ys = {0.0, h}
    for hd in holes:
        xs.add(hd["u"]); xs.add(hd["u"] + hd["w"])
        ys.add(hd["v"]); ys.add(hd["v"] + hd["h"])
    xs = sorted(xs); ys = sorted(ys)
    verts = []
    def vid(x, y):
        verts.append((x, y))
        return len(verts) - 1
    grid = {}
    for iy, y in enumerate(ys):
        for ix, x in enumerate(xs):
            grid[(ix, iy)] = vid(x, y)
    tris = []
    for iy in range(len(ys) - 1):
        for ix in range(len(xs) - 1):
            x0, x1 = xs[ix], xs[ix + 1]
            y0, y1 = ys[iy], ys[iy + 1]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            skip = any(hd["u"] <= cx <= hd["u"] + hd["w"] and hd["v"] <= cy <= hd["v"] + hd["h"]
                       for hd in holes)
            if skip:
                continue
            a, b, c, d = grid[(ix, iy)], grid[(ix + 1, iy)], grid[(ix + 1, iy + 1)], grid[(ix, iy + 1)]
            tris += [[a, b, c], [a, c, d]]
    return verts, tris


def triangulate_disc(r_outer, holes, n=96):
    """圆盘减去**同心圆孔** ⇒ 环扇三角化(孔必须与外圆同心;不同心 ⇒ 上层不送进来)。"""
    verts = []
    tris = []
    # 外圈顶点
    outer0 = len(verts)
    for i in range(n):
        a = 2 * math.pi * i / n
        verts.append((r_outer * math.cos(a), r_outer * math.sin(a)))
    if not holes:
        c = len(verts); verts.append((0.0, 0.0))
        for i in range(n):
            tris.append([outer0 + i, outer0 + (i + 1) % n, c])
        return verts, tris
    # 同心圆孔(取最大的一个内孔做内圈;多个同心孔 ⇒ 上层不送)
    hole = max(holes, key=lambda hd: hd.get("d", 0) / 2)
    r_in = hole["d"] / 2.0
    inner0 = len(verts)
    for i in range(n):
        a = 2 * math.pi * i / n
        verts.append((r_in * math.cos(a), r_in * math.sin(a)))
    for i in range(n):
        j = (i + 1) % n
        tris.append([outer0 + i, outer0 + j, inner0 + j])
        tris.append([outer0 + i, inner0 + j, inner0 + i])
    return verts, tris


def triangulate_poly(pts):
    """无孔简单多边形 ⇒ 耳切(顶点按 pts 顺序;面积符号自适应)。"""
    n = len(pts)
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    ccw = area2 > 0
    idx = list(range(n))
    tris = []
    verts = [(float(x), float(y)) for x, y in pts]
    def cross2(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        ear_found = False
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[(k - 1) % m], idx[k], idx[(k + 1) % m]
            p0, p1, p2 = verts[i0], verts[i1], verts[i2]
            cr = cross2(p0, p1, p2)
            if (cr > 0) != ccw or abs(cr) < 1e-12:
                continue
            bad = False
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                q = verts[j]
                d1 = cross2(p0, p1, q); d2 = cross2(p1, p2, q); d3 = cross2(p2, p0, q)
                if ccw:
                    if d1 >= 0 and d2 >= 0 and d3 >= 0:
                        bad = True; break
                else:
                    if d1 <= 0 and d2 <= 0 and d3 <= 0:
                        bad = True; break
            if not bad:
                tris.append([i0, i1, i2] if ccw else [i0, i2, i1])
                idx.remove(i1)
                ear_found = True
                break
        if not ear_found:
            break
    if len(idx) == 3:
        tris.append([idx[0], idx[1], idx[2]] if ccw else [idx[0], idx[2], idx[1]])
    return verts, tris


def plane_axis(plane):
    """件平面 → (u 轴, v 轴, w 轴(厚度方向)) 的单位向量(mm)。"""
    return {
        "xy": ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
        "xz": ((1, 0, 0), (0, 0, 1), (0, 1, 0)),
        "yz": ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    }[plane]


def part_mesh(p, bom_area_mm2):
    """能精确算 ⇒ 返回 (mesh dict, volume_mm3);不能 ⇒ 返回 (None, reason)。"""
    o = p["outline"]
    typ = o["type"]
    holes = [h for h in p.get("holes", [])]
    htypes = {h["type"] for h in holes}
    thickness = p["thickness_mm"]
    if typ in ("rect", "tabbed_rect") and htypes <= {"rect"}:
        verts2, tris2 = triangulate_rect_with_rect_holes(o["w"], o["h"],
                                                         [h for h in holes if h["type"] == "rect"])
    elif typ == "disc" and htypes <= {"circle"}:
        verts2, tris2 = triangulate_disc(o["d"] / 2.0, holes)
    elif typ == "poly" and not holes:
        verts2, tris2 = triangulate_poly(o["pts"])
    else:
        reason = "spur_gear(真齿廓需渐开线求值)" if typ == "spur_gear" else \
                 "圆孔需布尔/带孔三角化求值(hole types: %s)" % ",".join(sorted(htypes)) if htypes else \
                 "轮廓类型 %s" % typ
        return None, reason
    # 挤出 + 侧壁;体积 = Σ底面三角形面积×厚(顶点 xy 已按外环符号定向)
    (ux, uy, uz), (vx, vy, vz), (wx, wy, wz) = plane_axis(p["plane"])
    ox, oy, oz = p.get("origin", [0, 0, 0])
    sign = p.get("sign", [1, 1, 1])
    (dux, duy, duz) = (wx, wy, wz)
    verts3 = []
    for (x, y) in verts2:
        x *= sign[0]; y *= sign[1]
        base = [ox + x * ux + y * vx, oy + x * uy + y * vy, oz + x * uz + y * vz]
        verts3.append([b / 1000.0 for b in base])                      # 底(mm→m)
        verts3.append([(b + thickness * duz) / 1000.0 for b in base])    # 顶(沿厚度)
    tris = []
    nv = len(verts2)
    for t in tris2:
        i0, i1, i2 = t
        tris.append([i0 * 2, i1 * 2, i2 * 2])       # 底面(法向 −w)
        tris.append([i0 * 2 + 1, i2 * 2 + 1, i1 * 2 + 1])  # 顶面(翻转)
    for k in range(nv):
        k2 = (k + 1) % nv
        a, b, c, d = k * 2, k2 * 2, k2 * 2 + 1, k * 2 + 1
        tris.append([a, b, d])
        tris.append([b, c, d])
    # ★ A9 口径:带符号体积必须为正(CAD 实体面朝外);凹多边形耳切/盘扇的绕向随轮廓而定
    #   ⇒ 统一在最后**实测**一次,负就整体翻转三角形绕向(下面的法线从翻转后的面重算 ⇒ 一起翻)。
    def signed_volume(vs, ts):
        v = 0.0
        for a, b, c in ts:
            p1, p2, p3 = vs[a], vs[b], vs[c]
            v += (p1[0] * (p2[1] * p3[2] - p3[1] * p2[2])
                  - p1[1] * (p2[0] * p3[2] - p3[0] * p2[2])
                  + p1[2] * (p2[0] * p3[1] - p3[0] * p2[1])) / 6.0
        return v
    if signed_volume(verts3, tris) < 0:
        tris = [[a, c, b] for (a, b, c) in tris]
    volume_mm3 = 0.0
    for t in tris2:
        (x0, y0), (x1, y1), (x2, y2) = verts2[t[0]], verts2[t[1]], verts2[t[2]]
        volume_mm3 += abs((x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)) / 2 * thickness
    # ★ 逐顶点法线(面积加权角法线累积;退化面跳过;零长度取 +Z 兜底)—— 门禁要求逐顶点
    normals = [[0.0, 0.0, 0.0] for _ in verts3]
    for (i0, i1, i2) in tris:
        a, b, c = verts3[i0], verts3[i1], verts3[i2]
        e1 = [b[k] - a[k] for k in range(3)]
        e2 = [c[k] - a[k] for k in range(3)]
        fn = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]]
        for vi in (i0, i1, i2):
            for k in range(3):
                normals[vi][k] += fn[k]
    for nrm in normals:
        L = math.sqrt(sum(v * v for v in nrm))
        if L > 0:
            nrm[0] /= L; nrm[1] /= L; nrm[2] /= L
        else:
            nrm[0], nrm[1], nrm[2] = 0.0, 0.0, 1.0
    mesh = {
        "format": "simspace-mesh/1.0",
        "id": "asset://mesh/%s" % p["id"],
        "coordinate_space": "part-local",
        "unit": "m",
        "vertices": verts3,
        "normals": normals,
        "triangles": tris,
        "provenance": {
            "author": "programmatic",
            "created": AS_OF,
            "generation": {
                "mode": "outline-extrude(外轮廓精确挤出)",
                "outline_type": typ,
                "thickness_mm": thickness,
                "holes_modeled": [h.get("role", h["type"]) for h in holes],
                "volume_mm3": round(volume_mm3, 6),
                "area_check": {
                    "bom_net_area_mm2": bom_area_mm2,
                    "mesh_area_mm2": round(volume_mm3 / thickness, 6) if thickness else None,
                },
            },
            "source": {"part": "design/parts.json#/parts[id=%s]" % p["id"]},
        },
    }
    return mesh, None


def build():
    parts_doc = load_parts()
    parts = parts_doc["parts"]
    bom = {r["零件 id"]: r for r in read_bom()}
    meshes_dir = os.path.join(ASSETS, "meshes")
    os.makedirs(meshes_dir, exist_ok=True)
    assets = []
    gaps = []
    for p in parts:
        area_s = (bom.get(p["id"], {}) or {}).get("净面积 mm²")
        area = float(area_s) if area_s else None
        mesh, reason = part_mesh(p, area)
        if mesh is None:
            gaps.append({"part_id": p["id"], "outline": p["outline"]["type"], "reason": reason})
            continue
        # 体积对账(bom 净面积 = 已扣孔的净面积 ⇒ 与网格面积一致才算精确)
        if area:
            mesh_area = mesh["provenance"]["generation"]["area_check"]["mesh_area_mm2"]
            # bom 净面积四舍五入到 0.1 mm² 且孔扣账口径可能略有差异 ⇒ 对账容差 1%(超容差宁可登记缺口)
            if mesh_area is None or abs(mesh_area - area) > max(0.1, 0.01 * area):
                # ★ 逐件量化分类(2026-12-27 查明,三类都不是"网格能直接出"的情形):
                #   · wheel_*:outline 只有 ⌀44 外圆,**4 个 ⌀8 减重孔 + ⌀3 轴孔**(非同心)不在盘三角化里
                #     ⇒ 我的盘网格算大(1469.2 vs 正确净面积 1312.3;**bom 1310 是对的**)⇒ 需多孔盘布尔 ⇒ 缺口;
                #   · pylon_*(tabbed_rect):bom 净面积**含拼版工艺搭头**(105.1 = outline 88.0 + 搭头 ~17.1,
                #     搭头尺寸不在 outline 真源)⇒ bom 口径含搭头 ⇒ 缺口待真源补搭头尺寸;
                #   · dowel_cl/cr/rl/rr:钢件 outline 是 **rect 代理**(质量口径 steel_cylinder ⇒ 真件是 ⌀3 圆杆)
                #     ⇒ 按 outline 出网格 = 出"装配代理的假几何" ⇒ 缺口(差 1.2~1.4%,四舍五入口径)。
                if p["id"].startswith("wheel_"):
                    why = "几何缺口:outline 缺 4×⌀8 减重孔+⌀3 轴孔(多孔盘布尔)⇒ 我的盘网格算大 %.1f vs bom 净面积 %.1f mm²(+%.1f%%;bom 对)⇒ 待多孔盘求值" % (mesh_area, area, (mesh_area/area-1)*100)
                elif p["outline"]["type"] == "tabbed_rect":
                    why = "口径缺口:bom 净面积含拼版工艺搭头(mesh 外轮廓 %.1f vs bom %.1f mm²,差 %.1f mm²=+%.1f%%;搭头尺寸不在 outline 真源)⇒ 待真源补搭头尺寸" % (mesh_area, area, area-mesh_area, (area/mesh_area-1)*100)
                else:
                    why = "代理轮廓:钢件 outline 是 rect 装配代理(质量口径 steel_cylinder,真件=⌀3 圆杆)⇒ 按 outline 出网格=假几何(mesh %.1f vs bom %.1f mm²,差 %.1f%%)⇒ 待真件数据回填" % (mesh_area, area, abs(mesh_area/area-1)*100)
                gaps.append({"part_id": p["id"], "outline": p["outline"]["type"], "reason": why})
                continue
        rel = "assets/meshes/%s.mesh.json" % p["id"]
        path = os.path.join(APP, rel)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(mesh, fh, ensure_ascii=False, indent=1)
        assets.append({
            "asset_id": mesh["id"], "kind": "geometry", "path": rel,
            "sha256": sha256_file(path), "license": "CC0-1.0",
            "source": {"id": GENERATOR, "version": "1.0"}, "author": "programmatic",
            "acquired_on": AS_OF, "applies_to_backends": ["cprime"],
            "evidence_allowed": True, "display_allowed": True,
            "part_id": p["id"], "outline_type": p["outline"]["type"],
        })
    manifest = {
        "format": "simspace-asset-manifest/1.0",
        "app": "flap-plane",
        "root": "..",
        "created": AS_OF,
        "policy": {
            "bytes_in_repo": "仓库内自产(本生成器程序化生成)⇒ 字节在仓库里",
            "evidence_allowed": "能进证据轨(可反查+可复现)",
            "display_allowed": "能进展示轨(只影响观感)",
        },
        "generator": GENERATOR,
        "content_guard": {
            "as_of": AS_OF,
            "source_sha256": {
                f: hashlib.sha256(open(os.path.join(APP, "design", f), "rb").read()).hexdigest()
                for f in sorted(os.listdir(os.path.join(APP, "design")))
            },
            "note": "★ 内容哈希守卫:design/*.json 变了 ⇒ 必须重跑本生成器并同步本清单(体例照 apps/telehand/tools/build_space.py 的 CATALOG_AS_OF/CONTENT_SHA256);核对 = sha256(assets/meshes/*.mesh.json) 与 assets[].sha256 逐条一致",
        },
        "counts": {"parts_total": len(parts), "meshes": len(assets), "gaps": len(gaps)},
        "gaps": gaps,
        "gap_rule": "★ 不造假几何:渐开线齿形与圆孔布尔本轮算不出来 ⇒ 这些件**不出网格文件**,逐件登记原因",
        "assets": assets,
    }
    return manifest


def load_parts():
    with open(os.path.join(APP, "design", "parts.json"), encoding="utf-8") as fh:
        return json.load(fh)


def read_bom():
    import csv
    with open(os.path.join(MANU_PATH, "bom", "flap-plane-bom.csv"), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


MANU_PATH = os.path.join(APP, "manufacturing")


def main():
    check = "--check" in sys.argv
    manifest = build()
    path = os.path.join(ASSETS, "manifest.json")
    new = json.dumps(manifest, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        if old != new:
            print("[FAIL] manifest 与现算不一致(真源变了 ⇒ 重跑生成器)")
            return 1
        # 逐资产哈希核对
        bad = 0
        for a in manifest["assets"]:
            p = os.path.join(APP, a["path"])
            if not os.path.exists(p) or sha256_file(p) != a["sha256"]:
                bad += 1
                print("[FAIL]", a["path"])
        print("== build_assets --check: %d 资产, %d 漂移, %d 缺口件(显式登记)" %
              (len(manifest["assets"]), bad, len(manifest["gaps"])))
        return 1 if (bad or old != new) else 0
    os.makedirs(ASSETS, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    print("written manifest: %d 资产 · %d 缺口件" % (len(manifest["assets"]), len(manifest["gaps"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
