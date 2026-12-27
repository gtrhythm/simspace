#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_objects.py(flap-plane)—— 由 visual-map × 空间真源 × assets 生成 catalog/objects.json。

体例照 tools/package/build_objects.py(四台;ADR-0067 对象清单);门禁 = tools/validate/check_objects.py
六层重算(件集合/归属/位置/尺寸/资产哈希/网格格式)。

**内容哈希守卫**(照 build_assets.py 的做法):
  * manifest 逐条 geometry_sha256 = 磁盘字节现算;
  * `--check` 重算全套(位置 = 成员 pose + visual-map offset;尺寸 = 网格包围盒;哈希 = 磁盘)
    与在册 objects.json 对账 ⇒ 漂移即红(上游真源改了没重生成 ⇒ 红)。

**口径**:只生成 visual-map 里列出的件(19 件有真网格);46 件无网格件**不进对象清单**
(不造假几何;缺口在 assets/manifest.json gaps ⇒ README §7/§10)。

用法:python3 apps/flap-plane/tools/build_objects_flap.py [--check]
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 16), b""):
            h.update(b)
    return "sha256:" + h.hexdigest()


def build():
    vm = load(os.path.join(APP, "catalog", "visual-map.json"))
    space = load(os.path.join(APP, "space", "flap-plane.json"))
    pose = {m.get("id"): ((m.get("pose") or {}).get("position") or [0.0, 0.0, 0.0])
            for m in space.get("members", [])}
    objects = []
    for entry in vm["parts"]:
        pid = entry["part_id"]
        mesh_rel = entry.get("mesh") or ("assets/meshes/%s.mesh.json" % pid)
        mesh_path = os.path.join(APP, mesh_rel)
        if not os.path.exists(mesh_path):
            continue
        mesh = load(mesh_path)
        vs = mesh["vertices"]
        size = [round(max(v[i] for v in vs) - min(v[i] for v in vs), 9) for i in range(3)]
        off = entry.get("offset") or [0.0, 0.0, 0.0]
        mp = pose.get(entry["member_id"]) or [0.0, 0.0, 0.0]
        world = [mp[i] + off[i] for i in range(3)]
        objects.append({
            "object_id": pid,
            "part_id": pid,
            "member_id": entry["member_id"],
            "geometry": mesh_rel,
            "geometry_sha256": sha256_file(mesh_path),
            "size_m": size,
            "local_center_m": [0.0, 0.0, 0.0],
            "world_position_m": [round(x, 9) for x in world],
            "mesh_stats": {"vertices": len(vs), "triangles": len(mesh["triangles"])},
            "color": entry.get("color") or [0.6, 0.6, 0.6],
            "provenance": {
                "generated_by": "apps/flap-plane/tools/build_objects_flap.py(--check 守卫;勿手改)",
                "geometry": "assets/meshes/<part_id>.mesh.json(本 app 唯一形状真源;generator = tools/build_assets.py)",
                "member_pose": "space/flap-plane.json(软链 ⇒ models/definition-c.json)成员 pose",
                "offset": "catalog/visual-map.json parts[].offset(件 origin/1000;与成员 pose 同源 ⇒ 全 0)",
            },
        })
    return {
        "schema": "simspace-objects/1.0",
        "app": "flap-plane",
        "generated": "2026-12-27",
        "note": "对象清单(生成式):只含 visual-map 列出的 19 件(有真网格);46 件无网格件**不进清单**(不造假几何;缺口 = assets/manifest.json gaps + README §10)",
        "counts": {"objects": len(objects), "gap_parts": 65 - len(objects)},
        "objects": objects,
    }


def main():
    check = "--check" in sys.argv
    data = build()
    path = os.path.join(APP, "catalog", "objects.json")
    new = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        if old != new:
            print("[FAIL] objects.json 与现算不一致(真源/资产变了 ⇒ 重跑生成器)")
            return 1
        bad = 0
        for o in data["objects"]:
            p = os.path.join(APP, o["geometry"])
            if not os.path.exists(p) or sha256_file(p) != o["geometry_sha256"]:
                bad += 1
                print("[FAIL]", o["object_id"])
        print("== build_objects --check: %d 对象, %d 哈希漂移" % (len(data["objects"]), bad))
        return 1 if (bad or old != new) else 0
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    print("written objects.json: %d 对象" % len(data["objects"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
