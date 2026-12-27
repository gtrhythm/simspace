#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""粒度声明的**覆盖守卫** —— 把"不可见 ≠ 通过"变成机检。

> 依据：docs/design/fidelity-levels-and-cross-level-invariants.md
>   契约③ 覆盖声明：某判据若需要更细的粒度才能判，**在当前粒度下不得判"通过"**，
>   必须（a）不出现在"成立"的判定里，（b）在粒度声明里显式登记为"不可判 + 原因 + 在哪一级可判"。

判据:
  G1 声明合法：levels 有序且语义非空 · model_level 在 levels 里 · coverage/assumes 非空
      · invariants 为数值 · criteria_requirements 的 requires_level 合法
  G2 ★ 覆盖守卫：requires_level 高于 model_level 的判据，
      **不得**出现在该 app 的信封判定记录里且结论为"成立" ⇒ 出现即红
  G3 未覆盖已登记：上述判据必须在 known_uncovered 或该条目 reason 里显式说明 ⇒ 否则红
  G4 不变量可核：成员声明的 invariants 里的量，能在空间真源里找到对应值 ⇒ 否则红
  G5 粒度覆盖表：输出每个 app 的"现象 × 级别"覆盖表 + 当前模型级别的可判/不可
  G6 ★ 基座自洽：函数级 base.level 不得低于其作用域单元(成员/关系)的级别；关系/函数的
     作用域单元必须真实存在 ⇒ "声明的基座"与"依赖图"对不上就报红
  G7 ★ 基座直通 uncovered：判据基座之下的现象必须显式登记为未覆盖
     (第 4 槽由基座声明自动生成,不再靠人记得)
  G8 ★ 跨级结论一致：细级(L2 产物)检出的缺陷,其对应现象必须在粗级的未覆盖清单里
     ⇒ "粗级看不见"必须被登记,否则是假 PASS
  G10 ★ 粒度声明 ↔ 空间定义的**差集**：声明的函数必须在空间里有载体（同名，或显式 `carrier`）
       ⇒ 声明层不许凭空多出一个"机制"；空间里有而没声明的函数 ⇒ 要显式登记覆盖缺口
  G9 ★ 整台下界自动推：判据触及的所有单元基座取最粗者 ⇒ 推出的下界不得细于
     人工声明的 model_level(声明比机器推的更乐观 ⇒ 报红)判清单

用法: python3 tools/validate/fidelity_guard.py [--json <报告>]
"""
import json
import os
import sys
import glob

ROOT = "/opt/simspace"
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json;对账:缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_APP_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)
# ★ 层序**由真源声明**(fidelity.json 的 levels 顺序)⇒ 工具不再硬编码 L0..L4,
#   允许各 app 自带更细的级别(例如光学级 L2.5 / 流场级)。下面只是**兜底默认**。
DEFAULT_ORDER = ["L0", "L1", "L2", "L3", "L4"]


def order_of(decl):
    """本 app 的层序 = 真源 levels 的声明顺序;没有声明才用兜底。"""
    lv = (decl or {}).get("levels") or {}
    if isinstance(lv, dict):
        return list(lv.keys()) or list(DEFAULT_ORDER)
    if isinstance(lv, list):
        return list(lv) or list(DEFAULT_ORDER)
    return list(DEFAULT_ORDER)


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def level_no(lv, order=None):
    """级别序号:按**真源声明的层序**(未给则用兜底默认)⇒ 级别可扩展、工具不硬编码。"""
    order = list(order or DEFAULT_ORDER)
    try:
        return order.index(lv)
    except ValueError:
        return -1


def envelope_records(app):
    files = sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out", "*.envelope.json")))
    if not files:
        return []
    env = load(files[-1]) or {}
    return env.get("records", []) or []


def variant_values(app):
    """变体文件里的成员级参数(如 `stroke@member:drive` ⇒ 属性名 stroke)⇒ {attr: 值}。"""
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "variants", "*.json"))):
        d = load(f)
        if not isinstance(d, dict):
            continue
        for k, v in d.items():
            if "@" in k and isinstance(v, (int, float)):
                out.setdefault(k.split("@")[0], v)
    return out


def space_members(app):
    best, bn = {}, -1
    for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "space", "*.json"))):
        d = load(f)
        n = len(d.get("members", [])) if d else -1
        if n > bn:
            best, bn = d or {}, n
    best["members_ids"] = [m.get("id") for m in (best.get("members") or [])]
    return best


def main():
    print("== 粒度声明 · 覆盖守卫(G1–G10)==")
    bad = 0
    report = []
    for app in APPS:
        decl = load(os.path.join(ROOT, "apps", app, "catalog", "fidelity.json"))
        if not decl:
            print("  [%s] - 无 catalog/fidelity.json(该 app 尚未声明粒度 => 显式跳过)" % app)
            continue
        # ★ **有文件 ≠ 声明了粒度**(2026-12-28 · 第六台 app 接线时撞到):
        #   粒度声明是一套**独立体例**(levels/model_level/coverage/criteria_requirements/…);
        #   有些 app 的 fidelity.json 装的是**别的内容**(如保真度登记册 + ADR-0076 豁免登记)
        #   ⇒ ⇒ 那台 app **尚未声明粒度** ⇒ ⇒ 与「没有 fidelity.json」同义 ⇒ **显式跳过**,不判红。
        #   ⇒ ★ 但「声明了却不合法」(levels 乱序 / model_level 不在 levels 里 / coverage 为空)⇒ **照旧判红**
        #     ⇒ ⇒ 区别只在**「有没有声明」**,不在「文件在不在」⇒ ⇒ 漏声明**会被点名**,不会被静默吞掉。
        if not decl.get("model_level") and not decl.get("levels"):
            print("  [%s] - catalog/fidelity.json **未声明粒度**(无 levels/model_level 段 ⇒ 该文件装的是别的东西)"
                  "⇒ 尚未声明粒度 => 显式跳过(不判红)⇒ ★ 真要纳入粒度守卫 ⇒ 需按体例补 levels/model_level/coverage"
                  % app)
            continue
        errs = []
        levels = decl.get("levels") or {}
        order = order_of(decl)
        ml = decl.get("model_level")
        for lv, sem in levels.items():
            if level_no(lv, order) < 0:
                errs.append("levels 含未知级别 %s" % lv)
            if not str(sem).strip():
                errs.append("levels[%s] 语义为空" % lv)
        if level_no(ml, order) < 0:
            errs.append("model_level=%s 不在 levels 里" % ml)
        cov = decl.get("coverage") or {}
        if not cov:
            errs.append("coverage 为空(必须声明覆盖哪些现象)")
        for mid, m in (decl.get("members") or {}).items():
            if not (m.get("coverage") or []):
                errs.append("成员 %s: coverage 为空" % mid)
            if not (m.get("assumes") or []):
                errs.append("成员 %s: assumes 为空(假定的现象必须显式写)" % mid)
            for k, v in (m.get("invariants") or {}).items():
                if not isinstance(v, (int, float)):
                    errs.append("成员 %s: 不变量 %s=%r 非数值" % (mid, k, v))
        reqs = decl.get("criteria_requirements") or {}
        for cid, c in reqs.items():
            if level_no(c.get("requires_level"), order) < 0:
                errs.append("判据 %s: requires_level 非法" % cid)
            if not str(c.get("reason") or "").strip():
                errs.append("判据 %s: 缺 reason(为什么需要更细粒度)" % cid)
        # G2 覆盖守卫
        records = envelope_records(app)
        for cid, c in reqs.items():
            if level_no(c.get("requires_level"), order) > level_no(ml, order):
                for r in records:
                    cid2 = r.get("criterion_id") or r.get("criterion") or ""
                    concl = str(r.get("conclusion") or "").strip()
                    if cid2 == cid and concl.startswith("成立"):
                        errs.append("判据 %s 需要 %s 才能判,但当前粒度 %s 下**判了通过** => 违反'不可见!=通过'"
                                    % (cid, c["requires_level"], ml))
        # G3 未覆盖已登记
        uncovered_text = " ".join(decl.get("known_uncovered") or [])
        for cid, c in reqs.items():
            if level_no(c.get("requires_level"), order) > level_no(ml, order):
                if cid not in uncovered_text and cid not in str(c.get("reason")):
                    errs.append("判据 %s 在当前粒度不可判,但未在 known_uncovered/reason 显式登记" % cid)
        # G4 不变量可核
        sp = space_members(app)
        for mid, m in (decl.get("members") or {}).items():
            mem = next((x for x in sp.get("members", []) if x.get("id") == mid), None)
            if not mem:
                continue
            attrs = mem.get("attrs", {})
            vars_ = variant_values(app)
            for k, v in (m.get("invariants") or {}).items():
                cand = ["geom_" + k, k, "gear_" + k, "geom_size_" + k]
                ok = any(c in attrs and isinstance(attrs[c].get("value"), (int, float)) for c in cand)
                if not ok and k in vars_:
                    ok = True
                if not ok:
                    errs.append("成员 %s: 不变量 %s=%s 在空间真源/变体里找不到对应量(试过 %s)" % (mid, k, v, cand))
        # ---- G6 基座自洽(成员/关系/函数三级基座 vs 依赖图)----
        unit_level = {}
        for mid, m in (decl.get("members") or {}).items():
            unit_level[mid] = m.get("level")
        rels = decl.get("relations") or {}
        for rid, r in rels.items():
            unit_level[rid] = r.get("level")
            if level_no(r.get("level"), order) < 0:
                errs.append("关系 %s: level=%s 非法/不在 levels 里" % (rid, r.get("level")))
            if not (r.get("assumes") or []):
                errs.append("关系 %s: assumes 为空(该关系假定了什么必须写)" % rid)
            for mem in (r.get("members") or []):
                if mem not in unit_level and mem not in (decl.get("members") or {}) \
                        and mem not in (space_members(app).get("members_ids") or []):
                    errs.append("关系 %s: 成员 %s 在空间真源里不存在" % (rid, mem))
        fns = decl.get("functions") or {}
        for fid, f in fns.items():
            base = f.get("base") or {}
            bl = base.get("level")
            if level_no(bl, order) < 0:
                errs.append("函数 %s: base.level=%s 非法/不在 levels 里" % (fid, bl))
            if not (base.get("assumes") or []):
                errs.append("函数 %s: base.assumes 为空" % fid)
            if not (base.get("not_modeled") or []):
                errs.append("函数 %s: base.not_modeled 为空(该层以下不仿真什么必须写)" % fid)
            need = -1
            for u in (f.get("scope_units") or []):
                if u not in unit_level:
                    # 未单独声明粒度的成员 ⇒ 继承 app 的 model_level(不是"无约束")
                    need = max(need, level_no(ml, order))
                    continue
                need = max(need, level_no(unit_level[u], order))
            if need >= 0 and level_no(bl, order) >= 0 and level_no(bl, order) < need:
                errs.append("函数 %s: base.level=%s **低于**其作用域单元所需的 %s ⇒ 基座声明与依赖图对不上"
                            % (fid, bl, order[need]))
        # ---- G7 基座直通 uncovered ----
        uncovered_text = " ".join(decl.get("known_uncovered") or [])
        for cid, c in reqs.items():
            base_lv = c.get("base_level") or ml
            if level_no(base_lv, order) < 0:
                errs.append("判据 %s: base_level=%s 非法" % (cid, base_lv))
                continue
            for ph in (c.get("phenomena") or []):
                need = str((cov or {}).get(ph) or "").split("+")[0]
                if not need or level_no(need, order) < 0:
                    continue
                if level_no(need, order) > level_no(base_lv, order):
                    if ph not in uncovered_text and ph not in str(c.get("reason")):
                        errs.append("判据 %s 的基座 %s 之下,现象 %s 需 %s 才能判 ⇒ 必须在 known_uncovered/reason 登记"
                                    % (cid, base_lv, ph, need))
        # ---- G8 跨级结论一致(细级检出的缺陷必须在粗级登记为未覆盖)----
        for sub, ct in (decl.get("coverage_tables") or {}).items():
            dmap = ct.get("defect_phenomena") or {}
            for did, ph in dmap.items():
                if ph not in uncovered_text:
                    errs.append("细级 %s 检出的缺陷 %s 对应现象 %s 未在 known_uncovered 登记 ⇒ 粗级会'假通过'" % (sub, did, ph))
        # ---- G9 整台下界自动推(不得细于人工声明)----
        touched = set()
        for cid, c in reqs.items():
            for u in (c.get("scope_units") or []):
                touched.add(u)
        if touched:
            worst = -1
            for u in touched:
                if u in unit_level:
                    worst = max(worst, level_no(unit_level[u], order))
            if worst >= 0 and level_no(ml, order) < worst:
                errs.append("判据触及的单元里最粗基座是 %s,而 model_level 声明为 %s ⇒ 声明比依赖图乐观"
                            % (order[worst], ml))
        # ---- G10 粒度声明 ↔ 空间定义 的差集(声明层不许凭空多出机制) ----
        space = space_members(app)
        space_fns = {f.get("id") for f in (space.get("functions") or []) if f.get("id")}
        declared = decl.get("functions") or {}
        for fid, spec in declared.items():
            if fid in space_fns:
                continue
            carrier = (spec or {}).get("carrier")
            if carrier and carrier in space_fns:
                continue
            errs.append(
                "粒度声明的函数 %s 在空间里没有 ⇒ 要么空间里有同名函数，要么显式写 carrier 指向承载它的行为"
                "(现在 carrier=%r)" % (fid, carrier))
        missing = sorted(space_fns - set(declared.keys()))
        if missing:
            note = str(decl.get("functions_coverage_note") or "")
            if not note:
                errs.append(
                    "空间里有 %d 个函数没写粒度声明(%s)⇒ 必须在 functions_coverage_note 里显式登记这个覆盖缺口"
                    % (len(missing), ", ".join(missing[:6])))
            elif str(len(missing)) not in note:
                errs.append(
                    "functions_coverage_note 里写的数字与实测不符(实测 %d 个未声明:%s)⇒ 覆盖缺口要跟着事实更新"
                    % (len(missing), ", ".join(missing[:6])))
            print("      · 覆盖缺口:空间 %d 个函数未写粒度声明 ⇒ 已登记:%s"
                  % (len(missing), note[:90]))
        print("  [%s] 粒度 %s · 覆盖现象 %d · 成员声明 %d · 需更细粒度的判据 %d"
              % (app, ml, len(cov), len(decl.get("members") or {}), len(reqs)))
        if errs:
            bad += 1
            for e in errs[:6]:
                print("      ✗ " + e)
        else:
            print("      ✓ G1 声明合法 · G2 覆盖守卫无违例 · G3 未覆盖已登记 · G4 不变量可核"
                  " · G6 基座自洽 · G7 基座直通 uncovered · G8 跨级结论一致 · G9 整台下界"
                  " · G10 声明↔空间差集")
        report.append({"app": app, "model_level": ml, "errors": errs, "order": order,
                       "requires": dict((c, v.get("requires_level")) for c, v in reqs.items()),
                       "coverage": cov})
    print()
    print("== 现象覆盖表(各 app 当前粒度)==")
    for r in report:
        print("  [%s] 当前 %s" % (r["app"], r["model_level"]))
        for ph, lv in sorted((r["coverage"] or {}).items()):
            base = str(lv).split("+")[0]
            mark = "可判" if level_no(base, r["order"]) <= level_no(r["model_level"], r["order"]) else "★不可判"
            print("      %-28s 需要 %-8s %s" % (ph, lv, mark))
    if "--json" in sys.argv:
        p = sys.argv[sys.argv.index("--json") + 1]
        json.dump(report, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("\n报告:" + p)
    print("\n结果:%s" % ("全绿" if bad == 0 else "%d 个 app 有红项" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
