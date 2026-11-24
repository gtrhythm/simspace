#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""比较两张帧体的**取景包围盒**(画面里非背景像素的最小外接矩形)。

★ 用途:验证"超采样(SSAA)不改变视场" —— 若 FOV 被放大,物体会缩成一半。
★ **只用标准库**(裸 RGB24 帧体直接按字节读)⇒ 不依赖 Pillow ⇒ 任何环境都能跑。
★ 只读;不联网。

用法:
    python3 tools/bbox_check.py <帧体A> <帧体B> [容差像素]
退出码:0 取景一致 · 1 不一致 · 2 用法错
"""

import sys

WIDTH, HEIGHT = 1600, 1200


def read_rgb(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def bbox(data: bytes, width: int = WIDTH, height: int = HEIGHT) -> tuple[int, int, int, int]:
    """非背景像素(白底)的最小外接矩形。"""
    min_x, min_y, max_x, max_y = 10**9, 10**9, -1, -1
    stride = 2  # 采样步长(够用 ⇒ 快)
    for y in range(0, height, stride):
        row = y * width * 3
        for x in range(0, width, stride):
            offset = row + x * 3
            if offset + 3 > len(data):
                break
            r, g, b = data[offset], data[offset + 1], data[offset + 2]
            if not (r > 245 and g > 245 and b > 245):
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
    return min_x, min_y, max_x, max_y


def main() -> int:
    if len(sys.argv) < 3:
        print("用法:bbox_check.py <帧体A> <帧体B> [容差]", file=sys.stderr)
        return 2
    tolerance = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    a = bbox(read_rgb(sys.argv[1]))
    b = bbox(read_rgb(sys.argv[2]))
    if all(abs(x - y) <= tolerance for x, y in zip(a, b)):
        print(f"    取景一致:A={a} B={b}(容差 {tolerance}px)")
        return 0
    print(f"    取景不一致:A={a} B={b}(容差 {tolerance}px)")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
