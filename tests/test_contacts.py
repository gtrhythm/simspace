"""T1.7 / A-6:接触求值 —— 候选筛选 · 外部定义 · 不写状态 · 场不参与。

"能证伪"的写法:若没有包围信息的成员没进候选、若求接触写了状态、
若接触返回的不是集合,测试失败。
"""

from __future__ import annotations

import unittest

import support

from kernel import load_space, new_run
from kernel.contact import candidate_pairs
from kernel.extensions import Extension, Registry


class PairContactExtension(Extension):
    """外部接触定义:槽值 ≤ 0 ⇒ 接触。"""

    def __init__(self, extension_id="test.contact", version="1.0", unresolved=False):
        super().__init__(extension_id, version)
        self.unresolved = unresolved

    def run_time(self, ctx):
        slot = float(ctx.view.value("pair_slot", "pair"))
        if slot > 0:
            return {"contacts": []}
        return {
            "contacts": [
                {"point": {"kind": "face", "value": slot}, "unresolved": self.unresolved}
            ]
        }


def _pair_definition(with_bounds: bool):
    definition = support.minimal_definition(members=2)
    for member in definition["members"]:
        member["vars"].pop("slot", None)
    definition["members"][0]["vars"]["pair_slot"] = {
        "dim": "m",
        "value": 0.0,
        "owner": {"pair": ["m0", "m1"], "id": "face_x"},
    }
    definition["functions"] = [
        {
            "id": "pair_writer",
            "impl": {"id": "test.setter", "version": "1.0"},
            "scope": {"kind": "pair", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "pair_slot", "mode": "pair"}],
        }
    ]
    definition["criteria"] = []
    definition["settings"]["contact"] = {
        "impl": {"id": "test.contact", "version": "1.0"},
        "reads": [{"name": "pair_slot", "mode": "pair"}],
    }
    if with_bounds:
        definition["members"][0]["bounds"] = {"center": [0.0, 0.0, 0.0], "radius": 0.1}
        definition["members"][1]["bounds"] = {"center": [0.0, 0.0, 0.0], "radius": 0.1}
    return definition


class ContactTest(unittest.TestCase):
    def build(self, definition):
        registry = Registry()
        registry.register(support.ScriptedExtension("test.setter", writes=[("pair_slot", "pair")], value=0.0))
        registry.register(PairContactExtension())
        space = load_space(definition, registry=registry)
        return space, new_run(space, registry=registry)

    def test_member_without_bounds_is_always_a_candidate(self):
        """若没自报包围信息的成员没进候选,测试失败(正确但慢,不能漏)。"""
        definition = _pair_definition(with_bounds=False)
        space, run = self.build(definition)
        candidates = candidate_pairs(space)
        self.assertEqual(candidates, [("m0", "m1")])

    def test_self_reported_bounds_filter_candidates(self):
        """若自报包围信息不起作用,测试失败(候选筛选是系统侧的事)。"""
        definition = _pair_definition(with_bounds=True)
        definition["members"][1]["bounds"] = {"center": [100.0, 0.0, 0.0], "radius": 0.1}
        space, run = self.build(definition)
        self.assertEqual(candidate_pairs(space), [])

    def test_contact_evaluation_does_not_write_state(self):
        """若求接触改了状态,测试失败(A-6 的不变量)。"""
        definition = _pair_definition(with_bounds=True)
        space, run = self.build(definition)
        run.advance()
        before = run.state.records()
        result = run.contacts()
        self.assertEqual(run.state.records(), before, "求接触是只读的")
        self.assertTrue(result["pairs"], "有接触")

    def test_contact_returns_a_set_not_a_boolean(self):
        """若接触只返回布尔,测试失败(1:1 与 1:N 同一机制)。"""
        definition = _pair_definition(with_bounds=True)
        space, run = self.build(definition)
        run.advance()
        result = run.contacts()
        self.assertIsInstance(result["pairs"], list)
        self.assertEqual(len(result["pairs"]), 1)

    def test_unresolved_contact_event_is_recorded(self):
        """若未解析的接触事件没被记下来,测试失败(冲击未解析要写进未覆盖)。"""
        definition = _pair_definition(with_bounds=True)
        registry = Registry()
        registry.register(support.ScriptedExtension("test.setter", writes=[("pair_slot", "pair")], value=0.0))
        registry.register(PairContactExtension(unresolved=True))
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        result = run.contacts()
        self.assertTrue(result["unresolved"], "未解析的接触必须被标出来")

    def test_contact_definition_must_declare_its_reads(self):
        """若接触定义可以不声明读集就拿到量,测试失败(能力式供给)。"""
        definition = _pair_definition(with_bounds=True)
        definition["settings"]["contact"]["reads"] = []
        registry = Registry()
        registry.register(support.ScriptedExtension("test.setter", writes=[("pair_slot", "pair")], value=0.0))
        registry.register(PairContactExtension())
        space = load_space(definition, registry=registry)
        run = new_run(space, registry=registry)
        run.advance()
        with self.assertRaises(Exception) as ctx:
            run.contacts()
        self.assertEqual(getattr(ctx.exception, "code", None), "CONTACT_READS_EMPTY")


if __name__ == "__main__":
    unittest.main()
