#!/usr/bin/env python3
"""跑测器:语言中立的验收套件。

    python3 conformance/run.py --adapter python_ref
    python3 conformance/run.py --adapter rust_kernel
    python3 conformance/run.py --diff python_ref rust_kernel     # 差分对拍

**用例本身与语言无关**;适配器是"怎么把请求交给某个实现"。

退出码:0 = 全绿;1 = 有用例没过(或差分对拍发现语义漂移)。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from conformance.adapters import get_adapter  # noqa: E402

CASES_DIR = os.path.join(HERE, "cases")

#: 差分对拍时**允许不同**的路径(与语义无关的易变量)。
#: `*` 匹配一段(不含点)—— 台账里每个变体的 `wall_seconds` 都在这一类里。
VOLATILE_PATHS = (
    "$.summary.budget_used.wall_seconds",
    "$.probes.performance",
    "$.probes.hot_loop",
    "$.probes.ledger.budget_used.*.wall_seconds",
)

#: 错误信封的**全部**字段(常设检查:有错误信封的用例必须逐字段钉住)。
ERROR_FIELDS = ("category", "code", "location", "reason", "witness", "suggestion", "detail")


def _is_volatile(path: str) -> bool:
    for pattern in VOLATILE_PATHS:
        if "*" in pattern:
            regex = "^" + re.escape(pattern).replace(r"\*", "[^.]*") + "$"
            if re.match(regex, path):
                return True
            continue
        if path == pattern or path.startswith(pattern + "."):
            return True
    return False


def _deep_equal(left: Any, right: Any) -> bool:
    """**严格**相等(键集合也要一样)—— 错误明细的逐字段比对用它。"""
    if isinstance(left, dict) and isinstance(right, dict):
        if set(left) != set(right):
            return False
        return all(_deep_equal(left[key], right[key]) for key in left)
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            return False
        return all(_deep_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) == float(right)
    return left == right


def check_error_detail(case: Dict[str, Any], envelope: Dict[str, Any]) -> List[str]:
    """**常设检查**:有错误信封的用例 ⇒ 整个 `error` 对象必须被期望**逐字段**钉住。

    上一轮的盲区:跑测器只断言 `error.code` ⇒ 位置 / 原因 / 建议 / 细节改了也没人发现。
    """
    error = envelope.get("error")
    if error is None:
        return []
    expect = (case.get("expect") or {}).get("error")
    if not isinstance(expect, dict):
        return ["用例有错误信封,但期望里没有 `error` 对象(错误明细必须逐字段钉住)"]
    missing = [field for field in ERROR_FIELDS if field not in expect]
    if missing:
        return [
            "期望的 `error` 缺字段:%s(位置/原因/建议/细节都要钉住)" % ", ".join(missing)
        ]
    if not _deep_equal(expect, error):
        return ["错误明细与期望不一致:期望 %r,实际 %r" % (expect, error)]
    return []


# ---- 派生视图(把信封变成"可断言"的样子) ------------------------------------


def build_view(envelope: Dict[str, Any]) -> Dict[str, Any]:
    """信封 + 派生字段 ⇒ 期望要匹配的那棵树。

    派生字段都是**从信封里算出来的**(不是新的真相),目的是让期望好写:
    ``records_count`` · ``record_slots`` · ``conclusion_counts`` · ``failure_codes`` ·
    ``failure_categories`` · ``events_count`` · ``event_kinds`` ·
    ``execution_order_functions`` · ``execution_order_length`` · ``snapshots_count`` ·
    ``degradations_count``。
    """
    view = dict(envelope)
    records = envelope.get("records") or []
    view["records_count"] = len(records)
    view["records"] = [_record_view(rec) for rec in records]
    slots = set()
    uniform = True
    for rec in records:
        names = set(rec.keys())
        if slots and names != slots:
            uniform = False
        slots |= names
    view["record_slots"] = sorted(slots)
    view["record_slots_uniform"] = uniform
    counts = {"成立": 0, "不成立": 0, "判不了": 0}
    for rec in records:
        conclusion = rec.get("conclusion")
        counts[conclusion] = counts.get(conclusion, 0) + 1
    view["conclusion_counts"] = counts
    summary = envelope.get("summary") or {}
    failures = summary.get("failures") or []
    view["failure_codes"] = sorted({str(f.get("code")) for f in failures})
    view["failure_categories"] = sorted({str(f.get("category")) for f in failures})
    view["events_count"] = len(envelope.get("events") or [])
    view["event_kinds"] = [str(e.get("kind")) for e in (envelope.get("events") or [])]
    order = envelope.get("execution_order") or []
    functions: List[str] = []
    for entry in order:
        name = str(entry.get("function"))
        if name not in functions:
            functions.append(name)
    view["execution_order_functions"] = functions
    view["execution_order_length"] = len(order)
    view["degradations_count"] = len(summary.get("degradations") or [])
    probes = envelope.get("probes") or {}
    view["snapshots_count"] = len(probes.get("snapshots") or [])
    state_records = probes.get("state_records")
    if isinstance(state_records, list):
        probes = dict(probes)
        probes["state_records"] = [
            dict(rec, key="%s@%s" % (rec.get("name"), rec.get("owner")))
            for rec in state_records
        ]
        view["probes"] = probes
    _add_ledger_view(view, probes.get("ledger"))
    return view


def _add_ledger_view(view: Dict[str, Any], ledger: Any) -> None:
    """**批量台账**的派生视图(让期望好写;字段都是从台账算出来的)。

    重点是把"**不给总判断**"与"**未判到 ≠ 不成立**"**机械地**钉住:
    * `ledger_top_keys` —— 台账顶层键的集合(多了"存在/不存在"这类字段就会变);
    * `ledger_unjudged_have_no_conclusion` —— 未判到项**没有** conclusion 字段;
    * `ledger_conclusion_counts` —— 只统计**判到了的**行。
    """
    if not isinstance(ledger, dict):
        return
    rows = ledger.get("rows") or []
    unjudged = ledger.get("unjudged") or []
    variants = ledger.get("variants") or []
    view["ledger_top_keys"] = sorted(ledger.keys())
    view["ledger_rows_count"] = len(rows)
    view["ledger_unjudged_count"] = len(unjudged)
    view["ledger_variants_count"] = len(variants)
    view["ledger_variant_ids"] = [item.get("id") for item in variants]
    view["ledger_row_keys"] = sorted(rows[0].keys()) if rows else []
    view["ledger_unjudged_keys"] = sorted(unjudged[0].keys()) if unjudged else []
    view["ledger_rows_uniform"] = all(sorted(r.keys()) == view["ledger_row_keys"] for r in rows)
    view["ledger_unjudged_uniform"] = all(
        sorted(u.keys()) == view["ledger_unjudged_keys"] for u in unjudged
    )
    view["ledger_rows_have_conclusion_and_ref"] = all(
        r.get("conclusion") and r.get("record_ref") for r in rows
    )
    view["ledger_unjudged_have_no_conclusion"] = all("conclusion" not in u for u in unjudged)
    counts: Dict[str, int] = {}
    for row in rows:
        conclusion = str(row.get("conclusion"))
        counts[conclusion] = counts.get(conclusion, 0) + 1
    view["ledger_conclusion_counts"] = counts
    view["ledger_unjudged_reasons"] = sorted({str(u.get("reason")) for u in unjudged})
    records = ledger.get("records") or {}
    view["ledger_record_counts"] = {
        str(name): len(items or []) for name, items in records.items()
    }
    params_hashes = [str(item.get("params_hash")) for item in variants]
    hashes = [str(item.get("hash")) for item in variants]
    view["ledger_distinct_params_hashes"] = len(set(params_hashes))
    view["ledger_distinct_hashes"] = len(set(hashes))


def _record_view(record: Dict[str, Any]) -> Dict[str, Any]:
    witness = record.get("witness") or {}
    target = witness.get("target")
    out = dict(record)
    if target is not None:
        out["target"] = target
        out["key"] = target
    return out


# ---- 匹配器 -----------------------------------------------------------------


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left) == float(right)
    return left == right


def match(expected: Any, actual: Any, path: str = "$") -> List[str]:
    """期望 vs 实际 ⇒ 失配说明列表(空 = 匹配)。"""
    problems: List[str] = []
    _match_into(expected, actual, path, problems)
    return problems


def _match_into(expected: Any, actual: Any, path: str, problems: List[str]) -> None:
    if isinstance(expected, dict):
        if _has_directive(expected):
            _check_directives(expected, actual, path, problems)
        for key, want in expected.items():
            if key.startswith("$"):
                continue
            if not isinstance(actual, dict) or key not in actual:
                problems.append("%s.%s 缺失(实际没有这个键)" % (path, key))
                continue
            if isinstance(want, dict) and want.get("$exists") is False:
                if key in actual:
                    problems.append("%s.%s 不该存在" % (path, key))
                continue
            _match_into(want, actual[key], "%s.%s" % (path, key), problems)
        return

    if isinstance(expected, list):
        if not isinstance(actual, list):
            problems.append("%s 期望数组,实际是 %s" % (path, _type_name(actual)))
            return
        if not expected:
            if actual:
                problems.append("%s 期望空数组,实际有 %d 项" % (path, len(actual)))
            return
        keyed = all(
            isinstance(item, dict) and "key" in item for item in expected
        )
        if keyed:
            index = {}
            for position, item in enumerate(actual):
                if isinstance(item, dict) and "key" in item:
                    index.setdefault(str(item["key"]), position)
            for item in expected:
                want_key = str(item["key"])
                if want_key not in index:
                    problems.append("%s 里找不到 key=%s 的项" % (path, want_key))
                    continue
                body = {k: v for k, v in item.items() if k != "key"}
                _match_into(body, actual[index[want_key]], "%s[key=%s]" % (path, want_key), problems)
            return
        if len(expected) != len(actual):
            problems.append(
                "%s 长度不符:期望 %d,实际 %d" % (path, len(expected), len(actual))
            )
            return
        for index, item in enumerate(expected):
            _match_into(item, actual[index], "%s[%d]" % (path, index), problems)
        return

    if not _equal(expected, actual):
        problems.append("%s 值不符:期望 %r,实际 %r" % (path, expected, actual))


def _has_directive(value: Dict[str, Any]) -> bool:
    return any(key.startswith("$") for key in value)


def _check_directives(
    expected: Dict[str, Any], actual: Any, path: str, problems: List[str]
) -> None:
    if "$type" in expected:
        want = expected["$type"]
        got = _type_name(actual)
        if want != got:
            problems.append("%s 类型不符:期望 %s,实际 %s" % (path, want, got))
    if "$len" in expected:
        if not isinstance(actual, (list, str)):
            problems.append("%s 不是数组/字符串,不能测长度" % (path,))
        elif len(actual) != expected["$len"]:
            problems.append(
                "%s 长度不符:期望 %d,实际 %d" % (path, expected["$len"], len(actual))
            )
    if "$contains" in expected:
        if not isinstance(actual, list):
            problems.append("%s 不是数组,不能测包含" % (path,))
        else:
            for item in expected["$contains"]:
                if not any(_equal(item, candidate) for candidate in actual):
                    problems.append("%s 不包含 %r" % (path, item))
    if "$gte" in expected:
        if not isinstance(actual, (int, float)) or actual < expected["$gte"]:
            problems.append("%s 不满足 >= %r(实际 %r)" % (path, expected["$gte"], actual))
    if "$lte" in expected:
        if not isinstance(actual, (int, float)) or actual > expected["$lte"]:
            problems.append("%s 不满足 <= %r(实际 %r)" % (path, expected["$lte"], actual))
    if "$ne" in expected:
        if _equal(expected["$ne"], actual):
            problems.append("%s 不该等于 %r" % (path, expected["$ne"]))
    if "$matches" in expected:
        if not isinstance(actual, str) or not re.search(expected["$matches"], actual):
            problems.append("%s 不匹配正则 %r" % (path, expected["$matches"]))
    if "$any_of" in expected:
        if not any(_equal(item, actual) for item in expected["$any_of"]):
            problems.append("%s 不在候选 %r 里" % (path, expected["$any_of"]))


# ---- 差分对拍 ---------------------------------------------------------------


def diff(left: Any, right: Any, path: str = "$") -> List[str]:
    """两个信封的逐字段差异。**任何差异都是语义漂移,必须查清。**"""
    problems: List[str] = []
    if _is_volatile(path):
        return problems
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(set(left) | set(right)):
            if key not in left:
                problems.append("%s.%s 只在右边有" % (path, key))
            elif key not in right:
                problems.append("%s.%s 只在左边有" % (path, key))
            else:
                problems.extend(diff(left[key], right[key], "%s.%s" % (path, key)))
        return problems
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            problems.append("%s 长度不同:左边 %d,右边 %d" % (path, len(left), len(right)))
            return problems
        for index, (a, b) in enumerate(zip(left, right)):
            problems.extend(diff(a, b, "%s[%d]" % (path, index)))
        return problems
    if not _equal(left, right):
        problems.append("%s 值不同:左边 %r,右边 %r" % (path, left, right))
    return problems


# ---- 用例加载 ---------------------------------------------------------------


def load_cases(case_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    for name in sorted(os.listdir(CASES_DIR)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(CASES_DIR, name), "r", encoding="utf-8") as handle:
            case = json.load(handle)
        case["_file"] = name
        if case_filter and case_filter not in case["id"]:
            continue
        cases.append(case)
    return cases


# ---- 跑 ---------------------------------------------------------------------


class Outcome:
    def __init__(self, case_id: str, title: str, problems: List[str], envelope: Dict[str, Any]):
        self.case_id = case_id
        self.title = title
        self.problems = problems
        self.envelope = envelope
        #: **性能差距**(不算用例失败,但要单独报告 —— 不放水,也不装作达标)
        self.gaps: List[str] = []

    @property
    def ok(self) -> bool:
        return not self.problems


def run_case(case: Dict[str, Any], adapter: Any) -> Outcome:
    repeat = int(case.get("repeat") or 1)
    envelopes: List[Dict[str, Any]] = []
    for _ in range(max(1, repeat)):
        try:
            envelopes.append(adapter.run(case["request"]))
        except Exception:  # 适配器/实现崩了 ⇒ 用例失败(不是"跳过")
            return Outcome(
                case["id"],
                case.get("title", ""),
                ["适配器抛异常:\n" + traceback.format_exc()],
                {},
            )
    envelope = envelopes[0]
    expect = dict(case.get("expect", {}))
    if isinstance(expect.get("probes"), dict):
        expect["probes"] = {
            k: v for k, v in expect["probes"].items() if k != "budgets"
        }
    problems = match(expect, build_view(envelope))
    problems.extend(check_error_detail(case, envelope))
    for index in range(1, len(envelopes)):
        drift = diff(envelopes[0], envelopes[index])
        if drift:
            problems.append(
                "第 %d 次跑与第 1 次跑的信封不同(可复核性被破):%s"
                % (index + 1, "; ".join(drift[:5]))
            )
    return Outcome(case["id"], case.get("title", ""), problems, envelope)


def check_budgets(case: Dict[str, Any], envelope: Dict[str, Any], adapter_name: str) -> List[str]:
    """性能预算:**写死在 ADR-0040**,达不到就报差距(不放水)。

    差距**单独报告**:用例本身判"通过"(语义没问题),但差距必须**看得见**——
    报告里单列一节,而不是把目标改小。
    """
    problems: List[str] = []
    budgets = (case.get("expect", {}).get("probes", {}) or {}).get("budgets")
    if not isinstance(budgets, dict):
        return problems
    budget = budgets.get(adapter_name)
    if budget is None:
        return problems
    perf = (envelope.get("probes") or {}).get("performance") or {}
    measured = perf.get("ns_per_member_step")
    if measured is None:
        return ["性能探针缺失:测不到每成员每步的纳秒数"]
    if measured > float(budget):
        problems.append(
            "性能差距:实测 %.1f ns/成员/步 > 预算 %.1f ns/成员/步(ADR-0040 的目标不放水)"
            % (measured, float(budget))
        )
    return problems


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="SimSpace 语言中立验收套件")
    parser.add_argument("--adapter", help="跑哪个适配器(python_ref / rust_kernel)")
    parser.add_argument("--diff", nargs=2, metavar=("LEFT", "RIGHT"), help="差分对拍两个适配器")
    parser.add_argument("--case", help="只跑 id 里含这个串的用例")
    parser.add_argument("--verbose", "-v", action="store_true", help="打印失配细节")
    parser.add_argument("--json", action="store_true", help="机读报告")
    parser.add_argument("--list", action="store_true", help="只列用例")
    args = parser.parse_args(argv)

    cases = load_cases(args.case)
    if args.list:
        for case in cases:
            print("%-44s %s" % (case["id"], case.get("title", "")))
        return 0

    if args.diff:
        return _run_diff(cases, args.diff[0], args.diff[1], args.verbose, args.json)
    if not args.adapter:
        parser.error("要么给 --adapter,要么给 --diff")
    adapter = get_adapter(args.adapter)
    if not adapter.available():
        print("适配器 %s 现在不可用" % (args.adapter,), file=sys.stderr)
        return 1

    results = []
    for case in cases:
        result = run_case(case, adapter)
        result.gaps = check_budgets(case, result.envelope, args.adapter)
        results.append(result)

    failed = [r for r in results if not r.ok]
    gapped = [r for r in results if r.gaps]
    if args.json:
        print(json.dumps(
            {
                "adapter": args.adapter,
                "total": len(results),
                "failed": len(failed),
                "gaps": len(gapped),
                "cases": [
                    {"id": r.case_id, "ok": r.ok, "problems": r.problems, "gaps": r.gaps}
                    for r in results
                ],
            },
            ensure_ascii=False,
            indent=2,
        ))
    else:
        for result in results:
            mark = "PASS" if result.ok else "FAIL"
            if result.gaps:
                mark = "GAP"
            print("%-4s %-44s %s" % (mark, result.case_id, result.title))
            if not result.ok and args.verbose:
                for problem in result.problems:
                    print("      · %s" % (problem,))
        print("-" * 78)
        print("适配器 %s:%d/%d 通过" % (args.adapter, len(results) - len(failed), len(results)))
        if gapped:
            print("")
            print("⚠ **性能差距**(目标写死在 ADR-0040,不放水):")
            for result in gapped:
                for gap in result.gaps:
                    print("  · %s:%s" % (result.case_id, gap))
            print("  ⇒ 差距已记录;见 docs/design/implementation-r1.md §6 的差距分析与下一步。")
    return 1 if failed else 0


def _run_diff(
    cases: List[Dict[str, Any]],
    left_name: str,
    right_name: str,
    verbose: bool,
    as_json: bool,
) -> int:
    left = get_adapter(left_name)
    right = get_adapter(right_name)
    drifted: List[str] = []
    for case in cases:
        try:
            left_env = left.run(case["request"])
        except Exception:
            left_env = {"__error__": traceback.format_exc()}
        try:
            right_env = right.run(case["request"])
        except Exception:
            right_env = {"__error__": traceback.format_exc()}
        problems = diff(left_env, right_env)
        if problems:
            drifted.append(case["id"])
            print("DRIFT %-44s %s" % (case["id"], case.get("title", "")))
            if verbose:
                for problem in problems[:20]:
                    print("      · %s" % (problem,))
    print("-" * 78)
    print(
        "差分对拍 %s ↔ %s:%d/%d 一致"
        % (left_name, right_name, len(cases) - len(drifted), len(cases))
    )
    if drifted:
        print("语义漂移的用例:" + ", ".join(drifted))
    if as_json:
        print(json.dumps({"drifted": drifted, "total": len(cases)}, ensure_ascii=False))
    return 1 if drifted else 0


if __name__ == "__main__":
    sys.exit(main())
