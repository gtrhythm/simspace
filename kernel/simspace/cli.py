"""命令行入口。

用法:
    python -m simspace.cli plan   <model.json>
    python -m simspace.cli run    <model.json> [--horizon 3] [--dt 0.002] [--out DIR]
    python -m simspace.cli schema
    python -m simspace.cli selftest [--filter PATTERN]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from .run import plan_document, run_document


def _print_plan(res):
    if not res.get("ok"):
        print("❌ 静态检查未通过\n")
        for d in res.get("errors", res.get("diagnostics", [])):
            print(f"  [{d.get('level')}:{d.get('code')}] {d.get('path')}")
            print(f"      {d.get('message')}")
            if d.get("expected"):
                print(f"      期望: {d['expected']}   实际: {d.get('actual')}")
            if d.get("hint"):
                print(f"      提示: {d['hint']}")
        return 1
    print(f"✅ 静态检查通过 (L{res['level_reached'][-1]})   引擎: {res['engine']}   "
          f"耗时 {res['elapsed_ms']:.1f} ms\n")
    print("实现选择 (保真度阶梯):")
    for rid, s in res["plan"]["selections"].items():
        print(f"  {rid:16s} -> {str(s['impl']):20s} tier={s['tier']}  {s['reason']}")
    if res["plan"]["unsatisfied"]:
        print("\n⚠ 无法判定的谓词:")
        for u in res["plan"]["unsatisfied"]:
            print(f"  {u['predicate']}: {u['hint']}")
    return 0


def _print_run(res):
    if res["status"] in ("invalid", "error"):
        print(f"❌ 运行终止: {res['status']}")
        for d in res.get("diagnostics", []):
            print(f"  [{d.get('level')}:{d.get('code')}] {d.get('path')}: {d.get('message')}")
        return 1
    print(f"运行 {res['run_id']}  ({res['summary']})\n")
    for c in res["certificates"]:
        icon = {"PASS": "✅", "FAIL": "❌", "UNKNOWN": "❓"}.get(c["verdict"], "•")
        print(f"{icon} {c['predicate']:16s} {c['verdict']:8s} "
              f"value={c['value']} threshold={c['threshold']} margin={c['margin']}")
        if c.get("reason"):
            print(f"    原因: {c['reason']}")
        for a in c.get("attribution", []):
            print(f"    归因: {a.get('cause')} — {a.get('because')}")
            if a.get("suggest"):
                print(f"          建议: {a['suggest']}")
        if c.get("witness"):
            print(f"    见证: {c['witness']}")
    if res.get("artifacts"):
        print("\n产物:")
        for k, v in res["artifacts"].items():
            print(f"  {k:12s} {v}")
    sat = (res["certificates"][0].get("saturation") if res.get("certificates") else None) or []
    if sat:
        print("\n饱和(触顶)诊断:")
        for s in sat:
            mark = "触顶" if s.get("saturated") else "未触顶"
            print(f"  {s.get('kind'):12s} {str(s.get('id')):10s} "
                  f"峰值 {s.get('peak_torque'):.4g} N·m / 上限 {s.get('limit'):.4g} N·m "
                  f"({s.get('duty', 0) * 100:.1f}%) -> {mark}")
    print(f"\n耗时 {res['cost'].get('elapsed_ms')} ms  (仿真 {res['cost'].get('sim_ms')} ms)")
    return 0 if all(c["verdict"] == "PASS" for c in res["certificates"]) else 2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="simspace", description="SimSpace 仿真运行时")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_plan = sub.add_parser("plan", help="只做静态检查")
    p_plan.add_argument("model")

    p_run = sub.add_parser("run", help="运行仿真")
    p_run.add_argument("model")
    p_run.add_argument("--horizon", type=float, default=0.0)
    p_run.add_argument("--dt", type=float, default=0.002)
    p_run.add_argument("--out", default=os.environ.get("SIMSPACE_ARTIFACTS",
                                                      "/workspace/artifacts"))

    sub.add_parser("schema", help="打印能力清单")

    p_self = sub.add_parser("selftest", help="跑内核回归自测(纯标准库 runner,无外部依赖)")
    p_self.add_argument("--filter", default="", help="只跑名字包含该子串的用例(不区分大小写)")
    p_self.add_argument("--update-baseline", action="store_true",
                         help="用当前行为重写 kernel/tests/baseline/*.json")
    p_self.add_argument("--list", action="store_true", help="只列出用例,不执行")
    p_self.add_argument("-v", "--verbose", action="store_true", help="失败时打印完整栈")

    args = ap.parse_args(argv)

    if args.cmd == "schema":
        from .api import schema as schema_fn
        print(json.dumps(schema_fn(), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "selftest":
        from .tests.run_tests import main as selftest_main
        argv = ["--filter", args.filter]
        if args.update_baseline:
            argv.append("--update-baseline")
        if args.list:
            argv.append("--list")
        if args.verbose:
            argv.append("--verbose")
        return selftest_main(argv)

    with open(args.model, "r", encoding="utf-8") as f:
        doc = json.load(f)

    if args.cmd == "plan":
        return _print_plan(plan_document(doc))

    res = run_document(doc, {"horizon": args.horizon, "dt": args.dt,
                              "artifact_dir": args.out})
    return _print_run(res)


if __name__ == "__main__":
    sys.exit(main())
