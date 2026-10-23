"""T3:**证伪测试** —— ``implementation-plan.md`` §5 的 10 条设计承诺。

每条测试写成"**若 X 不成立则测试失败**"的形式(不是"跑通即过")。

================================  ==========================================
承诺                              本轮状态
================================  ==========================================
1 空间内无数据竞争                ✅ 可验(前提)· 切分器是 M3
2 能力式供给                      ✅ 可验
3 逐对象判定                      ✅ 可验
4 四槽固定                        ✅ 可验
5 三态 + 运行状态分类 + 四类退出码  ✅ 可验
6 作用域冻结 ⇒ 步内细分终止        ✅ 可验
7 排他资源标签:同标签不被切开      ⛔ **本轮验不了**(切分是 M3);只验"声明被接受且不带锁语义"
8 通信点逐量记账                  ⛔ **本轮验不了**(跨单元交换要 M3/M5);只验前提:状态按量可寻址
9 续算与复现                      ◐ 部分可验:出处随参数变(可验);续跑一致性是 M4
10 量纲只在定义层                 ✅ 可验
================================  ==========================================
"""

from __future__ import annotations

import unittest

import support

from kernel import load_space, new_run
from kernel import scenario
from kernel.errors import EXIT_CRASH, EXIT_INVALID, EXIT_NOT_HELD, EXIT_OK, EXIT_UNKNOWN
from kernel.extensions import Registry
from kernel.records import CONC_HELD, CONC_UNKNOWN


# ---- 承诺 1:空间内无数据竞争(前提可验) -------------------------------------


class Promise1NoRaceTest(unittest.TestCase):
    def test_read_write_sets_are_decidable_at_load_time(self):
        """若读写集不能装载期判定,测试失败(ADR-0038 的前提:无竞争保证的前提)。"""
        definition = support.minimal_definition()
        space = load_space(definition, registry=support.minimal_registry())
        for fid, fn in space.functions.items():
            self.assertIsInstance(fn.reads, tuple)
            self.assertIsInstance(fn.writes, tuple)

    def test_same_layer_behaviours_have_disjoint_read_write_sets(self):
        """若同层两个行为读写集相交,测试失败(同层可并行 ⇒ 无竞争)。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        self.assertEqual(space.graph.layer_violations(), [])

    def test_overlapping_functions_are_ordered_not_parallel(self):
        """若读写集重叠的两个函数没有先后关系,测试失败。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        order = space.graph.order
        self.assertLess(order.index("preload"), order.index("contact_eval"))
        conflicts = {frozenset((f1, f2)) for f1, f2, _ in space.graph.conflicting_pairs()}
        self.assertIn(frozenset(("preload", "contact_eval")), conflicts)


# ---- 承诺 2:能力式供给 -------------------------------------------------------


class Promise2CapabilityTest(unittest.TestCase):
    def test_extension_cannot_read_undeclared_quantity(self):
        """若扩展能读到没声明的量,测试失败。"""
        definition = support.minimal_definition()
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", extra_read="label"))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        self.assertIn("UNDECLARED_READ", [f["code"] for f in run.failures])

    def test_extension_cannot_read_another_objects_quantity(self):
        """若扩展能读到别的作用对象的量,测试失败。"""
        definition = support.minimal_definition(members=2)
        definition["functions"][0]["reads"] = [{"name": "slot", "mode": "member"}]
        registry = Registry()
        registry.register(
            support.ValueExtension("test.setter", value=1.0, read_slot="slot", read_member="m1")
        )
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        self.assertIn("CROSS_TARGET_READ", [f["code"] for f in run.failures])

    def test_criterion_cannot_read_another_objects_quantity(self):
        """若判据能读别的作用对象的量,测试失败(逐对象判定的机械保证)。"""
        definition = support.minimal_definition(members=2)
        definition["criteria"][0]["impl"] = {"id": "test.foreign_criterion", "version": "1.0"}
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", value=1.0))
        registry.register(support.ForeignReadCriterion(("member", "m1")))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        records = run.judge("slot_ok", ["m0"])
        self.assertEqual(records[0].conclusion, CONC_UNKNOWN)
        self.assertIn("CROSS_TARGET_READ", [f["code"] for f in run.failures])


# ---- 承诺 3:逐对象判定 -------------------------------------------------------


class Promise3PerObjectTest(unittest.TestCase):
    def test_one_object_one_record(self):
        """若记录不是'一个作用对象一条',测试失败。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        run = new_run(space, registry=scenario.make_registry())
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        self.assertEqual(len(records), 20)
        self.assertEqual(len({r.witness["target"] for r in records}), 20)

    def test_records_are_not_sampled(self):
        """若判定记录被抽样了,测试失败(逐对象事实必须完整)。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        run = new_run(space, registry=scenario.make_registry())
        run.advance()
        records = run.judge("gap_within_tolerance", scenario.face_ids())
        self.assertEqual(len(records), 20, "20 个面一条都不能少")
        self.assertEqual(len(run.records), 20)


# ---- 承诺 4:四槽固定 ---------------------------------------------------------


class Promise4FourSlotsTest(unittest.TestCase):
    def test_no_fifth_slot(self):
        """若能写第五个槽,测试失败。"""
        from kernel.records import JudgementRecord, RecordShapeError

        record = JudgementRecord(CONC_HELD, {}, {}, {})
        with self.assertRaises(AttributeError):
            record.fifth = "x"
        with self.assertRaises(RecordShapeError):
            JudgementRecord.from_slots(
                {
                    "conclusion": CONC_HELD,
                    "witness": {},
                    "dependency": {},
                    "uncovered": {},
                    "fifth": 1,
                }
            )


# ---- 承诺 5:三态 + 退出码四态 ------------------------------------------------


class Promise5ThreeStatesTest(unittest.TestCase):
    def test_truncation_is_unknown(self):
        """若截断报成 PASS 或 FAIL,测试失败。"""
        definition = support.minimal_definition(max_steps=1)
        space = load_space(definition, registry=support.minimal_registry())
        run = new_run(space, registry=support.minimal_registry())
        run.advance()
        run.advance()
        records = run.judge("slot_ok", ["m0"])
        self.assertEqual(records[0].conclusion, CONC_UNKNOWN)
        self.assertEqual(run.exit_code(), EXIT_UNKNOWN)

    def test_criterion_error_is_error(self):
        """若判据错报成 CRASH 或 FAIL,测试失败。"""
        definition = support.minimal_definition()
        definition["criteria"][0]["impl"] = {"id": "test.crash_criterion", "version": "1.0"}
        registry = support.minimal_registry()
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        run.judge("slot_ok", ["m0"])
        self.assertEqual(run.exit_code(), EXIT_INVALID)

    def test_extension_crash_is_crash(self):
        """若扩展崩溃报成 ERROR,测试失败。"""
        definition = support.minimal_definition()
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", raise_error=True))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        self.assertEqual(run.exit_code(), EXIT_CRASH)

    def test_four_exit_codes_are_distinguishable(self):
        """若四类退出码分不开,测试失败(C2-B8)。"""
        codes = {EXIT_OK, EXIT_NOT_HELD, EXIT_INVALID, EXIT_UNKNOWN, EXIT_CRASH}
        self.assertEqual(len(codes), 5, "正常/不成立/非法/判不了/崩溃必须两两不同")


# ---- 承诺 6:作用域冻结 ⇒ 步内细分终止 ----------------------------------------


class Promise6ScopeFreezeTest(unittest.TestCase):
    def _toggle(self):
        from test_step import _toggle_definition, _toggle_registry

        definition = _toggle_definition()
        log = []
        registry = _toggle_registry(log)
        space = load_space(definition, registry=registry)
        return space, new_run(space, registry=registry), log

    def test_topology_change_takes_effect_next_step(self):
        """若拓扑变化在同一步就生效,测试失败(一步延迟)。"""
        space, run, log = self._toggle()
        run.advance()
        self.assertEqual(len([e for e in log if e[1] == "test.work"]), 2)
        log.clear()
        run.advance()
        self.assertEqual(len([e for e in log if e[1] == "test.work"]), 0)

    def test_substep_count_does_not_grow_with_topology_churn(self):
        """若反复连断让步内细分次数增长,测试失败(U-7)。"""
        space, run, log = self._toggle()
        counts = [run.advance()["substeps"] for _ in range(5)]
        self.assertEqual(len(set(counts)), 1, f"细分次数必须恒定:{counts}")


# ---- 承诺 7:排他资源标签(本轮验不了"不被切开",只验声明本身) ----------------


class Promise7ExclusiveResourceTest(unittest.TestCase):
    def test_label_is_accepted_and_recorded(self):
        """若排他资源标签装不进去,测试失败。"""
        definition = scenario.make_definition()
        definition["functions"][0]["res"] = "shared_fixture_a"
        space = load_space(definition, registry=scenario.make_registry())
        self.assertEqual(space.functions["seat_shift"].res, "shared_fixture_a")

    def test_label_carries_no_lock_semantics(self):
        """若标签带来了锁语义(获取/释放/等待),测试失败(它是切分约束,不是锁)。"""
        definition = scenario.make_definition()
        definition["functions"][0]["res"] = "shared_fixture_a"
        space = load_space(definition, registry=scenario.make_registry())
        text = repr(space.functions["seat_shift"].to_dict())
        for forbidden in ("acquire", "release", "wait", "lock", "mutex"):
            self.assertNotIn(forbidden, text.lower())

    # ⛔ 本轮**验不了**:"声明了同一标签的行为不被切到不同并行单元"
    #    —— 切分器是 M3 的活;本轮只把声明与读写集守住(前提)。


# ---- 承诺 8:通信点逐量记账(本轮验不了交换本身,只验前提) -------------------


class Promise8CommPointTest(unittest.TestCase):
    def test_state_is_addressable_per_quantity(self):
        """若状态不能按量寻址,测试失败(逐量交换的前提)。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        run = new_run(space, registry=scenario.make_registry())
        run.advance()
        records = run.state.records()
        self.assertTrue(records)
        for record in records:
            self.assertIn("name", record)
            self.assertIn("owner", record)
            self.assertIn("target_id", record)

    def test_exchange_ledger_is_per_quantity(self):
        """若逐量记账不是逐量的,测试失败。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        run = new_run(space, registry=scenario.make_registry())
        run.advance()
        records = run.state.records()
        ledger = run.state.apply_records(records)
        self.assertEqual(len(ledger), len(records))
        for entry in ledger:
            self.assertIn("name", entry)
            self.assertIn("owner", entry)
            self.assertIn("target_id", entry)

    # ⛔ 本轮**验不了**:"一次跨单元交换后,事件流里能查到换了哪些量、源→目标"
    #    —— 单单元运行里没有跨单元交换;跨机是 M5。


# ---- 承诺 9:续算与复现(部分可验) -------------------------------------------


class Promise9ReproduceTest(unittest.TestCase):
    def test_provenance_changes_with_parameters(self):
        """若换参数后出处没变,测试失败(G-2)。"""
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        first = new_run(space, registry=scenario.make_registry(), params={"gap_tolerance": 0.0005})
        second = new_run(space, registry=scenario.make_registry(), params={"gap_tolerance": 0.001})
        self.assertNotEqual(first.provenance()["hash"], second.provenance()["hash"])
        self.assertNotEqual(first.provenance()["params_hash"], second.provenance()["params_hash"])

    def test_provenance_is_stable_for_the_same_parameters(self):
        space = load_space(scenario.make_definition(), registry=scenario.make_registry())
        first = new_run(space, registry=scenario.make_registry(), params={"a": 1})
        second = new_run(space, registry=scenario.make_registry(), params={"a": 1})
        self.assertEqual(first.provenance()["hash"], second.provenance()["hash"])

    # ◐ **本轮验不了**:"中断续跑与不间断跑在容差内一致" —— 续算上下文的数据已就位
    #    (state.continuation_context),但复核路径是 M4 的活。


# ---- 承诺 10:量纲只在定义层 --------------------------------------------------


class Promise10DimensionTest(unittest.TestCase):
    def test_definition_level_mismatch_fails_at_load_time(self):
        """若定义层量纲不匹配能装载,测试失败。"""
        definition = support.minimal_definition()
        definition["criteria"][0]["params"]["threshold"] = {"value": 1.0, "dim": "kg"}
        with self.assertRaises(Exception) as ctx:
            load_space(definition, registry=support.minimal_registry())
        self.assertEqual(getattr(ctx.exception, "code", None), "DIMENSION_MISMATCH")

    def test_bare_number_inside_the_program_is_marked(self):
        """若程序内的裸数字没被标成'未声明量纲',测试失败。"""
        definition = support.minimal_definition()
        for member in definition["members"]:
            member["vars"]["slot"] = {"dim": None, "value": 0.0}
        space = load_space(definition, registry=support.minimal_registry())
        run = new_run(space, registry=support.minimal_registry())
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        self.assertEqual(record.witness["dimension"], "未声明量纲")

    def test_dimension_conversion_happens_in_the_same_unit(self):
        """若阈值单位没被换算,测试失败(mm 与 m 相容但不同单位)。"""
        definition = support.minimal_definition()
        definition["criteria"][0]["params"]["threshold"] = {"value": 500.0, "dim": "mm"}
        space = load_space(definition, registry=support.minimal_registry())
        run = new_run(space, registry=support.minimal_registry())
        run.advance()
        record = run.judge("slot_ok", ["m0"])[0]
        self.assertAlmostEqual(record.witness["threshold"], 0.5, places=9)
        self.assertEqual(record.witness["dimension"], "m")


if __name__ == "__main__":
    unittest.main()
