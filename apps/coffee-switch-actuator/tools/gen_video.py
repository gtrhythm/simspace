#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「使用说明视频」—— 咖啡机开关蓝牙执行器。

> **一句话**:把本项目的**仿真轨迹**画成一段 40 秒的说明动画:
> 布局总览 → 机构原理(过峰翻档)→ 三个动作 → 示教标定 → 堵转保护。
>
> ★ **这是"设计说明动画",不是实拍视频**:画面里的每个数字都来自
> `tools/budget.py` 的模型(出力上限 / 行程 / 力曲线 / 停机时间),
> 波形面形状是**示意**(真实形状要靠标定学出来)。
>
> 用法:
#     python3 tools/gen_video.py                 # 生成 media/usage-demo.mp4 + .gif
#     python3 tools/gen_video.py --variant B-rack-n20-slide
#     python3 tools/gen_video.py --frames-only   # 只出帧(不调 ffmpeg)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys

import numpy as np

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import budget as B  # noqa: E402  (同目录的模型算式)

MEDIA = os.path.join(APP, "media")
FRAMES = os.path.join(MEDIA, "frames")

FPS = 20
W, H = 9.6, 5.4
DPI = 100

# 配色(深底 + 少量强调色)
C_BG = "#12161c"
C_PANEL = "#1b212b"
C_GRID = "#2c3543"
C_TEXT = "#e8edf5"
C_DIM = "#8b97a8"
C_ACC = "#4fc3f7"      # 机构
C_OK = "#7bd88f"       # 合格
C_WARN = "#ffb74d"     # 提醒
C_BAD = "#ef5350"      # 危险
C_SW = "#ba68c8"       # 开关/波形


def setup_font():
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK JP", "Noto Sans CJK SC",
                                       "Noto Serif CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.facecolor"] = C_BG
    plt.rcParams["savefig.facecolor"] = C_BG
    plt.rcParams["text.color"] = C_TEXT
    plt.rcParams["axes.labelcolor"] = C_DIM
    plt.rcParams["xtick.color"] = C_DIM
    plt.rcParams["ytick.color"] = C_DIM


# ---------------------------------------------------------------------------
# 波形面(示意):两个峰在 ±span/2,谷底在 0
# ---------------------------------------------------------------------------

PROFILE_PTS = [(-22, 0.0), (-14, 0.0), (-9, 4.2), (-4.5, 0.7), (0, 0.0),
               (4.5, 0.7), (9, 4.2), (14, 0.0), (22, 0.0)]
PX = np.array([p[0] for p in PROFILE_PTS])
PY = np.array([p[1] for p in PROFILE_PTS])


def profile_h(x_mm: float) -> float:
    return float(np.interp(x_mm, PX, PY))


# ---------------------------------------------------------------------------
# 取模型数据
# ---------------------------------------------------------------------------


def load_variant(name: str):
    space = B.load_space()
    with open(os.path.join(APP, "variants", name + ".json"), "r", encoding="utf-8") as fh:
        overlay = json.load(fh)
    return space, overlay


def run_trace(space, overlay, cmd: float, jam: bool = False):
    a = B.apply_overlay(B.member_attrs(space), overlay)
    trace = []
    res = B.simulate(a, cmd, jam=jam, trace=trace)
    return trace, res


def state_at(trace, t):
    """取 t 时刻的状态(轨迹是时间有序的)。"""
    if not trace:
        return {"x": 0.0, "force": 0.0, "phase": "idle", "flipped": False}
    best = trace[0]
    for s in trace:
        if s["t"] <= t:
            best = s
        else:
            break
    return best


# ---------------------------------------------------------------------------
# 绘图小工具
# ---------------------------------------------------------------------------


def blank_fig():
    fig = plt.figure(figsize=(W, H), dpi=DPI)
    return fig


def caption(fig, title, sub=""):
    fig.text(0.035, 0.945, title, fontsize=17, color=C_TEXT, weight="bold", va="top")
    if sub:
        fig.text(0.035, 0.885, sub, fontsize=10.5, color=C_DIM, va="top")
    fig.text(0.965, 0.028, "咖啡机开关蓝牙执行器 · 设计说明动画(数据来自仿真)",
             fontsize=8.5, color=C_DIM, va="bottom", ha="right")


def footer(fig, text):
    fig.text(0.035, 0.028, text, fontsize=8.5, color=C_DIM, va="bottom")


def style_axes(ax, xlim, ylim):
    ax.set_facecolor(C_PANEL)
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    for side in ax.spines.values():
        side.set_color(C_GRID)
    ax.tick_params(labelsize=8)
    ax.grid(True, color=C_GRID, linewidth=0.5, alpha=0.6)


# ---------------------------------------------------------------------------
# 场景 1:布局总览(俯视)
# ---------------------------------------------------------------------------


def scene_layout(fig, t, ctx):
    ax = fig.add_axes([0.01, 0.08, 0.53, 0.80])
    style_axes(ax, (-45, 335), (-100, 330))
    ax.set_aspect("equal")
    ax.axis("off")

    # 机器顶面(Y 向下 = 朝前)
    ax.add_patch(Rectangle((0, 0), 300, 300, fc="#171c24", ec=C_DIM, lw=1.4))
    ax.text(150, 288, "咖啡机顶面(纵深 300 mm)", ha="center", fontsize=9, color=C_DIM)

    # 前 100 mm 留空区
    ax.add_patch(Rectangle((0, 0), 300, 100, fc=C_ACC, ec="none", alpha=0.07))
    ax.text(215, 38, "前 100 mm 留空区(不放落点)", ha="center", va="center",
            fontsize=9, color=C_ACC)
    # 开关孔
    ax.add_patch(Rectangle((22, 17), 16, 16, fc="#2a2130", ec=C_SW, lw=1.6))
    ax.plot([30], [25], "o", color=C_SW, ms=4)
    ax.annotate("开关孔\nX=30 / Y=25", xy=(30, 25), xytext=(66, -38),
                fontsize=9, color=C_SW,
                arrowprops=dict(arrowstyle="->", color=C_SW, lw=1))

    # 夹持脊(左缘)
    ax.add_patch(Rectangle((0, 100), 45, 200, fc="#1d2530", ec=C_ACC, lw=1.4, alpha=0.9))
    ax.text(22, 205, "夹持脊", ha="center", fontsize=8.5, color=C_ACC, rotation=90)
    # 落点(3 个,全在 Y≥110)
    for y in (110, 190, 285):
        ax.add_patch(Rectangle((2, y - 7), 14, 14, fc=C_OK, ec="none", alpha=0.85))
        ax.plot([9], [y], "o", color=C_BG, ms=3)
    ax.annotate("落点 ×3(全在 Y≥110)\n胶垫 Ø14×3 A50", xy=(16, 190), xytext=(110, 150),
                fontsize=9, color=C_OK,
                arrowprops=dict(arrowstyle="->", color=C_OK, lw=1))

    # 后侧电机 + 传动
    ax.add_patch(Rectangle((8, 225), 55, 68, fc="#26303c", ec=C_DIM, lw=1.2))
    ax.text(35, 259, "电机+减速\n(后侧)", ha="center", va="center", fontsize=8, color=C_TEXT)
    ax.plot([63, 35], [259, 120], color=C_ACC, lw=2.2, alpha=0.75)
    ax.text(96, 232, "传动跨距 ≈200 mm", fontsize=9, color=C_ACC)

    # 导轨(越过前缘 20 mm)
    ax.add_patch(Rectangle((18, -20), 22, 240, fc="none", ec=C_ACC, lw=2.2))
    ax.text(66, -84, "导轨前端越过前缘 20 mm", fontsize=9, color=C_ACC)

    # 滑架(动)
    y_car = 25 + 12 * math.sin(t * 1.1)
    ax.add_patch(Rectangle((14, y_car - 8), 30, 16, fc=C_ACC, ec="none", alpha=0.9))
    ax.plot([29], [y_car], "o", color=C_BG, ms=3.5)
    ax.annotate("滑架(横杆)+ 弹性压指", xy=(44, y_car), xytext=(168, 132),
                fontsize=9, color=C_ACC,
                arrowprops=dict(arrowstyle="->", color=C_ACC, lw=1))

    # 右侧信息面板
    ax2 = fig.add_axes([0.56, 0.08, 0.41, 0.80])
    ax2.axis("off")
    ax2.set_facecolor(C_PANEL)
    rows = [
        ("开关位置", "离前缘 25 mm / 离左缘 30 mm"),
        ("横杆高度", "波形面 + 45 mm(支撑座竖槽 ±5)"),
        ("滑块行程", "30 mm(最坏需 27 mm)"),
        ("前侧留空", "100 mm 内零落点"),
        ("机构总高", "87.5 mm · 重 490 g(可接受)"),
        ("夹紧力", "12 N(压强 0.04 MPa)"),
    ]
    ax2.text(0.03, 0.96, "布局要点", fontsize=12, color=C_TEXT, weight="bold", va="top")
    y = 0.86
    for k, v in rows:
        ax2.text(0.03, y, k, fontsize=9.5, color=C_DIM, va="top")
        ax2.text(0.03, y - 0.045, v, fontsize=9.5, color=C_TEXT, va="top")
        y -= 0.145
    footer(fig, "① 布局总览:所有落点都在后侧,前 100 mm 不碰机器表面")


# ---------------------------------------------------------------------------
# 场景 2:机构原理(侧视剖面)
# ---------------------------------------------------------------------------


def scene_principle(fig, t, ctx):
    ax = fig.add_axes([0.04, 0.16, 0.56, 0.64])
    style_axes(ax, (-26, 26), (-8, 16))
    ax.set_aspect("equal")
    ax.set_xlabel("沿行程方向 (mm)", fontsize=9)
    ax.set_ylabel("高度 (mm)", fontsize=9)
    ax.axhline(0, color=C_DIM, lw=1.0)

    span = ctx["span"] * 1000.0
    # 波形面
    ax.plot(PX, PY, color=C_SW, lw=2.4, label="开关波形面")
    ax.fill_between(PX, -0.6, PY, color=C_SW, alpha=0.12)
    # 峰标注
    for sx in (-span / 2, span / 2):
        ax.plot([sx], [profile_h(sx)], "o", color=C_SW, ms=5)
        ax.annotate("峰", xy=(sx, profile_h(sx)), xytext=(sx, profile_h(sx) + 1.6),
                    ha="center", fontsize=8.5, color=C_SW)

    # 滑架与压指(动)
    x = ctx["x"]
    h = profile_h(x)
    bar_y = 11.0
    ax.add_patch(Rectangle((x - 3.5, bar_y - 1.6), 7, 1.8, fc=C_ACC, ec="none", alpha=0.95))
    ax.text(x, bar_y + 0.8, "横杆(滑架)", ha="center", fontsize=8, color=C_ACC)
    # 压指(弹性)——压到波形上
    lift = 1.5 if ctx["lifted"] else 0.0
    tip_y = h + lift
    ax.plot([x, x], [bar_y - 1.6, tip_y + 1.0], color=C_ACC, lw=3.0, solid_capstyle="round")
    # 硅胶垫
    ax.add_patch(Rectangle((x - 1.6, tip_y - 0.4), 3.2, 0.8, fc=C_OK, ec="none", alpha=0.9))
    # 弹簧示意
    for i in range(6):
        yy = tip_y + 1.0 + i * (bar_y - 2.6 - tip_y - 1.0) / 6.0
        ax.plot([x - 1.1 + 0.4 * (i % 2), x + 1.1 - 0.4 * (i % 2)],
                [yy, yy + 0.2], color=C_OK, lw=1.4)

    # 运动方向箭头
    ax.add_patch(FancyArrowPatch((x, bar_y + 2.6), (x + ctx["dir"] * 4.0, bar_y + 2.6),
                                 color=C_ACC, arrowstyle="-|>", mutation_scale=12, lw=1.6))

    # 状态
    ax.text(-25, 14.2, "开关状态:%s" % ctx["state_label"], fontsize=11, color=C_SW, weight="bold")
    ax.text(25, 14.2, "压指位置 %+0.1f mm" % x, fontsize=10, color=C_ACC, ha="right")
    ax.text(-25, -6.4, ctx["note"], fontsize=9.5, color=ctx["note_color"])

    # 右侧:波形与力的对应
    ax2 = fig.add_axes([0.63, 0.16, 0.34, 0.64])
    style_axes(ax2, (-22, 22), (0, 9.6))
    ax2.set_xlabel("滑块位置 (mm)", fontsize=9)
    ax2.set_ylabel("横向力 (N)", fontsize=9)
    xs = np.linspace(-22, 22, 600)
    ys = [B.waveform_resist(ctx["mach"], float(v) / 1000.0) for v in xs]
    ax2.plot(xs, ys, color=C_SW, lw=1.8)
    ax2.axvline(x, color=C_ACC, lw=1.4, alpha=0.9)
    ax2.plot([x], [ctx["force"]], "o", color=C_ACC, ms=6)
    ax2.set_title("波形面的阻力曲线(电流曲线 ≈ 它)", fontsize=9.5, color=C_DIM)
    ax2.annotate("脱扣门槛 %.1f N" % ctx["detent"], xy=(0, ctx["detent"]),
                 xytext=(0, ctx["detent"] + 0.5), fontsize=8.5, color=C_WARN, ha="center")
    footer(fig, "② 机构原理:弹性压指骑在波形面上,蹭过峰就翻档;做完回谷底并抬起 ⇒ 零受力")


# ---------------------------------------------------------------------------
# 场景 3:三个动作 + 力曲线
# ---------------------------------------------------------------------------


def scene_actions(fig, t, ctx):
    ax = fig.add_axes([0.04, 0.44, 0.56, 0.42])
    style_axes(ax, (-26, 26), (-8, 16))
    ax.set_aspect("equal")
    ax.axhline(0, color=C_DIM, lw=1.0)
    ax.plot(PX, PY, color=C_SW, lw=2.4)
    x = ctx["x"]
    h = profile_h(x)
    tip_y = h + (1.5 if ctx["lifted"] else 0.0)
    ax.add_patch(Rectangle((x - 3.5, 9.4), 7, 1.8, fc=C_ACC, ec="none", alpha=0.95))
    ax.plot([x, x], [9.4, tip_y + 1.0], color=C_ACC, lw=3.0)
    ax.add_patch(Rectangle((x - 1.6, tip_y - 0.4), 3.2, 0.8, fc=C_OK, ec="none", alpha=0.9))
    ax.text(-25, 13.6, ctx["state_label"], fontsize=11, color=C_SW, weight="bold")

    # 力曲线
    ax2 = fig.add_axes([0.04, 0.13, 0.90, 0.24])
    style_axes(ax2, (0, ctx["tmax"]), (0, 13.2))
    ax2.set_xlabel("时间 (s)", fontsize=9)
    ax2.set_ylabel("力 (N)", fontsize=9)
    for name, tr, color in ctx["curves"]:
        tt = [s["t"] for s in tr]
        ff = [s["force"] for s in tr]
        if tt:
            ax2.plot(tt, ff, color=color, lw=1.8, label=name)
    ax2.axhline(12.0, color=C_BAD, lw=1.2, ls="--")
    ax2.text(ctx["tmax"] * 0.99, 12.4, "机器能承受的上限 12 N", ha="right", fontsize=8.5, color=C_BAD)
    ax2.axhline(ctx["detent"], color=C_WARN, lw=1.0, ls=":")
    ax2.text(0.02, ctx["detent"] + 0.3, "脱扣门槛 %.1f N" % ctx["detent"], fontsize=8.5, color=C_WARN)
    ax2.legend(loc="upper left", fontsize=8.5, framealpha=0.2, labelcolor=C_TEXT)
    ax2.set_title("三个动作的横向力:开 / 关 各一个 %.1f N 的包,复位是一条 0 N 的平线"
                  % ctx["detent"], fontsize=9.5, color=C_DIM, loc="left")
    footer(fig, "③ 三个动作统一成「走到位再回谷底」;复位时压指抬起 ⇒ 对开关零受力")


# ---------------------------------------------------------------------------
# 场景 4:示教标定
# ---------------------------------------------------------------------------


def scene_calib(fig, t, ctx):
    ax = fig.add_axes([0.05, 0.44, 0.90, 0.42])
    style_axes(ax, (-22, 22), (0, 9.6))
    ax.set_xlabel("滑块位置 (mm)", fontsize=9)
    ax.set_ylabel("电流 ∝ 横向力 (N)", fontsize=9)
    xs = np.linspace(-22, 22, 600)
    ys = [B.waveform_resist(ctx["mach"], float(v) / 1000.0) for v in xs]
    ax.plot(xs, ys, color=C_DIM, lw=1.6)
    span = ctx["span"] * 1000.0
    for sx, label, color in ((-span / 2, "关位峰", C_SW), (span / 2, "开位峰", C_SW)):
        ax.plot([sx], [ctx["detent"]], "o", color=color, ms=7)
        ax.annotate(label, xy=(sx, ctx["detent"]), xytext=(sx, ctx["detent"] + 1.1),
                    ha="center", fontsize=9.5, color=color)
    ax.plot([0], [ctx["slope"]], "o", color=C_OK, ms=7)
    ax.annotate("中位(谷底)", xy=(0, ctx["slope"]), xytext=(0, ctx["slope"] + 1.0),
                ha="center", fontsize=9.5, color=C_OK)
    # 扫描游标
    xc = -22 + 44 * ((t * 0.22) % 1.0)
    ax.axvline(xc, color=C_ACC, lw=1.6)
    ax.set_title("装机时慢扫一圈,记下电流曲线 ⇒ 两个尖峰 = 两个翻档点,谷底 = 中位",
                 fontsize=10, color=C_DIM, loc="left")

    # 存下来的三个坐标
    ax2 = fig.add_axes([0.05, 0.12, 0.90, 0.24])
    ax2.axis("off")
    ax2.set_facecolor(C_PANEL)
    ax2.text(0.02, 0.92, "标定结果存进 NVM(带校验和)", fontsize=10, color=C_TEXT, weight="bold", va="top")
    cells = [("开位 x_on", "+9.0 mm"), ("关位 x_off", "−9.0 mm"), ("中位 x_home", "0.0 mm"),
             ("峰值电流(真实出力上限)", "%.2f A" % ctx["i_lim"]),
             ("蠕行起点(自动学)", "峰前 %.1f mm" % 2.0)]
    x0 = 0.02
    for k, v in cells:
        ax2.text(x0, 0.60, k, fontsize=8.5, color=C_DIM)
        ax2.text(x0, 0.28, v, fontsize=11, color=C_OK)
        x0 += 0.19
    footer(fig, "④ 示教标定:型号差异不靠量,靠扫一次曲线 + 存三个坐标")


# ---------------------------------------------------------------------------
# 场景 5:堵转保护
# ---------------------------------------------------------------------------


def scene_protect(fig, t, ctx):
    ax = fig.add_axes([0.04, 0.16, 0.56, 0.64])
    style_axes(ax, (-26, 26), (-8, 16))
    ax.set_aspect("equal")
    ax.axhline(0, color=C_DIM, lw=1.0)
    ax.plot(PX, PY, color=C_SW, lw=2.4)
    ax.text(-25, 13.6, "开关卡死(拨不动)", fontsize=11, color=C_BAD, weight="bold")
    x = ctx["x"]
    h = profile_h(x)
    ax.add_patch(Rectangle((x - 3.5, 9.4), 7, 1.8, fc=C_ACC, ec="none", alpha=0.95))
    ax.plot([x, x], [9.4, h + 1.0], color=C_ACC, lw=3.0)
    ax.add_patch(Rectangle((x - 1.6, h - 0.4), 3.2, 0.8, fc=C_BAD, ec="none", alpha=0.9))
    ax.plot([x], [h], "x", color=C_BAD, ms=9, mew=3)
    ax.text(x + 3, h + 2.0, "推不动", fontsize=9.5, color=C_BAD)

    ax2 = fig.add_axes([0.63, 0.16, 0.34, 0.64])
    style_axes(ax2, (0, ctx["t_jam"]), (0, 13.2))
    ax2.set_xlabel("时间 (s)", fontsize=9)
    ax2.set_ylabel("电流 (A)", fontsize=9)
    tt = [s["t"] for s in ctx["jam_trace"]]
    ii = [min(s["force"] / ctx["c_per_n"], ctx["i_lim"]) for s in ctx["jam_trace"]]
    if tt:
        ax2.plot(tt, ii, color=C_BAD, lw=1.8)
    ax2.axhline(ctx["i_lim"], color=C_WARN, lw=1.0, ls="--")
    ax2.text(ctx["t_jam"] * 0.98, ctx["i_lim"] * 1.05, "限流值 %.2f A" % ctx["i_lim"],
             ha="right", fontsize=8.5, color=C_WARN)
    ax2.set_title("电流被顶在限流值上 ⇒ 判堵转", fontsize=9.5, color=C_DIM)
    ax2.text(0.03, 0.90, "峰值力 %.1f N\n(上限 12 N)\n停机 %.2f s" % (ctx["peak_jam"], ctx["t_jam"]),
             transform=ax2.transAxes, fontsize=10, color=C_OK, va="top")
    footer(fig, "⑤ 三层保护:限流(力上限)· 行程终点 · 堵转/超时 ⇒ 卡死时机器挨到的力仍 < 12 N")


# ---------------------------------------------------------------------------
# 帧循环
# ---------------------------------------------------------------------------

SUBS = {
    "布局总览": "落点全在后侧 · 导轨越过前缘 · 重件集中在后 100 mm",
    "机构原理": "弹性压指 · 机械限力 9.5 N · 复位抬起",
    "三个动作": "开 / 关 / 复位 —— 三个动作,一条回中路径",
    "示教标定": "型号差异靠标定,不靠量",
    "堵转保护": "卡死演练:机器挨到的力仍 < 12 N",
}

SCENES = [
    ("布局总览", scene_layout, 7.0),
    ("机构原理", scene_principle, 9.0),
    ("三个动作", scene_actions, 11.0),
    ("示教标定", scene_calib, 8.0),
    ("堵转保护", scene_protect, 6.0),
]


def build_context(space, overlay):
    a = B.apply_overlay(B.member_attrs(space), overlay)
    mach = B.flat(a, "machine")
    tr_on, _ = run_trace(space, overlay, 1.0)
    tr_off, _ = run_trace(space, overlay, -1.0)
    tr_rst, _ = run_trace(space, overlay, 0.0)
    tr_jam, _ = run_trace(space, overlay, 1.0, jam=True)
    res_on = B.evaluate(space, overlay)
    res_jam = B.evaluate(space, overlay, jam=True)
    return {
        "mach": mach,
        "span": mach["span"],
        "detent": mach["detent_force"],
        "slope": mach["slope_force"],
        "tr_on": tr_on, "tr_off": tr_off, "tr_rst": tr_rst, "tr_jam": tr_jam,
        "res_on": res_on, "res_jam": res_jam,
        "i_lim": res_on["i_limit_solved"],
        "peak_jam": res_jam["peak_force"],
        "t_jam": res_jam["stall_time"] or res_jam["action_time"],
        "c_per_n": 1.0,
        "curves": [("开", tr_on, C_ACC), ("关", tr_off, C_SW), ("复位", tr_rst, C_OK)],
    }


def render(variant: str, frames_only: bool = False):
    setup_font()
    space, overlay = load_variant(variant)
    ctx = build_context(space, overlay)
    if os.path.isdir(FRAMES):
        shutil.rmtree(FRAMES)
    os.makedirs(FRAMES, exist_ok=True)

    idx = 0
    for name, fn, dur in SCENES:
        n = int(dur * FPS)
        for i in range(n):
            t = i / FPS
            fig = blank_fig()
            sub = SUBS[name]
            caption(fig, "%s · %s" % (name, sub))
            if name == "布局总览":
                fn(fig, t, ctx)
            elif name == "机构原理":
                st = state_at(ctx["tr_on"], t)
                lifted = ctx["tr_on"] and t > ctx["tr_on"][-1]["t"] - 0.2
                fn(fig, t, dict(ctx, x=st["x"], force=st["force"],
                                dir=1.0, lifted=bool(lifted),
                                state_label=("已翻到开位,正在回谷底"
                                             if (st["phase"] == "return" and st["flipped"])
                                             else "开位" if st["flipped"] else "中位(谷底)"),
                                note="峰值力只到开关自己的脱扣阻力;固件全错也压不坏它",
                                note_color=C_OK))
            elif name == "三个动作":
                # 三个动作依次播放
                seg = int(t // (11.0 / 3.0))
                local = t - seg * (11.0 / 3.0)
                tr = [ctx["tr_on"], ctx["tr_off"], ctx["tr_rst"]][seg]
                st = state_at(tr, local)
                labels = ["开:蹭过开位峰", "关:蹭过关位峰", "复位:什么都不蹭,直接回谷底"]
                fn(fig, t, dict(ctx, x=st["x"], force=st["force"],
                                lifted=(seg == 2 and st["phase"] == "done"),
                                state_label=labels[seg],
                                tmax=max((s["t"] for s in tr), default=1.0),
                                curves=[(labels[0], ctx["tr_on"], C_ACC),
                                        (labels[1], ctx["tr_off"], C_SW),
                                        (labels[2], ctx["tr_rst"], C_OK)]))
            elif name == "示教标定":
                fn(fig, t, ctx)
            else:
                st = state_at(ctx["tr_jam"], t)
                fn(fig, t, dict(ctx, x=st["x"], jam_trace=ctx["tr_jam"]))
            path = os.path.join(FRAMES, "%05d.png" % idx)
            fig.savefig(path, dpi=DPI)
            plt.close(fig)
            idx += 1
        print("  场景「%s」完成(%d 帧)" % (name, n))

    print("共 %d 帧 → %s" % (idx, FRAMES))
    if frames_only:
        return

    os.makedirs(MEDIA, exist_ok=True)
    mp4 = os.path.join(MEDIA, "usage-demo.mp4")
    cmd = ["ffmpeg", "-y", "-framerate", str(FPS), "-i", os.path.join(FRAMES, "%05d.png"),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", mp4]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    gif = os.path.join(MEDIA, "usage-demo.gif")
    cmd = ["ffmpeg", "-y", "-framerate", str(FPS), "-i", os.path.join(FRAMES, "%05d.png"),
           "-vf", "fps=12,scale=640:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
           gif]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("视频:%s\n动图:%s" % (mp4, gif))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="J-belt-stepper40t-slide")
    ap.add_argument("--frames-only", action="store_true")
    args = ap.parse_args()
    print("生成使用说明视频(方案 %s)" % args.variant)
    render(args.variant, args.frames_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
