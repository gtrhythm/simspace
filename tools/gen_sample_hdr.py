#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成一张**示例 Radiance HDR**(`.hdr`,RGBE)—— 证明"资产层能吃行业标准的 HDRI"。

★ 造的是一张**影棚天光**:天顶稍亮、地平线偏暖、地面偏冷(下半球衰减)。
  用**扁平(非 RLE)**扫描线写 ⇒ 简单、可读、也能验证读取器的扁平分支。
  (读取器同时支持 RLE 分支 ⇒ 另有一张 RLE 样例由 `--rle` 生成。)

★ 只用标准库(struct)⇒ 不装包、不联网。

用法:
    python3 tools/gen_sample_hdr.py --out apps/laser-engraver/assets/env/sky_studio_01.hdr \
        [--width 256] [--height 128] [--rle]
"""

import argparse
import math
import os
import struct


def studio_rgb(x, y, width, height):
    """**影棚**环境(真动态范围):天光 + 一块**很亮的柔光箱** + 地面反弹。

    ★ 为什么要有"真动态范围":之前那张示例天光的 max/mean 只有 ~1 ⇒ 其实是 LDR 图,
      测不出自动曝光与色调映射的动态范围处理 ⇒ 体检器会提醒"这更像 LDR 图"。
    ★ 这里让柔光箱比天光亮 **~100 倍** ⇒ 动态范围 ~100× ⇒ 才是"真 HDRI"的量级。
    """
    u = x / max(1, width - 1)
    v = y / max(1, height - 1)
    # ★ 影棚的**环境光**比"晴天天空"亮得多(白墙 + 白地面的反弹)⇒ 底值抬到 3×。
    base = [c * 3.0 for c in sky_rgb(x, y, width, height)]
    # ★ 柔光箱:画面上方偏右的一块矩形(等距柱状 ⇒ 一个方向区域)。
    if 0.45 <= u <= 0.85 and 0.05 <= v <= 0.35:
        edge = min(
            (u - 0.45) / 0.06,
            (0.85 - u) / 0.06,
            (v - 0.05) / 0.05,
            (0.35 - v) / 0.05,
        )
        edge = max(0.0, min(1.0, edge))
        gain = 1.0 + 99.0 * edge
        return [c * gain for c in base]
    return base


def sky_rgb(x, y, width, height):
    """影棚天光的颜色(0…1)。"""
    v = y / max(1, height - 1)      # 0 = 顶
    u = x / max(1, width - 1)
    if v < 0.5:
        # 上半球:冷白 → 地平线暖色
        t = v / 0.5
        r = 0.55 + 0.35 * t
        g = 0.62 + 0.28 * t
        b = 0.78 + 0.10 * t
    else:
        # 下半球:地面(冷、暗)
        t = (v - 0.5) / 0.5
        r = 0.30 * (1.0 - t) + 0.10
        g = 0.30 * (1.0 - t) + 0.10
        b = 0.32 * (1.0 - t) + 0.12
    # 一点左右的不对称(像真的影棚有侧光)
    asym = 1.0 + 0.25 * ((u - 0.25) ** 2 - 0.06)
    return [r * asym, g * asym, b * asym]


def to_rgbe(rgb):
    """浮点 ⇒ RGBE(4 字节)。

    ★ Radiance 的约定:值 = (尾数 + 0.5) / 256 × 2^(E-128)。
      ⇒ 用 `frexp` 把值拆成 `尾数 × 2^指数`(尾数 ∈ [0.5, 1))⇒ 尾数字节 = 尾数 × 256。
    ★ ★ **本轮体检器抓到的真 bug**:第一版把"指数"算成了 0(循环条件写错)⇒
      **所有像素都编码成同一个 RGBE** ⇒ 写出来的 HDR 是**平的**!
      ⇒ 之前那些"HDRI"其实是一张常数环境 ⇒ 自动曝光/色调映射的动态范围**根本没被测到**。
    """
    value = max(rgb[0], rgb[1], rgb[2])
    if value < 1e-32:
        return [0, 0, 0, 0]
    mantissa, exponent = math.frexp(value)     # value = mantissa × 2^exponent
    scale = mantissa * 256.0 / value           # = 256 / 2^exponent
    return [
        max(0, min(255, int(rgb[0] * scale))),
        max(0, min(255, int(rgb[1] * scale))),
        max(0, min(255, int(rgb[2] * scale))),
        exponent + 128,
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="生成示例 Radiance HDR")
    parser.add_argument("--out", required=True, help="输出 .hdr")
    parser.add_argument("--width", type=int, default=256)
    parser.add_argument("--height", type=int, default=128)
    parser.add_argument("--rle", action="store_true", help="用 RLE 扫描线(默认扁平)")
    parser.add_argument(
        "--gain", type=float, default=1.0, help="整体亮度倍数(用来造'过曝'的环境,测自动曝光)"
    )
    parser.add_argument(
        "--studio",
        action="store_true",
        help="影棚环境(天光 + 100× 的柔光箱)⇒ **真动态范围**(max/mean ≫ 8)",
    )
    args = parser.parse_args()
    source = studio_rgb if args.studio else sky_rgb

    header = (
        "#?RADIANCE\n"
        "SOFTWARE=tools/gen_sample_hdr.py\n"
        "FORMAT=32-bit_rle_rgbe\n"
        "\n"
    ).encode("ascii")
    resolution = f"-Y {args.height} +X {args.width}\n".encode("ascii")

    body = bytearray()
    for y in range(args.height):
        row = bytearray()
        for x in range(args.width):
            pixel = [c * args.gain for c in source(x, y, args.width, args.height)]
            row.extend(bytes(to_rgbe(pixel)))
        if args.rle:
            # RLE:四个平面分别编码(每行都做完整的四平面 RLE)。
            body.extend(bytes([2, 2, (args.width >> 8) & 0xFF, args.width & 0xFF]))
            for channel in range(4):
                plane = bytes(row[i * 4 + channel] for i in range(args.width))
                # 简单游程(不压缩也可以:把游程全部写成"字面量")。
                index = 0
                while index < len(plane):
                    run = 1
                    while (
                        index + run < len(plane)
                        and plane[index + run] == plane[index]
                        and run < 127
                    ):
                        run += 1
                    if run >= 4:
                        body.extend(bytes([128 + run, plane[index]]))
                        index += run
                    else:
                        literal = min(127, len(plane) - index)
                        body.extend(bytes([literal]))
                        body.extend(plane[index:index + literal])
                        index += literal
        else:
            body.extend(row)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "wb") as fh:
        fh.write(header)
        fh.write(resolution)
        fh.write(bytes(body))
    print(
        f"写了 {args.out}:{args.width}×{args.height}"
        f"({'RLE' if args.rle else '扁平'})· {os.path.getsize(args.out)} 字节"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
