"""T1.2 / A-2:依赖图与稳定拓扑序。

"能证伪"的写法:若顺序在两次运行之间不一致、或环没被当成语义错误,测试失败。
"""

from __future__ import annotations

import unittest

import support

from kernel.errors import CATEGORY_DEFINITION, CATEGORY_RESOURCE, StructuredError
from kernel.loader import load_space


def _strip_slot(definition):
    """把默认的 slot 变量与判据去掉(换掉函数后 slot 就没有写者了)。"""
    for member in definition["members"]:
        member["vars"].pop("slot", None)
    definition["criteria"] = []
    definition["attributes"] = []
    return definition


def _two_step_definition():
    """a → b → c 的依赖链(a 写 x,b 读写 y,c 读 z)。"""
    definition = _strip_slot(support.minimal_definition(members=1))
    definition["members"][0]["vars"].update(
        {
            "x": {"dim": "m", "value": 0.0},
            "y": {"dim": "m", "value": 0.0},
            "z": {"dim": "m", "value": 0.0},
        }
    )
    definition["functions"] = [
        {
            "id": "a",
            "impl": {"id": "test.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [],
            "writes": [{"name": "x", "mode": "member"}],
            "time_scope": "always",
        },
        {
            "id": "b",
            "impl": {"id": "test.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "x", "mode": "member"}],
            "writes": [{"name": "y", "mode": "member"}],
            "time_scope": "always",
        },
        {
            "id": "c",
            "impl": {"id": "test.setter", "version": "1.0"},
            "scope": {"kind": "member", "predicate": {"op": "always"}},
            "reads": [{"name": "y", "mode": "member"}],
            "writes": [{"name": "z", "mode": "member"}],
            "time_scope": "always",
        },
    ]
    return definition


class GraphTest(unittest.TestCase):
    def load(self, definition):
        return load_space(definition, registry=support.minimal_registry(), space_id="t")

    def test_dependency_chain_is_topologically_ordered(self):
        """若顺序不是 a→b→c,测试失败。"""
        space = self.load(_two_step_definition())
        self.assertEqual(space.graph.order, ["a", "b", "c"])
        self.assertEqual(space.graph.layers, [["a"], ["b"], ["c"]])

    def test_same_layer_is_sorted_by_function_name(self):
        """若同层顺序不是按函数名,测试失败(稳定序)。"""
        definition = _strip_slot(support.minimal_definition(members=1))
        definition["members"][0]["vars"].update(
            {"x": {"dim": "m", "value": 0.0}, "y": {"dim": "m", "value": 0.0}}
        )
        definition["functions"] = [
            {
                "id": "zebra",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [],
                "writes": [{"name": "x", "mode": "member"}],
            },
            {
                "id": "alpha",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [],
                "writes": [{"name": "y", "mode": "member"}],
            },
        ]
        space = self.load(definition)
        self.assertEqual(space.graph.layers, [["alpha", "zebra"]])

    def test_cycle_is_a_structured_semantic_error(self):
        """若环没在装载期报错、或被伪装成资源失败,测试失败(F-3 / 硬约束 C-6.5)。"""
        definition = _strip_slot(support.minimal_definition(members=1))
        definition["members"][0]["vars"].update(
            {"x": {"dim": "m", "value": 0.0}, "y": {"dim": "m", "value": 0.0}}
        )
        definition["functions"] = [
            {
                "id": "p",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [{"name": "y", "mode": "member"}],
                "writes": [{"name": "x", "mode": "member"}],
            },
            {
                "id": "q",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "member", "predicate": {"op": "always"}},
                "reads": [{"name": "x", "mode": "member"}],
                "writes": [{"name": "y", "mode": "member"}],
            },
        ]
        with self.assertRaises(StructuredError) as ctx:
            self.load(definition)
        err = ctx.exception
        self.assertEqual(err.code, "DEPENDENCY_CYCLE")
        self.assertEqual(err.category, CATEGORY_DEFINITION, "环是语义错误,不是资源失败")
        self.assertNotEqual(err.category, CATEGORY_RESOURCE)
        self.assertEqual(err.exit_code, 2)

    def test_layer_functions_have_disjoint_read_write_sets(self):
        """若同层两个行为读写集相交,测试失败(A-2 的不变量 ⇒ 同层可并行)。"""
        space = self.load(_two_step_definition())
        self.assertEqual(space.graph.layer_violations(), [])

    def test_conflicting_pairs_are_reported_for_the_splitter(self):
        """若冲突对算不出来,M3 的切分器就没有依据(接口预留)。"""
        space = self.load(_two_step_definition())
        conflicts = space.graph.conflicting_pairs()
        self.assertIn(("a", "b"), [(f1, f2) for f1, f2, _ in conflicts])

    def test_mode_level_graph_survives_pair_instances(self):
        """若同一对成员的多个实例产生了不同的边,测试失败(A19:模式级 ⇒ 重连不产生新边)。"""
        definition = _strip_slot(support.minimal_definition(members=3))
        definition["members"][0]["vars"]["pair_slot"] = {
            "dim": "m",
            "value": 0.0,
            "owner": {"pair": ["m0", "m1"], "id": "face_a"},
        }
        definition["members"][2]["vars"]["pair_slot"] = {
            "dim": "m",
            "value": 0.0,
            "owner": {"pair": ["m1", "m2"], "id": "face_b"},
        }
        definition["functions"] = [
            {
                "id": "writer",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "pair", "predicate": {"op": "always"}},
                "reads": [],
                "writes": [{"name": "pair_slot", "mode": "pair"}],
            },
            {
                "id": "reader",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "pair", "predicate": {"op": "always"}},
                "reads": [{"name": "pair_slot", "mode": "pair"}],
                "writes": [{"name": "x", "mode": "member"}],
            },
        ]
        definition["members"][0]["vars"]["x"] = {"dim": "m", "value": 0.0}
        space = self.load(definition)
        self.assertEqual(space.graph.order, ["writer", "reader"])
        self.assertEqual(len(space.pairs), 2, "两个成员对 = 两个作用对象")
        self.assertEqual(
            len(space.graph.edges["writer"]), 1,
            "模式级依赖图:两个实例不产生两条边(重连不产生新边)",
        )


if __name__ == "__main__":
    unittest.main()
