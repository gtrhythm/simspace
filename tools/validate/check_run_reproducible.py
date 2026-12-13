#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**运行产物可复现**(R9)—— 重跑一个代表场景 ⇒ 与已落盘的产物**逐字段一致**。

★ **为什么要有这条**：判据证据(envelope / results.json)一旦落盘，就可能与**当前的**真源脱节
  —— 真源改了、生成器改了、内核的装载规则改了，产物却还是旧的 ⇒ 门禁读旧产物 ⇒ **"判据全过"可能是假的**。
  ★ 这条机检把"产物可复现"变成**每次门禁都要验的事实**，而不是"我记得跑过"。
  ★ 口径：**语义字段逐字段一致**(status / step / time / 每条判定记录 / 结论 / witness 的值与裕度)
  —— 不比壁钟、不比文件字节(体积会因记录策略变)，比**结论与证据**。

用法: python3 tools/validate/check_run_reproducible.py [--json <报告>]
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
# ★ 每台挑一个**代表场景**(代价可控)：命令 + 要比对的产物
CASES = [
    {"app": "coffee-switch-actuator", "cmd": ["bash", "run/run.sh", "budget"],
     "outs": ["run/out/results.json", "run/out/variant-compare.json"]},
    {"app": "lab-thermal", "cmd": ["bash", "run/run.sh", "run"],
     "outs": ["run/out/A-baseline.blade_load_ok.envelope.json"]},
    # ★ laser 的 run.sh **默认不落信封**(只打印摘要)⇒ 必须显式开 LE_ENGRAVER_ENVELOPE=1,
    #   否则"重跑"根本不更新落盘产物 ⇒ 本检查会**比了个寂寞**(恒等 ⇒ 假绿)。
    {"app": "laser-engraver", "cmd": ["bash", "run/run.sh", "closed-loop"],
     "env": {"LE_ENGRAVER_ENVELOPE": "1"},
     "outs": ["run/out/closed-loop.envelope.json"]},
]


def digest_obj(obj):
    """语义摘要：只取**结论与证据**相关字段(排除体量/壁钟类字段)。"""
    if isinstance(obj, dict):
        keys = ("status", "step", "time", "exit_code", "space_id", "records", "summary",
                "criterion", "conclusion", "witness", "dependency", "three_states",
                "variants", "results", "comparison")
        out = {}
        for k in keys:
            if k in obj:
                out[k] = digest_obj(obj[k])
        if not out:
            return {k: digest_obj(v) for k, v in sorted(obj.items())
                    if k not in ("events", "probes", "execution_order", "provenance")}
        return out
    if isinstance(obj, list):
        return [digest_obj(x) for x in obj]
    return obj


def file_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    print("== R9 · 运行产物可复现(重跑代表场景 ⇒ 与已落盘产物逐字段一致) ==")
    report = []
    bad = 0
    for case in CASES:
        app = case["app"]
        appdir = os.path.join(ROOT, "apps", app)
        outs = [os.path.join(appdir, o) for o in case["outs"]]
        before = {}
        for p in outs:
            if os.path.exists(p):
                with open(p, encoding="utf-8") as fh:
                    try:
                        before[p] = digest_obj(json.load(fh))
                    except Exception:
                        before[p] = {"__raw_sha256__": file_digest(p)}
            else:
                before[p] = None
        print("  [%s] 重跑:%s" % (app, " ".join(case["cmd"])))
        try:
            env = dict(os.environ)
            env.update(case.get("env") or {})
            r = subprocess.run(case["cmd"], cwd=appdir, capture_output=True, text=True,
                               timeout=3600, env=env)
            rc = r.returncode
        except Exception as exc:
            print("      ✗ 跑不动:%s" % exc)
            bad += 1
            report.append({"app": app, "ok": False, "reason": str(exc)})
            continue
        if rc != 0:
            print("      ✗ 场景跑失败(退出码 %d)⇒ 产物不可信" % rc)
            bad += 1
            report.append({"app": app, "ok": False, "reason": "run failed rc=%d" % rc})
            continue
        for p in outs:
            if not os.path.exists(p):
                print("      ✗ 产物缺失:%s" % os.path.relpath(p, ROOT))
                bad += 1
                continue
            with open(p, encoding="utf-8") as fh:
                try:
                    after = digest_obj(json.load(fh))
                except Exception:
                    after = {"__raw_sha256__": file_digest(p)}
            if before.get(p) is None:
                print("      ✓ %s 首次产出(无可比对的历史)" % os.path.relpath(p, ROOT))
            elif before[p] == after:
                print("      ✓ %s 重跑后**逐字段一致**" % os.path.relpath(p, ROOT))
            else:
                print("      ✗ %s 重跑后**与已落盘产物不一致** ⇒ 已落盘产物是**过期的**(证据失效)"
                      % os.path.relpath(p, ROOT))
                bad += 1
        report.append({"app": app, "ok": True})
    print()
    print("结果:%s" % ("全绿(产物可复现)" if bad == 0 else "有 %d 项不一致/失败 ⇒ 证据过期" % bad))
    if "--json" in sys.argv:
        p = sys.argv[sys.argv.index("--json") + 1]
        json.dump({"ok": bad == 0, "cases": report}, open(p, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("报告:" + p)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
