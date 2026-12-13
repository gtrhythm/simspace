#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把**标准件**（紧固件等）从别的 app 目录**带出处地**归位到本台目录 —— 让"候选池"有货。

> **为什么**：lab-thermal 的目录是从制造包反向归位建的（`make_catalog_from_package.py`），
> 只含**这台设备自己的件** ⇒ 于是它的 14 条连接在目录里**找不到任何紧固件候选**
> ⇒ 紧固件"选型"变成了"从零采购选型"。而这些标准件在**别的 app 的目录里已经登记好了**
> （同型号 · 同厂商 · 同规格页 · 同单价）⇒ 归位过来即可用，**不发明任何数据**。

## 纪律
  · 只搬**标准硬件类**条目(紧固件/弹簧/轴承/直线导轨等)⇒ 不搬别的设备的专有件
  · 逐条保留**出处**(`source_catalog`:来自哪个 app 的目录 · 原 id · 原 vendor_model/source_url/单价)
  · 已存在的 id **不覆盖**(本台自己的条目优先)
  · 搬进来的条目带 `borrowed_from` 标记 ⇒ 采购时按原页核对即可

用法:
  python3 tools/package/sync_standard_parts.py --app lab-thermal [--dry-run] [--apply]
"""
import argparse
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
# ★ 标准硬件类(别的设备专有件不搬)
STD_CATS = {"fastener", "spring", "bearing", "linear_guide", "pad_soft", "passive",
            "magnet", "adhesive", "material", "consumable", "wire", "joint"}
STD_ID_RE = (r"^(screw|nut|washer|circlip|dowel|heatset|t-nut|ball-|bearing-|linear-rail|"
             r"linear-bearing|spring-|threadlocker|adhesive|glue|shrink|wire|cable-tie|zip)")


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    app = args.app
    mine = catalog_items(app)
    print("== 标准件归位:%s ==" % app)
    print("   本台现有目录条目 %d 件" % len(mine))
    picked = {}
    for other in APPS:
        if other == app:
            continue
        for pid, it in sorted(catalog_items(other).items()):
            if pid in mine or pid in picked:
                continue
            cat = str(it.get("category") or "")
            if cat not in STD_CATS:
                continue
            import re
            if not re.match(STD_ID_RE, pid):
                continue
            item = dict(it)
            item["borrowed_from"] = {
                "source_catalog": "apps/%s/catalog" % other,
                "source_id": pid,
                "note": "★ 标准件归位(同型号同厂商同规格页);采购时按原厂商页核对",
            }
            picked[pid] = item
    print("   归位候选 %d 件:" % len(picked))
    for pid in sorted(picked)[:12]:
        it = picked[pid]
        print("      %-26s %s · %s" % (pid, it.get("name"), it.get("vendor_model") or "—"))
    if len(picked) > 12:
        print("      … 另有 %d 件" % (len(picked) - 12))
    if args.apply and picked:
        out = os.path.join(ROOT, "apps", app, "catalog", "parts-standard.json")
        doc = load(out) or {"schema": "simspace-catalog/1.0", "app": app,
                            "note": "★ 标准硬件条目(从其它 app 目录归位,带出处;不覆盖本台自己的条目)",
                            "items": []}
        have = {str(i.get("id")) for i in (doc.get("items") or [])}
        for pid, it in picked.items():
            if pid not in have:
                doc.setdefault("items", []).append(it)
        doc["items"].sort(key=lambda i: str(i.get("id")))
        dump(out, doc)
        print("   已写入:%s(共 %d 件)" % (os.path.relpath(out, ROOT), len(doc.get("items") or [])))
        print("   ⇒ 重跑 tools/package/torque_plan.py --app %s 刷新候选池" % app)
    elif not args.apply:
        print("   (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
