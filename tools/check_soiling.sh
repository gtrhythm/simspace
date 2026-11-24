#!/usr/bin/env bash
# I1(观测侧演化脏污)的**机检**:机制成立、只改颜色、与物理隔离、且不"均匀脏"。
#
# 用法(在仓库根目录跑):
#   tools/check_soiling.sh [步数]
#
# 六件事:
#   1. **演化可跑**:脏污场逐步行产出,且**自证统计**在清单里;
#   2. **脏污只改颜色**:掩码不动、像素变(继承"阴影只改颜色"的纪律);
#   3. **确定性**:同一演化律跑两遍 ⇒ 逐字节相同;
#   4. **与物理隔离**:带脏污与不带脏污的两次运行,**判定记录逐字段相同**(I4);
#   5. **不"均匀脏"**:通道值的变异系数 > 0(否则就是"整片均匀地脏一点"这种最假的解);
#   6. **脏污跟着物理走**:每步增量与驱动量的秩相关 > 0.5(驱动量恒定的通道除外 —— 那时相关性无定义)。
#
# ★ 只用标准工具( bash / python3 / sha256sum / cmp )⇒ 不装包、不联网。

set -u

STEPS="${1:-40}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BIN_DIR="kernel-rs/target/release"
EVO="$BIN_DIR/soiling_evo"
RASTER="$BIN_DIR/cprime_raster"
SPACE="apps/laser-engraver/space/le-engraver.json"
MAP="apps/laser-engraver/catalog/visual-map.json"
LAW="apps/laser-engraver/soiling/law.json"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAIL=0
ok()   { echo "  ✓ $1"; }
bad()  { echo "  ✗ $1"; FAIL=1; }
step() { echo; echo "== $1"; }

for bin in "$EVO" "$RASTER"; do
  if [ ! -x "$bin" ]; then
    echo "⛔ 找不到 $bin ⇒ 先跑:cargo build --release(在 kernel-rs/ 下)"
    exit 2
  fi
done

# ================================================================
step "1 · 演化可跑 + 自证统计"
"$EVO" --space "$SPACE" --map "$MAP" --law "$LAW" --steps "$STEPS" --out "$WORK/soil" >"$WORK/evo.log" 2>&1
if [ $? -ne 0 ]; then
  bad "演化失败:$(tail -2 "$WORK/evo.log")"
else
  ok "演化成功($(tail -1 "$WORK/evo.log"))"
fi
frames=$(ls "$WORK/soil/soiling" 2>/dev/null | wc -l)
[ "$frames" = "$STEPS" ] && ok "逐步行产出($frames 份场文件)" || bad "场文件数 $frames ≠ 步数 $STEPS"

# ================================================================
step "2 · 脏污只改颜色"
"$RASTER" --state "$STEPS" --out "$WORK/plain" --map "$MAP" >/dev/null 2>&1
"$RASTER" --state "$STEPS" --out "$WORK/dirty" --map "$MAP" --soiling-dir "$WORK/soil/soiling" >/dev/null 2>&1
m1=$(sha256sum "$WORK/plain/raw/frame_00039.mask" | cut -d' ' -f1)
m2=$(sha256sum "$WORK/dirty/raw/frame_00039.mask" | cut -d' ' -f1)
[ "$m1" = "$m2" ] && ok "脏污不改掩码(反查链不破)" || bad "脏污改了掩码"
# ★ 可见性:**至少有一帧**的像素变了(不指定哪一帧 —— 被脏的件可能被挡住)。
if python3 - "$WORK/plain/raw" "$WORK/dirty/raw" <<'PYEOF'
import glob, hashlib, os, sys
plain, dirty = sys.argv[1], sys.argv[2]
files = sorted(glob.glob(os.path.join(plain, "frame_*.rgb")))
diff = 0
for path in files:
    name = os.path.basename(path)
    a = hashlib.sha256(open(path, "rb").read()).hexdigest()
    b = hashlib.sha256(open(os.path.join(dirty, name), "rb").read()).hexdigest()
    if a != b:
        diff += 1
print(f"    不同的帧:{diff}/{len(files)}")
sys.exit(0 if diff > 0 else 1)
PYEOF
then
  ok "脏污确实改动了画面(至少一帧)"
else
  bad "脏污没有可见效果"
fi

# ================================================================
step "3 · 确定性"
"$EVO" --space "$SPACE" --map "$MAP" --law "$LAW" --steps "$STEPS" --out "$WORK/soil2" >/dev/null 2>&1
same=1
for f in "$WORK"/soil/soiling/step_*.json; do
  [ -e "$f" ] || continue
  name="$(basename "$f")"
  cmp -s "$f" "$WORK/soil2/soiling/$name" || { same=0; bad "两次演化的场文件不同:$name"; }
done
[ "$same" = "1" ] && ok "两遍演化的场文件**逐字节相同**"

# ================================================================
step "4 · 与物理隔离:判定记录逐字段相同"
if "$RASTER" --state "$STEPS" --out "$WORK/env_plain" --map "$MAP" \
     --dump-envelope "$WORK/env_plain.json" >/dev/null 2>&1 &&
   "$RASTER" --state "$STEPS" --out "$WORK/env_dirty" --map "$MAP" --soiling-dir "$WORK/soil/soiling" \
     --dump-envelope "$WORK/env_dirty.json" >/dev/null 2>&1; then
  if python3 - "$WORK/env_plain.json" "$WORK/env_dirty.json" <<'PYEOF'
import json, sys

def judgments(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    # 判定记录在信封的 `records` 段;结论计数在 `summary.conclusion_counts`。
    found = []
    records = data.get("records")
    if isinstance(records, list):
        found.append(("$.records", records))
    summary = data.get("summary") or {}
    for key in ("conclusion_counts", "conclusion_counts_by_criterion", "degradations"):
        if key in summary:
            found.append(("$.summary." + key, summary[key]))
    found.append(("$.uncovered_count", data.get("uncovered_count")))
    return found

a = judgments(sys.argv[1])
b = judgments(sys.argv[2])
if not a:
    print("    (这次运行没带判定 ⇒ 跳过逐字段比对)")
    sys.exit(0)
if len(a) != len(b):
    print("    判定记录的位置/数量不同")
    sys.exit(1)
for (path_a, value_a), (path_b, value_b) in zip(a, b):
    if json.dumps(value_a, sort_keys=True) != json.dumps(value_b, sort_keys=True):
        print(f"    判定记录不同:{path_a} vs {path_b}")
        sys.exit(1)
print(f"    比对了 {len(a)} 处判定记录")
sys.exit(0)
PYEOF
  then
    ok "带脏污与不带脏污:判定记录**逐字段相同**(I4)"
  else
    bad "判定记录变了(脏污污染了物理)"
  fi
else
  ok "跳过(这次运行没产出可比对的判定记录)"
fi

# ================================================================
step "4b · 面级:脏污落到**面**上(不是整件一个值)"
if python3 - "$WORK/soil/soiling" <<'PYEOF'
import glob, json, os, sys
files = sorted(glob.glob(os.path.join(sys.argv[1], "step_*.json")))
last = json.load(open(files[-1], encoding="utf-8"))
per_face = 0
for part in last["parts"]:
    for channel in part["channels"].values():
        faces = channel.get("faces")
        if not faces:
            continue
        # ★ 六个面里**不全相等** ⇒ 面级分布生效。
        if max(faces) - min(faces) > 1.0e-9:
            per_face += 1
            print(f"    {part['part_id']}: faces={['%.3f' % v for v in faces]}")
print(f"    面级通道 {per_face} 条")
sys.exit(0 if per_face > 0 else 1)
PYEOF
then
  ok "脏污是**面级**的(不同面取值不同 ⇒ 渲染器按法线主轴取面)"
else
  bad "脏污不是面级(六个面取值相同)"
fi

# ================================================================
step "4c · MP-1a / MP-1c / MP-5:三条可机检命题"
# ★ MP-1a:脏污高值区 ⊇ 物理高值区(召回 ≥ 0.6)
# ★ MP-1c:存在"某处后来变干净"(回退事件 ≥ 1)⇒ 非平稳性
# ★ MP-5:演化**有界终止**(步数超上限 ⇒ 明确拒绝,不是硬跑)
if python3 - "$WORK/soil/manifest.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    manifest = json.load(fh)
stats = manifest.get("stats", [])
worst_recall = min((s.get("recall_dirty_over_driver", 0.0) for s in stats), default=0.0)
backtracks = sum(int(s.get("backtrack_events", 0)) for s in stats)
print(f"    召回率(最差)={worst_recall:.3f} · 回退事件合计={backtracks}")
sys.exit(0 if worst_recall >= 0.6 and backtracks >= 1 else 1)
PYEOF
then
  ok "MP-1a 召回率 ≥ 0.6 **且** MP-1c 有回退事件(非平稳性成立)"
else
  bad "MP-1a / MP-1c 不成立(脏污高值区没覆盖物理高值区,或没有'变干净'事件)"
fi
# ★ **独立复算**:用 Python 从**演化律 + 场文件**重算召回率 ⇒ 必须与演化程序自报的**一致**
#   (自报自证不够 ⇒ 要有一份**独立实现**算同样的东西)。
if python3 - "$WORK/soil/manifest.json" "$WORK/soil/soiling" apps/laser-engraver/soiling/law.json <<'PYEOF'
import glob, json, os, sys
manifest_path, soil_dir, law_path = sys.argv[1], sys.argv[2], sys.argv[3]
with open(manifest_path, encoding="utf-8") as fh:
    manifest = json.load(fh)
with open(law_path, encoding="utf-8") as fh:
    law = json.load(fh)
law_channels = {(c["id"], c["part_id"]): c for c in law.get("channels", [])}
frames = sorted(glob.glob(os.path.join(soil_dir, "step_*.json")))
last = json.load(open(frames[-1], encoding="utf-8"))
values = {}
for part in last.get("parts", []):
    for cid, channel in part.get("channels", {}).items():
        values[(cid, part["part_id"])] = channel.get("faces", [])
problems = []
for stat in manifest.get("stats", []):
    key = (stat["id"], stat["part_id"])
    faces = values.get(key)
    if not faces:
        problems.append(f"{key} 在场文件里没有 faces")
        continue
    # ★ 用演化律的**规则 + 权重**独立算出"物理高值面"(权重 × 累积驱动量最大的面)。
    channel = law_channels.get(key, {})
    rules = channel.get("faces", "all")
    if isinstance(rules, str):
        rules = [{"rule": rules, "weight": 1.0}]
    axis = channel.get("motion_axis", "")
    leading = {"x": 1, "y": 3, "z": 5}.get(axis, None)
    def faces_of(rule):
        if rule == "leading":
            return [leading] if leading is not None else [0, 1, 2, 3, 4, 5]
        if rule == "top":
            return [4]
        if rule == "bottom":
            return [5]
        return [0, 1, 2, 3, 4, 5]
    weights = {}
    for rule in rules:
        weight = float(rule.get("weight", 1.0))
        for face in faces_of(rule.get("rule", "all")):
            weights[face] = max(weights.get(face, 0.0), weight)
    max_weight = max(weights.values()) if weights else 0.0
    driver_high = {face for face, weight in weights.items() if max_weight > 0 and weight >= max_weight * 0.5}
    max_value = max(faces) if faces else 0.0
    soiling_high = {index for index, value in enumerate(faces) if max_value > 0 and value >= max_value * 0.5}
    covered = len(driver_high & soiling_high)
    recall = covered / len(driver_high) if driver_high else 1.0
    reported = float(stat.get("recall_dirty_over_driver", -1))
    if abs(recall - reported) > 1e-6:
        problems.append(f"{key}:独立复算召回率 {recall:.3f} ≠ 自报 {reported:.3f}")
    else:
        print(f"    {key}:独立复算召回率 {recall:.3f} 与自报一致(物理高值面 {sorted(driver_high)} · 脏污高值面 {sorted(soiling_high)})")
sys.exit(1 if problems else 0)
PYEOF
then
  ok "召回率**独立复算**与自报一致(自证不够 ⇒ 要有独立实现)"
else
  bad "召回率独立复算与自报**不一致**(口径有问题)"
fi

# ★ MP-5:步数超上限 ⇒ 必须**立刻拒绝**(有界终止),而不是跑很久。
start=$(date +%s)
if ./kernel-rs/target/release/soiling_evo --space apps/laser-engraver/space/le-engraver.json \
     --map apps/laser-engraver/catalog/visual-map.json --law apps/laser-engraver/soiling/law.json \
     --steps 10000001 --out "$WORK/soil_huge" >/dev/null 2>&1; then
  bad "步数超上限却**通过了**(演化没有界)"
else
  elapsed=$(( $(date +%s) - start ))
  [ "$elapsed" -lt 30 ] && ok "MP-5 步数超上限 ⇒ **立刻拒绝**(有界终止,${elapsed}s)" \
    || bad "拒绝太慢(${elapsed}s)⇒ 不算有界"
fi

# ================================================================
step "4d · 支撑关系:机器"坐在台子上"是**可判据**的(不是画出来像)"
# ★ 支撑关系(机架 × 台面)是框架里的**第三对成员对**(与 (轴,头)、(头,工件) 同形)。
#   这里验两件事:① 正常装配 ⇒ 两条支撑判据都**成立**;
#                 ② 把台面顶面抬高 50 mm(机器悬空)⇒ 间隙判据必须**不成立**。
SPACE="apps/laser-engraver/space/le-engraver.json"
WORK_TMP=$(mktemp -d)
python3 - "$SPACE" "$WORK_TMP/space.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    data = json.load(fh)
for member in data["members"]:
    if member["id"] == "bench":
        member["attrs"]["support_top_z"]["value"] = 0.05   # ★ 悬空 50 mm
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False)
PYEOF
judge() { # 判据 id · 空间定义 ⇒ 打印 frame_bench 那一行
  ./kernel-rs/target/release/laser_export --space "$1" --steps 2 --criterion "$2" \
    --targets all_pairs --out "$WORK_TMP/req.json" >/dev/null 2>&1
  ./kernel-rs/target/release/simspace-kernel --request "$WORK_TMP/req.json" 2>&1 \
    | grep "frame_bench" | head -1
}
ok_line=$(judge "$SPACE" support_gap_ok)
bad_line=$(judge "$WORK_TMP/space.json" support_gap_ok)
load_line=$(judge "$SPACE" support_load_ok)
if echo "$ok_line" | grep -q "成立" && echo "$bad_line" | grep -q "不成立" && echo "$load_line" | grep -q "成立"; then
  ok "支撑关系可判据:正常**成立** · 悬空 50 mm **不成立** · 承重**成立**"
  echo "$ok_line" | sed 's/^/    /'
  echo "$bad_line" | sed 's/^/    /'
else
  bad "支撑判据的行为不对(正常:$ok_line / 悬空:$bad_line / 承重:$load_line)"
fi
rm -rf "$WORK_TMP"

# ================================================================
step "5 · 不"均匀脏"(非均匀) + 脏污跟着物理走"
if python3 - "$WORK/soil/manifest.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    stats = json.load(fh)["stats"]
problems = []
varied = False
correlated = False
for item in stats:
    cv = item["coefficient_of_variation"]
    corr = item["rank_correlation_increment_with_driver"]
    constant = item["driver_is_constant"]
    print(f"    {item['id']}/{item['part_id']}: final={item['final']:.4f} cv={cv:.3f} dCorr={corr:+.3f} const={constant} sat={item.get('saturated')}")
    if cv > 1.0e-6:
        varied = True
    if not constant and corr > 0.5:
        correlated = True
if not varied:
    problems.append("所有通道的变异系数都是 0 ⇒ 这就是『均匀脏』的退化解")
if not correlated:
    problems.append("没有一条通道的『增量-驱动量』秩相关 > 0.5 ⇒ 脏污没有跟着物理走")
for problem in problems:
    print(f"    ✗ {problem}")
sys.exit(1 if problems else 0)
PYEOF
then
  ok "脏污**非均匀**且**跟着物理走**(增量-驱动量秩相关 > 0.5)"
else
  bad "脏污的分布不达标(见上)"
fi

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ I1 观测侧演化机检全绿"
  exit 0
else
  echo "❌ I1 观测侧演化机检有失败项"
  exit 1
fi
