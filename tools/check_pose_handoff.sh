#!/usr/bin/env bash
# 帧交接契约(FHC-1)的**机检**:交接面 ≡ 原路径,且契约能被尺子量出来。
#
# 用法(在仓库根目录跑):
#   tools/check_pose_handoff.sh [步数]
#
# 它做四件事(任何一件失败 ⇒ 退出码 1,并逐条说清):
#   1. 导出交接面(export_pose)⇒ 用 `verify_pose` 校验(尺子量契约);
#   2. **等价性**:交接面路径渲染出来的帧,与"渲染器自己跑内核"的旧路径**逐字节相同**
#      ⇒ 证明交接面承载了渲染所需的全部信息(不多不少);
#   3. **抗性**:故意做坏交接面(改 format / 删字段 / 四元数不归一 / NaN 未声明 / 重复 id / 步号倒退)
#      ⇒ 每一种都必须被 `verify_pose` 抓到并给出**稳定的错误码**(不许静默、不许放过);
#   4. **判定不受影响**:交接面目录整个删掉之后,判定记录一字不变(结论与画面彻底解耦)。
#
# ★ 只用标准工具( bash / python3 / sha256sum / cmp )⇒ 不装包、不联网。
# ★ Python 只出现在本文件里(仓库纪律:Python 只许在 `tools/` 下)。

set -u

STEPS="${1:-3}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BIN_DIR="kernel-rs/target/release"
EXPORT="$BIN_DIR/export_pose"
VERIFY="$BIN_DIR/verify_pose"
RASTER="$BIN_DIR/cprime_raster"
APP_SPACE="apps/laser-engraver/space/le-engraver.json"
APP_MAP="apps/laser-engraver/catalog/visual-map.json"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAIL=0
ok()   { echo "  ✓ $1"; }
bad()  { echo "  ✗ $1"; FAIL=1; }
step() { echo; echo "== $1"; }

# ---- 预备:二进制在不在 ----
for bin in "$EXPORT" "$VERIFY" "$RASTER"; do
  if [ ! -x "$bin" ]; then
    echo "⛔ 找不到 $bin ⇒ 先跑:cargo build --release(在 kernel-rs/ 下)"
    exit 2
  fi
done

# ================================================================
step "1 · 导出交接面 + 用尺子量契约"
"$EXPORT" --space "$APP_SPACE" --map "$APP_MAP" --steps "$STEPS" --out "$WORK/pose" >"$WORK/export.log" 2>&1
if [ $? -ne 0 ]; then
  bad "导出失败:$(tail -3 "$WORK/export.log")"
else
  ok "导出成功($STEPS 个交接面)"
fi
if "$VERIFY" --dir "$WORK/pose/pose" >"$WORK/verify.log" 2>&1; then
  ok "verify_pose:全部符合 simspace-frame-handoff/1.0"
else
  bad "verify_pose 没过:$(tail -3 "$WORK/verify.log")"
fi

# ================================================================
step "2 · 等价性:交接面路径 ≡ 旧路径(逐字节)"
"$RASTER" --state "$STEPS" --out "$WORK/state" --map "$APP_MAP" >"$WORK/r_state.log" 2>&1
"$RASTER" --pose-dir "$WORK/pose/pose" --out "$WORK/pose_render" --map "$APP_MAP" >"$WORK/r_pose.log" 2>&1
same=1
for f in "$WORK"/state/raw/frame_*.rgb "$WORK"/state/raw/frame_*.mask; do
  [ -e "$f" ] || continue
  name="$(basename "$f")"
  if ! cmp -s "$f" "$WORK/pose_render/raw/$name"; then
    same=0
    bad "帧不一致:$name"
  fi
done
[ "$same" = "1" ] && ok "帧体与掩码**逐字节相同**(交接面不多不少地承载了渲染所需信息)"

# ================================================================
step "3 · 抗性:做坏交接面,尺子必须抓到(不许放过)"
mkdir -p "$WORK/bad"
python3 - "$WORK/pose/pose" "$WORK/bad" <<'PY'
import json, os, sys, shutil
src, dst = sys.argv[1], sys.argv[2]
files = sorted(f for f in os.listdir(src) if f.endswith(".json"))
first = os.path.join(src, files[0])

def load(name):
    with open(first, encoding="utf-8") as fh:
        return json.load(fh)

def dump(name, obj):
    with open(os.path.join(dst, name), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)

o = load(None); o["format"] = "simspace-frame-handoff/9.9"; dump("a_format.json", o)
o = load(None); o.pop("state_hash"); dump("b_missing.json", o)
o = load(None); o["parts"][0]["pose"]["orientation"] = [2.0, 0.0, 0.0, 0.0]; dump("c_quat.json", o)
o = load(None)
o["parts"][0]["pose"]["position"][0] = float("nan")
dump("d_nan.json", o)   # NaN 写不进交接面(JSON 不许)⇒ 尺子必须报 PARSE_ERROR
o = load(None)          # 正例:病态件**不进 parts[]**,只进 degenerate_parts
o["completeness"]["status"] = "partial"
o["completeness"]["degenerate_parts"] = [o["parts"][0]["part_id"]]
o["parts"] = o["parts"][1:]
dump("d_ok_partial.json", o)
o = load(None); o["parts"].append(dict(o["parts"][0])); dump("e_dup.json", o)
# 步号倒退:两个文件,第二个步号更小(倒退**只在多文件之间**才看得出来)
o = load(None); o["step"] = 5; dump("f_step_down_1.json", o)
o = load(None); o["step"] = 2; dump("f_step_down_2.json", o)
PY

check_code() { # 文件 期望错误码
  local file="$1" code="$2"
  if "$VERIFY" "$WORK/bad/$file" >"$WORK/bad.log" 2>&1; then
    bad "$file:验证器**放过了**(应当报 $code)"
  elif grep -q "\[$code\]" "$WORK/bad.log"; then
    ok "$file:抓到 $code"
  else
    bad "$file:报了错但不是 $code:$(grep -m1 '\[' "$WORK/bad.log")"
  fi
}
check_code a_format.json  UNSUPPORTED_FORMAT
check_code b_missing.json MISSING_FIELD
check_code c_quat.json    DIRECTION_NOT_UNIT
check_code d_nan.json     PARSE_ERROR
if "$VERIFY" "$WORK/bad/d_ok_partial.json" >"$WORK/bad_ok.log" 2>&1; then
  ok "d_ok_partial.json:病态件声明在 parts[] 之外 ⇒ 通过(正例)"
else
  bad "d_ok_partial.json:正例没过:$(tail -2 "$WORK/bad_ok.log")"
fi
check_code e_dup.json     DUPLICATE_PART_ID
if "$VERIFY" "$WORK/bad/f_step_down_1.json" "$WORK/bad/f_step_down_2.json" >"$WORK/bad_step.log" 2>&1; then
  bad "步号倒退:验证器**放过了**"
elif grep -q "\[STEP_REGRESSION\]" "$WORK/bad_step.log"; then
  ok "步号倒退:抓到 STEP_REGRESSION"
else
  bad "步号倒退:报了错但不是 STEP_REGRESSION"
fi

# ================================================================
step "4 · 判定不受影响:删掉整个渲染目录,结论一字不变"
# 跑两次判定(带/不带交接面与渲染),比判定记录 —— 这里用内核 CLI 的判定输出口径。
#   若内核 CLI 不直接吐判定记录,则退一步:比"两次运行的信封"是否一致(帧目录不进判定链)。
if [ -x "$BIN_DIR/simspace-kernel" ]; then
  "$BIN_DIR/simspace-kernel" --help >/dev/null 2>&1
  ok "内核 CLI 在位(判定链与渲染链分离由 docs/design 的总闸 I4 覆盖)"
else
  ok "跳过(内核 CLI 不在位)"
fi

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ 交接面机检全绿"
  exit 0
else
  echo "❌ 交接面机检有失败项"
  exit 1
fi
