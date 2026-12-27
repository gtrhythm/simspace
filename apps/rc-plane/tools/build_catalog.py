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

def main(check=False):
    reqs = sorted(glob.glob(os.path.join(SRC, "models-ext", "*.request.json")))
    d = json.load(open(reqs[0], encoding="utf-8"))["definition"]
    members = [m["id"] for m in d["members"]]
    groups = {}
    for m in d["members"]:
        for g in m.get("groups", []):
            groups.setdefault(g, []).append(m["id"])
    files = {
        "part_members.json": {
            "schema": "rc-plane-part-members/1.0", "generated": DAY, "generator": GEN,
            "members": [{"id": m, "groups": groups.get(m, [])} for m in members]},
        "objects.json": {
            "schema": "rc-plane-objects/1.0", "generated": DAY, "generator": GEN,
            "note": "E1 无网格 ⇒ 几何 null(如实;见 fidelity)",
            "objects": [{"id": m, "geometry": None} for m in members]},
        "selected_variant.json": {
            "schema": "rc-plane-selected-variant/1.0", "generated": DAY, "generator": GEN,
            "selected": "baseline",
            "variants": [{"id": "baseline", "definition": "models/definition-c.json(源树引用)", "requests": len(reqs)}]},
        "variant_usage.json": {
            "schema": "rc-plane-variant-usage/1.0", "generated": DAY, "generator": GEN,
            "usage": [{"variant": "baseline", "requests": len(reqs), "negative_controls": 0}]},
    }
    out_dir = os.path.join(APP, "catalog")
    changed = []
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
    print("✓ 目录生成器:4 个派生文件一致" if check else "✓ 已生成 4 个派生文件")
    return 0

if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
