#!/usr/bin/env bash
# G2 · F_cad 机检脚本(task-8 P3 · bash 化调 Rust 二进制)
#
# ★ 投影器 = apps/laser-engraver/tools/cad_project/(Rust,仅 std + simspace-kernel
#   路径依赖;出处哈希直接调内核 canonical_hash)。Python 版(cad_project.py /
#   provenance.py)已于 2026-11-27 废弃删除 —— 迁移验收 = 三套产物与 Python 版
#   既有产物**逐字节一致**(CSV×12 + 报告×3,2026-11-27 实测全过)。
#
# 用法:  bash apps/laser-engraver/tools/g2-cad-check.sh
# 退出码:0 = 全绿;1 = 有红。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
CRATE="$ROOT/apps/laser-engraver/tools/cad_project"
BIN="$ROOT/kernel-rs/target/release/cad-project"
SPACE="apps/laser-engraver/space/gear-train-A.json"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# ---- 0. 二进制在位(没有就现编)----
if [ ! -x "$BIN" ]; then
  echo "[BUILD] $BIN 不在位,现编(cargo build --release)"
  (cd "$CRATE" && cargo build --release)
fi

fail=0
check() { # check <名> <命令...>
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then
    echo "[PASS] $name"
  else
    echo "[FAIL] $name"; fail=1
  fi
}

# ---- 1. 三套投影(基准 + 换尺寸 + 换行程):--check-only 全过 ----
check "check-only 基准 15/15"        "$BIN" --space "$SPACE" --check-only
check "check-only gear-plan-b 16/16" "$BIN" --space "$SPACE" --variant apps/laser-engraver/variants/gear-plan-b.json --check-only
check "check-only gear-long-stroke 16/16" "$BIN" --space "$SPACE" --variant apps/laser-engraver/variants/gear-long-stroke.json --check-only

# ---- 2. 最强回归:重投影与既有产物逐字节一致(CSV×12 + 报告×3)----
"$BIN" --space "$SPACE" --out "$WORK/base" >/dev/null
"$BIN" --space "$SPACE" --variant apps/laser-engraver/variants/gear-plan-b.json --out "$WORK/plan-b" >/dev/null
"$BIN" --space "$SPACE" --variant apps/laser-engraver/variants/gear-long-stroke.json --out "$WORK/long-stroke" >/dev/null
for v in base:"artifacts/gear-design-A" \
         plan-b:"artifacts/gear-design-A/variants/gear-plan-b" \
         long-stroke:"artifacts/gear-design-A/variants/gear-long-stroke"; do
  n="${v%%:*}"; p="${v#*:}"
  for f in "$ROOT/$p"/profiles/*.csv; do
    check "逐字节一致 $n/profiles/$(basename "$f")" cmp -s "$f" "$WORK/$n/profiles/$(basename "$f")"
  done
  check "逐字节一致 $n/gear-report.json" cmp -s "$ROOT/$p/gear-report.json" "$WORK/$n/gear-report.json"
done

# ---- 3. 只读纪律:跑完投影后 Space/变体字节不变 ----
before="$(sha256sum "$ROOT/$SPACE" | cut -d' ' -f1)"
"$BIN" --space "$SPACE" --variant apps/laser-engraver/variants/gear-plan-b.json --out "$WORK/ro" >/dev/null
after="$(sha256sum "$ROOT/$SPACE" | cut -d' ' -f1)"
check "投影只读(space 字节不变)" test "$before" = "$after"

# ---- 4. 出处:报告带 canonical hash(canonical.rs 口径),且变体 ⇒ hash 必不同 ----
h_base="$(grep -o '"hash": "[0-9a-f]*"' "$ROOT/artifacts/gear-design-A/gear-report.json" | head -1 | cut -d'"' -f4)"
h_plan="$(grep -o '"hash": "[0-9a-f]*"' "$ROOT/artifacts/gear-design-A/variants/gear-plan-b/gear-report.json" | head -1 | cut -d'"' -f4)"
check "出处 hash 是 64 位十六进制" grep -Eqx "[0-9a-f]{64}" <<< "$h_base"
check "换变体 ⇒ 出处必不同(G-2)" test "$h_base" != "$h_plan"

if [ "$fail" = 0 ]; then
  echo "g2-cad-check: 全绿"
else
  echo "g2-cad-check: 有红"
fi
exit "$fail"
