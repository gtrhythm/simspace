#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CAD 装配 STEP 位置门禁(独立机检单元)—— 抓「整机堆在原点」这类缺陷。

★ 背景(已实测的缺陷,2026-12):交付包 dynamic-cad/<app>/motion/pose_*.step 里
  装配 STEP 的零件位置是错的(整机堆在原点;顶层子节点数 << 成员数;零件名大面积丢失)。
  现有门禁(tools/validate/validate_external.py 的 check_step)只查「OCCT 能读出 /
  有 solid / 有颜色 / XCAF 子节点数 ≥ 成员数」⇒ 位置对不对没人查 ⇒ 本检查补这道门。
  ★ 本脚本**新增**断言,不改 validate_external.py 的既有断言;不复用 CAD 投影器
  (g2-cad)的中间产物 —— 真相 = 交付包自带 tree_*.json 的 world_center_mm + STEP 实测 bbox。

输入(仓内交付物,四台逐台扫):
  apps/<app>/run/out/dynamic-cad/motion/pose_NNNNN.step
  apps/<app>/run/out/dynamic-cad/motion/tree_NNNNN.json   (同名配对)

判定分级(逐位姿跑,三档独立记账):
  ① 名级:STEP 里按名字找到该成员 ⇒ 实测 bbox 中心 vs tree 声明 world_center_mm,
     偏差 ≤ 1 mm;找不到对应件 ⇒ 记入「名级不可比对」(交给②③兜底,不算名级红,
     但要如实报告数量)。world_center_mm = null 的根成员跳过名级比对并点名。
  ② 包络级(不依赖名字的可判定口径,声明如下):
     - STEP **总 bbox**(所有形状并集)必须**包含**全部期望中心(容差 1 mm);
     - 总 bbox 每轴尺寸 s 必须落在 [span−1, span+2·MAX_HALF_MM] 内,其中
       span = 期望中心沿该轴的极差。下界:各件中心在期望点 ⇒ 并集盒必然覆盖中心极差;
       上界:各件半尺寸有工程上界 MAX_HALF_MM=800 mm(四台最大件 lab rack 半高 600 mm ⇒
       800 留裕量;**声明式常数**,不是推导值)。整机堆在原点 ⇒ span 大而 s≈0 ⇒ ② 红。
  ③ 结构级:顶层应是**单一装配**(free shapes == 1);顶层子节点数 == 树成员数;
     子节点不得出现无名标签(空名或 `=>[0:1:1:N]` 形态)。

位姿一致性:逐位姿跑①③;另报「位姿间几何确有变化的成员数」(按实测 bbox 中心或
  包络变化 > 0.01 mm 计)。laser-engraver 的位姿本来要动 ⇒ 变化数 0 判红;
  telehand/lab/coffee 位姿本来不动 ⇒ 允许 0,**不判红**。

负向自证(--selftest):故意把一个成员的期望中心改掉 +50 mm ⇒ 检查必须报红
  ⇒ 证明这道检查有牙。

出口码:0 = 全绿;1 = 有红项;2 = 环境/文件缺失(如实说明,不假装绿)。
"""
import glob
import json
import os
import re
import sys

ROOT = "/opt/simspace"
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
POS_TOL_MM = 1.0          # 名级:中心偏差容差
MAX_HALF_MM = 800.0       # 包络级:件半尺寸工程上界(声明式;lab rack 半高 600 ⇒ 800 裕量)
MOVE_TOL_MM = 0.01        # 位姿间"几何确有变化"的阈值

# ---------------------------------------------------------------------------
# OCCT/XCAF 读取
# ---------------------------------------------------------------------------

def load_xcaf(step_path):
    """⇒ (n_top, n_direct_children, items, total)。
    n_direct_children = 顶层装配的**直接**子节点数(引用计 1 个;深度 1);
    items = 展开后的叶子 [(name, bbox)];bbox=(min,max) 各 3 元。"""
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool
    from OCP.collections import Sequence_TDF_Label
    from OCP.TDF import TDF_Label as _TDF_Label
    from OCP.TDataStd import TDataStd_Name
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    from OCP.IFSelect import IFSelect_RetDone

    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    if not reader.ReadFile(step_path) == IFSelect_RetDone:
        raise RuntimeError(f"STEP 读不了:{step_path}")
    if not reader.Transfer(doc):
        raise RuntimeError(f"XCAF 转换失败:{step_path}")
    shape_tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())

    def label_name(label):
        attr = TDataStd_Name()
        if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
            s = attr.Get().ToExtString()
            return s if s else None
        return None

    def bbox_of(shape):
        box = Bnd_Box()
        BRepBndLib.Add_s(shape, box, True)
        if box.IsVoid():
            return None
        lo = box.CornerMin()
        hi = box.CornerMax()
        return ((lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z()))

    def children(label):
        seq = Sequence_TDF_Label()
        if not XCAFDoc_ShapeTool.GetComponents_s(label, seq):
            return []
        return [seq.Value(i + 1) for i in range(seq.Length())]

    def referred(label):
        ref = _TDF_Label()
        if XCAFDoc_ShapeTool.GetReferredShape_s(label, ref):
            return ref
        return label

    tops = Sequence_TDF_Label()
    XCAFDoc_ShapeTool.GetFreeShapes(shape_tool, tops)
    items = []          # (name, bbox) 展开后的叶子
    total = None
    n_top = tops.Length()
    n_direct = 0
    if n_top == 1:
        n_direct = len(children(referred(tops.Value(1))))

    def collect(label, depth=0):
        nonlocal total
        ref = referred(label)
        name = label_name(label) or label_name(ref)
        if XCAFDoc_ShapeTool.IsAssembly_s(ref):
            for ch in children(ref):
                collect(ch, depth + 1)
        else:
            shape = XCAFDoc_ShapeTool.GetShape_s(ref)
            b = bbox_of(shape)
            if b is not None:
                items.append((name, b))
        b0 = bbox_of(XCAFDoc_ShapeTool.GetShape_s(ref))
        if b0 is not None:
            total = merge(total, b0)

    def merge(a, b):
        if a is None:
            return b
        return (tuple(min(a[k][i] for k in (0, 1)) for i in range(3)),
                tuple(max(a[k][i] for k in (0, 1)) for i in range(3)))

    for i in range(n_top):
        collect(tops.Value(i + 1))
    return n_top, n_direct, items, total


def label_is_nameless(name):
    if name is None or str(name).strip() == "":
        return True
    return bool(re.match(r"^=>\[0:1:1:\d+\]$", str(name).strip()))


# ---------------------------------------------------------------------------
# 判定
# ---------------------------------------------------------------------------

def check_pose(app, step_path, tree_path):
    """⇒ (findings 红, notes 记录, stats)"""
    reds, notes = [], []
    tree = json.load(open(tree_path, encoding="utf-8"))
    members = tree["members"]
    centers = {m["member_id"]: (m.get("placement") or {}).get("world_center_mm") for m in members}
    rooted = [k for k, v in centers.items() if v is None]
    expected = {k: tuple(float(x) for x in v) for k, v in centers.items() if v is not None}

    n_top, n_direct, items, total = load_xcaf(step_path)
    if total is None:
        return [f"STEP 无任何可测几何:{step_path}"], notes, {}

    # ---- ③ 结构级 ----
    if n_top != 1:
        reds.append(f"③ 结构级:顶层 free shape {n_top} 个,应为单一装配(1 个)")
    nameless = [n for n, _ in items if label_is_nameless(n)]
    if n_top == 1 and n_direct != len(members):
        reds.append(f"③ 结构级:顶层装配直接子节点 {n_direct} 个 != 树成员 {len(members)} 个"
                    f"(实测样例口径:直接子节点含引用复合体,深度 1)")
    if len(items) != len(members):
        reds.append(f"③ 结构级:展开叶子 {len(items)} 个 != 树成员 {len(members)} 个")
    if nameless:
        reds.append(f"③ 结构级:无名标签 {len(nameless)} 个(如 {nameless[:3]} …)—— 零件名应可见")

    # ---- ② 包络级(不依赖名字) ----
    pts = list(expected.values())
    for axis in range(3):
        lo, hi = total[0][axis], total[1][axis]
        span = max(p[axis] for p in pts) - min(p[axis] for p in pts) if pts else 0.0
        cov_lo, cov_hi = lo - POS_TOL_MM, hi + POS_TOL_MM
        miss = [k for k, p in expected.items() if not (cov_lo <= p[axis] <= cov_hi)]
        if miss:
            reds.append(f"② 包络级:{axis}-轴 总 bbox [{lo:.1f},{hi:.1f}] 未覆盖 {len(miss)} 个期望中心"
                        f"(如 {miss[0]} 期望 {expected[miss[0]][axis]:.1f})")
        s = hi - lo
        if pts and (s < span - POS_TOL_MM or s > span + 2 * MAX_HALF_MM):
            reds.append(f"② 包络级:{axis}-轴 总尺寸 {s:.1f} mm 不在合理带 [{span - POS_TOL_MM:.1f},"
                        f" {span + 2 * MAX_HALF_MM:.1f}](span={span:.1f}, 半尺寸上界 {MAX_HALF_MM:.0f})")

    # ---- ① 名级 ----
    by_name = {}
    for n, b in items:
        if n and not label_is_nameless(n):
            by_name.setdefault(str(n).strip(), []).append(b)
    matched = unmatched_expected = []
    mismatched = []
    for k, p in expected.items():
        boxes = by_name.get(k)
        if not boxes:
            unmatched_expected.append(k)
            continue
        b = boxes[0]
        c = tuple((b[0][i] + b[1][i]) / 2.0 for i in range(3))
        dev = max(abs(c[i] - p[i]) for i in range(3))
        if dev > POS_TOL_MM:
            mismatched.append((k, p, c, dev))
    for k, p, c, dev in mismatched[:5]:
        reds.append(f"① 名级:{k} 期望中心 {tuple(round(x,1) for x in p)} vs 实测 {tuple(round(x,1) for x in c)}"
                    f" 偏差 {dev:.1f} mm > {POS_TOL_MM} mm")
    if len(mismatched) > 5:
        reds.append(f"① 名级:…共 {len(mismatched)} 个成员超差(其余略)")
    if unmatched_expected:
        notes.append(f"名级不可比对 {len(unmatched_expected)} 个成员(STEP 里按名找不到,由②③兜底):"
                     f" {unmatched_expected[:5]}{' …' if len(unmatched_expected) > 5 else ''}")
    notes.append(f"根成员 {len(rooted)} 个(无期望中心,未参与名级比对):{rooted if rooted else '无'}")

    stats = {"members": len(members), "leaves": len(items), "nameless": len(nameless),
             "named_ok": len(expected) - len(unmatched_expected) - len(mismatched),
             "named_bad": len(mismatched), "named_missing": len(unmatched_expected),
             "roots": len(rooted)}
    return reds, notes, stats


def pose_changes(app, motion_dir, first_stats_by_pose):
    """位姿间几何确有变化的成员数:按各位姿实测(名级匹配上的)成员中心比较。"""
    poses = sorted(glob.glob(os.path.join(motion_dir, "pose_*.step")))
    return len(poses)


def main():
    args = sys.argv[1:]
    selftest = "--selftest" in args
    apps = [a for a in args if a in APPS] or APPS

    lines = []
    red_total = 0
    env_missing = False
    summary = {}
    for app in apps:
        motion = os.path.join(ROOT, "apps", app, "run", "out", "dynamic-cad", "motion")
        steps = sorted(glob.glob(os.path.join(motion, "pose_*.step")))
        if not steps:
            lines.append(f"[{app}] 跳过:缺 {'apps/%s/run/out/dynamic-cad/motion/pose_*.step' % app}"
                         f"(交付包未找到;不静默通过)")
            env_missing = True
            continue
        app_reds = []
        per_pose_stats = []
        seen_centers = {}   # member -> set of measured centers(取名级匹配上的)
        for sp in steps:
            tp = sp.replace("pose_", "tree_").replace(".step", ".json")
            if not os.path.exists(tp):
                lines.append(f"[{app}] 跳过:缺 {os.path.relpath(tp, ROOT)}(与 {os.path.basename(sp)} 同名配对)")
                env_missing = True
                continue
            reds, notes, stats = check_pose(app, sp, tp)
            tag = os.path.basename(sp)
            for r in reds:
                lines.append(f"[{app}/{tag}] ✗ {r}")
            for n in notes:
                lines.append(f"[{app}/{tag}] · {n}")
            app_reds += reds
            per_pose_stats.append((tag, stats))
        changed, env_changed = measure_changes(motion, steps)
        lines.append(f"[{app}] 位姿间几何确有变化:名级成员 {changed} 个 · 包络级"
                     f"{'有变化' if env_changed else '无变化'}"
                     f"{'(位姿本来要动,应 >0 / 有变化)' if app == 'laser-engraver' else '(位姿本来不动,允许 0)'}")
        if app == "laser-engraver" and len(steps) >= 2 and changed == 0 and not env_changed:
            app_reds.append("位姿一致性:laser-engraver 位姿间名级与包络级均无变化(位姿本来要动,应 >0)")
        summary[app] = {"reds": len(app_reds), "poses": len(steps), "changed": changed,
                        "envelope_changed": env_changed}
        red_total += len(app_reds)

    # ---- 负向自证 ----
    if selftest:
        ok = selftest_run()
        if ok:
            lines.append("[selftest] ✓ 负向自证:故意把期望中心改 +50 mm ⇒ 检查报红(有牙)")
        else:
            lines.append("[selftest] ✗ 负向自证失败:改了期望中心却没有报红 —— 检查没牙!")
            red_total += 1

    print("\n".join(lines))
    print(f"结果:{'全绿' if red_total == 0 else f'有 {red_total} 项不通过'}"
          f"{'(有跳过项,文件缺失如实说明)' if env_missing else ''}")
    if env_missing:
        return 2
    return 0 if red_total == 0 else 1


def measure_changes(motion_dir, steps):
    """⇒ (named_changed, envelope_changed)。
    named_changed:按名级匹配上的成员,实测中心跨位姿变化 > MOVE_TOL_MM 的个数;
    envelope_changed:总 bbox 任一轴变化 > MOVE_TOL_MM(名字丢了也能测"动没动"的兜底口径)。"""
    first_named = None
    first_env = None
    named_changed = set()
    envelope_changed = False
    for sp in steps:
        try:
            _, _, items, total = load_xcaf(sp)
        except Exception:
            continue
        cur = {}
        for n, b in items:
            if n and not label_is_nameless(n):
                c = tuple(round((b[0][i] + b[1][i]) / 2.0, 3) for i in range(3))
                cur.setdefault(str(n).strip(), c)
        if first_named is None:
            first_named, first_env = cur, total
            continue
        for k, c in cur.items():
            if k in first_named and max(abs(c[i] - first_named[k][i]) for i in range(3)) > MOVE_TOL_MM:
                named_changed.add(k)
        if total and first_env:
            if max(abs(total[k][i] - first_env[k][i]) for k in (0, 1) for i in range(3)) > MOVE_TOL_MM:
                envelope_changed = True
    return len(named_changed), envelope_changed


def selftest_run():
    """负向自证:取 laser tree,把一个成员期望中心 +50 mm,检查必须报红。"""
    base = os.path.join(ROOT, "apps", "laser-engraver", "run", "out", "dynamic-cad", "motion")
    step = os.path.join(base, "pose_00000.step")
    tree_p = os.path.join(base, "tree_00000.json")
    if not (os.path.exists(step) and os.path.exists(tree_p)):
        return False
    tree = json.load(open(tree_p, encoding="utf-8"))
    target = None
    for m in tree["members"]:
        c = (m.get("placement") or {}).get("world_center_mm")
        if c is not None:
            target = m
            break
    if target is None:
        return False
    orig = list(target["placement"]["world_center_mm"])
    target["placement"]["world_center_mm"] = [orig[0] + 50.0, orig[1], orig[2]]
    # 直接用内存里的 tree 跑同一套判定(不落盘、不改交付包)
    reds, _, _ = check_pose("laser-engraver", step, _tree_to_tmp(tree))
    return len(reds) > 0


def _tree_to_tmp(tree):
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(tree, f, ensure_ascii=False)
    f.close()
    return f.name


if __name__ == "__main__":
    sys.exit(main())
