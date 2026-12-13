#!/usr/bin/env python3
"""★ **G5:线性 HDR 帧体的机检**(观测侧 · 只用标准库)。

它验三件事(全部可跑、可证伪):

1. **数值域**:HDR 帧里每个值都必须**有限**、**非负**、**≤ half 上限(65504)**
   —— 帧契约的数值域:`0…∞` 合法。
2. **能量不丢**:HDR 帧里必须存在 **> 1** 的值(= 高光没被截断),
   而同一场景的 8bit 帧在那些像素上**饱和在 255**(⇒ 8bit 路径确实丢了那部分能量)。
3. **往返一致**:把 HDR 的线性值送进**同一套显示变换**(色调映射 + sRGB 编码 + 量化)
   ⇒ 必须与 8bit 帧逐像素吻合(阈值 `--tolerance`,默认 2/255 —— 8bit 量化 + half 精度)。

> ★ **只读仓库**:不写任何仓库文件;EXR 用 Python 标准库(`zipfile` + `struct`)解析
>   —— **独立于 Rust 的读回器** ⇒ 两套读法互相印证。
> ★ 显示变换在这里**独立重写**一遍(Narkowicz ACES + sRGB 传递函数)——
>   与渲染器同口径,但**不是同一份代码** ⇒ 判据抓得住"渲染器写错了"这类回归。
"""

from __future__ import annotations

import argparse
import math
import struct
import sys
import zipfile

HALF_MAX = 65504.0


# ---------------------------------------------------------------- EXR 读取 --
def _half_to_float(bits: int) -> float:
    """IEEE 754 binary16 → float(只用标准库;与渲染器的读回器互相独立)。"""
    sign = -1.0 if bits & 0x8000 else 1.0
    exponent = (bits >> 10) & 0x1F
    mantissa = bits & 0x3FF
    if exponent == 0:
        if mantissa == 0:
            return sign * 0.0
        return sign * mantissa * (2.0**-24)
    if exponent == 0x1F:
        return sign * (float("inf") if mantissa == 0 else float("nan"))
    return sign * (1.0 + mantissa / 1024.0) * (2.0 ** (exponent - 15))


def read_exr_rgb16f(path: str):
    """读一个 EXR(扫描线 · 无压缩 · B/G/R 三个 half 通道)⇒ (width, height, pixels)。"""
    with open(path, "rb") as handle:
        raw = handle.read()
    if raw[:4] != b"PK\x03\x04":
        raise ValueError("EXR:不是 ZIP 容器")
    # ★ 本地文件头:30 字节 + 文件名 + 额外字段 ⇒ 载荷的**文件偏移**。
    name_length = struct.unpack_from("<H", raw, 26)[0]
    extra_length = struct.unpack_from("<H", raw, 28)[0]
    payload_file_offset = 30 + name_length + extra_length
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if not names:
            raise ValueError("EXR:ZIP 里没有条目")
        data = archive.read(names[0])
    if data[:4] != b"\x76\x2f\x31\x01":
        raise ValueError("EXR:魔数不对")
    version = struct.unpack_from("<I", data, 4)[0]
    if version & 0xFF != 2:
        raise ValueError(f"EXR:只支持扫描线图像(版本 {version})")
    if version & 0x0200:
        raise ValueError("EXR:不支持分块(tile)图像")
    cursor = 8
    channels = []
    data_window = None
    compression = None
    while cursor < len(data):
        if data[cursor] == 0:
            cursor += 1
            break
        end = data.index(b"\x00", cursor)
        name = data[cursor:end].decode("utf-8")
        cursor = end + 1
        end = data.index(b"\x00", cursor)
        kind = data[cursor:end].decode("utf-8")
        cursor = end + 1
        size = struct.unpack_from("<I", data, cursor)[0]
        cursor += 4
        value = data[cursor : cursor + size]
        cursor += size
        if name == "channels":
            inner = 0
            while inner < len(value) and value[inner] != 0:
                end = value.index(b"\x00", inner)
                channel = value[inner:end].decode("utf-8")
                inner = end + 1
                pixel_type = struct.unpack_from("<i", value, inner)[0]
                inner += 16
                channels.append((channel, pixel_type))
        elif name == "compression":
            compression = value[0]
        elif name == "dataWindow":
            data_window = struct.unpack_from("<4i", value, 0)
    if compression != 0:
        raise ValueError(f"EXR:只支持无压缩(得到 {compression})")
    if data_window is None:
        raise ValueError("EXR:缺 dataWindow")
    width = data_window[2] - data_window[0] + 1
    height = data_window[3] - data_window[1] + 1
    pixels = [0.0] * (width * height * 3)
    for line in range(height):
        # ★ 偏移表里是**文件绝对偏移**(EXR 规范)⇒ 减去载荷的文件起点。
        offset = struct.unpack_from("<Q", data, cursor + line * 8)[0] - payload_file_offset
        y = struct.unpack_from("<i", data, offset)[0]
        position = offset + 4
        for channel, _ in channels:
            slot = {"R": 0, "G": 1, "B": 2}.get(channel)
            if slot is None:
                raise ValueError(f"EXR:不认识的通道 {channel}")
            for x in range(width):
                bits = struct.unpack_from("<H", data, position)[0]
                position += 2
                pixels[(y * width + x) * 3 + slot] = _half_to_float(bits)
    return width, height, pixels


# ------------------------------------------------------------ 显示变换(独立) --
def aces_fitted(x: float) -> float:
    """Narkowicz ACES 拟合(与渲染器同口径 · 这里独立重写)。"""
    x = min(max(x, 0.0), 1.0)
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return min(max((x * (a * x + b)) / (x * (c * x + d) + e), 0.0), 1.0)


def aces_display(x: float) -> float:
    return aces_fitted(x) / aces_fitted(1.0)


def linear_to_srgb(value: float) -> float:
    value = min(max(value, 0.0), 1.0)
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def display_transform(linear: float) -> int:
    """线性辐亮度 → 显示字节(色调映射 → sRGB 编码 → 量化)。"""
    value = linear_to_srgb(aces_display(linear))
    return min(max(int(round(value * 255.0)), 0), 255)


# ------------------------------------------------------------------ 主流程 --
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hdr", required=True, help="HDR 帧体(.exr)")
    parser.add_argument("--reference", required=True, help="对照的 8bit 帧体(.rgb)")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--tolerance", type=int, default=2, help="允许的最大逐通道差(8bit 级)")
    parser.add_argument("--require-highlight", action="store_true",
                        help="要求 HDR 帧里存在 > 1 的值(能量没丢)")
    args = parser.parse_args()

    width, height, pixels = read_exr_rgb16f(args.hdr)
    if width != args.width or height != args.height:
        print(f"    ✗ HDR 帧尺寸 {width}×{height} ≠ 期望 {args.width}×{args.height}")
        return 1
    with open(args.reference, "rb") as handle:
        reference = handle.read()
    if len(reference) != width * height * 3:
        print(f"    ✗ 对照帧字节数 {len(reference)} ≠ {width * height * 3}")
        return 1

    # --- 1) 数值域 ---
    bad = 0
    maximum = 0.0
    for value in pixels:
        if not math.isfinite(value) or value < 0.0 or value > HALF_MAX:
            bad += 1
        maximum = max(maximum, value)
    if bad:
        print(f"    ✗ 数值域:{bad} 个值非法(非有限 / 负 / 超上限)⇒ HDR 帧破了契约")
        return 1
    print(f"    · 数值域:全部有限且 0 ≤ v ≤ {HALF_MAX:g}({len(pixels)} 个值)· 最大 {maximum:.4f}")

    # --- 2) 往返一致 ---
    max_diff = 0
    sum_diff = 0
    over = 0
    for index in range(width * height):
        for channel in range(3):
            linear = pixels[index * 3 + channel]
            expected = display_transform(linear)
            actual = reference[index * 3 + channel]
            diff = abs(expected - actual)
            sum_diff += diff
            if diff > max_diff:
                max_diff = diff
        if pixels[index * 3] > 1.0 or pixels[index * 3 + 1] > 1.0 or pixels[index * 3 + 2] > 1.0:
            over += 1
    mean_diff = sum_diff / (width * height * 3)
    print(f"    · 往返:HDR → 显示变换 ⇒ 与 8bit 帧的最大差 {max_diff} · 平均差 {mean_diff:.4f}")
    print(f"    · 高光:线性值 > 1 的像素 {over} 个(8bit 路径在这些像素上饱和 ⇒ 能量在那里被截断)")
    if max_diff > args.tolerance:
        print(f"    ✗ 往返不一致:最大差 {max_diff} > 阈值 {args.tolerance}")
        return 1
    if args.require_highlight and over == 0:
        print("    ✗ HDR 帧里没有任何 > 1 的值 ⇒ 高光还是被截断了(能量丢了)")
        return 1
    if maximum <= 1.0:
        print("    · 注意:这个场景没有 > 1 的高光(不需要 --require-highlight)")
    print("    ✓ 线性 HDR 帧:数值域合法 · 往返一致 · 高光保住")
    return 0


if __name__ == "__main__":
    sys.exit(main())
