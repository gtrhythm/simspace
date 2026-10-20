"""分层验证:L1 结构 / L2 接口与量纲 / L3 静态物理可行性。

对应编译器类比:
  L1 = verifier(MLIR)   L2 = 类型检查 + 量纲分析   L3 = 约束求解
目的:让"参数缺失/类型错/单位错/初值越界"在**毫秒~秒级**失败,而不是等仿真跑完。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .ir import Entity, Model, Relation
from .registry import (
    ENTITY_KINDS, RELATION_TYPES, Impl, RelationType,
)
from .units import (
    DIMENSIONLESS, Quantity, dim_eq, dim_str, parse_unit,
)

L1 = "L1"
L2 = "L2"
L3 = "L3"
L4 = "L4"
L5 = "L5"


@dataclass
class Diagnostic:
    level: str
    code: str
    path: str
    message: str
    expected: Optional[str] = None
    actual: Optional[str] = None
    hint: str = ""
    fatal: bool = True
    entity: Optional[str] = None
    relation: Optional[str] = None

    def to_json(self) -> Dict[str, Any]:
        d = {
            "level": self.level, "code": self.code, "path": self.path,
            "message": self.message, "fatal": self.fatal,
        }
        for k in ("expected", "actual", "hint", "entity", "relation"):
            v = getattr(self, k)
            if v:
                d[k] = v
        return d

    def __str__(self):
        s = f"[{self.level}:{self.code}] {self.path} — {self.message}"
        if self.expected:
            s += f" (期望: {self.expected}"
            s += f", 实际: {self.actual})" if self.actual else ")"
        if self.hint:
            s += f" | 提示: {self.hint}"
        return s


@dataclass
class VerifyResult:
    diagnostics: List[Diagnostic] = field(default_factory=list)
    level_reached: str = L1
    normalized: Dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(d.fatal for d in self.diagnostics)

    @property
    def errors(self) -> List[Diagnostic]:
        return [d for d in self.diagnostics if d.fatal]

    @property
    def warnings(self) -> List[Diagnostic]:
        return [d for d in self.diagnostics if not d.fatal]

    def to_json(self):
        return {
            "ok": self.ok,
            "level_reached": self.level_reached,
            "errors": [d.to_json() for d in self.errors],
            "warnings": [d.to_json() for d in self.warnings],
        }


# ------------------------------------------------------------------ L1
def verify_l1(model: Model) -> VerifyResult:
    res = VerifyResult(level_reached=L1)

    def err(code, path, message, **kw):
        res.diagnostics.append(Diagnostic(L1, code, path, message, fatal=True, **kw))

    def warn(code, path, message, **kw):
        res.diagnostics.append(Diagnostic(L1, code, path, message, fatal=False, **kw))

    entity_ids = set(model.entities)
    for eid, ent in model.entities.items():
        if ent.kind not in ENTITY_KINDS:
            err("UNKNOWN_ENTITY_KIND", f"$.entities[{eid}].kind",
                f"未知实体类型: {ent.kind}",
                expected=f"{', '.join(ENTITY_KINDS)}", actual=ent.kind, entity=eid)
        if ent.material and ent.material not in model.materials:
            err("UNKNOWN_MATERIAL", f"$.entities[{eid}].material",
                f"引用了不存在的材料: {ent.material}",
                expected="已定义材料", actual=ent.material, entity=eid)
        allowed = ENTITY_KINDS[ent.kind].dofs if ent.kind in ENTITY_KINDS else ()
        if allowed and ent.dof not in allowed:
            err("DOF_NOT_ALLOWED_FOR_KIND", f"$.entities[{eid}].dof",
                f"实体类型 {ent.kind} 不支持自由度剖面 {ent.dof}",
                expected=f"{', '.join(allowed)}", actual=ent.dof, entity=eid)

    for rid, rel in model.relations.items():
        if rel.type not in RELATION_TYPES:
            err("UNKNOWN_RELATION_TYPE", f"$.relations[{rid}].type",
                f"未知关系类型: {rel.type}",
                expected=f"{', '.join(RELATION_TYPES)}", actual=rel.type, relation=rid)
            continue
        rt = RELATION_TYPES[rel.type]
        n_ok = rt.arity
        if len(rel.between) not in n_ok:
            err("BAD_ARITY", f"$.relations[{rid}].between",
                f"关系 {rel.type} 需要 {'/'.join(str(n) for n in n_ok)} 个参与实体,"
                f"实际 {len(rel.between)}",
                expected=f"{n_ok} 个 id", actual=f"{len(rel.between)} 个", relation=rid)
        for i, eid in enumerate(rel.between):
            if eid not in entity_ids:
                err("DANGLING_REFERENCE", f"$.relations[{rid}].between[{i}]",
                    f"引用了不存在的实体: {eid}",
                    expected="已定义实体 id", actual=eid, relation=rid)
        if len(set(rel.between)) != len(rel.between) and rel.type not in ("support",):
            err("SELF_CONNECTION", f"$.relations[{rid}].between",
                "关系的两端不能是同一个实体", relation=rid)
        for aname, aval in (rel.attrs or {}).items():
            if isinstance(aval, str) and aname in ("joint", "relation", "body", "entity"):
                if aval not in model.relations and aval not in model.entities:
                    err("DANGLING_ATTR", f"$.relations[{rid}].attrs.{aname}",
                        f"属性 {aname} 引用了不存在的对象: {aval}",
                        expected="已定义关系或实体 id", actual=aval, relation=rid)
        for pref in rel.impl_pref:
            if rt.impl(pref) is None:
                err("UNKNOWN_IMPLEMENTATION", f"$.relations[{rid}].impl_pref",
                    f"关系类型 {rel.type} 没有实现 {pref}",
                    expected=f"{', '.join(i.id for i in rt.implementations)}",
                    actual=pref, relation=rid)

    if model.query is None:
        err("MISSING_QUERY", "$.query",
            "缺少 query 段:系统必须知道要回答什么问题",
            hint="用谓词集描述要判定的指标,例如 "
                 '{"id":"q","predicates":[{"id":"ratio_ok","expr":"ratio_error < 0.01"}]}')
    else:
        if not model.query.predicates:
            err("EMPTY_QUERY", "$.query.predicates", "query 至少需要一个谓词")
        pids = [p.id for p in model.query.predicates]
        if len(set(pids)) != len(pids):
            err("DUPLICATE_PREDICATE", "$.query.predicates", "谓词 id 重复")
        for p in model.query.predicates:
            if not p.expr.strip():
                err("EMPTY_PREDICATE_EXPR", f"$.query.predicates[{p.id}]",
                    "谓词缺少表达式")
            for did in p.depends_on:
                if did not in model.relations:
                    err("DANGLING_PREDICATE_REF", f"$.query.predicates[{p.id}].depends_on",
                        f"谓词依赖了不存在的关系: {did}",
                        expected="已定义关系 id", actual=did)

    return res


# ------------------------------------------------------------------ L2
def _geom_to_si(ent: Entity, res: VerifyResult) -> Dict[str, Any]:
    """几何归一化到 SI。返回归一化后的几何字典。"""
    g = dict(ent.geometry or {})
    unit = g.pop("unit", None)
    scale = 1.0
    if unit:
        dim, sc = parse_unit(unit)
        if not dim_eq(dim, (1, 0, 0, 0, 0, 0, 0)):
            res.diagnostics.append(Diagnostic(
                L2, "GEOM_UNIT_NOT_LENGTH", f"$.entities[{ent.id}].geometry.unit",
                f"几何单位 {unit!r} 不是长度量纲", fatal=True, entity=ent.id))
        scale = sc
    for key in ("size", "extents", "radius", "height", "length", "width", "thickness", "spacing"):
        if key in g and isinstance(g[key], (int, float)):
            g[key] = float(g[key]) * scale
    for key in ("size_mm", "radius_mm", "spacing_mm"):
        if key in g:
            g[key.replace("_mm", "")] = float(g[key]) * 1e-3
            del g[key]
    if "size" in g and isinstance(g["size"], list):
        g["size"] = [float(v) * scale for v in g["size"]]
    if "extents" in g and isinstance(g["extents"], list):
        g["extents"] = [float(v) * scale for v in g["extents"]]
    g["_unit_scale"] = scale
    return g


def verify_l2(model: Model) -> VerifyResult:
    res = VerifyResult(level_reached=L2)

    def err(code, path, message, **kw):
        res.diagnostics.append(Diagnostic(L2, code, path, message, fatal=True, **kw))

    def warn(code, path, message, **kw):
        res.diagnostics.append(Diagnostic(L2, code, path, message, fatal=False, **kw))

    normalized_geoms: Dict[str, Any] = {}
    for eid, ent in model.entities.items():
        normalized_geoms[eid] = _geom_to_si(ent, res)

    for rid, rel in model.relations.items():
        rt = RELATION_TYPES.get(rel.type)
        if rt is None:
            continue
        if rt.name == "actuation":
            _check_actuation_target(rel, rid, err)
        # 参数存在性 / 量纲 / 值域
        for ps in rt.params:
            qv = rel.p(ps.name)
            if qv is None:
                if ps.required:
                    err("MISSING_PARAM", f"$.relations[{rid}].params.{ps.name}",
                        f"关系 {rel.type} 缺少必填参数 {ps.name}",
                        expected=dim_str(ps.dim), hint=ps.desc or None, relation=rid)
                continue
            if rt.name == "actuation" and ps.name == "target":
                continue      # target 的量纲由 control_law 决定,单独校验
            if not dim_eq(qv.dim, ps.dim):
                err("DIM_MISMATCH", f"$.relations[{rid}].params.{ps.name}",
                    f"参数 {ps.name} 量纲错误",
                    expected=dim_str(ps.dim), actual=dim_str(qv.dim), relation=rid)
                continue
            if ps.minimum is not None and qv.value < ps.minimum:
                err("PARAM_OUT_OF_RANGE", f"$.relations[{rid}].params.{ps.name}",
                    f"参数 {ps.name} = {qv.value:g} 低于下界 {ps.minimum:g}",
                    expected=f">= {ps.minimum:g}", actual=f"{qv.value:g}", relation=rid)
            if ps.maximum is not None and qv.value > ps.maximum:
                err("PARAM_OUT_OF_RANGE", f"$.relations[{rid}].params.{ps.name}",
                    f"参数 {ps.name} = {qv.value:g} 超过上界 {ps.maximum:g}",
                    expected=f"<= {ps.maximum:g}", actual=f"{qv.value:g}", relation=rid)
        for pname in rel.params:
            if rt.param(pname) is None:
                warn("UNKNOWN_PARAM", f"$.relations[{rid}].params.{pname}",
                     f"关系 {rel.type} 不认识参数 {pname},已忽略",
                     relation=rid)

        # 实体类型匹配
        for i, eid in enumerate(rel.between):
            ent = model.entity(eid)
            if ent is None:
                continue
            if ent.kind not in rt.entity_kinds:
                err("ENTITY_KIND_MISMATCH", f"$.relations[{rid}].between[{i}]",
                    f"关系 {rel.type} 不接受实体类型 {ent.kind}({eid})",
                    expected=f"{', '.join(rt.entity_kinds)}", actual=ent.kind, relation=rid)

        # 实现与自由度剖面的兼容性
        cands = [i for i in rt.implementations]
        if rel.impl_pref:
            chosen = [rt.impl(p) for p in rel.impl_pref if rt.impl(p)]
        else:
            chosen = cands
        if not chosen:
            err("NO_VIABLE_IMPLEMENTATION", f"$.relations[{rid}]",
                f"关系 {rel.type} 没有任何可用实现(自由度剖面不匹配)",
                relation=rid)
        else:
            for impl in chosen:
                bad = [eid for eid in rel.between
                       if model.entity(eid) is not None
                       and model.entity(eid).dof not in impl.dof_support]
                if bad:
                    err("DOF_UNSUPPORTED", f"$.relations[{rid}].impl_pref",
                        f"实现 {impl.id} 不支持实体 {', '.join(bad)} 的自由度剖面",
                        expected=f"支持 {', '.join(impl.dof_support)}",
                        actual=f"{', '.join(model.entity(e).dof for e in bad)}",
                        relation=rid)

    res.normalized["geometry"] = normalized_geoms
    return res


def _check_actuation_target(rel: Relation, rid: str, err):
    """执行器目标量的量纲由控制律决定:0=力矩 1=速度 2=位置。"""
    tq = rel.p("target")
    cl = rel.p("control_law")
    if tq is None:
        return
    law = int(cl.value) if cl is not None else 0
    expect = {0: dim_torque(), 1: dim_angvel(), 2: dim_angle()}[law]
    if not dim_eq(tq.dim, expect):
        err("DIM_MISMATCH", f"$.relations[{rid}].params.target",
            f"执行器目标量的量纲与 control_law={law} 不符"
            f"({'力矩' if law == 0 else '角速度' if law == 1 else '角度'})",
            expected=dim_str(expect), actual=dim_str(tq.dim), relation=rid)


def dim_torque():
    from .registry import DIM_TORQUE
    return DIM_TORQUE


def dim_angvel():
    from .units import dim_pow
    return dim_pow((0, 0, 1, 0, 0, 0, 0), -1)


def dim_angle():
    from .units import DIMENSIONLESS
    return DIMENSIONLESS


def _candidate_impls(rt: RelationType, rel: Relation) -> List[Impl]:
    return list(rt.implementations)


# ------------------------------------------------------------------ L3
_PLANAR_DOF = 3  # x, y, theta
_JOINT_DOF_COST = {0: 1, 1: 1, 2: 2}  # revolute/prismatic/fixed 在平面内的约束数


def verify_l3(model: Model) -> VerifyResult:
    res = VerifyResult(level_reached=L3)

    def err(code, path, message, **kw):
        res.diagnostics.append(Diagnostic(L3, code, path, message, fatal=True, **kw))

    def warn(code, path, message, **kw):
        res.diagnostics.append(Diagnostic(L3, code, path, message, fatal=False, **kw))

    # 质量/惯量
    for eid, ent in model.entities.items():
        if ent.dof != "lumped_rigid":
            continue
        m = ent.properties.get("mass")
        if m is None:
            m = ent.properties.get("m")
        if m is not None and m.value <= 0:
            err("NONPOSITIVE_MASS", f"$.entities[{eid}].properties.mass",
                f"质量必须为正: {m.value:g}", expected="> 0", actual=f"{m.value:g}", entity=eid)
        for k in ("ixx", "iyy", "izz", "inertia"):
            iv = ent.properties.get(k)
            if iv is not None and iv.value <= 0:
                err("NONPOSITIVE_INERTIA", f"$.entities[{eid}].properties.{k}",
                    f"转动惯量必须为正: {iv.value:g}", expected="> 0",
                    actual=f"{iv.value:g}", entity=eid)

    # 关节限位与初值
    for rid, rel in model.relations.items():
        rt = RELATION_TYPES.get(rel.type)
        if rt is None:
            continue
        lo = rel.p("limit_lo")
        hi = rel.p("limit_hi")
        if lo is not None and hi is not None and lo.value >= hi.value:
            err("BAD_LIMITS", f"$.relations[{rid}].params",
                f"关节限位非法: limit_lo({lo.value:g}) >= limit_hi({hi.value:g})",
                expected="limit_lo < limit_hi", relation=rid)
        eff = rel.p("efficiency")
        if eff is not None and not (0 < eff.value <= 1):
            err("BAD_EFFICIENCY", f"$.relations[{rid}].params.efficiency",
                f"传动效率必须在 (0,1]: {eff.value:g}", expected="(0, 1]",
                actual=f"{eff.value:g}", relation=rid)
        ratio = rel.p("ratio")
        if ratio is not None and abs(ratio.value) < 1e-12:
            err("BAD_RATIO", f"$.relations[{rid}].params.ratio",
                f"传动比不能为 0: {ratio.value:g}", expected="!= 0",
                actual=f"{ratio.value:g}", relation=rid)

    # 传动初值一致性:角速度必须满足 speed_out = ratio * speed_in
    for rid, rel in model.relations.items():
        if rel.type != "transmission" or len(rel.between) != 2:
            continue
        a, b = (model.entity(e) for e in rel.between)
        if a is None or b is None:
            continue
        wa = _init_omega(a)
        wb = _init_omega(b)
        if wa is None or wb is None:
            continue
        ratio = rel.p("ratio")
        if ratio is None:
            continue
        expect = ratio.value * wa
        if abs(expect - wb) > 1e-6 * max(1.0, abs(expect)):
            err("INIT_RATIO_INCONSISTENT", f"$.relations[{rid}]",
                f"初始角速度不满足传动比: 期望 speed_out = ratio*speed_in = {expect:g} rad/s, "
                f"实际 {wb:g} rad/s",
                expected=f"{expect:g} rad/s", actual=f"{wb:g} rad/s", relation=rid)

    # 齿数一致性(若实体声明了 teeth)
    for rid, rel in model.relations.items():
        if rel.type != "transmission" or len(rel.between) != 2:
            continue
        a, b = (model.entity(e) for e in rel.between)
        if a is None or b is None:
            continue
        ta = a.properties.get("teeth")
        tb = b.properties.get("teeth")
        if ta is None or tb is None:
            continue
        ratio = rel.p("ratio")
        if ratio is None:
            continue
        # |ratio| ≡ z_in/z_out(啮合齿轮线速度相等);符号表示转向(外啮合为负)
        geom_ratio = ta.value / tb.value
        if abs(abs(ratio.value) - geom_ratio) > 1e-6 * max(1.0, abs(geom_ratio)):
            err("RATIO_TEETH_INCONSISTENT", f"$.relations[{rid}].params.ratio",
                f"传动比与齿数不符: |z_in/z_out| = {ta.value:g}/{tb.value:g} = {geom_ratio:g}, "
                f"但 |ratio| = {abs(ratio.value):g}",
                expected=f"{geom_ratio:g}", actual=f"{ratio.value:g}", relation=rid)

    # 平面自由度/可达性(过约束检测)
    mobility = _planar_mobility(model)
    if mobility is not None:
        m, detail = mobility
        if m < 0:
            err("OVER_CONSTRAINED", "$.relations",
                f"机构过约束: 平面自由度 = {m} < 0",
                expected=">= 0", actual=f"{m}", hint=detail)
        elif m == 0 and not any(r.type == "actuation" for r in model.relations.values()):
            warn("NO_ACTUATION", "$.relations",
                 "机构自由度为 0 且无执行器,仿真不会有运动", hint=detail)

    # 悬空刚体
    grounded = set()
    for rid, rel in model.relations.items():
        if rel.type == "support":
            grounded.update(rel.between)
    jointed = set()
    for rel in model.relations.values():
        jointed.update(rel.between)
    for eid, ent in model.entities.items():
        if ent.dof == "lumped_rigid" and eid not in grounded and eid not in jointed:
            warn("UNSUPPORTED_BODY", f"$.entities[{eid}]",
                 f"刚体 {eid} 既未接地也未与其他实体连接,在重力下会自由落体")

    return res


def _init_omega(ent: Entity) -> Optional[float]:
    st = ent.state or {}
    for k in ("omega", "w", "angular_velocity", "speed"):
        if k in st:
            v = st[k]
            if isinstance(v, (int, float)):
                return float(v)
            if isinstance(v, dict) and "value" in v:
                return float(v["value"])
    return None


def _planar_mobility(model: Model) -> Optional[Tuple[int, str]]:
    bodies = [e for e in model.entities.values() if e.dof == "lumped_rigid"]
    if not bodies:
        return None
    dof = _PLANAR_DOF * len(bodies)
    detail = []
    for rid, rel in model.relations.items():
        if rel.type != "rigid_joint":
            continue
        jt = rel.p("joint_type")
        jt_val = int(jt.value) if jt is not None else 0
        cost = _JOINT_DOF_COST.get(jt_val, 1)
        dof -= cost
        detail.append(f"{rid}:-{cost}")
    if any(r.type == "support" for r in model.relations.values()):
        dof -= _PLANAR_DOF
        detail.append("support:-3")
    return dof, f"实体 {len(bodies)} 个,约束: {', '.join(detail) or '无'}"


# ------------------------------------------------------------------ 汇总
def verify(model: Model, levels: str = "L1L2L3") -> VerifyResult:
    """按层验证。某一层出现致命错误则停止(像编译器一样逐级下探)。"""
    merged = VerifyResult()
    for lvl in ("L1", "L2", "L3"):
        if lvl not in levels:
            continue
        r = {"L1": verify_l1, "L2": verify_l2, "L3": verify_l3}[lvl](model)
        merged.diagnostics.extend(r.diagnostics)
        merged.normalized.update(r.normalized)
        merged.level_reached = lvl
        if not r.ok:
            break
    return merged
