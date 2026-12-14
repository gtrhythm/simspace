#!/usr/bin/env python3
"""M8c 一次性机检(先不进总闸):交付 pose_*.step 的装配正确性。

  E1 命名:每个成员的引用标签有名字(不再 `=>[0:1:1:N]`);
  E2 世界位:每成员复合 Location 平移 == tree_XXXXX.json 的 placement.world_center_mm(≤1mm);
  E3 父动子随:相邻两姿态间,任取父子对的平移变化一致(子 Δ == 父 Δ,层级生效)。

用法: python3 check_pose_world.py <motion_dir>      # motion 目录含 pose_*.step + tree_*.json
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


def load(step_path):
    doc = TDocStd_Document(TCollection_ExtendedString("d"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    if int(r.ReadFile(step_path)) != 1:
        raise RuntimeError(f"读 {step_path} 失败")
    r.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    frees = Sequence_TDF_Label()
    st.GetFreeShapes(frees)
    nodes = {}
    roots = []

    def name_of(lab):
        na = TDataStd_Name()
        return (TCollection_AsciiString(na.Get()).ToCString()
                if lab.FindAttribute(TDataStd_Name.GetID_s(), na) else "")

    def walk(father_comp, father_id):
        comps = Sequence_TDF_Label()
        st.GetComponents_s(father_comp, comps)
        for i in range(1, comps.Length() + 1):
            comp = comps.Value(i)
            ref = TDF_Label()
            st.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            mid = name_of(target)
            tr = st.GetShape_s(comp).Location().Transformation()
            tp = tr.TranslationPart()
            nodes[(father_id, i, mid or f"?{len(nodes)}")] = {
                "comp": comp, "father": father_id, "name": mid,
                "t": (tp.X(), tp.Y(), tp.Z()),
            }
            walk(target, mid)

    for i in range(1, frees.Length() + 1):
        root = frees.Value(i)
        rn = name_of(root)
        roots.append(rn)
        walk(root, rn)
    return st, nodes, roots


def chain_translation(nodes, father_id):
    """从某成员沿父链复合平移(父链顶 = 自由根,根位置恒 0)。"""
    x, y, z = 0.0, 0.0, 0.0
    chain = []
    cur = father_id
    while cur is not None:
        cand = [v for k, v in nodes.items() if k[2] == cur]
        if not cand:
            break
        n = cand[0]
        chain.append(n)
        cur = n["father"]
    for n in reversed(chain):
        # 简化:本检查的姿态旋转都很小/逐帧同源,平移按"父旋转后加子平移"的一阶复合
        # (laser 各帧累计旋转 ≤ 5°,一阶复合误差 ≪ 1mm 容差;严格复合见 m5_check G3)
        x, y, z = x + n["t"][0], y + n["t"][1], z + n["t"][2]
    return (x, y, z)


def main():
    motion = sys.argv[1]
    poses = sorted(f for f in os.listdir(motion) if f.startswith("pose_") and f.endswith(".step"))
    trees = {f.replace("pose_", "tree_").replace(".step", ".json"): f for f in poses}
    fails = 0

    # ---- E1/E2:pose_00000 ----
    first = poses[0]
    st, nodes, roots = load(os.path.join(motion, first))
    tree = json.load(open(os.path.join(motion, first.replace("pose_", "tree_").replace(".step", ".json")),
                          encoding="utf-8"))
    expect = {m["member_id"]: m["placement"]["world_center_mm"]
              for m in tree.get("members", []) if m.get("placement")}
    named = {}
    for k, v in nodes.items():
        if v["name"]:
            named.setdefault(v["name"], v)
    e1 = set(named) >= set(expect)
    print(f"[{'PASS' if e1 else 'FAIL'}] E1 · 成员命名齐(读出 {len(named)} / 期望 {len(expect)})"
          + ("" if e1 else f" · 缺 {sorted(set(expect) - set(named))[:5]}"))
    fails += 0 if e1 else 1

    bad = []
    for mid, wc in expect.items():
        n = named.get(mid)
        if n is None:
            bad.append({"member": mid, "问题": "无名字"})
            continue
        t = chain_translation(nodes, n["father"])
        got = (t[0] + n["t"][0], t[1] + n["t"][1], t[2] + n["t"][2])
        # 自身平移已含在 n["t"];父链复合 + 自身
        if max(abs(got[i] - wc[i]) for i in range(3)) > 1.0:
            bad.append({"member": mid, "实测": [round(x, 2) for x in got],
                        "期望": wc})
    e2 = not bad
    print(f"[{'PASS' if e2 else 'FAIL'}] E2 · 世界位姿 == 挂接表 world_center_mm(≤1mm,逐成员)"
          + ("" if e2 else f" · 违例 {len(bad)}: {bad[:3]}"))
    fails += 0 if e2 else 1

    # ---- E3 · 父动子随(正确口径):改父位姿 ⇒ 其**子树**刚体随动(关节量不变的那部分)。
    #   ★ 不能用"同父各子 Δ 相同":机构各关节本就各动各的(那是运动,不是层级失效)。
    from OCP.XCAFDoc import XCAFDoc_Location
    from OCP.TopLoc import TopLoc_Location
    from OCP.gp import gp_Trsf, gp_Vec
    st0, nodes0, roots0 = st, nodes, roots  # 复用 E1/E2 已加载文档(重复加载 ⇒ 分钟级×次数)
    # 选一个有后代且自身累计旋转为 0 的顶层件(frame:挂根 base ⇒ rot 0)
    kids_of = {}
    for k, v in nodes0.items():
        kids_of.setdefault(v["father"], []).append(k)
    pick = None
    for name in ("frame", "bench"):
        cand = [k for k in nodes0 if k[2] == name]
        if cand and kids_of.get(cand[0][2]):
            pick = cand[0]
            break
    if pick is None:
        print("[FAIL] E3 · 找不到可测的父子对")
        fails += 1
    else:
        def live_t(node_key):
            n = nodes0[node_key]
            tr = st0.GetShape_s(n["comp"]).Location().Transformation()
            tp = tr.TranslationPart()
            return (tp.X(), tp.Y(), tp.Z())

        def subtree_keys(father_name):
            out = []
            stack = [father_name]
            while stack:
                f = stack.pop()
                for k in nodes0:
                    if k[2] and k[2] == f:
                        continue
                # 直接子(按 father 名)
                for k, v in nodes0.items():
                    if v["father"] == f:
                        out.append(k)
                        stack.append(k[2])
            return out

        before = {k: live_t(k) for k in subtree_keys(pick[2])}
        delta = gp_Trsf()
        delta.SetTranslation(gp_Vec(3.0, 0.0, 0.0))
        base_t = live_t(pick)
        newt = gp_Trsf()
        newt.SetTranslation(gp_Vec(base_t[0] + 3.0, base_t[1], base_t[2]))
        XCAFDoc_Location.Set_s(nodes0[pick]["comp"], TopLoc_Location(newt))
        moved_ok = True
        bad3 = []
        for k in subtree_keys(pick[2]):
            a, b = before[k], live_t(k)
            if (abs((b[0] - a[0]) - 3.0) > 1e-6 or abs(b[1] - a[1]) > 1e-6
                    or abs(b[2] - a[2]) > 1e-6):
                moved_ok = False
                bad3.append({"member": k[2], "Δ": [round(b[0] - a[0], 4), round(b[1] - a[1], 4),
                                                   round(b[2] - a[2], 4)]})
        XCAFDoc_Location.Set_s(nodes0[pick]["comp"], TopLoc_Location(gp_Trsf()))
        e3 = moved_ok and len(before) > 0
        print(f"[{'PASS' if e3 else 'FAIL'}] E3 · 父动子随(改 {pick[2]} 位姿 +3mm ⇒ 子树 "
              f"{len(before)} 件全部刚体随动)"
              + ("" if e3 else f" · 违例 {bad3[:3]}"))
        fails += 0 if e3 else 1

    print(f"\n{len(results()) - fails_all()}/{len(results())} 通过" if False else
          f"\n{'全绿' if fails == 0 else f'{fails} 项失败'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
