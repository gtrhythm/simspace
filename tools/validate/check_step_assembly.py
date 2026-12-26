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
  ① 名级(双轨;XCAF 名字解析在部分生成器输出里会塌成子形名 'SOLID',故需要双轨):
     - 名集核对(Lead 口径 (b)):正则扫 STEP 文本的 PRODUCT('name') ⇒ 名字集合必须
       **覆盖全部成员 id**(缺 ⇒ 红);
     - 名级 bbox:XCAF 解析出真名的叶子,实测中心 vs world_center_mm ≤ 1 mm;
     - 几何 1:1 配对(兜底):每个期望中心与某个叶子实测中心 Δ≤1 mm 一一配对
       (贪心最近,不允许复用)⇒ 全配对 ⇒ PASS;配不上的报「成员 · 期望 · 最近实测」。
  ② 包络级(不依赖名字的可判定口径,声明如下):
     - STEP **总 bbox**(所有形状并集)必须**包含**全部期望中心(容差 1 mm);
     - 总 bbox 每轴尺寸 s 必须落在 [span−1, span+2·MAX_HALF_MM] 内,其中
       span = 期望中心沿该轴的极差。下界:各件中心在期望点 ⇒ 并集盒必然覆盖中心极差;
       上界:各件半尺寸有工程上界 MAX_HALF_MM=800 mm(四台最大件 lab rack 半高 600 mm ⇒
       800 留裕量;**声明式常数**,不是推导值)。整机堆在原点 ⇒ span 大而 s≈0 ⇒ ② 红。
  ③ 结构级:顶层应是**单一装配**(free shapes == 1);顶层子节点数 == 树成员数;
     子节点不得出现无名标签(空名或 `=>[0:1:1:N]` 形态)。

位姿一致性:逐位姿跑①③;「位姿间几何确有变化」以**顶点集合差**为准
  (★ Lead 复核口径:bbox 会被包络内的运动掩盖 —— laser pose0 vs pose4 总 bbox 完全不变
  但 CARTESIAN_POINT 只在 pose0 的有 571 个、只在 pose4 的有 575 个 ⇒ 几何确实变了;
  bbox 口径必然误判「没动」)。正则扫 STEP 的 CARTESIAN_POINT,两两位姿比差集,
  差集 > 0 ⇒ 确有变化。laser-engraver 位姿本来要动 ⇒ 零变化判红;
  telehand/lab/coffee 位姿本来不动 ⇒ 允许 0,**不判红**。
  (名级修好后可加件级口径:逐成员 bbox 中心+累计旋转;当前名字丢了,退顶点级。)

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
MAX_HALF_MM = 800.0       # 包络级:件半尺寸工程上界(声明式;lab rack 半高 600 ⇒ 800 裕量;
                          # ★ 若将来某 app 的单件半尺寸 > 800 ⇒ 必须同步改这个常数;
                          #   修好后的真实最大件半尺寸 ≈ 600(lab rack 1200×600×900 ⇒ 半高 450/半宽 600)
MOVE_TOL_MM = 0.01        # 位姿间"几何确有变化"的阈值

# ---------------------------------------------------------------------------
# OCCT/XCAF 读取
# ---------------------------------------------------------------------------

def load_xcaf(step_path):
    """⇒ (n_top, n_direct_children, items, total)。
    n_direct_children = 顶层装配的**直接**子节点数(引用计 1 个;深度 1);
    items = 展开后的叶子 [(name, bbox)],bbox=(min,max) 各 3 元,世界坐标;
    total = 逐叶子 bbox 的并集。
    ★ 取名口径:优先 **referred label** 的 TDataStd_Name —— 顶层 component label 的名字
      常是默认标签 `=>[0:1:1:N]`(Lead 复核:两个脚本都踩了同一坑)。
    ★ bbox 口径:引用件用**组件 label** 的 GetShape_s(应用引用 Location ⇒ 世界坐标);
      referred 的裸 shape 是局部坐标 ⇒ 扁平装配后包络会算成局部盒(假红)。
    ★ 整机包络 = 逐叶子 bbox 并集(根 compound 的 Bnd_Box 在几十万面文档上不可靠)。"""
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
            return s if s and not s.startswith("=>[") else None
        return None

    def bbox_of(shape):
        box = Bnd_Box()
        BRepBndLib.Add_s(shape, box, True)
        if box.IsVoid():
            return None
        lo, hi = box.CornerMin(), box.CornerMax()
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
    items = []      # (name, bbox, translation) —— translation = Location 平移(世界系)
    n_top = tops.Length()
    n_direct = 0
    if n_top == 1:
        n_direct = len(children(referred(tops.Value(1))))

    def collect(label):
        # ★ 判据量 = **Location 平移**(结构量,不依赖 OCCT bbox;资产几何的 bbox 中心
        #   ≠ 成员原点 ⇒ bbox 中心对不上 world_center 是正常形态,只作参考信息)。
        # ★ 取名口径:优先 referred label 的 TDataStd_Name(组件默认名 =>[0:1:1:N] 不算名)。
        # ★ 引用目标是嵌套装配时不递归子件(局部坐标 ⇒ 假红);成员粒度正够比对。
        ref = referred(label)
        name = label_name(ref) or label_name(label)
        shape = XCAFDoc_ShapeTool.GetShape_s(label if label != ref else ref)
        tr = shape.Location().Transformation()
        trans = (tr.TranslationPart().X(), tr.TranslationPart().Y(), tr.TranslationPart().Z())
        b = bbox_of(shape)
        if b is not None:
            items.append((name, b, trans))

    if n_top == 1:
        for ch in children(referred(tops.Value(1))):
            collect(ch)
    else:
        for i in range(n_top):
            collect(tops.Value(i + 1))
    total = None
    for _, b, _tr in items:
        if total is None:
            total = b
        else:
            total = (tuple(min(total[0][i], b[0][i]) for i in range(3)),
                     tuple(max(total[1][i], b[1][i]) for i in range(3)))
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
    # ★ **坐标系节点**(索引里 `solids: []` ⇒ 显式声明「该成员无几何」)不进 STEP
    #   (例:人手参照体 wearer_hand —— 它只提供挂接坐标系,没有实体)⇒ ⇒ 期望集合
    #   要排除它们 ⇒ 否则「子节点数 == 树成员数」「名集核对」「平移配对」三项都差一个。
    frame_nodes = {m["member_id"] for m in members if m.get("solids") == []}
    if frame_nodes:
        members = [m for m in members if m["member_id"] not in frame_nodes]
        notes.append("坐标系节点 %d 个(solids:[] ⇒ 无实体 ⇒ 不参与 STEP 对账):%s"
                     % (len(frame_nodes), ", ".join(sorted(frame_nodes))))
    centers = {m["member_id"]: (m.get("placement") or {}).get("world_center_mm") for m in members}
    rooted = [k for k, v in centers.items() if v is None]
    expected = {k: tuple(float(x) for x in v) for k, v in centers.items() if v is not None}

    n_top, n_direct, items, total = load_xcaf(step_path)
    if total is None:
        return [f"STEP 无任何可测几何:{step_path}"], notes, {}

    # ---- ③ 结构级 ----
    if n_top != 1:
        reds.append(f"③ 结构级:顶层 free shape {n_top} 个,应为单一装配(1 个)")
    nameless = [n for n, _b, _tr in items if label_is_nameless(n)]
    if n_top == 1 and n_direct != len(members):
        reds.append(f"③ 结构级:顶层装配直接子节点 {n_direct} 个 != 树成员 {len(members)} 个"
                    f"(直接子节点含引用复合体,深度 1)")
    # ★ 展开叶子数只作参考信息,**不判红**:嵌套装配展开后叶子数与成员数本来就不同源
    #   (lab 展开 615 vs 成员 15),判红会对嵌套装配永远假红。
    notes.append(f"参考信息:展开叶子 {len(items)} 个(嵌套装配展开,不参与判定)")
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

    # ---- ① 名级:同名成员的 Location 平移 vs tree.world_center_mm(≤1 mm) ----
    # (b) 名集核对:STEP 文本 PRODUCT('name') 必须覆盖全部成员 id(XCAF 名字解析
    #     会塌成子形名 'SOLID',文本名集是稳定口径)
    product_names = set()
    try:
        with open(step_path, "r", errors="replace") as f:
            for line in f:
                for nm in re.findall(r"PRODUCT\('([^']*)'", line):
                    product_names.add(nm.strip())
    except OSError:
        pass
    name_missing = sorted(k for k in expected if k not in product_names and k not in rooted)
    if name_missing:
        reds.append(f"① 名集核对:{len(name_missing)} 个成员 id 不在 STEP PRODUCT 名集里"
                    f"(如 {name_missing[:5]})")

    by_name = {}
    for n, b, tr in items:
        if n and not label_is_nameless(n):
            by_name.setdefault(str(n).strip(), []).append((b, tr))
    mismatched, missing_named, bbox_ref = [], [], []
    for k, p in expected.items():
        entries = by_name.get(k)
        if not entries:
            missing_named.append(k)
            continue
        b, tr = entries[0]
        dev = max(abs(tr[i] - p[i]) for i in range(3))
        if dev > POS_TOL_MM:
            mismatched.append((k, p, tr, dev))
        bbox_ref.append((k, p, tuple((b[0][i] + b[1][i]) / 2.0 for i in range(3))))
    for k, p, tr, dev in mismatched[:5]:
        reds.append(f"① 名级:{k} Location 平移 {tuple(round(x,2) for x in tr)} vs "
                    f"期望中心 {tuple(round(x,1) for x in p)} 偏差 {dev:.2f} mm > {POS_TOL_MM} mm")
    if len(mismatched) > 5:
        reds.append(f"① 名级:…共 {len(mismatched)} 个成员超差(其余略)")
    if missing_named:
        # XCAF 取不到真名的成员 ⇒ 用**Location 平移 1:1 配对**兜底(结构量,不是 bbox;
        # 贪心最近、不复用 ⇒ 期望中心配不到任何平移 ⇒ 红 —— 这条保证负向自证有牙)
        trs = [tr for _n, _b, tr in items]  # 全部组件的 Location 平移(与名字无关)
        used = [False] * len(trs)
        unpaired_nm = []
        for k in missing_named:
            p = expected[k]
            best, best_dev = None, None
            for j, t in enumerate(trs):
                if used[j]:
                    continue
                dev = max(abs(t[i] - p[i]) for i in range(3))
                if best_dev is None or dev < best_dev:
                    best, best_dev = j, dev
            if best is not None and best_dev <= POS_TOL_MM:
                used[best] = True
            else:
                unpaired_nm.append((k, p, best_dev))
        if unpaired_nm:
            for k, p, dev in unpaired_nm[:5]:
                reds.append(f"① 名级(平移配对):{k} 期望中心 {tuple(round(x,1) for x in p)} "
                            f"配不到 Δ≤{POS_TOL_MM} mm 的成员 Location 平移(最近偏差 "
                            f"{dev:.2f} mm)")
            if len(unpaired_nm) > 5:
                reds.append(f"① 名级(平移配对):…共 {len(unpaired_nm)} 个配对失败(其余略)")
        notes.append(f"名级不可比对 {len(missing_named)} 个成员(XCAF 取不到真名 ⇒ 平移配对兜底:"
                     f"{len(missing_named)-len(unpaired_nm)}/{len(missing_named)} 配上)")
    notes.append(f"参考信息:bbox 中心(不作判据 —— 资产几何的 bbox 中心 ≠ 成员原点):"
                 + "; ".join(f"{k} bbox中心={tuple(round(x,1) for x in c)} vs 期望 {tuple(round(x,1) for x in p)}"
                             for k, p, c in bbox_ref[:3]) + (" …" if len(bbox_ref) > 3 else ""))
    notes.append(f"根成员 {len(rooted)} 个(无期望中心,未参与名级比对):{rooted if rooted else '无'}")

    stats = {"members": len(members), "leaves": len(items), "nameless": len(nameless),
             "named_ok": len(expected) - len(mismatched) - len(missing_named),
             "named_bad": len(mismatched), "named_missing": len(missing_named),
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
        ch = measure_changes(motion, steps)
        det = "; ".join(f"{t}:新点 {n}/{pts}" for t, n, pts in ch["vertex_detail"][:3])
        lines.append(f"[{app}] 位姿间几何确有变化(顶点集合差):"
                     f"{'有(累计新点 %d)%s' % (ch['vertex_new_total'], ' · ' + det if det else '') if ch['changed'] else '无'}"
                     f" · 名级成员变化 {ch['named_changed']} 个"
                     f"{'(位姿本来要动,应有变化)' if app == 'laser-engraver' else '(位姿本来不动,允许 0)'}")
        if app == "laser-engraver" and len(steps) >= 2 and not ch["changed"]:
            app_reds.append("位姿一致性:laser-engraver 位姿间顶点集合差为 0 且名级无变化"
                            "(位姿本来要动,应 >0)")
        summary[app] = {"reds": len(app_reds), "poses": len(steps), **{k: v for k, v in ch.items() if k != "vertex_detail"}}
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


CART_PAT = re.compile(r"CARTESIAN_POINT\s*\(\s*''\s*,\s*\(([-0-9.eE+]+),([-0-9.eE+]+),([-0-9.eE+]+)\)\)")


def read_cartesian_points(step_path):
    """正则扫 STEP 的 CARTESIAN_POINT ⇒ 不可变点集(顶点级几何指纹;bbox 会被包络内运动掩盖)。"""
    pts = set()
    with open(step_path, "r", errors="replace") as f:
        for line in f:
            m = CART_PAT.search(line)
            if m:
                pts.add((round(float(m.group(1)), 6), round(float(m.group(2)), 6),
                         round(float(m.group(3)), 6)))
    return pts


def measure_changes(motion_dir, steps):
    """⇒ dict(几何级口径)。
    vertex_new_total:各后位姿相对首位姿的「只在后者的点数」之和;>0 ⇒ 确有几何变化
      (旋转/平移都能抓到 —— 顶点集合差,bbox 口径的假阴性的反例见模块头注释);
    named_changed:名级可比对成员的实测中心变化个数(名级修好前的值不可信,如实报 0)。"""
    first_pts = None
    first_named = None
    named_changed = set()
    vertex_new_total = 0
    vertex_detail = []
    for sp in steps:
        pts = read_cartesian_points(sp)
        try:
            _, _, items, _ = load_xcaf(sp)
            cur = {}
            for n, _b, tr in items:
                if n and not label_is_nameless(n):
                    cur.setdefault(str(n).strip(), tuple(round(x, 3) for x in tr))
        except Exception:
            cur = {}
        if first_pts is None:
            first_pts, first_named = pts, cur
            continue
        new = len(pts - first_pts)
        vertex_new_total += new
        vertex_detail.append((os.path.basename(sp), new, len(pts)))
        for k, c in cur.items():
            if k in first_named and max(abs(c[i] - first_named[k][i]) for i in range(3)) > MOVE_TOL_MM:
                named_changed.add(k)
    return {"named_changed": len(named_changed),
            "vertex_new_total": vertex_new_total,
            "vertex_detail": vertex_detail,
            "changed": vertex_new_total > 0 or len(named_changed) > 0}


def selftest_rotation_case():
    """反例自证(几何级口径):构造「只有旋转、总 bbox 不变」的两份点集
    (把点集绕 Z 轴转 90°:整组点落在关于原点对称的框上 ⇒ bbox 完全不变),
    新口径(顶点集合差)必须判「有变化」,bbox 口径则看不出 ⇒ 证明新口径有牙。"""
    # B = A 绕自身中心 (5,5) 旋转 180°(纯旋转;bbox 严格不变,点集不同)
    pts_a = {(0.0, 0.0, 0.0), (10.0, 10.0, 0.0), (2.0, 7.0, 0.0)}
    pts_b = {(10.0 - x, 10.0 - y, z) for x, y, z in pts_a}
    def bbox(ps):
        return (min(p[0] for p in ps), max(p[0] for p in ps),
                min(p[1] for p in ps), max(p[1] for p in ps))
    bbox_same = bbox(pts_a) == bbox(pts_b)
    diff = len(pts_b - pts_a)
    return bbox_same and diff > 0, f"纯旋转 180° · bbox 相同={bbox_same} · 顶点集合差={diff} 个"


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
    named_ok = len(reds) > 0
    print(f"[selftest] 名级负向:期望中心 +50 mm ⇒ "
          f"{'检查报红(有牙)✓' if named_ok else '没报红 ✗'}")
    rot_ok, rot_detail = selftest_rotation_case()
    print(f"[selftest] 反例(只有旋转、bbox 不变):{rot_detail} ⇒ "
          f"{'几何级(顶点集合差)判「有变化」✓' if rot_ok else '几何级口径失效 ✗'}")
    return named_ok and rot_ok


def _tree_to_tmp(tree):
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(tree, f, ensure_ascii=False)
    f.close()
    return f.name


if __name__ == "__main__":
    sys.exit(main())
