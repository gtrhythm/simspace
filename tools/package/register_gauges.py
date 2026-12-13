#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把**检验量具**登记成目录里的**待采购条目**（占位 + 显式"待填"）⇒ 采购清单上看得见。

> **为什么**：检验量具（卡尺/塞规/千分尺…）在工艺卡里被要求使用，但**目录里没有条目**
> ⇒ 采购清单上根本看不到它们 ⇒ 检验工位的量具**不会被买**。
> ⇒ 本工具按各台工艺卡**实际用到的量具**建条目，字段一律显式"待填"：
>   · **不冒充已登记**（vendor_model / source_url / 单价 / 交期 / 备选 全空 ⇒ 采购清单会逐件标"缺:…"）
>   · 下单前审计的「量具可在目录采购」要求**有厂商 + 规格页**才放行 ⇒ 这些占位**不会**把该项刷绿
> ⇒ 人只需把型号/厂商/页/价/交期填上（`catalog/fills/gauge.json`），审计项自然变绿。

用法:
  python3 tools/package/register_gauges.py --app telehand [--apply]
"""
import argparse
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
# 工艺卡里出现的量具说法 → 目录条目 id
GAUGES = {
    "卡尺": "gauge-caliper",
    "塞规": "gauge-plug-gauge",
    "千分尺": "gauge-micrometer",
    "螺纹规": "gauge-thread-gauge",
    "扭力": "gauge-torque-wrench",
    "百分表": "gauge-dial-indicator",
    "高度尺": "gauge-height-scale",
    "万能角度尺": "gauge-angle",
    "直尺": "gauge-rule",
}
NON_PURCHASE = ("目测", "外观")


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


def used_gauges(app):
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "manufacturing", "process-cards", "*.md"))):
        t = open(f, encoding="utf-8").read()
        for name, gid in GAUGES.items():
            if name in t:
                out.setdefault(gid, {"name": name, "cards": []})["cards"].append(os.path.basename(f))
    return out


def catalog_has(app, pid):
    for cf in glob.glob(os.path.join(ROOT, "apps", app, "catalog", "parts*.json")):
        doc = load(cf) or {}
        items = []
        for k in ("parts", "items"):
            v = doc.get(k)
            if isinstance(v, list):
                items += [x for x in v if isinstance(x, dict)]
        for c in doc.get("categories") or []:
            if isinstance(c, dict):
                items += [x for x in (c.get("items") or []) if isinstance(x, dict)]
        for it in items:
            if str(it.get("id")) == pid:
                return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 检验量具登记(占位 + 显式待填)==")
    for app in apps:
        gs = used_gauges(app)
        if not gs:
            continue
        new_items = []
        for gid, info in sorted(gs.items()):
            if catalog_has(app, gid):
                continue
            new_items.append({
                "id": gid,
                "name": "%s(待采购登记:型号/厂商/单价/交期待填)" % info["name"],
                "category": "gauge",
                "make_or_buy": "外购",
                "qty": 1,
                "material": "量具(待定)",
                "material_basis": "检验工位量具;型号待选",
                "process": "来料检验",
                "tolerance": "目录未给",
                "tolerance_band": {"nominal_mm": 0.0, "lower_mm": 0.0, "upper_mm": 0.0,
                                   "class": "", "basis": "量具量程待定",
                                   "source": "待采购登记"},
                "surface_treatment": "不适用",
                "vendor_model": "",
                "unit_price_cny": None,
                "source_url": "",
                "lead_time_days": None,
                "alt_source": "",
                "source": "目录未给(待采购登记)",
                "trust_source": "工艺卡 %d 张的检验方法要求(证据在 apps/%s/manufacturing/process-cards/)"
                                % (len(info["cards"]), app),
                "inspection": "量具自身校准证书核验",
                "note": "★ **待采购登记占位**:本条目只表示'检验工位需要这种量具'(证据=工艺卡的检验方法),"
                        "不代表已选定型号/厂商/价格 ⇒ 采购清单会逐件标'缺:厂商型号/单价/交期/规格页/备选来源'",
            })
        if not new_items:
            print("  [%s] 量具条目已齐(%d 种)" % (app, len(gs)))
            continue
        print("  [%s] 用到 %d 种量具 ⇒ 新登记 %d 条占位:%s"
              % (app, len(gs), len(new_items), ", ".join(i["id"] for i in new_items)))
        if args.apply:
            out = os.path.join(ROOT, "apps", app, "catalog", "parts-gauge.json")
            doc = load(out) or {"schema": "simspace-catalog/1.0", "app": app,
                                "note": "★ 检验工位量具(待采购登记占位;型号/厂商/价格待填)",
                                "items": []}
            have = {str(i.get("id")) for i in (doc.get("items") or [])}
            for it in new_items:
                if it["id"] not in have:
                    doc.setdefault("items", []).append(it)
            doc["items"].sort(key=lambda i: str(i.get("id")))
            dump(out, doc)
            print("      已写入:%s" % os.path.relpath(out, ROOT))
    if not args.apply:
        print("  (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
