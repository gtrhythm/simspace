#!/usr/bin/env python3
"""TC PoC —— "模型 = 程序"基座的**可跑原型**(不改动内核)。

这个文件实现新架构的核心机制,用来**证明**四件在旧设计下不可能的事:
  ① 模型规模不再受"人手写得完"限制(程序生成 20 万个实体);
  ② 关系类型可以在运行时由程序**新增**(旧设计的封闭词表做不到);
  ③ 观测量可以由程序定义(旧设计的 `probes.py` 硬编码做不到);
  ④ **不终止**的程序会被**预算**截断,并留下结构化错误 + 见证点
     —— 而系统**无法**在事先证明它会终止(这正是图灵完备的代价,必须诚实面对)。

它同时展示新架构的**证据制度**:
  证书带 `verification_regime`(certified / partial / unchecked / failed),
  带程序哈希、Spec 哈希、种子、预算消耗,以及"没有被检查的部分"的清单。

用法:
    python3 docs/research/verification/TC_POC_run.py
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import platform
import sys
import time
import traceback
from typing import Any, Callable, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_KERNEL = os.path.abspath(os.path.join(_HERE, "..", "..", "..", "kernel"))
if _KERNEL not in sys.path:
    sys.path.insert(0, _KERNEL)

from simspace.units import dim_eq, dim_str, parse_quantity   # noqa: E402

SCHEMA = "simspace/tc-certificate@1"
DEFAULT_FUEL = 5_000_000
DEFAULT_DEADLINE = 10.0
DEFAULT_MAX_DEPTH = 200
DEFAULT_MAX_NODES = 5_000_000

# 认证子集允许 import 的模块(白名单;TC 不要求限制 import,这里是为了"可审计")
IMPORT_ALLOWLIST = {"math", "cmath", "random", "numpy", "itertools", "functools",
                    "collections", "typing", "dataclasses", "statistics", "json"}


# ====================================================================== 预算
class BudgetExceeded(Exception):
    def __init__(self, kind: str, detail: str):
        self.kind = kind
        self.detail = detail
        super().__init__(f"{kind}: {detail}")


class Budget:
    """燃料 / 时限 / 深度 / 输出规模 —— 图灵完备系统里**唯一**的刹车。"""

    def __init__(self, fuel=DEFAULT_FUEL, deadline=DEFAULT_DEADLINE,
                 max_depth=DEFAULT_MAX_DEPTH, max_nodes=DEFAULT_MAX_NODES):
        self.fuel_limit = fuel
        self.fuel = fuel
        self.deadline = deadline
        self.max_depth = max_depth
        self.max_nodes = max_nodes
        self.t0 = time.perf_counter()
        self.depth = 0
        self.max_depth_seen = 0
        self.truncated_at: Optional[str] = None
        self.truncated_line: Optional[int] = None
        self.truncated_func: Optional[str] = None

    # -- 供模型程序主动调用(推荐写法:长循环里定期 check)
    def check(self):
        if self.fuel <= 0:
            raise BudgetExceeded("FUEL_EXHAUSTED", "模型程序耗尽燃料预算")
        if time.perf_counter() - self.t0 > self.deadline:
            raise BudgetExceeded("DEADLINE_EXCEEDED", "模型程序超过墙钟时限")

    def used_ms(self):
        return round((time.perf_counter() - self.t0) * 1000, 3)


class _Tracer:
    """只对**模型程序文件**计燃料 —— 燃料是用户代码的属性,不是运行时的属性。"""

    def __init__(self, program_path: str, budget: Budget):
        self.program_path = os.path.abspath(program_path)
        self.budget = budget

    def __call__(self, frame, event, arg):
        try:
            if os.path.abspath(frame.f_code.co_filename) != self.program_path:
                return None
        except Exception:                        # noqa: BLE001
            return None
        if event == "line":
            self.budget.fuel -= 1
            if self.budget.fuel <= 0:
                self.budget.truncated_at = "FUEL_EXHAUSTED"
                self.budget.truncated_line = frame.f_lineno
                self.budget.truncated_func = frame.f_code.co_name
                raise BudgetExceeded("FUEL_EXHAUSTED",
                                     f"模型程序在 {frame.f_code.co_name}:{frame.f_lineno} "
                                     f"处耗尽燃料")
        elif event == "call":
            self.budget.depth += 1
            self.budget.max_depth_seen = max(self.budget.max_depth_seen, self.budget.depth)
            if self.budget.depth > self.budget.max_depth:
                self.budget.truncated_at = "MAX_DEPTH"
                raise BudgetExceeded("MAX_DEPTH",
                                     f"模型程序递归深度超过 {self.budget.max_depth}")
        elif event == "return":
            self.budget.depth = max(0, self.budget.depth - 1)
        return self

    def __enter__(self):
        self._prev = sys.gettrace()
        sys.settrace(self)
        return self

    def __exit__(self, *exc):
        sys.settrace(self._prev)
        return False


# ====================================================================== 上下文
class TypeDecl:
    """关系类型声明 —— 由**程序**提供(旧设计里这是一张封闭的表)。"""

    def __init__(self, name, ports=None, params=None, conservation=None, arity=(2,),
                 provides=None, desc=""):
        self.name = name
        self.ports = dict(ports or {})      # port -> dim(str)
        self.params = dict(params or {})    # param -> dim(str)
        self.conservation = list(conservation or [])
        self.arity = tuple(arity)
        self.provides = list(provides or [])
        self.desc = desc

    def to_json(self):
        return {"name": self.name, "ports": self.ports, "params": self.params,
                "conservation": self.conservation, "arity": list(self.arity),
                "provides": self.provides, "desc": self.desc}


class Ctx:
    """模型程序拿到的能力集合。**能拿到什么 = 能做什么**(能力式设计)。"""

    def __init__(self, budget: Budget, seed: int = 20261021):
        self.budget = budget
        self.seed = seed
        self.types: Dict[str, TypeDecl] = {}
        self.behaviors: Dict[str, Callable] = {}
        self.observers: Dict[str, Callable] = {}
        self.entities: List[Dict[str, Any]] = []
        self.relations: List[Dict[str, Any]] = []
        self.predicates: List[Dict[str, Any]] = []
        self.space: Dict[str, Any] = {"gravity": [0.0, -9.80665, 0.0]}
        self.logs: List[str] = []
        self.notes: List[str] = []

    # -- 扩展点:类型 / 行为 / 观测量 --------------------------------------
    def define_type(self, name, **kw) -> TypeDecl:
        td = TypeDecl(name, **kw)
        self.types[name] = td
        return td

    def behavior(self, name):
        def deco(fn):
            self.behaviors[name] = fn
            return fn
        return deco

    def observer(self, name):
        def deco(fn):
            self.observers[name] = fn
            return fn
        return deco

    # -- 建模 -------------------------------------------------------------
    def entity(self, id, **kw):
        self.entities.append(dict(id=id, **kw))
        return self.entity

    def relation(self, id, type, between, params=None, **kw):
        self.relations.append(dict(id=id, type=type, between=list(between),
                                   params=dict(params or {}), **kw))
        return self.relation

    def predicate(self, id, expr, depends_on=None, desc=""):
        self.predicates.append(dict(id=id, expr=expr,
                                    depends_on=list(depends_on or []), desc=desc))
        return self.predicate

    def log(self, msg):
        self.logs.append(str(msg))

    def note(self, msg):
        self.notes.append(str(msg))

    def rng(self, salt=0):
        import random
        r = random.Random((self.seed, salt).__hash__() & 0xFFFFFFFF)
        return r

    def spec(self) -> Dict[str, Any]:
        return {
            "space": self.space,
            "entities": self.entities,
            "relations": self.relations,
            "query": {"predicates": self.predicates},
            "types": [t.to_json() for t in self.types.values()],
            "behaviors": sorted(self.behaviors.keys()),
            "observers": sorted(self.observers.keys()),
        }


# ============================================================ 认证子集分析(玩具版)
def analyze_checked_subset(path: str) -> Dict[str, Any]:
    """静态判断模型程序是否落在**可认证子集**里。

    ⚠ 这是**玩具版**:只做少数几条保守检查,目的是让"certified / unchecked"这个
    分档在原型里**真的可区分**,而不是宣称我们已经有了完备的检查器。
    真实实现需要:终止性分析、别名/逃逸分析、维度类型推导、效果系统。
    """
    reasons: List[str] = []
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return {"ok": False, "reasons": [f"语法错误: {e}"]}

    defs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

    for node in ast.walk(tree):
        if isinstance(node, ast.While):
            seg = ast.unparse(node.test)
            if "budget" not in seg and "range" not in seg:
                reasons.append(f"第 {node.lineno} 行:while 循环的终止性无法静态证明")
        if isinstance(node, ast.Call):
            fn = ast.unparse(node.func)
            if fn in ("eval", "exec", "compile", "__import__"):
                reasons.append(f"第 {node.lineno} 行:使用了 {fn}(动态代码)")
            if fn in ("open", "input"):
                reasons.append(f"第 {node.lineno} 行:使用了 {fn}(逃逸到进程外)")
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            reasons.append(f"第 {node.lineno} 行:使用了 global/nonlocal")
        if isinstance(node, ast.Import):
            for a in node.names:
                root = a.name.split(".")[0]
                if root not in IMPORT_ALLOWLIST:
                    reasons.append(f"第 {node.lineno} 行:import 了不在白名单里的 {a.name}")
        if isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root not in IMPORT_ALLOWLIST and root != "tc_poc_runtime":
                reasons.append(f"第 {node.lineno} 行:from-import 了不在白名单里的 {node.module}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            reasons.append(f"第 {node.lineno} 行:访问了 dunder 属性 {node.attr}")

    # 自递归(无界递归):检查函数体内是否调用自身且没有递减参数
    for name, fn in defs.items():
        for node in ast.walk(fn):
            if isinstance(node, ast.Call) and ast.unparse(node.func).split("(")[0] == name:
                reasons.append(f"函数 {name} 自我递归:认证子集要求结构递归或有界递归")
                break

    return {"ok": not reasons, "reasons": reasons}


# ==================================================================== Spec 检查
def check_spec(spec: Dict[str, Any], types: Dict[str, TypeDecl]) -> List[Dict[str, Any]]:
    """对**产物**做与今天 L1/L2 同类的检查(引用完整性 /  arity / 量纲)。

    注意:检查的是**产物**,不是程序 —— 程序的可信度由 `verification_regime` 另一维承担。
    """
    diags: List[Dict[str, Any]] = []

    def err(code, path, message, expected=None, actual=None):
        d = {"level": "L2", "code": code, "path": path, "message": message,
             "fatal": True}
        if expected is not None:
            d["expected"] = expected
        if actual is not None:
            d["actual"] = actual
        diags.append(d)

    ids = [e["id"] for e in spec["entities"]]
    if len(set(ids)) != len(ids):
        err("DUPLICATE_ENTITY_ID", "$.entities", "实体 id 重复")
    idset = set(ids)

    for i, r in enumerate(spec["relations"]):
        path = f"$.relations[{r['id']}]"
        td = types.get(r["type"])
        if td is None:
            err("UNKNOWN_RELATION_TYPE", path + ".type",
                f"未知关系类型: {r['type']}",
                expected=sorted(types), actual=r["type"])
            continue
        if len(r["between"]) not in td.arity:
            err("BAD_ARITY", path + ".between",
                f"关系 {r['type']} 需要 {'/'.join(map(str, td.arity))} 个参与实体,"
                f"实际 {len(r['between'])}",
                expected=f"{td.arity} 个 id", actual=f"{len(r['between'])} 个")
        for j, eid in enumerate(r["between"]):
            if eid not in idset:
                err("DANGLING_REFERENCE", f"{path}.between[{j}]",
                    f"引用了不存在的实体: {eid}",
                    expected="已定义实体 id", actual=eid)
        for pname, pval in (r.get("params") or {}).items():
            pd = td.params.get(pname)
            if pd is None:
                continue
            try:
                qv = parse_quantity(str(pval))
            except ValueError as e:
                err("PARAM_PARSE_ERROR", f"{path}.params.{pname}", str(e))
                continue
            if not dim_eq(qv.dim, parse_quantity(f"1 {pd}").dim):
                err("DIM_MISMATCH", f"{path}.params.{pname}",
                    f"参数 {pname} 量纲错误",
                    expected=pd, actual=dim_str(qv.dim))
    return diags


# ==================================================================== 数值阶段
def simulate(spec: Dict[str, Any], ctx: Ctx, horizon: float = 1.0) -> Dict[str, Any]:
    """极简数值阶段:自由落体 + 程序自定义观测量。

    ⚠ 故意做得很小 —— 原型要证明的是**基座机制**,不是物理精度。
    """
    g = float(spec["space"].get("gravity", [0, -9.80665, 0])[1])
    t = float(horizon)
    obs: Dict[str, float] = {}
    world: List[Dict[str, Any]] = []
    max_drop = 0.0
    for e in spec["entities"]:
        y0 = float(e.get("y0", 0.0))
        y = y0 + 0.5 * g * t * t
        v = g * t
        world.append({"id": e["id"], "y": y, "v": v, "y0": y0,
                      "mass": float(e.get("mass", 1.0))})
        max_drop = max(max_drop, y0 - y)
    obs["max_drop"] = max_drop
    obs["entity_count"] = float(len(spec["entities"]))
    by_id = {w["id"]: w for w in world}

    # 程序定义的关系行为:只拿**关系两端的局部量** + 参数(不变量 3 的纪律)
    for r in spec["relations"]:
        fn = ctx.behaviors.get(r["type"])
        if fn is None:
            continue
        local = {"params": {}, "params_raw": dict(r.get("params") or {})}
        for k, v in (r.get("params") or {}).items():
            try:
                local["params"][k] = parse_quantity(str(v)).value
            except ValueError:
                local["params"][k] = v
        for key, eid in zip(("a", "b"), r["between"]):
            local[key] = by_id.get(eid, {})
        try:
            ports = fn(local) or {}
        except Exception as e:                    # noqa: BLE001
            ctx.note(f"关系 {r['id']} 的行为求值失败: {type(e).__name__}: {e}")
            continue
        for pname, pval in ports.items():
            try:
                v = float(pval)
            except (TypeError, ValueError):
                continue
            obs[f"{r['id']}.{pname}"] = v
            td = ctx.types.get(r["type"])
            if td and pname in td.provides:
                obs[pname] = max(obs.get(pname, v), v)

    for name, fn in ctx.observers.items():
        try:
            obs[f"obs.{name}"] = float(fn(world))
        except Exception as e:                   # noqa: BLE001
            obs[f"obs.{name}"] = float("nan")
            ctx.note(f"观测量 {name} 求值失败: {type(e).__name__}: {e}")
    return {"observables": obs, "world": world}


def evaluate(spec, obs) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in spec["query"]["predicates"]:
        expr = p["expr"]
        import re
        m = re.match(r"^\s*([A-Za-z_][\w.]*)\s*(<=|>=|==|<|>|!=)\s*(.+?)\s*$", expr)
        if not m:
            out.append({"predicate": p["id"], "verdict": "ERROR",
                        "expr": expr, "reason": f"无法解析的谓词: {expr!r}"})
            continue
        metric, op, rhs = m.group(1), m.group(2), m.group(3)
        try:
            thr = float(parse_quantity(rhs).value)
        except ValueError as e:
            out.append({"predicate": p["id"], "verdict": "ERROR", "expr": expr,
                        "reason": f"阈值解析失败: {e}"})
            continue
        if metric not in obs:
            out.append({"predicate": p["id"], "verdict": "UNKNOWN", "expr": expr,
                        "reason": f"可观测量缺失: ['{metric}'];当前实现集无法判定该谓词"})
            continue
        val = obs[metric]
        ok = {"<": val < thr, "<=": val <= thr, ">": val > thr,
              ">=": val >= thr, "==": val == thr, "!=": val != thr}[op]
        margin = ((thr - val) / abs(thr) if op in ("<", "<=") and thr
                  else (val - thr) / abs(thr) if op in (">", ">=") and thr
                  else -abs(val - thr))
        out.append({"predicate": p["id"], "verdict": "PASS" if ok else "FAIL",
                    "expr": expr, "value": val, "threshold": thr, "margin": margin})
    return out


# ==================================================================== 主流程
def run_model(path: str, budget_kw: Optional[Dict[str, Any]] = None,
              horizon: float = 1.0) -> Dict[str, Any]:
    path = os.path.abspath(path)
    with open(path, "rb") as f:
        prog_sha = hashlib.sha256(f.read()).hexdigest()
    budget = Budget(**(budget_kw or {}))
    t0 = time.perf_counter()
    ctx = Ctx(budget)
    regime_detail = {"program": "unchecked", "spec": "n/a", "program_reasons": [],
                     "spec_reasons": []}
    diagnostics: List[Dict[str, Any]] = []
    certs: List[Dict[str, Any]] = []
    spec: Optional[Dict[str, Any]] = None
    fatal: Optional[Dict[str, Any]] = None

    # 1) 静态:模型程序是否在认证子集里
    analysis = analyze_checked_subset(path)
    regime_detail["program"] = "certified" if analysis["ok"] else "unchecked"
    regime_detail["program_reasons"] = analysis["reasons"]
    if not analysis["ok"]:
        diagnostics.append({"level": "L1", "code": "OUTSIDE_CHECKED_SUBSET",
                            "path": "$", "fatal": False,
                            "message": "模型程序不在认证子集内:只做运行时检查",
                            "reasons": analysis["reasons"]})

    # 2) 执行:在预算下跑 build(ctx)
    try:
        mod_spec = importlib.util.spec_from_file_location("tc_poc_model", path)
        mod = importlib.util.module_from_spec(mod_spec)
        sys.modules["tc_poc_model"] = mod
        with _Tracer(path, budget):
            mod_spec.loader.exec_module(mod)
            if not hasattr(mod, "build"):
                raise AttributeError("模型程序必须导出 build(ctx)")
            spec = mod.build(ctx)
    except BudgetExceeded as e:
        fatal = {"code": e.kind, "message": e.detail,
                 "witness": {"file": os.path.basename(path),
                             "line": budget.truncated_line,
                             "function": budget.truncated_func,
                             "fuel_used": budget.fuel_limit - budget.fuel,
                             "max_depth_seen": budget.max_depth_seen}}
    except RecursionError:
        fatal = {"code": "MAX_DEPTH", "message": "模型程序递归过深",
                 "witness": {"file": os.path.basename(path)}}
    except Exception as e:                        # noqa: BLE001
        fatal = {"code": "MODEL_PROGRAM_ERROR",
                 "message": f"{type(e).__name__}: {e}",
                 "witness": {"file": os.path.basename(path),
                             "traceback": traceback.format_exc(limit=3).splitlines()[-3:]}}

    # 3) 静态:对产物 Spec 做检查
    spec_diags: List[Dict[str, Any]] = []
    if spec is not None:
        spec_json = json.dumps(spec, ensure_ascii=False, sort_keys=True).encode()
        spec_sha = hashlib.sha256(spec_json).hexdigest()
        spec_diags = check_spec(spec, ctx.types)
        if spec_diags:
            regime_detail["spec"] = "failed"
            regime_detail["spec_reasons"] = [d["message"] for d in spec_diags]
            diagnostics.extend(spec_diags)
        else:
            regime_detail["spec"] = "certified"
    else:
        spec_sha = None

    # 4) 分档
    if fatal is not None:
        regime = "failed"
    elif spec_diags:
        # 产物检查不通过 ⇒ 模型非法,不进入数值阶段
        regime = "failed"
        fatal = {"code": "SPEC_CHECK_FAILED",
                 "message": "; ".join(d["message"] for d in spec_diags),
                 "witness": {"file": os.path.basename(path),
                             "diagnostics": [d["code"] for d in spec_diags]}}
    elif regime_detail["program"] == "certified" and regime_detail["spec"] == "certified":
        regime = "certified"
    elif regime_detail["spec"] == "certified":
        regime = "partial"
    else:
        regime = "unchecked"

    # 5) 数值阶段 + 判定
    if fatal is None and spec is not None:
        sim = simulate(spec, ctx, horizon)
        certs = evaluate(spec, sim["observables"])
    elif fatal is not None:
        certs = [{"predicate": p["id"], "verdict": "UNKNOWN",
                  "expr": p["expr"],
                  "reason": f"模型程序未成功执行({fatal['code']}),无法判定该谓词"}
                 for p in (spec["query"]["predicates"] if spec else [])]

    verdict_counts: Dict[str, int] = {}
    for c in certs:
        verdict_counts[c["verdict"]] = verdict_counts.get(c["verdict"], 0) + 1

    return {
        "schema": SCHEMA,
        "model": os.path.basename(path),
        "verification_regime": regime,
        "regime_detail": regime_detail,
        "program": {"path": os.path.basename(path), "sha256": prog_sha,
                    "python": platform.python_version()},
        "provenance": {"spec_sha256": spec_sha, "seed": ctx.seed,
                       "wall_ms": round((time.perf_counter() - t0) * 1000, 3),
                       "engine": "tc-poc"},
        "budget": {"fuel_limit": budget.fuel_limit,
                   "fuel_used": budget.fuel_limit - budget.fuel,
                   "deadline_s": budget.deadline,
                   "max_depth": budget.max_depth,
                   "max_depth_seen": budget.max_depth_seen},
        "spec_stats": {"entities": len(spec["entities"]) if spec else 0,
                       "relations": len(spec["relations"]) if spec else 0,
                       "types": len(ctx.types),
                       "behaviors": len(ctx.behaviors),
                       "observers": len(ctx.observers)},
        "fatal": fatal,
        "diagnostics": diagnostics,
        "certificates": certs,
        "summary": (f"{verdict_counts.get('PASS', 0)} passed, "
                    f"{verdict_counts.get('FAIL', 0)} failed, "
                    f"{verdict_counts.get('UNKNOWN', 0)} unknown"),
        "notes": ctx.notes,
    }
