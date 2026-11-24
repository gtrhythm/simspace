#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一串帧(裸 RGB8)打包成 **GIF89a 动画** —— 零依赖、确定性。

★ 为什么自己写:内核与工具链都要**零第三方依赖**(ADR-0040 的口径),
  而 GIF 是"演示轨"的交付物 ⇒ 自己写一个几百行的编码器比引一个包更符合本仓库的纪律。
  (PNG 不行:它要 zlib 解压;GIF 只要 LZW ⇒ 自己写得起。)

★ 特点:
  · **固定调色板**(6×6×6 立方 + 40 级灰)⇒ 确定性 ⇒ 同样输入逐字节相同;
  · **无抖动**(宁可 banding 也不要不可复现的噪声);
  · 支持**循环**(Netscape 扩展)与**帧延时**。

用法:
    python3 tools/make_gif.py --out out.gif --frame a.rgb --frame b.rgb [--delay 12] [--loop 0]
"""

import argparse
import os
import struct


def build_palette():
    """固定调色板:6×6×6 立方(216) + 40 级灰 ⇒ 256 色。"""
    palette = []
    for r in range(6):
        for g in range(6):
            for b in range(6):
                palette.append(
                    (int(r * 255 / 5), int(g * 255 / 5), int(b * 255 / 5))
                )
    for level in range(40):
        value = int(level * 255 / 39)
        palette.append((value, value, value))
    return palette


def quantize(data, width, height):
    """RGB8 ⇒ 调色板索引(最近立方格)。"""
    out = bytearray(width * height)
    for index in range(width * height):
        r = data[index * 3]
        g = data[index * 3 + 1]
        b = data[index * 3 + 2]
        ri = min(5, (r * 5 + 127) // 255)
        gi = min(5, (g * 5 + 127) // 255)
        bi = min(5, (b * 5 + 127) // 255)
        out[index] = ri * 36 + gi * 6 + bi
    return bytes(out)


def lzw_encode(indices, min_code_size):
    """GIF 变体的 LZW 编码 ⇒ 字节流(不含子块分帧)。"""
    clear_code = 1 << min_code_size
    end_code = clear_code + 1
    code_size = min_code_size + 1
    next_code = end_code + 1
    dictionary = {}
    output_bits = []

    def emit(code, size):
        # ★ **低位在前**(GIF 的 LZW 就是低位先)⇒ 写反了 ⇒ 解码器读出来是乱的。
        #   (实测:高位在前 ⇒ 解出来的第一码就是错的 ⇒ 文件"能打开但数据流坏了"。)
        for shift in range(size):
            output_bits.append((code >> shift) & 1)

    emit(clear_code, code_size)
    prefix = None
    for symbol in indices:
        if prefix is None:
            prefix = symbol
            continue
        key = (prefix, symbol)
        if key in dictionary:
            prefix = dictionary[key]
            continue
        emit(prefix, code_size)
        dictionary[key] = next_code
        next_code += 1
        # ★ 码宽增加的时机:**与经典 GIF 编码器一致** ⇒ `next_code > (1 << code_size)`。
        #   (实测:写成 `>=` ⇒ 解码器错位 ⇒ 文件损坏 ⇒ 这就是"差一位"的后果。)
        if next_code > (1 << code_size) and code_size < 12:
            code_size += 1
        elif next_code >= 4096:
            emit(clear_code, code_size)
            dictionary = {}
            next_code = end_code + 1
            code_size = min_code_size + 1
        prefix = symbol
    if prefix is not None:
        emit(prefix, code_size)
    emit(end_code, code_size)

    # 位 ⇒ 字节(小端)。
    out = bytearray()
    accumulator = 0
    bits = 0
    for bit in output_bits:
        accumulator |= bit << bits
        bits += 1
        if bits == 8:
            out.append(accumulator & 0xFF)
            accumulator = 0
            bits = 0
    if bits:
        out.append(accumulator & 0xFF)
    return bytes(out)


def sub_blocks(data):
    """切成 ≤255 字节的子块 + 结束块。"""
    out = bytearray()
    offset = 0
    while offset < len(data):
        chunk = data[offset:offset + 255]
        out.append(len(chunk))
        out.extend(chunk)
        offset += 255
    out.append(0)
    return bytes(out)


def write_gif(path, frames, width, height, delay_cs, loop):
    """写 GIF89a。frames = [索引字节串, …]"""
    palette = build_palette()
    out = bytearray()
    out.extend(b"GIF89a")
    # 逻辑屏幕描述符:有全局调色板(256 色 ⇒ size 字段 = 7)。
    out.extend(struct.pack("<HH", width, height))
    out.append(0xF7)   # 全局调色表 + 颜色分辨率 8 位 + 调色板 256 色
    out.append(0)      # 背景色索引
    out.append(0)      # 像素宽高比
    for entry in palette:
        out.extend(bytes(entry))
    # Netscape 循环扩展
    out.extend(bytes([0x21, 0xFF, 0x0B]) + b"NETSCAPE2.0" + bytes([0x03, 0x01]))
    out.extend(struct.pack("<H", loop))
    out.append(0)
    for indices in frames:
        # 图形控制扩展:延时 +  disposal=1(不留残影)
        out.extend(bytes([0x21, 0xF9, 0x04, 0x04]))
        out.extend(struct.pack("<H", delay_cs))
        out.append(0)   # 透明色索引(不用)
        out.append(0)   # 结束
        # 图像描述符
        out.extend(bytes([0x2C]))
        out.extend(struct.pack("<HHHH", 0, 0, width, height))
        out.append(0)   # 无局部调色板 / 非交错
        out.append(8)   # 最小码长
        out.extend(sub_blocks(lzw_encode(indices, 8)))
    out.append(0x3B)   # 结束符
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(bytes(out))
    return len(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="把裸 RGB8 帧打包成 GIF89a")
    parser.add_argument("--out", required=True, help="输出 .gif")
    parser.add_argument("--frame", action="append", required=True, help="一帧裸 RGB8(可多次)")
    parser.add_argument("--width", type=int, required=True)
    parser.add_argument("--height", type=int, required=True)
    parser.add_argument("--delay", type=int, default=12, help="帧延时(1/100 秒)")
    parser.add_argument("--loop", type=int, default=0, help="循环次数(0 = 无限)")
    args = parser.parse_args()

    frames = []
    for path in args.frame:
        with open(path, "rb") as fh:
            data = fh.read()
        expected = args.width * args.height * 3
        if len(data) != expected:
            raise SystemExit(
                f"❌ {path}:{len(data)} 字节 ≠ {expected}(宽 {args.width} × 高 {args.height} × 3)"
            )
        frames.append(quantize(data, args.width, args.height))
    size = write_gif(args.out, frames, args.width, args.height, args.delay, args.loop)
    print(f"写了 {args.out}:{len(frames)} 帧 · {args.width}×{args.height} · {size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
