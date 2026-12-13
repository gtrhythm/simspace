#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""零件接口/类型层机检 —— `simspace-part-interfaces/1.0`。

**这一层解决什么**:库条目靠**量名字符串**与零件对话 ⇒ 新零件量名一变就接不上物理。
本层给出显式的接口:**类型 = 标准量名 + 量纲 + 归属(member/pair)**;
`models/interfaces.json` 是「类型 → 库条目」的绑定表 ⇒ 零件显式声明类型后,
挂在该类型上的库条目自动成为它可用的物理。

**读四处真源**:
  ① `kernel-rs/src/units.rs`            —— 量纲口径(`Dimension::parse` 的基单位/导出单位/前缀表)
  ② `kernel-rs/src/interfaces/interfaces.json` —— 类型定义(标准量名 + 量纲 + 归属)
  ③ `kernel-rs/src/interfaces/mod.rs`    —— 同一份定义的 Rust 常量孪生
  ④ `models/catalog.json`               —— 库条目(id@version / scope / reads / writes)
  ⑤ `models/interfaces.json`            —— 类型 → 库条目 绑定表

**检查项**(★ 每一条都比「两处」,不是自己跟自己比):
  C1  类型定义合法:量名合法且类型内唯一 · 量纲能按 `units.rs` 的口径解析 · 归属 ∈ {member,pair}
  C1b 类型定义的两处副本(JSON ⇄ Rust 常量)逐条一致
  C1c **绑定表的两处副本**(`models/interfaces.json` ⇄ Rust 常量 `BINDINGS`)逐条一致
  C2  绑定表引用的每个 `id@version` 必须存在于 `models/catalog.json`
  C3  每个类型至少被一个条目覆盖(空壳类型 ⇒ 红)· 被声明的条目必须挂在至少一个类型下
  C4  ★ **反向检查**:条目的 `reads`/`writes` 里出现的量名必须属于该类型的量表
  C5  条目 scope=member 时,不得写成员对(pair)归属的量
  C6  同一个量名在两个类型里出现时,量纲必须一致
  C7  被挂接的条目必须 `supported=true`(不可交付的条目不进接口面,ADR-0054 决策 4)
  C8  (WARN)条目的 `unit` 应与该类型量表里某个量的量纲相容 —— 登记面与源头不一致的观察
  C9  ★ **空间级**:空间里声明了类型的成员 ⇒ 它自动挂接的条目**必须存在**、
      且**接口需求**(实例级:该成员/该成员对是否真的声明了那些量)必须满足
  C10 ★ **空间级**:类型声明自动挂上的函数与空间里**手写**的函数**写集重叠**
      ⇒ 报 `DUPLICATE_WRITER`(与装载器 `kernel-rs/src/loader.rs` 的红**同码同因**)

**用法**:
  python3 tools/validate/check_interfaces.py            # 跑全部检查(退出码 0/1/2)
  python3 tools/validate/check_interfaces.py --selftest  # 自证检查本身有效(负向测试)
  python3 tools/validate/check_interfaces.py --json      # 机器可读输出

退出码:0 = 通过;1 = 有检查项失败;2 = 输入文件读不到。
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

REL_UNITS = os.path.join("kernel-rs", "src", "units.rs")
REL_IFACE_JSON = os.path.join("kernel-rs", "src", "interfaces", "interfaces.json")
REL_IFACE_RS = os.path.join("kernel-rs", "src", "interfaces", "mod.rs")
REL_BINDING = os.path.join("models", "interfaces.json")
REL_CATALOG = os.path.join("models", "catalog.json")

SCHEMA_TYPES = "simspace-part-interfaces/1.0"
SCHEMA_BINDING = "simspace-part-interfaces-binding/1.0"

NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
SCOPES = ("member", "pair")

# ★ **空间目录**(空间级检查 C9/C10 扫这些文件)
REL_APPS = "apps"

# ★ **样例空间**(自证用:负向⑫/⑬ 改它)
REL_SPACE_SAMPLE = os.path.join("apps", "laser-engraver", "demos", "auto-attach-axis.json")


# ---------------------------------------------------------------- 输入读取 ----

class Missing(Exception):
    """输入文件读不到(退出码 2)。"""


def _read(root, rel):
    path = os.path.join(root, rel)
    if not os.path.exists(path):
        raise Missing("文件不存在: %s" % os.path.join(rel))
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _read_json(root, rel):
    text = _read(root, rel)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise Missing("%s 不是合法 JSON: %s" % (rel, exc))


# ------------------------------------------------- units.rs 的口径(唯一真源) --

def extract_units_tables(text):
    """从 `kernel-rs/src/units.rs` 逐字提取三张表(机检不自带单位表 ⇒ 不会与源码漂移)。

    ★ 对应源码:`BASE_UNITS`(基单位 → 量纲名)· `DERIVED_UNITS`(导出单位 → (表达式, 比例))
      · `PREFIXES`(前缀 → 比例)。
    """
    def block(name):
        m = re.search(r"pub const %s:[^=]*=\s*\[(.*?)\];" % name, text, re.S)
        if not m:
            raise Missing("units.rs 里找不到 %s 表(口径提取失败)" % name)
        return m.group(1)

    base = re.findall(r'\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\)', block("BASE_UNITS"))
    derived = re.findall(
        r'\(\s*"([^"]+)"\s*,\s*\(\s*"([^"]+)"\s*,\s*([0-9.eE+\-]+)\s*\)\s*\)',
        block("DERIVED_UNITS"),
    )
    prefixes = re.findall(r'\(\s*"([^"]+)"\s*,\s*([0-9.eE+\-]+)\s*\)', block("PREFIXES"))
    if not base or not derived or not prefixes:
        raise Missing("units.rs 的单位表提取为空(口径提取失败)")
    return {
        "base": [(u, n) for u, n in base],
        "derived": [(u, e, float(s)) for u, e, s in derived],
        "prefixes": [(p, float(s)) for p, s in prefixes],
    }


class DimensionError(Exception):
    """量纲解析失败(口径与 `units.rs::Dimension::parse` 一致 ⇒ 同样的错)。"""


def _unit_exponents(name, tables):
    """`units.rs::unit_exponents` 的逐字移植。"""
    for unit, _ in tables["base"]:
        if unit == name:
            return [(name, 1)], 1.0
    for unit, expr, factor in tables["derived"]:
        if unit == name:
            exponents, _ = _parse_expression(expr, tables)
            return exponents, factor
    chars = list(name)
    for plen in (2, 1):
        if len(chars) <= plen:
            continue
        prefix = "".join(chars[:plen])
        rest = "".join(chars[plen:])
        for p, scale in tables["prefixes"]:
            if p == prefix and any(u == rest for u, _ in tables["base"]):
                return [(rest, 1)], scale
    if len(chars) > 1:
        prefix = chars[0]
        rest = "".join(chars[1:])
        for p, scale in tables["prefixes"]:
            if p == prefix:
                for unit, expr, factor in tables["derived"]:
                    if unit == rest:
                        exponents, _ = _parse_expression(expr, tables)
                        return exponents, scale * factor
    raise DimensionError('未知单位 "%s"' % name)


def _parse_expression(raw, tables):
    """`units.rs::parse_expression` 的逐字移植。"""
    exponents = {}
    scale = 1.0
    for index, part in enumerate(raw.split("/")):
        sign = 1 if index == 0 else -1
        part = part.strip().strip("()").strip()
        if not part:
            raise DimensionError('量纲 "%s" 解析失败:空的除数项' % raw)
        for factor in part.split("*"):
            factor = factor.strip().strip("()").strip()
            if not factor:
                raise DimensionError('量纲 "%s" 解析失败:空的因子' % raw)
            if "^" in factor:
                name, _, power_text = factor.partition("^")
                name = name.strip()
                try:
                    power = int(power_text.strip())
                except ValueError:
                    raise DimensionError('因子 "%s" 的指数不是整数' % factor)
            else:
                name, power = factor, 1
            unit_exp, unit_scale = _unit_exponents(name, tables)
            for base, exp in unit_exp:
                exponents[base] = exponents.get(base, 0) + sign * exp * power
            scale *= unit_scale ** (sign * power)
    # ★ 与源码一致:BTreeMap 的零指数项**保留**(源码只在 merge_exponents 里剔除)
    items = sorted(exponents.items())
    return items, scale


def parse_dimension(text, tables):
    """`units.rs::Dimension::parse` 的逐字移植(只返回指数向量与比例)。"""
    raw = (text or "").strip()
    if not raw or raw in ("1", "-"):
        return [], 1.0
    return _parse_expression(raw, tables)


def dimension_key(text, tables):
    """量纲的**规范化**键(去零指数)⇒ 用于『相容』比较。

    ★ 为什么要规范化:源码的 `exponents` 是 BTreeMap 的原样向量,`"N/m"` 会留下
      `("m", 0)` ⇒ 与 `"kg/(m*s^2)"` 逐字不相等(源码 `compatible_with` 的口径)。
      本机检比较的是**物理相容性**(去零 + 比比例),比源码的逐字相等更宽一格。
    """
    exponents, scale = parse_dimension(text, tables)
    items = tuple(sorted((b, e) for b, e in exponents if e != 0))
    return (items, round(scale, 12))


# ------------------------------------------------------------ 类型定义读取 ----

def load_types(root):
    data = _read_json(root, REL_IFACE_JSON)
    return data


def load_rust_types(root):
    """从 `kernel-rs/src/interfaces/mod.rs` 读 Rust 常量孪生(正则;不执行 Rust)。"""
    text = _read(root, REL_IFACE_RS)
    out = []
    for block in text.split("PartInterface {")[1:]:
        block = block.split("}],\n")[0] if "}],\n" in block else block
        ident = re.search(r'id:\s*"([^"]+)"', block)
        title = re.search(r'title:\s*"([^"]+)"', block)
        scope = re.search(r'scope:\s*"([^"]+)"', block)
        if not ident or not title or not scope:
            continue
        quantities = []
        for q in re.finditer(
            r'Quantity\s*\{\s*name:\s*"([^"]+)"\s*,\s*dimension:\s*"([^"]+)"\s*,'
            r'\s*scope:\s*"([^"]+)"\s*\}',
            block,
        ):
            quantities.append({"name": q.group(1), "dimension": q.group(2), "scope": q.group(3)})
        out.append(
            {
                "id": ident.group(1),
                "title": title.group(1),
                "scope": scope.group(1),
                "quantities": quantities,
            }
        )
    return out


def load_binding(root):
    data = _read_json(root, REL_BINDING)
    return data


def load_rust_bindings(root):
    """从 `kernel-rs/src/interfaces/mod.rs` 读绑定表的 **Rust 常量孪生**(`BINDINGS`)。

    ★ 与 `models/interfaces.json` 的 `types[].entries[].ref` 必须**逐条一致**(C1c 核对)。
    """
    text = _read(root, REL_IFACE_RS)
    start = text.find("pub const BINDINGS")
    if start < 0:
        raise Missing("interfaces/mod.rs 里找不到 BINDINGS 常量(绑定表孪生缺失)")
    end = text.find("];", start)
    block = text[start:end if end > 0 else len(text)]
    out = []
    for m in re.finditer(
        r'Binding\s*\{\s*type_id:\s*"([^"]+)"\s*,\s*entry_id:\s*"([^"]+)"\s*,'
        r'\s*entry_version:\s*"([^"]+)"\s*\}',
        block,
    ):
        out.append((m.group(1), m.group(2), m.group(3)))
    if not out:
        raise Missing("interfaces/mod.rs 的 BINDINGS 常量是空的(绑定表孪生缺失)")
    return out


def load_catalog(root):
    data = _read_json(root, REL_CATALOG)
    return {(e["id"], e["version"]): e for e in data["entries"]}


# --------------------------------------------------- 空间级(挂接)的机检镜像 ----

def find_spaces(root):
    """仓库里全部的空间定义文件(相对路径,排序)。"""
    out = []
    apps = os.path.join(root, REL_APPS)
    if not os.path.isdir(apps):
        return out
    for app in sorted(os.listdir(apps)):
        space_dir = os.path.join(apps, app, "space")
        if not os.path.isdir(space_dir):
            continue
        for name in sorted(os.listdir(space_dir)):
            if name.endswith(".json"):
                out.append(os.path.join(REL_APPS, app, "space", name))
    return out


def _demo_spaces(root):
    """demo 目录里的空间定义(挂接样例;相对路径,排序)。

    ★ 与 `find_spaces` 同口径进 C9/C10:样例空间是**活机检**的一部分
      (挂接样例坏了 ⇒ 主检查就红),不是只给自证用的死文件。
    """
    out = []
    apps = os.path.join(root, REL_APPS)
    if not os.path.isdir(apps):
        return out
    for app in sorted(os.listdir(apps)):
        demo_dir = os.path.join(apps, app, "demos")
        if not os.path.isdir(demo_dir):
            continue
        for name in sorted(os.listdir(demo_dir)):
            if name.endswith(".json"):
                out.append(os.path.join(REL_APPS, app, "demos", name))
    return out


def _owner_of(spec, default_member, pairs):
    """一个声明的归属键 ⇒ `(模式, 归属标识)`;`mode=None` ⇒ 归属不合法(跳过)。"""
    owner = spec.get("owner") if isinstance(spec, dict) else None
    if owner is None:
        if default_member is None:
            return (None, None)
        return ("member", default_member)
    if isinstance(owner, str):
        return ("member", owner)
    if isinstance(owner, dict):
        if "pair" in owner:
            members = owner.get("pair") or []
            pair_id = owner.get("id") or "+".join(sorted(members))
            pairs[pair_id] = tuple(sorted(members))
            return ("pair", pair_id)
        if "member" in owner:
            return ("member", owner["member"])
    return (None, None)


def space_quantities(space):
    """空间里声明的量 ⇒ `((名, 模式) → {"owners": set, "kinds": set})` + 成员对表。

    * `owners`:拥有这个量的归属标识(成员 id / 成员对 id);
    * `kinds`:`var`(成员变量,可写)/ `attr`(属性,只读)。
    """
    owners = {}
    pairs = {}

    def record(name, mode, owner_id, kind):
        key = (name, mode)
        entry = owners.setdefault(key, {"owners": set(), "kinds": set()})
        entry["owners"].add(owner_id)
        entry["kinds"].add(kind)

    for member in space.get("members") or []:
        mid = member.get("id")
        for kind in ("vars", "attrs"):
            for name, spec in (member.get(kind) or {}).items():
                mode, owner_id = _owner_of(spec, mid, pairs)
                if mode is None:
                    continue
                record(name, mode, owner_id, "var" if kind == "vars" else "attr")
    for item in space.get("attributes") or []:
        name = item.get("name")
        mode, owner_id = _owner_of(item, None, pairs)
        if mode is None or not name:
            continue
        record(name, mode, owner_id, "attr")
    return owners, pairs


def _function_writes(space):
    """空间里**手写**函数的写集 ⇒ `[(函数 id, 量名@模式)]`。"""
    out = []
    for function in space.get("functions") or []:
        fid = function.get("id", "?")
        for item in function.get("writes") or []:
            if isinstance(item, str):
                out.append((fid, "%s@member" % item))
            elif isinstance(item, dict):
                out.append((fid, "%s@%s" % (item.get("name"), item.get("mode", "member"))))
    return out


def space_attach_report(space, type_table, binding_index, catalog, where_):
    """**装载期挂接的机检镜像**(与 `kernel-rs/src/loader.rs` 的挂接逻辑同口径)。

    ⇒ 返回 `(attached, errors)`:
      - `attached`:自动挂上的函数 `[(函数 id, 类型, 读集, 写集)]`;
      - `errors`:**C9**(接口需求不满足)/ **C10**(与手写函数写集重叠)。
    """
    errors = []
    attached = []
    owners, pairs = space_quantities(space)
    hand_written = _function_writes(space)

    # ---- 1) 类型声明 -------------------------------------------------------
    declarations = []
    for member in space.get("members") or []:
        type_id = member.get("type")
        if type_id is None:
            continue
        declarations.append((member.get("id"), type_id))
    if not declarations:
        return attached, errors

    def owns(name, mode, owner_id):
        entry = owners.get((name, mode))
        return bool(entry) and owner_id in entry["owners"]

    def is_var(name, mode, owner_id):
        entry = owners.get((name, mode))
        return bool(entry) and "var" in entry["kinds"] and owner_id in entry["owners"]

    for type_id in sorted(set(t for _, t in declarations)):
        if type_id not in type_table:
            for mid, tid in declarations:
                if tid == type_id:
                    errors.append(
                        "C9 · 空间 %s:成员 %s 声明了未知的零件类型 %s"
                        % (where_, mid, type_id)
                    )
            continue
        table = type_table[type_id]
        members_of_type = [mid for mid, tid in declarations if tid == type_id]
        for (eid, ever) in binding_index.get(type_id, []):
            entry = catalog.get((eid, ever))
            if entry is None:
                # C2 已经报过(条目不存在)⇒ 这里不重复报
                continue
            scope = entry.get("scope")
            reads = list(entry.get("reads") or [])
            writes = list(entry.get("writes") or [])
            function_id = "attach.%s.%s" % (eid, type_id)
            # 条目的量名必须在类型量表里(C4 已经查过类型级)⇒ 这里取归属模式
            def mode_of(name):
                meta = table.get(name)
                return meta["scope"] if meta else None

            if scope == "member":
                missing = []
                for name in reads + writes:
                    mode = mode_of(name)
                    if mode != "member":
                        continue
                    for mid in members_of_type:
                        if not owns(name, mode, mid):
                            missing.append("%s@%s(成员 %s 没声明)" % (name, mode, mid))
                        elif name in writes and not is_var(name, mode, mid):
                            missing.append(
                                "%s@%s(成员 %s 上是属性,只读)" % (name, mode, mid)
                            )
                if missing:
                    errors.append(
                        "C9 · 空间 %s:类型 %s 的条目 %s@%s 的接口需求不满足:%s"
                        % (where_, type_id, eid, ever, "; ".join(sorted(set(missing))))
                    )
                    continue
            elif scope == "pair":
                # 候选成员对:含声明该类型的成员、且满足接口需求
                qualifying = []
                for pair_id, members in sorted(pairs.items()):
                    if not (set(members) & set(members_of_type)):
                        continue
                    ok = True
                    for name in reads + writes:
                        mode = mode_of(name)
                        if mode == "pair":
                            if not owns(name, mode, pair_id):
                                ok = False
                                break
                        elif mode == "member":
                            if not any(owns(name, mode, m) for m in members):
                                ok = False
                                break
                    if ok:
                        qualifying.append(pair_id)
                if not qualifying:
                    errors.append(
                        "C9 · 空间 %s:类型 %s 的对级条目 %s@%s 在空间里没有满足接口需求的成员对"
                        % (where_, type_id, eid, ever)
                    )
                    continue
            else:
                # declaration / mixed ⇒ 不能挂接(装载器也会报红)
                errors.append(
                    "C9 · 空间 %s:类型 %s 的条目 %s@%s 的作用域是 %s,不能挂接"
                    % (where_, type_id, eid, ever, scope)
                )
                continue
            # ---- 挂上了 ⇒ 与手写函数比写集(ADR-0057:写者唯一)----------------
            attached_writes = []
            for name in writes:
                mode = mode_of(name)
                if mode:
                    attached_writes.append("%s@%s" % (name, mode))
            for fid, quantity in hand_written:
                if quantity in attached_writes:
                    errors.append(
                        "C10 · 空间 %s:自动挂接的函数 %s 与手写函数 %s 写同一个量 %s"
                        " ⇒ DUPLICATE_WRITER(写者唯一)"
                        % (where_, function_id, fid, quantity)
                    )
            attached.append((function_id, type_id, list(reads), list(writes)))
    return attached, errors


# ------------------------------------------------------------------ 检查 ----

def run_checks(root):
    """跑全部检查;返回 `(errors, warns, notes)`。errors 非空 ⇒ 退出码 1。"""
    errors, warns, notes = [], [], []

    units_text = _read(root, REL_UNITS)
    tables = extract_units_tables(units_text)
    types_doc = load_types(root)
    rust_types = load_rust_types(root)
    binding = load_binding(root)
    catalog = load_catalog(root)
    rust_bindings = load_rust_bindings(root)

    # ---- C1 · 类型定义合法 --------------------------------------------------
    if types_doc.get("schema") != SCHEMA_TYPES:
        errors.append("C1 · 类型定义 schema 应为 %s(实得 %r)" % (SCHEMA_TYPES, types_doc.get("schema")))
    if binding.get("schema") != SCHEMA_BINDING:
        errors.append("C1 · 绑定表 schema 应为 %s(实得 %r)" % (SCHEMA_BINDING, binding.get("schema")))

    types = types_doc.get("types", [])
    if not types:
        errors.append("C1 · 类型定义里一个类型都没有")
    seen_type_ids = set()
    type_table = {}       # type_id -> {name: {"dimension":..., "scope":...}}
    for itf in types:
        tid = itf.get("id", "?")
        if not NAME_RE.match(tid or ""):
            errors.append("C1 · 类型 id %r 非法(口径:小写字母开头的 snake_case)" % tid)
        if tid in seen_type_ids:
            errors.append("C1 · 类型 id %s 重复" % tid)
        seen_type_ids.add(tid)
        quantities = itf.get("quantities", [])
        if not quantities:
            errors.append("C1 · 类型 %s 的量表是空的(空壳类型)" % tid)
        table = {}
        for q in quantities:
            name = q.get("name", "")
            dim = q.get("dimension", "")
            scope = q.get("scope", "")
            if not NAME_RE.match(name or ""):
                errors.append("C1 · 类型 %s 的量名 %r 非法(口径:小写字母开头的 snake_case)" % (tid, name))
            if name in table:
                errors.append("C1 · 类型 %s 的量名 %s 重复" % (tid, name))
            if not (dim or "").strip():
                # ★ 空串在 units.rs 口径里会被当成"无量纲"⇒ 必须单独拦
                errors.append("C1 · 类型 %s 的量 %s 没写量纲" % (tid, name))
            else:
                try:
                    parse_dimension(dim, tables)
                except DimensionError as exc:
                    errors.append(
                        "C1 · 类型 %s 的量 %s 的量纲 %r 无法按 units.rs 口径解析: %s" % (tid, name, dim, exc)
                    )
            if scope not in SCOPES:
                errors.append("C1 · 类型 %s 的量 %s 的归属 %r 非法(只能是 member/pair)" % (tid, name, scope))
            table[name] = {"dimension": dim, "scope": scope}
        type_table[tid] = table

    # ---- C1b · 两处副本(JSON ⇄ Rust 常量)逐条一致 --------------------------
    rust_by_id = {t["id"]: t for t in rust_types}
    json_by_id = {t["id"]: t for t in types}
    if set(rust_by_id) != set(json_by_id):
        errors.append(
            "C1b · 类型集合两处不一致:JSON %s ⇄ Rust %s"
            % (sorted(json_by_id), sorted(rust_by_id))
        )
    for tid in sorted(set(json_by_id) & set(rust_by_id)):
        j, r = json_by_id[tid], rust_by_id[tid]
        if j.get("scope") != r.get("scope"):
            errors.append("C1b · 类型 %s 的归属两处不一致:JSON %r ⇄ Rust %r" % (tid, j.get("scope"), r.get("scope")))
        jq = [(q.get("name"), q.get("dimension"), q.get("scope")) for q in j.get("quantities", [])]
        rq = [(q.get("name"), q.get("dimension"), q.get("scope")) for q in r.get("quantities", [])]
        if jq != rq:
            only_json = [x for x in jq if x not in rq]
            only_rust = [x for x in rq if x not in jq]
            errors.append(
                "C1b · 类型 %s 的量表两处不一致(仅 JSON:%s · 仅 Rust:%s)" % (tid, only_json, only_rust)
            )

    # ---- C6 · 同名量在两个类型里量纲必须一致 --------------------------------
    dim_seen = {}
    for tid, table in type_table.items():
        for name, meta in table.items():
            if name in dim_seen and dim_seen[name][1] != meta["dimension"]:
                errors.append(
                    "C6 · 量 %s 在类型 %s(%s)与 %s(%s)里量纲不一致"
                    % (name, dim_seen[name][0], dim_seen[name][1], tid, meta["dimension"])
                )
            else:
                dim_seen[name] = (tid, meta["dimension"])

    # ---- 绑定表结构 ---------------------------------------------------------
    bound = {}          # type_id -> [ (id, version) ]
    bound_entries = {}  # (id, version) -> [type_id]
    for block in binding.get("types", []):
        tid = block.get("type", "?")
        refs = block.get("entries", [])
        if tid not in type_table:
            errors.append("C2 · 绑定表引用了未定义的类型 %s" % tid)
            continue
        if not refs:
            errors.append("C3 · 类型 %s 一个条目都没有(空壳类型)" % tid)
        bound[tid] = []
        for ref in refs:
            if isinstance(ref, str):
                ref_id, _, ref_note = ref, "", ""
            else:
                ref_id, ref_note = ref.get("ref", ""), ref.get("note", "")
            if "@" not in ref_id:
                errors.append("C2 · 绑定表里的 %r 不是 id@version 形式" % ref_id)
                continue
            eid, _, ever = ref_id.partition("@")
            bound[tid].append((eid, ever))
            bound_entries.setdefault((eid, ever), []).append(tid)

    # ---- C2 · 引用的条目必须存在于 catalog ---------------------------------
    for (eid, ever) in sorted(bound_entries):
        if (eid, ever) not in catalog:
            errors.append("C2 · 绑定表引用的条目 %s@%s 在 models/catalog.json 里不存在" % (eid, ever))

    # ---- C3 · 顶层声明但没挂到任何类型的条目 -------------------------------
    for ref in binding.get("entries", []) or []:
        rid = ref if isinstance(ref, str) else ref.get("ref", "")
        eid, _, ever = rid.partition("@")
        if (eid, ever) not in bound_entries:
            errors.append("C3 · 条目 %s@%s 被声明了,但不属于任何类型(接不到任何零件)" % (eid, ever))

    # ---- C4 ★ 反向检查:条目的量名必须在该类型的量表里 ----------------------
    for tid, refs in sorted(bound.items()):
        table = type_table.get(tid, {})
        for (eid, ever) in refs:
            entry = catalog.get((eid, ever))
            if entry is None:
                continue        # C2 已经报过
            for name in list(entry.get("reads") or []) + list(entry.get("writes") or []):
                if name not in table:
                    errors.append(
                        "C4 · 条目 %s@%s 被声明为 %s 可用,但它的量名 %r 不在该类型的量表里"
                        % (eid, ever, tid, name)
                    )

    # ---- C5 · member 条目不得写 pair 归属的量 ------------------------------
    for tid, refs in sorted(bound.items()):
        table = type_table.get(tid, {})
        for (eid, ever) in refs:
            entry = catalog.get((eid, ever))
            if entry is None:
                continue
            if entry.get("scope") != "member":
                continue
            for name in entry.get("writes") or []:
                meta = table.get(name)
                if meta and meta["scope"] == "pair":
                    errors.append(
                        "C5 · 条目 %s@%s 的 scope=member,但它写的量 %r 在类型 %s 里是 pair 归属"
                        % (eid, ever, name, tid)
                    )

    # ---- C7 · 被挂接的条目必须 supported ------------------------------------
    for (eid, ever), tids in sorted(bound_entries.items()):
        entry = catalog.get((eid, ever))
        if entry is None:
            continue
        if not entry.get("supported"):
            errors.append(
                "C7 · 条目 %s@%s 的 supported=false(不可交付),不能挂进接口面(ADR-0054 决策 4)"
                % (eid, ever)
            )

    # ---- C8 · (WARN)条目的 unit 与类型量表的量纲是否相容 --------------------
    for tid, refs in sorted(bound.items()):
        table = type_table.get(tid, {})
        keys = set()
        for meta in table.values():
            try:
                keys.add(dimension_key(meta["dimension"], tables))
            except DimensionError:
                continue
        for (eid, ever) in refs:
            entry = catalog.get((eid, ever))
            if entry is None:
                continue
            unit = (entry.get("unit") or "").replace("·", "*")
            if not unit:
                continue
            try:
                key = dimension_key(unit, tables)
            except DimensionError:
                warns.append("C8 · 条目 %s@%s 的 unit=%r 无法按 units.rs 口径解析" % (eid, ever, unit))
                continue
            if key not in keys:
                warns.append(
                    "C8 · 条目 %s@%s 登记的 unit=%r 与类型 %s 的量表里任何量的量纲都不相容"
                    % (eid, ever, unit, tid)
                )

    # ---- 覆盖度观察(不是失败) ---------------------------------------------
    unbound = sorted(k for k in catalog if k not in bound_entries and catalog[k].get("supported"))
    notes.append(
        "覆盖度:类型 %d 个 · 挂接条目 %d 条 · catalog 里 supported 且未挂接的条目 %d 条(未挂接 ≠ 错)"
        % (len(types), len(bound_entries), len(unbound))
    )

    # ---- C1c · 绑定表的两处副本(models/interfaces.json ⇄ Rust BINDINGS)------
    #   装载器读的是 Rust 那份(编译期就位)⇒ 两处不一致 ⇒ 装载器挂的与文档说的不是一回事。
    json_bindings = []
    for tid, refs in sorted(bound.items()):
        for (eid, ever) in refs:
            json_bindings.append((tid, eid, ever))
    if sorted(rust_bindings) != sorted(json_bindings):
        only_json = [x for x in json_bindings if x not in rust_bindings]
        only_rust = [x for x in rust_bindings if x not in json_bindings]
        errors.append(
            "C1c · 绑定表两处不一致(仅 models/interfaces.json:%s · 仅 Rust BINDINGS:%s)"
            % (only_json, only_rust)
        )

    # ---- C9 / C10 · 空间级:类型声明 ⇒ 自动挂接 ⇒ 冲突 ---------------------
    binding_index = {tid: list(refs) for tid, refs in bound.items()}
    attached_total = 0
    for relative in find_spaces(root) + _demo_spaces(root):
        path = os.path.join(root, relative)
        try:
            with open(path, encoding="utf-8") as fh:
                space = json.load(fh)
        except ValueError as exc:
            errors.append("C9 · 空间 %s 不是合法 JSON: %s" % (relative, exc))
            continue
        attached, space_errors = space_attach_report(
            space, type_table, binding_index, catalog, relative
        )
        errors.extend(space_errors)
        attached_total += len(attached)
        for function_id, type_id, reads, writes in attached:
            notes.append(
                "挂接:空间 %s 的类型 %s ⇒ %s(读 %d 量 · 写 %d 量)"
                % (relative, type_id, function_id, len(reads), len(writes))
            )
    if attached_total:
        notes.append("空间级挂接:共 %d 条自动挂接的函数(声明了类型的成员才有)" % attached_total)

    return errors, warns, notes


# --------------------------------------------------------------- 自证(负向) --

# ★ 这些期望值是**真跑 Rust**得到的(units.rs 的 Dimension::parse),用来证明
#   本文件里的 Python 移植与 Rust 实现逐值一致 —— 不是自己跟自己比。
GOLDEN_DIMENSIONS = [
    ("1", [], 1.0),
    ("m", [("m", 1)], 1.0),
    ("s", [("s", 1)], 1.0),
    ("N", [("kg", 1), ("m", 1), ("s", -2)], 1.0),
    ("mm", [("m", 1)], 0.001),
    ("kg*m^2", [("kg", 1), ("m", 2)], 1.0),
    ("N*m", [("kg", 1), ("m", 2), ("s", -2)], 1.0),
    ("N*m*s", [("kg", 1), ("m", 2), ("s", -1)], 1.0),
    ("s^-1", [("s", -1)], 1.0),
    ("s^-2", [("s", -2)], 1.0),
    ("m^-1", [("m", -1)], 1.0),
    ("K^-1", [("K", -1)], 1.0),
    ("A", [("A", 1)], 1.0),
    ("Pa", [("kg", 1), ("m", -1), ("s", -2)], 1.0),
    ("W", [("kg", 1), ("m", 2), ("s", -3)], 1.0),
    ("K", [("K", 1)], 1.0),
    ("K/W", [("K", 1), ("kg", -1), ("m", -2), ("s", 3)], 1.0),
    ("m/s", [("m", 1), ("s", -1)], 1.0),
    ("m/s^2", [("m", 1), ("s", -2)], 1.0),
    ("m^2", [("m", 2)], 1.0),
    ("m/N", [("kg", -1), ("m", 0), ("s", 2)], 1.0),
    ("kg*m^2/(A*s^3)", [("A", -1), ("kg", 1), ("m", 2), ("s", -3)], 1.0),
    ("kg*m^2/(A^2*s^3)", [("A", -2), ("kg", 1), ("m", 2), ("s", -3)], 1.0),
    ("kg*m^2/(A*s^2)", [("A", -1), ("kg", 1), ("m", 2), ("s", -2)], 1.0),
]

GOLDEN_REJECTED = ["rad", "deg", "1/s", "Hz", "banana", "m^", "N*"]


def _stage(root, tmp):
    """把输入文件复制到临时根目录(自证用)。"""
    for rel in (REL_UNITS, REL_IFACE_JSON, REL_IFACE_RS, REL_BINDING, REL_CATALOG):
        dst = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(root, rel), dst)
    # ★ 空间定义(空间级检查 C9/C10 用)—— space/ 与 demos/ 都要搬,
    #   否则负向⑫/⑬ 改 demos 样例时会因文件缺失直接崩(而不是红在预期检查项)。
    for rel in find_spaces(root) + _demo_spaces(root):
        dst = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(root, rel), dst)


def _mutate_json(root, rel, fn):
    path = os.path.join(root, rel)
    data = json.load(open(path, encoding="utf-8"))
    fn(data)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def _mutate_text(root, rel, old, new):
    path = os.path.join(root, rel)
    text = open(path, encoding="utf-8").read()
    assert old in text, "自证脚本自身的前提不成立(%s 里找不到 %r)" % (rel, old)
    open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))


def selftest(root):
    """自证:每个负向测试都必须让检查**变红**,且红在**预期的检查项**上。"""
    results = []

    def case(name, expect_prefix, mutate):
        """跑一个负向测试:变异一份副本 ⇒ 必须**变红**,且红在预期的检查项上。"""
        tmp = tempfile.mkdtemp(prefix="check_interfaces_selftest_")
        try:
            _stage(root, tmp)
            mutate(tmp)
            errors, _warns, _notes = run_checks(tmp)
            hit = [e for e in errors if e.startswith(expect_prefix)]
            ok = bool(hit)
            results.append((name, expect_prefix, ok, errors, hit))
            return ok
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 0 · 量纲口径:Python 移植与 Rust 的真值逐条一致 --------------------
    tables = extract_units_tables(_read(root, REL_UNITS))
    golden_ok = True
    golden_detail = []
    for text, exponents, scale in GOLDEN_DIMENSIONS:
        got_e, got_s = parse_dimension(text, tables)
        if got_e != exponents or abs(got_s - scale) > 1e-15:
            golden_ok = False
            golden_detail.append("%s: 实得 %s/%s,期望 %s/%s" % (text, got_e, got_s, exponents, scale))
    for text in GOLDEN_REJECTED:
        try:
            parse_dimension(text, tables)
            golden_ok = False
            golden_detail.append("%s: 应当被拒绝,却解析成功" % text)
        except DimensionError:
            pass
    results.append(
        (
            "量纲口径移植:与 Rust 真值逐条一致(%d 条 + %d 条应拒)" % (len(GOLDEN_DIMENSIONS), len(GOLDEN_REJECTED)),
            "GOLDEN",
            golden_ok,
            golden_detail,
            golden_detail,
        )
    )

    # ---- 1 · 改量纲(不可解析) ⇒ C1 红 --------------------------------------
    def m1(tmp):
        def fn(data):
            for q in data["types"][1]["quantities"]:
                if q["name"] == "pos_target":
                    q["dimension"] = "banana"
        _mutate_json(tmp, REL_IFACE_JSON, fn)

    case("负向①:把 pos_target 的量纲改成不可解析的 banana", "C1", m1)

    # ---- 2 · 改量纲(可解析,但与 Rust 孪生不一致) ⇒ C1b 红 -------------------
    def m2(tmp):
        def fn(data):
            for q in data["types"][0]["quantities"]:
                if q["name"] == "theta":
                    q["dimension"] = "N"
        _mutate_json(tmp, REL_IFACE_JSON, fn)

    case("负向②:把 theta 的量纲改成 N(可解析,但两处副本不一致)", "C1b", m2)

    # ---- 3 · 删条目(类型变空壳) ⇒ C3 红 ------------------------------------
    def m3(tmp):
        def fn(data):
            for block in data["types"]:
                if block["type"] == "heat_source":
                    block["entries"] = []      # 条目被删光 ⇒ 空壳类型
        _mutate_json(tmp, REL_BINDING, fn)

    case("负向③:把 heat_source 的条目删光(类型变空壳)", "C3", m3)

    # ---- 3b · 量纲写成空串 ⇒ C1 红(空串在 units.rs 口径里=无量纲,必须单独拦) --
    def m3b(tmp):
        def fn(data):
            for q in data["types"][1]["quantities"]:
                if q["name"] == "cmd_vel":
                    q["dimension"] = ""
        _mutate_json(tmp, REL_IFACE_JSON, fn)

    case("负向③b:把 cmd_vel 的量纲写成空串", "C1", m3b)

    # ---- 4 · 引用不存在的版本 ⇒ C2 红 --------------------------------------
    def m4(tmp):
        _mutate_text(tmp, REL_BINDING, "gear.rotary_drive@1.0", "gear.rotary_drive@9.9")

    case("负向④:引用不存在的版本 gear.rotary_drive@9.9", "C2", m4)

    # ---- 5 · 引用不存在的条目 id ⇒ C2 红 -----------------------------------
    def m5(tmp):
        _mutate_text(tmp, REL_BINDING, "mech.spring@1.0", "mech.no_such_spring@1.0")

    case("负向⑤:引用不存在的条目 mech.no_such_spring@1.0", "C2", m5)

    # ---- 6 · 从 catalog 里删掉条目 ⇒ C2 红 --------------------------------
    def m6(tmp):
        def fn(data):
            data["entries"] = [e for e in data["entries"] if e["id"] != "mech.spring"]
        _mutate_json(tmp, REL_CATALOG, fn)

    case("负向⑥:从 catalog.json 里删掉 mech.spring", "C2", m6)

    # ---- 7 · 反向检查:挂一个量名不在表里的条目 ⇒ C4 红 ---------------------
    def m7(tmp):
        def fn(data):
            for block in data["types"]:
                if block["type"] == "contact_body":
                    block["entries"].append({"ref": "le.axis_closed_loop@1.0", "note": "故意的"})
        _mutate_json(tmp, REL_BINDING, fn)

    case("负向⑦:把 le.axis_closed_loop 挂到 contact_body(它的量不在该类型量表里)", "C4", m7)

    # ---- 8 · 顶层声明但不挂接 ⇒ C3 红 --------------------------------------
    def m8(tmp):
        def fn(data):
            data["entries"] = [{"ref": "mech.finger_pad@1.0", "note": "声明了但没挂类型"}]
        _mutate_json(tmp, REL_BINDING, fn)

    case("负向⑧:顶层声明 mech.finger_pad 但不挂到任何类型", "C3", m8)

    # ---- 9 · 挂接不可交付条目 ⇒ C7 红 --------------------------------------
    def m9(tmp):
        def fn(data):
            for e in data["entries"]:
                if e["id"] == "mech.spring":
                    e["supported"] = False
                    e["supported_reason"] = "自证用"
        _mutate_json(tmp, REL_CATALOG, fn)

    case("负向⑨:把 mech.spring 改成 supported=false 还挂接", "C7", m9)

    # ---- 10 · member 条目写 pair 归属的量 ⇒ C5 红 --------------------------
    def m10(tmp):
        # 把 seat_shift 的归属改成 pair,再把 member 作用域的 asm.seat_shift 挂到 contact_body
        # ⇒ 它写的 seat_shift 是 pair 归属 ⇒ C5 红(C4 仍然通过:seat_shift 在量表里)
        def fn_types(data):
            for itf in data["types"]:
                if itf["id"] == "contact_body":
                    for q in itf["quantities"]:
                        if q["name"] == "seat_shift":
                            q["scope"] = "pair"
        _mutate_json(tmp, REL_IFACE_JSON, fn_types)

        def fn_binding(data):
            for block in data["types"]:
                if block["type"] == "contact_body":
                    block["entries"].append({"ref": "asm.seat_shift@1.0", "note": "故意的"})
        _mutate_json(tmp, REL_BINDING, fn_binding)

    case("负向⑩:member 条目 asm.seat_shift 写 pair 归属的量 seat_shift", "C5", m10)

    # ---- 11 · 绑定表孪生漂移 ⇒ C1c 红 --------------------------------------
    def m11(tmp):
        _mutate_text(
            tmp,
            REL_IFACE_RS,
            'entry_id: "mech.motor"',
            'entry_id: "mech.not_the_motor"',
        )

    case("负向⑪:改 Rust BINDINGS 孪生(绑定表两处副本不一致)", "C1c", m11)

    # ---- 12 · 空间里类型声明的接口需求不满足 ⇒ C9 红 ----------------------
    def m12(tmp):
        def fn(data):
            for member in data.get("members") or []:
                if member.get("id") == "spindle":
                    attrs = member.get("attrs") or {}
                    attrs.pop("omega", None)
                    member["attrs"] = attrs
        _mutate_json(tmp, REL_SPACE_SAMPLE, fn)

    case("负向⑫:删掉样例空间 spindle 的 omega(接口需求不满足)", "C9", m12)

    # ---- 13 · 类型声明与手写函数写集重叠 ⇒ C10 红 -------------------------
    def m13(tmp):
        def fn(data):
            data.setdefault("functions", []).append(
                {
                    "id": "manual_drive",
                    "impl": {"id": "gear.rotary_drive", "version": "1.0"},
                    "scope": {"kind": "member"},
                    "reads": [{"name": "theta", "mode": "member"}],
                    "writes": [{"name": "theta", "mode": "member"}],
                }
            )
        _mutate_json(tmp, REL_SPACE_SAMPLE, fn)

    case("负向⑬:样例空间里手写一条也写 theta@member 的函数(与挂接撞车)", "C10", m13)

    # ---- 汇总 --------------------------------------------------------------
    passed = 0
    print("== selftest:自证检查本身有效")
    for name, prefix, ok, errors, hit in results:
        if ok:
            passed += 1
            print("[PASS] %s ⇒ 变红于 %s" % (name, prefix))
        else:
            print("[FAIL] %s ⇒ **没有**在 %s 上变红" % (name, prefix))
            for e in (errors or [])[:6]:
                print("       · %s" % e)
    print("== selftest: %d/%d 项通过" % (passed, len(results)))
    return passed == len(results)


# ------------------------------------------------------------------- 主流程 --

def main():
    ap = argparse.ArgumentParser(description="零件接口/类型层机检")
    ap.add_argument("--selftest", action="store_true", help="自证检查本身有效(负向测试)")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    if args.selftest:
        try:
            ok = selftest(ROOT)
        except Missing as exc:
            print("[FAIL] %s" % exc, file=sys.stderr)
            return 2
        return 0 if ok else 1

    try:
        errors, warns, notes = run_checks(ROOT)
    except Missing as exc:
        print("[FAIL] %s" % exc, file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"errors": errors, "warnings": warns, "notes": notes}, ensure_ascii=False, indent=1))
        return 1 if errors else 0

    for e in errors:
        print("[FAIL] %s" % e)
    for w in warns:
        print("[WARN] %s" % w)
    for n in notes:
        print("[INFO] %s" % n)
    if errors:
        print("== check_interfaces: %d 项失败" % len(errors))
        return 1
    print("[PASS] 类型定义合法:量名唯一 · 量纲按 units.rs 口径可解析 · 归属合法")
    print("[PASS] 两处副本一致:kernel-rs/src/interfaces/interfaces.json ⇄ mod.rs")
    print("[PASS] 绑定表两处副本一致:models/interfaces.json ⇄ Rust BINDINGS(C1c)")
    print("[PASS] 绑定表引用:全部条目存在于 models/catalog.json")
    print("[PASS] 覆盖度:每个类型都有条目,每个被引用条目都属于类型")
    print("[PASS] 反向检查:条目 reads/writes 的量名都在该类型的量表里")
    print("[PASS] 空间级:声明了类型的成员 ⇒ 挂接条目存在且接口需求满足(C9)")
    print("[PASS] 空间级:挂接函数与手写函数无写集重叠(C10)")
    print("== check_interfaces: 0 项失败")
    return 0


if __name__ == "__main__":
    sys.exit(main())
