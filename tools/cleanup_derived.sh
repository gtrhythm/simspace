#!/bin/bash
# cleanup_derived.sh —— 清理**可重建的派生物**(分三级,别把「工作区状态」当垃圾删)
#
# ★ 为什么要分级(2026-12-14 实测踩坑):
#   一次"清磁盘"把 apps/*/run/out/*.envelope.json 全删了(它们确实是 .gitignore 里的派生件)
#   ⇒ 结果**总闸的多条门禁直接红**:check_frame_store / check_l3_contact /
#      check_selected_variant / fidelity_guard / check_physical_closure /
#      check_run_reproducible **都要读工作区里那份信封** ——
#      那不是「可随手删的垃圾」,是**判据结论的载体**(可由 request 确定性重跑,但不是零成本)。
#   ⇒ 本脚本把"零风险"与"要重跑"分开,不替使用者做决定。
#
# A 级(零风险,默认执行):__pycache__ / *.pyc / 构建中间目录 _work / 渲染 stray 目录
# B 级(可删,但删完总闸要重跑仿真才绿):run/out/*.envelope.json、*.slim.json
# C 级(永不删):git 跟踪的一切、export/ 对外交付目录、apps/*/run/out/*.request.json
#
# 用法:
#   bash tools/cleanup_derived.sh            # 干跑:只列清单与体积
#   bash tools/cleanup_derived.sh --yes      # 执行 A 级
#   bash tools/cleanup_derived.sh --yes --all # 执行 A + B 级
set -u
cd "$(dirname "$0")/.."
ROOT=$(pwd)

DO_A=0
DO_B=0
for a in "$@"; do
  case "$a" in
    --yes) DO_A=1 ;;
    --all) DO_A=1; DO_B=1 ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "未知参数:$a"; exit 2 ;;
  esac
done

say() { printf '%s\n' "$*"; }

df_line() { df -h "$1" 2>/dev/null | tail -1; }

before=$(df -k "$ROOT" | tail -1 | awk '{print $4}')
say "=== 清理前 ==="
df_line "$ROOT"

# ---------- A 级 ----------
A_LIST=$(mktemp)
# __pycache__ / *.pyc
find "$ROOT" -xdev -type d -name __pycache__ -prune -print 2>/dev/null >> "$A_LIST"
find "$ROOT" -xdev -type f -name '*.pyc' -print 2>/dev/null >> "$A_LIST"
# 构建中间目录(构建结束会自删,中断时残留)
find "$ROOT/apps" -xdev -maxdepth 4 -type d -path '*/run/out/dynamic-cad/_work' -print 2>/dev/null >> "$A_LIST"
# 渲染器 stray 输出(某次调用把 --out 写成了分辨率)
for d in 120 160x120 240 320x240; do
  [ -d "$ROOT/kernel-rs/$d" ] && echo "$ROOT/kernel-rs/$d" >> "$A_LIST"
done

a_size=0
if [ -s "$A_LIST" ]; then
  a_size=$(xargs -a "$A_LIST" -r du -s -B1 2>/dev/null | awk '{s+=$1} END{print s+0}')
fi

say ""
say "--- A 级(零风险)条目数: $(wc -l < "$A_LIST" | tr -d ' ') · 约 $(awk -v b="$a_size" 'BEGIN{printf "%.1f", b/1073741824}')G ---"
head -n 12 "$A_LIST" | sed 's/^/    /'

if [ "$DO_A" = 1 ]; then
  say "    ⇒ 执行删除"
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    case "$p" in
      "$ROOT"/*) rm -rf -- "$p" 2>/dev/null ;;
    esac
  done < "$A_LIST"
else
  say "    ⇒ 干跑(要删请加 --yes)"
fi
rm -f "$A_LIST"

# ---------- B 级 ----------
B_LIST=$(mktemp)
find "$ROOT/apps" -xdev -maxdepth 4 -type f \( -name '*.envelope.json' -o -name '*.slim.json' \) -print 2>/dev/null > "$B_LIST"
b_size=$(xargs -a "$B_LIST" -r du -s -B1 2>/dev/null | awk '{s+=$1} END{print s+0}')
say ""
say "--- B 级(可重建,但**总闸门禁要读**)条目数: $(wc -l < "$B_LIST" | tr -d ' ') · 约 $(awk -v b="$b_size" 'BEGIN{printf "%.1f", b/1073741824}')G ---"
head -n 6 "$B_LIST" | sed 's/^/    /'
if [ "$DO_B" = 1 ]; then
  say "    ⚠ 执行删除 ⇒ **总闸会红**:frame_store / l3_contact / selected_variant /"
  say "      fidelity_guard / physical_closure / run_reproducible 都要读这些信封。"
  say "      恢复:bash /tmp/restore_envelopes.sh(或等价的『按 request 确定性重跑』)"
  while IFS= read -r p; do
    [ -n "$p" ] || continue
    case "$p" in
      "$ROOT"/*) rm -f -- "$p" 2>/dev/null ;;
    esac
  done < "$B_LIST"
else
  say "    ⇒ 干跑(要删请加 --yes --all;删完记得重跑仿真)"
fi
rm -f "$B_LIST"

# ---------- 报告 ----------
after=$(df -k "$ROOT" | tail -1 | awk '{print $4}')
say ""
say "=== 清理后 ==="
df_line "$ROOT"
say "可用空间变化: $(( (after - before) / 1024 ))M"
