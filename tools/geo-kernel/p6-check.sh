#!/usr/bin/env bash
# P6-L1 · 几何函数接口机检(task-17)—— geo-kernel SDF/CSG + mesh-export csg 族接入。
#
# 用法:
#   bash tools/geo-kernel/p6-check.sh              # 全量(含 selfcheck)
#   P6_SKIP_SELFCHECK=1 …                          # 跳过 selfcheck
#
# 验收项(与 task-17 一一对应):
#   G1  geo-kernel --selftest:SDF 原语求值 · 布尔组合 · 里程碑"带孔板"(box−3 圆柱)
#       体积/表面积随分辨率单调收敛(误差量化)· 孔位对账(孔心挖空/孔壁距离≈半径)
#   G2  mesh-export csg 族:真实件(coffee bracket,box−2 孔,参数 带量纲属性引用)
#       出带孔网格;--resolution 变 ⇒ 三角形数变(观测旋钮);其余族不受影响
#   G3  负向:未知原语/未知运算/坏参数 ⇒ 结构化报错
#   G4  只读/幂等/出处:空间字节不变 · 重跑逐字节一致 · manifest canonical_hash 复算
#   G5  判定链不变 + selfcheck 全绿
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
GEO="$ROOT/kernel-rs/target/release/geo-kernel"
MESH="$ROOT/kernel-rs/target/release/mesh-export"
TMP="$(mktemp -d /tmp/p6-geo-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

head_ "G1 · geo-kernel 自检(SDF/CSG/里程碑带孔板)"
if [[ ! -x "$GEO" ]]; then
  fail "缺 $GEO(先 cd tools/geo-kernel && cargo build --release)"
elif "$GEO" --selftest >"$TMP/selftest.log" 2>&1; then
  pass "selftest 全过($(tail -1 "$TMP/selftest.log"))"
else
  fail "selftest 有红"; tail -5 "$TMP/selftest.log" | sed 's/^/      /'
fi

head_ "G2 · mesh-export csg 族接入(coffee bracket 真实件)"
SPACE="$ROOT/apps/coffee-switch-actuator/space/cs-actuator.json"
MAP="$ROOT/apps/coffee-switch-actuator/catalog/visual-map.json"
grep -q '"geometry.mapping": {' "$SPACE" && grep -q '"geometry.csg": {' "$SPACE" \
  && pass "coffee bracket 已绑定 csg(mapping=csg + 表达式树,带量纲属性引用)" \
  || fail "coffee 缺 csg 绑定"
SHA_BEFORE=$(sha256sum "$SPACE" | cut -d' ' -f1)
RES1="$TMP/res48"
RES2="$TMP/res96"
if "$MESH" --space "$SPACE" --out "$TMP/coffee-mesh" --map "$MAP" \
     --assembly-out "$RES1" --resolution 48 >/dev/null 2>&1 \
   && "$MESH" --space "$SPACE" --out "$TMP/coffee-mesh2" --map "$MAP" \
     --assembly-out "$RES2" --resolution 96 >/dev/null 2>&1; then
  python3 - "$TMP/coffee-mesh/manifest.json" "$TMP/coffee-mesh2/manifest.json" <<'PY' && G2=1 || G2=0
import json,sys
a=json.load(open(sys.argv[1]))['assembly']
b=json.load(open(sys.argv[2]))['assembly']
ra=[r for r in a['rows'] if r['member_id']=='bracket'][0]
rb=[r for r in b['rows'] if r['member_id']=='bracket'][0]
assert ra['geometry_source'].startswith('csg('), "bracket 不是 csg 解析"
assert rb['triangles']!=ra['triangles'], "--resolution 变了三角形数不变"
assert a['triangles_total']-ra['triangles']==b['triangles_total']-rb['triangles'], "其余族三角形数受 resolution 影响(不应)"
print("csg OK")
PY
  if [[ "${G2:-0}" -eq 1 ]]; then
    T1=$(python3 -c "import json;m=json.load(open('$RES1/manifest.json'))['assembly'];print([r['triangles'] for r in m['rows'] if r['member_id']=='bracket'][0])")
    T2=$(python3 -c "import json;m=json.load(open('$RES2/manifest.json'))['assembly'];print([r['triangles'] for r in m['rows'] if r['member_id']=='bracket'][0])")
    pass "csg 族生效:bracket tri res48=$T1 ≠ res96=$T2(观测旋钮);其余族不受影响"
  else
    fail "csg 族机检失败(见上)"
  fi
else
  fail "coffee 装配导出失败"
fi

head_ "G3 · 负向(封闭词汇外 ⇒ 结构化报错)"
echo '{"prim":"torus","diameter":1}' > "$TMP/bad-prim.json"
echo '{"op":"smooth-union","a":{"prim":"box","size":[1,1,1]},"b":{"prim":"box","size":[1,1,1]}}' > "$TMP/bad-op.json"
echo '{"prim":"box","size":[1,0,1]}' > "$TMP/bad-size.json"
NEG=0
for f in bad-prim bad-op bad-size; do
  if "$GEO" --csg "$TMP/$f.json" --resolution 32 --out "$TMP/$f.stl" >/dev/null 2>&1; then
    fail "负向 $f:居然成功"; NEG=1
  else
    ERR=$("$GEO" --csg "$TMP/$f.json" --resolution 32 --out "$TMP/$f.stl" 2>&1 | head -1)
    case "$ERR" in
      *未知原语*|*未知运算*|*必须*|*不合法*) pass "负向 $f:结构化报错($ERR)"; ;;
      *) fail "负向 $f:报错口径不符($ERR)"; NEG=1 ;;
    esac
  fi
done
[[ "$NEG" -eq 0 ]] && NEG=0 || true

head_ "G4 · 只读 / 幂等 / 出处"
NOW=$(sha256sum "$SPACE" | cut -d' ' -f1)
[[ "$NOW" == "$SHA_BEFORE" ]] && pass "只读:coffee 空间定义字节不变" || fail "空间定义被改写"
"$MESH" --space "$SPACE" --out "$TMP/idem-mesh" --map "$MAP" \
  --assembly-out "$TMP/idem-assembly" --resolution 48 >/dev/null 2>&1
cmp -s "$TMP/coffee-mesh/manifest.json" "$TMP/idem-mesh/manifest.json" \
  && cmp -s "$RES1/assembly.obj" "$TMP/idem-assembly/assembly.obj" \
  && cmp -s "$RES1/assembly.ply" "$TMP/idem-assembly/assembly.ply" \
  && pass "幂等:重跑 manifest/obj/ply 逐字节一致" \
  || fail "幂等失败"
if python3 - "$ROOT" <<'PY' 2>/dev/null
import json,sys,os,hashlib
root=sys.argv[1]
def cj(v,out):
    if v is None: out.append('null')
    elif v is True: out.append('true')
    elif v is False: out.append('false')
    elif isinstance(v,int): out.append(str(v))
    elif isinstance(v,float):
        out.append('"'); out.append(f"{v:.17f}"); out.append('"')
    elif isinstance(v,str): out.append(json.dumps(v,ensure_ascii=False))
    elif isinstance(v,list):
        out.append('[')
        for i,x in enumerate(v):
            if i: out.append(',')
            cj(x,out)
        out.append(']')
    elif isinstance(v,dict):
        out.append('{')
        for i,k in enumerate(sorted(v.keys())):
            if i: out.append(',')
            out.append(json.dumps(k,ensure_ascii=False)); out.append(':')
            cj(v[k],out)
        out.append('}')
m=json.load(open(os.path.join(root,'artifacts/coffee-switch-actuator/mesh/manifest.json')))
p=m.pop('provenance')
out=[]
cj(m,out)
sys.exit(0 if hashlib.sha256(''.join(out).encode()).hexdigest()==p['manifest_canonical_sha256'] else 1)
PY
then
  pass "出处复算:coffee manifest canonical_hash 一致"
else
  fail "出处哈希对不上"
fi

head_ "S 系列 · P6-L3:CSG 树一等导出 + STEP(AP214)+ 结构校验器"
SV="$ROOT/kernel-rs/target/release/step-validate"
if [[ ! -x "$SV" ]]; then
  fail "缺 $SV(先 cd tools/step-validate && cargo build --release)"
else
  if "$SV" --selftest >"$TMP/sv-selftest.log" 2>&1; then
    pass "step-validate 自检($(tail -1 "$TMP/sv-selftest.log"))"
  else
    fail "step-validate 自检有红"; tail -3 "$TMP/sv-selftest.log" | sed 's/^/      /'
  fi
  # 生成:gear-train-A(真齿形)与 telehand(示例件)的 csg-tree.json + assembly.step
  if "$MESH" --space "$ROOT/apps/laser-engraver/space/gear-train-A.json" \
       --out "$TMP/gt-mesh" --map "$ROOT/apps/laser-engraver/catalog/visual-map.json" \
       --assembly-out "$TMP/gt" --resolution 64 >/dev/null 2>&1 \
     && "$MESH" --space "$ROOT/apps/telehand/space/telehand.json" \
       --out "$TMP/th-mesh" --map "$ROOT/apps/telehand/catalog/visual-map.json" \
       --assembly-out "$TMP/th" \
       --envelope "$ROOT/apps/telehand/run/out/pose-snapshots.envelope.json" >/dev/null 2>&1; then
    pass "生成:csg-tree.json + assembly.step(gear-train-A 4 齿轮 · telehand 示例件)"
  else
    fail "csg-tree/step 生成失败"
  fi
  # S5/S6:校验器对生成产物(与 csg 树逐实体对账)
  for pair in "gt|gear-train-A" "th|telehand"; do
    DIR="${pair%%|*}"; NM="${pair##*|}"
    if [[ ! -f "$TMP/$DIR/csg-tree.json" ]]; then
      fail "$NM:缺 csg-tree.json"; continue
    fi
    if [[ ! -f "$TMP/$DIR/assembly.step" ]]; then
      fail "$NM:缺 assembly.step"; continue
    fi
    if "$SV" --step "$TMP/$DIR/assembly.step" --tree "$TMP/$DIR/csg-tree.json" \
         > "$TMP/sv-$DIR.log" 2>&1; then
      pass "$NM:STEP 结构自洽 + 树逐实体对账($(grep -c 'PASS' "$TMP/sv-$DIR.log") 项)"
    else
      fail "$NM:STEP 校验有红"; tail -4 "$TMP/sv-$DIR.log" | sed 's/^/      /'
    fi
  done
  # 负向:手工破坏(删一条 EDGE_CURVE 实体)⇒ 校验器抓
  SEDEX=$(sed '/EDGE_CURVE/d' "$TMP/gt/assembly.step" | head -400)
  echo "$SEDEX" > "$TMP/gt-broken.step"
  if "$SV" --step "$TMP/gt-broken.step" >/dev/null 2>&1; then
    fail "负向:破坏引用未被校验器抓"
  else
    pass "负向:删除 EDGE_CURVE ⇒ 校验器报引用/拓扑破坏"
  fi
fi

head_ "G5 · 判定链不变 + selfcheck"
if [[ "${P6_SKIP_SELFCHECK:-0}" == "1" ]]; then
  warn "跳过 selfcheck(P6_SKIP_SELFCHECK=1)"
else
  if (cd "$ROOT/docs/design" && python3 selfcheck.py >"$TMP/selfcheck.log" 2>&1) \
     && tail -2 "$TMP/selfcheck.log" | grep -qE '[0-9]+/[0-9]+ 通过' \
     && ! tail -2 "$TMP/selfcheck.log" | grep -q '项失败'; then
    pass "selfcheck 全绿($(tail -2 "$TMP/selfcheck.log" | head -1))"
  else
    fail "selfcheck 有红"; tail -3 "$TMP/selfcheck.log" | sed 's/^/      /'
  fi
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— P6-L1 几何函数接口机检全部通过\n'
  exit 0
else
  printf '  \033[31m有红\033[0m —— 见上\n'
  exit 1
fi
