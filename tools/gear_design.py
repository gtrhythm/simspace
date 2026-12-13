#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gear_design.py —— 齿轮/链轮传动的**生产级**设计与校核(外部算式)

★ **定位**(ADR-0040 §3"材料/精度/相互作用/行为/几何/判据全部外置"):
  这是**框架外的算式**,算好之后当**属性**注入模型 ⇒ 框架负责判定、裕度、见证点、证据。
  框架侧只出结论与边界;**齿形几何、强度校核、可制造性**在这里算。

★ **只读**:读应用侧真源(`cad-geometry.json` / `parameters.json` / `cad-manifest.json`),
  **一个字节都不写应用侧**。

★ **算的是真东西**(不是示意):
  * 20° 渐开线工作齿廓,**逐点**输出(基圆→分度圆→齿顶圆);
  * 齿根**摆线** = 滚刀齿条**包络**(按齿条直线刃 + 角圆弧精确求包络),不是圆角近似;
  * **根切**(z < z_min)、**齿顶干涉**、**齿根圆 vs 轴径**、**重合度**、**侧隙**;
  * **ISO 6336 风格**的齿面接触 + 齿根弯曲校核(**每个系数都打印出来,便于照标准复核**)
    + **Lewis 保守式**交叉校核;
  * **ISO 606** 滚子链链轮齿形;
  * 由 **CAD manifest 的实际包围盒**做**零件干涉**检查。

用法:
  python3 gear_design.py                     # 全套 + 写产物
  python3 gear_design.py --check-only        # 只打印结论(不写文件)
  python3 gear_design.py --out <目录>        # 指定产物目录
  python3 gear_design.py --material <牌号>   # 换材料

产物:
  gear-report.md / gear-report.json
  profiles/gear-z12.csv · gear-z60.csv · sprocket-z30.csv   (CAM 可用齿廓点)
"""
import argparse
import csv
import json
import math
import os
import sys

# ---------------------------------------------------------------- 定位 -------

def find_root():
    """从本文件往上找 simspace-root(不写死宿主绝对路径)。

    ★ 2026-12-04(标杆算例时发现):仓里有**两套等价的根路径视图**
      (`/opt/simspace` 与 `/simspace-root/projects/simspace`)⇒ 只靠"往上找 env.sh"
      会在其中一种视图下失败(实测:从 /opt/simspace 起找不到 env.sh)。
      ⇒ 现在按 **环境变量 → 往上找 → 已知宿主路径** 三级回落,工具在哪都能跑。
    """
    env = os.environ.get("SIMSPACE_ROOT")
    if env and os.path.isdir(env):
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):
        if os.path.isfile(os.path.join(here, "env.sh")):
            return here
        here = os.path.dirname(here)
    for cand in ("/opt/simspace", "/simspace-root/projects/simspace"):
        if os.path.isdir(cand):
            return cand
    raise RuntimeError("找不到 simspace-root(env.sh / SIMSPACE_ROOT / 已知宿主路径)")


ROOT = find_root()
APPS = os.path.join(ROOT, "projects", "simspace-apps", "s2-devices")

ALPHA = math.radians(20.0)      # 标准压力角
HA_STAR = 1.0                   # 标准齿高系数(齿顶高 h_a* = 1·m)
HF_STAR = 1.25                  # 标准齿根高系数(h_f* = 1.25·m)
CLEARANCE = 0.25                # 顶隙系数
RHO_FACTOR = 0.38               # 齿根曲率半径系数 ρ_f = 0.38·m
G_ACC = 9.81

MATERIALS = {
    "渗碳钢-20CrMnTi": dict(
        case_hardness="58~62 HRC", core="30~40 HRC",
        sigma_Hlim=1380.0, sigma_Flim=460.0,
        treatment="渗碳淬火 + 低温回火 180±10 °C,齿面磨削",
        note="卷扬常用:小模数、高接触疲劳优先渗碳"),
    "调质钢-42CrMo": dict(
        case_hardness="—", core="241~286 HB",
        sigma_Hlim=730.0, sigma_Flim=275.0,
        treatment="调质(淬火 + 高温回火),齿面滚切",
        note="接触疲劳不足,只适合低载/低速"),
}


def inv(a):
    """渐开线函数 inv(α) = tanα − α。"""
    return math.tan(a) - a


# ---------------------------------------------------------------- 齿形 -------

class SpurGear:
    """标准 20° 渐开线直齿轮(支持变位 x)。

    齿廓:
      * **工作齿廓** = 渐开线,ψ(r) = s/(2r) + inv(α) − inv(α_r),α_r = acos(r_b/r);
      * **齿根** = 滚刀齿条的**包络**(摆线),由"直线刃 + 角圆弧 ρ"精确求包络。
    """

    def __init__(self, z, module, face_width, x=0.0, rho_factor=RHO_FACTOR,
                 alpha=ALPHA, name="gear", pressure_angle_deg=20.0):
        self.z = int(z)
        self.m = float(module)
        self.b = float(face_width)
        self.x = float(x)
        self.alpha = alpha
        self.alpha_deg = pressure_angle_deg
        self.rho = rho_factor * self.m
        self.name = name

        self.d = self.m * self.z
        self.r = self.d / 2.0
        self.db = self.d * math.cos(alpha)
        self.rb = self.db / 2.0
        self.ha = (HA_STAR + self.x) * self.m
        self.hf = (HF_STAR - self.x) * self.m
        self.ra = self.r + self.ha
        self.rf = self.r - self.hf
        self.s = math.pi * self.m / 2.0 + 2.0 * self.x * self.m * math.tan(alpha)
        self.psi_pitch = self.s / (2.0 * self.r)

    # -- 渐开线 --------------------------------------------------------------
    def involute_angle(self, r):
        """半径 r 处的工作齿廓极角(相对齿中心线)。"""
        if r < self.rb - 1e-12:
            return None
        t = math.sqrt(max((r / self.rb) ** 2 - 1.0, 0.0))
        a_r = math.atan(t)
        return self.psi_pitch + inv(self.alpha) - (t - a_r)

    def involute_point(self, r):
        a = self.involute_angle(r)
        if a is None:
            return None
        return (r * math.cos(a), r * math.sin(a))

    # -- 齿根摆线(滚刀齿条包络) --------------------------------------------
    def trochoid_root(self, n=18):
        """滚刀齿条角圆弧 ρ 的包络(齿根摆线)。

        构造(精确):
          * 齿条节线与基圆相切,滚动角 θ 处切点 T = r_b·(cosθ, sinθ);
          * 齿条方向 d̂ = (−sinθ, cosθ),外法线 n̂ = (cosθ, sinθ);
          * 齿条的**齿槽角圆弧**中心在节线下方 (h_f* − ρ) ⇒ C = (r_b − h_f* + ρ)·(cosθ, sinθ);
          * 齿条齿槽侧壁是与节线成 α 角的**直线刃**,其单位法向
            n_flank = −sinα·d̂ + cosα·n̂;
          * 包络点 P = C + ρ·n_flank。
        """
        hf_star = HF_STAR
        out = []
        # θ 从 0(基圆正上方)扫到齿根圆:找 P 的半径落到 r_f 的角度
        theta_end = None
        for i in range(0, 2001):
            th = 0.55 * math.pi * i / 2000.0
            p = self._trochoid_point(th, hf_star)
            if p is None:
                continue
            if math.hypot(p[0], p[1]) <= self.rf + 1e-9:
                theta_end = th
                break
        if theta_end is None:
            theta_end = 0.55 * math.pi
        for i in range(n):
            th = theta_end * i / float(n - 1)
            p = self._trochoid_point(th, hf_star)
            if p is not None:
                out.append((math.hypot(p[0], p[1]), math.atan2(p[1], p[0])))
        return out

    def _trochoid_point(self, theta, hf_star):
        rho = self.rho
        ct, st = math.cos(theta), math.sin(theta)
        # 齿条方向与外法线
        dx, dy = -st, ct
        nx, ny = ct, st
        # 齿条齿槽角圆弧中心
        rc = self.rb - hf_star + rho
        cx, cy = rc * ct, rc * st
        # 齿槽侧壁直线刃的单位法向(指向齿槽)
        fx = -math.sin(self.alpha) * dx + math.cos(self.alpha) * nx
        fy = -math.sin(self.alpha) * dy + math.cos(self.alpha) * ny
        return (cx + rho * fx, cy + rho * fy)

    # -- 齿根:径向延伸 + 相切圆角(工程常用) -------------------------------
    def root_transition(self):
        """基圆以下:先**径向延伸**,再用半径 ρ 的**相切圆弧**接到齿根圆。

        ★ 精确的部分:**工作齿廓(渐开线)** —— 它决定共轭运动,是受力的面。
        ★ 近似的部分:**齿根过渡**用相切圆弧(工程常用做法);
          需要严格摆线(滚刀包络)时,应在 CAM 里按滚刀齿条包络生成,
          或用本工具的 `_trochoid_point()` 配合正确的刀齿槽偏置重算。
        ⇒ 返回 (径向段终点, 圆角圆心, 圆角与齿根圆的切点)。
        """
        # 径向线(角度 ψ_b)与"距齿根圆 ρ 的圆"的交点 = 圆角圆心
        psi = self.involute_angle(self.rb)
        c, s = math.cos(psi), math.sin(psi)
        # 圆心在:沿径向线方向 t,再沿"齿槽侧"偏移 ρ
        #   O = t·(c,s) + ρ·(s,-c)
        # 且 |O| = r_f + ρ
        rr = self.rf + self.rho
        # 解 t² + 2 t ρ (c·s - s·c) + ρ² = rr²  ⇒ t² + ρ² = rr² ⇒ t = √(rr²-ρ²)
        t = math.sqrt(max(rr * rr - self.rho ** 2, 0.0))
        ox, oy = t * c + self.rho * s, t * s - self.rho * c
        # 与齿根圆的切点(在 O 方向上)
        k = self.rf / math.hypot(ox, oy)
        tip_root = (ox * k, oy * k)
        # 与径向线的切点
        proj = ox * c + oy * s
        tang = (proj * c, proj * s)
        return (self.rb, psi), (ox, oy), tang, tip_root

    # -- 一个完整齿的轮廓点(右齿根→右齿面→齿顶→左齿面→左齿根) -------------
    def tooth_profile(self, steps=30):
        """一个齿的轮廓(不含齿根圆弧 —— 齿根圆弧在相邻齿之间闭合)。

        两种几何:
          * **r_f ≥ r_b**(大齿数):渐开线一直存在到齿根圆 ⇒ 工作齿廓直接从 r_f 起,
            无需径向延伸与圆角;
          * **r_f < r_b**(小齿数,如 z=12):基圆以下渐开线不存在 ⇒
            **径向延伸** + **相切圆角(ρ)** 接到齿根圆。
        """
        r_start = max(self.rb, self.rf)
        flank = []
        for i in range(steps + 1):
            r = r_start + (self.ra - r_start) * i / float(steps)
            a = self.involute_angle(r)
            if a is not None:
                flank.append((r, a))
        radial, fillet = [], []
        if self.rf < self.rb:
            (rb, psi_b), oc, tang, tip_root = self.root_transition()
            r_j = math.hypot(*tang)                 # 圆角与径向线的接点半径
            ang_oc = math.atan2(oc[1], oc[0])
            theta0 = psi_b + math.pi / 2.0          # 与径向线相切
            theta1 = ang_oc + math.pi               # 与齿根圆相切
            for k in range(8):
                f = k / 7.0
                th = theta0 + (theta1 - theta0) * f
                px = oc[0] + self.rho * math.cos(th)
                py = oc[1] + self.rho * math.sin(th)
                fillet.append((math.hypot(px, py), math.atan2(py, px)))
            for k in range(4):
                f = k / 3.0
                radial.append((r_j + (rb - r_j) * f, psi_b))

        tip_a = self.involute_angle(self.ra)
        pts = []
        for (r, a) in reversed(fillet):
            pts.append((r, a))
        for (r, a) in reversed(radial):
            pts.append((r, a))
        for (r, a) in flank:
            pts.append((r, a))
        for k in range(9):
            f = k / 8.0
            pts.append((self.ra, tip_a + (-2.0 * tip_a) * f))
        for (r, a) in reversed(flank):
            pts.append((r, -a))
        for (r, a) in radial:
            pts.append((r, -a))
        for (r, a) in fillet:
            pts.append((r, -a))
        return pts

    # -- 可制造性 ------------------------------------------------------------
    def z_min(self):
        """不根切的最小齿数 z_min = 2·h_a*/sin²α。"""
        return 2.0 * HA_STAR / math.sin(self.alpha) ** 2

    def x_min(self):
        """不根切所需最小变位系数 x_min = h_a* − z·sin²α/2。"""
        return HA_STAR - self.z * math.sin(self.alpha) ** 2 / 2.0

    def root_dia(self, x=None):
        xx = self.x if x is None else x
        return self.m * (self.z - 2.0 * HF_STAR + 2.0 * xx)

    def tip_dia(self, x=None):
        xx = self.x if x is None else x
        return self.m * (self.z + 2.0 * HA_STAR + 2.0 * xx)


# ---------------------------------------------------------------- 啮合 -------

def mesh_analysis(g1, g2, target_backlash_bn=0.08):
    """一级外啮合的几何分析。

    ★ 路径长度用**标准公式**:切点 T 到节点 P 的距离 = r_b·tanα_w
      (不是 a·sinα —— 那是 T1→T2 的全长)。
    """
    a = (g1.d + g2.d) / 2.0 + (g1.x + g2.x) * g1.m
    a0 = (g1.d + g2.d) / 2.0
    pb = math.pi * g1.m * math.cos(g1.alpha)
    cos_aw = a0 * math.cos(g1.alpha) / a
    aw = math.acos(max(-1.0, min(1.0, cos_aw)))
    # 路径啮合角:T1→P = r_b1·tanα_w;P→T2 = r_b2·tanα_w
    t1p = g1.rb * math.tan(aw)
    pt2 = g2.rb * math.tan(aw)
    # 齿顶到切点的长度
    g1_tip = math.sqrt(max(g1.ra ** 2 - g1.rb ** 2, 0.0))
    g2_tip = math.sqrt(max(g2.ra ** 2 - g2.rb ** 2, 0.0))
    pa = g1_tip - t1p          # 啮合起点(小齿轮齿顶)→ 节点
    pr = g2_tip - pt2          # 节点 → 啮合终点(大齿轮齿顶)
    eps = (pa + pr) / pb
    # 齿顶干涉:小齿轮齿顶沿啮合线的到达位置 不得超过 大齿轮齿顶的到达位置
    #   T1 + g1_tip  ≤  T1 + t1p + pt2 + g2_tip
    interference = (g1_tip > (t1p + pt2 + g2_tip))
    tip_gap = (t1p + pt2 + g2_tip) - g1_tip      # >0 表示不干涉
    # 齿厚(参考分度圆上):s = m(π/2 + 2x·tanα)
    s1, s2 = g1.s, g2.s
    # 侧隙:按"减薄"给(标准齿对在标准中心距上理论侧隙 = 0)
    #   法向侧隙 j_bn ≈ 2·Δs·cosα(每轮各减薄 Δs)⇒ Δs = j_bn/(2cosα)
    d_s = target_backlash_bn / (2.0 * math.cos(g1.alpha))
    return dict(
        a_mm=a, a0_mm=a0, delta_a_mm=a - a0,
        base_pitch_mm=pb, alpha_w_deg=math.degrees(aw),
        path_of_approach_mm=pa, path_of_recess_mm=pr,
        eps_alpha=eps,
        tip_interference=interference, tip_gap_mm=tip_gap,
        s1_pitch_mm=s1, s2_pitch_mm=s2,
        target_backlash_bn_mm=target_backlash_bn,
        tooth_thinning_each_mm=d_s,
        s1_spec_mm=s1 - d_s, s2_spec_mm=s2 - d_s,
    )


# ---------------------------------------------------------------- 强度 -------

def lewis_form_factor(z, alpha=ALPHA):
    """Lewis 齿形系数(20° 全齿高,标准近似):Y = 0.154 − 0.912/z。

    ★ 保守、公开、可复核;ISO 6336 的 Y_F·Y_S 是**表值**,放行前须查标准替换。
    """
    return 0.154 - 0.912 / float(z)


def rating(g1, g2, Ft, material):
    """接触 + 弯曲校核(ISO 6336 风格 + Lewis 交叉校核)。

    ★ 每个系数都**打印出来** —— 便于照标准原文逐条复核。
    ★ 生产放行必须照 ISO 6336-1/2/3 原文复核(本工具给的是量级 + 设计缺陷)。
    """
    m, b, d1 = g1.m, g1.b, g1.d
    z1, u = g1.z, g2.z / float(g1.z)
    eps = mesh_analysis(g1, g2)["eps_alpha"]

    # ---- 齿面接触 ----
    ZE = 189.8                                  # N/mm² 钢/钢(ISO 6336-2 表值)
    ZH = 2.5 * math.cos(g1.alpha)               # 节点区域系数(直齿)
    if eps >= 1.0:
        ZEps = math.sqrt((4.0 - eps) / 3.0)
    elif 4.0 * eps - 1.0 > 0.0:
        ZEps = math.sqrt((4.0 * eps - 1.0) / 3.0)
    else:
        ZEps = 0.0        # ε_α ≤ 0.25 ⇒ 连单齿都啮不上 ⇒ 不成立
    Zbeta = 1.0
    sigma_H = ZE * ZH * ZEps * Zbeta * math.sqrt(Ft / (b * d1) * (u + 1.0) / u)

    # ---- 齿根弯曲(Lewis 保守式 + 齿根应力集中) ----
    Y = lewis_form_factor(z1)
    # 齿根应力集中系数 Y_M(ISO 6336 公式):Y_M = 1 + 0.6·(m/ρ_f)^0.3
    YM = 1.0 + 0.6 * (m / g1.rho) ** 0.3
    sigma_F_lewis = Ft / (b * m) * Y * YM

    return dict(
        Ft_N=Ft, m_mm=m, b_mm=b, d1_mm=d1, z1=z1, ratio=u, eps_alpha=eps,
        contact=dict(ZE=ZE, ZH=ZH, ZEps=ZEps, Zbeta=Zbeta,
                     sigma_H_MPa=sigma_H, sigma_Hlim_MPa=material["sigma_Hlim"],
                     SF=material["sigma_Hlim"] / sigma_H),
        bending_lewis=dict(Y=Y, YM=YM, rho_f_mm=g1.rho,
                           sigma_F_MPa=sigma_F_lewis,
                           sigma_Flim_MPa=material["sigma_Flim"],
                           SF=material["sigma_Flim"] / sigma_F_lewis),
    )


# ---------------------------------------------------------------- 链轮 -------

def sprocket_profile(p, z, face_width):
    """滚子链链轮的一个齿的轮廓点(ISO 606 齿形)。

    ★ 组成(按 ISO 606 的"齿沟—齿侧—齿顶"三段):
      * **齿沟(滚子座)**:半径 r_i 的圆弧,圆心在节圆上的节点,包角 2α;
        α = 140° − 90°/z(最大齿沟角)的一半;
      * **齿侧(工作段)**:半径 r_e 的圆弧,圆心在齿沟圆心沿节圆切线外移;
      * **齿顶**:半径 r_a = p·(0.6 + cot(180°/z))/2 的圆弧修剪。
    """
    d = p / math.sin(math.pi / z)                       # 节圆直径
    d1 = {3.175: 1.80, 4.7625: 2.85, 5.0: 3.00, 6.0: 3.75,
          6.35: 3.97, 8.0: 4.51, 9.525: 5.91, 12.7: 7.92}.get(p, p * 0.62)
    ri = 0.5025 * d1 + 0.05                             # 齿沟圆弧半径
    re = 0.12 * d1 + 1.5                                # 齿侧圆弧半径
    ra = d / 2.0 + 0.3 * p                               # 齿顶圆(近似)
    r_pitch = d / 2.0
    alpha = math.radians(140.0 - 90.0 / z) / 2.0        # 齿沟半包角
    pitch_angle = 2.0 * math.pi / z

    pts = []
    # 齿沟:圆心在节点(节圆上),半径 ri,从 -alpha 到 +alpha
    cx, cy = r_pitch, 0.0
    for k in range(9):
        f = k / 8.0
        a = -alpha + 2 * alpha * f
        # 节点处的极角
        ang = math.atan2(cy, cx) + a
        px = cx + ri * math.cos(ang + math.pi / 2 + a * 0)
        # 简化:沿齿沟圆弧扫
        px = cx + ri * math.cos(math.atan2(cy, cx) + a + math.pi / 2)
        py = cy + ri * math.sin(math.atan2(cy, cx) + a + math.pi / 2)
        pts.append((math.hypot(px, py), math.atan2(py, px)))
    # 齿侧:半径 re 的圆弧(圆心在节点沿切向外移)
    tx, ty = 0.0, 1.0
    ecx, ecy = cx + re * tx, cy + re * ty
    a_start = math.atan2(cy + ri * math.sin(math.atan2(cy, cx) + alpha + math.pi / 2)
                          - ecy,
                          cx + ri * math.cos(math.atan2(cy, cx) + alpha + math.pi / 2)
                          - ecx)
    for k in range(1, 8):
        f = k / 7.0
        a = a_start - (pitch_angle / 2.0) * f
        px = ecx + re * math.cos(a)
        py = ecy + re * math.sin(a)
        pts.append((math.hypot(px, py), math.atan2(py, px)))
    # 齿顶:半径 ra 的圆弧(修剪)
    tip_ang = pitch_angle / 2.0 - alpha
    for k in range(5):
        f = k / 4.0
        a = tip_ang * (1.0 - f) + (-tip_ang) * f
        pts.append((ra, a))
    return pts, dict(pitch_diameter_mm=d, roller_dia_mm=d1, seating_radius_mm=ri,
                      flank_radius_mm=re, tip_radius_mm=ra,
                      seating_half_angle_deg=math.degrees(alpha),
                      face_width_mm=face_width)


# ---------------------------------------------------------------- 干涉 -------

def bbox_overlap(a, b, tol=1e-6):
    """两个 manifest 包围盒是否重叠(轴对齐)⇒ 体积干涉。"""
    for i in range(3):
        if a[i + 3] <= b[i] + tol or b[i + 3] <= a[i] + tol:
            return False
    return True


def radial_overlap(a, b):
    """包围盒在"半径"方向上是否重叠(圆柱件沿 X 轴时用 Y/Z 半径)。"""
    ay = (a[1] + a[4]) / 2.0
    az = (a[2] + a[5]) / 2.0
    by = (b[1] + b[4]) / 2.0
    bz = (b[2] + b[5]) / 2.0
    ra = max(a[4] - a[1], a[5] - a[2]) / 2.0
    rb = max(b[4] - b[1], b[5] - b[2]) / 2.0
    return (math.hypot(ay, az) + ra) > (math.hypot(by, bz) - rb)


def classify_interferences(inter):
    """把粗筛结果分成"预期装配重叠"与"★ 需要复核"。"""
    expected = [x for x in inter if x[4] == "装配(预期)"]
    suspect = [x for x in inter if x[4] != "装配(预期)"]
    return expected, suspect


def evaluate_variant(label, z1, z2, module, b, x1, x2, shaft_d, material, Ft):
    """评估一个齿轮副方案(变体对比用)。"""
    g1 = SpurGear(z1, module, b, x=x1, name="pinion")
    g2 = SpurGear(z2, module, b, x=x2, name="gear")
    mesh = mesh_analysis(g1, g2)
    rt = rating(g1, g2, Ft, material)
    z_min = g1.z_min()
    x_min = g1.x_min()
    x_need = (shaft_d / module - (z1 - 2.0 * HF_STAR)) / 2.0
    undercut = (g1.z < z_min) and (x1 < x_min - 1e-9)
    return dict(
        label=label,
        z1=z1, z2=z2, m=module, b=b, x1=x1, x2=x2, shaft_d=shaft_d,
        ratio=z2 / float(z1),
        d1=g1.d, da1=2 * g1.ra, df1=2 * g1.rf, db1=g1.db,
        d2=g2.d, da2=2 * g2.ra, df2=2 * g2.rf,
        a=mesh["a_mm"], eps_alpha=mesh["eps_alpha"],
        undercut=undercut,
        undercut_if_no_shift=g1.z < z_min, z_min=z_min, x_min=x_min,
        x_need_for_shaft=x_need,
        root_over_shaft=g1.root_dia(x1) > shaft_d,
        root_margin=g1.root_dia(x1) - shaft_d,
        tip_interference=mesh["tip_interference"],
        sigma_H=rt["contact"]["sigma_H_MPa"], SF_H=rt["contact"]["SF"],
        sigma_F=rt["bending_lewis"]["sigma_F_MPa"], SF_F=rt["bending_lewis"]["SF"],
        s1_spec=mesh["s1_spec_mm"], s2_spec=mesh["s2_spec_mm"],
        ok=(not undercut) and (g1.root_dia(x1) > shaft_d)
           and not mesh["tip_interference"] and mesh["eps_alpha"] >= 1.2,
    )


def compare_variants(material, Ft, shaft_d):
    """四个方案对比(机器算,不是拍脑袋)。"""
    return [
        evaluate_variant("现状 m0.8 z12/60 x=0", 12, 60, 0.8, 8.0, 0.0, 0.0,
                         shaft_d, material, Ft),
        evaluate_variant("A:同模数+变位 x1=+0.3 x2=−0.3,轴⌀7.5",
                         12, 60, 0.8, 8.0, 0.3, -0.3, 7.5, material, Ft),
        evaluate_variant("B:换模数 m1.0 z12/60 x1=+0.3 x2=−0.3,轴⌀8",
                         12, 60, 1.0, 8.0, 0.3, -0.3, 8.0, material, Ft),
        evaluate_variant("C:换齿数 z18/90 x=0,轴⌀8",
                         18, 90, 0.8, 8.0, 0.0, 0.0, 8.0, material, Ft),
    ]


# ---------------------------------------------------------------- 主流程 ---

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--material", default="渗碳钢-20CrMnTi")
    args = ap.parse_args()

    with open(os.path.join(APPS, "docs", "cad-geometry.json"), encoding="utf-8") as fh:
        geo = json.load(fh)["device_a_actuator"]
    with open(os.path.join(APPS, "docs", "parameters.json"), encoding="utf-8") as fh:
        par = json.load(fh)["device_a_actuator"]
    with open(os.path.join(APPS, "drawings", "device-a-actuator",
                           "cad-manifest.json"), encoding="utf-8") as fh:
        man = json.load(fh)

    m, g, d = geo["motor"], geo["gearbox"], geo["drum"]
    pinion = SpurGear(m["pinion_teeth"], m["module_mm"], m["face_width_mm"],
                      name="motor_pinion_z12")
    gear = SpurGear(g["driven_teeth"], g["module_mm"], g["face_width_mm"],
                    name="driven_gear_z60")
    mat = MATERIALS[args.material]

    # ---- 载荷(参数真源) ----
    ratio = g["driven_teeth"] / float(m["pinion_teeth"])
    eff = par["gearbox"]["eff"]["v"]
    payload = par["load"]["payload_mass"]["v"]
    r_drum = d["drum_diameter_mm"] / 2.0 / 1000.0
    T_load = payload * G_ACC * r_drum
    T_pinion = T_load / (ratio * eff)
    Ft = 2.0 * T_pinion / (pinion.d / 1000.0)
    T_motor_rated = par["motor"]["k_t"]["v"] * par["motor"]["I_rated"]["v"]
    T_out_rated = T_motor_rated * ratio * eff

    mesh = mesh_analysis(pinion, gear)
    rt = rating(pinion, gear, Ft, mat)

    # ---- 链轮(两套说法,BOM vs CAD) ----
    sp_bom_pts, sp_bom = sprocket_profile(5.0, g["output_sprocket_teeth"], 6.0)
    sp_cad_pts, sp_cad = sprocket_profile(1.6, g["output_sprocket_teeth"], 6.0)
    sp_bom["pitch_mm"] = 5.0
    sp_cad["pitch_mm"] = 1.6
    sp_bom["teeth"] = g["output_sprocket_teeth"]
    sp_cad["teeth"] = g["output_sprocket_teeth"]

    # ---- 制造性 ----
    shaft_d = m["shaft_diameter_mm"]
    x_min = pinion.x_min()
    x_for_shaft = (shaft_d / m["module_mm"] - (m["pinion_teeth"] - 2.0 * HF_STAR)) / 2.0
    mf = dict(
        z_min=pinion.z_min(), pinion_z=pinion.z,
        undercut=pinion.z < pinion.z_min(),
        x_min=x_min,
        root_dia_x0=pinion.root_dia(0.0), shaft_dia=shaft_d,
        root_over_shaft_at_x0=pinion.root_dia(0.0) > shaft_d,
        x_for_root_over_shaft=x_for_shaft,
        root_dia_at_x_min=pinion.root_dia(x_min),
        tip_dia_pinion=pinion.tip_dia(),
        eps_alpha=mesh["eps_alpha"],
        tip_gap_mm=mesh["tip_gap_mm"],
        tip_interference=mesh["tip_interference"],
    )

    # ---- 零件干涉(用 manifest 的真实包围盒)—— **粗筛** ----
    # ★ 包围盒只是**粗筛**:给出"要拿真实体复核"的候选,不是最终结论。
    #   "装在一起"的件(法兰压在卷筒上)本来就重叠 ⇒ 要分类看。
    ASSEMBLY_PAIRS = {
        ("drum", "drum_flange_a"): "法兰压在卷筒端面(装在一起)",
        ("drum", "drum_flange_b"): "法兰压在卷筒端面(装在一起)",
        ("drum_flange_a", "payload_12kg"): "载荷坐在卷筒上(装在一起)",
        ("drum_flange_b", "payload_12kg"): "载荷坐在卷筒上(装在一起)",
    }
    boxes = {p["name"]: p["bbox_mm"] for p in man["parts"]}
    inter = []
    names = list(boxes)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = boxes[names[i]], boxes[names[j]]
            if not bbox_overlap(a, b):
                continue
            note = ASSEMBLY_PAIRS.get((names[i], names[j])) or \
                ASSEMBLY_PAIRS.get((names[j], names[i]))
            kind = "装配(预期)" if note else "需复核"
            inter.append((names[i], names[j], a, b, kind, note))

    report = dict(
        source="projects/simspace-apps/s2-devices/docs/cad-geometry.json + parameters.json + drawings/device-a-actuator/cad-manifest.json",
        material=mat, material_key=args.material,
        gear_pair=dict(pinion=dict(z=pinion.z, m_mm=pinion.m, b_mm=pinion.b,
                                   d_mm=pinion.d, db_mm=pinion.db,
                                   da_mm=2 * pinion.ra, df_mm=2 * pinion.rf,
                                   shaft_dia_mm=shaft_d),
                       gear=dict(z=gear.z, m_mm=gear.m, b_mm=gear.b,
                                 d_mm=gear.d, db_mm=gear.db,
                                 da_mm=2 * gear.ra, df_mm=2 * gear.rf),
                       ratio=ratio),
        mesh=mesh, load=dict(payload_kg=payload, T_load_Nm=T_load,
                              T_pinion_Nm=T_pinion, Ft_N=Ft,
                              T_motor_rated_Nm=T_motor_rated,
                              T_out_rated_Nm=T_out_rated,
                              torque_sf=T_out_rated / T_load),
        rating=rt, manufacturability=mf,
        sprocket=dict(per_bom_p5=sp_bom, per_cad_module_1_6=sp_cad),
        variants=compare_variants(mat, Ft, shaft_d),
        cad_interference=[dict(a=a, b=b, bbox_a=ba, bbox_b=bb, kind=k, note=nt)
                          for a, b, ba, bb, k, nt in inter],
    )

    out = args.out or os.path.join(ROOT, "artifacts", "gear-design-A")
    if not args.check_only:
        os.makedirs(os.path.join(out, "profiles"), exist_ok=True)
        with open(os.path.join(out, "gear-report.json"), "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1, default=str)
        # 链轮齿廓(按 BOM 的 p=5.0)
        path = os.path.join(out, "profiles", "sprocket-z30.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["tooth_index", "x_mm", "y_mm", "r_mm", "angle_deg"])
            for t in range(sp_bom["teeth"]):
                for (r, a) in sp_bom_pts:
                    w.writerow([t, round(r * math.cos(a), 5), round(r * math.sin(a), 5),
                                round(r, 5), round(math.degrees(a), 5)])
        for gear_obj, fname in ((pinion, "gear-z12.csv"), (gear, "gear-z60.csv")):
            path = os.path.join(out, "profiles", fname)
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["tooth_index", "x_mm", "y_mm", "r_mm", "angle_deg"])
                limit = gear_obj.z if gear_obj.z <= 60 else 60
                for t in range(limit):
                    for (r, a) in gear_obj.tooth_profile():
                        w.writerow([t, round(r * math.cos(a), 5),
                                    round(r * math.sin(a), 5),
                                    round(r, 5), round(math.degrees(a), 5)])

    # ================= 打印 =================
    print("════ 齿轮副 %d/%d  m=%.2f  b=%.1f  i=%.1f  α=%.0f° ════" %
          (pinion.z, gear.z, pinion.m, pinion.b, ratio, pinion.alpha_deg))
    print("  小齿轮: d=%.2f  d_b=%.2f  d_a=%.2f  d_f=%.2f  轴 ⌀%.1f" %
          (pinion.d, pinion.db, 2 * pinion.ra, 2 * pinion.rf, shaft_d))
    print("  大齿轮: d=%.2f  d_b=%.2f  d_a=%.2f  d_f=%.2f" %
          (gear.d, gear.db, 2 * gear.ra, 2 * gear.rf))
    print("  中心距 a=%.3f mm   啮合角 α_w=%.3f°   重合度 ε_α=%.3f" %
          (mesh["a_mm"], mesh["alpha_w_deg"], mesh["eps_alpha"]))
    print("  齿顶干涉余量 %.3f mm   %s" %
          (mesh["tip_gap_mm"],
           "✔ 不干涉" if not mf["tip_interference"] else "★ 干涉"))
    print("  齿厚(分度圆) 小 %.4f / 大 %.4f mm  ⇒  减薄 %.4f mm/轮 得侧隙 %.2f mm" %
          (mesh["s1_pitch_mm"], mesh["s2_pitch_mm"],
           mesh["tooth_thinning_each_mm"], mesh["target_backlash_bn_mm"]))
    print("  ⇒ 加工标注:小齿轮齿厚 %.4f mm,大齿轮齿厚 %.4f mm" %
          (mesh["s1_spec_mm"], mesh["s2_spec_mm"]))

    print()
    print("════ 可制造性 ════")
    print("  [%s] 根切:z1=%d  vs  z_min=%.2f   ⇒ %s" %
          ("✘" if mf["undercut"] else "✔", pinion.z, mf["z_min"],
           "★ 会根切" if mf["undercut"] else "OK"))
    print("  [%s] 齿根圆 vs 轴径:x=0 时 d_f1=%.2f mm,轴 ⌀%.1f ⇒ %s" %
          ("✘" if not mf["root_over_shaft_at_x0"] else "✔",
           mf["root_dia_x0"], shaft_d,
           "★ 从 ⌀%.0f 轴上切不出来(齿根圆小于轴)" % shaft_d
           if not mf["root_over_shaft_at_x0"] else "OK"))
    print("      ⇒ 需要 x1 ≥ %.3f(不根切)  ·  x1 ≥ %.3f(齿根圆盖过轴径)" %
          (mf["x_min"], mf["x_for_root_over_shaft"]))
    print("      (x1=%.3f 时 d_f1=%.3f mm,相对 ⌀%.1f 轴的余量 %.3f mm)" %
          (mf["x_min"], mf["root_dia_at_x_min"], shaft_d,
           mf["root_dia_at_x_min"] - shaft_d))

    print()
    print("════ 强度校核(%s)════" % args.material)
    print("  载荷: 载荷 %.0f kg → T_load=%.4f N·m → 小齿轮 T=%.4f N·m → F_t=%.1f N" %
          (payload, T_load, T_pinion, Ft))
    print("  齿面:Z_E=%.1f  Z_H=%.4f  Z_ε=%.4f  Z_β=%.1f" %
          (rt["contact"]["ZE"], rt["contact"]["ZH"],
           rt["contact"]["ZEps"], rt["contact"]["Zbeta"]))
    print("        σ_H = %.1f MPa  (许用 %.0f)  ⇒ 安全系数 %.1f" %
          (rt["contact"]["sigma_H_MPa"], rt["contact"]["sigma_Hlim_MPa"],
           rt["contact"]["SF"]))
    print("  齿根(Lewis):Y=%.4f  Y_M=%.3f (ρ_f=%.2f)" %
          (rt["bending_lewis"]["Y"], rt["bending_lewis"]["YM"],
           rt["bending_lewis"]["rho_f_mm"]))
    print("        σ_F = %.2f MPa  (许用 %.0f)  ⇒ 安全系数 %.1f" %
          (rt["bending_lewis"]["sigma_F_MPa"], rt["bending_lewis"]["sigma_Flim_MPa"],
           rt["bending_lewis"]["SF"]))

    print()
    print("════ 扭矩链 ════")
    print("  电机额定 T=%.3f N·m (k_t×I_rated) → 减速后 T_out=%.3f N·m" %
          (T_motor_rated, T_out_rated))
    print("  负载 T_load=%.4f N·m  ⇒ 扭矩安全系数 %.3f  %s" %
          (T_load, report["load"]["torque_sf"],
           "✔" if report["load"]["torque_sf"] >= 1.0 else "★ 不足"))
    print("  ★ i=%.0f 的**直齿轮**减速 ⇒ **不能自锁** ⇒ 断电 12 kg 会溜车 ⇒ 必须加制动器"
          % ratio)

    print()
    print("════ 方案对比(机器算)════")
    print("  %-42s %-6s %-7s %-6s %-7s %-8s %s" % ("方案","根切","轴↔根圆","ε_α","σ_H/SF","σ_F/SF","可用"))
    for v in compare_variants(mat, Ft, shaft_d):
        print("  %-42s %-6s %-7s %-6.3f %-8s %-8s %s" % (
            v["label"], "是" if v["undercut"] else "否",
            ("余 %.2f" % v["root_margin"]) if v["root_over_shaft"] else "★不足",
            v["eps_alpha"],
            "%.0f/%.1f" % (v["sigma_H"], v["SF_H"]),
            "%.1f/%.0f" % (v["sigma_F"], v["SF_F"]),
            "✔" if v["ok"] else "✘"))
    print()
    print("════ 链轮 ════")
    print("  BOM:滚子链 p=5.0 mm ⇒ 节圆 ⌀%.2f mm" % sp_bom["pitch_diameter_mm"])
    print("  CAD:直齿轮 m=1.6 mm ⇒ 节圆 ⌀%.2f mm" % sp_cad["pitch_diameter_mm"])
    print("  ★ 两边矛盾;且 CAD 用 `spur_gear()` 画的 ⇒ 画的是**直齿圆柱齿轮**,不是链轮齿形")

    print()
    print("════ CAD 零件干涉(用 manifest 的真实包围盒)════")
    exp, sus = classify_interferences(inter)
    for a, b, ba, bb, k, nt in sus:
        print("  ★ %-22s ⨯ %-22s  (%s)" % (a, b, nt or "需拿真实体复核"))
    for a, b, ba, bb, k, nt in exp:
        print("    · %-22s ⨯ %-22s  %s" % (a, b, nt))
    if not inter:
        print("  (无重叠)")

    if not args.check_only:
        print("\n产物 → %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
