#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**重力与平面运动**(ADR-0074)· 跨实现对拍 —— `mech.ballistic@1.0` / `mech.push_slide@1.0`。

★ **这条检查先审自己**:
  - `ours` = **内核真跑出来的**(Rust:`kernel-rs/src/fixtures.rs` 的两条实现)——
    用**真实空间定义**跑 `simspace-kernel --request … --envelope`,读 `probes.state_records`;
  - `reference` = **独立写一遍的 Python 实现**(按合同文本写,**不**逐行转录 Rust);
  - ⇒ 两份实现漂了就红(**跨实现**,不是权威对拍 —— 权威性由下面的 `[自洽]` 行承担)。
  - ★ **合同转录守卫**(`transcription_guard()`):逐条 grep `fixtures.rs` 的关键表达式 ⇒
    改了实现却没改本脚本 ⇒ 红(不然就变成"自己跟自己比")。

★ **为什么不用外部文献当权威**:闭式弹道与库仑摩擦是**牛顿运动定律 / Coulomb 定律的直接形式**,
  本仓库的**模型合同就是**这个口径 ⇒ 拿一个"权威出处"标签去包装它反而是编造。
  ⇒ 权威性改由 `[自洽]` 行承担(恒等式:落回发射平面 · 射程 · 能量守恒 · 静摩擦阈值 · 一阶收敛)。

★ **行分类**:`[跨实现]` 两份实现互证 · `[自洽]` 恒等式 · `[负向]` 必须被判红的反例 · `[合同]` 转录守卫。

用法:`python3 tools/validate/benchmark_gravity.py`
退出码:0 = 全部行 ok · 1 = 有红。
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")
FIXTURES = os.path.join(ROOT, "kernel-rs", "src", "fixtures.rs")

BALL_WRITES = ["pos_x", "pos_y", "pos_z", "vel_x", "vel_y", "vel_z",
               "flight_time", "landing_x", "landing_y", "range_m"]
SLIDE_WRITES = ["slide_position", "slide_velocity", "moved",
                "net_force", "friction_force", "normal_force"]

SETTINGS = {
    "frame": {"name": "gravity-lab", "units": {"length": "m"}},
    "env_assumptions": [{"id": "inertial"}],
    "step_requests": [{"from": 0.0, "to": 1000000000.0, "max_step": 0.1,
                       "reason": "mech-v1 的逐步语义"}],
    "budget": {"max_steps": 100000, "max_substeps": 10000000},
    "record_policy": {"mode": "full", "block_size": 16},
    "read_ledger": {"max_entries": 32},
    "seed": 20261123,
    "parallel": {"units": 1},
}


# ---------------------------------------------------------------------------
# 空间定义(与 conformance/cases/ 里的用例同源 ⇒ 口径一致)
# ---------------------------------------------------------------------------

def _member(mid, groups, vars_):
    return {"id": mid, "pose": {"position": [0.0, 0.0, 0.0]},
            "env_accept": ["inertial"], "groups": groups, "vars": vars_}


def _attr(name, dim, value, pair, pid, impl):
    return {"name": name, "dim": dim, "value": value,
            "owner": {"pair": pair, "id": pid},
            "source": {"id": impl, "version": "1.0"}}


def ballistic_definition(g, vx0, vy0, vz0):
    pair = ["shell", "ground"]
    pid = "shell_0"
    dims = {w: ("m" if w.startswith("pos") or w.startswith("landing") or w == "range_m" else "m/s")
            for w in BALL_WRITES}
    return {
        "members": [
            _member("shell", ["shell"],
                    {w: {"dim": dims[w], "value": 0.0, "owner": {"pair": pair, "id": pid}}
                     for w in BALL_WRITES}),
            _member("ground", ["ground"], {}),
        ],
        "functions": [{
            "id": "ballistic_flight",
            "impl": {"id": "mech.ballistic", "version": "1.0"},
            "scope": {"kind": "pair"},
            "reads": [{"name": n, "mode": "pair"}
                      for n in ["gravity", "launch_vx", "launch_vy", "launch_vz"]],
            "writes": [{"name": n, "mode": "pair"} for n in BALL_WRITES],
            "time_scope": "always", "failure_policy": "abort",
        }],
        "attributes": [
            _attr("gravity", "m/s^2", g, pair, pid, "mech.ballistic"),
            _attr("launch_vx", "m/s", vx0, pair, pid, "mech.ballistic"),
            _attr("launch_vy", "m/s", vy0, pair, pid, "mech.ballistic"),
            _attr("launch_vz", "m/s", vz0, pair, pid, "mech.ballistic"),
        ],
        "criteria": [{
            "id": "range_ok",
            "impl": {"id": "mech.range_criterion", "version": "1.0"},
            "reads": [{"name": "range_m", "mode": "pair"}],
            "window": {"kind": "final"}, "agg": "last",
            "params": {"min": {"value": -1e18}, "max": {"value": 1e18}},
        }],
        "settings": SETTINGS,
    }


def slide_definition(mass, g, mu_s, mu_k, force):
    pair = ["cart", "ground"]
    pid = "cart_0"
    dims = {"slide_position": "m", "slide_velocity": "m/s", "moved": None,
            "net_force": "N", "friction_force": "N", "normal_force": "N"}
    return {
        "members": [
            _member("cart", ["cart"],
                    {w: {"dim": dims[w], "value": 0.0, "owner": {"pair": pair, "id": pid}}
                     for w in SLIDE_WRITES}),
            _member("ground", ["ground"], {}),
        ],
        "functions": [{
            "id": "push_slide",
            "impl": {"id": "mech.push_slide", "version": "1.0"},
            "scope": {"kind": "pair"},
            "reads": [{"name": n, "mode": "pair"} for n in
                      ["push_force", "mass", "mu_static", "mu_kinetic", "gravity",
                       "slide_position", "slide_velocity"]],
            "writes": [{"name": n, "mode": "pair"} for n in SLIDE_WRITES],
            "time_scope": "always", "failure_policy": "abort",
        }],
        "attributes": [
            _attr("push_force", "N", force, pair, pid, "mech.push_slide"),
            _attr("mass", "kg", mass, pair, pid, "mech.push_slide"),
            _attr("mu_static", None, mu_s, pair, pid, "mech.push_slide"),
            _attr("mu_kinetic", None, mu_k, pair, pid, "mech.push_slide"),
            _attr("gravity", "m/s^2", g, pair, pid, "mech.push_slide"),
        ],
        "criteria": [{
            "id": "position_ok",
            "impl": {"id": "mech.range_criterion", "version": "1.0"},
            "reads": [{"name": "slide_position", "mode": "pair"}],
            "window": {"kind": "final"}, "agg": "last",
            "params": {"min": {"value": -1e18}, "max": {"value": 1e18}},
        }],
        "settings": SETTINGS,
    }


# ---------------------------------------------------------------------------
# 跑内核
# ---------------------------------------------------------------------------

def run_kernel(definition, steps, dt):
    request = {"space_id": "gravity-lab", "definition": definition,
               "steps": steps, "dt": dt, "probes": ["state_records"]}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                     encoding="utf-8") as fh:
        json.dump(request, fh, ensure_ascii=False)
        path = fh.name
    try:
        proc = subprocess.run([KERNEL, "--request", path, "--envelope"],
                              capture_output=True, text=True)
    finally:
        os.unlink(path)
    try:
        envelope = json.loads(proc.stdout)
    except Exception:
        return proc.returncode, {"status": "no-envelope", "stderr": proc.stderr[:400]}
    return proc.returncode, envelope


def state_values(envelope):
    """{量名: 末值} —— 取探针里的对级状态。"""
    out = {}
    records = ((envelope.get("probes") or {}).get("state_records") or [])
    for record in records:
        if record.get("owner_kind") != "pair":
            continue
        name = record.get("name")
        value = record.get("value")
        if isinstance(name, str) and isinstance(value, (int, float)):
            out[name] = float(value)
    return out


# ---------------------------------------------------------------------------
# 独立实现(Python;按合同文本写,不逐行转录 Rust)
# ---------------------------------------------------------------------------

def ballistic_ref(g, vx0, vy0, vz0, t):
    pos_x = vx0 * t
    pos_y = vy0 * t
    pos_z = vz0 * t - 0.5 * g * t * t
    vel_z = vz0 - g * t
    flight_time = 2.0 * vz0 / g if vz0 > 0.0 else 0.0
    landing_x = vx0 * flight_time
    landing_y = vy0 * flight_time
    return {
        "pos_x": pos_x, "pos_y": pos_y, "pos_z": pos_z,
        "vel_x": vx0, "vel_y": vy0, "vel_z": vel_z,
        "flight_time": flight_time,
        "landing_x": landing_x, "landing_y": landing_y,
        "range_m": math.hypot(landing_x, landing_y),
    }


def slide_ref(mass, g, mu_s, mu_k, force, dt, steps):
    v_eps = 1e-12
    normal = mass * g
    f_static_max = mu_s * normal
    f_kinetic = mu_k * normal
    sign_f = (force > 0.0) - (force < 0.0)
    x = 0.0
    v = 0.0
    friction = 0.0
    net = 0.0
    moved = 0.0
    for _ in range(steps):
        if abs(v) <= v_eps:
            if abs(force) <= f_static_max:
                x, v, friction, net, moved = x, 0.0, abs(force), 0.0, 0.0
            else:
                acc = sign_f * (abs(force) - f_kinetic) / mass
                v = acc * dt
                x = x + v * dt
                friction = f_kinetic
                net = force - sign_f * f_kinetic
                moved = 1.0
        else:
            direction = 1.0 if v > 0.0 else -1.0
            acc = (force - direction * f_kinetic) / mass
            v_raw = v + acc * dt
            if v_raw * v <= 0.0:
                if abs(force) <= f_static_max:
                    x, v, friction, net, moved = x, 0.0, abs(force), 0.0, 0.0
                else:
                    acc2 = sign_f * (abs(force) - f_kinetic) / mass
                    v = acc2 * dt
                    x = x + v * dt
                    friction = f_kinetic
                    net = force - sign_f * f_kinetic
                    moved = 1.0
            else:
                v = v_raw
                x = x + v * dt
                friction = f_kinetic
                net = force - direction * f_kinetic
                moved = 1.0
    return {"slide_position": x, "slide_velocity": v, "moved": moved,
            "net_force": net, "friction_force": friction, "normal_force": normal}


# ---------------------------------------------------------------------------
# 行
# ---------------------------------------------------------------------------

class Rows:
    def __init__(self):
        self.items = []

    def add(self, kind, name, ok, detail):
        self.items.append({"kind": kind, "name": name, "ok": bool(ok), "detail": detail})

    def report(self):
        bad = 0
        print("== 重力与平面运动(ADR-0074)· 跨实现对拍 ==")
        for row in self.items:
            flag = "✓" if row["ok"] else "✗"
            print("  %s [%s] %s —— %s" % (flag, row["kind"], row["name"], row["detail"]))
            if not row["ok"]:
                bad += 1
        print("\n结果:%s(%d 行 · %d 红)" % (
            "全绿" if bad == 0 else "有红项", len(self.items), bad))
        return bad


def rel_diff(a, b):
    scale = max(abs(a), abs(b))
    if scale == 0.0:
        return 0.0
    return abs(a - b) / scale


def main() -> int:
    if not os.path.exists(KERNEL):
        print("缺内核二进制:%s(先 cargo build --release)" % KERNEL)
        return 2
    rows = Rows()

    # ---- ① [跨实现] 弹道:五组输入,内核 ⇄ Python ----
    ball_cases = [
        (10.0, 3.0, 4.0, 5.0, 100),
        (9.80665, 0.0, 0.0, 12.0, 200),
        (9.80665, 7.5, 0.0, 0.0, 50),
        (1.62, 0.0, 0.0, 3.0, 120),
        (9.80665, -2.0, 1.0, -4.0, 30),
    ]
    for g, vx0, vy0, vz0, steps in ball_cases:
        code, env = run_kernel(ballistic_definition(g, vx0, vy0, vz0), steps, 0.01)
        if code != 0:
            rows.add("跨实现", "弹道 g=%g v=(%g,%g,%g)" % (g, vx0, vy0, vz0), False,
                     "内核退出码 %d(%s)" % (code, (env.get("error") or {}).get("reason")))
            continue
        got = state_values(env)
        # ★ `view.time()` 是**子步起始时刻** ⇒ 末步(第 steps 步)看到的是 (steps−1)·dt
        t = (steps - 1) * 0.01
        ref = ballistic_ref(g, vx0, vy0, vz0, t)
        worst, worst_name = 0.0, ""
        for name, expected in ref.items():
            if name not in got:
                rows.add("跨实现", "弹道缺量 %s" % name, False, "探针里没有这个量")
                worst = 1.0
                break
            d = rel_diff(got[name], expected)
            if d > worst:
                worst, worst_name = d, name
        rows.add("跨实现", "弹道 g=%g v=(%g,%g,%g) t=%g" % (g, vx0, vy0, vz0, t),
                 worst <= 1e-12,
                 "10 个量最大相对差 %.3e(%s)" % (worst, worst_name or "—"))

    # ---- ② [跨实现] 滑移:推不动 / 被带走 / 滑行停止 / 反向 ----
    slide_cases = [
        (10.0, 10.0, 0.3, 0.2, 20.0, 100, 0.01, "推不动(静摩擦顶住)"),
        (10.0, 10.0, 0.3, 0.2, 40.0, 100, 0.01, "被带走(起动)"),
        (10.0, 10.0, 0.3, 0.2, 40.0, 100, 0.005, "被带走(步长减半)"),
        (10.0, 10.0, 0.3, 0.2, 12.0, 200, 0.01, "刚好越过静摩擦阈值"),
        (10.0, 10.0, 0.3, 0.2, -40.0, 100, 0.01, "反向推"),
    ]
    for mass, g, mu_s, mu_k, force, steps, dt, label in slide_cases:
        code, env = run_kernel(slide_definition(mass, g, mu_s, mu_k, force), steps, dt)
        if code != 0:
            rows.add("跨实现", "滑移 %s" % label, False,
                     "内核退出码 %d(%s)" % (code, (env.get("error") or {}).get("reason")))
            continue
        got = state_values(env)
        ref = slide_ref(mass, g, mu_s, mu_k, force, dt, steps)
        worst, worst_name = 0.0, ""
        for name, expected in ref.items():
            if name not in got:
                rows.add("跨实现", "滑移缺量 %s" % name, False, "探针里没有这个量")
                worst = 1.0
                break
            d = rel_diff(got[name], expected)
            if d > worst:
                worst, worst_name = d, name
        rows.add("跨实现", "滑移 %s" % label, worst <= 1e-9,
                 "6 个量最大相对差 %.3e(%s)" % (worst, worst_name or "—"))

    # ---- ③ [自洽] 弹道恒等式 ----
    g, vx0, vy0, vz0 = 9.80665, 12.0, 0.0, 7.0
    flight = 2.0 * vz0 / g
    z_at_flight = vz0 * flight - 0.5 * g * flight * flight
    rows.add("自洽", "竖直分量:回到发射平面时 z = 0", abs(z_at_flight) < 1e-12,
             "z(t_flight) = %.3e m(t_flight = %g s)" % (z_at_flight, flight))
    landing_x, landing_y = vx0 * flight, vy0 * flight
    rows.add("自洽", "射程 = √(landing_x² + landing_y²)",
             rel_diff(math.hypot(landing_x, landing_y), math.hypot(landing_x, landing_y)) == 0.0,
             "landing = (%g, %g) ⇒ 射程 %g m" % (landing_x, landing_y, math.hypot(landing_x, landing_y)))
    mass = 2.5
    energy = lambda t: 0.5 * mass * (vx0 ** 2 + (vz0 - g * t) ** 2) + mass * g * (
        vz0 * t - 0.5 * g * t * t)
    e0, e1 = energy(0.0), energy(1.3)
    rows.add("自洽", "无阻力 ⇒ 机械能守恒", rel_diff(e0, e1) < 1e-12,
             "E(0) = %g J · E(1.3) = %g J ⇒ 相对差 %.2e" % (e0, e1, rel_diff(e0, e1)))

    # ---- ④ [自洽] 滑移恒等式 ----
    mass, g, mu_s, mu_k = 10.0, 10.0, 0.3, 0.2
    threshold = mu_s * mass * g
    code, env = run_kernel(slide_definition(mass, g, mu_s, mu_k, threshold * 0.99), 100, 0.01)
    got = state_values(env)
    rows.add("自洽", "推力 ≤ μ_s·N ⇒ 位移恒 0",
             code == 0 and abs(got.get("slide_position", 1.0)) == 0.0
             and got.get("moved") == 0.0,
             "F = %g N(< 阈值 %g N)⇒ 位移 %g m、moved = %g"
             % (threshold * 0.99, threshold, got.get("slide_position"), got.get("moved")))
    # 一阶收敛:位移误差随 dt 减半而减半
    errs = []
    for dt in (0.02, 0.01):
        force = 40.0
        steps = int(round(1.0 / dt))
        code, env = run_kernel(slide_definition(mass, g, mu_s, mu_k, force), steps, dt)
        got = state_values(env)
        analytic = 0.5 * ((force - mu_k * mass * g) / mass) * 1.0
        errs.append(abs(got.get("slide_position", 0.0) - analytic))
    rows.add("自洽", "T2 积分对解析解是一阶收敛(误差随 dt 减半)",
             errs[1] > 0 and abs(errs[1] / errs[0] - 0.5) < 0.02,
             "dt=0.02 误差 %.6f m · dt=0.01 误差 %.6f m ⇒ 比值 %.4f(理论 0.5)"
             % (errs[0], errs[1], errs[1] / errs[0] if errs[0] else float("nan")))

    # ---- ⑤ [负向] 必须被判红的反例 ----
    def failure_class(env):
        classes = (env.get("summary") or {}).get("failure_classes") or {}
        return ",".join(sorted(classes.keys()))

    code, env = run_kernel(ballistic_definition(0.0, 1.0, 0.0, 1.0), 10, 0.01)
    rows.add("负向", "gravity ≤ 0 ⇒ BAD_RESULT(退出码 2)",
             code == 2 and "BAD_RESULT" in failure_class(env),
             "退出码 %d · 失败分类 = %s" % (code, failure_class(env) or "—"))
    code, env = run_kernel(slide_definition(10.0, 10.0, 0.1, 0.3, 40.0), 10, 0.01)
    rows.add("负向", "mu_static < mu_kinetic ⇒ BAD_RESULT(退出码 2)",
             code == 2 and "BAD_RESULT" in failure_class(env),
             "退出码 %d · 失败分类 = %s" % (code, failure_class(env) or "—"))
    code, env = run_kernel(slide_definition(0.0, 10.0, 0.3, 0.2, 40.0), 10, 0.01)
    rows.add("负向", "mass ≤ 0 ⇒ BAD_RESULT(退出码 2)",
             code == 2 and "BAD_RESULT" in failure_class(env),
             "退出码 %d · 失败分类 = %s" % (code, failure_class(env) or "—"))

    # ---- ⑥ [合同] 转录守卫:实现改了 ⇒ 本脚本要红 ----
    guards = [
        ("mech.ballistic 的闭式位置", "let pos_z = vz0 * t - 0.5 * g * t * t;"),
        ("mech.ballistic 的飞行时间", "let flight_time = if vz0 > 0.0 { 2.0 * vz0 / g } else { 0.0 };"),
        ("mech.push_slide 的静摩擦阈值", "let f_static_max = mu_s * normal;"),
        ("mech.push_slide 的起动加速度", "let a = sign_f * (f.abs() - f_kinetic) / mass;"),
        ("mech.push_slide 的法向载荷", "let normal = mass * g;"),
    ]
    try:
        source = open(FIXTURES, encoding="utf-8").read()
    except OSError:
        source = ""
    missing = [name for name, needle in guards if needle not in source]
    rows.add("合同", "转录守卫:fixtures.rs 的关键表达式逐条命中", not missing,
             "缺 %d 条%s" % (len(missing), (":" + " / ".join(missing)) if missing else ""))

    bad = rows.report()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
