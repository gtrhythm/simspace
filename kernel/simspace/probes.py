"""探针:从仿真轨迹里提取可观测量(谓词所依赖的量)与见证点。

可观测量必须带**见证点**(最坏时刻)与**证据曲线**,否则失败诊断没有用。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from .ir import Model
from .units import parse_quantity


def _dist(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def compute(model: Model, lowered, sim: Dict[str, Any]) -> Dict[str, Any]:
    """返回 {observables, traces, witness, context}。"""
    obs: Dict[str, float] = {}
    traces: Dict[str, List[Dict[str, float]]] = {}
    witness: Dict[str, Dict[str, Any]] = {}
    ctx: Dict[str, Any] = {}

    frames = sim.get("frames", [])
    rels = model.relations

    # ------------------------------------------------------------ 齿轮/传动
    for rid, rel in rels.items():
        if rel.type != "transmission" or len(rel.between) != 2:
            continue
        a_id, b_id = rel.between
        key = f"{a_id}|{b_id}"
        ratio = rel.p("ratio")
        ratio_v = ratio.value if ratio else 1.0
        mt = rel.p("max_torque")
        mt_v = mt.value if mt is not None else None
        err_trace: List[Dict[str, float]] = []
        worst = {"err": 0.0, "t": 0.0}
        jam = False
        jam_t = None
        max_tau = 0.0
        measured_ratio = None
        for fr in frames:
            g = (fr.get("gears") or {}).get(key, {})
            tau = float(g.get("torque", 0.0))
            max_tau = max(max_tau, abs(tau))
            bodies = fr.get("bodies", {})
            wa = bodies.get(a_id, {}).get("omega", 0.0)
            wb = bodies.get(b_id, {}).get("omega", 0.0)
            if abs(wa) > 1e-3:
                m = wb / wa
                if measured_ratio is None:
                    measured_ratio = m
                e = abs(m - ratio_v) / max(1e-9, abs(ratio_v))
                err_trace.append({"t": fr["t"], "error": e, "measured_ratio": m,
                                  "torque": tau})
                if e > worst["err"]:
                    worst = {"err": e, "t": fr["t"]}
            if g.get("slipping") and mt_v is not None and abs(tau) >= mt_v * 0.98:
                # 传动打滑且输出转速明显跟不上输入 => 堵转
                if abs(wa) > 1e-3 and abs(wb) < 0.5 * abs(ratio_v * wa):
                    jam = True
                    jam_t = jam_t if jam_t is not None else fr["t"]
        obs[f"{rid}_ratio_error"] = worst["err"]
        obs[f"{rid}_ratio"] = ratio_v
        obs[f"{rid}_torque"] = max_tau
        obs[f"{rid}_jam"] = 1.0 if jam else 0.0
        traces[f"{rid}_ratio_error"] = err_trace
        witness[f"{rid}_ratio_error"] = {"t": worst["t"], "relation": rid}
        ctx[f"{rid}_ratio_error"] = {
            "measured_ratio": measured_ratio, "declared_ratio": ratio_v,
        }
        ctx[f"{rid}_jam"] = {"jam_time": jam_t, "max_torque": mt_v, "jam_torque": max_tau}

    # 汇总(给谓词用的通用名)
    gear_rel = [r for r in rels.values() if r.type == "transmission"]
    if gear_rel:
        obs["ratio_error"] = max(obs.get(f"{r.id}_ratio_error", 0.0) for r in gear_rel)
        obs["jam"] = max(obs.get(f"{r.id}_jam", 0.0) for r in gear_rel)
        obs["torque_out"] = max(obs.get(f"{r.id}_torque", 0.0) for r in gear_rel)
        first = gear_rel[0]
        obs["ratio"] = obs.get(f"{first.id}_ratio", 1.0)
        ctx["ratio_error"] = ctx.get(f"{first.id}_ratio_error", {})
        ctx["jam"] = ctx.get(f"{first.id}_jam", {})

    # ------------------------------------------------------------ 关节裕度
    margin_trace: List[Dict[str, float]] = []
    worst_margin = None
    worst_info: Dict[str, Any] = {}
    for rid, rel in rels.items():
        if rel.type != "rigid_joint" or len(rel.between) != 2:
            continue
        lo = rel.p("limit_lo")
        hi = rel.p("limit_hi")
        if lo is None and hi is None:
            continue
        a_id, b_id = rel.between
        for fr in frames:
            bodies = fr.get("bodies", {})
            if a_id not in bodies or b_id not in bodies:
                continue
            ang = bodies[b_id]["theta"] - bodies[a_id]["theta"]
            margins = []
            if lo is not None:
                margins.append(ang - lo.value)
            if hi is not None:
                margins.append(hi.value - ang)
            m = min(margins) if margins else None
            if m is None:
                continue
            margin_trace.append({"t": fr["t"], "margin": m, "angle": ang})
            if worst_margin is None or m < worst_margin:
                worst_margin = m
                lim_vals = []
                if lo is not None:
                    lim_vals.append(lo.value)
                if hi is not None:
                    lim_vals.append(hi.value)
                worst_info = {"joint": rid, "margin": m, "angle": ang, "t": fr["t"],
                              "limit": (max(lim_vals) if lim_vals else None)}
    if worst_margin is not None:
        obs["joint_margin"] = worst_margin
        traces["joint_margin"] = margin_trace
        witness["joint_margin"] = {"t": worst_info["t"], "relation": worst_info["joint"]}
        ctx["joint_margin"] = {
            "worst_joint": worst_info["joint"],
            "worst_joint_limit": worst_info.get("limit"),
            "worst_joint_value": worst_info.get("angle"),
        }

    # ------------------------------------------------------------ 触及/可达
    if model.query is not None:
        reach = (model.query.raw or {}).get("reach")
        if reach and reach.get("entity") in model.entities:
            ee = reach["entity"]
            tgt = (float(reach["target"][0]), float(reach["target"][1]))
            tol = float(reach.get("tolerance", 0.01))
            tr: List[Dict[str, float]] = []
            best = None
            best_t = None
            t_reach = None
            for fr in frames:
                b = fr.get("bodies", {}).get(ee)
                if not b:
                    continue
                d = _dist((b["x"], b["y"]), tgt)
                tr.append({"t": fr["t"], "error": d})
                if best is None or d < best:
                    best = d
                    best_t = fr["t"]
                if t_reach is None and d <= tol:
                    t_reach = fr["t"]
            if best is not None:
                obs["reach_error"] = best
                obs["t_reach"] = t_reach if t_reach is not None else float("inf")
                traces["reach_error"] = tr
                witness["reach_error"] = {"t": best_t, "entity": ee,
                                          "error": best, "target": list(tgt)}
                ctx["reach_error"] = {
                    "reach_distance": _dist((0, 0), tgt),
                    "reach_radius_max": _max_reach(model, ee),
                }

        # 事件
        for ev in (model.query.raw or {}).get("events", []) or []:
            eid = ev.get("id")
            ent = ev.get("entity")
            tgt = ev.get("target")
            tol = float(ev.get("tolerance", 0.01))
            if not eid or not ent or not tgt or ent not in model.entities:
                continue
            tpos = (float(tgt[0]), float(tgt[1]))
            t_hit = None
            ent_obj = model.entity(ent)
            soft = ent_obj is not None and ent_obj.dof == "pointwise"
            for fr in frames:
                if soft:
                    pts = fr.get("particles")
                    if not pts:
                        continue
                    cx = sum(q[0] for q in pts) / len(pts)
                    cy = sum(q[1] for q in pts) / len(pts)
                    pos = (cx, cy)
                else:
                    b = fr.get("bodies", {}).get(ent)
                    if not b:
                        continue
                    pos = (b["x"], b["y"])
                if _dist(pos, tpos) <= tol:
                    t_hit = fr["t"]
                    break
            obs[f"{eid}_time"] = t_hit if t_hit is not None else float("inf")
            obs[f"{eid}_reached"] = 1.0 if t_hit is not None else 0.0
            if t_hit is not None:
                witness[f"{eid}_time"] = {"t": t_hit, "entity": ent}
            ctx[f"{eid}_time"] = {"horizon": model.query.horizon}

    # ------------------------------------------------------------ 接触/摩擦
    for rid, rel in rels.items():
        if rel.type != "contact":
            continue
        a = model.entity(rel.between[0]) if rel.between else None
        b = model.entity(rel.between[1]) if len(rel.between) > 1 else None
        mu = rel.p("friction")
        mu_v = mu.value if mu else 0.3
        key = f"{rel.between[0]}|{rel.between[1]}"
        max_n = 0.0
        max_slip = 0.0
        for fr in frames:
            c = (fr.get("contacts") or {}).get(key)
            if c:
                max_n = max(max_n, float(c.get("n", 0.0)))
                max_slip = max(max_slip, float(c.get("slip", 0.0)))
        required = 0.0
        if b is not None and b.dof == "pointwise":
            m = b.properties.get("mass")
            required = (m.value if m else 0.1) * 9.80665
        capacity = mu_v * max_n
        obs[f"{rid}_normal_force"] = max_n
        obs[f"{rid}_friction_capacity"] = capacity
        obs[f"{rid}_max_slip"] = max_slip
        if required > 0:
            obs[f"{rid}_slip_margin"] = (capacity - required) / required
        ctx[f"{rid}_slip_margin"] = {"normal_force": max_n, "required_force": required,
                                     "friction": mu_v}

    contact_rel = [r for r in rels.values() if r.type == "contact"]
    if contact_rel:
        r0 = contact_rel[0]
        for k in ("normal_force", "friction_capacity", "max_slip", "slip_margin"):
            key = f"{r0.id}_{k}"
            if key in obs:
                obs[k] = obs[key]
                ctx[k] = ctx.get(key, {})

    # ------------------------------------------------------------ 抓取
    for rid, rel in rels.items():
        if rel.type != "grasp":
            continue
        hold = 0.0
        attached = 0
        for fr in frames:
            g = fr.get("grasp") or {}
            if g:
                hold = max(hold, float(g.get("hold", 0.0)))
                attached = max(attached, int(g.get("attached", 0)))
        obs[f"{rid}_hold"] = hold
        obs[f"{rid}_attached"] = float(attached)
    if any(r.type == "grasp" for r in rels.values()):
        g0 = [r for r in rels.values() if r.type == "grasp"][0]
        obs["grasp_hold"] = obs.get(f"{g0.id}_hold", 0.0)
        obs["grasp_attached"] = obs.get(f"{g0.id}_attached", 0.0)

    # ------------------------------------------------------------ 电机转矩
    max_tq = 0.0
    tq_trace: List[Dict[str, float]] = []
    for fr in frames:
        for mid, m in (fr.get("motors") or {}).items():
            tq = float(m.get("torque", 0.0))
            max_tq = max(max_tq, abs(tq))
            tq_trace.append({"t": fr["t"], "torque": tq, "motor": mid})
    if tq_trace:
        obs["applied_torque"] = max_tq
        obs["max_torque_used"] = max_tq
        traces["applied_torque"] = tq_trace

    # ------------------------------------------------------------ 饱和诊断(触顶)
    # 即使谓词通过,也必须保留"力矩触顶"信息:
    # 否则 Agent 会把"贴着上限运行"误读成"裕度充足"(docs/DESIGN.md §12.3 第 6 条)。
    saturation = _saturation(lowered, frames)

    # ------------------------------------------------------------ 软体指标
    for e in model.entities.values():
        if e.dof != "pointwise":
            continue
        pts = None
        for fr in frames:
            if fr.get("particles"):
                pts = fr["particles"]
                break
        if not pts:
            continue
        ys = [p[1] for p in pts]
        xs = [p[0] for p in pts]
        obs[f"{e.id}_span_x"] = max(xs) - min(xs)
        obs[f"{e.id}_span_y"] = max(ys) - min(ys)
        obs[f"{e.id}_drop"] = max(ys) - min(ys)
        obs[f"{e.id}_com_y"] = sum(ys) / len(ys)

    return {"observables": obs, "traces": traces, "witness": witness, "context": ctx,
            "saturation": saturation,
            # 选中了但没被降级的关系(词表有、库里没有)——必须能进证书的假设
            "unsupported": list(getattr(lowered, "unsupported", []) or [])}


def _saturation(low, frames: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """扫描执行器/传动的力矩占用,标出"触顶"。

    返回 [{kind, id, peak_torque, limit, duty, saturated, frames_at_limit}]。
    duty = 峰值 / 上限;saturated = 峰值达到上限的 98%。
    """
    out: List[Dict[str, Any]] = []
    spec = getattr(low, "spec", None) or {}

    for m in spec.get("motors", []) or []:
        mid = m.get("id")
        limit = m.get("max_torque")
        if not mid or limit is None:
            continue
        limit = float(limit)
        peak = 0.0
        hits = 0
        for fr in frames:
            mo = (fr.get("motors") or {}).get(mid)
            if not mo:
                continue
            tq = abs(float(mo.get("torque", 0.0)))
            if tq > peak:
                peak = tq
            if limit > 0 and tq >= 0.98 * limit:
                hits += 1
        if peak <= 0.0:
            continue
        out.append({
            "kind": "actuator", "id": mid, "peak_torque": peak, "limit": limit,
            "duty": peak / limit if limit > 0 else float("inf"),
            "saturated": bool(limit > 0 and peak >= 0.98 * limit),
            "frames_at_limit": hits,
        })

    for c in spec.get("constraints", []) or []:
        if c.get("type") != "gear":
            continue
        limit = c.get("max_torque")
        if limit is None:
            continue
        limit = float(limit)
        key = f"{c.get('a')}|{c.get('b')}"
        peak = 0.0
        hits = 0
        for fr in frames:
            g = (fr.get("gears") or {}).get(key)
            if not g:
                continue
            tq = abs(float(g.get("torque", 0.0)))
            if tq > peak:
                peak = tq
            if limit > 0 and tq >= 0.98 * limit:
                hits += 1
        if peak <= 0.0:
            continue
        out.append({
            "kind": "transmission", "id": key, "peak_torque": peak, "limit": limit,
            "duty": peak / limit if limit > 0 else float("inf"),
            "saturated": bool(limit > 0 and peak >= 0.98 * limit),
            "frames_at_limit": hits,
        })
    return out


def _max_reach(model: Model, ee: str) -> Optional[float]:
    """末端可及半径:沿刚体链把各连杆长度累加(取最大值)。"""
    children: Dict[str, List[str]] = {}
    for rel in model.relations.values():
        if rel.type == "rigid_joint" and len(rel.between) == 2:
            children.setdefault(rel.between[0], []).append(rel.between[1])

    def link_len(eid: str) -> float:
        e = model.entity(eid)
        if e is None:
            return 0.0
        g = e.geometry or {}
        if g.get("type") == "box":
            sz = g.get("size") or [0.1, 0.1]
            try:
                return float(sz[0])
            except (TypeError, ValueError):
                return 0.1
        if g.get("type") == "circle":
            try:
                return 2.0 * float(g.get("radius", 0.05))
            except (TypeError, ValueError):
                return 0.1
        return 0.1

    best = 0.0

    def walk(cur: str, acc: float, seen):
        nonlocal best
        if cur in seen:
            return
        seen = seen | {cur}
        best = max(best, acc)
        for ch in children.get(cur, []):
            walk(ch, acc + link_len(ch), seen)

    roots = set(model.entities) - {c for v in children.values() for c in v}
    for r in roots:
        walk(r, 0.0, set())
    return best if best > 0 else None
