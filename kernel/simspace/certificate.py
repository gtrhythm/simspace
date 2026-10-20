"""证书(certificate)与断言引擎。

失败不是 pass/fail,而是带**证据**、**见证点**和**归因**的诊断:
  verdict + 数值 + 阈值 + margin + 保真度 + 假设 + 见证状态 + 证据文件 + 归因链
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .units import Quantity, parse_quantity

PASS = "PASS"
FAIL = "FAIL"
UNKNOWN = "UNKNOWN"
ERROR = "ERROR"


# ------------------------------------------------------------------ 断言解析
_TERM_RE = re.compile(
    r"^\s*(?P<lhs>[A-Za-z_][A-Za-z0-9_.]*)\s*(?P<op><=|>=|==|<|>|!=|~=|≈)\s*(?P<rhs>.+?)\s*$"
)


@dataclass
class Term:
    metric: str
    op: str
    threshold: float
    unit: str = ""

    def evaluate(self, value: Optional[float]) -> Optional[bool]:
        if value is None:
            return None
        if self.op in ("<=",):
            return value <= self.threshold
        if self.op in ("<",):
            return value < self.threshold
        if self.op in (">=",):
            return value >= self.threshold
        if self.op in (">",):
            return value > self.threshold
        if self.op in ("==", "=", "~=", "≈"):
            return abs(value - self.threshold) <= 1e-9 * max(1.0, abs(self.threshold))
        if self.op == "!=":
            return abs(value - self.threshold) > 1e-9 * max(1.0, abs(self.threshold))
        return None


@dataclass
class Assertion:
    """一个谓词的断言表达式(支持 and 组合)。"""
    raw: str
    terms: List[Term] = field(default_factory=list)
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.terms)


def parse_assertion(expr: str) -> Assertion:
    a = Assertion(raw=expr)
    text = expr.strip()
    if not text:
        a.error = "空表达式"
        return a
    parts = [p for p in re.split(r"\s+and\s+", text, flags=re.IGNORECASE) if p.strip()]
    for p in parts:
        m = _TERM_RE.match(p)
        if not m:
            a.error = f"无法解析的断言项: {p!r}"
            return a
        rhs = m.group("rhs").strip()
        try:
            qv = parse_quantity(rhs)
        except ValueError as e:
            a.error = f"阈值解析失败 {rhs!r}: {e}"
            return a
        a.terms.append(Term(m.group("lhs"), m.group("op"), qv.value, rhs))
    return a


def evaluate_assertion(a: Assertion, observables: Dict[str, float]) -> Tuple[Optional[bool], List[Term]]:
    """返回 (整体结论, 未满足的项)。指标缺失则结论为 None(=UNKNOWN)。"""
    if not a.ok:
        return None, []
    results: List[bool] = []
    failed: List[Term] = []
    for t in a.terms:
        v = observables.get(t.metric)
        r = t.evaluate(v)
        if r is None:
            return None, failed
        results.append(r)
        if not r:
            failed.append(t)
    return all(results), failed


def margin_of(a: Assertion, observables: Dict[str, float]) -> Optional[float]:
    """相对阈值的裕度(以阈值归一化)。>0 表示通过。"""
    if not a.ok:
        return None
    worst = None
    for t in a.terms:
        v = observables.get(t.metric)
        if v is None:
            return None
        if t.op in ("<", "<="):
            m = (t.threshold - v) / max(1e-12, abs(t.threshold))
        elif t.op in (">", ">="):
            m = (v - t.threshold) / max(1e-12, abs(t.threshold))
        else:
            m = -abs(v - t.threshold) / max(1e-12, abs(t.threshold))
        worst = m if worst is None else min(worst, m)
    return worst


# ------------------------------------------------------------------ 证书
@dataclass
class Evidence:
    curve: Optional[str] = None
    frame: Optional[str] = None
    mesh: Optional[str] = None
    log: Optional[str] = None
    table: Optional[str] = None
    extra: Dict[str, str] = field(default_factory=dict)

    def to_json(self):
        d = {k: v for k, v in self.__dict__.items() if v and k != "extra"}
        d.update(self.extra)
        return d


@dataclass
class Certificate:
    predicate: str
    verdict: str
    expr: str = ""
    value: Optional[float] = None
    threshold: Optional[float] = None
    margin: Optional[float] = None
    unit: str = ""
    fidelity: Dict[str, str] = field(default_factory=dict)
    assumptions: List[str] = field(default_factory=list)
    witness: Dict[str, Any] = field(default_factory=dict)
    evidence: Evidence = field(default_factory=Evidence)
    attribution: List[Dict[str, str]] = field(default_factory=list)
    saturation: List[Dict[str, Any]] = field(default_factory=list)
    reason: str = ""

    def to_json(self):
        d = {
            "predicate": self.predicate,
            "verdict": self.verdict,
            "expr": self.expr,
            "value": self.value,
            "threshold": self.threshold,
            "margin": self.margin,
            "unit": self.unit,
            "fidelity": self.fidelity,
            "assumptions": self.assumptions,
            "witness": self.witness,
            "evidence": self.evidence.to_json(),
            "attribution": self.attribution,
            "saturation": self.saturation,
        }
        if self.reason:
            d["reason"] = self.reason
        return d


@dataclass
class RunResult:
    run_id: str
    model_id: str
    status: str = "ok"            # ok | failed | invalid
    level_reached: str = "L5"
    certificates: List[Certificate] = field(default_factory=list)
    diagnostics: List[Dict[str, Any]] = field(default_factory=list)
    observables: Dict[str, float] = field(default_factory=dict)
    artifacts: Dict[str, str] = field(default_factory=dict)
    timeline: List[Dict[str, Any]] = field(default_factory=list)
    cost: Dict[str, Any] = field(default_factory=dict)
    plan: Dict[str, Any] = field(default_factory=dict)

    def to_json(self):
        return {
            "run_id": self.run_id,
            "model_id": self.model_id,
            "status": self.status,
            "level_reached": self.level_reached,
            "summary": self.summary(),
            "certificates": [c.to_json() for c in self.certificates],
            "diagnostics": self.diagnostics,
            "observables": self.observables,
            "artifacts": self.artifacts,
            "timeline": self.timeline,
            "cost": self.cost,
            "plan": self.plan,
        }

    def summary(self) -> str:
        if not self.certificates:
            return "no predicates"
        n_fail = sum(1 for c in self.certificates if c.verdict == FAIL)
        n_unk = sum(1 for c in self.certificates if c.verdict == UNKNOWN)
        n_pass = sum(1 for c in self.certificates if c.verdict == PASS)
        return f"{n_pass} passed, {n_fail} failed, {n_unk} unknown"


# ------------------------------------------------------------------ 归因
def attribute(metric: str, value: Optional[float], threshold: Optional[float],
              context: Dict[str, Any]) -> List[Dict[str, str]]:
    """规则式归因:把"指标不达标"翻译成"哪个部件/参数导致的"。"""
    out: List[Dict[str, str]] = []
    if value is None or threshold is None:
        return out
    if metric == "reach_error":
        r_max = context.get("reach_radius_max")
        d = context.get("reach_distance")
        if r_max is not None and d is not None and d > r_max:
            out.append({
                "cause": "target_out_of_reach",
                "because": f"目标距离 {d:.3f} m 超出可达半径 {r_max:.3f} m,超出 {d - r_max:.3f} m",
                "suggest": "缩短连杆/增加自由度/移动目标点",
            })
        else:
            out.append({
                "cause": "not_converged",
                "because": f"末端与目标仍差 {value:.4f} m(可达半径 {r_max if r_max else float('nan'):.3f} m,"
                           f"目标距离 {d if d else float('nan'):.3f} m),属于跟踪误差而非不可达",
                "suggest": "延长仿真时长/提高位置环增益或转矩上限/降低负载",
            })
    elif metric == "ratio_error":
        measured = context.get("measured_ratio")
        declared = context.get("declared_ratio")
        if measured is not None and declared is not None:
            out.append({
                "cause": "transmission_ratio_mismatch",
                "because": f"实测速比 {measured:.4f} 与声明 ratio {declared:.4f} 不一致",
                "suggest": "修正 params.ratio 或检查轮齿数",
            })
    elif metric == "jam":
        t = context.get("jam_time")
        tau = context.get("jam_torque")
        tau_max = context.get("max_torque")
        if t is not None:
            msg = f"在 t={t:.3f} s 出现卡死"
            if tau is not None and tau_max is not None:
                msg += f",传递转矩 {tau:.2f} N·m 达到上限 {tau_max:.2f} N·m"
            out.append({"cause": "jam", "because": msg, "suggest": "降低负载/提高传动比/减小加速度"})
    elif metric in ("slip_margin", "friction_margin"):
        fn = context.get("normal_force")
        need = context.get("required_force")
        mu = context.get("friction")
        if fn is not None and need is not None:
            msg = f"法向力 {fn:.2f} N 不足以维持所需 {need:.2f} N"
            if mu is not None:
                msg += f"(摩擦系数 μ={mu:.2f})"
            out.append({"cause": "insufficient_friction",
                        "because": msg,
                        "suggest": "增大夹持力/提高摩擦系数/加大接触面积"})
    elif metric == "joint_margin":
        jid = context.get("worst_joint")
        lim = context.get("worst_joint_limit")
        val = context.get("worst_joint_value")
        if jid:
            msg = f"关节 {jid} 越限"
            if lim is not None and val is not None:
                msg += f"(限位 {lim:.3f}, 实际 {val:.3f})"
            out.append({"cause": "joint_limit_violation", "because": msg,
                        "suggest": "增加限位范围/调整目标位姿/改用更紧凑的轨迹"})
    elif metric in ("max_slip", "slip"):
        out.append({"cause": "slip_detected", "because": f"最大滑移 {value:.4f} m",
                    "suggest": "提高夹持力或摩擦系数"})
    elif metric in ("t_completion", "t_reach"):
        if context.get("horizon") is not None and value is not None:
            out.append({
                "cause": "task_timeout",
                "because": f"在 {context['horizon']:.2f} s 内未完成(最后 t={value:.3f} s)",
                "suggest": "放宽时限/提高执行器功率/缩短路径",
            })
    return out
