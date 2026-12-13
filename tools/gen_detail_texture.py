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


def height_field(width: int, height: int, seed: int):
    """★ **独立的高度场**(G3)—— 专用 height 通道的来源。

    ★ **故意与 albedo 的亮度不同**:albedo 是"划痕 + 颗粒"的亮度图,
      高度场是"**大尺度鼓包 + 细颗粒**"(另一个种子、另一个空间频率)
      ⇒ 位移的轮廓**由高度图决定**,而不是由亮度代理决定
      ⇒ 机检能分辨"真位移"与"亮度代理"(见 store-checks §63)。

    ★ 128(0.5)= 中性 = 零位移(与渲染器一致的口径)。
    """
    field = []
    for y in range(height):
        row = []
        for x in range(width):
            # 大尺度:两个方向的余弦乘积(几个波长 ⇒ 几道鼓包)。
            big = math.cos(2.0 * math.pi * x / max(1.0, width / 4.0)) * math.cos(
                2.0 * math.pi * y / max(1.0, height / 4.0)
            )
            grain = hash_noise(x, y, seed + 31) - 0.5
            value = 0.5 + big * 0.28 + grain * 0.16
            row.append(max(0.0, min(1.0, value)))
        field.append(row)
    return field


def fine(width: int, height: int, seed: int):
    """★ **细噪声**(G3 各向异性过滤的测试件)—— 中等幅度的白噪声(**不饱和**)。

    ★ **为什么不饱和很关键**:mip 层是"2×2 平均"⇒ 若原图黑白饱和,
      平均之后**还是**黑白(对比度不降)⇒ 各向同性滤波(按长轴选 mip)
      也"看起来很清楚"(其实是走样);只有**中等幅度**的噪声才会被 mip 真的抹平
      ⇒ 各向异性滤波(按短轴选 mip + 沿长轴抽样)保住的细节才**量得出来**。
    ★ 幅度 ±0.25 ⇒ 不触到 0/255 ⇒ mip 层的对比度按 1/2、1/4 … 递减。
    """
    albedo = []
    roughness = []
    normal = []
    for y in range(height):
        for x in range(width):
            grain = hash_noise(x, y, seed) - 0.5
            blotch = hash_noise(x // 32, y // 32, seed + 5) - 0.5
            value = 0.5 + grain * 0.5 + blotch * 0.25
            level = int(round(max(0.0, min(1.0, value)) * 255))
            albedo.append([level, level, level])
            rough = 0.5 + (value - 0.5) * 0.4
            roughness.append(int(round(max(0.0, min(1.0, rough)) * 255)))
            left = hash_noise(max(0, x - 1), y, seed) - hash_noise(min(width - 1, x + 1), y, seed)
            up = hash_noise(x, max(0, y - 1), seed) - hash_noise(x, min(height - 1, y + 1), seed)
            nx, ny, nz = left * 4.0, up * 4.0, 1.0
            length = math.sqrt(nx * nx + ny * ny + nz * nz)
            normal.append([
                int(round((nx / length * 0.5 + 0.5) * 255)),
                int(round((ny / length * 0.5 + 0.5) * 255)),
                int(round((nz / length * 0.5 + 0.5) * 255)),
            ])
    return albedo, roughness, normal


def uvramp(width: int, height: int, seed: int):
    """★ **UV 编码贴图**(G3)—— 把 UV 直接写进 albedo。

    ★ **为什么**:要机检"图案按 UV 落位",就得能**从画面反解出 UV**。
      这张贴图的 albedo = `(255·u, 255·v, 128)` ⇒ 用**平直着色 + 白色底 + multiply**
      渲出来时,像素的 R 通道**就是**采样点的 u、G 通道**就是** v
      ⇒ 机检可以把渲染结果反解成 UV 图,再核"落位 / 无拉伸"。

    ★ roughness = 128(中性)· normal = 平(不扰动)⇒ 只剩 albedo 在说话。
    ★ u/v 用**像素中心**取值 ⇒ 与采样器的双线性插值口径一致。
    """
    albedo = []
    roughness = []
    normal = []
    for y in range(height):
        for x in range(width):
            u = x / max(1, width - 1)
            v = y / max(1, height - 1)
            albedo.append([int(round(u * 255)), int(round(v * 255)), 128])
            roughness.append(128)
            normal.append([128, 128, 255])
    return albedo, roughness, normal


KINDS = {"brushed": brushed, "speckle": speckle, "uvramp": uvramp, "fine": fine}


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
    parser.add_argument(
        "--height-channel", action="store_true",
        help=(
            "追加 **height 通道**(G3 · 专用高度图;128 = 中性 = 零位移)。"
            "高度场**独立于 albedo 亮度** ⇒ 位移由高度图决定,不是亮度代理"
        ),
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

    # ★ **height 通道**(G3):独立高度场 ⇒ 每纹素一个字节(128 = 中性 = 零位移)。
    height_bytes = None
    if args.height_channel:
        field = height_field(args.width, args.height, args.seed)
        height_bytes = bytes(
            int(round(max(0.0, min(1.0, field[y][x])) * 255))
            for y in range(args.height)
            for x in range(args.width)
        )

    asset_id = args.id or f"asset://tex/detail_{args.kind}"
    # ★ 格式 `simspace-tex/1.0`:**二进制**(头 + 裸 RGB)——
    #   JSON 版一张 256×256 要 ~900 KB(纯数字与逗号),二进制只要 196 KB;
    #   加载也快一个量级(不用逐项解析 JSON)。
    # ★ **段序固定**:albedo | roughness | metallic | normal | height
    #   ⇒ 加 height 只在**末尾**追加 ⇒ 老贴图的字节布局不受影响(向后兼容)。
    channels = (
        ["albedo", "roughness"]
        + (["metallic"] if args.metallic else [])
        + ["normal"]
        + (["height"] if args.height_channel else [])
    )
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
                + (" · **带 height 通道**(专用高度图 · 128 = 零位移)" if args.height_channel else "")
                + " · 将来可替换为真实扫描(同格式 ⇒ 渲染器不动)"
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
    if height_bytes is not None:
        body.extend(height_bytes)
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
