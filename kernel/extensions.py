"""扩展 ABI:一个 ABI · 两个调用时机(装载期 / 运行期)· 能力式供给 + 写侧对账。

设计依据:ADR-0035 §4(扩展 ABI)· ADR-0037 §3(一个 ABI、两个调用时机)·
``docs/design/implementation-spec.md`` §4 A-1 / A-5 / A-9· ``docs/design/system-anatomy.md`` §4.2。

信任机制(不靠"信任人"):
1. **能力式供给** —— 只把声明过要读的量给它;没声明 ⇒ **拿不到**(抛错);
2. **写侧对账** —— 声明写 X 必须真写 X,否则结构化错误;
3. **降级** —— 对不上的扩展不被调度(失败策略:中止 / 继续);
4. **出处** —— 扩展自报的名字与版本进记录。

**判据也在同一条能力式供给之下**:判据的视图被绑在**它正在判定的那一个作用对象**上,
读别的对象 ⇒ 拿不到 ⇒ "把 20 个面压成一个数"在机制上**做不出来**(C2-B5 的防回归)。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .definitions import (
    MODE_MEMBER,
    MODE_PAIR,
    ImplRef,
    OwnerKey,
    QuantityKey,
    Space,
    owner_text,
    quantity_text,
)
from .errors import CapabilityError, ContractError
from .units import encode_value


class Extension:
    """扩展基类。两个调用时机,同一套接入流程。"""

    def __init__(self, extension_id: str, version: str, deployment: str = "inproc") -> None:
        self.id = extension_id
        self.version = version
        self.deployment = deployment

    # -- 装载期:产出定义 ---------------------------------------------------

    def load_time(self, params: Dict[str, Any], ctx: "LoadContext") -> Dict[str, Any]:
        """产出定义:``{"members": [...], "attributes": [...], "vars": {...}}``。"""
        raise NotImplementedError(f"扩展 {self.id} 没有实现装载期调用")

    # -- 运行期:演化状态 ---------------------------------------------------

    def run_time(self, ctx: "CallContext") -> Dict[str, Any]:
        """演化状态:返回 ``{"writes": [...], "diagnostics": [...], "consumed": [...]}``。"""
        raise NotImplementedError(f"扩展 {self.id} 没有实现运行期调用")

    def identity(self) -> Dict[str, str]:
        return {"id": self.id, "version": self.version}


class LoadContext:
    """装载期调用上下文。"""

    __slots__ = ("params", "space_id", "log")

    def __init__(self, params: Dict[str, Any], space_id: str) -> None:
        self.params = dict(params)
        self.space_id = space_id
        self.log: List[str] = []


class CallContext:
    """运行期调用上下文。"""

    __slots__ = (
        "target", "view", "time", "step", "macro_step",
        "external", "diagnostics", "consumed", "params", "declared_writes",
    )

    def __init__(
        self,
        target: OwnerKey,
        view: "TargetView",
        time: float,
        step: float,
        macro_step: float,
        external: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        declared_writes: Sequence[QuantityKey] = (),
    ) -> None:
        self.target = target
        self.view = view
        self.time = time
        self.step = step
        self.macro_step = macro_step
        self.external = external if external is not None else {}
        self.params = dict(params) if params else {}
        self.declared_writes: Tuple[QuantityKey, ...] = tuple(declared_writes)
        self.diagnostics: List[Dict[str, Any]] = []
        self.consumed: List[str] = []


# ---- 能力式供给的视图 --------------------------------------------------------


class TargetView:
    """绑定在**一个作用对象**上的只读视图。

    两条硬规则:
    * 只给**声明过**的量;
    * **不给别的作用对象的量** —— 判据因此无法把多个对象压成一个数。
    """

    __slots__ = ("_allowed", "_declared", "_owner", "_members", "_space", "_ledger", "_kind")

    def __init__(
        self,
        space: Space,
        allowed: Iterable[QuantityKey],
        owner: OwnerKey,
        members: Sequence[str],
        kind: str = "scope",
    ) -> None:
        self._space = space
        self._declared = tuple(allowed)
        self._allowed = set(allowed)
        self._owner = owner
        self._members = list(members)
        self._kind = kind
        self._ledger: List[Dict[str, Any]] = []

    # -- 内部 ---------------------------------------------------------------

    @property
    def declared_reads(self) -> Tuple[QuantityKey, ...]:
        """**声明顺序**的读集(ABI 里读槽的顺序;判据用它确定"第一个读槽")。"""
        return self._declared

    def _check_declared(self, name: str, mode: str) -> QuantityKey:
        key = (name, mode)
        if key not in self._allowed:
            raise CapabilityError(
                "UNDECLARED_READ",
                f"view/{quantity_text(key)}",
                f"扩展读了它没声明的量:{quantity_text(key)}",
                suggestion="能力式供给:未声明的量拿不到;请把它加进函数的读集",
                detail={
                    "quantity": quantity_text(key),
                    "allowed": sorted(quantity_text(q) for q in self._allowed),
                },
            )
        return key

    def _resolve_owner(
        self, name: str, mode: str, member: Optional[str], owner: Optional[OwnerKey]
    ) -> OwnerKey:
        if owner is not None and owner != self._owner:
            raise CapabilityError(
                "CROSS_TARGET_READ",
                f"view/{quantity_text((name, mode))}",
                f"扩展试图读别的作用对象的量:{owner_text(owner)}",
                suggestion="一次判定只针对一个作用对象;聚合归调用方",
                detail={"bound": owner_text(self._owner), "requested": owner_text(owner)},
            )
        if mode == MODE_PAIR:
            if self._owner[0] != MODE_PAIR:
                raise CapabilityError(
                    "MODE_MISMATCH",
                    f"view/{quantity_text((name, mode))}",
                    f"当前作用对象是成员,读不到成员对级的量:{quantity_text((name, mode))}",
                )
            return self._owner
        # 成员级
        if self._owner[0] == MODE_MEMBER:
            if member is not None and member != self._owner[1]:
                raise CapabilityError(
                    "CROSS_TARGET_READ",
                    f"view/{quantity_text((name, mode))}",
                    f"扩展试图读别的成员的量:{member}",
                    detail={"bound": owner_text(self._owner), "requested": member},
                )
            return self._owner
        # 成员对级作用域:成员级量必须显式指定是哪一个成员
        if member is None:
            raise CapabilityError(
                "AMBIGUOUS_MEMBER",
                f"view/{quantity_text((name, mode))}",
                "在成员对作用域里读成员级量必须显式指定成员",
            )
        if member not in self._members:
            raise CapabilityError(
                "CROSS_TARGET_READ",
                f"view/{quantity_text((name, mode))}",
                f"成员 {member} 不在当前作用对象的成员里",
                detail={"bound": owner_text(self._owner), "members": self._members},
            )
        return ("member", member)

    def _record(self, name: str, mode: str, owner: OwnerKey, value: Any) -> None:
        self._ledger.append({
            "quantity": name,
            "mode": mode,
            "owner": owner_text(owner),
            "value": value,
        })

    # -- 对外 ---------------------------------------------------------------

    @property
    def ledger(self) -> List[Dict[str, Any]]:
        return list(self._ledger)

    def target(self) -> OwnerKey:
        return self._owner


class ScopeView(TargetView):
    """运行期函数用的视图:读**当前状态**。"""

    __slots__ = ("_state",)

    def __init__(self, space, allowed, owner, members, state, kind="scope"):
        super().__init__(space, allowed, owner, members, kind)
        self._state = state

    def value(
        self,
        name: str,
        mode: str = MODE_MEMBER,
        member: Optional[str] = None,
        owner: Optional[OwnerKey] = None,
    ) -> Any:
        self._check_declared(name, mode)
        target = self._resolve_owner(name, mode, member, owner)
        value = self._state.read(name, mode, target)
        self._record(name, mode, target, value)
        return value

    def has(self, name: str, mode: str = MODE_MEMBER) -> bool:
        if (name, mode) not in self._allowed:
            return False
        return self._state.has(name, mode, self._owner)


class WindowView(TargetView):
    """判据用的视图:读**窗口数据**(判据不改状态,只读记录)。"""

    __slots__ = ("_values", "_series")

    def __init__(self, space, allowed, owner, members, values, series, kind="window"):
        super().__init__(space, allowed, owner, members, kind)
        self._values = dict(values)
        self._series = dict(series)

    def value(
        self,
        name: str,
        mode: str = MODE_MEMBER,
        member: Optional[str] = None,
        owner: Optional[OwnerKey] = None,
    ) -> Any:
        self._check_declared(name, mode)
        self._resolve_owner(name, mode, member, owner)
        key = (name, mode)
        if key not in self._values:
            raise CapabilityError(
                "NO_WINDOW_DATA",
                f"view/{quantity_text(key)}",
                f"判据的读集里 {quantity_text(key)} 在该窗口内没有数据",
            )
        self._record(name, mode, self._owner, self._values[key])
        return self._values[key]

    def raw(self, name: str, mode: str = MODE_MEMBER) -> List[Tuple[float, Any]]:
        """实际读到的窗口(原始序列)。"""
        self._check_declared(name, mode)
        key = (name, mode)
        if key not in self._series:
            raise CapabilityError(
                "NO_WINDOW_DATA",
                f"view/{quantity_text(key)}",
                f"判据的读集里 {quantity_text(key)} 在该窗口内没有数据",
            )
        return list(self._series[key])

    def quantities(self) -> List[str]:
        return [quantity_text(k) for k in sorted(self._allowed)]


# ---- 扩展注册表 --------------------------------------------------------------


class Registry:
    """扩展注册表。**发现与装载归调用方**(系统不维护全局注册表)。"""

    def __init__(self) -> None:
        self._items: Dict[Tuple[str, str], Extension] = {}

    def register(self, ext: Extension) -> Extension:
        self._items[(ext.id, ext.version)] = ext
        return ext

    def get(self, ref: ImplRef) -> Extension:
        ext = self._items.get(ref.key())
        if ext is None:
            raise ContractError(
                "EXTENSION_NOT_REGISTERED",
                f"extension/{ref.id}@{ref.version}",
                f"扩展 {ref.id}@{ref.version} 没有注册",
                suggestion="扩展的发现与装载归调用方",
                detail={"id": ref.id, "version": ref.version},
            )
        return ext

    def has(self, ref: ImplRef) -> bool:
        return ref.key() in self._items

    def identities(self) -> List[Dict[str, str]]:
        return [{"id": e.id, "version": e.version} for e in self._items.values()]


# ---- 运行期调用 + 写侧对账 --------------------------------------------------


def invoke_runtime(
    space: Space,
    ext: Extension,
    fn_id: str,
    declared_writes: Sequence[QuantityKey],
    allowed_reads: Sequence[QuantityKey],
    owner: OwnerKey,
    members: Sequence[str],
    state: Any,
    time: float,
    step: float,
    macro_step: float,
    external: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """调用一次扩展,并做**写侧对账**。

    失败语义:
    * 扩展自己抛错 ⇒ 由调用方按失败策略处理(崩溃分类);
    * 声明写 X 却没写 ⇒ **结构化错误**(语义错误,不是资源失败);
    * 写了没声明的量 ⇒ 结构化错误;
    * 写了别的作用对象 ⇒ 结构化错误。
    """
    view = ScopeView(space, allowed_reads, owner, members, state)
    ctx = CallContext(owner, view, time, step, macro_step, external, None, declared_writes)
    result = ext.run_time(ctx)
    if not isinstance(result, dict):
        raise ContractError(
            "BAD_EXTENSION_RESULT",
            f"function/{fn_id}",
            "扩展返回值必须是字典",
        )
    writes = result.get("writes", [])
    if not isinstance(writes, list):
        raise ContractError(
            "BAD_EXTENSION_RESULT",
            f"function/{fn_id}",
            "扩展返回的 writes 必须是列表",
        )
    performed: List[Dict[str, Any]] = []
    for item in writes:
        if not isinstance(item, dict) or "name" not in item:
            raise ContractError(
                "BAD_EXTENSION_RESULT",
                f"function/{fn_id}",
                "写集更新项必须是 {'name','mode','value'} 形式",
            )
        name = str(item["name"])
        mode = str(item.get("mode", MODE_MEMBER))
        target = item.get("owner")
        if target is None:
            target_owner = owner
        elif isinstance(target, (list, tuple)) and len(target) == 2:
            target_owner = ("pair", tuple(sorted(target)))
        else:
            target_owner = ("member", str(target))
        if target_owner != owner:
            raise ContractError(
                "CROSS_TARGET_WRITE",
                f"function/{fn_id}",
                f"扩展写了不属于本次作用对象的量:{owner_text(target_owner)}",
                detail={"bound": owner_text(owner), "written": owner_text(target_owner)},
            )
        performed.append({"name": name, "mode": mode, "value": item.get("value")})

    declared = {(n, m) for n, m in declared_writes}
    performed_keys = {(w["name"], w["mode"]) for w in performed}
    missing = sorted(declared - performed_keys)
    if missing:
        raise ContractError(
            "WRITE_NOT_PERFORMED",
            f"function/{fn_id}",
            "声明写 " + ", ".join(quantity_text(q) for q in missing) + " 却没写",
            suggestion="写侧对账:声明写 X 必须真写 X",
            detail={"missing": [quantity_text(q) for q in missing]},
        )
    undeclared = sorted(performed_keys - declared)
    if undeclared:
        raise ContractError(
            "UNDECLARED_WRITE",
            f"function/{fn_id}",
            "写了没声明的量:" + ", ".join(quantity_text(q) for q in undeclared),
            detail={"undeclared": [quantity_text(q) for q in undeclared]},
        )
    for w in performed:
        state.write(w["name"], w["mode"], owner, encode_value(w["value"]))
    return {
        "writes": performed,
        "diagnostics": list(result.get("diagnostics", [])),
        "consumed": list(result.get("consumed", [])),
        "ledger": view.ledger,
    }


def invoke_load_time(ext: Extension, params: Dict[str, Any], space_id: str) -> Dict[str, Any]:
    """装载期调用:扩展产出**定义**(成员 / 属性 / 成员变量初值)。"""
    ctx = LoadContext(params, space_id)
    result = ext.load_time(params, ctx)
    if not isinstance(result, dict):
        raise ContractError(
            "BAD_EXTENSION_RESULT",
            f"extension/{ext.id}",
            "装载期扩展返回值必须是字典",
        )
    return result
