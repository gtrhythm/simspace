#!/usr/bin/env bash
# TeleHand —— 一键跑。
#
#   ./run.sh build   # 生成空间定义 + 变体(参数真源 → space/ + variants/)
#   ./run.sh budget  # 力学预算与判据(外部算式)
#   ./run.sh check   # 生成物与源文件一致(重生成到临时目录再逐字节比对)
#   ./run.sh run     # 内核实跑:每个变体 × 每条判据 ⇒ 判定记录(四槽)
#   ./run.sh all     # build + budget + run
#
# 依赖:
#   - 内核 kernel-rs/target/release/simspace-kernel
#   - python3(只有测量/生成脚本用;实现树里仍是 Rust —— ADR-0040)
#
# ⚠ 纪律:实现树里**不许有 Python**(docs/design/selfcheck.py 的常设检查)⇒ 这里只用 bash + 既有工具。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(dirname "$HERE")"
ROOT="$(cd "$APP/../.." && pwd)"
KERNEL="$ROOT/kernel-rs/target/release/simspace-kernel"
V="$APP/variants"
OUT="$APP/run/out"
SPACE="$APP/space/telehand.json"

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

# 生成物与源文件一致 ⇒ 重生成到临时目录,逐字节比对
check() {
  (cd "$APP" && python3 tools/build_space.py --check)
  (cd "$APP" && python3 tools/budget.py --check)
}

# 内核实跑:每个变体 × 每条判据
run_all() {
  need_kernel
  python3 - "$SPACE" "$V" "$OUT" "$KERNEL" <<'PY'
import json, subprocess, sys, pathlib
space_path, vdir, outdir, kernel = sys.argv[1:5]
space = json.load(open(space_path, encoding="utf-8"))
out = pathlib.Path(outdir); out.mkdir(parents=True, exist_ok=True)

# 每个判据 ⇒ 拥有该量的那些对(作用对象)
def owners_of(qname, mode):
    out_ids = []
    for m in space["members"]:
        for vname, v in (m.get("vars") or {}).items():
            if vname != qname: continue
            own = v.get("owner") or {}
            if mode == "pair" and own.get("pair"):
                out_ids.append(own.get("id"))
    for a in space.get("attributes", []):
        if a.get("name") != qname: continue
        own = a.get("owner") or {}
        if mode == "pair" and own.get("pair"):
            out_ids.append(own.get("id"))
    return sorted(set(x for x in out_ids if x))

crits = space.get("criteria", [])
# ★ 判据的**作用对象**只取"该变体里这个量真有冻结值"的对
#   （否则会在一堆默认值 0 的对上判 ⇒ 大量假"不成立"）。
sys.path.insert(0, str(pathlib.Path(vdir).parent / "tools"))
import budget  # noqa: E402
params = budget.load_params()
variants = sorted(p for p in pathlib.Path(vdir).glob("*.json") if p.name != "index.json")
summary = {}
for vp in variants:
    vid = vp.stem
    overlay = json.load(open(vp, encoding="utf-8"))
    vparams = {k: v for k, v in overlay.items() if not k.startswith("_")}
    for c in crits:
        reads = c.get("reads", [])
        if not reads: continue
        r = reads[0]
        targets = owners_of(r["name"], r["mode"])
        frozen = budget.frozen_values(params, vid)
        hit = [pid for pid, q in frozen.items() if r["name"] in q]
        if hit:
            targets = [t for t in targets if t in set(hit)] or targets
        if not targets:
            continue
        req = {"space_id": "telehand", "definition": space, "steps": 20,
               "params": vparams, "judge": {"criterion": c["id"], "targets": targets}}
        rq = out / ("%s.%s.request.json" % (vid, c["id"]))
        rq.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([kernel, "--request", str(rq), "--envelope"],
                              capture_output=True, text=True)
        try:
            env = json.loads(proc.stdout)
        except Exception:
            env = {"status": "invalid", "error": {"reason": proc.stderr[:200]}}
        recs = env.get("records") or []
        conc = {}
        for rec in recs:
            conc[rec.get("conclusion")] = conc.get(rec.get("conclusion"), 0) + 1
        key = (vid, c["id"])
        # ★ `criterion_failures`:**由判定记录算出来的"不成立"**(原来 `failures` 只读
        #   envelope.summary.failures ⇒ 恒空 ⇒ app 自己的验收脚本永远看不到判据不成立 ⇒ 假绿)。
        #   注意:`failures` 保持原语义(**运行**失败)不动,新字段单独放判据层面的失败。
        bad_recs = ["%s=%s" % (rec.get("criterion_id") or rec.get("criterion") or "?",
                               rec.get("conclusion"))
                    for rec in recs
                    if not str(rec.get("conclusion") or "").startswith("成立")]
        summary[key] = {
            "exit_code": env.get("exit_code"), "status": env.get("status"),
            "records": len(recs), "conclusions": conc,
            "error": (env.get("error") or {}).get("reason"),
            "failures": [f.get("code") for f in ((env.get("summary") or {}).get("failures") or [])],
            "criterion_failures": bad_recs,
        }
        (out / ("%s.%s.envelope.json" % (vid, c["id"]))).write_text(
            json.dumps(env, ensure_ascii=False, indent=1), encoding="utf-8")

(out / "kernel-run-summary.json").write_text(
    json.dumps({"%s/%s" % k: v for k, v in summary.items()}, ensure_ascii=False, indent=1),
    encoding="utf-8")

print("%-16s %-22s %-8s %-6s %s" % ("变体", "判据", "退出码", "记录", "结论"))
for (vid, cid), v in sorted(summary.items()):
    print("%-16s %-22s %-8s %-6s %s" % (
        vid, cid, v["exit_code"], v["records"],
        json.dumps(v["conclusions"], ensure_ascii=False)))
bad = [k for k, v in summary.items() if v["error"] or v["failures"]]
if bad:
    print("\n有失败项:", bad)
    for k in bad:
        v = summary[k]
        print("  %s/%s -> %s %s" % (k[0], k[1], v["error"], v["failures"]))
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
