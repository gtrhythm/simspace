#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**参考渲染器那一侧**(观测侧)—— 用 **Mitsuba 3** 渲我们的标准测试场景。

★ **纪律(路线图 G8 的核心)**:
  - Mitsuba 是 **BSD-3-Clause** 的第三方实现 ⇒ **只在本机观测侧跑**
    (装在 `/tmp` 的 venv 里)⇒ **不进仓库、不进运行时、内核零依赖不破**;
  - 本脚本**只读**我们这一侧的场景文件(空间定义 / 视觉映射 / 材质 DSL / 网格)
    ⇒ **几何、材质、光、相机在两侧是同一份数据** ⇒ 等价性由**构造**保证,
    不是"两边各写一遍、hope 差不多";
  - 输出的**参考图**若要进仓库 ⇒ 按 `docs/design/asset-sources-and-license-manifest.md`
    登记("由 mitsuba 3.9.1 生成 · BSD-3-Clause")。

★ **用法**(必须在装了 mitsuba 的 venv 里跑):
    /tmp/g8-mitsuba-venv/bin/python tools/g8_mitsuba_render.py \
        --scene apps/benchmark/scenes/cornell_box --out /tmp/g8ref/cornell_box \
        --spp 256 --exposure 4.0

★ 产物:
    linear.pfm   线性 float32(PFM · 行序自下而上)—— 数值层面对比用
    linear.exr   **标准 OpenEXR**(裸容器 · 未压缩 · float32)—— 给我们的读侧用
    meta.json    这一侧的参数(视场/采样数/光强口径/材质映射)⇒ 报告里逐项列出来
"""

import argparse
import json
import math
import os
import struct
import sys

try:
    import mitsuba as mi
    import numpy as np
except ImportError as error:  # pragma: no cover - 观测侧的环境问题
    raise SystemExit(
        "❌ 这个脚本必须在装了 mitsuba 的观测侧 venv 里跑(装法见 "
        "`docs/design/goal-ledger.md` §3.29):%s" % error
    )


# =============================================================================
# 一、读我们这一侧的场景文件
# =============================================================================

def srgb_to_linear(value):
    value = max(0.0, min(1.0, value))
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_materials(scene_dir):
    """材质 DSL 目录 ⇒ `{part_id: 材质}`(按 `bindings` 绑到件)。"""
    out = {}
    material_dir = os.path.join(scene_dir, "materials")
    if not os.path.isdir(material_dir):
        return out
    for name in sorted(os.listdir(material_dir)):
        if not name.endswith(".json"):
            continue
        data = load_json(os.path.join(material_dir, name))
        base = data.get("base", {})
        for part_id in data.get("bindings", []):
            out[part_id] = base
    return out


def box_triangles(center, size):
    """★ **与我们渲染器的盒完全一致**(12 个三角面 · 同样的角点顺序)。

    (渲染器的盒 = `corners()` + `triangles()`;这里逐字复刻 ⇒ 几何逐点相同。)
    """
    (x, y, z) = (
        center[0] - size[0] / 2.0,
        center[1] - size[1] / 2.0,
        center[2] - size[2] / 2.0,
    )
    (sx, sy, sz) = (size[0], size[1], size[2])
    p = [
        [x, y, z],
        [x + sx, y, z],
        [x + sx, y + sy, z],
        [x, y + sy, z],
        [x, y, z + sz],
        [x + sx, y, z + sz],
        [x + sx, y + sy, z + sz],
        [x, y + sy, z + sz],
    ]
    faces = [
        [0, 3, 2, 1],  # 底
        [4, 5, 6, 7],  # 顶
        [0, 1, 5, 4],  # 前(y0)
        [1, 2, 6, 5],  # 右(x1)
        [2, 3, 7, 6],  # 后(y1)
        [3, 0, 4, 7],  # 左(x0)
    ]
    triangles = []
    for f in faces:
        (a, b, c, d) = (p[f[0]], p[f[1]], p[f[2]], p[f[3]])
        triangles.append([a, b, c])
        triangles.append([a, c, d])
    return triangles


def mesh_triangles(mesh_path, center):
    """网格资产(`simspace-mesh/1.0`)⇒ (顶点 · 三角面 · 法线)(平移到件中心 · 与渲染器同一口径)。

    ★ **顶点是共享的**(不像盒那样每个三角面各写三个顶点)——
    ★ **G8.5 修的坑**:旧写法把每个三角面的三个顶点**各写一遍**
      ⇒ UV 球的极点出现**重复顶点** ⇒ 参考渲染器算顶点法线时报
      "**252 invalid vertices**" ⇒ 那一版的参考帧**整幅是黑的**(静默失败!)
      ⇒ 对拍数字全失真。⇒ 现在**共享顶点 + 直接带法线**。
    """
    data = load_json(mesh_path)
    vertices = data["vertices"]
    normals = data.get("normals") or [[0.0, 0.0, 1.0] for _ in vertices]
    shifted = [[vertices[i][k] + center[k] for k in range(3)] for i in range(len(vertices))]
    triangles = [list(tri) for tri in data["triangles"]]
    return shifted, triangles, normals


def write_ply(path, vertices, faces, normals=None):
    """把(共享顶点 · 三角面)写成 **PLY**(Mitsuba 的 `ply` 形状能直接读)。

    ★ 带**顶点法线**(有就给)⇒ 参考渲染器不用自己算 ⇒ 不会出
    "computed vertex normals (N invalid vertices!)" ⇒ 也不会静默渲成全黑。
    """
    lines = [
        "ply",
        "format ascii 1.0",
        "element vertex %d" % len(vertices),
        "property float x",
        "property float y",
        "property float z",
    ]
    if normals:
        lines += ["property float nx", "property float ny", "property float nz"]
    lines += [
        "element face %d" % len(faces),
        "property list uchar int vertex_indices",
        "end_header",
    ]
    for index, vertex in enumerate(vertices):
        row = ["%.17g" % value for value in vertex]
        if normals:
            row += ["%.17g" % value for value in normals[index]]
        lines.append(" ".join(row))
    for face in faces:
        lines.append("3 %d %d %d" % tuple(face))
    with open(path, "w", encoding="ascii") as fh:
        fh.write("\n".join(lines) + "\n")


# =============================================================================
# 二、材质映射(我们这一侧的口径 ⇒ 参考渲染器那一侧)
# =============================================================================

def bsdf_for(part_color, material):
    """我们这一侧的件色 + 材质 DSL ⇒ Mitsuba 的 BSDF。

    ★ 映射表(等价性表的一部分):
      · 反照率:我们用**件色**(视觉映射表的 `color`,sRGB)经 sRGB 解码;
        参考渲染器直接吃**线性**值 ⇒ 这里解码后给它;
      · 粗糙度:`alpha = roughness²`(两边同一约定);
      · 金属度:metallic ∈ {0,1};
      · 透射:我们这一侧是**屏幕空间近似**(诚实边界)⇒ 对面用真 `roughglass`;
      · 清漆:我们这一侧是"第二层 GGX · F0=0.04"(单次散射近似)
        ⇒ 对面用 `principled` 的 coat(同样的 F0=0.04 · 同样的粗糙度约定)。
    """
    base = [srgb_to_linear(c) for c in part_color]
    roughness = float(material.get("roughness", 0.5))
    metallic = float(material.get("metallic", 0.0))
    transmission = float(material.get("transmission", 0.0) or 0.0)
    ior = float(material.get("ior", 1.5) or 1.5)
    clearcoat = float(material.get("clearcoat", 0.0) or 0.0)
    clearcoat_roughness = float(material.get("clearcoat_roughness", 0.12) or 0.12)
    def rgb(values):
        # ★ Mitsuba 的颜色是**纹理**(不是裸数组)⇒ 显式包成 `rgb` 纹理。
        return {"type": "rgb", "value": [float(v) for v in values]}

    if transmission > 0.0:
        # ★ Mitsuba 3.9 的**粗糙电介质**插件叫 `roughdielectric`(不是 `roughglass`)
        #   ⇒ 参数只有 `alpha`(GGX 的 alpha = roughness²)与 `eta`(折射率比)。
        return {
            "type": "roughdielectric",
            "alpha": max(roughness * roughness, 1.0e-4),
            # ★ 折射率给的是**内/外**两个(外 = 空气 = 1.0);`eta` 是派生量(不能直接给)。
            "int_ior": ior,
            "ext_ior": 1.0,
        }
    out = {
        "type": "principled",
        "base_color": rgb(base),
        "metallic": metallic,
        "roughness": roughness,
        # ★ F0 = 0.08 × specular ⇒ specular = 0.5 ⇒ F0 = 0.04(与我们这一侧同口径)。
        "specular": 0.5,
        "anisotropic": 0.0,
        "sheen": 0.0,
    }
    if clearcoat > 0.0:
        # ★ Mitsuba 的清漆参数是**光泽度**(`clearcoat_gloss`)而不是粗糙度
        #   ⇒ 换算:gloss = 1 − roughness。
        out["clearcoat"] = clearcoat
        out["clearcoat_gloss"] = max(0.0, min(1.0, 1.0 - clearcoat_roughness))
    return out


# =============================================================================
# 三、产物写盘(PFM / 标准 OpenEXR)
# =============================================================================

def write_pfm(path, image):
    """`image` = (H, W, 3) float32 · 行序**自上而下** ⇒ PFM 要自下而上。"""
    height, width = image.shape[0], image.shape[1]
    flipped = np.flipud(image)
    with open(path, "wb") as fh:
        fh.write(b"PF\n%d %d\n-1.0\n" % (width, height))
        fh.write(np.ascontiguousarray(flipped, dtype="<f4").tobytes())


def write_exr_standard(path, image):
    """**标准 OpenEXR**(裸容器 · 未压缩 · float32 · 通道 B/G/R)。

    ★ 为什么要自己写:参考渲染器(Mitsuba)写的是 **PIZ 压缩**的 EXR
      ⇒ 我们的读侧(未压缩)读不了 ⇒ 观测侧在这里做一次**无损重写**
      (数值不变 · 只换容器与压缩方式)⇒ 这就是"G5 边界④"里写明的那个限制。
    """
    height, width = image.shape[0], image.shape[1]
    chunks = [bytes([0x76, 0x2F, 0x31, 0x01]), struct.pack("<I", 2)]

    def attribute(name, kind, payload):
        return name.encode() + b"\x00" + kind.encode() + b"\x00" + struct.pack("<I", len(payload)) + payload

    channels = b""
    for name in ("B", "G", "R"):
        channels += name.encode() + b"\x00" + struct.pack("<iIii", 2, 0, 1, 1)
    chunks.append(attribute("channels", "chlist", channels))
    chunks.append(attribute("compression", "compression", bytes([0])))
    window = struct.pack("<4i", 0, 0, width - 1, height - 1)
    chunks.append(attribute("dataWindow", "box2i", window))
    chunks.append(attribute("displayWindow", "box2i", window))
    chunks.append(attribute("lineOrder", "lineOrder", bytes([0])))
    chunks.append(attribute("pixelAspectRatio", "float", struct.pack("<f", 1.0)))
    chunks.append(attribute("screenWindowCenter", "v2f", struct.pack("<2f", 0.0, 0.0)))
    chunks.append(attribute("screenWindowWidth", "float", struct.pack("<f", 1.0)))
    chunks.append(b"\x00")
    table_position = sum(len(chunk) for chunk in chunks)
    chunks.append(b"\x00" * (8 * height))
    offsets = []
    body = b""
    for row in range(height):
        offsets.append(table_position + 8 * height + len(body))
        block = struct.pack("<i", row)
        block += struct.pack("<i", width * 3 * 4)
        for channel in (2, 1, 0):  # B, G, R
            block += np.ascontiguousarray(image[row, :, channel], dtype="<f4").tobytes()
        body += block
    chunks.append(body)
    table = b"".join(struct.pack("<Q", offset) for offset in offsets)
    with open(path, "wb") as fh:
        fh.write(b"".join(chunks[:len(chunks) - 1]) + table + body)


# =============================================================================
# 四、渲染
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="用 Mitsuba 渲我们的标准测试场景(观测侧)")
    parser.add_argument("--scene", required=True, help="场景目录(apps/benchmark/scenes/<名字>)")
    parser.add_argument("--out", required=True, help="输出目录")
    parser.add_argument("--spp", type=int, default=256, help="每像素样本数")
    parser.add_argument("--max-depth", type=int, default=6, help="路径最大深度")
    parser.add_argument("--exposure", type=float, default=4.0, help="曝光(线性域乘子)")
    parser.add_argument("--resolution", default=None, help="WxH(缺省用相机内参)")
    parser.add_argument("--threads", type=int, default=0, help="线程数(0 = 全部)")
    parser.add_argument("--light-dir", default=None,
                        help="★ **有效光向覆盖**(x,y,z)=我们这一侧**实际用的**光向。"
                             "我们这一侧的渲染器目前**不消费**视觉映射表里 `lights[].direction`"
                             "(声明-消费缺口)⇒ 参考那一侧若照抄声明就会与实际光向不同 ⇒ "
                             "对拍时把**我们这一侧出处的 `light_dir`** 传进来 ⇒ 两边同一份光。")
    parser.add_argument("--light-irradiance", type=float, default=None,
                        help="★ 平行光的**辐照度**(覆盖视觉映射表里的 `intensity`)。")
    args = parser.parse_args()

    scene_dir = args.scene
    space = load_json(os.path.join(scene_dir, "space.json"))
    visual = load_json(os.path.join(scene_dir, "visual-map.json"))
    shots = load_json(os.path.join(scene_dir, "shots.json"))
    materials = load_materials(scene_dir)

    camera_member = None
    for member in space["members"]:
        if member["id"] == "camera":
            camera_member = member
    if camera_member is None:
        raise SystemExit("❌ 空间定义里没有 camera 成员")
    attrs = camera_member.get("attrs", {})

    def attr_value(name):
        return float(attrs[name]["value"])

    width = int(attr_value("resolution_x_px"))
    height = int(attr_value("resolution_y_px"))
    if args.resolution:
        width, height = (int(v) for v in args.resolution.lower().split("x"))
    pixel_size_m = attr_value("pixel_size_um") * 1.0e-6
    focal_len_m = attr_value("lens_focal_len")
    focal_px = focal_len_m / pixel_size_m
    # ★ 视场:与针孔内参一一对应(水平全角)。
    fov_x_deg = 2.0 * math.degrees(math.atan((width / 2.0) / focal_px))

    shot_name = list(shots["shots"].keys())[0]
    shot = shots["shots"][shot_name]["camera"]
    eye = shot["eye"]
    target = shot["target"]
    up = shot["up"]

    mi.set_variant("scalar_rgb")
    if args.threads > 0:
        mi.set_thread_count(args.threads)

    scene = {
        "type": "scene",
        "integrator": {"type": "path", "max_depth": args.max_depth},
        "sensor": {
            "type": "perspective",
            "fov": fov_x_deg,
            "fov_axis": "x",
            "near_clip": 0.01,
            "far_clip": 100.0,
            "film": {
                "type": "hdrfilm",
                "width": width,
                "height": height,
                "pixel_format": "rgb",
                "component_format": "float32",
                "rfilter": {"type": "box"},
            },
            "to_world": mi.ScalarTransform4f().look_at(
                origin=mi.ScalarPoint3f(eye), target=mi.ScalarPoint3f(target), up=mi.ScalarVector3f(up)
            ),
        },
    }

    work = os.path.join(args.out, "ply")
    os.makedirs(work, exist_ok=True)
    mesh_dir = os.path.normpath(os.path.join(scene_dir, "..", "..", "assets", "meshes"))
    notes = []
    for entry in visual["parts"]:
        part_id = entry["part_id"]
        size = entry.get("size") or [0.0, 0.0, 0.0]
        offset = entry.get("offset") or [0.0, 0.0, 0.0]
        anchor = entry.get("anchor", "center")
        if anchor == "base":
            center = [offset[0], offset[1], offset[2] + size[2] / 2.0]
        else:
            center = list(offset)
        mesh_path = os.path.join(mesh_dir, part_id + ".mesh.json")
        if os.path.isfile(mesh_path):
            vertices, faces, normals = mesh_triangles(mesh_path, center)
            triangles = [
                [vertices[f[0]], vertices[f[1]], vertices[f[2]]] for f in faces
            ]
            ply_payload = (vertices, faces, normals)
            source = "网格资产:" + os.path.basename(mesh_path)
        else:
            triangles = box_triangles(center, size)
            # ★ 盒也用**共享顶点**写(每个角点一份)⇒ 参考渲染器算面法线时不会有重复顶点。
            # ★ **盒用"每个三角面各写三个顶点"** ⇒ 参考渲染器算出来的是**面法线**
            #   (平直着色)⇒ 与我们这一侧对盒的**面法线**同一口径。
            #   (若共享顶点 ⇒ 参考渲染器会算**平均顶点法线**⇒ 盒子被"磨圆" ⇒ 能量与形状都变。)
            box_vertices = []
            box_faces = []
            for tri in triangles:
                base = len(box_vertices)
                for point in tri:
                    box_vertices.append(list(point))
                box_faces.append((base, base + 1, base + 2))
            ply_payload = (box_vertices, box_faces, None)
            source = "盒(12 三角面 · 与渲染器同一套角点)"
        ply_path = os.path.join(work, part_id + ".ply")
        write_ply(ply_path, *ply_payload)
        material = materials.get(part_id, {})
        scene[part_id] = {
            "type": "ply",
            "filename": ply_path,
            "bsdf": bsdf_for(entry.get("color") or [0.5, 0.5, 0.5], material),
        }
        notes.append({
            "part_id": part_id,
            "center": center,
            "size": size,
            "triangles": len(triangles),
            "geometry_source": source,
            "material": material,
        })

    for light in visual.get("lights", []):
        if light.get("kind") != "directional":
            continue
        direction = light["direction"]
        if args.light_dir:
            direction = [float(v) for v in args.light_dir.split(",")]
        irradiance = float(light["intensity"])
        if args.light_irradiance is not None:
            irradiance = float(args.light_irradiance)
        scene["light_" + light["id"]] = {
            "type": "directional",
            # ★ Mitsuba 的 `direction` = 光**传播**的方向 ⇒ 取我们那一侧的**反方向**。
            "direction": [-direction[0], -direction[1], -direction[2]],
            # ★ `directional` 只有 `irradiance`(没有 radiance)⇒ 颜色折进辐照度。
            #   (我们这一侧的白光是 (1,1,1)⇒ 折进去不改变数值。)
            "irradiance": {
                "type": "rgb",
                "value": [
                    irradiance * float(c)
                    for c in light.get("color", [1.0, 1.0, 1.0])
                ],
            },
        }

    os.makedirs(args.out, exist_ok=True)
    loaded = mi.load_dict(scene)
    image = mi.render(loaded, spp=args.spp)
    array = np.array(image)
    if array.ndim != 3 or array.shape[2] != 3:
        raise SystemExit("❌ 渲染结果形状不对:%r" % (array.shape,))
    write_pfm(os.path.join(args.out, "linear.pfm"), array)
    write_exr_standard(os.path.join(args.out, "linear.exr"), array)
    meta = {
        "renderer": "mitsuba",
        "mitsuba_version": mi.__version__,
        "variant": "scalar_rgb",
        "scene": os.path.basename(scene_dir.rstrip("/")),
        "spp": args.spp,
        "max_depth": args.max_depth,
        "width": width,
        "height": height,
        "fov_x_deg": fov_x_deg,
        "focal_px": focal_px,
        "eye": eye,
        "target": target,
        "up": up,
        "exposure": args.exposure,
        "light_override": {
            "direction": args.light_dir,
            "irradiance": args.light_irradiance,
            "note": ("★ 覆盖项为空 ⇒ 用视觉映射表声明的光向/强度;"
                     "非空 ⇒ 用**我们这一侧实际用的**光向/辐照度(声明-消费缺口的对齐办法)"),
        },
        "parts": notes,
        "lights": [
            {"id": light["id"], "kind": light["kind"], "direction": light["direction"],
             "irradiance": light["intensity"], "color": light.get("color", [1, 1, 1])}
            for light in visual.get("lights", [])
        ],
        "note": ("★ 观测侧产物:由 mitsuba %s 生成(BSD-3-Clause)。"
                 "几何/材质/光/相机全部读自我们这一侧的场景文件 ⇒ 等价性由构造保证。"
                 % mi.__version__),
    }
    with open(os.path.join(args.out, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("✅ 参考渲染完成:%s · %d×%d · spp=%d · fov_x=%.4f°" % (
        args.out, width, height, args.spp, fov_x_deg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
