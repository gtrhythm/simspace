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
import glob
import hashlib
import json
import math
import os
import re
import struct
import sys

# ★ 空间真源文件**从清单读**(tools/apps.json 的 `space_file` 段)⇒ 工具里没有逐 app 表
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app_registry import space_file_for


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
    r = min(radius, min(half) * 0.95)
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
    # ★ 去重相邻重复点(每条边的首尾角点被两条边各写一次 ⇒ 端盖扇形出零面积三角形)。
    dedup = []
    for p in points:
        if not dedup or p != dedup[-1]:
            dedup.append(p)
    if len(dedup) > 1 and dedup[0] == dedup[-1]:
        dedup.pop()
    return dedup


def rail_profile(size, h=None):
    """**直线导轨截面**(底座 + 两侧腰 + 中间滚珠沟槽)—— size = 宽,`h` = 高(米;
    缺省 = 正方形;矩形截面给两个数 ⇒ 包络可与声明逐轴对齐,轨道G)。

    ★ ★ **截面必须占满整个高度**(= size)⇒ 否则做出来的导轨比声明的**细一圈**
      (体检器会抓到"实际尺寸 ≠ 映射表声明")——这一条是本轮体检器抓出来的真问题。
    """
    w = size / 2.0
    h = (h if h is not None else size) / 2.0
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


# ---------------------------------------------------------------------------
# ★ P8-B(task-23):资产层扩到**四台** —— 空间真源定位 / 尺寸继承 / 按 app 派生形态
# ---------------------------------------------------------------------------

# 各 app 的空间真源文件名(唯一真源;不在表里的 app 用 glob 兜底:
# space/*.json 里恰有一个含 members 数组的文件,多于一个 ⇒ 报错,不猜)。


def resolve_space_path(app_root: str) -> str:
    """空间真源 = 清单 `space_file` 段(tools/app_registry.py)⇒ 工具里没有逐 app 表。

    ★ 旧实现在表里没有该 app 时会**在 space/ 里猜**(找唯一含 members 的 json);
      猜不出来就报错让��人登记」⇒ ⇒ 现在表在清单里 ⇒ ⇒ **猜的分支删掉**
      (留着就是「换一个生产空间还能不能读」的隐患:猜出来的文件未必是空间真源)。
    """
    app = os.path.basename(app_root.rstrip("/"))
    path, state = space_file_for(REPO_ROOT, app)
    if path is None:
        raise SystemExit(
            "认不出 %s 的空间真源:清单(tools/apps.json)的 space_file 段未登记这台 app"
            % app)
    if state == "declared-missing":
        raise SystemExit("空间真源不存在(清单声明了但磁盘上没有):%s" % path)
    return path


def member_geoms(space: dict) -> dict:
    """成员 id → (shape, [sx, sy, sz])(带 geom_* 的成员才有;缺 ⇒ None)。"""
    out: dict[str, tuple[str, list[float]] | None] = {}
    for member in space.get("members", []):
        attrs = member.get("attrs", {})
        if "geom_shape" not in attrs:
            out[member.get("id", "")] = None
            continue
        size = [float(attrs["geom_size_" + a]["value"]) for a in ("x", "y", "z")]
        out[member.get("id", "")] = (str(attrs["geom_shape"]["value"]).lower(), size)
    return out


def resolve_size(part: dict, geoms: dict) -> list[float] | None:
    """★ 尺寸唯一真源:映射表给了 size 用映射表;size:null ⇒ **继承成员 geom_size_***
    (visual-binding-spec §2.3:『null ⇒ 继承成员的 geom_size_x/y/z』)。
    两处都没有 ⇒ 不生成(记 skip,不猜尺寸)。"""
    size = part.get("size")
    if size:
        return [float(v) for v in size]
    info = geoms.get(part.get("member_id", ""))
    if info is not None:
        return list(info[1])
    return None


# ---------------------------------------------------------------------------
# ★ P10-B(task-27):薄壁壳体构造器 —— 外壳件不再是实心块(D6 病根在资产层的表现)
# ---------------------------------------------------------------------------

def _merge_box(vertices, normals, triangles, cx, cy, cz, sx, sy, sz):
    local_v, local_n, local_t = rounded_box([sx, sy, sz], 0.001, 1)
    base = len(vertices)
    for v in local_v:
        vertices.append([v[0] + cx, v[1] + cy, v[2] + cz])
    normals.extend(local_n)
    for t in local_t:
        triangles.append([t[0] + base, t[1] + base, t[2] + base])


def shoelace(profile):
    """多边形截面面积(型材等非凸截面 ⇒ 体积要用它,不能按外接盒估)。"""
    area = 0.0
    n = len(profile)
    for i in range(n):
        x1, y1 = profile[i]
        x2, y2 = profile[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def shell_box(size, wall=0.003, window=None):
    """**薄壁壳体**:四壁 + 顶/底板围合(板厚 wall),前壁可开**窗口** ⇒ 内部件可见。

    ★ 为什么:实心圆角盒在 CAD 里不透明,把内部件全挡住(D6 在资产层的表现);
      板件围合是机壳的真实工艺(钣金/铝板 2–3 mm),体积占比可算 ⇒ 机检有判据。
    ★ 窗口:window = {"w","h","cz"}(前壁 y− 上的矩形开口,cz = 窗中心相对件中心)。
    ★ 坐标:件中心为原点(与其它资产同口径)。
    返回 (vertices, triangles, volume) —— volume = 板件实体体积(逐板解析累加)。
    """
    sx, sy, sz = size
    vertices: list[list[float]] = []
    triangles: list[list[int]] = []
    volume = 0.0

    def plate(cx, cy, cz, px, py, pz):
        nonlocal volume
        _merge_box(vertices, [], triangles, cx, cy, cz, px, py, pz)
        volume += px * py * pz

    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    # 底板 / 顶板(整面)
    plate(0.0, 0.0, -hz + wall / 2.0, sx, sy, wall)
    plate(0.0, 0.0, hz - wall / 2.0, sx, sy, wall)
    # 左 / 右壁(整面)
    plate(-hx + wall / 2.0, 0.0, 0.0, wall, sy, sz - 2 * wall)
    plate(hx - wall / 2.0, 0.0, 0.0, wall, sy, sz - 2 * wall)
    # 后壁(整面)
    plate(0.0, hy - wall / 2.0, 0.0, sx - 2 * wall, wall, sz - 2 * wall)
    # 前壁 = 四条边条(中间开窗)
    if window:
        ww, wh, cz = window["w"], window["h"], window.get("cz", 0.0)
        # 左右条(全高) + 上下条(窗宽范围)
        strip_w = (sx - 2 * wall - ww) / 2.0
        plate(-ww / 2.0 - strip_w / 2.0, -hy + wall / 2.0, 0.0, strip_w, wall, sz - 2 * wall)
        plate(ww / 2.0 + strip_w / 2.0, -hy + wall / 2.0, 0.0, strip_w, wall, sz - 2 * wall)
        strip_h = (sz - 2 * wall - wh) / 2.0
        plate(0.0, -hy + wall / 2.0, hz - wall - strip_h / 2.0, ww, wall, strip_h)
        plate(0.0, -hy + wall / 2.0, -hz + wall + strip_h / 2.0, ww, wall, strip_h)
    else:
        plate(0.0, -hy - wall / 2.0 + 0.0, 0.0, sx - 2 * wall, wall, sz - 2 * wall)
    return vertices, triangles, volume


def bed_shell(size, top=0.008, wall=0.003):
    """**工作台面**(laser bed):上面板 + 四周裙板,**底面开放** ⇒ 能看见台面下方结构。

    ★ 为什么:bed 是台面不是块;实心板把下方结构挡死。上面板承厚(top),
      裙板薄(wall)围一圈,底部敞开 —— 与真实钣金工作台同构。
    """
    sx, sy, sz = size
    vertices: list[list[float]] = []
    triangles: list[list[int]] = []
    volume = 0.0

    def plate(cx, cy, cz, px, py, pz):
        nonlocal volume
        _merge_box(vertices, [], triangles, cx, cy, cz, px, py, pz)
        volume += px * py * pz

    hx, hy, hz = sx / 2.0, sy / 2.0, sz / 2.0
    plate(0.0, 0.0, hz - top / 2.0, sx, sy, top)                      # 上面板
    skirt_h = sz - top
    skirt_cz = hz - top - skirt_h / 2.0  # 裙板占 [−hz, hz−top] ⇒ 包络精确吃满
    plate(-hx + wall / 2.0, 0.0, skirt_cz, wall, sy, skirt_h)   # 左裙板
    plate(hx - wall / 2.0, 0.0, skirt_cz, wall, sy, skirt_h)    # 右裙板
    plate(0.0, -hy + wall / 2.0, skirt_cz, sx - 2 * wall, wall, skirt_h)  # 前裙板
    plate(0.0, hy - wall / 2.0, skirt_cz, sx - 2 * wall, wall, skirt_h)   # 后裙板
    return vertices, triangles, volume


def profile_frame(width, depth, height, member=0.04, leg=0.04):
    """**型材框架**(铝型材方管:四立柱 + 顶/底各四道横梁)—— 修 D6"机架是实心盒"。

    ★ 为什么:实验机架的真实结构是**型材框架**(里面能看见设备),实心盒一眼假;
      截面用 [`alu_profile`](同文件)⇒ 与 laser-engraver 的型材同族口径。
    ★ 坐标:以件**中心**为原点(与其它资产同口径;anchor=base 由渲染器抬到底面)。
    """
    vertices: list[list[float]] = []
    triangles: list[list[int]] = []

    def add(shape_verts, shape_tris, translate):
        base = len(vertices)
        for v in shape_verts:
            vertices.append([v[0] + translate[0], v[1] + translate[1], v[2] + translate[2]])
        for t in shape_tris:
            triangles.append([t[0] + base, t[1] + base, t[2] + base])

    hw = width / 2.0 - leg / 2.0
    hd = depth / 2.0 - leg / 2.0
    hh = height / 2.0
    prof = alu_profile(leg)
    # 四根立柱(沿 z,全高)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            verts, tris = extrude_profile(prof, height, "z")
            add(verts, tris, (sx * hw, sy * hd, 0.0))
    # 顶 / 底各四道横梁(前后沿 x,左右沿 y)
    for zz in (-hh + leg / 2.0, hh - leg / 2.0):
        for sy in (-hd, hd):
            verts, tris = extrude_profile(prof, width - 2 * leg, "x")
            add(verts, tris, (0.0, sy, zz))
        for sx in (-hw, hw):
            verts, tris = extrude_profile(prof, depth - 2 * leg, "y")
            add(verts, tris, (sx, 0.0, zz))
    return vertices, triangles


def fan_geometry(size):
    """**风机**(机箱 + 前面板风扇圈 + 轮毂)—— 盒子画不出"这是个风机"。

    ★ 形态:圆角盒机箱 + +y 面上一圈**风扇圈**(环形,凹陷) + 中心轮毂(小圆柱)
      ⇒ 剪影与特写都读得出"风机";全部程序化,可复现。
    """
    vertices: list[list[float]] = []
    normals: list[list[float]] = []
    triangles: list[list[int]] = []

    def merge(verts, norms, tris):
        base = len(vertices)
        vertices.extend(verts)
        normals.extend(norms)
        for t in tris:
            triangles.append([t[0] + base, t[1] + base, t[2] + base])

    merge(*rounded_box(size, 0.003, 2))
    # 风扇圈:两圈圆截面挤出的圆环(extrude 圆形截面),贴在 +y 面(往外凸 0.012 m)。
    face_y = size[1] / 2.0
    outer_d = 0.86 * min(size[0], size[2])
    seg = 48
    r_out, r_in = outer_d / 2.0, outer_d / 2.0 * 0.82
    ring_depth = 0.012
    # 圆环 = 圆形截面(外圈)沿 y 拉伸 ⇒ 用"管"画法:两圈顶点 + 侧壁。
    for sign in (-1.0, 1.0):
        # ★ 内嵌在包络内(P10 修法):圈不凸出 ⇒ 实测 bbox == 声明 size(A8)
        y = face_y - ring_depth * (0.5 + 0.5 * sign)
        for i in range(seg):
            ang = i * 2.0 * math.pi / seg
            vertices.append([r_out * math.cos(ang), y, r_out * math.sin(ang)])
            normals.append([math.cos(ang), 0.0, math.sin(ang)])
        for i in range(seg):
            ang = i * 2.0 * math.pi / seg
            vertices.append([r_in * math.cos(ang), y, r_in * math.sin(ang)])
            normals.append([-math.cos(ang), 0.0, -math.sin(ang)])
    # 侧壁连接两圈(sign=-1 与 +1):索引偏移 seg*2。
    off = seg * 2
    for i in range(seg):
        j = (i + 1) % seg
        a, b = i, j                     # -y 圈外缘
        c, d = off + j, off + i         # +y 圈外缘
        triangles.append([a, b, d])
        triangles.append([a, d, c])
        a, b = seg + i, seg + j         # -y 圈内缘
        c, d = off + seg + j, off + seg + i
        triangles.append([a, b, d])
        triangles.append([a, d, c])
    # 轮毂(小圆柱,凸出圈面)
    hub_d = outer_d * 0.30
    hub = cylinder(hub_d, ring_depth * 1.6, 32)
    # 平移轮毂到 +y 面中心:cylinder 轴 = z ⇒ 转成轴 y(交换 y/z)。
    hub_v, hub_n, hub_t = hub
    rot_v = [[v[0], v[2], v[1]] for v in hub_v]
    rot_n = [[n[0], n[2], n[1]] for n in hub_n]
    rot_v = [[v[0], v[1] + face_y - ring_depth, v[2]] for v in rot_v]
    merge(rot_v, rot_n, hub_t)
    return vertices, normals, triangles


CYL_Z = {"op": "cylinder", "axis": "z", "diameter": {"$": "size[0]"}, "length": {"$": "size[2]"}}
CYL_X = {"op": "cylinder", "axis": "x", "diameter": {"$": "size:min"}, "length": {"$": "size[0]"}}
# ★ 2026-12-25 穿戴态:传动臂沿 **+Y**(穿戴端在 Y≈0、臂向 −Y 延伸)⇒ 臂管/万向节/腱鞘套管的
#   长轴必须沿 Y ⇒ 声明轴改 y、长度取 size[1]、直径取 size:min。
CYL_Y = {"op": "cylinder", "axis": "y", "diameter": {"$": "size:min"}, "length": {"$": "size[1]"}}


def _R(i):
    return {"$": "size[%d]" % i}


SIZE = [_R(0), _R(1), _R(2)]


DECLS = {
    "laser-engraver": {
        "bed": {"op": "bed_shell", "size": SIZE},
        "x_rail_a": {"op": "extrude_rail", "size": SIZE, "axis": "x", "length_i": 0},
        "x_rail_b": {"op": "extrude_rail", "size": SIZE, "axis": "x", "length_i": 0},
        "y_rail_left": {"op": "extrude_rail", "size": SIZE, "axis": "y", "length_i": 1},
        "y_rail_right": {"op": "extrude_rail", "size": SIZE, "axis": "y", "length_i": 1},
        "x_screw": {"op": "threaded_rod", "axis": "x", "diameter": {"$": "size:min"},
                    "length": {"$": "size[0]"}, "pitch": 0.008},
        "y_screw": {"op": "threaded_rod", "axis": "y", "diameter": {"$": "size:min"},
                    "length": {"$": "size[1]"}, "pitch": 0.008},
        "z_screw": {"op": "threaded_rod", "axis": "z",
                    "diameter": {"$part": "x_screw", "size_index": 1},
                    "length": {"$": "size[2]"}, "pitch": 0.008},
        "z_nut_seat": {"op": "washer", "axis": "z",
                       "od": {"$": "size:max"}, "id": {"$part": "x_screw", "size_index": 1},
                       "h": {"$": "size[2]"}},
        # ★ M9:x_nut_seat 实体化(此前只是 fits 孔位属性;同族工程比与 z 一致)
        "x_nut_seat": {"op": "washer", "axis": "z",
                       "od": {"$": "size:max"}, "id": {"$part": "x_screw", "size_index": 1},
                       "h": {"$": "size[2]"}},
        "rotary_table": {"op": "cylinder", "axis": "z", "diameter": {"$": "size[0]"},
                         "length": {"$": "size[2]"}},
        "bench": {"op": "bench", "size": SIZE},
    },
    "coffee-switch-actuator": {
        "machine_body": {"op": "shell", "size": SIZE, "wall": 0.003,
                         "window": {"w": 0.10, "h": 0.10, "cz": -0.03},
                         "internals": ["switch_housing", "switch_rocker"]},
        "cantilever_arm": {"op": "cylinder", "axis": "y", "diameter": {"$": "size[0]"},
                           "length": {"$": "size[1]"}},
        "guide_rail": {"op": "extrude_rail", "size": SIZE, "axis": "y", "length_i": 1,
                       "cross_i": [0, 2]},
        "cross_bar": {"op": "extrude_rail", "size": SIZE, "axis": "x", "length_i": 0,
                      "cross_i": [1, 2]},
        "belt_loop": {"op": "extrude_rail", "size": SIZE, "axis": "y", "length_i": 1,
                      "cross_i": [0, 2]},
        "drive_pulley": {"op": "washer", "axis": "y", "od": {"$": "size:max"},
                         "id": {"ratio_of": {"$": "size:max"}, "ratio": 0.45},
                         "h": {"$": "size[1]"}},
        # ★ 2026-12-09 补进空间的 10 件自制件(真源 = catalog/parts-made.json 的 files):
        #   声明只给"件 id" ⇒ 几何由**真源派生**(STL 顶点包围盒)⇒ DECLS 不写死毫米数。
        #   (`app` 字段是给求值器用的:它只拿到节点,拿不到 DECLS 的外层键。)
        "made-finger-30": {"op": "made_source", "app": "coffee-switch-actuator",
                           "catalog_id": "made-finger-30"},
        "made-finger-35": {"op": "made_source", "app": "coffee-switch-actuator",
                           "catalog_id": "made-finger-35"},
        "made-finger-40": {"op": "made_source", "app": "coffee-switch-actuator",
                           "catalog_id": "made-finger-40"},
        "made-finger-seat": {"op": "made_source", "app": "coffee-switch-actuator",
                             "catalog_id": "made-finger-seat"},
        "made-lateral-seat": {"op": "made_source", "app": "coffee-switch-actuator",
                              "catalog_id": "made-lateral-seat"},
        "made-lift-cam": {"op": "made_source", "app": "coffee-switch-actuator",
                          "catalog_id": "made-lift-cam"},
        "made-limit-block-1": {"op": "made_source", "app": "coffee-switch-actuator",
                               "catalog_id": "made-limit-block-1"},
        "made-limit-block-2": {"op": "made_source", "app": "coffee-switch-actuator",
                               "catalog_id": "made-limit-block-2"},
        "made-limit-block-3": {"op": "made_source", "app": "coffee-switch-actuator",
                               "catalog_id": "made-limit-block-3"},
        "made-motor-mount": {"op": "made_source", "app": "coffee-switch-actuator",
                              "catalog_id": "made-motor-mount"},
    },
    "telehand": {
        "glove_pulley_thumb": CYL_Z, "glove_pulley_index": CYL_Z,
        "glove_pulley_middle": CYL_Z, "glove_pulley_ring": CYL_Z,
        "glove_pulley_pinky": CYL_Z,
        "shaft_drum_thumb": CYL_Z, "shaft_drum_index": CYL_Z,
        "shaft_drum_middle": CYL_Z, "shaft_drum_ring": CYL_Z,
        "shaft_drum_pinky": CYL_Z,
        "remote_spool_thumb": CYL_Z, "remote_spool_index": CYL_Z,
        "remote_spool_middle": CYL_Z, "remote_spool_ring": CYL_Z,
        "remote_spool_pinky": CYL_Z,
        "assist_spring_coil": CYL_Z,
        "tendon_sheath_thumb": CYL_Y, "tendon_sheath_index": CYL_Y,
        "tendon_sheath_middle": CYL_Y, "tendon_sheath_ring": CYL_Y,
        "tendon_sheath_pinky": CYL_Y,
        "arm_tube_1": CYL_Y, "arm_tube_2": CYL_Y, "arm_tube_3": CYL_Y,
        "arm_tube_4": CYL_Y, "arm_tube_5": CYL_Y,
        "arm_joint_1": CYL_Y, "arm_joint_2": CYL_Y, "arm_joint_3": CYL_Y,
        "arm_joint_4": CYL_Y,
        # ★ 2026-12-09 补进空间的 7 件自制件(真源 = catalog/parts-made.json 的 file):
        #   DXF 板件 ⇒ 外廓闭合环 + catalog 板厚(真几何);STL 掌板 ⇒ 顶点包围盒(包络盒代表)。
        "made-assist-plate": {"op": "made_source", "app": "telehand",
                              "catalog_id": "made-assist-plate"},
        "made-master-backplate": {"op": "made_source", "app": "telehand",
                                   "catalog_id": "made-master-backplate"},
        "made-master-palm-plate": {"op": "made_source", "app": "telehand",
                                   "catalog_id": "made-master-palm-plate"},
        "made-motor-plate": {"op": "made_source", "app": "telehand",
                             "catalog_id": "made-motor-plate"},
        "made-remote-backplate": {"op": "made_source", "app": "telehand",
                                  "catalog_id": "made-remote-backplate"},
        "made-remote-palm-plate": {"op": "made_source", "app": "telehand",
                                   "catalog_id": "made-remote-palm-plate"},
        "made-wrist-bracket": {"op": "made_source", "app": "telehand",
                               "catalog_id": "made-wrist-bracket"},
    },
    "lab-thermal": {
        "rack": {"op": "frame", "size": SIZE, "leg": 0.04},
        "fan": {"op": "fan", "size": SIZE},
        "exhaust_fan": {"op": "fan", "size": SIZE},
    },
}

DEFAULT_NODE = {"op": "rounded_box", "size": SIZE}


def weld_vertices(vertices, triangles, tol=1e-9):
    """合并重合顶点(位置量化)⇒ 闭合体的边被恰两条三角面引用 ⇒ 水密。"""
    remap = {}
    new_vs = []
    map_idx = []
    for v in vertices:
        key = tuple(round(c / tol) * tol for c in v)
        if key in remap:
            map_idx.append(remap[key])
        else:
            remap[key] = len(new_vs)
            new_vs.append(v)
            map_idx.append(remap[key])
    new_ts = [[map_idx[i] for i in t] for t in triangles]
    new_ts = [t for t in new_ts if len(set(t)) == 3]
    return new_vs, new_ts


def boundary_edges(vertices, triangles):
    """边界边计数(引用次数 ≠ 2 的边)⇒ 非水密指标。"""
    import collections as _c
    idx = _c.Counter()
    for t in triangles:
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            idx[(min(a, b), max(a, b))] += 1
    return sum(1 for v in idx.values() if v != 2)


def resolve_ref(ref, ctx, geoms):
    """参数引用:字面量 / `$size[i]` / `$size:min` / `$size:max` /
    `{"$member": id, "attr": "geom_size_y"}`(跨成员真源引用)/
    `{"ratio_of": {...}, "ratio": k}`(工程常规比例)。"""
    if isinstance(ref, (int, float)):
        return float(ref)
    if isinstance(ref, list):
        return [resolve_ref(x, ctx, geoms) for x in ref]
    if isinstance(ref, dict):
        if "$" in ref:
            key = ref["$"]
            if key.startswith("size["):
                return ctx["size"][int(key[5:-1])]
            if key == "size:min":
                return min(ctx["size"])
            if key == "size:max":
                return max(ctx["size"])
            raise ValueError("未知参数引用:%s" % key)
        if "ratio_of" in ref:
            return resolve_ref(ref["ratio_of"], ctx, geoms) * float(ref["ratio"])
        if "$part" in ref:
            return float(ctx["parts"][ref["$part"]][ref["size_index"]])
        if "member" in ref or "$member" in ref:
            mid = ref.get("member") or ref.get("$member")
            axis_idx = {"x": 0, "y": 1, "z": 2}[ref["attr"].split("_")[-1]]
            return float(geoms[mid][1][axis_idx])
        if "ratio_of" in ref:
            return resolve_ref(ref["ratio_of"], ctx, geoms) * float(ref["ratio"])
    raise ValueError("无法解析的参数:%r" % (ref,))


def _ring_profile(od, idm, seg=48):
    """圆环截面(外圈 + 内圈逆向 ⇒ 环形多边形,extrude_profile 可封口)。"""
    pts = []
    ro, ri = od / 2.0, idm / 2.0
    for i in range(seg):
        a = 2.0 * 3.141592653589793 * i / seg
        pts.append((ro * math.cos(a), ro * math.sin(a)))
    for i in range(seg - 1, -1, -1):
        a = 2.0 * 3.141592653589793 * i / seg
        pts.append((ri * math.cos(a), ri * math.sin(a)))
    return pts



def rounded_box_volume(size, radius):
    """**圆角盒解析体积**(与精确档 OCCT 同构):尖角盒 − 棱圆角缺料 − 角缺料。

    V = abc − r²(1−π/4)·4·[(a−2r)+(b−2r)+(c−2r)] − 8·r³·(1−π/6)
    (r 与网格原语同一 clamp r = min(radius, 0.45×最短半边)。
     实测对账:encoder_thumb 22×18×10 r3.5 ⇒ 3491.7 mm³(OCCT 3491.6,差 0.003%)。)
    """
    a, b, c = size
    r = min(radius, min(a, b, c) / 2.0 * 0.95)
    v = (a * b * c
         - r * r * (1.0 - math.pi / 4.0) * 4.0 * ((a - 2 * r) + (b - 2 * r) + (c - 2 * r))
         - 8.0 * r ** 3 * (1.0 - math.pi / 6.0))
    return v


def _vol_box(sx, sy, sz):
    return sx * sy * sz


def washer_mesh(od, idm, h, seg=48):
    """**环形网格**(带孔板件):内外两层圆 + 侧壁 + 环形端面(四边化 ⇒ 零退化)。"""
    ro, ri = od / 2.0, idm / 2.0
    hh = h / 2.0
    vertices, triangles = [], []
    for sign in (-1.0, 1.0):
        z = sign * hh
        for i in range(seg):
            a = 2.0 * math.pi * i / seg
            vertices.append([ro * math.cos(a), ro * math.sin(a), z])
        for i in range(seg):
            a = 2.0 * math.pi * i / seg
            vertices.append([ri * math.cos(a), ri * math.sin(a), z])
    off = seg * 2
    for i in range(seg):
        j = (i + 1) % seg
        o_a, o_b = i, j
        i_a, i_b = seg + i, seg + j
        # 内外壁
        triangles.append([o_a, o_b, off + o_b]); triangles.append([o_a, off + o_b, off + o_a])
        triangles.append([i_a, i_b, off + i_b]); triangles.append([i_a, off + i_b, off + i_a])
        # 端面(环形四边化,两端正反绕向)
        triangles.append([o_a, o_b, i_b]); triangles.append([o_a, i_b, i_a])
        triangles.append([off + o_a, off + i_b, off + o_b]); triangles.append([off + o_a, off + i_a, off + i_b])
    return vertices, triangles


# ---------------------------------------------------------------------------
# ★ 真源派生算子(made_source):几何**从 catalog 真源派生** ⇒ 不手搓第二份尺寸
# ---------------------------------------------------------------------------
#
# ★ 为什么:2026-12-09 按原则「不能出现没有仿真的零件」补进空间的 17 个自制件
#   (板件/压指/座/凸轮/限位块)在 `catalog/parts-made.json` 里有**真源几何**
#   (`file`/`files` → media/stl/*.stl 或 media/dxf/*.dxf)与体积/质量
#   ⇒ 资产层的网格必须**从那份真源派生**,而不是再抄一份尺寸(抄一份 = 第二份真源
#   ⇒ 必然漂移;app 的 catalog/fidelity.json 已登记的发现也是这个口径)。
# ★ 两种派生口径:
#   · STL ⇒ **顶点包围盒**(包络盒代表):资产层只给外廓;真实件体积/质量记在 catalog;
#   · DXF ⇒ **外廓闭合环**(LINE/ARC 串成的最大闭环)按 catalog 材料规格的板厚拉伸
#     ⇒ 板件真几何(带圆角,因为圆角就在 DXF 的弧里)。
# ★ 算子只认"catalog 条目 id" ⇒ DECLS 里**不写死任何毫米数**(A6 的纪律:形状 = 声明
#   参数经求值器得出;这里声明参数 = 真源出处)。

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def _sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def catalog_item(app_root: str, catalog_id: str):
    """apps/<app>/catalog/parts-made.json ⇒ (整份文档, 条目)(真源登记处)。"""
    path = os.path.join(app_root, "catalog", "parts-made.json")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    for item in doc.get("items") or []:
        if item.get("id") == catalog_id:
            return doc, item
    raise ValueError("catalog 里没有这件:%s(%s)" % (catalog_id, path))


def catalog_source_file(item: dict):
    """件的真源几何文件(相对 app 根):`file` 或 `files[0]`。"""
    rel = item.get("file")
    if rel:
        return rel
    files = item.get("files") or []
    return files[0] if files else None


def stl_geometry_stats(path: str):
    """STL(二进制/ASCII)⇒ 真源几何的统计:顶点包围盒 + **网格实体体积**(毫米)。

    ★ 体积用散度定理从三角面算(=真源网格自己的体积)⇒ 资产层登记时能同时说清
      "包络盒有多大"与"真件有多大" ⇒ 不会把包络当成真件。
    """
    with open(path, "rb") as fh:
        data = fh.read()
    triangles = []
    if data[:5].lower() == b"solid" and b"facet" in data[:512]:
        numbers = re.findall(
            rb"vertex\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)", data)
        for index in range(0, len(numbers) - 2, 3):
            triangles.append(tuple(
                (float(numbers[index + k][0]), float(numbers[index + k][1]),
                 float(numbers[index + k][2])) for k in range(3)))
    else:
        if len(data) < 84:
            raise ValueError("STL 太短:%s" % path)
        count = struct.unpack("<I", data[80:84])[0]
        offset = 84
        for _ in range(count):
            if offset + 50 > len(data):
                break
            values = struct.unpack("<12fH", data[offset:offset + 50])
            offset += 50
            triangles.append(tuple(
                (values[3 + k * 3], values[4 + k * 3], values[5 + k * 3])
                for k in range(3)))
    if not triangles:
        raise ValueError("STL 里没有三角面:%s" % path)
    xs = [p[0] for tri in triangles for p in tri]
    ys = [p[1] for tri in triangles for p in tri]
    zs = [p[2] for tri in triangles for p in tri]
    volume = 0.0
    for a, b, c in triangles:
        volume += (a[0] * (b[1] * c[2] - c[1] * b[2])
                   - a[1] * (b[0] * c[2] - c[0] * b[2])
                   + a[2] * (b[0] * c[1] - c[0] * b[1])) / 6.0
    return {
        "bbox": (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)),
        "volume_mm3": abs(volume),
        "triangles": len(triangles),
    }


def _dxf_arc_points(center, radius, start_deg, end_deg, segments):
    """弧 → 折线点列(含首尾)。DXF 的 start/end angle 是**逆时针**口径。"""
    a0 = math.radians(start_deg)
    a1 = math.radians(end_deg)
    sweep = (a1 - a0) % (2.0 * math.pi)
    if sweep <= 1e-12:
        sweep = 2.0 * math.pi
    points = [(center[0] + radius * math.cos(a0), center[1] + radius * math.sin(a0))]
    for index in range(1, segments + 1):
        angle = a0 + sweep * index / segments
        points.append((center[0] + radius * math.cos(angle),
                       center[1] + radius * math.sin(angle)))
    return points


def dxf_outer_contour(path: str, arc_segments: int = 12):
    """DXF ⇒ **外廓闭合环**(折线点列,毫米)⇒ (点列, 圆角半径表)。

    ★ 口径:只取**切割轮廓**实体(LINE/ARC);CIRCLE=孔、TEXT=刻字,不算外廓。
      把端点相接的实体串成闭环 ⇒ 取**面积最大**的那个环(=外廓;内部槽孔的环更小)。
    ★ 圆角就在 DXF 的弧里 ⇒ 离散成折线后仍是真几何,不必再猜半径。
    """
    import ezdxf
    document = ezdxf.readfile(path)
    pieces = []
    for entity in document.modelspace():
        kind = entity.dxftype()
        if kind == "LINE":
            start = (float(entity.dxf.start.x), float(entity.dxf.start.y))
            end = (float(entity.dxf.end.x), float(entity.dxf.end.y))
            pieces.append((start, end, None))
        elif kind == "ARC":
            center = (float(entity.dxf.center.x), float(entity.dxf.center.y))
            radius = float(entity.dxf.radius)
            arc = _dxf_arc_points(center, radius, float(entity.dxf.start_angle),
                                  float(entity.dxf.end_angle), arc_segments)
            pieces.append((arc[0], arc[-1], (center, radius,
                                             float(entity.dxf.start_angle),
                                             float(entity.dxf.end_angle))))
    if not pieces:
        raise ValueError("DXF 里没有轮廓实体:%s" % path)

    def key(point):
        return (round(point[0], 4), round(point[1], 4))

    incident = {}
    for index, (start, end, _arc) in enumerate(pieces):
        incident.setdefault(key(start), []).append(index)
        incident.setdefault(key(end), []).append(index)

    used = [False] * len(pieces)
    loops = []
    for seed in range(len(pieces)):
        if used[seed]:
            continue
        used[seed] = True
        chain = [(seed, False)]
        cursor = pieces[seed][0]
        origin = key(cursor)
        while True:
            nxt = None
            for candidate in incident.get(key(cursor), []):
                if not used[candidate]:
                    nxt = candidate
                    break
            if nxt is None:
                break
            start, end, _arc = pieces[nxt]
            used[nxt] = True
            if key(start) == key(cursor):
                chain.append((nxt, False))
                cursor = end
            else:
                chain.append((nxt, True))
                cursor = start
            if key(cursor) == origin:
                break
        loops.append(chain)

    best = None
    for chain in loops:
        polygon = []
        radii = []
        for index, reverse in chain:
            start, end, arc = pieces[index]
            if arc is None:
                polygon.append(end if not reverse else start)
                continue
            center, radius, a0, a1 = arc
            radii.append(radius)
            points = _dxf_arc_points(center, radius, a0, a1, arc_segments)
            if reverse:
                points = list(reversed(points))
            polygon.extend(points[1:])
        if len(polygon) < 3:
            continue
        if key(polygon[0]) != key(polygon[-1]):
            continue                      # 没闭合 ⇒ 不是环
        polygon = polygon[:-1]
        area = 0.0
        for i in range(len(polygon)):
            x1, y1 = polygon[i]
            x2, y2 = polygon[(i + 1) % len(polygon)]
            area += x1 * y2 - x2 * y1
        area = abs(area) / 2.0
        if best is None or area > best[0]:
            best = (area, polygon, sorted(set(round(r, 6) for r in radii)))
    if best is None:
        raise ValueError("DXF 里找不到闭合外廓:%s" % path)
    return best[1], best[2]


def catalog_plate_thickness_mm(document: dict, item: dict) -> float:
    """板厚(毫米):从 catalog 的**材料规格**读(如"铝 6061-T6 3 mm" / "激光切割 3 mm")。

    ★ 读不到就报错 —— 板厚**不许猜**(第二份尺寸真源的入口就在这里)。"""
    material = str(item.get("material") or "")
    candidates = [material]
    materials = document.get("materials") or {}
    spec = materials.get(material)
    if isinstance(spec, dict):
        candidates.append(str(spec.get("process") or ""))
        candidates.append(str(spec.get("note") or ""))
    for text in candidates:
        found = re.search(r"(\d+(?:\.\d+)?)\s*mm", text)
        if found:
            return float(found.group(1))
    raise ValueError("catalog 里读不到板厚:%s(材料=%r)" % (item.get("id"), material))


def prism_mesh(polygon, thickness):
    """2D 外廓(米,逆时针)沿 z 拉伸成板件 ⇒ (顶点, 三角面)。

    ★ 上下盖用**扇形三角化**(外廓是凸的圆角矩形 ⇒ 扇心在形心,无退化三角形);
      侧壁逐边两三角形 ⇒ 闭合水密(边界边 0 ⇒ A2 体检绿)。
    """
    count = len(polygon)
    half = thickness / 2.0
    cx = sum(p[0] for p in polygon) / count
    cy = sum(p[1] for p in polygon) / count
    vertices = []
    for z in (-half, half):
        vertices.append([round(cx, 9), round(cy, 9), round(z, 9)])
        for point in polygon:
            vertices.append([round(point[0], 9), round(point[1], 9), round(z, 9)])
    top_center = count + 1
    triangles = []
    for i in range(count):
        j = (i + 1) % count
        bottom_i = 1 + i
        bottom_j = 1 + j
        top_i = top_center + 1 + i
        top_j = top_center + 1 + j
        triangles.append([0, bottom_j, bottom_i])        # 底盖(外法线 -z)
        triangles.append([top_center, top_i, top_j])      # 顶盖(外法线 +z)
        triangles.append([bottom_i, bottom_j, top_j])     # 侧壁
        triangles.append([bottom_i, top_j, top_i])
    return vertices, triangles


def made_source_geometry(node: dict, args):
    """**真源派生**:几何从 catalog 登记的真源文件派生 ⇒ 不手搓第二份尺寸。

    ★ 声明只给"件 id"(catalog 条目)⇒ 尺寸/体积/质量一律来自真源文件与 catalog。
    """
    app = node["app"]
    catalog_id = node["catalog_id"]
    app_root = os.path.join(REPO_ROOT, "apps", app)
    document, item = catalog_item(app_root, catalog_id)
    relative = catalog_source_file(item)
    if not relative:
        raise ValueError("catalog 条目没有真源文件:%s" % catalog_id)
    source_path = os.path.join(app_root, relative)
    extension = os.path.splitext(relative)[1].lower()
    derived = {
        "catalog": "catalog/parts-made.json",
        "catalog_id": catalog_id,
        "file": relative,
        "sha256": _sha256_of(source_path),
    }

    if extension == ".stl":
        # —— STL ⇒ 顶点包围盒(包络盒代表)——
        stats = stl_geometry_stats(source_path)
        x0, x1, y0, y1, z0, z1 = stats["bbox"]
        size = [(x1 - x0) / 1000.0, (y1 - y0) / 1000.0, (z1 - z0) / 1000.0]
        vertices, normals, triangles = rounded_box(size, args.radius, args.segments)
        volume = rounded_box_volume(size, args.radius)
        catalog_volume = item.get("volume_mm3")
        summary = ("包络盒代表(几何 = catalog 真源 %s 的**顶点包围盒** %.1f×%.1f×%.1f mm;"
                   "资产层只给外廓,真源网格体积 %.1f mm³)"
                   % (relative, size[0] * 1000, size[1] * 1000, size[2] * 1000,
                      stats["volume_mm3"]))
        derived["derivation"] = "stl-vertex-bbox"
        derived["kind"] = "包络盒代表"
        derived["size_mm"] = [round(v * 1000, 3) for v in size]
        derived["source_volume_mm3"] = round(stats["volume_mm3"], 3)
        derived["source_triangles"] = stats["triangles"]
        if catalog_volume is not None:
            derived["catalog_volume_mm3"] = catalog_volume
        if item.get("mass_g") is not None:
            derived["catalog_mass_g"] = item.get("mass_g")
        derived["summary"] = summary
        return dict(vertices=vertices, normals=normals, triangles=triangles,
                    volume=volume, kind="made-envelope", note=summary,
                    resolved_size=size, derived_from=derived)

    if extension == ".dxf":
        # —— DXF ⇒ 外廓闭合环 + catalog 板厚 ⇒ 板件真几何 ——
        polygon_mm, radii = dxf_outer_contour(source_path)
        thickness_mm = catalog_plate_thickness_mm(document, item)
        polygon = [(x / 1000.0, y / 1000.0) for (x, y) in polygon_mm]
        signed = 0.0
        for i in range(len(polygon)):
            x1, y1 = polygon[i]
            x2, y2 = polygon[(i + 1) % len(polygon)]
            signed += x1 * y2 - x2 * y1
        if signed < 0:
            polygon = list(reversed(polygon))       # 统一成逆时针 ⇒ 侧壁外法线朝外
        thickness = thickness_mm / 1000.0
        vertices, triangles = prism_mesh(polygon, thickness)
        volume = shoelace(polygon) * thickness
        xs = [p[0] for p in polygon]
        ys = [p[1] for p in polygon]
        size = [max(xs) - min(xs), max(ys) - min(ys), thickness]
        radius_text = "/".join("%.1f" % r for r in radii) if radii else "—"
        summary = ("板件真几何(几何 = catalog 真源 %s 的**外廓闭合环** %.1f×%.1f mm,"
                   "圆角 r=%s mm;板厚 %.1f mm 取自 catalog 材料规格;体积按实心外廓计,孔未扣)"
                   % (relative, size[0] * 1000, size[1] * 1000, radius_text, thickness_mm))
        derived["derivation"] = "dxf-outer-contour"
        derived["kind"] = "外廓板件(真几何)"
        derived["size_mm"] = [round(v * 1000, 3) for v in size]
        derived["corner_radius_mm"] = radii
        derived["thickness_mm"] = thickness_mm
        derived["source_volume_mm3"] = round(volume * 1e9, 3)
        derived["summary"] = summary
        return dict(vertices=vertices, triangles=triangles, volume=volume,
                    kind="made-plate", note=summary, resolved_size=size,
                    derived_from=derived)

    raise ValueError("真源格式不认识:%s(%s)" % (extension, relative))


def eval_tree(node, size, args, geoms, parts):
    """**求值器**:特征树 → {vertices, normals?, triangles, volume, kind, note, shell?}。

    ★ 每个算子的体积都有**解析式**(A7 用同一求值器重算 ⇒ 与资产 provenance 比对);
    ★ 词汇封闭:rounded_box / cylinder / washer / threaded_rod / extrude_rail /
      bench / frame / shell / bed_shell / fan / made_source —— 加形状 = 加算子,
      不是加分派分支。"""
    op = node["op"]
    ctx = {"size": size, "parts": parts}
    rr = lambda x: resolve_ref(x, ctx, geoms)
    seg = args.cylinder_segments

    if op == "made_source":
        # ★ 真源派生(STL 包围盒 / DXF 外廓):尺寸来自真源文件,不来自本函数的入参
        #   ⇒ A7 重算时同样从真源派生 ⇒ 逐字节可复现。
        return made_source_geometry(node, args)

    if op == "rounded_box":
        v, n, t = rounded_box(size, args.radius, args.segments)
        # ★ M8b':体积扣圆角(与精确档 OCCT 同构公式;此前按尖角盒 ⇒ BOM 质量偏大 11.8%)
        vol = rounded_box_volume(size, args.radius)
        return dict(vertices=v, normals=n, triangles=t, volume=vol,
                    kind="rounded-box",
                    note="圆角盒(默认树):倒角 %.1f mm(体积含圆角扣除,与精确档同构)" % (args.radius * 1000))
    if op == "cylinder":
        axis, d, L = node["axis"], rr(node["diameter"]), rr(node["length"])
        v, n, t = cylinder(d, L, seg)
        if axis != "z":
            rot = {"x": (2, 0, 1), "y": (1, 2, 0)}[axis]
            v = [[p[rot[0]], p[rot[1]], p[rot[2]]] for p in v]
            n = [[p[rot[0]], p[rot[1]], p[rot[2]]] for p in n]
        return dict(vertices=v, normals=n, triangles=t,
                    volume=math.pi / 4.0 * d * d * L, kind="cylinder",
                    note="圆柱(轴 %s):∅%.1f × %.1f mm · %d 段" % (axis, d * 1000, L * 1000, seg))
    if op == "washer":
        axis, od, h = node["axis"], rr(node["od"]), rr(node["h"])
        idm = rr(node["id"])
        v, t = washer_mesh(od, idm, h)
        if axis != "z":
            rot = {"x": (2, 0, 1), "y": (1, 2, 0)}[axis]
            v = [[p[rot[0]], p[rot[1]], p[rot[2]]] for p in v]
        vol = math.pi / 4.0 * (od * od - idm * idm) * h
        return dict(vertices=v, triangles=t, volume=vol, kind="washer",
                    note="带孔件(环,轴 %s):外径 %.1f · 孔径 %.1f · 高 %.1f mm"
                         % (axis, od * 1000, idm * 1000, h * 1000))
    if op == "threaded_rod":
        axis, d, L = node["axis"], rr(node["diameter"]), rr(node["length"])
        pitch = rr(node.get("pitch", 0.008))
        # ★ 外径=声明直径:螺纹波幅内含在直径里 ⇒ 核心半径 = d/2 / 1.18(depth=0.18·r);
        #   分段压到 16(长丝杠三角形数 ≤ 预算;剪影螺纹仍真)。
        core_r = d / 2.0 / 1.18
        v, t = threaded_rod(core_r, L, pitch, segments=16)
        if axis != "z":
            rot = {"x": (2, 0, 1), "y": (1, 2, 0)}[axis]
            v = [[p[rot[0]], p[rot[1]], p[rot[2]]] for p in v]
        # ★ 螺纹沟槽计入(平均半径口径):外径 d,核心 r=d/2/1.18,波幅 0.18r ⇒
        #   平均直径 = d×(1+0.18/2)/1.18 = 0.9237d ⇒ 体积 = π/4·(0.9237d)²·L
        #   (与网格实测对账 1.01/1.21 = 0.835 ≈ 0.853 理论,差 <2%)。
        _k = (1.0 + 0.18 / 2.0) / 1.18
        vol = math.pi / 4.0 * (_k * d) ** 2 * L
        return dict(vertices=v, triangles=t, volume=vol, kind="threaded-rod",
                    note="丝杠(轴 %s):∅%.1f × %.1f mm · 螺距 %.1f mm"
                         % (axis, d * 1000, L * 1000, pitch * 1000))
    if op == "extrude_rail":
        axis, li = node["axis"], node["length_i"]
        L = size[li]
        if "cross_i" in node:  # 矩形截面(带条/矩形导轨 ⇒ 包络与声明逐轴一致)
            i0, i1 = node["cross_i"]
            cw, ch = size[i0], size[i1]
        else:
            cw = ch = max(size[i] for i in range(3) if i != li)
        v, t = extrude_profile(rail_profile(cw, ch), L, axis)
        vol = shoelace(rail_profile(cw, ch)) * L
        return dict(vertices=v, triangles=t, volume=vol, kind="rail",
                    note="矩形导轨/带条:截面 %.1f×%.1f mm · 长 %.0f mm(轴 %s)"
                         % (cw * 1000, ch * 1000, L * 1000, axis))
    if op == "bench":
        w, d, h = size
        v, n, t = bench_geometry(w, d, h)
        inset, leg, top = 0.06, 0.05, 0.04
        vol = (w * d * top + 4 * leg * leg * (h - top)
               + (w - 2 * inset) * (d - 2 * inset) * 0.02
               + 2 * (w - 2 * inset) * 0.03 * 0.03)
        return dict(vertices=v, normals=n, triangles=t, volume=vol, kind="bench",
                    note="工作台(支撑件):台面+四腿+搁板+横撑")
    if op == "frame":
        leg = rr(node["leg"])
        v, t = profile_frame(size[0], size[1], size[2], leg=leg)
        total_len = 4 * size[2] + 4 * (size[0] - 2 * leg) + 4 * (size[1] - 2 * leg)
        vol = shoelace(alu_profile(leg)) * total_len
        shell = {"wall_m": leg,
                 "solid_volume_m3": round(vol, 9),
                 "bbox_volume_m3": round(size[0] * size[1] * size[2], 9),
                 "volume_ratio": round(vol / (size[0] * size[1] * size[2]), 6),
                 "openings": [{"face": "all", "note": "框架四面敞开"}],
                 "internals": [], "criterion": "volume_ratio <= 0.35 或 整面开放(A5)"}
        return dict(vertices=v, triangles=t, volume=vol, kind="profile-frame",
                    note="型材框架:四立柱+顶/底横梁(截面 %.0f mm 铝型材)" % (leg * 1000),
                    shell=shell)
    if op == "shell":
        wall = rr(node["wall"])
        window = node.get("window")
        win = {"w": rr(window["w"]), "h": rr(window["h"]), "cz": rr(window.get("cz", 0.0))} if window else None
        v, t, vol = shell_box(size, wall=wall, window=win)
        openings = ([{"face": "y-", "w": win["w"], "h": win["h"], "area_m2": win["w"] * win["h"]}] if win else [])
        shell = {"wall_m": wall, "solid_volume_m3": round(vol, 9),
                 "bbox_volume_m3": round(size[0] * size[1] * size[2], 9),
                 "volume_ratio": round(vol / (size[0] * size[1] * size[2]), 6),
                 "openings": openings, "internals": node.get("internals", []),
                 "criterion": "volume_ratio <= 0.35 或 整面开放(A5)"}
        return dict(vertices=v, triangles=t, volume=vol, kind="shell",
                    note="薄壁机壳:板厚 %.0f mm 铝板%s(非实心块)"
                         % (wall * 1000,
                            " · 前窗 %.0f×%.0f mm" % (win["w"] * 1000, win["h"] * 1000) if win else ""),
                    shell=shell)
    if op == "bed_shell":
        top = rr(node.get("top", 0.008))
        wall = rr(node.get("wall", 0.003))
        v, t, vol = bed_shell(size, top=top, wall=wall)
        shell = {"wall_m": wall, "solid_volume_m3": round(vol, 9),
                 "bbox_volume_m3": round(size[0] * size[1] * size[2], 9),
                 "volume_ratio": round(vol / (size[0] * size[1] * size[2]), 6),
                 "openings": [{"face": "z-", "w": size[0], "h": size[1],
                               "area_m2": size[0] * size[1]}],
                 "internals": [], "criterion": "整面开放(A5)"}
        return dict(vertices=v, triangles=t, volume=vol, kind="bed-shell",
                    note="工作台面(薄壁):上面板 %.0f mm + 裙板 %.0f mm · 底面开放"
                         % (top * 1000, wall * 1000),
                    shell=shell)
    if op == "fan":
        v, n, t = fan_geometry(size)
        od = 0.86 * min(size[0], size[2])
        depth = 0.012
        vol = (_vol_box(*size)
               + math.pi / 4.0 * (od * od - (od * 0.82) ** 2) * depth
               + math.pi / 4.0 * (od * 0.30) ** 2 * 1.6 * depth)
        return dict(vertices=v, normals=n, triangles=t, volume=vol, kind="fan",
                    note="风机:机箱+风扇圈+轮毂")
    raise ValueError("未知算子:%s(求值器词汇封闭)" % op)



def _orient_outward(vertices, triangles, normals):
    """**把网格的面朝向统一到"朝外"**(带符号体积 > 0)。

    > 为什么需要：实测 **124/135 资产的有符号体积 < 0**(面朝内)⇒ CAD 里实体是内翻的,
    > 布尔/测量/质量不可信(而 3D 打印切片器会自己纠正 ⇒ 打印看不出来,所以一直没被抓)。
    > 做法：**一处**修(在写出前),比改十个构造器稳;法线同步翻转(否则渲染背面变暗)。
    > 返回 (顶点, 三角, 法线, 是否翻转过)。
    """
    vol = 0.0
    for t in triangles:
        try:
            a, b, c = t[0], t[1], t[2]
        except (IndexError, TypeError):
            continue
        p1, p2, p3 = vertices[a], vertices[b], vertices[c]
        vol += (
            p1[0] * (p2[1] * p3[2] - p3[1] * p2[2])
            - p1[1] * (p2[0] * p3[2] - p3[0] * p2[2])
            + p1[2] * (p2[0] * p3[1] - p3[0] * p2[1])
        ) / 6.0
    if vol >= 0:
        return vertices, triangles, normals, False
    # 反转每个三角的绕向
    flipped = [[t[0], t[2], t[1]] for t in triangles]
    # 法线同步翻转(渲染背面会变暗)
    new_normals = [[-n[0], -n[1], -n[2]] for n in normals] if normals else normals
    return vertices, flipped, new_normals, True


def main() -> int:
    parser = argparse.ArgumentParser(description="批量生成装配件几何资产")
    parser.add_argument("--app", required=True, help="应用目录(如 apps/laser-engraver)")
    parser.add_argument("--radius", type=float, default=0.0035, help="圆角半径(米)")
    parser.add_argument("--segments", type=int, default=4, help="每个面的网格分段")
    parser.add_argument("--cylinder-segments", type=int, default=64, help="圆柱分段")
    parser.add_argument("--created", default="2026-11-21", help="出处里的创建日期")
    parser.add_argument("--only", default="",
                        help="★ 只重生成这些 part_id(逗号分隔)⇒ 避免碰其它资产的字节"
                             "(例如人手参照体由 tools/package/build_telehand_hand.py 自己生成)")
    args = parser.parse_args()

    app_root = args.app
    app_name = os.path.basename(app_root.rstrip("/"))
    with open(os.path.join(app_root, "catalog", "visual-map.json"), encoding="utf-8") as fh:
        visual = json.load(fh)
    with open(resolve_space_path(app_root), encoding="utf-8") as fh:
        space = json.load(fh)

    # 成员的形状与尺寸(唯一真源 = 空间 geom_*;映射表 size:null ⇒ 继承)。
    geoms = member_geoms(space)

    # 全件尺寸表(供 `$part` 跨件参数引用;同一真源解析,不发明)
    part_sizes = {}
    for part in visual.get("parts", []):
        s = resolve_size(part, geoms)
        if s:
            part_sizes[part["part_id"]] = s

    out_dir = os.path.join(app_root, "assets", "meshes")
    os.makedirs(out_dir, exist_ok=True)
    count = 0
    for part in visual.get("parts", []):
        part_id = part["part_id"]
        if args.only and part_id not in args.only.split(","):
            continue
        # ★ **由 glTF 导入的件不由程序化生成**(否则会被覆盖)。
        #   来源文件在 `assets/src/<part_id>.glb` ⇒ 导入命令见 tools/import_gltf.py。
        source_glb = os.path.join(app_root, "assets", "src", f"{part_id}.glb")
        if os.path.isfile(source_glb):
            print(f"  · 跳过 {part_id}(由 glTF 导入:{os.path.relpath(source_glb, app_root)})")
            continue
        size = resolve_size(part, geoms)
        if not size:
            print(f"  · 跳过 {part_id}(映射表与成员 geom_* 都没有尺寸 ⇒ 不猜)")
            continue
        info = geoms.get(part.get("member_id", ""), None)
        shape = info[0] if info else "box"
        # ★ **声明 + 求值器**(ADR-0052 §2:形状 = 声明参数经求值器得出;
        #   特征树在 DECLS 里是**数据**,生成器里没有任何按 part_id 分派的分支;
        #   默认树 = 圆角盒,也是显式声明)。
        node = DECLS.get(app_name, {}).get(part_id, DEFAULT_NODE)
        info = eval_tree(node, size, args, geoms, part_sizes)
        vertices, triangles = info["vertices"], info["triangles"]
        kind, note = info["kind"], info["note"]
        solid_vol = info["volume"]
        shell_info = info.get("shell")
        # ★ **真源派生的件**:尺寸以**真源派生的尺寸**为准(STL 包围盒 / DXF 外廓+板厚),
        #   出处(文件 + sha256 + 派生口径)登记进 provenance ⇒ 资产清单里可查。
        derived = info.get("derived_from")
        if derived:
            size = info.get("resolved_size") or size
        # ★ 焊接重合顶点:闭合原语 ⇒ 边界边清零 ⇒ 水密;组合板件剩余边界边如实登记。
        # ★ 绕向纠正必须在**焊接前**:焊接前每顶点属于单一面 ⇒ 法线=该面法线,
        #   fix_winding 的逐面判定精确;焊后顶点被共享,平均法线会把判定带偏
        #   (实测 camera 322/972 面被带偏 ⇒ 散度体积错 1/3,M8b' A7 抓住)。
        normals = compute_normals(vertices, triangles)
        fix_winding(vertices, normals, triangles)
        vertices, triangles = weld_vertices(vertices, triangles)
        # ★ 法线/绕向一致性交给 trimesh(fix_normals:沿边传播一致化 + 外向定符号);
        #   自研 fix_winding/_orient_outward 在圆角+焊接的共享顶点处不可靠
        #   (实测 camera 散度体积错 3 倍)。tools/ 是测量脚本层,豁免第三方(ADR 先例)。
        try:
            import trimesh as _trimesh
            _mesh = _trimesh.Trimesh(vertices=vertices, faces=triangles, process=True)
            _mesh.update_faces(_mesh.nondegenerate_faces())
            _mesh.merge_vertices()
            _mesh.fix_normals()
            vertices = [[float(x) for x in v] for v in _mesh.vertices]
            triangles = [[int(i) for i in f] for f in _mesh.faces]
        except ImportError:
            pass  # trimesh 缺席 ⇒ 保持自研链(_orient_outward 兜底)
        boundary = boundary_edges(vertices, triangles)
        # ★ 焊后/合并后重算法线(索引对齐最终顶点;否则 A2 体检"法线数≠顶点数")
        normals = compute_normals(vertices, triangles)
        # ★★ 再做一次**外向化**(有符号体积 > 0):fix_winding 只保证"绕向与法线一致"
        #   (渲染正确),**不保证朝外** ⇒ 实测 124/135 资产面朝内 ⇒ CAD 里实体内翻、
        #   布尔/测量不可信(打印切片器会自己纠正 ⇒ 打印看不出来,所以一直没被抓)。
        vertices, triangles, normals, _flipped = _orient_outward(vertices, triangles, normals)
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
        # ★ **薄壁判据的量化字段**(A5 读)+ **生成方式**(A7 读:声明可重算)。
        asset["provenance"]["watertight"] = {"boundary_edges": boundary,
                                            "watertight": boundary == 0,
                                            "note": "边引用恰 2 次 = 水密;组合板件为多实体叠加 ⇒ 显式登记"}
        if shell_info:
            asset["provenance"]["shell"] = shell_info
        if derived:
            # ★ 真源派生的件 ⇒ 把"从哪来、怎么派生"写进出处(资产清单会原样带上):
            #   source.derived_* ⇒ 清单条目里能直接看到"包络盒代表/外廓板件 + 真源文件 + sha256"。
            asset["provenance"]["derived_from"] = derived
            asset["provenance"]["source"] = {
                "id": "meshgen",
                "version": "1.0",
                "derivation": derived.get("derivation"),
                "kind": derived.get("kind"),
                "source_file": derived.get("file"),
                "source_sha256": derived.get("sha256"),
                "summary": derived.get("summary"),
            }
        asset["provenance"]["generation"] = {
            "mode": "declarative-feature-tree",
            "tree": node,
            "resolved_params": {
                "size": size,
                "volume_m3": round(solid_vol, 9),
                "note": "体积 = 特征树解析式(A7 用同一求值器重算比对);尺寸引用真源 size/geom_*",
            },
        }
        with open(path, "w", encoding="utf-8") as fh:
            # ★ **字节稳定**：`sort_keys=True` ⇒ 与 Python 的 hash 随机化**无关**
            #   (实测：不设 PYTHONHASHSEED 时同一份输入会写出**不同的字节** ⇒ 资产哈希漂移
            #    ⇒ 资产清单随即过期 ⇒ mesh-export 的"资产字节锁"报红 ⇒ 两项门禁变红)。
            json.dump(asset, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
            fh.write("\n")
        count += 1
    print(f"写了 {count} 份几何资产 → {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
