#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**位移判据机检**(G3)—— height 通道驱动 vs 亮度代理 · 掩码口径 · 出处如实。

★ 四条判据(阈值来自实测,见 store-checks §63):
  ① **位移真的动了表面**:位移前后画面差 > 5% 的像素;
  ② **height 通道驱动位移**:有 height 通道 vs 同一张贴图但**没有** height 通道
     ⇒ 画面差 > 5% 的像素(两者的**唯一**差别就是高度源 ⇒ 差得多 ⇒ 通道真的在驱动);
  ③ **轮廓差异可见**:两者的**掩码**差 > 0(剪影真的不同);
  ④ **小位移掩码近不变**(口径**复用 13x**:< 1%);
  ⑤ **出处如实**:manifest 的出处里逐件写出高度源(height 通道 / 亮度代理)。

★ 只用标准库。退出码:0 全过 · 1 有不过 · 2 用法错。
"""

import argparse
import json
import os
import sys


def load(base):
    with open(os.path.join(base, "raw", "frame_00000.rgb"), "rb") as fh:
        rgb = fh.read()
    with open(os.path.join(base, "raw", "frame_00000.mask"), "rb") as fh:
        mask = fh.read()
    return rgb, mask


def pixel_diff(a, b):
    count = 0
    for index in range(0, len(a), 3):
        if a[index:index + 3] != b[index:index + 3]:
            count += 1
    return count


def mask_diff(a, b):
    count = 0
    for index in range(0, len(a), 2):
        if a[index:index + 2] != b[index:index + 2]:
            count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="位移判据机检")
    parser.add_argument("--base", required=True, help="不位移的那一次渲染目录")
    parser.add_argument("--height", required=True, help="带 height 通道 + 位移")
    parser.add_argument("--proxy", required=True, help="同一张贴图但没有 height 通道 + 位移")
    parser.add_argument("--small", required=True, help="小位移(掩码口径复用 13x)")
    args = parser.parse_args()

    base_rgb, base_mask = load(args.base)
    hgt_rgb, hgt_mask = load(args.height)
    pro_rgb, pro_mask = load(args.proxy)
    small_rgb, small_mask = load(args.small)
    pixels = len(base_rgb) // 3
    mask_pixels = len(base_mask) // 2

    moved = pixel_diff(base_rgb, hgt_rgb)
    proxy = pixel_diff(hgt_rgb, pro_rgb)
    outline = mask_diff(hgt_mask, pro_mask)
    small = mask_diff(base_mask, small_mask)
    with open(os.path.join(args.height, "manifest.json"), encoding="utf-8") as fh:
        manifest = json.load(fh)
    provenance = json.dumps(manifest.get("provenance", {}), ensure_ascii=False)

    checks = [
        ("位移**真的动了表面**", moved > pixels * 0.05,
         f"画面变化像素 {moved}/{pixels}({100.0 * moved / pixels:.2f}%)"),
        ("height 通道驱动位移(**≠**亮度代理)", proxy > pixels * 0.05,
         f"height 与亮度代理的画面差 {proxy}/{pixels}({100.0 * proxy / pixels:.2f}%)"),
        ("轮廓差异可见(height vs 亮度代理)", outline > 0,
         f"掩码差 {outline}/{mask_pixels}({100.0 * outline / mask_pixels:.3f}%)"),
        ("小位移掩码近不变(13x 口径:< 1%)", small < mask_pixels * 0.01,
         f"小位移掩码差 {small}/{mask_pixels}({100.0 * small / mask_pixels:.3f}%)"),
        ("出处**如实写**高度源", "height 通道" in provenance and "亮度代理" in provenance,
         "出处里逐件列出 height 通道 / 亮度代理"),
    ]
    ok = True
    for name, passed, detail in checks:
        if passed:
            print(f"  ✓ {name}({detail})")
        else:
            print(f"  ✗ {name}({detail})")
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
