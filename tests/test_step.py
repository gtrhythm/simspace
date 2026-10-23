"""T1.4 / T1.5 / T1.6:A-3 步长合并 · A-4 作用域冻结 · A-5 单步执行。

"能证伪"的写法:若请求被当成了"必须精确满足"、若作用域在步内重新求值、
若扩展能拿到没声明的量、若声明写 X 却没写不报错,测试失败。
"""

from __future__ import annotations

import unittest

import support

from kernel import load_space, new_run
from kernel.errors import StructuredError
from kernel.extensions import Registry


def _toggle_definition():
    """反复连断的场景:``toggle`` 每步翻转 connected,``work`` 的作用域取决于它。

    用来验证 **作用域步内冻结** 与 **拓扑变化一步延迟**(A19)。
    """
    definition = support.minimal_definition(members=2)
    for member in definition["members"]:
        member["vars"]["connected"] = {"dim": None, "value": 1}
    definition["functions"] = [
        {
            "id": "toggle",
            "impl": {"id": "test.toggle", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "connected", "mode": "member"}],
            "writes": [{"name": "connected", "mode": "member"}],
            "time_scope": "always",
        },
        {
            "id": "work",
            "impl": {"id": "test.work", "version": "1.0"},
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


def _toggle_registry(log):
    registry = Registry()
    registry.register(
        support.ScriptedExtension(
            "test.toggle",
            reads=[("connected", "member")],
            writes=[("connected", "member")],
            value=lambda ctx, old: 0 if old == 1 else 1,
            log=log,
        )
    )
    registry.register(
        support.ScriptedExtension(
            "test.work",
            reads=[("connected", "member")],
            writes=[("slot", "member")],
            value=2.0,
            log=log,
        )
    )
    registry.register(support.GreedyCriterion())
    return registry


class StepTest(unittest.TestCase):
    def build(self, definition, registry=None):
        registry = registry or support.minimal_registry()
        space = load_space(definition, registry=registry, space_id="t")
        return space, new_run(space, registry=registry)

    # -- A-3 步长合并与细分 -------------------------------------------------

    def test_request_is_an_upper_bound_not_an_exact_value(self):
        """若系统把步长请求当成必须精确满足的值,测试失败。"""
        definition = support.minimal_definition()
        definition["settings"]["step_requests"] = [
            {"from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "调用方"}
        ]
        space, run = self.build(definition)
        result = run.advance()
        self.assertLessEqual(result["macro_step"], 0.1 + 1e-12, "系统可更细,不得更粗")
        self.assertGreater(result["macro_step"], 0.0)

    def test_finer_substep_is_allowed(self):
        """若函数要求更细的子步而系统拒绝了,测试失败(可更细不得更粗 ⇒ 更细是允许的)。"""
        definition = support.minimal_definition()
        definition["functions"][0]["step_req"] = {
            "from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "要更细",
        }
        space, run = self.build(definition)
        result = run.advance()
        self.assertEqual(result["macro_step"], 0.1)
        self.assertEqual(result["substeps"], 10, "0.1 的宏步按 0.01 细分 = 10 个子步")
        self.assertAlmostEqual(result["substep_size"], 0.01)

    def test_refused_step_request_is_reported_with_reason(self):
        """若步长请求被静默拒绝(或静默降级),测试失败。"""
        definition = support.minimal_definition()
        definition["functions"][0]["step_req"] = {
            "from": 5.0, "to": 6.0, "max_step": 0.01, "reason": "区间不覆盖本步",
        }
        space, run = self.build(definition)
        result = run.advance()
        self.assertTrue(result["refusals"], "被拒绝的步长请求必须出现在结果里")
        self.assertIn("步长请求被拒", result["refusals"][0])
        self.assertIn(result["refusals"][0], run.degradations, "拒绝必须被记成降级,不能消失")

    def test_substep_budget_refusal_is_visible(self):
        """若细分次数超预算被静默截断,测试失败。"""
        definition = support.minimal_definition(max_substeps=2)
        definition["functions"][0]["step_req"] = {
            "from": 0.0, "to": 1.0, "max_step": 0.001, "reason": "很细",
        }
        space, run = self.build(definition)
        result = run.advance()
        self.assertTrue(any("超出预算" in r for r in result["refusals"]))
        self.assertEqual(result["substeps"], 2, "超预算时按预算尽力而为")

    def test_missing_step_request_is_an_error(self):
        definition = support.minimal_definition()
        definition["settings"]["step_requests"] = []
        space, run = self.build(definition)
        with self.assertRaises(StructuredError) as ctx:
            run.advance()
        self.assertEqual(ctx.exception.code, "NO_STEP_REQUEST")

    # -- A-4 作用域求值与冻结 -----------------------------------------------

    def test_scope_is_frozen_within_the_step(self):
        """若作用域在步内重新求值,测试失败(拓扑变化下一步才生效)。"""
        log = []
        definition = _toggle_definition()
        registry = _toggle_registry(log)
        space, run = self.build(definition, registry)
        run.advance()
        work_calls_step1 = [e for e in log if e[1] == "test.work"]
        self.assertEqual(
            len(work_calls_step1), 2,
            "步初 connected==1 ⇒ 本步 work 仍作用在两个成员上(冻结)",
        )
        log.clear()
        run.advance()
        work_calls_step2 = [e for e in log if e[1] == "test.work"]
        self.assertEqual(
            len(work_calls_step2), 0,
            "connected 在上一步被翻转 ⇒ 作用域收缩在**下一步**生效",
        )

    def test_topology_change_does_not_grow_substep_count(self):
        """若反复连断让步内细分次数增长,测试失败(U-7 收口:终止可证)。"""
        log = []
        definition = _toggle_definition()
        definition["functions"][1]["step_req"] = {
            "from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "细子步",
        }
        registry = _toggle_registry(log)
        space, run = self.build(definition, registry)
        counts = []
        for _ in range(4):
            result = run.advance()
            counts.append(result["substeps"])
        self.assertEqual(len(set(counts)), 1, f"细分次数必须恒定,实际:{counts}")

    def test_predicate_cannot_read_undeclared_quantity(self):
        """若谓词能读到没声明的量,测试失败。"""
        definition = support.minimal_definition()
        definition["functions"][0]["scope"]["predicate"] = {
            "op": "eq",
            "read": {"name": "secret", "mode": "member"},
            "value": 1,
        }
        with self.assertRaises(StructuredError) as ctx:
            load_space(definition, registry=support.minimal_registry())
        self.assertEqual(ctx.exception.code, "PREDICATE_READ_NOT_DECLARED")

    # -- A-5 单步执行 -------------------------------------------------------

    def test_capability_supply_blocks_undeclared_read(self):
        """若扩展能读到它没声明的量,测试失败(能力式供给)。"""
        definition = support.minimal_definition()
        registry = Registry()
        registry.register(
            support.ValueExtension("test.setter", value=1.0, extra_read="label")
        )
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        self.assertEqual(run.status, "invalid", "越权读 ⇒ 语义错误(不是崩溃)")
        codes = [f["code"] for f in run.failures]
        self.assertIn("UNDECLARED_READ", codes)

    def test_write_side_reconciliation_catches_missing_write(self):
        """若声明写 X 却没写不报错,测试失败(写侧对账)。"""
        definition = support.minimal_definition()
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", value=1.0, omit_write=True))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        codes = [f["code"] for f in run.failures]
        self.assertIn("WRITE_NOT_PERFORMED", codes)
        self.assertEqual(run.status, "invalid")

    def test_undeclared_write_is_rejected(self):
        """若扩展能写它没声明的量,测试失败。"""
        definition = support.minimal_definition()
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", value=1.0))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        original = registry.get(space.functions["setter"].impl).run_time

        def patched(ctx):
            result = original(ctx)
            result["writes"].append({"name": "label", "mode": "member", "value": 1})
            return result

        registry.get(space.functions["setter"].impl).run_time = patched
        run.advance()
        codes = [f["code"] for f in run.failures]
        self.assertIn("UNDECLARED_WRITE", codes)

    def test_extension_crash_is_classified_as_crash(self):
        """若扩展崩溃被当成资源失败,测试失败(语义错误不伪装成资源失败)。"""
        definition = support.minimal_definition()
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", raise_error=True))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        self.assertEqual(run.status, "crash")
        self.assertEqual(run.exit_code(), 4)
        self.assertTrue(run.failures)
        self.assertEqual(run.failures[0]["category"], "crash")

    def test_failure_policy_continue_keeps_running(self):
        """若失败策略 continue 仍然中止,测试失败。"""
        definition = support.minimal_definition()
        definition["functions"][0]["failure_policy"] = "continue"
        registry = Registry()
        registry.register(support.ValueExtension("test.setter", raise_error=True))
        registry.register(support.GreedyCriterion())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        result = run.advance()
        self.assertTrue(result["advanced"], "continue 策略下这一步仍应走完")
        self.assertEqual(run.status, "crash", "状态仍然要能反映失败")

    def test_budget_exhaustion_truncates_structurally(self):
        """若预算耗尽不是结构化截断(或报成了'跑完没通过'),测试失败。"""
        definition = support.minimal_definition(max_steps=1)
        space, run = self.build(definition)
        run.advance()
        result = run.advance()
        self.assertFalse(result["advanced"])
        self.assertEqual(run.status, "budget")
        self.assertEqual(run.exit_code(), 3, "预算耗尽的退出码是 3(UNKNOWN)")
        kinds = [e["kind"] for e in run.state.events]
        self.assertIn("truncation", kinds)

    def test_execution_order_is_stable_across_runs(self):
        """若两次运行同一份定义的顺序不同,测试失败(顺序可复核)。"""
        definition = support.minimal_definition(members=3)
        space = load_space(definition, registry=support.minimal_registry())
        first = new_run(space, registry=support.minimal_registry())
        second = new_run(space, registry=support.minimal_registry())
        first.advance()
        second.advance()
        self.assertEqual(first.execution_order, second.execution_order)
        self.assertEqual(
            [t for _, t in first.execution_order],
            sorted(t for _, t in first.execution_order),
            "同层内按标识稳定排序",
        )


if __name__ == "__main__":
    unittest.main()
