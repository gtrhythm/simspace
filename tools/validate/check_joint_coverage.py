#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**关系覆盖度对账门禁** —— 关系的**三个落点**必须互相不矛盾。

★ **为什么有这道门禁(2026-12-28 用户追问引出)**:
  用户问:「仿真跑通了 ⇒ 摩擦、配合、"不穿模"这些关系都没问题 ⇒ 螺丝孔/榫卯/过盈配合也该在里面
  ⇒ 为什么会出现"没有"的情况?还是说目前的系统和我的设计不一样?」
  ⇒ 实测答案:**框架完全能表达这些关系**(判据 `joint_fit_ok` / `joint_preload_ok` /
  `joint_face_hold_ok` / `dowel_fit_ok` / `dowel_play_ok` / `bearing_clearance_ok` /
  `gear_mesh_ok` / `no_slip_ok` / `prop_clearance_ok` / `tip_ok` 都在 flap-plane 里)⇒
  「没有」出现的**唯一**原因是:**关系落在了不同的落点,而只有一个落点会被仿真求值**。

★ **三个落点(实测 2026-12-28)**:
  | 落点 | 内容 | 会被仿真求值吗 |
  |---|---|---|
  | **S1 物理侧** | 空间定义里带 `attrs.joint_id` 的成员 | ✅ 会(有量 + 有判据) |
  | **S2 装配侧** | 装配关系清单(榫/销/胶/压配 + `members[]`) | 间接(须经 S1) |
  | **S3 登记侧** | `apps/<app>/catalog/fidelity.json` 的 `relations` | ❌ **不会**(体例 = 假定 + 投影口径,无量无判据) |

★ **S2 的真源有两个可能位置**(实测:flap-plane 仓内那份是仓外源树的**副本**;rc-plane **只有仓外**):
  ① 仓内 `apps/<app>/design/joints.json`
  ② 仓外源树 `<清单 assembly_source[app].external>/design/joints.json`
  ⇒ 两处都有 ⇒ **必须逐字节相等**(双副本不许漂)⇒ 只有仓外 ⇒ 从仓外读
  ⇒ 源树不存在 ⇒ **跳过 + 点名**,**不许当成「没有关系」**
  ⇒ ★ 门禁第一版只扫仓内 ⇒ **漏掉 rc-plane 的 9 条**(dowel 5 · slot_pin 2 · press 2)⇒ **门禁自己先审一遍**。

★ **判定口径**:先算**缺口形态**,再按形态分别处置 ——

  | 形态 | 条件 | 处置 |
  |---|---|---|
  | `DRIFT` | S1 与 S2 都有 ⇒ 差集≠0 或 kind 不等 | ★ **一律判红**(双真源漂移,永不可豁免) |
  | `UNDECLARED` | S1 = S2 = S3 = 0 | 未声明 ⇒ 须登记(`case=UNDECLARED`)⇒ 否则判红 |
  | `DOWNGRADE` | S1 = 0 且 S2 = 0 且 S3 > 0 | 关系降级为假定 ⇒ 须登记(`case=DOWNGRADE`)⇒ 否则判红 |
  | `PHYSICS-MISSING` | S1 = 0 且 S2 > 0 | 装配侧有、物理侧没落 ⇒ 须登记(`case=PHYSICS-MISSING`)⇒ 否则判红 |
  | `ASSEMBLY-MISSING` | S1 > 0 且 S2 = 0 | 物理侧有、装配侧没落 ⇒ 须登记(`case=ASSEMBLY-MISSING`)⇒ 否则判红 |
  | `NO-CRITERION` | S1 > 0 但没有关系类判据 | ★ **一律判红**(声明了却没人判 ⇒ 跑通不证明这些关系) |
  | `DANGLING` | 任一侧引用的成员挂不上 | ★ **一律判红** |
  | `COPY-DRIFT` | 仓内副本与仓外真源逐字节不等 | ★ **一律判红** |

★ **登记机制**(沿用 ADR-0076 + 一处扩展):`apps/<app>/catalog/fidelity.json` 的
  `known_boundaries` 条目 `{"code":"JOINT-COVERAGE", "case":"<形态>", "level":"缺口", "detail":"<原因>"}`
  ⇒ ★ **`case` 必须与实际形态一致** ⇒ 登记「降级」**不能**用来放过「物理侧没落」
  ⇒ ★ 有登记 ⇒ 打印「未覆盖(已登记)」(**不判红**)⇒ ⚠ **登记 ≠ 通过**:输出行不许显示 ✓
  ⇒ ★ 没有登记 ⇒ 判红。

★ **诚实边界(本门禁管不到)**:
  · 「声明了」只保证它被求值与判定,**不保证「应当存在的全集」本身完备**
    ⇒ 完备性只能由**人**对着图纸/装配清单核 ⇒ 本门禁做的是「三个落点必须一致」。
  · **纯几何特征**(倒角/圆角/拔模/退刀槽/螺纹牙型/沉孔)**没有对应物理量** ⇒ 仿真里没有它们
    ⇒ 它们的真源是**图纸/工艺**,不是仿真 ⇒ 本门禁也不管。
  · 本门禁**不新增系统概念**、不改扩展 C ABI、不动三动作/装载两阶段/判定记录四槽。

用法: python3 tools/validate/check_joint_coverage.py
退出码: 0 = 全绿(已登记的缺口算「未覆盖·已登记」); 1 = 有红项
"""

from __future__ import annotations

import glob
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from app_registry import (  # noqa: E402
    load_app_list,
    load_assembly_sources,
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

# ★ 可登记的缺口形态(登记只对这些形态有效;漂移类一律判红)
REGISTERABLE_CASES = ("UNDECLARED", "DOWNGRADE", "PHYSICS-MISSING", "ASSEMBLY-MISSING")


def _read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _canon_kind(kind: str) -> str:
    k = str(kind or "?").strip()
    return KIND_ALIAS.get(k, k)


def space_files(app):
    """该 app 的**全部**空间定义文件(多空间 app ⇒ 并集,不只清单里的那一份)。"""
    return sorted(glob.glob(os.path.join(ROOT, "apps", str(app), "space", "*.json")))


def collect_physical(app):
    """S1 物理侧 + 全 app 成员集合 + 关系类判据命中。"""
    joints, member_ids, crit_hits = {}, set(), []
    files = space_files(app)
    for path in files:
        try:
            doc = _read_json(path)
        except (OSError, ValueError):
            continue
        for m in doc.get("members") or []:
            member_ids.add(str(m.get("id") or ""))
            attrs = m.get("attrs") or {}
            jid = attrs.get("joint_id")
            if not isinstance(jid, dict) or not jid.get("value"):
                continue
            kind = (attrs.get("joint_kind") or {}).get("value")
            joints[str(jid["value"])] = (str(m.get("id") or ""), str(kind or "?"))
        for c in doc.get("criteria") or []:
            if not isinstance(c, dict):
                continue
            blob = " ".join([str(c.get("id") or ""),
                             str((c.get("impl") or {}).get("id") or "")]).lower()
            if any(h in blob for h in CRITERIA_HINTS):
                crit_hits.append(str(c.get("id") or ""))
    return joints, member_ids, crit_hits, len(files)


def collect_assembly(app):
    """S2 装配侧 ⇒ `({id: kind}, {id: [members...]}, 位置信息)`。"""
    in_repo = os.path.join(ROOT, "apps", str(app), "design", "joints.json")
    ext_dir = (load_assembly_sources(ROOT).get(str(app)) or {}).get("external") or ""
    ext = os.path.join(ext_dir, "design", "joints.json") if ext_dir else ""
    has_in = os.path.exists(in_repo)
    has_ext = bool(ext) and os.path.exists(ext)

    identical = True
    if has_in and has_ext:
        with open(in_repo, "rb") as fh:
            a = fh.read()
        with open(ext, "rb") as fh:
            b = fh.read()
        identical = (a == b)

    where = ([("仓内" if has_in else None), ("仓外" if has_ext else None)])
    where = [w for w in where if w]
    if not (has_in or has_ext):
        return {}, {}, {"where": [], "in_repo": None, "external": None,
                        "external_declared": bool(ext_dir), "identical": True}

    path = in_repo if has_in else ext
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
    return kinds, members, {"where": where, "in_repo": in_repo if has_in else None,
                             "external": ext if has_ext else None,
                             "external_declared": bool(ext_dir), "identical": identical}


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


def registered_cases(app):
    """该 app 登记过的 `JOINT-COVERAGE` 形态 ⇒ `{case: detail}`。"""
    path = os.path.join(ROOT, "apps", str(app), "catalog", "fidelity.json")
    out = {}
    if not os.path.exists(path):
        return out
    try:
        doc = _read_json(path)
    except (OSError, ValueError):
        return out
    for b in doc.get("known_boundaries") or []:
        if not isinstance(b, dict):
            continue
        if str(b.get("code") or "").strip() != "JOINT-COVERAGE":
            continue
        detail = str(b.get("detail") or "").strip()
        case = str(b.get("case") or "").strip().upper()
        if not detail or case not in REGISTERABLE_CASES:
            continue
        out[case] = detail
    return out


def check_app(app):
    """返回 (problems, notes, lines)。"""
    problems, notes, lines = [], [], []
    files = space_files(app)
    if not files:
        notes.append("  %-24s 跳过(没有空间定义文件)" % app)
        return problems, notes, lines

    phys, member_ids, crit_hits, n_files = collect_physical(app)
    asm_kinds, asm_members, asm_meta = collect_assembly(app)
    reg = collect_registered(app)
    cases = registered_cases(app)

    n_phys, n_asm, n_reg = len(phys), len(asm_kinds), len(reg)

    # ---- 仓外真源声明了但路径不在 ⇒ 点名(不许当成「没有关系」)----
    if asm_meta.get("external_declared") and not asm_meta.get("external"):
        ext_dir = (load_assembly_sources(ROOT).get(app) or {}).get("external", "?")
        notes.append("  %-24s · 清单声明了仓外装配真源 %s,但该路径不存在 ⇒ **本门禁覆盖不到它**(点名,不判红)"
                     % (app, ext_dir))

    # ---- 双副本逐字节相等(永不可豁免)----
    if asm_meta.get("in_repo") and asm_meta.get("external") and not asm_meta.get("identical"):
        problems.append("%s: 装配真源**双副本不一致**(仓内 %s vs 仓外 %s)⇒ 双真源 ⇒ 判红"
                        % (app, asm_meta["in_repo"], asm_meta["external"]))

    # ---- 缺口形态 ----
    if n_phys == 0 and n_asm == 0 and n_reg == 0:
        case = "UNDECLARED"
    elif n_phys == 0 and n_asm == 0:
        case = "DOWNGRADE"
    elif n_phys == 0:
        case = "PHYSICS-MISSING"
    elif n_asm == 0:
        case = "ASSEMBLY-MISSING"
    else:
        case = None

    if case:
        if case in cases:
            lines.append("  %-24s · %s(**未覆盖 · 已登记**,不算通过):%s" % (app, case, cases[case]))
        else:
            problems.append("%s: 关系覆盖缺口形态 = %s(S1 物理 %d / S2 装配 %d / S3 登记 %d)"
                            "⇒ 要放过就在 catalog/fidelity.json 登记 JOINT-COVERAGE + case=%s"
                            % (app, case, n_phys, n_asm, n_reg, case))
            lines.append("  %-24s ✗ 缺口形态 %s 且无显式登记" % (app, case))
        return problems, notes, lines

    # ---- 两侧都有 ⇒ 漂移一律判红 ----
    only_phys = sorted(set(phys) - set(asm_kinds))
    only_asm = sorted(set(asm_kinds) - set(phys))
    if only_phys:
        problems.append("%s: S1 物理侧多出 %d 条关系(S2 装配清单里没有):%s"
                        % (app, len(only_phys), ", ".join(only_phys[:8])))
    if only_asm:
        problems.append("%s: S2 装配侧多出 %d 条关系(S1 物理侧没有 ⇒ 跑通不覆盖):%s"
                        % (app, len(only_asm), ", ".join(only_asm[:8])))

    pk, ak = {}, {}
    for v in phys.values():
        pk[_canon_kind(v[1])] = pk.get(_canon_kind(v[1]), 0) + 1
    for v in asm_kinds.values():
        ak[_canon_kind(v)] = ak.get(_canon_kind(v), 0) + 1
    if pk != ak:
        problems.append("%s: 两侧 kind 计数不等:S1 %s / S2 %s"
                        % (app, json.dumps(pk, ensure_ascii=False, sort_keys=True),
                           json.dumps(ak, ensure_ascii=False, sort_keys=True)))

    missing = ["%s→%s" % (jid, m) for jid, mems in asm_members.items()
               for m in mems if m not in member_ids]
    if missing:
        problems.append("%s: S2 装配侧引用了不存在的成员 %d 处:%s"
                        % (app, len(missing), ", ".join(missing[:8])))

    dangling = ["%s→%s" % (rid, m) for rid, mems in reg.items()
                for m in mems if m not in member_ids]
    if dangling:
        problems.append("%s: S3 登记侧引用了不存在的成员 %d 处:%s"
                        % (app, len(dangling), ", ".join(dangling[:8])))

    if n_phys and not crit_hits:
        problems.append("%s: S1 声明了 %d 条关系成员,但没有任何一条关系类判据"
                        "(声明了却没人判 ⇒ 跑通不证明这些关系)" % (app, n_phys))

    ok = not any(p.startswith(app + ":") for p in problems)
    lines.append("  %-24s %s S1 物理 %d / S2 装配 %d(%s) / S3 登记 %d · 关系判据 %d 条 · 空间文件 %d"
                 % (app, "✓" if ok else "✗", n_phys, n_asm,
                    "+".join(asm_meta.get("where") or []) or "无", n_reg, len(crit_hits), n_files))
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
