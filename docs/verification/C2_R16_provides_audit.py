#!/usr/bin/env python3
"""C2 表达力论证:实现晶格契约(provides)与探针层实际产出之间的差集审计。

问题:`Impl.provides` 是**选档器**用来判断"这个实现能不能产出某个可观测量"的依据;
但真正产出可观测量的是 `probes.py`。两者若不一致,就会出现:
  · 选档器认为"能产出" ⇒ plan 说"可判定" ⇒ run 判 UNKNOWN(plan↔run 自相矛盾);
  · 或者反过来:选档器说"产不出" ⇒ plan 说"不可判定" ⇒ run 却给了 PASS。

本脚本做两件事:
  1) **静态**:解析 probes.py 的 AST,列出它**真正**会写进 obs 的名字(全局名 / 关系作用域后缀);
  2) **实证**:跑一遍可跑语料(全部 examples + 全部可跑的 C2 样例),收集实际出现的可观测量;
  3) 对注册表里每一个 `Impl.provides` 的名字给出三分类判定。

用法:
    cd /data/wyc/for_docker/simspace/kernel
    python3 ../docs/research/verification/C2_R16_provides_audit.py
"""
from __future__ import annotations

import ast
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
KERNEL = os.path.join(ROOT, "kernel")
VERIF = os.path.join(ROOT, "docs", "research", "verification")
EXAMPLES = os.path.join(ROOT, "examples")
sys.path.insert(0, KERNEL)

from simspace.registry import RELATION_TYPES          # noqa: E402
from simspace.run import run_document                 # noqa: E402

SEP = "=" * 78


# --------------------------------------------------------------- 静态
def static_probe_names():
    """从 probes.py 的 AST 里抽出所有会写进 obs 的名字。"""
    path = os.path.join(KERNEL, "simspace", "probes.py")
    with open(path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())
    literals = set()
    suffixes = set()
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for t in targets:
            if not isinstance(t, ast.Subscript):
                continue
            if not (isinstance(t.value, ast.Name) and t.value.id == "obs"):
                continue
            try:
                src = ast.unparse(t.slice)
            except Exception:                       # noqa: BLE001
                continue
            if src.startswith(("f\"", "f'")):
                body = src[2:-1]
                if "}" in body:
                    tail = body.rsplit("}", 1)[1]
                    if tail:
                        suffixes.add(tail)
                else:
                    suffixes.add(src)
            else:
                try:
                    literals.add(ast.literal_eval(t.slice))
                except Exception:                   # noqa: BLE001
                    suffixes.add(src)
    return literals, suffixes


# --------------------------------------------------------------- 实证
def corpus_observables():
    """跑遍可跑语料,收集真正出现过的可观测量。"""
    seen = {}
    docs = []
    for name in sorted(os.listdir(EXAMPLES)):
        if name.endswith(".json"):
            docs.append(os.path.join(EXAMPLES, name))
    for name in sorted(os.listdir(VERIF)):
        if name.startswith("C2_") and name.endswith(".json"):
            docs.append(os.path.join(VERIF, name))
    for path in docs:
        try:
            with open(path, "r", encoding="utf-8") as f:
                doc = json.load(f)
        except Exception:                           # noqa: BLE001
            continue
        try:
            res = run_document(doc, {"horizon": 1.0, "dt": 0.002, "artifact_dir": None})
        except Exception:                           # noqa: BLE001
            continue
        for k, v in (res.get("observables") or {}).items():
            seen.setdefault(k, []).append(os.path.basename(path))
    return seen


def main():
    print(SEP)
    print("C2 契约差集审计:Impl.provides  vs  probes.py 实际产出")
    print(SEP)

    literals, suffixes = static_probe_names()
    print()
    print("[1] probes.py 静态:全局可观测量名(%d 个)" % len(literals))
    print("    ", ", ".join(sorted(literals)))
    print()
    print("[2] probes.py 静态:关系作用域后缀(%d 个)" % len(suffixes))
    print("    ", ", ".join(sorted(suffixes)))

    seen = corpus_observables()
    print()
    print("[3] 实证语料:实际出现过的可观测量 %d 个(来自 %d 份模型)"
          % (len(seen), len({f for v in seen.values() for f in v})))

    # 汇总所有 provides
    promised = {}
    broken = []
    for rt in RELATION_TYPES.values():
        for impl in rt.implementations:
            if not isinstance(impl.provides, tuple):
                broken.append((f"{rt.name}/{impl.id}", impl.provides))
                continue
            for p in impl.provides:
                promised.setdefault(p, []).append(f"{rt.name}/{impl.id}")

    print()
    print("[0] provides 字段类型异常的实现(应为 tuple,实际是 str):")
    if not broken:
        print("    (无)")
    for name, val in broken:
        print("    %-28s provides=%r  ⇒ set(provides) = %s"
              % (name, val, sorted(set(val))))
        print("    %-28s ⇒ 声明的名字 '%s' **不在** set(provides) 里,覆盖判断永远失败"
              % ("", val))
    if broken:
        print("    ⇒ 见 C2_R17_torque_limit_contract.json(可跑)")

    exact = []
    scoped_only = []
    never = []
    for name in sorted(promised):
        if name in literals or name in seen:
            exact.append(name)
            continue
        scoped = [s for s in seen if s.endswith("_" + name)]
        static_scoped = [s for s in suffixes if s.endswith("_" + name)]
        if scoped or static_scoped:
            scoped_only.append((name, (scoped + static_scoped)[:3]))
        else:
            never.append(name)

    total = len(promised)
    print()
    print("[4] 实现晶格承诺(%d 个实现 / %d 个不重复的 provides 名)" %
          (sum(len(rt.implementations) for rt in RELATION_TYPES.values()), total))
    print()
    print("    (a) 真的产出了(全局名):%d 个" % len(exact))
    print("        ", ", ".join(exact))
    print()
    print("    (b) 只在'关系作用域'下产出(%s + 后缀),不是全局名:%d 个"
          % ("<rid>", len(scoped_only)))
    for n, ex in scoped_only:
        print("        %-18s 例:%s" % (n, ex))
    print()
    print("    (c) probes.py 里**根本没有**任何地方产出:%d 个" % len(never))
    for n in never:
        print("        %-18s 承诺方:%s" % (n, ", ".join(promised[n])))
    print()
    print("[5] 结论")
    print("    实现晶格承诺了 %d 个可观测量,其中 %d 个(%.0f%%)在探针层没有对应产出。"
          % (total, len(never) + len(scoped_only), 100.0 * (len(never) + len(scoped_only)) / total))
    print("    ⇒ 选档器用 provides 做'能不能产出'的判断,run 阶段却用 probes 的实际产出做判定;")
    print("      两者不一致时,plan 与 run 会给出互相矛盾的结论(见 C2_R8 / C2_R9)。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
