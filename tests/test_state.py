"""T1.3:状态库 —— 按归属键分片 · 唯一写者 · 快照 · 事件流 · 外部状态槽。

"能证伪"的写法:若状态不能按量寻址、若快照不是按策略分块、
若事件流能被改写、若外部状态槽混进了空间,测试失败。
"""

from __future__ import annotations

import unittest

import support

from kernel import load_space, new_run
from kernel.definitions import MODE_MEMBER, MODE_PAIR
from kernel.state import EV_STEP_END


class StateStoreTest(unittest.TestCase):
    def build(self, definition=None, registry=None):
        registry = registry or support.minimal_registry()
        space = load_space(definition or support.minimal_definition(members=2), registry=registry)
        return space, new_run(space, registry=registry)

    def test_state_is_sharded_by_ownership_key(self):
        """若状态不能按归属键分片,测试失败(通信点逐量交换的前提)。"""
        space, run = self.build()
        run.advance()
        records = run.state.records()
        owners = {r["owner"] for r in records}
        self.assertEqual(owners, {"m0", "m1"}, "每个成员一个分片")

    def test_records_are_addressable_per_quantity(self):
        """若分片记录不能按量寻址,测试失败(逐量交换 / 对账的前提)。"""
        space, run = self.build()
        run.advance()
        record = next(r for r in run.state.records() if r["name"] == "slot")
        for key in ("owner", "name", "mode", "value", "dim", "writer", "keep"):
            self.assertIn(key, record, f"分片记录缺字段:{key}")

    def test_pair_level_quantities_live_in_their_own_shards(self):
        """若成员对级的量没被单独分片,测试失败(A1 的硬上限:关系级历史单独放)。"""
        definition = support.minimal_definition(members=2)
        definition["members"][0]["vars"]["pair_slot"] = {
            "dim": "m",
            "value": 0.0,
            "owner": {"pair": ["m0", "m1"], "id": "face_x"},
        }
        definition["functions"].append(
            {
                "id": "pair_writer",
                "impl": {"id": "test.setter", "version": "1.0"},
                "scope": {"kind": "pair", "predicate": {"op": "always"}},
                "reads": [],
                "writes": [{"name": "pair_slot", "mode": "pair"}],
            }
        )
        space, run = self.build(definition)
        run.advance()
        pair_records = [r for r in run.state.records() if r["mode"] == MODE_PAIR]
        self.assertTrue(pair_records)
        self.assertEqual(pair_records[0]["owner"], "m0+m1")
        self.assertEqual(pair_records[0]["target_id"], "face_x", "成员对带着外部给定的标识")

    def test_snapshot_follows_the_explicit_policy(self):
        """若快照不按策略来,测试失败(U-4:策略必须显式必填且真的生效)。"""
        definition = support.minimal_definition(members=1, record_mode="full")
        space, run = self.build(definition)
        run.advance()
        run.advance()
        self.assertEqual(len(run.state.snapshots), 2)
        self.assertEqual(run.state.snapshots[0]["mode"], "full")
        self.assertTrue(run.state.snapshots[0]["blocks"], "快照要分块")

    def test_sampled_policy_only_snapshots_on_schedule(self):
        definition = support.minimal_definition(members=1, record_mode="sampled")
        definition["settings"]["record_policy"]["sample_every"] = 2
        space, run = self.build(definition)
        for _ in range(4):
            run.advance()
        self.assertEqual(len(run.state.snapshots), 2, "每两步一个快照")

    def test_event_stream_is_append_only(self):
        """若事件流能被改写或重排,测试失败(只追加)。"""
        space, run = self.build()
        run.advance()
        events = run.state.events
        self.assertTrue(events)
        kinds = [e["kind"] for e in events]
        self.assertIn(EV_STEP_END, kinds)
        # 事件是副本:改动返回的列表不影响内部
        events.clear()
        self.assertTrue(run.state.events)

    def test_external_state_slots_are_not_part_of_the_space(self):
        """若外部状态槽混进了空间,测试失败(A9:不属于空间的量单独放)。"""
        space, run = self.build()
        run.state.put_external("rng", {"state": 42})
        self.assertEqual(run.state.get_external("rng"), {"state": 42})
        self.assertNotIn("rng", [m.id for m in space.members.values()])
        context = run.state.continuation_context(run.time, run.step)
        self.assertIn("external_slots", context)

    def test_attribute_write_is_rejected(self):
        """若属性能被写,测试失败(属性只读,扩展也不行)。"""
        space, run = self.build()
        with self.assertRaises(Exception) as ctx:
            run.state.write("limit", MODE_MEMBER, ("member", "m0"), 1.0)
        self.assertEqual(getattr(ctx.exception, "code", None), "ATTRIBUTE_WRITE")

    def test_state_records_are_serialisable(self):
        """若状态不能序列化,测试失败(可分片/可序列化/可逐量交换)。"""
        import json

        space, run = self.build()
        run.advance()
        json.dumps(run.state.records(), ensure_ascii=False)
        json.dumps(run.state.events, ensure_ascii=False)


if __name__ == "__main__":
    unittest.main()
