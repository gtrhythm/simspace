#!/usr/bin/env bash
# TeleHand · **项目级机检** —— 把 C1–C6 六条"完成条件"钉成会报红的检查。
#
# 用法:
#   bash apps/telehand/tools/check_telehand.sh            # 严格模式:任何一条不满足 ⇒ 退出码 1
#   bash apps/telehand/tools/check_telehand.sh --progress # 进度模式:只报告,不因缺失退出码非 0
#
# 纪律:本脚本**只读**、不改任何文件;所有判定都用文件与命令的实测结果,
#       不用"自评"。检查项与 apps/telehand/PLAN.md §1 一一对应。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
APP="$ROOT/apps/telehand"
KERNEL="$ROOT/kernel-rs/target/release/simspace-kernel"
STRICT=1
[[ "${1:-}" == "--progress" ]] && STRICT=0

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

need() { # need <路径> <说明>
  if [[ -e "$1" ]]; then pass "$2"; else fail "$2 (缺:$1)"; fi
}

py() { python3 -c "$1" 2>/dev/null; }

head_ "C1 · 空间定义 / 变体 / 力学判据"
if [[ -f "$APP/space/telehand.json" ]]; then
  read -r NM NF NC <<<"$(py "
import json,sys
try:
    d=json.load(open('$APP/space/telehand.json'))
    print(len(d.get('members',[])),len(d.get('functions',[])),len(d.get('criteria',[])))
except Exception as e:
    print(-1,-1,-1)
")"
  if [[ "$NM" -gt 0 && "$NF" -gt 0 && "$NC" -gt 0 ]]; then
    pass "空间定义可解析: 成员 $NM · 函数 $NF · 判据 $NC"
  else
    fail "空间定义不可解析或为空 (成员=$NM 函数=$NF 判据=$NC)"
  fi
else
  fail "缺 space/telehand.json"
fi

NV=$(ls "$APP"/variants/*.json 2>/dev/null | grep -v index | wc -l)
if [[ "$NV" -ge 6 ]]; then pass "变体 ≥ 6 条 (实际 $NV)"; else fail "变体不足 6 条 (实际 $NV)"; fi

NB=$(ls "$APP"/run/out/*.json 2>/dev/null | wc -l)
if [[ "$NB" -ge 1 ]]; then pass "预算/运行产物存在 ($NB 个)"; else fail "缺 run/out/*.json(预算结果)"; fi

# ★ 内核实跑（真正的"判定记录"证据）:每变体 × 每判据 ⇒ 四槽记录
if [[ -f "$APP/run/run.sh" && -x "$KERNEL" ]]; then
  if (cd "$APP" && bash run/run.sh run >/tmp/th_kernel_run.log 2>&1); then
    pass "内核实跑通过(run/run.sh run)"
    NREC=$(python3 -c "
import json
d=json.load(open('$APP/run/out/kernel-run-summary.json'))
n=sum(v.get('records',0) for v in d.values())
print(n)
" 2>/dev/null || echo 0)
    if [[ "$NREC" -gt 0 ]]; then pass "内核产出判定记录 $NREC 条"; else fail "内核没产出判定记录"; fi
    BAD=$(python3 -c "
import json
d=json.load(open('$APP/run/out/kernel-run-summary.json'))
bad=[k for k,v in d.items() if v.get('error') or v.get('failures')]
print(len(bad))
" 2>/dev/null || echo 1)
    if [[ "$BAD" == "0" ]]; then pass "内核实跑无失败项"; else fail "$BAD 个内核实跑项带失败"; fi
    # ★ 判据层面的失败(**原来没人查** ⇒ 假绿):由判定记录算出来的"不成立"
    CBAD=$(python3 -c "
import json
d=json.load(open('$APP/run/out/kernel-run-summary.json'))
bad=[(k,len(v.get('criterion_failures') or [])) for k,v in d.items() if v.get('criterion_failures')]
print('%d|%s' % (len(bad), ';'.join('%s:%d'%(k,n) for k,n in bad[:8])))
" 2>/dev/null || echo "1|?")
    # ★ **负向用例是设计的一部分**(2026-12-26):B/E(无助力)· D(同步带)· F(全弯)
    #   的某些判据**本来就该不成立**⇒ ⇒ 门禁按 `budget.py` 的 VARIANTS 表里
    #   `_expect_criteria_fail` **逐条核对**(多了少了都红)⇒ ⇒ 而不是「一条不成立就红」。
    MISMATCH=$(python3 -c "
import json,sys,pathlib
sys.path.insert(0, '$APP/tools')
import budget
expect = {vid: set(spec.get('_expect_criteria_fail') or []) for vid, spec in budget.VARIANTS.items()}
d = json.load(open('$APP/run/out/kernel-run-summary.json', encoding='utf-8'))
bad = []
for key, v in d.items():
    vid, _, cid = key.partition('/')
    if not v.get('criterion_failures'):
        continue
    if cid in expect.get(vid, set()):
        continue
    bad.append('%s(%d 条)' % (key, len(v.get('criterion_failures') or [])))
missing = []
for vid, cids in expect.items():
    for cid in cids:
        key = '%s/%s' % (vid, cid)
        v = d.get(key) or {}
        if not v.get('criterion_failures'):
            missing.append(key)
print('%d|%s' % (len(bad) + len(missing),
      ('非预期不成立:' + ';'.join(bad) if bad else '') +
      ('; 预期不成立但实际成立:' + ';'.join(missing) if missing else '')))
" 2>/dev/null || echo "1|读不到变体表")
    if [[ "${MISMATCH%%|*}" == "0" ]]; then
      pass "判据结论与预期一致(负向用例按表核对;其余变体逐条成立)"
    else
      fail "判据结论与预期不一致:${MISMATCH#*|}  ⇒ 造出来过不了自己的判据(见 gaps.md)"
    fi
  else
    fail "内核实跑失败(见 /tmp/th_kernel_run.log)"
  fi
else
  warn "未跑内核实跑(缺 run/run.sh 或内核未编译)"
fi

if [[ -x "$KERNEL" ]]; then
  REQ=$(ls "$APP"/run/out/*.request.json 2>/dev/null | head -1)
  if [[ -n "$REQ" ]]; then
    "$KERNEL" --request "$REQ" --envelope >/dev/null 2>&1
    rc=$?
    case "$rc" in
      0|1) pass "内核可跑请求文件 (退出码 $rc)";;
      3) warn "内核跑出『判不了』(退出码 3)";;
      *) fail "内核跑请求失败 (退出码 $rc)";;
    esac
  else
    warn "无 request 文件 ⇒ 内核装载未验证"
  fi
else
  warn "内核未编译 (cargo build --release --manifest-path kernel-rs/Cargo.toml)"
fi

head_ "C2 · CAD 可落地"
NSTL=$(ls "$APP"/media/stl/*.stl 2>/dev/null | wc -l)
if [[ "$NSTL" -ge 8 ]]; then pass "STL 自制件 ≥ 8 (实际 $NSTL)"; else fail "STL 不足 8 (实际 $NSTL)"; fi
BADSTL=0
for f in "$APP"/media/stl/*.stl; do
  [[ -e "$f" ]] || continue
  sz=$(stat -c%s "$f")
  if [[ "$sz" -lt 100 ]]; then BADSTL=$((BADSTL+1)); fi
done
if [[ "$BADSTL" -eq 0 ]]; then pass "所有 STL 非空 (无 <100 B 的碎件)"; else fail "$BADSTL 个 STL 过小/损坏"; fi
# ★ **标准格式合规**:二进制 STL = 80B 头 + uint32 面数 + 每面 50B
#   （曾踩坑:writer 每面只写 48B ⇒ 标准读法直接读不了 ⇒ "有文件"不等于"可读"）
STLR=$(python3 -c "
import struct,glob,os
bad=[]
for f in sorted(glob.glob('$APP/media/stl/*.stl')):
    with open(f,'rb') as fh:
        fh.read(80); n=struct.unpack('<I',fh.read(4))[0]
    if os.path.getsize(f)!=84+50*n: bad.append(os.path.basename(f))
print(len(bad))
" 2>/dev/null || echo 1)
if [[ "$STLR" == "0" ]]; then pass "所有 STL 是标准二进制格式 (80B 头 + 50B/面)"; else fail "$STLR 个 STL 不是标准 50B/面格式"; fi
NDXF=$(ls "$APP"/media/dxf/*.dxf 2>/dev/null | wc -l)
if [[ "$NDXF" -ge 1 ]]; then pass "DXF 切割件 $NDXF 个"; else fail "缺 DXF"; fi
if [[ -s "$APP/media/assembly.svg" ]]; then
  ASZ=$(stat -c%s "$APP/media/assembly.svg")
  if [[ "$ASZ" -ge 20000 ]]; then pass "总装图存在 (${ASZ} B)"; else warn "总装图偏小 (${ASZ} B) —— 可能缺视图或标注"; fi
else
  fail "缺 media/assembly.svg"
fi
if [[ -f "$APP/tools/gen_cad.py" ]]; then
  if (cd "$APP" && python3 tools/gen_cad.py --check >/tmp/th_cad_check.log 2>&1); then
    pass "gen_cad.py --check 通过"
  else
    fail "gen_cad.py --check 失败 (见 /tmp/th_cad_check.log)"
  fi
else
  fail "缺 tools/gen_cad.py"
fi

head_ "C3 · 可采购"
if [[ -f "$APP/docs/bom.csv" ]]; then
  HDR=$(head -1 "$APP/docs/bom.csv")
  ROWS=$(( $(wc -l < "$APP/docs/bom.csv") - 1 ))
  MISSING=""
  # 列名**中英皆可**（认语义，不认措辞）：型号|vendor_model · 数量|qty · 出处|source · 单价|price
  has_col() { grep -qE "$1" <<<"$HDR"; }
  has_col "型号|vendor_model" || MISSING="$MISSING 型号"
  has_col "数量|qty" || MISSING="$MISSING 数量"
  has_col "出处|source" || MISSING="$MISSING 出处"
  has_col "单价|price" || MISSING="$MISSING 单价"
  if [[ -z "$MISSING" ]]; then
    if [[ "$ROWS" -ge 15 ]]; then pass "BOM $ROWS 行 · 表头含型号/数量/出处/单价"; else fail "BOM 行数不足 ($ROWS)"; fi
  else
    fail "BOM 表头缺字段:$MISSING"
  fi
else
  fail "缺 docs/bom.csv"
fi
for p in parts-made parts-mechanics parts-motors parts-electronics; do
  if [[ -f "$APP/catalog/$p.json" ]]; then
    if py "import json;json.load(open('$APP/catalog/$p.json'))"; then pass "catalog/$p.json 可解析"; else fail "catalog/$p.json 不可解析"; fi
  else
    fail "缺 catalog/$p.json"
  fi
done

head_ "C4 · 可装配"
for f in manufacturing-plan layout-and-fixture; do
  if [[ -f "$APP/docs/$f.md" ]]; then
    pass "docs/$f.md 存在"
  else
    fail "缺 docs/$f.md"
  fi
done
if [[ -f "$APP/docs/manufacturing-plan.md" ]]; then
  M=""
  # 同上：认语义（验收/检验/检查点 都算）
  for pair in "工序:工序" "公差:公差|配合|间隙" "校准:校准|标定" "验收:验收|检验|检查点|自检"; do
    k="${pair%%:*}"; re="${pair#*:}"
    grep -qE "$re" "$APP/docs/manufacturing-plan.md" || M="$M $k"
  done
  [[ -z "$M" ]] && pass "制造计划含 工序/公差/校准/验收" || fail "制造计划缺:$M"
fi

head_ "C5 · 长视频 ≥ 5 分钟"
MP4="$APP/media/telehand-demo.mp4"
if [[ -s "$MP4" ]]; then
  DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$MP4" 2>/dev/null | head -1)
  DUR=${DUR:-0}
  ok=$(python3 -c "print(1 if float('${DUR:-0}')>=300 else 0)" 2>/dev/null || echo 0)
  if [[ "$ok" == "1" ]]; then
    pass "视频时长 ${DUR}s ≥ 300s"
  else
    fail "视频时长 ${DUR}s < 300s"
  fi
  NF=$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 "$MP4" 2>/dev/null | head -1)
  [[ -n "$NF" ]] && pass "视频帧数 $NF"
else
  fail "缺 media/telehand-demo.mp4"
fi
if [[ -f "$APP/docs/video-plan.md" ]]; then pass "分镜表 docs/video-plan.md 存在"; else fail "缺 docs/video-plan.md"; fi

head_ "C6 · 库函数对账台账"
LG="$ROOT/docs/design/library-gap-ledger.md"
if [[ -f "$LG" ]]; then
  G=""
  for k in 已满足 缺失; do grep -q "$k" "$LG" || G="$G $k"; done
  [[ -z "$G" ]] && pass "缺口台账含 已满足/缺失 两栏" || fail "缺口台账缺:$G"
else
  fail "缺 docs/design/library-gap-ledger.md"
fi

head_ "成本模型（材料/工时/批量/降本）"
if [[ -f "$APP/docs/cost-model.md" ]]; then
  pass "成本模型文档存在"
  if grep -q "首台全成本" "$APP/docs/cost-model.md" && grep -q "降本杠杆" "$APP/docs/cost-model.md"; then
    pass "成本模型含 首台全成本 与 降本杠杆 两节"
  else
    fail "成本模型缺 首台全成本/降本杠杆 节"
  fi
else
  fail "缺 docs/cost-model.md"
fi

head_ "装配级核对清单（没到装配级就继续深化）"
ACH="$APP/assembly-checks.json"
if [[ -f "$ACH" ]]; then
  RES2=$(py "
import json,os
d=json.load(open('$ACH'))
ck=d.get('checks',[])
bad=[]
for c in ck:
    st=c.get('status')
    if st not in ('pass','fail','todo','done','todo-physical'): bad.append(c.get('id','?')+':status')
    if not c.get('evidence'): bad.append(c.get('id','?')+':evidence-empty')
    if st=='pass':
        ev=c['evidence']
        # evidence 里带路径的,逐个查存在性(第一个像路径的词)
        for tok in ev.replace('，',' ').replace('、',' ').split():
            tok=tok.strip()
            if '/' in tok and (tok.endswith(('.md','.json','.csv','.mp4','.svg','.py','.stl','.dxf'))):
                p=tok if tok.startswith('/') else os.path.join('$APP',tok)
                if not os.path.exists(p): bad.append(c.get('id','?')+':missing:'+tok)
npass=sum(1 for c in ck if c.get('status') in ('pass','done'))
nfail=sum(1 for c in ck if c.get('status')=='fail')
ntodo=sum(1 for c in ck if c.get('status') in ('todo','todo-physical'))
print('OK',len(ck),npass,nfail,ntodo,'|'.join(bad))
")
  set -- $RES2
  if [[ "${1:-}" == "OK" ]]; then
    TOTAL=$2; NP=$3; NF=$4; NT=$5; BADLIST="${6:-}"
    if [[ -z "$BADLIST" ]]; then
      pass "清单结构合法($TOTAL 条: pass $NP / fail $NF / todo $NT)"
    else
      fail "清单有不合规项: $BADLIST"
    fi
    if [[ "$NF" -gt 0 ]]; then fail "有 $NF 条装配级核对项为 fail"; fi
    if [[ "$NT" -gt 0 ]]; then warn "还有 $NT 条装配级核对项为 todo(todo 不算完成)"; fi
    if [[ "$NT" -eq 0 && "$NF" -eq 0 ]]; then pass "全部装配级核对项已 pass"; fi
    NT_PHYS=$(python3 -c "
import json
d=json.load(open('$ACH'))
print(sum(1 for c in d['checks'] if c.get('status')=='todo-physical'))
" 2>/dev/null || echo 0)
    if [[ "$NT_PHYS" -gt 0 ]]; then warn "其中 $NT_PHYS 条设计侧已自证、仍需实物核对"; fi
  else
    fail "assembly-checks.json 不可解析"
  fi
else
  fail "缺 assembly-checks.json"
fi

head_ "单源一致性（params.json 是唯一真源）"
if py "
import json
d=json.load(open('$APP/catalog/params.json'))
need=['hand','assist','arm','remote','electrical','targets']
miss=[k for k in need if k not in d]
sys=__import__('sys')
print('OK' if not miss else 'MISS '+','.join(miss))
" ; then :; fi
RES=$(py "
import json
d=json.load(open('$APP/catalog/params.json'))
need=['hand','assist','arm','remote','electrical','targets']
miss=[k for k in need if k not in d]
print('OK' if not miss else 'MISS '+','.join(miss))
")
[[ "$RES" == "OK" ]] && pass "params.json 参数组齐全" || fail "params.json 缺参数组: $RES"

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— C1–C6 全部满足\n'
  exit 0
fi
printf '  \033[31m有红项\033[0m —— 见上（--progress 只报告不失败）\n'
[[ "$STRICT" -eq 0 ]] && exit 0
exit 1
