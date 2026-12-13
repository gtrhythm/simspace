#!/usr/bin/env bash
# G1 · 反向 GCode 导出器(F_gcode)—— 机检验收脚本。
#
# 依据:docs/design/goal-orchestration.md §3 G1 行 + §2 四条纪律。
#
# 四条验收:
#   ① le_v1 真跑一份 GCode → 物理 → 反向导出 → 与输入逐路径对账(位置容差 ≤ 1 细分步)
#   ② 导出产物带 canonical 出处(定义哈希 + 导出器版本 + 参数;canonical_hash 自校验)
#   ③ (由 docs/design/selfcheck.py 负责;本脚本跑它)
#   ④ 判定记录与不导出时逐字段相同(gcode_export --diff-records)
#
# 用法:apps/laser-engraver/tools/g1-gcode-check.sh [--work <工作目录>]
# 退出码:0 = 全绿;非 0 = 有红。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(dirname "$HERE")"
ROOT="$(cd "$APP/../.." && pwd)"
BIN="$ROOT/kernel-rs/target/release"
WORK="${1:-}"
WORK="${WORK#--work=}"
if [[ "$WORK" == "" || "$WORK" == "--work" ]]; then
  WORK="$(mktemp -d /tmp/g1-gcode-check.XXXXXX)"
fi
mkdir -p "$WORK"

pass=0; fail=0
ok()   { echo "PASS  $1"; pass=$((pass+1)); }
bad()  { echo "FAIL  $1"; fail=$((fail+1)); }
need() { [[ -x "$1" ]] || { echo "找不到可执行:$1(先 cargo build --release --manifest-path kernel-rs/Cargo.toml)"; exit 2; } }

for b in simspace-kernel laser_export gcode_export; do need "$BIN/$b"; done

GCODE_IN="$APP/tools/fixtures/g1-square.gcode"

echo "== G1 · 反向 GCode 导出器机检(work = $WORK)=="

# -- 0. 导出器自测(解析 / 渲染 round-trip / 合成轨迹投影)
if "$BIN/gcode_export" --selftest; then ok "0. gcode_export --selftest"; else bad "0. gcode_export --selftest"; fi

# -- ① 编译输入 GCode → 跑物理 → 反向导出 → 逐路径对账
"$BIN/laser_export" --out "$WORK/base.request.json" --steps 30000 \
                    --criterion err_decomp --targets head_x,head_y,head_z,head_a >/dev/null
"$BIN/gcode_export" --compile "$GCODE_IN" --request "$WORK/base.request.json" \
                    --request-out "$WORK/run.request.json" >/dev/null
"$BIN/simspace-kernel" --request "$WORK/run.request.json" --envelope > "$WORK/run.envelope.json"
if "$BIN/gcode_export" --envelope "$WORK/run.envelope.json" --definition "$WORK/run.request.json" \
     --out "$WORK/reverse.gcode" --reconcile "$GCODE_IN" --report "$WORK/reconcile.json"; then
  ok "1. 逐路径对账(容差 = 细分步 q,逐轴)"
else
  bad "1. 逐路径对账"
fi

# -- ② 出处:定义哈希与 Run 一致;canonical 哈希可重算(由 gcode_export 内 canonical.rs 口径自算,这里核对引用一致)
HASH_IN_GCODE="$(grep -o '"definition_hash":"[0-9a-f]*"' "$WORK/reverse.gcode" | head -1 | cut -d'"' -f4)"
# 仓库纪律:实现树不许有 Python ⇒ 信封是缩进 JSON,逐行 grep provenance 的定义哈希
HASH_IN_RUN="$(grep -o '"hash": "[0-9a-f]\{64\}"' "$WORK/run.envelope.json" | tail -1 | cut -d'"' -f4)"
VERSION_IN_GCODE="$(grep -o '"exporter_version":"[^"]*"' "$WORK/reverse.gcode" | head -1)"
CANON_IN_GCODE="$(grep 'provenance_canonical_sha256' "$WORK/reverse.gcode" | head -1)"
if [[ -n "$HASH_IN_GCODE" && "$HASH_IN_GCODE" == "$HASH_IN_RUN" ]] \
   && [[ "$VERSION_IN_GCODE" == '"exporter_version":"1.1"' ]] \
   && [[ -n "$CANON_IN_GCODE" ]]; then
  ok "2. 出处(定义哈希与 Run 一致 + 导出器版本 + canonical 自哈希在册)"
else
  bad "2. 出处(哈希=$HASH_IN_GCODE/$HASH_IN_RUN 版本=$VERSION_IN_GCODE canonical=$CANON_IN_GCODE)"
fi

# -- ④ 判定只读:重跑同一请求 ⇒ 判定记录与"导出前"逐字段相同
"$BIN/simspace-kernel" --request "$WORK/run.request.json" --envelope > "$WORK/rerun.envelope.json"
if "$BIN/gcode_export" --diff-records "$WORK/run.envelope.json" "$WORK/rerun.envelope.json" >/dev/null; then
  ok "4. 判定记录逐字段相同(导出前后,四槽)"
else
  bad "4. 判定记录逐字段相同"
fi

# -- ③ selfcheck.py(docs 侧的常设机检)
if python3 "$ROOT/docs/design/selfcheck.py" > "$WORK/selfcheck.log" 2>&1; then
  ok "3. selfcheck.py 全绿(尾部:$(tail -1 "$WORK/selfcheck.log"))"
else
  bad "3. selfcheck.py(见 $WORK/selfcheck.log)"
fi

echo "== 结果:$pass 过 / $fail 红;产物与报告在 $WORK =="
[[ $fail -eq 0 ]]
