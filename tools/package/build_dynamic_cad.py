#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**动态 CAD 交付包生成器** —— 一次跑完「真实仿真 ⇒ 带材质/色彩/细节的动态 CAD ⇒ 可见预览」。

★ **这个包是什么**：把**一次真实仿真**的帧，变成**能打开就播、且看得懂**的 CAD 交付物：
  - `animation.glb`   ⇒ **glTF 关键帧动画**（逐件 PBR 材质 + 逐件颜色 + 细节子几何）
  - `motion/pose_*.step` ⇒ **多姿态 STEP**（每帧一份装配，带颜色）
  - `motion/motion-manifest.json` ⇒ 帧 ⇄ 时间 ⇄ 位姿的对照表
  - `preview/frame_*.png` ⇒ **渲染器出的真实帧**（程序化材质上屏：木纹/拉丝/冲孔/螺纹）
  - `manifest.json` ⇒ **出处**：空间/映射表/信封的哈希、工具版本、各类计数
  - `README.md` ⇒ 人读的说明（含"哪些是视觉近似"的诚实边界）

★ **口径（重要）**：
  1. **位姿来自仿真**：帧位姿由 `mesh-export --envelope` 从**真实运行的信封**里取 ⇒
     ⇒ **动画里的位姿 == 仿真帧里的位姿 == CAD 装配里的位姿**（三者同源）。
  2. **材质属视觉层**(SP-55) ⇒ 颜色/PBR/细节**不进空间定义、不被物理函数读到**。
  3. **渲染帧是"另一次运行"**（`cprime_raster --state N` 自己跑内核）⇒
     ⇒ 与 CAD 的帧**同空间、同映射表、同确定性种子** ⇒ 可对齐，但**不是同一份信封**。

用法:
  python3 tools/package/build_dynamic_cad.py --space <space.json> --map <visual-map.json> \\
      --envelope <run.envelope.json> --out <输出目录> [--poses 6] [--frames 3] \\
      [--eye x,y,z] [--target x,y,z] [--up x,y,z]
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def extract_state_table(envelope_path):
    """★ 从信封的 snapshots 里抽**逐帧状态**（成员量）⇒ ⇒ 交付包因此带上"状态也在动"的证据。

    ★ **为什么要抽**：有的设备（热设备/流体）**几何根本不动** ⇒ 它的"动态"载体是**状态**
      （温度/流量/压力）⇒ ⇒ 只看位姿表会误判成"没在动" ⇒ ⇒ 这里把状态也落成表。
    ⇒ 抽的是**成员模式**的量（`mode=="member"`）⇒ 配对量（pair）另计。
    """
    try:
        with open(envelope_path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:
        return [], []
    snaps = ((doc.get("probes") or {}).get("snapshots")) or []
    frames = []
    for s in snaps:
        row = {}
        for blk in (s.get("blocks") or []):
            for e in blk:
                if not isinstance(e, dict):
                    continue
                # ★ **member 与 pair 都要取**（2026-12-13 实测踩到：只取 member ⇒
                #   漏掉了 `temp_rise`/`cross_heat`/`exhaust_margin` 这些**物理结果**
                #   ⇒ 表里只剩风机的两个常量 ⇒ 误判成"状态也没在动"）。
                mode = e.get("mode")
                if mode not in ("member", "pair"):
                    continue
                owner = e.get("owner") or e.get("target_id")
                name = e.get("name")
                if owner and name:
                    row["%s.%s%s" % (owner, "@" if mode == "pair" else "", name)] = e.get("value")
        frames.append({"step": s.get("step"), "time": s.get("time"), "values": row})
    # 哪些量**真的在变**（跨帧值不同）⇒ ⇒ 这是"状态在动"的判据
    changed = []
    if frames:
        keys = set()
        for f in frames:
            keys |= set(f["values"].keys())
        for k in sorted(keys):
            vals = [f["values"].get(k) for f in frames]
            if any(v is not None and vals[0] is not None and v != vals[0] for v in vals[1:]):
                changed.append(k)
    return frames, changed


def _repo_root(root):
    """仓库根 = **真仓**根(apps/ 是软链时,软链真身所在目录的上级)。

    ★ 为什么需要:两仓结构里 `/opt/simspace/apps` 是指向真仓 `apps/` 的软链
      ⇒ `ROOT` 与真仓里的文件**可以跨仓** ⇒ 相对路径必须相对**真仓根**算,
      否则落盘产物里会留下「../../simspace-root/...」这种换台机器就失效的路径。
    """
    apps = os.path.join(root, "apps")
    real_apps = os.path.realpath(apps)
    if real_apps != os.path.abspath(apps):
        return os.path.dirname(real_apps)
    return os.path.abspath(root)


def run(cmd, cwd=None):
    print("  $ " + " ".join(cmd))
    p = subprocess.run(cmd, cwd=cwd or ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout[-2000:])
        sys.stderr.write(p.stderr[-2000:])
        raise SystemExit("子命令失败(%d): %s" % (p.returncode, cmd[1] if len(cmd) > 1 else cmd[0]))
    return p.stdout


def envelope_has_snapshots(path):
    """信封里有没有 snapshots 探针 ⇒ 位姿表能否抽帧。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except Exception:
        return False
    probes = doc.get("probes") or {}
    return bool(probes.get("snapshots"))


def _record_policy(req, request_path):
    """取这份请求的 `record_policy`(快照采样口径)⇒ 内联定义优先,否则按 `definition_ref` 读文件。

    ★ 为什么要两种来源(2026-12-28 实测):请求有两种形态 ——
      **装配请求**(顶层内联 `definition`·仓里 `run/out/*.request.json` 与交付包里的那份)
      与 **薄覆盖请求**(`definition_ref` 指向 app 内的定义文件)
      ⇒ ⇒ 两边都要能读到 `settings/record_policy` ⇒ ⇒ 抽帧的步数才对得上采样口径。
    """
    d = req.get("definition")
    if isinstance(d, dict):
        pol = ((d.get("settings") or {}).get("record_policy"))
        if isinstance(pol, dict):
            return pol
    ref = req.get("definition_ref")
    if ref:
        # 请求在 `apps/<app>/…` ⇒ ref 相对 **app 目录** ⇒ 从路径里取出 app 名
        parts = os.path.abspath(request_path).split(os.sep)
        app = ""
        for i, seg in enumerate(parts):
            if seg == "apps" and i + 1 < len(parts):
                app = parts[i + 1]
                break
        if app:
            cand = os.path.join(ROOT, "apps", app, ref)
            if os.path.exists(cand):
                try:
                    with open(cand, encoding="utf-8") as fh:
                        dd = json.load(fh)
                    pol = ((dd.get("settings") or {}).get("record_policy"))
                    if isinstance(pol, dict):
                        return pol
                except Exception:
                    pass
    return {}


def ensure_snapshot_envelope(envelope, request, work):
    """★ 位姿表要的是**逐帧快照** ⇒ 信封里没有 snapshots 探针就**用请求重跑一份**。

    ★ 为什么需要：现成的运行信封是**判据用**的(只要结论，不要帧)
    ⇒ mesh-export 抽不出位姿 ⇒ ⇒ 这不是工具的毛病，是**信封的两种用途**不同。
    ⇒ ⇒ 这里按需补一份**带快照**的(同一请求 + 同一确定性 ⇒ 结果一致，只是多了帧记录)。
    """
    # ★ 2026-12-14:信封文件**可能根本不存在** —— envelope 是**派生件**(体积大、不进 git),
    #   交付包里只有 request ⇒ 工具必须能自己重跑一份;否则 README 里那条重建命令开箱即失效。
    if envelope and os.path.exists(envelope) and envelope_has_snapshots(envelope):
        return envelope
    if not request or not os.path.exists(request):
        raise SystemExit("信封里没有 snapshots 探针(或信封文件不存在)，且没给 --request 可重跑 ⇒ 抽不出位姿")
    if envelope and not os.path.exists(envelope):
        print(f"  · 信封文件不存在({envelope})⇒ 用请求重跑一份带快照的")
    else:
        print("  · 信封无 snapshots 探针 ⇒ 用请求重跑一份带快照的")
    with open(request, "r", encoding="utf-8") as f:
        req = json.load(f)
    probes = list(req.get("probes") or [])
    if "snapshots" not in probes:
        probes.append("snapshots")
    req["probes"] = probes
    # ★★ **步数必须与 `record_policy` 的采样口径对齐**(2026-12-28 实测撞到 ⇒ flap-plane 的预览帧出不来):
    #   内核的快照是**按 record_policy 采样**的 ⇒ `mode:"sampled"` + `sample_every:N`
    #   ⇒ ⇒ **只在 `step % N == 0` 的那一步**产快照 ⇒ ⇒ 请求步数 < N ⇒ ⇒ **一条快照都没有**
    #   (实测:flap-plane 的定义 `record_policy={mode:sampled, sample_every:32}`;预览跑 3 步 ⇒ 快照为空)
    #   ⇒ ⇒ 四台的定义是 `mode:"full"`(每步都产)⇒ ⇒ **它们的步数不需要动** ⇒ ⇒ 行为不变。
    #   ⇒ ⇒ 这里把**这份「抽帧专用」的重跑**的步数提到采样周期的整数倍。
    #   ⇒ ⇒ ★ 只影响**抽帧副本**(判定用的是原信封 ⇒ 判定结论不受影响)。
    _pol = _record_policy(req, request)
    if _pol.get("mode") == "sampled":
        _every = int(_pol.get("sample_every") or 0)
        _steps = int(req.get("steps") or 0)
        if _every > 0 and _steps < _every:
            req["steps"] = _every
            print("  · 快照重跑:步数 %d → %d(对齐 record_policy.sample_every=%d ⇒"
                  "否则内核**不产快照**,抽不出位姿)" % (_steps, _every, _every))
    snap_req = os.path.join(work, "snapshot.request.json")
    snap_env = os.path.join(work, "snapshot.envelope.json")
    with open(snap_req, "w", encoding="utf-8") as f:
        json.dump(req, f, ensure_ascii=False)
    # ★ 内核把信封**打到 stdout**(不落文件)⇒ 捕获下来自己写。
    out = run([os.path.join(ROOT, "kernel-rs/target/release/simspace-kernel"),
               "--request", snap_req, "--envelope"])
    try:
        doc = json.loads(out)
    except Exception:
        # 有些版本会先打别的行 ⇒ 取第一个能解析成对象的大括号块
        i = out.find("{")
        doc = json.loads(out[i:])
    with open(snap_env, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    if not (doc.get("probes") or {}).get("snapshots"):
        raise SystemExit("重跑后仍没有 snapshots 探针 ⇒ 抽不出位姿")
    return snap_env


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--space", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--envelope", required=True)
    ap.add_argument("--request", default="", help="请求文件(信封无 snapshots 探针时用它重跑)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--poses", type=int, default=6)
    ap.add_argument("--pose-stride", type=int, default=8000)
    ap.add_argument("--frames", type=int, default=3)
    ap.add_argument("--eye", default="")
    ap.add_argument("--target", default="")
    ap.add_argument("--up", default="")
    ap.add_argument("--motion-expected", default="auto",
                    choices=("auto", "geometry", "state", "none"),
                    help="本 app 的『动』的载体：几何 / 状态 / 无（无时间演化）")
    ap.add_argument("--motion-why", default="",
                    help="motion-expected=none 时的理由 ⇒ 必须是该 app 自己声明里的原话")
    ap.add_argument("--texture", default="auto")
    ap.add_argument("--shading", default="lambert")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    work = os.path.join(out, "_work")
    motion = os.path.join(out, "motion")
    preview = os.path.join(out, "preview")
    for d in (out, work, motion, preview):
        os.makedirs(d, exist_ok=True)

    print("== 动态 CAD 交付包 ==")
    envelope = ensure_snapshot_envelope(args.envelope, args.request, work)
    # ---- ① 网格 + 位姿表（从真实信封取位姿）----
    mesh_dir = os.path.join(work, "mesh")
    asm_dir = os.path.join(work, "asm")
    pose_dir = os.path.join(work, "poses")
    run([os.path.join(ROOT, "kernel-rs/target/release/mesh-export"),
         "--space", args.space, "--map", args.map, "--envelope", envelope,
         "--out", mesh_dir, "--assembly-out", asm_dir,
         "--poses", str(args.poses), "--pose-stride", str(args.pose_stride),
         "--poses-out", pose_dir])

    # ---- ② 多姿态 STEP（带颜色）----
    run([sys.executable, os.path.join(ROOT, "tools/package/pose_step.py"),
         "--tree", os.path.join(asm_dir, "csg-tree.json"), "--poses", pose_dir,
         "--assembly", os.path.join(asm_dir, "assembly.step"), "--out", motion])

    # ---- ③ GLB 关键帧动画（材质/色彩/细节）----
    glb_path = os.path.join(out, "animation.glb")
    run([sys.executable, os.path.join(ROOT, "tools/package/pose_glb.py"),
         "--meshes", mesh_dir, "--poses", pose_dir, "--out", glb_path,
         "--map", args.map])

    # ★ **几何有没有真的动**：逐位姿比成员的世界中心/旋转 ⇒ ⇒ 不动就是不动（不装有动）
    poses_geometry_moved = False
    _pose_files = sorted(f for f in os.listdir(pose_dir) if f.startswith("pose_")
                         and f.endswith(".json"))
    if len(_pose_files) >= 2:
        def _centers(path):
            with open(path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            out = {}
            def _norm(v):
                # ★ **标量与向量都要能归一**（实测 accumulated_rot_deg 是标量
                #   ⇒ 直接 tuple() 会抛异常 ⇒ 被 except 吞掉 ⇒ 误判成"在动"）
                if v is None:
                    return ()
                if isinstance(v, (int, float)):
                    return (float(v),)
                try:
                    return tuple(float(x) for x in v)
                except TypeError:
                    return (str(v),)
            for r in (doc.get("rows") or []):
                out[r.get("member_id")] = (_norm(r.get("world_center_mm")),
                                           _norm(r.get("accumulated_rot_deg")))
            return out
        try:
            c0 = _centers(os.path.join(pose_dir, _pose_files[0]))
            for fn in _pose_files[1:]:
                if _centers(os.path.join(pose_dir, fn)) != c0:
                    poses_geometry_moved = True
                    break
        except Exception:
            poses_geometry_moved = True  # 读不出来 ⇒ 不判定为"不动"（保守 ⇒ 会红）

    # ---- ④ 渲染真实帧 → PNG ----
    render_dir = os.path.join(work, "render")
    cmd = [os.path.join(ROOT, "kernel-rs/target/release/cprime_raster"),
           "--space", args.space, "--map", args.map,
           "--state", str(args.frames), "--out", render_dir,
           "--texture", args.texture, "--shading", args.shading]
    if args.eye:
        cmd += ["--eye", args.eye]
    if args.target:
        cmd += ["--target", args.target]
    if args.up:
        cmd += ["--up", args.up]
    run(cmd)
    rman = json.load(open(os.path.join(render_dir, "manifest.json"), encoding="utf-8"))
    # ★ M8d:**把渲染器自己的 manifest 放进交付包** ⇒ 跨通道对账门禁可以直接拿
    #   **渲染器的真实输出**(parts[].offset/anchor 折算后的件中心偏移)当第二实现,
    #   而不是从 visual-map 复刻渲染公式(复刻 = 可能复刻同一个误解 ⇒ 自证力弱)。
    #   诚实边界:渲染 manifest 是**视觉层**数据 ⇒ 它自己可能就错 ⇒ 这道门禁只保证
    #   「两通道不打架」,不保证「渲染那边对」。
    render_sub = os.path.join(out, "render")
    os.makedirs(render_sub, exist_ok=True)
    render_manifest_path = os.path.join(render_sub, "manifest.json")
    shutil.copyfile(os.path.join(render_dir, "manifest.json"), render_manifest_path)
    cam = (rman.get("camera") or {})
    res = (cam.get("resolution_x_px", 1600), cam.get("resolution_y_px", 1200))
    pngs = []
    for fr in rman.get("frames") or []:
        raw = os.path.join(render_dir, fr["rgb_file"])
        png = os.path.join(preview, "frame_%05d.png" % fr["frame_id"])
        run([sys.executable, os.path.join(ROOT, "tools/package/raw_to_png.py"),
             "--raw", raw, "--out", png, "--width", str(res[0]), "--height", str(res[1])])
        pngs.append(os.path.basename(png))

    # ---- ⑥ 出处清单 ----
    motion_man = json.load(open(os.path.join(motion, "motion-manifest.json"), encoding="utf-8"))
    gltf_stats = {}
    with open(glb_path, "rb") as f:
        import struct
        data = f.read()
    off = 12
    while off < len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        if ctype == 0x4E4F534A:
            gltf_stats = json.loads(data[off + 8:off + 8 + clen].decode("utf-8"))
            break
        off += 8 + clen
    state_frames, state_changed = extract_state_table(envelope)
    # ★ **"动"的载体是按 app 判定的**：几何（位姿/旋转）/ 状态（温度/流量/力）/ 无
    #   ⇒ 判"无"时**必须给理由**，且理由必须是**该 app 自己声明里的原话**
    #   （否则 = 编个理由把门禁哄过去 ⇒ 不许）。
    motion_info = {
        "expected": args.motion_expected,
        "geometry": bool(poses_geometry_moved),
        "state": bool(state_changed),
        "why": args.motion_why,
    }
    if args.motion_expected == "auto":
        motion_info["expected"] = ("geometry" if motion_info["geometry"]
                                   else ("state" if motion_info["state"] else "none"))
    if motion_info["expected"] == "none" and not args.motion_why.strip():
        raise SystemExit("motion-expected=none ⇒ 必须给 --motion-why"
                         "（且该理由要能在该 app 的 fidelity 声明里找到 ⇒ 不许编）")
    # ★ manifest 是**给人看的摘要** ⇒ 逐帧状态表在步数很大时会把 manifest 撑到几十 MB
    #   （laser: 30000 步 ⇒ 47 MB）⇒ ⇒ **采样入册**并**逐字声明采样口径**
    #   ⇒ 不静默丢数据：总量/保留数/规则都写在 manifest 里
    TABLE_CAP = 64
    total_frames = len(state_frames)
    if total_frames <= TABLE_CAP:
        kept_frames = list(state_frames)
    else:
        idx = sorted(set([0, total_frames - 1]
                          + [round(i * (total_frames - 1) / (TABLE_CAP - 1)) for i in range(TABLE_CAP)]))
        kept_frames = [state_frames[i] for i in idx]
    table_sampling = {
        "total_frames": total_frames,
        "kept_frames": len(kept_frames),
        "rule": "首帧+末帧+等距采样(上限 %d 帧)" % TABLE_CAP,
        "why": "manifest 是摘要 ⇒ 逐帧全表会把 manifest 撑到几十 MB"
               " ⇒ 采样入册并声明口径(全表可由 request+space 确定性重跑复现)",
    }
    manifest = {
        "format": "simspace-dynamic-cad/1.0",
        "app": os.path.basename(os.path.dirname(os.path.dirname(os.path.abspath(args.space)))),
        "contents": {
            "animation_glb": os.path.relpath(glb_path, out),
            "motion_dir": "motion/",
            "preview_dir": "preview/",
            "render_manifest": "render/manifest.json",
            "poses": len(motion_man.get("poses") or []),
            "preview_frames": pngs,
        },
        "motion": motion_info,
        "state": {
            "frames": total_frames,
            "changed_quantities": state_changed[:40],
            "changed_count": len(state_changed),
            "note": "逐帧成员状态（热/流/力等）⇒ 几何不动时**它就是动的地方**",
            "table_sampling": table_sampling,
            "table": [{"step": f["step"], "time": f["time"],
                       "values": {k: f["values"][k] for k in list(f["values"])[:40]}}
                      for f in kept_frames],
        },
        "glb": {
            "members": len(gltf_stats.get("extras", {}).get("members") or []),
            "materials": len(gltf_stats.get("materials") or []),
            "detail_nodes": gltf_stats.get("extras", {}).get("detail_nodes"),
            "nodes": len(gltf_stats.get("nodes") or []),
            "meshes": len(gltf_stats.get("meshes") or []),
            "animations": len(gltf_stats.get("animations") or []),
        },
        "provenance": {
            "space": {"path": args.space, "sha256": sha256(args.space)},
            "visual_map": {"path": args.map, "sha256": sha256(args.map)},
            # ★ 2026-12-14:信封可能**根本不存在**(它是派生件)⇒ 实际用的是「由 request 重跑出来的那份」。
            #   出处锚点必须指向**入库的 request**(稳定),而不是临时信封(_work 构建后自删)。
            "envelope": {
                "requested_path": args.envelope,
                "requested_exists": os.path.exists(args.envelope),
                "path": envelope,
                "sha256": sha256(envelope),
                "regenerated_from_request": not os.path.exists(args.envelope),
            },
            "envelope_used_for_poses": {"path": envelope, "sha256": sha256(envelope)},
            "request": ({"path": args.request, "sha256": sha256(args.request)}
                        if args.request and os.path.exists(args.request) else None),
            "renderer_definition_hash": (rman.get("provenance") or {}).get("definition_hash"),
            "renderer_seed": (rman.get("renderer") or {}).get("seed"),
            "tools": ["kernel-rs/target/release/mesh-export",
                      "tools/package/pose_step.py",
                      "tools/package/pose_glb.py",
                      "kernel-rs/target/release/cprime_raster",
                      "tools/package/raw_to_png.py",
                      "tools/validate/check_cad_material.py"],
        },
        "honest_notes": [
            "★ **「动」有两种载体**：几何（位姿/旋转）或**状态**（温度/流量/力）⇒ ⇒ "
            "本包两者都落表 ⇒ 机检分别判 ⇒ 不把「几何没动」当成「没在动」。",
            "材质/颜色/细节属**视觉层**(SP-55)⇒ 不进空间定义、不被物理函数读到。",
            "预览帧是渲染器**另跑一次**内核得到的(同空间/同映射表/同种子)⇒ 与 CAD 的帧可对齐但不是同一份信封。",
            "机检口径：材质存在 · 颜色≥2 种 · PBR≥2 组 · 细节子节点>0 · translation 通道在动 · STEP 带 COLOUR_RGB。",
            "★ manifest 里的逐帧状态表是**采样**的(总量/保留数/规则见 state.table_sampling)"
            " ⇒ 抽样不静默丢数据：全表可由 request+space 确定性重跑复现。",
        ],
    }
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    # ---- ⑤ 机检（材质/色彩/细节/在动）⇒ 先落 manifest（机检要读状态表）----
    check = run([sys.executable, os.path.join(ROOT, "tools/validate/check_cad_material.py"),
                 "--glb", glb_path,
                 "--step", os.path.join(motion, "pose_00000.step"),
                 "--map", args.map,
                 "--manifest", os.path.join(out, "manifest.json")])
    if "全绿" not in check:
        raise SystemExit("材质/色彩/细节机检没过 ⇒ 不出包")


    regen_cmd = " ".join([
        "python3 tools/package/build_dynamic_cad.py",
        "--space %s" % args.space,
        "--map %s" % args.map,
        "--envelope %s" % args.envelope,
        "--request %s" % args.request,
        # 路径一律相对**仓库根**算(纪律: 落盘产物不许混进运行机的相对路径)
        #   ★ 坑:ROOT(/opt/simspace)与 out(真仓路径)可以**跨仓**(apps/ 是软链)
        #     ⇒ 直接 relpath(out, ROOT) 会写出「../../simspace-root/...」这种换台机器就失效的路径
        #   ⇒ 解法:先认准「apps/ 软链指向哪里」⇒ 那个目录的上级就是**真仓根**
        "--out %s" % os.path.relpath(os.path.realpath(out), _repo_root(ROOT)),
        "--poses %d" % args.poses,
        "--frames %d" % args.frames,
    ] + (["--motion-expected %s" % args.motion_expected] if args.motion_expected else [])
      + (["--motion-why \"%s\"" % args.motion_why] if args.motion_why else []))

    readme = """# 动态 CAD 交付包（%s）

**这是从一次真实仿真导出的、带材质/色彩/细节的动态 CAD。**

## 里面有什么

| 文件 | 是什么 | 怎么用 |
|---|---|---|
| `animation.glb` | **glTF 关键帧动画**：逐件 PBR 材质 + 逐件颜色 + %s 个细节子几何 | 任何看图器/浏览器打开即播 |
| `motion/pose_*.step` | **多姿态 STEP**：每帧一份装配（带颜色） | CAD 里逐帧看运动 |
| `motion/motion-manifest.json` | 帧 ⇄ 时间 ⇄ 位姿对照表 | 核对"动画里的位姿 == 仿真帧里的位姿" |
| `preview/frame_*.png` | **渲染器出的真实帧**（程序化材质上屏：木纹/拉丝/冲孔/螺纹） | 直接看 |
| `render/manifest.json` | **渲染器自己的输出清单**（逐件 `offset`/`anchor`/`size` + 相机 + 帧表） | 跨通道对账：拿它当**第二实现**核 CAD 的位置 |
| `manifest.json` | **出处**：空间/映射表/信封的 sha256、工具清单、各类计数 | 核对这份东西是从哪来的 |

## 怎么重新生成

`motion/pose_*.step` 是**派生件**（体积大 ⇒ 不进 git）⇒ 用同一条命令可确定性重建：

```
%s
```

## 诚实边界

%s
""" % (
        manifest["app"],
        manifest["glb"]["detail_nodes"],
        regen_cmd,
        "\n".join("- " + n for n in manifest["honest_notes"]),
    )
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)

    shutil.rmtree(work, ignore_errors=True)
    print("== 交付包完成 ==")
    print("  %s" % out)
    print("  GLB: 成员 %d · 材质 %d · 细节 %s · 位姿 %d 帧 · 预览 %d 张"
          % (manifest["glb"]["members"], manifest["glb"]["materials"],
             manifest["glb"]["detail_nodes"], manifest["contents"]["poses"],
             len(pngs)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
