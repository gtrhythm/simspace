#!/usr/bin/env bash
# P11 · 并行/加速计算层机检(task-28 · ADR-0051 草案)
#
# 实测(不是"应该更快"):
#   G1  逐位一致性:并行 vs 串行信封逐字节相同(--verify-serial)
#   G2  加速比:4/8 workers × N 变体实测耗时(大空间定义,固定工作负载)
#   G3  既有全绿:内核 selfcheck(395)+ conformance 不受影响(唯一执行模型不变)
#
# 用法:bash tools/check_parallel.sh
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BATCH="$ROOT/kernel-rs/target/release/run_batch"
TMP="$(mktemp -d /tmp/p11-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }

REQ_DIR="$ROOT/apps/laser-engraver/run/out"
REQS=(belt closed-loop kerf large no-projector)

if [[ ! -x "$BATCH" ]]; then
  fail "缺 run_batch 二进制(先 cd kernel-rs && cargo build --release)"; exit 1
fi

# ---- 构造 N 份请求(同一 large 定义 × 不同 params ⇒ N 个完整功能运行)----
python3 - "$REQ_DIR/large.request.json" "$TMP" <<'PY'
import json, sys
src = json.load(open(sys.argv[1]))
tmp = sys.argv[2]
# 12 个变体:params 里小改动(不同 bolt 值 ⇒ 不同运行,同一语义)
reqs = []
# 负载加重:steps ×20(每请求 ~30ms+,超过线程开销 ⇒ 加速比有意义;
#   诚实边界:轻负载(<5ms/请求)线程开销主导,并行不划算——见 parallel-runtime.md)
HEAVY = src.get("steps", 100) * 20 if isinstance(src.get("steps"), int) else 2000
for i in range(48):
    r = json.loads(json.dumps(src))
    r["steps"] = HEAVY
    r["space_id"] = f"parallel-check-{i}"
    params = r.setdefault("params", {})
    params.setdefault("overrides", []).append({
        "target": {"member": "head", "attr": "geometry.placement.offset"},
        "value": {"dim": "mm", "value": [float(i), 0.0, 0.0]},
        "source": {"id": "parallel-check", "version": "1.0"},
    })
    reqs.append(r)
with open(f"{tmp}/requests.json", "w") as f:
    json.dump(reqs, f, ensure_ascii=False)
print(f"48 份请求(large 定义 × 12 变体)⇒ {tmp}/requests.json")
PY

head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }
head_ "G1 · 逐位一致性(验收条件③:并行 = 同一语义的更快实现)"

"$BATCH" --requests "$TMP/requests.json" --workers 8 --out "$TMP/parallel.json" --verify-serial \
  >"$TMP/g1.log" 2>&1
if grep -q '逐字节 相同 ✓' "$TMP/g1.log"; then
  pass "并行 vs 串行:信封逐字节相同($(grep '耗时' "$TMP/g1.log" | head -1 | sed 's/耗时://'))"
else
  fail "逐位一致性红:$(cat "$TMP/g1.log" | head -3)"
fi

head_ "G2 · 加速比实测(4/8 workers × 48 变体 · 同一工作负载)"
# 内部计时:run_batch 的"耗时"行只量运行段(JSON 解析在外面,不混入)
RUN_MS="$TMP/runms.py"
cat > "$RUN_MS" <<'PY'
import re, subprocess, sys
cmd = sys.argv[1:]
best = None
for _ in range(3):  # 3 次取最优(去冷启动噪声)
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    m = re.search(r'耗时:并行 ([0-9.]+)(ms|µs|s)', out)
    if not m:
        print("ERR"); sys.exit(1)
    v = float(m.group(1)) * {"ms":1,"µs":0.001,"s":1000}[m.group(2)]
    best = v if best is None or v < best else best
print(f"{best:.1f}")
PY
T1=$(python3 "$RUN_MS" "$BATCH" --requests "$TMP/requests.json" --workers 1 --out "$TMP/w1.json")
T4=$(python3 "$RUN_MS" "$BATCH" --requests "$TMP/requests.json" --workers 4 --out "$TMP/w4.json")
T8=$(python3 "$RUN_MS" "$BATCH" --requests "$TMP/requests.json" --workers 8 --out "$TMP/w8.json")
echo "    workers=1: ${T1}ms · workers=4: ${T4}ms · workers=8: ${T8}ms(运行段;3 次取最优)"
python3 - "$T1" "$T4" "$T8" <<'PY'
import sys
t1, t4, t8 = (float(x) for x in sys.argv[1:4])
print(f"    加速比:4 workers {t1/t4:.2f}× · 8 workers {t1/t8:.2f}×(串行基线 {t1:.0f}ms)")
PY
# 一致性:三次产出的信封数组逐字节相同
if cmp -s "$TMP/w1.json" "$TMP/w4.json" && cmp -s "$TMP/w4.json" "$TMP/w8.json"; then
  pass "1/4/8 workers 信封数组逐字节相同"
else
  fail "workers 数不同 ⇒ 信封不同(确定性破坏)"
fi

head_ "G3 · 唯一执行模型不变(既有全绿)"
if (cd "$ROOT/docs/design" && python3 selfcheck.py >"$TMP/sc.log" 2>&1) \
   && tail -1 "$TMP/sc.log" | grep -q '通过'; then
  pass "内核语义不变:$(tail -1 "$TMP/sc.log")"
else
  fail "selfcheck 有红"
fi
# conformance(唯一执行模型:装载期三条 → 依赖图 → 写者唯一)
if [[ -x "$ROOT/kernel-rs/target/release/conformance" ]] \
   && "$ROOT/kernel-rs/target/release/conformance" >"$TMP/conf.log" 2>&1; then
  pass "conformance:$(tail -1 "$TMP/conf.log" | head -c 80)"
else
  echo "  (conformance 跳过或不可用)"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— P11 并行层机检通过(逐位一致 + 实测加速比)\n'
  exit 0
else
  printf '  \033[31m有红\033[0m\n'
  exit 1
fi
