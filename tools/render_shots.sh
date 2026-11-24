#!/usr/bin/env bash
# **一次渲出机位表里的所有机位** —— 演示 / 文档 / 视频的入口。
#
# 用法(在仓库根目录):
#   tools/render_shots.sh [输出目录] [机位名…]
#
# ★ 每个机位走的是**完整链路**:
#   机位表 ⇒ export_pose(写出交接面:相机 + 灯光)⇒ cprime_raster(按交接面渲)
#   ⇒ 渲染器**不私藏机位**(SP-43 / SP-56)。
# ★ 缺省不传机位名 ⇒ 机位表里的**全部**机位都渲。
# ★ 只用标准工具 + 仓库里已有的二进制 ⇒ 不装包、不联网。

set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

OUT="${1:-media/demo/shots}"
shift || true

APP="apps/laser-engraver"
SPACE="$APP/space/le-engraver.json"
MAP="$APP/catalog/visual-map.json"
SHOTS="$APP/catalog/shots.json"
MATERIALS="$APP/materials"
MESHES="$APP/assets/meshes"
TEX="$APP/assets/tex"
ENV="$APP/assets/env/sky_procedural_01.env.json"

BIN="kernel-rs/target/release"
[ -x "$BIN/export_pose" ] || { echo "⛔ 先 cargo build --release" >&2; exit 2; }
[ -f "$SHOTS" ] || { echo "⛔ 没有机位表:$SHOTS" >&2; exit 2; }

# 机位名:命令行给的,否则机位表里的全部。
if [ "$#" -gt 0 ]; then
  NAMES="$*"
else
  NAMES=$(python3 - "$SHOTS" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    print(" ".join(json.load(fh).get("shots", {}).keys()))
PYEOF
)
fi

mkdir -p "$OUT"
for name in $NAMES; do
  work="$OUT/.work_$name"
  rm -rf "$work"
  # ★ export_pose 的输出布局:<out>/pose/frame_*.json
  "$BIN/export_pose" --space "$SPACE" --map "$MAP" --shots "$SHOTS" --shot "$name" \
    --steps 2 --out "$work" >/dev/null
  "$BIN/cprime_raster" --pose "$work/pose/frame_00001.json" --out "$work/out" --map "$MAP" \
    --material-dsl "$MATERIALS" --geometry-assets "$MESHES" --texture-dir "$TEX" \
    --env-asset "$ENV" --preset quality --resolution 800x600 >/dev/null
  mkdir -p "$OUT/$name"
  cp "$work/out/raw/frame_00000.rgb" "$OUT/$name/frame_00000.rgb"
  cp "$work/out/manifest.json" "$OUT/$name/manifest.json"
  rm -rf "$work"
  echo "  ✓ 机位 $name ⇒ $OUT/$name"
done

echo "✅ 机位表渲完了:$OUT"
