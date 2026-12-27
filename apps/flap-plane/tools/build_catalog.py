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
        "generator": "apps/flap-plane/tools/build_catalog.py(--check 守卫;勿手改)",
        "source_of_truth": "apps/flap-plane/docs/运动模式期望表.md(RED/DYN 登记)+ docs/期望对账表.md + catalog/motion-expectations.json(uncovered_reason)+ 空间真源 space/flap-plane.json(软链 ⇒ models/definition-c.json)",
        # ★ levels 序由本文件声明(门禁按声明顺序读,不硬编码 L0..L4;tools/validate/fidelity_guard.py:47)
        "levels": {
            "L0": "几何占位(仅包络;不参与物理)",
            "L1": "闭式代数(参数律/静态几何/阈值判定)",
            "L2": "逐帧积分(单自由度动力学/载荷分摊)",
            "L3": "接触解(齿轮啮合/轮地库仑/面承载/Hertz)",
            "L4": "涌现(多级耦合动力学:三级齿轮+轮地+电机+能量的接触解积分)",
        },
        "model_level": "L4",
        "model_level_reason": "mech.dyn 是多级耦合接触解的逐步积分(传动链涌现量:齿面力/背隙/拍击率/滑移率/能耗全部是它的涌现观测量)⇒ 整台下界 = L4",
        "coverage": {
            "gear_train": "L4",
            "ground_friction": "L4",
            "bevel_stage": "L2",
            "motor_chain": "L2",
            "propulsion": "L1",
            "face_bearing": "L2",
            "aerodynamics_wing": "缺口(升力/阻力无实现 ⇒ 飞不起来;本车是地面车,该缺口不阻塞地面结论)",
        },
        "known_uncovered": [
            "aero_lift(升力无实现;models/physics-gaps.json)",
            "aero_drag(阻力无实现;models/physics-gaps.json)",
            "flight.stability(闭环飞控 ⇒ T3 政策不引入)",
            "struct.connection_failure(整体散架:面级承载有原型但未入库)",
            "aero.check_* 判据族(ADR-0075 显式不做)",
            "EXP-G*/S*/J* 静态几何/降维类期望(主仓无对应判据 ⇒ 只登记,见 docs/运动模式期望表.md)",

            "mesh 缺口 = 0(真几何链路后;外购代理 15 件显式标注,5 件按体例不建模)",        ],
        "members": {},
        "relations": {},
        "functions": {
            "seat_shift": {"base": {"level": "L1", "assumes": ["接触刚度线性化(刚度× penetration)"], "not_modeled": ["真实接触力学(L3)", "塑性压溃(L4)"]}, "scope_units": []},
            "preload": {"base": {"level": "L1", "assumes": ["名义过盈以负名义间隙进链(线性弹簧)"], "not_modeled": ["多面过盈求解(兄弟树 joint_ext 原型)", "垫圈屈服"]}, "scope_units": []},
            "contact_eval": {"base": {"level": "L1", "assumes": ["间隙 ≤ 容差 ⇒ 接触;力 = 刚度×变形(线性)"], "not_modeled": ["接触面积真实形状(L3)", "摩擦生热(L4)"]}, "scope_units": []},
            "friction": {"base": {"level": "L1", "assumes": ["库仑摩擦系数为声明常数"], "not_modeled": ["粘滑振荡(L3)", "摩擦生热与温升降额(L4)"]}, "scope_units": []},
            "mech_dyn": {"base": {"level": "L4", "assumes": ["三级齿轮+冠级换向+轮地库仑+直流电机稳态直线(全部为代理式)"], "not_modeled": ["机翼气动(升力/阻力无实现)", "结构柔性/散架", "电感暂态"]}, "scope_units": []},
            "mech_gravity": {"base": {"level": "L1", "assumes": ["重力为常量加速度"], "not_modeled": ["重心随姿态变化(降维 DYN-09)"]}, "scope_units": []},
            "mech_publish_frame": {"base": {"level": "L1", "assumes": ["发布量=登记算式的静态值"], "not_modeled": ["运行期修正"]}, "scope_units": []},
            "mech_publish": {"base": {"level": "L1", "assumes": ["发布量=登记算式的静态值"], "not_modeled": ["运行期修正"]}, "scope_units": []},
            "joint_demand": {"base": {"level": "L2", "assumes": ["载荷路径系数为静态分摊(降维 DYN-11)"], "not_modeled": ["动态载荷传递(L4)"]}, "scope_units": []},
            "joint_face": {"base": {"level": "L3", "assumes": ["逐面独立承载(拉脱/承压/摩擦容量闭式)"], "not_modeled": ["面间耦合(相邻面共享压紧力)", "三维接触应力分布(L4)"]}, "scope_units": []},
            "contact_hertz": {"base": {"level": "L3", "assumes": ["Hertz 线接触闭式(干接触,无润滑)"], "not_modeled": ["弹流油膜(EHL)", "接触斑沿接触线积分"]}, "scope_units": []},
        },
        "criteria_requirements": {},
        "known_boundaries": [
            {"code": "MANUFACTURING-PACKAGE", "level": "已补齐(2026-12-27)", "detail": "manufacturing/ 已按四台体例补齐(package.json 65 行 · readiness.json 45/65 就绪 · process-cards 45 张 · sheets 45 张 DXF · assumptions · gaps);**剩余真缺口**:外购件厂商规格/订购链接目录没给 ⇒ 11 件未就绪(material_gaps.md),外购材料多为『只登记类』"},
            {"code": "VISUAL-MAP", "level": "已收口(2026-12-27 · 真几何链路)", "detail": "60/65 件有网格:45 件自制 = OCCT 真几何(解释器+OCP 实体+布尔,体积对账 ≤1% 逐件 PASS,见 assets/mesh-reconciliation.json);15 件外购 = **装配代理几何**(显式标注);5 件外购 rect 代理按四台体例不建模(not_modeled_by_convention)。生成器 = tools/build_meshes_true.py + build_objects_flap.py(--check 哈希守卫)"},
            {"code": "GENERATOR", "level": "冻结副本", "detail": "制造产物与运行定义是源树 lib/build_models.py 工具链的派生产物冻结副本(生成器未迁);守卫 = catalog/artifact-provenance.json + tools/verify_frozen_artifacts.py + 各生成器 --check"},
            {"code": "AERO-CHECK-FAMILY", "level": "登记", "detail": "兄弟树 aero.check_* 判据族未入库(ADR-0075 显式不做)"},
            {"code": "EXPECT-STATIC", "level": "登记", "detail": "EXP-G*/S*/J* 静态几何/降维类期望在主仓框架里没有对应判据 ⇒ 只登记(docs/运动模式期望表.md),不硬凑;H02 的无主判据即此"},
            {"code": "MEMBER-MOTION-VARS", "level": "结构登记(真缺口)", "detail": "【2026-12-28 修正】运动量已经在 judge_01 上声明(judge_01.vars = theta_A/omega_A/theta_B/omega_B/theta_C/omega_C/theta_E/omega_E/theta_W/omega_W/x_body/v_body —— 与 mech.dyn 写槽逐名对齐)⇒ 状态通道在动(x_body 随步 0→0.4145 m 实测)。真缺口=「几何成员没有逐件运动量;且 geometry.placement 无 read/op 绑定 ⇒ 位姿不随帧变化」⇒ 动态 CAD 取 motion.expected=state(状态动、几何静态基准位),理由逐字=『几何通道为静态基准位(placement 无 read/op ⇒ 位姿不随帧变化);状态通道在动(x_body/theta_* 随步演化)』;E3 后续=placement read/op 绑定(laser pos_act 体例),本轮不补"},            {"code": "MEMBER-TABLE-STRUCTURAL", "level": "真缺口(下一轮 E3)", "detail": "空间成员表只有传动链 38 件 ⇒ 机体结构件(deck/rails/bay/motor_mount/wing lugs 等)不是成员 ⇒ 它们既没有装配挂接关系(placement 无根,见 DYNAMIC-CAD)也没有逐成员运动量(见 MEMBER-MOTION-VARS)——两族缺口同根;E3 一轮补:成员表扩结构件(设计真源演进,单独一轮 + D1 复验)+ pos_act 体例运动量"},            {"code": "NON-MEMBER-PARTS", "level": "结构登记", "detail": "34 件网格件不在 definition-c 的成员表(衍生耳片/二级销/二级轴等)⇒ 无成员位姿 ⇒ 视觉/对象层按**该件真几何中心**摆位(offset = 网格中心 − 有效 pose(缺省[0,0,0]) ⇒ 偏差 0)⇒ ★ **真缺口 = 装配挂接关系对这 34 件无声明**(它们装在哪、随谁动,真源没写)⇒ 已登记,补挂接关系归设计真源下一轮"},
            {"code": "DYNAMIC-CAD", "level": "未交付", "detail": "【几何通道已通】26 个成员件真几何 · mesh-export 实测「成员网格 26 · asset 26 · 非投影 99 · PASS」· 无一件因 sha/路径被剔 ⇒ 【位姿阶段未交付】① 空间成员表只有传动链 38 件,结构件(deck/rails/bay/motor_mount)不是成员 ⇒ 挂接树无根(实测:23/26 件的连接对端不在成员表;可派生的『成员-成员』连接仅 3 件 gear pin 链)② 逐成员运动量未在空间里声明(成员 vars 只有 weight_N / seat_shift)⇒ 即便扩表也只得静态包 ⇒ 真修法 = ① 空间成员表扩结构件(设计真源演进,单独一轮 + D1 复验)② 逐成员运动量按 laser 的 pos_act 体例补 ⇒ 本轮不扩,静态装配交付物 = assembly STEP + exploded + order/fasteners(见 ASSEMBLY-PACKAGE)。E3-car 已落:成员表扩至 159(+34 结构件)、placement 158/159(根=deck_01 唯一,破环 14)、位姿阶段实测跑通(pose_*.step + animation.glb 21.2MB);**仍差(最后一环,tools/kernel 侧)**:preview 帧依赖 raster 内部内核跑批给出快照 —— camera 成员已按 SP-43 体例加入(tools/declare_render_rig.py;上次「相机读不出来」已消失),但 raster 实测「内核没给出任何快照(snapshots 探针为空)」⇒ 预览五件套不齐 ⇒ 按不交半成品纪律整包不交(GLB/位姿 STEP 已产出,暂存 artifacts/flap-plane/dynamic-cad-wip/);快照语义归 tools/kernel 侧拍板"},            {"code": "PHYSICAL-CLOSURE", "level": "未交付(未被覆盖,已显式可见)", "detail": "实物闭环门禁(M7 实物闭环 C1–C4,tools/validate/check_physical_closure.py)的**实现覆盖集当前只有四台**(该工具硬编码 app 表)⇒ 本车未被覆盖(覆盖缺口已在门禁输出里显式显示,不再静默;门禁退出码已改『有红即非零』,四台实测全绿 exit 0)⇒ 且即便覆盖,按现结构 **C2 也会红**(制造包 65 件 ↔ 空间 38 成员 ⇒ 根因 = 34 件无装配挂接声明,见 NON-MEMBER-PARTS)⇒ 真正的修法 = 补挂接关系(设计真源)⇒ 本轮不覆盖 ⇒ 如实登记"},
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
        "selected": "baseline",
        "selected_label": "baseline(P-G17 合并后基线)",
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
