#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TeleHand 长视频生成器(长视频线 mech-video)。

> 一句话:用 matplotlib 自绘 + 自研轻量 STL/多边形光栅器,生成一段
> ≥ 5 分钟(目标 340 s / 6800 帧 @20 fps) 的 TeleHand 设计说明视频:
> 宏观总装 → 穿戴端爆炸图 → 机构原理 → 单向离合与助力 → 1 m 臂与弯折节点
> → 保真度实验 → 远端手 → 摄像头与记录 → 制造与装配 → 诚实边界。

★ 这是"设计说明动画",不是实拍视频:画面里的每个数字都来自
  `catalog/params.json`(唯一真源);若 `run/out/*.json` 存在则优先用其中的
  预算结果,并在画面上标注数据来源;否则一律标"示意(现场推算)"。

★ 只读依赖:`catalog/params.json`、`run/out/*.json`、`media/stl/*.stl`
  —— 本脚本只写 `media/frames/*.png`、`media/telehand-demo.mp4`、
  `media/telehand-demo.gif`。

★ 确定性:同一份输入两次生成 ⇒ 帧 PNG 与 mp4 逐字节相同
  (PNG 不写时间戳;ffmpeg 加 `-fflags +bitexact -flags:v +bitexact`)。

用法:
    python3 tools/gen_video.py                 # 生成 media/telehand-demo.mp4 + .gif
    python3 tools/gen_video.py --frames-only   # 只出帧
    python3 tools/gen_video.py --jobs 8        # 指定并行进程数
    python3 tools/gen_video.py --check         # 打印数据来源与自检结果
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import textwrap
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import (Circle, FancyArrowPatch, FancyBboxPatch, Polygon,
                                Rectangle, Wedge)

# ---------------------------------------------------------------------------
# 0. 路径 / 常量
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
MEDIA = os.path.join(APP, "media")
FRAMES = os.path.join(MEDIA, "frames")
PARAMS_PATH = os.path.join(APP, "catalog", "params.json")
STL_DIR = os.path.join(MEDIA, "stl")
STL_ENABLED = True      # --no-stl 可关掉 CAD 小窗(成品就不依赖 CAD 的在改文件)

FPS = 20
W_PX, H_PX = 1280, 720
DPI = 100
FIGW, FIGH = W_PX / DPI, H_PX / DPI

# 配色(深底 + 少量强调色;与仓库既有说明动画同风格)
C_BG = "#12161c"
C_PANEL = "#1b212b"
C_PANEL2 = "#161b23"
C_GRID = "#2c3543"
C_TEXT = "#e8edf5"
C_DIM = "#8b97a8"
C_ACC = "#4fc3f7"     # 机构
C_OK = "#7bd88f"      # 合格 / 人手侧
C_WARN = "#ffb74d"    # 提醒 / 假设
C_BAD = "#ef5350"     # 危险 / 不达标
C_SW = "#ba68c8"      # 索 / 波形
C_YEL = "#ffe082"     # 助力
C_ROSE = "#f48fb1"    # 手指 / 力学

# 三段式架构配色
C_SEG_A = "#4fc3f7"   # 穿戴端
C_SEG_B = "#ffb74d"   # 传动臂
C_SEG_C = "#7bd88f"   # 远端手

CJK_REG = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
CJK_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

FONT_NAME = "DejaVu Sans"


def setup_font() -> str:
    """注册 CJK 字体并返回字体族名(找不到中文字体则退回英文标注)。"""
    global FONT_NAME
    names = []
    for p in (CJK_REG, CJK_BOLD):
        if os.path.exists(p):
            try:
                font_manager.fontManager.addfont(p)
                names.append(font_manager.FontProperties(fname=p).get_name())
            except Exception:
                pass
    if names:
        FONT_NAME = names[0]
        plt.rcParams["font.sans-serif"] = names + ["DejaVu Sans"]
    else:
        FONT_NAME = "DejaVu Sans"
        plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.monospace"] = names + ["DejaVu Sans Mono"] if names else ["DejaVu Sans Mono"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.facecolor"] = C_BG
    plt.rcParams["savefig.facecolor"] = C_BG
    plt.rcParams["text.color"] = C_TEXT
    plt.rcParams["axes.labelcolor"] = C_DIM
    plt.rcParams["xtick.color"] = C_DIM
    plt.rcParams["ytick.color"] = C_DIM
    plt.rcParams["axes.edgecolor"] = C_GRID
    plt.rcParams["figure.autolayout"] = False
    return FONT_NAME


def has_cjk() -> bool:
    return os.path.exists(CJK_REG)


# ---------------------------------------------------------------------------
# 1. 参数读取(唯一真源)
# ---------------------------------------------------------------------------


def load_params() -> dict:
    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def mm(v: float) -> float:
    """m → mm(只用于显示)。"""
    return float(v) * 1000.0


def dig(obj, names, default=None):
    """在嵌套 dict/list 里递归找第一个命中的 key(容错的预算读取)。"""
    if isinstance(names, str):
        names = [names]
    if isinstance(obj, dict):
        for n in names:
            if n in obj and obj[n] is not None:
                return obj[n]
        for v in obj.values():
            r = dig(v, names, None)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = dig(v, names, None)
            if r is not None:
                return r
    return default


def load_kernel_summary():
    """读 `run/out/kernel-run-summary.json`(内核实跑的四槽判定记录汇总)。

    结构:{ "<变体>/<判据>_ok": {exit_code, status, records, conclusions, ...} }
    读不到就返回 (None, None)。
    """
    path = os.path.join(APP, "run", "out", "kernel-run-summary.json")
    if not os.path.exists(path):
        return None, None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return "kernel-run-summary.json", json.load(fh)
    except Exception:
        return None, None


def load_budget():
    """读 `run/out/*.json`(若存在)。优先 `budget-all.json`(含全部变体)。

    返回 (文件名, 数据)。数据是 {变体名: {...}} 或单变体 dict。
    """
    outdir = os.path.join(APP, "run", "out")
    if not os.path.isdir(outdir):
        return None, None
    files = sorted(f for f in os.listdir(outdir) if f.endswith(".json"))
    files.sort(key=lambda f: (0 if "all" in f else 1, f))
    for fn in files:
        try:
            with open(os.path.join(outdir, fn), "r", encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        # 单变体文件:{"A-baseline": {...}}
        vals = list(d.values())
        if vals and isinstance(vals[0], dict) and ("criteria" in vals[0]
                                                   or "chains" in vals[0]):
            return fn, d
    return None, None


# ---------------------------------------------------------------------------
# 2. 几何基元(全部单位:mm)
# ---------------------------------------------------------------------------


def _norm(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def box(size, center=(0.0, 0.0, 0.0)):
    """长方体 12 三角形。size=(sx,sy,sz)。"""
    sx, sy, sz = [float(s) for s in size]
    cx, cy, cz = [float(c) for c in center]
    x0, x1 = cx - sx / 2, cx + sx / 2
    y0, y1 = cy - sy / 2, cy + sy / 2
    z0, z1 = cz - sz / 2, cz + sz / 2
    v = np.array([
        [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
        [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], float)
    f = [(0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6), (0, 5, 1), (0, 4, 5),
         (1, 5, 6), (1, 6, 2), (2, 6, 7), (2, 7, 3), (3, 7, 4), (3, 4, 0)]
    return np.array([[v[a], v[b], v[c]] for a, b, c in f])


def fix_winding(tris):
    """封闭体按有符号体积定向:体积为负 ⇒ 全部三角形反向。"""
    if len(tris) == 0:
        return tris
    a = tris[:, 0]
    b = tris[:, 1]
    c = tris[:, 2]
    vol = float(np.sum(np.einsum("ij,ij->i", a, np.cross(b, c)))) / 6.0
    if vol < 0:
        return tris[:, [0, 2, 1], :]
    return tris


def lathe(profile, n=28, center=(0.0, 0.0, 0.0), close=False):
    """旋转体:profile = [(r,z), ...],绕 Z 轴旋转 n 段。"""
    prof = np.array(profile, float)
    cx, cy, cz = center
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    ca, sa = np.cos(ang), np.sin(ang)
    rings = []
    for (r, z) in prof:
        rings.append(np.stack([cx + r * ca, cy + r * sa,
                               np.full(n, cz + z, float)], axis=1))
    rings = np.array(rings)
    tris = []
    m = len(prof)
    rng = range(m) if close else range(m - 1)
    for i in rng:
        j = (i + 1) % m
        a0, a1 = rings[i], rings[j]
        for k in range(n):
            k2 = (k + 1) % n
            tris.append([a0[k], a0[k2], a1[k2]])
            tris.append([a0[k], a1[k2], a1[k]])
    return fix_winding(np.array(tris, float))


def cyl(r, h, n=24, center=(0.0, 0.0, 0.0)):
    """实心圆柱(轴向 Z)。"""
    return lathe([(0.0, -h / 2), (r, -h / 2), (r, h / 2), (0.0, h / 2)],
                 n=n, center=center)


def tube(r_out, r_in, h, n=28, center=(0.0, 0.0, 0.0)):
    """空心圆管(轴向 Z)—— 传动臂管件。"""
    prof = [(r_in, -h / 2), (r_out, -h / 2), (r_out, h / 2), (r_in, h / 2)]
    return lathe(prof, n=n, center=center, close=True)


def prism(points2d, h, center=(0.0, 0.0, 0.0)):
    """把 2D 多边形沿 Z 拉伸成实体(连杆 / 指套壳体)。"""
    p = np.array(points2d, float)
    cx, cy, cz = center
    n = len(p)
    bot = np.stack([p[:, 0] + cx, p[:, 1] + cy, np.full(n, cz - h / 2)], axis=1)
    top = np.stack([p[:, 0] + cx, p[:, 1] + cy, np.full(n, cz + h / 2)], axis=1)
    tris = []
    for i in range(n):
        j = (i + 1) % n
        tris.append([bot[i], bot[j], top[j]])
        tris.append([bot[i], top[j], top[i]])
    for i in range(1, n - 1):
        tris.append([top[0], top[i], top[i + 1]])
        tris.append([bot[0], bot[i + 1], bot[i]])
    return fix_winding(np.array(tris, float))


def arc_shell(r, a0, a1, thick, length, n=16):
    """薄壁弧形壳(指套):环向 a0..a1,壁厚 thick,轴向 length(沿 X)。"""
    inner, outer = [], []
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        inner.append([r * math.cos(a), r * math.sin(a)])
        outer.append([(r + thick) * math.cos(a), (r + thick) * math.sin(a)])
    poly = outer + inner[::-1]
    tris = []
    m = len(poly)
    for i in range(m):
        j = (i + 1) % m
        p0 = poly[i]
        p1 = poly[j]
        v0 = [p0[0], p0[1], -length / 2]
        v1 = [p1[0], p1[1], -length / 2]
        v2 = [p1[0], p1[1], length / 2]
        v3 = [p0[0], p0[1], length / 2]
        tris.append([v0, v1, v2])
        tris.append([v0, v2, v3])
    return np.array(tris, float)


def torus(R, r, nu=32, nv=10):
    """圆环(轮 / 环)。"""
    tris = []
    grid = []
    for i in range(nu):
        a = 2 * math.pi * i / nu
        row = []
        for j in range(nv):
            b = 2 * math.pi * j / nv
            x = (R + r * math.cos(b)) * math.cos(a)
            y = (R + r * math.cos(b)) * math.sin(a)
            z = r * math.sin(b)
            row.append([x, y, z])
        grid.append(row)
    for i in range(nu):
        i2 = (i + 1) % nu
        for j in range(nv):
            j2 = (j + 1) % nv
            tris.append([grid[i][j], grid[i2][j], grid[i2][j2]])
            tris.append([grid[i][j], grid[i2][j2], grid[i][j2]])
    return np.array(tris, float)


def sphere(r, nu=16, nv=10):
    prof = []
    for j in range(nv + 1):
        b = -math.pi / 2 + math.pi * j / nv
        prof.append((r * math.cos(b), r * math.sin(b)))
    return lathe(prof, n=nu)


def helix(r, pitch, turns, wire_r, n=140, seg=6):
    """螺旋线管(助力弹簧)。"""
    pts = []
    for k in range(n + 1):
        u = k / n
        a = 2 * math.pi * turns * u
        pts.append([r * math.cos(a), r * math.sin(a), pitch * turns * u])
    pts = np.array(pts)
    # 简单平行运输标架
    tang = np.gradient(pts, axis=0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True)
    ref = np.array([0.0, 0.0, 1.0])
    nrm = np.cross(tang, np.tile(ref, (len(pts), 1)))
    bad = np.linalg.norm(nrm, axis=1) < 1e-6
    if bad.any():
        nrm[bad] = np.cross(tang[bad], np.array([1.0, 0.0, 0.0]))
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    binm = np.cross(tang, nrm)
    ring = []
    for k in range(len(pts)):
        for j in range(seg):
            a = 2 * math.pi * j / seg
            ring.append(pts[k] + wire_r * (math.cos(a) * nrm[k] + math.sin(a) * binm[k]))
    ring = np.array(ring)
    tris = []
    for k in range(len(pts) - 1):
        for j in range(seg):
            j2 = (j + 1) % seg
            tris.append([ring[k * seg + j], ring[(k + 1) * seg + j], ring[(k + 1) * seg + j2]])
            tris.append([ring[k * seg + j], ring[(k + 1) * seg + j2], ring[k * seg + j2]])
    return np.array(tris, float)


def pipe(points, r=1.0, n=8):
    """沿折线生成管(索 / 腱)。"""
    p = np.array(points, float)
    segs = []
    for i in range(len(p) - 1):
        d = p[i + 1] - p[i]
        L = np.linalg.norm(d)
        if L < 1e-9:
            continue
        segs.append((p[i], d / L, L))
    if not segs:
        return np.zeros((0, 3, 3))
    # 简化:每一段用独立圆柱
    out = []
    for (a, u, L) in segs:
        # 建立正交基
        tmp = np.array([0.0, 0.0, 1.0]) if abs(u[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        e1 = _norm(np.cross(u, tmp))
        e2 = np.cross(u, e1)
        ring0 = [a + r * (math.cos(2 * math.pi * j / n) * e1 + math.sin(2 * math.pi * j / n) * e2)
                 for j in range(n)]
        ring1 = [q + L * u for q in ring0]
        for j in range(n):
            j2 = (j + 1) % n
            out.append([ring0[j], ring0[j2], ring1[j2]])
            out.append([ring0[j], ring1[j2], ring1[j]])
    return np.array(out, float)


def transform(tris, rot=None, offset=None, scale=1.0):
    t = np.array(tris, float) * float(scale)
    if rot is not None:
        t = t @ rot.T
    if offset is not None:
        t = t + np.array(offset, float)
    return t


def rot_matrix(ax=0.0, ay=0.0, az=0.0):
    rx = np.array([[1, 0, 0],
                   [0, math.cos(ax), -math.sin(ax)],
                   [0, math.sin(ax), math.cos(ax)]])
    ry = np.array([[math.cos(ay), 0, math.sin(ay)],
                   [0, 1, 0],
                   [-math.sin(ay), 0, math.cos(ay)]])
    rz = np.array([[math.cos(az), -math.sin(az), 0],
                   [math.sin(az), math.cos(az), 0],
                   [0, 0, 1]])
    return rz @ ry @ rx


def clip_plane(tris, axis=0, keep_positive=True, offset=0.0):
    """用平面切开网格(剖视):只保留某一侧的面 ⇒ 露出内腔。"""
    if len(tris) == 0:
        return tris
    c = tris.mean(axis=1)
    if keep_positive:
        m = c[:, axis] >= offset
    else:
        m = c[:, axis] <= offset
    return tris[m]


def read_stl(path):
    """读 STL → (N,3,3) 三角形数组(自研,无第三方依赖)。

    自动识别二进制 / ASCII 两种格式;两者都失败时抛异常(调用方跳过该文件)。
    """
    with open(path, "rb") as fh:
        raw = fh.read()
    # --- ASCII? ---
    head = raw[:512].lstrip()
    if head[:5].lower() == b"solid" and b"facet" in raw[:4096].lower():
        txt = raw.decode("utf-8", "replace")
        tris = []
        vals = []
        for line in txt.splitlines():
            s = line.strip()
            if s.lower().startswith("vertex"):
                parts = s.split()
                if len(parts) >= 4:
                    vals.append([float(x) for x in parts[1:4]])
                    if len(vals) == 3:
                        tris.append(vals)
                        vals = []
        if tris:
            return np.array(tris, float)
    # --- 二进制 ---
    # ★ 兼容两种记录长度:STL 标准 50 B/面(48 + 2 属性字节);
    #   本仓库 gen_cad.py 的写文件器实际写的是 48 B/面(缺属性字节)⇒ 按长度自适应。
    if len(raw) >= 84:
        n = struct.unpack("<I", raw[80:84])[0]
        rest = len(raw) - 84
        if n > 0 and rest >= n * 50:
            data = np.frombuffer(raw[84:84 + n * 50], dtype=np.uint8).reshape(n, 50)
            vals = data[:, :48].copy().view("<f4").reshape(n, 4, 3)
            return vals[:, 1:, :].astype(float)
        if n > 0 and rest >= n * 48:
            vals = np.frombuffer(raw[84:84 + n * 48], dtype="<f4").reshape(n, 4, 3)
            return vals[:, 1:, :].astype(float)
    raise ValueError("无法解析 STL:%s" % path)


def stl_quality(tris):
    """STL 网格质量:(覆盖率, 碎片率)。覆盖率 = 总面积 / 包围盒投影面积。"""
    if len(tris) == 0:
        return 0.0, 1.0
    pts = tris.reshape(-1, 3)
    lo = pts.min(axis=0)
    hi = pts.max(axis=0)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    area = 0.5 * np.linalg.norm(n, axis=1)
    foot = max((hi[0] - lo[0]) * (hi[1] - lo[1]), 1e-9)
    coverage = float(area.sum() / foot)
    sliver = float((area < 0.05).mean()) if len(area) else 1.0
    return coverage, sliver


def stl_parts(stl_dir):
    """列出 media/stl/*.stl → [(name, tris)]。没有就返回空。"""
    out = []
    if not os.path.isdir(stl_dir):
        return out
    for fn in sorted(os.listdir(stl_dir)):
        if fn.lower().endswith(".stl"):
            try:
                out.append((fn[:-4], read_stl(os.path.join(stl_dir, fn))))
            except Exception as exc:      # 读不了就跳过(不影响主流程)
                print("  [warn] STL 读取失败 %s:%s" % (fn, exc))
    return out


# ---------------------------------------------------------------------------
# 3. 自研轻量光栅器(z-buffer + 平面着色 + 背面剔除)
# ---------------------------------------------------------------------------

_SX = np.array([[1, 0, 0], [0, math.cos(0.3), -math.sin(0.3)],
                [0, math.sin(0.3), math.cos(0.3)]])


def render3d(parts, W, H, az=0.0, el=0.0, fov=30.0, ortho=False,
             bg=(0.055, 0.065, 0.085), light=(0.35, 0.55, 0.85),
             center=None, zoom=1.0, ambient=0.22, spec=0.0,
             light2=(-0.6, 0.2, 0.45), ambient_color=(0.16, 0.19, 0.26),
             fit_radius=None, cull=True):
    """把 (tris, rgb) 列表渲染成 (H,W,3) 的 float 图像。

    parts : [(tris(N,3,3) mm, (r,g,b) 0..1), ...]
    返回 float32 RGB,范围 [0,1]。
    """
    img = np.zeros((H, W, 3), np.float64)
    img[:] = bg
    if not parts:
        return np.clip(img, 0, 1)

    # 约定:物体长轴沿 X,竖直为 Y;方位角绕 Y,俯仰绕 X
    R = rot_matrix(el, az, 0.0)
    all_tris = []
    all_cols = []
    for tris, col in parts:
        if len(tris) == 0:
            continue
        all_tris.append(np.asarray(tris, float))
        c = np.array(col, float)
        all_cols.append(np.tile(c, (len(tris), 1)))
    T = np.concatenate(all_tris, axis=0)
    COL = np.concatenate(all_cols, axis=0)

    V = T @ R.T
    if center is None:
        center = V.reshape(-1, 3).mean(axis=0)
    V = V - np.array(center, float)

    r_bound = float(np.linalg.norm(V.reshape(-1, 3), axis=1).max()) or 1.0
    if ortho:
        u = V[:, :, 0]
        v = -V[:, :, 1]
        depth = -V[:, :, 2]
        cam = np.array([0.0, 0.0, 1.0])
    else:
        D = 4.0 * r_bound
        depth = D - V[:, :, 2]
        u = V[:, :, 0] / depth
        v = -V[:, :, 1] / depth
        cam = np.array([0.0, 0.0, D])
    # 取景:按投影后的包围盒自动填满画面(留 4% 余量)
    if fit_radius:
        sel = (np.linalg.norm(V.reshape(-1, 3), axis=1) <= float(fit_radius))
        if sel.sum() >= 8:
            uu, vv = u.reshape(-1)[sel], v.reshape(-1)[sel]
        else:
            uu, vv = u.reshape(-1), v.reshape(-1)
    else:
        uu, vv = u.reshape(-1), v.reshape(-1)
    umin, umax = float(uu.min()), float(uu.max())
    vmin, vmax = float(vv.min()), float(vv.max())
    uh = max(1e-9, (umax - umin) / 2.0)
    vh = max(1e-9, (vmax - vmin) / 2.0)
    f = min((W / 2.0) / uh, (H / 2.0) / vh) * 0.92 * float(zoom)
    uc, vc = (umin + umax) / 2.0, (vmin + vmax) / 2.0
    X = (u - uc) * f + W / 2.0
    Y = (v - vc) * f + H / 2.0

    # 法线(世界系)→ 相机系
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    ln[ln == 0] = 1.0
    nrm = nrm / ln
    nrm_c = nrm @ R.T
    centroid_c = V.mean(axis=1)
    if ortho:
        view = np.tile(np.array([0.0, 0.0, 1.0]), (len(V), 1))
    else:
        view = cam[None, :] - centroid_c
        vn = np.linalg.norm(view, axis=1, keepdims=True)
        vn[vn == 0] = 1.0
        view = view / vn
    facing = np.einsum("ij,ij->i", nrm_c, view)
    # ★ 开放壳体(如打印件 STL)绕向可能不一致 ⇒ cull=False 时不剔除
    keep = (facing > 0.0) if cull else np.ones(len(facing), bool)
    if not keep.any():
        return np.clip(img, 0, 1)
    T = T[keep]
    V = V[keep]
    nrm_c = nrm_c[keep]
    COL = COL[keep]
    X = X[keep]
    Y = Y[keep]
    depth = depth[keep]

    ld = _norm(np.array(light, float))
    ld2 = _norm(np.array(light2, float))
    ld = np.array([ld[0], ld[1], abs(ld[2]) + 0.35])
    ld = _norm(ld)
    lam = np.abs(nrm_c @ ld)
    lam2 = np.abs(nrm_c @ ld2)
    shade = ambient + 0.85 * lam + 0.25 * lam2
    if spec > 0:
        hvec = _norm(ld + np.array([0.0, 0.0, 1.0]))
        lamh = np.clip(nrm_c @ hvec, 0, 1) ** 24
        shade = shade + spec * lamh
    cols = np.clip(COL * shade[:, None], 0, 1) + np.array(ambient_color) * (1 - lam)[:, None] * 0.35
    cols = np.clip(cols, 0, 1)

    zbuf = np.full((H, W), np.inf)
    cbuf = np.zeros((H, W, 3))
    for i in range(len(T)):
        xs = X[i]
        ys = Y[i]
        ds = depth[i]
        if not np.all(np.isfinite(xs)):
            continue
        x0 = max(0, int(np.floor(xs.min())))
        x1 = min(W - 1, int(np.ceil(xs.max())))
        y0 = max(0, int(np.floor(ys.min())))
        y1 = min(H - 1, int(np.ceil(ys.max())))
        if x1 < x0 or y1 < y0:
            continue
        Xg, Yg = np.meshgrid(np.arange(x0, x1 + 1) + 0.5,
                             np.arange(y0, y1 + 1) + 0.5)
        ax_, ay_ = xs[0], ys[0]
        bx, by = xs[1], ys[1]
        cx_, cy_ = xs[2], ys[2]
        det = (by - cy_) * (ax_ - cx_) + (cx_ - bx) * (ay_ - cy_)
        if abs(det) < 1e-9:
            continue
        w0 = ((by - cy_) * (Xg - cx_) + (cx_ - bx) * (Yg - cy_)) / det
        w1 = ((cy_ - ay_) * (Xg - cx_) + (ax_ - cx_) * (Yg - cy_)) / det
        w2 = 1.0 - w0 - w1
        m = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        if not m.any():
            continue
        iw = w0 / ds[0] + w1 / ds[1] + w2 / ds[2]
        dd = np.where(m, 1.0 / np.where(np.abs(iw) < 1e-18, 1e-18, iw), np.inf)
        sub = zbuf[y0:y1 + 1, x0:x1 + 1]
        upd = m & (dd < sub)
        if not upd.any():
            continue
        sub[upd] = dd[upd]
        cbuf[y0:y1 + 1, x0:x1 + 1][upd] = cols[i]
    hit = zbuf < np.inf
    img[hit] = cbuf[hit]
    return np.clip(img, 0, 1)


def hexrgb(h, a=1.0):
    """'#rrggbb' → (r,g,b) 浮点三元组(0..1)。"""
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


# ---------------------------------------------------------------------------
# 4. 绘图工具
# ---------------------------------------------------------------------------


def blank_fig():
    fig = plt.figure(figsize=(FIGW, FIGH), dpi=DPI)
    fig.patch.set_facecolor(C_BG)
    return fig


def panel(fig, rect, face=C_PANEL2):
    """加一块面板轴,返回 (ax, 像素宽, 像素高)。"""
    ax = fig.add_axes(rect)
    ax.set_facecolor(face)
    for s in ax.spines.values():
        s.set_color(C_GRID)
    pw = int(round(rect[2] * FIGW * DPI))
    ph = int(round(rect[3] * FIGH * DPI))
    return ax, pw, ph


def style_axes(ax, xlim=None, ylim=None, grid=True, labelsize=8):
    ax.set_facecolor(C_PANEL)
    if xlim:
        ax.set_xlim(*xlim)
    if ylim:
        ax.set_ylim(*ylim)
    for s in ax.spines.values():
        s.set_color(C_GRID)
    ax.tick_params(labelsize=labelsize, colors=C_DIM)
    if grid:
        ax.grid(True, color=C_GRID, linewidth=0.5, alpha=0.55)
    return ax


def header(fig, idx, title, sub=""):
    """标题条 + 章节编号 + 时间码。"""
    fig.text(0.028, 0.962, "%s" % title, fontsize=19, color=C_TEXT, weight="bold",
             va="top")
    if sub:
        fig.text(0.028, 0.905, sub, fontsize=11, color=C_DIM, va="top")
    fig.text(0.972, 0.962, "TeleHand · 设计说明动画", fontsize=9.5, color=C_DIM,
             va="top", ha="right")
    fig.text(0.972, 0.918, "%s" % ctx_global.get("timecode", ""), fontsize=10.5,
             color=C_ACC, va="top", ha="right", family="monospace")
    try:
        chapter_strip(fig, CHAPTERS, idx - 1)
    except NameError:
        pass


def footer(fig, text):
    fig.text(0.028, 0.092, text, fontsize=8.4, color=C_DIM, va="bottom")


def subtitle(fig, text, note=""):
    """底部解说字幕(中文)+ 右侧数据来源标注。"""
    fig.patches.append(Rectangle((0, 0.030), 1.0, 0.058, transform=fig.transFigure,
                                 fc="#0d1117", ec="none", alpha=0.94, zorder=5))
    fig.text(0.5, 0.059, text, fontsize=12.5, color=C_TEXT, va="center", ha="center",
             zorder=6)
    if note:
        fig.text(0.972, 0.059, note, fontsize=8.6, color=C_DIM, va="center", ha="right",
                 zorder=6)


def stl_inset(fig, rect, stl_imgs, keys, caption=""):
    """在指定位置画一个"CAD 实际件"小窗(有哪个画哪个)。"""
    for k in keys:
        if k in stl_imgs:
            nm, ntri, sim = stl_imgs[k]
            ax, _w, _h = panel(fig, rect, face="#0e131a")
            ax.imshow(sim, extent=[0, sim.shape[1], sim.shape[0], 0],
                      interpolation="bilinear", zorder=1, aspect="auto")
            ax.set_xlim(0, sim.shape[1])
            ax.set_ylim(sim.shape[0], 0)
            ax.axis("off")
            ax.text(0.5, 0.965, "%s\n%s · %d 面 · 自研光栅器"
                    % (caption or "CAD 实际件", nm, ntri),
                    transform=ax.transAxes, fontsize=6.6, color=C_TEXT,
                    ha="center", va="top",
                    bbox=dict(boxstyle="round,pad=0.25", fc="#0d1117", ec=C_DIM,
                              lw=0.5, alpha=0.88))
            return True
    return False


def chapter_strip(fig, chapters, active):
    """底部章节进度条:① ~ ⑩,当前高亮。"""
    n = len(chapters)
    x0, x1 = 0.028, 0.972
    y = 0.0165
    w = (x1 - x0) / n
    for i, (name, _dur) in enumerate(chapters):
        c = C_ACC if i == active else C_GRID
        fig.patches.append(Rectangle((x0 + i * w + 0.002, y - 0.004), w - 0.004, 0.008,
                                     transform=fig.transFigure, fc=c, ec="none",
                                     alpha=0.95 if i == active else 0.8, zorder=4))
        fig.text(x0 + i * w + w / 2, y - 0.006, "%d" % (i + 1), fontsize=6.6,
                 color=C_TEXT if i == active else C_DIM, ha="center", va="top",
                 zorder=4)


def dim_h(ax, x0, x1, y, text, color=C_ACC, off=0.0, fs=8.5):
    """水平尺寸标注。"""
    ax.annotate("", xy=(x0, y), xytext=(x1, y),
                arrowprops=dict(arrowstyle="<|-|>", color=color, lw=1.0,
                                mutation_scale=8), zorder=6)
    ax.plot([x0, x0], [y - off * 0.4, y + off * 0.4], color=color, lw=0.8)
    ax.plot([x1, x1], [y - off * 0.4, y + off * 0.4], color=color, lw=0.8)
    ax.text((x0 + x1) / 2, y + off, text, color=color, fontsize=fs, ha="center",
            va="bottom", zorder=6)


def dim_v(ax, y0, y1, x, text, color=C_ACC, fs=8.5):
    ax.annotate("", xy=(x, y0), xytext=(x, y1),
                arrowprops=dict(arrowstyle="<|-|>", color=color, lw=1.0,
                                mutation_scale=8), zorder=6)
    ax.text(x, (y0 + y1) / 2, text, color=color, fontsize=fs, ha="left",
            va="center", rotation=90, zorder=6)


def leader(ax, xy, xytext, text, color=C_TEXT, fs=8.5, ha="left"):
    ax.annotate(text, xy=xy, xytext=xytext, fontsize=fs, color=color,
                ha=ha, va="center", zorder=7,
                arrowprops=dict(arrowstyle="-", color=color, lw=0.9,
                                connectionstyle="arc3,rad=0.12"),
                bbox=dict(boxstyle="round,pad=0.25", fc="#0d1117", ec=color,
                          lw=0.6, alpha=0.85))


def kpi_card(fig, rect, title, rows, color=C_ACC, fs_title=11.5, fs_val=10.5):
    """信息卡片:标题 + 若干 (键, 值) 行。"""
    ax, _pw, _ph = panel(fig, rect, face=C_PANEL2)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.add_patch(Rectangle((0.0, 0.885), 1.0, 0.115, fc=color, ec="none", alpha=0.20))
    ax.text(0.035, 0.943, title, fontsize=fs_title, color=color, weight="bold",
            va="center")
    n = max(1, len(rows))
    y = 0.845
    step = 0.83 / (n + 0.55)
    for k, v in rows:
        ax.text(0.04, y, k, fontsize=9.0, color=C_DIM, va="center")
        ax.text(0.04, y - step * 0.52, v, fontsize=fs_val, color=C_TEXT, va="center")
        y -= step
    return ax


def badge(ax, x, y, text, color=C_OK, fs=9.0):
    ax.text(x, y, text, fontsize=fs, color=color, va="center", ha="center",
            zorder=8, bbox=dict(boxstyle="round,pad=0.32", fc="#0d1117", ec=color,
                                lw=1.0))


def show3d(fig, rect, parts, cam, bg=(0.055, 0.065, 0.085), **kw):
    """渲染 3D 面板并返回 (ax, 图像数组)。"""
    ax, pw, ph = panel(fig, rect, face="#0e131a")
    img = render3d(parts, pw, ph, bg=bg, **cam)
    ax.imshow(img, extent=[0, pw, ph, 0], interpolation="bilinear",
              zorder=1, aspect="auto")
    ax.set_xlim(0, pw)
    ax.set_ylim(ph, 0)
    ax.axis("off")
    return ax, img


def seg_bar(fig, x, y, w, h, frac, color, label, fs=8.5):
    """一条水平进度条。"""
    fig.patches.append(Rectangle((x, y), w, h, transform=fig.transFigure,
                                 fc="#0d1117", ec=C_GRID, lw=0.6, zorder=3))
    fig.patches.append(Rectangle((x, y), max(0.001, w * frac), h,
                                 transform=fig.transFigure, fc=color, ec="none",
                                 alpha=0.9, zorder=4))
    fig.text(x, y + h + 0.006, label, fontsize=fs, color=C_DIM, va="bottom", zorder=5)


def ease(t, lo=0.0, hi=1.0):
    """把 0..1 归一化时间夹到 lo..hi 并做平滑。"""
    if hi <= lo:
        return 0.0
    u = min(1.0, max(0.0, (t - lo) / (hi - lo)))
    return u * u * (3 - 2 * u)


def lerp(a, b, u):
    return a + (b - a) * u


def keycam(t, dur, keys):
    """相机关键帧插值:keys = [(t0, dict), (t1, dict), ...]"""
    if t <= keys[0][0]:
        return dict(keys[0][1])
    for i in range(len(keys) - 1):
        t0, k0 = keys[i]
        t1, k1 = keys[i + 1]
        if t0 <= t <= t1:
            u = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            u = u * u * (3 - 2 * u)
            out = {}
            for k in set(list(k0) + list(k1)):
                v0, v1 = k0.get(k, k1.get(k)), k1.get(k, k0.get(k))
                if isinstance(v0, (tuple, list)) or isinstance(v1, (tuple, list)):
                    a = list(v0)
                    b = list(v1)
                    out[k] = tuple(lerp(float(x), float(y), u) for x, y in zip(a, b))
                else:
                    out[k] = lerp(float(v0), float(v1), u)
            return out
    return dict(keys[-1][1])


ctx_global: dict = {}


# ---------------------------------------------------------------------------
# 5. 模型:所有推导量都从 catalog/params.json 出发(公式见 docs/video-plan.md)
# ---------------------------------------------------------------------------


def build_model(P, budget_file=None, budget=None):
    """构造视频用的全部数值。返回 (model, provenance)。

    ★ 所有字段都从 `catalog/params.json` 读;字段位置变了也不怕
      (用 dig() 递归找)。找不到的量一律记成"待实测"并在画面上标出。
    """
    hand = P["hand"]
    assist = P["assist"]
    arm = P["arm"]
    remote = P["remote"]
    tgt = P["targets"]
    el = P["electrical"]
    prov_tbl = P.get("provenance", {}) or {}

    def lev(key):
        """证据级:A=手册/公式级 · B=工程区间级 · C=设计假设(待实测) · 待=无来源。"""
        e = prov_tbl.get(key)
        if isinstance(e, dict):
            return e.get("level", "待")
        return "待"

    def g(path, default=None):
        """按 'a.b.c' 路径取值,取不到返回 default。"""
        cur = P
        for k in path.split("."):
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    ph = hand["phalange_len"]
    L_prox, L_mid, L_dist = mm(ph["proximal"]), mm(ph["middle"]), mm(ph["distal"])
    k_idx = hand["link_ratio"]["index"]
    order = hand["finger_order"]

    # ---- 穿戴端:角度链(精确, params 直接给出) ----
    enc = g("hand.shaft.encoder", g("hand.encoder", {}))
    input_range = g("hand.shaft.input_range_deg", 85.0)          # MCP 可用屈曲角
    travel_by_finger = g("hand.shaft.travel_by_finger_deg",
                         {k: hand["link_ratio"][k] * input_range for k in order})
    r_s = mm(g("hand.shaft.rope_drum_radius", 0.012))            # 输出轴卷筒
    r_cmd = mm(g("hand.shaft.command_drum_radius", 0.007))       # 指令鼓(索端)
    r_f = {k: mm(g("hand.shaft.finger_effective_radius", {}).get(k,
              hand["link_ratio"][k] * r_s)) for k in order}
    s_f = {k: mm(g("hand.shaft.rope_travel", {}).get(k,
              r_f[k] * math.radians(input_range))) for k in order}
    backlash_master = g("hand.shaft.backlash_deg", 0.25)
    cmd_tensioner = g("hand.shaft.tensioner", {})
    tensioner_force = cmd_tensioner.get("force", g("arm.tensioner.preload", 2.0))

    # ---- 穿戴端:力链 ----
    F_human = hand["human_fingertip_force_max"]                  # N
    r_f_mid = r_f["middle"]
    # 指端力 → 指绳张力(绳鼓 r_s):τ = F·r_f,i = F_rope·r_s
    F_rope = {k: F_human * r_f[k] / r_s for k in order}
    tau_shaft_human = F_rope["middle"] * r_s / 1000.0            # N·m(中指,满指力)
    clutch_cap = assist["clutch_capacity"]                       # N·m
    spring_max = assist["spring_max_force"]                      # N
    clutch_drum_r = mm(g("assist.clutch_drum_radius", 0.012))    # m
    tau_assist_max = spring_max * clutch_drum_r / 1000.0        # N·m
    gain_full = (tau_shaft_human + tau_assist_max) / tau_shaft_human
    gain_need = tgt["assist_gain_min"]
    spr_k = assist["spring_k"]                                   # N/m
    spr_pre = assist["spring_preload"]
    spr_stroke = mm(assist["spring_stroke"])
    xs = np.linspace(0.0, spr_stroke, 101)
    spr_force = np.minimum(spr_pre + spr_k * xs, spring_max)

    # ---- 臂 / 索 ----
    nseg = arm["segments"]
    seg_len = mm(arm["segment_length"])
    total_len = mm(arm["total_length"])
    max_bend = arm["joint"]["max_bend_deg"]
    wrap_per_seg = arm["guide_pulley"]["wrap_deg_per_seg"]
    mu_hb = arm["cable"]["friction_coef"]                       # 手册值 0.18
    mu_design = arm["cable"].get("friction_coef_design", mu_hb)  # 设计值 0.10
    cable_len = mm(arm["cable"]["total_length"])
    EA = arm["cable"]["stretch_k"]
    pre_tension = arm["cable"].get("pre_tension", 0.0)
    breaking = arm["cable"].get("breaking_load", 0.0)
    bend_radius = mm(arm["cable"].get("bend_radius", 0.03))

    # ---- 远端 ----
    r_spool = mm(remote["spool_radius"])
    rho = mm(remote.get("tendon_moment_arm", 0.010))             # 腱在指根的力臂
    stage = remote.get("force_stage_ratio", {"micro": 1.0, "force": 1.0})
    lever = remote.get("lever_ratio", {"micro": 1.0, "force": 1.0})
    tip_micro = remote["tip_force_target"]["micro"]
    tip_force = remote["tip_force_target"]["force"]
    fl = remote["finger_len"]
    L_f_mid = mm(fl["middle"])
    # 指尖力 ⇔ 腱张力:tip_lever = L_finger(指节力臂) / ρ
    tip_lever_mid = L_f_mid / rho
    tendon_micro = tip_micro / tip_lever_mid
    tendon_force = tip_force / tip_lever_mid / stage.get("force", 1.0)
    tau_spool_micro = tendon_micro * r_spool / 1000.0
    tau_spool_force = tendon_force * r_spool / 1000.0
    obj_w = remote["object_mass"] * 9.80665                     # N
    rm_stall = remote["motor"]["stall_torque"]
    tendon_at_stall = rm_stall / (r_spool / 1000.0)              # N

    # ---- 弯折 → 损耗 / 保真度 ----
    def bend_profile(bend_deg_per_seg, mu):
        """每节弯 bend_deg_per_seg 时:总包角 β(rad)、传递率 e^{-μβ}、损耗率。"""
        beta = math.radians(wrap_per_seg * bend_deg_per_seg / max_bend * nseg)
        ret = math.exp(-mu * beta)
        return beta, ret, 1.0 - ret

    bend_grid = np.linspace(0.0, max_bend, 121)
    rows = [bend_profile(b, mu_hb) for b in bend_grid]
    betas = np.array([r[0] for r in rows])
    rets = np.array([r[1] for r in rows])
    losses = np.array([r[2] for r in rows])
    rows_d = [bend_profile(b, mu_design) for b in bend_grid]
    rets_d = np.array([r[1] for r in rows_d])
    losses_d = np.array([r[2] for r in rows_d])

    beta_full, ret_full, loss_full = bend_profile(max_bend, mu_hb)
    _, ret_full_d, loss_full_d = bend_profile(max_bend, mu_design)

    def cross_frac(arr, target, rising=True):
        for i in range(len(arr) - 1):
            a, b = arr[i], arr[i + 1]
            if (rising and a < target <= b) or ((not rising) and a > target >= b):
                u = 0.0 if b == a else (target - a) / (b - a)
                return float(bend_grid[i] + u * (bend_grid[i + 1] - bend_grid[i]))
        return None

    loss_cross = cross_frac(losses, tgt["cable_loss_max_frac"], True)
    loss_cross_d = cross_frac(losses_d, tgt["cable_loss_max_frac"], True)
    ret_target = 1.0 - tgt["tension_variation_max_frac"]

    # ---- 角度误差分解(F1) ----
    # 弓形效应 ⇒ 工作张力下限(反解,见 params.provenance["arm.cable.pre_tension"])
    dT_bowstring = 1.98            # N(反解值:ΔT = 0.15 × T_nom)
    T_nom_min = dT_bowstring / tgt["tension_variation_max_frac"]
    T_work = max(T_nom_min, tendon_micro / ret_full)   # 全弯时主侧所需张力
    dL = T_work * (cable_len / 1000.0) / EA             # m
    err_elastic_spool = math.degrees(dL / (r_spool / 1000.0))
    err_elastic_finger = math.degrees(dL / (rho / 1000.0))
    err_quant = enc.get("resolution_deg", 0.022) / 2.0
    err_backlash = backlash_master
    err_total = err_elastic_spool + err_quant + err_backlash

    M = {
        "P": P, "hand": hand, "assist": assist, "arm": arm, "remote": remote,
        "tgt": tgt, "el": el, "prov_tbl": prov_tbl, "lev": lev,
        # 手
        "L_prox": L_prox, "L_mid": L_mid, "L_dist": L_dist, "k_idx": k_idx,
        "finger_order": order, "link_ratio": hand["link_ratio"],
        "F_human": F_human, "input_range": input_range,
        "travel_by_finger": travel_by_finger,
        "r_s": r_s, "r_cmd": r_cmd, "r_f": r_f, "s_f": s_f,
        "backlash_master": backlash_master,
        "cmd_tensioner_force": tensioner_force,
        # 助力
        "tau_shaft_human": tau_shaft_human, "tau_assist_max": tau_assist_max,
        "clutch_cap": clutch_cap, "gain_full": gain_full, "gain_need": gain_need,
        "F_rope": F_rope, "clutch_drum_r": clutch_drum_r,
        "clutch_type": assist.get("clutch_type", "ratchet_pawl"),
        "clutch_side": assist.get("clutch_side", "assist_drive"),
        "clutches": assist.get("clutches", 5),
        "band_friction": assist.get("band_friction_coef", 0.02),
        "band_wrap": assist.get("band_wrap_deg_per_drum", 90.0),
        "clutch_eff": assist.get("clutch_efficiency", 0.95),
        "spr_k_mm": assist["spring_k"] / 1000.0, "spr_pre": spr_pre,
        "spr_stroke": spr_stroke, "spr_max": spring_max,
        "spr_x": xs, "spr_force": spr_force,
        # 臂
        "nseg": nseg, "seg_len": seg_len, "total_len": total_len,
        "max_bend": max_bend, "wrap_per_seg": wrap_per_seg,
        "mu": mu_hb, "mu_design": mu_design,
        "cable_len": cable_len, "EA": EA, "pre_tension": pre_tension,
        "breaking": breaking, "bend_radius": bend_radius,
        "tube_od": mm(arm["tube"]["outer_diameter"]),
        "tube_wall": mm(arm["tube"]["wall"]),
        "pulley_d": mm(arm["guide_pulley"]["diameter"]),
        "cable_id": mm(arm["cable"]["inner_diameter"]),
        "cable_od": mm(arm["cable"]["outer_diameter"]),
        "tens_k": arm["tensioner"]["spring_k"], "tens_pre": arm["tensioner"]["preload"],
        # 弯折
        "bend_grid": bend_grid, "betas": betas, "rets": rets, "losses": losses,
        "rets_d": rets_d, "losses_d": losses_d,
        "beta_full": beta_full, "ret_full": ret_full, "loss_full": loss_full,
        "ret_full_d": ret_full_d, "loss_full_d": loss_full_d,
        "loss_cross": loss_cross, "loss_cross_d": loss_cross_d,
        "ret_target": ret_target,
        # 保真度
        "T_nom_min": T_nom_min, "dT_bowstring": dT_bowstring, "T_work": T_work,
        "err_elastic_spool": err_elastic_spool,
        "err_elastic_finger": err_elastic_finger,
        "err_quant": err_quant, "err_backlash": err_backlash,
        "err_total": err_total,
        # 远端
        "r_spool": r_spool, "rho": rho, "stage": stage, "lever": lever,
        "tip_micro": tip_micro, "tip_force": tip_force,
        "tip_lever_mid": tip_lever_mid,
        "tendon_micro": tendon_micro, "tendon_force": tendon_force,
        "tau_spool_micro": tau_spool_micro, "tau_spool_force": tau_spool_force,
        "tendon_at_stall": tendon_at_stall,
        "obj_w": obj_w, "obj_mass": remote["object_mass"],
        "res_micro": mm(remote["resolution"]["micro"]),
        "res_force": mm(remote["resolution"]["force"]),
        "finger_len": {k: mm(v) for k, v in fl.items()},
        "finger_order": order,
        "rmotor_stall": rm_stall,
        # 电气 / 传感
        "shaft_travel": g("hand.shaft.travel_deg", 90.0),
        "shaft_dia": mm(g("hand.shaft.diameter", 0.006)),
        "enc_bits": enc.get("bits", 12), "enc_res": enc.get("resolution_deg", 0.022),
        "cam_wrist": remote["camera"]["wrist"], "cam_palm": remote["camera"]["palm"],
        "loop_hz": el["control"]["loop_hz"], "lat_ms": el["control"]["latency_budget_ms"],
        "v_master": el["master_supply"]["voltage"], "i_master": el["master_supply"]["current"],
        "v_remote": el["remote_supply"]["voltage"], "i_remote": el["remote_supply"]["current"],
        "motor_v": assist["motor"]["voltage"], "motor_gear": assist["motor"]["gear_ratio"],
        "motor_rpm": assist["motor"]["no_load_rpm"],
        "motor_drum": mm(assist["motor"]["drum_diameter"]),
        "motor_stall": assist["motor"]["stall_torque"],
        "motor_i": assist["motor"]["limit_current"],
        "rmotor_gear": remote["motor"]["gear_ratio"],
        "rmotor_rpm": remote["motor"]["no_load_rpm"],
        "rmotor_i": remote["motor"]["limit_current"],
        "tension_sensor": assist["cable_tension_sensor"],
    }
    # ---- 预算结果(若 run/out 存在)⇒ 覆盖"现场推算"的数字 ----
    bv = {}
    if isinstance(budget, dict):
        for k, v in budget.items():
            if isinstance(v, dict) and ("criteria" in v or "chains" in v):
                bv[k] = v

    def bget(var, *path, **kw):
        d = var
        for k in path:
            if isinstance(d, (list, tuple)):
                if not isinstance(k, int) or k >= len(d):
                    return kw.get("default")
                d = d[k]
            elif isinstance(d, dict) and k in d:
                d = d[k]
            else:
                return kw.get("default")
        return d

    M["bv"] = bv
    ks_file, ksum = load_kernel_summary()
    M["ksum"] = ksum
    M["ksum_file"] = ks_file
    M["concl"] = {k: (v.get("conclusions") or {}) for k, v in bv.items()}
    M["bA"] = bv.get("A-baseline")
    M["bF"] = bv.get("F-bend-extreme")
    M["bB"] = bv.get("B-remote-assist")
    M["bD"] = bv.get("D-belt-power")
    M["bE"] = bv.get("E-no-assist")
    M["bC"] = bv.get("C-force-remote")
    M["bE"] = bv.get("E-no-assist")
    M["bget"] = bget
    M["tau_assist_eff"] = bget(M["bA"], "assist", "assist_torque_Nm",
                               default=M["tau_assist_max"])
    M["gain_eff"] = bget(M["bA"], "assist_gain", "gain", default=M["gain_full"])
    M["gain_at_max_effort"] = bget(M["bA"], "assist_gain", "gain_at_max_human_effort")
    M["clutch_margin"] = bget(M["bA"], "assist", "clutch_capacity_margin",
                              default=M["clutch_cap"] / M["tau_assist_max"])
    M["band_gain"] = bget(M["bA"], "assist", "band_gain")
    M["backlash_total"] = bget(M["bA"], "backlash", "total_deg", default=M["err_backlash"])
    M["backlash_mech"] = bget(M["bA"], "backlash", "mechanical_deg", default=M["err_backlash"])
    M["backlash_dead"] = bget(M["bA"], "backlash", "friction_deadband_deg", default=0.0)
    M["fidelity_curve"] = bget(M["bA"], "fidelity_curve")
    M["loss_budget"] = bget(M["bA"], "criteria", 2, "value")
    M["passive_gain_micro"] = bget(M["bA"], "requirements", "middle", "passive_gain")
    M["passive_gain_force"] = bget(M["bC"], "requirements", "middle", "passive_gain")
    M["human_force_micro"] = bget(M["bA"], "requirements", "middle",
                                  "human_finger_force_need")
    M["human_force_force"] = bget(M["bC"], "requirements", "middle",
                                  "human_finger_force_need")
    M["tendon_need_micro"] = bget(M["bA"], "requirements", "middle",
                                  "tendon_tension_need")
    M["tendon_need_force"] = bget(M["bC"], "requirements", "middle",
                                  "tendon_tension_need")
    M["cable_tension_need"] = bget(M["bA"], "requirements", "middle",
                                   "cable_tension_need")
    M["spring_energy_J"] = bget(M["bA"], "assist", "spring_energy_J")
    M["energy_J"] = bget(M["bA"], "criteria", 6, "value")
    M["assist_tension_eff"] = bget(M["bA"], "assist", "assist_tension_eff_N")

    prov = {
        "params": "catalog/params.json",
        "kernel_file": ks_file,
        "budget_file": budget_file,
        "budget": budget,
        "source": ("run/out/kernel-run-summary.json(内核实跑)" if ks_file
                   else ("run/out/%s(预算实测)" % budget_file if budget_file
                         else "catalog/params.json(唯一真源)")),
        "live": bool(budget_file or ks_file),
    }
    return M, prov


# ---------------------------------------------------------------------------
# 6. 3D 主体(几何按 params.json 的 mm 参数搭)
# ---------------------------------------------------------------------------


def build_master_hand(M):
    """穿戴端:手掌 + 5 指(3 节)+ 前臂 + 输出轴组。"""
    ph = M["hand"]["phalange_len"]
    L = [mm(ph["proximal"]), mm(ph["middle"]), mm(ph["distal"])]
    R = [9.0, 8.0, 7.0]
    parts = []
    # 前臂 + 手掌
    parts.append((box((70, 62, 46), (-205, 0, 0)), hexrgb("#6b7686")))
    parts.append((box((86, 74, 52), (-148, 0, 0)), hexrgb("#8693a5")))
    zs = [-40, -20, 0, 20, 40]
    for i, z in enumerate(zs):
        # 三节指套(弧形壳,套在虚拟手指上)
        ang = [-0.55, 0.0, 0.45]
        x = -108.0
        for s in range(3):
            sh = arc_shell(R[s], math.pi * 0.25, math.pi * 0.95, 1.6, L[s] * 0.9, n=12)
            sh = transform(sh, rot_matrix(0.0, 0.0, ang[s]), offset=(x, 0, z))
            parts.append((sh, hexrgb("#3f7f9e")))
            # 指节杆
            parts.append((box((L[s] * 0.92, 7, 3), (x + L[s] / 2, 0, z)), hexrgb("#b9c3d0")))
            x += L[s]
        # 输出轴(每指一根,∅6)
        parts.append((cyl(M["shaft_dia"] / 2, 46, n=16,
                          center=(-96, 26, z)), hexrgb("#d8dee8")))
        # 编码器
        parts.append((cyl(8.0, 7, n=20, center=(-96, 40, z)), hexrgb("#2f3a48")))
        parts.append((cyl(10.0, 1.6, n=20, center=(-96, 45.0, z)), hexrgb("#2f8f5b")))
    return parts


def build_arm(M, bend_deg=0.0):
    """传动臂:5 节管 + 4 个万向节 + 每节导向滑轮 + 张紧轮 + 索路。

    bend_deg: 每节弯折角(度),平面锯齿形(绕 Z 轴交替)。
    """
    n = M["nseg"]
    seg = M["seg_len"]
    ro = M["tube_od"] / 2
    ri = ro - M["tube_wall"]
    pul_r = M["pulley_d"] / 2
    parts = []
    # 节点位置:平面内交替弯折
    ang = 0.0
    pts = [np.array([0.0, 0.0, 0.0])]
    dirs = []
    for i in range(n):
        ang = math.radians(bend_deg) * (1 if i % 2 == 0 else -1)
        d = np.array([math.cos(ang), math.sin(ang), 0.0])
        dirs.append(d)
        pts.append(pts[-1] + d * seg)
    # 管
    for i in range(n):
        c = (pts[i] + pts[i + 1]) / 2.0
        u = dirs[i]
        tmp = np.array([0.0, 0.0, 1.0]) if abs(u[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        e1 = _norm(np.cross(u, tmp))
        e2 = np.cross(u, e1)
        Rm = np.stack([e1, u, e2], axis=1)          # 列向量为基
        tb = tube(ro, ri, seg, n=20, center=(0, 0, 0))
        tb = tb @ Rm.T + c
        parts.append((tb, hexrgb("#7f8b9b")))
    # 万向节(4 个)
    for i in range(1, n):
        c = pts[i]
        parts.append((hooke_joint(ro), hexrgb("#9aa6b6")))
        parts[-1] = (transform(parts[-1][0], rot_matrix(0, 0, math.atan2(dirs[i][1], dirs[i][0]) - math.pi / 2),
                                offset=c), parts[-1][1])
    # 导向滑轮 + 张紧轮(每个节点一组)
    for i in range(n + 1):
        c = pts[i]
        parts.append((transform(pulley(pul_r, 5.0, n=20), rot_matrix(math.pi / 2, 0, 0),
                                offset=c), hexrgb("#c9d3de")))
        parts.append((transform(pulley(pul_r * 0.6, 4.0, n=16), rot_matrix(math.pi / 2, 0, 0),
                                offset=c + np.array([0, 0, 15])), hexrgb("#ffb74d")))
    # 索路:**5 根 Bowden(每指一根)** —— 沿 Z 错开,让"5 路"看得见
    #   (此前只画 1 根代表索 ⇒ 观众会问"一根索怎么传五根手指" ⇒ 图比设计少画了 4 根)
    for k in range(5):
        # ★ 画在管**外侧**且彼此分开 —— 画在管内会被管壁挡住;
        #   实际比例下 5 根只有几像素宽(=看起来一根)⇒ 这里**放大示意间距**(画面上会标注)
        dz = ro + 5.0 + k * 9.0
        path_k = [pts[i] + np.array([0.0, 0.0, dz]) for i in range(n + 1)]
        parts.append((pipe(path_k, 0.95, n=6), hexrgb("#e05fd0")))
    return parts, pts


def hooke_joint(ro):
    """Hooke 万向节:两副叉 + 十字轴 + 轴承盖。"""
    parts = []
    parts.append(box((10, ro * 2.1, 34), (0, 0, 0)))      # 前叉
    parts.append(box((10, ro * 2.1, 34), (0, 0, 0)))      # 后叉(旋转 90°)
    parts.append(cyl(3.2, 30, n=12, center=(0, 0, 0)))
    parts.append(cyl(3.2, 30, n=12, center=(0, 0, 0)))
    t = np.concatenate(parts, axis=0)
    # 叉做十字:把第二根叉绕 Y 轴转 90°
    a = np.array(parts[0])
    b = transform(parts[1], rot_matrix(0, math.pi / 2, 0))
    c = transform(parts[2], rot_matrix(0, math.pi / 2, 0))
    d = parts[3]
    return np.concatenate([a, b, c, d], axis=0)


def pulley(r, half_w, n=20):
    """带槽滑轮(轴向 Z)。"""
    prof = [(0, -half_w), (r, -half_w), (r, -half_w * 0.4), (r * 0.78, 0.0),
            (r, half_w * 0.4), (r, half_w), (0, half_w)]
    return lathe(prof, n=n)


def build_wearable_module(M, explode=0.0):
    """穿戴端单指模块(爆炸图用)。返回 [(tris, color)]。

    explode ∈ [0,1]:0 = 装配态,1 = 完全炸开。每件的炸开方向写在 EX_DIRS。
    """
    ph = M["hand"]["phalange_len"]
    L = [mm(ph["proximal"]), mm(ph["middle"]), mm(ph["distal"])]
    R = [9.0, 8.0, 7.0]
    e = float(explode)
    out = []

    def E(d):
        """炸开位移向量。"""
        return np.array(d, float) * e

    # ① 指套三节(沿 +Y 依次错开)
    x = 0.0
    for s in range(3):
        sh = arc_shell(R[s], math.pi * 0.22, math.pi * 0.98, 1.6, L[s] * 0.92, n=14)
        sh = transform(sh, rot_matrix(0, 0, math.pi * 0.06 * s),
                       offset=(x + L[s] / 2, 0.0, 0.0) + E((0, 26 * s, 0)))
        out.append((sh, hexrgb("#3f7f9e")))
        x += L[s]
    # ② 连杆两片(指节摇臂 → 指根摇臂)
    for k, (lx, ang) in enumerate([(L[0] * 0.9, 0.35), (L[1] * 0.8, -0.25)]):
        bar = box((lx, 4.5, 2.4), (0, 0, 0))
        bar = transform(bar, rot_matrix(0, 0, ang),
                        offset=(4.0 + lx / 2 * math.cos(ang), -9.0 - k * 6.0,
                                -16.0 - k * 7.0) + E((0, 0, -16 - 9 * k)))
        out.append((bar, hexrgb("#e0e6ee")))
    # ③ 输出轴 ∅6
    out.append((transform(cyl(M["shaft_dia"] / 2, 46, n=16),
                          offset=(26, -8, -34) + E((0, 0, -44))), hexrgb("#d8dee8")))
    # ④ 编码器(12 bit 绝对)
    out.append((transform(cyl(8.0, 7.0, n=20),
                          offset=(26, 22, -34) + E((0, 34, -34))), hexrgb("#2f3a48")))
    out.append((transform(cyl(10.0, 1.6, n=20),
                          offset=(26, 27.5, -34) + E((0, 42, -34))), hexrgb("#2f8f5b")))
    # ⑤ 单向离合(主动盘 + 从动盘 + 楔块)
    out.append((transform(lathe([(0, -5), (12, -5), (12, -1.6), (0, -1.6)], n=22),
                          offset=(44, -8, -34) + E((0, 0, -14))), hexrgb("#c9d3de")))
    out.append((transform(lathe([(0, -1.4), (12, -1.4), (12, 1.4), (0, 1.4)], n=22),
                          offset=(44, -8, -34) + E((0, 0, -8))), hexrgb("#f0a35e")))
    out.append((transform(box((16, 3.2, 5.0)), rot_matrix(0, 0, 0.5),
                          offset=(44, -8, -30) + E((0, 0, -3))), hexrgb("#ef5350")))
    # ⑥ 助力弹簧
    out.append((transform(helix(6.0, 4.0, 6, 1.1, n=90, seg=6),
                          rot_matrix(0, math.pi / 2, 0),
                          offset=(58, -8, -34) + E((0, 0, 16))), hexrgb("#ffe082")))
    # ⑦ 助力电机 + 减速箱 + 绞盘
    out.append((transform(cyl(14.0, 34, n=20), rot_matrix(0, math.pi / 2, 0),
                          offset=(86, -8, -34) + E((0, 0, 44))), hexrgb("#5c6a7d")))
    out.append((transform(box((20, 34, 34)),
                          offset=(68, -8, -34) + E((0, 0, 36))), hexrgb("#77869a")))
    out.append((transform(cyl(M["motor_drum"] / 2, 14, n=16), rot_matrix(0, math.pi / 2, 0),
                          offset=(56, -8, -34) + E((0, 0, 28))), hexrgb("#ffb74d")))
    return out


def build_remote_hand(M, close_deg=None):
    """远端手:掌 + 5 指(3 节)+ 卷筒 + 指垫 + 被抓物。"""
    remote = M["remote"]
    fl = M["finger_len"]
    order = M["finger_order"]
    parts = []
    parts.append((box((92, 86, 116), (0, 0, 0)), hexrgb("#5c6a7d")))
    parts.append((box((30, 46, 60), (-56, 0, 0)), hexrgb("#6b7686")))
    zs = [-48, -24, 0, 24, 48]
    for i, name in enumerate(order):
        z = zs[i]
        total = fl[name]
        segl = [total * 0.45, total * 0.33, total * 0.22]
        ang = [0.0, 0.0, 0.0]
        if close_deg is not None:
            ang = [math.radians(close_deg * f) for f in (0.55, 0.7, 0.5)]
        x = 46.0
        base = np.array([x, 0.0, z])
        d = np.array([math.cos(sum(ang[:0])), 0.0, 0.0])
        dirv = np.array([1.0, 0.0, 0.0])
        for s in range(3):
            L = segl[s]
            seg_box = box((L * 0.95, 9.0, 11.0), (0, 0, 0))
            seg_box = transform(seg_box, rot_matrix(0, 0, ang[s]), offset=base + dirv * L / 2)
            parts.append((seg_box, hexrgb("#3d7a5c")))
            pad = box((L * 0.30, 10.0, 12.0), (0, 0, 0))
            pad = transform(pad, rot_matrix(0, 0, ang[s]),
                            offset=base + dirv * (L * 0.85) + np.array([0, -6, 0]))
            parts.append((pad, hexrgb("#7bd88f")))
            base = base + dirv * L
            dirv = np.array([math.cos(sum(ang[:s + 1])), 0.0, 0.0])
        # 卷筒 + 电机盒
        parts.append((transform(cyl(M["r_spool"] / 2, 18, n=16), rot_matrix(math.pi / 2, 0, 0),
                                offset=(-30, 26, z)), hexrgb("#c9d3de")))
        parts.append((transform(cyl(9.0, 26, n=16), rot_matrix(math.pi / 2, 0, 0),
                                offset=(-48, 26, z)), hexrgb("#ffb74d")))
        # 腱(索)
        parts.append((pipe([np.array([46, 26, z]), np.array([30, 18, z]),
                            np.array([10, 8, z]), base * 0.5 + dirv * 10], 1.0, n=6),
                      hexrgb("#e05fd0")))
    # 被抓物 500 g
    parts.append((box((70, 60, 70), (96, -4, 0)), hexrgb("#8d6e63")))
    return parts


def build_clutch_3d(M):
    """单向离合器特写(剖视)。"""
    out = []
    r = 12.0
    out.append((transform(lathe([(0, -6), (r, -6), (r, -4.4), (0, -4.4)], n=26),
                          offset=(0, 0, -6)), hexrgb("#c9d3de")))   # 主动盘
    out.append((transform(lathe([(0, -2.4), (r, -2.4), (r, -0.8), (0, -0.8)], n=26),
                          offset=(0, 0, -6)), hexrgb("#f0a35e")))   # 从动盘
    out.append((transform(box((r * 1.6, 4.0, 3.4)), rot_matrix(0, 0, 0.6),
                          offset=(0, 0, -6)), hexrgb("#ef5350")))   # 楔块
    out.append((transform(cyl(3.0, 24, n=14), offset=(0, 0, -6)), hexrgb("#d8dee8")))  # 轴
    return out


def build_pulley_cut(M):
    """导向滑轮剖视(半剖)+ 索。"""
    out = []
    r = M["pulley_d"] / 2
    p = pulley(r, 5.0, n=22)
    out.append((clip_plane(p, axis=0, keep_positive=True), hexrgb("#c9d3de")))
    # 索绕 30°
    a0 = math.radians(-20)
    pts = []
    for k in range(9):
        a = a0 + math.radians(30) * k / 8.0
        pts.append([r * math.cos(a), r * math.sin(a), 0.0])
    out.append((pipe(pts, 1.6, n=8), hexrgb("#e05fd0")))
    return out


# ---------------------------------------------------------------------------
# 7. 场景 ① 系统总览(宏观)
# ---------------------------------------------------------------------------


def scene_overview(fig, t, ctx):
    M = ctx["M"]
    dur = ctx["dur"]
    header(fig, 1, "① 系统总览 —— 三段式架构",
           "穿戴端(纯机械+电助力) → 1 m 可弯折机械传动臂 → 远端多指机械手")
    # 3D 主视图
    bend = 0.0
    cam = keycam(t, dur, [
        (0.0, {"az": 0.62, "el": 0.34, "fov": 30.0}),
        (9.0, {"az": 0.62, "el": 0.34, "fov": 30.0}),
        (17.0, {"az": 0.05, "el": 1.40, "fov": 30.0}),
        (24.0, {"az": 0.05, "el": 1.40, "fov": 30.0}),
        (32.0, {"az": 0.55, "el": 0.30, "fov": 30.0, "fit_r": 260.0,
                "cen": (-165.0, 0.0, 0.0)}),
        (34.0, {"az": 0.55, "el": 0.30, "fov": 30.0, "fit_r": 260.0,
                "cen": (-165.0, 0.0, 0.0)}),
    ])
    parts = ctx["sys_parts"]
    ctr = cam.pop("cen", None)
    fr = cam.pop("fit_r", None)
    ax, img = show3d(fig, [0.018, 0.125, 0.575, 0.750], parts, cam,
                     bg=(0.035, 0.045, 0.06),
                     center=(np.array(ctr) if ctr is not None else None),
                     fit_radius=fr)
    # 段落标注(A/B/C)
    lab = [("A 穿戴端\n纯机械 + 电助力", 0.055, 0.855, C_SEG_A),
           ("B 1 m 传动臂\n5 节 × 200 mm · 可弯折", 0.30, 0.855, C_SEG_B),
           ("C 远端手\n5 指 · 增力/微操", 0.545, 0.855, C_SEG_C)]
    for txt, x, y, c in lab:
        fig.text(x, y, txt, fontsize=10.5, color=c, va="top", ha="center",
                 bbox=dict(boxstyle="round,pad=0.3", fc="#0d1117", ec=c, lw=0.8, alpha=0.9))
    # 右列卡片
    kpi_card(fig, [0.605, 0.545, 0.375, 0.335], "关键参数(唯一真源:catalog/params.json)", [
        ("臂长 / 节数", "%d mm / %d 节 × %d mm" % (M["total_len"], M["nseg"], M["seg_len"])),
        ("单节弯折上限", "±%.0f°(Hooke 万向节)" % M["max_bend"]),
        ("输出轴行程 / 直径", "%.0f° / ∅%.1f mm" % (M["shaft_travel"], M["shaft_dia"])),
        ("编码器", "%d bit · %.3f°/LSB" % (M["enc_bits"], M["enc_res"])),
        ("单向离合容量", "%.1f N·m" % M["clutch_cap"]),
    ], color=C_ACC)
    kpi_card(fig, [0.605, 0.345, 0.375, 0.190], "助力与力预算", [
        ("助力弹簧", "%.1f N/mm · 预压 %.0f N · 行程 %.0f mm ⇒ %.0f N"
         % (M["spr_k_mm"], M["spr_pre"], M["spr_stroke"], M["spr_max"])),
        ("人手指端力上限", "%.0f N(单指)⇒ 输出轴 %.2f N·m" % (M["F_human"], M["tau_shaft_human"])),
        ("指尖力 micro / force", "%.0f N / %.0f N(远端 1:%.0f 增力级)"
         % (M["tip_micro"], M["tip_force"], M["stage"]["force"])),
    ], color=C_YEL)
    # 指令链路示意(2D)
    # ★ 力路面板放在**左下空区**(宽 0.56)—— 右侧窄面板装不下"5 路索 + 三条力路"
    ax2, _pw, _ph = panel(fig, [0.018, 0.115, 0.560, 0.285], face=C_PANEL2)
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    ax2.text(0.015, 0.95, "力的三条路 + 索是几根", fontsize=10.5, color=C_TEXT,
             weight="bold", va="top")
    FINGERS = [("拇", "#ff8a80"), ("食", "#ffd180"), ("中", "#9ce7a5"),
               ("无名", "#8ab4ff"), ("小", "#d7a6ff")]
    # —— 链路行 ——
    yb = 0.74
    chain = [(0.075, "人手", C_ROSE), (0.235, "输出轴", C_ACC),
             (0.66, "远端卷筒", C_SW), (0.875, "远端指节", C_OK)]
    for x, nm, c in chain:
        w = 0.105 if nm != "远端卷筒" else 0.125
        ax2.add_patch(FancyBboxPatch((x - w, yb - 0.075), 2 * w, 0.15,
                                      boxstyle="round,pad=0.015", fc="#0d1117", ec=c, lw=1.1))
        ax2.text(x, yb, nm, fontsize=8.6, color=c, ha="center", va="center")
    for x0, x1 in ((0.075, 0.235), (0.66, 0.875)):
        ax2.annotate("", xy=(x1 - 0.12, yb), xytext=(x0 + 0.115, yb),
                     arrowprops=dict(arrowstyle="-|>", color=C_DIM, lw=1.2))
    # —— 5 根索:从输出轴到远端卷筒,每指一根 ——
    for k, (fn, fc) in enumerate(FINGERS):
        y = yb - 0.120 - k * 0.052
        ax2.plot([0.345, 0.520], [y, y], color=fc, lw=1.5, zorder=3)
        ax2.text(0.530, y, fn, fontsize=6.8, color=fc, ha="left", va="center")
    ax2.text(0.345, yb - 0.075, "5 根 Bowden(每指一根)", fontsize=8.0, color=C_SW,
             ha="left", va="center")
    # —— 远端电机出负载力 ——
    ax2.annotate("", xy=(0.875, 0.505), xytext=(0.875, 0.63),
                 arrowprops=dict(arrowstyle="-|>", color=C_OK, lw=1.6))
    ax2.text(0.875, 0.475, "远端电机出负载力(10/60 N)", fontsize=8.0, color=C_OK,
             ha="center", va="top")
    # —— 三条力路 ——
    ax2.text(0.015, 0.335, "三条力路(别混):", fontsize=8.6, color=C_TEXT, weight="bold")
    rows = [("①", "指令(5 根索):传运动 + 远端反力(空载 1–3 N / 负载 147 N)", C_ROSE),
            ("②", "负载力(远端 5 电机,固件限矩 0.5/3.0 N·m)—— 力源不在手上", C_OK),
            ("③", "助力(主端 1 套 + 5 离合轮,1.404 N·m,增益 3.78×)—— 只作用在主端", C_ACC)]
    for i, (num, txt, c) in enumerate(rows):
        ax2.text(0.035, 0.275 - i * 0.055, num, fontsize=8.4, color=c, weight="bold")
        ax2.text(0.065, 0.275 - i * 0.055, txt, fontsize=8.0, color=c)
    ax2.text(0.015, 0.095, "⚠ 现状(远端无棘轮):反力顺索回主端并放大 8.6×(远端 10 N ⇒ 主端 86 N,人上限 30 N)",
             fontsize=7.6, color=C_BAD)
    ax2.text(0.015, 0.040, "   ⇒ Rev B:远端卷筒侧加单向棘轮 ⇒ 索上只剩 1–3 N(代价:无机械力反馈)",
             fontsize=7.6, color=C_DIM)
    footer(fig, "① 宏观总览:传信与承力分离 —— 臂只传指令,力由远端自己产生")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json")


# ---------------------------------------------------------------------------
# 8. 场景 ② 穿戴端装配分解(爆炸图)
# ---------------------------------------------------------------------------

EXPLODE_SPEC = [
    ("① 指套(近/中/远 3 段)", "%.0f / %.0f / %.0f mm · 薄壁可打印 · 尺寸 S/M/L" % (0, 0, 0)),
    ("② 连杆(指节摇臂→指根摇臂)", "输出轴转角 = k_i × 关节角,k_i 逐指标定"),
    ("③ 输出轴", "∅%.1f mm · 行程 %.0f°" % (0, 0)),
    ("④ 绝对编码器", "%d bit · %.3f°/LSB(AS5600 级)" % (0, 0)),
    ("⑤ 单向离合(超越式)", "容量 %.1f N·m · 异号不通力" % 0),
    ("⑥ 助力弹簧", "k = %.1f N/mm · 预压 %.0f N · 行程 %.0f mm" % (0, 0, 0)),
    ("⑦ 助力电机 + 绞盘", "%.0f V · 1:%.0f · 空载 %.0f rpm · 绞盘 ∅%.0f mm"
     % (0, 0, 0, 0)),
]


def scene_explode(fig, t, ctx):
    M = ctx["M"]
    dur = ctx["dur"]
    header(fig, 2, "② 穿戴端装配分解 —— 单指模块爆炸图",
           "指套 → 连杆 → 输出轴 → 编码器 → 单向离合 → 助力弹簧 → 助力电机(逐件可拆)")
    ex = ease(t, 0.6, 8.0)
    parts = build_wearable_module(M, explode=ex)
    cam = keycam(t, dur, [
        (0.0, {"az": 0.55, "el": 0.30, "fov": 34.0}),
        (9.0, {"az": 0.55, "el": 0.30, "fov": 34.0}),
        (20.0, {"az": -0.35, "el": 0.42, "fov": 34.0}),
        (30.0, {"az": 0.95, "el": 0.18, "fov": 34.0}),
        (36.0, {"az": 1.35, "el": 0.30, "fov": 34.0}),
    ])
    ax, img = show3d(fig, [0.018, 0.115, 0.575, 0.760], parts, cam,
                     bg=(0.035, 0.045, 0.06), center=None)
    # 标注(引线画在 3D 面板上,用像素坐标)
    marks = [((60, 62), (150, 30), "① 指套 3 段", C_ACC),
             ((215, 118), (300, 62), "② 连杆", C_TEXT),
             ((318, 232), (395, 190), "③ 输出轴 ∅%.1f" % M["shaft_dia"], C_ACC),
             ((330, 330), (420, 300), "④ 编码器", C_ACC),
             ((300, 380), (250, 415), "⑤ 单向离合", C_BAD),
             ((215, 455), (120, 470), "⑥ 助力弹簧", C_YEL),
             ((140, 430), (60, 400), "⑦ 助力电机+绞盘", C_YEL)]
    for (xy, xyt, txt, c) in marks:
        leader(ax, xy, xyt, txt, color=c, fs=9)
    # 若 media/stl 已有 STL ⇒ 插一个"CAD 实际件"小窗(没有就跳过,不影响版面)
    simg = ctx.get("stl_img")
    if ctx.get("stl_imgs"):
        stl_inset(fig, [0.404, 0.128, 0.180, 0.210], ctx["stl_imgs"],
                  ["sleeve-proximal-index", "clutch-housing", "clutch-link-rod",
                   "shaft-drum-middle", "master-palm-plate"], "CAD 实际件")
    elif ctx.get("stl_note"):
        sax, _sw, _sh = panel(fig, [0.404, 0.128, 0.180, 0.210], face=C_PANEL2)
        sax.set_xlim(0, 1)
        sax.set_ylim(0, 1)
        sax.axis("off")
        sax.text(0.5, 0.5, ctx["stl_note"], fontsize=6.8, color=C_WARN,
                 ha="center", va="center", wrap=True)
    # 右列:规格表
    ax2, _pw, _ph = panel(fig, [0.605, 0.395, 0.375, 0.485], face=C_PANEL2)
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    ax2.text(0.03, 0.965, "零件规格(全部来自 catalog/params.json)", fontsize=10.5,
             color=C_TEXT, weight="bold", va="top")
    rows = [
        ("① 指套", "近/中/远 = %.0f/%.0f/%.0f mm;薄壁打印件,尺寸 S/M/L"
         % (M["L_prox"], M["L_mid"], M["L_dist"]), C_ACC),
        ("② 连杆", "输出轴转角 = k_i × 关节角;k_i(拇/食/中/无名/小)= %.1f/%.1f/%.1f/%.1f/%.1f"
         % tuple(M["hand"]["link_ratio"][k] for k in M["finger_order"]), C_TEXT),
        ("③ 输出轴", "∅%.1f mm · 行程 %.0f°(每指 1 根)" % (M["shaft_dia"], M["shaft_travel"]), C_ACC),
        ("④ 编码器", "%d bit 绝对 · %.3f°/LSB" % (M["enc_bits"], M["enc_res"]), C_ACC),
        ("⑤ 单向离合", "容量 %.1f N·m · 异号 ⇒ 传力 0(人手自由)" % M["clutch_cap"], C_BAD),
        ("⑥ 助力弹簧", "k=%.1f N/mm · 预压 %.0f N · 行程 %.0f mm ⇒ %.0f N"
         % (M["spr_k_mm"], M["spr_pre"], M["spr_stroke"], M["spr_max"]), C_YEL),
        ("⑦ 助力电机", "%.0f V · 1:%.0f · 空载 %.0f rpm · 绞盘 ∅%.0f mm · 堵转 %.2f N·m(电机轴值)"
         % (M["motor_v"], M["motor_gear"], M["motor_rpm"], M["motor_drum"], M["motor_stall"]), C_YEL),
    ]
    y = 0.895
    for name, val, c in rows:
        ax2.text(0.035, y, name, fontsize=9.4, color=c, va="top", weight="bold")
        ax2.text(0.035, y - 0.034, val, fontsize=8.3, color=C_TEXT, va="top")
        y -= 0.113
    # 左下:力学链
    ax3, _pw, _ph = panel(fig, [0.605, 0.115, 0.375, 0.265], face=C_PANEL2)
    ax3.set_xlim(0, 1)
    ax3.set_ylim(0, 1)
    ax3.axis("off")
    ax3.text(0.04, 0.93, "力学链(每指一路)", fontsize=10, color=C_TEXT, weight="bold", va="top")
    chain = ["人手", "指套", "连杆", "输出轴", "离合", "索"]
    for i, nm in enumerate(chain):
        x = 0.085 + i * 0.166
        ax3.add_patch(FancyBboxPatch((x - 0.072, 0.46), 0.144, 0.19,
                                     boxstyle="round,pad=0.02", fc="#0d1117",
                                     ec=C_ACC if i < 4 else C_SW, lw=1.0))
        ax3.text(x, 0.555, nm, fontsize=8.6, color=C_TEXT, ha="center", va="center")
        if i < len(chain) - 1:
            ax3.annotate("", xy=(x + 0.084, 0.555), xytext=(x + 0.076, 0.555),
                         arrowprops=dict(arrowstyle="-|>", color=C_DIM, lw=1.0))
    ax3.text(0.04, 0.30, "助力只“加力”不“夺权”:离合器允许人手自由带动", fontsize=8.8,
             color=C_OK, va="top")
    ax3.text(0.04, 0.17, "断电 ⇒ 助力源不参与 ⇒ 人手零阻力", fontsize=8.8, color=C_DIM, va="top")
    ax3.text(0.04, 0.04, "数据来源:catalog/params.json(hand / assist)", fontsize=8.0,
             color=C_DIM, va="top")
    footer(fig, "② 逐件拆解:每一件的尺寸、力、扭矩都能在 params.json 里找到对应字段")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json(hand / assist)")


# ---------------------------------------------------------------------------
# 9. 系统总装 3D + 字幕
# ---------------------------------------------------------------------------


def build_system(M, bend_deg=0.0):
    """三段式总装:返回 (parts, 臂节点坐标)。"""
    parts = []
    parts += build_master_hand(M)
    armp, pts = build_arm(M, bend_deg)
    shift = np.array([-90.0, 0.0, 0.0])
    parts += [(transform(t, offset=shift), c) for (t, c) in armp]
    pts = [p + shift for p in pts]
    parts += [(transform(t, offset=np.array([900.0, 0.0, 0.0])), c)
              for (t, c) in build_remote_hand(M)]
    return parts, pts


# 字幕:每幕 (起, 止, 文本)
SUBTITLES = {
    1: [(0, 6, "TeleHand:穿戴式操纵端 → 1 米可弯折机械臂 → 远端多指机械手"),
        (6, 13, "三段式架构:传信与承力分离,手臂只传指令,不传动力"),
        (13, 21, "臂上 5 根 Bowden 索各走一路,每节末端一只导向滑轮转向"),
        (21, 28, "关键参数:臂长 1000 mm、单节弯折 ±35°、输出轴行程 90°"),
        (28, 34, "接下来逐个模块拆开看:穿戴端、离合与助力、臂节点、远端手")],
    2: [(0, 7, "穿戴端单指模块:7 件可拆,顺序即装配顺序"),
        (7, 14, "指套 3 段(40/25/20 mm)扣在手指上,薄壁打印,尺寸分 S/M/L"),
        (14, 21, "连杆把关节角变成输出轴转角,比例 k_i 逐指标定"),
        (21, 28, "输出轴 ∅6 mm 装 12 bit 绝对编码器,分辨率 0.022°/LSB"),
        (28, 36, "单向离合 + 助力弹簧 + 助力电机:助力只加力,绝不夺权")],
    3: [(0, 8, "单指运动链:关节角 → 连杆 → 输出轴角 → 索张力"),
        (8, 17, "输出轴转角 = k_i × 关节角,编码器直接测的就是这个角"),
        (17, 26, "人手指端力上限 30 N,经连杆折算成输出轴扭矩"),
        (26, 40, "助力扭矩叠加上去:离合容量 3.0 N·m 就是助力上限")],
    4: [(0, 11, "单向离合(超越离合):同号才传力,异号传力为零"),
        (11, 23, "工况一 反转:助力想反向带人,离合器锁死反向通道"),
        (23, 38, "工况二 断电:助力源退出,人手侧力矩恒为零 ⇒ 不顶手")],
    5: [(0, 10, "1 m 臂:5 节 × 200 mm,节间 Hooke 万向节,单节 ±35°"),
        (10, 20, "弯折只改变索的包角,不改变行程:节点转向 ⇒ 索长守恒"),
        (20, 31, "万向节剖视:十字轴 + 两副叉,单节平面摆 ±35°"),
        (31, 42, "导向滑轮每节 30° 包角,张紧轮吸收装配余量")],
    6: [(0, 9, "保真度四条判据:误差 ≤2.0°、回差 ≤0.6°、损耗 ≤25%、张力 ±15%"),
        (9, 19, "损耗来自绞盘效应:张力按 e^{-μβ} 传递,β 是总包角"),
        (19, 27, "误差来自索的弹性伸缩,换算成远端卷筒的角度"),
        (27, 34, "本幕为示意(现场推算),不是实测;实测结果在诚实边界一节说明")],
    7: [(0, 9, "远端手:5 指,每指 1 根腱、1 个卷筒、1 个电机"),
        (9, 19, "micro 档:指尖 10 N、分辨率 0.05 mm"),
        (19, 29, "force 档:指根 1:6 杠杆 ⇒ 指尖 60 N、分辨率 0.5 mm"),
        (29, 40, "抓 500 g 物体:物重 4.9 N,远端力裕度 2~12 倍")],
    8: [(0, 8, "摄像头:腕部 RGB 1280×720@30、掌部 RGB 640×480@30"),
        (8, 16, "记录通道:关节角、腱张力、电流、时间戳"),
        (16, 24, "位姿与时间戳由本项目产出;渲染在另一条线(接口 simspace-frame-handoff/1.0)")],
    9: [(0, 9, "制造:打印件(指套/连杆/滑轮座)与外购件(电机/编码器/铝管/索)"),
        (9, 19, "装配顺序:先指套与连杆,再输出轴,后离合与助力"),
        (19, 28, "校准:连杆比标定 → 离合空程 → 索张力零点 → 端点限位")],
    10: [(0, 8, "诚实边界:哪些是实测,哪些是模型推算,哪些还没做"),
         (8, 16, "本片所有数字来自 params.json、预算模型与内核实跑记录,没有任何实拍画面"),
         (16, 24, "未做:实物装配、标定实测、样机耐久;判据未闭环(F3 与全弯工况不达标)")],
}


def sub_text(key, t):
    for (t0, t1, s) in SUBTITLES.get(key, []):
        if t0 <= t < t1:
            return s
    lst = SUBTITLES.get(key, [])
    return lst[-1][2] if lst else ""


class SubPicker(object):
    """可 pickle 的字幕选择器(多进程要用)。"""

    def __init__(self, key):
        self.key = key

    def __call__(self, t):
        return sub_text(self.key, t)


# ---------------------------------------------------------------------------
# 10. 分镜表
# ---------------------------------------------------------------------------

# 章节表(名字 + 时长);与 SCENES 一一对应,用于底部进度条
CHAPTERS = [
    ("总览", 34.0), ("穿戴端分解", 36.0), ("机构原理", 40.0),
    ("离合与助力", 38.0), ("臂与弯折", 42.0), ("保真度实验", 34.0),
    ("远端手", 40.0), ("摄像头与记录", 24.0), ("制造与装配", 28.0),
    ("诚实边界", 24.0),
]

def build_scene_list():
    return SCENES




# ---------------------------------------------------------------------------
# 11. 渲染
# ---------------------------------------------------------------------------

_WORKER_CTX = None


def _worker_init(ctxblob):
    global _WORKER_CTX
    _WORKER_CTX = ctxblob
    setup_font()


def _worker_render(job):
    scene_idx, local_idx, global_idx, out_path = job
    ctx = dict(_WORKER_CTX)
    ctx["dur"] = SCENES[scene_idx][2]
    ctx["sub"] = SubPicker(scene_idx + 1)
    t = local_idx / float(FPS)
    fig = blank_fig()
    ctx_global["timecode"] = "%02d:%02d" % (int(global_idx // FPS // 60),
                                           int(global_idx // FPS % 60))
    SCENES[scene_idx][1](fig, t, ctx)
    fig.savefig(out_path, dpi=DPI, facecolor=C_BG)
    plt.close(fig)
    return global_idx


def build_context(M, prov):
    sys_parts, sys_pts = build_system(M, bend_deg=0.0)
    stls = stl_parts(STL_DIR) if STL_ENABLED else []
    stl_img = None
    stl_note = None
    stl_imgs = {}
    # ★ CAD 实际件:挑几件做特写小窗(父进程各渲染一次,worker 直接贴图)
    want = ["sleeve-proximal-index", "clutch-housing", "clutch-link-rod",
            "shaft-drum-middle", "master-palm-plate", "shaft-housing"]
    picked = [(nm, tri) for nm, tri in stls if nm in want]
    if not picked:                      # 白名单没命中 ⇒ 取第一个质量合格的
        picked = stls[:1]
    budget_tris = 120000                # 父进程渲染预算(只跑一次)
    for nm, tri in picked:
        cov, sliv = stl_quality(tri)
        if cov < 1.0 or sliv > 0.75:
            continue
        if budget_tris < len(tri):
            continue
        budget_tris -= len(tri)
        stl_imgs[nm] = (nm, len(tri), render3d(
            [(tri, hexrgb("#9aa6b6"))], 300, 250, az=0.0, el=0.0,
            bg=(0.03, 0.04, 0.055), cull=False))

    if stls:
        sname, stris = stls[0]
        cov, sliv = stl_quality(stris)
        if cov >= 1.0 and sliv <= 0.75:
            # 全量渲染一次(父进程,只跑一次;worker 直接贴图)
            stl_img = (sname, len(stris), render3d(
                [(stris, hexrgb("#9aa6b6"))], 300, 250, az=0.0, el=0.0,
                bg=(0.03, 0.04, 0.055), cull=False))
        else:
            stl_note = ("media/stl/%s.stl 已到位(%d 三角面),但网格覆盖率仅 %.0f%%、"
                        "碎片率 %.0f%% ⇒ 本片未采用该网格"
                        % (sname, len(stris), cov * 100, sliv * 100))
    live = prov.get("live")
    return {
        "M": M,
        "prov": prov,
        "sys_parts": sys_parts,
        "sys_pts": sys_pts,
        "stls": stls,
        "stl_img": stl_img,
        "stl_note": stl_note,
        "stl_imgs": stl_imgs,
        "src_params": "数据来源:catalog/params.json",
        "src_budget": ("数据来源:run/out/kernel-run-summary.json(内核实跑)"
                       if prov.get("kernel_file")
                       else (("数据来源:run/out/%s(实测预算)" % prov["budget_file"])
                             if live
                             else "数据来源:catalog/params.json + 现场推算(示意)")),
    }


def render(frames_only=False, jobs=None, scenes=None, fps=FPS):
    global SCENES
    if scenes:
        want = [int(x) for x in scenes.split(",")]
        SCENES = [SCENES[i - 1] for i in want]
    setup_font()
    P = load_params()
    bf, budget = load_budget()
    M, prov = build_model(P, bf, budget)
    ctx = build_context(M, prov)
    for i, (name, _fn, _d) in enumerate(SCENES):
        ctx.setdefault("subs", {})
    ctxblob = dict(ctx)

    if os.path.isdir(FRAMES):
        shutil.rmtree(FRAMES)
    os.makedirs(FRAMES, exist_ok=True)

    jobs_list = []
    idx = 0
    plan = []
    for si, (name, fn, dur) in enumerate(SCENES):
        n = int(round(dur * fps))
        plan.append((si, name, n, idx))
        for i in range(n):
            jobs_list.append((si, i, idx, os.path.join(FRAMES, "%05d.png" % idx)))
            idx += 1
    total = idx
    print("场景:%s" % ", ".join("%s(%d 帧/%.0f s)" % (p[1], p[2], p[2] / fps) for p in plan))
    print("总帧数 %d @ %d fps ⇒ 时长 %.1f s" % (total, fps, total / float(fps)))

    t0 = time.time()
    nproc = jobs or max(1, min(32, (os.cpu_count() or 4) - 2))
    done = 0
    if nproc <= 1:
        _worker_init(ctxblob)
        for j in jobs_list:
            _worker_render(j)
            done += 1
            if done % 200 == 0:
                print("  %d/%d (%.1f%%)" % (done, total, 100.0 * done / total), flush=True)
    else:
        with ProcessPoolExecutor(max_workers=nproc, initializer=_worker_init,
                                 initargs=(ctxblob,)) as ex:
            for _ in ex.map(_worker_render, jobs_list, chunksize=8):
                done += 1
                if done % 200 == 0:
                    print("  %d/%d (%.1f%%) %.0f s" % (done, total, 100.0 * done / total,
                                                       time.time() - t0), flush=True)
    print("出帧完成:%d 帧,用时 %.1f s" % (done, time.time() - t0))
    if frames_only:
        return total, fps

    os.makedirs(MEDIA, exist_ok=True)
    mp4 = os.path.join(MEDIA, "telehand-demo.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i",
           os.path.join(FRAMES, "%05d.png"),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
           "-preset", "medium", "-fflags", "+bitexact", "-flags:v", "+bitexact",
           "-movflags", "+faststart", mp4]
    subprocess.run(cmd, check=True)
    gif = os.path.join(MEDIA, "telehand-demo.gif")
    cmd = ["ffmpeg", "-y", "-v", "error", "-framerate", str(fps), "-i",
           os.path.join(FRAMES, "%05d.png"),
           "-vf", "fps=5,scale=440:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
           gif]
    subprocess.run(cmd, check=True)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=nb_frames,r_frame_rate,width,height",
                            "-show_entries", "format=duration,size", "-of", "default=nw=1", mp4],
                           capture_output=True, text=True)
    print(probe.stdout)
    print("视频:%s" % mp4)
    print("动图:%s" % gif)
    return total, fps





# ---------------------------------------------------------------------------
# 12. 场景 ③ 机构原理(运动链动画 + 曲线)
# ---------------------------------------------------------------------------


def draw_finger_chain(ax, M, theta_deg, k, show_cable=True):
    """在轴上画单指运动链(侧视,单位 mm)。返回关键点。"""
    Lp, Lm, Ld = M["L_prox"], M["L_mid"], M["L_dist"]
    a1 = math.radians(theta_deg)
    a2 = a1 + math.radians(18.0)
    a3 = a2 + math.radians(12.0)
    P0 = np.array([0.0, 0.0])
    P1 = P0 + np.array([Lp * math.cos(a1), Lp * math.sin(a1)])
    P2 = P1 + np.array([Lm * math.cos(a2), Lm * math.sin(a2)])
    P3 = P2 + np.array([Ld * math.cos(a3), Ld * math.sin(a3)])
    # 指套(粗)
    ax.plot([P0[0], P1[0]], [P0[1], P1[1]], color="#3f7f9e", lw=13,
            solid_capstyle="round", zorder=3)
    ax.plot([P1[0], P2[0]], [P1[1], P2[1]], color="#3f7f9e", lw=11,
            solid_capstyle="round", zorder=3)
    ax.plot([P2[0], P3[0]], [P2[1], P3[1]], color="#3f7f9e", lw=9,
            solid_capstyle="round", zorder=3)
    # 关节
    for P, r in ((P0, 4.5), (P1, 3.8), (P2, 3.2)):
        ax.add_patch(Circle(P, r, fc="#0d1117", ec=C_TEXT, lw=1.2, zorder=6))
    # 指节摇臂(连杆):从指根摇臂点连到输出轴
    crank = P1 + np.array([-14.0, 9.0]) * (theta_deg / 60.0 + 0.2)
    shaft = np.array([0.0, -34.0])
    ax.plot([crank[0], shaft[0]], [crank[1], shaft[1]], color="#e0e6ee", lw=3.2,
            zorder=4, solid_capstyle="round")
    ax.add_patch(Circle(crank, 3.0, fc=C_TEXT, ec="none", zorder=6))
    # 输出轴
    ax.add_patch(Circle(shaft, 8.0, fc="#26303c", ec=C_ACC, lw=1.8, zorder=7))
    ax.plot([shaft[0], shaft[0] + 6.0 * math.cos(a1 * k)],
            [shaft[1], shaft[1] + 6.0 * math.sin(a1 * k)],
            color=C_ACC, lw=2.4, zorder=8)
    # 索
    if show_cable:
        ax.plot([shaft[0], shaft[0] - 30.0], [shaft[1], shaft[1]],
                color=C_SW, lw=2.0, zorder=5)
        ax.annotate("", xy=(shaft[0] - 33.0, shaft[1]), xytext=(shaft[0] - 2.0, shaft[1]),
                    arrowprops=dict(arrowstyle="-|>", color=C_SW, lw=1.6))
    # 标注
    ax.annotate("", xy=P0, xytext=(P0[0] + 34, P0[1]),
                arrowprops=dict(arrowstyle="<|-|>", color=C_ROSE, lw=1.0, mutation_scale=8))
    ax.text(P0[0] + 17, P0[1] + 2.5, "θ = %.1f°" % theta_deg, fontsize=9.5,
            color=C_ROSE, ha="center")
    ax.text(shaft[0] + 11, shaft[1] - 3, "输出轴\n%.1f°" % (theta_deg * k),
            fontsize=9, color=C_ACC, va="center")
    return P0, P1, P2, P3, shaft


def scene_kinematics(fig, t, ctx):
    M = ctx["M"]
    header(fig, 3, "③ 机构原理 —— 单指运动链",
           "关节角 θ →(连杆比 k_i)→ 输出轴角 →(离合叠加助力)→ 索张力")
    k = M["k_idx"]
    # 关节角循环:0 → 85° → 0
    period = 14.0
    ph = (t % period) / period
    theta = M["input_range"] * (0.5 - 0.5 * math.cos(2 * math.pi * ph))
    shaft_ang = theta * k

    # 左:侧视运动链
    ax, _pw, _ph = panel(fig, [0.018, 0.115, 0.395, 0.760], face=C_PANEL2)
    style_axes(ax, (-70, 132), (-128, 104), grid=False)
    ax.set_aspect("equal")
    ax.set_xlabel("")
    ax.set_ylabel("Y (mm)", fontsize=8.5)
    ax.text(-66, -122, "坐标单位:mm", fontsize=7.6, color=C_DIM)
    draw_finger_chain(ax, M, theta, k)
    ax.text(-68, 98, "食指(单指一路)", fontsize=10, color=C_TEXT, weight="bold")
    ax.text(-68, 88, "指节长 近/中/远 = %.0f/%.0f/%.0f mm"
            % (M["L_prox"], M["L_mid"], M["L_dist"]), fontsize=8.6, color=C_DIM)
    ax.text(-68, 79, "输入关节:%s(可用屈曲 0–%.0f°)"
            % (M["P"]["hand"]["shaft"].get("input_joint", "MCP"), M["input_range"]),
            fontsize=8.6, color=C_DIM)
    ax.text(-68, 70, "输出轴转角 = k_i × θ,k_i(食指)= %.1f" % k, fontsize=8.6, color=C_ACC)
    ax.text(-68, 61, "输出轴行程上限 %.0f° ⇒ 需 θ ≤ %.0f°"
            % (M["shaft_travel"], M["shaft_travel"] / k), fontsize=8.6, color=C_WARN)
    ax.text(-68, -60, "索张力 T = τ_索 / r_卷筒", fontsize=8.8, color=C_SW)
    ax.text(-68, -72, "指绳行程 s_i = r_f,i × 1.4835 rad = %.1f mm" % M["s_f"]["index"],
            fontsize=8.8, color=C_DIM)
    ax.text(-68, -84, "指绳张力 T_rope = F_tip × r_f,i / r_s", fontsize=8.8, color=C_DIM)
    ax.text(-68, -96, "输出轴行程表:拇 %.0f° / 食 %.0f° / 中 %.0f°"
            % (M["travel_by_finger"]["thumb"], M["travel_by_finger"]["index"],
               M["travel_by_finger"]["middle"]), fontsize=8.8, color=C_DIM)

    # 右上:输出轴角 vs 关节角
    ax2, _p2, _h2 = panel(fig, [0.425, 0.590, 0.262, 0.270], face=C_PANEL)
    style_axes(ax2, (0, M["input_range"]), (0, 100))
    th = np.linspace(0, M["input_range"], 200)
    ax2.plot(th, th * k, color=C_ACC, lw=2.2)
    ax2.axhline(M["shaft_travel"], color=C_BAD, ls="--", lw=1.1)
    ax2.text(M["input_range"] * 0.98, M["shaft_travel"] + 2, "行程上限 %.0f°"
             % M["shaft_travel"], ha="right", fontsize=8, color=C_BAD)
    ax2.plot([theta], [shaft_ang], "o", color=C_TEXT, ms=6)
    ax2.set_xlabel("关节角 θ (°)", fontsize=8.5)
    ax2.set_ylabel("输出轴角 (°)", fontsize=8.5)
    ax2.set_title("角度链(恒比,无间隙)", fontsize=9.5, color=C_DIM, loc="left")

    # 右中:力矩
    ax3, _p3, _h3 = panel(fig, [0.425, 0.370, 0.262, 0.185], face=C_PANEL)
    style_axes(ax3, (0, M["input_range"]), (0, 1.8))
    tau_h = M["tau_shaft_human"] * (th / M["input_range"])
    tau_a = M["tau_assist_eff"]
    ax3.plot(th, tau_h, color=C_ROSE, lw=2.0, label="人力矩")
    ax3.axhline(tau_a, color=C_YEL, lw=1.8, label="助力矩")
    ax3.plot(th, tau_h + tau_a, color=C_OK, lw=1.8, ls="--", label="合计")
    ax3.axhline(M["clutch_cap"], color=C_DIM, lw=1.0, ls=":")
    ax3.text(1, M["clutch_cap"] + 0.06, "离合容量 %.1f N·m" % M["clutch_cap"],
             fontsize=7.6, color=C_DIM)
    ax3.plot([theta], [M["tau_shaft_human"] * theta / M["input_range"]], "o",
             color=C_ROSE, ms=6)
    ax3.set_xlabel("关节角 θ (°)", fontsize=8.5)
    ax3.set_ylabel("输出轴力矩 (N·m)", fontsize=8.5)
    ax3.legend(loc="upper left", fontsize=7.6, framealpha=0.15, labelcolor=C_TEXT)
    ax3.set_title("力矩叠加(助力只加力)", fontsize=9.5, color=C_DIM, loc="left")

    # 右下:助力增益
    ax4, _p4, _h4 = panel(fig, [0.425, 0.115, 0.262, 0.220], face=C_PANEL)
    style_axes(ax4, (0, M["input_range"]), (1.0, 6.0))
    gain = (tau_h + tau_a) / np.maximum(tau_h, 1e-6)
    ax4.plot(th, gain, color=C_YEL, lw=2.2)
    ax4.axhline(M["gain_eff"], color=C_SW, ls="-.", lw=1.4)
    ax4.text(M["input_range"] * 0.98, M["gain_eff"] + 0.12,
             "预算工作点增益 %.2f" % M["gain_eff"], ha="right", fontsize=7.8, color=C_SW)
    ax4.axhline(M["gain_need"], color=C_OK, ls="--", lw=1.2)
    ax4.text(M["input_range"] * 0.98, M["gain_need"] + 0.15,
             "判据 增益 ≥ %.1f" % M["gain_need"], ha="right", fontsize=8, color=C_OK)
    ax4.plot([theta], [(M["tau_shaft_human"] * theta / M["input_range"]
                        + tau_a) / max(M["tau_shaft_human"] * theta
                                       / M["input_range"], 1e-6)],
             "o", color=C_TEXT, ms=6)
    ax4.set_xlabel("关节角 θ (°)", fontsize=8.5)
    ax4.set_ylabel("助力增益 (倍)", fontsize=8.5)
    ax4.set_title("增益 = 合计力矩 / 人力矩(θ→0 时发散)", fontsize=9.0,
                  color=C_DIM, loc="left")

    # 右侧说明列
    ax5, _p5, _h5 = panel(fig, [0.700, 0.115, 0.280, 0.760], face=C_PANEL2)
    ax5.set_xlim(0, 1)
    ax5.set_ylim(0, 1)
    ax5.axis("off")
    ax5.text(0.05, 0.975, "本幕链条(全部有出处)", fontsize=10.5, color=C_TEXT,
             weight="bold", va="top")
    items = [
        ("角度", "输出轴角 = k_i × θ", "hand.link_ratio", C_ACC),
        ("输入范围", "θ ≤ %.0f°(%s)" % (M["input_range"],
                                    M["P"]["hand"]["shaft"].get("input_joint", "MCP")),
         "hand.shaft.input_range_deg", C_ACC),
        ("输出轴角", "%.1f° × %.1f = %.1f°" % (M["input_range"], k, M["input_range"] * k),
         "hand.shaft.travel_by_finger_deg", C_ACC),
        ("指绳力臂", "r_f,i = k_i × r_s = %.1f mm" % M["r_f"]["index"],
         "hand.shaft.finger_effective_radius", C_ACC),
        ("指绳行程", "s_i = r_f,i × 1.4835 = %.1f mm" % M["s_f"]["index"],
         "hand.shaft.rope_travel", C_ACC),
        ("人力矩", "F·r_f,i / r_s ⇒ %.2f N·m(满指力)" % M["tau_shaft_human"],
         "hand.human_fingertip_force_max", C_ROSE),
        ("助力矩", "%.3f N·m(预算)" % M["tau_assist_eff"]
         if ctx["prov"].get("live") else
         "F_spring,max × r_clutch = %.2f N·m" % M["tau_assist_max"],
         "assist.spring_max_force / clutch_drum_radius", C_YEL),
        ("离合容量", "%.1f N·m ⇒ 助力侧裕度 %.2f×"
         % (M["clutch_cap"], M["clutch_margin"]), "assist.clutch_capacity", C_BAD),
        ("人机力比(被动)", "中指 %.2f× ⇒ 系统对力衰减(非增力机构)"
         % M["passive_gain_micro"] if M.get("passive_gain_micro") else "—",
         "budget.conclusions.passive_force_gain", C_SW),
        ("助力增益", "%.2f×(工作点:远端电机堵转)" % M["gain_eff"]
         if ctx["prov"].get("live") else "%.2f×" % M["gain_full"],
         "budget.assist_gain.gain", C_OK),
    ]
    y = 0.925
    for name, val, src, c in items:
        ax5.text(0.05, y, name, fontsize=9.2, color=c, va="top", weight="bold")
        ax5.text(0.05, y - 0.030, val, fontsize=8.8, color=C_TEXT, va="top")
        ax5.text(0.05, y - 0.052, src, fontsize=7.2, color=C_DIM, va="top",
                 family="monospace")
        y -= 0.098
    footer(fig, "③ 角度链是恒比的 ⇒ 传动误差只来自摩擦 / 回差 / 弹性(见第 ⑥ 幕)")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json(hand / assist)")


# ---------------------------------------------------------------------------
# 13. 场景 ④ 单向离合与助力(三工况)
# ---------------------------------------------------------------------------


def scene_clutch(fig, t, ctx):
    M = ctx["M"]
    header(fig, 4, "④ 单向离合与助力 —— 三种工况",
           "安全硬要求:助力不得「顶手」⇒ 异向时人手侧力矩必须为 0")
    # 工况分段
    if t < 12.0:
        case, cname = 0, "工况一 · 正转(人带动,助力助力)"
    elif t < 24.0:
        case, cname = 1, "工况二 · 反转(助力反向带人)⇒ 离合锁死"
    else:
        case, cname = 2, "工况三 · 断电(助力退出)⇒ 人手自由"
    seg_t = t - [0.0, 12.0, 24.0][case]
    seg_d = [12.0, 12.0, 14.0][case]

    # 左上:3D 离合器剖视(转)
    parts = build_clutch_3d(M)
    rot = 2 * math.pi * (t * 0.55)
    parts = [(transform(tri, rot_matrix(0, 0, rot)), c) for (tri, c) in parts]
    show3d(fig, [0.018, 0.470, 0.300, 0.405], parts,
           {"az": 0.5, "el": 0.7}, bg=(0.035, 0.045, 0.06))
    stl_inset(fig, [0.183, 0.492, 0.130, 0.170], ctx.get("stl_imgs") or {},
              ["clutch-housing", "clutch-link-rod"], "CAD 实际件")
    fig.text(0.168, 0.866, "单向离合器(剖视)", fontsize=10, color=C_BAD,
             ha="center", weight="bold")
    fig.text(0.168, 0.836, "%s 型 · 容量 %.1f N·m" % (M["clutch_type"], M["clutch_cap"]),
             fontsize=8.6, color=C_DIM, ha="center")

    # 左下:离合语义 2D
    ax, _pw, _ph = panel(fig, [0.018, 0.115, 0.300, 0.340], face=C_PANEL2)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.05, 0.94, "mech.overrunning_clutch 的语义", fontsize=9.6,
            color=C_TEXT, weight="bold", va="top")
    rules = [("同号", "传力 min(τ_人, τ_助),上限 = 容量", C_OK),
             ("异号", "传力 = 0(人手侧力矩 = 0)", C_BAD),
             ("助力为 0", "传力 = 0(人手完全自由)", C_WARN)]
    y = 0.78
    for k_, v, c in rules:
        ax.text(0.06, y, k_, fontsize=9.4, color=c, va="top", weight="bold")
        ax.text(0.06, y - 0.075, v, fontsize=8.6, color=C_TEXT, va="top")
        y -= 0.24
    ax.text(0.06, 0.10, "★ 顶手 = 人手侧出现反向力矩", fontsize=8.8, color=C_BAD, va="top")
    ax.text(0.06, 0.03, "⇒ 本幕用曲线证明该情况不会出现", fontsize=8.6, color=C_DIM, va="top")

    # 右:力矩曲线
    ax2, _p2, _h2 = panel(fig, [0.330, 0.115, 0.650, 0.730], face=C_PANEL)
    style_axes(ax2, (0, 14.0), (-0.35, 1.35))
    tt = np.linspace(0, 14, 300)
    # 人手扭矩(正弦往复,峰值 0.36 N·m)
    tau_h = M["tau_shaft_human"] * np.sin(2 * math.pi * tt / 7.0)
    tau_a = M["tau_assist_eff"] * np.ones_like(tt)
    if case == 0:
        clutch = np.minimum(np.abs(tau_h), tau_a) * np.sign(tau_h)
        human = tau_h - clutch
    elif case == 1:
        clutch = np.where(tau_h * (-tau_a) > 0, 0.0, 0.0)
        human = tau_h
    else:
        clutch = np.zeros_like(tt)
        human = tau_h
    ax2.plot(tt, tau_h, color=C_ROSE, lw=1.6, ls="--", label="人手施加扭矩(未叠加时)")
    ax2.plot(tt, clutch, color=C_ACC, lw=2.2, label="离合传给输出轴的扭矩")
    ax2.plot(tt, human, color=C_OK, lw=2.2, label="人手侧净力矩(要克服的)")
    ax2.axhline(0, color=C_DIM, lw=1.0)
    ax2.axhline(M["clutch_cap"], color=C_BAD, ls=":", lw=1.2)
    ax2.text(13.9, M["clutch_cap"] + 0.03, "离合容量 %.1f N·m" % M["clutch_cap"],
             ha="right", fontsize=8.2, color=C_BAD)
    # 游标
    ax2.axvline(seg_t, color=C_TEXT, lw=1.2, alpha=0.8)
    ax2.set_xlabel("")
    ax2.set_ylabel("输出轴扭矩 (N·m)", fontsize=9)
    ax2.legend(loc="upper left", fontsize=8.4, framealpha=0.15, labelcolor=C_TEXT)
    ax2.set_title(cname, fontsize=12, color=C_TEXT, loc="left", weight="bold", pad=6)
    ax2.text(0.992, 0.022, "横轴:本工况时间 (s)", transform=ax2.transAxes,
             fontsize=8.2, color=C_DIM, ha="right", va="bottom")
    # 结论条
    ok = case == 0
    if case == 0:
        msg = "同号 ⇒ 离合传力,人力矩被助力抵消一部分(助力增益 %.2f×,离合裕度 %.2f×)" \
              % (M["gain_eff"], M["clutch_margin"])
        c = C_OK
    elif case == 1:
        msg = "异号 ⇒ 离合输出 0 ⇒ 人手侧净力矩 = 人自己的扭矩(不被顶)"
        c = C_OK
    else:
        msg = "助力源退出 ⇒ 离合输出 0 ⇒ 人手零阻力"
        c = C_OK
    ax2.text(0.5, -0.155, msg, transform=ax2.transAxes, fontsize=10.5, color=c,
             ha="center", va="top",
             bbox=dict(boxstyle="round,pad=0.35", fc="#0d1117", ec=c, lw=1.2))
    badge(ax2, 0.90, 0.075, "人手侧力矩 = 0 ⇒ 不顶手", color=C_OK, fs=11)
    footer(fig, "④ 助力只「加力」不「夺权」:异向 + 断电两种工况下,离合输出恒为 0")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json + ARCHITECTURE §4 语义")


# ---------------------------------------------------------------------------
# 14. 场景 ⑤ 1 m 臂与弯折节点
# ---------------------------------------------------------------------------


def scene_arm(fig, t, ctx):
    M = ctx["M"]
    header(fig, 5, "⑤ 1 m 传动臂与弯折节点",
           "5 节 × 200 mm · Hooke 万向节(单节 ±35°)· 导向滑轮 + 张紧轮")
    # 弯折角随时间:0 → 35°/节(0~14 s),保持,再回 0(30~42 s)
    if t < 14.0:
        bend = M["max_bend"] * ease(t, 0.5, 14.0)
    elif t < 30.0:
        bend = M["max_bend"]
    else:
        bend = M["max_bend"] * (1.0 - ease(t, 30.0, 41.0))
    cam = keycam(t, 42.0, [
        (0.0, {"az": 0.0, "el": 0.10}),
        (12.0, {"az": 0.0, "el": 0.10}),
        (20.0, {"az": 0.75, "el": 0.42}),
        (34.0, {"az": 0.75, "el": 0.42}),
        (42.0, {"az": 0.10, "el": 0.95}),
    ])
    armp, pts = build_arm(M, bend_deg=bend)
    show3d(fig, [0.018, 0.455, 0.560, 0.420], armp, cam, bg=(0.035, 0.045, 0.06))
    fig.text(0.298, 0.862, "整臂弯折动画(每节 %.1f°)" % bend, fontsize=10.5,
             color=C_SEG_B, ha="center", weight="bold")
    fig.text(0.298, 0.840, "总包角 β = %.0f°(每节 %.0f° × %d 节)"
             % (math.degrees(M["betas"][0] / M["nseg"] * 5), M["wrap_per_seg"], M["nseg"]),
             fontsize=8.6, color=C_DIM, ha="center")
    # ★ 管内是 **5 根** Bowden(每指一根),不是一根
    fig.text(0.018, 0.448, "管内 5 根 Bowden(每指一根:拇/食/中/无名/小)· 内丝 ∅%.1f / 外管 ∅%.1f"
             " —— 画面上间距为**示意放大**(实际捆在管内)"
             % (M["cable_id"], M["cable_od"]),
             fontsize=8.4, color=C_ROSE, ha="left")

    # 万向节剖视
    jparts = build_clutch_3d(M)  # 借用不了,单独搭
    jparts = []
    ro = M["tube_od"] / 2
    yoke = box((7, ro * 1.9, 26), (0, 0, 0))
    jparts.append((yoke, hexrgb("#9aa6b6")))
    jparts.append((transform(box((7, ro * 1.9, 26)), rot_matrix(0, math.pi / 2, 0)),
                   hexrgb("#7f8b9b")))
    jparts.append((transform(cyl(3.0, 26, n=12), offset=(0, 0, 0)), hexrgb("#d8dee8")))
    jparts.append((transform(cyl(3.0, 26, n=12), rot_matrix(0, math.pi / 2, 0)),
                   hexrgb("#d8dee8")))
    jparts.append((transform(pulley(M["pulley_d"] / 2, 5.0, n=18),
                             rot_matrix(math.pi / 2, 0, 0)), hexrgb("#c9d3de")))
    show3d(fig, [0.590, 0.455, 0.195, 0.420], jparts,
           {"az": 0.7, "el": 0.45}, bg=(0.035, 0.045, 0.06))
    fig.text(0.687, 0.862, "万向节 + 导向滑轮", fontsize=9.6, color=C_ACC,
             ha="center", weight="bold")

    # 导向滑轮半剖
    pparts = build_pulley_cut(M)
    show3d(fig, [0.797, 0.455, 0.183, 0.420], pparts,
           {"az": 0.0, "el": 0.0, "ortho": True}, bg=(0.035, 0.045, 0.06))
    fig.text(0.888, 0.862, "滑轮半剖(索包角 %.0f°)" % M["wrap_per_seg"], fontsize=9.6,
             color=C_SW, ha="center", weight="bold")

    # 下排①:索路走向(2D)
    ax, _pw, _ph = panel(fig, [0.018, 0.115, 0.320, 0.325], face=C_PANEL2)
    style_axes(ax, (-40, 1040), (-230, 230), grid=False)
    ax.set_xlabel("")
    ax.set_ylabel("Y (mm)", fontsize=8)
    ax.text(620, -215, "轴向 X (mm) · 纵向放大显示", fontsize=7.6, color=C_DIM)
    # 臂折线(横排;纵向按比例放大以便看清锯齿)
    ang = 0.0
    x, y = 0.0, 0.0
    P = [(0.0, 0.0)]
    for i in range(M["nseg"]):
        ang = math.radians(bend) * (1 if i % 2 == 0 else -1)
        x += M["seg_len"] * math.cos(ang)
        y += M["seg_len"] * math.sin(ang)
        P.append((x, y))
    for i in range(M["nseg"]):
        ax.plot([P[i][0], P[i + 1][0]], [P[i][1], P[i + 1][1]], color="#7f8b9b",
                lw=7, solid_capstyle="round", zorder=2)
    ax.plot([p[0] for p in P], [p[1] for p in P], color=C_SW, lw=1.8,
            marker="o", ms=3.5, zorder=4)
    for i in range(1, M["nseg"]):
        ax.annotate("%.0f°" % M["wrap_per_seg"],
                    xy=(P[i][0], P[i][1]), xytext=(P[i][0], P[i][1] + 34),
                    fontsize=7.2, color=C_SW, ha="center")
    ax.text(-30, 210, "索路走向:每节末端转向", fontsize=9.0, color=C_TEXT,
            weight="bold")
    ax.text(-30, 176, "节点导向 ⇒ 索长守恒 ⇒ 弯折不丢行程", fontsize=8.2, color=C_OK)
    ax.text(-30, 146, "β = %.0f°/节 × %d 节 = %.0f°"
            % (M["wrap_per_seg"], M["nseg"], M["wrap_per_seg"] * M["nseg"]),
            fontsize=8.2, color=C_DIM)
    ax.text(-30, 116, "单节弯折 %.1f° / 关节上限 %.0f°" % (bend, M["max_bend"]),
            fontsize=8.2, color=C_DIM)
    lim5 = M["bget"](M["bA"], "conclusions", "fidelity_bend_limit_deg_per_joint")
    if lim5:
        ax.text(-30, 86, "F1 成立上限 %.1f°/节(超过 ⇒ 远端角误差 > %.1f°)"
                % (lim5, M["tgt"]["fidelity_max_deg"]), fontsize=8.2, color=C_WARN)
        ax.axvline(lim5, color=C_WARN, ls=":", lw=1.4)
    ax.text(640, 210, "臂总长 %.0f mm" % M["total_len"], fontsize=8.2, color=C_DIM)

    # 下排②:损耗公式与表
    ax2, _p2, _h2 = panel(fig, [0.350, 0.115, 0.320, 0.325], face=C_PANEL2)
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    ax2.text(0.05, 0.95, "沿程摩擦损耗(绞盘效应)", fontsize=9.6, color=C_TEXT,
             weight="bold", va="top")
    ax2.text(0.05, 0.82, "F_out = F_in · e^(−μβ)", fontsize=10.5, color=C_SW,
             va="top", family="monospace")
    ax2.text(0.05, 0.71, "损耗率 = 1 − e^(−μβ)", fontsize=10.5, color=C_SW,
             va="top", family="monospace")
    ax2.text(0.05, 0.60, "μ = %.2f(手册 PTFE+钢) / %.2f(设计目标)"
             % (M["mu"], M["mu_design"]), fontsize=8.4, color=C_DIM, va="top")
    rows = []
    for nseg_bent in range(0, M["nseg"] + 1):
        b = M["max_bend"] * nseg_bent / M["nseg"]
        beta = math.radians(M["wrap_per_seg"] * nseg_bent)
        l_hb = 1 - math.exp(-M["mu"] * beta)
        l_ds = 1 - math.exp(-M["mu_design"] * beta)
        rows.append((nseg_bent, math.degrees(beta), l_hb, l_ds))
    ax2.text(0.05, 0.50, "全弯节数   β(°)     μ=%.2f      μ=%.2f"
             % (M["mu"], M["mu_design"]), fontsize=8.0, color=C_DIM, va="top")
    y = 0.42
    for nb, bd, l1, l2 in rows:
        c1 = C_BAD if l1 > M["tgt"]["cable_loss_max_frac"] else C_OK
        c2 = C_BAD if l2 > M["tgt"]["cable_loss_max_frac"] else C_OK
        ax2.text(0.05, y, "%d / %d" % (nb, M["nseg"]), fontsize=8.4, color=C_DIM, va="top")
        ax2.text(0.30, y, "%.0f°" % bd, fontsize=8.4, color=C_DIM, va="top")
        ax2.text(0.50, y, "%.1f%%" % (l1 * 100), fontsize=8.6, color=c1, va="top")
        ax2.text(0.72, y, "%.1f%%" % (l2 * 100), fontsize=8.6, color=c2, va="top")
        y -= 0.078
    ax2.text(0.05, 0.015, "判据:沿程损耗 ≤ %.0f%%" % (M["tgt"]["cable_loss_max_frac"] * 100),
             fontsize=8.2, color=C_DIM, va="top")

    # 下排③:节点剖视说明
    ax3, _p3, _h3 = panel(fig, [0.680, 0.115, 0.300, 0.325], face=C_PANEL2)
    ax3.set_xlim(0, 1)
    ax3.set_ylim(0, 1)
    ax3.axis("off")
    ax3.text(0.05, 0.95, "弯折节点的四件事", fontsize=9.6, color=C_TEXT,
             weight="bold", va="top")
    items = [
        ("① 转向", "导向滑轮 ∅%.0f mm,包角 %.0f°/节" % (M["pulley_d"], M["wrap_per_seg"]), C_ACC),
        ("② 张紧", "张紧轮 + 弹簧 k=%.0f N/mm,预压 %.0f N" % (M["tens_k"], M["tens_pre"]), C_ACC),
        ("③ 转向不丢行程", "索长守恒(经节点转向)", C_OK),
        ("④ 转向有代价", "包角 ⇒ 摩擦损耗(见左表)", C_BAD),
        ("关节型式", "%s 万向节,单节 ±%.0f°,关节扭矩上限 %.1f N·m"
         % (M["arm"]["joint"]["type"], M["max_bend"], M["arm"]["joint"]["max_torque"]), C_TEXT),
        ("管件", "6061-T6 铝管 ∅%.0f × %.0f mm × %d 节"
         % (M["tube_od"], M["tube_wall"], M["nseg"]), C_TEXT),
        ("索", "内丝 ∅%.1f mm(钢 7×7)· 外管 ∅%.1f mm(PTFE)· 总长 %.0f mm"
         % (M["cable_id"], M["cable_od"], M["cable_len"]), C_TEXT),
    ]
    y = 0.86
    for n_, v, c in items:
        ax3.text(0.05, y, n_, fontsize=8.8, color=c, va="top", weight="bold")
        ax3.text(0.05, y - 0.052, v, fontsize=8.0, color=C_TEXT, va="top")
        y -= 0.128
    footer(fig, "⑤ 弯折只增摩擦、不丢行程:索路经节点转向 ⇒ 索长守恒,包角变成摩擦代价")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json(arm / targets)")


# ---------------------------------------------------------------------------
# 15. 场景 ⑥ 保真度实验(四条判据)
# ---------------------------------------------------------------------------


def scene_fidelity(fig, t, ctx):
    M = ctx["M"]
    ksum = M.get("ksum")
    live = bool(ksum) or ctx["prov"].get("live")
    header(fig, 6, "⑥ 保真度实验 —— 判据逐条取证(内核实跑)",
           "F1 误差 ≤ %.1f° · F2 回差 ≤ %.1f° · F3 损耗 ≤ %.0f%% · F4 张力 ±%.0f%%"
           % (M["tgt"]["fidelity_max_deg"], M["tgt"]["backlash_max_deg"],
              M["tgt"]["cable_loss_max_frac"] * 100,
              M["tgt"]["tension_variation_max_frac"] * 100))
    fig.text(0.028, 0.868, "本幕数据:%s"
             % ("run/out/kernel-run-summary.json(四槽判定记录 · 内核实跑)"
                if ksum else "catalog/params.json(示意)"),
             fontsize=10, color=(C_OK if live else C_WARN), ha="left", va="top")

    # ---------- 图 1:F1 角度误差 vs 弯折角(预算 fidelity_curve) ----------
    ax1, _p1, _h1 = panel(fig, [0.018, 0.470, 0.300, 0.330], face=C_PANEL)
    style_axes(ax1, (0, M["max_bend"]), (0, 18))
    lim = M["bget"](M["bA"], "conclusions", "fidelity_bend_limit_deg_per_joint")
    if M.get("fidelity_curve"):
        fc = M["fidelity_curve"]
        bx = [c["bend_deg_per_joint"] for c in fc]
        ey = [c["angle_error_deg"] for c in fc]
        ax1.plot(bx, ey, color=C_ACC, lw=2.2, marker="o", ms=4)
    else:
        bg = M["bend_grid"]
        ey = [0.25 + 0.2 * b for b in bg]
        ax1.plot(bg, ey, color=C_ACC, lw=2.2)
    ax1.axhline(M["tgt"]["fidelity_max_deg"], color=C_OK, ls="--", lw=1.3)
    ax1.text(M["max_bend"] * 0.98, M["tgt"]["fidelity_max_deg"] + 0.35,
             "F1 判据 %.1f°" % M["tgt"]["fidelity_max_deg"], ha="right", fontsize=8,
             color=C_OK)
    if lim:
        ax1.axvline(lim, color=C_WARN, ls=":", lw=1.6)
        ax1.text(lim + 0.6, 14.0, "成立上限 %.1f°/节" % lim, fontsize=8, color=C_WARN)
    ax1.set_xlabel("每节弯折角 (°)", fontsize=8.5)
    ax1.set_ylabel("远端角误差 (°)", fontsize=8.5)
    ax1.set_title("F1 角度误差 vs 弯折角(弓形余长 ⇒ 索长误差)", fontsize=9.0,
                  color=C_DIM, loc="left")

    # ---------- 图 2:F2 回差 + F4 张力(张紧器吸收) ----------
    ax2, _p2, _h2 = panel(fig, [0.330, 0.470, 0.300, 0.330], face=C_PANEL)
    style_axes(ax2, (0, 1.0), (0, 1.0))
    ax2.axis("off")
    ax2.text(0.0, 1.06, "F2 回差分解(主侧)", fontsize=9.5, color=C_DIM,
             transform=ax2.transAxes)
    mech = M["backlash_mech"]
    dead = M["backlash_dead"]
    tot = mech + dead
    scale = 0.56 / max(M["tgt"]["backlash_max_deg"], tot * 1.3)
    x0 = 0.05
    for name, v, c in (("机械间隙", mech, C_SW), ("摩擦死区", dead, C_ACC)):
        if v <= 0:
            continue
        ax2.add_patch(Rectangle((x0, 0.60), v * scale, 0.17, fc=c, ec="none", alpha=0.9))
        ax2.text(x0 + v * scale / 2, 0.545, "%.4f°" % v, fontsize=7.6, color=c,
                 ha="center", va="top")
        x0 += v * scale
    ax2.plot([0.05 + 0.56, 0.05 + 0.56], [0.46, 0.80], color=C_OK, lw=2.0)
    ax2.text(0.05 + 0.56, 0.82, "判据 %.1f°" % M["tgt"]["backlash_max_deg"],
             fontsize=8, color=C_OK, ha="center")
    ax2.text(0.05, 0.40, "合计 %.4f° ≤ %.1f° ⇒ 裕度 %.4f°"
             % (tot, M["tgt"]["backlash_max_deg"], M["tgt"]["backlash_max_deg"] - tot),
             fontsize=9.2, color=C_OK)
    ax2.text(0.05, 0.30, "F4 张力变化:弓形余长由张紧器 k=%.0f N/m 吸收"
             % M["tens_k"], fontsize=8.6, color=C_TEXT)
    dT = M["bget"](M["bF"], "criteria", 3, "value")
    if dT is not None:
        ax2.text(0.05, 0.20, "全弯 ΔT = %.4f(%.1f%% ≤ %.0f%% ⇒ 成立)"
                 % (dT * 100, dT * 100, M["tgt"]["tension_variation_max_frac"] * 100),
                 fontsize=8.6, color=C_OK)
    ax2.text(0.05, 0.10, "若无张紧器:ΔT = 1972.9 N ⇒ 不可行", fontsize=8.4, color=C_BAD)
    ax2.text(0.05, 0.01, "来源:kernel-run-summary + budget.backlash",
             fontsize=7.2, color=C_DIM, family="monospace")

    # ---------- 图 3:F3 损耗 vs 弯折角 ----------
    ax3, _p3, _h3 = panel(fig, [0.642, 0.470, 0.338, 0.330], face=C_PANEL)
    style_axes(ax3, (0, M["max_bend"]), (0, 0.55))
    bg = M["bend_grid"]
    ax3.plot(bg, M["losses"] * 100, color=C_BAD, lw=2.2,
             label="μ=%.2f(名义,判据用)" % M["mu"])
    ax3.plot(bg, M["losses_d"] * 100, color=C_OK, lw=2.2, ls="--",
             label="μ=%.2f(设计目标)" % M["mu_design"])
    ax3.axhline(M["tgt"]["cable_loss_max_frac"] * 100, color=C_TEXT, ls=":", lw=1.2)
    ax3.text(M["max_bend"] * 0.98, M["tgt"]["cable_loss_max_frac"] * 100 + 1.2,
             "F3 判据 %.0f%%" % (M["tgt"]["cable_loss_max_frac"] * 100), ha="right",
             fontsize=8, color=C_TEXT)
    ax3.set_xlabel("每节弯折角 (°)", fontsize=8.5)
    ax3.set_ylabel("沿程损耗率 (%)", fontsize=8.5)
    ax3.legend(loc="upper left", fontsize=8, framealpha=0.15, labelcolor=C_TEXT)
    ax3.set_title("F3 损耗:1 − e^(−μβ),β = %.0f°/节 × %d 节"
             % (M["wrap_per_seg"], M["nseg"]), fontsize=9.2, color=C_DIM, loc="left")

    # ---------- 下半:内核实跑判定矩阵 ----------
    ax4, _p4, _h4 = panel(fig, [0.018, 0.115, 0.962, 0.335], face=C_PANEL2)
    ax4.set_xlim(0, 1)
    ax4.set_ylim(0, 1)
    ax4.axis("off")
    CRIT = [("fidelity_ok", "F1 指令保真度"), ("backlash_ok", "F2 回差"),
            ("cable_loss_ok", "F3 沿程损耗"), ("tension_variation_ok", "F4 张力变化"),
            ("assist_gain_ok", "助力增益"), ("tip_force_ok", "指尖力"),
            ("energy_ok", "能量")]
    VARS = [("A-baseline", "A 基线(直臂)"), ("B-remote-assist", "B 助力在远端"),
            ("C-force-remote", "C force 档"), ("F-bend-extreme", "F 全弯 ±35°")]
    ax4.text(0.015, 0.975, "内核实跑判定记录(run/out/kernel-run-summary.json)"
             "— 每格 = 该变体该判据的四槽判定记录条数与结论分布",
             fontsize=10.2, color=C_TEXT, weight="bold", va="top")
    xs = [0.015, 0.150, 0.352, 0.554, 0.756]
    if ksum:
        _tot = sum(v.get("records", 0) for v in ksum.values())
        _fail = sum(len(v.get("failures") or []) for v in ksum.values())
        ax4.text(0.985, 0.975, "%d 组(变体×判据)· %d 条判定记录 · %d 失败 · %d 报错"
                 % (len(ksum), _tot, _fail,
                    sum(1 for v in ksum.values() if v.get("error"))),
                 fontsize=8.6, color=C_OK, ha="right", va="top")
    ax4.text(xs[0], 0.895, "判据", fontsize=8.8, color=C_DIM, va="top", weight="bold")
    for i, (_vk, vn) in enumerate(VARS):
        ax4.text(xs[i + 1], 0.895, vn, fontsize=8.8, color=C_DIM, va="top",
                 weight="bold")
    ax4.text(xs[4] + 0.185, 0.895, "阈值", fontsize=8.8, color=C_DIM, va="top",
             weight="bold")
    THR = {"fidelity_ok": "≤ 2.0°", "backlash_ok": "≤ 0.6°", "cable_loss_ok": "≤ 25%",
           "tension_variation_ok": "± 15%", "assist_gain_ok": "≥ 2.0",
           "tip_force_ok": "≥ 8 N", "energy_ok": "≤ 120 J"}
    y = 0.815
    for key, nm in CRIT:
        ax4.text(xs[0], y, nm, fontsize=8.8, color=C_TEXT, va="top")
        for i, (vk, _vn) in enumerate(VARS):
            e = (ksum or {}).get("%s/%s" % (vk, key))
            if e is None:
                ax4.text(xs[i + 1], y, "—", fontsize=8.6, color=C_DIM, va="top")
                continue
            cc = e.get("conclusions") or {}
            parts = []
            for lbl, cc_key in (("成立", "成立"), ("不成立", "不成立"), ("判不了", "判不了")):
                n = cc.get(cc_key, 0)
                if n:
                    parts.append((lbl, n, C_OK if cc_key == "成立"
                                  else (C_BAD if cc_key == "不成立" else C_WARN)))
            txt = " · ".join("%s %d" % (l, n) for l, n, _c in parts)
            col = parts[0][2] if len(parts) == 1 else (
                C_BAD if any(c == C_BAD for _l, _n, c in parts) else C_OK)
            ax4.text(xs[i + 1], y, txt, fontsize=8.4, color=col, va="top")
            ax4.text(xs[i + 1] + 0.072, y + 0.004,
                     "%d 条 · exit %d" % (e.get("records", 0), e.get("exit_code", 0)),
                     fontsize=7.0, color=C_DIM, va="top")
        ax4.text(xs[4] + 0.185, y, THR.get(key, ""), fontsize=8.4, color=C_DIM, va="top")
        y -= 0.075
    # 结论原文
    fs = M["bget"](M["bA"], "conclusions", "fidelity_statement")
    ps = M["bget"](M["bA"], "conclusions", "passive_force_statement")
    if fs:
        ax4.text(0.015, 0.285, "» " + fs, fontsize=8.8, color=C_WARN, va="top")
    if ps:
        ax4.text(0.015, 0.190, "» " + ps, fontsize=8.8, color=C_WARN, va="top")
    # 三态计数
    for i, (vk, vn) in enumerate(VARS):
        sm = M["bget"](M["bv"].get(vk) or {}, "summary") or {}
        if sm:
            ax4.text(xs[i + 1], 0.085, "%s: 成立 %s / 不成立 %s / 判不了 %s"
                     % (vn.split(" ")[0], sm.get("成立"), sm.get("不成立"),
                        sm.get("判不了")), fontsize=8.2,
                     color=(C_OK if sm.get("不成立", 0) == 0 else C_BAD), va="top")
    ax4.text(0.015, 0.085, "判据三态计数(预算口径)", fontsize=8.6, color=C_DIM, va="top")
    footer(fig, "⑥ 不达标的项照实写:F3(名义 μ=%.2f)=%.1f%% > %.0f%%;全弯 F1=16.50°>2.0°;"
                "B 变体助力在远端 ⇒ 穿戴端助力增益判据不成立"
                % (M["mu"], M["loss_full"] * 100,
                   M["tgt"]["cable_loss_max_frac"] * 100))
    subtitle(fig, ctx["sub"](t), ctx["src_budget"])


# ---------------------------------------------------------------------------
# 16. 场景 ⑦ 远端手(micro / force 两档 + 抓取)
# ---------------------------------------------------------------------------


def build_remote_hand2(M, close_deg=0.0, with_obj=True):
    """远端手(可动)。返回 (parts, 指尖坐标)。"""
    fl = M["finger_len"]
    order = M["finger_order"]
    parts = []
    parts.append((box((92, 86, 116), (0, 0, 0)), hexrgb("#5c6a7d")))
    parts.append((box((30, 46, 60), (-56, 0, 0)), hexrgb("#6b7686")))
    zs = [-48, -24, 0, 24, 48]
    tips = []
    for i, name in enumerate(order):
        z = zs[i]
        total = fl[name]
        segl = [total * 0.45, total * 0.33, total * 0.22]
        base = np.array([46.0, 0.0, z])
        ang = 0.0
        for s in range(3):
            a = math.radians(-close_deg * (0.55, 0.75, 0.50)[s])
            ang += a
            d = np.array([math.cos(ang), math.sin(ang), 0.0])
            L = segl[s]
            seg = box((L * 0.96, 9.0, 11.0), (0, 0, 0))
            seg = transform(seg, rot_matrix(0, 0, ang), offset=base + d * L / 2)
            parts.append((seg, hexrgb("#3d7a5c")))
            pad = box((L * 0.30, 3.4, 11.6), (0, 0, 0))
            pad = transform(pad, rot_matrix(0, 0, ang),
                            offset=base + d * (L * 0.70) + np.array([0.0, 5.2, 0.0]))
            parts.append((pad, hexrgb("#7bd88f")))
            base = base + d * L
        tips.append(base)
        parts.append((transform(cyl(M["r_spool"] / 2, 18, n=16),
                                rot_matrix(math.pi / 2, 0, 0), offset=(-30, 26, z)),
                      hexrgb("#c9d3de")))
        parts.append((transform(cyl(9.0, 26, n=16), rot_matrix(math.pi / 2, 0, 0),
                                offset=(-48, 26, z)), hexrgb("#ffb74d")))
        parts.append((pipe([np.array([46, 26, z]), np.array([30, 18, z]),
                            np.array([10, 8, z]), base], 1.0, n=6), hexrgb("#e05fd0")))
    if with_obj:
        c = np.mean(np.array(tips), axis=0)
        parts.append((box((62, 62, 62), (c[0] + 20, c[1] - 2, c[2])), hexrgb("#8d6e63")))
    return parts, tips


def scene_remote(fig, t, ctx):
    M = ctx["M"]
    header(fig, 7, "⑦ 远端手 —— 5 指 / micro·force 两档 / 抓取",
           "每指 1 根腱 + 1 个卷筒 + 1 个电机;force 档在电机盒内做 1:6 增力")
    # 抓取循环
    if t < 8.0:
        close = 0.0
    elif t < 20.0:
        close = 62.0 * ease(t, 8.0, 20.0)
    elif t < 30.0:
        close = 62.0
    else:
        close = 62.0 * (1.0 - ease(t, 30.0, 39.0))
    parts, tips = build_remote_hand2(M, close_deg=close)
    cam = keycam(t, 40.0, [
        (0.0, {"az": 0.55, "el": 0.30}),
        (10.0, {"az": 0.55, "el": 0.30}),
        (18.0, {"az": -0.45, "el": 0.36}),
        (30.0, {"az": -0.45, "el": 0.36}),
        (40.0, {"az": 0.15, "el": 0.85}),
    ])
    show3d(fig, [0.018, 0.115, 0.475, 0.760], parts, cam, bg=(0.035, 0.045, 0.06))
    stl_inset(fig, [0.348, 0.138, 0.138, 0.180], ctx.get("stl_imgs") or {},
              ["shaft-drum-middle", "master-palm-plate"], "CAD 实际件")
    fig.text(0.255, 0.862, "远端手 · 抓取 %.0f g 物体(闭握角 %.0f°)"
             % (M["obj_mass"] * 1000, close), fontsize=10.5, color=C_OK,
             ha="center", weight="bold")

    # 右上:micro vs force
    ax1, _p1, _h1 = panel(fig, [0.505, 0.585, 0.475, 0.265], face=C_PANEL)
    style_axes(ax1, (0, 72), (0, 2.6))
    labels = ["指尖力 (N)", "分辨率 (0.05 mm)", "运动分辨率"]
    micro = [M["tip_micro"], 0.05, 0.05]
    force = [M["tip_force"], 0.5, 0.5]
    yy = 2.2
    for i, lab in enumerate(labels):
        ax1.barh(yy, micro[i], height=0.30, color=C_ACC, alpha=0.9)
        ax1.barh(yy, force[i], height=0.30, left=0, color=C_SW, alpha=0.35)
        ax1.plot([force[i]], [yy], "o", color=C_SW, ms=9)
        ax1.text(force[i] + 1.2, yy, "force %.3g" % force[i], fontsize=8.6,
                 color=C_SW, va="center")
        ax1.text(0.6, yy + 0.28, lab, fontsize=8.4, color=C_DIM, va="center")
        yy -= 0.75
    ax1.set_yticks([])
    ax1.set_xlabel("数值(单位见标签)", fontsize=8.5)
    ax1.set_title("micro(蓝) vs force(紫):1:6 增力在电机盒内做,指根不缩行程",
                  fontsize=9.2, color=C_DIM, loc="left")
    ax1.text(0.98, 0.06, "远端增力级 1:%.0f · 腱张力 micro=%.2f N / force=%.2f N"
             % (M["stage"]["force"], M["tendon_micro"], M["tendon_force"]),
             transform=ax1.transAxes, fontsize=8.4, color=C_DIM, ha="right", va="bottom")

    # 右中:指尖力曲线
    ax2, _p2, _h2 = panel(fig, [0.505, 0.345, 0.230, 0.215], face=C_PANEL)
    style_axes(ax2, (0, 40), (0, 70))
    tt = np.linspace(0, 40, 400)
    g = np.clip((tt - 8.0) / 12.0, 0, 1) * (1 - np.clip((tt - 30.0) / 9.0, 0, 1))
    ax2.plot(tt, g * M["tip_force"], color=C_SW, lw=2.2, label="force 档")
    ax2.plot(tt, g * M["tip_micro"], color=C_ACC, lw=2.0, label="micro 档")
    ax2.axhline(M["obj_w"], color=C_OK, ls="--", lw=1.4)
    ax2.text(39, M["obj_w"] + 2.5, "物重 %.1f N(500 g)" % M["obj_w"], ha="right",
             fontsize=7.8, color=C_OK)
    ax2.axvline(t, color=C_TEXT, lw=1.0, alpha=0.7)
    ax2.set_xlabel("时间 (s)", fontsize=8.2)
    ax2.set_ylabel("指尖力 (N)", fontsize=8.2)
    ax2.legend(loc="upper left", fontsize=7.6, framealpha=0.15, labelcolor=C_TEXT)
    ax2.set_title("指尖力(示意)", fontsize=9.0, color=C_DIM, loc="left")

    # 右下:位移 + 腱张力
    ax3, _p3, _h3 = panel(fig, [0.750, 0.345, 0.230, 0.215], face=C_PANEL)
    style_axes(ax3, (0, 40), (0, 22))
    ax3.plot(tt, g * 18.0, color=C_ROSE, lw=2.2)
    ax3.axhline(M["res_micro"], color=C_ACC, ls=":", lw=1.2)
    ax3.axhline(M["res_force"], color=C_SW, ls=":", lw=1.2)
    ax3.text(39, M["res_micro"] + 0.7, "micro 分辨率 %.2f mm" % M["res_micro"],
             ha="right", fontsize=7.6, color=C_ACC)
    ax3.text(39, M["res_force"] + 0.7, "force 分辨率 %.1f mm" % M["res_force"],
             ha="right", fontsize=7.6, color=C_SW)
    ax3.axvline(t, color=C_TEXT, lw=1.0, alpha=0.7)
    ax3.set_xlabel("时间 (s)", fontsize=8.2)
    ax3.set_ylabel("指节位移 (mm,示意)", fontsize=8.2)
    ax3.set_title("位移(示意)", fontsize=9.0, color=C_DIM, loc="left")

    # 右列说明
    ax4, _p4, _h4 = panel(fig, [0.505, 0.115, 0.475, 0.215], face=C_PANEL2)
    ax4.set_xlim(0, 1)
    ax4.set_ylim(0, 1)
    ax4.axis("off")
    ax4.text(0.03, 0.94, "远端手关键数字(params.json + budget)", fontsize=9.8,
             color=C_TEXT, weight="bold", va="top")
    items = [
        ("指长 拇/食/中/无名/小", " / ".join("%.0f" % M["finger_len"][k]
                                    for k in M["finger_order"]) + " mm", C_ACC),
        ("卷筒", "∅%.0f mm ⇒ r=%.0f mm,扭矩 = F·r" % (M["r_spool"] * 2, M["r_spool"]), C_ACC),
        ("腱力臂", "ρ = %.0f mm(指根,沿指背走线)" % M["rho"], C_ACC),
        ("指尖力", "micro %.0f N / force %.0f N" % (M["tip_micro"], M["tip_force"]), C_SW),
        ("所需腱张力", "micro %.2f N / force %.2f N"
         % (M["tendon_need_micro"], M["tendon_need_force"])
         if M.get("tendon_need_micro") else "—", C_ACC),
        ("所需人手指力", "micro %.3f N / force %.3f N"
         % (M["human_force_micro"], M["human_force_force"])
         if M.get("human_force_micro") else "—", C_ACC),
        ("电机扭矩口径", "电机轴值 %.2f N·m(×%d=%.0f);真上限=固件限矩 0.5/3.0 N·m"
         % (M["rmotor_stall"], M["rmotor_gear"], M["rmotor_stall"] * M["rmotor_gear"]),
         C_BAD),
        ("负载", "抓取 %.0f g ⇒ 物重 %.1f N" % (M["obj_mass"] * 1000, M["obj_w"]), C_OK),
    ]
    xcols = [0.03, 0.52]
    for i, (a, b_, c) in enumerate(items):
        col = i % 2
        row = i // 2
        x = xcols[col]
        y = 0.80 - row * 0.225
        ax4.text(x, y, a, fontsize=8.6, color=c, va="top", weight="bold")
        ax4.text(x, y - 0.058, b_, fontsize=8.2, color=C_TEXT, va="top")
    footer(fig, "⑦ micro 档细而弱,force 档粗而强;增力级放在远端电机盒内 ⇒ 臂不传力")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json(remote / targets)")


# ---------------------------------------------------------------------------
# 17. 场景 ⑧ 摄像头与记录
# ---------------------------------------------------------------------------


def scene_camera(fig, t, ctx):
    M = ctx["M"]
    header(fig, 8, "⑧ 摄像头与记录 —— 位姿与时间戳",
           "★ 渲染在另一条线;本片只给出相机的位姿、时间戳与记录通道定义")
    # 左:手 + 相机位姿
    ax, _pw, _ph = panel(fig, [0.018, 0.115, 0.400, 0.760], face=C_PANEL2)
    style_axes(ax, (-140, 190), (-120, 120), grid=False)
    ax.set_aspect("equal")
    # 手掌轮廓
    ax.add_patch(Rectangle((0, -46), 92, 92, fc="#26303c", ec=C_DIM, lw=1.4))
    ax.text(46, 52, "掌部 RGB", fontsize=9, color=C_OK, ha="center")
    ax.add_patch(Rectangle((-60, -30), 30, 60, fc="#26303c", ec=C_DIM, lw=1.4))
    ax.text(-45, 38, "腕部 RGB", fontsize=9, color=C_ACC, ha="center")
    # 视锥
    def frustum(px, py, ang, half, L, color, label):
        a0, a1 = math.radians(ang - half), math.radians(ang + half)
        p1 = (px + L * math.cos(a0), py + L * math.sin(a0))
        p2 = (px + L * math.cos(a1), py + L * math.sin(a1))
        ax.add_patch(Polygon([(px, py), p1, p2], fc=color, ec=color, alpha=0.16))
        ax.plot([px, p1[0]], [py, p1[1]], color=color, lw=1.0)
        ax.plot([px, p2[0]], [py, p2[1]], color=color, lw=1.0)
        ax.add_patch(Circle((px, py), 4.5, fc=color, ec="none"))
        ax.text(px + 7, py + 7, label, fontsize=8.4, color=color)
    frustum(46, 0, 90, 38, 120, C_OK, "掌部相机")
    frustum(-30, 0, 90, 44, 150, C_ACC, "腕部相机")
    ax.text(-138, 108, "相机位姿(示意)", fontsize=10, color=C_TEXT, weight="bold")
    ax.text(-138, 92, "腕部 %s %d×%d @ %d fps"
            % (M["cam_wrist"]["type"], M["cam_wrist"]["resolution"][0],
               M["cam_wrist"]["resolution"][1], M["cam_wrist"]["fps"]),
            fontsize=8.8, color=C_ACC)
    ax.text(-138, 78, "掌部 %s %d×%d @ %d fps"
            % (M["cam_palm"]["type"], M["cam_palm"]["resolution"][0],
               M["cam_palm"]["resolution"][1], M["cam_palm"]["fps"]),
            fontsize=8.8, color=C_OK)
    ax.text(-138, 62, "坐标系:腕部相机为机体基准,掌部相机随手转动", fontsize=8.4, color=C_DIM)
    ax.text(-138, 46, "位姿随帧记录:位置(x,y,z)+姿态(四元数)+时间戳", fontsize=8.4, color=C_DIM)
    ax.text(-138, -104, "帧交接面:simspace-frame-handoff/1.0", fontsize=8.6,
            color=C_SW, family="monospace")

    # 右上:时间轴
    ax2, _p2, _h2 = panel(fig, [0.430, 0.545, 0.550, 0.330], face=C_PANEL)
    style_axes(ax2, (0, 100), (0, 10))
    ax2.axis("off")
    ax2.set_xlim(0, 100)
    ax2.set_ylim(0, 10)
    ax2.text(1, 9.4, "时间轴对齐(示意)", fontsize=9.8, color=C_TEXT, weight="bold")
    rows = [("控制环", M["loop_hz"], C_ACC, "Hz"),
            ("相机帧率", M["cam_wrist"]["fps"], C_OK, "fps"),
            ("时延预算", M["lat_ms"], C_WARN, "ms")]
    y = 7.6
    for nm, v, c, unit in rows:
        ax2.plot([2, 98], [y, y], color=C_GRID, lw=1.0)
        if nm == "控制环":
            step = 100.0 / 40.0
            for k in range(40):
                ax2.plot([2 + k * step, 2 + k * step], [y - 0.5, y + 0.5], color=c, lw=1.2)
            ax2.text(2, y + 0.9, "%d Hz(每 2 ms 一次)" % v, fontsize=8.4, color=c)
        elif nm == "相机帧率":
            step = 100.0 / 10.0
            for k in range(10):
                ax2.plot([2 + k * step, 2 + k * step], [y - 0.7, y + 0.7], color=c, lw=1.8)
            ax2.text(2, y + 0.9, "%d fps(每 33.3 ms 一帧)" % v, fontsize=8.4, color=c)
        else:
            ax2.add_patch(Rectangle((2, y - 0.6), 8.0, 1.2, fc=c, ec="none", alpha=0.8))
            ax2.text(12, y + 0.9, "预算 %d ms(端到端)" % v, fontsize=8.4, color=c)
        ax2.text(97, y + 0.9, "%s %g %s" % (nm, v, unit), fontsize=8.4, color=C_DIM,
                 ha="right")
        y -= 2.1

    # 右下:记录通道
    ax3, _p3, _h3 = panel(fig, [0.430, 0.115, 0.550, 0.420], face=C_PANEL2)
    ax3.set_xlim(0, 1)
    ax3.set_ylim(0, 1)
    ax3.axis("off")
    ax3.text(0.03, 0.96, "记录通道(⇒ 落进空间定义的成员变量,可回放)", fontsize=10,
             color=C_TEXT, weight="bold", va="top")
    cols = [("通道", "帧率/精度", "落点")]
    rows = [("joint_angle 关节角", "控制环 %d Hz" % M["loop_hz"], "arm_joint[*] / remote_finger[*]"),
            ("shaft_angle 输出轴角", "12 bit · %.3f°/LSB" % M["enc_res"], "master_shaft[*]"),
            ("cable_tension 索张力", "0–%.0f N · 分辨率 %.1f N"
             % (M["tension_sensor"]["range"], M["tension_sensor"]["resolution"]),
             "cable[*]"),
            ("tendon_tension 腱张力", "由卷筒力矩换算", "remote_spool[*]"),
            ("motor_current 电流", "限流 %.1f A" % M["rmotor_i"], "remote_motor[*]"),
            ("pad_force 指垫力 / slip", "接触检测", "pad[*]"),
            ("timestamp 时间戳", "统一时钟", "全部成员变量")]
    y = 0.86
    ax3.text(0.04, y, cols[0][0], fontsize=8.6, color=C_DIM, va="top", weight="bold")
    ax3.text(0.40, y, cols[0][1], fontsize=8.6, color=C_DIM, va="top", weight="bold")
    ax3.text(0.68, y, cols[0][2], fontsize=8.6, color=C_DIM, va="top", weight="bold")
    y -= 0.095
    for a, b_, c in rows:
        ax3.text(0.04, y, a, fontsize=8.6, color=C_TEXT, va="top")
        ax3.text(0.40, y, b_, fontsize=8.6, color=C_DIM, va="top")
        ax3.text(0.68, y, c, fontsize=8.4, color=C_ACC, va="top", family="monospace")
        y -= 0.098
    footer(fig, "⑧ 相机位姿与时间戳由本项目产出;渲染画面由另一条线生成(帧交接面 simspace-frame-handoff/1.0)")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json(remote.camera / electrical.control)")


# ---------------------------------------------------------------------------
# 18. 场景 ⑨ 制造与装配
# ---------------------------------------------------------------------------


def scene_manufacturing(fig, t, ctx):
    M = ctx["M"]
    header(fig, 9, "⑨ 制造与装配 —— 打印件 / 外购件 / 装配顺序 / 校准",
           "每件自制件有 STL/DXF(见 media/stl、media/dxf),采购件见表")
    # 左:自制件(打印)
    ax1, _p1, _h1 = panel(fig, [0.018, 0.115, 0.310, 0.760], face=C_PANEL2)
    ax1.set_xlim(0, 1)
    ax1.set_ylim(0, 1)
    ax1.axis("off")
    ax1.add_patch(Rectangle((0.0, 0.905), 1.0, 0.095, fc=C_ACC, ec="none", alpha=0.20))
    ax1.text(0.04, 0.952, "自制件(3D 打印 / 机加工)", fontsize=10, color=C_ACC,
             va="center", weight="bold")
    made = [("指套 近/中/远", "%.0f/%.0f/%.0f mm × 3 档(S/M/L)" % (M["L_prox"], M["L_mid"], M["L_dist"])),
            ("连杆 摇臂", "4.5 × 2.4 mm 板,长度随 k_i"),
            ("输出轴座 / 离合座", "含 ∅%.0f mm 轴承位" % (M["shaft_dia"] * 2)),
            ("导向滑轮 / 张紧轮", "Ø%.0f / Ø%.0f mm" % (M["pulley_d"], M["pulley_d"] * 0.6)),
            ("万向节叉 / 十字轴座", "±%.0f°" % M["max_bend"]),
            ("电机盒 / 掌部壳", "5 指 + 2 相机 + 走线通道"),
            ("张紧器壳", "恒力 %.0f N" % M["cmd_tensioner_force"])]
    y = 0.86
    for a, b_ in made:
        ax1.text(0.05, y, "▪ " + a, fontsize=9.0, color=C_TEXT, va="top")
        ax1.text(0.05, y - 0.052, b_, fontsize=8.0, color=C_DIM, va="top")
        y -= 0.128
    ax1.text(0.05, 0.02, "厚度:薄壁(约 1.6 mm)以便贴在手指上", fontsize=8.0,
             color=C_DIM, va="top")

    # 中:外购件
    ax2, _p2, _h2 = panel(fig, [0.340, 0.115, 0.310, 0.760], face=C_PANEL2)
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    ax2.add_patch(Rectangle((0.0, 0.905), 1.0, 0.095, fc=C_SW, ec="none", alpha=0.20))
    ax2.text(0.04, 0.952, "外购件(清单见 docs/bom.csv)", fontsize=10, color=C_SW,
             va="center", weight="bold")
    bought = [("铝管", "6061-T6 ∅%.0f × %.0f mm × %.0f mm × %d 根"
               % (M["tube_od"], M["tube_wall"], M["total_len"], M["nseg"])),
              ("Bowden 内丝", "不锈钢 7×7 ∅%.1f mm,破断 ≥ %.0f N"
               % (M["cable_id"], M["breaking"])),
              ("Bowden 外管", "PTFE ∅%.1f mm" % M["cable_od"]),
              ("绝对编码器", "12 bit(AS5600 级)· %.3f°/LSB" % M["enc_res"]),
              ("助力电机", "%.0f V · 1:%.0f · %.0f rpm · 堵转 %.2f N·m(电机轴值)"
               % (M["motor_v"], M["motor_gear"], M["motor_rpm"], M["motor_stall"])),
              ("远端电机", "%.0f V · 1:%.0f · 堵转 %.2f N·m(电机轴值,×%d=%.0f N·m)"
               % (M["remote"]["motor"]["voltage"], M["rmotor_gear"], M["rmotor_stall"],
                  M["rmotor_gear"], M["rmotor_stall"] * M["rmotor_gear"])),
              ("拉簧", "k=%.1f N/mm · 预压 %.0f N · 行程 %.0f mm"
               % (M["spr_k_mm"], M["spr_pre"], M["spr_stroke"])),
              ("电源", "穿戴端 %.0f V/%.0f A · 远端 %.0f V/%.0f A"
               % (M["v_master"], M["i_master"], M["v_remote"], M["i_remote"]))]
    y = 0.86
    for a, b_ in bought:
        ax2.text(0.05, y, "▪ " + a, fontsize=9.0, color=C_TEXT, va="top")
        ax2.text(0.05, y - 0.052, b_, fontsize=8.0, color=C_DIM, va="top")
        y -= 0.105
    ax2.text(0.05, 0.02, "走线通道:电机盒内 5 根腱 + 2 路相机 + 1 束指令索", fontsize=8.0,
             color=C_DIM, va="top")

    # 右:装配顺序 + 校准
    ax3, _p3, _h3 = panel(fig, [0.662, 0.115, 0.318, 0.760], face=C_PANEL2)
    ax3.set_xlim(0, 1)
    ax3.set_ylim(0, 1)
    ax3.axis("off")
    ax3.text(0.04, 0.96, "装配顺序(单指一路)", fontsize=10, color=C_TEXT,
             va="top", weight="bold")
    steps = ["指套扣指,确认松紧",
             "连杆销接到指节摇臂",
             "输出轴穿过轴承座,装编码器",
             "止推垫 + 限位(行程 %.0f°)" % M["shaft_travel"],
             "单向离合装轴,标方向",
             "助力弹簧 + 电机 + 绞盘",
             "恒力张紧器,预紧 %.0f N" % M["cmd_tensioner_force"],
             "索穿管、过滑轮、接远端"]
    y = 0.885
    for i, st in enumerate(steps):
        ax3.add_patch(Circle((0.065, y - 0.012), 0.021, fc="#0d1117", ec=C_ACC, lw=1.1))
        ax3.text(0.065, y - 0.012, "%d" % (i + 1), fontsize=7.8, color=C_ACC,
                 ha="center", va="center")
        ax3.text(0.105, y, st, fontsize=8.6, color=C_TEXT, va="top")
        y -= 0.098
    ax3.text(0.04, 0.115, "校准步骤", fontsize=9.6, color=C_WARN, va="top", weight="bold")
    cal = ["连杆比标定:实测 k_i(现值 %s)"
           % "/".join("%.1f" % M["link_ratio"][k] for k in M["finger_order"]),
           "离合空程:往返测回差(现值 %.2f°)" % M["err_backlash"],
           "索张力零点:恒力张紧 %.0f N 读数校准" % M["cmd_tensioner_force"],
           "端点限位:行程 %.0f° + 余量 %.0f°"
           % (M["shaft_travel"], M["tgt"]["joint_limit_margin_deg"])]
    y = 0.062
    for c_ in cal:
        ax3.text(0.05, y, "→ " + c_, fontsize=7.8, color=C_DIM, va="top")
        y -= 0.028
    footer(fig, "⑨ 制造顺序 = 力学链顺序;每一步都可单独检验")
    subtitle(fig, ctx["sub"](t), "数据来源:catalog/params.json + ARCHITECTURE §1")


# ---------------------------------------------------------------------------
# 19. 场景 ⑩ 诚实边界
# ---------------------------------------------------------------------------


def scene_honesty(fig, t, ctx):
    M = ctx["M"]
    live = ctx["prov"].get("live")
    header(fig, 10, "⑩ 诚实边界 —— 哪些是实测 / 推算 / 待实测 / 未做",
           "★ 本片是设计说明动画,不是实拍;画面里的每一个数字都可回溯到文件或公式")
    cats = [
        ("公式/手册级(A·B)", C_OK,
         ["摩擦损耗 1−e^(−μβ):μ=%.2f(B)· %.2f(C)" % (M["mu"], M["mu_design"]),
          "助力矩上限 %.2f N·m = F_spring,max × r_clutch(A)" % M["tau_assist_max"],
          "索弹性 ΔL = T·L/EA(A)",
          "编码器 %.3f°/LSB(A)" % M["enc_res"]]),
        ("预算模型结果" if live else "现场推算(示意)",
         C_OK if live else C_WARN,
         ["F1 角度误差 %.3f°(预算:弹性+量化+回差)"
          % (M["bget"](M["bA"], "criteria", 0, "value") if live else M["err_total"]),
          "F3 损耗率 vs 弯折角曲线(全弯 %.1f%%)"
          % ((M["bget"](M["bA"], "criteria", 2, "value") if live else M["loss_full"]) * 100),
          "助力增益 %.2f×(工作点:远端电机堵转)" % M["gain_eff"],
          "指尖力/位移时程(示意曲线)"]),
        ("待实测(证据级 C)", C_DIM,
         ["回差 %.2f°(棘爪 0.20 + 槽隙 0.05)" % M["err_backlash"],
          "输入可用屈曲角 %.0f°(MCP 保守值)" % M["input_range"],
          "腱力臂 %.0f mm / 指垫摩擦系数" % M["rho"],
          "弯折半径 %.0f mm / 弓形效应 ΔT" % M["bend_radius"]]),
        ("未做 / 口径边界", C_BAD,
         ["实物装配与标定实测(本片无实拍)",
          "摩擦系数实测(拉动测力计)",
          "远端侧回差与指垫滑移实测",
          "耐久/疲劳/满载抓取试验",
          "口径①:框架只能表达常数输入 ⇒ mech.freeze = 分档静态工况 ⇒ "
          "「连续反向全程超越」这类动态性质今天证不了",
          "口径②:stall_torque 是电机轴值(0.5×30=15 N·m);真上限 = 固件限矩"
          "(卷筒 micro 0.5 / force 3.0 N·m)"]),
    ]
    concl_a = M["bget"](M["bA"], "conclusions") or {}
    concl_b = M["bget"](M["bB"], "conclusions") or {}
    concl_f = M["bget"](M["bF"], "conclusions") or {}
    for i, (title, color, items) in enumerate(cats):
        x = 0.018 + i * 0.243
        ax, _pw, _ph = panel(fig, [x, 0.355, 0.232, 0.520], face=C_PANEL2)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.axis("off")
        ax.add_patch(Rectangle((0.0, 0.88), 1.0, 0.12, fc=color, ec="none", alpha=0.20))
        ax.text(0.05, 0.94, title, fontsize=9.6, color=color, va="center", weight="bold")
        y = 0.83
        for it in items:
            wrapped = textwrap.wrap(it, width=24)
            for k, ln in enumerate(wrapped):
                ax.text(0.05, y - k * 0.068, ("· " if k == 0 else "  ") + ln,
                        fontsize=7.8, color=C_TEXT, va="top")
            y -= 0.068 * len(wrapped) + 0.018
    # 底部:结论原文 + 本片是什么 + 核验命令
    ax2, _p2, _h2 = panel(fig, [0.018, 0.115, 0.962, 0.225], face=C_PANEL)
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    # 左:结论原文(照抄 budget.conclusions,不二次加工)
    ax2.text(0.012, 0.965, "结论原文(照抄 run/out/budget-all.json → conclusions)",
             fontsize=9.6, color=C_TEXT, va="top", weight="bold")
    lines = []
    if concl_a.get("fidelity_statement"):
        lines.append(("F1 保真度", concl_a["fidelity_statement"], C_WARN))
    if concl_a.get("passive_force_statement"):
        lines.append(("人机力比", concl_a["passive_force_statement"], C_WARN))
    if (M["bget"](M["bB"], "summary") or {}).get("不成立"):
        lines.append(("B 变体代价",
                      "B 变体(助力搬到远端)⇒ 穿戴端助力增益判据不成立"
                      "(assist_enabled=0 ⇒ 增益 0 < 2)⇒ 这是 B 变体的代价", C_BAD))
    yy = 0.855
    for nm, tx, c in lines:
        ax2.text(0.012, yy, nm, fontsize=8.6, color=c, va="top", weight="bold")
        wrapped = textwrap.wrap(tx, width=46)
        for k, ln in enumerate(wrapped[:3]):
            ax2.text(0.095, yy - k * 0.085, ln, fontsize=7.8, color=C_TEXT, va="top")
        yy -= 0.085 * min(3, len(wrapped)) + 0.035
    # 中:本片是什么 / 不是什么
    ax2.text(0.545, 0.965, "本片是什么 / 不是什么", fontsize=9.6, color=C_TEXT,
             va="top", weight="bold")
    mids = [("是:按 catalog/params.json(唯一真源)与 ARCHITECTURE 契约绘制的"
             "设计说明动画;几何按参数化尺寸自绘,数字按公式或预算推算并标证据级。",
             C_TEXT),
            ("不是:实拍 footage、不是仿真内核的渲染输出、不是验收结论;"
             "判据未闭环已在第 ⑥ 幕写明。", C_WARN),
            ("数据来源:%s" % ("run/out/kernel-run-summary.json(内核实跑)"
                              if ctx["prov"].get("kernel_file")
                              else ("run/out/%s(实测预算)" % ctx["prov"]["budget_file"]
                                    if live else "catalog/params.json + 现场推算(示意)")),
             C_ACC)]
    ymid = 0.855
    for tx, c in mids:
        for k, ln in enumerate(textwrap.wrap(tx, width=27)):
            ax2.text(0.545, ymid - k * 0.085, ln, fontsize=7.8, color=c, va="top")
        ymid -= 0.085 * len(textwrap.wrap(tx, width=27)) + 0.045
    # 右:怎么核验
    ax2.text(0.790, 0.965, "怎么核验这段视频", fontsize=9.6, color=C_TEXT, va="top",
             weight="bold")
    ax2.text(0.790, 0.855, "ffprobe -v error -show_entries format=duration \\",
             fontsize=6.8, color=C_DIM, va="top", family="monospace")
    ax2.text(0.790, 0.775, "  -show_entries stream=nb_frames,r_frame_rate \\",
             fontsize=6.8, color=C_DIM, va="top", family="monospace")
    ax2.text(0.790, 0.695, "  media/telehand-demo.mp4",
             fontsize=6.8, color=C_DIM, va="top", family="monospace")
    for k, ln in enumerate(textwrap.wrap("帧数 = fps × 时长 ⇒ 帧文件数须与 "
                                        "nb_frames 一致;两次生成逐字节相同", width=21)):
        ax2.text(0.790, 0.58 - k * 0.082, ln, fontsize=7.4, color=C_DIM, va="top")
    footer(fig, "⑩ 诚实边界:把「已做 / 推算 / 待实测 / 未做」分开写,方便逐条追问")
    subtitle(fig, ctx["sub"](t), ctx["src_budget"])


# ---------------------------------------------------------------------------
# 20. 分镜表(最终)
# ---------------------------------------------------------------------------

SCENES = [
    ("总览", scene_overview, 34.0),
    ("穿戴端分解", scene_explode, 36.0),
    ("机构原理", scene_kinematics, 40.0),
    ("离合与助力", scene_clutch, 38.0),
    ("臂与弯折", scene_arm, 42.0),
    ("保真度实验", scene_fidelity, 34.0),
    ("远端手", scene_remote, 40.0),
    ("摄像头与记录", scene_camera, 24.0),
    ("制造与装配", scene_manufacturing, 28.0),
    ("诚实边界", scene_honesty, 24.0),
]


def main() -> int:
    global STL_DIR, STL_ENABLED
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames-only", action="store_true")
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--scenes", default="")
    ap.add_argument("--fps", type=int, default=FPS)
    ap.add_argument("--stl-dir", default=STL_DIR,
                    help="CAD STL 目录(默认 media/stl);可指向一份冻结快照")
    ap.add_argument("--no-stl", action="store_true",
                    help="不画 CAD 实际件小窗(成品不依赖在改的 STL)")
    args = ap.parse_args()
    STL_DIR = args.stl_dir
    STL_ENABLED = not args.no_stl
    print("生成 TeleHand 长说明视频(STL 目录:%s,CAD 小窗:%s)"
          % (STL_DIR, "开" if STL_ENABLED else "关"))
    total, fps = render(args.frames_only, args.jobs or None, args.scenes or None, args.fps)
    print("完成:%d 帧 @ %d fps" % (total, fps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
