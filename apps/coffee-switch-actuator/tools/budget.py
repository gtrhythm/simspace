#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""咖啡机开关执行器 —— 方案预算与判据计算器(外部算式)。

> **一句话**:把 `space/cs-actuator.json` 里的**装配与选型**算成一张表:
> 每个方案的**出力上限 / 行程 / 动作时间 / 峰值力 / 残余力 / 功耗**,
> 再用十条**判据**判「成立 / 不成立」⇒ **方案之间的比较是算出来的,不是嘴上说的**。
>
> ## 机构原理(v2 · 按需求方给的新几何重写)
> **弹性压指沿开关的波形面滑动,过峰翻档**;滑块(横杆)在**导轨**上前后走。
> ```
>   波形面:  ╱╲        ╱╲        ← 两个"峰"= 两个翻档点
>           ╱  ╲______╱  ╲
>          开位峰      关位峰      ← 峰之间是"谷"= 中位(复位位)
>   压指:      ●  (弹性柱塞 + 硅胶垫,随波形面上下浮动)
> ```
> · 滑块行程 = 两个峰间距(15–20 mm)+ 压入 + 越程 + 余量 ⇒ **约 22–25 mm**;
> · 翻档靠**横向力**(脱扣阻力 3–8 N)⇒ **力窗口 7–12 N**;
> · **三个动作统一成"走到位再回谷底"**:开 = 越过开位峰后回谷;关 = 越过关位峰后回谷;
>   复位 = 直接回谷 ⇒ 回谷时压指在谷底(或被抬起)⇒ **对开关零受力**。
>
> ## 模型(逐条可复核;每条对应 MODEL.md §3)
> ① 电机:直流型 `τ(ω) = K_t·(I_limit − I_free·ω/ω_free)`(**摩擦地板**:限流电流低于
>    空载电流 ⇒ 电机转不动);步进/舵机恒扭矩但受**软件限流**约束。
> ② 传动:旋转 → 直线,`x(θ)` 与**力臂** `m(θ)`:
>    同步带 `x = 2πr·θ/2π, m = r` · 齿条 `x = r·θ, m = r` · 丝杠 `x = L·θ/2π, m = L/2π`
#    曲柄 `x = r·sinθ, m = r·cosθ` · 弹性指拨 `x = r_t·θ, m = r_t`
# ③ **出力上限** `F_cap = η_gear·η_mech·τ_max / m_min`,再被**机械限动簧**封顶 ⇒
#    这是「**最多能对机器施加多大力**」,与固件无关。
# ④ 接触:波形面的阻力 `F(x) = F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`,
#    `d` = 到最近一个"峰"的距离 ⇒ 越靠近峰越费劲。
# ⑤ 翻档:滑块**越过峰** ⇒ 开关翻到另一态(峰 = 越过死点的位置)。
# ⑥ 保护三道闸:**限流(力上限)** · **行程终点** · **堵转/超时**。
# ⑦ 复位:滑块回到**谷底**;若压指在此被**抬起**(`park_clearance > 0`)⇒ 残余力 = 0。
#
# 用法:
#     python3 tools/budget.py                       # 跑全部变体
#     python3 tools/budget.py --variant G-belt-n20-slide
#     python3 tools/budget.py --jam                 # 堵转演练(把开关当卡死)
#     python3 tools/budget.py --json                # 输出 JSON
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SPACE_PATH = os.path.join(APP, "space", "cs-actuator.json")
VAR_DIR = os.path.join(APP, "variants")
OUT_DIR = os.path.join(APP, "run", "out")

TWO_PI = 2.0 * math.pi


# ---------------------------------------------------------------------------
# 读定义 + 装载期覆盖
# ---------------------------------------------------------------------------


def load_space() -> dict:
    with open(SPACE_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def member_attrs(space: dict) -> dict:
    return {m["id"]: dict(m.get("attrs", {})) for m in space["members"]}


def apply_overlay(attrs: dict, overlay: dict) -> dict:
    """装载期参数覆盖:`"<量名>@member:<作用对象标识>"` → 属性值。"""
    out = {mid: dict(a) for mid, a in attrs.items()}
    for key, value in overlay.items():
        if key.startswith("_"):
            continue
        if "@" not in key:
            raise ValueError("覆盖键必须写成 name@member:id:%s" % key)
        name, rest = key.split("@", 1)
        mode, target = rest.split(":", 1)
        if mode != "member":
            raise ValueError("本轮只支持 member 级覆盖:%s" % key)
        if target not in out:
            raise ValueError("覆盖目标不存在:%s" % target)
        entry = out[target].get(name)
        if entry is None:
            entry = {"dim": None, "value": 0.0}
            out[target][name] = entry
        entry["value"] = value
    return out


def val(attrs: dict, member: str, name: str, default=None):
    entry = attrs.get(member, {}).get(name)
    if entry is None:
        if default is None:
            raise KeyError("缺少属性 %s@%s" % (name, member))
        return default
    return entry["value"]


def flat(attrs: dict, member: str) -> dict:
    return {k: v["value"] for k, v in attrs.get(member, {}).items()}


# ---------------------------------------------------------------------------
# 传动的运动学与力臂
# ---------------------------------------------------------------------------


def mechanism(mech: str, theta: float, p: dict) -> tuple:
    """返回 (位移 x [m], 力臂 m [m]);力臂 = 出力 F = τ/m。"""
    if mech == "crank":
        r = p["crank_r"]
        return r * math.sin(theta), r * math.cos(theta)
    if mech == "screw":
        lead = p["lead"]
        return lead * theta / TWO_PI, lead / TWO_PI
    if mech == "sector":
        rp = p["pitch_r"]
        return rp * theta, rp
    if mech == "rack":
        rp = p["pitch_r"]
        return rp * theta, rp
    if mech == "belt":
        rp = p["pulley_r"]
        return rp * theta, rp
    if mech == "tongue":
        rt = p["tongue_r"]
        return rt * theta, rt
    raise ValueError("未知传动:%s" % mech)


def x_to_theta(mech: str, x: float, p: dict) -> float:
    """位移 → 电机角(用于算工作点的力臂)。"""
    if mech == "crank":
        r = p["crank_r"]
        return math.asin(max(-1.0, min(1.0, x / r)))
    if mech == "screw":
        return x * TWO_PI / p["lead"]
    if mech in ("sector", "rack"):
        return x / p["pitch_r"]
    if mech == "belt":
        return x / p["pulley_r"]
    if mech == "tongue":
        return x / p["tongue_r"]
    raise ValueError("未知传动:%s" % mech)


def mech_speed(mech: str, rpm_out: float, p: dict) -> float:
    """传动空载线速度 [m/s]。"""
    theta_rate = rpm_out * TWO_PI / 60.0
    if mech == "crank":
        r = p["crank_r"]
        return r * theta_rate * math.cos(math.radians(55.0))
    if mech == "screw":
        return p["lead"] * theta_rate / TWO_PI
    if mech in ("sector", "rack"):
        return p["pitch_r"] * theta_rate
    if mech == "belt":
        return p["pulley_r"] * theta_rate
    if mech == "tongue":
        return p["tongue_r"] * theta_rate
    raise ValueError("未知传动:%s" % mech)


# ---------------------------------------------------------------------------
# 需求侧:行程与力
# ---------------------------------------------------------------------------


def waveform_resist(mach: dict, x: float) -> float:
    """波形面的阻力曲线:谷底 `slope_force` → 峰的脱扣阻力 `detent_force`。

    ★ 峰在 ±span/2,峰宽 `peak_width`(力在峰的半宽内爬升到门槛)。
    ★ 这是"电流曲线"的来源:直流机里 电流 ∝ 力 ⇒ 标定时扫行程画出的就是这条曲线。
    """
    span = mach["span"]
    detent = mach["detent_force"]
    peak_w = max(mach["peak_width"], 1e-9)
    slope = mach["slope_force"]
    d = min(abs(x - span / 2.0), abs(x + span / 2.0))
    return slope + (detent - slope) * max(0.0, 1.0 - d / peak_w)


def plan(a: dict) -> dict:
    """需求侧:需要多少行程、在哪里出力。"""
    p = flat(a, "drive")
    mach = flat(a, "machine")
    span = mach["span"]                 # 两个翻档峰之间的间距(标称)
    span_max = mach.get("span_max", span)   # ★ 行程预算按**最坏**跨度(可调设计 ⇒ 必须吃下上限)
    peak_w = mach["peak_width"]         # 峰的宽度(越峰需要的横向力在这里爬升)
    over = mach["overrun"]              # 越峰余量(要真的翻过去)
    misfit = abs(mach.get("misfit_dx", 0.0))
    # 一侧:从谷底到"越过远端的峰"(峰的半宽 + 越峰余量 + 安装误差)
    side = span_max / 2.0 + peak_w / 2.0 + over + misfit
    return {
        "side": side,
        "stroke_needed": 2.0 * side,
        "arm_min": arm_over_travel(p, side),
        "arm_full": arm_over_travel(p, p["stroke"] / 2.0),
    }


def arm_over_travel(p: dict, x_max: float) -> float:
    """整段行程上的最小力臂(曲柄的力臂随行程变小 ⇒ 安全上界取它)。"""
    arm = float("inf")
    for i in range(0, 81):
        x = x_max * i / 80.0
        _, a = mechanism(p["mech"], x_to_theta(p["mech"], x, p), p)
        arm = min(arm, abs(a))
    return arm


# ---------------------------------------------------------------------------
# 单次动作的动态模拟
# ---------------------------------------------------------------------------


def simulate(a: dict, cmd: float, jam: bool = False,
             dt: float = 0.0002, t_max: float = 4.0, trace=None) -> dict:
    """跑一次动作(接近 → 越峰翻档 → 回谷底)。`jam=True` = 开关卡死。"""
    p = flat(a, "drive")
    mach = flat(a, "machine")

    mech = p["mech"]
    eta_gear = p["eta_gear"]
    eta_mech = p["eta_mech"]
    rpm_free = p["rpm_free"]
    tau_stall = p["tau_stall_out"]
    preload = p["preload"]
    clearance = p["clearance"]
    stroke = p["stroke"]
    inertia = p["inertia"]
    i_limit = p["i_limit"]
    i_stall = p["i_stall"]
    i_free = p["i_free"]
    motor_kind = p.get("motor_kind", "dc")
    v_nom = p["v_nom"]
    r_arm = p["r_arm"]

    span = mach["span"]
    detent = mach["detent_force"]
    peak_w = mach["peak_width"]
    slope = mach["slope_force"]
    park_clear = p.get("park_lift", 0.0)
    if jam:
        detent = 1e6                      # 卡死:永远翻不过去

    pl = plan(a)
    side = pl["side"]

    # —— 波形面:两个峰在 ±span/2,谷底在 0 ——
    def resist(x: float) -> float:
        return waveform_resist(mach, x)

    # —— 电机能力 ——
    omega_free = rpm_free * TWO_PI / 60.0
    ke = (v_nom - i_free * r_arm) / max(omega_free, 1e-9)
    v_no_load = mech_speed(mech, rpm_free, p)
    tau_max = tau_stall * min(1.0, i_limit / max(i_stall, 1e-9))
    if motor_kind == "dc":
        kt = tau_stall / max(i_stall, 1e-9)
        def tau_cap(omega: float) -> float:
            return max(0.0, kt * (i_limit - i_free * abs(omega) / max(omega_free, 1e-9)))
    else:
        def tau_cap(omega: float) -> float:
            return tau_max * max(0.0, 1.0 - abs(omega) / max(omega_free, 1e-9))

    # —— 机械封顶(限动簧)——
    f_mech_cap = preload + p["spring_k"] * p.get("spring_travel_max", 1.0)
    f_cap_motor = tau_max * eta_gear * eta_mech / max(pl["arm_full"], 1e-6)
    f_cap = min(f_cap_motor, f_mech_cap)

    # —— 状态 ——
    theta = 0.0
    omega = 0.0
    x = 0.0
    x_prev = 0.0
    direction = 1.0 if cmd > 0 else (-1.0 if cmd < 0 else 0.0)
    phase = "approach"
    flipped = False
    peak_force = 0.0
    stall_flag = False
    stall_hold = 0.0
    stall_time = None
    action_time = None
    t = 0.0
    steps = int(t_max / dt)
    stall_hold_limit = 0.06 if motor_kind == "dc" else 0.25
    timeout = 1.5
    ramp_s = 0.05
    kv = inertia / dt
    omega_return = omega_free * 0.3

    while t < t_max and steps > 0:
        steps -= 1

        # ---- 控制器 ----
        if phase == "approach":
            ramp = min(1.0, t / ramp_s)
            # ★ **速度环 + 蠕行**:正常段半速接近;离峰还有 peak_w 时降到 12% 速度"蠕行越峰"。
            #   理由:直流机在高速时出力会掉(摩擦地板:τ = K_t·(I_limit − I_free·ω/ω_free)),
            #   一路猛推会在峰前失速 ⇒ 必须**先降速、再加力**。
            near_peak = (span / 2.0 - abs(x)) < peak_w
            omega_cmd = direction * omega_free * (0.12 if near_peak else 0.5)
            tau_cmd = kv * (omega_cmd - omega) * ramp
        elif phase == "return":
            if abs(x) <= 2e-4:
                omega_cmd = 0.0
            else:
                omega_cmd = -math.copysign(min(omega_return, abs(x) / (2.0 * dt)), x)
            tau_cmd = kv * (omega_cmd - omega)
        else:
            tau_cmd = 0.0

        # ---- 波形面的"需要的力"(负载)----
        if direction != 0.0 and phase == "approach":
            need_force = resist(x)
            if abs(x) < clearance:
                need_force = preload          # 还没进波形区,只受预压
        else:
            need_force = 0.0

        # ---- 电机动力学(指令被物理上限裁剪)——
        cap_mag = tau_cap(omega)
        tau_applied = max(-cap_mag, min(cap_mag, tau_cmd)) * eta_gear
        _, arm = mechanism(mech, theta, p)
        arm = max(abs(arm), 1e-6)
        tau_load = need_force * arm
        net = tau_applied - tau_load / max(eta_mech, 1e-6)
        omega += (net / max(inertia, 1e-9)) * dt
        theta += omega * dt

        # ★ 机器**实际挨到**的力 = min(开关的阻力, 机构能给出的力, 机械封顶)
        #   · 阻力小 ⇒ 开关只挨到阻力(多余的力变成加速度)
        #   · 阻力大(卡死)⇒ 开关挨到机构的全部出力 ⇒ 这才是"最坏情况"
        #   · 机械限动簧压到底 ⇒ 力不再涨(机械保险丝)
        capability = abs(tau_applied) * eta_mech / arm
        force = min(need_force, capability, f_mech_cap)

        x, _ = mechanism(mech, theta, p)
        if x > stroke / 2.0:
            x = stroke / 2.0
            omega = 0.0
        elif x < -stroke / 2.0:
            x = -stroke / 2.0
            omega = 0.0

        # ---- 越峰 ⇒ 翻档 ----
        if phase == "approach" and direction != 0.0:
            if direction * x >= span / 2.0 and force >= 0.9 * detent:
                flipped = True
                phase = "return"
        if force > peak_force:
            peak_force = force

        # ---- 堵转保护 ----
        if phase == "approach" and direction != 0.0:
            # ★ 堵转的真正特征 = **"在使劲(电流被顶到限流)而且没在动"**。
            #   只看"电流大"会误判(加速时电流本来就大);只看"不动"也会误判(蠕行本来就慢)。
            moved = abs(x - x_prev) / dt >= 0.02 * max(v_no_load, 1e-6)
            if motor_kind == "dc":
                v_app = direction * v_nom
                i_dem = abs((v_app - omega * ke) / max(r_arm, 1e-6))
                saturated = i_dem >= 0.95 * i_limit      # 电流被顶在限流值上
            else:
                saturated = True                        # 步进/舵机:电流是指令式的,只按"不动"判
            stalled = saturated and not moved
            if stalled:
                stall_hold += dt
                if stall_hold >= stall_hold_limit:
                    stall_flag = True
                    stall_time = t
                    break
            else:
                stall_hold = 0.0
        x_prev = x

        if t > timeout and phase == "approach":
            stall_flag = True
            stall_time = t
            break

        # ---- 回谷底完成 ----
        if phase == "return" and abs(x) <= 2e-4 and abs(omega) < 0.05 * omega_free:
            phase = "done"
            action_time = t
            if trace is not None:
                trace.append({"t": t, "x": x, "force": force, "phase": phase,
                              "omega": omega, "flipped": flipped})
            break

        t += dt
        if trace is not None and (steps % 4 == 0):
            trace.append({"t": t, "x": x, "force": force, "phase": phase,
                          "omega": omega, "flipped": flipped})

    if action_time is None:
        action_time = t
    if stall_flag and stall_time is None:
        stall_time = t

    # ---- 残余力:停在谷底时,压指还压不压着开关 ----
    if park_clear > 0.0:
        residual = 0.0                 # ★ 压指被抬起 ⇒ 零受力
    elif direction != 0.0:
        residual = slope                # 停在谷底仍有预压/斜面阻力
    else:
        residual = 0.0

    return {
        "flipped": flipped,
        "stall": stall_flag,
        "stall_time": stall_time,
        "peak_force": peak_force,
        "residual_force": residual,
        "action_time": action_time,
        "damage_risk": peak_force / mach["force_break"] if mach["force_break"] > 0 else 0.0,
        "f_cap": f_cap,
        "f_cap_motor": f_cap_motor,
        "f_mech_cap": f_mech_cap,
        "f_work": tau_max * eta_gear * eta_mech / max(pl["arm_min"], 1e-6),
        "f_trip": detent,
        "detent_max": mach.get("detent_force_max", detent),
        "force_margin": (f_cap - detent) / detent if detent else 0.0,
        "force_margin_worst": (f_cap - mach.get("detent_force_max", detent))
                              / mach.get("detent_force_max", detent) if detent else 0.0,
        "stroke_available": stroke,
        "stroke_needed": pl["stroke_needed"],
        "side_needed": side,
        "span": span,
        "omega_free": omega_free,
        "tau_max": tau_max,
        "v_no_load": v_no_load,
    }


# ---------------------------------------------------------------------------
# 其它两个对:夹持(胶垫) 与 供电/通信
# ---------------------------------------------------------------------------


def mounting(a: dict) -> dict:
    clamp = val(a, "bracket", "clamp_force")
    pad_k = val(a, "bracket", "pad_k")
    pad_n = val(a, "bracket", "pad_count")
    area = val(a, "bracket", "pad_area")
    limit = val(a, "bracket", "paint_press_limit")
    mu = val(a, "bracket", "mu")
    f_pad = clamp / max(pad_n, 1.0)
    press = f_pad / max(area, 1e-9)
    deflect = f_pad / max(pad_k, 1e-9)
    grip = mu * clamp
    # ★ 有几何限位(后缘挂钩/左缘挂扣)⇒ 摩擦只需兜住**残余**反力;
    #   没有几何限位 ⇒ 摩擦要独自抗住全部反力(布局稿 Q4 的答案会决定成败)
    if val(a, "bracket", "geom_stop", 0.0) >= 0.5:
        need = val(a, "bracket", "grip_need_residual", 2.5)
    else:
        need = val(a, "bracket", "grip_need")
    return {
        "pad_force": f_pad,
        "pad_press": press,
        "pad_deflect": deflect,
        "paint_ok": press <= limit,
        "grip_margin": grip / need if need > 0 else 99.0,
        "paint_limit": limit,
    }


def supply(a: dict) -> dict:
    v_in = val(a, "power", "v_in")
    i_run = val(a, "power", "i_run")
    t_action = val(a, "power", "t_action")
    per_day = val(a, "power", "actions_per_day")
    cap = val(a, "power", "capacity_ah")
    eff = val(a, "power", "converter_eff")
    i_sleep = val(a, "ble", "i_sleep")
    # ★ G-5 对拍口径统一(2026-12-12,task-55):补 BLE **活动期**项,与内核 cs.supply@2.0 同式。
    #   建模选择 = "BLE 动作期间活跃"(每次动作 = 电机跑 t_action,BLE 同期收发)
    #   ⇒ 占空比 = t_action·per_day/86400;**不是**实测功耗曲线(无权威数据 ⇒ 登记在落地稿)。
    i_active = val(a, "ble", "i_active", 0.0)
    conn_ms = val(a, "ble", "conn_interval_ms")
    app_ms = val(a, "ble", "app_latency_ms")
    latency = (conn_ms + app_ms) / 1000.0
    energy = v_in * i_run * t_action / max(eff, 1e-6)
    duty = t_action * per_day / 86400.0
    avg = i_run * duty + i_active * duty + i_sleep
    battery_days = (cap / max(avg, 1e-9) / 24.0) if cap > 0 else None
    return {
        "latency": latency,
        "energy_action": energy,
        "avg_current": avg,
        "battery_days": battery_days,
    }


# ---------------------------------------------------------------------------
# 判据(十条)
# ---------------------------------------------------------------------------


def judge(res: dict) -> list:
    out = []
    jam = bool(res.get("jam"))

    def add(cid, value, ok, margin, note, thr=None):
        out.append({"id": cid, "value": value, "ok": bool(ok), "margin": margin,
                    "threshold": thr, "note": note})

    if jam:
        # 演练模式下"翻过去/余量"没有意义(开关本来就卡死)⇒ 只判与安全有关的
        add("flip_ok", None, True, None, "演练模式:跳过(开关被当成卡死)", 0.5)
    else:
        add("flip_ok", 1.0 if res["flipped"] else 0.0, res["flipped"], None,
            "真的翻过峰了(开关到位)", 0.5)
    add("stroke_ok", res["stroke_needed"] * 1000.0,
        res["stroke_needed"] <= res["stroke_available"] + 1e-12,
        (res["stroke_available"] - res["stroke_needed"]) * 1000.0,
        "需要的行程 ≤ 有的行程(mm)", res["stroke_available"] * 1000.0)
    cap_limit = 0.6 * res["force_break"]
    add("cap_safe", res["f_cap"], res["f_cap"] <= cap_limit, cap_limit - res["f_cap"],
        "出力上限 ≤ 0.6×断裂力(N)", cap_limit)
    if jam:
        add("force_margin_ok", None, True, None, "演练模式:跳过(脱扣阻力被设成无穷大)", 1.0)
    else:
        add("force_margin_ok", res["force_margin_worst"], res["force_margin_worst"] >= 0.0,
            res["force_margin_worst"], "出力上限 ≥ 最坏脱扣阻力(8 N)时的余量", 0.0)
    add("action_time_ok", res["action_time"], res["action_time"] <= 1.5,
        1.5 - res["action_time"], "一次动作 ≤ 1.5 s", 1.5)
    add("reset_clean", res["residual_force"], res["residual_force"] <= 0.05,
        0.05 - res["residual_force"], "复位后残余力 ≈ 0(N)", 0.05)
    add("paint_ok", res["pad_press"], res["pad_press"] <= res["paint_limit"],
        res["paint_limit"] - res["pad_press"], "胶垫压强 ≤ 漆面上限(Pa)", res["paint_limit"])
    add("grip_ok", res["grip_margin"], res["grip_margin"] >= 1.0,
        res["grip_margin"] - 1.0, "夹持摩擦 ≥ 机构反力", 1.0)
    if jam:
        # 演练模式下**必须**靠堵转保护停下来 ⇒ 判据反过来:停下来了才算成立
        add("no_stall", 1.0 if res["stall"] else 0.0, res["stall"], None,
            "演练模式:堵转保护必须停下来(成立=已停)", 0.5)
    else:
        add("no_stall", 1.0 if not res["stall"] else 0.0, not res["stall"], None,
            "动作正常结束(没有靠堵转)", 0.5)
    # ★ task-55(2026-12-12)口径统一:下限(≥ 1.1×空载电流)**对全部电机种类成立** ——
    #   限流低于空载电流 ⇒ 电机永远转不起来,与种类无关(旧"非直流 ⇒ 无条件成立"
    #   掩盖了 C/K 变体真不可行的事实,实测 C=0.0255 A · K=0.0503 A 均 < 1.1×0.05)。
    #   上限(≤ 堵转电流)仅直流分支保留:步进/舵机的 holding torque 不是热学堵转限 ⇒ 不检查(登记)。
    ok = res["i_limit_solved"] >= res["i_free"] * 1.1 and (
        res.get("motor_kind") != "dc" or res["i_limit_solved"] <= res["i_stall"])
    add("i_limit_ok", res["i_limit_solved"], ok,
        res["i_limit_solved"] - res["i_free"] * 1.1,
        "反解出的限流电流 ≥ 1.1×空载电流(全种类);直流另须 ≤ 堵转电流", res["i_free"] * 1.1)
    return out


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def evaluate(space: dict, overlay: dict, jam: bool = False) -> dict:
    a = apply_overlay(member_attrs(space), overlay)
    cmd = val(a, "drive", "cmd_target")

    # —— ★ 力窗口:出力上限必须落在 [脱扣阻力(最坏), 0.6×断裂力] ——
    #    可调设计 ⇒ 下限按**最坏**脱扣阻力取(8 N);上限按断裂力取(12 N)
    detent = val(a, "machine", "detent_force")
    detent_max = val(a, "machine", "detent_force_max")
    force_break = val(a, "machine", "force_break")
    f_lo = detent_max
    f_hi = 0.6 * force_break
    f_target = math.sqrt(max(f_lo, 1e-9) * max(f_hi, 1e-9))
    i_free = val(a, "drive", "i_free")
    i_stall = val(a, "drive", "i_stall")
    i_limit_manual = val(a, "drive", "i_limit")
    motor_kind = val(a, "drive", "motor_kind")

    # 反解限流电流:把出力上限顶到窗口中点
    p = flat(a, "drive")
    pl = plan(a)
    per_amp = (p["tau_stall_out"] / max(i_stall, 1e-9)) * p["eta_gear"] * p["eta_mech"] \
        / max(pl["arm_full"], 1e-6)
    i_solved = f_target / max(per_amp, 1e-12)
    if motor_kind in ("dc", "stepper"):
        a["drive"]["i_limit"]["value"] = i_solved
    elif motor_kind == "servo":
        a["drive"]["i_limit"]["value"] = i_stall
    i_feasible = (i_solved >= 1.1 * i_free) and (i_solved <= i_stall)

    sim = simulate(a, cmd, jam=jam)
    mnt = mounting(a)
    sup = supply(a)
    res = dict(sim)
    res.update({
        "pad_press": mnt["pad_press"],
        "paint_limit": mnt["paint_limit"],
        "grip_margin": mnt["grip_margin"],
        "pad_deflect": mnt["pad_deflect"],
        "force_break": force_break,
        "latency": sup["latency"],
        "energy_action": sup["energy_action"],
        "avg_current": sup["avg_current"],
        "battery_days": sup["battery_days"],
        "cmd": cmd,
        "mech": p["mech"],
        "motor_kind": motor_kind,
        "gear_ratio": p["gear_ratio"],
        "jam": jam,
        "f_window": [f_lo, f_hi],
        "f_target": f_target,
        "i_limit_solved": i_solved,
        "i_limit_manual": i_limit_manual,
        "i_limit_feasible": i_feasible,
        "i_free": i_free,
        "i_stall": i_stall,
    })
    res["criteria"] = judge(res)
    res["all_ok"] = all(c["ok"] for c in res["criteria"])
    res["note"] = overlay.get("_note", "")
    return res


def fmt(v, spec="%.3f", none="—"):
    if v is None:
        return none
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        if v != 0 and (abs(v) < 1e-3 or abs(v) >= 1e5):
            return "%.3g" % v
        return spec % v
    return str(v)


CRIT_IDS = ["flip_ok", "stroke_ok", "cap_safe", "force_margin_ok", "action_time_ok",
            "reset_clean", "paint_ok", "grip_ok", "no_stall", "i_limit_ok"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", action="append", default=None, help="只跑指定变体(可多次)")
    ap.add_argument("--jam", action="store_true", help="堵转演练:把开关当卡死")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    space = load_space()
    names = args.variant or sorted(
        f[:-5] for f in os.listdir(VAR_DIR) if f.endswith(".json") and f != "index.json"
    )

    results = []
    for name in names:
        with open(os.path.join(VAR_DIR, name + ".json"), "r", encoding="utf-8") as fh:
            overlay = json.load(fh)
        results.append((name, evaluate(space, overlay, jam=args.jam)))

    if args.json:
        print(json.dumps({n: r for n, r in results}, ensure_ascii=False, indent=1))
        return 0

    title = "堵转演练(开关卡死)" if args.jam else "方案预算与判据"
    print("=" * 140)
    print("咖啡机开关执行器 —— %s(外部算式;参数真源 = space/cs-actuator.json + variants/)" % title)
    print("=" * 140)
    print("%-26s %-7s %8s %8s %8s %8s %6s %7s %7s %6s %5s %6s %6s %6s %s"
          % ("方案", "传动", "出力上限N", "机械上限N", "需行程mm", "有行程mm", "最坏余量",
             "峰值N", "残余N", "动作s", "堵转", "延迟ms", "能耗J", "续航d", "判据"))
    print("-" * 165)
    for name, r in results:
        crit = "".join("✓" if c["ok"] else "✗" for c in r["criteria"])
        print("%-26s %-7s %8.1f %8.1f %8.2f %8.2f %6.2f %7.2f %7.2f %6.2f %6s %6.0f %6.2f %6s %s"
              % (name, r["mech"], r["f_cap"], r["f_mech_cap"], r["stroke_needed"] * 1000.0,
                 r["stroke_available"] * 1000.0, r["force_margin_worst"], r["peak_force"],
                 r["residual_force"], r["action_time"], "是" if r["stall"] else "否",
                 r["latency"] * 1000.0, r["energy_action"], fmt(r["battery_days"], "%.0f"), crit))
    print("-" * 165)
    print("判据(依次):" + " ".join(CRIT_IDS))
    print()
    for name, r in results:
        bad = [c for c in r["criteria"] if not c["ok"]]
        if bad:
            print("· %-26s 不成立:%s" % (name, "; ".join(
                "%s=%s" % (c["id"], fmt(c["value"], "%.3g")) for c in bad)))
        else:
            print("· %-26s %d 条判据全部成立" % (name, len(r["criteria"])))

    os.makedirs(OUT_DIR, exist_ok=True)
    out_name = "results.json" if not args.jam else "results-jam.json"
    with open(os.path.join(OUT_DIR, out_name), "w", encoding="utf-8") as fh:
        json.dump({n: r for n, r in results}, fh, ensure_ascii=False, indent=1)
    print("\n结果已写入 run/out/%s" % out_name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
