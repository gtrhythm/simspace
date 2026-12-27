#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""订单就绪度清单 —— 逐件回答"这件能不能直接下单造出来"。

> 目标（用户原话）："我最后要的就是**可以产出实物的产品**"。
> 本清单把"就绪"拆成**可核的七项**，逐件判定，并按**缺口类型**汇总 ⇒
> 一眼看出每台设备离"可下单"还差什么、差多少。

## 就绪七项（缺一即不可下单）
 ① 几何可制造：自制件有 STL(可打印) 或 DXF(钣金展开)，且第三方可解析
 ② 材料已声明：material 非空且非"目录未给/未声明"
 ③ 工艺已声明：process 非空且非"目录未给/未声明"
 ④ 公差已结构化：tolerance_band 存在且数值合法（含 0 或按角色定侧）
 ⑤ 工艺卡存在：process_card 指向的文件存在，且含**关键尺寸**与**检验方法**
 ⑥ 出处可信：source 非空且非"目录未给"（外购件须有厂商规格页/订购链接）
 ⑦ 信任证据：trust_source 存在（该件凭什么可信）

用法: python3 tools/package/order_readiness.py [--json <报告>] [--md <输出md>]
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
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
UNDECLARED = ("目录未给", "未声明", "(未给", "未给")


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def undeclared(v):
    s = str(v or "").strip()
    if not s:
        return True
    return any(t in s for t in UNDECLARED)


def check_app(app):
    pkg_path = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
    pkg = load(pkg_path)
    if not pkg:
        return None
    app_dir = os.path.join(ROOT, "apps", app)
    rows = pkg.get("rows", [])
    # ★ 制造信息(出处/订购链接/材料)在 **BOM 的制造段** ⇒ 制造包行 join BOM 行(按 part_id)
    bom = load(os.path.join(ROOT, "artifacts", app, "bom.json")) or {}
    bom_rows = {b.get("part_id"): b for b in ((bom.get("rows") or {}).get("rows") or [])}
    out = []
    for r in rows:
        pid = r.get("part_id")
        br = bom_rows.get(pid) or {}
        mf = br.get("manufacturing") or {}
        buy = r.get("make_buy") or ""
        purchased = buy.startswith("外购")
        gaps = []
        # ① 几何（外购件按厂商规格 ⇒ 不判，但要有订购链接）
        if not purchased:
            rel = r.get("stl") or r.get("sheet")
            ok_geom = False
            if rel and os.path.exists(os.path.join(app_dir, rel)):
                path = os.path.join(app_dir, rel)
                try:
                    if rel.endswith(".stl"):
                        import trimesh
                        m = trimesh.load(path)
                        ok_geom = len(m.faces) > 0
                    elif rel.endswith(".dxf"):
                        import ezdxf
                        d = ezdxf.readfile(path)
                        ok_geom = len(d.modelspace()) > 0
                except Exception:
                    ok_geom = False
            if not ok_geom:
                gaps.append("几何不可制造/缺失")
        else:
            url = mf.get("order_url") or ""
            if not url and not (mf.get("vendor_model") or r.get("vendor_model")):
                gaps.append("外购件缺订购链接/型号")
        # ②③ 材料与工艺(优先取 BOM 制造段,回退包行)
        mat = mf.get("material") or r.get("material")
        prc = mf.get("process") or r.get("process")
        if undeclared(mat):
            gaps.append("材料未声明")
        # ★ "工艺"是**自制件**的概念(外购件按厂商规格制造)⇒ 只对自制件要求
        if not purchased and undeclared(prc):
            gaps.append("工艺未声明")
        # ④ 公差带
        tb = r.get("tolerance_band") or mf.get("tolerance_band")
        if not isinstance(tb, dict) or not isinstance(tb.get("nominal_mm"), (int, float)):
            gaps.append("公差未结构化")
        # ⑤ 工艺卡
        card_rel = r.get("process_card")
        if purchased:
            if not str(r.get("inspection") or "").strip():
                gaps.append("外购件缺来料检验方式")
        else:
            if not card_rel or not os.path.exists(os.path.join(app_dir, card_rel)):
                gaps.append("工艺卡缺失")
            else:
                txt = open(os.path.join(app_dir, card_rel), encoding="utf-8").read()
                if "关键尺寸" not in txt:
                    gaps.append("工艺卡缺关键尺寸")
                if "检验" not in txt:
                    gaps.append("工艺卡缺检验方法")
        # ⑥ 出处(BOM 制造段的 source)
        src = mf.get("source") or r.get("source") or ""
        if undeclared(src):
            gaps.append("出处未声明")
        # ⑦ 信任证据
        if not r.get("trust_source"):
            gaps.append("缺 trust_source")
        out.append({"part_id": pid, "make_buy": buy, "gaps": gaps, "ready": not gaps,
                    "material": mat, "process": prc, "source": src,
                    "member_id": r.get("member_id"), "category": r.get("category")})
    return out


def baseline_path(app):
    return os.path.join(ROOT, "apps", app, "manufacturing", "readiness_baseline.json")


def check_baseline(app, rows):
    """★ 就绪度**不回退**门禁：与基线比,掉下去即红(基线只能显式抬高,不许自动跟涨)。"""
    bp = baseline_path(app)
    n_ready = sum(1 for r in rows if r["ready"])
    if not os.path.exists(bp):
        return None, n_ready, len(rows)
    base = load(bp) or {}
    b_ready = base.get("ready")
    if not isinstance(b_ready, int):
        return None, n_ready, len(rows)
    if n_ready < b_ready:
        return ("★就绪度回退:基线 %d 件 ⇒ 现 %d 件(掉了 %d 件;基线只许显式抬高,不许自动跟涨)"
                % (b_ready, n_ready, b_ready - n_ready)), n_ready, len(rows)
    return None, n_ready, len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--md")
    ap.add_argument("--set-baseline", action="store_true",
                    help="把当前就绪度写成基线(显式抬高;须人工确认后再执行)")
    args = ap.parse_args()
    print("== 订单就绪度(逐件七项)==")
    summary = {}
    md = ["# 订单就绪度清单（2026-12-01）", "",
          "> 逐件七项：几何可制造 · 材料声明 · 工艺声明 · 公差结构化 · 工艺卡(关键尺寸+检验方法) · 出处 · trust_source。",
          "> 缺一即不可下单；缺口逐条列出，不静默。", ""]
    missing_mfg = []  # ★ 清单里列了但制造包不存在 ⇒ **报缺**(不许静默跳过;新 app 达标前就该被点名)
    for app in APPS:
        rows = check_app(app)
        if rows is None:
            print(f"  [{app}] — 无制造包")
            missing_mfg.append(app)
            continue
        made = [r for r in rows if not r["make_buy"].startswith("外购")]
        buy = [r for r in rows if r["make_buy"].startswith("外购")]
        ready_made = [r for r in made if r["ready"]]
        ready_buy = [r for r in buy if r["ready"]]
        from collections import Counter
        c = Counter(g for r in rows for g in r["gaps"])
        print(f"  [{app}] 自制 {len(made)}（就绪 {len(ready_made)}）· 外购 {len(buy)}（就绪 {len(ready_buy)}）"
              f" · 总就绪 {len(ready_made)+len(ready_buy)}/{len(rows)}")
        for g, n in c.most_common(6):
            print(f"        · {g}: {n} 件")
        summary[app] = {"rows": len(rows), "made": len(made), "made_ready": len(ready_made),
                        "purchased": len(buy), "purchased_ready": len(ready_buy),
                        "gaps": dict(c)}
        md += [f"## {app}", "",
               f"- 自制 {len(made)} 件（**就绪 {len(ready_made)}**）· 外购 {len(buy)} 件（就绪 {len(ready_buy)}）"
               f" · **总就绪率 {(len(ready_made)+len(ready_buy))}/{len(rows)}**", "",
               "| 缺口 | 件数 |", "|---|---|"]
        for g, n in c.most_common():
            md.append(f"| {g} | {n} |")
        md.append("")
        blocked = [r for r in rows if not r["ready"]][:8]
        if blocked:
            md += ["<details><summary>未就绪的件(前 8)</summary>", "",
                   "| part_id | 自制/外购 | 缺口 |", "|---|---|---|"]
            for r in blocked:
                md.append(f"| {r['part_id']} | {r['make_buy']} | {'; '.join(r['gaps'])} |")
            md += ["", "</details>", ""]
    if args.json:
        json.dump(summary, open(args.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"\n报告:{args.json}")
    if args.md:
        open(args.md, "w", encoding="utf-8").write("\n".join(md))
        print(f"清单:{args.md}")
    # ★ 逐 app 产出**补料清单**(工程可直接填写):缺材料/出处/工艺的件逐条列出
    for app in APPS:
        rows = check_app(app)
        if not rows:
            continue
        need = [r for r in rows if not r["ready"]]
        # ★ 机读版:供登记表读取(把"可下单程度"落到成员 × 目标的登记行上)
        _rj = os.path.join(ROOT, "apps", app, "manufacturing", "readiness.json")
        json.dump({"schema": "simspace-order-readiness/1.0", "app": app,
                   "rows": [{"part_id": r["part_id"], "member_id": r.get("member_id"),
                             "make_buy": r["make_buy"], "ready": r["ready"],
                             "gaps": r["gaps"]} for r in rows]},
                  open(_rj, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if not need:
            continue
        outp = os.path.join(ROOT, "apps", app, "manufacturing", "material_gaps.md")
        L = [f"# {app} · 补料清单（订单就绪度未过的件）", "",
             "> 由 `tools/package/order_readiness.py` 自动生成：**缺什么就填什么**。",
             "> 填完重跑该工具即可看到就绪率变化。", "",
             "| part_id | 自制/外购 | 类别 | 成员 | 缺项 | 现材料 | 现工艺 | 现出处 |",
             "|---|---|---|---|---|---|---|---|"]
        for r in need:
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                r["part_id"], r["make_buy"], r.get("category") or "-", r.get("member_id") or "-",
                "; ".join(r["gaps"]), (r.get("material") or "-")[:28], (r.get("process") or "-")[:28],
                (str(r.get("source") or "-")[:40])))
        L += ["", f"**共 {len(need)} 件待补**", ""]
        open(outp, "w", encoding="utf-8").write("\n".join(L))
        print(f"  补料清单:{os.path.relpath(outp, ROOT)}（{len(need)} 件）")

    # ★ 就绪度**基线门禁**:不许回退(基线只能显式抬高,不许自动跟涨)
    print()
    print("== 就绪度基线门禁(不许回退)==")
    bad_base = 0
    for app in APPS:
        rows = check_app(app)
        if not rows:
            continue
        n_ready = sum(1 for r in rows if r["ready"])
        if args.set_baseline:
            json.dump({"schema": "simspace-order-readiness-baseline/1.0", "app": app,
                       "ready": n_ready, "total": len(rows),
                       "note": "基线只能显式抬高(人工确认后 --set-baseline);不许自动跟涨"},
                      open(baseline_path(app), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            print("  [%s] 基线已写:就绪 %d/%d" % (app, n_ready, len(rows)))
            continue
        err, nr, tot = check_baseline(app, rows)
        if err:
            bad_base += 1
            print("  ✗ [%s] %s" % (app, err))
        else:
            print("  ✓ [%s] 就绪 %d/%d(未回退)" % (app, nr, tot))
    if missing_mfg:
        print("\n✗ 清单里列了但制造包缺失的 app:%s(要求 apps/<app>/manufacturing/readiness.json)"
              % ", ".join(missing_mfg))
    if bad_base or missing_mfg:
        print("\n结果:有红项(就绪度回退 %d 个 app · 制造包缺失 %d 个 app)" % (bad_base, len(missing_mfg)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
