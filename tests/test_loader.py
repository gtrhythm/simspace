"""T1.1 / A-1:装载期检查。

每条测试都写成**能证伪**的形式:若装载期不报错(或报错了但原因不对),测试失败。
"""

from __future__ import annotations

import unittest

import support

from kernel.errors import CATEGORY_DEFINITION, StructuredError
from kernel.loader import load_space


class LoaderTest(unittest.TestCase):
    def load(self, definition):
        return load_space(definition, registry=support.minimal_registry(), space_id="t")

    def expect_error(self, definition, code=None, category=CATEGORY_DEFINITION):
        with self.assertRaises(StructuredError) as ctx:
            self.load(definition)
        err = ctx.exception
        self.assertEqual(err.category, category, f"错误分类不对:{err.category}({err.reason})")
        if code is not None:
            self.assertEqual(err.code, code, f"错误码不对:{err.code}({err.reason})")
        return err

    # -- 未知顶层段(C2-B3 / J-13 的防回归) ---------------------------------

    def test_unknown_top_level_section_is_rejected_at_load_time(self):
        """若未知顶层段被静默忽略,测试失败。"""
        definition = support.minimal_definition()
        definition["physics"] = {"gravity": 9.8}
        err = self.expect_error(definition, "UNKNOWN_TOP_LEVEL_SECTION")
        self.assertIn("physics", err.reason)
        self.assertEqual(err.exit_code, 2, "非法定义的退出码必须是 2(ERROR)")

    def test_all_five_sections_are_accepted(self):
        """若五段里任何一段被拒,测试失败。"""
        definition = support.minimal_definition()
        definition["settings"]["env_assumptions"] = [{"id": "inertial"}]
        space = self.load(definition)
        self.assertIn("setter", space.functions)
        self.assertIn("slot_ok", space.criteria)
        self.assertEqual(len(space.members), 2)
        self.assertIn(("limit", "member"), space.attributes)
        self.assertIn(("label", "member"), space.attributes)

    # -- 命名与作用域 -------------------------------------------------------

    def test_duplicate_member_id_is_rejected(self):
        definition = support.minimal_definition()
        definition["members"].append(dict(definition["members"][0]))
        err = self.expect_error(definition, "DUPLICATE_NAME")
        self.assertIn("m0", err.reason)

    def test_member_without_pose_is_rejected(self):
        """若没有位姿也能装载,测试失败(位姿必填)。"""
        definition = support.minimal_definition()
        del definition["members"][0]["pose"]
        self.expect_error(definition, "MISSING_FIELD")

    def test_member_accepting_undeclared_env_assumption_is_rejected(self):
        definition = support.minimal_definition()
        definition["members"][0]["env_accept"] = ["nonexistent"]
        self.expect_error(definition, "UNKNOWN_ENV_ASSUMPTION")

    # -- 读集 / 写集完整性 --------------------------------------------------

    def test_reading_undeclared_quantity_is_rejected(self):
        """若读了没声明的量能装载,测试失败(读也要声明)。"""
        definition = support.minimal_definition()
        definition["functions"][0]["reads"] = [{"name": "not_declared", "mode": "member"}]
        err = self.expect_error(definition, "UNDECLARED_READ")
        self.assertIn("not_declared", err.reason)

    def test_writing_undeclared_quantity_is_rejected(self):
        definition = support.minimal_definition()
        definition["functions"][0]["writes"] = [{"name": "not_declared", "mode": "member"}]
        self.expect_error(definition, "UNDECLARED_WRITE")

    def test_writing_attribute_is_rejected(self):
        """若属性能被写,测试失败(属性只读)。"""
        definition = support.minimal_definition()
        definition["functions"][0]["writes"] = [{"name": "limit", "mode": "member"}]
        err = self.expect_error(definition, "ATTRIBUTE_WRITE")
        self.assertIn("只读", err.reason)

    def test_variable_without_writer_is_rejected(self):
        """若没有写者的成员变量能装载,测试失败(写者唯一)。"""
        definition = support.minimal_definition()
        definition["members"][0]["vars"]["orphan"] = {"dim": "m", "value": 0.0}
        self.expect_error(definition, "NO_WRITER")

    def test_two_writers_for_one_quantity_is_rejected(self):
        definition = support.minimal_definition()
        second = dict(definition["functions"][0])
        second["id"] = "setter2"
        definition["functions"].append(second)
        self.expect_error(definition, "DUPLICATE_WRITER")

    def test_predicate_reading_undeclared_quantity_is_rejected(self):
        """若谓词读了没声明的量能装载,测试失败。"""
        definition = support.minimal_definition()
        definition["functions"][0]["scope"]["predicate"] = {
            "op": "eq",
            "read": {"name": "secret", "mode": "member"},
            "value": 1,
        }
        self.expect_error(definition, "PREDICATE_READ_NOT_DECLARED")

    def test_predicate_mode_must_match_scope_kind(self):
        definition = support.minimal_definition()
        definition["functions"][0]["scope"]["kind"] = "pair"
        definition["functions"][0]["scope"]["predicate"] = {
            "op": "eq",
            "read": {"name": "slot", "mode": "member"},
            "value": 1,
        }
        definition["functions"][0]["reads"] = [{"name": "slot", "mode": "member"}]
        self.expect_error(definition, "PREDICATE_MODE_MISMATCH")

    # -- 量纲(只在定义层) ---------------------------------------------------

    def test_dimension_mismatch_is_rejected_at_load_time(self):
        """若定义层量纲不匹配能装载,测试失败(SP-28)。"""
        definition = support.minimal_definition()
        definition["criteria"][0]["params"]["threshold"] = {"value": 1.0, "dim": "N"}
        err = self.expect_error(definition, "DIMENSION_MISMATCH")
        self.assertIn("量纲", err.reason)

    def test_compatible_but_different_units_are_accepted(self):
        """m 与 mm 相容 ⇒ 不该报错(相容 ≠ 相同)。"""
        definition = support.minimal_definition()
        definition["criteria"][0]["params"]["threshold"] = {"value": 1000.0, "dim": "mm"}
        space = self.load(definition)
        self.assertIsNotNone(space.criteria["slot_ok"])

    def test_undeclared_dimension_is_allowed_but_marked(self):
        """没有量纲的量要能装载(程序内裸数字明确不支持静态拦截)。"""
        definition = support.minimal_definition()
        definition["members"][0]["vars"]["bare"] = {"dim": None, "value": 1.0}
        definition["functions"][0]["writes"] = [
            {"name": "slot", "mode": "member"},
            {"name": "bare", "mode": "member"},
        ]
        space = self.load(definition)
        self.assertIsNone(space.dimension_of(("bare", "member")))

    # -- U-4 / U-5:不许写默认值 ---------------------------------------------

    def test_missing_record_policy_is_rejected(self):
        """若记录策略有默认值,测试失败(U-4 未决 ⇒ 必须显式必填)。"""
        definition = support.minimal_definition()
        del definition["settings"]["record_policy"]
        err = self.expect_error(definition, "MISSING_FIELD")
        self.assertIn("U-4", err.reason)

    def test_missing_read_ledger_threshold_is_rejected(self):
        """若读账阈值有默认值,测试失败(U-5 未决 ⇒ 必须显式必填)。"""
        definition = support.minimal_definition()
        del definition["settings"]["read_ledger"]
        err = self.expect_error(definition, "MISSING_FIELD")
        self.assertIn("U-5", err.reason)

    def test_missing_budget_is_rejected(self):
        definition = support.minimal_definition()
        del definition["settings"]["budget"]
        self.expect_error(definition, "MISSING_FIELD")

    # -- 成员对与作用对象标识(A20) -----------------------------------------

    def test_pair_without_external_id_is_rejected(self):
        """若成员对可以没有外部标识,测试失败(A20:标识必须外部给定)。"""
        definition = support.minimal_definition()
        definition["members"][0]["vars"]["pair_slot"] = {
            "dim": "m",
            "value": 0.0,
            "owner": {"pair": ["m0", "m1"]},
        }
        definition["functions"][0]["writes"] = [
            {"name": "slot", "mode": "member"},
            {"name": "pair_slot", "mode": "pair"},
        ]
        err = self.expect_error(definition, "MISSING_TARGET_ID")
        self.assertIn("A20", err.reason)

    def test_pair_with_external_id_is_accepted(self):
        definition = support.minimal_definition()
        definition["members"][0]["vars"]["pair_slot"] = {
            "dim": "m",
            "value": 0.0,
            "owner": {"pair": ["m0", "m1"], "id": "face_x"},
        }
        definition["functions"][0]["writes"] = [
            {"name": "slot", "mode": "member"},
            {"name": "pair_slot", "mode": "pair"},
        ]
        space = self.load(definition)
        self.assertEqual(space.target_by_id("face_x"), ("pair", ("m0", "m1")))


if __name__ == "__main__":
    unittest.main()
