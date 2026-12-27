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
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import json
import shutil
import subprocess
import tempfile

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
BIN = os.path.join(ROOT, "kernel-rs", "target", "release")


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
    ap.add_argument("--gate", action="store_true",
                    help="与基线比 ⇒ 漂了判红(阈值 = max(绝对阈值, 基线×倍数))")
    ap.add_argument("--write-baseline", action="store_true", help="把本次实测写成基线")
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--step", default=None,
                    help="★ 要核对的装配 STEP(默认 = 对象层装配档 assembly-from-objects.step);"
                         "传 assembly-exact.step ⇒ 就是**精确档(第二模型)**的同机位核对")
    ap.add_argument("--tolerance", type=float, default=1.6, help="相对基线的容差倍数")
    ap.add_argument("--note", default=None, help="★ 基线备注(写进基线文件 · 避免日后误读)")
    args = ap.parse_args()

    base = os.path.join(ROOT, "apps", args.app)
    space, _st = space_file_for(ROOT, args.app)
    if space is None:
        raise SystemExit("没有 %s 的空间定义文件(清单 space_file 段未登记 / 磁盘上没有)" % args.app)
    map_path = os.path.join(base, "catalog", "visual-map.json")
    shots = os.path.join(base, "catalog", "shots.json")
    objs_path = os.path.join(base, "catalog", "objects.json")
    asm_step = args.step or os.path.join(ROOT, "artifacts", args.app, "assembly-from-objects.step")
    _note = args.note or ("★ 首次实测的基线(装配档⇄渲染通道)· 漂移检测用"
                          + ("  ⇒ ★★ **这是【精确档 / 第二模型】的基线** ⇒ 数值大是**已知差距**"
                             " ⇒ 门禁只核『不恶化』⇒ 差距本身见 ADR-0068"
                             if "exact" in os.path.basename(asm_step) else ""))
    asm_step = asm_step if os.path.isabs(asm_step) else os.path.join(ROOT, asm_step)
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
        # ★ **对照图(A | B | |A−B|)** —— 多模态逐产物核对的**可复现证据**
        #   (纪律:「我看过了」不算 ⇒ 必须有别人也能跑出来的图)
        try:
            from PIL import Image
            ia = Image.fromarray(img_a.astype("uint8")).convert("RGB")
            ib = Image.fromarray(img_b.astype("uint8")).convert("RGB")
            idf = Image.fromarray(np.clip(diff * 3, 0, 255).astype("uint8")).convert("RGB")
            w, h = ia.size
            cmp_img = Image.new("RGB", (w * 3, h), (255, 255, 255))
            cmp_img.paste(ia, (0, 0)); cmp_img.paste(ib, (w, 0)); cmp_img.paste(idf, (w * 2, 0))
            cmp_path = os.path.join(out_dir, "compare_AB.png")
            cmp_img.save(cmp_path)
            print("  ⇒ 对照图(A|B|差异) %s" % cmp_path)
        except Exception as e:
            print("  ⇒ 对照图生成失败(不判红):%s" % e)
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

        # ---- 基线 / 漂移检测 ----
        bl_path = args.baseline or os.path.join(ROOT, "apps", args.app, "catalog",
                                                "assembly-xcheck-baseline.json")
        metrics = {
            "position_median_mm": round(sorted(pos)[len(pos) // 2], 3) if pos else 0.0,
            "position_max_mm": round(max(pos), 3) if pos else 0.0,
            "triangle_rel": round(rel, 5) if tri else 0.0,
            "pixel_ratio_over_24": rep["pixel"]["ratio_over_24"],
            "pixel_mean_abs_diff": rep["pixel"]["mean_abs_diff"],
            "solids_matched": len(matched),
            "solids_in_step": len(pl),
        }
        if args.write_baseline:
            base = {"schema": "simspace-xcheck-baseline/1.0", "app": args.app,
                    "shot": args.shot, "resolution": args.resolution,
                    "note": _note,
                    "metrics": metrics}
            with open(bl_path, "w", encoding="utf-8") as fh:
                json.dump(base, fh, ensure_ascii=False, indent=1, sort_keys=True)
                fh.write("\n")
            print("  ✓ 基线已写:%s" % os.path.relpath(bl_path, ROOT))
            return 0
        if args.gate:
            if not os.path.exists(bl_path):
                print("  [FAIL] 缺基线 ⇒ 先跑 --write-baseline")
                return 1
            bl = json.load(open(bl_path, encoding="utf-8")).get("metrics") or {}
            # ★ 阈值 = max(绝对下限, 基线 × 倍数)⇒ 既不假红(基线说了算)也不放过漂移
            lim = {
                "position_median_mm": max(2.0, bl.get("position_median_mm", 0) * args.tolerance),
                "position_max_mm": max(25.0, bl.get("position_max_mm", 0) * args.tolerance),
                "triangle_rel": max(0.03, bl.get("triangle_rel", 0) * args.tolerance),
                "pixel_ratio_over_24": max(0.08, bl.get("pixel_ratio_over_24", 0) * args.tolerance),
                "pixel_mean_abs_diff": max(14.0, bl.get("pixel_mean_abs_diff", 0) * args.tolerance),
            }
            bad = []
            for k, v in metrics.items():
                if k in lim and v > lim[k]:
                    bad.append("%s = %.4f > 阈值 %.4f" % (k, v, lim[k]))
            if metrics["solids_matched"] != metrics["solids_in_step"]:
                bad.append("匹配 %d / %d ⇒ 件集合不一致"
                           % (metrics["solids_matched"], metrics["solids_in_step"]))
            if bad:
                print("  ✗ 交叉核对漂移(装配档 ⇄ 渲染通道):")
                for b in bad:
                    print("      - %s" % b)
                return 1
            print("  ✓ 交叉核对在容差内(阈值取 max(绝对下限, 基线×%.1f))" % args.tolerance)
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
