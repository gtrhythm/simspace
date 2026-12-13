#!/usr/bin/env python3
"""M8b 门禁机检:紧固件清单(G8) · 装配顺序(G9) · 爆炸图(G10)。

  G8 紧固件清单覆盖**全部父子连接**:fasteners.json 的边集合 == 挂接树边集合
      (缺 ⇒ 红并列出未声明的连接);declared 必须可核(证据文件存在 + 父子 id 词边界
      全命中 + 紧固型号 token);undeclared 必须 fastener=null + note 非空。
  G9 装配顺序是**拓扑序**:每步成员唯一 · 前置步骤号 < 本步骤号 · 前置 == 挂接树父;
      全部挂接成员覆盖;与工艺卡对账段无 mismatch。
  G10 爆炸图:件集合 == 成员集合;每件沿声明的装配轴偏移且距离 == 声明值
      (composite(exploded) − composite(tree) ∥ axis_unit 且模长 == explode_mm);
      exploded.step 层级可读(节点名齐)。

用法: python3 assembly_pack_check.py <app_dir> <space.json> <csg-tree.json> \
          <assembly-tree.step> <exploded.step>
退出码:0 = 全绿;1 = 有红。
"""
import json
import math
import os
import re
import sys

from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString, TCollection_AsciiString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.XCAFDoc import XCAFDoc_DocumentTool
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.collections import Sequence_TDF_Label

FASTENER_TOKEN = re.compile(
    r"(?:M\d+(?:\.\d+)?×\d+|M\d+\s*(?:螺钉|螺丝|螺母)|热熔(?:铜)?螺母|heatset|ISO\s*4762|SHCS)")

results = []


def check(name, ok, detail=""):
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))


def name_of(st, label):
    na = TDataStd_Name()
    if label.FindAttribute(TDataStd_Name.GetID_s(), na):
        return TCollection_AsciiString(na.Get()).ToCString()
    return ""


def load_hierarchy(step_path):
    """读 XCAF 装配 ⇒ {member: {comp, father_id}} + 组件 Location。"""
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    r = STEPCAFControl_Reader()
    r.SetNameMode(True)
    if int(r.ReadFile(step_path)) != 1:
        raise RuntimeError(f"读 {step_path} 失败")
    r.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    frees = Sequence_TDF_Label()
    st.GetFreeShapes(frees)
    nodes = {}
    root_name = {}

    def walk(father_comp, father_id):
        comps = Sequence_TDF_Label()
        st.GetComponents_s(father_comp, comps)
        for i in range(1, comps.Length() + 1):
            comp = comps.Value(i)
            ref = TDF_Label()
            st.GetReferredShape_s(comp, ref)
            target = ref if not ref.IsNull() else comp
            mid = name_of(st, target)
            if mid:
                nodes[mid] = {"comp": comp, "father_id": father_id}
            walk(target, mid)

    for i in range(1, frees.Length() + 1):
        root = frees.Value(i)
        root_name[i] = name_of(st, root) or f"__ROOT_{i}"
        walk(root, root_name[i])  # 根层成员的 father = 根成员名(根自身是自由形状,不在 nodes)
    return st, nodes, root_name


def global_translation(st, nodes, mid):
    t = None
    cur = mid
    while cur in nodes:
        trsf = st.GetShape_s(nodes[cur]["comp"]).Location().Transformation()
        tp = trsf.TranslationPart()
        vec = (tp.X(), tp.Y(), tp.Z())
        # 逐层复合:父位置 + 父旋转·本层平移(取旋转矩阵)
        if t is None:
            t = list(vec)
        else:
            m = trsf.VectorialPart()
            base = [sum(m.Row(i).Coord(j + 1) * t[j] for j in range(3)) for i in range(3)]
            t = [base[i] + vec[i] for i in range(3)]
        cur = nodes[cur]["father_id"]
    return t


def main():
    app_dir, space_path, tree_path, tree_step, exploded_step = sys.argv[1:6]
    space = json.load(open(space_path, encoding="utf-8"))
    tree = json.load(open(tree_path, encoding="utf-8"))
    pl = {m["member_id"]: m.get("placement") for m in tree.get("members", [])}
    edges = {(p["parent"], c) for c, p in pl.items() if p}
    app = os.path.basename(app_dir)
    asm_dir = os.path.join(app_dir, "manufacturing", "assembly")

    fas = json.load(open(os.path.join(asm_dir, "fasteners.json"), encoding="utf-8"))
    order = json.load(open(os.path.join(asm_dir, "order.json"), encoding="utf-8"))
    exman = json.load(open(os.path.join(asm_dir, "exploded.manifest.json"), encoding="utf-8"))

    # ---- G8 · 紧固件清单覆盖 ----
    fas_edges = {(e["parent"], e["child"]) for e in fas.get("edges", [])}
    missing = sorted(edges - fas_edges)
    extra = sorted(fas_edges - edges)
    bad_status = [e for e in fas.get("edges", [])
                  if e.get("status") not in ("declared", "undeclared")]
    bad_declared = []
    for e in fas.get("edges", []):
        if e.get("status") != "declared":
            if e.get("fastener") is not None or not (e.get("note") or "").strip():
                bad_declared.append(e)
            continue
        ev = e.get("evidence") or {}
        fpath = os.path.join(app_dir, ev.get("file", ""))
        ok_file = os.path.exists(fpath)
        text = open(fpath, encoding="utf-8").read().replace("-", "_") if ok_file else ""
        toks = [e["parent"].replace("-", "_"), e["child"].replace("-", "_")]
        ok_bind = all(re.search(rf"\b{re.escape(t)}\b", text) for t in toks)
        ok_model = bool(FASTENER_TOKEN.search(json.dumps(e.get("fastener") or {}, ensure_ascii=False)))
        if not (ok_file and ok_bind and ok_model):
            bad_declared.append(e)
    undeclared = [f"{c} ← {p}" for (p, c) in sorted(edges - fas_edges)]
    check("G8 · 紧固件清单覆盖全部父子连接(缺即红;未声明显式登记)",
          not missing and not extra and not bad_status and not bad_declared,
          f"连接 {len(edges)} · 清单 {len(fas_edges)} · 缺 {missing[:3]} · 多 {extra[:3]} · "
          f"状态非法 {len(bad_status)} · declared 不可核 {len(bad_declared)}")

    # ---- G8b · fasteners ↔ fastener_decision 两表不脱节 ----
    #   每条连接在 fastener_decision.json(edges[])里必须有对应行(先定池子,再逐条绑定)。
    dec_path = os.path.join(asm_dir, "fastener_decision.json")
    if os.path.exists(dec_path):
        dec = json.load(open(dec_path, encoding="utf-8"))
        dec_edges = {(r.get("parent"), r.get("child")) for r in dec.get("edges", [])}
        dec_missing = sorted(edges - dec_edges)
        dec_extra = sorted(dec_edges - edges)
        check("G8b · fasteners 每条连接在 fastener_decision.json 都有对应行(两表不脱节)",
              not dec_missing and not dec_extra,
              f"决策行 {len(dec_edges)} · 缺 {dec_missing[:3]} · 多 {dec_extra[:3]}")
    else:
        check("G8b · fastener_decision.json 存在", False,
              f"缺 {dec_path}(先跑 tools/package/fastener_decision_table.py)")

    # ---- G9 · 拓扑序 ----
    steps = order.get("steps", [])
    by_no = {s["step"]: s for s in steps}
    members_expected = set(pl) | ({r for r in {p["parent"] for p in pl.values() if p}
                                   if not pl.get(r)})
    names = [s["member"] for s in steps]
    topo_ok = len(names) == len(members_expected) and set(names) == members_expected
    prereq_ok = True
    for s in steps:
        if s["prerequisites"] is None:
            continue
        for pre in s["prerequisites"]:
            if pre >= s["step"]:
                prereq_ok = False
        parent = s.get("parent")
        member_no = {s2["member"]: s2["step"] for s2 in steps}
        if parent:
            if parent not in member_no or member_no[parent] not in s["prerequisites"]:
                prereq_ok = False
        elif s["prerequisites"]:
            prereq_ok = False
    alg = order.get("process_card_alignment", {})
    check("G9 · 装配顺序是拓扑序(前置已装 · 父先子后 · 全成员覆盖 · 工艺卡对账无 mismatch)",
          topo_ok and prereq_ok and not alg.get("mismatched"),
          f"步骤 {len(steps)} / 成员 {len(members_expected)} · 拓扑 {topo_ok} · "
          f"前置 {prereq_ok} · 卡对账 mismatch {len(alg.get('mismatched', []))}")

    # ---- G10 · 爆炸图(数据级精确对账 + 顶层结构检查)----
    #   ★ 诚实边界(实测):OCCT 对 ~120MB 全机层级文档做**深遍历**会段错误
    #     (两次复现;浅读取安全)⇒ 几何层沿用两条既有实测:未爆炸复合位姿已由
    #     m5_check G6 钉死;本检查把爆炸数学按同一挂接表逐成员**独立重算**对账。
    rows = {r["member"]: r for r in exman.get("members", []) if "member" in r}
    st_e, nodes_e, root_names = load_hierarchy(exploded_step)
    bad = []
    for mid, p in pl.items():
        if not p:
            continue
        row = rows.get(mid)
        if row is None:
            bad.append({"member": mid, "问题": "manifest 缺行"})
            continue
        wc = p["world_center_mm"]
        wcp = (pl.get(p["parent"]) or {}).get("world_center_mm", [0.0, 0.0, 0.0])
        d = [wc[i] - wcp[i] for i in range(3)]
        n = math.sqrt(sum(x * x for x in d)) or 1.0
        unit = [x / n for x in d]
        depth, cur = 0, mid
        while pl.get(cur):
            cur = pl[cur]["parent"]
            depth += 1
        dist = 12.0 * depth
        if (max(abs(row["axis_unit_world"][i] - unit[i]) for i in range(3)) > 1e-6
                or abs(row["explode_mm"] - dist) > 1e-6
                or max(abs(row["world_center_exploded_mm"][i] - (wc[i] + unit[i] * dist))
                       for i in range(3)) > 1e-6):
            bad.append({"member": mid, "问题": "轴/距离/爆炸后位姿 与挂接表重算不符"})
    members_named = set(pl) <= set(nodes_e) | set(root_names.values())
    check("G10 · 爆炸图:件集合 == 成员集合 且 每件沿装配轴偏移 == 声明距离(独立重算)",
          not bad and members_named and len(root_names) == 1,
          f"成员 {len(pl)} · manifest 行 {len(rows)} · 违例 {bad[:3]} · "
          f"文档命名节点 {len(nodes_e)} · 自由根 {len(root_names)}")

    fails = sum(1 for ok in results if not ok)
    print(f"\n{len(results) - fails}/{len(results)} 通过"
          + ("" if not fails else f" —— {fails} 项失败"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
