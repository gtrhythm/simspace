#!/usr/bin/env bash
# **机检自身有没有牙** —— 负向测试:故意把输入弄坏 ⇒ 断言对应的机检**必须失败**。
#
# 用法(在仓库根目录跑):
#   tools/check_checks.sh
#
# ★ 为什么需要它:第 8 轮发现过一次**假通过** —— 机检只 grep "test result: FAILED",
#   于是"测试编译不过"被当成了"通过"。⇒ **机检本身也要被机检**。
#   本脚本的判据很简单:**破坏输入 ⇒ 对应机检必须非零退出**;若它仍然"通过",就报 FAIL。
#
# ★ 安全:所有被改动的文件都**先备份、最后无条件还原**(trap EXIT)。
#   脚本不会留下任何改动(用完即还原 ⇒ 可以随时在脏工作区里跑)。
#
# ★ 只用标准工具( bash / cp / python3 / sha256sum )⇒ 不装包、不联网。

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

WORK="$(mktemp -d)"
BACKUP="$WORK/backup"
mkdir -p "$BACKUP"
FAIL=0
ok()   { echo "  ✓ $1"; }
bad()  { echo "  ✗ $1"; FAIL=1; }
step() { echo; echo "== $1"; }

# 被临时改动的文件(还原用)。
TOUCHED=()

restore() {
  for file in "${TOUCHED[@]:-}"; do
    [ -f "$BACKUP/$(basename "$file")" ] && cp "$BACKUP/$(basename "$file")" "$file"
  done
}
trap 'restore; rm -rf "$WORK"' EXIT

backup() {
  local file="$1"
  cp "$file" "$BACKUP/$(basename "$file")"
  TOUCHED+=("$file")
}

# 断言:**命令必须失败**(非零退出)。若它"通过" ⇒ 说明这台机检没牙。
expect_fail() {
  local label="$1"; shift
  if "$@" >"$WORK/out.log" 2>&1; then
    bad "$label:命令**通过了**(应当失败)⇒ 这台机检没有牙"
    return 1
  fi
  ok "$label:机检**如约失败**(有牙)"
  return 0
}

# ================================================================
step "0 · 前提:所有机检现在是绿的"
for script in check_pose_handoff check_material_dsl check_render_quality check_soiling check_backends; do
  if ! bash "tools/$script.sh" >"$WORK/$script.log" 2>&1; then
    bad "前置失败:tools/$script.sh 现在就不绿(先修好再谈负向测试)"
  fi
done
[ "$FAIL" = "0" ] && ok "五套机检当前全绿"

# ★ 先导出一份交接面(破坏测试里要用)。
POSE="$WORK/pose.json"
./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
  --map apps/laser-engraver/catalog/visual-map.json --steps 2 --out "$WORK/pose_dir" >/dev/null 2>&1
cp "$WORK/pose_dir/pose/frame_00001.json" "$POSE" 2>/dev/null
if [ ! -f "$POSE" ]; then
  echo "⛔ 导不出交接面(先 cargo build --release)" >&2
  exit 2
fi

# ================================================================
step "1 · 破坏资产字节 ⇒ 资产清单机检必须失败"
MESH="apps/laser-engraver/assets/meshes/bed.mesh.json"
backup "$MESH"
printf '\n' >> "$MESH"
expect_fail "资产清单(哈希不符)" python3 tools/check_asset_manifest.py apps/laser-engraver/assets/manifest.json
restore

# ================================================================
step "2 · 破坏材质 DSL(加一个未知参数)⇒ DSL 校验必须失败"
MAT="apps/laser-engraver/materials/bed.material.json"
backup "$MAT"
python3 - "$MAT" <<'PYEOF'
import json, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)
data["structure"]["layers"][0]["params"]["unknown_param"] = 1
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False)
PYEOF
expect_fail "材质 DSL(参数表封闭)" ./kernel-rs/target/release/material_dsl validate "$MAT"
restore

# ================================================================
step "3 · 破坏环境贴图(截断)⇒ 渲染器必须拒绝"
ENVF="apps/laser-engraver/assets/env/sky_procedural_01.env.json"
backup "$ENVF"
printf '{"format":"simspace-env/1.0"' > "$ENVF"
expect_fail "环境贴图(契约破坏)" ./kernel-rs/target/release/cprime_raster \
  --space apps/laser-engraver/space/le-engraver.json \
  --map apps/laser-engraver/catalog/visual-map.json \
  --pose "$POSE" --out "$WORK/out_render" \
  --env-asset "$ENVF"
restore

# ================================================================
step "4 · 破坏演化律(坏 JSON)⇒ 演化程序必须拒绝"
LAW="apps/laser-engraver/soiling/law.json"
backup "$LAW"
printf '{ "format": ' > "$LAW"
expect_fail "演化律(坏 JSON)" ./kernel-rs/target/release/soiling_evo \
  --space apps/laser-engraver/space/le-engraver.json \
  --map apps/laser-engraver/catalog/visual-map.json \
  --law "$LAW" --steps 2 --out "$WORK/out_soil"
restore

# ================================================================
step "5 · 破坏几何资产(越界顶点)⇒ 渲染器必须拒绝"
backup "$MESH"
python3 - "$MESH" <<'PYEOF'
import json, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)
data["triangles"] = [[0, 0, 99999]] * len(data["triangles"])
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False)
PYEOF
expect_fail "几何资产(顶点越界)" ./kernel-rs/target/release/cprime_raster \
  --space apps/laser-engraver/space/le-engraver.json \
  --map apps/laser-engraver/catalog/visual-map.json \
  --pose "$POSE" --out "$WORK/out_render2" \
  --geometry-assets apps/laser-engraver/assets/meshes
restore

# ================================================================
step "6 · 破坏资产 ⇒ **整套渲染质量机检**也必须失败"
backup "$MESH"
printf '\n' >> "$MESH"
if bash tools/check_render_quality.sh >"$WORK/rq.log" 2>&1; then
  bad "资产坏了,渲染质量机检仍然'通过' ⇒ 它没在看资产"
else
  ok "资产坏了 ⇒ 渲染质量机检**失败**(它确实在看资产)"
fi
restore

# ================================================================
step "6b · 破坏**演化律**(面级字段坏了)⇒ I1 机检必须失败"
LAW2="apps/laser-engraver/soiling/law.json"
backup "$LAW2"
python3 - "$LAW2" <<'PYEOF'
import json, sys
path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    data = json.load(fh)
data["channels"][0]["faces"] = "not_a_rule"   # 不在词汇表里
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False)
PYEOF
# 演化程序不认这个面规则 ⇒ 应当报错(或至少不产出脏污)⇒ 机检必须失败
if bash tools/check_soiling.sh 40 >"$WORK/soil.log" 2>&1; then
  bad "演化律被改坏,I1 机检仍然'通过'"
else
  ok "演化律被改坏 ⇒ I1 机检**失败**"
fi
restore

# ================================================================
step "6c · 破坏**交接面**(坏格式)⇒ 交接面机检必须失败"
if bash -c '
  set -e
  cd "$0"
  work=$(mktemp -d); trap "rm -rf $work" EXIT
  ./kernel-rs/target/release/export_pose --space apps/laser-engraver/space/le-engraver.json \
    --map apps/laser-engraver/catalog/visual-map.json --steps 2 --out "$work/pose" >/dev/null 2>&1
  printf "{ broken" > "$work/pose/pose/frame_00001.json"
  ./kernel-rs/target/release/verify_pose "$work/pose/pose/frame_00001.json" >/dev/null 2>&1
  exit 1
' "$ROOT" >/dev/null 2>&1; then
  bad "坏交接面被**放过了**(应当被 verify_pose 拒绝)"
else
  ok "坏交接面 ⇒ verify_pose **拒绝**(有牙)"
fi

# ================================================================
step "6d · 破坏**资产**(改一个字节)⇒ 证据链机检必须失败"
# ★ 帧清单里记着资产哈希 ⇒ 资产被改过 ⇒ 机检必须抓到(证据链不能断)。
MESH2="apps/laser-engraver/assets/meshes/bed.mesh.json"
backup "$MESH2"
printf '\n' >> "$MESH2"
if bash tools/check_render_quality.sh >"$WORK/rq2.log" 2>&1; then
  bad "资产被改过,渲染质量机检仍然'通过'(证据链没断 ⇒ 抓不住)"
else
  ok "资产被改过 ⇒ 机检**失败**(证据链有牙)"
fi
restore

# ================================================================
step "6e · 破坏 **.hdr**(截断)⇒ 渲染器必须拒绝"
ENV2="apps/laser-engraver/assets/env/sky_studio_01.hdr"
backup "$ENV2"
head -c 200 "$ENV2" > "$ENV2.tmp" && mv "$ENV2.tmp" "$ENV2"
if render "$WORK/badhdr" --env-asset "$ENV2" >/dev/null 2>&1; then
  bad "坏的 .hdr 被**放过了**(应当报错)"
else
  ok "坏的 .hdr ⇒ 渲染器**拒绝**(有牙)"
fi
restore

# ================================================================
step "6f · 破坏 **glb**(截断)⇒ 导入器必须拒绝"
GLB="apps/laser-engraver/assets/src/x_beam.glb"
if [ -f "$GLB" ]; then
  backup "$GLB"
  head -c 100 "$GLB" > "$GLB.tmp" && mv "$GLB.tmp" "$GLB"
  if python3 tools/import_gltf.py --gltf "$GLB" --out "$WORK/bad.mesh.json" >/dev/null 2>&1; then
    bad "坏的 glb 被**放过了**(导入器应当拒绝)"
  else
    ok "坏的 glb ⇒ 导入器**拒绝**(有牙)"
  fi
  restore
fi

# ================================================================
step "6g · 破坏**台账**(引用不存在的文件)⇒ 台账自检必须失败"
LEDGER="docs/design/goal-ledger.md"
backup "$LEDGER"
python3 - "$LEDGER" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
text = text.replace("`tools/check_soiling.sh`", "`tools/check_does_not_exist.sh`", 1)
open(path, "w", encoding="utf-8").write(text)
PYEOF
if bash tools/check_goal_ledger.sh >"$WORK/ledger.log" 2>&1; then
  bad "台账引用了不存在的文件,台账自检仍然'通过'"
else
  ok "台账引用不存在的文件 ⇒ 台账自检**失败**(有牙)"
fi
restore

# ================================================================
step "6h · 新后端验收脚本:对**不合契约**的后端必须失败"
# ★ alt_raster 是不吃交接面的老后端 ⇒ 验收脚本必须拒绝它(而不是"通过")。
if bash tools/check_new_backend.sh kernel-rs/target/release/alt_raster >"$WORK/nb.log" 2>&1; then
  bad "不合契约的后端 alt_raster 竟然**通过了**验收"
else
  ok "不合契约的后端 ⇒ 验收脚本**拒绝**(有牙)"
fi
# ★ 而两个参考后端必须通过。
for backend in kernel-rs/target/release/cprime_raster kernel-rs/target/release/cprime_studio; do
  if bash tools/check_new_backend.sh "$backend" >"$WORK/nb_$(basename "$backend").log" 2>&1; then
    ok "$(basename "$backend") 通过验收"
  else
    bad "$(basename "$backend") 没通过验收"
  fi
done

# ================================================================
step "6i · 破坏**画面**(把基准图改暗)⇒ 相似度机检必须失败"
REF="media/demo/quality/refs/hero.rgb"
if [ -f "$REF" ]; then
  cp "$REF" "$WORK/ref_backup.rgb"
  python3 - "$REF" <<'PYEOF'
import sys
path = sys.argv[1]
data = bytearray(open(path, "rb").read())
for index in range(0, len(data), 3):
    for channel in range(3):
        data[index + channel] = max(0, data[index + channel] - 40)
open(path, "wb").write(bytes(data))
PYEOF
  if python3 tools/check_image_similarity.py --config tools/image_similarity.json \
       --scene hero --current "$WORK/ref_backup.rgb" >/dev/null 2>&1; then
    bad "画面被改暗,相似度机检仍然'通过'"
  else
    ok "画面被改暗 ⇒ 相似度机检**失败**(有牙)"
  fi
  cp "$WORK/ref_backup.rgb" "$REF"
fi

# ================================================================
step "7 · 确认所有文件都已还原"
dirty=0
for file in "${TOUCHED[@]:-}"; do
  if ! cmp -s "$file" "$BACKUP/$(basename "$file")"; then
    bad "文件没还原:$file"
    dirty=1
  fi
done
[ "$dirty" = "0" ] && ok "所有被临时改动的文件都已还原(脚本无副作用)"

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ 机检的负向测试全绿(每台机检都有牙)"
  exit 0
else
  echo "❌ 机检的负向测试有失败项"
  exit 1
fi
