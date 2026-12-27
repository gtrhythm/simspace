#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**采购数据总清单** —— 把"填 71 个模板"变成**一张可勾选的表**。

> **为什么**：现在的采购缺口散在 `apps/<app>/catalog/fills/*.json`（71 个文件）里，
> 人要一个个打开才知道要干什么。⇒ 本工具把它们汇总成：
> ① 每台一张表：**类名 · 件数 · 还缺哪些字段 · 填哪个文件 · 填完跑哪条命令**
> ② 一份"填完就生效"的验证方式（`batch_fill.py --apply` 后审计立刻变化）

用法:
  python3 tools/package/gen_fill_checklist.py [--out <文件>]
"""
import argparse
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
# ★ app 清单从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_list, red_line as _red_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
# ★ 设备名从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_names
NAME = load_app_names(ROOT)
# 9 个待填字段(与 batch_fill.py 同口径)
FIELDS = [
    ("vendor_model", "厂商型号"), ("unit_price_cny", "单价(元)"),
    ("lead_time_days", "交期(天)"), ("alt_source", "备选来源"),
    ("material", "材料"), ("material_basis", "材料依据"),
    ("gauge", "检验量具"), ("spec_sheet", "规格页"),
]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args()
    out = args.out or os.path.join(ROOT, "docs", "design", "delivery", "fill-checklist.md")
    L = ["# 采购数据填写清单（**由 `tools/package/gen_fill_checklist.py` 生成**）", "",
         "> **怎么用**：找到你负责的表 → 打开对应 `apps/<app>/catalog/fills/<类>.json` → "
         "填 `defaults` 里**空着的字段** → 跑 `python3 tools/package/batch_fill.py --app <app> --apply` → "
         "再跑 `python3 tools/package/preorder_audit.py` 看缺口变化。",
         "> **纪律**：模板只提供\"往哪填\"，**不代填** —— 价格/交期/来源必须人填并负责。", ""]
    total_classes = total_items = 0
    for app in APPS:
        fills = sorted(glob.glob(os.path.join(ROOT, "apps", app, "catalog", "fills", "*.json")))
        if not fills:
            continue
        L.append("## %s（`%s`）" % (NAME.get(app, app), app))
        L.append("")
        L.append("| 类 | 件数 | 还缺什么 | 填这个文件 |")
        L.append("|---|---|---|---|")
        n_items = 0
        for f in fills:
            d = load(f) or {}
            cls = d.get("class") or os.path.basename(f)[:-5]
            items = d.get("items") or d.get("part_ids") or []
            n_items += len(items)
            dfl = d.get("defaults") or {}
            miss = [zh for k, zh in FIELDS if not str(dfl.get(k, "")).strip()]
            rel = os.path.relpath(f, ROOT)
            L.append("| `%s` | %d | %s | `%s` |"
                     % (cls, len(items), ("、".join(miss) if miss else "**已填完**"), rel))
        L.append("")
        L.append("- 本台 **%d 个类 / %d 件** ⇒ 填完跑：`python3 tools/package/batch_fill.py --app %s --apply`"
                 % (len(fills), n_items, app))
        L.append("- 复核：`python3 tools/package/preorder_audit.py --app %s`（看\"外购件有交期/备选/规格页\"三项计数）" % app)
        L.append("")
        total_classes += len(fills)
        total_items += n_items
    L.insert(4, "> 合计 **%d 个类 / %d 件**（全部 %d 台）" % (total_classes, total_items, len(APPS)))
    L.append("## 已填好的类（不用管）")
    L.append("")
    done = 0
    for app in APPS:
        for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "catalog", "fills", "*.json"))):
            d = load(f) or {}
            dfl = d.get("defaults") or {}
            if all(str(dfl.get(k, "")).strip() for k, _ in FIELDS):
                done += 1
    L.append("- 9 个字段全填的类：**%d 个**（其余待填）" % done)
    L.append("")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print("填写清单:%s（%d 类 / %d 件 · 全填完 %d 类）"
          % (os.path.relpath(out, ROOT), total_classes, total_items, done))
    return 0


if __name__ == "__main__":
    sys.exit(main())
