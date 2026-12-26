#!/usr/bin/env python3
"""M8c · 动态 CAD `motion/pose_*.step` 交付门禁(Lead 拍板口径,2026-12-14)。

  E1 顶层直接子节点数 == 树成员数,且**零件名可见**;
     命名双口径:STEP 文本 `PRODUCT('<name>'`(结构真源) ∨ referred label 名(OCCT 侧),
     —— 顶层 component label 的默认名(`=>[0:1:1:N]`)**不算名字**(Lead 实测的假无名)。
  E2 逐成员 **Location 平移** == tree_*.json 的 placement.world_center_mm(≤1mm);
     ★ 用 Location(结构量)而**非 bbox 中心** —— 二者等价(资产网格中心=成员原点),
       但 OCCT 精确 bbox 在 70 万面文档上段错误(工具限制,已登记)。
  E3 几何运动口径按 manifest 的 motion.expected 分档:
     geometry ⇒ 首末姿态 CARTESIAN_POINT 集合差 > 0;none/state(静态口径)⇒ 差 == 0。

用法:
  python3 check_pose_world.py                       # 无参:默认扫四台
                                                    # apps/<app>/run/out/dynamic-cad/motion/
  python3 check_pose_world.py <motion_dir> [...]    # 有参:覆盖默认目标
  python3 check_pose_world.py --selftest            # 负向自证(判定器必须能抓坏数据)

退出码:0 = 所扫目标全绿;1 = 有红;2 = 环境缺失(一个目标都没找到)。
"""
import json
import os
import re
import sys

DEFAULT_APPS = ["telehand", "lab-thermal", "laser-engraver", "coffee-switch-actuator"]
ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


# ---------------------------------------------------------------------------
# OCCT 读入(扁平装配:顶层直接子 == 全部成员)
# ---------------------------------------------------------------------------

def load(step_path):
    """返回 ({成员名: (comp, 平移三元组)}, 自由根数)。命名 = referred label 名。"""
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_Label
    from OCP.XCAFDoc import XCAFDoc_DocumentTool
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.collections import Sequence_TDF_Label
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
    return comps, roots


def product_names(step_path):
    """STEP 文本里的全部 PRODUCT 名(结构真源;OCCT 读名之外的第二口径)。"""
    text = open(step_path, errors="ignore").read()
    return set(m.group(1) for m in
               re.finditer(r"PRODUCT\('([^']+)'", text))


def point_set(step_path):
    pts = set()
    text = open(step_path, errors="ignore").read()
    for m in re.finditer(r"CARTESIAN_POINT\('',\(([^)]*)\)\)", text):
        parts = m.group(1).split(",")
        if len(parts) >= 2:
            pts.add((round(float(parts[0]), 4), round(float(parts[1]), 4)))
    return pts


# ---------------------------------------------------------------------------
# 判定(供目标检查与 --selftest 共用;输入全是普通数据 ⇒ 可负向自证)
# ---------------------------------------------------------------------------

def judge(tree_members, tree_centers, comps, roots, product_set,
          first, last, pt_first, pt_last, motion_expected):
    """返回 [(判据名, ok, detail)];纯数据 ⇒ --selftest 可直接喂坏数据。"""
    out = []
    named = {k for k in comps if k}
    # 叶子名(<member>_leafN)归并到成员(CSG 成员按叶子拆 solid ⇒ 叶组件各自有名)
    member_of = lambda k: re.sub(r"_leaf\d+$", "", k)
    mapped = {member_of(k) for k in named}
    unnamed = [k for k in comps if not k]
    # E1 结构 + 命名双口径(无默认名节点;成员名齐;PRODUCT 文本第二口径)
    e1 = (roots == 1 and not unnamed and mapped == tree_members
          and (named == tree_members or product_set >= tree_members))
    out.append(("E1 · 顶层直接子节点数 == 树成员数 且 零件名可见"
                "(PRODUCT 文本 ∨ referred label;默认名不算)",
                e1, f"自由根 {roots} · 子节点 {len(comps)} / 树成员 {len(tree_members)} · "
                    f"无名 {unnamed[:3]} · 叶归并后成员 {len(mapped)} · PRODUCT 命中 "
                    f"{len(product_set & tree_members)}/{len(tree_members)}"))
    # E2 Location 平移 == 挂接表(结构量,不依赖 OCCT 精确 bbox)
    bad = []
    for mid, wc in tree_centers.items():
        got = comps.get(mid, (None, (float("nan"),) * 3))[1]
        if max(abs(got[i] - wc[i]) for i in range(3)) > 1.0:
            bad.append({"member": mid, "实测": [round(x, 2) if x == x else None for x in got],
                        "期望": wc})
    out.append(("E2 · 逐成员 Location 平移 == 挂接表 world_center_mm(≤1mm;结构量口径)",
                not bad, f"核对 {len(tree_centers)} · 违例 {bad[:3]}"))
    # E3 运动分档
    diff = len(pt_first ^ pt_last)
    if motion_expected == "geometry":
        out.append((f"E3 · 几何动(声明 geometry):首末姿态({first} vs {last})顶点集合差 > 0",
                    diff > 0, f"集合差 {diff} 点(并集 {len(pt_first | pt_last)})"))
    else:
        out.append((f"E3 · 静态口径(声明 {motion_expected}):首末姿态顶点集合差 == 0",
                    diff == 0, f"集合差 {diff} 点(应 0)"))
    return out


# ---------------------------------------------------------------------------
# --selftest:负向自证(判定器必须能抓坏数据;坏 ⇒ 判定器工作正常)
# ---------------------------------------------------------------------------

def selftest():
    print("== --selftest:负向自证(喂坏数据,判定必须红)==")
    members = {"bench", "frame", "head"}
    centers = {"bench": (0.0, 0.0, 0.0), "frame": (160.0, 160.0, 0.0),
               "head": (160.0, 160.0, 230.0)}
    # 好数据
    good_comps = {m: (None, centers[m]) for m in members}
    good = judge(members, centers, good_comps, 1, set(members),
                 "pose_00000.step", "pose_00004.step", {("0", "0")}, {("0", "1")},
                 "geometry")
    # 坏数据 ①:堆原点(全部平移=0)
    bad_comps = {m: (None, (0.0, 0.0, 0.0)) for m in members}
    r1 = judge(members, centers, bad_comps, 1, set(members),
               "a", "b", {("0", "0")}, {("0", "1")}, "geometry")
    # 坏数据 ②:少一个成员 + 无名
    r2 = judge({"bench", "frame"}, centers, {"bench": (None, (0.0, 0.0, 0.0)),
                                             "": (None, (160.0, 160.0, 0.0))},
               1, set(), "a", "b", {("0", "0")}, {("0", "0")}, "geometry")
    # 坏数据 ③:声明 geometry 但顶点集合差 == 0(没在动)
    r3 = judge(members, centers, good_comps, 1, set(members),
               "a", "b", {("0", "0")}, {("0", "0")}, "geometry")
    fails = 0
    for name, res, expect_red in (("好数据", good, False),
                                  ("堆原点", r1, True),
                                  ("缺成员+无名", r2, True),
                                  ("声明 geometry 却没动", r3, True)):
        red = any(not ok for _, ok, _ in res)
        ok = (red == expect_red)
        fails += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] selftest · {name}: "
              f"{'判定器如约' + ('红' if expect_red else '绿')}{'' if ok else ' ⇐ 判定器失效'}")
    print(f"\n{'selftest 全过' if fails == 0 else f'selftest {fails} 项失效'}")
    return 1 if fails else 0


# ---------------------------------------------------------------------------
# 目标检查
# ---------------------------------------------------------------------------

def check_target(app, motion):
    ok_all = True
    first = None
    for f in sorted(os.listdir(motion)):
        if f.startswith("pose_") and f.endswith(".step"):
            first = f
            break
    if first is None:
        check(f"[{app}] 环境缺失:motion 里没有 pose_*.step", False, motion)
        return False
    tree_path = os.path.join(motion, first.replace("pose_", "tree_").replace(".step", ".json"))
    if not os.path.exists(tree_path):
        check(f"[{app}] 环境缺失:无 {os.path.basename(tree_path)}", False, motion)
        return False
    try:
        tree = json.load(open(tree_path, encoding="utf-8"))
    except Exception as exc:
        check(f"[{app}] 环境缺失:tree 解析失败({exc})", False, motion)
        return False
    # ★ **坐标系节点**(索引里 `solids: []` ⇒ 显式声明「该成员无几何」)⇒ 它不进 STEP
    #   (例:人手参照体 wearer_hand —— 它只提供挂接坐标系,没有实体)⇒ ⇒ 期望的树成员
    #   集合要把它们去掉 ⇒ 否则「子节点数 == 树成员数」永远差一个(实测差 1:84 vs 83)。
    frame_nodes = {m["member_id"] for m in tree.get("members", [])
                   if m.get("solids") == []}
    tree_members = {m["member_id"] for m in tree.get("members", [])} - frame_nodes
    # ★ M8c 裁决:顶层直接子节点数 == **树成员数**(树里没有的无几何成员——如场景容器
    #   scenario_cond——不得出现在交付件里 ⇒ 修导出,不开白名单)
    centers = {m["member_id"]: m["placement"]["world_center_mm"]
               for m in tree.get("members", []) if m.get("placement")}
    root_member = tree_members - {m["member_id"] for m in tree.get("members", [])
                                  if m.get("placement")}
    try:
        comps, roots = load(os.path.join(motion, first))
        products = product_names(os.path.join(motion, first))
    except Exception as exc:
        check(f"[{app}] 环境缺失:STEP 读不了({exc})", False, motion)
        return False
    man_path = os.path.join(motion, os.pardir, "manifest.json")
    motion_expected = "auto"
    if os.path.exists(man_path):
        man = json.load(open(man_path, encoding="utf-8"))
        motion_expected = (man.get("motion") or {}).get("expected", "auto")
    pt_first = point_set(os.path.join(motion, first))
    pt_last = point_set(os.path.join(motion, sorted(
        (f for f in os.listdir(motion) if f.startswith("pose_") and f.endswith(".step")))[-1]))
    res = judge(tree_members, centers, comps, roots, products,
                first, sorted(os.listdir(motion))[-1], pt_first, pt_last, motion_expected)
    app_ok = True
    for name, ok, detail in res:
        results.append(ok)
        app_ok = app_ok and ok
        print(f"[{'PASS' if ok else 'FAIL'}] [{app}] {name}" + (f"  {detail}" if detail else ""))
    # 根成员也在树上(顶层节点数 = 成员数 ⇒ 含根)
    root_ok = root_member <= set(comps)
    results.append(root_ok)
    app_ok = app_ok and root_ok
    print(f"[{'PASS' if root_ok else 'FAIL'}] [{app}] 根成员在顶层({sorted(root_member)})")
    return app_ok


def main():
    if "--selftest" in sys.argv:
        return selftest()
    targets = []
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args:
        for m in args:
            app = os.path.basename(os.path.dirname(os.path.dirname(m)))
            targets.append((app, m))
    else:
        for app in DEFAULT_APPS:
            motion = os.path.join(ROOT, "apps", app, "run", "out", "dynamic-cad", "motion")
            if os.path.isdir(motion):
                targets.append((app, motion))
    if not targets:
        print("[环境缺失] 没有任何 dynamic-cad/motion 目标(四台都未生成)")
        print("刷新:见 apps/<app>/run/out/dynamic-cad/README.md 的 build_dynamic_cad 命令")
        return 2
    found = 0
    for app, motion in targets:
        print(f"== {app}({motion}) ==")
        if check_target(app, motion):
            found += 1
    checked = len(results)
    reds = sum(1 for ok in results if not ok)
    if checked == 0:
        print("[环境缺失] 所有目标都缺产物")
        return 2
    print(f"\n{checked - reds}/{checked} 通过"
          + ("" if reds == 0 else f" —— {reds} 项失败"))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main())
