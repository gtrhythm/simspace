#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""装配扭矩与紧固件**建议表** —— 让"每条连接用什么紧、拧多紧"从"全未声明"变成"有依据的建议"。

> ★ 纪律：这里的扭矩与规格是**工程默认档**（按 ISO 4762/ISO 898-1 强度等级 × 被连接件材料
>   推出的**常见作业扭矩区间**），**不是**厂商件规格 ⇒ 每条都标 `待确认(按实际紧固件厂商件)`。
>   我们**不编型号**：紧固件只给"类别 + 建议规格 + 依据"，具体型号仍需查目录/厂商。

判据来源（写进依据里，便于复核）:
  · 螺纹件拧紧扭矩取决于**紧固件强度等级**与**被连接件材料**；铝件内螺纹承载低 ⇒ 扭矩取下限、
    需弹性垫/尼龙锁紧螺母防松；PA-CF 打印件 ⇒ 建议**热熔螺母 + 自攻/机牙螺钉**，扭矩明显低于金属对金属。
  · 打印件反复拆装会磨损热熔螺母 ⇒ 建议"一次装配 + 可换金属螺母"的方案并登记。

用法: python3 tools/package/torque_plan.py [--app <dir>] [--md <输出>]
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# 常见作业扭矩档(N·m)—— 按紧固件规格 × 被连接件材料;等级取 8.8(不锈钢 A2-70)通用档
TORQUE = {
    ("M2", "metal"): (0.15, 0.25, "ISO 4762 8.8 常规装配下限"),
    ("M2", "plastic"): (0.08, 0.12, "打印件螺纹承载低 ⇒ 取金属件下限的 ~1/2"),
    ("M3", "metal"): (0.6, 0.8, "ISO 4762 8.8 into 铝/钢"),
    ("M3", "plastic"): (0.25, 0.4, "PA-CF/PLA 热熔螺母建议区间(厂商件为准)"),
    ("M4", "metal"): (1.2, 1.6, "ISO 4762 8.8 into 铝/钢"),
    ("M4", "plastic"): (0.4, 0.6, "打印件 ⇒ 金属件下限的 ~1/3"),
    ("M5", "metal"): (2.5, 3.2, "ISO 4762 8.8 into 钢;铝件取下限"),
    ("M6", "metal"): (5.0, 6.5, "ISO 4762 8.8 into 钢"),
}


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def is_plastic(mat):
    m = str(mat or "")
    return any(t in m for t in ("PA", "PLA", "PETG", "ABS", "ASA", "TPU", "尼龙", "打印", "树脂"))


def is_aluminium(mat):
    m = str(mat or "")
    return any(t in m for t in ("铝", "6061", "6063", "AL", "Al"))


def pick_size(child_material, child_size_mm):
    """按被连接件尺寸给建议规格(依据:小件用小螺钉,避免薄壁开裂)。"""
    s = float(child_size_mm or 0)
    if s <= 0:
        return "M3", "被连接件尺寸未登记 ⇒ 按最小常用规格"
    if s < 8:
        return "M2", f"被连接件最小尺寸 {s:.1f} mm ⇒ 建议 M2(避免薄壁开裂)"
    if s < 16:
        return "M3", f"被连接件最小尺寸 {s:.1f} mm ⇒ 建议 M3"
    if s < 30:
        return "M4", f"被连接件最小尺寸 {s:.1f} mm ⇒ 建议 M4"
    return "M5", f"被连接件最小尺寸 {s:.1f} mm ⇒ 建议 M5(型材框架常用)"


def catalog_fasteners(app):
    """目录里真实存在的紧固件条目(按 规格关键词 → 候选 id)⇒ 绑定建议只引用真实条目。"""
    import glob as _g
    out = []
    for cf in _g.glob(os.path.join(ROOT, "apps", app, "catalog", "parts*.json")):
        d = load(cf) or {}
        entries = []
        for key in ("parts", "items"):
            entries += [x for x in (d.get(key) or []) if isinstance(x, dict)]
        for cat in d.get("categories") or []:
            if isinstance(cat, dict):
                entries += [x for x in (cat.get("items") or []) if isinstance(x, dict)]
        for it in entries:
            pid = str(it.get("id") or "")
            nm = str(it.get("name") or "")
            ks = it.get("key_specs") or {}
            text = (pid + " " + nm + " " + " ".join(str(v) for v in ks.values())).lower()
            if not any(t in text for t in ("m2", "m3", "m4", "m5", "heatset", "螺钉", "螺母", "screw", "nut")):
                continue
            if any(t in text for t in ("螺母座", "leadscrew", "ballscrew", "丝杠")):
                continue  # 不是紧固件
            out.append({"id": pid, "name": nm, "thread": ks.get("thread"),
                        "specs": {k: v for k, v in ks.items() if k in
                                  ("thread", "length_mm", "material", "diameter_mm")},
                        "source": it.get("source_url") or it.get("source")})
    return out


def score_candidate(c, spec, family):
    """候选打分:专用件(型号含规格+长度)> 通用套件。"""
    pid = (c["id"] + " " + c["name"]).lower()
    sc = 0
    if spec.lower() in pid:
        sc += 2
    if re.search(r"%sx\d+" % spec.lower(), pid):
        sc += 1          # 型号含长度(如 screw-m3x10)⇒ 更贴近建议
    if "set" in pid or "套件" in c["name"]:
        sc -= 1          # 套件:能用但不精确
    return sc


def procurement_spec(spec, family, size_hint_mm):
    """**无目录候选**时给出采购规格建议(不是型号!)——人只需按此挑一件并登记型号/链接。"""
    grade = "A2-70(不锈钢,防锈优先)" if family.startswith("热熔") is False else "黄铜(热熔螺母)"
    return {
        "spec": spec,
        "thread": "%s×0.7" % spec,
        "head": "内六角(ISO 4762)" if "螺钉" in family else "—",
        "grade": grade,
        "length_hint_mm": (round(size_hint_mm, 1) if size_hint_mm else None),
        "note": "★ 这是**规格建议**不是型号:按此挑一件(记录型号+厂商页+单价+交期)",
        "search_hint": "%s 内六角螺钉 A2-70 %s×%d mm" % (spec, spec, int(size_hint_mm or 10)),
    }


def match_candidates(cands, spec, family):
    """按建议规格(M3…)在目录条目里找候选;热熔螺母/螺钉分族匹配。"""
    s = spec.lower()
    want_screw = ("螺钉" in family) or ("screw" in family.lower())
    out = []
    for c in cands:
        text = (c["id"] + " " + c["name"] + " " + str(c.get("thread") or "")).lower()
        if s not in text:
            continue
        is_heat = "heatset" in text or "热熔" in c["name"]
        if want_screw and is_heat:
            continue
        if (not want_screw) and not is_heat:
            continue
        out.append(c["id"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--md")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 装配扭矩与紧固件建议 ==")
    md = ["# 装配扭矩与紧固件建议（工程默认档 · 待确认）", "",
          "> ★ 每条都是**建议**：紧固件只给类别+规格区间，**不编型号**；扭矩按 ISO 4762 8.8 常规装配档"
          "按被连接件材料调整 ⇒ **需按实际厂商件确认**。", ""]
    for app in apps:
        app_dir = os.path.join(ROOT, "apps", app)
        fw = load(os.path.join(app_dir, "manufacturing", "assembly", "fasteners.json")) or {}
        pkg = load(os.path.join(app_dir, "manufacturing", "package.json")) or {}
        mat = {}
        size = {}
        for r in pkg.get("rows", []):
            mid = r.get("member_id")
            if not mid:
                continue
            mat[mid] = r.get("material") or ""
            sz = (r.get("source_geometry") or {}).get("size_mm")
            size[mid] = sz if isinstance(sz, (int, float)) else None
        edges = fw.get("edges") or []
        cands = catalog_fasteners(app)
        md += [f"## {app}", "",
               "| 连接(父→子) | 建议紧固件 | 建议扭矩(N·m) | 依据 | 状态 |", "|---|---|---|---|---|"]
        plan_rows = []
        n = 0
        for e in edges:
            p, c = e.get("parent"), e.get("child")
            cm = mat.get(c, "")
            pm = mat.get(p, "")
            kind = "plastic" if (is_plastic(cm) or is_plastic(pm)) else "metal"
            spec, why_size = pick_size(cm, size.get(c))
            tmin, tmax, why_t = TORQUE.get((spec, kind), TORQUE[("M3", kind)])
            if kind == "plastic":
                fam = "热熔螺母 M3 + 机牙/自攻螺钉" if spec == "M3" else f"热熔螺母 {spec} + 螺钉"
                tool = "电动螺丝刀(低扭矩档) + 扭力扳手"
            elif is_aluminium(cm) or is_aluminium(pm):
                fam = f"内六角螺钉 {spec} + 尼龙锁紧螺母"
                tool = "扭力扳手(小量程)"
            else:
                fam = f"内六角螺钉 {spec} + 螺母(必要时弹簧垫)"
                tool = "扭力扳手"
            md.append("| `%s` → `%s` | %s | %s–%s | %s; %s; %s | 待确认(厂商件为准) |"
                      % (p, c, fam, tmin, tmax, why_size, why_t, tool))
            cand = match_candidates(cands, spec, fam)
            # ★ 收敛到**单个最优候选**(专用件优先)⇒ 人只需"挑一个/确认一个"
            scored = sorted(cand, key=lambda cid: -score_candidate(
                next((x for x in cands if x["id"] == cid), {"id": cid, "name": ""}), spec, fam))
            primary = scored[0] if scored else None
            psize = size.get(c) or size.get(p)
            buy = None if cand else procurement_spec(spec, fam, psize)
            plan_rows.append({"parent": p, "child": c, "fastener_family": fam,
                              "suggested_spec": spec,
                              "catalog_candidates": cand,
                              "primary_candidate": primary,
                              "procurement_spec": buy,
                              "torque_nm": [tmin, tmax], "basis": [why_size, why_t, tool],
                              "status": ("bound-to-catalog-candidate" if cand
                                         else "suggested-pending-confirmation")})
            n += 1
        if not n:
            md.append("| — | （无连接记录） | | | |")
        md.append("")
        # ★ 机读产物(供审计/登记表读取):"有依据的建议" ≠ "已确认"
        _ad = os.path.join(app_dir, "manufacturing", "assembly")
        os.makedirs(_ad, exist_ok=True)
        json.dump({"schema": "simspace-torque-plan/1.0", "app": app,
                   "note": "★ 工程默认档的建议(**待确认**)⇒ 不等于已确认的扭矩;不编型号;"
                           "catalog_candidates 只引用目录里真实存在的条目",
                   "catalog_fasteners": cands,
                   "rows": plan_rows},
                  open(os.path.join(_ad, "torque_plan.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("  [%s] 连接 %d 条 · 建议已生成" % (app, n))
    if args.md:
        open(args.md, "w", encoding="utf-8").write("\n".join(md))
        print(f"建议表:{args.md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
