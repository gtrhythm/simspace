#!/usr/bin/env bash
# 轨道C · GCode 闭环等价机检(task-31;纲领 docs/design/multi-granularity-push.md §1 轨道C)。
#
# 链:编译 → 内核运行(签发)→ 验签 → 反向导出(+逐路径对账 + 签发出处)→ 再编译 → 再运行 → 往返等价对账。
# 另断言:登记表 gcode 逐成员行 · g1-gcode-check.sh 全绿 · selfcheck 全绿。
#
# 用法:apps/laser-engraver/tools/gcode-roundtrip-check.sh [--work <工作目录>]
# 退出码:0 = 全绿。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(dirname "$HERE")"
ROOT="$(cd "$APP/../.." && pwd)"
BIN="$ROOT/kernel-rs/target/release"
WORK="${1:-}"
WORK="${WORK#--work=}"
if [[ "$WORK" == "" || "$WORK" == "--work" ]]; then
  WORK="$(mktemp -d /tmp/gcode-roundtrip.XXXXXX)"
fi
mkdir -p "$WORK"

pass=0; fail=0
ok()  { echo "PASS  $1"; pass=$((pass+1)); }
bad() { echo "FAIL  $1"; fail=$((fail+1)); }
need() { [[ -x "$1" ]] || { echo "找不到可执行:$1(先 cargo build --release --manifest-path kernel-rs/Cargo.toml)"; exit 2; } }

for b in simspace-kernel laser_export gcode_export kernel_verify registry; do need "$BIN/$b"; done

GCODE_IN="$APP/tools/fixtures/g1-square.gcode"

echo "== 轨道C · GCode 闭环等价机检(work = $WORK)=="

# ---- 编译 → 内核运行(签发)→ 验签 -------------------------------------------
"$BIN/laser_export" --out "$WORK/base.request.json" --steps 30000 \
                    --criterion err_decomp --targets head_x,head_y,head_z,head_a >/dev/null
"$BIN/gcode_export" --compile "$GCODE_IN" --request "$WORK/base.request.json" \
                    --request-out "$WORK/req1.json" >/dev/null
"$BIN/simspace-kernel" --request "$WORK/req1.json" --envelope > "$WORK/env1.json"
if "$BIN/kernel_verify" "$WORK/env1.json" >/dev/null; then
  ok "A1. 内核签发:run1 信封 kernel_verify 验签通过(ADR-0053)"
else
  bad "A1. run1 信封验签"
fi

# ---- 反向导出:逐路径对账 + 出处带签发值 --------------------------------------
if "$BIN/gcode_export" --envelope "$WORK/env1.json" --definition "$WORK/req1.json" \
     --out "$WORK/rev1.gcode" --reconcile "$GCODE_IN" --report "$WORK/rev1.report.json"; then
  ok "A2. 反向导出 + 逐路径对账(容差 = 细分步 q,逐轴)"
else
  bad "A2. 反向导出 + 对账"
fi
ISSUED_IN_GCODE="$(grep -o '"kernel_issued":"[0-9a-f]*"' "$WORK/rev1.gcode" | head -1 | cut -d'"' -f4)"
ISSUED_IN_ENV="$(grep -o '"kernel_issued": "[0-9a-f]*"' "$WORK/env1.json" | head -1 | cut -d'"' -f4)"
STATUS_IN_GCODE="$(grep -o '"kernel_issued_status":"issued-by-kernel-run[^"]*"' "$WORK/rev1.gcode" | head -1)"
if [[ -n "$ISSUED_IN_GCODE" && "$ISSUED_IN_GCODE" == "$ISSUED_IN_ENV" && -n "$STATUS_IN_GCODE" ]]; then
  ok "A3. 出处链:导出 GCode provenance 携带内核签发值(与信封一致)+ issued 状态标记"
else
  bad "A3. 出处链(gcode=$ISSUED_IN_GCODE env=$ISSUED_IN_ENV status=$STATUS_IN_GCODE)"
fi

# 无签发值 ⇒ 显式"非内核运行产物"标记
python3 - "$WORK/env1.json" "$WORK/env_noissue.json" <<'PY'
import json,sys
d=json.load(open(sys.argv[1])); d.pop('kernel_issued',None)
open(sys.argv[2],'w').write(json.dumps(d))
PY
"$BIN/gcode_export" --envelope "$WORK/env_noissue.json" --definition "$WORK/req1.json" \
                    --out "$WORK/rev_noissue.gcode" >/dev/null
if grep -q '"kernel_issued_status":"absent ⇒ 非内核运行产物' "$WORK/rev_noissue.gcode" \
   && grep -q '"kernel_issued":null' "$WORK/rev_noissue.gcode"; then
  ok "A4. 无签发值 ⇒ 显式标记『非内核运行产物』(kernel_issued=null + absent 状态)"
else
  bad "A4. 无签发值标记"
fi

# ---- 再编译 → 再运行 → 往返等价 ----------------------------------------------
"$BIN/gcode_export" --compile "$WORK/rev1.gcode" --request "$WORK/base.request.json" \
                    --request-out "$WORK/req2.json" >/dev/null
"$BIN/simspace-kernel" --request "$WORK/req2.json" --envelope > "$WORK/env2.json"
if "$BIN/kernel_verify" "$WORK/env2.json" >/dev/null; then
  ok "B1. run2 信封验签通过"
else
  bad "B1. run2 信封验签"
fi
if "$BIN/gcode_export" --roundtrip "$WORK/env1.json" "$WORK/env2.json" \
     --definition "$WORK/req1.json" --report "$WORK/roundtrip.report.json"; then
  MAXERR="$(grep -o '"max_path_error_m": [0-9.e-]*' "$WORK/roundtrip.report.json" | head -1 | awk '{print $2}')"
  MAXDEV="$(grep -o '"judgement_max_numeric_dev": [0-9.e-]*' "$WORK/roundtrip.report.json" | head -1 | awk '{print $2}')"
  ok "B2. 往返等价:逐路径位置误差 ≤1 细分步 + 开光区间一致 + 判定记录逐字段相同(路径最大偏差 ${MAXERR:-?} m · 判定数值最大偏差 ${MAXDEV:-?} m)"
else
  bad "B2. 往返等价"
fi

# ---- 登记表 gcode 逐成员行(生成 + 断言)-------------------------------------
P9_SKIP_SELFCHECK=1 bash "$ROOT/tools/registry/check_registry.sh" > "$WORK/registry.log" 2>&1 || true
REG="$ROOT/artifacts/laser-engraver/projection-registry.json"
python3 - "$REG" > "$WORK/gcode_rows.log" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
ents={ (e['member_id']):e for e in d['entries'] if e.get('target')=='gcode' }
motion=['axis_x','axis_y','axis_z','axis_a','head']
others=['frame','bench','camera','projector','cal_target','workpiece']
problems=[]
for m in motion:
    e=ents.get(m)
    if e is None: problems.append(f"{m}: 缺 gcode 行"); continue
    if e.get('decision')!='yes': problems.append(f"{m}: decision={e.get('decision')} ≠ yes")
    spec=e.get('export_spec') or {}
    if spec.get('mode')!='toolpath': problems.append(f"{m}: mode={spec.get('mode')} ≠ toolpath")
    if 'le.gcode_motion' not in (spec.get('mapping') or ''): problems.append(f"{m}: mapping 未引 le.gcode_motion")
    if '往返' not in json.dumps(e.get('verification') or {},ensure_ascii=False) and '往返' not in (spec.get('verification') or {}).get('assert',''):
        problems.append(f"{m}: verification 未引往返等价实测数")
for m in others:
    e=ents.get(m)
    if e is None: problems.append(f"{m}: 缺 gcode 行"); continue
    if e.get('decision')!='no': problems.append(f"{m}: decision={e.get('decision')} ≠ no")
    if e.get('rationale',{}).get('code')!='represented-by-other-member':
        problems.append(f"{m}: rationale={e.get('rationale',{}).get('code')} ≠ represented-by-other-member")
if problems:
    print("FAIL " + "; ".join(problems)); sys.exit(1)
print(f"PASS gcode 逐成员行:运动链 {len(motion)} 行 yes/toolpath/le.gcode_motion/往返实测 · 其余 {len(others)} 行 no/represented-by-other-member")
PY
if [[ "$(cat "$WORK/gcode_rows.log")" == PASS* ]]; then
  ok "C1. 登记表 gcode 逐成员行断言($(cat "$WORK/gcode_rows.log" | cut -d' ' -f2-))"
else
  bad "C1. 登记表 gcode 行:$(cat "$WORK/gcode_rows.log")"
fi

# ---- 既有闸门:g1 机检 · 判定链不变 · selfcheck --------------------------------
if bash "$APP/tools/g1-gcode-check.sh" --work "$WORK/g1" > "$WORK/g1.log" 2>&1; then
  ok "D1. g1-gcode-check.sh 全绿(含判定链不变 ④)"
else
  bad "D1. g1-gcode-check.sh(见 $WORK/g1.log)"
fi
if python3 "$ROOT/docs/design/selfcheck.py" > "$WORK/selfcheck.log" 2>&1; then
  ok "D2. selfcheck 全绿($(tail -2 "$WORK/selfcheck.log" | head -1))"
else
  bad "D2. selfcheck(见 $WORK/selfcheck.log)"
fi

echo "== 结果:$pass 过 / $fail 红;产物与报告在 $WORK =="
[[ $fail -eq 0 ]]
