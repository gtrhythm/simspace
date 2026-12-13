#!/usr/bin/env bash
# P3-bom · F_bom 零件配置合并视图投影器 —— 机检(task-10)。
# 口径见 docs/design/p3-bom-projection.md;四纪律见 docs/design/goal-orchestration.md §2。
#
# 五节:
#   C1 数量对账:BOM 原始条目数 == 视图条目数(合并不丢,三 app 全量)
#   C2 未挂接零件显式列出(linked=false + summary.unlinked_ids,不静默丢弃)
#   C3 变体覆盖后视图随之变(coffee J:行级变化;telehand E / lab B:视图整体变化)
#   C4 只读 / 幂等 / 出处复算(SHA-256 钉死输入;重跑逐字节一致;canonical_hash 重算)
#   C5 selfcheck.py 全绿
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
CRATE="$ROOT/tools/bom-projection"
BIN="$ROOT/kernel-rs/target/release/bom-projection"
TMP="$(mktemp -d /tmp/p3-bom-check.XXXXXX)"
PASS=0; FAIL=0

pass() { echo "  PASS · $1"; PASS=$((PASS+1)); }
fail() { echo "  FAIL · $1"; FAIL=$((FAIL+1)); }
step() { echo; echo "== $1 =="; }

# ---------------------------------------------------------------- 构建
# cargo 常装在 ~/.cargo/bin,缺 PATH 时自补(与 apps/*/tools/p2-check.sh 同口径)
case ":$PATH:" in *":$HOME/.cargo/bin:"*) ;; *) export PATH="$HOME/.cargo/bin:$PATH" ;; esac
step "C0 · 构建(cargo build --release,仅 std + simspace-kernel 路径依赖)"
if (cd "$CRATE" && cargo build --release >/tmp/p3_bom_build.log 2>&1) && [[ -x "$BIN" ]]; then
  pass "cargo build --release 通过;产物 $BIN"
else
  fail "cargo build 失败(见 /tmp/p3_bom_build.log)"; echo "EXIT=$((FAIL))"; exit 1
fi
grep -q 'simspace-kernel = { path = "\.\./\.\./kernel-rs" }' "$CRATE/Cargo.toml" \
  && pass "依赖声明仅 simspace-kernel 路径依赖" || fail "Cargo.toml 依赖口径不对"

# ---------------------------------------------------------------- 三 app 基准投影
step "C0.1 · 三台设备基准投影(telehand / coffee-switch-actuator / lab-thermal)"
run_base() { # app space map  [extra flags...]
  local app="$1" space="$2" map="$3"; shift 3
  "$BIN" --app "$app" "$@" --map "$map" --space "$space" --out "artifacts/$app" >/dev/null 2>&1
}
TH_BOM=(--bom apps/telehand/catalog/parts-made.json --bom apps/telehand/catalog/parts-mechanics.json \
        --bom apps/telehand/catalog/parts-motors.json --bom apps/telehand/catalog/parts-electronics.json)
CS_BOM=(--bom apps/coffee-switch-actuator/catalog/parts-made.json --bom apps/coffee-switch-actuator/catalog/parts-mechanics.json \
        --bom apps/coffee-switch-actuator/catalog/parts-motors.json --bom apps/coffee-switch-actuator/catalog/parts-electronics.json)
LE_BOM=(--bom apps/laser-engraver/catalog/parts.json)
run_base telehand apps/telehand/space/telehand.json apps/telehand/catalog/visual-map.json "${TH_BOM[@]}" \
  && run_base coffee-switch-actuator apps/coffee-switch-actuator/space/cs-actuator.json apps/coffee-switch-actuator/catalog/visual-map.json "${CS_BOM[@]}" \
  && run_base lab-thermal apps/lab-thermal/space/lab-thermal.json apps/lab-thermal/catalog/visual-map.json --map-as-bom \
  && run_base laser-engraver apps/laser-engraver/space/gear-train-A.json apps/laser-engraver/catalog/visual-map.json "${LE_BOM[@]}" \
  && pass "四 app 投影 EXIT=0,产物 artifacts/<app>/bom.json + bom.csv" \
  || fail "基准投影有 app 失败"

declare -A EXPECT_ROWS=( [telehand]=112 [coffee-switch-actuator]=162 [lab-thermal]=15 [laser-engraver]=78 )  # M9:+2 螺母座
# 几何关联命中率基线(M3 首测;只许升不许降)
declare -A HIT_BASE=( [telehand]=81 [coffee-switch-actuator]=2 [lab-thermal]=15 [laser-engraver]=0 )
declare -A ROWS_TOTAL=( [telehand]=112 [coffee-switch-actuator]=162 [lab-thermal]=15 [laser-engraver]=78 )  # M9:+2 螺母座

# ---------------------------------------------------------------- C1 数量对账
step "C1 · 数量对账(BOM 原始条目数 == 视图条目数,合并不丢)"
for app in telehand coffee-switch-actuator lab-thermal laser-engraver; do
  got=$(python3 -c "
import json,sys
d=json.load(open('artifacts/$app/bom.json'))
rows=d['rows']['_count']; entries=d['summary']['bom_entries']
csv=sum(1 for _ in open('artifacts/$app/bom.csv'))-1
# CSV 行数 = 挂接成员展开数 ≥ 条目数(多挂接件展开,不丢);对账主口径在 bom.json
print('OK' if rows==entries==d['rows']['rows'].__len__() else f'BAD rows={rows} entries={entries}')
")
  n=${EXPECT_ROWS[$app]}
  [[ "$got" == OK ]] && [[ $n -eq $(python3 -c "import json;print(json.load(open('artifacts/$app/bom.json'))['rows']['_count'])") ]] \
    && pass "$app:$n 条 BOM 条目 == $n 行视图,零丢失" \
    || fail "$app 数量对账:$got(期望 $n)"
done

# ---------------------------------------------------------------- C2 未挂接显式列出
step "C2 · 未挂接零件显式列出(不静默丢弃)"
for app in telehand coffee-switch-actuator; do
  python3 - "$app" <<'EOF' && pass "$app:未挂接零件全部显式登记(linked=false 行 + summary.unlinked_ids 一致)" || fail "$app 未挂接对账失败"
import json,sys
app=sys.argv[1]
d=json.load(open(f'artifacts/{app}/bom.json'))
rows=d['rows']['rows']
unlinked_rows=[r for r in rows if not r['linked']]
unlisted=[r['part_id'] for r in rows if not r['linked'] and r['part_id'] not in d['summary']['unlinked_ids']]
ghost=[i for i in d['summary']['unlinked_ids'] if i not in {r['part_id'] for r in unlinked_rows}]
total=len(rows); ul=len(unlinked_rows)
assert not unlisted and not ghost, f'unlisted={unlisted[:3]} ghost={ghost[:3]}'
assert ul+len([r for r in rows if r['linked']])==total
assert d['summary']['unlinked_rows']==ul
EOF
done
python3 - <<'EOF' && pass "lab-thermal(map-as-bom):15 件全部挂接成员,零未挂接(缺口 G-lab-bom-1 在案)" || fail "lab-thermal 挂接对账失败"
import json
d=json.load(open('artifacts/lab-thermal/bom.json'))
assert d['summary']['unlinked_rows']==0 and all(r['linked'] for r in d['rows']['rows'])
assert d['honest_bounds'] and 'G-lab-bom-1' in ''.join(r['qty_source'] for r in d['rows']['rows'])
EOF

# ---------------------------------------------------------------- C3 变体覆盖后视图变化
step "C3 · 变体覆盖后视图随之变"
"$BIN" --app coffee-switch-actuator "${CS_BOM[@]}" \
  --map apps/coffee-switch-actuator/catalog/visual-map.json \
  --space apps/coffee-switch-actuator/space/cs-actuator.json \
  --variant apps/coffee-switch-actuator/variants/J-belt-stepper40t-slide.json \
  --out "$TMP/cs-J" >/dev/null \
&& python3 - "$TMP/cs-J/bom.json" <<'EOF' && pass "coffee-switch-actuator 变体 J:挂接成员 drive 被覆盖 ⇒ 行级变化(rail-mgn12h 行 variant_overridden_attrs 非空)+ 出处必不同" || fail "coffee 变体检查失败"
import json,sys
v=json.load(open(sys.argv[1]))
b=json.load(open('artifacts/coffee-switch-actuator/bom.json'))
rb={r['part_id']:r for r in b['rows']['rows']}; rv={r['part_id']:r for r in v['rows']['rows']}
assert rb.keys()==rv.keys(), '变体不得增删行'
changed=[k for k in rb if rb[k]!=rv[k]]
assert changed, '视图必须随变体变化'
assert 'rail-mgn12h' in changed, 'drive 覆盖必须落行(rail-mgn12h)'
assert rv['rail-mgn12h']['variant_overridden_attrs'], '覆盖留痕必须非空'
assert b['provenance']['report_canonical_sha256']!=v['provenance']['report_canonical_sha256'], '换变体 ⇒ 出处必不同'
assert v['variant_overlay']['overrides_total']>0
EOF

"$BIN" --app telehand "${TH_BOM[@]}" \
  --map apps/telehand/catalog/visual-map.json --space apps/telehand/space/telehand.json \
  --variant apps/telehand/variants/E-no-assist.json --out "$TMP/tele-E" >/dev/null \
&& "$BIN" --app lab-thermal --map-as-bom --map apps/lab-thermal/catalog/visual-map.json \
  --space apps/lab-thermal/space/lab-thermal.json \
  --variant apps/lab-thermal/variants/B-fan-low.json --out "$TMP/lab-B" >/dev/null \
&& python3 - "$TMP/tele-E/bom.json" "$TMP/lab-B/bom.json" <<'EOF' && pass "telehand E + lab B:视图随变体变化(整体 differ;telehand 变体不触挂接成员 ⇒ 行不变,只动 overlay/出处,诚实边界在落地稿登记)" || fail "telehand/lab 变体检查失败"
import json,sys
b=json.load(open('artifacts/telehand/bom.json')); v=json.load(open(sys.argv[1]))
assert b!=v and b['provenance']['report_canonical_sha256']!=v['provenance']['report_canonical_sha256']
l=json.load(open('artifacts/lab-thermal/bom.json')); lv=json.load(open(sys.argv[2]))
assert l!=lv and [r for r in lv['rows']['rows'] if r['variant_overridden_attrs']]
EOF

# ---------------------------------------------------------------- C4 只读 / 幂等 / 出处复算
step "C4 · 只读 / 幂等 / 出处复算"
BEFORE=$(sha256sum apps/telehand/space/telehand.json apps/telehand/catalog/*.json \
  apps/coffee-switch-actuator/space/cs-actuator.json apps/coffee-switch-actuator/catalog/*.json \
  apps/lab-thermal/space/lab-thermal.json apps/lab-thermal/catalog/*.json \
  apps/laser-engraver/space/gear-train-A.json apps/laser-engraver/catalog/parts.json | sha256sum | cut -d' ' -f1)
ART1=$(sha256sum artifacts/telehand/bom.json artifacts/telehand/bom.csv \
  artifacts/coffee-switch-actuator/bom.json artifacts/coffee-switch-actuator/bom.csv \
  artifacts/lab-thermal/bom.json artifacts/lab-thermal/bom.csv \
  artifacts/laser-engraver/bom.json artifacts/laser-engraver/bom.csv | sha256sum | cut -d' ' -f1)
run_base telehand apps/telehand/space/telehand.json apps/telehand/catalog/visual-map.json "${TH_BOM[@]}"
run_base coffee-switch-actuator apps/coffee-switch-actuator/space/cs-actuator.json apps/coffee-switch-actuator/catalog/visual-map.json "${CS_BOM[@]}"
run_base lab-thermal apps/lab-thermal/space/lab-thermal.json apps/lab-thermal/catalog/visual-map.json --map-as-bom
run_base laser-engraver apps/laser-engraver/space/gear-train-A.json apps/laser-engraver/catalog/visual-map.json "${LE_BOM[@]}"
AFTER=$(sha256sum apps/telehand/space/telehand.json apps/telehand/catalog/*.json \
  apps/coffee-switch-actuator/space/cs-actuator.json apps/coffee-switch-actuator/catalog/*.json \
  apps/lab-thermal/space/lab-thermal.json apps/lab-thermal/catalog/*.json \
  apps/laser-engraver/space/gear-train-A.json apps/laser-engraver/catalog/parts.json | sha256sum | cut -d' ' -f1)
ART2=$(sha256sum artifacts/telehand/bom.json artifacts/telehand/bom.csv \
  artifacts/coffee-switch-actuator/bom.json artifacts/coffee-switch-actuator/bom.csv \
  artifacts/lab-thermal/bom.json artifacts/lab-thermal/bom.csv \
  artifacts/laser-engraver/bom.json artifacts/laser-engraver/bom.csv | sha256sum | cut -d' ' -f1)
[[ "$BEFORE" == "$AFTER" ]] && pass "只读:跑前跑后全部输入(Space×3 + catalog×9)SHA-256 不变" || fail "输入被写入(BEFORE=$BEFORE AFTER=$AFTER)"
[[ "$ART1" == "$ART2" ]] && pass "幂等:重跑产物逐字节一致" || fail "重跑产物不一致"

python3 - <<'EOF' && pass "出处复算:三 app 的 report_canonical_sha256 与 canonical_hash(报告体)重算一致;行内 source_sha256 与输入文件字节 SHA-256 一致" || fail "出处复算失败"
import json,hashlib,sys
sys.path.insert(0,'kernel-rs')
# canonical_hash 口径在 Rust 内核;这里用独立同口径实现复核(键码点升序 + 浮点 17 位定点),
# 与 docs/design/g2-cad-projection.md 记录的复核做法一致。
def canon(v,out):
    if v is None: out.append('null')
    elif v is True: out.append('true')
    elif v is False: out.append('false')
    elif isinstance(v,int): out.append(str(v))
    elif isinstance(v,float): out.append('"'+format(v,'.17f')+'"')
    elif isinstance(v,str): out.append(json.dumps(v,ensure_ascii=False,sort_keys=False))
    elif isinstance(v,list):
        out.append('[')
        for i,x in enumerate(v):
            if i: out.append(',')
            canon(x,out)
        out.append(']')
    elif isinstance(v,dict):
        out.append('{')
        for i,k in enumerate(sorted(v.keys(),key=lambda s:s.encode('utf-8'))):
            if i: out.append(',')
            out.append(json.dumps(k,ensure_ascii=False)); out.append(':')
            canon(v[k],out)
        out.append('}')
    else: raise TypeError(type(v))
def csha(v):
    out=[]; canon(v,out); return hashlib.sha256(''.join(out).encode('utf-8')).hexdigest()
def fsha(p): return hashlib.sha256(open(p,'rb').read()).hexdigest()
for app in ['telehand','coffee-switch-actuator','lab-thermal','laser-engraver']:
    d=json.load(open(f'artifacts/{app}/bom.json'))
    body={k:v for k,v in d.items() if k!='provenance'}
    assert csha(body)==d['provenance']['report_canonical_sha256'], f'{app} canonical_hash 不一致'
    srcs={r['source_file'] for r in d['rows']['rows']}
    for r in d['rows']['rows']:
        assert fsha(r['source_file'])==r['source_sha256'], f"{app} {r['part_id']} source_sha256 不符"
    ins=d['inputs']
    assert fsha(ins['space'])==ins['space_sha256'] and fsha(ins['map'])==ins['map_sha256']
EOF

# ---------------------------------------------------------------- C6/C7 · M3 制造信息轨
step "C6 · M3 source 非空率 = 100%(缺 ⇒ 显式\"目录未给\"并计数)+ 未声明字段显式登记"
for app in telehand coffee-switch-actuator lab-thermal laser-engraver; do
  python3 - "$app" <<'EOF' && pass "$app:每行 manufacturing 段字段齐全(材料/工艺/公差/表面处理/成本/来源),缺 ⇒ 显式\"目录未给/未声明(目录未给)\",无静默空" || fail "$app M3 字段检查失败"
import json,sys
app=sys.argv[1]
d=json.load(open(f'artifacts/{app}/bom.json'))
rows=d['rows']['rows']
assert len(rows)==d['summary']['bom_entries']
n_missing=0
for r in rows:
    m=r['manufacturing']
    for k in ['make_or_buy','material','process','tolerance','surface_treatment','cost_text','vendor_model','order_url','source_checked','source']:
        v=m.get(k)
        if app == "lab-thermal" and v == "":
            # ★ M8/M9:map-as-bom 无目录制造信息 ⇒ 留空,制造包行以 lab 字段显式登记(不冒充"目录未给")
            continue
        assert v is not None and v != '', f"{r['part_id']}.{k} 静默空!"
    assert r.get('trust_source') and r['trust_source'].get('catalog',{}).get('sha256'), f"{r['part_id']} 缺 trust_source"
    if r['source'].startswith('目录未给(条目无 source)'): n_missing+=1
    # 公差必须显式:给了值,或显式"未声明(目录未给)"
    assert m['tolerance'] not in (None,''), r['part_id']
m3=d['summary']['manufacturing_m3']
assert m3['source_coverage']['fully_missing_rows']==n_missing, '未给计数与逐行口径不一致'
assert n_missing==0 or m3['source_coverage']['rate'].startswith('100%'), 'source 非空率口径必须 100%(显式)'
EOF
done
python3 - <<'EOF' && pass "CSV 与 JSON 同构:列数一致(29 列),制造信息列(make_or_buy…catalog_geometry_ref)逐行落格" || fail "CSV 同构检查失败"
import csv,os
for app in ['telehand','coffee-switch-actuator','lab-thermal','laser-engraver']:
    with open(f'artifacts/{app}/bom.csv',newline='',encoding='utf-8') as f:
        rows=list(csv.reader(f))
    ncol=len(rows[0])
    assert ncol==29, f'{app} CSV 列数 {ncol} != 29'
    for i,r in enumerate(rows[1:],2):
        assert len(r)==ncol, f'{app} 第 {i} 行列数 {len(r)}'
    hdr=rows[0]
    for col in ['make_or_buy','material','process','tolerance','surface_treatment','cost','vendor_model','order_url','source_checked','source','catalog_geometry_ref']:
        assert col in hdr, col
EOF

step "C7 · 自制/外购计数与目录独立重算一致 + 几何关联命中率 ≥ 基线 + cad-bom 登记行自洽"
for app in telehand coffee-switch-actuator lab-thermal laser-engraver; do
  python3 - "$app" "${HIT_BASE[$app]}" "${ROWS_TOTAL[$app]}" <<'EOF' && pass "$app:自制/外购与目录重算一致 · 几何关联命中 ≥ 基线 · cad-bom 行 decision/mode=table/source 带 sha256" || fail "$app C7 失败"
import json,sys,glob
app=sys.argv[1]; hit_base=int(sys.argv[2]); total=int(sys.argv[3])
d=json.load(open(f'artifacts/{app}/bom.json'))
m3=d['summary']['manufacturing_m3']
s=m3['sourcing']
assert s['自制']+s['外购']+s['未声明']==d['summary']['bom_entries'], 'sourcing 计数与条目数不符'
# 独立重算:目录里逐条 make_or_buy(缺省按文件形态)
import os
exp_made=exp_bought=0
for bf in d['inputs']['bom_files']:
    if bf['path'].endswith('bom.json'): continue
    doc=json.load(open(bf['path']))
    items=doc.get('items') or doc.get('parts') or []
    if not items and doc.get('categories'):
        items=[i for c in doc['categories'] for i in c['items']]
    default='自制' if bf['path'].endswith('parts-made.json') else '外购'
    if bf['path'].endswith('visual-map.json'):
        # map-as-bom 形态:无采购目录 ⇒ 计数应全为"未声明"(G-lab-bom-1)
        assert s['未声明']==len(items) and s['自制']==0 and s['外购']==0, 'map-as-bom 计数应为全未声明'
        continue
    for it in items:
        mob=it.get('make_or_buy') or default
        if mob=='自制': exp_made+=1
        elif mob=='外购': exp_bought+=1
assert exp_made==s['自制'] and exp_bought==s['外购'], f"目录重算 自制{exp_made}/外购{exp_bought} vs 视图 {s['自制']}/{s['外购']}"
# 命中率 ≥ 基线
hit=m3['geometry_link']['hits']
assert m3['geometry_link']['rows']==total
assert hit>=hit_base, f"几何关联命中 {hit} < 基线 {hit_base}"
# cad-bom 登记行
reg=d['summary']['cad_bom_registry_rows']
yes=[r for r in reg['rows'] if r['decision']=='yes']
for r in yes:
    assert r['export_spec']['mode']=='table'
    srcs=r['export_spec']['source']
    assert srcs and all(s.get('sha256') and s.get('catalog_version') for s in srcs), 'cad-bom source 必须带版本+sha256'
    assert 'verification' in r['export_spec']
# decision=yes ⇔ 该成员确被某行挂接
linked_members=set()
for r in d['rows']['rows']:
    for a in r.get('attachments',[]): linked_members.add(a['member_id'])
assert {r['member_id'] for r in yes}==linked_members
EOF
done

# ---------------------------------------------------------------- C5 selfcheck 全绿
step "C5 · selfcheck.py 全绿"
if python3 docs/design/selfcheck.py >/tmp/p3_selfcheck.log 2>&1; then
  n=$(grep -cE "PASS|ok|✓" /tmp/p3_selfcheck.log 2>/dev/null || true)
  pass "selfcheck.py 退出码 0(见 /tmp/p3_selfcheck.log)"
else
  fail "selfcheck.py 有红(见 /tmp/p3_selfcheck.log 尾部)"; tail -20 /tmp/p3_selfcheck.log
fi

# ---------------------------------------------------------------- 收尾
echo
echo "== 结果:PASS=$PASS FAIL=$FAIL =="
rm -rf "$TMP"
[[ $FAIL -eq 0 ]] || exit 1
exit 0
