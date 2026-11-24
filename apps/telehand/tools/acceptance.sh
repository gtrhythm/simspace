#!/usr/bin/env bash
# TeleHand · **验收证据脚本** —— 把"完成了没有"变成**一份可复跑的证据文件**。
#
# 用法:
#   bash apps/telehand/tools/acceptance.sh            # 全量跑 + 写 ACCEPTANCE.md
#   bash apps/telehand/tools/acceptance.sh --quick    # 跳过最慢的（cargo test）
#
# 产物: apps/telehand/ACCEPTANCE.md（命令 + 日期 + 数字 + 退出码，逐条可复算）
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
APP="$ROOT/apps/telehand"
OUT="$APP/ACCEPTANCE.md"
QUICK=0
[[ "${1:-}" == "--quick" ]] && QUICK=1

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
RESULTS=()

record() { # record <名称> <命令> <退出码> <关键数字>
  RESULTS+=("$1|$2|$3|$4")
  printf '  %-42s exit=%-3s %s\n' "$1" "$3" "$4"
}

echo "== TeleHand 验收 =="

# 1) 项目级机检（内核实跑 + CAD + BOM + 视频 + 台账 + 装配清单）
(cd "$APP" && timeout 1800 bash tools/check_telehand.sh) >"$TMP/th.log" 2>&1
rc=$?
nrec=$(python3 -c "
import json
try:
    d=json.load(open('$APP/run/out/kernel-run-summary.json'))
    print(sum(v.get('records',0) for v in d.values()))
except Exception: print(0)
")
record "项目级机检 C1–C6" "bash apps/telehand/tools/check_telehand.sh" "$rc" "判定记录 $nrec 条"

# 2) 力学预算（判据三态 + 弯折上限结论）
(cd "$APP" && python3 tools/budget.py) >"$TMP/budget.log" 2>&1
rc=$?
concl=$(python3 -c "
import json
d=json.load(open('$APP/run/out/budget-all.json'))
s={}
for v,r in d.items():
    for k,n in r['summary'].items():
        if k in ('成立','不成立','判不了'): s[k]=s.get(k,0)+n
bend=d['A-baseline'].get('conclusions',{}).get('fidelity_bend_limit_deg_per_joint')
print('%d 变体合计: 成立 %d / 不成立 %d / 判不了 %d · F1 上限 %.1f°/节' % (len(d),s.get('成立',0),s.get('不成立',0),s.get('判不了',0),bend or 0))
")
record "力学预算 + 判据" "bash apps/telehand/run/run.sh budget" "$rc" "$concl"

# 3) CAD 自检
(cd "$APP" && timeout 900 python3 tools/gen_cad.py --check) >"$TMP/cad.log" 2>&1
rc=$?
nstdl=$(ls "$APP"/media/stl/*.stl 2>/dev/null | wc -l)
record "CAD 自检（STL/DXF/干涉/对账）" "python3 apps/telehand/tools/gen_cad.py --check" "$rc" "STL $nstdl 件 · DXF $(ls "$APP"/media/dxf/*.dxf 2>/dev/null | wc -l) 个"

# 4) 视频
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$APP/media/telehand-demo.mp4" 2>/dev/null | head -1)
frames=$(ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of csv=p=0 "$APP/media/telehand-demo.mp4" 2>/dev/null | head -1)
md5v=$(md5sum "$APP/media/telehand-demo.mp4" 2>/dev/null | cut -c1-8)
ok=1; python3 -c "
import sys; sys.exit(0 if float('${dur:-0}')>=300 else 1)" 2>/dev/null || ok=0
record "长视频 ≥300 s" "ffprobe media/telehand-demo.mp4" "$((1-ok))" "${dur:-?} s · ${frames:-?} 帧 · md5 $md5v"

# 5) 框架侧：conformance 套件
if [[ -x "$ROOT/kernel-rs/target/release/conformance" ]]; then
  "$ROOT/kernel-rs/target/release/conformance" >"$TMP/conf.log" 2>&1
  rc=$?
  summary=$(grep -oE "Rust 内核:[0-9]+/[0-9]+ 通过" "$TMP/conf.log" | tail -1)
  nfail=$(grep -c "^FAIL" "$TMP/conf.log")
  record "框架验收套件" "kernel-rs/target/release/conformance" "$rc" "${summary:-PASS?/FAIL?} · FAIL $nfail"
fi

# 6) 框架侧：库清单对账
if [[ -x "$ROOT/kernel-rs/target/release/simspace-kernel" ]]; then
  "$ROOT/kernel-rs/target/release/simspace-kernel" --library check >"$TMP/lib.log" 2>&1
  rc=$?
  cnt=$(python3 -c "
import json
try:
    d=json.load(open('$TMP/lib.log'))
    print('注册 %s / 清单 %s · problems %s' % (d.get('registry_entries'), d.get('manifest_entries'), d.get('problems')))
except Exception: print('(未解析)')
")
  record "库清单对账" "simspace-kernel --library check" "$rc" "$cnt"
fi

# 7) 设计自检
(cd "$ROOT" && timeout 600 python3 docs/design/selfcheck.py) >"$TMP/self.log" 2>&1
rc=$?
sc=$(tail -2 "$TMP/self.log" | tr -d '\n' | grep -oE "[0-9]+/[0-9]+ 通过" | tail -1)
record "设计自检" "python3 docs/design/selfcheck.py" "$rc" "${sc:-?}"

# 8) 实验室线机检
if [[ -x "$ROOT/apps/lab-thermal/tools/check_lab_thermal.sh" ]]; then
  (cd "$ROOT/apps/lab-thermal" && timeout 900 bash tools/check_lab_thermal.sh) >"$TMP/lab.log" 2>&1
  rc=$?
  labrec=$(python3 -c "
import json,glob
n=0
for f in glob.glob('$ROOT/apps/lab-thermal/run/out/*.envelope.json'):
    try: n+=len(json.load(open(f)).get('records') or [])
    except Exception: pass
print('%d 条' % n)
")
  record "实验室首个场景机检" "bash apps/lab-thermal/tools/check_lab_thermal.sh" "$rc" "$labrec"
fi

# 9) cargo test（慢，可跳过）
if [[ "$QUICK" == "0" ]] && command -v cargo >/dev/null 2>&1; then
  (cd "$ROOT" && timeout 1200 cargo test --release --manifest-path kernel-rs/Cargo.toml) >"$TMP/cargo.log" 2>&1
  rc=$?
  tt=$(grep -E "^test result" "$TMP/cargo.log" | awk -F'[ ;]' '{p+=$4} END {print p" passed"}')
  record "内核单元测试" "cargo test --release --manifest-path kernel-rs/Cargo.toml" "$rc" "$tt"
fi

# —— 写证据文件 ——
{
  echo "# TeleHand · **验收证据**（由 \`tools/acceptance.sh\` 生成 · $(date +%Y-%m-%d)）"
  echo
  echo "> ★ 这份文件的每一行都是**命令 + 退出码 + 数字** ⇒ 可复算。"
  echo "> 复现：\`bash apps/telehand/tools/acceptance.sh\`（生成后逐条对照上表）。"
  echo
  echo "| # | 验收项 | 命令 | 退出码 | 关键数字 |"
  echo "|---|---|---|---|---|"
  i=0
  for r in "${RESULTS[@]}"; do
    i=$((i+1))
    IFS='|' read -r name cmd rc num <<<"$r"
    echo "| $i | $name | \`$cmd\` | $rc | $num |"
  done
  echo
  echo "## 装配级核对（35 条）"
  echo
  APP_DIR="$APP" python3 - <<'PY'
import json, collections, os
d=json.load(open(os.path.join(os.environ['APP_DIR'],'assembly-checks.json')))
c=collections.Counter(x['status'] for x in d['checks'])
print("状态统计：%s" % dict(c))
print()
print("| 状态 | 含义 | 条数 |")
print("|---|---|---|")
print("| `done` | 已核对通过（设计/交付侧有证据） | %d |" % c.get('done',0))
print("| `todo-physical` | 设计侧已自证，**仍需实物核对** | %d |" % c.get('todo-physical',0))
print("| `todo` | **必须实物**（力/扭矩/电气/时序测量） | %d |" % c.get('todo',0))
print()
print("未完成项清单（逐条怎么测见 [`docs/assembly-deepening.md`](./docs/assembly-deepening.md)）：")
for x in d['checks']:
    if x['status'] != 'done':
        print("- `%s` %s" % (x['id'], x['what']))
PY
} > "$OUT"

echo
echo "证据已写入: $OUT"
FAILN=0
for r in "${RESULTS[@]}"; do IFS='|' read -r name cmd rc num <<<"$r"; [[ "$rc" == "0" ]] || FAILN=$((FAILN+1)); done
echo "验收项: ${#RESULTS[@]} 条，其中非零退出码 $FAILN 条"
exit $FAILN
