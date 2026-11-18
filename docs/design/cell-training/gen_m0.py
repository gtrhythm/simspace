#!/usr/bin/env python3
"""生成训练结构 M0 的 request JSON(基线 + 9 变体 × 2 种子)。

依据: m0-definition.jsonc(上游定义)+ 实跑修正(见 run-report.md 偏离表):
  D1 量纲: V/A/S/V^2/S/V^2 在单位表里不存在 ⇒ 基单位表达式
  D2 clamp_protocol 只写 clamp_i(err 由 training_step 写,否则依赖环)
  D3 配方②不可实现 ⇒ sub.training_step(熔合) + sub.conductance_report(镜像)
  D4 端口/逐对参数 = 成员级量,一规范化命名法 <前缀>_<a>__<b>,两端点各一份相同副本
  D5 信号尺度重校: clamp_amp 输入 2e-4 / 输出 -2e-5, target 0.12/0.16,
     corr_baseline 2e-3, g_max 2e-3, dw 阈值 3e-3, learn 阈值 0.05/0.08
"""
import json, copy, os, sys

VG   = "kg*m^2/s^3/A"        # V
V2G  = "kg^2*m^4/s^6/A^2"    # V^2
SG   = "A^2*s^3/kg/m^2"      # S
SVG2 = "A^4*s^9/kg^3/m^6"    # S/V^2

ELECTRODES = [
    ("ele_01", "input",  5e-4, "1010", 0.0),
    ("ele_02", "input",  5e-4, "1100", 0.0),
    ("ele_03", "input",  5e-4, "0110", 0.0),
    ("ele_04", "input",  5e-4, "1001", 0.0),
    ("ele_05", "input",  5e-4, "1010", 0.0),
    ("ele_06", "input",  5e-4, "1100", 0.0),
    ("ele_07", "output", 2e-5, "11111111", 0.10),
    ("ele_08", "output", 2e-5, "11111111", 0.12),
]
PAIRS = [  # (pair_id, a, b)  a<b 字典序
    ("p_e01q1", "ele_01", "medium_q1"), ("p_e02q1", "ele_02", "medium_q1"),
    ("p_e03q2", "ele_03", "medium_q2"), ("p_e04q2", "ele_04", "medium_q2"),
    ("p_e05q3", "ele_05", "medium_q3"), ("p_e06q3", "ele_06", "medium_q3"),
    ("p_e07q4", "ele_07", "medium_q4"), ("p_e08q4", "ele_08", "medium_q4"),
    ("p_q1q2", "medium_q1", "medium_q2"), ("p_q2q3", "medium_q2", "medium_q3"),
    ("p_q3q4", "medium_q3", "medium_q4"),
]
NBR = {
    "ele_01": "medium_q1", "ele_02": "medium_q1", "ele_03": "medium_q2",
    "ele_04": "medium_q2", "ele_05": "medium_q3", "ele_06": "medium_q3",
    "ele_07": "medium_q4", "ele_08": "medium_q4",
    "medium_q1": "ele_01;ele_02;medium_q2",
    "medium_q2": "ele_03;ele_04;medium_q1;medium_q3",
    "medium_q3": "ele_05;ele_06;medium_q2;medium_q4",
    "medium_q4": "ele_07;ele_08;medium_q3",
}

def attr(name, dim, value):
    # 成员 attrs 是**键名对象**(装载器 as_obj();列表会被静默跳过 ⇒ 量未声明)
    return name, {"dim": dim, "value": value,
                  "source": {"id": "cell_training_m0.scenario", "version": "0.2"}}

def var(name, dim, value, owner=None):
    v = {"dim": dim, "value": value}
    if owner: v["owner"] = {"pair": owner[1], "id": owner[0]}
    return v

def pair_suffix(a, b): return f"{a}__{b}"

def build(kappa, tau, g_ref, seed, out_clamp, out_target):
    members = []
    for eid, role, amp, pattern, tv in ELECTRODES:
        attrs = dict([
            attr("part_role", None, role),
            attr("clamp_amp", "A", amp),
            attr("clamp_period", "s", 0.2),
            attr("clamp_pattern", None, pattern),
            attr("target_v", VG, tv),
            attr("tau", "s", tau),
            attr("g_ref", SG, g_ref),
            attr("nbr_map", None, NBR[eid]),
        ])
        vars_ = {
            "s": var("s", VG, 0.0),
            "clamp_i": var("clamp_i", "A", 0.0),
            "err": var("err", VG, 0.0),
        }
        members.append({"id": eid, "pose": {"position": [0.15 + 0.05*len(members), 0.0, 0.02]},
                        "env_accept": ["inertial"], "groups": ["electrode", role],
                        "attrs": attrs, "vars": vars_})
    mediums = ["medium_q1", "medium_q2", "medium_q3", "medium_q4"]
    for k, mid in enumerate(mediums):
        attrs = dict([
            attr("part_role", None, "medium"),
            attr("tau", "s", tau),
            attr("g_ref", SG, g_ref),
            attr("nbr_map", None, NBR[mid]),
            attr("target_v", VG, 0.0),
        ])
        vars_ = {
            "s": var("s", VG, 0.1),
            "clamp_i": var("clamp_i", "A", 0.0),
            "err": var("err", VG, 0.0),
        }
        members.append({"id": mid, "pose": {"position": [0.2 + 0.1*(k % 2), 0.1*(k // 2), 0.0]},
                        "env_accept": ["inertial"], "groups": ["medium"],
                        "attrs": attrs, "vars": vars_})
    by_id = {m["id"]: m for m in members}
    pair_attrs = []
    for pid, a, b in PAIRS:
        suffix = pair_suffix(a, b)
        ports = {
            f"gsp_{suffix}": (SG, 2e-4), f"csp_{suffix}": (V2G, 0.01),
            f"dwp_{suffix}": (SG, 0.0), f"ssp_{suffix}": (None, 0),
        }
        params = {
            f"kp_{suffix}": (SVG2, kappa), f"rp_{suffix}": (None, 0.03),
            f"bp_{suffix}": (V2G, 1e-3), f"np_{suffix}": (SG, 1e-6),
            f"xp_{suffix}": (SG, 8e-3),
        }
        # ⚠ 写回路径要求成员作用域的**每个目标**都拥有该量 ⇒ 端口/逐对参数
        #   声明到全部成员(非端点副本永不读写,保持初值,无害)
        for m in members:
            for name, (dim, value) in ports.items():
                if name not in m["vars"]:
                    m["vars"][name] = var(name, dim, value)
            for name, (dim, value) in params.items():
                if name not in m["attrs"]:
                    m["attrs"][name] = {"dim": dim, "value": value,
                                        "source": {"id": "cell_training_m0.scenario", "version": "0.2"}}
        # 配对级量(判据与证据用;由 conductance_report 写;声明在 a 侧成员)
        pa = by_id[a]
        for name, dim, value in [("g", SG, 2e-4),
                                 ("dw_total", SG, 0.0), ("g_sat", None, 0)]:
            pa["vars"][name] = var(name, dim, value, owner=(pid, [a, b]))
    functions = [
        {
            "id": "clamp_protocol", "impl": {"id": "sub.clamp_protocol", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "in_group", "group": "electrode"}},
            "reads": [{"name": "clamp_amp", "mode": "member"},
                      {"name": "clamp_period", "mode": "member"},
                      {"name": "clamp_pattern", "mode": "member"}],
            "writes": [{"name": "clamp_i", "mode": "member"}],
            "time_scope": "always",
            "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.02,
                         "reason": "协议相位切换须落在周期边界"},
            "failure_policy": "abort",
        },
        {
            "id": "training_step", "impl": {"id": "sub.training_step", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": n, "mode": "member"} for n in
                      ["s", "clamp_i", "tau", "g_ref", "nbr_map", "part_role", "target_v"]],
            "writes": [{"name": "s", "mode": "member"}, {"name": "err", "mode": "member"}],
            "time_scope": "always",
            "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.02,
                         "reason": "Euler 稳定性: dt <= tau/2.5;一次调用内全局计算,并行度 1"},
            "failure_policy": "abort",
        },
        {
            "id": "conductance_report", "impl": {"id": "sub.conductance_report", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "g", "mode": "pair"},
                       {"name": "dw_total", "mode": "pair"},
                       {"name": "g_sat", "mode": "pair"}],
            "time_scope": "always",
            "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.02,
                         "reason": "端口镜像,与 training_step 同子步粒度"},
            "failure_policy": "abort",
        },
    ]
    # training_step / conductance_report 的端口读写集(逐对展开)
    ts = functions[1]
    for pid, a, b in PAIRS:
        suffix = pair_suffix(a, b)
        for pre in ("gsp", "csp", "dwp"):
            ts["reads"].append({"name": f"{pre}_{suffix}", "mode": "member"})
        for pre in ("gsp", "csp", "dwp", "ssp"):
            ts["writes"].append({"name": f"{pre}_{suffix}", "mode": "member"})
        for pre, dim in [("kp", None), ("rp", None), ("bp", None), ("np", None), ("xp", None)]:
            ts["reads"].append({"name": f"{pre}_{suffix}", "mode": "member"})
    cr = functions[2]
    for pid, a, b in PAIRS:
        suffix = pair_suffix(a, b)
        for pre in ("gsp", "dwp", "ssp"):
            cr["reads"].append({"name": f"{pre}_{suffix}", "mode": "member"})
    criteria = [
        {"id": "g_not_saturated", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "g", "mode": "pair"}], "window": {"kind": "full"}, "agg": "max",
         "params": {"threshold": {"value": 7.8e-3, "dim": SG}}},
        {"id": "dw_not_runaway", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "dw_total", "mode": "pair"}], "window": {"kind": "full"}, "agg": "max",
         "params": {"threshold": {"value": 9e-3, "dim": SG}}},
        {"id": "err_not_exploding", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "err", "mode": "member"}], "window": {"kind": "full"}, "agg": "max",
         "params": {"threshold": {"value": 1.0, "dim": VG}}},
        {"id": "learn_output_err", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "err", "mode": "member"}], "window": {"kind": "final"}, "agg": "last",
         "params": {"threshold": {"value": 0.05, "dim": VG}}},
        {"id": "learn_output_err_mean", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "err", "mode": "member"}], "window": {"kind": "final"}, "agg": "mean",
         "params": {"threshold": {"value": 0.05, "dim": VG}}},
    ]
    definition = {
        "members": members,
        "functions": functions,
        "criteria": criteria,
        "settings": {
            "frame": {"name": "cell_training_m0_frame", "units": {"length": "m", "time": "s"}},
            "env_assumptions": [{"id": "inertial", "description": "牛顿惯性系"}],
            "step_requests": [{"from": 0.0, "to": 5.0, "max_step": 0.02,
                               "reason": "调用方:一次运行的时间轴"}],
            "budget": {"max_steps": 1000, "max_substeps": 2000},
            "record_policy": {"mode": "full", "block_size": 16},
            "read_ledger": {"max_entries": 64},
            "seed": seed,
            "parallel": {"units": 1},
        },
    }
    return {"space_id": "cell-training-m0", "definition": definition,
            "steps": 100,
            "judge": {"criterion": "g_not_saturated", "targets": "all_pairs"},
            "probes": ["state_records"]}

def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else "/tmp/m0"
    os.makedirs(outdir, exist_ok=True)
    base = build(kappa=5e-3, tau=0.5, g_ref=1e-3, seed=20261115, out_clamp=-2e-5, out_target=None)
    with open(f"{outdir}/m0_base.json", "w") as f:
        json.dump(base, f, ensure_ascii=False)
    rows = []
    for kappa in (5e-4, 5e-3, 5e-2):
        for tau in (0.05, 0.5, 2.0):
            for seed in (20261115, 20261116):
                tag = f"k{kappa:.0e}_t{tau:.2f}_s{seed}"
                req = build(kappa=kappa, tau=tau, g_ref=1e-3, seed=seed,
                            out_clamp=-2e-5, out_target=None)
                path = f"{outdir}/v_{tag}.json"
                with open(path, "w") as f:
                    json.dump(req, f, ensure_ascii=False)
                rows.append((tag, kappa, tau, seed, path))
    for tag, kappa, tau, seed, path in rows:
        print(tag)
    print(f"base + {len(rows)} variants -> {outdir}")

if __name__ == "__main__":
    main()
