"""场景基线:5 个既有场景 + 1 个"预期失败"对照场景。

职责:
  * SCENARIOS  —— 场景登记表(预期引擎、预期谓词结论、容差策略);
  * build_baseline() —— 跑一遍 plan/run,生成机器可读的基线快照;
  * compare_to_baseline() —— 跑一遍并与基线快照逐项比对(回归比对)。

基线快照落在 kernel/tests/baseline/<scenario>.json,便于 diff。
"""
from __future__ import annotations

import math
import os
import sys
from typing import Any, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_KERNEL = os.path.dirname(os.path.dirname(_HERE))
for _p in (_HERE, _KERNEL):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from harness import (  # noqa: E402
    BASELINE_SCHEMA, Ctx, certificate_of, load_baseline, load_scenario, save_baseline,
)

# 统一的运行参数(与 CLI 默认一致):dt=0.002,horizon 取自 query
DT = 0.002

# 容差策略:静态/解析档用紧容差;动力学档留一点余量(不同 numpy/平台的舍入会放大)
TOL_STATIC = {"abs_tol": 1e-9, "rel_tol": 1e-6}
TOL_DYNAMIC = {"abs_tol": 1e-6, "rel_tol": 1e-3}

SCENARIOS: List[Dict[str, Any]] = [
    {
        "name": "gear_pair",
        "engine": "planar",
        "tol": TOL_STATIC,
        "note": "齿轮副正常传动:速比无误差、不卡死、传递转矩在能力范围内",
        "expect": {
            "ratio_ok": {"verdict": "PASS"},
            "no_jam": {"verdict": "PASS"},
            "torque_ok": {"verdict": "PASS"},
        },
    },
    {
        "name": "gear_jam",
        "engine": "planar",
        "tol": TOL_STATIC,
        "note": "齿轮卡死:速比偏离 + 堵转(传递转矩触顶),是**预期失败**的基线",
        "expect": {
            "ratio_ok": {
                "verdict": "FAIL",
                "reason": "卡死时输出转速跟不上输入,实测速比 0.123 与声明 -0.5 不一致",
            },
            "no_jam": {
                "verdict": "FAIL",
                "reason": "传递转矩触顶(1.00 N·m = 上限),齿面打滑判定为堵转",
            },
            "torque_ok": {"verdict": "PASS"},
        },
    },
    {
        "name": "robot_arm",
        "engine": "kinematic",
        "tol": TOL_STATIC,
        "note": "机械臂可达性:运动学档(纯 IK),不跑动力学积分",
        "expect": {
            "reach_ok": {"verdict": "PASS"},
            "joint_ok": {"verdict": "PASS"},
        },
    },
    {
        "name": "robot_arm_dynamic",
        "engine": "planar",
        "tol": TOL_DYNAMIC,
        "note": "同一机械臂的动力学档:位置环增益按链上等效惯量重整定后,两个谓词都通过;"
                "m2 仍在 12 N·m 上限处触顶(诊断信息必须保留)",
        "expect": {
            "reach_ok": {"verdict": "PASS"},
            "torque_ok": {"verdict": "PASS"},
        },
    },
    {
        "name": "robot_arm_dynamic_saturated",
        "engine": "planar",
        "tol": TOL_DYNAMIC,
        "note": "对照组:同一机械臂,**不覆盖**默认自动标定增益 → 力矩触顶 25 N·m + 跟踪发散;"
                "这是**预期失败**的基线(见 docs/DESIGN.md §12.6)",
        "expect": {
            "reach_ok": {
                "verdict": "FAIL",
                "reason": "默认自动标定增益(kp=0.2I/dt²)相对链上等效惯量过硬,关节甩动并数值发散,"
                          "采样到的最小残差 17 mm > 10 mm 阈值",
            },
            "torque_ok": {
                "verdict": "FAIL",
                "reason": "力矩触顶:m1 峰值 25 N·m = 上限 25 N·m(饱和信息保留在证书里)",
            },
        },
    },
    {
        "name": "robot_pick_cloth",
        "engine": "mixed",
        "tol": TOL_DYNAMIC,
        "note": "抓布:刚体 + 布料混合引擎,抓取成功并抬升到目标高度",
        "expect": {
            "grasp_ok": {"verdict": "PASS"},
            "lift_ok": {"verdict": "PASS"},
            "reach_ok": {"verdict": "PASS"},
        },
    },
]

SCENARIO_NAMES = [s["name"] for s in SCENARIOS]
_BY_NAME = {s["name"]: s for s in SCENARIOS}


# ------------------------------------------------------------------ 生成
def _run_plan_and_run(name: str) -> Dict[str, Any]:
    from simspace.run import plan_document, run_document
    doc = load_scenario(name)
    plan = plan_document(doc)
    res = run_document(doc, {"horizon": 0.0, "dt": DT, "artifact_dir": None})
    return {"doc": doc, "plan": plan, "run": res}


def build_baseline(name: str) -> Dict[str, Any]:
    """跑一遍场景,生成基线快照(机器可读)。"""
    spec = _BY_NAME[name]
    tol = spec.get("tol", TOL_STATIC)
    out = _run_plan_and_run(name)
    plan, res = out["plan"], out["run"]

    preds: Dict[str, Any] = {}
    for pid, exp in spec["expect"].items():
        cert = certificate_of(res, pid)
        preds[pid] = {
            "verdict": cert["verdict"],
            "value": cert.get("value"),
            "threshold": cert.get("threshold"),
            "margin": cert.get("margin"),
            "abs_tol": tol["abs_tol"],
            "rel_tol": tol["rel_tol"],
            "has_witness": bool(cert.get("witness")),
            "has_attribution": bool(cert.get("attribution")),
            "has_assumptions": bool(cert.get("assumptions")),
            "reason": exp.get("reason", ""),
        }

    obs: Dict[str, Any] = {}
    for key in sorted(res.get("observables", {})):
        val = res["observables"][key]
        entry = {"abs_tol": tol["abs_tol"], "rel_tol": tol["rel_tol"]}
        if isinstance(val, float) and not math.isfinite(val):
            # inf / nan 不能写成合法 JSON,单独标记
            entry["non_finite"] = "inf" if val > 0 else ("-inf" if val < 0 else "nan")
            entry["value"] = None
        else:
            entry["value"] = val
        obs[key] = entry

    return {
        "schema": BASELINE_SCHEMA,
        "scenario": name,
        "model": f"examples/{name}.json",
        "note": spec.get("note", ""),
        "engine_expected": spec.get("engine"),
        "plan": {
            "ok": bool(plan.get("ok")),
            "level_reached": plan.get("level_reached"),
            "engine": plan.get("engine"),
            "elapsed_ms_limit": 5000.0,
            "selections": {rid: {"impl": s.get("impl"), "tier": s.get("tier")}
                           for rid, s in (plan.get("plan", {}).get("selections", {}) or {}).items()},
            "unsatisfied": plan.get("plan", {}).get("unsatisfied", []),
        },
        "run": {
            "status": res.get("status"),
            "summary": res.get("summary"),
            "dt": DT,
            "horizon": res.get("cost", {}).get("horizon"),
            "steps": res.get("cost", {}).get("steps"),
            "elapsed_ms_limit": 60000.0,
            "predicates": preds,
            "observables": obs,
            "saturation": res.get("certificates", [{}])[0].get("saturation", []) if res.get("certificates") else [],
        },
    }


def update_baselines() -> int:
    n = 0
    for name in SCENARIO_NAMES:
        save_baseline(name, build_baseline(name))
        n += 1
    return n


# ------------------------------------------------------------------ 比对
def compare_to_baseline(t: Ctx, name: str) -> Dict[str, Any]:
    """跑场景并与基线快照比对。任何不一致都算失败。"""
    spec = _BY_NAME[name]
    base = load_baseline(name)
    out = _run_plan_and_run(name)
    plan, res = out["plan"], out["run"]
    ctx = f"场景={name}"

    # ---------------- plan
    t.eq(plan.get("ok"), True, f"场景 {name} 的静态检查未通过", ctx)
    t.eq(plan.get("level_reached"), base["plan"]["level_reached"],
         f"场景 {name} 的静态检查层级", ctx)
    t.eq(plan.get("engine"), spec.get("engine"),
         f"场景 {name} 的引擎档位(登记表期望)", ctx)
    t.eq(plan.get("engine"), base["plan"]["engine"],
         f"场景 {name} 的引擎档位(基线)", ctx)
    t.ok(float(plan.get("elapsed_ms", 1e9)) <= float(base["plan"]["elapsed_ms_limit"]),
         f"场景 {name} 的静态检查耗时过大: {plan.get('elapsed_ms')} ms", ctx)

    sel_now = {rid: {"impl": s.get("impl"), "tier": s.get("tier")}
               for rid, s in (plan.get("plan", {}).get("selections", {}) or {}).items()}
    t.eq(sel_now, base["plan"]["selections"], f"场景 {name} 的实现选择(保真度阶梯)", ctx)
    t.eq(plan.get("plan", {}).get("unsatisfied", []), base["plan"].get("unsatisfied", []),
         f"场景 {name} 无法判定的谓词列表", ctx)

    # ---------------- run
    t.eq(res.get("status"), base["run"]["status"], f"场景 {name} 的运行状态", ctx)
    t.ok(float(res.get("cost", {}).get("elapsed_ms", 0)) <= float(base["run"]["elapsed_ms_limit"]),
         f"场景 {name} 的运行耗时过大: {res.get('cost', {}).get('elapsed_ms')} ms", ctx)

    for pid, want in base["run"]["predicates"].items():
        cert = certificate_of(res, pid)
        extra = f"场景={name} 谓词={pid} run_id={res.get('run_id')}"
        t.eq(cert.get("verdict"), want["verdict"], f"谓词 {pid} 的判定", extra)
        t.eq(cert.get("threshold"), want["threshold"], f"谓词 {pid} 的阈值", extra)
        t.close(cert.get("value"), want["value"], f"谓词 {pid} 的实测值",
                abs_tol=want["abs_tol"], rel_tol=want["rel_tol"], extra=extra)
        t.ok("witness" in cert, f"谓词 {pid} 的证书缺少 witness 字段", extra)
        t.ok("assumptions" in cert and cert.get("assumptions"),
             f"谓词 {pid} 的证书缺少 assumptions", extra)
        t.ok("evidence" in cert, f"谓词 {pid} 的证书缺少 evidence 字段", extra)
        if want["verdict"] == "FAIL":
            t.ok(bool(cert.get("attribution")),
                 f"失败谓词 {pid} 的证书缺少 attribution(归因)", extra)
            t.ok(bool(cert.get("reason") or want.get("reason")),
                 f"失败谓词 {pid} 的证书缺少 reason", extra)
        if want["has_witness"]:
            t.ok(bool(cert.get("witness")), f"谓词 {pid} 的 witness 为空", extra)

    for key, want in base["run"]["observables"].items():
        got = res.get("observables", {}).get(key)
        extra = f"场景={name} run_id={res.get('run_id')}"
        if want.get("non_finite"):
            t.ok(got is not None and isinstance(got, float) and not math.isfinite(got),
                 f"可观测量 {key} 期望为非有限值({want['non_finite']})", extra)
            if got is not None and isinstance(got, float):
                sign = "inf" if got > 0 else ("-inf" if got < 0 else "nan")
                t.eq(sign, want["non_finite"], f"可观测量 {key} 的非有限值类型", extra)
        else:
            t.close(got, want["value"], f"可观测量 {key}",
                    abs_tol=want["abs_tol"], rel_tol=want["rel_tol"], extra=extra)

    # ---------------- 饱和诊断必须保留
    sat_now = (res.get("certificates") or [{}])[0].get("saturation", []) if res.get("certificates") else []
    base_sat = base["run"].get("saturation", [])
    if base_sat:
        t.ok(bool(sat_now), f"场景 {name} 的证书里丢失了饱和(触顶)诊断信息", ctx)
        t.eq([s.get("id") for s in sat_now], [s.get("id") for s in base_sat],
             f"场景 {name} 的饱和对象列表", ctx)
        for s_now, s_base in zip(sat_now, base_sat):
            t.eq(s_now.get("saturated"), s_base.get("saturated"),
                 f"场景 {name} 中 {s_base.get('id')} 的触顶标记", ctx)
            t.close(s_now.get("peak_torque"), s_base.get("peak_torque"),
                    f"场景 {name} 中 {s_base.get('id')} 的峰值力矩",
                    abs_tol=base["run"]["predicates"][list(base["run"]["predicates"])[0]]["abs_tol"],
                    rel_tol=base["run"]["predicates"][list(base["run"]["predicates"])[0]]["rel_tol"],
                    extra=ctx)

    # ---------------- 登记表里声明的预期结论也要成立(防止基线被手改坏)
    for pid, exp in spec["expect"].items():
        cert = certificate_of(res, pid)
        t.eq(cert.get("verdict"), exp["verdict"],
             f"场景 {name} 谓词 {pid} 的预期结论(登记表)", ctx)
    return res
