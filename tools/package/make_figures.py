#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**成果可视化** —— 把「发射档产物现状」与「八案例物理覆盖度」画成两张能一眼看懂的图。

★ **为什么有它(2026-12-18)**:这两块的结论全是**表格数字**(文档里能读,但看不出量级对比)
  ⇒ ⇒ 「能看的东西」应该包含**本轮成果的可视化** ⇒ ⇒ 数据全部来自**实测**
  (发射档:tools/validate/measure_emission_profiles.py 的同一套口径;覆盖度:models/physics-cases.json
  + models/physics-coverage.json)⇒ ⇒ **图与文档同源**,不会各说各话。

用法: python3 tools/package/make_figures.py [--out-dir docs/design/figures]
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# ★ 设备短名**从清单读**(tools/apps.json 的 `names` 段)⇒ 工具里不再有逐 app 名字表
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import load_app_names

_names = load_app_names(ROOT)

sys.path.insert(0, os.path.join(ROOT, "tools", "validate"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

# 中文字体
for cand in ("Noto Sans CJK JP", "Noto Serif CJK JP"):
    if any(cand == f.name for f in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = cand
        break
plt.rcParams["axes.unicode_minus"] = False

APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
# ★ 图注(caption)**不等于**设备短名 ⇒ 清单的 `names` 段是短名,图注另存一张**覆盖表**;
#   ★ 覆盖表**没有**的 app ⇒ 退回清单短名 ⇒ ⇒ **不会 KeyError** ⇒ 新 app 一键入列
CAPTION = {"telehand": "telehand", "coffee-switch-actuator": "coffee 开关执行器",
           "lab-thermal": "lab 热管理", "laser-engraver": "激光雕刻机"}
C = {"facet": "#8b949e", "flat": "#58a6ff", "tree": "#bc8cff",
     "exact": "#3fb950", "gap": "#f85149", "part": "#d29922"}
PROFILE_LABEL = [("facet_profile", "①面片档"),
                 ("flat_profile", "②平面档"),
                 ("tree_profile", "③装配树档"),
                 ("exact_profile", "④精确档")]


def load_profiles():
    import measure_emission_profiles as mep
    out = {}
    for app in APPS:
        rec = mep.measure_app(app)
        out[app] = rec
    return out


def figure_profiles(profiles, out_png):
    fig, axes = plt.subplots(1, 4, figsize=(19, 5.6))
    app = "telehand"
    rec = profiles[app]
    keys = [k for k, _ in PROFILE_LABEL if k in rec]
    labels = [lab for k, lab in PROFILE_LABEL if k in rec]
    colors = [C["facet"] if k == "facet_profile" else
              C["flat"] if k == "flat_profile" else
              C["tree"] if k == "tree_profile" else C["exact"] for k in keys]

    def vals(fn):
        out = []
        for k in keys:
            d = rec[k]
            x = fn(d)
            out.append(0 if x is None else x)
        return out

    # A 文件大小
    ax = axes[0]
    v = [x / 1024.0 if x else 0 for x in vals(lambda d: d.get("bytes"))]
    b = ax.bar(range(len(keys)), v, color=colors)
    ax.set_yscale("log")
    for i, x in enumerate(v):
        note = f"{x:,.0f} KB" if x else "—"
        ax.text(i, max(x * 1.12, 1.0), note, ha="center", fontsize=9,
                va="bottom")
    ax.set_title("A · 文件大小(对数轴):精确档小 30–70 倍", fontsize=11)
    ax.set_ylabel("KB")

    # B 面数
    ax = axes[1]
    v = vals(lambda d: d.get("faces"))
    b = ax.bar(range(len(keys)), v, color=colors)
    for i, x in enumerate(v):
        ax.text(i, x * 1.15, f"{x:,.0f}", ha="center", fontsize=9)
    ax.set_title("B · 面数:「每三角一个平面」vs「真圆柱面」", fontsize=11)
    ax.set_ylabel("面")

    # C 命名覆盖
    ax = axes[2]
    v = vals(lambda d: d.get("product_names"))
    ax.bar(range(len(keys)), v, color=colors)
    for i, x in enumerate(v):
        ax.text(i, x + 1.5, f"{x}", ha="center", fontsize=9)
    ax.set_title("C · 成员命名覆盖(PRODUCT 名数)", fontsize=11)
    ax.set_ylabel("名")

    # D 逐台覆盖:精确档实体 vs 平面档实体(并排)
    ax = axes[3]
    xs, labs, ex_v, fl_v = [], [], [], []
    for i, a in enumerate(APPS):
        r = profiles[a]
        ex = r.get("exact_profile") or {}
        flat = r.get("flat_profile") or {}
        if ex.get("solids") is None or flat.get("solids") is None:
            continue
        xs.append(i); labs.append(CAPTION.get(a) or _names.get(a, a))
        ex_v.append(ex["solids"]); fl_v.append(flat["solids"])
    w = 0.38
    ax.bar([x - w / 2 for x in xs], fl_v, width=w, color=C["flat"], label="② 平面档")
    ax.bar([x + w / 2 for x in xs], ex_v, width=w, color=C["exact"], label="④ 精确档")
    for x, f, e in zip(xs, fl_v, ex_v):
        if f - e > 0:
            ax.text(x + w / 2, e + max(fl_v) * 0.02, f"缺 {f - e} 件", ha="center",
                    fontsize=9, color=C["gap"])
    ax.set_xticks(xs)
    ax.set_xticklabels(labs, fontsize=8, rotation=18, ha="right")
    ax.set_title("D · 精确档少了几件(口径:STEP 实体数;覆盖缺口非精度问题)", fontsize=11)
    ax.legend(fontsize=9)
    ax.set_ylabel("实体数")
    ax.grid(axis="y", alpha=0.25)

    for idx, ax in enumerate(axes):
        if idx < 3:
            ax.set_xticks(range(len(keys)))
            ax.set_xticklabels(labels, fontsize=8)
        ax.grid(axis="y", alpha=0.25)

    fig.suptitle("发射档产物现状(telehand 逐档 + 各台覆盖缺口)· 实测数据 · 2026-12-18",
                 fontsize=13, y=1.02)
    fig.tight_layout(rect=[0, 0, 1, 0.88])
    fig.savefig(out_png, dpi=110)
    plt.close(fig)
    print("已写 %s" % out_png)


def figure_coverage(out_png):
    cases = json.load(open(os.path.join(ROOT, "models", "physics-cases.json"),
                           encoding="utf-8"))
    cov = json.load(open(os.path.join(ROOT, "models", "physics-coverage.json"),
                         encoding="utf-8"))["phenomena"]
    names, full, part, newm, mech = [], [], [], [], []
    for c in cases["cases"]:
        names.append(c["name"])
        f = p = n = m = 0
        for ph in c["phenomena"]:
            e = cov.get(ph["id"], {})
            gap = e.get("gap", "")
            if gap == "covered":
                f += 1
            elif e.get("partial"):
                p += 1
            elif gap.startswith("mechanism:"):
                m += 1
            else:
                n += 1
        full.append(f); part.append(p); newm.append(n); mech.append(m)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(17, 5.4),
                                   gridspec_kw={"width_ratios": [2.1, 1]})
    y = range(len(names))
    b1 = ax1.barh(y, full, color=C["exact"], label="完全覆盖")
    b2 = ax1.barh(y, part, left=full, color=C["part"], label="部分覆盖")
    left3 = [a + b for a, b in zip(full, part)]
    b3 = ax1.barh(y, newm, left=left3, color=C["flat"], label="需新条目")
    left4 = [a + b + c for a, b, c in zip(full, part, newm)]
    ax1.barh(y, mech, left=left4, color=C["gap"], label="需新机制")
    ax1.set_yticks(list(y))
    ax1.set_yticklabels(names, fontsize=9)
    ax1.set_xlabel("物理现象数")
    ax1.set_title("八案例 · 50 条现象的覆盖现状", fontsize=12)
    ax1.legend(fontsize=9, loc="lower right")
    ax1.grid(axis="x", alpha=0.25)
    for i, (f, p, n, m) in enumerate(zip(full, part, newm, mech)):
        ax1.text(f + p + n + m + 0.6, i, f"{f+p+n+m}", va="center", fontsize=9)

    # 右：族(按缺口聚合)
    fam = {}
    for c in cases["cases"]:
        for ph in c["phenomena"]:
            e = cov.get(ph["id"], {})
            gap = e.get("gap", "")
            if gap == "covered":
                continue
            key = gap.split(":", 1)[1] if ":" in gap else "—"
            fam[key] = fam.get(key, 0) + 1
    ks = sorted(fam, key=lambda k: -fam[k])[:10]
    ax2.barh(range(len(ks))[::-1], [fam[k] for k in ks], color=C["flat"])
    ax2.set_yticks(range(len(ks))[::-1])
    ax2.set_yticklabels(ks, fontsize=8)
    ax2.set_xlabel("未覆盖现象数")
    ax2.set_title("未覆盖的 30 条现象 · 按缺口归属(前 10)", fontsize=12)
    ax2.grid(axis="x", alpha=0.25)
    for i, k in enumerate(ks):
        ax2.text(fam[k] + 0.15, len(ks) - 1 - i, str(fam[k]), va="center", fontsize=9)

    fig.suptitle("物理覆盖度现状(完全 20 · 部分 5 · 需新条目 21 · 需新机制 4)· 2026-12-18",
                 fontsize=14)
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    fig.savefig(out_png, dpi=110)
    plt.close(fig)
    print("已写 %s" % out_png)


def main():
    out_dir = "docs/design/figures"
    if "--out-dir" in sys.argv:
        i = sys.argv.index("--out-dir")
        if i + 1 < len(sys.argv):
            out_dir = sys.argv[i + 1]
    target = os.path.join(ROOT, out_dir)
    os.makedirs(target, exist_ok=True)
    profiles = load_profiles()
    figure_profiles(profiles, os.path.join(target, "emission-profiles.png"))
    figure_coverage(os.path.join(target, "physics-coverage.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
