#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""declare_render_rig.py —— 渲染机位成员(camera,SP-43 体例)+ 逐成员运动量绑定(placement read/op)。

① camera 成员:照 apps/laser-engraver/space/le-engraver.json 的 camera 体例(虚拟机位=渲染装配
   夹具;参数值沿用该体例的工程估算,来源标注为机位声明,不是物理声明)⇒ **不进物理作用域**
   (无 vars 接线、无函数读写;D1 断言抓)。
② placement read/op 绑定(量名 = mech.dyn 写槽,逐名对齐,**不许新造**):
   * 车身平移:x_body ⇒ op="translate-x"(整车沿 X 平移;所有挂接成员逐件声明,
     平移沿父链自动传播 ⇒ 每件只需声明自己那一级);
   * 旋转件(轴名来自 design/parts.json 备注的『X 轴』登记):
       prop_01/shaft_prop_01/motor_01 ⇒ theta_A rotate-x(A=电机/桨轴)
       gt_mid_01/gt_mid_pin_01        ⇒ theta_B rotate-x(B=中间大齿轮轴)
       gt_out_01/gt_d_01/gt_d_pin 等 C 轴 ⇒ theta_C rotate-x
       crank_l_01/crank_r_01/gt_e_01/gt_bevel_drive_e_01 ⇒ theta_E rotate-x(E=曲柄/翼轴)
       wheel_l_01/wheel_r_01          ⇒ theta_W rotate-y(W=轮轴,∥Y)
     量名全部已在 judge_01.vars 声明(与 mech.dyn 写槽逐名对齐)⇒ 绑定读它,**不新造量名**。

用法:python3 apps/flap-plane/tools/declare_render_rig.py [--check]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)

ROT = {  # member_id ⇒ (量名, 旋转轴)——轴来自 design/parts.json 备注的轴线登记
    "prop_01": ("theta_A", "x"), "shaft_prop_01": ("theta_A", "x"), "motor_01": ("theta_A", "x"),
    "gt_mid_01": ("theta_B", "x"), "gt_mid_pin_01": ("theta_B", "x"),
    "gt_out_01": ("theta_C", "x"), "gt_d_01": ("theta_C", "x"),
    "crank_l_01": ("theta_E", "x"), "crank_r_01": ("theta_E", "x"),
    "gt_e_01": ("theta_E", "x"), "gt_bevel_drive_e_01": ("theta_E", "x"),
    "wheel_l_01": ("theta_W", "y"), "wheel_r_01": ("theta_W", "y"),
}


def main():
    check = "--check" in sys.argv
    path = os.path.join(APP, "models", "definition-c.json")
    doc = json.load(open(path, encoding="utf-8"))
    ids = {m["id"] for m in doc["members"]}
    src_bind = {"id": "design/joints.json 轴名登记 + mech.dyn 写槽(逐名对齐,不新造量名)",
                "version": "1.0"}
    # ★ 共享量(part_role/geom_shape/geom_size_*)的 source 必须与全 fleet **逐字相同**
    #   (kernel 按量名+mode 全局去重,不同成员 source 不同 ⇒ SOURCE_MISMATCH,实测 camera);
    #   camera 独有量(resolution/pixel/lens/work_distance)才用机位自己的 source。
    src_fleet = {"id": "flap_plane.scenario", "version": "1.0"}
    src_geom = {"id": "flap_plane.geometry_channel(真几何包围盒;逐件=assets/meshes/<part_id>.mesh.json)",
                "version": "1.0"}
    src_rig = {"id": "flap_plane.render_rig(虚拟机位;体例照 laser-engraver camera;非物理声明)",
               "version": "1.0"}

    # ① camera 成员(若无)
    cam_existing = next((m for m in doc["members"] if m["id"] == "camera"), None)
    if cam_existing is not None:
        doc["members"].remove(cam_existing)   # upsert(修 source 等)
    if True:
        doc["members"].append({
            "id": "camera",
            "pose": {"position": [0.38, -0.52, 0.10]},   # 机位:车前方斜侧、近地平视(渲染夹具;避免 up 视线平行)
            "env_accept": ["inertial"],
            "groups": ["render_rig"],
            # ★ fleet 约定:每个成员都要 own 内核自动量 weight_N/seat_shift(缺 ⇒ QUANTITY_NOT_OWNED)
            "vars": {"weight_N": {"dim": "N", "value": 0.0},
                     "seat_shift": {"dim": "m", "value": 0.0}},
            "attrs": {
                "part_role": {"dim": None, "value": "camera", "source": dict(src_fleet)},
                "resolution_x_px": {"dim": None, "value": 1600.0, "source": dict(src_rig)},
                "resolution_y_px": {"dim": None, "value": 1200.0, "source": dict(src_rig)},
                "pixel_size_um": {"dim": None, "value": 2.2, "source": dict(src_rig)},
                "lens_focal_len": {"dim": "m", "value": 0.012, "source": dict(src_rig)},
                "work_distance": {"dim": "m", "value": 0.45, "source": dict(src_rig)},
                "geom_shape": {"dim": None, "value": "box", "source": dict(src_geom)},
                "geom_size_x": {"dim": "m", "value": 0.04, "source": dict(src_geom)},
                "geom_size_y": {"dim": "m", "value": 0.03, "source": dict(src_geom)},
                "geom_size_z": {"dim": "m", "value": 0.02, "source": dict(src_geom)},
                "geom_note": {"dim": None,
                              "value": "虚拟机位(渲染装配夹具):本体 40×30×20mm 沿 laser 体例;"
                                       "不接任何物理函数 ⇒ 不进物理作用域(D1 断言抓)",
                              "source": dict(src_rig)},
            },
        })

    # ② placement read/op 绑定(全部 158 个非根成员:默认 translate-x x_body;旋转件按表)
    n_bind = 0
    for m in doc["members"]:
        mid = m["id"]
        a = m.get("attrs") or {}
        if "geometry.placement" not in a:
            continue  # 根(deck_01)与 camera 不绑
        if mid in ROT:
            qname, axis = ROT[mid]
            op = "rotate-%s" % axis
        else:
            qname, op = "x_body", "translate-x"
        a["geometry.placement.read"] = {"dim": None, "value": qname, "source": dict(src_bind)}
        a["geometry.placement.op"] = {"dim": None, "value": op, "source": dict(src_bind)}
        n_bind += 1

    new = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = open(path, encoding="utf-8").read()
        print("== declare_render_rig --check:%s(camera=%s,绑定=%d 件)"
              % ("一致" if old == new else "漂移(重跑生成器)",
                 "有" if "camera" in ids else "无", n_bind))
        return 0 if old == new else 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    # camera 的**声明盒网格**(geom_shape=box/geom_size 0.04×0.03×0.02 是它自己的 attrs 声明
    # ⇒ 网格=声明的盒,不是编造;类=render-rig,不参与对账体积)
    mesh_dir = os.path.join(APP, "assets", "meshes")
    os.makedirs(mesh_dir, exist_ok=True)
    hx, hy, hz = 0.02, 0.015, 0.01
    verts = [(-hx,-hy,-hz),(hx,-hy,-hz),(hx,hy,-hz),(-hx,hy,-hz),
             (-hx,-hy, hz),(hx,-hy, hz),(hx,hy, hz),(-hx,hy, hz)]
    tris = [[0,2,1],[0,3,2],[4,5,6],[4,6,7],[0,1,5],[0,5,4],[1,2,6],[1,6,5],
            [2,3,7],[2,7,6],[3,0,4],[3,4,7]]
    mesh = {"format":"simspace-mesh/1.0","id":"asset://mesh/camera",
            "coordinate_space":"part-local","unit":"m",
            "vertices":[list(v) for v in verts],
            "normals":[[0.0,0.0,-1.0]]*8,
            "triangles":tris,
            "provenance":{"author":"programmatic","created":"2026-12-28",
                          "generation":{"mode":"declared-box(geom_shape=box,geom_size=自身 attrs)",
                                        "note":"camera=渲染机位虚拟件;盒=其 attrs 声明,非厂商几何"}}}
    with open(os.path.join(mesh_dir, "camera.mesh.json"), "w", encoding="utf-8") as fh:
        json.dump(mesh, fh, ensure_ascii=False, indent=1)
    print("camera 成员就位;声明盒网格就位;read/op 绑定 %d 件(translate-x x_body / rotate-* theta)" % n_bind)
    return 0


if __name__ == "__main__":
    sys.exit(main())
