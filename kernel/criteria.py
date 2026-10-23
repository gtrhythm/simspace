"""判定求值(A-9):逐作用对象 · 三态 · **恰好四槽**。

设计依据:``docs/design/implementation-spec.md`` §4 A-9 · ADR-0035(判定记录四槽)·
ADR-0037(逐对象判定,聚合归调用方)· ``docs/REQUIREMENTS.md`` SP-22 / SP-30。

规则:
1. **一次判定 = 一个作用对象 ⇒ 一条记录**;作用对象标识由**外部给定**且稳定(A20);
2. 判据**内部不得把多个对象压成一个数** —— 机制上做不到:
   判据的视图被绑在**它正在判定的那一个对象**上,读别的对象 ⇒ 拿不到;
3. 结论三态:成立 / 不成立 / **判不了**(未判完或失败 ⇒ 系统兜底为判不了);
4. 见证点:时刻 · 作用对象标识 · 量值 · 阈值 · 裕度(**含是否触顶**);
5. 依赖:定义 · 参数 · 扩展身份 · **实际读到的窗口**(读侧账);
6. 未覆盖:固定边界声明 + 未求值判据 + 未满足步长请求 + 未解析接触事件;
7. **不聚合、不抽样**。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from .definitions import (
    MODE_MEMBER,
    MODE_PAIR,
    CriterionDecl,
    OwnerKey,
    Space,
    quantity_text,
)
from .errors import StructuredError, definition_error
from .extensions import CallContext, WindowView
from .records import (
    CONC_HELD,
    CONC_NOT_HELD,
    CONC_UNKNOWN,
    JudgementRecord,
    make_dependency,
    make_uncovered,
    make_witness,
)
from .units import dimension_text, numeric, parse_dimension


def aggregate(values: Sequence, agg: str, params: Dict[str, Any]) -> Any:
    """按判据声明的聚合方式求一个值。**聚合只在窗口内做,不在对象间做。**"""
    numbers = [numeric(v) for v in values]
    if not numbers:
        raise definition_error("EMPTY_WINDOW", "criterion", "窗口内没有数据")
    if agg == "max":
        return max(numbers)
    if agg == "min":
        return min(numbers)
    if agg == "last":
        return numbers[-1]
    if agg == "mean":
        return sum(numbers) / len(numbers)
    if agg == "percentile":
        p = float(params.get("percentile", 95.0))
        ordered = sorted(numbers)
        if len(ordered) == 1:
            return ordered[0]
        rank = (len(ordered) - 1) * (p / 100.0)
        low = int(rank)
        high = min(low + 1, len(ordered) - 1)
        frac = rank - low
        return ordered[low] * (1.0 - frac) + ordered[high] * frac
    raise definition_error("BAD_AGG", "criterion", f"未知的聚合方式:{agg}")


def _window_entries(history: Sequence, window: Any) -> List[Tuple[float, Any]]:
    if window.kind == "final":
        return [history[-1]] if history else []
    if window.kind == "full":
        return list(history)
    if window.kind == "interval":
        lo = window.start if window.start is not None else float("-inf")
        hi = window.end if window.end is not None else float("inf")
        return [(t, v) for t, v in history if lo <= t <= hi]
    raise definition_error("BAD_WINDOW", "criterion", f"未知的窗口:{window.kind}")


def evaluate_criterion(
    space: Space,
    registry: Any,
    criterion: CriterionDecl,
    owner: OwnerKey,
    target_id: str,
    history_lookup,
    time_now: float,
    uncovered_extra: Optional[Dict[str, List[str]]] = None,
) -> Tuple[JudgementRecord, Optional[StructuredError]]:
    """对一个作用对象求值一次 ⇒ 一条判定记录。

    ``history_lookup(name, mode, owner)`` ⇒ ``[(time, value), …]``。
    返回 ``(记录, 错误)``:错误非空 ⇒ 记录是"判不了",错误是结构化的。
    """
    extra = uncovered_extra or {}
    values: Dict[Tuple[str, str], Any] = {}
    series: Dict[Tuple[str, str], List[Tuple[float, Any]]] = {}
    entries: List[Tuple[float, Any]] = []
    for qkey in criterion.reads:
        name, mode = qkey
        if mode == MODE_MEMBER and owner[0] == MODE_PAIR:
            return (
                _unknown_record(criterion, target_id, time_now, extra, "读集与作用对象类别不符"),
                definition_error(
                    "READ_MODE_MISMATCH",
                    f"criteria/{criterion.id}",
                    f"判据读的是成员级量 {quantity_text(qkey)},作用对象却是成员对",
                    suggestion="判据的读集按 (量名, 归属模式) 声明;要判成员对就读成员对级的量",
                ),
            )
        if mode == MODE_PAIR and owner[0] == MODE_MEMBER:
            return (
                _unknown_record(criterion, target_id, time_now, extra, "读集与作用对象类别不符"),
                definition_error(
                    "READ_MODE_MISMATCH",
                    f"criteria/{criterion.id}",
                    f"判据读的是成员对级量 {quantity_text(qkey)},作用对象却是成员",
                ),
            )
        history = history_lookup(name, mode, owner)
        window_entries = _window_entries(history, criterion.window)
        if not window_entries:
            return (
                _unknown_record(criterion, target_id, time_now, extra, "窗口内没有数据"),
                definition_error(
                    "EMPTY_WINDOW",
                    f"criteria/{criterion.id}",
                    f"判据的窗口 {criterion.window.kind} 内没有 {quantity_text(qkey)} 的数据",
                ),
            )
        values[qkey] = aggregate([v for _, v in window_entries], criterion.agg, criterion.params)
        series[qkey] = window_entries
        entries.extend(window_entries)

    witness_time = entries[-1][0] if entries else time_now

    # 能力式供给:视图绑在**这一个**作用对象上
    members = _members_of(space, owner)
    view = WindowView(space, criterion.reads, owner, members, values, series)

    ctx = CallContext(owner, view, witness_time, 0.0, 0.0, None, _effective_params(space, criterion))
    try:
        result = registry.get(criterion.impl).run_time(ctx)
    except StructuredError as exc:
        return (
            _unknown_record(criterion, target_id, witness_time, extra, f"判据执行失败:{exc.reason}"),
            exc,
        )
    except Exception as exc:  # 判据自身崩溃 ⇒ 该条判为 ERROR,进程正常退出
        err = definition_error(
            "CRITERION_ERROR",
            f"criteria/{criterion.id}",
            f"判据实现抛出异常:{type(exc).__name__}: {exc}",
            suggestion="判据写错是『错误』,不是『不成立』",
        )
        return (
            _unknown_record(criterion, target_id, witness_time, extra, f"判据执行失败:{exc}"),
            err,
        )

    conclusion = result.get("conclusion")
    if conclusion not in (CONC_HELD, CONC_NOT_HELD, CONC_UNKNOWN):
        err = definition_error(
            "BAD_CRITERION_RESULT",
            f"criteria/{criterion.id}",
            f"判据返回的结论不合法:{conclusion!r}",
            detail={"allowed": [CONC_HELD, CONC_NOT_HELD, CONC_UNKNOWN]},
        )
        return (
            _unknown_record(criterion, target_id, witness_time, extra, "判据返回的结论不合法"),
            err,
        )

    witness_raw = result.get("witness")
    if not isinstance(witness_raw, dict):
        err = definition_error(
            "MISSING_WITNESS",
            f"criteria/{criterion.id}",
            "判据没有给出见证点(结论必须带证据)",
        )
        return (
            _unknown_record(criterion, target_id, witness_time, extra, "判据没有给出见证点"),
            err,
        )
    missing = [k for k in ("quantity", "value", "threshold", "margin") if k not in witness_raw]
    if missing:
        err = definition_error(
            "INCOMPLETE_WITNESS",
            f"criteria/{criterion.id}",
            "见证点缺字段:" + ", ".join(missing),
        )
        return (
            _unknown_record(criterion, target_id, witness_time, extra, "见证点缺字段:" + ", ".join(missing)),
            err,
        )
    quantity = str(witness_raw["quantity"])
    if not any(quantity == q[0] for q in criterion.reads):
        err = definition_error(
            "WITNESS_OUTSIDE_READS",
            f"criteria/{criterion.id}",
            f"见证点引用的量 {quantity} 不在判据的读集里",
        )
        return (
            _unknown_record(criterion, target_id, witness_time, extra, "见证点引用了读集外的量"),
            err,
        )
    mode = next((m for n, m in criterion.reads if n == quantity), MODE_MEMBER)
    dim = space.dimension_of((quantity, mode))

    witness = make_witness(
        time=witness_time,
        target=target_id,
        quantity=quantity,
        mode=mode,
        value=witness_raw["value"],
        threshold=witness_raw["threshold"],
        margin=witness_raw["margin"],
        margin_saturated=bool(witness_raw.get("margin_saturated", False)),
        dimension=dimension_text(dim),
    )
    dependency = make_dependency(
        definition=criterion.id,
        parameters=criterion.params,
        extension={"id": criterion.impl.id, "version": criterion.impl.version},
        window=_window_summary(criterion, series),
    )
    uncovered = make_uncovered(
        unevaluated_criteria=extra.get("unevaluated_criteria", []),
        unsatisfied_step_requests=extra.get("unsatisfied_step_requests", []),
        unresolved_contact_events=extra.get("unresolved_contact_events", []),
    )
    return JudgementRecord(conclusion, witness, dependency, uncovered), None


def _effective_params(space: Space, criterion: CriterionDecl) -> Dict[str, Any]:
    """把阈值换算到**判据主读集的单位** —— 判据拿到的是同单位的数。

    换算是必要的:``mm`` 与 ``m`` 相容但不同单位;不换算就会拿 0.5mm 去比 0.0005m。
    """
    params = dict(criterion.params)
    threshold = params.get("threshold")
    if not isinstance(threshold, dict):
        return params
    primary = None
    for qkey in criterion.reads:
        dim = space.dimension_of(qkey)
        if dim is not None:
            primary = dim
            break
    if primary is None or not threshold.get("dim"):
        return params
    try:
        thr_dim = parse_dimension(str(threshold["dim"]))
    except Exception:
        return params
    if not thr_dim.compatible_with(primary):
        return params
    converted = dict(threshold)
    converted["value"] = thr_dim.convert(float(threshold["value"]), primary)
    converted["dim"] = primary.text
    params["threshold"] = converted
    return params


def _window_summary(
    criterion: CriterionDecl, series: Dict[Tuple[str, str], List[Tuple[float, Any]]]
) -> Dict[str, Any]:
    """第三槽里的"实际读到的窗口"(读侧账)。"""
    out: Dict[str, Any] = {}
    for (name, mode), entries in sorted(series.items()):
        out[quantity_text((name, mode))] = {
            "mode": mode,
            "entries": [{"time": t, "value": v} for t, v in entries],
            "count": len(entries),
        }
    return out


def _members_of(space: Space, owner: OwnerKey) -> List[str]:
    if owner[0] == MODE_MEMBER:
        return [owner[1]]
    return list(owner[1])


def _unknown_record(
    criterion: CriterionDecl,
    target_id: str,
    time_now: float,
    extra: Dict[str, List[str]],
    reason: str,
) -> JudgementRecord:
    """判不了时的记录(证据仍然完整)。"""
    return JudgementRecord(
        CONC_UNKNOWN,
        make_witness(
            time=time_now,
            target=target_id,
            quantity="(未判定)",
            mode="",
            value=None,
            threshold=None,
            margin=None,
            margin_saturated=False,
            dimension="未声明量纲",
        ),
        make_dependency(
            definition=criterion.id,
            parameters=criterion.params,
            extension={"id": criterion.impl.id, "version": criterion.impl.version},
            window={},
        ),
        make_uncovered(
            unevaluated_criteria=extra.get("unevaluated_criteria", []),
            unsatisfied_step_requests=extra.get("unsatisfied_step_requests", []) + [reason],
            unresolved_contact_events=extra.get("unresolved_contact_events", []),
        ),
    )
