#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 **UV 探针网格**(`simspace-mesh/1.0`)—— G3 的"真 UV 映射"测试件。

★ 为什么要有这个件:
  证据轨在用的件(`apps/laser-engraver/assets/meshes/*.mesh.json`)**不能加 UV**
  —— 一旦加了,hero 机位的画面就变 ⇒ 13l 基准图与全部既有机检全红。
  ⇒ UV 相关的测试资产**一律新建**(程序化生成 ⇒ 许可干净)并登记进资产清单。

★ 这个件长什么样:
  · **平板**(XY 平面、法线 +Z)· 16×16 的网格 ⇒ 1152… 具体是 512 个三角面;
  · **UV 绕 Z 轴转了 45°**(u 沿世界 (1,1)/√2 方向、v 沿 (1,−1)/√2 方向)
    ⇒ **盒投影**(u ∝ 世界 x)与**真 UV**(u ∝ 世界 x+y)的方向**不同**
    ⇒ 机检能分辨"图案落在 UV 说的地方"还是"落在盒投影说的地方";
  · UV 跨度 [0.05, 0.95] ⇒ 不碰贴图的**环绕接缝**(采样器按 mod 1 环绕)。

★ 确定性:整数网格 + 解析式 ⇒ 同一份脚本永远生成**同一份字节**。
★ 只用标准库。

用法:
    python3 tools/gen_uv_probe.py --out apps/laser-engraver/assets/meshes/uv_probe.mesh.json
"""

import argparse
import json
import math
import os


def build(size: float, cells: int):
    """平板网格 ⇒ (顶点, 法线, 三角面, UV)。"""
    half = size / 2.0
    step = size / cells
    vertices = []
    normals = []
    uvs = []
    for j in range(cells + 1):
        for i in range(cells + 1):
            x = -half + i * step
            y = -half + j * step
            vertices.append([round(x, 9), round(y, 9), 0.0])
            normals.append([0.0, 0.0, 1.0])
            # ★ UV 绕 45°:u ∝ (x+y)、v ∝ (x−y)⇒ 与盒投影(∝ x、∝ y)方向不同。
            u = 0.05 + 0.9 * ((x + y + size) / (2.0 * size))
            v = 0.05 + 0.9 * ((x - y + size) / (2.0 * size))
            uvs.append([round(u, 9), round(v, 9)])
    triangles = []
    for j in range(cells):
        for i in range(cells):
            a = j * (cells + 1) + i
            b = a + 1
            c = a + (cells + 1)
            d = c + 1
            # ★ 逆时针(法线 +Z 与网格的绕向一致)⇒ 资产体检器的"绕向 vs 法线"项为绿。
            triangles.append([a, b, d])
            triangles.append([a, d, c])
    return vertices, normals, triangles, uvs


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 UV 探针网格")
    parser.add_argument("--out", required=True, help="输出文件(.mesh.json)")
    parser.add_argument("--size", type=float, default=0.2, help="平板边长(米;缺省 0.2)")
    parser.add_argument("--cells", type=int, default=16, help="网格细分数(缺省 16)")
    parser.add_argument("--id", default="asset://mesh/uv_probe", help="资产 id")
    parser.add_argument("--created", default="2026-11-25", help="出处里的创建日期")
    args = parser.parse_args()

    vertices, normals, triangles, uvs = build(args.size, args.cells)
    asset = {
        "format": "simspace-mesh/1.0",
        "id": args.id,
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": vertices,
        "normals": normals,
        "triangles": triangles,
        # ★ **UV 段**(G3):顶点 UV(长度 = 顶点数)⇒ 渲染器按**插值 UV** 采样细节贴图。
        "uvs": uvs,
        "provenance": {
            "kind": "procedural",
            "source": {"id": "meshgen", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": args.created,
            "generator": "tools/gen_uv_probe.py",
            "note": (
                f"G3 UV 探针:平板 {args.size}×{args.size} m · {args.cells}×{args.cells} 网格"
                f" · {len(triangles)} 三角面 · **UV 绕 Z 轴转 45°**(u ∝ x+y、v ∝ x−y)"
                " · UV 跨度 [0.05,0.95](不碰环绕接缝)"
                " · **程序化生成**(许可干净 · 不改任何既有资产)"
            ),
        },
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(asset, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    print(
        f"写了 {args.out}:{len(vertices)} 顶点 / {len(triangles)} 三角面"
        f" · {len(uvs)} 个 UV · {os.path.getsize(args.out)} 字节"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
