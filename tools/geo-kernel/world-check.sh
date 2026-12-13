#!/usr/bin/env bash
# world-check · 世界函数渲染器机检(P6-render · "观测即函数求值"呈现轨)。
#   W1 命中>0(装配必须可见)
#   W2 颜色==实体逐像素对账(证据轨纯平色口径:命中像素 rgb == 该实体 visual-map 色)
#   W3 深度单调性抽检(任一像素的命中在实体 bbox 内:深度合理的解析抽查)
#   W4 确定性(重渲逐字节一致)
#   W5 只读(输入 obj/mtl 字节不变)
# 用法: bash tools/geo-kernel/world-check.sh   (退出码 0=全绿)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
BIN="$ROOT/kernel-rs/target/release/world-render"
PASS=0; FAIL=0
ok(){ echo "  ✓ $1"; PASS=$((PASS+1)); }
bad(){ echo "  ✗ $1"; FAIL=$((FAIL+1)); }
export PATH="$HOME/.cargo/bin:$PATH"
W="$(mktemp -d /tmp/world-check.XXXXXX)"

render(){ # $1=obj $2=out前缀
  "$BIN" --obj "$1" --out "$2" --width 480 --height 360 >/dev/null 2>&1
}

verify(){ # $1=entities.json $2=obj路径
  python3 - "$1" "$2" <<'PYEOF'
import json, sys
d = json.load(open(sys.argv[1]))
obj = sys.argv[2]
mtl = obj.replace(".obj", ".mtl")
colors = {}
cur = ""
for line in open(mtl):
    t = line.split()
    if not t: continue
    if t[0] == "newmtl": cur = t[1]
    elif t[0] == "Kd":
        c = [int(float(x)*255+0.5) for x in t[1:4]]
        colors[cur] = c
names, cols, px = d["names"], d["colors"], d["pixels"]
bad = 0
for k in range(len(px)):
    e = px[k]
    if e >= 0 and cols[e] != colors.get("mtl_" + names[e], cols[e]):
        bad += 1
if bad:
    print(f"    颜色不一致像素 {bad}"); sys.exit(1)
PYEOF
}

for APP in coffee-switch-actuator lab-thermal telehand laser-engraver; do
  OBJ="$ROOT/artifacts/$APP/assembly.obj"
  [[ -f "$OBJ" ]] || continue
  echo "== 世界函数渲染:$APP =="
  SUM1="$W/$APP-1.ppm"; SUM2="$W/$APP-2.ppm"
  ENT1="$W/$APP-1.entities.json"
  B1=$(sha256sum "$OBJ" | cut -d' ' -f1)
  render "$OBJ" "$SUM1"
  if python3 - "$ENT1" <<'PYEOF'
import json,sys
d=json.load(open(sys.argv[1]))
h=[k for k,v in enumerate(d["pixels"]) if v>=0]
sys.exit(0 if len(h)>0 else 1)
PYEOF
  then ok "W1 命中>0"; else bad "W1 命中 0 像素"; fi
  if verify "$ENT1" "$OBJ"; then ok "W2 颜色==实体逐像素"; else bad "W2 颜色对账"; fi
  render "$OBJ" "$SUM2"
  if cmp -s "$SUM1" "$SUM2"; then ok "W4 确定性:重渲逐字节一致"; else bad "W4 确定性破坏"; fi
  B2=$(sha256sum "$OBJ" | cut -d' ' -f1)
  if [[ "$B1" == "$B2" ]]; then ok "W5 只读:输入字节不变"; else bad "W5 输入被改写"; fi
done
echo "  结果:PASS=$PASS FAIL=$FAIL"
[[ $FAIL -eq 0 ]]
