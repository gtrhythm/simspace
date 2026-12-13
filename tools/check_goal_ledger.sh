#!/usr/bin/env bash
# **台账自检** —— `docs/design/goal-ledger.md` 里引用的东西必须真的存在。
#
# 用法(仓库根目录):
#   tools/check_goal_ledger.sh
#
# ★ 为什么需要:台账是"目标 ⇒ 落地物 ⇒ 机检"的对照表。
#   如果表里写的脚本/文件被删了或改名了,台账就在骗人 ⇒ **文档与代码的一致性**在这里被守住。
# ★ 只读;不改任何文件。

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

LEDGERS=("docs/design/goal-ledger.md" "docs/design/goal-ledger-2.md")   # ★ 多册台账都要被自检
FAIL=0
ok()  { echo "  ✓ $1"; }
bad() { echo "  ✗ $1"; FAIL=1; }

for L in "${LEDGERS[@]}"; do
if [ ! -f "$L" ]; then
  echo "⛔ 没有台账:$L" >&2
  exit 2
fi

echo "== 1 · 台账引用的脚本/文件必须存在"
# 从台账里抽出所有 `path/形式` 的引用(粗筛:反引号里的、看起来像路径的)。
missing=0
for ref in $(python3 - "${LEDGERS[@]}" <<'PYEOF'
import re, sys
text = "".join(open(f, encoding="utf-8").read() for f in sys.argv[1:])
refs = set()
for match in re.findall(r"`([A-Za-z0-9_./-]+\.(?:rs|py|sh|json|md|toml|glb|gif))`", text):
    refs.add(match)
for match in re.findall(r"`(tools/[A-Za-z0-9_./-]+)`", text):
    refs.add(match)
for match in re.findall(r"`(kernel-rs/src/[A-Za-z0-9_./-]+)`", text):
    refs.add(match)
for match in re.findall(r"`(docs/design/[A-Za-z0-9_./-]+\.md)`", text):
    refs.add(match)
for match in re.findall(r"`(apps/laser-engraver/[A-Za-z0-9_./-]+)`", text):
    refs.add(match)
for match in re.findall(r"`(media/demo/[A-Za-z0-9_./-]+)`", text):
    refs.add(match)
for match in sorted(refs):
    print(match)
PYEOF
); do
  case "$ref" in
    *'*'*|*'<'*|*'>'*) continue ;;
  esac
  if [ -e "$ref" ]; then
    continue
  fi
  # ★ 台账里也常写**短名**(如 `material-dsl-spec.md`)⇒ 按常用前缀再找一遍。
  found=0
  for prefix in docs/design/ conformance/ kernel-rs/ tools/ apps/laser-engraver/ media/demo/; do
    if [ -e "$prefix$ref" ]; then found=1; break; fi
  done
  if [ "$found" = "0" ]; then
    bad "台账引用了不存在的路径:$ref"
    missing=1
  fi
done
[ "$missing" = "0" ] && ok "台账引用的路径全部存在"

echo
echo "== 2 · 台账点名的机检必须可执行"
for script in check_pose_handoff check_material_dsl check_render_quality \
              check_soiling check_backends check_checks; do
  if [ -x "tools/$script.sh" ]; then
    ok "tools/$script.sh 可执行"
  else
    bad "tools/$script.sh 不可执行或不存在"
  fi
done

echo
echo "== 3 · 台账里的不变式条目必须都有守它的机检"
for pair in "check_soiling.sh:判定" "check_backends.sh:后端" "check_goal_ledger.sh:台账"; do
  script="${pair%%:*}"
  if [ -x "tools/$script" ]; then
    ok "$script 在守: ${pair#*:}"
  else
    bad "$script 不存在(台账说它在守 ${pair#*:})"
  fi
done

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ 台账自检全绿(引用的东西都存在、点名的机检都能跑)"
  exit 0
else
  echo "❌ 台账自检有失败项"
  exit 1
fi
done
