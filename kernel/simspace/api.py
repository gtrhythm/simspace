"""SimSpace HTTP API —— Agent 侧的主要入口。

设计要点:
  * /plan 与 /run 分离:plan 只做静态检查(毫秒~秒级),run 才真正仿真。
  * 所有响应都带结构化诊断,Agent 无需解析人类文本。
  * /schema 暴露能力清单(关系类型/实现/保真度),Agent 可自��发现。
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .registry import all_entity_kinds, all_relations
from .run import plan_document, run_document

ARTIFACT_ROOT = os.environ.get("SIMSPACE_ARTIFACTS", "/workspace/artifacts")
EXAMPLE_DIR = os.environ.get("SIMSPACE_EXAMPLES", "/workspace/examples")
VIEWER_DIR = os.environ.get("SIMSPACE_VIEWER", "/opt/simspace/viewer")

app = FastAPI(title="SimSpace", version="0.1.0",
              description="面向 Agent 调度的多保真仿真运行时")

_LOCK = threading.Lock()
_RUNS: Dict[str, Dict[str, Any]] = {}


def _now() -> float:
    return time.time()


@app.get("/api/v1/health")
def health():
    return {"ok": True, "service": "simspace", "version": app.version,
            "artifacts": ARTIFACT_ROOT, "runs": len(_RUNS)}


@app.get("/api/v1/schema")
def schema():
    """能力清单:Agent 靠它知道能写什么模型。"""
    rels = []
    for rt in all_relations():
        rels.append({
            "type": rt.name,
            "desc": rt.desc,
            "arity": list(rt.arity),
            "entity_kinds": list(rt.entity_kinds),
            "ports": [{"name": p.name, "kind": p.kind, "dim": list(p.dim),
                       "direction": p.direction, "required": p.required}
                      for p in rt.ports],
            "params": [{"name": p.name, "dim": list(p.dim), "required": p.required,
                        "default": p.default, "min": p.minimum, "max": p.maximum,
                        "desc": p.desc} for p in rt.params],
            "conservation": list(rt.conservation),
            "implementations": [{"id": i.id, "tier": i.tier,
                                 "dof_support": list(i.dof_support),
                                 "provides": list(i.provides),
                                 "capabilities": list(i.capabilities),
                                 "cost": i.cost, "desc": i.desc}
                                for i in rt.implementations],
        })
    kinds = [{"name": k.name, "dofs": list(k.dofs), "desc": k.desc}
             for k in all_entity_kinds()]
    return {"relations": rels, "entity_kinds": kinds,
            "dof_profiles": ["pointwise", "continuum", "lumped_rigid",
                             "lumped_scalar", "graph", "neuron"],
            "fidelity_tiers": [
                {"tier": 0, "name": "解析/包络", "cost": "~ms", "desc": "闭式/区间界,毫秒级"},
                {"tier": 1, "name": "准静态", "cost": "~s", "desc": "静态接触/摩擦/包络"},
                {"tier": 2, "name": "动力学", "cost": "~min", "desc": "完整动力学积分"},
                {"tier": 3, "name": "多物理/高保真", "cost": "~hr", "desc": "CFD/FEM 联合"},
            ]}


@app.get("/api/v1/examples")
def examples():
    out = []
    if os.path.isdir(EXAMPLE_DIR):
        for fn in sorted(os.listdir(EXAMPLE_DIR)):
            if fn.endswith(".json"):
                out.append(fn[:-5])
    return {"examples": out}


@app.get("/api/v1/examples/{name}")
def example(name: str):
    path = os.path.join(EXAMPLE_DIR, f"{name}.json")
    if not os.path.exists(path):
        raise HTTPException(404, f"示例不存在: {name}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.post("/api/v1/plan")
def plan(payload: Dict[str, Any]):
    doc = payload.get("model", payload)
    opts = payload.get("options", {}) if isinstance(payload, dict) else {}
    return plan_document(doc, opts)


@app.post("/api/v1/run")
def run(payload: Dict[str, Any]):
    doc = payload.get("model", payload)
    options = dict(payload.get("options", {}) or {}) if isinstance(payload, dict) else {}
    options.setdefault("artifact_dir", ARTIFACT_ROOT)
    with _LOCK:
        result = run_document(doc, options)
        _RUNS[result["run_id"]] = {"result": result, "ts": _now()}
        # 只保留最近 50 次
        if len(_RUNS) > 50:
            for k in sorted(_RUNS, key=lambda k: _RUNS[k]["ts"])[:-50]:
                _RUNS.pop(k, None)
    return result


@app.get("/api/v1/runs")
def list_runs():
    return {"runs": [{"run_id": k, "ts": v["ts"], "status": v["result"]["status"],
                      "summary": v["result"]["summary"]} for k, v in _RUNS.items()]}


@app.get("/api/v1/runs/{run_id}")
def get_run(run_id: str):
    if run_id not in _RUNS:
        raise HTTPException(404, f"未知 run_id: {run_id}")
    return _RUNS[run_id]["result"]


@app.get("/api/v1/runs/{run_id}/trajectory")
def get_trajectory(run_id: str):
    if run_id not in _RUNS:
        raise HTTPException(404, f"未知 run_id: {run_id}")
    arts = _RUNS[run_id]["result"].get("artifacts") or {}
    path = os.path.join(ARTIFACT_ROOT, arts.get("trajectory", ""))
    if not os.path.exists(path):
        raise HTTPException(404, "轨迹产物不存在")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@app.get("/artifacts/{path:path}")
def artifact(path: str):
    full = os.path.normpath(os.path.join(ARTIFACT_ROOT, path))
    if not full.startswith(os.path.abspath(ARTIFACT_ROOT)):
        raise HTTPException(403, "越权访问")
    if not os.path.exists(full):
        raise HTTPException(404, "产物不存在")
    return FileResponse(full)


@app.get("/api/v1/scene/{run_id}")
def scene(run_id: str):
    if run_id not in _RUNS:
        raise HTTPException(404, f"未知 run_id: {run_id}")
    arts = _RUNS[run_id]["result"].get("artifacts") or {}
    path = os.path.join(ARTIFACT_ROOT, arts.get("scene", ""))
    if not os.path.exists(path):
        raise HTTPException(404, "场景产物不存在")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


if os.path.isdir(VIEWER_DIR):
    app.mount("/viewer", StaticFiles(directory=VIEWER_DIR, html=True), name="viewer")
    # 根路径挂载静态资源(index.html 的相对引用 style.css / app.js 才能解析)
    app.mount("/", StaticFiles(directory=VIEWER_DIR, html=True), name="viewer-root")


@app.get("/", response_class=PlainTextResponse)
def root():
    idx = os.path.join(VIEWER_DIR, "index.html")
    if os.path.exists(idx):
        return FileResponse(idx, media_type="text/html")
    return "SimSpace API. 访问 /docs 查看接口文档。"


