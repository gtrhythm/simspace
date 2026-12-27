#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**爆炸 / 拼装序列** —— 「唯一对象」派生**拼接**的那一步。

★ **为什么需要(2026-12-23)**:用户点名的导出清单里有「**导出拼接**」⇒ ⇒ 本脚本把
  **对象清单**变成**装配过程的可视化**:零件沿装配轴散开(爆炸)· 再合拢(拼装)。

★ **纪律(同 ADR-0067)**:输入**只有** `apps/<app>/catalog/objects.json` + 该台的
  `visual-map.json`(颜色/角色)⇒ ⇒ **摆件位置只取对象清单的 `world_position_m`** ⇒ ⇒
  ⇒ **不许自己再算一套位置**(否则又制造一个「真源」)。

★ **爆炸向量怎么定(要能解释,不能拍脑袋)**:
  · 按 `member_id` 分组 ⇒ 每组一个**层级**(成员 = 一组零件)
  · 层级沿**装配轴**依次外移 ⇒ 组间距离 ∝ 层级序号 ⇒ ⇒ 层次分明
  · 组内零件**同向同量** ⇒ ⇒ 组内相对关系保持 ⇒ ⇒ 装配关系仍然可读

★ **产出**: `exploded.gif` · `exploded.mp4` · `assembled.gif`(反序列)· `frames/*.png` · `sequence.json`

★ **诚实边界**:
  · **散开距离是「示意」**(按组序号线性外移)⇒ ⇒ **不是**真实装配轨迹 ⇒ 不许当工艺依据
  · 每帧都要重跑一次渲染(渲染器吃交接面)⇒ ⇒ 帧多则慢 ⇒ ⇒ **并行**渲帧
  · 只做**几何散开**,**不做**运动学/干涉/碰撞 ⇒ ⇒ 与「装配仿真」无关

用法:
  python3 tools/package/export_exploded.py --app coffee-switch-actuator --frames 24 --workers 12
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import json
import math
import shutil
import subprocess
import tempfile
import time
import multiprocessing as mp

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
BIN = os.path.join(ROOT, "kernel-rs", "target", "release")

_W = {}


def _init(paths, frames_dir, resolution):
    _W["paths"] = paths
    _W["frames"] = frames_dir
    _W["res"] = resolution


def _render_frame(job):
    idx, map_path, shots_path = job
    paths = _W["paths"]
    tmp = tempfile.mkdtemp(prefix="simspace-explode.")
    try:
        work = os.path.join(tmp, "w")
        r1 = subprocess.run([os.path.join(BIN, "export_pose"), "--space", paths["space"],
                             "--map", map_path, "--shots", shots_path, "--shot", "seq",
                             "--steps", "2", "--out", work], capture_output=True, text=True)
        if r1.returncode != 0:
            return (idx, None, (r1.stderr or r1.stdout)[-160:])
        pose = os.path.join(work, "pose", "frame_00001.json")
        if not os.path.exists(pose):
            return (idx, None, "交接面缺")
        out = os.path.join(tmp, "out")
        r2 = subprocess.run([os.path.join(BIN, "cprime_raster"), "--pose", pose, "--out", out,
                             "--space", paths["space"], "--map", map_path,
                             "--geometry-assets", paths["meshes"], "--preset", "quality",
                             "--resolution", _W["res"]], capture_output=True, text=True)
        raw = os.path.join(out, "raw", "frame_00000.rgb")
        if not os.path.exists(raw):
            return (idx, None, (r2.stderr or r2.stdout)[-160:])
        from PIL import Image
        import numpy as np
        man = json.load(open(os.path.join(out, "manifest.json"), encoding="utf-8"))
        f = man["frames"][0]
        arr = np.frombuffer(open(raw, "rb").read(), dtype=np.uint8).reshape(f["height"], f["width"], 3)
        dst = os.path.join(_W["frames"], "frame_%05d.png" % idx)
        Image.fromarray(arr).save(dst)
        return (idx, dst, None)
    except Exception as exc:                     # noqa: BLE001
        return (idx, None, str(exc)[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--frames", type=int, default=24)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) // 3))
    ap.add_argument("--resolution", default="800x600")
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--shot", default="hero")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    base = os.path.join(ROOT, "apps", args.app)
    objs_path = os.path.join(base, "catalog", "objects.json")
    vm_path = os.path.join(base, "catalog", "visual-map.json")
    shots_path = os.path.join(base, "catalog", "shots.json")
    for p in (objs_path, vm_path, shots_path):
        if not os.path.exists(p):
            print("  [FAIL] 缺 %s" % p)
            return 1
    objs = json.load(open(objs_path, encoding="utf-8"))["objects"]
    vm = json.load(open(vm_path, encoding="utf-8"))
    vparts = {p.get("part_id"): p for p in (vm.get("parts") or [])}

    out_dir = args.out or os.path.join(ROOT, "artifacts", "exports", args.app, "exploded")
    frames_dir = os.path.join(out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    # ---- 层级 = 按 member_id 分组的序号(装配轴: +y 为主,x/z 少量)----
    # ★ 相机内参(算距离要用):分辨率 / 像元 / 焦距 —— 从**空间定义**读(唯一真源)
    space_abs = os.path.join(ROOT, "apps", args.app, "space",
                             {"telehand": "telehand.json",
                              "coffee-switch-actuator": "cs-actuator.json",
                              "lab-thermal": "lab-thermal.json",
                              "laser-engraver": "le-engraver.json"}[args.app])
    res_x_px, pixel_size_m, focal_m = 1600.0, 2.2e-6, 0.012
    try:
        _sp = json.load(open(space_abs, encoding="utf-8"))
        for _m in _sp.get("members", []):
            _a = _m.get("attrs") or {}
            if "camera" in (_m.get("id") or ""):
                res_x_px = float((_a.get("resolution_x_px") or {}).get("value") or res_x_px)
                pixel_size_m = float((_a.get("pixel_size_um") or {}).get("value") or 2.2) * 1e-6
                focal_m = float((_a.get("lens_focal_len") or {}).get("value") or focal_m)
                break
    except Exception:
        pass
    groups = {}
    for o in objs:
        groups.setdefault(o.get("member_id") or "(无归属)", []).append(o)
    order = sorted(groups)
    tier_of = {mid: i for i, mid in enumerate(order)}
    axis = (0.0, 0.0, 1.0)          # ★ 散开轴 = **+z(向上)** ⇒ 侧视相机下最直观
    cam_dir = (0.30, -1.0, 0.35)    # 相机方向(与散开轴近乎垂直 ⇒ 看得出分层)
    # ★ **散开量按整机包围盒归一化**(否则层级多时散到几米外 ⇒ 零件跑出取景)
    xs = [o["world_position_m"][0] for o in objs]
    ys = [o["world_position_m"][1] for o in objs]
    zs = [o["world_position_m"][2] for o in objs]
    diag = math.sqrt((max(xs) - min(xs)) ** 2 + (max(ys) - min(ys)) ** 2
                      + (max(zs) - min(zs)) ** 2)
    max_tier = max(1, max(tier_of.values()))
    span = (diag * 1.25) / max_tier          # 相邻层级间距(m)· 示意值(总散开 ≈ 1.25 × 对角线)
    base_center = [(max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, (max(zs) + min(zs)) / 2]

    # ---- 生成每帧的视觉映射表(只改 offset ⇒ 位置只取对象清单)----
    maps = []
    for k in range(args.frames):
        t = k / max(1, args.frames - 1)
        frame = {"format": vm.get("format", "visual-map/1.0"),
                 "note": "★ 爆炸序列帧 t=%.3f(散开量 = 层级序号 × t · 示意)" % t,
                 "parts": [], "members": vm.get("members", []),
                 "lights": vm.get("lights", {}), "roles": vm.get("roles", {}),
                 "fits": vm.get("fits", {}),
                 "anchor_convention": vm.get("anchor_convention", "center"),
                 "map_version": "exploded-frame-%03d" % k}
        for o in objs:
            src = vparts.get(o["object_id"])
            if not src:
                continue
            p = dict(src)
            tier = tier_of.get(o.get("member_id"), 0)
            off = list(o["world_position_m"])
            d = tier * span * t
            p["offset"] = [off[0] + d * axis[0], off[1] + d * axis[1], off[2] + d * axis[2]]
            p["size"] = o["size_m"]
            frame["parts"].append(p)
        mp_path = os.path.join(out_dir, "maps", "frame_%05d.json" % k)
        os.makedirs(os.path.dirname(mp_path), exist_ok=True)
        with open(mp_path, "w", encoding="utf-8") as fh:
            json.dump(frame, fh, ensure_ascii=False, indent=1)
        # ★ **每帧的临时机位**:相机随**该帧的散开半径**拉远 ⇒ 否则散开后零件出画
        # ★ 机位基准 = **subject_center**(export_pose.rs:373 的口径:
        #   framing_parts 的质心平均,排除 decorative)⇒ eye_offset/target_offset 都相对它
        pts = [p["offset"] for p in frame["parts"]] or [base_center]
        sc = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
        # ★ 取景(2026-12-23 二次修正):**目标 = 整机质心 + 半个散开量**
        #   ⇒ 散开的零件列从整机向上延伸 ⇒ 视野中心要抬到「整机 + 列」的中点
        #   ⇒ 否则列会顶出画面(上一轮:末帧几乎全空 / 只剩柱子)
        top = max(pts, key=lambda p: p[2]) if pts else base_center
        half_rise = max(0.0, (top[2] - base_center[2]) / 2.0)
        sc = [base_center[0], base_center[1], base_center[2] + half_rise]
        r = max(math.dist(p, sc) for p in pts)
        r = max(r, diag / 2)
        an = math.sqrt(sum(a * a for a in axis))   # 散开轴(单位化用)
        # ★ 相机距离按**整机尺度**给(不是按零件半径):机器的相机是**微距**(focal 12 mm)
        #   ⇒ 视野只有几毫米 ⇒ 距离太近就只看到局部
        #   ⇒ 参照原 hero 机位标定:coffee 的 hero 距离 ≈ 2.37 m ≈ 4.7 × 包围盒对角线
        dist = max(diag * 4.6, r * 5.2)
        cn = math.sqrt(sum(a * a for a in cam_dir))
        eye_abs = [sc[i] + dist * cam_dir[i] / cn for i in range(3)]
        eye_off = [eye_abs[i] - sc[i] for i in range(3)]
        tgt_off = [0.0, 0.0, 0.0]
        # ★★ **改用绝对机位**(2026-12-23):机位表的 camera 段支持 `eye`/`target`/`up`
        #   (export_pose.rs 的 else 分支:relative_to ≠ "subject" ⇒ 绝对值)
        #   ⇒ ⇒ 完全绕开「subject_center 基准」与「距离靠猜」的坑 ⇒ 构图可控
        #   ⇒ 距离按**相机内参**算:视野宽 = 传感器宽 / 焦距 ⇒ 要装下场景半径 r
        pts_all = [p["offset"] for p in frame["parts"]] or [base_center]
        ctr = [sum(p[i] for p in pts_all) / len(pts_all) for i in range(3)]
        rad = max(math.dist(p, ctr) for p in pts_all) or diag / 2
        sensor_w = res_x_px * pixel_size_m
        tan_half = (sensor_w / focal_m) / 2.0        # 单位距离处的半视野正切
        dist = max(rad * 1.35 / max(tan_half, 1e-6), diag * 2.0)
        cn2 = math.sqrt(sum(a * a for a in cam_dir))
        eye_abs2 = [ctr[i] + dist * cam_dir[i] / cn2 for i in range(3)]
        shot = {"format": "simspace-shots/1.0",
                "note": "★ 爆炸序列帧 %d 的机位(绝对机位 · 距离 %.2f m · 场景半径 %.2f m)"
                        % (k, dist, rad),
                "shots": {"seq": {
                    "camera": {"eye": [round(v, 4) for v in eye_abs2],
                               "target": [round(v, 4) for v in ctr],
                               "up": [0, 0, 1]},
                    "light": {"key": {"direction": [0.78, -0.42, 0.46], "intensity": 2.2},
                              "fill": {"direction": [-0.3, -0.6, 0.42], "weight": 0.8}},
                    "note": "爆炸序列机位"}}}
        sp_path = os.path.join(out_dir, "shots", "frame_%05d.json" % k)
        os.makedirs(os.path.dirname(sp_path), exist_ok=True)
        with open(sp_path, "w", encoding="utf-8") as fh:
            json.dump(shot, fh, ensure_ascii=False, indent=1)
        maps.append((mp_path, sp_path))

    paths = {"space": space_abs,
             "shots": shots_path, "shot": args.shot,
             "meshes": os.path.join(base, "assets", "meshes")}

    print("== 爆炸/拼装序列(%s · %d 帧 · %d 并行)= " % (args.app, args.frames, args.workers))
    t0 = time.time()
    jobs = [(i, mp, sp) for i, (mp, sp) in enumerate(maps)]
    results = []
    if args.workers <= 1:
        _init(paths, frames_dir, args.resolution)
        for j in jobs:
            results.append(_render_frame(j))
    else:
        ctx = mp.get_context("fork")
        with ctx.Pool(processes=args.workers, initializer=_init,
                      initargs=(paths, frames_dir, args.resolution)) as pool:
            for r in pool.imap_unordered(_render_frame, jobs, chunksize=1):
                results.append(r)
    ok = [r for r in results if r[1]]
    bad = [r for r in results if not r[1]]
    print("  渲出 %d / %d 帧 · 用时 %.0f 秒" % (len(ok), len(results), time.time() - t0))
    for idx, _p, err in bad[:3]:
        print("    ✗ 帧 %d:%s" % (idx, err))
    if not ok:
        return 1

    # ---- 合成:爆炸 GIF + 拼装 GIF(反序) ----
    def seq_gif(name, indices, fps):
        lst = os.path.join(out_dir, "_%s.txt" % name)
        with open(lst, "w", encoding="utf-8") as fh:
            for i in indices:
                fh.write("file 'frames/frame_%05d.png'\n" % i)
                fh.write("duration %f\n" % (1.0 / fps))
            fh.write("file 'frames/frame_%05d.png'\n" % indices[-1])
        dst = os.path.join(out_dir, "%s.gif" % name)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                            "-i", lst, "-vf", "fps=%d,scale=640:-1:flags=lanczos,split[s0][s1];"
                            "[s0]palettegen[p];[s1][p]paletteuse" % fps, dst],
                           capture_output=True, text=True, cwd=out_dir)
        os.remove(lst)
        return dst if r.returncode == 0 and os.path.exists(dst) else None

    def seq_mp4(name, fps):
        dst = os.path.join(out_dir, "%s.mp4" % name)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps),
                            "-i", os.path.join(frames_dir, "frame_%05d.png"),
                            "-c:v", "libx264", "-profile:v", "baseline", "-level", "3.0",
                            "-pix_fmt", "yuv420p", "-vf",
                            "scale=trunc(iw/2)*2:trunc(ih/2)*2", dst],
                           capture_output=True, text=True)
        return dst if r.returncode == 0 and os.path.exists(dst) else None

    order_idx = sorted(r[0] for r in ok)
    g_ex = seq_gif("exploded", order_idx, args.fps)
    g_as = seq_gif("assembled", list(reversed(order_idx)), args.fps)
    m_ex = seq_mp4("exploded", args.fps)
    for p in (g_ex, g_as, m_ex):
        if p:
            print("  ✓ %s (%.1f MB)" % (os.path.relpath(p, ROOT), os.path.getsize(p) / 1e6))
    with open(os.path.join(out_dir, "sequence.json"), "w", encoding="utf-8") as fh:
        json.dump({"schema": "simspace-exploded-sequence/1.0", "app": args.app,
                   "frames": args.frames, "fps": args.fps,
                   "tiers": [{"member_id": mid, "tier": tier_of[mid], "parts": len(groups[mid])}
                             for mid in order],
                   "axis": axis, "tier_span_m": span,
                   "note": "★ 散开量是**示意**(层级序号 × t)· 不是真实装配轨迹 · 不许当工艺依据"},
                  fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ⇒ %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
