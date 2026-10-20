"""负例(错误模型)回归:必须命中**预期的层与错误码**,不允许"任何错误都算过"。

每个负例都断言三件事:
  1. 错误码正确;
  2. 层正确(且没有更早的层就已经失败);
  3. 错误信息里带可操作的路径 / 期望值(Agent 能据此改模型)。

覆盖的错误码 → 层:
  L1  UNKNOWN_RELATION_TYPE / DANGLING_REFERENCE / DANGLING_PREDICATE_REF
      BAD_ARITY / UNKNOWN_ENTITY_KIND / DUPLICATE_PREDICATE / UNKNOWN_IMPLEMENTATION
      MISSING_QUERY / IR_PARSE_ERROR / SELF_CONNECTION / UNKNOWN_MATERIAL
  L2  MISSING_PARAM / DIM_MISMATCH / PARAM_OUT_OF_RANGE / ENTITY_KIND_MISMATCH
  L3  RATIO_TEETH_INCONSISTENT / INIT_RATIO_INCONSISTENT / NONPOSITIVE_MASS
      BAD_LIMITS / BAD_EFFICIENCY / BAD_RATIO
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (_HERE, os.path.dirname(_HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from cases import case  # noqa: E402
from harness import (  # noqa: E402
    Ctx, add_depends_on, del_relation_param, diagnostics_with, drop_relation,
    entity_of, load_scenario, relation_of, set_entity_property, set_entity_state,
    set_predicate, set_relation_param, set_relation_type,
)

# 基础模型:gear_pair(齿轮副)+ robot_arm(机械臂)+ robot_pick_cloth(布料),三者结构都合规
GEAR = "gear_pair"
ARM = "robot_arm"
CLOTH = "robot_pick_cloth"


def _expect(t: Ctx, doc: Dict[str, Any], level: str, code: str, why: str,
            expect_path: str = "", expect_value: str = "",
            expect_hint: bool = False) -> Dict[str, Any]:
    """跑 plan,断言命中预期的层与错误码。"""
    from simspace.run import plan_document

    res = plan_document(doc)
    extra = f"错误码={code} 层={level} 场景说明={why}"
    t.ok(res.get("ok") is False, f"期望静态检查失败,但通过了({code})", extra)
    if res.get("level_reached") is not None:
        # 模型能加载时,失败层就是最后跑到的层
        t.eq(res.get("level_reached"), level, f"失败发生的层(期望 {level})", extra)

    hits: List[Dict[str, Any]] = diagnostics_with(res, level, code)
    t.ok(bool(hits), f"未命中预期错误码 {code}",
         f"实际诊断: {[(d.get('level'), d.get('code'), d.get('path')) for d in res.get('diagnostics', [])]}")
    if expect_path:
        picked = [d for d in hits if expect_path in str(d.get("path"))]
        t.ok(bool(picked), f"错误码 {code} 的诊断路径未指向 {expect_path}",
             f"实际路径: {[d.get('path') for d in hits]}")
        hits = picked or hits
    d = hits[0]

    # 3) 可操作信息:路径 + 期望值
    t.ok(bool(d.get("path")), f"诊断 {code} 缺少路径(path)", extra)
    t.ok(str(d.get("path")).startswith("$"), f"诊断 {code} 的路径不是 JSON 路径: {d.get('path')}", extra)
    if expect_value:
        blob = " | ".join(str(x) for x in (d.get("expected"), d.get("actual"),
                                           d.get("message"), d.get("hint")) if x)
        t.ok(bool(blob), f"诊断 {code} 缺少任何可操作信息(expected/actual/message/hint)", extra)
        t.contains(blob, expect_value,
                   f"诊断 {code} 的信息里未出现 {expect_value}", extra)
    if expect_hint:
        t.ok(bool(d.get("hint")), f"诊断 {code} 缺少可操作提示(hint)", extra)

    # run 路径也必须拒绝(不能只有 plan 拦得住)
    from simspace.run import run_document
    rres = run_document(doc, {"horizon": 0.0, "dt": 0.002, "artifact_dir": None})
    t.eq(rres.get("status"), "invalid", f"run 应当拒绝非法模型({code})", extra)
    rhits = diagnostics_with(rres, level, code)
    t.ok(bool(rhits), f"run 未报告预期错误码 {code}", extra)
    return d


# ================================================================== L1
@case("negative_L1_unknown_relation_type", timeout=60.0)
def t_unknown_relation_type(t: Ctx):
    """未知关系类型 → L1 / UNKNOWN_RELATION_TYPE"""
    doc = load_scenario(GEAR)
    doc = set_relation_type(doc, "gearAB", "hyperdrive")
    _expect(t, doc, "L1", "UNKNOWN_RELATION_TYPE", "把 transmission 改成不存在的类型",
            expect_path="gearAB", expect_value="transmission")


@case("negative_L1_dangling_reference", timeout=60.0)
def t_dangling_reference(t: Ctx):
    """悬空实体引用 → L1 / DANGLING_REFERENCE"""
    doc = load_scenario(GEAR)
    for r in doc["relations"]:
        if r["id"] == "gearAB":
            r["between"] = ["gearA", "gearZ"]
    _expect(t, doc, "L1", "DANGLING_REFERENCE", "关系引用了不存在的实体 gearZ",
            expect_path="between", expect_value="gearZ")


@case("negative_L1_dangling_predicate_ref", timeout=60.0)
def t_dangling_predicate_ref(t: Ctx):
    """谓词引用不存在的关系 → L1 / DANGLING_PREDICATE_REF"""
    doc = load_scenario(GEAR)
    doc = add_depends_on(doc, "ratio_ok", "gearXY")
    _expect(t, doc, "L1", "DANGLING_PREDICATE_REF", "谓词 depends_on 指向不存在的关系",
            expect_path="depends_on", expect_value="gearXY")


@case("negative_L1_bad_arity", timeout=60.0)
def t_bad_arity(t: Ctx):
    """关系元数不符 → L1 / BAD_ARITY"""
    doc = load_scenario(GEAR)
    for r in doc["relations"]:
        if r["id"] == "gearAB":
            r["between"] = ["gearA"]
    _expect(t, doc, "L1", "BAD_ARITY", "transmission 需要 2 个参与实体",
            expect_path="gearAB")


@case("negative_L1_unknown_entity_kind", timeout=60.0)
def t_unknown_entity_kind(t: Ctx):
    """未知实体类型 → L1 / UNKNOWN_ENTITY_KIND"""
    doc = load_scenario(GEAR)
    for e in doc["entities"]:
        if e["id"] == "gearA":
            e["kind"] = "unicorn"
    _expect(t, doc, "L1", "UNKNOWN_ENTITY_KIND", "实体 kind 不在注册表里",
            expect_path="gearA", expect_value="body")


@case("negative_L1_duplicate_predicate", timeout=60.0)
def t_duplicate_predicate(t: Ctx):
    """谓词 id 重复 → L1 / DUPLICATE_PREDICATE"""
    doc = load_scenario(GEAR)
    doc["query"]["predicates"].append({"id": "ratio_ok", "expr": "jam < 0.5"})
    _expect(t, doc, "L1", "DUPLICATE_PREDICATE", "两个谓词用了同一个 id",
            expect_path="predicates")


@case("negative_L1_unknown_implementation", timeout=60.0)
def t_unknown_implementation(t: Ctx):
    """指定了不存在的实现 → L1 / UNKNOWN_IMPLEMENTATION"""
    doc = load_scenario(GEAR)
    for r in doc["relations"]:
        if r["id"] == "gearAB":
            r["impl_pref"] = ["quantum_gear"]
    _expect(t, doc, "L1", "UNKNOWN_IMPLEMENTATION", "impl_pref 指向未注册的实现",
            expect_path="gearAB", expect_value="mesh_tooth")


@case("negative_L1_missing_query", timeout=60.0)
def t_missing_query(t: Ctx):
    """缺少 query 段 → L1 / MISSING_QUERY"""
    doc = load_scenario(GEAR)
    doc.pop("query", None)
    _expect(t, doc, "L1", "MISSING_QUERY", "模型必须说明要回答什么问题",
            expect_path="query", expect_hint=True)


@case("negative_L1_self_connection", timeout=60.0)
def t_self_connection(t: Ctx):
    """关系两端是同一实体 → L1 / SELF_CONNECTION"""
    doc = load_scenario(GEAR)
    for r in doc["relations"]:
        if r["id"] == "gearAB":
            r["between"] = ["gearA", "gearA"]
    _expect(t, doc, "L1", "SELF_CONNECTION", "transmission 不能自连",
            expect_path="gearAB")


@case("negative_L1_unknown_material", timeout=60.0)
def t_unknown_material(t: Ctx):
    """引用未定义的材料 → L1 / UNKNOWN_MATERIAL"""
    doc = load_scenario(GEAR)
    for e in doc["entities"]:
        if e["id"] == "gearA":
            e["material"] = "unobtainium"
    _expect(t, doc, "L1", "UNKNOWN_MATERIAL", "实体引用了不存在的材料",
            expect_path="gearA", expect_value="unobtainium")


@case("negative_L1_ir_parse_error", timeout=60.0)
def t_ir_parse_error(t: Ctx):
    """schema 版本不支持 → L1 / IR_PARSE_ERROR"""
    doc = load_scenario(GEAR)
    doc.pop("schema", None)
    _expect(t, doc, "L1", "IR_PARSE_ERROR", "模型文档缺少 schema 字段",
            expect_path="$", expect_value="simspace/model@1")


# ================================================================== L2
@case("negative_L2_missing_param", timeout=60.0)
def t_missing_param(t: Ctx):
    """缺失必填参数 → L2 / MISSING_PARAM"""
    doc = load_scenario(GEAR)
    doc = del_relation_param(doc, "gearAB", "ratio")
    _expect(t, doc, "L2", "MISSING_PARAM", "transmission 的 ratio 是必填参数",
            expect_path="gearAB", expect_value="ratio")


@case("negative_L2_dim_mismatch", timeout=60.0)
def t_dim_mismatch(t: Ctx):
    """量纲错误 → L2 / DIM_MISMATCH"""
    doc = load_scenario(GEAR)
    doc = set_relation_param(doc, "gearAB", "max_torque", "40 kg")
    _expect(t, doc, "L2", "DIM_MISMATCH", "max_torque 应该是力矩量纲而不是质量",
            expect_path="max_torque", expect_value="m^2*kg/s^2")


@case("negative_L2_param_out_of_range", timeout=60.0)
def t_param_out_of_range(t: Ctx):
    """参数越界 → L2 / PARAM_OUT_OF_RANGE"""
    doc = load_scenario(CLOTH)
    doc = set_relation_param(doc, "grasp_cloth", "friction", "9")
    _expect(t, doc, "L2", "PARAM_OUT_OF_RANGE", "库仑摩擦系数上界是 5",
            expect_path="friction", expect_value="<= 5")


@case("negative_L2_entity_kind_mismatch", timeout=60.0)
def t_entity_kind_mismatch(t: Ctx):
    """实体类型不被关系接受 → L2 / ENTITY_KIND_MISMATCH"""
    doc = load_scenario(GEAR)
    for e in doc["entities"]:
        if e["id"] == "gearB":
            e["kind"] = "deformable"
            e["dof"] = "pointwise"
    _expect(t, doc, "L2", "ENTITY_KIND_MISMATCH", "transmission 不接受柔性体",
            expect_path="gearAB", expect_value="body")


# ================================================================== L3
@case("negative_L3_ratio_teeth_inconsistent", timeout=60.0)
def t_ratio_teeth_inconsistent(t: Ctx):
    """齿数与传动比矛盾 → L3 / RATIO_TEETH_INCONSISTENT"""
    doc = load_scenario(GEAR)
    doc = set_relation_param(doc, "gearAB", "ratio", "1.0")
    _expect(t, doc, "L3", "RATIO_TEETH_INCONSISTENT", "teeth 20/40 与 ratio=1.0 矛盾",
            expect_path="ratio", expect_value="0.5")


@case("negative_L3_init_ratio_inconsistent", timeout=60.0)
def t_init_ratio_inconsistent(t: Ctx):
    """初始角速度与传动比矛盾 → L3 / INIT_RATIO_INCONSISTENT"""
    doc = load_scenario(GEAR)
    # 初始角速度必须写成裸数值(带单位的字符串不参与初值一致性检查)
    doc = set_entity_state(doc, "gearA", "omega", 1.0)
    doc = set_entity_state(doc, "gearB", "omega", 3.0)
    _expect(t, doc, "L3", "INIT_RATIO_INCONSISTENT", "speed_out 必须等于 ratio*speed_in",
            expect_path="gearAB", expect_value="rad/s")


@case("negative_L3_nonpositive_mass", timeout=60.0)
def t_nonpositive_mass(t: Ctx):
    """质量非正 → L3 / NONPOSITIVE_MASS"""
    doc = load_scenario(GEAR)
    doc = set_entity_property(doc, "gearA", "mass", "-1 kg")
    _expect(t, doc, "L3", "NONPOSITIVE_MASS", "质量必须为正",
            expect_path="mass", expect_value="> 0")


@case("negative_L3_bad_limits", timeout=60.0)
def t_bad_limits(t: Ctx):
    """关节限位反了 → L3 / BAD_LIMITS"""
    doc = load_scenario(ARM)
    doc = set_relation_param(doc, "j1", "limit_lo", "170 deg")
    doc = set_relation_param(doc, "j1", "limit_hi", "-170 deg")
    _expect(t, doc, "L3", "BAD_LIMITS", "limit_lo 必须小于 limit_hi",
            expect_path="j1", expect_value="limit_lo < limit_hi")


@case("negative_L3_bad_efficiency", timeout=60.0)
def t_bad_efficiency(t: Ctx):
    """传动效率越界 → L3 / BAD_EFFICIENCY"""
    doc = load_scenario(GEAR)
    doc = set_relation_param(doc, "gearAB", "efficiency", "0")
    _expect(t, doc, "L3", "BAD_EFFICIENCY", "效率必须落在 (0,1]",
            expect_path="efficiency", expect_value="(0, 1]")


@case("negative_L3_bad_ratio", timeout=60.0)
def t_bad_ratio(t: Ctx):
    """传动比为 0 → L3 / BAD_RATIO"""
    doc = load_scenario(GEAR)
    doc = set_relation_param(doc, "gearAB", "ratio", "0")
    _expect(t, doc, "L3", "BAD_RATIO", "传动比不能为 0",
            expect_path="ratio", expect_value="!= 0")


# ================================================================== 错误信息可操作性
@case("negative_error_message_actionable", timeout=60.0)
def t_error_message_actionable(t: Ctx):
    """错误信息必须带"期望值 + 实际值",Agent 才能据此改模型。"""
    from simspace.run import plan_document
    doc = load_scenario(GEAR)
    doc = set_relation_param(doc, "gearAB", "max_torque", "40 kg")
    res = plan_document(doc)
    d = diagnostics_with(res, "L2", "DIM_MISMATCH")[0]
    t.ok(d.get("expected") and d.get("actual"),
         "DIM_MISMATCH 必须同时给出期望量纲与实际量纲", f"实际诊断: {d}")
    t.ne(d.get("expected"), d.get("actual"),
         "DIM_MISMATCH 的期望量纲与实际量纲不应相同", f"实际诊断: {d}")
