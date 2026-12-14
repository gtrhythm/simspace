#!/usr/bin/env python3
"""M8c 一次性机检(交付口径,Lead 2026-12-14 拍板):动态 CAD `motion/pose_*.step`。

  E1 顶层直接子节点数 == 树成员数,且**零件名可见**(不再 `=>[0:1:1:N]`);
  E2 逐成员 bbox/复合位姿中心 == tree_*.json 的 placement.world_center_mm(容差 ≤1mm);
  E3 几何确有在动:首末两姿态的 CARTESIAN_POINT 集合差 > 0
     (不能只看 bbox —— 激光头在包络内旋转,bbox 不变但顶点集合变,Lead 实测口径)。

用法: python3 check_pose_world.py <motion_dir>
"""
import json
import os
import sys

from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.collections import Sequence_TDF_Label

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def load(step_path):
    """扁平装配:返回 {成员名: (comp, 平移三元组)},顶层直接子 = 全部成员。"""
    doc = TDocStd_Document(TCollection_ExtendedString("d"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    if int(r.ReadFile(step_path)) != 1:
        raise RuntimeError(f"读 {step_path} 失败")
    r.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    frees = Sequence_TDF_Label()
    st.GetFreeShapes(frees)
    comps = {}
    roots = 0
    for i in range(1, frees.Length() + 1):
        roots += 1
        cc = Sequence_TDF_Label()
        st.GetComponents_s(frees.Value(i), cc)
        for k in range(1, cc.Length() + 1):
            comp = cc.Value(k)
            ref = TDF_Label()
            st.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            na = TDataStd_Name()
            name = (TCollection_AsciiString(na.Get()).ToCString()
                    if target.FindAttribute(TDataStd_Name.GetID_s(), na) else "")
            tr = st.GetShape_s(comp).Location().Transformation()
            tp = tr.TranslationPart()
            comps[name] = (comp, (tp.X(), tp.Y(), tp.Z()))
    return st, comps, roots


def point_set(step_path):
    """STEP 文本里全部 CARTESIAN_POINT 坐标(三维;粗粒度集合差用)。"""
    pts = set()
    import re
    text = open(step_path, errors="ignore").read()
    for m in re.finditer(r"CARTESIAN_POINT\('',\(([^)]*)\)\)", text):
        parts = m.group(1).split(",")
        if len(parts) >= 2:
            pts.add((round(float(parts[0]), 4), round(float(parts[1]), 4)))
    return pts


def main():
    motion = sys.argv[1]
    poses = sorted(f for f in os.listdir(motion) if f.startswith("pose_") and f.endswith(".step"))
    first = poses[0]
    st, comps, roots = load(os.path.join(motion, first))
    tree = json.load(open(os.path.join(motion, first.replace("pose_", "tree_").replace(".step", ".json")),
                          encoding="utf-8"))
    expect = {m["member_id"]: m["placement"]["world_center_mm"]
              for m in tree.get("members", []) if m.get("placement")}
    # 根成员(无 placement,被引用为 parent)也是树上成员 ⇒ 顶层节点集 = 挂接成员 ∪ 根
    tree_members = set(expect) | {p["parent"] for p in
                                  [m.get("placement") for m in tree.get("members", [])
                                   if m.get("placement")]}

    # ---- E1 顶层直接子 == 成员数,名字可见 ----
    named = {k for k in comps if k}
    e1 = (roots == 1 and named == tree_members and set(comps) == tree_members)
    check("E1 · 顶层直接子节点数 == 树成员数 且 零件名可见(无 =>[0:1:1:N])",
          e1, f"自由根 {roots} · 子节点 {len(comps)} / 树成员 {len(tree_members)} · "
              f"无名 {sorted(set(comps) - named)[:5]} · 缺 {sorted(tree_members - named)[:5]}")

    # ---- E2 逐成员世界位 == 挂接表(≤1mm) ----
    bad = []
    for mid, wc in expect.items():
        got = comps.get(mid, (None, (float("nan"),) * 3))[1]
        if max(abs(got[i] - wc[i]) for i in range(3)) > 1.0:
            bad.append({"member": mid, "实测": [round(x, 2) for x in got], "期望": wc})
    check("E2 · 逐成员世界位 == 挂接表 world_center_mm(≤1mm)",
          not bad, f"核对 {len(expect)} · 违例 {bad[:3]}")

    # ---- E3 几何运动口径按 manifest 的 motion.expected 分档 ----
    #   expected=geometry ⇒ 首末姿态顶点集合差必须 > 0;
    #   expected=none/state(静态/仅状态动)⇒ 顶点集合差 == 0 才对(几何逐帧不变是口径不是缺陷)。
    last = poses[-1]
    pa, pb = point_set(os.path.join(motion, first)), point_set(os.path.join(motion, last))
    diff = len(pa ^ pb)
    man = json.load(open(os.path.join(motion, os.pardir, "manifest.json"), encoding="utf-8")) \
        if os.path.exists(os.path.join(motion, os.pardir, "manifest.json")) else {}
    expected = (man.get("motion") or {}).get("expected", "auto")
    if expected == "geometry":
        check(f"E3 · 几何动(app 声明 geometry):首末姿态({first} vs {last})顶点集合差 > 0",
              diff > 0, f"集合差 {diff} 点(并集 {len(pa | pb)})")
    else:
        check(f"E3 · 静态口径(app 声明 {expected}):首末姿态顶点集合差 == 0(几何逐帧不变是口径)",
              diff == 0, f"集合差 {diff} 点(应 0)")

    fails = sum(1 for ok in results if not ok)
    print(f"\n{len(results) - fails}/{len(results)} 通过"
          + ("" if not fails else f" —— {fails} 项失败"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
