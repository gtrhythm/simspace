#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把多个"帧目录"拼成一段合成视频(多角度相机 + 更长时间)。

★ **输入**:若干帧目录,每个目录里是 `frame_00000.rgb` / `frame_00001.rgb` …
  —— **裸 RGB24,每帧 `宽 × 高 × 3` 字节,没有文件头**。
  目录里也可能有 `raw/` 子目录(`cprime_raster` 的产物就是这么放的)⇒ 两种都认。
  源帧的**宽高**从 `<目录>/manifest.json` 的 `frames[0].width/height` 读;
  读不到就用 `--src-size WxH` 显式指定 ⇒ 读不到又没指定 ⇒ **明确报错**(不猜)。

★ **拼装约定**(写在这里,也写在 `scripts/README.md`):
  · `--grid RxC`:`R` 行 `C` 列;格子数 = `R × C`;
  · **格子尺寸**:缺省 = **第一个目录**的帧尺寸;`--cell WxH` 可改;
    **每格各自按自己的宽高缩放**到格子尺寸(最近邻,纯 Python 实现);
  · **分隔栏**:`--gap N`(缺省 4 像素),颜色深灰 `0x30`;
    **宽度必须精确 N 像素** —— 行字节数 = `格子宽 × 3 × C + 间隔 × 3 × (C − 1)`;
    整帧字节数 = `行字节数 × R + 间隔 × 3 × 整帧宽 × (R − 1)`;
  · **格子不够时的填法**:目录数少于格子数 ⇒ 默认**重复第 0 个目录**;
    `--fill black` 改成**填纯黑**;
  · **帧不够时的填法**:某个目录的帧不足 ⇒ 该格填**纯黑**(并在 README 说明);
    `--repeat` 则把该目录的帧**循环重复**用(而不是提前结束);
  · **标签**:`--label "A,B,C"`(可多个、可逗号分隔)⇒ 按**格子顺序**贴;
    用自带的 **5×7 点阵**画字(不依赖任何字体库)⇒ 白字蓝底,贴在格子**左上角**。

★ **只用 Python 标准库** + 调用系统的 `ffmpeg` / `ffprobe` ⇒ 不联网、不装包。
★ **内存友好**:逐帧读源 rgb → 拼好 → 写进 ffmpeg 的 stdin 管道 ⇒ **不落中间大文件**,
  也不把整段视频读进内存(一次只在内存里放一帧 + 各格的缩放结果)。

用法:
    python3 scripts/make_video.py --dirs DIR_A DIR_B --grid 1x2 --out out.mp4
    python3 scripts/make_video.py --dir A --dir B --grid 2x1 --cell 640x480 --gap 4 \\
        --label "左,右" --fps 20 --out out.mp4 --verify
"""

import argparse
import os
import shutil
import subprocess
import sys

# ── 颜色与默认参数 ────────────────────────────────────────────────────────────
GAP_COLOR = (0x30, 0x30, 0x30)      # 分隔栏:深灰
BLACK = (0x00, 0x00, 0x00)          # 空格子 / 缺帧格子:纯黑
LABEL_BG = (0x00, 0x00, 0xC0)       # 标签底:蓝
LABEL_FG = (0xFF, 0xFF, 0xFF)       # 标签字:白

DEFAULT_GAP = 4
DEFAULT_FPS = 20


# ── 5×7 点阵字体(自画,不依赖字体库)────────────────────────────────────────
# 每个字形是 7 行 × 5 列的 '#' / '.' 串;只做大写字母、数字与少量符号。
# 未知字符一律画成 '?'。
FONT = {
    " ": [".....", ".....", ".....", ".....", ".....", ".....", "....."],
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "J": ["....#", "....#", "....#", "....#", "#...#", "#...#", ".###."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "#####"],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    ":": [".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."],
    "/": ["....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    "(": ["...#.", "..#..", ".#...", ".#...", ".#...", "..#..", "...#."],
    ")": [".#...", "..#..", "...#.", "...#.", "...#.", "..#..", ".#..."],
    "[": ["..###", "..#..", "..#..", "..#..", "..#..", "..#..", "..###"],
    "]": ["###..", "..#..", "..#..", "..#..", "..#..", "..#..", "###.."],
    "?": [".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    "*": [".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."],
    "#": [".#.#.", ".#.#.", "#####", ".#.#.", "#####", ".#.#.", ".#.#."],
    ",": [".....", ".....", ".....", ".....", ".##..", ".##..", ".#..."],
    "=": [".....", ".....", "#####", ".....", "#####", ".....", "....."],
    "%": ["##..#", "##.#.", "..#..", ".#...", "#..##", "...##", "....."],
}

GLYPH_W = 5
GLYPH_H = 7


def draw_label(cell, cell_w, cell_h, text):
    """在格子左上角画一个标签块(白字蓝底)。

    ★ 不依赖字体库:用自带的 5×7 点阵逐像素画。
    ★ 底色**不透明**(整块填满蓝)⇒ 视频里一眼能看出这是标签。
    ★ 画不下就**裁剪**(不许画到格子外面去)。
    """
    if not text:
        return
    chars = [c if c in FONT else "?" for c in text.upper()]
    # 标签块尺寸:每个字符 5 宽 + 1 间隔,左右各留 1 像素边,上下各留 1 像素。
    block_w = 1 + len(chars) * (GLYPH_W + 1) - 1 + 1
    block_h = GLYPH_H + 2
    if block_w <= 0 or block_h <= 0:
        return
    # 先铺底色(不透明)。
    for y in range(min(block_h, cell_h)):
        row_start = y * cell_w * 3
        for x in range(min(block_w, cell_w)):
            at = row_start + x * 3
            cell[at:at + 3] = bytes(LABEL_BG)
    # 再画字。
    for index, ch in enumerate(chars):
        glyph = FONT[ch]
        gx = 1 + index * (GLYPH_W + 1)
        for gy in range(GLYPH_H):
            line = glyph[gy]
            for gxi in range(GLYPH_W):
                if line[gxi] != "#":
                    continue
                x = gx + gxi
                y = 1 + gy
                if x >= cell_w or y >= cell_h:
                    continue
                at = (y * cell_w + x) * 3
                cell[at:at + 3] = bytes(LABEL_FG)


# ── 源帧目录 ─────────────────────────────────────────────────────────────────

class FrameSource:
    """一个帧目录:知道自己的帧宽高、帧文件在哪、有多少帧。"""

    def __init__(self, path, size=None):
        self.path = os.path.abspath(path)
        if not os.path.isdir(self.path):
            raise SystemExit("✗ 帧目录不存在:%s" % self.path)
        # 帧文件可能直接放在目录里,也可能放在 raw/ 子目录里。
        if os.path.isdir(os.path.join(self.path, "raw")):
            self.frame_dir = os.path.join(self.path, "raw")
        else:
            self.frame_dir = self.path
        # 每帧的尺寸(有些序列会逐帧改分辨率,例如拉近)⇒ 逐帧记下来。
        self.frame_sizes = self._frame_sizes_from_manifest()
        if size is None:
            size = self._size_from_manifest()
        if size is None:
            raise SystemExit(
                "✗ 读不出 %s 的帧尺寸:既没有 manifest.json,也没给 --src-size WxH" % self.path
            )
        self.width, self.height = size
        self.frame_bytes = self.width * self.height * 3
        self._check_first_frame()

    def _frame_sizes_from_manifest(self):
        """逐帧的宽高(从 manifest 的 `frames[]` 读);读不到 ⇒ 空(退回目录级尺寸)。"""
        manifest = os.path.join(self.path, "manifest.json")
        if not os.path.isfile(manifest):
            return {}
        try:
            import json
            with open(manifest, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            return {}
        frames = data.get("frames")
        if not isinstance(frames, list):
            return {}
        out = {}
        for index, frame in enumerate(frames):
            if not isinstance(frame, dict):
                continue
            w = frame.get("width")
            h = frame.get("height")
            if w and h:
                out[index] = (int(w), int(h))
        return out

    def frame_size(self, index):
        """某一帧的宽高(优先用 manifest 的逐帧记录)。"""
        return self.frame_sizes.get(index, (self.width, self.height))

    def _size_from_manifest(self):
        """从 manifest.json 读帧宽高(产物里自带 ⇒ 不用猜)。"""
        manifest = os.path.join(self.path, "manifest.json")
        if not os.path.isfile(manifest):
            return None
        try:
            import json
            with open(manifest, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception as err:  # 读不出来就当"没有 manifest"
            sys.stderr.write("⚠ 读 %s 失败(%s)⇒ 改用 --src-size\n" % (manifest, err))
            return None
        frames = data.get("frames")
        if isinstance(frames, list) and frames:
            first = frames[0]
            w = first.get("width")
            h = first.get("height")
            if w and h:
                return int(w), int(h)
        camera = data.get("camera")
        if isinstance(camera, dict):
            w = camera.get("resolution_x_px")
            h = camera.get("resolution_y_px")
            if w and h:
                return int(w), int(h)
        return None

    def _check_first_frame(self):
        name = self.frame_name(0)
        if not os.path.isfile(name):
            raise SystemExit("✗ %s 里没有第 0 帧(期望 %s)" % (self.path, name))
        size = os.path.getsize(name)
        if size != self.frame_bytes:
            raise SystemExit(
                "✗ %s 的第 0 帧大小 %d 字节,与宽高算出的 %d 字节(= %d × %d × 3)不符"
                % (name, size, self.frame_bytes, self.width, self.height)
            )

    def frame_name(self, index):
        return os.path.join(self.frame_dir, "frame_%05d.rgb" % index)

    def frame_count(self):
        """有多少帧(按文件数数)。"""
        try:
            names = os.listdir(self.frame_dir)
        except OSError:
            return 0
        return sum(
            1
            for name in names
            if name.startswith("frame_") and name.endswith(".rgb")
        )

    def read_frame(self, index):
        """读一帧 ⇒ 返回 (字节, 宽, 高);读不到 ⇒ 返回 None(调用方填黑)。

        ★ 宽高**逐帧**取(有的序列会逐帧改分辨率)⇒ 缩放用**这一帧自己的**宽高。
        """
        path = self.frame_name(index)
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as fh:
            data = fh.read()
        width, height = self.frame_size(index)
        expect = width * height * 3
        if len(data) != expect:
            raise SystemExit(
                "✗ %s 大小 %d 字节,与宽高算出的 %d 字节(= %d × %d × 3)不符"
                % (path, len(data), expect, width, height)
            )
        return data, width, height


def scale_frame(data, src_w, src_h, dst_w, dst_h):
    """最近邻缩放(纯 Python):把一帧缩到 dst_w × dst_h。

    ★ 逐行做(每次只在内存里放一行)⇒ 内存友好。
    ★ 快路径:源与目标同尺寸 ⇒ 直接按行切,不做任何计算。
    """
    if src_w == dst_w and src_h == dst_h:
        row_bytes = src_w * 3
        return b"".join(data[y * row_bytes:(y + 1) * row_bytes] for y in range(dst_h))
    # 目标列 → 源列的映射(算一次,逐行复用)。
    xmap = [(x * src_w) // dst_w for x in range(dst_w)]
    out = bytearray()
    for y in range(dst_h):
        sy = (y * src_h) // dst_h
        src_row = data[sy * src_w * 3:(sy + 1) * src_w * 3]
        pieces = []
        for sx in xmap:
            pieces.append(src_row[sx * 3:sx * 3 + 3])
        out += b"".join(pieces)
    return bytes(out)


# ── 拼装 ─────────────────────────────────────────────────────────────────────

def compose_frame(cells, rows, cols, gap, cell_w, cell_h):
    """把各格拼成一帧。

    ★ **行字节数** = `格子宽 × 3 × C + 间隔 × 3 × (C − 1)`(精确,不含任何猜测);
    ★ 格间是**竖栏**(间隔 × 3 字节),行间是**横栏**(整帧宽 × 间隔 × 3 字节)。
    ★ 注意:`rows` / `cols` 是**格子数**,不是像素 —— 像素宽高在函数里现算。
    """
    gap_col = bytes(GAP_COLOR) * gap
    grid_w = cols * cell_w + (cols - 1) * gap
    frame_row_bytes = grid_w * 3
    out = bytearray()
    for gy in range(rows):
        if gy > 0:
            # 行间的横栏:**间隔**行 × 整帧宽 像素。
            #   字节数 = 3 × 整帧宽 × 间隔(不是 3 × 行字节数 × 间隔 —— 那是多算 3 倍)。
            out += bytes(GAP_COLOR) * (grid_w * gap)
        # ★ **逐像素行**地拼:一行 = 各格的同一行 + 格间的竖栏。
        #   (顺序必须是"行 → 格",不是"格 → 行" —— 否则整帧的行会错位,
        #    这正是之前踩过的坑:把每行的字节数当成了宽度。)
        for y in range(cell_h):
            for gx in range(cols):
                # ★ **要按行取格子**:`cells` 是**行优先**摊平的(第 gy 行第 gx 格
                #   = cells[gy * cols + gx])⇒ 漏了这个索引,每一行都会画**第 0 行**的格子
                #   (症状:拼出来的片子上下两行一模一样)。
                cell = cells[gy * cols + gx]
                row_bytes = cell_w * 3
                start = y * row_bytes
                out += cell[start:start + row_bytes]
                if gx < cols - 1:
                    out += gap_col
    return bytes(out)


def parse_grid(text):
    """`RxC` ⇒ (行数, 列数)。"""
    parts = text.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise SystemExit("✗ --grid 要写成 RxC(例如 2x3),得到 %r" % text)
    try:
        rows, cols = int(parts[0]), int(parts[1])
    except ValueError:
        raise SystemExit("✗ --grid 要写成 RxC(例如 2x3),得到 %r" % text)
    if rows <= 0 or cols <= 0:
        raise SystemExit("✗ --grid 的行数与列数都要 ≥ 1")
    return rows, cols


def parse_size(text):
    """`WxH` ⇒ (宽, 高)。"""
    parts = text.lower().replace("×", "x").split("x")
    if len(parts) != 2:
        raise SystemExit("✗ 尺寸要写成 WxH(例如 640x480),得到 %r" % text)
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        raise SystemExit("✗ 尺寸要写成 WxH(例如 640x480),得到 %r" % text)


def have_tool(name):
    return shutil.which(name) is not None


# ── 主流程 ───────────────────────────────────────────────────────────────────

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="把多个帧目录拼成一段合成视频(多角度 + 更长时间)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--dir", action="append", default=[], help="帧目录(可重复给)")
    parser.add_argument("--dirs", nargs="+", default=[], help="帧目录(一次给多个)")
    parser.add_argument("--grid", required=True, help="网格 RxC(例如 2x3)")
    parser.add_argument("--out", required=True, help="输出 mp4")
    parser.add_argument("--cell", default=None, help="格子尺寸 WxH(缺省 = 第一个目录的帧尺寸)")
    parser.add_argument("--src-size", default=None, help="所有源目录的帧尺寸 WxH(读不到 manifest 时用)")
    parser.add_argument("--gap", type=int, default=DEFAULT_GAP, help="分隔栏宽度(像素,缺省 %d)" % DEFAULT_GAP)
    parser.add_argument("--label", action="append", default=[], help="标签(可重复;逗号分隔;按格子顺序贴)")
    parser.add_argument("--fps", type=int, default=DEFAULT_FPS, help="帧率(缺省 %d)" % DEFAULT_FPS)
    parser.add_argument("--start", type=int, default=0, help="从源目录的第 N 帧开始(缺省 0)")
    parser.add_argument("--count", type=int, default=None, help="取多少帧(缺省 = 第一个目录的帧数)")
    parser.add_argument("--repeat", action="store_true", help="源帧不够 --count 时循环重复(默认提前结束)")
    parser.add_argument("--fill", choices=["first", "black"], default="first",
                        help="目录数少于格子数时的填法:first = 重复第 0 个(缺省),black = 填纯黑")
    parser.add_argument("--verify", action="store_true", help="跑完用 ffprobe 打印视频参数")
    args = parser.parse_args(argv)

    dirs = list(args.dirs) + list(args.dir)
    if not dirs:
        raise SystemExit("✗ 至少给一个帧目录(--dirs 或 --dir)")
    if not have_tool("ffmpeg"):
        raise SystemExit("✗ 找不到 ffmpeg(本脚本只调用系统 ffmpeg,不装包)")

    rows, cols = parse_grid(args.grid)
    cell_count = rows * cols
    src_size = parse_size(args.src_size) if args.src_size else None

    # ── 源目录 ──
    sources = [FrameSource(path, src_size) for path in dirs]
    # 格子用哪些目录:不够就按 --fill 补。
    cell_sources = []
    for index in range(cell_count):
        if index < len(sources):
            cell_sources.append(sources[index])
        elif args.fill == "black":
            cell_sources.append(None)
        else:
            cell_sources.append(sources[0])

    # ── 尺寸与算术(全部精确,不猜)──
    if args.cell:
        cell_w, cell_h = parse_size(args.cell)
    else:
        cell_w, cell_h = sources[0].width, sources[0].height
    if cell_w <= 0 or cell_h <= 0:
        raise SystemExit("✗ 格子尺寸必须为正")
    grid_w = cols * cell_w + (cols - 1) * args.gap
    grid_h = rows * cell_h + (rows - 1) * args.gap
    row_bytes = grid_w * 3
    frame_bytes = row_bytes * grid_h
    # 标签按格子顺序;不够就循环用最后一条。
    labels = []
    for chunk in args.label:
        labels.extend([item.strip() for item in chunk.split(",") if item.strip()])
    cell_labels = []
    for index in range(cell_count):
        if not labels:
            cell_labels.append("")
        elif index < len(labels):
            cell_labels.append(labels[index])
        else:
            cell_labels.append(labels[-1])

    # ── 帧数 ──
    first_count = sources[0].frame_count()
    total = args.count if args.count is not None else max(0, first_count - args.start)
    if total <= 0:
        raise SystemExit("✗ 要取的帧数 ≤ 0(源目录只有 %d 帧,start=%d)" % (first_count, args.start))

    print("格子 %dx%d(行 x 列)· 格子尺寸 %dx%d · 分隔栏 %d 像素(%02x%02x%02x)"
          % (rows, cols, cell_w, cell_h, args.gap, GAP_COLOR[0], GAP_COLOR[1], GAP_COLOR[2]))
    print("整帧 %dx%d · 行字节 %d · 整帧字节 %d · 帧数 %d · 帧率 %d"
          % (grid_w, grid_h, row_bytes, frame_bytes, total, args.fps))
    print("算术自检:%d × %d + %d × (%d − 1) = %d 像素宽;%d × %d + %d × (%d − 1) = %d 像素高"
          % (cols, cell_w, args.gap, cols, grid_w, rows, cell_h, args.gap, rows, grid_h))

    # ── 开 ffmpeg(管道喂帧,不落中间文件)──
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", "%dx%d" % (grid_w, grid_h),
        "-framerate", str(args.fps),
        "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
        args.out,
    ]
    print("ffmpeg:%s" % " ".join(cmd))
    try:
        process = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    except FileNotFoundError:
        raise SystemExit("✗ 起不来 ffmpeg(刚才 which 说是有的 ⇒ 路径有问题)")

    gap_col = bytes(GAP_COLOR) * args.gap
    written = 0
    try:
        for frame_index in range(total):
            # 各格取源帧(缺帧 ⇒ 纯黑;--repeat ⇒ 循环取)。
            cells = []
            for cell_index in range(cell_count):
                source = cell_sources[cell_index]
                if source is None:
                    cells.append(bytearray(cell_w * cell_h * 3))
                    continue
                index = args.start + frame_index
                available = source.frame_count()
                if available <= 0:
                    cells.append(bytearray(cell_w * cell_h * 3))
                    continue
                if index >= available:
                    if args.repeat:
                        index = index % available
                    else:
                        cells.append(bytearray(cell_w * cell_h * 3))
                        continue
                read = source.read_frame(index)
                if read is None:
                    cells.append(bytearray(cell_w * cell_h * 3))
                    continue
                raw, frame_w, frame_h = read
                cells.append(bytearray(scale_frame(raw, frame_w, frame_h, cell_w, cell_h)))
            # 贴标签(画在格子左上角)。
            for cell_index in range(cell_count):
                label = cell_labels[cell_index]
                if label:
                    draw_label(cells[cell_index], cell_w, cell_h, label)
            # 拼成一帧(行内含竖栏,行间含横栏)。
            frame = compose_frame(cells, rows, cols, args.gap, cell_w, cell_h)
            if len(frame) != frame_bytes:
                raise SystemExit(
                    "✗ 拼出来的帧 %d 字节,与算出的 %d 字节不符(算术错了)" % (len(frame), frame_bytes)
                )
            process.stdin.write(frame)
            written += 1
    except BrokenPipeError:
        process.wait()
        raise SystemExit("✗ ffmpeg 提前退出(参数不对?或它不要这么多帧)")
    finally:
        try:
            process.stdin.close()
        except Exception:
            pass
    code = process.wait()
    if code != 0:
        raise SystemExit("✗ ffmpeg 退出码 %d ⇒ 没出片" % code)
    print("写出 %d 帧 ⇒ %s" % (written, args.out))

    # ── 自查:ffprobe 打印视频参数 ──
    if args.verify:
        if not have_tool("ffprobe"):
            print("⚠ 找不到 ffprobe ⇒ 没法自查(片子已经写好了)")
        else:
            probe = [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height,nb_frames,r_frame_rate,duration,codec_name",
                "-of", "default=noprint_wrappers=1",
                args.out,
            ]
            print("ffprobe:")
            result = subprocess.run(probe, capture_output=True, text=True)
            for line in result.stdout.splitlines():
                print("  %s" % line)
            if result.returncode != 0:
                print("  (ffprobe 退出码 %d:%s)" % (result.returncode, result.stderr.strip()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
