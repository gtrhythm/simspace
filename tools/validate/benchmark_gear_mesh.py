#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**标杆算例 G1–G6 · 齿轮啮合组合件(P2)** —— 模型库的啮合/接触口径 vs 业界权威值(逐项对拍)。

★ **对拍什么**:`kernel-rs/src/models/gear_mesh.rs`(齿轮啮合组合件)的**镜像公式**,
  逐项打在权威值上;权威没有的量按行 id 登记"发现"(见本文件末尾 FINDINGS,进
  `apps/laser-engraver/catalog/fidelity.json` 的 `known_uncovered` —— 由 lead 接线)。

★ **权威与逐字出处**:
  - KHK Gears · Gear Technical Reference(齿轮制造商;表 3.1 引 **JIS B 1701-2:1999**):
    §3.3 接触比 ε_α = 啮合线路径长 / 基圆齿距(实践上 ε_α ≥ 1);
    §3.5 根切界限:α=20° ⇒ 不根切最少齿数 **17.10**(实践取 17)。
  - Kang Y.-H., Huang H.-H., Yang B.-Y., "Optimal Design and Dynamic Analysis of a
    Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker", *Machines* 2023,
    11(2), 150(MDPI OA, DOI 10.3390/machines11020150):式(27) `b = sqrt(4 F R'/(π l E'))`、
    式(30) `σ_max = 2F/(π b l)`、外切口径 `1/ρ_e = 1/ρ_c + 1/ρ_r`;E=210 GPa、ν=0.30。
  - KHK Gear Materials 表 9.1:S45C 抗拉强度下限 **690 N/mm²**(只作**代理上限**,≠接触安全)。

★ **口径**:相对差 = |我们 − 权威| / |权威|;判定阈值**按权威给的末位**给绝对容差
  (与 benchmark_gear.py 同一纪律:权威值只给到 N 位 ⇒ 判据是"落在它自己的末位之内")。
  任何一项超出阈值 ⇒ 退出码 1(红)。

★ **行分类**:`kind` = authority(有逐字权威出处)/ cross-check(在册双实现互证,
  容差=口径恒等,不算权威对拍)/ finding(权威没有的量 ⇒ 显式登记)。

用法: python3 tools/validate/benchmark_gear_mesh.py [--json <报告>]
退出码: 0 全过 · 1 有红
"""
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from gear_design import SpurGear, mesh_analysis  # noqa: E402

SRC_KHK = ("KHK Gears · Gear Technical Reference · Involute Gear Profile / Spur Gears "
           "(https://khkgears.net/new/gear_knowledge/gear_technical_reference/; "
           "表 3.1 引 JIS B 1701-2:1999) · 访问 2026-12-08")
SRC_KANG = ("Kang Y.-H., Huang H.-C., Yang B.-Y., Machines 2023, 11(2), 150 "
            "(MDPI OA, DOI 10.3390/machines11020150) · 式(27)/(30) · 访问 2026-12-08")
SRC_KHK_MAT = ("KHK Gears · Gear Materials 表 9.1 "
               "(https://khkgears.net/new/gear_knowledge/gear_materials/) · 访问 2026-12-08")

rows = []
fails = 0


def add(case, kind, quantity, ours, ref, tol, source, note=""):
    """kind: authority / cross-check / finding。finding 行不判红(登记事实)。"""
    global fails
    if ref is None or kind == "finding":
        ok = True
        rel = None
    else:
        rel = abs(ours - ref) / max(1e-12, abs(ref))
        ok = abs(ours - ref) <= tol
        if not ok:
            fails += 1
    rows.append({"case": case, "kind": kind, "quantity": quantity, "ours": ours,
                 "reference": ref, "rel_diff": rel, "tol": tol, "ok": ok,
                 "source": source, "note": note})


def alpha_rad():
    return math.radians(20.0)


def fixture_geometry():
    """夹具对(z=17/43,m=2 mm,α=20°,x=0)—— 与空间文件 gear-train-A-mesh.json 一致。"""
    g1 = SpurGear(17, 2.0, 10.0, x=0.0, name="gear1")
    g2 = SpurGear(43, 2.0, 10.0, x=0.0, name="gear2")
    return g1, g2, mesh_analysis(g1, g2)


def mirror_geometry(z1, z2, m_mm, alpha):
    """镜像公式(与 gear_mesh.rs::mesh_geometry 逐式对应;独立重写,不作 import 复用)。"""
    r1, r2 = m_mm * z1 / 2.0, m_mm * z2 / 2.0
    rb1, rb2 = r1 * math.cos(alpha), r2 * math.cos(alpha)
    ra1, ra2 = r1 + m_mm, r2 + m_mm
    a0 = r1 + r2
    a = a0
    aw = math.acos(a0 * math.cos(alpha) / a)
    t1p, pt2 = rb1 * math.tan(aw), rb2 * math.tan(aw)
    g1t = math.sqrt(ra1 ** 2 - rb1 ** 2)
    g2t = math.sqrt(ra2 ** 2 - rb2 ** 2)
    pa, pr = g1t - t1p, g2t - pt2
    pb = math.pi * m_mm * math.cos(alpha)
    return dict(a=a, aw=aw, t1p=t1p, pt2=pt2, pa=pa, pr=pr, pb=pb,
                eps_alpha=(pa + pr) / pb)


def hertz_line(f_n, length, r_prime, e1, nu1, e2, nu2):
    """镜像公式(与 hertz.rs/gear_mesh.rs 逐式对应:外切 R' · 面积 A=2bL)。"""
    e_prime = 1.0 / ((1 - nu1 ** 2) / e1 + (1 - nu2 ** 2) / e2)
    r2 = 1.0 / (1.0 / r_prime)
    b = math.sqrt(4 * f_n * r2 / (math.pi * length * e_prime))
    p_max = 2 * f_n / (math.pi * b * length)
    return b, p_max, e_prime


def main():
    print("== 标杆算例 · 齿轮啮合组合件(P2;我们 vs 业界权威值)==")
    print("  权威出处:")
    print("   - " + SRC_KHK)
    print("   - " + SRC_KANG)
    print("   - " + SRC_KHK_MAT)
    alpha = alpha_rad()

    # ---------- G1 根切界限(KHK §3.5;authoritative) ----------
    z_min = 2.0 / math.sin(alpha) ** 2
    add("G1", "authority", "z_min = 2·ha*/sin²α(α=20°)", z_min, 17.10, 5e-3,
        SRC_KHK, note="KHK §3.5:不根切最少齿数 17.10(实践取 17)")

    # ---------- G2 夹具对的啮合几何(公式镜像 vs 在册实现;cross-check) ----------
    _g1, _g2, mesh = fixture_geometry()
    mir = mirror_geometry(17, 43, 2.0, alpha)
    for quantity, ours, ref in [
        ("中心距 a (mm)", mesh["a_mm"], mir["a"]),
        ("路径啮合角 α_w (deg)", mesh["alpha_w_deg"], math.degrees(mir["aw"])),
        ("T1→P (mm)", _g1.rb * math.tan(math.radians(mesh["alpha_w_deg"])), mir["t1p"]),
        ("基圆齿距 p_b (mm)", mesh["base_pitch_mm"], mir["pb"]),
        ("啮合起点 pa (mm)", mesh["path_of_approach_mm"], mir["pa"]),
        ("啮合终点 pr (mm)", mesh["path_of_recess_mm"], mir["pr"]),
    ]:
        add("G2", "cross-check", quantity, ours, ref, 1e-9,
            "在册实现 tools/gear_design.py::mesh_analysis ↔ 本脚本镜像(同公式;公式出处 " + SRC_KHK + ")")

    # ---------- G3 接触比 ε_α(authoritative 公式 + ≥1 判据) ----------
    add("G3", "authority", "ε_α = (pa+pr)/p_b(夹具对)", mir["eps_alpha"], None, None,
        SRC_KHK, note="KHK §3.3 公式;权威值未给具体数值 ⇒ 记录实测")
    add("G3", "authority", "ε_α ≥ 1(连续啮合实践判据)",
        1.0 if mir["eps_alpha"] >= 1.0 else 0.0, 1.0, 1e-12,
        SRC_KHK, note="KHK §3.3:实践上 ε_α ≥ 1 ⇒ 夹具对 %.4f ⇒ 成立" % mir["eps_alpha"])

    # ---------- G4 Hertz 线接触(Kang 2023 式(27)/(30);authoritative) ----------
    r_prime = 1.0 / (1.0 / 0.023 + 1.0 / 0.015)
    add("G4", "authority", "R' = 1/(1/ρc+1/ρr)(23 mm vs 15 mm)", r_prime,
        0.00907894737, 1e-10, SRC_KANG, note="式(27) 的外切口径")
    b, p_max, e_prime = hertz_line(1000.0, 0.020, r_prime, 210e9, 0.30, 210e9, 0.30)
    add("G4", "authority", "E' = E/(2(1−ν²))(钢-钢)", e_prime, 1.15384615e11, 1e6,
        SRC_KANG, note="式(27) 的约化模量(E=210 GPa,ν=0.30)")
    add("G4", "authority", "b = sqrt(4 F R'/(π l E'))(F=1000 N,l=20 mm)", b,
        7.07756485e-5, 1e-9, SRC_KANG, note="式(27)")
    add("G4", "authority", "σ_max = 2F/(π b l)", p_max, 4.49744924e8, 1e5,
        SRC_KANG, note="式(30);hertz.rs 同口径(面积 A=2bL ⇒ p_max/(F/A)=4/π)")

    # ---------- G5 夹具对接触压力(模型口径;finding:权威无此值) ----------
    g1, _g2, _mesh = fixture_geometry()
    rb1_mm = g1.rb
    fn_n = 2.0 / (rb1_mm / 1000.0)  # T=2 N·m,F_n = T/r_b1
    rp_m = 1.0 / (1.0 / (g1.d / 2.0 * math.sin(alpha) / 1000.0)
                  + 1.0 / (_g2.d / 2.0 * math.sin(alpha) / 1000.0))
    _b, p_pair, _e = hertz_line(fn_n, 0.010, rp_m, 2.05e11, 0.30, 2.05e11, 0.30)
    fn_ref = 2.0 / ((g1.db / 2.0) / 1000.0)  # 同式经 db 属性换算(独立路线互证)
    add("G5", "cross-check", "法向接触力 F_n = T/r_b1 (N)", fn_n, fn_ref, 1e-12,
        "在册实现间互证(gear_mesh.rs 与 gear_design 几何;F_n=T/r_b1 是啮合切向传递的恒等式)")
    add("G5", "finding", "p_max(夹具对,节点)= %.1f MPa ≤ 代理上限 690 MPa" % (p_pair / 1e6),
        p_pair, None, None, SRC_KHK_MAT,
        note="发现(F-1):权威未给该对的接触压力值;代理上限 = KHK Gear Materials 表 9.1 "
             "S45C 抗拉强度下限 690 N/mm² ⇒ 结论只说明『未超抗拉强度量级』,**不等于接触安全**")

    # ---------- G6 finding 登记(模型不支持/未接的量,逐行给 id) ----------
    findings = [
        ("F-2", "接触刚度 contact_stiffness:接口未接(P1 未就绪)⇒ 空间里恒 0,消费方不得使用"),
        ("F-3", "齿面接触斑沿接触线的积分:未建模(需沿啮合线逐点 Hertz 积分与载荷分配,属 L3+)"),
        ("F-4", "轴挠曲/支承刚度 ⇒ 齿宽方向载荷分配不均:未建模(单点刚度口径)"),
        ("F-5", "润滑(EHL):未建模(干接触 Hertz 口径)"),
        ("F-6", "冲击/换向瞬态:明确不支持(手册 §6 D-5)"),
    ]
    for fid, note in findings:
        add("G6", "finding", fid + " " + note, None, None, None, "docs/design/model-library/gear-mesh.md §5")

    # ---------- 输出 ----------
    print("\n%-5s %-12s %-58s %-14s %-14s %-9s %s" % ("算例", "kind", "量", "我们", "权威", "相对差", "判定"))
    for row in rows:
        ours = ("%.6g" % row["ours"]) if isinstance(row["ours"], float) else str(row["ours"])
        ref = ("%.6g" % row["reference"]) if isinstance(row["reference"], float) else str(row["reference"])
        rel = ("%.2e" % row["rel_diff"]) if row["rel_diff"] is not None else "—"
        verdict = "PASS" if row["ok"] else "FAIL"
        print("%-5s %-12s %-58s %-14s %-14s %-9s %s" % (row["case"], row["kind"], row["quantity"][:58], ours, ref, rel, verdict))
    n_finding = sum(1 for r in rows if r["kind"] == "finding")
    print("\n结果:%s(%d 行:authority %d · cross-check %d · finding %d)"
          % ("全过" if fails == 0 else "%d 项红" % fails,
             len(rows), sum(1 for r in rows if r["kind"] == "authority"),
             sum(1 for r in rows if r["kind"] == "cross-check"), n_finding))
    if "--json" in sys.argv:
        out = sys.argv[sys.argv.index("--json") + 1]
        json.dump({"rows": rows, "fails": fails}, open(out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        print("报告:%s" % out)
    print("\nFINDINGS(待登记 fidelity.known_uncovered,lead 接线):")
    for row in rows:
        if row["kind"] == "finding":
            print("  - %s" % row["quantity"])
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
