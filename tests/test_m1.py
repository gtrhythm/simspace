"""T2:M-1 拼接装配件竖切 —— **六条验收口径逐条有可跑的用例**。

验收口径(直接抄自 ``prompts/design/implementation-m1.md`` §3):

1. 20 个面 ⇒ **恰好 20 条判定记录**,不多不少;
2. 故意让 1 个面超差 ⇒ **只有那 1 条**"不成立",其余 19 条不受影响;
3. 判据内部把 20 个面压成"最大间隙"一个数 ⇒ **必须被拒**(C2-B5 的防回归);
4. 预算耗尽 ⇒ 运行状态 = 预算耗尽、结论 = **判不了**、**退出码与"不成立"不同**;
5. 装载期写错(未知顶层段 / 量纲不匹配 / 读写集成环)⇒ **装载期就报错**;
6. 两次跑同一份定义 ⇒ 同一对成员的执行顺序相同(稳定序)。
"""

from __future__ import annotations

import unittest

from kernel import load_space, new_run
from kernel import scenario
from kernel.errors import StructuredError
from kernel.records import CONC_HELD, CONC_NOT_HELD, CONC_UNKNOWN


def build(definition=None, registry=None):
    registry = registry or scenario.make_registry()
    space = load_space(
        definition if definition is not None else scenario.make_definition(),
        registry=registry,
        space_id="m1-assembly",
    )
    return space, new_run(space, registry=registry)


class M1VerticalSliceTest(unittest.TestCase):
    # -- 验收口径 1:20 个面 ⇒ 恰好 20 条记录 ---------------------------------

    def test_twenty_faces_give_exactly_twenty_records(self):
        """若 20 个面给出的记录数不是 20,测试失败(不多不少)。"""
        space, run = build()
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        self.assertEqual(len(records), 20)
        self.assertEqual(len({r.witness["target"] for r in records}), 20, "一个作用对象一条")
        self.assertTrue(all(r.conclusion == CONC_HELD for r in records))
        self.assertEqual(run.exit_code(), 0)

    def test_every_record_has_exactly_four_slots(self):
        """若记录不是恰好四槽,测试失败。"""
        space, run = build()
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        for record in records:
            self.assertEqual(len(record.to_slots()), 4)
            self.assertEqual(
                sorted(record.to_slots()),
                ["conclusion", "dependency", "uncovered", "witness"],
            )

    # -- 验收口径 2:1 个面超差 ⇒ 只有那 1 条不成立 ---------------------------

    def test_one_bad_face_only_affects_one_record(self):
        """若一个面超差影响了别的面,测试失败(逐对象判定:一个不达标不掩盖其余)。"""
        definition = scenario.make_definition(bad_face=7)
        space, run = build(definition)
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        self.assertEqual(len(records), 20)
        not_held = [r for r in records if r.conclusion == CONC_NOT_HELD]
        self.assertEqual(len(not_held), 1, "恰好一条不成立")
        self.assertEqual(not_held[0].witness["target"], "face_07")
        self.assertEqual(len([r for r in records if r.conclusion == CONC_HELD]), 19)
        self.assertEqual(run.exit_code(), 1, "有面不成立 ⇒ 退出码 1")

    def test_two_grips_clamping_only_one_makes_the_other_fail(self):
        """旧框架 C2-B5 的防回归:两个抓取只夹住一个 ⇒ 另一个必须 FAIL(不得 PASS)。"""
        definition = scenario.make_definition(faces=2, bad_face=2)
        space, run = build(definition)
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids(faces=2))
        conclusions = {r.witness["target"]: r.conclusion for r in records}
        self.assertEqual(conclusions["face_01"], CONC_HELD)
        self.assertEqual(
            conclusions["face_02"], CONC_NOT_HELD,
            "只夹住一个时,另一个不得给 PASS",
        )

    # -- 验收口径 3:压成一个数 ⇒ 必须被拒 -----------------------------------

    def test_aggregating_criterion_is_rejected(self):
        """若判据能把 20 个面压成一个数并给出结论,测试失败(C2-B5 的老坑)。"""
        definition = scenario.make_definition(aggregate_criterion=True)
        space, run = build(definition)
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        unknown = [r for r in records if r.conclusion == CONC_UNKNOWN]
        self.assertGreaterEqual(
            len(unknown), 19,
            "读别的面的量必须被能力式供给挡住 ⇒ 那些面判不了",
        )
        self.assertNotEqual(
            len([r for r in records if r.conclusion == CONC_HELD]), 20,
            "不得因为聚合而给出 20 条成立",
        )
        self.assertEqual(run.status, "invalid", "越权读是语义错误")
        codes = [f["code"] for f in run.failures]
        self.assertIn("CROSS_TARGET_READ", codes)
        self.assertEqual(run.exit_code(), 2)

    # -- 验收口径 4:预算耗尽 ⇒ 判不了,退出码不同 ---------------------------

    def test_budget_exhaustion_gives_unknown_not_failure(self):
        """若预算耗尽报成'不成立'或退出码与 FAIL 相同,测试失败(C2-B8)。"""
        definition = scenario.make_definition(max_steps=1)
        space, run = build(definition)
        run.advance()
        run.advance()
        self.assertEqual(run.status, "budget")
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        self.assertTrue(all(r.conclusion == CONC_UNKNOWN for r in records))
        self.assertEqual(run.exit_code(), 3)
        self.assertNotEqual(run.exit_code(), 1, "截断的退出码必须与'不成立'不同")

    # -- 验收口径 5:装载期就报错 -------------------------------------------

    def test_unknown_top_level_section_fails_at_load_time(self):
        definition = scenario.make_definition()
        definition["unknown_section"] = {"x": 1}
        with self.assertRaises(StructuredError) as ctx:
            build(definition)
        self.assertEqual(ctx.exception.code, "UNKNOWN_TOP_LEVEL_SECTION")

    def test_dimension_mismatch_fails_at_load_time(self):
        definition = scenario.make_definition()
        definition["criteria"][0]["params"]["threshold"] = {"value": 1.0, "dim": "N"}
        with self.assertRaises(StructuredError) as ctx:
            build(definition)
        self.assertEqual(ctx.exception.code, "DIMENSION_MISMATCH")

    def test_dependency_cycle_fails_at_load_time(self):
        """若读写集成环没在装载期报错,测试失败(F-3:装配环在检查期被当结构错误)。"""
        definition = scenario.make_definition()
        for member in definition["members"]:
            member["vars"].update(
                {
                    "cyc_x": {"dim": "m", "value": 0.0},
                    "cyc_y": {"dim": "m", "value": 0.0},
                }
            )
        definition["functions"].append(
            {
                "id": "cycle_a",
                "impl": {"id": "asm.contact_eval", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [{"name": "cyc_y", "mode": "member"}],
                "writes": [{"name": "cyc_x", "mode": "member"}],
            }
        )
        definition["functions"].append(
            {
                "id": "cycle_b",
                "impl": {"id": "asm.contact_eval", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [{"name": "cyc_x", "mode": "member"}],
                "writes": [{"name": "cyc_y", "mode": "member"}],
            }
        )
        with self.assertRaises(StructuredError) as ctx:
            build(definition)
        self.assertEqual(ctx.exception.code, "DEPENDENCY_CYCLE")
        self.assertEqual(ctx.exception.category, "definition", "环是语义错误,不是资源失败")

    # -- 验收口径 6:稳定序 --------------------------------------------------

    def test_two_runs_have_the_same_execution_order(self):
        """若两次跑的顺序不同,测试失败(顺序可复核)。"""
        definition = scenario.make_definition()
        space, _ = build(definition)
        first = new_run(space, registry=scenario.make_registry())
        second = new_run(space, registry=scenario.make_registry())
        first.advance()
        second.advance()
        self.assertEqual(first.execution_order, second.execution_order)
        self.assertTrue(first.execution_order)

    def test_execution_order_follows_the_dependency_chain(self):
        """若执行顺序不是'写者在前',测试失败。"""
        space, run = build()
        run.advance()
        self.assertEqual(
            space.graph.order,
            ["seat_shift", "preload", "contact_eval", "friction"],
            "拓扑序必须由读写集决定(写者在前),不是按声明顺序",
        )
        first_seen = {}
        for index, (fid, _) in enumerate(run.execution_order):
            first_seen.setdefault(fid, index)
        ordered = sorted(first_seen, key=lambda f: first_seen[f])
        self.assertEqual(
            ordered,
            ["seat_shift", "preload", "contact_eval", "friction"],
            "实际执行顺序也必须服从拓扑序",
        )

    # -- 产物 ---------------------------------------------------------------

    def test_run_produces_events_snapshot_and_provenance(self):
        """若产物缺了事件流/快照/出处,测试失败(T1.9)。"""
        space, run = build()
        run.advance()
        self.assertTrue(run.state.events)
        self.assertTrue(run.state.snapshots)
        provenance = run.provenance()
        for key in ("space_id", "extensions", "params", "seed", "step_sequence", "record_policy", "parallel"):
            self.assertIn(key, provenance)
        self.assertTrue(provenance["hash"])

    def test_summary_reports_three_state_counts_and_budget(self):
        space, run = build()
        run.advance()
        run.judge("gap_within_tolerance", scenario.face_ids())
        summary = run.summary()
        self.assertEqual(summary["conclusion_counts"][CONC_HELD], 20)
        self.assertEqual(summary["conclusion_counts"][CONC_NOT_HELD], 0)
        self.assertEqual(summary["conclusion_counts"][CONC_UNKNOWN], 0)
        self.assertIn("budget_used", summary)
        self.assertIn("next_hint", summary)
        self.assertEqual(summary["status"], "normal")

    def test_record_count_scales_with_criteria_times_objects(self):
        """若记录数不是'判据数 × 作用对象数',测试失败(聚合归调用方)。"""
        definition = scenario.make_definition(extra_criterion=True)
        space, run = build(definition)
        run.advance()
        first = run.judge("gap_within_tolerance", scenario.face_ids())
        second = run.judge("friction_within_design", scenario.face_ids())
        self.assertEqual(len(first), 20)
        self.assertEqual(len(second), 20)
        self.assertEqual(len(run.records), 40, "两条判据 × 20 个作用对象 = 40 条")


if __name__ == "__main__":
    unittest.main()
