#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_catalog.py —— 从 design/*.json 真源生成 flap-plane 的 catalog 六件(任务:把小车补成可下单 · B 项)。

生成的文件(全部逐件出处指到 design 真源,不含第二份尺寸真源):
  catalog/parts-made.json        自制件(ply 拼版切割件;parts.json material=ply 45 件)
  catalog/parts-mechanics.json   外购/登记件(steel 20 件:电机/齿轮/轴/销/电池等,只登记不制造)
  catalog/part_members.json      件 → 装配成员归属(件 id == 空间成员 id,1:1;jc_*/fc_* 派生成员无制造件)
  catalog/fidelity.json          已知边界(保真度档登记;视觉映射缺资产 ⇒ 显式登记,不造假几何)
  catalog/information-budget.json 信息量预算(参数逐条的出处类别统计:手册/[估]/③声明/阈值)
  catalog/selected_variant.json  选定变体(单基线:P-G17 合并后基线)
  catalog/variant_usage.json     变体使用登记(全目录 1 变体,无切片)

用法:python3 apps/flap-plane/tools/build_catalog.py [--check]
  --check:不写文件,只核对在册文件与本脚本现算一致(幂等守卫;防手改漂移)。
"""
import collections
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
DESIGN = os.path.join(APP, "design")
MANU = os.path.join(APP, "manufacturing")


def load(rel):
    with open(os.path.join(DESIGN, rel), encoding="utf-8") as fh:
        return json.load(fh)


def bom_rows():
    p = os.path.join(MANU, "bom", "flap-plane-bom.csv")
    with open(p, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def build():
    parts_doc = load("parts.json")
    parts = parts_doc["parts"]
    params = load("parameters.json")["params"]
    bom = {r["零件 id"]: r for r in bom_rows()}
    made = [p for p in parts if p.get("material") == "ply"]
    bought = [p for p in parts if p.get("material") != "ply"]

    parts_made = {
        "schema": "flap-plane-parts-made/1.0",
        "generated": "2026-12-27",
        "generator": "apps/flap-plane/tools/build_catalog.py(本文件是生成产物,勿手改;--check 守卫)",
        "source_of_truth": "design/parts.json(material=ply 的 45 件)+ manufacturing/bom/flap-plane-bom.csv(净面积/质量);所有数值只从真源读",
        "units": {"length": "mm", "mass": "g", "area": "mm2"},
        "material": {
            "ply": {
                "spec": "3 mm 桦木胶合板(180×180 幅面,2 张拼版;利用率 0.583,出处 design/derived.json nest 口径)",
                "process": "CO2 激光切割(切割路径 = DXF,无割缝补偿;EXP-M1 口径)",
                "density_kg_m3": parts_doc["meta"].get("ply_density_kg_m3", None) or None,
                "note": "质量口径 = 净面积×板厚×密度(bom csv 质量口径列)",
            }
        },
        "totals": {
            "made_parts": len(made),
            "nested_parts": sum(1 for p in made if bom.get(p["id"], {}).get("入拼版", "").startswith("是")),
            "sheets": 2,
            "sheets_source": "manufacturing/cut-list/flap-plane-multi-sheet.csv + cad-manifest.json nest(2 张 180×180)",
        },
        "items": [
            {
                "item_no": "M%02d" % (i + 1),
                "id": p["id"],
                "name": p["name"],
                "material": "ply 3 mm",
                "process": "激光切割",
                "qty": p.get("qty", 1),
                "thickness_mm": p["thickness_mm"],
                "net_area_mm2": (bom.get(p["id"], {}) or {}).get("净面积 mm²"),
                "mass_g": (bom.get(p["id"], {}) or {}).get("质量 g"),
                "nested": (bom.get(p["id"], {}) or {}).get("入拼版", ""),
                "cut_file": "manufacturing/dxf/%s.dxf" % p["id"],
                "cut_file_sha256_source": "catalog/cad-manifest.json sha256[artifacts/dxf/%s.dxf](源树清单原样;本仓核对 = tools/verify_frozen_artifacts.py)" % p["id"],
                "library_refs": p.get("library_refs", []),
                "source": "design/parts.json#/parts[id=%s]" % p["id"],
            }
            for i, p in enumerate(sorted(made, key=lambda x: x["id"]))
        ],
    }

    parts_mech = {
        "schema": "flap-plane-parts-mechanics/1.0",
        "generated": "2026-12-27",
        "generator": "apps/flap-plane/tools/build_catalog.py(--check 守卫)",
        "source_of_truth": "design/parts.json(material=steel 的 20 件:外购/登记件,只登记不制造)+ manufacturing/bom/flap-plane-bom.csv",
        "note": "『steel』在兄弟树口径里 = 『只登记』类(见 bom csv 备注:material=steel 仅表示只登记类)⇒ 本清单是 **make/buy 的 buy 侧登记**(电机/伞齿轮组/轴承销/电池/轮轴等),不是材料声明",
        "items": [
            {
                "item_no": "B%02d" % (i + 1),
                "id": p["id"],
                "name": p["name"],
                "class": "外购/登记件",
                "qty": p.get("qty", 1),
                "flat_bbox_mm": None,
                "mass_g": (bom.get(p["id"], {}) or {}).get("质量 g"),
                "make_or_buy": "buy(外购)/register(只登记,不入拼版不进 DXF)",
                "source": "design/parts.json#/parts[id=%s]" % p["id"],
                "bom_note": (bom.get(p["id"], {}) or {}).get("备注(装配位置/接口)", "")[:400],
            }
            for i, p in enumerate(sorted(bought, key=lambda x: x["id"]))
        ],
    }

    # 件→装配成员:件 id == 空间成员 id(1:1);派生成员(jc_/fc_)无制造件
    member_ids = set()
    for sub in ("models-ext", "models"):
        p = os.path.join(APP, sub, "definition-c.json")
        if os.path.exists(p):
            member_ids = {m["id"] for m in json.load(open(p, encoding="utf-8"))["members"]}
            break
    part_members = {
        "schema": "flap-plane-part-members/1.0",
        "generated": "2026-12-27",
        "generator": "apps/flap-plane/tools/build_catalog.py(--check 守卫)",
        "source_of_truth": "design/parts.json(65 件)× models/definition-c.json(运行定义成员表)",
        "rule": "件 id == 装配成员 id(1:1;兄弟树 build_models 直接按件生成成员);派生成员(jc_* 接口成员 · fc_* 面接口成员)是**接触求解的派生对象**,无制造件",
        "mapping": [
            {"part_id": p["id"], "member_id": p["id"],
             "in_run_definition": p["id"] in member_ids,
             "kind": "made" if p.get("material") == "ply" else "bought/register"}
            for p in parts
        ],
        "derived_members_without_parts": sorted(m for m in member_ids if m not in {p["id"] for p in parts} and (m.startswith("jc_") or m.startswith("fc_"))),
    }

    fidelity = {
        "schema": "flap-plane-fidelity/1.0",
        "app": "flap-plane",
        "generated": "2026-12-27",
        "source_of_truth": "apps/flap-plane/docs/运动模式期望表.md(RED/DYN 登记)+ docs/期望对账表.md + catalog/motion-expectations.json(uncovered_reason)",
        "coverage": {
            "gear_train": "L3+(三级正齿啮合涌现:mech.dyn 接触解;齿面力/背隙/拍击率可判)",
            "ground_friction": "L3+(轮-地正则化库仑,带轮动力学;滑移率可判;P-G10d 口径)",
            "bevel_stage": "L2(换向级容量钳位;厂商额定扭矩 [目录量级])",
            "motor_chain": "L2(直流电机稳态直线 + 能量积分;无电感暂态)",
            "propulsion": "L1(桨推力闭式已入主仓 aero.prop/aero.drive;ADR-0075)",
            "aerodynamics_wing": "缺(升力/阻力无实现 ⇒ 飞不起来 ⇒ 本车是地面车,该缺口不阻塞地面结论)",
            "structural": "L2(面接口逐面承载 joint.face_hold;整体散架仍缺)",
        },
        "known_boundaries": [
            {"code": "VISUAL-MAP", "level": "缺口", "detail": "视觉映射未做:四台设备的 assets/meshes 是逐成员网格真值;本车的几何真值是 STEP + 拼版 DXF + parts.json,**不是网格** ⇒ assets/ 登记为缺口,不造假网格/假几何(造资产归下一轮)"},
            {"code": "GENERATOR", "level": "冻结副本", "detail": "制造产物是源树 lib/build_models.py 工具链的派生产物冻结副本(生成器未迁);守卫 = catalog/artifact-provenance.json + tools/verify_frozen_artifacts.py"},
            {"code": "MANUFACTURING-PACKAGE", "level": "缺口", "detail": "manufacturing/readiness.json(make/buy 逐件判定)· gaps.md · material_gaps.md · assumptions.json · process-cards · sheets 目录体例**尚未按四台口径补齐** ⇒ 本车还不是可下单制造包(本轮迁的是产物与清单)"},
            {"code": "AERO-CHECK-FAMILY", "level": "登记", "detail": "兄弟树 aero.check_* 判据族未入库(ADR-0075 显式不做)"},
        ],
    }

    classes = collections.Counter()
    for name, spec in params.items():
        cls = spec[5] if len(spec) > 5 and isinstance(spec[5], str) else "?"
        classes[cls] += 1
    information_budget = {
        "schema": "flap-plane-information-budget/1.0",
        "generated": "2026-12-27",
        "source_of_truth": "design/parameters.json(120+ 项参数,逐项带 [出处类别] 标签)",
        "counts_by_class": dict(classes),
        "note": "类别口径与兄弟树一致:手册(可查)/[估](工程量级,建议实测)/③声明(主控裁决,可改但记裁决)/阈值(判据口径);『估』类占比高 ⇒ 本车的动力学结论是**量级结论**,不是实测结论",
        "biggest_estimates": [
            {"param": "mu_ground", "value": "0.6", "class": "估", "why": "橡胶-木摩擦系数,无实测"},
            {"param": "ground_slip_ref_speed_mps", "value": "0.03", "class": "估", "why": "摩擦正则化尺度(数值化,非物理属性;P-G10d)"},
            {"param": "bevel_vendor_rated_torque_Nm", "value": "0.3", "class": "估", "why": "外购伞齿轮额定扭矩 [目录量级],购入后按铭牌回填"},
        ],
    }

    selected_variant = {
        "schema": "flap-plane-selected-variant/1.0",
        "selected": "baseline(P-G17 合并后基线)",
        "generated": "2026-12-27",
        "source_of_truth": "design/*.json(单一真源,无变体切片)",
        "note": "兄弟树的单变体设计 ⇒ 无 variants/ 目录;变体轴(换桨/换减速比/电池)登记为下一轮候选(EXP-R8 处置:轮级速比/轮径回①重配)",
    }
    variant_usage = {
        "schema": "flap-plane-variant-usage/1.0",
        "usage": [
            {"variant": "baseline", "used_by": ["runs/feasibility-digest.json(38 信封基线)", "conformance/cases/aero-*.json(推进两用例)"]},
        ],
        "generated": "2026-12-27",
    }
    return {
        "catalog/parts-made.json": parts_made,
        "catalog/parts-mechanics.json": parts_mech,
        "catalog/part_members.json": part_members,
        "catalog/fidelity.json": fidelity,
        "catalog/information-budget.json": information_budget,
        "catalog/selected_variant.json": selected_variant,
        "catalog/variant_usage.json": variant_usage,
    }


def main():
    check = "--check" in sys.argv
    outs = build()
    bad = 0
    for rel, data in outs.items():
        path = os.path.join(APP, rel)
        new = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
        if check:
            old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            if old != new:
                bad += 1
                print("[FAIL] %s 与现算不一致(手改或真源变了 ⇒ 重跑生成器)" % rel)
            else:
                print("  OK   %s" % rel)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            print("written %s" % rel)
    if check:
        print("== build_catalog --check: %d 件, %d 件不一致" % (len(outs), bad))
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
