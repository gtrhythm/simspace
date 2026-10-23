#!/usr/bin/env python3
"""用例生成器(**开发工具**)。

用例 JSON 是**冻结产物**;这个脚本只是让"改一处、重新生成"变得容易。
生成出来的 `conformance/cases/*.json` 是**语言中立的** —— 两边都只读 JSON。

```bash
python3 conformance/tools/gen_cases.py           # 重新生成全部用例
python3 conformance/tools/gen_cases.py --only m1 # 只生成 id 里含 "m1" 的
```

⚠ 生成器**依赖 Python 参考实现的场景构造器**(`kernel/scenario.py`)——
这是**生成时**的依赖;生成后的 JSON 与语言无关。
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from kernel import scenario as m1  # noqa: E402

CASES_DIR = os.path.join(os.path.dirname(HERE), "cases")
SOURCE = {"id": "conf.src", "version": "1.0"}


# ---- 小场景 -----------------------------------------------------------------


def minimal_definition(members: int = 2, max_steps: int = 10, max_substeps: int = 100,
                       record_mode: str = "full") -> Dict[str, Any]:
    """最小空间:``members`` 个成员 · 一个函数写 ``slot`` · 一个判据读它。"""
    return {
        "members": [
            {
                "id": "m%d" % index,
                "pose": {"position": [float(index), 0.0, 0.0]},
                "env_accept": ["inertial"],
                "vars": {"slot": {"dim": "m", "value": 0.0}},
                "attrs": {"label": {"dim": None, "value": "x", "source": SOURCE}},
            }
            for index in range(members)
        ],
        "functions": [
            {
                "id": "setter",
                "impl": {"id": "conf.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [],
                "writes": [{"name": "slot", "mode": "member"}],
                "time_scope": "always",
                "failure_policy": "abort",
            }
        ],
        "attributes": [
            {
                "name": "limit",
                "owner": {"member": "m0"},
                "dim": "m",
                "value": 1.0,
                "source": SOURCE,
            }
        ],
        "criteria": [
            {
                "id": "slot_ok",
                "impl": {"id": "conf.criterion", "version": "1.0"},
                "reads": [{"name": "slot", "mode": "member"}],
                "window": {"kind": "final"},
                "agg": "last",
                "params": {"threshold": {"value": 1.0, "dim": "m"}},
            }
        ],
        "settings": {
            "frame": {"name": "conf_frame", "units": {"length": "m"}},
            "env_assumptions": [{"id": "inertial"}],
            "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "调用方"}],
            "budget": {"max_steps": max_steps, "max_substeps": max_substeps},
            "record_policy": (
                {"mode": record_mode, "block_size": 8, "sample_every": 2}
                if record_mode == "sampled"
                else {"mode": record_mode, "block_size": 8}
            ),
            "read_ledger": {"max_entries": 16},
            "seed": 1,
            "parallel": {"units": 1},
        },
    }


def toggle_definition(members: int = 2) -> Dict[str, Any]:
    """反复连断:``toggle`` 每步翻转 connected,``work`` 的作用域取决于它。"""
    definition = minimal_definition(members)
    for member in definition["members"]:
        member["vars"]["connected"] = {"dim": None, "value": 1}
    definition["functions"] = [
        {
            "id": "toggle",
            "impl": {"id": "conf.toggle", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "connected", "mode": "member"}],
            "writes": [{"name": "connected", "mode": "member"}],
            "time_scope": "always",
        },
        {
            "id": "work",
            "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {
                "kind": "member",
                "predicate": {
                    "op": "eq",
                    "read": {"name": "connected", "mode": "member"},
                    "value": 1,
                },
            },
            "reads": [{"name": "connected", "mode": "member"}],
            "writes": [{"name": "slot", "mode": "member"}],
            "time_scope": "always",
        },
    ]
    return definition


def bay_rotation_definition(steps: int = 3) -> Dict[str, Any]:
    """**应用场景**:仓储货位的断电轮换(证明内核不是 M-1 专用)。

    四个货位;外部节拍(``conf.toggle``)每步翻转通电标志;
    ``claim``(预定)只在**步初断电**的货位上生效;
    判据逐货位给"现在断电吗"。

    ⇒ 这个场景把 A-4/A-19 的两条语义**同时**顶出来:
    * **作用域步内冻结**:步内状态变化不改本步的作用对象集;
    * **拓扑变化一步延迟**:步 0 的翻转要到步 1 的作用域求值才看得见
      ⇒ ``event_kinds`` 里 ``scope_enter`` 的个数是 1 → 2 → 1。
    """
    definition = minimal_definition(members=4, max_steps=10)
    for index, member in enumerate(definition["members"]):
        member["id"] = "bay_%02d" % (index + 1)
        member["groups"] = ["bay"]
        member["pose"]["position"] = [float(index), 0.0, 0.0]
        member["vars"]["connected"] = {"dim": None, "value": 1}
    for attribute in definition.get("attributes", []):
        owner = attribute.get("owner", {})
        if owner.get("member") == "m0":
            owner["member"] = "bay_01"
    definition["functions"] = [
        {
            "id": "beat",
            "impl": {"id": "conf.toggle", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "connected", "mode": "member"}],
            "writes": [{"name": "connected", "mode": "member"}],
            "time_scope": "always",
        },
        {
            "id": "claim",
            "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {
                "kind": "member",
                "predicate": {
                    "op": "eq",
                    "read": {"name": "connected", "mode": "member"},
                    "value": 0,
                },
            },
            "reads": [{"name": "connected", "mode": "member"}],
            "writes": [{"name": "slot", "mode": "member"}],
            "time_scope": "always",
        },
    ]
    definition["criteria"] = [
        {
            "id": "bay_isolated",
            "impl": {"id": "conf.criterion", "version": "1.0"},
            "reads": [{"name": "connected", "mode": "member"}],
            "window": {"kind": "final"},
            "agg": "last",
            "params": {"threshold": {"value": 0.0, "dim": None}},
        }
    ]
    definition["settings"]["step_requests"] = [
        {"from": float(i), "to": float(i + 1), "max_step": 0.5, "reason": "检修节拍"}
        for i in range(steps)
    ]
    return definition


def tripod_definition(legs: int = 3, bad_leg: Optional[int] = None) -> Dict[str, Any]:
    """**应用场景**:三脚架的三条腿落地 —— **复用 M-1 的行为库,换领域换拓扑**。

    * M-1 是 20 个**互不相干**的成员对(匹配);这里是 1 个地面 + 3 条腿 ⇒ **星形**
      (地面被三条腿共用)⇒ 成员对分片与"两片布局"在**共享成员**上也要对;
    * 行为**一行没改**(`asm.seat_shift` / `asm.preload` / `asm.contact_eval` /
      `asm.friction` / `asm.gap_criterion`)⇒ 变的只有**定义 JSON**。
    """
    source = {"id": "tripod.cad", "version": "1.0"}

    def member(mid: str, x: float, role: str, stiffness: float, groups: List[str]) -> Dict[str, Any]:
        return {
            "id": mid,
            "pose": {"position": [x, 0.0, 0.0]},
            "env_accept": ["inertial"],
            "groups": groups,
            "bounds": {"center": [x, 0.0, 0.0], "radius": 0.05},
            "vars": {"seat_shift": {"dim": "m", "value": 0.0}},
            "attrs": {
                "stiffness": {"dim": "N/m", "value": stiffness, "source": source},
                "part_role": {"dim": None, "value": role, "source": source},
            },
        }

    members = [member("ground", 0.0, "plate", 1.0e6, ["ground", "plate"])]
    attributes: List[Dict[str, Any]] = []
    for index in range(1, legs + 1):
        leg = "leg_%02d" % index
        members.append(member(leg, 0.2 * index, "bolt", 5.0e5, ["leg"]))
        # 成员对按 (腿, 地面) 排 ⇒ 成员对级量挂在**第一条**(腿)上 —— 与 M-1 同一约定
        pair = {"pair": [leg, "ground"], "id": "foot_%02d" % index}
        for name, dim, value in m1.PAIR_VARS:
            members[index]["vars"][name] = {
                "dim": dim, "value": value, "owner": dict(pair),
            }
        nominal = 0.002 if bad_leg == index else 0.0
        for name, dim, value in m1.PAIR_ATTRS:
            if name == "nominal_gap":
                value = nominal
            attributes.append({
                "name": name, "owner": dict(pair), "dim": dim,
                "value": value, "source": source,
            })

    def fn(fid: str, impl: str, kind: str, reads: List[tuple], writes: List[tuple]) -> Dict[str, Any]:
        return {
            "id": fid, "impl": {"id": impl, "version": "1.0"},
            "scope": {"kind": kind, "predicate": {"op": "always"}},
            "reads": [{"name": n, "mode": m} for n, m in reads],
            "writes": [{"name": n, "mode": m} for n, m in writes],
            "time_scope": "always", "failure_policy": "abort",
        }

    definition = {
        "members": members,
        "functions": [
            fn("seat_shift", "asm.seat_shift", "member",
               [("stiffness", "member")], [("seat_shift", "member")]),
            fn("preload", "asm.preload", "pair",
               [("nominal_gap", "pair"), ("stiffness", "member"),
                ("seat_shift", "member"), ("part_role", "member")],
               [("gap", "pair"), ("preload_force", "pair")]),
            fn("contact_eval", "asm.contact_eval", "pair",
               [("gap", "pair"), ("preload_force", "pair"), ("contact_limit", "pair")],
               [("contact_state", "pair"), ("contact_area", "pair"), ("normal_force", "pair")]),
            fn("friction", "asm.friction", "pair",
               [("contact_state", "pair"), ("target_friction", "pair"), ("slip", "pair")],
               [("friction_coeff", "pair"), ("slip", "pair")]),
        ],
        "attributes": attributes,
        "criteria": [{
            "id": "foot_settled",
            "impl": {"id": "asm.gap_criterion", "version": "1.0"},
            "reads": [{"name": "gap", "mode": "pair"}],
            "window": {"kind": "final"}, "agg": "last",
            "params": {"threshold": {"value": 0.0005, "dim": "m"}},
        }],
        "settings": {
            "frame": {"name": "tripod_frame", "units": {"length": "m"}},
            "env_assumptions": [{"id": "inertial"}],
            "step_requests": [{"from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "调用方"}],
            "budget": {"max_steps": 10, "max_substeps": 100},
            "record_policy": {"mode": "full", "block_size": 8},
            "read_ledger": {"max_entries": 16},
            "seed": 1, "parallel": {"units": 1},
        },
    }
    return definition


def pair_definition(with_bounds: bool = True) -> Dict[str, Any]:
    """接触场景:一个成员对 + 一个外部接触定义。"""
    definition = minimal_definition(members=2)
    definition["members"][0]["vars"]["pair_slot"] = {
        "dim": "m",
        "value": 0.0,
        "owner": {"pair": ["m0", "m1"], "id": "face_x"},
    }
    definition["functions"].append(
        {
            "id": "pair_writer",
            "impl": {"id": "conf.setter_zero", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "pair_slot", "mode": "pair"}],
            "time_scope": "always",
        }
    )
    definition["settings"]["contact"] = {
        "impl": {"id": "conf.pair_contact", "version": "1.0"},
        "reads": [{"name": "pair_slot", "mode": "pair"}],
    }
    if with_bounds:
        definition["members"][0]["bounds"] = {"center": [0.0, 0.0, 0.0], "radius": 0.1}
        definition["members"][1]["bounds"] = {"center": [0.0, 0.0, 0.0], "radius": 0.1}
    return definition


# ---- 用例构造 ---------------------------------------------------------------

#: **错误明细逐字段钉住**(常设检查:有错误信封的用例,整个 `error` 对象都要被期望)。
#:
#: 键 = 用例 id;值 = **完整**的错误对象(分类/码/位置/原因/见证点/建议/细节)。
#: 上一轮的盲区:跑测器只断言 `error.code` ⇒ 错误明细改错了也没人发现。
#: 这张表把位置 / 原因 / 建议 / 细节**逐字**钉住(两套实现都必须一致)。
ERROR_DETAILS: Dict[str, Dict[str, Any]] = {
    "contact-must-declare-reads": {
        "category": "definition", "code": "CONTACT_READS_EMPTY",
        "location": "settings/contact", "reason": "接触定义必须声明它读哪些量",
        "witness": None, "suggestion": "接触定义是外部函数:它读什么必须写出来", "detail": None,
    },
    "load-attribute-write": {
        "category": "definition", "code": "ATTRIBUTE_WRITE",
        "location": "functions/attr_writer/writes", "reason": "属性只读,不能写:nominal_gap@pair",
        "witness": None, "suggestion": None, "detail": {"quantity": "nominal_gap@pair"},
    },
    "load-dependency-cycle": {
        "category": "definition", "code": "DEPENDENCY_CYCLE",
        "location": "functions/cycle_b", "reason": "读写集成环:cycle_a → cycle_b → cycle_a",
        "witness": None,
        "suggestion": "环是语义错误:拆掉其中一个依赖,或把两个函数合成一个",
        "detail": {"cycle": ["cycle_a", "cycle_b", "cycle_a"]},
    },
    "load-dimension-mismatch": {
        "category": "definition", "code": "DIMENSION_MISMATCH",
        "location": "criteria/gap_within_tolerance/params/threshold",
        "reason": "量纲不匹配:阈值 N 与 gap@pair(m) 不相容",
        "witness": None, "suggestion": "量纲只在定义层检查:请把单位改成相容的",
        "detail": {"threshold": "N", "quantity": "gap@pair", "quantity_dim": "m"},
    },
    "load-duplicate-member-id": {
        "category": "definition", "code": "DUPLICATE_NAME",
        "location": "members[40]", "reason": "成员 id 重名:plate_01",
        "witness": None, "suggestion": None, "detail": {"name": "plate_01"},
    },
    "load-duplicate-writer": {
        "category": "definition", "code": "DUPLICATE_WRITER",
        "location": "functions/seat_shift2",
        "reason": "量 seat_shift@member 有两个写者:seat_shift 与 seat_shift2",
        "witness": None, "suggestion": "成员变量写者唯一;要合并贡献请加一个汇合函数",
        "detail": {"quantity": "seat_shift@member", "writers": ["seat_shift", "seat_shift2"]},
    },
    "load-layer-conflict": {
        "category": "definition", "code": "LAYER_CONFLICT",
        "location": "functions/f1", "reason": "同层的两个行为读写集相交:f1 与 f2 共有 x@member",
        "witness": None, "suggestion": None,
        "detail": {"pair": ["f1", "f2"], "quantities": ["x@member"]},
    },
    "load-member-without-pose": {
        "category": "definition", "code": "MISSING_FIELD",
        "location": "members[0]/pose", "reason": "成员必须有位姿(即使只是采样点)",
        "witness": None, "suggestion": "位姿是必填的(anatomy §2.4 第 3 条)", "detail": None,
    },
    "load-missing-budget": {
        "category": "definition", "code": "MISSING_FIELD",
        "location": "settings/budget", "reason": "缺少预算:必须显式给出上限(步数/时长/调用次数)",
        "witness": None, "suggestion": "预算不许有默认值", "detail": None,
    },
    "load-missing-read-ledger": {
        "category": "definition", "code": "MISSING_FIELD",
        "location": "settings/read_ledger", "reason": "缺少读账阈值:U-5 未决,**不许写默认值**",
        "witness": None, "suggestion": "显式给出 {\"max_entries\": N}", "detail": None,
    },
    "load-missing-record-policy": {
        "category": "definition", "code": "MISSING_FIELD",
        "location": "settings/record_policy", "reason": "缺少记录策略:U-4 未决,**不许写默认值**",
        "witness": None,
        "suggestion": "显式给出 {\"mode\": \"full|delta|sampled|key_events\", \"block_size\": N}",
        "detail": None,
    },
    "load-missing-settings-section": {
        "category": "definition", "code": "MISSING_SECTION",
        "location": "settings", "reason": "缺少『设置』段",
        "witness": None, "suggestion": "设置段是必填的(步长请求/预算/记录策略/读账阈值)",
        "detail": None,
    },
    "load-no-writer": {
        "category": "definition", "code": "NO_WRITER",
        "location": "members/orphan", "reason": "成员变量 orphan@member 没有写者",
        "witness": None, "suggestion": "成员变量必须有唯一写者;不变的量请声明成属性",
        "detail": {"quantity": "orphan@member"},
    },
    "load-pair-without-external-id": {
        "category": "definition", "code": "MISSING_TARGET_ID",
        "location": "attributes[0]", "reason": "成员对的归属键必须带一个**外部给定**的标识(A20)",
        "witness": None,
        "suggestion": "作用对象标识由外部给定且在批量内稳定;系统不现造", "detail": None,
    },
    "load-predicate-mode-mismatch": {
        "category": "definition", "code": "PREDICATE_MODE_MISMATCH",
        "location": "functions/setter/scope/predicate",
        "reason": "作用域谓词读了 pair_slot@pair,与作用域类别(member)不符",
        "witness": None, "suggestion": None,
        "detail": {"quantity": "pair_slot@pair", "scope_kind": "member"},
    },
    "load-predicate-read-not-declared": {
        "category": "definition", "code": "PREDICATE_READ_NOT_DECLARED",
        "location": "functions/setter/scope/predicate",
        "reason": "作用域谓词读了没声明的量:secret@member",
        "witness": None, "suggestion": "谓词读的量必须写进函数的读集",
        "detail": {"quantity": "secret@member"},
    },
    "load-undeclared-read": {
        "category": "definition", "code": "UNDECLARED_READ",
        "location": "functions/seat_shift/reads", "reason": "读集里有没声明的量:not_declared@member",
        "witness": None, "suggestion": "读也要声明(写侧对账的另一半)",
        "detail": {"quantity": "not_declared@member"},
    },
    "load-undeclared-write": {
        "category": "definition", "code": "UNDECLARED_WRITE",
        "location": "functions/seat_shift/writes", "reason": "写集里有没声明的量:not_declared@member",
        "witness": None, "suggestion": None, "detail": {"quantity": "not_declared@member"},
    },
    "load-unknown-env-assumption": {
        "category": "definition", "code": "UNKNOWN_ENV_ASSUMPTION",
        "location": "members[0]/env_accept", "reason": "成员接受了未声明的环境假设:not_declared",
        "witness": None, "suggestion": None,
        "detail": {"env": "not_declared", "declared": ["inertial"]},
    },
    "load-unknown-top-level-section": {
        "category": "definition", "code": "UNKNOWN_TOP_LEVEL_SECTION",
        "location": "<root>", "reason": "未知的顶层段:unknown_section",
        "witness": None,
        "suggestion": "顶层只有五段:members, functions, attributes, criteria, settings;段内字段开放",
        "detail": {
            "unknown": ["unknown_section"],
            "allowed": ["members", "functions", "attributes", "criteria", "settings"],
        },
    },
    "runtime-missing-step-request": {
        "category": "definition", "code": "NO_STEP_REQUEST",
        "location": "run/advance", "reason": "时刻 0.0 没有覆盖它的步长请求",
        "witness": None, "suggestion": "设置段里给 step_requests,或调用 advance(dt)", "detail": None,
    },
    "state-attribute-write-rejected": {
        "category": "definition", "code": "ATTRIBUTE_WRITE",
        "location": "functions/setter/writes", "reason": "属性只读,不能写:limit@member",
        "witness": None, "suggestion": None, "detail": {"quantity": "limit@member"},
    },
    "unknown-target-structured-error": {
        "category": "definition", "code": "UNKNOWN_TARGET",
        "location": "judge/slot_ok", "reason": "作用对象标识不存在:no_such_target",
        "witness": None, "suggestion": "作用对象标识必须外部给定(A20)",
        "detail": {"target": "no_such_target"},
    },
    # ---- M2:批量与装载期参数覆盖 ----
    "m2-variant-id-required": {
        "category": "definition", "code": "MISSING_FIELD",
        "location": "<request>/variants[0]/id", "reason": "变体的 id 必须显式给",
        "witness": None, "suggestion": "不许自动生成:台账的行要有稳定的名字", "detail": None,
    },
    "m2-override-unknown-quantity": {
        "category": "definition", "code": "OVERRIDE_UNKNOWN_QUANTITY",
        "location": "<request>/params", "reason": "没有这个量:no_such_quantity@pair",
        "witness": None, "suggestion": None,
        "detail": {"quantity": "no_such_quantity@pair"},
    },
    "m2-override-not-attribute": {
        "category": "definition", "code": "OVERRIDE_NOT_ATTRIBUTE",
        "location": "<request>/params", "reason": "覆盖只能改属性值:gap@pair 是成员变量",
        "witness": None, "suggestion": "参数是属性;运行期要变的量必须是成员变量(有唯一写者)",
        "detail": {"quantity": "gap@pair"},
    },
    "m2-override-does-not-open-attribute-writes": {
        "category": "definition", "code": "ATTRIBUTE_WRITE",
        "location": "functions/setter/writes", "reason": "属性只读,不能写:limit@member",
        "witness": None, "suggestion": None, "detail": {"quantity": "limit@member"},
    },
    "m2-override-bad-key": {
        "category": "definition", "code": "OVERRIDE_BAD_KEY",
        "location": "<request>/params",
        "reason": "覆盖键必须写成 <量名>@<归属模式>:<作用对象标识>:nominal_gap:face_01",
        "witness": None, "suggestion": "例:nominal_gap@pair:face_03",
        "detail": {"key": "nominal_gap:face_01"},
    },
    "m2-override-unknown-target": {
        "category": "definition", "code": "OVERRIDE_UNKNOWN_TARGET",
        "location": "<request>/params", "reason": "作用对象标识不存在:no_such_face",
        "witness": None, "suggestion": "作用对象标识必须外部给定(A20)",
        "detail": {"target": "no_such_face"},
    },
    "m2-override-bad-value": {
        "category": "definition", "code": "OVERRIDE_BAD_VALUE",
        "location": "<request>/params",
        "reason": "覆盖值与属性 nominal_gap@pair 现在的类型不相容",
        "witness": None, "suggestion": None,
        "detail": {"quantity": "nominal_gap@pair", "target": "face_01"},
    },
    "m2-duplicate-variant-id": {
        "category": "definition", "code": "DUPLICATE_NAME",
        "location": "<request>/variants[1]/id", "reason": "变体的 id 重复:v_a",
        "witness": None, "suggestion": None, "detail": {"id": "v_a"},
    },
    "m2-batch-unknown-criterion": {
        "category": "definition", "code": "UNKNOWN_CRITERION",
        "location": "criteria/no_such_criterion", "reason": "没有这个判据:no_such_criterion",
        "witness": None, "suggestion": None,
        "detail": {"available": ["gap_within_tolerance"]},
    },
    "runtime-bad-judge-targets": {
        "category": "definition", "code": "BAD_REQUEST",
        "location": "<request>/judge/targets", "reason": "不认识的 targets 口径",
        "witness": None, "suggestion": None, "detail": None,
    },
}


def case(case_id: str, title: str, request: Dict[str, Any], expect: Dict[str, Any],
         covers: Optional[Dict[str, Any]] = None, repeat: int = 1) -> Dict[str, Any]:
    out: Dict[str, Any] = {"id": case_id, "title": title}
    if covers:
        out["covers"] = covers
    if repeat > 1:
        out["repeat"] = repeat
    out["request"] = request
    out["expect"] = expect
    detail = ERROR_DETAILS.get(case_id)
    if detail is not None:
        # **错误信封逐字段钉住**:整个 error 对象(位置/原因/建议/细节)都要被期望
        out["expect"]["error"] = dict(detail)
    return out


def load_error(code: str, category: str = "definition") -> Dict[str, Any]:
    return {
        "status": "invalid" if category == "definition" else category,
        "exit_code": 2 if category == "definition" else 3,
        "error": {"category": category, "code": code},
    }


# ---- 全部用例 ---------------------------------------------------------------


def build_cases() -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    add = cases.append

    # ===== 装载期诊断(16 条) =====

    definition = m1.make_definition()
    definition["unknown_section"] = {"x": 1}
    add(case(
        "load-unknown-top-level-section",
        "未知顶层段 ⇒ 装载期就报错(C2-B3 的防回归)",
        {"definition": definition},
        load_error("UNKNOWN_TOP_LEVEL_SECTION"),
        covers={"acceptance": ["M-1/5"], "invariant": [15],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_unknown_top_level_section_fails_at_load_time",
                               "tests/test_loader.py::LoaderTest::test_unknown_top_level_section_is_rejected_at_load_time"]},
    ))

    definition = m1.make_definition()
    del definition["settings"]
    add(case(
        "load-missing-settings-section",
        "缺少『设置』段 ⇒ 装载期报错",
        {"definition": definition},
        load_error("MISSING_SECTION"),
        covers={"invariant": [15]},
    ))

    definition = m1.make_definition()
    del definition["settings"]["budget"]
    add(case(
        "load-missing-budget",
        "预算不许有默认值 ⇒ 缺了即报错",
        {"definition": definition},
        load_error("MISSING_FIELD"),
        covers={"invariant": [15]},
    ))

    definition = m1.make_definition()
    del definition["settings"]["record_policy"]
    add(case(
        "load-missing-record-policy",
        "U-4:记录策略**显式必填** ⇒ 缺了即报错(不许写默认值)",
        {"definition": definition},
        load_error("MISSING_FIELD"),
        covers={"invariant": [15],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_missing_record_policy_is_rejected"]},
    ))

    definition = m1.make_definition()
    del definition["settings"]["read_ledger"]
    add(case(
        "load-missing-read-ledger",
        "U-5:读账阈值**显式必填** ⇒ 缺了即报错(不许写默认值)",
        {"definition": definition},
        load_error("MISSING_FIELD"),
        covers={"invariant": [15],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_missing_read_ledger_threshold_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["criteria"][0]["params"]["threshold"] = {"value": 1.0, "dim": "N"}
    add(case(
        "load-dimension-mismatch",
        "定义层量纲不匹配 ⇒ 装载期毫秒级报错(SP-28)",
        {"definition": definition},
        load_error("DIMENSION_MISMATCH"),
        covers={"promise": [10], "invariant": [15],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_dimension_mismatch_fails_at_load_time",
                               "tests/test_falsify.py::Promise10DimensionTest::test_definition_level_mismatch_fails_at_load_time"]},
    ))

    definition = m1.make_definition()
    for member in definition["members"]:
        member["vars"].update({
            "cyc_x": {"dim": "m", "value": 0.0},
            "cyc_y": {"dim": "m", "value": 0.0},
        })
    definition["functions"].append({
        "id": "cycle_a", "impl": {"id": "conf.setter", "version": "1.0"},
        "scope": {"kind": "member", "predicate": {"op": "always"}},
        "reads": [{"name": "cyc_y", "mode": "member"}],
        "writes": [{"name": "cyc_x", "mode": "member"}],
    })
    definition["functions"].append({
        "id": "cycle_b", "impl": {"id": "conf.setter", "version": "1.0"},
        "scope": {"kind": "member", "predicate": {"op": "always"}},
        "reads": [{"name": "cyc_x", "mode": "member"}],
        "writes": [{"name": "cyc_y", "mode": "member"}],
    })
    add(case(
        "load-dependency-cycle",
        "读写集成环 ⇒ 装载期报**语义错误**(不得伪装成资源失败)",
        {"definition": definition},
        load_error("DEPENDENCY_CYCLE"),
        covers={"acceptance": ["M-1/5"], "invariant": [15],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_dependency_cycle_fails_at_load_time",
                               "tests/test_graph.py::GraphTest::test_cycle_is_a_structured_semantic_error"]},
    ))

    definition = m1.make_definition()
    definition["functions"].append({
        "id": "seat_shift2", "impl": {"id": "conf.setter", "version": "1.0"},
        "scope": {"kind": "member", "predicate": {"op": "always"}},
        "reads": [], "writes": [{"name": "seat_shift", "mode": "member"}],
    })
    add(case(
        "load-duplicate-writer",
        "一个量两个写者 ⇒ 装载期报错(写者唯一)",
        {"definition": definition},
        load_error("DUPLICATE_WRITER"),
        covers={"invariant": [1], "promise": [1],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_two_writers_for_one_quantity_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["members"][0]["vars"]["orphan"] = {"dim": "m", "value": 0.0}
    add(case(
        "load-no-writer",
        "成员变量没有写者 ⇒ 装载期报错(不变的量请声明成属性)",
        {"definition": definition},
        load_error("NO_WRITER"),
        covers={"invariant": [1],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_variable_without_writer_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["functions"].append({
        "id": "attr_writer", "impl": {"id": "conf.setter", "version": "1.0"},
        "scope": {"kind": "member", "predicate": {"op": "always"}},
        "reads": [], "writes": [{"name": "nominal_gap", "mode": "pair"}],
    })
    add(case(
        "load-attribute-write",
        "属性只读 ⇒ 声明写属性即装载期报错",
        {"definition": definition},
        load_error("ATTRIBUTE_WRITE"),
        covers={"invariant": [2],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_writing_attribute_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["functions"][0]["reads"] = [{"name": "not_declared", "mode": "member"}]
    add(case(
        "load-undeclared-read",
        "读集里有没声明的量 ⇒ 装载期报错(读也要声明)",
        {"definition": definition},
        load_error("UNDECLARED_READ"),
        covers={"invariant": [3],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_reading_undeclared_quantity_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["functions"][0]["writes"] = [{"name": "not_declared", "mode": "member"}]
    add(case(
        "load-undeclared-write",
        "写集里有没声明的量 ⇒ 装载期报错",
        {"definition": definition},
        load_error("UNDECLARED_WRITE"),
        covers={"invariant": [3],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_writing_undeclared_quantity_is_rejected"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["scope"]["predicate"] = {
        "op": "eq", "read": {"name": "secret", "mode": "member"}, "value": 1}
    add(case(
        "load-predicate-read-not-declared",
        "谓词读了没声明的量 ⇒ 装载期报错",
        {"definition": definition},
        load_error("PREDICATE_READ_NOT_DECLARED"),
        covers={"invariant": [3],
                "unit_tests": ["tests/test_step.py::StepTest::test_predicate_cannot_read_undeclared_quantity"]},
    ))

    definition = minimal_definition()
    definition["members"][0]["vars"]["pair_slot"] = {
        "dim": "m", "value": 0.0, "owner": {"pair": ["m0", "m1"], "id": "face_x"},
    }
    definition["functions"][0]["reads"] = [{"name": "pair_slot", "mode": "pair"}]
    definition["functions"][0]["scope"]["predicate"] = {
        "op": "eq", "read": {"name": "pair_slot", "mode": "pair"}, "value": 1}
    add(case(
        "load-predicate-mode-mismatch",
        "谓词读的归属模式与作用域类别不符 ⇒ 装载期报错",
        {"definition": definition},
        load_error("PREDICATE_MODE_MISMATCH"),
        covers={"invariant": [3],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_predicate_mode_must_match_scope_kind"]},
    ))

    definition = m1.make_definition()
    definition["attributes"][0]["owner"] = {"pair": ["plate_01", "bolt_01"]}
    add(case(
        "load-pair-without-external-id",
        "成员对必须带**外部给定**的作用对象标识(A20)",
        {"definition": definition},
        load_error("MISSING_TARGET_ID"),
        covers={"invariant": [7],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_pair_without_external_id_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["members"].append(copy.deepcopy(definition["members"][0]))
    add(case(
        "load-duplicate-member-id",
        "成员 id 重名 ⇒ 装载期报错",
        {"definition": definition},
        load_error("DUPLICATE_NAME"),
        covers={"invariant": [15],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_duplicate_member_id_is_rejected"]},
    ))

    definition = m1.make_definition()
    del definition["members"][0]["pose"]
    add(case(
        "load-member-without-pose",
        "成员必须有位姿(即使只是采样点)",
        {"definition": definition},
        load_error("MISSING_FIELD"),
        covers={"invariant": [15],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_member_without_pose_is_rejected"]},
    ))

    definition = m1.make_definition()
    definition["members"][0]["env_accept"] = ["not_declared"]
    add(case(
        "load-unknown-env-assumption",
        "成员接受了未声明的环境假设 ⇒ 装载期报错",
        {"definition": definition},
        load_error("UNKNOWN_ENV_ASSUMPTION"),
        covers={"invariant": [15],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_member_accepting_undeclared_env_assumption_is_rejected"]},
    ))

    definition = minimal_definition(members=2)
    for member in definition["members"]:
        member["vars"].pop("slot", None)
        member["vars"].update({
            "x": {"dim": "m", "value": 0.0},
            "y": {"dim": "m", "value": 0.0},
            "z": {"dim": "m", "value": 0.0},
        })
    definition["functions"] = [
        {
            "id": "fw", "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "x", "mode": "member"}],
        },
        {
            "id": "f1", "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "x", "mode": "member"}],
            "writes": [{"name": "y", "mode": "member"}],
        },
        {
            "id": "f2", "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "x", "mode": "member"}],
            "writes": [{"name": "z", "mode": "member"}],
        },
    ]
    definition["criteria"][0]["reads"] = [{"name": "y", "mode": "member"}]
    add(case(
        "load-layer-conflict",
        "同层两个行为读写集相交 ⇒ 装载期报错(层内不相交是不变量)",
        {"definition": definition},
        load_error("LAYER_CONFLICT"),
        covers={"promise": [1], "invariant": [3]},
    ))

    add(case(
        "load-all-five-sections-accepted",
        "五段(成员/函数/属性/判据/设置)齐全 ⇒ 装载通过",
        {"definition": m1.make_definition(), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {"exit_code": 0, "status": "normal", "records_count": 20},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_loader.py::LoaderTest::test_all_five_sections_are_accepted"]},
    ))

    # ===== M-1 竖切(验收口径) =====

    add(case(
        "m1-20-faces-20-records",
        "M-1 口径 1:20 个接触面 ⇒ **恰好 20 条**四槽判定记录",
        {"space_id": "m1-assembly", "definition": m1.make_definition(), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {
            "exit_code": 0, "status": "normal", "step": 1, "time": 0.1,
            "records_count": 20,
            "record_slots": ["conclusion", "dependency", "uncovered", "witness"],
            "conclusion_counts": {"成立": 20, "不成立": 0, "判不了": 0},
            "records": [
                {"key": "face_01", "conclusion": "成立",
                 "witness": {"quantity": "gap", "mode": "pair", "value": 1e-07,
                             "threshold": 0.0005, "margin": 0.0004999000000000001,
                             "margin_saturated": False, "dimension": "m", "time": 0.1},
                 "dependency": {
                     "definition": "gap_within_tolerance",
                     "extension": {"id": "asm.gap_criterion", "version": "1.0"},
                     "window": {"gap@pair": {"mode": "pair", "count": 1,
                                             "entries": [{"time": 0.1, "value": 1e-07}]}},
                 },
                 "uncovered": {
                     "boundary": {"$len": 6},
                     "unevaluated_criteria": [],
                     "unsatisfied_step_requests": [],
                     "unresolved_contact_events": [],
                 }},
                {"key": "face_20", "conclusion": "成立",
                 "witness": {"quantity": "gap", "mode": "pair", "value": 1e-07,
                             "threshold": 0.0005, "margin": 0.0004999000000000001,
                             "margin_saturated": False, "dimension": "m", "time": 0.1}},
            ],
            "summary": {"status": "normal",
                        "conclusion_counts": {"成立": 20, "不成立": 0, "判不了": 0}},
        },
        covers={"acceptance": ["M-1/1"], "promise": [3, 7], "invariant": [6, 7, 8],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_twenty_faces_give_exactly_twenty_records",
                               "tests/test_m1.py::M1VerticalSliceTest::test_every_record_has_exactly_four_slots"]},
    ))

    add(case(
        "m1-bad-face-only-one-record",
        "M-1 口径 2:1 个面超差 ⇒ **只有那 1 条**不成立,其余 19 条不受影响",
        {"space_id": "m1-assembly", "definition": m1.make_definition(bad_face=7), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {
            "exit_code": 1, "status": "normal",
            "records_count": 20,
            "conclusion_counts": {"成立": 19, "不成立": 1, "判不了": 0},
            "records": [
                {"key": "face_07", "conclusion": "不成立",
                 "witness": {"quantity": "gap", "value": 0.0020001, "threshold": 0.0005,
                             "margin": -0.0015000999999999999, "margin_saturated": False}},
                {"key": "face_06", "conclusion": "成立"},
                {"key": "face_08", "conclusion": "成立"},
            ],
        },
        covers={"acceptance": ["M-1/2"], "promise": [3], "invariant": [7],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_one_bad_face_only_affects_one_record"]},
    ))

    add(case(
        "m1-two-faces-only-one-clamped",
        "M-1 口径 2':两个抓取只夹住一个 ⇒ **另一个必须不成立**(C2-B5 的防回归)",
        {"space_id": "m1-assembly", "definition": m1.make_definition(faces=2, bad_face=2), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {
            "exit_code": 1, "status": "normal", "records_count": 2,
            "records": [
                {"key": "face_01", "conclusion": "成立"},
                {"key": "face_02", "conclusion": "不成立"},
            ],
        },
        covers={"acceptance": ["M-1/2"], "promise": [3],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_two_grips_clamping_only_one_makes_the_other_fail"]},
    ))

    add(case(
        "m1-aggregating-criterion-rejected",
        "M-1 口径 3:判据把 20 个面压成一个数 ⇒ **必须被拒**(C2-B5 的老坑)",
        {"space_id": "m1-assembly", "definition": m1.make_definition(aggregate_criterion=True), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {
            "exit_code": 2, "status": "invalid", "records_count": 20,
            "conclusion_counts": {"成立": 1, "不成立": 0, "判不了": 19},
            "failure_codes": ["CROSS_TARGET_READ"],
            "records": [
                {"key": "face_01", "conclusion": "成立"},
                {"key": "face_20", "conclusion": "判不了"},
            ],
        },
        covers={"acceptance": ["M-1/3"], "promise": [2, 3], "invariant": [7],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_aggregating_criterion_is_rejected"]},
    ))

    add(case(
        "m1-budget-exhausted-unknown",
        "M-1 口径 4:预算耗尽 ⇒ 结论 = **判不了**、退出码与『不成立』**不同**",
        {"space_id": "m1-assembly", "definition": m1.make_definition(max_steps=1), "steps": 2,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {
            "exit_code": 3, "status": "budget", "records_count": 20,
            "conclusion_counts": {"成立": 0, "不成立": 0, "判不了": 20},
            "summary": {"failure_classes": {"resource/BUDGET_STEPS": 1}},
            "event_kinds": {"$contains": ["truncation"]},
        },
        covers={"acceptance": ["M-1/4"], "promise": [5], "invariant": [14],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_budget_exhaustion_gives_unknown_not_failure"]},
    ))

    add(case(
        "m1-two-runs-same-execution-order",
        "M-1 口径 6:两次跑同一份定义 ⇒ 执行顺序逐项相同(顺序可复核)",
        {"space_id": "m1-assembly", "definition": m1.make_definition(), "steps": 1,
         "probes": ["step_plan"]},
        {
            "exit_code": 0, "status": "normal",
            "execution_order_functions": ["seat_shift", "preload", "contact_eval", "friction"],
            "execution_order_length": 1000,
        },
        repeat=2,
        covers={"acceptance": ["M-1/6"], "invariant": [15],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_two_runs_have_the_same_execution_order",
                               "tests/test_step.py::StepTest::test_execution_order_is_stable_across_runs"]},
    ))

    add(case(
        "m1-execution-order-follows-dependency",
        "M-1 口径 6':执行顺序由读写集决定(写者在前),不是按声明顺序",
        {"space_id": "m1-assembly", "definition": m1.make_definition(), "steps": 1,
         "probes": ["graph"]},
        {
            "exit_code": 0,
            "execution_order_functions": ["seat_shift", "preload", "contact_eval", "friction"],
            "probes": {"graph": {"order": ["seat_shift", "preload", "contact_eval", "friction"]}},
        },
        covers={"promise": [1], "invariant": [15],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_execution_order_follows_the_dependency_chain"]},
    ))

    add(case(
        "m1-two-criteria-record-count",
        "记录条数 = 判据数 × 作用对象数(聚合归调用方)",
        {"space_id": "m1-assembly", "definition": m1.make_definition(extra_criterion=True), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {"exit_code": 0, "records_count": 20},
        covers={"promise": [3], "invariant": [7, 8],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_record_count_scales_with_criteria_times_objects"]},
    ))

    add(case(
        "m1-products-events-snapshot-provenance",
        "一次运行要产出**事件流 / 快照 / 出处 / 摘要**",
        {"space_id": "m1-assembly", "definition": m1.make_definition(), "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "probes": ["state_records", "step_plan", "snapshots"]},
        {
            "exit_code": 0,
            "events_count": {"$gte": 1},
            "provenance": {
                "space_id": {"$exists": True}, "extensions": {"$exists": True},
                "params": {"$exists": True}, "seed": {"$exists": True},
                "step_sequence": {"$exists": True}, "record_policy": {"$exists": True},
                "parallel": {"$exists": True}, "hash": {"$exists": True},
                "params_hash": {"$exists": True},
            },
            "summary": {
                "conclusion_counts": {"$exists": True}, "failure_classes": {"$exists": True},
                "budget_used": {"$exists": True}, "budget_limits": {"$exists": True},
                "uncovered_count": {"$exists": True}, "next_hint": {"$exists": True},
                "status": {"$exists": True},
            },
            "probes": {"step_plan": {"$len": 1}, "snapshots": {"$len": 1}},
        },
        covers={"invariant": [16],
                "unit_tests": ["tests/test_m1.py::M1VerticalSliceTest::test_run_produces_events_snapshot_and_provenance",
                               "tests/test_m1.py::M1VerticalSliceTest::test_summary_reports_three_state_counts_and_budget"]},
    ))

    # ===== 运行期语义 =====

    definition = minimal_definition()
    definition["functions"][0]["impl"] = {"id": "conf.overreach", "version": "1.0"}
    add(case(
        "runtime-capability-undeclared-read",
        "扩展读了它没声明的量 ⇒ **拿不到**(能力式供给)",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "failure_codes": ["UNDECLARED_READ"]},
        covers={"promise": [2], "invariant": [4, 15],
                "unit_tests": ["tests/test_step.py::StepTest::test_capability_supply_blocks_undeclared_read",
                               "tests/test_falsify.py::Promise2CapabilityTest::test_extension_cannot_read_undeclared_quantity"]},
    ))

    definition = minimal_definition(members=2)
    definition["functions"][0]["impl"] = {"id": "conf.cross_target", "version": "1.0"}
    definition["functions"][0]["reads"] = [{"name": "slot", "mode": "member"}]
    add(case(
        "runtime-capability-cross-target-read",
        "扩展试图读**别的作用对象**的量 ⇒ **拿不到**",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "failure_codes": ["CROSS_TARGET_READ"]},
        covers={"promise": [2], "invariant": [4],
                "unit_tests": ["tests/test_falsify.py::Promise2CapabilityTest::test_extension_cannot_read_another_objects_quantity"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["impl"] = {"id": "conf.declared_no_write", "version": "1.0"}
    add(case(
        "runtime-write-not-performed",
        "声明写 X 却没写 ⇒ **写侧对账**报错(沉默失败不行)",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "failure_codes": ["WRITE_NOT_PERFORMED"]},
        covers={"invariant": [5],
                "unit_tests": ["tests/test_step.py::StepTest::test_write_side_reconciliation_catches_missing_write"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["impl"] = {"id": "conf.undeclared_write", "version": "1.0"}
    add(case(
        "runtime-undeclared-write",
        "写了没声明的量 ⇒ 结构化错误",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "failure_codes": ["UNDECLARED_WRITE"]},
        covers={"invariant": [5],
                "unit_tests": ["tests/test_step.py::StepTest::test_undeclared_write_is_rejected"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["impl"] = {"id": "conf.cross_target_write", "version": "1.0"}
    add(case(
        "runtime-cross-target-write",
        "写了不属于本次作用对象的量 ⇒ 结构化错误",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "failure_codes": ["CROSS_TARGET_WRITE"]},
        covers={"invariant": [5]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["impl"] = {"id": "conf.crash", "version": "1.0"}
    add(case(
        "runtime-extension-crash",
        "扩展崩溃 ⇒ **崩溃**分类(语义错误不伪装成资源失败)",
        {"definition": definition, "steps": 1},
        {"exit_code": 4, "status": "crash", "failure_codes": ["EXTENSION_ERROR"],
         "failure_categories": ["crash"]},
        covers={"promise": [5], "invariant": [15],
                "unit_tests": ["tests/test_step.py::StepTest::test_extension_crash_is_classified_as_crash",
                               "tests/test_falsify.py::Promise5ThreeStatesTest::test_extension_crash_is_crash"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["impl"] = {"id": "conf.bad_result", "version": "1.0"}
    add(case(
        "runtime-bad-extension-result",
        "扩展返回值不是对象 ⇒ 结构化错误",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "failure_codes": ["BAD_EXTENSION_RESULT"]},
        covers={"invariant": [15]},
    ))

    definition = minimal_definition()
    definition["criteria"][0]["impl"] = {"id": "conf.crash_criterion", "version": "1.0"}
    add(case(
        "runtime-criterion-error-not-process-failure",
        "判据自身崩了 ⇒ 该条判为 **判不了**、进程**正常退出**(错误是一种状态,不是结论)",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 2, "status": "invalid", "records_count": 1,
         "conclusion_counts": {"成立": 0, "不成立": 0, "判不了": 1},
         "failure_codes": ["CRITERION_ERROR"]},
        covers={"promise": [5], "invariant": [15],
                "unit_tests": ["tests/test_criteria.py::CriterionEvaluationTest::test_criterion_error_is_not_a_failure_of_the_process",
                               "tests/test_falsify.py::Promise5ThreeStatesTest::test_criterion_error_is_error"]},
    ))

    definition = minimal_definition()
    definition["criteria"][0]["impl"] = {"id": "conf.bad_criterion", "version": "1.0"}
    add(case(
        "runtime-bad-criterion-conclusion",
        "判据返回的结论不合法 ⇒ 结构化错误",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 2, "status": "invalid", "records_count": 1,
         "conclusion_counts": {"判不了": 1}, "failure_codes": ["BAD_CRITERION_RESULT"]},
        covers={"invariant": [15]},
    ))

    definition = minimal_definition()
    definition["criteria"][0]["impl"] = {"id": "conf.no_witness", "version": "1.0"}
    add(case(
        "runtime-missing-witness",
        "判据没给见证点 ⇒ 结构化错误(结论必须带证据)",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 2, "status": "invalid", "records_count": 1,
         "conclusion_counts": {"判不了": 1}, "failure_codes": ["MISSING_WITNESS"]},
        covers={"invariant": [15]},
    ))

    definition = minimal_definition()
    definition["criteria"][0]["impl"] = {"id": "conf.witness_outside", "version": "1.0"}
    add(case(
        "runtime-witness-outside-reads",
        "见证点引用读集外的量 ⇒ 结构化错误",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 2, "status": "invalid", "records_count": 1,
         "conclusion_counts": {"判不了": 1}, "failure_codes": ["WITNESS_OUTSIDE_READS"]},
        covers={"invariant": [15]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["failure_policy"] = "continue"
    definition["functions"][0]["impl"] = {"id": "conf.crash", "version": "1.0"}
    add(case(
        "runtime-failure-policy-continue",
        "失败策略 = continue ⇒ 这一步仍走完(但状态仍要能反映失败)",
        {"definition": definition, "steps": 1},
        {"exit_code": 4, "status": "crash", "step": 1},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_step.py::StepTest::test_failure_policy_continue_keeps_running"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["step_req"] = {
        "from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "要更细"}
    add(case(
        "runtime-step-request-is-upper-bound",
        "步长请求是**上限**:系统可更细、不得更粗",
        {"definition": definition, "steps": 1, "probes": ["step_plan"]},
        {"exit_code": 0,
         "probes": {"step_plan": [{"macro_step": 0.1, "substep_size": 0.01, "substeps": 10}]}},
        covers={"invariant": [10],
                "unit_tests": ["tests/test_step.py::StepTest::test_request_is_an_upper_bound_not_an_exact_value",
                               "tests/test_step.py::StepTest::test_finer_substep_is_allowed"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["step_req"] = {
        "from": 5.0, "to": 6.0, "max_step": 0.01, "reason": "区间不覆盖本步"}
    add(case(
        "runtime-step-request-refused-with-reason",
        "步长请求被拒 ⇒ **拒绝并说明原因**(不许静默降级)",
        {"definition": definition, "steps": 1, "probes": ["step_plan"]},
        {"exit_code": 0,
         "degradations_count": {"$gte": 1},
         "probes": {"step_plan": [{"refusals": {"$len": 1}}]}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_step.py::StepTest::test_refused_step_request_is_reported_with_reason"]},
    ))

    definition = minimal_definition(max_substeps=2)
    definition["functions"][0]["step_req"] = {
        "from": 0.0, "to": 1.0, "max_step": 0.001, "reason": "很细"}
    add(case(
        "runtime-substep-budget-refusal-visible",
        "细分次数超预算 ⇒ **按预算尽力而为并把拒绝写进降级**",
        {"definition": definition, "steps": 1, "probes": ["step_plan"]},
        {"exit_code": 0,
         "degradations_count": {"$gte": 1},
         "probes": {"step_plan": [{"substeps": 2}]}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_step.py::StepTest::test_substep_budget_refusal_is_visible"]},
    ))

    definition = minimal_definition()
    definition["settings"]["step_requests"] = []
    add(case(
        "runtime-missing-step-request",
        "没有覆盖当前时刻的步长请求 ⇒ 结构化错误",
        {"definition": definition, "steps": 1},
        {"exit_code": 2, "status": "invalid", "error": {"code": "NO_STEP_REQUEST"}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_step.py::StepTest::test_missing_step_request_is_an_error"]},
    ))

    add(case(
        "runtime-scope-frozen-within-step",
        "作用域**步初冻结**:步内的拓扑变化不影响本步的作用对象集合",
        {"definition": toggle_definition(), "steps": 1},
        {"exit_code": 0, "execution_order_length": 4,
         "execution_order_functions": ["toggle", "work"]},
        covers={"promise": [6], "invariant": [10],
                "unit_tests": ["tests/test_step.py::StepTest::test_scope_is_frozen_within_the_step"]},
    ))

    add(case(
        "runtime-topology-change-next-step",
        "拓扑变化**下一步**才生效(一步延迟)",
        {"definition": toggle_definition(), "steps": 2},
        {"exit_code": 0, "execution_order_length": 6},
        covers={"promise": [6], "invariant": [10],
                "unit_tests": ["tests/test_falsify.py::Promise6ScopeFreezeTest::test_topology_change_takes_effect_next_step"]},
    ))

    definition = toggle_definition()
    definition["functions"][1]["step_req"] = {
        "from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "细子步"}
    add(case(
        "runtime-substep-count-does-not-grow",
        "反复连断时步内细分次数**不得增长**(U-7 收口:终止可证)",
        {"definition": definition, "steps": 4, "probes": ["step_plan"]},
        {"exit_code": 0,
         "probes": {"step_plan": [
             {"substeps": 10}, {"substeps": 10}, {"substeps": 10}, {"substeps": 10}]}},
        covers={"promise": [6], "invariant": [10],
                "unit_tests": ["tests/test_step.py::StepTest::test_topology_change_does_not_grow_substep_count"]},
    ))

    definition = minimal_definition()
    definition["members"][0]["vars"]["slot"] = {"dim": "mm", "value": 0.5}
    definition["criteria"][0]["params"]["threshold"] = {"value": 0.001, "dim": "m"}
    add(case(
        "runtime-dimension-conversion-same-unit",
        "阈值换算到主读集的单位(m 与 mm 相容但不同单位)",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 0, "records_count": 1,
         "records": [{"key": "m0", "conclusion": "成立",
                      "witness": {"value": 1.0, "threshold": 1.0, "dimension": "mm"}}]},
        covers={"promise": [10],
                "unit_tests": ["tests/test_falsify.py::Promise10DimensionTest::test_dimension_conversion_happens_in_the_same_unit"]},
    ))

    definition = minimal_definition()
    for member in definition["members"]:
        member["vars"]["slot"] = {"dim": None, "value": 0.0}
    add(case(
        "runtime-undeclared-dimension-marked",
        "程序内的裸数字 ⇒ 证据里标成『未声明量纲』(SP-28 的另一半)",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 0, "records_count": 1,
         "records": [{"key": "m0", "witness": {"dimension": "未声明量纲"}}]},
        covers={"promise": [10],
                "unit_tests": ["tests/test_falsify.py::Promise10DimensionTest::test_bare_number_inside_the_program_is_marked"]},
    ))

    definition = m1.make_definition()
    definition["criteria"][0]["params"]["margin_cap"] = 0.0001
    add(case(
        "runtime-margin-saturated",
        "裕度**触顶**必须被标出来(H-3)",
        {"space_id": "m1-assembly", "definition": definition, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {"exit_code": 0, "records_count": 20,
         "records": [{"key": "face_01", "witness": {"margin": 0.0001,
                                                     "margin_saturated": True}}]},
        covers={"invariant": [15]},
    ))

    # ===== 接触 =====

    add(case(
        "contact-candidate-without-bounds",
        "没有自报包围信息的成员**永远进候选**(正确但慢,不能漏)",
        {"definition": pair_definition(with_bounds=False), "steps": 1, "contacts": True,
         "probes": ["contacts"]},
        {"exit_code": 0,
         "probes": {"contacts": {"candidates": 1, "pairs": {"$len": 1}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_contacts.py::ContactTest::test_member_without_bounds_is_always_a_candidate"]},
    ))

    definition = pair_definition(with_bounds=True)
    definition["members"][1]["bounds"] = {"center": [100.0, 0.0, 0.0], "radius": 0.1}
    add(case(
        "contact-self-reported-bounds-filter",
        "自报包围信息**起作用**(候选筛选是系统侧的事)",
        {"definition": definition, "steps": 1, "contacts": True, "probes": ["contacts"]},
        {"exit_code": 0,
         "probes": {"contacts": {"candidates": 0, "pairs": {"$len": 0}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_contacts.py::ContactTest::test_self_reported_bounds_filter_candidates"]},
    ))

    add(case(
        "contact-does-not-write-state",
        "求接触**不写状态**(只读、幂等)",
        {"definition": pair_definition(with_bounds=True), "steps": 1, "contacts": True,
         "probes": ["contacts"]},
        {"exit_code": 0,
         "probes": {"contacts": {"state_digest_before": {"$type": "string"},
                                 "state_digest_after": {"$type": "string"}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_contacts.py::ContactTest::test_contact_evaluation_does_not_write_state"]},
    ))

    add(case(
        "contact-returns-a-set",
        "接触返回**集合**(1:1 与 1:N 同一机制),不是布尔",
        {"definition": pair_definition(with_bounds=True), "steps": 1, "contacts": True,
         "probes": ["contacts"]},
        {"exit_code": 0,
         "probes": {"contacts": {"pairs": {"$len": 1}, "witnesses": {"$len": 1}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_contacts.py::ContactTest::test_contact_returns_a_set_not_a_boolean"]},
    ))

    definition = pair_definition(with_bounds=True)
    definition["settings"]["contact"]["impl"] = {"id": "conf.unresolved_contact", "version": "1.0"}
    add(case(
        "contact-unresolved-event-recorded",
        "未解析的接触事件**必须被记下来**(冲击未解析要写进未覆盖)",
        {"definition": definition, "steps": 1, "contacts": True, "probes": ["contacts"]},
        {"exit_code": 0,
         "probes": {"contacts": {"unresolved": {"$len": 1}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_contacts.py::ContactTest::test_unresolved_contact_event_is_recorded"]},
    ))

    definition = pair_definition(with_bounds=True)
    definition["settings"]["contact"]["reads"] = []
    add(case(
        "contact-must-declare-reads",
        "接触定义必须声明它读哪些量(能力式供给)",
        {"definition": definition, "steps": 1, "contacts": True},
        {"exit_code": 2, "status": "invalid", "error": {"code": "CONTACT_READS_EMPTY"}},
        covers={"invariant": [4],
                "unit_tests": ["tests/test_contacts.py::ContactTest::test_contact_definition_must_declare_its_reads"]},
    ))

    # ===== 状态 =====

    add(case(
        "state-sharded-by-owner",
        "状态**按归属键分片**(通信点逐量交换的前提)",
        {"definition": minimal_definition(members=2), "steps": 1,
         "probes": ["state_records", "state_shards"]},
        {"exit_code": 0,
         "probes": {"state_shards": {"member_shards": 2, "pair_shards": 0},
                    "state_records": {"$len": 2}}},
        covers={"promise": [8], "invariant": [15],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_state_is_sharded_by_ownership_key"]},
    ))

    add(case(
        "state-pair-level-in-own-shard",
        "成员对级的量**单独分片**(A1 的硬上限:关系级历史单独放)",
        {"definition": pair_definition(with_bounds=True), "steps": 1,
         "probes": ["state_records", "state_shards"]},
        {"exit_code": 0,
         "probes": {"state_shards": {"member_shards": 2, "pair_shards": 1}}},
        covers={"promise": [8],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_pair_level_quantities_live_in_their_own_shards"]},
    ))

    add(case(
        "state-records-addressable-per-quantity",
        "分片记录**按量可寻址**(逐量交换 / 对账的前提)",
        {"definition": minimal_definition(members=2), "steps": 1,
         "probes": ["state_records"]},
        {"exit_code": 0,
         "probes": {"state_records": [
             {"key": "slot@m0", "name": "slot", "mode": "member", "owner": "m0",
              "owner_kind": "member", "target_id": "m0", "value": 1.0,
              "dim": "m", "writer": None, "keep": None},
         ]}},
        covers={"promise": [8],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_records_are_addressable_per_quantity",
                               "tests/test_falsify.py::Promise8CommPointTest::test_state_is_addressable_per_quantity"]},
    ))

    add(case(
        "state-snapshot-follows-policy",
        "快照**按记录策略**来(U-4:策略必须显式必填且真的生效)",
        {"definition": minimal_definition(members=2, record_mode="full"), "steps": 1,
         "probes": ["state_records", "snapshots"]},
        {"exit_code": 0, "snapshots_count": {"$gte": 1}},
        covers={"invariant": [16],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_snapshot_follows_the_explicit_policy"]},
    ))

    add(case(
        "state-sampled-policy-schedule",
        "抽样策略**只在计划内**快照",
        {"definition": minimal_definition(members=2, record_mode="sampled"), "steps": 2,
         "probes": ["state_records", "snapshots"]},
        {"exit_code": 0, "snapshots_count": {"$gte": 1}},
        covers={"invariant": [16],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_sampled_policy_only_snapshots_on_schedule"]},
    ))

    add(case(
        "state-events-append-only",
        "事件流**只追加**(回放/续算不可靠就完了)",
        {"definition": minimal_definition(members=2), "steps": 2},
        {"exit_code": 0, "events_count": {"$gte": 1},
         "event_kinds": {"$contains": ["step_begin", "step_end"]}},
        covers={"invariant": [16],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_event_stream_is_append_only"]},
    ))

    add(case(
        "state-external-slots-not-part-of-space",
        "外部状态槽**不属于空间**(A9)",
        {"definition": minimal_definition(members=2), "steps": 1,
         "external_slots": {"rng": {"state": 7}}, "probes": ["external_slots"]},
        {"exit_code": 0,
         "probes": {"external_slots": {"rng": {"state": 7}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_external_state_slots_are_not_part_of_the_space"]},
    ))

    definition = minimal_definition()
    definition["functions"][0]["writes"] = [{"name": "limit", "mode": "member"}]
    add(case(
        "state-attribute-write-rejected",
        "属性能被写 ⇒ 扩展也不行(属性只读);装载期就挡住",
        {"definition": definition, "steps": 1},
        load_error("ATTRIBUTE_WRITE"),
        covers={"invariant": [2],
                "unit_tests": ["tests/test_state.py::StateStoreTest::test_attribute_write_is_rejected"]},
    ))

    # ===== 出处 / 承诺 9 =====

    add(case(
        "provenance-changes-with-params",
        "换参数 ⇒ 出处**必不同**(G-2)",
        {"definition": m1.make_definition(), "steps": 1,
         "variants": [{"id": "v_tight", "params": {"nominal_gap@pair:face_01": 0.0005}},
                      {"id": "v_loose", "params": {"nominal_gap@pair:face_01": 0.001}}],
         "probes": ["variant_hashes"]},
        {"exit_code": 0,
         "probes": {"variant_hashes": {"distinct_params_hashes": 2, "distinct_hashes": 2}}},
        covers={"promise": [9],
                "unit_tests": ["tests/test_falsify.py::Promise9ReproduceTest::test_provenance_changes_with_parameters"]},
    ))

    add(case(
        "provenance-stable-for-same-params",
        "同参数 ⇒ 出处**相同**(可复核)",
        {"definition": m1.make_definition(), "steps": 1,
         "variants": [{"id": "v_a", "params": {"nominal_gap@pair:face_01": 0.0005}},
                      {"id": "v_b", "params": {"nominal_gap@pair:face_01": 0.0005}}]},
        {"exit_code": 0,
         "probes": {"variant_hashes": {"distinct_params_hashes": 1, "distinct_hashes": 1}}},
        covers={"promise": [9],
                "unit_tests": ["tests/test_falsify.py::Promise9ReproduceTest::test_provenance_is_stable_for_the_same_parameters"]},
    ))

    # ===== 依赖图 / 承诺 1 =====

    add(case(
        "graph-same-layer-disjoint-read-write-sets",
        "承诺 1(前提):**同层**两个行为读写集不相交 ⇒ 同层可并行",
        {"definition": m1.make_definition(), "steps": 1,
         "probes": ["graph", "graph_conflicts"]},
        {"exit_code": 0,
         "probes": {"graph": {"layers": [["seat_shift"], ["preload"], ["contact_eval"], ["friction"]],
                              "order": ["seat_shift", "preload", "contact_eval", "friction"]}}},
        covers={"promise": [1], "invariant": [3],
                "unit_tests": ["tests/test_falsify.py::Promise1NoRaceTest::test_same_layer_behaviours_have_disjoint_read_write_sets",
                               "tests/test_graph.py::GraphTest::test_layer_functions_have_disjoint_read_write_sets"]},
    ))

    add(case(
        "graph-conflicting-pairs-reported",
        "冲突对**算得出来**(M3 切分器的依据)",
        {"definition": m1.make_definition(), "steps": 1,
         "probes": ["graph_conflicts"]},
        {"exit_code": 0,
         "probes": {"graph_conflicts": {"$len": 3}}},
        covers={"promise": [1],
                "unit_tests": ["tests/test_graph.py::GraphTest::test_conflicting_pairs_are_reported_for_the_splitter"]},
    ))

    add(case(
        "graph-mode-level-survives-pair-instances",
        "承诺 1(前提):依赖图建在**模式**上 ⇒ 重连不产生新边(A19)",
        {"definition": m1.make_definition(), "steps": 1, "probes": ["graph"]},
        {"exit_code": 0,
         "probes": {"graph": {"edges": {"seat_shift": ["preload"],
                                        "preload": ["contact_eval"],
                                        "contact_eval": ["friction"],
                                        "friction": []}}}},
        covers={"promise": [1], "invariant": [3],
                "unit_tests": ["tests/test_graph.py::GraphTest::test_mode_level_graph_survives_pair_instances"]},
    ))

    # ===== 排他资源标签 / 承诺 7 =====

    definition = m1.make_definition()
    definition["functions"][3]["res"] = "file:shared"
    add(case(
        "promise-exclusive-resource-label-accepted",
        "承诺 7(部分):排他资源标签**能被装载**、能进记录、**不带锁语义**",
        {"definition": definition, "steps": 1, "probes": ["res_labels"]},
        {"exit_code": 0,
         "probes": {"res_labels": {"friction": "file:shared", "preload": None}}},
        covers={"promise": [7],
                "unit_tests": ["tests/test_falsify.py::Promise7ExclusiveResourceTest::test_label_is_accepted_and_recorded",
                               "tests/test_falsify.py::Promise7ExclusiveResourceTest::test_label_carries_no_lock_semantics"]},
    ))

    # ===== 装载期扩展 =====

    definition = minimal_definition()
    definition["settings"]["load_time"] = [
        {"impl": {"id": "conf.load_time", "version": "1.0"}, "params": {}}
    ]
    add(case(
        "load-time-extension-produces-definition",
        "装载期扩展**产出定义**(成员/属性/变量初值)",
        {"definition": definition, "steps": 1, "probes": ["definition_index"]},
        {"exit_code": 0,
         "probes": {"definition_index": {"members": ["gen_box", "m0", "m1"]}}},
        covers={"invariant": [15]},
    ))

    # ===== 性能 =====

    perf_definition = m1.make_definition(faces=50)
    add(case(
        "performance-ns-per-member-step",
        "性能:每成员每步的**实测纳秒数**(预算写死在 ADR-0040,不放水)",
        {"space_id": "m1-assembly", "definition": perf_definition, "steps": 1,
         "performance": {"repeats": 5}},
        {
            "exit_code": 0, "status": "normal",
            "probes": {
                "performance": {"$type": "object"},
                "budgets": {"rust_kernel": 200.0},
            },
        },
        covers={"promise": [], "invariant": []},
    ))

    add(case(
        "performance-hot-loop-only",
        "性能:**只量子步循环**的探针(把快照/接触/事件剔掉 ⇒ 固定开销与算法成本分开报)",
        {"space_id": "m1-assembly", "definition": perf_definition, "steps": 1,
         "hot_loop": {"repeats": 5}},
        {
            "exit_code": 0, "status": "normal",
            "probes": {"hot_loop": {"$type": "object"}},
        },
        covers={"promise": [], "invariant": []},
    ))

    # ===== 应用场景(不是 M-1 专用) =====

    add(case(
        "app-bay-isolation-rotation",
        "**应用场景**:仓储货位的断电轮换 —— 内核不是 M-1 专用;"
        "同时把 A-4/A-19 顶出来(作用域**步内冻结** + 拓扑变化**一步延迟**)",
        {"space_id": "bay-rotation", "definition": bay_rotation_definition(steps=3), "steps": 3,
         "judge": {"criterion": "bay_isolated",
                   "targets": ["bay_01", "bay_02", "bay_03", "bay_04"]},
         "probes": ["state_records", "snapshots"]},
        {
            "exit_code": 0, "status": "normal",
            "time": 1.5, "step": 3,
            # 逐货位一条(不聚合)
            "records_count": 4,
            "record_slots": ["conclusion", "dependency", "uncovered", "witness"],
            "conclusion_counts": {"成立": 4, "不成立": 0, "判不了": 0},
            # 写者在前(beat 写 connected ⇒ claim 读它 ⇒ beat → claim)
            "execution_order_functions": ["beat", "claim"],
            # **作用域步内冻结 + 一步延迟**:
            #   步 0 只有 beat 进作用域(此刻 connected 还是 1 ⇒ claim 的作用域为空);
            #   步 1 步初看到步 0 的翻转 ⇒ claim 的作用域才非空;
            #   步 2 又翻转回去 ⇒ claim 的作用域再次为空。
            # ⇒ scope_enter 的个数是 1 → 2 → 1。
            "event_kinds": [
                "step_begin", "scope_enter", "step_end", "scope_exit",
                "step_begin", "scope_enter", "scope_enter", "step_end",
                "scope_exit", "scope_exit",
                "step_begin", "scope_enter", "step_end", "scope_exit",
                "judgement", "judgement", "judgement", "judgement",
            ],
            "snapshots_count": 3,
            "records": [
                {"key": "bay_01", "conclusion": "成立",
                 "witness": {"quantity": "connected", "mode": "member",
                             "value": 0.0, "threshold": 0.0, "margin": 0.0,
                             "margin_saturated": False, "time": 1.5}},
            ],
        },
        covers={"promise": [3, 6], "invariant": [7, 8, 10],
                "acceptance": ["M-1/6"]},
    ))

    add(case(
        "app-tripod-legs-on-ground",
        "**应用场景**:三脚架三条腿落地 —— **复用 M-1 的行为库**(`asm.*` 一行没改),"
        "只换**定义 JSON**;拓扑从 M-1 的**匹配**换成**星形**(地面被三条腿共用)",
        {"space_id": "tripod", "definition": tripod_definition(legs=3), "steps": 1,
         "judge": {"criterion": "foot_settled",
                   "targets": ["foot_01", "foot_02", "foot_03"]},
         "probes": ["state_records"]},
        {
            "exit_code": 0, "status": "normal",
            "records_count": 3,
            "record_slots": ["conclusion", "dependency", "uncovered", "witness"],
            "conclusion_counts": {"成立": 3, "不成立": 0, "判不了": 0},
            # 写者在前:seat_shift → preload → contact_eval → friction
            "execution_order_functions": ["seat_shift", "preload", "contact_eval", "friction"],
            "records": [
                {"key": "foot_01", "conclusion": "成立",
                 "witness": {"quantity": "gap", "mode": "pair", "value": 1e-07,
                             "threshold": 0.0005, "margin": 0.0004999000000000001,
                             "margin_saturated": False, "time": 0.1}},
                {"key": "foot_03", "conclusion": "成立",
                 "witness": {"quantity": "gap", "mode": "pair", "value": 1e-07,
                             "threshold": 0.0005, "margin": 0.0004999000000000001,
                             "margin_saturated": False, "time": 0.1}},
            ],
        },
        covers={"promise": [3], "invariant": [7, 8], "acceptance": ["M-1/1", "M-1/2"]},
    ))

    add(case(
        "app-tripod-one-bad-leg",
        "**应用场景**:三脚架里**一条**腿没坐实 ⇒ **只有那 1 条**不成立"
        "(换个领域再验一次 M-1 的验收口径 1)",
        {"space_id": "tripod", "definition": tripod_definition(legs=3, bad_leg=2), "steps": 1,
         "judge": {"criterion": "foot_settled",
                   "targets": ["foot_01", "foot_02", "foot_03"]}},
        {
            "exit_code": 1, "status": "normal",
            "records_count": 3,
            "conclusion_counts": {"成立": 2, "不成立": 1, "判不了": 0},
            "records": [
                {"key": "foot_02", "conclusion": "不成立",
                 "witness": {"quantity": "gap", "mode": "pair", "value": 0.0020001,
                             "threshold": 0.0005, "margin": -0.0015000999999999999,
                             "margin_saturated": False, "time": 0.1}},
            ],
        },
        covers={"promise": [3], "invariant": [7], "acceptance": ["M-1/2"]},
    ))

    # ===== 归属键对不上(诊断必须逐字一致) =====

    wrong_owner = minimal_definition(members=2)
    wrong_owner["members"][0]["vars"]["pair_slot"] = {
        "dim": "m", "value": 0.0, "owner": {"pair": ["m0", "m1"], "id": "p_x"},
    }
    wrong_owner["functions"] = [
        {
            "id": "pair_writer",
            "impl": {"id": "conf.setter_zero", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "pair_slot", "mode": "pair"}],
            "time_scope": "always",
        },
        {
            # 成员对作用域里写**成员级**量 ⇒ 归属键对不上
            "id": "wrong_owner",
            "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "slot", "mode": "member"}],
            "time_scope": "always",
        },
    ]
    wrong_owner["criteria"] = []
    add(case(
        "runtime-write-to-wrong-owner",
        "成员对作用域里写**成员级**量 ⇒ 归属键对不上 ⇒ 结构化错误"
        "(不是崩溃、不是静默;**错误明细也必须逐字一致**)",
        {"definition": wrong_owner, "steps": 1},
        {
            "exit_code": 2, "status": "invalid",
            "failure_codes": ["QUANTITY_NOT_OWNED"],
            "failure_categories": ["definition"],
        },
        covers={"invariant": [15]},
    ))

    # -- 补齐对照表里缺的四个用例 -------------------------------------------

    add(case(
        "judgement-does-not-write-state",
        "出判定**不写状态**(判定是纯读)",
        {"definition": minimal_definition(members=2), "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0", "m1"]},
         "probes": ["judgement_digest"]},
        {"exit_code": 0, "records_count": 2,
         "probes": {"judgement_digest": {"before": {"$type": "string"},
                                          "after": {"$type": "string"}}}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_criteria.py::CriterionEvaluationTest::test_judgement_does_not_write_state"]},
    ))

    definition = minimal_definition()
    definition["criteria"].append({
        "id": "other_ok",
        "impl": {"id": "conf.criterion", "version": "1.0"},
        "reads": [{"name": "slot", "mode": "member"}],
        "window": {"kind": "final"},
        "agg": "last",
        "params": {"threshold": {"value": 1.0, "dim": "m"}},
    })
    add(case(
        "unevaluated-criteria-listed",
        "第四槽要**列出未求值的判据**(调用方知道还剩什么没判)",
        {"definition": definition, "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["m0"]}},
        {"exit_code": 0, "records_count": 1,
         "records": [{"key": "m0", "uncovered": {"unevaluated_criteria": ["other_ok"]}}]},
        covers={"invariant": [9],
                "unit_tests": ["tests/test_criteria.py::CriterionEvaluationTest::test_unevaluated_criteria_are_listed"]},
    ))

    add(case(
        "unknown-target-structured-error",
        "判定一个**不存在**的作用对象 ⇒ 结构化错误(标识必须外部给定)",
        {"definition": minimal_definition(members=2), "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": ["no_such_target"]}},
        {"exit_code": 2, "status": "invalid", "error": {"code": "UNKNOWN_TARGET"}},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_criteria.py::CriterionEvaluationTest::test_unknown_target_is_a_structured_error"]},
    ))

    definition = minimal_definition(members=2)
    for member in definition["members"]:
        member["vars"].pop("slot", None)
        member["vars"].update({
            "y": {"dim": "m", "value": 0.0},
            "z": {"dim": "m", "value": 0.0},
        })
    definition["functions"] = [
        {
            "id": "writes_y", "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "y", "mode": "member"}],
        },
        {
            "id": "writes_z", "impl": {"id": "conf.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "z", "mode": "member"}],
        },
    ]
    definition["criteria"][0]["reads"] = [{"name": "y", "mode": "member"}]
    add(case(
        "same-layer-sorted-by-name",
        "同层的两个行为**按名字排序**⇒ 两次跑的顺序逐项相同",
        {"definition": definition, "steps": 1},
        {"exit_code": 0,
         "execution_order_functions": ["writes_y", "writes_z"]},
        covers={"invariant": [15],
                "unit_tests": ["tests/test_graph.py::GraphTest::test_same_layer_is_sorted_by_function_name"]},
    ))

    # ===== M2:装载期参数覆盖 · 批量运行 · 批量台账 =====

    three_faces = m1.make_definition(faces=3)

    add(case(
        "m2-single-variant-no-override",
        "一个变体、零覆盖 ⇒ 批量入口**不改变**单次运行的结果(回归)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_base", "params": {}}],
         "probes": ["ledger"]},
        {"exit_code": 0, "records_count": 3,
         "ledger_rows_count": 3, "ledger_unjudged_count": 0,
         "ledger_variants_count": 1,
         "ledger_conclusion_counts": {"成立": 3},
         "ledger_rows_have_conclusion_and_ref": True,
         "probes": {"ledger": {"rows": {"$len": 3}}}},
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-override-changes-conclusion",
        "两个变体、覆盖不同 ⇒ 结论**不同**(覆盖真的生效了,不是只进出处)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_base", "params": {}},
                      {"id": "v_loose", "params": {"nominal_gap@pair:face_03": 0.002}}],
         "probes": ["ledger"]},
        {"exit_code": 0,
         "ledger_rows_count": 6, "ledger_unjudged_count": 0,
         "ledger_conclusion_counts": {"成立": 5, "不成立": 1},
         "probes": {"ledger": {"rows": {"$len": 6}}}},
        covers={"invariant": [15]},
    ))

    ten_faces = m1.make_definition(faces=20)
    add(case(
        "m2-ten-variants-twenty-faces",
        "十个变体 × 二十个面 ⇒ 台账行数 = 变体数 × 作用对象数;每行有结论 + 记录引用",
        {"definition": ten_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_%02d" % index,
                       "params": {"nominal_gap@pair:face_%02d" % index: 0.002}}
                      for index in range(1, 11)],
         "probes": ["ledger"]},
        {"exit_code": 0,
         "ledger_rows_count": 200, "ledger_unjudged_count": 0,
         "ledger_variants_count": 10,
         "ledger_rows_uniform": True, "ledger_rows_have_conclusion_and_ref": True,
         "ledger_record_counts": {"v_%02d" % index: 20 for index in range(1, 11)},
         "probes": {"ledger": {"rows": {"$len": 200}}}},
        covers={"invariant": [15]},
    ))

    tight = m1.make_definition(faces=3)
    tight["settings"]["budget"] = {"max_steps": 0, "max_substeps": 100}
    add(case(
        "m2-budget-exhausted-items-are-unjudged",
        "预算耗尽 ⇒ 那些项落进 `unjudged`,**不进 conclusion**(未判到 ≠ 不成立)",
        {"definition": tight, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_base", "params": {}},
                      {"id": "v_loose", "params": {"nominal_gap@pair:face_01": 0.002}}],
         "probes": ["ledger"]},
        {"exit_code": 3, "status": "budget",
         "ledger_rows_count": 0, "ledger_unjudged_count": 6,
         "ledger_conclusion_counts": {},
         "ledger_unjudged_have_no_conclusion": True,
         "ledger_unjudged_uniform": True,
         "ledger_unjudged_keys": ["criterion", "reason", "record_ref", "target", "variant"],
         "ledger_unjudged_reasons": ["运行被截断(预算耗尽):系统没能把这次判定跑完"]},
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-ledger-stable-across-runs",
        "同一批变体跑两遍 ⇒ 台账**逐行相同**(可复核;以后并行化不动输出)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_base", "params": {}},
                      {"id": "v_loose", "params": {"nominal_gap@pair:face_02": 0.002}}],
         "probes": ["ledger"]},
        {"exit_code": 0,
         "ledger_rows_count": 6,
         "ledger_conclusion_counts": {"成立": 5, "不成立": 1}},
        covers={"invariant": [15]},
        repeat=2,
    ))

    add(case(
        "m2-override-changes-provenance",
        "换覆盖 ⇒ 出处必不同(G-2:覆盖值进出处)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_a", "params": {"nominal_gap@pair:face_01": 0.0005}},
                      {"id": "v_b", "params": {"nominal_gap@pair:face_01": 0.002}}],
         "probes": ["ledger", "variant_hashes"]},
        {"exit_code": 0,
         "ledger_distinct_params_hashes": 2, "ledger_distinct_hashes": 2,
         "probes": {"variant_hashes": {"distinct_params_hashes": 2, "distinct_hashes": 2}}},
        covers={"promise": [9], "invariant": [15]},
    ))

    definition = minimal_definition(members=2)
    definition["functions"][0]["writes"] = [{"name": "limit", "mode": "member"}]
    add(case(
        "m2-override-does-not-open-attribute-writes",
        "覆盖了属性**也不许**在运行期写它(属性只读,铁律 2)",
        {"definition": definition, "steps": 1,
         "params": {"limit@member:m0": 2.0}},
        load_error("ATTRIBUTE_WRITE"),
        covers={"invariant": [2]},
    ))

    add(case(
        "m2-ledger-has-no-aggregate-verdict",
        "台账是**索引,不是总判断** ⇒ 里面没有『存在/不存在/整体合格』这种字段",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_base", "params": {}}],
         "probes": ["ledger"]},
        {"exit_code": 0,
         "ledger_top_keys": ["budget_used", "records", "rows", "unjudged", "variants"],
         "ledger_row_keys": ["conclusion", "criterion", "record_ref", "target", "variant"]},
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-variant-id-required",
        "变体的 `id` **必须显式给**(不许自动生成:台账的行要有稳定的名字)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"params": {}}],
         "probes": ["ledger"]},
        load_error("MISSING_FIELD"),
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-override-unknown-quantity",
        "覆盖一个**不存在的量** ⇒ 装载期报错(不许静默忽略)",
        {"definition": three_faces, "steps": 1,
         "params": {"no_such_quantity@pair:face_01": 0.002}},
        load_error("OVERRIDE_UNKNOWN_QUANTITY"),
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-override-not-attribute",
        "覆盖**成员变量** ⇒ 报错(覆盖只改属性值;参数是属性)",
        {"definition": three_faces, "steps": 1,
         "params": {"gap@pair:face_01": 0.002}},
        load_error("OVERRIDE_NOT_ATTRIBUTE"),
        covers={"invariant": [2], "invariant_note": "属性只读 ⇒ 覆盖只能改属性"},
    ))

    add(case(
        "m2-top-level-params-override",
        "请求里的 `params` 也是**装载期覆盖** ⇒ 换一组参数,结论真的变",
        {"definition": three_faces, "steps": 1,
         "params": {"nominal_gap@pair:face_03": 0.002},
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"}},
        {"exit_code": 1, "records_count": 3,
         "conclusion_counts": {"成立": 2, "不成立": 1, "判不了": 0}},
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-override-bad-key",
        "覆盖键写错(缺归属模式) ⇒ 装载期报错(不许自造语法)",
        {"definition": three_faces, "steps": 1,
         "params": {"nominal_gap:face_01": 0.002}},
        load_error("OVERRIDE_BAD_KEY"),
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-override-unknown-target",
        "覆盖一个**不存在的作用对象** ⇒ 装载期报错(标识必须外部给定)",
        {"definition": three_faces, "steps": 1,
         "params": {"nominal_gap@pair:no_such_face": 0.002}},
        load_error("OVERRIDE_UNKNOWN_TARGET"),
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-override-bad-value",
        "覆盖值的类型与属性不相容 ⇒ 装载期报错",
        {"definition": three_faces, "steps": 1,
         "params": {"nominal_gap@pair:face_01": "steel"}},
        load_error("OVERRIDE_BAD_VALUE"),
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-duplicate-variant-id",
        "两个变体用了同一个 `id` ⇒ 报错(台账的行名必须唯一)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
         "variants": [{"id": "v_a", "params": {}}, {"id": "v_a", "params": {}}],
         "probes": ["ledger"]},
        load_error("DUPLICATE_NAME"),
        covers={"invariant": [15]},
    ))

    add(case(
        "m2-batch-unknown-criterion",
        "批量里的判据不存在 ⇒ 结构化错误(不许静默跳过这一批)",
        {"definition": three_faces, "steps": 1,
         "judge": {"criterion": "no_such_criterion", "targets": "all_pairs"},
         "variants": [{"id": "v_base", "params": {}}],
         "probes": ["ledger"]},
        load_error("UNKNOWN_CRITERION"),
        covers={"invariant": [15]},
    ))

    add(case(
        "runtime-bad-judge-targets",
        "不认识的 `targets` 口径 ⇒ 结构化错误(两套实现的**错误信封**逐字一致)",
        {"definition": minimal_definition(members=2), "steps": 1,
         "judge": {"criterion": "slot_ok", "targets": "no_such_scope"}},
        load_error("BAD_REQUEST"),
        covers={"invariant": [15]},
    ))

    return cases


# ---- 写盘 -------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="只生成 id 里含这个串的用例")
    args = parser.parse_args()

    os.makedirs(CASES_DIR, exist_ok=True)
    cases = build_cases()
    written = 0
    for item in cases:
        if args.only and args.only not in item["id"]:
            continue
        path = os.path.join(CASES_DIR, item["id"] + ".json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(item, handle, ensure_ascii=False, indent=2, sort_keys=False)
            handle.write("\n")
        written += 1
    print("生成 %d 个用例 → %s" % (written, CASES_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
