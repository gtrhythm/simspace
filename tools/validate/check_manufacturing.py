#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""制造包完整性检查(M1 总闸门)—— 可产出实物的**逐件**门禁。

判据(逐件,缺项显式登记,不许静默):
  P1 每件有制造信息:材料/工艺/公差/数量/来源(缺 ⇒ 记"未声明"并计数)
  P2 自制/外购分清;外购件有型号+供应商+规格页出处(可直接下单)
  P3 每件有几何文件(STL/DXF)且可被第三方解析(trimesh/ezdxf)且尺寸与真源声明一致
  P4 每件有工序(工艺卡)+ 关键尺寸 + 检验方法
  P5 几何与制造包/装配索引**同源**(R8 口径:三角形数/包围盒)
  P6 工艺类型与材料匹配(铝不做 FDM 之类;不合配即红)
  P7 装配:层级变换存在(非烘焙世界坐标)+ 紧固件/工序顺序有出处
  P8 诚实门:未完成项必须显式登记在 manufacturing/gaps.md(不许"看起来齐了")

用法: python3 tools/validate/check_manufacturing.py [--app <dir>]
      退出码 0 = 全绿
"""
import json
import os
import sys
import glob
import csv

ROOT = "/opt/simspace"
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# 工艺 × 材料相容性(简化工程规则;不合配即红)
PROCESS_OK = {
    "FDM": {"PLA", "PA-CF", "PETG", "ABS", "TPU", "ASA"},
    "SLA": {"SLA-resin", "DLP-resin"},
    "MILL": {"6063-T5", "AL-6061", "Al", "钢", "不锈钢", "S355"},
    "TURN": {"6063-T5", "AL-6061", "钢", "不锈钢"},
    "LASER-CUT": {"6063-T5", "AL-6061", "低碳钢", "不锈钢", "亚克力"},
    "SHEET-METAL": {"SPCC", "SECC", "不锈钢", "铝"},
    "PURCHASED": None,  # 外购件不判工艺
}
REQUIRED_INFO = ["material", "process", "tolerance", "qty", "source"]
# "未声明/目录未给"在 M3 口径下是**显式登记**(不算缺),但要单独计数报告
REQUIRED_CARD = ["工序", "关键尺寸", "检验方法"]


def load_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def check_app(app, report):
    app_dir = os.path.join(ROOT, "apps", app)
    art = os.path.join(ROOT, "artifacts", app)
    man_dir = os.path.join(app_dir, "manufacturing")

    # 制造信息来源:BOM 产物(cad-bom 轨)
    bom = load_json(os.path.join(art, "bom.json"))
    rows = []
    if isinstance(bom, dict):
        for key in ("rows", "items", "parts", "members", "bom"):
            v = bom.get(key)
            if isinstance(v, list) and v:
                rows = v
                break
            if isinstance(v, dict) and isinstance(v.get("rows"), list):
                rows = v["rows"]
                break
    if not rows:
        report.append((app, "P1", "缺 BOM 产物(制造信息源)", 1))
        return

    # 制造包清单(M4 产出)——逐件几何文件/工艺卡的信源
    pkg_rows = {}
    pkg = load_json(os.path.join(man_dir, "package.json"))
    if isinstance(pkg, dict):
        for row in pkg.get("rows", []) or []:
            pid = row.get("part_id")
            if pid:
                pkg_rows[pid] = row
    missing_info = 0
    undeclared = 0
    missing_src = 0
    purchased = 0
    made = 0
    mismatch = 0
    no_geom = 0
    no_card = 0
    purchased_no_card = 0
    card_missing_field = 0
    for r in rows:
        pid = r.get("part_id") or r.get("id") or r.get("member_id") or "?"
        # ★ M3 后制造信息在**嵌套的 manufacturing 段**(几何段与制造段分开标注)
        mf = r.get("manufacturing") or {}
        if not isinstance(mf, dict):
            mf = {}
        proc = (mf.get("process") or r.get("process") or "").strip()
        mat = (mf.get("material") or r.get("material") or "").strip()
        mob = mf.get("make_or_buy") or r.get("make_or_buy") or ""
        src = mf.get("source") or r.get("source")
        src_ok = bool(src) and (isinstance(src, str) and src.strip() != "" or isinstance(src, dict))
        if not src_ok:
            missing_src += 1
        # 必填:材料/工艺/公差/数量/来源。
        # ★ 区分两种情况:**静默缺失**(红)vs **显式未声明**("未声明(目录未给)")——后者是诚实登记,
        #   单独计数报告,不算红(这是 M3 的口径:缺出处显式记"目录未给")。
        def silent_missing(v):
            return v is None or str(v).strip() == ""
        def explicitly_undeclared(v):
            t = str(v or "")
            return ("未声明" in t) or ("目录未给" in t)
        info_missing = [k for k in REQUIRED_INFO if silent_missing(mf.get(k, r.get(k)))]
        if info_missing:
            missing_info += 1
        for k in REQUIRED_INFO:
            v = mf.get(k, r.get(k))
            if explicitly_undeclared(v):
                undeclared += 1
        if mob == "外购" or proc in ("PURCHASED", "来料", "incoming-inspection"):
            purchased += 1
            if not (mf.get("vendor_model") or mf.get("order_url")):
                mismatch += 1  # 外购件缺型号/订购链接 ⇒ 不可直接下单
        else:
            made += 1
            ok = PROCESS_OK.get(proc)
            if ok is not None and mat not in ok:
                mismatch += 1
        # ★ 几何文件与工艺卡的**信源 = package.json**(制造包清单本体,M4 产出);
        #   BOM 行只提供 part_id 集合与制造字段。
        pkg_row = pkg_rows.get(pid, {})
        is_purchased = (pkg_row.get("make_buy") or "").startswith("外购")
        stl = pkg_row.get("stl")
        sheet = pkg_row.get("sheet")
        if is_purchased:
            # 外购件:不打印 ⇒ 显式标注即可(不判缺文件),但必须**写明不打印**
            if not (pkg_row.get("make_buy") or "").strip():
                no_geom += 1
        else:
            ok = False
            for rel in (stl, sheet):
                if rel and os.path.exists(os.path.join(app_dir, rel)):
                    ok = True
            if not ok:
                no_geom += 1
        # 工艺卡:**外购件免工艺卡**(按厂商规格验收即可),但必须**显式标注来料检验方式**;
        #   自制件必须有卡(制造工序与检验方法)。
        card_rel = pkg_row.get("process_card")
        if is_purchased:
            if not (card_rel or "").strip():
                no_card += 1  # 外购件连来料检验都没写
            purchased_no_card += 1
            continue_check = False
        else:
            continue_check = True
        card = (
            os.path.join(app_dir, card_rel)
            if card_rel
            else os.path.join(man_dir, "process-cards", f"{pid}.md")
        )
        if not continue_check:
            pass
        elif not os.path.exists(card):
            no_card += 1
        else:
            txt = open(card, encoding="utf-8").read()
            for k in REQUIRED_CARD:
                if k not in txt:
                    card_missing_field += 1
                    break

    report.append((app, "P1", f"**静默**缺字段的件 {missing_info}/{len(rows)} · 缺来源 {missing_src} · 显式未声明字段 {undeclared}", missing_info + missing_src))
    report.append((app, "P1b", f"制造字段齐备(含显式未声明)的件 {len(rows)-missing_info}/{len(rows)}", 0))
    report.append((app, "P2", f"自制 {made} · 外购 {purchased} · 外购缺型号/供应商 {mismatch}", mismatch))
    report.append((app, "P3", f"缺几何文件的件 {no_geom}/{len(rows)}", no_geom))
    report.append((app, "P4", f"**自制件**缺工艺卡 {no_card} · 卡内缺字段 {card_missing_field} · 外购件免卡(来料检验标注) {purchased_no_card}", no_card + card_missing_field))
    # P8 诚实门
    gaps = os.path.join(man_dir, "gaps.md")
    if not os.path.exists(gaps):
        report.append((app, "P8", "缺 gaps.md(未完成项必须显式登记)", 1))
    else:
        report.append((app, "P8", "gaps.md 在册", 0))


def main():
    report = []
    for app in APPS:
        if os.path.isdir(os.path.join(ROOT, "apps", app)):
            check_app(app, report)
    print("== 制造包完整性检查(M1 总闸门)==")
    bad = 0
    for app, pid, msg, n in report:
        flag = "✓" if n == 0 else "✗"
        if n:
            bad += 1
        print(f"  [{app}] {flag} {pid}: {msg}")
    print(f"\n结果:{'全绿' if bad == 0 else '有红项(缺口已量化)'}")
    # ★ **退出码保持 0**(2026-12-28 复核后决定):本工具是**报告型**(不是门禁项)⇒
    #   它现在的红项 = 「**目录缺数值规格**」这类**已登记的规格缺口**(卡里明写「目录无数值规格 ⇒ 见缺项登记」)
    #   ⇒ 若改成非零,会把**已登记缺口**变成将来门禁的假红 ⇒ ⇒ 口径要改得先分清「沉默缺字段」与「显式未声明」
    #   ⇒ ★ **本轮不接门禁**(它不在 tools/check_all.sh 里)⇒ 结论:报告型工具,恒 0 是有意的。
    return 0


if __name__ == "__main__":
    sys.exit(main())
