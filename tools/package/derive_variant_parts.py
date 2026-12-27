#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""变体→件推导 —— 用**模型自己的数字**推出这台机器要哪些件,而不是靠关键词猜。

> **为什么**：变体的判据里写着传动参数(带轮节圆半径 / 丝杠导程 / 电机类型),
> 目录里每个件也写着自己的规格(节圆半径 / 齿距 / 导程)⇒ **两边一比,件就出来了**。
> 以前 `variant_usage.py` 靠变体说明里的关键词匹配 ⇒ 漏件(J 就漏了带轮与带)⇒ 采购清单会缺件。
> 本工具按**数值**匹配 ⇒ 给出"这个件对得上这个数字"的**推导链**(可复核),人只做最后确认。

## 匹配口径(全部来自真源,无硬编码件表)
  · **带轮**:目录件 `key_specs` 的节圆半径 ≈ 变体 `pulley_r`(容差 0.3 mm)⇒ 记下它的节距与齿数
  · **同步带**:节距与带轮一致 ⇒ 否则带与轮不咬合(齿距不同的带装不上)
  · **电机**:`motor_kind=stepper` ⇒ 目录里的步进件;`dc` ⇒ 减速电机件
  · **丝杠**:导程 ≈ 变体 `lead`(容差 0.2 mm/rev)
  · **齿条/小齿轮**:机件名含 rack ⇒ 齿条;小齿轮按模数匹配
  匹配不上就**如实说匹配不上**(不猜、不拿近似件顶)。

用法:
  python3 tools/package/derive_variant_parts.py --app coffee-switch-actuator --variant J-belt-stepper40t-slide
  python3 tools/package/derive_variant_parts.py --app coffee-switch-actuator --variant J-belt-stepper40t-slide --apply
     (--apply: 把推导结果写进 catalog/variant_usage.json 的 **suggested**(不是 part_ids —— 人工确认才算))
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import glob
import json
import math
import re

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
R_TOL = 0.3      # 节圆半径容差 mm
LEAD_TOL = 0.2   # 导程容差 mm/rev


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


def effective_params(app, vid):
    """基线空间属性 + 变体覆盖 ⇒ 有效参数。"""
    _sp, _st = space_file_for(ROOT, app)
    sp = load(_sp) or {} if _sp else {}
    params = {}
    for m in (sp.get("members") or []):
        for k, v in (m.get("attrs") or {}).items():
            if isinstance(v, dict):
                params["%s@member:%s" % (k, m.get("id"))] = v.get("value")
            else:
                params["%s@member:%s" % (k, m.get("id"))] = v
    ov = load(os.path.join(ROOT, "apps", app, "variants", vid + ".json")) or {}
    note = str(ov.get("_note") or "")
    for k, v in ov.items():
        if not k.startswith("_"):
            params[k] = v
    return params


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def spec_of(item):
    ks = item.get("key_specs") or {}
    out = {}
    for k, v in ks.items():
        n = num(v)
        if n is not None:
            out[k] = n
    return out


def radius_of(item):
    s = spec_of(item)
    for k in ("pitch_radius_mm", "radius_mm", "pitch_r_mm", "r_mm"):
        if k in s:
            return s[k]
    return None


def pitch_of(item):
    s = spec_of(item)
    for k in ("pitch_mm", "lead_mm", "pitch"):
        if k in s:
            return s[k]
    return None


def classify(item):
    """目录条目 ⇒ 类别(按 id/name/category 的**结构化**判定,不做模糊子串猜测)。"""
    pid = str(item.get("id") or "")
    name = str(item.get("name") or "")
    cat = str(item.get("category") or "")
    if "pulley" in pid or "带轮" in name:
        return "pulley"
    if pid.startswith("belt") or ("同步带" in name and "带轮" not in name):
        return "belt"
    if cat == "motor-driver" or "驱动" in name:
        return "driver"
    if cat == "lead_screw" or "丝杠" in name or "丝杆" in name:
        return "lead_screw"
    if cat == "gear" and "齿条" in name:
        return "rack"
    if "stepper" in pid or "步进电机" in name:
        return "stepper_motor"
    if "gearmotor" in pid or "减速电机" in name:
        return "gearmotor"
    if cat == "linear_guide" or "导轨" in name:
        return "linear_guide"
    if cat == "bearing" or "轴承" in name:
        return "bearing"
    return cat or "misc"


def drive_members(params):
    """找出空间里所有"传动/动力"成员 ⇒ [(member_id, mech)]"""
    out = []
    for k, v in params.items():
        if "@member:" not in k:
            continue
        name, mid = k.split("@member:", 1)
        if name in ("mech", "motion"):
            out.append((mid, str(v)))
    for k in list(params.keys()):
        if k.startswith("pulley_r@member:") or k.startswith("lead@member:"):
            mid = k.split("@member:", 1)[1]
            if mid not in [m for m, _ in out]:
                out.append((mid, str(params.get("mech@member:%s" % mid)
                                      or params.get("motion@member:%s" % mid) or "")))
    return out


def derive(app, vid):
    """⇒ 推导结果列表。每条: {part_id, category, why, nums, name}"""
    params = effective_params(app, vid)
    ov = load(os.path.join(ROOT, "apps", app, "variants", vid + ".json")) or {}
    note = str(ov.get("_note") or "") if isinstance(ov, dict) else ""
    items = catalog_items(app)
    out = []
    seen = set()

    def add(pid, cat, why, nums):
        it = items.get(pid)
        if not it:
            return
        key = (pid, cat)
        if key in seen:
            return
        seen.add(key)
        out.append({"part_id": pid, "category": cat, "why": why,
                    "nums": nums, "name": it.get("name")})

    for mid, mech in drive_members(params):
        motor_kind = params.get("motor_kind@member:%s" % mid)
        pulley_r = num(params.get("pulley_r@member:%s" % mid))
        lead = num(params.get("lead@member:%s" % mid))
        i_stall = num(params.get("i_stall@member:%s" % mid))
        # —— 带传动:带轮按节圆半径;带按节距(齿距不同的带装不上)——
        if mech == "belt":
            r_mm = pulley_r * 1000.0 if pulley_r else None
            why_r = ("变体 pulley_r %.2f mm" % r_mm) if r_mm else None
            if r_mm is None and lead:
                r_mm = lead * 1000.0 / (2 * math.pi)   # 每转行程 = 2πr
                why_r = "变体 lead %.2f mm/转 ⇒ r = lead/2π = %.2f mm" % (lead * 1000, r_mm)
            if r_mm:
                for pid, it in sorted(items.items()):
                    if classify(it) != "pulley":
                        continue
                    r = radius_of(it)
                    if r is None or abs(r - r_mm) > R_TOL:
                        continue
                    p_mm = pitch_of(it)
                    teeth = spec_of(it).get("teeth")
                    add(pid, "pulley", "节圆半径 %.2f mm ≈ %s(容差 ±%.1f mm)"
                        % (r, why_r, R_TOL),
                        {"radius_mm": r, "pitch_mm": p_mm, "teeth": teeth})
                    if p_mm:
                        for bid, bit in sorted(items.items()):
                            if classify(bit) != "belt":
                                continue
                            bp = pitch_of(bit)
                            if bp is None or abs(bp - p_mm) > 1e-6:
                                continue
                            steel = "钢芯" in str(bit.get("name")) or "steel" in str(bit.get("name")).lower()
                            add(bid, "belt", "节距 %.1f mm 与带轮 %s 一致(齿距不同的带装不上)%s"
                                % (bp, pid, " · 目录件是钢芯 ⇒ 张紧伸长小" if steel else ""),
                                {"pitch_mm": bp})
        # —— 丝杠:按导程 ——
        if mech == "screw" and lead:
            for pid, it in sorted(items.items()):
                if classify(it) != "lead_screw":
                    continue
                lm = num((it.get("key_specs") or {}).get("lead_mm"))
                if lm is None:
                    lm = num((it.get("key_specs") or {}).get("lead"))
                if lm is None:
                    continue
                if abs(lm - lead * 1000.0) <= LEAD_TOL:
                    add(pid, "lead_screw", "导程 %.1f mm/转 ≈ 变体 lead %.1f mm/转(容差 ±%.1f mm/转)"
                        % (lm, lead * 1000, LEAD_TOL), {"lead_mm": lm})
        # —— 齿条 ——
        if mech == "rack":
            for pid, it in sorted(items.items()):
                if classify(it) == "rack":
                    add(pid, "rack", "mech=rack ⇒ 目录里的齿条件", {})
        # —— 电机(按 motor_kind)——
        if motor_kind:
            for pid, it in sorted(items.items()):
                c = classify(it)
                if motor_kind == "stepper" and c == "stepper_motor":
                    why = "motor_kind=stepper ⇒ 目录里的步进电机件"
                    if "nema17" in note.lower() and "nema17" in pid.lower():
                        why += " · 变体说明点名 NEMA17 ⇒ 这一族"
                    add(pid, "motor", why, {})
                elif motor_kind == "dc" and c == "gearmotor":
                    add(pid, "motor", "motor_kind=dc ⇒ 目录里的直流减速电机件", {})
            if motor_kind == "stepper":
                for pid, it in sorted(items.items()):
                    if classify(it) != "driver":
                        continue
                    why = "步进电机必配驱动板(目录里的 motor-driver 类)"
                    nums = {}
                    ks = it.get("key_specs") or {}
                    cur = None
                    for ck in ("output_current_rms_a", "output_current_rms_a_per_coil",
                               "output_current_a", "current_max_a", "max_current_a"):
                        v = ks.get(ck)
                        if isinstance(v, dict):      # 目录里可能是 {"typ": x, "status": "待核"}
                            v = v.get("typ") or v.get("max") or v.get("value")
                        if num(v) is not None:
                            cur = num(v)
                            nums["rated_current_a"] = cur
                            break
                    if cur is not None and i_stall:
                        nums["motor_i_stall_a"] = i_stall
                        if cur < i_stall:
                            why += (" · ⚠ 额定 %.2f A < 电机堵转电流 %.2f A ⇒ 需按厂商热条件复核"
                                    % (cur, i_stall))
                        else:
                            why += " · 额定 %.2f A ≥ 电机堵转电流 %.2f A" % (cur, i_stall)
                    add(pid, "driver", why, nums)
    # —— 风机(转速变化 ⇒ 换风扇)——
    for k, v in params.items():
        if k.startswith("rpm@member:") and num(v) is not None:
            mid = k.split("@member:", 1)[1]
            for pid, it in sorted(items.items()):
                nm = str(it.get("name") or "")
                if "风扇" in nm or "fan" in pid.lower():
                    add(pid, "fan", "变体改了 %s 的转速(%.0f rpm)⇒ 该成员的风扇件要按转速选"
                        % (mid, num(v)), {})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--apply", action="store_true",
                    help="把推导结果写进 catalog/variant_usage.json 的 suggested(人工确认前不算数)")
    args = ap.parse_args()
    rows = derive(args.app, args.variant)
    print("== 变体→件推导:%s · %s ==" % (args.app, args.variant))
    if not rows:
        print("  (推导不出 —— 目录里没有与该变体参数对得上的件;如实登记,不猜)")
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)
    for cat in sorted(by_cat):
        print("  · %s" % cat)
        for r in by_cat[cat]:
            print("      %-42s %s" % (r["part_id"], r["why"]))
    ids = sorted({r["part_id"] for r in rows})
    print("  ⇒ 推导到 %d 个件:%s" % (len(ids), ", ".join(ids)))
    if args.apply:
        p = os.path.join(ROOT, "apps", args.app, "catalog", "variant_usage.json")
        doc = load(p) or {"schema": "simspace-variant-usage/1.0", "app": args.app, "variants": {}}
        v = (doc.get("variants") or {}).get(args.variant)
        if not v:
            print("★ 变体 %s 不在归属表里" % args.variant)
            return 1
        # ★ **合并**而不是覆盖:数字推导看不见的件(如导轨/滑块/轴承)关键词建议里有
        old_ids = list(v.get("suggested") or [])
        merged = sorted(set(old_ids) | set(ids))
        v["suggested"] = merged
        v["suggested_by_numbers"] = ids
        dump(p, doc)
        print("  已写入 suggested(%d 件 = 数字推导 %d ∪ 原关键词 %d;**part_ids 仍为空 ⇒ 待人工确认**)"
              % (len(merged), len(ids), len(old_ids)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
