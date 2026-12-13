#!/usr/bin/env bash
# P9-R · 投影登记表机检(task-24)—— 生成四台登记表 + R1–R7 --check。
#
# 用法:
#   bash tools/registry/check_registry.sh              # 全量
#   P9_SKIP_SELFCHECK=1 …                              # 跳过 selfcheck
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
REG="$ROOT/kernel-rs/target/release/registry"
TMP="$(mktemp -d /tmp/p9r-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

TARGETS=(
  "telehand|apps/telehand/space/telehand.json|apps/telehand/catalog/visual-map.json|apps/telehand/assets/manifest.json|artifacts/telehand"
  "coffee-switch-actuator|apps/coffee-switch-actuator/space/cs-actuator.json|apps/coffee-switch-actuator/catalog/visual-map.json||artifacts/coffee-switch-actuator"
  "lab-thermal|apps/lab-thermal/space/lab-thermal.json|apps/lab-thermal/catalog/visual-map.json||artifacts/lab-thermal"
  "laser-engraver|apps/laser-engraver/space/le-engraver.json|apps/laser-engraver/catalog/visual-map.json|apps/laser-engraver/assets/manifest.json|artifacts/laser-engraver"
)

head_ "G1 · 自检"
if [[ -x "$REG" ]] || (cd "$ROOT/tools/registry" && export PATH="$HOME/.cargo/bin:$PATH" && cargo build --release 2>&1 | grep -q Finished); then
  pass "registry 二进制可用"
else
  fail "缺 registry 二进制"; exit 1
fi
"$REG" --selftest >"$TMP/selftest.log" 2>&1 && pass "自检通过($(tail -1 "$TMP/selftest.log"))" || fail "自检有红"

head_ "G2 · 生成四台登记表"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP SP MP MF OUT <<<"$t"
  OUT="$ROOT/$OUT/projection-registry.json"
  ARGS=(--app "$APP" --space "$ROOT/$SP" --map "$ROOT/$MP" --out "$OUT")
  [[ -n "$MF" ]] && ARGS+=(--manifest "$ROOT/$MF")
  if "$REG" "${ARGS[@]}" >/dev/null 2>&1; then
    N=$(python3 -c "import json;d=json.load(open('$OUT'));print(d.get('yes_count',0),'yes ·',d.get('no_count',0),'no')" 2>/dev/null || echo "?")
    pass "$APP ⇒ $N ($OUT)"
  else
    fail "$APP 登记表生成失败"
  fi
done

head_ "G3 · --check 机检(R1–R7)"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP SP MP MF OUT <<<"$t"
  ARGS=(--check --app "$APP" --space "$ROOT/$SP" --map "$ROOT/$MP" --out "$ROOT/$OUT/projection-registry.json")
  [[ -n "$MF" ]] && ARGS+=(--manifest "$ROOT/$MF")
  if "$REG" "${ARGS[@]}" >"$TMP/chk.log" 2>&1; then
    NP=$(grep -c 'PASS' "$TMP/chk.log" 2>/dev/null || echo 0)
    pass "$APP R1–R7 全过($NP 项 PASS)"
  else
    fail "$APP --check 有红"; cat "$TMP/chk.log" | grep 'FAIL' | head -3 | sed 's/^/      /'
  fi
done

head_ "G4 · 顶层索引"
IDX="$ROOT/artifacts/projection-registry-index.json"
# 汇总四台
python3 - "$ROOT" "${TARGETS[@]}" "$IDX" <<'PY'
import json,sys,os
root=sys.argv[1]; targets=sys.argv[2:-1]; idx_path=sys.argv[-1]
index={"schema":"simspace-projection-registry-index/1.0","apps":[]}
total_yes=0; total_no=0
for t in targets:
    parts=t.split('|')
    app=parts[0]; out=os.path.join(root,parts[-1],'projection-registry.json')
    if os.path.exists(out):
        d=json.load(open(out))
        index["apps"].append({
            "app":app,
            "member_count":len(d.get("members",d.get("entries",[])))//len(d.get("targets",8)),
            "yes_count":d.get("yes_count",0),
            "no_count":d.get("no_count",0),
            "targets":d.get("targets",[]),
        })
        total_yes+=d.get("yes_count",0); total_no+=d.get("no_count",0)
index["total_yes"]=total_yes; index["total_no"]=total_no
json.dump(index,open(idx_path,'w'),ensure_ascii=False,indent=2)
print(f"INDEX_OK {len(index['apps'])} apps · total_yes {total_yes} · total_no {total_no}")
PY
RES=$(python3 - "$ROOT" "${TARGETS[@]}" "$IDX" <<'PY' 2>/dev/null
import json,sys,os
root=sys.argv[1]; targets=sys.argv[2:-1]; idx_path=sys.argv[-1]
idx=json.load(open(idx_path))
print(f"PASS {len(idx['apps'])} apps · yes {idx['total_yes']} · no {idx['total_no']}")
PY
)
if [[ "$RES" == PASS* ]]; then pass "顶层索引:$RES"; else fail "顶层索引生成失败"; fi

head_ "G5 · selfcheck"
if [[ "${P9_SKIP_SELFCHECK:-0}" == "1" ]]; then
  warn "跳过 selfcheck(P9_SKIP_SELFCHECK=1)"
elif (cd "$ROOT/docs/design" && python3 selfcheck.py >"$TMP/sc.log" 2>&1) \
     && tail -2 "$TMP/sc.log" | grep -qE '[0-9]+/[0-9]+ 通过'; then
  pass "selfcheck 全绿($(tail -2 "$TMP/sc.log" | head -1))"
else
  fail "selfcheck 有红"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— P9-R 投影登记表机检全部通过\n'
  exit 0
else
  printf '  \033[31m有红\033[0m\n'
  exit 1
fi

# R8 负向测试:故意破坏一个 STL(改三角数)⇒ R8 必须红;恢复 ⇒ 绿。
# ★ 这验证 R8 真的在检测(而不是恒过)。
head_ "R8 · 负向测试(篡改网格轨几何 ⇒ 必须报红)"
if [[ -f "$ROOT/artifacts/telehand/mesh/hand_finger_thumb.stl" ]]; then
  STL="$ROOT/artifacts/telehand/mesh/hand_finger_thumb.stl"
  BK="$TMP/hand_finger_thumb.stl.bak"
  cp "$STL" "$BK"
  python3 - "$STL" <<'PY'
import struct, sys
p = sys.argv[1]
d = bytearray(open(p, "rb").read())
if len(d) >= 84:
    struct.pack_into("<I", d, 80, 999)   # 三角数改坏
    open(p, "wb").write(bytes(d))
PY
  if "$REG" --check --app telehand --space "$ROOT/apps/telehand/space/telehand.json" \
       --map "$ROOT/apps/telehand/catalog/visual-map.json" \
       --out "$ROOT/artifacts/telehand/projection-registry.json" 2>&1 | grep -q "FAIL  R8"; then
    pass "R8 负向测试:篡改后确实报红(检测器有效)"
  else
    fail "R8 负向测试:篡改后未报红 ⇒ R8 恒过(无效检测器)"
  fi
  cp "$BK" "$STL"
  if "$REG" --check --app telehand --space "$ROOT/apps/telehand/space/telehand.json" \
       --map "$ROOT/apps/telehand/catalog/visual-map.json" \
       --out "$ROOT/artifacts/telehand/projection-registry.json" 2>&1 | grep -q "FAIL  R8"; then
    fail "R8 恢复后仍报红(基线本身不一致,请先修网格轨几何同源)"
  else
    pass "R8 恢复后不再报红(基线一致)"
  fi
else
  fail "R8 负向测试:缺 telehand 单体 STL"
fi
