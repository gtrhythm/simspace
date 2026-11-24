#!/usr/bin/env bash
# **中心—投影**通用机检的包装脚本(ADR-0050「唯一中心 + 一切皆投影」的执行器)。
#
# 用法(任意目录都行):
#   tools/check_projections.sh --center <中心登记.json> --registry <投影登记.json> \
#       [--judge-cmd "<跑中心判定的命令>"] [--json]
#   tools/check_projections.sh --self-test
#
# ★ 这个壳只做三件事:
#   1. 找到**仓库根**(本文件在 <根>/tools/ 下)并把工作目录设成它
#      ⇒ 判定命令里 `python3 apps/foo/simspace/check_consistency.py` 这类**按仓库根**的命令能直接跑;
#   2. 把仓库根挂进 PYTHONPATH ⇒ 判定脚本 `import simspace...` 能按仓库根导入;
#   3. 跑 tools/check_projections.py 并**原样透传退出码**(0 全绿 · 1 有 FAIL/ERROR)。
#
# ★ 用户给的 --center/--registry **相对路径**在切目录**之前**就被解析成绝对路径
#   ⇒ 在哪个目录敲命令都能指到同一个文件。
#
# ★ 只用标准工具( bash / python3 )⇒ 不装包、不联网。
# ★ Python 只出现在 tools/ 下(仓库纪律:Python 只许在 tools/ 下)。

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
USER_CWD="$PWD"

PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "⛔ 找不到 python3 ⇒ 装一个,或用 PYTHON=/path/to/python 指定" >&2
  exit 2
fi

# ---- 把 --center / --registry 的相对路径先解析成绝对路径 --------------------
ARGS=()
expect=""
for arg in "$@"; do
  if [ "$expect" != "" ]; then
    case "$arg" in
      /*) ARGS+=("$arg") ;;
      *)  ARGS+=("$USER_CWD/$arg") ;;
    esac
    expect=""
    continue
  fi
  case "$arg" in
    --center)          expect="center";   ARGS+=("$arg") ;;
    --center=*)        ARGS+=("--center=$USER_CWD/${arg#--center=}") ;;
    --registry)        expect="registry"; ARGS+=("$arg") ;;
    --registry=*)      ARGS+=("--registry=$USER_CWD/${arg#--registry=}") ;;
    *)                 ARGS+=("$arg") ;;
  esac
done

cd "$ROOT"

# ★ 仓库根进 PYTHONPATH ⇒ 判定脚本可以按仓库根导入包(simspace/ 等)
export PYTHONPATH="$ROOT:$ROOT/tools${PYTHONPATH:+:$PYTHONPATH}"

exec "$PYTHON" "$ROOT/tools/check_projections.py" ${ARGS[@]+"${ARGS[@]}"}
