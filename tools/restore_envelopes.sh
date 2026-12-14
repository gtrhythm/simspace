#!/bin/bash
# restore_envelopes.sh —— 按 request **确定性重跑**,重新生成 run/out/<name>.envelope.json
#
# ★ 为什么需要:envelope 是**判据结论的载体**(总闸多条门禁要读:frame_store / l3_contact /
#   selected_variant / fidelity_guard / physical_closure / run_reproducible),
#   但它是**派生件**(体积大 ⇒ 不进 git)⇒ 被清理掉后靠本脚本重建。
#   命名规律:request 名去掉 .request.json ⇒ + .envelope.json(与历史产物一致)。
# ★ 确定性:同一 request + 同一空间 ⇒ 同一信封 ⇒ 重建等价于"重跑仿真"。
set -u
cd "$(dirname "$0")/.."
ROOT=$(pwd)
K="$ROOT/kernel-rs/target/release/simspace-kernel"
[ -x "$K" ] || { echo "ERROR:找不到 $K ⇒ 先 cargo build --release"; exit 2; }

only="${1:-}"
ok=0; fail=0
for app in laser-engraver telehand lab-thermal coffee-switch-actuator; do
  [ -z "$only" ] || [ "$only" = "$app" ] || continue
  for req in "$ROOT/apps/$app/run/out/"*.request.json; do
    [ -e "$req" ] || continue
    base=$(basename "$req" .request.json)
    out="$ROOT/apps/$app/run/out/${base}.envelope.json"
    echo "== $app :: $base"
    "$K" --request "$req" --envelope > "$out.tmp" 2>"$out.err"
    if python3 - "$out.tmp" "$out" <<'PY'
import json, sys
s = open(sys.argv[1], encoding="utf-8").read()
i = s.find("{")
if i < 0:
    raise SystemExit("no json in output")
doc = json.loads(s[i:])
json.dump(doc, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
PY
    then ok=$((ok+1)); rm -f "$out.tmp" "$out.err"
    else fail=$((fail+1)); echo "!! 失败 $req"; fi
  done
done
echo "RESTORE_DONE ok=$ok fail=$fail"
[ "$fail" = 0 ]
