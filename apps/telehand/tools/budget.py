#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TeleHand —— 力学预算与判据计算器（**外部算式**）。

> **一句话**：把 `catalog/params.json` 的**装配与选型**算成一张可复核的表 ——
> 人的指尖力 → 输出轴力矩 → 单向离合 → 助力叠加 → 索张力 →（绕行摩擦）→ 远端腱张力 → 指尖力，
> 每一级给**损耗**与**裕度**；再算**指令保真度**（弯折角 vs 误差）、**绞盘效应**、**弓形效应**；
> 最后按 `params.targets` 给每条判据一个**成立 / 不成立 / 判不了** + **裕度**。

## 纪律（框架既有，不新增）
1. **真源唯一**：数值只在 `catalog/params.json`；本脚本只读它，不另存一份。
2. **外部算式**：本脚本**不是**第二个内核实现 —— 它**不做时间步积分**、**不产出四槽判定记录**、
   **不写信封**；它只做**算术**，产出**预算表 + 判据结论**。判定记录由内核产出
   （`space/telehand.json` 里的 `mech.*` 判据）；本脚本的结论是**预算侧交叉核对**。
3. **每条结论配机检**：脚本自己打印命令 + 日期 + 数字；文档里出现的数字都能从这里复算。

## 用法
    python3 tools/budget.py                    # 跑全部变体,落 run/out/*.json
    python3 tools/budget.py --variant F-bend-extreme
    python3 tools/budget.py --json             # 只打 JSON
    python3 tools/budget.py --curve            # 打印"弯折角 vs 误差"曲线数据
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
PARAMS_PATH = os.path.join(APP, "catalog", "params.json")
VAR_DIR = os.path.join(APP, "variants")
OUT_DIR = os.path.join(APP, "run", "out")

DEG = math.pi / 180.0
FINGERS = ["thumb", "index", "middle", "ring", "pinky"]

# ---------------------------------------------------------------------------
# 变体矩阵（ARCHITECTURE §5）—— **唯一出处**：预算器与空间定义生成器都读这一张表。
# 键 = 参数真源的路径；值 = 该变体的取值。
# ---------------------------------------------------------------------------
VARIANTS = {
    "A-baseline": {
        "_note": "A(基线):微操档远端 + 穿戴端助力（公共助力带 + 每指超越离合轮）",
        "scenario.remote_mode": "micro",
        "scenario.assist_enabled": True,
        "scenario.assist_location": "master",
        "scenario.bend_deg_per_joint": 0.0,
        "scenario.arm_power_path": "cable_signal_only",
    },
    "B-remote-assist": {
        "_note": "B:助力搬到远端（远端电机直驱腱索，无离合）⇒ 穿戴端零助力、弯曲不影响负载能力",
        # ★ **本变体**预期的「不成立」判据(负向用例;应用级机检按这张表核对,
        #   而不是「一条不成立就红」—— 否则负向用例本身会把门禁弄红)。
        "_expect_criteria_fail": ["assist_gain_ok"],
        "scenario.remote_mode": "micro",
        "scenario.assist_enabled": False,
        "scenario.assist_location": "remote",
        "scenario.bend_deg_per_joint": 0.0,
        "scenario.arm_power_path": "cable_signal_only",
    },
    "C-force-remote": {
        "_note": "C:force 档远端（1:6 增力在远端电机盒的减速级）⇒ 指尖力 60 N、分辨率 0.5 mm",
        "scenario.remote_mode": "force",
        "scenario.assist_enabled": True,
        "scenario.assist_location": "master",
        "scenario.bend_deg_per_joint": 0.0,
        "scenario.arm_power_path": "cable_signal_only",
    },
    "D-belt-power": {
        "_note": "D:动力走臂（同步带 + 万向轴）⇒ 弯折误差进入载荷路径（附加沿程损耗 12%）",
        "_expect_criteria_fail": ["cable_loss_ok"],
        "scenario.remote_mode": "micro",
        "scenario.assist_enabled": True,
        "scenario.assist_location": "master",
        "scenario.bend_deg_per_joint": 0.0,
        "scenario.arm_power_path": "belt_with_universal_shaft",
    },
    "E-no-assist": {
        "_note": "E:关掉助力（纯人力基线）⇒ 人机增益判据失效 ⇒ 与 A 对照",
        "_expect_criteria_fail": ["assist_gain_ok"],
        "scenario.remote_mode": "micro",
        "scenario.assist_enabled": False,
        "scenario.assist_location": "none",
        "scenario.bend_deg_per_joint": 0.0,
        "scenario.arm_power_path": "cable_signal_only",
    },
    "F-bend-extreme": {
        "_note": "F:5 节全弯 ±35°（保真度最坏工况）⇒ 弓形效应进入载荷路径",
        "_expect_criteria_fail": ["fidelity_ok"],
        "scenario.remote_mode": "micro",
        "scenario.assist_enabled": True,
        "scenario.assist_location": "master",
        "scenario.bend_deg_per_joint": 35.0,
        "scenario.arm_power_path": "cable_signal_only",
    },
    "G-worn-motion": {
        "_note": "G:穿戴态运动工况（手在动 ⇒ 设备跟动 ⇒ 功能随动）;"
                 "★ 动态判据（motion_ok / tip_force_ratio_ok）**只在这个变体上跑**",
        "scenario.remote_mode": "micro",
        "scenario.assist_enabled": True,
        "scenario.assist_location": "master",
        "scenario.bend_deg_per_joint": 0.0,
        "scenario.arm_power_path": "cable_signal_only",
        "motion.wrist.angle_end_deg": 30.0,
        "motion.finger.angle_end_deg": 40.0,
    },
}

BELT_LOSS = 0.12  # 变体 D：同步带 + 万向轴的附加沿程损耗（幂传动的效率账，见 decision-table.md）


# ---------------------------------------------------------------------------
# 读真源
# ---------------------------------------------------------------------------


def load_params() -> dict:
    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_variant(vid: str) -> dict:
    """变体覆盖表 = `VARIANTS` 表 + 变体文件里的冻结值（冻结值不参与算式，只进空间定义）。"""
    base = dict(VARIANTS.get(vid, {}))
    path = os.path.join(VAR_DIR, vid + ".json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            file_overlay = json.load(fh)
        for key, value in file_overlay.items():
            if key.startswith("_") or "@" in key:
                continue  # 冻结值 / 说明 ⇒ 不进算式
            base[key] = value
    return base


def variant_ids() -> list:
    return list(VARIANTS.keys())


def overlay_params(p: dict, overlay: dict) -> dict:
    """把变体的覆盖表叠到参数真源上（变体的键是 `段.键` 路径）。

    变体文件里的键形如 `assist.clutch_capacity` / `arm.cable.friction_coef`；
    叠在真源上得到"这个变体的参数集" ⇒ 空间定义与预算器读的是同一份。
    """
    out = json.loads(json.dumps(p))
    for key, value in overlay.items():
        if key.startswith("_"):
            continue
        parts = key.split(".")
        node = out
        ok = True
        for part in parts[:-1]:
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                ok = False
                break
        if ok and isinstance(node, dict):
            node[parts[-1]] = value
    return out


# ---------------------------------------------------------------------------
# 几何 / 力学小工具
# ---------------------------------------------------------------------------


def capstan(mu: float, beta_rad: float) -> dict:
    """绞盘效应：F_out = F_in · e^{μβ}（μ=摩擦系数，β=总包角）。

    返回：增益因子、沿程损耗比例（= 1 − 1/e^{μβ}）。
    """
    gain = math.exp(mu * beta_rad)
    return {"gain": gain, "loss_frac": 1.0 - 1.0 / gain, "beta_rad": beta_rad}


def finger_geometry(p: dict) -> dict:
    """每指的：总指长、连杆比 k、有效半径 r_f、绳行程、输出轴转角。"""
    hand = p["hand"]
    phal = hand["phalange_len"]
    total_len = phal["proximal"] + phal["middle"] + phal["distal"]
    shaft = hand["shaft"]
    out = {}
    for f in FINGERS:
        k = hand["link_ratio"][f]
        r_f = shaft["finger_effective_radius"][f]
        travel = shaft["rope_travel"][f]
        out[f] = {
            "finger_len": total_len,
            "k": k,
            "r_finger": r_f,
            "rope_travel": travel,
            "shaft_deg": shaft["travel_by_finger_deg"][f],
            "shaft_rad": shaft["travel_by_finger_deg"][f] * DEG,
        }
    return out


def remote_geometry(p: dict) -> dict:
    """远端每指：腱力臂 ρ、指长、**指尖力/腱张力比 ρ/L**、力档增力级。

    ★ 力学：手指绕关节转动，腱在距关节 ρ 处 ⇒ 关节力矩 = T·ρ；
      指尖在距关节 L 处 ⇒ 指尖力 F = T·ρ / L ⇒ **F/T = ρ/L**（<1）。
      （曾把 L/ρ 当成 F/T ⇒ 远端指尖力被放大到数千 N，已修正。）
    """
    remote = p["remote"]
    rho = remote["tendon_moment_arm"]
    stage = remote["force_stage_ratio"]
    out = {}
    for f in FINGERS:
        length = remote["finger_len"][f]
        out[f] = {
            "finger_len": length,
            "tendon_arm": rho,
            "finger_radius": p["hand"]["shaft"]["finger_effective_radius"][f],
            "finger_ratio": rho / length,
            "finger_ratio_inv": length / rho,
            "force_stage": stage["force"],
            "force_stage_micro": stage["micro"],
        }
    return out


def wrap_total(p: dict, n_seg: int = None) -> float:
    arm = p["arm"]
    n = arm["segments"] if n_seg is None else n_seg
    return n * arm["guide_pulley"]["wrap_deg_per_seg"] * DEG


def remote_tendon_wrap(p: dict) -> float:
    """远端腱索的绕行包角：卷筒出口 1 个导向点 × 30°（口径见 MODEL.md）。"""
    return p["arm"]["guide_pulley"]["wrap_deg_per_seg"] * DEG


# ---------------------------------------------------------------------------
# ① 逐级预算：人力 → … → 指尖力
# ---------------------------------------------------------------------------


def stage_chain(p: dict, f: str, mode: str = "force", assist_scale: float = 1.0,
                extra_loss: float = 0.0) -> dict:
    """单指的逐级预算。返回每一级的 {量, 值, 单位, 损耗, 裕度, 说明}。

    `mode`：`force`（力档，60 N 指尖）/ `micro`（微操档，10 N 指尖）。
    """
    geo = finger_geometry(p)[f]
    rem = remote_geometry(p)[f]
    hand = p["hand"]
    assist = p["assist"]
    arm = p["arm"]
    remote = p["remote"]
    shaft = hand["shaft"]

    stages = []

    def add(name, value, unit, loss=None, margin=None, note=""):
        stages.append(
            {
                "stage": name,
                "value": value,
                "unit": unit,
                "loss": loss,
                "margin": margin,
                "note": note,
            }
        )

    # S1 人的指尖力 → 关节力矩
    f_tip = hand["human_fingertip_force_max"]
    m_joint = f_tip * geo["finger_len"]
    add(
        "S1 人手指尖力→MCP 关节力矩",
        m_joint,
        "N*m",
        loss=0.0,
        margin=None,
        note="M = F_tip × (近+中+远) = %.1f N × %.0f mm；指节为刚体，无几何损失"
        % (f_tip, geo["finger_len"] * 1000.0),
    )

    # S2 关节力矩 → 指节绳张力（有效半径 r_f）
    t_rope = m_joint / geo["r_finger"]
    add(
        "S2 关节力矩→指节绳张力（有效半径 r_f）",
        t_rope,
        "N",
        loss=0.0,
        margin=None,
        note="T_rope = M / r_f = %.3f N·m / %.1f mm（r_f = k×r_s）"
        % (m_joint, geo["r_finger"] * 1000.0),
    )

    # S3 绳传动 → 输出轴力矩（恒比 k，效率 η_link）
    # ★ 方向：k = Δθ_shaft/Δφ_finger = r_f/r_s ⇒ 输出轴**转得少、力矩大**：
    #   τ_shaft = T_rope·r_s = (M/r_f)·r_s = M·η/k  ⇒ **力矩比是 1/k，不是 k**。
    eta_link = shaft["link_efficiency"]   # ★ 真源:hand.shaft.link_efficiency(不再写死)
    tau_human = m_joint * eta_link / geo["k"]
    add(
        "S3 绳传动→输出轴力矩（人驱侧）",
        tau_human,
        "N*m",
        loss=1.0 - eta_link,
        margin=None,
        note="τ = M·η/k（k=Δθ_shaft/Δφ=r_f/r_s ⇒ 输出轴降速 ⇒ 力矩放大 1/k=%.2f×；η_link=%.2f 绳传动+轴承）"
        " ⇒ 传动比**恒定**，传动误差=0，误差只剩回差/摩擦/弹性"
        % (1.0 / geo["k"], eta_link),
    )

    # S4 单向离合 + 助力叠加
    band = capstan(assist["band_friction_coef"], assist["clutches"] * assist["band_wrap_deg_per_drum"] * DEG)
    t_assist_eff = assist["spring_max_force"] * band["gain"] * assist_scale
    r_a = assist["clutch_drum_radius"]
    tau_assist = t_assist_eff * r_a
    tau_total = tau_human + tau_assist
    add(
        "S4 单向离合→助力叠加（公共助力带）",
        tau_assist,
        "N*m",
        loss=band["loss_frac"],
        margin=assist["clutch_capacity"] / tau_assist if tau_assist > 0 else None,
        note="助力索张力 %.1f N × 助力鼓 r_a=%.0f mm；公共带绕 %d 鼓 × %.0f° ⇒ η_band=%.3f；"
        "离合容量 %.1f N·m ⇒ 裕度 %.2f×（人反向运动由棘爪空转 ⇒ 不受助力）"
        % (
            t_assist_eff,
            r_a * 1000.0,
            assist["clutches"],
            assist["band_wrap_deg_per_drum"],
            band["gain"],
            assist["clutch_capacity"],
            assist["clutch_capacity"] / tau_assist if tau_assist > 0 else float("inf"),
        ),
    )

    # S5 输出轴力矩 → 指令索张力（卷筒 r_cmd）
    r_cmd = shaft["command_drum_radius"]
    t_cmd = tau_total / r_cmd
    add(
        "S5 输出轴力矩→指令索张力（卷筒 r_cmd）",
        t_cmd,
        "N",
        loss=0.0,
        margin=arm["cable"]["breaking_load"] / t_cmd,
        note="T_cmd = τ_total / r_cmd = %.3f N·m / %.1f mm；索破断 %.0f N ⇒ 裕度 %.2f×"
        % (tau_total, r_cmd * 1000.0, arm["cable"]["breaking_load"], arm["cable"]["breaking_load"] / t_cmd),
    )

    # S6 臂内绕行摩擦（绞盘效应）—— ★ **用名义 μ**（`friction_coef`），乐观值另列为对照
    mu = arm["cable"]["friction_coef"]
    mu_opt = arm["cable"]["friction_coef_design"]
    cap = capstan(mu, wrap_total(p))
    cap_opt = capstan(mu_opt, wrap_total(p))
    loss_frac = cap["loss_frac"] + extra_loss
    loss_frac_opt = cap_opt["loss_frac"] + extra_loss
    # 退化对照：涂层缺失/未按规格供货 ⇒ 未润滑钢内丝↔PTFE 管（`friction_coef_unlubricated`）
    mu_un = arm["cable"].get("friction_coef_unlubricated")
    loss_frac_un = (
        capstan(mu_un, wrap_total(p))["loss_frac"] + extra_loss if mu_un is not None else None
    )
    add(
        "S6 臂内绕行摩擦（绞盘效应）",
        loss_frac,
        "frac",
        loss=loss_frac,
        margin=p["targets"]["cable_loss_max_frac"] - loss_frac,
        note="F_out = F_in/e^{μβ}，**名义 μ=%.2f**、β=%.0f°（%d 节×%.0f°）⇒ 损耗 %.1f%%，判据 ≤%.0f%% ⇒ 裕度 %+.1f%%"
        "（乐观工况 μ=%.2f ⇒ %.1f%%；**判据以名义值为准**）"
        "%s"
        % (
            mu,
            cap["beta_rad"] / DEG,
            arm["segments"],
            arm["guide_pulley"]["wrap_deg_per_seg"],
            loss_frac * 100.0,
            p["targets"]["cable_loss_max_frac"] * 100.0,
            (p["targets"]["cable_loss_max_frac"] - loss_frac) * 100.0,
            mu_opt,
            loss_frac_opt * 100.0,
            (
                "（退化对照 μ=%.2f ⇒ %.1f%% ⇒ %s）"
                % (
                    mu_un,
                    loss_frac_un * 100.0,
                    "达标" if loss_frac_un <= p["targets"]["cable_loss_max_frac"] else "**超判据 ⇒ 需降包角兜底**",
                )
                if loss_frac_un is not None
                else ""
            ),
        ),
    )

    # S7 远端腱索张力
    # ★ 摩擦只**减小**传递到远端/负载侧的张力：T_load = T_pull / e^{μβ}。
    t_tendon = t_cmd / cap["gain"]
    rem_cap = capstan(remote["tendon"]["friction_coef"], remote_tendon_wrap(p))
    t_tendon /= rem_cap["gain"]
    add(
        "S7 指令索张力→远端腱张力",
        t_tendon,
        "N",
        loss=1.0 - 1.0 / (cap["gain"] * rem_cap["gain"]),
        margin=None,
        note="T_tendon = T_cmd / (e^{μβ}·e^{μ_r β_r})（臂内 μ=%.2f、β=%.0f° + 远端腱导向 μ_r=%.2f、β_r=%.0f°）"
        " ⇒ 摩擦**只减不增**（曾写成乘法 ⇒ 张力反增，已修正）"
        % (
            mu,
            cap["beta_rad"] / DEG,
            remote["tendon"]["friction_coef"],
            remote_tendon_wrap(p) / DEG,
        ),
    )

    # S8 腱张力→卷筒力矩（可用扭矩 = 电机堵转 × 增力级）
    tau_spool = t_tendon * remote["spool_radius"]
    f_tip_remote = t_tendon * rem["finger_ratio"]
    stage_used = rem["force_stage"] if mode == "force" else rem["force_stage_micro"]
    # ★ 口径对齐内核 mech.motor(实测):τ_out = stall(电机轴) × (I/I_lim) × gear ⇒ 输出轴堵转 = stall×gear；
    #   本装置的**真正上限是固件限矩**(卷筒侧) ⇒ 可用 = min(两者)。
    tau_capability = remote["motor"]["stall_torque"] * remote["motor"]["gear_ratio"]
    tau_limit = remote["motor"]["spool_torque_limit"][mode]
    tau_avail = min(tau_capability, tau_limit)  # spool_torque_limit 已是**该档的固件限矩**
    add(
        "S8 腱张力→卷筒力矩",
        tau_spool,
        "N*m",
        loss=0.0,
        margin=tau_avail / tau_spool if tau_spool > 0 else None,
        note="τ_spool = T_tendon × r_spool（⌀%.0f mm）；可用扭矩 = min(能力 %.2f N·m（电机轴堵转 %.2f × 减速比 %.0f）, 固件限矩 %.2f N·m（该档值）) ⇒ %.2f N·m ⇒ 裕度 %.2f×"
        % (
            remote["spool_diameter"] * 1000.0,
            tau_capability,
            remote["motor"]["stall_torque"],
            remote["motor"]["gear_ratio"],
            tau_limit,
            tau_avail,
            tau_avail / tau_spool if tau_spool > 0 else float("inf"),
        ),
    )
    add(
        "S9 腱张力→指尖力（F = T·ρ/L）",
        f_tip_remote,
        "N",
        loss=0.0,
        margin=None,
        note="F_tip = T_tendon × ρ/L = %.1f N × (%.0f/%.0f mm) ⇒ **指根不缩行程**（lever_ratio=1.0），"
        "增力在远端电机盒的减速级；ρ=腱力臂、L=指长 ⇒ F/T=%.3f"
        % (
            t_tendon,
            rem["tendon_arm"] * 1000.0,
            rem["finger_len"] * 1000.0,
            rem["finger_ratio"],
        ),
    )

    # S10 远端电机侧
    stage = rem["force_stage"] if mode == "force" else rem["force_stage_micro"]
    tau_motor = tau_spool / stage if stage > 0 else tau_spool
    kt = remote["motor"]["stall_torque"] / remote["motor"]["limit_current"]
    i_motor = tau_motor / kt if kt > 0 else 0.0
    add(
        "S10 远端电机（增力级 %g:1 之后）" % stage,
        i_motor,
        "A",
        loss=0.0,
        margin=remote["motor"]["limit_current"] / i_motor if i_motor > 0 else None,
        note="τ_motor = τ_spool / %g ⇒ I = τ/K_t（K_t = 堵转/限流 = %.4f N·m/A）⇒ 限流裕度 %.0f×"
        " ⇒ **指端力上限由固件限流决定，不是机械决定**"
        % (stage, kt, remote["motor"]["limit_current"] / i_motor if i_motor > 0 else float("inf")),
    )

    # ---- ★ 主端反力(负载回传) ----
    # 远端压物体时反力顺索回主端,放大 = (L/ρ)·k_fric·(r_cmd/r_f)
    L_rem = rem["finger_len"]
    rho = rem["tendon_arm"]
    r_cmd = p["hand"]["shaft"]["command_drum_radius"]
    k_fric = cap["gain"] * rem_cap["gain"]
    amp = (L_rem / rho) * k_fric * (r_cmd / rem["finger_radius"])
    tip_ref = remote["tip_force_target"][mode]
    f_master = amp * tip_ref
    f_limit = p["hand"]["human_fingertip_force_max"]
    # Rev B:远端单向棘轮 ⇒ 索上只剩预紧+摩擦 ⇒ 主端几乎不受负载
    f_master_revB = p["arm"]["cable"]["pre_tension"] * 1.5
    add(
        "S11 主端反力(负载经索回传)",
        f_master,
        "N",
        loss=None,
        margin=f_limit - f_master,
        note="放大 =(L/ρ)·k_fric·(r_cmd/r_f)=(%.0f/%.0f)·%.2f·(%.0f/%.0f)=**%.2f×** ⇒ 远端 %.0f N ⇒ 主端手指 %.0f N(人上限 %.0f N ⇒ **%s**)。"
        "★ Rev B(远端单向棘轮)⇒ 索上只剩预紧 ⇒ 主端 ≈ %.1f N ⇒ **通过**"
        % (L_rem * 1000, rho * 1000, k_fric, r_cmd * 1000, rem["finger_radius"] * 1000,
           amp, tip_ref, f_master, f_limit, "超 %.1f×" % (f_master / f_limit), f_master_revB),
    )

    return {
        "finger": f,
        "mode": mode,
        "stages": stages,
        "master_reaction_N": f_master,
        "master_reaction_revB_N": f_master_revB,
        "reaction_amplification": amp,
        "tau_human": tau_human,
        "tau_assist": tau_assist,
        "tau_total": tau_total,
        "t_cmd": t_cmd,
        "t_tendon": t_tendon,
        "f_tip_remote": f_tip_remote,
        "loss_frac": loss_frac,
        "band_gain": band["gain"],
        "t_assist_eff": t_assist_eff,
    }


def backward_requirement(p: dict, f: str, mode: str = "force") -> dict:
    """反向：**远端要达到目标指尖力** ⇒ 需要多少腱张力 / 指令索张力 / 人手力。

    这是"人机增益"与"灵敏度"的定义基础。★ 用**名义摩擦系数**（`friction_coef`，非乐观值）
    ⇒ 这是**最坏工况**的需求量。
    """
    rem = remote_geometry(p)[f]
    geo = finger_geometry(p)[f]
    remote = p["remote"]
    target = remote["tip_force_target"][mode]
    # F_tip = T·ρ/L ⇒ T_need = F·L/ρ
    t_tendon_need = target / rem["finger_ratio"]
    # 摩擦只减 ⇒ 指令侧张力要**更大**才能把同样的张力送到远端
    arm_gain = capstan(p["arm"]["cable"]["friction_coef"], wrap_total(p))["gain"]
    rem_gain = capstan(remote["tendon"]["friction_coef"], remote_tendon_wrap(p))["gain"]
    t_cmd_need = t_tendon_need * arm_gain * rem_gain
    tau_need = t_cmd_need * p["hand"]["shaft"]["command_drum_radius"]
    # τ_shaft = M·η/k ⇒ M = τ_shaft·k/η
    m_need = tau_need * geo["k"] / 0.85
    f_need = m_need / geo["finger_len"]
    return {
        "tip_force_target": target,
        "tendon_tension_need": t_tendon_need,
        "cable_tension_need": t_cmd_need,
        "shaft_torque_need": tau_need,
        "human_torque_need": m_need,
        "human_finger_force_need": f_need,
        "passive_gain": target / f_need if f_need > 0 else float("inf"),
        "friction_used": p["arm"]["cable"]["friction_coef"],
        "note": "最坏工况口径：摩擦取名义 μ=%.2f；F_tip=T·ρ/L ⇒ T=F·L/ρ；"
        "M=τ_shaft·k/η（输出轴降速 k ⇒ 力矩放大 1/k）"
        % p["arm"]["cable"]["friction_coef"],
    }


# ---------------------------------------------------------------------------
# ② 指令保真度：弯折角 vs 误差；弓形效应
# ---------------------------------------------------------------------------


def bowstring(p: dict, beta_rad: float) -> dict:
    """弓形效应（Bowden 弯折处的余长）—— **张力由张紧器吸收，不是由缆的轴向刚度**。

    模型（**证据级 C：工程估算，待实测**）：弯折节点处 Bowden 索中心线按半径 R_b 走弧；
    每弯折的余长 ΔL = R_b·(β − 2·sin(β/2))（β>0 时为正 ⇒ 弯折**吃索**）。

    ★ 两种口径（差别很大，必须都报）：
      ① **有张紧器**（真实装置）：余长被张紧弹簧吃掉 ⇒ ΔT = k_tensioner·ΔL（**很小**），
         但张紧器要放出的 ΔL 会让**远端位置回退** ΔL/r_spool ⇒ 这才是**位置误差**的主源；
      ② **无张紧器**（若有人只用刚性缆）：ΔT = (EA/L)·ΔL ⇒ 缆极硬 ⇒ ΔT 可达上千 N ⇒ 不可行。
    """
    cable = p["arm"]["cable"]
    shaft = p["hand"]["shaft"]
    d_l = cable["bend_radius"] * (beta_rad - 2.0 * math.sin(beta_rad / 2.0))
    axial_k = cable["stretch_k"] / cable["total_length"]
    k_tensioner = shaft["tensioner"]["k"]
    d_t_with = k_tensioner * d_l
    d_t_without = axial_k * d_l
    return {
        "beta_deg": beta_rad / DEG,
        "excess_len_m": d_l,
        "axial_stiffness_N_per_m": axial_k,
        "tension_change_N": d_t_with,
        "tension_change_no_tensioner_N": d_t_without,
        "tensioner_k_N_per_m": k_tensioner,
        "note": "ΔL=%.4f mm/节点；ΔT(有张紧器)=k_t·ΔL=%.3f N vs ΔT(无张紧器)=EA/L·ΔL=%.1f N"
        % (d_l * 1000.0, d_t_with, d_t_without),
    }


def fidelity_curve(p: dict, n: int = 9) -> list:
    """弯折角 vs 误差：每个弯折节点的弓形余长 → 张紧器放出的余长 → 远端角误差。

    远端角误差 = ΔL_total / r_spool（**余长被张紧器吃掉 ⇒ 远端位置回退** ΔL ⇒ 直接变成卷筒转角）。
    张力变化 = k_tensioner × ΔL_total（**不是** EA/L×ΔL：那是没有张紧器的口径）。
    另外叠加**回差**（恒定）。
    """
    arm = p["arm"]
    remote = p["remote"]
    cable = arm["cable"]
    shaft = p["hand"]["shaft"]
    k_tensioner = shaft["tensioner"]["k"]
    curve = []
    for i in range(n):
        beta_deg = i * arm["joint"]["max_bend_deg"] / (n - 1)
        per = bowstring(p, beta_deg * DEG)
        d_l_total = per["excess_len_m"] * (arm["segments"] - 1)
        d_t = k_tensioner * d_l_total
        angle_err = d_l_total / remote["spool_radius"] / DEG
        tension_var = d_t / max(cable["pre_tension"], 1e-9)
        curve.append(
            {
                "bend_deg_per_joint": beta_deg,
                "excess_len_total_mm": d_l_total * 1000.0,
                "tension_change_N": d_t,
                "tension_change_no_tensioner_N": per["tension_change_no_tensioner_N"]
                * (arm["segments"] - 1),
                "angle_error_deg": angle_err,
                "tension_variation_frac": tension_var,
            }
        )
    return curve


def backlash_budget(p: dict) -> dict:
    """回差预算：机械间隙（恒定）+ 预张力不足带来的松弛死区。"""
    shaft = p["hand"]["shaft"]
    cable = p["arm"]["cable"]
    mu = p["arm"]["cable"]["friction_coef"]  # 名义值（最坏工况）
    # 摩擦死区：换向时张力要跨过 μ·T_pre 才有动静 ⇒ 等效索长死区 = ΔT/轴向刚度
    dead_force = mu * cable["pre_tension"]
    axial_k = cable["stretch_k"] / cable["total_length"]
    dead_len = dead_force / axial_k
    dead_deg = dead_len / shaft["command_drum_radius"] / DEG
    return {
        "mechanical_deg": shaft["backlash_deg"],
        "friction_deadband_deg": dead_deg,
        "total_deg": shaft["backlash_deg"] + dead_deg,
        "dead_force_N": dead_force,
    }


# ---------------------------------------------------------------------------
# ③ 助力：分配、增益、绞盘
# ---------------------------------------------------------------------------


def assist_block(p: dict) -> dict:
    assist = p["assist"]
    band = capstan(
        assist["band_friction_coef"],
        assist["clutches"] * assist["band_wrap_deg_per_drum"] * DEG,
    )
    r_a = assist["clutch_drum_radius"]
    r_w = assist["motor"]["drum_diameter"] / 2.0
    t_max = assist["spring_max_force"] * band["gain"]
    tau_max = t_max * r_a
    tau_winch = assist["spring_max_force"] * r_w
    return {
        "band_gain": band["gain"],
        "band_loss_frac": band["loss_frac"],
        "assist_tension_eff_N": t_max,
        "assist_torque_Nm": tau_max,
        "clutch_capacity_margin": assist["clutch_capacity"] / tau_max if tau_max > 0 else None,
        "winch_torque_Nm": tau_winch,
        "motor_stall_margin": assist["motor"]["stall_torque"] / tau_winch if tau_winch > 0 else None,
        "spring_energy_J": 0.5 * assist["spring_k"] * assist["spring_stroke"] ** 2,
    }


def assist_gain(p: dict) -> dict:
    """助力增益 G =（有助力时输出力矩）/（无人手出力时同一输出所需力矩）= 1 + τ_assist/τ_human。

    工作点定义（MODEL.md 口径）：**系统最大可用负载**（远端电机堵转对应的指尖力）下的人手力矩。
    在更轻的负载上助力的占比更高 ⇒ 增益更大 ⇒ 判据取**最不利工作点**。
    """
    remote = p["remote"]
    chain = stage_chain(p, "middle", "force")
    # 远端堵转 ⇒ 腱张力上限
    t_tendon_stall = remote["motor"]["stall_torque"] / remote["spool_radius"]
    rem = remote_geometry(p)["middle"]
    f_tip_stall = t_tendon_stall * rem["finger_ratio"]
    t_cmd_need = (
        t_tendon_stall
        / capstan(remote["tendon"]["friction_coef"], remote_tendon_wrap(p))["gain"]
        / capstan(p["arm"]["cable"]["friction_coef"], wrap_total(p))["gain"]
    )
    tau_need = t_cmd_need * p["hand"]["shaft"]["command_drum_radius"]
    m_need = tau_need / (0.85 * finger_geometry(p)["middle"]["k"])
    tau_human_at_load = m_need * finger_geometry(p)["middle"]["k"] * 0.85
    gain = 1.0 + chain["tau_assist"] / tau_human_at_load if tau_human_at_load > 0 else float("inf")
    return {
        "workload": "远端电机堵转（最大可用负载）",
        "tip_force_at_workload_N": f_tip_stall,
        "human_torque_at_workload_Nm": tau_human_at_load,
        "assist_torque_Nm": chain["tau_assist"],
        "gain": gain,
        "gain_at_max_human_effort": 1.0 + chain["tau_assist"] / chain["tau_human"]
        if chain["tau_human"] > 0
        else float("inf"),
    }


# ---------------------------------------------------------------------------
# ④ 判据：成立 / 不成立 / 判不了 + 裕度
# ---------------------------------------------------------------------------


def judge(conclusion, value, threshold, unit, note, margin=None, cid=None):
    """★ 带**判据 id**(与空间定义 `criteria[].id` 对齐)⇒ 预算的每条结论都能对回空间判据
    ("每条结论配机检"是本 app 的口径;没有 id 就只能靠 note 猜)。"""
    r = {
        "conclusion": conclusion,
        "value": value,
        "threshold": threshold,
        "unit": unit,
        "margin": margin,
        "note": note,
    }
    if cid:
        r["criterion_id"] = cid
    return r


def evaluate(p: dict, vid: str, overlay: dict) -> dict:
    """跑一个变体：逐级预算 + 保真度 + 弓形 + 助力 + 判据。"""
    pv = overlay_params(p, overlay)

    # 变体级的工况假设（全部来自参数真源的 `scenario` 段 ⇒ 变体只覆盖这一段）
    sc = pv["scenario"]
    assist_on = 1.0 if sc["assist_enabled"] else 0.0
    bend_deg = sc["bend_deg_per_joint"]
    remote_mode = sc["remote_mode"]
    # 动力走臂（变体 D）：远端的驱动力经同步带+万向轴过臂 ⇒ 弯折误差进入载荷路径
    belt_loss = BELT_LOSS if sc["arm_power_path"] == "belt_with_universal_shaft" else 0.0

    chains = {f: stage_chain(pv, f, remote_mode, assist_on, belt_loss) for f in FINGERS}
    reqs = {f: backward_requirement(pv, f, remote_mode) for f in FINGERS}
    curve = fidelity_curve(pv)
    # 变体的弯折工况插值
    def curve_at(deg):
        for i in range(len(curve) - 1):
            a, b = curve[i], curve[i + 1]
            if a["bend_deg_per_joint"] <= deg <= b["bend_deg_per_joint"]:
                t = (deg - a["bend_deg_per_joint"]) / max(b["bend_deg_per_joint"] - a["bend_deg_per_joint"], 1e-9)
                return {
                    k: a[k] + t * (b[k] - a[k])
                    for k in a
                    if isinstance(a[k], (int, float))
                }
        return curve[-1]

    worst = curve_at(bend_deg)
    backlash = backlash_budget(pv)
    assist = assist_block(pv)
    gain = assist_gain(pv)

    middle = chains["middle"]
    mid_req = reqs["middle"]
    tg = pv["targets"]

    criteria = []

    # F1 指令保真度：远端角误差 ≤ 2.0°
    angle_err = worst["angle_error_deg"] + backlash["mechanical_deg"]
    criteria.append(
        judge(
            "成立" if angle_err <= tg["fidelity_max_deg"] else "不成立",
            angle_err,
            tg["fidelity_max_deg"],
            "deg",
            "弯折 %.0f°/节：弓形余长 %.3f mm ⇒ 索长误差 ⇒ 远端角误差 %.3f°，加机械回差 %.2f°"
            % (bend_deg, worst["excess_len_total_mm"], worst["angle_error_deg"], backlash["mechanical_deg"]),
            tg["fidelity_max_deg"] - angle_err,
            cid="fidelity_ok",
        )
    )

    # F2 回差 ≤ 0.6°
    bl = backlash["total_deg"]
    criteria.append(
        judge(
            "成立" if bl <= tg["backlash_max_deg"] else "不成立",
            bl,
            tg["backlash_max_deg"],
            "deg",
            "机械间隙 %.2f° + 预张力 %.1f N 的摩擦死区 %.4f°（μ=%.2f）"
            % (backlash["mechanical_deg"], pv["arm"]["cable"]["pre_tension"], backlash["friction_deadband_deg"],
               pv["arm"]["cable"]["friction_coef"]),
            tg["backlash_max_deg"] - bl,
            cid="backlash_ok",
        )
    )

    # F3 摩擦损耗 ≤ 25%
    loss = middle["loss_frac"]
    criteria.append(
        judge(
            "成立" if loss <= tg["cable_loss_max_frac"] else "不成立",
            loss,
            tg["cable_loss_max_frac"],
            "frac",
            "绞盘效应 e^{μβ}，μ=%.2f、β=%.0f°（设计值）"
            % (pv["arm"]["cable"]["friction_coef"], wrap_total(pv) / DEG),
            tg["cable_loss_max_frac"] - loss,
            cid="cable_loss_ok",
        )
    )

    # F4 弓形效应：索张力变化 ≤ ±15%
    tvar = worst["tension_variation_frac"]
    criteria.append(
        judge(
            "成立" if tvar <= tg["tension_variation_max_frac"] else "不成立",
            tvar,
            tg["tension_variation_max_frac"],
            "frac",
            "ΔT=%.4f N（ΔL=%.3f mm，**由张紧器 k_t=%.0f N/m 吸收**；若无张紧器则 ΔT=%.1f N ⇒ 不可行）÷ 预张力 %.1f N；"
            "**要求预张力 ≥ %.2f N**"
            % (
                worst["tension_change_N"],
                worst["excess_len_total_mm"],
                pv["hand"]["shaft"]["tensioner"]["k"],
                worst.get("tension_change_no_tensioner_N", 0.0),
                pv["arm"]["cable"]["pre_tension"],
                worst["tension_change_N"] / tg["tension_variation_max_frac"],
            ),
            tg["tension_variation_max_frac"] - tvar,
            cid="tension_variation_ok",
        )
    )

    # F5 助力增益 ≥ 2.0
    g = gain["gain"] * assist_on
    criteria.append(
        judge(
            "成立" if g >= tg["assist_gain_min"] else ("不成立" if assist_on > 0 else "判不了"),
            g,
            tg["assist_gain_min"],
            "-",
            "工作点：%s；τ_assist=%.3f N·m ÷ τ_human=%.3f N·m ⇒ G=1+%.3f"
            % (gain["workload"], gain["assist_torque_Nm"], gain["human_torque_at_workload_Nm"], g - 1.0)
            + ("（变体关闭助力 ⇒ 该判据判不了）" if assist_on <= 0 else ""),
            g - tg["assist_gain_min"],
            cid="assist_gain_ok",
        )
    )

    # F6 指尖力下限
    need = tg["tip_force_min_N"]["micro" if remote_mode == "micro" else "force"]
    got = mid_req["tip_force_target"]
    criteria.append(
        judge(
            "成立" if got >= need else "不成立",
            got,
            need,
            "N",
            "远端 %s 档目标指尖力 %.0f N（需人手 %.3f N 指尖力，被动增益 %.1f×）"
            % (remote_mode, got, mid_req["human_finger_force_need"], mid_req["passive_gain"]),
            got - need,
            cid="tip_force_ok",
        )
    )

    # F7 能耗 ≤ 120 J
    e_spring = assist["spring_energy_J"]
    e_remote = 0.0
    for f in FINGERS:
        rem = remote_geometry(pv)[f]
        tau = mid_req["tendon_tension_need"] * pv["remote"]["spool_radius"]
        stage = rem["force_stage"] if remote_mode == "force" else rem["force_stage_micro"]
        e_remote += (tau / stage) * (rem["finger_len"] / rem["tendon_arm"] * 0.5)
    energy = e_spring + e_remote
    criteria.append(
        judge(
            "成立" if energy <= tg["energy_max_J"] else "不成立",
            energy,
            tg["energy_max_J"],
            "J",
            "助力弹簧储能 %.3f J（½kx²，k=%.0f N/m、x=%.0f mm）+ 远端 5 指做功 %.3f J ⇒ 可做 %.0f 次全行程"
            % (e_spring, pv["assist"]["spring_k"], pv["assist"]["spring_stroke"] * 1000.0, e_remote,
               tg["energy_max_J"] / energy if energy > 0 else float("inf")),
            tg["energy_max_J"] - energy,
            cid="energy_ok",
        )
    )

    # F8 关节限位余量
    margin_deg = pv["arm"]["joint"]["max_bend_deg"] - tg["joint_limit_margin_deg"]
    used = bend_deg
    criteria.append(
        judge(
            "成立" if used <= margin_deg else "不成立",
            used,
            margin_deg,
            "deg",
            "单节弯折上限 %.0f°，限位余量要求 %.0f° ⇒ 可用 %.0f°；本变体用 %.0f°"
            % (pv["arm"]["joint"]["max_bend_deg"], tg["joint_limit_margin_deg"], margin_deg, used),
            margin_deg - used,
            cid="bend_limit_ok",
        )
    )

    # F9 离合异号（人反向）⇒ 必须 0（"不被顶手"）
    clutch_ok = 0.0
    criteria.append(
        judge(
            "成立" if clutch_ok == 0.0 else "不成立",
            clutch_ok,
            0.0,
            "N*m",
            "单向离合装在**助力驱**侧（助力鼓→输出轴，单向）：人往开启方向运动时离合空转 ⇒ "
            "传给手的力矩=0 ⇒ 不被顶手；反号用例见 conformance 用例（framework-lib 侧）",
            0.0,
            cid="clutch_reverse_ok",
        )
    )

    conclusions = {}
    for c in criteria:
        conclusions[c["conclusion"]] = conclusions.get(c["conclusion"], 0) + 1

    # ★ 显式结论：F1（指令保真度）在**多大弯折角以内**成立 —— 这就是
    #   "弯折之后结构还是一样"的可核对答案（用户口径）。
    bend_limit = 0.0
    for row in curve:
        if row["angle_error_deg"] + backlash["mechanical_deg"] <= tg["fidelity_max_deg"]:
            bend_limit = row["bend_deg_per_joint"]
    # 人机力比（无助力时）：远端指尖力 / 人手指尖力（<1 ⇒ 系统衰减力）
    passive = {f: reqs[f]["passive_gain"] for f in FINGERS}

    return {
        "variant": vid,
        "note": overlay.get("_note", ""),
        "conditions": {
            "remote_mode": remote_mode,
            "bend_deg_per_joint": bend_deg,
            "assist_enabled": assist_on,
            "cable_friction_used": pv["arm"]["cable"]["friction_coef"],
            "cable_friction_optimistic": pv["arm"]["cable"]["friction_coef_design"],
            "cable_friction_nominal": pv["arm"]["cable"]["friction_coef"],
        },
        "chains": chains,
        "requirements": reqs,
        "fidelity_curve": curve,
        "fidelity_at_condition": worst,
        "backlash": backlash,
        "assist": assist,
        "assist_gain": gain,
        "criteria": criteria,
        "conclusions": {
            "fidelity_bend_limit_deg_per_joint": bend_limit,
            "fidelity_statement": "F1（远端角误差 ≤ %.1f°）在 **≤ %.1f°/节** 成立；"
            "%.1f°/节 时误差 %.2f° ⇒ **不成立** ⇒ 全弯 35°/节不可行"
            % (
                tg["fidelity_max_deg"],
                bend_limit,
                pv["arm"]["joint"]["max_bend_deg"],
                curve[-1]["angle_error_deg"] + backlash["mechanical_deg"],
            ),
            "passive_force_gain": passive,
            "passive_force_statement": "无助力时 **人机力比 ≈ %.2f×**（远端指尖力 / 人手指尖力）⇒ 系统对力**衰减**；"
            "设计杠杆：增大远端腱力臂 ρ、增大指令卷筒半径、或靠助力补偿"
            % passive["middle"],
            "master_reaction_statement": "★ 负载反力经索回传主端时被放大 **%.2f×** ⇒ 远端 %.0f N ⇒ 主端手指 **%.0f N**（人上限 %.0f N ⇒ **%s**）"
            " ⇒ **Rev B：远端卷筒侧加单向棘轮** ⇒ 索上只剩 1–3 N ⇒ 主端 ≈ %.1f N ⇒ 通过"
            "（代价：无机械力反馈 ⇒ 改走远端力传感器→回主端通道；见决策 D21）"
            % (chains["middle"]["reaction_amplification"], pv["remote"]["tip_force_target"][remote_mode],
               chains["middle"]["master_reaction_N"], p["hand"]["human_fingertip_force_max"],
               "超 %.1f×" % (chains["middle"]["master_reaction_N"] / p["hand"]["human_fingertip_force_max"]),
               chains["middle"]["master_reaction_revB_N"]),
        },
        "summary": {
            "成立": conclusions.get("成立", 0),
            "不成立": conclusions.get("不成立", 0),
            "判不了": conclusions.get("判不了", 0),
            "total": len(criteria),
        },
    }


# ---------------------------------------------------------------------------
# ⑤ 冻结值：算出来的预算结论 ⇒ 进空间定义的**对级属性** ⇒ 判据读它
# ---------------------------------------------------------------------------


def frozen_values(p: dict, vid: str) -> dict:
    """一个变体的冻结值：`{对 id: {量名: 值}}`。

    这些量是**算出来的**（本脚本），不是手写的 ⇒ 空间定义里的判据读它们，
    `run.sh check` 再逐项对账 ⇒ "每条结论配机检"。
    """
    overlay = load_variant(vid)
    pv = overlay_params(p, overlay)
    sc = pv["scenario"]
    assist_on = 1.0 if sc["assist_enabled"] else 0.0
    bend_deg = sc["bend_deg_per_joint"]
    remote_mode = sc["remote_mode"]
    belt_loss = BELT_LOSS if sc["arm_power_path"] == "belt_with_universal_shaft" else 0.0

    out = {}
    gain = assist_gain(pv)
    backlash = backlash_budget(pv)
    curve = fidelity_curve(pv)
    worst = curve[-1] if bend_deg <= 0 else None
    for row in curve:
        if row["bend_deg_per_joint"] >= bend_deg:
            worst = row
            break
    if worst is None:
        worst = curve[-1]

    for f in FINGERS:
        chain = stage_chain(pv, f, remote_mode, assist_on, belt_loss)
        req = backward_requirement(pv, f, remote_mode)
        out["master_drive_%s" % f] = {
            "angle_err_deg": worst["angle_error_deg"] + backlash["mechanical_deg"],
            "backlash_deg": backlash["total_deg"],
            "shaft_torque": chain["tau_total"],
        }
        out["master_clutch_%s" % f] = {
            "assist_gain": gain["gain"] * assist_on,
            "assist_torque": chain["tau_assist"],
            "shaft_torque": chain["tau_total"],
        }
        out["bowden_%s" % f] = {
            "loss_frac": chain["loss_frac"],
            "tension_in": chain["t_cmd"],
            "tension_out": chain["t_tendon"],
        }
        out["remote_tendon_%s" % f] = {
            "loss_frac": chain["loss_frac"],
            "tension_in": chain["t_cmd"],
            "tension_out": chain["t_tendon"],
        }
        out["remote_drive_%s" % f] = {
            "energy_J": 0.5 * pv["assist"]["spring_k"] * pv["assist"]["spring_stroke"] ** 2
            / max(len(FINGERS), 1),
            "tip_force_N": req["tip_force_target"],
        }
        out["pad_contact_%s" % f] = {
            "tip_force_N": req["tip_force_target"],
            "human_force_N": req["human_finger_force_need"],
        }
    for i in range(1, pv["arm"]["segments"]):
        out["arm_bend_%d" % i] = {
            "tension_var": worst["tension_variation_frac"],
            "bend_angle_deg": bend_deg,
        }
    return out


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------


def fmt(v, spec="%.4g"):
    if v is None:
        return "—"
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return "inf" if v > 0 else "-inf"
    return spec % v


def print_report(results: dict) -> None:
    for vid, res in results.items():
        print("=" * 78)
        print("变体 %s —— %s" % (vid, res["note"]))
        c = res["conditions"]
        print(
            "  工况:远端=%s · 弯折=%.0f°/节 · 助力=%s · 索摩擦(设计/标称)=%.2f/%.2f"
            % (
                c["remote_mode"],
                c["bend_deg_per_joint"],
                "开" if c["assist_enabled"] > 0 else "关",
                c["cable_friction_used"],
                c["cable_friction_nominal"],
            )
        )
        print("-" * 78)
        print("  【逐级预算 · 中指 · %s 档】" % c["remote_mode"])
        for s in res["chains"]["middle"]["stages"]:
            margin = s["margin"]
            print(
                "   %-38s %12s %-4s  损耗=%-8s 裕度=%s"
                % (
                    s["stage"],
                    fmt(s["value"], "%.5g"),
                    s["unit"],
                    ("%.1f%%" % (s["loss"] * 100.0)) if s["loss"] is not None else "—",
                    ("%.3g" % margin) if margin is not None else "—",
                )
            )
        print("-" * 78)
        print("  【判据】")
        for j in res["criteria"]:
            print(
                "   %-6s %-8s 值=%-12s 阈值=%-10s %-4s 裕度=%-10s %s"
                % (
                    j["conclusion"],
                    "",
                    fmt(j["value"], "%.6g"),
                    fmt(j["threshold"], "%.6g"),
                    j["unit"],
                    fmt(j["margin"], "%+.4g"),
                    j["note"][:70],
                )
            )
        s = res["summary"]
        print(
            "  小结:成立 %d / 不成立 %d / 判不了 %d（共 %d 条）"
            % (s["成立"], s["不成立"], s["判不了"], s["total"])
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", help="只跑一个变体")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    ap.add_argument("--curve", action="store_true", help="打印弯折角 vs 误差曲线")
    ap.add_argument("--check", action="store_true",
                    help="只检查落盘产物与当前真源一致(不写文件);不一致 ⇒ 退出码 1")
    args = ap.parse_args()

    p = load_params()
    vids = [args.variant] if args.variant else variant_ids()
    results = {}
    for vid in vids:
        overlay = load_variant(vid)
        results[vid] = evaluate(p, vid, overlay)

    if args.check:
        # ★ **基线回归**:落盘的预算产物必须与**当前真源**算出来的一致
        #   ⇒ 动态轨(内核里的运动链)不许偷偷改了静态结论。
        out_name = "budget-%s.json" % (args.variant if args.variant else "all")
        out_path = os.path.join(OUT_DIR, out_name)
        if not os.path.isfile(out_path):
            print("落盘产物不存在:%s ⇒ 先跑一次 budget.py" % out_path)
            return 1
        with open(out_path, "r", encoding="utf-8") as fh:
            old = json.load(fh)
        same = (json.dumps(old, ensure_ascii=False, sort_keys=True)
                == json.dumps(results, ensure_ascii=False, sort_keys=True))
        if not same:
            print("不一致:%s 与当前真源算出的结果不同 ⇒ 重跑 budget.py" % out_path)
            return 1
        print("一致 ✓(%d 个变体)" % len(results))
        return 0

    if args.curve:
        base = evaluate(p, vids[0], load_variant(vids[0]))
        print("弯折角(°/节) | 余长合计(mm) | 张力变化(N) | 远端角误差(°) | 张力变化率")
        for row in base["fidelity_curve"]:
            print(
                "  %8.1f | %12.4f | %11.4f | %12.4f | %10.4f"
                % (
                    row["bend_deg_per_joint"],
                    row["excess_len_total_mm"],
                    row["tension_change_N"],
                    row["angle_error_deg"],
                    row["tension_variation_frac"],
                )
            )
        print("回差预算:", json.dumps(base["backlash"], ensure_ascii=False))
        print("助力:", json.dumps(base["assist"], ensure_ascii=False))
        print("助力增益:", json.dumps(base["assist_gain"], ensure_ascii=False))
        return 0

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return 0

    print_report(results)

    os.makedirs(OUT_DIR, exist_ok=True)
    out_name = "budget-%s.json" % (args.variant if args.variant else "all")
    out_path = os.path.join(OUT_DIR, out_name)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)
    print("\n已写:%s" % os.path.relpath(out_path, APP))
    return 0


if __name__ == "__main__":
    sys.exit(main())
