#!/usr/bin/env bash
# 列出**一次运行里到底能观测到什么**—— I1(演化脏污)的事实清单生成器。
#
# 用法(在仓库根目录跑):
#   tools/dump_observables.sh [步数] > /tmp/observables.txt
#
# 它做什么:
#   1. 跑内核(经 `export_pose`),把**每一步的状态记录**倒出来;
#   2. 按 `归属键 / 量名` 去重 ⇒ 给出"可观测量的清单"(这是事实,不是设计);
#   3. 顺带说明**逐步接触事件**能不能拿到(答案是:目前**不能**——见事实清单文档)。
#
# ★ 只读;不联网;不装包。★ 输出是**实测**,可以直接贴进文档当证据。

set -u

STEPS="${1:-3}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BIN="kernel-rs/target/release/export_pose"
SPACE="apps/laser-engraver/space/le-engraver.json"
MAP="apps/laser-engraver/catalog/visual-map.json"

if [ ! -x "$BIN" ]; then
  echo "⛔ 找不到 $BIN ⇒ 先跑:cargo build --release(在 kernel-rs/ 下)" >&2
  exit 2
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

CPREME_DUMP_STATE=1 "$BIN" --space "$SPACE" --map "$MAP" --steps "$STEPS" \
  --out "$WORK/pose" >"$WORK/dump.txt" 2>&1

echo "# 可观测量清单(实测 · $STEPS 步 · $(date -u +%Y-%m-%d))"
echo
echo "## 状态记录(按 归属键/量名 去重)"
grep -E "^   owner=" "$WORK/dump.txt" \
  | sed -E 's/^   owner=([^ ]+) kind=([^ ]+) target=([^ ]+) name=([^ ]+) value=.*/\1|\2|\3|\4/' \
  | sort -u \
  | awk -F'|' '{printf "- %-18s %-8s %-14s %s\n", $1, $2, $3, $4}'
echo
echo "## 计数"
echo "- 不同的(归属键,量名)组合:$(grep -cE '^   owner=' "$WORK/dump.txt" || true) 条记录"
echo "- 去重后的观测量种类:$(grep -E '^   owner=' "$WORK/dump.txt" | sed -E 's/^   owner=([^ ]+) kind=([^ ]+) target=([^ ]+) name=([^ ]+) value=.*/\1|\2|\3|\4/' | sort -u | wc -l) 种"
echo
echo "## 逐步接触事件"
echo "- 内核信封有 \`contacts\` 探针(运行时**末尾**给一次):pairs / witnesses / established / lost。"
echo "- ★ **逐步**(每步)的接触事件**当前拿不到** ⇒ I1 若要用接触当驱动量,"
echo "  要么演化侧**自己算**接触(观测侧的近似 ⇒ 与内核接触判定构成两套真相,必须声明),"
echo "  要么内核侧加一个**逐步接触探针**(内核要改 ⇒ 与'内核零依赖/不改语义'的纪律相容,但要写 ADR)。"
