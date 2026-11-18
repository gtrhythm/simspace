#!/usr/bin/env python3
"""四条非生物介质路线的三段式考题生成器(训练/保持/复训)。

依据: 提案 §8 路线矩阵 + routes 轮任务书。三段相位 = 顺序 request 链:
  ①训练段: 8 个 chunk(每 chunk 500 步),后一 chunk 的初值 = 前一 chunk 末态(state_records 搬运)
  ②保持段: 1 个 request,hold 窗口 [0, 86400) —— 撤钳制、只衰减+噪声、信号准静态置 0
  ③复训段: 8 个 chunk,初值 = 保持段末态;测回到 err<=0.05 的 chunk 序号 vs 初训
时间轴说明: 各 route 的 dt = tau/2.5(Euler 稳定性);保持段用大 dt(准静态假设,见 routes-report)。

物理参数(相对 M0 校准: M0 κ=5e-3/100 步 ⇒ 4000 步等效 κ≈1.25e-4):
  E1 模拟电路: τ=1e-4, κ=1.25e-4(中), τ_ret=3.6e3(电容 1h 漏电), σ=0.05(小), η=2e-6, 无写入上限
  E2 忆阻器:   τ=1e-6, κ=2.5e-4(大), τ_ret=3.2e7(年级), σ=0.5(大), η=4e-6, 写入上限 3e-6 S/步
  E3 磁自旋:   τ=1e-9, κ=6.25e-5(小), τ_ret=3.2e7, σ=0.2(中), η=2e-6, g∈[2e-3,8e-3](4×,2bit)
  O1 光子:     τ=1e-12, κ=2.5e-5(很小), τ_ret=3.2e7(GST), σ=0.2(中), η=1e-6 —— 预期"算得快学得弱"
判据口径: 保持漂移 < 0.05·(g_max−g_min) ⇒ "平台可保持"; 复训比 < 1.5 ⇒ "可复训"。
"""
import json, copy, os, sys

VG, V2G = "kg*m^2/s^3/A", "kg^2*m^4/s^6/A^2"
SG = "A^2*s^3/kg/m^2"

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
PAIRS = [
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

ROUTES = {
    "E1": dict(tau=1e-4, kappa=1.25e-4, ret_tau=3.6e3, sigma=0.05, eta=2e-6, wl=None,
               g_min=1e-6, g_max=8e-3, g0=2e-4, dt=1e-6, dt_ret=900.0),
    "E2": dict(tau=1e-6, kappa=2.5e-4, ret_tau=3.2e7, sigma=0.5, eta=4e-6, wl=3e-6,
               g_min=1e-6, g_max=8e-3, g0=2e-4, dt=1e-8, dt_ret=21600.0),
    "E3": dict(tau=1e-9, kappa=6.25e-5, ret_tau=3.2e7, sigma=0.2, eta=2e-6, wl=None,
               g_min=2e-3, g_max=8e-3, g0=2.5e-3, dt=1e-11, dt_ret=21600.0),
    "O1": dict(tau=1e-12, kappa=2.5e-5, ret_tau=3.2e7, sigma=0.2, eta=1e-6, wl=None,
               g_min=1e-6, g_max=8e-3, g0=2e-4, dt=1e-14, dt_ret=21600.0),
}
T_RET = 86400.0          # 保持段 wall-time: 1 天 —— "不用每天换"的考题
CHUNKS, STEPS_CHUNK = 8, 500
RHO, BASELINE, G_REF, SEED = 0.03, 1e-3, 1e-3, 20261115
WP_GATE = 1e-5           # 写入门控阈值(V^2;两端信号乘积低于此 ⇒ 器件不写入)
NEVER_HF, NEVER_HT = 1e18, 2e18   # "本 request 无保持窗口"的声明方式


def attr(name, dim, value):
    return name, {"dim": dim, "value": value,
                  "source": {"id": "cell_training_routes.scenario", "version": "0.1"}}


def build(route, phase, chunk, init=None):
    """phase ∈ {train, hold, retrain}; chunk ∈ [0, CHUNKS)。init = 上一段末态映射。"""
    p = ROUTES[route]
    hold = {"train": (NEVER_HF, NEVER_HT), "retrain": (0.0, 0.0), "hold": (0.0, T_RET)}[phase]
    if phase == "hold":
        steps, dt = int(round(T_RET / p["dt_ret"])), p["dt_ret"]
    else:
        steps, dt = STEPS_CHUNK, p["dt"]
    members = []
    for eid, role, amp, pattern, tv in ELECTRODES:
        attrs = dict([
            attr("part_role", None, role), attr("clamp_amp", "A", amp),
            attr("clamp_period", "s", 0.2), attr("clamp_pattern", None, pattern),
            attr("target_v", VG, tv), attr("tau", "s", p["tau"]),
            attr("g_ref", SG, G_REF), attr("nbr_map", None, NBR[eid]),
            attr("hold_from", "s", hold[0]), attr("hold_to", "s", hold[1]),
            attr("ret_tau", "s", p["ret_tau"]), attr("ret_base", SG, p["g_min"]),
            attr("dev_sigma", None, p["sigma"]), attr("noise_eta", SG, p["eta"]),
            attr("dev_seed", None, SEED),
        ] + ([attr("write_limit", SG, p["wl"])] if p["wl"] else []))
        vars_ = {"s": {"dim": VG, "value": 0.0}, "clamp_i": {"dim": "A", "value": 0.0},
                 "err": {"dim": VG, "value": 0.0}}
        members.append({"id": eid, "pose": {"position": [0.15 + 0.05*len(members), 0.0, 0.02]},
                        "env_accept": ["inertial"], "groups": ["electrode", role],
                        "attrs": attrs, "vars": vars_})
    for k, mid in enumerate(["medium_q1", "medium_q2", "medium_q3", "medium_q4"]):
        attrs = dict([
            attr("part_role", None, "medium"), attr("tau", "s", p["tau"]),
            attr("g_ref", SG, G_REF), attr("nbr_map", None, NBR[mid]),
            attr("target_v", VG, 0.0),
            attr("hold_from", "s", hold[0]), attr("hold_to", "s", hold[1]),
            attr("ret_tau", "s", p["ret_tau"]), attr("ret_base", SG, p["g_min"]),
            attr("dev_sigma", None, p["sigma"]), attr("noise_eta", SG, p["eta"]),
            attr("dev_seed", None, SEED),
        ] + ([attr("write_limit", SG, p["wl"])] if p["wl"] else []))
        vars_ = {"s": {"dim": VG, "value": 0.1}, "clamp_i": {"dim": "A", "value": 0.0},
                 "err": {"dim": VG, "value": 0.0}}
        members.append({"id": mid, "pose": {"position": [0.2 + 0.1*(k % 2), 0.1*(k // 2), 0.0]},
                        "env_accept": ["inertial"], "groups": ["medium"],
                        "attrs": attrs, "vars": vars_})
    by_id = {m["id"]: m for m in members}
    for pid, a, b in PAIRS:
        suffix = f"{a}__{b}"
        ports = {f"gsp_{suffix}": (SG, p["g0"]), f"csp_{suffix}": (V2G, 0.01),
                 f"dwp_{suffix}": (SG, 0.0), f"ssp_{suffix}": (None, 0),
                 f"rsp_{suffix}": (SG, 0.0), f"rms_{suffix}": (None, 0)}
        params = {f"kp_{suffix}": (V2G, p["kappa"]), f"rp_{suffix}": (None, RHO),
                  f"bp_{suffix}": (V2G, BASELINE), f"np_{suffix}": (SG, p["g_min"]),
                  f"xp_{suffix}": (SG, p["g_max"]), f"wp_{suffix}": (V2G, WP_GATE)}
        for m in members:
            for name, (dim, value) in ports.items():
                m["vars"].setdefault(name, {"dim": dim, "value": value})
            for name, (dim, value) in params.items():
                if name not in m["attrs"]:
                    m["attrs"][name] = {"dim": dim, "value": value,
                                        "source": {"id": "cell_training_routes.scenario", "version": "0.1"}}
        pa = by_id[a]
        for name, dim, value in [("g", SG, p["g0"]), ("dw_total", SG, 0.0),
                                 ("g_sat", None, 0), ("g_drift", SG, 0.0)]:
            pa["vars"][name] = {"dim": dim, "value": value,
                                "owner": {"pair": [a, b], "id": pid}}
    if init:
        for owner, name, value in init:
            target_member = owner.split("+")[0] if "+" in owner else owner
            m = by_id.get(target_member)
            if m and name in m["vars"]:
                m["vars"][name]["value"] = value
    functions = [
        {"id": "clamp_protocol", "impl": {"id": "sub.clamp_protocol", "version": "1.0"},
         "scope": {"kind": "member", "predicate": {"op": "in_group", "group": "electrode"}},
         "reads": [{"name": n, "mode": "member"} for n in
                   ["clamp_amp", "clamp_period", "clamp_pattern", "hold_from", "hold_to"]],
         "writes": [{"name": "clamp_i", "mode": "member"}],
         "time_scope": "always",
         "step_req": {"from": 0.0, "to": 1.0, "max_step": dt, "reason": "协议相位边界"},
         "failure_policy": "abort"},
        {"id": "training_step", "impl": {"id": "sub.training_step", "version": "1.0"},
         "scope": {"kind": "member", "predicate": {"op": "always"}},
         "reads": [{"name": n, "mode": "member"} for n in
                   ["s", "clamp_i", "tau", "g_ref", "nbr_map", "part_role", "target_v",
                    "hold_from", "hold_to", "ret_tau", "ret_base", "dev_sigma",
                    "noise_eta", "dev_seed"]],
         "writes": [{"name": "s", "mode": "member"}, {"name": "err", "mode": "member"}],
         "time_scope": "always",
         "step_req": {"from": 0.0, "to": 1.0, "max_step": dt,
                      "reason": "Euler 稳定性 dt<=tau/2.5;保持段大 dt = 准静态假设"},
         "failure_policy": "abort"},
        {"id": "conductance_report", "impl": {"id": "sub.conductance_report", "version": "1.0"},
         "scope": {"kind": "pair", "predicate": {"op": "always"}},
         "reads": [], "writes": [{"name": "g", "mode": "pair"},
                                 {"name": "dw_total", "mode": "pair"},
                                 {"name": "g_sat", "mode": "pair"},
                                 {"name": "g_drift", "mode": "pair"}],
         "time_scope": "always",
         "step_req": {"from": 0.0, "to": 1.0, "max_step": dt, "reason": "端口镜像"},
         "failure_policy": "abort"},
    ]
    ts = functions[1]
    for pid, a, b in PAIRS:
        suffix = f"{a}__{b}"
        for pre in ("gsp", "csp", "dwp", "rsp", "rms"):
            ts["reads"].append({"name": f"{pre}_{suffix}", "mode": "member"})
        for pre in ("gsp", "csp", "dwp", "ssp", "rsp", "rms"):
            ts["writes"].append({"name": f"{pre}_{suffix}", "mode": "member"})
        for pre in ("kp", "rp", "bp", "np", "xp", "wp"):
            ts["reads"].append({"name": f"{pre}_{suffix}", "mode": "member"})
    cr = functions[2]
    for pid, a, b in PAIRS:
        suffix = f"{a}__{b}"
        for pre in ("gsp", "dwp", "ssp", "rsp", "rms"):
            cr["reads"].append({"name": f"{pre}_{suffix}", "mode": "member"})
    drift_thr = 0.05 * (p["g_max"] - p["g_min"])
    criteria = [
        {"id": "g_drift_small", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "g_drift", "mode": "pair"}], "window": {"kind": "full"}, "agg": "max",
         "params": {"threshold": {"value": drift_thr, "dim": SG}}},
        {"id": "g_not_saturated", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "g", "mode": "pair"}], "window": {"kind": "full"}, "agg": "max",
         "params": {"threshold": {"value": 0.975 * p["g_max"], "dim": SG}}},
        {"id": "learn_output_err", "impl": {"id": "conf.criterion", "version": "1.0"},
         "reads": [{"name": "err", "mode": "member"}], "window": {"kind": "final"}, "agg": "last",
         "params": {"threshold": {"value": 0.05, "dim": VG}}},
    ]
    judge = {"hold": ("g_drift_small", "all_pairs"),
             "train": ("learn_output_err", "all_members"),
             "retrain": ("learn_output_err", "all_members")}[phase]
    definition = {
        "members": members, "functions": functions, "criteria": criteria,
        "settings": {
            "frame": {"name": f"cell_training_routes_{route}", "units": {"length": "m", "time": "s"}},
            "env_assumptions": [{"id": "inertial", "description": "牛顿惯性系"}],
            "step_requests": [{"from": 0.0, "to": steps * dt, "max_step": dt,
                               "reason": f"{route} {phase}#{chunk}"}],
            "budget": {"max_steps": 40000, "max_substeps": 80000},
            "record_policy": {"mode": "full", "block_size": 16},
            "read_ledger": {"max_entries": 64},
            "seed": SEED, "parallel": {"units": 1},
        },
    }
    return {"space_id": f"cell-training-routes-{route}", "definition": definition,
            "steps": steps, "judge": {"criterion": judge[0], "targets": judge[1]},
            "probes": ["state_records"]}


def final_state(envelope):
    return [(r["owner"], r["name"], r["value"]) for r in envelope["probes"]["state_records"]]


def run(request, tag, outdir):
    path = f"{outdir}/{tag}.json"
    with open(path, "w") as f:
        json.dump(request, f, ensure_ascii=False)
    import subprocess
    proc = subprocess.run(
        ["/opt/simspace/kernel-rs/target/release/simspace-kernel", "--request", path, "--envelope"],
        capture_output=True, text=True)
    if proc.returncode != 0 and not proc.stdout:
        return tag, {"status": "exec_error", "exit_code": proc.returncode, "stderr": proc.stderr[-300:]}, None
    env = json.loads(proc.stdout)
    with open(f"{outdir}/{tag}.envelope.json", "w") as f:
        json.dump(env, f, ensure_ascii=False)
    return tag, env, None


def err_last(envelope):
    for r in envelope["probes"]["state_records"]:
        if r["name"] == "err" and r["owner"] == "ele_07":
            return r["value"]
    return None


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else "/tmp/routes"
    os.makedirs(outdir, exist_ok=True)
    results = {}
    for route in ROUTES:
        rows, init = [], None
        # ① 训练段
        for c in range(CHUNKS):
            tag, env, _ = run(build(route, "train", c, init), f"{route}_train_{c}", outdir)
            init = final_state(env) if env.get("status") == "normal" else init
            rows.append((f"train#{c}", env.get("status"), env.get("exit_code"), err_last(env) if env else None))
        # ② 保持段
        tag, env, _ = run(build(route, "hold", 0, init), f"{route}_hold", outdir)
        hold_drift, hold_ok = None, None
        if env.get("status") == "normal":
            init = final_state(env)
            hold_rec = [r for r in env["records"]]
            hold_ok = all(r["conclusion"] == "成立" for r in hold_rec) and len(hold_rec) > 0
            hold_drift = max((r["witness"]["value"] for r in hold_rec), default=None)
        rows.append(("hold", env.get("status"), env.get("exit_code"),
                     f"drift={hold_drift} pass={hold_ok}"))
        # ③ 复训段
        retrain_first = None
        for c in range(CHUNKS):
            tag, env, _ = run(build(route, "retrain", c, init), f"{route}_retrain_{c}", outdir)
            e = err_last(env) if env.get("status") == "normal" else None
            init = final_state(env) if env.get("status") == "normal" else init
            rows.append((f"retrain#{c}", env.get("status"), env.get("exit_code"), e))
            if retrain_first is None and e is not None and e <= 0.05:
                retrain_first = c
        results[route] = rows
        print(f"== {route} ==")
        for r in rows:
            print("  ", r)
    with open(f"{outdir}/summary.json", "w") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"-> {outdir}/summary.json")


if __name__ == "__main__":
    main()
