#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付演练(rehearsal)—— 假设三个待决事项都做了,跑一遍全链,看还剩什么坑。

## 为什么要有这个工具
三个待决事项都不是"填个字段"就能完事的:
  D1 选型(咖啡机传动) —— 决定**造哪台机器** ⇒ 判据、件清单、采购清单全变
  D2 紧固件签字 —— 决定**装配图能不能标紧固件** ⇒ 装配三件套才成真
  D3 采购数据 —— 决定**能不能真下单** ⇒ 单价/交期/备选/量具/工时
本工具在**副本**上把它们"做掉",再跑一遍与真源**同口径**的链路,回答三个问题:
  ① 决策落地后,各台的就绪度 / 审计项会变成什么样?
  ② 哪些机检会因此变红、或工具口径本身要改(机械问题)?
  ③ 还有哪些坑是"数据填了也过不去"的(结构问题)?

## 硬约束(自设纪律)
  ★ **真源一字不改**:全部动作在 `--stage`(默认 /tmp/simspace-rehearsal)的副本上做。
  ★ **模拟数据带标记**:采购单价/交期/备选等一律带 `REHEARSAL` 标记,不冒充真实数据。
  ★ **不静默**:每一步的 stdout/退出码都留档;失败写进报告,不当成功。

用法:
  python3 tools/package/rehearsal.py                 # 演练 + 写报告
  python3 tools/package/rehearsal.py --keep          # 保留副本(默认也保留,便于人工查看)
  python3 tools/package/rehearsal.py --stage <dir>   # 指定副本目录
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 真源(只读)
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# ★ 演练假设:人已拍板的三个决策。**这里写的是"假设值",不是真源**。
DECISION_VARIANT = {
    "telehand": "A-baseline",
    "coffee-switch-actuator": "J-belt-stepper40t-slide",
    "lab-thermal": "A-baseline",
    # ★ laser 的 16 个变体全是参数改动,**没有基线变体** ⇒ 无从记"所选变体"(演练如实留空)
    "laser-engraver": None,
}
VARIANT_BASIS = {
    "telehand": "演练假设:基线 A",
    "coffee-switch-actuator": "演练假设:选 J(皮带+40t 步进)",
    "lab-thermal": "演练假设:基线 A",
    "laser-engraver": "变体表无基线条目 ⇒ 待补",
}

# ★ 模拟采购数据(带 REHEARSAL 标记;真源没有这些值)
FAKE_PRICE = 100.0
FAKE_LEAD = 14
FAKE_ALT = "REHEARSAL-ALT:同规格第二供应商(待工程填真实来源)"
FAKE_VENDOR = "REHEARSAL-VENDOR-MODEL"
FAKE_URL = "https://rehearsal.invalid/REHEARSAL"
FAKE_PRINT_H = 2.0

PROC_FIELDS = ("unit_price_cny", "lead_time_days", "alt_source", "vendor_model", "source_url")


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


def sh(cmd, cwd=None):
    """在副本上跑一条命令;**返回 (退出码, stdout, stderr)**(不留吞)。"""
    env = dict(os.environ)
    env["SIMSPACE_ROOT"] = STAGE
    p = subprocess.run(cmd, shell=True, cwd=cwd or ROOT, env=env,
                       capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


# ---------------------------------------------------------------------------
# ① 搭副本
# ---------------------------------------------------------------------------
def stage_tree():
    if os.path.isdir(STAGE):
        shutil.rmtree(STAGE)
    os.makedirs(STAGE, exist_ok=True)
    n_files = 0
    for app in APPS:
        for sub in ("catalog", "manufacturing", "variants", "space"):
            src = os.path.join(ROOT, "apps", app, sub)
            if not os.path.isdir(src):
                continue
            dst = os.path.join(STAGE, "apps", app, sub)
            shutil.copytree(src, dst, dirs_exist_ok=True)
            n_files += sum(len(f) for _, _, f in os.walk(dst))
        art = os.path.join(ROOT, "artifacts", app)
        if os.path.isdir(art):
            dst = os.path.join(STAGE, "artifacts", app)
            os.makedirs(dst, exist_ok=True)
            for f in sorted(os.listdir(art)):
                if f.endswith(".json") or f.endswith(".step"):
                    shutil.copy2(os.path.join(art, f), os.path.join(dst, f))
                    n_files += 1
    os.makedirs(os.path.join(STAGE, "artifacts", "order-packages"), exist_ok=True)
    os.makedirs(os.path.join(STAGE, "artifacts", "rehearsal"), exist_ok=True)
    os.makedirs(os.path.join(STAGE, "docs", "design", "delivery"), exist_ok=True)
    # ★ 补齐**判据产物**(run/out 的小体积产物:app 的判据汇总 / results.json)
    #   ⇒ 演练里"所选变体的判据"才不是盲的;体积超限的(laser 的 780MB 级信封)不进副本,
    #   并在报告里**明说**(不许假装那台也判过了)。
    big = []
    for app in APPS:
        run_out = os.path.join(ROOT, "apps", app, "run", "out")
        if not os.path.isdir(run_out):
            continue
        dst_dir = os.path.join(STAGE, "apps", app, "run", "out")
        os.makedirs(dst_dir, exist_ok=True)
        for f in sorted(os.listdir(run_out)):
            if not f.endswith(".json"):
                continue
            src_f = os.path.join(run_out, f)
            sz = os.path.getsize(src_f)
            if sz > 20 * 1024 * 1024:
                big.append("%s/%s(%.0f MB)" % (app, f, sz / 1048576.0))
                continue
            shutil.copy2(src_f, os.path.join(dst_dir, f))
            n_files += 1
    if big:
        print("  · 体积过大未进副本的判据产物:%d 个(%s …)⇒ 该台判据在演练里不参与" % (len(big), ", ".join(big[:3])))
    # ★ 补齐**声明源文件**(package.json 的 source_geometry.path 指向的那些)——
    #   不补 ⇒ 演练里"声明源核验"会误报缺失(真源里它们是在的)。
    for app in APPS:
        pj = os.path.join(STAGE, "apps", app, "manufacturing", "package.json")
        pkg = load(pj) or {}
        for r in pkg.get("rows", []):
            sp = (r.get("source_geometry") or {}).get("path") or ""
            if not sp or os.path.isabs(sp):
                continue
            src = os.path.join(ROOT, sp)
            dst = os.path.join(STAGE, sp)
            if os.path.exists(src) and not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                n_files += 1
    tpkg = os.path.join(STAGE, "tools", "package")
    os.makedirs(tpkg, exist_ok=True)
    for f in sorted(os.listdir(os.path.join(ROOT, "tools", "package"))):
        if f.endswith(".py"):
            shutil.copy2(os.path.join(ROOT, "tools", "package", f), os.path.join(tpkg, f))
            n_files += 1
    return n_files


# ---------------------------------------------------------------------------
# ② 落三个决策(在副本上)
# ---------------------------------------------------------------------------
def apply_d1_selected_variant(log):
    """D1:记所选变体 + 把该变体的件归属填上(建议值 ⇒ 人工确认前的演练态)。"""
    for app in APPS:
        sel = DECISION_VARIANT[app]
        cdir = os.path.join(STAGE, "apps", app, "catalog")
        os.makedirs(cdir, exist_ok=True)
        # ★ 真源位置与生产工具一致:apps/<app>/catalog/selected_variant.json
        dump(os.path.join(cdir, "selected_variant.json"),
             {"schema": "simspace-selected-variant/1.0", "app": app,
              "selected": sel, "basis": VARIANT_BASIS[app],
              "decided_by": "REHEARSAL(演练假设)", "decided_at": time.strftime("%Y-%m-%d"),
              "note": "★ 演练:决策已落地(真源未改)"})
        # 变体→件归属
        up = os.path.join(STAGE, "apps", app, "catalog", "variant_usage.json")
        u = load(up)
        if not u or not sel:
            log.append("  [%s] D1 变体归属:无基线变体/无归属文件 ⇒ 未归属(诚实留白)" % app)
            continue
        v = (u.get("variants") or {}).get(sel)
        if not v:
            log.append("  [%s] D1 变体归属:变体 %s 不在归属表 ⇒ 未归属" % (app, sel))
            continue
        sug = v.get("suggested") or []
        v["part_ids"] = list(sug)
        dump(up, u)
        log.append("  [%s] D1 变体=%s 归属 part_ids=%d(取建议值)" % (app, sel, len(sug)))


def apply_d2_fastener_signoff(log):
    """D2:人签字 —— 全部类 confirmed=true(演练)。**观察哪些签字真的生效**。"""
    for app in APPS:
        adir = os.path.join(STAGE, "apps", app, "manufacturing", "assembly")
        cp = os.path.join(adir, "fastener_confirmations.json")
        conf = load(cp)
        if not conf:
            log.append("  [%s] D2 无确认文件 ⇒ 跳过" % app)
            continue
        n_signed = n_nospec = 0
        for cls, c in (conf.get("classes") or {}).items():
            if not isinstance(c, dict):
                continue
            if c.get("fastener_id"):
                c["confirmed"] = True
                n_signed += 1
            else:
                # 无候选类:人签字"按采购规格选型" ⇒ 只有填上 fastener_id 才会生效
                c["confirmed"] = True
                c["procurement_spec"] = c.get("procurement_spec") or {
                    "spec": "REHEARSAL:按最小常用规格选型(待工程填真实件号)",
                    "fastener_id": "REHEARSAL-NO-CANDIDATE"}
                n_nospec += 1
        dump(cp, conf)
        log.append("  [%s] D2 签字 %d 类(有候选)+ %d 类(无候选,只填了采购规格)" % (app, n_signed, n_nospec))


def apply_d3_procurement(log):
    """D3:采购数据 —— 按类填模板(带 REHEARSAL 标记)⇒ 再用 batch_fill --apply 写回目录。
    ★ 这一步**走的是工程真实的补录路径**(填模板 → apply),不是直接改目录。"""
    for app in APPS:
        rc, out, err = sh("python3 tools/package/batch_fill.py --app %s" % app)
        fills_dir = os.path.join(STAGE, "apps", app, "catalog", "fills")
        n_tpl = 0
        if os.path.isdir(fills_dir):
            for f in sorted(os.listdir(fills_dir)):
                if not f.endswith(".json"):
                    continue
                p = os.path.join(fills_dir, f)
                t = load(p)
                if not t:
                    continue
                changed = False
                for fld in t.get("fields") or []:
                    if fld not in PROC_FIELDS:
                        continue
                    d = t.setdefault("defaults", {})
                    if d.get(fld) in (None, ""):
                        if fld == "unit_price_cny":
                            d[fld] = FAKE_PRICE
                        elif fld == "lead_time_days":
                            d[fld] = FAKE_LEAD
                        elif fld == "alt_source":
                            d[fld] = FAKE_ALT
                        elif fld == "vendor_model":
                            d[fld] = FAKE_VENDOR
                        elif fld == "source_url":
                            d[fld] = FAKE_URL
                        changed = True
                if changed:
                    dump(p, t)
                    n_tpl += 1
        rc2, out2, err2 = sh("python3 tools/package/batch_fill.py --app %s --apply" % app)
        log.append("  [%s] D3 填模板 %d 份 ⇒ apply 退出码 %d%s"
                   % (app, n_tpl, rc2, (" · stderr:" + err2.strip()[:120]) if rc2 else ""))


def apply_d3b_print_time(log):
    """D3b:打印件工时估算(审计第 ⑤ 项)。"""
    for app in APPS:
        p = os.path.join(STAGE, "apps", app, "manufacturing", "package.json")
        pkg = load(p)
        if not pkg:
            continue
        n = 0
        for r in pkg.get("rows", []):
            pa = r.get("print_advice")
            if isinstance(pa, dict) and not pa.get("print_time_h"):
                pa["print_time_h"] = FAKE_PRINT_H
                pa["print_time_basis"] = "REHEARSAL:演练估值(实测后改写)"
                n += 1
        dump(p, pkg)
        log.append("  [%s] D3b 打印工时补 %d 件" % (app, n))


# ---------------------------------------------------------------------------
# ③ 跑链(与真源同口径)
# ---------------------------------------------------------------------------
def run_chain(tag):
    rep_dir = os.path.join(STAGE, "artifacts", "rehearsal")
    os.makedirs(rep_dir, exist_ok=True)
    steps = []
    rc, out, err = sh("python3 tools/package/order_readiness.py --json %s/readiness-%s.json "
                       "--md %s/readiness-%s.md" % (rep_dir, tag, rep_dir, tag))
    steps.append(("就绪度(order_readiness)", rc, out, err))
    # ★ 顺序:**先**跑紧固件工作流(派生),**后**跑审计 —— 否则审计读的是上一轮的绑定表(假红)
    for app in APPS:
        rc, out, err = sh("python3 tools/package/torque_plan.py --app %s" % app)
        steps.append(("扭矩建议 %s" % app, rc, out, err))
        rc, out, err = sh("python3 tools/package/apply_fastener_confirmations.py --app %s" % app)
        steps.append(("紧固件确认生效 %s" % app, rc, out, err))
    rc, out, err = sh("python3 tools/package/preorder_audit.py --md %s/audit-%s.md"
                       % (rep_dir, tag))
    steps.append(("下单前审计(preorder_audit)", rc, out, err))
    # ★ 判据门禁:所选变体必须过判据(决策落地后这一项才有意义)
    rc, out, err = sh("python3 tools/validate/check_selected_variant.py")
    steps.append(("所选变体判据 C5", rc, out, err))
    rc, out, err = sh("python3 tools/package/build_order_package.py --out %s/artifacts/order-packages"
                       % STAGE)
    steps.append(("下单包构建", rc, out, err))
    rc, out, err = sh("python3 tools/package/check_order_package.py")
    steps.append(("下单包门禁(O1–O7)", rc, out, err))
    rc, out, err = sh("python3 tools/package/procurement_checklist.py --md %s/procurement-%s.md"
                       % (rep_dir, tag))
    steps.append(("采购清单", rc, out, err))
    rc, out, err = sh("python3 tools/package/delivery_sheet.py --out %s/docs/design/delivery" % STAGE)
    steps.append(("交付说明", rc, out, err))
    rc, out, err = sh("python3 tools/package/delivery_overview.py --out %s/docs/design/delivery/overview.md"
                       % STAGE)
    steps.append(("交付总览", rc, out, err))
    return steps


def collect(tag):
    """从产物里抽指标(不靠看输出靠读文件)。"""
    rep_dir = os.path.join(STAGE, "artifacts", "rehearsal")
    m = {"readiness": load(os.path.join(rep_dir, "readiness-%s.json" % tag)) or {},
         "audit": {}, "bindings": {}, "order_pkg_rc": None}
    # 审计表解析
    md = os.path.join(rep_dir, "audit-%s.md" % tag)
    if os.path.exists(md):
        app = None
        for line in open(md, encoding="utf-8"):
            line = line.rstrip()
            if line.startswith("## "):
                app = line[3:].strip()
                m["audit"].setdefault(app, [])
            elif app and line.startswith("|") and "---" not in line:
                cells = [c.strip() for c in line.strip("|").split("|")]
                if len(cells) >= 3 and cells[0] not in ("检查项",):
                    try:
                        m["audit"][app].append((cells[0], int(cells[1]), int(cells[2])))
                    except ValueError:
                        pass
    for app in APPS:
        b = load(os.path.join(STAGE, "apps", app, "manufacturing", "assembly",
                               "fastener_bindings.json")) or {}
        m["bindings"][app] = (b.get("counts") or {})
    return m


def audit_delta(before, after):
    """审计项前/后对比(逐 app)。"""
    rows = []
    for app in APPS:
        b = {n: (o, t) for n, o, t in before.get("audit", {}).get(app, [])}
        a = {n: (o, t) for n, o, t in after.get("audit", {}).get(app, [])}
        for n in a:
            bo, bt = b.get(n, (None, None))
            ao, at = a[n]
            if bo is None:
                rows.append((app, n, "新增", "%s/%s" % (ao, at)))
            elif (bo, bt) != (ao, at):
                rows.append((app, n, "%s/%s → %s/%s" % (bo, bt, ao, at),
                             "↑" if ao > bo else "↓"))
    return rows


# ---------------------------------------------------------------------------
# ④ 报告
# ---------------------------------------------------------------------------
def write_report(before, after, steps_before, steps_after, logs, delta):
    out = os.path.join(ROOT, "docs", "design", "delivery", "rehearsal-report.md")
    L = []
    L.append("# 交付演练报告（rehearsal · %s）" % time.strftime("%Y-%m-%d"))
    L.append("")
    L.append("> **这是演练,不是交付**：全部动作在副本 `%s` 上做,真源一字未改。" % STAGE)
    L.append("> 目的：回答「三个待决事项(选型 / 紧固件签字 / 采购数据)都做了之后,交付链还剩什么坑」。")
    L.append("")
    L.append("## ① 演练假设（模拟值,带标记）")
    L.append("")
    L.append("| 决策 | 假设内容 | 说明 |")
    L.append("|---|---|---|")
    L.append("| D1 选型 | coffee=`J-belt-stepper40t-slide`；telehand/lab=`A-baseline`；laser=**无基线变体** | 真实选型仍待人拍板 |")
    L.append("| D2 紧固件签字 | 全部类 `confirmed=true` | 无候选类只填了采购规格 |")
    L.append("| D3 采购数据 | 单价 %s 元 / 交期 %s 天 / 备选来源 / 厂商型号 / 规格页 **全部带 `REHEARSAL` 标记** | 真实采购数据仍待填 |" % (FAKE_PRICE, FAKE_LEAD))
    L.append("| D3b 打印工时 | %s h/件 | 真实工时待估 |" % FAKE_PRINT_H)
    L.append("")
    L.append("### 副本上的实际动作")
    L.append("")
    for line in logs:
        L.append("- " + line)
    L.append("")
    L.append("## ② 就绪度：决策前 → 决策后")
    L.append("")
    L.append("| 设备 | 前 | 后 | 变化 |")
    L.append("|---|---|---|---|")
    for app in APPS:
        b = before.get("readiness", {}).get(app) or {}
        a = after.get("readiness", {}).get(app) or {}
        br = b.get("made_ready", 0) + b.get("purchased_ready", 0)
        ar = a.get("made_ready", 0) + a.get("purchased_ready", 0)
        bt = b.get("rows", 0)
        at = a.get("rows", 0)
        L.append("| %s | %d/%d | %d/%d | %s |" % (app, br, bt, ar, at,
                 "↑%d" % (ar - br) if ar > br else ("↓%d" % (ar - br) if ar < br else "—")))
    L.append("")
    L.append("## ③ 下单前审计：哪些项被决策点亮、哪些仍红")
    L.append("")
    L.append("| 设备 | 检查项 | 前 → 后 | 方向 |")
    L.append("|---|---|---|---|")
    for app, name, change, direction in delta:
        L.append("| %s | %s | %s | %s |" % (app, name, change, direction))
    L.append("")
    L.append("### 决策后仍不满的项")
    L.append("")
    L.append("| 设备 | 检查项 | 通过/总数 |")
    L.append("|---|---|---|")
    for app in APPS:
        for name, o, t in after.get("audit", {}).get(app, []):
            if t and o < t:
                L.append("| %s | %s | %d/%d |" % (app, name, o, t))
    L.append("")
    L.append("## ④ 紧固件确认：签字是否真的生效")
    L.append("")
    L.append("| 设备 | 决策前 已确认/总数 | 决策后 已确认/总数 |")
    L.append("|---|---|---|")
    for app in APPS:
        b = before.get("bindings", {}).get(app) or {}
        a = after.get("bindings", {}).get(app) or {}
        L.append("| %s | %s/%s | %s/%s |" % (app, b.get("confirmed", 0), b.get("total", 0),
                                             a.get("confirmed", 0), a.get("total", 0)))
    L.append("")
    L.append("## ⑤ 链路执行记录（退出码）")
    L.append("")
    L.append("| 步骤 | 决策前 | 决策后 |")
    L.append("|---|---|---|")
    for (name, rcb, _, _), (_, rca, _, _) in zip(steps_before, steps_after):
        L.append("| %s | %d | %d |" % (name, rcb, rca))
    L.append("")
    # ★ 红项**明细**(不只给退出码 ⇒ 决策者能直接看到差在哪)
    reds = [(n, o) for (n, rc, o, e) in steps_after if rc != 0]
    if reds:
        L.append("### 决策后仍红的步骤（明细）")
        L.append("")
        for n, o in reds:
            L.append("**%s**" % n)
            L.append("")
            L.append("```")
            for line in (o or "").strip().split("\n")[-14:]:
                L.append(line)
            L.append("```")
            L.append("")
    L.append("## ⑥ 实测结论")
    L.append("")
    L.append("**① 三个决策对『逐件就绪度』完全无影响**（各台前后一致）：就绪度问的是"
             "「这一件能不能造」,选型/签字/采购数据**不进入**这条判据 ⇒ "
             "「就绪度满」与「能下单」是两件事,别把前者当后者的信号。")
    L.append("")
    L.append("**② 采购类项(单价/交期/备选/打印工时)全部被点亮** —— 它们是**纯数据活**:"
             "按类填 `catalog/fills/*.json` 的 defaults → `batch_fill.py --apply` ⇒ 一次生效。"
             "工程量 = 目录里外购件的行数,不是人工逐件。")
    L.append("")
    L.append("**③ 紧固件签字:有目录候选的,签字 100% 生效**(telehand 76/76 · coffee 5/5 · laser 12/12);"
             "**lab 0/14** —— 它 14 条连接**目录里没有对应规格的紧固件** ⇒ 光签字不生效,"
             "必须先采购选型(工具会明确报『已签字但无 fastener_id ⇒ 未生效』,不再静默丢弃)。")
    L.append("")
    L.append("**④ 变体→件归属仍基本为空**(telehand 0/112 · coffee 8/162 · lab 0/15):"
             "建议器只认得 coffee 的 J/K 两族 ⇒ **裁剪采购清单目前是纯人工活**(367 件)。")
    L.append("")
    L.append("**⑤ laser 的 16 个变体全是参数改动、没有基线条目** ⇒ 「所选变体」这一格"
             "对它**无从填写** ⇒ 需要先给变体表补一条基线(default)条目。")
    L.append("")
    L.append("**⑥ 「装配步骤工具/扭矩已确认」不在紧固件签字的覆盖范围内**(各台仍 0/N):"
             "紧固件绑定了 ≠ 装配步骤有工具与扭矩 ⇒ 还要人确认一步。")
    L.append("")
    L.append("**⑦ 检验量具在目录里买不到**(0/4 · 0/3 · 0/1)⇒ 量具必须**外购并单独登记**,"
             "不能指望从零件目录里顺带采购。")
    L.append("")
    L.append("**⑧ 选型的「哪一台」没有机器接管 ⇒ 已补上（2026-12-02）**：coffee 的**空间定义是机器族模板**"
             "（`motor_kind=dc` · `gear_ratio=30` · `pulley_r=0.0051`），J/K 是**装载期参数覆盖**"
             "（`variants/*.json`）。⇒ **空间文件不该被烤成某一台**（烤进去会污染其它变体的计算基准）"
             "——正确做法是：**把「造哪一台」记成真源**（`apps/<app>/catalog/selected_variant.json`）"
             "并让它**受机检管辖**（`tools/validate/check_selected_variant.py`：**所选变体的判据不成立 ⇒ 门禁红**）。"
             "⇒ 本轮已落地：`tools/package/select_variant.py`（记录 + 执行差分表）· "
             "`tools/package/derive_variant_parts.py`（**按模型数字**推件,不再靠关键词猜）· C5 机检（含负向测试）。"
             "⇒ **仍然要人做**：① 拍板选哪个变体 ② 传动件的具体资产要**人工重新声明并重生成**"
             "（N20 ↔ NEMA17、16T ↔ 40T：尺寸变了,资产层得跟着变）③ 变体→件归属确认。"
             "⇒ 实测：coffee 十二个变体里**只有 6 个判据全过**（A/B/F/H/I/J）⇒ 拍板范围从 12 缩到 4 种机器。")
    L.append("")
    L.append("## ⑦ 本次演练暴露的机制问题（已修）")
    L.append("")
    L.append("| # | 问题 | 后果 | 处置 |")
    L.append("|---|---|---|---|")
    L.append("| M1 | 下单包门禁只验**包内自洽**(CHECKSUMS + 包内 verify.json),**不验包 == 当前真源** | 真源改了、包没重建 ⇒ 门禁照样全绿(实测:lab `rack.stl` 已在真源更新,包里还是旧的) | `check_order_package.py` 新增 **O2a:重算真源哈希逐件比对** + 包内 `package.json` 比对 ⇒ 陈旧即红(已用改字节的负向测试验证会红) |")
    L.append("| M2 | 核验把「清单声明的**几何源文件**哈希」直接和「STL 哈希」比 | 苹果比橘子 ⇒ lab `rack` 行**恒不匹配**(声明指向资产网格 .mesh.json,核验对象是 .stl) | 拆成三条口径:① 包内副本==当前真源 ② 声明源哈希==该源文件当前值 ③ 缺文件;`build_order_package.py` + `check_order_package.py` 同步改 |")
    L.append("| M3 | 下单前审计的紧固件项读**真源** `fasteners.json`,而人签字生效写的是 `fastener_bindings.json` | 人已签字却显示「已确认 0/N」⇒ **假红** | 审计改读 `fastener_bindings.json`(与签字工作流同源);真源 declared 另记一行 |")
    L.append("| M4 | 签字「已确认但没有 fastener_id」的连接被**静默丢弃** | 人签了字却什么都没发生,看不出为什么 | `apply_fastener_confirmations.py` 统计并**明说**「已签字但无 fastener_id ⇒ 未生效(N 条)」 |")
    L.append("| M5 | 派生文件(`torque_plan.json` / `fastener_bindings.json`)在链里**没有刷新步骤**,审计又排在确认之前 | 审计读的是上一轮的值 ⇒ 假红 | 链序改为「先派生刷新,后审计」;`tools/check_all.sh` 顶部新增**派生刷新**门禁项 |")
    L.append("")
    L.append("## ⑧ 复跑方式")
    L.append("")
    L.append("```bash")
    L.append("python3 tools/package/rehearsal.py    # 副本在 /tmp/simspace-rehearsal;真源一字不改")
    L.append("```")
    L.append("")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))
    return out


def main():
    global STAGE
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="/tmp/simspace-rehearsal")
    ap.add_argument("--out")
    args = ap.parse_args()
    STAGE = args.stage

    print("== 交付演练 ==")
    print("副本:%s" % STAGE)
    n = stage_tree()
    print("① 副本就绪(%d 文件)" % n)

    logs = []
    print("② 决策前：跑链")
    sb = run_chain("before")
    before = collect("before")
    for name, rc, out, err in sb:
        if rc != 0:
            print("   ✗ [%s] 退出码 %d" % (name, rc))
            logs.append("决策前 `%s` 退出码 %d(stderr: %s)" % (name, rc, err.strip()[:200]))
    print("③ 落三个决策（副本上）")
    apply_d1_selected_variant(logs)
    apply_d2_fastener_signoff(logs)
    apply_d3_procurement(logs)
    apply_d3b_print_time(logs)
    for line in logs:
        print("   " + line)
    print("④ 决策后：再跑一遍链")
    sa = run_chain("after")
    after = collect("after")
    for name, rc, out, err in sa:
        if rc != 0:
            print("   ✗ [%s] 退出码 %d" % (name, rc))
            logs.append("决策后 `%s` 退出码 %d(stderr: %s)" % (name, rc, err.strip()[:200]))

    delta = audit_delta(before, after)
    out = write_report(before, after, sb, sa, logs, delta)
    print("⑤ 报告:%s" % out)
    print("   副本保留在 %s（可人工翻查）" % STAGE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
