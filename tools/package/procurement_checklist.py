#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""采购清单 —— 把"补数据"变成**一次查一批**（而不是逐件从零查）。

> 现状：就绪度/下单前审计报出的缺口，绝大多数是**同类件共享同一类待办**：
>   · 外购件**只缺厂商产品页 URL + 核对日期**（型号/材料/单价往往已推断好）
>   · 检验**量具**没有采购登记（量具名在工艺卡里都有，只是没登记在哪买）
>   · **交期/备选来源**需向供应商确认
> 本工具为每台设备生成一张采购清单：逐条给出"已有什么 / 还缺什么 / 你要做什么"。

用法: python3 tools/package/procurement_checklist.py [--app <dir>] [--md <输出>]
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
GAUGES = ["卡尺", "塞规", "千分尺", "扭力扳手", "扭力", "螺纹规", "百分表", "高度尺", "万能角度尺", "直尺", "目测"]
GAUGE_USE = {"卡尺": "外形与厚度尺寸", "塞规": "孔径", "千分尺": "精密切削尺寸", "扭力扳手": "螺钉扭矩",
             "扭力": "螺钉扭矩", "螺纹规": "螺纹", "百分表": "跳动/平面度", "高度尺": "高度", "万能角度尺": "角度",
             "直尺": "直线度", "目测": "外观"}


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def catalog_items(app):
    out = {}
    for cf in glob.glob(os.path.join(ROOT, "apps", app, "catalog", "parts*.json")):
        d = load(cf) or {}
        for key in ("parts", "items"):
            for it in d.get(key) or []:
                if isinstance(it, dict) and it.get("id"):
                    out[str(it["id"])] = it
        for cat in d.get("categories") or []:
            if isinstance(cat, dict):
                for it in cat.get("items") or []:
                    if isinstance(it, dict) and it.get("id"):
                        out[str(it["id"])] = it
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--md")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 采购清单 ==")
    md = ["# 采购清单（2026-12-01）", "",
          "> 目的：把补数据变成**一次查一批**。每条都写明**已有什么 / 还缺什么 / 你要做什么**。", ""]
    for app in apps:
        app_dir = os.path.join(ROOT, "apps", app)
        items = catalog_items(app)
        need_url = [(pid, it) for pid, it in sorted(items.items())
                    if str(it.get("make_or_buy") or "").startswith("外购") and not it.get("source_url")]
        # 量具(从工艺卡抽取)
        gauges = {}
        cards = os.path.join(app_dir, "manufacturing", "process-cards")
        if os.path.isdir(cards):
            for f in os.listdir(cards):
                if not f.endswith(".md"):
                    continue
                txt = open(os.path.join(cards, f), encoding="utf-8").read()
                for g in GAUGES:
                    if g in txt:
                        gauges.setdefault(g, []).append(f[:-3])
        md += [f"## {app}", ""]
        # ① 规格页
        md += ["### ① 外购件规格页（型号/材料/单价多已就绪，只缺厂商页与核对日期）", "",
               "| 型号(part_id) | 名称 | 厂商型号 | 已有材料 | 已有单价(元) | 你要做的 |", "|---|---|---|---|---|---|"]
        for pid, it in need_url:
            md.append("| `%s` | %s | %s | %s | %s | 打开厂商产品页,粘贴 URL,核对日期 |"
                      % (pid, str(it.get("name") or "")[:34], str(it.get("vendor_model") or "")[:30],
                         str(it.get("material") or "")[:22], it.get("unit_price_cny") if it.get("unit_price_cny") is not None else "—"))
        if not need_url:
            md.append("| — | （无） | | | | — |")
        # ② 量具
        md += ["", "### ② 检验量具采购（量具名在工艺卡里都有，缺的是在哪里买）", "",
               "| 量具 | 用途 | 用于哪些件的检验 | 厂商 | 型号 | 单价 | 备注 |", "|---|---|---|---|---|---|---|"]
        for g, users in sorted(gauges.items()):
            md.append("| %s | %s | %d 件的工艺卡 | (待填) | (待填) | (待填) | |"
                      % (g, GAUGE_USE.get(g, "尺寸/外观检查"), len(users)))
        if not gauges:
            md.append("| — | （无） | | | | | |")
        # ③ 交期与备选
        bought = [(pid, it) for pid, it in sorted(items.items())
                  if str(it.get("make_or_buy") or "").startswith("外购")]
        no_lead = [pid for pid, it in bought if not it.get("lead_time_days")]
        no_alt = [pid for pid, it in bought if not it.get("alt_source")]
        md += ["", "### ③ 交期与备选来源（需向供应商确认，工具不代填）", "",
               "| 项 | 件数 | 做法 |", "|---|---|---|",
               "| 外购件缺交期 | %d | 标准件填目录标称交期;定制/长尾件向供应商确认 |" % len(no_lead),
               "| 外购件缺备选来源 | %d | 同规格国产替代/同类不同品牌各记一条(型号+链接) |" % len(no_alt),
               "", "**逐件清单**：`apps/%s/manufacturing/material_gaps.md`（材料/工艺/出处的逐件缺口）" % app, ""]
        print("  [%s] 缺规格页 %d · 量具 %d 种 · 缺交期 %d · 缺备选 %d"
              % (app, len(need_url), len(gauges), len(no_lead), len(no_alt)))
    if args.md:
        open(args.md, "w", encoding="utf-8").write("\n".join(md))
        print(f"清单:{args.md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
