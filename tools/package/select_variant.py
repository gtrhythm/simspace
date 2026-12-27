#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""所选变体：记录 · 比对 · 执行差分 —— 把"造哪一台"变成**可机检的一等公民**。

> **为什么要有这个工具**：变体不是"参数彩蛋"，而是**这台设备到底造哪一台**。
> 一旦定了变体，① 判据必须按它算（"实物能干的事，模型说它能干"）② 采购清单必须按它裁剪
> ③ 几何/资产里与传动形态有关的部分必须跟它一致。⇒ 这三件事以前**没有一处是机器接管的**。

## 本工具的三件事
  ① `list`  列出全部变体 + 各自的判据结论（从**产物**读，不复算、不编数字）
  ② `diff`  **执行差分表**：选它要改哪些空间属性 / 判据过不过 / 采购影响 / 要重跑哪条链
  ③ `set`   **记录**所选变体（真源文件 `apps/<app>/catalog/selected_variant.json`）
     —— 决策是**人的**，本工具只做记录与差分；`--decided-by` 要求显式填人/角色（不许留空）

## 真源位置（唯一）
  `apps/<app>/catalog/selected_variant.json` ⇒ 制造侧与审计侧都读它（不复制、不两份）

## 诚实边界
  ★ 本工具**不改**空间定义与资产层：变体是**装载期参数覆盖**，空间文件是机器族模板
    （把它烤进空间会让其它变体的判据计算基准被污染）。
  ★ 传动形态引起的**资产几何差异**（如 N20 电机 ↔ NEMA17）不在目录的 variant 标签里
    ⇒ 工具会**点名**哪些成员的资产需要重新声明，但不会替人声明。

用法:
  python3 tools/package/select_variant.py list --app coffee-switch-actuator
  python3 tools/package/select_variant.py diff --app coffee-switch-actuator --variant J-belt-stepper40t-slide
  python3 tools/package/select_variant.py set  --app coffee-switch-actuator --variant J-belt-stepper40t-slide \
          --decided-by "用户" --basis "动作时间 0.48 s(余量 3.1×)"
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import glob
import json

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# ★ 空间文件选择：与登记表机检(tools/registry/check_registry.sh)同一套 ⇒ 不用"猜"
PASS_CONCL = ("成立", "pass", "ok", "true", "是", "通过")


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def variants(app):
    d = os.path.join(ROOT, "apps", app, "variants")
    out = {}
    if not os.path.isdir(d):
        return out
    for f in sorted(os.listdir(d)):
        if not f.endswith(".json") or f == "index.json":
            continue
        v = load(os.path.join(d, f))
        if isinstance(v, dict):
            out[f[:-5]] = v
    return out


def space(app):
    # ★ 空间真源文件**从清单读**(tools/apps.json 的 space_file 段)⇒ 工具里没有逐 app 表
    p, _st = space_file_for(ROOT, app)
    return load(p) if p else None


def selected_path(app):
    return os.path.join(ROOT, "apps", app, "catalog", "selected_variant.json")


def selected(app):
    d = load(selected_path(app)) or {}
    return d.get("selected") or ""


def baseline_variant(app):
    """该 app 的**基线变体**(= 这台设备**实际**的配置,判据的参照)。

    口径(三段,逐段回退):
      ① 变体表里有名字带 `baseline` 的 ⇒ 就是它(telehand/lab)
      ② 名字以 `A-` 开头的 ⇒ 就是它(各 app 的约定:A = 基线;coffee 的 A 与 H 描述同一台机器)
      ③ **用空间真源反推**:空间里那些成员属性,和哪个变体的覆盖项**同值最多**,
         那个变体就是这台设备当前的配置
         (laser:空间 = screw 构型 ⇒ **screw 才是基线**;★ 不是字母序第一个"belt"
          —— 否则会拿错的机器去判、得出假的"不可下单")
    """
    ids = sorted(variants(app).keys())
    if not ids:
        return ""
    for vid in ids:
        if "baseline" in vid.lower():
            return vid
    for vid in ids:
        if vid.upper().startswith("A-"):
            return vid
    sp = space(app)
    if not sp:
        return ids[0]
    mem = {}
    for m in (sp.get("members") or []):
        for k, v in (m.get("attrs") or {}).items():
            mem["%s@member:%s" % (k, m.get("id"))] = (v.get("value") if isinstance(v, dict) else v)
    best, best_score = None, (-1, -1.0)
    for vid in ids:
        ov = variants(app).get(vid) or {}
        same = total = 0
        for k, v in ov.items():
            if str(k).startswith("_"):
                continue
            if k not in mem:
                continue
            total += 1
            if mem[k] == v:
                same += 1
        # ★ 比"同值条数"而不是比例:比例会让**覆盖项很少**的变体(如只覆盖 6 项的 optics-fiber)
        #   靠 6/6 压过覆盖 32 项、同值 31 条的 screw ⇒ 基线会被挑错。
        score = (same, (same / total) if total else 0.0)
        if score > best_score:
            best, best_score = vid, score
    return best or ids[0]


def judge(app, vid):
    """取某个变体的判据结论 ⇒ (rows, 来源说明)。
    行: (判据 id, 值, 是否成立, 说明, margin)
    ★ 优先用**该 app 自己的判据汇总产物**(生产脚本写的那份)⇒ 不自己另立口径:
      · `run/out/kernel-run-summary.json`(telehand/lab:每变体每判据的结论)
      · `run/out/results.json`(coffee:每变体的 criteria[] 逐条 ok)
    拿不到才回落到逐信封聚合。"""
    # ① app 自带结果文件(coffee)
    res = load(os.path.join(ROOT, "apps", app, "run", "out", "results.json"))
    if isinstance(res, dict) and isinstance(res.get(vid), dict):
        crits = res[vid].get("criteria")
        if isinstance(crits, list) and crits:
            return [(c.get("id") or "?", c.get("value"), c.get("ok"),
                     c.get("note") or "", c.get("margin")) for c in crits], "run/out/results.json"
    # ② app 自己的判据汇总(每条目 = 一个判据在某个变体下的结论)
    summ = load(os.path.join(ROOT, "apps", app, "run", "out", "kernel-run-summary.json"))
    if isinstance(summ, dict) and summ:
        # lab 的逐条明细在 `items` 下;telehand 的直接在顶层
        items = summ.get("items") if isinstance(summ.get("items"), dict) else summ
        rows = []
        for k, v in items.items():
            if not isinstance(v, dict):
                continue
            key = str(k)
            if "/" in key:
                sv, sc = key.split("/", 1)
            else:
                sv, sc = vid, key
            if sv != vid:
                continue
            conc = v.get("conclusions") or {}
            n_ok = sum(n for c, n in conc.items() if str(c).startswith("成立"))
            n_bad = sum(n for c, n in conc.items() if not str(c).startswith("成立"))
            n = v.get("records") or (n_ok + n_bad)
            ok = (n_bad == 0)
            why = ("全部 %d 条成立" % n_ok if ok else "**%d/%d 条不成立**" % (n_bad, n))
            if v.get("error"):
                why += " · 运行错误:%s" % str(v.get("error"))[:60]
            rows.append((sc, n, ok, why, None))
        if rows:
            return rows, "run/out/kernel-run-summary.json"
    # ③ 逐信封聚合(兜底)
    pats = sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out", "%s.*.envelope.json" % vid)))
    rows = []
    for p in pats:
        env = load(p) or {}
        for rec in (env.get("records") or []):
            concl = str(rec.get("conclusion") or rec.get("verdict") or "").strip()
            ok = any(concl.lower() == x.lower() for x in PASS_CONCL) or concl.startswith("成立")
            w = rec.get("witness") or {}
            rows.append((rec.get("criterion_id") or rec.get("criterion") or "?",
                         w.get("value"), ok, concl, w.get("margin")))
    if rows:
        return rows, "run/out/*.envelope.json(%d 个)" % len(pats)
    # ④ ★ **按请求参数归属**(产物按**场景**命名而不是按变体命名的 app,如 laser-engraver):
    #    请求里带着该变体的装载期覆盖 ⇒ 逐条比对 ⇒ 命中的请求就是这台变体的判据产物
    ov_raw = load(os.path.join(ROOT, "apps", app, "variants", vid + ".json"))
    ov = {}
    if isinstance(ov_raw, dict):
        ov = {k: v for k, v in ov_raw.items() if not str(k).startswith("_")}
    elif isinstance(ov_raw, list):
        ov = {}          # ★ 列表形态的变体文件(如 laser 的 power-scan)⇒ 无覆盖项可比
    if ov:
        out_dir = os.path.join(ROOT, "apps", app, "run", "out")
        for rq in sorted(glob.glob(os.path.join(out_dir, "*.request.json"))):
            q = load(rq) or {}
            pr = q.get("params") or {}
            if not pr:
                continue
            if all(k in pr and pr[k] == v for k, v in ov.items()):
                env_path = rq.replace(".request.json", ".envelope.json")
                env = load(env_path) or {}
                # ★ 判据 id:信封记录里常常没有 ⇒ 用**请求里的 judge.criterion**(它写明测哪条)
                qj = q.get("judge") or {}
                crit_from_req = qj.get("criterion") or ""
                for rec in (env.get("records") or []):
                    concl = str(rec.get("conclusion") or rec.get("verdict") or "").strip()
                    ok = any(concl.lower() == x.lower() for x in PASS_CONCL) or concl.startswith("成立")
                    w = rec.get("witness") or {}
                    cid = (rec.get("criterion_id") or rec.get("criterion")
                           or crit_from_req or "?")
                    rows.append((cid, w.get("value"), ok, concl, w.get("margin")))
                if rows:
                    return rows, "run/out/%s.envelope.json(按**请求参数**归属)" % os.path.basename(rq).replace(".request.json", "")
    return [], "**无判据产物**"


def failing(rows):
    """rows ⇒ 不成立的判据 id 列表。"""
    return [r[0] for r in rows if r[2] is False]


def split_failures(app, vid, rows):
    """把"不成立"分成两类(用**基线变体**做对照,不发明语义):
      · **系统��**(基线也不成立)⇒ 设备级缺口 ⇒ 红
      · **变体特有**(基线成立)⇒ 这个变体自己的问题 ⇒ 显示,由人判
    ⇒ (系统���list, 变体特有list, 基线id)"""
    bad = set(failing(rows))
    base = baseline_variant(app)
    if not base or base == vid:
        return sorted(bad), [], base
    brows, _ = judge(app, base)
    base_bad = set(failing(brows))
    systemic = sorted(bad & base_bad)
    specific = sorted(bad - base_bad)
    return systemic, specific, base


def overlay_diff(app, vid):
    """把覆盖项落到空间成员属性上 ⇒ [(属性, 成员/对, 现值, 新值)]。"""
    ov = variants(app).get(vid) or {}
    sp = space(app)
    if not sp:
        return []
    members = {m.get("id"): m for m in (sp.get("members") or [])}
    out = []
    for k, v in ov.items():
        if k.startswith("_"):
            continue
        if "@member:" in k:
            name, mid = k.split("@member:", 1)
            m = members.get(mid)
            cur = None
            if m:
                a = (m.get("attrs") or {}).get(name)
                if isinstance(a, dict):
                    cur = a.get("value")
                else:
                    cur = a
            out.append((name, "member:" + mid, cur, v))
        elif "@pair:" in k:
            name, pid = k.split("@pair:", 1)
            cur = None
            for a in (sp.get("attributes") or []):
                own = a.get("owner") or {}
                if a.get("name") == name and own.get("id") == pid:
                    cur = a.get("value")
            out.append((name, "pair:" + pid, cur, v))
        else:
            out.append((k, "?", None, v))
    return out


def geom_touched(app, vid):
    """哪些成员的**包围盒属性**被变体改了 ⇒ 该成员的资产(visual-map 各 part 的 size)需要重新声明。"""
    sp = space(app)
    if not sp:
        return []
    touched = []
    for name, owner, cur, new in overlay_diff(app, vid):
        if name.startswith("geom_size") or name in ("geom_shape",):
            mid = owner.split(":", 1)[1] if ":" in owner else owner
            if mid not in touched:
                touched.append(mid)
    return touched


def usage_of(app, vid):
    """变体→件归属（人工确认为准；未确认时如实说未确认）。"""
    u = load(os.path.join(ROOT, "apps", app, "catalog", "variant_usage.json")) or {}
    v = (u.get("variants") or {}).get(vid) or {}
    return v.get("part_ids") or [], v.get("suggested") or []


def cmd_list(app):
    vs = variants(app)
    sel = selected(app)
    base = baseline_variant(app)
    print("== %s 的变体(%d 个)==  基线变体:%s" % (app, len(vs), base or "(无)"))
    print("   所选变体:%s" % (sel if sel else "**未记录**(待人拍板)"))
    for vid, ov in vs.items():
        rows, src = judge(app, vid)
        if rows:
            sys_bad, own_bad, _ = split_failures(app, vid, rows)
            tag = ""
            if sys_bad:
                tag = " · 系统性缺口:%s" % ",".join(sys_bad)
            elif own_bad:
                tag = " · 变体特有:%s" % ",".join(own_bad)
            else:
                tag = " · **判据全过**"
            print("   %-28s 判据 %d 条%s%s"
                  % (vid, len(rows), tag, ("  ← 所选" if vid == sel else "")))
        else:
            print("   %-28s 判据:无产物%s" % (vid, ("  ← 所选" if vid == sel else "")))
        note = ov.get("_note")
        if note:
            print("        %s" % note[:110])
    return 0


def cmd_diff(app, vid):
    vs = variants(app)
    if vid not in vs:
        print("变体 %s 不在 apps/%s/variants/ 里(有:%s)" % (vid, app, ", ".join(vs)))
        return 1
    print("== 执行差分：%s · 变体 %s ==" % (app, vid))
    note = vs[vid].get("_note")
    if note:
        print("变体说明:%s" % note)
    print()
    print("① 空间属性改动(装载期覆盖 ⇒ 落到空间成员/对)")
    rows = overlay_diff(app, vid)
    if not rows:
        print("   (无覆盖项 ⇒ 与基线同)")
    for name, owner, cur, new in rows:
        mark = "" if cur == new else "  ← 变"
        print("   %-22s %-28s 现值 %-12s → 新值 %-12s%s" % (name, owner, cur, new, mark))
    print()
    print("② 判据结论(从产物读)")
    jrows, src = judge(app, vid)
    if jrows:
        n_bad = 0
        for cid, val, ok, nt, margin in jrows:
            if ok is False:
                n_bad += 1
            print("   %-18s %-12s %-6s %s" % (cid, val, "成立" if ok else "**不成立**", (nt or "")[:60]))
        print("   ⇒ 不成立 %d / %d 条(来源 %s)" % (n_bad, len(jrows), src))
    else:
        print("   **无判据产物** ⇒ 无法证明这台能过判据")
    print()
    print("③ 采购影响(变体→件归属)")
    owned, sug = usage_of(app, vid)
    if owned:
        print("   已确认归属 %d 件:%s" % (len(owned), ", ".join(owned[:12])))
    else:
        print("   **归属未确认** ⇒ 采购清单无法按变体裁剪(现在买全目录 = 多报)")
    # ★ **按模型数字推导**的候选(工具 tools/package/derive_variant_parts.py)⇒ 比关键词靠谱
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import derive_variant_parts as dvp
        drows = dvp.derive(app, vid)
    except Exception as ex:      # 推导失败不许静默
        drows = []
        print("   (推导失败:%s)" % ex)
    if drows:
        bycat = {}
        for r in drows:
            bycat.setdefault(r["category"], []).append(r)
        for c in sorted(bycat):
            print("   · %s" % c)
            for r in bycat[c][:8]:
                print("       %-40s %s" % (r["part_id"], r["why"][:76]))
            if len(bycat[c]) > 8:
                print("       … 另有 %d 件同类" % (len(bycat[c]) - 8))
        dids = sorted({r["part_id"] for r in drows})
        print("   ⇒ **按数字推导到 %d 件**(与关键词建议合并后,仍须人确认)" % len(dids))
    else:
        print("   (按数字推不出件 ⇒ 如实登记,不猜)")
    if sug:
        print("   关键词建议 %d 件(仅建议,须人确认):%s" % (len(sug), ", ".join(sug[:10])))
    print()
    print("④ 资产几何影响(需人重新声明 ⇒ 本工具不代劳)")
    gt = geom_touched(app, vid)
    if gt:
        print("   ★ 变体改了这些成员的包围盒属性 ⇒ visual-map 里它们的各 part 尺寸要重声明并重生成:%s"
              % ", ".join(gt))
    else:
        print("   变体未改包围盒属性 ⇒ 成员级资产尺寸不变")
        print("   ★ 但**传动形态差异**(电机/带轮/带的**具体件**)不在变体标签里 ⇒ 需人工核对"
              "(coffee 的 motor/pulley/belt 三个资产)")
    print()
    print("⑤ 要重跑的链")
    for c in ["apps/%s/run/run.sh(判据/预算)" % app,
              "资产层重生成(若 ④ 有变化)",
              "BOM 投影 → 制造包",
              "精确档 + 实物闭环 C1–C4",
              "下单包构建 + 门禁 O1–O7"]:
        print("   · %s" % c)
    return 0


def cmd_set(app, vid, decided_by, basis, force):
    vs = variants(app)
    if vid not in vs:
        print("变体 %s 不存在(有:%s)" % (vid, ", ".join(vs)))
        return 1
    if not decided_by.strip():
        print("★ 必须显式填 --decided-by(决策是人做的,不许留空)")
        return 1
    cur = selected(app)
    if cur and cur != vid and not force:
        print("★ 已记录所选变体 = %s;要改成 %s 请加 --force" % (cur, vid))
        return 1
    doc = {"schema": "simspace-selected-variant/1.0", "app": app, "selected": vid,
           "decided_by": decided_by, "decided_at": __import__("time").strftime("%Y-%m-%d"),
           "basis": basis or "",
           "note": "★ 所选变体 = 这台设备造哪一台;判据必须按它算"
                   "(机检 tools/validate/check_selected_variant.py);采购清单按它裁剪"}
    dump(selected_path(app), doc)
    print("已记录:%s ⇒ %s" % (os.path.relpath(selected_path(app), ROOT), vid))
    # ★ 选型 ⇒ **按模型数字推导该变体的件** ⇒ 写进 variant_usage 的 suggested(待人工确认)
    #   ⇒ 采购清单立刻能标出"变体内 / 目录存量",裁剪效果当场可见
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import derive_variant_parts as DVP
        rows = DVP.derive(app, vid)
        ids = sorted({r["part_id"] for r in rows})
        up = os.path.join(ROOT, "apps", app, "catalog", "variant_usage.json")
        udoc = load(up) or {}
        v = (udoc.get("variants") or {}).get(vid)
        if v is not None:
            old_ids = set(v.get("suggested") or [])
            merged = sorted(old_ids | set(ids))
            v["suggested"] = merged
            v["suggested_by_numbers"] = ids
            dump(up, udoc)
            print("   ⇒ 按模型数字推导出 %d 件(合并后建议 %d 件)⇒ 已写入 catalog/variant_usage.json 的 suggested"
                  "（**part_ids 仍为空 ⇒ 待人工确认**）" % (len(ids), len(merged)))
    except Exception as ex:
        print("   ! 推导失败:%s" % ex)
    jrows, src = judge(app, vid)
    n_bad = sum(1 for r in jrows if r[2] is False)
    if jrows:
        print("   该变体判据:%d 条 · 不成立 %d 条(来源 %s)" % (len(jrows), n_bad, src))
        if n_bad:
            print("   ★ 注意:该变体有 %d 条判据不成立 ⇒ 不能选它(机检会红)" % n_bad)
    else:
        print("   ★ 无判据产物 ⇒ 选了它也无法证明『实物能过判据』")
    # 采购清单刷新(把裁剪结果落到"买什么"表里)
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import build_purchase_order as BPO
        doc2 = BPO.build(app)
        n_in = sum(1 for r in doc2["rows"] if r["in_selected_variant"] == "是")
        n_out = sum(1 for r in doc2["rows"] if r["in_selected_variant"] == "否")
        n_unk = sum(1 for r in doc2["rows"] if r["in_selected_variant"] == "未确认")
        print("   ⇒ 采购清单裁剪效果:变体内 %d 件 · 变体外 %d 件 · 未确认 %d 件(外购合计 %d)"
              % (n_in, n_out, n_unk, len(doc2["rows"])))
        BPO.main.__doc__  # noqa
        os.makedirs(os.path.join(ROOT, "artifacts", "purchase-orders", app), exist_ok=True)
        with open(os.path.join(ROOT, "artifacts", "purchase-orders", app, "purchase-order.md"),
                  "w", encoding="utf-8") as fh:
            fh.write(BPO.render(doc2))
    except Exception as ex:
        print("   ! 采购清单刷新失败:%s" % ex)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "diff", "set"])
    ap.add_argument("--app", required=True)
    ap.add_argument("--variant")
    ap.add_argument("--decided-by", default="")
    ap.add_argument("--basis", default="")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.cmd in ("diff", "set") and not args.variant:
        print("--variant 必填")
        return 2
    if args.cmd == "list":
        return cmd_list(args.app)
    if args.cmd == "diff":
        return cmd_diff(args.app, args.variant)
    return cmd_set(args.app, args.variant, args.decided_by, args.basis, args.force)


if __name__ == "__main__":
    sys.exit(main())
