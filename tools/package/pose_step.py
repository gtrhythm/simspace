#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**多姿态 STEP** —— 把「多姿态位姿表」逐份变成装配 STEP（动态 CAD 的落地形态）。

★ **链路**：Run 的帧 ⇒(mesh-export `--poses`) 位姿表 ⇒(本工具) **逐位姿的装配树 + STEP**。
  ★ 位姿表只改**装配树的位姿字段**（world_center_mm / accumulated_rot_deg / joint_axis），
    几何与树结构**一字不动** ⇒ 各姿态的 STEP 共享同一套几何 ⇒ 可逐帧对比、可做运动研究。

用法: python3 tools/package/pose_step.py --tree <csg-tree.json> --poses <位姿表目录>
                                    --assembly <assembly.step> --out <输出目录> [--limit N]
"""
import json
import os
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")


def main():
    args = sys.argv[1:]
    tree_path = args[args.index("--tree") + 1]
    poses_dir = args[args.index("--poses") + 1]
    assembly = args[args.index("--assembly") + 1]
    out_dir = args[args.index("--out") + 1]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 0
    os.makedirs(out_dir, exist_ok=True)
    base = json.load(open(tree_path, encoding="utf-8"))
    files = sorted(f for f in os.listdir(poses_dir) if f.startswith("pose_") and f.endswith(".json"))
    if limit:
        files = files[:limit]
    if not files:
        print("✗ 位姿表目录里没有 pose_*.json")
        return 1
    sys.path.insert(0, os.path.join(ROOT, "tools", "validate"))
    import step_assembly
    manifest = []
    for f in files:
        pose = json.load(open(os.path.join(poses_dir, f), encoding="utf-8"))
        rows = {r["member_id"]: r for r in pose.get("rows", [])}
        tree = json.loads(json.dumps(base))       # 深拷贝：几何与结构不动
        for m in tree.get("members", []):
            mid = m.get("member_id")
            pr = rows.get(mid)
            if not pr:
                continue
            pl = m.get("placement")
            if not isinstance(pl, dict):
                pl = {}
                m["placement"] = pl
            pl["world_center_mm"] = pr["world_center_mm"]
            pl["accumulated_rot_deg"] = pr["accumulated_rot_deg"]
            pl["joint_axis"] = pr.get("joint_axis", "z")
        k = pose.get("pose_index")
        tree_path_out = os.path.join(out_dir, "tree_%05d.json" % k)
        with open(tree_path_out, "w", encoding="utf-8") as fh:
            json.dump(tree, fh, ensure_ascii=False, indent=1)
        step_out = os.path.join(out_dir, "pose_%05d.step" % k)
        step_assembly.run(assembly, tree_path_out, step_out, quiet=True, flat=True)
        manifest.append({"pose_index": k, "step": pose.get("step"), "time_s": pose.get("time_s"),
                         "tree": os.path.basename(tree_path_out),
                         "step_file": os.path.basename(step_out),
                         "bytes": os.path.getsize(step_out) if os.path.exists(step_out) else 0})
        print("  ✓ pose %s (step %s) ⇒ %s" % (k, pose.get("step"), os.path.basename(step_out)))
    with open(os.path.join(out_dir, "motion-manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"format": "simspace-motion-set/1.0", "poses": manifest}, fh, ensure_ascii=False, indent=1)
    print("== 多姿态 STEP: %d 份 ⇒ %s" % (len(manifest), out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
