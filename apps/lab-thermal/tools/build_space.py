#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lab-thermal —— 空间定义与变体的**生成器**(参数真源 ⇒ 空间定义)。

> **一句话**：`catalog/params.json` 是唯一真源;本脚本把它**生成**成
> `space/lab-thermal.json`(空间定义)+ `variants/*.json`(6 个变体的装载期覆盖)+
> `variants/index.json`。派生量(逐条风道的发热、台面负载、排风需求)的**规则**
> 只在 `tools/budget.py` 里有一份 ⇒ 本脚本 `import budget` 调用它(算式只有一份)。

## 框架约定(照抄仓库既有做法,见 `apps/telehand` / `apps/laser-engraver`)
> · **属性 = 装配与选型**(不变的),**变量 = 状态**(会变的);一行覆盖 = 换一套工况。
> · **每个真实零件 = 一个成员**;跨成员的影响挂在**成员对**上。
> · **归属键**只有两种:成员级 `owner.member` / 成员对级 `owner.pair`。
> · **量纲**:`m / K / W / Pa / m^3/s / m/s / N`;无量纲的量写 `dim: null`。

## 行为库(全部是**已有资产**,零新增夹具、零内核改动)
> | 库条目 | 作用域 | 本场景用它做什么 |
> |---|---|---|
> | `conf.fan_curve@1.0` | 成员 | 风扇转速 ⇒ 风量/压升 |
> | `conf.channel@1.0` | 成员对 | 风道:压差 ⇒ 流量 |
> | `conf.air_flow@1.0` | 成员对 | 一维平流:风速 + 温升 |
> | `conf.fan_force@1.0` | 成员对 | 抽风力:局部风速 ⇒ 叶片受力 |
> | `conf.cross_heat@1.0` | 成员对 | 邻座互热(**装载期声明的关系对**) |
> | `conf.formula@1.0` | 成员对 | 声明式公式(带量纲):功率余量 / 探头偏差 / 排风裕度 |
> | `conf.criterion@1.0` | 判据 | 上限(值 ≤ 阈值) |
> | `conf.min_criterion@1.0` | 判据 | 下限(值 ≥ 阈值) |
>
> ★ **作用域谓词用"专属角色量"**:`path_role` / `duct_role` / `nbr_role` /
> `sense_role` / `power_role` / `exh_role` —— 每个行为读**自己的**角色量
> ⇒ 同层行为的读写集不相交(框架规矩:同层读写集相交 ⇒ `LAYER_CONFLICT`)。

用法:
    python3 tools/build_space.py            # 生成 space/ 与 variants/
    python3 tools/build_space.py --check    # 只检查是否与现有文件一致(不写)
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import budget  # 同一目录下 —— 派生规则与算式只有一份(真源唯一)

SPACE_DIR = os.path.join(APP, "space")
VAR_DIR = os.path.join(APP, "variants")
PARAMS_PATH = os.path.join(APP, "catalog", "params.json")

SRC = {"id": "lab-thermal.scenario", "version": "1.0"}

def _member_asset_map():
    """member_id → assets/meshes/<part_id>.mesh.json(经 catalog/visual-map.json 的 part→member 映射)。
    ★ 资产文件名用 part_id,成员名用 member_id ⇒ 必须经视觉绑定表换算(不猜、不发明映射)。"""
    import os as _os
    app_dir = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    vm_path = _os.path.join(app_dir, "catalog", "visual-map.json")
    out = {}
    try:
        with open(vm_path, encoding="utf-8") as fh:
            vm = json.load(fh)
    except Exception:
        return out
    for part in vm.get("parts", []):
        mid = part.get("member_id")
        pid = part.get("part_id")
        if not mid or not pid or mid in out:
            continue
        rel = f"assets/meshes/{pid}.mesh.json"
        if _os.path.isfile(_os.path.join(app_dir, rel)):
            out[mid] = rel
    return out


_ASSET_MESH = _member_asset_map()


def _member_placement_map():
    """member_id → {parent, frame, offset} —— **挂接树真源 = `catalog/params.json` 的 `mounting` 段**。

    ★ **为什么放参数真源而不是 visual-map**:visual-map 的 `parts[].offset` 是**绝对位置**
      (相对机架),而 `placement.offset` 是**相对父件**的偏移 ⇒ 两者只在"父就是机架"时相等
      ⇒ 实测 `sensor_0x` 在投影侧是**挂在 `dev_0x` 上**的 ⇒ 用 visual-map 会算错(4 件位置会漂)。
    ★ **为什么必须有它**:lab 的空间定义**原先一个成员都没有 `placement`**
      ⇒ 挂接树成了 15 个独立根 ⇒ `step_assembly` 拒绝(「挂接树必须单根」)
      ⇒ **m5-check 的装配步骤整体失败** ⇒ `assembly-tree.step` 一直是旧产物
      ⇒ 外部解析器门禁拿旧产物对账 ⇒ 报「装配树缺失」(实为**产物陈旧**)。
    ★ 这份数据 2026-12-16 从**空间定义的历史版本**恢复(生成器曾把 placement 整段丢掉)。
    """
    try:
        params = json.load(open(PARAMS_PATH, encoding="utf-8"))
    except Exception:
        return {}
    mounting = (params.get("mounting") or {}).get("members") or {}
    out = {}
    for mid, v in mounting.items():
        if isinstance(v, dict) and v.get("parent") and isinstance(v.get("offset"), (list, tuple)):
            out[mid] = {"parent": v["parent"], "frame": v.get("frame", "base"),
                        "offset": [float(x) for x in v["offset"]]}
    return out


_PLACEMENT = _member_placement_map()



def conf(name: str, version: str = "1.0") -> dict:
    return {"id": name, "version": version}


def q(name: str, mode: str) -> dict:
    return {"name": name, "mode": mode}


def eq_pair(name: str, value: str) -> dict:
    return {"op": "eq", "read": {"name": name, "mode": "pair"}, "value": value}


# ---------------------------------------------------------------------------
# 成员(每个真实零件 = 一个成员)
# ---------------------------------------------------------------------------


def build_members(p: dict) -> list:
    rack = p["bench"]["rack"]
    duct = p["air"]["duct"]
    members = []

    def member(mid, groups, attrs, variables=None):
        out = {}
        for name, (value, dim) in attrs.items():
            out[name] = {"dim": dim, "value": value, "source": SRC}
        # 逐实体绑定(spec f-assembly-spec §6):mapping = geom_shape 的封闭族(box 兜底)
        if "geom_shape" in out:
            out["geometry.mapping"] = {
                "dim": None, "value": out["geom_shape"]["value"], "source": SRC,
            }

            # ★ P8-A:资产层绑定 —— **几何的唯一真源在资产层**(渲染读 assets/meshes/*.mesh.json,
            #   CAD 投影读同一份 ⇒ 同源可对账)。有同名资产才绑;没有 ⇒ 保留原 mapping(包络/CSG)兜底。
            _rel = _ASSET_MESH.get(mid)
            if _rel:
                out["geometry.asset_mesh"] = {"dim": None, "value": _rel, "source": SRC}
                out["geometry.mapping"] = {"dim": None, "value": "asset-mesh", "source": SRC}
        # ★ **挂接树**(与 telehand/laser 同构):成员相对**根(机架)**的位置
        #   ⇒ 没有它 ⇒ 挂接树多根 ⇒ 装配步骤整体失败(见 _member_placement_map 的说明)
        _pl = _PLACEMENT.get(mid)
        if _pl:
            out["geometry.placement"] = {"dim": None, "value": _pl, "source": SRC}
        vars_out = {}
        for name, (dim, value) in (variables or {}).items():
            vars_out[name] = {"dim": dim, "value": value}
        members.append(
            {
                "id": mid,
                "pose": {"position": [0.0, 0.0, 0.0]},
                "env_accept": ["inertial"],
                "groups": groups,
                "vars": vars_out,
                "attrs": out,
            }
        )
        return members[-1]

    # 机架(实验台本体)
    member(
        "rack_01",
        ["rack", "support"],
        {
            "part_role": ("rack", None),
            "geom_shape": ("box", None),
            "geom_size_x": (rack["size_x"], "m"),
            "geom_size_y": (rack["size_y"], "m"),
            "geom_size_z": (rack["size_z"], "m"),
            "max_load_kg": (rack["max_load_kg"], "kg"),
        },
    )
    # 配电(台面回路)
    member(
        "power_01",
        ["power"],
        {
            "part_role": ("power", None),
            "ups_rating": ("2kVA", None),
            "geom_shape": ("box", None),
            "geom_size_x": (0.2, "m"),
            "geom_size_y": (0.15, "m"),
            "geom_size_z": (0.3, "m"),
        },
    )
    # 循环风扇
    member(
        "fan_01",
        ["fan", "air"],
        {
            "part_role": ("fan", None),
            "rpm": (p["air"]["fan"]["rpm"], "s^-1"),
            "power_draw": (p["air"]["fan"]["power_draw"], "W"),
            "geom_shape": ("box", None),
            "geom_size_x": (0.08, "m"),
            "geom_size_y": (0.08, "m"),
            "geom_size_z": (0.08, "m"),
        },
        {"fan_flow": ("m^3/s", 0.0), "fan_dp": ("Pa", 0.0)},
    )
    # 排风机(排风口的风源)
    member(
        "exhaust_fan_01",
        ["fan", "exhaust"],
        {
            "part_role": ("fan", None),
            "rpm": (p["air"]["exhaust"]["rpm"], "s^-1"),
            "power_draw": (p["air"]["exhaust"]["power_draw"], "W"),
            "geom_shape": ("box", None),
            "geom_size_x": (0.12, "m"),
            "geom_size_y": (0.12, "m"),
            "geom_size_z": (0.12, "m"),
        },
        {"fan_flow": ("m^3/s", 0.0), "fan_dp": ("Pa", 0.0)},
    )
    # 加热源 / 冷却源
    member(
        "heater_01",
        ["source"],
        {
            "part_role": ("heater", None),
            "heat_power": (p["sources"]["heater"]["heat_power"], "W"),
            "power_draw": (p["sources"]["heater"]["power_draw"], "W"),
            "geom_shape": ("box", None),
            "geom_size_x": (0.08, "m"),
            "geom_size_y": (0.08, "m"),
            "geom_size_z": (0.06, "m"),
        },
    )
    member(
        "chiller_01",
        ["source"],
        {
            "part_role": ("chiller", None),
            "cool_power": (p["sources"]["chiller"]["cool_power"], "W"),
            "power_draw": (p["sources"]["chiller"]["power_draw"], "W"),
            "geom_shape": ("box", None),
            "geom_size_x": (0.09, "m"),
            "geom_size_y": (0.09, "m"),
            "geom_size_z": (0.07, "m"),
        },
    )
    # 设备列 + 各自的温度传感器
    for dev in p["devices"]:
        n = dev["id"].split("_")[-1]
        member(
            dev["id"],
            ["device"],
            {
                "part_role": ("core", None),
                "core_temp": (dev["core_temp"], "K"),
                "power_draw": (dev["power_draw"], "W"),
                "device_role": (dev["role"], None),
                "geom_shape": ("box", None),
                "geom_size_x": (dev["size_x"], "m"),
                "geom_size_y": (dev["size_y"], "m"),
                "geom_size_z": (dev["size_z"], "m"),
            },
        )
        member(
            "sensor_%s" % n,
            ["sensor"],
            {
                "part_role": ("sensor", None),
                "sensor_bias": (dev["sensor_bias"], "K"),
                "geom_shape": ("box", None),
                "geom_size_x": (0.02, "m"),
                "geom_size_y": (0.02, "m"),
                "geom_size_z": (0.03, "m"),
            },
        )
    # 相机(SP-43:相机是成员;★ 只带**渲染向**参数 —— 本场景没有任何物理函数读它,
    #   不存在 visual-binding-spec §2.2 的 cam_sigma 类物理向参数 ⇒ 无重复声明风险)
    member(
        "camera",
        ["camera", "sensor"],
        {
            "part_role": ("camera", None),
            "resolution_x_px": (1600.0, None),
            "resolution_y_px": (1200.0, None),
            "pixel_size_um": (2.2, None),
            "lens_focal_len": (0.012, "m"),
            "work_distance": (1.5, "m"),
            "geom_shape": ("box", None),
            "geom_size_x": (0.04, "m"),
            "geom_size_y": (0.03, "m"),
            "geom_size_z": (0.02, "m"),
            "geom_note": ("相机本体 40×30×20 mm(工程估算);焦距 12 mm、工作距离 1.5 m(观察实验台全景);与行程无关。", None),
        },
    )
    return members


# ---------------------------------------------------------------------------
# 成员对(每条行为的作用对象)+ 对级属性 / 对级变量
# ---------------------------------------------------------------------------


def build_pairs(p: dict, d: dict) -> list:
    """返回成员对规格。`params` = 对级属性(只读),`vars` = 对级变量(可写)。"""
    duct = p["air"]["duct"]
    pairs = []

    def pair(pid, a, b, role, params, variables):
        a, b = sorted([a, b])
        pairs.append({"id": pid, "a": a, "b": b, "role": role,
                      "params": params, "vars": variables})

    # ① 循环风道:风扇 → 每台设备
    for dev in p["devices"]:
        n = dev["id"].split("_")[-1]
        row = d["ducts"][dev["id"]]
        pair(
            "duct_%s" % n,
            dev["id"],
            "fan_01",
            "duct",
            {
                "path_role": ("path", None),
                "duct_role": ("duct", None),
                "channel_R": (duct["channel_R"], "Pa*s/m^3"),
                "path_area": (duct["path_area"], "m^2"),
                "path_length": (duct["path_length"], "m"),
                "air_dt": (duct["air_dt"], "s"),
                "core_heat": (row["core_heat"], "W"),
                "rho": (duct["rho"], "kg/m^3"),
                "cp": (duct["cp"], "J/(kg*K)"),
                "cd": (duct["cd"], None),
                "blade_area": (duct["blade_area"], "m^2"),
            },
            {
                "path_dp": ("Pa", 0.0),
                "path_flow": ("m^3/s", 0.0),
                "v": ("m/s", 0.0),
                "temp_rise": ("K", 0.0),
                "blade_load": ("N", 0.0),
            },
        )

    # ② 排风管路:排风机 → 台面(排风口)
    pair(
        "exh_01",
        "exhaust_fan_01",
        "rack_01",
        "exhaust",
        {
            "path_role": ("path", None),
            "exh_role": ("exhaust", None),
            "channel_R": (p["air"]["exhaust"]["channel_R"], "Pa*s/m^3"),
            "exh_flow_need": (d["exhaust"]["need"], "m^3/s"),
        },
        {
            "path_dp": ("Pa", 0.0),
            "path_flow": ("m^3/s", 0.0),
            "exhaust_margin": ("m^3/s", 0.0),
        },
    )

    # ③ 邻座关系对(互热)—— ★ **装载期就要声明**(conf.cross_heat 的前提)
    devices = p["devices"]
    for index, row in enumerate(d["neighbors"], start=1):
        pair(
            "nbr_%02d" % index,
            row["a"],
            row["b"],
            "neighbor",
            {
                "nbr_role": ("neighbor", None),
                "coupling": (row["coupling"], None),
            },
            {
                "cross_heat": ("W", 0.0),
                "cross_heat_total": ("W", 0.0),
            },
        )

    # ④ 测温对:设备 ↔ 温度传感器
    for row in d["sensors"]:
        n = row["device"].split("_")[-1]
        pair(
            "sense_%s" % n,
            row["device"],
            "sensor_%s" % n,
            "sensor",
            {
                "sense_role": ("sensor", None),
                "reading_a": (row["reading_a"], "K"),
                "reading_b": (row["reading_b"], "K"),
            },
            {
                "sensor_deviation": ("K", 0.0),
            },
        )

    # ⑤ 配电回路:配电 ↔ 机架
    pair(
        "branch_01",
        "power_01",
        "rack_01",
        "power",
        {
            "power_role": ("power", None),
            "branch_capacity": (p["power"]["capacity"], "W"),
            "branch_load": (d["branch_load"], "W"),
            "diversity": (p["power"]["diversity"], None),
        },
        {
            "power_headroom": ("W", 0.0),
        },
    )
    return pairs


# ---------------------------------------------------------------------------
# 函数(8 条:5 条库行为 + 3 条声明式公式)
# ---------------------------------------------------------------------------


def build_functions(pairs: list, p: dict) -> list:
    def function(fid, impl, scope, reads, writes, params=None, step_req=None):
        out = {
            "id": fid,
            "impl": impl,
            "scope": scope,
            "reads": reads,
            "writes": writes,
            "time_scope": "always",
            "failure_policy": "abort",
        }
        if params is not None:
            out["params"] = params
        if step_req is not None:
            out["step_req"] = step_req
        return out

    return [
        function(
            "fan_curve",
            conf("conf.fan_curve"),
            {"kind": "member", "predicate": {"op": "in_group", "group": "fan"}},
            [q("rpm", "member")],
            [q("fan_flow", "member"), q("fan_dp", "member")],
        ),
        function(
            "channel",
            conf("conf.channel"),
            {"kind": "pair", "predicate": eq_pair("path_role", "path")},
            [q("fan_dp", "member"), q("part_role", "member"),
             q("channel_R", "pair"), q("path_role", "pair")],
            [q("path_dp", "pair"), q("path_flow", "pair")],
        ),
        function(
            "air_flow",
            conf("conf.air_flow"),
            {"kind": "pair", "predicate": eq_pair("duct_role", "duct")},
            [q("path_flow", "pair"), q("v", "pair"), q("temp_rise", "pair"),
             q("air_dt", "pair"), q("path_length", "pair"), q("path_area", "pair"),
             q("core_heat", "pair"), q("rho", "pair"), q("cp", "pair"),
             q("duct_role", "pair")],
            [q("v", "pair"), q("temp_rise", "pair")],
            step_req={
                "from": 0.0,
                "to": 1.0,
                "max_step": p["air"]["duct"]["air_dt"],
                "reason": "一维平流按 air_dt(0.01 s)做子步 ⇒ 一次宏步 10 个子步",
            },
        ),
        function(
            "fan_force",
            conf("conf.fan_force"),
            {"kind": "pair", "predicate": eq_pair("duct_role", "duct")},
            [q("v", "pair"), q("cd", "pair"), q("rho", "pair"),
             q("blade_area", "pair"), q("duct_role", "pair")],
            [q("blade_load", "pair")],
        ),
        function(
            "cross_heat",
            conf("conf.cross_heat"),
            {"kind": "pair", "predicate": eq_pair("nbr_role", "neighbor")},
            [q("core_temp", "member"), q("coupling", "pair"),
             q("cross_heat_total", "pair"), q("nbr_role", "pair")],
            [q("cross_heat", "pair"), q("cross_heat_total", "pair")],
        ),
        function(
            "exhaust_margin",
            conf("conf.formula"),
            {"kind": "pair", "predicate": eq_pair("exh_role", "exhaust")},
            [q("path_dp", "pair"), q("channel_R", "pair"), q("exh_flow_need", "pair"),
             q("exh_role", "pair")],
            [q("exhaust_margin", "pair")],
            params={
                "formula": "dp / R - need",
                "inputs": {
                    "dp": {"quantity": "path_dp", "mode": "pair", "dim": "Pa"},
                    "R": {"quantity": "channel_R", "mode": "pair", "dim": "Pa*s/m^3"},
                    "need": {"quantity": "exh_flow_need", "mode": "pair", "dim": "m^3/s"},
                },
                "output": {"quantity": "exhaust_margin", "mode": "pair", "dim": "m^3/s"},
            },
        ),
        function(
            "sensor_deviation",
            conf("conf.formula"),
            {"kind": "pair", "predicate": eq_pair("sense_role", "sensor")},
            [q("reading_a", "pair"), q("reading_b", "pair"), q("sense_role", "pair")],
            [q("sensor_deviation", "pair")],
            params={
                "formula": "abs(ra - rb)",
                "inputs": {
                    "ra": {"quantity": "reading_a", "mode": "pair", "dim": "K"},
                    "rb": {"quantity": "reading_b", "mode": "pair", "dim": "K"},
                },
                "output": {"quantity": "sensor_deviation", "mode": "pair", "dim": "K"},
            },
        ),
        function(
            "power_headroom",
            conf("conf.formula"),
            {"kind": "pair", "predicate": eq_pair("power_role", "power")},
            [q("branch_capacity", "pair"), q("branch_load", "pair"),
             q("diversity", "pair"), q("power_role", "pair")],
            [q("power_headroom", "pair")],
            params={
                "formula": "cap * diver - load",
                "inputs": {
                    "cap": {"quantity": "branch_capacity", "mode": "pair", "dim": "W"},
                    "diver": {"quantity": "diversity", "mode": "pair", "dim": "1"},
                    "load": {"quantity": "branch_load", "mode": "pair", "dim": "W"},
                },
                "output": {"quantity": "power_headroom", "mode": "pair", "dim": "W"},
            },
        ),
    ]


# ---------------------------------------------------------------------------
# 判据(6 条)
# ---------------------------------------------------------------------------


def build_criteria(p: dict) -> list:
    tg = p["targets"]

    def criterion(cid, impl, reads, threshold_value, threshold_dim, note):
        return {
            "id": cid,
            "impl": impl,
            "reads": [q(name, mode) for name, mode in reads],
            "window": {"kind": "final"},
            "agg": "last",
            "params": {"threshold": {"value": threshold_value, "dim": threshold_dim}},
            "note": note,
        }

    return [
        criterion(
            "local_temp_rise_ok",
            conf("conf.criterion"),
            [("temp_rise", "pair")],
            tg["local_temp_rise_max_K"],
            "K",
            "局地温升上限:设备风道里 1 s 的空气温升 ≤ 限值",
        ),
        criterion(
            "cross_heat_ok",
            conf("conf.criterion"),
            [("cross_heat", "pair")],
            tg["cross_heat_max_W"],
            "W",
            "设备间互热裕度:邻座耦合热流 ≤ 限值",
        ),
        criterion(
            "power_headroom_ok",
            conf("conf.min_criterion"),
            [("power_headroom", "pair")],
            tg["power_headroom_min_W"],
            "W",
            "功率余量:台面回路余量 ≥ 0(含同时系数)",
        ),
        criterion(
            "exhaust_margin_ok",
            conf("conf.min_criterion"),
            [("exhaust_margin", "pair")],
            tg["exhaust_margin_min_m3s"],
            "m^3/s",
            "排风能力:排风风量 − 需求风量 ≥ 0",
        ),
        criterion(
            "sensor_agreement_ok",
            conf("conf.criterion"),
            [("sensor_deviation", "pair")],
            tg["sensor_deviation_max_K"],
            "K",
            "传感器一致性:探头示值与被测面温度之差 ≤ 容差",
        ),
        criterion(
            "blade_load_ok",
            conf("conf.criterion"),
            [("blade_load", "pair")],
            tg["blade_load_max_N"],
            "N",
            "风扇叶片受力上限(抽风力)",
        ),
    ]


def build_settings(p: dict) -> dict:
    run = p["run"]
    return {
        "frame": {
            "name": "lab_thermal_bench",
            "units": {"length": "m", "time": "s", "temperature": "K", "power": "W"},
        },
        "env_assumptions": [{"id": "inertial", "description": "牛顿惯性系"}],
        "step_requests": [
            {
                "from": 0.0,
                "to": run["total_time_s"],
                "max_step": run["macro_dt"],
                "reason": "台面工况的时间轴:1 s(10 个宏步 × 0.1 s)",
            }
        ],
        "budget": {"max_steps": run["steps"], "max_substeps": 100},
        "record_policy": {"mode": "full", "block_size": 16},
        "read_ledger": {"max_entries": 32},
        "seed": 20261124,
        "parallel": {"units": 1},
    }


# ---------------------------------------------------------------------------
# 组装
# ---------------------------------------------------------------------------


def assign_holders(pairs: list) -> dict:
    """逐**量名**给成员对分配宿主成员。

    ★ 为什么要逐量名:一个成员的 `vars` 是**按量名索引**的 ⇒
    两个成员对如果把**同名**变量挂在**同一个成员**上,后者会覆盖前者
    ⇒ 前者那个对就"没有这个量" ⇒ 内核报 `QUANTITY_NOT_OWNED`(实测)。
    ⇒ 规则:**同名的一组对,宿主必须互不相同**(宿主取自该对的两个成员)。
    """
    taken: dict = {}
    holder: dict = {}
    for sp in sorted(pairs, key=lambda x: x["id"]):
        for name in sp["vars"]:
            used = taken.setdefault(name, set())
            for cand in sorted([sp["a"], sp["b"]]):
                if cand not in used:
                    used.add(cand)
                    holder[(sp["id"], name)] = cand
                    break
            else:
                raise SystemExit(
                    "成员对 %s 的量 %s 没有可用宿主成员(同名变量必须落在不同成员上)"
                    % (sp["id"], name)
                )
    return holder


def build_space(p: dict, d: dict) -> dict:
    members = build_members(p)
    pairs = build_pairs(p, d)
    by_id = {m["id"]: m for m in members}

    # —— 对级变量挂到**每对独有**的成员上(归属键 = 成员对)。
    #   规则:**同名对级变量必须落在不同成员上**(一个成员的 vars 按量名索引 ⇒ 同名会互相覆盖
    #   ⇒ 后面写的覆盖先写的 ⇒ 内核报 `QUANTITY_NOT_OWNED`)。
    #   ⇒ 逐个**量名**分配宿主:同名的一组对,各自挑一个还没被这个量名占用的成员。
    holder = assign_holders(pairs)

    attributes = []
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
        for name, (dim, initial) in sp["vars"].items():
            host = by_id[holder[(sp["id"], name)]]
            host["vars"][name] = {
                "dim": dim,
                "value": initial,
                "owner": {"pair": [a, b], "id": sp["id"]},
            }

    return {
        "members": members,
        "functions": build_functions(pairs, p),
        "attributes": attributes,
        "criteria": build_criteria(p),
        "settings": build_settings(p),
    }


# ---------------------------------------------------------------------------
# 变体(装载期属性覆盖)
# ---------------------------------------------------------------------------


def build_variants(p: dict, d_base: dict) -> dict:
    """变体文件 = 情景覆盖(参数真源路径)⇒ **属性覆盖**(装载期只能改属性)。"""
    out = {}
    index = {}
    for vid, spec in budget.VARIANTS.items():
        overlay = {}
        note = spec.get("_note", "")
        paths = {k: v for k, v in spec.items() if not k.startswith("_")}
        pv = budget.overlay_params(p, paths)
        d = budget.derive(pv)

        if pv["air"]["fan"]["rpm"] != p["air"]["fan"]["rpm"]:
            overlay["rpm@member:fan_01"] = pv["air"]["fan"]["rpm"]
        if pv["air"]["exhaust"]["rpm"] != p["air"]["exhaust"]["rpm"]:
            overlay["rpm@member:exhaust_fan_01"] = pv["air"]["exhaust"]["rpm"]

        base_devices = {dev["id"]: dev for dev in p["devices"]}
        for dev in pv["devices"]:
            n = dev["id"].split("_")[-1]
            base = base_devices[dev["id"]]
            if dev["power_draw"] != base["power_draw"]:
                overlay["power_draw@member:%s" % dev["id"]] = dev["power_draw"]
            if dev["sensor_bias"] != base["sensor_bias"]:
                row = next(r for r in d["sensors"] if r["device"] == dev["id"])
                overlay["reading_b@pair:sense_%s" % n] = row["reading_b"]

        for index_no, row in enumerate(d["neighbors"], start=1):
            base_row = d_base["neighbors"][index_no - 1]
            if row["coupling"] != base_row["coupling"]:
                overlay["coupling@pair:nbr_%02d" % index_no] = row["coupling"]

        for dev in pv["devices"]:
            n = dev["id"].split("_")[-1]
            if d["ducts"][dev["id"]]["core_heat"] != d_base["ducts"][dev["id"]]["core_heat"]:
                overlay["core_heat@pair:duct_%s" % n] = d["ducts"][dev["id"]]["core_heat"]

        if d["branch_load"] != d_base["branch_load"]:
            overlay["branch_load@pair:branch_01"] = d["branch_load"]
        if d["exhaust"]["need"] != d_base["exhaust"]["need"]:
            overlay["exh_flow_need@pair:exh_01"] = d["exhaust"]["need"]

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

    d_base = budget.derive(p)
    space = build_space(p, d_base)
    variants, index = build_variants(p, d_base)

    os.makedirs(SPACE_DIR, exist_ok=True)
    os.makedirs(VAR_DIR, exist_ok=True)

    space_path = os.path.join(SPACE_DIR, "lab-thermal.json")
    # ★ 几何派生的**包围球**(局部系)注入 —— 由**网格真源**算 ⇒ 每次 build 都重算 ⇒ 不漂移;
    #   手写进 JSON 的 bounds 会被下一次 build 抹掉 ⇒ 而 `run.sh check` 要求逐字节一致 ⇒ 必须由生成链路产出。
    sys.path.insert(0, os.path.join(APP, "..", "..", "tools", "package"))
    import mesh_props_export as _mpe
    _mpe.inject_bounds(APP, space)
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
