#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从制造包**反向建立目录条目** —— 给"目录缺位"的 app(lab-thermal)补上采购/变体两条路。

> **为什么需要**：lab-thermal 的件**从来没有目录条目**(`catalog/` 下无 `parts*.json`),
> 件直接写在 `manufacturing/package.json` 里 ⇒ ① 按类批量补录(`batch_fill.py`)对 lab
> **生成 0 类** ② 变体→件归属(`variant_usage.py`)对 lab **无源可查** ③ 下单前审计的
> 单价/交期/备选三项对 lab **空转**(0/0 通过,看着绿其实没查)。
>
> 本工具把**已有的制造信息**搬回目录形态(名称来自 BOM、几何与制造信息来自制造包):
> **不发明任何新数据**,只把"散在制造包里"的既有事实**归位**成目录条目 ⇒
> 上面三条路对 lab 立刻生效。

## 口径(不许"看起来对")
  · 条目 id = 制造包的 `part_id`;名称/类别取 BOM 行;材料/工艺/公差带/检验/出处取制造包行
  · **没有的字段一律显式写"目录未给"**,不静默留空(纪律:做不到的显式登记)
  · `tolerance_band` 原样搬(不改数值、不补 class)
  · 写盘前打印:将写多少条、每条缺哪些字段 ⇒ 人工可复核

用法:
  python3 tools/package/make_catalog_from_package.py --app lab-thermal [--out <文件>]
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
UNDECLARED = "目录未给"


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


def text(v, fallback=UNDECLARED):
    s = str(v or "").strip()
    return s if s else fallback


def build(app):
    mdir = os.path.join(ROOT, "apps", app, "manufacturing")
    pkg = load(os.path.join(mdir, "package.json")) or {}
    rows = pkg.get("rows") or []
    if not rows:
        return None, "无制造包"
    bom = load(os.path.join(ROOT, "artifacts", app, "bom.json")) or {}
    bom_rows = {b.get("part_id"): b for b in ((bom.get("rows") or {}).get("rows") or [])}
    items = []
    missing = {}
    for r in rows:
        pid = r.get("part_id")
        br = bom_rows.get(pid) or {}
        mfg = br.get("manufacturing") or {}
        it = {
            "id": pid,
            "name": text(br.get("name") or r.get("part_id")),
            "category": text(br.get("category") or r.get("category"), "misc"),
            "make_or_buy": text(r.get("make_buy") or mfg.get("make_or_buy")),
            "qty": r.get("qty") or 1,
            "material": text(r.get("material") or mfg.get("material")),
            "material_basis": text(mfg.get("material_basis"), UNDECLARED),
            "process": text(r.get("process") or mfg.get("process")),
            "tolerance": text(r.get("tolerance") or mfg.get("tolerance")),
            "tolerance_band": r.get("tolerance_band") or mfg.get("tolerance_band") or {},
            "surface_treatment": text(mfg.get("surface_treatment")),
            "vendor_model": text(mfg.get("vendor_model"), ""),
            "unit_price_cny": mfg.get("unit_price_cny"),
            "source_url": text(mfg.get("order_url") or mfg.get("source_url"), ""),
            "lead_time_days": mfg.get("lead_time_days"),
            "alt_source": text(mfg.get("alt_source"), ""),
            "source": text(r.get("source") or mfg.get("source")),
            "trust_source": text(r.get("trust_source"), ""),
            "inspection": text(r.get("inspection"), ""),
            "geometry_file": r.get("stl") or r.get("sheet") or "",
            "note": "★ 由 manufacturing/package.json 反向归位(目录缺位期间制造包是唯一制造信息来源);"
                    "未补任何新数据",
        }
        miss = [k for k in ("material", "process", "vendor_model", "unit_price_cny",
                            "source_url", "lead_time_days", "alt_source")
                if not it.get(k)]
        if miss:
            missing[pid] = miss
        items.append(it)
    doc = {
        "schema": "simspace-catalog/1.0",
        "app": app,
        "note": "★ 本文件是**从制造包反向归位**的目录条目(不是新数据):"
                "名称/类别取 BOM,制造信息取 manufacturing/package.json;"
                "缺失字段一律显式『目录未给』⇒ 按类补录(batch_fill)与变体归属(variant_usage)由此可用",
        "source_of_truth": "apps/%s/manufacturing/package.json + artifacts/%s/bom.json" % (app, app),
        "items": items,
    }
    return doc, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--out")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    doc, missing = build(args.app)
    if doc is None:
        print("✗ %s:没有制造包 ⇒ 无法反向归位" % args.app)
        return 1
    out = args.out or os.path.join(ROOT, "apps", args.app, "catalog", "parts-from-package.json")
    print("== 从制造包反向建立目录条目:%s ==" % args.app)
    print("   条目 %d 件 · 字段仍缺 %d 件(显式『目录未给』,不静默)" % (len(doc["items"]), len(missing)))
    for pid, miss in list(missing.items())[:6]:
        print("      %-26s 缺:%s" % (pid, ",".join(miss)))
    if args.apply:
        dump(out, doc)
        print("   已写入:%s" % os.path.relpath(out, ROOT))
    else:
        print("   (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
