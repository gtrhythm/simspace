#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""采购清单（"到底买什么"） —— 变体裁剪 + 缺什么逐件列清 + 可直接下单的部分。

> **为什么**：现在有的几张表各说一半：`package.json`（制造清单，**全目录**）·
> `procurement_checklist.md`（缺什么，但**不裁剪**）· 目录（件的属性）。
> 采购真正要的是**一张表**：按**所选变体**裁剪后的外购件、每件的数量/型号/单价/交期/来源，
> 以及**还缺哪几个字段**。本工具产出它（MD + CSV），并把**可下单/不可下单**分开。

## 裁剪口径
  · **所选变体** = `apps/<app>/catalog/selected_variant.json`（没记录 ⇒ 用**基线变体**并标明）
  · **变体内的件** = `catalog/variant_usage.json` 里该变体的 `part_ids`（**人工确认**过的那份）
    · 归属未确认 ⇒ **不裁剪**，但每行标明「目录存量(未归属)」⇒ 不会被当成"要买"
  · **自制件不进采购清单**（按工艺卡与 STL 制造）

## 状态口径（逐件）
  · `可下单` = 厂商型号 + 单价 + 交期 + 规格页 齐全
  · `缺:xxx` = 缺哪些字段（逐项列）⇒ 与采购清单工具同源（`batch_fill.py` 的 defaults）

用法:
  python3 tools/package/build_purchase_order.py [--app <dir>] [--out <目录>]
"""
import argparse
import csv
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
# ★ app 清单与设备名都从 tools/apps.json 读(配置数据)⇒ 不再硬编码四台
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_list, load_app_names, red_line as _red_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
# ★ 名字清单里没有的 app ⇒ 退回 app id 本身(可见、可查)⇒ 不编名字
NAME = load_app_names(ROOT)


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def catalog_items(app):
    out = {}
    d = os.path.join(ROOT, "apps", app, "catalog")
    for cf in sorted(glob.glob(os.path.join(d, "parts*.json"))):
        doc = load(cf) or {}
        for k in ("parts", "items"):
            v = doc.get(k)
            if isinstance(v, list):
                for it in v:
                    if isinstance(it, dict) and it.get("id"):
                        out[str(it["id"])] = it
        for cat in doc.get("categories") or []:
            if isinstance(cat, dict):
                for it in (cat.get("items") or []):
                    if isinstance(it, dict) and it.get("id"):
                        out[str(it["id"])] = it
    return out


def baseline_variant(app):
    d = os.path.join(ROOT, "apps", app, "variants")
    ids = []
    if os.path.isdir(d):
        ids = [f[:-5] for f in sorted(os.listdir(d)) if f.endswith(".json") and f != "index.json"]
    for v in ids:
        if "baseline" in v.lower():
            return v
    return ids[0] if ids else ""


def build(app):
    adir = os.path.join(ROOT, "apps", app)
    mdir = os.path.join(adir, "manufacturing")
    pkg = load(os.path.join(mdir, "package.json")) or {}
    rows = pkg.get("rows") or []
    items = catalog_items(app)
    sel_doc = load(os.path.join(adir, "catalog", "selected_variant.json")) or {}
    sel = sel_doc.get("selected") or ""
    is_default = not sel
    if not sel:
        sel = baseline_variant(app)
    usage = load(os.path.join(adir, "catalog", "variant_usage.json")) or {}
    v = (usage.get("variants") or {}).get(sel) or {}
    owned = set(v.get("part_ids") or [])
    bought = [r for r in rows if str(r.get("make_buy") or "").startswith("外购")]
    out_rows = []
    for r in bought:
        pid = r.get("part_id")
        it = items.get(pid) or {}
        in_var = (pid in owned) if owned else None
        miss = []
        vm = str(it.get("vendor_model") or "").strip()
        price = it.get("unit_price_cny")
        lead = it.get("lead_time_days")
        url = str(it.get("source_url") or "").strip()
        alt = str(it.get("alt_source") or "").strip()
        if not vm:
            miss.append("厂商型号")
        if price in (None, ""):
            miss.append("单价")
        if lead in (None, ""):
            miss.append("交期")
        if not url:
            miss.append("规格页")
        if not alt:
            miss.append("备选来源")
        qty = r.get("qty") or 1
        out_rows.append({
            "part_id": pid,
            "name": it.get("name") or r.get("part_id"),
            "qty": qty,
            "vendor_model": vm or "—",
            "unit_price_cny": price if price not in (None, "") else "",
            "line_total_cny": (round(float(price) * float(qty), 2)
                               if price not in (None, "") else ""),
            "lead_time_days": lead if lead not in (None, "") else "",
            "source_url": url or "—",
            "alt_source": alt or "—",
            "in_selected_variant": ("是" if in_var else ("否" if in_var is False else "未确认")),
            "status": "可下单" if not miss else ("缺:" + "/".join(miss)),
        })
    # ★ **检验工位需求**(不是机器零件,但要买):目录里 category=gauge 的条目
    gauges = []
    for pid, it in sorted(items.items()):
        if str(it.get("category") or "") != "gauge":
            continue
        miss = []
        if not str(it.get("vendor_model") or "").strip():
            miss.append("厂商型号")
        if it.get("unit_price_cny") in (None, ""):
            miss.append("单价")
        if it.get("lead_time_days") in (None, ""):
            miss.append("交期")
        if not str(it.get("source_url") or "").strip():
            miss.append("规格页")
        if not str(it.get("alt_source") or "").strip():
            miss.append("备选来源")
        gauges.append({
            "part_id": pid, "name": it.get("name"), "qty": 1,
            "vendor_model": it.get("vendor_model") or "—",
            "unit_price_cny": it.get("unit_price_cny") if it.get("unit_price_cny") not in (None, "") else "",
            "lead_time_days": it.get("lead_time_days") if it.get("lead_time_days") not in (None, "") else "",
            "source_url": it.get("source_url") or "—",
            "alt_source": it.get("alt_source") or "—",
            "status": "可下单" if not miss else ("缺:" + "/".join(miss)),
        })
    return {"app": app, "variant": sel, "variant_is_default": is_default,
            "ownership_confirmed": bool(owned), "rows": out_rows, "gauges": gauges}


def render(doc):
    app = doc["app"]
    rows = doc["rows"]
    n_ok = sum(1 for r in rows if r["status"] == "可下单")
    total = sum(float(r["line_total_cny"]) for r in rows if r["line_total_cny"] != "")
    L = []
    L.append("# 采购清单 · %s（%s）" % (NAME.get(app, app), app))
    L.append("")
    L.append("> 变体：**%s**%s · 归属：**%s** · 外购件 **%d** 件 · 其中**可直接下单 %d** 件"
             % (doc["variant"], "（**未记录所选变体 ⇒ 按基线列**）" if doc["variant_is_default"] else "",
                "已人工确认" if doc["ownership_confirmed"] else "**未确认 ⇒ 清单未裁剪**",
                len(rows), n_ok))
    L.append("> 已知小计 **¥%.2f**（只含已填单价的件 ⇒ 报价还会涨）" % total)
    L.append("")
    L.append("| part_id | 名称 | 数量 | 厂商型号 | 单价(元) | 小计(元) | 交期(天) | 规格页 | 备选来源 | 在所选变体 | 状态 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        L.append("| `%s` | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                 % (r["part_id"], r["name"], r["qty"], r["vendor_model"],
                    r["unit_price_cny"], r["line_total_cny"], r["lead_time_days"],
                    r["source_url"], r["alt_source"], r["in_selected_variant"], r["status"]))
    L.append("")
    # 缺项汇总
    from collections import Counter
    c = Counter()
    for r in rows:
        if r["status"] != "可下单":
            for m in r["status"][2:].split("/"):
                c[m] += 1
    if c:
        L.append("## 缺项汇总（采购照此补）")
        L.append("")
        L.append("| 缺什么 | 件数 |")
        L.append("|---|---|")
        for k, n in c.most_common():
            L.append("| %s | %d |" % (k, n))
        L.append("")
        L.append("> 补录入口：`apps/%s/catalog/fills/*.json` 的 `defaults` ⇒ "
                 "`python3 tools/package/batch_fill.py --app %s --apply` 整类生效。" % (app, app))
    else:
        L.append("## 缺项汇总\n\n（无 —— 全部可直接下单）")
    L.append("")
    # ★ 检验工位需求(**不是机器零件,但检验工位要买**)⇒ 单列,别混进机器 BOM
    gs = doc.get("gauges") or []
    if gs:
        L.append("## 检验工位需求（量具 · 不是机器零件，但检验要买）")
        L.append("")
        L.append("| part_id | 名称 | 厂商型号 | 单价(元) | 交期(天) | 规格页 | 状态 |")
        L.append("|---|---|---|---|---|---|---|")
        for g in gs:
            L.append("| `%s` | %s | %s | %s | %s | %s | %s |"
                     % (g["part_id"], g["name"], g["vendor_model"], g["unit_price_cny"],
                        g["lead_time_days"], g["source_url"], g["status"]))
        L.append("")
        L.append("> 依据：各台工艺卡的**检验方法**要求这些量具（`manufacturing/process-cards/*.md`）。"
                 "条目是**待采购登记占位**（型号/厂商/价格待填）⇒ 采购清单上看得见、但不会冒充已登记。")
        L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--out")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    out_root = args.out or os.path.join(ROOT, "artifacts", "purchase-orders")
    print("== 采购清单(变体裁剪)==")
    for app in apps:
        doc = build(app)
        if not doc["rows"]:
            print("  [%s] 无外购件" % app)
            continue
        d = os.path.join(out_root, app)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "purchase-order.md"), "w", encoding="utf-8") as fh:
            fh.write(render(doc))
        with open(os.path.join(d, "purchase-order.csv"), "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(doc["rows"][0].keys()))
            w.writeheader()
            for r in doc["rows"]:
                w.writerow(r)
        n_ok = sum(1 for r in doc["rows"] if r["status"] == "可下单")
        print("  [%s] 变体 %s · 外购 %d 件 · 可直接下单 %d 件 ⇒ %s"
              % (app, doc["variant"], len(doc["rows"]), n_ok,
                 os.path.relpath(os.path.join(d, "purchase-order.md"), ROOT)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
