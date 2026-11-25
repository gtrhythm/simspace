#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cad_summary.py —— **CAD 产物的几何摘要投影**(ADR-0050 · CP-3 闭环的最后一环)

★ 解决什么:几何文件(DXF / STEP / STL)不是 JSON ⇒ 没法给它的每个数写 JSON Pointer
  ⇒ "投影落点"对几何文件无效 ⇒ **CAD 产物与中心之间缺一环**(几何正确性只能由
  app 侧自己的 dxf_check / CAD 四道闸守着,而它们比的是中间层 parts.json,不是中心)。

  本工具把每个 CAD 产物抽成一份**可核对的数值摘要**:
    每个量 = {值, 量纲, **几何落点**(回到产物里定位到那个数的位置)}
  于是 CAD 产物也能像 json/csv 一样成为**投影**:
    产物里的那个数 == 来源表登记值 == 中心派生量值   ⇒ 三方一致,CAD ↔ 中心闭环。

摘要格式 `simspace-cad-summary/1.0`:
```json
{"format":"simspace-cad-summary/1.0","app":"laptop-cooler",
 "artifacts":[
   {"id":"cad.B1-1","kind":"dxf","file":"../design/dxf/B1-1.dxf","hash":"sha256:...",
    "quantities":{
      "cad.B1-1.entity_count":{"value":74,"dim":null,
        "locator":{"type":"dxf_count","layer":"ALL"}},
      "cad.B1-1.cut_size_x_mm":{"value":690.9,"dim":"mm",
        "locator":{"type":"dxf_bbox","layer":"CUT","axis":"x"}}}}]}
```

用法:
    python3 tools/cad_summary.py --root <应用根> --out <摘要.json> <文件...>
    python3 tools/cad_summary.py --root <应用根> --out <摘要.json> --scan <目录后缀>
    python3 tools/cad_summary.py --self-test
退出码:0 正常 / 1 参数有问题 / 2 自测失败
"""
import argparse
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import cad_geom  # noqa: E402

FORMAT = "simspace-cad-summary/1.0"


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(65536), b""):
            h.update(c)
    return h.hexdigest()


def summarize_dxf(path):
    doc = cad_geom.read_dxf(path)
    ents = doc["entities"]
    q = {}
    q["entity_count"] = (cad_geom.dxf_count(ents, "ALL"), None,
                         {"type": "dxf_count", "layer": "ALL"})
    bb = cad_geom.dxf_bbox(ents, "CUT")
    if bb:
        for axis in ("x", "y", "min_x", "min_y", "max_x", "max_y"):
            q["cut_%s_mm" % axis] = (cad_geom._bbox_axis(bb, axis), "mm",
                                    {"type": "dxf_bbox", "layer": "CUT", "axis": axis})
    for layer in ("CUT", "HOLE", "BEND", "ENGRAVE"):
        n = cad_geom.dxf_count(ents, layer)
        if n:
            q["%s_count" % layer.lower()] = (n, None, {"type": "dxf_count", "layer": layer})
    q["text_count"] = (cad_geom.dxf_text_count(ents), None, {"type": "dxf_text_count"})
    # 面积类:轮廓 / 孔 / 净材料
    q["cut_area_mm2"] = (cad_geom.dxf_area(ents, "CUT"), "mm^2",
                         {"type": "dxf_area", "layer": "CUT"})
    q["hole_area_mm2"] = (cad_geom.dxf_hole_area(ents, "HOLE"), "mm^2",
                          {"type": "dxf_hole_area", "layer": "HOLE"})
    q["net_area_mm2"] = (cad_geom.dxf_net_area(ents, "CUT", "HOLE"), "mm^2",
                         {"type": "dxf_net_area", "cut_layer": "CUT", "hole_layer": "HOLE"})
    # 圆的直径:最小 = 冲孔、最大 = 立柱孔
    radii = cad_geom.dxf_circles(ents, "HOLE")
    if radii:
        q["hole_min_diameter_mm"] = (min(radii) * 2.0, "mm",
                                     {"type": "dxf_circle_min", "layer": "HOLE", "attr": "d"})
        q["hole_max_diameter_mm"] = (max(radii) * 2.0, "mm",
                                     {"type": "dxf_circle_max", "layer": "HOLE", "attr": "d"})
    return "dxf", q


def summarize_stl(path):
    doc = cad_geom.read_stl(path)
    q = {}
    q["triangles"] = (doc["triangles"], None, {"type": "stl_triangles"})
    q["volume_mm3"] = (doc["volume"], "mm^3", {"type": "stl_volume"})
    for axis in ("x", "y", "z", "min_x", "min_y", "min_z", "max_x", "max_y", "max_z"):
        q["bbox_%s_mm" % axis] = (cad_geom._bbox_axis(doc["bbox"], axis), "mm",
                                  {"type": "stl_bbox", "axis": axis})
    return "stl", q


def summarize_file(path, arc_rel, ident):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".dxf":
        kind, q = summarize_dxf(path)
    elif ext == ".stl":
        kind, q = summarize_stl(path)
    elif ext in (".step", ".stp"):
        # STEP 是**装配实体**:本层不解析它的几何 ⇒ 只登记"文件 + 哈希"(不编数)
        return {"id": ident, "kind": "step", "file": arc_rel,
                "hash": "sha256:" + sha256(path), "quantities": {}}
    else:
        return None
    quantities = {}
    for name, (val, dim, loc) in sorted(q.items()):
        if val is None:
            continue
        quantities["%s.%s" % (ident, name)] = {"value": val, "dim": dim, "locator": loc}
    return {"id": ident, "kind": kind, "file": arc_rel, "hash": "sha256:" + sha256(path),
            "quantities": quantities}


def build(root, out_path, files, app):
    root = os.path.abspath(root)
    artifacts = []
    for f in files:
        p = f if os.path.isabs(f) else os.path.join(root, f)
        if not os.path.isfile(p):
            print("⚠ 跳过(不存在):%s" % f, file=sys.stderr)
            continue
        base = os.path.splitext(os.path.basename(p))[0]
        ident = "cad.%s" % base
        art = summarize_file(p, os.path.relpath(p, root).replace(os.sep, "/"), ident)
        if art:
            artifacts.append(art)
    return {"format": FORMAT, "app": app, "artifacts": artifacts}


def verify(root, summary_path):
    """**摘要自校**:把摘要里每条量的几何落点**回到产物里重取一遍**,
    看还是不是那个值 ⇒ 摘要与产物不会各说各话。"""
    with io.open(summary_path, encoding="utf-8") as fh:
        doc = json.load(fh)
    root = os.path.abspath(root)
    problems = []
    total = 0
    for art in doc.get("artifacts", []):
        p = art.get("file")
        if not p:
            problems.append("%s:摘要条目缺 file" % art.get("id"))
            continue
        path = p if os.path.isabs(p) else os.path.join(root, p)
        if not os.path.isfile(path):
            problems.append("%s:产物不存在:%s" % (art.get("id"), path))
            continue
        h = "sha256:" + sha256(path)
        if art.get("hash") and art["hash"] != h:
            problems.append("%s:产物哈希变了(摘要记 %s,现 %s)" % (art.get("id"), art["hash"][:19], h[:19]))
        for name, q in (art.get("quantities") or {}).items():
            total += 1
            loc = q.get("locator")
            val, why = cad_geom.resolve(loc, path)
            if val is None:
                problems.append("%s:落点取不到值(%s)" % (name, why))
                continue
            if abs(float(val) - float(q.get("value"))) > 1e-6:
                problems.append("%s:落点取值 %r ≠ 摘要值 %r" % (name, val, q.get("value")))
    if problems:
        uniq = []
        for item in problems:
            if item not in uniq:
                uniq.append(item)
        print("✗ 摘要与产物不一致:%d 处" % len(uniq))
        for item in uniq[:20]:
            print("   - %s" % item)
        return 1
    print("✓ 摘要与产物一致:%d 个产物 / %d 个量,落点全部可回读" % (
        len(doc.get("artifacts", [])), total))
    return 0


def cmd_self_test():
    ok = True

    def t(name, cond, detail=""):
        nonlocal ok
        print("[%s] %s%s" % ("PASS" if cond else "FAIL", name, "" if cond else "  ← " + str(detail)))
        ok = ok and bool(cond)

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        dxf = os.path.join(tmp, "a.dxf")
        with io.open(dxf, "w", encoding="utf-8") as fh:
            fh.write("0\nSECTION\n2\nENTITIES\n"
                     "0\nLWPOLYLINE\n8\nCUT\n90\n4\n70\n1\n"
                     "10\n0\n20\n0\n10\n10\n20\n0\n10\n10\n20\n4\n10\n0\n20\n4\n"
                     "0\nCIRCLE\n8\nHOLE\n10\n5.0\n20\n2.0\n40\n1.5\n"
                     "0\nENDSEC\n0\nEOF\n")
        # 一个四面体(体积 = 10*10*10/6 ≈ 166.67,两个三角面)
        stl = os.path.join(tmp, "b.stl")
        with io.open(stl, "w", encoding="utf-8") as fh:
            fh.write("solid x\n"
                     "facet normal 0 0 -1\n  outer loop\n    vertex 0 0 0\n    vertex 10 0 0\n    vertex 0 10 0\n  endloop\nendfacet\n"
                     "facet normal 0 0 1\n  outer loop\n    vertex 0 0 10\n    vertex 0 10 0\n    vertex 10 0 0\n  endloop\nendfacet\n"
                     "endsolid x\n")
        out = build(tmp, None, ["a.dxf", "b.stl"], "demo")
        t("摘要格式正确", out["format"] == FORMAT)
        t("两个产物", len(out["artifacts"]) == 2, len(out["artifacts"]))
        a = out["artifacts"][0]
        t("DXF 摘要有实体数", a["quantities"]["cad.a.entity_count"]["value"] == 2,
          a["quantities"].get("cad.a.entity_count"))
        t("DXF 摘要有 CUT 尺寸", "cad.a.cut_x_mm" in a["quantities"], sorted(a["quantities"])[:6])
        t("DXF 摘要有净材料面积", abs(a["quantities"]["cad.a.net_area_mm2"]["value"]
                                      - (40.0 - 3.141592653589793 * 1.5 ** 2)) < 1e-6,
          a["quantities"].get("cad.a.net_area_mm2"))
        t("DXF 摘要最小孔径", abs(a["quantities"]["cad.a.hole_min_diameter_mm"]["value"] - 3.0) < 1e-9,
          a["quantities"].get("cad.a.hole_min_diameter_mm"))
        b = out["artifacts"][1]
        t("STL 摘要有三角面数", b["quantities"]["cad.b.triangles"]["value"] == 2,
          b["quantities"].get("cad.b.triangles"))
        t("STL 摘要有体积", abs(b["quantities"]["cad.b.volume_mm3"]["value"] - 1000.0 / 6.0) < 1e-6,
          b["quantities"].get("cad.b.volume_mm3"))
        # 落点可回读(这是闭环的关键)
        v, why = cad_geom.resolve(a["quantities"]["cad.a.cut_x_mm"]["locator"], dxf)
        t("落点可回读出同一个值", v == a["quantities"]["cad.a.cut_x_mm"]["value"], (v, why))
    print("\n自测%s" % ("全绿" if ok else "有失败"))
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="CAD 产物的几何摘要投影(ADR-0050)")
    ap.add_argument("--root", default=".", help="应用根(摘要里的路径相对它)")
    ap.add_argument("--out", help="摘要输出文件")
    ap.add_argument("--app", help="应用名")
    ap.add_argument("files", nargs="*", help="CAD 文件(dxf / stl)")
    ap.add_argument("--scan", help="扫描目录后缀(如 design/dxf)")
    ap.add_argument("--verify", help="校一份已生成的摘要(回到产物里重取每个落点)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return cmd_self_test()
    if args.verify:
        if not os.path.isfile(args.verify):
            print("✗ 摘要文件不存在:%s" % args.verify, file=sys.stderr)
            return 1
        return verify(args.root, args.verify)
    files = list(args.files)
    if args.scan:
        base = args.root if os.path.isabs(args.root) else os.path.join(args.root, args.scan)
        if not os.path.isdir(base):
            print("✗ 扫描目录不存在:%s" % base, file=sys.stderr)
            return 1
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for f in sorted(fn):
                if f.lower().endswith((".dxf", ".stl")):
                    files.append(os.path.relpath(os.path.join(dp, f), args.root))
    if not files:
        ap.print_help()
        return 1
    out = build(args.root, args.out, files, args.app or "app")
    if args.out:
        with io.open(args.out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print("✓ 几何摘要已写:%s(产物 %d 个,量 %d 条)"
              % (args.out, len(out["artifacts"]), sum(len(a["quantities"]) for a in out["artifacts"])))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
