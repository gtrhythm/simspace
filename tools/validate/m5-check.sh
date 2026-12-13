#!/usr/bin/env bash
# M5 · 装配层级变换 机检(task-41)
#
# ① 重生成 telehand 装配(mesh-export:挂接树求值 + csg-tree.json 局部变换表)
# ② step_assembly.py:世界烘焙 ⇒ 局部几何 + 层级 Location(XCAF 真装配,NAUO)
# ③ m5_check.py:外部 OCCT 判据 7 条(层级数/局部变换/父动子随含落盘/颜色/可测量/世界位姿复算)
# ④ 回归:既有 p3-check.sh(装配轨 S1–S7 + 全量)与 selfcheck.py 不回归
#
# 用法: bash tools/validate/m5-check.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MESH="$ROOT/kernel-rs/target/release/mesh-export"
fail=0

say()  { printf '%s\n' "$*"; }
pass() { printf '[PASS] %s\n' "$*"; }
fail_(){ printf '[FAIL] %s\n' "$*"; fail=1; }

# ---- ① 重生成(与 p3-check 同参;位姿取 Run 快照 step 1)----
if [[ ! -x "$MESH" ]]; then
  say "[BUILD] mesh-export 不在位,现编"
  (cd "$ROOT/tools/mesh-export" && cargo build --release)
fi
for APP in telehand lab-thermal laser-engraver; do
  SP="$ROOT/apps/$APP/space/$APP.json"
  if [[ ! -f "$SP" ]]; then
    # ★ 空间文件名未必等于 app 名(如 laser-engraver ⇒ le-engraver.json)⇒ 退而求其次:
    #   取该目录下**成员最多**的 .json(最像主空间);仍找不到 ⇒ **显式报红**(不许静默跳过)
    SP=$(python3 - "$ROOT/apps/$APP/space" <<'PY'
import json, os, sys
d = sys.argv[1]
best, bn = "", -1
for f in sorted(os.listdir(d)):
    if not f.endswith(".json"):
        continue
    try:
        j = json.load(open(os.path.join(d, f), encoding="utf-8"))
        n = len(j.get("members", []))
    except Exception:
        continue
    if n > bn:
        best, bn = os.path.join(d, f), n
print(best if bn > 0 else "")
PY
)
    if [[ -z "$SP" ]]; then
      fail_ "[$APP] 找不到空间定义(apps/$APP/space/*.json)—— 不许静默跳过"
      continue
    fi
    say "[$APP] 空间定义取 $SP"
  fi
  MAP="$ROOT/apps/$APP/catalog/visual-map.json"
  [[ -f "$MAP" ]] || continue
  SHA_BEFORE=$(sha256sum "$SP" | cut -d' ' -f1)
  ENVELOPE_ARG=()
  [[ -f "$ROOT/apps/$APP/run/out/pose-snapshots.envelope.json" ]] \
    && ENVELOPE_ARG=(--envelope "$ROOT/apps/$APP/run/out/pose-snapshots.envelope.json")
  "$MESH" --space "$SP" \
          --out "$ROOT/artifacts/$APP/mesh" \
          --map "$MAP" \
          --assembly-out "$ROOT/artifacts/$APP" \
          "${ENVELOPE_ARG[@]}" \
          > /tmp/m5-mesh-$APP.log 2>&1 \
    && pass "[$APP] mesh-export 装配重生成(csg-tree.json 含逐成员局部变换表)" \
    || fail_ "[$APP] mesh-export 重生成失败(见 /tmp/m5-mesh-$APP.log)"
  SHA_AFTER=$(sha256sum "$SP" | cut -d' ' -f1)
  [[ "$SHA_BEFORE" == "$SHA_AFTER" ]] \
    && pass "[$APP] 投影只读(空间定义字节不变)" \
    || fail_ "[$APP] 空间定义被写!(字节变了)"

  # ---- 真装配 STEP ----
  python3 "$ROOT/tools/validate/step_assembly.py" \
      "$ROOT/artifacts/$APP/assembly.step" \
      "$ROOT/artifacts/$APP/csg-tree.json" \
      "$ROOT/artifacts/$APP/assembly-tree.step" \
      "$ROOT/artifacts/$APP/assembly-tree.uncovered.json" \
      > /tmp/m5-assembly-$APP.log 2>&1 \
    && pass "[$APP] step_assembly:层级装配 STEP 写出(NAUO + 局部 Location)" \
    || fail_ "[$APP] step_assembly 失败(见 /tmp/m5-assembly-$APP.log)"

  # ---- 外部 OCCT 门禁(7 条)----
  if python3 "$ROOT/tools/validate/m5_check.py" \
       "$ROOT/artifacts/$APP/assembly-tree.step" \
       "$ROOT/artifacts/$APP/csg-tree.json" > /tmp/m5-gates-$APP.log 2>&1; then
    pass "[$APP] M5 门禁 7/7(外部 OCCT 判据)"
  else
    fail_ "[$APP] M5 门禁有红(见 /tmp/m5-gates-$APP.log)"
    grep -E "^\[FAIL\]" /tmp/m5-gates-$APP.log | head -3
  fi
done

# ---- ③b M8b · 紧固件清单 + 装配顺序 + 爆炸图(G8/G9/G10;三台)----
# ---- ③b M8b · 紧固件清单 + 装配顺序 + 爆炸图(G8/G8b/G9/G10;四台)----
declare -A APP_SPACE=( [telehand]="apps/telehand/space/telehand.json" \
                       [lab-thermal]="apps/lab-thermal/space/lab-thermal.json" \
                       [laser-engraver]="apps/laser-engraver/space/le-engraver.json" \
                       [coffee-switch-actuator]="apps/coffee-switch-actuator/space/cs-actuator.json" )
declare -A APP_TREE=( [telehand]="artifacts/telehand/csg-tree.json" \
                      [lab-thermal]="artifacts/lab-thermal/csg-tree.json" \
                      [laser-engraver]="artifacts/laser-engraver/csg-tree.json" \
                      [coffee-switch-actuator]="artifacts/coffee-switch-actuator/csg-tree.json" )
declare -A APP_STEP=( [telehand]="artifacts/telehand/assembly-tree.step" \
                      [lab-thermal]="artifacts/lab-thermal/assembly-tree.step" \
                      [laser-engraver]="artifacts/laser-engraver/assembly-tree.step" \
                      [coffee-switch-actuator]="artifacts/coffee-switch-actuator/assembly-tree.step" )
for APP in telehand lab-thermal laser-engraver coffee-switch-actuator; do
  python3 "$ROOT/tools/package/fastener_decision_table.py" --app "$APP" > /tmp/m8b-dec-$APP.log 2>&1 \
    && pass "M8b 拍板表($APP):fastener_decision.{md,json}" \
    || fail_ "M8b 拍板表($APP)失败(见 /tmp/m8b-dec-$APP.log)"
  python3 "$ROOT/tools/validate/assembly_pack.py" "$ROOT/apps/$APP" \
      "$ROOT/${APP_SPACE[$APP]}" "$ROOT/${APP_TREE[$APP]}" \
      "$ROOT/apps/$APP/manufacturing/assembly" > /tmp/m8b-$APP.log 2>&1 \
    && pass "M8b 生成($APP):fasteners/order/exploded/decision" \
    || fail_ "M8b 生成($APP)失败(见 /tmp/m8b-$APP.log)"
  if timeout 300 python3 "$ROOT/tools/validate/assembly_pack_check.py" \
       "$ROOT/apps/$APP" "$ROOT/${APP_SPACE[$APP]}" "$ROOT/${APP_TREE[$APP]}" \
       "$ROOT/${APP_STEP[$APP]}" "$ROOT/apps/$APP/manufacturing/assembly/exploded.step" \
       > /tmp/m8b-check-$APP.log 2>&1; then
    pass "M8b 门禁 G8/G9/G10($APP)"
  else
    fail_ "M8b 门禁($APP)有红(见 /tmp/m8b-check-$APP.log)"
  fi
done

# ---- ④ 回归 ----
if bash "$ROOT/tools/mesh-export/p3-check.sh" > /tmp/m5-p3.log 2>&1; then
  pass "p3-check.sh 全绿(装配轨既有机检不回归)"
else
  fail_ "p3-check.sh 有红(见 /tmp/m5-p3.log)"
fi
if python3 "$ROOT/docs/design/selfcheck.py" > /tmp/m5-selfcheck.log 2>&1; then
  pass "selfcheck.py 全绿"
else
  fail_ "selfcheck.py 有红(见 /tmp/m5-selfcheck.log)"
fi

if [[ "$fail" == 0 ]]; then say "m5-check: 全绿"; else say "m5-check: 有红"; fi
exit "$fail"
