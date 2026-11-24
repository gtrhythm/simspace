#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成一个**示例 glTF 2.0(GLB)**—— 用来证明"资产层能吃行业标准格式"。

★ 造的形状:**带三角加强筋的工字梁**(横梁 `x_beam`)。
  之所以造这个而不是造个盒子:盒子在程序化路径里已经有了 ⇒
  这个件的价值恰恰在于"**盒子做不出来的形状**"(工字截面 + 加强筋)。

★ 只用标准库(struct / json)⇒ 不装包、不联网。
★ 产出:`--out xxx.glb`(GLB 容器:JSON 段 + BIN 段)。

用法:
    python3 tools/gen_sample_gltf.py --out apps/laser-engraver/assets/meshes/x_beam.glb
"""

import argparse
import json
import os
import struct


def add_face(vertices, normals, triangles, quad):
    """加一个四边形(两个三角面)并算面法线。"""
    a, b, c, d = quad
    e1 = [b[i] - a[i] for i in range(3)]
    e2 = [c[i] - a[i] for i in range(3)]
    normal = [
        e1[1] * e2[2] - e1[2] * e2[1],
        e1[2] * e2[0] - e1[0] * e2[2],
        e1[0] * e2[1] - e1[1] * e2[0],
    ]
    length = sum(value * value for value in normal) ** 0.5
    normal = [value / length for value in normal] if length > 1e-12 else [0.0, 0.0, 1.0]
    base = len(vertices)
    for vertex in quad:
        vertices.append(list(vertex))
        normals.append(normal)
    triangles.append([base, base + 1, base + 2])
    triangles.append([base, base + 2, base + 3])


def add_triangle(vertices, normals, triangles, tri):
    a, b, c = tri
    e1 = [b[i] - a[i] for i in range(3)]
    e2 = [c[i] - a[i] for i in range(3)]
    normal = [
        e1[1] * e2[2] - e1[2] * e2[1],
        e1[2] * e2[0] - e1[0] * e2[2],
        e1[0] * e2[1] - e1[1] * e2[0],
    ]
    length = sum(value * value for value in normal) ** 0.5
    normal = [value / length for value in normal] if length > 1e-12 else [0.0, 0.0, 1.0]
    base = len(vertices)
    for vertex in tri:
        vertices.append(list(vertex))
        normals.append(normal)
    triangles.append([base, base + 1, base + 2])


def extrude_profile(vertices, normals, triangles, profile, length, axis="x"):
    """把 2D 轮廓沿轴拉伸 ⇒ 工字截面就是这么来的。"""
    half = length / 2.0

    def place(u, v, w):
        if axis == "x":
            return [w, u, v]
        if axis == "y":
            return [u, w, v]
        return [u, v, w]

    n = len(profile)
    for i in range(n):
        j = (i + 1) % n
        u0, v0 = profile[i]
        u1, v1 = profile[j]
        add_face(
            vertices,
            normals,
            triangles,
            [
                place(u0, v0, -half),
                place(u1, v1, -half),
                place(u1, v1, half),
                place(u0, v0, half),
            ],
        )
    # 两端封口(逐边三角扇)。
    for i in range(1, n - 1):
        add_triangle(
            vertices,
            normals,
            triangles,
            [
                place(profile[0][0], profile[0][1], half),
                place(profile[i][0], profile[i][1], half),
                place(profile[i + 1][0], profile[i + 1][1], half),
            ],
        )
        add_triangle(
            vertices,
            normals,
            triangles,
            [
                place(profile[0][0], profile[0][1], -half),
                place(profile[i + 1][0], profile[i + 1][1], -half),
                place(profile[i][0], profile[i][1], -half),
            ],
        )


def build_beam(length=0.24, height=0.05, width=0.03, web=0.006, flange=0.008):
    """工字截面轮廓(在 y-z 平面)⇒ 沿 x 拉伸。"""
    h = height / 2.0
    w = width / 2.0
    t = web / 2.0
    f = flange
    profile = [
        (-w, -h), (w, -h), (w, -h + f), (t, -h + f),
        (t, h - f), (w, h - f), (w, h), (-w, h),
        (-w, h - f), (-t, h - f), (-t, -h + f), (-w, -h + f),
    ]
    vertices, normals, triangles = [], [], []
    extrude_profile(vertices, normals, triangles, profile, length, axis="x")
    # 两端的**三角加强筋**(盒子做不出来的形状)。
    for sign, x in ((1.0, length / 2.0), (-1.0, -length / 2.0)):
        for direction in (1.0, -1.0):
            add_triangle(
                vertices,
                normals,
                triangles,
                [
                    [x, 0.0, 0.0],
                    [x, direction * w * 0.9, -h + f],
                    [x, direction * w * 0.9, h - f],
                ],
            )
    return vertices, normals, triangles


def write_glb(path, vertices, normals, triangles, name="x_beam"):
    """写成 GLB(JSON 段 + BIN 段)。"""
    positions = b"".join(struct.pack("<3f", *vertex) for vertex in vertices)
    normal_bytes = b"".join(struct.pack("<3f", *normal) for normal in normals)
    indices = b"".join(struct.pack("<3H", *triangle) for triangle in triangles)
    while len(vertices) > 65535:  # 索引不够用(示例件很小,不会到)
        raise SystemExit("示例生成器只支持 65535 顶点以内")
    blob = positions + normal_bytes + indices
    while len(blob) % 4:
        blob += b"\x00"

    def view(offset, length):
        return {"buffer": 0, "byteOffset": offset, "byteLength": length}

    gltf = {
        "asset": {"version": "2.0", "generator": "tools/gen_sample_gltf.py"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": name, "mesh": 0, "translation": [0.0, 0.0, 0.0]}],
        "meshes": [
            {
                "name": name,
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1},
                        "indices": 2,
                        "material": 0,
                        "mode": 4,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "anodized_aluminium",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.62, 0.63, 0.65, 1.0],
                    "metallicFactor": 0.7,
                    "roughnessFactor": 0.35,
                },
            }
        ],
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            view(0, len(positions)),
            view(len(positions), len(normal_bytes)),
            view(len(positions) + len(normal_bytes), len(indices)),
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(vertices),
                "type": "VEC3",
                "min": [min(v[i] for v in vertices) for i in range(3)],
                "max": [max(v[i] for v in vertices) for i in range(3)],
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": len(normals),
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5123,
                "count": len(triangles) * 3,
                "type": "SCALAR",
            },
        ],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(blob)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        fh.write(json_bytes)
        fh.write(struct.pack("<II", len(blob), 0x004E4942))
        fh.write(blob)
    print(f"写了 {path}:{len(vertices)} 顶点 / {len(triangles)} 三角面 / {total} 字节")


def main() -> int:
    parser = argparse.ArgumentParser(description="生成示例 glTF(GLB)")
    parser.add_argument("--out", required=True, help="输出 .glb")
    parser.add_argument("--length", type=float, default=0.24)
    parser.add_argument("--height", type=float, default=0.05)
    parser.add_argument("--width", type=float, default=0.03)
    args = parser.parse_args()
    vertices, normals, triangles = build_beam(args.length, args.height, args.width)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    write_glb(args.out, vertices, normals, triangles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
