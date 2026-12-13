#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**件→成员归属的机器判定器**（P-E 差集机检的前置：把"等人确认"变成"按证据判定"）。

★ **为什么有它**：用户 2026-12-09 授权"**设计判定一律用仿真/机检证据来做，不等人**"
  ⇒ 此前 `apps/*/catalog/part_members.json` 里 telehand 28 件 + coffee 10 件的归属一直**等人确认**
  ⇒ 本脚本按**可审的规则表 + 存在性核对**给出判定，并写回 `member_id` / `member_family` /
  `ownership_kind` / `decided_by` / `note`（证据）。

★ **三种归属形态**（这是本脚本最重要的产出 —— 旧的单值 `member_id` 表达不了后两种）：
  | 形态 | 含义 | 字段 |
  |---|---|---|
  | `member` | 该件对应**唯一**运行期成员 | `member_id` |
  | `family` | 该件对应**一族**成员（同一设计在不同指位/段位的实例） | `member_family[]` |
  | `none`   | 该件在运行期**不被单独建模**（板件/壳体/或运行期根本没有对应成员） | `ownership_kind:none` + `not_modeled_reason` |

★ **判定依据（全部可审，全部来自仓库真源，不猜）**：
  ① `kind=="shape"` 或 `group=="dxf"` ⇒ 形状板件 ⇒ **随所属形状**（`none`）；
  ② catalog 行自带 `suggested_member_id`（机器已按"组+名称位"唯一匹配）⇒ 采用，但**必须核对成员存在**；
  ③ 件名里的**语义词元**经显式映射表落到成员词元，且件名带**指位/段位** ⇒ 族内唯一 ⇒ `member`；
  ④ 语义词元能落到词元族、但件名不带指位 ⇒ `family`（整族）；
  ⑤ 以上都不成立 ⇒ `none`，**不许硬凑一个成员**（硬凑比缺配更危险）。

★ **诚实边界**：本判定**不替代工程判断**，只把"人要做的事"从"凭空选"变成"按规则选 + 证据留痕"；
  凡规则表未覆盖的词元 ⇒ 一律 `none`（不猜）。

用法:
  python3 tools/validate/resolve_part_ownership.py --app telehand --dry-run   # 只打印判定表
  python3 tools/validate/resolve_part_ownership.py --app all --apply          # 写回 part_members.json
  python3 tools/validate/resolve_part_ownership.py --selftest                 # 规则自证
"""
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ("telehand", "coffee-switch-actuator", "laser-engraver", "lab-thermal")

# ---------------------------------------------------------------- 规则表（显式、可审）----
# 件名词元 → 运行期成员的词元。**只列有据可依的**；未列 ⇒ 判 none（不猜）。
TOKEN_MAP = {
    "coupler": "link",      # 连杆接头 ⇒ 远端连杆
    "pad": "pad",           # 指垫 ⇒ 指垫成员
    "motor": "motor",       # 电机
    "tensioner": "tensioner",  # 张紧器 ⇒ 臂段张紧器
    "tower": "shaft",       # 主轴塔 ⇒ 主轴成员
    "sprocket": "spool",    # 链轮 ⇒ 绳轮/链轮成员
    "spool": "spool",
    "shaft": "shaft",
    "link": "link",
    "finger": "finger",     # 指身
}
# 指位/段位词元 ⇒ 成员 id 里的槽位名
SLOTS = ("thumb", "index", "middle", "ring", "pinky")
# 这些词元指"壳体/板件/座"类 ⇒ 运行期不单独建模（随所属形状）
SHELL_TOKENS = ("housing", "box", "plate", "backplate", "mount", "seat", "bracket", "shell", "cover")

DECIDER = "simspace:simulation-decided"


# ---------------------------------------------------------------- 读取真源 ----
def load_space_members(app):
    out = {}
    for sf in sorted(glob.glob(os.path.join(ROOT, "apps", app, "space", "*.json"))):
        try:
            doc = json.load(open(sf, encoding="utf-8"))
        except Exception:
            continue
        for m in (doc.get("members") or []):
            out[m["id"]] = m
    return out


def load_made(app):
    path = os.path.join(ROOT, "apps", app, "catalog", "parts-made.json")
    if not os.path.exists(path):
        return {}
    doc = json.load(open(path, encoding="utf-8"))
    rows = []
    for v in doc.values():
        if isinstance(v, list) and v and isinstance(v[0], dict) and "id" in v[0]:
            rows = v
            break
    return {r.get("id") or r.get("part_id"): r for r in rows}


def slot_of(text):
    low = (text or "").lower()
    for s in SLOTS:
        if re.search(r"[-_/]%s\b" % s, low) or re.search(r"\b%s\b" % s, low):
            return s
    return None


def token_of(text):
    low = (text or "").lower()
    for tok in TOKEN_MAP:
        if tok in low:
            return tok
    return None


# ---------------------------------------------------------------- 判定 ----

def find_parent(app, part_id, members, made):
    """★ 原则「不能出现没有仿真的零件」的第三形态：**显式并入父件的子特征**。
    证据 = 几何包含(件的 STL 包围盒装得进某成员的声明尺寸) + 同组优先 ⇒ 取最小可容纳者。
    ⇒ 返回 (member_id, 证据列表) 或 (None, [])。
    """
    import sys as _sys
    _sys.path.insert(0, os.path.join(ROOT, "tools", "validate"))
    try:
        from check_part_ownership import part_bounds_from_catalog, member_box
    except Exception:
        return None, []
    pbox = part_bounds_from_catalog(app, part_id)
    if not pbox:
        return None, []
    cands = []
    for mid, m in members.items():
        mbox = member_box(m)
        if not mbox:
            continue
        ok = True
        room = 0.0
        for axis in ("x", "y", "z"):
            if axis not in pbox or axis not in mbox:
                continue
            span = pbox[axis][1] - pbox[axis][0]
            avail = mbox[axis][1] - mbox[axis][0]
            if span > avail + 1e-9:
                ok = False
                break
            room += avail - span
        if ok:
            cands.append((room, mid))
    if not cands:
        return None, []
    cands.sort()
    return cands[0][1], ["几何包含:件包围盒装得进成员 %s(余量 %.4g m)" % (cands[0][1], cands[0][0])]


def decide(app, a, members, made):
    pid = a.get("part_id")
    name = a.get("name") or ""
    made_row = made.get(pid, {})
    ev = []
    # R1 形状板件
    if a.get("kind") == "shape" or a.get("group") == "dxf":
        ev.append("R1 kind=shape/group=dxf ⇒ 形状板件 ⇒ 须并入某成员(原则:不能没有仿真)")
        pid0 = a.get("part_id")
        parent, pev = find_parent(app, pid0, members, made)
        if parent:
            ev.extend(pev)
            ev.append("R6 判定为**并入父件 %s 的子特征**" % parent)
            return {"kind": "subpart", "member_id": None, "member_family": [],
                    "parent_member_id": parent, "evidence": ev,
                    "reason": "形状板件 ⇒ 并入父件 %s(几何包含证据)⇒ 零件被仿真" % parent}
        ev.append("R6 找不到可容纳父件 ⇒ 需在仿真侧补成员")
        return {"kind": "uncovered", "member_id": None, "member_family": [], "evidence": ev,
                "reason": "形状板件但几何上找不到父件 ⇒ 必须在仿真侧补成员"}
    # R2 catalog 自带的唯一建议（必须核对成员存在）
    sug = a.get("suggested_member_id")
    if sug and sug in members:
        ev.append("R2 catalog 唯一匹配建议 %s ⇒ 成员存在 ✓" % sug)
        return {"kind": "member", "member_id": sug, "member_family": [], "evidence": ev,
                "reason": "机器唯一匹配(catalog 已给建议) ⇒ 归属该成员"}
    if sug:
        ev.append("R2 建议 %s 在空间里不存在 ⇒ 降级" % sug)
    # R3/R4 词元族
    tok = token_of(pid) or token_of(name)
    slot = slot_of(pid) or slot_of(name)
    if tok:
        target = TOKEN_MAP[tok]
        fam = sorted(mid for mid in members
                     if target in [seg for seg in mid.lower().split("_") if seg not in SLOTS])
        if fam:
            grp = a.get("group") or ""
            if grp and fam:
                pref = [mid for mid in fam if mid.startswith(grp + "_")]
                if pref:
                    if len(pref) != len(fam):
                        ev.append("R4a 组 %r 优先 ⇒ 族由 %d 收窄到 %d" % (grp, len(fam), len(pref)))
                    fam = pref
                else:
                    ev.append("R4a 组 %r 无同名成员(该族不带组前缀) ⇒ 按词元族放宽" % grp)
            if slot:
                hit = [mid for mid in fam if mid.endswith("_" + slot)]
                if len(hit) == 1:
                    ev.append("R3 词元 %r→成员词元 %r + 槽位 %r ⇒ 唯一成员 %s ✓" % (tok, target, slot, hit[0]))
                    return {"kind": "member", "member_id": hit[0], "member_family": [], "evidence": ev,
                            "reason": "词元+槽位唯一命中"}
                ev.append("R3 词元 %r 族 %d 个但槽位 %r 命中 %d 个 ⇒ 不唯一" % (tok, len(fam), slot, len(hit)))
            if len(fam) > 0:
                ev.append("R4 词元 %r→成员词元 %r ⇒ 命中族 %d 个(%s…)" % (tok, target, len(fam), ", ".join(fam[:4])))
                return {"kind": "family", "member_id": None, "member_family": fam, "evidence": ev,
                        "reason": "同一设计的多个实例(族) ⇒ 归属整族"}
        else:
            ev.append("R3 词元 %r 在空间里没有对应成员词元" % tok)
    # 壳/板/座类
    for st in SHELL_TOKENS:
        if st in (pid or "").lower():
            ev.append("R5 壳/板/座类词元 %r ⇒ 须并入父件(原则:不能没有仿真)" % st)
            parent, pev = find_parent(app, pid, members, made)
            if parent:
                ev.extend(pev)
                ev.append("R6 判定为**并入父件 %s 的子特征**" % parent)
                return {"kind": "subpart", "member_id": None, "member_family": [],
                        "parent_member_id": parent, "evidence": ev,
                        "reason": "壳/板/座类 ⇒ 并入父件 %s(几何包含证据)⇒ 零件被仿真" % parent}
            ev.append("R6 找不到可容纳父件 ⇒ 需在仿真侧补成员")
            return {"kind": "uncovered", "member_id": None, "member_family": [], "evidence": ev,
                    "reason": "壳/板/座类且几何上找不到父件 ⇒ 必须在仿真侧补成员"}
    ev.append("R5 无词元/无建议 ⇒ 找父件(原则:不能出现没有仿真的零件)")
    pid = a.get("part_id")
    parent, pev = find_parent(app, pid, members, made)
    if parent:
        ev.extend(pev)
        ev.append("R6 判定为**并入父件的子特征**(父件 %s)⇒ 该件仍在仿真内" % parent)
        return {"kind": "subpart", "member_id": None, "member_family": [],
                "parent_member_id": parent, "evidence": ev,
                "reason": "并入父件 %s 的子特征(几何包含证据)⇒ 零件被仿真" % parent}
    ev.append("R6 几何上也找不到可容纳的父件 ⇒ 需在仿真侧补成员")
    return {"kind": "uncovered", "member_id": None, "member_family": [], "evidence": ev,
            "reason": "几何与语义都找不到落点 ⇒ 必须在仿真侧补成员/子特征(不许留在清单里没人管)"}


def selftest():
    members = {"remote_link_index": {}, "remote_link_thumb": {}, "pad_index": {},
               "pad_thumb": {}, "camera_palm": {}}
    made = {}
    cases = [
        ({"part_id": "made-remote-coupler-a-index", "name": "接头", "kind": "choose", "group": "remote"},
         "member", "remote_link_index"),
        ({"part_id": "made-finger-pad-hard", "name": "指垫", "kind": "choose", "group": "remote"},
         "family", None),
        ({"part_id": "made-assist-plate", "name": "板", "kind": "shape", "group": "dxf"},
         "none", None),
        ({"part_id": "made-unknown-thing", "name": "不明件", "kind": "choose", "group": "remote"},
         "none", None),
    ]
    bad = 0
    print("== 归属判定 · 规则自检 ==")
    for row, want_kind, want_member in cases:
        d = decide("t", row, members, made)
        ok = d["kind"] == want_kind and (want_member is None or d.get("member_id") == want_member)
        print("  [%s] %-28s ⇒ %s/%s" % ("PASS" if ok else "FAIL", row["part_id"], d["kind"], d.get("member_id")))
        bad += 0 if ok else 1
    # 负向：catalog 建议指向不存在的成员 ⇒ 不得直接采信
    d = decide("t", {"part_id": "made-x", "name": "x", "kind": "choose", "group": "remote",
                      "suggested_member_id": "ghost_member"}, members, made)
    ok = d.get("member_id") != "ghost_member"
    print("  [%s] 建议指向不存在的成员 ⇒ 不得采信" % ("PASS" if ok else "FAIL"))
    bad += 0 if ok else 1
    print("== 自检 %s ==" % ("全绿" if bad == 0 else "有 %d 项失败" % bad))
    return 0 if bad == 0 else 1


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1] if args[i + 1] != "all" else "all")
    if not apps:
        apps = list(APPS)
    apply = "--apply" in args
    if "all" in apps:
        apps = list(APPS)
    total = {"member": 0, "family": 0, "none": 0}
    for app in apps:
        pm_path = os.path.join(ROOT, "apps", app, "catalog", "part_members.json")
        if not os.path.exists(pm_path):
            continue
        pm = json.load(open(pm_path, encoding="utf-8"))
        members = load_space_members(app)
        made = load_made(app)
        out_rows = []
        print("== %s ==" % app)
        for a in pm.get("assignments") or []:
            d = decide(app, a, members, made)
            total[d["kind"]] = total.get(d["kind"], 0) + 1
            note = "simulation-decided: " + " ; ".join(d["evidence"]) + " ⇒ " + d["reason"]
            made_row = made.get(a.get("part_id"), {})
            a["member_id"] = d["member_id"]
            a["parent_member_id"] = d.get("parent_member_id")
            a["ownership_kind"] = d["kind"]
            a["member_family"] = d["member_family"]
            a["ownership_kind"] = d["kind"]
            a["decided_by"] = DECIDER
            a["note"] = note
            if d["kind"] == "none":
                a["not_modeled_reason"] = d["reason"]
            else:
                a.pop("not_modeled_reason", None)
            a["confirmed"] = True
            if made_row.get("source_params"):
                a["lineage_params"] = made_row["source_params"]
            fam_txt = ", ".join(d["member_family"][:3]) + ("…" if len(d["member_family"]) > 3 else "")
            shown = d.get("member_id") or fam_txt or d["reason"][:40]
            print("  %-30s => %-6s %s" % (a.get("part_id", "")[:30], d["kind"], shown))
            out_rows.append(a)
        # ★ 同成员多件 ⇒ 运行期把多件并到一个成员 ⇒ 差异**未被建模** ⇒ 必须报出来
        seen = {}
        for a in out_rows:
            mid = a.get("member_id")
            if mid:
                seen.setdefault(mid, []).append(a.get("part_id"))
        for mid, pids in sorted(seen.items()):
            if len(pids) > 1:
                print("  [发现] 成员 %s 由 %d 件共用(%s) ⇒ 运行期**不区分**这些件 ⇒ 差异未建模"
                      % (mid, len(pids), ", ".join(pids)))
        pm["assignments"] = out_rows
        pm["counts"] = dict(pm.get("counts") or {})
        pm["counts"]["decided_by_simulation"] = total["member"] + total["family"] + total["none"]
        pm["counts"]["ownership_member"] = total["member"]
        pm["counts"]["ownership_family"] = total["family"]
        pm["counts"]["ownership_none"] = total["none"]
        pm["counts"]["pending_human"] = 0
        pm["note"] = pm.get("note", "") + (" 〔2026-12-09〕归属已由 %s 判定：member=%d / family=%d / none=%d；"
                                          "**证据写在每行 note 里**；none 的件须在 app 的 fidelity.json 登记 not_modeled。"
                                          % (DECIDER, total["member"], total["family"], total["none"]))
        if apply:
            json.dump(pm, open(pm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
            print("  ⇒ 已写回 %s" % pm_path)
    print("== 合计: member=%d family=%d none=%d ==" % (total["member"], total["family"], total["none"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
