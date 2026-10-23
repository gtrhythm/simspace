"""T1.8 / A-9:判定求值 —— 三态 · 见证点 · 依赖 · 未覆盖 · **恰好四槽**。

"能证伪"的写法:若记录能写出第五个槽、若"没判完"被报成"不成立"、
若见证点缺字段、若依赖槽没有实际读到的窗口,测试失败。
"""

from __future__ import annotations

import unittest

import support

from kernel import load_space, new_run
from kernel.errors import StructuredError
from kernel.records import (
    BOUNDARY_STATEMENTS,
    CONC_HELD,
    CONC_NOT_HELD,
    CONC_UNKNOWN,
    JudgementRecord,
    RecordShapeError,
)


class JudgementRecordShapeTest(unittest.TestCase):
    def test_record_has_exactly_four_slots(self):
        """若判定记录不是恰好四槽,测试失败(ADR-0037 的分界线)。"""
        record = JudgementRecord(CONC_HELD, {}, {}, {})
        self.assertEqual(record.slot_names(), ("conclusion", "witness", "dependency", "uncovered"))
        self.assertEqual(sorted(record.to_slots()), ["conclusion", "dependency", "uncovered", "witness"])

    def test_fifth_slot_cannot_be_written(self):
        """若能往记录里写第五个槽,测试失败。"""
        record = JudgementRecord(CONC_HELD, {}, {}, {})
        with self.assertRaises(AttributeError):
            record.summary = "顺便把 X 也记上"

    def test_fifth_slot_in_a_dict_is_rejected(self):
        """若从字典装配时能塞进第五个槽,测试失败。"""
        slots = {
            "conclusion": CONC_HELD,
            "witness": {},
            "dependency": {},
            "uncovered": {},
            "extra": "第五槽",
        }
        with self.assertRaises(RecordShapeError):
            JudgementRecord.from_slots(slots)

    def test_missing_slot_is_rejected(self):
        with self.assertRaises(RecordShapeError):
            JudgementRecord.from_slots({"conclusion": CONC_HELD, "witness": {}})

    def test_conclusion_must_be_tri_state(self):
        with self.assertRaises(RecordShapeError):
            JudgementRecord("可能成立", {}, {}, {})


class CriterionEvaluationTest(unittest.TestCase):
    def build(self, definition, registry=None):
        registry = registry or support.minimal_registry()
        space = load_space(definition, registry=registry, space_id="t")
        return space, new_run(space, registry=registry)

    def test_held_and_not_held_are_distinguishable(self):
        """若不成立被报成成立,测试失败。"""
        definition = support.minimal_definition(members=1)
        registry = support.minimal_registry(value=2.0)  # 2.0 > 阈值 1.0
        space, run = self.build(definition, registry)
        run.advance()
        records = run.judge("slot_ok", ["m0"])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].conclusion, CONC_NOT_HELD)
        self.assertEqual(run.exit_code(), 1)

    def test_unknown_is_the_third_state(self):
        """若截断后报的是'不成立'而不是'判不了',测试失败(SP-22 / C2-B8)。"""
        definition = support.minimal_definition(members=1, max_steps=1)
        space, run = self.build(definition)
        run.advance()
        run.advance()  # 预算耗尽
        self.assertEqual(run.status, "budget")
        records = run.judge("slot_ok", ["m0"])
        self.assertEqual(records[0].conclusion, CONC_UNKNOWN)
        self.assertEqual(run.exit_code(), 3, "判不了的退出码必须与'不成立'不同")

    def test_witness_has_all_fields(self):
        """若见证点缺字段,测试失败(结论必须带证据)。"""
        definition = support.minimal_definition(members=1)
        space, run = self.build(definition)
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        witness = record.witness
        for key in ("time", "target", "quantity", "value", "threshold", "margin", "margin_saturated", "dimension"):
            self.assertIn(key, witness, f"见证点缺字段:{key}")
        self.assertEqual(witness["target"], "m0")
        self.assertFalse(witness["margin_saturated"])

    def test_dependency_records_the_actual_window(self):
        """若依赖槽没有'实际读到的窗口',测试失败(读侧账)。"""
        definition = support.minimal_definition(members=1)
        space, run = self.build(definition)
        run.advance()
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        dependency = record.dependency
        self.assertEqual(dependency["definition"], "slot_ok")
        self.assertIn("threshold", dependency["parameters"])
        self.assertEqual(dependency["extension"]["id"], "test.criterion")
        window = dependency["window"]["slot@member"]
        self.assertGreaterEqual(window["count"], 1)
        self.assertIn("time", window["entries"][0])

    def test_uncovered_slot_only_says_what_system_did_not_do(self):
        """若第四槽统计了'系统查了多少',测试失败(ADR-0035 的分界线)。"""
        definition = support.minimal_definition(members=1)
        space, run = self.build(definition)
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        uncovered = record.uncovered
        self.assertEqual(
            sorted(uncovered),
            sorted(["boundary", "unevaluated_criteria", "unsatisfied_step_requests", "unresolved_contact_events"]),
        )
        self.assertEqual(list(uncovered["boundary"]), list(BOUNDARY_STATEMENTS))
        for statement in uncovered["boundary"]:
            self.assertRegex(
                statement,
                r"不|未|没有|无",
                f"边界声明必须说'系统没做什么'(要有一个否定词):{statement}",
            )

    def test_unevaluated_criteria_are_listed(self):
        definition = support.minimal_definition(members=1)
        definition["criteria"].append(
            {
                "id": "other",
                "impl": {"id": "test.criterion", "version": "1.0"},
                "reads": [{"name": "slot", "mode": "member"}],
                "window": {"kind": "final"},
                "agg": "last",
                "params": {"threshold": {"value": 1.0, "dim": "m"}},
            }
        )
        space, run = self.build(definition)
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        self.assertIn("other", record.uncovered["unevaluated_criteria"])

    def test_criterion_error_is_not_a_failure_of_the_process(self):
        """若判据写错导致进程崩了,测试失败(C2-B1:错误是一种状态,不是结论)。"""
        definition = support.minimal_definition(members=1)
        definition["criteria"][0]["impl"] = {"id": "test.crash_criterion", "version": "1.0"}
        registry = support.minimal_registry()
        space, run = self.build(definition, registry)
        run.advance()
        records = run.judge("slot_ok", ["m0"])
        self.assertEqual(records[0].conclusion, CONC_UNKNOWN)
        self.assertEqual(run.status, "invalid")
        self.assertEqual(run.exit_code(), 2, "判据错 ⇒ ERROR(2)")

    def test_record_count_equals_criteria_times_objects(self):
        """若记录条数不等于'判据调用次数 × 作用对象数',测试失败(ADR-0037)。"""
        definition = support.minimal_definition(members=3)
        space, run = self.build(definition)
        run.advance()
        records = run.judge("slot_ok", ["m0", "m1", "m2"])
        self.assertEqual(len(records), 3)
        self.assertEqual(len({r.witness["target"] for r in records}), 3, "一个作用对象一条")

    def test_undeclared_dimension_is_marked(self):
        """若裸数字的量纲没被标出来,测试失败(SP-28 的另一半)。"""
        definition = support.minimal_definition(members=1)
        definition["members"][0]["vars"]["slot"] = {"dim": None, "value": 0.0}
        definition["criteria"][0]["reads"] = [{"name": "slot", "mode": "member"}]
        space, run = self.build(definition)
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        self.assertEqual(record.witness["dimension"], "未声明量纲")

    def test_unknown_target_is_a_structured_error(self):
        definition = support.minimal_definition(members=1)
        space, run = self.build(definition)
        run.advance()
        with self.assertRaises(StructuredError) as ctx:
            run.judge("slot_ok", ["不存在的面"])
        self.assertEqual(ctx.exception.code, "UNKNOWN_TARGET")

    def test_judgement_does_not_write_state(self):
        """若判定改了状态,测试失败(判据不改状态)。"""
        definition = support.minimal_definition(members=1)
        space, run = self.build(definition)
        run.advance()
        before = run.state.records()
        run.judge("slot_ok", ["m0"])
        self.assertEqual(run.state.records(), before, "判定不得改变状态")


if __name__ == "__main__":
    unittest.main()
