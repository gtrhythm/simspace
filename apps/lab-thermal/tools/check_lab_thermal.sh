#!/usr/bin/env bash
# lab-thermal · **项目级机检** —— 把本场景的"完成条件"钉成会报红的检查。
#
# 用法:
#   bash apps/lab-thermal/tools/check_lab_thermal.sh            # 严格模式:任何一条不满足 ⇒ 退出码 1
#   bash apps/lab-thermal/tools/check_lab_thermal.sh --progress # 进度模式:只报告,不因缺失退出码非 0
#
# 纪律:本脚本**只读**、不改任何文件;所有判定都用文件与命令的实测结果,不用"自评"。
#       检查项与 docs/lab-thermal.md §6 的机检表一一对应。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
APP="$ROOT/apps/lab-thermal"
KERNEL="$ROOT/kernel-rs/target/release/simspace-kernel"
STRICT=1
[[ "${1:-}" == "--progress" ]] && STRICT=0

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

py() { python3 -c "$1" 2>/dev/null; }

# ───────────────────────────────────────────────────────────── L1 · 真源与生成物
head_ "L1 · 参数真源 / 生成物一致"

if [[ -f "$APP/catalog/params.json" ]]; then
  RES=$(py "
import json
d=json.load(open('$APP/catalog/params.json'))
need=['meta','bench','devices','sources','air','neighbors','sensors','power','exhaust','run','targets','provenance']
miss=[k for k in need if k not in d]
prov=d.get('provenance',{})
levels=set()
for v in prov.values():
    if isinstance(v,dict) and 'level' in v: levels.add(v['level'])
print(('OK' if not miss else 'MISS '+','.join(miss)), *sorted(levels))
")
  set -- $RES
  if [[ "${1:-}" == "OK" ]]; then
    pass "params.json 参数组齐全"
  else
    fail "params.json 缺参数组: ${1:-?}"
  fi
  shift
  for lvl in "$@"; do
    case "$lvl" in
      A) pass "provenance 含 A 级证据(有据可查)" ;;
      B) pass "provenance 含 B 级证据(合理估计)" ;;
      C) pass "provenance 含 C 级证据(占位)" ;;
      *) warn "provenance 出现未登记的证据级:$lvl" ;;
    esac
  done
else
  fail "缺 catalog/params.json"
fi

if [[ -f "$APP/space/lab-thermal.json" ]]; then
  read -r NM NF NC <<<"$(py "
import json
d=json.load(open('$APP/space/lab-thermal.json'))
print(len(d.get('members',[])),len(d.get('functions',[])),len(d.get('criteria',[])))
")"
  if [[ "$NM" -gt 0 && "$NF" -gt 0 && "$NC" -ge 5 ]]; then
    pass "空间定义可解析: 成员 $NM · 函数 $NF · 判据 $NC(≥5)"
  else
    fail "空间定义不可解析或判据不足 (成员=$NM 函数=$NF 判据=$NC)"
  fi
else
  fail "缺 space/lab-thermal.json"
fi

if (cd "$APP" && python3 tools/build_space.py --check >/tmp/labthermal_build_check.log 2>&1); then
  pass "生成物与参数真源一致(build_space.py --check)"
else
  fail "生成物与参数真源不一致(见 /tmp/labthermal_build_check.log)"
fi

NV=$(ls "$APP"/variants/*.json 2>/dev/null | grep -v index | wc -l)
if [[ "$NV" -ge 3 ]]; then pass "变体 ≥ 3 条 (实际 $NV)"; else fail "变体不足 3 条 (实际 $NV)"; fi

# ───────────────────────────────────────────────────────────── L2 · 内核实跑
head_ "L2 · 内核实跑(四槽判定记录)"

if [[ -f "$APP/run/run.sh" && -x "$KERNEL" ]]; then
  if (cd "$APP" && bash run/run.sh run >/tmp/labthermal_kernel_run.log 2>&1); then
    pass "内核实跑通过(run/run.sh run)"
  else
    fail "内核实跑失败(见 /tmp/labthermal_kernel_run.log)"
  fi
else
  warn "未跑内核实跑(缺 run/run.sh 或内核未编译)"
fi

if [[ -f "$APP/run/out/kernel-run-summary.json" ]]; then
  read -r NRUN NREC NFAIL NCONC NMIS <<<"$(py "
import json
d=json.load(open('$APP/run/out/kernel-run-summary.json'))
print(d['runs'],d['records'],d['failures'],sum(d['conclusion_counts'].values()),len(d['mismatches']))
")"
  if [[ "${NRUN:-0}" -gt 0 ]]; then pass "内核实跑 $NRUN 次"; else fail "没有内核实跑记录"; fi
  if [[ "${NREC:-0}" -gt 0 ]]; then pass "内核产出判定记录 $NREC 条"; else fail "内核没产出判定记录"; fi
  if [[ "${NFAIL:-0}" -eq 0 ]]; then pass "内核实跑零失败(失败项 0)"; else fail "有 $NFAIL 个失败项"; fi
  if [[ "${NCONC:-0}" -gt 0 ]]; then pass "结论计数合计 $NCONC 条(成立/不成立/判不了)"; else fail "没有结论"; fi
  if [[ "${NMIS:-0}" -eq 0 ]]; then
    pass "外部算式与内核实跑逐条一致(容差 1e-9,差异 0 条)"
  else
    fail "预算与实跑有 $NMIS 条不一致(差异必须记账)"
  fi
  SLOTS=$(py "
import json
d=json.load(open('$APP/run/out/kernel-run-summary.json'))
s=set()
for v in d['items'].values(): s.add(tuple(v.get('four_slots') or []))
print('YES' if s=={('conclusion','dependency','uncovered','witness')} else 'NO %s'%s)
")
  if [[ "$SLOTS" == "YES" ]]; then
    pass "判定记录四槽齐全(结论/见证点/依赖/未覆盖)"
  else
    fail "四槽不齐: $SLOTS"
  fi
  UNK=$(py "
import json
d=json.load(open('$APP/run/out/kernel-run-summary.json'))
print(d['conclusion_counts'].get('判不了',0))
")
  if [[ "${UNK:-1}" -eq 0 ]]; then pass "无『判不了』记录"; else warn "有 $UNK 条『判不了』"; fi
else
  fail "缺 run/out/kernel-run-summary.json"
fi

# ───────────────────────────────────────────────────────────── L3 · 库复用取证
head_ "L3 · 库复用取证(--library usage)"

if (cd "$APP" && python3 tools/library_usage.py >/tmp/labthermal_libusage.log 2>&1); then
  pass "库调用台账四段齐(见 run/out/library-usage.json)"
  read -r ND NCALL NUNUSED <<<"$(py "
import json
d=json.load(open('$APP/run/out/library-usage.json'))
print(len(d['declared']),len(d['called']),len(d['declared_but_unused'])+len(d['called_but_undeclared']))
")"
  if [[ "${ND:-0}" -ge 5 ]]; then pass "场景声明 $ND 条库条目 · 实际调用 ${NCALL:-0} 条"; else fail "库条目太少($ND)"; fi
  if [[ "${NUNUSED:-1}" -eq 0 ]]; then
    pass "★ declared_but_unused = [] 且 called_but_undeclared = [] ⇒ 没有『声明了却没用』"
  else
    fail "★ 台账有 $NCU 条对不上(声明了却没用 / 用了却没声明)"
  fi
else
  fail "库调用台账取不到(见 /tmp/labthermal_libusage.log)"
fi

if [[ -x "$KERNEL" ]]; then
  "$KERNEL" --library check >/tmp/labthermal_libcheck.log 2>&1
  RC=$?
  if [[ "$RC" -eq 0 ]]; then pass "注册表 ⇄ 清单对账通过(--library check)"; else fail "--library check 退出码 $RC"; fi
else
  warn "内核未编译(跳过 --library check)"
fi

# ───────────────────────────────────────────────────────────── L4 · 文档与缺口
head_ "L4 · 文档 / depth 分层 / 诚实缺口"

for f in docs/lab-thermal.md README.md; do
  if [[ -s "$APP/$f" ]]; then pass "$f 存在"; else fail "缺 $f"; fi
done

DOC="$APP/docs/lab-thermal.md"
if [[ -s "$DOC" ]]; then
  for pair in "功能映射:功能|设备|接口" "depth分层:depth" "诚实缺口:诚实缺口" "机检表:机检"; do
    k="${pair%%:*}"; re="${pair#*:}"
    if grep -qE "$re" "$DOC"; then pass "文档含 $k"; else fail "文档缺 $k"; fi
  done
  if grep -q "declared_but_unused" "$DOC"; then
    pass "文档贴了 --library usage 四段"
  else
    fail "文档没贴 --library usage 四段"
  fi
  if grep -qE "待实测|待定|缺口" "$DOC"; then
    pass "文档标了待实测项"
  else
    fail "文档没有待实测标记"
  fi
fi

if [[ -s "$ROOT/docs/lab/README.md" ]]; then
  pass "L1 实例表模板存在(docs/lab/README.md)"
  for col in 设备 位置 预算 接口 校准 备件; do
    grep -q "$col" "$ROOT/docs/lab/README.md" || fail "实例表模板缺列:$col"
  done
  pass "实例表模板含 设备/位置/预算/接口/校准/备件 六列"
else
  fail "缺 docs/lab/README.md(L1 实例表模板)"
fi

SPEC="$ROOT/docs/design/lab-digital-twin.md"
if [[ -s "$SPEC" ]]; then
  if grep -q "lab-thermal" "$SPEC"; then
    pass "设计稿已登记本场景(L2 状态)"
  else
    fail "设计稿没登记 lab-thermal"
  fi
else
  fail "缺 docs/design/lab-digital-twin.md"
fi

# ───────────────────────────────────────────────────────────── 结果
head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— L1–L4 全部满足\n'
  exit 0
fi
printf '  \033[31m有红项\033[0m —— 见上(--progress 只报告不失败)\n'
[[ "$STRICT" -eq 0 ]] && exit 0
exit 1
