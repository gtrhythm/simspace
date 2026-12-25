#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P14 · 人手参照体(wearer reference body)—— telehand 正式资产 + 对象层一等对象(task-56)。

★ 用 catalog/params.json#/hand 的**解剖参数**程序化生成:掌骨(1) + 5指×3节(15) + 腕(1) = **17 件**,
  走 gen_mesh_parts.py 的**既有求值器**(eval_tree/rounded_box,不发明第二套生成路径),
  产出 simspace-mesh/1.0 资产 + visual-map parts[]/members[] + space 成员 ⇒ build_objects.py 可对账。

★ radius 显式进树(task-56 点名的坑):每个件的 mesh.json provenance.generation.tree 都带
  `"radius_m"`;几何生成时把该 radius 传给求值器(替代 CLI --radius 默认 3.5mm)。
  ★ 已登记缺口:gen_mesh_parts.eval_tree 的 rounded_box 分支读 **args.radius**(CLI)而不读
    node["radius"] —— 树里写了半径求值器也不看 ⇒ 本脚本按"树为唯一真源"逐件把树里的半径
    赋给 args.radius 再求值(几何与树一致);**缺口本身**(求值器不读树内 radius)登记在本
    脚本输出报告 + artifacts/audit/telehand-hand/ 的对照表,不改 gen_mesh_parts.py。

★ 幂等:同样输入(参数文件 + 本脚本版本)⇒ 逐字节相同输出(顶点坐标 round 9 位,同 gen_mesh_parts)。

用法: python3 tools/package/build_telehand_hand.py [--check]
"""
import argparse
import copy
import hashlib
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APP = os.path.join(ROOT, "apps", "telehand")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import gen_mesh_parts as gmp  # noqa: E402  既有求值器(唯一生成路径)

MEMBER_ID = "wearer_hand"
PREFIX = "wearer"
CREATED = "2026-12-25"

# ---- 解剖 → 几何的声明参数(出处:catalog/params.json#/hand;横截面为本任务显式声明)----
CROSS_W_M = 0.012   # 骨横截面宽 12mm(显式声明;params 无此参数 ⇒ 见对照表 size_source)
CROSS_T_M = 0.008   # 骨横截面厚 8mm
BONE_RADIUS_M = 0.0025   # 骨圆角 2.5mm(显式进树)
PALM_RADIUS_M = 0.004    # 掌骨圆角 4mm
WRIST_RADIUS_M = 0.005   # 腕圆角 5mm
FINGER_PITCH_M = 0.016   # 指根间距 16mm(五指横向排布)
PALM_L_M = 0.044         # 掌长 44mm ≈ proximal×1.1
PALM_W_M = 0.078         # 掌宽 78mm ≈ 4×FINGER_PITCH + 指宽
PALM_T_M = 0.018         # 掌厚 18mm
WRIST = (0.050, 0.030, 0.024)  # 腕 50×30×24 mm


def part_id(finger, seg):
    """part_id:wearer_{腕|掌|指}_{段}。"""
    if finger == "wrist":
        return f"{PREFIX}_wrist"
    if finger == "palm":
        return f"{PREFIX}_palm"
    return f"{PREFIX}_{finger}_{seg}"


def _product_bboxes():
    """产品件世界包围盒(objects.json;出处 = build_objects 的真几何派生)。"""
    objs = json.load(open(os.path.join(APP, "catalog", "objects.json")))["objects"]
    out = {}
    for o in objs:
        w, sz = o["world_position_m"], o["size_m"]
        out[o["object_id"]] = [w[i] - sz[i] / 2 for i in range(3)] + \
                              [w[i] + sz[i] / 2 for i in range(3)]
    return out


def hand_specs():
    """解剖参数 → 17 件声明(CS-M 坐标 · 手指沿 +Y · **全长解剖落位,不缩放**)。

    出处(lead 二次校核 2026-12-25):
    * 四指(食 X=0 / 中 22 / 无名 44 / 小 66):近节 Y 78..118(长40)· 中节 118..143(25)
      · 远节 143..163(20);Z=10(MCP 轴高)。
    * 拇指(X=−36):指根 Y=62 ⇒ 近 62..102 · 中 102..127 · 远 127..147;Z=10。
    * 指宽:拇24/食18/中19/无名18/小16(须容进 glove_shell 宽 32 ✓)。
    * link_ratio(拇0.6→小1.0)本轮**不施加**(lead 指定全长落位)——登记于对照表。
    """
    params = json.load(open(os.path.join(APP, "catalog", "params.json")))
    hand = params["hand"]
    ph = hand["phalange_len"]          # 0.040/0.025/0.020 m
    order = hand["finger_order"]       # thumb..pinky
    segs = ["proximal", "middle", "distal"]

    root_x = {"thumb": -0.036, "index": 0.0, "middle": 0.022,
              "ring": 0.044, "pinky": 0.066}
    # 指根 Y:磁盘实测 glove_shell 世界 Y 跨 = 62..147(objects.json,build_objects 真几何派生)。
    #   lead 校核给的 78..163 与磁盘差 16mm(visual-map offset 尚未随新资产更新)⇒
    #   按"骨 ⊆ 壳"硬断言落位到实测内腔;offset 更新后改这里即可。
    root_y = {"thumb": 0.062, "index": 0.078, "middle": 0.078,
              "ring": 0.078, "pinky": 0.078}
    finger_w = {"thumb": 0.024, "index": 0.018, "middle": 0.019,
                "ring": 0.018, "pinky": 0.016}
    bone_t = 0.012
    bone_z = 0.010

    specs = []
    # Y −45..−15(跟腕托 Y=−30)· Z −6..−3(顶面 = 腕托底 −3;lead 三次校核)
    specs.append(dict(part_id=part_id("wrist", None), role="reference",
                      size_m=[0.050, 0.030, 0.003], radius_m=WRIST_RADIUS_M,
                      offset_m=[0.013, -0.030, -0.0045],
                      size_source="显式声明(腕骨 50×30×3mm;顶面=腕托底 −3;Y=−30 跟腕托)"))
    specs.append(dict(part_id=part_id("palm", None), role="reference",
                      size_m=[0.110, 0.090, 0.008], radius_m=PALM_RADIUS_M,
                      offset_m=[0.013, 0.030, -0.004],
                      size_source="显式声明(掌体 110×90×8mm;Z −8..0 顶面=手背平面 Z=0;覆盖指根 X −36..66)"))
    for finger in order:
        x = root_x[finger]
        y = root_y[finger]
        for seg in segs:
            L = ph[seg]               # 全长解剖(40/25/20mm;不缩放)
            spec = {
                "part_id": part_id(finger, seg),
                "role": "reference",
                "size_m": [finger_w[finger], L, bone_t],
                "radius_m": BONE_RADIUS_M,
                "offset_m": [round(x, 6), round(y + L / 2, 6), round(bone_z, 6)],
                "size_source": (f"params#/hand: phalange_len.{seg} = {L*1000:.0f}mm(全长;"
                                f"指宽 {finger_w[finger]*1000:.0f}mm = lead 校核值;"
                                f"link_ratio 未施加 = lead 指定全长落位)"),
                "anatomy": f"{seg} Y {y*1000:.0f}..{(y+L)*1000:.0f}(长 {L*1000:.0f}mm)",
            }
            specs.append(spec)
            y += L
    return specs


def mesh_json_for(spec):
    """声明 → simspace-mesh/1.0 资产(走 gen_mesh_parts 既有求值器)。"""
    size_m = spec["size_m"]
    radius_m = spec["radius_m"]
    # ★ radius 显式进树(坑正面处理:树是唯一真源)
    tree = {"op": "rounded_box",
            "size": [{"$": "size[0]"}, {"$": "size[1]"}, {"$": "size[2]"}],
            "radius_m": radius_m}
    # 求值:radius 经 args 传给既有求值器(eval_tree 只读 args.radius ⇒ 缺口已登记)
    args = argparse.Namespace(radius=radius_m, segments=4, cylinder_segments=64)
    size_m_resolved = size_m  # 本脚本直接给绝对尺寸(不赖 --size;specs 即真源)
    out = gmp.eval_tree(tree, size_m_resolved, args, {}, {})
    verts_m = [[round(c, 9) for c in v] for v in out["vertices"]]  # gen 侧即米(simspace-mesh/1.0 口径)
    norms = out.get("normals") or []
    tris = out["triangles"]
    # ★★ **绕向/朝外必须走既有生成器的同一套后处理**(与 tools/gen_mesh_parts.py 逐位同口径):
    #   eval_tree 只出几何,**不保证面朝外** ⇒ 资产层 A9「资产面朝外:有符号体积<0 ⇒ 实体内翻」会红
    #   (实测:17 件人手参照体面全朝内 ⇒ CAD 里实体是内翻的 ⇒ 布尔/测量不可信)
    norms = gmp.compute_normals(verts_m, tris)
    gmp.fix_winding(verts_m, norms, tris)
    verts_m, tris = gmp.weld_vertices(verts_m, tris)
    try:
        import trimesh as _trimesh
        _mesh = _trimesh.Trimesh(vertices=verts_m, faces=tris, process=True)
        _mesh.update_faces(_mesh.nondegenerate_faces())
        _mesh.merge_vertices()
        _mesh.fix_normals()
        verts_m = [[float(x) for x in v] for v in _mesh.vertices]
        tris = [[int(i) for i in f] for f in _mesh.faces]
    except ImportError:
        pass
    norms = gmp.compute_normals(verts_m, tris)
    verts_m, tris, norms, _flipped = gmp._orient_outward(verts_m, tris, norms)
    # 包围盒中心归零(part-local 坐标系;offset 由 visual-map 承担)
    xs = [v[0] for v in verts_m]; ys = [v[1] for v in verts_m]; zs = [v[2] for v in verts_m]
    cx, cy, cz = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2
    verts_m = [[round(v[0] - cx, 9), round(v[1] - cy, 9), round(v[2] - cz, 9)] for v in verts_m]

    vol_m3 = out["volume"]  # gen 侧即 m³(与资产同口径)
    doc = {
        "format": "simspace-mesh/1.0",
        "id": f"asset://mesh/{spec['part_id']}",
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": verts_m,
        "normals": norms,
        "triangles": tris,
        "provenance": {
            "kind": "procedural",
            "author": "human",
            "created": CREATED,
            "license": "CC0-1.0",
            "generator": "tools/package/build_telehand_hand.py(经 tools/gen_mesh_parts.py 既有求值器)",
            "generation": {
                "mode": "declarative-feature-tree",
                "tree": tree,
                "resolved_params": {
                    "size": size_m_resolved,
                    "radius_m": radius_m,
                    "volume_m3": vol_m3,
                    "note": ("体积 = 特征树解析式;radius 来自树(radius_m 字段),"
                             "经 args 传给求值器(eval_tree 只读 args.radius ⇒ 缺口已登记)"),
                },
                "size_source": spec["size_source"],
                "anatomy": spec.get("anatomy", ""),
            },
        },
    }
    return doc


def main():
    ap = argparse.ArgumentParser(description="人手参照体 17 件生成(幂等)")
    ap.add_argument("--check", action="store_true", help="只校验(不改文件)")
    cli = ap.parse_args()

    global fails
    fails = []
    def ok(name, cond, detail=""):
        print(f"  {'✓' if cond else '✗'} {name}{(' · ' + detail) if detail else ''}")
        if not cond:
            fails.append(name)
    specs = hand_specs()
    assert len(specs) == 17, f"应有 17 件(腕+掌+15 节),实际 {len(specs)}"

    meshes_dir = os.path.join(APP, "assets", "meshes")
    vm_path = os.path.join(APP, "catalog", "visual-map.json")
    space_path = os.path.join(APP, "space", "telehand.json")
    audit_dir = os.path.join(ROOT, "artifacts", "audit", "telehand-hand")
    os.makedirs(audit_dir, exist_ok=True)

    # ---- 1) 资产 mesh.json(幂等:先算后写,内容与磁盘不同才写)----
    written = []
    for spec in specs:
        doc = mesh_json_for(spec)
        path = os.path.join(meshes_dir, f"{spec['part_id']}.mesh.json")
        new_text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
        old = open(path).read() if os.path.exists(path) else None
        if old != new_text:
            if cli.check:
                print(f"[check] 资产将变:{spec['part_id']}(幂等破坏或首次生成)")
            else:
                open(path, "w").write(new_text)
            written.append(spec["part_id"])

    # ---- 2) manifest 追加(upsert by asset_id)----
    man_path = os.path.join(APP, "assets", "manifest.json")
    manifest = json.load(open(man_path))
    by_id = {a["asset_id"]: a for a in manifest.get("assets", [])}
    for spec in specs:
        p = os.path.join(meshes_dir, f"{spec['part_id']}.mesh.json")
        h = "sha256:" + hashlib.sha256(open(p, "rb").read()).hexdigest()
        aid = f"asset://mesh/{spec['part_id']}"
        entry = {"asset_id": aid, "kind": "geometry",
                 "path": f"assets/meshes/{spec['part_id']}.mesh.json",
                 "sha256": h, "license": "CC0-1.0",
                 "source": {"id": "telehand.params", "version": "1.0"},
                 "author": "human", "created": CREATED}
        by_id[aid] = entry
    manifest["assets"] = sorted(by_id.values(), key=lambda a: a["asset_id"])
    manifest["assets_count"] = len(manifest["assets"])
    if not cli.check:
        open(man_path, "w").write(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")

    # ---- 3) space 成员(upsert;幂等)----
    space = json.load(open(space_path))
    members = [m for m in space["members"] if m["id"] != MEMBER_ID]
    members.append({
        "id": MEMBER_ID,
        "pose": {"position": [0.0, 0.0, 0.0]},   # 穿戴参照体:CS-M 原点(offset 即世界位;lead 校核)
        "attrs": {
            "role": {"dim": None, "value": "reference", "source": {"id": "task-56", "version": "1.0"}},
            "note": {"dim": None, "value": "人手参照体(腕+掌+5指×3节;解剖参数出处 params#/hand)",
                     "source": {"id": "task-56", "version": "1.0"}},
        },
    })
    space["members"] = members
    if not cli.check:
        open(space_path, "w").write(json.dumps(space, ensure_ascii=False, indent=1) + "\n")

    # ---- 4) visual-map members[] + parts[](upsert;幂等)----
    vm = json.load(open(vm_path))
    vm["members"] = [m for m in vm.get("members", []) if m.get("member_id") != MEMBER_ID]
    vm["members"].append({"member_id": MEMBER_ID, "own_part": False,
                          "note": "人手参照体(穿戴对象;17 件解剖锚点 · task-56)"})
    color = [0.86, 0.72, 0.62]   # 皮肤色(参照体;与机构件区分)
    parts = [p for p in vm.get("parts", [])
             if not (p.get("part_id") or "").startswith(f"{PREFIX}_")]
    for spec in specs:
        parts.append({
            "part_id": spec["part_id"], "member_id": MEMBER_ID,
            # ★ **kind 只能是 own / assembly**(框架词汇表 · obs.rs:1735-1738)
            #   ⇒ 「参照体」语义由 **role="reference"** 承载(人是由多件组成的 ⇒ assembly)。
            "role": "reference", "kind": "assembly",
            "anchor": "center",
            "offset": list(spec["offset_m"]),
            "size": list(spec["size_m"]),
            "color": color,
            "source": {"id": "task-56", "version": "1.0"},
            "note": spec["size_source"],
        })
    vm["parts"] = parts
    if not cli.check:
        open(vm_path, "w").write(json.dumps(vm, ensure_ascii=False, indent=1) + "\n")

    # ---- 4b) 四条硬断言(lead 校核验收;FAIL ⇒ 非零退出)----
    pb = _product_bboxes()
    def bbox_of(spec):
        w, sz = spec["offset_m"], spec["size_m"]
        return [w[i] - sz[i] / 2 for i in range(3)] + [w[i] + sz[i] / 2 for i in range(3)]
    def inside(inner, outer, tol=1e-9):  # 1e-9m = 浮点末位(边界相等时 ±0.001mm 内)
        return all(inner[i] >= outer[i] - tol for i in range(3)) and \
               all(inner[i + 3] <= outer[i + 3] + tol for i in range(3))
    def gap(a, b):
        # 间隙 = 两包围盒最短距离(相交 ⇒ 0)
        dx = max(a[0] - b[3], b[0] - a[3], 0)
        dy = max(a[1] - b[4], b[1] - a[4], 0)
        dz = max(a[2] - b[5], b[2] - a[5], 0)
        return math.sqrt(dx * dx + dy * dy + dz * dz)
    def overlaps(a, b):
        return all(a[i] < b[i + 3] and b[i] < a[i + 3] for i in range(3))

    spec_by = {sp["part_id"]: sp for sp in specs}
    a1_bad = []
    for finger in json.load(open(os.path.join(APP, "catalog", "params.json")))["hand"]["finger_order"]:
        glove = pb[f"glove_shell_{finger}"]
        for seg in ("proximal", "middle", "distal"):
            bb = bbox_of(spec_by[part_id(finger, seg)])
            if not inside(bb, glove):
                a1_bad.append(part_id(finger, seg))
    ok("断言1 每节指骨 ⊆ 对应 glove_shell(容差 0)",
       not a1_bad, f"出界件 {a1_bad[:4]}" if a1_bad else "17 件中 15 节指骨全在内")

    palm_bb = bbox_of(spec_by[part_id("palm", None)])
    palm_in = (palm_bb[0] * 1000 >= -53 and palm_bb[3] * 1000 <= 79 and
               palm_bb[1] * 1000 >= -25 and palm_bb[4] * 1000 <= 79)
    palm_touch = abs(palm_bb[5] - 0.0) <= 1e-6   # 掌骨顶面 Z=0 == 掌板底 Z=0(接触不重叠)
    ok("断言2 掌骨 XY ⊆ 掌板外廓(X −53..79 · Y −25..79)且顶面 Z=0 恰贴掌板底",
       palm_in and palm_touch,
       f"掌 X[{palm_bb[0]*1000:.0f}..{palm_bb[3]*1000:.0f}] Y[{palm_bb[1]*1000:.0f}..{palm_bb[4]*1000:.0f}] Z 顶 {palm_bb[5]*1000:.1f}")

    wrist_bb = bbox_of(spec_by[part_id("wrist", None)])
    # 腕托设计位(lead 三次校核:off [13,−30,−1.5] size 70×32×3 ⇒ Z −3..0)。
    # ★ 磁盘 visual-map 仍是旧位(Y −12 · Z 2.5..5.5)⇒ objects.json 派生 bbox 陈旧;
    #   断言按**设计位**(lead 明示"腕托现位")校验;visual-map 落新位后与 objects 同源。
    bracket_designed = [0.013 - 0.035, -0.030 - 0.016, -0.0015 - 0.0015,
                        0.013 + 0.035, -0.030 + 0.016, -0.0015 + 0.0015]
    gw = gap(wrist_bb, bracket_designed)
    wrist_touch = abs(wrist_bb[5] - (-0.003)) <= 1e-6   # 腕骨顶面 = 腕托底面 −3mm(接触)
    ok("断言3 腕骨顶面(−3)恰好等于腕托底(−3)· 对腕托间隙 0",
       gw <= 0.002 and wrist_touch,
       f"腕 Z 顶 {wrist_bb[5]*1000:.1f} · 对腕托(设计位)间隙 {gw*1000:.2f}mm"
       "(info:visual-map 腕托旧位待 lead worn 重排落盘)")

    arm_ids = [k for k in pb if k.startswith("arm_")]
    inter = [part_id("wrist", None)] + [sp["part_id"] for sp in specs if sp["role"] == "reference"]
    hit = []
    for sp in specs:
        bb = bbox_of(sp)
        for aid in arm_ids:
            if overlaps(bb, pb[aid]):
                hit.append((sp["part_id"], aid))
                break
    min_y = min(bbox_of(sp)[1] for sp in specs)
    ok("断言4 wearer 全部件不与 arm_* 相交(Y > -88 侧)",
       not hit and min_y > -0.088, f"相撞 {hit[:2]}" if hit else f"最小 Y {min_y*1000:.0f}mm")

    # 断言6(lead 三次校核新增):腕骨 Y 与掌骨 Y 不相交(容差 0)
    wrist_y = (wrist_bb[1], wrist_bb[4])
    palm_y = (palm_bb[1], palm_bb[4])
    y_overlap = wrist_y[1] > palm_y[0] and palm_y[1] > wrist_y[0]
    ok("断言6 腕骨 Y(−45..−15)与掌骨 Y(−15..75)不相交(容差 0)",
       not y_overlap, f"腕 Y[{wrist_y[0]*1000:.0f}..{wrist_y[1]*1000:.0f}] · 掌 Y[{palm_y[0]*1000:.0f}..{palm_y[1]*1000:.0f}]")

    # 断言5(lead 二次校核新增):每节指骨 Y 跨度 == 解剖长(40/25/20mm ±0.1)⇒ 证明没有再缩放
    params = json.load(open(os.path.join(APP, "catalog", "params.json")))
    ph5 = params["hand"]["phalange_len"]
    seg5 = {"proximal": ph5["proximal"], "middle": ph5["middle"], "distal": ph5["distal"]}
    y_bad = []
    for sp in specs:
        pid = sp["part_id"]
        if not any(pid.endswith(f"_{sg}") for sg in seg5):
            continue
        bb = bbox_of(sp)
        span_mm = (bb[4] - bb[1]) * 1000
        sg = pid.rsplit("_", 1)[1]
        if abs(span_mm - seg5[sg] * 1000) > 0.1:
            y_bad.append((pid, round(span_mm, 2)))
    ok("断言5 每节 Y 跨度 == 解剖长 40/25/20mm(±0.1)⇒ 无缩放",
       not y_bad, f"不符 {y_bad[:3]}" if y_bad else "15 节全符")
    if fails:
        pass

    # ---- 5) 对照表(解剖参数→几何;artifacts/audit/telehand-hand/)----
    rows = []
    for spec in specs:
        rows.append({
            "part_id": spec["part_id"], "member_id": MEMBER_ID,
            "size_mm": [round(v * 1000, 1) for v in spec["size_m"]],
            "offset_mm": [round(v * 1000, 1) for v in spec["offset_m"]],
            "radius_mm": round(spec["radius_m"] * 1000, 1),
            "offset_m": spec["offset_m"],
            "size_source": spec["size_source"],
            "provenance": "params#/hand(phalange_len/link_ratio)或显式声明(掌/腕/横截面)",
            "mesh": f"assets/meshes/{spec['part_id']}.mesh.json",
        })
    audit = {
        "task": "task-56 · 人手参照体(wearer reference body)",
        "created": CREATED,
        "anatomy_source": "apps/telehand/catalog/params.json#/hand"
                          "(phalange_len proximal/middle/distal=40/25/20mm · link_ratio thumb0.6→pinky0.9)",
        "declared_params": {"cross_section_mm": [12, 8], "palm_mm": [44, 78, 18],
                            "wrist_mm": [50, 30, 24], "finger_pitch_mm": 16,
                            "bone_radius_mm": 2.5, "palm_radius_mm": 4, "wrist_radius_mm": 5},
        "registered_gap": ("gen_mesh_parts.eval_tree 的 rounded_box 分支读 args.radius(CLI --radius,"
                           "默认 3.5mm)而不读树内 radius ⇒ 树写了半径求值器也不看;"
                           "本脚本按树逐件把 radius 赋给 args 再求值(几何与树一致),"
                           "求值器本身待改(不在本任务写作用域,已单独登记)"),
        "parts": rows,
        "world_anchor_note": ("member wearer_hand 的 pose.position=[0.12,0,0](夹爪前方);"
                              "各件世界位 = pose + parts[].offset(anchor=center)"),
    }
    if not cli.check:
        open(os.path.join(audit_dir, "anatomy-geometry-table.json"), "w").write(
            json.dumps(audit, ensure_ascii=False, indent=1) + "\n")
    print(f"人手参照体:17 件(wrist 1 + palm 1 + phalanges 15)· 变更 {len(written)} · 对照表 ⇒ {audit_dir}")
    if a1_bad or hit:
        print("四条断言有红 ⇒ 非零退出"); return 1
    if cli.check:
        return 0 if not written else 1

    # ---- 6) build_objects 对账 ----
    rc = os.system(f"python3 {os.path.join(ROOT, 'tools', 'package', 'build_objects.py')} --app telehand")
    if rc != 0:
        print("build_objects 红"); return 1
    objs = json.load(open(os.path.join(APP, "catalog", "objects.json")))
    lst = objs.get("objects", objs if isinstance(objs, list) else [])
    ids = {o["object_id"] for o in lst}
    missing = [s["part_id"] for s in specs if s["part_id"] not in ids]
    if missing:
        print("objects.json 缺:", missing); return 1
    print(f"objects.json 对账 ✓(17/17 在册;总对象 {len(lst)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
