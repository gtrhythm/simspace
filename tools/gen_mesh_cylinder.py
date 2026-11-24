#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成**真圆柱**的几何资产(`simspace-mesh/1.0`)—— 程序化生成、可复现、无外部依赖。

★ 为什么要有它:"真几何"是画质的最大瓶颈(现在渲染的是**盒近似**)。
  而 CAD 工具链(build123d/FreeCAD)不在本机 ⇒ 我们先立**资产格式**与**消费路径**:
  资产是**数据**(顶点/三角面),渲染器只负责**消费**它 ⇒ 将来 CAD 产出同样的格式即可接入。

★ 格式:`simspace-mesh/1.0`
  - `vertices`:[[x,y,z], …] —— **件局部坐标**(原点 = 件中心),单位米
  - `triangles`:[[i,j,k], …] —— 顶点下标(逆时针为正面)
  - `provenance`:来路与许可(与材质 DSL / 资产清单同一套口径)

★ 尺寸约定:真源**没有写明** `geom_size_x` 是直径还是半径 ⇒ 这里**显式声明**
  (`diameter_convention: true`),并在出处里写清"观测侧约定"。

用法:
    python3 tools/gen_mesh_cylinder.py --part rotary_table \
        --diameter 0.15 --height 0.03 --segments 64 \
        --out apps/laser-engraver/assets/meshes/rotary_table.mesh.json
"""

import argparse
import json
import math
import os


def cylinder(diameter: float, height: float, segments: int) -> tuple[list, list]:
    """返回一个**居中**的圆柱:侧面(法线朝外)+ 上下端盖。"""
    radius = diameter / 2.0
    half = height / 2.0
    vertices: list[list[float]] = []
    triangles: list[list[int]] = []

    # 侧面:两圈顶点(下圈 / 上圈)
    bottom_start = 0
    for index in range(segments):
        angle = index * 2.0 * math.pi / segments
        vertices.append([radius * math.cos(angle), radius * math.sin(angle), -half])
    top_start = len(vertices)
    for index in range(segments):
        angle = index * 2.0 * math.pi / segments
        vertices.append([radius * math.cos(angle), radius * math.sin(angle), half])

    for index in range(segments):
        nxt = (index + 1) % segments
        b0 = bottom_start + index
        b1 = bottom_start + nxt
        t0 = top_start + index
        t1 = top_start + nxt
        # 侧面(法线朝外):下圈 → 上圈
        triangles.append([b0, t0, t1])
        triangles.append([b0, t1, b1])

    # 下端盖(法线朝 -z):扇形三角化,中心点单独一个顶点
    bottom_center = len(vertices)
    vertices.append([0.0, 0.0, -half])
    for index in range(segments):
        nxt = (index + 1) % segments
        triangles.append([bottom_center, bottom_start + nxt, bottom_start + index])

    # 上端盖(法线朝 +z)
    top_center = len(vertices)
    vertices.append([0.0, 0.0, half])
    for index in range(segments):
        nxt = (index + 1) % segments
        triangles.append([top_center, top_start + index, top_start + nxt])

    return vertices, triangles


def main() -> int:
    parser = argparse.ArgumentParser(description="生成圆柱几何资产")
    parser.add_argument("--part", required=True, help="装配件 id(文件名用它)")
    parser.add_argument("--diameter", type=float, required=True, help="直径(米)")
    parser.add_argument("--height", type=float, required=True, help="高度(米)")
    parser.add_argument("--segments", type=int, default=64, help="圆周分段数")
    parser.add_argument("--created", default="2026-11-21", help="出处里的创建日期")
    parser.add_argument("--out", required=True, help="输出文件路径")
    args = parser.parse_args()

    vertices, triangles = cylinder(args.diameter, args.height, args.segments)
    mesh = {
        "format": "simspace-mesh/1.0",
        "id": f"asset://mesh/{args.part}",
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": [[round(v, 9) for v in point] for point in vertices],
        "triangles": triangles,
        "provenance": {
            "kind": "procedural",
            "source": {"id": "meshgen", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": args.created,
            "note": (
                f"真圆柱:{args.segments} 段 · 直径 {args.diameter} m · 高 {args.height} m;"
                "直径约定由生成器声明(真源未写明 geom_size_x 是直径还是半径)"
            ),
            "diameter_convention": True,
        },
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(mesh, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(
        f"写了 {args.out}:{len(vertices)} 顶点 / {len(triangles)} 三角面"
        f"(直径 {args.diameter} m · 高 {args.height} m · {args.segments} 段)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
