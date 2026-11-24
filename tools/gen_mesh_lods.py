#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 `simspace-mesh/1.0` 资产生成 **LOD 链**(可选 `lods[]` 段)—— L4-a。

★ 方法:**网格聚类简化**(vertex clustering):顶点按均匀网格吸附合并,
  退化三角面(两个顶点落进同一格)丢弃 ⇒ 三角面数下降、剪影基本保持。
  这是**最朴素的**简化 ⇒ 远距离观感近似;近处仍用主网格(LOD 0)。

★ 格式:顶层不变(= LOD 0 最细);新增 `lods[]`(粗细递增);法线段**不带**
  (LOD 用面法线 ⇒ 远处够用,诚实记录)。

用法:
    python3 tools/gen_mesh_lods.py apps/laser-engraver/assets/meshes/bench.mesh.json
    python3 tools/gen_mesh_lods.py <mesh.json> --levels 2 --ratio 8
"""

import argparse
import hashlib
import json
import sys


def cluster_lod(vertices, triangles, cells):
    """网格聚类简化一格:顶点吸附到 cells³ 网格 ⇒ 合并 ⇒ 丢退化面。"""
    xs = [v[0] for v in vertices]
    ys = [v[1] for v in vertices]
    zs = [v[2] for v in vertices]
    lo = [min(xs), min(ys), min(zs)]
    hi = [max(xs), max(ys), max(zs)]
    size = [hi[i] - lo[i] or 1e-9 for i in range(3)]
    step = [s / cells for s in size]

    def snap(v):
        return tuple(
            min(cells - 1, int((v[i] - lo[i]) / step[i])) for i in range(3)
        )

    remap = {}
    new_vertices = []
    for index, v in enumerate(vertices):
        key = snap(v)
        if key not in remap:
            remap[key] = len(new_vertices)
            new_vertices.append(v)
    new_triangles = []
    for t in triangles:
        a, b, c = (remap[snap(vertices[i])] for i in t)
        if a == b or b == c or a == c:
            continue  # 退化面(顶点合并)⇒ 丢
        if (a, b, c) in new_triangles or (b, c, a) in new_triangles or (c, a, b) in new_triangles:
            continue  # 重复面 ⇒ 丢
        new_triangles.append((a, b, c))
    return new_vertices, new_triangles


def main() -> int:
    parser = argparse.ArgumentParser(description="生成网格 LOD 链")
    parser.add_argument("mesh", help="simspace-mesh/1.0 资产路径")
    parser.add_argument("--levels", type=int, default=2, help="LOD 级数(缺省 2)")
    parser.add_argument("--ratio", type=int, default=12, help="首级网格分箱数(每级 ×2 更粗)")
    args = parser.parse_args()

    doc = json.load(open(args.mesh))
    if "lods" in doc:
        print(f"{args.mesh}:已有 lods[] ⇒ 跳过(先手工删掉再生成)")
        return 1
    vertices = doc["vertices"]
    triangles = [tuple(t) for t in doc["triangles"]]
    base_cells = max(4, int(len(vertices) ** (1 / 3)) * 4)
    lods = []
    cells = max(4, base_cells // args.ratio)
    for level in range(args.levels):
        nv, nt = vertices, triangles
        for _ in range(level + 1):
            nv, nt = cluster_lod(nv, nt, max(2, cells >> level))
        if len(nt) >= len(triangles) * 0.9:
            print(f"  级 {level}:简不动了({len(nt)}/{len(triangles)})⇒ 停止")
            break
        lods.append({"vertices": nv, "triangles": [list(t) for t in nt]})
        print(f"  级 {level}:{len(nv)} 顶点 · {len(nt)} 三角面(主 {len(vertices)}/{len(triangles)})")

    if not lods:
        print(f"{args.mesh}:没能生成更粗的级 ⇒ 不写")
        return 1

    doc["lods"] = [
        {"vertices": lod["vertices"], "triangles": lod["triangles"]} for lod in lods
    ]
    doc["provenance"]["note"] = (
        doc["provenance"].get("note", "") + " · LOD 链由 tools/gen_mesh_lods.py 生成(网格聚类;法线段不带 ⇒ LOD 用面法线)"
    )
    with open(args.mesh, "w") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    digest = hashlib.sha256(open(args.mesh, "rb").read()).hexdigest()
    print(
        f"写了 {args.mesh}:lods {len(lods)} 级 · sha256:{digest[:16]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
