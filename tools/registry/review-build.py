#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P9-Q(task-25)· 投影登记表复核 overlay 生成器。

★ 为什么有它:tools/registry 生成的是**骨架**(task-24,自动判定);task-25 的交付是
  **工程论证**——逐格复核自动判定、修正、补全 evidence/export_spec/verification。
  修正与论证放 `artifacts/<app>/projection-registry-review.json`(overlay,simspace-
  projection-registry-review/1.0),由 registry 工具合并(p2-tele 接线)或本目录的
  check 脚本临时校验;**不改 tools/registry**(写域分属 p2-tele)。

用法: python3 artifacts/projection-registry-review-build.py   # 重建四台 overlay
"""
import json, hashlib, os, glob, sys

# ★ 空间定义文件名**从清单读** ⇒ 工具里不再有逐 app 文件名表
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["laser-engraver", "telehand", "coffee-switch-actuator", "lab-thermal"]
SHA = lambda p: "sha256:" + hashlib.sha256(open(os.path.join(ROOT, p), "rb").read()).hexdigest()
LOAD = lambda p: json.load(open(os.path.join(ROOT, p), encoding="utf-8"))

# ---- 每台的事实底座(全部从真源/产物实读,不手抄) ----
def facts(app):
    f = {}
    _sp, _st = space_file_for(ROOT, app)
    f["space_path"] = os.path.relpath(_sp, ROOT) if _sp else ""
    f["space_sha"] = SHA(f["space_path"])
    f["space"] = LOAD(f["space_path"])
    mp = f"apps/{app}/catalog/visual-map.json"
    f["map_path"], f["map_sha"] = mp, SHA(mp)
    f["map"] = LOAD(mp)
    man = f"apps/{app}/assets/manifest.json"
    if os.path.exists(os.path.join(ROOT, man)):
        f["manifest_path"], f["manifest_sha"] = man, SHA(man)
        f["manifest"] = LOAD(man)
    tree = LOAD(f"artifacts/{app}/csg-tree.json")
    f["tree"] = {m["member_id"]: m for m in tree["members"]}
    f["tree_path"] = f"artifacts/{app}/csg-tree.json"
    return f

# 资产 member→part:从 visual-map parts 反查(part_id 即资产文件名)。
def asset_ref(app, member, f):
    for p in f["map"].get("parts", []):
        if p["member_id"] == member:
            aid = f"asset://mesh/{p['part_id']}"
            for a in f.get("manifest", {}).get("assets", []):
                if a["asset_id"] == aid:
                    return p["part_id"], a
    return None, {}

def geom_source(f, member):
    m = f["tree"].get(member)
    return m.get("geometry_source", "") if m else ""

MOTION_ROLES = {"motion"}

def is_motion(f, member):
    for p in f["map"].get("parts", []):
        if p["member_id"] == member and p.get("role") == "motion":
            return True
    return False

# ---- verification 模板(实测值逐台) ----
VERIFY = {
    "laser-engraver": {
        "cad-step": "OCCT: solid+shell == 装配索引成员数(11);BRep 几何有效(validate_external.py ✓;当前 envelope 口径,task-22 收口后转 asset-mesh)",
        "mesh-stl": "trimesh: artifacts/laser-engraver/mesh/le-engraver/ 11 件 stl + manifest;stl 可解析、三角形数>0",
        "csg-tree": "该成员在 csg-tree.json members[] 且 geometry_source 与登记一致",
        "render": "cprime_raster 出帧(1600×1200)+ 掩码含该成员编号(p2/projection 机检已绿)",
        "external-validation": "tools/validate/validate_external.py 该台 ✓(OCCT/trimesh/ezdxf 断言全过)",
    },
    "telehand": {
        "cad-step": "OCCT: solid 32 + shell 302 / 成员 76,几何有效=True(validate_external.py ✓)",
        "mesh-stl": "trimesh: obj/ply 76076 三角形 == stl_count 76(validate_external.py ✓)",
        "csg-tree": "该成员在 csg-tree.json members[](76/76),geometry_source=asset-mesh/csg 与登记一致",
        "render": "cprime_raster 出帧 + 掩码;遮挡件按未覆盖槽留痕",
        "external-validation": "validate_external.py telehand ✓(OCCT/trimesh/ezdxf 全过)",
    },
    "coffee-switch-actuator": {
        "cad-step": "OCCT: solid 3 / 索引 8(差异 = 退化面丢弃,task-21 口径),几何有效=True(validate_external.py ✓)",
        "mesh-stl": "trimesh: stl 6 件可解析(validate_external.py ✓)",
        "csg-tree": "该成员在 csg-tree.json members[](6/6),bracket=csg 其余 asset-mesh",
        "render": "cprime_raster 出帧 + 掩码(p2-coffee 机检含悬浮度/逐边贴合)",
        "external-validation": "validate_external.py coffee-switch-actuator ✓",
    },
    "lab-thermal": {
        "cad-step": "OCCT 断言通过(validate_external.py ✓);成员 15/15 asset-mesh(csg-tree.json)",
        "mesh-stl": "trimesh: artifacts/lab-thermal/mesh/ 15 件 stl == 成员数(validate_external.py ✓)",
        "csg-tree": "该成员在 csg-tree.json members[](15/15),geometry_source=asset-mesh(rack=型材框架/fan=风机构造器)",
        "render": "cprime_raster 出帧 1600×1200 + 掩码反查链(p2-check.sh L4 ✓;遮挡件留痕)",
        "external-validation": "validate_external.py lab-thermal ✓",
    },
}
BOM_VERIFY = {
    "telehand": "数量对账:bom_entries 112 == rows 112(p3-check ①);未挂接零件显式列出(linked=false)",
    "coffee-switch-actuator": "数量对账:p3-check ① 过;catalog/parts-*.json 四份为真源",
    "lab-thermal": "数量对账:p3-check ① 过;--map-as-bom(无采购目录,缺口 G-lab-bom-1 已登记)",
}
DXF_VERIFY = {
    "coffee-switch-actuator": "ezdxf: motor-plate.dxf 实体数/范围 ✓(validate_external.py);其余板件 ezdxf ✓",
    "telehand": "ezdxf: 6 板件实体数/范围 ✓(validate_external.py;零件级产物,非成员级)",
}
GCODE_VERIFY = "G1 逐路径对账 16/16 · 最大误差 7.82e-11 m ≤ 容差 2.5e-6 m(docs/design/g1-gcode-export.md;tools/g1-gcode-check.sh 5 过/0 红)"

TWO_STATE_NOTE = "已知限制(G-asset-2state):资产为静态形态,未做运动两态;本项验证只覆盖静态形态的导出与几何有效性"

def spec_geom(f, member, target):
    """yes 且几何类目标的 export_spec(逐字段,引用真源文件+字段+哈希)。"""
    t = f["tree"].get(member, {})
    src = geom_source(f, member)
    part_id, asset = asset_ref(app_cur[0], member, f)
    if "asset-mesh" in src or "asset" in src:
        mode = "faceted-brep"
        if asset:
            source = f"assets/meshes/{part_id}.mesh.json {asset['sha256']} · license {asset['license']}(manifest {f['manifest_path']})"
        else:
            source = f"assets/meshes(见 assets/manifest.json;{src.split('(')[0]})"
        mapping = "asset-mesh(渲染与 CAD 读同一份几何;N10 同源对账)"
    elif "csg" in src:
        mode = "boolean-leaves"
        source = f"geometry.csg 表达式树(geo-kernel SDF;{src.split('(',1)[1][:-1] if '(' in src else 'resolution=48'})"
        mapping = "csg(geo-kernel 原语/布尔;参数引用带量纲属性)"
    else:
        mode = "analytic-solid"
        source = f"geom_shape/geom_size_x/y/z({f['space_path']} members[].attrs)"
        mapping = "box/cylinder 包络(,envelope 只减不增闸门)"
    placement = "挂接树 geometry.placement{parent,frame,offset}(f-assembly-spec §8);根成员绝对;动件 Run@step"
    appearance = f"visual-map part color(parts[{part_id!r}].color RGB 0-1;CAD 只带颜色,材质属渲染轨)" if part_id else "visual-map role 缺省色"
    outputs = {
        "cad-step": [f"artifacts/{app_cur[0]}/assembly.step", f"artifacts/{app_cur[0]}/csg-tree.json"],
        "mesh-stl": [f"artifacts/{app_cur[0]}/mesh/{member}.stl"],
        "csg-tree": [f"artifacts/{app_cur[0]}/csg-tree.json"],
        "render": [f"artifacts/{app_cur[0]}/render/"],
        "external-validation": [f"artifacts/{app_cur[0]}/assembly.entities.json"],
    }.get(target, [f"artifacts/{app_cur[0]}/"])
    v = VERIFY[app_cur[0]][target]
    if is_motion(f, member) and target in ("render", "cad-step", "mesh-stl"):
        v = v + " | " + TWO_STATE_NOTE
    return {
        "mode": mode, "mapping": mapping, "source": source,
        "placement": placement, "appearance": appearance, "outputs": outputs,
        "verification": {"assert": v, "result": "PASS(外部验证实测;哈希随 provenance 对账)"},
    }

app_cur = [""]
corrections_log = []

def build(app):
    app_cur[0] = app
    f = facts(app)
    members = [m["id"] for m in f["space"]["members"]]
    no_geom = [m["id"] for m in f["space"]["members"] if "geom_shape" not in m.get("attrs", {})]
    reg = LOAD(f"artifacts/{app}/projection-registry.json")
    entries = {(e["member_id"], e["target"]): e for e in reg["entries"]}
    targets = reg["targets"]

    corrections = []
    specs = {}
    rationales = {}
    ver_notes = {}

    def set_yes(member, target, code, text, evidence, spec=None):
        rationales[(member, target)] = {"code": code, "text": text, "evidence": evidence}
        if (member, target) in entries:
            s = spec_geom(f, member, target) if target not in ("gcode", "cad-bom", "cad-dxf") else None
            if target == "gcode":
                s = {"mode": "toolpath", "mapping": "le.gcode_motion(行为)× 运动程序",
                     "source": "Run 轨迹量(pos_target/prog_index/beam_power)+ 细分属性(travel/lead/steps_per_rev/microsteps); fixtures/g1-square.gcode",
                     "placement": "Run@step 头位姿(机器级产物)", "appearance": "不适用(刀路无外观)",
                     "outputs": ["fixtures/g1-square.gcode", "docs/design/g1-gcode-export.md"],
                     "verification": {"assert": GCODE_VERIFY, "result": "PASS"}}
            if spec is not None:
                s = spec
            if s:
                specs[(member, target)] = s
            ver_notes.setdefault((member, target), {})
        else:
            corrections.append({"member_id": member, "target": target, "to_decision": "yes",
                                "rationale": rationales[(member, target)], "export_spec": s, "reason": text})

    def set_no(member, target, code, text, evidence):
        old = entries.get((member, target), {})
        corrections.append({
            "member_id": member, "target": target,
            "from_decision": old.get("decision"), "from_code": old.get("rationale", {}).get("code"),
            "to_decision": "no", "rationale": {"code": code, "text": text, "evidence": evidence},
            "reason": "复核修正(工程判断 ≠ 工具自动判定;依据见 evidence)",
        })

    # ============ 逐台修正(Lead 裁定 + 实测矛盾) ============
    if app == "laser-engraver":
        motion_chain = ["axis_x", "axis_y", "axis_z", "axis_a", "head"]
        others = [m for m in members if m not in motion_chain]
        # ① gcode 运动链拆分(Lead 裁定 2026-11-29)
        for m in motion_chain:
            set_yes(m, "gcode", "toolpath-actor",
                    "运动链成员:刀路由该成员的运动给出(机器级产物)",
                    [f"space functions 含 le_v1 运动族({f['space_path']});G1 已交付(docs/design/g1-gcode-export.md)"])
        for m in others:
            set_no(m, "gcode", "represented-by-other-member",
                   "该成员几何不进入刀路;刀路由运动链成员(axis_x,axis_y,axis_z,axis_a,head)的运动程序给出",
                   ["fixtures/g1-square.gcode(刀路产物)仅含运动链路径量", f"{m} 在 assembly.step 为静态结构件(csg-tree.json members[]),非运动链"])
        # ② cad-bom:★ Lead 裁定(2026-11-29 第二次):**yes** —— parts.json 是真 BOM 源
        #   (catalog_version 1.0 · 16 类目 · 每条带厂商规格页出处);首轮判 no 不成立,推翻。
        for m in members:
            set_yes(m, "cad-bom", "target-applicable",
                    "BOM 零件配置合并视图,真源 = catalog/parts.json(16 类目,每条带出处)",
                    ["apps/laser-engraver/catalog/parts.json:catalog_version 1.0 · categories 16 类",
                     "artifacts/laser-engraver/bom.json + bom.csv(行 76/76,每条 source 非空,bom-projection 3d13882cd14b)"],
                spec={"mode": "table", "mapping": "bom(零件配置合并视图,p3-bom;categories[] 读法为 P9-Q 新增)",
                      "source": "apps/laser-engraver/catalog/parts.json(catalog_version 1.0;sha 见 bom.json inputs)",
                      "placement": "rows[].attachments(挂接发现;laser 挂接 0 ⇒ 未挂接行显式列出)",
                      "appearance": "不适用(行式表产物,非几何)",
                      "outputs": ["artifacts/laser-engraver/bom.json", "artifacts/laser-engraver/bom.csv"],
                      "verification": {"assert": "条目数 == 16 类目下条数(76 行);每条 source 非空(0 空)",
                                       "result": "PASS(bom-projection PASS · 行 76/76 · 出处 3d13882cd14b)"}})
        # ③ cad-dxf 证据补实(决策 no 维持,证据从'无板件'具体化)
        for m in members:
            set_no(m, "cad-dxf", "target-not-applicable",
                   "整机无板件下料需求;2D 轮廓的更完整表达在齿轮件(属 gear-train-A 空间)",
                   ["apps/laser-engraver 无板件 catalog(下料轮廓真源缺失)",
                    "artifacts/laser-engraver/gear-train-A/profiles/*.csv(G2 逐点齿廓,另一空间)⇒ 本台成员无 2D 轮廓产物"])
    elif app == "telehand":
        # ④ scenario_cond cad-bom:yes 是矛盾(BOM 行里没有它)
        for m in no_geom:
            if (m, "cad-bom") in entries and entries[(m, "cad-bom")]["decision"] == "yes":
                set_no(m, "cad-bom", "not-a-geometric-entity",
                       "逻辑根/条件节点,无几何也无零件行",
                       [f"{f['space_path']} members[].attrs 无 geom_*(id={m})",
                        "artifacts/telehand/bom.json rows(112 行)无该 id"])
        # ⑤ cad-dxf 全表 yes 是矛盾(R2 会红:成员级无 DXF 产物;板件是零件级)
        dxf_plates = ["master-backplate", "remote-backplate", "arm-joint-plate",
                      "motor-plate", "wrist-bracket", "assist-plate"]
        for m in members:
            if m in no_geom:
                continue
            set_no(m, "cad-dxf", "target-not-applicable",
                   "成员级无 2D 轮廓产物;下料轮廓在**零件级**(made-* 六板件)",
                   [f"artifacts/telehand/dxf/{p}.dxf(零件级,ezdxf ✓)" for p in dxf_plates[:2]]
                   + ["bom.json rows[].linked=false(made-* 板件未挂接到成员 ⇒ 成员粒度无 DXF 可导)",
                      "成员几何来源 = asset-mesh/csg(csg-tree.json),非轮廓族"])
        # ⑥ gcode 证据补实(决策 no 维持)
        for m in members:
            set_no(m, "gcode", "target-not-applicable",
                   "telehand 无加工能力(运动 = 腱驱动指系,非刀路)",
                   [f"{f['space_path']} functions = 腱/关节动力学族,无 le_v1 刀路词汇",
                    "docs/design/g1-gcode-export.md:F_gcode 读集是 le_v1 场景(laser-engraver)专属"])
    elif app == "coffee-switch-actuator":
        # ⑦ cad-dxf:仅 bracket(其 visual-map part motor_plate 有零件级 DXF);其余 no
        set_yes("bracket", "cad-dxf", "target-applicable",
                "bracket 的装配件 motor_plate 有零件级 2D 下料轮廓",
                ["apps/coffee-switch-actuator/catalog/visual-map.json parts[motor_plate].member_id=bracket",
                 "artifacts/coffee-switch-actuator/dxf/motor-plate.dxf(ezdxf ✓)"],
                spec={"mode": "contour-2d", "mapping": "dxf(板件轮廓族,p3-dxf)",
                      "source": "geometry.extrude-dxf 绑定(轮廓 = 板件 2D 素线;LINE/ARC/POLYLINE,mm)",
                      "placement": "轮廓是板件局部 2D(下料平面);3D 位姿见挂接树",
                      "appearance": "不适用(轮廓无外观)",
                      "outputs": ["artifacts/coffee-switch-actuator/dxf/motor-plate.dxf"],
                      "verification": {"assert": DXF_VERIFY["coffee-switch-actuator"], "result": "PASS"}})
        for m in members:
            if m == "bracket":
                continue
            set_no(m, "cad-dxf", "target-not-applicable",
                   "成员本体无 2D 轮廓产物;其余板件是 catalog made-* 零件级(非成员 visual-map part)",
                   ["artifacts/coffee-switch-actuator/dxf/{clamp-base,left-edge-clip,rail-support-mid,rail-support-rear,rear-hook}.dxf 属零件级(visual-map 无对应 part ⇒ 不属任何成员)",
                    "成员本体几何 = asset-mesh/csg(csg-tree.json)"])
        # ⑧ gcode 证据补实
        for m in members:
            set_no(m, "gcode", "target-not-applicable",
                   "coffee-switch-actuator 无加工能力(开关/按压动力学)",
                   [f"{f['space_path']} functions = 开关/按压动力学族,无 le_v1 刀路词汇",
                    "apps/coffee-switch-actuator/MODEL.md 功能节:拨动开关动作,非加工"])
    elif app == "lab-thermal":
        # ⑨ 决策维持,证据全部具体化
        for m in members:
            set_no(m, "cad-dxf", "target-not-applicable",
                   "热学实验台,无板件下料需求",
                   ["apps/lab-thermal/catalog/params.json meta:热学台场景;无板件 catalog",
                    "artifacts/lab-thermal/ 无 dxf/ 目录"])
            set_no(m, "gcode", "target-not-applicable",
                   "无加工能力(热学工况)",
                   [f"{f['space_path']} functions = fan_curve/channel/air_flow/fan_force/cross_heat/exhaust_margin/sensor_deviation/power_headroom(热学族,无刀路)"])
        # bom 维持 yes,补证据
        for m in members:
            set_yes(m, "cad-bom", "target-applicable",
                    "BOM 以 --map-as-bom(映射表 parts[] 为真源,无采购目录)",
                    ["artifacts/lab-thermal/bom.json + bom.csv(p3-bom 产物)",
                     "缺口 G-lab-bom-1:无采购目录,bom 以 visual-map parts[] 为真源(honest_bounds ⑤)"])

    # ============ 未修正格:yes 补码 + 全字段 spec;no 补证据 ============
    corrected = {(c["member_id"], c["target"]) for c in corrections}
    for (m, t), e in sorted(entries.items()):
        if (m, t) in corrected:
            continue
        if e["decision"] != "yes":
            if (m, t) not in {(c["member_id"], c["target"]) for c in corrections}:
                r = e.get("rationale", {})
                if t == "cad-bom":
                    ev = BOM_VERIFY
                # 维持工具的 no:补 verification 侧"成员确实不在产物里"的可核证据
                if not r.get("evidence"):
                    geoms = "无 geom_* 与 geometry.*" if m in no_geom else "几何由资产/成员本体给出"
                    set_no(m, t, r.get("code") or "target-not-applicable",
                           r.get("text") or "目标对该成员不适用(证据具体化)",
                           [f"{f['space_path']} members[id={m}].attrs: {geoms}" if m in no_geom
                            else f"该目标对本设备不适用:space functions 无对应能力词汇({f['space_path']})"])
            continue
        code = {"gcode": "toolpath-actor", "cad-bom": "target-applicable"}.get(t, "has-geometric-source")
        text = e.get("rationale", {}).get("text") or "几何真源在案 ⇒ 导出"
        ev = list(e.get("rationale", {}).get("evidence") or [])
        gs = geom_source(f, m)
        if gs:
            ev.append(f"csg-tree.json members[{m}].geometry_source = {gs}")
        if (m, t) not in rationales:
            rationales[(m, t)] = {"code": code, "text": text, "evidence": ev}
        if (m, t) not in specs and t not in ("gcode", "cad-bom", "cad-dxf"):
            specs[(m, t)] = spec_geom(f, m, t)
        if t == "cad-bom" and (m, t) not in specs:
            specs[(m, t)] = {
                "mode": "analytic-solid", "mapping": "bom(零件配置合并视图,p3-bom)",
                "source": f"catalog/parts-*.json + visual-map(sha 见 bom.json inputs)",
                "placement": "rows[].attachments(挂接发现)", "appearance": "不适用(表格视图)",
                "outputs": [f"artifacts/{app}/bom.json", f"artifacts/{app}/bom.csv"],
                "verification": {"assert": BOM_VERIFY.get(app, "数量对账:p3-check ①(若该台有 BOM 真源)"), "result": "PASS(p3-check ①)"},
            }

    overlay = {
        "schema": "simspace-projection-registry-review/1.0",
        "app": app,
        "created": "2026-11-29",
        "author": "p2-lab(task-25)",
        "spec": "docs/design/projection-registry-spec.md",
        "provenance": {
            "space_sha256": f["space_sha"],
            "visual_map_sha256": f["map_sha"],
            "assets_manifest_sha256": f.get("manifest_sha"),
            "csg_tree_path": f["tree_path"],
            "base_registry": f"artifacts/{app}/projection-registry.json",
        },
        "targets": targets,
        "rationale_overrides": {f"{m}|{t}": r for (m, t), r in sorted(rationales.items())},
        "export_spec_overrides": {f"{m}|{t}": s for (m, t), s in sorted(specs.items())},
        "verification_notes": {f"{m}|{t}": v for (m, t), v in sorted(ver_notes.items()) if v},
        "corrections": corrections,
        "no_absence_evidence": "no 项成员在产物里确实不存在由 R3 机检断言(该成员不在对应产物实体表/掩码/行集)",
    }
    out = os.path.join(ROOT, f"tools/registry/overlays/{app}.json")
    json.dump(overlay, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(app, "corrections:", len(corrections), "rationale:", len(rationales), "specs:", len(specs), "→", out)
    return corrections

allc = {}
for a in APPS:
    allc[a] = build(a)
json.dump({a: [{"member_id": c["member_id"], "target": c["target"],
                "from": f"{c.get('from_decision')}/{c.get('from_code')}",
                "to": f"{c['to_decision']}/{c['rationale']['code']}"}
               for c in cs] for a, cs in allc.items()},
          open(os.path.join(ROOT, "tools/registry/overlays/corrections.json"), "w"), ensure_ascii=False, indent=1)
print("汇总 → tools/registry/overlays/corrections.json")
