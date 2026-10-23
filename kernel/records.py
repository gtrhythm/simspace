"""证据层产物:四槽判定记录 · 出处 · 运行级摘要。

设计依据:``docs/design/implementation-spec.md`` §3.8 / §4 A-9 / A-16 ·
``docs/design/system-anatomy.md`` §7(证据层)· ADR-0035(判定记录固定四槽)· ADR-0037(逐对象判定)。

**四槽是硬的**:``JudgementRecord`` 用 ``__slots__`` 固定四个槽位 ——
写第五个槽会直接 ``AttributeError``;``from_slots`` 遇到第五个键会报错。
这是"不許第五槽"的**机械实现**,不是靠自觉。

**第四槽只准声明"系统没做什么"**:它只有四个列表
(固定边界声明 / 未求值判据 / 未满足步长请求 / 未解析接触事件),
内容全部是"系统没做/不核验/未解析"这一类陈述。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---- 结论三态 ---------------------------------------------------------------

CONC_HELD = "成立"
CONC_NOT_HELD = "不成立"
CONC_UNKNOWN = "判不了"
CONCLUSIONS = (CONC_HELD, CONC_NOT_HELD, CONC_UNKNOWN)

# ---- 固定边界声明(来自定义,不漂移、不过期) --------------------------------

BOUNDARY_STATEMENTS: Tuple[str, ...] = (
    "系统不核验物理正确性:物理模型的正确性由外部承担",
    "系统不核验连续性与逼近误差(那是外部函数的性质)",
    "系统不为第三方几何的正确性背书,只记录它是谁写的",
    "系统不拦截程序内的裸数字:证据中量纲标为『未声明量纲』的量,其单位未在定义层声明",
    "系统不提供跨机事务性/回滚/跨机全局顺序:一致性只到通信点",
    "系统不做冲击/互补接触求解:未解析的接触事件列在本槽",
)


class RecordShapeError(ValueError):
    """判定记录的槽位不对(多一个、少一个)。"""


class JudgementRecord:
    """判定记录:**恰好四槽**。"""

    __slots__ = ("conclusion", "witness", "dependency", "uncovered")

    SLOT_NAMES = ("conclusion", "witness", "dependency", "uncovered")

    def __init__(
        self,
        conclusion: str,
        witness: Dict[str, Any],
        dependency: Dict[str, Any],
        uncovered: Dict[str, Any],
    ) -> None:
        if conclusion not in CONCLUSIONS:
            raise RecordShapeError(f"结论必须是三态之一: {conclusion!r}")
        self.conclusion = conclusion
        self.witness = dict(witness)
        self.dependency = dict(dependency)
        self.uncovered = dict(uncovered)

    # -- 形状 ---------------------------------------------------------------

    @classmethod
    def from_slots(cls, slots: Dict[str, Any]) -> "JudgementRecord":
        """从字典装配。**键必须恰好是四个槽** —— 第五个 ⇒ 报错。"""
        if not isinstance(slots, dict):
            raise RecordShapeError("判定记录必须是字典")
        given = set(slots)
        expected = set(cls.SLOT_NAMES)
        extra = sorted(given - expected)
        missing = sorted(expected - given)
        if extra:
            raise RecordShapeError(f"判定记录只许四槽,多了:{extra}")
        if missing:
            raise RecordShapeError(f"判定记录缺槽:{missing}")
        return cls(
            slots["conclusion"],
            slots["witness"],
            slots["dependency"],
            slots["uncovered"],
        )

    def to_slots(self) -> Dict[str, Any]:
        return {
            "conclusion": self.conclusion,
            "witness": dict(self.witness),
            "dependency": dict(self.dependency),
            "uncovered": dict(self.uncovered),
        }

    def slot_names(self) -> Tuple[str, ...]:
        return self.SLOT_NAMES

    # -- 便捷 ---------------------------------------------------------------

    @property
    def target_id(self) -> Optional[str]:
        return self.witness.get("target")

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"JudgementRecord({self.conclusion} @ {self.target_id})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, JudgementRecord) and other.to_slots() == self.to_slots()


def make_uncovered(
    unevaluated_criteria: Sequence[str] = (),
    unsatisfied_step_requests: Sequence[str] = (),
    unresolved_contact_events: Sequence[str] = (),
    boundary: Sequence[str] = BOUNDARY_STATEMENTS,
) -> Dict[str, Any]:
    """第四槽。**只装"系统没做什么"**。"""
    return {
        "boundary": list(boundary),
        "unevaluated_criteria": list(unevaluated_criteria),
        "unsatisfied_step_requests": list(unsatisfied_step_requests),
        "unresolved_contact_events": list(unresolved_contact_events),
    }


def make_dependency(
    definition: str,
    parameters: Dict[str, Any],
    extension: Dict[str, str],
    window: Dict[str, Any],
) -> Dict[str, Any]:
    """第三槽:定义 · 参数 · 扩展身份 · 实际读到的窗口。"""
    return {
        "definition": definition,
        "parameters": dict(parameters),
        "extension": dict(extension),
        "window": dict(window),
    }


def make_witness(
    time: float,
    target: str,
    quantity: str,
    value: Any,
    threshold: Any,
    margin: Any,
    margin_saturated: bool,
    dimension: str,
    mode: str = "",
) -> Dict[str, Any]:
    """第二槽:时刻 · 作用对象标识 · 量值 · 阈值 · 裕度(含是否触顶)。"""
    return {
        "time": time,
        "target": target,
        "quantity": quantity,
        "mode": mode,
        "value": value,
        "threshold": threshold,
        "margin": margin,
        "margin_saturated": bool(margin_saturated),
        "dimension": dimension,
    }


# ---- 出处(A13) --------------------------------------------------------------


def build_provenance(
    space_id: str,
    definition_id: str,
    extensions: Sequence[Dict[str, str]],
    params: Dict[str, Any],
    seed: Optional[int],
    step_sequence: Sequence[float],
    record_policy: Dict[str, Any],
    parallel: Dict[str, Any],
    read_ledger: Dict[str, Any],
) -> Dict[str, Any]:
    """出处:定义身份 · 扩展身份与版本 · 参数 · 种子 · 步长序列 · 记录策略 · 并行配置。

    **换参数 ⇒ 出处必不同**(G-2):参数参与哈希。

    ⚠ **哈希口径是跨语言契约**([`conformance/envelope.md`](../../conformance/envelope.md) §5.2):
    输入是**规范化 JSON**(键排序 · 无空格 · 浮点定点 17 位),**不是** ``json.dumps`` 的默认形式
    —— 默认形式带空格且浮点文本两门语言不同 ⇒ 跨语言不可比。
    Rust 侧有逐字对应的实现。
    """
    from .canonical import canonical_hash

    payload = {
        "space_id": space_id,
        "definition_id": definition_id,
        "extensions": [dict(e) for e in extensions],
        "params": params,
        "seed": seed,
        "step_sequence": list(step_sequence),
        "record_policy": dict(record_policy),
        "parallel": dict(parallel),
        "read_ledger": dict(read_ledger),
    }
    return {
        **payload,
        "hash": canonical_hash(payload),
        "params_hash": canonical_hash(params),
    }


# ---- 批量台账(A-10) -----------------------------------------------------------
#
# **台账是索引,不是总判断**(ADR-0037):它只给
# "(变体 × 作用对象) → 记录引用 + 未判到项 + 预算消耗",
# **不给**"存在/不存在/整体合格"这种跨运行的总判断 —— 那是调用方在台账上组装的事。
#
# 行的排法:**按 (变体, 作用对象) 排** ⇒ 同一批变体跑几遍都逐行一样
# ⇒ 以后改成几个一起跑,输出不用动、差分对拍不会红。

#: 未判到项的原因(固定文案 —— 两套实现逐字一致)
REASON_BUDGET = "运行被截断(预算耗尽):系统没能把这次判定跑完"
REASON_UNKNOWN = "判不了:这次判定没能给出结论(见该条记录的第四槽)"


def build_ledger(
    criterion_id: str,
    variants: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """批量台账。

    每个变体一项:``{id, params, status, exit_code, records, budget_used,
    provenance, unjudged_targets, unjudged_reason, error}``。

    输出:

    * ``variants`` —— 每个变体一条(身份 · 生效的覆盖 · 运行状态 · 计数);
    * ``rows`` —— **判到了的**(变体, 作用对象):结论 + 记录引用;
    * ``unjudged`` —— **没判到的**:单独列,**与"不成立"分开**(E-1 的命门);
    * ``budget_used`` —— 每个变体用了多少(按变体分列);
    * ``records`` —— 每个变体的判定记录(``record_ref`` 指回这里)。
    """
    variant_meta: List[Dict[str, Any]] = []
    rows: List[Dict[str, Any]] = []
    unjudged: List[Dict[str, Any]] = []
    budget_used: Dict[str, Any] = {}
    records_map: Dict[str, Any] = {}

    for variant in sorted(variants, key=lambda item: str(item.get("id"))):
        vid = str(variant.get("id"))
        records = list(variant.get("records") or [])
        records_map[vid] = records
        budget_used[vid] = dict(variant.get("budget_used") or {})
        provenance = dict(variant.get("provenance") or {})
        reason = _unjudged_reason(variant)
        judged = 0
        for index, record in enumerate(records):
            witness = record.get("witness") or {}
            target = witness.get("target")
            conclusion = record.get("conclusion")
            ref = {"variant": vid, "index": index}
            if conclusion in (CONC_HELD, CONC_NOT_HELD):
                rows.append(
                    {
                        "variant": vid,
                        "target": target,
                        "criterion": criterion_id,
                        "conclusion": conclusion,
                        "record_ref": ref,
                    }
                )
                judged += 1
            else:
                # "判不了" **不进 conclusion** —— 它落进未判到项(不许被算成"不成立")
                unjudged.append(
                    {
                        "variant": vid,
                        "target": target,
                        "criterion": criterion_id,
                        "reason": reason,
                        "record_ref": ref,
                    }
                )
        for target in variant.get("unjudged_targets") or []:
            unjudged.append(
                {
                    "variant": vid,
                    "target": target,
                    "criterion": criterion_id,
                    "reason": reason,
                    "record_ref": None,
                }
            )
        variant_meta.append(
            {
                "id": vid,
                "params": dict(variant.get("params") or {}),
                "params_hash": provenance.get("params_hash"),
                "hash": provenance.get("hash"),
                "status": variant.get("status"),
                "exit_code": variant.get("exit_code"),
                "target_count": variant.get("target_count"),
                "judged_count": judged,
                "unjudged_count": len(variant.get("unjudged_targets") or [])
                + (len(records) - judged),
            }
        )

    rows.sort(key=lambda row: (str(row["variant"]), str(row["target"])))
    unjudged.sort(key=lambda row: (str(row["variant"]), str(row["target"])))
    return {
        "variants": variant_meta,
        "rows": rows,
        "unjudged": unjudged,
        "budget_used": budget_used,
        "records": records_map,
    }


def _unjudged_reason(variant: Dict[str, Any]) -> str:
    """没判到的原因:预算耗尽 / 判据失败 / 压根没跑到。"""
    if variant.get("status") == "budget":
        return REASON_BUDGET
    error = variant.get("error")
    if isinstance(error, dict) and error.get("reason"):
        return str(error["reason"])
    return REASON_UNKNOWN


# ---- 运行级摘要(H-3 / SP-27) ------------------------------------------------


def build_summary(
    status: str,
    records: Sequence[JudgementRecord],
    failures: Sequence[Dict[str, Any]],
    budget_used: Dict[str, Any],
    budget_limits: Dict[str, Any],
    uncovered_count: int,
    degradations: Sequence[str] = (),
) -> Dict[str, Any]:
    """运行级摘要:三态计数 · 失败分类 · 预算消耗 · 未覆盖条数 · 下一步提示。"""
    counts = {c: 0 for c in CONCLUSIONS}
    per_criterion: Dict[str, Dict[str, int]] = {}
    for rec in records:
        counts[rec.conclusion] = counts.get(rec.conclusion, 0) + 1
        cid = rec.dependency.get("definition", "?")
        bucket = per_criterion.setdefault(cid, {c: 0 for c in CONCLUSIONS})
        bucket[rec.conclusion] += 1
    failure_classes: Dict[str, int] = {}
    for failure in failures:
        key = f"{failure.get('category', '?')}/{failure.get('code', '?')}"
        failure_classes[key] = failure_classes.get(key, 0) + 1
    hints: List[str] = []
    if status == "budget":
        hints.append("预算耗尽:本次结论为『判不了』;要拿到结论请放宽预算或减少步长请求")
    if counts.get(CONC_UNKNOWN):
        hints.append(f"有 {counts[CONC_UNKNOWN]} 条判不了:先看第四槽的未覆盖声明")
    if counts.get(CONC_NOT_HELD):
        hints.append(f"有 {counts[CONC_NOT_HELD]} 条不成立:按见证点定位到具体作用对象")
    if degradations:
        hints.append(f"有 {len(degradations)} 条步长请求被拒:结论强度下降,细节见未覆盖槽")
    if not hints:
        hints.append("本次运行没有降级;若要更细的结论,看第三槽的依赖与第四槽的未覆盖")
    return {
        "status": status,
        "conclusion_counts": counts,
        "conclusion_counts_by_criterion": per_criterion,
        "failures": list(failures),
        "failure_classes": failure_classes,
        "budget_used": dict(budget_used),
        "budget_limits": dict(budget_limits),
        "uncovered_count": uncovered_count,
        "degradations": list(degradations),
        "next_hint": " | ".join(hints),
    }
