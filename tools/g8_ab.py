#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G8 的 13n 大实验**:多机位 × 多材质 **刺激对** + **盲化视图**。

★ **纪律(照 `docs/design/legibility-ruler-plan.md` §2.1 / §2.4)**:
  1. **同一场景、同一机位、同一帧**:机位由 `export_pose` 从机位表导出 ⇒ 每个变体只差一个旋钮;
  2. **只差一档旋钮**:每个变体相对基准**只改一个渲染旋钮**(改两个的归因就断了);
  3. **每对是"基准 vs 一个变体"**;
  4. ★ **防泄漏**(§2.4):评审者视图与主档**物理分开** · **每对掷硬币换位** ·
     **图按内容哈希改名** · **变体名/旋钮路径不许出现在图旁**。
  5. ★ **诚实标注**:本轮**没有真人** ⇒ 报告是"**模型分类器口径**",**不是人评口径**。

★ 产物:
    <out>/<camera>/work/<variant>/raw/frame_00000.rgb   刺激(渲染产物)
    <out>/master/pairs.json                             **主档**(谁是谁 · 旋钮 · 路径)
    <out>/master/blind_key.json                         **换位表**(主档侧 · 不进盲视图)
    <out>/blind/                                        **评审者视图**(只有哈希名与问项)

用法:
    python3 tools/g8_ab.py --out apps/benchmark/experiments/g8_ab
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ★ **变体表**:每个变体相对基准**只改一个渲染旋钮**。
#   基准 = **证据轨的缺省口径**(flat · 无环境贴图 · 无工艺表)—— 它是"真生产参数"。
VARIANTS = [
    {"name": "baseline", "note": "基准:证据轨的缺省口径(真生产参数)", "flags": []},
    {"name": "lambert", "note": "漫反射明暗 —— 形状与结构读得出", "flags": ["--shading", "lambert"]},
    {"name": "pbr", "note": "PBR —— 材质与工艺表生效", "flags": ["--shading", "pbr"]},
    {
        "name": "metal_paint",
        "note": "整场换成金属漆(材料变了)",
        "flags": ["--map", "apps/laser-engraver/catalog/visual-map-g8-metal.json"],
    },
]

CAMERAS = ["hero", "iso", "front", "detail_head"]

QUESTIONS = [
    {
        "kind": "preference",
        "question": "A 与 B,哪一个更想看?(与画面是否真实无关,纯偏好)",
        "options": ["A", "B", "一样"],
    },
    {
        "kind": "material_a",
        "question": "A 的主要表面看起来是什么材料?",
        "options": ["喷漆钢板", "阳极氧化铝", "铝型材", "裸钢", "不锈钢", "木", "塑料", "橡胶", "玻璃", "说不清"],
    },
    {
        "kind": "material_b",
        "question": "B 的主要表面看起来是什么材料?",
        "options": ["喷漆钢板", "阳极氧化铝", "铝型材", "裸钢", "不锈钢", "木", "塑料", "橡胶", "玻璃", "说不清"],
    },
    {
        "kind": "cleanliness_a",
        "question": "A 看起来是刚保养过还是用旧了?",
        "options": ["崭新", "保养过", "正常使用", "用旧了", "脏污", "说不清"],
    },
    {
        "kind": "cleanliness_b",
        "question": "B 看起来是刚保养过还是用旧了?",
        "options": ["崭新", "保养过", "正常使用", "用旧了", "脏污", "说不清"],
    },
    {
        "kind": "plausibility_a",
        "question": "A 像照片吗?",
        "options": ["像照片", "像渲染", "明显是CG", "说不清"],
    },
    {
        "kind": "plausibility_b",
        "question": "B 像照片吗?",
        "options": ["像照片", "像渲染", "明显是CG", "说不清"],
    },
]


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        digest.update(fh.read())
    return "sha256:" + digest.hexdigest()


def run(cmd, cwd=ROOT):
    print("  $ " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = result.stdout.decode("utf-8", "replace")
    if result.returncode != 0:
        print(text[-3000:], file=sys.stderr)
        raise SystemExit("❌ 命令失败(退出码 %d):%s" % (result.returncode, " ".join(cmd)))
    return text


def export_pose(camera, work):
    """从机位表导出该机位的交接面(姿态 + 相机)。"""
    pose_dir = os.path.join(work, "pose_%s" % camera)
    run([
        "kernel-rs/target/release/export_pose",
        "--space", "apps/laser-engraver/space/le-engraver.json",
        "--map", "apps/laser-engraver/catalog/visual-map.json",
        "--shots", "apps/laser-engraver/catalog/shots.json",
        "--shot", camera, "--steps", "2", "--out", pose_dir,
    ])
    return os.path.join(pose_dir, "pose", "frame_00001.json")


def render_variant(camera, pose, variant, out_dir, resolution):
    """渲一个变体(相对基准只差一个旋钮)。"""
    cmd = [
        "kernel-rs/target/release/cprime_raster",
        "--pose", pose,
        "--out", out_dir,
        "--map", "apps/laser-engraver/catalog/visual-map.json",
        "--resolution", resolution,
    ] + list(variant["flags"])
    run(cmd)
    return os.path.join(out_dir, "raw", "frame_00000.rgb")


def main():
    parser = argparse.ArgumentParser(description="G8 的 13n 刺激对 + 盲化视图")
    parser.add_argument("--out", default="apps/benchmark/experiments/g8_ab", help="实验目录")
    parser.add_argument("--resolution", default="320x240")
    parser.add_argument("--seed", type=int, default=20261126, help="换位种子(可复现)")
    args = parser.parse_args()

    out = args.out
    work = os.path.join(out, "work")
    os.makedirs(work, exist_ok=True)

    variants = []
    pairs = []
    for camera in CAMERAS:
        print("== 机位 %s" % camera)
        pose = export_pose(camera, work)
        frames = {}
        for variant in VARIANTS:
            target = os.path.join(out, camera, "work", variant["name"])
            frame = render_variant(camera, pose, variant, target, args.resolution)
            frames[variant["name"]] = frame
            print("  ✓ %s/%s" % (camera, variant["name"]))
        for variant in VARIANTS:
            variants.append({
                "name": "%s/%s" % (camera, variant["name"]),
                "note": variant["note"],
                "flags": variant["flags"],
                "image": frames[variant["name"]],
                "sha256": sha256_of(frames[variant["name"]]),
            })
        baseline = VARIANTS[0]["name"]
        for variant in VARIANTS[1:]:
            pairs.append({
                "a": {"variant": "%s/%s" % (camera, baseline), "path": frames[baseline]},
                "b": {"variant": "%s/%s" % (camera, variant["name"]), "path": frames[variant["name"]]},
                "factor": variant["name"],
                "note": variant["note"],
            })

    # ★ **退化检查**:基准与变体**必须**逐字节不同(否则这一对是空转的)。
    degenerate = []
    for pair in pairs:
        if sha256_of(pair["a"]["path"]) == sha256_of(pair["b"]["path"]):
            degenerate.append(pair["factor"])
    if degenerate:
        raise SystemExit(
            "❌ 这些刺激对是**退化的**(基准与变体逐字节相同):%s\n"
            "   ⇒ 变体表里有旋钮**没生效**(例如被预设档覆盖)⇒ 归因会断。" % degenerate)

    master_dir = os.path.join(out, "master")
    os.makedirs(master_dir, exist_ok=True)
    manifest = {
        "format": "simspace-ab-experiment/1.0",
        "name": "g8_ab_multicam_multimaterial",
        "scene": "laser-engraver · %d 机位 × %d 变体" % (len(CAMERAS), len(VARIANTS)),
        "created": "2026-11-26",
        "variants": variants,
        "pairs": pairs,
        "questions": QUESTIONS,
        "note": (
            "★ 基准 = 证据轨的**缺省口径**(真生产参数)· 每个变体**只改一个旋钮**。"
            "★ **本轮没有真人** ⇒ 评审侧是**模型分类器** ⇒ 结论只能支持"
            "『**模型分类器口径**的读解』,**不是**人评口径。"
            "★ 换位表在 `blind_key.json`(主档侧)· 评审者视图在 `../blind/`(只有哈希名)。"),
    }
    with open(os.path.join(master_dir, "pairs.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("✅ 主档:%d 个变体 · %d 对" % (len(variants), len(pairs)))

    # ★ 盲化视图(评审者只看得到这里)。
    run([
        sys.executable, "tools/make_ab_blind.py",
        "--experiment", master_dir,
        "--out", os.path.join(out, "blind"),
        "--seed", str(args.seed),
        "--resolution", args.resolution,
    ])
    print("✅ 13n 刺激对 + 盲化视图完成:%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
