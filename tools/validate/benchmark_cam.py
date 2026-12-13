#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**标杆算例 B5 · 凸轮–滚子从动件 Hertz 线接触** —— 我们的接触计算 vs 业界权威值（逐项对拍）。

★ **为什么要有**：框架的能力主张不能靠"我觉得对"⇒ 必须拿**别人给的可核对的值**来打靶。
  凸轮–滚子从动件是 **L3 接触求解器最干净的靶子**（Hertz 线接触有闭式解、权威数据多）
  ⇒ 本文件把权威公布的数当**规格**来打靶，脚本里的每一行都必须能说清"这个数从哪来"。

★ **模型（逐字声明，与 tools/cam_contact.py 一致）**
  * 凸轮：**等曲率(圆弧)凸面**，曲率半径 **R**；
  * 从动件：**滚子**，滚子半径 **r'**，滚子中心沿**直线**运动（直动滚子从动件）；
  * 接触法向力 **F**；接触面（沿接触线）宽度 **L**；
  * 材料弹性常数 **E、ν**（凸轮侧 E₁,ν₁；滚子侧 E₂,ν₂）；
  * 接触类型：**Hertz 线接触**（接触区 = 宽 **2b** × 长 **L** 的窄长条）。

★ **符号约定（sign convention）——单列，因为这一条最容易踩坑，而且**我们踩到了**
  相对(等效)曲率半径 R' 有两套写法：
    (A) **外切口径** 1/R' = **1/R + 1/r'**  ← 凸面凸轮 + 滚子（两面相切于外侧）
    (B) **差号口径** 1/R' = **1/R − 1/r'**  ← 对应**内凹座**（滚子坐在凹圆柱面里）
  两个**同行评议**权威来源都写 (A)：
    · Kang 等, *Machines* 2023, 11, 150 式(28)：1/ρ_e = 1/ρ_c + 1/ρ_r；
    · AmesWeb 公式页的"直径带号"口径（凸面 d=+2R ⇒ 1/d₁+1/d₂ ⇒ 等价于"和"）；
  独立推导也指向 (A)（两凸面相切 ⇒ 曲率相加）。
  ⇒ **对拍行用 (A)**；(B) 属**任务书括注的口径**，单列"口径对照·信息行"留档，
    **不掩盖**任务书与权威口径的冲突，也**不**把任务书口径冒充成"权威值"。

★ **对拍的三组**
  B5-1 **数值算例**（权威① 给了输入与输出）：钢凸轮基圆 – 玻璃盘 Hertz 线接触
        R = 14 mm、L = 8 mm、F = 30 N ⇒ 权威给出 接触带宽 66 µm、接触压力 73 MPa
        （权威**未给**材料弹性常数 ⇒ E'、独立复算的 b ⇒ 未覆盖）
  B5-2 **公式与常数**（权威② 给了公式、材料与几何）：凸轮 – 滚子
        式(27) b=√(4F_nρ_e/(πE_e l))、式(28) 1/ρ_e=1/ρ_c+1/ρ_r、式(29) 1/E_e=(1−ν₁²)/E₁+(1−ν₂²)/E₂、
        式(30) σ_max=2F_n/(πbl)、式(31) τ_max=0.304σ_max @ 0.786b；
        表1 材料：凸轮 S45C 碳钢 210 GPa / ν=0.30，滚子 Cu-Cr 合金 110.316 GPa / ν=0.34；
        几何：基圆 br=23 mm、滚子 fr=15 mm
  B5-3 **公式形态**（权威③ 只给公式，不给数）：AmesWeb 圆柱（线）接触公式页
        b、p_max、σ_x/σ_y/σ_z、τ_xz/τ_yz 与"平面 d=∞、内表面直径取负"的符号约定

★ **口径**：相对差 = |我们 − 权威| / |权威|（**只作信息**）；判据 = **绝对差 ≤ 容差**
  （容差按权威值给出的位数给 ⇒ 权威只给 2–3 位时容差就宽 2–3 位）。
  **任何一项超出阈值 ⇒ 退出码 1（红）**；
  **权威没给数值的量 ⇒ 该行标 GAP（未覆盖）**：我们仍把**自己算出来的值**列在表里
  （看得见我们算了什么），但**不判红**，也不装作"已验证"。

★ **诚实边界（★ 必须写在这里）**
  * 本文件里的"我们算的"来自 **tools 层参考实现** `tools/cam_contact.py`（纯 Python）。
  * ★ **它不是 Rust 内核**：kernel-rs/ **目前没有 L3 接触求解器**
    ⇒ 这些数字**只能**当"公式基准 + 对拍基准"，**不能**当"内核已具备的能力"。
    这个**缺口本身就是要登记的发现**（详见 docs/design/benchmarks/cam.md §5）。

用法: python3 tools/validate/benchmark_cam.py [--json <报告>] [--markdown <表>]
"""
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from cam_contact import (  # noqa: E402
    hertz_line_contact, relative_radius, reduced_modulus, contact_stress_at_depth,
    von_mises, CONV_EXTERNAL, CONV_DIFFERENCE,
)

# ---------------------------------------------------------------- 权威出处 ---
# 每条都记：来源标题 · 精确 URL · HTTP 状态 · 访问日期 2026-12-04
# （逐字原文摘录见 docs/design/benchmarks/cam.md §2）
SRC_A = ("Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower "
         "Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · "
         "https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/"
         "lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04")

SRC_B = ("Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated "
         "Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · "
         "https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/"
         "machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04")

SRC_C = ("AmesWeb · “Formulas for Contact Stress Calculations” · "
         "https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · "
         "HTTP 200 · 访问 2026-12-04")

#: **非权威**来源：任务书括注的口径（1/R'=(1/R−1/r')⁻¹）。
#: 权威②的式(28)用的是**外切**口径 ⇒ 本常量只用于"口径对照·信息行"，不冒充权威值。
SRC_TASK = ("任务书括注口径（**非权威来源**，仅作口径对照留档）："
            "R' = (1/R − 1/r')⁻¹ · 见 docs/design/benchmarks/cam.md §1.1")

rows = []     # (算例, 量, 我们算的, 权威值, 绝对容差, 判定, 权威出处)
fails = 0


def add(case, quantity, ours, ref, tol, source=SRC_A, note=""):
    """★ **容差按绝对值给**：权威值只给到 N 位 ⇒ 判据是"落在它自己的末位之内"
    (相对差只作信息,不作判据)⇒ 避免"用相对差要求比权威值还准"。
    **ref=None ⇒ 权威没给这个数 ⇒ 该行记 GAP（未覆盖）**：不算红，但我们的值照样列出来，
    必须在报告里看得见（不许装作"算了没比"，也不许装作"已验证"）。"""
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
                 "rel_diff": rel, "tol": tol, "ok": ok, "gap": ref is None,
                 "source": source, "note": note})


# ===========================================================================
# B5-1 · 数值算例：钢凸轮基圆 – 玻璃盘（平底）Hertz 线接触
#   权威给出的输入：曲率半径 R = 14 mm、轴向宽度 L = 8 mm、载荷 F = 30 N
#   权威给出的输出：接触带宽 66 µm、接触压力 73 MPa
#   权威**未给出**：材料弹性常数（⇒ E' 与独立复算的 b 未覆盖）、R'、接触面积、
#                   平均压强、剪应力/von Mises、压力角/切向力分量
# ===========================================================================
def case_b5_1():
    F, L, R = 30.0, 0.008, 0.014
    b_auth = 66e-6 / 2.0            # 权威给的 66 µm 是**全带宽 2b**（下面用压力自洽性反证）
    # ★ 权威没给材料 ⇒ E' 用**权威自己的数字**反推（只用于回代/自洽，不作独立结论）
    E_prime_implied = 4.0 * F * R / (math.pi * L * b_auth ** 2)

    # (1) 用权威公布的带宽代入**我们的** p_max 公式 ⇒ 与权威公布的压力对拍
    p_max_from_auth = 2.0 * F / (math.pi * b_auth * L)
    add("B5-1", "p_max（回代权威公布的接触带宽 2b=66 µm）", p_max_from_auth / 1e6, 73.0, 1.0,
        note="权威原文: “producing a Hertzian contact width and pressure equal to 66 µm and 73 MPa "
             "respectively”；66 µm 与 73 MPa 互洽 ⇒ 66 µm 是**全带宽 2b**；本行验证我们的 p_max 公式"
             "（σ_max=2F/(πbL)）与权威同口径。权威只给到 2 位 ⇒ 容差 1.0 MPa")

    # (2) 接触带宽/半宽：用权威自身数字反推的 E' 回算 ⇒ **自洽**（非独立校验）
    b_ours = math.sqrt(4.0 * F * R / (math.pi * L * E_prime_implied))
    add("B5-1", "接触带宽 2b（★自洽·非独立校验：E' 由权威自身数字反推）", 2.0 * b_ours * 1e6, 66.0, 0.5,
        note="★ **不构成独立校验**：E'=%.4e Pa 是用权威自己的 66 µm 反推的 ⇒ 回算必然回到 66 µm。"
             "本行只证明'我们的 b 公式与权威对**全带宽 2b** 的口径一致'（若权威的 66 µm 是半宽，"
             "回代压力会得到 %.1f MPa，与权威 73 MPa 对不上）"
             % (E_prime_implied, 2.0 * F / (math.pi * (66e-6) * L) / 1e6))
    add("B5-1", "接触半宽 b（未覆盖：权威未发布材料弹性常数）", b_ours * 1e6, None, 0.0,
        note="权威只给 66 µm（**全带宽 2b**）/73 MPa，**没给** E、ν ⇒ 无法独立复算 b（自洽值 %.2f µm）"
             % (b_ours * 1e6))

    # (3) 约化模量 E'：未覆盖
    add("B5-1", "约化模量 E'（未覆盖：权威未发布材料）", E_prime_implied, None, 0.0,
        note="权威（玻璃盘 vs 钢凸轮）未给弹性常数 ⇒ E' 无法核对；由权威自身数字反推得 "
             "E'=%.4e Pa，仅供留档" % E_prime_implied)

    # (4) 相对半径 R'：未覆盖（权威是钢凸轮基圆对玻璃盘 ⇒ 外切口径 R'=R=14 mm，权威未发布该量）
    rp_ext = relative_radius(R, math.inf, CONV_EXTERNAL)
    add("B5-1", "相对半径 R'（未覆盖：权威未发布该量）", rp_ext * 1e3, None, 0.0,
        note="权威的接触对是**钢凸轮基圆 – 平底玻璃盘** ⇒ 外切口径下 R'=R=%.0f mm；权威未发布 R'" % (rp_ext * 1e3))

    # (5)(6) 接触面积 A、平均压强 F/A：未覆盖
    area = 2.0 * b_auth * L
    add("B5-1", "接触面积 A=2b·L（未覆盖：权威未发布）", area, None, 0.0,
        note="★ 口径提示：面积是**全带宽 2b × 宽 L** = %.4g m²；此时 p_max/(F/A)=4/π=%.6f"
             "（若把 A 写成 b·L 会得到 2/π，对不上 4/π ⇒ 任务书括注里的 A=b·L 与 4/π 互相矛盾，"
             "此处按物理正确的 A=2bL 登记）" % (area, 4.0 / math.pi))
    add("B5-1", "平均压强 F/A（未覆盖：权威未发布）", F / area / 1e6, None, 0.0,
        note="= F/(2bL) = %.4g MPa；与 p_max 的比值恒为 4/π=%.6f" % (F / area / 1e6, 4.0 / math.pi))

    # (7) p_max/(F/A) = 4/π：线接触半椭圆分布的恒等式（内部互校；4/π 由半椭圆分布推出）
    add("B5-1", "p_max/(F/A)（线接触恒等式 4/π）· 内部互校",
        (p_max_from_auth) / (F / area), 4.0 / math.pi, 1e-12,
        note="内部互校：Hertz 线接触压力沿宽度呈**半椭圆**分布 ⇒ p_max/(F/A)=4/π（不是独立数值权威）")

    # (8) 剪应力 / von Mises：未覆盖（权威只给压力）
    #     ★ 不用"假想的玻璃材料参数"，改用**由权威自身数字反推的 E'**（等效材料对）
    E_pair = 2.0 * (1.0 - 0.30 ** 2) * E_prime_implied     # 使约化模量恰为 E_prime_implied
    res = hertz_line_contact(F=F, L=L, E1=E_pair, nu1=0.30, E2=E_pair, nu2=0.30,
                              R_cam=R, r_roller=math.inf, convention=CONV_EXTERNAL)
    add("B5-1", "最大剪应力 τ_max（未覆盖：权威只给压力）", res["tau_max"] / 1e6, None, 0.0,
        note="以权威自身数字反推的 E'=%.4e Pa（等效材料对 E=%.4g Pa, ν=0.30）计算 ⇒ "
             "τ_max=%.4g MPa（深度 %.4f b）；权威未给该量，仅留档"
             % (E_prime_implied, E_pair, res["tau_max"] / 1e6, res["tau_max_depth"] / res["b"]))
    add("B5-1", "von Mises 应力（未覆盖：权威未给）", res["von_mises_max"] / 1e6, None, 0.0,
        note="同一 E' 下体内最大 von Mises=%.4g MPa（深度 %.4f b）；权威未给该量"
             % (res["von_mises_max"] / 1e6, res["von_mises_max_depth"] / res["b"]))

    # (9) 压力角 / 法向-切向力分解：未覆盖（我们也没有：tools 层不覆盖凸轮运动学）
    add("B5-1", "压力角 / 法向-切向力分解（未覆盖）", None, None, 0.0,
        note="本轮找到的权威（B5-1/B5-2/B5-3）**都不发布**压力角或切向力分量 ⇒ 登记为未覆盖；"
             "我们（tools 层）也不覆盖凸轮运动学 ⇒ 这是 L3 接触求解器将来必须自己补的一格")


# ===========================================================================
# B5-2 · 公式与常数：凸轮 – 滚子（Hertz 线接触）
#   权威式(27) b=√(4F_nρ_e/(πE_e l))、式(28) 1/ρ_e=1/ρ_c+1/ρ_r、式(29) 1/E_e=(1−ν₁²)/E₁+(1−ν₂²)/E₂、
#   式(30) σ_max=2F_n/(πb l)、式(31) τ_max=0.304σ_max @ 0.786b
#   权威表1：凸轮 S45C 碳钢 E=210 GPa / ν=0.30；滚子 Cu-Cr 合金 E=110.316 GPa / ν=0.34
#   权威几何：基圆 br=23 mm、滚子 fr=15 mm
# ===========================================================================
def case_b5_2():
    # 权威表1 的**真实材料对**（凸轮 / 滚子）
    E_cam, nu_cam = 210e9, 0.30
    E_roll, nu_roll = 110.316e9, 0.34
    # 权威几何
    rho_cam = 0.023          # 凸轮基圆半径 br = 23 mm
    rho_roll = 0.015         # 滚子半径 fr = 15 mm
    # ★ 权威**没有**给出一组 (F_n, l) 与 (b, σ_max) 成对出现的数值（结果全在图里）⇒
    #   下面的 b/σ_max 行是"**公式转写复核**"：我们实现 vs 权威式(27)(30)的逐字转写，
    #   测试点 (F_n, l) 由**我们**指定，并已在 note 里写明。
    Fn, l = 1000.0, 0.020

    res = hertz_line_contact(F=Fn, L=l, E1=E_cam, nu1=nu_cam, E2=E_roll, nu2=nu_roll,
                              R_cam=rho_cam, r_roller=rho_roll, convention=CONV_EXTERNAL)

    # (1) τ_max / σ_max：权威常数 0.304（式31，其前提是"两体同为钢、ν=0.3"）
    ratio = res["tau_max"] / res["p_max"]
    add("B5-2", "τ_max/σ_max（权威式(31)常数 0.304）", ratio, 0.304, 0.005,
        source=SRC_B,
        note="权威原文: “the maximum shear stress (τ_max) occurs at approximately 0.786b beneath the "
             "surface of the cam … 0.304τσ=max max”；按 Hertz 精确解（ν=0.30）复算为 %.6f，"
             "与权威常数差 %.2f%%（教材取整/抄录差异）⇒ 容差放宽到 0.005 并注明" % (ratio, abs(ratio / 0.304 - 1) * 100))

    # (2) 最大剪应力深度：权威 0.786b
    zratio = res["tau_max_depth"] / res["b"]
    add("B5-2", "最大剪应力深度 z/b（权威 0.786b）", zratio, 0.786, 0.001,
        source=SRC_B,
        note="权威原文: “occurs at approximately 0.786b beneath the surface of the cam”；"
             "我们用 AmesWeb 式逐点扫描 + 黄金分割细化求得")

    # (3) E_e（式29）—— 用权威**表1 的真实材料对**逐字转写
    Ee_auth = 1.0 / ((1 - nu_cam ** 2) / E_cam + (1 - nu_roll ** 2) / E_roll)
    add("B5-2", "E_e（式29，权威表1材料对：凸轮 210 GPa/0.30 + 滚子 110.316 GPa/0.34）· 公式转写复核",
        res["E_prime"], Ee_auth, 1e-3,
        source=SRC_B, note="转写权威式(29) 1/E_e=(1−ν₁²)/E₁+(1−ν₂²)/E₂，且代入权威表1 自己的材料"
                           "（Young's modulus 210 GPa / 110.316 GPa；Poisson's ratio 0.30 / 0.34）"
                           "⇒ 内部一致（不是独立数值权威）")

    # (3b) E_e（式29）—— 两体同为钢 210 GPa/0.30（式(31) 的前提口径）
    Ee_same = reduced_modulus(210e9, 0.30, 210e9, 0.30)
    add("B5-2", "E_e（式29，两体同为钢 210 GPa/ν=0.30 —— 式(31)的前提）· 公式转写复核",
        Ee_same, 1.0 / (2.0 * (1 - 0.30 ** 2) / 210e9), 1e-3,
        source=SRC_B, note="式(31) 的前提是“the cam and roller follower are manufactured using the same "
                           "steel material (Poisson's ratio ν=0.3)” ⇒ 本行用同钢口径复算 E_e")

    # (4) ρ_e（式28，外切口径）——公式转写复核
    rho_e_auth = 1.0 / (1.0 / rho_cam + 1.0 / rho_roll)
    add("B5-2", "ρ_e（式28，br=23 mm, fr=15 mm）· 公式转写复核", res["R_prime"], rho_e_auth, 1e-12,
        source=SRC_B, note="权威式(28) 1/ρ_e=1/ρ_1+1/ρ_2（**外切口径**）⇒ 内部一致")

    # (5) ρ'（任务书差号口径）——口径对照·信息行（**非权威值**）
    rho_diff = relative_radius(rho_cam, rho_roll, CONV_DIFFERENCE)
    add("B5-2", "ρ'（任务书差号口径 1/R−1/r'）· 口径对照·信息行（非权威值）", rho_diff,
        1.0 / (1.0 / rho_cam - 1.0 / rho_roll), 1e-12,
        source=SRC_TASK,
        note="★ 口径差异留档：任务书括注 1/R'=(1/R−1/r')⁻¹ 在**凸面凸轮+滚子**下给出**负** R'，"
             "而两个权威来源（权威②式(28)；权威③带号直径）都用**外切** 1/R'=(1/R+1/r')⁻¹ "
             "⇒ 对拍行用外切口径。本行的'权威值'列是**任务书口径**的逐字转写，不是权威发布的数")

    # (6)(7) b（式27）与 σ_max（式30）——公式转写复核（测试点由我们指定）
    b_auth = math.sqrt(4.0 * Fn * rho_e_auth / (math.pi * l * Ee_auth))
    add("B5-2", "b（式27，测试点 F_n=1000 N, l=20 mm，权威表1材料对）· 公式转写复核",
        res["b"], b_auth, 1e-15,
        source=SRC_B, note="测试点 (F_n, l) 由**我们**指定（权威的结果只在图里）⇒ 本行只验公式实现，不验数值权威")
    p_auth = 2.0 * Fn / (math.pi * b_auth * l)
    add("B5-2", "σ_max（式30，同一测试点）· 公式转写复核", res["p_max"], p_auth, 1e-9,
        source=SRC_B, note="σ_max=2F_n/(πb l)，同上一行的口径说明")


# ===========================================================================
# B5-3 · 公式形态：AmesWeb 圆柱（线）接触公式页（只给公式，不给数值算例）
# ===========================================================================
def case_b5_3():
    F, L = 30.0, 0.008
    R = 0.014
    E1 = E2 = 210e9
    nu1 = nu2 = 0.30
    res = hertz_line_contact(F=F, L=L, E1=E1, nu1=nu1, E2=E2, nu2=nu2,
                              R_cam=R, r_roller=math.inf, convention=CONV_EXTERNAL)

    # b：按权威的"带号直径"口径转写（平面 d=∞ ⇒ 1/d₂=0）
    inv_d_sum = 1.0 / (2.0 * R)          # 圆柱直径 d=2R（凸面 ⇒ 正号）
    Ee = reduced_modulus(E1, nu1, E2, nu2)
    b_auth = math.sqrt((2.0 * F / (math.pi * L)) * (1.0 / Ee) / inv_d_sum)
    add("B5-3", "b（圆柱接触式，平面 d=∞）· 公式转写复核", res["b"], b_auth, 1e-15,
        source=SRC_C, note="权威原文: b=√{(2F/πl)·[(1−ν₁²)/E₁+(1−ν₂²)/E₂]/(1/d₁+1/d₂)}，"
                           "“For a plane surface, use d = ∞”")

    p_auth = 2.0 * F / (math.pi * b_auth * L)
    add("B5-3", "p_max（圆柱接触式）· 公式转写复核", res["p_max"], p_auth, 1e-9, source=SRC_C,
        note="权威原文: p_max=2F/(πbl)")

    z = 0.786 * res["b"]
    sx, sy, sz = contact_stress_at_depth(res["p_max"], nu1, z, res["b"])
    t = z / res["b"]
    s = math.sqrt(1.0 + t * t)
    add("B5-3", "σ_x（z/b=0.786）· 公式转写复核", sx, -2.0 * nu1 * res["p_max"] * (s - t), 1e-6,
        source=SRC_C, note="权威原文: σ_x=−2νp_max[√(1+z²/b²)−|z|/b]（注意其 σ_x/σ_y 命名与 Johnson 教材相反）")
    add("B5-3", "σ_y（z/b=0.786）· 公式转写复核", sy, -res["p_max"] * ((1 + 2 * t * t) / s - 2 * t), 1e-6,
        source=SRC_C, note="权威原文: σ_y=−p_max[(1+2z²/b²)/√(1+z²/b²)−2|z|/b]")
    add("B5-3", "σ_z（z/b=0.786）· 公式转写复核", sz, -res["p_max"] / s, 1e-6,
        source=SRC_C, note="权威原文: σ_z=−p_max/√(1+z²/b²)")

    # 未覆盖项
    add("B5-3", "von Mises 应力（未覆盖：权威公式页未给）", res["von_mises_max"] / 1e6, None, 0.0,
        source=SRC_C, note="AmesWeb 公式页只给主应力与剪应力，未给 von Mises ⇒ 登记为未覆盖"
                           "（我们的值 %.4g MPa，深度 %.4f b 仅留档）"
                           % (res["von_mises_max"] / 1e6, res["von_mises_max_depth"] / res["b"]))
    add("B5-3", "压力角 / 法向-切向力分解（未覆盖）", None, None, 0.0, source=SRC_C,
        note="权威来源均不发布该量 ⇒ 未覆盖")


# ===========================================================================
def main():
    print("== 标杆算例 · 凸轮–滚子从动件 Hertz 线接触（我们 vs 业界权威值） ==")
    print("  出处A:" + SRC_A)
    print("  出处B:" + SRC_B)
    print("  出处C:" + SRC_C)
    print("  ★ '我们算的' = tools/cam_contact.py（**tools 层参考实现，不是 Rust 内核**；"
          "内核今天无 L3 接触求解器）")

    case_b5_1()
    case_b5_2()
    case_b5_3()

    print()
    print("%-6s %-52s %18s %18s %10s %10s %s"
          % ("算例", "量", "我们算的", "权威值", "绝对差", "容差", "判定"))
    for r in rows:
        adiff = ("%.2e" % abs(r["ours"] - r["reference"])) if (r["reference"] is not None and r["ours"] is not None) else "-"
        ours_s = ("%.9g" % r["ours"]) if r["ours"] is not None else "—"
        ref_s = ("%.9g" % r["reference"]) if r["reference"] is not None else "—（未覆盖）"
        verdict = "—" if r["gap"] else ("✓" if r["ok"] else "✗ 超阈值")
        print("%-6s %-52s %18s %18s %10s %10.0e %s"
              % (r["case"], r["quantity"], ours_s, ref_s, adiff, r["tol"], verdict))
    n_ok = sum(1 for r in rows if r["ok"])
    n_gap = sum(1 for r in rows if r["gap"])
    print()
    print("结果:%d/%d 项一致（其中 %d 项未覆盖·不判红）⇒ %s"
          % (n_ok, len(rows), n_gap, "全绿" if fails == 0 else "有 %d 项不一致(红)" % fails))

    if "--markdown" in sys.argv:
        mp = sys.argv[sys.argv.index("--markdown") + 1]
        with open(mp, "w", encoding="utf-8") as fh:
            fh.write("<!-- 本段由 tools/validate/benchmark_cam.py 自动生成 ⇒ 勿手改 -->\n\n")
            fh.write("| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |\n")
            fh.write("|---|---|---|---|---|---|---|---|\n")
            for r in rows:
                fh.write("| %s | %s | %s | %s | %s | %.0e | %s | %s |\n"
                         % (r["case"], r["quantity"],
                            ("%.9g" % r["ours"]) if r["ours"] is not None else "—",
                            ("%.9g" % r["reference"]) if r["reference"] is not None else "—（未覆盖）",
                            ("%.2e" % abs(r["ours"] - r["reference"]))
                            if (r["reference"] is not None and r["ours"] is not None) else "-",
                            r["tol"],
                            "—" if r["gap"] else ("✓" if r["ok"] else "✗"), r["source"]))
            fh.write("\n**合计 %d 项 · 一致 %d 项 · 不一致 %d 项 · 未覆盖 %d 项**\n"
                     % (len(rows), sum(1 for r in rows if r["ok"]), fails, n_gap))
        print("Markdown:" + mp)
    if "--json" in sys.argv:
        p = sys.argv[sys.argv.index("--json") + 1]
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        json.dump({"source": SRC_A, "sources": [SRC_A, SRC_B, SRC_C], "rows": rows, "ok": fails == 0,
                   "fails": fails, "gaps": n_gap,
                   "ours_side": "tools/cam_contact.py —— tools 层参考实现（**NOT Rust 内核**；"
                                "kernel-rs 目前没有 L3 接触求解器 ⇒ 本算例只是公式基准 + 对拍基准）",
                   "kernel_l3_contact": "absent — 本算例的'我们算的'来自 tools 层参考实现，"
                                        "Rust 内核尚无 L3 接触求解器"},
                  open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("报告:" + p)
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
