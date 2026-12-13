#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**UV 落位机检**(G3)—— 从渲染结果**反解 UV**,再和**解析投影**对账。

★ 怎么做到"图案按 UV 落位"这件事**可判定**:
  1. 探针贴图 `uv_ramp` 的 albedo = `(255·u, 255·v, 128)` ⇒ 在**白底 + multiply + 平直着色**
     下,渲出来的像素**就是**采样点的 (u, v);
  2. 探针机位是**已知**的(夹具写的交接面)⇒ 可以把每个像素**反投影**到探针平面,
     再按网格的 UV 布局算出**应该**是多少;
  3. ⇒ 两者之差 = "落位误差" ⇒ 误差小 ⇒ UV 真的被用对了(含 V 轴朝向、比例、偏移)。

★ 另外两条:
  · **接缝外无拉伸**:真 UV 映射在平面上是**射影变换**⇒ **等 u 线在画面里必须是直线**
    ⇒ 把像素按 u 分箱、每箱拟合一条直线 ⇒ 残差大 ⇒ 拉伸了;
  · **盒投影回落对照**:同一件**去掉 uvs[]** 再渲一遍 ⇒ 落位误差必须**大得多**
    ⇒ 证明"落位"确实由 UV 决定(而不是碰巧对了)。

★ 只用标准库(不装包、不联网)。退出码:0 通过 · 1 不过 · 2 用法错。
"""

import argparse
import json
import os
import math
import sys

# 探针网格的 UV 布局(与 tools/gen_uv_probe.py 一致):u ∝ (x+y)、v ∝ (x−y),跨度 [0.05,0.95]。
UV_MIN = 0.05
UV_SPAN = 0.9
PLATE_SIZE = 0.2


def sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def cross(a, b):
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def normalize(v):
    length = math.sqrt(dot(v, v))
    if length < 1.0e-12:
        raise ValueError("方向退化")
    return [v[i] / length for i in range(3)]


class Camera:
    """相机模型(与 obs.rs 的 `Basis` + 投影**同一套口径**)。"""

    def __init__(self, pose_doc, width, height):
        intr = pose_doc["camera"]["intrinsics"]
        extr = pose_doc["camera"]["extrinsics"]
        self.eye = list(extr["eye"])
        self.target = list(extr["target"])
        self.up_hint = list(extr["up"])
        pixel_size_m = float(intr["pixel_size_um"]) * 1.0e-6
        self.focal_px = float(intr["lens_focal_len_m"]) / pixel_size_m
        self.width = width
        self.height = height
        self.cx = (width - 1) / 2.0
        self.cy = (height - 1) / 2.0
        self.forward = normalize(sub(self.target, self.eye))
        self.right = normalize(cross(self.forward, self.up_hint))
        self.up = cross(self.right, self.forward)

    def to_camera(self, point):
        delta = sub(point, self.eye)
        return [
            dot(delta, self.right),
            dot(delta, self.up),
            dot(delta, self.forward),
        ]

    def project(self, point):
        """世界点 → 屏幕像素坐标(与 obs.rs 的投影公式一致)。"""
        cam = self.to_camera(point)
        if cam[2] <= 0.0:
            return None
        return [
            self.cx + self.focal_px * cam[0] / cam[2],
            self.cy - self.focal_px * cam[1] / cam[2],
        ]

    def ray_to_plane(self, px, py, plane_z):
        """像素 → 平面 z = plane_z 上的世界点。"""
        sx = px + 0.5
        sy = py + 0.5
        dx = (sx - self.cx) / self.focal_px
        dy = -(sy - self.cy) / self.focal_px
        direction = [
            self.right[i] * dx + self.up[i] * dy + self.forward[i] for i in range(3)
        ]
        if abs(direction[2]) < 1.0e-12:
            return None
        t = (plane_z - self.eye[2]) / direction[2]
        return [self.eye[i] + t * direction[i] for i in range(3)]


def expected_uv(x, y):
    """探针网格的 UV 布局(u ∝ x+y、v ∝ x−y;跨度 [0.05,0.95])。"""
    u = UV_MIN + UV_SPAN * ((x + y + PLATE_SIZE) / (2.0 * PLATE_SIZE))
    v = UV_MIN + UV_SPAN * ((x - y + PLATE_SIZE) / (2.0 * PLATE_SIZE))
    return u, v


def load_render(path):
    rgb_path = os.path.join(path, "raw", "frame_00000.rgb")
    mask_path = os.path.join(path, "raw", "frame_00000.mask")
    with open(rgb_path, "rb") as fh:
        rgb = fh.read()
    with open(mask_path, "rb") as fh:
        mask = fh.read()
    return rgb, mask


def probe_pixels(rgb, mask, width, height, stride=3):
    """探针的像素(掩码 = 1)⇒ [(px, py, u, v)]。"""
    out = []
    for index in range(0, len(mask), 2):
        value = mask[index] | (mask[index + 1] << 8)
        if value != 1:
            continue
        pixel = index // 2
        py = pixel // width
        px = pixel - py * width
        if px % stride or py % stride:
            continue
        offset = pixel * 3
        out.append((px, py, rgb[offset] / 255.0, rgb[offset + 1] / 255.0))
    return out


def landing_error(rgb, mask, width, height, camera, plane_z=0.0):
    """落位误差:RMS(反解 UV − 解析 UV)。"""
    samples = probe_pixels(rgb, mask, width, height)
    if not samples:
        return None, 0
    sum_u = 0.0
    sum_v = 0.0
    count = 0
    worst = 0.0
    for px, py, u, v in samples:
        point = camera.ray_to_plane(px, py, plane_z)
        if point is None:
            continue
        want_u, want_v = expected_uv(point[0], point[1])
        du = u - want_u
        dv = v - want_v
        sum_u += du * du
        sum_v += dv * dv
        count += 1
        worst = max(worst, abs(du), abs(dv))
    if count == 0:
        return None, 0
    rms = math.sqrt((sum_u + sum_v) / (2.0 * count))
    return rms, count


def contour_straightness(rgb, mask, width, height, bands=24):
    """**等 u 线是不是直线**(射影映射 ⇒ 直线;拉伸 ⇒ 弯)。

    ⇒ 把探针像素按**反解出来的 u** 分箱,每箱用**总体最小二乘**拟合一条直线,
      再算点到直线的 RMS 距离(相对该箱的空间尺度)。
    """
    samples = probe_pixels(rgb, mask, width, height, stride=2)
    if not samples:
        return None
    lows = [s[2] for s in samples]
    low = min(lows)
    high = max(lows)
    if high - low < 1.0e-6:
        return None
    buckets = [[] for _ in range(bands)]
    for px, py, u, _v in samples:
        index = int((u - low) / (high - low) * bands)
        index = max(0, min(bands - 1, index))
        buckets[index].append((px, py))
    worst = 0.0
    used = 0
    for bucket in buckets:
        if len(bucket) < 20:
            continue
        used += 1
        n = float(len(bucket))
        mx = sum(p[0] for p in bucket) / n
        my = sum(p[1] for p in bucket) / n
        sxx = sum((p[0] - mx) ** 2 for p in bucket)
        syy = sum((p[1] - my) ** 2 for p in bucket)
        sxy = sum((p[0] - mx) * (p[1] - my) for p in bucket)
        # 最小二乘直线(主方向):法向 = (sxy, (sxx - syy)/2) 的正交归一化。
        nx = sxy
        ny = 0.5 * (sxx - syy)
        length = math.hypot(nx, ny)
        if length < 1.0e-9:
            continue
        nx /= length
        ny /= length
        distances = [abs((p[0] - mx) * nx + (p[1] - my) * ny) for p in bucket]
        rms = math.sqrt(sum(d * d for d in distances) / n)
        # 该箱的**横向宽度**(等 u 线之间的那条带有多宽)⇒ 直线时 rms/宽度 ≈ 1/√3;
        #   等 u 线是弯的 ⇒ 宽度用不满 ⇒ 比值趋近 1。
        spread = max(distances)
        if spread < 1.0e-6:
            continue
        worst = max(worst, rms / spread)
    if used == 0:
        return None
    return worst


def main() -> int:
    parser = argparse.ArgumentParser(description="UV 落位机检")
    parser.add_argument("--current", required=True, help="带 UV 的那一次渲染目录")
    parser.add_argument("--baseline", required=True, help="去掉 uvs[] 的那一次渲染目录(盒投影)")
    parser.add_argument("--pose", required=True, help="交接面 json(相机参数)")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--max-rms", type=float, default=0.02, help="落位 RMS 的上限")
    parser.add_argument("--min-ratio", type=float, default=3.0, help="盒投影误差 / UV 误差 的下限")
    args = parser.parse_args()

    with open(args.pose, encoding="utf-8") as fh:
        pose_doc = json.load(fh)
    camera = Camera(pose_doc, args.width, args.height)

    rgb, mask = load_render(args.current)
    rms, count = landing_error(rgb, mask, args.width, args.height, camera)
    if rms is None:
        print("    探针一个像素都没有(渲染没出东西?)")
        return 1
    base_rgb, base_mask = load_render(args.baseline)
    base_rms, _ = landing_error(base_rgb, base_mask, args.width, args.height, camera)
    straight = contour_straightness(rgb, mask, args.width, args.height)

    print(f"    探针像素(抽样) {count} · 落位 RMS {rms:.5f} · 盒投影 RMS {base_rms:.5f}")
    if straight is not None:
        print(f"    等 u 线的弯曲度(相对尺度) {straight:.4f}")
    problems = []
    if rms > args.max_rms:
        problems.append(f"落位 RMS {rms:.5f} > {args.max_rms} ⇒ UV 落位不对")
    if base_rms is None or base_rms < rms * args.min_ratio:
        problems.append(
            f"盒投影的落位误差({base_rms})没有明显大于 UV 的({rms})"
            f" ⇒ 分辨不出\"按 UV 落位\""
        )
    if straight is not None and straight > 0.8:
        problems.append(
            f"等 u 线不直(弯曲度 {straight:.4f} > 0.8;直线时应 ≈ 0.58)⇒ 贴图被拉伸了"
        )
    for problem in problems:
        print(f"    ✗ {problem}")
    if problems:
        return 1
    print("    ✓ 落位对得上解析投影 · 盒投影明显对不上 · 等 u 线是直线")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
