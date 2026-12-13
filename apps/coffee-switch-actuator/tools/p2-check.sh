#!/usr/bin/env bash
# p2-check.sh —— P2-coffee · 咖啡机拨动器投影化 机检验收(goal-orchestration §2 纪律四)
#
# 验什么(全部通过才绿;任何一步红 ⇒ 退出码 1):
#   [1] F_cad(cs-cad-projection,Rust)构建成功(零第三方依赖:std + simspace-kernel 路径依赖)
#   [2] F_cad --selftest:内置负向测试(坏量纲/无量纲/负尺寸/出处不一致/缺 geom_note ⇒ 红)
#   [3] F_cad --check-only:空间定义 geom_* 机检(量纲 "m" · >0 · source 全局一致 · note 在)
#   [4] F_cad 全量投影 → artifacts/coffee-switch-actuator/(cad-report.json + sizes.csv,带 canonical 出处)
#   [5] 出处哈希逐字节可复现:换个输出目录再投影一次,两份报告逐字节相同(报告无墙钟 ⇒ 可复现)
#   [6] F_render 机检:visual_audit(14 条判据)全过
#   [7] F_render 出帧:cprime_raster --space cs-actuator.json --map visual-map.json 出帧
#   [8] 帧逐字节可复现:渲两遍,raw RGB + 掩码 + manifest 逐字节相同
#   [9] 判定链只读佐证:cs-v1 行为未进内核(外部算式口径)⇒ 本投影不跑内核、
#       不写 Space/Run(脚本只写 artifacts/;若 Space 文件 mtime 变化即红)
#   [10] docs/design/selfcheck.py 全绿(编排稿三件套之一)
#
# 用法: bash apps/coffee-switch-actuator/tools/p2-check.sh   (仓库根目录或任意目录均可)

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
APP="$ROOT/apps/coffee-switch-actuator"
SPACE="$APP/space/cs-actuator.json"
MAP="$APP/catalog/visual-map.json"
OUT="$ROOT/artifacts/coffee-switch-actuator"
CRATE="$APP/tools/cs-cad-projection"
CAD="$ROOT/kernel-rs/target/release/cs-cad-projection"
RASTER="$ROOT/kernel-rs/target/release/cprime_raster"
AUDIT="$ROOT/kernel-rs/target/release/visual_audit"

export PATH="$HOME/.cargo/bin:$PATH"
fails=0
step() { printf '\n== [%s] %s\n' "$1" "$2"; }
ok() { printf '   ✓ %s\n' "$*"; }
bad() { printf '   ✗ %s\n' "$*"; fails=$((fails + 1)); }

SPACE_MTIME_BEFORE=$(stat -c %Y "$SPACE" 2>/dev/null || stat -f %m "$SPACE")

step 1 "F_cad 构建(cargo build --release)"
if (cd "$CRATE" && cargo build --release >/dev/null 2>&1) && [[ -x "$CAD" ]]; then
  ok "cs-cad-projection 构建成功 → $CAD"
else
  bad "构建失败"; exit 1
fi

step 2 "F_cad --selftest(负向测试)"
if "$CAD" --space "$SPACE" --selftest; then
  ok "selftest 全过"
else
  bad "selftest 有红"
fi

step 3 "F_cad --check-only(geom_* 机检,只算不写)"
if "$CAD" --space "$SPACE" --check-only | tail -1 | grep -q "全绿"; then
  ok "check-only 全绿"
else
  bad "check-only 有红项"
fi

step 4 "F_cad 全量投影 → artifacts/coffee-switch-actuator/"
if "$CAD" --space "$SPACE" --out "$OUT" >/dev/null \
  && [[ -s "$OUT/cad-report.json" && -s "$OUT/sizes.csv" ]]; then
  ok "cad-report.json + sizes.csv 落盘(带 canonical 出处)"
else
  bad "投影产物缺失"
fi

step 5 "出处哈希与报告逐字节可复现(独立输出目录再投影一遍)"
TMP_OUT="$(mktemp -d)"
if "$CAD" --space "$SPACE" --out "$TMP_OUT" >/dev/null \
  && cmp -s "$OUT/cad-report.json" "$TMP_OUT/cad-report.json"; then
  HASH=$(python3 -c "import json;print(json.load(open('$OUT/cad-report.json'))['provenance']['definition_canonical_sha256'])")
  if [[ "$HASH" =~ ^[0-9a-f]{64}$ ]]; then
    ok "两份报告逐字节相同;definition_canonical_sha256 = $HASH(64 hex;canonical.rs 同口径)"
  else
    bad "出处哈希不是 64 hex:$HASH"
  fi
else
  bad "两次投影结果不一致(报告不可复现)"
fi
rm -rf "$TMP_OUT"

step 6 "F_render 机检:visual_audit(14 判据)"
if AUDIT_OUT=$("$AUDIT" --space "$SPACE" --map "$MAP" 2>&1) && echo "$AUDIT_OUT" | grep -q "通过 14 / 14"; then
  ok "visual_audit 14/14 PASS"
else
  echo "$AUDIT_OUT" | tail -20
  bad "visual_audit 未全过"
fi

step 6a "装配产物重出(mesh-export:挂接树求值 + assembly.* + manifest)"
MESH="$ROOT/kernel-rs/target/release/mesh-export"
if [[ -x "$MESH" ]] && "$MESH" --space "$SPACE" --out "$OUT/mesh" --map "$MAP" --assembly-out "$OUT" >/dev/null 2>&1 \
  && [[ -s "$OUT/mesh/manifest.json" && -s "$OUT/assembly.obj" ]]; then
  ok "assembly.obj/.mtl/.ply + mesh/manifest.json 重出(挂接树 world 复合)"
else
  bad "mesh-export 重出失败(缺二进制先 cd tools/mesh-export && cargo build --release,或求值报错)"
fi

step 6b "悬浮度对账(P5 · 挂接树逐边贴合,与引擎 N8b 同口径)"
if python3 - "$ROOT" <<'PY'
import json,sys,os
root=sys.argv[1]
space=json.load(open(root+'/apps/coffee-switch-actuator/space/cs-actuator.json'))
man=json.load(open(root+'/artifacts/coffee-switch-actuator/mesh/manifest.json'))['assembly']
rows={r['member_id']:r for r in man['rows']}
fails=[];n_edge=0
# (1) 引擎输出的树行:逐边贴合(局部系 flush:|offset沿轴| − 子半 − 父半 == 声明值)
for r in man['rows']:
    t=r.get('tree')
    if not t: continue
    parent=rows.get(t['parent'])
    if not parent: fails.append(f"{r['member_id']}:父件 {t['parent']} 不在装配行里"); continue
    if t['frame'].startswith('flush'):
        n_edge+=1
        decl=float(t['frame'].split(':')[-1]) if ':' in t['frame'] else 0.0
        axis=t['frame'].split('+')[1][0] if '+' in t['frame'] else 'z'
        k={'x':0,'y':1,'z':2}[axis]
        gap_local=abs(t['offset_mm'][k])-r['size_mm'][k]/2-parent['size_mm'][k]/2
        if abs(gap_local-decl)>1e-6:
            fails.append(f"{r['member_id']}:局部 flush 间隙 {gap_local:.4f} mm ≠ 声明 {decl} mm ⇒ 悬空")
    else:
        n_edge+=1
        # mount 边:世界系包络盒距必须 == 0(装入/贴合/触靠)
        a=[(r['resolved_bbox_mm'][k]+r['resolved_bbox_mm'][k+3])/2 for k in range(3)]
        d=0.0
        for kk in range(3):
            a0,a1=r['resolved_bbox_mm'][kk],r['resolved_bbox_mm'][kk+3]
            b0,b1=parent['resolved_bbox_mm'][kk],parent['resolved_bbox_mm'][kk+3]
            gap=max(a0-b1,b0-a1,0.0); d+=gap*gap
        if d**0.5>1e-6:
            fails.append(f"{r['member_id']}:与父件 {t['parent']} 世界包络盒距 {d**0.5:.2f} mm > 0 ⇒ 悬空")
    # 复合对账:解析中心 == world_center(N8c 同口径)
    c=[(r['resolved_bbox_mm'][k]+r['resolved_bbox_mm'][k+3])/2 for k in range(3)]
    if max(abs(x-y) for x,y in zip(c,t['world_center_mm']))>1e-6:
        fails.append(f"{r['member_id']}:解析中心 != 复合 world_center")
# (2) 声明覆盖:除根外每个成员都必须有 placement;根唯一
declared={m['id']:m['attrs'].get('geometry.placement',{}).get('value') for m in space['members']}
roots=[mid for mid,v in declared.items() if not v]
if len(roots)!=1: fails.append(f"根必须唯一,实际 {roots}")
for mid,v in declared.items():
    if mid in roots: continue
    if not v: fails.append(f"成员 {mid} 缺 geometry.placement(非根必须挂接)")
    elif v['parent'] not in declared: fails.append(f"成员 {mid}:parent {v['parent']} 不存在")
# (3) N7 fits 段成员级包含对账继续成立(世界系)
for fit in man.get('uncovered',[]):
    if 'N7' in fit: fails.append(f"N7 uncovered 残留:{fit}")
if fails:
    print("   ✗ 逐边贴合对账:"); [print("     -",f) for f in fails]; sys.exit(1)
print(f"   ✓ 树边 {n_edge} 条(flush 间隙==声明值 · mount 盒距==0 · 复合 world==解析中心)· 根 {roots} · 声明覆盖 {len(declared)} 成员 · N7 uncovered 空")
PY
then ok "逐边贴合对账:挂接树各边间隙==声明值,无悬空,根唯一"
else bad "逐边贴合对账有红(见上)"
fi

step 7 "F_render 出帧:cprime_raster(空间定义 + 映射表)"
RENDER_TMP="$(mktemp -d)"
if "$RASTER" --space "$SPACE" --map "$MAP" --out "$RENDER_TMP" --shadow on >/dev/null 2>&1 \
  && [[ -s "$RENDER_TMP/manifest.json" ]] && ls "$RENDER_TMP"/raw/frame_*.rgb >/dev/null 2>&1; then
  ok "出帧成功(manifest + raw RGB/掩码);正式产物在 $OUT/render(见 step 8 复现校验)"
else
  bad "出帧失败"
fi

step 8 "帧逐字节可复现(渲两遍逐字节比对)"
RENDER_TMP2="$(mktemp -d)"
if "$RASTER" --space "$SPACE" --map "$MAP" --out "$RENDER_TMP2" --shadow on >/dev/null 2>&1 \
  && diff -r "$RENDER_TMP" "$RENDER_TMP2" >/dev/null 2>&1; then
  ok "两遍渲染逐字节相同(deterministic · evidence 轨)"
  # 正式产物目录与机检产物一致性
  if [[ -s "$OUT/render/manifest.json" ]] && diff -r "$OUT/render" "$RENDER_TMP" >/dev/null 2>&1; then
    ok "artifacts/coffee-switch-actuator/render 与机检产物一致"
  else
    bad "$OUT/render 与机检产物不一致(需重出正式帧)"
  fi
else
  bad "两遍渲染不一致(不可复现)"
fi
rm -rf "$RENDER_TMP" "$RENDER_TMP2"

step 9 "投影只读佐证:Space 文件零写入"
SPACE_MTIME_AFTER=$(stat -c %Y "$SPACE" 2>/dev/null || stat -f %m "$SPACE")
if [[ "$SPACE_MTIME_BEFORE" == "$SPACE_MTIME_AFTER" ]]; then
  ok "Space 定义 mtime 未变(本脚本零写 Space/Run;cs-v1 外部算式口径 ⇒ 判定链不经过投影)"
else
  bad "Space 定义被改动(mtime 变化)"
fi

step 10 "docs/design/selfcheck.py 全绿"
if (cd "$ROOT" && python3 docs/design/selfcheck.py >/tmp/p2-selfcheck.log 2>&1); then
  ok "selfcheck 全绿(尾行:$(tail -1 /tmp/p2-selfcheck.log))"
else
  tail -5 /tmp/p2-selfcheck.log
  bad "selfcheck 有红"
fi

printf '\n===== p2-check:%s(红项 %d)=====\n' \
  "$( [[ $fails -eq 0 ]] && echo '全绿' || echo '有红' )" "$fails"
exit $fails
