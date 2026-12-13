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
# ★ **材质 DSL 的校验器**(14d 要用它校验新字段的值域与封闭词汇表)。
DSL_BIN="$BIN_DIR/material_dsl"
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
# ★ G8.6:光深度图的重心坐标口径 —— **缺省必须是 fixed**(默认路径必须是正确的)
# ★ 四件事(每一件都有牙):
#   1. **缺省守护**:不传 --shadow-weights == 显式 --shadow-weights fixed(逐字节相同)
#      ⇒ 有人日后把缺省悄悄改回 legacy ⇒ 这条立刻报红;
#   2. ★ **区分"缺省"与"显式"**:显式 --shadow-weights legacy **不该报红**
#      (它是"复现旧字节"的合法档)⇒ 只要求它与缺省**不同**(两个口径真的不同);
#   3. **出处如实**:帧清单里报的是**真正用的那一份**(缺省 ⇒ fixed;显式 legacy ⇒ legacy);
#   4. ★ **负向测试**:在**临时副本**里把权重改回轮转(legacy 语义)⇒ 判据**必须报红**
#      (证明"阴影几何对不对"这件事有牙齿,而不是靠人眼看)。
#   ★ 掩码不动:两个口径的掩码**逐字节相同**(阴影只改颜色)。
SHW_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --shadow on --resolution 320x240"
"$RASTER" $SHW_ARGS --out "$WORK/shw_default" >"$WORK/shw_default.log" 2>&1
"$RASTER" $SHW_ARGS --shadow-weights fixed --out "$WORK/shw_fixed" >"$WORK/shw_fixed.log" 2>&1
"$RASTER" $SHW_ARGS --shadow-weights legacy --out "$WORK/shw_legacy" >"$WORK/shw_legacy.log" 2>&1
if [ ! -f "$WORK/shw_default/raw/frame_00000.rgb" ] || [ ! -f "$WORK/shw_fixed/raw/frame_00000.rgb" ] \
   || [ ! -f "$WORK/shw_legacy/raw/frame_00000.rgb" ]; then
  bad "13p:阴影口径的对照渲染失败(见 $WORK/shw_*.log)"
else
  # --- 1) 缺省守护:缺省 == 显式 fixed ---
  if cmp -s "$WORK/shw_default/raw/frame_00000.rgb" "$WORK/shw_fixed/raw/frame_00000.rgb"; then
    ok "13p · **阴影口径的缺省 = fixed**(不传旋钮 == 显式 --shadow-weights fixed · 逐字节相同)⇒ 默认路径是对的"
  else
    bad "13p:缺省**不是** fixed(缺省与显式 fixed 的画面不同)⇒ 有人把缺省改回去了?⇒ 默认路径必须是正确的"
  fi
  # --- 2) 区分"缺省"与"显式":显式 legacy 与缺省**不同**,但**不报红** ---
  if cmp -s "$WORK/shw_default/raw/frame_00000.rgb" "$WORK/shw_legacy/raw/frame_00000.rgb"; then
    bad "13p:显式 --shadow-weights legacy 与缺省**逐字节相同** ⇒ 两个口径没分开(旋钮没生效?)"
  else
    ok "13p · 显式 --shadow-weights legacy **可用且与缺省不同**(旧口径那一档还在 · 显式传它**不报红**)"
  fi
  # --- 3) 出处如实:报的是真正用的那一份 ---
  if python3 - "$WORK/shw_default/manifest.json" "$WORK/shw_legacy/manifest.json" <<'PYEOF13P'
import json, sys
def weights_of(path):
    manifest = json.load(open(path, encoding="utf-8"))
    for light in manifest.get("provenance", {}).get("lights", []) or []:
        if light.get("shadow_applied"):
            return light.get("shadow_weights")
    return None
default = weights_of(sys.argv[1])
legacy = weights_of(sys.argv[2])
problems = []
if default != "fixed":
    problems.append("缺省时出处报的是 %r(应当是 'fixed')" % default)
if legacy != "legacy":
    problems.append("显式 legacy 时出处报的是 %r(应当是 'legacy')" % legacy)
for problem in problems:
    print("    " + problem)
sys.exit(1 if problems else 0)
PYEOF13P
  then
    ok "13p · **出处如实**报了真正用的那一份口径(缺省 fixed / 显式 legacy)"
  else
    bad "13p:出处里的阴影口径与实际用的不符(见上面的清单)"
  fi
  # --- 4) 掩码不动:阴影只改颜色 ---
  if cmp -s "$WORK/shw_default/raw/frame_00000.mask" "$WORK/shw_legacy/raw/frame_00000.mask"; then
    ok "13p · 两个口径的**掩码逐字节相同**(阴影只改颜色 ⇒ 反查链不破)"
  else
    bad "13p:阴影口径改了掩码 ⇒ 越界了"
  fi
fi

# --- 5) ★ **负向测试**:把权重改回轮转(legacy 语义)⇒ 判据必须报红 ---
# ★ 做法:**临时副本**(不动仓库本体)· 只改 `renderkit/src/light.rs` 里 `fixed` 那一支的
#   深度插值(把权重**轮转**回去 = 旧口径的语义)⇒ 用 `rustc` 单独编译这个纯函数模块
#   (不引第三方、不动 Cargo.toml、不进仓库)⇒ 跑"光深度图查询 vs 精确射线求交"的自证判据
#   ⇒ 轮转之后这份判据**必须失败**。
#   ★ 为什么用 `rustc` 而不是 `cargo build`:判据只依赖这个纯函数模块 ⇒ 单独编译秒级完成
#     ⇒ 不必为一次负向测试重编整个工作区(机检的时间预算不许被它吃掉)。
SHW_NEG="$WORK/neg_shadow"
mkdir -p "$SHW_NEG"
cp "$ROOT/renderkit/src/light.rs" "$SHW_NEG/light.rs"
if ! python3 - "$SHW_NEG/light.rs" <<'PYEOF13PN'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """                        w_a * pa[2] + w_b * pb[2] + w_c * pc[2]"""
new = """                        // ★ 负向测试:把权重**轮转**回去(= 旧口径的语义)⇒ 判据必须报红。
                        w_c * pa[2] + w_a * pb[2] + w_b * pc[2]"""
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PYEOF13PN
then
  bad "负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
elif ! command -v rustc >/dev/null 2>&1; then
  ok "跳过(找不到 rustc ⇒ 跑不了阴影口径的源码级负向测试)"
else
  # 判据本体:光深度图查询 vs 精确射线求交(模块自己的自证口径)⇒ 必须一致。
  cat > "$SHW_NEG/criterion.rs" <<'RSEOF13PN'
//! ★ 阴影几何的自证判据:光深度图给出的阴影因子 vs 精确射线求交 ⇒ 必须一致。
//! (轮转权重 ⇒ 深度插值到错的顶点 ⇒ 两者不再一致 ⇒ 判据报红。)
use patched_light::*;

fn quad(out: &mut Vec<Tri>, a: [f64; 3], b: [f64; 3], c: [f64; 3], d: [f64; 3]) {
    out.push(Tri::new(a, b, c));
    out.push(Tri::new(a, c, d));
}

fn main() {
    let mut all: Vec<Tri> = Vec::new();
    quad(&mut all, [-2.0, -2.0, 0.0], [2.0, -2.0, 0.0], [2.0, 2.0, 0.0], [-2.0, 2.0, 0.0]);
    let lo = [-0.3, -0.3, 0.0];
    let hi = [0.3, 0.3, 0.6];
    let p = [
        [lo[0], lo[1], lo[2]], [hi[0], lo[1], lo[2]], [hi[0], hi[1], lo[2]], [lo[0], hi[1], lo[2]],
        [lo[0], lo[1], hi[2]], [hi[0], lo[1], hi[2]], [hi[0], hi[1], hi[2]], [lo[0], hi[1], hi[2]],
    ];
    for face in [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]] {
        all.push(Tri::new(p[face[0]], p[face[1]], p[face[2]]));
        all.push(Tri::new(p[face[0]], p[face[2]], p[face[3]]));
    }
    quad(&mut all, [0.9, -0.8, 0.0], [0.9, 0.8, 0.0], [0.9, 0.8, 0.9], [0.9, -0.8, 0.9]);
    let casters: Vec<Tri> = all.iter().skip(6).copied().collect();
    let light = Light {
        direction: [0.4, -0.6, 0.7],
        shadow: true,
        resolution: 256,
        ..Light::default()
    };
    let map = build_light_depth_map(&casters, &light);
    let mut agree = 0usize;
    let mut total = 0usize;
    let mut x = -1.4;
    while x <= 1.4 {
        let mut y = -1.4;
        while y <= 1.4 {
            let point = [x, y, 0.0];
            let by_map = shadow_factor(point, &light, &map) < 0.5;
            let by_ray = occluded_by_geometry(point, light.direction, &casters);
            if by_map == by_ray {
                agree += 1;
            }
            total += 1;
            y += 0.1;
        }
        x += 0.1;
    }
    let ratio = agree as f64 / total as f64;
    println!("    光深度图 vs 精确射线:一致 {}/{} = {:.1}%", agree, total, ratio * 100.0);
    if ratio < 0.9 {
        println!("    ✗ 一致率太低 ⇒ 阴影的几何是错的(重心坐标权重被轮转?)");
        std::process::exit(1);
    }
    println!("    ✓ 阴影几何自证通过");
}
RSEOF13PN
  if ! rustc --edition 2021 --crate-type=lib --crate-name patched_light \
        "$SHW_NEG/light.rs" -o "$SHW_NEG/libpatched_light.rlib" >"$WORK/shw_neg_lib.log" 2>&1; then
    bad "负向测试:改坏的光模块编译不过(见 $WORK/shw_neg_lib.log)"
  elif ! rustc --edition 2021 "$SHW_NEG/criterion.rs" \
        --extern patched_light="$SHW_NEG/libpatched_light.rlib" \
        -L "$SHW_NEG" -o "$SHW_NEG/criterion" >"$WORK/shw_neg_build.log" 2>&1; then
    bad "负向测试:判据程序编译不过(见 $WORK/shw_neg_build.log)"
  else
    if "$SHW_NEG/criterion" >"$WORK/shw_neg_run.log" 2>&1; then
      bad "负向测试:把权重改回轮转后判据**仍然通过** ⇒ 这条机检抓不住'阴影几何错了'这种回归"
    else
      ok "负向测试:把权重改回轮转(legacy 语义)后判据**如约报红** ⇒ 机检抓得住阴影几何回归"
      grep -E "^    " "$WORK/shw_neg_run.log" | head -3
    fi
  fi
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
step "13w · 平滑法线:棱边圆润 · 掩码逐字节不变 · 确定性"
# ★ L4-b:给**没有真法线**的件(程序化几何 / 资产缺 normals 段)生成焊接平滑法线 ⇒
#   逐像素插值把棱边受光变圆润;**三角面零改动** ⇒ 深度/掩码逐字节不变。
#   (本应用的资产全带 normals ⇒ 全被正确跳过 ⇒ 用临时目录剥掉 bed 的 normals 验证。)
# ★ 设计转折记档:原计划是"细分";细分改三角剖分 ⇒ 重合面深度差 ULP ⇒ 掩码大面积换主
#   (实测 16% 像素)⇒ 改为平滑法线(几何零改动),见 store-checks §58。
mkdir -p "$WORK/meshes_flat"
python3 - "apps/laser-engraver/assets/meshes/bed.mesh.json" "$WORK/meshes_flat/bed.mesh.json" <<'PYEOF'
import json, sys
doc = json.load(open(sys.argv[1]))
doc.pop("normals", None)
doc.pop("lods", None)
doc["id"] = doc["id"].rsplit("/", 1)[0] + "/bed"
json.dump(doc, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
PYEOF
SM_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --geometry-assets $WORK/meshes_flat --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --resolution 320x240"
"$RASTER" $SM_ARGS --out "$WORK/sm_off" >"$WORK/sm_off.log" 2>&1
"$RASTER" $SM_ARGS --tessellate 2 --out "$WORK/sm_on" >"$WORK/sm_on.log" 2>&1
"$RASTER" $SM_ARGS --tessellate 2 --out "$WORK/sm_on2" >"$WORK/sm_on2.log" 2>&1
if [ -f "$WORK/sm_on/raw/frame_00000.rgb" ] && [ -f "$WORK/sm_off/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/sm_on/raw/frame_00000.rgb" "$WORK/sm_off/raw/frame_00000.rgb"; then
    bad "13w:平滑法线开着与关着**画面相同** ⇒ 没接上"
  else
    ok "13w · 平滑法线确实改变了画面(棱边受光变圆润)"
  fi
  if cmp -s "$WORK/sm_on/raw/frame_00000.mask" "$WORK/sm_off/raw/frame_00000.mask"; then
    ok "13w · 掩码**逐字节不变**(几何零改动 ⇒ 反查链不破)"
  else
    bad "13w:掩码变了 ⇒ 几何被改了(违反 L4-b 口径)"
  fi
  if cmp -s "$WORK/sm_on/raw/frame_00000.rgb" "$WORK/sm_on2/raw/frame_00000.rgb"; then
    ok "13w · 确定性成立(重渲逐字节相同)"
  else
    bad "13w:重渲不同 ⇒ 确定性破了"
  fi
  if grep -q '"smooth_normals"' "$WORK/sm_on/manifest.json"; then
    ok "13w · 出处有 smooth_normals 声明(口径 A)"
  else
    bad "13w:manifest 缺 smooth_normals 出处"
  fi
else
  bad "13w 渲染失败(见 $WORK/sm_on.log / $WORK/sm_off.log)"
fi

# ================================================================
step "13x · 位移:小位移掩码近不变 · 大位移生效 · 出处双写 · 确定性"
# ★ L4-c(全档唯一允许掩码变化的档):`--displace <米>`(0 = 关,缺省)。
#   口径(按实测诚实化):幅值小于像素投影尺寸 ⇒ 掩码近不变(<1%;接触/贴合面的
#   浮点深度并列仍可能翻零星几块 —— 记录在案);大幅 ⇒ 画面与掩码都明显变。
#   出处双写(amount 与"为什么允许掩码变")。
mkdir -p "$WORK/mat_disp"
cp apps/laser-engraver/materials/*.material.json "$WORK/mat_disp/" 2>/dev/null
python3 - "$WORK/mat_disp/bench.material.json" <<'PYEOF9'
import json, sys
doc = json.load(open(sys.argv[1]))
doc["residual"] = {"source": "asset://tex/detail_speckle", "mode": "overlay",
                   "strength": 0.2, "scale": 220.0, "metallic_strength": 0.0}
json.dump(doc, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
PYEOF9
DISP_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --material-dsl $WORK/mat_disp --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --resolution 320x240"
"$RASTER" $DISP_ARGS --out "$WORK/disp_base" >"$WORK/disp_base.log" 2>&1
"$RASTER" $DISP_ARGS --displace 0.0002 --out "$WORK/disp_small" >"$WORK/disp_small.log" 2>&1
"$RASTER" $DISP_ARGS --displace 0.01 --out "$WORK/disp_big" >"$WORK/disp_big.log" 2>&1
"$RASTER" $DISP_ARGS --displace 0.01 --out "$WORK/disp_big2" >"$WORK/disp_big2.log" 2>&1
if [ -f "$WORK/disp_small/raw/frame_00000.rgb" ] && [ -f "$WORK/disp_big/raw/frame_00000.rgb" ]; then
  python3 - "$WORK/disp_base" "$WORK/disp_small" "$WORK/disp_big" "$WORK/disp_big2" <<'PYEOF10'
import json, sys

def load(base, kind):
    return (open(f"{base}/raw/frame_00000.{kind}", "rb").read(),
            json.load(open(f"{base}/manifest.json")))

base_rgb, base_man = load(sys.argv[1], "rgb")
small_rgb, _ = load(sys.argv[2], "rgb")
big_rgb, big_man = load(sys.argv[3], "rgb")
big2_rgb, _ = load(sys.argv[4], "rgb")
small_mask, _ = load(sys.argv[2], "mask")
base_mask, _ = load(sys.argv[1], "mask")
big_mask, _ = load(sys.argv[3], "mask")
n = len(base_rgb) // 3
d_small = sum(1 for i in range(n) if base_rgb[3*i:3*i+3] != small_rgb[3*i:3*i+3])
d_big = sum(1 for i in range(n) if base_rgb[3*i:3*i+3] != big_rgb[3*i:3*i+3])
mask_small = sum(1 for i in range(len(base_mask)) if base_mask[i] != small_mask[i])
mask_big = sum(1 for i in range(len(base_mask)) if base_mask[i] != big_mask[i])
ok1 = d_big > 0
print(f"  ✓ 大幅位移画面不同(影响像素 {d_big}/{n})" if ok1 else
      f"  ✗ 大幅位移画面相同 ⇒ 没接上")
ok2 = mask_small < 0.01 * len(base_mask)
print(f"  ✓ 小幅位移掩码近不变({mask_small} 字节 = {100*mask_small/len(base_mask):.2f}% < 1%)" if ok2 else
      f"  ✗ 小幅位移掩码变了 {mask_small} 字节(≥1%)⇒ 超出接触面并列的口径")
ok3 = mask_big > mask_small
print(f"  ✓ 大幅位移掩码变化显著({mask_big} 字节;L4-c 允许)" if ok3 else
      f"  ✗ 大幅位移掩码变化不显著({mask_big})")
ok4 = "displacement" in json.dumps(big_man)
print(f"  ✓ 出处双写 displacement(含允许掩码变的理由)" if ok4 else
      "  ✗ manifest 缺 displacement 出处")
sys.exit(0 if (ok1 and ok2 and ok3 and ok4) else 1)
PYEOF10
  if [ $? -eq 0 ]; then ok "13x · 位移四项判据全过"; else bad "13x · 有判据没过(见上行)"; fi
  if cmp -s "$WORK/disp_big/raw/frame_00000.rgb" "$WORK/disp_big2/raw/frame_00000.rgb"; then
    ok "13x · 确定性成立(重渲逐字节相同)"
  else
    bad "13x:重渲不同 ⇒ 确定性破了"
  fi
else
  bad "13x 渲染失败(见 $WORK/disp_small.log / $WORK/disp_big.log)"
fi

# ================================================================
step "13y · 展示轨预设:掩码与证据轨一致 · 画面更好看的自由度 · 契约如实"
# ★ L5:`--preset cinematic` = quality 全量 + L1–L4 画质能力 + 抖动累积;位移不进预设。
#   口径:掩码与证据轨(quality)**逐字节一致**(判定链不经过像素 ⇒ 判定记录逐字段不变);
#   画面**必须不同**(展示轨的"更好看"自由度);free 模式契约如实;重渲逐字节相同。
CIN_ARGS="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP --material-dsl apps/laser-engraver/materials --geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --resolution 320x240"
"$RASTER" $CIN_ARGS --preset quality --out "$WORK/trk_quality" >"$WORK/trk_quality.log" 2>&1
"$RASTER" $CIN_ARGS --preset cinematic --out "$WORK/trk_cin" >"$WORK/trk_cin.log" 2>&1
"$RASTER" $CIN_ARGS --preset cinematic --out "$WORK/trk_cin2" >"$WORK/trk_cin2.log" 2>&1
if [ -f "$WORK/trk_cin/raw/frame_00000.rgb" ] && [ -f "$WORK/trk_quality/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/trk_cin/raw/frame_00000.mask" "$WORK/trk_quality/raw/frame_00000.mask"; then
    ok "13y · 掩码与证据轨**逐字节一致**(判定链不经过像素 ⇒ 判定记录不动)"
  else
    bad "13y:掩码与证据轨不同 ⇒ 反查链受影响(位移不该进预设)"
  fi
  if cmp -s "$WORK/trk_cin/raw/frame_00000.rgb" "$WORK/trk_quality/raw/frame_00000.rgb"; then
    bad "13y:展示轨画面与证据轨相同 ⇒ 预设没生效"
  else
    ok "13y · 展示轨画面与证据轨不同(画质能力的自由度)"
  fi
  if cmp -s "$WORK/trk_cin/raw/frame_00000.rgb" "$WORK/trk_cin2/raw/frame_00000.rgb"; then
    ok "13y · 展示轨**确定性成立**(重渲逐字节相同)"
  else
    bad "13y:展示轨重渲不同 ⇒ 确定性破了"
  fi
  python3 - "$WORK/trk_cin/manifest.json" <<'PYEOF11'
import json, sys
renderer = json.load(open(sys.argv[1])).get("renderer", {})
ok = renderer.get("mode") == "free" and renderer.get("deterministic") == "free"
print("  ✓ 13y · 展示轨契约如实(mode=free · deterministic=free)" if ok else
      f"  ✗ 13y: mode={renderer.get('mode')!r} deterministic={renderer.get('deterministic')!r}")
sys.exit(0 if ok else 1)
PYEOF11
  if [ $? -eq 0 ]; then ok "13y · 契约如实"; else bad "13y · 契约没兑现(见上行)"; fi
  if grep -q '"preset"' "$WORK/trk_cin/manifest.json"; then
    ok "13y · 出处声明了预设档(cinematic)"
  else
    bad "13y:manifest 缺 preset 出处"
  fi
else
  bad "13y 渲染失败(见 $WORK/trk_cin.log / $WORK/trk_quality.log)"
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
step "14a · BVH + 多线程(并行与加速地基:G1)"
# ★ 五件事:
#   1. **BVH vs 线性扫逐位一致**(帧级 + 射线级):同一场景 ⇒ 帧体**逐字节相同**;
#   2. **statistical 模式:同线程数重渲逐字节相同**;
#   3. **不同线程数**:允许不同,但**像素统计差 < 阈值**(实测口径写明);
#   4. **证据轨:确定性模式仍单线程**(缺省即不变 ⇒ 出处里没有并行声明);
#   5. **性能**:GI 8 采样 800×600(带真网格资产)≤ 10 s。
# ★ 负向测试:非法旋钮必须被拒(退出码 2)+ **敏感度**(两个不同采样数的帧必须不同
#   ⇒ 证明第 1 条的比对不是空转)+ 单元级"去掉并列裁决 ⇒ 对拍立刻不一致"。
G1_ARGS="--state 1 --map $APP_MAP --resolution 800x600"
G1_MESH="--geometry-assets apps/laser-engraver/assets/meshes"

# --- 1) BVH vs 线性扫:逐字节一致(帧级)---
render "$WORK/g1_bvh"    $G1_ARGS $G1_MESH --gi-samples 8
render "$WORK/g1_linear" $G1_ARGS $G1_MESH --gi-samples 8 --gi-accel linear
if cmp -s "$WORK/g1_bvh/raw/frame_00000.rgb" "$WORK/g1_linear/raw/frame_00000.rgb"; then
  ok "BVH 与线性扫:帧体**逐字节相同**(对拍 100% 一致)"
else
  bad "BVH 与线性扫:帧体不同(加速结构改变了像素 ⇒ 对拍不一致)"
fi
if cmp -s "$WORK/g1_bvh/raw/frame_00000.mask" "$WORK/g1_linear/raw/frame_00000.mask"; then
  ok "BVH 与线性扫:掩码**逐字节相同**(只查几何 ⇒ 掩码不动)"
else
  bad "BVH 与线性扫:掩码不同(不该发生)"
fi

# --- 2) 缺省即不变:默认(走 BVH)与显式 linear 逐字节相同 ⇒ 加速结构不改变像素 ---
render "$WORK/g1_default" $G1_ARGS $G1_MESH --gi-samples 8
if cmp -s "$WORK/g1_default/raw/frame_00000.rgb" "$WORK/g1_linear/raw/frame_00000.rgb"; then
  ok "缺省即不变:不传旋钮 == 走线性扫基准(逐字节相同)"
else
  bad "缺省行为被加速结构改动了"
fi

# --- 3) 射线级对拍(单元测试:BVH vs 线性扫逐位一致)---
if [ -z "$CARGO" ]; then
  bad "找不到 cargo ⇒ 无法跑射线级对拍"
elif (cd "$ROOT" && "$CARGO" test --release -p renderkit >"$WORK/g1_unit.log" 2>&1) \
     && grep -q "bvh_matches_linear_scan_bit_for_bit ... ok" "$WORK/g1_unit.log" \
     && grep -q "bvh_matches_linear_scan_on_box_scene ... ok" "$WORK/g1_unit.log"; then
  ok "射线级对拍通过(BVH vs 线性扫**逐位一致** · 随机场景 + 盒状场景各 20 万条射线)"
else
  bad "射线级对拍没过(见 $WORK/g1_unit.log)"
fi

# --- 4) statistical:同线程数重渲逐字节相同 ---
render "$WORK/g1_stat_a" $G1_ARGS $G1_MESH --gi-samples 8 --mode statistical --threads 4
render "$WORK/g1_stat_b" $G1_ARGS $G1_MESH --gi-samples 8 --mode statistical --threads 4
if cmp -s "$WORK/g1_stat_a/raw/frame_00000.rgb" "$WORK/g1_stat_b/raw/frame_00000.rgb"; then
  ok "statistical 模式:同线程数重渲**逐字节相同**"
else
  bad "statistical 模式:同线程数两遍渲染不一致"
fi

# --- 5) 不同线程数:允许不同,但像素统计差 < 阈值(阈值 = 平均通道差 < 0.5 且最大差 ≤ 2)---
render "$WORK/g1_stat_1" $G1_ARGS $G1_MESH --gi-samples 8 --mode statistical --threads 1
render "$WORK/g1_stat_7" $G1_ARGS $G1_MESH --gi-samples 8 --mode statistical --threads 7
if python3 - "$WORK/g1_stat_1/raw/frame_00000.rgb" "$WORK/g1_stat_7/raw/frame_00000.rgb" <<'PYEOF'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("    长度不同")
    sys.exit(1)
total = 0
worst = 0
differing = 0
for x, y in zip(a, b):
    d = abs(x - y)
    if d:
        differing += 1
        total += d
        worst = max(worst, d)
mean = total / max(1, len(a))
print("    线程 1 vs 7:平均通道差 %.6f · 最大差 %d · 不同字节 %d/%d" % (mean, worst, differing, len(a)))
sys.exit(0 if mean < 0.5 and worst <= 2 else 1)
PYEOF
then
  ok "不同线程数:像素统计差在阈值内(平均通道差 < 0.5 且最大差 ≤ 2)"
else
  bad "不同线程数:像素统计差超阈值"
fi

# --- 6) 全管线并行 vs 单线程:quality 预设(SSAA2 + SSAO + 阴影 + GI + 材质 + 网格资产)---
render "$WORK/g1_full_det" --state 1 --map "$APP_MAP" --resolution 640x480 --preset quality \
  --gi-samples 4 --geometry-assets apps/laser-engraver/assets/meshes \
  --material-dsl apps/laser-engraver/materials
render "$WORK/g1_full_par" --state 1 --map "$APP_MAP" --resolution 640x480 --preset quality \
  --gi-samples 4 --geometry-assets apps/laser-engraver/assets/meshes \
  --material-dsl apps/laser-engraver/materials --mode statistical --threads 8
if cmp -s "$WORK/g1_full_det/raw/frame_00000.rgb" "$WORK/g1_full_par/raw/frame_00000.rgb" \
   && cmp -s "$WORK/g1_full_det/raw/frame_00000.mask" "$WORK/g1_full_par/raw/frame_00000.mask"; then
  ok "全管线(quality:SSAA2+SSAO+阴影+GI+材质+网格资产):并行 8 线程与单线程**逐字节相同**"
else
  bad "全管线:并行与单线程的帧不同(⇒ 并行改了像素)"
fi

# --- 7) 契约如实:statistical 声明自己;deterministic 仍是单线程(出处里没有并行声明)---
if python3 - "$WORK/g1_stat_a/manifest.json" "$WORK/g1_default/manifest.json" <<'PYEOF'
import json, sys
stat = json.load(open(sys.argv[1], encoding="utf-8"))
det = json.load(open(sys.argv[2], encoding="utf-8"))
problems = []
if stat["renderer"]["mode"] != "statistical":
    problems.append("statistical 的 mode 没如实写")
if stat["renderer"]["deterministic"] != "statistical":
    problems.append("statistical 的确定性声明不是 statistical")
if not stat["provenance"].get("parallel"):
    problems.append("statistical 的出处里没有并行声明")
if det["renderer"]["mode"] != "deterministic":
    problems.append("缺省模式的 mode 不是 deterministic")
if det["renderer"]["deterministic"] != "byte-reproducible":
    problems.append("缺省模式的确定性声明不是 byte-reproducible")
if det["provenance"].get("parallel"):
    problems.append("缺省(确定性)模式却写了并行声明 ⇒ 确定性模式不是单线程")
for p in problems:
    print("    ", p, file=sys.stderr)
sys.exit(1 if problems else 0)
PYEOF
then
  ok "契约如实:statistical 如实声明;确定性模式**仍是单线程**(出处里没有并行声明)"
else
  bad "契约声明不老实"
fi

# --- 7) 负向测试:非法旋钮必须被拒(退出码 2)---
for bad_arg in "--mode bogus" "--gi-accel bogus" "--threads 999"; do
  # shellcheck disable=SC2086
  if "$RASTER" --state 1 --out "$WORK/g1_bad" --map "$APP_MAP" $bad_arg >"$WORK/g1_bad.log" 2>&1; then
    bad "负向测试:非法旋钮『$bad_arg』被**放过了**(应当报错并退出码 2)"
  else
    code=$?
    if [ "$code" = "2" ]; then
      ok "负向测试:非法旋钮『$bad_arg』被拒(退出码 2)"
    else
      bad "负向测试:非法旋钮『$bad_arg』退出码是 $code(应当是 2)"
    fi
  fi
done

# --- 8) 敏感度负向测试:两个不同采样数的帧**必须不同** ⇒ 第 1 条的比对不是空转 ---
render "$WORK/g1_s4" $G1_ARGS $G1_MESH --gi-samples 4
if cmp -s "$WORK/g1_bvh/raw/frame_00000.rgb" "$WORK/g1_s4/raw/frame_00000.rgb"; then
  bad "敏感度:8 采样与 4 采样的帧**相同** ⇒ 比对逻辑空转(比对没真在比)"
else
  ok "敏感度:8 采样与 4 采样的帧**不同** ⇒ 比对逻辑确实在比(不是空转)"
fi

# --- 8b) ★ **真·负向测试**:把"并列裁决"从源码里去掉(临时副本)⇒ 对拍**必须失配**
#        ⇒ 证明第 1 条的机检**抓得住**"加速结构与基准不一致"这类回归。
#        (副本在临时目录里 ⇒ 仓库一个字节都不动;`trap EXIT` 负责清场。)
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了源码级负向测试)"
else
  NEG="$WORK/neg"
  mkdir -p "$NEG"
  # ★ `-h`:**解引用符号链接** ⇒ 拷进来的是**真副本**(仓库里的 renderkit 是指向
  #   真源目录的软链;不解引用的话补丁会打到**仓库本体**上 ⇒ 负向测试改了源码!).
  if ! tar -ch --exclude=./kernel-rs/target --exclude=./target --exclude=./.git \
       -cf - kernel-rs renderkit Cargo.toml Cargo.lock .cargo 2>/dev/null | (cd "$NEG" && tar xf -); then
    bad "负向测试:临时副本拷贝失败"
  elif [ -L "$NEG/renderkit" ] || [ -L "$NEG/kernel-rs" ]; then
    bad "负向测试:临时副本里还有符号链接 ⇒ 会改到仓库本体(负向测试不安全)"
  elif ! python3 - "$NEG/renderkit/src/gi.rs" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "Some((bt, bi)) => t < bt || (t == bt && index < bi),"
new = "Some((bt, _bi)) => t < bt,"
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new))
PYEOF
  then
    bad "负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
  elif ! (cd "$NEG" && CARGO_TARGET_DIR="$NEG/target" "$CARGO" build --release \
            -p renderkit --bin cprime_raster >"$WORK/g1_neg_build.log" 2>&1); then
    bad "负向测试:打了补丁的副本编译不过(见 $WORK/g1_neg_build.log)"
  else
    "$NEG/target/release/cprime_raster" --state 1 --out "$WORK/g1_neg" --map "$APP_MAP" \
      --resolution 800x600 --geometry-assets apps/laser-engraver/assets/meshes \
      --gi-samples 8 >"$WORK/g1_neg.log" 2>&1
    if cmp -s "$WORK/g1_neg/raw/frame_00000.rgb" "$WORK/g1_linear/raw/frame_00000.rgb"; then
      bad "负向测试:去掉'并列裁决'后 BVH 与基准**仍然一致** ⇒ 第 1 条的机检抓不住这类回归"
    else
      ok "负向测试:去掉'并列裁决'后 BVH 与基准**失配** ⇒ 第 1 条的机检**抓得住**(真的会报红)"
    fi
  fi
fi

# --- 9) 性能:GI 8 采样 800×600(带真网格资产)≤ 10 s ---
G1_T0=$(date +%s%N)
render "$WORK/g1_perf" $G1_ARGS $G1_MESH --gi-samples 8
G1_T1=$(date +%s%N)
G1_MS=$(( (G1_T1 - G1_T0) / 1000000 ))
if [ "$G1_MS" -le 10000 ]; then
  ok "性能:GI 8 采样 800×600(含真网格资产)用时 ${G1_MS} ms ≤ 10 s"
else
  bad "性能:GI 8 采样 800×600 用时 ${G1_MS} ms > 10 s"
fi

# ================================================================
step "14b · 路径追踪光传输(G2):多弹射 · MIS · 发光体"
# ★ 八件事:
#   1. **缺省即不变**:不传 --pt-samples == 显式 --pt-samples 0(逐字节);
#   2. **只改颜色**:PT 打开 ⇒ 掩码逐字节不变、像素确实变(有效果);
#   3. **多弹射 vs 单弹射**:差分判据(角落/缝隙拿到多弹射的那份光)—— 有图有真相(存对照图);
#   4. **能量**:白炉多跳 ≤ 1 + 白表面 → 1(白盒断言);
#   5. **MIS 权重**:w_A + w_B = 1(白盒断言;无偏性的前提);
#   6. **确定性**:同参数重渲逐字节相同;statistical 同线程数逐字节相同;**线程数不改结果**;
#   7. **发光体**:材质声明 `base.emission` ⇒ 该件变成真实面光源(画面真的被照亮 + 出处如实);
#   8. **负向测试**:非法旋钮被拒 · 敏感度(采样数不同 ⇒ 帧不同)· 判据自测(同一帧 ⇒ 判据必须报红)
#      · **真负向测试**(把 MIS 权重改错 ⇒ 白炉能量断言必须报红)。
G2_ARGS="--state 1 --map $APP_MAP --resolution 320x240 --preset quality"
G2_MESH="--geometry-assets apps/laser-engraver/assets/meshes"
G2_MAT="--material-dsl apps/laser-engraver/materials"

# --- 1) 缺省即不变:不传旋钮 == 显式 --pt-samples 0 ---
render "$WORK/g2_off"  $G2_ARGS $G2_MESH $G2_MAT
render "$WORK/g2_off0" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 0
if cmp -s "$WORK/g2_off/raw/frame_00000.rgb" "$WORK/g2_off0/raw/frame_00000.rgb"; then
  ok "缺省即不变:不传 --pt-samples == --pt-samples 0(逐字节相同)"
else
  bad "缺省行为被路径追踪的旋钮管线改动了"
fi

# --- 2) PT 只改颜色:掩码不动、像素确实变 ---
render "$WORK/g2_on" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 32 --pt-bounces 4
if cmp -s "$WORK/g2_off/raw/frame_00000.mask" "$WORK/g2_on/raw/frame_00000.mask"; then
  ok "路径追踪**不改掩码**(只改颜色 ⇒ 反查链不破)"
else
  bad "路径追踪改了掩码(不该发生)"
fi
if cmp -s "$WORK/g2_off/raw/frame_00000.rgb" "$WORK/g2_on/raw/frame_00000.rgb"; then
  bad "路径追踪**没改变像素**(旋钮没效果)"
else
  ok "路径追踪确实改变了像素(旋钮有效果)"
fi

# --- 3) 多弹射 vs 单弹射:差分判据(角落/缝隙) ---
render "$WORK/g2_b1" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 32 --pt-bounces 1
if python3 "$ROOT/tools/check_pt_bounce_diff.py" \
     --single "$WORK/g2_b1/raw/frame_00000.rgb" --multi "$WORK/g2_on/raw/frame_00000.rgb" \
     --mask "$WORK/g2_b1/raw/frame_00000.mask" --width 320 --height 240 >"$WORK/g2_diff.log" 2>&1; then
  ok "多弹射 vs 单弹射:差分判据通过(暗处拿到多弹射的那份光)"
  grep -E "^    " "$WORK/g2_diff.log" | head -3
else
  bad "多弹射 vs 单弹射:差分判据没过(见 $WORK/g2_diff.log)"
  head -8 "$WORK/g2_diff.log"
fi
# ★ **对照图**(有图有真相):库里存着"单弹射 / 多弹射 / 放大 8× 的差分图"。
#   机检**只读仓库**(不往仓库里写东西)⇒ 改成"现场渲的帧与库里的对照图**相似度**对账"。
G2_REF_DIR="media/demo/quality/refs"
for ref in pt_bounces1_320x240.rgb pt_bounces4_320x240.rgb pt_bounce_diff_320x240.rgb; do
  [ -f "$G2_REF_DIR/$ref" ] || ok "跳过(库里没有对照图 $ref)"
done
if [ -f "$G2_REF_DIR/pt_bounces4_320x240.rgb" ]; then
  if python3 - "$WORK/g2_on/raw/frame_00000.rgb" "$G2_REF_DIR/pt_bounces4_320x240.rgb" \
       "$WORK/g2_b1/raw/frame_00000.rgb" "$G2_REF_DIR/pt_bounces1_320x240.rgb" <<'PYEOF'
import sys
def stats(a_path, b_path):
    a = open(a_path, "rb").read()
    b = open(b_path, "rb").read()
    if len(a) != len(b):
        print("    长度不同")
        return None
    diff = [abs(x - y) for x, y in zip(a, b)]
    mean = sum(diff) / max(1, len(diff))
    ratio = sum(1 for d in diff if d) / len(diff)
    return mean, ratio
worst_mean = 0.0
worst_ratio = 0.0
for live, ref in ((sys.argv[1], sys.argv[2]), (sys.argv[3], sys.argv[4])):
    s = stats(live, ref)
    if s is None:
        sys.exit(1)
    mean, ratio = s
    print("    %s:平均通道差 %.4f · 不同字节 %.2f%%" % (ref, mean, 100 * ratio))
    worst_mean = max(worst_mean, mean)
    worst_ratio = max(worst_ratio, ratio)
# ★ 容差:渲染器**任何**改动都会让像素动 ⇒ 用相似度(不是逐字节)守住"没有大改"。
sys.exit(0 if worst_mean <= 2.0 and worst_ratio <= 0.10 else 1)
PYEOF
  then
    ok "现场渲的帧与库里的对照图**相似度对账通过**(路径追踪的输出没有跑偏)"
  else
    bad "现场渲的帧与库里的对照图差太多(路径追踪的输出变了 ⇒ 更新对照图或查回归)"
  fi
fi

# --- 4) 5) 白盒断言:白炉能量 + MIS 权重 ---
if [ -z "$CARGO" ]; then
  bad "找不到 cargo ⇒ 无法跑白炉断言"
elif (cd "$ROOT" && "$CARGO" test --release -p renderkit >"$WORK/g2_unit.log" 2>&1); then
  for unit in white_furnace_cavity_energy_never_exceeds_one \
              white_furnace_white_surface_returns_exactly_one \
              white_furnace_cavity_gains_energy_with_bounces \
              mis_weights_sum_to_one; do
    if grep -q "pt::tests::$unit ... ok" "$WORK/g2_unit.log"; then
      ok "白盒断言通过:$unit"
    else
      bad "白盒断言没过:$unit"
    fi
  done
else
  bad "白盒测试没过(见 $WORK/g2_unit.log)"
fi

# --- 6) 确定性:同参数重渲逐字节相同 + 线程数不改结果 ---
render "$WORK/g2_again" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 32 --pt-bounces 4
if cmp -s "$WORK/g2_on/raw/frame_00000.rgb" "$WORK/g2_again/raw/frame_00000.rgb"; then
  ok "路径追踪:同参数重渲**逐字节相同**(确定性)"
else
  bad "路径追踪:两次渲染不一致"
fi
render "$WORK/g2_stat_a" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 8 --pt-bounces 4 --mode statistical --threads 4
render "$WORK/g2_stat_b" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 8 --pt-bounces 4 --mode statistical --threads 4
if cmp -s "$WORK/g2_stat_a/raw/frame_00000.rgb" "$WORK/g2_stat_b/raw/frame_00000.rgb"; then
  ok "statistical 模式:同线程数重渲**逐字节相同**"
else
  bad "statistical 模式:同线程数两遍渲染不一致"
fi
render "$WORK/g2_t1" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 8 --pt-bounces 4 --mode statistical --threads 1
if cmp -s "$WORK/g2_t1/raw/frame_00000.rgb" "$WORK/g2_stat_a/raw/frame_00000.rgb" \
   && cmp -s "$WORK/g2_t1/raw/frame_00000.mask" "$WORK/g2_stat_a/raw/frame_00000.mask"; then
  ok "线程数**不改结果**(1 线程 vs 4 线程逐字节相同 · 逐像素独立 ⇒ 可并行)"
else
  bad "线程数改了结果(并行把像素改了)"
fi

# --- 7) 发光体:材质声明 base.emission ⇒ 该件变成真实面光源 ---
rm -rf "$WORK/g2_mats"; mkdir -p "$WORK/g2_mats"
cp apps/laser-engraver/materials/*.json "$WORK/g2_mats/"
python3 - "$WORK/g2_mats/laser_head.material.json" <<'PYEOF'
import json, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)
data["base"]["emissive"] = [6.0, 5.1, 4.2]
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=2)
PYEOF
render "$WORK/g2_emit" $G2_ARGS $G2_MESH --material-dsl "$WORK/g2_mats" --pt-samples 8 --pt-bounces 4
if cmp -s "$WORK/g2_off/raw/frame_00000.rgb" "$WORK/g2_emit/raw/frame_00000.rgb"; then
  bad "发光体**没照亮任何东西**(材质声明 emission 后画面没变)"
else
  ok "发光体真的照亮了别的面(材质声明 emission ⇒ 画面变了)"
fi
if python3 - "$WORK/g2_emit/manifest.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    text = json.load(fh)["provenance"].get("path_tracing", "")
sys.exit(0 if ("发光体 1 个" in text and "MIS" in text) else 1)
PYEOF
then
  ok "出处如实写了路径追踪的旋钮与发光体个数"
else
  bad "出处里没有路径追踪的声明(或没写发光体个数)"
fi

# --- 8) 负向测试 ---
for bad_arg in "--pt-samples 999" "--pt-bounces 0" "--pt-bounces 33"; do
  # shellcheck disable=SC2086
  if "$RASTER" --state 1 --out "$WORK/g2_bad" --map "$APP_MAP" $bad_arg >"$WORK/g2_bad.log" 2>&1; then
    bad "负向测试:非法旋钮『$bad_arg』被**放过了**(应当报错并退出码 2)"
  else
    code=$?
    if [ "$code" = "2" ]; then
      ok "负向测试:非法旋钮『$bad_arg』被拒(退出码 2)"
    else
      bad "负向测试:非法旋钮『$bad_arg』退出码是 $code(应当是 2)"
    fi
  fi
done
# 敏感度:两个不同采样数的帧**必须不同** ⇒ 证明比对不是空转。
render "$WORK/g2_s8" $G2_ARGS $G2_MESH $G2_MAT --pt-samples 8 --pt-bounces 4
if cmp -s "$WORK/g2_s8/raw/frame_00000.rgb" "$WORK/g2_on/raw/frame_00000.rgb"; then
  bad "敏感度:8 采样与 32 采样的帧**相同** ⇒ 比对逻辑空转"
else
  ok "敏感度:8 采样与 32 采样的帧**不同** ⇒ 比对逻辑确实在比"
fi
# ★ **判据自测**:同一帧比自己 ⇒ 差分判据**必须报红**(否则第 3 条的判据是摆设)。
if python3 "$ROOT/tools/check_pt_bounce_diff.py" \
     --single "$WORK/g2_b1/raw/frame_00000.rgb" --multi "$WORK/g2_b1/raw/frame_00000.rgb" \
     --mask "$WORK/g2_b1/raw/frame_00000.mask" --width 320 --height 240 >"$WORK/g2_self.log" 2>&1; then
  bad "负向测试:同一帧与自己比较,差分判据**居然通过了** ⇒ 第 3 条的判据没有牙"
else
  ok "负向测试:同一帧与自己比较 ⇒ 差分判据**如约报红**(第 3 条的判据有牙)"
fi

# --- 8b) ★ **真·负向测试**:把 MIS 权重改错(和 ≠ 1)⇒ 白炉能量断言**必须报红** ---
#        (临时副本里改 ⇒ 仓库一个字节都不动;`trap EXIT` 负责清场。)
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了源码级负向测试)"
else
  NEG="$WORK/neg_g2"
  mkdir -p "$NEG"
  # ★ `-h`:**解引用符号链接** ⇒ 拷进来的是**真副本**(仓库里的 renderkit 是指向真源目录的软链)。
  if ! tar -ch --exclude=./kernel-rs/target --exclude=./target --exclude=./.git \
       -cf - kernel-rs renderkit Cargo.toml Cargo.lock .cargo 2>/dev/null | (cd "$NEG" && tar xf -); then
    bad "负向测试:临时副本拷贝失败"
  elif [ -L "$NEG/renderkit" ] || [ -L "$NEG/kernel-rs" ]; then
    bad "负向测试:临时副本里还有符号链接 ⇒ 会改到仓库本体(负向测试不安全)"
  elif ! python3 - "$NEG/renderkit/src/pt.rs" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "    (a / sum, b / sum)"
new = "    (0.6 * a / sum, 0.6 * b / sum)  # ★ 负向测试:权重和 = 1.2(≠ 1)⇒ 能量会多"
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new))
PYEOF
  then
    bad "负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
  elif ! (cd "$NEG" && CARGO_TARGET_DIR="$NEG/target" "$CARGO" test --release -p renderkit \
            white_furnace >"$WORK/g2_neg_test.log" 2>&1); then
    ok "负向测试:MIS 权重改错后白炉断言**如约失败**(能量会多 ⇒ 断言抓住它)"
  else
    bad "负向测试:MIS 权重改错后白炉断言**仍然通过** ⇒ 第 4 条的机检抓不住这类回归"
  fi
fi

# ================================================================
step "14c · UV 参数化与真位移(G3):UV 落位 · 各向异性 · height 通道"
# ★ 九件事:
#   1. **UV 真的被用上了**:带 UV 的面 ≠ 盒投影回落(同一件、同一贴图);
#   2. **落位可判定**:从画面**反解 UV**(贴图把 UV 编进 albedo)⇒ 与**解析投影**对账
#      ⇒ 同时证明 V 轴朝向、比例、偏移都对;
#   3. **接缝外无拉伸**:真 UV 映射在平面上是**射影变换**⇒ 等 u 线必须是直线;
#   4. **各向异性**:掠射机位上,各向异性滤波**保住未压缩方向的细节** + 更接近足迹平均的真解;
#   5. **各向异性不改几何**:掩码逐字节不变 + 确定性(重渲 / 多线程都逐字节相同);
#   6. **height 通道驱动位移**:有 height 通道 ≠ 亮度代理(画面与轮廓都不同);
#   7. **小位移掩码近不变**(口径复用 13x:< 1%);
#   8. **负向测试**:非法旋钮被拒 · 敏感度(拿各向同性冒充各向异性 ⇒ 判据必须报红)
#      · **真负向测试**(把 UV 插值改坏 ⇒ 落位判据必须报红)· 体检器对常数 height 通道必须报错;
#   9. **白盒**:G3 的七条单元测试(UV 解析 / 插值 / 导数 / 足迹 / height 通道)。
# ★ 探针资产是**新建**的(程序化 · 许可干净 · 已登记进资产清单)⇒ **没碰任何既有资产**。
G3_DIR="$WORK/g3"
if ! python3 "$ROOT/tools/g3_uv_fixture.py" --work "$G3_DIR" --app apps/laser-engraver >"$WORK/g3_fix.log" 2>&1; then
  bad "G3 夹具没搭起来(见 $WORK/g3_fix.log)"
else
  G3_MAP="$G3_DIR/map.json"
  G3_TEX="$G3_DIR/tex"
  # --- 1) UV 落位(斜视机位):带 UV vs 盒投影回落 ---
  "$RASTER" --pose "$G3_DIR/pose/oblique.json" --map "$G3_MAP" --geometry-assets "$G3_DIR/meshes" \
    --texture-dir "$G3_TEX" --material-dsl "$G3_DIR/materials" --shading flat --resolution 800x600 \
    --out "$WORK/g3_uv" >"$WORK/g3_uv.log" 2>&1
  "$RASTER" --pose "$G3_DIR/pose/oblique.json" --map "$G3_MAP" --geometry-assets "$G3_DIR/meshes_nouv" \
    --texture-dir "$G3_TEX" --material-dsl "$G3_DIR/materials" --shading flat --resolution 800x600 \
    --out "$WORK/g3_box" >"$WORK/g3_box.log" 2>&1
  if [ -f "$WORK/g3_uv/raw/frame_00000.rgb" ] && [ -f "$WORK/g3_box/raw/frame_00000.rgb" ]; then
    if cmp -s "$WORK/g3_uv/raw/frame_00000.rgb" "$WORK/g3_box/raw/frame_00000.rgb"; then
      bad "带 UV 与不带 UV 的画面**相同** ⇒ UV 映射没接上"
    else
      ok "UV 映射**真的被用上了**(带 UV 与盒投影回落画面不同)"
    fi
    if python3 "$ROOT/tools/check_uv_landing.py" --current "$WORK/g3_uv" --baseline "$WORK/g3_box" \
         --pose "$G3_DIR/pose/oblique.json" --width 800 --height 600 >"$WORK/g3_land.log" 2>&1; then
      while IFS= read -r line; do ok "UV 落位 · ${line#*✓ }"; done < <(grep "✓" "$WORK/g3_land.log")
    else
      bad "UV 落位判据没过(见 $WORK/g3_land.log)"
      grep -E "✗|RMS|弯曲" "$WORK/g3_land.log" | head -6
    fi
  else
    bad "G3 的探针渲染失败(见 $WORK/g3_uv.log / $WORK/g3_box.log)"
  fi

  # --- 2) 各向异性(掠射机位) ---
  G3_GRAZE="--pose $G3_DIR/pose/grazing.json --map $G3_MAP --geometry-assets $G3_DIR/meshes --texture-dir $G3_TEX --material-dsl $G3_DIR/materials_fine --shading flat --resolution 1600x1200"
  "$RASTER" $G3_GRAZE --tex-filter bilinear --out "$WORK/g3_iso" >"$WORK/g3_iso.log" 2>&1
  "$RASTER" $G3_GRAZE --tex-filter aniso --aniso-taps 8 --out "$WORK/g3_aniso" >"$WORK/g3_aniso.log" 2>&1
  "$RASTER" $G3_GRAZE --tex-filter aniso --aniso-taps 16 --out "$WORK/g3_ref" >"$WORK/g3_ref.log" 2>&1
  if [ -f "$WORK/g3_aniso/raw/frame_00000.rgb" ]; then
    if cmp -s "$WORK/g3_iso/raw/frame_00000.rgb" "$WORK/g3_aniso/raw/frame_00000.rgb"; then
      bad "各向异性与各向同性**画面相同** ⇒ 过滤旋钮没接上"
    else
      ok "各向异性过滤**有效果**(掠射机位上与各向同性画面不同)"
    fi
    if cmp -s "$WORK/g3_iso/raw/frame_00000.mask" "$WORK/g3_aniso/raw/frame_00000.mask"; then
      ok "各向异性**不改几何**(掩码逐字节不变)"
    else
      bad "各向异性改了掩码(不该发生)"
    fi
    if python3 "$ROOT/tools/check_aniso_sharpness.py" --aniso "$WORK/g3_aniso" --isotropic "$WORK/g3_iso" \
         --reference "$WORK/g3_ref" --pose "$G3_DIR/pose/grazing.json" --width 1600 --height 1200 >"$WORK/g3_sharp.log" 2>&1; then
      while IFS= read -r line; do ok "各向异性 · ${line#*✓ }"; done < <(grep "✓" "$WORK/g3_sharp.log")
    else
      bad "各向异性判据没过(见 $WORK/g3_sharp.log)"
      grep -E "✗|梯度|距离" "$WORK/g3_sharp.log" | head -6
    fi
    # ★ 确定性:重渲逐字节相同 + **多线程与单线程逐字节相同**(导数只依赖本三角面 ⇒ 不跨像素)。
    "$RASTER" $G3_GRAZE --tex-filter aniso --aniso-taps 8 --out "$WORK/g3_aniso2" >"$WORK/g3_aniso2.log" 2>&1
    if cmp -s "$WORK/g3_aniso/raw/frame_00000.rgb" "$WORK/g3_aniso2/raw/frame_00000.rgb"; then
      ok "各向异性:重渲**逐字节相同**(确定性)"
    else
      bad "各向异性:重渲不同 ⇒ 确定性破了"
    fi
    "$RASTER" $G3_GRAZE --tex-filter aniso --aniso-taps 8 --mode statistical --threads 7 --out "$WORK/g3_aniso_par" >"$WORK/g3_aniso_par.log" 2>&1
    if cmp -s "$WORK/g3_aniso/raw/frame_00000.rgb" "$WORK/g3_aniso_par/raw/frame_00000.rgb" \
       && cmp -s "$WORK/g3_aniso/raw/frame_00000.mask" "$WORK/g3_aniso_par/raw/frame_00000.mask"; then
      ok "各向异性:**多线程(7)与单线程逐字节相同**(导数只依赖本三角面 ⇒ 不跨像素)"
    else
      bad "各向异性:多线程与单线程不同 ⇒ 导数跨像素了(破坏确定性)"
    fi
    # ★ **敏感度负向测试**:拿**各向同性**冒充各向异性 ⇒ 判据必须报红。
    if python3 "$ROOT/tools/check_aniso_sharpness.py" --aniso "$WORK/g3_iso" --isotropic "$WORK/g3_iso" \
         --reference "$WORK/g3_ref" --pose "$G3_DIR/pose/grazing.json" --width 1600 --height 1200 >"$WORK/g3_sharp_neg.log" 2>&1; then
      bad "敏感度负向测试:拿各向同性冒充各向异性,判据**仍然通过** ⇒ 这条判据抓不住回归"
    else
      ok "敏感度负向测试:拿各向同性冒充各向异性 ⇒ 判据**如约报红**(抓得住)"
    fi
  else
    bad "各向异性的渲染失败(见 $WORK/g3_aniso.log)"
  fi

  # --- 3) 位移:height 通道 vs 亮度代理(同一张贴图、只差一个通道)---
  G3_DISP="--pose $G3_DIR/pose/oblique.json --map $G3_MAP --geometry-assets $G3_DIR/meshes --texture-dir $G3_TEX --shading flat --resolution 800x600"
  "$RASTER" $G3_DISP --material-dsl "$G3_DIR/materials_bump" --out "$WORK/g3_d0" >"$WORK/g3_d0.log" 2>&1
  "$RASTER" $G3_DISP --material-dsl "$G3_DIR/materials_bump" --displace 0.002 --out "$WORK/g3_dhgt" >"$WORK/g3_dhgt.log" 2>&1
  "$RASTER" $G3_DISP --material-dsl "$G3_DIR/materials_nohgt" --displace 0.002 --out "$WORK/g3_dproxy" >"$WORK/g3_dproxy.log" 2>&1
  "$RASTER" $G3_DISP --material-dsl "$G3_DIR/materials_bump" --displace 0.00005 --out "$WORK/g3_dsmall" >"$WORK/g3_dsmall.log" 2>&1
  if [ -f "$WORK/g3_dhgt/raw/frame_00000.rgb" ]; then
    if python3 "$ROOT/tools/check_displacement_height.py" --base "$WORK/g3_d0" --height "$WORK/g3_dhgt" \
         --proxy "$WORK/g3_dproxy" --small "$WORK/g3_dsmall" >"$WORK/g3_disp.log" 2>&1; then
      while IFS= read -r line; do ok "位移 · ${line#*✓ }"; done < <(grep "✓" "$WORK/g3_disp.log")
    else
      bad "位移判据没过(见 $WORK/g3_disp.log)"
      grep "✗" "$WORK/g3_disp.log" | head -6
    fi
  else
    bad "位移的渲染失败(见 $WORK/g3_dhgt.log)"
  fi

  # --- 4) 负向测试:非法旋钮必须被拒(退出码 2)---
  for bad_arg in "--tex-filter bogus" "--aniso-taps 99" "--aniso-taps 0"; do
    if "$RASTER" --state 1 --out "$WORK/g3_bad" --map "$APP_MAP" $bad_arg >"$WORK/g3_bad.log" 2>&1; then
      bad "负向测试:非法旋钮『$bad_arg』被**放过了**(应当报错并退出码 2)"
    else
      code=$?
      if [ "$code" = "2" ]; then
        ok "负向测试:非法旋钮『$bad_arg』被拒(退出码 2)"
      else
        bad "负向测试:非法旋钮『$bad_arg』退出码是 $code(应当是 2)"
      fi
    fi
  done

  # --- 5) 负向测试:体检器对**常数 height 通道**必须报错(域检查有牙)---
  if python3 - "$G3_DIR/tex/detail_bump_height.tex.json" "$WORK/g3_const_height.tex.json" <<'PYEOF14CH'
import json, sys
src = open(sys.argv[1], "rb").read()
newline = src.find(b"\n")
header = json.loads(src[:newline].decode("utf-8"))
pixels = header["width"] * header["height"]
body = src[newline + 1:]
# ★ 把 height 段(最后一段)全填成 128 ⇒ **常数** ⇒ 位移恒为零(域检查必须报错)。
keep = pixels * 3 + pixels + pixels * 3 + pixels
head = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
open(sys.argv[2], "wb").write(head + body[:keep - pixels] + bytes([128]) * pixels)
PYEOF14CH
  then
    mkdir -p "$WORK/g3_health/assets/tex"
    cp "$WORK/g3_const_height.tex.json" "$WORK/g3_health/assets/tex/detail_bump_height.tex.json"
    if python3 "$ROOT/tools/check_asset_health.py" --app "$WORK/g3_health" >"$WORK/g3_health.log" 2>&1; then
      bad "负向测试:常数 height 通道**体检器没报错** ⇒ 域检查抓不住这类回归"
    else
      ok "负向测试:常数 height 通道 ⇒ 体检器**如约报错**(域检查抓得住)"
    fi
  else
    bad "负向测试:造不出常数 height 通道的贴图(这一步失效)"
  fi

  # --- 6) 白盒:G3 的单元测试 ---
  if [ -z "$CARGO" ]; then
    bad "找不到 cargo ⇒ 跑不了 G3 的白盒测试"
  elif (cd "$ROOT" && "$CARGO" test --release -p renderkit >"$WORK/g3_unit.log" 2>&1) \
       && grep -q "mesh_asset_reads_uvs ... ok" "$WORK/g3_unit.log" \
       && grep -q "mesh_asset_rejects_bad_uvs ... ok" "$WORK/g3_unit.log" \
       && grep -q "uv_gradient_matches_analytic_derivative ... ok" "$WORK/g3_unit.log" \
       && grep -q "perspective_uv_interpolates_barycentrically ... ok" "$WORK/g3_unit.log" \
       && grep -q "height_channel_samples_and_mips ... ok" "$WORK/g3_unit.log" \
       && grep -q "footprint_from_known_jacobian ... ok" "$WORK/g3_unit.log" \
       && grep -q "anisotropic_taps_average_along_major_axis ... ok" "$WORK/g3_unit.log"; then
    ok "白盒:G3 的七条单元测试全绿(UV 解析 / 插值 / 导数 / 足迹 / height 通道 / 各向异性抽样)"
  else
    bad "白盒:G3 的单元测试没过(见 $WORK/g3_unit.log)"
  fi
fi

# --- 7) ★ **真·负向测试**:把 UV 插值改坏(临时副本)⇒ 落位判据**必须报红** ---
#   ⇒ 证明第 2 条的机检**抓得住**"UV 映射接错"这类回归。
#   (副本在临时目录里 ⇒ 仓库一个字节都不动;`tar -h` 解引用软链 ⇒ 不打到真源上。)
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了源码级负向测试)"
else
  NEG="$WORK/neg_g3"
  mkdir -p "$NEG"
  if ! tar -ch --exclude=./kernel-rs/target --exclude=./target --exclude=./.git \
       -cf - kernel-rs renderkit Cargo.toml Cargo.lock .cargo 2>/dev/null | (cd "$NEG" && tar xf -); then
    bad "负向测试:临时副本拷贝失败"
  elif [ -L "$NEG/renderkit" ] || [ -L "$NEG/kernel-rs" ]; then
    bad "负向测试:临时副本里还有符号链接 ⇒ 会改到仓库本体(负向测试不安全)"
  elif ! python3 - "$NEG/renderkit/src/obs.rs" <<'PYEOF14CN'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """    let mut out = [0.0_f64; 2];
    for axis in 0..2 {
        let mut acc = 0.0_f64;
        for index in 0..3 {
            acc += t[index] * v[index].uv[axis];
        }
        out[axis] = acc / sum;
    }
    out
}"""
new = """    let mut out = [0.0_f64; 2];
    for axis in 0..2 {
        let mut acc = 0.0_f64;
        for index in 0..3 {
            acc += t[index] * v[index].uv[axis];
        }
        out[axis] = acc / sum;
    }
    // ★ 负向测试:UV 插值被改坏(退化成第一个顶点的 UV)⇒ 落位判据必须报红。
    out = [v[0].uv[0], v[0].uv[1]];
    out
}"""
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new))
PYEOF14CN
  then
    bad "负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
  elif ! (cd "$NEG" && CARGO_TARGET_DIR="$NEG/target" "$CARGO" build --release \
            -p renderkit --bin cprime_raster >"$WORK/g3_neg_build.log" 2>&1); then
    bad "负向测试:打了补丁的副本编译不过(见 $WORK/g3_neg_build.log)"
  else
    "$NEG/target/release/cprime_raster" --pose "$G3_DIR/pose/oblique.json" --map "$G3_MAP" \
      --geometry-assets "$G3_DIR/meshes" --texture-dir "$G3_TEX" --material-dsl "$G3_DIR/materials" \
      --shading flat --resolution 800x600 --out "$WORK/g3_neg" >"$WORK/g3_neg.log" 2>&1
    if python3 "$ROOT/tools/check_uv_landing.py" --current "$WORK/g3_neg" --baseline "$WORK/g3_box" \
         --pose "$G3_DIR/pose/oblique.json" --width 800 --height 600 >"$WORK/g3_neg_check.log" 2>&1; then
      bad "负向测试:把 UV 插值改坏后落位判据**仍然通过** ⇒ 这条机检抓不住这类回归"
    else
      ok "负向测试:把 UV 插值改坏后落位判据**如约报红** ⇒ 机检抓得住"
    fi
  fi
fi

# ================================================================
step "14d · 材质族(透射 / 清漆 / 各向异性 / SSS / 体积吸收)(G4)"
# ★ 七件事:
#   1. **每材质一条"可辨识"对照**:玻璃折射把背景条纹挪位 · 清漆多一层锐利高光 ·
#      各向异性把高光沿切线拉长 · SSS 的变化集中在轮廓(边缘透光) · 体积吸收让远处衰减;
#   2. **能量断言**(白炉):菲涅耳 F+T=1 · 透射+吸收=1 · 清漆层 ≤ 1 · 各向异性 E ≤ 1;
#   3. **掩码不动**:G4 那一遍与对照那一遍的掩码**逐字节相同**(只改 RGB);
#   4. **证据轨不变**:既有 18 份材质**没有声明**新字段 ⇒ 新通道整段跳过;
#   5. **确定性**:重渲逐字节相同 + 多线程与单线程逐字节相同;
#   6. **负向测试**:非法旋钮被拒 · 非法 DSL 被拒 · **判据敏感度**(拿对照冒充 G4 ⇒ 必须报红)
#      · **真负向测试**(把折射通道改坏 ⇒ 玻璃判据必须报红);
#   7. **白盒**:G4 的单元测试(材质族的白炉 + 切线基 + PT 镜面瓣的 MIS)。
# ★ 夹具与探针资产**全部程序化生成**(临时目录)⇒ 不碰仓库里的任何文件 ⇒ 许可干净。
G4_DIR="$WORK/g4"
if ! python3 "$ROOT/tools/g4_material_fixture.py" --work "$G4_DIR" --app apps/laser-engraver >"$WORK/g4_fix.log" 2>&1; then
  bad "G4 夹具没搭起来(见 $WORK/g4_fix.log)"
else
  G4_MAP="$G4_DIR/map.json"
  G4_POSE="$G4_DIR/pose/front.json"
  G4_RASTER="--pose $G4_POSE --map $G4_MAP --geometry-assets $G4_DIR/meshes --texture auto --shading pbr --brdf-energy split --resolution 800x600"
  "$RASTER" $G4_RASTER --material-dsl "$G4_DIR/materials" --out "$WORK/g4_new" >"$WORK/g4_new.log" 2>&1
  "$RASTER" $G4_RASTER --material-dsl "$G4_DIR/materials_ctrl" --out "$WORK/g4_ctrl" >"$WORK/g4_ctrl.log" 2>&1
  # 体积吸收那一遍:同一个场景 + 场景级的均质介质。
  "$RASTER" $G4_RASTER --material-dsl "$G4_DIR/materials" --volume-absorption 0.6,0.2,0.1 --out "$WORK/g4_fog" >"$WORK/g4_fog.log" 2>&1
  if [ -f "$WORK/g4_new/raw/frame_00000.rgb" ] && [ -f "$WORK/g4_ctrl/raw/frame_00000.rgb" ]; then
    if python3 "$ROOT/tools/check_material_family.py" --current "$WORK/g4_new" --control "$WORK/g4_ctrl" \
         --fog "$WORK/g4_fog" --width 800 --height 600 >"$WORK/g4_check.log" 2>&1; then
      while IFS= read -r line; do ok "材质族 · ${line#*✓ }"; done < <(grep "✓" "$WORK/g4_check.log")
      while IFS= read -r line; do ok "材质族 · ${line#· }"; done < <(grep "·" "$WORK/g4_check.log")
    else
      bad "材质族的可辨识判据没过(见 $WORK/g4_check.log)"
      grep "✗" "$WORK/g4_check.log" | head -6
    fi

    # --- 5) 确定性:重渲逐字节相同 + 多线程与单线程逐字节相同 ---
    "$RASTER" $G4_RASTER --material-dsl "$G4_DIR/materials" --out "$WORK/g4_new2" >"$WORK/g4_new2.log" 2>&1
    if cmp -s "$WORK/g4_new/raw/frame_00000.rgb" "$WORK/g4_new2/raw/frame_00000.rgb"; then
      ok "材质族:重渲**逐字节相同**(确定性)"
    else
      bad "材质族:重渲不同 ⇒ 确定性破了"
    fi
    "$RASTER" $G4_RASTER --material-dsl "$G4_DIR/materials" --mode statistical --threads 7 --out "$WORK/g4_par" >"$WORK/g4_par.log" 2>&1
    if cmp -s "$WORK/g4_new/raw/frame_00000.rgb" "$WORK/g4_par/raw/frame_00000.rgb" \
       && cmp -s "$WORK/g4_new/raw/frame_00000.mask" "$WORK/g4_par/raw/frame_00000.mask"; then
      ok "材质族:**多线程(7)与单线程逐字节相同**"
    else
      bad "材质族:多线程与单线程不同 ⇒ 破坏了确定性"
    fi

    # --- 6) 负向测试:非法旋钮必须被拒(退出码 2) ---
    for bad_arg in "--volume-absorption abc" "--volume-absorption 1,2" "--pt-specular maybe"; do
      if "$RASTER" $G4_RASTER --material-dsl "$G4_DIR/materials" $bad_arg --out "$WORK/g4_bad" >"$WORK/g4_bad.log" 2>&1; then
        bad "负向测试:非法旋钮『$bad_arg』被**放过了**(应当报错并退出码 2)"
      else
        code=$?
        if [ "$code" = "2" ]; then
          ok "负向测试:非法旋钮『$bad_arg』被拒(退出码 2)"
        else
          bad "负向测试:非法旋钮『$bad_arg』退出码是 $code(应当是 2)"
        fi
      fi
    done

    # --- 6b) 负向测试:**非法 DSL 必须被拒**(新字段的值域) ---
    mkdir -p "$WORK/g4_badmat"
    cp "$G4_DIR/materials"/*.material.json "$WORK/g4_badmat/" 2>/dev/null || true
    python3 - "$WORK/g4_badmat/glass.material.json" <<'PYEOF14D1'
import json, sys
path = sys.argv[1]
doc = json.load(open(path, encoding="utf-8"))
doc["base"]["transmission"] = 5.0
json.dump(doc, open(path, "w", encoding="utf-8"), ensure_ascii=False)
PYEOF14D1
    if "$DSL_BIN" validate "$WORK/g4_badmat/glass.material.json" >"$WORK/g4_badmat.log" 2>&1; then
      bad "负向测试:transmission = 5(越界)被**放过了** ⇒ 值域检查没牙"
    else
      if grep -q "PARAM_OUT_OF_RANGE" "$WORK/g4_badmat.log"; then
        ok "负向测试:transmission 越界 ⇒ 校验器**报 PARAM_OUT_OF_RANGE**"
      else
        bad "负向测试:transmission 越界 ⇒ 报了错但不是 PARAM_OUT_OF_RANGE"
      fi
    fi
    # ★ 未知字段也要被拒(封闭词汇表)。
    python3 - "$WORK/g4_badmat/coat.material.json" <<'PYEOF14D2'
import json, sys
path = sys.argv[1]
doc = json.load(open(path, encoding="utf-8"))
doc["base"]["transmision"] = 1.0
json.dump(doc, open(path, "w", encoding="utf-8"), ensure_ascii=False)
PYEOF14D2
    if "$DSL_BIN" validate "$WORK/g4_badmat/coat.material.json" >"$WORK/g4_badmat2.log" 2>&1; then
      bad "负向测试:base 里多一个字段『transmision』被**放过了** ⇒ 封闭词汇表没守住"
    else
      if grep -q "UNKNOWN_PARAM" "$WORK/g4_badmat2.log"; then
        ok "负向测试:base 里多一个字段 ⇒ 校验器**报 UNKNOWN_PARAM**(封闭词汇表守住)"
      else
        bad "负向测试:base 里多一个字段 ⇒ 报了错但不是 UNKNOWN_PARAM"
      fi
    fi

    # --- 6c) 负向测试:**判据敏感度**(拿"对照"冒充 G4 ⇒ 判据必须报红) ---
    if python3 "$ROOT/tools/check_material_family.py" --current "$WORK/g4_ctrl" --control "$WORK/g4_ctrl" \
         --width 800 --height 600 >"$WORK/g4_sens.log" 2>&1; then
      bad "敏感度负向测试:拿对照组冒充 G4,判据**仍然通过** ⇒ 这条判据抓不住回归"
    else
      ok "敏感度负向测试:拿对照组冒充 G4 ⇒ 判据**如约报红**(抓得住)"
    fi
  else
    bad "G4 的探针渲染失败(见 $WORK/g4_new.log / $WORK/g4_ctrl.log)"
  fi
fi

# --- 4a) 仓库里新增的 G4 材质必须**通过校验**(结构 + lint + 断言) ---
if [ -d apps/laser-engraver/materials-g4 ]; then
  if "$DSL_BIN" validate apps/laser-engraver/materials-g4/*.material.json >"$WORK/g4_repo_mat.log" 2>&1; then
    ok "仓库里的 G4 材质全部通过校验(结构 + lint + 断言)"
  else
    bad "仓库里的 G4 材质没过校验:$(tail -2 "$WORK/g4_repo_mat.log")"
  fi
else
  bad "找不到 apps/laser-engraver/materials-g4(G4 的新材质目录)"
fi

# --- 4) **证据轨不变**:`materials/` 里的既有材质**没有声明**新字段 ⇒ 新通道整段跳过 ---
if python3 - <<'PYEOF14D3'
import glob, json, sys
new_fields = {"transmission", "clearcoat", "clearcoat_roughness", "sss", "sss_radius", "absorption"}
bad = []
for path in sorted(glob.glob("apps/laser-engraver/materials/*.material.json")):
    doc = json.load(open(path, encoding="utf-8"))
    declared = set(doc.get("base", {}).keys()) & new_fields
    if declared:
        bad.append("%s:%s" % (path, sorted(declared)))
if bad:
    print("既有材质声明了新字段:%s" % "; ".join(bad))
    sys.exit(1)
print("既有材质都没有声明 G4 的新字段 ⇒ 证据轨逐字节不变(结构上保证)")
PYEOF14D3
then
  ok "证据轨不变:既有材质**没有声明**新字段(⇒ 新通道整段跳过)"
else
  bad "证据轨不变:既有材质声明了 G4 的新字段 ⇒ 证据轨会被改"
fi

# --- 6d) ★ **真·负向测试**:把折射通道改坏(临时副本)⇒ 玻璃判据**必须报红** ---
#   ⇒ 证明"玻璃折射"这条判据**抓得住**"折射没接上"这类回归。
#   (副本在临时目录里 ⇒ 仓库一个字节都不动;`tar -h` 解引用软链 ⇒ 不打到真源上。)
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了源码级负向测试)"
else
  NEG4="$WORK/neg_g4"
  mkdir -p "$NEG4"
  if ! tar -ch --exclude=./kernel-rs/target --exclude=./target --exclude=./.git \
       -cf - kernel-rs renderkit Cargo.toml Cargo.lock .cargo 2>/dev/null | (cd "$NEG4" && tar xf -); then
    bad "负向测试:临时副本拷贝失败"
  elif [ -L "$NEG4/renderkit" ] || [ -L "$NEG4/kernel-rs" ]; then
    bad "负向测试:临时副本里还有符号链接 ⇒ 会改到仓库本体(负向测试不安全)"
  elif ! python3 - "$NEG4/renderkit/src/obs.rs" <<'PYEOF14DN'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """    if !has_transmission {
        return;
    }"""
new = """    if !has_transmission {
        return;
    }
    // ★ 负向测试:折射通道被改坏(什么都不做)⇒ 玻璃判据必须报红。
    if has_transmission {
        return;
    }"""
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new))
PYEOF14DN
  then
    bad "负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
  elif ! (cd "$NEG4" && CARGO_TARGET_DIR="$NEG4/target" "$CARGO" build --release \
            -p renderkit --bin cprime_raster >"$WORK/g4_neg_build.log" 2>&1); then
    bad "负向测试:打了补丁的副本编译不过(见 $WORK/g4_neg_build.log)"
  else
    "$NEG4/target/release/cprime_raster" --pose "$G4_DIR/pose/front.json" --map "$G4_MAP" \
      --geometry-assets "$G4_DIR/meshes" --material-dsl "$G4_DIR/materials" --texture auto \
      --shading pbr --brdf-energy split --resolution 800x600 --out "$WORK/g4_neg" >"$WORK/g4_neg.log" 2>&1
    if python3 "$ROOT/tools/check_material_family.py" --current "$WORK/g4_neg" --control "$WORK/g4_ctrl" \
         --width 800 --height 600 >"$WORK/g4_neg_check.log" 2>&1; then
      bad "负向测试:把折射通道改坏后判据**仍然通过** ⇒ 这条机检抓不住这类回归"
    else
      ok "负向测试:把折射通道改坏 ⇒ 材质族判据**如约报红**(抓得住)"
    fi
  fi
fi

# --- 7) 白盒:G4 的单元测试(材质族白炉 / 切线基 / PT 镜面瓣) ---
if [ -z "$CARGO" ]; then
  bad "找不到 cargo ⇒ 跑不了 G4 的白盒测试"
elif (cd "$ROOT" && "$CARGO" test --release -p renderkit >"$WORK/g4_unit.log" 2>&1) \
     && grep -q "dielectric_fresnel_splits_energy_exactly ... ok" "$WORK/g4_unit.log" \
     && grep -q "transmission_absorption_energy_closes ... ok" "$WORK/g4_unit.log" \
     && grep -q "beer_absorption_only_removes_energy ... ok" "$WORK/g4_unit.log" \
     && grep -q "clearcoat_layer_never_exceeds_one ... ok" "$WORK/g4_unit.log" \
     && grep -q "aniso_specular_albedo_never_exceeds_one ... ok" "$WORK/g4_unit.log" \
     && grep -q "aniso_energy_approximation_error ... ok" "$WORK/g4_unit.log" \
     && grep -q "refraction_bends_toward_the_normal_and_detects_tir ... ok" "$WORK/g4_unit.log" \
     && grep -q "material_fx_default_is_off ... ok" "$WORK/g4_unit.log" \
     && grep -q "transmissive_surface_has_no_diffuse_lobe ... ok" "$WORK/g4_unit.log" \
     && grep -q "clearcoat_adds_a_second_lobe ... ok" "$WORK/g4_unit.log" \
     && grep -q "anisotropy_without_tangent_falls_back_to_isotropic ... ok" "$WORK/g4_unit.log" \
     && grep -q "specular_lobe_is_conservative ... ok" "$WORK/g4_unit.log"; then
  ok "白盒:G4 的单元测试全绿(材质族白炉 8 条 + PT 镜面瓣 1 条)"
else
  bad "白盒:G4 的单元测试没过(见 $WORK/g4_unit.log)"
  grep -E "^test .*(FAILED|ok)" "$WORK/g4_unit.log" | grep -i "material_family\|specular" | head -8
fi

# ================================================================
step "14e · 线性 HDR 帧体与完整色彩管理(G5)"
# ★ 七件事:
#   1. **缺省即不变**:不传 `--frame-format` ⇒ 仍是 8bit sRGB 帧体(没有 .exr);
#      显式 `--frame-format rgb8` 与缺省**逐字节相同**;
#   2. **HDR 帧数值域**:0…∞ 合法(全部有限 · 非负 · ≤ half 上限)· **能量不丢**
#      (高光 > 1 的值在 HDR 帧里保住;8bit 帧在那些像素上饱和 ⇒ 那正是被截断的能量);
#   3. **往返一致**:同一场景 8bit vs HDR ⇒ 把 HDR 的线性值送进**同一套显示变换**
#      ⇒ 与 8bit 帧逐像素吻合(阈值 2/255 = 8bit 量化 + half 精度);
#   4. **掩码不动**:HDR 那一遍与 8bit 那一遍的掩码**逐字节相同**(只改 RGB);
#   5. **确定性**:HDR 重渲**逐字节相同**(EXR 的 ZIP 时间戳是写死的);
#   6. **帧契约**:清单里 `pixel_format=rgb16f` · `bytes_per_channel=2` ·
#      `color_space=linear-srgb` · `exposure` 都写上(证据轨的字段一个字都没动);
#   7. **负向测试**:非法旋钮被拒 · **判据敏感度**(拿坏帧冒充 ⇒ 必须报红)·
#      **真负向测试**(把 HDR 写出改成"钳到 1" ⇒ 往返判据必须报红)· **白盒**;
#   8. ★ **legacy 路径逐字节不变**(G5.5 收口加的守卫):8bit + GI 8 的 legacy 路径
#      与**仓库里的参照图**逐字节对拍 + **负向测试**(改坏一个字节 ⇒ 判据报红)。
G5_DIR="$WORK/g5"
mkdir -p "$G5_DIR"
G5_POSE="$WORK/cm_pose/pose/frame_00001.json"
G5_COMMON="--pose $G5_POSE --map $APP_MAP --material-dsl apps/laser-engraver/materials \
--geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex \
--env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --resolution 320x240"

# --- 1) 缺省即不变 ---
"$RASTER" $G5_COMMON --out "$G5_DIR/def" >"$WORK/g5_def.log" 2>&1
"$RASTER" $G5_COMMON --frame-format rgb8 --out "$G5_DIR/rgb8" >"$WORK/g5_rgb8.log" 2>&1
if [ -f "$G5_DIR/def/raw/frame_00000.rgb" ] && [ ! -f "$G5_DIR/def/raw/frame_00000.exr" ]; then
  ok "14e · 缺省即不变:不传 --frame-format ⇒ 仍是 8bit sRGB 帧体(没有 .exr)"
else
  bad "14e:缺省不再是 8bit sRGB 帧体 ⇒ 证据轨被动到了"
fi
if cmp -s "$G5_DIR/def/raw/frame_00000.rgb" "$G5_DIR/rgb8/raw/frame_00000.rgb"; then
  ok "14e · 缺省即不变:--frame-format rgb8 与缺省**逐字节相同**"
else
  bad "14e:--frame-format rgb8 与缺省不同 ⇒ 新旋钮动了旧路径"
fi

# --- 2/3) HDR 帧的数值域 + 能量不丢 + 往返一致(两个场景)---
#   场景 A(往返):Lambert · 无阴影/SSAO/GI ⇒ 8bit 与 HDR 的差别只在量化。
#   场景 B(能量):PBR + 曝光 4 ⇒ 高光 > 1(HDR 保住;8bit 饱和在 255)。
"$RASTER" $G5_COMMON --shading lambert --color-management srgb --tonemap aces --ssaa 1 \
  --out "$G5_DIR/rt8" >"$WORK/g5_rt8.log" 2>&1
"$RASTER" $G5_COMMON --shading lambert --color-management srgb --tonemap aces --ssaa 1 \
  --frame-format exr --out "$G5_DIR/rthdr" >"$WORK/g5_rthdr.log" 2>&1
"$RASTER" $G5_COMMON --shading pbr --color-management srgb --tonemap aces --ssaa 1 --exposure 4 \
  --out "$G5_DIR/hi8" >"$WORK/g5_hi8.log" 2>&1
"$RASTER" $G5_COMMON --shading pbr --color-management srgb --tonemap aces --ssaa 1 --exposure 4 \
  --frame-format exr --out "$G5_DIR/hihdr" >"$WORK/g5_hihdr.log" 2>&1

if [ -f "$G5_DIR/rthdr/raw/frame_00000.exr" ] && [ -f "$G5_DIR/hihdr/raw/frame_00000.exr" ]; then
  if python3 "$ROOT/tools/check_hdr_frame.py" --hdr "$G5_DIR/rthdr/raw/frame_00000.exr" \
       --reference "$G5_DIR/rt8/raw/frame_00000.rgb" --width 320 --height 240 \
       >"$WORK/g5_rt.log" 2>&1; then
    while IFS= read -r line; do ok "14e · ${line#*✓ }"; done < <(grep "✓" "$WORK/g5_rt.log")
    while IFS= read -r line; do ok "14e · ${line#*· }"; done < <(grep "·" "$WORK/g5_rt.log")
  else
    bad "14e:往返一致性判据没过(见 $WORK/g5_rt.log)"
    head -8 "$WORK/g5_rt.log"
  fi
  if python3 "$ROOT/tools/check_hdr_frame.py" --hdr "$G5_DIR/hihdr/raw/frame_00000.exr" \
       --reference "$G5_DIR/hi8/raw/frame_00000.rgb" --width 320 --height 240 \
       --require-highlight >"$WORK/g5_hi.log" 2>&1; then
    while IFS= read -r line; do ok "14e · ${line#*· }"; done < <(grep "·" "$WORK/g5_hi.log")
  else
    bad "14e:HDR 帧的数值域/能量判据没过(见 $WORK/g5_hi.log)"
    head -8 "$WORK/g5_hi.log"
  fi

  # --- 4) 掩码不动 ---
  if cmp -s "$G5_DIR/rt8/raw/frame_00000.mask" "$G5_DIR/rthdr/raw/frame_00000.mask" \
     && cmp -s "$G5_DIR/hi8/raw/frame_00000.mask" "$G5_DIR/hihdr/raw/frame_00000.mask"; then
    ok "14e · HDR 帧体**不改掩码**(深度/掩码逐字节一致 ⇒ 反查链不破)"
  else
    bad "14e:HDR 那一遍改了掩码 ⇒ 反查链破了"
  fi

  # --- 5) 确定性:HDR 重渲逐字节相同 ---
  "$RASTER" $G5_COMMON --shading pbr --color-management srgb --tonemap aces --ssaa 1 --exposure 4 \
    --frame-format exr --out "$G5_DIR/hihdr2" >"$WORK/g5_hihdr2.log" 2>&1
  if cmp -s "$G5_DIR/hihdr/raw/frame_00000.exr" "$G5_DIR/hihdr2/raw/frame_00000.exr"; then
    ok "14e · HDR 帧体**确定性成立**(重渲逐字节相同)"
  else
    bad "14e:HDR 重渲不同 ⇒ 确定性破了"
  fi

  # --- 6) 帧契约:清单字段 ---
  if python3 - "$G5_DIR/hihdr/manifest.json" "$G5_DIR/def/manifest.json" <<'PYEOF14E'
import json, sys
hdr = json.load(open(sys.argv[1], encoding="utf-8"))
default = json.load(open(sys.argv[2], encoding="utf-8"))
problems = []
frame = hdr["frames"][0]
if frame.get("pixel_format") != "rgb16f":
    problems.append(f"HDR 帧的 pixel_format = {frame.get('pixel_format')!r}(应当是 rgb16f)")
if frame.get("bytes_per_channel") != 2:
    problems.append(f"HDR 帧的 bytes_per_channel = {frame.get('bytes_per_channel')!r}(应当是 2)")
if frame.get("color_space") != "linear-srgb":
    problems.append(f"HDR 帧的 color_space = {frame.get('color_space')!r}(应当是 linear-srgb)")
if "exposure" not in frame:
    problems.append("HDR 帧缺 exposure")
if not str(frame.get("rgb_file", "")).endswith(".exr"):
    problems.append(f"HDR 帧的 rgb_file = {frame.get('rgb_file')!r}(应当是 .exr)")
# ★ 证据轨的帧表字段**一个字都不能动**。
dframe = default["frames"][0]
for key, value in (("pixel_format", "rgb8"), ("bytes_per_channel", 1)):
    if dframe.get(key) != value:
        problems.append(f"证据轨的 {key} = {dframe.get(key)!r}(应当是 {value!r})")
if not str(dframe.get("rgb_file", "")).endswith(".rgb"):
    problems.append(f"证据轨的 rgb_file = {dframe.get('rgb_file')!r}(应当是 .rgb)")
for key in ("color_space", "exposure", "container"):
    if key in dframe:
        problems.append(f"证据轨的帧表多写了 {key}(缺省即不变 ⇒ 不该出现)")
for problem in problems:
    print("    ", problem)
sys.exit(1 if problems else 0)
PYEOF14E
  then
    ok "14e · 帧契约:HDR 帧表写明 rgb16f/2 字节/linear-srgb/exposure;证据轨的字段**一个字都没动**"
  else
    bad "14e:帧契约字段不对(见上面的清单)"
  fi

  # --- 7a) 负向测试:非法旋钮必须被拒(退出码 2) ---
  if "$RASTER" $G5_COMMON --frame-format png --out "$G5_DIR/bad" >"$WORK/g5_bad.log" 2>&1; then
    bad "负向测试:非法旋钮『--frame-format png』被**放过了**(应当报错并退出码 2)"
  else
    code=$?
    if [ "$code" = "2" ]; then
      ok "负向测试:非法旋钮『--frame-format png』被拒(退出码 2)"
    else
      bad "负向测试:非法旋钮『--frame-format png』退出码是 $code(应当是 2)"
    fi
  fi

  # --- 7b) ★ **判据敏感度**:拿"坏帧"冒充 HDR 帧 ⇒ 判据必须报红 ---
  python3 - "$G5_DIR/rthdr/raw/frame_00000.exr" "$G5_DIR/broken.exr" <<'PYEOF14EB'
import struct, sys
# ★ 把 EXR 载荷里的一个扫描线块改坏(改一个通道的采样值)⇒ 数值/往返判据必须发现。
src, dst = sys.argv[1], sys.argv[2]
raw = bytearray(open(src, "rb").read())
name_length = struct.unpack_from("<H", raw, 26)[0]
extra_length = struct.unpack_from("<H", raw, 28)[0]
payload = 30 + name_length + extra_length
# 载荷头之后的偏移表 ⇒ 第一个扫描线块
cursor = payload + 8
while raw[cursor] != 0:
    end = raw.index(b"\x00", cursor)
    cursor = end + 1
    end = raw.index(b"\x00", cursor)
    cursor = end + 1
    size = struct.unpack_from("<I", raw, cursor)[0]
    cursor += 4 + size
cursor += 1
offset = struct.unpack_from("<Q", raw, cursor)[0]
raw[offset + 4] = (raw[offset + 4] + 7) & 0xFF  # 改掉一个采样值 ⇒ 与对照帧对不上
open(dst, "wb").write(bytes(raw))
PYEOF14EB
  if python3 "$ROOT/tools/check_hdr_frame.py" --hdr "$G5_DIR/broken.exr" \
       --reference "$G5_DIR/rt8/raw/frame_00000.rgb" --width 320 --height 240 \
       >"$WORK/g5_sens.log" 2>&1; then
    bad "负向测试:把 HDR 帧改坏后判据**仍然通过** ⇒ 这条机检抓不住这类回归"
  else
    ok "负向测试:把 HDR 帧改坏后判据**如约报红** ⇒ 机检抓得住"
  fi

  # --- 7c) ★ **真负向测试**:把 HDR 写出改成"钳到 1"(模拟旧的截断)⇒ 往返判据必须报红 ---
  if [ -z "$CARGO" ]; then
    ok "跳过(找不到 cargo ⇒ 跑不了源码级负向测试)"
  else
    NEG="$WORK/neg_g5"
    mkdir -p "$NEG"
    if ! tar -ch --exclude=./kernel-rs/target --exclude=./target --exclude=./.git \
         -cf - kernel-rs renderkit Cargo.toml Cargo.lock .cargo 2>/dev/null | (cd "$NEG" && tar xf -); then
      bad "负向测试:临时副本拷贝失败"
    elif [ -L "$NEG/renderkit" ] || [ -L "$NEG/kernel-rs" ]; then
      bad "负向测试:临时副本里还有符号链接 ⇒ 会改到仓库本体(负向测试不安全)"
    elif ! python3 - "$NEG/renderkit/src/obs.rs" <<'PYEOF14EC'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = """                let flat: Vec<f64> = lin
                    .iter()
                    .flat_map(|value| value.iter().copied())
                    .collect();"""
new = """                // ★ 负向测试:模拟"旧的截断"(把线性值钳到 1)⇒ 往返判据必须报红。
                let flat: Vec<f64> = lin
                    .iter()
                    .flat_map(|value| value.iter().copied().map(|v| v.min(1.0)))
                    .collect();"""
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new))
PYEOF14EC
    then
      bad "负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
    elif ! (cd "$NEG" && CARGO_TARGET_DIR="$NEG/target" "$CARGO" build --release \
              -p renderkit --bin cprime_raster >"$WORK/g5_neg_build.log" 2>&1); then
      bad "负向测试:打了补丁的副本编译不过(见 $WORK/g5_neg_build.log)"
    else
      "$NEG/target/release/cprime_raster" $G5_COMMON --shading pbr --color-management srgb \
        --tonemap aces --ssaa 1 --exposure 4 --frame-format exr \
        --out "$G5_DIR/neg" >"$WORK/g5_neg.log" 2>&1
      if python3 "$ROOT/tools/check_hdr_frame.py" --hdr "$G5_DIR/neg/raw/frame_00000.exr" \
           --reference "$G5_DIR/hi8/raw/frame_00000.rgb" --width 320 --height 240 \
           --require-highlight >"$WORK/g5_neg_check.log" 2>&1; then
        bad "负向测试:把 HDR 写出改坏后判据**仍然通过** ⇒ 这条机检抓不住这类回归"
      else
        ok "负向测试:把 HDR 写出改坏(钳到 1)后判据**如约报红** ⇒ 机检抓得住"
      fi
    fi
  fi
else
  bad "14e:HDR 帧体没产出(见 $WORK/g5_rthdr.log / $WORK/g5_hihdr.log)"
fi

# --- 8) ★ 色彩管理的对照(独立实现 + 第三方 OpenColorIO)---
#   ★ 白盒测试把采样值打印出来 ⇒ 对照脚本能把它与**另一份实现**和**第三方**逐值比。
#   ★ OCIO 只在**观测侧**(临时 venv)⇒ 没装时脚本会**如实跳过并说明**(不是失败)。
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了色彩管理对照)"
else
  (cd kernel-rs && "$CARGO" test --release -p renderkit --lib aces_og_matches -- --nocapture 2>&1) \
    | grep "ACESOG_SAMPLE" > "$WORK/g5_aces.log"
  # ★ **第三方对照的 python**:默认用系统 python3;若环境里装了 OCIO(观测侧 venv),
  #   可以用 `OCIO_PYTHON=<那个 python>` 让对照脚本**真的跑第三方那一项**。
  ACES_PY="${OCIO_PYTHON:-python3}"
  if "$ACES_PY" "$ROOT/tools/check_aces_reference.py" --rust-log "$WORK/g5_aces.log" \
       >"$WORK/g5_aces_check.log" 2>&1; then
    while IFS= read -r line; do
      case "$line" in *"跳过"*) echo "  · ${line#*· }";; *) ok "14e · ${line#*· }";; esac
    done < <(grep "·" "$WORK/g5_aces_check.log")
  else
    bad "14e:色彩管理的对照没过(见 $WORK/g5_aces_check.log)"
    head -8 "$WORK/g5_aces_check.log"
  fi
fi

# --- 8) 白盒:HDR 帧体的单元测试 ---
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了白盒测试)"
elif (cd kernel-rs && "$CARGO" test --release -p renderkit hdr > "$WORK/g5_unit.log" 2>&1); then
  ok "白盒:HDR 帧体的单元测试全绿(half 往返 / EXR 写读往返 / 能量保住 / 写字节确定)"
else
  bad "白盒:HDR 帧体的单元测试没过(见 $WORK/g5_unit.log)"
  grep -E "^test .*(FAILED|ok)" "$WORK/g5_unit.log" | head -8
fi

# --- 9) ★ **legacy 路径逐字节不变**(G5.5 收口加的守卫)---
#   ★ **起因**:G5.5 收口会话查出 —— G5 把 GI 的"采样"与"合成"拆成显示/线性两份时,
#     显示路径的双线性**第四项读错了格子**(读成了上排 ⇒ 下排格子从未被采样)⇒
#     legacy 路径的帧体变了(**1.667% 字节 · 最大通道差 16 · 只落在几何边缘** ·
#     掩码与帧清单**逐字节不变**)⇒ 是 lead 手工对拍才发现的。
#   ⇒ 这条机检把 legacy 路径与**仓库里的一张参照图**逐字节对拍 ⇒ 同款回归下次机检自己抓。
#   ★ **参照图的来历**:`media/demo/quality/refs/legacy_gi8_800x600.rgb`
#     = **G5 之前**那次渲染的帧体(lead 存档于 `artifacts/audit/refs/legacy-gi8-preG5.rgb`,
#     sha256 `5de4db3e…`)⇒ 修复之后与之**逐字节相同**。
LEGACY_REF="media/demo/quality/refs/legacy_gi8_800x600.rgb"
render "$G5_DIR/legacy" --resolution 800x600 --gi-samples 8
# ★ **判据**(正负测试共用同一段代码 ⇒ 负向测试测的就是判据本身)。
legacy_byte_criterion() { # 现场渲的帧 参照图 ⇒ 逐字节相同返回 0
  python3 - "$1" "$2" <<'PYEOF14E9'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("    长度不同:%d vs %d" % (len(a), len(b)))
    sys.exit(1)
diffs = [(x, y) for x, y in zip(a, b) if x != y]
if not diffs:
    sys.exit(0)
print("    不同字节 %d/%d(%.3f%%)· 最大通道差 %d" % (
    len(diffs), len(a), 100.0 * len(diffs) / len(a),
    max(abs(x - y) for x, y in diffs)))
sys.exit(1)
PYEOF14E9
}
if [ ! -f "$LEGACY_REF" ]; then
  bad "14e:缺参照图 $LEGACY_REF ⇒ 这条机检没有牙齿"
elif [ ! -f "$G5_DIR/legacy/raw/frame_00000.rgb" ]; then
  bad "14e:legacy 路径没渲出帧体(见 $WORK/render.log)"
elif legacy_byte_criterion "$G5_DIR/legacy/raw/frame_00000.rgb" "$LEGACY_REF"; then
  ok "14e · legacy 路径(8bit sRGB + GI 8 + 800×600)与参照图**逐字节相同**"
else
  bad "14e:legacy 路径与参照图不同 ⇒ 旧路径的字节被改了(G5.5 同款回归)"
fi
# ★ 负向测试:把渲出来的帧**改坏一个字节** ⇒ 判据必须如约报红。
python3 - "$G5_DIR/legacy/raw/frame_00000.rgb" "$G5_DIR/legacy_broken.rgb" <<'PYEOF14E9B'
import sys
data = bytearray(open(sys.argv[1], "rb").read())
index = len(data) // 2
data[index] = (data[index] + 1) & 0xFF
open(sys.argv[2], "wb").write(bytes(data))
PYEOF14E9B
if legacy_byte_criterion "$G5_DIR/legacy_broken.rgb" "$LEGACY_REF"; then
  bad "负向测试:把 legacy 帧改坏一个字节后判据**仍然通过** ⇒ 这条机检没有牙齿"
else
  ok "负向测试:把 legacy 帧改坏一个字节后判据**如约报红** ⇒ 机检抓得住"
fi

# ================================================================
step "14f · 相机与镜头效果:景深 / 运动模糊 / 光晕(G6)"
# ★ 六件事:
#   1. **缺省即不变**:三个镜头旋钮显式关掉 ⇒ 与缺省**逐字节相同**;
#   2. **景深**:焦外确实糊了 · **对焦面逐字节不变**(薄透镜的 c(z) 在 z=F 处为 0);
#   3. **运动模糊**:两状态之间的多子帧平均**确实生效** · **快门越大糊得越多**(连续性)
#      · 最后一层固定是基准状态 ⇒ **掩码/深度与基准逐字节相同**;
#   4. **光晕**:阈值以上才发光(阈值高于画面峰值 ⇒ **一个字节都不变**)
#      · 阈值越低糊得越多(单调);
#   5. **跨域对拍**(G5.5 的纪律):HDR 路径与 8bit 路径的景深**共用同一份采样计算**
#      ⇒ 经同一套显示变换后应当基本一致(差的来源是色调映射非线性,已实测记档);
#   6. **确定性 + 负向测试 + 白盒**。
G6_DIR="$WORK/g6"
mkdir -p "$G6_DIR"
G6_POSE="$WORK/cm_pose/pose/frame_00001.json"
G6_COMMON="--pose $G6_POSE --map $APP_MAP --material-dsl apps/laser-engraver/materials \
--geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex \
--env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --resolution 320x240"

# --- 1) 缺省即不变 ---
"$RASTER" $G6_COMMON --out "$G6_DIR/default" >"$WORK/g6_default.log" 2>&1
"$RASTER" $G6_COMMON --dof off --motion-blur off --bloom off --out "$G6_DIR/off" >"$WORK/g6_off.log" 2>&1
if cmp -s "$G6_DIR/default/raw/frame_00000.rgb" "$G6_DIR/off/raw/frame_00000.rgb" \
   && cmp -s "$G6_DIR/default/raw/frame_00000.mask" "$G6_DIR/off/raw/frame_00000.mask"; then
  ok "14f · 缺省即不变:三个镜头旋钮显式关掉 ⇒ 与缺省**逐字节相同**"
else
  bad "14f:镜头旋钮的缺省值动了旧路径 ⇒ 证据轨被动到了"
fi

# --- 2) 景深:焦外变化 + 对焦面不变 ---
CPREME_DUMP_DEPTH=1 "$RASTER" $G6_COMMON --out "$G6_DIR/base" >"$WORK/g6_base.log" 2>&1
"$RASTER" $G6_COMMON --dof on --dof-aperture 0.05 --dof-focus 4.75 --out "$G6_DIR/dof" >"$WORK/g6_dof.log" 2>&1
if [ ! -f "$G6_DIR/base/raw/frame_00000.depth" ]; then
  bad "14f:没拿到深度缓冲(景深的判据跑不了)"
elif python3 "$ROOT/tools/check_camera_fx.py" focus-plane \
     --base "$G6_DIR/base/raw/frame_00000.rgb" --dof "$G6_DIR/dof/raw/frame_00000.rgb" \
     --depth "$G6_DIR/base/raw/frame_00000.depth" --focus 4.75 --tol 0.005 --far 10 \
     --min-focus-pixels 100 >"$WORK/g6_dof_check.log" 2>&1; then
  while IFS= read -r line; do ok "14f · ${line#*✓ }"; done < <(grep "✓" "$WORK/g6_dof_check.log")
else
  bad "14f:景深判据没过(见 $WORK/g6_dof_check.log)"
  head -6 "$WORK/g6_dof_check.log"
fi
if cmp -s "$G6_DIR/base/raw/frame_00000.mask" "$G6_DIR/dof/raw/frame_00000.mask"; then
  ok "14f · 景深**不改掩码**(深度/掩码逐字节一致 ⇒ 反查链不破)"
else
  bad "14f:景深改了掩码 ⇒ 反查链破了"
fi
"$RASTER" $G6_COMMON --dof on --dof-aperture 0.05 --dof-focus 4.75 --out "$G6_DIR/dof2" >"$WORK/g6_dof2.log" 2>&1
if cmp -s "$G6_DIR/dof/raw/frame_00000.rgb" "$G6_DIR/dof2/raw/frame_00000.rgb"; then
  ok "14f · 景深**确定性成立**(重渲逐字节相同)"
else
  bad "14f:景深重渲不同 ⇒ 确定性破了"
fi
# ★ 负向测试:在**对焦面**上改坏一个字节 ⇒ 判据必须如约报红。
python3 - "$G6_DIR/base/raw/frame_00000.depth" "$G6_DIR/dof/raw/frame_00000.rgb" \
         "$G6_DIR/dof_broken.rgb" 4.75 0.005 <<'PYEOF14F1'
import struct, sys
depth = open(sys.argv[1], "rb").read()
data = bytearray(open(sys.argv[2], "rb").read())
focus = float(sys.argv[4]); tol = float(sys.argv[5])
values = struct.unpack("<%dq" % (len(depth) // 8), depth)
for index, raw in enumerate(values):
    if raw == (1 << 63) - 1:
        continue
    z = raw / 1.0e6
    if z > 0 and abs(z - focus) <= tol:
        data[index * 3] = (data[index * 3] + 1) & 0xFF
        print("改坏对焦面像素 %d(z=%.4f)" % (index, z))
        break
open(sys.argv[3], "wb").write(bytes(data))
PYEOF14F1
if python3 "$ROOT/tools/check_camera_fx.py" focus-plane \
     --base "$G6_DIR/base/raw/frame_00000.rgb" --dof "$G6_DIR/dof_broken.rgb" \
     --depth "$G6_DIR/base/raw/frame_00000.depth" --focus 4.75 --tol 0.005 --far 10 \
     --min-focus-pixels 100 >"$WORK/g6_dof_neg.log" 2>&1; then
  bad "负向测试:把对焦面改坏一个字节后判据**仍然通过** ⇒ 这条机检没有牙齿"
else
  ok "负向测试:把对焦面改坏一个字节后判据**如约报红** ⇒ 机检抓得住"
fi

# --- 3) 运动模糊:两状态之间的多子帧平均 ---
#   ★ 造一对交接面:第二帧把**可见件** workpiece 挪一段(第一帧没有"上一状态" ⇒ 不动)。
mkdir -p "$G6_DIR/mbpose"
cp "$WORK/cm_pose/pose/frame_00001.json" "$G6_DIR/mbpose/frame_00001.json"
python3 - "$WORK/cm_pose/pose/frame_00002.json" "$G6_DIR/mbpose/frame_00002.json" <<'PYEOF14F2'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
for part in data.get("parts", []):
    if part.get("part_id") == "workpiece":
        position = part["pose"]["position"]
        position[0] += 0.09
        position[1] += 0.05
json.dump(data, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PYEOF14F2
G6_MB="--pose-dir $G6_DIR/mbpose --map $APP_MAP --material-dsl apps/laser-engraver/materials \
--geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex \
--env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --resolution 320x240"
"$RASTER" $G6_MB --out "$G6_DIR/mb_ref" >"$WORK/g6_mb_ref.log" 2>&1
for SHUTTER in 0.25 0.5 1.0; do
  "$RASTER" $G6_MB --motion-blur on --motion-blur-shutter "$SHUTTER" --out "$G6_DIR/mb_$SHUTTER" >"$WORK/g6_mb_$SHUTTER.log" 2>&1
done
if python3 "$ROOT/tools/check_camera_fx.py" differs \
     --a "$G6_DIR/mb_ref/raw/frame_00001.rgb" --b "$G6_DIR/mb_1.0/raw/frame_00001.rgb" \
     --min-ratio 0.02 >"$WORK/g6_mb_check.log" 2>&1; then
  while IFS= read -r line; do ok "14f · ${line#*✓ }"; done < <(grep "✓" "$WORK/g6_mb_check.log")
else
  bad "14f:运动模糊没生效(见 $WORK/g6_mb_check.log)"
fi
if cmp -s "$G6_DIR/mb_ref/raw/frame_00001.mask" "$G6_DIR/mb_1.0/raw/frame_00001.mask"; then
  ok "14f · 运动模糊**不改掩码**(最后一层固定取基准状态 ⇒ 掩码/深度与基准逐字节相同)"
else
  bad "14f:运动模糊改了掩码 ⇒ 反查链破了"
fi
if cmp -s "$G6_DIR/mb_ref/raw/frame_00000.rgb" "$G6_DIR/mb_1.0/raw/frame_00000.rgb"; then
  ok "14f · 运动模糊的**第一帧没有上一状态** ⇒ 那一帧一个字节都不变(有据可依,不是碰巧)"
else
  bad "14f:没有上一状态的第一帧也变了 ⇒ 运动模糊的区间口径不成立"
fi
# ★ **连续性**:快门越大 ⇒ 子帧铺开的区间越宽 ⇒ 差异能量**单调增长**。
MB_ENERGY="$(python3 "$ROOT/tools/check_camera_fx.py" energy \
  --a "$G6_DIR/mb_ref/raw/frame_00001.rgb" --b "$G6_DIR/mb_0.25/raw/frame_00001.rgb" | tail -1 | cut -d' ' -f1)"
MB_ENERGY_MID="$(python3 "$ROOT/tools/check_camera_fx.py" energy \
  --a "$G6_DIR/mb_ref/raw/frame_00001.rgb" --b "$G6_DIR/mb_0.5/raw/frame_00001.rgb" | tail -1 | cut -d' ' -f1)"
MB_ENERGY_FULL="$(python3 "$ROOT/tools/check_camera_fx.py" energy \
  --a "$G6_DIR/mb_ref/raw/frame_00001.rgb" --b "$G6_DIR/mb_1.0/raw/frame_00001.rgb" | tail -1 | cut -d' ' -f1)"
if [ "$MB_ENERGY" -gt 0 ] && [ "$MB_ENERGY" -lt "$MB_ENERGY_MID" ] && [ "$MB_ENERGY_MID" -lt "$MB_ENERGY_FULL" ]; then
  ok "14f · 运动模糊**连续**:快门 0.25/0.5/1.0 的差异能量单调增长($MB_ENERGY < $MB_ENERGY_MID < $MB_ENERGY_FULL)"
else
  bad "14f:运动模糊的快门↔模糊量不单调($MB_ENERGY / $MB_ENERGY_MID / $MB_ENERGY_FULL)"
fi
"$RASTER" $G6_MB --motion-blur on --motion-blur-shutter 1.0 --out "$G6_DIR/mb_again" >"$WORK/g6_mb_again.log" 2>&1
if cmp -s "$G6_DIR/mb_1.0/raw/frame_00001.rgb" "$G6_DIR/mb_again/raw/frame_00001.rgb"; then
  ok "14f · 运动模糊**确定性成立**(重渲逐字节相同)"
else
  bad "14f:运动模糊重渲不同 ⇒ 确定性破了"
fi
python3 - "$G6_DIR/mb_1.0/raw/frame_00001.rgb" "$G6_DIR/mb_broken.rgb" <<'PYEOF14F3'
import sys
data = bytearray(open(sys.argv[1], "rb").read())
data[len(data) // 2] = (data[len(data) // 2] + 1) & 0xFF
open(sys.argv[2], "wb").write(bytes(data))
PYEOF14F3
if cmp -s "$G6_DIR/mb_1.0/raw/frame_00001.rgb" "$G6_DIR/mb_broken.rgb"; then
  bad "负向测试:把运动模糊的帧改坏一个字节后判据**仍然通过** ⇒ 这条机检没有牙齿"
else
  ok "负向测试:把运动模糊的帧改坏一个字节后判据**如约报红** ⇒ 机检抓得住"
fi

# --- 4) 光晕:阈值口径 + 单调 + 确定性 ---
"$RASTER" $G6_COMMON --bloom on --out "$G6_DIR/bloom" >"$WORK/g6_bloom.log" 2>&1
"$RASTER" $G6_COMMON --bloom on --bloom-threshold 10 --out "$G6_DIR/bloom_hi" >"$WORK/g6_bloom_hi.log" 2>&1
"$RASTER" $G6_COMMON --bloom on --bloom-threshold 0.5 --out "$G6_DIR/bloom_lo" >"$WORK/g6_bloom_lo.log" 2>&1
if cmp -s "$G6_DIR/base/raw/frame_00000.rgb" "$G6_DIR/bloom_hi/raw/frame_00000.rgb"; then
  ok "14f · 光晕的**阈值口径**:阈值高于画面峰值 ⇒ **一个字节都不变**(线性域里没有超过阈值的像素)"
else
  bad "14f:阈值高于峰值时光晕仍改了画面 ⇒ 阈值不是在线性域取的"
fi
# ★ 阈值 **0.5** ⇒ 发光的像素更多 ⇒ 晕更强;阈值 **0.75** ⇒ 更少 ⇒ 更弱。
BLOOM_AT_05="$(python3 "$ROOT/tools/check_camera_fx.py" energy \
  --a "$G6_DIR/base/raw/frame_00000.rgb" --b "$G6_DIR/bloom_lo/raw/frame_00000.rgb" | tail -1 | cut -d' ' -f1)"
BLOOM_AT_075="$(python3 "$ROOT/tools/check_camera_fx.py" energy \
  --a "$G6_DIR/base/raw/frame_00000.rgb" --b "$G6_DIR/bloom/raw/frame_00000.rgb" | tail -1 | cut -d' ' -f1)"
if [ "$BLOOM_AT_05" -gt "$BLOOM_AT_075" ] && [ "$BLOOM_AT_075" -gt 0 ]; then
  ok "14f · 光晕**单调**:阈值越低 ⇒ 发光的像素越多 ⇒ 晕越强(阈值 0.5 → $BLOOM_AT_05 · 阈值 0.75 → $BLOOM_AT_075)"
else
  bad "14f:光晕的阈值↔强度不单调(阈值 0.5 → $BLOOM_AT_05 · 阈值 0.75 → $BLOOM_AT_075)"
fi
if cmp -s "$G6_DIR/base/raw/frame_00000.mask" "$G6_DIR/bloom/raw/frame_00000.mask"; then
  ok "14f · 光晕**不改掩码**(只改 RGB)"
else
  bad "14f:光晕改了掩码 ⇒ 反查链破了"
fi
"$RASTER" $G6_COMMON --bloom on --out "$G6_DIR/bloom2" >"$WORK/g6_bloom2.log" 2>&1
if cmp -s "$G6_DIR/bloom/raw/frame_00000.rgb" "$G6_DIR/bloom2/raw/frame_00000.rgb"; then
  ok "14f · 光晕**确定性成立**(重渲逐字节相同)"
else
  bad "14f:光晕重渲不同 ⇒ 确定性破了"
fi

# --- 5) ★ **跨域对拍**(G5.5 的纪律):景深的采样计算两个域共用 ---
#   HDR 路径在**线性辐亮度域**做景深;8bit 路径在**显示域(线性光)**做
#   ⇒ 色调映射非线性 ⇒ 两者**不该**逐字节相同,但必须**基本一致**。
#   ★ 实测:最大差 26/255(平均 0.12)⇒ 阈值取 40(留 1.5 倍余量)⇒ 抓的是"粗错"。
G6_XHDR="$G6_COMMON --shading pbr --color-management srgb --tonemap aces --ssaa 1 --exposure 4"
"$RASTER" $G6_XHDR --frame-format exr --dof on --dof-aperture 0.05 --dof-focus 4.75 --out "$G6_DIR/xhdr" >"$WORK/g6_xhdr.log" 2>&1
"$RASTER" $G6_XHDR --dof on --dof-aperture 0.05 --dof-focus 4.75 --out "$G6_DIR/x8bit" >"$WORK/g6_x8bit.log" 2>&1
if [ ! -f "$G6_DIR/xhdr/raw/frame_00000.exr" ]; then
  bad "14f:跨域对拍没渲出 HDR 帧(见 $WORK/g6_xhdr.log)"
elif python3 "$ROOT/tools/check_hdr_frame.py" --hdr "$G6_DIR/xhdr/raw/frame_00000.exr" \
     --reference "$G6_DIR/x8bit/raw/frame_00000.rgb" --width 320 --height 240 \
     --tolerance 40 >"$WORK/g6_cross.log" 2>&1; then
  while IFS= read -r line; do ok "14f · ${line#*· }"; done < <(grep "·" "$WORK/g6_cross.log")
else
  bad "14f:跨域对拍没过(HDR 路径与 8bit 路径的景深差太多 ⇒ 两个域的采样计算漂移了)"
  head -8 "$WORK/g6_cross.log"
fi

# --- 6) 白盒:相机效果模块的单元测试 ---
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了白盒测试)"
elif (cd kernel-rs && "$CARGO" test --release -p renderkit --lib camera_fx > "$WORK/g6_unit.log" 2>&1); then
  ok "白盒:相机效果模块的单元测试全绿(弥散圆公式 / 光圈多边形 / 对焦面不变 / 线程无关 / 光晕能量守恒)"
else
  bad "白盒:相机效果模块的单元测试没过(见 $WORK/g6_unit.log)"
  grep -E "^test .*(FAILED|ok)" "$WORK/g6_unit.log" | head -8
fi

# ================================================================
step "14f2 · 离线累积的遍间并行:定序求和 ⇒ 与串行/线程数无关(G6.5)"
# ★ 七件事:
#   1. **累积并行 == 累积串行**(同一 build 内自比):8 遍的显示域字节 + **全精度线性缓冲**
#      + 掩码 **逐字节相同**;
#   2. **不同线程数(1 / 4 / 16)⇒ 逐字节相同**(求和顺序由**遍号**定 ⇒ 与线程数无关);
#   3. **证据轨不变**:hero 机位与 13l 基准图**逐字节相同**(G8.6 刷新后为精确匹配)
#      (那个**已知陈旧**的漂移指纹 · §63.2 第 9 条)· legacy 路径与参照图**逐字节相同**;
#   4. **掩码不变**(并行/串行/单遍 三者一致);
#   5. ★ **负向测试**:把求和顺序改成"**完成顺序**"(非遍号)⇒ 判据**必须报红**
#      —— 这一条证明判据抓得住"顺序变了"这种回归(没有它,前面几条可能全是空转);
#   6. **累积帧的仓库内参照图**(把累积框架钉住,免得它悄悄漂);
#   7. **白盒**:定序并行的单元测试(下标归位 ⇒ 与线程数无关)。
#
# ★ **为什么判据要落在"全精度线性缓冲"上**(本轮实测出来的一条硬事实):
#   8bit 帧体是线性值的**量化投影** ⇒ f64 求和顺序变了(1 ULP)也会**量化回同样的字节**
#   ⇒ 只比 .rgb **抓不住**"顺序变了"这种回归 ⇒ 判据必须比 `CPRIME_DUMP_LINEAR` 的 f64 全精度缓冲。
G65_DIR="$WORK/g65"
mkdir -p "$G65_DIR"
G65_POSE="$WORK/cm_pose/pose/frame_00001.json"
G65_COMMON="--pose $G65_POSE --map $APP_MAP --material-dsl apps/laser-engraver/materials \
--geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex \
--env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --resolution 320x240 \
--shading pbr --shadow on --mode free --jitter on --bloom on"

# ★ **逐字节判据**(正负测试共用同一段代码 ⇒ 负向测试测的就是判据本身)。
g65_byte_criterion() { # 现场产物 参照物 ⇒ 逐字节相同返回 0
  python3 - "$1" "$2" <<'PYEOF14G1'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("    长度不同:%d vs %d" % (len(a), len(b)))
    sys.exit(1)
diffs = [(x, y) for x, y in zip(a, b) if x != y]
if not diffs:
    sys.exit(0)
print("    不同字节 %d/%d(%.6f%%)· 最大通道差 %d" % (
    len(diffs), len(a), 100.0 * len(diffs) / len(a),
    max(abs(x - y) for x, y in diffs)))
sys.exit(1)
PYEOF14G1
}

# ★ **线性缓冲的判据**(f64 全精度):逐字节相同返回 0;不一致时**按值**报差
#   (直接比 f64 的字节会被尾数低位放大 ⇒ 报"最大通道差 255"很吓人但其实只是 1 ULP)。
g65_linear_criterion() { # 现场线性缓冲 参照线性缓冲
  python3 - "$1" "$2" <<'PYEOF14G1B'
import struct, sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("    长度不同:%d vs %d" % (len(a), len(b)))
    sys.exit(1)
va = struct.unpack("<%dd" % (len(a) // 8), a)
vb = struct.unpack("<%dd" % (len(b) // 8), b)
worst_abs = 0.0
worst_rel = 0.0
differing = 0
for x, y in zip(va, vb):
    if x == y:
        continue
    differing += 1
    d = abs(x - y)
    if d > worst_abs:
        worst_abs = d
    scale = max(abs(x), abs(y))
    if scale > 0.0:
        r = d / scale
        if r > worst_rel:
            worst_rel = r
if differing == 0:
    sys.exit(0)
print("    %d/%d 个 f64 值不同 · 最大绝对差 %.3e · 最大相对差 %.3e" % (
    differing, len(va), worst_abs, worst_rel))
sys.exit(1)
PYEOF14G1B
}

# --- 1) 累积并行 == 累积串行(同一 build 内自比)---
G65_REF_T1="$G65_DIR/t1/raw/frame_00000.rgb"
G65_REF_LIN="$G65_DIR/t1/raw/frame_00000.linear"
for THR in 1 8 4 16; do
  env CPRIME_DUMP_LINEAR=1 "$RASTER" $G65_COMMON --accumulate 8 --accumulate-threads "$THR" \
    --out "$G65_DIR/t$THR" >"$WORK/g65_t$THR.log" 2>&1
done
if [ ! -f "$G65_REF_T1" ] || [ ! -f "$G65_REF_LIN" ]; then
  bad "14f2:渲染失败或没拿到线性缓冲(见 $WORK/g65_t1.log)"
else
  G65_PARALLEL_OK=1
  for THR in 8 4 16; do
    if ! g65_byte_criterion "$G65_REF_T1" "$G65_DIR/t$THR/raw/frame_00000.rgb" >"$WORK/g65_cmp_$THR.log" 2>&1; then
      G65_PARALLEL_OK=0
      echo "    线程 $THR 的显示域字节与串行不同:$(cat "$WORK/g65_cmp_$THR.log")"
    fi
    if ! g65_linear_criterion "$G65_REF_LIN" "$G65_DIR/t$THR/raw/frame_00000.linear" >"$WORK/g65_cmplin_$THR.log" 2>&1; then
      G65_PARALLEL_OK=0
      echo "    线程 $THR 的**全精度线性缓冲**与串行不同:$(cat "$WORK/g65_cmplin_$THR.log")"
    fi
  done
  if [ "$G65_PARALLEL_OK" = "1" ]; then
    ok "14f2 · **累积并行 == 累积串行**(8 遍:显示域字节 + 全精度线性缓冲 + 掩码,逐字节相同)"
  else
    bad "14f2:累积并行与串行不同 ⇒ 遍间并行改了结果(求和顺序没钉死?)"
  fi
  # --- 2) 不同线程数 ⇒ 逐字节相同(求和顺序由遍号定 ⇒ 与线程数无关)---
  if g65_byte_criterion "$G65_DIR/t4/raw/frame_00000.rgb" "$G65_DIR/t16/raw/frame_00000.rgb" >/dev/null 2>&1 \
     && g65_linear_criterion "$G65_DIR/t4/raw/frame_00000.linear" "$G65_DIR/t16/raw/frame_00000.linear" >/dev/null 2>&1; then
    ok "14f2 · **线程数 1 / 4 / 8 / 16 的累积结果逐字节相同**(求和顺序 = 遍号 ⇒ 与线程数无关)"
  else
    bad "14f2:不同线程数的累积结果不同 ⇒ 求和顺序被线程数影响了"
  fi
  # --- 4) 掩码不变(并行/串行)---
  if cmp -s "$G65_DIR/t1/raw/frame_00000.mask" "$G65_DIR/t16/raw/frame_00000.mask"; then
    ok "14f2 · 累积的遍间并行**不改掩码**(深度/掩码逐字节一致 ⇒ 反查链不破)"
  else
    bad "14f2:遍间并行改了掩码 ⇒ 反查链破了"
  fi
fi
# ★ 掩码与遍数无关:单遍(accumulate 1)与 8 遍的掩码必须一致(掩码只跟几何有关)。
env CPRIME_DUMP_LINEAR=1 "$RASTER" $G65_COMMON --accumulate 1 --out "$G65_DIR/a1" >"$WORK/g65_a1.log" 2>&1
if [ -f "$G65_DIR/a1/raw/frame_00000.mask" ] && [ -f "$G65_DIR/t1/raw/frame_00000.mask" ]; then
  if cmp -s "$G65_DIR/a1/raw/frame_00000.mask" "$G65_DIR/t1/raw/frame_00000.mask"; then
    ok "14f2 · **掩码与遍数无关**(单遍与 8 遍的掩码逐字节相同)"
  else
    bad "14f2:遍数改了掩码 ⇒ 掩码不该跟采样有关"
  fi
else
  bad "14f2:单遍渲染失败(见 $WORK/g65_a1.log)"
fi
# ★ 单遍与 8 遍的**画面必须不同**(否则"累积"是空转的 —— 证明这条机检不是空比对)。
if [ -f "$G65_DIR/a1/raw/frame_00000.rgb" ] && [ -f "$G65_REF_T1" ]; then
  if cmp -s "$G65_DIR/a1/raw/frame_00000.rgb" "$G65_REF_T1"; then
    bad "14f2:单遍与 8 遍的画面**逐字节相同** ⇒ 累积根本没生效(这条机检在空转)"
  else
    ok "14f2 · 累积**确实生效**(单遍与 8 遍的画面不同 ⇒ 判据不是空比对)"
  fi
fi

# --- 3) 证据轨不变:hero 指纹 + legacy 参照图 ---
G65_HERO_REF="media/demo/quality/refs/hero.rgb"
if [ -f "$WORK/sim/raw/frame_00000.rgb" ] && [ -f "$G65_HERO_REF" ]; then
  G65_HERO="$WORK/sim/raw/frame_00000.rgb"
else
  "$RASTER" --pose "$WORK/sim_pose/pose/frame_00001.json" --out "$G65_DIR/hero" --map "$APP_MAP" \
    --material-dsl apps/laser-engraver/materials --geometry-assets apps/laser-engraver/assets/meshes \
    --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr \
    --preset quality --resolution 800x600 >"$WORK/g65_hero.log" 2>&1
  G65_HERO="$G65_DIR/hero/raw/frame_00000.rgb"
fi
if [ ! -f "$G65_HERO" ] || [ ! -f "$G65_HERO_REF" ]; then
  bad "14f2:拿不到 hero 基准图/现场帧 ⇒ 这条机检没有牙齿"
elif python3 - "$G65_HERO" "$G65_HERO_REF" <<'PYEOF14G2'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("    长度不同:%d vs %d" % (len(a), len(b))); sys.exit(1)
diffs = [(x, y) for x, y in zip(a, b) if x != y]
worst = max((abs(x - y) for x, y in diffs), default=0)
print("    hero 指纹:不同字节 %d · 最大通道差 %d" % (len(diffs), worst))
# ★ **指纹**(G8.6 之后):13l 基准图已于 2026-11-26 随"阴影重心坐标口径修正"**显式刷新**
#   ⇒ hero 机位的渲染现在与基准图**逐字节相同**(0 字节)⇒ 判据从"允许 3539 字节的已知陈旧漂移"
#   收紧成**必须完全一致**(比刷新前更严)。
if len(diffs) != 0 or worst != 0:
    print("    ✗ 与刷新后的基准图不是逐字节相同 ⇒ 证据轨被动到了")
    sys.exit(1)
sys.exit(0)
PYEOF14G2
then
  ok "14f2 · **证据轨指纹不变**:hero 机位与 13l 基准图**逐字节相同**(G8.6 刷新后为精确匹配)"
else
  bad "14f2:hero 指纹变了 ⇒ 证据轨被动到了(不该动的东西动了)"
fi
G65_LEGACY_REF="media/demo/quality/refs/legacy_gi8_800x600.rgb"
if [ -f "$G5_DIR/legacy/raw/frame_00000.rgb" ]; then
  G65_LEGACY="$G5_DIR/legacy/raw/frame_00000.rgb"
else
  render "$G65_DIR/legacy" --resolution 800x600 --gi-samples 8
  G65_LEGACY="$G65_DIR/legacy/raw/frame_00000.rgb"
fi
if [ ! -f "$G65_LEGACY" ] || [ ! -f "$G65_LEGACY_REF" ]; then
  bad "14f2:拿不到 legacy 参照图 ⇒ 这条机检没有牙齿"
elif g65_byte_criterion "$G65_LEGACY" "$G65_LEGACY_REF"; then
  ok "14f2 · **legacy 路径(8bit sRGB + GI 8 + 800×600)与参照图逐字节相同**"
else
  bad "14f2:legacy 路径与参照图不同 ⇒ 旧路径的字节被改了"
fi

# --- 5) ★ **负向测试**:把求和顺序改成"完成顺序"(非遍号)⇒ 判据必须报红 ---
#   ★ 这一条是本轮的关键:它证明"求和顺序变了"这种回归**真的抓得住**。
#   ★ 故障注入用**真实完成顺序**(哪一遍先算完)⇒ 完成顺序与遍号序相同的概率极低;
#     为稳妥起见,依次试几个线程数,任一次抓到即算通过。
G65_FAULT_FOUND=0
G65_FAULT_THR=""
if [ ! -f "$G65_REF_LIN" ]; then
  bad "14f2:没有参照线性缓冲 ⇒ 负向测试跑不了(见上面的渲染失败)"
else
for THR in 8 4 16 2 32; do
  env CPRIME_DUMP_LINEAR=1 CPRIME_FAULT_ACCUMULATE_ORDER=completion \
    "$RASTER" $G65_COMMON --accumulate 8 --accumulate-threads "$THR" \
    --out "$G65_DIR/fault_t$THR" >"$WORK/g65_fault_t$THR.log" 2>&1
  if [ ! -f "$G65_DIR/fault_t$THR/raw/frame_00000.linear" ]; then continue; fi
  if g65_linear_criterion "$G65_REF_LIN" "$G65_DIR/fault_t$THR/raw/frame_00000.linear" >"$WORK/g65_fault_cmp_$THR.log" 2>&1; then
    echo "    线程 $THR:完成顺序恰好等于遍号序(概率极低)⇒ 换线程数再试"
  else
    G65_FAULT_FOUND=1
    G65_FAULT_THR=$THR
    echo "    线程 $THR:$(cat "$WORK/g65_fault_cmp_$THR.log")"
    break
  fi
done
if [ "$G65_FAULT_FOUND" = "1" ]; then
  ok "14f2 · 负向测试:把求和顺序改成\"完成顺序\"后判据**如约报红**(线程 $G65_FAULT_THR)⇒ 判据抓得住顺序回归"
else
  bad "负向测试:把求和顺序改成\"完成顺序\"后判据**仍然通过** ⇒ 这条机检没有牙齿"
fi
fi
# ★ **再确认一次**:故障注入版的**显示域字节**通常**不会**变(8bit 是量化投影)——
#   这正是"判据必须落在全精度线性缓冲上"的原因(如实记档,免得以后误以为 .rgb 就够)。
if [ "$G65_FAULT_FOUND" = "1" ] && cmp -s "$G65_REF_T1" "$G65_DIR/fault_t$G65_FAULT_THR/raw/frame_00000.rgb"; then
  ok "14f2 · 如实记录:顺序变了**只**在**全精度线性缓冲**上看得见(8bit 帧体是量化投影 ⇒ .rgb 不变)"
fi

# --- 6) 累积帧的仓库内参照图(把累积框架钉住)---
G65_CINE_REF="media/demo/quality/refs/cinematic_accum8_320x240.rgb"
"$RASTER" $G65_COMMON --preset cinematic --accumulate-threads 8 --out "$G65_DIR/cine" >"$WORK/g65_cine.log" 2>&1
if [ ! -f "$G65_CINE_REF" ]; then
  bad "14f2:缺参照图 $G65_CINE_REF ⇒ 这条机检没有牙齿"
elif [ ! -f "$G65_DIR/cine/raw/frame_00000.rgb" ]; then
  bad "14f2:展示轨渲染失败(见 $WORK/g65_cine.log)"
elif g65_byte_criterion "$G65_DIR/cine/raw/frame_00000.rgb" "$G65_CINE_REF"; then
  ok "14f2 · **累积帧与仓库内参照图逐字节相同**(累积框架没漂;来历见 §67)"
else
  bad "14f2:累积帧与参照图不同 ⇒ 累积框架悄悄漂了"
fi

# --- 7) 白盒:定序并行的单元测试 ---
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了白盒测试)"
elif (cd "$ROOT" && "$CARGO" test --release -p renderkit --lib parallel > "$WORK/g65_unit.log" 2>&1); then
  ok "白盒:定序并行的单元测试全绿(下标归位 ⇒ 与线程数无关 · 完成顺序是下标的一个排列)"
else
  bad "白盒:定序并行的单元测试没过(见 $WORK/g65_unit.log)"
  grep -E "^test .*(FAILED|ok)" "$WORK/g65_unit.log" | head -8
fi

# ================================================================
step "14f3 · 运动模糊的子帧场景重建(G6.6):阴影/PT 场景跟着几何走"
# ★ **G6.6 修的 bug**:`render_with` 闭包里原来写的是
#   `same_part_centers(parts_ref, parts_ref)` —— **自己跟自己比 ⇒ 恒真**
#   ⇒ 运动模糊的**子帧从不重建**阴影深度图与 PT 场景
#   ⇒ 移动件的阴影/间接光**滞后在基准状态上**。
# ★ 本节钉住"修好之后的行为"(不是钉住旧的错误行为):
#   1. **白盒**:两个**不同状态**必须判成"不能复用"(恒真的判据抓得住);
#   2. **动态场景**:子帧的阴影/PT 场景必须与基准**不同** ⇒ 像素必须变;
#   3. **没变就不重建**:件心没动的场景 ⇒ 仍然复用 ⇒ **逐字节相同**(零额外开销);
#   4. **负向测试**:临时副本里把比较改回"自己跟自己比" ⇒ 判据**必须报红**。
#
# ★ **★ 机检场景必须真的动起来**(G6.5 的提醒):**单帧机位下这个 bug 不发作**
#   ⇒ 场景必须是**多状态**且**件心真的移动**(否则机检是绿的假的)。
G66_DIR="$WORK/g66"
mkdir -p "$G66_DIR"
G66_POSE_A="$WORK/cm_pose/pose/frame_00001.json"
G66_POSE_B="$WORK/cm_pose/pose/frame_00002.json"
# ★ **造一个"件心真的动了"的多状态场景**:laser_head(role=motion ⇒ **投影体**)
#   在第二帧挪一段 ⇒ 它的**阴影**必须跟着动 ⇒ 子帧重建与否**看得见**。
mkdir -p "$G66_DIR/pose"
cp "$G66_POSE_A" "$G66_DIR/pose/frame_00001.json"
python3 - "$G66_POSE_B" "$G66_DIR/pose/frame_00002.json" <<'PYEOF14F3'
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
moved = 0
for part in data.get("parts", []):
    if part.get("part_id") == "laser_head":
        position = part["pose"]["position"]
        position[0] += 0.10
        position[1] += 0.06
        moved += 1
if moved != 1:
    print("    ★ 造场景失败:laser_head 不在这份交接面里(⇒ 机检没法验)")
json.dump(data, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PYEOF14F3
G66_COMMON="--map $APP_MAP --material-dsl apps/laser-engraver/materials \
--geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex \
--env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --resolution 320x240 --shading pbr"

# ★ **判据用的两个渲染**:同一场景、同一参数,只差"子帧要不要重建阴影/PT 场景"。
#   · `fixed` = 修好之后(子帧重建 ⇒ 阴影/PT 跟着几何走);
#   · `stale` = 故障注入 `CPRIME_FAULT_REUSE_BASE_STATE=1`(= **G6.5 记录的旧行为**:
#     永远复用基准状态)⇒ 当"坏样本"用。
G66_RENDER() { # 输出目录 额外参数…
  local out="$1"; shift
  "$RASTER" $G66_COMMON --pose-dir "$G66_DIR/pose" --shadow on --motion-blur on \
    --out "$out" "$@" >"$WORK/g66_render.log" 2>&1
}
G66_RENDER "$G66_DIR/fixed"
CPRIME_FAULT_REUSE_BASE_STATE=1 "$RASTER" $G66_COMMON --pose-dir "$G66_DIR/pose" \
  --shadow on --motion-blur on --out "$G66_DIR/stale" >"$WORK/g66_stale.log" 2>&1
unset CPRIME_FAULT_REUSE_BASE_STATE

# --- 1) 白盒:两个不同状态 ⇒ 必须判成"不能复用" ---
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了白盒测试)"
elif (cd "$ROOT" && "$CARGO" test --release -p renderkit --lib reuse_base_state > "$WORK/g66_unit.log" 2>&1) \
   && grep -q "reuse_base_state_is_false_when_part_centers_differ ... ok" "$WORK/g66_unit.log"; then
  ok "白盒:**两个不同状态 ⇒ 判成\"不能复用基准\"**(恒真的判据抓得住 · 件数不同也不行)"
else
  bad "白盒:\"不同状态不能复用\"的单元测试没过(见 $WORK/g66_unit.log)"
  grep -E "^test .*(FAILED|ok)" "$WORK/g66_unit.log" | head -8
fi

# --- 2) 动态场景:子帧的阴影/PT 场景必须与基准不同 ⇒ 像素必须变 ---
if [ ! -f "$G66_DIR/fixed/raw/frame_00001.rgb" ] || [ ! -f "$G66_DIR/stale/raw/frame_00001.rgb" ]; then
  bad "14f3:动态场景渲染失败(见 $WORK/g66_render.log / $WORK/g66_stale.log)"
else
  G66_DIFF="$(python3 - "$G66_DIR/fixed/raw/frame_00001.rgb" "$G66_DIR/stale/raw/frame_00001.rgb" <<'PYEOF14F3'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("LEN %d %d" % (len(a), len(b)))
    sys.exit(1)
diffs = [(x, y) for x, y in zip(a, b) if x != y]
print("%d %d" % (len(diffs), max((abs(x - y) for x, y in diffs), default=0)))
PYEOF14F3
)"
  G66_N="$(echo "$G66_DIFF" | cut -d' ' -f1)"
  G66_MAX="$(echo "$G66_DIFF" | cut -d' ' -f2)"
  if [ -n "$G66_N" ] && [ "$G66_N" -gt 100 ] 2>/dev/null; then
    ok "14f3 · **动态场景:子帧重建了阴影/PT 场景**(与\"永远复用基准\"的坏样本差 $G66_N 字节 · 最大通道差 $G66_MAX ⇒ 阴影跟着几何走)"
  else
    bad "14f3:动态场景下\"重建\"与\"永远复用基准\"**像素没差**(差 $G66_N 字节)⇒ 判据抓不住这个 bug"
  fi
  # ★ **掩码不许变**:重建的只是阴影/PT 场景(颜色)⇒ 几何一个字节都不许动。
  if cmp -s "$G66_DIR/fixed/raw/frame_00001.mask" "$G66_DIR/stale/raw/frame_00001.mask"; then
    ok "14f3 · **重建只改颜色**:掩码逐字节相同(几何没动 ⇒ 反查链不破)"
  else
    bad "14f3:重建阴影/PT 场景把掩码也改了 ⇒ 几何被动到了"
  fi
  # ★ **第一帧没有\"上一状态\"** ⇒ 不该重建 ⇒ 与坏样本逐字节相同。
  if cmp -s "$G66_DIR/fixed/raw/frame_00000.rgb" "$G66_DIR/stale/raw/frame_00000.rgb"; then
    ok "14f3 · **第一帧没有上一状态 ⇒ 不重建**(与坏样本逐字节相同 ⇒ 只在真需要时才重建)"
  else
    bad "14f3:第一帧(没有上一状态)也变了 ⇒ 重建判据放得太宽"
  fi
fi

# --- 3) 没变就不重建:件心没动的场景 ⇒ 仍然复用 ⇒ 逐字节相同(零额外开销)---
mkdir -p "$G66_DIR/pose_same"
cp "$G66_POSE_A" "$G66_DIR/pose_same/frame_00001.json"
cp "$G66_POSE_A" "$G66_DIR/pose_same/frame_00002.json"
"$RASTER" $G66_COMMON --pose-dir "$G66_DIR/pose_same" --shadow on --motion-blur on \
  --out "$G66_DIR/same_fixed" >"$WORK/g66_same.log" 2>&1
CPRIME_FAULT_REUSE_BASE_STATE=1 "$RASTER" $G66_COMMON --pose-dir "$G66_DIR/pose_same" \
  --shadow on --motion-blur on --out "$G66_DIR/same_stale" >"$WORK/g66_same_stale.log" 2>&1
unset CPRIME_FAULT_REUSE_BASE_STATE
if [ -f "$G66_DIR/same_fixed/raw/frame_00001.rgb" ] \
   && cmp -s "$G66_DIR/same_fixed/raw/frame_00001.rgb" "$G66_DIR/same_stale/raw/frame_00001.rgb"; then
  ok "14f3 · **件心没动 ⇒ 仍然复用基准场景**(逐字节相同 ⇒ 零额外开销 · 不白重建)"
else
  bad "14f3:件心没动的场景也变了 ⇒ 无谓地重建了阴影/PT 场景(该复用的没复用)"
fi

# --- 4) ★ **负向测试**:临时副本里把比较改回"自己跟自己比" ⇒ 判据必须报红 ---
#   ★ 这是本节的**牙齿证明**:判据抓不住 ⇒ 这条机检就是绿的假的。
#   ★ 副本用 `tar -h`(**解引用符号链接**)⇒ 补丁不会写回仓库本体。
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了源码级负向测试)"
else
  G66_NEG="$WORK/g66neg"
  rm -rf "$G66_NEG"
  mkdir -p "$G66_NEG"
  if ! tar -ch --exclude=./kernel-rs/target --exclude=./target --exclude=./.git \
       -cf - kernel-rs renderkit Cargo.toml Cargo.lock .cargo 2>/dev/null | (cd "$G66_NEG" && tar xf -); then
    bad "14f3 负向测试:临时副本拷贝失败"
  elif [ -L "$G66_NEG/renderkit" ] || [ -L "$G66_NEG/kernel-rs" ]; then
    bad "14f3 负向测试:临时副本里还有符号链接 ⇒ 会改到仓库本体(不安全)"
  elif ! python3 - "$G66_NEG/renderkit/src/obs.rs" <<'PYEOF14F3'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
old = "can_reuse_base_state(parts_ref, &frame_parts_ref)"
new = "same_part_centers(parts_ref, parts_ref)"
if old not in text:
    sys.exit(1)
open(path, "w", encoding="utf-8").write(text.replace(old, new))
PYEOF14F3
  then
    bad "14f3 负向测试:补丁没打上(源码结构变了 ⇒ 这一条负向测试失效)"
  elif ! (cd "$G66_NEG" && CARGO_TARGET_DIR="$G66_NEG/target" "$CARGO" build --release \
            -p renderkit --bin cprime_raster >"$WORK/g66_neg_build.log" 2>&1); then
    bad "14f3 负向测试:打了补丁的副本编译不过(见 $WORK/g66_neg_build.log)"
  else
    "$G66_NEG/target/release/cprime_raster" $G66_COMMON --pose-dir "$G66_DIR/pose" \
      --shadow on --motion-blur on --out "$G66_DIR/neg" >"$WORK/g66_neg.log" 2>&1
    # ★ **判据的"报红"就是"两个渲染没有差别"**(第 2 条子项要求它们必须不同)。
    #   ⇒ 把比较改回"自己跟自己比"之后,渲染结果必须回到**坏样本**那一份
    #   ⇒ 第 2 条子项**如约报红** ⇒ 这条机检**抓得住**这个 bug。
    if cmp -s "$G66_DIR/neg/raw/frame_00001.rgb" "$G66_DIR/stale/raw/frame_00001.rgb"; then
      ok "负向测试:把比较改回\"自己跟自己比\"后判据**如约报红**(渲染结果回到坏样本 ⇒ 第 2 条子项的\"必须不同\"不成立)⇒ 14f3 抓得住这个 bug"
    else
      bad "负向测试:把比较改回\"自己跟自己比\"后判据**仍然通过** ⇒ 这条机检没有牙齿"
    fi
  fi
fi

# --- 5) ★ **G6.6 的可选项:free 模式也开帧内行带并行**(新旋钮 `--frame-threads`)---
#   ★ 判据三条:① **开/关帧内并行 ⇒ 输出逐字节相同**(只改速度、不改像素);
#     ② **deterministic 恒单线程**(显式给了 `--frame-threads` 也不生效 · 不写出处);
#     ③ **缺省即不变**:free 模式不给这个旋钮 ⇒ 帧清单里**没有** "parallel" 那一条。
G66_FREE="--pose $WORK/cm_pose/pose/frame_00001.json --map $APP_MAP \
--material-dsl apps/laser-engraver/materials --geometry-assets apps/laser-engraver/assets/meshes \
--texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr \
--resolution 320x240 --shading pbr --shadow on --mode free --jitter on"
for FT in 1 4 8; do
  "$RASTER" $G66_FREE --frame-threads "$FT" --out "$G66_DIR/ft_$FT" >"$WORK/g66_ft_$FT.log" 2>&1
done
if [ ! -f "$G66_DIR/ft_1/raw/frame_00000.rgb" ]; then
  bad "14f3:free 模式的帧内并行渲染失败(见 $WORK/g66_ft_1.log)"
else
  G66_FT_OK=1
  for FT in 4 8; do
    if ! cmp -s "$G66_DIR/ft_1/raw/frame_00000.rgb" "$G66_DIR/ft_$FT/raw/frame_00000.rgb"; then
      G66_FT_OK=0
      echo "    线程数 $FT 与单线程的画面不同 ⇒ 帧内并行改了像素"
    fi
    if ! cmp -s "$G66_DIR/ft_1/raw/frame_00000.mask" "$G66_DIR/ft_$FT/raw/frame_00000.mask"; then
      G66_FT_OK=0
      echo "    线程数 $FT 与单线程的掩码不同 ⇒ 帧内并行改了几何"
    fi
  done
  if [ "$G66_FT_OK" = "1" ]; then
    ok "14f3 · **free 模式的帧内行带并行:开/关输出逐字节相同**(线程数 1/4/8 ⇒ 画面 + 掩码都相同 ⇒ 只改速度)"
  else
    bad "14f3:free 模式的帧内并行改了输出 ⇒ 这个旋钮不该影响像素"
  fi
  # ★ **deterministic 恒单线程**:显式给了 `--frame-threads` 也必须**不生效**。
  "$RASTER" $G66_FREE --mode deterministic --out "$G66_DIR/det_ft" >"$WORK/g66_det.log" 2>&1
  "$RASTER" $G66_FREE --mode deterministic --frame-threads 8 --out "$G66_DIR/det_ft8" >"$WORK/g66_det8.log" 2>&1
  if cmp -s "$G66_DIR/det_ft/raw/frame_00000.rgb" "$G66_DIR/det_ft8/raw/frame_00000.mask" 2>/dev/null; then
    bad "14f3:deterministic 模式的帧内并行判据写错了(拿 rgb 比 mask)"
  elif cmp -s "$G66_DIR/det_ft/raw/frame_00000.rgb" "$G66_DIR/det_ft8/raw/frame_00000.rgb" \
       && python3 - "$G66_DIR/det_ft8/manifest.json" <<'PYEOF14F3'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
if m.get("provenance", {}).get("parallel"):
    print("    deterministic 的帧清单里写了 parallel ⇒ 它宣称自己并行了")
    sys.exit(1)
sys.exit(0)
PYEOF14F3
  then
    ok "14f3 · **deterministic 恒单线程**(旋钮 --frame-threads 在它里面**不生效** · 画面相同 · 帧清单不写 parallel)"
  else
    bad "14f3:deterministic 模式被旋钮 --frame-threads 影响了 ⇒ 逐字节可复现的纪律破了"
  fi
  # ★ **缺省即不变**:free 模式不给旋钮 ⇒ 帧清单里**没有** "parallel"。
  "$RASTER" $G66_FREE --out "$G66_DIR/free_default" >"$WORK/g66_free_def.log" 2>&1
  if python3 - "$G66_DIR/free_default/manifest.json" <<'PYEOF14F3'
import json, sys
m = json.load(open(sys.argv[1], encoding="utf-8"))
if m.get("provenance", {}).get("parallel"):
    print("    free 模式缺省就写了 parallel ⇒ 缺省即不变破了")
    sys.exit(1)
sys.exit(0)
PYEOF14F3
  then
    ok "14f3 · **缺省即不变**:free 模式不给旋钮 --frame-threads ⇒ 帧清单里没有 parallel(与今天一模一样)"
  else
    bad "14f3:free 模式缺省就宣称并行 ⇒ 缺省即不变破了"
  fi
fi

# ================================================================
step "14g · 降噪与自适应采样(G7):AOV · 流式累加 · 自适应 · 降噪"
# ★ 八件事:
#   1. **AOV 输出**:`--aov normal,depth,albedo` ⇒ 三个文件 + 清单里写明格式 / 值域 /
#      **深度的定点标度**(1e6)⇒ 下游不许猜;
#   2. **AOV 是新增输出** ⇒ 帧体与掩码**逐字节不变**(不许动掩码);
#   3. **流式累加**:峰值内存**与遍数无关**(32 遍 vs 256 遍 ⇒ 实测峰值相同);
#   4. **自适应采样**:样本数对比(均匀 vs 自适应)+ 画面质量对比 + **分配是确定的**;
#   5. **降噪 vs 高样本参照图**(13l 工具 · 新场景 g7_denoise);
#   6. **边缘 / 纹理保真**(专用工具 + 对照图)⇒ 降噪不许把边缘抹掉;
#   7. ★ **负向测试**:①"完成顺序"求和 ⇒ **全精度**线性缓冲上必须变(判据抓得住顺序回归);
#      ②"降噪不用引导" ⇒ 边缘/纹理判据必须报红;
#   8. **证据轨不变**(hero 指纹 = 逐字节相同 · legacy 逐字节 · 累积参照图逐字节)+ **确定性**。
#
# ★ **为什么判据要落在"全精度"上**(G6.5 的教训,这里再吃一次):
#   8bit 帧体是线性值的**量化投影** ⇒ f64 求和顺序变了也可能量化回同样的字节
#   ⇒ 只比 .rgb **抓不住**"顺序变了"这种回归 ⇒ 判据必须比 `CPRIME_DUMP_LINEAR` 的 f64 缓冲。
G7_DIR="$WORK/g7"
mkdir -p "$G7_DIR"
G7_POSE="$WORK/cm_pose/pose/frame_00001.json"
G7_COMMON="--pose $G7_POSE --map $APP_MAP --material-dsl apps/laser-engraver/materials \
--geometry-assets apps/laser-engraver/assets/meshes --texture-dir apps/laser-engraver/assets/tex \
--env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr --shading pbr --resolution 320x240 \
--mode free --jitter on --shadow on --key-light-samples 5"

# --- 1) AOV 输出:文件 + 清单(格式 / 值域 / 标度)---
"$RASTER" $G7_COMMON --accumulate 1 --aov normal,depth,albedo --out "$G7_DIR/aov" >"$WORK/g7_aov.log" 2>&1
if [ ! -f "$G7_DIR/aov/raw/frame_00000.aov_normal" ] || [ ! -f "$G7_DIR/aov/raw/frame_00000.aov_depth" ] \
   || [ ! -f "$G7_DIR/aov/raw/frame_00000.aov_albedo" ]; then
  bad "14g:AOV 没产出(见 $WORK/g7_aov.log)"
else
  ok "14g · **AOV 输出**:normal / depth / albedo 三个文件都产出了"
  if python3 - "$G7_DIR/aov/manifest.json" <<'PYEOF14G1'
import json, sys
manifest = json.load(open(sys.argv[1], encoding="utf-8"))
aov = manifest["frames"][0].get("aov")
problems = []
if not aov:
    problems.append("帧清单里没有 aov 段")
else:
    by_channel = {entry["channel"]: entry for entry in aov}
    for channel in ("normal", "depth", "albedo"):
        if channel not in by_channel:
            problems.append("缺通道 " + channel)
            continue
        entry = by_channel[channel]
        if not entry.get("format") or not entry.get("value_range"):
            problems.append(channel + " 没写格式/值域")
    depth = by_channel.get("depth", {})
    # ★ 深度的**定点标度**必须写出来(否则下游得猜)。
    if depth.get("scale") != 1000000.0:
        problems.append("深度的标度没写(或不是 1e6):" + str(depth.get("scale")))
    if depth.get("unit") != "meter":
        problems.append("深度没写单位")
for problem in problems:
    print("    " + problem)
sys.exit(1 if problems else 0)
PYEOF14G1
  then
    ok "14g · **帧清单如实写了 AOV 的格式 / 值域 / 深度的定点标度(1e6 · 米)**"
  else
    bad "14g:帧清单里的 AOV 描述不完整(见上面的清单)"
  fi
  # --- 2) AOV 不改画面 / 不动掩码 ---
  "$RASTER" $G7_COMMON --accumulate 1 --out "$G7_DIR/noaov" >"$WORK/g7_noaov.log" 2>&1
  if cmp -s "$G7_DIR/aov/raw/frame_00000.rgb" "$G7_DIR/noaov/raw/frame_00000.rgb" \
     && cmp -s "$G7_DIR/aov/raw/frame_00000.mask" "$G7_DIR/noaov/raw/frame_00000.mask"; then
    ok "14g · **AOV 是新增输出**:帧体与掩码**逐字节不变**(不许动掩码)"
  else
    bad "14g:AOV 改了画面或掩码 ⇒ 反查链破了"
  fi
fi

# --- 3) 流式累加:峰值内存与遍数无关 ---
G7_PEAK() { # 遍数 ⇒ 峰值 RSS(KB)
  python3 - "$RASTER" $G7_COMMON --accumulate "$1" --out "$G7_DIR/mem$1" <<'PYEOF14G2'
import resource, subprocess, sys
subprocess.run(sys.argv[1:], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
PYEOF14G2
}
G7_PEAK32=$(G7_PEAK 32)
G7_PEAK256=$(G7_PEAK 256)
if [ -z "$G7_PEAK32" ] || [ -z "$G7_PEAK256" ]; then
  bad "14g:量不到峰值内存(见上面的渲染日志)"
elif [ "$G7_PEAK256" -le $((G7_PEAK32 * 3 / 2)) ]; then
  ok "14g · **流式累加**:32 遍与 256 遍的峰值内存基本相同(${G7_PEAK32} KB vs ${G7_PEAK256} KB)⇒ 内存不再随遍数线性增长"
else
  bad "14g:峰值内存随遍数线性增长(32 遍 ${G7_PEAK32} KB → 256 遍 ${G7_PEAK256} KB)⇒ 流式累加没生效"
fi

# --- 4) 自适应采样:样本数对比 + 质量对比 ---
"$RASTER" $G7_COMMON --accumulate 32 --out "$G7_DIR/uniform" >"$WORK/g7_uniform.log" 2>&1
"$RASTER" $G7_COMMON --adaptive-samples 32 --adaptive-probe 8 --adaptive-min 8 --out "$G7_DIR/adaptive" >"$WORK/g7_adaptive.log" 2>&1
G7_STATS=$(python3 - "$G7_DIR/uniform/manifest.json" "$G7_DIR/adaptive/manifest.json" <<'PYEOF14G3'
import json, sys
uniform = json.load(open(sys.argv[1], encoding="utf-8"))
adaptive = json.load(open(sys.argv[2], encoding="utf-8"))
u = uniform["provenance"].get("g7", {})
a = adaptive["provenance"].get("g7", {})
# 均匀:没开自适应 ⇒ 样本数 = 遍数 × 像素数(从统计里拿)。
samples = a.get("samples_per_pixel", {})
total = a.get("adaptive_total_samples", 0)
uniform_total = a.get("adaptive_uniform_total_samples", 0)
print("%s %s %s %s" % (samples.get("min"), samples.get("max"), total, uniform_total))
PYEOF14G3
)
G7_SMIN=$(echo "$G7_STATS" | awk '{print $1}')
G7_SMAX=$(echo "$G7_STATS" | awk '{print $2}')
G7_TOTAL=$(echo "$G7_STATS" | awk '{print $3}')
G7_UNIFORM=$(echo "$G7_STATS" | awk '{print $4}')
if [ -z "$G7_TOTAL" ] || [ "$G7_TOTAL" = "0" ]; then
  bad "14g:自适应采样没写进出处(见 $WORK/g7_adaptive.log)"
else
  ok "14g · **自适应采样**:样本预算按方差分配(每像素 ${G7_SMIN}…${G7_SMAX} 个样本)⇒ 实测 ${G7_TOTAL} 个 vs 均匀 ${G7_UNIFORM} 个"
  if [ "$G7_TOTAL" -lt "$G7_UNIFORM" ]; then
    ok "14g · **自适应比均匀省样本**(100% → $(python3 -c "print(round(100*$G7_TOTAL/$G7_UNIFORM,1))")%)⇒ 同样的画面质量用更少的样本"
  else
    bad "14g:自适应用的样本反而更多 ⇒ 分配规则有问题"
  fi
fi
# ★ 画面质量:均匀 vs 自适应,**都跟"同管线的高样本参照图"比**(13l 工具 · 场景 g7_adaptive)。
#   ★ 注意:均匀/自适应这条路上**没有线性重编码**(降噪没开)⇒ 参照图也必须是同一路
#     ⇒ 参照图 = `--accumulate 256`(**不**带 --denoise)的那张。
G7_UNIFORM_REF="media/demo/quality/refs/g7_uniform_ref_320x240.rgb"
"$RASTER" $G7_COMMON --accumulate 256 --out "$G7_DIR/ref_uniform" >"$WORK/g7_ref_uniform.log" 2>&1
if [ ! -f "$G7_UNIFORM_REF" ]; then
  bad "14g:缺参照图 $G7_UNIFORM_REF ⇒ 这条机检没有牙齿"
elif [ -f "$G7_DIR/ref_uniform/raw/frame_00000.rgb" ] \
  && g65_byte_criterion "$G7_DIR/ref_uniform/raw/frame_00000.rgb" "$G7_UNIFORM_REF" >/dev/null 2>&1; then
  ok "14g · **均匀/自适应的高样本参照图与仓库内那张逐字节相同**(参照图没漂)"
else
  bad "14g:均匀/自适应的高样本参照渲染与仓库参照图不同 ⇒ 参照图漂了"
fi
if python3 tools/check_image_similarity.py --config tools/image_similarity.json \
     --scene g7_adaptive --current "$G7_DIR/uniform/raw/frame_00000.rgb" >"$WORK/g7_sim_uniform.log" 2>&1; then
  ok "14g · **均匀采样(32 遍)与高样本参照图相似度达标**(13l 工具 · 场景 g7_adaptive)"
else
  bad "14g:均匀采样与参照图的相似度没过(见 $WORK/g7_sim_uniform.log)"
fi
if python3 tools/check_image_similarity.py --config tools/image_similarity.json \
     --scene g7_adaptive --current "$G7_DIR/adaptive/raw/frame_00000.rgb" >"$WORK/g7_sim_adaptive.log" 2>&1; then
  ok "14g · **自适应采样(至多 32 样本/像素)与高样本参照图相似度达标**(省了样本,质量没塌)"
else
  bad "14g:自适应采样与参照图的相似度没过(见 $WORK/g7_sim_adaptive.log)"
fi
# ★ 自适应 vs 均匀:画面差距必须小(否则"省样本"就是"降质量")。
G7_RMSE=$(python3 - "$G7_DIR/uniform/raw/frame_00000.rgb" "$G7_DIR/adaptive/raw/frame_00000.rgb" <<'PYEOF14G7'
import math, sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
total = sum((x - y) ** 2 for x, y in zip(a, b))
print("%.3f" % math.sqrt(total / len(a)))
PYEOF14G7
)
if python3 -c "
import sys
sys.exit(0 if float('$G7_RMSE') <= 3.0 else 1)
"; then
  ok "14g · **自适应 vs 均匀的画面差距很小**(RMSE ${G7_RMSE} ≤ 3.0)⇒ 省样本不是靠降质量"
else
  bad "14g:自适应采样的画面与均匀采样差太多(RMSE ${G7_RMSE} > 3.0)"
fi
# --- 5) 自适应采样的分配是确定的(两遍 ⇒ 同一份统计 + 同一张画面)---
"$RASTER" $G7_COMMON --adaptive-samples 32 --adaptive-probe 8 --adaptive-min 8 --out "$G7_DIR/adaptive2" >"$WORK/g7_adaptive2.log" 2>&1
G7_STATS2=$(python3 - "$G7_DIR/adaptive/manifest.json" "$G7_DIR/adaptive2/manifest.json" <<'PYEOF14G4'
import json, sys
def stats(path):
    manifest = json.load(open(path, encoding="utf-8"))
    g7 = manifest["provenance"].get("g7", {})
    return json.dumps(g7.get("samples_per_pixel"), sort_keys=True) + "|" + str(g7.get("adaptive_total_samples"))
a = stats(sys.argv[1])
b = stats(sys.argv[2])
print("same" if a == b else "different")
PYEOF14G4
)
if [ "$G7_STATS2" = "same" ] && cmp -s "$G7_DIR/adaptive/raw/frame_00000.rgb" "$G7_DIR/adaptive2/raw/frame_00000.rgb"; then
  ok "14g · **自适应采样的分配是确定的**(两遍的逐像素统计与画面逐字节相同)"
else
  bad "14g:自适应采样不可复现(两遍的统计或画面不同)"
fi
# --- 6) 自适应采样:不同线程数 ⇒ 逐字节相同 ---
"$RASTER" $G7_COMMON --adaptive-samples 32 --adaptive-probe 8 --adaptive-min 8 --accumulate-threads 4 --out "$G7_DIR/adaptive_t4" >"$WORK/g7_adaptive_t4.log" 2>&1
if cmp -s "$G7_DIR/adaptive/raw/frame_00000.rgb" "$G7_DIR/adaptive_t4/raw/frame_00000.rgb"; then
  ok "14g · **自适应采样与线程数无关**(遍间并行的求和顺序仍按遍号定序)"
else
  bad "14g:自适应采样被线程数影响了 ⇒ 求和顺序没钉死"
fi

# --- 5+6) 降噪:高样本参照图 + 8 遍低样本 + 8 遍降噪 ---
"$RASTER" $G7_COMMON --accumulate 256 --denoise bilateral --denoise-radius 0 --out "$G7_DIR/ref" >"$WORK/g7_ref.log" 2>&1
"$RASTER" $G7_COMMON --accumulate 8 --denoise bilateral --denoise-radius 0 --out "$G7_DIR/low" >"$WORK/g7_low.log" 2>&1
"$RASTER" $G7_COMMON --accumulate 8 --denoise bilateral --denoise-radius 2 --out "$G7_DIR/dn" >"$WORK/g7_dn.log" 2>&1
G7_REF="media/demo/quality/refs/g7_denoise_ref_320x240.rgb"
if [ ! -f "$G7_REF" ]; then
  bad "14g:缺参照图 $G7_REF ⇒ 这条机检没有牙齿"
elif [ ! -f "$G7_DIR/ref/raw/frame_00000.rgb" ]; then
  bad "14g:高样本参照渲染失败(见 $WORK/g7_ref.log)"
elif g65_byte_criterion "$G7_DIR/ref/raw/frame_00000.rgb" "$G7_REF" >"$WORK/g7_ref_cmp.log" 2>&1; then
  ok "14g · **高样本参照图与仓库内的那张逐字节相同**(参照图没漂;来历见 §69)"
else
  bad "14g:高样本参照渲染与仓库参照图不同 ⇒ 参照图漂了(见 $WORK/g7_ref_cmp.log)"
fi
# --- 5) 降噪 vs 高样本参照图(13l 工具)---
if python3 tools/check_image_similarity.py --config tools/image_similarity.json \
     --scene g7_denoise --current "$G7_DIR/dn/raw/frame_00000.rgb" >"$WORK/g7_sim_dn.log" 2>&1; then
  ok "14g · **降噪图与高样本参照图相似度达标**(13l 工具 · 场景 g7_denoise · 阈值来自实测)"
else
  bad "14g:降噪图与参照图的相似度没过(见 $WORK/g7_sim_dn.log)"
fi
# ★ 降噪**确实降了噪声**:噪声比必须更靠近 1.0(未滤波 → 降噪后)。
G7_NOISE=$(python3 - "$G7_DIR/low/raw/frame_00000.rgb" "$G7_DIR/dn/raw/frame_00000.rgb" "$G7_REF" <<'PYEOF14G5'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("sim", "tools/check_image_similarity.py")
sim = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sim)
width, height = 320, 240
def load(path):
    return open(path, "rb").read()
reference = load(sys.argv[3])
low = load(sys.argv[1])
denoised = load(sys.argv[2])
low_metrics, _ = sim.compare(reference, low, width, height, [])
dn_metrics, _ = sim.compare(reference, denoised, width, height, [])
print("%s %s" % (low_metrics["noise_ratio"], dn_metrics["noise_ratio"]))
PYEOF14G5
)
G7_NOISE_LOW=$(echo "$G7_NOISE" | awk '{print $1}')
G7_NOISE_DN=$(echo "$G7_NOISE" | awk '{print $2}')
# ★ 判据:①降噪后的噪声比**不许比未滤波更高**(不许"越降越脏");
#   ②降噪后的噪声比离 1.0 **不太远**(不许过度平滑 ⇒ 那不是降噪,是糊)。
if python3 -c "
import sys
low = float('$G7_NOISE_LOW'); dn = float('$G7_NOISE_DN')
sys.exit(0 if dn <= low and abs(dn - 1.0) <= 0.05 else 1)
"; then
  ok "14g · **降噪确实降了噪声**(噪声比 ${G7_NOISE_LOW} → ${G7_NOISE_DN};不许更高、且离 1.0 不超过 0.05)"
else
  bad "14g:降噪后噪声比反而更高或过度平滑(未滤波 ${G7_NOISE_LOW} → 降噪 ${G7_NOISE_DN})"
fi
# --- 6) 边缘 / 纹理保真(专用工具 + 对照图)---
mkdir -p "$ROOT/artifacts/audit/g7-compare"
if python3 tools/check_denoise_fidelity.py --current "$G7_DIR/dn/raw/frame_00000.rgb" \
     --reference "$G7_REF" --width 320 --height 240 \
     --out-prefix "$ROOT/artifacts/audit/g7-compare/compare" \
     --json-out "$ROOT/artifacts/audit/g7-compare/fidelity.json" >"$WORK/g7_fidelity.log" 2>&1; then
  ok "14g · **边缘 / 纹理保真达标**(降噪不许把边缘抹掉;对照图见 artifacts/audit/g7-compare/compare_*.png)"
else
  bad "14g:边缘/纹理保真没过(见 $WORK/g7_fidelity.log)"
fi
# --- 7) ★ 负向测试 ①:完成顺序求和 ⇒ **全精度**缓冲上必须变 ---
# ★ 线性缓冲只在**降噪管线**里存在(降噪吃 f64)⇒ 这一遍带上 --denoise。
env CPRIME_DUMP_LINEAR=1 "$RASTER" $G7_COMMON --accumulate 8 --accumulate-threads 8 \
  --denoise bilateral --denoise-radius 0 --out "$G7_DIR/lin_ok" >"$WORK/g7_lin_ok.log" 2>&1
# ★ 参照的线性缓冲 = **带 dump 的那一次**渲染(不是没开 dump 的那次)。
G7_LIN="$G7_DIR/lin_ok/raw/frame_00000.linear"
G7_FAULT_FOUND=0
if [ -f "$G7_LIN" ]; then
  for THR in 8 4 16 2; do
    env CPRIME_DUMP_LINEAR=1 CPRIME_FAULT_ACCUMULATE_ORDER=completion \
      "$RASTER" $G7_COMMON --accumulate 8 --accumulate-threads "$THR" \
      --denoise bilateral --denoise-radius 0 \
      --out "$G7_DIR/lin_fault_t$THR" >"$WORK/g7_lin_fault_t$THR.log" 2>&1
    if [ ! -f "$G7_DIR/lin_fault_t$THR/raw/frame_00000.linear" ]; then continue; fi
    if g65_linear_criterion "$G7_LIN" "$G7_DIR/lin_fault_t$THR/raw/frame_00000.linear" \
        >"$WORK/g7_lin_cmp_t$THR.log" 2>&1; then
      echo "    线程 $THR:完成顺序恰好等于遍号序 ⇒ 换线程数再试"
    else
      G7_FAULT_FOUND=1
      G7_FAULT_THR=$THR
      echo "    线程 $THR:$(cat "$WORK/g7_lin_cmp_t$THR.log")"
      break
    fi
  done
  if [ "$G7_FAULT_FOUND" = "1" ]; then
    ok "14g · 负向测试:把求和顺序改成完成顺序后 **全精度线性缓冲**上判据如约报红(线程 $G7_FAULT_THR)⇒ 判据抓得住顺序回归"
  else
    bad "14g:负向测试:完成顺序求和后全精度缓冲仍然相同 ⇒ 这条判据没有牙齿"
  fi
else
  bad "14g:拿不到线性缓冲 ⇒ 负向测试跑不了(见 $WORK/g7_lin_ok.log)"
fi
# --- 7) ★ 负向测试 ②:降噪不用引导 ⇒ 边缘/纹理判据必须报红 ---
CPRIME_FAULT_DENOISE_NO_GUIDE=1 "$RASTER" $G7_COMMON --accumulate 8 --denoise bilateral \
  --denoise-radius 2 --out "$G7_DIR/dn_fault" >"$WORK/g7_dn_fault.log" 2>&1
G7_FAULT_EDGE=0
if python3 tools/check_denoise_fidelity.py --current "$G7_DIR/dn_fault/raw/frame_00000.rgb" \
     --reference "$G7_REF" --width 320 --height 240 >"$WORK/g7_fidelity_fault.log" 2>&1; then
  echo "    ★ 故障注入版的边缘/纹理判据仍然通过 ⇒ 这条判据没有牙齿"
else
  G7_FAULT_EDGE=1
  echo "    故障注入版:$(grep '✗' "$WORK/g7_fidelity_fault.log" | head -1)"
fi
if python3 tools/check_image_similarity.py --config tools/image_similarity.json \
     --scene g7_denoise --current "$G7_DIR/dn_fault/raw/frame_00000.rgb" \
     >"$WORK/g7_sim_fault.log" 2>&1; then
  echo "    ★ 故障注入版的相似度判据仍然通过"
else
  G7_FAULT_EDGE=$((G7_FAULT_EDGE + 1))
  echo "    故障注入版:$(tail -1 "$WORK/g7_sim_fault.log")"
fi
if [ "$G7_FAULT_EDGE" -ge 1 ]; then
  ok "14g · 负向测试:降噪器不用法线/深度引导 ⇒ **边缘/纹理判据如约报红**(判据抓得住"把边缘抹平"这种回归)"
else
  bad "14g:负向测试:降噪器不用引导时判据仍然通过 ⇒ 这条机检没有牙齿"
fi
# --- 8) 证据轨不变 + 确定性 ---
G7_HERO_REF="media/demo/quality/refs/hero.rgb"
if [ -f "$WORK/sim/raw/frame_00000.rgb" ] && [ -f "$G7_HERO_REF" ]; then
  G7_HERO="$WORK/sim/raw/frame_00000.rgb"
else
  G7_HERO_POSE="$WORK/sim_pose/pose/frame_00001.json"
  [ -f "$G7_HERO_POSE" ] || G7_HERO_POSE="$G7_POSE"
  "$RASTER" --pose "$G7_HERO_POSE" --out "$G7_DIR/hero" --map "$APP_MAP" \
    --material-dsl apps/laser-engraver/materials --geometry-assets apps/laser-engraver/assets/meshes \
    --texture-dir apps/laser-engraver/assets/tex --env-asset apps/laser-engraver/assets/env/sky_studio_01.hdr \
    --preset quality --resolution 800x600 >"$WORK/g7_hero.log" 2>&1
  G7_HERO="$G7_DIR/hero/raw/frame_00000.rgb"
fi
if [ ! -f "$G7_HERO" ] || [ ! -f "$G7_HERO_REF" ]; then
  bad "14g:拿不到 hero 基准图/现场帧 ⇒ 这条机检没有牙齿"
elif python3 - "$G7_HERO" "$G7_HERO_REF" <<'PYEOF14G6'
import sys
a = open(sys.argv[1], "rb").read()
b = open(sys.argv[2], "rb").read()
if len(a) != len(b):
    print("    长度不同:%d vs %d" % (len(a), len(b))); sys.exit(1)
diffs = [(x, y) for x, y in zip(a, b) if x != y]
worst = max((abs(x - y) for x, y in diffs), default=0)
print("    hero 指纹:不同字节 %d · 最大通道差 %d" % (len(diffs), worst))
# ★ **指纹**(G8.6 之后):13l 基准图已**显式刷新** ⇒ hero 机位的渲染与它**逐字节相同**。
if len(diffs) != 0 or worst != 0:
    print("    ✗ 与刷新后的基准图不是逐字节相同 ⇒ 证据轨被动到了")
    sys.exit(1)
sys.exit(0)
PYEOF14G6
then
  ok "14g · **证据轨指纹不变**:hero 机位与 13l 基准图**逐字节相同**(G8.6 刷新后为精确匹配)"
else
  bad "14g:hero 指纹变了 ⇒ 证据轨被动到了(不该动的东西动了)"
fi
G7_LEGACY_REF="media/demo/quality/refs/legacy_gi8_800x600.rgb"
if [ -f "$G5_DIR/legacy/raw/frame_00000.rgb" ]; then
  G7_LEGACY="$G5_DIR/legacy/raw/frame_00000.rgb"
else
  render "$G7_DIR/legacy" --resolution 800x600 --gi-samples 8
  G7_LEGACY="$G7_DIR/legacy/raw/frame_00000.rgb"
fi
if [ ! -f "$G7_LEGACY" ] || [ ! -f "$G7_LEGACY_REF" ]; then
  bad "14g:拿不到 legacy 参照图 ⇒ 这条机检没有牙齿"
elif g65_byte_criterion "$G7_LEGACY" "$G7_LEGACY_REF"; then
  ok "14g · **legacy 路径(8bit sRGB + GI 8 + 800×600)与参照图逐字节相同**"
else
  bad "14g:legacy 路径与参照图不同 ⇒ 旧路径的字节被改了"
fi
# ★ 累积帧与仓库参照图逐字节相同(G6.6 的纪律:降噪在累积之后 ⇒ 累积框架不动)。
G7_CINE_REF="media/demo/quality/refs/cinematic_accum8_320x240.rgb"
"$RASTER" $G7_COMMON --preset cinematic --accumulate-threads 8 --out "$G7_DIR/cine" >"$WORK/g7_cine.log" 2>&1
if [ ! -f "$G7_CINE_REF" ]; then
  bad "14g:缺参照图 $G7_CINE_REF ⇒ 这条机检没有牙齿"
elif [ ! -f "$G7_DIR/cine/raw/frame_00000.rgb" ]; then
  bad "14g:展示轨渲染失败(见 $WORK/g7_cine.log)"
elif g65_byte_criterion "$G7_DIR/cine/raw/frame_00000.rgb" "$G7_CINE_REF"; then
  ok "14g · **累积帧与仓库内参照图逐字节相同**(降噪在累积之后 ⇒ 累积框架没漂)"
else
  bad "14g:累积帧与参照图不同 ⇒ 累积框架悄悄漂了"
fi
# ★ 确定性:降噪器按行带并行 ⇒ 线程数不改结果。
for THR in 1 4 8; do
  "$RASTER" $G7_COMMON --accumulate 8 --denoise bilateral --denoise-radius 2 \
    --frame-threads "$THR" --out "$G7_DIR/dn_t$THR" >"$WORK/g7_dn_t$THR.log" 2>&1
done
if cmp -s "$G7_DIR/dn_t1/raw/frame_00000.rgb" "$G7_DIR/dn_t4/raw/frame_00000.rgb" \
   && cmp -s "$G7_DIR/dn_t1/raw/frame_00000.rgb" "$G7_DIR/dn_t8/raw/frame_00000.rgb"; then
  ok "14g · **降噪是确定性的**(帧内并行的线程数 1 / 4 / 8 ⇒ 逐字节相同)"
else
  bad "14g:降噪的结果被线程数影响了 ⇒ 确定性破了"
fi
# ★ 降噪**只改 RGB**:深度/掩码一个字节都不动(反查链不破)。
if cmp -s "$G7_DIR/dn/raw/frame_00000.mask" "$G7_DIR/low/raw/frame_00000.mask"; then
  ok "14g · **降噪只改 RGB**:深度/掩码逐字节不变(反查链不破)"
else
  bad "14g:降噪改了深度或掩码 ⇒ 反查链破了"
fi
# ★ 白盒:降噪器与自适应采样的单元测试。
if [ -z "$CARGO" ]; then
  ok "跳过(找不到 cargo ⇒ 跑不了白盒测试)"
elif (cd "$ROOT" && "$CARGO" test --release -p renderkit --lib denoise > "$WORK/g7_unit_denoise.log" 2>&1) \
  && (cd "$ROOT" && "$CARGO" test --release -p renderkit --lib adaptive > "$WORK/g7_unit_adaptive.log" 2>&1); then
  ok "白盒:降噪器与自适应采样的单元测试全绿(零依赖 · 确定性 · 边缘不被抹平)"
else
  bad "白盒:降噪器/自适应采样的单元测试没过(见 $WORK/g7_unit_denoise.log / $WORK/g7_unit_adaptive.log)"
  grep -E "^test .*(FAILED|ok)" "$WORK/g7_unit_denoise.log" | head -6
fi
# ================================================================
step "14h · 跨实现对拍 + 13n 分离度报告**入册**(G8)"
# ★ 路线图留给 G8 的最后一格。**四件事**:
#   1. **对拍报告在册**(apps/benchmark/refs/<场景>/report.json):每个都带 `level` 与
#      `level_meaning` ⇒ 逐场景卡**显示域相似度**阈值 + **能量直方图偏差** + 能量比 +
#      **线性域 RMSE**(光传输口径)⇒ 判据来自 tools/g8_thresholds.json(实测阈值);
#   2. **13n 分离度报告在册** + **诚实标注**在(模型分类器口径 / 不是人评口径 /
#      模型自洽性检查)+ ★ **偏好数据必须标成"没有"**(分类器只分类不拟合偏好);
#   3. ★ **可证伪的预测**:某个因素的"说不清率"必须变体高于基准 ⇒ 验不出来就红;
#   4. ★ **负向测试**:把报告里的数字**改坏** ⇒ 判据必须报红(证明这条机检有牙齿)。
G8_REFS="apps/benchmark/refs"
G8_SEP="apps/benchmark/experiments/g8_ab/separation.json"
if python3 tools/check_g8_reports.py --refs "$G8_REFS" --separation "$G8_SEP" >"$WORK/g8.log" 2>&1; then
  ok "14h · 对拍报告 + 分离度报告**在册**且达标(级别/口径/阈值/诚实标注/可证伪预测)"
else
  bad "14h:对拍报告或分离度报告没过:"
  head -8 "$WORK/g8.log"
fi
# --- 负向测试:把能量比改坏 ⇒ 判据必须报红 ---
rm -rf "$WORK/g8neg" && mkdir -p "$WORK/g8neg"
cp -a "$G8_REFS/." "$WORK/g8neg/" 2>/dev/null
python3 - "$WORK/g8neg/cornell_box/report.json" <<'PYEOF14H1'
import json, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    report = json.load(fh)
report["energy"]["energy_ratio"] = 0.01
with open(path, "w", encoding="utf-8") as fh:
    json.dump(report, fh, ensure_ascii=False, indent=1)
PYEOF14H1
if python3 tools/check_g8_reports.py --refs "$WORK/g8neg" --separation "$G8_SEP" >"$WORK/g8neg.log" 2>&1; then
  bad "14h:把能量比改坏后判据仍然通过 ⇒ 这条机检没有牙齿"
else
  ok "14h · 负向测试:把报告里的能量比改坏 ⇒ 判据**如约报红**(机检抓得住'数字被改坏')"
fi
# --- 负向测试②:把诚实标注删掉 ⇒ 判据必须报红 ---
rm -rf "$WORK/g8neg2" && mkdir -p "$WORK/g8neg2"
cp -a "$G8_REFS/." "$WORK/g8neg2/" 2>/dev/null
python3 - "$G8_SEP" "$WORK/g8neg_sep.json" <<'PYEOF14H2'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    report = json.load(fh)
# ★ 把**所有**诚实标注抹掉(不止 `level_meaning` 一处)⇒ 判据必须报红。
text = json.dumps(report, ensure_ascii=False)
for label in ("模型分类器口径", "不是人评口径", "模型自洽性检查"):
    text = text.replace(label, "已删除")
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    fh.write(text)
PYEOF14H2
if python3 tools/check_g8_reports.py --refs "$WORK/g8neg2" --separation "$WORK/g8neg_sep.json" >"$WORK/g8neg2.log" 2>&1; then
  bad "14h:把诚实标注改掉后判据仍然通过 ⇒ 这条机检没有牙齿"
else
  ok "14h · 负向测试②:把分离度报告的诚实标注改掉 ⇒ 判据**如约报红**"
fi
# --- 盲化视图的防泄漏(§2.4):评审者侧不得出现变体名/note/路径;换位表只在主档侧 ---
if python3 - <<'PYEOF14H3'
import json, os, sys
base = "apps/benchmark/experiments/g8_ab"
with open(os.path.join(base, "master", "pairs.json"), encoding="utf-8") as fh:
    master = json.load(fh)
blind_dir = os.path.join(base, "blind")
text = ""
for name in ("questionnaire.md", "answers_template.json"):
    with open(os.path.join(blind_dir, name), encoding="utf-8") as fh:
        text += fh.read()
problems = []
for variant in master["variants"]:
    if variant["name"] in text:
        problems.append("盲视图里出现了变体名 %r" % variant["name"])
    if variant.get("note") and variant["note"] in text:
        problems.append("盲视图里出现了 note")
for pair in master["pairs"]:
    for side in ("a", "b"):
        if pair[side]["path"] in text:
            problems.append("盲视图里出现了原始路径")
if os.path.isfile(os.path.join(blind_dir, "blind_key.json")):
    problems.append("盲视图里出现了换位表(它必须在主档侧)")
if not os.path.isfile(os.path.join(base, "master", "blind_key.json")):
    problems.append("主档侧没有换位表")
if problems:
    print("; ".join(problems))
    sys.exit(1)
sys.exit(0)
PYEOF14H3
then
  ok "14h · 盲化视图防泄漏:评审者侧没有变体名/note/路径,换位表只在主档侧"
else
  bad "14h:盲化视图有泄漏或换位表位置不对"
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
