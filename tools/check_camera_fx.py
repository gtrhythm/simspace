#!/usr/bin/env python3
"""★ **G6:相机效果(景深 / 运动模糊 / 光晕)的像素级判据** —— 机检 14f 用。

只用标准库(不装包、不联网)。四个子命令:

* ``focus-plane`` —— **景深的主判据**:
  对焦面(深度落在 `--focus ± --tol` 内的像素)**必须逐字节不变**;
  远离焦面(深度差 ≥ `--far` 倍)的像素**必须变**(焦外确实糊了)。
  ⇒ 这条同时守住"焦外变化"与"对焦面不变"。
* ``differs`` —— 两个帧体有多少比例的字节不同(运动模糊 / 光晕的"确实生效"判据)。
* ``mask-same`` —— 两个掩码是否**逐字节相同**(景深/运动模糊/光晕**只改 RGB**)。
* ``energy`` —— 两个帧体的**差异能量**(Σ|差|)—— 运动模糊的**连续性**判据用
  (快门越大 ⇒ 糊得越多 ⇒ 差异能量应当**单调增长**)。

用法示例::

    python3 tools/check_camera_fx.py focus-plane --base a.rgb --dof b.rgb \\
        --depth frame.depth --focus 4.75 --tol 0.005 --far 10 --min-focus-pixels 200
"""

import argparse
import struct
import sys

DEPTH_SCALE = 1.0e6
DEPTH_FAR = (1 << 63) - 1


def read_rgb(path):
    with open(path, "rb") as handle:
        return handle.read()


def read_depth(path, width, height):
    with open(path, "rb") as handle:
        raw = handle.read()
    if len(raw) != width * height * 8:
        raise SystemExit("深度缓冲长度不对:%d(期望 %d)" % (len(raw), width * height * 8))
    return struct.unpack("<%dq" % (width * height), raw)


def cmd_focus_plane(args):
    width, height = args.width, args.height
    base = read_rgb(args.base)
    dof = read_rgb(args.dof)
    if len(base) != width * height * 3 or len(dof) != width * height * 3:
        raise SystemExit("帧体长度不对")
    depth = read_depth(args.depth, width, height)
    focus_pixels = 0
    focus_changed = 0
    far_pixels = 0
    far_changed = 0
    for index in range(width * height):
        raw = depth[index]
        if raw == DEPTH_FAR:
            continue
        z = raw / DEPTH_SCALE
        if z <= 0.0:
            continue
        offset = index * 3
        same = base[offset:offset + 3] == dof[offset:offset + 3]
        delta = abs(z - args.focus)
        if delta <= args.tol:
            focus_pixels += 1
            if not same:
                focus_changed += 1
        elif delta >= args.far * max(args.tol, 1.0e-9):
            far_pixels += 1
            if not same:
                far_changed += 1
    focus_ratio = (focus_changed / focus_pixels) if focus_pixels else 1.0
    far_ratio = (far_changed / far_pixels) if far_pixels else 0.0
    print("  · 对焦面像素 %d(变 %d = %.4f%%)· 焦外像素 %d(变 %d = %.2f%%)"
          % (focus_pixels, focus_changed, 100.0 * focus_ratio,
             far_pixels, far_changed, 100.0 * far_ratio))
    if focus_pixels < args.min_focus_pixels:
        print("  ✗ 对焦面像素太少(%d < %d)⇒ 判据没有牙齿"
              % (focus_pixels, args.min_focus_pixels))
        return 1
    if focus_ratio > args.max_focus_changed:
        print("  ✗ 对焦面被改了(%.4f%% > %.4f%%)⇒ 景深把焦点也糊了"
              % (100.0 * focus_ratio, 100.0 * args.max_focus_changed))
        return 1
    if far_pixels < args.min_focus_pixels:
        print("  ✗ 焦外像素太少(%d)⇒ 判据没有牙齿" % far_pixels)
        return 1
    if far_ratio < args.min_far_changed:
        print("  ✗ 焦外几乎没有变化(%.2f%% < %.2f%%)⇒ 景深没生效"
              % (100.0 * far_ratio, 100.0 * args.min_far_changed))
        return 1
    print("  ✓ 对焦面逐字节不变 · 焦外确实变了")
    return 0


def cmd_differs(args):
    a = read_rgb(args.a)
    b = read_rgb(args.b)
    if len(a) != len(b):
        print("  ✗ 长度不同:%d vs %d" % (len(a), len(b)))
        return 1
    diff = sum(1 for x, y in zip(a, b) if x != y)
    ratio = diff / max(1, len(a))
    print("  · 不同字节 %d/%d(%.3f%%)" % (diff, len(a), 100.0 * ratio))
    if args.max_ratio is not None and ratio > args.max_ratio:
        print("  ✗ 变化太多(%.3f%% > %.3f%%)⇒ 动的不该只是镜头效果" % (100.0 * ratio, 100.0 * args.max_ratio))
        return 1
    if args.min_ratio is not None and ratio < args.min_ratio:
        print("  ✗ 变化太少(%.3f%% < %.3f%%)⇒ 旋钮没生效" % (100.0 * ratio, 100.0 * args.min_ratio))
        return 1
    print("  ✓ 变化比例在预期区间内")
    return 0


def cmd_mask_same(args):
    with open(args.a, "rb") as handle:
        a = handle.read()
    with open(args.b, "rb") as handle:
        b = handle.read()
    if a != b:
        diff = sum(1 for x, y in zip(a, b) if x != y)
        print("  ✗ 掩码不同(%d/%d 字节)⇒ 镜头效果改了掩码 ⇒ 反查链破了" % (diff, len(a)))
        return 1
    print("  ✓ 掩码逐字节相同(只改 RGB)")
    return 0


def cmd_energy(args):
    a = read_rgb(args.a)
    b = read_rgb(args.b)
    if len(a) != len(b):
        print("  ✗ 长度不同:%d vs %d" % (len(a), len(b)))
        return 1
    energy = sum(abs(x - y) for x, y in zip(a, b))
    changed = sum(1 for x, y in zip(a, b) if x != y)
    print("%d %d" % (energy, changed))
    return 0


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    focus = sub.add_parser("focus-plane")
    focus.add_argument("--base", required=True)
    focus.add_argument("--dof", required=True)
    focus.add_argument("--depth", required=True)
    focus.add_argument("--focus", type=float, required=True)
    focus.add_argument("--tol", type=float, default=0.005)
    focus.add_argument("--far", type=float, default=10.0)
    focus.add_argument("--width", type=int, default=320)
    focus.add_argument("--height", type=int, default=240)
    focus.add_argument("--min-focus-pixels", type=int, default=200)
    focus.add_argument("--max-focus-changed", type=float, default=0.0)
    focus.add_argument("--min-far-changed", type=float, default=0.2)
    focus.set_defaults(func=cmd_focus_plane)

    differs = sub.add_parser("differs")
    differs.add_argument("--a", required=True)
    differs.add_argument("--b", required=True)
    differs.add_argument("--min-ratio", type=float, default=None)
    differs.add_argument("--max-ratio", type=float, default=None)
    differs.set_defaults(func=cmd_differs)

    mask = sub.add_parser("mask-same")
    mask.add_argument("--a", required=True)
    mask.add_argument("--b", required=True)
    mask.set_defaults(func=cmd_mask_same)

    energy = sub.add_parser("energy")
    energy.add_argument("--a", required=True)
    energy.add_argument("--b", required=True)
    energy.set_defaults(func=cmd_energy)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
