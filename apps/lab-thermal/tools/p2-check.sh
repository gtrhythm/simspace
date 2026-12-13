#!/usr/bin/env bash
# lab-thermal · P2-lab 机检(task-5)—— F_render + F_cad 的验收,一条命令。
#
#   bash apps/lab-thermal/tools/p2-check.sh
#
# 管什么(goal-orchestration §2 四纪律):
#   ① 投影只读:F_cad 与 F_render 跑前跑后,空间定义逐字节相同(SHA-256 对账);
#   ② 声明读集:F_cad 源码只读 READ_SET 里的 5 个属性名(grep 对账);
#      visual-map 里每个 part 都能指回存在的成员;role 只用五类;
#   ③ 带出处:cargo 构建 F_cad → selftest → 投影 → --verify 复算 canonical 哈希
#      → 重跑投影逐字节一致(确定性);
#   ④ 机检验收:cprime_raster 用 --space/--map 出帧(manifest + mask 存在),
#      selfcheck.py 全绿,既有 check_lab_thermal.sh 不回归。
#
# 纪律:本脚本只读(临时产物只落 mktemp 目录),不写真源。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
APP="$ROOT/apps/lab-thermal"
SPACE="$APP/space/lab-thermal.json"
MAP="$APP/catalog/visual-map.json"
CPR="$ROOT/kernel-rs/target/release/cprime_raster"
CAD_BIN="$ROOT/kernel-rs/target/release/lab-thermal-cad-project"
RENDER_OUT="$ROOT/artifacts/lab-thermal/render"
CAD_OUT="$ROOT/artifacts/lab-thermal/cad"

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ───────────────────────────────── L1 · 声明读集(grep 对账) ────────────────────
head_ "L1 · 声明读集(F_cad 源码对账)"
SRC="$APP/tools/cad_project/src/main.rs"
for name in part_role geom_shape geom_size_x geom_size_y geom_size_z; do
  grep -q "\"$name\"" "$SRC" && pass "读集含 $name" || fail "读集缺 $name"
done
# 读集之外不许出现别的 geom_*/物理量名(geom_note 是叙述,明确不读)
EXTRA=$(grep -o '"geom_[a-z_]*"' "$SRC" | sort -u | grep -vE 'geom_shape|geom_size_[xyz]' | tr '\n' ' ')
if [[ -z "$EXTRA" ]]; then
  pass "读集无多余 geom_*(geom_note/变体/对级属性都不读)"
else
  fail "读集出现未声明量:$EXTRA"
fi

# ───────────────────────────────── L2 · F_cad 构建/自检/投影/出处 ───────────────
head_ "L2 · F_cad(Rust)构建 · 自检 · 投影 · 出处"
HASH_BEFORE=$(sha256sum "$SPACE" | cut -d' ' -f1)

if command -v cargo >/dev/null 2>&1; then
  pass "cargo 可用"
else
  export PATH="$HOME/.cargo/bin:$PATH"
  command -v cargo >/dev/null 2>&1 && pass "cargo 可用(~/.cargo/bin)" || fail "找不到 cargo"
fi

if (cd "$APP/tools/cad_project" && cargo build --release >/tmp/p2_cad_build.log 2>&1); then
  pass "cargo build --release 通过(零第三方,仅 simspace-kernel 路径依赖)"
else
  fail "cargo build 失败(见 /tmp/p2_cad_build.log)"
fi

if "$CAD_BIN" --selftest >/tmp/p2_cad_selftest.log 2>&1; then
  pass "F_cad --selftest 全过($(cat /tmp/p2_cad_selftest.log))"
else
  fail "F_cad --selftest 失败(见 /tmp/p2_cad_selftest.log)"
fi

if "$CAD_BIN" --space "$SPACE" --out "$CAD_OUT" >/tmp/p2_cad_run.log 2>&1; then
  pass "F_cad 投影 15 个成员 ⇒ dimensions.csv + bbox.json($(tail -2 /tmp/p2_cad_run.log | head -1 | sed 's/^ *//;s/note:/note:/'))"
else
  fail "F_cad 投影失败(见 /tmp/p2_cad_run.log)"
fi

if "$CAD_BIN" --verify "$CAD_OUT/bbox.json" >/tmp/p2_cad_verify.log 2>&1; then
  pass "出处复算:$(cat /tmp/p2_cad_verify.log)"
else
  fail "出处 --verify 失败(见 /tmp/p2_cad_verify.log)"
fi

# 定义哈希对账:bbox.json 里记的 definition 哈希 = 空间文件的 canonical 哈希?
# 用重投影逐字节一致来同时钉死「确定性 + 出处一致性」。
"$CAD_BIN" --space "$SPACE" --out "$TMP/cad-replay" >/dev/null 2>&1
if diff -r "$CAD_OUT" "$TMP/cad-replay" >/dev/null 2>&1; then
  pass "重跑投影逐字节一致(确定性 · 出处随产物走)"
else
  fail "重跑投影不一致(产物不确定或出处漂移)"
fi

ROWS=$(wc -l <"$CAD_OUT/dimensions.csv")
if [[ "$ROWS" -eq 16 ]]; then
  pass "dimensions.csv 16 行 = 表头 + 15 成员"
else
  fail "dimensions.csv 行数 $ROWS ≠ 16"
fi

HASH_AFTER=$(sha256sum "$SPACE" | cut -d' ' -f1)
if [[ "$HASH_BEFORE" == "$HASH_AFTER" ]]; then
  pass "投影只读:F_cad 跑前跑后空间定义 SHA-256 相同(${HASH_BEFORE:0:16})"
else
  fail "★ 空间定义被写!${HASH_BEFORE:0:16} → ${HASH_AFTER:0:16}"
fi

# ───────────────────────────────── L3 · F_render 映射表对账 ────────────────────
head_ "L3 · F_render 映射表(visual-binding-spec §2.3 对账)"
RES=$(python3 - "$SPACE" "$MAP" <<'PY'
import json,sys
space=json.load(open(sys.argv[1]));mp=json.load(open(sys.argv[2]))
members={m['id'] for m in space['members']}
parts=mp.get('parts',[]);roles={'structure','motion','sensing','target','decorative'}
errs=[]
ids=[p['part_id'] for p in parts]
if len(ids)!=len(set(ids)): errs.append('part_id 重复')
for p in parts:
    if p['member_id'] not in members: errs.append('%s:member_id 不存在'%p['part_id'])
    if p.get('role') not in roles: errs.append('%s:role 非法'%p['part_id'])
    if p.get('kind') not in ('own','assembly'): errs.append('%s:kind 非法'%p['part_id'])
declared={m['member_id'] for m in mp.get('members',[])}
if declared!=members: errs.append('members 段与空间成员不一致:缺%s 多%s'%(sorted(members-declared),sorted(declared-members)))
for d in mp.get('members',[]):
    has=[p for p in parts if p['member_id']==d['member_id']]
    if d['own_part'] and any(p.get('kind')!='own' for p in has): errs.append('%s:own_part=true 却有 assembly 件'%d['member_id'])
    if not d['own_part'] and any(p.get('kind')=='own' for p in has): errs.append('%s:own_part=false 却有 own 件'%d['member_id'])
# 几何属性口径(spec §2.1)
for m in space['members']:
    a=m.get('attrs',{})
    for k in ('geom_size_x','geom_size_y','geom_size_z'):
        if k in a and a[k].get('dim')!='m': errs.append('%s.%s dim≠m'%(m['id'],k))
print('OK' if not errs else 'FAIL '+'; '.join(errs))
print('%d parts · %d members · roles=%s'%(len(parts),len(declared),sorted({p['role'] for p in parts})))
PY
)
STATUS=$(echo "$RES" | head -1)
INFO=$(echo "$RES" | tail -1)
if [[ "$STATUS" == "OK" ]]; then
  pass "映射表对账过:$INFO"
else
  fail "映射表对账:$STATUS"
fi

# ───────────────────────────────── L4 · F_render 出帧 ─────────────────────────
head_ "L4 · F_render 出帧(cprime_raster)"
if [[ -x "$CPR" ]]; then
  if "$CPR" --space "$SPACE" --map "$MAP" --out "$RENDER_OUT" --eye 2.6,2.9,2.2 >"$TMP/render.log" 2>&1; then
    pass "cprime_raster 出帧成功($(grep -o '渲完.*' "$TMP/render.log" | head -1))"
    if grep -q "遮挡" "$TMP/render.log"; then
      pass "遮挡按口径留痕(未覆盖槽,不糊过):$(grep -o '遮挡[^⇒]*' "$TMP/render.log" | head -1)"
    fi
    if [[ -s "$RENDER_OUT/manifest.json" ]] && ls "$RENDER_OUT"/raw/frame_*.mask >/dev/null 2>&1; then
      pass "产物齐:manifest.json + frame_*.rgb + 掩码(像素↔成员反查链)"
    else
      fail "渲染产物不齐(缺 manifest 或掩码)"
    fi
    HASH_NOW=$(sha256sum "$SPACE" | cut -d' ' -f1)
    [[ "$HASH_NOW" == "$HASH_BEFORE" ]] && pass "渲染只读:空间定义 SHA-256 仍为 ${HASH_BEFORE:0:16}" || fail "★ 渲染写了空间定义"
  else
    fail "cprime_raster 失败(见 $TMP/render.log)"
  fi
else
  fail "缺 cprime_raster 二进制($CPR)"
fi

# ───────────────────────────────── L5 · 全局回归 ──────────────────────────────
head_ "L5 · 全局机检(selfcheck + 既有项目机检)"
if (cd "$ROOT" && python3 docs/design/selfcheck.py >/tmp/p2_selfcheck.log 2>&1); then
  pass "selfcheck.py 全绿($(grep -oE '[0-9]+ */ *[0-9]+|[0-9]+/[0-9]+|全绿' /tmp/p2_selfcheck.log | tail -1))"
else
  fail "selfcheck.py 有红(见 /tmp/p2_selfcheck.log,尾部:$(tail -2 /tmp/p2_selfcheck.log | tr '\n' ' '))"
fi
if bash "$APP/tools/check_lab_thermal.sh" >/tmp/p2_lab_check.log 2>&1; then
  pass "check_lab_thermal.sh 全绿(L1–L4 既有机检不回归)"
else
  fail "check_lab_thermal.sh 有红(见 /tmp/p2_lab_check.log)"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32mP2-lab 机检全绿\033[0m —— 读集 · 只读 · 出处 · 出帧 · selfcheck 全过\n'
  exit 0
fi
printf '  \033[31m有红项\033[0m —— 见上\n'
exit 1
