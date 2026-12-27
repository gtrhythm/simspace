# -*- coding: utf-8 -*-
# ============================================================================
# 移植登记(A2 网格真值任务 · 2026-12-27)
#   上游(只读源树): /simspace-root/projects/simspace-apps/flap-plane/lib/parts_geom.py
#   上游 sha256: 见 tools/geom/UPSTREAM.sha256(逐字节)
#   移植方式: **逐行拷贝,无逻辑改写**;仅做两处**路径解耦**(见下方 PORT-NOTE):
#     PORT-NOTE-1: HERE/APP/PARTS_JSON/DERIVED_JSON 重定向到本 app(apps/flap-plane)
#     PORT-NOTE-2: sys.path.insert 指向本目录(找 gear_math)
#   真源同一性: apps/flap-plane/design/*.json 与源树 design/*.json sha256 逐字节相同(已核)
# ============================================================================
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gear_math.py —— 设备 A 齿轮传动的**生产级**算式(应用侧自持,ADR-0040 §3"几何全部外置")

★ **为什么应用侧要自己算一遍**:
  框架侧的 `projects/simspace/tools/gear_design.py` 是**只读**的(本轮不许改框架),
  而它有两个**实测出来的边界**:
    ① 它**不读 `profile_shift`** ⇒ 变位齿轮的**根切判定永远按 x=0 算**;
    ② 它的**方案对比表把 Ft 固定住**(各方案用同一个 Ft)⇒ 表里的 σ_H 不是各方案自己的值。
  ⇒ 所以**权威的齿轮结论由本文件给出**(框架只判比值),框架那份留作**交叉校核**。
  ⇒ 边界写进 `docs/GAPS.md` GAP-12。

★ **算的是真东西**:
  * 20° 渐开线工作齿廓(支持**变位 x**)—— 逐点输出(基圆→分度圆→齿顶圆);
  * 齿根过渡 = **相切圆角 ρ=0.38m**(与滚刀包络的摆线差在**边界 1**里写明);
  * 根切(z_min / x_min)、齿顶干涉、**齿根圆 vs 轴径**、重合度 ε_α、侧隙、中心距;
  * ISO 6336 风格齿面接触 + Lewis 齿根弯曲(每个系数都打印,便于照标准复核);
  * **每个方案都重算自己的 Ft**(载荷一样 ⇒ T_pinion 一样 ⇒ Ft 随 d₁ 变)。

★ 只用标准教科书公式,不含"魔法数"。
"""
import math

ALPHA = math.radians(20.0)      # 标准压力角
HA_STAR = 1.0                   # 标准齿高系数 h_a* = 1·m
HF_STAR = 1.25                  # 标准齿根高系数 h_f* = 1.25·m
RHO_FACTOR = 0.38               # 齿根曲率半径系数 ρ_f = 0.38·m
G_ACC = 9.81

#: 齿轮材料库(强度限值与工艺)—— 与施工单 §4.1 一致
MATERIALS = {
    "渗碳钢-20CrMnTi": dict(
        case_hardness="58~62 HRC", core="30~40 HRC",
        sigma_Hlim=1380.0, sigma_Flim=460.0,
        treatment="渗碳淬火 + 低温回火 180±10 °C,齿面磨削",
        blank="棒料",
        precision="ISO 1328-2 8 级",
        note="卷扬常用:小模数、高接触疲劳优先渗碳"),
    "调质钢-42CrMo": dict(
        case_hardness="—", core="241~286 HB",
        sigma_Hlim=730.0, sigma_Flim=275.0,
        treatment="调质(淬火 + 高温回火),齿面滚切",
        blank="棒料",
        precision="ISO 1328-2 9 级",
        note="接触疲劳不足,只适合低载/低速"),
}


def inv(a):
    """渐开线函数 inv(α) = tanα − α。"""
    return math.tan(a) - a


def _wrap_pi(a):
    """把角度折到 (−π, π]。"""
    while a <= -math.pi:
        a += 2.0 * math.pi
    while a > math.pi:
        a -= 2.0 * math.pi
    return a


class SpurGear(object):
    """标准 20° 渐开线直齿轮(**支持变位 x**)。

    齿廓:
      * **工作齿廓** = 渐开线,ψ(r) = s/(2r) + inv(α) − inv(α_r),α_r = acos(r_b/r);
      * **齿根过渡** = 半径 ρ=0.38m 的**相切圆角**(工程常用做法;严格摆线要在 CAM 里
        按滚刀齿条包络生成 —— 见施工单 §6.2 边界 1)。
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

    # -- 渐开线 ------------------------------------------------------------
    def involute_angle(self, r):
        """半径 r 处的工作齿廓极角(相对齿中心线)。r < r_b ⇒ None(渐开线不存在)。"""
        if r < self.rb - 1e-12:
            return None
        t = math.sqrt(max((r / self.rb) ** 2 - 1.0, 0.0))
        return self.psi_pitch + inv(self.alpha) - (t - math.atan(t))

    def involute_point(self, r):
        a = self.involute_angle(r)
        if a is None:
            return None
        return (r * math.cos(a), r * math.sin(a))

    def flank_angle(self, r):
        """工作齿廓在 r 处的极角(**只算精确渐开线段**)。"""
        return self.involute_angle(r)

    # -- 齿根过渡 ----------------------------------------------------------
    def root_transition(self):
        """齿根过渡 = **半径 ρ 的相切圆角**(+ 必要时的一段**径向延伸**)。

        ★ 两种情形(由齿根圆 rf 与基圆 rb 的相对位置决定):

        ① **rf ≥ rb**(齿根圆在基圆之外):渐开线一直存在到齿根圆之上 ⇒
           圆角 = 与**渐开线**相切、且与齿根圆外切的圆。
           解法:二分求 r_j 使 |P(r_j)+ρ·n̂(r_j)| = rf+ρ。

        ② **rf < rb**(齿根圆在基圆之内,小齿数/深齿根):基圆以下没有渐开线 ⇒
           先沿 ψ_b 方向**径向延伸**到 t = √((rf+ρ)²−ρ²),再用与该**径向线**相切、
           且与齿根圆外切的圆角。
           ★ 前提:t ≤ r_b;否则这个圆角"装不下" ⇒ **必须减小 ρ**:
               ρ ≤ (r_b² − r_f²) / (2 r_f)   ← 这是**可制造性约束**,会记账。

        ★ 齿根过渡是"相切圆弧",**不是**滚刀包络的摆线(施工单 §6.2 边界 1)。

        返回 dict:
          * `center`: 圆角圆心;`tang_inv`: (r_j, ψ_j) 圆角与渐开线(或径向线)的切点;
          * `root_pt`: 圆角与齿根圆的切点;`rho`: 实际用的圆角半径;
          * `rho_reduced`: 是否因为"装不下"而减小了 ρ;`radial`: 径向延伸段(可为 None)。
        """
        rho = self.rho
        out = dict(radial=None, tang_radial=None, tang_inv=None, rho=rho,
                   rho_reduced=False, center=None, root_pt=None)

        if self.rf >= self.rb:
            # ---- ① 圆角与渐开线相切 ----
            sol = self._solve_fillet(rho)
            if sol is None:
                for k in range(1, 40):
                    rho2 = self.rho * (1.0 - 0.025 * k)
                    sol = self._solve_fillet(rho2)
                    if sol is not None:
                        rho = rho2
                        out["rho_reduced"] = True
                        break
            if sol is None:
                a = self.involute_angle(max(self.rb, self.rf))
                out.update(tang_inv=(max(self.rb, self.rf), a),
                           root_pt=(self.rf * math.cos(a), self.rf * math.sin(a)))
                return out
            r_j, oc = sol
            out.update(rho=rho, center=oc,
                       tang_inv=(r_j, self.involute_angle(r_j)),
                       root_pt=(self.rf * oc[0] / math.hypot(*oc),
                                self.rf * oc[1] / math.hypot(*oc)))
            return out

        # ---- ② 径向延伸 + 圆角 ----
        rho_max = (self.rb ** 2 - self.rf ** 2) / (2.0 * self.rf)
        if rho > rho_max:
            rho = rho_max
            out["rho_reduced"] = True
        psi_b = self.involute_angle(self.rb)
        c, s = math.cos(psi_b), math.sin(psi_b)
        rr = self.rf + rho
        t = math.sqrt(max(rr * rr - rho ** 2, 0.0))
        ox, oy = t * c + rho * s, t * s - rho * c
        out.update(rho=rho, center=(ox, oy),
                   radial=(self.rb, psi_b, t),
                   tang_radial=(t * c, t * s),
                   tang_inv=(t, psi_b),
                   root_pt=(self.rf * ox / math.hypot(ox, oy),
                            self.rf * oy / math.hypot(ox, oy)))
        return out

    def _solve_fillet(self, rho):
        """求"与渐开线相切、且与齿根圆外切"的圆角圆心(二分);无解返回 None。"""
        lo, hi = self.rb, self.ra

        def f(r):
            p = self.involute_point(r)
            n = self._flank_normal(r)
            return math.hypot(p[0] + rho * n[0], p[1] + rho * n[1]) \
                - (self.rf + rho)
        if f(lo) > 0:
            return None
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if f(mid) < 0:
                lo = mid
            else:
                hi = mid
        r_j = 0.5 * (lo + hi)
        p = self.involute_point(r_j)
        n = self._flank_normal(r_j)
        return (r_j, (p[0] + rho * n[0], p[1] + rho * n[1]))

    def _flank_normal(self, r):
        """工作齿廓在 r 处的**单位法向**,指向齿槽一侧(远离齿中心线)。

        ★ 渐开线在基圆处的切线是**径向**的 ⇒ 法向是**切向**的 ⇒ 齿根圆角的
          圆心在基圆附近是"沿切向"偏移的(这正是"径向延伸"构造的来源)。
        """
        a = self.involute_angle(r)
        if a is None:
            raise ValueError("r < r_b")
        h = 1e-6
        if r + h <= self.ra:
            r2 = r + h
            a2 = self.involute_angle(r2)
        else:                                  # 齿顶处用后向差分
            r2 = r - h
            a2 = self.involute_angle(r2)
        p = (r * math.cos(a), r * math.sin(a))
        q = (r2 * math.cos(a2), r2 * math.sin(a2))
        tx, ty = q[0] - p[0], q[1] - p[1]
        L = math.hypot(tx, ty)
        if L == 0:
            return (0.0, 0.0)
        tx, ty = tx / L, ty / L
        # 法向 = 切向转 ±90°;挑**远离齿中心线**的那个(角度绝对值变大)
        nx, ny = -ty, tx
        if abs(a) < 1e-9:
            return (nx, ny)
        if nx * math.cos(a) + ny * math.sin(a) < 0:
            nx, ny = -nx, -ny
        return (nx, ny)

    def _fillet_arc(self, oc, th_root, th_other, steps, rho):
        """圆角弧:从 θ_root 走到 θ_other,取**半径单调**的那一侧。

        ★ 圆角弧有两个可能的走向(短弧/长弧)⇒ 用"半径单调"来挑,
          免得画出折返的轮廓。
        """
        def sweep(delta):
            pts = []
            for k in range(steps + 1):
                f = k / float(steps)
                th = th_root + delta * f
                px = oc[0] + rho * math.cos(th)
                py = oc[1] + rho * math.sin(th)
                pts.append((math.hypot(px, py), math.atan2(py, px)))
            return pts

        d1 = _wrap_pi(th_other - th_root)
        for delta in (d1, d1 - 2.0 * math.pi, d1 + 2.0 * math.pi):
            pts = sweep(delta)
            radii = [r for (r, _a) in pts]
            diffs = [radii[i + 1] - radii[i] for i in range(len(radii) - 1)]
            if all(x >= -1e-9 for x in diffs) or all(x <= 1e-9 for x in diffs):
                return pts
        return sweep(d1)

    # -- 一个完整齿的轮廓(右齿根 → 右齿面 → 齿顶 → 左齿面 → 左齿根) ------
    def tooth_profile(self, flank_steps=14, tip_steps=5, fillet_steps=7):
        """一个齿的轮廓点,**(kind, r, a)** —— a = 相对齿中心线的极角(弧度)。

        kind ∈ {fillet, involute, tip} ⇒ **自检能逐点判定"这一段是不是精确渐开线"**
        (而不是靠半径猜)。

        顺序:右齿根圆切点 → 圆角 → 右工作齿廓 → 齿顶弧 →
              左工作齿廓 → 圆角 → 左齿根圆切点。
        """
        rt = self.root_transition()
        pts = []

        def add(kind, r, a):
            pts.append((kind, r, a))

        # ---- 右侧(齿根 → 齿顶) ----
        if rt["center"] is not None:
            oc = rt["center"]
            rho = rt["rho"]
            ang_oc = math.atan2(oc[1], oc[0])
            rj, aj = rt["tang_inv"]
            pj = (rj * math.cos(aj), rj * math.sin(aj))
            th_other = math.atan2(pj[1] - oc[1], pj[0] - oc[0])
            for (r, a) in self._fillet_arc(oc, ang_oc + math.pi, th_other,
                                            fillet_steps, rho):
                add("fillet", r, a)
            if rt["radial"] is not None:
                rb, psi_b, t = rt["radial"]
                add("radial", rb, psi_b)
                r_start = rb
            else:
                r_start = rj
        else:
            r_start = max(self.rb, self.rf)

        # 工作齿廓(精确渐开线)—— 跳过与前一点重合的那个(接点)
        for i in range(flank_steps + 1):
            r = r_start + (self.ra - r_start) * i / float(flank_steps)
            a = self.involute_angle(r)
            if a is None:
                continue
            if pts and abs(r - pts[-1][1]) < 1e-12 and abs(a - pts[-1][2]) < 1e-12:
                continue
            add("involute", r, a)

        right = list(pts)

        # 齿顶弧(只走一次)
        tip_a = self.involute_angle(self.ra)
        tip = []
        for k in range(1, tip_steps):
            f = k / float(tip_steps)
            tip.append(("tip", self.ra, tip_a + (-2.0 * tip_a) * f))

        # ---- 左侧(镜像;**不含齿顶弧**) ----
        left = [(kind, r, -a) for (kind, r, a) in reversed(right)]
        return right + tip + left

    # -- 齿根弦厚(齿根悬臂梁的几何真源,P-G1b)-----------------------------
    def tooth_root_chord(self):
        """齿根圆处一个齿的**弦厚**(mm)—— 齿根悬臂梁截面高度 t 的真源。

        ★ 取法:齿根过渡与齿根圆的切点(root_pt)的极角 = 齿在齿根圆处的
          **半角**(轮廓关于齿中心线镜像对称)⇒ 弦厚 t = 2·r_f·sin(半角)。
          这比「齿厚 ≈ πm/2」诚实:πm/2 是**分度圆**齿厚,z12 的齿根弦厚
          实测更小(≈1.4 mm),悬臂梁 k=3EI/t³ 对 t 是**三次方**敏感 ⇒
          用分度圆齿厚会高估 k 约 1.6 倍(P-G3 组1 实测:这恰好是现有判据
          摸不到的误差敞口 ⇒ 本轮把 k 的几何出处立真)。
        """
        rt = self.root_transition()
        rp = rt["root_pt"]
        if rp is None:
            raise ValueError("齿根过渡未解出(root_pt 缺失)")
        half = abs(math.atan2(rp[1], rp[0]))
        return 2.0 * self.rf * math.sin(half)

    # -- 整齿轮的闭合轮廓(CAD 用) -----------------------------------------
    def outline(self, flank_steps=14, tip_steps=5, fillet_steps=7, root_steps=6,
                phase_deg=0.0):
        """整齿轮的**闭合**二维轮廓点列[(x, y)](逆时针)。

        ★ 相位 phase_deg(度,P-G1b 新增):整个齿组绕原点旋转该角度。
          `phase_deg=0` 时**齿中心线沿 +X**(第 0 个齿在角度 0)——与旧口径一致;
          相位 ≠ 0 时第 0 个齿的中心在角度 phase_deg。
          相位的**解算**(哪一对齿轮偏多少)由 `parts_geom.solve_gear_phases`
          按 `design/derived.json` 的两轴坐标从几何推出,不在这里硬编。

        齿与齿之间用**齿根圆弧**连接(齿根圆切点 → 下一齿的齿根圆切点)。
        """
        tooth = self.tooth_profile(flank_steps, tip_steps, fillet_steps)
        # 齿廓的首尾两点都在齿根圆上
        r_root = tooth[0][1]
        a_first = tooth[0][2]
        a_last = tooth[-1][2]
        step = 2.0 * math.pi / self.z
        pts = []
        phase = math.radians(phase_deg)
        for i in range(self.z):
            # ★ 齿廓内部的极角是**单调下降**的(齿根 → 齿顶 → 齿根)⇒
            #   整圈按**顺时针**走:第 i 个齿的基准角 = phase − i·step。
            base = phase - i * step
            for (_kind, r, a) in tooth:
                ang = base + a
                pts.append((r * math.cos(ang), r * math.sin(ang)))
            # 齿根圆弧:从本齿的左切点(base+a_last)到下一齿的右切点(base−step+a_first)
            a0 = base + a_last
            a1 = base - step + a_first
            if root_steps > 0:
                for k in range(1, root_steps + 1):
                    f = k / float(root_steps)
                    ang = a0 + (a1 - a0) * f
                    pts.append((r_root * math.cos(ang), r_root * math.sin(ang)))
        # ★ 去掉**重复的相邻点**(圆角与渐开线的接点会被记两次)——
        #   OCCT 的 Polyline 遇到零长线段会直接失败。
        out = []
        for p in pts:
            if out and math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) < 1e-9:
                continue
            out.append(p)
        if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-9:
            out.pop()
        return out

    # -- 可制造性 ----------------------------------------------------------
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


# ---------------------------------------------------------------- 啮合 ------


def mesh_analysis(g1, g2, target_backlash_bn=0.08):
    """一级外啮合的几何分析(标准公式)。"""
    a = (g1.d + g2.d) / 2.0 + (g1.x + g2.x) * g1.m
    a0 = (g1.d + g2.d) / 2.0
    pb = math.pi * g1.m * math.cos(g1.alpha)
    cos_aw = a0 * math.cos(g1.alpha) / a
    aw = math.acos(max(-1.0, min(1.0, cos_aw)))
    t1p = g1.rb * math.tan(aw)
    pt2 = g2.rb * math.tan(aw)
    g1_tip = math.sqrt(max(g1.ra ** 2 - g1.rb ** 2, 0.0))
    g2_tip = math.sqrt(max(g2.ra ** 2 - g2.rb ** 2, 0.0))
    pa = g1_tip - t1p
    pr = g2_tip - pt2
    eps = (pa + pr) / pb
    interference = (g1_tip > (t1p + pt2 + g2_tip))
    tip_gap = (t1p + pt2 + g2_tip) - g1_tip
    d_s = target_backlash_bn / (2.0 * math.cos(g1.alpha))
    return dict(
        a_mm=a, a0_mm=a0, delta_a_mm=a - a0,
        base_pitch_mm=pb, alpha_w_deg=math.degrees(aw),
        path_of_approach_mm=pa, path_of_recess_mm=pr,
        eps_alpha=eps,
        tip_interference=interference, tip_gap_mm=tip_gap,
        s1_pitch_mm=g1.s, s2_pitch_mm=g2.s,
        target_backlash_bn_mm=target_backlash_bn,
        tooth_thinning_each_mm=d_s,
        s1_spec_mm=g1.s - d_s, s2_spec_mm=g2.s - d_s,
    )


# ---------------------------------------------------------------- 强度 ------


def lewis_form_factor(z, alpha=ALPHA):
    """Lewis 齿形系数(20° 全齿高,标准近似):Y = 0.154 − 0.912/z。"""
    return 0.154 - 0.912 / float(z)


def rating(g1, g2, Ft, material):
    """接触 + 弯曲校核(ISO 6336 风格 + Lewis 交叉校核)。

    ★ 单位约定:b、d 用 **mm**、F 用 **N** ⇒ σ 直接是 MPa。
    ★ 每个系数都返回出来 —— 便于照 ISO 6336-1/2/3 原文逐条复核。
    """
    m, b, d1 = g1.m, g1.b, g1.d
    z1, u = g1.z, g2.z / float(g1.z)
    eps = mesh_analysis(g1, g2)["eps_alpha"]

    ZE = 189.8                                  # N/mm² 钢/钢(ISO 6336-2 表值)
    ZH = 2.5 * math.cos(g1.alpha)               # 节点区域系数(直齿)
    if eps >= 1.0:
        ZEps = math.sqrt((4.0 - eps) / 3.0)
    elif 4.0 * eps - 1.0 > 0.0:
        ZEps = math.sqrt((4.0 * eps - 1.0) / 3.0)
    else:
        ZEps = 0.0
    Zbeta = 1.0
    sigma_H = ZE * ZH * ZEps * Zbeta * math.sqrt(Ft / (b * d1) * (u + 1.0) / u)

    Y = lewis_form_factor(z1)
    YM = 1.0 + 0.6 * (m / g1.rho) ** 0.3       # 齿根应力集中系数(ISO 6336 公式)
    sigma_F = Ft / (b * m) * Y * YM

    return dict(
        Ft_N=Ft, m_mm=m, b_mm=b, d1_mm=d1, z1=z1, ratio=u, eps_alpha=eps,
        contact=dict(ZE=ZE, ZH=ZH, ZEps=ZEps, Zbeta=Zbeta,
                     sigma_H_MPa=sigma_H, sigma_Hlim_MPa=material["sigma_Hlim"],
                     SF=material["sigma_Hlim"] / sigma_H),
        bending_lewis=dict(Y=Y, YM=YM, rho_f_mm=g1.rho,
                           sigma_F_MPa=sigma_F,
                           sigma_Flim_MPa=material["sigma_Flim"],
                           SF=material["sigma_Flim"] / sigma_F),
    )


# ---------------------------------------------------------------- 载荷链 ----


def load_chain(payload_kg, r_drum_m, ratio, eff, motor_kt, motor_i_rated):
    """负载 → 扭矩链 ⇒ 各方案的 Ft(**每个方案重算自己的 d₁**)。

    T_load = m·g·r_drum ;  T_pinion = T_load/(i·η) ;  Ft = 2·T_pinion/d₁
    """
    T_load = payload_kg * G_ACC * r_drum_m
    T_pinion = T_load / (ratio * eff)
    T_motor_rated = motor_kt * motor_i_rated
    T_out_rated = T_motor_rated * ratio * eff
    return dict(T_load_Nm=T_load, T_pinion_Nm=T_pinion,
                T_motor_rated_Nm=T_motor_rated, T_out_rated_Nm=T_out_rated,
                torque_sf=T_out_rated / T_load)


def ft_for(gear, load):
    """给定齿轮副与载荷链 ⇒ 该方案的切向力(N)。

    ★ d 用**米**换算(T 是 N·m)⇒ Ft = 2·T/d。
    """
    return 2.0 * load["T_pinion_Nm"] / (gear.d / 1000.0)


# ---------------------------------------------------------------- 方案 ------


def evaluate_variant(label, z1, z2, module, b, x1, x2, shaft_d, material, load,
                     note=""):
    """评估一个齿轮副方案(**Ft 按该方案自己的 d₁ 重算**)。"""
    g1 = SpurGear(z1, module, b, x=x1, name="pinion")
    g2 = SpurGear(z2, module, b, x=x2, name="gear")
    mesh = mesh_analysis(g1, g2)
    Ft = ft_for(g1, load)
    rt = rating(g1, g2, Ft, material)
    z_min = g1.z_min()
    x_min = g1.x_min()
    x_need = (shaft_d / module - (z1 - 2.0 * HF_STAR)) / 2.0
    undercut = (g1.z < z_min) and (x1 < x_min - 1e-9)
    return dict(
        label=label, note=note,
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
        Ft_N=Ft,
        sigma_H=rt["contact"]["sigma_H_MPa"], SF_H=rt["contact"]["SF"],
        sigma_F=rt["bending_lewis"]["sigma_F_MPa"], SF_F=rt["bending_lewis"]["SF"],
        s1_spec=mesh["s1_spec_mm"], s2_spec=mesh["s2_spec_mm"],
        ok=(not undercut) and (g1.root_dia(x1) > shaft_d)
           and not mesh["tip_interference"] and mesh["eps_alpha"] >= 1.2
           and rt["contact"]["SF"] >= 2.0,
    )
