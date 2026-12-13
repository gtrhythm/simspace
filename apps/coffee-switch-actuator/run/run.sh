#!/usr/bin/env bash
# 咖啡机开关执行器 —— 一键跑。
#
#   ./run.sh            # 生成定义 + 算全部方案 + 堵转演练
#   ./run.sh budget     # 只算方案
#   ./run.sh jam        # 只做堵转演练
#   ./run.sh build      # 只重新生成空间定义与变体
#   ./run.sh check      # 检查生成物与源文件一致(不改文件)
#
# 依赖:python3(只有测量与回归脚本用;实现树里的内核仍是 Rust —— ADR-0040)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(dirname "$HERE")"
cd "$APP"

MODE="${1:-all}"

build() {
  python3 tools/build_space.py
}

budget() {
  python3 tools/budget.py
  echo
  echo "================ 堵转演练(开关卡死) ================"
  python3 tools/budget.py --jam
}

case "$MODE" in
  build) build ;;
  budget) budget ;;
  jam) python3 tools/budget.py --jam ;;
  check) python3 tools/build_space.py --check ;;
  all)
    build
    echo
    budget
    ;;
  *)
    echo "用法:$0 [all|budget|jam|build|check]" >&2
    exit 2
    ;;
esac
