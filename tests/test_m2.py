"""M2:装载期参数覆盖 · 批量运行 · 批量台账。

依据:``prompts/design/implementation-m2-batch.md`` ·
``docs/design/implementation-spec.md`` A-10 / A-13 / A-20 ·
``docs/design/system-anatomy.md`` §3.6(参数覆盖发生在装载期)· ADR-0037(台账是索引)。

纪律:每条测试都写成"**若 X 不成立则测试失败**"的形式 —— 不是"跑通即过"。
"""

from __future__ import annotations

import unittest

from kernel import scenario
from kernel.envelope import run_request
from kernel.errors import StructuredError
from kernel.loader import apply_overrides, load_space, parse_override_key
from kernel.records import build_ledger

from support import minimal_definition, minimal_registry


def m1_space(registry=None):
    registry = registry or scenario.make_registry()
    return load_space(
        scenario.make_definition(faces=3), registry=registry, space_id="m1-assembly"
    )


def request(definition, **kwargs):
    body = {"definition": definition, "steps": 1}
    body.update(kwargs)
    return body


class OverrideKeyTest(unittest.TestCase):
    """覆盖键的写法:**(量名, 归属键)** —— 状态寻址唯一的说法。"""

    def test_key_is_split_into_name_mode_and_target(self):
        """若键拆不出(量名, 归属模式, 作用对象标识),测试失败。"""
        self.assertEqual(
            parse_override_key("nominal_gap@pair:face_03", "<request>/params"),
            ("nominal_gap", "pair", "face_03"),
        )

    def test_colon_is_taken_at_the_first_occurrence(self):
        """若作用对象标识里带冒号就被截断,测试失败。"""
        self.assertEqual(
            parse_override_key("gap@member:urn:face:03", "<request>/params"),
            ("gap", "member", "urn:face:03"),
        )

    def test_at_is_taken_at_the_last_occurrence(self):
        """若量名里带 @ 就被截断,测试失败。"""
        self.assertEqual(
            parse_override_key("we@ird@pair:face_01", "<request>/params"),
            ("we@ird", "pair", "face_01"),
        )

    def test_malformed_key_is_rejected(self):
        """若键缺了量名或归属模式却被放行,测试失败。"""
        for key in ["nominal_gap", "nominal_gap:face_01", "@pair:face_01", "gap@weird:face_01"]:
            with self.assertRaises(StructuredError) as ctx:
                parse_override_key(key, "<request>/params")
            self.assertEqual(ctx.exception.code, "OVERRIDE_BAD_KEY")


class LoadTimeOverrideTest(unittest.TestCase):
    """覆盖**只在装载期做**:改属性值 ⇒ 生成新的 Space;读写集不变。"""

    def test_override_changes_the_value_the_run_reads(self):
        """若覆盖后扩展读到的还是旧值,测试失败(覆盖真的生效了)。"""
        space = m1_space()
        patched = apply_overrides(space, {"nominal_gap@pair:face_03": 0.002})
        self.assertEqual(
            patched.attributes[("nominal_gap", "pair")].value_of(("pair", ("bolt_03", "plate_03"))),
            0.002,
        )
        # 原来的 Space 不许被改(覆盖生成的是**新的** Space)
        self.assertEqual(
            space.attributes[("nominal_gap", "pair")].value_of(("pair", ("bolt_03", "plate_03"))),
            0.0,
        )

    def test_override_does_not_change_the_read_write_sets(self):
        """若覆盖改动了读写集,测试失败(依赖图必须可复用)。"""
        space = m1_space()
        patched = apply_overrides(space, {"nominal_gap@pair:face_03": 0.002})
        for fn_id, fn in space.functions.items():
            other = patched.functions[fn_id]
            self.assertEqual(fn.reads, other.reads)
            self.assertEqual(fn.writes, other.writes)
        self.assertIs(patched.graph, space.graph, "依赖图必须复用,不能重建")

    def test_override_of_a_member_variable_is_rejected(self):
        """若能覆盖成员变量,测试失败(覆盖只改属性值)。"""
        space = m1_space()
        with self.assertRaises(StructuredError) as ctx:
            apply_overrides(space, {"gap@pair:face_01": 0.002})
        self.assertEqual(ctx.exception.code, "OVERRIDE_NOT_ATTRIBUTE")

    def test_override_of_an_unknown_quantity_is_rejected(self):
        """若覆盖不存在的量被静默忽略,测试失败。"""
        space = m1_space()
        with self.assertRaises(StructuredError) as ctx:
            apply_overrides(space, {"no_such_quantity@pair:face_01": 0.002})
        self.assertEqual(ctx.exception.code, "OVERRIDE_UNKNOWN_QUANTITY")

    def test_override_of_an_unknown_target_is_rejected(self):
        """若覆盖不存在的作用对象被静默忽略,测试失败。"""
        space = m1_space()
        with self.assertRaises(StructuredError) as ctx:
            apply_overrides(space, {"nominal_gap@pair:no_such_face": 0.002})
        self.assertEqual(ctx.exception.code, "OVERRIDE_UNKNOWN_TARGET")

    def test_override_value_type_must_match_the_attribute(self):
        """若给数值属性覆盖一个字符串被放行,测试失败。"""
        space = m1_space()
        with self.assertRaises(StructuredError) as ctx:
            apply_overrides(space, {"nominal_gap@pair:face_01": "steel"})
        self.assertEqual(ctx.exception.code, "OVERRIDE_BAD_VALUE")

    def test_attribute_stays_read_only_after_an_override(self):
        """若覆盖之后属性就能被写了,测试失败(属性只读)。"""
        space = m1_space()
        patched = apply_overrides(space, {"nominal_gap@pair:face_01": 0.002})
        registry = scenario.make_registry()
        from kernel import new_run

        run = new_run(patched, registry=registry)
        with self.assertRaises(StructuredError) as ctx:
            run.state.write("nominal_gap", "pair", ("pair", ("bolt_01", "plate_01")), 0.5)
        self.assertEqual(ctx.exception.code, "ATTRIBUTE_WRITE")

    def test_override_enters_the_provenance(self):
        """若换覆盖后出处不变,测试失败(G-2:覆盖值进出处)。"""
        registry = scenario.make_registry()
        definition = scenario.make_definition(faces=3)
        first = run_request(
            request(definition, params={"nominal_gap@pair:face_01": 0.0005}), registry
        )
        second = run_request(
            request(definition, params={"nominal_gap@pair:face_01": 0.002}), registry
        )
        self.assertNotEqual(
            first["provenance"]["params_hash"], second["provenance"]["params_hash"]
        )
        self.assertNotEqual(first["provenance"]["hash"], second["provenance"]["hash"])
        self.assertEqual(
            first["provenance"]["params"], {"nominal_gap@pair:face_01": 0.0005}
        )


class LedgerTest(unittest.TestCase):
    """批量台账:**索引,不是总判断**;未判到 ≠ 不成立。"""

    def ledger(self, **kwargs):
        registry = scenario.make_registry()
        definition = scenario.make_definition(faces=3)
        envelope = run_request(
            request(
                definition,
                judge={"criterion": "gap_within_tolerance", "targets": "all_pairs"},
                probes=["ledger"],
                **kwargs,
            ),
            registry,
        )
        return envelope

    def test_row_count_is_variants_times_targets(self):
        """若台账行数不是 变体数 × 作用对象数,测试失败。"""
        envelope = self.ledger(
            variants=[
                {"id": "v_a", "params": {}},
                {"id": "v_b", "params": {"nominal_gap@pair:face_02": 0.002}},
            ]
        )
        ledger = envelope["probes"]["ledger"]
        self.assertEqual(len(ledger["rows"]), 6)
        self.assertEqual(len(ledger["variants"]), 2)
        for row in ledger["rows"]:
            self.assertIn("conclusion", row)
            self.assertIsNotNone(row["record_ref"])

    def test_rows_are_sorted_by_variant_then_target(self):
        """若台账的行不是按 (变体, 作用对象) 排,测试失败。"""
        envelope = self.ledger(
            variants=[
                {"id": "v_b", "params": {}},
                {"id": "v_a", "params": {}},
            ]
        )
        ledger = envelope["probes"]["ledger"]
        keys = [(row["variant"], row["target"]) for row in ledger["rows"]]
        self.assertEqual(keys, sorted(keys))

    def test_unjudged_items_are_not_counted_as_not_held(self):
        """若预算耗尽的项被算成"不成立",测试失败(E-1 的命门)。"""
        definition = scenario.make_definition(faces=3)
        definition["settings"]["budget"] = {"max_steps": 0, "max_substeps": 100}
        registry = scenario.make_registry()
        envelope = run_request(
            request(
                definition,
                judge={"criterion": "gap_within_tolerance", "targets": "all_pairs"},
                probes=["ledger"],
                variants=[{"id": "v_a", "params": {}}],
            ),
            registry,
        )
        ledger = envelope["probes"]["ledger"]
        self.assertEqual(ledger["rows"], [])
        self.assertEqual(len(ledger["unjudged"]), 3)
        for item in ledger["unjudged"]:
            self.assertNotIn("conclusion", item)
            self.assertIn("reason", item)
        self.assertNotIn("不成立", {row.get("conclusion") for row in ledger["rows"]})

    def test_ledger_has_no_aggregate_verdict(self):
        """若台账里有"存在/不存在/整体合格"这种字段,测试失败。"""
        ledger = self.ledger(variants=[{"id": "v_a", "params": {}}])["probes"]["ledger"]
        self.assertEqual(
            sorted(ledger),
            ["budget_used", "records", "rows", "unjudged", "variants"],
        )
        forbidden = ("exists", "existence", "overall", "verdict", "aggregate", "合格", "存在")
        for key in ledger:
            for word in forbidden:
                self.assertNotIn(word, key)

    def test_ledger_is_identical_across_runs(self):
        """若同一批变体跑两遍台账不一样,测试失败(可复核)。"""
        first = self.ledger(
            variants=[
                {"id": "v_a", "params": {"nominal_gap@pair:face_01": 0.002}},
                {"id": "v_b", "params": {}},
            ]
        )["probes"]["ledger"]
        second = self.ledger(
            variants=[
                {"id": "v_a", "params": {"nominal_gap@pair:face_01": 0.002}},
                {"id": "v_b", "params": {}},
            ]
        )["probes"]["ledger"]
        self.assertEqual(first["rows"], second["rows"])
        self.assertEqual(first["unjudged"], second["unjudged"])
        self.assertEqual(
            [v["params_hash"] for v in first["variants"]],
            [v["params_hash"] for v in second["variants"]],
        )

    def test_variant_id_must_be_explicit(self):
        """若变体没有 id 也被放行,测试失败(台账的行要有稳定的名字)。"""
        registry = scenario.make_registry()
        definition = scenario.make_definition(faces=3)
        envelope = run_request(
            request(definition, variants=[{"params": {}}], probes=["ledger"]), registry
        )
        self.assertEqual(envelope["exit_code"], 2)
        self.assertEqual(envelope["error"]["code"], "MISSING_FIELD")

    def test_duplicate_variant_id_is_rejected(self):
        """若两个变体用了同一个 id 被放行,测试失败。"""
        registry = scenario.make_registry()
        definition = scenario.make_definition(faces=3)
        envelope = run_request(
            request(
                definition,
                variants=[{"id": "v_a", "params": {}}, {"id": "v_a", "params": {}}],
                probes=["ledger"],
            ),
            registry,
        )
        self.assertEqual(envelope["exit_code"], 2)
        self.assertEqual(envelope["error"]["code"], "DUPLICATE_NAME")

    def test_single_variant_matches_the_single_run(self):
        """若批量入口改变了单次运行的结果,测试失败(回归)。"""
        registry = scenario.make_registry()
        definition = scenario.make_definition(faces=3)
        single = run_request(
            request(
                definition,
                judge={"criterion": "gap_within_tolerance", "targets": "all_pairs"},
            ),
            registry,
        )
        batch = self.ledger(variants=[{"id": "v_a", "params": {}}])
        ledger = batch["probes"]["ledger"]
        self.assertEqual(len(single["records"]), 3)
        self.assertEqual(len(ledger["rows"]), 3)
        self.assertEqual(
            [row["conclusion"] for row in ledger["rows"]],
            [record["conclusion"] for record in single["records"]],
        )


class LedgerBuilderTest(unittest.TestCase):
    """台账的构造器本身(不经内核)—— 未判到项与"不成立"分开列。"""

    def test_unknown_conclusion_goes_to_unjudged(self):
        """若"判不了"进了 rows 的 conclusion,测试失败。"""
        ledger = build_ledger(
            "c",
            [
                {
                    "id": "v",
                    "status": "budget",
                    "records": [
                        {
                            "conclusion": "判不了",
                            "witness": {"target": "t1"},
                        }
                    ],
                    "unjudged_targets": [],
                    "budget_used": {},
                }
            ],
        )
        self.assertEqual(ledger["rows"], [])
        self.assertEqual(len(ledger["unjudged"]), 1)
        self.assertNotIn("conclusion", ledger["unjudged"][0])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
