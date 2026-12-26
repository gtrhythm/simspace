#!/usr/bin/env bash
# 推车母例(push-cart)—— 真物理 + 可证伪期望 + 仲裁归因。
#
# 用法:
#   bash apps/benchmark/experiments/push-cart/run.sh            # 全跑(物理 + 仲裁)
#   bash apps/benchmark/experiments/push-cart/run.sh physics   # 只跑物理(逐工况 × 逐判据)
#   bash apps/benchmark/experiments/push-cart/run.sh arbitration
#
# 出口码:0 = 全绿 · 1 = 有红(期望不成立 / 物理与解析解不一致)
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../../../.." && pwd)"
KERNEL="$ROOT/kernel-rs/target/release/simspace-kernel"
SPACE="$HERE/cart.space.json"
VARIANTS="$HERE/variants"
OUT="$HERE/out"
MODE="${1:-all}"

if [ ! -x "$KERNEL" ]; then
  echo "缺内核二进制:$KERNEL(先 cargo build --release)" >&2
  exit 2
fi
mkdir -p "$OUT"

python3 - "$SPACE" "$VARIANTS" "$OUT" "$KERNEL" <<'PY'
import json, os, subprocess, sys
space_path, vdir, outdir, kernel = sys.argv[1:5]
space = json.load(open(space_path, encoding="utf-8"))
criteria = space.get("criteria") or []
variants = sorted(f for f in os.listdir(vdir) if f.endswith(".json"))
rows = []
for vf in variants:
    vid = vf[:-5]
    overlay = json.load(open(os.path.join(vdir, vf), encoding="utf-8"))
    params = {k: v for k, v in overlay.items() if not k.startswith("_")}
    for c in criteria:
        reads = c.get("reads") or []
        if not reads:
            continue
        req = {"space_id": "push-cart", "definition": space, "steps": 100, "dt": 0.01,
               "params": params, "judge": {"criterion": c["id"], "targets": ["cart_0"]}}
        rq = os.path.join(outdir, "%s.%s.request.json" % (vid, c["id"]))
        with open(rq, "w", encoding="utf-8") as fh:
            json.dump(req, fh, ensure_ascii=False)
        proc = subprocess.run([kernel, "--request", rq, "--envelope"],
                              capture_output=True, text=True)
        try:
            env = json.loads(proc.stdout)
        except Exception:
            env = {"status": "invalid", "records": []}
        recs = env.get("records") or []
        if recs:
            w = recs[0].get("witness") or {}
            rows.append((vid, c["id"], recs[0].get("conclusion"),
                         w.get("quantity"), w.get("value"), w.get("threshold")))
        else:
            rows.append((vid, c["id"], "判不了", None, None, None))
print("== 推车母例 · 物理(逐工况 × 逐判据)==")
print("%-13s %-18s %-8s %-16s %-12s %s" % ("变体", "判据", "结论", "量", "值", "阈值"))
for r in rows:
    val = ("%.6g" % r[4]) if isinstance(r[4], (int, float)) else "—"
    thr = ("%.6g" % r[5]) if isinstance(r[5], (int, float)) else "—"
    print("%-13s %-18s %-8s %-16s %-12s %s" % (r[0], r[1], r[2], r[3] or "—", val, thr))
summary = {"schema": "simspace-push-cart-summary/1.0", "rows": [
    {"variant": r[0], "criterion": r[1], "conclusion": r[2],
     "quantity": r[3], "value": r[4], "threshold": r[5]} for r in rows]}
with open(os.path.join(outdir, "physics-summary.json"), "w", encoding="utf-8") as fh:
    json.dump(summary, fh, ensure_ascii=False, indent=1, sort_keys=True)
    fh.write("\n")
PY

if [ "$MODE" = "physics" ]; then
  exit 0
fi

echo
python3 "$ROOT/tools/validate/check_motion_expectations.py" \
  --space "$SPACE" \
  --expectations "$HERE/cart.expectations.json" \
  --variants-dir "$VARIANTS" \
  --out-dir "$OUT" \
  --app-dir "$HERE" \
  --steps 100
rc=$?
echo
echo "报告:$OUT/expectations-report.md"
exit $rc
