"""编排:plan / run 流水线 —— 编译错误即时返回,证据化结果回传。"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional

from . import probes
from .certificate import (
    Certificate, Evidence, FAIL, PASS, UNKNOWN, attribute,
    evaluate_assertion, margin_of, parse_assertion,
)
from .engine import simulate_kinematic, simulate_mixed, simulate_pbd, simulate_planar
from .ir import Model, load_model
from .lower import lower
from .select import build_plan
from .units import dim_str
from .verify import verify


# ------------------------------------------------------------------ plan
def plan_document(doc: Dict[str, Any], options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """静态检查 + 实现选择 + 降级预览。不跑仿真,毫秒~秒级返回。"""
    t0 = time.perf_counter()
    timeline: List[Dict[str, Any]] = []
    try:
        model = load_model(doc)
    except Exception as e:
        return {"ok": False, "status": "invalid",
                "diagnostics": [{"level": "L1", "code": "IR_PARSE_ERROR", "path": "$",
                                 "message": str(e), "fatal": True}],
                "elapsed_ms": (time.perf_counter() - t0) * 1000}

    v = verify(model)
    timeline.append({"level": v.level_reached, "ok": v.ok,
                     "errors": len(v.errors), "warnings": len(v.warnings),
                     "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)})
    if not v.ok:
        return {"ok": False, "status": "invalid", "level_reached": v.level_reached,
                "diagnostics": [d.to_json() for d in v.diagnostics],
                "errors": [d.to_json() for d in v.errors],
                "warnings": [d.to_json() for d in v.warnings],
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)}

    p = build_plan(model)
    low = lower(model, p, dt=float((options or {}).get("dt", 0.002)))
    return {
        "ok": True,
        "status": "planned",
        "level_reached": v.level_reached,
        "engine": low.kind,
        "plan": p.to_json(),
        "scene": low.spec,
        "relations_used": low.relations_used,
        "unsupported": low.unsupported,
        "warnings": [d.to_json() for d in v.warnings],
        "diagnostics": [d.to_json() for d in v.diagnostics],
        "timeline": timeline,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3),
    }


# ------------------------------------------------------------------ run
def run_document(doc: Dict[str, Any], options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    options = options or {}
    t_start = time.perf_counter()
    run_id = options.get("run_id") or uuid.uuid4().hex[:12]
    horizon = float(options.get("horizon", 0.0))
    dt = float(options.get("dt", 0.002))
    record_every = int(options.get("record_every", 0)) or 0
    artifact_dir = options.get("artifact_dir")

    res = RunResultShim(run_id, (doc.get("meta") or {}).get("id", "model"))
    try:
        model = load_model(doc)
    except Exception as e:
        res.status = "invalid"
        res.diagnostics.append({"level": "L1", "code": "IR_PARSE_ERROR", "path": "$",
                                "message": str(e), "fatal": True})
        res.cost["elapsed_ms"] = round((time.perf_counter() - t_start) * 1000, 3)
        return res.to_json()

    # L1..L3
    t0 = time.perf_counter()
    v = verify(model)
    res.level_reached = v.level_reached
    res.timeline.append({"level": v.level_reached, "ok": v.ok,
                         "errors": len(v.errors), "warnings": len(v.warnings),
                         "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)})
    if not v.ok:
        res.status = "invalid"
        res.diagnostics.extend([d.to_json() for d in v.diagnostics])
        res.cost["elapsed_ms"] = round((time.perf_counter() - t_start) * 1000, 3)
        return res.to_json()

    # 目标导向实现选择
    t0 = time.perf_counter()
    p = build_plan(model)
    res.plan = p.to_json()
    res.timeline.append({"level": "L4", "ok": True,
                         "message": f"选择 {len(p.selections)} 个关系的实现,估计成本 {p.total_cost:g}",
                         "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)})

    # 降级
    low = lower(model, p, dt=dt)
    res.plan["scene_kind"] = low.kind
    res.plan["relations_used"] = low.relations_used
    res.plan["unsupported"] = low.unsupported

    if horizon <= 0 and model.query is not None:
        horizon = float(model.query.horizon)
    if horizon <= 0:
        horizon = 1.0

    if record_every <= 0:
        record_every = max(1, int((horizon / max(dt, 1e-6)) / 300))

    # 执行
    t0 = time.perf_counter()
    try:
        if low.kind == "kinematic":
            sim = simulate_kinematic(low.spec, horizon, dt, record_every)
        elif low.kind == "mixed":
            sim = simulate_mixed(low.spec, horizon, dt, record_every)
        elif low.kind == "pbd":
            sim = simulate_pbd({
                "gravity": low.spec["gravity"],
                "particles": low.spec["particles"],
                "constraints": low.spec["pconstraints"],
                "iterations": 8,
            }, horizon, dt, record_every)
        else:
            sim = simulate_planar(low.spec, horizon, dt, record_every)
    except Exception as e:
        res.status = "error"
        res.diagnostics.append({"level": "L5", "code": "SOLVER_ERROR", "path": "$",
                                "message": f"{type(e).__name__}: {e}", "fatal": True})
        res.cost["elapsed_ms"] = round((time.perf_counter() - t_start) * 1000, 3)
        return res.to_json()
    sim_ms = (time.perf_counter() - t0) * 1000
    res.timeline.append({"level": "L5", "ok": True, "engine": sim.get("engine"),
                         "message": f"仿真完成,共 {len(sim.get('frames', []))} 帧",
                         "elapsed_ms": round(sim_ms, 3)})

    # 探针
    t0 = time.perf_counter()
    pr = probes.compute(model, low, sim)
    res.observables = pr["observables"]
    res.timeline.append({"level": "L5", "ok": True,
                         "message": f"提取 {len(pr['observables'])} 个可观测量",
                         "elapsed_ms": round((time.perf_counter() - t0) * 1000, 3)})

    # 证书
    certs = _certificates(model, p, pr, sim)
    res.certificates = certs
    res.status = "ok" if all(c.verdict == PASS for c in certs) else "failed"

    # 产物
    if artifact_dir:
        res.artifacts = write_artifacts(artifact_dir, run_id, model, low, sim, pr, certs, res)

    res.cost["elapsed_ms"] = round((time.perf_counter() - t_start) * 1000, 3)
    res.cost["sim_ms"] = round(sim_ms, 3)
    res.cost["steps"] = len(sim.get("frames", []))
    res.cost["dt"] = dt
    res.cost["horizon"] = horizon
    return res.to_json()


def _certificates(model: Model, p, pr, sim) -> List[Certificate]:
    certs: List[Certificate] = []
    if model.query is None:
        return certs
    obs = pr["observables"]
    wn = pr["witness"]
    ctx = pr["context"]
    saturation = list(pr.get("saturation") or [])
    fidelity = {rid: s.impl for rid, s in p.selections.items() if s.impl}
    for pred in model.query.predicates:
        a = parse_assertion(pred.expr)
        verdict, failed = evaluate_assertion(a, obs)
        metrics = [t.metric for t in a.terms]
        primary = metrics[0] if metrics else ""
        value = obs.get(primary)
        threshold = a.terms[0].threshold if a.terms else None
        c = Certificate(predicate=pred.id, verdict=UNKNOWN, expr=pred.expr,
                        fidelity=fidelity,
                        assumptions=_assumptions(model, pred, pr.get("unsupported")),
                        saturation=saturation)
        if not a.ok:
            c.verdict = ERROR
            c.reason = a.error or "断言解析失败"
            c.evidence = Evidence(log="certs.json")
            certs.append(c)
            continue
        if verdict is None:
            c.verdict = UNKNOWN
            missing = [m for m in metrics if m not in obs]
            c.reason = f"可观测量缺失: {missing};当前实现集无法判定该谓词"
            c.evidence = Evidence(log="certs.json")
            if p.unsatisfied:
                rel_hint = [u for u in p.unsatisfied if u["predicate"] == pred.id]
                if rel_hint:
                    c.attribution = [{
                        "cause": "insufficient_fidelity",
                        "because": f"关系 {rel_hint[0]['relation']} 的实现缺少 {rel_hint[0]['missing']}",
                        "suggest": "为该关系指定更高保真度的实现(impl_pref),或改用可近似判定的谓词",
                    }]
            certs.append(c)
            continue
        c.verdict = PASS if verdict else FAIL
        c.value = value
        c.threshold = threshold
        c.margin = margin_of(a, obs)
        c.unit = a.terms[0].unit if a.terms else ""
        w = wn.get(primary)
        if w:
            c.witness = dict(w)
        c.evidence = Evidence(curve="observables.csv", log="certs.json",
                              frame="scene.svg", table="observables.csv")
        if c.verdict == FAIL:
            extra = dict(ctx.get(primary, {}))
            c.attribution = attribute(primary, value, threshold, extra)
            if not c.attribution:
                c.attribution = [{
                    "cause": "predicate_violated",
                    "because": f"{primary} = {value} 违反 {pred.expr}",
                    "suggest": "调整参数或换用更高保真度实现",
                }]
        certs.append(c)
    return certs


def _assumptions(model: Model, pred, unsupported: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    out = [f"engine_builtin:{model.query.raw.get('min_fidelity', 0)}+"]
    for rid in pred.depends_on:
        rel = model.relation(rid)
        if rel is None:
            continue
        if rel.type == "contact":
            mu = rel.p("friction")
            if mu:
                out.append(f"mu={mu.value:g}")
        if rel.type == "transmission":
            eff = rel.p("efficiency")
            if eff:
                out.append(f"eta={eff.value:g}")
    # 被选中但**没有进入动力学场景**的关系必须写进假设:
    # 否则只读证书的 Agent 会以为"风在吹"(它其实没吹)—— 证据黑洞。
    for u in unsupported or []:
        out.append(f"relation_not_dynamics:{u.get('relation')}"
                   f"({u.get('type')}/{u.get('impl')})")
    out.append("quasistatic_init")
    return out


# ------------------------------------------------------------------ 产物
def write_artifacts(artifact_dir: str, run_id: str, model: Model, low, sim, pr,
                    certs: List[Certificate], res) -> Dict[str, str]:
    d = os.path.join(artifact_dir, run_id)
    os.makedirs(d, exist_ok=True)
    arts: Dict[str, str] = {}

    # 可观测量曲线
    csv_path = os.path.join(d, "observables.csv")
    traces = pr["traces"]
    names = sorted(traces)
    with open(csv_path, "w", encoding="utf-8") as f:
        f.write("metric,series,t,value\n")
        for name in names:
            for pt in traces[name]:
                for k, v in pt.items():
                    if k in ("t", "motor"):
                        continue
                    f.write(f"{name},{k},{pt.get('t', 0):.6g},{v:.8g}\n")
    arts["curve"] = os.path.relpath(csv_path, artifact_dir)

    # 轨迹(供 3D 视图回放)
    traj_path = os.path.join(d, "trajectory.json")
    with open(traj_path, "w", encoding="utf-8") as f:
        json.dump({"frames": sim.get("frames", []), "kind": sim.get("engine")}, f)
    arts["trajectory"] = os.path.relpath(traj_path, artifact_dir)

    # 降级后的程序(可复现)
    scene_path = os.path.join(d, "scene.json")
    with open(scene_path, "w", encoding="utf-8") as f:
        json.dump({"kind": low.kind, "spec": low.spec}, f, ensure_ascii=False, indent=2)
    arts["scene"] = os.path.relpath(scene_path, artifact_dir)

    # 证书
    cert_path = os.path.join(d, "certs.json")
    with open(cert_path, "w", encoding="utf-8") as f:
        json.dump([c.to_json() for c in certs], f, ensure_ascii=False, indent=2)
    arts["log"] = os.path.relpath(cert_path, artifact_dir)

    # 场景快照(SVG,纯 Python 渲染)
    svg_path = os.path.join(d, "scene.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(_render_svg(sim, low))
    arts["frame"] = os.path.relpath(svg_path, artifact_dir)

    # 人/Agent 可读摘要
    md_path = os.path.join(d, "summary.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(_render_summary(res, certs, pr))
    arts["summary"] = os.path.relpath(md_path, artifact_dir)
    return arts


def _render_svg(sim, low) -> str:
    frames = sim.get("frames") or []
    if not frames:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"></svg>'
    fr = frames[-1]
    bodies = fr.get("bodies", {})
    particles = fr.get("particles", [])
    xs, ys = [], []
    for b in bodies.values():
        xs += [b["x"] - 0.1, b["x"] + 0.1]
        ys += [b["y"] - 0.1, b["y"] + 0.1]
    for p in particles:
        xs.append(p[0])
        ys.append(p[1])
    if not xs:
        xs, ys = [-1, 1], [-1, 1]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    pad = 0.08
    x0 -= pad
    x1 += pad
    y0 -= pad
    y1 += pad
    W, H = 720, 480
    sx = W / max(1e-9, (x1 - x0))
    sy = H / max(1e-9, (y1 - y0))
    s = min(sx, sy)
    ox = (W - (x1 - x0) * s) / 2 - x0 * s
    oy = (H - (y1 - y0) * s) / 2 + y1 * s

    def P(x, y):
        return (ox + x * s, oy - y * s)

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}"><rect width="{W}" height="{H}" fill="#0d1117"/>']
    for b in bodies.values():
        cx, cy = P(b["x"], b["y"])
        r = 0.06 * s
        parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="#4f9cff" '
                     f'stroke="#9ecbff" stroke-width="1.5"/>')
    for p in particles:
        cx, cy = P(p[0], p[1])
        parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="2" fill="#f0a35e"/>')
    parts.append(f'<text x="10" y="20" fill="#c9d1d9" font-family="monospace" '
                 f'font-size="13">t = {fr.get("t", 0):.3f} s</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_summary(res, certs: List[Certificate], pr) -> str:
    lines = [f"# 仿真结果 {res.run_id}", "", f"模型: {res.model_id}", ""]
    lines.append("## 判定")
    lines.append("")
    lines.append("| 谓词 | 结论 | 实测 | 阈值 | 裕度 |")
    lines.append("|---|---|---|---|---|")
    for c in certs:
        lines.append(f"| {c.predicate} | **{c.verdict}** | "
                     f"{'' if c.value is None else f'{c.value:.4g}'} | "
                     f"{'' if c.threshold is None else f'{c.threshold:.4g}'} | "
                     f"{'' if c.margin is None else f'{c.margin:.3g}'} |")
    lines.append("")
    fails = [c for c in certs if c.verdict == FAIL]
    if fails:
        lines.append("## 失败归因")
        lines.append("")
        for c in fails:
            lines.append(f"### {c.predicate}")
            for a in c.attribution:
                lines.append(f"- **{a.get('cause')}**: {a.get('because')}")
                if a.get("suggest"):
                    lines.append(f"  - 建议: {a['suggest']}")
            if c.witness:
                lines.append(f"- 见证: {c.witness}")
            lines.append("")
    unk = [c for c in certs if c.verdict == UNKNOWN]
    if unk:
        lines.append("## 无法判定")
        lines.append("")
        for c in unk:
            lines.append(f"- {c.predicate}: {c.reason}")
        lines.append("")
    sat = pr.get("saturation") or []
    if sat:
        lines.append("## 执行器/传动饱和(触顶诊断)")
        lines.append("")
        lines.append("| 对象 | 峰值力矩 N·m | 上限 N·m | 占用 | 触顶 | 触顶帧数 |")
        lines.append("|---|---|---|---|---|---|")
        for s in sat:
            lines.append(f"| {s['kind']} `{s['id']}` | {s['peak_torque']:.4g} | "
                         f"{s['limit']:.4g} | {s['duty'] * 100:.1f}% | "
                         f"{'**是**' if s['saturated'] else '否'} | {s['frames_at_limit']} |")
        lines.append("")
    lines.append("## 可观测量")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(pr["observables"], ensure_ascii=False, indent=2))
    lines.append("```")
    return "\n".join(lines)


class RunResultShim:
    """轻量运行结果容器(避免与 certificate.RunResult 循环依赖)。"""

    def __init__(self, run_id: str, model_id: str):
        self.run_id = run_id
        self.model_id = model_id
        self.status = "ok"
        self.level_reached = "L1"
        self.certificates: List[Certificate] = []
        self.diagnostics: List[Dict[str, Any]] = []
        self.observables: Dict[str, float] = {}
        self.artifacts: Dict[str, str] = {}
        self.timeline: List[Dict[str, Any]] = []
        self.cost: Dict[str, Any] = {}
        self.plan: Dict[str, Any] = {}

    def to_json(self):
        return {
            "run_id": self.run_id, "model_id": self.model_id, "status": self.status,
            "level_reached": self.level_reached,
            "summary": (f"{sum(1 for c in self.certificates if c.verdict == PASS)} passed, "
                        f"{sum(1 for c in self.certificates if c.verdict == FAIL)} failed, "
                        f"{sum(1 for c in self.certificates if c.verdict == UNKNOWN)} unknown"),
            "certificates": [c.to_json() for c in self.certificates],
            "diagnostics": self.diagnostics,
            "observables": self.observables,
            "artifacts": self.artifacts,
            "timeline": self.timeline,
            "cost": self.cost,
            "plan": self.plan,
        }
