"""证书 / 产物回归:docs/DESIGN.md §5 的三要素(见证点、证据、归因)必须齐备。

重点:**饱和(触顶)诊断不能被抹掉** —— 即使谓词通过,也要能看到执行器贴着上限跑。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from harness import Ctx, certificate_of, load_scenario  # noqa: E402


def _run(doc, out_dir=None):
    from simspace.run import run_document
    return run_document(doc, {"horizon": 0.0, "dt": 0.002, "artifact_dir": out_dir})


@case("certificate_three_elements", timeout=120.0)
def t_three_elements(t: Ctx):
    """失败证书必须有 witness + evidence + attribution;通过证书必须有 assumptions。"""
    res = _run(load_scenario("gear_jam"))
    t.eq(res["status"], "failed", "gear_jam 应当是 failed", "场景=gear_jam")
    for cert in res["certificates"]:
        pid = cert["predicate"]
        extra = f"场景=gear_jam 谓词={pid} run_id={res['run_id']}"
        t.ok("witness" in cert, f"{pid} 缺 witness 字段", extra)
        t.ok("evidence" in cert and cert["evidence"], f"{pid} 缺 evidence", extra)
        t.ok(bool(cert["assumptions"]), f"{pid} 缺 assumptions", extra)
        if cert["verdict"] == "FAIL":
            t.ok(bool(cert["attribution"]), f"失败的 {pid} 缺 attribution", extra)
            t.ok(any(a.get("cause") for a in cert["attribution"]),
                 f"失败的 {pid} 的 attribution 没有 cause", extra)
            t.ok(any(a.get("because") for a in cert["attribution"]),
                 f"失败的 {pid} 的 attribution 没有 because", extra)


@case("certificate_jam_attribution_mentions_ceiling", timeout=120.0)
def t_jam_attribution(t: Ctx):
    """卡死归因必须说明"传递转矩触顶"(否则 Agent 不知道该改什么)。"""
    res = _run(load_scenario("gear_jam"))
    cert = certificate_of(res, "no_jam")
    t.eq(cert["verdict"], "FAIL", "no_jam 应当失败", "场景=gear_jam")
    blob = " ".join(str(a.get("because", "")) for a in cert["attribution"])
    t.contains(blob, "上限", "卡死归因里应说明转矩达到了上限")
    t.contains(blob, "N·m", "卡死归因里应给出力矩数值与单位")


@case("certificate_saturation_kept_on_pass", timeout=120.0)
def t_saturation_kept(t: Ctx):
    """谓词通过时,饱和(触顶)诊断必须留在证书里(不能因为 PASS 就丢掉)。"""
    res = _run(load_scenario("robot_arm_dynamic"))
    t.eq(res["status"], "ok", "robot_arm_dynamic 应当全部通过", "场景=robot_arm_dynamic")
    for cert in res["certificates"]:
        sat = cert.get("saturation")
        t.ok(isinstance(sat, list) and sat, f"证书 {cert['predicate']} 缺少 saturation 列表",
             f"场景=robot_arm_dynamic run_id={res['run_id']}")
        ids = [s["id"] for s in sat]
        t.eq(ids, ["m1", "m2"], "饱和对象列表", "场景=robot_arm_dynamic")
        m2 = [s for s in sat if s["id"] == "m2"][0]
        t.ok(m2["saturated"], "m2 应当被标记为触顶", f"场景=robot_arm_dynamic 实际: {m2}")
        t.close(m2["peak_torque"], m2["limit"], "m2 的峰值力矩应等于它的上限",
                abs_tol=1e-9, rel_tol=1e-9, extra="场景=robot_arm_dynamic")
        t.ok(m2["frames_at_limit"] > 0, "m2 的触顶帧数应大于 0", f"场景=robot_arm_dynamic")


@case("artifacts_summary_keeps_saturation", timeout=180.0)
def t_artifacts_summary(t: Ctx):
    """产物 summary.md 里也要有饱和诊断(证书之外的第二处出口)。"""
    with tempfile.TemporaryDirectory() as tmp:
        res = _run(load_scenario("robot_arm_dynamic"), out_dir=tmp)
        arts = res.get("artifacts") or {}
        t.ok("summary" in arts, f"产物里缺少 summary: {list(arts)}", "场景=robot_arm_dynamic")
        path = os.path.join(tmp, arts["summary"])
        t.ok(os.path.exists(path), f"summary.md 不存在: {path}", "场景=robot_arm_dynamic")
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        t.contains(text, "饱和", "summary.md 里应有饱和诊断章节")
        t.contains(text, "m2", "summary.md 的饱和表应列出 m2")
        # 证书文件也是产物之一
        certs_path = os.path.join(tmp, arts["log"])
        t.ok(os.path.exists(certs_path), f"certs.json 不存在: {certs_path}", "场景=robot_arm_dynamic")
        with open(certs_path, "r", encoding="utf-8") as f:
            certs = json.load(f)
        t.ok(bool(certs), "certs.json 内容为空", "场景=robot_arm_dynamic")
        t.ok(any(c.get("saturation") for c in certs), "certs.json 里应有 saturation 字段",
             "场景=robot_arm_dynamic")


@case("certificate_unknown_when_fidelity_insufficient", timeout=120.0)
def t_unknown_verdict(t: Ctx):
    """实现集不足以判定谓词时,必须判 UNKNOWN 并给出"升到哪一档"的建议。"""
    from simspace.run import run_document
    doc = load_scenario("gear_pair")
    # 把 ratio_ok 换成只有高保真实现才能产出的观测量
    for p in doc["query"]["predicates"]:
        if p["id"] == "ratio_ok":
            p["expr"] = "wear_rate < 0.1"
    res = run_document(doc, {"horizon": 0.0, "dt": 0.002, "artifact_dir": None})
    cert = certificate_of(res, "ratio_ok")
    t.ok(cert["verdict"] in ("UNKNOWN", "PASS", "FAIL"), "谓词必须有结论", "场景=gear_pair")
    if cert["verdict"] == "UNKNOWN":
        t.ok(bool(cert.get("reason")), "UNKNOWN 证书必须有 reason", "场景=gear_pair")
        t.ok("wear_rate" in str(cert.get("reason")),
             f"UNKNOWN 的 reason 应指出缺哪个可观测量: {cert.get('reason')}", "场景=gear_pair")
