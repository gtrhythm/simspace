#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G8 对拍流水线**(可复现 · 三段:我们这一侧 → 参考那一侧 → 对拍)。

★ **为什么要有这个脚本**:上一轮的产物是"手工敲命令跑出来的"⇒ 命令没进仓库 ⇒
  数字没法复现。本脚本把**三条命令 + 一份参数表**落成一份可执行的口径 ⇒
  任何人按同一份参数重跑 ⇒ **逐字节相同的帧 + 相同的报告**。

★ **两边的口径(硬编码在下面,改这里就等于改口径 ⇒ 必须同步改记档)**:

| 项 | 我们这一侧 | 参考那一侧(mitsuba) | 为什么这么定 |
|---|---|---|---|
| 几何 | 场景文件里的盒/网格(逐点相同) | 同一份三角面(转 PLY) | 等价性由**构造**保证 |
| 材质 | 材质 DSL(`--material-dsl`) | 同一份 DSL → Mitsuba 的 BSDF | 同一份参数 |
| 基色 | **sRGB 解码成线性**(`--color-management srgb`) | 同一份 sRGB 值 → 解码后给 Mitsuba | ★ 不对齐这条 ⇒ 红墙会变成另一种颜色 |
| 光 | 辐照度 = 强度(1.0)· 方向 = **出处里的 `light_dir`** | 同一份方向/辐照度(`--light-dir` / `--light-irradiance`) | ★ 我们这一侧**不消费**场景声明的光向 ⇒ 传**实际用的**那份 |
| 环境项 | **无**(`--ambient 0`) | 无 | 参考渲染器没有环境项 |
| 阴影 | 阴影图(2048² · 正交) | 路径追踪的精确阴影 | 近似(记进等价性表) |
| 曝光 | `--exposure 4.0`(线性域整体倍率) | 对拍时给参考侧乘同一个 4.0 | 同一个标量、同一个位置 |
| 显示变换 | 对拍时两边都过 **同一段** ACES + sRGB | 同左 | 显示变换不是差异来源 |
| 采样 | SSAA 2×2 + PT 128 spp | 256 spp(box 滤波) | 近似(参考侧抗锯齿更干净) |

用法:
    # 三段一起跑(参考那一侧需要装了 mitsuba 的 venv)
    python3 tools/g8_bench.py --scene cornell_box \
        --ref-python /tmp/g8-mitsuba-venv/bin/python

    # 只跑我们这一侧(不需要第三方)
    python3 tools/g8_bench.py --scene cornell_box --stage ours
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ★ **我们这一侧的固定口径**(改这里 = 改口径 ⇒ 必须同步改 `docs/design/` 与记档)。
OURS_FLAGS = [
    "--ambient", "0.0",          # ★ 参考渲染器没有环境项 ⇒ 这一侧也关掉(否则凭空多一份光)
    "--shading", "pbr",
    "--frame-format", "exr",     # ★ 线性 HDR 帧体(不做 sRGB 编码)⇒ 对拍在数值层做
    "--exposure", "4.0",         # ★ 与参考那一侧同一个标量(见等价性表「曝光」那一行)
    "--color-management", "srgb",  # ★ 基色按 sRGB 解码 ⇒ 与参考那一侧同一口径
    "--shadow", "on",            # ★ 参考渲染器永远有阴影 ⇒ 这一侧也开
    "--shadow-weights", "fixed",  # ★ G8.5:修正光深度图的重心坐标口径(缺省 legacy 会把阴影渲错)
    "--pt-samples", "128",
    "--pt-bounces", "4",
    "--ssaa", "2",
    "--state", "1",
    "--state-every", "1",
    "--resolution", "320x240",
]

OURS_EXPOSURE = 4.0
REF_SPP = 256
REF_MAX_DEPTH = 6

# ★ **每个场景的定级**(纪律:结论必须分级 ⇒ 级别是**场景的属性**,不是默认)。
#   · `L2` = 真·跨实现(参考渲染器的实际输出)⇒ 只支持"与该参考实现在这个场景/这个指标上接近";
#   · `L1` = 解析/物理量 ⇒ 只支持"物理自洽"(**透射机制不同 ⇒ 不能说"接近"**)。
SCENE_LEVEL = {
    "cornell_box": "L2",
    "car_paint_sphere": "L2",
    # ★ 水晶球:我们这一侧是**屏幕空间折射近似**;参考那一侧是**真折射**⇒
    #   机制不同 ⇒ 数字上的接近也**不能**说成"接近"⇒ 只报 L1(物理自洽)。
    "crystal_sphere": "L1",
}

SCENE_NOTE = {
    "cornell_box": (
        "★ 对拍口径:两边都过同一段显示变换(曝光 4.0 → ACES(白点归一) → sRGB 编码);"
        "线性域指标在**曝光后**的线性辐亮度上算。"
        "★ 阴影:我们这一侧用**修正后的重心坐标口径**(`--shadow-weights fixed`);"
        "缺省口径(legacy)有一个已记录的重心坐标缺陷 ⇒ 阴影几何大面积错乱 ⇒ 记入总账缺口。"),
    "car_paint_sphere": (
        "★ 对拍口径:两边都过同一段显示变换(曝光 4.0 → ACES(白点归一) → sRGB 编码);"
        "线性域指标在**曝光后**的线性辐亮度上算。"
        "★ 车漆(清漆)场景:用来查清漆镜面瓣的形状与强度 ⇒ 差距集中在高光区。"),
    "crystal_sphere": (
        "★ 对拍口径:两边都过同一段显示变换(曝光 4.0 → ACES(白点归一) → sRGB 编码)。"
        "★★ **本场景不支持 L2**:我们这一侧的透射是**屏幕空间近似**(G4),"
        "参考那一侧是**真折射**(roughdielectric)⇒ 机制不同 ⇒ 数字上的接近也**不能**说成接近。"
        "★ 参考那一侧的单像素 HDR 高光尖峰(峰值 3.2e2)会淹没线性域 RMSE ⇒ 同时报**抗尖峰**的 RMSE。"),
}


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def run(cmd, cwd=ROOT):
    """跑一条命令;失败就把输出打出来再退。"""
    print("  $ " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = result.stdout.decode("utf-8", "replace")
    if result.returncode != 0:
        print(text[-4000:], file=sys.stderr)
        raise SystemExit("❌ 命令失败(退出码 %d):%s" % (result.returncode, " ".join(cmd)))
    return text


def scene_paths(scene):
    scene_dir = os.path.join("apps", "benchmark", "scenes", scene)
    return {
        "dir": scene_dir,
        "space": os.path.join(scene_dir, "space.json"),
        "map": os.path.join(scene_dir, "visual-map.json"),
        "shots": os.path.join(scene_dir, "shots.json"),
        "materials": os.path.join(scene_dir, "materials"),
    }


def shot_camera(paths):
    """机位表里的第一组机位(相机外参)。"""
    shots = load_json(paths["shots"])
    name = list(shots["shots"].keys())[0]
    camera = shots["shots"][name]["camera"]
    return camera["eye"], camera["target"], camera["up"]


def stage_ours(paths, out_dir):
    """我们这一侧:渲一帧线性 HDR(EXR)+ 掩码。"""
    eye, target, up = shot_camera(paths)
    binary = os.path.join("kernel-rs", "target", "release", "cprime_raster")
    if not os.path.isfile(os.path.join(ROOT, binary)):
        raise SystemExit("❌ 没有 %s ⇒ 先 cargo build --release" % binary)
    cmd = [
        binary,
        "--space", paths["space"],
        "--map", paths["map"],
        "--eye", ",".join(str(v) for v in eye),
        "--target", ",".join(str(v) for v in target),
        "--up", ",".join(str(v) for v in up),
        "--material-dsl", paths["materials"],
        "--geometry-assets", os.path.join("apps", "benchmark", "assets", "meshes"),
        "--out", out_dir,
    ] + OURS_FLAGS
    run(cmd)
    manifest = load_json(os.path.join(ROOT, out_dir, "manifest.json"))
    return manifest


def stage_ref(paths, out_dir, ref_python, ours_manifest, spp=REF_SPP):
    """参考那一侧:mitsuba 渲同一份场景(光向/辐照度取**我们这一侧实际用的**)。"""
    if not os.path.isfile(ref_python):
        raise SystemExit(
            "❌ 没有参考渲染器的 Python(%s)⇒ 参考那一侧是**观测侧**的活儿"
            "(装法见 `docs/design/goal-ledger.md` §3.29)" % ref_python)
    effective_dir = ours_manifest["provenance"].get("light_dir")
    effective_intensity = 1.0
    for light in ours_manifest.get("provenance", {}).get("lights", []) or []:
        effective_intensity = float(light.get("irradiance", 1.0))
    cmd = [
        ref_python, "tools/g8_mitsuba_render.py",
        "--scene", paths["dir"],
        "--out", out_dir,
        "--spp", str(spp),
        "--max-depth", str(REF_MAX_DEPTH),
        "--exposure", str(OURS_EXPOSURE),
    ]
    if effective_dir:
        cmd += ["--light-dir", ",".join(str(v) for v in effective_dir)]
    cmd += ["--light-irradiance", str(effective_intensity)]
    run(cmd)
    return load_json(os.path.join(ROOT, out_dir, "meta.json"))


def stage_compare(scene, ours_dir, ref_dir, out_dir, level, reference_render, note):
    """对拍:显示域相似度 + 线性域能量 ⇒ 写 `report.json`。"""
    cmd = [
        sys.executable, "tools/g8_compare.py",
        "--scene", scene,
        "--ours", os.path.join(ours_dir, "raw", "frame_00000.exr"),
        "--theirs", os.path.join(ref_dir, "linear.pfm"),
        "--width", "320",
        "--height", "240",
        "--exposure", str(OURS_EXPOSURE),
        "--out", out_dir,
        "--level", level,
        "--reference-render", reference_render,
        "--note", note,
    ]
    run(cmd)
    return os.path.join(out_dir, "report.json")


def main():
    parser = argparse.ArgumentParser(description="G8 对拍流水线")
    parser.add_argument("--scene", required=True, help="场景名(apps/benchmark/scenes/<名字>)")
    parser.add_argument("--stage", default="all", choices=("ours", "ref", "compare", "all"))
    parser.add_argument("--work", default="/tmp/g8-bench", help="中间产物目录")
    parser.add_argument("--compare-out", default=None, help="对拍报告目录(缺省 apps/benchmark/refs/<场景>)")
    parser.add_argument("--ref-python", default=os.environ.get(
        "G8_MITSUBA_PYTHON", "/tmp/g8-mitsuba-venv/bin/python"),
        help="★ 装了 mitsuba 的那个 venv 的 python(观测侧 · 不进仓库)")
    parser.add_argument("--level", default="L2", choices=("L1", "L2", "L3"))
    parser.add_argument("--note", default="")
    args = parser.parse_args()

    paths = scene_paths(args.scene)
    ours_dir = os.path.join(args.work, args.scene, "ours")
    ref_dir = os.path.join(args.work, args.scene, "ref")
    compare_dir = args.compare_out or os.path.join("apps", "benchmark", "refs", args.scene)

    ours_manifest = None
    if args.stage in ("ours", "all"):
        print("== 我们这一侧:%s" % args.scene)
        ours_manifest = stage_ours(paths, ours_dir)
    else:
        ours_manifest = load_json(os.path.join(ROOT, ours_dir, "manifest.json"))

    ref_meta = None
    if args.stage in ("ref", "all"):
        print("== 参考那一侧(mitsuba · 观测侧):%s" % args.scene)
        ref_meta = stage_ref(paths, ref_dir, args.ref_python, ours_manifest)
    else:
        ref_meta = load_json(os.path.join(ROOT, ref_dir, "meta.json"))

    if args.stage in ("compare", "all"):
        print("== 对拍:%s" % args.scene)
        # ★ 参考那一侧的元数据**跟着参考帧一起进仓**(否则仓里留的是**上一轮**的元数据
        #   ⇒ 光向/版本/许可全对不上 ⇒ 这就是"看起来差不多不算等价")。
        ref_meta_path = os.path.join(ROOT, ref_dir, "meta.json")
        if os.path.isfile(ref_meta_path):
            os.makedirs(compare_dir, exist_ok=True)
            with open(ref_meta_path, encoding="utf-8") as src_fh:
                meta_text = src_fh.read()
            with open(os.path.join(ROOT, compare_dir, "reference_meta.json"), "w", encoding="utf-8") as dst_fh:
                dst_fh.write(meta_text)
        reference_render = "mitsuba %s (BSD-3-Clause)· %d spp · max_depth %d" % (
            ref_meta.get("mitsuba_version", "?"), ref_meta.get("spp", 0), ref_meta.get("max_depth", 0))
        note = args.note or SCENE_NOTE.get(args.scene, (
            "★ 对拍口径:两边都过同一段显示变换(曝光 %.1f → ACES(白点归一) → sRGB 编码);"
            "线性域指标在**曝光后**的线性辐亮度上算。" % OURS_EXPOSURE))
        # ★ **G5 边界④** 的显式声明(纪律:不许含糊过去)。
        note += (
            " ★ **G5 边界④**:参考那一侧的 EXR 是用 `tools/g8_exr.py`(纯标准库 · 独立读法)读的"
            "——我们这一侧的 Rust 读侧(`renderkit/src/hdr.rs`)只支持**自己写的那一种**(ZIP 包裹 · half)⇒ "
            "参考侧的帧**不在** Rust 读侧的能力范围内 ⇒ 本轮**不做**扩展(⇒ 记入总账缺口)。"
            " ★ **G7 边界②**:我们这一侧用 EXR 线性帧体 ⇒ 阴影/降噪都落在线性域(帧清单里显式声明"
            "`shadow_domain`/`denoise_domain` = linear)⇒ 与显示域路径不同域的那条边界**对本轮不成立**。")
        level = args.level if args.level != "L2" else SCENE_LEVEL.get(args.scene, "L2")
        stage_compare(args.scene, ours_dir, ref_dir, compare_dir, level, reference_render, note)

    print("✅ %s 完成" % args.scene)
    return 0


if __name__ == "__main__":
    sys.exit(main())
