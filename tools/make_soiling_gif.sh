#!/usr/bin/env bash
# **把 I1 的观测侧演化做成一段动画**(GIF)——"看：机器在 40 步里变脏"。
#
# 用法:
#   tools/make_soiling_gif.sh [输出.gif] [步数] [宽x高]
#
# ★ 链路(与判定链**完全分开**):
#   空间定义 + 视觉映射表 ⇒ export_pose(交接面)⇒ soiling_evo(观测侧脏污场)
#   ⇒ cprime_raster(渲染每一帧)⇒ make_gif(打包)⇒ GIF
#   ⇒ ★ **渲染不参与判定**;动画只是"观测侧后果"的可视化。
# ★ 确定性:同样的输入 ⇒ 逐字节相同的 GIF(固定调色板、无抖动)。

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

OUT="${1:-media/demo/soiling.gif}"
STEPS="${2:-40}"
RES="${3:-480x360}"

APP="apps/laser-engraver"
SPACE="$APP/space/le-engraver.json"
MAP="$APP/catalog/visual-map.json"
MATERIALS="$APP/materials"
MESHES="$APP/assets/meshes"
TEX="$APP/assets/tex"
ENV="$APP/assets/env/sky_studio_01.hdr"
LAW="$APP/soiling/law.json"
BIN="kernel-rs/target/release"

[ -x "$BIN/cprime_raster" ] || { echo "⛔ 先 cargo build --release" >&2; exit 2; }
WIDTH="${RES%x*}"
HEIGHT="${RES#*x}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "· 导交接面($STEPS 步)"
"$BIN/export_pose" --space "$SPACE" --map "$MAP" --steps "$STEPS" --out "$WORK/pose" >/dev/null

echo "· 演化观测侧脏污场($STEPS 步)"
"$BIN/soiling_evo" --space "$SPACE" --map "$MAP" --law "$LAW" --steps "$STEPS" \
  --out "$WORK/soil" >/dev/null

echo "· 渲染 $STEPS 帧(${WIDTH}×${HEIGHT})"
FRAMES=""
for step in $(seq 1 "$STEPS"); do
  frame=$(printf "%05d" "$step")
  "$BIN/cprime_raster" --pose "$WORK/pose/pose/frame_${frame}.json" --out "$WORK/frames/$step" \
    --map "$MAP" --material-dsl "$MATERIALS" --geometry-assets "$MESHES" --texture-dir "$TEX" \
    --env-asset "$ENV" --soiling-dir "$WORK/soil/soiling" --preset quality \
    --resolution "${WIDTH}x${HEIGHT}" --light-intensity 2.0 --env-intensity 0.8 >/dev/null 2>&1
  FRAMES="$FRAMES --frame $WORK/frames/$step/raw/frame_00000.rgb"
done

echo "· 打包 GIF"
# shellcheck disable=SC2086
python3 tools/make_gif.py --out "$OUT" $FRAMES --width "$WIDTH" --height "$HEIGHT" --delay 12 --loop 0

echo "✅ 动画做好了:$OUT($STEPS 帧 · ${WIDTH}×${HEIGHT})"
