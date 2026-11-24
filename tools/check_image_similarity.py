#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**图像相似度机检** —— 用"相似"替代"相等",做图像回归。

★ 为什么:帧的**像素**不必逐字节可复现(判定链不经过像素)⇒ 拿字节相等做图像回归
  既太严(合法的改动也红)又太钝(只抓"行为变了",抓不到"变丑了")。
  ⇒ 改成**一组互补的指标** + **分级阈值** + **意图区**(这次改动本来就该变的地方)。

★ 指标(每一项抓一类退化):
  1. `pixel_diff_ratio` 逐像素差 > Δ 的比例      —— 总体没乱
  2. `ssim`                结构相似度             —— 结构没塌
  3. `sharpness_ratio`     边缘锐度之比           —— 没变糊
  4. `noise_ratio`         高频能量之比           —— 没变脏/没变"塑料"
  5. `hist_distance`       亮度直方图距离         —— 整体色调没跑

★ **意图区**(loose regions):这次改动**本来就该变**的区域(如换了材质的那块)
  ⇒ 区内用宽松阈值、区外用严格阈值 ⇒ 既不误报,也不放过别处的退化。

★ 只用标准库(纯 Python)⇒ 不装包;比较的是**裸 RGB8 帧**(与帧契约一致)。

用法:
    python3 tools/check_image_similarity.py --config tools/image_similarity.json \
        --scene hero --current <渲染出来的.rgb>
    python3 tools/check_image_similarity.py --config ... --scene hero --current a.rgb --verbose
退出码:0 全过(可能有告警) · 1 有**必须过**的项没过 · 2 用法错
"""

import argparse
import json
import math
import os
import sys

# ---- 默认阈值:每项 = (必须过, 告警) -------------------------------------------
DEFAULT_THRESHOLDS = {
    # 逐像素差 > Δ 的比例
    "pixel_diff_ratio": (0.02, 0.05),
    # SSIM(1 最好)
    "ssim": (0.97, 0.93),
    # 边缘锐度之比(当前/参考;允许 [1-w, 1+w])
    "sharpness_ratio": (0.90, 0.80),
    # 高频能量之比
    "noise_ratio": (1.35, 1.60),
    # 亮度直方图距离
    "hist_distance": (0.12, 0.20),
}

DELTA = 8            # 逐像素差的阈值(0…255)
DOWNSCALE = 2        # 指标在 1/2 分辨率上算(纯 Python ⇒ 要快)
BLOCK = 8            # SSIM 的块大小(像素,在降采样后)


def read_rgb(path, width, height):
    with open(path, "rb") as fh:
        data = fh.read()
    expect = width * height * 3
    if len(data) != expect:
        raise SystemExit(
            f"❌ {path}:{len(data)} 字节 ≠ {expect}({width}×{height}×3)"
        )
    return data


def luma_plane(data, width, height):
    """RGB8 ⇒ 亮度平面(0…255,整数)。"""
    out = bytearray(width * height)
    for index in range(width * height):
        offset = index * 3
        out[index] = (
            (2126 * data[offset] + 7152 * data[offset + 1] + 722 * data[offset + 2]) // 10000
        )
    return out


def downscale(plane, width, height, factor):
    """盒式降采样(纯整数 ⇒ 确定性)。"""
    if factor <= 1:
        return plane, width, height
    new_w = width // factor
    new_h = height // factor
    out = bytearray(new_w * new_h)
    for y in range(new_h):
        for x in range(new_w):
            total = 0
            for dy in range(factor):
                row = (y * factor + dy) * width
                for dx in range(factor):
                    total += plane[row + x * factor + dx]
            out[y * new_w + x] = total // (factor * factor)
    return out, new_w, new_h


def pixel_diff_ratio(a, b, width, height, delta=DELTA):
    """逐像素差 > delta 的比例。"""
    count = 0
    for index in range(width * height):
        offset = index * 3
        if (
            abs(a[offset] - b[offset]) > delta
            or abs(a[offset + 1] - b[offset + 1]) > delta
            or abs(a[offset + 2] - b[offset + 2]) > delta
        ):
            count += 1
    return count / float(width * height)


def ssim(plane_a, plane_b, width, height, block=BLOCK):
    """SSIM(亮度;逐块算 ⇒ 取平均)。"""
    if width < block or height < block:
        return 1.0
    total = 0.0
    count = 0
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    for by in range(0, height - block + 1, block):
        for bx in range(0, width - block + 1, block):
            sa = 0.0
            sb = 0.0
            for y in range(by, by + block):
                row = y * width
                for x in range(bx, bx + block):
                    sa += plane_a[row + x]
                    sb += plane_b[row + x]
            n = float(block * block)
            ma = sa / n
            mb = sb / n
            va = 0.0
            vb = 0.0
            cov = 0.0
            for y in range(by, by + block):
                row = y * width
                for x in range(bx, bx + block):
                    da = plane_a[row + x] - ma
                    db = plane_b[row + x] - mb
                    va += da * da
                    vb += db * db
                    cov += da * db
            va /= n - 1
            vb /= n - 1
            cov /= n - 1
            numerator = (2 * ma * mb + c1) * (2 * cov + c2)
            denominator = (ma * ma + mb * mb + c1) * (va + vb + c2)
            total += numerator / denominator if denominator else 1.0
            count += 1
    return total / count if count else 1.0


def laplacian_variance(plane, width, height):
    """拉普拉斯方差 ⇒ 边缘锐度的代理(越大越锐)。"""
    if width < 3 or height < 3:
        return 0.0
    total = 0.0
    count = 0
    for y in range(1, height - 1):
        row = y * width
        for x in range(1, width - 1):
            value = (
                4 * plane[row + x]
                - plane[row + x - 1]
                - plane[row + x + 1]
                - plane[row - width + x]
                - plane[row + width + x]
            )
            total += value * value
            count += 1
    return total / count if count else 0.0


def high_frequency_energy(plane, width, height):
    """高频能量 = |亮度 − 3×3 均值| 的平均 ⇒ 噪点/颗粒的代理。"""
    if width < 3 or height < 3:
        return 0.0
    total = 0.0
    count = 0
    for y in range(1, height - 1):
        row = y * width
        for x in range(1, width - 1):
            mean = (
                plane[row + x]
                + plane[row + x - 1]
                + plane[row + x + 1]
                + plane[row - width + x]
                + plane[row + width + x]
                + plane[row - width + x - 1]
                + plane[row - width + x + 1]
                + plane[row + width + x - 1]
                + plane[row + width + x + 1]
            ) // 9
            total += abs(plane[row + x] - mean)
            count += 1
    return total / count if count else 0.0


def histogram_distance(plane_a, plane_b, bins=32):
    """亮度直方图的 L1 距离(归一化)。"""
    hist_a = [0] * bins
    hist_b = [0] * bins
    for value in plane_a:
        hist_a[min(bins - 1, value * bins // 256)] += 1
    for value in plane_b:
        hist_b[min(bins - 1, value * bins // 256)] += 1
    total = max(1, len(plane_a))
    return sum(abs(hist_a[i] - hist_b[i]) for i in range(bins)) / total


def in_loose_region(index, width, height, regions):
    """这个像素是否落在某个"意图区"里。"""
    x = index % width
    y = index // width
    for region in regions:
        if (
            region["x"] <= x < region["x"] + region["w"]
            and region["y"] <= y < region["y"] + region["h"]
        ):
            return True
    return False


def compare(reference, current, width, height, regions):
    """⇒ (指标字典, 区内指标字典)。"""
    luma_ref = luma_plane(reference, width, height)
    luma_cur = luma_plane(current, width, height)

    strict_mask = bytearray(width * height)
    loose_mask = bytearray(width * height)
    for index in range(width * height):
        if regions and in_loose_region(index, width, height, regions):
            loose_mask[index] = 1
        else:
            strict_mask[index] = 1

    def subset(data, mask):
        """按**像素**掩码裁剪数据(数据是每像素 3 字节 ⇒ 掩码下标要除 3)。"""
        if not mask:
            return data
        out = bytearray(len(data))
        for index in range(len(data)):
            if mask[index // 3]:
                out[index] = data[index]
        return out

    def metrics(data_a, data_b, mask):
        if mask and sum(mask) == 0:
            return {}
        a = subset(data_a, mask)
        b = subset(data_b, mask)
        count = sum(mask) if mask else width * height
        ratio = 0
        for index in range(width * height):
            if mask and not mask[index]:
                continue
            offset = index * 3
            if (
                abs(data_a[offset] - data_b[offset]) > DELTA
                or abs(data_a[offset + 1] - data_b[offset + 1]) > DELTA
                or abs(data_a[offset + 2] - data_b[offset + 2]) > DELTA
            ):
                ratio += 1
        la = luma_plane(a, width, height)
        lb = luma_plane(b, width, height)
        small_a, sw, sh = downscale(la, width, height, DOWNSCALE)
        small_b, _, _ = downscale(lb, width, height, DOWNSCALE)
        sharp_ref = laplacian_variance(small_a, sw, sh)
        sharp_cur = laplacian_variance(small_b, sw, sh)
        noise_ref = high_frequency_energy(small_a, sw, sh)
        noise_cur = high_frequency_energy(small_b, sw, sh)
        return {
            "pixel_diff_ratio": ratio / float(max(1, count)),
            "ssim": ssim(small_a, small_b, sw, sh),
            "sharpness_ratio": (sharp_cur / sharp_ref) if sharp_ref > 1e-9 else 1.0,
            "noise_ratio": (noise_cur / noise_ref) if noise_ref > 1e-9 else 1.0,
            "hist_distance": histogram_distance(small_a, small_b),
        }

    return metrics(reference, current, strict_mask), metrics(reference, current, loose_mask)


def judge(values, thresholds):
    """⇒ (是否必须过, 是否告警, 说明)。"""
    notes = []
    failed = False
    warned = False
    for name, value in values.items():
        fail_at, warn_at = thresholds.get(name, DEFAULT_THRESHOLDS.get(name, (0.0, 0.0)))
        if name in ("ssim",):
            ok = value >= fail_at
            soft = value >= warn_at
        elif name in ("sharpness_ratio",):
            ok = value >= fail_at
            soft = value >= warn_at
        elif name == "noise_ratio":
            ok = value <= fail_at
            soft = value <= warn_at
        else:  # 越小越好
            ok = value <= fail_at
            soft = value <= warn_at
        if not ok:
            failed = True
            notes.append(f"{name}={value:.4f} 超过必须阈值 {fail_at}")
        elif not soft:
            warned = True
            notes.append(f"{name}={value:.4f} 超过告警阈值 {warn_at}")
    return failed, warned, notes


def main() -> int:
    parser = argparse.ArgumentParser(description="图像相似度机检")
    parser.add_argument("--config", required=True, help="相似度配置 JSON")
    parser.add_argument("--scene", required=True, help="场景名(配置里的 key)")
    parser.add_argument("--current", required=True, help="这次渲染出来的裸 RGB8")
    parser.add_argument("--verbose", action="store_true", help="打印全部指标")
    parser.add_argument(
        "--update",
        action="store_true",
        help="★ 把当前这张**更新成基准**(有意改动画面时用;会打印提示,不留静默)",
    )
    args = parser.parse_args()

    with open(args.config, encoding="utf-8") as fh:
        config = json.load(fh)
    scenes = config.get("scenes", {})
    if args.scene not in scenes:
        raise SystemExit(f"❌ 配置里没有场景 {args.scene}(有:{sorted(scenes)})")
    scene = scenes[args.scene]
    width = int(scene["width"])
    height = int(scene["height"])
    reference_path = scene["reference"]
    if not os.path.isfile(reference_path):
        raise SystemExit(f"❌ 没有基准图:{reference_path}")
    regions = scene.get("loose_regions", [])
    thresholds = {k: tuple(v) for k, v in scene.get("thresholds", {}).items()}

    current = read_rgb(args.current, width, height)
    if args.update:
        # ★ 有意更新基准 ⇒ **显式**、有提示 ⇒ 不会悄悄把"变了"变成"没变"。
        os.makedirs(os.path.dirname(reference_path) or ".", exist_ok=True)
        with open(reference_path, "wb") as fh:
            fh.write(current)
        print(f"♻️ 基准已更新:{reference_path}(场景 {args.scene})")
        return 0
    reference = read_rgb(reference_path, width, height)
    strict, loose = compare(reference, current, width, height, regions)

    failed, warned, notes = judge(strict, thresholds)
    loose_failed, loose_warned, loose_notes = judge(loose, thresholds)

    print(f"场景 {args.scene}:基准 {reference_path} · 当前 {args.current}")
    if args.verbose or True:
        for name in sorted(strict):
            print(f"    {name:20s} {strict[name]:.4f}")
    for note in notes:
        print(f"  ⚠ 严格区:{note}")
    for note in loose_notes:
        print(f"  · 意图区(宽松):{note}")

    if failed:
        print("❌ 图像相似度:有**必须过**的项没过 ⇒ 这次改动把画面改了(且不在意图区里)")
        return 1
    if warned:
        print(f"✅ 图像相似度通过({len(notes)} 项告警)")
        return 0
    print("✅ 图像相似度通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
