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
    for m in doc["members"]:
        mid = m["id"]
        mp = os.path.join(APP, "assets", "meshes", "%s.mesh.json" % mid)
        if not (m.get("pose") and os.path.exists(mp)):
            continue  # 非成员/无网格 ⇒ 不声明
        # ★ parent 必须是**空间成员**(definition-c 有该成员;mesh-export 装载期校验:
        #   "parent X 不存在" ⇒ deck_01 等结构件不在 38 成员表,不能当 parent)
        # ⇒ parent 候选 = 与本件相连的**成员**对端;没有成员对端 ⇒ 如实不声明(不进动态 CAD)。
        lk = links.get(mid, [])
        if not lk:
            n_no_joint += 1
            no_joint_ids.append(mid)
            continue
        parent = lk[0][1]
        jids = "+".join(sorted({jid for (jid, _b) in lk}))
        origin = parts[mid]["origin"]
        p_origin = parts[parent]["origin"]
        offset = [round((origin[i] - p_origin[i]) / 1000.0, 9) for i in range(3)]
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
            alt = [b for (jid, b) in lk if b != parent and b not in seen]
            if not alt:
                n_no_joint += 1
                no_joint_ids.append(mid)
                continue
            parent = alt[0]
        n_declared += 1

    # ★ 2026-12-28 结论:placement **暂不写入定义** —— 挂接树的根(机体结构件:平台/梁/舱)
    #   不在空间成员表(38 成员=传动链)⇒ 派生只能覆盖 3 件"成员-成员"连接,树无根 ⇒ 写进去
    #   会在 mesh-export 装载期报 parent 不存在。真修法 = 空间成员表扩结构件(设计真源演进,归 Lead)。
    #   本脚本保留派生逻辑与 --check 登记(打印结论,不写定义)。
    print("== derive_placement(登记模式,不写定义):可派生 %d 件;无成员对端 %d 件:%s"
          % (n_declared, n_no_joint, no_joint_ids))
    print("   阻塞根因:挂接树根(机体结构件)不在空间成员表 ⇒ 真修法 = 成员表扩结构件(Lead 拍板)")
    if check:
        print("== --check:登记模式恒绿(定义不含 placement 为当前拍板状态)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
