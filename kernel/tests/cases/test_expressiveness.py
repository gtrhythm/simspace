"""C2 表达力论证:把案例集逼出来的**已知缺陷**钉成回归用例。

> ⚠️ **这些用例断言的是"当前的缺陷行为",不是"期望的行为"。**
> 目的:让缺陷**可观测、可复现**,并且在将来被修掉的那一刻**立刻变红**,
> 从而强制修复者同时更新断言(而不是悄悄改变语义)。
> 修掉某条缺陷时:把该用例的断言翻转成期望行为,并在提交说明里写清"行为变了"。
>
> 缺陷编号与出处:
>   C2-B1  `run.py` 拼 ERROR 证书时引用了未导入的常量 ⇒ 用户笔误导致进程崩溃
>   C2-B2  L2 的自由度检查是"否决式"而非"筛选式" ⇒ 选档器本来能选对也被挡在门外
>   C2-B3  未知顶层段被静默忽略(§14.11 规定应 L1 报错)⇒ 拼装写错看起来"正常"
>   C2-B4  `Impl.provides` 契约与 probes.py 的实际产出不一致(35 个承诺里 25 个没有产出)
>   C2-B5  抓取的可观测量是**场景级**单一量,不是逐关系的 ⇒ 会为不存在的抓取发 PASS
>   C2-B6  证书没有 provenance(引擎/步长/种子/模型哈希)⇒ 第三方无法定位"哪一次运行"
>   C2-B7  `registry.py` 里 `Impl("ideal_source", …, provides=("torque_limit"))` 少一个逗号
>   C2-B8  CLI 退出码无法区分 FAIL 与 UNKNOWN(§21.2 承诺 1=FAIL / 3=不确定)
"""
from __future__ import annotations

import copy
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from harness import Ctx  # noqa: E402

VERIF_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))))), "docs", "research", "verification")


def _c2(name):
    with open(os.path.join(VERIF_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def _run(doc, horizon=None, dt=0.002):
    from simspace.run import run_document
    return run_document(doc, {"horizon": horizon or 0.0, "dt": dt, "artifact_dir": None})


def _plan(doc):
    from simspace.run import plan_document
    return plan_document(doc)


def _cert(res, pid):
    for c in res.get("certificates", []):
        if c["predicate"] == pid:
            return c
    return {}


# --------------------------------------------------------------------- B1
@case("expressiveness_known_issue_C2B1_unparsable_predicate_crashes_run", timeout=60.0)
def t_b1(t: Ctx):
    """C2-B1:谓词表达式无法解析时,run 应当返回结构化 ERROR 证书,今天却是 NameError 崩溃。"""
    doc = _c2("C2_R14b_disjunction.json")
    crashed = None
    try:
        _run(doc)
    except Exception as e:                       # noqa: BLE001
        crashed = f"{type(e).__name__}: {e}"
    t.ok(crashed is not None,
         "期望当前行为:run 因未导入的常量 ERROR 崩溃(run.py `_certificates` 拼 ERROR 证书时)",
         "实际:run 正常返回 —— 说明 C2-B1 已被修复,请把本用例翻转成"
         "『断言 verdict == ERROR 且进程不抛异常』")
    t.contains(crashed, "NameError", "崩溃应当是 NameError: name 'ERROR' is not defined")
    t.contains(crashed, "'ERROR' is not defined", "崩溃信息应指出缺失的常量名")


# --------------------------------------------------------------------- B2
@case("expressiveness_known_issue_C2B2_l2_dof_check_vetoes_unselected_candidates", timeout=60.0)
def t_b2(t: Ctx):
    """C2-B2:L2 的自由度检查对**所有**候选实现做否决,而不是只对被选中的实现。"""
    doc = _c2("C2_R11_l2_dof_veto.json")
    res = _plan(doc)
    t.ok(not res.get("ok"), "当前行为:L2 拒绝这份模型(静态检查不通过)", f"实际:{res}")
    codes = [d.get("code") for d in res.get("diagnostics", [])]
    t.contains(codes, "DOF_UNSUPPORTED", "应当报 DOF_UNSUPPORTED")
    # 同一个模型,只要显式写 impl_pref(只查被偏好的实现)就能通过 ⇒ 证明是检查策略问题
    doc2 = copy.deepcopy(doc)
    for rel in doc2["relations"]:
        if rel["type"] == "fluid_coupling":
            rel["impl_pref"] = ["resolved_cfd"]
    res2 = _plan(doc2)
    t.ok(res2.get("ok"),
         "同一份模型加上 impl_pref:[resolved_cfd] 后应当通过静态检查 —— "
         "这证明 L2 的否决对象选错了(应查被选中的实现,而不是全部候选)",
         f"实际:{res2.get('diagnostics')}")


# --------------------------------------------------------------------- B3
@case("expressiveness_known_issue_C2B3_unknown_top_level_sections_are_ignored", timeout=60.0)
def t_b3(t: Ctx):
    """C2-B3:未知顶层段(space.rules/laws/library/uses/containment)被静默忽略。"""
    doc = _c2("C2_R6_wear_law_ignored.json")
    res = _plan(doc)
    t.ok(res.get("ok"), "当前行为:静态检查通过(没有对未知顶层段的任何诊断)", f"实际:{res}")
    t.eq(res.get("diagnostics", []), [], "当前行为:诊断列表为空(未知段没有被抱怨)")
    stripped = copy.deepcopy(doc)
    for k in ("laws", "library", "uses", "containment"):
        stripped.pop(k, None)
    stripped["space"].pop("rules", None)
    a = _run(doc)["observables"]
    b = _run(stripped)["observables"]
    t.eq(a, b, "当前行为:删掉这些段后可观测量逐位相同(说明它们从未被消费)")


# --------------------------------------------------------------------- B4
@case("expressiveness_known_issue_C2B4_provides_contract_mismatch_with_probes", timeout=60.0)
def t_b4(t: Ctx):
    """C2-B4:实现晶格承诺的可观测量,大部分在 probes.py 里根本没有产出。"""
    from simspace.registry import RELATION_TYPES
    promised = set()
    for rt in RELATION_TYPES.values():
        for impl in rt.implementations:
            if isinstance(impl.provides, tuple):
                promised.update(impl.provides)
    # probes.py 里真正会写进 obs 的名字(AST 扫描)
    import ast
    src = os.path.join(os.path.dirname(os.path.dirname(_HERE)), "simspace", "probes.py")
    with open(src, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())
    produced = set()
    suffixes = set()
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for tg in targets:
            if not isinstance(tg, ast.Subscript):
                continue
            if not (isinstance(tg.value, ast.Name) and tg.value.id == "obs"):
                continue
            try:
                s = ast.unparse(tg.slice)
            except Exception:                    # noqa: BLE001
                continue
            if s.startswith(("f\"", "f'")):
                body = s[2:-1]
                if "}" in body:
                    tail = body.rsplit("}", 1)[1]
                    if tail:
                        suffixes.add(tail)
            else:
                try:
                    produced.add(ast.literal_eval(tg.slice))
                except Exception:                # noqa: BLE001
                    pass
    missing = sorted(n for n in promised
                     if n not in produced and not any(s.endswith("_" + n) for s in suffixes))
    t.ok(len(missing) >= 20,
         "当前行为:实现晶格承诺的可观测量里,有 ≥20 个在 probes.py 里根本没有对应产出",
         f"实际只有 {len(missing)} 个:{missing}")
    for n in ("speed_out", "grasp_slip", "reaction_force", "wear_rate", "temperature"):
        t.contains(missing, n, f"'{n}' 是典型的'承诺了但产不出'")


# --------------------------------------------------------------------- B5
@case("expressiveness_known_issue_C2B5_grasp_observables_are_scene_wide", timeout=120.0)
def t_b5(t: Ctx):
    """C2-B5:抓取的可观测量是场景级单一量,不是逐关系的。"""
    doc = _c2("C2_R9_two_grasps.json")
    res = _run(doc, horizon=1.0)
    obs = res["observables"]
    t.eq(obs.get("grasp_cloth2_hold"), obs.get("grasp_cloth_hold"),
         "当前行为:两条抓取关系拿到同一个数(场景级),而不是各自的数")
    t.close(obs.get("grasp_cloth2_hold"), 1.0,
            "当前行为:cloth2(距夹爪 1.16 m,从未进入抓取半径)的 hold 也报 1.0",
            extra="若本用例失败,说明 C2-B5 已被修复")
    c = _cert(res, "hold_cloth2_scoped")
    t.eq(c.get("verdict"), "PASS",
         "当前行为:为一个物理上不存在的抓取发出 PASS",
         "若本用例失败,说明 C2-B5 已被修复,请翻转成 '期望 UNKNOWN 或逐关系数值'")


# --------------------------------------------------------------------- B6
@case("expressiveness_known_issue_C2B6_certificate_has_no_provenance", timeout=60.0)
def t_b6(t: Ctx):
    """C2-B6:证书里没有 provenance(引擎/步长/种子/模型哈希)。"""
    res = _run(_c2("C2_R1_wind_crane.json"))
    c = _cert(res, "torque_ok")
    keys = set(c.keys())
    for k in ("provenance", "hash", "ir_hash", "model_hash", "seed", "dt"):
        t.ok(k not in keys, f"当前行为:证书里没有 '{k}' 字段", f"实际字段:{sorted(keys)}")
    t.contains(keys, "assumptions", "证书仍然带 assumptions(前提账本)")


# --------------------------------------------------------------------- B7
@case("expressiveness_known_issue_C2B7_impl_provides_is_string_for_ideal_source", timeout=60.0)
def t_b7(t: Ctx):
    """C2-B7:registry.py 里 ideal_source 的 provides 少一个逗号 ⇒ 是字符串不是元组。"""
    from simspace.registry import RELATION_TYPES
    rt = RELATION_TYPES["actuation"]
    impl = rt.impl("ideal_source")
    t.ok(not isinstance(impl.provides, tuple),
         "当前行为:ideal_source.provides 是 str 而不是 tuple(少一个逗号)",
         f"实际:{impl.provides!r}")
    t.ok("torque_limit" not in set(impl.provides),
         "当前行为:set(provides) 里没有 'torque_limit'(它是 11 个字符的集合)")
    # 后果:一个声明 provides torque_limit 的实现永远无法被选档器认定能产出它
    res = _plan(_c2("C2_R17_torque_limit_contract.json"))
    sel = (res.get("plan") or {}).get("selections", {}).get("m1", {})
    t.contains(sel.get("missing_provides", []), "torque_limit",
               "当前行为:选档器说 ideal_source '缺少 torque_limit' —— 尽管它声明 provides 它")


# --------------------------------------------------------------------- B8
@case("expressiveness_known_issue_C2B8_exit_code_cannot_distinguish_fail_and_unknown", timeout=120.0)
def t_b8(t: Ctx):
    """C2-B8:CLI 退出码无法区分 FAIL 与 UNKNOWN(§21.2 承诺 1=FAIL / 3=不确定)。"""
    import subprocess
    kernel_dir = os.path.dirname(os.path.dirname(_HERE))
    codes = {}
    for label, path in (("fail", os.path.join(os.path.dirname(kernel_dir), "examples", "gear_jam.json")),
                        ("unknown", os.path.join(VERIF_DIR, "C2_R3_thermal_chain.json"))):
        p = subprocess.run([sys.executable, "-m", "simspace.cli", "run", path, "--out", "/tmp/c2_exit"],
                           cwd=kernel_dir, capture_output=True, text=True)
        codes[label] = p.returncode
    t.eq(codes.get("fail"), codes.get("unknown"),
         "当前行为:FAIL 与 UNKNOWN 的退出码相同(都是 2)", f"实际:{codes}")
    t.eq(codes.get("fail"), 2, "当前行为:退出码是 2(而 §21.2 约定 2 = 模型非法)")


# --------------------------------------------------------------------- C1
@case("expressiveness_criterion_c1_species_transport_needs_new_relation_type", timeout=60.0)
def t_c1(t: Ctx):
    """反例探针:物质/组分输运必须新增关系类型 ⇒ C1(表达闭包)在当前词表下不成立。"""
    res = _plan(_c2("C2_R12_species_transport.json"))
    t.ok(not res.get("ok"), "当前行为:静态检查不通过")
    codes = [d.get("code") for d in res.get("diagnostics", [])]
    t.contains(codes, "UNKNOWN_RELATION_TYPE", "应当报 UNKNOWN_RELATION_TYPE")
    t.contains(res.get("diagnostics", [])[0].get("expected", ""), "fluid_coupling",
               "诊断里应当列出现有的 11 个关系类型,便于判断'确实没有能用的'")


# --------------------------------------------------------------------- C3
@case("expressiveness_criterion_c2_speed_out_plan_says_yes_run_says_unknown", timeout=60.0)
def t_c2(t: Ctx):
    """反例探针:plan 说"这个实现能产出 speed_out",run 却判 UNKNOWN。"""
    doc = _c2("C2_R8_speed_out_contract.json")
    plan = _plan(doc)
    sel = (plan.get("plan") or {}).get("selections", {}).get("gearAB", {})
    t.eq(sel.get("impl"), "mesh_tooth", "选档器应选 mesh_tooth")
    t.contains(sel.get("reason", ""), "speed_out",
               "选档理由里应当出现 speed_out(即它认为 mesh_tooth 能产出)")
    res = _run(doc)
    c = _cert(res, "speed_ok")
    t.eq(c.get("verdict"), "UNKNOWN",
         "当前行为:run 判 UNKNOWN(与 plan 的说法矛盾)")
    t.contains(c.get("reason", ""), "speed_out", "理由里应点名缺失的可观测量")


# --------------------------------------------------------------------- B9
@case("expressiveness_known_issue_C2B9_gear_chain_diagnostic_blind_to_chain_violation",
      timeout=60.0)
def t_b9(t: Ctx):
    """C2-B9:两级传动(共用中间轴)时,引擎内部的 gear.ratio_error 量的是
    "该约束自己投影完的残差",不是**最终状态**的残差 ⇒ 它报 ~0、报 slipping=false,
    而证书里的 ratio_error(按实际角速度算)是 24%。⇒ 组合两级之后结论从 0 变成 24%,
    而引擎自带的诊断说"一切正常"。
    """
    from simspace.ir import load_model
    from simspace.select import build_plan
    from simspace.lower import lower
    from simspace.engine import simulate_planar
    doc = _c2("C2_R18_two_stage_composition.json")
    m = load_model(doc)
    p = build_plan(m)
    low = lower(m, p)
    sim = simulate_planar(low.spec, 3.0, 0.002, 1)
    last = sim["frames"][-1]
    internal = last["gears"]["gearA|gearB"]
    res = _run(doc, horizon=3.0)
    cert = res["observables"].get("gearAB_ratio_error")
    t.close(internal.get("ratio_error"), 0.0,
            "当前行为:引擎内部报的 gearAB ratio_error ≈ 0(它只测自己投影完的残差)",
            extra=f"实际:{internal.get('ratio_error')!r}")
    t.eq(internal.get("slipping"), False, "当前行为:引擎内部报 slipping=false")
    t.ok(cert > 0.1,
         "但证书里的 gearAB_ratio_error(按实际角速度算)显著大于 0",
         f"实际:{cert!r}")
    # 单级对照:同一台减速器只有一级时,两个口径一致(=0)
    single = copy.deepcopy(doc)
    single["relations"] = [r for r in single["relations"] if r["id"] != "gearBC"]
    single["relations"] = [r for r in single["relations"] if r["id"] != "mountC"]
    single["entities"] = [e for e in single["entities"] if e["id"] != "gearC"]
    s2 = _run(single, horizon=3.0)
    t.close(s2["observables"].get("gearAB_ratio_error"), 0.0,
            "单级减速器:速比误差为 0(两个口径一致)—— 说明差异来自组合,不是模型本身")


# --------------------------------------------------------------------- C4
@case("expressiveness_criterion_c2_two_stage_composition_breaks_verdict", timeout=60.0)
def t_c4(t: Ctx):
    """反例探针:组合闭包不成立 —— 两级串联后结论从 PASS 变成 FAIL(24% 速比误差)。"""
    doc = _c2("C2_R18_two_stage_composition.json")
    single = copy.deepcopy(doc)
    single["relations"] = [r for r in single["relations"] if r["id"] != "gearBC"]
    single["relations"] = [r for r in single["relations"] if r["id"] != "mountC"]
    single["entities"] = [e for e in single["entities"] if e["id"] != "gearC"]
    a = _run(single, horizon=3.0)
    b = _run(doc, horizon=3.0)
    t.eq(_cert(a, "ratio_ok")["verdict"], "PASS", "单级:ratio_ok 应为 PASS")
    t.eq(_cert(b, "ratio_ok")["verdict"], "FAIL",
         "两级串联:ratio_ok 变成 FAIL —— 当前行为(组合不守恒)",
         "若本用例失败,说明链式耦合已被修好,请把断言翻转成 '两级也应 PASS'")
