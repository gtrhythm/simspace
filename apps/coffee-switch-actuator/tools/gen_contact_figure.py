#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""画"执行器 ↔ 开关"的**接触界面剖面图**(带力标注)—— 回答"靠什么机构碰开关"。

> 剖面 = 沿运动方向的 Y-Z 剖面(X=30)。
> 画出:波形面 · 弹性压指(刚性芯)· 竖直跟随弹簧 · 侧向弹性座(横向力上限)·
> 硅胶垫 · 抬起凸轮 · 以及各处力的数值与方向。

用法:
    python3 tools/gen_contact_figure.py
"""

from __future__ import annotations

import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)

MEDIA = os.path.join(APP, "media")

C_BG = "#ffffff"
C_TEXT = "#1a1a1a"
C_DIM = "#5a6472"
C_WAVE = "#b03a48"
C_FINGER = "#1f6fb2"
C_SPRING = "#2e8b57"
C_PAD = "#e0a030"
C_SEAT = "#7d5ba6"
C_CAM = "#4a4a4a"

plt.rcParams["font.sans-serif"] = ["Noto Sans CJK JP", "Noto Sans CJK SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def wave_z(y, span=20.0, pitch=10.0, rise=2.0, z0=6.0, cy=25.0):
    # 峰在 cy ± pitch/2,谷底在 cy ⇒ 两个峰 + 一个谷
    return z0 + rise * 0.5 * (1 - np.cos(2 * np.pi * (y - cy) / pitch))


def main() -> int:
    fig = plt.figure(figsize=(11.5, 7.4), dpi=130)
    ax = fig.add_axes([0.06, 0.10, 0.60, 0.80])
    ax.set_facecolor(C_BG)
    ax.set_xlim(6, 46)
    ax.set_ylim(-4, 26)
    ax.set_xlabel("沿运动方向 Y (mm)", fontsize=10, color=C_DIM)
    ax.set_ylabel("高度 Z (mm)", fontsize=10, color=C_DIM)
    ax.tick_params(labelsize=9, colors=C_DIM)
    for sp in ax.spines.values():
        sp.set_color("#c8ccd4")

    # —— 机器顶面 + 波形面 ——
    ax.add_patch(plt.Rectangle((6, -4), 40, 4.0, fc="#eceff3", ec="#9aa3af", lw=1.2))
    ax.text(6.4, -3.2, "机器顶面", fontsize=9, color=C_DIM)
    ys = np.linspace(13, 37, 240)
    ax.plot(ys, wave_z(ys), color=C_WAVE, lw=2.6)
    ax.fill_between(ys, 4.0, wave_z(ys), color=C_WAVE, alpha=0.13)
    ax.text(25.0, 3.6, "开关的波形面:两个峰 = 两个翻档点,峰距 20 mm", fontsize=9.5,
            color=C_WAVE, ha="center")
    for yy in (20.0, 30.0):
        ax.plot([yy], [wave_z(yy)], "o", color=C_WAVE, ms=6)
        ax.annotate("峰", xy=(yy, wave_z(yy)), xytext=(yy, wave_z(yy) + 1.6),
                    ha="center", fontsize=10, color=C_WAVE)

    # —— 压指(刚性芯)——
    fx = 25.0                                   # 压指当前所在的 Y(谷底附近)
    top = 21.0
    ax.add_patch(plt.Rectangle((fx - 6, top), 12, 6.0, fc=C_FINGER, ec="none", alpha=0.10))
    ax.add_patch(plt.Rectangle((fx - 6, top), 12, 1.6, fc=C_FINGER, ec="none", alpha=0.9))
    ax.text(fx, top + 4.4, "弹性压指(刚性芯 PA-CF 12×12,I_x=1748 mm⁴)",
            ha="center", fontsize=10, color=C_FINGER)

    # —— 竖直跟随弹簧(柱塞)——
    y_spring = fx
    z0s, z1s = wave_z(y_spring) + 1.0, top
    n = 8
    for i in range(n):
        yy = z0s + (z1s - z0s) * i / n
        ax.plot([y_spring - 1.4 + 0.5 * (i % 2), y_spring + 1.4 - 0.5 * (i % 2)],
                [yy, yy + (z1s - z0s) / n * 0.6], color=C_SPRING, lw=2.0)
    ax.annotate("竖直跟随弹簧\nk=0.25 N/mm · 预压 0.8 N\n行程 4 mm(贴着波形起伏)",
                xy=(y_spring + 1.6, (z0s + z1s) / 2), xytext=(31.5, 15.0),
                fontsize=9.5, color=C_SPRING,
                arrowprops=dict(arrowstyle="->", color=C_SPRING, lw=1.2))

    # —— 硅胶垫(真正的接触面)——
    zt = wave_z(y_spring)
    ax.add_patch(plt.Rectangle((y_spring - 4, zt - 0.05), 8, 1.4, fc=C_PAD, ec="none", alpha=0.95))
    ax.annotate("硅胶垫 Ø8×2 A50(柔性接触面)\n压强 1.3/50 = 0.026 MPa",
                xy=(y_spring + 4.0, zt + 0.6), xytext=(31.0, 1.6),
                fontsize=9.5, color="#9a6a10",
                arrowprops=dict(arrowstyle="->", color=C_PAD, lw=1.2))

    # —— 侧向弹性座(横向力上限)——
    ax.add_patch(plt.Rectangle((fx - 6, top + 1.6), 12, 2.0, fc=C_SEAT, ec="none", alpha=0.55))
    ax.annotate("侧向弹性座 k=4 N/mm · 预压 1.5 N · 机械限位 2 mm\n"
                "⇒ 横向力上限 = 1.5 + 4×2 = **9.5 N**(机械封顶,与固件无关)",
                xy=(fx - 6, top + 2.6), xytext=(7.2, 17.6),
                fontsize=10, color=C_SEAT,
                arrowprops=dict(arrowstyle="->", color=C_SEAT, lw=1.2))

    # —— 抬起凸轮(复位时抬起)——
    ax.add_patch(plt.Rectangle((fx + 7.5, 4.0), 4.5, 1.0, fc=C_CAM, ec="none", alpha=0.9))
    ax.plot([fx + 7.5, fx + 12.0], [5.0, 6.3], color=C_CAM, lw=1.8)
    ax.annotate("抬起凸轮:复位位把压指抬起 1.5 mm\n⇒ 离面 ≥0.5 mm ⇒ 残余力 0 N",
                xy=(fx + 12, 6.2), xytext=(7.2, 9.0),
                fontsize=9.5, color=C_CAM,
                arrowprops=dict(arrowstyle="->", color=C_CAM, lw=1.2))

    # —— 力的标注 ——
    ax.annotate("", xy=(fx - 7.5, zt + 0.6), xytext=(fx - 2.0, zt + 0.6),
                arrowprops=dict(arrowstyle="-|>", color="#c62828", lw=2.4))
    ax.text(fx - 8.0, zt + 1.4, "横向力(过峰)", fontsize=9.5, color="#c62828", ha="center")
    ax.annotate("", xy=(fx + 1.5, zt + 5.2), xytext=(fx + 1.5, zt + 1.4),
                arrowprops=dict(arrowstyle="-|>", color="#2e8b57", lw=2.0))
    ax.text(fx + 2.4, zt + 3.6, "竖直预压 0.8~1.3 N", fontsize=9.5, color="#2e8b57")

    # —— 右侧文字栏 ——
    ax2 = fig.add_axes([0.69, 0.10, 0.30, 0.80])
    ax2.axis("off")
    ax2.text(0.0, 1.0, "接触界面:三件套", fontsize=13, color=C_TEXT, weight="bold", va="top")
    rows = [
        ("① 弹性压指(压头)", "刚性芯 PA-CF 12×12 + 4 条纵筋\n"
                             "I_x = 1748 mm⁴(≥1500 要求)\n作用:把横向力送进波形面"),
        ("② 竖直跟随弹簧", "k = 0.25 N/mm,预压 0.8 N,行程 4 mm\n"
                          "★ 让压指**贴着波形起伏**\n拖曳力 0.6×1.3 = 0.78 N(仅占 8 N 的 10%)"),
        ("③ 侧向弹性座", "k = 4 N/mm,预压 1.5 N,机械限位 2 mm\n"
                        "★ 横向力**机械封顶 9.5 N**\n(固件全错也压不坏开关)"),
        ("④ 硅胶垫 Ø8×2", "A50 硅胶,柔性接触面\n压强 0.026 MPa(对塑件无害)"),
        ("⑤ 抬起凸轮", "复位位抬起 1.5 mm ⇒ 离面 ≥0.5 mm\n★ 残余力 0 N(不停在谷底)"),
    ]
    y = 0.93
    for k, v in rows:
        ax2.text(0.0, y, k, fontsize=11, color=C_TEXT, weight="bold", va="top")
        y -= 0.055
        for line in v.split("\n"):
            ax2.text(0.0, y, line, fontsize=9.8, color=C_DIM, va="top")
            y -= 0.042
        y -= 0.035

    fig.text(0.06, 0.965, "执行器 ↔ 开关:接触界面剖面(Y-Z,X=30)", fontsize=15,
             color=C_TEXT, weight="bold", va="top")
    fig.text(0.06, 0.925, "原则:主体刚性(压指芯)+ 接触柔性(硅胶垫 + 两套弹簧)⇒ "
                          "既跟得动波形,又把力封在 9.5 N",
             fontsize=10.5, color=C_DIM, va="top")
    out = os.path.join(MEDIA, "contact-interface.png")
    fig.savefig(out, facecolor=C_BG)
    print("写出 %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
