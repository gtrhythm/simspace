"""内置求解器引擎。

M0 内置两个引擎:
  * planar  —— 平面刚体(2D):刚体 + 转动/移动/固定副 + 铰接地 + 电机 + 弹簧 + 齿轮 + 圆接触
  * pbd     —— 质点/布料:Verlet 积分 + 距离约束投影 + 圆形障碍碰撞

两者都是 XPBD 风格(位置级投影 + 由拉格朗日乘子反推约束力),
这带来一个好处:**约束力矩可以直接作为可观测量**(λ/dt²),用于堵转/卡死判定。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

TAU = 2.0 * math.pi


# ================================================================== 刚体
class Body:
    def __init__(self, spec: Dict[str, Any]):
        self.id: str = spec["id"]
        self.m: float = max(1e-9, float(spec.get("mass", 1.0)))
        self.inv_m: float = 1.0 / self.m
        self.I: float = max(1e-9, float(spec.get("inertia", self.m * 0.01)))
        self.inv_I: float = 1.0 / self.I
        self.x: float = float(spec.get("x", 0.0))
        self.y: float = float(spec.get("y", 0.0))
        self.th: float = float(spec.get("theta", 0.0))
        self.vx: float = float(spec.get("vx", 0.0))
        self.vy: float = float(spec.get("vy", 0.0))
        self.w: float = float(spec.get("omega", 0.0))
        self.xp = self.x
        self.yp = self.y
        self.thp = self.th
        self.fx = 0.0
        self.fy = 0.0
        self.tq = 0.0
        self.radius: float = float(spec.get("radius", 0.05))
        self.shape: Dict[str, Any] = spec.get("shape") or {"type": "circle", "radius": self.radius}
        self.color: str = spec.get("color", "#4f9cff")
        self.fixed: bool = bool(spec.get("fixed", False))

    def rot(self, p: Tuple[float, float]) -> Tuple[float, float]:
        c, s = math.cos(self.th), math.sin(self.th)
        return (self.x + c * p[0] - s * p[1], self.y + s * p[0] + c * p[1])

    def to_world(self, p: Tuple[float, float]) -> Tuple[float, float]:
        c, s = math.cos(self.th), math.sin(self.th)
        return (self.x + c * p[0] - s * p[1], self.y + s * p[0] + c * p[1])

    def to_local(self, p: Tuple[float, float]) -> Tuple[float, float]:
        c, s = math.cos(self.th), math.sin(self.th)
        dx, dy = p[0] - self.x, p[1] - self.y
        return (c * dx + s * dy, -s * dx + c * dy)

    def point_vel(self, p: Tuple[float, float]) -> Tuple[float, float]:
        c, s = math.cos(self.th), math.sin(self.th)
        rx, ry = c * p[0] - s * p[1], s * p[0] + c * p[1]
        return (self.vx - self.w * ry, self.vy + self.w * rx)

    def add_force_at(self, fx: float, fy: float, p: Optional[Tuple[float, float]] = None):
        self.fx += fx
        self.fy += fy
        if p is not None:
            rx = p[0] - self.x
            ry = p[1] - self.y
            self.tq += rx * fy - ry * fx

    def add_torque(self, tq: float):
        self.tq += tq

    def state(self) -> Dict[str, float]:
        return {"x": self.x, "y": self.y, "theta": self.th,
                "vx": self.vx, "vy": self.vy, "omega": self.w}


# ================================================================== 约束
class Constraint:
    def solve(self, bodies: Dict[str, Body], dt: float) -> None:
        raise NotImplementedError

    def force(self) -> float:
        return 0.0


class Revolute(Constraint):
    """两个刚体在各自局部锚点处铰接(2 个位置约束)。"""

    def __init__(self, a: str, b: Optional[str], ra: Tuple[float, float],
                 rb: Tuple[float, float], compliance: float = 0.0,
                 limit_lo: Optional[float] = None, limit_hi: Optional[float] = None):
        self.a, self.b = a, b
        self.ra, self.rb = ra, rb
        self.compliance = compliance
        self.limit_lo, self.limit_hi = limit_lo, limit_hi
        self.lam = 0.0
        self.lam_limit = 0.0

    def _pts(self, bodies):
        ba = bodies[self.a]
        pa = ba.to_world(self.ra)
        if self.b is None:
            return ba, pa, None, pa
        bb = bodies[self.b]
        pb = bb.to_world(self.rb)
        return ba, pa, bb, pb

    def solve(self, bodies, dt):
        """块求解(2x2 有效质量矩阵)。

        把 C = p_a - p_b 当作一个 2 维块约束求解,而不是拆成两个标量约束:
        标量分裂在"转动锚点"耦合强的链式机构里会发散(实测三连杆发散)。
        """
        ba, pa, bb, pb = self._pts(bodies)
        C = np.array([pa[0] - pb[0], pa[1] - pb[1]])
        if float(np.dot(C, C)) < 1e-24:
            return
        ga = np.array([-self.ra[1], self.ra[0]])      # dC/dtheta_a
        gb = np.array([self.rb[1], -self.rb[0]])      # dC/dtheta_b
        W = np.array([[0.0, 0.0], [0.0, 0.0]])
        W += ba.inv_m * np.eye(2)
        W += ba.inv_I * np.outer(ga, ga)
        if bb is not None:
            W += bb.inv_m * np.eye(2)
            W += bb.inv_I * np.outer(gb, gb)
        det = W[0, 0] * W[1, 1] - W[0, 1] * W[1, 0]
        if abs(det) < 1e-18:
            return
        Winv = np.array([[W[1, 1], -W[0, 1]], [-W[1, 0], W[0, 0]]]) / det
        alpha = self.compliance / (dt * dt) if dt else 0.0
        dl = Winv @ (-C - alpha * self.lam)
        self.lam += float(np.dot(dl, dl))
        ba.x += ba.inv_m * dl[0]
        ba.y += ba.inv_m * dl[1]
        ba.th += ba.inv_I * float(np.dot(ga, dl))
        if bb is not None:
            bb.x -= bb.inv_m * dl[0]
            bb.y -= bb.inv_m * dl[1]
            bb.th += bb.inv_I * float(np.dot(gb, dl))

    def force(self):
        return self.lam


class AngleLock(Constraint):
    """角度锁定:theta_b - ratio*theta_a - offset = 0(齿轮传动用)。"""

    def __init__(self, a: str, b: str, ratio: float = 1.0, offset: float = 0.0,
                 compliance: float = 0.0, backlash: float = 0.0):
        self.a, self.b = a, b
        self.ratio = ratio
        self.offset = offset
        self.compliance = compliance
        self.backlash = backlash
        self.lam = 0.0
        self.lam_prev = 0.0

    def solve(self, bodies, dt):
        ba, bb = bodies[self.a], bodies[self.b]
        C = (bb.th - self.ratio * ba.th - self.offset)
        if self.backlash > 0:
            half = self.backlash / 2.0
            if -half < C < half:
                self.lam = 0.0
                return
            C = C - math.copysign(half, C)
        w = self.ratio ** 2 * ba.inv_I + bb.inv_I
        alpha = self.compliance / (dt * dt) if dt else 0.0
        if w + alpha <= 1e-12:
            return
        dl = (-C - alpha * self.lam) / (w + alpha)
        self.lam += dl
        ba.th -= ba.inv_I * self.ratio * dl
        bb.th += bb.inv_I * dl

    def force(self):
        return self.lam


class Prismatic(Constraint):
    """移动副:沿 axis 方向自由,垂直方向与相对转角锁定。"""

    def __init__(self, a: str, b: str, ra, rb, axis: float = 0.0):
        self.a, self.b = a, b
        self.ra, self.rb = ra, rb
        self.axis = axis
        self.lam = 0.0
        self.lam_angle = 0.0

    def solve(self, bodies, dt):
        ba, bb = bodies[self.a], bodies[self.b]
        pa = ba.to_world(self.ra)
        pb = bb.to_world(self.rb)
        n = np.array([-math.sin(self.axis), math.cos(self.axis)])
        C = float(np.dot(np.array([pb[0] - pa[0], pb[1] - pa[1]]), n))
        Ja = np.array([[-self.ra[1], self.ra[0]]])
        Jb = np.array([[-self.rb[1], self.rb[0]]])
        ga = float(np.dot(Ja[0], n))
        gb = float(np.dot(Jb[0], n))
        w = ba.inv_m + bb.inv_m + ga ** 2 * ba.inv_I + gb ** 2 * bb.inv_I
        if w <= 1e-12:
            return
        dl = -C / w
        self.lam += dl
        ba.x -= ba.inv_m * n[0] * dl
        ba.y -= ba.inv_m * n[1] * dl
        ba.th -= ba.inv_I * ga * dl
        bb.x += bb.inv_m * n[0] * dl
        bb.y += bb.inv_m * n[1] * dl
        bb.th += bb.inv_I * gb * dl
        # 相对转角锁定
        Ca = bb.th - ba.th
        wa = ba.inv_I + bb.inv_I
        if wa > 1e-12:
            dla = -Ca / wa
            ba.th -= ba.inv_I * dla
            bb.th += bb.inv_I * dla


class FixedToWorld(Constraint):
    """刚体固定在世界某点(不转动)。"""

    def __init__(self, body: str, point: Tuple[float, float], theta: float = 0.0):
        self.body = body
        self.point = point
        self.theta = theta
        self.lam = 0.0

    def solve(self, bodies, dt):
        b = bodies[self.body]
        Cx = b.x - self.point[0]
        Cy = b.y - self.point[1]
        Ct = b.th - self.theta
        wxy = b.inv_m
        if wxy > 1e-12:
            dlx = -Cx / wxy
            dly = -Cy / wxy
            b.x += b.inv_m * dlx
            b.y += b.inv_m * dly
        wt = b.inv_I
        if wt > 1e-12:
            dlt = -Ct / wt
            b.th += b.inv_I * dlt


class HingeToWorld(Constraint):
    """铰接到世界:位置锁定,允许转动。"""

    def __init__(self, body: str, point: Tuple[float, float]):
        self.body = body
        self.point = point
        self.lam = 0.0

    def solve(self, bodies, dt):
        b = bodies[self.body]
        Cx = b.x - self.point[0]
        Cy = b.y - self.point[1]
        w = b.inv_m
        if w <= 1e-12:
            return
        dlx = -Cx / w
        dly = -Cy / w
        b.x += b.inv_m * dlx
        b.y += b.inv_m * dly


class Limit(Constraint):
    """单边限位:相对角越界时产生 corrective impulse。"""

    def __init__(self, a: str, b: Optional[str], lo: Optional[float], hi: Optional[float],
                 offset: float = 0.0):
        self.a, self.b = a, b
        self.lo, self.hi = lo, hi
        self.offset = offset
        self.lam = 0.0
        self.hit = False

    def rel_angle(self, bodies):
        ba = bodies[self.a]
        rel = -ba.th - self.offset
        if self.b is not None:
            rel = bodies[self.b].th - ba.th - self.offset
        return rel

    def solve(self, bodies, dt):
        rel = self.rel_angle(bodies)
        ba = bodies[self.a]
        if self.hi is not None and rel > self.hi:
            C = rel - self.hi
        elif self.lo is not None and rel < self.lo:
            C = rel - self.lo
        else:
            self.hit = False
            return
        self.hit = True
        w = ba.inv_I
        if self.b is not None:
            w += bodies[self.b].inv_I
        if w <= 1e-12:
            return
        dl = -C / w
        self.lam += dl
        ba.th -= ba.inv_I * dl
        if self.b is not None:
            bodies[self.b].th += bodies[self.b].inv_I * dl


class Contact(Constraint):
    """圆-圆接触(罚函数 + 库仑摩擦)。"""

    def __init__(self, a: str, b: str, mu: float = 0.3, restitution: float = 0.0,
                 kn: float = 20000.0, cn: float = 200.0):
        self.a, self.b = a, b
        self.mu, self.restitution = mu, restitution
        self.kn, self.cn = kn, cn
        self.normal_force = 0.0
        self.slip = 0.0
        self.active = False

    def solve(self, bodies, dt):
        ba, bb = bodies[self.a], bodies[self.b]
        dx = bb.x - ba.x
        dy = bb.y - ba.y
        d = math.hypot(dx, dy)
        rsum = ba.radius + bb.radius
        pen = rsum - d
        self.active = pen > 0
        if not self.active:
            self.normal_force = 0.0
            self.slip = 0.0
            return
        nx, ny = (dx / d, dy / d) if d > 1e-9 else (0.0, 1.0)
        va = ba.point_vel((ba.x, ba.y))
        vb = bb.point_vel((bb.x, bb.y))
        rvx, rvy = vb[0] - va[0], vb[1] - va[1]
        vn = rvx * nx + rvy * ny
        # 罚法向力(阻尼)
        fn = max(0.0, self.kn * pen - self.cn * vn)
        # 切向摩擦(库仑锥)
        tx, ty = -ny, nx
        vt = rvx * tx + rvy * ty
        ft_max = self.mu * fn
        ft = -ft_max * math.tanh(vt * 50.0) if ft_max > 0 else 0.0
        self.normal_force = fn
        self.slip = abs(vt) * dt
        # 施加冲量(质量加权)
        inv_sum = ba.inv_m + bb.inv_m
        if inv_sum <= 1e-12:
            return
        jx = (fn * nx + ft * tx) * dt
        jy = (fn * ny + ft * ty) * dt
        ba.x -= ba.inv_m * jx
        ba.y -= ba.inv_m * jy
        bb.x += bb.inv_m * jx
        bb.y += bb.inv_m * jy


class GearClutch(Constraint):
    """齿轮传动:速度级约束 w_b = ratio * w_a,带转矩上限(超过则打滑)。

    物理含义:类似带摩擦的离合器。传递转矩 = 冲量/dt;
    超过 max_torque 时冲量被截断 => 齿面打滑 => 可观测到 ratio_error 上升与堵转。
    """

    def __init__(self, a: str, b: str, ratio: float = 1.0, efficiency: float = 1.0,
                 max_torque: Optional[float] = None, backlash: float = 0.0):
        self.a, self.b = a, b
        self.ratio = ratio
        self.efficiency = efficiency
        self.max_torque = max_torque
        self.backlash = backlash
        self.torque = 0.0
        self.slip = 0.0
        self.slipping = False
        self.ratio_error = 0.0

    def solve(self, bodies, dt):
        pass  # 速度级约束在 step() 后处理

    def solve_velocity(self, bodies, dt):
        ba, bb = bodies[self.a], bodies[self.b]
        wrel = bb.w - self.ratio * ba.w
        if abs(wrel) < 1e-12:
            self.torque = 0.0
            return
        w = self.ratio ** 2 * ba.inv_I + bb.inv_I
        if w <= 1e-12:
            return
        J = -wrel / w
        tau = J / dt
        self.slipping = False
        if self.max_torque is not None and abs(tau) > self.max_torque:
            tau = math.copysign(self.max_torque, tau)
            J = tau * dt
            self.slipping = True
        ba.w -= ba.inv_I * self.ratio * J
        bb.w += bb.inv_I * J
        self.torque = tau
        self.slip = abs(wrel) * dt
        if abs(ba.w) > 1e-3:
            measured = bb.w / ba.w
            err = abs(measured - self.ratio) / max(1e-9, abs(self.ratio))
            self.ratio_error = max(self.ratio_error, err)


class Load:
    """恒定负载(阻力矩/阻力),施加在指定实体上,方向与运动相反。"""

    def __init__(self, spec):
        self.id = spec["id"]
        self.body = spec["body"]
        self.torque = float(spec.get("torque", 0.0))
        self.force = float(spec.get("force", 0.0))

    def apply(self, bodies):
        b = bodies.get(self.body)
        if b is None:
            return
        b.add_torque(-math.copysign(self.torque, b.w) if abs(b.w) > 1e-9 else -self.torque)
        b.add_force_at(-math.copysign(self.force, b.vx) if abs(b.vx) > 1e-9 else -self.force,
                       0.0, (b.x, b.y))


# ================================================================== 电机
class Motor:
    def __init__(self, spec):
        self.id = spec["id"]
        self.a = spec.get("a")
        self.b = spec.get("b")          # None 表示直接作用在 a 上
        self.target = float(spec.get("target", 0.0))
        self.control_law = spec.get("control_law", "angle")
        self.kp = float(spec.get("kp", 6.0))        # 位置环增益 (rad/s per rad)
        self.kd = float(spec.get("kd", 8.0))        # 速度环增益 (N*m per rad/s)
        self.max_speed = float(spec.get("max_speed", 6.0))
        self.ki_max = float(spec.get("ki_max", 50.0))
        self.actuated = bool(spec.get("actuated", True))
        self.max_torque = float(spec.get("max_torque", 10.0))
        self.torque = 0.0
        self.ra = tuple(spec.get("ra", (0.0, 0.0)))
        self.rb = tuple(spec.get("rb", (0.0, 0.0)))
        self.joint_id = spec.get("joint_id")
        self.limits = spec.get("limits")   # (lo, hi) 相对角
        self.ramp = float(spec.get("ramp", 0.0))   # 目标斜坡时间(s)
        self.ki = float(spec.get("ki", 0.0))       # 积分增益(消除重力/负载引起的静差)
        self._integ = 0.0
        self._t = 0.0
        self._target0 = self.target

    def apply(self, bodies, dt):
        """执行器模型:位置 PD(+慢积分) + 转矩限幅。

        稳定性约束(dt 显式积分):kp 决定位置刚度,kd 需满足 kd < 2I/dt;
        默认增益由 lower() 按关节等效惯量自动标定,用户可用 attrs 覆盖。
        """
        self._t += dt
        if self.ramp > 0:
            k = min(1.0, self._t / self.ramp)
            self.target = self._target0 * k
        if not self.actuated:
            return
        if self.a not in bodies:
            return
        ba = bodies[self.a]
        rel = ba.th
        wrel = ba.w
        if self.b is not None and self.b in bodies:
            bb = bodies[self.b]
            rel = bb.th - ba.th
            wrel = bb.w - ba.w
        if self.control_law == "torque":
            self.torque = max(-self.max_torque, min(self.max_torque, self.target))
            self._distribute(bodies)
            return
        if self.control_law == "speed":
            err = self.target - wrel
            tau = self.kd * err
        else:
            err = self.target - rel
            if self.limits:
                lo, hi = self.limits
                if lo is not None and self.target < lo:
                    self.target = lo
                if hi is not None and self.target > hi:
                    self.target = hi
            tau = self.kp * err - self.kd * wrel
            # 慢积分消除重力/负载静差(带抗饱和)
            if abs(tau) < 0.99 * self.max_torque or (tau >= 0) != (err >= 0):
                self._integ = max(-self.ki_max, min(self.ki_max, self._integ + err * dt))
            tau += self.ki * self._integ
        tau = max(-self.max_torque, min(self.max_torque, tau))
        self.torque = tau
        self._distribute(bodies)

    def _distribute(self, bodies):
        ta = bodies[self.a]
        if self.b is not None and self.b in bodies:
            ta.add_torque(-self.torque)
            bodies[self.b].add_torque(self.torque)
        else:
            ta.add_torque(self.torque)


class Spring:
    def __init__(self, spec):
        self.a = spec["a"]
        self.b = spec.get("b")
        self.ra = tuple(spec.get("ra", (0.0, 0.0)))
        self.rb = tuple(spec.get("rb", (0.0, 0.0)))
        self.k = float(spec.get("k", 100.0))
        self.c = float(spec.get("c", 1.0))
        self.rest = float(spec.get("rest", 0.0))
        self.force = 0.0

    def apply(self, bodies, dt):
        ba = bodies[self.a]
        pa = ba.to_world(self.ra)
        if self.b is None:
            pb = self.rb
        else:
            pb = bodies[self.b].to_world(self.rb)
        dx, dy = pb[0] - pa[0], pb[1] - pa[1]
        d = math.hypot(dx, dy)
        if d < 1e-12:
            return
        nx, ny = dx / d, dy / d
        va = ba.point_vel(pa)
        if self.b is None:
            vb = (0.0, 0.0)
        else:
            vb = bodies[self.b].point_vel(pb)
        relv = (vb[0] - va[0]) * nx + (vb[1] - va[1]) * ny
        mag = -self.k * (d - self.rest) - self.c * relv
        self.force = mag
        fx, fy = mag * nx, mag * ny
        ba.add_force_at(-fx, -fy, pa)
        if self.b is not None:
            bodies[self.b].add_force_at(fx, fy, pb)


# ================================================================== 场景
class PlanarScene:
    def __init__(self, spec: Dict[str, Any]):
        self.gravity = spec.get("gravity", [0.0, -9.80665])
        self.bodies: Dict[str, Body] = {}
        for b in spec.get("bodies", []):
            body = Body(b)
            self.bodies[body.id] = body
        self.constraints: List[Constraint] = []
        for c in spec.get("constraints", []):
            t = c["type"]
            if t == "revolute":
                self.constraints.append(Revolute(
                    c["a"], c.get("b"), tuple(c.get("ra", (0, 0))), tuple(c.get("rb", (0, 0))),
                    compliance=c.get("compliance", 0.0)))
            elif t == "prismatic":
                self.constraints.append(Prismatic(
                    c["a"], c["b"], tuple(c.get("ra", (0, 0))), tuple(c.get("rb", (0, 0))),
                    axis=c.get("axis", 0.0)))
            elif t == "fixed_world":
                self.constraints.append(FixedToWorld(c["a"], tuple(c["point"]), c.get("theta", 0.0)))
            elif t == "hinge_world":
                self.constraints.append(HingeToWorld(c["a"], tuple(c["point"])))
            elif t == "gear":
                self.constraints.append(GearClutch(
                    c["a"], c["b"], ratio=c.get("ratio", 1.0),
                    efficiency=c.get("efficiency", 1.0),
                    max_torque=c.get("max_torque"), backlash=c.get("backlash", 0.0)))
            elif t == "contact":
                self.constraints.append(Contact(
                    c["a"], c["b"], mu=c.get("mu", 0.3), restitution=c.get("restitution", 0.0),
                    kn=c.get("kn", 20000.0), cn=c.get("cn", 200.0)))
        # 限位(依赖 joint)
        for c in spec.get("limits", []):
            self.constraints.append(Limit(
                c["a"], c.get("b"), c.get("lo"), c.get("hi"), c.get("offset", 0.0)))
        self.motors = [Motor(m) for m in spec.get("motors", [])]
        self.springs = [Spring(s) for s in spec.get("springs", [])]
        self.loads = [Load(l) for l in spec.get("loads", [])]
        self.ik = spec.get("ik")
        self.time = 0.0
        self.iters = int(spec.get("iterations", 12))
        self.motor_by_id = {m.id: m for m in self.motors}

    def by_type(self, cls):
        return [c for c in self.constraints if isinstance(c, cls)]

    def step(self, dt: float):
        self.time += dt
        self._ik_counter = getattr(self, "_ik_counter", 0) + 1
        if self._ik_counter >= int(self.ik.get("interval", 5) if self.ik else 5):
            self._ik_counter = 0
            self.solve_ik()
        for b in self.bodies.values():
            b.fx = 0.0
            b.fy = 0.0
            b.tq = 0.0
        for b in self.bodies.values():
            b.fy += b.m * self.gravity[1]
        for m in self.motors:
            m.apply(self.bodies, dt)
        for s in self.springs:
            s.apply(self.bodies, dt)
        for l in self.loads:
            l.apply(self.bodies)
        for b in self.bodies.values():
            if b.fixed:
                b.vx = b.vy = b.w = 0.0
                continue
            b.vx += dt * b.fx * b.inv_m
            b.vy += dt * b.fy * b.inv_m
            b.w += dt * b.tq * b.inv_I
            b.xp, b.yp, b.thp = b.x, b.y, b.th
            b.x += dt * b.vx
            b.y += dt * b.vy
            b.th += dt * b.w
        for _ in range(self.iters):
            for c in self.constraints:
                c.solve(self.bodies, dt)
        for b in self.bodies.values():
            if b.fixed:
                continue
            b.vx = (b.x - b.xp) / dt
            b.vy = (b.y - b.yp) / dt
            b.w = (b.th - b.thp) / dt
        for c in self.constraints:
            if isinstance(c, GearClutch):
                c.solve_velocity(self.bodies, dt)

    def _fk_chain(self, chain, angles):
        """链式正解:用电机目标角算末端位置(与积分状态解耦,便于纯运动学 CCD)。"""
        m0 = self.motor_by_id.get(chain[0])
        if m0 is None or m0.a not in self.bodies:
            return None, None, []
        root = self.bodies[m0.a]
        p = np.array([root.x, root.y])
        th = root.th
        joints = []
        for mid, ang in zip(chain, angles):
            m = self.motor_by_id.get(mid)
            if m is None or m.a not in self.bodies:
                return None, None, []
            a = self.bodies[m.a]
            if m.a not in self.bodies:
                return None, None, []
            # 父刚体位姿:链条上第一个用实际状态,其余用 FK 递推
            if len(joints) == 0:
                pa = np.array([a.x, a.y])
                tha = a.th
            else:
                pa, tha = joints[-1][3], joints[-1][2]
            thb = tha + ang
            ra = np.array(m.ra)
            rb = np.array(m.rb)
            Ra = np.array([[math.cos(tha), -math.sin(tha)], [math.sin(tha), math.cos(tha)]])
            Rb = np.array([[math.cos(thb), -math.sin(thb)], [math.sin(thb), math.cos(thb)]])
            pj = pa + Ra @ ra                      # 关节世界位置
            pb = pj - Rb @ rb                      # 子刚体位置
            joints.append((mid, pj, thb, pb))
            p, th = pb, thb
        off = self.ik.get("ee_offset") or [0.0, 0.0]
        R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
        return p + R @ np.array([float(off[0]), float(off[1])]), th, joints

    def relax(self, iterations: int = 80) -> float:
        """初始状态投影:先把位置约束满足掉,避免第一步产生巨大修正速度。

        返回最大位移(米/弧度),用于向用户报告"初始状态与约束不一致"。
        """
        start = {bid: (b.x, b.y, b.th) for bid, b in self.bodies.items()}
        for _ in range(iterations):
            for c in self.constraints:
                if isinstance(c, GearClutch):
                    continue
                c.solve(self.bodies, 1.0)
        worst = 0.0
        for bid, b in self.bodies.items():
            s0 = start[bid]
            worst = max(worst, math.hypot(b.x - s0[0], b.y - s0[1]), abs(b.th - s0[2]))
            b.xp, b.yp, b.thp = b.x, b.y, b.th
        return worst

    def apply_ik_pose(self) -> bool:
        """把逆运动学解直接落到刚体位姿上(运动学档使用)。"""
        if not self.ik:
            return False
        chain = self.ik.get("chain", [])
        ee = self.ik.get("ee")
        if not chain or ee not in self.bodies:
            return False
        self.solve_ik()
        angles = [self.motor_by_id[m].target for m in chain if m in self.motor_by_id]
        if len(angles) != len(chain):
            return False
        e, th, joints = self._fk_chain(chain, angles)
        if e is None:
            return False
        for mid, ang in zip(chain, angles):
            m = self.motor_by_id.get(mid)
            if m is None or m.b not in self.bodies:
                continue
            b = self.bodies[m.b]
            b.x, b.y, b.th = b.x, b.y, b.th
        for i, mid in enumerate(chain):
            m = self.motor_by_id.get(mid)
            if m is None or m.b not in self.bodies:
                continue
            b = self.bodies[m.b]
            b.x = float(joints[i][3][0])
            b.y = float(joints[i][3][1])
            b.th = float(joints[i][2])
        g = self.bodies[ee]
        g.x = float(e[0])
        g.y = float(e[1])
        g.th = th
        return True

    def _ik_target(self):
        """按时间在路点之间插值出逆运动学目标(支持"先下降再抬升"这类任务轨迹)。"""
        wps = self.ik.get("waypoints") or []
        if not wps:
            return np.array([float(self.ik["target"][0]), float(self.ik["target"][1])])
        t = self.time
        if t <= wps[0]["t"]:
            p = wps[0]["target"]
            return np.array([float(p[0]), float(p[1])])
        for i in range(len(wps) - 1):
            a, b = wps[i], wps[i + 1]
            if a["t"] <= t <= b["t"]:
                span = max(1e-9, b["t"] - a["t"])
                k = (t - a["t"]) / span
                # 平滑插值
                k = k * k * (3 - 2 * k)
                return np.array([float(a["target"][0]) + (float(b["target"][0]) - float(a["target"][0])) * k,
                                 float(a["target"][1]) + (float(b["target"][1]) - float(a["target"][1])) * k])
        p = wps[-1]["target"]
        return np.array([float(p[0]), float(p[1])])

    def solve_ik(self):
        """CCD 逆运动学(基于链式正解,纯运动学,不受积分误差影响)。"""
        if not self.ik:
            return
        chain = self.ik.get("chain", [])
        target = self.ik.get("target")
        ee = self.ik.get("ee")
        if not chain or target is None or ee not in self.bodies:
            return
        tgt = self._ik_target()
        gain = float(self.ik.get("gain", 0.6))
        angles = [self.motor_by_id[m].target for m in chain if m in self.motor_by_id]
        if len(angles) != len(chain):
            return
        for _ in range(int(self.ik.get("iterations", 24))):
            e, _, joints = self._fk_chain(chain, angles)
            if e is None:
                return
            for i in range(len(chain) - 1, -1, -1):
                e, _, joints = self._fk_chain(chain, angles)
                if e is None:
                    return
                pj = joints[i][1]
                v1 = e - pj
                v2 = tgt - pj
                n1 = float(np.linalg.norm(v1))
                n2 = float(np.linalg.norm(v2))
                if n1 < 1e-9 or n2 < 1e-9:
                    continue
                cross = float(v1[0] * v2[1] - v1[1] * v2[0])
                dot = float(np.dot(v1, v2))
                ang = math.atan2(cross, dot)
                step = max(-0.25, min(0.25, ang * gain))
                angles[i] += step
                m = self.motor_by_id[chain[i]]
                if m.limits:
                    lo, hi = m.limits
                    if lo is not None and angles[i] < lo:
                        angles[i] = lo
                    if hi is not None and angles[i] > hi:
                        angles[i] = hi
        for mid, ang in zip(chain, angles):
            m = self.motor_by_id.get(mid)
            if m is not None:
                m.target = ang

    def snapshot(self) -> Dict[str, Any]:
        return {
            "bodies": {bid: b.state() for bid, b in self.bodies.items()},
            "contacts": {f"{c.a}|{c.b}": {"n": c.normal_force, "slip": c.slip, "active": c.active}
                         for c in self.by_type(Contact)},
            "gears": {f"{c.a}|{c.b}": {"torque": c.lam / (1.0) if False else c.lam}
                      for c in self.by_type(AngleLock)},
            "motors": {m.id: {"torque": m.torque} for m in self.motors},
        }


def simulate_planar(spec: Dict[str, Any], horizon: float, dt: float,
                    record_every: int = 1) -> Dict[str, Any]:
    scene = PlanarScene(spec)
    relax_err = scene.relax()
    n = max(1, int(horizon / dt))
    frames = []
    contacts = scene.by_type(Contact)
    gears = scene.by_type(GearClutch)
    torque_hist = {f"{g.a}|{g.b}": [] for g in gears}
    slip_hist = {f"{g.a}|{g.b}": [] for g in gears}
    for i in range(n + 1):
        t = i * dt
        if i % record_every == 0:
            frames.append({
                "t": t,
                "bodies": {bid: b.state() for bid, b in scene.bodies.items()},
                "contacts": {f"{c.a}|{c.b}": {"n": c.normal_force, "slip": c.slip,
                                              "active": c.active} for c in contacts},
                "motors": {m.id: {"torque": m.torque} for m in scene.motors},
                "gears": {f"{g.a}|{g.b}": {"torque": g.torque, "slip": g.slip,
                                           "slipping": g.slipping,
                                           "ratio_error": g.ratio_error}
                          for g in gears},
            })
        if i == n:
            break
        scene.step(dt)
        for g in gears:
            torque_hist[f"{g.a}|{g.b}"].append(g.torque)
            slip_hist[f"{g.a}|{g.b}"].append(g.slip)
    return {
        "engine": "planar",
        "frames": frames,
        "relax_error": relax_err,
        "gear_torque": torque_hist,
        "gear_slip": slip_hist,
        "joint_limits": {f"{l.a}|{l.b or '-'}": {"hit": l.hit} for l in scene.by_type(Limit)},
        "final": {bid: b.state() for bid, b in scene.bodies.items()},
    }


# ================================================================== PBD 质点
class Particle:
    __slots__ = ("id", "x", "y", "px", "py", "vx", "vy", "inv_m", "pinned", "radius")

    def __init__(self, i, x, y, inv_m, pinned=False, radius=0.002):
        self.id = i
        self.x, self.y = x, y
        self.px, self.py = x, y
        self.vx = self.vy = 0.0
        self.inv_m = inv_m
        self.pinned = pinned
        self.radius = radius


def simulate_pbd(spec: Dict[str, Any], horizon: float, dt: float,
                 record_every: int = 1) -> Dict[str, Any]:
    gravity = spec.get("gravity", [0.0, -9.80665])
    parts: List[Particle] = []
    for p in spec.get("particles", []):
        parts.append(Particle(len(parts), p["x"], p["y"], p.get("inv_m", 1.0),
                              p.get("pinned", False), p.get("radius", 0.002)))
    cons = spec.get("constraints", [])
    obstacles = spec.get("obstacles", [])
    iters = int(spec.get("iterations", 8))
    n = max(1, int(horizon / dt))
    frames = []
    for i in range(n + 1):
        t = i * dt
        if i % record_every == 0:
            frames.append({
                "t": t,
                "particles": [[p.x, p.y] for p in parts],
                "pinned": [p.pinned for p in parts],
            })
        if i == n:
            break
        for p in parts:
            if p.pinned:
                continue
            p.px, p.py = p.x, p.y
            p.vy += gravity[1] * dt
            p.vx += gravity[0] * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
        for _ in range(iters):
            for c in cons:
                i0, i1 = c["i"], c["j"]
                p0, p1 = parts[i0], parts[i1]
                dx = p1.x - p0.x
                dy = p1.y - p0.y
                d = math.hypot(dx, dy)
                rest = c.get("rest", 0.0)
                if d < 1e-12:
                    continue
                diff = (d - rest) / d * c.get("stiffness", 1.0)
                wsum = p0.inv_m + p1.inv_m
                if wsum <= 1e-12:
                    continue
                cx = dx * diff / wsum
                cy = dy * diff / wsum
                if not p0.pinned:
                    p0.x += cx * p0.inv_m
                    p0.y += cy * p0.inv_m
                if not p1.pinned:
                    p1.x -= cx * p1.inv_m
                    p1.y -= cy * p1.inv_m
            for ob in obstacles:
                ox, oy, orad = ob["x"], ob["y"], ob["radius"]
                for p in parts:
                    if p.pinned:
                        continue
                    dx = p.x - ox
                    dy = p.y - oy
                    d = math.hypot(dx, dy)
                    if d < orad + p.radius and d > 1e-9:
                        push = (orad + p.radius - d) / d
                        p.x += dx * push
                        p.y += dy * push
        for p in parts:
            if p.pinned:
                continue
            p.vx = (p.x - p.px) / dt
            p.vy = (p.y - p.py) / dt
    return {"engine": "pbd", "frames": frames,
            "final": [[p.x, p.y] for p in parts]}


# ================================================================== 混合引擎
def simulate_mixed(spec: Dict[str, Any], horizon: float, dt: float,
                   record_every: int = 1) -> Dict[str, Any]:
    """刚体 + 质点耦合:质点与刚体圆碰撞(夹爪抓布这类场景)。"""
    rigid_spec = dict(spec)
    pbd_spec = {
        "gravity": spec.get("gravity", [0.0, -9.80665]),
        "particles": spec.get("particles", []),
        "constraints": spec.get("pconstraints", []),
        "obstacles": [],
        "iterations": 6,
    }
    scene = PlanarScene(rigid_spec)
    relax_err = scene.relax()
    parts: List[Particle] = []
    for p in spec.get("particles", []):
        parts.append(Particle(len(parts), p["x"], p["y"], p.get("inv_m", 1.0),
                              p.get("pinned", False), p.get("radius", 0.002)))
    pcons = spec.get("pconstraints", [])
    obst_spec = spec.get("obstacles", [])
    iters = 6
    n = max(1, int(horizon / dt))
    frames = []
    contacts = scene.by_type(Contact)
    gears = scene.by_type(GearClutch)
    grasp_state = {"hold": 0.0, "attached": 0}
    for i in range(n + 1):
        t = i * dt
        if i % record_every == 0:
            frames.append({
                "t": t,
                "bodies": {bid: b.state() for bid, b in scene.bodies.items()},
                "particles": [[p.x, p.y] for p in parts],
                "contacts": {f"{c.a}|{c.b}": {"n": c.normal_force, "slip": c.slip,
                                              "active": c.active} for c in contacts},
                "motors": {m.id: {"torque": m.torque} for m in scene.motors},
                "gears": {f"{g.a}|{g.b}": {"torque": g.torque, "slip": g.slip,
                                           "slipping": g.slipping,
                                           "ratio_error": g.ratio_error}
                          for g in gears},
                "grasp": grasp_state,
            })
        if i == n:
            break
        scene.step(dt)
        # 抓取:夹持器圆与质点重叠 -> 附着;附着点随夹持器刚体运动
        attached: Dict[int, Tuple[float, float]] = {}
        for g in spec.get("grasps", []):
            gb = scene.bodies.get(g["body"])
            if gb is None:
                continue
            radius = gb.radius + 0.02
            newly = []
            for idx, pp in enumerate(parts):
                if idx in attached:
                    continue
                if math.hypot(pp.x - gb.x, pp.y - gb.y) <= radius:
                    newly.append(idx)
            for idx in newly:
                lx, ly = gb.to_local((parts[idx].x, parts[idx].y))
                attached[idx] = (lx, ly)
        for idx, (lx, ly) in attached.items():
            gb = None
            for g in spec.get("grasps", []):
                gb = scene.bodies.get(g["body"])
                if gb is not None:
                    break
            if gb is None:
                continue
            wx, wy = gb.to_world((lx, ly))
            parts[idx].x = wx
            parts[idx].y = wy
        grasp_state = {"hold": 1.0 if attached else 0.0, "attached": len(attached)}
        # 刚体 -> 障碍圆
        obstacles = []
        for ob in obst_spec:
            b = scene.bodies.get(ob["body"])
            if b is not None:
                obstacles.append({"x": b.x, "y": b.y, "radius": b.radius})
        # 质点步进
        grav = spec.get("gravity", [0.0, -9.80665])
        for p in parts:
            if p.pinned:
                continue
            p.px, p.py = p.x, p.y
            p.vy += grav[1] * dt
            p.vx += grav[0] * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
        for _ in range(iters):
            for c in pcons:
                p0, p1 = parts[c["i"]], parts[c["j"]]
                dx = p1.x - p0.x
                dy = p1.y - p0.y
                d = math.hypot(dx, dy)
                rest = c.get("rest", 0.0)
                if d < 1e-12:
                    continue
                diff = (d - rest) / d * c.get("stiffness", 1.0)
                wsum = p0.inv_m + p1.inv_m
                if wsum <= 1e-12:
                    continue
                cx = dx * diff / wsum
                cy = dy * diff / wsum
                if not p0.pinned:
                    p0.x += cx * p0.inv_m
                    p0.y += cy * p0.inv_m
                if not p1.pinned:
                    p1.x -= cx * p1.inv_m
                    p1.y -= cy * p1.inv_m
            for ob in obstacles:
                ox, oy, orad = ob["x"], ob["y"], ob["radius"]
                for p in parts:
                    if p.pinned:
                        continue
                    dx = p.x - ox
                    dy = p.y - oy
                    d = math.hypot(dx, dy)
                    if d < orad + p.radius and d > 1e-9:
                        push = (orad + p.radius - d) / d
                        p.x += dx * push
                        p.y += dy * push
            floor = spec.get("floor")
            if floor is not None:
                for p in parts:
                    if p.pinned:
                        continue
                    if p.y < floor + p.radius:
                        p.y = floor + p.radius
        for p in parts:
            if p.pinned:
                continue
            p.vx = (p.x - p.px) / dt
            p.vy = (p.y - p.py) / dt
    return {
        "engine": "mixed",
        "frames": frames,
        "relax_error": relax_err,
        "gear_torque": {f"{g.a}|{g.b}": [] for g in gears},
        "gear_slip": {f"{g.a}|{g.b}": [] for g in gears},
        "joint_limits": {f"{l.a}|{l.b or '-'}": {"hit": l.hit} for l in scene.by_type(Limit)},
        "final": {bid: b.state() for bid, b in scene.bodies.items()},
    }


def simulate_kinematic(spec: Dict[str, Any], horizon: float, dt: float,
                       record_every: int = 1) -> Dict[str, Any]:
    """运动学档:只做逆运动学与限位判定,不积分动力学。

    对应关系类型实现 analytic_constraint(tier 0):
    "目标点在不在可达工作空间内" 是几何问题,不应该用动力学去回答。
    """
    scene = PlanarScene(spec)
    scene.relax()
    scene.apply_ik_pose()
    frames = [{
        "t": 0.0,
        "bodies": {bid: b.state() for bid, b in scene.bodies.items()},
        "contacts": {},
        "motors": {m.id: {"torque": 0.0} for m in scene.motors},
        "gears": {},
    }]
    return {
        "engine": "kinematic",
        "frames": frames,
        "relax_error": 0.0,
        "gear_torque": {},
        "gear_slip": {},
        "joint_limits": {},
        "final": {bid: b.state() for bid, b in scene.bodies.items()},
    }
