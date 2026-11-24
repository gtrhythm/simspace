#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成**环境贴图资产**(`simspace-env/1.0`)—— 程序化天空(长线 I4 的入口)。

★ 为什么自己生成:环境光是**画面观感**的最大杠杆之一(金属件靠它才"像金属"),
  而真实 HDRI 要下载(许可/体积/可复现)⇒ 先立**程序化环境**这一档:
  它**可复现、零许可、体积极小**,而且能当"换天光不换资产"的入口。

★ 格式:`simspace-env/1.0`
  - `width` / `height`:等距柱状网格;**第 0 行 = 天顶(+z)**,最后一行 = 天底(−z)
  - `data`:行优先的 `[r,g,b]`(线性,0…1)
  - `provenance`:来路与许可(与材质 DSL / 资产清单同一套口径)

★ 诚实边界:这是**极简**的天空模型(天顶↔地平渐变 + 太阳圆盘 + 地面反照),
  **不是** Preetham/Hosek 那种物理天空 ⇒ 够用来做"金属有环境反射",不够做照片级。

用法:
    python3 tools/gen_env_map.py --out apps/laser-engraver/assets/env/sky_studio_01.env.json \
        --width 64 --height 32 --sun-elev 35 --sun-azim 120
"""

import argparse
import json
import math
import os


def sky_color(direction, sun_elev_deg: float, sun_azim_deg: float, ground: float) -> tuple:
    """方向 → 线性颜色。"""
    x, y, z = direction
    up = max(0.0, z)
    # 天顶↔地平:冷蓝 → 淡暖
    zenith = (0.22, 0.34, 0.58)
    horizon = (0.62, 0.66, 0.72)
    t = up ** 0.55
    color = [
        horizon[i] * (1.0 - t) + zenith[i] * t for i in range(3)
    ]
    # 地面(下半球):暗一些,带一点暖
    if z < 0.0:
        k = min(1.0, (-z) ** 0.6)
        for i in range(3):
            color[i] = color[i] * (1.0 - k) + ground * k
    # 太阳:一个圆盘 + 大范围的辉光
    elev = math.radians(sun_elev_deg)
    azim = math.radians(sun_azim_deg)
    sun = (
        math.cos(elev) * math.cos(azim),
        math.cos(elev) * math.sin(azim),
        math.sin(elev),
    )
    dot = x * sun[0] + y * sun[1] + z * sun[2]
    if dot > 0.0:
        disc = 40.0 if dot > 0.9995 else 0.0
        glow = 1.6 * (dot ** 220.0) + 0.35 * (dot ** 12.0)
        for i in range(3):
            color[i] += disc + glow
    return tuple(min(1.0, max(0.0, c)) for c in color)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成环境贴图资产")
    parser.add_argument("--out", required=True, help="输出文件")
    parser.add_argument("--width", type=int, default=64, help="网格宽")
    parser.add_argument("--height", type=int, default=32, help="网格高")
    parser.add_argument("--sun-elev", type=float, default=35.0, help="太阳仰角(度)")
    parser.add_argument("--sun-azim", type=float, default=120.0, help="太阳方位角(度)")
    parser.add_argument("--ground", type=float, default=0.08, help="地面反照")
    parser.add_argument("--id", default="asset://env/sky_procedural_01", help="资产 id")
    parser.add_argument("--created", default="2026-11-21", help="出处里的创建日期")
    args = parser.parse_args()

    data = []
    for row in range(args.height):
        # v = (π/2 − 极角)/π ⇒ 行 0 = 天顶
        v = (row + 0.5) / args.height
        polar = (1.0 - v) * math.pi  # 0 = 天顶
        sin_p = math.sin(polar)
        cos_p = math.cos(polar)
        for col in range(args.width):
            u = (col + 0.5) / args.width
            azimuth = (u - 0.5) * 2.0 * math.pi
            direction = (sin_p * math.cos(azimuth), sin_p * math.sin(azimuth), cos_p)
            r, g, b = sky_color(direction, args.sun_elev, args.sun_azim, args.ground)
            data.append([round(r, 4), round(g, 4), round(b, 4)])

    asset = {
        "format": "simspace-env/1.0",
        "id": args.id,
        "width": args.width,
        "height": args.height,
        "layout": "equirectangular,row-major,row0=zenith(+z)",
        "data": data,
        "provenance": {
            "kind": "procedural",
            "source": {"id": "envgen", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": args.created,
            "note": (
                f"程序化天空:{args.width}×{args.height} · 太阳 仰角 {args.sun_elev}° / 方位 {args.sun_azim}°"
                " · 极简模型(不是 Preetham/Hosek 物理天空)⇒ 够做'金属有环境反射',不够照片级"
            ),
        },
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(asset, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    print(
        f"写了 {args.out}:{args.width}×{args.height} = {len(data)} 个采样点"
        f"(太阳 {args.sun_elev}°/{args.sun_azim}°)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
