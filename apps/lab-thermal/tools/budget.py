#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lab-thermal —— 外部算式(预算与判据期望值)。

> **一句话**：`catalog/params.json` 是唯一真源；本脚本把它**算**成
> ① 每个变体的工况(风量 · 温升 · 互热 · 功率 · 排风裕度 · 探头偏差)，
> ② 每条判据的**期望值 + 期望结论 + 期望裕度**，
> 写成 `run/out/budget-all.json` ⇒ 供 `run/run.sh` 与**内核实跑**逐条对照。

## 纪律(框架既有,不新增)
1. **真源唯一**：数值只在 `catalog/params.json`;本脚本只读它。
2. **外部算式**：本脚本**不是**第二个内核实现 —— 它**不做时间步积分**、
     **不产出四槽判定记录**、**不写信封**;它只做**闭式算术**,
   给出"如果内核是对的,这些数应该长这样"。
   ★ 差别要说清楚:内核是**逐步松弛累加**(100 次子步),本脚本是**闭式**
   (v_N = v_∞·(1−(1−dt/L)^N);ΔT_N = N·dt·Q/(ρ·V̇·cp))
   ⇒ 两者**末位会有浮点差**(结合律)⇒ 对照用容差 1e-9,并把差值记账。
3. **每条结论配机检**：脚本打印命令 + 日期 + 数字;`tools/check_lab_thermal.sh` 复核。

## 库常量(抄录,出处见 params.json 的 provenance)
> `k_curve` / `k_fan` / `channel_R` / `air_dt` / `rho` / `cp` / `cd` / `blade_area`
> —— 全部抄自 `conformance/fixtures.md` §7(库行为 `conf.fan_curve` / `conf.channel` /
> `conf.air_flow` / `conf.fan_force` 的规格)。**改这些值 = 让外部算式与库脱节。**

## 用法
    python3 tools/budget.py                 # 全部变体 ⇒ run/out/budget-all.json + 打印
    python3 tools/budget.py --variant B-fan-low
    python3 tools/budget.py --json          # 只打 JSON
    python3 tools/budget.py --check         # 与已落盘的 budget-all.json 逐字节比对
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
OUT_DIR = os.path.join(APP, "run", "out")

# ★ 对照容差:内核逐步累加 vs 本脚本闭式 ⇒ 末位浮点差(结合律)· 不是模型差。
TOL = 1e-9

# ---------------------------------------------------------------------------
# 变体矩阵 —— **唯一出处**:预算器与空间定义生成器都读这一张表。
#   键 = `catalog/params.json` 的路径(`.` 分段;`devices.<id>.<字段>` 按 id 定位);
#   值 = 该变体的取值。生成器据此产出 `variants/*.json`(装载期属性覆盖)。
# ---------------------------------------------------------------------------
VARIANTS = {
    "A-baseline": {
        "_note": "基准:循环风扇 1800 rpm · 排风 1800 rpm · 设备节距 150 mm · 探头偏置在容差内 · 台面负载 1277 W",
    },
    "B-fan-low": {
        "_note": "循环风扇降到 720 rpm(12 1/s)⇒ 风量按 rpm² 掉到 1/6.25 ⇒ 局地温升放大 6.25 倍",
        "air.fan.rpm": 12.0,
    },
    "C-tight-spacing": {
        "_note": "设备节距 150→80 mm ⇒ 邻座耦合 0.35→0.90 ⇒ 邻座互热放大 2.57 倍",
        "neighbors.coupling": 0.9,
        "neighbors.pitch": 0.08,
    },
    "D-exhaust-off": {
        "_note": "排风机停转(rpm=0)⇒ 排风风量归零 ⇒ 排风能力判据不成立",
        "air.exhaust.rpm": 0.0,
    },
    "E-sensor-drift": {
        "_note": "dev_03 的测温探头偏置 0.05→1.40 K ⇒ 传感器一致性判据不成立",
        "devices.dev_03.sensor_bias": 1.4,
    },
    "F-overload": {
        "_note": "换一台 900 W 的大功率采集机(替换 250 W)⇒ 台面负载超回路 ⇒ 功率余量判据不成立",
        "devices.dev_03.power_draw": 900.0,
    },
}


# ---------------------------------------------------------------------------
# 读真源 / 叠变体
# ---------------------------------------------------------------------------


def load_params() -> dict:
    with open(PARAMS_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def variant_ids() -> list:
    return list(VARIANTS.keys())


def set_path(node, path: str, value) -> None:
    """按 `a.b.c` 路径写值;`devices.<id>.<字段>` 这一段按 **id** 定位列表元素。"""
    parts = path.split(".")
    cur = node
    for i, part in enumerate(parts[:-1]):
        if isinstance(cur, list):
            cur = next((item for item in cur if item.get("id") == part), None)
            if cur is None:
                raise KeyError("路径里的 id 不存在:%s" % path)
        else:
            if part not in cur:
                raise KeyError("路径不存在:%s" % path)
            cur = cur[part]
    last = parts[-1]
    if isinstance(cur, list):
        raise KeyError("最后一段不能是列表元素:%s" % path)
    cur[last] = value


def overlay_params(p: dict, overlay: dict) -> dict:
    """把变体的覆盖叠到真源上 ⇒ 得到"这个变体的参数集"。"""
    out = json.loads(json.dumps(p))
    for key, value in overlay.items():
        if key.startswith("_"):
            continue
        set_path(out, key, value)
    return out


# ---------------------------------------------------------------------------
# 派生量(**唯一的派生规则出处**:生成器与预算器都调它)
# ---------------------------------------------------------------------------


def derive(pv: dict) -> dict:
    """把参数真源派生成空间定义需要的**对级属性**。

    ★ 派生规则(逐条可复核):
      · `core_heat(duct_XX)` = 该设备功率 + 服务它的加热源发热 − 服务它的冷源制冷
        (一维平流夹具里 `core_heat` 是**对级属性** ⇒ 跨成员的加热/冷源只能折进去)
      · `branch_load` = Σ 设备功率 + 加热源 + 冷源 + 循环风扇 + 排风机(台面回路的全部电功率)
      · `exh_flow_need` = branch_load / (ρ·cp·ΔT_allow)(排风要带走台面的总发热)
      · `reading_b` = 该设备的额定工作温度 + 探头偏置(传感器的示值)
    """
    bench = pv["bench"]
    air = pv["air"]
    duct = air["duct"]
    devices = pv["devices"]
    src = pv["sources"]
    run = pv["run"]

    n_sub = run["steps"] * run["substeps_per_step"]

    def device(did):
        return next(d for d in devices if d["id"] == did)

    # —— 风道:风扇曲线 ⇒ 压升 ⇒ 风道流量 ——
    rpm = air["fan"]["rpm"]
    fan_dp = air["fan"]["k_fan"] * rpm * rpm
    fan_flow = air["fan"]["k_curve"] * rpm
    path_flow = fan_dp / duct["channel_R"]
    v_up = path_flow / duct["path_area"]
    relax = 1.0 - duct["air_dt"] / duct["path_length"]
    v_final = v_up * (1.0 - relax ** n_sub)

    # —— 逐条风道的发热与温升 ——
    ducts = {}
    for d in devices:
        heat = d["power_draw"]
        if src["heater"]["serves"] == d["id"]:
            heat += src["heater"]["heat_power"]
        if src["chiller"]["serves"] == d["id"]:
            heat -= src["chiller"]["cool_power"]
        rise = n_sub * duct["air_dt"] * heat / (duct["rho"] * path_flow * duct["cp"])
        ducts[d["id"]] = {
            "core_heat": heat,
            "temp_rise": rise,
            "blade_load": duct["cd"] * duct["rho"] * duct["blade_area"] * v_final * v_final,
            "v_final": v_final,
        }

    # —— 邻座互热 ——
    coupling = pv["neighbors"]["coupling"]
    neighbors = []
    for a, b in zip(devices, devices[1:]):
        neighbors.append(
            {
                "a": a["id"],
                "b": b["id"],
                "coupling": coupling,
                "cross_heat": coupling * abs(a["core_temp"] - b["core_temp"]),
            }
        )

    # —— 功率与排风 ——
    branch_load = (
        sum(d["power_draw"] for d in devices)
        + src["heater"]["power_draw"]
        + src["chiller"]["power_draw"]
        + air["fan"]["power_draw"]
        + air["exhaust"]["power_draw"]
    )
    power_headroom = pv["power"]["capacity"] * pv["power"]["diversity"] - branch_load

    ex_rpm = air["exhaust"]["rpm"]
    ex_dp = air["fan"]["k_fan"] * ex_rpm * ex_rpm
    ex_flow = ex_dp / air["exhaust"]["channel_R"]
    ex_need = branch_load / (duct["rho"] * duct["cp"] * pv["exhaust"]["dt_allow"])
    exhaust_margin = ex_flow - ex_need

    # —— 传感器一致性 ——
    sensors = []
    for d in devices:
        reading_a = d["core_temp"]
        reading_b = d["core_temp"] + d["sensor_bias"]
        sensors.append(
            {
                "device": d["id"],
                "reading_a": reading_a,
                "reading_b": reading_b,
                "deviation": abs(reading_a - reading_b),
            }
        )

    return {
        "n_substeps": n_sub,
        "fan": {"rpm": rpm, "fan_flow": fan_flow, "fan_dp": fan_dp, "path_flow": path_flow},
        "ducts": ducts,
        "neighbors": neighbors,
        "branch_load": branch_load,
        "power_headroom": power_headroom,
        "exhaust": {"rpm": ex_rpm, "path_dp": ex_dp, "path_flow": ex_flow,
                    "need": ex_need, "margin": exhaust_margin},
        "sensors": sensors,
        "ambient_temp": bench["ambient_temp"],
    }


# ---------------------------------------------------------------------------
# 期望的判据结论(闭式)
# ---------------------------------------------------------------------------


def judge(conclusion: str, value: float, threshold: float, unit: str, note: str,
          margin: float = None) -> dict:
    return {
        "conclusion": conclusion,
        "value": value,
        "threshold": threshold,
        "unit": unit,
        "margin": margin,
        "note": note,
    }


def expectations(pv: dict, vid: str) -> dict:
    """一个变体的**期望判据记录**(逐判据逐作用对象)。"""
    d = derive(pv)
    tg = pv["targets"]
    devices = pv["devices"]
    out = []

    for did, row in sorted(d["ducts"].items()):
        out.append(
            judge(
                "成立" if row["temp_rise"] <= tg["local_temp_rise_max_K"] else "不成立",
                row["temp_rise"], tg["local_temp_rise_max_K"], "K",
                "局地温升 %s 的风道里 %s s 的温升" % (did, pv["run"]["total_time_s"]),
                margin=tg["local_temp_rise_max_K"] - row["temp_rise"],
            )
        )
        out[-1]["criterion"] = "local_temp_rise_ok"
        out[-1]["target"] = "duct_%s" % did.split("_")[-1]

        out.append(
            judge(
                "成立" if row["blade_load"] <= tg["blade_load_max_N"] else "不成立",
                row["blade_load"], tg["blade_load_max_N"], "N",
                "风扇叶片受力(末态风速 %.4f m/s)" % row["v_final"],
                margin=tg["blade_load_max_N"] - row["blade_load"],
            )
        )
        out[-1]["criterion"] = "blade_load_ok"
        out[-1]["target"] = "duct_%s" % did.split("_")[-1]

    for index, row in enumerate(d["neighbors"], start=1):
        out.append(
            judge(
                "成立" if row["cross_heat"] <= tg["cross_heat_max_W"] else "不成立",
                row["cross_heat"], tg["cross_heat_max_W"], "W",
                "邻座互热 %s↔%s(耦合 %.3f)" % (row["a"], row["b"], row["coupling"]),
                margin=tg["cross_heat_max_W"] - row["cross_heat"],
            )
        )
        out[-1]["criterion"] = "cross_heat_ok"
        out[-1]["target"] = "nbr_%02d" % index

    out.append(
        judge(
            "成立" if d["power_headroom"] >= tg["power_headroom_min_W"] else "不成立",
            d["power_headroom"], tg["power_headroom_min_W"], "W",
            "台面回路余量(容量 × 同时系数 − 台面负载)",
            margin=d["power_headroom"] - tg["power_headroom_min_W"],
        )
    )
    out[-1]["criterion"] = "power_headroom_ok"
    out[-1]["target"] = "branch_01"

    out.append(
        judge(
            "成立" if d["exhaust"]["margin"] >= tg["exhaust_margin_min_m3s"] else "不成立",
            d["exhaust"]["margin"], tg["exhaust_margin_min_m3s"], "m^3/s",
            "排风裕度(排风量 %.4f − 需求 %.4f m^3/s)"
            % (d["exhaust"]["path_flow"], d["exhaust"]["need"]),
            margin=d["exhaust"]["margin"] - tg["exhaust_margin_min_m3s"],
        )
    )
    out[-1]["criterion"] = "exhaust_margin_ok"
    out[-1]["target"] = "exh_01"

    for row in d["sensors"]:
        out.append(
            judge(
                "成立" if row["deviation"] <= tg["sensor_deviation_max_K"] else "不成立",
                row["deviation"], tg["sensor_deviation_max_K"], "K",
                "探头示值 %.2f K vs 被测面 %.2f K" % (row["reading_b"], row["reading_a"]),
                margin=tg["sensor_deviation_max_K"] - row["deviation"],
            )
        )
        out[-1]["criterion"] = "sensor_agreement_ok"
        out[-1]["target"] = "sense_%s" % row["device"].split("_")[-1]

    counts = {"成立": 0, "不成立": 0, "判不了": 0}
    for row in out:
        counts[row["conclusion"]] = counts.get(row["conclusion"], 0) + 1
    counts["total"] = len(out)

    return {
        "note": VARIANTS[vid].get("_note", ""),
        "conditions": {
            "fan_rpm": d["fan"]["rpm"],
            "duct_path_flow": d["fan"]["path_flow"],
            "duct_v_final": d["ducts"][devices[0]["id"]]["v_final"],
            "max_temp_rise": max(r["temp_rise"] for r in d["ducts"].values()),
            "max_cross_heat": max(r["cross_heat"] for r in d["neighbors"]),
            "branch_load": d["branch_load"],
            "power_headroom": d["power_headroom"],
            "exhaust_flow": d["exhaust"]["path_flow"],
            "exhaust_need": d["exhaust"]["need"],
            "exhaust_margin": d["exhaust"]["margin"],
            "max_sensor_deviation": max(r["deviation"] for r in d["sensors"]),
            "substeps": d["n_substeps"],
        },
        "criteria": out,
        "summary": counts,
    }


def evaluate_all(p: dict) -> dict:
    results = {}
    for vid in variant_ids():
        overlay = {k: v for k, v in VARIANTS[vid].items() if not k.startswith("_")}
        pv = overlay_params(p, overlay)
        results[vid] = expectations(pv, vid)
    return results


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------


def fmt(v, spec="%.6g"):
    if v is None:
        return "—"
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return "inf" if v > 0 else "-inf"
    return spec % v


def print_report(results: dict) -> None:
    for vid, res in results.items():
        c = res["conditions"]
        print("=" * 96)
        print("变体 %s —— %s" % (vid, res["note"]))
        print(
            "  风扇 %.0f rpm ⇒ 风道流量 %.4f m³/s · 末态风速 %.4f m/s · 最大局地温升 %.4f K"
            % (c["fan_rpm"], c["duct_path_flow"], c["duct_v_final"], c["max_temp_rise"])
        )
        print(
            "  台面负载 %.1f W ⇒ 功率余量 %+.1f W · 排风 %.4f m³/s(需求 %.4f)⇒ 裕度 %+.4f m³/s · 探头最大偏差 %.3f K"
            % (c["branch_load"], c["power_headroom"], c["exhaust_flow"], c["exhaust_need"],
               c["exhaust_margin"], c["max_sensor_deviation"])
        )
        print("-" * 96)
        print("  【判据期望值】")
        for j in res["criteria"]:
            print(
                "   %-20s %-10s %-6s 值=%-14s 阈值=%-10s %-4s 裕度=%-14s %s"
                % (j["criterion"], j["target"], j["conclusion"], fmt(j["value"], "%.10g"),
                   fmt(j["threshold"], "%.10g"), j["unit"], fmt(j["margin"], "%+.6g"),
                   j["note"])
            )
        s = res["summary"]
        print("  小结:成立 %d / 不成立 %d / 判不了 %d(共 %d 条)"
              % (s["成立"], s["不成立"], s["判不了"], s["total"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", help="只跑一个变体")
    ap.add_argument("--json", action="store_true", help="只打 JSON")
    ap.add_argument("--check", action="store_true", help="与已落盘的 budget-all.json 比对")
    args = ap.parse_args()

    p = load_params()
    if args.variant:
        if args.variant not in VARIANTS:
            print("没有这个变体:%s" % args.variant, file=sys.stderr)
            return 2
        overlay = {k: v for k, v in VARIANTS[args.variant].items() if not k.startswith("_")}
        pv = overlay_params(p, overlay)
        results = {args.variant: expectations(pv, args.variant)}
    else:
        results = evaluate_all(p)

    text = json.dumps(results, ensure_ascii=False, indent=1)

    os.makedirs(OUT_DIR, exist_ok=True)
    out_path = os.path.join(OUT_DIR, "budget-all.json" if not args.variant else
                            "budget-%s.json" % args.variant)

    if args.check:
        if not os.path.exists(out_path):
            print("缺 %s(先跑 python3 tools/budget.py)" % out_path)
            return 1
        with open(out_path, "r", encoding="utf-8") as fh:
            old = fh.read()
        if old.strip() != text.strip():
            print("不一致:预算结果与 %s 对不上" % os.path.relpath(out_path, APP))
            return 1
        print("一致 ✓")
        return 0

    if args.json:
        print(text)
        return 0

    print_report(results)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print("\n已写:%s" % os.path.relpath(out_path, APP))
    return 0


if __name__ == "__main__":
    sys.exit(main())
