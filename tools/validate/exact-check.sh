#!/usr/bin/env bash
# 精确档门禁（M2）—— 同一棵声明树 ⇒ 解析 B-rep ⇒ STEP 出解析面。
#
# 判据:
#   E1 解析曲面 > 0（此前资产件全是"每三角一个平面"⇒ 解析面 = 0）
#   E2 逐件体积对账：精确档实体体积 == 声明解析体积（≤5%）⇒ 证明"同一个东西的解析表达"
#   E3 面数收益：精确档面数 < 面片档面数
#   回归：p3-check · registry · 外部验证(OCCT) · selfcheck
#
# 用法: bash tools/validate/exact-check.sh
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
cd "$ROOT"
PASS=0; FAIL=0
ok(){ echo "  ✓ $1"; PASS=$((PASS+1)); }
bad(){ echo "  ✗ $1"; FAIL=$((FAIL+1)); }
export PATH="$HOME/.cargo/bin:$PATH"

echo "== M2 · 精确档（解析 B-rep）=="
for app in telehand coffee-switch-actuator lab-thermal laser-engraver; do
  if [[ ! -f "artifacts/$app/csg-tree.json" ]]; then
    bad "$app: 无装配索引(csg-tree.json)"
    continue
  fi
  if ! python3 tools/validate/step_exact.py --app "$app" >/tmp/exact_$app.log 2>&1; then
    bad "$app: 精确档导出失败(见 /tmp/exact_$app.log)"
    continue
  fi
  ok "$app: 精确档已生成 artifacts/$app/assembly-exact.step"
  # ★ **LOD 链也要跟着网格走**：`step_exact` 会**重生成** assets/meshes/*.mesh.json（程序化生成）
  #   ⇒ 网格里的 `lods[]` 段**会被一起抹掉** ⇒ 渲染器没有 LOD 可选 ⇒ 远机位与 lod off **逐字节相同**
  #   ⇒ `check_render_quality` 的 13v 必红。⇒ 这里在重生成之后**立刻补回 LOD 链**。
  #   （只对渲染机检真正读到的 laser/bench 补 ⇒ 其余件的 LOD 是**未覆盖**，如实登记，不假装齐了。）
  if [[ "$app" == "laser-engraver" && -f "apps/$app/assets/meshes/bench.mesh.json" ]]; then
    if python3 tools/gen_mesh_lods.py "apps/$app/assets/meshes/bench.mesh.json" \
         >/tmp/lod_$app.log 2>&1; then
      ok "$app: LOD 链已补回(随网格重生成 ⇒ 不会被抹掉)"
    else
      bad "$app: LOD 链生成失败(见 /tmp/lod_$app.log)"
    fi
  fi
  # ★ **资产清单要跟着网格走**：精确档会**重生成** assets/meshes/*.mesh.json（程序化生成）
  #   ⇒ 清单里登记的 sha256 随即过期 ⇒ mesh-export 的"资产字节锁"就会报红
  #   （实测：bed.mesh.json 的哈希与清单对不上 ⇒ CAD 位姿/动态 CAD 两项机检变红）。
  #   ⇒ 这里**立刻重建清单**（日期固定 ⇒ 逐字节可复现）⇒ 清单永远与盘上的字节一致。
  if ! python3 tools/build_asset_manifest.py --app "apps/$app" --created 2026-11-21 \
       >/tmp/asset_manifest_$app.log 2>&1; then
    bad "$app: 资产清单重建失败(见 /tmp/asset_manifest_$app.log)"
  else
    ok "$app: 资产清单已刷新(哈希与盘上字节一致)"
  fi
done

echo
python3 tools/validate/check_exact_tier.py
EX=$?

echo
echo "== 回归 =="
if bash tools/mesh-export/p3-check.sh >/tmp/exact_p3.log 2>&1; then ok "p3-check(装配轨)全绿"; else bad "p3-check 有红(见 /tmp/exact_p3.log)"; fi
if bash tools/registry/check_registry.sh >/tmp/exact_reg.log 2>&1; then ok "登记表 R1–R8 全绿"; else bad "登记表有红(见 /tmp/exact_reg.log)"; fi
if timeout 2400 python3 tools/validate/validate_external.py >/tmp/exact_ext.log 2>&1; then ok "外部验证(OCCT·trimesh·ezdxf)全绿"; else bad "外部验证有红(见 /tmp/exact_ext.log)"; fi
if python3 docs/design/selfcheck.py >/tmp/exact_sc.log 2>&1; then ok "selfcheck 全绿"; else bad "selfcheck 有红(见 /tmp/exact_sc.log)"; fi

echo
echo "  结果:PASS=$PASS FAIL=$FAIL"
[[ $FAIL -eq 0 && $EX -eq 0 ]]
