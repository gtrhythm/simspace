#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""STEP 跨进程稳定指纹（语义指纹）—— 诚实登记 STEP 字节级不可复现的替代口径。

**为什么有这个东西(定性结论,实测)**
  OCC 的 STEP 写出器(STEPCAFControl_Writer / STEPControl_Writer)在**不同进程**里
  写同一个模型, 实体 **id 的分配** 会变(OCC 内部对形状/样式用基于指针的哈希表,
  顺序随进程内存布局变化)⇒ **同一模型两次跑批, 文件字节不同, 但文件长度相同**。
  另有一处必然差异: 头部 ``FILE_NAME(...,'<生成时间戳>',...)``。

  实测(telehand · tools/validate/step_exact.py 连跑两次):
    · 文件大小完全相同(3 454 321 B)
    · 字节差异 37 233 处
    · 差异集中在: ① 头部时间戳(6 B) ② 末尾约 42 KB 的「颜色/装配呈现子图」
      (MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION / STYLED_ITEM /
       PRESENTATION_STYLE_* / COLOUR_RGB …—— 实体 id 与 id 的指向变了)
    · **几何本体(CARTESIAN_POINT / ADVANCED_FACE / MANIFOLD_SOLID_BREP …)完全一致**

  ⇒ 因此「下单包跨跑批逐字节一致」这个承诺 **在 STEP 档上不成立**;
    但「几何内容一致」成立 ⇒ 用**语义指纹**作为可比口径。

**指纹怎么算(保证: 同构 ⇒ 同指纹)**
  把 STEP 的 DATA 段解析成实体有向图(节点=实体, 边=``#id`` 引用), 然后做
  **Weisfeiler-Leman 迭代标注**(WL 标注在同构图上必然相同 ⇒ 指纹同构不变):
    · 第 0 轮标注 = sha256(类型名 + 本体里所有非引用记号(数字/字符串/枚举))
      ⇒ 坐标值、颜色值直接进标注(几何变了标注就变)
    · 第 k 轮标注 = sha256(上轮标注 + 上轮所有引用邻居标注的**排序**列表)
  跑 4 轮后, 文件指纹 = sha256(全部实体最终标注的**排序**列表 + 实体数)。
  ⇒ 实体 id 怎么重排都不影响; 几何/装配结构/颜色变了就变。

用法:
  python3 tools/validate/step_fingerprint.py <file.step> [more.step ...]
  python3 tools/validate/step_fingerprint.py --json <file.step> [more.step ...]
  python3 tools/validate/step_fingerprint.py --compare a.step b.step   # 只比几何本体
退出码: 0 = 全部算出; 1 = 有解析错误。
"""
import argparse
import hashlib
import json
import os
import re
import sys

# 与「几何本体」分开统计的子图: 颜色/样式/装配呈现(它们的 id 分配随进程变化)
STYLE_TYPES = {
    "STYLED_ITEM", "OVER_RIDING_STYLED_ITEM", "PRESENTATION_STYLE_ASSIGNMENT",
    "PRESENTATION_STYLE_BY_CONTEXT", "SURFACE_STYLE_USAGE", "SURFACE_SIDE_STYLE",
    "SURFACE_STYLE_FILL_AREA", "FILL_AREA_STYLE", "FILL_AREA_STYLE_COLOUR",
    "COLOUR_RGB", "COLOUR_INDEX", "PRESENTATION_STYLE_ASSIGNMENT",
}
# 装配呈现(形状→实例的挂接): 也随 id 分配变化, 但**结构**稳定
PRESENTATION_TYPES = {
    "MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION",
    "SHAPE_REPRESENTATION", "SHAPE_REPRESENTATION_RELATIONSHIP",
}

ENT_RE = re.compile(r"^#(\d+)\s*=\s*(.*)$")
ENT_T_RE = re.compile(r"^#(\d+)\s*=\s*([A-Z_0-9]+)\s*\(", re.M)
ENT_T_B_RE = re.compile(rb"^#(\d+)\s*=\s*([A-Z_0-9]+)\s*\(", re.M)
REF_RE = re.compile(r"#(\d+)")
TYPE_RE = re.compile(r"^([A-Z_0-9]+)\s*\(")
TS_RE = re.compile(r"FILE_NAME\('[^']*','([^']*)'")

# 「颜色/样式/装配呈现」子图: OCC 把它们写在**文件末尾**, 且其中的 id 指向随进程变化
TAIL_TYPES = STYLE_TYPES | PRESENTATION_TYPES
TAIL_CUT_TYPES = ("MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION",
                  "STYLED_ITEM", "OVER_RIDING_STYLED_ITEM")


def parse_step(path):
    """返回 (entities, header_ts)：entities = [(id, type, body, refs)]"""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    m = TS_RE.search(txt)
    ts = m.group(1) if m else None
    i = txt.find("DATA;")
    if i < 0:
        raise ValueError("no DATA section: %s" % path)
    j = txt.rfind("ENDSEC;")
    body = txt[i + 5: j if j > 0 else len(txt)]
    ents = []
    cur_id = None
    cur_body = None
    for raw in body.splitlines():
        s = raw.strip()
        if not s:
            continue
        if cur_id is None:
            m2 = ENT_RE.match(s)
            if not m2:
                continue
            cur_id = m2.group(1)
            cur_body = m2.group(2)
        else:
            cur_body += " " + s
        if cur_body.rstrip().endswith(";"):
            b = cur_body.rstrip()[:-1]
            tm = TYPE_RE.match(b.strip())
            etype = tm.group(1) if tm else "UNKNOWN"
            refs = REF_RE.findall(b)
            ents.append((cur_id, etype, b, refs))
            cur_id = None
            cur_body = None
    if cur_id is not None:                     # 收尾(缺分号)
        b = cur_body.rstrip().rstrip(";")
        tm = TYPE_RE.match(b.strip())
        ents.append((cur_id, tm.group(1) if tm else "UNKNOWN", b, REF_RE.findall(b)))
    return ents, ts


def _local_label(etype, body):
    """第 0 轮标注: 类型 + 本体里所有非引用记号(坐标/颜色/枚举/字符串)"""
    stripped = REF_RE.sub(" ", body)
    toks = re.findall(r"[-+0-9.eE]+|'[^']*'|\.[A-Z_]+\.|[A-Z_0-9]+", stripped)
    # 去掉结构性噪声: 实体类型名本身已单独计入
    h = hashlib.sha256()
    h.update(etype.encode("utf-8"))
    h.update(b"|")
    h.update(" ".join(toks).encode("utf-8"))
    return h.hexdigest()


def wl_fingerprint(ents, rounds=4, subset=None):
    """Weisfeiler-Leman 迭代标注 → 同构不变指纹。

    subset: 可选的实体 id 集合(只对子集算指纹, 引用仍可指向子集外 ⇒ 邻居标注置空)
    """
    ids = [e[0] for e in ents]
    lab = {}
    nbr = {}
    for eid, etype, body, refs in ents:
        lab[eid] = _local_label(etype, body)
        seen = []
        for r in refs:
            if r not in seen:
                seen.append(r)
        nbr[eid] = seen
    for _ in range(rounds):
        newlab = {}
        for eid in ids:
            if subset is not None and eid not in subset:
                newlab[eid] = lab[eid]
                continue
            nbs = sorted(lab[r] for r in nbr[eid] if r in lab)
            h = hashlib.sha256()
            h.update(lab[eid].encode("utf-8"))
            for nb in nbs:
                h.update(b"|")
                h.update(nb.encode("utf-8"))
            newlab[eid] = h.hexdigest()
        lab = newlab
    if subset is not None:
        keys = sorted(lab[eid] for eid in ids if eid in subset)
    else:
        keys = sorted(lab[eid] for eid in ids)
    h = hashlib.sha256()
    h.update(("n=%d;" % len(keys)).encode("utf-8"))
    for k in keys:
        h.update(k.encode("utf-8"))
    return h.hexdigest()


def fast_geometry_digest(path):
    """快口径几何摘要(纯字节扫描 ⇒ 119 MB 文件 <1 s)。

    依据(见文件头的实测结论): OCC 把「颜色/样式/装配呈现」子图写在**文件末尾**,
    而其余部分(几何本体 + 产品/装配结构)在**跨进程跑批中逐字节一致**
    ⇒ 「切点之前的字节摘要」= 跨跑批稳定的「几何 + 装配结构」身份。
    自检: 切点之后的实体类型必须**全部**属于颜色/样式/呈现类,
          否则本口径失效(valid=False)⇒ 调用方必须退回 WL 语义指纹。
    """
    with open(path, "rb") as f:
        data = f.read()
    i = data.find(b"DATA;")
    if i < 0:
        raise ValueError("no DATA section: %s" % path)
    j = data.rfind(b"ENDSEC;")
    body = data[i + 5: j if j > 0 else len(data)]
    cut = None
    tail_types = {}
    for m in ENT_T_B_RE.finditer(body):
        t = m.group(2).decode("ascii")
        if cut is None:
            if t in TAIL_CUT_TYPES:
                cut = m.start()
                tail_types[t] = tail_types.get(t, 0) + 1
        else:
            tail_types[t] = tail_types.get(t, 0) + 1
    if cut is None:
        return {"valid": False, "reason": "未找到颜色/样式子图切点",
                "bytes": len(data), "entity_types": tail_types}
    head = body[:cut]
    tail = body[cut:]
    bad = sorted(t for t in tail_types if t not in TAIL_TYPES)
    colours = sorted(re.findall(rb"COLOUR_RGB\('[^']*',([-0-9.,eE]+)\)", tail))
    return {
        "valid": (not bad),
        "reason": ("" if not bad else "切点后出现非颜色/样式类实体: %s" % ",".join(bad)),
        "bytes": len(data),
        "cut_offset": cut,
        "geometry_prefix_sha256": hashlib.sha256(head).hexdigest(),
        "colour_multiset_sha256": hashlib.sha256(b"\n".join(colours)).hexdigest(),
        "n_colours": len(colours),
        "tail_entity_types": tail_types,
    }


def fingerprint(path, fast=False):
    if fast:
        r = fast_geometry_digest(path)
        with open(path, "rb") as f:
            byte_sha = hashlib.sha256(f.read()).hexdigest()
        r["path"] = path
        r["byte_sha256"] = byte_sha
        return r
    ents, ts = parse_step(path)
    style_ids = set(e[0] for e in ents if e[1] in STYLE_TYPES)
    pres_ids = set(e[0] for e in ents if e[1] in PRESENTATION_TYPES)
    geo_ids = set(e[0] for e in ents) - style_ids - pres_ids
    types = {}
    for eid, etype, body, refs in ents:
        types[etype] = types.get(etype, 0) + 1
    with open(path, "rb") as f:
        byte_sha = hashlib.sha256(f.read()).hexdigest()
    return {
        "path": path,
        "bytes": os.path.getsize(path),
        "byte_sha256": byte_sha,
        "header_timestamp": ts,
        "n_entities": len(ents),
        "n_geometry": len(geo_ids),
        "n_style": len(style_ids),
        "n_presentation": len(pres_ids),
        "fingerprint_all": wl_fingerprint(ents),
        "fingerprint_geometry": wl_fingerprint(ents, subset=geo_ids),
        "entity_types": types,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fast", action="store_true",
                    help="快口径: 只算几何前缀摘要(纯字节扫描); 语义指纹不跑")
    ap.add_argument("--compare", action="store_true",
                    help="只比几何本体指纹 + 实体数")
    a = ap.parse_args()
    out = []
    for p in a.files:
        try:
            out.append(fingerprint(p, fast=a.fast))
        except Exception as e:                       # noqa: BLE001
            print("[FAIL] %s: %s" % (p, e), file=sys.stderr)
            return 1
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
        return 0
    if a.compare:
        b = out[0]
        key = "geometry_prefix_sha256" if a.fast else "fingerprint_geometry"
        for o in out[1:]:
            same_geo = (o.get(key) == b.get(key))
            same_all = (o.get("fingerprint_all") == b.get("fingerprint_all"))
            same_bytes = (o["byte_sha256"] == b["byte_sha256"])
            print("%s\n  vs %s" % (b["path"], o["path"]))
            print("  字节一致      : %s" % ("是" if same_bytes else "否"))
            print("  几何本体一致  : %s" % ("是" if same_geo else "否"))
            if not a.fast:
                print("  全图(含呈现)一致: %s" % ("是" if same_all else "否"))
                print("  实体数        : %d vs %d" % (b["n_entities"], o["n_entities"]))
            else:
                print("  颜色集一致    : %s"
                      % ("是" if o.get("colour_multiset_sha256")
                         == b.get("colour_multiset_sha256") else "否"))
        return 0
    for o in out:
        print("%s" % o["path"])
        if a.fast:
            print("  valid         : %s %s" % (o["valid"], o["reason"]))
            print("  geo_prefix_sha= %s" % o.get("geometry_prefix_sha256"))
            print("  colour_set_sha= %s (n=%s)" % (o.get("colour_multiset_sha256"),
                                                   o.get("n_colours")))
            continue
        print("  bytes=%d  entities=%d (几何 %d / 样式 %d / 呈现 %d)"
              % (o["bytes"], o["n_entities"], o["n_geometry"],
                 o["n_style"], o["n_presentation"]))
        print("  byte_sha256  = %s" % o["byte_sha256"])
        print("  header_ts    = %s" % o["header_timestamp"])
        print("  fp_all       = %s" % o["fingerprint_all"])
        print("  fp_geometry  = %s" % o["fingerprint_geometry"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
