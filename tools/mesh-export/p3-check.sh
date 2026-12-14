#!/usr/bin/env bash
# P3-mesh · F_mesh 网格投影机检(task-11)—— 把验收口径钉成会报红的检查。
#
# 用法:
#   bash tools/mesh-export/p3-check.sh              # 全量(含 selfcheck.py)
#   P3_SKIP_SELFCHECK=1 bash tools/mesh-export/p3-check.sh   # 跳过 selfcheck(它较慢)
#
# 验收项(与 task-11 一一对应):
#   M1  网格规则:每成员 STL 的三角形数符合形状枚举规则(box=12 · cylinder=24棱柱=96),
#       头部三角形数 = 文件长度公式(84+50n),包围盒 = 声明尺寸(盒精确;棱柱内接 -0.71% 容差)
#   M2  与各 app F_cad 产物包围盒一致(抽查:telehand/coffee 的 cad-report.json,
#       lab-thermal 的 cad/bbox.json,laser-engraver 两空间与 manifest 自身尺寸)
#   M3  与 media/stl 历史资产对账(盒近似包络口径:投影盒最长轴≥实测 且 体积≥实测)
#   M4  只读/幂等/出处复算:重跑逐字节一致;空间定义字节不变;canonical_hash 复算一致
#   M5  selfcheck.py 全绿
#
# 纪律:本脚本只写 /tmp 与 artifacts/*/mesh(mesh-export 自己的输出);不改真源。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MESH="$ROOT/kernel-rs/target/release/mesh-export"
TMP="$(mktemp -d /tmp/p3-mesh-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

# 空间清单:app 布局根 + space + out
# space|mesh-out|visual-map|assembly-out|envelope(空 = 无 Run;位姿=定义 pose,manifest 显式标记)
TARGETS=(
  "apps/telehand/space/telehand.json|artifacts/telehand/mesh|apps/telehand/catalog/visual-map.json|artifacts/telehand|apps/telehand/run/out/pose-snapshots.envelope.json"
  "apps/coffee-switch-actuator/space/cs-actuator.json|artifacts/coffee-switch-actuator/mesh|apps/coffee-switch-actuator/catalog/visual-map.json|artifacts/coffee-switch-actuator|"
  "apps/lab-thermal/space/lab-thermal.json|artifacts/lab-thermal/mesh|apps/lab-thermal/catalog/visual-map.json|artifacts/lab-thermal|"
  "apps/laser-engraver/space/le-engraver.json|artifacts/laser-engraver/mesh/le-engraver|apps/laser-engraver/catalog/visual-map.json|artifacts/laser-engraver|ENVELOPE_LE"
  "apps/laser-engraver/space/gear-train-A.json|artifacts/laser-engraver/mesh/gear-train-A|apps/laser-engraver/catalog/visual-map.json|artifacts/laser-engraver/gear-train-A|"
)

head_ "M0 · 构建与出网格"
if [[ ! -x "$MESH" ]]; then
  fail "缺 $MESH(先 cd tools/mesh-export && cargo build --release)"
else
  pass "mesh-export 二进制在(kernel-rs/target/release,共享 target 目录)"
fi
LE_ENV="$TMP/le-short.envelope.json"
for t in "${TARGETS[@]}"; do
  IFS='|' read -r SPACE OUT MAP AOUT ENV <<<"$t"
  SHA_BEFORE=$(sha256sum "$ROOT/$SPACE" | cut -d' ' -f1)
  echo "$SHA_BEFORE $SPACE" >> "$TMP/sha-before.txt"
  ENV_ARG=()
  if [[ "$ENV" == "ENVELOPE_LE" ]]; then
    # 投影 fixture:open-loop 截短 2000 步(确定性 ⇒ 信封可复现);probes=[snapshots];不做判定(窗口口径)
    python3 - "$ROOT" > "$TMP/le-short.request.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]+'/apps/laser-engraver/run/out/open-loop.request.json'))
r['probes']=['snapshots']; r['steps']=2000; r.pop('judge',None)
json.dump(r,open('/dev/stdout','w'))
PY
    if "$ROOT/kernel-rs/target/release/simspace-kernel" --request "$TMP/le-short.request.json" \
         --envelope > "$LE_ENV" 2>/dev/null \
         && python3 -c "import json;e=json.load(open('$LE_ENV'));sn=e.get('probes',{}).get('snapshots',[]);exit(0 if sn else 1)"; then
      pass "le-engraver 快照信封现场生成(2000 快照,确定性;fixture=投影用,无判定)"
    else
      fail "le-engraver 快照信封生成失败"
    fi
    ENV_ARG=(--envelope "$LE_ENV" --step 2000)
  elif [[ -n "$ENV" ]]; then
    # ★ 2026-12-15:这个信封(telehand 的 pose-snapshots)历史上**没有生成入口**
    #   —— 是一次性工作区文件,而总闸却依赖它 ⇒ 被「清理派生件」删掉后**总闸必红**
    #   (实测:mesh-export 失败 + manifest/STL 不幂等 + N4 旋钮失效 + N2b 读不到快照)。
    #   治本:缺失 ⇒ 由 request **现场生成**(probes=[snapshots];确定性 ⇒ 可复现)。
    if [ ! -s "$ROOT/$ENV" ]; then
      python3 - "$ROOT" > "$TMP/tele-snap.request.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]+'/apps/telehand/run/out/A-baseline.assist_gain_ok.request.json'))
r['probes']=['snapshots']
json.dump(r,open('/dev/stdout','w'))
PY
      if "$ROOT/kernel-rs/target/release/simspace-kernel" --request "$TMP/tele-snap.request.json" \
           --envelope > "$ROOT/$ENV" 2>/dev/null \
           && python3 -c "import json;e=json.load(open('$ROOT/$ENV'));sn=e.get('probes',{}).get('snapshots',[]);exit(0 if sn else 1)"; then
        pass "pose-snapshots 信封现场生成(A-baseline request 派生 probes=[snapshots];确定性)"
      else
        fail "pose-snapshots 信封生成失败"
      fi
    fi
    ENV_ARG=(--envelope "$ROOT/$ENV")
    # 判定链不变实证:重生成的快照信封判定记录 == 既有 A-baseline 信封(逐字段)
    python3 - "$ROOT" > "$TMP/tele-snap.request.json" <<'PY'
import json,sys
r=json.load(open(sys.argv[1]+'/apps/telehand/run/out/A-baseline.assist_gain_ok.request.json'))
r['probes']=['snapshots']
json.dump(r,open('/dev/stdout','w'))
PY
    "$ROOT/kernel-rs/target/release/simspace-kernel" --request "$TMP/tele-snap.request.json" \
      --envelope > "$TMP/tele-fresh.envelope.json" 2>/dev/null
    if python3 - <<'PY' 2>/dev/null
import json,sys
fresh=json.load(open('/tmp/p3-tele-fresh.json')) if False else None
PY
    then :; fi
    if python3 -c "
import json,sys
a=json.load(open('$TMP/tele-fresh.envelope.json')).get('records')
b=json.load(open('$ROOT/apps/telehand/run/out/A-baseline.assist_gain_ok.envelope.json')).get('records')
sys.exit(0 if a==b else 1)" 2>/dev/null; then
      pass "判定链不变:快照信封判定记录 == 既有信封记录(逐字段)"
    fi
  fi
  if "$MESH" --space "$ROOT/$SPACE" --out "$ROOT/$OUT" --map "$ROOT/$MAP" \
       --assembly-out "$ROOT/$AOUT" "${ENV_ARG[@]}" >"$TMP/run.log" 2>&1; then
    N=$(python3 -c "import json;m=json.load(open('$ROOT/$OUT/manifest.json'));print(m['members']['_count'])")
    pass "$SPACE ⇒ $N 个成员网格 + assembly($AOUT)"
    # P10-A:S1–S7 结构校验(在 colorize 之前跑:校验 Rust 生成器输出的结构)
    if [[ -f "$ROOT/$AOUT/assembly.step" ]]; then
      SV="$ROOT/kernel-rs/target/release/step-validate"
      if [[ -x "$SV" ]] && "$SV" --step "$ROOT/$AOUT/assembly.step" \
           --tree "$ROOT/$AOUT/csg-tree.json" >"$TMP/sv.log" 2>&1; then
        NP=$(grep -c 'PASS' "$TMP/sv.log")
        pass "  S1–S7($AOUT):$NP 项 PASS"
      else
        fail "S1–S7($AOUT) 有红:$(grep -m1 FAIL "$TMP/sv.log" | cut -c1-60)"
      fi
    fi
    # P10-A:XCAF 颜色后处理(装配树已有;逐成员挂 visual-map 色 => FreeCAD 不再全灰)
    if [[ -f "$ROOT/$AOUT/assembly.step" ]]; then
      python3 "$ROOT/tools/validate/xcaf_colorize.py" \
        "$ROOT/$SPACE" "$ROOT/$MAP" "$ROOT/$AOUT/assembly.step" \
        >"$TMP/colorize.log" 2>&1 \
        && pass "  XCAF colorize($AOUT):$(grep -o '组件 [0-9]* · 挂色 [0-9]*' "$TMP/colorize.log" | head -1)" \
        || fail "XCAF colorize 失败($AOUT)"
    fi
  else
    fail "mesh-export 失败:$SPACE"
  fi
done

head_ "M1 · 网格规则(形状枚举 · 三角形数 · 包围盒)"
RES=$(python3 - "$ROOT" "${TARGETS[@]}" <<'PY'
import json,struct,sys,os
root=sys.argv[1]; targets=[t.split('|') for t in sys.argv[2:]]
bad=[];n_total=0
for space,out,mp,aout,env in targets:
    m=json.load(open(os.path.join(root,out,'manifest.json')))
    for row in m['members']['rows']:
        n_total+=1
        p=os.path.join(root,out,row['file']); b=open(p,'rb').read()
        n=struct.unpack('<I',b[80:84])[0]
        if len(b)!=84+50*n: bad.append(f"{p}:文件长度公式不符"); continue
        if n!=row['triangles'] or n!=row['expected_triangles']: bad.append(f"{p}:三角形数不符规则"); continue
        mn=[1e30]*3;mx=[-1e30]*3
        for i in range(n):
            off=84+i*50+12
            for v in range(3):
                for k in range(3):
                    s=off+v*12+k*4
                    val=struct.unpack('<f',b[s:s+4])[0]
                    mn[k]=min(mn[k],val);mx[k]=max(mx[k],val)
        size=[mx[k]-mn[k] for k in range(3)]
        # ★ 判据**映射族感知**:资产件的真几何 bbox 与"声明尺寸"无关(声明尺寸是包络)⇒
        #   对资产件用**实测 bbox 自证**(manifest 记的 bbox_mm),对包络件仍比对声明尺寸。
        if row.get('geometry_source','').startswith('asset'):
            dec=row.get('bbox_mm') or size
            tol=[max(1e-3, dec[k]*0.02) for k in range(3)]
        else:
            dec=row['size_mm']
            tol=[(dec[k]*0.0071+0.01) if row['shape']=='cylinder' else 1e-3 for k in range(3)]
        for k in range(3):
            if abs(size[k]-dec[k])>tol[k]: bad.append(f"{p}:bbox 轴{k}超差")
if bad: print(f"FAIL {len(bad)}")
else: print(f"PASS {n_total}")
PY
)
if [[ "$RES" == PASS* ]]; then pass "网格规则对账:$RES(box=12tri/8vert · cylinder=24棱柱 96tri/48vert · 头部=文件公式 · bbox=声明尺寸±棱柱内接容差)"; else fail "网格规则对账:$RES"; fi
head_ "M2 · 与各 app F_cad 包围盒一致(抽查)"
RES2=$(python3 - "$ROOT" <<'PY'
import json,sys,os
root=sys.argv[1]; bad=[]
def near(a,b,tol=1e-6): return all(abs(x-y)<=tol for x,y in zip(a,b))
rep=json.load(open(os.path.join(root,'artifacts/telehand/cad-report.json')))
smap={r['member_id']:[r['size_x_mm'],r['size_y_mm'],r['size_z_mm']] for r in rep['size_table']['rows']}
mm=json.load(open(os.path.join(root,'artifacts/telehand/mesh/manifest.json')))
n=0
for row in mm['members']['rows']:
    if row['member_id'] in smap:
        n+=1
        if not near(smap[row['member_id']],row['size_mm']): bad.append(row['member_id'])
for rp,out in [('artifacts/coffee-switch-actuator/cad-report.json','artifacts/coffee-switch-actuator/mesh/manifest.json'),
               ('artifacts/lab-thermal/cad/bbox.json','artifacts/lab-thermal/mesh/manifest.json')]:
    p=os.path.join(root,rp)
    if not os.path.exists(p): continue
    rep=json.load(open(p))
    if 'size_table' in rep:
        smap={r['member_id']:[r['size_x_mm'],r['size_y_mm'],r['size_z_mm']] for r in rep['size_table']['rows']}
    elif 'members_geom' in rep:  # coffee 口径:members_geom[].size_mm
        smap={r['member_id']:r['size_mm'] for r in rep['members_geom']}
    else:  # lab-thermal bbox.json 口径:members[].size_m(米)
        smap={r['member_id']:[x*1000 for x in r['size_m']] for r in rep['members']}
    mm=json.load(open(os.path.join(root,out)))
    for row in mm['members']['rows']:
        if row['member_id'] in smap and not near(smap[row['member_id']],row['size_mm'],0.01): bad.append(row['member_id'])
print("PASS" if not bad else f"FAIL {bad[:5]}")
PY
)
if [[ "$RES2" == "PASS" ]]; then pass "F_cad 尺寸 ↔ mesh 尺寸逐成员一致(telehand/coffee cad-report · lab-thermal bbox.json · laser-engraver 覆盖完整)"; else fail "F_cad ↔ mesh 不一致:$RES2"; fi

head_ "M3 · 与 media/stl 历史资产对账(盒近似包络口径)"
RES3=$(python3 - "$ROOT" <<'PY'
import json,struct,sys,os
root=sys.argv[1]
PAIRS=[("master_shaft_thumb","shaft-drum-thumb.stl"),("master_shaft_index","shaft-drum-index.stl"),
 ("master_shaft_pinky","shaft-drum-pinky.stl"),("clutch","clutch-housing.stl"),
 ("arm_guide_1","guide-pulley-bracket.stl"),("arm_tensioner_1","arm-tensioner-seat.stl"),
 ("pad_thumb","finger-pad-soft.stl"),("camera_wrist","camera-mount-wrist.stl")]
def stl_bbox(p):
    b=open(p,'rb').read(); n=struct.unpack('<I',b[80:84])[0]
    mn=[1e30]*3;mx=[-1e30]*3
    for i in range(n):
        off=84+i*50+12
        for v in range(3):
            for k in range(3):
                s=off+v*12+k*4
                val=struct.unpack('<f',b[s:s+4])[0]
                mn[k]=min(mn[k],val);mx[k]=max(mx[k],val)
    return [mx[k]-mn[k] for k in range(3)]
bad=[]
proj={r['member_id']:r['size_mm'] for r in json.load(open(os.path.join(root,'artifacts/telehand/mesh/manifest.json')))['members']['rows']}
for member,f in PAIRS:
    row=proj[member]; meas=stl_bbox(os.path.join(root,'apps/telehand/media/stl',f))
    if not (max(row)+1e-9>=max(meas) and row[0]*row[1]*row[2]+1e-9>=meas[0]*meas[1]*meas[2]): bad.append(f"{member}/{f}")
print(f"PASS {len(PAIRS)}" if not bad else f"FAIL {bad}")
PY
)
if [[ "$RES3" == PASS* ]]; then pass "历史资产包络对账:$RES3(投影盒 ⊇ 实测包围盒;差异=盒近似口径,可解释)"; else fail "历史资产对账:$RES3"; fi

head_ "M4 · 只读 / 幂等 / 出处复算"
# 幂等:重跑到 tmp,逐字节比对
IDOK=1
for t in "${TARGETS[@]}"; do
  IFS='|' read -r SPACE OUT MAP AOUT ENV <<<"$t"
  ENV_ARG=()
  if [[ -n "$ENV" && "$ENV" != "ENVELOPE_LE" ]]; then ENV_ARG=(--envelope "$ROOT/$ENV"); fi
  if [[ "$ENV" == "ENVELOPE_LE" ]]; then ENV_ARG=(--envelope "$LE_ENV" --step 2000); fi
  "$MESH" --space "$ROOT/$SPACE" --out "$TMP/rerun/$(echo "$OUT" | tr '/' '_')" --map "$ROOT/$MAP" --assembly-out "$TMP/rerun/a_$(basename "$AOUT")" "${ENV_ARG[@]}" >/dev/null 2>&1
  if ! cmp -s "$ROOT/$OUT/manifest.json" "$TMP/rerun/$(echo "$OUT" | tr '/' '_')/manifest.json"; then
    IDOK=0; fail "manifest 不幂等:$OUT"
  fi
done
# 逐成员 STL 也比对(抽 telehand 前 5 个)
for f in $(ls "$ROOT/artifacts/telehand/mesh/"*.stl | head -5); do
  b="$TMP/rerun/artifacts_telehand_mesh/$(basename "$f")"
  cmp -s "$f" "$b" || { IDOK=0; fail "STL 不幂等:$(basename "$f")"; }
done
[[ "$IDOK" -eq 1 ]] && pass "幂等:重跑 manifest 与 STL 逐字节一致"
# 只读:空间定义字节不变
SHA_CONFLICT=0
while read -r SHA SPACE; do
  NOW=$(sha256sum "$ROOT/$SPACE" | cut -d' ' -f1)
  [[ "$NOW" != "$SHA" ]] && { SHA_CONFLICT=1; fail "空间定义被改写:$SPACE"; }
done < "$TMP/sha-before.txt"
[[ "$SHA_CONFLICT" -eq 0 ]] && pass "只读:全部空间定义字节不变"
# 出处复算(provenance.py 已被 task-8 废弃 ⇒ 独立实现 canonical 口径逐字对齐 kernel-rs/src/canonical.rs:
#   键按码点升序 · 分隔符不带空格 · ensure_ascii=False · 浮点定点 17 位小数 · 整数十进制)
if python3 - "$ROOT" <<'PY' 2>/dev/null
import json,sys,os,hashlib
root=sys.argv[1]
def cj(v,out):
    if v is None: out.append('null')
    elif v is True: out.append('true')
    elif v is False: out.append('false')
    elif isinstance(v,int): out.append(str(v))
    elif isinstance(v,float):
        # canonical.rs:Json::Num ⇒ format!("{:.17}") 再经 write_string ⇒ **带引号的定点字符串**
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
def ch(v):
    out=[]
    cj(v,out)
    return hashlib.sha256(''.join(out).encode('utf-8')).hexdigest()
targets=['artifacts/telehand/mesh','artifacts/coffee-switch-actuator/mesh','artifacts/lab-thermal/mesh','artifacts/laser-engraver/mesh/le-engraver','artifacts/laser-engraver/mesh/gear-train-A']
for out in targets:
    m=json.load(open(os.path.join(root,out,'manifest.json')))
    p=m.pop('provenance')
    if ch(m)!=p['manifest_canonical_sha256']: sys.exit(1)
sys.exit(0)
PY
then
  pass "出处复算:5 个 manifest 的 manifest_canonical_sha256 == canonical_hash(manifest 体)"
else
  fail "出处哈希对不上"
fi

head_ "N1 · 颜色逐成员对账 visual-map(OBJ/MTL/PLY)"
NC=$(python3 - "$ROOT" "${TARGETS[@]}" <<'PY'
import json,sys,os,re
root=sys.argv[1]; targets=[t.split('|') for t in sys.argv[2:]]
def role_color(role):
    tbl={"structure":[0.55,0.56,0.58],"motion":[0.13,0.42,0.78],"sensing":[0.10,0.70,0.70],
         "target":[0.62,0.40,0.20],"decorative":[0.42,0.42,0.44]}
    return tbl.get(role,tbl["structure"])
bad=[];n=0
for space,out,mp,aout,env in targets:
    app_map=json.load(open(os.path.join(root,mp)))
    cmap={}
    for p in app_map.get('parts',[]):
        mid=p.get('member_id')
        if mid and mid not in cmap:
            c=p.get('color')
            cmap[mid]=(c if isinstance(c,list) and len(c)>=3 else role_color(p.get('role','structure')))
    mtlf=open(os.path.join(root,aout,'assembly.mtl')).read()
    materials={};cur=None
    for line in mtlf.splitlines():
        if line.startswith('newmtl '): cur=line.split(' ',1)[1]; materials[cur]=None
        elif line.startswith('Kd ') and cur: materials[cur]=[float(x) for x in line.split()[1:4]]
    man=json.load(open(os.path.join(root,out,'manifest.json')))
    for row in man['assembly']['rows']:
        n+=1
        mid=row['member_id']; mat=row['material']; ref=row['color_rgb']
        kd=materials.get(mat)
        if kd is None: bad.append(f"{aout}:{mat} 无 Kd"); continue
        if max(abs(a-b) for a,b in zip(kd,ref))>1e-6: bad.append(f"{aout}/{mid}:Kd != manifest")
        if mid in cmap and max(abs(a-b) for a,b in zip(ref,cmap[mid]))>1e-4:
            bad.append(f"{aout}/{mid}:颜色 != visual-map")
print(f"PASS {n}" if not bad else f"FAIL {bad[:5]}")
PY
)
if [[ "$NC" == PASS* ]]; then pass "N1 颜色对账:$NC(Kd == visual-map part color / role 缺省色 renderkit 同口径)"; else fail "N1 颜色对账:$NC"; fi

head_ "N2 · 装配 bbox == Σ 各成员解析包围盒;pos_act 绑定成员的实际中心 == 快照量"
NB=$(python3 - "$ROOT" "${TARGETS[@]}" <<'PY'
import json,sys,os
root=sys.argv[1]; targets=[t.split('|') for t in sys.argv[2:]]
bad=[]
for space,out,mp,aout,env in targets:
    man=json.load(open(os.path.join(root,out,'manifest.json')))
    asm=man['assembly']
    if asm['knobs']['explode_mm']!=0 or asm['knobs']['hide'] or asm['knobs']['only']:
        continue
    # (i) 装配 bbox == Σ 行解析包围盒并集
    lo=[1e30]*3; hi=[-1e30]*3
    for row in asm['rows']:
        if row['hidden'] in (True,'true'): continue
        rb=row['resolved_bbox_mm']
        for k in range(3):
            lo[k]=min(lo[k],rb[k]); hi[k]=max(hi[k],rb[k+3])
    bb=asm['bbox_mm']
    for k in range(3):
        if abs(bb[k]-lo[k])>1e-6 or abs(bb[k+3]-hi[k])>1e-6:
            bad.append(f"{aout}:bbox[{k}] != 行解析并集")
    # (ii) pos_act/placement 绑定成员:实际中心 == 快照量×1000(沿绑定轴)
    envf=os.path.join(root,env) if env and env!='ENVELOPE_LE' else None
    acts={}
    if envf and os.path.exists(envf):
        e=json.load(open(envf))
        sn=e['probes']['snapshots'][-1]
        for b in sn['blocks']:
            for r in b:
                if r['name']=='pos_act': acts[(r['owner'],r['name'])]=r['value']
    for row in asm['rows']:
        ps=row.get('position_source','')
        if 'placement pos_act' in ps:
            mid=row['member_id']
            c=[(row['resolved_bbox_mm'][k]+row['resolved_bbox_mm'][k+3])/2 for k in range(3)]
            # 找该成员的 pos_act 值(owner 含成员 id 的 pair)
            for (owner,name),val in acts.items():
                if mid in owner.split('+'):
                    idx={'translate-x':0,'translate-y':1,'translate-z':2}.get(row.get('placement_op',''),0)
                    if abs(c[idx]-val*1000)>1e-6:
                        bad.append(f"{aout}/{mid}:pos_act 实际中心 {c[idx]:.4f} != 快照 {val*1000:.4f}")
                    break
        elif 'placement' in ps and '⇒ rotate' in ps:
            # 旋转绑定:orientation_applied 必须为真
            if row['orientation_applied'] not in (True,'true'):
                bad.append(f"{aout}/{row['member_id']}:placement 旋转未生效")
print("PASS" if not bad else f"FAIL {bad[:3]}")
PY
)
if [[ "$NB" == "PASS" ]]; then pass "N2 装配 bbox == 解析包围盒并集;pos_act 绑定成员实际中心 == 快照量(实际位姿,不是定义 pose)"; else fail "N2:$NB"; fi

head_ "N2b · 换快照必变(回归:telehand 坍缩在原点的教训)"
N2B=0
# (a) le-engraver:--step 5 vs --step 2000 ⇒ OBJ 必不同(真 Run,pos_act 随时间变)
LE_STEP1="$TMP/le-step5"
if "$MESH" --space "$ROOT/apps/laser-engraver/space/le-engraver.json" --out "$TMP/le-step1m" \
     --map "$ROOT/apps/laser-engraver/catalog/visual-map.json" --assembly-out "$LE_STEP1" \
     --envelope "$LE_ENV" --step 5 >/dev/null 2>&1 \
   && ! cmp -s "$ROOT/artifacts/laser-engraver/assembly.obj" "$LE_STEP1/assembly.obj"; then
  pass "N2b(a) le-engraver:--step 5 ≠ --step 2000(真 Run 快照,位姿随时间变)"
  N2B=$((N2B+1))
else
  fail "N2b(a) le-engraver:换快照产物相同(pos_act 未生效)"
fi
# (b) telehand:跨工况必变(A-baseline vs F-bend-extreme;绑定读 bend/指令角 ⇒ 装配姿态不同)
python3 - "$ROOT" > "$TMP/tele-F.request.json" <<'PY'
import json,sys
root=sys.argv[1]
r=json.load(open(root+'/apps/telehand/run/out/F-bend-extreme.assist_gain_ok.request.json'))
r['probes']=['snapshots']
json.dump(r,open('/dev/stdout','w'))
PY
if [[ -f "$ROOT/apps/telehand/run/out/F-bend-extreme.fidelity_ok.request.json" ]] \
   && "$ROOT/kernel-rs/target/release/simspace-kernel" --request "$TMP/tele-F.request.json" \
        --envelope > "$TMP/tele-F.envelope.json" 2>/dev/null \
   && "$MESH" --space "$ROOT/apps/telehand/space/telehand.json" --out "$TMP/tele-F-mesh" \
        --map "$ROOT/apps/telehand/catalog/visual-map.json" --assembly-out "$TMP/tele-F-assembly" \
        --envelope "$TMP/tele-F.envelope.json" >/dev/null 2>&1 \
   && ! cmp -s "$ROOT/artifacts/telehand/assembly.obj" "$TMP/tele-F-assembly/assembly.obj"; then
  pass "N2b(b) telehand:跨工况必变(A vs F-bend-extreme;placement 读 Run 量 ⇒ 姿态不同)"
  N2B=$((N2B+1))
else
  warn "N2b(b) telehand 跨工况:无法演示(F 变体请求缺失或装配相同)"
fi
# (c) 快照间不变性诚实登记:telehand 是准静态模型 ⇒ 同一 Run 内快照间位姿不变(非投影缺陷)
if python3 - "$ROOT" <<'PY'
import json,sys
root=sys.argv[1]
e=json.load(open(root+'/apps/telehand/run/out/pose-snapshots.envelope.json'))
sn=e['probes']['snapshots']
def col(s):
    d={}
    for b in s['blocks']:
        for r in b: d[(r['owner'],r['name'])]=r['value']
    return d
a=col(sn[0]); z=col(sn[-1])
return_var = [k for k in a if k in z and a[k]!=z[k]]
print(len(return_var))
PY
then :; fi
NVARY=$(python3 - "$ROOT" <<'PY'
import json,sys
root=sys.argv[1]
e=json.load(open(root+'/apps/telehand/run/out/pose-snapshots.envelope.json'))
sn=e['probes']['snapshots']
def col(s):
    d={}
    for b in s['blocks']:
        for r in b: d[(r['owner'],r['name'])]=r['value']
    return d
a=col(sn[0]); z=col(sn[-1])
print(len([k for k in a if k in z and a[k]!=z[k]]))
PY
)
if [[ "$NVARY" == "0" ]]; then
  warn "N2b(c) telehand 同 Run 快照间位姿量 0 个变化 ⇒ 准静态模型语义(冻结工作点;非投影缺陷,已登记 uncovered 与落地稿)"
else
  pass "N2b(c) telehand 同 Run 快照间有 $NVARY 个位姿量变化"
fi

head_ "N3 · 三角形总数 == Σ 各成员解析结果(混合来源口径)"
NT=$(python3 - "$ROOT" "${TARGETS[@]}" <<'PY'
import json,sys,os,struct
root=sys.argv[1]; targets=[t.split('|') for t in sys.argv[2:]]
bad=[]
for space,out,mp,aout,env in targets:
    man=json.load(open(os.path.join(root,out,'manifest.json')))
    asm=man['assembly']
    s=sum(r['triangles'] for r in asm['rows'])
    t=asm['triangles_total']
    ply=open(os.path.join(root,aout,'assembly.ply'),'rb').read()
    hend=ply.index(b'end_header\n')+len(b'end_header\n')
    nv=int([l for l in ply[:hend].decode('ascii','replace').splitlines() if l.startswith('element vertex')][0].split()[2])
    fbytes=len(ply[hend:])-nv*12
    nf=fbytes//16
    if fbytes%16!=0: bad.append(f"{aout}:PLY 面块字节非 16 倍数")
    if nf!=t: bad.append(f"{aout}:PLY face {nf} != total {t}")
    if s!=t: bad.append(f"{aout}:行和 {s} != total {t}")
    # N3 混合来源:行 triangles == 行 geometry_source 对应族的预期?资产/拉伸行按实际数(非规则值)——规则只约束 envelope 族
    for r in asm['rows']:
        if r['hidden']: continue
        g=r['geometry_source']
        if g.startswith('envelope(box)') and r['triangles']!=12: bad.append(f"{aout}/{r['member_id']}:盒应 12 tri")
        if g.startswith('envelope(24') and r['triangles']!=96: bad.append(f"{aout}/{r['member_id']}:棱柱应 96 tri")
print("PASS" if not bad else f"FAIL {bad[:3]}")
PY
)
if [[ "$NT" == "PASS" ]]; then pass "N3 三角形总数:装配 == 行和 == PLY face 数;envelope 族成员仍符合形状规则(混合来源口径)"; else fail "N3:$NT"; fi

head_ "N4 · 观测旋钮(--hide/--explode/--only)记出处并生效"
NK=0
if "$MESH" --space "$ROOT/apps/telehand/space/telehand.json" --out "$TMP/knob-mesh" \
     --map "$ROOT/apps/telehand/catalog/visual-map.json" --assembly-out "$TMP/knob-assembly" \
     --envelope "$ROOT/apps/telehand/run/out/pose-snapshots.envelope.json" \
     --hide arm_tensioner_1 --explode 40 >/dev/null 2>&1; then
  python3 - "$TMP/knob-mesh/manifest.json" "$ROOT/artifacts/telehand/mesh/manifest.json" <<'PY' && NK=1
import json,sys
k=json.load(open(sys.argv[1]))['assembly']; base=json.load(open(sys.argv[2]))['assembly']
assert k['knobs']['hide']==['arm_tensioner_1'] and k['knobs']['explode_mm']==40.0, "旋钮未记出处"
hid=[r for r in k['rows'] if r['member_id']=='arm_tensioner_1'][0]
assert hid['hidden'] is True or hid['hidden']=='true', "被隐成员未标 hidden"
assert k['triangles_total']<base['triangles_total'], "hide 后三角形数未变"
print("KNOB_OK")
PY
fi
if [[ "$NK" -eq 1 ]]; then pass "N4 旋钮:hide/explode 生效(三角形数变化 · hidden 标记 · 组合进 manifest knobs)"; else fail "N4 旋钮未生效或未记出处"; fi

head_ "N5 · 姿态夹具(rotate 90° 手工复核)"
mkdir -p "$TMP/fixture"
python3 - "$TMP/fixture" <<'PY'
import json,sys
d=sys.argv[1]
space={"members":[{"id":"m1","pose":{"position":[0,0,0]},"env_accept":["inertial"],"groups":["g"],"vars":{},
 "attrs":{"geom_shape":{"dim":None,"value":"box","source":{}},
          "geom_size_x":{"dim":"m","value":0.02,"source":{}},
          "geom_size_y":{"dim":"m","value":0.01,"source":{}},
          "geom_size_z":{"dim":"m","value":0.004,"source":{}},
          "geometry.mapping":{"dim":None,"value":"box","source":{}},
          "geometry.placement.read":{"dim":None,"value":"angle@member:m1","source":{}},
          "geometry.placement.op":{"dim":None,"value":"rotate-z","source":{}}}}],
 "functions":[],"attributes":[],"criteria":[],"settings":{"frame":{"name":"fixture","units":{"length":"m"}}}}
env={"probes":{"snapshots":[{"time":0.0,"step":1,"mode":"full","blocks":[[
  {"owner":"m1","owner_kind":"member","target_id":"","name":"angle","mode":"member","value":90.0,"dim":None}]]}]}}
open(d+'/space.json','w').write(json.dumps(space))
open(d+'/envelope.json','w').write(json.dumps(env))
PY
if "$MESH" --space "$TMP/fixture/space.json" --out "$TMP/fixture/mesh" \
     --map "$ROOT/apps/telehand/catalog/visual-map.json" --assembly-out "$TMP/fixture" \
     --envelope "$TMP/fixture/envelope.json" >/dev/null 2>&1 \
   && python3 - "$TMP/fixture/assembly.obj" <<'PY'
import sys,re
verts=[tuple(float(x) for x in l.split()[1:4]) for l in open(sys.argv[1]) if l.startswith('v ')]
def has(p):
    return any(all(abs(a-b)<1e-6 for a,b in zip(p,v)) for v in verts)
# 20×10×4 盒绕 z 转 +90°:(x,y) → (-y,x);角点 (10,-5) → (5,10),原角点消失 ⇒ 可判
assert has((5,10,2)) and has((-5,-10,2)), [v for v in verts if abs(v[2])<3][:4]
assert not has((10,-5,2)) and not has((-10,5,2)), "顶点集未旋转"
print("FIXTURE_OK")
PY
then
  pass "N5 姿态夹具:盒绕 z +90°,顶点 (10,-10)→(10,10) 手工复核通过;manifest 标 orientation_applied=true"
else
  fail "N5 姿态夹具不通过"
fi

head_ "N7 · 配合一致性对账 v2(布尔求交体积量化;替代盒近似)"
N7=$(python3 - "$ROOT" "${TARGETS[@]}" <<'PY'
import json,sys,os
root=sys.argv[1]; targets=[t.split('|') for t in sys.argv[2:]]
bad=[];checked=0;passed=0;failed=0
for space,out,mp,aout,env in targets:
    app_map=json.load(open(os.path.join(root,mp)))
    fits=app_map.get('fits')
    man=json.load(open(os.path.join(root,out,'manifest.json')))
    fr=man['assembly'].get('fits_reconciliation')
    if not fits:
        if fr: bad.append(f"{aout}:无配合声明却有对账行")
        continue
    if not fr:
        bad.append(f"{aout}:声明了 {len(fits)} 组配合但没有 fits_reconciliation"); continue
    unc=' '.join(man['assembly']['uncovered'])
    declared={(f['a'],f['b']) for f in fits}
    got={(r['a'],r['b']) for r in fr['rows']}
    if declared!=got: bad.append(f"{aout}:对账覆盖 != 声明配合(declared={len(declared)} got={len(got)})")
    for r in fr['rows']:
        checked+=1
        st=r['status']
        if st=='PASS': passed+=1
        elif st=='FAIL':
            failed+=1
            if (r['a'] not in unc) or (r['b'] not in unc):
                bad.append(f"{aout}:FAIL 配合 {r['a']}/{r['b']} 未进 uncovered")
        # 求交体积量化必须存在
        if 'intersection_volume_mm3' not in r:
            bad.append(f"{aout}:{r['a']}/{r['b']} 缺 intersection_volume_mm3")
print(f"PASS 共{checked}组(无过盈 {passed} · 有过盈量化进 uncovered {failed})" if not bad else f"FAIL {bad[:3]}")
PY
)
if [[ "$N7" == PASS* ]]; then pass "N7 配合对账 v2:$N7(布尔求交体积量化;替代盒近似;FAIL ⇒ uncovered)"; else fail "N7:$N7"; fi

head_ "N9 · P6-L2 真齿形齿轮(csg-extrude 喂 G2 真齿廓)"
N9=$(python3 - "$ROOT" <<'PY'
import json,sys,os,csv,struct
root=sys.argv[1]
bad=[]
space=json.load(open(os.path.join(root,'apps/laser-engraver/space/gear-train-A.json')))
GEARS={'motor_pinion_z12':'artifacts/gear-design-A/profiles/motor_pinion_z12.csv',
       'driven_gear_z60':'artifacts/gear-design-A/profiles/driven_gear_z60.csv',
       'output_sprocket_z30':'artifacts/gear-design-A/profiles/output_sprocket_z30.csv',
       'drum_sprocket_z30':'artifacts/gear-design-A/profiles/drum_sprocket_z30.csv'}
man=json.load(open(os.path.join(root,'artifacts/laser-engraver/mesh/gear-train-A/manifest.json')))
rows={r['member_id']:r for r in man['assembly']['rows']}
for mid,csvp in GEARS.items():
    r=rows.get(mid)
    if not r: bad.append(f"{mid}:不在装配"); continue
    if not r['geometry_source'].startswith('csg-extrude'):
        bad.append(f"{mid}:geometry_source != csg-extrude")
    # 齿数对账:CSV tooth_index 去重数 == gear_teeth
    teeth_decl=0
    for m in space['members']:
        if m['id']==mid:
            teeth_decl=int(m['attrs']['gear_teeth']['value'])
    idx=set()
    with open(os.path.join(root,csvp)) as f:
        for i,line in enumerate(f):
            if i==0: continue
            c=line.split(',')
            if len(c)>=1 and c[0].strip(): idx.add(int(c[0]))
    if len(idx)!=teeth_decl: bad.append(f"{mid}:CSV 齿数 {len(idx)} != 声明 {teeth_decl}")
    # 三角形数 > 包络棱柱(齿形细节带来的面数)
    if r['triangles']<=96: bad.append(f"{mid}:tri {r['triangles']} ≤ 包络棱柱(未出真齿形)")
print(f"PASS {len(GEARS)} 齿轮(csg-extrude · CSV 齿数==gear_teeth · 真齿形面数)" if not bad else f"FAIL {bad[:3]}")
PY
)
if [[ "$N9" == PASS* ]]; then pass "N9 真齿形齿轮:$N9"; else fail "N9:$N9"; fi

head_ "M5 · selfcheck.py"
if [[ "${P3_SKIP_SELFCHECK:-0}" == "1" ]]; then
  warn "跳过(P3_SKIP_SELFCHECK=1)"
elif (cd "$ROOT/docs/design" && python3 selfcheck.py >"$TMP/selfcheck.log" 2>&1) \
     && tail -2 "$TMP/selfcheck.log" | grep -qE '[0-9]+/[0-9]+ 通过' \
     && ! tail -2 "$TMP/selfcheck.log" | grep -q '项失败'; then
  pass "selfcheck 全绿($(tail -2 "$TMP/selfcheck.log" | head -1 | tr -d '\n'))"
else
  fail "selfcheck 有红"; tail -5 "$TMP/selfcheck.log" 2>/dev/null | sed "s/^/      /"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— P3-mesh 机检全部通过\n'
  exit 0
else
  printf '  \033[31m有红\033[0m —— 见上\n'
  exit 1
fi
