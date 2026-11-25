#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cad_geom.py —— **CAD 产物的极简几何读取**(DXF / STL)

★ 为什么自己写:框架侧不能依赖第三方(ADR-0040 内核零第三方依赖;工具层也保持纯标准库),
  而"投影落点"必须能**回到产物里把那个数取出来**核对 ⇒ 必须能读 DXF 与 STL。
  · DXF:ASCII R12 够用(实体类型 + 图层 + 坐标 + 半径 + 文本)
  · STL:ASCII 与 binary 两种(自动判别;**流式**算 bbox/体积 ⇒ 大件也不爆内存)

提供:
  · read_dxf(path) → {"entities":[{"type","layer","points":[(x,y)…],"r","text"}…]}
  · dxf_bbox(entities, layer) → (min_x, min_y, max_x, max_y) 或 None
  · dxf_count(entities, layer) → int
  · read_stl(path) → {"triangles":n, "bbox":(…), "volume":float}
  · resolve(locator, path) → (值, 说明) —— **几何落点的统一解析**(框架机检与摘要生成共用)

几何落点(本层新增的第三类落点,前两类是 JSON Pointer / CSV 行列):
  {"type":"dxf_bbox","layer":"CUT","axis":"x"|"y"|"min_x"|"min_y"|"max_x"|"max_y"}
  {"type":"dxf_count","layer":"HOLE"|"CUT"|"BEND"|"ENGRAVE"|"ALL"}
  {"type":"dxf_text_count"}                       # ENGRAVE 层里的文本条数
  {"type":"stl_bbox","axis":...}                  # 与 dxf_bbox 同义
  {"type":"stl_triangles"}
  {"type":"stl_volume"}
"""
import math
import os
import struct

__all__ = ["read_dxf", "dxf_bbox", "dxf_count", "read_stl", "resolve", "GEOMETRIC_TYPES"]


# ----------------------------------------------------------------- DXF
def read_dxf(path):
    """极简 DXF 读取(ASCII):只取 ENTITIES 段里的实体。

    ★ 实体形状统一成 ``points``(多段线有多个顶点、直线有两个端点)——
      只读 10/20 会把折线的最后一个顶点当成全部 ⇒ bbox 会算错。
    """
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        raw = [x.strip() for x in fh.read().splitlines()]
    entities = []
    i = 0
    in_entities = False
    cur = None
    while i < len(raw) - 1:
        code = raw[i]
        val = raw[i + 1]
        i += 2
        if code == "0":
            if val == "SECTION":
                if i < len(raw) - 1 and raw[i] == "2":
                    in_entities = (raw[i + 1] == "ENTITIES")
                    i += 2
                continue
            if val == "ENDSEC":
                in_entities = False
                continue
            if val == "EOF":
                break
            if in_entities:
                if cur:
                    entities.append(cur)
                cur = {"type": val, "layer": None, "points": [], "r": None, "text": None}
                continue
            continue
        if not in_entities or cur is None:
            continue
        if code == "8":
            cur["layer"] = val
        elif code == "10":
            cur["points"].append([_f(val), None])
        elif code == "20":
            if cur["points"]:
                cur["points"][-1][1] = _f(val)
        elif code == "11":
            cur["points"].append([_f(val), None])
        elif code == "21":
            if cur["points"]:
                cur["points"][-1][1] = _f(val)
        elif code == "40":
            cur["r"] = _f(val)
        elif code == "1":
            cur["text"] = val
    if cur:
        entities.append(cur)
    return {"entities": entities}


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def entity_points(entity):
    """实体里所有有效坐标点(丢掉没配对的)。"""
    return [(p[0], p[1]) for p in entity.get("points", [])
            if p and p[0] is not None and p[1] is not None]


def dxf_bbox(entities, layer=None):
    xs, ys = [], []
    for e in entities:
        if layer is not None and e.get("layer") != layer:
            continue
        for (x, y) in entity_points(e):
            xs.append(x)
            ys.append(y)
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def dxf_count(entities, layer=None, r_min=None, r_max=None):
    """实体数。

    ★ ``r_min``/``r_max``:**只数圆**,并按半径过滤(``None`` 表示不限)。
      例:冲孔层的 φ3 冲孔与 φ5.5 立柱孔混在一起 ⇒ 要靠半径把它们分开。
    """
    if layer in (None, "ALL") and r_min is None and r_max is None:
        return len(entities)
    n = 0
    for e in entities:
        if layer is not None and layer != "ALL" and e.get("layer") != layer:
            continue
        if r_min is not None or r_max is not None:
            if e.get("type") != "CIRCLE" or e.get("r") is None:
                continue
            if r_min is not None and e["r"] < r_min:
                continue
            if r_max is not None and e["r"] > r_max:
                continue
        n += 1
    return n


def dxf_circles(entities, layer=None, r_min=None, r_max=None):
    """取某一层里的圆的半径(按半径过滤)⇒ [r, …]"""
    out = []
    for e in entities:
        if layer is not None and layer != "ALL" and e.get("layer") != layer:
            continue
        if e.get("type") != "CIRCLE" or e.get("r") is None:
            continue
        if r_min is not None and e["r"] < r_min:
            continue
        if r_max is not None and e["r"] > r_max:
            continue
        out.append(e["r"])
    return out


def dxf_point(entities, layer, index, axis):
    """第 ``index`` 个实体(按文件顺序)的第一个坐标点 ⇒ x 或 y。"""
    hits = [e for e in entities if e.get("layer") == layer]
    if index < 0 or index >= len(hits):
        return None
    pts = entity_points(hits[index])
    if not pts:
        return None
    return pts[0][0] if axis == "x" else pts[0][1]


def poly_area(points):
    """多边形面积(鞋带公式,取绝对值)。"""
    n = len(points)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def dxf_area(entities, layer=None):
    """某层里所有闭合多边形的面积之和(mm²)。"""
    total = 0.0
    for e in entities:
        if layer is not None and e.get("layer") != layer:
            continue
        if "POLYLINE" not in (e.get("type") or ""):
            continue
        total += poly_area(entity_points(e))
    return total


def dxf_hole_area(entities, layer="HOLE"):
    """孔的总面积:圆按 πr²,多边形按鞋带公式。"""
    total = 0.0
    for e in entities:
        if e.get("layer") != layer:
            continue
        if e.get("type") == "CIRCLE" and e.get("r") is not None:
            total += math.pi * e["r"] ** 2
        elif "POLYLINE" in (e.get("type") or ""):
            total += poly_area(entity_points(e))
    return total


def dxf_net_area(entities, cut_layer="CUT", hole_layer="HOLE"):
    """**净材料面积** = 轮廓面积 − 孔面积(mm²)。"""
    return dxf_area(entities, cut_layer) - dxf_hole_area(entities, hole_layer)


def dxf_text_count(entities, layer=None):
    return sum(1 for e in entities
               if e.get("text") and (layer is None or e.get("layer") == layer))


# ----------------------------------------------------------------- STL
def read_stl(path):
    """STL 读取:ascii / binary 自动判别。返回 {"triangles", "bbox", "volume"}。

    ★ **流式**:二进制 STL 按 50 字节/三角面边读边算 bbox 与体积
      ⇒ 60 MB 的件(百万级三角面)也不会把内存吃光。
    """
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(5)
        if head == b"solid":
            fh.seek(0)
            txt = fh.read().decode("utf-8", errors="replace")
            pts = []
            for line in txt.splitlines():
                p = line.split()
                if len(p) == 4 and p[0] == "vertex":
                    try:
                        pts.append((float(p[1]), float(p[2]), float(p[3])))
                    except ValueError:
                        pass
            tris = [pts[i:i + 3] for i in range(0, len(pts) - 2, 3)]
            bbox = _bbox_of([p for t in tris for p in t])
            vol = _volume_of(tris)
            return {"triangles": len(tris), "bbox": bbox, "volume": abs(vol)}
        # ---- binary ----
        fh.seek(80)
        raw = fh.read(4)
        if len(raw) < 4:
            return {"triangles": 0, "bbox": (0.0, 0.0, 0.0, 0.0, 0.0, 0.0), "volume": 0.0}
        (n,) = struct.unpack("<I", raw)
        xs = []
        ys = []
        zs = []
        vol = 0.0
        tri = 0
        chunk = 50 * 4096
        remain = n
        while remain > 0:
            buf = fh.read(min(chunk, remain * 50))
            if not buf:
                break
            for off in range(0, len(buf) - 47, 50):
                v = struct.unpack("<9f", buf[off + 12: off + 48])
                ax, ay, az = v[0], v[1], v[2]
                bx, by, bz = v[3], v[4], v[5]
                cx, cy, cz = v[6], v[7], v[8]
                xs.extend((ax, bx, cx))
                ys.extend((ay, by, cy))
                zs.extend((az, bz, cz))
                vol += (ax * (by * cz - bz * cy)
                        - ay * (bx * cz - bz * cx)
                        + az * (bx * cy - by * cx)) / 6.0
                tri += 1
            remain -= max(1, len(buf) // 50)
        bbox = (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)) if xs else \
            (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        return {"triangles": tri, "bbox": bbox, "volume": abs(vol)}


def _bbox_of(pts):
    if not pts:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    zs = [p[2] for p in pts]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def _volume_of(tris):
    vol = 0.0
    for t in tris:
        if len(t) == 3:
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t
            vol += (ax * (by * cz - bz * cy)
                    - ay * (bx * cz - bz * cx)
                    + az * (bx * cy - by * cx)) / 6.0
    return vol


# ----------------------------------------------------------------- 几何落点解析
GEOMETRIC_TYPES = ("dxf_bbox", "dxf_count", "dxf_text_count", "dxf_circle_min",
                   "dxf_circle_max", "dxf_point", "dxf_area", "dxf_hole_area",
                   "dxf_net_area", "stl_bbox", "stl_triangles", "stl_volume")

_CACHE = {}


def _cached(path, loader):
    """按 (路径, 大小, mtime) 缓存解析结果 ⇒ 同一产物里的多个落点只读一次。"""
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_size, int(st.st_mtime))
    except OSError:
        key = (os.path.abspath(path), None, None)
    if key in _CACHE:
        return _CACHE[key]
    doc = loader(path)
    _CACHE.clear()
    _CACHE[key] = doc
    return doc


def _bbox_axis(bbox, axis):
    """bbox = (minx,miny[,minz],maxx,maxy[,maxz])"""
    if bbox is None:
        return None
    if len(bbox) == 4:
        minx, miny, maxx, maxy = bbox
        table = {"x": maxx - minx, "y": maxy - miny,
                 "min_x": minx, "min_y": miny, "max_x": maxx, "max_y": maxy,
                 "size_x": maxx - minx, "size_y": maxy - miny}
    else:
        minx, miny, minz, maxx, maxy, maxz = bbox
        table = {"x": maxx - minx, "y": maxy - miny, "z": maxz - minz,
                 "min_x": minx, "min_y": miny, "min_z": minz,
                 "max_x": maxx, "max_y": maxy, "max_z": maxz,
                 "size_x": maxx - minx, "size_y": maxy - miny, "size_z": maxz - minz}
    return table.get(axis)


def resolve(locator, path):
    """按几何落点从产物里取值 ⇒ (值, 说明);不支持的类型 ⇒ (None, "不支持的落点类型")"""
    if not isinstance(locator, dict):
        return None, "落点不是对象"
    t = locator.get("type")
    ext = os.path.splitext(path)[1].lower()
    try:
        if t in ("dxf_bbox", "dxf_count", "dxf_text_count", "dxf_circle_min",
                 "dxf_circle_max", "dxf_point", "dxf_area", "dxf_hole_area",
                 "dxf_net_area"):
            doc = _cached(path, read_dxf)
            ents = doc["entities"]
            if t == "dxf_bbox":
                bb = dxf_bbox(ents, locator.get("layer"))
                if bb is None:
                    return None, "DXF 里没有该层的坐标"
                return _bbox_axis(bb, locator.get("axis") or "x"), "DXF %s 层 bbox" % locator.get("layer")
            if t == "dxf_count":
                return dxf_count(ents, locator.get("layer"),
                                 locator.get("r_min"), locator.get("r_max")), \
                    "DXF %s 层实体数" % locator.get("layer")
            if t == "dxf_text_count":
                return dxf_text_count(ents, locator.get("layer")), "DXF 文本条数"
            if t in ("dxf_circle_min", "dxf_circle_max"):
                radii = dxf_circles(ents, locator.get("layer"),
                                    locator.get("r_min"), locator.get("r_max"))
                if not radii:
                    return None, "DXF 里没有该层的圆"
                r = min(radii) if t == "dxf_circle_min" else max(radii)
                return (r if locator.get("attr", "r") == "r" else r * 2.0), \
                    "DXF %s 层圆%s" % (locator.get("layer"),
                                      "最小" if t == "dxf_circle_min" else "最大")
            if t == "dxf_point":
                value = dxf_point(ents, locator.get("layer"),
                                  int(locator.get("index", 0)), locator.get("axis") or "x")
                if value is None:
                    return None, "DXF 里没有这个位置的点"
                return value, "DXF %s 层第 %s 个点" % (locator.get("layer"),
                                                      locator.get("index", 0))
            if t == "dxf_area":
                return dxf_area(ents, locator.get("layer")), \
                    "DXF %s 层多边形面积" % locator.get("layer")
            if t == "dxf_hole_area":
                return dxf_hole_area(ents, locator.get("layer", "HOLE")), \
                    "DXF %s 层孔面积" % locator.get("layer", "HOLE")
            if t == "dxf_net_area":
                return dxf_net_area(ents, locator.get("cut_layer", "CUT"),
                                    locator.get("hole_layer", "HOLE")), \
                    "DXF 净材料面积"
        if t in ("stl_bbox", "stl_triangles", "stl_volume"):
            doc = _cached(path, read_stl)
            if t == "stl_bbox":
                return _bbox_axis(doc["bbox"], locator.get("axis") or "x"), "STL bbox"
            if t == "stl_triangles":
                return doc["triangles"], "STL 三角面数"
            if t == "stl_volume":
                return doc["volume"], "STL 体积 mm³"
    except Exception as exc:
        return None, "读取失败:%s" % exc
    return None, "不支持的落点类型:%r" % t
