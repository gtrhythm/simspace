"""状态库:按归属键分片 · 快照 · 事件流 · 外部状态槽。

设计依据:``docs/design/implementation-spec.md`` §3.3 / §3.8 / §4 A-8·
``docs/design/system-anatomy.md`` §5.1(状态怎么存)· §5.3(记录怎么存)· ADR-0035(事件流只追加)。

实现期选择(T0-3)**状态存储布局**:

* **成员级分片**:一个成员一个分片,分片内是 ``量名 → 值``;
* **成员对级分片**:归属键 = 成员对的量单独一片(关系级历史);
* **每条分片记录**都带 ``量名 · 值 · 量纲 · 唯一写者 · 是否记录`` ⇒
  **按量可寻址**(逐量交换的前提,A21)、**可独立序列化**、**可逐量交换**;
* **快照按分块**:记录策略(全量/变化量/抽样/关键事件)+ 分块大小;
* **事件流只追加**,是快照序列的派生物(差分可得);
* **外部状态槽**:随机源等不属于空间的量,单独放,随续算上下文走(A9)。

不变量:
* 成员变量**写者唯一**(由依赖图保证);
* 属性**只读** —— 写属性是契约违反;
* 判定记录**不抽样**;状态记录**可抽样**(A14 的界线)。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .definitions import (
    MODE_MEMBER,
    MODE_PAIR,
    OwnerKey,
    QuantityKey,
    RecordPolicy,
    Space,
    member_owner,
    owner_text,
    quantity_text,
)
from .errors import ContractError
from .units import encode_value

#: 事件种类(事件流只追加;种类是固定的,不加新种类)
EV_STEP_BEGIN = "step_begin"
EV_STEP_END = "step_end"
EV_SCOPE_ENTER = "scope_enter"
EV_SCOPE_EXIT = "scope_exit"
EV_CONTACT_ESTABLISHED = "contact_established"
EV_CONTACT_LOST = "contact_lost"
EV_CONTACT_UNRESOLVED = "contact_unresolved"
EV_FAILURE = "failure"
EV_TRUNCATION = "truncation"
EV_JUDGEMENT = "judgement"
EV_EXCHANGE = "comm_point_exchange"


class StateStore:
    """一次运行的状态。**状态由系统拥有** ⇒ 能记录、能对账、能交换。"""

    def __init__(self, space: Space, policy: RecordPolicy) -> None:
        self._space = space
        self._policy = policy
        self._member_shards: Dict[str, Dict[str, Any]] = {}
        self._pair_shards: Dict[OwnerKey, Dict[str, Any]] = {}
        self._history: Dict[Tuple[OwnerKey, str], List[Tuple[float, Any]]] = {}
        self._events: List[Dict[str, Any]] = []
        self._snapshots: List[Dict[str, Any]] = []
        self._external: Dict[str, Any] = {}
        self._tracked: Set[QuantityKey] = set()
        self._last_snapshot_values: Dict[Tuple[OwnerKey, str], Any] = {}
        self._changed: Set[Tuple[OwnerKey, str]] = set()
        #: (量名, 归属模式) -> 归属键集合(**O(1) 归属判定**;线性扫会变成 O(N²))
        self._owner_sets: Dict[QuantityKey, Set[OwnerKey]] = {}
        #: (量名, 归属模式) -> {归属键: 只读值}(属性查找也是 O(1))
        self._attr_values: Dict[QuantityKey, Dict[OwnerKey, Any]] = {}

    # -- 初始化 -------------------------------------------------------------

    def initialise(self, tracked: Iterable[QuantityKey]) -> None:
        """按定义铺开初始状态。``tracked`` = 需要留历史的量(判据读集)。"""
        self._tracked = set(tracked)
        for qkey, decl in self._space.variables.items():
            self._owner_sets[qkey] = {inst.owner for inst in decl.instances}
            for instance in decl.instances:
                if qkey[1] == MODE_MEMBER:
                    shard = self._member_shards.setdefault(instance.owner[1], {})
                else:
                    shard = self._pair_shards.setdefault(instance.owner, {})
                shard[qkey[0]] = encode_value(instance.initial_value)
        for qkey, decl in self._space.attributes.items():
            self._owner_sets.setdefault(qkey, set()).update(
                inst.owner for inst in decl.instances
            )
            self._attr_values[qkey] = {inst.owner: inst.value for inst in decl.instances}

    def _owns(self, qkey: QuantityKey, owner: OwnerKey) -> bool:
        return owner in self._owner_sets.get(qkey, ())

    # -- 读 / 写 ------------------------------------------------------------

    def read(self, name: str, mode: str, owner: OwnerKey) -> Any:
        qkey = (name, mode)
        attr = self._space.attributes.get(qkey)
        if attr is not None:
            values = self._attr_values.get(qkey)
            if values is not None and owner in values:
                return values[owner]
            raise KeyError(f"量 {quantity_text(qkey)} 没有归属键 {owner_text(owner)} 的实例")
        var = self._space.variables.get(qkey)
        if var is None:
            raise KeyError(f"未声明的量: {quantity_text(qkey)}")
        if not self._owns(qkey, owner):
            raise KeyError(f"量 {quantity_text(qkey)} 不属于 {owner_text(owner)}")
        if mode == MODE_MEMBER:
            return self._member_shards.get(owner[1], {}).get(name)
        return self._pair_shards.get(owner, {}).get(name)

    def write(self, name: str, mode: str, owner: OwnerKey, value: Any) -> None:
        qkey = (name, mode)
        if qkey in self._space.attributes:
            raise ContractError(
                "ATTRIBUTE_WRITE",
                f"state/{quantity_text(qkey)}",
                f"属性只读,扩展也不许写:{quantity_text(qkey)}",
                suggestion="运行期要变的量必须是成员变量(有唯一写者)",
            )
        var = self._space.variables.get(qkey)
        if var is None:
            raise KeyError(f"未声明的量: {quantity_text(qkey)}")
        if not self._owns(qkey, owner):
            raise ContractError(
                "QUANTITY_NOT_OWNED",
                f"state/{quantity_text(qkey)}",
                f"量 {quantity_text(qkey)} 不属于 {owner_text(owner)}",
                detail={"owner": owner_text(owner)},
            )
        if mode == MODE_MEMBER:
            shard = self._member_shards.setdefault(owner[1], {})
        else:
            shard = self._pair_shards.setdefault(owner, {})
        encoded = encode_value(value)
        if shard.get(name) != encoded:
            self._changed.add((owner, name))
        shard[name] = encoded

    def has(self, name: str, mode: str, owner: OwnerKey) -> bool:
        qkey = (name, mode)
        attr = self._space.attributes.get(qkey)
        if attr is not None:
            return owner in self._attr_values.get(qkey, {})
        var = self._space.variables.get(qkey)
        if var is None or not self._owns(qkey, owner):
            return False
        if mode == MODE_MEMBER:
            return name in self._member_shards.get(owner[1], {})
        return name in self._pair_shards.get(owner, {})

    # -- 历史(读账的来源) ---------------------------------------------------

    def record_history(self, time: float) -> None:
        """把当前值记进历史(只记被跟踪的量)。"""
        for qkey in sorted(self._tracked):
            name, mode = qkey
            for owner in self._owners_of(qkey):
                value = self.read(name, mode, owner)
                self._history.setdefault((owner, name), []).append((time, encode_value(value)))

    def _owners_of(self, qkey: QuantityKey) -> List[OwnerKey]:
        return list(self._space.quantity_owners(qkey))

    def history(self, name: str, mode: str, owner: OwnerKey) -> List[Tuple[float, Any]]:
        return list(self._history.get((owner, name), []))

    def tracked_owners(self, name: str, mode: str) -> List[OwnerKey]:
        return self._owners_of((name, mode))

    # -- 事件流(只追加) -----------------------------------------------------

    def append_event(self, kind: str, time: float, step: int, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        event = {"kind": kind, "time": time, "step": step, "payload": payload or {}}
        self._events.append(event)
        return event

    @property
    def events(self) -> List[Dict[str, Any]]:
        return list(self._events)

    def events_of(self, kind: str) -> List[Dict[str, Any]]:
        return [e for e in self._events if e["kind"] == kind]

    # -- 快照 ---------------------------------------------------------------

    def records(self, only_changed: bool = False) -> List[Dict[str, Any]]:
        """按量可寻址的分片记录(通信点逐量交换 / 快照都用它)。"""
        out: List[Dict[str, Any]] = []
        for member_id in sorted(self._member_shards):
            shard = self._member_shards[member_id]
            for name in sorted(shard):
                owner = member_owner(member_id)
                if only_changed and (owner, name) not in self._changed:
                    continue
                out.append(self._record(owner, name, MODE_MEMBER, shard[name]))
        for owner in sorted(self._pair_shards, key=owner_text):
            shard = self._pair_shards[owner]
            for name in sorted(shard):
                if only_changed and (owner, name) not in self._changed:
                    continue
                out.append(self._record(owner, name, MODE_PAIR, shard[name]))
        return out

    def _record(self, owner: OwnerKey, name: str, mode: str, value: Any) -> Dict[str, Any]:
        qkey = (name, mode)
        decl = self._space.variables.get(qkey)
        return {
            "owner": owner_text(owner),
            "owner_kind": owner[0],
            "target_id": self._space.target_id_of(owner),
            "name": name,
            "mode": mode,
            "value": value,
            "dim": decl.dim_text if decl else None,
            "writer": decl.writer if decl else None,
            "keep": decl.keep if decl else None,
        }

    def apply_records(self, records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """写回一批分片记录(通信点交换的对端)。返回逐量记账明细。"""
        ledger: List[Dict[str, Any]] = []
        for rec in records:
            owner = self._owner_from_record(rec)
            self.write(rec["name"], rec["mode"], owner, rec["value"])
            ledger.append({
                "name": rec["name"],
                "mode": rec["mode"],
                "owner": rec["owner"],
                "target_id": rec.get("target_id"),
                "value": rec["value"],
            })
        return ledger

    def _owner_from_record(self, rec: Dict[str, Any]) -> OwnerKey:
        if rec.get("owner_kind") == MODE_PAIR:
            return ("pair", tuple(rec["owner"].split("+")))
        return ("member", rec["owner"])

    def snapshot(self, time: float, step: int) -> Optional[Dict[str, Any]]:
        """按记录策略写快照。**策略不许有默认值** ⇒ 由调用方保证。"""
        mode = self._policy.mode
        if mode == "sampled":
            every = self._policy.sample_every or 1
            if step % every != 0:
                return None
        if mode == "key_events" and not self._events:
            return None
        only_changed = mode == "delta"
        recs = self.records(only_changed=only_changed)
        blocks = [
            recs[i:i + self._policy.block_size]
            for i in range(0, len(recs), self._policy.block_size)
        ]
        snap = {
            "time": time,
            "step": step,
            "mode": mode,
            "blocks": blocks,
        }
        self._snapshots.append(snap)
        self._changed.clear()
        self._last_snapshot_values = {(r["owner"], r["name"]): r["value"] for r in recs}
        return snap

    @property
    def snapshots(self) -> List[Dict[str, Any]]:
        return list(self._snapshots)

    # -- 外部状态槽 ---------------------------------------------------------

    def put_external(self, name: str, value: Any) -> None:
        self._external[name] = value

    def get_external(self, name: str, default: Any = None) -> Any:
        return self._external.get(name, default)

    @property
    def external_slots(self) -> Dict[str, Any]:
        return dict(self._external)

    # -- 续算上下文(A9;本轮只落数据,复核在 M4) ----------------------------

    def continuation_context(self, time: float, step: int) -> Dict[str, Any]:
        return {
            "time": time,
            "step": step,
            "state": self.records(),
            "external_slots": dict(self._external),
        }
