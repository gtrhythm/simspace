#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**动态 CAD 的材质/色彩/细节机检** —— 动态 CAD 产物不许是"一堆灰盒子"。

★ **为什么要有这个检查**：多姿态 STEP + GLB 关键帧动画**早就有了**(D1–D5 门禁)，
  但那道门禁只验"**真的在动**" ⇒ ⇒ 一个**全灰、没有材质、没有细节**的 GLB 也能过。
  ⇒ ⇒ 补这一道：把"**有材质 · 有色彩 · 有细节**"变成**机器可判**的硬要求。

★ **查什么**（每一项都有机器可核对的判据，不靠人眼）：
  1. **材质存在**      ⇒ GLB 里 `materials[]` 非空，且每个 mesh 的 primitive 都引用了材质。
  2. **色彩有层次**    ⇒ 材质里出现**至少 2 种不同的 baseColor** ⇒ ⇒ 全灰 = 红。
  3. **PBR 有意义**    ⇒ metallic/roughness 不全是同一个值（不是"占位默认"）。
  4. **细节子几何在**  ⇒ 节点里有 `children`（细节挂在宿主件下）且数量 > 0。
  5. **位姿确实在动**  ⇒ 动画通道的 translation/rotation 采样值**逐帧不同**。
  6. **STEP 有颜色**   ⇒ STEP 文本里出现 `COLOUR_RGB`（否则 CAD 里打开是灰的）。

用法: python3 tools/validate/check_cad_material.py --glb <anim.glb> [--step <assembly.step>]
"""
import argparse
import json
import os
import struct
import sys


def read_glb(path):
    """读 GLB ⇒ gltf JSON 字典。"""
    with open(path, "rb") as f:
        data = f.read()
    magic, version, total = struct.unpack_from("<III", data, 0)
    if magic != 0x46546C67:
        raise ValueError("不是 GLB(magic=%x)" % magic)
    offset = 12
    gltf = None
    while offset < total:
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        body = data[offset + 8:offset + 8 + chunk_len]
        if chunk_type == 0x4E4F534A:  # JSON
            gltf = json.loads(body.decode("utf-8"))
        offset += 8 + chunk_len
    if gltf is None:
        raise ValueError("GLB 里没有 JSON 块")
    return gltf


def _accessor_values(gltf, bin_data, acc_idx):
    """读某个 accessor 的浮点值(支持 FLOAT/VEC2/VEC3/VEC4 ⇒ translation 与 rotation 都可读)。"""
    accs = gltf.get("accessors") or []
    if acc_idx is None or acc_idx >= len(accs):
        return None
    acc = accs[acc_idx]
    views = gltf.get("bufferViews") or []
    bv = acc.get("bufferView")
    if bv is None or bv >= len(views):
        return None
    view = views[bv]
    off = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}.get(acc.get("type"), 1)
    count = int(acc.get("count", 0))
    vals = []
    for i in range(count):
        base = off + i * ncomp * 4
        if base + ncomp * 4 > len(bin_data):
            break
        vals.append(struct.unpack_from("<%df" % ncomp, bin_data, base))
    return vals


def _find_fidelity(map_path):
    """从视觉映射表路径推出该 app 的 catalog/fidelity.json（⇒ 核『无时间演化』的理由用）。"""
    if not map_path:
        return None
    # .../apps/<app>/catalog/visual-map.json ⇒ .../apps/<app>/catalog/fidelity.json
    cat = os.path.dirname(os.path.abspath(map_path))
    p = os.path.join(cat, "fidelity.json")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return None


def check_glb(path, map_path=None, manifest_path=None):
    problems = []
    with open(path, "rb") as f:
        raw = f.read()
    magic, version, total = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67:
        raise ValueError("不是 GLB(magic=%x)" % magic)
    offset = 12
    gltf = None
    bin_data = b""
    while offset < total:
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        body = raw[offset + 8:offset + 8 + chunk_len]
        if chunk_type == 0x4E4F534A:
            gltf = json.loads(body.decode("utf-8"))
        elif chunk_type == 0x004E4942:
            bin_data = body
        offset += 8 + chunk_len
    if gltf is None:
        raise ValueError("GLB 里没有 JSON 块")
    materials = gltf.get("materials") or []
    meshes = gltf.get("meshes") or []
    nodes = gltf.get("nodes") or []

    # 1 · 材质存在 + 逐 primitive 引用
    if not materials:
        problems.append("GLB 没有 materials[] ⇒ 打开是全灰")
    unbound = 0
    for m in meshes:
        for prim in m.get("primitives") or []:
            if "material" not in prim:
                unbound += 1
    if unbound:
        problems.append("%d 个 primitive 没有引用材质" % unbound)

    # 2 · 色彩有层次
    colors = set()
    for m in materials:
        pbr = m.get("pbrMetallicRoughness") or {}
        bc = pbr.get("baseColorFactor") or [0, 0, 0, 1]
        colors.add(tuple(round(float(c), 3) for c in bc[:3]))
    if len(colors) < 2:
        problems.append("所有材质同一个颜色(%d 种)⇒ 没有色彩层次" % len(colors))

    # 3 · PBR 有意义
    pbrs = set()
    for m in materials:
        pbr = m.get("pbrMetallicRoughness") or {}
        pbrs.add((round(float(pbr.get("metallicFactor", 0)), 3),
                  round(float(pbr.get("roughnessFactor", 1)), 3)))
    if len(pbrs) < 2:
        problems.append("所有材质同一组 PBR 参数 ⇒ 不是真材质")

    # 4 · 细节子几何（★ 判定按**该 app 的视觉映射表**：没登记 details 段 ⇒ 不要求，
    #    但**必须说清"没有"** ⇒ 不许让"没做"看起来像"做了但检查漏了"）
    kids = sum(len(n.get("children") or []) for n in nodes)
    details_declared = None
    if map_path and os.path.exists(map_path):
        with open(map_path, "r", encoding="utf-8") as fh:
            vmap = json.load(fh)
        items = ((vmap.get("details") or {}).get("items")) or []
        details_declared = len(items)
    if kids <= 0:
        if details_declared is None:
            problems.append("节点里没有 children ⇒ 细节子几何没进 CAD"
                            "（且没给 --map ⇒ 无法判定该 app 是否该有）")
        elif details_declared == 0:
            pass  # 该 app 的映射表就没登记 details ⇒ 不要求（由 manifest 如实记 0）
        else:
            problems.append("映射表登记了 %d 条 details ⇒ 导出却没进 CAD" % details_declared)

    # 5 · 位姿确实在动
    anims = gltf.get("animations") or []
    moved = False
    for anim in anims:
        samplers = anim.get("samplers") or []
        # ★ **不能按 node 索引建字典**：一个节点同时有 translation 与 rotation 通道
        #   ⇒ 建字典会把 translation 覆盖掉 ⇒ ⇒ 看起来"没在动"(2026-12-13 实测踩到)。
        #   ⇒ 直接遍历**通道**，按通道自己的 sampler 去查采样数。
        for ch in anim.get("channels") or []:
            # ★ **旋转也是几何在动**（2026-12-13 实测踩到：telehand 靠旋转动
            #   ⇒ 只认 translation ⇒ 被误判成"没在动"）
            if (ch.get("target") or {}).get("path") not in ("translation", "rotation"):
                continue
            sidx = ch.get("sampler")
            if sidx is None or sidx >= len(samplers):
                continue
            out = (samplers[sidx] or {}).get("output")
            accs = gltf.get("accessors") or []
            if out is None or out >= len(accs):
                continue
            if int(accs[out].get("count", 0)) < 2:
                continue
            # ★ **光有帧数不算"在动"** ⇒ 读采样值 ⇒ 至少一个通道的**逐帧值真的不同**。
            vals = _accessor_values(gltf, bin_data, out)
            if vals and len(vals) >= 2 and any(v != vals[0] for v in vals[1:]):
                moved = True
                break
    # ★ **"在动"有两种载体**：几何（位姿/旋转）或**状态**（温度/流量/力）
    #   ⇒ 只查几何 ⇒ 会把**热设备/流体设备**误判成"没在动"（2026-12-13 实测踩到：lab 几何不动）
    state_moved = False
    state_changed = []
    motion_expected = None
    motion_why = ""
    if manifest_path and os.path.exists(manifest_path):
        with open(manifest_path, "r", encoding="utf-8") as fh:
            man = json.load(fh)
        st = man.get("state") or {}
        state_changed = st.get("changed_quantities") or []
        state_moved = bool(state_changed)
        mo = man.get("motion") or {}
        motion_expected = mo.get("expected")
        motion_why = mo.get("why") or ""
    motion_kind = []
    if moved:
        motion_kind.append("几何")
    if state_moved:
        motion_kind.append("状态(%d 个量在变)" % len(state_changed))
    # ★ **"动"的载体按 app 判定**（manifest.motion.expected）：
    #   geometry ⇒ 必须有几何位移；state ⇒ 必须有状态在变；none ⇒ 两者都不动**且理由可查**
    #   ⇒ ★ none 的理由**必须是该 app 自己 fidelity 声明里的原话**（不许编理由把门禁哄过去）。
    if motion_expected == "geometry":
        if not moved:
            problems.append("本 app 声明『动在几何』⇒ 但 GLB 没有位移采样")
    elif motion_expected == "state":
        if not state_moved:
            problems.append("本 app 声明『动在状态』⇒ 但状态表没有变化")
    elif motion_expected == "none":
        if moved or state_moved:
            problems.append("本 app 声明『无时间演化』⇒ 但确实动了 ⇒ 声明与产物不符")
        if not motion_why.strip():
            problems.append("声明『无时间演化』⇒ 必须给理由（--motion-why）")
        else:
            fid = _find_fidelity(map_path)
            if fid is None:
                problems.append("找不到该 app 的 fidelity 声明 ⇒ 没法核对『无时间演化』的理由")
            else:
                blob = json.dumps(fid, ensure_ascii=False)
                if motion_why.strip() not in blob:
                    problems.append("『无时间演化』的理由**不在该 app 自己的 fidelity 声明里**"
                                    "⇒ 不许编理由过门禁：%r" % motion_why.strip()[:60])
    else:
        if anims and not moved and not state_moved:
            problems.append("既没有几何位移采样、状态表也没变化 ⇒ 确实没在动"
                            "（manifest 里也没有 motion.expected ⇒ 判不了动在哪）")

    return {
        "materials": len(materials),
        "colors": len(colors),
        "pbr_variants": len(pbrs),
        "detail_children": kids,
        "nodes": len(nodes),
        "meshes": len(meshes),
        "animations": len(anims),
        "geometry_moved": moved,
        "state_moved": state_moved,
        "state_changed": state_changed[:6],
        "motion_kind": motion_kind,
        "details_declared": details_declared,
        "motion_expected": motion_expected,
        "problems": problems,
    }


def check_step(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    has_color = "COLOUR_RGB" in text
    has_styled = "STYLED_ITEM" in text
    problems = []
    if not has_color:
        problems.append("STEP 里没有 COLOUR_RGB ⇒ CAD 里打开是灰的")
    return {"colour_rgb": has_color, "styled_item": has_styled,
            "bytes": len(text)}, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True)
    ap.add_argument("--step", default=None)
    ap.add_argument("--allow-no-details", action="store_true",
                    help="该 app 的视觉映射表没登记 details 段 ⇒ 不要求细节子节点")
    ap.add_argument("--map", default="", help="该 app 的视觉映射表 ⇒ 判定细节该不该有")
    ap.add_argument("--manifest", default="", help="交付包 manifest.json ⇒ 读状态表")
    args = ap.parse_args()
    map_path = args.map
    manifest_path = args.manifest
    print("== 动态 CAD 材质/色彩/细节机检 ==")
    info = check_glb(args.glb, map_path, manifest_path)
    print("  GLB: 材质 %d · 颜色 %d 种 · PBR %d 组 · 细节子节点 %d · 节点 %d · 网格 %d · 动画 %d"
          % (info["materials"], info["colors"], info["pbr_variants"],
             info["detail_children"], info["nodes"], info["meshes"], info["animations"]))
    print("  在动: %s（声明: %s）" % ("、".join(info["motion_kind"]) if info["motion_kind"]
                                else "★ 都没有", info.get("motion_expected") or "未声明"))
    if info["state_changed"]:
        print("  状态在变的量(前 6): %s" % "、".join(info["state_changed"]))
    if info["details_declared"] is not None:
        print("  细节: 映射表登记 %d 条 · 导出 %d 个"
              % (info["details_declared"], info["detail_children"]))
    # ★ 详情问题由 check_glb 收集 ⇒ 这里**接着用**，不要重新初始化（那会把发现覆盖掉）。
    problems = list(info["problems"])
    if args.step:
        sinfo, sprob = check_step(args.step)
        print("  STEP: COLOUR_RGB=%s · STYLED_ITEM=%s · %d 字节"
              % (sinfo["colour_rgb"], sinfo["styled_item"], sinfo["bytes"]))
        problems += sprob
    if args.allow_no_details:
        problems = [p for p in problems if "细节子几何" not in p]
    print("结果:%s" % ("全绿" if not problems else "有 %d 项不通过" % len(problems)))
    for p in problems:
        print("  ✗ " + p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
