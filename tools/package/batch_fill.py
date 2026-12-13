#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按**类**批量补录目录字段 —— 让数据补全从"逐件"变成"逐类"。

> 现状：就绪度与下单前审计报出的缺口，多是**同类件共享同一组答案**
>   （如"全部电子模块的材料=PCB+元件"·"全部外购光学件的单价区间"）。
> 本工具：① 把缺口按**类**（category + 名称模式）归组 ⇒ ② 为每类生成一份**填写模板**
>   `apps/<app>/catalog/fills/<class>.json`（含该类全部 part_id + 待填字段的默认值）
>   —— **填一次 defaults，整类生效**；③ `--apply` 把填好的模板写回目录条目。

用法:
  python3 tools/package/batch_fill.py --app <dir>            # 生成/刷新模板
  python3 tools/package/batch_fill.py --app <dir> --apply    # 把已填模板写回目录
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
FIELDS = ["material", "material_basis", "vendor_model", "unit_price_cny",
          "lead_time_days", "alt_source", "gauge", "print_time_h"]


DOCS = {}


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, obj):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def catalog_files(app):
    d = os.path.join(ROOT, "apps", app, "catalog")
    # ★ 含 "parts.json"(laser 的文件名没有连字符)+ "parts-*.json"
    return [os.path.join(d, f) for f in sorted(os.listdir(d))
            if f.endswith(".json") and (f.startswith("parts-") or f == "parts.json")]


def all_items(app):
    """catalog 全部条目: {part_id: (file, item)};同时缓存文档对象(写回时复用,避免重新加载冲掉改动)"""
    out = {}
    DOCS.clear()
    for cf in catalog_files(app):
        d = load(cf) or {}
        DOCS[cf] = d
        for key in ("parts", "items"):
            v = d.get(key)
            if isinstance(v, list):
                for it in v:
                    if isinstance(it, dict) and it.get("id"):
                        out[str(it["id"])] = (cf, it)
        # 嵌套:categories[].items[]
        for cat in d.get("categories") or []:
            if not isinstance(cat, dict):
                continue
            for it in cat.get("items") or []:
                if isinstance(it, dict) and it.get("id"):
                    out[str(it["id"])] = (cf, it)
    return out


def classify(item):
    """按 category + 名称模式归类(同类共享同一组答案)。"""
    cat = str(item.get("category") or "misc")
    name = str(item.get("name") or "")
    sub = None
    if re.search(r"模块|模组|开发板|模块", name):
        sub = "electronics-module"
    elif re.search(r"传感器|编码器|霍尔|限位", name):
        sub = "sensor"
    elif re.search(r"电源|适配器|电源模块|电池", name):
        sub = "power"
    elif re.search(r"导轨|丝杠|轴承|联轴|带轮|型材", name):
        sub = "linear-motion"
    elif re.search(r"激光|光学|镜头|LED|光源", name):
        sub = "optics"
    # ★ 子类与类别相同则不重复(sensor/sensor 之类太碎)
    if sub and sub != cat:
        return f"{cat}/{sub}"
    return cat


def gaps_of(item):
    """该条目缺哪些字段(按就绪七项 + 下单前审计的字段)。"""
    g = []
    mat = str(item.get("material") or "")
    if not mat or "未给" in mat or "未声明" in mat:
        g.append("material")
    if not item.get("material_basis"):
        g.append("material_basis")
    if str(item.get("make_or_buy") or "").startswith("外购"):
        if not item.get("vendor_model"):
            g.append("vendor_model")
        if not item.get("unit_price_cny"):
            g.append("unit_price_cny")
        if not item.get("source_url"):
            g.append("source_url")
        if not item.get("lead_time_days"):
            g.append("lead_time_days")
        if not item.get("alt_source"):
            g.append("alt_source")
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true", help="把已填模板写回目录条目")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 按类批量补录 ==")
    for app in apps:
        items = all_items(app)
        # 归组
        groups = {}
        for pid, (_cf, it) in items.items():
            g = gaps_of(it)
            if not g:
                continue
            cls = classify(it)
            groups.setdefault(cls, {"items": [], "fields": set()})
            groups[cls]["items"].append(pid)
            groups[cls]["fields"].update(g)
        fill_dir = os.path.join(ROOT, "apps", app, "catalog", "fills")
        os.makedirs(fill_dir, exist_ok=True)
        print(f"  [{app}] 缺口条目按类归组 {len(groups)} 类")
        for cls, g in sorted(groups.items()):
            fname = cls.replace("/", "__") + ".json"
            fp = os.path.join(fill_dir, fname)
            tpl = load(fp) or {}
            defaults = tpl.get("defaults") or {}
            fields = sorted(g["fields"])
            if args.apply:
                applied = 0
                for pid in g["items"]:
                    cf, it = items[pid]
                    changed = False
                    for f in fields:
                        v = defaults.get(f)
                        if v in (None, ""):
                            continue
                        if f in ("unit_price_cny", "lead_time_days", "print_time_h"):
                            try:
                                v = float(v)
                            except (TypeError, ValueError):
                                continue
                        if it.get(f) != v:
                            it[f] = v
                            changed = True
                    if changed:
                        applied += 1
                print(f"      {cls}: 写回 {applied} 件")
                continue
            # 生成/刷新模板(保留已填的默认值)
            new_defaults = {f: defaults.get(f, "") for f in fields}
            dump(fp, {"schema": "simspace-catalog-fill/1.0", "app": app, "class": cls,
                      "note": "★ 填 defaults 即可整类生效(逐件例外写 items_override);"
                              "字段空字符串 = 不改。字段含义:material 材料 · material_basis 材料依据 · "
                              "vendor_model 厂商型号 · unit_price_cny 单价(元) · "
                              "lead_time_days 交期(天) · alt_source 备选来源 · gauge 检验量具 · print_time_h 打印工时(h)",
                      "fields": fields,
                      "defaults": new_defaults,
                      "items": sorted(g["items"]),
                      "items_override": tpl.get("items_override") or {}})
            print(f"      {cls}: {len(g['items'])} 件 · 待填字段 {fields} ⇒ {os.path.relpath(fp, ROOT)}")
        if args.apply:
            # ★ 写回**内存里已改过的文档对象**(此前重新加载 ⇒ 把改动冲掉 ⇒ apply 成了空操作)
            for cf, d in DOCS.items():
                dump(cf, d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
