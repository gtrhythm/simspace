#!/usr/bin/env bash
# P2-tele · 投影化机检(task-7)—— 把 task-7 的验收口径钉成会报红的检查。
#
# 用法:
#   bash apps/telehand/tools/p2-check.sh              # 全量(含内核实跑 check_telehand.sh)
#   P2_SKIP_TELEHAND=1 bash apps/telehand/tools/p2-check.sh   # 跳过项目级机检(它自己会重跑内核)
#
# 验收项(与 task-7 交付物一一对应):
#   F1  真源一致:build_space.py --check(空间/变体与 params.json 生成一致)
#   F2  F_render 出帧:cprime_raster --space telehand.json --map visual-map.json 出帧,
#       且重渲一帧逐字节相同(渲染确定性 ⇒ 投影可复现)
#   F3  visual_audit:判据全 PASS,唯一允许的例外是既有物理侧 ⑥(backlash 在 10 成员
#       重复声明 —— 已登记 goal-orchestration §5 ledger,不属于投影层,修因在物理真源侧)
#   F4  F_cad 投影:cad-project-telehand 全过(量纲 0 违例 · 对账 0 FAIL),
#       重跑逐字节一致(--check-only 不写),出处哈希可复算
#   F5  项目级机检不破:check_telehand.sh 全绿(空间补 camera 成员 + geom_* 后判定不变)
#
# 纪律:本脚本只写 /tmp 临时目录与 artifacts/telehand/render(重渲产物);不改真源。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
APP="$ROOT/apps/telehand"
RASTER="$ROOT/kernel-rs/target/release/cprime_raster"
AUDIT="$ROOT/kernel-rs/target/release/visual_audit"
CAD="$ROOT/kernel-rs/target/release/cad-project-telehand"
SPACE="$APP/space/telehand.json"
MAP="$APP/catalog/visual-map.json"
CHECKS="$APP/assembly-checks.json"
OUT="$ROOT/artifacts/telehand"
TMP="$(mktemp -d /tmp/p2-tele-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

head_ "F1 · 真源一致(build_space --check)"
if python3 "$APP/tools/build_space.py" --check >/dev/null 2>&1; then
  pass "空间/变体与 catalog/params.json 生成一致"
else
  fail "space/telehand.json 或 variants/ 与生成器不一致(跑 python3 tools/build_space.py 修因)"
fi
grep -q '"id": "camera"' "$SPACE" \
  && pass "空间有渲染向 camera 成员(SP-43;renderkit read_camera 要求)" \
  || fail "空间缺 camera 成员 ⇒ cprime_raster 不能出帧"
grep -q 'geom_size_x' "$SPACE" \
  && pass "成员几何属性 geom_* 在空间真源上(dim=m;visual-binding-spec §2.1)" \
  || fail "空间缺 geom_* 属性"

head_ "F2 · F_render 出帧(cprime_raster)"
if [[ ! -x "$RASTER" ]]; then
  fail "缺 $RASTER(先 cargo build --release -p renderkit)"
elif "$RASTER" --space "$SPACE" --map "$MAP" --out "$OUT/render" >"$TMP/render.log" 2>&1; then
  NFRAME=$(ls "$OUT"/render/raw/frame_*.rgb 2>/dev/null | wc -l)
  [[ "$NFRAME" -ge 1 ]] && pass "出帧 $NFRAME 帧(manifest + rgb + mask,76 装配件)" \
    || fail "渲染成功但没有帧产物"
  # 遮挡是信息缺失 ⇒ 必须留痕(SP-45/Q6):日志里要么声明无遮挡,要么列出不可观测件
  if grep -q '遮挡' "$TMP/render.log"; then
    warn "本帧有不可观测件(遮挡进未覆盖槽,诚实留痕):$(grep '遮挡' "$TMP/render.log" | head -1 | cut -c1-120)…"
  fi
  # 确定性:重渲到临时目录,逐字节比对
  "$RASTER" --space "$SPACE" --map "$MAP" --out "$TMP/render2" >/dev/null 2>&1
  if cmp -s "$OUT/render/manifest.json" "$TMP/render2/manifest.json" \
     && cmp -s "$OUT/render/raw/frame_00000.rgb" "$TMP/render2/raw/frame_00000.rgb" \
     && cmp -s "$OUT/render/raw/frame_00000.mask" "$TMP/render2/raw/frame_00000.mask"; then
    pass "渲染确定性:重渲逐字节相同(manifest + rgb + mask)"
  else
    fail "渲染不确定:重渲产物不一致(deterministic 模式应逐字节可复现)"
  fi
else
  fail "cprime_raster 出帧失败(见 $TMP/render.log 语义;日志已清)"
fi

head_ "F3 · visual_audit(投影层判据)"
if [[ ! -x "$AUDIT" ]]; then
  fail "缺 $AUDIT(先 cargo build --release -p simspace-kernel)"
else
  AUDIT_LOG="$TMP/audit.log"
  "$AUDIT" --space "$SPACE" --map "$MAP" --src "$ROOT/kernel-rs/src" >"$AUDIT_LOG" 2>&1
  # 判 FAIL 只认结果列(| **FAIL** |);行文里出现 FAIL 字样的 PASS 行不算
  OTHER_FAIL=$(grep '\*\*FAIL\*\*' "$AUDIT_LOG" | grep -vc '⑥' || true)
  SIX=$(grep '\*\*FAIL\*\*' "$AUDIT_LOG" | grep -c '⑥' || true)
  if grep -q '结论:全过' "$AUDIT_LOG"; then
    pass "visual_audit 全过"
  elif [[ "$OTHER_FAIL" -eq 0 && "$SIX" -ge 1 ]]; then
    warn "visual_audit 仅 ⑥ FAIL(既有物理侧:backlash 在 10 成员重复声明 · 已登记 ledger;投影层判据全 PASS)"
  else
    fail "visual_audit 有非 ⑥ 的 FAIL($OTHER_FAIL 条,见 audit 输出)"
  fi
fi

head_ "F4 · F_cad 投影(cad-project-telehand,Rust)"
if [[ ! -x "$CAD" ]]; then
  fail "缺 $CAD(先 cd apps/telehand/tools/cad_project && cargo build --release)"
elif "$CAD" --space "$SPACE" --map "$MAP" --checks "$CHECKS" --stl-dir "$APP/media/stl" --out "$OUT" >"$TMP/cad.log" 2>&1; then
  pass "cad-project-telehand PASS($(cat "$TMP/cad.log" | head -1 | sed 's/cad-project-telehand://'))"
  [[ -f "$OUT/cad-report.json" ]] && pass "报告落盘 artifacts/telehand/cad-report.json" || fail "缺 cad-report.json"
  [[ -f "$OUT/sizes.csv" ]] && pass "尺寸表落盘 artifacts/telehand/sizes.csv" || fail "缺 sizes.csv"
  # 出处可复算(provenance.py 已被 task-8 废弃 ⇒ 内联独立实现,口径逐字对齐 kernel-rs/src/canonical.rs:
  #   键码点升序 · 分隔符不带空格 · ensure_ascii=False · 浮点 = 带引号的 17 位定点字符串)
  if python3 - "$OUT/cad-report.json" <<'PY' 2>/dev/null
import json, sys, hashlib
def cj(v, out):
    if v is None: out.append('null')
    elif v is True: out.append('true')
    elif v is False: out.append('false')
    elif isinstance(v, int): out.append(str(v))
    elif isinstance(v, float):
        out.append('"'); out.append(f"{v:.17f}"); out.append('"')
    elif isinstance(v, str): out.append(json.dumps(v, ensure_ascii=False))
    elif isinstance(v, list):
        out.append('[')
        for i, x in enumerate(v):
            if i: out.append(',')
            cj(x, out)
        out.append(']')
    elif isinstance(v, dict):
        out.append('{')
        for i, k in enumerate(sorted(v.keys())):
            if i: out.append(',')
            out.append(json.dumps(k, ensure_ascii=False)); out.append(':')
            cj(v[k], out)
        out.append('}')
r = json.load(open(sys.argv[1]))
prov = r.pop('provenance')
out = []
cj(r, out)
sys.exit(0 if hashlib.sha256(''.join(out).encode()).hexdigest() == prov['report_canonical_sha256'] else 1)
PY
  then
    pass "出处可复算:report_canonical_sha256 == canonical_hash(报告体)"
  else
    fail "出处哈希对不上(报告体被改过或哈希口径漂移)"
  fi
  # 幂等:重跑逐字节一致
  cp "$OUT/cad-report.json" "$TMP/r1.json"
  "$CAD" --space "$SPACE" --map "$MAP" --checks "$CHECKS" --stl-dir "$APP/media/stl" --out "$OUT" >/dev/null 2>&1
  cmp -s "$TMP/r1.json" "$OUT/cad-report.json" \
    && pass "幂等:重跑报告逐字节一致" \
    || fail "重跑报告不一致(投影应可复现)"
  "$CAD" --space "$SPACE" --map "$MAP" --checks "$CHECKS" --stl-dir "$APP/media/stl" --check-only >/dev/null 2>&1 \
    && pass "--check-only 只算不写,通过" \
    || fail "--check-only 不通过"
else
  fail "cad-project-telehand 运行失败"
fi

head_ "F5 · 项目级机检不破(check_telehand.sh)"
if [[ "${P2_SKIP_TELEHAND:-0}" == "1" ]]; then
  warn "跳过(P2_SKIP_TELEHAND=1);独立跑:bash apps/telehand/tools/check_telehand.sh"
elif bash "$APP/tools/check_telehand.sh" >"$TMP/telehand.log" 2>&1; then
  pass "check_telehand.sh 全绿(空间补 camera 成员 + geom_* 后判定链不变)"
else
  fail "check_telehand.sh 有红(空间真源改动破坏了既有验收 ⇒ 修因,不降级判据)"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— P2-tele 投影化机检全部通过\n'
  exit 0
else
  printf '  \033[31m有红\033[0m —— 见上\n'
  exit 1
fi
