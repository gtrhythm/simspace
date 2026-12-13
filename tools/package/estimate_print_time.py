#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印件**工时/机器时间估算** —— 几何算出来的,不是拍脑袋填的。

> **为什么**：下单前审计第 ⑤ 项「打印件有工时估算」长期是 **0/N** ⇒ 制造周期不可估。
> 本工具按**几何 + 工艺参数 + 机型流量假设**算出每件的打印时间与人工工时,
> **估算依据逐件写进产物** ⇒ 谁都能复核这个数是怎么来的。

## 计算口径（全部写进 `print_time_basis`,不许藏）
  · **机器时间**: 打印体积 ÷ 有效体积流量 + 每层换层开销 × 层数
      - 体积: 直接读**打包的 STL**(trimesh 解析)⇒ 与实物几何一致
      - 层数: 包围盒高度 ÷ 层高(层高取 `print_advice.layer_height_mm`)
      - 有效流量: 由**喷嘴直径 × 层高 × 线宽**推出的**保守值**(默认档,见 FLOW_MM3_S)
      - 换层开销: 默认 0.8 s/层(走位+抬升+首层校平)
  · **人工工时**: 装夹/取件/去支撑/后处理 ≈ 固定开销 + 体积相关项(默认档)
  · **标注**: 值旁带 `~` 与 `basis` ⇒ 这是**估算**不是实测(实测待出仓轮)

用法:
  python3 tools/package/estimate_print_time.py [--app <dir>] [--apply] [--check]
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# ★ 默认档(工程假设,写进 basis 供复核)
NOZZLE_MM = 0.4
LAYER_H_MM = 0.2
LINE_W_MM = 0.42
FLOW_MM3_S = 6.0        # 保守有效体积流量(0.4 喷嘴 / 0.2 层高 / 常规 FDM)
TRAVEL_S_PER_LAYER = 0.8
FIXED_LABOR_MIN = 6.0   # 装夹 + 取件 + 去支撑 + 外观检查
LABOR_MIN_PER_ML = 1.5  # 体积相关人工项(去支撑/修边)


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def stl_stats(path):
    """⇒ (体积 mm³, 包围盒高 mm) —— 解析失败返回 None。"""
    try:
        import trimesh
        m = trimesh.load(path)
        ext = m.extents
        return abs(float(m.volume)), float(ext[2])
    except Exception:
        return None


def estimate(vol_mm3, height_mm, layer_mm):
    """⇒ (机器小时, 人工小时, 层数)"""
    layers = max(1, int(round(height_mm / layer_mm)))
    # 体积流量是"每层时间"的有效值;机器时间 = 体积/流量 + 每层开销
    t_s = vol_mm3 / FLOW_MM3_S + layers * TRAVEL_S_PER_LAYER
    machine_h = t_s / 3600.0
    labor_min = FIXED_LABOR_MIN + (vol_mm3 / 1000.0) * LABOR_MIN_PER_ML
    return machine_h, labor_min / 60.0, layers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 打印件工时/机器时间估算(几何算出来)==")
    for app in apps:
        app_dir = os.path.join(ROOT, "apps", app)
        pj = os.path.join(app_dir, "manufacturing", "package.json")
        pkg = load(pj)
        if not pkg:
            continue
        n_set = n_skip = 0
        tot_machine = tot_labor = 0.0
        for r in pkg.get("rows", []):
            pa = r.get("print_advice")
            rel = r.get("stl")
            if not pa or not rel:
                continue
            # ★ **只有真打印件才估打印时间**:激光切割/型材下料的件也有 STL(展开/面片)⇒
            #   给它们算"打印时间"是假的(实测曾把型材架算成 338 h 打印)⇒ 显式记"不适用"。
            proc = str(r.get("process") or "")
            # ★ "非打印"里也含"打印" ⇒ 必须排除(否则型材下料件会被当真打印件)
            is_print = ("fdm" in proc.lower()) and ("非打印" not in proc)
            if not is_print:
                pa["print_time_h"] = None
                pa["print_labor_h"] = None
                pa["print_time_basis"] = ("不适用(工艺=%s ⇒ 打印工时无意义;"
                                          "下料/加工工时另计)" % (proc or "未声明"))
                n_skip += 1
                continue
            st = stl_stats(os.path.join(app_dir, rel))
            if not st:
                n_skip += 1
                continue
            vol, h = st
            layer = float(pa.get("layer_height_mm") or LAYER_H_MM)
            mh, lh, layers = estimate(vol, h, layer)
            pa["print_time_h"] = round(mh, 3)
            pa["print_labor_h"] = round(lh, 3)
            pa["print_time_basis"] = (
                "估算(非实测):体积 %.0f mm³(打包 STL 实测)· 包围盒高 %.1f mm ÷ 层高 %.2f ⇒ %d 层 · "
                "机器时间 = 体积/有效流量 %.1f mm³/s + 每层换层 %.1f s ⇒ %.2f h · "
                "人工 = 固定 %.0f min + %.1f min/mL ⇒ %.2f h(默认档;实测待出仓轮)"
                % (vol, h, layer, layers, FLOW_MM3_S, TRAVEL_S_PER_LAYER, mh,
                   FIXED_LABOR_MIN, LABOR_MIN_PER_ML, lh))
            n_set += 1
            tot_machine += mh
            tot_labor += lh
        print("  [%s] 估出 %d 件 · 已有 %d 件跳过 · 机器时间合计 %.1f h · 人工合计 %.1f h"
              % (app, n_set, n_skip, tot_machine, tot_labor))
        if args.apply and n_set:
            dump(pj, pkg)
            print("      已写入:%s" % os.path.relpath(pj, ROOT))
    if not args.apply:
        print("  (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
