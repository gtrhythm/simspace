#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""★ TeleHand 穿戴态布局生成器 —— 把 83 个产品件按「戴在手上」重排。

★ **为什么要有它(2026-12-25)**:telehand 原来的布局是**零件平铺在一张虚拟平面上**
  (5 根 350 mm 腱鞘并排漂在 z=175 · 5 段 180 mm 臂管排在 x=100..900 且段间差 20 mm
  · 7 块板件全在原点 · 指垫与远端手分离)⇒ ⇒ **那不是一件能戴的产品**。
  ⇒ ⇒ 本脚本按 `catalog/worn-layout.json`(声明,出处逐条注明)把每个件放到它的解剖锚点上,
  ⇒ ⇒ 写回 `catalog/visual-map.json` 的 `offset`(**位置真源**)⇒ ⇒
  ⇒ ⇒ `build_objects.py` 重生成 `objects.json` ⇒ ⇒ **CAD/渲染/设计图/2D/装配/说明书自动全变**。

★ **不改几何**:只改位置。件的几何、材质、颜色、角色一律不动。

★ **口径**:world = 空间成员 pose + visual-map offset;anchor=="base" 时渲染器再抬 size_z/2
  ⇒ ⇒ 想让**件中心**落在 P ⇒ anchor=center ⇒ offset=P;anchor=base ⇒ offset_z = P_z - size_z/2
  (与 tools/package/build_objects.py 的 anchor 口径逐位一致)。

用法:
  python3 tools/package/build_telehand_worn.py            # 写入 visual-map.json
  python3 tools/package/build_telehand_worn.py --dry-run  # 只算不写(打印对照表)
  python3 tools/package/build_telehand_worn.py --report   # 落 artifacts/audit/telehand-worn/
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APP = "telehand"
FO = ["thumb", "index", "middle", "ring", "pinky"]


def mm(v):
    return v / 1000.0


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


_LC_CACHE = {}


def local_center(part_id):
    """★ 网格资产的**局部包围盒中心**(米)—— 渲染器按件中心平移网格 ⇒
       件的世界包围盒中心 = 件中心 + 局部中心 ⇒ 排布时必须减掉它。
       (真源派生的件(STL/DXF)包围盒中心不在原点 ⇒ 不减就会整体偏掉。)"""
    if part_id in _LC_CACHE:
        return _LC_CACHE[part_id]
    path = os.path.join(ROOT, "apps", APP, "assets", "meshes", "%s.mesh.json" % part_id)
    c = [0.0, 0.0, 0.0]
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            vs = json.load(fh).get("vertices") or []
        if vs:
            for i in range(3):
                c[i] = (min(v[i] for v in vs) + max(v[i] for v in vs)) / 2.0
    _LC_CACHE[part_id] = c
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    base = os.path.join(ROOT, "apps", APP)
    L = load(os.path.join(base, "catalog", "worn-layout.json"))
    vm = load(os.path.join(base, "catalog", "visual-map.json"))
    space = load(os.path.join(base, "space", "telehand.json"))

    F, A, R = L["finger"], L["arm"], L["remote"]
    geo = {}
    for m in space["members"]:
        at = m.get("attrs") or {}

        def g(k):
            return (at.get(k) or {}).get("value")

        geo[m["id"]] = (g("geom_size_x"), g("geom_size_y"), g("geom_size_z"))

    place = {}   # part_id -> (world_center_mm, note)

    # ── CS-M 穿戴端(主手)───────────────────────────────────────────────
    for f in FO:
        rx, ry = F["root_x_mm"][f], F["root_y_mm"][f]
        w = F["width_mm"][f]
        mcp_z = F["mcp_axis_z_mm"]
        rope_z = F["rope_plane_z_mm"]
        shaft_y = ry + F["shaft_dy_mm"][f]
        shell_len = 85.0     # 【参数】hand.phalange_len 三节合计 40+25+20
        # 指套:套在该指的近/中/远三节上 ⇒ 沿 +Y
        place[f"glove_shell_{f}"] = ((rx, ry + shell_len / 2.0, mcp_z),
                                    f"【文档】§2.1 指套长=三节链长;指轴高=MCP轴 Z{mcp_z}")
        # 导向滑轮:在指根(MCP)近端、**套内**(绳平面)
        #   ★ Y = 指根 + 10 ⇒ 滑轮(∅20)正好在指套基部里、绕它出线 ⇒ 索路与轮真接触
        #   (此前 Y=指根−12 ⇒ 滑轮落在掌板覆盖区里 ⇒ 机构被板埋掉)
        place[f"glove_pulley_{f}"] = ((rx, ry + 10.0, rope_z),
                                      f"【设计】指套基部内的导向滑轮(∅20×8)· 轮轴高=绳平面 Z{rope_z}")
        # 输出轴绳鼓:与指根同 X、Y 前移、绳平面(轴心)⇒ 鼓体 Z 10..22 坐在掌板顶面 Z10
        place[f"shaft_drum_{f}"] = ((rx, shaft_y, rope_z),
                                    f"【文档】§2.2 输出轴 X=指根X · Y=指根Y{F['shaft_dy_mm'][f]:+d} · Z={rope_z}")
        # 编码器:装在轴塔背面(塔半宽 22.7)· 坐在掌板上(Z 10..20)
        place[f"encoder_{f}"] = ((rx, shaft_y - 22.7 - 9.0, rope_z - 1.0),
                                 f"【文档】§2.2 轴塔半宽 22.7 ⇒ 编码器贴塔背面")
        # 指令索(Bowden 外管 ∅5 示意):主端绳鼓 Y=48 → 臂上导向轮 ×5 → 远端卷筒 Y=-968
        #   ⇒ 全长 1016 mm,沿绳平面 Z=16 走直线(分段绕行由臂上导向轮承担)
        place[f"tendon_sheath_{f}"] = ((rx, -460.0, rope_z),
                                       f"【文档】§3.2 索路:主端绳鼓(Y=48)→臂导向轮×5→远端卷筒(Y=-968)⇒ 长 1016")
    # 掌板 / 背板 / 腕托(CS-M)
    # ★ **Z 栈按文档口径**(layout-and-fixture.md:57「Z=0 = 掌板贴手背的平面」· :99 绳平面 16 · :114-119):
    #   掌骨 −8..0(手背 Z=0)⇒ 掌板 0..10(厚 10,底贴手背)⇒ 背板 10..13 ⇒ 绳鼓(轴心16,高12)=10..22 坐在掌板上
    place["made-master-palm-plate"] = ((13.0, 27.0, 5.0),
                                       "【设计】掌板覆盖 X -53..79 · Y -25..79 · 厚 10 ⇒ Z 0..10,底贴手背 Z=0")
    place["made-master-backplate"] = ((13.0, 27.0, 11.5),
                                      "【设计】背板叠在掌板背侧(厚 3)⇒ Z 10..13")
    place["made-wrist-bracket"] = ((13.0, -30.0, -1.5),
                                   "【设计】腕托:掌板后缘之外、贴腕骨顶面 Z=-3(厚 3)⇒ Z -3..0")

    # ── CS-A 传动臂(沿 -Y 向近端延伸)───────────────────────────────
    tz = A["tube_z_mm"]
    rope_z = F["rope_plane_z_mm"]      # 索路平面(CS-M 声明)⇒ 臂上的导向轮必须与它同高
    for i in range(1, A["segments"] + 1):
        cy = -(i - 1) * A["segment_len_mm"] - A["segment_len_mm"] / 2.0
        place[f"arm_tube_{i}"] = ((0.0, cy, tz),
                                  f"【参数】arm.segment_length={A['segment_len_mm']} ⇒ 第{i}节中心")
        end_y = -(i - 1) * A["segment_len_mm"] - (A["segment_len_mm"] - 10.0)
        # ★ **导向滑轮/张紧轮在绳平面(rope_z)** ⇒ 腱鞘套管(∅5,沿 Y,Z=绳平面)真的从轮上绕过
        #   ⇒ 索路与轮轴同高(此前把轮放在臂管轴高 Z=40 ⇒ 索路与轮**错高 24 mm** ⇒ 索不碰轮)。
        place[f"arm_guide_{i}"] = ((0.0, end_y, rope_z),
                                   f"【文档】§3.3 每节末端 1 组导向滑轮支架(∅20 滑轮)· 轮轴高=绳平面 Z{rope_z}")
        place[f"arm_tensioner_{i}"] = ((0.0, end_y, rope_z),
                                       f"【文档】§3.3 每节末端 1 个张紧轮座(弹簧 k=50 N/m)· 轮轴高=绳平面 Z{rope_z}")
    for i in range(1, A["segments"]):
        place[f"arm_joint_{i}"] = ((0.0, -i * A["segment_len_mm"], tz),
                                   f"【文档】§3.1 Hooke 万向节 ×4,位于节间节点")
    # 助力/离合(背侧)
    top = tz + 12.5
    place["made-assist-plate"] = ((0.0, -250.0, top + 1.5), "【设计】助力安装板:臂背侧")
    place["made-motor-plate"] = ((0.0, -300.0, top + 1.5), "【设计】电机安装板:臂背侧")
    place["assist_motor_body"] = ((0.0, -300.0, top + 1.5 + 17.0), "【设计】助力电机:臂背侧、装于电机板")
    place["assist_spring_coil"] = ((0.0, -150.0, top + 20.0), "【设计】助力弹簧:臂背侧")
    place["clutch_housing"] = ((0.0, -450.0, top + 20.0), "【设计】超越离合轮壳:臂背侧")
    place["camera_wrist_body"] = ((0.0, -40.0, top + 15.5), "【设计】腕部相机:臂近端背侧")

    # ── CS-R 远端手(另一只手的等效表示)─────────────────────────────
    ox, oy, oz = R["origin_world_mm"]
    for f in FO:
        rx = R["root_x_mm"][f]
        ry = R["root_y_mm"][f]
        Lf = R["finger_len_mm"][f]
        place[f"remote_finger_{f}"] = ((ox + rx, oy + ry + Lf / 2.0, oz + 19.0),
                                       f"【文档】§6.2 指长 {Lf} mm ⇒ 自指根 O1 沿 +Y")
        place[f"remote_link_{f}"] = ((ox + rx, oy + (12.0 + ry) / 2.0, oz + 16.0),
                                     f"【设计】索→指根连杆:自卷筒 Y=12 连到指根 Y={ry}")
        place[f"remote_spool_{f}"] = ((ox + rx, oy + 12.0, oz + 16.0),
                                      f"【文档】§6.4 远端 ∅8 卷筒(每指 1 个)")
        place[f"remote_motor_{f}"] = ((ox + rx, oy - 13.5, oz + 19.5),
                                      f"【文档】§6.1 电机盒 92×46×34 装在掌板后缘")
        place[f"pad_{f}"] = ((ox + rx, oy + ry + Lf - 8.0, oz + 7.0),
                             f"【设计】指垫贴远端指尖腹侧(厚 6)")
    place["made-remote-palm-plate"] = ((ox + 20.0, oy + 41.0, oz + 5.0),
                                       "【文档】§6.1 远端掌板外廓 X -34..74 · Y -10..92")
    place["made-remote-backplate"] = ((ox + 20.0, oy + 41.0, oz + 11.5),
                                      "【设计】远端背板叠在掌板背侧(厚 3)")
    place["camera_palm_body"] = ((ox - 16.0, oy + 74.0, oz + 15.5),
                                 "【文档】§6.1 掌部相机座:掌板左上角")
    place["camera_body"] = ((ox + 60.0, oy + 74.0, oz + 15.5),
                            "【文档】§8 远端相机位:掌板右上角")
    place["object_block"] = ((ox + 22.0, oy + 165.0, oz + 40.0),
                             "【设计】抓握目标物:置于远端指尖前方(80×80×80)⇒ 用于判读指垫是否对位")

    # ── 写回 visual-map(offset = 位置真源)───────────────────────────
    missing = []
    kept_ref = []
    for p in vm["parts"]:
        pid = p["part_id"]
        # ★ **参照体件(人手 wearer_*)不在本脚本的排布范围内**:
        #   它们的位置由 tools/package/build_telehand_hand.py(按解剖参数)自己写回
        #   ⇒ ⇒ 本脚本**只排产品件**,遇到 role=="reference" 原样保留(不报错、不覆盖)。
        if p.get("role") == "reference":
            kept_ref.append(pid)
            continue
        if pid not in place:
            missing.append(pid)
            continue
        c, note = place[pid]
        g = geo.get(p["member_id"]) or (None, None, None)
        sz_z = float(g[2]) if g[2] else 0.0
        anchor = p.get("anchor", "center")
        # ★ **网格自身有局部中心**(真源派生的件:STL/DXF 的包围盒中心不在原点)
        #   ⇒ 渲染器把网格按「件中心」平移 ⇒ **件的世界包围盒中心 = 件中心 + 网格局部中心**
        #   ⇒ ⇒ 要让包围盒中心落在设计位 C ⇒ 件中心必须落在 **C − 局部中心**
        lc = local_center(pid)
        lcmm = [x * 1000.0 for x in lc]        # ★ 局部中心是**米**;设计位 c 是**毫米**
        off = [mm(c[i] - lcmm[i]) for i in range(3)]
        if anchor == "base":
            off[2] = mm(c[2] - lcmm[2]) - sz_z / 2.0
        p["offset"] = off
        p["worn_note"] = note
    if missing:
        print("  ✗ 布局表缺 %d 件: %s" % (len(missing), ", ".join(missing[:8])))
        return 1

    print("  ★ 已按穿戴态重排 %d 件产品件(另有 %d 件 role=reference 参照体原样保留)"
          % (len(vm["parts"]) - len(kept_ref), len(kept_ref)))
    if args.dry_run:
        for p in vm["parts"][:8]:
            print("    %-24s offset=%s" % (p["part_id"], [round(x * 1000) for x in p["offset"]]))
        return 0

    with open(os.path.join(base, "catalog", "visual-map.json"), "w", encoding="utf-8") as fh:
        json.dump(vm, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ⇒ 已写回 apps/telehand/catalog/visual-map.json")

    if args.report:
        out = os.path.join(ROOT, "artifacts", "audit", "telehand-worn")
        os.makedirs(out, exist_ok=True)
        rows = []
        for p in vm["parts"]:
            g = geo.get(p["member_id"]) or (None, None, None)
            rows.append({"part_id": p["part_id"], "member_id": p["member_id"],
                         "role": p.get("role"), "anchor": p.get("anchor", "center"),
                         "offset_mm": [round(x * 1000, 2) for x in p["offset"]],
                         "size_mm": [round(float(v) * 1000) for v in g[:3]] if g[0] else None,
                         "note": p.get("worn_note")})
        with open(os.path.join(out, "worn-layout.json"), "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-worn-layout-report/1.0",
                       "app": APP, "parts": rows}, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print("  ⇒ 报告 artifacts/audit/telehand-worn/worn-layout.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
