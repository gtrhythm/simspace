"""六类东西的数据结构(成员 / 成员变量 / 属性 / 函数 / 判据 / 环境假设)与运行设置。

设计依据:``docs/design/implementation-spec.md`` §3(核心数据结构)·
``docs/design/system-anatomy.md`` §3(定义层:五段)· ADR-0035(六类)· ADR-0037(逐对象判定)。

**不变量**(实现期必须守住,见 spec §5):
* 成员**不携带行为** —— 行为一律是函数;
* 属性**只读** —— 运行期要变的量必须是成员变量;
* 成员变量**写者唯一**;
* 读写集**装载期**可判定(ADR-0038 的前提)。

本模块只描述**形状**;装载期的检查在 :mod:`kernel.loader`,运行期的行为在
:mod:`kernel.runtime`。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .units import Dimension

# ---- 归属模式 ---------------------------------------------------------------

MODE_MEMBER = "member"
MODE_PAIR = "pair"
MODES = (MODE_MEMBER, MODE_PAIR)

#: 归属键:(kind, key)。kind ∈ {"member","pair"};pair 的 key 是排序后的二元组。
OwnerKey = Tuple[str, Any]


def member_owner(member_id: str) -> OwnerKey:
    return ("member", member_id)


def pair_owner(a: str, b: str) -> OwnerKey:
    return ("pair", tuple(sorted((a, b))))


def owner_text(owner: OwnerKey) -> str:
    kind, key = owner
    return key if kind == "member" else f"{key[0]}+{key[1]}"


def owner_mode(owner: OwnerKey) -> str:
    return owner[0]


#: 量标识:(名字, 归属模式)
QuantityKey = Tuple[str, str]


def quantity_text(qkey: QuantityKey) -> str:
    name, mode = qkey
    return f"{name}@{mode}"


# ---- 成员段 -----------------------------------------------------------------


@dataclass(frozen=True)
class Pose:
    """位姿:位置(3 分量)+ 姿态(四元数,可选)。"""

    position: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    orientation: Optional[Tuple[float, float, float, float]] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"position": list(self.position)}
        if self.orientation is not None:
            out["orientation"] = list(self.orientation)
        return out


@dataclass(frozen=True)
class Bounds:
    """成员**自报**的包围信息(候选筛选用)。系统不校验其真实性。"""

    center: Tuple[float, float, float]
    radius: float

    def to_dict(self) -> Dict[str, Any]:
        return {"center": list(self.center), "radius": self.radius}


@dataclass
class Member:
    """空间中的占据者。**不携带行为。**"""

    id: str
    pose: Pose
    env_accept: Tuple[str, ...]
    vars: Dict[str, "VarDecl"] = field(default_factory=dict)
    attrs: Dict[str, "AttrDecl"] = field(default_factory=dict)
    bounds: Optional[Bounds] = None
    groups: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "pose": self.pose.to_dict(),
            "env_accept": list(self.env_accept),
            "vars": {k: v.to_dict() for k, v in sorted(self.vars.items())},
            "attrs": {k: v.to_dict() for k, v in sorted(self.attrs.items())},
            "bounds": self.bounds.to_dict() if self.bounds else None,
            "groups": list(self.groups),
        }


@dataclass
class VarInstance:
    """成员变量的**一个实例**(归属键 = 一个成员 或 一对成员)。"""

    owner: OwnerKey
    initial_value: Any = None
    target_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "owner": owner_text(self.owner),
            "mode": owner_mode(self.owner),
            "value": self.initial_value,
            "target_id": self.target_id,
        }


@dataclass
class VarDecl:
    """成员变量的**声明**(值在运行期的状态库里)。

    一个 (量名, 归属模式) 只有**一份声明**(量纲/写者/是否记录),
    但可以有**多个实例**(每个成员 / 每个成员对各一份初值)。
    """

    name: str
    mode: str
    dim: Optional[Dimension]
    dim_text: Optional[str]
    writer: Optional[str] = None      # 唯一写者(函数 id);装载期校验唯一
    keep: Optional[bool] = None        # 是否记进状态记录;None = 交给记录策略
    instances: Tuple[VarInstance, ...] = ()

    @property
    def owners(self) -> Tuple[OwnerKey, ...]:
        return tuple(inst.owner for inst in self.instances)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "mode": self.mode,
            "dim": self.dim_text,
            "writer": self.writer,
            "keep": self.keep,
            "instances": [inst.to_dict() for inst in self.instances],
        }


@dataclass
class AttrInstance:
    """属性的**一个实例**(只读值)。"""

    owner: OwnerKey
    value: Any
    target_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "owner": owner_text(self.owner),
            "mode": owner_mode(self.owner),
            "value": self.value,
            "target_id": self.target_id,
        }


@dataclass
class AttrDecl:
    """属性:只读的描述量。**扩展也不许写。**"""

    name: str
    mode: str
    dim: Optional[Dimension]
    dim_text: Optional[str]
    source: Dict[str, Any]
    instances: Tuple[AttrInstance, ...] = ()

    @property
    def owners(self) -> Tuple[OwnerKey, ...]:
        return tuple(inst.owner for inst in self.instances)

    def value_of(self, owner: OwnerKey) -> Any:
        for inst in self.instances:
            if inst.owner == owner:
                return inst.value
        raise KeyError(f"属性 {self.name}@{self.mode} 没有归属键 {owner_text(owner)} 的实例")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "mode": self.mode,
            "dim": self.dim_text,
            "source": dict(self.source),
            "instances": [inst.to_dict() for inst in self.instances],
        }


# ---- 函数段 -----------------------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """作用域:谓词 + 作用对象类别。"""

    kind: str                 # "member" | "pair"
    predicate: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "predicate": self.predicate}


@dataclass(frozen=True)
class ImplRef:
    """实现引用:扩展身份 + 版本 + 部署形态。"""

    id: str
    version: str
    deployment: str = "inproc"   # inproc | ipc | remote

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "version": self.version, "deployment": self.deployment}

    def key(self) -> Tuple[str, str]:
        return (self.id, self.version)


@dataclass(frozen=True)
class StepRequest:
    """步长需求:(区间, 步长**上限**, 原因)。"""

    start: float
    end: float
    max_step: float
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return {"from": self.start, "to": self.end, "max_step": self.max_step, "reason": self.reason}

    def covers(self, t: float) -> bool:
        return self.start <= t < self.end


@dataclass
class FunctionDecl:
    """函数:按步被调用的过程。声明与实现**分离**。"""

    id: str
    impl: ImplRef
    scope: Scope
    reads: Tuple[QuantityKey, ...]
    writes: Tuple[QuantityKey, ...]
    time_scope: Tuple[Tuple[float, float], ...]   # 空 = 始终
    res: Optional[str] = None                     # 排他资源标签(A22)
    step_req: Optional[StepRequest] = None
    failure_policy: str = "abort"                 # abort | continue

    def always_active(self) -> bool:
        return not self.time_scope

    def active_at(self, t: float) -> bool:
        if not self.time_scope:
            return True
        return any(start <= t < end for start, end in self.time_scope)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "impl": self.impl.to_dict(),
            "scope": self.scope.to_dict(),
            "reads": [quantity_text(q) for q in self.reads],
            "writes": [quantity_text(q) for q in self.writes],
            "time_scope": "always" if not self.time_scope else [list(iv) for iv in self.time_scope],
            "res": self.res,
            "step_req": self.step_req.to_dict() if self.step_req else None,
            "failure_policy": self.failure_policy,
        }


# ---- 判据段 -----------------------------------------------------------------


@dataclass(frozen=True)
class Window:
    """取值口径(窗口)。判据必须自己写清楚。"""

    kind: str                       # final | full | interval
    start: Optional[float] = None
    end: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"kind": self.kind}
        if self.start is not None:
            out["from"] = self.start
        if self.end is not None:
            out["to"] = self.end
        return out


@dataclass
class CriterionDecl:
    """判据:不改状态的求值过程。**逐作用对象求值。**"""

    id: str
    impl: ImplRef
    reads: Tuple[QuantityKey, ...]
    window: Window
    agg: str                                   # max | min | last | mean | percentile
    params: Dict[str, Any] = field(default_factory=dict)
    threshold: Optional[Dict[str, Any]] = None   # {"value":…, "dim":…}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "impl": self.impl.to_dict(),
            "reads": [quantity_text(q) for q in self.reads],
            "window": self.window.to_dict(),
            "agg": self.agg,
            "params": dict(self.params),
        }


# ---- 环境假设 ---------------------------------------------------------------


@dataclass
class EnvAssumption:
    """空间级约束;**逐成员**接受。惯性系是唯一预置项。"""

    id: str
    description: str = ""
    members_accept: Tuple[str, ...] = ()    # 装载期由成员的 env_accept 推导

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "members_accept": list(self.members_accept),
        }


# ---- 设置段 -----------------------------------------------------------------


@dataclass
class RecordPolicy:
    """记录策略(A14)。**不许有默认值** —— 缺了就报错。"""

    mode: str                 # full | delta | sampled | key_events
    block_size: int
    sample_every: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"mode": self.mode, "block_size": self.block_size}
        if self.sample_every is not None:
            out["sample_every"] = self.sample_every
        return out


@dataclass
class ReadLedger:
    """读账阈值(U-5)。**不许有默认值** —— 缺了就报错。"""

    max_entries: int

    def to_dict(self) -> Dict[str, Any]:
        return {"max_entries": self.max_entries}


@dataclass
class Budget:
    """运行预算。至少给出一条上限;内存由 OS 硬限。"""

    max_steps: Optional[int] = None
    max_wall_seconds: Optional[float] = None
    max_extension_calls: Optional[int] = None
    max_substeps: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        out = {}
        for key in ("max_steps", "max_wall_seconds", "max_extension_calls", "max_substeps"):
            value = getattr(self, key)
            if value is not None:
                out[key] = value
        return out


@dataclass
class Settings:
    """运行配置。"""

    frame: Dict[str, Any]
    env_assumptions: List[EnvAssumption]
    step_requests: List[StepRequest]
    budget: Budget
    record_policy: RecordPolicy
    read_ledger: ReadLedger
    seed: Optional[int]
    parallel: Dict[str, Any]
    contact: Optional[Dict[str, Any]]
    params: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "frame": dict(self.frame),
            "env_assumptions": [e.to_dict() for e in self.env_assumptions],
            "step_requests": [r.to_dict() for r in self.step_requests],
            "budget": self.budget.to_dict(),
            "record_policy": self.record_policy.to_dict(),
            "read_ledger": self.read_ledger.to_dict(),
            "seed": self.seed,
            "parallel": dict(self.parallel),
            "contact": dict(self.contact) if self.contact else None,
            "params": dict(self.params),
        }


# ---- 空间 -------------------------------------------------------------------


@dataclass
class Space:
    """空间:定义 + 命名表 + 依赖图。**装载后不可变。**"""

    id: str
    settings: Settings
    members: Dict[str, Member]
    #: (量名, 归属模式) -> 成员变量声明
    variables: Dict[QuantityKey, VarDecl]
    #: (量名, 归属模式) -> 属性声明
    attributes: Dict[QuantityKey, AttrDecl]
    #: 成员对 -> 外部给定标识(A20)
    pairs: Dict[OwnerKey, str]
    functions: Dict[str, FunctionDecl]
    criteria: Dict[str, CriterionDecl]
    env_assumptions: Dict[str, EnvAssumption]
    #: 依赖图(装载期建好,运行期只实例化)
    graph: Any = None
    #: 命名表
    names: Dict[str, str] = field(default_factory=dict)
    #: 扩展注册表(发现与装载归调用方;系统不维护全局注册表)
    registry: Any = None

    # -- 查询 ---------------------------------------------------------------

    def quantity(self, name: str, mode: str) -> Optional[QuantityKey]:
        key = (name, mode)
        if key in self.variables or key in self.attributes:
            return key
        return None

    def dimension_of(self, qkey: QuantityKey) -> Optional[Dimension]:
        decl = self.variables.get(qkey) or self.attributes.get(qkey)
        return decl.dim if decl else None

    def quantity_owners(self, qkey: QuantityKey) -> Tuple[OwnerKey, ...]:
        """一个量的**实例集合**(每个成员 / 每个成员对各一份)。"""
        decl = self.variables.get(qkey) or self.attributes.get(qkey)
        return decl.owners if decl else ()

    def target_by_id(self, target_id: str) -> Optional[OwnerKey]:
        """外部给定的作用对象标识 -> 归属键(A20)。"""
        for owner, tid in self.pairs.items():
            if tid == target_id:
                return owner
        for mid in self.members:
            if mid == target_id:
                return member_owner(mid)
        return None

    def target_id_of(self, owner: OwnerKey) -> str:
        if owner[0] == "member":
            return owner[1]
        return self.pairs.get(owner, owner_text(owner))
