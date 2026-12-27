#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_catalog.py —— rc-plane 目录生成器(E1 骨架)。

从 15 条完整请求(models-ext/)提取成员/分组清单,生成 catalog/ 的
part_members / objects / selected_variant / variant_usage;其余文件
(parts-made / parts-mechanics / visual-map / fidelity / information-budget /
motion-expectations)为**手写骨架**(数值真源 E2 迁入,本工具不编数)。

用法:python3 apps/rc-plane/tools/build_catalog.py [--check]
  --check:重生成后与仓内文件 diff ⇒ 不一致 ⇒ 退出 1(守卫:不许手改生成产物)
"""
import json, os, sys, glob

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SRC = os.environ.get("RC_PLANE_SRC", "/simspace-root/projects/simspace-apps/rc-plane")
DAY = "2026-12-28"
GEN = "apps/rc-plane/tools/build_catalog.py(生成产物,勿手改;--check 守卫)"

def emit_space():
    """space/rc-plane.json:rc-plane 的定义**内联在 15 条完整请求里**(无单一定义文件可软链)
    ⇒ 本生成器从 balance 请求的 definition 抽 members(拓扑真源)落盘;重跑即对账。"""
    req = sorted(glob.glob(os.path.join(SRC, "models-ext", "*.request.json")))[0]
    d = json.load(open(req, encoding="utf-8"))["definition"]
    sp = {"schema": "rc-plane-space/1.0", "app": "rc-plane", "generated": DAY, "generator": GEN,
          "source": "models-ext/rc-plane-balance.request.json#definition(源树真源;非软链:定义内联无单文件,理由已登记)",
          "members": [{"id": m["id"], "pose": m.get("pose")} for m in d["members"]]}
    path = os.path.join(APP, "space", "rc-plane.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(sp, ensure_ascii=False, indent=1) + "\n"
    old = open(path).read() if os.path.exists(path) else ""
    if old != text:
        with open(path, "w") as f:
            f.write(text)
        return False
    return True


def main(check=False):
    reqs = sorted(glob.glob(os.path.join(SRC, "models-ext", "*.request.json")))
    d = json.load(open(reqs[0], encoding="utf-8"))["definition"]
    members = [m["id"] for m in d["members"]]
    groups = {}
    for m in d["members"]:
        for g in m.get("groups", []):
            groups.setdefault(g, []).append(m["id"])
    import hashlib
    mesh_dir = os.path.join(APP, "assets", "meshes")
    objects_entries = []
    vm_parts = []
    for m in members:
        mid = {"prop_01": "prop_01", "wing_l_01": "wing_l", "wing_r_01": "wing_r",
               "elev_l_01": "elev_l", "elev_r_01": "elev_r", "rud_01": "rud_01"}.get(m)
        mp = os.path.join(mesh_dir, (mid or m) + ".mesh.json") if mid else None
        if not (mid and mp and os.path.exists(mp)):
            continue  # ★ 无 1:1 板件网格 ⇒ 不进对象清单(对象层只对账真几何件;复合件/外购/判定台见 fidelity)
        mesh = json.load(open(mp, encoding="utf-8"))
        vs = mesh["vertices"]
        size = [max(v[0] for v in vs) - min(v[0] for v in vs),
                max(v[1] for v in vs) - min(v[1] for v in vs),
                max(v[2] for v in vs) - min(v[2] for v in vs)]
        objects_entries.append({
            "object_id": m, "member_id": m, "part_ref": mid, "geometry": "assets/meshes/%s.mesh.json" % mid,
            "geometry_sha256": "sha256:" + hashlib.sha256(open(mp, "rb").read()).hexdigest(),
            "size_m": [round(x, 9) for x in size],
            "world_position_m": None,  # 由 world_position 重算段回填
            "offset": [0.0, 0.0, 0.0], "anchor": "base",
            "note": "真几何包围盒(2.5D 拉伸;轮廓真源 design/parts.json)",
        })
        vm_parts.append({"part_id": m, "part_ref": mid, "member_id": m,
                          "offset": [0.0, 0.0, 0.0], "anchor": "base",
                          "note": "1:1 板件(真源 design/parts.json;sign/origin 由成员 pose 承载)"})
    files = {
        "part_members.json": {
            "schema": "rc-plane-part-members/1.0", "generated": DAY, "generator": GEN,
            "members": [{"id": m, "groups": groups.get(m, [])} for m in members]},
        "objects.json": {
            "schema": "rc-plane-objects/1.0", "generated": DAY, "generator": GEN,
            "note": "E2:6 个 1:1 板件成员带真几何(2.5D);复合件 fuse_01/外购件/判定台如实 geometry=null(见 fidelity)",
            "objects": objects_entries},
        "visual-map.json": {
            "schema": "rc-plane-visual-map/1.0", "generated": DAY, "generator": GEN,
            "note": "E2:仅 6 个 1:1 板件成员有几何;其余如实不登记(fidelity known_boundaries DYNAMIC-CAD)",
            "parts": vm_parts},
        "selected_variant.json": {
            "schema": "rc-plane-selected-variant/1.0", "generated": DAY, "generator": GEN,
            "selected": "baseline",
            "variants": [{"id": "baseline", "definition": "models/definition-c.json(源树引用)", "requests": len(reqs)}]},
        "variant_usage.json": {
            "schema": "rc-plane-variant-usage/1.0", "generated": DAY, "generator": GEN,
            "usage": [{"variant": "baseline", "requests": len(reqs), "negative_controls": 0}]},
    }
    out_dir = os.path.join(APP, "catalog")
    files["objects.json"]["objects"] = objects_entries
    files["visual-map.json"]["parts"] = vm_parts
    changed = []
    # world_position_m 回填:pose.position + offset(+size_z/2,anchor=base)
    poses = {}
    req = sorted(glob.glob(os.path.join(SRC, "models-ext", "*.request.json")))[0]
    for m in json.load(open(req, encoding="utf-8"))["definition"]["members"]:
        poses[m["id"]] = ((m.get("pose") or {}).get("position") or [0.0, 0.0, 0.0])
    for o in objects_entries:
        if o.get("geometry") and o.get("size_m"):
            p3 = poses.get(o["member_id"], [0.0, 0.0, 0.0])
            o["world_position_m"] = [round(p3[i] + o["offset"][i] + (o["size_m"][2] / 2.0 if i == 2 else 0.0), 9)
                                      for i in range(3)]
    for name, obj in files.items():
        path = os.path.join(out_dir, name)
        text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        if check:
            old = open(path).read() if os.path.exists(path) else ""
            if old != text:
                changed.append(name)
        else:
            with open(path, "w") as f:
                f.write(text)
    if check and changed:
        print("✗ 生成产物与仓内不一致(有人手改?):", changed)
        return 1
    sp_new = emit_space()
    tail = "一致(space %s)" % ("未变" if not sp_new else "新建/更新") if check else "已生成(space %s)" % ("更新" if sp_new else "未变")
    print("✓ 目录生成器:派生文件" + tail)
    return 0

if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
