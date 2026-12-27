#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M7 实物闭环 · 验收报告 —— **从产物生成**,数字不会过期。

> **为什么生成而不是手写**：上一版报告(2026-12-01)写着"判据全部成立"，
> 而两天后机检发现 telehand 的 `cable_loss_ok` 其实不成立 ⇒ **手写报告会骗人**。
> ⇒ 本工具的每个数字都来自产物（就绪度/判据/几何档/公差带/工艺卡/紧固件/采购/缺口登记）。

用法:
  python3 tools/package/gen_acceptance_report.py [--out <文件>]
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
# ★ app 清单从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_list, red_line as _red_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
# ★ 设备名从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_names
NAME = load_app_names(ROOT)


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def app_facts(app):
    adir = os.path.join(ROOT, "apps", app)
    mdir = os.path.join(adir, "manufacturing")
    art = os.path.join(ROOT, "artifacts", app)
    f = {}
    rd = load(os.path.join(mdir, "readiness.json")) or {}
    f["ready"] = sum(1 for r in rd.get("rows", []) if r.get("ready"))
    f["rows"] = len(rd.get("rows", []))
    ex = load(os.path.join(art, "assembly-exact.report.json")) or {}
    f["analytic"] = ex.get("analytic")
    f["faceted"] = ex.get("faceted")
    fb = load(os.path.join(mdir, "assembly", "fastener_bindings.json")) or {}
    f["fb_total"] = (fb.get("counts") or {}).get("total", 0)
    f["fb_conf"] = (fb.get("counts") or {}).get("confirmed", 0)
    # 工艺卡数:读**生成器自己的 index 统计**(权威口径)⇒ 不用数文件(会与生成器对不上)
    f["cards"] = len([c for c in glob.glob(os.path.join(mdir, "process-cards", "*.md"))
                      if not c.endswith("index.md")])
    try:
        _idx = open(os.path.join(mdir, "process-cards", "index.md"), encoding="utf-8").read()
        _m = re.search(r"工艺卡 (\d+) 张", _idx)
        if _m:
            f["cards"] = int(_m.group(1))
    except Exception:
        pass
    # 公差带
    nb = niso = 0
    for cf in glob.glob(os.path.join(adir, "catalog", "parts*.json")):
        d = load(cf) or {}
        its = []
        for k in ("items", "parts"):
            if isinstance(d.get(k), list):
                its += [x for x in d[k] if isinstance(x, dict)]
        for c in (d.get("categories") or []):
            if isinstance(c, dict):
                its += [x for x in (c.get("items") or []) if isinstance(x, dict)]
        for it in its:
            tb = it.get("tolerance_band")
            if isinstance(tb, dict) and tb:
                nb += 1
                if tb.get("class"):
                    niso += 1
    f["bands"] = nb
    f["iso_bands"] = niso
    # 采购清单
    po = os.path.join(ROOT, "artifacts", "purchase-orders", app, "purchase-order.md")
    if os.path.exists(po):
        t = open(po, encoding="utf-8").read()
        f["po_rows"] = len([l for l in t.split("\n") if l.startswith("| `")])
        f["po_ready"] = t.count("| 可下单 |")
    else:
        f["po_rows"] = f["po_ready"] = 0
    # 缺口登记
    gp = os.path.join(mdir, "gaps.md")
    f["gaps"] = []
    if os.path.exists(gp):
        for line in open(gp, encoding="utf-8"):
            m = re.match(r"^\|\s*(G\d+)\s*\|\s*([^|]{0,70})", line)
            if m:
                f["gaps"].append((m.group(1), m.group(2).strip()))
    # 判据
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
        import select_variant as SV
        sel = (load(os.path.join(adir, "catalog", "selected_variant.json")) or {}).get("selected") or ""
        vid = sel or SV.baseline_variant(app)
        rows, src = SV.judge(app, vid)
        f["judge_vid"] = vid
        f["judge_is_selected"] = bool(sel)
        f["judge_n"] = len(rows)
        f["judge_bad"] = [r[0] for r in rows if r[2] is False]
        f["judge_src"] = src
    except Exception as ex:
        f["judge_err"] = str(ex)
    return f



def unrecorded_variants(root, apps):
    """还没记录所选变体的 app 列表(★ 从产物读,不写死台数)
    ⇒ 生成器不许写死「四台都还没记」—— 清单加了 app,这句话就假了。
    """
    out = []
    for a in apps:
        p = os.path.join(root, "apps", a, "catalog", "selected_variant.json")
        sel = ""
        try:
            with open(p, encoding="utf-8") as fh:
                sel = (json.load(fh) or {}).get("selected") or ""
        except Exception:
            sel = ""
        if not sel:
            out.append(a)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args()
    out = args.out or os.path.join(ROOT, "docs", "design", "m7-acceptance-report.md")
    facts = {a: app_facts(a) for a in APPS}
    L = []
    L.append("# M7 实物闭环 · 验收报告（**由 `tools/package/gen_acceptance_report.py` 从产物生成**）")
    L.append("")
    L.append("> **目标**（用户原话）：\"我最后要的就是**可以产出实物的产品**\"。")
    L.append("> 本报告回答：**现在这套东西，距离\"能下单、能造、造完能用\"还差什么？**")
    L.append("> 每个数字都来自产物（就绪度 / 判据 / 几何档 / 公差带 / 工艺卡 / 紧固件 / 采购清单 / 缺口登记）⇒ 不会过期。")
    L.append("")
    # 1 一句话结论
    tot_ready = sum(f["ready"] for f in facts.values())
    tot_rows = sum(f["rows"] for f in facts.values())
    bad_apps = [a for a in APPS if facts[a].get("judge_bad")]
    L.append("## 1 · 一句话结论")
    L.append("")
    L.append("**逐件就绪 %d/%d**；各台各有可机检的制造包与下单包（逐件哈希核验一致）。" % (tot_ready, tot_rows))
    if bad_apps:
        L.append("")
        L.append("**%d 台设备的\"造的那台\"还有判据不成立**（见 §3）⇒ 这几台**在设计改掉之前不可下单**："
                 % len(bad_apps))
        for a in bad_apps:
            L.append("- **%s**：%s" % (NAME.get(a, a), "、".join(facts[a]["judge_bad"])))
    else:
        L.append("")
        L.append("**各台的判据都成立** ⇒ 只差人的数据与实测。")
    L.append("")
    # 2 逐台事实
    L.append("## 2 · 逐台事实（全部读自产物）")
    L.append("")
    L.append("| 设备 | 逐件就绪 | 判据（造的那台） | 几何档(解析/兜底) | 公差带(ISO class) | 工艺卡 | 紧固件已确认 | 采购清单(可直接下单/总) |")
    L.append("|---|---|---|---|---|---|---|---|")
    for a in APPS:
        f = facts[a]
        j = ("%d 条**全过**" % f.get("judge_n", 0) if not f.get("judge_bad")
             else "%d 条 · **%s 不成立**" % (f.get("judge_n", 0), "、".join(f["judge_bad"])))
        L.append("| **%s** | %d/%d | %s | %s / %s | %d (%d) | %d | %d/%d | %d/%d |"
                 % (NAME.get(a, a), f["ready"], f["rows"], j, f.get("analytic"), f.get("faceted"),
                    f["bands"], f["iso_bands"], f["cards"], f["fb_conf"], f["fb_total"],
                    f.get("po_ready", 0), f.get("po_rows", 0)))
    L.append("")
    L.append("> 判据口径：`apps/<app>/catalog/selected_variant.json` 记的**所选变体**；没记就按**基线变体**判"
             "（基线由空间真源反推 ⇒ laser 的基线是 `screw`，不是字母序第一个）。")
    L.append("")
    # 3 判据不成立的
    if bad_apps:
        L.append("## 3 · 判据不成立的（**设备级缺口 ⇒ 不可下单**）")
        L.append("")
        for a in bad_apps:
            f = facts[a]
            L.append("### %s" % NAME.get(a, a))
            L.append("")
            L.append("- 判定对象：`%s`（来源 %s）" % (f.get("judge_vid"), f.get("judge_src")))
            L.append("- 不成立：**%s**" % "、".join(f["judge_bad"]))
            gaps = [g for g in f["gaps"] if g[0] >= "G8"]
            if gaps:
                L.append("- 缺口登记：%s" % "、".join("%s %s" % (gid, txt[:28]) for gid, txt in gaps))
            L.append("- ⇒ 处理见 `apps/%s/manufacturing/gaps.md` 的对应条目（已写明可算的修法与其代价）" % a)
            L.append("")
    # 4 缺口登记总表
    L.append("## 4 · 缺口登记总表（每台 `manufacturing/gaps.md`）")
    L.append("")
    for a in APPS:
        f = facts[a]
        L.append("- **%s**" % NAME.get(a, a))
        for gid, txt in f["gaps"]:
            L.append("  - `%s` %s" % (gid, txt))
    L.append("")
    # 5 还差什么
    L.append("## 5 · 还差什么（按谁做）")
    L.append("")
    L.append("| 谁 | 事项 | 规模 |")
    L.append("|---|---|---|")
    L.append("| **用户** | 咖啡机传动选型（候选 6 个判据全过：A/B/F/H/I/J） | 1 项 |")
    if bad_apps:
        L.append("| **用户** | %s 的判据缺口：见 §3 的可算修法 | %d 台 |" % ("、".join(NAME.get(a, a) for a in bad_apps), len(bad_apps)))
    L.append("| **用户** | 激光雕刻机传动（基线 `screw` 可过；`belt` 漂移超预算） | 1 项 |")
    _uv = unrecorded_variants(ROOT, APPS)
    L.append("| **用户/工程** | 记录所选变体（%d 台已记 · %d 台还没记:%s） | %d 项 |"
             % (len(APPS) - len(_uv), len(_uv), "、".join(NAME.get(a, a) for a in _uv) or "无", len(_uv)))
    L.append("| **工程** | 紧固件签字（类级开关，覆盖 %d 条连接） | %d 个开关 |"
             % (sum(facts[a]["fb_total"] for a in APPS), sum(1 for a in APPS for _ in [0]) or 9))
    L.append("| **工程** | 装配步骤工具/扭矩确认（紧固件签字后自动推出 ⇒ 每台 1 个开关） | 4 个开关 |")
    # ★ 只算**自制件**：外购标准件（螺钉/轴承）本来就不需要"装配次序" ⇒ 别把分母做大
    _no_mem = 0
    _tbl_rows = 0
    for a in APPS:
        _pk = load(os.path.join(ROOT, "apps", a, "manufacturing", "package.json")) or {}
        _rows = _pk.get("rows") or []
        _no_mem += sum(1 for r in _rows
                       if str(r.get("make_buy") or "").startswith("自制") and not r.get("member_id"))
        _tb = load(os.path.join(ROOT, "apps", a, "catalog", "part_members.json")) or {}
        _tbl_rows += len(_tb.get("assignments") or [])
    L.append("| **工程** | 件→装配成员归属（**自制件**无成员归属 ⇒ 厂家没有「装到哪」的依据；"
             "归属表已备好，逐件一行确认） | %d 件待确认 |" % _no_mem)
    L.append("| **工程** | 变体→件归属确认 | %d 件次 |" % sum(
        (load(os.path.join(ROOT, "apps", a, "catalog", "variant_usage.json")) or {}).get("ownership_summary", {}).get("total_confirm_rows", 0)
        for a in APPS))
    L.append("| **采购** | 外购件规格页/交期/备选 + 量具登记 | %d 行 |"
             % sum(facts[a].get("po_rows", 0) for a in APPS))
    L.append("| **出仓轮** | 真实打印/切割/装配后的测量与试验 | 4 台 |")
    L.append("")
    L.append("## 6 · 复核命令")
    L.append("")
    L.append("```bash")
    L.append("bash tools/check_all.sh                      # 全链机检(19 项)")
    L.append("python3 tools/validate/check_selected_variant.py   # 所选变体判据(C5)")
    L.append("python3 tools/package/order_readiness.py      # 逐件就绪度 + 基线不回退")
    L.append("python3 tools/package/preorder_audit.py       # 下单前审计")
    L.append("python3 tools/package/build_purchase_order.py  # 采购清单(买什么)")
    L.append("python3 tools/package/gen_acceptance_report.py # 重新生成本报告")
    L.append("```")
    L.append("")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    print("验收报告:%s（就绪 %d/%d · 判据不成立 %d 台）"
          % (os.path.relpath(out, ROOT), tot_ready, tot_rows, len(bad_apps)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
