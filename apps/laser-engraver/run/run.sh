#!/usr/bin/env bash
# 激光雕刻机空间 —— 一键跑。
#
#   ./run.sh small | large | closed-loop | open-loop | no-projector | belt
#          | power-scan | travel | all | conformance
#
# 依赖:
#   - 内核      kernel-rs/target/release/simspace-kernel
#   - 导出工具  kernel-rs/target/release/laser_export(生成完整请求文件)
#   两者都由 `cargo build --release --manifest-path kernel-rs/Cargo.toml` 编出来。
#
# ⚠ 仓库纪律:实现树里**不许有 Python**(docs/design/selfcheck.py 的常设检查)⇒ 这里只用 bash + Rust 工具。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(dirname "$HERE")"
ROOT="$(cd "$APP/../.." && pwd)"
KERNEL="$ROOT/kernel-rs/target/release/simspace-kernel"
EXPORT_BIN="$ROOT/kernel-rs/target/release/laser_export"
V="$APP/variants"
OUT="$APP/run/out"

# 判据 → 作用对象(判据读的量挂在**哪一对**上,判哪一对 ⇒ 不给"不拥有"的对制造空窗口)
AXIS_PAIRS="head_x,head_y,head_z,head_a"
WORK_PAIR="head_work"
# ★ 支撑对(机架×台面)—— L3 接触判据的作用对象
FRAME_PAIR="frame_bench"

mkdir -p "$OUT"

for bin in "$KERNEL" "$EXPORT_BIN"; do
  if [[ ! -x "$bin" ]]; then
    echo "找不到:$bin" >&2
    echo "先编:cargo build --release --manifest-path kernel-rs/Cargo.toml" >&2
    exit 2
  fi
done

# 跑一个场景:场景名 → 变体文件(按顺序叠加,后面的覆盖前面的)
#   $1  场景名
#   $2  判据 id
#   $3  作用对象(逗号分隔)
#   $4… 变体文件(每个都要一个 --variant)
run_one() {
  local name="$1"; shift
  local criterion="$1"; shift
  local targets="$1"; shift
  local req="$OUT/$name.request.json"
  local env="$OUT/$name.envelope.json"

  local variant_args=()
  for file in "$@"; do
    variant_args+=(--variant "$file")
  done

  echo "=== $name ==="
  # ★ 探针:默认只要台账;**要帧**(逐时间步的成员量)时加 snapshots
  #   ⇒ 帧随后由 tools/package/sim_frames.py 落成 L1 形状的帧存储(不必塞在 JSON 信封里)
  PROBES="ledger"
  [[ "${LE_ENGRAVER_ENVELOPE:-0}" == "1" ]] && PROBES="ledger,snapshots"
  "$EXPORT_BIN" --out "$req" --steps 30000 --criterion "$criterion" --targets "$targets" \
                --probes "$PROBES" "${variant_args[@]}" >/dev/null
  # ★ **完整信封按需保留**:它含逐步事件流(每步 24 条)⇒ 一次 60 s 的运行就是几百 MB。
  #   默认只打印摘要;要留信封时:`LE_ENGRAVER_ENVELOPE=1 ./run.sh <场景>`
  if [[ "${LE_ENGRAVER_ENVELOPE:-0}" == "1" ]]; then
    "$KERNEL" --request "$req" --envelope > "$env" || true
    echo "  (完整信封:$env)"
  fi
  "$KERNEL" --request "$req" | sed 's/^/  /' || true
}

# 跑一个批量场景:场景名 → 批量文件(变体清单)⇒ 结果进台账
run_batch() {
  local name="$1"; shift
  local batch="$1"; shift
  local req="$OUT/$name.request.json"
  local env="$OUT/$name.envelope.json"

  echo "=== $name ==="
  BPROBES="ledger"
  [[ "${LE_ENGRAVER_ENVELOPE:-0}" == "1" ]] && BPROBES="ledger,snapshots"
  "$EXPORT_BIN" --out "$req" --steps 30000 --batch "$batch" \
                --criterion kerf_ok --targets "$WORK_PAIR" --probes "$BPROBES" "${@}" >/dev/null
  if [[ "${LE_ENGRAVER_ENVELOPE:-0}" == "1" ]]; then
    "$KERNEL" --request "$req" --envelope > "$env" || true
    echo "  (完整信封:$env)"
  fi
  # 台账:批量运行的结果在内核的台账探针里 ⇒ 先取信封,再打印
  # ★ 批量场景里**某个变体判据不成立**是**正常结果**(要登记),不是脚本错误
  #   ⇒ 原来这里没有 || true ⇒ set -e + pipefail 会让**整批扫描中断**(后面的场景不再跑)
  #   ⇒ 证据被隐藏(这正是"一个失败吃掉其余证据")。现在:失败照常打印、继续跑完。
  "$KERNEL" --request "$req" --envelope | "$ROOT/kernel-rs/target/release/ledger_table" /dev/stdin | sed 's/^/  /' || true|| true
}

case "${1:-all}" in
  small)        run_one small        drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json" ;;
  large)        run_one large        drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json" ;;
  closed-loop)  run_one closed-loop  drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json" ;;
  open-loop)    run_one open-loop    drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json" "$V/open-loop.json"
    run_one open-loop-large drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json" "$V/open-loop.json" ;;
  open-loop-large) run_one open-loop-large drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json" "$V/open-loop.json" ;;
  no-projector) run_one no-projector drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json" "$V/no-projector.json" ;;
  belt)         run_one belt         drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/belt.json" ;;
  resolution)   run_one resolution   resolution_ok "$WORK_PAIR" "$V/small-200.json" "$V/screw.json" ;;
  optics-355)   run_one optics-355   resolution_ok "$WORK_PAIR" "$V/small-200.json" "$V/screw.json" "$V/optics-355.json" ;;
  kerf)         run_one kerf         kerf_ok "$WORK_PAIR" "$V/small-200.json" "$V/screw.json" ;;
  # ★ **L3 接触判据**：接触压力(Hertz 线接触算出来的)⇒ 判据直接读**状态量**
  contact)      run_one contact      contact_pressure_below_tensile_ok "$FRAME_PAIR" "$V/small-200.json" "$V/screw.json" ;;
  power-scan)   run_batch power-scan "$V/power-scan.json" ;;
  travel)       run_one travel       drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json" "$V/open-loop.json" ;;
  all)
    run_one small        drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json"
    run_one large        drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json"
    run_one closed-loop  drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json"
    run_one open-loop    drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json" "$V/open-loop.json"
    run_one open-loop-large drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json" "$V/open-loop.json"
    run_one no-projector drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/screw.json" "$V/no-projector.json"
    run_one belt         drift_bounded "$AXIS_PAIRS" "$V/small-200.json" "$V/belt.json"
    run_one resolution   resolution_ok "$WORK_PAIR" "$V/small-200.json" "$V/screw.json"
    run_one optics-355   resolution_ok "$WORK_PAIR" "$V/small-200.json" "$V/screw.json" "$V/optics-355.json"
    run_one kerf         kerf_ok "$WORK_PAIR" "$V/small-200.json" "$V/screw.json"
    run_one contact      contact_pressure_below_tensile_ok "$FRAME_PAIR" "$V/small-200.json" "$V/screw.json"
    run_batch power-scan "$V/power-scan.json"
    run_one travel       drift_bounded "$AXIS_PAIRS" "$V/large-500.json" "$V/screw.json" "$V/open-loop.json"
    ;;
  conformance)
    # ★ 过滤串是**子串匹配** ⇒ 用 `le-laser-`,别用 `le-`(会误命中 4 条旧用例)
    "$ROOT/kernel-rs/target/release/conformance" --case le-laser-
    ;;
  *)
    echo "用法:$0 {small|large|closed-loop|open-loop|open-loop-large|no-projector|belt|resolution|optics-355|kerf|power-scan|travel|all|conformance}" >&2
    exit 2
    ;;
esac
