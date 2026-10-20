"""Lowering:把模型文档 + 实现选择,编译成引擎可执行程序。

这是"降级(lowering)"而不是"插件 API":IR 保持引擎中立,
具体引擎只是 lowering 的一个 target。新引擎 = 新 target,不触碰 IR。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .ir import Entity, Model, Relation
from .registry import RELATION_TYPES
from .select import Plan
from .units import parse_quantity


@dataclass
class LowerResult:
    kind: str = "planar"                 # planar | pbd | mixed
    spec: Dict[str, Any] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    relations_used: Dict[str, str] = field(default_factory=dict)
    unsupported: List[Dict[str, str]] = field(default_factory=list)

    def to_json(self):
        return {"kind": self.kind, "spec": self.spec, "notes": self.notes,
                "relations_used": self.relations_used, "unsupported": self.unsupported}


def _sv(ent: Entity, key: str, default: float = 0.0) -> float:
    st = ent.state or {}
    if key in st:
        v = st[key]
        if isinstance(v, (int, float)):
            return float(v)
        try:
            return parse_quantity(v).value
        except ValueError:
            return default
    return default


def _pv(ent: Entity, key: str, default: Optional[float] = None) -> Optional[float]:
    if key in (ent.properties or {}):
        return ent.properties[key].value
    return default


def _numv(v, default: float = 0.0) -> float:
    """数值或带单位字符串 -> SI 数值。"""
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return parse_quantity(v).value
    except Exception:
        return default


def _size(g, key="size", default=(0.1, 0.1)):
    v = g.get(key) or list(default)
    if not isinstance(v, (list, tuple)):
        v = [v]
    out = [_numv(x, default[i] if i < len(default) else 0.1) for i, x in enumerate(v)]
    while len(out) < 2:
        out.append(out[-1] if out else 0.1)
    return out


def _radius(ent: Entity) -> float:
    g = ent.geometry or {}
    t = g.get("type")
    if t == "box":
        sz = _size(g)
        return math.hypot(sz[0], sz[1]) / 2.0
    return _numv(g.get("radius"), 0.05)


def _anchor(ent: Entity, rel: Relation, which: str) -> Tuple[float, float]:
    """取铰点:优先关系 attrs.ra/rb,其次实体属性 anchor,最后 (0,0)。"""
    a = rel.attrs or {}
    key = f"r{which}"
    if key in a:
        v = a[key]
        return (float(v[0]), float(v[1]))
    av = _pv(ent, "anchor")
    if av is not None:
        return (float(av), 0.0)
    return (0.0, 0.0)


def _color(ent: Entity, default: str) -> str:
    c = ent.raw.get("color")
    return c if isinstance(c, str) else default


def lower(model: Model, plan: Plan, assume_dynamic: bool = False,
          dt: float = 0.002) -> LowerResult:
    """编译成引擎程序。

    assume_dynamic=True 时忽略保真度选择,一律使用动力学实现(用于 plan 预览);
    正式 run 时按选择结果降级 —— 静态档的关系不会进入动力学场景,
    因此依赖它的谓词会如实判为 UNKNOWN。
    """
    res = LowerResult()
    grav = model.gravity()

    rigid = [e for e in model.entities.values() if e.dof == "lumped_rigid"]
    soft = [e for e in model.entities.values() if e.dof == "pointwise"]
    res.kind = "mixed" if (rigid and soft) else ("pbd" if soft else "planar")

    spec: Dict[str, Any] = {"gravity": [grav[0], grav[1]], "iterations": 12}
    bodies: List[Dict[str, Any]] = []
    constraints: List[Dict[str, Any]] = []
    limits: List[Dict[str, Any]] = []
    motors: List[Dict[str, Any]] = []
    springs: List[Dict[str, Any]] = []
    loads: List[Dict[str, Any]] = []
    particles: List[Dict[str, Any]] = []
    pcons: List[Dict[str, Any]] = []
    pins: List[Dict[str, Any]] = []
    obstacles: List[Dict[str, Any]] = []
    grasps: List[Dict[str, Any]] = []

    # ---------------- 实体 -> 刚体 / 质点
    for e in rigid:
        m = _pv(e, "mass", 1.0) or 1.0
        r = _radius(e)
        inertia = _pv(e, "ixx", None) or max(1e-6, m * r * r / 2.0)
        bodies.append({
            "id": e.id, "mass": m, "inertia": inertia,
            "x": _sv(e, "x", 0.0), "y": _sv(e, "y", 0.0), "theta": _sv(e, "theta", 0.0),
            "vx": _sv(e, "vx", 0.0), "vy": _sv(e, "vy", 0.0), "omega": _sv(e, "omega", 0.0),
            "radius": r, "shape": e.geometry, "color": _color(e, "#4f9cff"),
        })

    soft_index: Dict[str, int] = {}
    for e in soft:
        g = e.geometry or {}
        base = len(particles)
        if g.get("type") == "grid":
            nx = int(g.get("nx", 10))
            ny = int(g.get("ny", 10))
            sz = _size(g, default=(0.2, 0.2))
            sx, sy = sz[0], sz[1]
            x0 = _sv(e, "x", 0.0)
            y0 = _sv(e, "y", 0.0)
            for iy in range(ny):
                for ix in range(nx):
                    px = x0 + sx * (ix / max(1, nx - 1) - 0.5)
                    py = y0 + sy * (iy / max(1, ny - 1) - 0.5)
                    particles.append({"x": px, "y": py, "inv_m": 1.0, "radius": 0.004})
            idx = lambda ix, iy: base + iy * nx + ix
            for iy in range(ny):
                for ix in range(nx):
                    if ix + 1 < nx:
                        pcons.append({"i": idx(ix, iy), "j": idx(ix + 1, iy),
                                      "rest": sx / max(1, nx - 1), "stiffness": 1.0})
                    if iy + 1 < ny:
                        pcons.append({"i": idx(ix, iy), "j": idx(ix, iy + 1),
                                      "rest": sy / max(1, ny - 1), "stiffness": 1.0})
                    if ix + 1 < nx and iy + 1 < ny:
                        pcons.append({"i": idx(ix, iy), "j": idx(ix + 1, iy + 1),
                                      "rest": math.hypot(sx / max(1, nx - 1), sy / max(1, ny - 1)),
                                      "stiffness": 0.3})
                        pcons.append({"i": idx(ix + 1, iy), "j": idx(ix, iy + 1),
                                      "rest": math.hypot(sx / max(1, nx - 1), sy / max(1, ny - 1)),
                                      "stiffness": 0.3})
            for p in (e.raw.get("pins") or []):
                if isinstance(p, list) and len(p) == 2:
                    pins.append({"ix": int(p[0]), "iy": int(p[1])})
        else:  # pointcloud
            pts = g.get("points") or []
            for p in pts:
                particles.append({"x": _numv(p[0]), "y": _numv(p[1]), "inv_m": 1.0,
                                  "radius": 0.004})
        soft_index[e.id] = base

    # ---------------- 关系 -> 约束
    def _dyn_ok(rid: str, rtype: str) -> bool:
        """该关系是否应当以动力学实现进入场景。"""
        if assume_dynamic:
            return True
        rt = RELATION_TYPES.get(rtype)
        if rt is None:
            return True
        if not any(i.dynamic for i in rt.implementations):
            return True          # 该类型没有动力学实现(如 support/sensor),始终进入
        sel = plan.selections.get(rid)
        if sel is None or sel.impl is None:
            return True
        impl = rt.impl(sel.impl)
        return bool(impl and impl.dynamic)

    for rid, rel in model.relations.items():
        sel = plan.selections.get(rid)
        impl_id = sel.impl if sel else None
        res.relations_used[rid] = impl_id or "(none)"
        rt = rel.type
        dynamic = _dyn_ok(rid, rt)
        ents = [model.entity(e) for e in rel.between]
        a = ents[0] if ents else None
        b = ents[1] if len(ents) > 1 else None

        if rt == "support" and a is not None:
            jt = rel.p("joint_type")
            jt_val = int(jt.value) if jt is not None else 0
            pt = (rel.attrs or {}).get("point")
            if pt is None:
                pt = (_sv(a, "x", 0.0), _sv(a, "y", 0.0))
            pt = (_numv(pt[0]), _numv(pt[1]))
            if jt_val == 1:
                constraints.append({"type": "hinge_world", "a": a.id, "point": list(pt)})
            else:
                constraints.append({"type": "fixed_world", "a": a.id, "point": list(pt),
                                    "theta": _sv(a, "theta", 0.0)})

        elif rt == "rigid_joint" and a is not None and b is not None and dynamic:
            jt = rel.p("joint_type")
            jt_val = int(jt.value) if jt is not None else 0
            ra = _anchor(a, rel, "a")
            rb = _anchor(b, rel, "b")
            if jt_val == 1:
                axis = _numv((rel.attrs or {}).get("axis", 0.0))
                constraints.append({"type": "prismatic", "a": a.id, "b": b.id,
                                    "ra": list(ra), "rb": list(rb), "axis": axis})
            elif jt_val == 2:
                constraints.append({"type": "revolute", "a": a.id, "b": b.id,
                                    "ra": list(ra), "rb": list(rb)})
                constraints.append({"type": "gear", "a": a.id, "b": b.id, "ratio": 1.0})
            else:
                constraints.append({"type": "revolute", "a": a.id, "b": b.id,
                                    "ra": list(ra), "rb": list(rb)})
            lo = rel.p("limit_lo")
            hi = rel.p("limit_hi")
            if lo is not None or hi is not None:
                limits.append({"a": a.id, "b": b.id,
                               "lo": lo.value if lo is not None else None,
                               "hi": hi.value if hi is not None else None})

        elif rt == "transmission" and a is not None and b is not None and dynamic:
            ratio = rel.p("ratio")
            eff = rel.p("efficiency")
            mt = rel.p("max_torque")
            bl = rel.p("backlash")
            constraints.append({
                "type": "gear", "a": a.id, "b": b.id,
                "ratio": ratio.value if ratio is not None else 1.0,
                "efficiency": eff.value if eff is not None else 1.0,
                "max_torque": mt.value if mt is not None else None,
                "backlash": bl.value if bl is not None else 0.0,
            })
            attrs = rel.attrs or {}
            if attrs.get("load_torque"):
                loads.append({"id": f"{rid}_load", "body": b.id,
                              "torque": _numv(attrs["load_torque"])})
            if attrs.get("load_force"):
                loads.append({"id": f"{rid}_loadf", "body": b.id,
                              "force": _numv(attrs["load_force"])})

        elif rt == "actuation":
            mt = rel.p("max_torque")
            cl = rel.p("control_law")
            target = rel.p("target")
            attrs = rel.attrs or {}
            m_spec: Dict[str, Any] = {
                "id": rid,
                "max_torque": mt.value if mt is not None else 10.0,
                "control_law": "angle",
                "target": float(target.value) if target is not None
                          else _numv(attrs.get("target", 0.0)),
                "max_speed": _numv(attrs.get("max_speed", 6.0)),
                "ramp": _numv(attrs.get("ramp", 0.0)),
                "actuated": bool(dynamic),
                "_attrs": dict(attrs),
            }
            if cl is not None and int(cl.value) == 1:
                m_spec["control_law"] = "speed"
            elif cl is not None and int(cl.value) == 2:
                m_spec["control_law"] = "torque"
            jid = attrs.get("joint")
            if jid and jid in model.relations:
                jrel = model.relations[jid]
                jents = [model.entity(e) for e in jrel.between]
                if len(jents) == 2 and jents[0] and jents[1]:
                    m_spec["a"] = jents[0].id
                    m_spec["b"] = jents[1].id
                    m_spec["ra"] = list(_anchor(jents[0], jrel, "a"))
                    m_spec["rb"] = list(_anchor(jents[1], jrel, "b"))
                    m_spec["joint_id"] = jid
                    lo = jrel.p("limit_lo")
                    hi = jrel.p("limit_hi")
                    m_spec["limits"] = [lo.value if lo is not None else None,
                                        hi.value if hi is not None else None]
            elif b is not None and a is not None:
                m_spec["a"] = a.id
                m_spec["b"] = b.id
            elif a is not None:
                m_spec["a"] = a.id
                m_spec["b"] = None
            if "a" in m_spec:
                ua = m_spec.pop("_attrs", {}) or {}
                for k in ("kp", "kd", "ki", "max_speed"):
                    if k in ua:
                        m_spec[k] = _numv(ua[k])
                _autotune_motor(model, m_spec, dt)
                motors.append(m_spec)

        elif rt == "elastic" and a is not None and dynamic:
            k = rel.p("stiffness")
            c = rel.p("damping")
            rest = rel.p("rest_length")
            springs.append({
                "id": rid, "a": a.id, "b": b.id if b else None,
                "ra": list(_anchor(a, rel, "a")),
                "rb": list(_anchor(b, rel, "b")) if b else (0.0, 0.0),
                "k": k.value if k is not None else 100.0,
                "c": c.value if c is not None else 0.0,
                "rest": rest.value if rest is not None else 0.1,
            })

        elif rt == "grasp" and a is not None and b is not None:
            thr = rel.p("threshold")
            mu = rel.p("friction")
            hold = rel.p("hold_force")
            grasps.append({
                "id": rid,
                "body": a.id if a.dof == "lumped_rigid" else b.id,
                "entity": b.id if a.dof == "lumped_rigid" else a.id,
                "threshold": thr.value if thr is not None else 0.0,
                "friction": mu.value if mu is not None else 0.4,
                "hold_force": hold.value if hold is not None else 0.0,
            })
        elif rt == "contact" and dynamic:
            mu = rel.p("friction")
            kn = rel.p("normal_stiffness")
            cn = rel.p("normal_damping")
            if a is not None and b is not None:
                if a.dof == "lumped_rigid" and b.dof == "lumped_rigid":
                    constraints.append({
                        "type": "contact", "a": a.id, "b": b.id,
                        "mu": mu.value if mu is not None else 0.3,
                        "kn": kn.value if kn is not None else 20000.0,
                        "cn": cn.value if cn is not None else 200.0,
                    })
                elif a.dof == "lumped_rigid" and b.dof == "pointwise":
                    obstacles.append({"body": a.id, "entity": b.id})
                elif b.dof == "lumped_rigid" and a.dof == "pointwise":
                    obstacles.append({"body": b.id, "entity": a.id})
        else:
            if impl_id and not dynamic:
                res.unsupported.append({
                    "relation": rid, "type": rt, "impl": impl_id,
                    "note": "所选实现为静态档,不进入动力学场景;依赖它的谓词将判为 UNKNOWN",
                })
            elif impl_id:
                res.unsupported.append({
                    "relation": rid, "type": rt, "impl": impl_id,
                    "note": "该关系在当前引擎中无动态实现,只参与静态/解析判定",
                })

    # ---------------- 逆运动学链(若 query.reach 存在)
    ik = _build_ik(model, motors)
    if ik:
        spec["ik"] = ik

    # ---------------- 模式:动力学 vs 纯运动学
    # 若所有刚体副都停留在运动学档,且存在可达性查询 -> 走运动学引擎(更快更准)
    def _sel_dynamic(r: str) -> bool:
        sel = plan.selections.get(r)
        if sel is None or sel.impl is None:
            return False
        rt = RELATION_TYPES.get(model.relations[r].type)
        if rt is None:
            return False
        impl = rt.impl(sel.impl)
        return bool(impl and impl.dynamic)

    has_dynamic_joint = any(_sel_dynamic(r) for r, rel in model.relations.items()
                            if rel.type == "rigid_joint")
    has_dynamic_other = any(_sel_dynamic(r) for r, rel in model.relations.items()
                             if rel.type in ("contact", "transmission", "actuation",
                                             "elastic", "grasp"))
    if ik and not has_dynamic_joint and not has_dynamic_other:
        spec["mode"] = "kinematic"
        res.kind = "kinematic"
    else:
        spec["mode"] = "dynamic"

    # ---------------- 固定点(pins)
    for e in soft:
        g = e.geometry or {}
        if g.get("type") == "grid":
            nx = int(g.get("nx", 10))
            ny = int(g.get("ny", 10))
            sz = _size(g, default=(0.2, 0.2))
            sx, sy = sz[0], sz[1]
            x0 = _sv(e, "x", 0.0)
            y0 = _sv(e, "y", 0.0)
            pin_list = e.raw.get("pins") or []
            for pin in pin_list:
                ix, iy = int(pin[0]), int(pin[1])
                idx = soft_index.get(e.id, 0) + iy * nx + ix
                if idx < len(particles):
                    particles[idx]["pinned"] = True
                    particles[idx]["x"] = x0 + sx * (ix / max(1, nx - 1) - 0.5)
                    particles[idx]["y"] = y0 + sy * (iy / max(1, ny - 1) - 0.5)

    spec["bodies"] = bodies
    spec["constraints"] = constraints
    spec["limits"] = limits
    spec["motors"] = motors
    spec["springs"] = springs
    spec["loads"] = loads
    spec["particles"] = particles
    spec["pconstraints"] = pcons
    spec["obstacles"] = obstacles
    spec["grasps"] = grasps
    floor = (model.space or {}).get("floor")
    if floor is not None:
        spec["floor"] = _numv(floor, 0.0)
    res.spec = spec
    return res


def _autotune_motor(model: Model, m_spec: Dict[str, Any], dt: float) -> None:
    """按关节等效惯量自动标定位置环/速度环增益(用户显式给出则不覆盖)。"""
    attrs = m_spec.get("_attrs", {}) or {}
    a = model.entity(m_spec.get("a"))
    b = model.entity(m_spec.get("b")) if m_spec.get("b") else None
    if a is None:
        return
    ia = _pv(a, "ixx", None) or 0.001
    ib = _pv(b, "ixx", None) if b is not None else None
    if ib is None:
        i_eff = ia
    else:
        i_eff = 1.0 / (1.0 / max(ia, 1e-9) + 1.0 / max(ib, 1e-9))
    dt = max(1e-4, dt)
    kp = 0.2 * i_eff / (dt * dt)
    kd = 1.8 * math.sqrt(max(kp * i_eff, 1e-12))
    ki = 0.15 * kp
    m_spec.setdefault("kp", round(kp, 6))
    m_spec.setdefault("kd", round(kd, 6))
    m_spec.setdefault("ki", round(ki, 6))
    m_spec.setdefault("ki_max", round(ki * 40, 6))


def chain_motors_last(chain_joints, motor_by_joint):
    for jid in reversed(chain_joints):
        if jid in motor_by_joint:
            return jid
    return chain_joints[0] if chain_joints else None


def _build_ik(model: Model, motors: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """从 query.reach 推出逆运动学链:根 -> ... -> 末端执行器,以及驱动它们的电机。"""
    if model.query is None:
        return None
    reach = (model.query.raw or {}).get("reach")
    if not reach:
        return None
    ee = reach.get("entity")
    target = reach.get("target")
    if not ee or not target or ee not in model.entities:
        return None

    # 子节点映射
    children: Dict[str, List[str]] = {}
    joint_of_child: Dict[str, str] = {}
    for rid, rel in model.relations.items():
        if rel.type != "rigid_joint":
            continue
        if len(rel.between) == 2:
            parent, child = rel.between
            children.setdefault(parent, []).append(child)
            joint_of_child[child] = rid

    # 从末端回溯到根
    chain_joints: List[str] = []
    cur = ee
    guard = 0
    while cur in joint_of_child and guard < 32:
        jid = joint_of_child[cur]
        chain_joints.append(jid)
        cur = model.relations[jid].between[0]
        guard += 1
    chain_joints.reverse()

    motor_by_joint = {m.get("joint_id"): m for m in motors if m.get("joint_id")}
    chain_motors = []
    for jid in chain_joints:
        m = motor_by_joint.get(jid)
        if m:
            chain_motors.append(m["id"])
    if not chain_motors:
        return None
    # 末端相对最后链节体的局部偏移(夹爪挂在最后一级连杆上)
    ee_offset = [0.0, 0.0]
    last_motor = motor_by_joint.get(chain_motors_last(chain_joints, motor_by_joint))
    last_body = last_motor.get("b") if last_motor else None
    if last_body and last_body != ee:
        for jid in chain_joints:
            jrel = model.relations[jid]
            if len(jrel.between) == 2 and jrel.between[1] == ee and jrel.between[0] == last_body:
                ra = _anchor(model.entity(jrel.between[0]), jrel, "a")
                rb = _anchor(model.entity(jrel.between[1]), jrel, "b")
                ee_offset = [ra[0] - rb[0], ra[1] - rb[1]]
                break
    waypoints = []
    for w in (model.query.raw or {}).get("trajectory", []) or []:
        if "t" in w and "target" in w:
            waypoints.append({"t": float(w["t"]),
                              "target": [float(w["target"][0]), float(w["target"][1])]})
    waypoints.sort(key=lambda w: w["t"])
    if waypoints:
        target = waypoints[-1]["target"]
    return {"chain": chain_motors, "target": [float(target[0]), float(target[1])],
            "ee": ee, "ee_offset": ee_offset, "iterations": 24, "gain": 0.6,
            "waypoints": waypoints,
            "interval": int((model.query.raw or {}).get("ik_interval", 5))}
