#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**件→成员归属的覆盖缺口登记机检 P-E1** —— 归属没做完这件事，必须**有名字、有数字**。

★ **为什么要有（P-E 的第一步）**：`catalog/`（制造·部件真源）与 `space/`（运行期真源）要能互校，
  前提是**件→装配成员的归属表**是完整的。实测四台：
  coffee **10 件待确认** · telehand **28 件待确认** · laser/lab **0 件** ⇒ **已确认 0 件**。
  ⇒ 也就是说：**今天没有可比的"件 vs 成员"对象** ⇒ 差异机检**还不能落地**（不是不想，是没有对象）。
  ⇒ 那就先让这个缺口**可见且不许悄悄变大**：
  - 未确认数 > 0 ⇒ 该 app 的 `fidelity.json` 必须写 `parts_ownership_note`（**含实测个数**）⇒ 否则红；
  - 个数变了（有人确认了/又新增了）⇒ **数字对不上 ⇒ 红** ⇒ 逼着人更新登记。

★ **边界**：本机检**只管登记的诚实性**（有没有记、记的对不对）；**不**判断"谁该归哪个成员"（那是人要做的决定）。

用法: python3 tools/validate/check_part_ownership.py [--app <dir>]... [--json <报告>]
退出码: 0 登记齐且与实测一致 · 1 有缺登记或数字过期
"""
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def mesh_bounds(path):
    """网格顶点包络（m 或 mm，按文件的 unit 字段换算成 m）。"""
    doc = json.load(open(path, encoding="utf-8"))
    verts = doc.get("vertices") or []
    if not verts:
        return None
    unit = str(doc.get("unit") or "m").lower()
    scale = 0.001 if unit in ("mm", "millimeter") else 1.0
    xs = [v[0] * scale for v in verts]
    ys = [v[1] * scale for v in verts]
    zs = [v[2] * scale for v in verts]
    return {"x": (min(xs), max(xs)), "y": (min(ys), max(ys)), "z": (min(zs), max(zs))}



def stl_bounds(path):
    """★ 件的几何真值在 **STL**（catalog `parts-made.json` 的 `file` 字段指向它）⇒ 单位 **mm** ⇒ 换算成 m。
    ★ 这是 2026-12-09 补的洞：旧逻辑只在 `assets/meshes/<part_id>.mesh.json` 找几何 ⇒
      自制件根本没有这种文件 ⇒ 几何比较**从未真正运行过**（两侧几何恒为 0 件）。
    """
    import struct
    data = open(path, "rb").read()
    if len(data) < 84:
        return None
    head = data[:80].lstrip()
    if head[:5].lower() == b"solid" and b"facet" in data[:512]:
        return _ascii_stl_bounds(data)
    n = struct.unpack("<I", data[80:84])[0]
    off = 84
    xs, ys, zs = [], [], []
    for _ in range(n):
        if off + 50 > len(data):
            break
        vals = struct.unpack("<12fH", data[off:off + 50])
        off += 50
        for k in range(3):
            xs.append(vals[3 + k * 3]); ys.append(vals[4 + k * 3]); zs.append(vals[5 + k * 3])
    if not xs:
        return None
    return {"x": (min(xs) * 0.001, max(xs) * 0.001),
            "y": (min(ys) * 0.001, max(ys) * 0.001),
            "z": (min(zs) * 0.001, max(zs) * 0.001)}


def _ascii_stl_bounds(data):
    import re as _re
    nums = _re.findall(rb"vertex\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)\s+([-0-9.eE+]+)", data)
    if not nums:
        return None
    xs = [float(n[0]) * 0.001 for n in nums]
    ys = [float(n[1]) * 0.001 for n in nums]
    zs = [float(n[2]) * 0.001 for n in nums]
    return {"x": (min(xs), max(xs)), "y": (min(ys), max(ys)), "z": (min(zs), max(zs))}


def part_bounds_from_catalog(app, part_id):
    """从 catalog 真源(parts-made.json 的 `file` 字段)取件的几何包围盒(m)。"""
    made_path = os.path.join(ROOT, "apps", app, "catalog", "parts-made.json")
    if not os.path.exists(made_path):
        return None
    doc = json.load(open(made_path, encoding="utf-8"))
    rows = []
    for v in doc.values():
        if isinstance(v, list) and v and isinstance(v[0], dict) and "id" in v[0]:
            rows = v
            break
    for r in rows:
        if (r.get("id") or r.get("part_id")) != part_id:
            continue
        rel = r.get("file") or ""
        if not rel:
            return None
        p = os.path.join(ROOT, "apps", app, rel)
        if not os.path.exists(p):
            return None
        try:
            return stl_bounds(p)
        except Exception:
            return None
    return None


def member_box(member):
    """成员声明的包络（m）：geom_size_x/y/z。"""
    attrs = member.get("attrs") or {}
    box = {}
    for axis in ("x", "y", "z"):
        value = (attrs.get("geom_size_" + axis) or {}).get("value")
        if isinstance(value, (int, float)):
            box[axis] = (0.0, float(value))
    return box or None


def fits(part_box, member_box_):
    """件是否装得进成员（逐轴：件的跨度 ≤ 成员的跨度）。"""
    for axis in ("x", "y", "z"):
        if axis not in part_box or axis not in member_box_:
            continue
        span = part_box[axis][1] - part_box[axis][0]
        room = member_box_[axis][1] - member_box_[axis][0]
        if span > room + 1e-9:
            return False, "轴 %s: 件跨度 %.6g > 成员 %.6g" % (axis, span, room)
    return True, ""


def selftest():
    """自检：比较逻辑本身要能抓住'装不下'（今天真实归属为 0 ⇒ 逻辑也得先有牙）。"""
    part = {"x": (0.0, 0.2), "y": (0.0, 0.05), "z": (0.0, 0.01)}
    ok_member = {"x": (0.0, 0.3), "y": (0.0, 0.1), "z": (0.0, 0.05)}
    small_member = {"x": (0.0, 0.1), "y": (0.0, 0.1), "z": (0.0, 0.05)}
    good, _ = fits(part, ok_member)
    bad, why = fits(part, small_member)
    print("    %s 装得下 ⇒ 通过" % ("✓" if good else "✗"))
    print("    %s 装不下(x 轴 0.2 > 0.1)⇒ 抓住" % ("✓" if not bad else "✗"), why)
    return 0 if (good and not bad) else 1


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        print("== 归属几何比较 · 自检 ==")
        return selftest()
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
    if not apps:
        apps = APPS
    print("== 件→成员归属 · 覆盖缺口登记(P-E1)==")
    bad = 0
    report = []
    for app in apps:
        pm_path = os.path.join(ROOT, "apps", app, "catalog", "part_members.json")
        fi_path = os.path.join(ROOT, "apps", app, "catalog", "fidelity.json")
        if not os.path.exists(pm_path):
            print("  [%s] — 无 part_members.json(该 app 无自制件归属 ⇒ 显式跳过)" % app)
            continue
        pm = json.load(open(pm_path, encoding="utf-8"))
        assignments = pm.get("assignments") or []
        # ★ 归属有**三种形态**(2026-12-09 起):member(唯一成员) / family(一族成员) / none(运行期不建模)
        confirmed = [a for a in assignments if a.get("confirmed") and a.get("member_id")]
        families = [a for a in assignments if a.get("confirmed") and not a.get("member_id")
                    and a.get("member_family")]
        # ★ 第四形态 subpart(原则"不能出现没有仿真的零件"):并入父件的子特征 ⇒ 父件必须点名
        subparts = [a for a in assignments if a.get("confirmed") and not a.get("member_id")
                    and not a.get("member_family") and a.get("ownership_kind") == "subpart"]
        for a in subparts:
            if not str(a.get("parent_member_id") or "").strip():
                print("      ✗ %s: %s 判为 subpart 却没写 parent_member_id ⇒ 不许悄悄丢件"
                      % (app, a.get("part_id")))
                bad += 1
        nones = [a for a in assignments if a.get("confirmed") and not a.get("member_id")
                 and not a.get("member_family") and a.get("ownership_kind") == "none"]
        decided = len(confirmed) + len(families) + len(nones) + len(subparts)
        pending = len(assignments) - decided
        # ★★ 原则(用户 2026-12-09):**"不能出现没有仿真的零件"** ⇒ none/uncovered 一律红,
        #    登记理由**不能**当豁免 ⇒ 要么补仿真(成员/子特征),要么这件不该出现在清单里。
        for a in nones:
            print("      ✗ %s: %s 判为 none/uncovered(仿真侧无对应)⇒ **违反原则:不能出现没有仿真的零件**"
                  " ⇒ 补仿真(成员/子特征)或从清单里去掉该件(登记理由不算豁免)"
                  % (app, a.get("part_id")))
            bad += 1
        note = ""
        ku_text = ""
        if os.path.exists(fi_path):
            decl = json.load(open(fi_path, encoding="utf-8"))
            note = str(decl.get("parts_ownership_note") or "")
            ku_text = " || ".join(str(x) for x in (decl.get("known_uncovered") or []))
        if pending == 0:
            if assignments:
                print("  [%s] 归属 %d 条 **全部有归属形态**(member %d · family %d · subpart %d · none %d) ⇒ 无覆盖缺口 ✓"
                      % (app, len(assignments), len(confirmed), len(families), len(subparts), len(nones)))
            else:
                print("  [%s] 无自制件归属项 ⇒ 无缺口 ✓" % app)
        else:
            if not note:
                print("      ✗ %s: %d 件**待确认归属**却没在 parts_ownership_note 里登记 ⇒ 覆盖缺口不许藏"
                      % (app, pending))
                bad += 1
            elif str(pending) not in note:
                print("      ✗ %s: parts_ownership_note 里的数字与实测不符(实测 %d 件待确认)⇒ 登记要跟着事实更新"
                      % (app, pending))
                bad += 1
            else:
                print("      ✓ %s: %d 件待确认归属(已登记):%s" % (app, pending, note[:88]))
        # ---- 可比性前置：归属已确认 **且** 两侧几何都在 ⇒ 才有"件 vs 成员"可校 ----
        comparable = 0
        findings = []
        for a in confirmed:
            part_id = a.get("part_id")
            member_id = a.get("member_id")
            part_row = None
            for cand in (os.path.join(ROOT, "apps", app, "catalog", name)
                         for name in ("parts.json", "part_catalog.json", "manufacturing_parts.json")):
                if os.path.exists(cand):
                    try:
                        doc = json.load(open(cand, encoding="utf-8"))
                    except Exception:
                        continue
                    for cat in (doc.get("categories") or []):
                        for row in (cat.get("items") or []):
                            if row.get("id") == part_id:
                                part_row = row
                    if part_row:
                        break
            member = None
            sp_path = os.path.join(ROOT, "apps", app, "space")
            for sf in sorted(glob.glob(os.path.join(sp_path, "*.json"))):
                try:
                    sdoc = json.load(open(sf, encoding="utf-8"))
                except Exception:
                    continue
                for m in (sdoc.get("members") or []):
                    if m.get("id") == member_id:
                        member = m
                if member:
                    break
            # ★ 件的几何真值在**网格文件**里(assets/meshes/<part_id>.mesh.json) ⇒ 不在 catalog 行里
            part_geom = False
            for cand in (os.path.join(ROOT, "apps", app, "assets", "meshes", "%s.mesh.json" % part_id),
                         os.path.join(ROOT, "apps", app, "assets", "meshes", "%s.json" % part_id)):
                if os.path.exists(cand):
                    part_geom = True
                    break
            # ★ 兜底：自制件的几何真值在 **STL**(catalog `file` 字段) ⇒ 旧逻辑找不到 ⇒ 比较从未运行
            stl_box = part_bounds_from_catalog(app, part_id)
            if stl_box:
                part_geom = True
            if part_row and any(k in part_row for k in ("bounds", "size", "geom_size_x")):
                part_geom = True
            member_geom = bool(member and any(k in (member.get("attrs") or {}) for k in ("geom_size_x", "bounds")))
            if part_geom and member_geom:
                comparable += 1
                mesh_path = None
                for cand in (os.path.join(ROOT, "apps", app, "assets", "meshes", "%s.mesh.json" % part_id),
                             os.path.join(ROOT, "apps", app, "assets", "meshes", "%s.json" % part_id)):
                    if os.path.exists(cand):
                        mesh_path = cand
                        break
                if (mesh_path or stl_box) and member:
                    try:
                        pbox = mesh_bounds(mesh_path) if mesh_path else stl_box
                        mbox = member_box(member)
                    except Exception:
                        pbox = mbox = None
                    if pbox and mbox:
                        ok, why = fits(pbox, mbox)
                        if not ok:
                            # ★ 判定行(发现)：不是"公式错"，而是**两套真源的差异** ⇒ 必须**显式登记**
                            #   ⇒ 登记口径：app 的 fidelity.json 的 known_uncovered 里点名该 part_id
                            fid = "P-%s" % part_id
                            registered = fid in ku_text or part_id in ku_text
                            if registered:
                                print("      ✓ %s: 件 %s 装不进成员 %s ⇒ %s 〔**已登记的发现**(%s)〕"
                                      % (app, part_id, member_id, why, fid))
                                findings.append(fid)
                            else:
                                print("      ✗ %s: 件 %s 装不进成员 %s ⇒ %s 〔未登记 ⇒ 红〕"
                                      % (app, part_id, member_id, why))
                                bad += 1
        print("      · 可比性前置:归属已确认 %d 件 · 两侧几何都在 %d 件 ⇒ 差异机检今天能校 %d 件 · 已登记发现 %d"
              % (len(confirmed), comparable, comparable, len(findings)))
        report.append({"app": app, "assignments": len(assignments),
                       "confirmed": len(confirmed), "pending": pending,
                       "comparable": comparable, "note": note})
    if "--json" in args:
        out = args[args.index("--json") + 1]
        json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  报告:%s" % out)
    print("\n结果:%s" % ("全绿(覆盖缺口登记齐且与实测一致)" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
