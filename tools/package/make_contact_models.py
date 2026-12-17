#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**两个对象的物理建模例子**(2026-12-17):① 螺丝螺母 ② 人形海绵。

★ **为什么在这里**:这两个例子不属任何交付设备 ⇒ 放 `apps/benchmark/experiments/`
  ⇒ 不污染四台交付包,但**用同一套契约**(成员/对/谓词/读集写集/判据)⇒ 能被内核真跑。

★ **建模口径(全部有出处)**:
  - 螺丝螺母:M8×1.25、6g 配合(间隙 0.05mm)、8.8 级(拧紧力矩 12.5 N·m ⇒ 预紧力 11 kN)、
    S45C(E=206GPa, ν=0.3)、牙顶圆弧 r=0.1372P、啮合长度 20mm、钢-钢油润滑 μ=0.15
  - 人形海绵:邵氏 A 约 30 ⇒ 等效弹性模量 ~60 kPa;磨损/吸水在库内**没有模型**
    ⇒ 本例只做**弹性接触**,其余**显式登记为缺口**(见 README 与 docs/design/model-library/)
"""
import json
import os

# ★ 放在 `tools/` 下(ADR-0040:实现树里除 tools/ 外一处 Python 都不许有;tools/ 豁免的是
#   「测量与生成脚本」而非「第二个内核实现」⇒ 本脚本只**生成空间定义与请求**,不定义任何语义)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "apps", "benchmark", "experiments", "contact-models")
SRC = {"id": "contact-models.example", "version": "1.0"}


def src():
    return dict(SRC)


def pair_owner(a, b, pid):
    return {"pair": [a, b], "id": pid}


def attr(name, dim, value, owner):
    return {"name": name, "dim": dim, "value": value, "owner": owner, "source": src()}


def var(name, dim, value, owner=None):
    d = {"dim": dim, "value": value}
    if owner:
        d["owner"] = owner
    return d


def qlist(items):
    return [{"mode": m, "name": n} for n, m in items]


# ---------------------------------------------------------------- ① 螺丝螺母
BOLT, NUT = "bolt_m8", "nut_m8"
PID = "bolt_nut"
POWN = pair_owner(BOLT, NUT, PID)

# M8×1.25 · 6g 配合 · 8.8 级 · S45C
PITCH = 0.00125           # 螺距 m
THREAD_LEN = 0.020        # 啮合长度 m
R_TOOTH = 0.1372 * PITCH  # 牙顶圆弧半径 m(ISO 68-1 基本三角形 H=0.866P ⇒ 牙顶 r≈0.1372P)
E_STEEL = 206e9           # 弹性模量 Pa
NU_STEEL = 0.3
PRELOAD = 11000.0         # 预紧力 N(8.8 级 M8:拧紧力矩 12.5 N·m ÷ 力臂 0.0125 m ÷ 0.2)
MU = 0.15                 # 钢-钢螺纹(油润滑)摩擦系数
# ★ 螺纹**牙面**是共轭面 ⇒ 轴向牙面间隙≈0(50µm 是**径向**配合间隙,不是轴向)
NOMINAL_GAP = 0.0          # 牙面名义间隙(共轭面 ⇒ 0)
TOLERANCE = 10e-6         # 贴合容差(面贴合判定)
CONTACT_LIMIT = 20e-6     # 接触判定容差

BOLT_STIFF = 5.0e8        # 螺栓轴向刚度 N/m(M8 8.8 级:EA/L ≈ 5e8)
NUT_STIFF = 3.0e8         # 螺母(局部柔度更大)

PAIR_VARS = [("gap", "m", 0.0), ("preload_force", "N", 0.0), ("contact_state", None, 0),
             ("contact_area", "m^2", 0.0), ("normal_force", "N", 0.0),
             ("friction_coeff", None, 0.0), ("slip", "m", 0.0),
             ("contact_stiffness", "N/m", 0.0), ("thread_deflection", "m", 0.0)]
# ★ 若挂 L3 接触扩展(le.hertz_contact),它写的 4 个量必须**声明**出来,否则读侧对账报
#   UNDECLARED_READ(实测踩过)。本例的 settings.contact 挂的是 asm.contact ⇒ 用不到它们。
CONTACT_VARS = []

bolt_vars = {"seat_shift": var("seat_shift", "m", 0.0)}
for n, d, v in PAIR_VARS + CONTACT_VARS:
    bolt_vars[n] = var(n, d, v, POWN)

bolt = {
    "id": BOLT,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["fastener", "bolt"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.0204},
    "vars": bolt_vars,
    "attrs": {
        "stiffness": {"dim": "N/m", "value": BOLT_STIFF, "source": src()},
        "part_role": {"dim": None, "value": "bolt", "source": src()},
        "material": {"dim": None, "value": "steel_S45C", "source": src()},
        "thread_pitch": {"dim": "m", "value": PITCH, "source": src()},
        "thread_length": {"dim": "m", "value": THREAD_LEN, "source": src()},
        "modulus": {"dim": "Pa", "value": E_STEEL, "source": src()},
        "poisson": {"dim": None, "value": NU_STEEL, "source": src()},
        "nominal_diameter": {"dim": "m", "value": 0.008, "source": src()},
    },
}
nut = {
    "id": NUT,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["fastener", "nut"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.0077},
    "vars": {"seat_shift": var("seat_shift", "m", 0.0)},
    "attrs": {
        "stiffness": {"dim": "N/m", "value": NUT_STIFF, "source": src()},
        # ★ `part_role` 是**角色**不是类别:库里的装配链(`asm.preload`)把「被夹持件」的角色
        #   写成 `plate`(实测报「成员对里没有 part_role=plate 的成员」)⇒ 螺母在这里扮演
        #   **被夹持件**的角色 ⇒ 角色标签驱动配对,不是零件分类。
        "part_role": {"dim": None, "value": "plate", "source": src()},
        "material": {"dim": None, "value": "steel_S45C", "source": src()},
        "thread_pitch": {"dim": "m", "value": PITCH, "source": src()},
        "thread_length": {"dim": "m", "value": THREAD_LEN, "source": src()},
        "modulus": {"dim": "Pa", "value": E_STEEL, "source": src()},
        "poisson": {"dim": None, "value": NU_STEEL, "source": src()},
        "nominal_diameter": {"dim": "m", "value": 0.008, "source": src()},
    },
}

attributes = [
    attr("nominal_gap", "m", NOMINAL_GAP, POWN),
    attr("tolerance", "m", TOLERANCE, POWN),
    attr("contact_limit", "m", CONTACT_LIMIT, POWN),
    attr("target_friction", None, MU, POWN),
    attr("material", None, "steel_S45C", POWN),
    # ---- 螺纹线接触的 8 个输入(接触扩展与接触刚度原语共消费)----
    attr("contact_force", "N", PRELOAD, POWN),
    attr("contact_length", "m", THREAD_LEN, POWN),
    attr("curvature_a", "m", R_TOOTH, POWN),
    attr("curvature_b", "m", R_TOOTH, POWN),
    attr("modulus_a", "Pa", E_STEEL, POWN),
    attr("modulus_b", "Pa", E_STEEL, POWN),
    attr("poisson_a", None, NU_STEEL, POWN),
    attr("poisson_b", None, NU_STEEL, POWN),
]

functions = [
    {"id": "seat_shift", "impl": {"id": "asm.seat_shift", "version": "1.0"},
     "scope": {"kind": "member", "predicate": {"op": "always"}},
     "reads": qlist([("stiffness", "member")]),
     "writes": qlist([("seat_shift", "member")]),
     "time_scope": "always",
     "failure_policy": "abort"},
    {"id": "preload", "impl": {"id": "asm.preload", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("nominal_gap", "pair"), ("stiffness", "member"),
                     ("seat_shift", "member"), ("part_role", "member")]),
     "writes": qlist([("gap", "pair"), ("preload_force", "pair")]),
     "time_scope": "always",
     "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.01,
                  "reason": "预紧需要更细的子步"},
     "failure_policy": "abort"},
    {"id": "contact_eval", "impl": {"id": "asm.contact_eval", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("gap", "pair"), ("preload_force", "pair"), ("contact_limit", "pair")]),
     "writes": qlist([("contact_state", "pair"), ("contact_area", "pair"),
                      ("normal_force", "pair")]),
     "time_scope": "always",
     "failure_policy": "abort"},
    {"id": "friction", "impl": {"id": "asm.friction", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("contact_state", "pair"), ("target_friction", "pair"), ("slip", "pair")]),
     "writes": qlist([("friction_coeff", "pair"), ("slip", "pair")]),
     "time_scope": "always",
     "failure_policy": "abort"},
    {"id": "thread_deflection", "impl": {"id": "conf.formula", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("contact_force", "pair"), ("contact_stiffness", "pair")]),
     "writes": qlist([("thread_deflection", "pair")]),
     "params": {"formula": "F / k",
                "inputs": {"F": {"quantity": "contact_force", "mode": "pair", "dim": "N"},
                           "k": {"quantity": "contact_stiffness", "mode": "pair", "dim": "N/m"}},
                "output": {"quantity": "thread_deflection", "mode": "pair", "dim": "m"}},
     "time_scope": "always",
     "failure_policy": "abort"},
    {"id": "contact_stiffness", "impl": {"id": "contact.stiffness", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("contact_force", "pair"), ("contact_length", "pair"),
                     ("curvature_a", "pair"), ("curvature_b", "pair"),
                     ("modulus_a", "pair"), ("poisson_a", "pair"),
                     ("modulus_b", "pair"), ("poisson_b", "pair")]),
     "writes": qlist([("contact_stiffness", "pair")]),
     "time_scope": "always",
     "failure_policy": "abort"},
]

criteria = [
    {"id": "thread_seat_within_tolerance", "impl": {"id": "asm.gap_criterion", "version": "1.0"},
     "reads": qlist([("gap", "pair")]), "window": {"kind": "final"}, "agg": "max",
     "params": {"threshold": {"value": TOLERANCE, "dim": "m"}}},
    {"id": "friction_within_design", "impl": {"id": "le.abs_criterion", "version": "1.0"},
     "reads": qlist([("friction_coeff", "pair")]), "window": {"kind": "final"}, "agg": "max",
     "params": {"threshold": {"value": 0.20, "dim": None}}},
    {"id": "contact_stiffness_above_min", "impl": {"id": "conf.min_criterion", "version": "1.0"},
     "reads": qlist([("contact_stiffness", "pair")]), "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 1.0e9, "dim": "N/m"}}},
    # ★ 预紧力是**设计输入**(M8 8.8 级拧紧力矩 12.5 N·m ⇒ 11 kN),不是装配链回算出来的
    #   ⇒ 判据读 `contact_force`(设计输入);装配链的 `preload_force` 是「就位力」口径(面贴合),
    #   与螺纹预紧力**不是一回事** ⇒ 两者不能混用。
    {"id": "preload_force_in_range", "impl": {"id": "mech.range_criterion", "version": "1.0"},
     "reads": qlist([("contact_force", "pair")]), "window": {"kind": "final"}, "agg": "last",
     "params": {"min": {"value": 8000.0, "dim": "N"}, "max": {"value": 14000.0, "dim": "N"}}},
    {"id": "thread_elastic_deflection_ok", "impl": {"id": "le.abs_criterion", "version": "1.0"},
     "reads": qlist([("thread_deflection", "pair")]), "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 1.0e-5, "dim": "m"}}},
]

bolt_space = {
    "attributes": attributes,
    "criteria": criteria,
    "functions": functions,
    "members": [bolt, nut],
    "settings": {
        "budget": {"max_steps": 10, "max_substeps": 100},
        # ★ `settings.contact` 是**单挂载点**:装配链要用 `asm.contact`(读 gap/contact_limit)
        #   ⇒ L3 的 `le.hertz_contact` **挂不进来** ⇒ 「螺纹牙接触压力」这条判据在本例**拿不到输出**
        #   ⇒ 登记为框架限制(见 README),不是漏写。
        "contact": {
            "impl": {"id": "asm.contact", "version": "1.0"},
            "reads": qlist([("gap", "pair"), ("contact_limit", "pair")]),
        },
        "env_assumptions": [{"id": "inertial"}],
        "frame": {"name": "bolt_nut_demo", "units": {"length": "m"}},
        "parallel": {"units": 1},
        "read_ledger": {"max_entries": 32},
        "record_policy": {"mode": "full", "block_size": 16},
        "seed": 20261217,
        "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.01,
                           "reason": "预紧/接触需要细步长"}],
    },
}

# ---------------------------------------------------------------- ② 人形海绵
PAD, OBJ = "human_sponge", "press_object"
POWN2 = pair_owner(PAD, OBJ, "sponge_object")
E_PAD = 60e3          # 邵氏 A30 海绵的等效弹性模量 Pa(量级估计)
K_PAD = 4.0e4         # 指垫法向刚度 N/m
MU_PAD = 0.8          # 海绵-硬物静摩擦(胶乳海绵量级)

pad_vars = {}
# ★ `pad_gap` 必须是**变量**(属性只读 ⇒ 函数写它会被拒 ATTRIBUTE_WRITE)
for n, d, v in [("spring_force", "N", 0.0)]:
    pad_vars[n] = var(n, d, v, POWN2)

sponge = {
    "id": PAD,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["soft", "pad"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.12},
    "vars": pad_vars,
    "attrs": {
        "part_role": {"dim": None, "value": "sponge_pad", "source": src()},
        "material": {"dim": None, "value": "latex_foam_shore_A30", "source": src()},
        "pad_stiffness": {"dim": "N/m", "value": K_PAD, "source": src()},
        "pad_friction_coef": {"dim": None, "value": MU_PAD, "source": src()},
        "equivalent_modulus": {"dim": "Pa", "value": E_PAD, "source": src()},
        "nominal_thickness": {"dim": "m", "value": 0.02, "source": src()},
    },
}
obj = {
    "id": OBJ,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["rigid"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.025},
    "vars": {},
    "attrs": {
        "part_role": {"dim": None, "value": "press_object", "source": src()},
        "object_stiffness": {"dim": "N/m", "value": 1.0e7, "source": src()},
        "mass": {"dim": "kg", "value": 2.0, "source": src()},
        "nominal_diameter": {"dim": "m", "value": 0.05, "source": src()},
    },
}

sponge_space = {
    "attributes": [
        # ★ 海绵的**弹性**用 `mech.spring` 表达(线性可恢复):等效刚度 k + 当前厚度 + 自由厚度
        attr("spring_len", "m", 0.018, POWN2),      # 被压到 18 mm
        attr("free_len", "m", 0.020, POWN2),        # 自由厚度 20 mm
        attr("spring_k", "N/m", 4.0e4, POWN2),      # 等效刚度 40 kN/m(邵氏 A30 量级)
        attr("pad_stiffness", "N/m", K_PAD, POWN2),
        attr("object_stiffness", "N/m", 1.0e7, POWN2),
        attr("pad_friction_coef", None, MU_PAD, POWN2),
    ],
    "criteria": [
        {"id": "sponge_force_below_limit", "impl": {"id": "le.abs_criterion", "version": "1.0"},
         "reads": qlist([("spring_force", "pair")]), "window": {"kind": "final"}, "agg": "last",
         "params": {"threshold": {"value": 100.0, "dim": "N"}}},
    ],
    "functions": [
        # ★ 「加载曲线」(压深随时间增长)本应写成声明式公式,但**框架的声明式公式没有时间源**
        #   (实测报「公式要读的量 elapsed_time@pair 没在读集里」)⇒ 本例改用**静态压深**:
        #   压入 2 mm 时的接触力 ⇒ 即海绵的**力-位移曲线在 2 mm 处**。
        #   「随时间加载/卸载曲线」登记为缺口(见 README)。
        # ★ 海绵弹性:`mech.spring` 读三个 pair 级属性 ⇒ 写 `spring_force`(线性可恢复)
        {"id": "sponge_elastic", "impl": {"id": "mech.spring", "version": "1.0"},
         "scope": {"kind": "pair", "predicate": {"op": "always"}},
         "reads": qlist([("spring_len", "pair"), ("free_len", "pair"), ("spring_k", "pair")]),
         "writes": qlist([("spring_force", "pair")]),
         "time_scope": "always",
         "failure_policy": "abort"},
    ],
    "members": [sponge, obj],
    "settings": {
        "budget": {"max_steps": 100, "max_substeps": 10000},
        "env_assumptions": [{"id": "inertial"}],
        "frame": {"name": "human_sponge_demo", "units": {"length": "m"}},
        "parallel": {"units": 1},
        "read_ledger": {"max_entries": 32},
        "record_policy": {"mode": "full", "block_size": 16},
        "seed": 20261217,
        "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.01,
                           "reason": "粘滑接触需要细步长"}],
    },
}



# ---------------------------------------------------------------- ③ 磨损副(mat.removal 的实例)
# 场景:钢滑块在铝缸体里往复滑动 ⇒ Archard 磨损 + 粘附转移(材料从缸体转移到滑块)
SL_A, SL_B = "slider_a", "slider_b"
SPOWN = pair_owner(SL_A, SL_B, "slider_pair")
# 工况:200 N 法向力 · 0.5 m/s 滑移 · 60 s 往复 ⇒ 软材料磨损率取 k=1e-4(磨粒介入工况)
WEAR_K = 1.0e-4
HARDNESS = 3.0e8      # 退火铝 6061-T6 硬度量级 Pa
ADHESION = 0.3       # 30% 被粘走(转移到对面)
DENSITY = 7850.0      # 钢(被转移走的材料按钢的密度算质量)
WEAR_AREA = 1.0e-4    # 接触面积 100 cm²
SLIP_V = 0.5          # 滑移速度 m/s
WEAR_FORCE = 200.0    # 工作接触压力 N(工况给定)

slider_vars = {"seat_shift": var("seat_shift", "m", 0.0)}
for n, d, v in [("gap", "m", 0.0), ("preload_force", "N", 0.0), ("contact_state", None, 0),
                 ("contact_area", "m^2", 0.0), ("normal_force", "N", 0.0),
                 ("friction_coeff", None, 0.0), ("slip", "m", 0.0),
                 ("removed_volume", "m^3", 0.0), ("transferred_mass", "kg", 0.0),
                 ("debris_volume", "m^3", 0.0), ("wear_depth", "m", 0.0)]:
    slider_vars[n] = var(n, d, v, SPOWN)

slider_a = {
    "id": SL_A,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["wear", "slider"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.03},
    "vars": slider_vars,
    "attrs": {
        "stiffness": {"dim": "N/m", "value": 1.0e8, "source": src()},
        "part_role": {"dim": None, "value": "bolt", "source": src()},
        "material": {"dim": None, "value": "steel_1050", "source": src()},
    },
}
slider_b = {
    "id": SL_B,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["wear", "bore"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.04},
    # ★ 两个成员都声明 `seat_shift`(与参考实现一致:asm.seat_shift 是 member 作用域,
    #   而 asm.preload 读 member 级的 seat_shift ⇒ 缺的成员会报「量不属于…」)
    "vars": {"seat_shift": var("seat_shift", "m", 0.0)},
    "attrs": {
        "stiffness": {"dim": "N/m", "value": 5.0e7, "source": src()},
        # ★ 角色名用库约定的「被夹持件」角色(asm.* 写死 plate)⇒ 见 README「库级限制①」
        "part_role": {"dim": None, "value": "plate", "source": src()},
        "material": {"dim": None, "value": "aluminum_6061_t6", "source": src()},
    },
}
wear_attrs = [
    attr("nominal_gap", "m", 0.0, SPOWN),
    attr("tolerance", "m", 1.0e-5, SPOWN),
    attr("contact_limit", "m", 1.0e-4, SPOWN),
    attr("target_friction", None, 0.15, SPOWN),
    attr("material", None, "steel_1050_on_aluminum", SPOWN),
    # ---- mat.removal 的输入 ----
    attr("hardness", "Pa", HARDNESS, SPOWN),
    attr("wear_coefficient", None, WEAR_K, SPOWN),
    attr("adhesion_coefficient", None, ADHESION, SPOWN),
    attr("density", "kg/m^3", DENSITY, SPOWN),
    attr("wear_contact_area", "m^2", WEAR_AREA, SPOWN),
    # ★ 用**独立命名**的接触压力输入,不接装配链的 `normal_force` —— 后者是「就位力」口径
    #   (面贴合的初始接触力,与「工作接触压力」**不是一回事** ⇒ 混用会把量级算错两个数量级)
    attr("wear_normal_force", "N", WEAR_FORCE, SPOWN),
    attr("slip_velocity", "m/s", SLIP_V, SPOWN),
]
wear_functions = [
    {"id": "seat_shift", "impl": {"id": "asm.seat_shift", "version": "1.0"},
     "scope": {"kind": "member", "predicate": {"op": "always"}},
     "reads": qlist([("stiffness", "member")]),
     "writes": qlist([("seat_shift", "member")]),
     "time_scope": "always", "failure_policy": "abort"},
    {"id": "preload", "impl": {"id": "asm.preload", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("nominal_gap", "pair"), ("stiffness", "member"),
                     ("seat_shift", "member"), ("part_role", "member")]),
     "writes": qlist([("gap", "pair"), ("preload_force", "pair")]),
     "time_scope": "always",
     "step_req": {"from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "预紧需要更细的子步"},
     "failure_policy": "abort"},
    {"id": "contact_eval", "impl": {"id": "asm.contact_eval", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("gap", "pair"), ("preload_force", "pair"), ("contact_limit", "pair")]),
     "writes": qlist([("contact_state", "pair"), ("contact_area", "pair"), ("normal_force", "pair")]),
     "time_scope": "always", "failure_policy": "abort"},
    {"id": "friction", "impl": {"id": "asm.friction", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("contact_state", "pair"), ("target_friction", "pair"), ("slip", "pair")]),
     "writes": qlist([("friction_coeff", "pair"), ("slip", "pair")]),
     "time_scope": "always", "failure_policy": "abort"},
    {"id": "removal", "impl": {"id": "mat.removal", "version": "1.0"},
     "scope": {"kind": "pair", "predicate": {"op": "always"}},
     "reads": qlist([("wear_normal_force", "pair"), ("slip_velocity", "pair"), ("hardness", "pair"),
                     ("wear_coefficient", "pair"), ("adhesion_coefficient", "pair"),
                     ("density", "pair"), ("wear_contact_area", "pair"), ("removed_volume", "pair"),
                     ("transferred_mass", "pair")]),
     "writes": qlist([("removed_volume", "pair"), ("transferred_mass", "pair"),
                      ("debris_volume", "pair"), ("wear_depth", "pair")]),
     "time_scope": "always", "failure_policy": "abort"},
]
wear_criteria = [
    {"id": "wear_depth_below_limit", "impl": {"id": "le.abs_criterion", "version": "1.0"},
     "reads": qlist([("wear_depth", "pair")]), "window": {"kind": "final"}, "agg": "last",
     "params": {"threshold": {"value": 5.0e-5, "dim": "m"}}},
    {"id": "removed_volume_in_budget", "impl": {"id": "mech.range_criterion", "version": "1.0"},
     "reads": qlist([("removed_volume", "pair")]), "window": {"kind": "final"}, "agg": "last",
     "params": {"min": {"value": 0.0, "dim": "m^3"}, "max": {"value": 5.0e-9, "dim": "m^3"}}},
    {"id": "transferred_mass_in_budget", "impl": {"id": "mech.range_criterion", "version": "1.0"},
     "reads": qlist([("transferred_mass", "pair")]), "window": {"kind": "final"}, "agg": "last",
     "params": {"min": {"value": 0.0, "dim": "kg"}, "max": {"value": 5.0e-5, "dim": "kg"}}},
]
wear_space = {
    "attributes": wear_attrs,
    "criteria": wear_criteria,
    "functions": wear_functions,
    "members": [slider_a, slider_b],
    "settings": {
        "budget": {"max_steps": 6000, "max_substeps": 100000},
        "contact": {"impl": {"id": "asm.contact", "version": "1.0"},
                    "reads": qlist([("gap", "pair"), ("contact_limit", "pair")])},
        "env_assumptions": [{"id": "inertial"}],
        "frame": {"name": "wear_pair_demo", "units": {"length": "m", "time": "s"}},
        "parallel": {"units": 1},
        "read_ledger": {"max_entries": 32},
        "record_policy": {"mode": "full", "block_size": 16},
        "seed": 20261217,
        "step_requests": [{"from": 0.0, "to": 60.0, "max_step": 0.01,
                           "reason": "磨损是时间积分 ⇒ 需要 60 s 的往复工况"}],
    },
}


# ---------------------------------------------------------------- ④ 铅笔划痕(mat.constitutive 的实例)
# ★ 口径:总应变是**常量**(恒定夹持)⇒ 塑性流动是**蠕变式**的 ⇒ 压痕随时间加深 ⇒
#   「流过头」由本构里的钳制兜住(εp ≤ ε)⇒ 材料压到零应变就不能再流。
PT, PS = "pencil_tip", "paper_sheet"
PPOWN = pair_owner(PT, PS, "tip_paper")
E_LEAD = 1.0e10      # 铅/石墨的弹性模量量级 Pa
SY_LEAD = 1.0e7      # 铅的屈服强度量级 Pa
H_LEAD = 1.0e10      # 硬化模量(取 E 的量级 ⇒ 硬化很快)
STRAIN = 1.1e-3      # 总应变 0.11%(压入 0.1 mm / 笔尖 ~1 mm)

tip_vars = {}
for n, d, v in [("plastic_strain", None, 0.0), ("accumulated_plastic_strain", None, 0.0),
                 ("elastic_strain", None, 0.0), ("stress", "Pa", 0.0)]:
    tip_vars[n] = var(n, d, v, PPOWN)
pencil = {
    "id": PT,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["writing", "tip"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.001},
    "vars": tip_vars,
    "attrs": {
        "part_role": {"dim": None, "value": "bolt", "source": src()},
        "material": {"dim": None, "value": "graphite_lead", "source": src()},
        "stiffness": {"dim": "N/m", "value": 1.0e5, "source": src()},
    },
}
paper = {
    "id": PS,
    "pose": {"position": [0.0, 0.0, 0.0]},
    "env_accept": ["inertial"],
    "groups": ["writing", "paper"],
    "bounds": {"center": [0.0, 0.0, 0.0], "radius": 0.05},
    "vars": {},
    "attrs": {
        "part_role": {"dim": None, "value": "plate", "source": src()},
        "material": {"dim": None, "value": "paper", "source": src()},
        "stiffness": {"dim": "N/m", "value": 1.0e4, "source": src()},
    },
}
constitutive_space = {
    "attributes": [
        attr("total_strain", None, STRAIN, PPOWN),
        attr("elastic_modulus", "Pa", E_LEAD, PPOWN),
        attr("yield_stress", "Pa", SY_LEAD, PPOWN),
        attr("hardening_modulus", "Pa", H_LEAD, PPOWN),
    ],
    "criteria": [
        {"id": "stress_below_limit", "impl": {"id": "le.abs_criterion", "version": "1.0"},
         "reads": qlist([("stress", "pair")]), "window": {"kind": "final"}, "agg": "last",
         "params": {"threshold": {"value": 3.0e7, "dim": "Pa"}}},
        {"id": "residual_strain_within_limit", "impl": {"id": "le.abs_criterion", "version": "1.0"},
         "reads": qlist([("plastic_strain", "pair")]), "window": {"kind": "final"}, "agg": "last",
         "params": {"threshold": {"value": 1.0e-2, "dim": None}}},
    ],
    "functions": [
        {"id": "constitutive", "impl": {"id": "mat.constitutive", "version": "1.0"},
         "scope": {"kind": "pair", "predicate": {"op": "always"}},
         "reads": qlist([("total_strain", "pair"), ("elastic_modulus", "pair"),
                         ("yield_stress", "pair"), ("hardening_modulus", "pair"),
                         ("plastic_strain", "pair"), ("accumulated_plastic_strain", "pair")]),
         "writes": qlist([("plastic_strain", "pair"), ("accumulated_plastic_strain", "pair"),
                          ("elastic_strain", "pair"), ("stress", "pair")]),
         "time_scope": "always", "failure_policy": "abort"},
    ],
    "members": [pencil, paper],
    "settings": {
        "budget": {"max_steps": 6000, "max_substeps": 100000},
        "env_assumptions": [{"id": "inertial"}],
        "frame": {"name": "pencil_scratch_demo", "units": {"length": "m", "time": "s"}},
        "parallel": {"units": 1},
        "read_ledger": {"max_entries": 32},
        "record_policy": {"mode": "full", "block_size": 16},
        "seed": 20261217,
        "step_requests": [{"from": 0.0, "to": 60.0, "max_step": 0.01,
                           "reason": "塑性是时间积分 ⇒ 需要 60 s 的恒定夹持工况"}],
    },
}

def main():
    for name, space, judge in [
        ("bolt-nut.space.json", bolt_space, {"criterion": "thread_seat_within_tolerance",
                                             "targets": "all_pairs"}),
        ("sponge.space.json", sponge_space, {"criterion": "pad_contact_force_in_range",
                                             "targets": "all_pairs"}),
        ("wear-pair.space.json", wear_space, {"criterion": "wear_depth_below_limit",
                                              "targets": "all_pairs"}),
        ("pencil-scratch.space.json", constitutive_space, {"criterion": "stress_below_limit",
                                                          "targets": "all_pairs"}),
    ]:
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as fh:
            json.dump(space, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        base_name = name.replace(".space.json", "")
        # ★ **每条判据一个 request**:内核的 judge 一次只判一条判据 ⇒ 要让每条判据都留下
        #   独立信封,就得逐条判(与 laser 的做法一致)。
        for c in space["criteria"]:
            # ★ 步数由 `step_requests` 推导(时间跨度 ÷ max_step)⇒ **磨损是时间积分**,
            #   步数不够 ⇒ 累计量不够(实测踩过:写死 10 步 ⇒ 60 s 工况只积了 10 步的量)
            total_s = 0.0
            for sr in space["settings"].get("step_requests") or []:
                span = float(sr.get("to", 0.0)) - float(sr.get("from", 0.0))
                total_s = max(total_s, span)
            max_step = min([float(sr.get("max_step", 0.01))
                             for sr in (space["settings"].get("step_requests") or [{"max_step": 0.01}])])
            n_steps = max(1, int(round(total_s / max_step))) if total_s > 0 else 10
            req = {
                "space_id": space["settings"]["frame"]["name"],
                "definition": space,
                "steps": n_steps,
                "params": {},
                "contacts": [],
                "judge": {"criterion": c["id"], "targets": "all_pairs"},
                "probes": ["ledger"],
            }
            with open(os.path.join(OUT, "%s.%s.request.json" % (base_name, c["id"])),
                      "w", encoding="utf-8") as fh:
                json.dump(req, fh, ensure_ascii=False, indent=1, sort_keys=True)
                fh.write("\n")
        print("已写出 %s(+%d 个逐判据 request)" % (name, len(space["criteria"])))


if __name__ == "__main__":
    main()
