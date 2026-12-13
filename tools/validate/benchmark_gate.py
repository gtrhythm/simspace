#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**标杆算例总闸（B1–B7）** —— 把各算例脚本的结论**按两类分开判**，并要求"红项必须已登记"。

★ **为什么要这一层**：一个标杆算例里其实有**两种完全不同的行**：
  ① **对拍行(parity)**：「我们算的公式」 vs 「权威值」 ⇒ 对不上 = **我们的公式错了** ⇒ 门禁红。
  ② **判定行(judgment)**：「我们的机器」 vs 「权威门槛(等级/上限)」 ⇒ 不满足 = **机器的结论**，
     **不是**公式错了 ⇒ 它是**发现(finding)**，必须**显式登记**（进 app 的 `known_uncovered`），
     否则就是"藏起来的红" ⇒ 门禁红。
  ★ 纪律：**不许把发现藏进 PASS 里，也不许把发现直接当失败** ⇒ 发现必须**有名字、有登记、有处置**。

★ **登记口径**：每个「不成立」判定行按**算例行 id**（如 `S1b`）在目标 app 的
  `apps/<app>/catalog/fidelity.json` 的 `known_uncovered` 里点名 ⇒ 机检逐条核。

用法: python3 tools/validate/benchmark_gate.py [--only gear,screw,...] [--json <汇总报告>]
退出码: 0 全绿(对拍行全过 + 发现都已登记) · 1 有未过对拍行 或 有未登记的发现
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ 算例清单 = 真源(加算例只改这里)
CASES = [
    ("gear", "齿轮 B1–B4(渐开线/齿顶厚/根切/接触比)", "tools/validate/benchmark_gear.py", "laser-engraver"),
    ("screw", "丝杠 B6(导程精度/反向间隙/制造长度)", "tools/validate/benchmark_screw.py", "laser-engraver"),
    ("crank", "曲柄滑块 B7(传动角/行程/位置非线性)", "tools/validate/benchmark_crank.py", "coffee-switch-actuator"),
    ("cam", "凸轮组 M(凸轮-从动件 Hertz 线接触 · L3 靶子)", "tools/validate/benchmark_cam.py", "laser-engraver"),
]

# ★ 判定行的识别标记(量名里出现 ⇒ 这是"机器 vs 权威门槛",不是"公式 vs 权威值")
JUDGE_MARKERS = ("是否", "≤", "≥", "一致", "满足")


def uncovered_text(app):
    p = os.path.join(ROOT, "apps", app, "catalog", "fidelity.json")
    if not os.path.exists(p):
        return ""
    d = json.load(open(p, encoding="utf-8"))
    return " ".join(d.get("known_uncovered") or [])


def classify(q):
    return any(m in q for m in JUDGE_MARKERS)


def main():
    args = sys.argv[1:]
    only = None
    if "--only" in args:
        only = set(args[args.index("--only") + 1].split(","))
    print("== 标杆算例总闸(对拍行红 ⇒ 公式错;判定行红 ⇒ 发现,必须已登记)==")
    bad = 0
    summary = []
    for key, title, rel, app in CASES:
        if only and key not in only:
            continue
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            print("  [%s] ✗ 脚本不存在:%s ⇒ 算例未接入" % (key, rel))
            bad += 1
            continue
        art = os.path.join(ROOT, "artifacts", "benchmark", key + ".json")
        os.makedirs(os.path.dirname(art), exist_ok=True)
        with tempfile.TemporaryDirectory() as td:
            jf = os.path.join(td, key + ".json")
            p = subprocess.run([sys.executable, path, "--json", jf], cwd=ROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out = p.stdout.decode("utf-8", "replace")
            if not os.path.exists(jf):
                print("  [%s] ✗ 脚本没产出 JSON(退出码 %d)⇒ 算例本身有问题" % (key, p.returncode))
                print("      " + out.strip().splitlines()[-1] if out.strip() else "")
                bad += 1
                continue
            doc = json.load(open(jf, encoding="utf-8"))
            json.dump(doc, open(art, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        rows = doc.get("rows") or []
        n_par = n_par_ok = n_judge = n_judge_ok = n_gap = 0
        findings = []
        for r in rows:
            ref = r.get("reference")
            ours = r.get("ours")
            tol = float(r.get("tol") or 0.0)
            q = str(r.get("quantity") or "")
            if ref is None:
                n_gap += 1
                continue
            diff = abs(float(ours) - float(ref))
            good = diff <= tol + 1e-12
            if classify(q):
                n_judge += 1
                if good:
                    n_judge_ok += 1
                else:
                    findings.append((r.get("case"), q, ours, ref))
            else:
                n_par += 1
                if good:
                    n_par_ok += 1
                else:
                    bad += 1
                    print("      ✗ [对拍行·公式与权威不符] %s | %s | 我们 %s vs 权威 %s (差 %.6g > 容差 %.3g)"
                          % (r.get("case"), q, ours, ref, diff, tol))
        utext = uncovered_text(app)
        unreg = []
        for cid, q, ours, ref in findings:
            registered = bool(cid) and (str(cid) in utext)
            if not registered:
                unreg.append((cid, q, ours, ref))
            print("      %s [判定·发现] %s | %s | 我们 %s vs 权威 %s ⇒ %s"
                  % ("✓" if registered else "✗", cid, q, ours, ref,
                     "已登记在 %s 的 known_uncovered" % app if registered else "**未登记** ⇒ 门禁红"))
        if unreg:
            bad += 1
        print("  [%s] %s ⇒ 对拍 %d/%d 过 · 判定 %d/%d 成立 · GAP %d · 发现 %d(未登记 %d) · 报告 %s"
              % (key, title, n_par_ok, n_par, n_judge_ok, n_judge, n_gap, len(findings), len(unreg),
                 os.path.relpath(art, ROOT)))
        summary.append({
            "case": key, "title": title, "app": app,
            "parity": [n_par_ok, n_par], "judgments": [n_judge_ok, n_judge], "gaps": n_gap,
            "findings": [{"id": c, "quantity": q, "ours": o, "reference": rf,
                          "registered": (str(c) in utext)} for c, q, o, rf in findings],
            "unregistered": len(unreg),
        })
    if "--json" in args:
        out = args[args.index("--json") + 1]
        json.dump(summary, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  汇总:%s" % out)
    print("\n结果:%s" % ("全绿(对拍全过 + 发现都已登记)" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
