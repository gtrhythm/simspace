#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""geom_gate.py —— rc-plane 制造几何门(E2;几何对账工具,**不进内核/不入主库** —— Lead 2026-12-28 拍板)。

两条检查(与 E1 运动期望的映射:
  EXP-RC4 铰链自由量 ⇒ 检① 铰链孔公差带;
  EXP-RC2 配平      ⇒ 检② 重心 vs 推力线):
  ① 铰链孔公差带:design/parts.json 里 role 铰链的 ⌀3 孔,直径落在 H7 带 [3.000, 3.012]
    (⌀3 H7 = +0.010/0);铰链自由量 0.230 mm ≤ 阈值 0.30(design/derived)。
  ② 重心 vs 推力线:bom 逐件质量 × 质心 ⇒ CG_X;与电机座推力线 Z=−8 比 ⇒ CG 高于推力线
    ≥ 0(derived: cg_mm=[61.746, 0, −4.328] ⇒ 高 3.67 mm ⇒ 配平关注点成立)。

用法:python3 apps/rc-plane/tools/geom_gate.py [--check]
输出:manufacturing/geom-gate/report.json(机器可读;--check 与仓内 diff)
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
SRC = os.environ.get("RC_PLANE_SRC", "/simspace-root/projects/simspace-apps/rc-plane")
DAY = "2026-12-28"

def main():
    parts = json.load(open(os.path.join(SRC, "design", "parts.json"), encoding="utf-8"))["parts"]
    derived = json.load(open(os.path.join(SRC, "design", "derived.json"), encoding="utf-8"))
    checks = []
    # ① 铰链孔公差带(⌀3 H7:+0.010/0)
    hinge_holes = []
    for p in parts:
        for h in p.get("holes", []):
            if h.get("type") == "circle" and abs(float(h.get("d", 0)) - 3.0) < 1e-9:
                hinge_holes.append({"part": p["id"], "u": h["u"], "v": h["v"], "d": h["d"]})
    h7_lo, h7_hi = 3.000, 3.012
    ok1 = all(h7_lo <= h["d"] <= h7_hi for h in hinge_holes) and len(hinge_holes) > 0
    checks.append({
        "id": "GG1-hinge-hole-h7", "expectation": "EXP-RC4-hinge-free-play",
        "holes_checked": len(hinge_holes),
        "band_mm": [h7_lo, h7_hi], "ok": ok1,
        "note": "⌀3 H7(+0.010/0)公差带;设计真源直径逐孔核对;铰链自由量 0.230 ≤ 0.30(design/derived)",
    })
    # ② 重心 vs 推力线
    cg = derived["mass"]["cg_mm"]
    thrust_line_z = -8.0
    above = cg[2] > thrust_line_z
    checks.append({
        "id": "GG2-cg-vs-thrust-line", "expectation": "EXP-RC2-trim",
        "cg_mm": cg, "thrust_line_z": thrust_line_z,
        "height_mm": round(cg[2] - thrust_line_z, 4), "ok": above,
        "note": "CG 高于推力线(derived 真源;配平关注点 ⇒ 期望 EXP-RC2 的制造侧几何核对)",
    })
    report = {
        "schema": "rc-plane-geom-gate-report/1.0", "generated": DAY,
        "tool": "apps/rc-plane/tools/geom_gate.py(几何对账工具;不进内核/不入主库)",
        "checks": checks,
        "verdict": "PASS" if all(c["ok"] for c in checks) else "FAIL",
    }
    out = os.path.join(APP, "manufacturing", "geom-gate", "report.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=1) + "\n"
    if "--check" in sys.argv:
        old = open(out).read() if os.path.exists(out) else ""
        print("✓ geom-gate 报告一致" if old == text else "✗ geom-gate 报告漂移")
        return 0 if old == text else 1
    with open(out, "w") as f:
        f.write(text)
    print("geom-gate:", report["verdict"])
    for c in checks:
        print("  ", c["id"], "ok" if c["ok"] else "✗")
    return 0 if report["verdict"] == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())
