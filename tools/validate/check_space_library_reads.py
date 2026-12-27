#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L-11：空间声明的读集 ⇄ 模型库清单的读集 · 对账机检（+ 负向自证）。

# 为什么要有这道检查（缺口在哪）

| 表示 | 位置 | 是什么 |
|---|---|---|
| ① **模型库清单** | `models/catalog.json` | 每个模型的**读集**(`reads`)：模型实现真正触及的量（能力面） |
| ② **空间声明** | `apps/*/space/*.json` 的 `functions[].reads` | 本次**用法**的读集：`{name, mode}` 逐条声明（含本 app 的**作用域谓词读**） |
| ②' **用例声明** | `conformance/cases/*.json` 的 `request.definition` | ★ **2026-12-27 起**：160 条 conformance 用例各自带一份 definition ⇒ 它们也是**真实用法** ⇒ 清单的每一项都被用例验证过（以前只算 apps 下的空间） |

⇒ ⇒ 之前**没有任何机检**把 ① 和 ② 对上 ⇒ ⇒ 清单写错、空间写错、两边漂移都**不会变红**
⇒ ⇒ ⇒ 空间一旦声明了一个模型没读过的量（读集过宽）⇒ 内核按 ADR-0061 的读侧对账
⇒ ⇒ 会判 `READ_NOT_PERFORMED`（模型其实没读它）⇒ ⇒ **声明与实现脱节 = 结论不可信**；
反过来清单漏声明（模型读了但清单没写）⇒ ⇒ 能力清单就**不是描述真源**了。

# 判定口径（三条 + 一条例外）

对每个空间函数 `fn`（`impl.id` 指向清单条目）：

- **例外 · 读集由空间给定**：清单条目 `reads` 记 `null` ⇒ 该模型**没有固定读集**
  （声明式公式就是这样：公式写在空间里，读哪些量由空间逐次声明）
  ⇒ ⇒ 该条目**跳过读集对账**，但**必须在报告里点名**（不许静默豁免）。
- **红 · 清单漏声明**：`space.reads − catalog.reads − 作用域谓词读` 非空
  ⇒ 空间用了清单没声明的量 ⇒ 清单不是描述真源。
  （谓词读豁免依据：ADR-0061 决策 3-A。）
- **红 · 清单漂移（仓库级）**：`catalog.reads − ∪(所有用到该模型的空间声明的读集)` 非空
  ⇒ 清单写了**没有任何空间声明过**的量 ⇒ 要么清单过期（模型其实不读它），
  要么这条能力**从未被任何用法验证** ⇒ 两种都该红（不许含糊带过）。
- **观察 · 空间没用满模型能力**：`catalog.reads − space.reads` 非空
  ⇒ 该空间只用了模型能力的一部分 ⇒ **正常**（模型可以有可选读量）⇒ 只统计，不红。

# 用法（仓库根下）

    python3 tools/validate/check_space_library_reads.py            # 对账（退出码 0 = 一致）
    python3 tools/validate/check_space_library_reads.py --json     # 机读报告
    python3 tools/validate/check_space_library_reads.py --selftest  # 负向自证（故意造漂移必须变红）

退出码
    0 = 全部空间对账一致（或 `--selftest` 的每个负向用例都按预期变红）
    1 = 有漂移
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CATALOG = os.path.join(ROOT, "models", "catalog.json")
SPACE_GLOB = os.path.join(ROOT, "apps", "*", "space", "*.json")
# ★ 基准实验的空间也算「用法」(2026-12-26 · ADR-0074):否则新模型的使用验证不被门禁覆盖
EXPERIMENT_GLOB = os.path.join(ROOT, "apps", "benchmark", "experiments", "*", "*.space.json")
# ★ **conformance 的 160 条用例也算「用法」**(2026-12-27):每条用例自带一份 `request.definition`
#   ⇒ 它们声明的读集同样要与库清单对上 ⇒ ⇒ 「清单漏声明」「清单漂移」两类红项现在也覆盖用例
#   ⇒ ⇒ 库清单的每一项都被**真实用法**验证过(以前只有 apps 下的空间算用法)。
CASE_GLOB = os.path.join(ROOT, "conformance", "cases", "*.json")

# ★ **故意的负向用例**(2026-12-27):conformance 里有几条用例**故意**声明
#   「读了不该读的量 / 跨作用对象读 / 依赖成环 / 读模式不匹配 / 层冲突」⇒ 它们的读集
#   **故意**对不上库清单(它们要的就是内核在这些地方报错)⇒ ⇒ L-11 的读集对账**不判它们**。
#   ⇒ ★ **不许静默**:名单写在这里(每条带「为什么它是负向用例」)⇒ 且每轮报告里**点名**
#   「跳过了哪几条」⇒ ⇒ 口径可审、名单可被质疑(谁新增负向用例都得往这里加一条理由)。
NEGATIVE_CASES = {
    "load-dependency-cycle": "故意造依赖环 ⇒ 装载期必须报错",
    "load-function-read-mode-mismatch": "故意造读模式不匹配 ⇒ 装载期必须报错",
    "load-layer-conflict": "故意造层冲突 ⇒ 装载期必须报错",
    "load-undeclared-read": "故意读未声明的量 ⇒ 装载期必须报错",
    "runtime-capability-cross-target-read": "故意跨作用对象读 ⇒ 运行期必须拿不到",
    "runtime-read-not-performed": "故意声明读却不取 ⇒ 读侧对账必须报错",
}


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def predicate_reads(fn: Dict[str, Any]) -> Set[str]:
    """取作用域谓词用到的读量名（决策 3-A 的豁免口径）。

    ★ 谓词是**结构化**的：`{"op":"eq","read":{"name":"part_role","mode":"member"},"value":"plate"}`
    ⇒ ⇒ 递归找所有形如 `{"read": {...}}` 的节点里的 `name`。
    """
    out: Set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            rd = node.get("read")
            if isinstance(rd, dict) and isinstance(rd.get("name"), str):
                out.add(rd["name"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    scope = fn.get("scope") or {}
    walk(scope.get("predicate"))
    return out


def declared_reads(fn: Dict[str, Any]) -> Set[str]:
    out: Set[str] = set()
    for r in (fn.get("reads") or []):
        if isinstance(r, dict) and isinstance(r.get("name"), str):
            out.add(r["name"])
        elif isinstance(r, str):
            out.add(r)
    return out


def catalog_reads(entry: Dict[str, Any]) -> Optional[Set[str]]:
    """清单条目的读集。

    ★ 返回 `None` ⇒ **读集由空间给定**（清单里记 `null`）⇒ 本条目不做读集对账。
    ⇒ 返回 `[]`（清单里记 `[]`）⇒ 这个模型**一个量都不读**（与 `null` 语义不同）。
    """
    raw = entry.get("reads")
    if raw is None:
        return None
    if isinstance(raw, str):
        return {raw}
    return {str(item) for item in raw}


def collect_spaces() -> List[Tuple[str, Dict[str, Any]]]:
    out: List[Tuple[str, Dict[str, Any]]] = []
    for path in sorted(glob.glob(SPACE_GLOB)) + sorted(glob.glob(EXPERIMENT_GLOB)):
        try:
            space = read_json(path)
        except Exception as exc:  # 空间读不了 ⇒ 报红，不静默跳过
            out.append((path, {"__load_error__": str(exc)}))
            continue
        out.append((path, space))
    # ★ **conformance 用例**(2026-12-27):每条用例的 `request.definition` 是一份**真实用法**
    #   ⇒ 它声明的读集也要与库清单对上 ⇒ 标签用 `case:<用例 id>` 区分。
    #   ⚠ 只有**空间型**用例(带 definition)参与读集对账;没有 definition 的用例跳过
    #     (它们不是「空间用法」,而是别的形状的用例)—— ★ 跳过要**计数并打印**,不许静默。
    skipped_cases = 0
    negative_skipped: List[str] = []
    for path in sorted(glob.glob(CASE_GLOB)):
        try:
            case = read_json(path)
        except Exception as exc:
            out.append((path, {"__load_error__": str(exc)}))
            continue
        cid = case.get("id") or os.path.basename(path)
        if cid in NEGATIVE_CASES:
            # ★ 负向用例:读集**故意**对不上 ⇒ 不参与对账(但要点名)
            negative_skipped.append(cid)
            continue
        defn = (case.get("request") or {}).get("definition")
        if not isinstance(defn, dict):
            skipped_cases += 1
            continue
        out.append(("case:%s" % cid, defn))
    if skipped_cases:
        out.append(("#cases-skipped:%d" % skipped_cases, {"__case_skip__": True}))
    if negative_skipped:
        out.append(("#negative-skipped:%s" % ",".join(sorted(negative_skipped)),
                    {"__negative_skip__": True}))
    return out


def load_external() -> Dict[str, Dict[str, Any]]:
    """**主库之外**的模型登记册(`models/external-libraries.json`)⇒ {模型 id: 登记信息}。

    ★ 扩展 C ABI + `--registry` **本来就是既有机制** ⇒ 空间可以用主库以外的模型
      (兄弟树 flap-plane 的私有扩展就是这种)⇒ ⇒ 但「哪些是库外的、来自哪」必须**有册可查**
      ⇒ ⇒ 已登记的 ⇒ **点名不判红**(读集无法对账,一并点名);未登记的 ⇒ **照旧判红**。
    """
    p = os.path.join(ROOT, "models", "external-libraries.json")
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for lib in (doc.get("libraries") or []):
        for mid, info in ((lib.get("model_ids") or {}).items()):
            out[mid] = dict(info or {})
            out[mid]["library"] = lib.get("id")
    return out


def compare(catalog: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    entries = {e.get("id"): e for e in (catalog.get("entries") or []) if e.get("id")}
    external = load_external()
    problems: List[Dict[str, Any]] = []
    stats = {"spaces": 0, "functions": 0, "predicate_exempt": 0, "checked": 0,
             "space_defined": 0, "partial_use": 0, "external_private": 0}
    notices: List[Dict[str, Any]] = []
    used: Dict[str, Set[str]] = {}      # 模型 id → 所有用到它的空间声明的读集(∪)
    used_by: Dict[str, List[str]] = {}  # 模型 id → 用到它的空间/函数(报告用)

    for path, space in collect_spaces():
        if space.get("__case_skip__"):
            # 跳过计数(非空间型用例)⇒ 记进统计并**打印**,不许静默
            stats["cases_skipped"] = int(path.split(":")[-1])
            continue
        if space.get("__negative_skip__"):
            # ★ 负向用例名单 ⇒ 记进统计并**打印**(口径可审:谁在名单里、为什么)
            stats["negative_skipped"] = path.split(":", 1)[1].split(",")
            continue
        if "__load_error__" in space:
            problems.append({"kind": "space_load_error", "space": path,
                             "detail": space["__load_error__"]})
            continue
        stats["spaces"] += 1
        # 标签:`case:<用例 id>` 原样;空间路径取 apps/<app> 那一级(旧口径不变)
        app = path if path.startswith("case:") else (
            path.split(os.sep)[-3] if os.sep in path else path)
        if path.startswith("case:"):
            stats["cases"] = stats.get("cases", 0) + 1
        for fn in (space.get("functions") or []):
            impl = fn.get("impl") or {}
            mid = impl.get("id")
            if not mid:
                continue
            stats["functions"] += 1
            entry = entries.get(mid)
            if entry is None:
                ext = external.get(mid)
                if ext:
                    # ★ **库外私有扩展**(`models/external-libraries.json` 已登记)⇒
                    #   点名**不判红**(它不是「清单漏了」,是**主库之外**的库)⇒
                    #   ⚠ 代价也要点名:**读集无法对账**(主库清单里没有它的读集)⇒
                    #   ⇒ 「读集漂移」这一类对它**不设防** ⇒ 只能靠入库后才有对账。
                    stats["external_private"] += 1
                    notices.append({"space": app, "function": fn.get("id"), "impl": mid,
                                    "library": ext.get("library"),
                                    "source": ext.get("source"),
                                    "detail": "库外私有扩展(已在 models/external-libraries.json 登记)"
                                              " ⇒ 点名不判红;⚠ 读集无法对账(主库清单里没有它)"})
                    continue
                problems.append({"kind": "impl_not_in_catalog", "space": app,
                                 "function": fn.get("id"), "impl": mid,
                                 "detail": "空间用了清单里没有的模型 id ⇒ 清单不是全集"})
                continue
            cat_reads = catalog_reads(entry)
            sp_reads = declared_reads(fn)
            pred = predicate_reads(fn)
            used.setdefault(mid, set()).update(sp_reads | pred)
            used_by.setdefault(mid, []).append("%s/%s" % (app, fn.get("id")))

            if cat_reads is None:
                # ★ 例外：读集由空间给定 ⇒ 跳过对账，但**点名**（不许静默）。
                stats["space_defined"] += 1
                stats["checked"] += 1
                continue

            extra = sp_reads - cat_reads - pred        # 清单漏声明
            partial = cat_reads - sp_reads             # 空间没用满能力(观察)
            stats["checked"] += 1
            if extra:
                problems.append({
                    "kind": "reads_extra_not_predicate",
                    "space": app, "function": fn.get("id"), "impl": mid,
                    "extra": sorted(extra),
                    "predicate_reads": sorted(pred),
                    "detail": "空间读了清单没声明的量(且不是作用域谓词读)⇒ 清单漏声明 ⇒ 不是描述真源",
                })
            if partial:
                stats["partial_use"] += 1
            if not extra and (sp_reads - cat_reads):
                stats["predicate_exempt"] += 1

    # ---- 红 · 清单漂移(仓库级)：清单写了没有任何空间声明过的量 ----------------
    for mid, declared_anywhere in sorted(used.items()):
        entry = entries.get(mid)
        if entry is None:
            continue
        cat_reads = catalog_reads(entry)
        if cat_reads is None:
            continue
        stray = cat_reads - declared_anywhere
        if stray:
            problems.append({
                "kind": "reads_not_declared_anywhere",
                "impl": mid, "stray": sorted(stray),
                "spaces": used_by.get(mid, []),
                "detail": "清单声明的读量在**任何空间**里都没有被声明 ⇒ 要么清单过期(模型并不读它)"
                          ",要么这条能力从未被任何用法验证 ⇒ 两种都该红",
            })
    stats["external_notices"] = notices
    return problems, stats


def render(problems: List[Dict[str, Any]], stats: Dict[str, Any]) -> str:
    lines = ["== L-11 空间读集 ⇄ 模型库清单 读集对账 =="]
    lines.append("  空间 %d 个 · 函数 %d 个 · 对账 %d 个 · 谓词读豁免 %d 个"
                 % (stats.get("spaces", 0), stats.get("functions", 0),
                    stats.get("checked", 0), stats.get("predicate_exempt", 0)))
    if stats.get("cases"):
        lines.append("  ★ 含 **conformance 用例** %d 条(每条用例的 `request.definition` 也算「用法」)"
                     % stats["cases"])
    neg = stats.get("negative_skipped")
    if neg:
        lines.append("  ★ 负向用例跳过 %d 条(读集**故意**对不上 ⇒ 不判;名单与理由在工具里登记):%s"
                     % (len(neg), ", ".join(neg)))
    if stats.get("cases_skipped"):
        lines.append("  · 非空间型用例(无 definition)跳过 %d 条" % stats["cases_skipped"])
    lines.append("  · 读集由空间给定(清单记 null,显式登记):%d 个 · 空间没用满模型能力(观察):%d 个"
                 % (stats.get("space_defined", 0), stats.get("partial_use", 0)))
    notices = stats.get("external_notices") or []
    if notices:
        lines.append("  ★ **库外私有扩展 %d 处(已在 models/external-libraries.json 登记 ⇒ 点名不判红;"
                     "⚠ 读集无法对账,主库清单里没有它)**:" % len(notices))
        for n in notices:
            lines.append("      · %s / %s (impl=%s · 库 %s · 出处 %s)"
                         % (n["space"], n["function"], n["impl"], n.get("library"), n.get("source")))
    if not problems:
        lines.append("结果:一致(无漂移)")
        return "\n".join(lines)
    for p in problems:
        if p["kind"] == "space_load_error":
            lines.append("  ✗ %s 空间读不了: %s" % (p["space"], p["detail"]))
            continue
        if p["kind"] == "impl_not_in_catalog":
            lines.append("  ✗ %s / %s (impl=%s)" % (p["space"], p["function"], p["impl"]))
            lines.append("      ⇒ %s" % p["detail"])
            continue
        if p["kind"] == "reads_not_declared_anywhere":
            lines.append("  ✗ %s(模型级)" % p["impl"])
            lines.append("      清单写了但没人声明: %s" % ", ".join(p["stray"]))
            lines.append("      用到它的空间: %s" % ", ".join(p.get("spaces", [])))
            lines.append("      ⇒ %s" % p["detail"])
            continue
        lines.append("  ✗ %s / %s (impl=%s)" % (p["space"], p["function"], p["impl"]))
        if p.get("extra"):
            lines.append("      多读(非谓词): %s" % ", ".join(p["extra"]))
        if p.get("missing"):
            lines.append("      少读(清单有空间无): %s" % ", ".join(p["missing"]))
        lines.append("      ⇒ %s" % p["detail"])
    lines.append("结果:有漂移 %d 处" % len(problems))
    return "\n".join(lines)


def selftest(catalog: Dict[str, Any]) -> int:
    """负向自证：故意造四种漂移 ⇒ 每一种都必须被抓到。"""
    import copy

    base = copy.deepcopy(catalog)
    problems, _ = compare(base)
    if problems:
        print("[FAIL] 基准数据就有漂移 ⇒ 自证前提不成立: %s" % problems[0])
        return 1
    print("[OK] 基准:无漂移")

    cases = []

    # ① 清单漏声明(空间多读一个非谓词量)
    c1 = copy.deepcopy(base)
    for e in c1["entries"]:
        if e.get("id") == "conf.channel":
            e["reads"] = [r for r in e["reads"] if r != "fan_dp"]
    cases.append(("清单漏声明一个量", c1))

    # ② 同名不同量(清单写着一个空间里根本不存在的量名)
    c2 = copy.deepcopy(base)
    for e in c2["entries"]:
        if e.get("id") == "le.projector_pose":
            e["reads"] = [("projector_temp" if r == "head_temp" else r) for r in e["reads"]]
    cases.append(("清单的量名漂移(空间没这个量)", c2))

    # ③ 空间用了清单里没有的模型
    c3 = copy.deepcopy(base)
    c3["entries"] = [e for e in c3["entries"] if e.get("id") != "conf.channel"]
    cases.append(("清单缺一个模型条目", c3))

    # ④ ★ 例外不许靠空列表含糊带过：null(空间给定)改成 [] ⇒ 必须红
    c4 = copy.deepcopy(base)
    for e in c4["entries"]:
        if e.get("id") == "conf.formula":
            e["reads"] = []
    cases.append(("把「空间给定」偷换成空列表", c4))

    rc = 0
    for name, mutated in cases:
        probs, _ = compare(mutated)
        if probs:
            print("[OK] %s ⇒ 变红(%d 处)" % (name, len(probs)))
        else:
            print("[FAIL] %s ⇒ 没变红 ⇒ 这道检查抓不住这类漂移" % name)
            rc = 1
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="把报告写到该路径")
    ap.add_argument("--catalog", default=CATALOG, help="换一份能力清单来查")
    ap.add_argument("--selftest", action="store_true", help="负向自证")
    args = ap.parse_args()

    if not os.path.exists(args.catalog):
        print("[FAIL] 目录文件不存在: %s" % args.catalog)
        return 1
    catalog = read_json(args.catalog)

    if args.selftest:
        return selftest(catalog)

    problems, stats = compare(catalog)
    text = render(problems, stats)
    print(text)
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        report = {"check": "L-11 space-reads vs catalog-reads",
                  "catalog": os.path.relpath(args.catalog, ROOT),
                  "stats": stats,
                  "problems": problems,
                  "ok": not problems}
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
