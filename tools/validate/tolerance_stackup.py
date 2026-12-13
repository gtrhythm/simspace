#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**公差累积(stack-up)· 机器级蒙特卡洛** —— 把"造出来的实物有偏差"从**单配合带**推到**机器级上界**。

★ **为什么要有**：`tools/validate/fit_chain.py` 已经能算出**单个配合**的间隙带与轴向窜动
  （T1–T8 门禁在跑），但那是**逐对**的 ⇒ 「多环节叠加后会不会越界」没人算过。
  ⇒ 本工具做三件事：
  ① 逐配合的**蒙特卡洛**（间隙在 ISO 带内均匀分布）⇒ 窜动分布而不是单值；
  ② **机器级合成**：按轴把各配合的窜动做 RSS ⇒ 给出"实物会有的轴向窜动上界"；
  ③ 与**模型声明的误差预算**（空间里判据的阈值）比 ⇒ 回答"造出来会不会超预算"。

★ **口径纪律（本工具最要紧的一节）**：
  - **仓内口径** `axial_repo = c_d · π / lead`（`fit_chain.py` 现用式）：**量纲不闭合**
    （直径间隙×π/导程 是无量纲数）⇒ 只作**同口径内部比较**，**不可当物理轴向间隙**。
  - **量纲闭合口径** `axial_closed = k · (c_d/2) · lead / d_p`：
    推导：吃掉径向间隙 c_r 需螺母轴向移动 x，螺距圆周向让位量 = d_p·π·x/lead，
    而径向间隙在螺距圆上的周向当量 ≈ π·c_r·k ⇒ x = k·c_r·lead/d_p（**量纲闭合**）。
    `k` = 螺纹牙型几何因子（理想 60° 牙 ⇒ 周向当量在 1–2 之间）⇒ **本工具给区间**，
    精确 k 需 GB/T 197 / ISO 965 的牙型数据 ⇒ **未取得 ⇒ 记为数据缺口**（不许拍一个数当权威）。
  - **链拓扑未声明** ⇒ 单轴串联顺序未知 ⇒ 只做**同轴各配合的 RSS 合成**（偏保守的工程做法，
    明确标注为"条件合成"），**不谎称是严格 stack-up**。

用法: python3 tools/validate/tolerance_stackup.py [--app <dir>]... [--json <report>] [--markdown]
退出码: 0 = 已算完(缺口已列明) · 1 = 有配合算不出/数据自相矛盾
"""
import json
import math
import os
import random
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools", "validate"))
from fit_chain import fit_band  # noqa: E402

APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
N_MC = 20000
SEED = 20261204


def axis_of(fit_id):
    """从配合 id 推出**所属轴**(x/y/z/a) —— 规则写死并公示(找不到就返回 None ⇒ 不猜)。"""
    head = fit_id.split("_in_")[0]
    for ax in ("x", "y", "z", "a"):
        if head.startswith(ax + "_") or head == ax:
            return ax
    return None


def budget_of(app):
    """从空间真源里取**模型声明的误差预算**(判据阈值,m)⇒ 供"实物会不会超预算"比较。"""
    import glob
    best, bn = None, -1
    for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "space", "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        n = len(d.get("members") or [])
        if n > bn:
            best, bn = d, n
    out = []
    for c in ((best or {}).get("criteria") or []):
        th = ((c.get("params") or {}).get("threshold") or {})
        val, dim = th.get("value"), th.get("dim")
        if isinstance(val, (int, float)) and dim == "m":
            out.append((c.get("id"), float(val)))
    return out


def main():
    args = sys.argv[1:]
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
    if not apps:
        apps = APPS
    want_md = "--markdown" in args
    rng = random.Random(SEED)

    rows = []
    per_axis = {}
    bad = 0
    print("== 公差累积 · 机器级蒙特卡洛(stack-up)==")
    for app in apps:
        fp = os.path.join(ROOT, "apps", app, "catalog", "fits.json")
        if not os.path.exists(fp):
            print("  [%s] — 无 catalog/fits.json(显式跳过)" % app)
            continue
        doc = json.load(open(fp, encoding="utf-8"))
        fits = doc.get("fits") or []
        print("  [%s] 声明配合 %d 对" % (app, len(fits)))
        for f in fits:
            nom = float(f["nominal_mm"])
            sc, hc = f.get("shaft_class"), f.get("hole_class")
            try:
                mn, mx = fit_band(nom, sc, hc)
            except Exception as e:
                print("    ✗ %s: 算不出(%s)" % (f.get("id"), e))
                bad += 1
                continue
            th = f.get("thread") or {}
            lead = float(th.get("lead_mm") or 0.0)
            ax = axis_of(f.get("id") or "")
            samples = [rng.uniform(mn, mx) for _ in range(N_MC)]
            repo = [c / 1000.0 * math.pi / lead for c in samples] if lead else []
            closed_lo = [c / 1000.0 / 2.0 * 1.0 * lead / nom for c in samples] if lead else []
            closed_hi = [c / 1000.0 / 2.0 * 2.0 * lead / nom for c in samples] if lead else []
            row = {
                "id": f.get("id"), "app": app, "axis": ax,
                "nominal_mm": nom, "shaft_class": sc, "hole_class": hc,
                "clearance_um": [round(mn, 1), round(mx, 1)],
                "lead_mm": lead or None,
                "source": f.get("source", ""),
            }
            if lead:
                repo.sort()
                closed_lo.sort()
                closed_hi.sort()
                def pct(v, p):
                    return v[min(len(v) - 1, int(p / 100.0 * len(v)))]
                row["axial_repo_mm_per_rev"] = {
                    "p50": round(pct(repo, 50), 5), "p95": round(pct(repo, 95), 5),
                    "max": round(repo[-1], 5),
                    "note": "仓内口径(量纲不闭合)· fit_chain.py 同式",
                }
                row["axial_closed_mm_per_rev"] = {
                    "lo_p95": round(pct(closed_lo, 95), 5), "hi_p95": round(pct(closed_hi, 95), 5),
                    "note": "量纲闭合口径,k∈[1,2](牙型几何因子带)· 精确 k 未取得 ⇒ 记缺口",
                }
                if ax:
                    per_axis.setdefault((app, ax), []).append(
                        (pct(repo, 95), pct(closed_lo, 95), pct(closed_hi, 95)))
            rows.append(row)
            print("    ✓ %s: 间隙 %0.0f–%0.0fµm%s%s" % (
                f.get("id"), mn, mx,
                (" · 仓内口径 p95 %.4fmm/圈" % row["axial_repo_mm_per_rev"]["p95"]) if lead else "",
                (" · 闭合口径 p95 %.4f–%.4fmm/圈" % (row["axial_closed_mm_per_rev"]["lo_p95"],
                                                    row["axial_closed_mm_per_rev"]["hi_p95"])) if lead else ""))

    # ---- 机器级合成:同轴各配合 RSS(条件合成:链拓扑未声明) ----
    synth = []
    for (app, ax), lst in sorted(per_axis.items()):
        repo_rss = math.sqrt(sum(v[0] ** 2 for v in lst))
        lo_rss = math.sqrt(sum(v[1] ** 2 for v in lst))
        hi_rss = math.sqrt(sum(v[2] ** 2 for v in lst))
        budgets = budget_of(app)
        entry = {
            "app": app, "axis": ax, "joints": len(lst),
            "repo_rss_p95_mm": round(repo_rss, 5),
            "closed_rss_p95_mm": [round(lo_rss, 5), round(hi_rss, 5)],
            "budgets_m": [{"criterion": cid, "threshold_m": v} for cid, v in budgets],
            "caveat": "同轴 RSS(链拓扑未声明 ⇒ 条件合成,非严格 stack-up)",
        }
        synth.append(entry)
        print("  · [%s] 轴 %s: %d 个配合 ⇒ 仓内 RSS p95 %.4fmm · 闭合口径 %.4f–%.4fmm" % (
            app, ax, len(lst), repo_rss, lo_rss, hi_rss))
        for cid, v in budgets:
            # ★ 单位对齐:窜动是 **mm**,阈值是 **m** ⇒ 必须先换算(mm→m)再比。
            share = (repo_rss / 1000.0) / v if v else None
            if share is not None:
                entry.setdefault("budget_share", {})[cid] = round(share, 4)
                print("      · 对预算 %s(%.6fm = %.0fµm): 本项占比 %.1f%%"
                      % (cid, v, v * 1e6, share * 100))

    gaps = [
        "**配合链拓扑未声明**（同一轴上哪个配合串联、先后顺序、基准面）⇒ 只做了同轴 RSS 的**条件合成**，"
        "不是严格 stack-up；补齐需要 fits.json 增加 chain 段。",
        "**力臂与行程未在空间真源声明**（nut seat 到工具头的距离 L、行程 travel）⇒ "
        "『径向间隙 ⇒ 倾斜 ⇒ 位置误差』这一段传播**不可算**。",
        "**fit_chain.py 的『轴向窜动 = 直径间隙×π/导程』量纲不闭合** ⇒ 本工具同时给出**量纲闭合**口径，"
        "仓内式仅作同口径比较；该式的出处/系数仍**未核**。",
        "**螺纹牙侧间隙表(THREAD_BAND)无出处** ⇒ 牙侧间隙贡献未进合成；精确牙型几何因子 k 同样未取得。",
        "**预算对照只作量级参照**：各判据阈值物理含义不同(err_total 位置误差/分辨率/切缝/支撑间隙…），"
        "本项只贡献『配合间隙 ⇒ 轴向窜动』这一项 ⇒ 『占比』**不等于**『超预算』的结论。",
    ]
    print("\n  ★ 数据缺口(明确未覆盖):")
    for g in gaps:
        print("    - " + g)

    report = {
        "seed": SEED, "samples_per_fit": N_MC,
        "fits": rows, "axis_synthesis": synth,
        "gaps": gaps,
        "caveats": {
            "repo_formula": "c_d·π/lead(量纲不闭合)· 仅同口径比较",
            "closed_formula": "k·(c_d/2)·lead/d_p(k∈[1,2],量纲闭合)",
            "stack_up": "同轴 RSS 条件合成(链拓扑未声明)",
        },
    }
    if "--json" in args:
        out = args[args.index("--json") + 1]
        json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  报告:%s" % out)
    if want_md:
        print("\n| 配合 | 轴 | 直径间隙带 | 仓内口径 p95(mm/圈) | 闭合口径 p95(mm/圈) | 预算占比 |")
        print("|---|---|---|---|---|---|")
        for r in rows:
            if "axial_repo_mm_per_rev" not in r:
                continue
            share = ""
            for s in synth:
                if s["app"] == r["app"] and s["axis"] == r["axis"]:
                    sh = s.get("budget_share") or {}
                    key = "accuracy_ok" if "accuracy_ok" in sh else (list(sh.keys())[0] if sh else None)
                    if key:
                        share = "%s %.1f%%" % (key, 100 * sh[key])
            print("| %s | %s | %0.0f–%0.0f µm | %.4f | %.4f–%.4f | %s |" % (
                r["id"], r["axis"], r["clearance_um"][0], r["clearance_um"][1],
                r["axial_repo_mm_per_rev"]["p95"],
                r["axial_closed_mm_per_rev"]["lo_p95"], r["axial_closed_mm_per_rev"]["hi_p95"], share))
    print("\n结果:%s" % ("已算完(缺口已列明)" if bad == 0 else "%d 项算不出" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
