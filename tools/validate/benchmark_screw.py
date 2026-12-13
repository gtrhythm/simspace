#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**标杆算例 S1–S6 · 丝杠(滚珠丝杠)进给精度 / 轴向反向间隙** —— 我们的 L2 误差模型 vs 业界权威值(逐项对拍)。

★ **为什么要有**:框架的能力主张不能靠"我觉得对"⇒ 必须拿**别人给的可核对的值**来打靶。
  本文件拿 **THK(THK Co., Ltd.)官方产品页上按 JIS B 1192 / ISO 3408 公布的精度表**,
  对拍我们自己的丝杠误差计算,并把那些表值**变成这台激光雕刻机的真验收判据**。

★ **对拍的六组**:
  S1 **导程(螺距)精度**:THK Table 1「Lead Angle Accuracy (Permissible Value)」——
     精度等级 C0…C5(精制滚珠丝杠)按**有效螺纹长度**分档给出「代表行程误差 / 波动」,
     C7…C10(轧制滚珠丝杠)给出**每 300 mm 行程**的「Travel distance error」⇒
     对拍我们的 `pitch_err_ppm` 在**各轴工作行程**上累积出来的定位误差。
  S2 **轴向反向间隙**:THK Table 10「Axial Clearance of the Precision Ball Screw」
     (间隙档 G0 预压 / GT / G1 / G2 / G3)与 Table 12「Axial Clearance of the Rolled
     Ball Screw」(按丝杠外径分档的轴向间隙上限)⇒ 对拍我们的 `backlash`(反向失动量)。
  S3 **分辨率 vs 精度**:THK Table 2「Fluctuation in Thread Length of 300 mm and in
     One Revolution」⇒ 每转波动;我们这边是 `q = lead/(steps·microsteps)` 的量化步距。
  S4 **整机(丝杠+螺母)定位误差**:THK「Studying the Positioning Accuracy」把定位误差
     分解为 **导程精度 + 轴向间隙 + 轴向刚性**,并给出丝杠热膨胀系数 ⇒ 对拍我们的
     热伸长项,以及合成定位误差的预算判据。
  S5 **目录球丝杠(SFU1605)的 ISO 制造长度上限**:THK Table 11 / Table 12
     (ISO Standard-Compliant Ball Screws)按**丝杠外径 × 间隙档 × 精度等级**给出
     最大制造长度 ⇒ 这台机器换球丝杠时能不能选到那么长的规格。
  S6 **未覆盖(GAP)**:权威没有发布、或条件不可比的那几项 —— **如实标 GAP,绝不编数**。

★ **口径(与 tools/validate/benchmark_gear.py 完全一致)**:
  - **绝对差判据**:权威值只给到 N 位 ⇒ 判据是"落在它自己的末位之内"
    (容差 = 权威末位的一半:µm 整数 ⇒ 0.5 µm;mm 三位小数 ⇒ 0.0005 mm)。
    **相对差只作信息,不作判据**。
  - **两类行**:
      ① **对拍行**:我们的计算值 vs 权威发布的**同口径**数值 ⇒ `|我们 − 权威| ≤ 容差`。
      ② **判据行**:权威给的是**上限/要求**(等级、间隙档、最大长度)⇒ 把它转成
         **布尔判据**(1 = 满足,0 = 不满足),权威侧要求恒为 1.0。
         —— 与 `benchmark_gear.py` 的「z=16 ⇒ 判根切(1=会根切)」同构。
         (这样"我们比权威更好"不会被误判成失败;差多少 µm 在 note 与文档里写明。)
  - **任何一项不通过 ⇒ 退出码 1(红)**。
    ★ 本算例**预期是红的**:机器当前的建模值**达不到**权威给激光束机定的等级与间隙档
      —— 这正是本算例的用途(把权威值变成真验收判据),不是脚本出错。

★ **"我们算的"这一侧 = 工具层参考实现,不是 Rust 内核**:
  公式与数据来自 `tools/screw_feed.py`(tools-layer reference implementation):
  它把 `kernel-rs/src/le_v1.rs` 的 §「第四步:各误差项 / 第五步:实际位置」用 Python
  复写一遍(`pitch_err = ppm·1e-6·x`;`thermal_err = α·ΔT·x`;`defl_err = 柔度·切削力`;
  `q = lead/(steps·microsteps)`),**不参与运行期、不定义语义**。
  机器的真值取自 `apps/laser-engraver/space/le-engraver.json`(空间真源)+
  `apps/laser-engraver/variants/screw.json`(变体覆盖)+ `catalog/parts.json`(零件)。
  ★ **内核今天覆盖了什么**:读 `lead/steps_per_rev/microsteps/backlash/pitch_err_ppm/
  thermal_coeff/axial_compliance/cut_force/holding_torque/travel`,写
  `pos_act/backlash_err/pitch_err/thermal_err/defl_err/lost_err/err_total/err_abs`;
  **内核不查 ISO 3408-3 等级表、不判间隙档、不做导程误差自学习(只有按
  `cal_interval`/`cal_temp_delta` 触发的整体校正量)** ⇒ 等级/间隙档的判定正是本算例补的。

用法: python3 tools/validate/benchmark_screw.py [--json <报告>] [--markdown <表>]
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from screw_feed import machine_axes, catalog_parts   # noqa: E402

# ------------------------------------------------------------------ 权威出处
SRC = ("THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw "
       "(Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the "
       "Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance "
       "of the Rolled Ball Screw) · "
       "https://www.thk.com/us/en/products/ball_screw/selection/0002/ · "
       "HTTP 200 · 访问 2026-12-04")

SRC_0012 = ("THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy "
            "(Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · "
            "https://www.thk.com/us/en/products/ball_screw/selection/0012/ · "
            "HTTP 200 · 访问 2026-12-04")

SRC_ISO = ("THK · Ball Screw · ISO 3408 Compliant "
           "(EBB-V/EPB-V 标准导程档 4/5/6/8/10/12/16/20 mm;间隙档 GT,G1,G2,G3 与 G0 预压;"
           "螺母法兰/安装孔/额定载荷符合 ISO3408-2) · "
           "https://www.thk.com/us/en/products/ball_screw/iso_3408_compliant/ · "
           "HTTP 200 · 访问 2026-12-04")

# ------------------------------------------------------- 权威表(逐格照抄 THK 页面)
# THK Table1「Lead Angle Accuracy (Permissible Value)」Unit: μm
#   行 = 有效螺纹长度区间(mm):(above, or_less);
#   列 = C0/C1/C2/C3/C5 的 (代表行程误差, 波动);C7/C8/C10 是轧制丝杠的每 300 mm 行程误差。
THK_LEAD_ACC = [
    # above, or_less, C0_rep, C0_flu, C1_rep, C1_flu, C2_rep, C2_flu, C3_rep, C3_flu, C5_rep, C5_flu
    (0, 100, 3, 3, 3.5, 5, 5, 5, 7, 8, 8, 18),
    (100, 200, 3.5, 3, 4.5, 5, 7, 7, 10, 8, 20, 18),
    (200, 315, 4, 3.5, 6, 5, 8, 7, 12, 8, 23, 18),
    (315, 400, 5, 3.5, 7, 5, 9, 7, 13, 10, 25, 20),
    (400, 500, 6, 4, 8, 5, 10, 7, 15, 10, 27, 20),
    (500, 630, 6, 4, 9, 6, 11, 8, 16, 12, 30, 23),
    (630, 800, 7, 5, 10, 7, 13, 9, 18, 13, 35, 25),
    (800, 1000, 8, 6, 11, 8, 15, 10, 21, 15, 40, 27),
    (1000, 1250, 9, 6, 13, 9, 18, 11, 24, 16, 46, 30),
    (1250, 1600, 11, 7, 15, 10, 21, 13, 29, 18, 54, 35),
    (1600, 2000, None, None, 18, 11, 25, 15, 35, 21, 65, 40),
    (2000, 2500, None, None, 22, 13, 30, 18, 41, 24, 77, 46),
    (2500, 3150, None, None, 26, 15, 36, 21, 50, 29, 93, 54),
    (3150, 4000, None, None, 30, 18, 44, 25, 60, 35, 115, 65),
    (4000, 5000, None, None, None, None, 52, 30, 72, 41, 140, 77),
    (5000, 6300, None, None, None, None, 65, 36, 90, 50, 170, 93),
    (6300, 8000, None, None, None, None, None, None, 110, 60, 210, 115),
    (8000, 10000, None, None, None, None, None, None, None, None, 260, 140),
]
PRECISION_GRADES = ["C0", "C1", "C2", "C3", "C5"]
# THK Table1 轧制滚珠丝杠列:C7 / C8 / C10 的「每 300 mm 行程误差」(±µm)
THK_ROLLED_PER_300 = {"C7": 50, "C8": 100, "C10": 210}

# THK Table2「Fluctuation in Thread Length of 300 mm and in One Revolution (permissible value)」Unit: μm
THK_FLUCTUATION = {"C0": (3.5, 3), "C1": (5, 4), "C2": (7, 5),
                   "C3": (8, 6), "C5": (18, 8)}   # (Fluctuation/300, Fluctuation/2π)

# THK Table10「Axial Clearance of the Precision Ball Screw」(间隙档 → 轴向间隙,mm)
#   页面标注 "Unit: μm",但数值 0.005/0.01/0.02/0.05 只能是 **mm**(= 5/10/20/50 µm)⇒ 见文档说明。
THK_CLEARANCE_CLASS = {"G0": 0.0, "GT": 0.005, "G1": 0.01, "G2": 0.02, "G3": 0.05}

# THK Table12「Axial Clearance of the Rolled Ball Screw」:外径档 → 轴向间隙上限(mm)
THK_ROLLED_CLEARANCE = [((0, 12), 0.05), ((12, 28), 0.1), ((28, 32), 0.14),
                        ((32, 45), 0.17), ((45, 50), 0.2)]

# THK Table11「Maximum Manufacturing Length of Precision Ball Screws by Axial Clearance
#   and Accuracy Grade」(丝杠外径 16 mm 行,单位 mm)
THK_MFG_LEN_OD16 = {
    "GT": {"C0": 500, "C1": 500, "C2/C3": 400, "C5": 400},
    "G1": {"C0": 500, "C1": 500, "C2/C3": 500, "C5": 500},
    "G2": {"C0": 620, "C1": 700, "C2": 700, "C3": 700, "C5": 600, "C7": 500},
}
# THK Table 12「Manufacturing Limit Lengths of Precision Ball Screws with Axial Clearances
#   (ISO Standard-Compliant Ball Screws)」(丝杠外径 16 mm 行,单位 mm)
THK_ISO_MFG_LEN_OD16 = {
    "GT": {"C3": 500, "C5": 400},
    "G1": {"C3": 500, "C5": 700},
    "G2": {"C3": 600, "C5": 600, "C7": 500},
}

# THK Table20「Examples of selecting the accuracy grades by the Application」
#   行「Laser beam machine」:X 轴与 Z 轴均推荐 C3 / C5 / C7
THK_LASER_GRADES = {"X": ["C3", "C5", "C7"], "Z": ["C3", "C5", "C7"]}

# THK「Studying the Positioning Accuracy」:丝杠热膨胀系数 ρ = 12×10⁻⁶/℃(钢制丝杠)
THK_THERMAL_COEF_PPM = 12.0

rows = []     # (算例, 量, 我们算的, 权威值, 相对差, 判定, 权威出处)
fails = 0


def add(case, quantity, ours, ref, tol, source=SRC, note=""):
    """★ **容差按绝对值给**:权威值只给到 N 位 ⇒ 判据是"落在它自己的末位之内"
    (相对差只作信息,不作判据)⇒ 避免"用相对差要求比权威值还准"。
    `ref is None` ⇒ 该行是 **GAP(未覆盖)**,不参与判定(仍会出现在报告里)。"""
    global fails
    if ref is None:
        rel = None
        ok = True
    else:
        rel = abs(ours - ref) / max(1e-12, abs(ref))
        ok = abs(ours - ref) <= tol
        if not ok:
            fails += 1
    rows.append({"case": case, "quantity": quantity, "ours": ours, "reference": ref,
                 "rel_diff": rel, "tol": tol, "ok": ok, "source": source, "note": note})


# --------------------------------------------------------------- 权威表的取值助手
def lead_band(length_mm):
    """THK Table1 的「有效螺纹长度」分档:返回 (above, or_less, 该行元组)。"""
    for row in THK_LEAD_ACC:
        if row[0] < length_mm <= row[1]:
            return row
    raise ValueError("length out of table: %r" % (length_mm,))


def lead_limit_um(length_mm, grade):
    """精制滚珠丝杠等级 C0…C5 的「代表行程误差」允许值 (µm)。"""
    row = lead_band(length_mm)
    idx = PRECISION_GRADES.index(grade)
    return row[2 + 2 * idx]


def fluct_um(grade, per_revolution=False):
    """THK Table2:每 300 mm 波动 / 每转(2π)波动 (µm)。"""
    return THK_FLUCTUATION[grade][1 if per_revolution else 0]


def rolled_clearance_mm(diameter_mm):
    """THK Table12(轧制滚珠丝杠):按丝杠外径取轴向间隙上限 (mm)。"""
    for (lo, hi), val in THK_ROLLED_CLEARANCE:
        if lo < diameter_mm <= hi:
            return val
    raise ValueError("diameter out of table: %r" % (diameter_mm,))


def met_precision_classes(lead_err_um, length_mm):
    """我们的导程误差在给定参考长度上满足哪些精制等级(C0…C5)。"""
    return [g for g in PRECISION_GRADES if lead_err_um <= lead_limit_um(length_mm, g)]


def met_rolled_classes(lead_err_um):
    """我们的导程误差(按 300 mm 基准)满足哪些轧制等级(C7/C8/C10)。"""
    return [g for g in ("C7", "C8", "C10") if lead_err_um <= THK_ROLLED_PER_300[g]]


def main():
    axes = machine_axes(variant="screw", root=ROOT)
    parts = catalog_parts(root=ROOT)

    ax = axes["axis_x"]        # X/Y/Z 参数完全一致(lead/backlash/ppm/thermal 相同)
    az = axes["axis_z"]
    assert axes["axis_y"].lead == ax.lead and axes["axis_y"].travel == ax.travel

    # ---------- 我们算的(全部来自机器真值 + 工具层参考实现) ----------
    q_um = ax.quantisation_step * 1e6                       # 量化步距 µm/步
    travel_xy_mm = ax.travel * 1e3                          # 200 mm
    travel_z_mm = az.travel * 1e3                           # 100 mm
    lead_err_xy_um = ax.lead_error(ax.travel) * 1e6         # 200 mm 行程上的导程误差
    lead_err_z_um = az.lead_error(az.travel) * 1e6          # 100 mm 行程上的导程误差
    lead_err_300_um = ax.lead_error(0.300) * 1e6            # 300 mm 基准(C7/C8/C10 的基准)
    backlash_um = ax.reversal_lost_motion() * 1e6           # 反向失动量 µm
    backlash_mm = ax.reversal_lost_motion() * 1e3           # 同上,mm
    backlash_steps = ax.reversal_lost_motion_steps()        # 反向失动量折合步数
    defl_um = ax.deflection_error() * 1e6                   # 轴向挠曲 µm
    # thermal_coeff[1/K] × ℓ[mm] × Δt[K] = mm;×1e3 ⇒ µm ⇒ 1 ℃ 每米伸长 µm
    thermal_um_per_m_per_k = ax.thermal_coeff * 1000.0 * 1e3
    single_err_um = (ax.lead_error(ax.travel) + ax.deflection_error()) * 1e6
    reversal_err_um = single_err_um + backlash_um
    lead_mm = ax.lead * 1e3

    # 目录里的零件真值
    screw_part = parts["leadscrew-t8-4start"]
    ball_part = parts["ballscrew-sfu1605"]
    nut_part = parts["nut-antibacklash-t8"]
    od_t8 = screw_part["specs"]["major_diameter_mm"]          # 8
    nut_backlash_um = nut_part["specs"]["backlash_mm"] * 1e3  # 20 µm
    ball_lengths = ball_part["specs"]["screw_length_mm"]      # [300,500,700,1000]
    assert 1000 in ball_lengths and 700 in ball_lengths and 500 in ball_lengths, \
        "目录 SFU1605 的长度档变了 ⇒ S5 的对拍行要跟着改"
    ball_od = ball_part["specs"]["screw_outer_diameter_mm"]   # 16

    print("== 标杆算例 · 丝杠进给精度/反向间隙(我们 vs 业界权威值) ==")
    print("  出处:" + SRC)
    print("  机器真值(screw 变体):lead=%.3f mm/rev  q=%.3f µm/步  travel X/Y=%.0f mm, Z=%.0f mm"
          % (lead_mm, q_um, travel_xy_mm, travel_z_mm))
    print("           backlash=%.1f µm  pitch_err=%.0f ppm  thermal=%.2f ppm/K  "
          "defl=%.1f µm" % (backlash_um, ax.pitch_err_ppm, ax.thermal_coeff * 1e6, defl_um))

    # ================= S1 导程(螺距)精度 =================
    c5_xy = lead_limit_um(travel_xy_mm, "C5")
    c3_xy = lead_limit_um(travel_xy_mm, "C3")
    c5_z = lead_limit_um(travel_z_mm, "C5")
    c3_z = lead_limit_um(travel_z_mm, "C3")
    met_xy = met_precision_classes(lead_err_xy_um, travel_xy_mm)
    met_z = met_precision_classes(lead_err_z_um, travel_z_mm)
    rolled_xy = met_rolled_classes(lead_err_300_um)

    add("S1a", "X/Y 轴 %g mm 行程上的导程误差 (µm)" % travel_xy_mm,
        lead_err_xy_um, c5_xy, 0.5,
        note="我们的 %.0f ppm × %g mm = %.3f µm,恰好等于 THK C5 在 %g–%g mm 带的"
             "「代表行程误差」允许值 ⇒ 机器恰好达到 C5(不优于 C5)"
             % (ax.pitch_err_ppm, travel_xy_mm, lead_err_xy_um,
                lead_band(travel_xy_mm)[0], lead_band(travel_xy_mm)[1]))
    add("S1b", "X/Y 轴(%g mm 行程)是否满足 C3 级(THK 允许 %.1f µm)" % (travel_xy_mm, c3_xy),
        1.0 if "C3" in met_xy else 0.0, 1.0, 1e-12,
        note="我们的 %.3f µm > C3 允许值 %.1f µm ⇒ 不满足,差 %.1f µm"
             % (lead_err_xy_um, c3_xy, lead_err_xy_um - c3_xy))
    add("S1c", "X/Y 轴(%g mm 行程)是否满足 C5 级(THK 允许 %.1f µm)" % (travel_xy_mm, c5_xy),
        1.0 if "C5" in met_xy else 0.0, 1.0, 1e-12,
        note="我们的 %.3f µm ≤ C5 允许值 %.1f µm ⇒ 满足(恰好卡在限值上)"
             % (lead_err_xy_um, c5_xy))
    add("S1d", "X/Y 轴是否满足 THK 为「激光束机」推荐的等级 %s(Table 20)"
        % "/".join(THK_LASER_GRADES["X"]),
        1.0 if ("C3" in met_xy or "C5" in met_xy or "C7" in met_xy) else 0.0, 1.0, 1e-12,
        source=SRC_0012,
        note="我们达到的等级:%s ⇒ 满足(靠 C5 达标,不是 C3)"
             % (",".join(met_xy) if met_xy else "无"))
    add("S1e", "Z 轴(%g mm 行程)是否满足 C5 级(THK 允许 %.1f µm)" % (travel_z_mm, c5_z),
        1.0 if "C5" in met_z else 0.0, 1.0, 1e-12,
        note="我们的 %.3f µm > C5 允许值 %.1f µm ⇒ 不满足,差 %.1f µm"
             % (lead_err_z_um, c5_z, lead_err_z_um - c5_z))
    add("S1f", "Z 轴(%g mm 行程)是否满足 C3 级(THK 允许 %.1f µm)" % (travel_z_mm, c3_z),
        1.0 if "C3" in met_z else 0.0, 1.0, 1e-12,
        note="我们的 %.3f µm > C3 允许值 %.1f µm ⇒ 不满足,差 %.1f µm"
             % (lead_err_z_um, c3_z, lead_err_z_um - c3_z))
    add("S1g", "300 mm 基准行程上的导程误差 (%.3f µm)是否 ≤ C7 的 ±%d µm/300 mm"
        % (lead_err_300_um, THK_ROLLED_PER_300["C7"]),
        1.0 if "C7" in rolled_xy else 0.0, 1.0, 1e-12,
        note="C7/C8/C10 按 **每 300 mm 行程**给值 ⇒ 用 300 mm 基准:我们 %.3f µm ≤ %d µm"
             % (lead_err_300_um, THK_ROLLED_PER_300["C7"]))
    add("S1h", "Z 轴是否满足 THK 为「激光束机」推荐的等级 %s(Table 20)"
        % "/".join(THK_LASER_GRADES["Z"]),
        1.0 if ("C3" in met_z or "C5" in met_z or "C7" in rolled_xy) else 0.0, 1.0, 1e-12,
        source=SRC_0012,
        note="Z 轴只达到 C7(轧制级),不满足 C3/C5 ⇒ 按 Table 20 仍属可接受等级集合")

    # ================= S2 轴向反向间隙(失动量) =================
    g3 = THK_CLEARANCE_CLASS["G3"] * 1e3
    g2 = THK_CLEARANCE_CLASS["G2"] * 1e3
    g1 = THK_CLEARANCE_CLASS["G1"] * 1e3
    rolled_od_limit = rolled_clearance_mm(od_t8) * 1e3      # µm
    add("S2a", "反向间隙(失动量, µm)", backlash_um, g3, 0.5,
        note="我们的模型 backlash=%.1f µm,恰好等于 THK 间隙档 G3 的上限 %.1f µm(0.05 mm)"
             % (backlash_um, g3))
    add("S2b", "反向间隙是否满足 G2 档(≤ %.1f µm)" % g2,
        1.0 if backlash_um <= g2 else 0.0, 1.0, 1e-12,
        note="我们 %.1f µm > %.1f µm ⇒ 差 %.1f µm"
             % (backlash_um, g2, backlash_um - g2))
    add("S2c", "反向间隙是否满足 G1 档(≤ %.1f µm)" % g1,
        1.0 if backlash_um <= g1 else 0.0, 1.0, 1e-12,
        note="我们 %.1f µm > %.1f µm ⇒ 差 %.1f µm"
             % (backlash_um, g1, backlash_um - g1))
    add("S2d", "反向间隙是否满足预压 G0 档(≤ 0;目录选的是「抗间隙螺母」预压型)",
        1.0 if backlash_um <= 0.0 else 0.0, 1.0, 1e-12,
        note="预压型螺母的失动量应当≈0;我们建模 %.1f µm ⇒ 差 %.1f µm"
             % (backlash_um, backlash_um))
    add("S2e", "T8(Ø%d)轴向间隙 (mm)" % od_t8,
        backlash_mm, rolled_clearance_mm(od_t8), 0.0005,
        note="THK 轧制滚珠丝杠外径 6–12 mm 档的轴向间隙上限 0.05 mm;我们 %.3f mm 恰好卡在上限"
             % backlash_mm)
    add("S2f", "反向间隙是否满足 Ø6–12 轴向间隙上限 %.2f mm" % rolled_clearance_mm(od_t8),
        1.0 if backlash_um <= rolled_od_limit else 0.0, 1.0, 1e-12,
        note="我们 %.1f µm ≤ %.0f µm ⇒ 满足(恰好卡在上限)"
             % (backlash_um, rolled_od_limit))
    add("S2g", "反向间隙折合的轴步数 (%.3f 步)是否 ≤ G2 档允许的 %.1f 步"
        % (backlash_steps, g2 / q_um),
        1.0 if backlash_steps <= g2 / q_um else 0.0, 1.0, 1e-12,
        note="%.1f µm ÷ %.3f µm/步 = %.1f 步;G2 档(%.1f µm)只允许 %.1f 步 ⇒ 差 %.1f 步"
             % (backlash_um, q_um, backlash_steps, g2, g2 / q_um,
                backlash_steps - g2 / q_um))
    add("S2h", "目录「抗间隙螺母」标称间隙 (µm)", nut_backlash_um, g2, 0.5,
        note="catalog `nut-antibacklash-t8` 标称 %.2f mm = %.0f µm,恰好等于 THK G2 档上限;"
             "但变体模型用 %.0f µm ⇒ 模型比目录/预压等级差 %.0f µm"
             % (nut_part["specs"]["backlash_mm"], nut_backlash_um,
                backlash_um, backlash_um - nut_backlash_um))
    add("S2i", "变体模型的反向间隙是否与目录抗间隙螺母标称值(%.0f µm)一致(≤1 µm)"
        % nut_backlash_um,
        1.0 if abs(backlash_um - nut_backlash_um) <= 1.0 else 0.0, 1.0, 1e-12,
        note="模型 %.0f µm vs 目录 %.0f µm ⇒ 差 %.0f µm(模型比零件规格保守 2.5 倍)"
             % (backlash_um, nut_backlash_um, backlash_um - nut_backlash_um))

    # ================= S3 分辨率 vs 精度 =================
    add("S3a", "导程 L (mm/rev)", lead_mm, 8.0, 0.0, source=SRC_ISO,
        note="THK 的 EBB-V/EPB-V(ISO3408-2 符合)标准导程档为 4/5/6/8/10/12/16/20 mm;"
             "我们的 T8×4 四头 ⇒ L=%.0f mm/rev,落在权威发布的 8 mm 档上" % lead_mm)
    add("S3b", "每步量化步距 (%.3f µm/步)是否 ≤ C3 级每转波动 %.1f µm"
        % (q_um, fluct_um("C3", True)),
        1.0 if q_um <= fluct_um("C3", True) else 0.0, 1.0, 1e-12,
        note="q = L/(步数×细分数) = %.3f/(%g×%g) = %.3f µm/步;THK Table2 的每转波动 C3=%.1f µm"
             % (lead_mm, ax.steps_per_rev, ax.microsteps, q_um, fluct_um("C3", True)))
    add("S3c", "每步量化步距 (%.3f µm/步)是否 ≤ C5 级每转波动 %.1f µm"
        % (q_um, fluct_um("C5", True)),
        1.0 if q_um <= fluct_um("C5", True) else 0.0, 1.0, 1e-12,
        note="量化步距远细于每转波动 ⇒ 限制精度的是**导程误差与反向间隙**,不是分辨率")
    add("S3d", "导程误差 (%.3f µm @%g mm)是否已大于量化步距 (%.3f µm)⇒ 分辨率不是瓶颈"
        % (lead_err_xy_um, travel_xy_mm, q_um),
        1.0 if lead_err_xy_um > q_um else 0.0, 1.0, 1e-12,
        note="导程误差比量化步距大 %.1f 倍 ⇒ 提高细分只能改分辨率,改不了导程精度"
             % (lead_err_xy_um / q_um))

    # ================= S4 整机定位误差(丝杠+螺母) =================
    add("S4a", "温升 1 ℃ 时丝杠轴向伸长 (µm/m)", thermal_um_per_m_per_k,
        THK_THERMAL_COEF_PPM, 0.5, source=SRC_0012,
        note="我们的 thermal_coeff=%.2f ppm/K ⇒ %.3f µm/m/℃;THK:「the screw shaft is "
             "elongated by 12 μm per meter」(ρ=12×10⁻⁶/℃)" % (ax.thermal_coeff * 1e6,
                                                               thermal_um_per_m_per_k))
    budget_um = c5_xy + g2          # 派生:C5 导程预算 + G2 间隙预算
    add("S4b", "单向总误差 (%.3f µm = 导程 %.3f + 挠曲 %.3f)是否 ≤ 派生预算 %.1f µm"
        % (single_err_um, lead_err_xy_um, defl_um, budget_um),
        1.0 if single_err_um <= budget_um else 0.0, 1.0, 1e-12, source=SRC_0012,
        note="派生预算 = THK 的 C5 导程允许值 %.1f µm + G2 间隙允许值 %.1f µm = %.1f µm;"
             "我们 %.3f µm ⇒ %s" % (c5_xy, g2, budget_um, single_err_um,
                                     "满足" if single_err_um <= budget_um else "超出"))
    add("S4c", "换向总误差 (%.3f µm = 单向 %.3f + 失动 %.3f)是否 ≤ 派生预算 %.1f µm"
        % (reversal_err_um, single_err_um, backlash_um, budget_um),
        1.0 if reversal_err_um <= budget_um else 0.0, 1.0, 1e-12, source=SRC_0012,
        note="THK:「The causes of error in the positioning accuracy include the lead angle "
             "accuracy, the axial clearance and the axial rigidity of the feed screw system」;"
             "换向时再加上失动量 %.0f µm ⇒ 我们 %.3f µm,超预算 %.1f µm"
             % (backlash_um, reversal_err_um, reversal_err_um - budget_um))

    # ============ S5 目录球丝杠(SFU1605)的 ISO 制造长度上限 ============
    # THK/ISO 给出的「外径 16 mm × 间隙档 × 精度等级」最大制造长度(mm):
    #   C5:G1 档最长(700 mm)⇒ C5 的**最好情况**上限 = 700 mm
    #   C7:只发布 G2 档(500 mm)⇒ C7 的上限 = 500 mm
    lim_c5_best = THK_ISO_MFG_LEN_OD16["G1"]["C5"]        # 700 mm
    lim_c5_g2 = THK_ISO_MFG_LEN_OD16["G2"]["C5"]           # 600 mm
    lim_c7 = THK_ISO_MFG_LEN_OD16["G2"]["C7"]              # 500 mm
    add("S5a", "目录 SFU1605 的 1000 mm 规格是否 ≤ Ø%d + C5 的最大制造长度 %d mm(G1 档,"
        "全部已发布间隙档里最宽松的一档)" % (ball_od, lim_c5_best),
        1.0 if 1000 <= lim_c5_best else 0.0, 1.0, 1e-12,
        note="THK/ISO:Ø%d mm 球丝杠在 C5 等级下的最大制造长度是 %d mm(G1 间隙档;"
             "C7 等级只有 %d mm(G2 档)⇒ 1000 mm 规格在**任何**已发布组合下都做不出,超 %d mm"
             % (ball_od, lim_c5_best, lim_c7, 1000 - lim_c5_best))
    add("S5b", "目录 SFU1605 的 700 mm 规格是否 ≤ Ø%d + C5 + G1 档最大制造长度 %d mm"
        % (ball_od, lim_c5_best),
        1.0 if 700 <= lim_c5_best else 0.0, 1.0, 1e-12,
        note="700 mm 恰好卡在 Ø%d + C5 + G1 的上限 ⇒ 只有 C5+G1 档做得出;"
             "若改用 C7(≤%d mm)或 G2 间隙(≤%d mm)则超长"
             % (ball_od, lim_c7, lim_c5_g2))
    add("S5c", "目录 SFU1605 的 500 mm 规格是否 ≤ Ø%d + C7 + G2 档最大制造长度 %d mm"
        % (ball_od, lim_c7),
        1.0 if 500 <= lim_c7 else 0.0, 1.0, 1e-12,
        note="500 mm 恰好卡在 Ø%d + C7 + G2 的上限 ⇒ 可用(这是目录 C7 档能做的最长规格)"
             % ball_od)

    # ================= S6 未覆盖(GAP)—— 如实标,不编数 =================
    add("S6a", "厂商对「丝杠+螺母整套」的保证定位误差 (mm)", 0.0, None, 0.0, source=SRC_0012,
        note="GAP(未覆盖):THK 只把定位误差**分解**为「导程精度 + 轴向间隙 + 轴向刚性」,"
             "并给出各分项的允许值,**没有发布**一个「整套装配保证定位误差」的单一数值 ⇒ "
             "本项无法对拍。")
    add("S6b", "本机现役 T8×4 梯形丝杠的 ISO 3408-3 等级", 0.0, None, 0.0,
        note="GAP(未覆盖):ISO 3408-3(JIS B 1192)管的是**滚珠丝杠**;本机现役的是 Tr8×4 "
             "**梯形**丝杠(目录 `leadscrew-t8-4start`),**不受该标准管辖**,权威没有它的等级 ⇒ "
             "S1 的等级表只能当作同口径的量级标尺,不是 T8 的合同指标。")
    add("S6c", "与 THK「轴向刚性导致定位误差 11.6 µm」算例的同条件对拍", 0.0, None, 0.0,
        source=SRC_0012,
        note="GAP(未覆盖):THK 算例条件是「转移重 1,000 N + 台面 500 N、BNF2512-2.5、"
             "行程 600 mm」,与本机(cut_force=%.0f N、T8、行程 %g mm)不可比 ⇒ "
             "只作量级参照,不对拍。" % (ax.cut_force, travel_xy_mm))

    # ---------- 打印对照表 ----------
    print()
    print("%-4s %-52s %14s %14s %10s %11s %s"
          % ("算例", "量", "我们算的", "权威值", "绝对差", "容差", "判定"))
    for r in rows:
        if r["reference"] is None:
            print("%-4s %-52s %14.9g %14s %10s %11.0e %s"
                  % (r["case"], r["quantity"][:52], r["ours"], "—", "—", r["tol"], "— GAP"))
        else:
            adiff = "%.2e" % abs(r["ours"] - r["reference"])
            print("%-4s %-52s %14.9g %14.9g %10s %11.0e %s"
                  % (r["case"], r["quantity"][:52], r["ours"], r["reference"], adiff,
                     r["tol"], "✓" if r["ok"] else "✗ 超阈值"))
    n_ok = sum(1 for r in rows if r["ok"])
    n_gap = sum(1 for r in rows if r["reference"] is None)
    print()
    print("结果:%d/%d 项一致(其中 GAP %d 项) ⇒ %s"
          % (n_ok, len(rows), n_gap,
             "全绿" if fails == 0 else "有 %d 项不通过(红)" % fails))
    if "--markdown" in sys.argv:
        mp = sys.argv[sys.argv.index("--markdown") + 1]
        with open(mp, "w", encoding="utf-8") as fh:
            fh.write("<!-- 本段由 tools/validate/benchmark_screw.py 自动生成 ⇒ 勿手改 -->\n\n")
            fh.write("| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |\n")
            fh.write("|---|---|---|---|---|---|---|---|\n")
            for r in rows:
                if r["reference"] is None:
                    fh.write("| %s | %s | %.9g | — | — | %.0e | — GAP | %s |\n"
                             % (r["case"], r["quantity"], r["ours"], r["tol"], r["source"]))
                else:
                    fh.write("| %s | %s | %.9g | %.9g | %s | %.0e | %s | %s |\n"
                             % (r["case"], r["quantity"], r["ours"], r["reference"],
                                ("%.2e" % abs(r["ours"] - r["reference"])), r["tol"],
                                "✓" if r["ok"] else "✗", r["source"]))
            fh.write("\n**合计 %d 项 · 一致 %d 项 · 不一致 %d 项 · GAP %d 项**\n"
                     % (len(rows), sum(1 for r in rows if r["ok"]), fails, n_gap))
        print("Markdown:" + mp)
    if "--json" in sys.argv:
        p = sys.argv[sys.argv.index("--json") + 1]
        json.dump({"source": SRC, "sources": [SRC, SRC_0012, SRC_ISO],
                   "machine": {"lead_mm_per_rev": lead_mm, "quantisation_step_um": q_um,
                               "travel_xy_mm": travel_xy_mm, "travel_z_mm": travel_z_mm,
                               "backlash_um": backlash_um, "pitch_err_ppm": ax.pitch_err_ppm,
                               "thermal_ppm_per_k": ax.thermal_coeff * 1e6},
                               "rows": rows, "ok": fails == 0},
                  open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("报告:" + p)
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
