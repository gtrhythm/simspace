#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多物理耦合组合件(宏观运动 + 摩擦损失 + 摩擦生热 + 弹性形变)· 对拍脚本。

★ **这条检查先审自己**:每一行的 `ours` 是**我们真正的 Rust 实现跑出来的数**
  (由 `cargo test` 跑 `kernel-rs/src/models/heat_from_power.rs` 的对拍测试,
  逐行吐 `BENCH|<case>|<quantity>|<value>`),`reference` 是**独立推导的解析闭式**
  (不是文献权威,也不是"再写一遍我们的实现"):
    - 恒定功率:`T(t) = T₀ + P·t/(m·c)` —— 常数热容下**每步精确**,不是一阶近似;
    - 零功率:`ΔT = 0`;
    - μ(T) 一步延迟闭环:递推是**仿射**的 ⇒ 有**闭式不动点解**
      `T_n = T_* + (T₀ − T_*)·a^n`,`a = 1 + γβ`、`T_* = T_ref − μ₀/β`;
    - 接触力 `N = k·δ`:交叉核对**空间文件里的声明值**与原语的闭式(不是自己跟自己比)。
  ⇒ note 里逐行写明"**解析对照**"或"**交叉核对**",**不冒充文献权威**。

★ **三层防"自己跟自己比"**:
  ① `ours` 来自 Rust 二进制(不是本脚本算的);
  ② 本脚本另有一份 **Python 镜像**(逐字转录 Rust 公式)⇒ 必须与 Rust 输出**逐位相符**
     (转录保真门);镜像只用来做**负向测试**(见下);
  ③ **负向测试**:改坏一个系数 ⇒ **必须红**;另外**去掉那一步延迟**
     (改成"瞬时耦合")⇒ 也必须红 ⇒ 证明这套检查**看得见**反馈圈的延迟。

★ **负向测试(检查本身的闸门)**:两条,任一条"没红"⇒ 本脚本直接失败:
  (A) 把比热改坏 1%(c × 1.01)⇒ 与解析闭式不符 ⇒ 必须被抓住;
  (B) 把 μ 的输入从**滞后寄存器**换成**当前温度**(即假装成瞬时耦合)
      ⇒ 与仿射递推闭式不符 ⇒ 必须被抓住。

用法:`python3 tools/validate/benchmark_joint.py`
退出码 0 = 全部行 ok 且两条负向测试都红了。
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RS = REPO / "kernel-rs" / "src" / "models" / "heat_from_power.rs"
SPACE = REPO / "apps" / "laser-engraver" / "space" / "joint-friction-heat.json"

# ---------------------------------------------------------------------------
# 算例参数(与 Rust 测试里的常量**逐字同源**;见 heat_from_power.rs 的 tests)
# ---------------------------------------------------------------------------
CASE_POWER_W = 12.5
CASE_MASS_KG = 0.02
CASE_HEAT = 460.0
CASE_DT = 1.0e-3
CASE_STEPS = 2000
CASE_T0_K = 293.15

CASE_MU_BASE = 0.15
CASE_MU_BETA = -1.0e-2
CASE_STRONG_BETA = -0.5
CASE_T_REF_K = 293.15
CASE_FORCE_N = 108.84743764638598
CASE_SLIP = 0.05

# 接触刚度(contact.stiffness 的闭式 πE′L/2;E′ = 钢-钢 210 GPa / ν = 0.30)
CASE_E_PRIME = 1.15384615e11
CASE_LENGTH = 0.020


# ---------------------------------------------------------------------------
# 第 1 步:实现闸门 —— 跑 Rust 的对拍测试,把它的输出抓出来当 `ours`
# ---------------------------------------------------------------------------

def find_cargo() -> str | None:
    for cand in (
        Path.home() / ".cargo" / "bin" / "cargo",
        Path("/usr/local/cargo/bin/cargo"),
    ):
        if cand.exists():
            return str(cand)
    return shutil.which("cargo")


def run_rust() -> dict[tuple[str, str], float]:
    """跑 `cargo test`(只跑本模块)⇒ 解析 BENCH| / SPACE| 行 ⇒ 返回 {(case, quantity): value}。"""
    cargo = find_cargo()
    if cargo is None:
        print("[FAIL] 找不到 cargo(实现闸门跑不了)⇒ 不放行")
        raise SystemExit(1)
    cmd = [
        cargo, "test", "--release", "--lib",
        "--manifest-path", str(REPO / "kernel-rs" / "Cargo.toml"),
        "models::heat_from_power", "--", "--nocapture",
    ]
    print("[INFO] 实现闸门:" + " ".join(cmd))
    run = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO))
    if run.returncode != 0:
        print("[FAIL] Rust 单元测试有红:")
        print(run.stdout[-4000:])
        print(run.stderr[-2000:])
        raise SystemExit(1)
    tail = [line for line in run.stdout.splitlines() if line.startswith("test result:")]
    print(f"[PASS] 实现闸门:cargo test 通过({tail[-1] if tail else 'no summary'})")
    values: dict[tuple[str, str], float] = {}
    for line in run.stdout.splitlines():
        if line.startswith("BENCH|"):
            _, case, quantity, value = line.split("|", 3)
            values[(case, quantity)] = float(value)
        elif line.startswith("SPACE|"):
            _, quantity, value = line.split("|", 2)
            values[("space_run", quantity)] = float(value)
    return values


# ---------------------------------------------------------------------------
# 第 2 步:转录保真 —— Python 镜像必须与 Rust 的公式**逐字对应**
#   (镜像与实现脱钩 ⇒ 负向测试就测不到真东西)
# ---------------------------------------------------------------------------

def transcription_guard() -> None:
    own = RS.read_text(encoding="utf-8")
    needles = [
        ("let rise = power_w * dt_s / (mass_kg * specific_heat);", own),
        ("mu_base + mu_temp_coeff * (temp_k - temp_ref_k)", own),
        ("mu_eff * normal_force * slip_speed.abs()", own),
        ("stiffness * approach", own),
        ("let slip_speed = (vel_a - vel_b).abs();", own),
        ("if mu_base <= 0.0 {", own),
    ]
    missing = [n for n, t in needles if n not in t]
    if missing:
        print("[FAIL] 转录漂移:rs 文件里找不到这些表达式(脚本与实现脱钩):")
        for m in missing:
            print("   -", m)
        raise SystemExit(1)
    print(f"[PASS] 转录保真:脚本公式与 rs 实现 {len(needles)} 处核心表达式逐字对应")


# ---------------------------------------------------------------------------
# 第 3 步:Python 镜像(逐字转录 Rust 的实现;只用来做**负向测试**)
# ---------------------------------------------------------------------------

def mirror_temperature_rise(power_w: float, mass_kg: float, specific_heat: float, dt_s: float) -> float:
    if not (mass_kg > 0.0) or not (specific_heat > 0.0) or dt_s < 0.0:
        raise ValueError("退化输入(Rust 侧同纪律:Err 不编数)")
    return power_w * dt_s / (mass_kg * specific_heat)


def mirror_friction_coefficient(mu_base: float, mu_temp_coeff: float, temp_k: float, temp_ref_k: float) -> float:
    if mu_base <= 0.0:
        return 0.0
    return mu_base + mu_temp_coeff * (temp_k - temp_ref_k)


def mirror_friction_power(mu_eff: float, normal_force: float, slip_speed: float) -> float:
    return mu_eff * normal_force * abs(slip_speed)


def mirror_const_power(steps: int = CASE_STEPS, power_w: float = CASE_POWER_W,
                       mass: float = CASE_MASS_KG, heat: float = CASE_HEAT,
                       dt: float = CASE_DT) -> tuple[float, float]:
    """镜像 Rust 的「恒定功率」循环 ⇒ (末温, 累计能量)。"""
    temperature = CASE_T0_K
    energy = 0.0
    for _ in range(steps):
        rise = mirror_temperature_rise(power_w, mass, heat, dt)
        temperature += rise
        energy += power_w * dt
    return temperature, energy


def mirror_lagged_loop(steps: int = CASE_STEPS, beta: float = CASE_MU_BETA,
                       mass: float = CASE_MASS_KG, heat: float = CASE_HEAT,
                       dt: float = CASE_DT, lagged: bool = True) -> tuple[float, float, float]:
    """镜像 Rust 的「μ(T) 一步延迟闭环」⇒ (末温, 末帧 μ, 末帧功率)。

    `lagged=False` ⇒ **假装成瞬时耦合**:μ 用**加热之后**的温度
    (代数圈 `μ = μ₀ + β(T_n − T_ref)` 与 `T_n = T_{n−1} + γμ` **当场解开**)
    ⇒ 这正是"不许装作瞬时耦合"要防的那种实现 —— 负向测试 (B) 用的就是它。
    """
    gamma = CASE_FORCE_N * CASE_SLIP * dt / (mass * heat)
    temperature = CASE_T0_K
    lag = CASE_T0_K
    mu_last = 0.0
    power_last = 0.0
    for _ in range(steps):
        if lagged:
            mu_eff = mirror_friction_coefficient(CASE_MU_BASE, beta, lag, CASE_T_REF_K)
        else:
            # 隐式(代数圈当场解开):μ·(1 − βγ) = μ₀ + β(T_{n−1} − T_ref)
            numerator = CASE_MU_BASE + beta * (temperature - CASE_T_REF_K)
            mu_eff = numerator / (1.0 - beta * gamma) if CASE_MU_BASE > 0.0 else 0.0
        power = mirror_friction_power(mu_eff, CASE_FORCE_N, CASE_SLIP)
        temperature += mirror_temperature_rise(power, mass, heat, dt)
        lag = temperature
        mu_last = mu_eff
        power_last = power
    return temperature, mu_last, power_last


# ---------------------------------------------------------------------------
# 第 4 步:解析闭式(独立推导 —— **不是**文献权威,note 里写明)
# ---------------------------------------------------------------------------

def analytic_const_power() -> tuple[float, float, float]:
    """恒定功率:`T(t) = T₀ + P·t/(m·c)`;能量 `P·t`;热容 `m·c`。"""
    t = CASE_DT * CASE_STEPS
    capacity = CASE_MASS_KG * CASE_HEAT
    return CASE_T0_K + CASE_POWER_W * t / capacity, CASE_POWER_W * t, capacity


def analytic_lagged_loop(beta: float = CASE_MU_BETA) -> tuple[float, float, float, float]:
    """μ(T) 一步延迟闭环的**仿射递推闭式**。

    ```
    μ_n = μ₀ + β·(T_{n-1} − T_ref)
    T_n = T_{n-1} + γ·μ_n ,   γ = N·|v|·dt/(m·c)
    ⇒ T_n = a·T_{n-1} + b ,  a = 1 + γβ , b = γ(μ₀ − β·T_ref)
    ⇒ 不动点 T_* = T_ref − μ₀/β
    ⇒ 闭式   T_n = T_* + (T₀ − T_*)·a^n
    ```
    """
    gamma = CASE_FORCE_N * CASE_SLIP * CASE_DT / (CASE_MASS_KG * CASE_HEAT)
    a = 1.0 + gamma * beta
    fixed = CASE_T_REF_K - CASE_MU_BASE / beta
    temp_n = fixed + (CASE_T0_K - fixed) * a ** CASE_STEPS
    temp_prev = fixed + (CASE_T0_K - fixed) * a ** (CASE_STEPS - 1)
    mu_n = CASE_MU_BASE + beta * (temp_prev - CASE_T_REF_K)
    power_n = mu_n * CASE_FORCE_N * CASE_SLIP
    energy = (CASE_MASS_KG * CASE_HEAT) * (temp_n - CASE_T0_K)
    return temp_n, mu_n, power_n, energy


# ---------------------------------------------------------------------------
# 第 5 步:空间文件的交叉核对(独立复算装配链,不是自己跟自己比)
# ---------------------------------------------------------------------------

def space_cross_check(space_run: dict[tuple[str, str], float]) -> list[tuple[str, str, float, float, float, str, str]]:
    """从**空间文件**里读声明值,独立复算 `asm.seat_shift` + `asm.preload` 的装配链。

    口径(conf-v1 §1.1 / §1.2):
      `seat_shift = 1e-7 / max(stiffness/1e6, 1)`;`gap = nominal_gap + seat_shift`;
      `preload_force = stiffness × gap`。
    """
    space = json.loads(SPACE.read_text(encoding="utf-8"))
    plate = next(m for m in space["members"] if m["id"] == "plate")
    stiffness = plate["attrs"]["stiffness"]["value"]
    attrs = {a["name"]: a["value"] for a in space["attributes"]}
    seat_shift = 1.0e-7 / max(stiffness / 1.0e6, 1.0)
    gap = attrs["nominal_gap"] + seat_shift
    preload_force = stiffness * gap
    return [
        (
            "space_declared", "stiffness_k_N_per_m",
            space_run[("contact_force", "stiffness_k_N_per_m")], stiffness, 1e-12,
            "apps/laser-engraver/space/joint-friction-heat.json(plate.stiffness)",
            "交叉核对:原语的闭式 πE′L/2 vs 空间文件里声明的 k(两个**独立**产物)",
        ),
        (
            "space_run", "normal_force_N",
            space_run[("space_run", "normal_force_N")], preload_force, 1e-9,
            "conf-v1 §1.1/§1.2(asm.seat_shift + asm.preload 的公式,本脚本独立复算)",
            "交叉核对:运行期的法向力 vs 按空间声明值独立复算的 k·(δ+seat_shift)",
        ),
        (
            "space_run", "mu_eff",
            space_run[("space_run", "mu_eff")],
            CASE_MU_BASE + CASE_MU_BETA * (space_run[("space_run", "temp_lag_K")] - CASE_T_REF_K),
            1e-9,
            "models.heat.from_power(μ(T) = μ₀ + β·(T_lag − T_ref))",
            "★ derived 行:μ(T) 的系数 β 是**模型设定**(出处待核)⇒ 这一行只验**代数自洽**"
            "(μ 的输入确实是滞后寄存器里的温度),不主张任何权威出处",
        ),
    ]


# ---------------------------------------------------------------------------
# 第 6 步:对拍行
# ---------------------------------------------------------------------------

def rows(rust: dict[tuple[str, str], float]) -> list[dict]:
    out: list[dict] = []

    def add(case: str, quantity: str, ours: float, reference: float, tol: float,
            source: str, note: str) -> None:
        rel = abs(ours - reference) / abs(reference) if reference != 0.0 else abs(ours - reference)
        out.append({
            "case": case, "quantity": quantity,
            "ours": ours, "reference": reference,
            "rel_diff": rel, "tol": tol, "ok": rel <= tol,
            "source": source, "note": note,
        })

    analytic_src = "解析闭式(本脚本独立推导;见脚本 §4)"
    derived_src = "models.heat.from_power(derived · 出处待核)"

    # ---- 恒定功率:解析闭式对照 ----
    temp_closed, energy_closed, capacity_closed = analytic_const_power()
    add("const_power", "temp_final_K", rust[("const_power", "temp_final_K")], temp_closed, 1e-12,
        analytic_src, "解析对照:恒定功率下 T(t) = T₀ + P·t/(m·c)(常数热容 ⇒ 每步精确);**不是文献权威**")
    add("const_power", "energy_in_J", rust[("const_power", "energy_in_J")], energy_closed, 1e-12,
        analytic_src, "解析对照:能量 = P·t(逐步累加 vs 解析乘积;容差覆盖 2000 次浮点累加)")
    add("const_power", "heat_capacity_J_per_K", rust[("const_power", "heat_capacity_J_per_K")],
        capacity_closed, 1e-15, analytic_src, "解析对照:热容 C = m·c")
    # ---- 零功率 ----
    add("zero_power", "temp_rise_K", rust[("zero_power", "temp_rise_K")], 0.0, 0.0,
        analytic_src, "解析对照:零功率 ⇒ ΔT ≡ 0(容差 0:必须**逐位**为 0)")
    add("zero_power", "temp_after_K", rust[("zero_power", "temp_after_K")], CASE_T0_K, 1e-15,
        analytic_src, "解析对照:零功率 ⇒ 温度不变")
    # ---- μ(T) 一步延迟闭环:仿射递推闭式 ----
    temp_n, mu_n, power_n, energy_n = analytic_lagged_loop()
    add("lagged_mu_loop", "temp_final_K", rust[("lagged_mu_loop", "temp_final_K")], temp_n, 1e-12,
        analytic_src, "解析对照:一步延迟的 μ(T) 反馈 ⇒ 仿射递推的不动点闭式 T_n = T_*+(T₀−T_*)·a^n;"
                      "**不是文献权威**(闭式是对本模型自身递推的解析解)")
    add("lagged_mu_loop", "mu_final", rust[("lagged_mu_loop", "mu_final")], mu_n, 1e-12,
        analytic_src, "解析对照:末帧的 μ 用**上一帧末**的温度(T_{n-1});这一行是**一步延迟**的直接证据")
    add("lagged_mu_loop", "friction_power_final_W", rust[("lagged_mu_loop", "friction_power_final_W")],
        power_n, 1e-12, analytic_src, "解析对照:P_f = μ_eff·N·|v_slip|")
    add("lagged_mu_loop", "energy_in_J", rust[("lagged_mu_loop", "energy_in_J")], energy_n, 1e-9,
        analytic_src, "解析对照:能量守恒 ΣP·dt == m·c·(T_n − T₀)(容差覆盖 2000 次浮点累加)")
    # ---- 强温度耦合(β = −0.5 /K):一步延迟的效应**可分辨** ----
    strong_n, strong_mu, _, _ = analytic_lagged_loop(beta=CASE_STRONG_BETA)
    add("strong_coupling", "temp_final_K", rust[("strong_coupling", "temp_final_K")], strong_n, 1e-12,
        analytic_src, "解析对照:强温度耦合算例(β = −0.5 /K)⇒ 一步延迟与『瞬时耦合』的差别放大到 ~1e-7 相对量级"
                      "(空间里的 β = −0.01 /K 只有 ~3.5e-9 ⇒ **那个工况分不出**有没有延迟)")
    add("strong_coupling", "mu_final", rust[("strong_coupling", "mu_final")], strong_mu, 1e-11,
        analytic_src, "解析对照:强耦合下的末帧 μ(仍用 T_{n-1});容差 1e-11 的来历:闭式里的 a^(N−1) "
                      "带 O(N·ε) ≈ 2e-13 的相对误差,再经 β = −0.5 放大到 μ 上 ⇒ 2.7e-12")
    # ---- 与空间文件的交叉核对 ----
    for case, quantity, ours, reference, tol, source, note in space_cross_check(rust):
        add(case, quantity, ours, reference, tol, source, note)
    return out


# ---------------------------------------------------------------------------
# 第 7 步:负向测试(检查本身的闸门)—— 改坏 ⇒ **必须红**
# ---------------------------------------------------------------------------

def negative_tests() -> list[tuple[str, bool, str]]:
    """两条负向测试;返回 [(名字, 是否被抓到, 说明)]。"""
    results: list[tuple[str, bool, str]] = []

    # (A) 改坏一个系数:比热 × 1.01
    temp_broken, _ = mirror_const_power(heat=CASE_HEAT * 1.01)
    temp_ref = analytic_const_power()[0]
    rel = abs(temp_broken - temp_ref) / abs(temp_ref)
    caught = rel > 1e-12
    results.append((
        "(A) 改坏比热 c×1.01",
        caught,
        f"镜像温升 {temp_broken:.9f} vs 解析 {temp_ref:.9f}(rel={rel:.3e})⇒ "
        + ("被抓到 ✓" if caught else "**没被抓到** ⇒ 检查失效 ✗"),
    ))

    # (B) 去掉一步延迟(假装成瞬时耦合)—— 空间里的工况(β = −0.01 /K)
    temp_instant, _, _ = mirror_lagged_loop(lagged=False)
    temp_closed, _, _, _ = analytic_lagged_loop()
    rel_b = abs(temp_instant - temp_closed) / abs(temp_closed)
    caught_b = rel_b > 1e-12
    results.append((
        "(B) 瞬时耦合(空间的 β = −0.01 /K)",
        caught_b,
        f"瞬时耦合的末温 {temp_instant:.9f} vs 一步延迟闭式 {temp_closed:.9f}(rel={rel_b:.3e})⇒ "
        + ("被抓到 ✓" if caught_b else "**没被抓到** ⇒ 检查失效 ✗"),
    ))

    # (C) 同上,但用**强耦合**工况(β = −0.5 /K)⇒ 效应放大,余量更大
    temp_instant_s, _, _ = mirror_lagged_loop(beta=CASE_STRONG_BETA, lagged=False)
    temp_closed_s, _, _, _ = analytic_lagged_loop(beta=CASE_STRONG_BETA)
    rel_c = abs(temp_instant_s - temp_closed_s) / abs(temp_closed_s)
    caught_c = rel_c > 1e-12
    results.append((
        "(C) 瞬时耦合(强耦合 β = −0.5 /K)",
        caught_c,
        f"瞬时耦合的末温 {temp_instant_s:.9f} vs 一步延迟闭式 {temp_closed_s:.9f}(rel={rel_c:.3e})⇒ "
        + ("被抓到 ✓" if caught_c else "**没被抓到** ⇒ 检查失效 ✗"),
    ))

    # 转录保真的前置:未改坏的镜像必须与 Rust 输出逐位相符(在 main 里做)
    return results


def main() -> int:
    rust = run_rust()
    transcription_guard()
    # ★ 审检查本身:本脚本的"权威行"来自 **cargo test 的测试二进制** ⇒ 若该二进制**过期**
    #   (源码改了但没重建) ⇒ BENCH| 行可能缺失 ⇒ 旧版会抛 KeyError(看不出是"过期"还是"公式错")。
    #   ⇒ 缺行 ⇒ **重跑一次**(让 cargo 重建)仍缺 ⇒ 才报**明确的**失败并点名缺哪些行。
    try:
        data = rows(rust)
    except KeyError as e:
        print("[INFO] 首次解析缺行 %s ⇒ 重跑一次(cargo 可能需要重建测试二进制)" % (e,))
        rust = run_rust()
        try:
            data = rows(rust)
        except KeyError as e2:
            print("[FAIL] Rust 侧缺对拍行 %s ⇒ 本脚本无法取到权威值"
                  " ⇒ 检查测试二进制是否过期(cargo build --release --manifest-path kernel-rs/Cargo.toml)"
                  % (e2,))
            return 1

    # 镜像 ↔ Rust 的逐位一致性(负向测试的前提:镜像必须真的在测 Rust 的公式)
    temp_mirror, _ = mirror_const_power()
    temp_rust = rust[("const_power", "temp_final_K")]
    rel_mirror = abs(temp_mirror - temp_rust) / abs(temp_rust)
    print(f"[PASS] 镜像 ↔ Rust 逐位一致:恒定功率末温 镜像 {temp_mirror:.17e} vs Rust {temp_rust:.17e}"
          f"(rel={rel_mirror:.2e})" if rel_mirror <= 1e-12 else
          f"[FAIL] 镜像 ↔ Rust 不一致(rel={rel_mirror:.2e})⇒ 负向测试测不到真东西")
    if rel_mirror > 1e-12:
        return 1

    negatives = negative_tests()
    negative_ok = True
    for name, caught, detail in negatives:
        print(f"[{'PASS' if caught else 'FAIL'}] 负向测试 {name}:{detail}")
        negative_ok &= caught

    # ---- 逐行输出 ----
    for row in data:
        print(json.dumps(row, ensure_ascii=False, sort_keys=True))

    ok_count = sum(1 for row in data if row["ok"])
    analytic_rows = sum(1 for row in data if row["source"].startswith("解析闭式"))
    derived_rows = sum(1 for row in data if row["source"].startswith("models.heat.from_power"))
    cross_rows = len(data) - analytic_rows - derived_rows
    print(f"== {ok_count}/{len(data)} ok · 解析对照行 {analytic_rows} · derived 行 {derived_rows} "
          f"· 交叉核对行 {cross_rows} · 负向测试 {sum(1 for _, c, _ in negatives if c)}/{len(negatives)} 命中")
    print("== 注:所有『reference』都是**解析闭式 / 交叉核对**,**不是文献权威**;"
          "μ(T) 的系数是 derived(出处待核)⇒ 不主张权威")
    if not negative_ok:
        print("== 负向测试没红 ⇒ 检查本身失效 ⇒ 失败")
        return 1
    return 0 if ok_count == len(data) else 1


if __name__ == "__main__":
    sys.exit(main())
