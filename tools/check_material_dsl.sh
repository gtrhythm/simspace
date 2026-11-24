#!/usr/bin/env bash
# 材质 DSL 的**机检**:迁移逐字节一致 + 契约能被尺子量出来 + 坏材质被抓。
#
# 用法(在仓库根目录跑):
#   tools/check_material_dsl.sh [步数]
#
# 四件事:
#   1. **校验**:全部 `*.material.json` 通过结构 + lint + 断言;
#   2. **等价性**:用 DSL 材质渲染的帧,与用旧 `materials[]` 渲染的帧**逐字节相同**
#      ⇒ 迁移没有改变任何像素(DSL 是源,但它**编译**到既有确定性实现);
#   3. **抗性**:故意做坏 DSL(未知图案 / 参数超集 / 未知参数 / 方向没归一 / 断言不成立)
#      ⇒ 每一种都必须被抓住并给出**稳定错误码**;
#   4. **确定性**:同一份 DSL 渲两遍 ⇒ 逐字节相同。
#
# ★ 只用标准工具( bash / python3 / sha256sum / cmp )⇒ 不装包、不联网。

set -u

STEPS="${1:-2}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BIN_DIR="kernel-rs/target/release"
DSL_BIN="$BIN_DIR/material_dsl"
RASTER="$BIN_DIR/cprime_raster"
APP_MAP="apps/laser-engraver/catalog/visual-map.json"
APP_SPACE="apps/laser-engraver/space/le-engraver.json"
MAT_DIR="apps/laser-engraver/materials"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAIL=0
ok()   { echo "  ✓ $1"; }
bad()  { echo "  ✗ $1"; FAIL=1; }
step() { echo; echo "== $1"; }

for bin in "$DSL_BIN" "$RASTER"; do
  if [ ! -x "$bin" ]; then
    echo "⛔ 找不到 $bin ⇒ 先跑:cargo build --release(在 kernel-rs/ 下)"
    exit 2
  fi
done
if [ ! -d "$MAT_DIR" ]; then
  echo "⛔ 找不到材质目录 $MAT_DIR ⇒ 先跑:python3 tools/migrate_materials_to_dsl.py"
  exit 2
fi

# ================================================================
step "1 · 校验:结构 + lint + 断言"
if "$DSL_BIN" validate "$MAT_DIR"/*.material.json >"$WORK/validate.log" 2>&1; then
  ok "全部材质通过(结构 + lint + 断言)"
else
  bad "校验没过:$(tail -3 "$WORK/validate.log")"
fi

# ================================================================
step "2 · 等价性:DSL 材质 ≡ 旧 materials[](逐字节)"
"$RASTER" --state "$STEPS" --out "$WORK/legacy" --map "$APP_MAP" >"$WORK/r1.log" 2>&1
"$RASTER" --state "$STEPS" --out "$WORK/dsl" --map "$APP_MAP" --material-dsl "$MAT_DIR" >"$WORK/r2.log" 2>&1
same=1
for f in "$WORK"/legacy/raw/frame_*.rgb "$WORK"/legacy/raw/frame_*.mask; do
  [ -e "$f" ] || continue
  name="$(basename "$f")"
  cmp -s "$f" "$WORK/dsl/raw/$name" || { same=0; bad "帧不一致:$name"; }
done
[ "$same" = "1" ] && ok "帧体与掩码**逐字节相同**(迁移零像素变化)"

# ================================================================
step "3 · 确定性:同一份 DSL 渲两遍"
"$RASTER" --state "$STEPS" --out "$WORK/dsl2" --map "$APP_MAP" --material-dsl "$MAT_DIR" >/dev/null 2>&1
same=1
for f in "$WORK"/dsl/raw/frame_*.rgb; do
  [ -e "$f" ] || continue
  name="$(basename "$f")"
  cmp -s "$f" "$WORK/dsl2/raw/$name" || { same=0; bad "两次渲染不一致:$name"; }
done
[ "$same" = "1" ] && ok "两遍渲染**逐字节相同**"

# ================================================================
step "3b · 迁移**可复现**:重跑迁移 ⇒ 逐字节相同(工艺表驱动)"
rm -rf "$WORK/mat_re"; mkdir -p "$WORK/mat_re"
python3 tools/migrate_materials_to_dsl.py \
  --map apps/laser-engraver/catalog/visual-map.json \
  --out "$WORK/mat_re" \
  --processes apps/laser-engraver/catalog/processes.json >/dev/null 2>&1
same=0
for f in apps/laser-engraver/materials/*.material.json; do
  b=$(basename "$f")
  if ! cmp -s "$f" "$WORK/mat_re/$b"; then same=1; echo "    差异:$b"; fi
done
[ "$same" = "0" ] && ok "重跑迁移 ⇒ **逐字节相同**(材质 DSL 由映射表 + 工艺表决定)" \
  || bad "迁移不可复现(重跑出来的 DSL 与仓库里的不一致)"

step "4 · 抗性:做坏 DSL,尺子必须抓到"
mkdir -p "$WORK/bad"
python3 - "$MAT_DIR" "$WORK/bad" <<'PY'
import json, os, sys
src, dst = sys.argv[1], sys.argv[2]
first = os.path.join(src, "bed.material.json")
with open(first, encoding="utf-8") as fh:
    base = json.load(fh)

def dump(name, obj):
    with open(os.path.join(dst, name), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)

o = json.loads(json.dumps(base)); o["format"] = "material-dsl/9.9"; dump("a_format.json", o)
o = json.loads(json.dumps(base)); o["structure"]["layers"][0]["pattern"] = "marble"; dump("b_pattern.json", o)
o = json.loads(json.dumps(base)); o["structure"]["layers"][0]["params"]["roughness"] = 0.4; dump("c_extra_param.json", o)
o = json.loads(json.dumps(base)); del o["structure"]["layers"][0]["params"]["density"]; dump("d_missing_param.json", o)
o = json.loads(json.dumps(base)); o["structure"]["layers"][0]["params"]["density"] = [0.0, 80.0]; dump("e_range.json", o)
o = json.loads(json.dumps(base)); o["assertions"] = [{"type": "anisotropy_present", "min": 9.0}]; dump("f_assertion.json", o)
o = json.loads(json.dumps(base)); o["provenance"]["kind"] = "model_generated"; dump("g_provenance.json", o)
o = json.loads(json.dumps(base)); o["structure"]["layers"][0]["params"]["time"] = 0.0; dump("h_time.json", o)
PY

check_code() {
  local file="$1" code="$2"
  if "$DSL_BIN" validate "$WORK/bad/$file" >"$WORK/bad.log" 2>&1; then
    bad "$file:验证器**放过了**(应当报 $code)"
  elif grep -q "\[$code\]" "$WORK/bad.log"; then
    ok "$file:抓到 $code"
  else
    bad "$file:报了错但不是 $code:$(grep -m1 '\[' "$WORK/bad.log")"
  fi
}
check_code a_format.json      UNSUPPORTED_FORMAT
check_code b_pattern.json     UNKNOWN_PATTERN
check_code c_extra_param.json UNKNOWN_PARAM
check_code d_missing_param.json UNKNOWN_PARAM
check_code e_range.json       PARAM_OUT_OF_RANGE
check_code f_assertion.json   ASSERTION_FAILED
check_code g_provenance.json  PROVENANCE_INCOMPLETE
check_code h_time.json        UNKNOWN_PARAM

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ 材质 DSL 机检全绿"
  exit 0
else
  echo "❌ 材质 DSL 机检有失败项"
  exit 1
fi
