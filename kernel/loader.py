"""装载期(A-1):五段解析 · 命名与作用域 · 未知顶层段报错 · 量纲检查 · 读写集完整性。

设计依据:``docs/design/implementation-spec.md`` §4 A-1 · ``docs/design/system-anatomy.md`` §3 ·
ADR-0035(命名与作用域归系统)· J-13 / C2-B3(**未知顶层段 ⇒ 装载期报错**)。

**全部失败都是结构化错误**(分类 + 位置 + 原因 + 建议),不是"跑起来才发现"。

顶层五段(白名单,**段内开放**):
``members`` · ``functions`` · ``attributes`` · ``criteria`` · ``settings``
⇒ 出现白名单以外的顶层段 ⇒ 装载期报错。

量纲检查**只在定义层**(SP-28):程序内的裸数字不拦,只在证据里标"未声明量纲"。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Dict, List, Optional, Set, Tuple

from .definitions import (
    MODE_MEMBER,
    MODE_PAIR,
    AttrDecl,
    AttrInstance,
    Bounds,
    Budget,
    CriterionDecl,
    EnvAssumption,
    FunctionDecl,
    ImplRef,
    Member,
    Pose,
    QuantityKey,
    ReadLedger,
    RecordPolicy,
    Scope,
    Settings,
    Space,
    StepRequest,
    VarDecl,
    VarInstance,
    Window,
    member_owner,
    owner_text,
    pair_owner,
    quantity_text,
)
from .errors import definition_error
from .extensions import Registry, invoke_load_time
from .graph import DependencyGraph
from .predicates import PredicateError, predicate_reads
from .units import DimensionError, parse_dimension

#: 顶层段白名单(未知顶层段 ⇒ 装载期报错)
TOP_LEVEL_SECTIONS = ("members", "functions", "attributes", "criteria", "settings")


class Loader:
    """把一份定义(纯 JSON 数据)装成一个 :class:`Space`。"""

    def __init__(self, registry: Optional[Registry] = None) -> None:
        self.registry = registry or Registry()
        self.diagnostics: List[Dict[str, Any]] = []
        self._raw_members: Dict[str, Dict[str, Any]] = {}

    # -- 入口 ---------------------------------------------------------------

    def load(self, definition: Dict[str, Any], space_id: str = "space") -> Space:
        if not isinstance(definition, dict):
            raise definition_error("BAD_DEFINITION", "<root>", "定义必须是一个对象(纯 JSON)")

        # 1) 未知顶层段 ⇒ 报错(C2-B3 的防回归)
        unknown = sorted(set(definition) - set(TOP_LEVEL_SECTIONS))
        if unknown:
            raise definition_error(
                "UNKNOWN_TOP_LEVEL_SECTION",
                "<root>",
                "未知的顶层段:" + ", ".join(unknown),
                suggestion=f"顶层只有五段:{', '.join(TOP_LEVEL_SECTIONS)};段内字段开放",
                detail={"unknown": unknown, "allowed": list(TOP_LEVEL_SECTIONS)},
            )

        raw_settings = definition.get("settings")
        if raw_settings is None:
            raise definition_error(
                "MISSING_SECTION",
                "settings",
                "缺少『设置』段",
                suggestion="设置段是必填的(步长请求/预算/记录策略/读账阈值)",
            )
        if not isinstance(raw_settings, dict):
            raise definition_error("BAD_SECTION", "settings", "『设置』段必须是对象")

        # 2) 装载期扩展(ADR-0037 的两个调用时机之一):先跑,产出定义
        members_raw, attributes_raw = self._run_load_time(space_id, raw_settings, definition)

        # 3) 解析五段
        settings = self._parse_settings(raw_settings)
        env_map = {e.id: e for e in settings.env_assumptions}
        members = self._parse_members(members_raw, env_map)
        self._raw_members = {
            str(m.get("id")): m for m in members_raw if isinstance(m, dict) and "id" in m
        }
        variables, attributes, pairs = self._parse_quantities(members, attributes_raw)
        functions = self._parse_functions(definition.get("functions", []))
        criteria = self._parse_criteria(definition.get("criteria", []))

        # 4) 命名与作用域:重名 ⇒ 确定诊断
        names = self._build_names(members, functions, criteria)

        # 5) 读写集完整性 → 依赖图(成环 ⇒ 结构化语义错误)→ 写者唯一
        self._check_function_sets(functions, variables, attributes)
        self._check_criterion_sets(criteria, variables, attributes)
        graph = DependencyGraph(functions)
        self._check_writers(functions, variables)
        violations = graph.layer_violations()
        if violations:
            f1, f2, common = violations[0]
            raise definition_error(
                "LAYER_CONFLICT",
                f"functions/{f1}",
                f"同层的两个行为读写集相交:{f1} 与 {f2} 共有 "
                + ", ".join(quantity_text(q) for q in common),
                detail={"pair": [f1, f2], "quantities": [quantity_text(q) for q in common]},
            )

        return Space(
            id=space_id,
            settings=settings,
            members=members,
            variables=variables,
            attributes=attributes,
            pairs=pairs,
            functions=functions,
            criteria=criteria,
            env_assumptions=env_map,
            graph=graph,
            names=names,
            registry=self.registry,
        )

    # -- 装载期扩展 ---------------------------------------------------------

    def _run_load_time(
        self, space_id: str, settings_raw: Dict[str, Any], definition: Dict[str, Any]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """跑装载期扩展,把它们产出的成员/属性并进定义。"""
        entries = settings_raw.get("load_time") or []
        if not isinstance(entries, list):
            raise definition_error("BAD_SECTION", "settings/load_time", "load_time 必须是列表")
        members_raw: List[Dict[str, Any]] = list(definition.get("members") or [])
        attributes_raw: List[Dict[str, Any]] = list(definition.get("attributes") or [])
        for index, entry in enumerate(entries):
            where = f"settings/load_time[{index}]"
            if not isinstance(entry, dict) or "impl" not in entry:
                raise definition_error("BAD_SECTION", where, "装载期扩展声明必须有 impl")
            ref = self._parse_impl(entry["impl"], where + "/impl")
            ext = self.registry.get(ref)
            produced = invoke_load_time(ext, entry.get("params") or {}, space_id)
            members_raw.extend(produced.get("members") or [])
            attributes_raw.extend(produced.get("attributes") or [])
            for member_id, vars_raw in (produced.get("vars") or {}).items():
                for member in members_raw:
                    if member.get("id") == member_id:
                        member.setdefault("vars", {}).update(vars_raw)
        return members_raw, attributes_raw

    # -- 设置段 -------------------------------------------------------------

    def _parse_settings(self, raw: Dict[str, Any]) -> Settings:
        where = "settings"
        envs: List[EnvAssumption] = []
        for index, item in enumerate(raw.get("env_assumptions") or []):
            loc = f"{where}/env_assumptions[{index}]"
            if not isinstance(item, dict) or "id" not in item:
                raise definition_error("BAD_SECTION", loc, "环境假设必须有 id")
            envs.append(EnvAssumption(id=str(item["id"]), description=str(item.get("description", ""))))

        step_requests: List[StepRequest] = []
        for index, item in enumerate(raw.get("step_requests") or []):
            step_requests.append(self._parse_step_request(item, f"{where}/step_requests[{index}]"))

        budget_raw = raw.get("budget")
        if budget_raw is None:
            raise definition_error(
                "MISSING_FIELD",
                f"{where}/budget",
                "缺少预算:必须显式给出上限(步数/时长/调用次数)",
                suggestion="预算不许有默认值",
            )
        if not isinstance(budget_raw, dict):
            raise definition_error("BAD_SECTION", f"{where}/budget", "预算必须是对象")
        budget = Budget(
            max_steps=_optional_int(budget_raw, "max_steps", f"{where}/budget"),
            max_wall_seconds=_optional_number(budget_raw, "max_wall_seconds", f"{where}/budget"),
            max_extension_calls=_optional_int(budget_raw, "max_extension_calls", f"{where}/budget"),
            max_substeps=_optional_int(budget_raw, "max_substeps", f"{where}/budget"),
        )
        if not budget.to_dict():
            raise definition_error(
                "MISSING_FIELD",
                f"{where}/budget",
                "预算至少要给出一条上限(max_steps / max_wall_seconds / max_extension_calls)",
            )

        policy_raw = raw.get("record_policy")
        if policy_raw is None:
            raise definition_error(
                "MISSING_FIELD",
                f"{where}/record_policy",
                "缺少记录策略:U-4 未决,**不许写默认值**",
                suggestion='显式给出 {"mode": "full|delta|sampled|key_events", "block_size": N}',
            )
        if not isinstance(policy_raw, dict):
            raise definition_error("BAD_SECTION", f"{where}/record_policy", "记录策略必须是对象")
        if "mode" not in policy_raw:
            raise definition_error(
                "MISSING_FIELD", f"{where}/record_policy", "记录策略必须显式给出 mode"
            )
        if "block_size" not in policy_raw:
            raise definition_error(
                "MISSING_FIELD", f"{where}/record_policy", "记录策略必须显式给出 block_size"
            )
        mode = str(policy_raw["mode"])
        if mode not in ("full", "delta", "sampled", "key_events"):
            raise definition_error(
                "BAD_VALUE",
                f"{where}/record_policy/mode",
                f"未知的记录策略:{mode}",
                detail={"allowed": ["full", "delta", "sampled", "key_events"]},
            )
        block_size = _required_int(policy_raw, "block_size", f"{where}/record_policy")
        if block_size <= 0:
            raise definition_error(
                "BAD_VALUE", f"{where}/record_policy/block_size", "block_size 必须为正"
            )
        sample_every: Optional[int] = None
        if mode == "sampled":
            sample_every = _required_int(policy_raw, "sample_every", f"{where}/record_policy")
            if sample_every <= 0:
                raise definition_error(
                    "BAD_VALUE", f"{where}/record_policy/sample_every", "sample_every 必须为正"
                )
        policy = RecordPolicy(mode=mode, block_size=block_size, sample_every=sample_every)

        ledger_raw = raw.get("read_ledger")
        if ledger_raw is None:
            raise definition_error(
                "MISSING_FIELD",
                f"{where}/read_ledger",
                "缺少读账阈值:U-5 未决,**不许写默认值**",
                suggestion='显式给出 {"max_entries": N}',
            )
        if not isinstance(ledger_raw, dict):
            raise definition_error("BAD_SECTION", f"{where}/read_ledger", "读账阈值必须是对象")
        if "max_entries" not in ledger_raw:
            raise definition_error(
                "MISSING_FIELD", f"{where}/read_ledger", "读账阈值必须显式给出 max_entries"
            )
        max_entries = _required_int(ledger_raw, "max_entries", f"{where}/read_ledger")
        if max_entries <= 0:
            raise definition_error(
                "BAD_VALUE", f"{where}/read_ledger/max_entries", "max_entries 必须为正"
            )
        ledger = ReadLedger(max_entries=max_entries)

        contact_raw = raw.get("contact")
        contact: Optional[Dict[str, Any]] = None
        if contact_raw is not None:
            if not isinstance(contact_raw, dict) or "impl" not in contact_raw:
                raise definition_error("BAD_SECTION", f"{where}/contact", "接触定义必须有 impl")
            contact = {
                "impl": self._parse_impl(contact_raw["impl"], f"{where}/contact/impl").to_dict(),
                "reads": _parse_quantity_list(contact_raw.get("reads", []), f"{where}/contact/reads"),
            }

        return Settings(
            frame=dict(raw.get("frame") or {}),
            env_assumptions=envs,
            step_requests=step_requests,
            budget=budget,
            record_policy=policy,
            read_ledger=ledger,
            seed=raw.get("seed"),
            parallel=dict(raw.get("parallel") or {}),
            contact=contact,
            params=dict(raw.get("params") or {}),
        )

    def _parse_step_request(self, item: Any, where: str) -> StepRequest:
        if not isinstance(item, dict):
            raise definition_error("BAD_SECTION", where, "步长请求必须是对象")
        for key in ("from", "to", "max_step", "reason"):
            if key not in item:
                raise definition_error("MISSING_FIELD", where, f"步长请求缺少 {key}")
        try:
            start = float(item["from"])
            end = float(item["to"])
            max_step = float(item["max_step"])
        except (TypeError, ValueError):
            raise definition_error("BAD_VALUE", where, "步长请求的 from/to/max_step 必须是数值")
        if max_step <= 0:
            raise definition_error("BAD_VALUE", where + "/max_step", "步长上限必须为正")
        if end <= start:
            raise definition_error("BAD_VALUE", where, "步长请求的区间必须 from < to")
        return StepRequest(start=start, end=end, max_step=max_step, reason=str(item["reason"]))

    # -- 成员段 -------------------------------------------------------------

    def _parse_members(
        self, raw_members: Any, env_map: Dict[str, EnvAssumption]
    ) -> Dict[str, Member]:
        if raw_members is None:
            raw_members = []
        if not isinstance(raw_members, list):
            raise definition_error("BAD_SECTION", "members", "『成员』段必须是列表")
        members: Dict[str, Member] = {}
        for index, item in enumerate(raw_members):
            where = f"members[{index}]"
            if not isinstance(item, dict):
                raise definition_error("BAD_SECTION", where, "成员必须是对象")
            if "id" not in item:
                raise definition_error("MISSING_FIELD", where, "成员必须有 id(身份)")
            mid = str(item["id"])
            if mid in members:
                raise definition_error(
                    "DUPLICATE_NAME", where, f"成员 id 重名:{mid}", detail={"name": mid}
                )
            pose = self._parse_pose(item.get("pose"), where + "/pose")
            env_accept = item.get("env_accept", [])
            if not isinstance(env_accept, list):
                raise definition_error("BAD_SECTION", where + "/env_accept", "env_accept 必须是列表")
            for env_id in env_accept:
                if env_id not in env_map:
                    raise definition_error(
                        "UNKNOWN_ENV_ASSUMPTION",
                        where + "/env_accept",
                        f"成员接受了未声明的环境假设:{env_id}",
                        detail={"env": env_id, "declared": sorted(env_map)},
                    )
            groups = item.get("groups", [])
            if not isinstance(groups, list):
                raise definition_error("BAD_SECTION", where + "/groups", "groups 必须是列表")
            members[mid] = Member(
                id=mid,
                pose=pose,
                env_accept=tuple(str(e) for e in env_accept),
                vars={},
                attrs={},
                bounds=self._parse_bounds(item.get("bounds"), where + "/bounds"),
                groups=tuple(str(g) for g in groups),
            )
        for env in env_map.values():
            env.members_accept = tuple(
                sorted(mid for mid, m in members.items() if env.id in m.env_accept)
            )
        return members

    def _parse_pose(self, raw: Any, where: str) -> Pose:
        if raw is None:
            raise definition_error(
                "MISSING_FIELD",
                where,
                "成员必须有位姿(即使只是采样点)",
                suggestion="位姿是必填的(anatomy §2.4 第 3 条)",
            )
        if not isinstance(raw, dict):
            raise definition_error("BAD_SECTION", where, "位姿必须是对象")
        if "position" not in raw:
            raise definition_error("MISSING_FIELD", where, "位姿缺少 position")
        pos = raw["position"]
        if not isinstance(pos, (list, tuple)) or len(pos) != 3:
            raise definition_error("BAD_VALUE", where + "/position", "position 必须是 3 个分量")
        try:
            position = tuple(float(x) for x in pos)
        except (TypeError, ValueError):
            raise definition_error("BAD_VALUE", where + "/position", "position 必须是数值")
        orientation = None
        if raw.get("orientation") is not None:
            quat = raw["orientation"]
            if not isinstance(quat, (list, tuple)) or len(quat) != 4:
                raise definition_error(
                    "BAD_VALUE", where + "/orientation", "orientation 必须是 4 个分量(四元数)"
                )
            orientation = tuple(float(x) for x in quat)
        return Pose(position=position, orientation=orientation)

    def _parse_bounds(self, raw: Any, where: str) -> Optional[Bounds]:
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise definition_error("BAD_SECTION", where, "包围信息必须是对象")
        if "center" not in raw or "radius" not in raw:
            raise definition_error("MISSING_FIELD", where, "包围信息需要 center 与 radius")
        center = raw["center"]
        if not isinstance(center, (list, tuple)) or len(center) != 3:
            raise definition_error("BAD_VALUE", where + "/center", "center 必须是 3 个分量")
        try:
            return Bounds(center=tuple(float(x) for x in center), radius=float(raw["radius"]))
        except (TypeError, ValueError):
            raise definition_error("BAD_VALUE", where, "包围信息的 center/radius 必须是数值")

    # -- 量(成员变量 + 属性) -------------------------------------------------

    def _parse_quantities(
        self, members: Dict[str, Member], attributes_raw: Any
    ) -> Tuple[Dict[QuantityKey, VarDecl], Dict[QuantityKey, AttrDecl], Dict[Any, str]]:
        variables: Dict[QuantityKey, VarDecl] = {}
        attributes: Dict[QuantityKey, AttrDecl] = {}
        pairs: Dict[Any, str] = {}
        var_instances: Dict[QuantityKey, List[VarInstance]] = {}
        attr_instances: Dict[QuantityKey, List[AttrInstance]] = {}
        var_meta: Dict[QuantityKey, Dict[str, Any]] = {}
        attr_meta: Dict[QuantityKey, Dict[str, Any]] = {}
        seen_owners: Set[Tuple[QuantityKey, Any]] = set()

        for mid, raw in self._raw_members.items():
            if mid not in members:
                continue
            for name, decl_raw in (raw.get("vars") or {}).items():
                where = f"members/{mid}/vars/{name}"
                if not isinstance(decl_raw, dict):
                    raise definition_error("BAD_SECTION", where, "成员变量声明必须是对象")
                owner, mode, target_id = self._parse_owner(decl_raw.get("owner"), mid, where)
                self._check_owner_members(owner, where, members)
                dim = self._parse_dim(decl_raw.get("dim"), where + "/dim")
                qkey = (name, mode)
                if qkey in attr_meta:
                    raise definition_error(
                        "DUPLICATE_QUANTITY",
                        where,
                        f"量 {quantity_text(qkey)} 重复声明",
                        detail={"quantity": quantity_text(qkey)},
                    )
                self._check_new_instance(seen_owners, qkey, owner, where)
                meta = var_meta.setdefault(
                    qkey,
                    {
                        "dim": dim,
                        "dim_text": None if dim is None else dim.text,
                        "writer": decl_raw.get("writer"),
                        "keep": decl_raw.get("keep"),
                    },
                )
                self._check_consistent(meta, dim, decl_raw, qkey, where)
                var_instances.setdefault(qkey, []).append(
                    VarInstance(
                        owner=owner,
                        initial_value=decl_raw.get("value", 0.0),
                        target_id=target_id,
                    )
                )
                if mode == MODE_PAIR:
                    self._register_pair(pairs, owner, target_id, where)
            for name, decl_raw in (raw.get("attrs") or {}).items():
                where = f"members/{mid}/attrs/{name}"
                owner, mode, target_id, attr_source, dim = self._parse_attribute(
                    decl_raw, name, mid, where
                )
                self._check_owner_members(owner, where, members)
                qkey = (name, mode)
                if qkey in var_meta:
                    raise definition_error(
                        "DUPLICATE_QUANTITY", where, f"量 {quantity_text(qkey)} 重复声明"
                    )
                self._check_new_instance(seen_owners, qkey, owner, where)
                meta = attr_meta.setdefault(
                    qkey,
                    {
                        "dim": dim,
                        "dim_text": None if dim is None else dim.text,
                        "source": attr_source,
                    },
                )
                self._check_consistent_attr(meta, dim, attr_source, qkey, where)
                attr_instances.setdefault(qkey, []).append(
                    AttrInstance(owner=owner, value=decl_raw.get("value"), target_id=target_id)
                )
                if mode == MODE_PAIR:
                    self._register_pair(pairs, owner, target_id, where)

        if attributes_raw is None:
            attributes_raw = []
        if not isinstance(attributes_raw, list):
            raise definition_error("BAD_SECTION", "attributes", "『属性』段必须是列表")
        for index, item in enumerate(attributes_raw):
            where = f"attributes[{index}]"
            if not isinstance(item, dict) or "name" not in item:
                raise definition_error("BAD_SECTION", where, "属性必须有 name")
            name = str(item["name"])
            owner, mode, target_id = self._parse_owner(item.get("owner"), None, where)
            self._check_owner_members(owner, where, members)
            qkey = (name, mode)
            if qkey in var_meta:
                raise definition_error(
                    "DUPLICATE_QUANTITY", where, f"量 {quantity_text(qkey)} 重复声明"
                )
            self._check_new_instance(seen_owners, qkey, owner, where)
            dim = self._parse_dim(item.get("dim"), where + "/dim")
            source = item.get("source")
            if not isinstance(source, dict) or "id" not in source or "version" not in source:
                raise definition_error(
                    "MISSING_FIELD",
                    where + "/source",
                    "属性必须有来源(扩展身份 + 版本)",
                    detail={"name": name},
                )
            attr_source = {"id": str(source["id"]), "version": str(source["version"])}
            meta = attr_meta.setdefault(
                qkey,
                {
                    "dim": dim,
                    "dim_text": None if dim is None else dim.text,
                    "source": attr_source,
                },
            )
            self._check_consistent_attr(meta, dim, attr_source, qkey, where)
            attr_instances.setdefault(qkey, []).append(
                AttrInstance(owner=owner, value=item.get("value"), target_id=target_id)
            )
            if mode == MODE_PAIR:
                self._register_pair(pairs, owner, target_id, where)

        for qkey, instances in var_instances.items():
            meta = var_meta[qkey]
            variables[qkey] = VarDecl(
                name=qkey[0],
                mode=qkey[1],
                dim=meta["dim"],
                dim_text=meta["dim_text"],
                writer=meta["writer"],
                keep=meta["keep"],
                instances=tuple(instances),
            )
        for qkey, instances in attr_instances.items():
            meta = attr_meta[qkey]
            attributes[qkey] = AttrDecl(
                name=qkey[0],
                mode=qkey[1],
                dim=meta["dim"],
                dim_text=meta["dim_text"],
                source=meta["source"],
                instances=tuple(instances),
            )
        return variables, attributes, pairs

    def _check_new_instance(
        self, seen: Set[Tuple[QuantityKey, Any]], qkey: QuantityKey, owner: Any, where: str
    ) -> None:
        """同一个 (量名, 归属模式) 的**同一归属键**只能声明一次。"""
        key = (qkey, owner)
        if key in seen:
            raise definition_error(
                "DUPLICATE_QUANTITY",
                where,
                f"量 {quantity_text(qkey)} 在归属键 {owner_text(owner)} 上重复声明",
                detail={"quantity": quantity_text(qkey), "owner": owner_text(owner)},
            )
        seen.add(key)

    def _check_consistent(
        self, meta: Dict[str, Any], dim: Any, decl_raw: Dict[str, Any], qkey: QuantityKey, where: str
    ) -> None:
        """同一个 (量名, 归属模式) 的多次声明必须一致(量纲/写者/是否记录)。"""
        if meta["dim"] is None and dim is not None:
            meta["dim"] = dim
            meta["dim_text"] = dim.text
        elif meta["dim"] is not None and dim is not None and not meta["dim"].compatible_with(dim):
            raise definition_error(
                "DIMENSION_MISMATCH",
                where,
                f"同一个量 {quantity_text(qkey)} 被声明成了两种不相容的量纲:"
                f"{meta['dim'].text} 与 {dim.text}",
                detail={"quantity": quantity_text(qkey)},
            )
        if decl_raw.get("writer") is not None:
            if meta["writer"] is None:
                meta["writer"] = decl_raw["writer"]
            elif meta["writer"] != decl_raw["writer"]:
                raise definition_error(
                    "WRITER_MISMATCH",
                    where,
                    f"同一个量 {quantity_text(qkey)} 被声明了两个写者:"
                    f"{meta['writer']} 与 {decl_raw['writer']}",
                )
        if decl_raw.get("keep") is not None:
            if meta["keep"] is None:
                meta["keep"] = decl_raw["keep"]
            elif meta["keep"] != decl_raw["keep"]:
                raise definition_error(
                    "KEEP_MISMATCH",
                    where,
                    f"同一个量 {quantity_text(qkey)} 的『是否记录』声明不一致",
                )

    def _check_consistent_attr(
        self, meta: Dict[str, Any], dim: Any, source: Dict[str, Any], qkey: QuantityKey, where: str
    ) -> None:
        if meta["dim"] is None and dim is not None:
            meta["dim"] = dim
            meta["dim_text"] = dim.text
        elif meta["dim"] is not None and dim is not None and not meta["dim"].compatible_with(dim):
            raise definition_error(
                "DIMENSION_MISMATCH",
                where,
                f"同一个量 {quantity_text(qkey)} 被声明成了两种不相容的量纲:"
                f"{meta['dim'].text} 与 {dim.text}",
            )
        if meta["source"] != source:
            raise definition_error(
                "SOURCE_MISMATCH",
                where,
                f"同一个量 {quantity_text(qkey)} 被声明了两个来源",
                detail={"declared": meta["source"], "other": source},
            )

    def _check_owner_members(self, owner: Any, where: str, members: Dict[str, Member]) -> None:
        if owner[0] == "member":
            if owner[1] not in members:
                raise definition_error(
                    "UNKNOWN_MEMBER",
                    where + "/owner",
                    f"归属键指向不存在的成员:{owner[1]}",
                    detail={"member": owner[1]},
                )
        else:
            for mid in owner[1]:
                if mid not in members:
                    raise definition_error(
                        "UNKNOWN_MEMBER",
                        where + "/owner",
                        f"归属键指向不存在的成员:{mid}",
                        detail={"member": mid},
                    )

    def _register_pair(self, pairs: Dict[Any, str], owner: Any, target_id: Optional[str], where: str) -> None:
        if not target_id:
            raise definition_error(
                "MISSING_TARGET_ID",
                where,
                "成员对的归属键必须带一个**外部给定**的标识(A20)",
                suggestion="作用对象标识由外部给定且在批量内稳定;系统不现造",
            )
        existing = pairs.get(owner)
        if existing is not None and existing != target_id:
            raise definition_error(
                "INCONSISTENT_TARGET_ID",
                where,
                f"同一个成员对给了两个标识:{existing} 与 {target_id}",
            )
        pairs[owner] = target_id

    def _parse_owner(
        self, raw: Any, default_member: Optional[str], where: str
    ) -> Tuple[Any, str, Optional[str]]:
        """解析归属键:一个成员 或 一对成员(+ 外部给定标识)。"""
        if raw is None:
            if default_member is None:
                raise definition_error(
                    "MISSING_FIELD", where + "/owner", "必须有归属键(owner):一个成员 或 一对成员"
                )
            return member_owner(default_member), MODE_MEMBER, None
        if isinstance(raw, str):
            return member_owner(raw), MODE_MEMBER, None
        if not isinstance(raw, dict):
            raise definition_error("BAD_SECTION", where + "/owner", "owner 必须是字符串或对象")
        if "pair" in raw:
            pair = raw["pair"]
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                raise definition_error("BAD_VALUE", where + "/owner/pair", "pair 必须是两个成员 id")
            a, b = str(pair[0]), str(pair[1])
            if a == b:
                raise definition_error("BAD_VALUE", where + "/owner/pair", "成员对的两个成员不能相同")
            target_id = raw.get("id")
            return pair_owner(a, b), MODE_PAIR, (str(target_id) if target_id is not None else None)
        if "member" in raw:
            return member_owner(str(raw["member"])), MODE_MEMBER, None
        raise definition_error(
            "BAD_SECTION", where + "/owner", "owner 必须是 {member:…} 或 {pair: […], id:…}"
        )

    def _parse_attribute(
        self, raw: Any, name: str, default_member: str, where: str
    ) -> Tuple[Any, str, Optional[str], Dict[str, Any], Any]:
        if not isinstance(raw, dict):
            raise definition_error("BAD_SECTION", where, "属性声明必须是对象")
        owner, mode, target_id = self._parse_owner(raw.get("owner"), default_member, where)
        dim = self._parse_dim(raw.get("dim"), where + "/dim")
        source = raw.get("source")
        if not isinstance(source, dict) or "id" not in source or "version" not in source:
            raise definition_error(
                "MISSING_FIELD", where + "/source", "属性必须有来源(扩展身份 + 版本)"
            )
        return (
            owner,
            mode,
            target_id,
            {"id": str(source["id"]), "version": str(source["version"])},
            dim,
        )

    def _parse_dim(self, raw: Any, where: str) -> Optional[Any]:
        if raw is None:
            return None
        try:
            return parse_dimension(str(raw))
        except DimensionError as exc:
            raise definition_error("BAD_DIMENSION", where, f"量纲无法解析:{exc}")

    # -- 函数段 -------------------------------------------------------------

    def _parse_functions(self, raw_functions: Any) -> Dict[str, FunctionDecl]:
        if raw_functions is None:
            raw_functions = []
        if not isinstance(raw_functions, list):
            raise definition_error("BAD_SECTION", "functions", "『函数』段必须是列表")
        functions: Dict[str, FunctionDecl] = {}
        for index, item in enumerate(raw_functions):
            where = f"functions[{index}]"
            if not isinstance(item, dict):
                raise definition_error("BAD_SECTION", where, "函数必须是对象")
            for key in ("id", "impl", "scope", "reads", "writes"):
                if key not in item:
                    raise definition_error("MISSING_FIELD", where, f"函数缺少 {key}")
            fid = str(item["id"])
            if fid in functions:
                raise definition_error("DUPLICATE_NAME", where, f"函数 id 重名:{fid}")
            functions[fid] = FunctionDecl(
                id=fid,
                impl=self._parse_impl(item["impl"], where + "/impl"),
                scope=self._parse_scope(item["scope"], where + "/scope"),
                reads=_parse_quantity_list(item["reads"], where + "/reads"),
                writes=_parse_quantity_list(item["writes"], where + "/writes"),
                time_scope=self._parse_time_scope(item.get("time_scope"), where + "/time_scope"),
                res=item.get("res"),
                step_req=(
                    None
                    if item.get("step_req") is None
                    else self._parse_step_request(item["step_req"], where + "/step_req")
                ),
                failure_policy=self._parse_failure_policy(item.get("failure_policy"), where),
            )
        return functions

    def _parse_failure_policy(self, raw: Any, where: str) -> str:
        policy = str(raw if raw is not None else "abort")
        if policy not in ("abort", "continue"):
            raise definition_error(
                "BAD_VALUE",
                where + "/failure_policy",
                f"未知的失败策略:{policy}",
                detail={"allowed": ["abort", "continue"]},
            )
        return policy

    def _parse_impl(self, raw: Any, where: str) -> ImplRef:
        if not isinstance(raw, dict) or "id" not in raw or "version" not in raw:
            raise definition_error("MISSING_FIELD", where, "实现引用必须有 id 与 version")
        deployment = str(raw.get("deployment", "inproc"))
        if deployment not in ("inproc", "ipc", "remote"):
            raise definition_error(
                "BAD_VALUE",
                where + "/deployment",
                f"未知的部署形态:{deployment}",
                detail={"allowed": ["inproc", "ipc", "remote"]},
            )
        return ImplRef(id=str(raw["id"]), version=str(raw["version"]), deployment=deployment)

    def _parse_scope(self, raw: Any, where: str) -> Scope:
        if not isinstance(raw, dict):
            raise definition_error("BAD_SECTION", where, "作用域必须是对象")
        kind = str(raw.get("kind", "member"))
        if kind not in (MODE_MEMBER, MODE_PAIR):
            raise definition_error(
                "BAD_VALUE",
                where + "/kind",
                f"未知的作用对象类别:{kind}",
                detail={"allowed": [MODE_MEMBER, MODE_PAIR]},
            )
        predicate = raw.get("predicate", {"op": "always"})
        try:
            predicate_reads(predicate)
        except PredicateError as exc:
            raise definition_error(
                "BAD_PREDICATE", where + "/predicate", f"作用域谓词不合法:{exc}"
            )
        return Scope(kind=kind, predicate=predicate)

    def _parse_time_scope(self, raw: Any, where: str) -> Tuple[Tuple[float, float], ...]:
        if raw is None or raw == "always":
            return ()
        if not isinstance(raw, list):
            raise definition_error("BAD_SECTION", where, "时间作用域必须是区间列表或 'always'")
        out: List[Tuple[float, float]] = []
        for index, item in enumerate(raw):
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                raise definition_error(
                    "BAD_VALUE", f"{where}[{index}]", "时间区间必须是 [from, to]"
                )
            try:
                start, end = float(item[0]), float(item[1])
            except (TypeError, ValueError):
                raise definition_error(
                    "BAD_VALUE", f"{where}[{index}]", "时间区间端点必须是数值"
                )
            if end <= start:
                raise definition_error("BAD_VALUE", f"{where}[{index}]", "时间区间必须 from < to")
            out.append((start, end))
        return tuple(out)

    # -- 判据段 -------------------------------------------------------------

    def _parse_criteria(self, raw_criteria: Any) -> Dict[str, CriterionDecl]:
        if raw_criteria is None:
            raw_criteria = []
        if not isinstance(raw_criteria, list):
            raise definition_error("BAD_SECTION", "criteria", "『判据』段必须是列表")
        criteria: Dict[str, CriterionDecl] = {}
        for index, item in enumerate(raw_criteria):
            where = f"criteria[{index}]"
            if not isinstance(item, dict):
                raise definition_error("BAD_SECTION", where, "判据必须是对象")
            for key in ("id", "impl", "reads", "window", "agg"):
                if key not in item:
                    raise definition_error("MISSING_FIELD", where, f"判据缺少 {key}")
            cid = str(item["id"])
            if cid in criteria:
                raise definition_error("DUPLICATE_NAME", where, f"判据 id 重名:{cid}")
            params = dict(item.get("params") or {})
            threshold = None
            if "threshold" in params:
                thr = params["threshold"]
                if not isinstance(thr, dict) or "value" not in thr:
                    raise definition_error(
                        "BAD_SECTION",
                        where + "/params/threshold",
                        "threshold 必须写成 {'value':…, 'dim':…}",
                    )
                threshold = {"value": thr["value"], "dim": thr.get("dim")}
            criteria[cid] = CriterionDecl(
                id=cid,
                impl=self._parse_impl(item["impl"], where + "/impl"),
                reads=_parse_quantity_list(item["reads"], where + "/reads"),
                window=self._parse_window(item["window"], where + "/window"),
                agg=self._parse_agg(item["agg"], where + "/agg"),
                params=params,
                threshold=threshold,
            )
        return criteria

    def _parse_agg(self, raw: Any, where: str) -> str:
        agg = str(raw)
        if agg not in ("max", "min", "last", "mean", "percentile"):
            raise definition_error(
                "BAD_VALUE",
                where,
                f"未知的聚合方式:{agg}",
                detail={"allowed": ["max", "min", "last", "mean", "percentile"]},
            )
        return agg

    def _parse_window(self, raw: Any, where: str) -> Window:
        if isinstance(raw, str):
            raw = {"kind": raw}
        if not isinstance(raw, dict) or "kind" not in raw:
            raise definition_error(
                "BAD_SECTION", where, "取值口径必须给出 kind(final/full/interval)"
            )
        kind = str(raw["kind"])
        if kind not in ("final", "full", "interval"):
            raise definition_error(
                "BAD_VALUE",
                where + "/kind",
                f"未知的窗口:{kind}",
                detail={"allowed": ["final", "full", "interval"]},
            )
        start = raw.get("from", raw.get("start"))
        end = raw.get("to", raw.get("end"))
        if kind == "interval" and (start is None or end is None):
            raise definition_error("MISSING_FIELD", where, "interval 窗口必须给出 from/to")
        return Window(
            kind=kind,
            start=None if start is None else float(start),
            end=None if end is None else float(end),
        )

    # -- 命名与作用域 -------------------------------------------------------

    def _build_names(
        self,
        members: Dict[str, Member],
        functions: Dict[str, FunctionDecl],
        criteria: Dict[str, CriterionDecl],
    ) -> Dict[str, str]:
        names: Dict[str, str] = {}
        collisions: List[str] = []
        for kind, table in (("member", members), ("function", functions), ("criterion", criteria)):
            for name in table:
                if name in names:
                    collisions.append(f"{name}({names[name]} 与 {kind})")
                else:
                    names[name] = kind
        if collisions:
            raise definition_error(
                "DUPLICATE_NAME",
                "<names>",
                "命名空间里重名:" + ", ".join(sorted(collisions)),
                suggestion="名字在空间内唯一;深层命名用点分(库.组件.端口)",
                detail={"collisions": sorted(collisions)},
            )
        return names

    # -- 写者唯一 + 读写集完整性 -------------------------------------------

    def _check_writers(
        self, functions: Dict[str, FunctionDecl], variables: Dict[QuantityKey, VarDecl]
    ) -> None:
        writers: Dict[QuantityKey, List[str]] = {}
        for fid, fn in functions.items():
            for qkey in fn.writes:
                writers.setdefault(qkey, []).append(fid)
        for qkey, decl in sorted(variables.items()):
            who = sorted(writers.get(qkey, []))
            if not who:
                raise definition_error(
                    "NO_WRITER",
                    f"members/{decl.name}",
                    f"成员变量 {quantity_text(qkey)} 没有写者",
                    suggestion="成员变量必须有唯一写者;不变的量请声明成属性",
                    detail={"quantity": quantity_text(qkey)},
                )
            if len(who) > 1:
                raise definition_error(
                    "DUPLICATE_WRITER",
                    f"members/{decl.name}",
                    f"成员变量 {quantity_text(qkey)} 有多个写者:{', '.join(who)}",
                    detail={"quantity": quantity_text(qkey), "writers": who},
                )
            if decl.writer is not None and decl.writer != who[0]:
                raise definition_error(
                    "WRITER_MISMATCH",
                    f"members/{decl.name}",
                    f"成员变量 {quantity_text(qkey)} 声明的写者是 {decl.writer},"
                    f"但实际写它的是 {who[0]}",
                    detail={"declared": decl.writer, "actual": who[0]},
                )

    def _check_function_sets(
        self,
        functions: Dict[str, FunctionDecl],
        variables: Dict[QuantityKey, VarDecl],
        attributes: Dict[QuantityKey, AttrDecl],
    ) -> None:
        known: Set[QuantityKey] = set(variables) | set(attributes)
        for fid, fn in sorted(functions.items()):
            for qkey in fn.reads:
                if qkey not in known:
                    raise definition_error(
                        "UNDECLARED_READ",
                        f"functions/{fid}/reads",
                        f"读集里有没声明的量:{quantity_text(qkey)}",
                        suggestion="读也要声明(写侧对账的另一半)",
                        detail={"quantity": quantity_text(qkey)},
                    )
            for qkey in fn.writes:
                if qkey not in known:
                    raise definition_error(
                        "UNDECLARED_WRITE",
                        f"functions/{fid}/writes",
                        f"写集里有没声明的量:{quantity_text(qkey)}",
                        detail={"quantity": quantity_text(qkey)},
                    )
                if qkey in attributes:
                    raise definition_error(
                        "ATTRIBUTE_WRITE",
                        f"functions/{fid}/writes",
                        f"属性只读,不能写:{quantity_text(qkey)}",
                        detail={"quantity": quantity_text(qkey)},
                    )
            try:
                pred_reads = predicate_reads(fn.scope.predicate)
            except PredicateError as exc:
                raise definition_error(
                    "BAD_PREDICATE", f"functions/{fid}/scope", f"作用域谓词不合法:{exc}"
                )
            for qkey in pred_reads:
                if qkey not in fn.reads:
                    raise definition_error(
                        "PREDICATE_READ_NOT_DECLARED",
                        f"functions/{fid}/scope/predicate",
                        f"作用域谓词读了没声明的量:{quantity_text(qkey)}",
                        suggestion="谓词读的量必须写进函数的读集",
                        detail={"quantity": quantity_text(qkey)},
                    )
                if qkey[1] != fn.scope.kind:
                    raise definition_error(
                        "PREDICATE_MODE_MISMATCH",
                        f"functions/{fid}/scope/predicate",
                        f"作用域谓词读了 {quantity_text(qkey)},与作用域类别({fn.scope.kind})不符",
                        detail={"quantity": quantity_text(qkey), "scope_kind": fn.scope.kind},
                    )

    def _check_criterion_sets(
        self,
        criteria: Dict[str, CriterionDecl],
        variables: Dict[QuantityKey, VarDecl],
        attributes: Dict[QuantityKey, AttrDecl],
    ) -> None:
        known: Set[QuantityKey] = set(variables) | set(attributes)
        for cid, crit in sorted(criteria.items()):
            for qkey in crit.reads:
                if qkey not in known:
                    raise definition_error(
                        "UNDECLARED_READ",
                        f"criteria/{cid}/reads",
                        f"判据读集里有没声明的量:{quantity_text(qkey)}",
                        detail={"quantity": quantity_text(qkey)},
                    )
            if crit.threshold is not None and crit.threshold.get("dim"):
                thr_dim = parse_dimension(str(crit.threshold["dim"]))
                for qkey in crit.reads:
                    decl = variables.get(qkey) or attributes.get(qkey)
                    if decl is None or decl.dim is None:
                        continue
                    if not decl.dim.compatible_with(thr_dim):
                        raise definition_error(
                            "DIMENSION_MISMATCH",
                            f"criteria/{cid}/params/threshold",
                            f"量纲不匹配:阈值 {thr_dim.text} 与 "
                            f"{quantity_text(qkey)}({decl.dim.text}) 不相容",
                            suggestion="量纲只在定义层检查:请把单位改成相容的",
                            detail={
                                "threshold": thr_dim.text,
                                "quantity": quantity_text(qkey),
                                "quantity_dim": decl.dim.text,
                            },
                        )


def load_space(
    definition: Dict[str, Any],
    registry: Optional[Registry] = None,
    space_id: str = "space",
) -> Space:
    """装载一份定义 ⇒ 空间。**失败一律是结构化错误。**"""
    return Loader(registry).load(definition, space_id)


# ---- 装载期的参数覆盖(A-10 / anatomy §3.6) ----------------------------------
#
# **覆盖只在装载期做**:运行期属性只读 ⇒ 覆盖 = 生成一份新的具体定义(新的 Space)。
# 覆盖**只改属性值** ⇒ 读写集不变 ⇒ **依赖图可以复用**(anatomy §3.6 第 3 条)。
#
# 覆盖键的写法:**(量名, 归属键)** —— 也就是状态寻址唯一的说法(逐量交换用的也是它):
#     ``<量名>@<归属模式>:<作用对象标识>``   例:``nominal_gap@pair:face_03``

#: 覆盖键的写法(写进错误信息里)
OVERRIDE_KEY_HINT = "<量名>@<归属模式>:<作用对象标识>"


def parse_override_key(key: str, where: str) -> Tuple[str, str, str]:
    """把一条覆盖的键拆成 ``(量名, 归属模式, 作用对象标识)``。

    * ``:`` 取**第一个** —— 作用对象标识由外部给定,可能带 ``:``;
    * ``@`` 取**最后一个** —— 量名可能带 ``@``;
    * 归属模式只有 ``member`` / ``pair`` 两种。
    """
    spec, sep, target = key.partition(":")
    name, sep2, mode = spec.rpartition("@")
    if not sep or not target or not sep2 or not name or not mode:
        raise definition_error(
            "OVERRIDE_BAD_KEY",
            where,
            f"覆盖键必须写成 {OVERRIDE_KEY_HINT}:{key}",
            suggestion="例:nominal_gap@pair:face_03",
            detail={"key": key},
        )
    if mode not in (MODE_MEMBER, MODE_PAIR):
        raise definition_error(
            "OVERRIDE_BAD_KEY",
            where,
            f"归属模式只有 member / pair:{mode}",
            detail={"key": key, "mode": mode},
        )
    return name, mode, target


def _check_override_value(current: Any, new_value: Any, where: str, quantity: str, target: str) -> None:
    """覆盖值的类型必须与属性现在的类型相容。"""
    if isinstance(current, str):
        ok = isinstance(new_value, str)
    elif isinstance(current, (int, float)) and not isinstance(current, bool):
        ok = isinstance(new_value, (int, float)) and not isinstance(new_value, bool)
    elif current is None:
        ok = isinstance(new_value, (int, float)) and not isinstance(new_value, bool)
    else:
        ok = False
    if not ok:
        raise definition_error(
            "OVERRIDE_BAD_VALUE",
            where,
            f"覆盖值与属性 {quantity} 现在的类型不相容",
            detail={"quantity": quantity, "target": target},
        )


def apply_overrides(
    space: Space, overrides: Dict[str, Any], where: str = "<request>/params"
) -> Space:
    """**装载期**把覆盖套到属性值上 ⇒ 生成一份新的 Space。

    * 覆盖**只改属性值** ⇒ 读写集不变 ⇒ 依赖图可复用;
    * 属性仍然**只读** —— 运行期写属性照样报错(不变量 2);
    * 覆盖值进出处 ⇒ 换覆盖 ⇒ 出处必不同(G-2)。
    """
    if not overrides:
        return space
    attributes = dict(space.attributes)
    for key in sorted(overrides):
        name, mode, target = parse_override_key(str(key), where)
        qkey = (name, mode)
        decl = attributes.get(qkey)
        if decl is None:
            if qkey in space.variables:
                raise definition_error(
                    "OVERRIDE_NOT_ATTRIBUTE",
                    where,
                    f"覆盖只能改属性值:{quantity_text(qkey)} 是成员变量",
                    suggestion="参数是属性;运行期要变的量必须是成员变量(有唯一写者)",
                    detail={"quantity": quantity_text(qkey)},
                )
            raise definition_error(
                "OVERRIDE_UNKNOWN_QUANTITY",
                where,
                f"没有这个量:{quantity_text(qkey)}",
                detail={"quantity": quantity_text(qkey)},
            )
        owner = space.target_by_id(target)
        if owner is None:
            raise definition_error(
                "OVERRIDE_UNKNOWN_TARGET",
                where,
                f"作用对象标识不存在:{target}",
                suggestion="作用对象标识必须外部给定(A20)",
                detail={"target": target},
            )
        if owner[0] != mode:
            raise definition_error(
                "OVERRIDE_UNKNOWN_TARGET",
                where,
                f"作用对象 {target} 不是 {mode} 级的",
                detail={"target": target, "mode": mode, "owner_mode": owner[0]},
            )
        new_value = overrides[key]
        _check_override_value(
            decl.value_of(owner), new_value, where, quantity_text(qkey), target
        )
        instances = tuple(
            AttrInstance(
                owner=inst.owner,
                value=(new_value if inst.owner == owner else inst.value),
                target_id=inst.target_id,
            )
            for inst in decl.instances
        )
        attributes[qkey] = replace(decl, instances=instances)
    return replace(space, attributes=attributes)


def _parse_quantity_list(raw: Any, where: str) -> Tuple[QuantityKey, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise definition_error("BAD_SECTION", where, "读集/写集必须是列表")
    out: List[QuantityKey] = []
    for index, item in enumerate(raw):
        loc = f"{where}[{index}]"
        if isinstance(item, str):
            name, mode = item, MODE_MEMBER
        elif isinstance(item, dict):
            if "name" not in item:
                raise definition_error("MISSING_FIELD", loc, "读集/写集条目必须有 name")
            name = str(item["name"])
            mode = str(item.get("mode", MODE_MEMBER))
        else:
            raise definition_error("BAD_SECTION", loc, "读集/写集条目必须是字符串或对象")
        if mode not in (MODE_MEMBER, MODE_PAIR):
            raise definition_error(
                "BAD_VALUE",
                loc + "/mode",
                f"未知的归属模式:{mode}",
                detail={"allowed": [MODE_MEMBER, MODE_PAIR]},
            )
        key = (name, mode)
        if key in out:
            raise definition_error(
                "DUPLICATE_ENTRY", loc, f"读集/写集里有重复项:{quantity_text(key)}"
            )
        out.append(key)
    return tuple(out)


def _required_int(raw: Dict[str, Any], key: str, where: str) -> int:
    if key not in raw:
        raise definition_error("MISSING_FIELD", where, f"缺少 {key}")
    try:
        return int(raw[key])
    except (TypeError, ValueError):
        raise definition_error("BAD_VALUE", where + "/" + key, f"{key} 必须是整数")


def _optional_int(raw: Dict[str, Any], key: str, where: str) -> Optional[int]:
    if key not in raw or raw[key] is None:
        return None
    try:
        return int(raw[key])
    except (TypeError, ValueError):
        raise definition_error("BAD_VALUE", where + "/" + key, f"{key} 必须是整数")


def _optional_number(raw: Dict[str, Any], key: str, where: str) -> Optional[float]:
    if key not in raw or raw[key] is None:
        return None
    try:
        return float(raw[key])
    except (TypeError, ValueError):
        raise definition_error("BAD_VALUE", where + "/" + key, f"{key} 必须是数值")
