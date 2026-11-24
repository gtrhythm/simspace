#!/usr/bin/env bash
# lab-thermal —— 一键跑。
#
#   ./run.sh build   # 生成空间定义 + 变体(参数真源 → space/ + variants/)
#   ./run.sh budget  # 热预算与判据期望值(外部算式)
#   ./run.sh check   # 生成物与源文件一致(重生成再逐字节比对)
#   ./run.sh run     # 内核实跑:每个变体 × 每条判据 ⇒ 判定记录(四槽)+ 与预算对照
#   ./run.sh all     # build + budget + run
#
# 依赖:
#   - 内核 kernel-rs/target/release/simspace-kernel
#   - python3(只有测量/生成/对照脚本用;实现树里仍是 Rust —— ADR-0040)
#
# ⚠ 纪律:实现树里**不许有 Python**(docs/design/selfcheck.py 的常设检查)⇒ 这里只用 bash + 既有工具。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(dirname "$HERE")"
ROOT="$(cd "$APP/../.." && pwd)"
KERNEL="$ROOT/kernel-rs/target/release/simspace-kernel"
V="$APP/variants"
OUT="$APP/run/out"
SPACE="$APP/space/lab-thermal.json"

MODE="${1:-all}"
mkdir -p "$OUT"

need_kernel() {
  if [[ ! -x "$KERNEL" ]]; then
    echo "找不到内核:$KERNEL" >&2
    echo "先编:cargo build --release --manifest-path kernel-rs/Cargo.toml" >&2
    exit 2
  fi
}

build() {
  (cd "$APP" && python3 tools/build_space.py)
}

budget() {
  (cd "$APP" && python3 tools/budget.py)
}

check() {
  (cd "$APP" && python3 tools/build_space.py --check)
  (cd "$APP" && python3 tools/budget.py --check)
}

# 内核实跑:每个变体 × 每条判据 ⇒ 四槽判定记录;并与**外部算式**逐条对照
run_all() {
  need_kernel
  python3 - "$SPACE" "$V" "$OUT" "$KERNEL" "$APP" <<'PY'
import json, subprocess, sys, pathlib

space_path, vdir, outdir, kernel, app = sys.argv[1:6]
space = json.load(open(space_path, encoding="utf-8"))
out = pathlib.Path(outdir)
out.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(pathlib.Path(app) / "tools"))
import budget  # noqa: E402  外部算式(唯一一份)

TOL = budget.TOL


def owners_of(qname, mode):
    """某个量(名 + 归属模式)的作用对象集合 —— 判据只对这些对象出记录。"""
    ids = []
    for m in space["members"]:
        for vname, v in (m.get("vars") or {}).items():
            if vname != qname:
                continue
            own = v.get("owner") or {}
            if mode == "pair" and own.get("pair"):
                ids.append(own.get("id"))
    for a in space.get("attributes", []):
        if a.get("name") != qname:
            continue
        own = a.get("owner") or {}
        if mode == "pair" and own.get("pair"):
            ids.append(own.get("id"))
    return sorted(set(x for x in ids if x))


params = budget.load_params()
variants = sorted(p for p in pathlib.Path(vdir).glob("*.json") if p.name != "index.json")
summary = {}
mismatches = []

for vp in variants:
    vid = vp.stem
    overlay_all = json.load(open(vp, encoding="utf-8"))
    vparams = {k: v for k, v in overlay_all.items() if not k.startswith("_")}
    paths = {k: v for k, v in budget.VARIANTS[vid].items() if not k.startswith("_")}
    pv = budget.overlay_params(params, paths)
    expected = {}
    for row in budget.expectations(pv, vid)["criteria"]:
        expected[(row["criterion"], row["target"])] = row

    for c in space.get("criteria", []):
        reads = c.get("reads", [])
        if not reads:
            continue
        r = reads[0]
        targets = owners_of(r["name"], r["mode"])
        if not targets:
            continue
        req = {
            "space_id": "lab-thermal",
            "definition": space,
            "steps": params["run"]["steps"],
            "params": vparams,
            "judge": {"criterion": c["id"], "targets": targets},
            "probes": ["state_records"],
        }
        rq = out / ("%s.%s.request.json" % (vid, c["id"]))
        rq.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([kernel, "--request", str(rq), "--envelope"],
                              capture_output=True, text=True)
        try:
            env = json.loads(proc.stdout)
        except Exception:
            env = {"status": "invalid", "error": {"reason": proc.stderr[:300]}}
        recs = env.get("records") or []
        conc = {}
        for rec in recs:
            conc[rec.get("conclusion")] = conc.get(rec.get("conclusion"), 0) + 1

        # —— 与外部算式逐条对照(值 + 结论)——
        rows = []
        for rec in recs:
            w = rec.get("witness") or {}
            target = w.get("target")
            key = (c["id"], target)
            exp = expected.get(key)
            row = {"target": target, "conclusion": rec.get("conclusion"),
                   "value": w.get("value"), "margin": w.get("margin"),
                   "expected_value": None, "diff": None, "expected_conclusion": None,
                   "match": None, "note": w.get("note")}
            if exp is not None:
                row["expected_value"] = exp["value"]
                row["expected_conclusion"] = exp["conclusion"]
                diff = abs(float(w.get("value")) - float(exp["value"]))
                row["diff"] = diff
                row["match"] = (diff <= TOL) and (rec.get("conclusion") == exp["conclusion"])
            rows.append(row)
            if row["match"] is False:
                mismatches.append({
                    "variant": vid, "criterion": c["id"], "target": target,
                    "kernel_value": row["value"], "budget_value": row["expected_value"],
                    "diff": row["diff"],
                    "kernel_conclusion": row["conclusion"],
                    "budget_conclusion": row["expected_conclusion"],
                })
        missing = [k for k in expected if k[0] == c["id"] and k[1] not in
                   {r["target"] for r in rows}]
        for key in missing:
            mismatches.append({
                "variant": vid, "criterion": c["id"], "target": key[1],
                "kernel_value": None, "budget_value": expected[key]["value"],
                "diff": None, "kernel_conclusion": "缺记录",
                "budget_conclusion": expected[key]["conclusion"],
            })

        key = (vid, c["id"])
        summary[key] = {
            "exit_code": env.get("exit_code"),
            "status": env.get("status"),
            "records": len(recs),
            "conclusions": conc,
            "error": (env.get("error") or {}).get("reason"),
            "failures": [f.get("code") for f in ((env.get("summary") or {}).get("failures") or [])],
            "four_slots": sorted((recs[0].keys())) if recs else [],
            "compare": rows,
        }
        (out / ("%s.%s.envelope.json" % (vid, c["id"]))).write_text(
            json.dumps(env, ensure_ascii=False, indent=1), encoding="utf-8")

# —— 汇总 ——
all_records = sum(v["records"] for v in summary.values())
all_failures = sum(len(v["failures"]) for v in summary.values())
concl = {}
for v in summary.values():
    for k, n in v["conclusions"].items():
        concl[k] = concl.get(k, 0) + n
report = {
    "date": params["meta"]["date"],
    "variants": len(variants),
    "criteria": len({c for (_v, c) in summary}),
    "runs": len(summary),
    "records": all_records,
    "conclusion_counts": concl,
    "failures": all_failures,
    "tolerance": TOL,
    "mismatches": mismatches,
    "items": {"%s/%s" % k: v for k, v in summary.items()},
}
(out / "kernel-run-summary.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

print("%-18s %-22s %-6s %-6s %-28s %s" % ("变体", "判据", "退出码", "记录", "结论", "与预算对照"))
for (vid, cid), v in sorted(summary.items()):
    bad = sum(1 for r in v["compare"] if r["match"] is False)
    miss = sum(1 for r in v["compare"] if r["match"] is None)
    print("%-18s %-22s %-6s %-6s %-28s %s" % (
        vid, cid, v["exit_code"], v["records"],
        json.dumps(v["conclusions"], ensure_ascii=False),
        ("全部一致" if bad == 0 and miss == 0 else "不一致 %d 条 / 无对照 %d 条" % (bad, miss))))
print("\n共 %d 次内核实跑 · %d 条判定记录 · 失败项 %d · 与预算不一致 %d 条(容差 %g)"
      % (len(summary), all_records, all_failures, len(mismatches), TOL))
if mismatches:
    print("\n口径差异(如实列出):")
    for m in mismatches:
        print("  %s / %s / %s:内核 %s(%s) vs 预算 %s(%s) 差 %s"
              % (m["variant"], m["criterion"], m["target"], m["kernel_value"],
                 m["kernel_conclusion"], m["budget_value"], m["budget_conclusion"], m["diff"]))
bad_runs = [k for k, v in summary.items() if v["error"] or v["failures"]]
if bad_runs:
    print("\n有失败项:", bad_runs)
    sys.exit(1)
if mismatches:
    sys.exit(1)
PY
}

case "$MODE" in
  build) build ;;
  budget) budget ;;
  check) check ;;
  run) run_all ;;
  all) build; echo; budget; echo; run_all ;;
  *) echo "用法:$0 [build|budget|check|run|all]" >&2; exit 2 ;;
esac
