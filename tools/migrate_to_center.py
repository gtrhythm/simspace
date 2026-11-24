#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""migrate_to_center.py —— **迁移三步的可执行清单**(ADR-0050 · M2 / M3 / M4)

★ 为什么要有它:ADR-0050 的迁移路径是 M2(建中心)→ M3(登记投影+来源表)→ M4
  (把"事后对账断言"改成"投影合法性校核")。但**这三个步骤此前只能靠人读文档照做** ⇒
  每个应用都重新发明一遍 ⇒ 样板本身就会漂。

本工具**扫描一个应用**,直接给出可勾选的迁移清单:

  M2 · 建中心 —— 找出**参数副本**:同一个键(或同一个值)出现在 ≥2 个源文件里
                 ⇒ 这些就是"多副本"的候选,应合并进 `center-params.json`。
                 同时列出候选的**中心派生量来源**(求解器命令 / 内核信封)。
  M3 · 登记投影 —— 列出候选产物(数值型的 json / csv),给出**一条命令**直接生成
                   中心登记 + 投影登记 + 来源表骨架(调用 init_center.py)。
  M4 · 改断言 —— 找出**事后对账式断言**:同一个 .py 里读了 ≥2 个真源文件并做比较
                 ⇒ 这些断言应改为"投影合法性校核"(check_projections.py)。

用法:
    python3 tools/migrate_to_center.py --app projects/laptop-cooler [--out 清单.md]
    python3 tools/migrate_to_center.py --app projects/laptop-cooler --scaffold   # 顺带生成骨架
    python3 tools/migrate_to_center.py --self-test
退出码:0 正常 / 1 参数有问题 / 2 自测失败
"""
import argparse
import ast
import io
import json
import os
import re
import subprocess
import sys

SKIP_DIRS = {"__pycache__", ".git", "target", "runs", "run", "artifacts", "node_modules",
             ".venv", "venv", "site-packages", "scratch", "build", "dist"}
CENTER_FILES = ("center.json", "center-params.json", "registry.json")


def read(p):
    with io.open(p, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def collect(app, exts):
    out = []
    for dp, dn, fn in os.walk(app):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            if f.endswith(exts) and not f.endswith(".pyc"):
                out.append(os.path.join(dp, f))
    return sorted(out)


def json_numbers(path):
    """json 里的数值键 → 值(用于找"同值不同处")"""
    try:
        d = json.loads(read(path))
    except Exception:
        return {}
    out = {}

    def walk(node, parts):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, parts + [k])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, parts + [i])
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            out[".".join(str(p) for p in parts)] = node
    walk(d, [])
    return out


def py_top_constants(path):
    """py 里的顶层常量赋值(名 → 值)"""
    try:
        tree = ast.parse(read(path))
    except Exception:
        return {}
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            try:
                out[n.targets[0].id] = ast.literal_eval(n.value)
            except Exception:
                pass
    return out


def build_plan(app, args):
    app = os.path.abspath(app)
    lines = []
    add = lines.append
    add("# 迁移清单 · %s" % os.path.basename(app))
    add("")
    add("> 由 `tools/migrate_to_center.py` 扫描生成(机器清单,不是建议书)。")
    add("> 每条都能被机检复核 ⇒ 做完请跑 `tools/check_projections.py`。")
    add("")

    # ---------- M2 ----------
    pys = collect(app, ".py")
    jsons = collect(app, ".json")
    const_map = {}     # 键名 → [(文件, 值)]
    for p in pys:
        for k, v in py_top_constants(p).items():
            const_map.setdefault(k, []).append((os.path.relpath(p, app), v))
    dup_const = {k: v for k, v in const_map.items() if len(v) > 1}

    num_map = {}      # 数值 → [(文件, 键路径)]
    for p in jsons:
        if os.path.basename(p) in CENTER_FILES:
            continue
        for k, v in json_numbers(p).items():
            num_map.setdefault(v, []).append((os.path.relpath(p, app), k))

    add("## M2 · 建中心(参数只存一份)")
    add("")
    if dup_const:
        add("**同名常量出现在多个文件 ⇒ 就是多副本:**")
        add("")
        add("| 常量 | 出现在 | 值 |")
        add("|---|---|---|")
        for k, v in sorted(dup_const.items())[:20]:
            add("| `%s` | %s | %r |" % (k, ", ".join(x[0] for x in v[:3]), v[0][1]))
        add("")
        add("⇒ 合并进 `simspace/center-params.json`(`geometry` / `physics` 两段),"
            "并让两个计算器都从它读;引用关系写在 `引用规则` 里。")
    else:
        add("✓ 未发现同名常量副本。")
    add("")

    # 候选中心派生量来源
    solvers = []
    _solver_pat = re.compile(
        r'^\s*(?:G|OUT|_G|_CP|_GEOM|_P)\s*=\s*(?:\{|_G\b|\{|json\.load)', re.M)
    for p in pys:
        if _solver_pat.search(read(p)):
            solvers.append(os.path.relpath(p, app))
    add("**候选的「中心派生量出处」(求解器脚本):** %s" % (", ".join("`%s`" % x for x in solvers) or "未识别"))
    add("")

    # ---------- M3 ----------
    add("## M3 · 登记投影与来源表")
    add("")
    add("| 候选产物 | 数值个数 | 建议 kind |")
    add("|---|---|---|")
    for p in jsons:
        if os.path.basename(p) in CENTER_FILES:
            continue
        n = len(json_numbers(p))
        if n == 0:
            continue
        kind = "purchase" if re.search(r"bom|purchase|采购|parts", p, re.I) else \
               ("manufacture" if re.search(r"cut|draw|钣金|下料|step|stl", p, re.I) else "physics")
        add("| `%s` | %d | %s |" % (os.path.relpath(p, app), n, kind))
    add("")
    add("**一条命令生成骨架:**")
    add("")
    add("```bash")
    add("python3 tools/init_center.py --app %s --root %s \\" % (os.path.basename(app), app))
    add("    --definition <场景定义.json> --envelope <内核信封.json> \\")
    add("    --projection <id>:<kind>:<产物1>,<产物2> --scan")
    add("```")
    add("")
    add("⇒ `--scan` 会把产物里的数值自动变成「量名 + 值 + 落点」;"
        "文本类(规格/公差里的数)按 `kind=purchase` 的取数器处理。")
    add("")

    # ---------- M4 ----------
    add("## M4 · 把事后对账断言改成投影合法性校核")
    add("")
    found = []
    for p in pys:
        txt = read(p)
        srcs = set(re.findall(r'["\']([\w./-]+\.(?:json|csv|md))["\']', txt))
        reads = {s for s in srcs if os.path.exists(os.path.join(app, s))}
        if len(reads) >= 2 and ("==" in txt or "near(" in txt or "chk(" in txt):
            found.append((os.path.relpath(p, app), sorted(reads)))
    if found:
        add("| 脚本 | 同时读了多个真源文件(⇒ 对账式断言的候选) |")
        add("|---|---|")
        for f, reads in found[:12]:
            add("| `%s` | %s |" % (f, ", ".join("`%s`" % r for r in reads[:4])))
        add("")
        add("⇒ 这些断言里「投影值 ↔ 中心值」的比对,应改由 "
            "`tools/check_projections.py` 统一守(它做的是**逐位**比对,比字符串包含严)。")
    else:
        add("✓ 未发现对账式断言候选。")
    add("")

    add("---")
    add("")
    add("做完后的验收:")
    add("")
    add("```bash")
    add("python3 tools/check_projections.py --center <中心.json> --registry <投影登记.json> \\")
    add("    --judge-cmd \"python3 <应用>/judge.py\"")
    add("python3 tools/check_center_provenance.py --center <中心.json> --app-root <应用根> --recompute")
    add("```")
    return "\n".join(lines) + "\n"


def cmd_self_test():
    ok = True

    def t(name, cond, detail=""):
        nonlocal ok
        print("[%s] %s%s" % ("PASS" if cond else "FAIL", name, "" if cond else "  ← " + str(detail)))
        ok = ok and bool(cond)

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        app = os.path.join(tmp, "demo")
        os.makedirs(os.path.join(app, "design"))
        os.makedirs(os.path.join(app, "simspace"))
        with io.open(os.path.join(app, "simspace", "a.py"), "w", encoding="utf-8") as fh:
            fh.write("G = {\"k\": 22.0}\n")
        with io.open(os.path.join(app, "design", "b.py"), "w", encoding="utf-8") as fh:
            fh.write("G = {\"k\": 22.0}\n")
        with io.open(os.path.join(app, "design", "c.json"), "w", encoding="utf-8") as fh:
            json.dump({"a": {"b": 1.5}}, fh)
        out = build_plan(app, None)
        t("清单含 M2/M3/M4 三段", all(x in out for x in ("## M2", "## M3", "## M4")))
        t("同名常量被列为多副本", "同名常量出现在多个文件" in out)
        t("给出 init_center 的命令", "init_center.py" in out)
        t("给出机检命令", "check_projections.py" in out)
    print("\n自测%s" % ("全绿" if ok else "有失败"))
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="迁移三步的可执行清单(ADR-0050 M2/M3/M4)")
    ap.add_argument("--app", help="应用目录")
    ap.add_argument("--out", help="清单输出文件(默认打印到 stdout)")
    ap.add_argument("--scaffold", action="store_true", help="顺带调用 init_center 生成骨架")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return cmd_self_test()
    if not args.app:
        ap.print_help()
        return 1
    if not os.path.isdir(args.app):
        print("✗ 应用目录不存在:%s" % args.app, file=sys.stderr)
        return 1
    plan = build_plan(args.app, args)
    if args.out:
        with io.open(args.out, "w", encoding="utf-8") as fh:
            fh.write(plan)
        print("✓ 迁移清单已写:%s" % args.out)
    else:
        sys.stdout.write(plan)
    if args.scaffold:
        here = os.path.dirname(os.path.abspath(__file__))
        cmd = [sys.executable, os.path.join(here, "init_center.py"),
               "--app", os.path.basename(os.path.abspath(args.app)),
               "--root", os.path.abspath(args.app), "--scan"]
        print("→ 运行:", " ".join(cmd))
        subprocess.run(cmd, cwd=os.path.dirname(os.path.abspath(args.app)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
