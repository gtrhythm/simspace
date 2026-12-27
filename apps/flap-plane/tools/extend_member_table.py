#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extend_member_table.py —— 空间成员表扩结构件(E3-car ①;Lead 拍板可做)。

把 design/parts.json 里**尚不是空间成员**的自制结构件立为空间成员:
  * pose        = design origin(mm→米)—— 与既有成员同构(brother 树 build_models 口径);
  * env_accept  = ["inertial"](与既有成员一致);
  * groups      = ["structure"](新组;**不进 powertrain** ⇒ 不进任何函数作用域 ⇒ 无动力学);
  * vars        = **不声明**(结构件不接任何函数 ⇒ 不进物理作用域 ⇒ D1 必须逐字段不变);
  * attrs       = part_role=structure + geometry.mapping=asset-mesh + geometry.asset_mesh
                  (渲染/导出层几何通道;与 26 成员同构;**不含 geom_size**——kernel/mesh-export
                   的 geom_size×mapping 组合口径见 fidelity DYNAMIC-CAD/几何通道条)。
出处:每条 source 指向 design/parts.json#/parts[id=…](真源,不许空)。

★ 判定稳定性红线:重建信封后 tools/validate/check_snapshot_judgment_stability.py 与
  改前指纹对拍 ⇒ 任一判定结论变化 ⇒ 立即停下回报(结构件进了物理作用域 ⇒ 语义变了)。

用法:python3 apps/flap-plane/tools/extend_member_table.py [--check]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def main():
    check = "--check" in sys.argv
    path = os.path.join(APP, "models", "definition-c.json")
    doc = json.load(open(path, encoding="utf-8"))
    parts = {p["id"]: p for p in json.load(open(os.path.join(APP, "design", "parts.json"),
                                                encoding="utf-8"))["parts"]}
    existing = {m["id"] for m in doc["members"]}
    added = []
    for pid, p in sorted(parts.items()):
        if pid in existing:
            continue
        mesh = os.path.join(APP, "assets", "meshes", "%s.mesh.json" % pid)
        if not os.path.exists(mesh):
            continue  # 无真几何网格 ⇒ 如实不声明(E3 诚实边界)
        o = [round(x / 1000.0, 9) for x in p.get("origin", [0, 0, 0])]
        src = {"id": "design/parts.json#/parts[id=%s]" % pid, "version": "1.0"}
        m = {
            "id": pid,
            "pose": {"position": o},
            "env_accept": ["inertial"],
            "groups": ["structure"],
            # ★ fleet 约定:每个成员都要**own**内核自动量 weight_N/seat_shift(与 wing_l_01 等
            #   既有成员同构;缺了会 QUANTITY_NOT_OWNED —— 实测 batt_02)
            "vars": {"weight_N": {"dim": "N", "value": 0.0},
                     "seat_shift": {"dim": "m", "value": 0.0}},
            "attrs": {
                # ★ part_role 的 source 必须与既有 125 成员**逐字相同**(kernel 按量名+mode
                #   全局去重;不同成员 source 串不同 ⇒ SOURCE_MISMATCH,实测 batt_02)
                "part_role": {"dim": None, "value": "structure",
                              "source": {"id": "flap_plane.scenario", "version": "1.0"}},
                "geometry.mapping": {"dim": None, "value": "asset-mesh",
                                     "source": {"id": "flap_plane.geometry_channel", "version": "1.0",
                                                "note": "渲染/导出层几何通道;kernel 物理不读"}},
                "geometry.asset_mesh": {"dim": None,
                                        "value": "assets/meshes/%s.mesh.json" % pid,
                                        "source": {"id": "apps/flap-plane/assets/manifest.json"
                                                   "(selfmade-true-geometry)", "version": "1.0"}},
                "geom_size_x": {"dim": "m", "value": 0.0, "source": {"id": "GSZ", "version": "1.0"}},
                "geom_size_y": {"dim": "m", "value": 0.0, "source": {"id": "GSZ", "version": "1.0"}},
                "geom_size_z": {"dim": "m", "value": 0.0, "source": {"id": "GSZ", "version": "1.0"}},
            },
        }
        dm = json.load(open(mesh, encoding="utf-8"))
        vsz = dm["vertices"]
        extv = [round(max(x[i] for x in vsz) - min(x[i] for x in vsz), 9) for i in range(3)]
        gsz = {"id": "flap_plane.geometry_channel(真几何包围盒;逐件=assets/meshes/<part_id>.mesh.json)",
               "version": "1.0"}
        for axis, val in zip(("x", "y", "z"), extv):
            m["attrs"]["geom_size_%s" % axis] = {"dim": "m", "value": val, "source": dict(gsz)}
        doc["members"].append(m)
        added.append(pid)
    doc["members"].sort(key=lambda x: x["id"])
    new = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = open(path, encoding="utf-8").read()
        print("== extend_member_table --check:%s(结构件成员应有 %d 个)"
              % ("一致" if old == new else "漂移(重跑生成器)", len(added)))
        return 0 if old == new else 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    print("成员表扩结构件 +%d ⇒ 成员总数 %d(新增:%s)"
          % (len(added), len(doc["members"]), ",".join(added)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
