#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TeleHand —— 空间定义与变体的**生成器**（参数真源 ⇒ 空间定义）。

> **一句话**：`catalog/params.json` 是唯一真源；本脚本把它**生成**成
> `space/telehand.json`（空间定义）+ `variants/*.json`（6 个变体）+ `variants/index.json`。
> 改一个数字 ⇒ 定义、变体、预算一起改（`run.sh all`）。

## 框架约定（照抄仓库既有做法，见 `apps/laser-engraver` / `apps/coffee-switch-actuator`）
> · **属性 = 装配与选型**（不变的），**变量 = 状态**（会变的）；一行覆盖 = 换一台机器。
> · **每个真实零件 = 一个成员**；跨成员的影响挂在**成员对**上。
> · **归属键**只有两种：成员级 `owner.member` / 成员对级 `owner.pair`。
>   ⇒ 本定义里**每条 mech 行为都落在真实的成员对上**，不乱挂。
> · **量纲**：`m / N / N*m / m/s / 1` 之外的量（角度、V、Ω、rad/s）按框架既有做法
>   声明为 `dim: null`（无量纲），单位写在 `MODEL.md` 的量表里。

## 行为库（`mech-v1`，契约见 `ARCHITECTURE.md` §4 / `conformance/fixtures.md` §11）
> 8 条行为 + 3 条判据。作用域一律 `pair`。
> ★ 本脚本**按契约原样引用 id@version**；`mech-*` 尚未在内核注册 ⇒
>   内核会返回 `EXTENSION_NOT_REGISTERED` ⇒ **这是实测记录，不是脚本的问题**。

用法：
    python3 tools/build_space.py            # 生成 space/ 与 variants/
    python3 tools/build_space.py --check    # 只检查是否与现有文件一致（不写）
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import budget  # 同一目录下 —— 算式只有一份（真源唯一）

SPACE_DIR = os.path.join(APP, "space")
VAR_DIR = os.path.join(APP, "variants")
PARAMS_PATH = os.path.join(APP, "catalog", "params.json")

SRC = {"id": "telehand.mech-v1", "version": "1.0"}
FINGERS = ["thumb", "index", "middle", "ring", "pinky"]
DEG = 180.0 / 3.141592653589793

# ---------------------------------------------------------------------------
# 行为契约（id@version 只在这里出现一次 ⇒ 改一处即同步全部）
# ---------------------------------------------------------------------------


def mech(name: str, version: str = "1.0") -> dict:
    return {"id": name, "version": version}


# ★ 判据输入（预算冻结值）清单 —— 判据必须读**成员变量**（状态），属性不进状态记录
#   ⇒ EMPTY_WINDOW（实测）；而成员变量必须有唯一写者 ⇒ NO_WRITER（实测）
#   ⇒ 用一条 `mech.freeze@1.0` 行为做"属性 → 变量"的冻结通道。
CRITERION_VARS = (
    "angle_err_deg",
    "assist_gain",
    "backlash_deg",
    "energy_J",
    "loss_frac",
    "tension_var",
    "tip_force_N",
)

MECH = {
    "revolute": mech("mech.revolute"),
    "gear_ratio": mech("mech.gear_ratio"),
    "tendon": mech("mech.tendon"),
    "spring": mech("mech.spring"),
    "clutch": mech("mech.overrunning_clutch"),
    "motor": mech("mech.motor"),
    "finger_pad": mech("mech.finger_pad"),
    "bend_loss": mech("mech.bend_loss"),
    "freeze": mech("mech.freeze"),
    "range_criterion": mech("mech.range_criterion"),
    "fidelity_criterion": mech("mech.fidelity_criterion"),
    "ratio_criterion": mech("mech.ratio_criterion"),
}


# ---------------------------------------------------------------------------
# 成员（每个真实零件 = 一个成员；成员名按 ARCHITECTURE §3）
# ---------------------------------------------------------------------------


def build_members(p: dict) -> list:
    hand = p["hand"]
    arm = p["arm"]
    remote = p["remote"]
    assist = p["assist"]
    members = []

    def member(mid, groups, attrs):
        out_attrs = {}
        for name, (value, dim) in attrs.items():
            out_attrs[name] = {"dim": dim, "value": value, "source": SRC}
        members.append(
            {
                "id": mid,
                "pose": {"position": [0.0, 0.0, 0.0]},
                "env_accept": ["inertial"],
                "groups": groups,
                "vars": {},
                "attrs": out_attrs,
            }
        )
        return members[-1]

    phal = hand["phalange_len"]
    finger_len = phal["proximal"] + phal["middle"] + phal["distal"]
    shaft = hand["shaft"]

    # ★ 情景条件成员：变体覆盖必须写成 `<量名>@<归属模式>:<作用对象标识>`
    #   ⇒ "scenario.remote_mode" 这种键不合法（实测报错）⇒ 情景条件落成**成员属性**，
    #   变体按 `remote_mode@member:scenario_cond` 覆盖。
    sc = p["scenario"]
    member(
        "scenario_cond",
        ["control"],
        {
            "remote_mode": (sc["remote_mode"], None),
            "assist_location": (sc["assist_location"], None),
            "assist_enabled": (1.0 if sc["assist_enabled"] else 0.0, None),
            "arm_power_path": (sc["arm_power_path"], None),
            "bend_deg_per_joint": (sc["bend_deg_per_joint"], None),
        },
    )

    for f in FINGERS:
        k = hand["link_ratio"][f]
        member(
            "hand_finger_%s" % f,
            ["hand"],
            {
                "finger": (f, None),
                "phalanx_proximal": (phal["proximal"], "m"),
                "phalanx_middle": (phal["middle"], "m"),
                "phalanx_distal": (phal["distal"], "m"),
                "finger_len": (finger_len, "m"),
                "link_ratio": (k, None),
                "effective_radius": (shaft["finger_effective_radius"][f], "m"),
                "tip_force_max": (hand["human_fingertip_force_max"], "N"),
                "glove_size": ("M", None),
            },
        )
        member(
            "glove_link_%s" % f,
            ["hand", "transmission"],
            {
                "finger": (f, None),
                "part_role": ("glove_rope_drive", None),
                "link_ratio": (k, None),
                "rope_drum_radius": (shaft["shaft_drum_radius_by_finger"][f], "m"),
                "finger_radius": (shaft["finger_effective_radius"][f], "m"),
                "rope_travel": (shaft["rope_travel"][f], "m"),
                "tensioner_force": (shaft["tensioner"]["force"], "N"),
                "transmission_efficiency": (0.85, None),
                "backlash_deg": (shaft["backlash_deg"], None),
                "rope_diameter": (arm["cable"]["inner_diameter"], "m"),
            },
        )
        member(
            "master_shaft_%s" % f,
            ["hand", "transmission"],
            {
                "finger": (f, None),
                "part_role": ("master_drive", None),
                "shaft_diameter": (shaft["diameter"], "m"),
                "command_drum_radius": (shaft["command_drum_radius"], "m"),
                "rope_drum_radius": (shaft["shaft_drum_radius_by_finger"][f], "m"),
                "travel_deg": (shaft["travel_by_finger_deg"][f], None),
                "encoder_bits": (shaft["encoder"]["bits"], None),
                "encoder_resolution_deg": (shaft["encoder"]["resolution_deg"], None),
                "link_ratio": (k, None),
                "transmission_efficiency": (0.85, None),
                "backlash_deg": (shaft["backlash_deg"], None),
            },
        )
        member(
            "encoder_%s" % f,
            ["hand", "sensor"],
            {
                "finger": (f, None),
                "part_role": ("angle_sensor", None),
                "bits": (shaft["encoder"]["bits"], None),
                "resolution_deg": (shaft["encoder"]["resolution_deg"], None),
                "shaft_diameter": (shaft["diameter"], "m"),
                "link_ratio": (k, None),
                "transmission_efficiency": (0.85, None),
                "backlash_deg": (shaft["backlash_deg"], None),
            },
        )
        member(
            "cable_%s" % f,
            ["arm"],
            {
                "finger": (f, None),
                "part_role": ("bowden_inner", None),
                "inner_diameter": (arm["cable"]["inner_diameter"], "m"),
                "outer_diameter": (arm["cable"]["outer_diameter"], "m"),
                "material": (arm["cable"]["material"], None),
                "friction_coef": (arm["cable"]["friction_coef_design"], None),
                "friction_coef_nominal": (arm["cable"]["friction_coef"], None),
                "stretch_k": (arm["cable"]["stretch_k"], "N"),
                "total_length": (arm["cable"]["total_length"], "m"),
                "pre_tension": (arm["cable"]["pre_tension"], "N"),
                "breaking_load": (arm["cable"]["breaking_load"], "N"),
            },
        )
        member(
            "remote_motor_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("remote_drive", None),
                "voltage": (remote["motor"]["voltage"], None),
                "gear_ratio": (remote["motor"]["gear_ratio"], None),
                "force_stage_ratio": (remote["force_stage_ratio"]["force"], None),
                "stall_torque": (remote["motor"]["stall_torque"], "N*m"),
                "limit_current": (remote["motor"]["limit_current"], None),
                "motor_kv": (30.0, None),
                "motor_r": (12.0, None),
            },
        )
        member(
            "remote_spool_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("tendon_spool", None),
                "spool_diameter": (remote["spool_diameter"], "m"),
                "spool_radius": (remote["spool_radius"], "m"),
                "encoder_bits": (remote["encoder"]["bits"], None),
                "encoder_resolution_deg": (remote["encoder"]["resolution_deg"], None),
                "encoder_mounted_on": (remote["encoder"]["mounted_on"], None),
            },
        )
        member(
            "remote_link_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("tendon_link", None),
                "finger_len": (remote["finger_len"][f], "m"),
                "tendon_moment_arm": (remote["tendon_moment_arm"], "m"),
                "finger_ratio": (remote["finger_len"][f] / remote["tendon_moment_arm"], None),
                "tendon_diameter": (remote["tendon"]["diameter"], "m"),
            },
        )
        member(
            "remote_finger_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("remote_finger", None),
                "finger_len": (remote["finger_len"][f], "m"),
                "tip_force_target": (remote["tip_force_target"]["force"], "N"),
                "resolution": (remote["resolution"]["micro"], "m"),
            },
        )
        member(
            "pad_%s" % f,
            ["remote"],
            {
                "finger": (f, None),
                "part_role": ("finger_pad", None),
                "pad_stiffness": (2.0e5, "N/m"),
                "pad_area": (8.0e-5, "m^2"),
                "friction_coef": (0.7, None),
            },
        )

    for i in range(1, arm["segments"] + 1):
        member(
            "arm_seg_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("arm_segment", None),
                "seg_len": (arm["segment_length"], "m"),
                "tube_outer_diameter": (arm["tube"]["outer_diameter"], "m"),
                "tube_wall": (arm["tube"]["wall"], "m"),
                "material": (arm["tube"]["material"], None),
                "mass": (0.095, "kg"),
            },
        )
    for i in range(1, arm["segments"]):
        member(
            "arm_joint_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("hooke_joint", None),
                "joint_type": (arm["joint"]["type"], None),
                "max_bend_deg": (arm["joint"]["max_bend_deg"], None),
                "inertia": (0.00012, None),
                "damping": (0.02, None),
                "limit_low": (-arm["joint"]["max_bend_deg"], None),
                "limit_high": (arm["joint"]["max_bend_deg"], None),
                "max_torque": (arm["joint"]["max_torque"], "N*m"),
            },
        )
    for i in range(1, arm["segments"] + 1):
        member(
            "arm_guide_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("guide_pulley", None),
                "pulley_diameter": (arm["guide_pulley"]["diameter"], "m"),
                "pulley_r": (arm["guide_pulley"]["diameter"] / 2.0, "m"),
                "wrap_angle": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "friction_coef": (arm["cable"]["friction_coef_design"], None),
                "bend_radius": (arm["cable"]["bend_radius"], "m"),
            },
        )
        member(
            "arm_tensioner_%d" % i,
            ["arm"],
            {
                "seg_index": (float(i), None),
                "part_role": ("constant_force_tensioner", None),
                "spring_k": (arm["tensioner"]["spring_k"], "N/m"),
                "preload": (arm["tensioner"]["preload"], "N"),
                "take_up": (0.002, "m"),
            },
        )

    member(
        "clutch",
        ["assist"],
        {
            "part_role": ("overrunning_clutch", None),
            "clutch_type": (assist["clutch_type"], None),
            "clutch_side": (assist["clutch_side"], None),
            "count": (float(assist["clutches"]), None),
            "capacity": (assist["clutch_capacity"], "N*m"),
            "drum_radius": (assist["clutch_drum_radius"], "m"),
            "band_wrap_deg": (assist["band_wrap_deg_per_drum"], None),
            "band_friction_coef": (assist["band_friction_coef"], None),
            "distribution": (assist["distribution"], None),
            "efficiency": (assist["clutch_efficiency"], None),
        },
    )
    member(
        "assist_spring",
        ["assist"],
        {
            "part_role": ("assist_spring", None),
            "spring_k": (assist["spring_k"], "N/m"),
            "preload": (assist["spring_preload"], "N"),
            "stroke": (assist["spring_stroke"], "m"),
            "max_force": (assist["spring_max_force"], "N"),
            "free_len": (0.060, "m"),
        },
    )
    member(
        "assist_motor",
        ["assist"],
        {
            "part_role": ("assist_winch", None),
            "voltage": (assist["motor"]["voltage"], None),
            "gear_ratio": (assist["motor"]["gear_ratio"], None),
            "no_load_rpm": (assist["motor"]["no_load_rpm"], None),
            "drum_diameter": (assist["motor"]["drum_diameter"], "m"),
            "stall_torque": (assist["motor"]["stall_torque"], "N*m"),
            "limit_current": (assist["motor"]["limit_current"], None),
            "motor_kv": (25.0, None),
            "motor_r": (10.0, None),
            "efficiency": (assist["motor"]["eff"], None),
        },
    )
    member(
        "object",
        ["remote"],
        {
            "part_role": ("target_object", None),
            "mass": (remote["object_mass"], "kg"),
            "object_stiffness": (1.0e5, "N/m"),
            "friction_coef": (0.6, None),
        },
    )
    member(
        "camera_wrist",
        ["sensor"],
        {
            "part_role": ("camera", None),
            "type": (remote["camera"]["wrist"]["type"], None),
            "fps": (float(remote["camera"]["wrist"]["fps"]), None),
            "width": (float(remote["camera"]["wrist"]["resolution"][0]), None),
            "height": (float(remote["camera"]["wrist"]["resolution"][1]), None),
        },
    )
    member(
        "camera_palm",
        ["sensor"],
        {
            "part_role": ("camera", None),
            "type": (remote["camera"]["palm"]["type"], None),
            "fps": (float(remote["camera"]["palm"]["fps"]), None),
            "width": (float(remote["camera"]["palm"]["resolution"][0]), None),
            "height": (float(remote["camera"]["palm"]["resolution"][1]), None),
        },
    )
    return members


# ---------------------------------------------------------------------------
# 成员对（每条 mech 行为的作用对象）+ 对级参数 / 对级变量
# ---------------------------------------------------------------------------


def build_pairs(p: dict, frozen: dict) -> list:
    """返回成员对规格。`params` = 对级参数（⇒ 对级属性），`vars` = 对级变量。"""
    hand = p["hand"]
    arm = p["arm"]
    remote = p["remote"]
    assist = p["assist"]
    pairs = []

    def pair(pid, a, b, role, params, variables):
        # ★ 每个 scope 用**专属**的角色量（`<role>_role`）—— 框架规矩：
        #   同层里两个行为的读写集不能相交；而 scope 谓词要读的那个量**算进读集**
        #   ⇒ 若都用同一个 `pair_role`，八个行为互相冲突（LAYER_CONFLICT，已实测）。
        #   先例：apps/laser-engraver 用 proj_pair_role / work_role / axis_role 各自分开。
        params = dict(params)
        params["%s_role" % role] = (role, None)
        variables = dict(variables)
        for name in list(params.keys()):
            if name in CRITERION_VARS:
                value, dim = params.pop(name)
                variables[name] = (dim, value)
        # ★ 统一的"预算冻结通道"：
        #   判据必须读**成员变量**（状态），而成员变量必须有唯一写者（NO_WRITER 规则）
        #   ⇒ 用一条 `mech.freeze@1.0` 行为：读每对上的 `<名>_in` 属性 → 写 `<名>` 变量。
        #   每个参与的配上 `freeze_role` 属性 ⇒ 一条行为覆盖全部对（避免多函数读写集相交）。
        for name in sorted(CRITERION_VARS):
            if name not in variables:
                variables[name] = (None, 0.0)
            value = variables[name][1]
            dim = variables[name][0]
            params["%s_in" % name] = (value, dim)
        params["freeze_role"] = ("freeze", None)
        # ★ 归属键的两侧必须**按框架的规范顺序**（字典序）⇒ 否则内核报 QUANTITY_NOT_OWNED
        #   （实测：clutch+master_shaft_index 与我们写的 master_shaft+clutch 不匹配）。
        a, b = sorted([a, b])
        pairs.append(
            {
                "id": pid,
                "a": a,
                "b": b,
                "role": role,
                "params": params,
                "vars": variables,
            }
        )

    for f in FINGERS:
        k = hand["link_ratio"][f]
        fr = frozen.get("master_drive_%s" % f, {})
        pair(
            "master_drive_%s" % f,
            "glove_link_%s" % f,
            "master_shaft_%s" % f,
            "master_drive",
            {
                "ratio": (k, None),
                "efficiency": (0.85, None),
                "backlash": (hand["shaft"]["backlash_deg"], None),
                "shaft_angle_in": (hand["shaft"]["travel_by_finger_deg"][f], None),
                "shaft_rate_in": (0.0, None),
                "shaft_torque_in": (fr.get("shaft_torque", 0.0), "N*m"),
                # ★ 判据输入（预算冻结值）：fidelity_ok / backlash_ok 读这两个
                "angle_err_deg": (fr.get("angle_err_deg", 0.0), None),
                "backlash_deg": (fr.get("backlash_deg", 0.0), None),
            },
            {
                "shaft_angle_out": (None, 0.0),
                "shaft_rate_out": (None, 0.0),
                "shaft_torque_out": ("N*m", 0.0),
                "trans_loss": (None, 0.0),
                # 换向记忆（mech.gear_ratio 自读自写）
                "last_dir": (None, 0.0),
            },
        )

        fr = frozen.get("master_clutch_%s" % f, {})
        pair(
            "master_clutch_%s" % f,
            "master_shaft_%s" % f,
            "clutch",
            "master_clutch",
            {
                "clutch_capacity": (assist["clutch_capacity"], "N*m"),
                "shaft_torque": (fr.get("shaft_torque", 0.0), "N*m"),
                "assist_torque": (fr.get("assist_torque", 0.0), "N*m"),
                # ★ 判据输入：assist_gain_ok 读它
                "assist_gain": (fr.get("assist_gain", 0.0), None),
            },
            {
                "clutch_torque": ("N*m", 0.0),
                "clutch_state": (None, 0.0),
            },
        )

        fr = frozen.get("bowden_%s" % f, {})
        pair(
            "bowden_%s" % f,
            "cable_%s" % f,
            "arm_guide_%d" % (FINGERS.index(f) + 1),
            "tendon",
            {
                "tendon_len": (arm["tensioner"]["preload"] / arm["tensioner"]["spring_k"], "m"),
                "tendon_stretch_k": (arm["tensioner"]["spring_k"], "N/m"),
                "pulley_r": (arm["guide_pulley"]["diameter"] / 2.0, "m"),
                "wrap_angle": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "friction_coef": (arm["cable"]["friction_coef_design"], None),
                "loss_frac": (fr.get("loss_frac", 0.0), None),
                "tension_in": (fr.get("tension_in", 0.0), "N"),
                "tension_out": (fr.get("tension_out", 0.0), "N"),
            },
            {
                "tendon_force": ("N", 0.0),
                "tendon_torque": ("N*m", 0.0),
                "guide_loss": (None, 0.0),
            },
        )

        fr = frozen.get("remote_tendon_%s" % f, {})
        pair(
            "remote_tendon_%s" % f,
            "remote_spool_%s" % f,
            "remote_finger_%s" % f,
            "tendon",
            {
                "tendon_len": (arm["tensioner"]["preload"] / arm["tensioner"]["spring_k"], "m"),
                "tendon_stretch_k": (arm["tensioner"]["spring_k"], "N/m"),
                "pulley_r": (remote["spool_radius"], "m"),
                "wrap_angle": (arm["guide_pulley"]["wrap_deg_per_seg"], None),
                "friction_coef": (remote["tendon"]["friction_coef"], None),
                "loss_frac": (fr.get("loss_frac", 0.0), None),
                "tension_in": (fr.get("tension_in", 0.0), "N"),
                "tension_out": (fr.get("tension_out", 0.0), "N"),
            },
            {
                "tendon_force": ("N", 0.0),
                "tendon_torque": ("N*m", 0.0),
                "guide_loss": (None, 0.0),
            },
        )

        fr = frozen.get("remote_drive_%s" % f, {})
        pair(
            "remote_drive_%s" % f,
            "remote_motor_%s" % f,
            "remote_spool_%s" % f,
            "motor",
            {
                "motor_omega": (0.0, None),
                "motor_voltage": (remote["motor"]["voltage"], None),
                "motor_kv": (30.0, None),
                "motor_r": (12.0, None),
                "gear_ratio": (remote["motor"]["gear_ratio"], None),
                "limit_current": (remote["motor"]["limit_current"], None),
                "stall_torque": (remote["motor"]["stall_torque"], "N*m"),
                "energy_J": (fr.get("energy_J", 0.0), "J"),
                "tip_force_N": (fr.get("tip_force_N", 0.0), "N"),
            },
            {
                "motor_torque": ("N*m", 0.0),
                "motor_current": (None, 0.0),
                "motor_omega_actual": (None, 0.0),
                "motor_stalled": (None, 0.0),
            },
        )

        fr = frozen.get("pad_contact_%s" % f, {})
        pair(
            "pad_contact_%s" % f,
            "pad_%s" % f,
            "object",
            "pad_contact",
            {
                "pad_gap": (0.0, "m"),
                "pad_stiffness": (2.0e5, "N/m"),
                "object_stiffness": (1.0e5, "N/m"),
                # ★ 指垫摩擦（橡胶-物体）与索摩擦（PTFE-钢）是**两个不同的物理量**
                #   ⇒ 不能共用同一个量名：框架规定同层两个行为读写集不能相交
                #   （LAYER_CONFLICT，已实测）⇒ 行为 mech.finger_pad 的读名改为 pad_friction_coef。
                "pad_friction_coef": (0.7, None),
                "tip_force_N": (fr.get("tip_force_N", 0.0), "N"),
                "human_force_N": (fr.get("human_force_N", 0.0), "N"),
            },
            {
                "pad_force": ("N", 0.0),
                "pad_contact": (None, 0.0),
                "pad_slip": (None, 0.0),
                "pad_shear": ("N", 0.0),
            },
        )

    # 臂
    for i in range(1, arm["segments"]):
        fr = frozen.get("arm_bend_%d" % i, {})
        pair(
            "arm_bend_%d" % i,
            "arm_seg_%d" % i,
            "arm_guide_%d" % i,
            "arm_bend",
            {
                "seg_len": (arm["segment_length"], "m"),
                "wrap_angle": (fr.get("bend_angle_deg", 0.0), None),
                "friction_coef": (arm["cable"]["friction_coef"], None),
                "tension_var": (fr.get("tension_var", 0.0), None),
            },
            {
                # ★ `tendon_force` 在别处是**成员变量**（mech.tendon 写）⇒ 框架规定
                #   同一 (量名, 归属模式) 不能既是变量又是属性 ⇒ 这里也用**变量**承载
                #   （mech.bend_loss 读它；无人写它 ⇒ 保持初值 = 该弯折处的索张力）。
                "tendon_force": (None, fr.get("tension_out", 0.0)),
                "bend_loss": (None, 0.0),
                "bend_angle": (None, 0.0),
            },
        )
        pair(
            "arm_joint_%d" % i,
            "arm_joint_%d" % i,
            "arm_seg_%d" % (i + 1),
            "arm_joint",
            {
                "inertia": (0.00012, None),
                "damping": (0.02, None),
                "limit_low": (-arm["joint"]["max_bend_deg"], None),
                "limit_high": (arm["joint"]["max_bend_deg"], None),
                "applied_torque": (0.0, "N*m"),
            },
            {
                "joint_angle": (None, 0.0),
                "joint_rate": (None, 0.0),
                "joint_torque": ("N*m", 0.0),
                "at_limit": (None, 0.0),
            },
        )

    # 助力
    pair(
        "assist_spring_motor",
        "assist_spring",
        "assist_motor",
        "assist_spring",
        {
            "spring_k": (assist["spring_k"], "N/m"),
            "free_len": (0.060, "m"),
            "spring_len": (0.060 + assist["spring_stroke"], "m"),
        },
        {"spring_force": ("N", 0.0)},
    )
    pair(
        "assist_drive",
        "assist_motor",
        "master_shaft_thumb",
        "motor",
        {
            "motor_omega": (0.0, None),
            "motor_voltage": (assist["motor"]["voltage"], None),
            "motor_kv": (25.0, None),
            "motor_r": (10.0, None),
            "gear_ratio": (assist["motor"]["gear_ratio"], None),
            "limit_current": (assist["motor"]["limit_current"], None),
            "stall_torque": (assist["motor"]["stall_torque"], "N*m"),
            "energy_J": (0.0, "J"),
            "tip_force_N": (0.0, "N"),
        },
        {
            "motor_torque": ("N*m", 0.0),
            "motor_current": (None, 0.0),
            "motor_omega_actual": (None, 0.0),
            "motor_stalled": (None, 0.0),
        },
    )
    return pairs


# ---------------------------------------------------------------------------
# 函数（8 条 mech 行为）与判据（3 条 mech 判据）
# ---------------------------------------------------------------------------


def q(name, mode):
    return {"name": name, "mode": mode}


def build_functions(pairs: list, member_level_names: set = None) -> list:
    member_level_names = member_level_names or set()
    """一条行为 = 一个函数；作用域 = 一个 `pair_role` ⇒ 一个量只有一个写者。"""
    by_role = {}
    for sp in pairs:
        by_role.setdefault(sp["role"], []).append(sp)

    def param_names(role):
        names = []
        for sp in by_role[role]:
            for name in sp["params"]:
                if name not in names:
                    names.append(name)
        return names

    def var_names(role):
        names = []
        for sp in by_role[role]:
            for name in sp["vars"]:
                if name not in names:
                    names.append(name)
        return names

    def function(fid, impl, role, read_names, write_names, params=None):
        reads = [q("%s_role" % role, "pair")]
        for name in read_names:
            reads.append(q(name, "pair"))
            # 成员级副本（取哪一侧都对，见 MODEL.md）—— ★ **只在该量确实有成员级声明时才加**，
            # 否则内核报 UNDECLARED_READ（框架：量必须在读集里声明过）。
            if name in member_level_names:
                reads.append(q(name, "member"))
        writes = [q(name, "pair") for name in write_names]
        return {
            "id": fid,
            "impl": impl,
            "scope": {
                "kind": "pair",
                "predicate": {
                    "op": "eq",
                    "read": {"name": "%s_role" % role, "mode": "pair"},
                    "value": role,
                },
            },
            "reads": reads,
            "writes": writes,
            "time_scope": "always",
            "params": params or {},
            "failure_policy": "abort",
        }

    functions = [
        function(
            "master_transmission",
            MECH["gear_ratio"],
            "master_drive",
            ["ratio", "efficiency", "backlash", "shaft_angle_in", "shaft_rate_in", "shaft_torque_in", "last_dir"],
            ["shaft_angle_out", "shaft_rate_out", "shaft_torque_out", "trans_loss", "last_dir"],
        ),
        function(
            "master_clutch",
            MECH["clutch"],
            "master_clutch",
            ["shaft_torque", "assist_torque", "clutch_capacity"],
            ["clutch_torque", "clutch_state"],
        ),
        function(
            "assist_spring_run",   # ★ 不能与成员 assist_spring 重名（命名空间内唯一）
            MECH["spring"],
            "assist_spring",
            ["spring_k", "free_len", "spring_len"],
            ["spring_force"],
        ),
        function(
            "motor_run",
            MECH["motor"],
            "motor",
            [
                "motor_omega",
                "motor_voltage",
                "motor_kv",
                "motor_r",
                "gear_ratio",
                "limit_current",
                "stall_torque",
            ],
            ["motor_torque", "motor_current", "motor_omega_actual", "motor_stalled"],
        ),
        function(
            "tendon_run",
            MECH["tendon"],
            "tendon",
            ["tendon_len", "tendon_stretch_k", "pulley_r", "wrap_angle", "friction_coef"],
            ["tendon_force", "tendon_torque", "guide_loss"],
            # ★ free_len=0 ⇒ 行为里的"弹性输入"= 张紧器放出的余量（tendon_len），
            #   刚度取**张紧弹簧** k=50 N/m ⇒ f_in = 50 N/m × 0.040 m = 2.0 N = 预张力。
            #   （索本体的 EA/L=1.7e6 N/m 在这个行为里不适用：那样 2.5 mm 就产生 4 kN。）
            {"free_len": 0.0},
        ),
        function(
            "arm_bend_loss_run",
            MECH["bend_loss"],
            "arm_bend",
            ["seg_len", "wrap_angle", "friction_coef", "tendon_force"],
            ["bend_loss", "bend_angle"],
        ),
        function(
            "arm_joint_run",
            MECH["revolute"],
            "arm_joint",
            ["joint_angle", "joint_rate", "applied_torque", "inertia", "damping", "limit_low", "limit_high"],
            ["joint_angle", "joint_rate", "joint_torque", "at_limit"],
        ),
        function(
            # ★ 预算冻结通道：把每对上的 `<名>_in` 属性写进 `<名>` 变量 ⇒ 判据读得到。
            "freeze_budget",
            MECH["freeze"],
            "freeze",
            ["%s_in" % name for name in sorted(CRITERION_VARS)],
            sorted(CRITERION_VARS),
        ),
        function(
            "pad_contact_run",
            MECH["finger_pad"],
            "pad_contact",
            ["pad_gap", "pad_stiffness", "object_stiffness", "pad_friction_coef", "pad_slip"],
            ["pad_force", "pad_contact", "pad_slip", "pad_shear"],
            # 指垫的切向载荷与滑移速率：**常数参数**（框架当前没有"随时间变化的外部输入"的表达位 ⇒ 见台账 M1）
            {"tangential_load": 0.0, "slip_rate": 0.0},
        ),
    ]
    return functions


def build_criteria(p: dict) -> list:
    tg = p["targets"]

    def criterion(cid, impl, reads, window, agg, params):
        return {
            "id": cid,
            "impl": impl,
            "reads": [{"name": name, "mode": mode} for name, mode in reads],
            "window": window,
            "agg": agg,
            "params": params,
        }

    return [
        criterion(
            "fidelity_ok",
            MECH["fidelity_criterion"],
            [("angle_err_deg", "pair")],
            {"kind": "full"},
            "max",
            {"threshold": {"value": tg["fidelity_max_deg"], "dim": None}},
        ),
        criterion(
            "backlash_ok",
            MECH["range_criterion"],
            [("backlash_deg", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": tg["backlash_max_deg"], "dim": None},
            },
        ),
        criterion(
            "cable_loss_ok",
            MECH["range_criterion"],
            [("loss_frac", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": tg["cable_loss_max_frac"], "dim": None},
            },
        ),
        criterion(
            "tension_variation_ok",
            MECH["range_criterion"],
            [("tension_var", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": -tg["tension_variation_max_frac"], "dim": None},
                "max": {"value": tg["tension_variation_max_frac"], "dim": None},
            },
        ),
        criterion(
            "assist_gain_ok",
            MECH["ratio_criterion"],
            [("assist_gain", "pair")],
            {"kind": "full"},
            "max",
            {"threshold": {"value": tg["assist_gain_min"], "dim": None}},
        ),
        criterion(
            "tip_force_ok",
            MECH["range_criterion"],
            [("tip_force_N", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": 1000.0, "dim": None},
            },
        ),
        criterion(
            "energy_ok",
            MECH["range_criterion"],
            [("energy_J", "pair")],
            {"kind": "full"},
            "max",
            {
                "min": {"value": 0.0, "dim": None},
                "max": {"value": tg["energy_max_J"], "dim": None},
            },
        ),
    ]


def build_settings(p: dict) -> dict:
    return {
        "frame": {"name": "telehand", "units": {"length": "m"}},
        "env_assumptions": [{"id": "inertial"}],
        "step_requests": [
            {
                "from": 0.0,
                "to": 1.0,
                "max_step": 0.001,
                "reason": "准静态预算空间：一步走完一整条力学链；步长由判据的窗口口径反推",
            }
        ],
        "budget": {"max_steps": 20000, "max_substeps": 200000},
        "record_policy": {"mode": "full", "block_size": 16},
        "read_ledger": {"max_entries": 32},
        "seed": 20261123,
        "parallel": {"units": 1},
    }


# ---------------------------------------------------------------------------
# 组装
# ---------------------------------------------------------------------------


def build_space(p: dict, frozen: dict) -> dict:
    members = build_members(p)
    # 哪些量在**成员级**有声明（属性或成员变量）⇒ 只有它们才能作为"成员级副本"进读集
    member_level_names = set()
    for m in members:
        for a in m.get("attributes", []) or []:
            member_level_names.add(a["name"])
        for vname, vdecl in (m.get("vars") or {}).items():
            owner = vdecl.get("owner") or {}
            if not owner.get("pair"):
                member_level_names.add(vname)
    pairs = build_pairs(p, frozen)
    by_id = {m["id"]: m for m in members}

    # 对级属性（顶层 `attributes`）+ 成员级副本（取哪一侧都对）
    attributes = []
    # —— 对 ↔ 成员 的一一匹配（每个对选一个"只属于它"的成员来承载对级变量）——
    #   规则:同名对级变量必须落在**不同成员**上（一个成员的 vars 按量名索引 ⇒ 同名会互相覆盖）。
    claim = {}
    for sp in pairs:
        for m in (sp["a"], sp["b"]):
            claim[m] = claim.get(m, 0) + 1
    holder_of = {}
    used = set()
    for sp in sorted(pairs, key=lambda x: (min(claim[x["a"]], claim[x["b"]]), x["id"])):
        for cand in sorted([sp["a"], sp["b"]], key=lambda m: (claim[m], m)):
            if cand not in used:
                used.add(cand)
                holder_of[sp["id"]] = cand
                break
        else:
            holder_of[sp["id"]] = sp["b"]

    for sp in pairs:
        a, b = sorted([sp["a"], sp["b"]])
        for name, (value, dim) in sp["params"].items():
            attributes.append(
                {
                    "name": name,
                    "owner": {"pair": [a, b], "id": sp["id"]},
                    "dim": dim,
                    "value": value,
                    "source": SRC,
                }
            )
            for mid in (a, b):
                entry = by_id[mid]["attrs"].get(name)
                if entry is None:
                    by_id[mid]["attrs"][name] = {
                        "dim": dim,
                        "value": value,
                        "source": SRC,
                    }
                else:
                    entry["value"] = value
        # `pair_role` 只作为对级属性（作用域谓词读它）
        attributes.append(
            {
                "name": "pair_role",
                "owner": {"pair": [a, b], "id": sp["id"]},
                "dim": None,
                "value": sp["role"],
                "source": SRC,
            }
        )
        # ★ 对级变量挂到**每对独有**的成员上（归属键 = 成员对）。
        #   踩过的坑：挂到"第一个成员"时，5 个离合对都挂到 `clutch` 成员上，
        #   而一个成员的 vars 是"按量名索引"的 ⇒ 同名变量互相覆盖 ⇒
        #   内核报 QUANTITY_NOT_OWNED（实测）。
        #   规则：**同名对级变量必须落在不同成员上**（否则后写的覆盖先写的）。
        primary = by_id[holder_of[sp["id"]]]
        for name, (dim, initial) in sp["vars"].items():
            primary["vars"][name] = {
                "dim": dim,
                "value": initial,
                "owner": {"pair": [a, b], "id": sp["id"]},
            }

    pair_attrs = {sp["id"]: set(sp["params"].keys()) for sp in pairs}
    return {
        "members": members,
        "functions": build_functions(pairs, member_level_names),
        "attributes": attributes,
        "criteria": build_criteria(p),
        "settings": build_settings(p),
        "_pair_attrs": pair_attrs,
    }


# 冻结值 → 可覆盖属性的**改名表**（装载期覆盖只能改属性，见 ADR/实测报错）
FROZEN_TO_ATTR = {
    "bend_angle_deg": "wrap_angle",     # 弯折角由 arm_bend 对的 wrap_angle 承载
    "shaft_torque": "shaft_torque_in",  # master_drive 对上是输入侧扭矩
}


def build_variants(p: dict, pair_attrs: dict = None) -> dict:
    """变体文件 = 情景覆盖（参数真源路径）+ **冻结值**（算出来的预算结论）。

    ★ 冻结值只能落在**属性**上（实测:"覆盖只能改属性值:… 是成员变量"）：
      判据输入是成员变量 ⇒ 覆盖写到 `<名>_in` 属性，由 `mech.freeze@1.0` 在运行期搬进变量。
    ★ 只写该对**确实声明了**的属性 ⇒ 否则内核报"没有这个量"。
    """
    out = {}
    index = {}
    for vid, spec in budget.VARIANTS.items():
        overlay = {}
        note = ""
        for key, value in spec.items():
            if key == "_note":
                note = value
                continue
            if key.startswith("scenario."):
                # 情景条件 ⇒ 成员属性覆盖（合法键格式）
                name = key.split(".", 1)[1]
                if isinstance(value, bool):
                    value = 1.0 if value else 0.0  # 属性是数值型（实测：布尔覆盖类型不相容）
                overlay["%s@member:scenario_cond" % name] = value
                continue
            overlay[key] = value
        frozen = budget.frozen_values(p, vid)
        for pid, quantities in frozen.items():
            declared = (pair_attrs or {}).get(pid)
            for name, value in quantities.items():
                target = "%s_in" % name if name in CRITERION_VARS else FROZEN_TO_ATTR.get(name, name)
                if declared is not None and target not in declared:
                    continue  # 该对没有这个属性 ⇒ 跳过（不写非法覆盖）
                overlay["%s@pair:%s" % (target, pid)] = value
        overlay = dict(sorted(overlay.items()))
        overlay["_note"] = note
        out[vid] = overlay
        index[vid] = note
    return out, index


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查一致,不写文件")
    args = ap.parse_args()

    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        p = json.load(fh)

    # 基线冻结值 = 变体 A
    frozen_a = budget.frozen_values(p, "A-baseline")
    space = build_space(p, frozen_a)
    pair_attrs = space.pop("_pair_attrs")
    variants, index = build_variants(p, pair_attrs)

    os.makedirs(SPACE_DIR, exist_ok=True)
    os.makedirs(VAR_DIR, exist_ok=True)

    space_path = os.path.join(SPACE_DIR, "telehand.json")
    space_text = json.dumps(space, ensure_ascii=False, indent=1) + "\n"

    targets = {space_path: space_text}
    for vid, overlay in variants.items():
        path = os.path.join(VAR_DIR, vid + ".json")
        targets[path] = json.dumps(overlay, ensure_ascii=False, indent=1) + "\n"
    index_path = os.path.join(VAR_DIR, "index.json")
    targets[index_path] = json.dumps(index, ensure_ascii=False, indent=1) + "\n"

    diffs = []
    for path, text in targets.items():
        if args.check:
            old = ""
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as fh:
                    old = fh.read()
            if old != text:
                diffs.append(os.path.relpath(path, APP))
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)

    if args.check:
        if diffs:
            print("不一致:" + ", ".join(diffs))
            return 1
        print("一致 ✓")
        return 0
    print(
        "生成 %d 个文件(空间定义 + %d 个变体 + 索引);成员 %d · 函数 %d · 判据 %d · 对级属性 %d"
        % (
            len(targets),
            len(variants),
            len(space["members"]),
            len(space["functions"]),
            len(space["criteria"]),
            len(space["attributes"]),
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
