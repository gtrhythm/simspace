#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**装配档 ⇄ 渲染通道 交叉核对** —— 「同一对象派生一切」的**多模态核对**。

★ **为什么需要(2026-12-23)**:用户诉求「所有渲染/CAD/动画**都是同一个模型映射到的结果**」
  ⇒ ⇒ 光有几何级对账不够 ⇒ ⇒ 要**同一个渲染器 · 同一台相机 · 同一套光照**渲两遍
  ⇒ ⇒ **差异里只剩几何** ⇒ ⇒ 这就是「外观一致」这个**廉价而严苛的代理指标**。

★ **核对方法**:
  A 渲染通道: `assets/meshes/<part_id>.mesh.json`(规范几何基准)⇒ 原 visual-map ⇒ 原机位
  B 装配档  : `assembly-from-objects.step` ⇒ **三角化回网格** ⇒ 同机位同光照渲
  ⇒ ⇒ 两张图逐像素比 ⇒ 报告:件集合差 · 位置差 · 三角形数差 · **像素差**

★ **诚实边界**:
  · 三角化有容差 ⇒ ⇒ 像素差**不会为 0** ⇒ ⇒ 本脚本**只报告、不判红**
    (判红门槛要按实测分布定 ⇒ 见输出)
  · B 侧的件名与 part_id 不同 ⇒ ⇒ 用**世界位置最近邻**匹配回零件
  · STEP 缝合会改边顶点 ⇒ ⇒ 三角面数与质心都会漂(实测 +3.1% / ~10 mm)

用法:
  python3 tools/validate/check_assembly_vs_render.py --app coffee-switch-actuator [--resolution 800x600]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
BIN = os.path.join(ROOT, "kernel-rs", "target", "release")
SPACE_FILE = {"telehand": "telehand.json", "coffee-switch-actuator": "cs-actuator.json",
              "lab-thermal": "lab-thermal.json", "laser-engraver": "le-engraver.json"}


def raster_to_png(rgb_path, manifest_path, out_png):
    from PIL import Image
    import numpy as np
    man = json.load(open(manifest_path, encoding="utf-8"))
    f = man["frames"][0]
    arr = np.frombuffer(open(rgb_path, "rb").read(), dtype=np.uint8).reshape(f["height"], f["width"], 3)
    Image.fromarray(arr).save(out_png)
    return arr


def render(space, map_path, shots, shot, assets, resolution, out_dir):
    work = os.path.join(out_dir, "w")
    r1 = subprocess.run([os.path.join(BIN, "export_pose"), "--space", space, "--map", map_path,
                         "--shots", shots, "--shot", shot, "--steps", "2", "--out", work],
                        capture_output=True, text=True)
    if r1.returncode != 0:
        raise RuntimeError("export_pose 失败:%s" % (r1.stderr or r1.stdout)[-200:])
    pose = os.path.join(work, "pose", "frame_00001.json")
    out = os.path.join(out_dir, "out")
    r2 = subprocess.run([os.path.join(BIN, "cprime_raster"), "--pose", pose, "--out", out,
                         "--space", space, "--map", map_path, "--geometry-assets", assets,
                         "--preset", "quality", "--resolution", resolution],
                        capture_output=True, text=True)
    raw = os.path.join(out, "raw", "frame_00000.rgb")
    if not os.path.exists(raw):
        raise RuntimeError("渲染器没产出:%s" % (r2.stderr or r2.stdout)[-200:])
    return raster_to_png(raw, os.path.join(out, "manifest.json"), os.path.join(out_dir, "frame.png"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--resolution", default="800x600")
    ap.add_argument("--shot", default="hero")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    base = os.path.join(ROOT, "apps", args.app)
    space = os.path.join(base, "space", SPACE_FILE[args.app])
    map_path = os.path.join(base, "catalog", "visual-map.json")
    shots = os.path.join(base, "catalog", "shots.json")
    objs_path = os.path.join(base, "catalog", "objects.json")
    asm_step = os.path.join(ROOT, "artifacts", args.app, "assembly-from-objects.step")
    for p in (space, map_path, shots, objs_path):
        if not os.path.exists(p):
            print("  [FAIL] 缺 %s" % p)
            return 1
    if not os.path.exists(asm_step):
        print("  [FAIL] 缺装配 STEP ⇒ 先跑 tools/validate/mesh_to_assembly_step.py --app %s" % args.app)
        return 1

    out_dir = args.out or os.path.join(ROOT, "artifacts", "audit", "assembly-vs-render", args.app)
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="simspace-xcheck.")
    try:
        # ---- B 侧:装配 STEP ⇒ 三角化 ⇒ 按世界位置最近邻匹配回零件 ----
        mesh_dir = os.path.join(tmp, "meshes")
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "validate", "step_to_mesh.py"),
                        "--step", asm_step, "--out", mesh_dir, "--deflection", "0.05"],
                       capture_output=True, text=True)
        pl = json.load(open(os.path.join(mesh_dir, "placements.json"), encoding="utf-8"))["solids"]
        objs = json.load(open(objs_path, encoding="utf-8"))["objects"]
        import math
        matched = []
        used = set()
        for name, info in sorted(pl.items()):
            c = info["world_center_m"]
            best = None
            for o in objs:
                if o["object_id"] in used:
                    continue
                d = math.dist(c, o["world_position_m"])
                if best is None or d < best[0]:
                    best = (d, o)
            if best:
                used.add(best[1]["object_id"])
                matched.append({"solid": name, "object_id": best[1]["object_id"],
                                "pos_diff_mm": round(best[0] * 1000, 3),
                                "triangles": info.get("triangles"),
                                "src_triangles": best[1]["mesh_stats"]["triangles"]})
        # ---- 造 B 侧几何资产目录(文件名 = part_id ⇒ 原 map 直接用)----
        assets = os.path.join(tmp, "assets")
        os.makedirs(assets)
        for name, info in pl.items():
            oid = next((m["object_id"] for m in matched if m["solid"] == name), None)
            if not oid:
                continue
            src = os.path.join(mesh_dir, "%s.mesh.json" % name)
            dst = os.path.join(assets, "%s.mesh.json" % oid)
            if os.path.exists(src):
                shutil.copy(src, dst)
        # ---- 两张图 ----
        img_a = render(space, map_path, shots, args.shot,
                       os.path.join(base, "assets", "meshes"), args.resolution,
                       os.path.join(out_dir, "A_render_channel"))
        img_b = render(space, map_path, shots, args.shot, assets, args.resolution,
                       os.path.join(out_dir, "B_assembly_step"))
        import numpy as np
        diff = np.abs(img_a.astype(int) - img_b.astype(int))
        mad = float(diff.mean())
        bad = int((diff.max(axis=2) > 24).sum())
        tot = img_a.shape[0] * img_a.shape[1]
        # 报告
        rep = {"schema": "simspace-assembly-vs-render/1.0", "app": args.app,
               "shot": args.shot, "resolution": args.resolution,
               "objects_declared": len(objs), "solids_in_step": len(pl),
               "matched": matched,
               "pixel": {"mean_abs_diff": round(mad, 3),
                         "pixels_over_24": bad, "total_pixels": tot,
                         "ratio_over_24": round(bad / tot, 5)},
               "note": "★ 只报告不判红(三角化容差 ⇒ 像素差不会为 0;判红门槛须按分布定)"}
        with open(os.path.join(out_dir, "xcheck.json"), "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("== 装配档 ⇄ 渲染通道 交叉核对(%s)==" % args.app)
        print("  声明零件 %d · STEP 里 solid %d · 已匹配 %d"
              % (len(objs), len(pl), len(matched)))
        pos = [m["pos_diff_mm"] for m in matched]
        if pos:
            print("  位置差:中位 %.2f mm · 最大 %.2f mm" % (sorted(pos)[len(pos) // 2], max(pos)))
        tri = [(m["triangles"], m["src_triangles"]) for m in matched if m["triangles"]]
        if tri:
            rel = sum((t - s) / s for t, s in tri) / len(tri)
            print("  三角面:装配侧比原网格平均 %+.1f%%(缝合改边顶点 ⇒ 往返不闭合)" % (rel * 100))
        print("  像素:平均差 %.2f · 差>24 的像素 %d / %d(%.3f%%)"
              % (mad, bad, tot, 100.0 * bad / tot))
        print("  ⇒ 图:A %s / B %s" % (os.path.join(out_dir, "A_render_channel", "frame.png"),
                                       os.path.join(out_dir, "B_assembly_step", "frame.png")))
        print("  ⇒ 报告 %s" % os.path.join(out_dir, "xcheck.json"))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
