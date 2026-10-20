"""关系类型注册表 —— 取代"模块目录"的小词汇表。

设计要点:
  * 关系类型只描述**语义契约**(端口/守恒/参数域),不含具体物理算法。
  * 每个关系类型有一组**实现候选**,按保真度 tier 排序;调度器从中选。
  * 类型集合故意小且正交。新增场景 = 新增 Entity 属性组合或实现,
    而**不是**新增关系类型(见 docs/DESIGN.md 第 0 节的不变量)。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from .units import (
    DIMENSIONLESS, Dim, L, M, T, dim_div, dim_mul, dim_pow,
)


def _dim(si_expr: str) -> Dim:
    from .units import parse_unit
    d, _ = parse_unit(si_expr)
    return d


@dataclass(frozen=True)
class PortSpec:
    name: str
    kind: str                 # force | torque | motion | velocity | signal | state | power
    dim: Dim
    direction: str = "inout"  # in | out | inout
    required: bool = False
    desc: str = ""


@dataclass(frozen=True)
class ParamSpec:
    name: str
    dim: Dim = DIMENSIONLESS
    required: bool = False
    default: Optional[float] = None
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    desc: str = ""


@dataclass(frozen=True)
class Impl:
    """一个实现候选。"""
    id: str
    tier: int                                   # 保真度层级,越大越贵越准
    dof_support: Tuple[str, ...]               # 支持的实体自由度剖面
    provides: Tuple[str, ...] = ()             # 能产出的可观测量
    capabilities: Tuple[str, ...] = ()         # 能力标记
    cost: float = 1.0                           # 相对成本(用于目标导向选择)
    solver: str = "builtin"                    # builtin | chrono | mujoco | fsi | ...
    dynamic: bool = False                       # 是否需要动力学积分(否则走解析/运动学)
    desc: str = ""


@dataclass(frozen=True)
class RelationType:
    name: str
    ports: Tuple[PortSpec, ...] = ()
    params: Tuple[ParamSpec, ...] = ()
    conservation: Tuple[str, ...] = ()
    implementations: Tuple[Impl, ...] = ()
    entity_kinds: Tuple[str, ...] = ("body", "deformable")
    arity: Tuple[int, ...] = (2,)
    desc: str = ""

    def param(self, name: str) -> Optional[ParamSpec]:
        for p in self.params:
            if p.name == name:
                return p
        return None

    def impl(self, impl_id: str) -> Optional[Impl]:
        for i in self.implementations:
            if i.id == impl_id:
                return i
        return None


# ---------------------------------------------------------------- 量纲常量
DIM_FORCE = dim_mul(M, dim_div(L, dim_pow(T, 2)))
DIM_TORQUE = dim_mul(M, dim_mul(dim_pow(L, 2), dim_pow(T, -2)))
DIM_ANGLE = DIMENSIONLESS
DIM_VEL = dim_div(L, T)
DIM_ANGVEL = dim_pow(T, -1)
DIM_ENERGY = dim_mul(M, dim_mul(dim_pow(L, 2), dim_pow(T, -2)))
DIM_STIFFNESS = dim_div(M, dim_pow(T, 2))
DIM_DAMPING = dim_div(M, T)
DIM_POWER = dim_div(dim_mul(M, dim_pow(L, 2)), T)
DIM_TEMP = _dim("K")
DIM_ELECTRIC = _dim("V")
DIM_RESISTANCE = _dim("Ohm")
DIM_CURRENT = _dim("A")


# ---------------------------------------------------------------- 类型表
RELATION_TYPES: Dict[str, RelationType] = {}


def _reg(rt: RelationType):
    RELATION_TYPES[rt.name] = rt
    return rt


_reg(RelationType(
    name="rigid_joint",
    desc="刚体间/刚体与世界的运动学约束(转动副/移动副/固定副)",
    ports=(
        PortSpec("reaction_force", "force", DIM_FORCE, "out"),
        PortSpec("reaction_torque", "torque", DIM_TORQUE, "out"),
        PortSpec("relative_angle", "motion", DIM_ANGLE),
        PortSpec("relative_velocity", "velocity", DIM_ANGVEL),
    ),
    params=(
        ParamSpec("joint_type", default=0.0, desc="0=转动副 1=移动副 2=固定副"),
        ParamSpec("limit_lo", DIM_ANGLE),
        ParamSpec("limit_hi", DIM_ANGLE),
        ParamSpec("stiffness", DIM_STIFFNESS, minimum=0.0),
        ParamSpec("damping", DIM_DAMPING, minimum=0.0),
        ParamSpec("offset", DIM_ANGLE),
    ),
    conservation=("等效单自由度:仅传递运动学约束,不凭空产生能量",),
    implementations=(
        Impl("analytic_constraint", 0, ("lumped_rigid",),
             provides=("reach_error", "joint_margin", "reach_radius"),
             capabilities=("static", "kinematic", "fast"), cost=0.01, dynamic=False,
             desc="运动学档:纯逆运动学求解可达性与限位(无动力学)"),
        Impl("penalty_joint", 2, ("lumped_rigid",),
             provides=("joint_margin", "reach_error", "torque", "reaction_torque"),
             capabilities=("dynamic", "torque"), cost=1.0, dynamic=True,
             desc="罚函数关节:进入动力学积分,产出关节力矩"),
    ),
    entity_kinds=("body", "link"),
))

_reg(RelationType(
    name="contact",
    desc="接触/摩擦/分离",
    ports=(
        PortSpec("normal_force", "force", DIM_FORCE, "out"),
        PortSpec("tangential_force", "force", DIM_FORCE, "out"),
        PortSpec("friction_capacity", "force", DIM_FORCE, "out"),
        PortSpec("penetration", "motion", DIM_ANGLE, "out"),
        PortSpec("slip", "motion", DIM_ANGLE, "out"),
    ),
    params=(
        ParamSpec("friction", DIMENSIONLESS, minimum=0.0, maximum=5.0, desc="库仑摩擦系数"),
        ParamSpec("restitution", DIMENSIONLESS, minimum=0.0, maximum=1.0),
        ParamSpec("normal_stiffness", DIM_STIFFNESS, minimum=0.0),
        ParamSpec("normal_damping", DIM_DAMPING, minimum=0.0),
    ),
    conservation=("非穿透;库仑锥 |Ft| <= mu*Fn",),
    implementations=(
        Impl("aabb_test", 0, ("lumped_rigid", "pointwise", "continuum"),
             provides=("no_interference",),
             capabilities=("static", "fast"), cost=0.001, dynamic=False,
             desc="包围盒/解析干涉测试:只能判定初始干涉"),
        Impl("analytic_friction", 1, ("lumped_rigid",),
             provides=("normal_force", "friction_capacity"),
             capabilities=("static", "friction"), cost=0.05, dynamic=False,
             desc="解析法向力 + 库仑摩擦容量(静态,不产出滑移裕度)"),
        Impl("penalty_contact", 2, ("lumped_rigid", "pointwise"),
             provides=("normal_force", "friction_capacity", "slip_margin", "slip", "penetration"),
             capabilities=("dynamic", "friction"), cost=3.0, dynamic=True,
             desc="罚函数接触:可判定滑移、穿透、动态稳定性"),
    ),
    entity_kinds=("body", "deformable", "fluid"),
))

_reg(RelationType(
    name="transmission",
    desc="传动(齿轮/皮带/链/丝杠):传递运动与转矩",
    ports=(
        PortSpec("torque_in", "torque", DIM_TORQUE, "in"),
        PortSpec("torque_out", "torque", DIM_TORQUE, "out"),
        PortSpec("speed_in", "velocity", DIM_ANGVEL, "in"),
        PortSpec("speed_out", "velocity", DIM_ANGVEL, "out"),
        PortSpec("ratio_error", "signal", DIMENSIONLESS, "out"),
        PortSpec("jam", "signal", DIMENSIONLESS, "out"),
    ),
    params=(
        ParamSpec("ratio", DIMENSIONLESS, required=True,
                  desc="i/o 传动比 w_out/w_in(有符号:外啮合为负)"),
        ParamSpec("efficiency", DIMENSIONLESS, minimum=0.0, maximum=1.0, default=0.95),
        ParamSpec("backlash", DIM_ANGLE, minimum=0.0),
        ParamSpec("max_torque", DIM_TORQUE, minimum=0.0),
        ParamSpec("jam_threshold", DIMENSIONLESS, minimum=0.0, default=0.0),
    ),
    conservation=("P_out <= eta * P_in;瞬时转矩平衡",),
    implementations=(
        Impl("analytic_ratio", 0, ("lumped_rigid",),
             provides=("ratio", "ratio_error_static", "ratio_declared"),
             capabilities=("static", "fast"), cost=0.001, dynamic=False,
             desc="解析传动比:闭式校验声明的比值/效率(不产生动态量)"),
        Impl("mesh_tooth", 2, ("lumped_rigid",),
             provides=("ratio", "ratio_error", "jam", "torque_out", "speed_out", "wear_rate"),
             capabilities=("dynamic", "contact"), cost=5.0, dynamic=True,
             desc="齿面接触:含干涉/卡死/磨损"),
    ),
    entity_kinds=("body", "link"),
))

_reg(RelationType(
    name="elastic",
    desc="弹性/阻尼连接(弹簧、柔性轴、软连接)",
    ports=(
        PortSpec("force", "force", DIM_FORCE, "out"),
        PortSpec("extension", "motion", DIM_ANGLE, "out"),
    ),
    params=(
        ParamSpec("stiffness", DIM_STIFFNESS, required=True, minimum=0.0),
        ParamSpec("damping", DIM_DAMPING, minimum=0.0),
        ParamSpec("rest_length", L, minimum=0.0),
    ),
    conservation=("弹性势能守恒",),
    implementations=(
        Impl("linear_spring", 1, ("lumped_rigid",),
             provides=("force", "extension"), capabilities=("dynamic",), cost=0.5, dynamic=True),
        Impl("nonlinear_spring", 2, ("lumped_rigid",),
             provides=("force", "extension"), capabilities=("dynamic", "nonlinear"), cost=1.5, dynamic=True),
    ),
    entity_kinds=("body", "link", "deformable"),
))

_reg(RelationType(
    name="actuation",
    desc="力/力矩源 + 控制律",
    ports=(
        PortSpec("applied_torque", "torque", DIM_TORQUE, "out"),
        PortSpec("applied_force", "force", DIM_FORCE, "out"),
        PortSpec("target", "signal", DIMENSIONLESS, "in"),
    ),
    params=(
        ParamSpec("max_torque", DIM_TORQUE, minimum=0.0),
        ParamSpec("max_speed", DIM_ANGVEL),
        ParamSpec("gain", DIMENSIONLESS, minimum=0.0),
        ParamSpec("control_law", default=0.0, desc="0=力矩 1=速度 2=位置"),
        ParamSpec("target", DIMENSIONLESS, desc="控制目标(角/角速度/力矩,随 control_law)"),
    ),
    conservation=("功率 = 力矩*角速度;执行器不产生能量(无源)时必须显式供给",),
    implementations=(
        Impl("ideal_source", 0, ("lumped_rigid",),
             provides=("torque_limit"), capabilities=("static", "fast"), cost=0.01, dynamic=False),
        Impl("motor_dynamic", 2, ("lumped_rigid",),
             provides=("applied_torque", "current", "power"),
             capabilities=("dynamic", "torque"), cost=1.0, dynamic=True),
    ),
    entity_kinds=("body", "link"),
    arity=(1, 2),
))

_reg(RelationType(
    name="sensor",
    desc="观测量输出",
    ports=(PortSpec("value", "signal", DIMENSIONLESS, "out"),),
    params=(
        ParamSpec("rate", dim_pow(T, -1), minimum=0.0, default=100.0),
        ParamSpec("noise", DIMENSIONLESS, minimum=0.0),
    ),
    conservation=(),
    implementations=(
        Impl("ideal", 0, ("lumped_rigid", "pointwise", "continuum"),
             provides=("value",), capabilities=("static", "fast"), cost=0.001, dynamic=False),
        Impl("noisy", 1, ("lumped_rigid", "pointwise"),
             provides=("value",), capabilities=("dynamic",), cost=0.1, dynamic=True),
    ),
    entity_kinds=("body", "deformable", "fluid", "thermal", "link"),
    arity=(1,),
))

_reg(RelationType(
    name="support",
    desc="与外部世界固接(地面/基座);joint_type=1 时为铰接(可转动)",
    ports=(PortSpec("reaction", "force", DIM_FORCE, "out"),),
    params=(
        ParamSpec("joint_type", default=0.0, desc="0=固定 1=铰接(允许绕锚点转动)"),
    ),
    conservation=("固定端不移动",),
    implementations=(
        Impl("fixed", 0, ("lumped_rigid",),
             provides=("reaction_force",), capabilities=("static", "fast"), cost=0.001, dynamic=False),
    ),
    entity_kinds=("body", "link"),
    arity=(1,),
))

_reg(RelationType(
    name="grasp",
    desc="抓取:夹持器与被抓对象之间的约束(超过摩擦容量则滑脱)",
    ports=(
        PortSpec("grasp_force", "force", DIM_FORCE, "out"),
        PortSpec("grasp_slip", "motion", DIM_ANGLE, "out"),
    ),
    params=(
        ParamSpec("threshold", DIM_FORCE, minimum=0.0,
                  desc="闭合判据(法向力阈值)"),
        ParamSpec("friction", DIMENSIONLESS, minimum=0.0, maximum=5.0),
        ParamSpec("hold_force", DIM_FORCE, minimum=0.0,
                  desc="保持所需法向力(超过则滑脱)"),
    ),
    conservation=("抓取不产生能量;滑脱时动量由接触/摩擦耗散",),
    implementations=(
        Impl("latch_grasp", 1, ("lumped_rigid", "pointwise"),
             provides=("grasp_hold", "grasp_slip", "grasp_force"),
             capabilities=("static", "friction"), cost=0.2, dynamic=True,
             desc="锁扣式抓取:夹住即保持,超过摩擦容量则整体滑脱"),
        Impl("compliant_grasp", 2, ("lumped_rigid", "pointwise"),
             provides=("grasp_hold", "grasp_slip", "grasp_force", "slip_margin"),
             capabilities=("dynamic", "friction"), cost=1.0, dynamic=True,
             desc="柔性抓取:按接触面积与摩擦容量判定是否滑脱"),
    ),
    entity_kinds=("body", "deformable"),
    arity=(2,),
))

_reg(RelationType(
    name="thermal_link",
    desc="导热连接",
    ports=(PortSpec("heat_flow", "power", DIM_POWER, "out"),),
    params=(
        ParamSpec("conductance", dim_div(DIM_POWER, DIM_TEMP), minimum=0.0),
    ),
    conservation=("热流守恒",),
    implementations=(
        Impl("lumped_thermal", 0, ("lumped_scalar",),
             provides=("heat_flow", "temperature"), capabilities=("static", "fast"), cost=0.01, dynamic=False),
    ),
    entity_kinds=("thermal", "body"),
))

_reg(RelationType(
    name="electrical_link",
    desc="电路元件",
    ports=(PortSpec("current", "signal", DIM_CURRENT, "out"),
           PortSpec("voltage", "signal", DIM_ELECTRIC, "out")),
    params=(
        ParamSpec("resistance", DIM_RESISTANCE, minimum=0.0),
        ParamSpec("inductance", dim_div(DIM_ELECTRIC, dim_mul(DIM_CURRENT, T)), minimum=0.0),
        ParamSpec("capacitance", dim_div(DIM_CURRENT, dim_mul(DIM_ELECTRIC, T)), minimum=0.0),
    ),
    conservation=("电流守恒(KCL)",),
    implementations=(
        Impl("lumped_circuit", 0, ("lumped_scalar", "graph"),
             provides=("current", "voltage"), capabilities=("static", "fast"), cost=0.01, dynamic=False),
    ),
    entity_kinds=("electrical", "body"),
))

_reg(RelationType(
    name="fluid_coupling",
    desc="流固耦合边界(阻力/升力/附加质量)",
    ports=(
        PortSpec("drag_force", "force", DIM_FORCE, "out"),
        PortSpec("lift_force", "force", DIM_FORCE, "out"),
    ),
    params=(
        ParamSpec("drag_coefficient", DIMENSIONLESS, minimum=0.0),
        ParamSpec("reference_area", dim_pow(L, 2), minimum=0.0),
        ParamSpec("added_mass", M, minimum=0.0),
    ),
    conservation=("流体对刚体的作用力矩平衡(不凭空造能量)",),
    implementations=(
        Impl("linear_drag", 1, ("lumped_rigid",),
             provides=("drag_force", "lift_force"), capabilities=("dynamic",), cost=0.5, dynamic=True),
        Impl("resolved_cfd", 3, ("lumped_rigid", "continuum"),
             provides=("drag_force", "lift_force", "pressure_field"),
             capabilities=("dynamic", "cfd"), cost=100.0, dynamic=True),
    ),
    entity_kinds=("body", "fluid"),
))


# ---------------------------------------------------------------- 实体类型
@dataclass(frozen=True)
class EntityKind:
    name: str
    dofs: Tuple[str, ...]
    required_properties: Tuple[str, ...] = ()
    desc: str = ""


ENTITY_KINDS: Dict[str, EntityKind] = {
    "body": EntityKind("body", ("lumped_rigid",), ("mass",), "刚体"),
    "link": EntityKind("link", ("lumped_rigid",), (), "连杆/传动件"),
    "deformable": EntityKind("deformable", ("pointwise", "continuum"), (), "柔性体(布/绳/弹性件)"),
    "fluid": EntityKind("fluid", ("continuum",), (), "流体域"),
    "thermal": EntityKind("thermal", ("lumped_scalar",), (), "热节点"),
    "electrical": EntityKind("electrical", ("lumped_scalar", "graph"), (), "电路节点"),
}


def all_relations() -> List[RelationType]:
    return list(RELATION_TYPES.values())


def all_entity_kinds() -> List[EntityKind]:
    return list(ENTITY_KINDS.values())
