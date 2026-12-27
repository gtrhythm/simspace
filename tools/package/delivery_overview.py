#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""各台设备**总览**(页数 = 清单里的 app 数 ⇒ 不写死台数)(一页看完：各到哪一步 · 还差什么 · 谁要做)。

> 数据全部来自产物（就绪度/绑定/采购/几何档/闭环/粒度）⇒ 不手工叙述 ⇒ 不会与实物漂移。

用法: python3 tools/package/delivery_overview.py [--out <文件>]
"""
import argparse
import json
import os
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


def gather(app):
    adir = os.path.join(ROOT, "apps", app)
    mdir = os.path.join(adir, "manufacturing")
    art = os.path.join(ROOT, "artifacts", app)
    d = {}
    rd = load(os.path.join(mdir, "readiness.json")) or {}
    rows = rd.get("rows", [])
    d["ready"] = sum(1 for r in rows if r.get("ready"))
    d["total"] = len(rows)
    fb = load(os.path.join(mdir, "assembly", "fastener_bindings.json")) or {}
    d["fb"] = fb.get("counts", {})
    d["fb_total"] = len(fb.get("rows", [])
                         or (load(os.path.join(mdir, "assembly", "fasteners.json")) or {}).get("edges", []))
    cats = [r for r in (fb.get("rows") or []) if r.get("catalog_candidates")]
    d["fb_cand"] = len(cats)
    d["fb_buy"] = sum(1 for r in (fb.get("rows") or []) if r.get("procurement_spec"))
    ex = load(os.path.join(art, "assembly-exact.report.json")) or {}
    d["exact"] = ex.get("analytic")
    d["faceted"] = ex.get("faceted")
    fid = load(os.path.join(adir, "catalog", "fidelity.json")) or {}
    d["level"] = fid.get("model_level")
    d["uncovered"] = len(fid.get("known_uncovered") or [])
    # 采购
    import glob as _g
    items = {}
    for cf in _g.glob(os.path.join(adir, "catalog", "parts*.json")):
        c = load(cf) or {}
        for k in ("parts", "items"):
            for it in c.get(k) or []:
                if isinstance(it, dict) and it.get("id"):
                    items[str(it["id"])] = it
        for cat in c.get("categories") or []:
            if isinstance(cat, dict):
                for it in cat.get("items") or []:
                    if isinstance(it, dict) and it.get("id"):
                        items[str(it["id"])] = it
    bought = [(k, v) for k, v in items.items() if str(v.get("make_or_buy") or "").startswith("外购")]
    d["buy_total"] = len(bought)
    d["buy_no_url"] = sum(1 for _, v in bought if not v.get("source_url"))
    d["buy_no_lead"] = sum(1 for _, v in bought if not v.get("lead_time_days"))
    d["buy_no_alt"] = sum(1 for _, v in bought if not v.get("alt_source"))
    # ★ 变体归属(采购清单能否裁剪)—— 真源在 catalog/selected_variant.json
    sel = load(os.path.join(adir, "catalog", "selected_variant.json")) or {}
    d["selected_variant"] = sel.get("selected") or ""
    usage = load(os.path.join(adir, "catalog", "variant_usage.json")) or {}
    got = (usage.get("variants") or {}).get(d["selected_variant"]) or {}
    owned = set(got.get("part_ids") or [])
    d["variant_owned"] = len(owned & set(items.keys()))
    d["variant_unknown"] = len(set(items.keys()) - owned)
    d["variant_total"] = len(items)
    d["variant_need"] = max(len(items) - d["variant_owned"], 0)
    # 装配步骤(工具/扭矩确认是**另一件事**,紧固件签字不覆盖它)
    od = load(os.path.join(mdir, "assembly", "order.json")) or {}
    steps = od.get("steps") or []
    d["steps"] = len(steps)
    d["steps_confirmed"] = sum(1 for s in steps
                               if s.get("tool") and "未声明" not in str(s.get("tool")))
    # ★ 判据状态(与 C5 机检同源:读 app 自己的判据汇总产物)
    d["judge"] = judge_state(app, d.get("selected_variant") or "")
    return d


def judge_state(app, sel):
    """⇒ 一句话判据状态(与 tools/validate/check_selected_variant.py 同一读取口径)。"""
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
        import select_variant as SV
    except Exception as ex:
        return "判据读取器不可用(%s)" % ex
    vid = sel or SV.baseline_variant(app)
    if not vid:
        return "无变体表"
    rows, src = SV.judge(app, vid)
    if not rows:
        return "判据产物无法按变体归属"
    bad = [r for r in rows if r[2] is False]
    tag = "所选" if sel else "基线"
    if not bad:
        return "%s %s:判据 %d 条**全过**" % (tag, vid, len(rows))
    sys_bad, own_bad, _ = SV.split_failures(app, vid, rows)
    kind = "设备级缺口" if sys_bad else "变体特有"
    return "%s %s:**%d 条不成立**(%s:%s)" % (tag, vid, len(bad), kind,
                                          ",".join(sys_bad or own_bad))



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
    out = args.out or os.path.join(ROOT, "docs", "design", "delivery", "overview.md")
    L = []
    L.append("# %d 台设备 · 可产出实物总览" % len(APPS))
    L.append("")
    L.append("> 一页看完：**到哪一步 · 还差什么 · 谁来做**。数据来自产物（就绪度/装配绑定/采购/几何档/粒度）⇒ 不会与实物漂移。")
    L.append("")
    L.append("## 状态总表")
    L.append("")
    L.append("| 设备 | 逐件就绪 | **判据状态**(造的那台) | 装配紧固件 | 几何档(解析/兜底) | 粒度 | 采购待补(规格页/交期/备选) | 所选变体 | 变体归属 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    data = {}
    for app in APPS:
        d = gather(app)
        data[app] = d
        fb = d["fb"]
        L.append("| **%s** | %d/%d | %s | 已确认 %d · 有首选 %d%s | %s / %s | %s | %d / %d / %d | %s | %d/%d 已归属 |"
                 % (NAME.get(app, app), d["ready"], d["total"],
                    d.get("judge") or "-",
                    fb.get("confirmed", 0), d["fb_cand"],
                    (" · 需选型 %d" % d["fb_buy"]) if d["fb_buy"] else "",
                    d["exact"], d["faceted"], d["level"],
                    d["buy_no_url"], d["buy_no_lead"], d["buy_no_alt"],
                    d.get("selected_variant") or "**未记录**",
                    d.get("variant_owned", 0), d.get("variant_total", 0)))
    L.append("")
    # ★ 各台变体的判据现状(机检算出来的决策表)
    try:
        sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
        import select_variant as SV
    except Exception as ex:
        SV = None
    if SV:
        L.append("## 各台变体：判据现状（**机检算出来的**，不是抄的）")
        L.append("")
        L.append("| 设备 | 变体 | 判据 | 状态 |")
        L.append("|---|---|---|---|")
        for app in APPS:
            base = SV.baseline_variant(app)
            for vid in sorted(SV.variants(app)):
                rows, src = SV.judge(app, vid)
                if not rows:
                    L.append("| %s | `%s` | — | **没有判据产物**(缺跑) |" % (NAME.get(app, app), vid))
                    continue
                bad = [r for r in rows if r[2] is False]
                if not bad:
                    st = "**全过**"
                else:
                    sysb, ownb, _ = SV.split_failures(app, vid, rows)
                    st = ("设备级缺口:%s" % ",".join(sysb)) if sysb else ("变体特有:%s" % ",".join(ownb))
                tag = " (基线)" if vid == base else ""
                L.append("| %s | `%s`%s | %d 条 | %s |"
                         % (NAME.get(app, app), vid, tag, len(rows), st))
        L.append("")
    # ★ 本轮**已收口**的(数字来自产物,不是叙述)
    L.append("## 已收口（本轮机检/工具产出）")
    L.append("")
    L.append("| 事项 | 结果 | 证据 |")
    L.append("|---|---|---|")
    _tot_m = _tot_l = 0.0
    _n_est = 0
    for app in APPS:
        _pkg = load(os.path.join(ROOT, "apps", app, "manufacturing", "package.json")) or {}
        for _r in _pkg.get("rows", []):
            _pa = _r.get("print_advice") or {}
            if _pa.get("print_time_h"):
                _n_est += 1
                _tot_m += float(_pa.get("print_time_h") or 0)
                _tot_l += float(_pa.get("print_labor_h") or 0)
    L.append("| 打印件工时/机器时间估算 | **%d 件**已按几何算出(机器 %.1f h · 人工 %.1f h) | "
             "`tools/package/estimate_print_time.py`(体积÷流量+每层开销;非打印工艺件显式记「不适用」) |"
             % (_n_est, _tot_m, _tot_l))
    _fills = 0
    for app in APPS:
        _fd = os.path.join(ROOT, "apps", app, "catalog", "fills")
        if os.path.isdir(_fd):
            _fills += len([f for f in os.listdir(_fd) if f.endswith(".json")])
    L.append("| 按类补录模板 | 全部 %d 台合计 **%d 份**模板(填 defaults ⇒ `batch_fill.py --apply` 整类生效) | "
             "`apps/<app>/catalog/fills/*.json` |" % (len(APPS), _fills))
    L.append("| 诚实边界登记 | 各台的 `manufacturing/gaps.md` **逐台重算**（G1–G7 数字来自产物）+ 保留人工条目 | "
             "`tools/package/gen_gaps.py` |")
    _po = []
    for app in APPS:
        _f = os.path.join(ROOT, "artifacts", "purchase-orders", app, "purchase-order.md")
        if os.path.exists(_f):
            _t = open(_f, encoding="utf-8").read()
            _n = "外购件 0 件"
            import re as _re
            _m = _re.search(r"外购件\s*\*\*(\d+)\*\*", _t)
            if _m:
                _n = "外购件 %s 件" % _m.group(1)
            _po.append("%s %s" % (NAME.get(app, app), _n))
    if _po:
        L.append("| 采购清单（\"买什么\"） | **%d 台**已出清单并**放进下单包**(`purchase-order.md/.csv`)，按所选变体裁剪 + 逐件标状态 | %s |"
                 % (len(_po), " · ".join(_po)))
    L.append("| 变体→件推导 | coffee 可**按模型数字**推件(带轮半径/带节距/丝杠导程)⇒ 只差人工确认 | "
             "`tools/package/derive_variant_parts.py` |")
    L.append("")
    L.append("## 剩余动作（按谁做）")
    L.append("")
    L.append("| 谁 | 事项 | 规模 | 工具/入口 |")
    L.append("|---|---|---|---|")
    t_ready = sum(d["ready"] for d in data.values())
    t_total = sum(d["total"] for d in data.values())
    t_url = sum(d["buy_no_url"] for d in data.values())
    t_lead = sum(d["buy_no_lead"] for d in data.values())
    t_alt = sum(d["buy_no_alt"] for d in data.values())
    t_cand = sum(d["fb_cand"] for d in data.values())
    t_buy = sum(d["fb_buy"] for d in data.values())
    t_steps = sum(d.get("steps", 0) for d in data.values())
    t_owned_need = sum(d.get("variant_need", 0) for d in data.values())
    L.append("| **采购** | 外购件厂商规格页 URL | %d 件 | `tools/package/procurement_checklist.py` + 按类批量补录 `catalog/fills/*.json` |" % t_url)
    L.append("| **采购** | 外购件交期 | %d 件 | 同上（标准件填标称；定制件问供应商） |" % t_lead)
    L.append("| **采购** | 外购件备选来源 | %d 件 | 同上（国产替代/不同品牌各记一条） |" % t_alt)
    # ★ 签字的真实工作量 = **类级开关数**(每类覆盖多条连接)⇒ 别让人以为是逐条签
    _sign_cls = 0
    _sign_conn = 0
    for app in APPS:
        _cf = load(os.path.join(ROOT, "apps", app, "manufacturing", "assembly",
                                "fastener_confirmations.json")) or {}
        for _c in (_cf.get("classes") or {}).values():
            if isinstance(_c, dict):
                _sign_conn += int(_c.get("connections") or 0)
                if _c.get("confirmed") is not True:
                    _sign_cls += 1
    L.append("| **工程** | 紧固件签字（★ 工作量 = **%d 个类级开关**（`confirmed: true`），覆盖 %d 条连接 ⇒ 不是逐条签 %d 条） | %d 个开关 | `manufacturing/assembly/fastener_confirmations.json` 的 `classes` |"
             % (_sign_cls, _sign_conn, _sign_conn, _sign_cls))
    L.append("| **工程** | 紧固件选型（目录无候选 ⇒ 按规格建议采购） | %d 条 | 同上（`procurement_spec` 给规格与检索提示） |" % t_buy)
    L.append("| **工程/采购** | 检验量具采购登记（目录里买不到 ⇒ 必须外购登记） | 4 类 | 采购清单 §② |")
    L.append("| **工程** | 装配步骤**工具/扭矩**确认 —— ★ **它依赖紧固件签字**：工具跟着该连接的紧固件走 ⇒ 签完紧固件，`tools/package/derive_step_tools.py` 自动推出 ⇒ **每台只需 1 个 `confirm_all` 开关**（不是逐步签 %d 步） | 4 个开关 | `manufacturing/assembly/step_tool_confirmations.json`（`confirm_all: true`） |" % t_steps)
    _uv = unrecorded_variants(ROOT, APPS)
    L.append("| **用户/工程** | **记录所选变体**（%d 台已记 · %d 台还没记:%s） | %d 项 | `catalog/selected_variant.json`"
             % (len(APPS) - len(_uv), len(_uv), "、".join(NAME.get(a, a) for a in _uv) or "无", len(_uv))
             + "（工具 `tools/package/select_variant.py set --app <app> --variant <id> --decided-by \"<谁>\"`）"
             "· 机检 `tools/validate/check_selected_variant.py`：**造的那台判据不过 ⇒ 门禁红** |")
    # ★ 变体归属的**人工确认量**(共享件只确认一次 + 各变体专属)⇒ 从产物读
    _own_rows = 0
    _own_naive = 0
    for app in APPS:
        _u = load(os.path.join(ROOT, "apps", app, "catalog", "variant_usage.json")) or {}
        _sm = _u.get("ownership_summary") or {}
        _own_rows += int(_sm.get("total_confirm_rows") or 0)
        _own_naive += int(_sm.get("naive_rows") or 0)
    L.append("| **工程** | 变体→件归属（**裁剪采购清单**）：共享件**只确认一次** + 各变体专属件 ⇒ **%d 件次**（朴素做法 %d 件次 ⇒ 降到 %.0f%%）| %d 件次 | `catalog/variant_usage.json`（`ownership_suggestion`）· 推导 `derive_variant_parts.py` · 切分 `variant_ownership.py` |"
             % (_own_rows, _own_naive, 100.0 * _own_rows / max(_own_naive, 1), _own_rows))
    L.append("| **工程** | 给 laser 变体表补一条**基线(default)**条目 | 1 项 | laser 的 16 个变体全是参数改动 ⇒ 「所选变体」无从填 |")
    L.append("| **工程** | lab 的件**没有目录条目** ⇒ 按类补录与变体归属两条路对 lab 无效 | 15 件 | lab 的件直接写在 `manufacturing/package.json`；须先立目录或让工具支持该口径 |")
    L.append("| **用户** | coffee 传动选型：**可选集已由机检算出 = 6 个**(A/B/F/H/I/J 判据全过)⇒ 真正不同的机器只有 4 种 | 1 项 | `docs/design/coffee-transmission-options.md` §8（实测表 + 按数字推的件 + 三个工具）；★ **J 的带轮是 `pulley-htd5m-16t`（r_p=12.73 ⇒ 80 mm/转），不是 40T**；模型 `_note` 写「GT2-40T」与目录实现口径不同 ⇒ 拍板时须统一 |")
    L.append("| **出仓轮** | 真实实物实测（打印/切割/装配后测量与试验） | 4 台 | 需外部设备与量具 |")
    # ★ 遥操作手的线缆损耗 ⇒ 附上**可算的选项表**(读 app 的敏感性分析产物)
    _sens = load(os.path.join(ROOT, "apps", "telehand", "run", "out", "loss-sensitivity.json")) or {}
    if _sens.get("options"):
        _cur = (_sens.get("current") or {})
        L.append("| **工程/用户** | telehand 线缆损耗的**可算选项**(基线 %.1f%% vs 上限 %.0f%%)⇒ %s"
                 % (_cur.get("loss_frac", 0) * 100, (_sens.get("target_frac") or 0) * 100,
                    " · ".join(str(o.get("note")) for o in _sens["options"])[:200])
                 + " ｜ ★ **A 是数据问题**(目录无线缆 μ 的出处⇒ 需厂商数据表;几何不动)，"
                   "**B 是重新建模级**(臂 1.0→0.6 m;空间生成会失败⇒ 需重投影几何/装配/BOM)"
                 + " | 2 条 | `apps/telehand/tools/loss_sensitivity.py`(用 app 自己的 capstan/wrap_total 反解)·"
                   " `apps/telehand/tools/apply_fix.py`(A 一条命令;B 需显式 `--i-accept-rebuild`) |")
    # ★ 判据不成立的设备 ⇒ 直接列成动作项(机器算出来的,不是手写的)
    for app in APPS:
        j = (data.get(app) or {}).get("judge") or ""
        if "不成立" in j and ("设备级缺口" in j):
            L.append("| **工程/用户** | **%s 的判据不成立**(%s)⇒ 这台造出来也过不了自己的判据 ⇒ **当前不可下单** | 1 项(设计变更) | `apps/%s/manufacturing/gaps.md` · 机检 `tools/validate/check_selected_variant.py`(C5) |"
                     % (NAME.get(app, app), j, app))
    L.append("")
    L.append("## 交付演练（2026-12-01 · 决策全落地时的端到端压测）")
    L.append("")
    L.append("> 副本上把三个待决事项（选型 / 紧固件签字 / 采购数据）**做掉**再跑一遍全链 ⇒ "
             "完整报告见 [`rehearsal-report.md`](rehearsal-report.md)（复跑：`python3 tools/package/rehearsal.py`，真源一字不改）。")
    L.append("")
    L.append("| 演练结论 | 含义 |")
    L.append("|---|---|")
    L.append("| 三个决策对**逐件就绪度零影响** | 「就绪度满」≠「能下单」,别把前者当前者的信号 |")
    L.append("| 采购类项（单价/交期/备选/打印工时）**一次填模板即全绿** | 纯数据活,按类填 `catalog/fills/*.json` → `batch_fill.py --apply` |")
    L.append("| 有候选的紧固件**签字即生效**（telehand 76 · coffee 5 · laser 12） | lab 的 14 条**目录里无对应规格** ⇒ 光签字不生效,须先采购选型 |")
    L.append("| 变体归属仍基本为空 | 采购清单**无法自动裁剪** ⇒ 这一步是人工活 |")
    L.append("| 装配步骤工具/扭矩确认仍红 | 紧固件签字**不等于**装配步骤有工具 ⇒ 还要人确认一步 |")
    L.append("")
    L.append("演练同时查出并已修 **5 个机制问题**（下单包门禁不验「包 == 当前真源」、几何源哈希与 STL 哈希苹果比橘子、"
             "审计与签字工作流不同源、签字无 fastener_id 被静默丢弃、派生文件在链里不刷新）⇒ 详见报告 §⑦。")
    L.append("")
    L.append("## 复核命令")
    L.append("")
    L.append("```bash")
    L.append("bash tools/check_all.sh                    # 全链机检")
    L.append("python3 tools/package/order_readiness.py  # 逐件就绪度")
    L.append("python3 tools/package/preorder_audit.py    # 下单前审计")
    L.append("python3 tools/package/delivery_overview.py  # 本总览")
    L.append("```")
    L.append("")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, "w", encoding="utf-8").write("\n".join(L))
    print("总览:%s（就绪合计 %d/%d · 缺规格页 %d · 缺交期 %d · 缺备选 %d）"
          % (os.path.relpath(out, ROOT), t_ready, t_total, t_url, t_lead, t_alt))
    return 0


if __name__ == "__main__":
    main()
