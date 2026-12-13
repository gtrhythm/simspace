#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**变体归属**：制造包按"本次要造哪一个变体"裁剪采购清单。

> 问题（交付演练发现）：制造包列的是**目录里的全部件** ⇒ J（皮带+40t 步进）与 K（丝杠）
>   两套传动件**同时在包里** ⇒ **采购清单多报** ⇒ "可下单"就不可信。
> 本工具：① 记录**所选变体**（`manufacturing/selected_variant.json`，人的决定）
>   ② 登记**变体→件**归属（`catalog/variant_usage.json`；模板按变体说明给出**建议**，人确认）
>   ③ 报出**归属覆盖率**：未归属的件 = 目录存量 ⇒ 采购前须确认

用法:
  python3 tools/package/variant_usage.py --app <dir> [--template] [--apply]
"""
import argparse
import glob
import json
import os
import re

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def variants(app):
    d = os.path.join(ROOT, "apps", app, "variants")
    out = {}
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        if os.path.basename(f) == "index.json":
            continue
        v = load(f) or {}
        if not isinstance(v, dict):      # 列表型文件(非变体)⇒ 跳过
            continue
        out[os.path.splitext(os.path.basename(f))[0]] = v
    return out


def catalog_items(app):
    out = {}
    for cf in glob.glob(os.path.join(ROOT, "apps", app, "catalog", "parts*.json")):
        d = load(cf) or {}
        items = []
        for k in ("parts", "items"):
            items += [x for x in (d.get(k) or []) if isinstance(x, dict)]
        for cat in d.get("categories") or []:
            if isinstance(cat, dict):
                items += [x for x in (cat.get("items") or []) if isinstance(x, dict)]
        for it in items:
            if it.get("id"):
                out[str(it["id"])] = it
    return out


# ★ 中文同义词表:变体说明是中文(助力带/超越离合轮/远端电机…),目录件名也是中文/英文混合
#   ⇒ 纯 ASCII 词匹配推不出件(telehand/lab 的建议一直是 0)。
#   ⇒ 这张表把**说明里的说法**映射到**目录里的说法**(同义词,不是新数据);命中后仍只是**建议**。
SYNONYMS = [
    # (说明里的说法, 目录件名/类别里应含的片段) —— ★ 允许**中英文两种写法**(目录件名有中文也有英文)
    ("助力带", ("同步带", "band")), ("公共带", ("同步带", "band")),
    ("离合", ("离合", "clutch")),
    ("远端电机", ("电机", "motor")), ("减速电机", ("减速电机", "gearmotor")),
    ("腱索", ("索", "tendon")), ("导绳", ("绳", "cable")),
    ("导轨", ("导轨", "rail")), ("滑块", ("滑块", "block", "carriage")),
    ("风扇", ("风扇", "fan")), ("排风", ("排风", "exhaust")),
    ("加热", ("加热", "heater")), ("制冷", ("chiller",)),
    ("探头", ("探头", "probe")), ("机架", ("rack",)), ("型材", ("型材", "profile")),
    ("电源", ("电源", "power", "adapter")), ("适配器", ("适配器", "adapter")),
    ("电池", ("电池", "battery")), ("蓝牙", ("蓝牙", "ble", "nrf")),
    ("相机", ("相机", "camera")), ("投影", ("投影", "projector")),
    ("卷筒", ("卷筒", "drum", "roller")), ("带轮", ("带轮", "pulley")),
    ("同步带", ("同步带", "belt")), ("皮带", ("皮带", "belt")),
    ("丝杠", ("丝杠", "leadscrew", "screw")), ("梯形丝杠", ("丝杠", "leadscrew")),
    ("滚珠丝杠", ("滚珠丝杠", "ballscrew")), ("齿条", ("齿条", "rack")),
    ("轴承", ("轴承", "bearing")), ("弹簧", ("弹簧", "spring")),
    ("夹爪", ("夹爪", "clamp")), ("压指", ("压指", "finger-pad")),
    ("拇指", ("拇指", "thumb")), ("食指", ("食指", "index")),
    ("中指", ("中指", "middle")), ("无名指", ("无名指", "ring")),
    ("小指", ("小指", "pinky")), ("腕", ("腕", "wrist")),
    ("离合轮", ("离合", "clutch")), ("绳轮", ("绳", "rope", "drum")),
]


def suggest_for_variant(vname, v, items):
    """按变体说明里的**关键词 + 中文同义词**建议它可能用到的件(建议,不是真源)。"""
    desc = str(v.get("_note") or "")
    words = set()
    for m in re.findall(r"[A-Za-z]+-?\d*[A-Za-z]*\d+", desc):
        w = m.lower()
        if len(w) >= 4:
            words.add(w)
    # 中文说法 ⇒ 目录里的说法
    zh = set()
    for src, dst in SYNONYMS:
        if src in desc:
            zh.add(tuple(dst))
    hits = []
    for pid, it in sorted(items.items()):
        name = str(it.get("name") or "").lower()
        pid_l = pid.lower()
        cat = str(it.get("category") or "").lower()
        for w in words:
            if w in name or w in pid_l:
                hits.append(pid)
                break
        else:
            for targets in zh:
                if any(t in name or t in pid_l or t in cat for t in targets):
                    hits.append(pid)
                    break
    return sorted(set(hits))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--template", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 变体归属 ==")
    for app in apps:
        adir = os.path.join(ROOT, "apps", app)
        vmap = variants(app)
        items = catalog_items(app)
        usage_path = os.path.join(adir, "catalog", "variant_usage.json")
        sel_path = os.path.join(adir, "manufacturing", "selected_variant.json")
        sel = load(sel_path) or {}
        if args.template:
            doc = {"schema": "simspace-variant-usage/1.0", "app": app,
                   "note": "★ 变体→件归属(人工确认):suggested 是**建议**(按变体说明关键词匹配),"
                           "确认后把 part_ids 里的条目改成本变体真正需要的",
                   "variants": {}}
            for vn, v in vmap.items():
                doc["variants"][vn] = {
                    "note": str(v.get("_note") or "")[:120],
                    "suggested": suggest_for_variant(vn, v, items),
                    "part_ids": [],
                }
            dump(usage_path, doc)
            print("  [%s] 归属模板已生成(%d 个变体)⇒ %s"
                  % (app, len(vmap), os.path.relpath(usage_path, ROOT)))
            continue
        usage = load(usage_path) or {}
        sel_name = sel.get("selected")
        if not sel_name:
            print("  [%s] ⚠ 未记录**所选变体** ⇒ 采购清单无法裁剪(可能多报)"
                  % app)
            continue
        got = (usage.get("variants") or {}).get(sel_name) or {}
        owned = got.get("part_ids") or []
        sug = got.get("suggested") or []
        pkg = load(os.path.join(adir, "manufacturing", "package.json")) or {}
        rows = pkg.get("rows", [])
        in_pkg = {r.get("part_id") for r in rows}
        need = set(owned)
        unknown = sorted(in_pkg - need)
        print("  [%s] 所选变体 %s · 已登记归属 %d 件 · 包内 %d 件 ⇒ 未归属 %d 件(采购前须确认)"
              % (app, sel_name, len(owned), len(in_pkg), len(unknown)))
    return 0


if __name__ == "__main__":
    main()
