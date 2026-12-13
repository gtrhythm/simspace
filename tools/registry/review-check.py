#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P9-Q(task-25)· overlay 校验器(临时;registry 工具合并接线后由 --check 取代)。

校验四台 review overlay 与骨架登记表合并后的**有效决策表**:
  Q1 每格恰一有效决策;yes/no 都有 rationale{code∈白名单,text,evidence≥1};
  Q2 有效 yes ⇒ export_spec 全字段(mode∈词汇 / mapping / source / placement /
     appearance / outputs[] / verification{assert,result})非空;
  Q3 corrections 的 from 与骨架实际一致(复核是"逐项",不是凭空);
  Q4 修成 no 的格:其产物在成员粒度确实不存在(抽样对账真源产物清单);
  Q5 yes 码只出 {has-geometric-source, target-applicable, toolpath-actor};
     no 码 ⊆ spec §2 白名单。
用法: python3 artifacts/projection-registry-review-check.py   # 退出码 0 = 全绿
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APPS = ["laser-engraver", "telehand", "coffee-switch-actuator", "lab-thermal"]
NO_CODES = {"not-a-geometric-entity", "geometry-not-declared", "target-not-applicable",
            "represented-by-other-member", "superseded-by-richer-target", "no-stable-geometry-source"}
YES_CODES = {"has-geometric-source", "target-applicable", "toolpath-actor"}
MODES = {"analytic-solid", "faceted-brep", "mesh-only", "boolean-leaves", "contour-2d", "toolpath", "table"}
SPEC_FIELDS = ["mode", "mapping", "source", "placement", "appearance", "outputs", "verification"]

fail = []
summary = {}
for app in APPS:
    reg = json.load(open(f"{ROOT}/artifacts/{app}/projection-registry.json", encoding="utf-8"))
    ov = json.load(open(f"{ROOT}/artifacts/{app}/projection-registry-review.json", encoding="utf-8"))
    base = {(e["member_id"], e["target"]): e for e in reg["entries"]}

    # Q3 · corrections 的 from 与骨架一致
    for c in ov["corrections"]:
        b = base.get((c["member_id"], c["target"]))
        if b is None:
            fail.append(f"{app} {c['member_id']}|{c['target']}: 骨架无此格")
        elif c.get("from_decision") not in (None, b["decision"]):
            fail.append(f"{app} {c['member_id']}|{c['target']}: from_decision {c.get('from_decision')} ≠ 骨架 {b['decision']}")

    # 合并出有效决策表
    eff = {}
    for (m, t), e in base.items():
        eff[(m, t)] = {"decision": e["decision"], "rationale": e.get("rationale", {}),
                       "export_spec": e.get("export_spec", {})}
    for key, r in ov["rationale_overrides"].items():
        m, t = key.split("|")
        eff[(m, t)]["rationale"] = r
    for key, s in ov["export_spec_overrides"].items():
        m, t = key.split("|")
        eff[(m, t)]["export_spec"] = s
    for c in ov["corrections"]:
        eff[(c["member_id"], c["target"])]["decision"] = c["to_decision"]
        eff[(c["member_id"], c["target"])]["rationale"] = c["rationale"]
        if c.get("export_spec"):
            eff[(c["member_id"], c["target"])]["export_spec"] = c["export_spec"]

    yes = no = 0
    for (m, t), e in eff.items():
        tag = f"{app} {m}|{t}"
        r = e["rationale"]
        if not r.get("code") or not r.get("text") or not r.get("evidence"):
            fail.append(f"{tag}: Q1 rationale 不全(code/text/evidence)")
        if e["decision"] == "yes":
            yes += 1
            if r["code"] not in YES_CODES:
                fail.append(f"{tag}: Q5 yes 码 {r['code']} ∉ {sorted(YES_CODES)}")
            s = e["export_spec"]
            for f in SPEC_FIELDS:
                if f not in s or s[f] in ("", None, []):
                    fail.append(f"{tag}: Q2 export_spec.{f} 缺/空")
            if s.get("mode") not in MODES:
                fail.append(f"{tag}: Q2 mode {s.get('mode')} ∉ 词汇表")
            if s.get("mode") == "analytic-solid" and "csg" in str(s.get("mapping", "")).lower():
                fail.append(f"{tag}: Q2 离散/CSG 不得 analytic-solid")
        else:
            no += 1
            if r["code"] not in NO_CODES:
                fail.append(f"{tag}: Q5 no 码 {r['code']} ∉ §2 白名单")

    # Q4 · 修成 no 的格:成员粒度产物确实不存在(抽真源产物清单)
    for c in ov["corrections"]:
        if c["to_decision"] != "no":
            continue
        m, t = c["member_id"], c["target"]
        if app == "laser-engraver" and t == "cad-bom" and os.path.exists(f"{ROOT}/artifacts/laser-engraver/bom.json"):
            fail.append(f"{app} {m}|{t}: Q4 矛盾 — bom.json 存在")
        if t == "gcode" and app == "laser-engraver" and m in ("axis_x", "axis_y", "axis_z", "axis_a", "head"):
            fail.append(f"{app} {m}|{t}: Q4 矛盾 — 运动链成员应为 yes")
        if t == "cad-dxf" and app == "coffee-switch-actuator" and m == "bracket":
            fail.append(f"{app} {m}|{t}: Q4 矛盾 — bracket 应为 yes(motor_plate)")

    summary[app] = {"entries": len(base), "effective_yes": yes, "effective_no": no,
                    "corrections": len(ov["corrections"]),
                    "rationale_overrides": len(ov["rationale_overrides"]),
                    "spec_overrides": len(ov["export_spec_overrides"])}

if fail:
    print(f"FAIL {len(fail)} 项:")
    for x in fail[:40]:
        print("  ✗", x)
    sys.exit(1)
print("overlay 校验全绿:", json.dumps(summary, ensure_ascii=False))
