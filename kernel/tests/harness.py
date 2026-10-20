"""回归测试的断言与工具层。

设计原则:
  * 纯标准库,不引 pytest —— 保证容器内(无外网/无 pip)也能跑。
  * 断言失败必须打印 **期望 vs 实际** 以及能定位的上下文
    (场景名 / 谓词名 / 可观测量名 / run_id)。
  * 不做"任何错误都算过"式的宽松判定:错误码、层、路径都要对上。
"""
from __future__ import annotations

import json
import math
import os
from typing import Any, Dict, Iterable, List, Optional, Sequence

HERE = os.path.dirname(os.path.abspath(__file__))
KERNEL_DIR = os.path.dirname(HERE)
PROJECT_DIR = os.path.dirname(KERNEL_DIR)
EXAMPLES_DIR = os.path.join(PROJECT_DIR, "examples")
BASELINE_DIR = os.path.join(HERE, "baseline")

BASELINE_SCHEMA = "simspace/baseline@1"


class TestFailure(AssertionError):
    """断言失败(带上下文)。"""


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return f"{v:.10g}"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return repr(v)


class Ctx:
    """断言器:所有方法都要求给出可定位的上下文描述。"""

    def __init__(self, name: str):
        self.name = name

    # ------------------------------------------------------------ 基本断言
    def fail(self, msg: str):
        raise TestFailure(f"[{self.name}] {msg}")

    def ok(self, cond: bool, msg: str, extra: str = ""):
        if not cond:
            self.fail(msg + (("\n      " + extra) if extra else ""))

    def eq(self, actual: Any, expected: Any, what: str, extra: str = ""):
        if actual != expected:
            self.fail(f"{what} 不匹配\n      期望: {_fmt(expected)}\n      实际: {_fmt(actual)}"
                      + (("\n      " + extra) if extra else ""))

    def ne(self, actual: Any, unexpected: Any, what: str, extra: str = ""):
        if actual == unexpected:
            self.fail(f"{what} 不应等于 {_fmt(unexpected)}" + (("\n      " + extra) if extra else ""))

    def close(self, actual: Optional[float], expected: float, what: str,
              abs_tol: float = 1e-9, rel_tol: float = 1e-6, extra: str = ""):
        if actual is None:
            self.fail(f"{what} 缺失\n      期望: {_fmt(expected)}(±{abs_tol})"
                      + (("\n      " + extra) if extra else ""))
        try:
            a = float(actual)
        except (TypeError, ValueError):
            self.fail(f"{what} 不是数值: {_fmt(actual)}\n      期望: {_fmt(expected)}"
                      + (("\n      " + extra) if extra else ""))
        tol = max(abs_tol, rel_tol * abs(float(expected)))
        if not (abs(a - float(expected)) <= tol):
            self.fail(f"{what} 超出容差\n      期望: {_fmt(expected)} ±{tol:g}\n      实际: {_fmt(a)}"
                      + (("\n      " + extra) if extra else ""))

    def contains(self, haystack: Any, needle: Any, what: str, extra: str = ""):
        if needle not in haystack:
            self.fail(f"{what} 未包含 {_fmt(needle)}\n      实际内容: {_fmt(haystack)}"
                      + (("\n      " + extra) if extra else ""))

    # ------------------------------------------------------------ 证书断言
    def certificate(self, cert: Dict[str, Any], expect_verdict: Optional[str] = None,
                    scenario: str = "", expect_attribution: Optional[bool] = None,
                    expect_witness: Optional[bool] = None):
        pid = cert.get("predicate", "?")
        extra = f"场景={scenario} 谓词={pid} run_id={cert.get('run_id', '-')}"
        self.ok("verdict" in cert, f"证书缺少 verdict 字段", extra)
        if expect_verdict is not None:
            self.eq(cert.get("verdict"), expect_verdict, f"谓词 {pid} 的判定", extra)
        self.ok("witness" in cert, f"证书 {pid} 缺少 witness 字段", extra)
        self.ok("assumptions" in cert, f"证书 {pid} 缺少 assumptions 字段", extra)
        self.ok(bool(cert.get("assumptions")), f"证书 {pid} 的 assumptions 为空", extra)
        self.ok("evidence" in cert, f"证书 {pid} 缺少 evidence 字段", extra)
        if expect_attribution is True:
            self.ok(bool(cert.get("attribution")),
                    f"失败谓词 {pid} 缺少 attribution(归因)", extra)
        if expect_attribution is False:
            self.ok(not cert.get("attribution"),
                    f"通过谓词 {pid} 不应有 attribution", extra)
        if expect_witness is True:
            w = cert.get("witness") or {}
            self.ok(bool(w), f"谓词 {pid} 的 witness 为空", extra)
        return cert


# ------------------------------------------------------------------ 场景工具
def scenario_path(name: str) -> str:
    return os.path.join(EXAMPLES_DIR, f"{name}.json")


def load_scenario(name: str) -> Dict[str, Any]:
    path = scenario_path(name)
    if not os.path.exists(path):
        raise TestFailure(f"场景文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def baseline_path(name: str) -> str:
    return os.path.join(BASELINE_DIR, f"{name}.json")


def load_baseline(name: str) -> Dict[str, Any]:
    path = baseline_path(name)
    if not os.path.exists(path):
        raise TestFailure(
            f"基线快照缺失: {path}\n"
            f"      请先运行 `python3 -m simspace.cli selftest --update-baseline` 生成。")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_baseline(name: str, data: Dict[str, Any]) -> str:
    os.makedirs(BASELINE_DIR, exist_ok=True)
    path = baseline_path(name)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    return path


# ------------------------------------------------------------------ 诊断提取
def diagnostics_with(res: Dict[str, Any], level: str, code: str) -> List[Dict[str, Any]]:
    """从 plan/run 结果里挑出指定层+错误码的诊断。"""
    out = []
    for d in res.get("diagnostics", []) or []:
        if d.get("level") == level and d.get("code") == code:
            out.append(d)
    return out


def all_codes(res: Dict[str, Any]) -> List[str]:
    return [f"{d.get('level')}:{d.get('code')}" for d in res.get("diagnostics", []) or []]


def relation_of(doc: Dict[str, Any], rid: str) -> Dict[str, Any]:
    for r in doc.get("relations", []) or []:
        if r.get("id") == rid:
            return r
    raise TestFailure(f"模型里找不到关系 {rid}")


def entity_of(doc: Dict[str, Any], eid: str) -> Dict[str, Any]:
    for e in doc.get("entities", []) or []:
        if e.get("id") == eid:
            return e
    raise TestFailure(f"模型里找不到实体 {eid}")


def drop_relation(doc: Dict[str, Any], rid: str) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    doc["relations"] = [r for r in doc.get("relations", []) if r.get("id") != rid]
    return doc


def set_relation_param(doc: Dict[str, Any], rid: str, name: str, value: Any) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    rel = relation_of(doc, rid)
    rel.setdefault("params", {})[name] = value
    return doc


def del_relation_param(doc: Dict[str, Any], rid: str, name: str) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    rel = relation_of(doc, rid)
    rel.get("params", {}).pop(name, None)
    return doc


def set_relation_type(doc: Dict[str, Any], rid: str, rtype: str) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    relation_of(doc, rid)["type"] = rtype
    return doc


def set_entity_property(doc: Dict[str, Any], eid: str, name: str, value: Any) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    ent = entity_of(doc, eid)
    ent.setdefault("properties", {})[name] = value
    return doc


def set_entity_state(doc: Dict[str, Any], eid: str, name: str, value: Any) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    ent = entity_of(doc, eid)
    ent.setdefault("state", {})[name] = value
    return doc


def set_predicate(doc: Dict[str, Any], pid: str, **kw) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    for p in doc.get("query", {}).get("predicates", []) or []:
        if p.get("id") == pid:
            p.update(kw)
            return doc
    raise TestFailure(f"模型里找不到谓词 {pid}")


def add_depends_on(doc: Dict[str, Any], pid: str, rid: str) -> Dict[str, Any]:
    doc = json.loads(json.dumps(doc))
    for p in doc.get("query", {}).get("predicates", []) or []:
        if p.get("id") == pid:
            p.setdefault("depends_on", []).append(rid)
            return doc
    raise TestFailure(f"模型里找不到谓词 {pid}")


def find_predicate(doc: Dict[str, Any], pid: str) -> Dict[str, Any]:
    for p in doc.get("query", {}).get("predicates", []) or []:
        if p.get("id") == pid:
            return p
    raise TestFailure(f"模型里找不到谓词 {pid}")


def certificate_of(res: Dict[str, Any], pid: str) -> Dict[str, Any]:
    for c in res.get("certificates", []) or []:
        if c.get("predicate") == pid:
            return c
    raise TestFailure(f"运行结果里找不到谓词 {pid} 的证书")
