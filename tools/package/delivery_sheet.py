#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每台设备的**交付说明**生成器（对外交付物）。

> 一页纸回答：这台设备是什么 · 现在能不能下单造 · 逐件就绪度 · 装配紧固件与扭矩 · 采购清单 ·
> 下单前审计 · 模型粒度与不可判现象 · 复核命令。
> 数据全部来自**产物**，不手工叙述 ⇒ 不会与实物漂移。

用法: python3 tools/package/delivery_sheet.py [--app <dir>] [--out <目录>]
"""
import argparse
import importlib.util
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
DEVICE_NAME = {
    "telehand": "遥操作手（穿戴式主从手）",
    "coffee-switch-actuator": "咖啡机开关执行器（拨动式）",
    "lab-thermal": "热学实验台（局部热测试）",
    "laser-engraver": "激光雕刻机（龙门式）",
    "flap-plane": "扑翼轮式小车（扑翼驱动 · 可站地面）",
}


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def import_tool(name):
    spec = importlib.util.spec_from_file_location(
        "_" + name.replace(".py", ""), os.path.join(ROOT, "tools", "package", name))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def sheet(app):
    app_dir = os.path.join(ROOT, "apps", app)
    art = os.path.join(ROOT, "artifacts", app)
    mdir = os.path.join(app_dir, "manufacturing")
    ready = load(os.path.join(mdir, "readiness.json")) or {}
    fid = load(os.path.join(app_dir, "catalog", "fidelity.json")) or {}
    ex = load(os.path.join(art, "assembly-exact.report.json")) or {}
    rows = ready.get("rows", [])
    n_ready = sum(1 for r in rows if r.get("ready"))
    gaps = {}
    for r in rows:
        for g in r.get("gaps", []):
            gaps[g] = gaps.get(g, 0) + 1

    L = []
    L.append("# %s · 交付说明（%s）" % (app, DEVICE_NAME.get(app, app)))
    L.append("")
    L.append("- **能否直接下单造出来**：**%d/%d 件就绪**"
             "（七项：几何可制造 · 材料 · 工艺 · 公差结构化 · 工艺卡含关键尺寸与检验方法 · 出处 · trust_source）"
             % (n_ready, len(rows)))
    L.append("- **模型粒度**：`%s` —— %s" % (fid.get("model_level"), fid.get("model_level_reason", "")))
    L.append("- **几何档**：精确档解析件 %s · 面片兜底 %s%s"
             % (ex.get("analytic", "?"), ex.get("faceted", "?"),
                ("（兜底原因见 artifacts/%s/assembly-exact.report.json）" % app) if ex.get("faceted") else ""))
    L.append("- **制造包**：`apps/%s/manufacturing/`（package.json · parts/ · sheets/ · process-cards/ · assembly/ · gaps.md）" % app)
    L.append("- **下单包**：`artifacts/order-packages/%s/`（CHECKSUMS.sha256 + 逐件核验 verify.json）" % app)
    L.append("")

    # ① 逐件就绪度缺口
    L.append("## 逐件就绪度缺口（工程可直接照此补）")
    L.append("")
    if gaps:
        L.append("| 缺口 | 件数 |")
        L.append("|---|---|")
        for g, n in sorted(gaps.items(), key=lambda x: -x[1]):
            L.append("| %s | %d |" % (g, n))
    else:
        L.append("（无 —— 全部就绪）")
    L.append("")

    # ② 装配紧固件与扭矩（三层）
    L.append("## 装配紧固件与扭矩")
    L.append("")
    try:
        fb = load(os.path.join(mdir, "assembly", "fastener_bindings.json")) or {}
        trows = fb.get("rows") or []
        bound = fb.get("counts", {}).get("confirmed", 0)
        cand = sum(1 for r in trows if r.get("catalog_candidates"))
        L.append("| 层级 | 件数 | 含义 |")
        L.append("|---|---|---|")
        L.append("| **已确认绑定** | %d | 装配图可直接标注该处用什么紧 |" % bound)
        L.append("| **有目录候选**(待确认) | %d | 候选只引用目录里真实存在的条目 ⇒ 确认即成正式绑定 |" % cand)
        L.append("| **无候选**(需采购选型) | %d | 目录无对应规格 ⇒ 需先选型 |" % (len(trows) - cand))
        L.append("")
        L.append("扭矩建议表：`manufacturing/assembly/torque_plan.json`（工程默认档，**待确认**，不编型号）")
    except Exception as e:
        L.append("> ⚠ 装配紧固件三層未生成(%s: %s)" % (type(e).__name__, e))
    L.append("")

    # ③ 采购清单摘要
    L.append("## 采购清单（一次查一批，不是逐件从零查）")
    L.append("")
    try:
        pc = import_tool("procurement_checklist.py")
        items = pc.catalog_items(app)
        need = [(pid, it) for pid, it in sorted(items.items())
                if str(it.get("make_or_buy") or "").startswith("外购") and not it.get("source_url")]
        bought = [(pid, it) for pid, it in sorted(items.items())
                  if str(it.get("make_or_buy") or "").startswith("外购")]
        L.append("| 采购项 | 件数 | 做法 |")
        L.append("|---|---|---|")
        L.append("| 外购件缺厂商规格页 URL | %d | 型号/材料/单价多已就绪 ⇒ 只补 URL 与核对日期 |" % len(need))
        L.append("| 外购件缺交期 | %d | 标准件填目录标称交期；定制/长尾件向供应商确认 |"
                 % sum(1 for _, it in bought if not it.get("lead_time_days")))
        L.append("| 外购件缺备选来源 | %d | 同规格国产替代/同类不同品牌各记一条(型号+链接) |"
                 % sum(1 for _, it in bought if not it.get("alt_source")))
        L.append("| 检验量具未登记采购来源 | 见清单 | 量具名在工艺卡里都有，缺的是在哪里买 |")
    except Exception as e:
        L.append("> ⚠ 采购清单摘要未生成(%s: %s)" % (type(e).__name__, e))
    L.append("")

    # ④ 下单前审计
    L.append("## 下单前审计（能不能真的下单给外部厂）")
    L.append("")
    try:
        pa = import_tool("preorder_audit.py")
        A = pa.audit(app)
        if A:
            L.append("| 检查项 | 通过 | 总数 | 缺口 |")
            L.append("|---|---|---|---|")
            for name, ok, tot, note in A:
                L.append("| %s | %d | %d | %s |" % (name, ok, tot, note))
    except Exception as e:
        L.append("> ⚠ 下单前审计未生成(%s: %s)" % (type(e).__name__, e))
    L.append("")

    # ⑤ 结论所依赖的建模假定（★ L-12：制造方拿到"无条件的成立"就是漏了这一节）
    #    素材在 apps/<app>/manufacturing/assumptions.json（机器可读 ⇒ 可机检）
    asm = load(os.path.join(mdir, "assumptions.json")) or {}
    items = asm.get("assumptions") or []
    L.append("## 结论所依赖的建模假定（★ 制造方必读：下面每条结论都是「**有条件的成立**」）")
    L.append("")
    L.append("> **为什么必须有这一节**：本报告前面给的是「成立 / 不成立」。")
    L.append("> ⇒ 但**每一条都依赖若干建模假定** ⇒ ⇒ 只看结论会读成「**无条件的成立**」 ⇒ ⇒")
    L.append("> 制造方就会按「无条件成立」去下料、选型、验收 ⇒ ⇒ **这是交付里最容易被误读的一处**。")
    L.append("> ⇒ ⇒ 这一节把依赖**逐条写出来**，并标出**假定方向 ⇒ 对结论的影响方向**：")
    L.append("> - **方向已知且偏乐观** ⇒ 制造方**加安全系数**就能兜住 ⇒ ⇒ **可以继续下单**。")
    L.append("> - **方向未知** ⇒ **不能靠系数兜** ⇒ ⇒ 要么实测，要么在验收里补一项实测。")
    L.append("")
    if items:
        L.append("| # | 建模假定 | 当前取值 / 口径 | 出处 | 依赖它的结论 | 假定方向 ⇒ 对结论的影响 | 兜办法 |")
        L.append("|---|---|---|---|---|---|---|")
        for a in items:
            d = a.get("direction") or "unknown"
            mark = {"optimistic": "⚠ **偏乐观**", "conservative": "偏保守",
                    "unknown": "★ **方向未知**"}.get(d, d)
            aff = "、".join("`%s`" % x for x in (a.get("affects") or [])) or "—"
            L.append("| %s | %s | %s | %s | %s | %s —— %s | %s |"
                     % (a.get("id", ""), a.get("assumption", ""), a.get("value", ""),
                        a.get("source", ""), aff, mark,
                        a.get("direction_note", ""), a.get("action", "")))
        L.append("")
        n_unknown = sum(1 for a in items if (a.get("direction") or "") == "unknown")
        L.append("★ **怎么用这一节**：")
        L.append("1. **方向已知且偏乐观**的（%d 条）⇒ 制造方按对应项**加安全系数** ⇒ ⇒ 结论可继续用于下单。"
                 % sum(1 for a in items if (a.get("direction") or "") == "optimistic"))
        L.append("2. **方向未知**的（%d 条）⇒ ⇒ **不能靠系数兜** ⇒ ⇒ 二选一：**做实测**，或**在验收里加实测项**。"
                 % n_unknown)
        L.append("3. 标「不影响判据结论」的项 ⇒ 只影响**采购/使用参数**（如续航）⇒ 按保守值选型。")
        L.append("")
        L.append("★ **本节不改变任何判据结论本身** —— 它改变的是「结论**能不能被无条件引用**」：")
        L.append("**这一节写上，「成立」就是「在这些前提下成立」**；没写上，它就会被读成「无条件的成立」。")
        L.append("")
    else:
        L.append("> ⚠ **本 app 尚未登记建模假定台账**"
                 "（`apps/%s/manufacturing/assumptions.json`）⇒ ⇒ "
                 "**上面的结论目前只能读作「无条件的成立」** ⇒ 须补台账。" % app)
        L.append("")
    L.append("## 本级不可判的现象（记为未覆盖，不算通过）")
    L.append("")
    for cid, c in (fid.get("criteria_requirements") or {}).items():
        L.append("- `%s`（需 %s）：%s" % (cid, c.get("requires_level"), c.get("reason", "")))
    for u in (fid.get("known_uncovered") or []):
        L.append("- %s" % u)
    L.append("")
    L.append("## 还没定的")
    L.append("")
    L.append("- 见 `apps/%s/manufacturing/gaps.md`（逐条在册）" % app)
    L.append("")
    L.append("## 复核命令")
    L.append("")
    L.append("```bash")
    L.append("bash tools/check_all.sh                       # 全链机检")
    L.append("python3 tools/package/order_readiness.py      # 逐件就绪度")
    L.append("python3 tools/package/preorder_audit.py       # 下单前审计")
    L.append("python3 tools/validate/fidelity_guard.py      # 粒度覆盖守卫")
    L.append("```")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--out")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    out_dir = args.out or os.path.join(ROOT, "docs", "design", "delivery")
    os.makedirs(out_dir, exist_ok=True)
    print("== 交付说明 ==")
    for app in apps:
        txt = sheet(app)
        p = os.path.join(out_dir, "%s.md" % app)
        open(p, "w", encoding="utf-8").write(txt)
        n_sec = txt.count("\n## ")
        print("  [%s] %s（%d 段）" % (app, p, n_sec))
    return 0


if __name__ == "__main__":
    main()
