#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**标准符合性体检(只读)** —— 逐台抽出「材料 / 工艺 / 连接方式 / 尺寸」,与 `standards/` 对账。

★ **定位**:这是**体检**,不是门禁 ⇒ **永远 exit 0** ⇒ 它的作用是**把「标准是隐式的」量化出来**,
  给后续两道真门禁(①物性出处 ②标准符合性)提供基线数字。
★ **为什么先做它(2026-12-28 用户追问引出)**:用户要「限定制造原材料」的流程 ⇒ 第一件事不是加门禁,
  而是**看清现状**:材料词表有几种写法?哪些写进模型了?哪些只活在散文里?界面强度是定出来的还是抄的?
  ⇒ ⇒ 本脚本只**读**,只**报**。

★ **报告口径**:
  ① 材料词表:每台用了哪些写法(原文)⇒ 能否归一到 `standards/materials.json` 的 id
  ② 覆盖度:成员带 material 的比例(分母 = 该 app 的空间成员数)
  ③ 派生可查性:密度 / μ / 承压 / 抗拔 / 接触刚度 —— 在标准库里查得到几个、查不到几个
  ④ 连接方式:装配侧 kind 是否在 `standards/connections.json` 的受控词表里
  ⑤ **需人工补的清单**:标准库里所有「未给」的项(逐条点名)⇒ 这就是人工活的边界

用法: python3 tools/validate/measure_material_conformance.py [--json <输出路径>]
退出码: 恒 0(体检不判红)
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
STD = os.path.join(ROOT, "standards")
sys.path.insert(0, os.path.join(ROOT, "tools"))

from app_registry import load_app_list  # noqa: E402


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_std():
    out = {}
    for name in ("materials", "processes", "interfaces", "connections", "purchased"):
        p = os.path.join(STD, name + ".json")
        if os.path.exists(p):
            out[name] = _read(p)
    return out


def alias_map(materials_doc):
    """原始写法 → 标准 id(精确匹配 + 规范化匹配)。"""
    exact, norm = {}, {}
    for mid, m in (materials_doc.get("materials") or {}).items():
        exact[mid] = mid
        for a in m.get("aliases_in_repo") or []:
            exact[str(a)] = mid
        key = re.sub(r"[\s;:,()\[\]·、,]", "", mid).lower()
        norm.setdefault(key, mid)
        for a in m.get("aliases_in_repo") or []:
            nk = re.sub(r"[\s;:,()\[\]·、,]", "", str(a)).lower()
            norm.setdefault(nk, mid)
    return exact, norm


def canon(text, exact, norm):
    t = str(text)
    if t in exact:
        return exact[t], "精确"
    nk = re.sub(r"[\s;:,()\[\]·、,]", "", t).lower()
    if nk in norm:
        return norm[nk], "规范化"
    return None, "未归一"


def scan_app(app):
    """逐台抽:材料词表 / 成员覆盖 / 装配侧 kind / 尺寸档。"""
    info = {"app": app, "materials_raw": collections.Counter(), "members": 0,
            "members_with_material": 0, "kinds": collections.Counter(),
            "thickness_mm": set(), "joints_total": 0, "joints_with_face_fields": 0}
    for path in sorted(glob.glob(os.path.join(ROOT, "apps", app, "space", "*.json"))):
        try:
            doc = _read(path)
        except (OSError, ValueError):
            continue
        for m in doc.get("members") or []:
            info["members"] += 1
            a = m.get("attrs") or {}
            hit = False
            for k in ("material", "frame_material", "surface_paint"):
                v = a.get(k)
                if isinstance(v, dict) and v.get("value") is not None:
                    info["materials_raw"][str(v["value"])] += 1
                    hit = True
            if hit:
                info["members_with_material"] += 1
    # 装配侧:仓内 + 仓外源树
    jpaths = [p for p in (os.path.join(ROOT, "apps", app, "design", "joints.json"),
                          "/simspace-root/projects/simspace-apps/%s/design/joints.json" % app)
              if os.path.exists(p)]
    # ★ 仓内与仓外**可能是同一份**(flap-plane 仓内是仓外的副本)⇒ ⇒ 按 joint id **去重**
    seen = set()
    for p in jpaths:
        try:
            doc = _read(p)
        except (OSError, ValueError):
            continue
        joints = doc.get("joints") if isinstance(doc, dict) else doc
        for j in joints or []:
            if not isinstance(j, dict):
                continue
            jid = str(j.get("id") or "")
            if jid in seen:
                continue
            seen.add(jid)
            info["joints_total"] += 1
            if j.get("kind"):
                info["kinds"][str(j["kind"])] += 1
            if j.get("face_interference_mm") is not None or j.get("bearing_area_mm2") is not None:
                info["joints_with_face_fields"] += 1
    # 零件表:材料 + 厚度
    for p in glob.glob(os.path.join(ROOT, "apps", app, "design", "parts.json")):
        try:
            doc = _read(p)
        except (OSError, ValueError):
            continue
        for x in doc.get("parts") or []:
            if x.get("thickness_mm") is not None:
                info["thickness_mm"].add(str(x["thickness_mm"]))
    info["materials_raw"] = dict(info["materials_raw"])
    info["kinds"] = dict(info["kinds"])
    info["thickness_mm"] = sorted(info["thickness_mm"])
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    std = load_std()
    if "materials" not in std:
        print("✗ 没有 standards/materials.json ⇒ 标准库还没建 ⇒ 本体检无从对账")
        return 0
    exact, norm = alias_map(std["materials"])
    apps, _ = load_app_list(ROOT)

    per_app, raw_all = [], collections.Counter()
    for app in apps:
        info = scan_app(app)
        raw_all.update(info["materials_raw"])
        mapped, unmapped = {}, {}
        for text, n in info["materials_raw"].items():
            mid, how = canon(text, exact, norm)
            if mid:
                mapped.setdefault(mid, {"写法定数": n, "原始写法": [], "匹配方式": how})
                mapped[mid]["原始写法"].append(text)
            else:
                unmapped[text] = n
        info["materials_mapped"] = mapped
        info["materials_unmapped"] = unmapped
        per_app.append(info)

    # 派生可查性
    mat_props = std["materials"].get("materials") or {}
    iface = std["interfaces"].get("interfaces") or {}
    derived = {"density": {}, "interface": {}}
    for mid, m in mat_props.items():
        p = m.get("properties") or {}
        derived["density"][mid] = p.get("density_kg_m3")
    for k, v in iface.items():
        derived["interface"][k] = {"mu": v.get("mu"), "sigma_bear_Pa": v.get("sigma_bear_Pa"),
                                   "sigma_pull_Pa": v.get("sigma_pull_Pa")}

    # 需人工补的清单
    todo = []
    for mid, m in mat_props.items():
        for pk, pv in (m.get("properties") or {}).items():
            if pv == "未给":
                todo.append({"kind": "material_property", "id": mid, "field": pk})
    for pid, p in (std["processes"].get("processes") or {}).items():
        for pk, pv in (p.get("capability") or {}).items():
            if pv == "未给":
                todo.append({"kind": "process_capability", "id": pid, "field": pk})
    for k, v in iface.items():
        for pk in ("mu", "sigma_bear_Pa", "sigma_pull_Pa", "contact_stiffness_N_per_m"):
            if v.get(pk) == "未给":
                todo.append({"kind": "interface_property", "id": k, "field": pk})
    for pid, p in (std["purchased"].get("purchased") or {}).items():
        if (p.get("spec") == "未给") or (p.get("source") or {}).get("status") == "未给":
            todo.append({"kind": "purchased_info", "id": pid, "field": "spec/source"})

    kinds_all = collections.Counter()
    for info in per_app:
        kinds_all.update(info["kinds"])
    conns = (std.get("connections") or {}).get("connections", {})
    allowed = set(conns.keys())
    for c in conns.values():          # ★ 同物异名(dowel ≡ pin · mortise_face ≡ tongue_slot)
        for a in c.get("aliases") or []:
            allowed.add(str(a))
    kind_unmapped = {k: v for k, v in kinds_all.items() if k not in allowed}

    report = {
        "schema": "simspace-material-conformance-report/1.0",
        "generated": "2026-12-29",
        "note": "★ 只读体检 ⇒ 不判红;数字是后续两道真门禁的基线",
        "material_vocabulary_size": len(raw_all),
        "material_vocabulary": dict(raw_all),
        "unmapped_writes": {k: v for k, v in raw_all.items()
                             if canon(k, exact, norm)[0] is None},
        "per_app": per_app,
        "connection_kinds": dict(kinds_all),
        "connection_kinds_unmapped": kind_unmapped,
        "derived_lookup": derived,
        "todo_human_items": todo,
        "todo_count": len(todo),
    }

    print("== 标准符合性体检(只读) ==")
    print("材料词表规模:%d 种写法(受控 id %d 个)" % (len(raw_all), len(mat_props)))
    print("未归一的写法:%d 种" % len(report["unmapped_writes"]))
    for k, v in sorted(report["unmapped_writes"].items(), key=lambda kv: -kv[1]):
        print("   · %-52s ×%d" % (k[:52], v))
    print("\n逐台:")
    for info in per_app:
        cov = (100.0 * info["members_with_material"] / info["members"]) if info["members"] else 0.0
        print("  %-24s 成员 %3d · 带材料 %3d(%5.1f%%) · 装配关系 %3d · 逐面字段 %3d · 材料写法 %d 种"
              % (info["app"], info["members"], info["members_with_material"], cov,
                 info["joints_total"], info["joints_with_face_fields"], len(info["materials_raw"])))
    print("\n连接方式受控性:总 %d 种 · 未受控 %d 种 %s"
          % (len(kinds_all), len(kind_unmapped), sorted(kind_unmapped) if kind_unmapped else ""))
    print("派生可查性:密度有值 %d/%d · 界面参数(材料对 %d)全「未给」"
          % (sum(1 for v in derived["density"].values() if v != "未给"), len(derived["density"]),
             len(derived["interface"])))
    print("\n需人工补的项:%d 条(逐条在 JSON 报告里)" % len(todo))

    if args.json:
        p = os.path.join(ROOT, args.json) if not os.path.isabs(args.json) else args.json
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
        print("报告:%s" % p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
