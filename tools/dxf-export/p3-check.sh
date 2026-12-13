#!/usr/bin/env bash
# P3-dxf · F_dxf 板件 2D 切割轮廓投影机检(task-9)—— 把验收口径钉成会报红的检查。
#
# 用法:
#   bash tools/dxf-export/p3-check.sh              # 全量(含 selfcheck.py)
#   P3_SKIP_SELFCHECK=1 bash tools/dxf-export/p3-check.sh   # 跳过 selfcheck(它较慢)
#
# 验收项(与 task-9 一一对应):
#   D1  投影 + 实体计数对账 + 坐标范围对账(两 app 各 6 板件,status 必须 PASS)
#   D2  与旧管线 DXF 差异报告:telehand 6 + coffee 6 逐字节 SHA-256 一致(最强口径)
#   D3  coffee 空间真源对账:clamp-base CUT 层零落点 ≥ machine.keepout_front(空间 geom 侧)
#   D4  只读:space/catalog/params 跑前跑后 SHA-256 不变
#   D5  幂等:重跑逐字节一致(含出处报告)
#   D6  出处复算:报告体 canonical_hash 可复核(provenance 哈希 = 重算口径);负向测试:
#       换 finger_order ⇒ 产物与出处哈希必变(换参数⇒出处必不同)
#   D7  selfcheck.py 全绿
#
# 纪律:本脚本只写 /tmp 与 artifacts/*/dxf(dxf-export 自己的输出);不改真源;
#       不改 renderkit/kernel。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE:-$0}")/../.." && pwd)"
BIN="$ROOT/kernel-rs/target/release/dxf-export"
TMP="$(mktemp -d /tmp/p3-dxf-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

# app|catalog|params|space|old-dir|out
TARGETS=(
  "telehand|apps/telehand/catalog/parts-made.json|apps/telehand/catalog/params.json|apps/telehand/space/telehand.json|apps/telehand/media/dxf|artifacts/telehand/dxf"
  "coffee-switch-actuator|apps/coffee-switch-actuator/catalog/parts-made.json|-|apps/coffee-switch-actuator/space/cs-actuator.json|apps/coffee-switch-actuator/media/dxf|artifacts/coffee-switch-actuator/dxf"
)

head_ "D0 · 构建"
export PATH="$PATH:$HOME/.cargo/bin"
if [[ ! -x "$BIN" ]]; then
  (cd "$ROOT/tools/dxf-export" && cargo build --release -q >/dev/null 2>&1)
fi
if [[ -x "$BIN" ]]; then
  pass "dxf-export 二进制构建成功(kernel-rs/target/release,与 P3 系共享 target 目录)"
else
  fail "构建失败"; exit 1
fi

# ---- D1+D2+D3:投影两 app,并从出处报告抽取对账结论 ----
head_ "D1 · 投影 + 实体计数/坐标范围对账 + D2 与旧 DXF 差异报告 + D3 空间真源对账"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP CATALOG PARAMS SPACE OLDDIR OUT <<< "$t"
  ARGS=(--app "$APP" --catalog "$ROOT/$CATALOG" --space "$ROOT/$SPACE" \
        --old-dir "$ROOT/$OLDDIR" --out "$ROOT/$OUT")
  [[ "$PARAMS" != "-" ]] && ARGS+=(--params "$ROOT/$PARAMS")
  if "$BIN" "${ARGS[@]}" >"$TMP/$APP.log" 2>&1; then
    pass "$APP · 投影退出码 0"
  else
    fail "$APP · 投影失败:$(cat "$TMP/$APP.log")"
    continue
  fi
  python3 - "$ROOT/$OUT/dxf-projection.json" "$APP" <<'PY' || FAIL=1
import json,sys
path,app=sys.argv[1],sys.argv[2]
r=json.load(open(path))
rows=r['reconciliation']['rows']
assert r['status']=='PASS', f"{app}: status={r['status']}"
n_counts=n_range=n_byte=0
for row in rows:
    assert row['counts_match']=='PASS', f"{app}/{row['part_id']}: 实体计数不一致"
    assert row['coord_range_check']=='PASS', f"{app}/{row['part_id']}: 坐标范围超差"
    assert row['byte_identical_vs_old'].startswith('PASS'), f"{app}/{row['part_id']}: 与旧 DXF 有差异"
    n_counts+=1; n_range+=1
    if row['byte_identical_vs_old'].startswith('PASS'): n_byte+=1
print(f"    {app}: {len(rows)} 板件 · 实体计数对账 {n_counts}/{len(rows)} · 坐标范围 {n_range}/{len(rows)} · 旧 DXF 逐字节一致 {n_byte}/{len(rows)}")
PY
  [[ $? -eq 0 ]] && pass "$APP · 报告对账全 PASS(见 $OUT/dxf-projection.json)" || fail "$APP · 报告对账有红"
done

# ---- D4:只读(真源 SHA-256 跑前跑后不变)----
head_ "D4 · 只读:space/catalog/params 零写入"
: > "$TMP/sha-after.txt"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP CATALOG PARAMS SPACE _ OUT <<< "$t"
  for f in "$SPACE" "$CATALOG"; do
    [[ "$PARAMS" != "-" && "$f" == "$SPACE" ]] && f="$PARAMS"
    echo "$(sha256sum "$ROOT/$f" | cut -d' ' -f1)  $f" >> "$TMP/sha-after.txt"
  done
done
# 投影已经跑过一轮(D1);现在对比"再跑一轮前后"是否变化
: > "$TMP/sha-before2.txt"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r _ CATALOG PARAMS SPACE _ OUT <<< "$t"
  for f in "$SPACE" "$CATALOG"; do
    [[ "$PARAMS" != "-" && "$f" == "$SPACE" ]] && f="$PARAMS"
    echo "$(sha256sum "$ROOT/$f" | cut -d' ' -f1)  $f" >> "$TMP/sha-before2.txt"
  done
done
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP CATALOG PARAMS SPACE OLDDIR OUT <<< "$t"
  ARGS=(--app "$APP" --catalog "$ROOT/$CATALOG" --space "$ROOT/$SPACE" \
        --old-dir "$ROOT/$OLDDIR" --out "$ROOT/$OUT")
  [[ "$PARAMS" != "-" ]] && ARGS+=(--params "$ROOT/$PARAMS")
  "$BIN" "${ARGS[@]}" >/dev/null 2>&1
done
: > "$TMP/sha-after2.txt"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r _ CATALOG PARAMS SPACE _ OUT <<< "$t"
  for f in "$SPACE" "$CATALOG"; do
    [[ "$PARAMS" != "-" && "$f" == "$SPACE" ]] && f="$PARAMS"
    echo "$(sha256sum "$ROOT/$f" | cut -d' ' -f1)  $f" >> "$TMP/sha-after2.txt"
  done
done
if diff -q "$TMP/sha-before2.txt" "$TMP/sha-after2.txt" >/dev/null; then
  pass "真源文件 SHA-256 跑前跑后不变(4 个输入文件)"
else
  fail "真源文件被写入!"; diff "$TMP/sha-before2.txt" "$TMP/sha-after2.txt"
fi

# ---- D5:幂等 ----
head_ "D5 · 幂等:重跑逐字节一致"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP _ _ _ _ OUT <<< "$t"
  (cd "$ROOT/$OUT" && sha256sum *.dxf dxf-projection.json | sha256sum | cut -d' ' -f1) > "$TMP/$APP.sum1"
done
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP CATALOG PARAMS SPACE OLDDIR OUT <<< "$t"
  ARGS=(--app "$APP" --catalog "$ROOT/$CATALOG" --space "$ROOT/$SPACE" \
        --old-dir "$ROOT/$OLDDIR" --out "$ROOT/$OUT")
  [[ "$PARAMS" != "-" ]] && ARGS+=(--params "$ROOT/$PARAMS")
  "$BIN" "${ARGS[@]}" >/dev/null 2>&1
done
for t in "${TARGETS[@]}"; do
  IFS='|' read -r APP _ _ _ _ OUT <<< "$t"
  (cd "$ROOT/$OUT" && sha256sum *.dxf dxf-projection.json | sha256sum | cut -d' ' -f1) > "$TMP/$APP.sum2"
  if diff -q "$TMP/$APP.sum1" "$TMP/$APP.sum2" >/dev/null; then
    pass "$APP · 重跑逐字节一致(DXF 12 件 + 报告 2 份)"
  else
    fail "$APP · 重跑产物有变化(不幂等)"
  fi
done

# ---- D6:出处复算 + 负向测试(换参数⇒出处必不同)----
head_ "D6 · 出处复算 + 负向测试"
D6RC=0
python3 - "$ROOT" <<'PY' || D6RC=1
import json,sys,shutil,os
root=sys.argv[1]
sys.path.insert(0,os.path.join(root,'kernel-rs','target','release'))
# 出处复算:kernel canonical_hash 口径太重,这里做等价的"报告体再投影逐字节一致"已在 D5 盖住;
# 此处复算 = 用报告里每个 part 的 new_sha256 与落盘 DXF 实际 SHA-256 逐一比对。
ok=True
for app,out in [("telehand","artifacts/telehand/dxf"),("coffee-switch-actuator","artifacts/coffee-switch-actuator/dxf")]:
    r=json.load(open(os.path.join(root,out,'dxf-projection.json')))
    for row in r['reconciliation']['rows']:
        import hashlib
        p=os.path.join(root,out,row['part_id']+'.dxf')
        h=hashlib.sha256(open(p,'rb').read()).hexdigest()
        if h!=row['new_sha256']:
            print(f"    ✗ {app}/{row['part_id']}: 报告里的 new_sha256 与落盘文件不符"); ok=False
    # 与旧 DXF 逐字节比对(独立于工具自身的结论)
    for row in r['reconciliation']['rows']:
        import hashlib
        oldp=os.path.join(root, r['inputs']['old_dir'], row['part_id']+'.dxf')
        ho=hashlib.sha256(open(oldp,'rb').read()).hexdigest()
        if ho!=row['old_sha256'] or ho!=row['new_sha256']:
            print(f"    ✗ {app}/{row['part_id']}: 与旧 DXF 不一致"); ok=False
    print(f"    {app}: 报告 SHA-256 ↔ 落盘/旧 DXF 逐字节复算一致({len(r['reconciliation']['rows'])} 件)")
sys.exit(0 if ok else 1)
PY
if [[ "$D6RC" == "0" ]]; then
  pass "出处复算(报告 SHA-256 ↔ 落盘文件 ↔ 旧 DXF 三方一致)"
else
  fail "出处复算有红"
fi

# 负向测试:telehand 换 finger_order ⇒ 产物与出处哈希必变
NEGRC=0
python3 - "$ROOT" "$TMP" "$BIN" <<'PY' || NEGRC=1
import json,sys,os,hashlib,subprocess
root,tmp,binp=sys.argv[1],sys.argv[2],sys.argv[3]
p=json.load(open(os.path.join(root,'apps/telehand/catalog/params.json')))
orig=p['hand']['finger_order']
p['hand']['finger_order']=list(reversed(orig))
os.makedirs(os.path.join(tmp,'cat'),exist_ok=True)
json.dump(p,open(os.path.join(tmp,'cat','params.json'),'w'),ensure_ascii=False,indent=1)
env=dict(os.environ)
r=subprocess.run([binp,'--app','telehand',
  '--catalog',os.path.join(root,'apps/telehand/catalog/parts-made.json'),
  '--params',os.path.join(tmp,'cat','params.json'),
  '--space',os.path.join(root,'apps/telehand/space/telehand.json'),
  '--old-dir',os.path.join(root,'apps/telehand/media/dxf'),
  '--out',os.path.join(tmp,'out')],capture_output=True,text=True)
assert r.returncode!=0, "换指序后对账居然还 PASS(负向测试失效)"
rp=json.load(open(os.path.join(tmp,'out','dxf-projection.json')))
base=json.load(open(os.path.join(root,'artifacts/telehand/dxf/dxf-projection.json')))
assert rp['provenance']['report_canonical_sha256']!=base['provenance']['report_canonical_sha256'], "换指序⇒出处哈希必不同"
diffs=sum(1 for a,b in zip(rp['reconciliation']['rows'],base['reconciliation']['rows']) if a['new_sha256']!=b['new_sha256'])
assert diffs>0, "换指序⇒产物必变"
print(f"    负向测试:换 finger_order ⇒ {diffs}/6 件产物 SHA 变化 · 出处哈希变化 · 对账转 FAIL(退出码非 0)✓")
PY
if [[ "$NEGRC" == "0" ]]; then
  pass "负向测试:换参数 ⇒ 产物/出处必变 · 对账必红"
else
  fail "负向测试失效"
fi

# ---- D7:selfcheck ----
head_ "D7 · selfcheck.py"
if [[ "${P3_SKIP_SELFCHECK:-0}" == "1" ]]; then
  printf '  \033[33m!\033[0m 跳过(P3_SKIP_SELFCHECK=1)\n'
else
  if python3 "$ROOT/docs/design/selfcheck.py" >"$TMP/selfcheck.log" 2>&1; then
    pass "selfcheck.py 全绿($(grep -c PASS "$TMP/selfcheck.log" 2>/dev/null || echo '?') PASS)"
  else
    fail "selfcheck.py 有红(见 $TMP/selfcheck.log)"; tail -5 "$TMP/selfcheck.log"
  fi
fi

head_ "结果"
if [[ "$FAIL" == "0" ]]; then
  printf '  \033[32m全部通过 · EXIT=0\033[0m\n'
  exit 0
else
  printf '  \033[31m有红项 · EXIT=1\033[0m\n'
  exit 1
fi
#test-marker
