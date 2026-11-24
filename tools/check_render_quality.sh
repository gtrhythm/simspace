#!/usr/bin/env bash
# 证据轨渲染的**机检**:旋钮只该改它该改的东西(颜色/几何),且缺省即不变。
#
# 用法(在仓库根目录跑):
#   tools/check_render_quality.sh
#
# 七件事:
#   1. **缺省即不变**:不传旋钮 == 显式传旧值(逐字节);
#   2. **着色/色调映射只改颜色**:掩码不动、像素变(继承"阴影只改颜色"的纪律);
#   3. **确定性**:同一组旋钮渲两遍 ⇒ 逐字节相同;
#   4. **几何旋钮有效果**:看得到圆柱的机位下,`box` 与 `prism` 画面不同;
#   5. **圆柱尺寸约定有效果**且**在出处里声明**(真源没写明 ⇒ 观测侧必须显式给);
#   6. **出处如实记录**非缺省旋钮;
#   7. **白盒**:几何与色调映射的单元测试全绿(`cargo test`)。
#
# ★ 只用标准工具( bash / python3 / sha256sum / cmp )⇒ 不装包、不联网。

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# ★ cargo 的位置要**自己找**(脚本可能被 PATH 不含 cargo 的环境调用 ⇒ 上一轮就栽在这)。
CARGO="$(command -v cargo || true)"
if [ -z "$CARGO" ] && [ -x "$HOME/.cargo/bin/cargo" ]; then
  CARGO="$HOME/.cargo/bin/cargo"
fi

BIN_DIR="kernel-rs/target/release"
RASTER="$BIN_DIR/cprime_raster"
APP_MAP="apps/laser-engraver/catalog/visual-map.json"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAIL=0
PASSED=0
FAILED=0
# 项数落盘位置(供 docs/design/selfcheck.py 核对 README §3.1 的数字口径表 · ADR-0050 CP-1)
COUNT_FILE="${COUNT_FILE:-$ROOT/artifacts/audit/render-quality.count}"
ok()   { echo "  ✓ $1"; PASSED=$((PASSED+1)); }
bad()  { echo "  ✗ $1"; FAIL=1; FAILED=$((FAILED+1)); }
step() { echo; echo "== $1"; }

if [ ! -x "$RASTER" ]; then
  echo "⛔ 找不到 $RASTER ⇒ 先跑:cargo build --release(在 kernel-rs/ 下)"
  exit 2
fi

# 一个**看得见转台(圆柱件)**的机位 —— 用来验证几何旋钮确实生效。
EYE="0.16,-0.30,0.45"
TARGET="0.16,0.16,0.05"

render() { # 输出目录 额外参数…
  local out="$1"; shift
  "$RASTER" --state 1 --out "$out" --map "$APP_MAP" "$@" >"$WORK/render.log" 2>&1
}

hash_of() { sha256sum "$1" | cut -d' ' -f1; }

# ================================================================
step "1 · 缺省即不变"
render "$WORK/default"
render "$WORK/explicit" --tonemap none --geometry box --cylinder-size diameter --shading flat --ssaa 1
a=$(hash_of "$WORK/default/raw/frame_00000.rgb")
b=$(hash_of "$WORK/explicit/raw/frame_00000.rgb")
[ "$a" = "$b" ] && ok "不传旋钮 == 显式传旧值(逐字节)" || bad "缺省行为被旋钮管线改动了"

# ================================================================
step "2 · 着色/色调映射只改颜色"
render "$WORK/shaded" --shading lambert --tonemap aces
m1=$(hash_of "$WORK/default/raw/frame_00000.mask")
m2=$(hash_of "$WORK/shaded/raw/frame_00000.mask")
r1=$(hash_of "$WORK/default/raw/frame_00000.rgb")
r2=$(hash_of "$WORK/shaded/raw/frame_00000.rgb")
[ "$m1" = "$m2" ] && ok "掩码不受着色/色调映射影响" || bad "掩码被着色改了(反查链会破)"
[ "$r1" != "$r2" ] && ok "像素确实变了(旋钮有效果)" || bad "旋钮没生效"

# ================================================================
step "3 · 确定性"
render "$WORK/again" --shading lambert --tonemap aces --geometry prism
a=$(hash_of "$WORK/shaded/raw/frame_00000.rgb")
b=$(hash_of "$WORK/again/raw/frame_00000.rgb")
[ "$a" = "$b" ] && ok "同旋钮两遍渲染**逐字节相同**(Lambert+ACES 不带几何)" || bad "两次渲染不一致"

# ================================================================
step "4 · 几何旋钮有效果(看得到圆柱的机位)"
render "$WORK/g_box"    --eye "$EYE" --target "$TARGET"
render "$WORK/g_prism"  --eye "$EYE" --target "$TARGET" --geometry prism
a=$(hash_of "$WORK/g_box/raw/frame_00000.rgb")
b=$(hash_of "$WORK/g_prism/raw/frame_00000.rgb")
[ "$a" != "$b" ] && ok "box 与 prism 画面不同(圆柱不再画成盒子)" || bad "几何旋钮没生效"

# ================================================================
step "5 · 圆柱尺寸约定有效果且在出处里声明"
render "$WORK/g_diam" --eye "$EYE" --target "$TARGET" --geometry prism --cylinder-size diameter
render "$WORK/g_rad"  --eye "$EYE" --target "$TARGET" --geometry prism --cylinder-size radius
a=$(hash_of "$WORK/g_diam/raw/frame_00000.rgb")
b=$(hash_of "$WORK/g_rad/raw/frame_00000.rgb")
[ "$a" != "$b" ] && ok "直径约定与半径约定给出不同画面(所以约定必须显式给)" || bad "两种约定没区别"
if python3 - "$WORK/g_rad/manifest.json" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    p = json.load(fh)["provenance"]
text = p.get("cylinder_size_convention", "")
sys.exit(0 if "radius" in text and "真源未声明" in text else 1)
PY
then
  ok "出处里写明了尺寸约定(且声明真源未写明)"
else
  bad "出处里没有写明圆柱尺寸约定"
fi

# ================================================================
step "6 · 出处如实记录非缺省旋钮"
if python3 - "$WORK/g_prism/manifest.json" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    p = json.load(fh)["provenance"]
need = ["geometry", "cylinder_size"]
missing = [k for k in need if k not in p]
if missing:
    print("缺:", missing, file=sys.stderr)
sys.exit(1 if missing else 0)
PY
then
  ok "非缺省旋钮都写进了出处"
else
  bad "出处漏记了旋钮"
fi

# ================================================================
step "7 · 超采样不改变取景(FOV 恒等)"
render "$WORK/fov1" --ssaa 1
render "$WORK/fov2" --ssaa 2
if python3 "$ROOT/tools/bbox_check.py" "$WORK/fov1/raw/frame_00000.rgb" "$WORK/fov2/raw/frame_00000.rgb"; then
  ok "1× 与 2× 超采样的取景一致(FOV 没被放大)"
else
  bad "超采样改变了取景(FOV 被放大 ⇒ 画面里的物体会缩成一半)"
fi

# ================================================================
step "8 · PBR 档:只改颜色、且有效果"
render "$WORK/pbr" --shading pbr --env gradient --tonemap aces --material-dsl apps/laser-engraver/materials
m1=$(hash_of "$WORK/default/raw/frame_00000.mask")
m2=$(hash_of "$WORK/pbr/raw/frame_00000.mask")
r1=$(hash_of "$WORK/default/raw/frame_00000.rgb")
r2=$(hash_of "$WORK/pbr/raw/frame_00000.rgb")
[ "$m1" = "$m2" ] && ok "PBR 不改掩码(反查链不破)" || bad "PBR 改了掩码"
[ "$r1" != "$r2" ] && ok "PBR 改了像素(旋钮有效果)" || bad "PBR 没生效"

# ================================================================
step "9 · 真几何资产:被消费、被记录、坏了会报错"
render "$WORK/mesh" --geometry-assets apps/laser-engraver/assets/meshes \
  --eye "$EYE" --target "$TARGET"
a=$(hash_of "$WORK/g_box/raw/frame_00000.rgb")
b=$(hash_of "$WORK/mesh/raw/frame_00000.rgb")
[ "$a" != "$b" ] && ok "真几何资产改变了画面(圆柱不再画成盒子)" || bad "真几何资产没生效"
if python3 - "$WORK/mesh/manifest.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    p = json.load(fh)["provenance"]
ids = p.get("geometry_assets") or []
sys.exit(0 if ids else 1)
PYEOF
then
  ok "出处里记录了用到的几何资产"
else
  bad "出处里没有记录几何资产"
fi
mkdir -p "$WORK/badmesh"
printf '{"format":"simspace-mesh/9.9","id":"x","vertices":[[0,0,0]],"triangles":[[0,0,0]]}' > "$WORK/badmesh/rotary_table.mesh.json"
if render "$WORK/badmesh_out" --geometry-assets "$WORK/badmesh" >/dev/null 2>&1; then
  bad "坏的几何资产被**放过了**(应当报错)"
else
  ok "坏的几何资产被拒(契约破坏 ⇒ 不产出)"
fi

# ================================================================
step "10 · 环境贴图(IBL-lite):只改颜色、坏文件被拒"
render "$WORK/env" --shading pbr --env-asset apps/laser-engraver/assets/env/sky_procedural_01.env.json \
  --material-dsl apps/laser-engraver/materials
m1=$(hash_of "$WORK/pbr/raw/frame_00000.mask")
m2=$(hash_of "$WORK/env/raw/frame_00000.mask")
r1=$(hash_of "$WORK/pbr/raw/frame_00000.rgb")
r2=$(hash_of "$WORK/env/raw/frame_00000.rgb")
[ "$m1" = "$m2" ] && ok "环境贴图不改掩码" || bad "环境贴图改了掩码"
[ "$r1" != "$r2" ] && ok "环境贴图改了像素(IBL 生效)" || bad "环境贴图没生效"
printf '{"format":"simspace-env/9.9","width":4,"height":2,"data":[[0,0,0]]}' > "$WORK/bad.env.json"
if render "$WORK/badenv" --shading pbr --env-asset "$WORK/bad.env.json" >/dev/null 2>&1; then
  bad "坏的环境贴图被**放过了**"
else
  ok "坏的环境贴图被拒(契约破坏 ⇒ 不产出)"
fi

# ================================================================
step "11 · 圆角几何 + 顶点法线:几何微变、颜色变、掩码不变"
render "$WORK/round" --geometry-assets apps/laser-engraver/assets/meshes \
  --material-dsl apps/laser-engraver/materials --shading pbr --tonemap aces --ssaa 2
render "$WORK/round2" --geometry-assets apps/laser-engraver/assets/meshes \
  --material-dsl apps/laser-engraver/materials --shading pbr --tonemap aces --ssaa 2
a=$(hash_of "$WORK/round/raw/frame_00000.rgb")
b=$(hash_of "$WORK/round2/raw/frame_00000.rgb")
[ "$a" = "$b" ] && ok "两遍渲染**逐字节相同**(圆角几何 + 顶点法线插值也是确定的)" || bad "两次渲染不一致"
a=$(hash_of "$WORK/default/raw/frame_00000.rgb")
b=$(hash_of "$WORK/round/raw/frame_00000.rgb")
[ "$a" != "$b" ] && ok "圆角几何 + 顶点法线确实改变了画面" || bad "圆角几何没有生效"

# ================================================================
step "12 · SSAO:只改颜色、掩码不动、确定性"
render "$WORK/ao" --ssao 12 --shading pbr --tonemap aces
render "$WORK/ao2" --ssao 12 --shading pbr --tonemap aces
m1=$(hash_of "$WORK/default/raw/frame_00000.mask")
m2=$(hash_of "$WORK/ao/raw/frame_00000.mask")
r1=$(hash_of "$WORK/default/raw/frame_00000.rgb")
r2=$(hash_of "$WORK/ao/raw/frame_00000.rgb")
a=$(hash_of "$WORK/ao/raw/frame_00000.rgb")
b=$(hash_of "$WORK/ao2/raw/frame_00000.rgb")
[ "$m1" = "$m2" ] && ok "SSAO 不改掩码(反查链不破)" || bad "SSAO 改了掩码"
[ "$r1" != "$r2" ] && ok "SSAO 改了像素(有效果)" || bad "SSAO 没有效果"
[ "$a" = "$b" ] && ok "两遍 SSAO 渲染**逐字节相同**(确定性)" || bad "SSAO 不确定"

# ================================================================
step "13 · 细节层(residual):只改颜色、缺文件必须报错"
render "$WORK/detail" --material-dsl apps/laser-engraver/materials \
  --texture-dir apps/laser-engraver/assets/tex --texture auto --shading pbr --tonemap aces
render "$WORK/detail0" --material-dsl apps/laser-engraver/materials \
  --texture auto --shading pbr --tonemap aces
m1=$(hash_of "$WORK/detail0/raw/frame_00000.mask")
m2=$(hash_of "$WORK/detail/raw/frame_00000.mask")
r1=$(hash_of "$WORK/detail0/raw/frame_00000.rgb")
r2=$(hash_of "$WORK/detail/raw/frame_00000.rgb")
[ "$m1" = "$m2" ] && ok "细节层不改掩码" || bad "细节层改了掩码"
[ "$r1" != "$r2" ] && ok "细节层改了像素(有效果)" || bad "细节层没有效果"
# ★ 引用了却**找不到**贴图 ⇒ 必须报错(不许静默回落成"没有细节")
mkdir -p "$WORK/empty_tex"
if render "$WORK/nodetail" --material-dsl apps/laser-engraver/materials \
     --texture-dir "$WORK/empty_tex" --texture auto >/dev/null 2>&1; then
  bad "细节贴图缺失却**通过了**(应当报错)"
else
  ok "细节贴图缺失 ⇒ 渲染器**报错不产出**"
fi

# ================================================================
step "13b · 细节层的**粗糙度/法线**通道真的被用上了"
# ★ 把材质里的两个强度清零 ⇒ 若帧**不变** ⇒ 说明这两个通道根本没接。
rm -rf "$WORK/mat_zero"; mkdir -p "$WORK/mat_zero"
python3 - apps/laser-engraver/materials "$WORK/mat_zero" <<'PYEOF'
import glob, json, os, sys
src, dst = sys.argv[1], sys.argv[2]
for path in glob.glob(os.path.join(src, "*.material.json")):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    residual = data.get("residual")
    if residual:
        residual["roughness_strength"] = 0.0
        residual["normal_strength"] = 0.0
    with open(os.path.join(dst, os.path.basename(path)), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
PYEOF
render "$WORK/chan_on" --material-dsl apps/laser-engraver/materials \
  --texture-dir apps/laser-engraver/assets/tex --shading pbr --tonemap aces
render "$WORK/chan_off" --material-dsl "$WORK/mat_zero" \
  --texture-dir apps/laser-engraver/assets/tex --shading pbr --tonemap aces
a=$(hash_of "$WORK/chan_on/raw/frame_00000.rgb")
b=$(hash_of "$WORK/chan_off/raw/frame_00000.rgb")
[ "$a" != "$b" ] && ok "粗糙度/法线通道**确实影响画面**(两个通道被用上了)" || bad "粗糙度/法线通道没生效"
m1=$(hash_of "$WORK/chan_on/raw/frame_00000.mask")
m2=$(hash_of "$WORK/chan_off/raw/frame_00000.mask")
[ "$m1" = "$m2" ] && ok "只改颜色/粗糙度/法线 ⇒ 掩码不动" || bad "掩码被改了"

# ================================================================
step "13c · 预设档 quality:能跑、确定、只改颜色"
render "$WORK/preset_a" --preset quality --material-dsl apps/laser-engraver/materials \
  --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex
render "$WORK/preset_b" --preset quality --material-dsl apps/laser-engraver/materials \
  --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex
a=$(hash_of "$WORK/preset_a/raw/frame_00000.rgb")
b=$(hash_of "$WORK/preset_b/raw/frame_00000.rgb")
[ "$a" = "$b" ] && ok "预设档两遍渲染**逐字节相同**(含阴影)" || bad "预设档不确定"
m1=$(hash_of "$WORK/default/raw/frame_00000.mask")
m2=$(hash_of "$WORK/preset_a/raw/frame_00000.mask")
[ "$m1" != "$m2" ] && ok "预设档的几何确实生效(掩码不同 ⇒ 棱柱几何)" || bad "预设档的几何没生效"

# ================================================================
step "13d · 补光(fill):第二盏方向光被用上了"
# ★ 拿掉映射表里的第二盏灯 ⇒ 若帧**不变** ⇒ 补光根本没接。
python3 - "$WORK/map_nofill.json" <<'PYEOF'
import json, sys
with open("apps/laser-engraver/catalog/visual-map.json", encoding="utf-8") as fh:
    data = json.load(fh)
data["lights"] = [l for l in data.get("lights", []) if l.get("shadow")]
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False)
PYEOF
render "$WORK/fill_on"  --map apps/laser-engraver/catalog/visual-map.json --shading lambert
render "$WORK/fill_off" --map "$WORK/map_nofill.json" --shading lambert
a=$(hash_of "$WORK/fill_on/raw/frame_00000.rgb")
b=$(hash_of "$WORK/fill_off/raw/frame_00000.rgb")
[ "$a" != "$b" ] && ok "补光**确实影响画面**(第二盏方向光被用上了)" || bad "补光没生效"

# ================================================================
step "13e · 机位表:换机位 ⇒ 画面变;交接面里的灯光被用上"
SHOTS="apps/laser-engraver/catalog/shots.json"
if [ -f "$SHOTS" ]; then
  ./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
    --map apps/laser-engraver/catalog/visual-map.json --shots "$SHOTS" --shot hero \
    --steps 2 --out "$WORK/shot_hero" >/dev/null 2>&1
  ./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
    --map apps/laser-engraver/catalog/visual-map.json --shots "$SHOTS" --shot front \
    --steps 2 --out "$WORK/shot_front" >/dev/null 2>&1
  # ★ 机位渲染走 `--pose`(不能与 `--state` 同时用)⇒ 直接调渲染器。
  "$RASTER" --pose "$WORK/shot_hero/pose/frame_00001.json" --out "$WORK/shot_a" \
    --map "$APP_MAP" --preset quality >"$WORK/render.log" 2>&1
  "$RASTER" --pose "$WORK/shot_front/pose/frame_00001.json" --out "$WORK/shot_b" \
    --map "$APP_MAP" --preset quality >"$WORK/render.log" 2>&1
  a=$(hash_of "$WORK/shot_a/raw/frame_00000.rgb")
  b=$(hash_of "$WORK/shot_b/raw/frame_00000.rgb")
  [ "$a" != "$b" ] && ok "换机位 ⇒ 画面**不同**" || bad "换机位没有影响画面"
  # ★ 交接面里的灯光:把它去掉 ⇒ 画面应当变(证明渲染器用的是交接面里的灯)。
  python3 - "$WORK/shot_nolight.json" "$WORK/shot_hero/pose/frame_00001.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    data = json.load(open(sys.argv[2], encoding="utf-8"))
    data.pop("light", None)
    json.dump(data, fh, ensure_ascii=False)
PYEOF
  "$RASTER" --pose "$WORK/shot_nolight.json" --out "$WORK/shot_c" \
    --map "$APP_MAP" --preset quality >"$WORK/render.log" 2>&1
  c=$(hash_of "$WORK/shot_c/raw/frame_00000.rgb")
  [ "$a" != "$c" ] && ok "交接面里的**灯光声明被用上了**(去掉它画面就变)" || bad "交接面里的灯光没被用上"
else
  ok "跳过(没有机位表)"
fi

# ================================================================
step "13f · 资产层能吃**行业标准格式**(glTF 2.0 导入)"
# ★ 导入必须**可复现**:重跑导入 ⇒ 与仓库里的烘焙件**逐字节相同**。
if [ -f apps/laser-engraver/assets/src/x_beam.glb ]; then
  python3 tools/import_gltf.py --gltf apps/laser-engraver/assets/src/x_beam.glb \
    --out "$WORK/x_beam.mesh.json" --id asset://mesh/x_beam >/dev/null 2>&1
  if cmp -s "$WORK/x_beam.mesh.json" apps/laser-engraver/assets/meshes/x_beam.mesh.json; then
    ok "glTF 导入**可复现**(重跑 ⇒ 逐字节相同)"
  else
    bad "glTF 导入不可复现"
  fi
  # ★ 导入件必须真能用(渲染器吃它 ⇒ 不报错、掩码有内容)。
  render "$WORK/gltf" --geometry-assets apps/laser-engraver/assets/meshes --shading lambert
  if [ -f "$WORK/gltf/raw/frame_00000.mask" ]; then
    ok "导入件被渲染器**真的吃下去**(出图成功)"
  else
    bad "导入件渲染失败"
  fi
else
  ok "跳过(仓库里没有 glTF 源资产)"
fi

# ================================================================
step "13g · HDRI(Radiance .hdr):RLE 与扁平两种编码 ⇒ **同一张图**"
if [ -f apps/laser-engraver/assets/env/sky_studio_01.hdr ]; then
  python3 tools/gen_sample_hdr.py --out "$WORK/sky_flat.hdr" --width 128 --height 64 >/dev/null 2>&1
  python3 tools/gen_sample_hdr.py --out "$WORK/sky_rle.hdr" --width 128 --height 64 --rle >/dev/null 2>&1
  render "$WORK/hdr_flat" --env-asset "$WORK/sky_flat.hdr" --shading pbr
  render "$WORK/hdr_rle"  --env-asset "$WORK/sky_rle.hdr"  --shading pbr
  a=$(hash_of "$WORK/hdr_flat/raw/frame_00000.rgb")
  b=$(hash_of "$WORK/hdr_rle/raw/frame_00000.rgb")
  [ "$a" = "$b" ] && ok "RLE 与扁平两种编码 ⇒ **逐字节相同**(读取器两种分支都对)" \
    || bad "RLE 与扁平的解码结果不同(读取器有一个分支是错的)"
  # ★ HDR 环境真的被用上了(与自家 JSON 环境对比 ⇒ 画面不同、掩码相同)。
  render "$WORK/hdr_studio" --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr
  render "$WORK/env_json"  --env-asset apps/laser-engraver/assets/env/sky_procedural_01.env.json --shading pbr
  c=$(hash_of "$WORK/hdr_studio/raw/frame_00000.rgb")
  d=$(hash_of "$WORK/env_json/raw/frame_00000.rgb")
  [ "$c" != "$d" ] && ok "HDRI 环境**确实影响画面**(与自家环境不同)" || bad "HDRI 环境没被用上"
  m1=$(hash_of "$WORK/hdr_studio/raw/frame_00000.mask")
  m2=$(hash_of "$WORK/env_json/raw/frame_00000.mask")
  [ "$m1" = "$m2" ] && ok "换环境贴图 ⇒ 掩码不动" || bad "换环境贴图改了掩码"
else
  ok "跳过(仓库里没有 .hdr)"
fi

# ================================================================
step "13h · ★ 证据链:帧清单里的资产哈希 = 磁盘上的文件"
render "$WORK/chain" --material-dsl apps/laser-engraver/materials \
  --geometry-assets apps/laser-engraver/assets/meshes \
  --texture-dir apps/laser-engraver/assets/tex \
  --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr
if python3 - "$WORK/chain/manifest.json" <<'PYEOF'
import hashlib, json, os, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    manifest = json.load(fh)
assets = manifest.get("assets", [])
problems = []
for asset in assets:
    path = asset.get("path", "")
    if not os.path.isfile(path):
        problems.append(f"{path}:缺文件")
        continue
    with open(path, "rb") as fh:
        digest = "sha256:" + hashlib.sha256(fh.read()).hexdigest()
    if digest != asset.get("sha256"):
        problems.append(f"{path}:哈希不符")
print(f"    帧清单记录了 {len(assets)} 个资产")
for problem in problems[:5]:
    print("    ", problem)
sys.exit(1 if problems else 0)
PYEOF
then
  ok "帧清单里的**资产哈希**与磁盘一致(结论能追到当时用的那些文件)"
else
  bad "帧清单里的资产哈希与磁盘**不一致**(证据链断了)"
fi

# ================================================================
step "13i · GIF 打包器:零依赖、确定性、能被打包器读回来"
if [ -x tools/make_gif.py ] || [ -f tools/make_gif.py ]; then
  # ★ 渲染的分辨率必须与打包器声明的一致(否则字节数对不上 ⇒ 打包器明确报错)。
  render "$WORK/gifsrc" --shading flat --resolution 800x600
  python3 tools/make_gif.py --out "$WORK/t.gif" --frame "$WORK/gifsrc/raw/frame_00000.rgb" \
    --frame "$WORK/gifsrc/raw/frame_00000.rgb" --width 800 --height 600 >/dev/null 2>&1
  python3 tools/make_gif.py --out "$WORK/t2.gif" --frame "$WORK/gifsrc/raw/frame_00000.rgb" \
    --frame "$WORK/gifsrc/raw/frame_00000.rgb" --width 800 --height 600 >/dev/null 2>&1
  if cmp -s "$WORK/t.gif" "$WORK/t2.gif"; then
    ok "GIF 打包**确定**(同样输入 ⇒ 逐字节相同)"
  else
    bad "GIF 打包不确定"
  fi
  if python3 -c "
import sys
data = open(sys.argv[1],'rb').read()
ok = data[:6] == b'GIF89a' and data[-1] == 0x3B and b'NETSCAPE2.0' in data
sys.exit(0 if ok else 1)
" "$WORK/t.gif"; then
    ok "GIF 结构正确(头/尾/循环扩展)"
  else
    bad "GIF 结构不对"
  fi
fi

# ================================================================
step "13j · 自动曝光:过曝的环境 ⇒ 画面被拉回(掩码不动)"
python3 tools/gen_sample_hdr.py --out "$WORK/bright.hdr" --width 128 --height 64 --gain 50 >/dev/null 2>&1
render "$WORK/ae_off" --env-asset "$WORK/bright.hdr" --shading pbr --tonemap aces
render "$WORK/ae_on"  --env-asset "$WORK/bright.hdr" --shading pbr --tonemap aces --auto-exposure on
if python3 - "$WORK/ae_off/raw/frame_00000.rgb" "$WORK/ae_on/raw/frame_00000.rgb" <<'PYEOF'
import sys
def mean_luma(path):
    with open(path, "rb") as fh:
        data = fh.read()
    total = 0.0
    count = 0
    for index in range(0, len(data), 3):
        r, g, b = data[index], data[index + 1], data[index + 2]
        total += 0.2126 * r + 0.7152 * g + 0.0722 * b
        count += 1
    return total / max(1, count)
off = mean_luma(sys.argv[1])
on = mean_luma(sys.argv[2])
print(f"    关闭自动曝光:平均亮度 {off:.1f} · 打开:{on:.1f}")
sys.exit(0 if on < off * 0.9 else 1)
PYEOF
then
  ok "自动曝光把过曝的环境**拉回来**(真 HDRI 接进来就能用)"
else
  bad "自动曝光没有把过曝的环境拉回来"
fi
m1=$(hash_of "$WORK/ae_off/raw/frame_00000.mask")
m2=$(hash_of "$WORK/ae_on/raw/frame_00000.mask")
[ "$m1" = "$m2" ] && ok "自动曝光只改颜色 ⇒ 掩码不动" || bad "自动曝光改了掩码"

# ================================================================
step "13k · 资产**体检**(退化面 / 绕向 / 尺寸对账 / 动态范围)"
if python3 tools/check_asset_health.py --app apps/laser-engraver >"$WORK/health.log" 2>&1; then
  ok "资产体检通过"
  grep "⚠" "$WORK/health.log" | head -3
else
  bad "资产体检没过:"
  head -12 "$WORK/health.log"
fi

# ================================================================
step "13l · 图像相似度机检(替代像素逐字节相等)"
# ★ 帧的**像素**不必逐字节可复现(判定链不经过像素)⇒ 图像回归用**相似度**:
#   逐像素差 / SSIM / 边缘锐度 / 噪点 / 色彩直方图 + **意图区**分级阈值。
./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
  --map apps/laser-engraver/catalog/visual-map.json \
  --shots apps/laser-engraver/catalog/shots.json --shot hero --steps 2 \
  --out "$WORK/cm_pose" >/dev/null 2>&1
if [ -f media/demo/quality/refs/hero.rgb ]; then
  # ★ 用**机位表里的 hero 机位**渲(基准图就是它渲出来的)⇒ 同一个相机才谈得上相似度。
  ./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
    --map apps/laser-engraver/catalog/visual-map.json \
    --shots apps/laser-engraver/catalog/shots.json --shot hero --steps 2 \
    --out "$WORK/sim_pose" >/dev/null 2>&1
  "$RASTER" --pose "$WORK/sim_pose/pose/frame_00001.json" --out "$WORK/sim" \
    --map "$APP_MAP" --material-dsl apps/laser-engraver/materials \
    --geometry-assets apps/laser-engraver/assets/meshes \
    --texture-dir apps/laser-engraver/assets/tex \
    --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr \
    --preset quality --resolution 800x600 >"$WORK/sim.log" 2>&1
  if [ -f "$WORK/sim/raw/frame_00000.rgb" ]; then
    if python3 tools/check_image_similarity.py --config tools/image_similarity.json \
         --scene hero --current "$WORK/sim/raw/frame_00000.rgb" >"$WORK/simcheck.log" 2>&1; then
      ok "图像相似度通过(逐像素差/SSIM/边缘/噪点/直方图 + 意图区)"
      grep -E "⚠|·" "$WORK/simcheck.log" | head -3
    else
      bad "图像相似度没过(画面被改了,且不在意图区里):"
      head -12 "$WORK/simcheck.log"
    fi
  else
    bad "相似度机检渲染失败(见 $WORK/sim.log)"
  fi
else
  ok "跳过(没有基准图)"
fi

# ================================================================
step "13o · 金属度图(金属/粗糙工作流第四通道)确实生效,且缺省不动"
# ★ 贴图管线现在有四通道:albedo / roughness / **metallic** / normal。
#   缺省(材质没写 metallic_strength)⇒ 金属度图**一个字节都不影响**(旧行为);
#   材质声明 `metallic_strength` ⇒ 金属度沿贴图调制 ⇒ 画面必须不同、掩码不动。
MAT_SRC=apps/laser-engraver/materials
mkdir -p "$WORK/mat_metal"
cp "$MAT_SRC"/*.material.json "$WORK/mat_metal/"
# 拷贝里给 **bench**(该机位下可见)的 residual 加上 metallic_strength(其余文件一字不改)。
# ★ 用可见件:laser_head 在 cm_pose 下可见像素为 0 ⇒ 改它看不见(13z 实测踩过)。
python3 - "$WORK/mat_metal/bench.material.json" <<'PYEOF'
import json, sys
path = sys.argv[1]
doc = json.load(open(path))
doc["residual"] = {
    "source": "asset://tex/detail_speckle",
    "mode": "overlay",
    "strength": 0.0,
    "scale": 220.0,
    "metallic_strength": 0.8,
}
json.dump(doc, open(path, "w"), ensure_ascii=False, indent=2)
PYEOF
MATERIALS="--material-dsl"
COMMON_ARGS="--map $APP_MAP --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --resolution 320x240"
"$RASTER" --pose "$WORK/cm_pose/pose/frame_00001.json" --out "$WORK/metal_on" \
  $MATERIALS "$WORK/mat_metal" $COMMON_ARGS >"$WORK/metal_on.log" 2>&1
"$RASTER" --pose "$WORK/cm_pose/pose/frame_00001.json" --out "$WORK/metal_off" \
  $MATERIALS "$MAT_SRC" $COMMON_ARGS >"$WORK/metal_off.log" 2>&1
if [ -f "$WORK/metal_on/raw/frame_00000.rgb" ] && [ -f "$WORK/metal_off/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/metal_on/raw/frame_00000.rgb" "$WORK/metal_off/raw/frame_00000.rgb"; then
    bad "金属度图开着与关着**画面相同** ⇒ 通道没接上"
  else
    ok "金属度图确实改变了画面(金属度沿贴图调制)"
  fi
  if cmp -s "$WORK/metal_on/raw/frame_00000.mask" "$WORK/metal_off/raw/frame_00000.mask"; then
    ok "金属度图**不动掩码**(只改观测 ⇒ 反查链不破)"
  else
    bad "金属度图动了掩码 ⇒ 越界了"
  fi
else
  bad "金属度机检渲染失败(见 $WORK/metal_on.log / $WORK/metal_off.log)"
fi

# ================================================================
step "13p · 面积光软阴影:半影存在 · 确定性 · 掩码不动"
# ★ L2 第一件:面积光(`--key-light-angle`)+ 多方向采样 ⇒ **半影**
#   (硬阴影的边缘是二值的;软阴影的边缘该有中间值)。
#   对照:关(点光)/ 开(角直径 12° · 5 采样)⇒ 画面必须不同;
#   开着重渲一遍 ⇒ 逐字节相同(确定性);掩码都不动。
SHADOW_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --shadow on --resolution 320x240"
"$RASTER" $SHADOW_ARGS --out "$WORK/shadow_hard" >"$WORK/shadow_hard.log" 2>&1
"$RASTER" $SHADOW_ARGS --key-light-angle 12 --key-light-samples 5 --out "$WORK/shadow_soft" >"$WORK/shadow_soft.log" 2>&1
"$RASTER" $SHADOW_ARGS --key-light-angle 12 --key-light-samples 5 --out "$WORK/shadow_soft2" >"$WORK/shadow_soft2.log" 2>&1
if [ -f "$WORK/shadow_hard/raw/frame_00000.rgb" ] && [ -f "$WORK/shadow_soft/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/shadow_hard/raw/frame_00000.rgb" "$WORK/shadow_soft/raw/frame_00000.rgb"; then
    bad "面积光开着与关着**画面相同** ⇒ 软阴影没接上"
  else
    ok "面积光确实改变了画面(半影 ≠ 硬阴影)"
  fi
  if cmp -s "$WORK/shadow_soft/raw/frame_00000.rgb" "$WORK/shadow_soft2/raw/frame_00000.rgb"; then
    ok "面积光**确定性成立**(重渲逐字节相同)"
  else
    bad "面积光重渲画面不同 ⇒ 确定性破了"
  fi
  if cmp -s "$WORK/shadow_hard/raw/frame_00000.mask" "$WORK/shadow_soft/raw/frame_00000.mask"; then
    ok "面积光**不动掩码**(只改观测 ⇒ 反查链不破)"
  else
    bad "面积光动了掩码 ⇒ 越界了"
  fi
  # ★ 半影的**机检口径**:软阴影帧里,阴影边缘应当出现**中间亮度**的像素
  #   (值既不是"全亮"也不是"全暗"的像素数量显著多于硬阴影帧)。
  python3 - "$WORK/shadow_hard/raw/frame_00000.rgb" "$WORK/shadow_soft/raw/frame_00000.rgb" <<'PYEOF'
import sys

def mid_count(path):
    data = open(path, "rb").read()
    total = mid = 0
    for index in range(0, len(data), 3):
        value = data[index]  # 灰度场景 ⇒ 看 R 通道即可
        if 20 <= value <= 235:
            mid += 1
        total += 1
    return mid, total

hard_mid, total = mid_count(sys.argv[1])
soft_mid, _ = mid_count(sys.argv[2])
if soft_mid > hard_mid:
    print(f"  ✓ 半影存在(中间亮度像素:硬 {hard_mid} → 软 {soft_mid} / 共 {total})")
else:
    print(f"  ✗ 软阴影没有产生更多中间亮度像素({hard_mid} → {soft_mid})")
    sys.exit(1)
PYEOF
  if [ $? -eq 0 ]; then
    ok "半影机检通过"
  else
    bad "半影机检没过(见上行)"
  fi
else
  bad "软阴影机检渲染失败(见 $WORK/shadow_hard.log / $WORK/shadow_soft.log)"
fi

# ================================================================
step "13q · 单弹射 GI:颜色渗透 · 确定性 · 掩码不动"
# ★ L2 第二件:`--gi-samples N`(0 = 关,缺省 ⇒ 旧行为)⇒ 命中面把直接光反弹一圈
#   ⇒ 画面必须不同、重渲逐字节相同、掩码不动。
GI_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --resolution 320x240"
"$RASTER" $GI_ARGS --out "$WORK/gi_off" >"$WORK/gi_off.log" 2>&1
"$RASTER" $GI_ARGS --gi-samples 8 --out "$WORK/gi_on" >"$WORK/gi_on.log" 2>&1
"$RASTER" $GI_ARGS --gi-samples 8 --out "$WORK/gi_on2" >"$WORK/gi_on2.log" 2>&1
if [ -f "$WORK/gi_on/raw/frame_00000.rgb" ] && [ -f "$WORK/gi_off/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/gi_on/raw/frame_00000.rgb" "$WORK/gi_off/raw/frame_00000.rgb"; then
    bad "GI 开着与关着**画面相同** ⇒ 没接上"
  else
    ok "单弹射 GI 确实改变了画面"
  fi
  if cmp -s "$WORK/gi_on/raw/frame_00000.rgb" "$WORK/gi_on2/raw/frame_00000.rgb"; then
    ok "GI **确定性成立**(重渲逐字节相同)"
  else
    bad "GI 重渲画面不同 ⇒ 确定性破了"
  fi
  if cmp -s "$WORK/gi_on/raw/frame_00000.mask" "$WORK/gi_off/raw/frame_00000.mask"; then
    ok "GI **不动掩码**(只改观测 ⇒ 反查链不破)"
  else
    bad "GI 动了掩码 ⇒ 越界了"
  fi
else
  bad "GI 机检渲染失败(见 $WORK/gi_on.log / $WORK/gi_off.log)"
fi

# ================================================================
step "13r/13s/13u · 确定性抖动:free 生效 · deterministic 不动 · 契约兑现"
# ★ L3-a:`--jitter on` ⇒ PCF/GI 采样表按**像素哈希**旋转(固定序列 ⇒ 仍可复现):
#   13r:free 模式下开/关**画面必须不同** + 掩码不动;
#   13s:确定性模式 ⇒ 开/关**逐字节相同**(抖动只进 free ⇒ 缺省即不变的阶梯纪律);
#   13u:free 模式出图 ⇒ 帧清单 `deterministic` 字段如实声明 `free`(契约不再空头)。
JIT_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --shadow on --resolution 320x240"
"$RASTER" $JIT_ARGS --mode free --out "$WORK/jit_off" >"$WORK/jit_off.log" 2>&1
"$RASTER" $JIT_ARGS --mode free --jitter on --out "$WORK/jit_on" >"$WORK/jit_on.log" 2>&1
"$RASTER" $JIT_ARGS --out "$WORK/jit_det0" >"$WORK/jit_det0.log" 2>&1
"$RASTER" $JIT_ARGS --jitter on --out "$WORK/jit_det1" >"$WORK/jit_det1.log" 2>&1
if [ -f "$WORK/jit_on/raw/frame_00000.rgb" ] && [ -f "$WORK/jit_off/raw/frame_00000.rgb" ]; then
  # 13r · free 模式下抖动生效
  if cmp -s "$WORK/jit_on/raw/frame_00000.rgb" "$WORK/jit_off/raw/frame_00000.rgb"; then
    bad "13r:free 模式下抖动开着与关着**画面相同** ⇒ 没接上"
  else
    ok "13r · 抖动在 free 模式下确实改变了画面"
  fi
  if cmp -s "$WORK/jit_on/raw/frame_00000.mask" "$WORK/jit_off/raw/frame_00000.mask"; then
    ok "13r · 抖动**不动掩码**"
  else
    bad "13r:抖动动了掩码 ⇒ 越界了"
  fi
else
  bad "13r 渲染失败(见 $WORK/jit_on.log / $WORK/jit_off.log)"
fi
if [ -f "$WORK/jit_det0/raw/frame_00000.rgb" ] && [ -f "$WORK/jit_det1/raw/frame_00000.rgb" ]; then
  # 13s · 确定性模式:抖动被忽略 ⇒ 逐字节相同(阶梯纪律)
  if cmp -s "$WORK/jit_det0/raw/frame_00000.rgb" "$WORK/jit_det1/raw/frame_00000.rgb"; then
    ok "13s · 确定性模式下抖动**被忽略**(逐字节相同 ⇒ 缺省即不变)"
  else
    bad "13s:确定性模式开抖动画面变了 ⇒ 越界(抖动只许进 free)"
  fi
else
  bad "13s 渲染失败(见 $WORK/jit_det0.log / $WORK/jit_det1.log)"
fi
# 13u · free 模式契约兑现:帧清单如实声明 free
python3 - "$WORK/jit_on/manifest.json" <<'PYEOF'
import json, sys
renderer = json.load(open(sys.argv[1])).get("renderer", {})
mode = renderer.get("mode")
det = renderer.get("deterministic")
if mode == "free" and det == "free":
    print("  ✓ 13u · free 模式的帧清单如实声明(mode=free · deterministic=free)")
else:
    print(f"  ✗ 13u:mode={mode!r} deterministic={det!r}(应为 free/free)")
    sys.exit(1)
PYEOF
if [ $? -eq 0 ]; then ok "13u · 契约兑现"; else bad "13u · 契约没兑现(见上行)"; fi

# ================================================================
step "13t · 离线累积:样本数 ↑ ⇒ 逼近参考 · 确定性"
# ★ L3-b:`--accumulate N`(1 = 关,缺省)⇒ 渲 N 遍(抖动逐遍换段)取平均。
#   收敛判据(L3-c 口径):到高样本参考(acc32)的平均像素差随 N **单调下降**;
#   acc8 重渲一遍 ⇒ 逐字节相同(确定性)。
ACC_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --shadow on --resolution 320x240 --mode free --jitter on"
"$RASTER" $ACC_ARGS --accumulate 1 --out "$WORK/acc1" >"$WORK/acc1.log" 2>&1
"$RASTER" $ACC_ARGS --accumulate 8 --out "$WORK/acc8" >"$WORK/acc8.log" 2>&1
"$RASTER" $ACC_ARGS --accumulate 8 --out "$WORK/acc8b" >"$WORK/acc8b.log" 2>&1
"$RASTER" $ACC_ARGS --accumulate 32 --out "$WORK/acc32" >"$WORK/acc32.log" 2>&1
if [ -f "$WORK/acc1/raw/frame_00000.rgb" ] && [ -f "$WORK/acc32/raw/frame_00000.rgb" ]; then
  python3 - "$WORK/acc1/raw/frame_00000.rgb" "$WORK/acc8/raw/frame_00000.rgb" "$WORK/acc32/raw/frame_00000.rgb" <<'PYEOF'
import sys

def dist(p, q):
    a = open(p, "rb").read()
    b = open(q, "rb").read()
    n = len(a) // 3
    return sum(abs(a[3 * i] - b[3 * i]) for i in range(n)) / n

d1 = dist(sys.argv[1], sys.argv[3])
d8 = dist(sys.argv[2], sys.argv[3])
print(f"  到 acc32 的平均像素差:acc1 {d1:.4f} → acc8 {d8:.4f}")
if d8 < d1:
    print("  ✓ 累积收敛(样本数 ↑ ⇒ 更接近高样本参考)")
else:
    print("  ✗ 累积不收敛(样本多了反而更远)")
    sys.exit(1)
PYEOF
  if [ $? -eq 0 ]; then ok "13t · 累积收敛(单调逼近)"; else bad "13t · 收敛判据没过(见上行)"; fi
  if cmp -s "$WORK/acc8/raw/frame_00000.rgb" "$WORK/acc8b/raw/frame_00000.rgb"; then
    ok "13t · 累积**确定性成立**(acc8 重渲逐字节相同)"
  else
    bad "13t:acc8 重渲不同 ⇒ 确定性破了"
  fi
else
  bad "13t 渲染失败(见 $WORK/acc1.log / $WORK/acc32.log)"
fi

# ================================================================
step "13v · LOD 链:近机位不变 · 远机位省 · 选档确定性"
# ★ L4-a:网格资产带 `lods[]`(bench 已带:7776 → 196 → 72 三角面)。
#   `--lod auto`(缺省 off ⇒ 旧行为):
#   近机位(覆盖 ≥48 px)⇒ 主网格 ⇒ 与 off **逐字节相同**;
#   远机位(eye 拉远 12×,覆盖 <48 px)⇒ 换 LOD ⇒ 画面近似(平均像素差小)+ 出处有 lod。
python3 - "$WORK/cm_pose/pose/frame_00001.json" "$WORK/far_pose.json" <<'PYEOF2'
import json, sys
doc = json.load(open(sys.argv[1]))
eye = doc["camera"]["extrinsics"]["eye"]
target = doc["camera"]["extrinsics"]["target"]
factor = 12.0
doc["camera"]["extrinsics"]["eye"] = [
    target[i] + (eye[i] - target[i]) * factor for i in range(3)
]
json.dump(doc, open(sys.argv[2], "w"), ensure_ascii=False)
PYEOF2
LOD_ARGS="--map $APP_MAP --material-dsl apps/laser-engraver/materials --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --resolution 320x240"
"$RASTER" --pose "$WORK/cm_pose/pose/frame_00001.json" $LOD_ARGS --out "$WORK/lod_near_off" >"$WORK/lod_near_off.log" 2>&1
"$RASTER" --pose "$WORK/cm_pose/pose/frame_00001.json" $LOD_ARGS --lod auto --out "$WORK/lod_near_on" >"$WORK/lod_near_on.log" 2>&1
"$RASTER" --pose "$WORK/far_pose.json" $LOD_ARGS --out "$WORK/lod_far_off" >"$WORK/lod_far_off.log" 2>&1
"$RASTER" --pose "$WORK/far_pose.json" $LOD_ARGS --lod auto --out "$WORK/lod_far_on" >"$WORK/lod_far_on.log" 2>&1
if [ -f "$WORK/lod_near_on/raw/frame_00000.rgb" ] && [ -f "$WORK/lod_far_on/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/lod_near_off/raw/frame_00000.rgb" "$WORK/lod_near_on/raw/frame_00000.rgb"; then
    ok "13v · 近机位与 lod off **逐字节相同**(覆盖足够 ⇒ 主网格)"
  else
    bad "13v:近机位画面变了 ⇒ 覆盖阈值或选档有误"
  fi
  if cmp -s "$WORK/lod_far_off/raw/frame_00000.rgb" "$WORK/lod_far_on/raw/frame_00000.rgb"; then
    bad "13v:远机位画面相同 ⇒ LOD 没换档"
  else
    ok "13v · 远机位 LOD 换档生效(画面变了)"
  fi
  python3 - "$WORK/lod_far_off/raw/frame_00000.rgb" "$WORK/lod_far_on/raw/frame_00000.rgb" <<'PYEOF3'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
n = len(a) // 3
mean = sum(abs(a[3 * i] - b[3 * i]) for i in range(n)) / n
if mean < 5.0:
    print(f"  ✓ 远机位近似(平均像素差 {mean:.3f} < 5)")
else:
    print(f"  ✗ 远机位差太大(平均像素差 {mean:.3f} >= 5)⇒ LOD 太粗")
    sys.exit(1)
PYEOF3
  if [ $? -eq 0 ]; then ok "13v · 远机位近似(平均差 < 5)"; else bad "13v · 远机位近似判据没过(见上行)"; fi
  if grep -q '"lod"' "$WORK/lod_far_on/manifest.json"; then
    ok "13v · 出处有 lod 选档声明(口径在案)"
  else
    bad "13v:far manifest 缺 lod 出处"
  fi
else
  bad "13v 渲染失败(见 $WORK/lod_near_on.log / $WORK/lod_far_on.log)"
fi

# ================================================================
step "13z · 色彩管理(线性光照)确实改了画面,且掩码不动"
# ★ L1 的第一块:光照数学必须在**线性**空间做(基色按 sRGB 解码、输出再编码)。
#   ⇒ 开着与关着**画面必须不同**(否则旋钮没接上)⇒ 且**掩码不动**(只改观测)。
"$RASTER" --pose "$WORK/cm_pose/pose/frame_00001.json" --out "$WORK/cm_on" \
  --map "$APP_MAP" --material-dsl apps/laser-engraver/materials \
  --geometry-assets apps/laser-engraver/assets/meshes \
  --texture-dir apps/laser-engraver/assets/tex \
  --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr \
  --color-management srgb --shading pbr --resolution 320x240 >"$WORK/cm_on.log" 2>&1
"$RASTER" --pose "$WORK/cm_pose/pose/frame_00001.json" --out "$WORK/cm_off" \
  --map "$APP_MAP" --material-dsl apps/laser-engraver/materials \
  --geometry-assets apps/laser-engraver/assets/meshes \
  --texture-dir apps/laser-engraver/assets/tex \
  --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr \
  --color-management none --shading pbr --resolution 320x240 >"$WORK/cm_off.log" 2>&1
if [ -f "$WORK/cm_on/raw/frame_00000.rgb" ] && [ -f "$WORK/cm_off/raw/frame_00000.rgb" ]; then
  # ★ 注意:在**平直着色**下 sRGB⇄线性是一次**往返** ⇒ 画面不变(这是对的:不受光的颜色不该变)
  #   ⇒ 要在**有光照**的路径(PBR/Lambert)上看差别。
  if cmp -s "$WORK/cm_on/raw/frame_00000.rgb" "$WORK/cm_off/raw/frame_00000.rgb"; then
    bad "色彩管理开着与关着**画面相同**(PBR 路径)⇒ 旋钮没接上"
  else
    ok "色彩管理(sRGB⇄线性)确实改变了画面"
  fi
  if cmp -s "$WORK/cm_on/raw/frame_00000.mask" "$WORK/cm_off/raw/frame_00000.mask"; then
    ok "色彩管理**不动掩码**(只改观测 ⇒ 反查链不破)"
  else
    bad "色彩管理动了掩码 ⇒ 越界了"
  fi
else
  bad "色彩管理自测渲染失败"
fi

# ================================================================
step "13m · 评审记录:格式 + **与判定记录物理分开**"
# ★ 评审记录(观测侧的"读解")**不是判定记录** ⇒ 两边不许互相引用。
if [ -d review ]; then
  if python3 tools/check_review_record.py --dir review >"$WORK/review.log" 2>&1; then
    ok "评审记录全过(格式 + 图像哈希 + 不带结论)"
    grep -c "" "$WORK/review.log" >/dev/null 2>&1
  else
    bad "评审记录没过:"
    head -8 "$WORK/review.log"
  fi
  # ★ 帧清单里**不得**引用评审记录(否则评审就混进证据链了)。
  if python3 - "$WORK/default/manifest.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    manifest = json.load(fh)
text = json.dumps(manifest, ensure_ascii=False)
problems = []
for key in ("review", "legibility", "aesthetic"):
    if f'"{key}"' in text:
        problems.append(f"帧清单里出现了 {key!r} ⇒ 评审不得进证据链")
sys.exit(1 if problems else 0)
PYEOF
  then
    ok "帧清单**不引用**评审记录(评审与判定物理分开)"
  else
    bad "帧清单引用了评审记录(评审混进了证据链)"
  fi
else
  ok "跳过(还没有评审记录目录)"
fi

# ================================================================
step "13n · A/B 实验台:刺激能生成 + 汇总器能跑"
# ★ 审美的度量要有**可运行的仪器**:这里验"刺激生成"与"汇总分析"两条路径都通
#   (用**合成答案**跑 ⇒ 不需要真人/真模型就能守住这条链)。
python3 - "$WORK/ab_variants.json" <<'PYEOF'
import json, sys
variants = [
    {"name": "baseline", "note": "基准", "flags": ["--preset", "quality"]},
    {"name": "flat_shading", "note": "平直着色(材质读不出来)", "flags": ["--preset", "quality", "--shading", "flat"]},
]
json.dump(variants, open(sys.argv[1], "w"), ensure_ascii=False)
PYEOF
./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
  --map apps/laser-engraver/catalog/visual-map.json \
  --shots apps/laser-engraver/catalog/shots.json --shot hero --steps 2 \
  --out "$WORK/ab_pose" >/dev/null 2>&1
if python3 tools/make_ab_pairs.py --name selftest --scene hero \
     --pose "$WORK/ab_pose/pose/frame_00001.json" --variants "$WORK/ab_variants.json" \
     --out "$WORK/ab_exp" --resolution 320x240 >"$WORK/ab.log" 2>&1; then
  ok "A/B 刺激与问卷生成成功"
  python3 - "$WORK/ab_exp" <<'PYEOF'
import json, os, sys
folder = sys.argv[1]
with open(os.path.join(folder, "pairs.json"), encoding="utf-8") as fh:
    manifest = json.load(fh)
answers = {
    "format": "simspace-ab-answers/1.0",
    "experiment": manifest["name"],
    "reviewer": {"kind": "human", "id": "selftest"},
    "answers": [
        {
            "pair": index, "preference": "A", "material_a": "喷漆钢板",
            "material_b": "说不清", "cleanliness_a": "正常使用",
            "cleanliness_b": "正常使用", "plausibility_a": "像照片",
            "plausibility_b": "像渲染",
        }
        for index in range(1, len(manifest["pairs"]) + 1)
    ],
}
json.dump(answers, open(os.path.join(folder, "answers_selftest.json"), "w"), ensure_ascii=False)
PYEOF
  if python3 tools/summarize_ab.py --experiment "$WORK/ab_exp" >"$WORK/ab_sum.log" 2>&1; then
    ok "汇总器能跑(偏好/辨识两条曲线 + 分离度)"
    grep -E "分得开|分不开|样本" "$WORK/ab_sum.log" | head -2
  else
    bad "汇总器跑不动:"; head -6 "$WORK/ab_sum.log"
  fi
else
  bad "A/B 刺激生成失败:"; head -6 "$WORK/ab.log"
fi

# ================================================================
step "14 · 资产清单:哈希 / 许可 / 引用键"
if python3 "$ROOT/tools/check_asset_manifest.py" apps/laser-engraver/assets/manifest.json >"$WORK/manifest.log" 2>&1; then
  ok "资产清单通过($(tail -1 "$WORK/manifest.log"))"
else
  bad "资产清单没过:$(tail -2 "$WORK/manifest.log")"
fi

# ================================================================
step "15 · 白盒:几何与色调映射的单元测试"
# ★ 要同时抓**编译错误**与**测试失败** —— 只 grep "FAILED" 会让"编译不过"**假通过**。
if [ -z "$CARGO" ]; then
  bad "找不到 cargo ⇒ 无法跑白盒测试(装个 Rust 工具链,或把 cargo 放进 PATH)"
elif (cd kernel-rs && "$CARGO" test --release > "$WORK/test.log" 2>&1); then
  ok "cargo test 全绿($(grep -c 'test result: ok' "$WORK/test.log") 组)"
else
  if grep -qE "^error" "$WORK/test.log"; then
    bad "cargo test **编译不过**:$(grep -m1 -E '^error' "$WORK/test.log")"
  elif grep -q "test result: FAILED" "$WORK/test.log"; then
    bad "cargo test 有失败项:$(grep -m1 'test result: FAILED' "$WORK/test.log")"
  else
    bad "cargo test 退出码非零(但没有失败/编译错误记录) ⇒ 末尾日志:$(tail -3 "$WORK/test.log" | tr '\n' ' ')"
  fi
fi

echo
# ★ 项数落盘(供 docs/design/selfcheck.py 廉价核对 README §3.1 的数字口径表 · ADR-0050 CP-1)
_COUNT=$PASSED
mkdir -p "$(dirname "$COUNT_FILE")" 2>/dev/null || true
printf '%s\n' "$_COUNT" > "$COUNT_FILE" 2>/dev/null || true

if [ "$FAIL" = "0" ]; then
  echo "✅ 渲染质量机检全绿(${_COUNT} 项)"
  exit 0
else
  echo "❌ 渲染质量机检有失败项"
  exit 1
fi
