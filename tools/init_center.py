#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""init_center.py —— **中心—投影模式的接入口子**(ADR-0050)

一条命令给一个应用生成/更新三份登记的骨架:

  ① 中心登记   `simspace/center.json`      (simspace-center/1.0)
  ② 投影登记   `projections/registry.json` (simspace-projection/1.0)
  ③ 来源表     `projections/<kind>.sources.json` (simspace-projection-sources/1.0)

★ 为什么要有它:原先每个应用都要**手写**这三份样板(字段名、层级、落点写法各不相同)
  ⇒ 样板本身就会漂。脚手架把"样板"变成**工具产物**,应用只填语义。

★ `--scan` 是最有用的一步:扫投影产物里的**所有数值**,自动生成
  "量名 + 值 + 落点(target)" 的登记骨架:
    · JSON 产物 ⇒ 落点 = JSON Pointer( RFC 6901 )
    · CSV  产物 ⇒ 落点 = {row(1-based,含表头), column(表头原文)}
  ⇒ 应用不必手写落点;来源表从"手抄"变成"扫出来的"。

★ 幂等:重跑**不覆盖**已有的条目(只补新出现的),已存在的条目保持原样
  ⇒ 可以放心在迭代中反复跑。

用法:
    python3 tools/init_center.py --app myapp --root path/to/app \\
        --definition simspace/model.json --envelope artifacts/run.envelope.json \\
        --projection physics.summary:physics:simspace/results.json \\
        --projection purchase.bom:purchase:design/bom.json --scan

    python3 tools/init_center.py --self-test        # 内置样例自测(不写仓库)

退出码:0 正常 / 1 参数或输入有问题 / 2 自测失败
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile

CENTER_FORMAT = "simspace-center/1.0"
REGISTRY_FORMAT = "simspace-projection/1.0"
SOURCES_FORMAT = "simspace-projection-sources/1.0"
KINDS = ("physics", "manufacture", "purchase", "document", "visual", "verification")


# ----------------------------------------------------------------- 工具
def load_json(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(p, obj):
    d = os.path.dirname(os.path.abspath(p))
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with io.open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def json_pointer(path_parts):
    out = ""
    for part in path_parts:
        s = str(part).replace("~", "~0").replace("/", "~1")
        out += "/" + s
    return out


def name_from_pointer(pointer):
    """`/areas_m2/gap` ⇒ `areas_m2.gap`;`/x/0/y` ⇒ `x.0.y`"""
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer.split("/")[1:]]
    return ".".join(parts)


def scan_json_numbers(path):
    """扫 JSON 里的所有数值 ⇒ [(量名, 值, JSON Pointer)]"""
    out = []

    def walk(node, parts):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, parts + [k])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, parts + [i])
        elif is_number(node):
            out.append((name_from_pointer(json_pointer(parts)), node, json_pointer(parts)))

    with io.open(path, encoding="utf-8") as fh:
        walk(json.load(fh), [])
    return out


def scan_csv_numbers(path):
    """扫 CSV 里的所有数值 ⇒ [(量名, 值, {row, column})]"""
    out = []
    with io.open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return out
    header = rows[0]
    stem = os.path.splitext(os.path.basename(path))[0]
    for r_i, row in enumerate(rows[1:], start=2):     # 1-based, 含表头
        for c_i, cell in enumerate(row):
            if c_i >= len(header):
                continue
            text = (cell or "").strip()
            if not text:
                continue
            try:
                val = float(text)
            except ValueError:
                continue
            col = header[c_i]
            # ★ 带行号 ⇒ 同名列也不会撞名(CSV 里"数量"这类列常常重复)
            name = "%s.r%d.%s" % (stem, r_i, re.sub(r"[^\w.]+", "_", col))
            out.append((name, val, {"row": r_i, "column": col}))
    return out


def scan_file(path):
    if path.lower().endswith(".csv"):
        return scan_csv_numbers(path)
    if path.lower().endswith(".json"):
        return scan_json_numbers(path)
    return []


# ----------------------------------------------------------------- 骨架
def center_skeleton(app, definition, envelope, ledger, center_path):
    rel = lambda p: os.path.relpath(p, os.path.dirname(os.path.abspath(center_path))).replace(os.sep, "/")
    c = {"format": CENTER_FORMAT, "app": app}
    if definition:
        c["definition"] = rel(definition)
    if envelope:
        c["envelope"] = rel(envelope)
    if ledger:
        c["ledger"] = rel(ledger)
    c["derived"] = {}
    c["contracts"] = {}
    return c


def merge_center(existing, skeleton):
    """幂等:保留已有的 derived/contracts,只补缺失的顶层字段"""
    out = dict(skeleton)
    for key in ("derived", "contracts"):
        if key in existing:
            out[key] = existing[key]
    for key, val in existing.items():
        if key not in out and key not in ("derived", "contracts"):
            out[key] = val
    return out


def sources_skeleton(projection_id):
    return {"format": SOURCES_FORMAT, "projection": projection_id, "quantities": {}}


# ----------------------------------------------------------------- 主流程
def cmd_init(args):
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("✗ 应用根不存在:%s" % root, file=sys.stderr)
        return 1
    center_path = os.path.join(root, args.out_center) if args.out_center else os.path.join(root, "simspace", "center.json")
    reg_path = os.path.join(root, args.out_registry) if args.out_registry else os.path.join(root, "projections", "registry.json")

    def abspath(p):
        return p if os.path.isabs(p) else os.path.join(root, p)

    # ---- ① 中心登记 ----
    center = center_skeleton(args.app,
                             abspath(args.definition) if args.definition else None,
                             abspath(args.envelope) if args.envelope else None,
                             abspath(args.ledger) if args.ledger else None,
                             center_path)
    if os.path.isfile(center_path):
        center = merge_center(load_json(center_path), center)
    if args.dry_run:
        print("[dry-run] 中心登记 ⇒ %s" % center_path)
    else:
        dump_json(center_path, center)
        print("✓ 中心登记:%s" % center_path)

    # ---- ② 投影登记 ----
    registry = {"format": REGISTRY_FORMAT, "app": args.app,
                "center": os.path.relpath(center_path, os.path.dirname(os.path.abspath(reg_path))).replace(os.sep, "/"),
                "projections": []}
    if os.path.isfile(reg_path):
        registry = load_json(reg_path)
        registry.setdefault("format", REGISTRY_FORMAT)
        registry.setdefault("app", args.app)
        registry.setdefault("projections", [])

    proj_dir = os.path.dirname(os.path.abspath(reg_path))
    known = {p.get("id") for p in registry["projections"]}
    for spec in args.projection or []:
        parts = spec.split(":", 2)
        if len(parts) < 3:
            print("✗ --projection 格式应为 id:kind:file[,file...](收到 %r)" % spec, file=sys.stderr)
            return 1
        pid, kind, files = parts[0], parts[1], [f for f in parts[2].split(",") if f]
        if kind not in KINDS:
            print("✗ kind 必须是 %s 之一(收到 %r)" % ("/".join(KINDS), kind), file=sys.stderr)
            return 1
        entry = None
        for p in registry["projections"]:
            if p.get("id") == pid:
                entry = p
                break
        if entry is None:
            entry = {"id": pid, "kind": kind, "files": [], "sources": "%s.sources.json" % pid}
            registry["projections"].append(entry)
        entry["kind"] = kind
        for f in files:
            rel = os.path.relpath(abspath(f), proj_dir).replace(os.sep, "/")
            if rel not in entry["files"]:
                entry["files"].append(rel)
        print("✓ 投影登记:%-24s kind=%-11s files=%d" % (pid, kind, len(entry["files"])))

        # ---- ③ 来源表(骨架 + --scan 自动落点)----
        spath = os.path.join(proj_dir, entry["sources"])
        sources = sources_skeleton(pid)
        if os.path.isfile(spath):
            sources = load_json(spath)
            sources.setdefault("quantities", {})
        if args.scan:
            added = 0
            for f in files:
                ap = abspath(f)
                if not os.path.isfile(ap):
                    print("  ⚠ 产物不存在,跳过扫描:%s" % f)
                    continue
                for name, val, target in scan_file(ap):
                    if name in sources["quantities"]:
                        continue                       # 幂等:不覆盖已有
                    tgt = {"file": os.path.relpath(ap, proj_dir).replace(os.sep, "/")}
                    if isinstance(target, str):        # JSON ⇒ JSON Pointer
                        tgt["pointer"] = target
                    else:                              # CSV ⇒ {row, column}
                        tgt.update(target)
                    sources["quantities"][name] = {
                        "value": val, "dim": None,
                        "center_quantity": name,       # 默认同名;应用可改名指向中心量
                        "target": tgt,
                    }
                    added += 1
            print("  · --scan 新登记 %d 个量(已有 %d 个不动)" % (added, len(sources["quantities"])))
        if args.dry_run:
            print("[dry-run] 来源表 ⇒ %s" % spath)
        else:
            dump_json(spath, sources)

    if args.dry_run:
        print("[dry-run] 投影登记 ⇒ %s" % reg_path)
    else:
        dump_json(reg_path, registry)
        print("✓ 投影登记:%s" % reg_path)

    print("\n下一步:① 跑中心(得到信封)② 给 derived/contracts 填语义 ③ 跑 tools/check_projections.py 看红绿")
    return 0


# ----------------------------------------------------------------- 自测
def cmd_self_test():
    ok = True

    def t(name, cond, detail=""):
        nonlocal ok
        print("[%s] %s%s" % ("PASS" if cond else "FAIL", name, "" if cond else "  ← " + str(detail)))
        ok = ok and bool(cond)

    with tempfile.TemporaryDirectory() as tmp:
        app = os.path.join(tmp, "demo")
        os.makedirs(os.path.join(app, "simspace"))
        os.makedirs(os.path.join(app, "design"))
        with io.open(os.path.join(app, "simspace", "model.json"), "w", encoding="utf-8") as fh:
            json.dump({"members": [{"id": "m0"}]}, fh)
        with io.open(os.path.join(app, "simspace", "results.json"), "w", encoding="utf-8") as fh:
            json.dump({"design": {"Q": 0.024, "T": 4.1459}, "segments": [{"dp": 1.84}, {"dp": 6.33}]}, fh)
        with io.open(os.path.join(app, "design", "bom.csv"), "w", encoding="utf-8") as fh:
            fh.write("件号,数量\nB1,1\nB2,4\n")
        args = argparse.Namespace(app="demo", root=app, definition="simspace/model.json",
                                  envelope=None, ledger=None,
                                  projection=["physics.summary:physics:simspace/results.json",
                                              "purchase.bom:purchase:design/bom.csv"],
                                  scan=True, dry_run=False, out_center=None, out_registry=None)
        rc = cmd_init(args)
        t("init 退出码 0", rc == 0, rc)
        center = load_json(os.path.join(app, "simspace", "center.json"))
        t("中心登记格式正确", center.get("format") == CENTER_FORMAT, center.get("format"))
        t("中心登记含 app/definition", center.get("app") == "demo" and bool(center.get("definition")))
        reg = load_json(os.path.join(app, "projections", "registry.json"))
        t("投影登记两条", len(reg.get("projections", [])) == 2, len(reg.get("projections", [])))
        t("投影登记指向同一个中心", reg.get("center", "").endswith("center.json"), reg.get("center"))
        src = load_json(os.path.join(app, "projections", "physics.summary.sources.json"))
        q = src.get("quantities", {})
        t("JSON 扫描出 4 个数值(design.Q/design.T/segments[0].dp/segments[1].dp)", len(q) == 4, sorted(q))
        t("落点用 JSON Pointer", q.get("design.Q", {}).get("target", {}).get("pointer") == "/design/Q",
          q.get("design.Q", {}).get("target"))
        csvq = load_json(os.path.join(app, "projections", "purchase.bom.sources.json")).get("quantities", {})
        t("CSV 扫描出 2 个数值", len(csvq) == 2, sorted(csvq))
        _k = sorted(csvq)[0]
        t("CSV 落点用 row+column",
          csvq[_k].get("target", {}).get("row") == 2 and
          csvq[_k].get("target", {}).get("column") == "数量",
          csvq[_k].get("target"))
        # 幂等:再跑一次,条目数不变
        before = len(load_json(os.path.join(app, "projections", "physics.summary.sources.json"))["quantities"])
        cmd_init(args)
        after = len(load_json(os.path.join(app, "projections", "physics.summary.sources.json"))["quantities"])
        t("幂等:重跑不新增也不覆盖", before == after, "%d → %d" % (before, after))
    print("\n自测%s" % ("全绿" if ok else "有失败"))
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="中心—投影模式的接入口子(ADR-0050)")
    ap.add_argument("--app", help="应用名")
    ap.add_argument("--root", help="应用根目录")
    ap.add_argument("--definition", help="场景定义 JSON(相对应用根)")
    ap.add_argument("--envelope", help="内核信封 JSON(相对应用根)")
    ap.add_argument("--ledger", help="判据台账 JSON(相对应用根)")
    ap.add_argument("--projection", action="append",
                    help="id:kind:file[,file...] · kind ∈ " + "/".join(KINDS))
    ap.add_argument("--scan", action="store_true", help="扫产物里的数值,自动生成落点")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-center", help="中心登记输出路径(默认 <root>/simspace/center.json)")
    ap.add_argument("--out-registry", help="投影登记输出路径(默认 <root>/projections/registry.json)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return cmd_self_test()
    if not args.app or not args.root:
        ap.print_help()
        return 1
    return cmd_init(args)


if __name__ == "__main__":
    sys.exit(main())
