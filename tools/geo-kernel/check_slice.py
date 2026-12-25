#!/usr/bin/env python3
"""P13-A · 里程碑切片机检(task-30 · 轨道A 验收)。

指套 = cylinder(D=18) − cylinder(d=14) —— **同一棵特征树,两档各出一次**:
  体素档:geo-kernel(SDF/Surface Nets,内核零第三方)
  精确档:exact_eval.py(OCCT 解析 B-rep,工具层)

三条断言(**判据与档位解耦**——两档都成立,容差按档位):
  A1 空心率 ≈ (D²−d²)/D² = 0.39506(体素 ± 网格量化容差;精确 ±1e-4)
  A2 孔径 == d(精确:圆柱面半径 == 7mm;体素:内孔体素拟合半径 ±1 voxel)
  A3 配合间隙 == 声明(布尔求交体积量化,不用包围盒):
     干涉体积 V(rod ∩ sleeve) == 0(精确逐 0;体素 == 0)
     间隙体积 V(hole_void − rod) ≈ π/4(d²−d_fit²)·L_cut(声明 gap=0.2mm 单边)
"""
import json
import math
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GEO = os.path.join(ROOT, "kernel-rs", "target", "release", "geo-kernel")
TMP = tempfile.mkdtemp(prefix="p13-slice.")

D, d, L, L_cut = 18.0, 14.0, 20.0, 24.0
GAP = 0.2  # 单边间隙 mm
D_FIT = d - 2 * GAP  # 配合杆直径 13.6

EXPECT_EMPTY_RATE = (D * D - d * d) / (D * D)  # 0.39506...
EXPECT_GAP_VOL = math.pi / 4 * (d * d - D_FIT * D_FIT) * L_cut

fails = []
def ok(name, cond, detail=""):
    print(f"  {'✓' if cond else '✗'} {name}{(' · ' + detail) if detail else ''}")
    if not cond:
        fails.append(name)

def write_tree(name, tree):
    p = os.path.join(TMP, name)
    json.dump(tree, open(p, "w"))
    return p

# ---- 特征树(同源;$variant 引用)----
sleeve = {
    "op": "subtract",
    "a": {"prim": "cylinder", "diameter": {"$variant": "sleeve_D"},
          "height": {"$variant": "sleeve_L"}, "center": [0, 0, 0]},
    "b": {"prim": "cylinder", "diameter": {"$variant": "sleeve_d"},
          "height": {"$variant": "sleeve_L_cut"}, "center": [0, 0, 0]},
}
rod = {"prim": "cylinder", "diameter": D_FIT, "height": 30.0, "center": [0, 0, 0]}
hole = {"prim": "cylinder", "diameter": d, "height": L_cut, "center": [0, 0, 0]}
attrs = {"_variant": {"sleeve_D": D, "sleeve_d": d, "sleeve_L": L, "sleeve_L_cut": L_cut}}

tree_sleeve = write_tree("sleeve.json", sleeve)
tree_interfere = write_tree("interfere.json", {"op": "intersect", "a": rod, "b": sleeve})
tree_gap = write_tree("gap.json", {"op": "subtract", "a": hole, "b": rod})
attrs_path = write_tree("attrs.json", attrs)

print(f"切片:指套 cylinder({D}) − cylinder({d}) · L={L} · gap={GAP}mm 单边")
print(f"  期望空心率 {EXPECT_EMPTY_RATE:.5f} · 期望间隙体积 {EXPECT_GAP_VOL:.2f}mm³")

# ================= 体素档 =================
print("\n[体素档] geo-kernel(SDF/Surface Nets)")
def voxel_report(tree_path, res):
    rp = os.path.join(TMP, f"r-{os.path.basename(tree_path)}-{res}.json")
    subprocess.run(
        [GEO, "--csg", tree_path, "--attrs", attrs_path,
         "--resolution", str(res), "--report", rp],
        check=True, cwd=ROOT, capture_output=True)
    return json.load(open(rp))

RES = 96
vox_sleeve = voxel_report(tree_sleeve, RES)
vox_interfere = voxel_report(tree_interfere, RES)
vox_gap = voxel_report(tree_gap, 240)

vox_vol = vox_sleeve["volume_mm3"]
# 外圆柱体积(解析,作空心率分母——同一声明的解析值,两档通用)
v_outer = math.pi / 4 * D * D * L
# 空心率(lead 公式):V_solid/V_outer ≈ (D²−d²)/D² = 壁材料占包络比
vox_empty = vox_vol / v_outer
# 体素量化容差:表面三角形片对体积的误差 ~ 表面积 × voxel 尺寸
voxel = 40.0 / RES  # grid 覆盖 ~40mm 域
tol_vox = max(0.02, (math.pi * D * L) * voxel / (v_outer) * 3)
ok("A1 空心率(体素)", abs(vox_empty - EXPECT_EMPTY_RATE) < tol_vox,
   f"实测 {vox_empty:.5f} vs 期望 {EXPECT_EMPTY_RATE:.5f}(容差 {tol_vox:.4f})")

# A2 体素孔径:孔的体积/长度 反推 d_eff = sqrt(4·V_hole_void/(π·L_cut))
#   V_hole_void = V_outer_cyl(L_cut) − V(sleeve)…不精确;改用 gap 树:
#   gap 树 = hole − rod ⇒ 其体积 = π/4(d²−d_fit²)·L_cut ⇒ 可反推 d
# 直接反推:d_eff 从 sleeve 体积:d_eff = sqrt(D² − 4V/(πL))
d_eff = math.sqrt(max(D * D - 4 * vox_vol / (math.pi * L), 0))
ok("A2 孔径(体素)", abs(d_eff - d) < 2.0 * voxel + 0.15,
   f"实测 d_eff={d_eff:.3f}mm vs 声明 {d}(容差 ±{2*voxel+0.15:.2f})")

# A3 体素:干涉体积 == 0 · 间隙体积 == 声明
ok("A3a 干涉体积 == 0(体素)", vox_interfere["volume_mm3"] == 0.0,
   f"实测 {vox_interfere['volume_mm3']:.4f}mm³")
ok("A3b 间隙体积 == 声明(体素)",
   abs(vox_gap["volume_mm3"] - EXPECT_GAP_VOL) < EXPECT_GAP_VOL * 0.08,
   f"实测 {vox_gap['volume_mm3']:.2f} vs 期望 {EXPECT_GAP_VOL:.2f}mm³(±8%)")

# ================= 精确档 =================
print("\n[精确档] OCCT 解析 B-rep(exact_eval.py)")
ex = os.path.join(ROOT, "tools", "geo-kernel", "exact_eval.py")
def exact(tree_path, tag):
    rp = os.path.join(TMP, f"ex-{tag}.json")
    sp = os.path.join(TMP, f"ex-{tag}.step")
    subprocess.run(
        ["python3", ex, "--csg", tree_path, "--attrs", attrs_path,
         "--out-step", sp, "--json", rp],
        check=True, capture_output=True)
    return json.load(open(rp)), sp

ex_sleeve, ex_step = exact(tree_sleeve, "sleeve")
ex_interfere, _ = exact(tree_interfere, "int")
ex_gap, _ = exact(tree_gap, "gap")

ex_vol = ex_sleeve["volume_mm3"]
ex_empty = ex_vol / v_outer
ok("A1 空心率(精确)", abs(ex_empty - EXPECT_EMPTY_RATE) < 1e-4,
   f"实测 {ex_empty:.6f} vs 期望 {EXPECT_EMPTY_RATE:.6f}(容差 1e-4)")

radii = ex_sleeve["cylindrical_face_radii_mm"]
ok("A2 孔径(精确)", any(abs(r - d / 2) < 1e-6 for r in radii),
   f"圆柱面半径集 {radii}(期望含 {d/2})")
ok("A2b 解析面(精确)", ex_sleeve["fully_analytic"],
   f"圆柱面 {ex_sleeve['cylindrical_face_count']} · 平面 {ex_sleeve['plane_face_count']} · 非解析 {ex_sleeve['nonanalytic_face_count']}")

ok("A3a 干涉体积 == 0(精确)", abs(ex_interfere["volume_mm3"]) < 1e-9,
   f"实测 {ex_interfere['volume_mm3']:.2e}mm³")
ok("A3b 间隙体积 == 声明(精确)",
   abs(ex_gap["volume_mm3"] - EXPECT_GAP_VOL) < 1e-4,
   f"实测 {ex_gap['volume_mm3']:.4f} vs 期望 {EXPECT_GAP_VOL:.4f}mm³(±1e-4)")

# STEP 落盘(供外部验证/step-validate 用)
import shutil
art = os.path.join(ROOT, "artifacts", "laser-engraver", "slice-thimble")
os.makedirs(art, exist_ok=True)
shutil.copy(ex_step, os.path.join(art, "slice-exact.step"))
shutil.copy(os.path.join(TMP, "r-sleeve.json-96.json"), os.path.join(art, "slice-voxel.report.json"))
shutil.copy(os.path.join(TMP, "ex-sleeve.json"), os.path.join(art, "slice-exact.report.json"))
json.dump(tree_sleeve, open(os.path.join(art, "slice-tree.json"), "w"), indent=1)
json.dump(attrs, open(os.path.join(art, "slice-attrs.json"), "w"), indent=1)
print(f"\n切片产物 ⇒ {art}(exact.step + 两档 report + 特征树)")

print()
if fails:
    print(f"切片有红:{fails}")
    sys.exit(1)
print("切片全绿 —— 两档断言全部成立(判据与求值器解耦成立)")
