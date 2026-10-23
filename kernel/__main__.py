"""命令行入口:跑一份定义,打印判定记录与运行级摘要。

用法::

    python3 -m kernel --scenario m1              # 内置的 M-1 竖切场景
    python3 -m kernel --definition def.json      # 外部定义(扩展要由调用方注册)
    python3 -m kernel --scenario m1 --json       # 机读输出
    python3 -m kernel --request req.json --envelope   # **信封契约**(与 Rust 内核同形)

`--request/--envelope` 是**内核对外的 JSON 契约**:
请求 → 内核 → 信封(`status · exit_code · time · step · records[](四槽)· summary ·
provenance · events · execution_order · probes`)。
Rust 内核用**同一份契约** ⇒ 两边可以逐字段差分对拍。
规格见 [`../../conformance/envelope.md`](../../conformance/envelope.md)。

退出码就是四态:0 成立 · 1 不成立 · 2 非法定义 · 3 预算耗尽(判不了) · 4 崩溃。
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import scenario
from .errors import StructuredError
from .extensions import Registry
from .loader import load_space
from .runtime import Run


def _load_definition(args: argparse.Namespace):
    if args.definition:
        with open(args.definition, "r", encoding="utf-8") as fh:
            definition = json.load(fh)
        registry = Registry()
    else:
        definition = scenario.make_definition(
            bad_face=args.bad_face,
            extra_criterion=args.extra_criterion,
            aggregate_criterion=args.aggregate_criterion,
        )
        registry = scenario.make_registry()
    return definition, registry


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="kernel", description="SimSpace 内核(M1 竖切)")
    parser.add_argument("--scenario", default="m1", help="内置场景(目前只有 m1)")
    parser.add_argument("--definition", help="定义文件(JSON)")
    parser.add_argument("--criterion", default="gap_within_tolerance", help="要出判定的判据 id")
    parser.add_argument("--targets", nargs="*", help="作用对象标识(缺省:场景全部面)")
    parser.add_argument("--steps", type=int, default=2, help="推进几步")
    parser.add_argument("--max-steps", type=int, help="覆盖步数预算(用于演练截断)")
    parser.add_argument("--bad-face", type=int, help="故意让第 N 个面超差")
    parser.add_argument("--extra-criterion", action="store_true", help="追加摩擦判据")
    parser.add_argument("--aggregate-criterion", action="store_true", help="用『想聚合』的反面判据")
    parser.add_argument("--json", action="store_true", help="输出机读 JSON")
    parser.add_argument("--request", help="请求文件(JSON);**信封契约**的入口")
    parser.add_argument("--envelope", action="store_true", help="输出**信封**(与 Rust 内核同形)")
    args = parser.parse_args(argv)

    if args.request:
        return _run_request(args)

    try:
        definition, registry = _load_definition(args)
        if args.max_steps is not None:
            definition["settings"]["budget"]["max_steps"] = args.max_steps
        space = load_space(definition, registry=registry, space_id="m1-assembly")
    except StructuredError as exc:
        print(
            json.dumps({"error": exc.to_dict()}, ensure_ascii=False, indent=2)
            if args.json
            else _render_error(exc)
        )
        return exc.exit_code

    run = Run(space, registry=registry)
    targets = args.targets or scenario.face_ids()
    try:
        for _ in range(max(0, args.steps)):
            result = run.advance()
            if not result.get("advanced"):
                break
        records = run.judge(args.criterion, targets)
    except StructuredError as exc:
        print(
            json.dumps({"error": exc.to_dict()}, ensure_ascii=False, indent=2)
            if args.json
            else _render_error(exc)
        )
        return exc.exit_code

    if args.json:
        print(json.dumps(
            {
                "records": [r.to_slots() for r in records],
                "summary": run.summary(),
                "provenance": run.provenance(),
                "events": run.state.events,
            },
            ensure_ascii=False,
            indent=2,
        ))
    else:
        _render_text(run, records)
    return run.exit_code()


def _run_request(args: argparse.Namespace) -> int:
    """`--request … --envelope`:跑一份请求,输出**信封**。"""
    import json

    from kernel.envelope import run_request

    with open(args.request, "r", encoding="utf-8") as fh:
        request = json.load(fh)
    envelope = run_request(request, _registry_for(request))
    if args.envelope:
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
    else:
        summary = envelope.get("summary") or {}
        print(
            "状态:%s  退出码:%s  记录:%d"
            % (
                envelope.get("status"),
                envelope.get("exit_code"),
                len(envelope.get("records") or []),
            )
        )
        print("三态计数:", summary.get("conclusion_counts"))
        print("失败分类:", summary.get("failure_classes") or "无")
    return int(envelope.get("exit_code") or 0)


def _registry_for(request):
    """请求里可以带 ``registry``(扩展模块的导入路径)—— 扩展的发现与装载归调用方。"""
    from kernel.envelope import _registry_of

    return _registry_of(request)


def _render_text(run: Run, records) -> None:
    print(f"空间:{run.space.id}  时刻:{run.time}  步:{run.step}  状态:{run.status}")
    print("-" * 78)
    for record in records:
        witness = record.witness
        print(
            f"{record.conclusion:<4} {witness.get('target'):<10} "
            f"{witness.get('quantity')}={witness.get('value')} "
            f"阈值={witness.get('threshold')} 裕度={witness.get('margin')} "
            f"(触顶={witness.get('margin_saturated')}) 单位={witness.get('dimension')}"
        )
    print("-" * 78)
    summary = run.summary()
    print("三态计数:", summary["conclusion_counts"])
    print("失败分类:", summary["failure_classes"] or "无")
    print("预算消耗:", summary["budget_used"], "上限:", summary["budget_limits"])
    print("未覆盖条数:", summary["uncovered_count"])
    print("下一步提示:", summary["next_hint"])
    print("退出码:", run.exit_code())


def _render_error(exc: StructuredError) -> str:
    return (
        f"[{exc.category}/{exc.code}] {exc.location}\n"
        f"  原因:{exc.reason}\n"
        f"  建议:{exc.suggestion or '(无)'}\n"
        f"  退出码:{exc.exit_code}"
    )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
