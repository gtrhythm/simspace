#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**CAD 位姿与仿真一致性**(P1–P4)—— 装配的位姿必须**真的**来自 Run 的量。

★ **为什么要有**：CAD 装配此前可以"长得对、但不动"——laser 空间的 `geometry.placement.read`
  绑定数为 0 ⇒ 装配是静态的；帧在跑、CAD 不跟 ⇒ **两边说的不是同一件事**。
  ⇒ 这条机检要求：**CAD 末帧位姿 == 仿真末帧的量**（逐成员、逐绑定核对）。

★ **口径**：
  P1 **绑定存在**：空间里必须有 `geometry.placement.read` + `geometry.placement.op` 的成员
  P2 **位姿确实随帧变**：多姿态位姿表里，同一成员的位姿必须**不止一个值**（否则等于静态）
  P3 **末帧一致**：末帧位姿的**关节量**（累计角 - 父链累计角）必须等于**帧里那个量**的值
  P4 **能力诚实**：绑定里若出现**当前实现不支持**的操作（如 translate-*）⇒ 必须**显式报告**
     （不许静默当成通过；实测 mesh-export 的 `solve()` 只实现了 rotate-*，translate-* 会回落成绕 z 旋转）

用法: python3 tools/validate/check_cad_pose.py --space <空间.json> --poses <位姿表目录>
                                        [--frames <帧存储目录>] [--envelope <run 信封.json>]
"""
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")


def main():
    args = sys.argv[1:]
    space_path = args[args.index("--space") + 1]
    poses_dir = args[args.index("--poses") + 1]
    frames_dir = args[args.index("--frames") + 1] if "--frames" in args else None
    envelope = args[args.index("--envelope") + 1] if "--envelope" in args else None
    print("== CAD 位姿与仿真一致性(P1–P4) ==")
    bad = 0
    space = json.load(open(space_path, encoding="utf-8"))
    # ---- 绑定表：成员 → (读哪个量, 操作) ----
    binds = {}
    for mem in space.get("members", []):
        a = mem.get("attrs") or {}
        r = a.get("geometry.placement.read")
        o = a.get("geometry.placement.op")
        if r and o:
            binds[mem["id"]] = (r.get("value"), o.get("value"))
    if not binds:
        print("  ✗ P1 绑定存在:空间里**没有任何** geometry.placement.read 绑定 ⇒ CAD 位姿与仿真无关")
        return 1
    print("  ✓ P1 绑定存在:%d 个成员有位姿绑定" % len(binds))
    # ---- 位姿表 ----
    files = sorted(f for f in os.listdir(poses_dir) if f.startswith("pose_") and f.endswith(".json"))
    if not files:
        print("  ✗ P2 位姿表目录里没有 pose_*.json")
        return 1
    poses = [json.load(open(os.path.join(poses_dir, f), encoding="utf-8")) for f in files]
    # ---- P2 位姿随帧变 ----
    varying = []
    for mid in binds:
        vals = set()
        for p in poses:
            row = next((r for r in p["rows"] if r["member_id"] == mid), None)
            if row:
                vals.add((tuple(row["world_center_mm"]), round(row["accumulated_rot_deg"], 9)))
        if len(vals) > 1:
            varying.append(mid)
    if varying:
        print("  ✓ P2 位姿确实随帧变:%d 个成员(%s)" % (len(varying), ", ".join(varying[:5])))
    else:
        print("  ✗ P2 位姿随帧变:**所有绑定成员的位姿都不变** ⇒ CAD 仍是静态的")
        bad += 1
    # ---- 帧里的值 ----
    frame_vals = {}
    frame_vals_first = {}
    if frames_dir and os.path.exists(os.path.join(frames_dir, "header.json")):
        hdr = json.load(open(os.path.join(frames_dir, "header.json"), encoding="utf-8"))
        qmap = {(q["owner"], q["name"], q["mode"]): q["id"] for q in hdr["quantities"]}
        body = open(os.path.join(frames_dir, "chunks", "chunk_00000.bin"), "rb").read()
        idx = open(os.path.join(frames_dir, "index.bin"), "rb").read()
        import struct
        n = struct.unpack_from("<Q", idx, 4)[0]
        step, time_s, off, length = struct.unpack_from("<idQI", idx, 12 + (n - 1) * 24)
        cnt = struct.unpack_from("<i", body, off)[0]
        o = off + 4
        for _ in range(cnt):
            qid = struct.unpack_from("<I", body, o)[0]
            v = struct.unpack_from("<d", body, o + 4)[0]
            frame_vals[qid] = v
            o += 12
        frame_vals["__step__"] = step
        # ★ 首帧也要读:平移量是**帧间差值** ⇒ 位姿差必须等于「末帧值 - 首帧值」
        s0, t0, off0, _l0 = struct.unpack_from("<idQI", idx, 12)
        cnt0 = struct.unpack_from("<i", body, off0)[0]
        o0 = off0 + 4
        for _ in range(cnt0):
            qid = struct.unpack_from("<I", body, o0)[0]
            v = struct.unpack_from("<d", body, o0 + 4)[0]
            frame_vals_first[qid] = v
            o0 += 12
        frame_vals_first["__step__"] = s0
    elif envelope:
        print("  · 未给帧存储 ⇒ P3 只能核'位姿随帧变'(末帧值比对跳过)")
    # ---- P3 末帧一致 ----
    checked = 0
    if frame_vals:
        hdr_q = {}
        if frames_dir:
            hdr = json.load(open(os.path.join(frames_dir, "header.json"), encoding="utf-8"))
            for q in hdr["quantities"]:
                hdr_q[q["id"]] = q
        last_pose = poses[-1]
        prow = {r["member_id"]: r for r in last_pose["rows"]}
        for mid, (read, op) in binds.items():
            m = re.match(r"^(.+)@(\w+):(.+)$", read or "")
            if not m:
                print("  ✗ P3 绑定格式不对:%s ⇒ %r" % (mid, read))
                bad += 1
                continue
            qname, qmode, owner = m.groups()
            if op.startswith("translate-"):
                # 平移类:关节量直接加到世界中心(沿指定轴)⇒ 核 world_center 的差值
                qid = None
                for qid_c, q in (hdr_q or {}).items():
                    if q["name"] == qname and q["mode"] == qmode and q["owner"] == owner:
                        qid = qid_c
                        break
                if qid is None or qid not in frame_vals:
                    print("  ✗ P3 %s:帧里找不到量 %s" % (mid, read))
                    bad += 1
                    continue
                want = frame_vals[qid]
                got = prow.get(mid, {}).get("world_center_mm")
                if got is None:
                    print("  ✗ P3 %s:末帧位姿表里没有这个成员" % mid)
                    bad += 1
                    continue
                ax = {"x": 0, "y": 1, "z": 2}.get(op.split("-", 1)[1], 0)
                # ★ 平移量 = **末帧世界中心 - 首帧世界中心**(世界中心含布局偏移 ⇒ 只能比差值)
                first = poses[0]
                frow = {r["member_id"]: r for r in first["rows"]}
                base = frow.get(mid, {}).get("world_center_mm")
                delta = (got[ax] - base[ax]) if (base and got) else None
                w0 = frame_vals_first.get(qid)
                want_delta = (want - w0) if w0 is not None else want
                if delta is None or abs(delta - want_delta * 1000.0) > max(1e-6, abs(want_delta) * 1000.0 * 1e-6):
                    print("  ✗ P3 %s:末帧 %s 位移 %s mm ≠ 仿真值 %s m"
                          % (mid, op, delta, want_delta))
                    bad += 1
                else:
                    checked += 1
                continue
            qid = None
            for qid_c, q in (hdr_q or {}).items():
                if q["name"] == qname and q["mode"] == qmode and q["owner"] == owner:
                    qid = qid_c
                    break
            if qid is None or qid not in frame_vals:
                print("  ✗ P3 %s:帧里找不到量 %s" % (mid, read))
                bad += 1
                continue
            want = frame_vals[qid]
            got = prow.get(mid, {}).get("accumulated_rot_deg")
            if got is None:
                print("  ✗ P3 %s:末帧位姿表里没有这个成员" % mid)
                bad += 1
                continue
            # 关节量 = 累计角 - 父链累计角(父累计角从位姿表里取不到 ⇒ 用同帧其它成员的父)
            parent = None
            for r in last_pose["rows"]:
                if r["member_id"] == mid:
                    parent = r.get("parent")
            # 位姿表没有 parent 字段 ⇒ 用空间里的 placement 树找父
            for mem in space.get("members", []):
                if mem["id"] == mid:
                    pl = (mem.get("attrs") or {}).get("geometry.placement") or {}
                    pv = pl.get("value") if isinstance(pl, dict) else None
                    parent = (pv or {}).get("parent") if isinstance(pv, dict) else None
            parent_rot = prow.get(parent, {}).get("accumulated_rot_deg", 0.0) if parent else 0.0
            joint_got = got - parent_rot
            if abs(joint_got - want) > max(1e-9, abs(want) * 1e-6):
                print("  ✗ P3 %s:末帧关节量 %s ≠ 仿真值 %s(单位:度)" % (mid, joint_got, want))
                bad += 1
            else:
                checked += 1
    if checked:
        print("  ✓ P3 末帧一致:%d 个成员的 CAD 关节量 == 仿真末帧值" % checked)
    # ---- P4 能力诚实 ----
    # ★ 已实现的操作集:rotate-*(关节角)与 translate-*(关节位移)
    #   ⇒ translate-* 已于本轮在 mesh-export 的 solve() 里实现(此前会回落成绕 z 旋转)
    IMPLEMENTED = ("rotate-", "translate-")
    unsupported = sorted({mid for mid, (_r, op) in binds.items()
                          if not op.startswith(IMPLEMENTED)})
    if unsupported:
        print("  ! P4 能力诚实:%d 个成员用了**当前未实现**的操作(translate-*)⇒ 这些绑定**不会产生位移**"
              " ⇒ %s" % (len(unsupported), ", ".join(unsupported)))
        print("      (mesh-export 的 solve() 只实现了 rotate-*;translate-* 会回落成绕 z 旋转 ⇒ 已登记为缺口)")
    else:
        print("  ✓ P4 能力诚实:所有绑定都在已实现的操作集内")
    # ---- P5 GLB 动画的末帧 == 位姿表的末帧(三方同源:GLB ⇔ 位姿表 ⇔ 仿真帧) ----
    glb_path = args[args.index("--glb") + 1] if "--glb" in args else None
    if glb_path:
        import struct as _st
        blob = open(glb_path, "rb").read()
        jlen, _jtype = _st.unpack_from("<II", blob, 12)
        gltf = json.loads(blob[20:20 + jlen].decode("utf-8"))
        bin_base = 20 + jlen + 8
        anim = (gltf.get("animations") or [{}])[0]
        samplers = anim.get("samplers", [])
        nodes = gltf.get("nodes", [])
        last_pose = poses[-1]
        prow = {r["member_id"]: r for r in last_pose["rows"]}
        gchecked = 0
        for ch in anim.get("channels", []):
            if ch["target"]["path"] != "translation":
                continue
            ni = ch["target"]["node"]
            s = samplers[ch["sampler"]]
            acc = gltf["accessors"][s["output"]]
            bv = gltf["bufferViews"][acc["bufferView"]]
            base = bin_base + bv.get("byteOffset", 0)
            k = acc["count"] - 1
            got = _st.unpack_from("<3f", blob, base + k * 12)
            name = nodes[ni].get("name")
            want = prow.get(name, {}).get("world_center_mm")
            if not want:
                continue
            if any(abs(got[i] - want[i] / 1000.0) > 1e-6 for i in range(3)):
                print("  ✗ P5 %s:GLB 末帧位置 %s ≠ 位姿表 %s" % (name, list(got), want))
                bad += 1
            else:
                gchecked += 1
        if gchecked:
            print("  ✓ P5 GLB 动画末帧与位姿表**逐成员一致**(%d 个)⇒ GLB ⇔ 位姿表 ⇔ 仿真帧 三方同源" % gchecked)
        else:
            print("  ✗ P5 GLB:没有可比对的节点")
            bad += 1
    print()
    print("结果:%s" % ("全绿" if bad == 0 else "有 %d 项不通过" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
