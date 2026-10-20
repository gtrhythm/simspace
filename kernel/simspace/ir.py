"""模型文档 IR:SimSpace 的稳定契约。

刻意做成"纯 JSON 可表达"的形状 —— 因为:
  1. 跨语言/跨进程(模块协议)必须无损;
  2. Agent 需要能直接读写;
  3. 便于与 USD/URDF/Modelica 等外部格式做双向映射。
内部用 dataclass 承载,序列化后即 JSON。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .units import Quantity, parse_quantity

SCHEMA = "simspace/model@1"

DOF_PROFILES = {
    "pointwise": "每个点/原子一组状态(质点、颗粒、绳、布)",
    "continuum": "网格上的连续场(有限元、流体、热)",
    "lumped_rigid": "刚体 6-DOF",
    "lumped_scalar": "单自由度(温度、电压、等效惯量)",
    "graph": "一维网络节点(电路、管路、链)",
    "neuron": "神经元膜电位/脉冲",
}

GEOMETRY_KINDS = {
    "box", "sphere", "cylinder", "circle", "capsule", "cone", "plane",
    "grid", "pointcloud", "mesh", "implicit", "none",
}


class IRError(Exception):
    """IR 解析错误,带 JSON 路径。"""

    def __init__(self, path: str, message: str, hint: str = ""):
        self.path = path
        self.message = message
        self.hint = hint
        super().__init__(f"{path}: {message}" + (f" | {hint}" if hint else ""))


@dataclass
class Material:
    id: str
    props: Dict[str, Quantity] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)

    def get(self, name: str, default=None):
        return self.props.get(name, default)


@dataclass
class Entity:
    id: str
    kind: str = "body"
    dof: str = "lumped_rigid"
    geometry: Dict[str, Any] = field(default_factory=dict)
    material: Optional[str] = None
    state: Dict[str, Any] = field(default_factory=dict)
    properties: Dict[str, Quantity] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def mass(self) -> float:
        if "mass" in self.properties:
            return self.properties["mass"].value
        return float(self.raw.get("mass", 1.0))


@dataclass
class Relation:
    id: str
    type: str
    between: List[str] = field(default_factory=list)
    params: Dict[str, Quantity] = field(default_factory=dict)
    impl_pref: List[str] = field(default_factory=list)
    attrs: Dict[str, Any] = field(default_factory=dict)
    raw: Dict[str, Any] = field(default_factory=dict)

    def p(self, name: str, default=None):
        return self.params.get(name, default)

    def a(self, name: str, default=None):
        """结构属性(非数值):如驱动哪个关节。"""
        return self.attrs.get(name, default)


@dataclass
class Predicate:
    id: str
    expr: str
    depends_on: List[str] = field(default_factory=list)
    desc: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Query:
    id: str
    predicates: List[Predicate] = field(default_factory=list)
    horizon: float = 10.0
    min_fidelity: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Model:
    meta: Dict[str, Any] = field(default_factory=dict)
    space: Dict[str, Any] = field(default_factory=dict)
    materials: Dict[str, Material] = field(default_factory=dict)
    entities: Dict[str, Entity] = field(default_factory=dict)
    relations: Dict[str, Relation] = field(default_factory=dict)
    query: Optional[Query] = None
    raw: Dict[str, Any] = field(default_factory=dict)

    def entity(self, eid: str) -> Optional[Entity]:
        return self.entities.get(eid)

    def relation(self, rid: str) -> Optional[Relation]:
        return self.relations.get(rid)

    def gravity(self) -> List[float]:
        g = self.space.get("gravity", [0.0, 0.0, -9.80665])
        if isinstance(g, dict):
            g = g.get("value", [0.0, 0.0, -9.80665])
        return [float(v) for v in g]


def _num(d: Dict[str, Any], key: str, path: str, default=None, required: bool = False):
    if key in d:
        return d[key]
    if required:
        raise IRError(f"{path}.{key}", "缺少必填字段")
    return default


def load_model(doc: Dict[str, Any]) -> Model:
    """从 JSON 字典构造 Model。严格模式下抛 IRError；错误带路径。"""
    if not isinstance(doc, dict):
        raise IRError("$", "模型文档必须是 JSON 对象", f"实际类型 {type(doc).__name__}")
    schema = doc.get("schema")
    if schema is None:
        raise IRError("$.schema", "缺少 schema 字段", f'应为 "{SCHEMA}"')
    if not str(schema).startswith("simspace/model@"):
        raise IRError("$.schema", f"不支持的 schema 版本: {schema}", f'应为 "{SCHEMA}"')

    model = Model(meta=doc.get("meta", {}), space=doc.get("space", {}), raw=doc)

    mats = doc.get("materials", {}) or {}
    if not isinstance(mats, dict):
        raise IRError("$.materials", "materials 必须是对象")
    for mid, mdef in mats.items():
        if not isinstance(mdef, dict):
            raise IRError(f"$.materials.{mid}", "材料定义必须是对象")
        props: Dict[str, Quantity] = {}
        for k, v in (mdef.get("props") or {}).items():
            try:
                props[k] = parse_quantity(v)
            except ValueError as e:
                raise IRError(f"$.materials.{mid}.props.{k}", str(e))
        model.materials[mid] = Material(id=mid, props=props, raw=mdef)

    ents = doc.get("entities", []) or []
    if not isinstance(ents, list):
        raise IRError("$.entities", "entities 必须是数组")
    for i, edef in enumerate(ents):
        path = f"$.entities[{i}]"
        if not isinstance(edef, dict):
            raise IRError(path, "实体定义必须是对象")
        eid = _num(edef, "id", path, required=True)
        if not isinstance(eid, str):
            raise IRError(f"{path}.id", "实体 id 必须是字符串")
        if eid in model.entities:
            raise IRError(f"{path}.id", f"实体 id 重复: {eid}")
        dof = edef.get("dof", "lumped_rigid")
        if dof not in DOF_PROFILES:
            raise IRError(f"{path}.dof", f"未知自由度剖面: {dof}",
                          f"可选: {', '.join(DOF_PROFILES)}")
        geom = edef.get("geometry") or {"type": "none"}
        if not isinstance(geom, dict):
            raise IRError(f"{path}.geometry", "geometry 必须是对象")
        gtype = geom.get("type", "none")
        if gtype not in GEOMETRY_KINDS:
            raise IRError(f"{path}.geometry.type", f"未知几何类型: {gtype}",
                          f"可选: {', '.join(sorted(GEOMETRY_KINDS))}")
        props: Dict[str, Quantity] = {}
        for k, v in (edef.get("properties") or {}).items():
            try:
                props[k] = parse_quantity(v)
            except ValueError as e:
                raise IRError(f"{path}.properties.{k}", str(e))
        model.entities[eid] = Entity(
            id=eid, kind=edef.get("kind", "body"), dof=dof, geometry=geom,
            material=edef.get("material"), state=edef.get("state") or {},
            properties=props, raw=edef,
        )

    rels = doc.get("relations", []) or []
    if not isinstance(rels, list):
        raise IRError("$.relations", "relations 必须是数组")
    for i, rdef in enumerate(rels):
        path = f"$.relations[{i}]"
        if not isinstance(rdef, dict):
            raise IRError(path, "关系定义必须是对象")
        rid = _num(rdef, "id", path, required=True)
        if not isinstance(rid, str):
            raise IRError(f"{path}.id", "关系 id 必须是字符串")
        if rid in model.relations:
            raise IRError(f"{path}.id", f"关系 id 重复: {rid}")
        rtype = _num(rdef, "type", path, required=True)
        between = rdef.get("between", []) or []
        if not isinstance(between, list):
            raise IRError(f"{path}.between", "between 必须是数组")
        params: Dict[str, Quantity] = {}
        for k, v in (rdef.get("params") or {}).items():
            try:
                params[k] = parse_quantity(v)
            except ValueError as e:
                raise IRError(f"{path}.params.{k}", str(e))
        attrs = rdef.get("attrs") or {}
        if not isinstance(attrs, dict):
            raise IRError(f"{path}.attrs", "attrs 必须是对象")
        model.relations[rid] = Relation(
            id=rid, type=rtype, between=list(between), params=params,
            impl_pref=list(rdef.get("impl_pref") or []), attrs=attrs, raw=rdef,
        )

    qdef = doc.get("query")
    if qdef is not None:
        if not isinstance(qdef, dict):
            raise IRError("$.query", "query 必须是对象")
        preds = []
        for i, pdef in enumerate(qdef.get("predicates", []) or []):
            path = f"$.query.predicates[{i}]"
            if not isinstance(pdef, dict):
                raise IRError(path, "谓词定义必须是对象")
            preds.append(Predicate(
                id=pdef.get("id", f"p{i}"), expr=pdef.get("expr", ""),
                depends_on=list(pdef.get("depends_on") or []),
                desc=pdef.get("desc", ""), raw=pdef,
            ))
        model.query = Query(
            id=qdef.get("id", "q"), predicates=preds,
            horizon=float(qdef.get("horizon", 10.0)),
            min_fidelity=int(qdef.get("min_fidelity", 0)), raw=qdef,
        )

    return model


def load_model_file(path: str) -> Model:
    with open(path, "r", encoding="utf-8") as f:
        return load_model(json.load(f))


def dump_model(model: Model) -> Dict[str, Any]:
    """Model -> JSON 字典(可回读)。"""
    return json.loads(json.dumps(model.raw, ensure_ascii=False))
