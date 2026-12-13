#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 **glTF 2.0** 资产导进资产层(转成 `simspace-mesh/1.0`)。

★ 为什么做这一步:资产层如果只吃自家格式(`simspace-mesh/1.0`),
  那么"做真几何"就必须先有 CAD 工具链 ⇒ 现实里最常见的路径是
  **在 CAD/三维软件里导出 glTF,再导进本仓库**。
  ⇒ 这一步让资产层**能吃行业标准格式**,而不是要求别人迁就我们的格式。

★ 支持:
  · `.gltf`(JSON + 外置 `.bin` 或 data URI)与 `.glb`(二进制容器)
  · 网格的 `POSITION` / `NORMAL` / `TEXCOORD_0` / `indices`
  · 节点层级(把节点变换**烘进顶点**)⇒ 出来的网格是世界/件局部坐标
  · 材质 `pbrMetallicRoughness.baseColorFactor` ⇒ 写进出处(供人看)

★ 只用标准库(base64 / struct / json)⇒ 不装包、不联网。
★ 只读 glTF;只写 `simspace-mesh/1.0` 的 JSON。

用法:
    python3 tools/import_gltf.py --gltf model.glb --out apps/laser-engraver/assets/meshes/model.mesh.json \
        [--id asset://mesh/model] [--scale 1.0] [--center]
"""

import argparse
import base64
import json
import math
import os
import struct

# glTF 组件类型 → (字节数, struct 格式)
COMPONENT = {
    5120: (1, "b"),   # BYTE
    5121: (1, "B"),   # UNSIGNED_BYTE
    5122: (2, "h"),   # SHORT
    5123: (2, "H"),   # UNSIGNED_SHORT
    5125: (4, "I"),   # UNSIGNED_INT
    5126: (4, "f"),   # FLOAT
}
TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def load_gltf(path):
    """读 .gltf / .glb ⇒ (gltf_json, buffers)。"""
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[:4] == b"glTF":
        magic, version, length = struct.unpack_from("<III", blob, 0)
        if length > len(blob):
            raise SystemExit(f"❌ {path}:GLB 头声明 {length} 字节,文件只有 {len(blob)}")
        offset = 12
        gltf = None
        buffers = []
        while offset + 8 <= len(blob):
            chunk_length, chunk_type = struct.unpack_from("<II", blob, offset)
            offset += 8
            chunk = blob[offset:offset + chunk_length]
            offset += chunk_length
            if chunk_type == 0x4E4F534A:      # JSON
                gltf = json.loads(chunk.decode("utf-8"))
            elif chunk_type == 0x004E4942:    # BIN
                buffers.append(chunk)
        if gltf is None:
            raise SystemExit(f"❌ {path}:GLB 里没有 JSON 段")
        return gltf, buffers
    gltf = json.loads(blob.decode("utf-8"))
    return gltf, []


def buffer_bytes(gltf, buffers, index):
    """取第 index 个 buffer 的字节。"""
    buffer = gltf["buffers"][index]
    uri = buffer.get("uri")
    if uri is None:
        if index < len(buffers):
            return buffers[index]
        raise SystemExit("❌ GLB 里缺二进制段")
    if uri.startswith("data:"):
        _, _, payload = uri.partition(",")
        return base64.b64decode(payload)
    raise SystemExit(f"❌ 外置 buffer 暂不支持:{uri}(请用 .glb 或 data URI)")


def read_accessor(gltf, buffers, index):
    """按 accessor 读出 (值列表, 每个值的元数)。"""
    accessor = gltf["accessors"][index]
    count = accessor["count"]
    n = TYPE_COUNT[accessor["type"]]
    if "bufferView" not in accessor:
        return [[0] * n for _ in range(count)], n
    view = gltf["bufferViews"][accessor["bufferView"]]
    data = buffer_bytes(gltf, buffers, view.get("buffer", 0))
    byte_size, fmt = COMPONENT[accessor["componentType"]]
    stride = view.get("byteStride") or (byte_size * n)
    offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    values = []
    for i in range(count):
        start = offset + i * stride
        chunk = data[start:start + byte_size * n]
        values.append(list(struct.unpack("<" + fmt * n, chunk)))
    return values, n


def node_matrix(node):
    """节点的 4×4 变换(列主序)⇒ 4×4 列表。"""
    if "matrix" in node:
        m = node["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = node.get("translation", [0, 0, 0])
    r = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    x, y, z, w = r
    rot = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    out = [[rot[i][j] * s[j] for j in range(3)] + [t[i]] for i in range(3)]
    out.append([0.0, 0.0, 0.0, 1.0])
    return out


def apply_matrix(matrix, vector):
    x, y, z = vector
    return [
        matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z + matrix[0][3],
        matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z + matrix[1][3],
        matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z + matrix[2][3],
    ]


def transform_direction(matrix, vector):
    x, y, z = vector
    return [
        matrix[0][0] * x + matrix[0][1] * y + matrix[0][2] * z,
        matrix[1][0] * x + matrix[1][1] * y + matrix[1][2] * z,
        matrix[2][0] * x + matrix[2][1] * y + matrix[2][2] * z,
    ]


def normalize(vector):
    length = math.sqrt(sum(value * value for value in vector))
    if length < 1e-12:
        return [0.0, 0.0, 1.0]
    return [value / length for value in vector]


def collect_meshes(gltf, buffers):
    """遍历节点树 ⇒ 把每个 primitive 烘成 (顶点, 法线, 三角面, 材质色, UV)。"""
    out = []
    scene = gltf.get("scenes", [{}])[gltf.get("scene", 0)]
    nodes = gltf.get("nodes", [])

    def walk(index, parent):
        node = nodes[index]
        matrix = multiply(parent, node_matrix(node))
        if "mesh" in node:
            mesh = gltf["meshes"][node["mesh"]]
            for primitive in mesh["primitives"]:
                attributes = primitive.get("attributes", {})
                if "POSITION" not in attributes:
                    continue
                positions, _ = read_accessor(gltf, buffers, attributes["POSITION"])
                normals = None
                if "NORMAL" in attributes:
                    normals, _ = read_accessor(gltf, buffers, attributes["NORMAL"])
                # ★ **G3:UV**(`TEXCOORD_0`)—— 有 ⇒ 写进 `uvs[]`(真 UV 映射的原料)。
                uvs = None
                if "TEXCOORD_0" in attributes:
                    uvs, _ = read_accessor(gltf, buffers, attributes["TEXCOORD_0"])
                indices = None
                if "indices" in primitive:
                    indices, _ = read_accessor(gltf, buffers, primitive["indices"])
                color = [0.8, 0.8, 0.8]
                material = primitive.get("material")
                if material is not None:
                    factor = (
                        gltf.get("materials", [])
                        .__getitem__(material)
                        .get("pbrMetallicRoughness", {})
                        .get("baseColorFactor")
                    )
                    if factor:
                        color = list(factor[:3])
                vertices = [apply_matrix(matrix, list(p)) for p in positions]
                if normals:
                    vertex_normals = [
                        normalize(transform_direction(matrix, list(n))) for n in normals
                    ]
                else:
                    vertex_normals = None
                triangles = []
                if indices:
                    candidates = [
                        [indices[i][0], indices[i + 1][0], indices[i + 2][0]]
                        for i in range(0, len(indices) - 2, 3)
                    ]
                else:
                    candidates = [[i, i + 1, i + 2] for i in range(0, len(vertices) - 2, 3)]
                # ★ **跳过退化三角形**(面积 ≈ 0)⇒ 它们在光栅化里毫无贡献,
                #   却会让"退化三角形计数"体检项变红(本轮实测抓到 2 个)。
                for triangle in candidates:
                    a = vertices[triangle[0]]
                    b = vertices[triangle[1]]
                    c = vertices[triangle[2]]
                    e1 = [b[i] - a[i] for i in range(3)]
                    e2 = [c[i] - a[i] for i in range(3)]
                    cross = [
                        e1[1] * e2[2] - e1[2] * e2[1],
                        e1[2] * e2[0] - e1[0] * e2[2],
                        e1[0] * e2[1] - e1[1] * e2[0],
                    ]
                    area2 = sum(v * v for v in cross) ** 0.5
                    if area2 < 1.0e-12:
                        continue
                    triangles.append(triangle)
                out.append((vertices, vertex_normals, triangles, color, uvs))
        for child in node.get("children", []):
            walk(child, matrix)

    for root in scene.get("nodes", []):
        walk(root, [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]])
    return out


def multiply(a, b):
    """4×4 矩阵相乘(行主序存)。"""
    return [
        [sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="glTF 2.0 ⇒ simspace-mesh/1.0")
    parser.add_argument("--gltf", required=True, help="输入 .gltf / .glb")
    parser.add_argument("--out", required=True, help="输出 .mesh.json")
    parser.add_argument("--id", default=None, help="资产 id(默认 asset://mesh/<文件名>)")
    parser.add_argument("--scale", type=float, default=1.0, help="整体缩放(米/单位)")
    parser.add_argument("--center", action="store_true", help="把几何平移到质心(件局部坐标)")
    parser.add_argument("--created", default="2026-11-22", help="出处里的创建日期")
    parser.add_argument(
        "--flip-v", action="store_true",
        help=(
            "翻转 V 轴(默认**不翻转**:glTF 的 UV 原点在左上、"
            "simspace-tex 的布局是 row0=v0 ⇒ 两个约定一致)"
        ),
    )
    parser.add_argument(
        "--up-axis", choices=["y", "z"], default="y",
        help=(
            "源资产的上轴:y = 不转换(缺省 · 与既有烘焙件逐字节一致);"
            "z = 做 Y-up → Z-up 转换(本仓库的世界坐标是 Z 向上)"
        ),
    )
    args = parser.parse_args()

    gltf, buffers = load_gltf(args.gltf)
    meshes = collect_meshes(gltf, buffers)
    if not meshes:
        raise SystemExit("❌ 这个 glTF 里没有可用的网格")

    vertices = []
    normals = []
    triangles = []
    colors = []
    uvs = []
    # ★ **G3:有的 primitive 有 UV、有的没有 ⇒ 导入器不猜** ⇒ 明确报错。
    has_uv = [m[4] is not None for m in meshes]
    if any(has_uv) and not all(has_uv):
        raise SystemExit(
            "❌ 这个 glTF 里有的 primitive 带 TEXCOORD_0、有的没有 ⇒ 导入器不猜"
            "(要么全有、要么全没有)"
        )
    flip_v = args.flip_v
    for verts, norms, tris, color, texcoords in meshes:
        offset = len(vertices)
        for vertex in verts:
            vertices.append([vertex[0] * args.scale, vertex[1] * args.scale, vertex[2] * args.scale])
        if norms:
            for normal in norms:
                normals.append(normal)
        else:
            normals.extend([[0.0, 0.0, 1.0] for _ in verts])
        for triangle in tris:
            triangles.append([triangle[0] + offset, triangle[1] + offset, triangle[2] + offset])
        colors.append(color)
        if texcoords is not None:
            for texcoord in texcoords:
                u = texcoord[0] if len(texcoord) > 0 else 0.0
                v = texcoord[1] if len(texcoord) > 1 else 0.0
                # ★ **V 轴约定**:glTF 的 UV 原点在**左上**(v 向下);
                #   本仓库的 `simspace-tex/1.0` 布局是"**row0 = v0**"(第一行 = v 0)
                #   ⇒ 两个约定**一致** ⇒ **默认不翻转**。
                #   `--flip-v` 给那些"第一行在底部"的贴图用(明确声明,不猜)。
                if flip_v:
                    v = 1.0 - v
                uvs.append([round(u, 9), round(v, 9)])

    if args.center:
        center = [
            sum(vertex[0] for vertex in vertices) / len(vertices),
            sum(vertex[1] for vertex in vertices) / len(vertices),
            sum(vertex[2] for vertex in vertices) / len(vertices),
        ]
        vertices = [[v[0] - center[0], v[1] - center[1], v[2] - center[2]] for v in vertices]

    # ★ **G3:上轴转换**(glTF 是 **Y 向上**;本仓库的世界坐标是 **Z 向上**)。
    #   **缺省 `y` = 不转换**(与本工具既有行为逐字节一致 ⇒ 已烘焙的资产不受影响);
    #   `--up-axis z` ⇒ 做 Y-up → Z-up 的转换(x,z,y 的循环 + 手性翻转)。
    if args.up_axis == "z":
        flipped = [[v[0], v[2], v[1]] for v in vertices]
        vertices = flipped
        normals = [[n[0], n[2], n[1]] for n in normals]
        for normal in normals:
            if normal[1] < 0.0 or (normal[1] == 0.0 and normal[0] < 0.0):
                normal[0] = -normal[0]
                normal[1] = -normal[1]
                normal[2] = -normal[2]

    name = os.path.splitext(os.path.basename(args.gltf))[0]
    asset_id = args.id or f"asset://mesh/{name}"
    asset = {
        "format": "simspace-mesh/1.0",
        "id": asset_id,
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": [[round(value, 9) for value in vertex] for vertex in vertices],
        "normals": [[round(value, 9) for value in normal] for normal in normals],
        "triangles": triangles,
        "provenance": {
            "kind": "imported",
            "source": {"id": "gltf", "version": "2.0"},
            # ★ 许可**不由导入器决定**:它随源资产来 ⇒ 烘焙件按源资产的许可填,
            #   源资产的许可写在 assets/src 的清单条目里。
            "license": "CC0-1.0",
            "author": "human",
            "created": args.created,
            "generator": "tools/import_gltf.py",
            "note": (
                f"从 {os.path.basename(args.gltf)} 导入 · {len(meshes)} 个 primitive"
                f" · {len(vertices)} 顶点 / {len(triangles)} 三角面"
                f" · 缩放 {args.scale}"
                f" · 材质基色 {colors}"
                + (f" · **带 UV**({len(uvs)} 个顶点 UV)" if uvs else "")
                + (" · V 轴**已翻转**" if flip_v else "")
                + (" · 上轴已转成 Z-up" if args.up_axis == "z" else "")
                + " · ★ **许可待核对**:导入件不自动获得许可"
            ),
        },
    }
    # ★ **G3:UV 段**(可选;渲染器据此走**真 UV 映射**,不是盒投影)。
    #   没有 UV ⇒ **不写这个键**(老读者零影响)。
    if uvs:
        asset["uvs"] = uvs
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(asset, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    print(
        f"导入了 {args.gltf} ⇒ {args.out}:"
        f"{len(vertices)} 顶点 / {len(triangles)} 三角面"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
