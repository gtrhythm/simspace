#!/usr/bin/env bash
# P4 · 性能基线门禁(task-47)。
#
# ★ 只检查「基线存在 + schema 完整 + 自洽」,**不设绝对速度阈值** ——
#   机器差异大 ⇒ 绝对阈值即噪声(纪律出处:docs/design/perf-baseline.md §5)。
#   即:本脚本证明的是"基线自洽、可核对",**不是**"机器快不快"。
#
# 自洽判据(全部来自 perf_probe 自身的输出,内部逻辑一致):
#   S1 基线文件存在且可解析;
#   S2 schema/字段齐全(schema/env/load/params/results 两口径/固定开销);
#   S3 advance ≥ hot_loop(整步含固定开销,不可能更快);
#   S4 固定开销 ≥ 0 且 fraction ∈ [0,1];
#   S5 行为调用次数与步数一致(calls_per_step > 0,且 advance/hot 两口径的调用次数一致);
#   S6 步数/重复数与 results.steps_measured 一致(steps_measured ≤ steps×repeats 且 > 0);
#   S7 出处齐:generated_at / env.rustc / env.profile / command / load.request_sha256 非空。
#
# 退出码:0 = 基线自洽;1 = 基线缺失/损坏/不自洽(stderr 给刷新方法)。
#
# 用法: bash tools/perf_gate.sh [baseline.json]   # 缺省 artifacts/perf/baseline.json
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASELINE="${1:-$ROOT/artifacts/perf/baseline.json}"

refresh_hint() {
  cat >&2 <<'EOF'
未找到可用基线。刷新方法:
  cd /opt/simspace/kernel-rs && cargo build --release --bin perf_probe
  cd /opt/simspace && kernel-rs/target/release/perf_probe \
      --request apps/laser-engraver/run/out/open-loop.request.json \
      --steps 200 --repeats 5 --out artifacts/perf/baseline.json
何时该刷新:内核 runtime / 扩展 ABI / 记录策略变更后;或换机器后。
刷新后必须重跑:bash tools/perf_gate.sh(自洽门禁)。
详见 docs/design/perf-baseline.md §4。
EOF
}

[[ -f "$BASELINE" ]] || { echo "[FAIL] S1 · 基线不存在:$BASELINE"; refresh_hint; exit 1; }

fail=0
check() { # check <名> <python 表达式(读入 doc)>
  if python3 -c "
import json, sys
doc = json.load(open('$BASELINE'))
sys.exit(0 if ($2) else 1)"; then
    echo "[PASS] $1"
  else
    echo "[FAIL] $1"; fail=1
  fi
}

# S1 文件可解析
python3 -m json.tool "$BASELINE" > /dev/null 2>&1 \
  && echo "[PASS] S1 · 基线存在且是合法 JSON($BASELINE)" \
  || { echo "[FAIL] S1 · 基线不是合法 JSON:$BASELINE"; refresh_hint; exit 1; }

# S2 字段齐全
check "S2 · schema/字段齐全(schema,env,load,params,results)" \
      "doc.get('schema')=='simspace-perf-baseline/1.0' and all(k in doc for k in ('env','load','params','results','generated_at','command'))"

# S3 advance ≥ hot_loop
check "S3 · advance ≥ hot_loop(整步含固定开销,不可能更快)" \
      "doc['results']['advance']['per_step_ms'] >= doc['results']['hot_loop']['per_step_ms']"

# S4 固定开销 ≥ 0 且 fraction ∈ [0,1]
check "S4 · 固定开销 ≥ 0 且 fraction ∈ [0,1]" \
      "doc['results']['fixed_overhead']['per_step_ms'] >= 0 and 0 <= doc['results']['fixed_overhead']['fraction_of_advance'] <= 1"

# S5 行为调用次数与步数一致(两口径一致且 > 0)
check "S5 · 行为调用次数与步数一致(advance/hot 两口径 calls_per_step 一致且 > 0)" \
      "doc['results']['advance']['calls_per_step'] > 0 and abs(doc['results']['advance']['calls_per_step'] - doc['results']['hot_loop']['calls_per_step']) < 1e-6"

# S6 步数/重复数自洽(steps_measured ≤ steps×repeats 且 > 0)
check "S6 · 步数自洽(0 < steps_measured ≤ steps×repeats)" \
      "0 < doc['results']['advance']['steps_measured'] <= doc['params']['steps']*doc['params']['repeats'] and 0 < doc['results']['hot_loop']['steps_measured'] <= doc['params']['steps']*doc['params']['repeats']"

# S7 出处齐
check "S7 · 出处齐(generated_at/env.rustc/env.profile/command/request_sha256 非空)" \
      "all(doc.get(k) for k in ('generated_at','command')) and doc['env'].get('rustc') and doc['env'].get('profile') and doc['load'].get('request_sha256')"

if [[ "$fail" == 0 ]]; then
  echo "perf_gate: 基线自洽(不判机器快慢 —— 阈值即噪声,见 docs/design/perf-baseline.md §5)"
  exit 0
else
  echo "perf_gate: 有红 —— 基线损坏/不自洽,按上方提示刷新"
  refresh_hint
  exit 1
fi
