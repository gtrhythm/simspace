#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G8 对拍**:我们这一侧 vs 参考渲染器那一侧 —— 图像相似度 + **能量分布对拍**。

★ **口径**(纪律:每个结论都要说清它站在哪一级):
  | 级别 | 对照物 | 能支持的说法 |
  |---|---|---|
  | **L1** | 解析/物理量(能量、色溢比、白炉) | "物理自洽" |
  | **L2** | ★ **真·跨实现**(参考渲染器的实际输出) | "与该参考实现在这个场景/这个指标上接近" |
  | **L3** | 自研高样本参照(自己跟自己比) | **只**"收敛了"(**不能说**"达到参考水平") |

★ **做什么**:
  1. 读我们这一侧的**线性 HDR 帧**(EXR)与参考那一侧的**线性帧**(PFM/EXR);
  2. 用**同一套显示变换**(曝光 → Narkowicz ACES(白点归一)→ sRGB 编码)把两边变成 8bit
     ⇒ **显示变换不是差异来源**(两边同一段代码);
  3. **图像相似度** ⇒ 复用 **13l 的工具**(`tools/check_image_similarity.py` 的指标函数);
  4. **能量分布对拍** ⇒ 线性亮度的**对数分桶直方图**(32 桶)· 报
     **总能量比**与**直方图 L1 偏差**;
  5. 写一份 JSON 报告(**机器可查**)⇒ 机检 14h 读它。

★ 只用标准库;不装包;不联网。
"""

import argparse
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import g8_exr  # noqa: E402

# ★ **13l 的图像相似度工具**(复用它的指标实现 ⇒ 两边的口径只有一份)。
import check_image_similarity as sim13l  # noqa: E402

# =============================================================================
# 一、显示变换(两边共用 ⇒ 差异只来自渲染)
# =============================================================================

def aces_fitted(x):
    """Narkowicz ACES 拟合(与 `renderkit::shade::aces_fitted` 同一份公式)。"""
    x = max(0.0, min(1.0, x))
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    return max(0.0, min(1.0, (x * (a * x + b)) / (x * (c * x + d) + e)))


def aces_display(x):
    """白点归一(0 → 0,1 → 1)—— 与 `shade::aces_display` 一致。"""
    return max(0.0, min(1.0, aces_fitted(x) / aces_fitted(1.0)))


def linear_to_srgb(value):
    """线性 → sRGB(标准传递函数)—— 与 `shade::linear_to_srgb` 一致。"""
    value = max(0.0, min(1.0, value))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def to_rgb8(pixels, width, height, exposure=1.0):
    """线性帧 ⇒ 8bit sRGB(曝光 → ACES → sRGB → 量化)。"""
    out = bytearray(width * height * 3)
    for index in range(width * height * 3):
        value = pixels[index] * exposure
        mapped = aces_display(value)
        encoded = linear_to_srgb(mapped)
        out[index] = max(0, min(255, int(round(encoded * 255.0))))
    return bytes(out)


# =============================================================================
# 二、能量直方图(线性域 · 对数分桶)
# =============================================================================

# ★ 直方图的分桶口径:**线性亮度**的对数分桶(32 桶,1e-4 … 1e2)。
#   低于下界的算进第 0 桶、高于上界的算进最后一桶 ⇒ 能量不会"跑出桶外"丢掉。
HIST_EDGES = [10.0 ** (-4.0 + 6.0 * index / 32.0) for index in range(33)]


def luma(pixels):
    out = [0.0] * (len(pixels) // 3)
    for index in range(len(out)):
        base = index * 3
        out[index] = (
            0.2126 * pixels[base]
            + 0.7152 * pixels[base + 1]
            + 0.0722 * pixels[base + 2]
        )
    return out


def energy_histogram(luminance):
    """⇒ (每桶占比列表, 总能量=亮度均值, 峰值亮度)。"""
    bins = [0.0] * 32
    total = 0.0
    for value in luminance:
        total += value
        if value <= 0.0:
            bins[0] += 1.0
            continue
        if value >= HIST_EDGES[-1]:
            bins[31] += 1.0
            continue
        # ★ 二分找桶(分桶边界固定 ⇒ 逐字节可复现)。
        low, high = 0, 32
        while low + 1 < high:
            middle = (low + high) // 2
            if value < HIST_EDGES[middle]:
                high = middle
            else:
                low = middle
        bins[low] += 1.0
    count = float(len(luminance))
    return [b / count for b in bins], (total / count if count else 0.0), max(luminance) if luminance else 0.0


def percentile(sorted_values, fraction):
    """★ **分位数**(线性插值)—— 用于"高光区"切分与**抗尖峰**的 RMSE。"""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = fraction * (len(sorted_values) - 1)
    low = int(position)
    high = min(low + 1, len(sorted_values) - 1)
    weight = position - low
    return sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight


def highlight_split(luminance):
    """★ **能量落在哪儿**:高光区(亮度 ≥ 99 分位)占**总能量**的多少。

    ⇒ 这是**归因**用的数:两个实现的总能量差多少**不重要**,
      重要的是"差的能量是在高光区还是在大面积上"。
    """
    if not luminance:
        return {"threshold": 0.0, "pixels": 0, "energy_fraction": 0.0}
    ordered = sorted(luminance)
    threshold = percentile(ordered, 0.99)
    total = sum(ordered)
    hot = [value for value in luminance if value >= threshold]
    hot_energy = sum(hot)
    return {
        "threshold": threshold,
        "pixels": len(hot),
        "energy_fraction": (hot_energy / total) if total > 0 else 0.0,
        "note": "★ 亮度 ≥ 99 分位的像素占**总能量**的比例(高光区)",
    }


def histogram_l1(hist_a, hist_b):
    """两个直方图的 **L1 距离**(0 = 完全一样;1 = 毫无重叠)。"""
    return sum(abs(a - b) for a, b in zip(hist_a, hist_b))


# =============================================================================
# 三、主流程
# =============================================================================

def main():
    parser = argparse.ArgumentParser(description="G8 对拍:图像相似度 + 能量分布")
    parser.add_argument("--scene", required=True, help="场景名(报告里写)")
    parser.add_argument("--ours", required=True, help="我们这一侧的线性帧(EXR)")
    parser.add_argument("--theirs", required=True, help="参考那一侧的线性帧(PFM 或 EXR)")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--exposure", type=float, default=1.0,
                        help="参考那一侧要补的曝光(我们这一侧的 EXR 已经带曝光)")
    parser.add_argument("--out", required=True, help="输出目录")
    parser.add_argument("--level", default="L2", choices=("L1", "L2", "L3"),
                        help="★ 这一条结论站在哪一级(报告里必须写明)")
    parser.add_argument("--note", default="", help="补充说明(写进报告)")
    parser.add_argument("--reference-render", default="", help="参考渲染器与版本(写进报告)")
    args = parser.parse_args()

    width, height, ours = g8_exr.read_exr_rgb(args.ours)
    if (width, height) != (args.width, args.height):
        raise SystemExit("❌ 我们这一侧的帧尺寸不对:%d×%d" % (width, height))
    if args.theirs.lower().endswith(".pfm"):
        tw, th, theirs = g8_exr.read_pfm_rgb(args.theirs)
    else:
        tw, th, theirs = g8_exr.read_exr_rgb(args.theirs)
    if (tw, th) != (width, height):
        raise SystemExit("❌ 参考帧尺寸不对:%d×%d(我们要 %d×%d)" % (tw, th, width, height))

    os.makedirs(args.out, exist_ok=True)
    ours_rgb = to_rgb8(ours, width, height, 1.0)
    theirs_rgb = to_rgb8(theirs, width, height, args.exposure)
    ours_path = os.path.join(args.out, "ours.rgb")
    theirs_path = os.path.join(args.out, "theirs.rgb")
    with open(ours_path, "wb") as fh:
        fh.write(ours_rgb)
    with open(theirs_path, "wb") as fh:
        fh.write(theirs_rgb)

    # ---- 图像相似度(13l 工具的指标)----
    strict, loose = sim13l.compare(theirs_rgb, ours_rgb, width, height, [])
    # ---- 能量分布(线性域)----
    # ★ 参考那一侧的帧**没有曝光** ⇒ 能量与逐像素误差都要先补上曝光(两边同口径)。
    theirs_exposed = [value * args.exposure for value in theirs]
    ours_luma = luma(ours)
    theirs_luma = luma(theirs_exposed)
    ours_hist, ours_energy, ours_peak = energy_histogram(ours_luma)
    theirs_hist, theirs_energy, theirs_peak = energy_histogram(theirs_luma)
    deviation = histogram_l1(ours_hist, theirs_hist)
    # ---- 逐像素误差(线性域)----
    sum_sq = 0.0
    max_abs = 0.0
    for index in range(len(ours)):
        diff = ours[index] - theirs_exposed[index]
        sum_sq += diff * diff
        max_abs = max(max_abs, abs(diff))
    rmse = math.sqrt(sum_sq / len(ours))
    # ★ **抗尖峰**的 RMSE(两边各自按 99.9 分位截断)⇒ 单像素 HDR 尖峰不淹没整体误差。
    ours_ceiling = percentile(sorted(ours_luma), 0.999)
    theirs_ceiling = percentile(sorted(theirs_luma), 0.999)
    clipped_sq = 0.0
    for index in range(len(ours)):
        a_value = min(ours[index], ours_ceiling)
        b_value = min(theirs_exposed[index], theirs_ceiling)
        diff = a_value - b_value
        clipped_sq += diff * diff
    clipped_rmse = math.sqrt(clipped_sq / len(ours))
    energy_ratio = (ours_energy / theirs_energy) if theirs_energy > 0 else 0.0
    # ---- 逐像素**亮度一致率**(线性域 · 相对误差)⇒ 比 SSIM 更抗噪、更好解释 ----
    agree = {"5%": 0, "10%": 0, "20%": 0}
    counted = 0
    for index in range(len(ours_luma)):
        reference = theirs_luma[index]
        if reference <= 0.02:
            continue          # ★ 太暗的像素(阴影里)不计入(相对误差没有意义)
        counted += 1
        relative = abs(ours_luma[index] - reference) / reference
        if relative <= 0.05:
            agree["5%"] += 1
        if relative <= 0.10:
            agree["10%"] += 1
        if relative <= 0.20:
            agree["20%"] += 1
    agreement = {
        "counted_pixels": counted,
        "within_5pct": agree["5%"] / counted if counted else 0.0,
        "within_10pct": agree["10%"] / counted if counted else 0.0,
        "within_20pct": agree["20%"] / counted if counted else 0.0,
        "note": "★ 线性域的**逐像素亮度相对误差**;参考值 ≤ 0.02 的暗像素不计入(相对误差无意义)",
    }

    report = {
        "format": "simspace-g8-compare/1.0",
        "scene": args.scene,
        "level": args.level,
        "level_meaning": {
            "L1": "对照物 = 解析/物理量(能量/色溢比/白炉)⇒ 只支持'物理自洽'",
            "L2": "对照物 = 参考渲染器的实际输出 ⇒ 只支持'与该参考实现在这个场景/这个指标上接近'",
            "L3": "对照物 = 自研高样本参照 ⇒ 只支持'收敛了'(★ 不许说'达到参考水平')",
        }[args.level],
        "reference_render": args.reference_render,
        "width": width,
        "height": height,
        "exposure_theirs": args.exposure,
        "image_similarity": {
            "basis": "显示域(8bit sRGB)· 两边都过**同一段**显示变换(曝光 → ACES(白点归一) → sRGB 编码)",
            "pixel_diff_ratio": strict["pixel_diff_ratio"],
            "ssim": strict["ssim"],
            "sharpness_ratio": strict["sharpness_ratio"],
            "noise_ratio": strict["noise_ratio"],
            "hist_distance": strict["hist_distance"],
            "note": "★ 指标来自 13l 的工具 `tools/check_image_similarity.py`(复用 ⇒ 口径只有一份)",
        },
        "energy": {
            "basis": "线性域(曝光后的线性辐亮度)· 不是显示域 ⇒ 物理量口径",
            "ours_total": ours_energy,
            "theirs_total": theirs_energy,
            "energy_ratio": energy_ratio,
            "ours_peak": ours_peak,
            "theirs_peak": theirs_peak,
            "histogram_l1": deviation,
            "histogram_bins": 32,
            "histogram_edges": HIST_EDGES,
            "ours_histogram": ours_hist,
            "theirs_histogram": theirs_hist,
            "rmse_linear": rmse,
            "max_abs_diff_linear": max_abs,
            "pixel_agreement": agreement,
            "highlight_split": {
                "basis": "线性域 · 按**亮度 99 分位**切高光区 ⇒ 回答'差的能量在高光还是在大面积'",
                "ours": highlight_split(ours_luma),
                "theirs": highlight_split(theirs_luma),
            },
            "rmse_linear_clipped": clipped_rmse,
            "rmse_linear_clipped_note": (
                "★ **抗尖峰**的线性域 RMSE:两边各自按 99.9 分位截断后再算 ⇒ "
                "单像素的 HDR 高光尖峰(参考那一侧常有)不会淹没整体误差。"
                "crystal_sphere 的 `rmse_linear` 被参考侧的单像素尖峰主导 ⇒ 只看它没有意义。"),
        },
        "files": {
            "ours_linear": args.ours,
            "theirs_linear": args.theirs,
            "ours_rgb8": ours_path,
            "theirs_rgb8": theirs_path,
        },
        "note": args.note,
    }
    report_path = os.path.join(args.out, "report.json")
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print("✅ %s · 级别 %s" % (args.scene, args.level))
    print("   图像相似度: pixel_diff_ratio %.4f · ssim %.4f · sharpness %.4f · noise %.4f · hist %.4f"
          % (strict["pixel_diff_ratio"], strict["ssim"], strict["sharpness_ratio"],
             strict["noise_ratio"], strict["hist_distance"]))
    print("   能量: 我们 %.6f vs 参考 %.6f ⇒ 比 %.4f · 直方图 L1 偏差 %.4f · RMSE %.6f"
          % (ours_energy, theirs_energy, energy_ratio, deviation, rmse))
    print("   报告:" + report_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
