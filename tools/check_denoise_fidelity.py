#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G7 · 降噪的"边缘 / 纹理保真"机检** —— 降噪**不许**把画面里有的边缘抹掉。

★ 为什么要有这一项:**降噪器很容易滑向"越平滑越好"** ⇒ 画面看着干净了,
  细节(倒角、棱线、木纹)也跟着没了 ⇒ 那不是降噪,是**糊**。
  ⇒ 所以判据不能只问"更平滑了吗",还要问"**边缘还在吗 / 纹理还在吗**"。

★ 三个指标(全部在**亮度平面**上算;与 13l 工具同一套口径):
  1. `edge_retention`  —— **强边缘处的梯度保留率**:参照图里梯度最大的那批像素,
     降噪后还剩多少梯度(1.0 = 边缘一点没弱;0.5 = 边缘被抹掉一半)。
  2. `edge_miss_ratio` —— **被抹掉的边缘比例**:参照图的强边缘像素里,
     降噪后梯度掉到 **50% 以下**的比例(越小越好)。
  3. `texture_retention` —— **纹理区的细节保留率**:参照图里局部高频能量最高的那批像素,
     降噪后还剩多少高频能量(1.0 = 纹理没被当成噪声抹掉)。

★ 还写**对照图**(纯标准库写 PNG ⇒ 不装包):降噪 | 参照 | 差值(放大) | 边缘图,
  给人眼直接看(机器看指标,人看图)。

用法:
    python3 tools/check_denoise_fidelity.py --current <降噪后的.rgb> --reference <参照.rgb> \
        [--width 320 --height 240] [--min-edge-retention 0.9] [--min-texture-retention 0.9] \
        [--max-edge-miss 0.05] [--out-prefix <前缀>] [--verbose]
退出码:0 全过 · 1 有必须过的项没过 · 2 用法错
"""

import argparse
import json
import os
import struct
import sys
import zlib


# ---- 读裸 RGB8 -----------------------------------------------------------
def read_rgb(path, width, height):
    with open(path, "rb") as fh:
        data = fh.read()
    expect = width * height * 3
    if len(data) != expect:
        raise SystemExit(f"❌ {path}:{len(data)} 字节 ≠ {expect}({width}×{height}×3)")
    return data


def luma_plane(data, width, height):
    out = bytearray(width * height)
    for index in range(width * height):
        offset = index * 3
        out[index] = (
            (2126 * data[offset] + 7152 * data[offset + 1] + 722 * data[offset + 2]) // 10000
        )
    return out


def gradient_magnitude(plane, width, height):
    """逐像素梯度幅度(|dx| + |dy|;边界按镜像处理)。"""
    out = [0.0] * (width * height)
    for y in range(height):
        row = y * width
        up = max(0, y - 1) * width
        down = min(height - 1, y + 1) * width
        for x in range(width):
            left = max(0, x - 1)
            right = min(width - 1, x + 1)
            gx = abs(plane[row + x] - plane[row + right])
            gy = abs(plane[row + x] - plane[up + x])
            gy2 = abs(plane[row + x] - plane[down + x])
            out[row + x] = float(gx + max(gy, gy2))
    return out


def local_high_frequency(plane, width, height, radius=2):
    """局部高频能量 = |亮度 − 邻域均值|(纹理与噪点的代理)。"""
    out = [0.0] * (width * height)
    for y in range(height):
        row = y * width
        for x in range(width):
            total = 0
            count = 0
            for dy in range(-radius, radius + 1):
                ny = min(height - 1, max(0, y + dy))
                for dx in range(-radius, radius + 1):
                    nx = min(width - 1, max(0, x + dx))
                    total += plane[ny * width + nx]
                    count += 1
            out[row + x] = abs(plane[row + x] - total / count)
    return out


def percentile(values, ratio):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = int(round((len(ordered) - 1) * ratio))
    return float(ordered[index])


def metrics(current, reference, width, height):
    luma_ref = luma_plane(reference, width, height)
    luma_cur = luma_plane(current, width, height)
    grad_ref = gradient_magnitude(luma_ref, width, height)
    grad_cur = gradient_magnitude(luma_cur, width, height)
    hf_ref = local_high_frequency(luma_ref, width, height)
    hf_cur = local_high_frequency(luma_cur, width, height)
    # —— 强边缘像素 = 参照图梯度最大的 10%——
    threshold = percentile(grad_ref, 0.90)
    edge_pixels = [i for i, value in enumerate(grad_ref) if value >= threshold and value > 0]
    if edge_pixels:
        edge_retention = sum(grad_cur[i] for i in edge_pixels) / sum(grad_ref[i] for i in edge_pixels)
        edge_miss = sum(1 for i in edge_pixels if grad_cur[i] < 0.5 * grad_ref[i]) / len(edge_pixels)
    else:
        edge_retention = 1.0
        edge_miss = 0.0
    # —— 纹理像素 = 参照图局部高频最大的 10%——
    texture_threshold = percentile(hf_ref, 0.90)
    texture_pixels = [i for i, value in enumerate(hf_ref) if value >= texture_threshold]
    if texture_pixels:
        texture_retention = sum(hf_cur[i] for i in texture_pixels) / max(
            1e-9, sum(hf_ref[i] for i in texture_pixels)
        )
    else:
        texture_retention = 1.0
    return {
        "edge_retention": edge_retention,
        "edge_miss_ratio": edge_miss,
        "texture_retention": texture_retention,
        "edge_pixel_count": len(edge_pixels),
    }


# ---- 纯标准库写 PNG(不装 Pillow)-----------------------------------------
def write_png(path, width, height, rgb):
    """rgb = bytes(宽 × 高 × 3)⇒ 写一个 8bit RGB 的 PNG。"""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # 每行的 filter 字节(0 = None)
        raw.extend(rgb[y * stride:(y + 1) * stride])

    def chunk(tag, payload):
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    blob = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )
    with open(path, "wb") as fh:
        fh.write(blob)


def write_comparison_images(prefix, current, reference, width, height):
    """写四张对照图:降噪 | 参照 | 差值(×8) | 边缘图(参照)。"""
    luma_ref = luma_plane(reference, width, height)
    luma_cur = luma_plane(current, width, height)
    grad_ref = gradient_magnitude(luma_ref, width, height)
    written = []
    # —— 降噪 / 参照(原样)——
    write_png(prefix + "_denoised.png", width, height, current)
    written.append(prefix + "_denoised.png")
    write_png(prefix + "_reference.png", width, height, reference)
    written.append(prefix + "_reference.png")
    # —— 差值(放大 8 倍 ⇒ 肉眼能看见)——
    diff = bytearray(width * height * 3)
    for index in range(width * height):
        offset = index * 3
        for channel in range(3):
            value = abs(current[offset + channel] - reference[offset + channel]) * 8
            diff[offset + channel] = min(255, value)
    write_png(prefix + "_diff_x8.png", width, height, bytes(diff))
    written.append(prefix + "_diff_x8.png")
    # —— 边缘图(参照图的梯度;放大 4 倍)——
    edges = bytearray(width * height * 3)
    for index in range(width * height):
        offset = index * 3
        value = min(255, int(grad_ref[index] * 4))
        edges[offset] = value
        edges[offset + 1] = value
        edges[offset + 2] = value
    write_png(prefix + "_edges.png", width, height, bytes(edges))
    written.append(prefix + "_edges.png")
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="G7 降噪的边缘/纹理保真机检")
    parser.add_argument("--current", required=True, help="降噪后的裸 RGB8")
    parser.add_argument("--reference", required=True, help="高样本参照图的裸 RGB8")
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--min-edge-retention", type=float, default=0.90)
    parser.add_argument("--min-texture-retention", type=float, default=0.90)
    parser.add_argument("--max-edge-miss", type=float, default=0.05)
    parser.add_argument("--out-prefix", default=None, help="写对照图的前缀(不给 ⇒ 不写图)")
    parser.add_argument("--json-out", default=None, help="把指标写进这个 JSON 文件")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    current = read_rgb(args.current, args.width, args.height)
    reference = read_rgb(args.reference, args.width, args.height)
    values = metrics(current, reference, args.width, args.height)
    values["current"] = args.current
    values["reference"] = args.reference
    if args.out_prefix:
        values["images"] = write_comparison_images(
            args.out_prefix, current, reference, args.width, args.height
        )
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(values, fh, ensure_ascii=False, indent=1)

    failed = []
    if values["edge_retention"] < args.min_edge_retention:
        failed.append(
            "edge_retention=%.4f < %.4f(强边缘被抹掉了)"
            % (values["edge_retention"], args.min_edge_retention)
        )
    if values["edge_miss_ratio"] > args.max_edge_miss:
        failed.append(
            "edge_miss_ratio=%.4f > %.4f(太多边缘掉到一半以下)"
            % (values["edge_miss_ratio"], args.max_edge_miss)
        )
    if values["texture_retention"] < args.min_texture_retention:
        failed.append(
            "texture_retention=%.4f < %.4f(纹理被当成噪声抹掉了)"
            % (values["texture_retention"], args.min_texture_retention)
        )
    for name in sorted(values):
        if name not in ("current", "reference", "images"):
            print("    %-20s %.4f" % (name, values[name]))
    if failed:
        for item in failed:
            print("  ✗ %s" % item)
        print("❌ 边缘/纹理保真:没过")
        return 1
    print("✅ 边缘/纹理保真:通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
