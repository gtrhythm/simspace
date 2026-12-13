#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**raw RGB ⇒ PNG** —— 把渲染器的原始帧变成能直接看的图。

★ **为什么自己写**：渲染器(`cprime_raster`)输出的是**原始 RGB 字节流**（不是 PNG），
  而仓里只有 GIF 写出器(`make_gif.py`，LZW)⇒ **PNG 要 zlib 解压 ⇒ 当时被绕开了**。
  ★ 但 zlib 是 **Python 标准库** ⇒ 写 PNG 只需要 zlib + crc32 ⇒ ⇒ 不引任何新依赖。

★ **口径**：raw 是**逐像素 3 字节 RGB**（行优先、无对齐）⇒ PNG 的 IHDR 填 8bit/truecolor。

用法: python3 tools/package/raw_to_png.py --raw <frame.rgb> --out <frame.png> [--width W] [--height H]
"""
import argparse
import struct
import sys
import zlib


def png_bytes(width, height, rgb):
    """RGB 字节流 ⇒ PNG 文件字节。"""
    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)  # filter type 0 (None)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        return out + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    args = ap.parse_args()
    with open(args.raw, "rb") as f:
        rgb = f.read()
    need = args.width * args.height * 3
    if len(rgb) < need:
        print("✗ raw 太短:%d < %d 字节" % (len(rgb), need))
        return 1
    with open(args.out, "wb") as f:
        f.write(png_bytes(args.width, args.height, rgb[:need]))
    print("  ✓ %s (%dx%d)" % (args.out, args.width, args.height))
    return 0


if __name__ == "__main__":
    sys.exit(main())
