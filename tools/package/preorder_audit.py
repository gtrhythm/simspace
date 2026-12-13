#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下单前审计 —— 以"要把包交给外部厂"为视角，量化还差什么。

> 与"订单就绪度"互补：就绪度问**每一件**能不能造；本审计问**这套包能不能真的下单**：
> 装配图有没有紧固件位置 · 装配步骤的工具/扭矩有没有出处 · 检验量具能不能采购 ·
> 采购有没有单价/交期/起订量 · 打印件有没有耗材与工时估算 · 外购件有没有备选来源。

用法: python3 tools/package/preorder_audit.py [--app <dir>] [--md <输出>]
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
GAUGES = ["卡尺", "塞规", "千分尺", "扭力", "螺纹规", "百分表", "高度尺", "万能角度尺", "目测", "直尺"]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def audit(app):
    app_dir = os.path.join(ROOT, "apps", app)
    mdir = os.path.join(app_dir, "manufacturing")
    A = []          # (检查项, 通过数, 总数, 缺口说明)

    # ① 紧固件连接绑定（装配图能不能标出"这里用什么紧"）
    #   ★ 区分三层:**已确认绑定**(人签字后生效,读 fastener_bindings.json)
    #            / **有目录候选(待确认)** / **无候选(需采购选型)**
    #   ★ 口径同源:签字生效的结果在 fastener_bindings.json ⇒ 这里必须读它,
    #     否则"人已签字"却显示 0 已确认(假红)。真源 fasteners.json 的 declared 另记一行。
    fw = load(os.path.join(mdir, "assembly", "fasteners.json")) or {}
    edges = fw.get("edges") or []
    declared_src = sum(1 for e in edges if e.get("status") == "declared" or e.get("fastener"))
    fb = load(os.path.join(mdir, "assembly", "fastener_bindings.json")) or {}
    fb_counts = fb.get("counts") or {}
    bound = fb_counts.get("confirmed", 0)
    n_total = fb_counts.get("total", len(edges))
    tp0 = load(os.path.join(mdir, "assembly", "torque_plan.json")) or {}
    trows = tp0.get("rows") or []
    with_cand = sum(1 for r in trows if r.get("catalog_candidates"))
    no_cand = len(trows) - with_cand
    A.append(("紧固件连接**已确认绑定**(人签字生效)", bound, n_total,
              "读 fastener_bindings.json ⇒ 与签字工作流同源;确认数 ⇒ 装配图可直接标注紧固件"))
    A.append(("紧固件连接**真源已声明**", declared_src, len(edges),
              "fasteners.json 里 status=declared 的连接(装配图真源)"))
    A.append(("紧固件连接**有目录候选**(待确认)", with_cand, len(trows),
              "候选只引用目录里真实存在的条目 ⇒ 人工确认即成正式绑定"))
    A.append(("紧固件连接**无候选**(需采购选型)", no_cand, len(trows),
              "目录里没有对应规格的紧固件 ⇒ 需先采购选型"))

    # ② 装配步骤的工具与扭矩出处(★ 区分"已确认"与"有建议(待确认)")
    od = load(os.path.join(mdir, "assembly", "order.json")) or {}
    steps = od.get("steps") or []
    # ★ **已确认** = 工具已推出**且**人确认过(整批 confirm_all 或逐条)⇒ 机器建议不算确认
    with_tool = sum(1 for s in steps
                    if s.get("tool") and "未声明" not in str(s.get("tool"))
                    and s.get("tool_confirmed") is True)
    _sc = load(os.path.join(mdir, "assembly", "step_tool_confirmations.json")) or {}
    _derive_note = ("工具由已确认紧固件推导 ⇒ 人在 `step_tool_confirmations.json` 的 `confirm_all` 一处签字即可"
                    if _sc else "工具尚未推出(需先签紧固件)")
    tp = load(os.path.join(mdir, "assembly", "torque_plan.json")) or {}
    suggested = len(tp.get("rows") or [])
    A.append(("装配步骤工具/扭矩**已确认**", with_tool, len(steps),
              "未确认 ⇒ 装配工时与工具采购无法预估(%s)" % _derive_note))
    A.append(("装配扭矩**有依据的建议**(待确认)", suggested, len(tp.get("rows") or []) or suggested,
              "工程默认档建议已生成(见 assembly/torque_plan.json)⇒ 需按实际厂商件确认后转正式声明"))

    # ③ 检验量具能不能采购（量具名是否在目录里有对应条目）
    cat_ids = set()
    for cf in os.listdir(os.path.join(app_dir, "catalog")):
        if not cf.startswith("parts-"):
            continue
        d = load(os.path.join(app_dir, "catalog", cf)) or {}
        for it in (d.get("items") or d.get("parts") or []):
            if isinstance(it, dict) and it.get("id"):
                cat_ids.add(str(it["id"]))
                cat_ids.add(str(it.get("name") or ""))
    used_gauges = set()
    cards_dir = os.path.join(mdir, "process-cards")
    if os.path.isdir(cards_dir):
        for f in os.listdir(cards_dir):
            if not f.endswith(".md"):
                continue
            txt = open(os.path.join(cards_dir, f), encoding="utf-8").read()
            for g in GAUGES:
                if g in txt:
                    used_gauges.add(g)
    # ★ 口径收紧:① "目测/外观"**不需要采购** ⇒ 不算缺;② 目录里**有条目**还不算能买 ⇒
    #   要**有厂商 + 规格页**才算"可采购"(否则半成品条目会把这项刷绿)。
    NON_PURCHASE = ("目测", "外观")
    need_gauges = {g for g in used_gauges if not any(np in g for np in NON_PURCHASE)}
    cat_vendor = {}
    for cf in os.listdir(os.path.join(app_dir, "catalog")):
        if not cf.startswith("parts") or not cf.endswith(".json"):
            continue
        _d = load(os.path.join(app_dir, "catalog", cf)) or {}
        _items = []
        for _k in ("parts", "items"):
            _v = _d.get(_k)
            if isinstance(_v, list):
                _items += [x for x in _v if isinstance(x, dict)]
        for _c in _d.get("categories") or []:
            if isinstance(_c, dict):
                _items += [x for x in (_c.get("items") or []) if isinstance(x, dict)]
        for _it in _items:
            _pid = str(_it.get("id") or "")
            _nm = str(_it.get("name") or "")
            for _g in need_gauges:
                if _g in _pid or _g in _nm:
                    cat_vendor.setdefault(_g, []).append(
                        (bool(str(_it.get("vendor_model") or "").strip()),
                         bool(str(_it.get("source_url") or "").strip())))
    buyable = [g for g in need_gauges
               if any(v and u for v, u in cat_vendor.get(g, []))]
    A.append(("检验量具可在目录采购(有厂商+规格页)", len(buyable), len(need_gauges),
              "未采购登记的量具(%s)⇒ 检验工位需另行采购,交期不可控"
              % ("、".join(sorted(set(need_gauges) - set(buyable))) or "无")))

    # ④ 采购单价/交期/备选来源 —— 读**目录(采购真源)**;BOM 投影不携带这些字段
    #    (它们属采购实务,不必过 BOM;与 tools/package/batch_fill.py 同源 ⇒ 填模板即见效)
    cat_items = {}
    for cf in os.listdir(os.path.join(app_dir, "catalog")):
        if not (cf.startswith("parts-") or cf == "parts.json") or not cf.endswith(".json"):
            continue
        d = load(os.path.join(app_dir, "catalog", cf)) or {}
        for key in ("parts", "items"):
            for it in d.get(key) or []:
                if isinstance(it, dict) and it.get("id"):
                    cat_items[str(it["id"])] = it
        for cat in d.get("categories") or []:
            for it in (cat.get("items") or []) if isinstance(cat, dict) else []:
                if isinstance(it, dict) and it.get("id"):
                    cat_items[str(it["id"])] = it
    pkg_for_ids = {}
    _pkg = load(os.path.join(mdir, "package.json")) or {}
    for r in _pkg.get("rows", []):
        pkg_for_ids[r.get("part_id")] = r
    bought_ids = [pid for pid, it in cat_items.items()
                  if str(it.get("make_or_buy") or "").startswith("外购")]
    with_cost = sum(1 for pid in bought_ids if cat_items[pid].get("unit_price_cny") is not None)
    with_lead = sum(1 for pid in bought_ids if cat_items[pid].get("lead_time_days"))
    A.append(("外购件有单价", with_cost, len(bought_ids), "无单价 ⇒ 无法报价/比价"))
    A.append(("外购件有交期", with_lead, len(bought_ids), "无交期 ⇒ 无法排产(采购期通常是关键路径)"))

    # ⑤ 打印件耗材与工时估算
    #    ★ 只算**真打印件**(工艺=FDM):激光切割/型材下料的件也带 STL(展开/面片)⇒
    #      给它们算打印时间没有意义(实测曾把型材架算成 338 h 打印)⇒ 单列,不混进分母。
    pkg = load(os.path.join(mdir, "package.json")) or {}
    printed = [r for r in pkg.get("rows", []) if r.get("print_advice") and r.get("stl")]
    fdm = []
    non_print = []
    for r in printed:
        proc = str(r.get("process") or "")
        if ("fdm" in proc.lower()) and ("非打印" not in proc):
            fdm.append(r)
        else:
            non_print.append(r)
    with_mat = sum(1 for r in fdm if (r.get("print_advice") or {}).get("material_profile"))
    with_time = sum(1 for r in fdm if (r.get("print_advice") or {}).get("print_time_h"))
    A.append(("打印件有材料档", with_mat, len(fdm), "无材料档 ⇒ 耗材成本不可估"))
    A.append(("打印件有工时估算", with_time, len(fdm),
              "无工时估算 ⇒ 制造周期不可估(估算由 tools/package/estimate_print_time.py 按几何算)"))
    if non_print:
        A.append(("非打印工艺件(单列·不计入打印工时)", len(non_print), len(non_print),
                  "工艺=激光切割/型材下料 ⇒ 下料工时另计"))

    # ⑦ ★ 变体归属:制造包对应**哪个变体**、该变体用哪些件(采购清单能否裁剪)
    #    ★ 真源 = apps/<app>/catalog/selected_variant.json(工具 tools/package/select_variant.py 记录)
    sel = load(os.path.join(app_dir, "catalog", "selected_variant.json")) or {}
    usage = load(os.path.join(app_dir, "catalog", "variant_usage.json")) or {}
    sel_name = sel.get("selected")
    pkg_rows_all = (load(os.path.join(mdir, "package.json")) or {}).get("rows", [])
    in_pkg = {r.get("part_id") for r in pkg_rows_all}
    if not sel_name:
        A.append(("**所选变体**已记录", 0, 1,
                  "未记录 ⇒ 采购清单无法按变体裁剪(可能多报;J/K 两套传动件会同时在包里)"))
    else:
        got = (usage.get("variants") or {}).get(sel_name) or {}
        owned = set(got.get("part_ids") or [])
        A.append(("**所选变体**已记录", 1, 1, f"所选 = {sel_name}"))
        # ★ 分母用**该变体真正要确认的件**(共享件只确认一次 + 本变体专属)⇒ 不拿全目录当分母
        sug = (got.get("ownership_suggestion") or {})
        todo = set(sug.get("to_confirm") or [])
        if todo:
            A.append(("变体→件归属已登记", len(owned & todo), len(todo),
                      "本变体待确认 %d 件(共享件只确认一次 + 本变体专属 %d 件)· 另有 %d 件属别的变体"
                      % (len(todo), len(sug.get("involved") or []),
                         len(sug.get("excluded_other_variants") or []))))
        else:
            A.append(("变体→件归属已登记", len(owned & in_pkg), max(len(in_pkg), 1),
                      f"未归属 {len(in_pkg - owned)} 件 ⇒ 目录存量,采购前须确认"))

    # ⑥ 外购件备选来源（单一来源风险）
    with_alt = sum(1 for pid in bought_ids if cat_items[pid].get("alt_source"))
    A.append(("外购件有备选来源", with_alt, len(bought_ids),
              "无备选 ⇒ 断供风险无处落(采购最常见的风险)"))
    return A


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--md")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 下单前审计(能真的下单给外部厂)==")
    md = ["# 下单前审计（2026-12-01）", "",
          "> 与「订单就绪度」互补：就绪度问**每一件能不能造**；本审计问**这套包能不能真的下单**。", ""]
    worst = 0
    for app in apps:
        A = audit(app)
        print(f"  [{app}]")
        md += [f"## {app}", "", "| 检查项 | 通过 | 总数 | 缺口 |", "|---|---|---|---|"]
        for name, ok, tot, note in A:
            flag = "✓" if tot == 0 or ok == tot else ("—" if ok == 0 else "◐")
            print(f"        {flag} {name}: {ok}/{tot} — {note[:52]}")
            md.append(f"| {name} | {ok} | {tot} | {note} |")
            if tot and ok < tot:
                worst += 1
        md.append("")
    print(f"\n共 {worst} 项未满(逐台逐项见下)")
    if args.md:
        open(args.md, "w", encoding="utf-8").write("\n".join(md))
        print(f"清单:{args.md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
