#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_assembly_docs.py —— 装配顺序(order.json)与紧固件清单(fasteners.json)。

真源:design/joints.json(96 个连接 = 榫卯 53 + 销 26 + 卯槽 15 + 胶 2;kind 字段)+ 
design/parts.json(件角色)+ catalog/part_members.json(件↔成员)。

★ 诚实口径(不假装):本车主体是**胶合 + ⌀3 定位销 + 榫卯**,joints.json 里**没有任何螺纹
  紧固件类**(M2.5 螺钉孔已在 P-G11a 删除:电池仓内无立足材料,改由 2×⌀3 压条销承担)⇒
  `fasteners.json` 的 threaded_fasteners = **0 件**是**如实结论**,依据见文件内
  `evidence`(joints.json kind 分布 + parts.json 备注原文)。

用法:python3 apps/flap-plane/tools/build_assembly_docs.py [--check]
"""
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def load(rel):
    with open(os.path.join(APP, rel), encoding="utf-8") as fh:
        return json.load(fh)


def build():
    joints = load("design/joints.json")["joints"]
    by_kind = collections.defaultdict(list)
    for j in joints:
        by_kind[j.get("kind", "?")].append(j)

    # ---- order.json:装配顺序(基体 → 榫卯 → 卯槽 → 销 → 胶) ----
    # 顺序依据:joints.json 的连接类型即装配工序(榫卯=拼接/卯槽=让位座/销=定位/胶=固定);
    # 基体 = deck_01(机身平台,parts.json 第一件、多数 joint 的参照件)。
    def members_of(js):
        out = []
        for j in js:
            for m in j.get("members", []):
                if m not in out:
                    out.append(m)
        return out

    stages = [
        {"stage": 1, "action": "基体就位(平台/梁/墙)", "joints": [],
         "members": ["deck_01", "rail_l_01", "rail_r_01", "nose_beam_01", "tail_beam_01", "mid_wall_01"],
         "basis": "design/parts.json role=structure 的主体板件;榫卯的承接基体"},
        {"stage": 2, "action": "榫卯拼接(tongue_slot,53 处:榫头外凸入卯槽,无胶无销)",
         "joints": [j["id"] for j in by_kind.get("tongue_slot", [])],
         "members": members_of(by_kind.get("tongue_slot", [])),
         "basis": "joints.json kind=tongue_slot"},
        {"stage": 3, "action": "卯槽座安装(mortise,15 处:盲卯槽第二道铣后胶/销座)",
         "joints": [j["id"] for j in by_kind.get("mortise", [])],
         "members": members_of(by_kind.get("mortise", [])),
         "basis": "joints.json kind=mortise"},
        {"stage": 4, "action": "⌀3 定位销压入(pin,26 处:铰销/曲柄销/压条销)",
         "joints": [j["id"] for j in by_kind.get("pin", [])],
         "members": members_of(by_kind.get("pin", [])),
         "basis": "joints.json kind=pin"},
        {"stage": 5, "action": "胶接固定(胶 2 处,均在白名单:电机座 + 电池仓,其余零胶)",
         "joints": [j["id"] for j in by_kind.get("glue", [])],
         "members": members_of(by_kind.get("glue", [])),
         "basis": "joints.json kind=glue(白名单胶 2/2;parts.json meta.glue_note)"},
    ]
    order = {
        "schema": "flap-plane-assembly-order/1.0",
        "app": "flap-plane",
        "generated": "2026-12-27",
        "generator": "apps/flap-plane/tools/build_assembly_docs.py(--check 守卫)",
        "source_of_truth": "design/joints.json(96 个连接:榫卯 53 + 销 26 + 卯槽 15 + 胶 2;kind 字段)",
        "note": "★ 顺序是**连接类型分阶段**的成员级顺序(与四台 G4『成员级装配顺序』同口径);件级次序(同 stage 内先后)需要工艺排程,本轮不做 ⇒ 显式登记",
        "stages": stages,
    }

    # ---- fasteners.json:紧固件清单(如实:0 件螺纹紧固件) ----
    fasteners = {
        "schema": "flap-plane-fasteners/1.0",
        "app": "flap-plane",
        "generated": "2026-12-27",
        "generator": "apps/flap-plane/tools/build_assembly_docs.py(--check 守卫)",
        "threaded_fasteners": [],
        "threaded_count": 0,
        "alternative_positioning": {
            "pin_joints": 26,
            "pin_spec": "⌀3 定位销(ISO 2338 / DIN 6325 m6;压条销 ×2、铰销 ×2、曲柄销 ×2、连杆销 ×4、其余为轴承/齿轮定位)",
            "tongue_mortise": "榫卯 53 + 卯槽 15(木作主体连接)",
            "glue_whitelist": 2,
            "glue_note": "白名单胶 2/2:电机座 + 电池仓(joints.json kind=glue);其余全系统零胶",
        },
        "evidence": {
            "kinds_in_joints_json": dict(collections.Counter(j.get("kind", "?") for j in joints)),
            "screw_history": "M2.5 螺钉孔 ×2 曾登记于电池仓,已在 P-G11a 删除(螺钉在电池槽空腔无立足材料 ⇒ 改由 2×⌀3 压条销承担;出处 design/parts.json bay_01 备注原文)",
            "conclusion": "全系统 **0 件螺纹紧固件**(零胶白名单 2 处除外的一切固定 = 榫卯 + ⌀3 销)⇒ 无扭矩表需求",
        },
        "torque_plan": None,
        "torque_plan_note": "无螺纹紧固件 ⇒ 无扭矩计划(order_readiness/torque_plan.py 若要求,按 0 件登记)",
    }
    return {"manufacturing/order.json": order, "manufacturing/fasteners.json": fasteners}


def main():
    check = "--check" in sys.argv
    outs = build()
    bad = 0
    for rel, data in outs.items():
        path = os.path.join(APP, rel)
        new = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
        if check:
            old = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
            if old != new:
                bad += 1
                print("[FAIL] %s 漂移" % rel)
            else:
                print("  OK   %s" % rel)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(new)
            print("written", rel)
    if check:
        print("== build_assembly_docs --check: %d 件, %d 漂移" % (len(outs), bad))
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    import collections
    sys.exit(main())
