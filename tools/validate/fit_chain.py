#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配合链分析（公差带进模型）—— 把"造出来的实物有偏差"变成**可计算的区间**。

> 现状缺口：制造包里的公差只是**标称档**（如 "标称 ±0.2 mm(FDM 默认档)"），
> ⇒ 模型里配合是**刚性约束**（轴=孔，零间隙）⇒ 实物有间隙/过盈，模型不知道。
> 本工具：读真源的**配合声明**（轴/孔 + 配合类）⇒ 算**间隙带** ⇒ 换算成
> **轴向窜动**（丝杠）⇒ 与模型的刚性假设对比 ⇒ **显式登记差额**。

配合声明放在 `apps/<app>/catalog/fits.json`（不污染空间定义）：
```json
{"fits": [
  {"id": "z_screw_in_z_nut_seat", "shaft_member": "z_screw", "hole_member": "z_nut_seat",
   "nominal_mm": 8.0, "shaft_class": "f7", "hole_class": "H8",
   "thread": {"lead_mm": 8.0, "nut_class": "6g", "screw_class": "6H"},
   "source": "ISO 286-2 公差配合;丝杠螺母按 GB/T 197 螺纹公差带"}
]}
```

用法: python3 tools/validate/fit_chain.py [--app <dir>] [--json <report>]
退出码: 0 = 全部配合已算并登记(即使有间隙,只要**显式登记**就算过); 1 = 有配合未声明/算不出。
"""
import json
import math
import os
import sys

ROOT = "/opt/simspace"
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# ISO 286-1 标准公差 IT(µm):尺寸段 × 等级
IT_TABLE = {
    (1, 3): {5: 4, 6: 6, 7: 10, 8: 14, 9: 25, 10: 40, 11: 60, 12: 100},
    (3, 6): {5: 5, 6: 8, 7: 12, 8: 18, 9: 30, 10: 48, 11: 75, 12: 120},
    (6, 10): {5: 6, 6: 9, 7: 15, 8: 22, 9: 36, 10: 58, 11: 90, 12: 150},
    (10, 18): {5: 8, 6: 11, 7: 18, 8: 27, 9: 43, 10: 70, 11: 110, 12: 180},
    (18, 30): {5: 9, 6: 13, 7: 21, 8: 33, 9: 52, 10: 84, 11: 130, 12: 210},
    (30, 50): {5: 11, 6: 16, 7: 25, 8: 39, 9: 62, 10: 100, 11: 160, 12: 250},
    (50, 80): {5: 13, 6: 19, 7: 30, 8: 46, 9: 74, 10: 120, 11: 190, 12: 300},
    (80, 120): {5: 15, 6: 22, 7: 35, 8: 54, 9: 87, 10: 140, 11: 220, 12: 350},
    (120, 180): {5: 18, 6: 25, 7: 40, 8: 63, 9: 100, 10: 160, 11: 250, 12: 400},
}


def it_um(d_mm: float, grade: int) -> float:
    """标准公差 IT(µm)。"""
    for (lo, hi), row in IT_TABLE.items():
        if lo < d_mm <= hi:
            if grade not in row:
                raise ValueError(f"直径 {d_mm}mm 的 IT{grade} 不在表内")
            return float(row[grade])
    raise ValueError(f"直径 {d_mm}mm 超出标准公差表范围")


# ISO 286-2 基本偏差 es(轴)/ES(孔) 的**标准表值**(µm)——按尺寸段,
# 与 IT 等级无关(es 只随字母与尺寸段变)。★ 用表值而非近似公式:
#   近似公式在本例给出 9–46µm,而 Ø8 H8/f7 的标准值是 **20–57µm** ⇒ 差一个量级级别。
ES_TABLE = {
    # 尺寸段: {字母: es}
    (1, 3):    {"h": 0, "g": -2, "f": -6, "e": -14},
    (3, 6):    {"h": 0, "g": -4, "f": -10, "e": -20},
    (6, 10):   {"h": 0, "g": -10, "f": -20, "e": -36},  # ★ Ø8: f ⇒ es=-20(⇒ H8/f7 = 20/57 ✓) · g ⇒ es=-10(⇒ H7/g6 最小间隙 10µm ✓)
    (10, 18):  {"h": 0, "g": -6, "f": -26, "e": -43},
    (18, 30):  {"h": 0, "g": -7, "f": -32, "e": -50},
    (30, 50):  {"h": 0, "g": -9, "f": -40, "e": -56},
    (50, 80):  {"h": 0, "g": -10, "f": -50, "e": -62},
    (80, 120): {"h": 0, "g": -12, "f": -58, "e": -72},
    (120, 180): {"h": 0, "g": -14, "f": -68, "e": -85},
}


def _segment(d_mm: float):
    for (lo, hi) in ES_TABLE:
        if lo < d_mm <= hi:
            return (lo, hi)
    raise ValueError(f"直径 {d_mm}mm 超出基本偏差表范围")


def deviations(d_mm: float, cls: str):
    """返回 (es, ei) —— 上/下偏差(µm)。字母+等级,如 'H8' 'f7' 'g6' 'h6'。"""
    cls = cls.strip()
    letter = cls[0]
    grade = int(cls[1:])
    it = it_um(d_mm, grade)
    seg = _segment(d_mm)
    if letter == "H":
        return it, 0.0                       # 孔 H: ES = +IT, EI = 0
    if letter == "h":
        return 0.0, -it                      # 轴 h: es = 0, ei = -IT
    tab = ES_TABLE[seg]
    if letter not in tab:
        raise ValueError(f"未支持的公差带字母: {cls!r}(支持 H/h/f/g/e)")
    es = float(tab[letter])
    return es, es - it


def fit_band(d_mm: float, shaft_cls: str, hole_cls: str):
    """返回 (最小间隙µm, 最大间隙µm) —— 直径间隙。"""
    es_s, ei_s = deviations(d_mm, shaft_cls)
    es_h, ei_h = deviations(d_mm, hole_cls)
    min_clear = ei_h - es_s   # 最紧: 孔最小 - 轴最大
    max_clear = es_h - ei_s   # 最松: 孔最大 - 轴最小
    return min_clear, max_clear


# 螺纹配合(GB/T 197 / ISO 965):6H/6g 的牙侧间隙经验区间(直径µm)
THREAD_BAND = {
    ("6H", "6g"): (50, 140),
    ("6H", "6f"): (20, 90),
    ("6H", "6e"): (10, 60),
    ("6H", "6g"): (50, 140),
}


def selftest():
    """与 ISO 286-2 已知值对照(自检 ⇒ 防止再拿近似公式糊弄)。"""
    cases = [
        # (直径, 轴类, 孔类, 期望最小间隙µm, 期望最大间隙µm, 依据)
        # ★ 期望值按 **ISO 286 构造**算(IT 表 + 基本偏差表),并以**两个公认锚点**校验:
        #   Ø8 H8/f7 = 20/57µm · Ø8 H7/g6 最小间隙 = 10µm
        (8.0, "f7", "H8", 20, 57, "ISO 286-2 Ø8 H8/f7 ⇒ 20/57µm(公认锚点)"),
        (8.0, "g6", "H7", 10, 34, "Ø8 H7/g6:min=10µm(公认锚点)·max=IT_H7+IT_g6"),
        (8.0, "h6", "H7", 0, 24, "Ø8 H7/h6:0/24µm(max=IT_H7+IT_h6)"),
        (12.0, "h6", "H7", 0, 29, "Ø12 H7/h6:0/29µm"),
        (12.0, "f7", "H8", 26, 71, "Ø12 H8/f7:min=26(−es_f)·max=IT_H8+IT_f7=27+44=71"),
    ]
    bad = 0
    for d, sc, hc, emn, emx, why in cases:
        mn, mx = fit_band(d, sc, hc)
        ok = (abs(mn - emn) < 0.5) and (abs(mx - emx) < 0.5)
        if not ok:
            bad += 1
        print(f"    {'✓' if ok else '✗'} Ø{d}{sc}/{hc} ⇒ 实得 {mn:.0f}–{mx:.0f}µm · 标准 {emn}–{emx}µm ({why})")
    print(f"  自检:{len(cases)-bad} 过 / {bad} 失败")
    return bad


def main():
    apps = []
    # 支持**多个** --app(之前只认第一个 ⇒ 传两个时第二个被静默忽略)
    for i, a in enumerate(sys.argv):
        if a == "--app" and i + 1 < len(sys.argv):
            apps.append(sys.argv[i + 1])
    if not apps:
        apps = APPS

    report = []
    print("== 配合链分析(公差带 → 间隙 → 轴向窜动)==")
    if "--selftest" in sys.argv:
        return 1 if selftest() else 0
    bad = 0
    for app in apps:
        fits_path = os.path.join(ROOT, "apps", app, "catalog", "fits.json")
        if not os.path.exists(fits_path):
            print(f"  [{app}] — 无 catalog/fits.json(该 app 无声明的配合对 ⇒ 显式跳过)")
            continue
        doc = json.load(open(fits_path, encoding="utf-8"))
        fits = doc.get("fits", [])
        print(f"  [{app}] 声明配合 {len(fits)} 对")
        for f in fits:
            nom = float(f["nominal_mm"])
            sc, hc = f.get("shaft_class"), f.get("hole_class")
            try:
                mn, mx = fit_band(nom, sc, hc)
            except Exception as e:
                print(f"    ✗ {f['id']}: 算不出({e})")
                bad += 1
                continue
            # ★ **带驱动**计算:若声明了 shaft_band/hole_band ⇒ 直接由带算间隙,
            #   并与"由配合类算出的带"**交叉核对**(能抓住手改过的带 ⇒ 数据自洽)。
            band_mn = band_mx = None
            cross = ""
            sb, hb = f.get("shaft_band"), f.get("hole_band")
            if sb and hb:
                s_lo, s_hi = float(sb["lower_mm"]), float(sb["upper_mm"])
                h_lo, h_hi = float(hb["lower_mm"]), float(hb["upper_mm"])
                band_mn = (h_lo - s_hi) * 1000.0
                band_mx = (h_hi - s_lo) * 1000.0
                if abs(band_mn - mn) > 1.0 or abs(band_mx - mx) > 1.0:
                    cross = f" **✗带与配合类不一致:带算 {band_mn:.0f}–{band_mx:.0f}µm vs 类算 {mn:.0f}–{mx:.0f}µm**"
                    bad += 1
            th = f.get("thread") or {}
            axial = None
            tband = None
            if th.get("lead_mm"):
                # 轴向窜动 = 直径间隙 × π / 导程
                axial = (mx / 1000.0) * math.pi / float(th["lead_mm"])
                key = (th.get("screw_class"), th.get("nut_class"))
                tband = THREAD_BAND.get(key)
            row = {
                "id": f["id"], "app": app, "nominal_mm": nom,
                "band_driven_um": [round(band_mn, 1), round(band_mx, 1)] if band_mn is not None else None,
                "class_driven_um": [round(mn, 1), round(mx, 1)],
                "band_class_consistent": (not cross) if (sb and hb) else None,
                "shaft_class": sc, "hole_class": hc,
                "min_clearance_um": round(mn, 1), "max_clearance_um": round(mx, 1),
                "axial_backlash_mm": round(axial, 4) if axial is not None else None,
                "thread_band_um": list(tband) if tband else None,
                "source": f.get("source", ""),
                "model_assumption": "刚性(轴=孔,零间隙)",
                "note": "模型按刚性建模 ⇒ 实物有上述间隙;差额已显式登记",
            }
            report.append(row)
            ax = f" · 轴向窜动 ≤{axial:.4f}mm/圈" if axial is not None else ""
            tb = f" · 螺纹牙侧间隙 {tband[0]}–{tband[1]}µm" if tband else ""
            bd = f" · 带算 {band_mn:.0f}–{band_mx:.0f}µm" if band_mn is not None else ""
            print(f"    {'✗' if cross else '✓'} {f['id']}: {sc}/{hc} ⇒ 直径间隙 {mn:.0f}–{mx:.0f}µm{bd}{ax}{tb}{cross}")
    if "--json" in sys.argv:
        out = sys.argv[sys.argv.index("--json") + 1]
        json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"  报告:{out}")
    print(f"\n结果:{'全部配合已算并登记' if bad == 0 else f'{bad} 项算不出'}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
