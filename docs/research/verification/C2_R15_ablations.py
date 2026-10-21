#!/usr/bin/env python3
"""C2 表达力论证:A/B 对照实验(证伪用)。

每个对照都做同一件事:**只改一处,看结论是否变**。
如果结论不变,说明那一处声明**没有被内核消费** —— 即"声明的语义"与"求值的语义"不一致。

用法(在 kernel 目录下):
    cd /data/wyc/for_docker/simspace/kernel
    python3 ../docs/research/verification/C2_R15_ablations.py

只依赖标准库 + 本仓库内核;不写任何文件。
"""
from __future__ import annotations

import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
KERNEL = os.path.join(ROOT, "kernel")
VERIF = os.path.join(ROOT, "docs", "research", "verification")
sys.path.insert(0, KERNEL)

from simspace.ir import load_model                      # noqa: E402
from simspace.run import plan_document, run_document     # noqa: E402

SEP = "=" * 78


def _load(name):
    with open(os.path.join(VERIF, name), "r", encoding="utf-8") as f:
        return json.load(f)


def _obs(doc, horizon=None, dt=0.002):
    opts = {"horizon": horizon or 0.0, "dt": dt, "artifact_dir": None}
    res = run_document(doc, opts)
    return res


def _certs(res):
    return {c["predicate"]: c for c in res.get("certificates", [])}


# --------------------------------------------------------------- A1
def a1_unknown_top_level_sections_ignored():
    """A1:未知的顶层段(space.rules / laws / library / uses / containment)被**静默忽略**。

    证伪方式:把这些段全部删掉,重跑 —— 如果观测量逐位相同,说明它们从未被消费。
    期望:两份模型的 observables 完全一致,且 plan 不报任何关于这些段的诊断。
    """
    doc = _load("C2_R6_wear_law_ignored.json")
    stripped = copy.deepcopy(doc)
    stripped.pop("laws", None)
    stripped.pop("library", None)
    stripped.pop("uses", None)
    stripped.pop("containment", None)
    stripped["space"].pop("rules", None)

    plan_a = plan_document(copy.deepcopy(doc))
    plan_b = plan_document(copy.deepcopy(stripped))
    res_a = _obs(doc)
    res_b = _obs(stripped)

    same = res_a["observables"] == res_b["observables"]
    diags = plan_a.get("diagnostics", [])
    mentions = [d for d in diags
                if any(k in json.dumps(d, ensure_ascii=False)
                       for k in ("laws", "library", "uses", "containment", "rules"))]
    print("A1 未知顶层段是否被消费")
    print("  删除 laws/library/uses/containment/space.rules 后 observables 逐位相同 :", same)
    print("  plan 是否给出任何关于这些段的诊断                                 :",
          "否(静默忽略)" if not mentions else f"是 {mentions}")
    print("  plan 的诊断总数                                                 :", len(diags))
    print("  wear_ok 的判定                                                  :",
          _certs(res_a).get("wear_ok", {}).get("verdict"),
          "|", _certs(res_a).get("wear_ok", {}).get("reason"))
    return same and not mentions


# --------------------------------------------------------------- A2
def a2_fracture_attribute_ignored():
    """A2:断裂属性(attrs.fracture_at / fracture_load)被静默忽略。

    证伪方式:删掉这两个属性,重跑 —— 观测量若逐位相同,说明"关系集合在运行期改变"
    这件事今天完全没有被表达。
    """
    doc = _load("C2_R13_fracture_toggle.json")
    stripped = copy.deepcopy(doc)
    for rel in stripped["relations"]:
        rel.get("attrs", {}).pop("fracture_at", None)
        rel.get("attrs", {}).pop("fracture_load", None)

    res_a = _obs(doc)
    res_b = _obs(stripped)
    same = res_a["observables"] == res_b["observables"]
    print("A2 断裂属性是否被消费")
    print("  删掉 fracture_at/fracture_load 后 observables 逐位相同 :", same)
    print("  strut_intact 的判定                                     :",
          _certs(res_a).get("strut_intact", {}).get("verdict"),
          "value=", _certs(res_a).get("strut_intact", {}).get("value"))
    print("  结论:属性被忽略 ⇒ 拓扑变化(关系集合在运行期改变)不可表达" if same else
          "  结论:属性改变了结果")
    return same


# --------------------------------------------------------------- A3
def a3_predicate_window_ignored():
    """A3:谓词的 window.mode='final' 被忽略 —— 报出来的仍是**全程最小**裕度。

    证伪方式:从 observables.csv 的轨迹里取 joint_margin 的全程最小值与末帧值,
    看证书里的 value 等于哪一个。
    """
    doc = _load("C2_R10_window_ignored.json")
    res = _obs(doc, horizon=4.0)
    certs = _certs(res)
    # 直接从引擎帧里重算全程最小 / 末帧裕度(复刻 probes.py 的取法:所有带限位的关节)
    from simspace.ir import load_model
    from simspace.select import build_plan
    from simspace.lower import lower
    from simspace.engine import simulate_planar
    m = load_model(doc)
    p = build_plan(m)
    low = lower(m, p)
    horizon = float(m.query.horizon)
    dt = 0.002
    record_every = max(1, int((horizon / dt) / 300))   # 与 run.py 同一条公式
    sim = simulate_planar(low.spec, horizon, dt, record_every)
    per_frame = []
    for fr in sim["frames"]:
        vals = []
        for rel in m.relations.values():
            if rel.type != "rigid_joint" or len(rel.between) != 2:
                continue
            lo_q = rel.p("limit_lo")
            hi_q = rel.p("limit_hi")
            if lo_q is None and hi_q is None:
                continue
            a, b = rel.between
            ba, bb = fr["bodies"].get(a), fr["bodies"].get(b)
            if not ba or not bb:
                continue
            ang = bb["theta"] - ba["theta"]
            mm = []
            if lo_q is not None:
                mm.append(ang - lo_q.value)
            if hi_q is not None:
                mm.append(hi_q.value - ang)
            if mm:
                vals.append(min(mm))
        if vals:
            per_frame.append(min(vals))
    vmin = min(per_frame)
    vlast = per_frame[-1]
    reported = certs["joint_ok_final"]["value"]
    print("A3 谓词 window.mode='final' 是否被消费")
    print(f"  全程最小裕度 = {vmin!r}")
    print(f"  末帧裕度     = {vlast!r}")
    print(f"  证书报出的值 = {reported!r}  (谓词声明 window.mode='final')")
    print("  证书 value 等于全程最小值(窗口被忽略):", abs(reported - vmin) < 1e-12)
    print("  证书 value 等于末帧值  (窗口被消费):", abs(reported - vlast) < 1e-12)
    return abs(reported - vmin) < 1e-12 and abs(reported - vlast) > 1e-12


# --------------------------------------------------------------- A4
def a4_certificate_has_no_provenance():
    """A4:证书里没有 provenance(引擎/步长/种子/模型哈希)⇒ 第三方无法复核"是哪一次运行"。

    证伪方式:跑两份**只有参数不同**的模型,打印两份证书的字段集合与差异 ——
    凡是"证据性"字段都应当能区分两者,今天不能。
    """
    doc = _load("C2_R14_exists_question.json")
    doc2 = copy.deepcopy(doc)
    for rel in doc2["relations"]:
        if rel["type"] == "grasp":
            rel["params"]["friction"] = "0.9"
            rel["params"]["hold_force"] = "1.8 N"
    res_a = _obs(doc)
    res_b = _obs(doc2)
    ca = _certs(res_a)["feasible_now"]
    cb = _certs(res_b)["feasible_now"]
    print("A4 证书是否可被第三方定位到'哪一次运行'")
    print("  证书字段集合 :", sorted(ca.keys()))
    print("  两份证书中不同的字段:", sorted(k for k in ca if ca[k] != cb.get(k)))
    print("  A 的 assumptions:", ca.get("assumptions"))
    print("  B 的 assumptions:", cb.get("assumptions"))
    print("  差异字段里有没有 provenance / 哈希 / 步长 / 种子:",
          any(k in ("provenance", "hash", "ir_hash", "dt", "seed", "engine")
              for k in ca if ca[k] != cb.get(k)))
    print("  证书里没有任何字段能区分 '摩擦 0.4 / 保持力 0.6 N' 与 '摩擦 0.9 / 保持力 1.8 N'")
    # A4b:即使结论不同,证书里也没有任何字段说明"是哪一份模型"
    d1 = _load("C2_R1_wind_crane.json")
    d2 = copy.deepcopy(d1)
    for rel in d2["relations"]:
        if rel["type"] == "actuation":
            rel["params"]["max_torque"] = "1 N*m"
    for p in d2["query"]["predicates"]:
        if p["id"] == "torque_ok":
            p["expr"] = "applied_torque < 1"
    c1 = _certs(_obs(d1))["torque_ok"]
    c2 = _certs(_obs(d2))["torque_ok"]
    diff = sorted(k for k in c1 if c1[k] != c2.get(k))
    print("  A4b 两份**结论不同**的模型(电机上限 4000 N*m vs 1 N*m,判据阈值同步改):")
    print("       A:", c1["verdict"], "value=", c1["value"], "threshold=", c1["threshold"])
    print("       B:", c2["verdict"], "value=", c2["value"], "threshold=", c2["threshold"])
    print("       差异字段:", diff)
    print("  差异字段里有没有模型标识(哈希/步长/种子/引擎):",
          any(k in ("provenance", "hash", "ir_hash", "dt", "seed", "engine")
              for k in diff))
    print("  ⇒ 差异字段只有判据表达式本身;被求值的模型/引擎/步长/种子**没有任何字段**")
    return not any(k in ("provenance", "hash", "ir_hash") for k in ca)


# --------------------------------------------------------------- A5
def a5_grasp_number_is_scene_wide():
    """A5:grasp 的**逐关系**可观测量其实是场景级单一量。

    证伪方式:cloth2 距夹爪 1.5 m(绝不可能被夹住),但它的 hold 报 1.0;
    并且从轨迹里检查 cloth2 的质点确实一动不动。
    """
    doc = _load("C2_R9_two_grasps.json")
    from simspace.ir import load_model
    from simspace.select import build_plan
    from simspace.lower import lower
    from simspace.engine import simulate_mixed
    m = load_model(doc)
    p = build_plan(m)
    low = lower(m, p)
    sim = simulate_mixed(low.spec, 1.0, 0.002, 1)
    n_cloth = 8 * 8
    total = len(low.spec["particles"])
    gripper_r = next(b["radius"] for b in low.spec["bodies"] if b["id"] == "gripper")
    grasp_r = gripper_r + 0.02
    # cloth2 的质点是否**曾经**进入夹爪的抓取半径?
    min_d = float("inf")
    for fr in sim["frames"]:
        gp = fr["bodies"].get("gripper")
        pts = fr.get("particles") or []
        if not gp:
            continue
        for pp in pts[n_cloth:]:
            d = ((pp[0] - gp["x"]) ** 2 + (pp[1] - gp["y"]) ** 2) ** 0.5
            min_d = min(min_d, d)
    never_grabbed = min_d > grasp_r
    res = _obs(doc)
    obs = res["observables"]
    print("A5 抓取可观测量是不是'逐关系'的")
    print("  cloth2 质点数 =", total - n_cloth, " cloth 质点数 =", n_cloth)
    print(f"  夹爪抓取半径 = {grasp_r:.4f} m;cloth2 质点到夹爪的最小距离 = {min_d:.4f} m")
    print("  ⇒ cloth2 从未进入抓取半径(绝不可能被夹住):", never_grabbed)
    print("  grasp_cloth_hold  =", obs.get("grasp_cloth_hold"))
    print("  grasp_cloth2_hold =", obs.get("grasp_cloth2_hold"),
          " ← cloth2 根本没被夹住")
    print("  两个数字是否相同:", obs.get("grasp_cloth_hold") == obs.get("grasp_cloth2_hold"))
    print("  证书:", {k: v["verdict"] for k, v in _certs(res).items()})
    return (never_grabbed
            and obs.get("grasp_cloth2_hold") == obs.get("grasp_cloth_hold"))


# --------------------------------------------------------------- A6
def a6_exit_codes_cannot_distinguish():
    """A6:CLI 退出码无法区分 FAIL 与 UNKNOWN(DESIGN §21.2 承诺 1=FAIL / 3=不确定)。

    证伪方式:跑一个必然 FAIL 的场景与一个必然 UNKNOWN 的场景,比较退出码。
    """
    import subprocess
    kdir = KERNEL
    fail_doc = os.path.join(ROOT, "examples", "gear_jam.json")
    unk_doc = os.path.join(VERIF, "C2_R3_thermal_chain.json")
    codes = {}
    for label, path in (("FAIL(gear_jam)", fail_doc), ("UNKNOWN(thermal)", unk_doc)):
        p = subprocess.run([sys.executable, "-m", "simspace.cli", "run", path,
                            "--out", "/tmp/c2_exit"],
                           cwd=kdir, capture_output=True, text=True)
        codes[label] = p.returncode
    print("A6 退出码能否区分 FAIL 与 UNKNOWN")
    print("  退出码:", codes)
    print("  DESIGN §21.2 承诺: 0 全通过 / 1 有 FAIL / 2 模型非法 / 3 判定不确定")
    print("  ⇒ 两者都是 2:", codes.get("FAIL(gear_jam)") == codes.get("UNKNOWN(thermal)") == 2)
    return codes.get("FAIL(gear_jam)") == codes.get("UNKNOWN(thermal)") == 2


def main():
    print(SEP)
    print("C2 A/B 对照实验 —— 证伪用(每条:只改一处,看结论变不变)")
    print(SEP)
    results = {}
    for name, fn in (("A1", a1_unknown_top_level_sections_ignored),
                     ("A2", a2_fracture_attribute_ignored),
                     ("A3", a3_predicate_window_ignored),
                     ("A4", a4_certificate_has_no_provenance),
                     ("A5", a5_grasp_number_is_scene_wide),
                     ("A6", a6_exit_codes_cannot_distinguish)):
        print()
        print("-" * 78)
        try:
            results[name] = bool(fn())
        except Exception as e:                      # noqa: BLE001
            print(f"  !! 对照实验失败: {type(e).__name__}: {e}")
            results[name] = False
    print()
    print(SEP)
    print("汇总(全部为 True 表示'该处声明未被内核消费 / 该处契约未兑现'):")
    for k, v in results.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
