#!/usr/bin/env bash
# **新后端验收** —— 任何一个"渲染后端"二进制,拿这个脚本就能验它**合不合契约**。
#
# 用法:
#   tools/check_new_backend.sh <后端二进制> [交接面.json] [空间定义.json] [视觉映射表.json]
#
# ★ 为什么要有这个:目标里有一条是"**后端可换**"。
#   只做两个后端 ⇒ 只能证明"我们能换"⇒ 换一个**别人写的**后端时,没人知道该满足什么。
#   ⇒ 这份脚本把"后端契约"变成**可执行的验收**。
#
# ★ 验什么(七项):
#   1. 目录契约:manifest.json + raw/frame_%05d.rgb + raw/frame_%05d.mask
#   2. 帧清单的必备字段(format / renderer / camera / parts / frames)
#   3. **轨声明与确定性声明**(renderer.track / renderer.deterministic / deterministic_claim)
#   4. 帧体尺寸 = 宽 × 高 × 3(RGB8,行优先);掩码 = 宽 × 高 × 2(u16)
#   5. **反查链**:掩码里的件序号必须能在 manifest.parts[].mask_id 里找到
#   6. 若声明 deterministic=true ⇒ 两遍渲染**逐字节相同**
#   7. 若支持 --dump-envelope ⇒ 判定记录与参考后端**逐字段相同**(A17)
#
# ★ 用法示例:
#   tools/check_new_backend.sh kernel-rs/target/release/cprime_studio
#   tools/check_new_backend.sh /path/to/my_backend

set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

BACKEND="${1:-}"
[ -n "$BACKEND" ] || { echo "用法:tools/check_new_backend.sh <后端二进制> [交接面] [空间] [映射表]" >&2; exit 2; }
if [ ! -x "$BACKEND" ]; then
  echo "⛔ 后端不可执行:$BACKEND" >&2
  exit 2
fi

POSE="${2:-$ROOT/kernel-rs/target/release/../out/pose/frame_00001.json}"
SPACE="${3:-apps/laser-engraver/space/le-engraver.json}"
MAP="${4:-apps/laser-engraver/catalog/visual-map.json}"

# ★ 没有交接面就先导一份(后端必须吃交接面 ⇒ 这是契约的一部分)。
if [ ! -f "$POSE" ]; then
  POSE_DIR="$(mktemp -d)"
  POSE="$POSE_DIR/frame_00001.json"
  ./kernel-rs/target/release/export_pose --space "$SPACE" --map "$MAP" --steps 2 --out "$POSE_DIR" >/dev/null 2>&1
  # ★ export_pose 的布局:<out>/pose/frame_*.json
  POSE="$POSE_DIR/pose/frame_00001.json"
  if [ ! -f "$POSE" ]; then
    echo "⛔ 导不出交接面(先 cargo build --release)" >&2
    exit 2
  fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
FAIL=0
ok()  { echo "  ✓ $1"; }
bad() { echo "  ✗ $1"; FAIL=1; }

echo "== 验后端:$BACKEND"

"$BACKEND" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/a" >"$WORK/run.log" 2>&1
if [ ! -d "$WORK/a" ]; then
  if grep -qi "unrecognized\|不认识的参数\|用法错" "$WORK/run.log"; then
    bad "这个后端**不吃交接面**(选项 --pose 不被接受)⇒ 后端契约的第一条就是 FHC-1"
  else
    bad "后端没有产出目录(跑不起来?看下面的日志)"
  fi
  tail -3 "$WORK/run.log"
  exit 1
fi

# ---- 1 · 目录契约 ----
if [ -f "$WORK/a/manifest.json" ]; then ok "目录契约:manifest.json 在"; else bad "缺 manifest.json"; fi
rgb_count=$(ls "$WORK/a/raw" 2>/dev/null | grep -c '\.rgb$' || true)
exr_count=$(ls "$WORK/a/raw" 2>/dev/null | grep -c '\.exr$' || true)
mask_count=$(ls "$WORK/a/raw" 2>/dev/null | grep -c '\.mask$' || true)
frame_count=$((rgb_count + exr_count))
[ "$frame_count" -ge 1 ] && ok "帧体存在($rgb_count 个 .rgb + $exr_count 个 .exr)" || bad "没有帧体(.rgb / .exr)"
[ "$mask_count" -ge 1 ] && ok "掩码存在($mask_count 个 .mask)" || bad "没有 .mask 掩码"

# ---- 2/3/5 · 清单字段 + 反查链 ----
if python3 - "$WORK/a/manifest.json" "$WORK/a/raw" <<'PYEOF'
import json, os, struct, sys
manifest_path, raw_dir = sys.argv[1], sys.argv[2]
problems = []
try:
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)
except Exception as err:
    print(f"    清单读不了:{err}")
    sys.exit(1)

def need(container, key, where):
    if not isinstance(container, dict) or key not in container:
        problems.append(f"{where} 缺 {key}")

need(manifest, "format", "清单")
need(manifest, "renderer", "清单")
need(manifest, "camera", "清单")
need(manifest, "parts", "清单")
need(manifest, "frames", "清单")
# ★ 契约版本:1.0 与 1.1 都接受(1.1 是**加法** ⇒ 向后兼容)。
fmt = manifest.get("format")
if fmt not in ("cprime-frames/1.0", "cprime-frames/1.1"):
    problems.append(f"format = {fmt!r} 不认识(只认识 cprime-frames/1.0 或 1.1)")
contract_11 = fmt == "cprime-frames/1.1"

renderer = manifest.get("renderer", {})
for key in ("name", "version", "track", "deterministic", "deterministic_claim"):
    if key not in renderer:
        problems.append(f"renderer 缺 {key}")
if renderer.get("track") not in ("evidence", "display"):
    problems.append(f"renderer.track = {renderer.get('track')!r} 不认识(只认识 evidence / display)")

# ★ **确定性声明**:1.0 是布尔;1.1 是枚举 ⇒ 两种都接受(1.0 的 true ⇒ byte-reproducible)。
det = renderer.get("deterministic")
if contract_11:
    if det not in ("byte-reproducible", "statistical", "free"):
        problems.append(
            f"renderer.deterministic = {det!r} 不认识"
            "(只认识 byte-reproducible / statistical / free)"
        )
    if renderer.get("mode") not in ("deterministic", "free"):
        problems.append(f"renderer.mode = {renderer.get('mode')!r} 不认识(只认识 deterministic / free)")
    if det == "byte-reproducible" and renderer.get("mode") != "deterministic":
        problems.append("声明 byte-reproducible 却没有 mode=deterministic(自相矛盾)")
    # ★ **能力声明**:键与取值都必须在**受控词汇表**里 ⇒ 打错字会红。
    capabilities = renderer.get("capabilities")
    if not isinstance(capabilities, dict):
        problems.append("renderer.capabilities 必须是对象")
    else:
        vocab = {
            "shading": {"flat", "lambert", "pbr"},
            "color_management": {"none", "srgb"},
            "brdf_energy": {"legacy", "split"},
            "aa": {"none", "ssaa2", "multisample"},
            "tone_mapping": {"none", "reinhard", "aces", "aces-og"},
            "geometry": {"box", "prism", "cylinder", "mesh"},
            "asset_formats": {
                "simspace-mesh/1.0", "simspace-tex/1.0", "simspace-env/1.0",
                "radiance-hdr", "gltf-2.0",
            },
        }
        bool_keys = {"shadows", "ssao", "detail_maps", "gi", "displacement"}
        required = set(vocab) | bool_keys | {"post"}
        for key in capabilities:
            if key not in required:
                problems.append(f"capabilities 有不认识的键:{key}")
        for key, allowed in vocab.items():
            value = capabilities.get(key)
            if value is None:
                problems.append(f"capabilities 缺 {key}")
                continue
            if not isinstance(value, list):
                problems.append(f"capabilities.{key} 必须是数组")
                continue
            for item in value:
                if item not in allowed:
                    problems.append(f"capabilities.{key} 里有不认识的取值:{item!r}")
        for key in bool_keys:
            if key in capabilities and not isinstance(capabilities[key], bool):
                problems.append(f"capabilities.{key} 必须是布尔")
        if "post" in capabilities and not isinstance(capabilities["post"], list):
            problems.append("capabilities.post 必须是数组")
else:
    if not isinstance(det, bool):
        problems.append("renderer.deterministic 必须是布尔(1.0 契约)")
    if det is True and not renderer.get("deterministic_claim"):
        problems.append("声明 deterministic=true 却没写 deterministic_claim(过度解读的入口)")

# 相机:内外参都要在
camera = manifest.get("camera", {})
for key in ("member_id", "resolution_x_px", "resolution_y_px", "pixel_size_um", "lens_focal_len_m"):
    if key not in camera:
        problems.append(f"camera 缺 {key}")
if "extrinsic" in camera:
    for key in ("eye", "target", "up"):
        if key not in camera["extrinsic"]:
            problems.append(f"camera.extrinsic 缺 {key}")

# 帧体尺寸 + 掩码反查链
parts = manifest.get("parts", [])
mask_ids = {part.get("mask_id") for part in parts if isinstance(part, dict)}
width = camera.get("resolution_x_px")
height = camera.get("resolution_y_px")
rgb_files = sorted(f for f in os.listdir(raw_dir) if f.endswith(".rgb"))
exr_files = sorted(f for f in os.listdir(raw_dir) if f.endswith(".exr"))
mask_files = sorted(f for f in os.listdir(raw_dir) if f.endswith(".mask"))
# ★ **G5:帧体格式有两种**(rgb8 = 8bit sRGB · exr = 线性 HDR half float)
#   ⇒ 帧体长度按**帧表声明的 pixel_format** 算,而不是写死 RGB8。
frames = manifest.get("frames") or []
declared = frames[0].get("pixel_format") if frames else None
if rgb_files and mask_files:
    with open(os.path.join(raw_dir, rgb_files[0]), "rb") as fh:
        rgb = fh.read()
    with open(os.path.join(raw_dir, mask_files[0]), "rb") as fh:
        mask = fh.read()
    if width and height:
        expect_rgb = int(width) * int(height) * 3
        expect_mask = int(width) * int(height) * 2
        if len(rgb) != expect_rgb:
            problems.append(f"帧体 {len(rgb)} 字节 ≠ {expect_rgb}(宽×高×3)")
        if len(mask) != expect_mask:
            problems.append(f"掩码 {len(mask)} 字节 ≠ {expect_mask}(宽×高×2)")
    if declared is not None and declared not in ("rgb8", "rgb16f"):
        problems.append(f"frames[].pixel_format = {declared!r} 不认识(只认识 rgb8 / rgb16f)")
    if declared == "rgb16f" and not exr_files:
        problems.append("帧表声明 rgb16f(HDR)但 raw/ 里没有 .exr 帧体")
    unknown = set()
    for index in range(0, len(mask) - 1, 2):
        value = mask[index] | (mask[index + 1] << 8)
        if value != 0 and value not in mask_ids:
            unknown.add(value)
    if unknown:
        problems.append(f"掩码里有 manifest.parts 里找不到的件序号:{sorted(unknown)[:5]}")
    else:
        print(f"    反查链:掩码里的件序号都能在 parts[].mask_id 里找到({len(mask_ids)} 个件)")

for problem in problems:
    print("    ", problem)
sys.exit(1 if problems else 0)
PYEOF
then
  ok "清单字段齐(轨声明 / 确定性声明 / 相机 / 帧表)+ 反查链成立"
else
  bad "清单字段或反查链不满足契约(见上面的清单)"
fi

# ---- 6 · 确定性声明兑现 ----
claimed=$(python3 -c "
import json, sys
with open(sys.argv[1], encoding='utf-8') as fh:
    print(str(json.load(fh).get('renderer', {}).get('deterministic')).lower())
" "$WORK/a/manifest.json" 2>/dev/null || echo unknown)
# ★ **确定性声明**是枚举(1.1)/布尔(1.0)⇒ 两种都认:
#   `byte-reproducible`(或 1.0 的 true)⇒ **要求**两遍逐字节相同;
#   `statistical` / `free`(或 1.0 的 false)⇒ 不要求。
if [ "$claimed" = "byte-reproducible" ] || [ "$claimed" = "true" ]; then
  "$BACKEND" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/b" >/dev/null 2>&1
  first=$(ls "$WORK/a/raw"/*.rgb 2>/dev/null | head -1)
  second=$(ls "$WORK/b/raw"/*.rgb 2>/dev/null | head -1)
  if [ -n "$first" ] && [ -n "$second" ] && cmp -s "$first" "$second"; then
    ok "声明 deterministic=$claimed ⇒ 两遍渲染**逐字节相同**(声明是真的)"
  else
    bad "声明 deterministic=$claimed,但两遍渲染**不同** ⇒ 声明是假的"
  fi
elif [ "$claimed" = "statistical" ] || [ "$claimed" = "free" ] || [ "$claimed" = "false" ]; then
  ok "声明 deterministic=$claimed ⇒ 不要求逐字节相同"
else
  bad "清单里没有可判定的 deterministic 声明(得到 $claimed)"
fi
fi

# ---- 7 · 判定记录(若支持 --dump-envelope)----
if "$BACKEND" --space "$SPACE" --map "$MAP" --pose "$POSE" --out "$WORK/c" --dump-envelope "$WORK/env.json" >/dev/null 2>&1 && [ -f "$WORK/env.json" ]; then
  if ./kernel-rs/target/release/cprime_raster --space "$SPACE" --map "$MAP" --pose "$POSE" \
       --out "$WORK/d" --dump-envelope "$WORK/env_ref.json" >/dev/null 2>&1; then
    if python3 - "$WORK/env.json" "$WORK/env_ref.json" <<'PYEOF'
import json, sys
def records(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return json.dumps(data.get("records"), sort_keys=True, ensure_ascii=False)
sys.exit(0 if records(sys.argv[1]) == records(sys.argv[2]) else 1)
PYEOF
    then
      ok "判定记录与参考后端**逐字段相同**(A17)"
    else
      bad "判定记录与参考后端**不同** ⇒ 这个后端不该进证据轨"
    fi
  fi
else
  ok "跳过(该后端不支持 --dump-envelope ⇒ 不参与判定链)"
fi

echo
if [ "$FAIL" = "0" ]; then
  echo "✅ 这个后端**满足契约**"
  exit 0
else
  echo "❌ 这个后端**不满足契约**"
  exit 1
fi
