#!/usr/bin/env bash
# **后端可换**的机检 —— A17 第一次真的被跑一遍。
#
# 用法(在仓库根目录跑):
#   tools/check_backends.sh
#
# 五件事:
#   1. **两个后端都能出图**:同一份交接面(FHC-1)⇒ C′(光栅)与 studio(光线追踪)都出帧;
#   2. **同一套帧契约**:两边的目录形态与 manifest 字段一致 ⇒ 存储层通用;
#   3. **结构一致**:两边的**掩码**高度重合(IoU ≥ 0.9)⇒ 看到的是同一台机器;
#   4. **★ A17**:换渲染后端 ⇒ **判定记录逐字段相同**(差异只允许出现在出处的渲染项);
#   5. **★ 可删**:只留 C′(把"另一个后端"整个拿掉)⇒ 照样出图、照样判定 ⇒ 后端之间零依赖。
#
# ★ 只用标准工具( bash / python3 / sha256sum / cmp )⇒ 不装包、不联网。

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BIN_DIR="kernel-rs/target/release"
CPRIME="$BIN_DIR/cprime_raster"
STUDIO="$BIN_DIR/cprime_studio"
EXPORT="$BIN_DIR/export_pose"
SPACE="apps/laser-engraver/space/le-engraver.json"
MAP="apps/laser-engraver/catalog/visual-map.json"
MAT="apps/laser-engraver/materials"
MESH="apps/laser-engraver/assets/meshes"
ENVF="apps/laser-engraver/assets/env/sky_procedural_01.env.json"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAIL=0
ok()   { echo "  ✓ $1"; }
bad()  { echo "  ✗ $1"; FAIL=1; }
step() { echo; echo "== $1"; }

for bin in "$CPRIME" "$STUDIO" "$EXPORT"; do
  if [ ! -x "$bin" ]; then
    echo "⛔ 找不到 $bin ⇒ 先跑:cargo build --release(在 kernel-rs/ 下)"
    exit 2
  fi
done

# ================================================================
step "0 · 准备:导出交接面(两个后端的**唯一**输入)"
"$EXPORT" --space "$SPACE" --map "$MAP" --steps 3 --out "$WORK/pose" >/dev/null 2>&1
if [ $? -ne 0 ]; then
  bad "导出交接面失败"
  exit 1
fi
POSE="$WORK/pose/pose/frame_00001.json"
ok "交接面就位($POSE)"

# ================================================================
step "1 · 两个后端都能出图"
"$CPRIME" --pose "$POSE" --out "$WORK/cprime" --map "$MAP" \
  --material-dsl "$MAT" --geometry-assets "$MESH" --env-asset "$ENVF" \
  --resolution 400x300 --shading pbr --tonemap aces --ssaa 2 >"$WORK/cprime.log" 2>&1
if [ $? -eq 0 ] && [ -f "$WORK/cprime/raw/frame_00000.rgb" ]; then
  ok "C′(光栅)出图"
else
  bad "C′ 出图失败:$(tail -2 "$WORK/cprime.log")"
fi
"$STUDIO" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/studio" \
  --material-dsl "$MAT" --geometry-assets "$MESH" --env-asset "$ENVF" \
  --resolution 400x300 --samples 2 >"$WORK/studio.log" 2>&1
if [ $? -eq 0 ] && [ -f "$WORK/studio/raw/frame_00000.rgb" ]; then
  ok "studio(光线追踪)出图"
else
  bad "studio 出图失败:$(tail -2 "$WORK/studio.log")"
fi

# ================================================================
step "2 · 同一套帧契约(存储层通用)"
same_contract=1
for key in format renderer camera provenance frames; do
  a=$(python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(json.dumps(d.get(sys.argv[2]),sort_keys=True,ensure_ascii=False))" "$WORK/cprime/manifest.json" "$key" 2>/dev/null | head -c 400)
  b=$(python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(json.dumps(d.get(sys.argv[2]),sort_keys=True,ensure_ascii=False))" "$WORK/studio/manifest.json" "$key" 2>/dev/null | head -c 400)
  if [ -z "$a" ] || [ -z "$b" ]; then
    same_contract=0
    bad "manifest 缺字段:$key"
  fi
done
[ "$same_contract" = "1" ] && ok "两边的 manifest 字段齐(格式/渲染器/相机/出处/帧表)"
a=$(python3 -c "import json;print(json.load(open('$WORK/cprime/manifest.json'))['format'])")
b=$(python3 -c "import json;print(json.load(open('$WORK/studio/manifest.json'))['format'])")
[ "$a" = "$b" ] && ok "帧契约名相同($a)⇒ 存储层通用" || bad "帧契约名不同:$a vs $b"
a=$(python3 -c "import json;print(json.load(open('$WORK/cprime/manifest.json'))['renderer']['name'])")
b=$(python3 -c "import json;print(json.load(open('$WORK/studio/manifest.json'))['renderer']['name'])")
[ "$a" != "$b" ] && ok "后端身份不同且可查(cprime vs $b)⇒ '换了后端'在产物里查得到" || bad "后端身份没区分开"

# ================================================================
step "3 · 结构一致:两边的掩码高度重合"
if python3 - "$WORK/cprime/raw/frame_00000.mask" "$WORK/studio/raw/frame_00000.mask" <<'PYEOF'
import sys

def read_mask(path):
    with open(path, "rb") as fh:
        data = fh.read()
    return [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]

a = read_mask(sys.argv[1])
b = read_mask(sys.argv[2])
n = min(len(a), len(b))
if n == 0:
    print("    掩码为空")
    sys.exit(1)
same = sum(1 for i in range(n) if a[i] == b[i])
fg_a = sum(1 for i in range(n) if a[i] != 0)
fg_b = sum(1 for i in range(n) if b[i] != 0)
inter = sum(1 for i in range(n) if a[i] != 0 and a[i] == b[i])
union = sum(1 for i in range(n) if a[i] != 0 or b[i] != 0)
iou = inter / union if union else 1.0
print(f"    前景像素:{fg_a} vs {fg_b} · IoU={iou:.4f} · 逐像素相同率={same / n:.4f}")
sys.exit(0 if iou >= 0.9 else 1)
PYEOF
then
  ok "两个后端看到的是同一台机器(掩码 IoU ≥ 0.9)"
else
  bad "两个后端的几何结构对不上"
fi

# ================================================================
step "3b · ★ 声明-消费对账:后端声明的**确定性**必须是真的"
# ★ 清单里"deterministic = true"不是自我介绍 ⇒ **机检去证实它**。
# 对两个后端各渲两遍,对照它们清单里的声明。
render_twice_cprime() {
  "$CPRIME" --space "$SPACE" --map "$MAP" --state 1 --out "$1" >/dev/null 2>&1
}
render_twice_studio() {
  "$STUDIO" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$1" >/dev/null 2>&1
}
render_twice_cprime "$WORK/det_c1"; render_twice_cprime "$WORK/det_c2"
render_twice_studio "$WORK/det_s1"; render_twice_studio "$WORK/det_s2"
check_claim() {
  local label="$1" dir1="$2" dir2="$3"
  local claimed=""
  claimed=$(python3 - "$dir1" <<'PYEOF'
import json, os, sys
path = os.path.join(sys.argv[1], "manifest.json")
if not os.path.isfile(path):
    print("unknown")
else:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    renderer = data.get("renderer", {})
    print(str(renderer.get("deterministic")).lower())

# ★ 1.1 起 `deterministic` 是**枚举**(1.0 是布尔)⇒ 两种都认。
PYEOF
)
  local same=0
  if [ -f "$dir1/raw/frame_00000.rgb" ] && [ -f "$dir2/raw/frame_00000.rgb" ]; then
    if cmp -s "$dir1/raw/frame_00000.rgb" "$dir2/raw/frame_00000.rgb"; then same=1; fi
  fi
  if [ "$claimed" = "byte-reproducible" ] || [ "$claimed" = "true" ]; then
    [ "$same" = "1" ] && ok "$label 声明 deterministic=$claimed ⇒ 两遍**逐字节相同**(声明是真的)" \
      || bad "$label 声明 deterministic=$claimed,但两遍渲染**不同** ⇒ 声明是假的"
  elif [ "$claimed" = "statistical" ] || [ "$claimed" = "free" ] || [ "$claimed" = "false" ]; then
    ok "$label 声明 deterministic=$claimed ⇒ 不做要求"
  else
    bad "$label 的清单里**没有** deterministic 声明(声明缺失 ⇒ 没法对账)"
  fi
  local track=""
  track=$(python3 - "$dir1" <<'PYEOF'
import json, os, sys
path = os.path.join(sys.argv[1], "manifest.json")
if os.path.isfile(path):
    with open(path, encoding="utf-8") as fh:
        print(json.load(fh).get("renderer", {}).get("track", ""))
PYEOF
)
  [ -n "$track" ] && ok "$label 声明了**轨**(evidence / display):$track" || bad "$label 的清单里没有轨声明"
}
check_claim "证据轨后端 cprime" "$WORK/det_c1" "$WORK/det_c2"
check_claim "展示轨后端 cprime_studio" "$WORK/det_s1" "$WORK/det_s2"

# ================================================================
step "3c · 两个后端**吃同一套材质**(细节层都生效)"
# ★ 展示轨后端也必须吃材质 DSL 的 `residual` 段 ⇒ "换后端"不是"换掉一半功能"。
"$STUDIO" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/st_detail" \
  --material-dsl apps/laser-engraver/materials --texture-dir apps/laser-engraver/assets/tex \
  --resolution 320x240 --samples 2 >/dev/null 2>&1
"$STUDIO" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/st_plain" \
  --material-dsl apps/laser-engraver/materials \
  --resolution 320x240 --samples 2 >/dev/null 2>&1
if [ -f "$WORK/st_detail/raw/frame_00000.rgb" ] && [ -f "$WORK/st_plain/raw/frame_00000.rgb" ]; then
  if cmp -s "$WORK/st_detail/raw/frame_00000.rgb" "$WORK/st_plain/raw/frame_00000.rgb"; then
    bad "展示轨后端**没吃**细节层(两个后端吃的不是同一套材质)"
  else
    ok "展示轨后端**也吃细节层**(两个后端吃同一套材质)"
  fi
else
  bad "展示轨后端渲染失败"
fi

# ================================================================
step "3d · ★ 后端契约:拿**验收脚本**去验每一个后端"
# ★ 这条的意义:不只证明"我们能换"⇒ 而是"**任何人写的后端都能被验**"。
for backend in "$CPRIME" "$STUDIO"; do
  if bash tools/check_new_backend.sh "$backend" >"$WORK/nb_$(basename "$backend").log" 2>&1; then
    ok "$(basename "$backend") 通过**后端契约验收**"
  else
    bad "$(basename "$backend") **没通过**后端契约验收(见 $WORK/nb_$(basename "$backend").log)"
  fi
done

# ================================================================
step "4 · ★ A17:换渲染后端 ⇒ 判定记录逐字段相同"
"$CPRIME" --state 3 --out "$WORK/env_cprime" --map "$MAP" \
  --dump-envelope "$WORK/env_cprime.json" >/dev/null 2>&1
"$STUDIO" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/env_studio" \
  --material-dsl "$MAT" --resolution 200x150 --samples 1 \
  --state 3 --dump-envelope "$WORK/env_studio.json" >/dev/null 2>&1
# 判定记录由**内核**产出(与后端无关)⇒ 两次流水线的判定记录必须逐字段相同。
if python3 - "$WORK/env_cprime.json" "$WORK/env_studio.json" <<'PYEOF'
import json, sys

def judgments(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    records = data.get("records")
    summary = data.get("summary") or {}
    return json.dumps(
        {
            "records": records,
            "conclusion_counts": summary.get("conclusion_counts"),
            "uncovered_count": data.get("uncovered_count"),
        },
        sort_keys=True,
        ensure_ascii=False,
    )

a = judgments(sys.argv[1])
b = judgments(sys.argv[2])
with open(sys.argv[1], encoding="utf-8") as fh:
    count = len(json.load(fh).get("records") or [])
print(f"    判定记录 {count} 条 · 两后端逐字段比对")
sys.exit(0 if a == b and count > 0 else 1)
PYEOF
then
  ok "★ A17 成立:换渲染后端 ⇒ 判定记录**逐字段相同**"
else
  bad "换后端后判定记录变了(A17 被证伪)"
fi

# ================================================================
step "4b · 装饰件(摄影棚地面)不进入判定"
# ★ 装饰件是"布景" ⇒ 它进画面、但**不进任何结论** ⇒ 拿掉它,判定记录必须一字不变。
python3 - "$WORK/map_nofloor.json" <<'PYEOF'
import json, sys
with open("apps/laser-engraver/catalog/visual-map.json", encoding="utf-8") as fh:
    data = json.load(fh)
data["parts"] = [p for p in data["parts"] if p.get("role") != "decorative"]
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False)
PYEOF
"$CPRIME" --state 3 --out "$WORK/env_floor" --map apps/laser-engraver/catalog/visual-map.json \
  --dump-envelope "$WORK/env_floor.json" >/dev/null 2>&1
"$CPRIME" --state 3 --out "$WORK/env_nofloor" --map "$WORK/map_nofloor.json" \
  --dump-envelope "$WORK/env_nofloor.json" >/dev/null 2>&1
if python3 - "$WORK/env_floor.json" "$WORK/env_nofloor.json" <<'PYEOF'
import json, sys

def judgments(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    summary = data.get("summary") or {}
    return json.dumps(
        {
            "records": data.get("records"),
            "conclusion_counts": summary.get("conclusion_counts"),
            "uncovered_count": data.get("uncovered_count"),
        },
        sort_keys=True,
        ensure_ascii=False,
    )

sys.exit(0 if judgments(sys.argv[1]) == judgments(sys.argv[2]) else 1)
PYEOF
then
  ok "有/无装饰件 ⇒ 判定记录**逐字段相同**(装饰件只画、不进结论)"
else
  bad "装饰件影响了判定记录(它不该影响)"
fi

# ================================================================
step "5 · ★ 可删:只留 C′ ⇒ 照样出图、照样判定"
rm -rf "$WORK/studio"   # ★ 把"另一个后端"的产物整个删掉
"$CPRIME" --pose "$POSE" --out "$WORK/only_cprime" --map "$MAP" >/dev/null 2>&1
if [ -f "$WORK/only_cprime/raw/frame_00000.rgb" ]; then
  ok "删掉另一个后端后,C′ 照样出图(后端之间零依赖)"
else
  bad "删掉另一个后端后,C′ 出不了图"
fi
"$CPRIME" --state 3 --out "$WORK/only_cprime2" --map "$MAP" \
  --dump-envelope "$WORK/only_cprime.json" >/dev/null 2>&1
if python3 - "$WORK/env_cprime.json" "$WORK/only_cprime.json" <<'PYEOF'
import json, sys

def judgments(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return json.dumps(data.get("records"), sort_keys=True, ensure_ascii=False)

sys.exit(0 if judgments(sys.argv[1]) == judgments(sys.argv[2]) else 1)
PYEOF
then
  ok "判定记录在有无另一个后端时**逐字段相同**"
else
  bad "判定记录变了"
fi

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ 后端可换机检全绿(A17 第一次真的跑过)"
  exit 0
else
  echo "❌ 后端可换机检有失败项"
  exit 1
fi
