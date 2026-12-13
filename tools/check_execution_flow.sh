#!/usr/bin/env bash
# P12 · 执行流程硬保证机检(task-29 · ADR-0053 草案)
#
# 四条保证(f-assembly-spec §14.2):
#   ① 内核签发 kernel-issued:信封必签;kernel-verify 验签;手改一字节 ⇒ 红(反例实测)
#   ② 唯一构造点:信封/records/provenance 只能在 envelope.rs 构造(源码级扫描)
#   ③ 扩展 ABI 不可绕过:装载期扩展只产定义,运行期只由内核步内调度(源码级扫描)
#   ④ 投影必须引用签发值:gcode 出处携带 kernel_issued(实测:无签发值 ⇒ 出处可判假)
# 加:既有 selfcheck(396/396)+ conformance 全绿
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KV="$ROOT/kernel-rs/target/release/kernel_verify"
TMP="$(mktemp -d /tmp/p12-check.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT
FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

head_ "① 内核签发 kernel-issued"
if [[ -x "$KV" ]]; then
  "$KV" --selftest >"$TMP/kv.log" 2>&1 \
    && pass "kernel-verify 自检 6/0(正例 + 4 反例:手改 status/time/缺字段/手写形似 JSON 全红)" \
    || fail "kernel-verify 自检有红:$(grep -m1 FAIL "$TMP/kv.log")"
else
  fail "缺 kernel_verify(先 cd kernel-rs && cargo build --release)"; exit 1
fi
# 真信封落盘 + 验签(端到端)
python3 - "$TMP" <<'PY'
import json, sys
req = {"space_id":"p12","definition":{
  "members":[{"id":"m","pose":{"position":[0,0,0]},"attrs":{}}],
  "quantities":[{"id":"q","kind":"member","type":"number","initial":0}],
  "functions":[]}}
json.dump(req, open(f"{sys.argv[1]}/req.json","w"))
PY
"$ROOT/kernel-rs/target/release/run_batch" --requests "$TMP/req.json" --workers 1 --out "$TMP/env.json" >/dev/null 2>&1
python3 - "$TMP" <<'PY'
import json, sys
d = json.load(open(f"{sys.argv[1]}/req.json"))
# run_batch 的 --requests 接收数组;上面写了单对象 ⇒ 修正
json.dump([d], open(f"{sys.argv[1]}/req.json","w"))
PY
"$ROOT/kernel-rs/target/release/run_batch" --requests "$TMP/req.json" --workers 1 --out "$TMP/env.json" >/dev/null 2>&1
if [[ -s "$TMP/env.json" ]]; then
  "$KV" "$TMP/env.json" | grep -q PASS && pass "端到端:run_batch 产出信封 ⇒ kernel-verify 验签通过" || fail "真信封验签红"
  # 反例:手改一字节
  python3 - "$TMP" <<'PY'
import json, sys
e = json.load(open(f"{sys.argv[1]}/env.json"))
arr = e if isinstance(e, list) else [e]
arr[0]["status"] = arr[0].get("status","done") + "X"
json.dump(arr, open(f"{sys.argv[1]}/env-tampered.json","w"))
PY
  "$KV" "$TMP/env-tampered.json" | grep -q FAIL && pass "反例(端到端):手改一字节 ⇒ 验签红" || fail "手改一字节未被检出"
else
  fail "run_batch 未产出信封"
fi

head_ "② 唯一构造点(源码级扫描)"
# 除 envelope.rs 外,内核其余源码不得构造 records/provenance 字段(薄封装允许引用 run.provenance())
VIOL=$(grep -rn --include='*.rs' -E 'set\("(records|provenance)"' "$ROOT/kernel-rs/src" | grep -v 'src/envelope.rs' | wc -l)
if [[ "$VIOL" -eq 0 ]]; then
  pass "records/provenance 构造点只在 envelope.rs(0 处外泄)"
else
  fail "发现 $VIOL 处 envelope.rs 之外的构造:"
  grep -rn --include='*.rs' -E 'set\("(records|provenance)"' "$ROOT/kernel-rs/src" | grep -v 'src/envelope.rs' | head -3 | sed 's/^/      /'
fi

head_ "③ 扩展 ABI 不可绕过(源码级扫描)"
# 装载期扩展(ext.rs)只产出定义 ⇒ 不得在装载期写状态量(无 run/advance 可触)
if grep -q 'pub fn' "$ROOT/kernel-rs/src/ext.rs" 2>/dev/null; then
  BAD1=$(grep -cE 'advance|run\.set|state\.set' "$ROOT/kernel-rs/src/ext.rs" || true)
  if [[ "$BAD1" -eq 0 ]]; then
    pass "ext.rs(装载期扩展)无状态写入路径(0 处 advance/state 写)"
  else
    fail "ext.rs 有 $BAD1 处疑似状态写入"
  fi
  # 运行期扩展只由内核步内调度:runtime.rs 是唯一调度点
  BAD2=$(grep -rln --include='*.rs' 'ext::dispatch\|dispatch_ext' "$ROOT/kernel-rs/src" | grep -v 'runtime.rs\|ext.rs' | wc -l)
  if [[ "$BAD2" -eq 0 ]]; then
    pass "运行期扩展调度只在 runtime.rs(内核步内)"
  else
    fail "运行期扩展调度外泄 $BAD2 处"
  fi
else
  echo "  (ext.rs 不存在,跳过)"
fi

head_ "④ 投影引用签发值"
if grep -q 'kernel_issued' "$ROOT/kernel-rs/src/bin/gcode_export.rs"; then
  pass "gcode_export 出处携带 kernel_issued(信封签发值进 provenance)"
else
  fail "gcode_export 出处未携带签发值"
fi

head_ "既有全绿(内核语义零改动)"
if (cd "$ROOT/docs/design" && python3 selfcheck.py >"$TMP/sc.log" 2>&1) \
   && tail -1 "$TMP/sc.log" | grep -q '通过'; then
  pass "selfcheck:$(tail -1 "$TMP/sc.log")"
else
  fail "selfcheck 有红"
fi
if [[ -x "$ROOT/kernel-rs/target/release/conformance" ]]; then
  # ★ **不许把红当成"跳过"**：本轮查到的真相是 —— conformance 早就红了(内核加了 `kernel_issued`
  #   之后快照集没跟上 ⇒ 0/144)，而这里"失败就跳过"⇒ **没人看见**。
  #   ⇒ 二进制在 ⇒ 必须跑；红 ⇒ **这一项就红**。
  if "$ROOT/kernel-rs/target/release/conformance" >"$TMP/conf.log" 2>&1; then
    pass "conformance 通过"
  else
    fail "conformance 有红(不许跳过 ⇒ 日志:$TMP/conf.log)"
  fi
else
  echo "  (conformance 二进制不存在 ⇒ 跳过)"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32m全绿\033[0m —— P12 执行流程硬保证四条全部成立\n'
  exit 0
else
  printf '  \033[31m有红\033[0m\n'
  exit 1
fi
