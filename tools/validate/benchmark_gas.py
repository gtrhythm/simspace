#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**0-D 集总气路**(`gas.lumped_flow@1.0`)· 权威/闭式 对拍脚本。

★ **这条检查先审自己**:`ours` 一律取自 **Rust 实现**(`kernel-rs/src/models/gas_lumped.rs`)
  的单元测试输出(`BENCH|case|quantity|value`,由 `cargo test` 真跑出来),
  `reference` 只放**权威给出的值**或**独立推导路线的闭式真值** —— **不是自己跟自己比**:
    - **权威**:ISO 2533:1975 Standard Atmosphere 的表值(逐字)· NIST Chemistry WebBook 的
      气相热力学 `Cp°` · CODATA/SI 2019 的 `R_u` 定义值;
    - **闭式**:两条**与实现不同路线**的推导(能量方程路线 / 声速状态路线 / 不可压极限 /
      代数平衡点)⇒ 实现算错就会露馅;
    - **derived**:没有权威、也没有独立闭式的量 ⇒ `reference=None`,**不伪造**。

★ **本轮不引用厂商气动元件手册的数字**:本仓库**没有可逐字核对的厂商手册副本**
  ⇒ 手册级经验值(锐边薄板孔口 `C_d ≈ 0.61~0.62` 之类)**不作权威行**,
  只在算例参数里当**输入**出现,并在 note 里标明"经验值,非权威"。

★ **行分类**(写在 note 的方括号里):
    `[权威]`  —— reference 来自权威逐字出处;
    `[闭式]`  —— reference 是**独立路线**的解析真值(或解析恒等式);
    `[自洽]`  —— reference 是恒等式/记账闭合(自检,**不是**权威对拍);
    `[derived]`—— 无权威值 ⇒ reference=None,显式登记;
    `[负向]`  —— 负向测试:`ok=True` 的含义是"**确实被判红**"(见下)。

★ **负向测试的口径**:`[负向]` 行的 `ours` 是**被改坏**的系数算出来的值,
  `reference` 是好的值;**期望这一行被判红**(rel_diff ≫ tol)。
  因此 `[负向]` 行的 `ok=True` 表示"**如预期被拒**" —— 脚本的退出码规则:
  **所有行(含负向行)的 ok 都为真 ⇒ 退出码 0**;任何一行没如预期 ⇒ 退出码 1。

用法:
    python3 tools/validate/benchmark_gas.py [--json <报告.json>]

退出码:0 全过 · 1 有红(或实现闸门失败)。
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RS = REPO / "kernel-rs" / "src" / "models" / "gas_lumped.rs"

# ---------------------------------------------------------------------------
# 权威出处(逐字)
# ---------------------------------------------------------------------------

# ISO 2533:1975 Standard Atmosphere(标准大气的表值;表本身是权威数据)
SRC_ISO2533 = (
    "ISO 2533:1975 Standard Atmosphere(标准大气表:0 m 行 T=288.15 K / p=101 325 Pa / "
    "ρ=1.2250 kg/m³;11 000 m 行 T=216.65 K / p=22 632.06 Pa / ρ=0.36391 kg/m³)"
)
# NIST Chemistry WebBook(气相热力学 Cp°)+ CODATA/SI 2019 的 R_u 定义值
SRC_NIST = (
    "NIST Chemistry WebBook(gas phase thermochemistry:Cp°(298.15 K) — N₂ 29.124 · O₂ 29.376 · "
    "Ar 20.786 · CO₂ 37.135 J/(mol·K))+ CODATA/SI 2019 R_u = 8.31446261815324 J/(mol·K);"
    "干空气摩尔组成 78.08 / 20.95 / 0.93 / 0.04 %"
)
SRC_CODATA = "CODATA 2018 / SI 2019 定义值:R_u = 8.31446261815324 J/(mol·K)(精确)"

# ISO 2533 的表值(逐字抄进脚本,便于核对)
ISO = {
    "sealevel": {"T": 288.15, "p": 101325.0, "rho": 1.2250},
    "11km": {"T": 216.65, "p": 22632.06, "rho": 0.36391},
}
# NIST 的 Cp° 与干空气摩尔组成(逐字)
NIST_CP = {"N2": 29.124, "O2": 29.376, "Ar": 20.786, "CO2": 37.135}
NIST_MIX = {"N2": 0.7808, "O2": 0.2095, "Ar": 0.0093, "CO2": 0.0004}
R_U = 8.31446261815324  # CODATA/SI 2019(精确)

# ---------------------------------------------------------------------------
# 算例参数(与 `kernel-rs/src/models/gas_lumped.rs` 的单元测试**逐字同源**)
# ---------------------------------------------------------------------------

CASE = {
    "p_up": 600000.0,        # Pa
    "p_down": 500000.0,      # Pa
    "T": 293.15,             # K
    "area": 1.0e-6,          # m²
    "cd": 0.62,              # ★ 手册级经验值(非权威),只作算例输入
    "gamma": 1.400,
    "r_air": 287.058,        # J/(kg·K)(ISO 2533 两行反推的工作常量)
    "p_ref": 101325.0,       # Pa(标准体积参考压力)
    "t_ref": 273.15,         # K(标准体积参考温度)
    "p_supply": 600000.0,    # Pa(气源)
    "v_tank": 1.0e-3,        # m³(腔)
    "v_line": 1.0e-3,        # m³(管路)
    "q_demand": 1.0e-5,      # m³/s(管路远端负载,按管路压力)
    "dt": 5.0e-3,            # s
    "steps": 5000,           # 步
    "p_tank0": 480000.0,     # Pa(被扰动的初态)
    "p_line0": 520000.0,     # Pa
    "eps_small": 1.0e-6,     # 小压降极限的 ε = Δp/p
}

# ---------------------------------------------------------------------------
# 独立路线的推导(与 Rust 实现**不同**的公式 ⇒ 闭式对拍)
# ---------------------------------------------------------------------------


def critical_pressure_ratio(gamma: float) -> float:
    """r_crit = (2/(γ+1))^(γ/(γ−1)) —— 等熵流的声速条件(闭式)。"""
    return (2.0 / (gamma + 1.0)) ** (gamma / (gamma - 1.0))


def orifice_energy_route(p_up: float, p_down: float, t_k: float, area: float,
                         cd: float, gamma: float, r_spec: float) -> float:
    """**独立路线①**:能量方程 + 连续性(薄板孔口,未阻塞)。

    `T_c = T₁·r^((γ−1)/γ)` · `v_c = √(2c_p(T₁−T_c))` · `ρ_c = p₂/(R·T_c)` · `ṁ = C_d·ρ_c·A·v_c`
    —— 与实现的"孔口经典式"是两条不同的代数路线。
    """
    if p_up <= p_down:
        return 0.0
    ratio = p_down / p_up
    t_c = t_k * ratio ** ((gamma - 1.0) / gamma)
    v_c = math.sqrt(2.0 * (gamma * r_spec / (gamma - 1.0)) * t_k
                    * (1.0 - ratio ** ((gamma - 1.0) / gamma)))
    rho_c = p_down / (r_spec * t_c)
    return cd * rho_c * area * v_c


def orifice_sonic_route(p_up: float, t_k: float, area: float, cd: float,
                         gamma: float, r_spec: float) -> float:
    """**独立路线②**:声速状态(阻塞)。

    `p* = p₁(2/(γ+1))^(γ/(γ−1))` · `T* = 2T₁/(γ+1)` · `ρ* = p*/(RT*)` · `a* = √(γRT*)` · `ṁ = C_d·ρ*·a*·A`
    """
    two_over = 2.0 / (gamma + 1.0)
    p_star = p_up * two_over ** (gamma / (gamma - 1.0))
    t_star = t_k * two_over
    rho_star = p_star / (r_spec * t_star)
    a_star = math.sqrt(gamma * r_spec * t_star)
    return cd * rho_star * a_star * area


def orifice_unchoked_at(ratio: float, p_up: float, t_k: float, area: float,
                        cd: float, gamma: float, r_spec: float) -> float:
    """未阻塞式的**解析**表达式(用于在 r_crit 处与阻塞式对撞)。"""
    bracket = ratio ** (2.0 / gamma) - ratio ** ((gamma + 1.0) / gamma)
    return cd * area * p_up * math.sqrt(
        (2.0 * gamma / (r_spec * t_k * (gamma - 1.0))) * bracket)


def ideal_gas_density(p: float, t_k: float, r_spec: float) -> float:
    return p / (r_spec * t_k)


def ideal_gas_pressure(m: float, v: float, t_k: float, r_spec: float) -> float:
    return m * r_spec * t_k / v


def nist_gamma_air() -> float:
    """NIST 的 Cp° 混合 ⇒ 干空气的 γ(独立于实现的常量)。"""
    cp_mix = sum(NIST_MIX[key] * NIST_CP[key] for key in NIST_CP)
    return cp_mix / (cp_mix - R_U)


def equilibrium(p_supply: float, p_line_ref: float, q_demand: float, r_spec: float,
                t_k: float, a_in: float, cd_in: float, a_out: float, cd_out: float,
                gamma: float) -> tuple[float, float]:
    """**代数平衡点**(独立于时间积分):解两条平衡方程。

    ① `ṁ_in(p_supply → p_tank) = ṁ_out(p_tank → p_line)`(腔的质量账闭合)
    ② `ṁ_out(p_tank → p_line) = ṁ_drain(p_line)`(管路的质量账闭合)
    内层二分 `p_line`,外层二分 `p_tank`。
    """
    def flow(pu, pd, area, cd):
        if pu <= pd:
            return 0.0
        ratio = pd / pu
        if ratio > critical_pressure_ratio(gamma):
            return orifice_energy_route(pu, pd, t_k, area, cd, gamma, r_spec)
        return orifice_sonic_route(pu, t_k, area, cd, gamma, r_spec)

    def drain(pl):
        return pl * q_demand / (r_spec * t_k)

    def solve_line(p_tank):
        lo, hi = 1.0, p_supply
        for _ in range(200):
            mid = 0.5 * (lo + hi)
            if flow(p_tank, mid, a_out, cd_out) > drain(mid):
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    lo, hi = 1.0, p_supply
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        pl = solve_line(mid)
        if flow(p_supply, mid, a_in, cd_in) > flow(mid, pl, a_out, cd_out):
            lo = mid
        else:
            hi = mid
    p_tank = 0.5 * (lo + hi)
    return p_tank, solve_line(p_tank)


def mirror_integration(steps: int | None = None, dt: float | None = None) -> dict:
    """**Python 镜像**:独立重写一遍积分,用来核对 Rust 的终态(防"转录漂移")。"""
    steps = CASE["steps"] if steps is None else steps
    dt = CASE["dt"] if dt is None else dt
    r_spec, gamma, t_k = CASE["r_air"], CASE["gamma"], CASE["T"]
    std = r_spec * CASE["t_ref"] / CASE["p_ref"]

    def flow(pu, pd):
        if pu <= pd:
            return 0.0
        ratio = pd / pu
        if ratio > critical_pressure_ratio(gamma):
            return orifice_unchoked_at(ratio, pu, t_k, CASE["area"], CASE["cd"], gamma, r_spec)
        return orifice_sonic_route(pu, t_k, CASE["area"], CASE["cd"], gamma, r_spec)

    m_gas = CASE["p_tank0"] * CASE["v_tank"] / (r_spec * t_k)
    v_gas = m_gas * std
    m_line = CASE["p_line0"] * CASE["v_line"] / (r_spec * t_k)
    p_tank, p_line = CASE["p_tank0"], CASE["p_line0"]
    for _ in range(steps):
        flow_in = flow(CASE["p_supply"], p_tank)
        flow_out = flow(p_tank, p_line)
        flow_drain = p_line * CASE["q_demand"] / (r_spec * t_k)
        v_gas += (flow_in - flow_out) * std * dt
        m_gas = v_gas / std
        p_tank = ideal_gas_pressure(m_gas, CASE["v_tank"], t_k, r_spec)
        m_line += (flow_out - flow_drain) * dt
        p_line = ideal_gas_pressure(m_line, CASE["v_line"], t_k, r_spec)
    return {"p_tank": p_tank, "p_line": p_line, "v_gas": v_gas,
            "flow_in": flow_in, "flow_out": flow_out, "flow_drain": flow_drain}


# ---------------------------------------------------------------------------
# 第 0 步:实现闸门 —— Rust 实现必须先跑通(并吐出 BENCH 行)
# ---------------------------------------------------------------------------

def find_cargo() -> str | None:
    for cand in (Path.home() / ".cargo" / "bin" / "cargo",
                 Path("/usr/local/cargo/bin/cargo")):
        if cand.exists():
            return str(cand)
    return shutil.which("cargo")


def run_rust_bench() -> dict[str, float]:
    """跑 `cargo test --lib gas_lumped -- --nocapture` ⇒ 解析 `BENCH|case|quantity|value`。"""
    cargo = find_cargo()
    if cargo is None:
        print("[FAIL] 找不到 cargo(实现闸门跑不了)⇒ 不放行")
        print("       (cargo 不在 PATH;请用 ~/.cargo/bin/cargo 或 /usr/local/cargo/bin/cargo)")
        raise SystemExit(1)
    cmd = [cargo, "test", "--manifest-path", str(REPO / "kernel-rs" / "Cargo.toml"),
           "--release", "--lib", "gas_lumped", "--", "--nocapture"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print("[FAIL] Rust 单元测试有红(实现闸门):")
        print(proc.stdout[-3000:])
        print(proc.stderr[-1000:])
        raise SystemExit(1)
    rows: dict[str, float] = {}
    pattern = re.compile(r"BENCH\|([^|]*)\|([^|]*)\|([-+0-9.eE]+)")
    for line in proc.stdout.splitlines():
        # ★ 用正则而不是 startswith:测试框架的 "test ... ok" 与 BENCH 行可能同一行
        match = pattern.search(line)
        if match is None:
            continue
        case, quantity, value = match.groups()
        rows[f"{case}|{quantity}"] = float(value)
    if not rows:
        print("[FAIL] Rust 没有吐出任何 BENCH| 行(实现闸门):")
        print(proc.stdout[-2000:])
        raise SystemExit(1)
    tail = [ln for ln in proc.stdout.splitlines() if "test result:" in ln]
    print(f"[PASS] 实现闸门:cargo test --lib gas_lumped 通过({tail[-1].strip() if tail else 'ok'})"
          f"· 读到 {len(rows)} 行 BENCH 数据")
    return rows


def transcription_guard() -> None:
    """转录保真:脚本引用的关键表达式必须逐字出现在 Rust 实现里(防两边脱钩)。"""
    own = RS.read_text(encoding="utf-8")
    needles = [
        ("ratio.powf(2.0 / gamma) - ratio.powf((gamma + 1.0) / gamma)", own),   # 未阻塞式
        ("(2.0 / (gamma + 1.0)).powf((gamma + 1.0) / (2.0 * (gamma - 1.0)))", own),  # 阻塞式因子
        ("cd * area * p_up * (gamma / (r_spec * temp_k)).sqrt() * factor", own),  # 阻塞式
        ("cd * area * p_up * factor.sqrt()", own),                                # 未阻塞式
        ("let std_factor = inputs.r_spec * inputs.t_ref / inputs.p_ref;", own),  # 标准体积流量
        ("inputs.p_ref * v_gas / (inputs.r_spec * inputs.t_ref)", own),           # 体积账→质量账
        ("p_line_used * inputs.q_demand / (inputs.r_spec * inputs.temp_k)", own),  # 负载折算
        ("let m_line = state.m_line + (outlet.mass_flow - flow_drain) * dt_s;", own),
        ('pub const MODEL_ID: &str = "gas.lumped_flow";', own),
    ]
    missing = [n for n, t in needles if n not in t]
    if missing:
        print("[FAIL] 转录漂移:Rust 文件里找不到这些表达式(脚本与实现脱钩):")
        for m in missing:
            print("   -", m)
        raise SystemExit(1)
    print(f"[PASS] 转录保真:{len(needles)} 处核心表达式与 Rust 实现逐字对应")


# ---------------------------------------------------------------------------
# 对拍行
# ---------------------------------------------------------------------------

def build_rows(bench: dict[str, float]) -> list[dict]:
    rows: list[dict] = []

    def add(case, quantity, ours, reference, tol, source, note, kind="闭式"):
        """kind ∈ {权威, 闭式, 自洽, derived, 负向}。

        ★ **零参照的行**(reference == 0)⇒ 相对差没有意义 ⇒ 容差按**绝对**量给,
          `rel_diff` 记 None(绝对偏差写在 note 里)。
        """
        negative = kind == "负向"
        if reference is None or kind == "derived":
            rel = None
            ok = True
        elif reference == 0.0:
            rel = None
            ok = abs(ours) <= tol if not negative else abs(ours) > tol
            note = note + f"(零参照 ⇒ 容差按**绝对**量给;绝对偏差 {abs(ours):.3e})"
        else:
            rel = abs(ours - reference) / max(1e-30, abs(reference))
            if negative:
                # 负向测试:期望"被改坏的值被判红"(rel_diff ≫ tol)
                ok = rel > tol
            else:
                ok = rel <= tol
        rows.append({
            "case": case,
            "quantity": quantity,
            "ours": ours,
            "reference": reference,
            "rel_diff": rel,
            "tol": tol,
            "ok": ok,
            "source": source,
            "note": f"[{kind}] {note}",
        })

    def need(key):
        if key not in bench:
            raise SystemExit(f"[FAIL] Rust 没有吐出需要的 BENCH 行:{key}")
        return bench[key]

    # ---- ① 权威:ISO 2533:1975 标准大气 ----
    add("ISO2533 标准大气 0 m", "density_kg_per_m3",
        need("iso2533_sealevel|density_kg_per_m3"),
        ISO["sealevel"]["rho"], 1e-4, SRC_ISO2533,
        "由 ISO 表的 p/T 反算密度,须回到表里的 ρ(表的取整级 ⇒ 容差 1e-4)",
        kind="权威")
    add("ISO2533 标准大气 11 km", "density_kg_per_m3",
        need("iso2533_11km|density_kg_per_m3"),
        ISO["11km"]["rho"], 1e-4, SRC_ISO2533,
        "同上;ISO 表 11 000 m 行 ρ = 0.36391 kg/m³",
        kind="权威")
    add("ISO2533 标准大气 0 m", "pressure_from_table_mass_Pa",
        need("iso2533_sealevel|pressure_from_table_mass_Pa"),
        ISO["sealevel"]["p"], 1e-4, SRC_ISO2533,
        "★ 回代口径:质量取自 ISO 的密度行 ⇒ 验的是我们的状态方程,不是独立测量",
        kind="权威")
    add("ISO2533 标准大气 11 km", "pressure_from_table_mass_Pa",
        need("iso2533_11km|pressure_from_table_mass_Pa"),
        ISO["11km"]["p"], 1e-4, SRC_ISO2533,
        "★ 回代口径:同上(ISO 表的 p 给到 0.01 Pa)",
        kind="权威")
    add("ISO2533 两行交叉", "R_implied_ratio",
        need("iso2533_cross|R_implied_ratio"),
        1.0, 1e-4, SRC_ISO2533,
        "同一张表的 0 m 行与 11 km 行必须反推出**同一个**比气体常数(比值 ⇒ 1)",
        kind="闭式")

    # ---- ② 权威:NIST 热力学 + CODATA ----
    gamma_nist = nist_gamma_air()
    add("NIST 热力学(干空气)", "gamma_air_from_nist_cp",
        need("nist_thermo|gamma_air_from_nist_cp"),
        gamma_nist, 1e-12, SRC_NIST,
        "Rust 与脚本各自按 NIST 的 Cp° 混合算 γ ⇒ 两边必须逐位一致")
    add("NIST 热力学(干空气)", "gamma_air(模型默认值)",
        need("nist_thermo|gamma_air"),
        gamma_nist, 5e-4, SRC_NIST,
        "★ 模型的默认 γ = 1.400 须与 NIST 口径一致(容差按 NIST 数据的取整级给)",
        kind="权威")
    add("CODATA / SI 2019", "r_universal_J_per_mol_K",
        need("constants|r_universal_J_per_mol_K"),
        R_U, 1e-15, SRC_CODATA,
        "常量守卫:实现里的 R_u 必须逐字等于 SI 2019 的定义值",
        kind="权威")
    add("工作常量", "r_air_J_per_kg_K",
        need("constants|r_air_J_per_kg_K"),
        None, None, "kernel-rs/src/models/gas_lumped.rs(ISO 2533 两行反推:287.0529 / 287.0592)",
        "R_air 是**工作常量**(取 ISO 两行的共同值)⇒ 无独立权威 ⇒ derived,登记",
        kind="derived")

    # ---- ③ 闭式:孔口流量(两条独立路线) ----
    sub_ref = orifice_energy_route(CASE["p_up"], CASE["p_down"], CASE["T"], CASE["area"],
                                   CASE["cd"], CASE["gamma"], CASE["r_air"])
    add("未阻塞孔口 600→500 kPa", "mass_flow_kg_s",
        need("subsonic_orifice|mass_flow_kg_s"),
        sub_ref, 1e-12, "闭式(能量方程路线:T_c/T₁=r^((γ−1)/γ)、v_c=√(2c_p(T₁−T_c))、ρ_c=p₂/(RT_c))",
        "★ 独立路线对拍:实现的『孔口经典式』vs 能量方程路线,两条代数路线必须一个数",
        kind="闭式")
    add("未阻塞孔口 600→500 kPa", "pressure_ratio",
        need("subsonic_orifice|pressure_ratio"),
        CASE["p_down"] / CASE["p_up"], 1e-15, "闭式(压比 r = p₂/p₁)",
        "工况回显:600 kPa → 500 kPa ⇒ r = 5/6",
        kind="闭式")
    chk_ref = orifice_sonic_route(CASE["p_up"], CASE["T"], CASE["area"], CASE["cd"],
                                   CASE["gamma"], CASE["r_air"])
    add("阻塞孔口 600→100 kPa", "mass_flow_kg_s",
        need("choked_orifice|mass_flow_kg_s"),
        chk_ref, 1e-12, "闭式(声速状态路线:p*=p₁(2/(γ+1))^(γ/(γ−1))、T*=2T₁/(γ+1)、ṁ=C_d·ρ*·a*·A)",
        "★ 独立路线对拍:实现的『声速式』vs 声学路线",
        kind="闭式")
    add("阻塞孔口 600→100 kPa", "critical_ratio",
        need("choked_orifice|critical_ratio"),
        critical_pressure_ratio(CASE["gamma"]), 1e-12,
        "闭式(等熵声速条件 r_crit=(2/(γ+1))^(γ/(γ−1));γ=1.4 ⇒ 0.52828)",
        "临界压比;另有一行『两支在 r_crit 处连续』的闭式对拍",
        kind="闭式")
    # 两支连续性:未阻塞式在 r_crit 处的解析值 vs 阻塞式
    r_crit = critical_pressure_ratio(CASE["gamma"])
    cont_ref = orifice_unchoked_at(r_crit, CASE["p_up"], CASE["T"], CASE["area"],
                                   CASE["cd"], CASE["gamma"], CASE["r_air"])
    add("临界压比连续性", "mass_flow_at_critical_kg_s",
        need("choked_orifice|mass_flow_at_critical_kg_s"),
        cont_ref, 1e-12, "闭式(未阻塞式在 r=r_crit 处的解析值)",
        "★ 连续性:实现的两支在声速点必须相等(否则模型在临界处不连续)",
        kind="闭式")
    add("临界压比连续性", "mass_flow_just_below_critical_kg_s",
        need("choked_orifice|mass_flow_just_below_critical_kg_s"),
        cont_ref, 1e-12, "闭式(同上)",
        "★ 同一临界值从另一侧(r 略小于 r_crit ⇒ 走阻塞支路)取到 ⇒ 两侧必须一致",
        kind="闭式")
    # 小压降 ⇒ 经典不可压孔口律
    p_small = CASE["p_up"] * (1.0 - CASE["eps_small"])
    dp = CASE["p_up"] - p_small
    rho1 = ideal_gas_density(CASE["p_up"], CASE["T"], CASE["r_air"])
    incompressible_ref = CASE["cd"] * CASE["area"] * math.sqrt(2.0 * dp * rho1)
    add("小压降极限(ε=1e-6)", "mass_flow_kg_s",
        need("incompressible_limit|mass_flow_kg_s"),
        incompressible_ref, 1e-5,
        "闭式(经典不可压孔口律 ṁ=C_d·A·√(2Δp·ρ₁),ρ₁=p₁/(RT₁))",
        "★ 极限对拍:压降趋零时可压缩律必须回到不可压律;残差是 O(ε) 的截断(容差按截断级给)",
        kind="闭式")

    # ---- ④ 守恒自检:流入=流出 ⇒ 体积不变 ----
    p_tank_eq, p_line_eq = equilibrium(CASE["p_supply"], 500000.0, CASE["q_demand"],
                                       CASE["r_air"], CASE["T"], CASE["area"], CASE["cd"],
                                       CASE["area"], CASE["cd"], CASE["gamma"])
    add("守恒自检(稳态)", "equilibrium_p_tank_Pa",
        need("conservation|equilibrium_p_tank_Pa"),
        p_tank_eq, 1e-9, "闭式(代数平衡点:两条平衡方程的嵌套二分,★ 与时间积分无关的独立路线)",
        "★ 积分的终态必须落回**代数**算出的平衡点(两套完全不同的算法互证)",
        kind="闭式")
    add("守恒自检(稳态)", "equilibrium_p_line_Pa",
        need("conservation|equilibrium_p_line_Pa"),
        p_line_eq, 1e-9, "闭式(同上)",
        "管路压力同样落在代数平衡点上",
        kind="闭式")
    add("守恒自检(稳态)", "v_gas_drift_last_tenth_m3",
        need("conservation|v_gas_drift_last_tenth_m3"),
        0.0, 1e-9, "自洽恒等式(流入=流出 ⇒ 体积不变 ⇒ 漂移 = 0)",
        "★ 守恒自检本体:末段(最后 10%)腔内标准体积的漂移必须为 0",
        kind="自洽")
    add("守恒自检(稳态)", "flow_in_minus_out_kg_s",
        need("conservation|flow_in_minus_out_kg_s"),
        0.0, 1e-9, "自洽恒等式(腔的质量账闭合)",
        "稳态时进流量 = 出流量",
        kind="自洽")
    add("守恒自检(稳态)", "flow_out_minus_drain_kg_s",
        need("conservation|flow_out_minus_drain_kg_s"),
        0.0, 1e-9, "自洽恒等式(管路的质量账闭合)",
        "稳态时出流量 = 远端负载",
        kind="自洽")
    add("守恒自检(逐步)", "mass_closure_residual_kg",
        need("conservation|mass_closure_residual_kg"),
        0.0, 1e-15, "自洽恒等式(∫(ṁ_in−ṁ_out)dt = Δm_gas)",
        "质量账逐步闭合(浮点意义下)",
        kind="自洽")

    # ---- ⑤ 镜像互证(防"转录漂移"):Python 独立重写一遍积分 ----
    mirror = mirror_integration()
    add("镜像互证", "p_tank_Pa",
        need("conservation|equilibrium_p_tank_Pa"),
        mirror["p_tank"], 1e-9, "闭式(Python 镜像:同一积分的独立重写)",
        "★ 防止脚本与实现脱钩:镜像的终态必须与 Rust 的终态一致",
        kind="闭式")
    add("镜像互证", "p_line_Pa",
        need("conservation|equilibrium_p_line_Pa"),
        mirror["p_line"], 1e-9, "闭式(Python 镜像)",
        "同上(管路侧)",
        kind="闭式")

    # ---- ⑥ 负向测试:改坏系数 ⇒ 必须红 ----
    good_sub = need("subsonic_orifice|mass_flow_kg_s")
    add("负向测试", "mass_flow_kg_s(C_d 0.62→0.72)",
        need("negative_cd_corrupt|mass_flow_kg_s"),
        good_sub, 1e-9, "负向测试(把实现的 C_d 改坏后重算同一工况)",
        "★ 期望本行判红:ok=True 的含义是『**确实被判红**』",
        kind="负向")
    add("负向测试", "mass_flow_kg_s(γ 1.4→1.3)",
        need("negative_gamma_corrupt|mass_flow_kg_s"),
        good_sub, 1e-9, "负向测试(把实现的 γ 改坏后重算同一工况)",
        "★ 期望本行判红",
        kind="负向")
    add("负向测试", "mass_flow_kg_s(R 287.058→300)",
        need("negative_r_corrupt|mass_flow_kg_s"),
        good_sub, 1e-9, "负向测试(把实现的 R 改坏后重算同一工况)",
        "★ 期望本行判红",
        kind="负向")

    # ---- ⑦ derived 行(无权威值 ⇒ reference=None,不伪造) ----
    add("derived(充气轨迹)", "p_tank_final_Pa",
        need("derived_charge|p_tank_final_Pa"),
        None, None, "kernel-rs/src/models/gas_lumped.rs(0-D 集总积分的终态)",
        "★ 无权威值:整条充气轨迹的终态没有可引的权威数字 ⇒ 显式登记,不伪造参照",
        kind="derived")
    add("derived(充气轨迹)", "v_gas_final_m3",
        need("derived_charge|v_gas_final_m3"),
        None, None, "kernel-rs/src/models/gas_lumped.rs(0-D 集总积分的终态)",
        "★ 无权威值 ⇒ 显式登记",
        kind="derived")
    return rows


# ---------------------------------------------------------------------------
# 接线状态(诚实记账):共享文件由 Lead 落 ⇒ 本脚本只报告,不修改
# ---------------------------------------------------------------------------

def wiring_report() -> list[str]:
    out = []
    catalog = REPO / "models" / "catalog.json"
    entry_present = False
    if catalog.exists():
        data = json.loads(catalog.read_text(encoding="utf-8"))
        entry_present = any(e.get("id") == "gas.lumped_flow" for e in data.get("entries", []))
    out.append(f"[{'已接线' if entry_present else '待 Lead 接线'}] models/catalog.json 的 fluid 域条目"
               f" gas.lumped_flow@1.0")
    fixtures = (REPO / "kernel-rs" / "src" / "fixtures.rs").read_text(encoding="utf-8")
    reg_present = "gas.lumped_flow" in fixtures
    out.append(f"[{'已接线' if reg_present else '待 Lead 接线'}] kernel-rs/src/fixtures.rs "
               f"make_registry() 的注册行")
    return out


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> int:
    bench = run_rust_bench()
    transcription_guard()
    rows = build_rows(bench)

    print(f"{'case':<26} {'quantity':<32} {'ours':>16} {'reference':>16} "
          f"{'rel_diff':>10} {'tol':>9} ok  source · note")
    print("-" * 200)
    all_ok = True
    for r in rows:
        all_ok &= bool(r["ok"])
        ours = "-" if r["ours"] is None else f"{r['ours']:.10g}"
        ref = "-" if r["reference"] is None else f"{r['reference']:.10g}"
        rel = "-" if r["rel_diff"] is None else f"{r['rel_diff']:.3e}"
        tol = "-" if r["tol"] is None else f"{r['tol']:.0e}"
        mark = "✓" if r["ok"] else "✗"
        print(f"{r['case']:<26} {r['quantity']:<32} {ours:>16} {ref:>16} "
              f"{rel:>10} {tol:>9} {mark}  {r['source']} · {r['note']}")

    counts = {}
    for r in rows:
        kind = r["note"].split("]")[0].lstrip("[")
        counts[kind] = counts.get(kind, 0) + 1
    print("-" * 200)
    print("== 行分类:" + " · ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print("== 退出码规则:所有行 ok ⇒ 0;`[负向]` 行的 ok=True 表示『确实被判红』")
    for line in wiring_report():
        print("== " + line)
    print("== 诚实边界:本轮**不引用厂商气动元件手册数字**作权威(仓库内无可逐字核对的副本)"
          "⇒ C_d 只作算例输入;ISO 6358 / EN 983 / ISO 5167-2 / AGA-3 的表号与系数**未核** ⇒ 不引")

    if "--json" in sys.argv:
        index = sys.argv.index("--json")
        path = Path(sys.argv[index + 1]) if index + 1 < len(sys.argv) else Path("benchmark_gas.json")
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"== 报告已写:{path}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
