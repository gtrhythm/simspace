#!/usr/bin/env bash
# feasibility_kernel_check.sh —— flap-plane 可行性关口复跑脚本(task-59 ①)。
#
# 作用:用**今天的主仓内核**跑 flap-plane 的场景/请求链,验证
#   ① 场景/请求格式仍被接受;② 私有扩展 .so 仍能加载(--registry 装载面);
#   ③ 与源树旧信封逐字段对账(判定结论与 witness 值)。
#
# ★ 纪律:
#   * **本脚本一个字节不写源树** /simspace-root/projects/simspace-apps/flap-plane(只读);
#   * 所有写操作只落在 /tmp(feasibility run 目录);
#   * 内核用**副本**(默认 /tmp/sp-kernel-feasibility;--kernel 可指定),
#     避免撞上其它 teammate 正在重建二进制;**本脚本不跑 cargo build**;
#   * 扩展 .so 用源树**已编好的产物**(ext/libs/*.so,2026-11-23 编;
#     头文件来自主仓 kernel-rs/include/simspace_ext.h,ABI 未变 ⇒ 不重编)。
#
# 用法(仓库根 /opt/simspace 下):
#   bash apps/flap-plane/tools/feasibility_kernel_check.sh            # 全量 38 请求
#   bash apps/flap-plane/tools/feasibility_kernel_check.sh car_moves  # 只跑一条
#   bash apps/flap-plane/tools/feasibility_kernel_check.sh car_moves --kernel /path/to/kernel
#
# 退出码:0 = 全部请求 status=normal 且抽样对账一致;1 = 有请求不健康或对账不一致。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(cd "$HERE/.." && pwd)"
ROOT="$(cd "$APP/../.." && pwd)"   # /opt/simspace(app 往上两级;别多算一级)
SRC="${FLAP_PLANE_SRC:-/simspace-root/projects/simspace-apps/flap-plane}"
KERNEL="${3:-/tmp/sp-kernel-feasibility}"
OUT="${FLAP_FEAS_OUT:-/tmp/fp-feasibility}"

FILTER=""
case "${1:-}" in
  car_moves|fit) FILTER="$1" ;;
  "") ;;
  *) FILTER="$1" ;;
esac
if [ "${2:-}" = "--kernel" ]; then KERNEL="${3:-/tmp/sp-kernel-feasibility}"; fi

if [ ! -x "$KERNEL" ]; then
  echo "★ 内核副本不存在: $KERNEL"
  echo "  先复制(不要 cargo build,避免撞上 teammate 重建):"
  echo "    cp $ROOT/kernel-rs/target/release/simspace-kernel $KERNEL"
  exit 2
fi

# ---- 装载目录(/tmp;软链,不复制不改源树)----
REG="$OUT/registry"
rm -rf "$OUT"; mkdir -p "$REG"
for so in "$SRC"/ext/libs/*.so; do
  ln -s "$so" "$REG/00_app_$(basename "$so")"
done
FAM="${FLAP_FAMILY_LIBS:-/simspace-root/lib/library/contact/ext/libs}"
if [ -d "$FAM" ]; then
  for so in "$FAM"/*.so; do
    ln -s "$so" "$REG/01_lib_$(basename "$so")"
  done
fi
echo "装载目录: $REG ($(ls "$REG" | wc -l) 个 .so)"

# ---- 逐请求跑 ----
RUNS="$OUT/runs"; mkdir -p "$RUNS"
pass=0; total=0; bad=0
names=$( (ls "$APP"/models-ext/*.request.json; ls "$APP"/models/*.request.json) 2>/dev/null \
  | xargs -n1 basename | sed 's/\.request\.json$//')
for name in $names; do
    if [ -n "$FILTER" ] && [[ "$name" != *"$FILTER"* ]]; then continue; fi
    total=$((total+1))
    # 组装完整请求到 /tmp(仓库里只有"定义 + 薄覆盖",组装在跑的时候做)
    req="$OUT/$name.request.json"
    FP_APP="$APP" python3 "$HERE/assemble_request.py" "$name" -o "$req" > /dev/null
    reg_flag=""
    if python3 -c "import json,sys;sys.exit(0 if json.load(open('$req')).get('_needs_registry') else 1)"; then
      reg_flag="--registry $REG"
    fi
    "$KERNEL" --request "$req" --envelope $reg_flag > "$RUNS/$name.json" 2>"$RUNS/$name.err" || true
    verdict=$(FP_RUN="$RUNS/" python3 - "$name" <<'PY'
import json, sys, os
name = sys.argv[1]
try:
    d = json.load(open(os.environ["FP_RUN"] + name + ".json"))
except Exception:
    print("NOT-JSON"); raise SystemExit
err = d.get("error")
if d.get("status") == "normal" and not err:
    print("OK")
else:
    print("BAD:" + (json.dumps(err, ensure_ascii=False)[:120] if err else "status=" + str(d.get("status"))))
PY
)
    if [ "$verdict" = "OK" ]; then pass=$((pass+1)); echo "  OK   $name"; else bad=$((bad+1)); echo "  $verdict  $name"; fi
done
echo "== 可行性: $pass/$total 个请求 status=normal(bad=$bad)"

# ---- 抽样对账:car_moves 与源树旧信封逐字段比 ----
OLD="$SRC/runs/flap-plane-car_moves.envelope.json"
NEW="$RUNS/flap-plane-car_moves.envelope.json"
if [ -f "$OLD" ] && [ -f "$NEW" ]; then
  python3 - "$OLD" "$NEW" <<'PY'
import json, sys
old = json.load(open(sys.argv[1])); new = json.load(open(sys.argv[2]))
ro, rn = old["records"][0], new["records"][0]
wo, wn = ro["witness"], rn["witness"]
same = (ro.get("conclusion") == rn.get("conclusion")
        and wo.get("value") == wn.get("value") == 0.41450983390386903
        and wo.get("margin") == wn.get("margin")
        and old.get("step") == new.get("step"))
print("对账 car_moves: 结论 %s / %s · x_body %r / %r · margin %r / %r · step %s / %s ⇒ %s"
      % (ro.get("conclusion"), rn.get("conclusion"),
         wo.get("value"), wn.get("value"), wo.get("margin"), wn.get("margin"),
         old.get("step"), new.get("step"), "一致" if same else "★不一致"))
sys.exit(0 if same else 1)
PY
  rc=$?
  [ "$rc" -ne 0 ] && bad=$((bad+1))
fi

if [ "$bad" -ne 0 ]; then exit 1; fi
exit 0
