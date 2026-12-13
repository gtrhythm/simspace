#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**各向异性过滤机检**(G3)—— 掠射机位上的"清晰度提升"与"按足迹平均"。

★ 两条判据(阈值都来自实测,见 store-checks §63):

  ① **清晰度提升**(沿**未压缩**方向):
     各向同性滤波的 mip 层由足迹的**长轴**决定 ⇒ 掠射角下**未压缩方向也被糊掉**;
     各向异性滤波的 mip 层由**短轴**决定 + 沿长轴多抽样 ⇒ **未压缩方向保住细节**。
     ⇒ 判据:沿未压缩方向的梯度,各向异性 **明显大于** 各向同性。

  ② **按足迹平均**(不是单点采样):
     高抽样(16 抽)≈ 足迹平均的正确解 ⇒ 各向异性应当**更接近**它。

★ 方向怎么定:用**解析投影**算出 UV 对屏幕的雅可比 ⇒ 奇异值给出长轴/短轴
  (长轴 = 屏幕里被压缩的方向)⇒ 与渲染器用的是同一套导数口径。

★ 只用标准库(不装包、不联网)。退出码:0 通过 · 1 不过 · 2 用法错。
"""

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_uv_landing import Camera  # noqa: E402

# 探针网格的 UV 布局(与 tools/gen_uv_probe.py 一致):u ∝ (x+y)、v ∝ (x−y)。
DU_DX = 0.9 / 0.4
DU_DY = 0.9 / 0.4
DV_DX = 0.9 / 0.4
DV_DY = -0.9 / 0.4


def load_frame(path, width, height):
    with open(os.path.join(path, "raw", "frame_00000.rgb"), "rb") as fh:
        rgb = fh.read()
    with open(os.path.join(path, "raw", "frame_00000.mask"), "rb") as fh:
        mask = fh.read()
    lum = bytearray(width * height)
    for index in range(width * height):
        offset = index * 3
        lum[index] = (rgb[offset] * 77 + rgb[offset + 1] * 150 + rgb[offset + 2] * 29) >> 8
    return lum, mask


def interior_pixels(mask, width, height, radius=3):
    """探针的**内部**像素(去掉边缘 ⇒ 梯度不被轮廓污染)。"""
    out = []
    for index in range(0, len(mask), 2):
        value = mask[index] | (mask[index + 1] << 8)
        if value != 1:
            continue
        pixel = index // 2
        py = pixel // width
        px = pixel - py * width
        if px < radius or py < radius or px >= width - radius or py >= height - radius:
            continue
        # 邻域必须**全是**探针 ⇒ 否则梯度跨到背景上。
        ok = True
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                other = (pixel + dy * width + dx) * 2
                if (mask[other] | (mask[other + 1] << 8)) != 1:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            out.append((px, py, pixel))
    return out


def screen_directions(camera):
    """UV 对屏幕的雅可比 ⇒ 奇异向量(屏幕方向)。"""
    eps = 1.0e-4
    origin = [0.0, 0.0, 0.0]
    dx_axis = [eps, 0.0, 0.0]
    dy_axis = [0.0, eps, 0.0]
    px_plus = camera.project([origin[i] + dx_axis[i] for i in range(3)])
    px_minus = camera.project([origin[i] - dx_axis[i] for i in range(3)])
    py_plus = camera.project([origin[i] + dy_axis[i] for i in range(3)])
    py_minus = camera.project([origin[i] - dy_axis[i] for i in range(3)])
    if None in (px_plus, px_minus, py_plus, py_minus):
        raise ValueError("投影退化")
    # S = d(px,py)/d(x,y)
    sxx = (px_plus[0] - px_minus[0]) / (2 * eps)
    sxy = (py_plus[0] - py_minus[0]) / (2 * eps)
    syx = (px_plus[1] - px_minus[1]) / (2 * eps)
    syy = (py_plus[1] - py_minus[1]) / (2 * eps)
    det = sxx * syy - sxy * syx
    if abs(det) < 1.0e-12:
        raise ValueError("屏幕雅可比退化")
    # inv(S) = d(x,y)/d(px,py)
    ixx = syy / det
    ixy = -sxy / det
    iyx = -syx / det
    iyy = sxx / det
    # J = d(u,v)/d(px,py) = K · inv(S)
    j00 = DU_DX * ixx + DU_DY * ixy
    j01 = DU_DX * ixy + DU_DY * iyy
    j10 = DV_DX * ixx + DV_DY * ixy
    j11 = DV_DX * ixy + DV_DY * iyy
    # 2×2 的奇异向量(闭式):JᵀJ = [[A,B],[B,C]]
    a = j00 * j00 + j10 * j10
    b = j00 * j01 + j10 * j11
    c = j01 * j01 + j11 * j11
    half = (a + c) / 2.0
    root = math.sqrt(((a - c) / 2.0) ** 2 + b * b)
    lambda1 = half + root
    lambda2 = max(0.0, half - root)
    # λ₁ 的特征向量 = (B, λ₁ − A)(B≈0 时退化成坐标轴)
    if abs(b) > 1.0e-12:
        vx = b
        vy = lambda1 - a
    else:
        vx = 1.0 if a >= c else 0.0
        vy = 0.0 if a >= c else 1.0
    length = math.hypot(vx, vy)
    if length < 1.0e-12:
        raise ValueError("方向退化")
    major = (vx / length, vy / length)
    minor = (-major[1], major[0])
    return major, minor, math.sqrt(lambda1), math.sqrt(lambda2)


def gradient_stats(lum, width, height, direction):
    """沿给定屏幕方向的**平均绝对梯度**(只统计探针内部)。"""
    return None


def measure(lum, mask, width, height, direction, pixels):
    dx, dy = direction
    total = 0.0
    count = 0
    for px, py, pixel in pixels:
        gx = (lum[pixel + 1] - lum[pixel - 1]) / 2.0
        gy = (lum[pixel + width] - lum[pixel - width]) / 2.0
        total += abs(gx * dx + gy * dy)
        count += 1
    if count == 0:
        return None
    return total / count


def rms_distance(a, b, pixels):
    total = 0.0
    count = 0
    for _px, _py, pixel in pixels:
        diff = a[pixel] - b[pixel]
        total += diff * diff
        count += 1
    if count == 0:
        return None
    return math.sqrt(total / count)


def main() -> int:
    parser = argparse.ArgumentParser(description="各向异性过滤机检")
    parser.add_argument("--aniso", required=True, help="各向异性那次渲染目录")
    parser.add_argument("--isotropic", required=True, help="各向同性那次渲染目录")
    parser.add_argument("--reference", required=True, help="高抽样(参考)那次渲染目录")
    parser.add_argument("--pose", required=True, help="交接面 json(相机参数)")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--min-sharpness", type=float, default=1.5, help="清晰度比的下限")
    args = parser.parse_args()

    import json

    with open(args.pose, encoding="utf-8") as fh:
        pose_doc = json.load(fh)
    camera = Camera(pose_doc, args.width, args.height)
    try:
        major, minor, sv_major, sv_minor = screen_directions(camera)
    except ValueError as err:
        print(f"    算不出方向:{err}")
        return 2

    aniso_lum, aniso_mask = load_frame(args.aniso, args.width, args.height)
    iso_lum, iso_mask = load_frame(args.isotropic, args.width, args.height)
    ref_lum, ref_mask = load_frame(args.reference, args.width, args.height)
    pixels = interior_pixels(aniso_mask, args.width, args.height)
    if not pixels:
        print("    探针内部一个像素都没有(渲染没出东西?)")
        return 1

    sharp_aniso = measure(aniso_lum, aniso_mask, args.width, args.height, minor, pixels)
    sharp_iso = measure(iso_lum, iso_mask, args.width, args.height, minor, pixels)
    dist_aniso = rms_distance(aniso_lum, ref_lum, pixels)
    dist_iso = rms_distance(iso_lum, ref_lum, pixels)

    print(
        f"    足迹(UV/像素):长轴 {sv_major:.5f} · 短轴 {sv_minor:.5f}"
        f" ⇒ 各向异性比 {sv_major / max(sv_minor, 1e-12):.1f}"
    )
    print(
        f"    未压缩方向的梯度:各向异性 {sharp_aniso:.3f} · 各向同性 {sharp_iso:.3f}"
        f" ⇒ 比 {sharp_aniso / max(sharp_iso, 1e-9):.2f}"
    )
    print(
        f"    与高抽样参考的 RMS 距离:各向异性 {dist_aniso:.3f} · 各向同性 {dist_iso:.3f}"
    )
    problems = []
    if sharp_aniso < sharp_iso * args.min_sharpness:
        problems.append(
            f"各向异性没有把未压缩方向的细节留住({sharp_aniso:.3f} vs {sharp_iso:.3f})"
        )
    if dist_aniso is None or dist_iso is None or dist_aniso >= dist_iso:
        problems.append("各向异性没有更接近高抽样参考(⇒ 不是按足迹平均)")
    for problem in problems:
        print(f"    ✗ {problem}")
    if problems:
        return 1
    print("    ✓ 掠射机位上各向异性保住细节 · 且更接近足迹平均的真解")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
