#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**出图 + 出视频** —— 把动态 CAD 的内容渲成**图片**与**变换视角的视频**。

★ **为什么需要(2026-12-19)**:用户问「动态的 CAD 在 Win 上用什么看」并要
  「导出一些图片 + 动态变换视角的视频」⇒ ⇒ 交付包里原本只有 `animation.glb`
  (要在 CAD/3D 查看器里自己看)与 `preview/frame_*.png`(2–5 张静态帧)
  ⇒ ⇒ **没有任何可直接双击看的图片/视频**⇒ ⇒ 本脚本补上这一层。

★ **走的是仓库已有的完整链路**(不私藏机位 · SP-43/SP-56):
  机位表 ⇒ `export_pose`(写出相机+灯光交接面)⇒ `cprime_raster`(按交接面渲)
  ⇒ ⇒ 环绕机位由**机位表**生成(`shots.json` 里的相机是**相对机位**:主体质心 + 偏移)
  ⇒ ⇒ 换机位只改观测声明 ⇒ **判定结论一个字不变**。

★ **★ 诚实边界(必须随图一起说)**:
  ① 这些图是**自研光栅化器**(`cprime_raster`)按**空间快照**渲的,
     **不是**从 `animation.glb` 渲染出来的 ⇒ 几何与位姿**同源**(同一套网格+位姿表),
     但**渲染路径不同** ⇒ **不要拿这些图判断 CAD/GLB 对不对**。
  ② ★ **2026-12-24 更正**:此前写「只有 laser-engraver 有渲染资产 ⇒ 其余三台出不了图」
     ⇒ ⇒ **实测已过时**:四台都有机位表(`catalog/shots.json`)与网格 ⇒ ⇒
     ⇒ ⇒ **telehand / lab-thermal / coffee 都能出图**(已补渲)⇒ ⇒
     ⇒ ⇒ ⇒ 交付目录里 `view/orbit/<app>/` **四台齐备**(36 机位 × 2 圈 · 72 帧 · 960×720)。
  ③ 视频是**相机绕主体转**,不是设备的运动 ⇒ 设备运动看 `animation.glb`。

用法:
  python3 tools/render_orbit.py --out artifacts/render/orbit/laser-engraver \
      --angles 36 --turns 2 --resolution 960x720 --fps 12
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app_registry import space_file_for
import argparse
import json
import math
import multiprocessing as mp
import shutil
import subprocess
import time

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
BIN = os.path.join(ROOT, "kernel-rs", "target", "release")
# ★ 渲染所需的**最小资产** = 空间定义 + 视觉映射表 + 机位表
#   (材质 DSL / 纹理 / 环境 **可选** ⇒ 渲染器有默认值 ⇒ 缺它们也能出图)
#   ⇒ 2026-12-19:coffee-switch-actuator 补了机位表 ⇒ 也能出图(默认材质)




def app_paths(app):
    return {
        "space": space_file_for(ROOT, app)[0] or "",
        "map": os.path.join(ROOT, "apps", app, "catalog", "visual-map.json"),
        "shots": os.path.join(ROOT, "apps", app, "catalog", "shots.json"),
        "materials": os.path.join(ROOT, "apps", app, "materials"),
        "meshes": os.path.join(ROOT, "apps", app, "assets", "meshes"),
        "tex": os.path.join(ROOT, "apps", app, "assets", "tex"),
        "env": os.path.join(ROOT, "apps", app, "assets", "env", "sky_procedural_01.env.json"),
    }


def rotate_offset(offset, up, deg):
    """把相机偏移绕 up 轴旋转 deg 度(相对机位 ⇒ 主体质心不动 ⇒ 纯环绕)。"""
    ux, uy, uz = [float(x) for x in up]
    # 正交化 up,得到两个正交基
    n = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    ux, uy, uz = ux / n, uy / n, uz / n
    # 取一个与 up 不平行的参考向量
    a = (1.0, 0.0, 0.0) if abs(ux) < 0.9 else (0.0, 1.0, 0.0)
    # e1 = normalize(a - (a·up)up) ; e2 = up × e1
    d = a[0] * ux + a[1] * uy + a[2] * uz
    e1 = (a[0] - d * ux, a[1] - d * uy, a[2] - d * uz)
    m = math.sqrt(sum(c * c for c in e1)) or 1.0
    e1 = tuple(c / m for c in e1)
    e2 = (uy * e1[2] - uz * e1[1], uz * e1[0] - ux * e1[2], ux * e1[1] - uy * e1[0])
    x, y, z = [float(c) for c in offset]
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return [x * c + y * s, -x * s + y * c, z]      # 绕 up(=z) 右手方向


def render_one(paths, shots_json, shot_name, work):
    """跑一次 export_pose + cprime_raster ⇒ 返回 (rgb 字节, 宽, 高)。"""
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    r1 = subprocess.run([os.path.join(BIN, "export_pose"),
                         "--space", paths["space"], "--map", paths["map"],
                         "--shots", shots_json, "--shot", shot_name,
                         "--steps", "2", "--out", work],
                        capture_output=True, text=True)
    if r1.returncode != 0:
        raise RuntimeError("export_pose 失败:%s" % (r1.stderr or r1.stdout)[-200:])
    pose = os.path.join(work, "pose", "frame_00001.json")
    if not os.path.exists(pose):
        cands = sorted(os.listdir(os.path.join(work, "pose")))
        pose = os.path.join(work, "pose", cands[-1])
    out = os.path.join(work, "out")
    cmd = [os.path.join(BIN, "cprime_raster"),
           "--pose", pose, "--out", out,
           # ★ **必须显式传 --space**:渲染器的默认值是 laser 的空间
           #   (`obs.rs:7629` ⇒ apps/laser-engraver/space/le-engraver.json)
           #   ⇒ 不传就会在 laser 的成员里找别台的部件 ⇒ 「空间定义里没有成员 X」
           "--space", paths["space"],
           "--map", paths["map"],
           "--geometry-assets", paths["meshes"]]
    for k in ("materials", "tex", "env"):
        if paths.get(k):
            cmd += [{"materials": "--material-dsl", "tex": "--texture-dir",
                     "env": "--env-asset"}[k], paths[k]]
    cmd += ["--preset", "quality", "--resolution", paths["resolution"]]
    r2 = subprocess.run(cmd, capture_output=True, text=True)
    if r2.returncode != 0:
        raise RuntimeError("cprime_raster 失败:%s" % (r2.stderr or r2.stdout)[-200:])
    raw = os.path.join(out, "raw", "frame_00000.rgb")
    man = os.path.join(out, "manifest.json")
    if not os.path.exists(raw):
        raise RuntimeError("渲染没产出 raw/frame_00000.rgb")
    meta = json.load(open(man, encoding="utf-8"))
    fr = (meta.get("frames") or [{}])[0]
    w = int(fr.get("width") or 800)
    h = int(fr.get("height") or 600)
    return open(raw, "rb").read(), w, h


_WORKER = {}


def _init_worker(paths, shots_json, out_dir, resolution):
    _WORKER["paths"] = paths
    _WORKER["shots"] = shots_json
    _WORKER["out"] = out_dir
    _WORKER["res"] = resolution


def _render_one(job):
    """worker:渲一帧 ⇒ 返回 (索引, png 路径或 None, 错误信息)。"""
    idx, shot_name = job
    paths = _WORKER["paths"]
    work = os.path.join(_WORKER["out"], ".work_%05d" % idx)
    try:
        rgb, w, h = render_one(paths, _WORKER["shots"], shot_name, work)
        from PIL import Image
        import numpy as np
        arr = np.frombuffer(rgb, dtype=np.uint8).reshape(h, w, 3)
        png = os.path.join(_WORKER["out"], "frames", "frame_%05d.png" % idx)
        Image.fromarray(arr).save(png)
        shutil.rmtree(work, ignore_errors=True)
        return (idx, png, None)
    except Exception as exc:                     # noqa: BLE001  (worker 要报出来)
        shutil.rmtree(work, ignore_errors=True)
        return (idx, None, str(exc)[:200])


def render_frames_parallel(paths, shots_json, out_dir, resolution, names, workers):
    """★ **并行渲帧**(实测:渲染器是单帧独立的 ⇒ 48 核可把 28 分钟压到 ~1–2 分钟)。"""
    frames_dir = os.path.join(out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    jobs = list(enumerate(names))
    t0 = time.time()
    done = 0
    results = []
    if workers <= 1:
        _init_worker(paths, shots_json, out_dir, resolution)
        for job in jobs:
            results.append(_render_one(job))
            done += 1
            print("    环绕帧 %d/%d" % (done, len(jobs)))
    else:
        ctx = mp.get_context("fork")
        with ctx.Pool(processes=workers, initializer=_init_worker,
                      initargs=(paths, shots_json, out_dir, resolution)) as pool:
            for r in pool.imap_unordered(_render_one, jobs, chunksize=1):
                results.append(r)
                done += 1
                if done % 6 == 0 or done == len(jobs):
                    el = time.time() - t0
                    print("    环绕帧 %d/%d  (%.0fs 已用 · 预计共 %.0fs · %d 并行)"
                          % (done, len(jobs), el, el / done * len(jobs), workers))
    print("  ⇒ 渲染段耗时 %.0f 秒(%d 并行)" % (time.time() - t0, workers))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="laser-engraver")
    ap.add_argument("--out", default="")
    ap.add_argument("--angles", type=int, default=36, help="一圈的机位数")
    ap.add_argument("--turns", type=int, default=2, help="转几圈")
    ap.add_argument("--resolution", default="960x720")
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--base-shot", default="hero", help="拿哪个机位当环绕基准")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) // 2),
                    help="并行渲染的进程数(渲染器是单帧独立的 ⇒ 可并行)")
    ap.add_argument("--radius", type=float, default=1.55,
                    help="环绕半径倍率(机位表的 eye_offset 相对主体 ⇒ 1.0 常切边 ⇒ 调大让整机入画)")
    args = ap.parse_args()

    paths = app_paths(args.app)
    paths["resolution"] = args.resolution
    for k in ("space", "map", "shots", "meshes"):
        p = paths[k]
        if not os.path.exists(p):
            print("  [FAIL] 缺 %s ⇒ %s(渲染的最小资产:空间+视觉映射表+机位表+网格资产)" % (p, k))
            return 1
    # 材质 / 纹理 / 环境 **可选**(渲染器有默认值)⇒ 有就传,没有就不传
    opt = []
    for k, flag in (("materials", "--material-dsl"), ("tex", "--texture-dir"), ("env", "--env-asset")):
        if paths[k] and os.path.exists(paths[k]):
            opt.append((flag, paths[k]))
        else:
            paths[k] = None
    out_dir = args.out or os.path.join(ROOT, "artifacts", "render", "orbit", args.app)
    os.makedirs(out_dir, exist_ok=True)
    frames_dir = os.path.join(out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)

    shots = json.load(open(paths["shots"], encoding="utf-8"))
    base = (shots.get("shots") or {}).get(args.base_shot)
    if base is None:
        print("  [FAIL] 机位表里没有机位 %r" % args.base_shot)
        return 1

    from PIL import Image
    import numpy as np

    # ---- ① 定机位成品图(机位表里已有的几个) ----
    print("== 出图 ==")
    stills = []
    for name, shot in (shots.get("shots") or {}).items():
        try:
            rgb, w, h = render_one(paths, paths["shots"], name, os.path.join(out_dir, ".work"))
        except RuntimeError as exc:
            print("  ✗ 机位 %s:%s" % (name, exc))
            continue
        arr = np.frombuffer(rgb, dtype=np.uint8).reshape(h, w, 3)
        png = os.path.join(out_dir, "shot_%s.png" % name)
        Image.fromarray(arr).save(png)
        stills.append(png)
        print("  ✓ 机位 %-12s ⇒ %s (%dx%d)" % (name, os.path.relpath(png, ROOT), w, h))
        # ★ 同机位、**半径拉远**的「整机入画」版本(机位表原偏移常切边)
        #   ★ 2026-12-25 修正两处:① 远景版用**该机位自己**(此前所有 _wide 都是 hero 的副本)
        #     ② 拉远是**绕瞄点(target)**放大,不是绕主体质心 ⇒ 瞄点不会跑偏
        far_shots = {"format": shots.get("format", "simspace-shots/1.0"),
                     "note": "远景机位(半径 ×%.2f)" % args.radius, "shots": {}}
        fs = json.loads(json.dumps(shot))
        tgt = fs["camera"].get("target_offset") or [0.0, 0.0, 0.0]
        e0 = fs["camera"].get("eye_offset") or eye0
        fs["camera"]["eye_offset"] = [tgt[i] + (e0[i] - tgt[i]) * args.radius for i in range(3)]
        fs["note"] = "%s(远景 ×%.2f)" % (name, args.radius)
        far_shots["shots"][name] = fs
        fj = os.path.join(out_dir, "shots-far.json")
        with open(fj, "w", encoding="utf-8") as fh:
            json.dump(far_shots, fh, ensure_ascii=False, indent=1)
        try:
            rgb2, w2, h2 = render_one(paths, fj, name, os.path.join(out_dir, ".work"))
            arr2 = np.frombuffer(rgb2, dtype=np.uint8).reshape(h2, w2, 3)
            png2 = os.path.join(out_dir, "shot_%s_wide.png" % name)
            Image.fromarray(arr2).save(png2)
            stills.append(png2)
            print("  ✓ 机位 %-12s(远景)⇒ %s" % (name, os.path.relpath(png2, ROOT)))
        except RuntimeError as exc:
            print("  ✗ 远景 %s:%s" % (name, exc))

    # ---- ② 环绕机位(相对机位 ⇒ 主体不动 ⇒ 纯转视角) ----
    total = max(1, args.angles * args.turns)
    orbit_shots = {"format": shots.get("format", "simspace-shots/1.0"),
                   "note": "★ 环绕机位(由 %s 派生)· 相对机位 ⇒ 主体质心不动" % args.base_shot,
                   "shots": {}}
    up = (base.get("camera") or {}).get("up") or [0, 0, 1]
    eye0 = (base.get("camera") or {}).get("eye_offset") or [3.3, -3.0, 1.55]
    # ★ 2026-12-25 修正:环绕**绕瞄点(target)**转,而不是绕「主体质心」
    #   ⇒ 主体在画面里**不会转着圈跑出画面**(穿戴态下主体质心离手 300+ mm ⇒ 旧算法会把机位甩飞)
    tgt0 = (base.get("camera") or {}).get("target_offset") or [0.0, 0.0, 0.0]
    rel0 = [eye0[i] - tgt0[i] for i in range(3)]
    for i in range(total):
        deg = 360.0 * i / total
        shot = json.loads(json.dumps(base))
        rot = rotate_offset(rel0, up, deg)
        shot["camera"]["eye_offset"] = [tgt0[k] + rot[k] * args.radius for k in range(3)]
        shot["note"] = "环绕机位 %d°(派生自 %s)" % (round(deg, 1), args.base_shot)
        orbit_shots["shots"]["orbit_%03d" % i] = shot
    orbit_json = os.path.join(out_dir, "shots-orbit.json")
    with open(orbit_json, "w", encoding="utf-8") as fh:
        json.dump(orbit_shots, fh, ensure_ascii=False, indent=1)
    print("  ⇒ 环绕机位 %d 个(%d 圈 × %d)⇒ %s"
          % (total, args.turns, args.angles, os.path.relpath(orbit_json, ROOT)))

    names = ["orbit_%03d" % i for i in range(total)]
    res = render_frames_parallel(paths, orbit_json, out_dir, args.resolution, names, args.workers)
    for idx, png, err in res:
        if err:
            print("  ✗ 环绕 %d:%s" % (idx, err))

    # ---- ③ 合成视频(ffmpeg) ----
    mp4 = os.path.join(out_dir, "orbit.mp4")
    gif = os.path.join(out_dir, "orbit.gif")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
           "-i", os.path.join(frames_dir, "frame_%05d.png"),
           "-c:v", "libx264", "-profile:v", "baseline", "-level", "3.0",
           "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
           mp4]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0 and os.path.exists(mp4):
        print("  ✓ 视频:%s(%.1f MB · %d 帧 @ %d fps ⇒ %.1f s)"
              % (os.path.relpath(mp4, ROOT), os.path.getsize(mp4) / 1e6, total, args.fps,
                 total / float(args.fps)))
    else:
        print("  ✗ ffmpeg 失败:%s" % (r.stderr or "")[-200:])
    r2 = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
                         "-i", os.path.join(frames_dir, "frame_%05d.png"),
                         "-vf", "fps=12,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse",
                         gif], capture_output=True, text=True)
    if r2.returncode == 0 and os.path.exists(gif):
        print("  ✓ 动图:%s(%.1f MB)" % (os.path.relpath(gif, ROOT), os.path.getsize(gif) / 1e6))

    shutil.rmtree(os.path.join(out_dir, ".work"), ignore_errors=True)
    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join([
            "# 环绕出图 · %s" % args.app, "",
            "## ★ 先看哪个(按查看器分)", "",
            "| 你在哪看 | 打开这个 | 备注 |",
            "|---|---|---|",
            "| **VSCode / 编辑器内预览** | **`orbit.gif`** | VSCode 图片预览只支持图片格式 ⇒ **mp4 会报错**(预期,不是文件坏) |",
            "| 浏览器 / 系统播放器 / VLC | `orbit.mp4` | H.264 **Baseline** profile ⇒ 兼容性最好 |",
            "| PPT / 文档 / IM | `orbit.gif` | 直接贴 |",
            "| 想逐帧看 | `frames/frame_*.png` | 原始帧 |",
            "| 想要静态成品图 | `shot_*.png` / `shot_*_wide.png` | `_wide` = 拉远版(整机入画) |",
            "",
            "## 文件清单", "",
            "- `orbit.gif` / `orbit.mp4` —— **变换视角的视频**(相机绕主体转)",
            "- `frames/frame_*.png` —— 环绕机位逐帧",
            "- `shot_*.png` —— 机位表各机位成品图;`shot_*_wide.png` = 同机位拉远版",
            "- `shots-orbit.json` / `shots-far.json` —— 派生机位表(可复跑)",
            "",
            "## 怎么复跑(实测耗时)", "",
            "```bash",
            "cd /opt/simspace",
            "python3 tools/render_orbit.py --app %s --angles 36 --turns 2 \\"
            % args.app,
            "    --radius 1.6 --resolution %s --fps %d --workers 24" % (args.resolution, args.fps),
            "```",
            "",
            "★ **实测耗时**(Xeon 6126 · 48 核):",
            "- **单帧光栅化 19–24 s**(960×720)⇒ 瓶颈在渲染器(程序化纹理/环境每次重算)",
            "- **并行渲帧**:`--workers 24` ⇒ 72 帧渲染段 **≈ 2 分钟**(串行 28 分钟 ⇒ **9×+ 加速**)",
            "- 加上 8 张机位图与合成 ⇒ **整组 ≈ 4–5 分钟**",
            "",
            "> ★ **诚实边界**:这些图由**自研光栅化器**(`cprime_raster`)按**空间快照**渲出,",
            ">   **不是**从 `animation.glb` 渲染出来的 ⇒ 几何与位姿**同源**、**渲染路径不同**",
            "> ⇒ **不要拿这些图判断 CAD/GLB 对不对**。",
            "> ★ 目前只有 laser-engraver 有渲染资产(机位表/材质/纹理/环境)⇒ 其余三台出不了图。",
            "> ★ 视频是**相机绕主体转**,不是设备运动 ⇒ 设备运动看 `animation.glb`。", "",
        ]))
    print("  ⇒ 目录:%s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
