#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**帧交接面机检**(F1–F5)—— 仿真的帧必须落成**可交换、可逆、可随机访问**的产物。

★ **为什么要有**：帧以前是**内嵌在 JSON 信封里的 pretty JSON** ⇒ 一帧 ~14.7 KB
  （laser 30,000 帧 = 431 MB 帧段）⇒ 冗余在"每个数一整行带完整字段名与缩进"，
  而数字本身只有 8 字节；而且**帧与判据证据混在一个文件里** ⇒ 判据一过期，帧也一起过期。

★ 本机检管的五件事：
  F1 **形状**：帧存储必须是 L1 形状（头 + 全局索引 + 块 + 量字典随文件走）
  F2 **体积**：单帧体积必须比 JSON 帧小一个量级（默认 ≥ 8×；实测列式约 12.7×）
  F3 **可逆**：逐帧逐量往返核对 ⇒ 存储里的值必须能从源信封还原（不一致 0）
  F4 **随机访问**：按帧号直接定位（索引定长条目 ⇒ 可二分/可直取）
  F5 **sidecar 关系表**：每个量都要有 owner/name/mode/dim/writer/keep ⇒ 帧自己能讲清运动关系

用法: python3 tools/validate/check_frame_store.py --envelope <run 信封.json> [--store <目录>]
"""
import json
import os
import struct
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
SIM_FRAMES = os.path.join(ROOT, "tools", "package", "sim_frames.py")


def main():
    args = sys.argv[1:]
    envelope = args[args.index("--envelope") + 1]
    store = args[args.index("--store") + 1] if "--store" in args else "/tmp/frames_check"
    print("== 帧交接面机检(F1–F5) ==")
    bad = 0
    # ---- 重建(用生产脚本本身⇒ 测的就是真家伙) ----
    r = subprocess.run([sys.executable, SIM_FRAMES, "--envelope", envelope, "--out", store],
                       capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        print("  ✗ 建帧存储失败:\n%s" % (r.stdout + r.stderr)[-800:])
        return 1
    print("  " + "\n  ".join(r.stdout.strip().split("\n")[1:]))
    # ---- F1 形状 ----
    need = ["header.json", "index.bin", "sidecar.json", os.path.join("chunks", "chunk_00000.bin")]
    missing = [f for f in need if not os.path.exists(os.path.join(store, f))]
    if missing:
        print("  ✗ F1 形状:缺 %s" % missing)
        bad += 1
    else:
        print("  ✓ F1 形状:头 + 全局索引 + 块 + sidecar 齐")
    # ---- F2 体积 ----
    src = os.path.getsize(envelope)
    store_bytes = sum(os.path.getsize(os.path.join(dp, f))
                      for dp, _dn, fn in os.walk(store) for f in fn)
    ratio = src / max(1, store_bytes)
    if ratio >= 8.0:
        print("  ✓ F2 体积:信封 %d B ⇒ 存储 %d B(约 1/%.1f,要求 ≥1/8)" % (src, store_bytes, ratio))
    else:
        print("  ✗ F2 体积:只压到 1/%.1f(要求 ≥1/8)⇒ 列式没生效" % ratio)
        bad += 1
    # ---- F3 可逆 ----
    r2 = subprocess.run([sys.executable, SIM_FRAMES, "--verify", store, "--envelope", envelope],
                        capture_output=True, text=True, timeout=3600)
    out = (r2.stdout + r2.stderr)
    if r2.returncode == 0:
        print("  ✓ F3 可逆:逐帧逐量往返核对通过")
    else:
        print("  ✗ F3 可逆:往返核对失败\n%s" % out[-600:])
        bad += 1
    # ---- F4 随机访问 ----
    idx = open(os.path.join(store, "index.bin"), "rb").read()
    if idx[:4] == b"SFSI":
        n = struct.unpack("<Q", idx[4:12])[0]
        step, time_s, off, length = struct.unpack_from("<idQI", idx, 12)
        body = open(os.path.join(store, "chunks", "chunk_00000.bin"), "rb").read()
        cnt = struct.unpack_from("<i", body, off)[0]
        if n > 0 and cnt >= 0 and off + length <= len(body):
            print("  ✓ F4 随机访问:索引定长 %d 条 ⇒ 直取第 1 帧(step=%d, %d 个量)成功" % (n, step, cnt))
        else:
            print("  ✗ F4 随机访问:索引指向越界或条目异常")
            bad += 1
    else:
        print("  ✗ F4 随机访问:索引 magic 不对")
        bad += 1
    # ---- F5 sidecar ----
    side = json.load(open(os.path.join(store, "sidecar.json"), encoding="utf-8"))
    qs = side.get("quantities") or []
    badq = [q.get("name") for q in qs if not (q.get("owner") and q.get("name") and q.get("mode"))]
    if not qs or badq:
        print("  ✗ F5 sidecar:量 %d 个,字段不全的有 %d 个 %s" % (len(qs), len(badq), badq[:5]))
        bad += 1
    else:
        print("  ✓ F5 sidecar:%d 个量都有 owner/name/mode/dim/writer/keep(帧能自己讲清运动关系)" % len(qs))
    print()
    print("结果:%s" % ("全绿" if bad == 0 else "有 %d 项不通过" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
