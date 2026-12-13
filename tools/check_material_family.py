#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G4 材质族的"可辨识"判据** —— 给 `tools/check_render_quality.sh` 的 14d 用。

★ 做什么:把"G4 材质族"那一遍与"同样几何、同样基色、但没有新字段"的**对照**那一遍相比,
  逐材质量出**能看见的差别**(每一条都是**实测数字**,阈值写在脚本里并注明出处)。

★ 判据(每材质一条"可辨识"对照):
  1. **玻璃(透射)**:球内应当看得到**背景的条纹**(对照版是不透明的球 ⇒ 没有条纹)
     ⇒ ① 球内的条纹对比度 ≫ 对照;② 条纹的**相位相对背景有偏移** ⇒ 折射真的把背景挪了位;
  2. **清漆(clearcoat)**:高光区应当**多出一层锐利的高光** ⇒ 差分图上出现"窄而亮"的峰;
  3. **各向异性**:高光应当**沿拉丝方向拉长** ⇒ 亮区的包围盒**宽高比** ≫ 1(对照 ≈ 1);
  4. **次表面(SSS)**:变化应当集中在**轮廓**上 ⇒ 边缘处的像素更接近背景色(透光);
  5. **体积吸收(Beer)**:远处的颜色按 `exp(−σ_a·d)` 衰减;
  6. **掩码不动**:G4 那一遍与对照那一遍的掩码**逐字节相同**(只改 RGB)。

用法:
    python3 tools/check_material_family.py --current <dir> --control <dir> \
        [--fog <dir>] [--manifest <manifest.json>] [--width 800] [--height 600]
退出码:0 全过 · 1 有问题 · 2 用法错
"""

import argparse
import json
import math
import os
import struct
import sys

problems: list[str] = []
notes: list[str] = []


def load_rgb(path):
    with open(path, "rb") as fh:
        return fh.read()


def load_mask(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    return struct.unpack("<%dH" % (len(blob) // 2), blob)


def luminance(rgb, index):
    offset = index * 3
    return 0.2126 * rgb[offset] + 0.7152 * rgb[offset + 1] + 0.0722 * rgb[offset + 2]


def region_pixels(mask, width, mask_id):
    return [index for index, value in enumerate(mask) if value == mask_id]


def bbox(pixels, width):
    xs = [index % width for index in pixels]
    ys = [index // width for index in pixels]
    return min(xs), max(xs), min(ys), max(ys)


def profile_along_x(rgb, pixels, width, row):
    """取某一行上属于该区域的像素的亮度序列(按 x 排序)。"""
    values = []
    for index in pixels:
        if index // width != row:
            continue
        values.append((index % width, luminance(rgb, index)))
    values.sort()
    return values


def stripe_contrast(rgb, pixels, width):
    """区域内的**条纹对比度**:逐行求亮度的标准差,再取所有行的中位数。"""
    rows: dict[int, list[float]] = {}
    for index in pixels:
        rows.setdefault(index // width, []).append(luminance(rgb, index))
    spreads = []
    for values in rows.values():
        if len(values) < 8:
            continue
        mean = sum(values) / len(values)
        spreads.append(math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)))
    if not spreads:
        return 0.0
    spreads.sort()
    return spreads[len(spreads) // 2]


def best_shift(profile_a, profile_b, max_shift=40):
    """在 ±max_shift 里找 profile_a 与 profile_b 的**最佳对齐位移**(互相关最大)。"""
    if len(profile_a) < 16 or len(profile_b) < 16:
        return 0, 0.0
    mean_a = sum(profile_a) / len(profile_a)
    mean_b = sum(profile_b) / len(profile_b)
    centered_a = [v - mean_a for v in profile_a]
    centered_b = [v - mean_b for v in profile_b]
    best = 0
    best_score = -1.0
    for shift in range(-max_shift, max_shift + 1):
        # a 的第 i 个对应 b 的第 i+shift 个(超出范围的不算)。
        start_a = max(0, -shift)
        start_b = max(0, shift)
        count = min(len(centered_a) - start_a, len(centered_b) - start_b)
        if count < 16:
            continue
        dot = 0.0
        norm_a = 0.0
        norm_b = 0.0
        for index in range(count):
            va = centered_a[start_a + index]
            vb = centered_b[start_b + index]
            dot += va * vb
            norm_a += va * va
            norm_b += vb * vb
        if norm_a <= 0.0 or norm_b <= 0.0:
            continue
        score = dot / math.sqrt(norm_a * norm_b)
        if score > best_score:
            best_score = score
            best = shift
    return best, best_score


def main() -> int:
    parser = argparse.ArgumentParser(description="G4 材质族判据")
    parser.add_argument("--current", required=True, help="G4 那一遍的产物目录")
    parser.add_argument("--control", required=True, help="对照组(没有新字段)的产物目录")
    parser.add_argument("--fog", default=None, help="体积吸收那一遍的产物目录")
    parser.add_argument("--manifest", default=None, help="帧清单(取 part_id → mask_id)")
    parser.add_argument("--width", type=int, default=800)
    parser.add_argument("--height", type=int, default=600)
    args = parser.parse_args()

    width, height = args.width, args.height
    current_rgb = load_rgb(os.path.join(args.current, "raw", "frame_00000.rgb"))
    control_rgb = load_rgb(os.path.join(args.control, "raw", "frame_00000.rgb"))
    current_mask = load_mask(os.path.join(args.current, "raw", "frame_00000.mask"))
    control_mask = load_mask(os.path.join(args.control, "raw", "frame_00000.mask"))

    manifest_path = args.manifest or os.path.join(args.current, "manifest.json")
    mask_ids: dict[str, int] = {}
    if os.path.isfile(manifest_path):
        with open(manifest_path, encoding="utf-8") as fh:
            manifest = json.load(fh)
        for part in manifest.get("parts", []):
            mask_ids[part.get("part_id", "")] = int(part.get("mask_id", 0))
    if not mask_ids:
        problems.append("读不到 part_id → mask_id 的映射(帧清单缺 parts)")

    # ---- 6) 掩码不动:G4 那一遍与对照那一遍的掩码**逐字节相同** ----
    if current_mask == control_mask:
        notes.append("✓ 掩码逐字节相同(材质族只改 RGB)")
    else:
        problems.append("掩码变了(材质族只该改 RGB)")

    def pixels_of(part_id):
        mask_id = mask_ids.get(part_id, 0)
        if mask_id == 0:
            return []
        return region_pixels(current_mask, width, mask_id)

    # ---- 1) 玻璃(透射):看得到背景条纹 + 条纹有相位偏移 ----
    glass = pixels_of("glass")
    if not glass:
        problems.append("找不到玻璃件的像素(掩码映射不对?)")
    else:
        contrast_current = stripe_contrast(current_rgb, glass, width)
        contrast_control = stripe_contrast(control_rgb, glass, width)
        notes.append(
            "· 玻璃球内的条纹对比度:G4 %.2f · 对照 %.2f" % (contrast_current, contrast_control)
        )
        if contrast_current < 3.0:
            problems.append(
                "玻璃球内看不到背景条纹(对比度 %.2f < 3)⇒ 透射/折射没接上" % contrast_current
            )
        if contrast_current < max(3.0, contrast_control * 3.0):
            problems.append(
                "玻璃球内的条纹对比度没有显著高于对照组(%.2f vs %.2f)"
                % (contrast_current, contrast_control)
            )
        # 相位偏移:球内那一行 vs 球**外面**同一行的背景条纹 ⇒ 折射把背景挪了位。
        x0, x1, y0, y1 = bbox(glass, width)
        row = (y0 + y1) // 2
        inside = profile_along_x(current_rgb, glass, width, row)
        outside = [
            (x, luminance(current_rgb, row * width + x))
            for x in range(width)
            if current_mask[row * width + x] == mask_ids.get("bg", 0)
        ]
        if inside and len(outside) >= 16:
            inside_values = [v for _, v in inside]
            outside_values = [v for _, v in outside]
            shift, score = best_shift(inside_values, outside_values)
            notes.append("· 玻璃内条纹相对背景的相位偏移:%+d px(相关 %.3f)" % (shift, score))
            if abs(shift) < 2:
                problems.append(
                    "玻璃内的条纹相对背景**没有位移**(%d px)⇒ 折射没把背景挪位" % shift
                )

    # ---- 2) 清漆:高光区多出一层锐利高光(差分图上"窄而亮"的峰) ----
    coat = pixels_of("coat")
    if not coat:
        problems.append("找不到清漆件的像素(掩码映射不对?)")
    else:
        diffs = [
            (index, abs(luminance(current_rgb, index) - luminance(control_rgb, index)))
            for index in coat
        ]
        peak = max((d for _, d in diffs), default=0.0)
        changed = [index for index, d in diffs if d >= 8.0]
        notes.append(
            "· 清漆球的差分:峰值 %.1f · 变化像素 %d/%d" % (peak, len(changed), len(coat))
        )
        if peak < 12.0:
            problems.append("开清漆后高光区几乎没有变化(峰值差 %.1f < 12)" % peak)
        if len(changed) < 8:
            problems.append("清漆的差分像素太少(%d)⇒ 清漆没接上" % len(changed))
        elif len(changed) > 0.25 * len(coat):
            # ★ 清漆是"**多一层**高光"⇒ 差分应当是**局部的**(只在高光附近),
            #   而不是整球都变(整球都变 ⇒ 那是"基色/漫反射"变了,不是清漆)。
            problems.append(
                "清漆的差分覆盖了 %.0f%% 的球面 ⇒ 不是『多一层高光』而是整体变了"
                % (100.0 * len(changed) / len(coat))
            )

    # ---- 3) 各向异性:高光沿拉丝方向拉长(亮区宽高比 ≫ 1) ----
    brushed = pixels_of("brushed")
    if not brushed:
        problems.append("找不到拉丝金属件的像素(掩码映射不对?)")
    else:
        diffs = [
            (index, abs(luminance(current_rgb, index) - luminance(control_rgb, index)))
            for index in brushed
        ]
        peak = max((d for _, d in diffs), default=0.0)
        notes.append("· 拉丝件的差分峰值:%.1f" % peak)
        if peak < 6.0:
            problems.append("各向异性几乎没有效果(峰值差 %.1f < 6)" % peak)
        else:
            # ★ **高光的形状**:取该件里最亮的 N 个像素 ⇒ 量它们的横向宽度。
            #   各向异性把高光**沿切线拉长** ⇒ 横向宽度应当明显大于对照组。
            def highlight_width(rgb):
                values = sorted(
                    ((luminance(rgb, index), index) for index in brushed), reverse=True
                )
                top = [index for _, index in values[:400]]
                xs = [index % width for index in top]
                return max(xs) - min(xs) + 1

            width_current = highlight_width(current_rgb)
            width_control = highlight_width(control_rgb)
            ratio = width_current / max(1.0, float(width_control))
            notes.append(
                "· 各向异性高光的横向宽度:G4 %d px · 对照 %d px(比值 %.2f)"
                % (width_current, width_control, ratio)
            )
            if ratio < 1.6:
                problems.append(
                    "各向异性的高光没有被沿切线拉长(宽度比 %.2f < 1.6)⇒ 切线基/各向异性没接上"
                    % ratio
                )

    # ---- 4) 次表面:变化集中在轮廓 + 边缘更接近背景色 ----
    skin = pixels_of("skin")
    if not skin:
        problems.append("找不到次表面件的像素(掩码映射不对?)")
    else:
        x0, x1, y0, y1 = bbox(skin, width)
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        radius = max(x1 - x0, y1 - y0) / 2.0
        edge = []
        interior = []
        for index in skin:
            distance = math.hypot(index % width - cx, index // width - cy)
            if distance > radius * 0.85:
                edge.append(index)
            elif distance < radius * 0.6:
                interior.append(index)
        diffs = [
            abs(luminance(current_rgb, index) - luminance(control_rgb, index)) for index in skin
        ]
        peak = max(diffs, default=0.0)
        edge_diff = sum(
            abs(luminance(current_rgb, index) - luminance(control_rgb, index)) for index in edge
        )
        total_diff = sum(diffs)
        notes.append(
            "· 次表面球的差分:峰值 %.1f · 边缘占比 %.0f%%"
            % (peak, 100.0 * edge_diff / max(total_diff, 1e-6))
        )
        if peak < 3.0:
            problems.append("次表面几乎没有效果(峰值差 %.1f < 3)" % peak)
        if total_diff > 1e-6 and edge_diff / total_diff < 0.30:
            problems.append(
                "次表面的变化没有集中在轮廓(边缘只占 %.0f%%)⇒ 扩散不是『边缘透光』的样子"
                % (100.0 * edge_diff / total_diff)
            )
        # 边缘像素应当更接近背景色(透光 ⇒ 背景从边缘透进来)。
        bg_id = mask_ids.get("bg", 0)
        background = [
            luminance(current_rgb, index)
            for index in range(width * height)
            if current_mask[index] == bg_id
        ]
        if background and edge:
            mean_bg = sum(background) / len(background)
            def closeness(pixels, rgb):
                values = [luminance(rgb, index) for index in pixels]
                return sum(abs(v - mean_bg) for v in values) / len(values)
            near_current = closeness(edge, current_rgb)
            near_control = closeness(edge, control_rgb)
            notes.append(
                "· 边缘与背景色的距离:G4 %.1f · 对照 %.1f(越小越『透光』)"
                % (near_current, near_control)
            )
            if near_current >= near_control:
                problems.append(
                    "次表面的边缘没有更接近背景色(%.1f vs %.1f)⇒ 『边缘透光』没发生"
                    % (near_current, near_control)
                )

    # ---- 5) 体积吸收(Beer):远处的颜色按 exp(−σ_a·d) 衰减 ----
    if args.fog:
        fog_rgb = load_rgb(os.path.join(args.fog, "raw", "frame_00000.rgb"))
        # ★ **按距离比**:同一个像素在"有介质"与"没介质"两遍之间的亮度比
        #   ⇒ 远处(背景板)应当比近处(球)衰减得更多(Beer 定律:exp(−σ_a·d))。
        def ratio_of(mask_id):
            values = []
            for index in range(width * height):
                if current_mask[index] != mask_id:
                    continue
                base = luminance(current_rgb, index)
                if base < 1.0e-3:
                    continue  # 太暗 ⇒ 比值没有意义
                values.append(luminance(fog_rgb, index) / base)
            if not values:
                return None
            return sum(values) / len(values)

        far_ratio = ratio_of(mask_ids.get("bg", 0))
        near_ratio = ratio_of(mask_ids.get("skin", 0))
        if far_ratio is None or near_ratio is None:
            problems.append("量不到像素(体积吸收判据失效)")
        else:
            notes.append(
                "· 体积吸收的亮度比:远处 %.3f · 近处 %.3f(远处应当更小)" % (far_ratio, near_ratio)
            )
            if far_ratio >= near_ratio - 0.01:
                problems.append(
                    "体积吸收没有按距离衰减(远处 %.3f vs 近处 %.3f)⇒ Beer 通道没接上"
                    % (far_ratio, near_ratio)
                )

    for line in notes:
        print(line)
    if problems:
        print("")
        for line in problems:
            print("✗ %s" % line)
        return 1
    print("✓ G4 材质族的可辨识判据全过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
