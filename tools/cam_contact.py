#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cam_contact.py —— 凸轮–滚子从动件 **Hertz 线接触(line contact)** 的**工具层参考实现**。

★ **这是什么 / 不是什么（诚实边界，务必先读）**
  * 这是 **tools 层(纯 Python)的参考实现**：把 Hertz 线接触的闭式解写清楚，
    供 `tools/validate/benchmark_cam.py` 逐项对拍。
  * ★ **它不是 Rust 内核**。kernel-rs/ 目前**没有** L3 接触求解器
    ⇒ 本文件算出来的数**不能**被当作"内核已有能力"，只能当作"公式基准 + 对拍基准"。
    这个**缺口本身就是要登记的发现**（见 docs/design/benchmarks/cam.md 的"内核未覆盖"一节），
    不许拿本文件冒充内核已实现。

★ **模型（逐字声明）**
  * 凸轮：**等曲率(圆弧)**凸面，曲率半径 **R**；
  * 从动件：**滚子**，滚子半径 **r'**，滚子中心沿**直线**运动（直动滚子从动件）；
  * 接触法向力 **F**；接触面（沿接触线）宽度 **L**；
  * 材料弹性常数 **E、ν**（凸轮侧 E₁,ν₁；滚子侧 E₂,ν₂）；
  * 接触类型：**Hertz 线接触**（两圆柱面接触，接触区为窄长条：宽 2b、长 L）。

★ **符号约定（sign convention）——单列，因为这一条最容易踩坑，而且**我们踩到了**
  Hertz 的"相对(等效)曲率半径"R' 取决于两面**相对**的曲率符号。两种写法：

  (A) **external（外切；凸轮凸面 + 滚子 ⇒ 本仓库对拍用的口径）**
        **1/R' = 1/R + 1/r'**   ⇒  R' = R·r'/(R+r')，恒为正
      物理：凸轮鼻部是"凸面"，滚子底面也是"凸面"，两面**相切于外侧**（像两个球相碰），
      相对曲率 = 两曲率之和。
      权威口径（两个同行评议来源都这么写，见 docs/design/benchmarks/cam.md）：
        · Kang 等, *Machines* 2023, 11, 150 式(28)：1/ρ_e = 1/ρ_1 + 1/ρ_2
        · AmesWeb 公式页（直径带号口径）：凸面 d=+2R ⇒ 1/d1+1/d2 ⇒ 等价于上面的"和"
      极限核对：r' → ∞（平底从动件）⇒ R' → R ✓（刀刃型经典结果）；
                r' → 0（针尖）⇒ R' → 0 ✓（越尖接触带越窄）。

  (B) **difference（任务书括注的口径：1/R' = 1/R − 1/r'）**
        这条式子对应的是**内凹座**（滚子坐在**凹**圆柱面上，即"内接触"）的曲率相减，
        **不是**"凸面凸轮 + 滚子"的外切情形：r' < R 时它给出 **R' < 0**（负半径），
        直接代进 b = sqrt(4F|R'|/(πLE')) 会得到"负宽度" ⇒ 必须先取绝对值。
        为**不掩盖口径差异**，本实现把两种口径都实现了（`convention=` 参数），
        基准脚本里：
          · 对拍行用 **(A) external**（与权威同口径）；
          · 另设**信息行**把 (B) 的结果一并列出，供"口径差异"留档。

★ **公式出处（权威；访问日期 2026-12-04）**
  * AmesWeb · "Formulas for Contact Stress Calculations"
    https://amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx
    线接触(cylindrical contact)栏：
        b    = sqrt( (2F/(π l)) · [(1−ν₁²)/E₁ + (1−ν₂²)/E₂] / [1/d₁ + 1/d₂] )
        p_max= 2F/(π b l)
        σ_x  = −2ν p_max [ sqrt(1+z²/b²) − |z|/b ]
        σ_y  = −p_max [ (1+2z²/b²)/sqrt(1+z²/b²) − 2|z|/b ]
        σ_z  = −p_max / sqrt(1+z²/b²)
        τ_xz = (σ_x − σ_z)/2 ,  τ_yz = (σ_y − σ_z)/2
    并注明："For a plane surface, use d = ∞. For an internal surface, the diameter
    is expressed as a negative quantity."
    （d=2R 带号 ⇒ 凸面 d>0、凹面 d<0 ⇒ 曲率相加/相减，正好对应上面的 (A)/(B)）

用法:
  from cam_contact import hertz_line_contact
  r = hertz_line_contact(F=30.0, L=0.008, E1=210e9, nu1=0.30, E2=210e9, nu2=0.30,
                          R_cam=0.014, r_roller=float("inf"))
  print(r["b"], r["p_max"])
"""
import math

__all__ = [
    "CONV_EXTERNAL",
    "CONV_DIFFERENCE",
    "reduced_modulus",
    "relative_radius",
    "hertz_line_contact",
    "contact_stress_at_depth",
    "von_mises",
]

#: 凸轮凸面 + 滚子（外切）——与权威同口径
CONV_EXTERNAL = "external"
#: 任务书括注口径（曲率相减；对应内凹座）
CONV_DIFFERENCE = "difference"


# ---------------------------------------------------------------------------
# 1) 约化模量(reduced modulus) E'
#    1/E' = (1−ν₁²)/E₁ + (1−ν₂²)/E₂
# ---------------------------------------------------------------------------
def reduced_modulus(E1, nu1, E2, nu2):
    """约化模量 E'（Pa）。两组材料同压 ⇒ (1−ν₁²)/E₁ + (1−ν₂²)/E₂。"""
    if E1 <= 0 or E2 <= 0:
        raise ValueError("E1,E2 must be positive")
    return 1.0 / ((1.0 - nu1 ** 2) / E1 + (1.0 - nu2 ** 2) / E2)


# ---------------------------------------------------------------------------
# 2) 相对(等效)曲率半径 R' —— 两种口径，详见模块 docstring
# ---------------------------------------------------------------------------
def relative_radius(R_cam, r_roller, convention=CONV_EXTERNAL):
    """相对(等效)曲率半径 R'（m，带符号）。

    convention = "external"  ⇒ 1/R' = 1/R + 1/r'  （凸面凸轮 + 滚子，外切；权威口径）
    convention = "difference" ⇒ 1/R' = 1/R − 1/r'  （任务书括注口径；对应内凹座）
    """
    if R_cam <= 0:
        raise ValueError("R_cam must be positive")
    if r_roller <= 0 and r_roller != math.inf:
        raise ValueError("r_roller must be positive (or math.inf for a flat face)")
    curv_cam = 1.0 / R_cam
    curv_roll = 0.0 if r_roller == math.inf else 1.0 / r_roller
    if convention == CONV_EXTERNAL:
        curv = curv_cam + curv_roll
    elif convention == CONV_DIFFERENCE:
        curv = curv_cam - curv_roll
    else:
        raise ValueError("unknown convention: %r" % (convention,))
    if abs(curv) < 1e-15:
        # 相对曲率为 0 ⇒ 趋于共形接触，接触带无限宽（退化情形）
        return math.inf
    return 1.0 / curv


# ---------------------------------------------------------------------------
# 3) Hertz 线接触主解
# ---------------------------------------------------------------------------
def hertz_line_contact(F, L, E1, nu1, E2, nu2, R_cam, r_roller,
                        convention=CONV_EXTERNAL, refine=True):
    """凸轮–滚子 Hertz **线接触**完整解。

    参数
      F         接触法向力 (N)
      L         接触面宽度(接触线长度) (m)
      E1, nu1   凸轮侧弹性模量 (Pa) 与泊松比
      E2, nu2   滚子侧弹性模量 (Pa) 与泊松比
      R_cam     凸轮曲率半径 (m)
      r_roller  滚子半径 (m)；math.inf 表示平底从动件
      convention 见 relative_radius()

    返回 dict（SI 单位：长度 m、力 N、应力 Pa）
    """
    if F <= 0 or L <= 0:
        raise ValueError("F and L must be positive")

    E_prime = reduced_modulus(E1, nu1, E2, nu2)
    R_prime = relative_radius(R_cam, r_roller, convention)
    R_abs = abs(R_prime)

    # 接触半宽: b = sqrt(4 F |R'| / (π L E'))
    b = math.sqrt(4.0 * F * R_abs / (math.pi * L * E_prime))
    p_max = 2.0 * F / (math.pi * b * L)
    area = 2.0 * b * L                      # 接触带：宽 2b × 长 L
    mean_p = F / area
    ratio = p_max / mean_p                 # = 4/π

    # 表面(z=0)的应力状态与体内极值
    s_x0, s_y0, s_z0 = contact_stress_at_depth(p_max, nu1, 0.0, b)
    tau_surface = max(abs(s_x0 - s_z0) / 2.0, abs(s_y0 - s_z0) / 2.0)
    vm_surface = von_mises(s_x0, s_y0, s_z0)

    # 沿深度扫描 + 局部细化，找最大剪应力 / 最大 von Mises 及其深度
    z_max = 4.0 * b
    n = 4001
    step = z_max / (n - 1)
    best_tau, best_tau_z = -1.0, 0.0
    best_vm, best_vm_z = -1.0, 0.0
    for i in range(n):
        z = i * step
        sx, sy, sz = contact_stress_at_depth(p_max, nu1, z, b)
        t = max(abs(sx - sz) / 2.0, abs(sy - sz) / 2.0)
        v = von_mises(sx, sy, sz)
        if t > best_tau:
            best_tau, best_tau_z = t, z
        if v > best_vm:
            best_vm, best_vm_z = v, z
    if refine:
        best_tau, best_tau_z = _refine_max(p_max, nu1, b, best_tau_z, step, shear=True)
        best_vm, best_vm_z = _refine_max(p_max, nu1, b, best_vm_z, step, shear=False)

    return {
        "F": F, "L": L,
        "convention": convention,
        "R_prime": R_prime, "R_prime_abs": R_abs,
        "E_prime": E_prime,
        "b": b, "contact_width": 2.0 * b,
        "p_max": p_max,
        "area": area, "mean_pressure": mean_p,
        "p_max_over_mean": ratio,
        "tau_max_surface": tau_surface,
        "von_mises_surface": vm_surface,
        "tau_max": best_tau, "tau_max_depth": best_tau_z,
        "von_mises_max": best_vm, "von_mises_max_depth": best_vm_z,
    }


def _refine_max(p_max, nu, b, z0, step, shear=True):
    """在 z0 附近做黄金分割细化，返回 (极值, 位置)。"""
    def f(z):
        sx, sy, sz = contact_stress_at_depth(p_max, nu, z, b)
        if shear:
            return max(abs(sx - sz) / 2.0, abs(sy - sz) / 2.0)
        return von_mises(sx, sy, sz)

    lo = max(0.0, z0 - step)
    hi = z0 + step
    gr = (math.sqrt(5.0) - 1.0) / 2.0
    c = hi - gr * (hi - lo)
    d = lo + gr * (hi - lo)
    for _ in range(80):
        if f(c) > f(d):
            hi, d = d, c
            c = hi - gr * (hi - lo)
        else:
            lo, c = c, d
            d = lo + gr * (hi - lo)
    z = 0.5 * (lo + hi)
    return f(z), z


# ---------------------------------------------------------------------------
# 4) 应力分布辅助函数（线接触）
# ---------------------------------------------------------------------------
def contact_stress_at_depth(p_max, nu, z, b):
    """表面下深度 z 处的主应力 (σ_x, σ_y, σ_z)（Pa）。

    与 AmesWeb 线接触栏逐字对应（注意其 σ_x/σ_y 的命名与 Johnson 教材相反：
    AmesWeb 的 σ_x = 轴向（2νp…），σ_y = 周向；本函数保持与 AmesWeb 一致，
    以便与权威逐字对照）：
      σ_x = −2ν p_max [ sqrt(1+z²/b²) − |z|/b ]
      σ_y = −p_max [ (1+2z²/b²)/sqrt(1+z²/b²) − 2|z|/b ]
      σ_z = −p_max / sqrt(1+z²/b²)
    """
    t = abs(z) / b
    s = math.sqrt(1.0 + t * t)
    s_x = -2.0 * nu * p_max * (s - t)
    s_y = -p_max * ((1.0 + 2.0 * t * t) / s - 2.0 * t)
    s_z = -p_max / s
    return s_x, s_y, s_z


def von_mises(sx, sy, sz):
    """von Mises 等效应力（Pa）。"""
    return math.sqrt(0.5 * ((sx - sy) ** 2 + (sy - sz) ** 2 + (sz - sx) ** 2))


if __name__ == "__main__":  # 快速自检（不写任何文件）
    import json
    res = hertz_line_contact(
        F=30.0, L=0.008,
        E1=210e9, nu1=0.30, E2=210e9, nu2=0.30,
        R_cam=0.014, r_roller=math.inf,
    )
    print(json.dumps(res, indent=1, ensure_ascii=False))
