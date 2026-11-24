#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成**细节贴图**资产(`simspace-tex/1.0`)—— 程序化、可复现、零许可。

★ 它接的是材质 DSL 的 **`residual` 缝**(见 docs/design/material-dsl-spec.md §8):
  材质 = 结构层(大图案) + **细节层**(微观纹理)⇒ 后者今天由程序生成,
  将来换成**真实扫描**时**只换文件、不改格式、不改渲染器**。

★ 为什么要有这一层:程序化材质擅长"大尺度结构"(拉丝方向、冲孔、条纹),
  但**微观细节**(划痕、颗粒、油膜)几乎只能靠采样 ⇒ 这一层就是那个"采样源"。
  ⇒ 将来接 HDRI/扫描贴图时,**结构层与细节层各司其职**,不用重做材质。

★ 格式:`simspace-tex/1.0`
  - `width`/`height`:网格尺寸
  - `data`:行优先的 `[r,g,b]`(0…255;**中灰 128 = 中性**⇒ overlay/mix 不改基色)
  - `provenance`:来路与许可(与其它资产同一套口径)

用法:
    python3 tools/gen_detail_texture.py --out apps/laser-engraver/assets/tex/detail_brushed.tex.json \
        --width 256 --height 256 --kind brushed --seed 7
"""

import argparse
import hashlib
import json
import math
import os


def hash_noise(x: int, y: int, seed: int) -> float:
    """确定性哈希噪声(0…1)—— 整数哈希 ⇒ 跨机器可复现。"""
    value = (x * 374761393 + y * 668265263 + seed * 1274126177) & 0xFFFFFFFF
    value = (value ^ (value >> 13)) * 1274126177 & 0xFFFFFFFF
    value = value ^ (value >> 16)
    return (value & 0xFFFFFF) / float(0xFFFFFF)


def brushed(width: int, height: int, seed: int):
    """拉丝微观细节 ⇒ (albedo, roughness, normal)。

    ★ 三个通道一起给:
    · **albedo**:细密条纹 + 稀疏颗粒 + 几道深划痕(中灰 = 中性);
    · **roughness**:划痕处**更亮**(更光滑)⇒ 金属才有"拉丝"的各向异性观感;
    · **normal**:由高度场梯度得到的**切空间法线**⇒ 边缘能接住光。
    """
    height_map = []
    for y in range(height):
        row = []
        for x in range(width):
            streak = hash_noise(0, y, seed) * 0.35 + hash_noise(x // 2, 0, seed + 1) * 0.1
            speck = hash_noise(x, y, seed + 2) * 0.12
            scratch = 0.0
            if hash_noise(x, y, seed + 3) > 0.9992:
                scratch = 0.45
            value = 0.5 + (streak - 0.2) * 1.6 + (speck - 0.06) * 2.0 + scratch
            row.append(max(0.0, min(1.0, value)))
        height_map.append(row)

    albedo = []
    roughness = []
    normal = []
    for y in range(height):
        for x in range(width):
            value = height_map[y][x]
            level = int(round(value * 255))
            albedo.append([level, level, level])
            # 划痕(高)处更光滑 ⇒ 粗糙度更低。
            rough = 0.5 + (value - 0.5) * 0.8
            roughness.append(int(round(max(0.0, min(1.0, rough)) * 255)))
            # ★ 法线:由高度场的**中心差分**得到(切空间)。
            left = height_map[y][max(0, x - 1)]
            right = height_map[y][min(width - 1, x + 1)]
            up = height_map[max(0, y - 1)][x]
            down = height_map[min(height - 1, y + 1)][x]
            nx = (left - right) * 2.0
            ny = (up - down) * 2.0
            nz = 1.0
            length = math.sqrt(nx * nx + ny * ny + nz * nz)
            nx, ny, nz = nx / length, ny / length, nz / length
            normal.append([
                int(round((nx * 0.5 + 0.5) * 255)),
                int(round((ny * 0.5 + 0.5) * 255)),
                int(round((nz * 0.5 + 0.5) * 255)),
            ])
    return albedo, roughness, normal


def speckle(width: int, height: int, seed: int):
    """颗粒/铸纹细节(各向同性)⇒ (albedo, roughness, normal)。"""
    height_map = []
    for y in range(height):
        row = []
        for x in range(width):
            grain = hash_noise(x, y, seed)
            blotch = hash_noise(x // 16, y // 16, seed + 7)
            value = max(0.0, min(1.0, 0.5 + (grain - 0.5) * 1.2 + (blotch - 0.5) * 0.6))
            row.append(value)
        height_map.append(row)
    albedo = []
    roughness = []
    normal = []
    for y in range(height):
        for x in range(width):
            value = height_map[y][x]
            level = int(round(value * 255))
            albedo.append([level, level, level])
            rough = 0.5 + (value - 0.5) * 0.6
            roughness.append(int(round(max(0.0, min(1.0, rough)) * 255)))
            left = height_map[y][max(0, x - 1)]
            right = height_map[y][min(width - 1, x + 1)]
            up = height_map[max(0, y - 1)][x]
            down = height_map[min(height - 1, y + 1)][x]
            nx = (left - right) * 2.0
            ny = (up - down) * 2.0
            length = math.sqrt(nx * nx + ny * ny + 1.0)
            normal.append([
                int(round((nx / length * 0.5 + 0.5) * 255)),
                int(round((ny / length * 0.5 + 0.5) * 255)),
                int(round((1.0 / length * 0.5 + 0.5) * 255)),
            ])
    return albedo, roughness, normal


KINDS = {"brushed": brushed, "speckle": speckle}


def main() -> int:
    parser = argparse.ArgumentParser(description="生成细节贴图资产")
    parser.add_argument("--out", required=True, help="输出文件(.tex.json)")
    parser.add_argument("--width", type=int, default=256, help="宽")
    parser.add_argument("--height", type=int, default=256, help="高")
    parser.add_argument("--kind", default="brushed", choices=sorted(KINDS), help="细节种类")
    parser.add_argument("--seed", type=int, default=7, help="确定性种子")
    parser.add_argument("--id", default=None, help="资产 id(默认 asset://tex/detail_<kind>)")
    parser.add_argument("--created", default="2026-11-21", help="出处里的创建日期")
    parser.add_argument(
        "--metallic", action="store_true",
        help="追加 **metallic 通道**(金属/粗糙工作流第四通道;128 = 中性)",
    )
    args = parser.parse_args()

    albedo, roughness, normal = KINDS[args.kind](args.width, args.height, args.seed)

    def metallic_of(kind: str, value: float, x: int, y: int) -> int:
        """金属度图(0…255;128 = 中性)。拉丝面 ⇒ 金属底 + 磨亮划痕;颗粒面 ⇒ 沿用高度。"""
        if kind == "brushed":
            base = 0.85 + (value - 0.5) * 0.2
            wear = hash_noise(x, y, 9001) * 0.15
            return int(round(max(0.0, min(1.0, base - wear)) * 255))
        base = 0.4 + (value - 0.5) * 0.5
        return int(round(max(0.0, min(1.0, base)) * 255))

    metallic = None
    if args.metallic:
        metallic = [
            metallic_of(args.kind, 0.5, x, y)
            for y in range(args.height)
            for x in range(args.width)
        ]

    asset_id = args.id or f"asset://tex/detail_{args.kind}"
    # ★ 格式 `simspace-tex/1.0`:**二进制**(头 + 裸 RGB)——
    #   JSON 版一张 256×256 要 ~900 KB(纯数字与逗号),二进制只要 196 KB;
    #   加载也快一个量级(不用逐项解析 JSON)。
    channels = ["albedo", "roughness"] + (["metallic"] if args.metallic else []) + ["normal"]
    header = {
        "format": "simspace-tex/1.0",
        "id": asset_id,
        "width": args.width,
        "height": args.height,
        "layout": "row-major,row0=v0",
        "channels": channels,
        "provenance": {
            "kind": "procedural",
            "source": {"id": "texgen", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": args.created,
            "generator": "tools/gen_detail_texture.py",
            "note": (
                f"程序化细节:{args.kind} · {args.width}×{args.height} · 种子 {args.seed}"
                " · **中灰 128 = 中性** ⇒ overlay/mix 不改基色"
                " · 将来可替换为真实扫描(同格式 ⇒ 渲染器不动)"
            ),
        },
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    # 布局:一行 JSON 头(以换行结束)+ 裸 RGB 字节。
    head = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    body = bytearray()
    for pixel in albedo:
        body.extend(bytes(pixel))
    body.extend(bytes(roughness))
    if metallic is not None:
        body.extend(bytes(metallic))
    for pixel in normal:
        body.extend(bytes(pixel))
    with open(args.out, "wb") as fh:
        fh.write(head)
        fh.write(bytes(body))
    digest = hashlib.sha256(open(args.out, "rb").read()).hexdigest()
    print(
        f"写了 {args.out}:{args.width}×{args.height} = {len(albedo)} 像素"
        f" · 通道 {'+'.join(channels)}"
        f" · {os.path.getsize(args.out) // 1024} KB · sha256:{digest[:16]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
