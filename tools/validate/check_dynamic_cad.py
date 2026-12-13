#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**动态 CAD 产物机检 D1–D5** —— 多姿态 STEP 与 GLB 关键帧动画**真的产出、且真的在动**。

★ **为什么要有**：动态 CAD 这一条目标(§③)的产物是「随仿真走」的装配：
  - **多姿态 STEP**：每个位姿一份装配 STEP（几何共享、位姿随帧变）⇒ 可在 CAD 里逐帧看；
  - **GLB 关键帧动画**：一个文档里直接播（通用 3D 侧的标准答案）。
  ★ **口径**：本机检只判**产物形态与自洽**（数量/头/体积/互不相同/动画通道存在），
    **不判**"动得对不对"——位姿对不对由 `tools/validate/check_cad_pose.py`（P1–P4）负责。
    ⇒ 两件事分开判，别混。

用法: python3 tools/validate/check_dynamic_cad.py --steps <多姿态STEP目录> --glb <动画.glb> [--min-poses N]
退出码: 0 全绿 · 1 有红项
"""
import glob
import hashlib
import json
import os
import struct
import sys


def fail(msg):
    print("      ✗ " + msg)
    return 1


def ok(msg):
    print("      ✓ " + msg)
    return 0


def check_steps(steps_dir, min_poses):
    bad = 0
    files = sorted(glob.glob(os.path.join(steps_dir, "pose_*.step")))
    if len(files) < min_poses:
        bad += fail("多姿态 STEP 只有 %d 份(< %d)⇒ 位姿链没走通" % (len(files), min_poses))
    else:
        bad += ok("多姿态 STEP %d 份(≥ %d)" % (len(files), min_poses))
    digests = {}
    for f in files:
        data = open(f, "rb").read()
        if not data.startswith(b"ISO-10303-21"):
            bad += fail("%s 不是合法 STEP 头(ISO-10303-21)" % os.path.basename(f))
            continue
        if len(data) < 1024:
            bad += fail("%s 体积 %dB < 1KB ⇒ 装配没真写进去" % (os.path.basename(f), len(data)))
            continue
        digests[f] = hashlib.sha256(data).hexdigest()
    if len(digests) >= 2 and len(set(digests.values())) < len(digests):
        bad += fail("多姿态 STEP 内容**完全相同** ⇒ 位姿没被写进几何(只是复制了文件)")
    elif len(digests) >= 2:
        bad += ok("各姿态 STEP 内容互不相同 ⇒ 位姿确实写进了装配")
    return bad


def check_glb(path):
    bad = 0
    if not os.path.exists(path):
        return fail("GLB 不存在:%s" % path)
    data = open(path, "rb").read()
    if len(data) < 20:
        return fail("GLB 太短:%dB" % len(data))
    magic, version, total = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF":
        bad += fail("GLB 头不是 'glTF'(实际 %r)" % magic)
    if version != 2:
        bad += fail("GLB 版本 %d ≠ 2" % version)
    if total != len(data):
        bad += fail("GLB 长度字段 %d ≠ 实际 %d" % (total, len(data)))
    # ---- JSON chunk ----
    anims, nodes = [], 0
    off = 12
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<II", data, off)
        off += 8
        if ctype == 0x4E4F534A:      # 'JSON'
            j = json.loads(data[off:off + clen].decode("utf-8"))
            anims = j.get("animations") or []
            nodes = len(j.get("nodes") or [])
        off += clen
    if not anims:
        bad += fail("GLB 里没有 animations ⇒ 不是动画(只是静态模型)")
    else:
        ch = sum(len(a.get("channels") or []) for a in anims)
        if ch <= 0:
            bad += fail("GLB 动画没有 channel ⇒ 播不动")
        else:
            bad += ok("GLB 动画 %d 条 / channel %d 个 / 节点 %d 个" % (len(anims), ch, nodes))
    if nodes <= 0:
        bad += fail("GLB 没有节点")
    return bad


def main():
    args = sys.argv[1:]
    steps_dir = args[args.index("--steps") + 1]
    glb = args[args.index("--glb") + 1]
    min_poses = int(args[args.index("--min-poses") + 1]) if "--min-poses" in args else 2
    print("== 动态 CAD 产物 · 多姿态 STEP/GLB ==")
    bad = check_steps(steps_dir, min_poses)
    bad += check_glb(glb)
    print("\n结果:%s" % ("全绿" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
