"""把 docs/DESIGN.md §12.3 的五条工程结论锁成可执行断言。

1. "够不够得着"是几何问题 → 运动学档 vs 动力学档要能分开选
2. 实现选择必须做"动态性传播"
3. 链式刚体约束必须用块求解(不能发散)
4. 执行器增益必须按惯量自动标定(用户覆盖优先)
5. "最终状态"与"过程极值"要分开暴露
"""
from __future__ import annotations

import math
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from harness import Ctx, load_scenario, set_predicate  # noqa: E402


def _plan(doc):
    from simspace.run import plan_document
    return plan_document(doc)


def _lower(doc, dt=0.002):
    from simspace.ir import load_model
    from simspace.lower import lower
    from simspace.select import build_plan
    model = load_model(doc)
    plan = build_plan(model)
    return model, plan, lower(model, plan, dt=dt)


# ================================================================== 结论 1
@case("conclusion_kinematic_vs_dynamic_tier", timeout=120.0)
def t_kinematic_vs_dynamic(t: Ctx):
    """结论1:同一问题可以按档位回答;"够不够得着"该用运动学档。"""
    # (a) robot_arm 的问题(可达 + 限位)走运动学档
    p = _plan(load_scenario("robot_arm"))
    t.eq(p.get("engine"), "kinematic", "robot_arm 的引擎档位", "场景=robot_arm")
    for rid, s in p["plan"]["selections"].items():
        t.ok(s["tier"] == 0, f"robot_arm 的关系 {rid} 不应选动力学档(tier={s['tier']})",
             f"场景=robot_arm 关系={rid}")

    # (b) 同一个机械臂 + 同一个 reach 问题,只把问题换成"纯几何",
    #     引擎必须退回运动学档 —— 即使模型里写了动力学参数。
    doc = load_scenario("robot_arm_dynamic")
    doc = set_predicate(doc, "torque_ok", expr="joint_margin > 0", depends_on=[])
    p2 = _plan(doc)
    t.eq(p2.get("engine"), "kinematic",
         "只问几何可达性时,动力学档的模型也应退回运动学档", "场景=robot_arm_dynamic(改问几何)")

    # (c) 问"关节力矩"就必须走动力学档
    p3 = _plan(load_scenario("robot_arm_dynamic"))
    t.eq(p3.get("engine"), "planar", "问关节力矩时必须走动力学档", "场景=robot_arm_dynamic")

    # (d) 两档结论的量级差(运动学 0.9 mm 级 vs 动力学跟踪误差)
    from simspace.run import run_document
    kin = run_document(load_scenario("robot_arm"),
                       {"horizon": 0.0, "dt": 0.002, "artifact_dir": None})
    dyn = run_document(load_scenario("robot_arm_dynamic"),
                       {"horizon": 0.0, "dt": 0.002, "artifact_dir": None})
    kin_err = kin["observables"].get("reach_error")
    dyn_err = dyn["observables"].get("reach_error")
    t.ok(kin_err is not None and kin_err <= 0.002,
         f"运动学档残差应在毫米级: {kin_err}", f"场景=robot_arm")
    t.ok(dyn_err is not None and dyn_err > 0.0,
         f"动力学档残差应存在(跟踪误差): {dyn_err}", f"场景=robot_arm_dynamic")


# ================================================================== 结论 2
@case("conclusion_dynamic_propagation", timeout=120.0)
def t_dynamic_propagation(t: Ctx):
    """结论2:同一运动链上只要有一个关系需要动力学,整链都要动力学档。"""
    # gear_pair:gearAB 自己需要 mesh_tooth(动态),motorA 本身只需要 ideal_source,
    # 但被动态性传播提升到 motor_dynamic。
    p = _plan(load_scenario("gear_pair"))
    sel = p["plan"]["selections"]
    t.eq(sel["gearAB"]["impl"], "mesh_tooth", "gearAB 的实现", "场景=gear_pair")
    t.eq(sel["motorA"]["impl"], "motor_dynamic", "motorA 的实现(应被动态性传播提升)",
         "场景=gear_pair")
    t.contains(sel["motorA"]["reason"], "动力学",
               "motorA 的选择理由应说明是动态性传播", "场景=gear_pair")

    # robot_arm_dynamic:j1/j2/j3 本身只需要 joint_margin/reach_error,
    # 但因为链上有动力学关系(motor 需要 applied_torque),整条链提升到 penalty_joint。
    p2 = _plan(load_scenario("robot_arm_dynamic"))
    sel2 = p2["plan"]["selections"]
    for rid in ("j1", "j2", "j3"):
        t.eq(sel2[rid]["impl"], "penalty_joint", f"{rid} 的实现(应被动态性传播提升)",
             "场景=robot_arm_dynamic")
        t.contains(sel2[rid]["reason"], "动力学", f"{rid} 的选择理由应说明动态性传播",
                   "场景=robot_arm_dynamic")

    # 反例:纯运动学场景里不能有任何动态传播
    p3 = _plan(load_scenario("robot_arm"))
    for rid, s in p3["plan"]["selections"].items():
        t.ok("动力学关系" not in s["reason"],
             f"运动学场景里 {rid} 不应发生动态性传播: {s['reason']}", "场景=robot_arm")


# ================================================================== 结论 3
@case("conclusion_block_solve_stable_chain", timeout=180.0)
def t_block_solve(t: Ctx):
    """结论3:链式刚体约束用块求解,铰点残差应收敛到 0 且状态不发散。"""
    from simspace.engine import simulate_planar
    doc = load_scenario("robot_arm_dynamic")
    model, plan, low = _lower(doc)
    t.eq(low.kind, "planar", "robot_arm_dynamic 应降级到 planar 引擎", "场景=robot_arm_dynamic")
    sim = simulate_planar(low.spec, 4.0, 0.002, 6)
    frames = sim["frames"]
    t.ok(len(frames) > 100, f"仿真帧数太少: {len(frames)}", "场景=robot_arm_dynamic")

    residual, max_w = _chain_health(low, frames)
    t.ok(residual <= 1e-3,
         f"铰点残差过大(块求解没收敛): {residual:.3e} m", "场景=robot_arm_dynamic")
    t.ok(max_w <= 50.0, f"角速度发散: max|omega| = {max_w:.3f} rad/s", "场景=robot_arm_dynamic")

    # 对照:不覆盖增益的对照组(Default 增益过硬)必须表现为"发散",
    # 这正是 robot_arm_dynamic_saturated 两个谓词 FAIL 的根因(见 docs/DESIGN.md §12.6)。
    _m2, _p2, low2 = _lower(load_scenario("robot_arm_dynamic_saturated"))
    sim2 = simulate_planar(low2.spec, 4.0, 0.002, 6)
    res2, maxw2 = _chain_health(low2, sim2["frames"])
    t.ok(maxw2 > 1000.0,
         f"对照组应当表现为数值发散,实际 max|omega| = {maxw2:.3f} rad/s",
         "场景=robot_arm_dynamic_saturated")


def _chain_health(low, frames):
    """返回 (最大铰点残差 m, 最大角速度 rad/s)。"""
    revolutes = [c for c in low.spec["constraints"] if c["type"] == "revolute"]
    worst = 0.0
    for fr in frames:
        st = fr["bodies"]
        for c in revolutes:
            pa = _world(st[c["a"]], c["ra"])
            pb = _world(st[c["b"]], c["rb"])
            worst = max(worst, math.hypot(pa[0] - pb[0], pa[1] - pb[1]))
    max_w = max(max(abs(b["omega"]) for b in fr["bodies"].values()) for fr in frames)
    return worst, max_w


def _world(body_state, ra):
    th = body_state["theta"]
    return (body_state["x"] + math.cos(th) * ra[0] - math.sin(th) * ra[1],
            body_state["y"] + math.sin(th) * ra[0] + math.cos(th) * ra[1])


# ================================================================== 结论 4
@case("conclusion_motor_gain_autotune", timeout=120.0)
def t_gain_autotune(t: Ctx):
    """结论4:增益按关节等效惯量自动标定(kp=0.2I/dt², kd=1.8√(kpI));用户覆盖优先。"""
    dt = 0.002

    # (a) 未覆盖增益时,必须严格符合自动标定公式
    _m, _p, low = _lower(load_scenario("robot_arm_dynamic_saturated"))
    motors = {m["id"]: m for m in low.spec["motors"]}
    t.eq(len(motors), 2, "robot_arm_dynamic_saturated 的电机数量", "场景=saturated")
    for mid, mo in motors.items():
        a, b = mo["a"], mo["b"]
        ia = _ixx(low, a)
        ib = _ixx(low, b)
        i_eff = 1.0 / (1.0 / ia + 1.0 / ib)
        kp_exp = 0.2 * i_eff / (dt * dt)
        kd_exp = 1.8 * math.sqrt(kp_exp * i_eff)
        t.close(mo["kp"], kp_exp, f"{mid} 的自动标定 kp", abs_tol=1e-6, rel_tol=1e-9)
        t.close(mo["kd"], kd_exp, f"{mid} 的自动标定 kd", abs_tol=1e-6, rel_tol=1e-9)
        t.close(mo["ki"], 0.15 * kp_exp, f"{mid} 的自动标定 ki", abs_tol=1e-6, rel_tol=1e-9)

    # (b) 显式给出 kp/kd/ki 时必须覆盖自动标定值
    _m2, _p2, low2 = _lower(load_scenario("robot_arm_dynamic"))
    motors2 = {m["id"]: m for m in low2.spec["motors"]}
    t.close(motors2["m1"]["kp"], 30.0, "m1 的覆盖 kp", abs_tol=1e-9)
    t.close(motors2["m1"]["kd"], 18.0, "m1 的覆盖 kd", abs_tol=1e-9)
    t.close(motors2["m1"]["ki"], 30.0, "m1 的覆盖 ki", abs_tol=1e-9)
    t.close(motors2["m2"]["kp"], 4.0, "m2 的覆盖 kp", abs_tol=1e-9)
    t.close(motors2["m2"]["kd"], 3.0, "m2 的覆盖 kd", abs_tol=1e-9)
    t.close(motors2["m2"]["ki"], 6.0, "m2 的覆盖 ki", abs_tol=1e-9)


def _ixx(low, body_id):
    for b in low.spec["bodies"]:
        if b["id"] == body_id:
            return float(b["inertia"])
    raise AssertionError(f"找不到刚体 {body_id}")


# ================================================================== 结论 5
@case("conclusion_process_extremum_vs_final_state", timeout=180.0)
def t_process_extremum(t: Ctx):
    """结论5:关节裕度当前取**全程最小值**(过程极值);稳态取法(最终态)尚未实现。"""
    from simspace.engine import simulate_planar
    from simspace.run import run_document
    doc = load_scenario("robot_arm_dynamic")
    res = run_document(doc, {"horizon": 0.0, "dt": 0.002, "artifact_dir": None})
    obs = res["observables"]
    t.ok("joint_margin" in obs, "可观测量里应包含 joint_margin", "场景=robot_arm_dynamic")

    # 独立重算:全程最小裕度 == 观测量(采样间隔与 run 一致)
    model, plan, low = _lower(doc)
    record_every = max(1, int((4.0 / 0.002) / 300))
    sim = simulate_planar(low.spec, 4.0, 0.002, record_every)
    limits = {(l["a"], l["b"]): l for l in low.spec["limits"]}
    margins = []
    for fr in sim["frames"]:
        st = fr["bodies"]
        for (aid, bid), lim in limits.items():
            if aid not in st or bid not in st:
                continue
            ang = st[bid]["theta"] - st[aid]["theta"]
            ms = []
            if lim.get("lo") is not None:
                ms.append(ang - lim["lo"])
            if lim.get("hi") is not None:
                ms.append(lim["hi"] - ang)
            if ms:
                margins.append(min(ms))
    t.ok(bool(margins), "重算裕度失败(没有关节限位数据)", "场景=robot_arm_dynamic")
    t.close(obs["joint_margin"], min(margins), "joint_margin 应等于全程最小裕度",
            abs_tol=1e-6, rel_tol=1e-6, extra="场景=robot_arm_dynamic")
    # 过程极值 <= 稳态值(全程最小值不会大于最终值)
    final_margin = None
    st = sim["frames"][-1]["bodies"]
    for (aid, bid), lim in limits.items():
        if aid not in st or bid not in st:
            continue
        ang = st[bid]["theta"] - st[aid]["theta"]
        ms = []
        if lim.get("lo") is not None:
            ms.append(ang - lim["lo"])
        if lim.get("hi") is not None:
            ms.append(lim["hi"] - ang)
        if ms:
            m = min(ms)
            final_margin = m if final_margin is None else min(final_margin, m)
    t.ok(obs["joint_margin"] <= final_margin + 1e-9,
         f"全程最小裕度({obs['joint_margin']})不应大于最终裕度({final_margin})",
         "场景=robot_arm_dynamic")

    # 取法由 query 决定:同一个可观测量,谓词写法不同 -> 结论不同
    doc2 = set_predicate(load_scenario("robot_arm"), "joint_ok", expr="joint_margin > 0")
    res2 = run_document(doc2, {"horizon": 0.0, "dt": 0.002, "artifact_dir": None})
    cert = res2["certificates"][1]
    t.eq(cert["predicate"], "joint_ok", "谓词 id", "场景=robot_arm")
    t.ok(cert["verdict"] in ("PASS", "FAIL"), "谓词必须有结论", "场景=robot_arm")
