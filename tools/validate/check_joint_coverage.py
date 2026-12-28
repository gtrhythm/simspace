#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**关系覆盖度对账门禁** —— 关系的**三个落点**必须互相不矛盾。

★ **为什么有这道门禁(2026-12-28 用户追问引出)**:
  用户问:「仿真跑通了 ⇒ 摩擦、配合、不穿模这些关系都没问题 ⇒ 螺丝孔/榫卯/过盈配合也该在里面
  ⇒ 为什么会出现"没有"的情况?还是说目前的系统和我的设计不一样?」
  ⇒ 实测答案:**框架完全能表达这些关系**(判据 `joint_fit_ok` / `joint_preload_ok` /
  `joint_face_hold_ok` / `dowel_fit_ok` / `dowel_play_ok` / `bearing_clearance_ok` /
  `gear_mesh_ok` / `no_slip_ok` / `prop_clearance_ok` / `tip_ok` 都在 flap-plane 里)⇒
  「没有」出现的**唯一**原因是:**关系落在了不同的落点,而只有一个落点会被仿真求值**。

★ **三个落点(实测 2026-12-28)**:
  | 落点 | 内容 | 会被仿真求值吗 |
  |---|---|---|
  | **S1 物理侧** | 空间定义里带 `attrs.joint_id` 的成员 | ✅ 会(有量 + 有判据) |
  | **S2 装配侧** | `apps/<app>/design/joints.json`(装配关系清单) | 间接(须经 S1) |
  | **S3 登记侧** | `apps/<app>/catalog/fidelity.json` 的 `relations` | ❌ **不会**(体例 = 假定 + 投影口径,无量无判据) |

  ⇒ ⇒ 「跑通 ⇒ 关系没问题」这条推论**只在 S1 成立**;S3 上的关系是**降级为假定**的
  (四台自己的 `assumes` 里明写「啮合正常(不判根切/干涉)」「接触成立(不判接触力学)」)。

★ **判定口径**:
  C1 S1 ⇄ S2 **双向差集必须为 0**(装配有而物理没有 ⇒ 跑通不覆盖它;物理有而装配没有 ⇒ 漏进框架)
  C2 **逐 kind 计数必须相等**(装配 `tongue_slot` ≡ 物理 `mortise_face` ⇒ 别名表 `KIND_ALIAS`)
  C3 S2 引用的 `members[]` 必须都存在于该 app 的空间成员集合(多空间 app 取**并集**)
  C4 S1 > 0 ⇒ 必须至少有一条**关系类判据**覆盖它(否则「声明了却没人判」)
  C5 S1 = 0 且 S3 = 0 ⇒ **未声明关系** ⇒ 必须有**显式登记**
     (`catalog/fidelity.json` 的 `known_boundaries`,code=`JOINT-COVERAGE`)⇒ 没有 ⇒ **判红**
     (★ 不许静默 0:「我没写关系」和「关系都判过了」在输出上必须长得不一样)
  C6 S1 = 0 且 S3 > 0 ⇒ **关系降级为假定**(仿真不覆盖)⇒ 必须**显式登记** ⇒ 没有 ⇒ **判红**
  C7 S3 的每条 relation 引用的成员必须存在(挂不上的关系 ⇒ 判红)

★ **诚实边界(本门禁管不到)**:
  · 「声明了」只保证它被求值与判定,**不保证「应当存在的全集」本身完备**
    ⇒ 完备性只能由**人**对着图纸/装配清单核 ⇒ 本门禁做的是「三个落点必须一致」,
    **不是**「清单本身对不对」(⇒ 后者属「人工真缺口」,见台账 §3cr 第 5 节)。
  · **纯几何特征**(倒角/圆角/拔模/退刀槽/螺纹牙型/沉孔)**没有对应物理量** ⇒ 仿真里没有它们
    ⇒ 它们的真源是**图纸/工艺**,不是仿真 ⇒ 本门禁也不管。
  · 本门禁**不新增系统概念**、不改扩展 C ABI、不动三动作/装载两阶段/判定记录四槽。

用法: python3 tools/validate/check_joint_coverage.py
退出码: 0 = 全绿(或有显式登记的未声明/降级); 1 = 有红项
"""

from __future__ import annotations

import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from app_registry import (  # noqa: E402
    explicit_exemption,
    load_app_list,
    red_line,
)

# ★ 装配侧 kind 与物理侧 kind 的**同物异名**表
#   ★ 方向**只能有一个**:一律归一到「装配口径」的 `tongue_slot`(榫槽 ≡ 榫面)
KIND_ALIAS = {
    "mortise_face": "tongue_slot",   # 榫面(物理口径) ≡ 榫槽(装配口径)
}

# ★ 「这条判据可能覆盖了关系」的关键词(判据 id / impl.id 里出现即算命中)
CRITERIA_HINTS = (
    "joint", "fit", "dowel", "bearing", "clearance", "contact", "mesh",
    "preload", "slip", "play", "interference", "gap", "press", "friction",
)


def _read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _canon_kind(kind: str) -> str:
    k = str(kind or "?").strip()
    return KIND_ALIAS.get(k, k)


def space_files(app):
    """该 app 的**全部**空间定义文件(多空间 app ⇒ 并集,不只清单里的那一份)。"""
    pat = os.path.join(ROOT, "apps", str(app), "space", "*.json")
    return sorted(glob.glob(pat))


def collect_physical(app):
    """S1 物理侧 + 全 app 成员集合 + 关系类判据命中。

    返回 `(joints, member_ids, crit_hits, n_space_files)`:
      joints    = `{joint_id: (member_id, kind)}`
      member_ids= 该 app 所有空间文件的成员 id 并集
      crit_hits = 命中关系关键词的判据 id 列表
    """
    joints, member_ids, crit_hits = {}, set(), []
    files = space_files(app)
    for path in files:
        try:
            doc = _read_json(path)
        except (OSError, ValueError):
            continue
        for m in doc.get("members") or []:
            mid = str(m.get("id") or "")
            member_ids.add(mid)
            attrs = m.get("attrs") or {}
            jid = attrs.get("joint_id")
            if not isinstance(jid, dict) or not jid.get("value"):
                continue
            kind = (attrs.get("joint_kind") or {}).get("value")
            joints[str(jid["value"])] = (mid, str(kind or "?"))
        for c in doc.get("criteria") or []:
            if not isinstance(c, dict):
                continue
            blob = " ".join([str(c.get("id") or ""),
                             str((c.get("impl") or {}).get("id") or "")]).lower()
            if any(h in blob for h in CRITERIA_HINTS):
                crit_hits.append(str(c.get("id") or ""))
    return joints, member_ids, crit_hits, len(files)


def collect_assembly(app):
    """S2 装配侧:`design/joints.json` ⇒ `({id: kind}, {id: [members...]})`;无文件 ⇒ 空。"""
    path = os.path.join(ROOT, "apps", str(app), "design", "joints.json")
    if not os.path.exists(path):
        return {}, {}, False
    doc = _read_json(path)
    joints = doc.get("joints") if isinstance(doc, dict) else doc
    kinds, members = {}, {}
    for j in joints or []:
        if not isinstance(j, dict):
            continue
        jid = str(j.get("id") or "")
        if not jid:
            continue
        kinds[jid] = str(j.get("kind") or "?")
        members[jid] = [str(x) for x in (j.get("members") or [])]
    return kinds, members, True


def collect_registered(app):
    """S3 登记侧:`catalog/fidelity.json` 的 `relations` ⇒ `{rel_id: members[]}`。"""
    path = os.path.join(ROOT, "apps", str(app), "catalog", "fidelity.json")
    if not os.path.exists(path):
        return {}
    try:
        doc = _read_json(path)
    except (OSError, ValueError):
        return {}
    rel = doc.get("relations")
    if not isinstance(rel, dict):
        return {}
    return {str(k): [str(x) for x in (v.get("members") or [])]
            for k, v in rel.items() if isinstance(v, dict)}


def check_app(app):
    """返回 (problems, notes, lines)。"""
    problems, notes, lines = [], [], []
    files = space_files(app)
    if not files:
        notes.append("  %-24s 跳过(没有空间定义文件)" % app)
        return problems, notes, lines

    phys, member_ids, crit_hits, n_files = collect_physical(app)
    asm_kinds, asm_members, have_asm = collect_assembly(app)
    reg = collect_registered(app)

    n_phys, n_asm, n_reg = len(phys), len(asm_kinds), len(reg)

    # ---- C5 · 两侧都空 ⇒ 未声明 ⇒ 必须显式登记 ----
    if n_phys == 0 and n_reg == 0:
        exc = explicit_exemption(ROOT, app, "JOINT-COVERAGE")
        if exc:
            lines.append("  %-24s · 未声明装配关系(显式登记·**不算通过**):%s" % (app, exc))
        else:
            problems.append("%s: S1 物理侧 0 条关系 + S3 登记侧 0 条关系 ⇒ 未声明关系"
                            "(静默 0 不许;要放过就在 catalog/fidelity.json 登记 JOINT-COVERAGE)" % app)
            lines.append("  %-24s ✗ 关系未声明且无显式登记" % app)
        return problems, notes, lines

    # ---- C6 · S1=0 而 S3>0 ⇒ 降级为假定 ⇒ 必须显式登记 ----
    if n_phys == 0 and n_reg > 0:
        exc = explicit_exemption(ROOT, app, "JOINT-COVERAGE")
        if exc:
            lines.append("  %-24s · %d 条关系**降级为假定**(仿真不覆盖 · 显式登记):%s"
                         % (app, n_reg, exc))
        else:
            problems.append("%s: S1 物理侧 0 条关系,但 S3 登记侧有 %d 条关系(降级为假定)"
                            "⇒ 仿真跑通不覆盖它们 ⇒ 要放过就在 catalog/fidelity.json 登记 JOINT-COVERAGE"
                            % (app, n_reg))
            lines.append("  %-24s ✗ %d 条关系降级为假定且无显式登记" % (app, n_reg))
        return problems, notes, lines

    # ---- C1 · S1 ⇄ S2 双向差集 ----
    only_phys = sorted(set(phys) - set(asm_kinds))
    only_asm = sorted(set(asm_kinds) - set(phys))
    if n_asm and only_phys:
        problems.append("%s: S1 物理侧多出 %d 条关系(S2 装配清单里没有):%s"
                        % (app, len(only_phys), ", ".join(only_phys[:8])))
    if n_asm and only_asm:
        problems.append("%s: S2 装配侧多出 %d 条关系(S1 物理侧没有 ⇒ 跑通不覆盖):%s"
                        % (app, len(only_asm), ", ".join(only_asm[:8])))

    # ---- C2 · 逐 kind 计数 ----
    pk, ak = {}, {}
    for v in phys.values():
        pk[_canon_kind(v[1])] = pk.get(_canon_kind(v[1]), 0) + 1
    for v in asm_kinds.values():
        ak[_canon_kind(v)] = ak.get(_canon_kind(v), 0) + 1
    if pk != ak:
        problems.append("%s: 两侧 kind 计数不等:S1 %s / S2 %s"
                        % (app, json.dumps(pk, ensure_ascii=False, sort_keys=True),
                           json.dumps(ak, ensure_ascii=False, sort_keys=True)))

    # ---- C3 · S2 引用的成员必须存在 ----
    missing = ["%s→%s" % (jid, m) for jid, mems in asm_members.items()
               for m in mems if m not in member_ids]
    if missing:
        problems.append("%s: S2 装配侧引用了不存在的成员 %d 处:%s"
                        % (app, len(missing), ", ".join(missing[:8])))

    # ---- C4 · S1 > 0 ⇒ 必须有关系类判据 ----
    if n_phys and not crit_hits:
        problems.append("%s: S1 声明了 %d 条关系成员,但没有任何一条关系类判据"
                        "(声明了却没人判 ⇒ 跑通不证明这些关系)" % (app, n_phys))

    # ---- C7 · S3 引用的成员必须存在 ----
    dangling = ["%s→%s" % (rid, m) for rid, mems in reg.items()
                for m in mems if m not in member_ids]
    if dangling:
        problems.append("%s: S3 登记侧引用了不存在的成员 %d 处:%s"
                        % (app, len(dangling), ", ".join(dangling[:8])))

    # ---- 点名(不判红):S3 有、S1 没有 ⇒ 那些关系没进仿真 ----
    if n_reg and n_phys == 0:
        notes.append("  %-24s · S3 登记 %d 条关系 / S1 物理 %d 条 ⇒ **%d 条没进仿真**"
                     % (app, n_reg, n_phys, n_reg))

    ok = not any(p.startswith(app + ":") for p in problems)
    lines.append("  %-24s %s S1 物理 %d / S2 装配 %d / S3 登记 %d · 关系判据 %d 条 · 空间文件 %d"
                 % (app, "✓" if ok else "✗", n_phys, n_asm, n_reg, len(crit_hits), n_files))
    return problems, notes, lines


def main():
    apps, audit = load_app_list(ROOT)
    rl = red_line(audit)
    if rl:
        print("✗ " + rl)
        return 1
    print("== 关系覆盖度对账(S1 物理 ⇄ S2 装配 ⇄ S3 登记)==")
    problems, notes, lines = [], [], []
    for app in apps:
        p, n, l = check_app(app)
        problems += p
        notes += n
        lines += l
    for l in lines:
        print(l)
    if notes:
        print("\n-- 点名(不判红)--")
        for n in notes:
            print(n)
    if problems:
        print("\n✗ 关系覆盖度:%d 项红" % len(problems))
        for p in problems:
            print("   · " + p)
        return 1
    print("\n✓ 关系覆盖度全绿")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
