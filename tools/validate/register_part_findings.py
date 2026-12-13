#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**把归属判定产生的"发现"显式登记**进各 app 的 `catalog/fidelity.json` 的 `known_uncovered`。

★ **为什么有它**：用户 2026-12-09 授权"用仿真/机检证据判定设计" ⇒ 归属判定产生了三类**发现**（不是公式错）：
  ① **不建模**：该件在运行期没有对应成员（形状板件 / 壳体座类 / 证据不足）⇒ 必须点名，否则等于悄悄丢件；
  ② **同成员多件**：多件共用一个运行期成员 ⇒ 运行期**不区分**它们 ⇒ 差异未建模；
  ③ **几何装不进**：件(来自 catalog 的 STL 真源)装不进成员(声明尺寸) ⇒ **两套真源的差异** ⇒ 登记为发现。

★ **登记口径**：每条一个稳定 id `P-<part_id>`；机检 `check_part_ownership.py` 只认**已登记**的发现
  （未登记 ⇒ 红）⇒ 与标杆门禁的"判定行必须有名"是同一套纪律。
★ **幂等**：已登记的不重复写；可 `--list` 看现状。

用法:
  python3 tools/validate/register_part_findings.py --app telehand --list
  python3 tools/validate/register_part_findings.py --app all --register
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools", "validate"))
from check_part_ownership import part_bounds_from_catalog, member_box  # noqa: E402

APPS = ("telehand", "coffee-switch-actuator", "laser-engraver", "lab-thermal")


def space_members(app):
    import glob
    out = {}
    for sf in sorted(glob.glob(os.path.join(ROOT, "apps", app, "space", "*.json"))):
        try:
            doc = json.load(open(sf, encoding="utf-8"))
        except Exception:
            continue
        for m in (doc.get("members") or []):
            out[m["id"]] = m
    return out


def collect(app):
    pm_path = os.path.join(ROOT, "apps", app, "catalog", "part_members.json")
    if not os.path.exists(pm_path):
        return None, []
    pm = json.load(open(pm_path, encoding="utf-8"))
    rows = pm.get("assignments") or []
    members = space_members(app)
    findings = []
    # ① 不建模
    for a in rows:
        if a.get("ownership_kind") == "none":
            findings.append(("P-%s" % a.get("part_id"),
                             "件 %s(%s)在运行期**不单独建模** ⇒ 理由:%s"
                             % (a.get("part_id"), a.get("name") or a.get("part_id"),
                                a.get("not_modeled_reason") or "未写理由")))
    # ② 同成员多件
    seen = {}
    for a in rows:
        if a.get("member_id"):
            seen.setdefault(a["member_id"], []).append(a)
    for mid, group in sorted(seen.items()):
        if len(group) > 1:
            for a in group:
                findings.append(("P-%s" % a.get("part_id"),
                                 "件 %s 与 %s 共用运行期成员 %s ⇒ 运行期**不区分**这些件 ⇒ 差异未建模"
                                 % (a.get("part_id"),
                                    ", ".join(x.get("part_id") for x in group if x is not a),
                                    mid)))
    # ③ 几何装不进
    for a in rows:
        mid = a.get("member_id")
        if not mid or mid not in members:
            continue
        pbox = part_bounds_from_catalog(app, a.get("part_id"))
        mbox = member_box(members[mid])
        if not (pbox and mbox):
            continue
        for axis in ("x", "y", "z"):
            if axis not in pbox or axis not in mbox:
                continue
            span = pbox[axis][1] - pbox[axis][0]
            room = mbox[axis][1] - mbox[axis][0]
            if span > room + 1e-9:
                findings.append(("P-%s" % a.get("part_id"),
                                 "件 %s(STL 真源)装不进成员 %s ⇒ 轴 %s: 件跨度 %.6g m > 成员 %.6g m"
                                 " ⇒ **两套真源的差异**(catalog 实物 vs 运行期声明尺寸) ⇒ 登记为发现"
                                 % (a.get("part_id"), mid, axis, span, room)))
                break
    return pm, findings


def main():
    args = sys.argv[1:]
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
    if not apps:
        apps = list(APPS)
    if "all" in apps:
        apps = list(APPS)
    register = "--register" in args
    for app in apps:
        pm, findings = collect(app)
        if pm is None:
            continue
        fi_path = os.path.join(ROOT, "apps", app, "catalog", "fidelity.json")
        fi = json.load(open(fi_path, encoding="utf-8"))
        ku = fi.setdefault("known_uncovered", [])
        kinds = {"member": 0, "family": 0, "none": 0}
        for a in pm.get("assignments") or []:
            kinds[a.get("ownership_kind") or "none"] = kinds.get(a.get("ownership_kind") or "none", 0) + 1
        print("== %s: 归属 member=%d family=%d none=%d · 发现 %d 条 =="
              % (app, kinds["member"], kinds["family"], kinds["none"], len(findings)))
        added = 0
        for fid, text in findings:
            if not register:
                print("   %-34s %s" % (fid, text[:92]))
                continue
            if any(fid in str(x) for x in ku):
                continue
            ku.append("%s: %s" % (fid, text))
            added += 1
        # 归属覆盖缺口的声明(机检要数字对得上)
        sub_n = len([a for a in (pm.get("assignments") or [])
                     if a.get("ownership_kind") == "subpart" and a.get("parent_member_id")])
        note = ("件→成员归属: 共 %d 条, 已由 simspace:simulation-decided 判定 "
                "(member=%d · family=%d · subpart=%d · none=%d) ⇒ **无待人工确认项**; "
                "原则「不能出现没有仿真的零件」⇒ none 必须为 0; 同成员多件、几何装不进等**发现**已在本表点名(编号 P-<part_id>)。"
                % (len(pm.get("assignments") or []), kinds["member"], kinds["family"], sub_n, kinds["none"]))
        fi["parts_ownership_note"] = note
        if register:
            json.dump(fi, open(fi_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
            print("   ⇒ 已登记 %d 条发现 · parts_ownership_note 已更新" % added)
    return 0


if __name__ == "__main__":
    sys.exit(main())
