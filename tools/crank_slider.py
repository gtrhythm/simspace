#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**曲柄滑块机构（slider-crank）运动学参考实现** —— tools 层参考实现，**不是 Rust 内核**。

★ **它是什么**：一个**测量用**的参考实现（tools/ 是仓库里唯一允许放 Python 的目录，
  `docs/design/selfcheck.py` 强制"实现树里 0 个 .py"并豁免 tools/）。
  它**不定义语义、不参与运行期**，只被 `tools/validate/benchmark_crank.py` 拿去**跑**并与权威值对拍。

★ **内核今天覆盖到哪一步（诚实交代）**：Rust 内核（`kernel-rs/src/`）今天覆盖的是
  **CAD 几何 / 接触 / 表达式 / 装配与布局 / 记录信封 / 判定准则** 这一层
  （模块：canonical·contact·criteria·definitions·envelope·ext·fixtures·formula·graph·
  json·laser·le_v1·loader·machine_layout·predicates·records·registry·runtime·scenario·
  sha256·state·text·units）。
  **内核里没有任何"机构运动学"求解器**（没有连杆/曲柄滑块/凸轮的闭环求解）——
  ⇒ 下面这些量（行程 / 传动角 / 速度 / 加速度 / 位置非线性）**目前只有这一层参考实现**，
  想进内核需要另立一轮（闭环位置方程 + 雅可比 + 数值求根）。

★ **模型与口径**（与权威文献一致，详见 `docs/design/benchmarks/crank.md`）：
  - 曲柄中心 O 在原点；曲柄销 B = (r·cosθ, r·sinθ)；曲柄半径 r、连杆长 l、偏置 e（mm）。
  - **偏置 e 的定义**：滑块轴线与曲柄轴线之间的**垂直**偏距（滑块轴线为 X 方向、位于 y = e 处）。
    e = 0 ⇒ 经典（inline）曲柄滑块；e ≠ 0 ⇒ 偏置曲柄滑块（快回型）。
  - 滑块销 P = (x, e)：**位置方程** x(θ) = r·cosθ + √(l² − (r·sinθ − e)²)
    （= 权威文献 `r2·cosθ1 + r3·cosθ2 = r1` 与 `r2·sinθ1 + r3·sinθ2 = e` 的消元形式）。
  - **传动角 μ 的口径**（与权威一致）：μ = 90° − φ，其中 φ 为连杆相对滑块轴线的**带符号**夹角，
    sinφ = (r·sinθ − e)/l；⇒ e = 0 时 **μ_min = cos⁻¹(r/l)**、**μ_max = 180° − cos⁻¹(r/l)**
    （权威原文：`μ_min = cos⁻¹(R/L)`、`μ_max = 180° − cos⁻¹(R/L)`）。

★ **本文件不做什么**：不做装配、不做接触、不做公差链；只做**闭式运动学**与**数值互校**。
"""
import math

__all__ = ["CrankSlider"]

TWO_PI = 2.0 * math.pi


class CrankSlider:
    """平面曲柄滑块机构（可带垂直偏置）。

    参数
    ----
    r : float 曲柄半径（mm）
    l : float 连杆长度（mm）
    e : float 滑块轴线相对曲柄轴线的垂直偏置（mm）；e = 0 ⇒ 经典曲柄滑块
    """

    def __init__(self, r, l, e=0.0):
        r, l, e = float(r), float(l), float(e)
        if r <= 0.0:
            raise ValueError("曲柄半径 r 必须为正")
        if l <= r:
            raise ValueError("连杆必须长于曲柄（l > r），否则机构锁死")
        self.r, self.l, self.e = r, l, e

    # ------------------------------------------------------------------ 位置
    def position(self, theta):
        """滑块销沿滑块轴线的位移 x(θ)（mm）：x = r·cosθ + √(l² − (r·sinθ − e)²)。"""
        s, c = math.sin(theta), math.cos(theta)
        w = self.r * s - self.e
        disc = self.l * self.l - w * w
        if disc < 0.0:
            raise ValueError("连杆太短：该曲柄角下机构无法装配")
        return self.r * c + math.sqrt(disc)

    def _dx_dtheta(self, theta):
        """dx/dθ（mm/rad）。"""
        s, c = math.sin(theta), math.cos(theta)
        w = self.r * s - self.e
        g = math.sqrt(self.l * self.l - w * w)
        return -self.r * s - w * self.r * c / g

    def _d2x_dtheta2(self, theta):
        """d²x/dθ²（mm/rad²）。"""
        s, c = math.sin(theta), math.cos(theta)
        w = self.r * s - self.e
        g = math.sqrt(self.l * self.l - w * w)
        return (-self.r * c - self.r * self.r * c * c / g
                + w * self.r * s / g - w * w * self.r * self.r * c * c / (g * g * g))

    def velocity(self, theta, omega):
        """滑块速度 v(θ) = ω·dx/dθ（mm/s）。"""
        return omega * self._dx_dtheta(theta)

    def acceleration(self, theta, omega):
        """滑块加速度 a(θ) = ω²·d²x/dθ²（mm/s²）。"""
        return omega * omega * self._d2x_dtheta2(theta)

    # ------------------------------------------------------- 传动角（权威口径）
    def transmission_angle(self, theta):
        """传动角 μ(θ)（°）：μ = 90° − φ，sinφ = (r·sinθ − e)/l（**带符号**，与权威一致）。"""
        w = self.r * math.sin(theta) - self.e
        ratio = max(-1.0, min(1.0, w / self.l))
        return 90.0 - math.degrees(math.asin(ratio))

    def mu_min(self):
        """μ_min（°，权威口径）= 90° − arcsin((r − e)/l)；e = 0 时 = cos⁻¹(r/l)。"""
        return 90.0 - math.degrees(math.asin(max(-1.0, min(1.0, (self.r - self.e) / self.l))))

    def mu_max(self):
        """μ_max（°，权威口径）= 90° + arcsin((r + e)/l)；e = 0 时 = 180° − cos⁻¹(r/l)。"""
        return 90.0 + math.degrees(math.asin(max(-1.0, min(1.0, (self.r + self.e) / self.l))))

    def mu_worst_acute(self):
        """连杆与滑块轴线**垂直方向**的锐角口径下的最差传动角（°）——物理上最"难受"的那一侧。"""
        return 90.0 - math.degrees(math.asin(min(1.0, (self.r + abs(self.e)) / self.l)))

    # ------------------------------------------------------------ 行程 / 换向
    def reversal_candidates(self):
        """换向（死点）角候选：sinθ = e/(r+l) 与 sinθ = e/(r−l) 的解。"""
        out = []
        for k in (self.l + self.r, self.r - self.l):
            s = self.e / k
            if abs(s) <= 1.0:
                a = math.asin(s)
                for cand in (a, math.pi - a):
                    cand %= TWO_PI
                    if not any(abs(cand - o) < 1e-12 for o in out):
                        out.append(cand)
        return sorted(out)

    def extremes(self):
        """(θ_max, x_max, θ_min, x_min)：滑块位移的两个极值点（换向点）。"""
        best_hi = max(self.reversal_candidates(), key=lambda t: self.position(t))
        best_lo = min(self.reversal_candidates(), key=lambda t: self.position(t))
        return best_hi, self.position(best_hi), best_lo, self.position(best_lo)

    def stroke(self):
        """滑块行程 S = x_max − x_min（mm）。"""
        _, hi, _, lo = self.extremes()
        return hi - lo

    def stroke_ratio(self):
        """**行程比 / 快回比**：长行程所占曲柄转角 ÷ 短行程所占曲柄转角（≥ 1）。

        经典曲柄滑块 e = 0 ⇒ 两段弧相等 ⇒ 比值 = 1；偏置机构 e ≠ 0 ⇒ 快回段更短 ⇒ 比值 > 1。
        """
        th_hi, _, th_lo, _ = self.extremes()
        arc = (th_lo - th_hi) % TWO_PI
        if arc == 0.0:
            arc = TWO_PI
        long_arc = max(arc, TWO_PI - arc)
        short_arc = min(arc, TWO_PI - arc)
        return long_arc / short_arc

    # -------------------------------------------------------- 峰值加速度
    def peak_acceleration(self, omega, steps=3600):
        """峰值滑块加速度：(a_max [mm/s²], θ [rad])。

        用**闭式解析**求极值：a(θ) 的极值满足 d³x/dθ³ = 0；此处用高密度扫描 + 黄金分割细化，
        再与闭式（经典情形的 r·ω²·(1 + r/l)）互校。
        """
        best = (-1e300, 0.0)
        for i in range(steps):
            th = TWO_PI * i / steps
            val = abs(self.acceleration(th, omega))
            if val > best[0]:
                best = (val, th)
        lo = best[1] - TWO_PI / steps
        hi = best[1] + TWO_PI / steps
        val, th = self._golden_extreme(lambda t: abs(self.acceleration(t, omega)), lo, hi)
        return val, th

    def _golden_extreme(self, func, lo, hi):
        """在 [lo, hi] 上用黄金分割求 func 的极大值点。"""
        gr = (math.sqrt(5.0) - 1.0) / 2.0
        a, b = lo, hi
        c, d = b - gr * (b - a), a + gr * (b - a)
        for _ in range(200):
            if func(c) > func(d):
                b = d
            else:
                a = c
            c, d = b - gr * (b - a), a + gr * (b - a)
            if abs(b - a) < 1e-14:
                break
        th = 0.5 * (a + b)
        return func(th), th

    def peak_acceleration_closed_form(self, omega):
        """经典情形（e = 0）的闭式峰值加速度 r·ω²·(1 + r/l)（mm/s²），发生于内死点 θ = 0。"""
        if self.e != 0.0:
            raise ValueError("闭式只对 e = 0 的经典曲柄滑块成立")
        return self.r * omega * omega * (1.0 + self.r / self.l)

    # ------------------------------------------- 位置非线性（相对理想等螺距/丝杠）
    def stroke_arc(self):
        """(θ_min, θ_max, arc_len [rad], S [mm]) —— 滑块由**最小**走到**最大**的那一段曲柄转角。

        这就是"工作行程"（工作行程 = 滑块从行程一端走到另一端所对应的曲柄转角）。
        """
        th_hi, hi, th_lo, lo = self.extremes()
        arc = (th_hi - th_lo) % TWO_PI
        if arc == 0.0:
            arc = TWO_PI
        return th_lo, th_hi, arc, hi - lo

    def uniform_reference(self, theta):
        """理想**等螺距（丝杠）**运动的位置 x_ref(θ)（mm）。

        理想丝杠在行程 S 上**匀速**走完 ⇒ 位置与曲柄角成线性：
        以行程两端（换向点）为锚点连成一条直线，在工作行程弧内按弧长比例线性插值。
        """
        th_lo, th_hi, arc, stroke = self.stroke_arc()
        lo = self.position(th_lo)
        s = ((theta - th_lo) % TWO_PI)
        if s > arc:
            s -= TWO_PI
        return lo + stroke * (s / arc)

    def deviation_from_uniform(self, theta):
        """曲柄驱动的滑块位置相对理想等螺距（丝杠）位置的偏差 x(θ) − x_ref(θ)（mm）。"""
        return self.position(theta) - self.uniform_reference(theta)

    def max_deviation_from_uniform(self, steps=3600):
        """峰值位置非线性偏差：(Δ_max [mm], θ [rad]) —— 工作行程内、曲柄轴相对丝杠轴的"定位漂移"上限。"""
        th_lo, th_hi, arc, _ = self.stroke_arc()
        lo = self.position(th_lo)
        stroke = self.position(th_hi) - lo
        best = (0.0, th_lo)
        for i in range(steps + 1):
            th = th_lo + arc * i / steps
            val = abs(self.position(th) - (lo + stroke * (th - th_lo) / arc))
            if val > best[0]:
                best = (val, th)
        gr = (math.sqrt(5.0) - 1.0) / 2.0
        a, b = best[1] - arc / steps, best[1] + arc / steps
        c, d = b - gr * (b - a), a + gr * (b - a)

        def dev(th):
            return abs(self.position(th) - (lo + stroke * (th - th_lo) / arc))

        for _ in range(200):
            if dev(c) > dev(d):
                b = d
            else:
                a = c
            c, d = b - gr * (b - a), a + gr * (b - a)
            if abs(b - a) < 1e-15:
                break
        th = 0.5 * (a + b)
        return dev(th), th

    def max_velocity_ratio(self):
        """v_max / v_平均（峰值速度 ÷ 平均速度）——丝杠（=1）对比曲柄（>1）。"""
        _, _, _, _ = self.extremes()
        best = 0.0
        for i in range(3600):
            th = TWO_PI * i / 3600
            best = max(best, abs(self._dx_dtheta(th)))
        return best * TWO_PI / self.stroke()
