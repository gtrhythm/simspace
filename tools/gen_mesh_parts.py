#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给**每个装配件**生成真几何资产(`simspace-mesh/1.0`)—— 批量,程序化,可复现。

★ 为什么:画质最大的瓶颈是"几何还是盒子"。CAD 工具链不在本机 ⇒
  我们先用**程序化几何**把这一层补上:
  · 盒状件 → **圆角盒**(rounded box:每个面上 5×5 网格 + 按 SDF 圆角化)⇒ 边缘有高光;
  · 圆柱件 → **N 边真圆柱**(64 段 + 端盖)。
  将来 CAD 产出同样的格式即可替换 ⇒ 渲染器与存储层都不用动。

★ 圆角盒的构造:对立方体每个面取网格点 p ⇒ 先 `clamp` 到"内核盒"(尺寸减去两倍倒角半径),
  再沿 `p − clamp(p)` 的方向推出倒角半径 ⇒ 边缘自然圆滑;法线取同一方向(面内为面法线)。

用法:
    python3 tools/gen_mesh_parts.py --app apps/laser-engraver
"""

import argparse
import json
import math
import os


def normalize(v):
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if length < 1e-12:
        return (0.0, 0.0, 1.0)
    return (v[0] / length, v[1] / length, v[2] / length)


def axis_samples(half, inner, rim_steps=3, mid_steps=3):
    """**非均匀**采样坐标:把点密集放在**倒角区**(|x| 靠近 half),中间稀一点。

    ★ 为什么非均匀:均匀网格在"3.5 mm 倒角 + 320 mm 面"上根本采不到倒角
      ⇒ 倒角会被拉成巨大的斜面(实测:整个面板出现对角渐变)。
      ⇒ 采样要**贴着几何特征**走(这是网格生成的通用纪律,不是本项目特有)。
    """
    values = []

    def linspace(a, b, count):
        if count <= 1:
            return [a]
        step = (b - a) / count
        return [a + step * (i + 1) for i in range(count)]

    values.append(-half)
    values.extend(linspace(-half, -inner, rim_steps))
    values.extend(linspace(-inner, inner, mid_steps))
    values.extend(linspace(inner, half, rim_steps))
    values.append(half)
    # 去重(避免 inner 与 half 极近时重复)
    out = []
    for value in values:
        if not out or abs(value - out[-1]) > 1e-9:
            out.append(value)
    return out


def rounded_box(size, radius, segments=4):
    """圆角盒 ⇒ (顶点, 法线, 三角面)。坐标以件中心为原点,尺寸 = size(米)。"""
    half = [size[0] / 2.0, size[1] / 2.0, size[2] / 2.0]
    r = min(radius, min(half) * 0.45)
    inner = [max(1e-6, half[i] - r) for i in range(3)]
    samples = [axis_samples(half[i], inner[i]) for i in range(3)]

    vertices: list[list[float]] = []
    normals: list[list[float]] = []
    triangles: list[list[int]] = []

    def rounded_point(p, face_normal):
        clamped = [max(-inner[i], min(inner[i], p[i])) for i in range(3)]
        delta = [p[i] - clamped[i] for i in range(3)]
        if all(abs(d) < 1e-12 for d in delta):
            # ★ 面内部的点:法线就是**面法线**(写 0 会让三角面法线退化 ⇒ 圆角处出现刻面)
            return list(p), list(face_normal)
        direction = normalize(delta)
        return [clamped[i] + direction[i] * r for i in range(3)], list(direction)

    # 六个面:法线轴 + 符号(采样**非均匀** ⇒ 倒角区密、中间疏)
    for axis in range(3):
        for sign in (-1.0, 1.0):
            other = [a for a in range(3) if a != axis]
            axis_u = samples[other[0]]
            axis_v = samples[other[1]]
            base = len(vertices)
            for u in axis_u:
                for v in axis_v:
                    p = [0.0, 0.0, 0.0]
                    p[other[0]] = u
                    p[other[1]] = v
                    p[axis] = sign * half[axis]
                    face_normal = [0.0, 0.0, 0.0]
                    face_normal[axis] = sign
                    point, normal = rounded_point(p, face_normal)
                    vertices.append([round(c, 9) for c in point])
                    normals.append([round(c, 9) for c in normal])
            width = len(axis_u)
            height = len(axis_v)
            for i in range(height - 1):
                for j in range(width - 1):
                    a = base + i * width + j
                    b = a + 1
                    c = a + width
                    d = c + 1
                    if sign > 0:
                        triangles.append([a, b, d])
                        triangles.append([a, d, c])
                    else:
                        triangles.append([a, d, b])
                        triangles.append([a, c, d])
    return vertices, normals, triangles


def cylinder(diameter, height, segments=64):
    """真圆柱 ⇒ (顶点, 法线, 三角面)。轴 = z,居中。"""
    radius = diameter / 2.0
    half = height / 2.0
    vertices: list[list[float]] = []
    normals: list[list[float]] = []
    triangles: list[list[int]] = []

    bottom = 0
    for index in range(segments):
        angle = index * 2.0 * math.pi / segments
        nx, ny = math.cos(angle), math.sin(angle)
        vertices.append([round(radius * nx, 9), round(radius * ny, 9), round(-half, 9)])
        normals.append([round(nx, 9), round(ny, 9), 0.0])
    top = len(vertices)
    for index in range(segments):
        angle = index * 2.0 * math.pi / segments
        nx, ny = math.cos(angle), math.sin(angle)
        vertices.append([round(radius * nx, 9), round(radius * ny, 9), round(half, 9)])
        normals.append([round(nx, 9), round(ny, 9), 0.0])

    for index in range(segments):
        nxt = (index + 1) % segments
        triangles.append([bottom + index, top + index, top + nxt])
        triangles.append([bottom + index, top + nxt, bottom + nxt])

    bottom_center = len(vertices)
    vertices.append([0.0, 0.0, round(-half, 9)])
    normals.append([0.0, 0.0, -1.0])
    for index in range(segments):
        nxt = (index + 1) % segments
        triangles.append([bottom_center, bottom + nxt, bottom + index])

    top_center = len(vertices)
    vertices.append([0.0, 0.0, round(half, 9)])
    normals.append([0.0, 0.0, 1.0])
    for index in range(segments):
        nxt = (index + 1) % segments
        triangles.append([top_center, top + index, top + nxt])

    return vertices, normals, triangles



# ===========================================================================
# 型材/导轨/丝杠的**截面几何**(程序化 · 可复现 · 不需要 CAD)
# ===========================================================================
#
# ★ 为什么做这个:画面里最显眼的几件(立柱、导轨、丝杠)都是"圆角盒" ⇒ 一眼假。
#   程序化截面(型材槽 / 导轨筋 / 螺纹)能把它们变成"像真机器",而且**可复现、零许可**。
# ★ 约定:截面在**垂直于轴**的平面上,沿轴拉伸;端面用扇形三角化封口。

def extrude_profile(profile, length, axis):
    """把 2D 截面(逆时针)沿 `axis` 拉伸 `length` ⇒ (顶点, 三角面)。"""
    half = length / 2.0
    n = len(profile)
    vertices = []
    for sign in (-1.0, 1.0):
        for (u, v) in profile:
            if axis == "z":
                vertices.append([u, v, sign * half])
            elif axis == "x":
                vertices.append([sign * half, u, v])
            else:
                vertices.append([u, sign * half, v])
    triangles = []
    # 侧壁
    for i in range(n):
        j = (i + 1) % n
        a, b = i, j
        c, d = n + j, n + i
        if axis == "z":
            triangles.append([a, b, d])
            triangles.append([b, c, d])
        elif axis == "x":
            triangles.append([a, b, d])
            triangles.append([b, c, d])
        else:
            triangles.append([a, b, d])
            triangles.append([b, c, d])
    # 端盖(扇形三角化:用截面形心)
    cx = sum(p[0] for p in profile) / n
    cy = sum(p[1] for p in profile) / n
    for sign, base in ((-1.0, 0), (1.0, n)):
        center = len(vertices)
        if axis == "z":
            vertices.append([cx, cy, sign * half])
        elif axis == "x":
            vertices.append([sign * half, cx, cy])
        else:
            vertices.append([cx, sign * half, cy])
        for i in range(n):
            j = (i + 1) % n
            if sign > 0:
                triangles.append([center, base + i, base + j])
            else:
                triangles.append([center, base + j, base + i])
    return vertices, triangles


def alu_profile(size):
    """**铝型材截面**(方管 + 四个 T 形槽口)—— 尺寸 = 边长(米)。"""
    s = size / 2.0
    slot_w = size * 0.12          # 槽口宽
    slot_d = size * 0.13          # 槽口深
    lip = size * 0.05             # 槽口唇边
    points = []
    # 沿四条边走一圈,每条边中间开一个槽(带唇边)。
    for side in range(4):
        # 边的局部坐标:从 -s 到 s
        if side == 0:      # +x 边(沿 y 走)
            edge = [(s, -s), (s, -slot_w), (s - slot_d, -slot_w), (s - slot_d, -lip),
                    (s - slot_d, lip), (s - slot_d, slot_w), (s, slot_w), (s, s)]
        elif side == 1:    # +y 边
            edge = [(s, s), (slot_w, s), (slot_w, s - slot_d), (lip, s - slot_d),
                    (-lip, s - slot_d), (-slot_w, s - slot_d), (-slot_w, s), (-s, s)]
        elif side == 2:    # -x 边
            edge = [(-s, s), (-slot_w, s), (-slot_w, s - slot_d), (-lip, s - slot_d),
                    (-lip, s - slot_d), (-slot_w, s - slot_d), (-slot_w, s), (-s, s)]
        else:              # -y 边
            edge = [(-s, -s), (-slot_w, -s), (-slot_w, -s + slot_d), (-lip, -s + slot_d),
                    (lip, -s + slot_d), (slot_w, -s + slot_d), (slot_w, -s), (s, -s)]
        points.extend(edge)
    return points


def rail_profile(size):
    """**直线导轨截面**(底座 + 两侧腰 + 中间滚珠沟槽)—— size = 宽 × 高(米)。

    ★ ★ **截面必须占满整个高度**(= size)⇒ 否则做出来的导轨比声明的**细一圈**
      (体检器会抓到"实际尺寸 ≠ 映射表声明")——这一条是本轮体检器抓出来的真问题。
    """
    w = size / 2.0
    h = size / 2.0
    groove_w = w * 0.62
    waist = h * 0.28
    points = [
        (-w, -h), (w, -h),                  # 底面
        (w, -h + waist),                    # 右侧下腰
        (groove_w, -h + waist * 1.3),       # 沟槽下沿
        (groove_w, h - waist * 1.3),        # 沟槽上沿
        (w, h - waist),                     # 右侧上腰
        (w, h), (-w, h),                    # 顶面
        (-w, h - waist),
        (-groove_w, h - waist * 1.3),
        (-groove_w, -h + waist * 1.3),
        (-w, -h + waist),
    ]
    return points


def threaded_rod(radius, length, pitch, segments=48, turns_per_turn=1):
    """**带螺纹的丝杠**(扫掠螺旋)⇒ 螺纹在剪影上是真的。"""
    half = length / 2.0
    depth = radius * 0.18
    vertices = []
    steps = max(8, int(length / pitch * segments))
    for index in range(steps + 1):
        z = -half + length * index / steps
        phase = (z / pitch) % 1.0
        # ★ 三角波螺纹:峰在 phase≈0.5。
        wave = 1.0 - abs(phase - 0.5) * 2.0
        r = radius + depth * wave
        for side in range(segments):
            angle = side * 2.0 * math.pi / segments
            vertices.append([r * math.cos(angle), r * math.sin(angle), z])
    triangles = []
    for index in range(steps):
        for side in range(segments):
            nxt = (side + 1) % segments
            a = index * segments + side
            b = index * segments + nxt
            c = (index + 1) * segments + nxt
            d = (index + 1) * segments + side
            triangles.append([a, b, c])
            triangles.append([a, c, d])
    # 两端封口(扇形)
    for end, base in ((0, 0), (steps, steps * segments)):
        center = len(vertices)
        vertices.append([0.0, 0.0, -half if end == 0 else half])
        for side in range(segments):
            nxt = (side + 1) % segments
            if end == 0:
                triangles.append([center, base + nxt, base + side])
            else:
                triangles.append([center, base + side, base + nxt])
    return vertices, triangles

# ★ **件 → 截面类型**的表(**应用侧的美术决定**,不是渲染器的事)。
#   轴:型材沿 z、导轨沿 x、丝杠沿其运动轴。
#   ⇒ 长度索引 = 该件沿运动轴的那一维(rails 的长度在 x/y 维)。
PROFILE_PARTS = {
    "x_rail_a": ("rail", "x", 0),
    "x_rail_b": ("rail", "x", 0),
    "y_rail_left": ("rail", "y", 1),
    "y_rail_right": ("rail", "y", 1),
}

# ★ 为什么**只**给导轨做截面:
#   · 立柱/立板在这台机器上是**钣金面板**(本来就该是平的)⇒ 圆角盒是对的;
#   · 丝杠直径 8 mm、螺距 5–10 mm ⇒ 在当前机位只有 1–2 像素 ⇒ 做螺纹只会**锯齿**;
#     ⇒ 不做"看起来更真、实际更假"的细节(这条是这几轮反复学到的:假细节比没细节更糟)。



def bench_geometry(width, depth, height, top_thickness=0.04, leg=0.05):
    """**工作台**:台面 + 四根方腿 + 下层搁板 + 两道横撑。

    ★ 为什么单独造:这是"**支撑物**"的形状 —— 盒子画不出腿与搁板,
      而"机器坐在台子上"这件事,恰恰要靠**台面 + 腿**才看得出来。
    ★ 坐标:以**中心**为原点的局部几何(台面顶面在 z = 0)。
    """
    vertices, normals, triangles = [], [], []
    half_w = width / 2.0
    half_d = depth / 2.0
    leg_h = height - top_thickness

    def box(cx, cy, cz, sx, sy, sz):
        local_v, local_n, local_t = rounded_box([sx, sy, sz], 0.002, 1)
        base = len(vertices)
        for vertex in local_v:
            vertices.append([vertex[0] + cx, vertex[1] + cy, vertex[2] + cz])
        normals.extend(local_n)
        for triangle in local_t:
            triangles.append([triangle[0] + base, triangle[1] + base, triangle[2] + base])

    # ★ **局部坐标以质心为原点**(与其它资产一致:anchor = base 时由渲染器把中心抬到
    #   "底面 + 偏移")⇒ 建成之后整体下移 height/2 ⇒ z ∈ [-h/2, +h/2]。
    # 台面
    box(0.0, 0.0, height - top_thickness / 2.0, width, depth, top_thickness)
    # 四根腿
    inset = 0.06
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            box(
                sx * (half_w - inset - leg / 2.0),
                sy * (half_d - inset - leg / 2.0),
                leg_h / 2.0,
                leg,
                leg,
                leg_h,
            )
    # 下层搁板
    box(0.0, 0.0, leg_h * 0.38, width - 2 * inset, depth - 2 * inset, 0.02)
    # 两道横撑(前后各一)
    for sy in (-1.0, 1.0):
        box(
            0.0,
            sy * (half_d - inset - leg / 2.0),
            leg_h * 0.69,
            width - 2 * inset,
            leg * 0.6,
            leg * 0.6,
        )
    # ★ 整体下移一半高度 ⇒ 质心在原点(与其它资产同口径)。
    shift = height / 2.0
    for vertex in vertices:
        vertex[2] -= shift
    return vertices, normals, triangles


def fix_winding(vertices, normals, triangles):
    """★ 让**绕向与法线一致**(否则背面会被判成反面 ⇒ 照度反了)。

    ★ 为什么要它:不同的生成器(盒/柱/截面)各有各的绕向习惯 ⇒ 靠"逐个改对"不可靠;
      统一在**最后**按法线纠正 ⇒ 任何生成器出来的网格都自洽。
    ★ 体检器(`tools/check_asset_health.py`)就是查这一条 ⇒ 这条不修,体检必红。
    """
    fixed = 0
    for index, triangle in enumerate(triangles):
        if len(triangle) != 3:
            continue
        a, b, c = vertices[triangle[0]], vertices[triangle[1]], vertices[triangle[2]]
        e1 = [b[i] - a[i] for i in range(3)]
        e2 = [c[i] - a[i] for i in range(3)]
        cross = [
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        ]
        normal = normals[triangle[0]]
        if sum(cross[i] * normal[i] for i in range(3)) < 0.0:
            triangles[index] = [triangle[0], triangle[2], triangle[1]]
            fixed += 1
    return fixed

def compute_normals(vertices, triangles):
    """由三角面算**面法线**(逐顶点复制)⇒ 与光栅化器的"按面"口径一致。"""
    normals = [[0.0, 0.0, 0.0] for _ in vertices]
    for triangle in triangles:
        a, b, c = vertices[triangle[0]], vertices[triangle[1]], vertices[triangle[2]]
        e1 = [b[i] - a[i] for i in range(3)]
        e2 = [c[i] - a[i] for i in range(3)]
        n = [
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        ]
        length = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
        if length < 1e-12:
            continue
        n = [value / length for value in n]
        for index in triangle:
            normals[index] = [normals[index][i] + n[i] for i in range(3)]
    out = []
    for normal in normals:
        length = math.sqrt(normal[0] ** 2 + normal[1] ** 2 + normal[2] ** 2)
        if length < 1e-12:
            out.append([0.0, 0.0, 1.0])
        else:
            out.append([value / length for value in normal])
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="批量生成装配件几何资产")
    parser.add_argument("--app", required=True, help="应用目录(如 apps/laser-engraver)")
    parser.add_argument("--radius", type=float, default=0.0035, help="圆角半径(米)")
    parser.add_argument("--segments", type=int, default=4, help="每个面的网格分段")
    parser.add_argument("--cylinder-segments", type=int, default=64, help="圆柱分段")
    parser.add_argument("--created", default="2026-11-21", help="出处里的创建日期")
    args = parser.parse_args()

    app_root = args.app
    with open(os.path.join(app_root, "catalog", "visual-map.json"), encoding="utf-8") as fh:
        visual = json.load(fh)
    with open(os.path.join(app_root, "space", "le-engraver.json"), encoding="utf-8") as fh:
        space = json.load(fh)

    # 成员的形状
    shapes: dict[str, str] = {}
    for member in space.get("members", []):
        attrs = member.get("attrs", {})
        shape = attrs.get("geom_shape", {}).get("value", "box")
        shapes[member.get("id", "")] = str(shape).lower()

    out_dir = os.path.join(app_root, "assets", "meshes")
    os.makedirs(out_dir, exist_ok=True)
    count = 0
    for part in visual.get("parts", []):
        part_id = part["part_id"]
        # ★ **由 glTF 导入的件不由程序化生成**(否则会被覆盖)。
        #   来源文件在 `assets/src/<part_id>.glb` ⇒ 导入命令见 tools/import_gltf.py。
        source_glb = os.path.join(app_root, "assets", "src", f"{part_id}.glb")
        if os.path.isfile(source_glb):
            print(f"  · 跳过 {part_id}(由 glTF 导入:{os.path.relpath(source_glb, app_root)})")
            continue
        size = part.get("size")
        if not size:
            continue
        shape = shapes.get(part.get("member_id", ""), "box")
        # ★ **件专属的截面几何**(型材/导轨/丝杠)—— 画面里最显眼的几件不再"一眼假"。
        profile = PROFILE_PARTS.get(part_id)
        if part_id == "bench":
            # ★ **支撑件**:台面 + 四腿 + 搁板 + 横撑(盒子画不出腿)。
            vertices, normals, triangles = bench_geometry(size[0], size[1], size[2])
            kind = "bench"
            note = (
                f"工作台(支撑件):台面 {size[0]}×{size[1]} m · 高 {size[2]} m"
                " · 台面 + 四腿 + 搁板 + 横撑 · **程序化生成**(可复现)"
            )
        elif profile is not None:
            kind, axis, length_index = profile
            length = size[length_index]
            if kind == "rail":
                # 截面 = 垂直于轴的那两维(取较大的一维当"高")。
                cross = [size[i] for i in range(3) if i != length_index]
                vertices, triangles = extrude_profile(rail_profile(max(cross)), length, axis)
                note = (
                    f"直线导轨截面(底座 + 滚珠沟槽)· 截面 {max(cross) * 1000:.0f} mm"
                    f" · 长 {length * 1000:.0f} mm"
                )
            else:
                vertices, triangles = rounded_box(size, args.radius, args.segments)
                note = "圆角盒"
            normals = compute_normals(vertices, triangles)
        elif shape in ("cylinder", "cyl"):
            vertices, normals, triangles = cylinder(
                size[0], size[2], args.cylinder_segments
            )
            kind = "cylinder"
            note = f"真圆柱:{args.cylinder_segments} 段 · 直径 {size[0]} m · 高 {size[2]} m"
        else:
            vertices, normals, triangles = rounded_box(size, args.radius, args.segments)
            kind = "rounded-box"
            note = (
                f"圆角盒:倒角半径 {args.radius} m · 每面 {args.segments}×{args.segments} 网格"
                " · 程序化生成(可复现)"
            )
        # ★ 统一纠正绕向(见 fix_winding)⇒ 网格自洽。
        normals = compute_normals(vertices, triangles)
        fix_winding(vertices, normals, triangles)
        asset = {
            "format": "simspace-mesh/1.0",
            "id": f"asset://mesh/{part_id}",
            "unit": "m",
            "coordinate_space": "part-local",
            "vertices": vertices,
            "normals": normals,
            "triangles": triangles,
            "provenance": {
                "kind": "procedural",
                "source": {"id": "meshgen", "version": "1.0"},
                "license": "CC0-1.0",
                "author": "human",
                "created": args.created,
                "note": f"{kind} · {note}",
                "generator": "tools/gen_mesh_parts.py",
            },
        }
        path = os.path.join(out_dir, f"{part_id}.mesh.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(asset, fh, ensure_ascii=False, separators=(",", ":"))
            fh.write("\n")
        count += 1
    print(f"写了 {count} 份几何资产 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
