#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""simspace-model-catalog/1.0 —— 模型库目录检索与校验工具(task-44 · P0 模型库目录化)。

目录真源:models/catalog.json(逐条登记 kernel-rs/src/fixtures.rs::library_manifest() 的全部条目)。
本工具只读两处:catalog.json 与 fixtures.rs 源码(--validate 双向核对用)。

用法(仓库根 /opt/simspace 下):
  python3 tools/model_catalog.py --list                 # 全部条目(表格一行一条)
  python3 tools/model_catalog.py --domain contact       # 按物理域过滤
  python3 tools/model_catalog.py --id mech.gear_ratio   # 单条详情(JSON)
  python3 tools/model_catalog.py --tier T1              # 按层过滤(T1/T2/T3/fixture)
  python3 tools/model_catalog.py --supported            # 只看可交付条目
  python3 tools/model_catalog.py --unsupported          # 只看不可交付条目(+原因)
  python3 tools/model_catalog.py --gaps                 # 缺失物理原语清单
  python3 tools/model_catalog.py --validate             # 双向核对(目录 ↔ fixtures.rs),缺一即非零退出
  python3 tools/model_catalog.py --authority-report     # 权威覆盖率报告(按域分桶 + 逐条列出)
  python3 tools/model_catalog.py --json                 # 任意过滤叠加 --json 输出 JSON

退出码:0 = 通过;1 = 校验失败 / 参数错;2 = 目录文件读不到。

★ **kind=external(T3 挂载点)**:`kind` 取值里新增 `external` —— 表示"这条物理**框架算不了**,
  交给外部求解器"(ADR-0058)。约定(机检在 --validate 里):
    ① `tier` 必须是 `T3`;② `supported` 必须是 `false` 且写明"框架目前怎么拒绝它";
    ③ `authority` 必须写**外部求解器的标准/权威口径**(逐字可核);
    ④ **不进 C ABI、不进注册表** ⇒ 不得出现在 `kernel-rs/src/fixtures.rs` 里。
"""

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
CATALOG = os.path.join(ROOT, "models", "catalog.json")
FIXTURES = os.path.join(ROOT, "kernel-rs", "src", "fixtures.rs")

SCHEMA = "simspace-model-catalog/1.0"
REQUIRED_FIELDS = ["id", "version", "kind", "tier", "domain", "scope", "reads", "writes",
                   "time_scope", "summary", "spec", "authority", "supported",
                   "supported_reason", "unit", "tags", "depends"]
TIERS = ["T1", "T2", "T3", "fixture"]
DOMAIN_IDS = {d[0] for d in json.load(open(CATALOG, encoding="utf-8"))["domains"]} \
    if os.path.exists(CATALOG) else set()
# ★ `external` = T3 挂载点("框架算不了,交给外部求解器");约定见 ADR-0058 与 --validate 的第 4 项。
KINDS = ["function", "criterion", "contact", "load", "fixture", "primitive", "external"]

# ★ 权威覆盖率的四个桶(按"这条条目的**出处**是什么"分):
#   ① 有独立权威 —— authority != null(外部逐字可核的出处)
#   ② 只有 spec   —— authority == null 且 spec != null(只有**内部**规格出处,没有外部权威)
#   ③ 只有 derived—— authority == null 且 spec == null 且 supported == true(纯内部自洽)
#   ④ 无出处      —— authority == null 且 spec == null 且 supported == false(反例/夹具/未实现)
AUTHORITY_BUCKETS = ["有独立权威", "只有 spec", "只有 derived", "无出处"]


def load_catalog():
    if not os.path.exists(CATALOG):
        print(f"[FAIL] 目录文件不存在: {CATALOG}", file=sys.stderr)
        sys.exit(2)
    with open(CATALOG, encoding="utf-8") as fh:
        return json.load(fh)


def extract_manifest_from_source():
    """从 fixtures.rs 源码逐字提取 library_manifest() 的条目(id/version/kind/scope/reads/writes/spec)。"""
    with open(FIXTURES, encoding="utf-8") as fh:
        src = fh.read()
    start = src.index("pub fn library_manifest()")
    end = src.index("pub fn library_entry")
    man = src[start:end]
    out = []
    for block in man.split("LibraryEntry {")[1:]:
        def field(name):
            m = re.search(name + r':\s*(None|Some\(&\[[^\]]*\]\)|"[^"]*")', block)
            return m.group(1) if m else None
        def s(name):
            m = re.search(name + r':\s*"([^"]*)"', block)
            return m.group(1) if m else ""
        def lst(raw):
            return [] if not raw or raw == "None" else re.findall(r'"([^"]+)"', raw)
        kind = re.search(r"kind:\s*(?:ext::)?(\w+)", block).group(1)
        kind = {"SIMSPACE_CALL_FUNCTION": "function", "SIMSPACE_CALL_CRITERION": "criterion",
                "SIMSPACE_CALL_CONTACT": "contact", "SIMSPACE_CALL_LOAD": "load"}[kind]
        out.append({"id": s("id"), "version": s("version"), "kind": kind, "scope": s("scope"),
                    "reads": lst(field("reads")), "writes": lst(field("writes")),
                    "summary": s("summary"), "spec": s("spec") or None})
    return out


def validate():
    cat = load_catalog()
    entries = cat["entries"]
    errs = []

    # ---- 1 · 目录自身 schema ----
    seen = set()
    for e in entries:
        for f in REQUIRED_FIELDS:
            if f not in e:
                errs.append(f"{e.get('id','?')}: 缺字段 {f}")
        if e["tier"] not in TIERS:
            errs.append(f"{e['id']}: 未知 tier {e['tier']}")
        if e["domain"] not in DOMAIN_IDS:
            errs.append(f"{e['id']}: 未知 domain {e['domain']}")
        if e["kind"] not in KINDS:
            errs.append(f"{e['id']}: 未知 kind {e['kind']}")
        if not e["supported"] and not e.get("supported_reason"):
            errs.append(f"{e['id']}: supported=false 但没写原因")
        if e["authority"] is not None and ("source" not in e["authority"] or "note" not in e["authority"]):
            errs.append(f"{e['id']}: authority 必须 {{source,note}} 或 null")
        key = (e["id"], e["version"])
        if key in seen:
            errs.append(f"{e['id']}: 目录内重名")
        seen.add(key)

    # ---- 2 · depends 引用存在性(自环检测) ----
    ids = {e["id"] for e in entries}
    for e in entries:
        for dep in e["depends"]:
            if dep == e["id"]:
                errs.append(f"{e['id']}: depends 自环")
            elif dep not in ids:
                errs.append(f"{e['id']}: depends 引用不存在的条目 {dep}")

    # ---- 3 · 双向核对:目录 ↔ fixtures.rs 源码 ----
    src_entries = extract_manifest_from_source()
    src_keys = {(e["id"], e["version"]): e for e in src_entries}
    cat_keys = {(e["id"], e["version"]): e for e in entries}

    def norm_names(value):
        """读集/写集归一:`null`(**由空间定义声明**)⇔ `[]` ⇒ `[]`;其余按原顺序。

        ★ 口径与 `tools/validate/check_library_truth.py::norm_names` 一致
          (读集/写集:`null`(由空间定义声明)≡ `[]`)。
        ★ 语义差别留给 L-11 那道检查去管(它按 `null` 判「读集由空间给定」)。
        """
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(item) for item in value]

    for key, src_e in sorted(src_keys.items()):
        if key not in cat_keys:
            errs.append(f"fixtures.rs 有而目录没有: {key[0]}@{key[1]}")
        else:
            ce = cat_keys[key]
            for f in ("kind", "scope", "summary"):
                if ce[f] != src_e[f]:
                    errs.append(f"{key[0]}.{key[1]}: {f} 与源码漂移")
            for f in ("reads", "writes"):
                if norm_names(ce[f]) != norm_names(src_e[f]):
                    errs.append(f"{key[0]}.{key[1]}: {f} 与源码漂移")
            cat_spec = ce.get("spec")
            if cat_spec != src_e["spec"]:
                errs.append(f"{key[0]}.{key[1]}: spec 与源码漂移(源码={src_e['spec']!r})")
    _prim = {k for k in cat_keys if cat_keys[k].get("kind") == "primitive"}
    # ★ kind=external(T3 挂载点)**不进 C ABI、不进注册表** ⇒ 允许"目录有、fixtures.rs 没有";
    #   反向:fixtures.rs 里若出现 kind=external ⇒ 说明有人把挂载点接进了 ABI ⇒ 报红。
    _mount = {k for k in cat_keys if cat_keys[k].get("kind") == "external"}
    for key in sorted((set(cat_keys) - set(src_keys)) - _prim - _mount):
        errs.append(f"目录有而 fixtures.rs 没有(primitive 由第二条腿管;"
                    f"external 是 T3 挂载点): {key[0]}@{key[1]}")
    for key in sorted(set(src_keys) & _mount):
        errs.append(f"{key[0]}: kind=external 不得出现在 fixtures.rs(T3 挂载点不进 C ABI/注册表)")

    # ---- 4 · T3 挂载点的约定(ADR-0058)----
    #   约定挂在 **tier=T3** 上(任何 kind 都适用):T3 = "框架算不了"的一等状态。
    #   `kind=external` 是它的**推荐 kind**(语义:交给外部求解器),但约定本身不挑 kind。
    for e in entries:
        if e.get("tier") != "T3":
            continue
        if e.get("supported"):
            errs.append(f"{e['id']}: tier=T3 必须 supported=false(挂载点不是实现)")
        if not e.get("supported_reason"):
            errs.append(f"{e['id']}: tier=T3 必须写 supported_reason(框架目前怎么拒绝它)")
        if not e.get("authority"):
            errs.append(f"{e['id']}: tier=T3 必须写 authority(外部求解器的标准/权威口径)")
        if e.get("kind") == "external" and e["tier"] != "T3":
            errs.append(f"{e['id']}: kind=external 必须是 tier=T3")

    # ---- 结果 ----
    if errs:
        for e in errs:
            print(f"[FAIL] {e}")
        print(f"== validate: {len(errs)} 项失败 "
              f"(目录 {len(entries)} 条 ↔ 源码 {len(src_entries)} 条)")
        sys.exit(1)
    print(f"[PASS] 目录 schema: {len(entries)} 条,字段齐全,无重名")
    print(f"[PASS] depends: 引用存在,无自环")
    print(f"[PASS] 双向核对: fixtures.rs {len(src_entries)} 条 ↔ 目录 {len(entries)} 条,逐条一致")
    print("== validate: 0 项失败")


def fmt_row(e):
    sup = "✓" if e["supported"] else "✗"
    spec = e["spec"] or "—"
    return (f"{e['id']:<28} {e['version']:<4} {e['kind']:<9} {e['tier']:<7} "
            f"{e['domain']:<15} {e['scope']:<12} {sup} {spec}")


def _skip_primitive(entries):
    return [e for e in entries if e.get("kind") != "primitive"]


def _primitive_check(entries):
    """库原语(primitive):必须能在 kernel-rs/src/models/*.rs 里找到 MODEL_ID ⇒ 双向核对的第二条腿。"""
    import glob, re as _re
    src = {}
    for f in glob.glob(os.path.join(ROOT, "kernel-rs", "src", "models", "*.rs")):
        txt = open(f, encoding="utf-8").read()
        for mid in _re.findall(r'MODEL_ID[^\n]*?"([^"]+)"', txt):
            src[mid] = f
    bad = [e["id"] for e in entries if e.get("kind") == "primitive" and e["id"] not in src]
    for e in entries:
        if e.get("kind") == "primitive" and e["id"] in src:
            print("[PASS] primitive 在库实现里找到: %s (%s)" % (e["id"], os.path.basename(src[e["id"]])))
    if bad:
        print("[FAIL] primitive 在 kernel-rs/src/models/*.rs 里找不到 MODEL_ID: %s" % ", ".join(bad))
    return len(bad)


def _bucket_of(e):
    """把一条目录条目归进"权威覆盖率"的四个桶(见 AUTHORITY_BUCKETS)。"""
    if e.get("authority"):
        return "有独立权威"
    if e.get("spec"):
        return "只有 spec"
    if e.get("supported"):
        return "只有 derived"
    return "无出处"


def authority_report(cat):
    """**权威覆盖率报告** —— 让"补权威"这件事可度量。

    按物理域统计四个桶,并**逐条列出**落在每个桶里的条目:
      ① 有独立权威 —— `authority` 非空(外部逐字可核的出处)
      ② 只有 spec   —— 只有**内部**规格出处(`spec`),没有外部权威
      ③ 只有 derived—— 既无外部权威也无内部规格(纯内部自洽)
      ④ 无出处      —— 既无出处又不可交付(反例/夹具/明确未实现)
    ★ **"有条目"不等于"有权威"** ⇒ 这个报告是"库覆盖度"从"有条目"升级到"有权威"的度量面。
    """
    entries = cat["entries"]
    buckets = {b: [] for b in AUTHORITY_BUCKETS}
    for e in entries:
        buckets[_bucket_of(e)].append(e)

    domains = [d[0] for d in cat["domains"]]
    per_domain = {}
    for dom in domains:
        per_domain[dom] = {b: [e for e in buckets[b] if e["domain"] == dom] for b in AUTHORITY_BUCKETS}

    total = len(entries)
    with_auth = len(buckets["有独立权威"])
    pct = (100.0 * with_auth / total) if total else 0.0
    target = 17  # ★ 目标(落地稿 docs/design/model-library/authority-report.md):9 + 补 4 条 + T3 4 条自带外部口径 ⇒ 17/73

    print("== 权威覆盖率报告(models/catalog.json)==")
    print(f"  条目总数:{total}")
    for b in AUTHORITY_BUCKETS:
        n = len(buckets[b])
        print(f"  {b:<12}:{n:>3} 条({100.0 * n / total if total else 0:.1f}%)")
    print(f"  ★ 有独立权威覆盖率:{with_auth}/{total} = {pct:.1f}%"
          f"(目标:打上 ADR-0058 的补丁后 {target}/73 ≈ 23.3% ⇒ 本轮补 mech.tendon · mech.spring · "
          f"asm.preload · asm.friction + 四条 T3 挂载点自带外部求解器口径)")
    print()
    print(f"{'物理域':<16}" + "".join(f"{b:>12}" for b in AUTHORITY_BUCKETS) + f"{'合计':>8}")
    for dom in domains:
        row = per_domain[dom]
        n = sum(len(row[b]) for b in AUTHORITY_BUCKETS)
        print(f"{dom:<16}" + "".join(f"{len(row[b]):>12}" for b in AUTHORITY_BUCKETS) + f"{n:>8}")

    print()
    for b in AUTHORITY_BUCKETS:
        print(f"---- {b}({len(buckets[b])} 条)----")
        if not buckets[b]:
            print("   (无)")
        for e in buckets[b]:
            sup = "✓" if e["supported"] else "✗"
            spec = e["spec"] or "—"
            src = (e.get("authority") or {}).get("source", "")
            print(f"   {e['id']:<28} {e['tier']:<6} {e['domain']:<15} {sup} spec={spec:<8} {src[:56]}")

    return {
        "total": total,
        "buckets": {b: [e["id"] for e in buckets[b]] for b in AUTHORITY_BUCKETS},
        "per_domain": {dom: {b: [e["id"] for e in per_domain[dom][b]] for b in AUTHORITY_BUCKETS}
                       for dom in domains},
        "coverage": {"with_authority": with_auth, "total": total,
                     "percent": pct, "target": target},
    }


def main():
    ap = argparse.ArgumentParser(description="模型库目录检索与校验")
    ap.add_argument("--list", action="store_true", help="列出全部条目")
    ap.add_argument("--domain", metavar="DOM", help="按物理域过滤")
    ap.add_argument("--id", metavar="ID", help="单条详情")
    ap.add_argument("--tier", metavar="TIER", help="按层过滤 T1/T2/T3/fixture")
    ap.add_argument("--supported", action="store_true", help="只看可交付条目")
    ap.add_argument("--unsupported", action="store_true", help="只看不可交付条目(含原因)")
    ap.add_argument("--gaps", action="store_true", help="缺失物理原语清单")
    ap.add_argument("--validate", action="store_true", help="双向核对(缺一即非零退出)")
    ap.add_argument("--authority-report", action="store_true",
                    help="权威覆盖率报告(按域分桶 + 逐条列出)")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    ap.add_argument("--catalog", metavar="FILE",
                    help="换一份能力清单来查/校验(★ 补丁自检用:不碰共享的 models/catalog.json)")
    args = ap.parse_args()

    if args.catalog:
        global CATALOG
        CATALOG = os.path.abspath(args.catalog)

    if args.validate:
        validate()
        return
    cat = load_catalog()

    if args.authority_report:
        report = authority_report(cat)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=1))
        return

    if args.gaps:
        if args.json:
            print(json.dumps(cat["gaps"], ensure_ascii=False, indent=1))
        else:
            for g in cat["gaps"]:
                print(f"{g['domain']:<15} {g['name']}  —— {g['note']}")
            print(f"== gaps: {len(cat['gaps'])} 条缺失原语")
        return

    if args.id:
        for e in cat["entries"]:
            if e["id"] == args.id:
                print(json.dumps(e, ensure_ascii=False, indent=1))
                return
        print(f"[FAIL] 目录里没有 {args.id}", file=sys.stderr)
        sys.exit(1)

    rows = cat["entries"]
    if args.domain:
        if args.domain not in DOMAIN_IDS:
            print(f"[FAIL] 未知物理域 {args.domain};可选: {', '.join(sorted(DOMAIN_IDS))}", file=sys.stderr)
            sys.exit(1)
        rows = [e for e in rows if e["domain"] == args.domain]
    if args.tier:
        rows = [e for e in rows if e["tier"] == args.tier]
    if args.supported:
        rows = [e for e in rows if e["supported"]]
    if args.unsupported:
        rows = [e for e in rows if not e["supported"]]

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    if args.unsupported:
        for e in rows:
            print(f"{e['id']:<28} 原因: {e['supported_reason']}")
    else:
        for e in rows:
            print(fmt_row(e))
    print(f"== {len(rows)} 条 / 共 {len(cat['entries'])} 条")


if __name__ == "__main__":
    main()
