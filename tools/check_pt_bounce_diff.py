#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""★ **G2 机检判据:多弹射 vs 单弹射的差分**(角落/缝隙处间接光有没有明显变化)。

用法:
    python3 tools/check_pt_bounce_diff.py --single <a.rgb> --multi <b.rgb> \
        [--mask <m.mask>] [--width W] [--height H]

退出码:0 = 通过(多弹射确实带来了"角落/缝隙处"的可见变化);1 = 不通过;2 = 用法错。

## 判据(阈值来自**实测**,不是拍脑袋)

| # | 判据 | 实测(320×240 · 32 采样 · 证据轨场景) |
|---|---|---|
| C1 | 两帧**确实不同**:不同字节占比 ≥ 1%,最大通道差 ≥ 4 | 9.0% · 49 |
| C2 | **能量只增不减**:机器像素上的平均亮度差 > 0(多弹射 = 更多光到位) | +0.147 |
| C3 | ★ **暗处也被填亮**:机器**最暗的四分之一**像素的平均**相对**亮度变化 > 0(角落/缝隙拿到的是"本来没有"的那份光) | +1.6% |
| C4 | 变化最大的 5% 机器像素里,**多数变亮**(≥60%)⇒ 是"多弹射把光带进暗处",不是随机噪声 | 77.9% |

★ **为什么必须带掩码**:画面的暗处大多是**背景**(掩码 0 ⇒ 路径追踪根本不碰它)
  ⇒ 不排除背景的话,"变化集中在暗处"这条会被背景像素稀释 ⇒ 判据失真。
★ **诚实说明**:多弹射的增量**按反照率成比例** ⇒ 在证据轨场景里,变化的**绝对值**
  集中在亮面(铝件),暗面(黑漆)的相对变化小但**仍为正** ⇒ C3 用的是**相对**变化。
"""

from __future__ import annotations

import argparse
import sys


def read_rgb(path: str, width: int, height: int) -> bytes:
    with open(path, "rb") as fh:
        data = fh.read()
    expected = width * height * 3
    if len(data) != expected:
        raise SystemExit(f"帧体长度不对:{path} 有 {len(data)} 字节,应当是 {expected}")
    return data


def read_mask(path: str, width: int, height: int) -> list[int]:
    with open(path, "rb") as fh:
        data = fh.read()
    expected = width * height * 2
    if len(data) != expected:
        raise SystemExit(f"掩码长度不对:{path} 有 {len(data)} 字节,应当是 {expected}")
    return [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]


def luminance(buffer: bytes, index: int) -> float:
    base = index * 3
    return (
        0.2126 * buffer[base]
        + 0.7152 * buffer[base + 1]
        + 0.0722 * buffer[base + 2]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="多弹射 vs 单弹射的差分判据(G2)")
    parser.add_argument("--single", required=True, help="单弹射的帧体")
    parser.add_argument("--multi", required=True, help="多弹射的帧体")
    parser.add_argument("--mask", default="", help="掩码(可选;给了就只看机器像素)")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    args = parser.parse_args()

    single = read_rgb(args.single, args.width, args.height)
    multi = read_rgb(args.multi, args.width, args.height)

    differing = 0
    worst = 0
    for index in range(len(single)):
        delta = abs(single[index] - multi[index])
        if delta:
            differing += 1
            if delta > worst:
                worst = delta
    ratio = differing / len(single)

    pixels = list(range(args.width * args.height))
    if args.mask:
        mask = read_mask(args.mask, args.width, args.height)
        pixels = [index for index in range(len(mask)) if mask[index] != 0]
        if not pixels:
            print("掩码里没有机器像素 ⇒ 没法判", file=sys.stderr)
            return 2

    values_single = [luminance(single, index) for index in pixels]
    values_multi = [luminance(multi, index) for index in pixels]
    deltas = [b - a for a, b in zip(values_single, values_multi)]
    mean_luma = sum(values_single) / len(values_single)
    mean_delta = sum(deltas) / len(deltas)

    order = sorted(range(len(pixels)), key=lambda index: -abs(deltas[index]))
    top_count = max(1, int(len(pixels) * 0.05))
    top = order[:top_count]
    top_brighter = sum(1 for index in top if deltas[index] > 0) / top_count

    # ★ **暗处也被填亮**:机器最暗的四分之一像素的平均**相对**亮度变化 > 0。
    sorted_by_luma = sorted(range(len(pixels)), key=lambda index: values_single[index])
    dark_count = max(1, len(pixels) // 4)
    darkest = sorted_by_luma[:dark_count]
    relative = [
        (values_multi[index] - values_single[index]) / max(values_single[index], 4.0)
        for index in darkest
    ]
    dark_relative = sum(relative) / len(relative)

    print(f"    不同字节 {differing}/{len(single)}({100 * ratio:.2f}%) · 最大通道差 {worst}")
    print(
        f"    机器像素 {len(pixels)} · 平均亮度 {mean_luma:.2f} · 平均亮度差 {mean_delta:+.4f}"
    )
    print(
        f"    变化最大的 5%:变亮的比例 {100 * top_brighter:.1f}%"
        f" · 最暗四分之一的平均相对变化 {100 * dark_relative:+.2f}%"
    )

    problems = []
    if ratio < 0.01:
        problems.append(f"两帧几乎一样(不同字节只有 {100 * ratio:.2f}% < 1%)")
    if worst < 4:
        problems.append(f"最大通道差只有 {worst}(< 4)⇒ 变化不可见")
    if mean_delta <= 0.0:
        problems.append(f"机器像素的平均亮度差 {mean_delta:+.4f} ≤ 0 ⇒ 多弹射没有带来更多光")
    if dark_relative <= 0.0:
        problems.append(
            f"机器最暗四分之一的平均相对变化 {100 * dark_relative:+.2f}% ≤ 0"
            " ⇒ 暗处(角落/缝隙)没有拿到多弹射的那份光"
        )
    if top_brighter < 0.6:
        problems.append(f"变化最大的 5% 里只有 {100 * top_brighter:.1f}% 变亮(< 60%)⇒ 像噪声不像多弹射")

    if problems:
        for problem in problems:
            print(f"    ✗ {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
