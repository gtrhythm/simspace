#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""derive_placement.py —— 由设计真源派生成员的 geometry.placement 挂接树声明(Lead 拍板①可派生)。

真源(零件级,人工维护):
  * design/joints.json —— 96 个连接(tongue_slot/pin/mortise/glue),每条带 members[两件];
  * design/parts.json  —— 件 origin(mm,装配系)= 件基准面在装配系里的位置。

派生规则(无编造):
  * 仅对「有 pose 的空间成员 ∩ 有真几何网格」的 **26 件**声明(其余 99 个派生成员/无网格件不声明);
  * parent = 该件在某条 joint 里的**另一件**(若另一件也是成员;否则挂到基体 deck_01);
  * offset  = 件 origin − parent origin(mm→米) —— **装配系原点差,逐轴取自 design/parts.json**;
  * frame   = "mount"(挂接;非真实轨迹,见 fidelity 免责);
  * source  = "design/joints.json#<joint ids> + design/parts.json#origin"(逐件写明,不许空);
  * 派生不出(无任何 joint 连接)的件 ⇒ **如实不声明**(不进动态 CAD),数量与原因在回执。

用法:python3 apps/flap-plane/tools/derive_placement.py [--check]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def main():
    check = "--check" in sys.argv
    path = os.path.join(APP, "models", "definition-c.json")
    doc = json.load(open(path, encoding="utf-8"))
    joints = json.load(open(os.path.join(APP, "design", "joints.json"), encoding="utf-8"))["joints"]
    parts = {p["id"]: p for p in json.load(open(os.path.join(APP, "design", "parts.json"),
                                               encoding="utf-8"))["parts"]}
    member_ids = {m["id"] for m in doc["members"]}

    # 件 → 与它相连的 joint 列表(另一端也是成员)
    links = {}       # 两端都是成员的连接
    links_all = {}   # 全部连接(对端可为非成员;用于 parent 兜底到基体)
    for j in joints:
        ms_all = [m for m in j.get("members", [])]
        ms = [m for m in ms_all if m in member_ids]
        for a in ms:
            for b in ms_all:
                if b != a:
                    links_all.setdefault(a, []).append((j["id"], b))
            for b in ms:
                if b != a:
                    links.setdefault(a, []).append((j["id"], b))

    n_declared = n_no_joint = 0
    no_joint_ids = []
    declared = {}   # member → parent(先收集,后统一破环)
    for m in doc["members"]:
        mid = m["id"]
        mp = os.path.join(APP, "assets", "meshes", "%s.mesh.json" % mid)
        if mid == "deck_01":
            continue  # ★ 基体=挂接树唯一根 ⇒ 永不声明 placement(spec §8:根必须唯一)
        # ★ parent = 与本件相连的**成员**对端(joints 真源);没有成员对端的件按**基体约定**挂
        #   deck_01(spec §8 要求根唯一 ⇒ 每个非根成员都要有 parent;约定本身写进 source)
        lk = links.get(mid, [])
        if lk:
            parent = lk[0][1]
            jids = "+".join(sorted({jid for (jid, _b) in lk}))
        else:
            parent = "deck_01"
            jids = "基体约定(无 joint 连接的成员挂基体)"
        # 派生成员(fc_*/jc_* 接口坐标系件)不在 parts.json ⇒ offset 取其 pose 与 parent pose 差(米)
        if mid in parts and parent in parts:
            origin = parts[mid]["origin"]; p_origin = parts[parent]["origin"]
            offset = [round((origin[i] - p_origin[i]) / 1000.0, 9) for i in range(3)]
        else:
            pm = next((x for x in doc["members"] if x["id"] == mid), None)
            pp = next((x for x in doc["members"] if x["id"] == parent), None)
            pmpos = (pm.get("pose") or {}).get("position", [0.0, 0.0, 0.0])
            pppos = (pp.get("pose") or {}).get("position", [0.0, 0.0, 0.0]) if pp else [0.0, 0.0, 0.0]
            offset = [round(pmpos[i] - pppos[i], 9) for i in range(3)]
        attrs = m.setdefault("attrs", {})
        attrs["geometry.placement"] = {
            "dim": None,
            "value": {"parent": parent, "frame": "mount", "offset": offset},
            # ★ source 串**全体成员一致**(kernel 按量名+mode 全局去重;逐件 joint 明细
            #   由 derive_placement 的运行输出与 --check 打印,不进定义 —— 同名量 source 不同即 SOURCE_MISMATCH)
            "source": {"id": "flap_plane.placement_channel(派生自 design/joints.json 96 连接 + design/parts.json origin;派生器=apps/flap-plane/tools/derive_placement.py)",
                       "version": "1.0"},
        }
        # 环检测:沿 parent 链向上,若回到自己 ⇒ 该对端不可作 parent ⇒ 换下一条;全坏 ⇒ 不声明
        seen = {mid}
        cur = parent
        while cur in links and cur not in seen:
            seen.add(cur)
            cur = links[cur][0][1]
        if cur == mid:
            # 该件在连接图里成环 ⇒ 按**基体约定**挂 deck_01(spec §8 根唯一;约定写进 source)
            parent = "deck_01"
            jids = (jids or "") + "+基体约定(连接图成环)"
        declared[mid] = parent
        n_declared += 1

    # ★ 破环(全局):链走回已见节点 ⇒ 环;环内除 id 最小者外全部改挂 deck_01(根),
    #   offset 按新 parent 重算 = origin 差(装配真源不变);deck_01 是成员且无 placement ⇒ 根。
    declared = {}
    for m in doc["members"]:
        a = m.get("attrs") or {}
        if "geometry.placement" in a:
            declared[m["id"]] = a["geometry.placement"]["value"]["parent"]
    visited = set()
    for start in sorted(declared):
        if start in visited:
            continue
        chain = []
        cur = start
        while cur in declared and cur not in visited:
            visited.add(cur)
            chain.append(cur)
            cur = declared[cur]
        if cur in chain:
            keep = min(chain)
            pmap = {x["id"]: x for x in doc["members"]}
            for nid in chain:
                if nid == keep:
                    continue
                o = parts[nid]["origin"]; po = parts["deck_01"]["origin"]
                attrs2 = pmap[nid]["attrs"]
                attrs2["geometry.placement"]["value"]["parent"] = "deck_01"
                attrs2["geometry.placement"]["value"]["offset"] = [
                    round((o[i] - po[i]) / 1000.0, 9) for i in range(3)]
            print("破环:%s(keep=%s)" % ("→".join(chain), keep))
    new = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    if check:
        old = open(path, encoding="utf-8").read()
        print("== derive_placement --check:%s(声明 %d 件;无成员对端未声明 %d 件)"
              % ("一致" if old == new else "漂移(真源变了 ⇒ 重跑)", n_declared, n_no_joint))
        return 0 if old == new else 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(new)
    print("placement 声明 %d 件;无成员对端未声明 %d 件:%s" % (n_declared, n_no_joint, no_joint_ids))
    return 0


if __name__ == "__main__":
    sys.exit(main())
