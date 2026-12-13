#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""库的三份表示 · 三方对齐机检 + 负向自证。

# 三份表示(分工见 `docs/design/library-truth.md`)

| # | 表示 | 位置 | 是什么 |
|---|---|---|---|
| ① | **注册表** | `kernel-rs/src/ext.rs` 的 `Registry` / `Registration` | **可调用性真源**:哪些条目真能调、`kind` 是什么 |
| ② | **能力清单** | `models/catalog.json` | **描述与出处真源**:`summary`/`scope`/读写集/`tier`/`domain`/`authority`/`supported`/`spec` |
| ③ | **CLI 清单** | `simspace-kernel --library manifest` | **②的视图**(外加 ①的可调用性约束) |

★ **这个检查比的是"两个真源",不是自己跟自己比**:
  - ① ⇄ ②:运行期注册表(跑二进制拿到的)**对**能力清单文件 ⇒ 两份**互不相干**的产物;
  - 描述面(①的表)⇄ ②:`kernel-rs/src/fixtures.rs::library_manifest()`(Rust 字面量)**对** JSON 文件;
  - ③ ⇄ ②:CLI 视图**对**能力清单 ⇒ 视图不许偷工(不许漏字段、不许改值);
  - 外加内核自己的 `--library check`(运行期内对账)当**独立证人**。
  ⇒ 每一处漂移都能指出**哪一边错**(依据分工,见 `TRUTH_BY_FIELD`)。

# 用法(仓库根下)

    python3 tools/validate/check_library_truth.py              # 三方对齐机检(退出码 0 = 一致)
    python3 tools/validate/check_library_truth.py --selftest   # 负向自证(故意改坏 ⇒ 必须红)
    python3 tools/validate/check_library_truth.py --json       # 机读报告
    python3 tools/validate/check_library_truth.py --catalog <别的 catalog.json>   # 换一份能力清单比
    python3 tools/validate/check_library_truth.py --kernel <别的 simspace-kernel>  # 换一份二进制比

# 退出码

    0 = 三方一致(或 `--selftest` 的每个负向用例都按预期变红)
    1 = 有漂移(**红**)
    2 = 环境/输入问题(二进制构建不了、能力清单读不到、JSON 解析不了)

# 边界(不做的事)

  * **不改** `models/catalog.json`(Lead 共享文件):`--selftest` 只在**临时副本**上做破坏性改动。
  * **不改** `kernel-rs/src/`(ABI 边界):本脚本只**读**内核,自己出结论。
  * **不改扩展 C ABI / 三动作 / 装载两阶段** —— 本脚本不碰内核语义。
  * **不新增系统概念** —— 只核对已有的三份表示。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

DEFAULT_CATALOG = os.path.join(ROOT, "models", "catalog.json")
DEFAULT_KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")

# ---- 谁说了算(唯一真源分工)--------------------------------------------------
#
# 依据:`docs/design/library-truth.md`。
#   · 可调用性(条目在不在、`kind` 是什么)⇒ **注册表**说了算;
#   · 描述与出处(一句话、适用范围、读写集、规格出处)⇒ **能力清单**说了算;
#   · 能力面(tier/domain/authority/supported)⇒ **只有能力清单有** ⇒ 视图必须照抄。
TRUTH_BY_FIELD: Dict[str, str] = {
    "kind": "registry",
    "summary": "catalog",
    "scope": "catalog",
    "reads": "catalog",
    "writes": "catalog",
    "spec": "catalog",
}

TRUTH_TEXT = {
    "registry": "注册表(可调用性真源)",
    "catalog": "能力清单(描述与出处真源)",
    "view": "CLI 视图(应照抄能力清单)",
}

# 规格出处:空串(无规格)≡ `null`;读集/写集:`null`(由空间定义声明)≡ `[]`。
SPEC_EMPTY = ("", None)


@dataclass
class Problem:
    """一处漂移 —— 必须能指出**哪一边错**。"""

    code: str
    key: str
    message: str
    truth: str = ""
    field: Optional[str] = None
    left: Optional[str] = None
    right: Optional[str] = None

    def render(self) -> str:
        parts = [f"[{self.code}] {self.key}: {self.message}"]
        if self.field:
            parts.append(f"字段={self.field}")
        if self.left is not None or self.right is not None:
            parts.append(f"注册表/描述面={self.left!r}")
            parts.append(f"能力清单={self.right!r}")
        if self.truth:
            parts.append(f"以{TRUTH_TEXT.get(self.truth, self.truth)}为准")
        return " · ".join(parts)

    def to_json(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "key": self.key,
            "field": self.field,
            "registry": self.left,
            "catalog": self.right,
            "truth": self.truth,
            "message": self.message,
        }


@dataclass
class Sides:
    """三份表示的快照。"""

    registry: List[Dict[str, Any]] = field(default_factory=list)
    """① 运行期注册表(`--library check` 的 `registry_detail`)。

    每条:`{"id","version","kind","kind_name","summary"}` —— `kind` 是整数 ABI 码,
    `kind_name` 是名字("function"/"criterion"/"contact"/"load")。
    """

    view_entries: List[Dict[str, Any]] = field(default_factory=list)
    """③ CLI 清单条目(`--library manifest --json` 的 `entries`)。

    每条:`{"id","version","kind","kind_name","summary","scope","reads","writes","spec",
    "tier","domain","authority","supported","supported_reason"}`。
    """

    catalog_entries: List[Dict[str, Any]] = field(default_factory=list)
    """② 能力清单条目(`models/catalog.json` 的 `entries`)。"""

    manifest_hash: str = ""
    capability_hash: str = ""
    capability_block: Dict[str, Any] = field(default_factory=dict)
    kernel_report: Dict[str, Any] = field(default_factory=dict)
    """内核自己的 `--library check` 报告(独立证人)。"""


# ---- 工具 ---------------------------------------------------------------------


def fail_env(message: str) -> int:
    print(f"[环境] {message}", file=sys.stderr)
    return 2


def key_of(entry: Dict[str, Any]) -> str:
    return f"{entry.get('id')}@{entry.get('version')}"


def norm_spec(value: Any) -> Optional[str]:
    """规格出处归一:空串 ⇔ `null` ⇒ `None`;其余原样。"""
    if value is None:
        return None
    text = str(value)
    return text if text else None


def norm_names(value: Any) -> List[str]:
    """读集/写集归一:`null`(由空间定义声明) ⇔ `[]` ⇒ `[]`;其余按原顺序。"""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]


def read_json(path: str) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def model_ids() -> Dict[str, str]:
    """`kernel-rs/src/models/*.rs` 里登记的 `MODEL_ID` ⇒ {模型 id: 文件名}。

    ★ 用途:**证明库原语不是空头支票** —— `kind = "primitive"` 的条目必须**真有实现**
      (它不进 C ABI,但它在 `models/` 里是一个真函数)。
      ⇒ 口径与 `tools/model_catalog.py` 的"第二条腿"一致。
    """
    import glob
    import re

    found: Dict[str, str] = {}
    pattern = re.compile(r'MODEL_ID[^\n]*?"([^"]+)"')
    for path in sorted(glob.glob(os.path.join(ROOT, "kernel-rs", "src", "models", "*.rs"))):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        for model_id in pattern.findall(text):
            found[model_id] = os.path.basename(path)
    return found


def ensure_kernel(kernel_path: str, quiet: bool = False) -> Optional[str]:
    """内核二进制在就返回路径;不在 ⇒ **先构建**(不改任何构建配置)。"""
    if os.path.isfile(kernel_path) and os.access(kernel_path, os.X_OK):
        return kernel_path
    manifest = os.path.join(ROOT, "kernel-rs", "Cargo.toml")
    if not os.path.isfile(manifest):
        return None
    env = dict(os.environ)
    env["PATH"] = os.path.join(os.path.expanduser("~"), ".cargo", "bin") + os.pathsep + env.get("PATH", "")
    command = [
        "cargo",
        "build",
        "--release",
        "--manifest-path",
        os.path.join(ROOT, "kernel-rs", "Cargo.toml"),
    ]
    if not quiet:
        print(f"[构建] 内核二进制不在,先构建:{' '.join(command)}")
    try:
        result = subprocess.run(
            command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800
        )
    except (OSError, subprocess.SubprocessError) as error:
        print(f"[构建] 跑不起来:{error}", file=sys.stderr)
        return None
    if result.returncode != 0:
        print("[构建] 失败(末尾输出):", file=sys.stderr)
        print(result.stdout[-2000:], file=sys.stderr)
        print(result.stderr[-2000:], file=sys.stderr)
        return None
    if os.path.isfile(kernel_path) and os.access(kernel_path, os.X_OK):
        return kernel_path
    # 构建产物在**默认位置**(调用方给的是别的路径)⇒ 用默认那份,并如实说明。
    if os.path.isfile(DEFAULT_KERNEL) and os.access(DEFAULT_KERNEL, os.X_OK):
        if not quiet:
            print(f"[构建] 用默认位置的二进制:{DEFAULT_KERNEL}")
        return DEFAULT_KERNEL
    return None


def run_kernel(kernel_path: str, args: Sequence[str]) -> Tuple[int, str, str]:
    """跑内核 CLI(工作目录 = 仓库根 ⇒ 内核能定位 `models/catalog.json`)。"""
    result = subprocess.run(
        [kernel_path, *args], cwd=ROOT, capture_output=True, text=True, timeout=300
    )
    return result.returncode, result.stdout, result.stderr


# ---- 取三份表示 ---------------------------------------------------------------


def collect(kernel_path: str, catalog_path: str) -> Sides:
    """把三份表示都取回来(每一份都**独立**取,不做任何"自己跟自己比")。"""
    sides = Sides()

    # ---- ① 运行期注册表(内核进程内的 `Registry` 对象)----
    code, out, err = run_kernel(kernel_path, ["--library", "check"])
    try:
        report = json.loads(out)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"`--library check` 的输出不是合法 JSON:{error}\n{err[:500]}") from error
    sides.kernel_report = report
    sides.registry = list(report.get("registry_detail") or [])

    # ---- ③ CLI 清单(视图)----
    code, out, err = run_kernel(kernel_path, ["--library", "manifest", "--json"])
    try:
        manifest = json.loads(out)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"`--library manifest --json` 的输出不是合法 JSON:{error}\n{err[:500]}") from error
    sides.view_entries = list(manifest.get("entries") or [])
    sides.manifest_hash = str(manifest.get("manifest_hash") or "")
    sides.capability_hash = str(manifest.get("capability_hash") or "")
    sides.capability_block = dict(manifest.get("capability_manifest") or {})

    # ---- ② 能力清单(Lead 共享文件)----
    sides.catalog_entries = list(read_json(catalog_path).get("entries") or [])
    return sides


# ---- 三方核对 -----------------------------------------------------------------


def compare(sides: Sides) -> Tuple[List[Problem], List[str]]:
    """三方核对 ⇒ (问题清单, 登记项清单)。

    `登记项`是**按设计如此、不报红**的东西(库原语、只在一侧存在的字段)。
    """
    problems: List[Problem] = []
    notes: List[str] = []

    # 内核自己的对账报告(独立证人)—— 后面要用它审"检查本身有没有漏"。
    report = sides.kernel_report

    registry = {key_of(entry): entry for entry in sides.registry}
    catalog_all = {key_of(entry): entry for entry in sides.catalog_entries}
    view = {key_of(entry): entry for entry in sides.view_entries}

    # ---- 库原语(`kind=primitive`)—— 不在注册表是**设计如此** ⇒ 单独登记,不许报红 ----
    primitives = [key for key, entry in catalog_all.items() if entry.get("kind") == "primitive"]
    models = model_ids()
    for key in sorted(primitives):
        if key in registry:
            problems.append(
                Problem(
                    code="primitive_in_registry",
                    key=key,
                    message="能力清单说它是库原语(不进 C ABI),可注册表里有它",
                    truth="catalog",
                    field="kind",
                    left=registry[key].get("kind_name"),
                    right="primitive",
                )
            )
            continue
        model_id = catalog_all[key].get("id")
        implementation = models.get(str(model_id))
        if implementation is None:
            problems.append(
                Problem(
                    code="primitive_without_impl",
                    key=key,
                    message=(
                        "能力清单说它是库原语,可在 kernel-rs/src/models/*.rs 里找不到它的 MODEL_ID"
                        " ⇒ 空头支票(能力清单不许声称没有实现的东西)"
                    ),
                    truth="catalog",
                )
            )
            continue
        notes.append(
            f"库原语(不进 C ABI ⇒ 不在注册表,**不是漂移**):{key}"
            f" —— 实现:kernel-rs/src/models/{implementation}"
            f" · 出处:{catalog_all[key].get('spec') or '无'}"
        )

    # ---- 集合核对 ①⇄ ② ----
    catalog_keys = {key for key in catalog_all if key not in primitives}
    for key in sorted(set(registry) - catalog_keys):
        problems.append(
            Problem(
                code="registry_only",
                key=key,
                message="注册表里有,能力清单里没有",
                truth="registry",
            )
        )
    for key in sorted(catalog_keys - set(registry)):
        problems.append(
            Problem(
                code="catalog_only",
                key=key,
                message="能力清单里有,注册表里没有(不可调用)",
                truth="registry",
            )
        )

    # ---- 字段核对(两边都有的条目)----
    for key in sorted(set(registry) & catalog_keys):
        reg = registry[key]
        cat = catalog_all[key]
        view_entry = view.get(key)
        table = view_entry or {}
        if reg.get("kind_name") != cat.get("kind"):
            problems.append(
                Problem(
                    code="field_mismatch",
                    key=key,
                    message="kind 不一致",
                    truth=TRUTH_BY_FIELD["kind"],
                    field="kind",
                    left=reg.get("kind_name"),
                    right=cat.get("kind"),
                )
            )
        if str(reg.get("summary") or "") != str(cat.get("summary") or ""):
            problems.append(
                Problem(
                    code="field_mismatch",
                    key=key,
                    message="描述(summary)不一致",
                    truth=TRUTH_BY_FIELD["summary"],
                    field="summary",
                    left=reg.get("summary"),
                    right=cat.get("summary"),
                )
            )
        for name in ("scope", "reads", "writes", "spec"):
            if name in ("reads", "writes"):
                left_value: Any = norm_names(table.get(name))
                right_value: Any = norm_names(cat.get(name))
            elif name == "spec":
                left_value = norm_spec(table.get(name))
                right_value = norm_spec(cat.get(name))
            else:
                left_value = table.get(name)
                right_value = cat.get(name)
            if left_value != right_value:
                problems.append(
                    Problem(
                        code="field_mismatch",
                        key=key,
                        message=f"{name} 不一致",
                        truth=TRUTH_BY_FIELD[name],
                        field=name,
                        left=json.dumps(left_value, ensure_ascii=False),
                        right=json.dumps(right_value, ensure_ascii=False),
                    )
                )

    # ---- CLI 口径核对 ③⇄ ②(视图必须照抄能力清单)----
    if sides.capability_block.get("status") != "loaded":
        problems.append(
            Problem(
                code="view_without_catalog",
                key="capability_manifest",
                message="CLI 没读到能力清单(退回注册表视图)——不许假装有",
                truth="view",
            )
        )
    for key in sorted(set(view) - catalog_keys):
        problems.append(
            Problem(
                code="view_only",
                key=key,
                message="CLI 清单里有,能力清单里没有",
                truth="catalog",
            )
        )
    for key in sorted(catalog_keys - set(view)):
        problems.append(
            Problem(
                code="view_missing",
                key=key,
                message="CLI 清单里没有这条(能力清单里有)",
                truth="catalog",
            )
        )
    for key in sorted(set(view) & catalog_keys):
        view_entry = view[key]
        cat = catalog_all[key]
        for name in ("tier", "domain", "authority", "supported", "supported_reason"):
            if view_entry.get(name) != cat.get(name):
                problems.append(
                    Problem(
                        code="view_mismatch",
                        key=key,
                        message=f"CLI 视图的 {name} 与能力清单不一致(视图必须照抄能力清单)",
                        truth="catalog",
                        field=name,
                        left=json.dumps(view_entry.get(name), ensure_ascii=False),
                        right=json.dumps(cat.get(name), ensure_ascii=False),
                    )
                )
        # 视图的描述面也必须与能力清单一致(描述面归一后比)
        for name in ("kind_name", "scope", "summary"):
            left_value = view_entry.get(name)
            right_value = cat.get("kind") if name == "kind_name" else cat.get(name)
            if str(left_value or "") != str(right_value or ""):
                problems.append(
                    Problem(
                        code="view_mismatch",
                        key=key,
                        message=f"CLI 视图的 {name} 与能力清单不一致",
                        truth="catalog",
                        field=name,
                        left=str(left_value),
                        right=str(right_value),
                    )
                )

    # ---- 审检查本身:内核与 CLI 都报了漂移,而本检查一条没抓到 ⇒ 本检查漏了 ----
    kernel_capability_problems = list(report.get("capability_problems") or []) if report else []
    cli_missing = list(sides.capability_block.get("missing") or [])
    cli_only = list(sides.capability_block.get("catalog_only") or [])
    if not problems:
        if kernel_capability_problems:
            problems.append(
                Problem(
                    code="checker_missed",
                    key="(内核 --library check)",
                    message=(
                        "内核报了能力清单漂移,本检查却一条没抓到 ⇒ **检查本身漏了**:"
                        + " | ".join(str(item) for item in kernel_capability_problems[:5])
                    ),
                    truth="catalog",
                )
            )
        if cli_missing or cli_only:
            problems.append(
                Problem(
                    code="checker_missed",
                    key="(CLI capability_manifest)",
                    message=(
                        "CLI 自报了漂移,本检查却一条没抓到 ⇒ **检查本身漏了**:"
                        + f"missing={cli_missing} catalog_only={cli_only}"
                    ),
                    truth="catalog",
                )
            )

    # ---- 内核自己的对账(独立证人)----
    for key in ("problems", "capability_problems"):
        for item in report.get(key) or []:
            problems.append(
                Problem(
                    code=f"kernel_{key}",
                    key="(内核 --library check)",
                    message=str(item),
                    truth="catalog",
                )
            )
    if report.get("ok") is not True:
        problems.append(
            Problem(
                code="kernel_not_ok",
                key="(内核 --library check)",
                message="内核自己的对账没通过(ok != true)",
                truth="catalog",
            )
        )
    if report.get("registry_entries") != len(sides.registry):
        problems.append(
            Problem(
                code="kernel_registry_count",
                key="(内核 --library check)",
                message=(
                    f"内核报的注册表条数({report.get('registry_entries')})"
                    f"与逐条清单条数({len(sides.registry)})不一致"
                ),
                truth="registry",
            )
        )
    return problems, notes


def fingerprint_reproducible(kernel_path: str) -> Optional[str]:
    """清单指纹**可复现**:跑两次,`manifest_hash` 必须一样。"""
    _, first, _ = run_kernel(kernel_path, ["--library", "manifest", "--json"])
    _, second, _ = run_kernel(kernel_path, ["--library", "manifest", "--json"])
    try:
        left = json.loads(first).get("manifest_hash")
        right = json.loads(second).get("manifest_hash")
    except json.JSONDecodeError:
        return None
    if left != right:
        return f"两次跑的 manifest_hash 不一样:{left} vs {right}"
    return None


# ---- 负向自证 -----------------------------------------------------------------


def mutate_catalog(entries: List[Dict[str, Any]], mode: str) -> Tuple[List[Dict[str, Any]], str]:
    """在**副本**上做一次故意的破坏 ⇒ 返回(坏掉的条目表, 被改的那条 key)。"""
    broken = json.loads(json.dumps(entries, ensure_ascii=False))
    target = None
    for entry in broken:
        if entry.get("kind") != "primitive":
            target = entry
            break
    if target is None:
        raise RuntimeError("能力清单里没有可破坏的 ABI 条目")
    key = key_of(target)
    if mode == "summary":
        target["summary"] = str(target.get("summary") or "") + " ← 故意改坏(summary)"
    elif mode == "delete":
        broken = [entry for entry in broken if key_of(entry) != key]
    elif mode == "tier":
        target["tier"] = "T9-故意改坏"
    elif mode == "kind":
        target["kind"] = "primitive"
    else:
        raise ValueError(f"未知的破坏方式:{mode}")
    return broken, key


def selftest(kernel_path: str, catalog_path: str) -> int:
    """负向自证:**故意改坏 ⇒ 必须红**;不改 ⇒ 必须绿。

    ★ 只在**临时副本**上做破坏 ⇒ `models/catalog.json`(Lead 共享文件)**一个字节都不动**。
    """
    original = read_json(catalog_path)
    base_entries = list(original.get("entries") or [])
    cases = [
        ("summary", "故意改一条 summary", ("summary",)),
        ("delete", "故意删一条", ("registry_only", "view_missing")),
        ("tier", "故意改一条 tier", ("tier",)),
        ("kind", "故意改一条 kind", ("kind",)),
    ]
    failures: List[str] = []

    # ---- 对照组:没改坏 ⇒ 必须绿(否则下面的"红"没有意义)----
    sides = collect(kernel_path, catalog_path)
    control_problems, _ = compare(sides)
    if control_problems:
        failures.append(
            "对照组不绿(未改坏的能力清单就报红 ⇒ 检查本身有问题):"
            + " | ".join(problem.render() for problem in control_problems[:5])
        )
        print("[自证] 对照组:✗(不该红却红了)")
    else:
        print("[自证] 对照组(不改坏 ⇒ 绿):✓")

    for mode, label, expect in cases:
        broken_entries, key = mutate_catalog(base_entries, mode)
        with tempfile.TemporaryDirectory(prefix="library-truth-selftest-") as work:
            broken_path = os.path.join(work, "catalog.json")
            with open(broken_path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "schema": original.get("schema"),
                        "source": original.get("source"),
                        "domains": original.get("domains"),
                        "entries": broken_entries,
                    },
                    handle,
                    ensure_ascii=False,
                    indent=1,
                )
            broken_sides = collect(kernel_path, broken_path)
            problems, _ = compare(broken_sides)
        hits = [
            problem
            for problem in problems
            if problem.field in expect or problem.code in expect
        ]
        mentioned = any(key in problem.render() for problem in problems)
        if not problems:
            failures.append(f"{label}:✗ 改了却**没报红**(检查抓不到这种漂移)")
            print(f"[自证] {label}:✗(没报红)")
            continue
        if not hits:
            failures.append(
                f"{label}:✗ 报了红,但没有指到字段 {expect}:"
                + " | ".join(problem.render() for problem in problems[:5])
            )
            print(f"[自证] {label}:✗(报红了,但没指到字段)")
            continue
        if not mentioned:
            failures.append(f"{label}:✗ 报了红,但没提到那条:{key}")
            print(f"[自证] {label}:✗(报红了,但没提到那条)")
            continue
        print(f"[自证] {label}:✓ 红了({len(problems)} 处;例:{hits[0].render()})")

    if failures:
        print("\n[自证] 失败:", file=sys.stderr)
        for item in failures:
            print(f"  · {item}", file=sys.stderr)
        return 1
    print("[自证] 全部负向用例都按预期变红 ⇒ 检查**抓得住**漂移。")
    return 0


# ---- 主流程 -------------------------------------------------------------------


def report_text(sides: Sides, problems: List[Problem], notes: List[str]) -> str:
    lines: List[str] = []
    primitives = sorted(
        key_of(entry)
        for entry in sides.catalog_entries
        if entry.get("kind") == "primitive"
    )
    lines.append("== 库的三份表示 · 三方对齐 ==")
    lines.append(f"① 注册表(可调用性真源)      : {len(sides.registry)} 条")
    lines.append(f"② 能力清单(描述与出处真源)  : {len(sides.catalog_entries)} 条")
    lines.append(f"③ CLI 清单(视图)            : {len(sides.view_entries)} 条")
    lines.append(f"   能力清单里的库原语(不在注册表): {len(primitives)} 条")
    for key in primitives:
        lines.append(f"     · {key}")
    lines.append(f"   清单指纹 manifest_hash   : {sides.manifest_hash}")
    lines.append(f"   能力面指纹 capability_hash: {sides.capability_hash}")
    if notes:
        lines.append("-- 登记项(按设计如此,不报红)--")
        for note in notes:
            lines.append(f"   · {note}")
    if problems:
        lines.append(f"-- 漂移({len(problems)} 处)——**红**--")
        for problem in problems:
            lines.append(f"   ✗ {problem.render()}")
    else:
        lines.append("-- 漂移:无 —— 三方一致 ✓")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="库的三份表示 · 三方对齐机检 + 负向自证",
    )
    parser.add_argument("--selftest", action="store_true", help="负向自证(故意改坏 ⇒ 必须红)")
    parser.add_argument("--json", action="store_true", help="机读报告(JSON)")
    parser.add_argument("--catalog", default=DEFAULT_CATALOG, help="能力清单路径(默认 models/catalog.json)")
    parser.add_argument("--kernel", default=DEFAULT_KERNEL, help="内核二进制路径(默认 kernel-rs/target/release/simspace-kernel)")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.catalog):
        return fail_env(f"能力清单读不到:{args.catalog}")

    kernel_path = ensure_kernel(args.kernel)
    if kernel_path is None:
        return fail_env("内核二进制既没有也构建不出来 ⇒ 三方核对无法进行")

    if args.selftest:
        return selftest(kernel_path, args.catalog)

    try:
        sides = collect(kernel_path, args.catalog)
    except (RuntimeError, OSError, json.JSONDecodeError) as error:
        return fail_env(str(error))

    problems, notes = compare(sides)
    drift = fingerprint_reproducible(kernel_path)
    if drift:
        problems.append(
            Problem(
                code="hash_not_reproducible",
                key="manifest_hash",
                message=drift,
                truth="view",
            )
        )

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not problems,
                    "registry_entries": len(sides.registry),
                    "catalog_entries": len(sides.catalog_entries),
                    "view_entries": len(sides.view_entries),
                    "manifest_hash": sides.manifest_hash,
                    "capability_hash": sides.capability_hash,
                    "notes": notes,
                    "problems": [problem.to_json() for problem in problems],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(report_text(sides, problems, notes))

    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
