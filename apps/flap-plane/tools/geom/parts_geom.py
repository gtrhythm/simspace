# -*- coding: utf-8 -*-
# ============================================================================
# 移植登记(A2 网格真值任务 · 2026-12-27)
#   上游(只读源树): /simspace-root/projects/simspace-apps/flap-plane/lib/parts_geom.py
#   上游 sha256: 见 tools/geom/UPSTREAM.sha256(逐字节)
#   移植方式: **逐行拷贝,无逻辑改写**;仅做两处**路径解耦**(见下方 PORT-NOTE):
#     PORT-NOTE-1: HERE/APP/PARTS_JSON/DERIVED_JSON 重定向到本 app(apps/flap-plane)
#     PORT-NOTE-2: sys.path.insert 指向本目录(找 gear_math)
#   真源同一性: apps/flap-plane/design/*.json 与源树 design/*.json sha256 逐字节相同(已核)
# ============================================================================
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""parts_geom.py —— 零件级真源的**唯一几何解释器**(flap-plane)。

★ 为什么单独一个模块:`design/parts.json` 是几何真源,CAD / DXF / 动画 / 质量
  都必须从**同一份**展开结果来 ⇒ 几何只解释一次,不许各处各写一份。

★ 展开规则(在 rc-plane 口径上扩展):
  - `rect`        : 带圆角的矩形(w×h, 角半径 r)
  - `poly`        : 显式点列(自动判向,统一成逆时针)
  - `disc`        : 圆盘(d = 直径)
  - `spur_gear`   : 正齿轮(z, module, x=变位)—— 齿廓由 `gear_math.SpurGear` 算
  - `tabbed_rect` : 带**外凸榫舌**的矩形(tabs: 边 + 位置 + 宽 + 凸出量)
  - `notches`     : 半圆缺口(销轴骑在缺口喉部)
  - `holes`       : circle / rect(★卯槽 = 矩形通槽)/ slot
  ★ 榫头 = 轮廓**外凸**(真实凸出,STEP 里看得见);卯槽 = 矩形孔(真实凹入)。
  ★ `rect` 孔若带 `"depth_mm"` ⇒ **盲槽(盲孔)**:面积/面心仍按整块矩形扣减,
    但 `Part.blind_holes` 会单独列出,`Part.through_holes` 不含它 ⇒ 导出通孔时跳过。
  ★ P-G9a 新增「榫卯逐面几何」一节:`poly_tenon_ears` 从 poly 轮廓的矩形凸出解析
    **手画通榫**的榫头,`parse_hand_drawn_mortise` 出榫头表 + 卯槽表,
    `mortise_face_accounts` 在装配坐标系里把榫与槽配对并逐面重算配合账
    (与 tabs 登记榫**同口径**,不靠 role 名字猜)。
  - `crown`       : 端面齿轮(face/crown gear)—— 齿顶圆盘上沿轮缘切出齿槽
    ★ 近似说明:真正的端面齿轮是渐开线齿面在**轴向**上的展开;平片激光切割
      做不到 ⇒ 这里把齿当作轮缘上的**径向缺口**处理,是端面齿轮的**平片近似**
      (面齿轮 / crown gear approximation)。齿顶圆 r = r_pitch + module,
      每齿一个缺口,缺口张角 = 齿距角 (2π/teeth) * space_ratio(默认 0.5,半个齿距是齿槽),
      槽底半径 = r_pitch(槽深 = module = 齿顶高)。`x`(变位)目前接受但忽略。

跑  : python3 lib/parts_geom.py            # 自检:面积/包络/装配位姿
"""
import json
import math
import os
import sys

# PORT-NOTE-1/2(路径解耦;逻辑未改):
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(os.path.dirname(HERE))            # apps/flap-plane
PARTS_JSON = os.path.join(APP, "design", "parts.json")
sys.path.insert(0, HERE)

PLANE_AXES = {
    "xy": (0, 1, 2),
    "xz": (0, 2, 1),
    "yz": (1, 2, 0),
}

# 边的名字 → (轴, 固定坐标符号) 约定与 rc-plane 一致:
#   "u0": u = 0 的那条边;"u1": u = w;"v0": v = 0;"v1": v = h
EDGE_AXIS = {"u0": "v", "u1": "v", "v0": "u", "v1": "u"}


# ---------------------------------------------------------------- 基础几何


def _poly_area(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def _poly_centroid(pts):
    a = _poly_area(pts)
    if abs(a) < 1e-12:
        xs = sum(p[0] for p in pts) / len(pts)
        ys = sum(p[1] for p in pts) / len(pts)
        return xs, ys
    cx = cy = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    return cx / (6.0 * a), cy / (6.0 * a)


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _arc(center, r, ang_from, ang_to, seg):
    pts = []
    for k in range(seg + 1):
        t = k / float(seg)
        ang = ang_from + (ang_to - ang_from) * t
        pts.append((center[0] + r * math.cos(ang), center[1] + r * math.sin(ang)))
    return pts


def _rect_edges(w, h, r):
    """矩形的 4 条边(逆时针):(名字, 起点, 终点, 单位方向, 固定坐标, 走向轴)。"""
    r = max(0.0, min(r, w / 2.0 - 0.01, h / 2.0 - 0.01))
    return [
        ("v0", (r, 0.0), (w - r, 0.0), (1.0, 0.0), 0.0, "u"),
        ("u1", (w, r), (w, h - r), (0.0, 1.0), w, "v"),
        ("v1", (w - r, h), (r, h), (-1.0, 0.0), h, "u"),
        ("u0", (0.0, h - r), (0.0, r), (0.0, -1.0), 0.0, "v"),
    ]


def _edge_with_notches(edge, notches):
    """把一条边展开成点列;缺口插到指定位置(缺口**切进材料内部**)。"""
    name, A, B, d, cval, axis = edge
    here = [n for n in notches if n.get("edge") == name]
    here.sort(key=lambda n: n["at"])
    # ★P-G12-1:点列**从边的起点 A 起头** —— 原来 pts 从空开始,没有缺口也没有
    #   榫舌的边只会留下终点 B,起点 A 被丢掉 ⇒ 轮廓的直边退化成"两个圆角弧
    #   内插点之间的弦" ⇒ 外轮廓整体内缩 0.019·r(r=2 ⇒ 0.038 mm),
    #   靠边的孔会跑到轮廓外(实测 bay_01 的 ⌀3.2 让位孔越界 0.138 mm)。
    pts = [A]
    cursor = A
    for n in here:
        r = float(n["r"])
        at = float(n["at"])
        c = (at, cval) if axis == "u" else (cval, at)
        p0 = (c[0] - d[0] * r, c[1] - d[1] * r)
        p1 = (c[0] + d[0] * r, c[1] + d[1] * r)
        left = (-d[1], d[0])            # 前进方向左手侧 = 材料内部
        mid = (c[0] + left[0] * r, c[1] + left[1] * r)
        if _dist(cursor, p0) > 1e-9:
            pts.append(p0)
        pts.append(mid)
        pts.append(p1)
        cursor = p1
    if _dist(cursor, B) > 1e-9:
        pts.append(B)
    return pts if pts else [A, B]


def _rect_outline(w, h, r, notches, seg=8):
    edges = _rect_edges(w, h, r)
    poly = []
    for i, e in enumerate(edges):
        pts = _edge_with_notches(e, notches)
        poly.extend(pts[:-1])
        nxt = edges[(i + 1) % 4]
        B, A2 = e[2], nxt[1]
        d1, d2 = e[3], nxt[3]
        rr = max(0.0, min(r, w / 2.0 - 0.01, h / 2.0 - 0.01))
        if rr > 0:
            C = (B[0] - d1[1] * rr, B[1] + d1[0] * rr)
            a1 = math.atan2(B[1] - C[1], B[0] - C[0])
            a2 = math.atan2(A2[1] - C[1], A2[0] - C[0])
            delta = (a2 - a1) % (2.0 * math.pi)
            poly.extend(_arc(C, rr, a1, a1 + delta, seg)[1:-1])
    if _dist(poly[0], poly[-1]) > 1e-9:
        poly.append(poly[0])
    return poly


def _tabbed_rect_outline(w, h, r, notches, tabs, seg=8):
    """带**外凸榫舌**的矩形轮廓。

    榫舌贴在某条边上(向外凸出 `out` mm,沿边占 `tw` mm,中心在 `at`)。
    轮廓按逆时针走一圈,遇到带榫舌的边就绕出去一圈 ⇒ 榫头在 STEP 里**真实凸出**。
    """
    edges = _rect_edges(w, h, r)
    poly = []
    for i, e in enumerate(edges):
        name, A, B, d, cval, axis = e
        mine = [t for t in tabs if t.get("edge") == name]
        mine.sort(key=lambda t: t["at"])
        rr = max(0.0, min(r, w / 2.0 - 0.01, h / 2.0 - 0.01))
        # 边上的缺口与榫舌需要交替排序(按 at 一起排)
        marks = []
        for n in notches:
            if n.get("edge") == name:
                marks.append(("notch", float(n["at"]), n))
        for t in mine:
            marks.append(("tab", float(t["at"]), t))
        marks.sort(key=lambda m: m[1])
        # ★P-G12-1:同 ①,先落起点 A ⇒ 直边回到名义位置
        if not poly or _dist(poly[-1], A) > 1e-9:
            poly.append(A)
        cursor = A
        for kind, at, obj in marks:
            if kind == "tab":
                out = float(obj["out"])
                tw = float(obj["tw"])
                if axis == "u":                 # 边沿 u 方向走
                    p_a = (at - tw / 2.0, cval)
                    p_b = (at + tw / 2.0, cval)
                    out_p = (p_a[0], cval - out)
                    out_q = (p_b[0], cval - out)
                else:                          # 边沿 v 方向走
                    p_a = (cval, at - tw / 2.0)
                    p_b = (cval, at + tw / 2.0)
                    out_p = (cval + out, p_a[1])
                    out_q = (cval + out, p_b[1])
                if _dist(cursor, p_a) > 1e-9:
                    poly.append(p_a)
                poly.append(out_p)
                poly.append(out_q)
                poly.append(p_b)
                cursor = p_b
            else:
                nr = float(obj["r"])
                c = (at, cval) if axis == "u" else (cval, at)
                p0 = (c[0] - d[0] * nr, c[1] - d[1] * nr)
                p1 = (c[0] + d[0] * nr, c[1] + d[1] * nr)
                left = (-d[1], d[0])
                mid = (c[0] + left[0] * nr, c[1] + left[1] * nr)
                if _dist(cursor, p0) > 1e-9:
                    poly.append(p0)
                poly.append(mid)
                poly.append(p1)
                cursor = p1
        if _dist(cursor, B) > 1e-9:
            poly.append(B)
        # 转角圆弧
        nxt = edges[(i + 1) % 4]
        A2 = nxt[1]
        d1 = e[3]
        if rr > 0:
            C = (B[0] - d1[1] * rr, B[1] + d1[0] * rr)
            a1 = math.atan2(B[1] - C[1], B[0] - C[0])
            a2 = math.atan2(A2[1] - C[1], A2[0] - C[0])
            delta = (a2 - a1) % (2.0 * math.pi)
            poly.extend(_arc(C, rr, a1, a1 + delta, seg)[1:-1])
    if _dist(poly[0], poly[-1]) > 1e-9:
        poly.append(poly[0])
    return poly


def _disc_outline(d, seg=64):
    r = d / 2.0
    return [(r * math.cos(2 * math.pi * k / seg),
             r * math.sin(2 * math.pi * k / seg)) for k in range(seg)]


def _crown_outline(r_pitch, teeth, module, x=0.0, space_ratio=0.5,
                   tooth_steps=4, root_steps=2):
    """端面齿轮(crown / face gear)的**平片近似**轮廓(逆时针点列)。

    ★ 近似说明(重要):真正的端面齿轮(face gear)的齿面是**渐开线曲面**,
      齿形在**轴向**上展开成面,只能在铣削/滚齿机上做出来。激光切割的平片
      做不到曲面齿 ⇒ 这里把每个齿当成轮缘上切出的一道**径向缺口**
      (rim notch),即"端面齿轮"的**平片近似**(crown gear approximation):
        - 齿顶圆 r_out = r_pitch + module(齿顶高 = module)
        - 齿距角 pitch = 2π/teeth
        - 齿槽(缺口)角宽 = (2π/teeth) * space_ratio(默认 0.5 ⇒ **半个齿距是齿槽**,
          即缺口半宽角 = (2π/teeth)*space_ratio/2);
          缺口居中于相邻两齿之间 ⇒ 每个齿恰好对应一个缺口
        - 槽底半径 r_root = r_pitch(槽深 = module)
      `x`(变位)目前**接受但忽略**(不报错)。
    """
    teeth = max(1, int(teeth))
    r_out = float(r_pitch) + float(module)
    r_root = float(r_pitch)
    if r_root > r_out:
        r_root = r_out
    pitch = 2.0 * math.pi / teeth
    gap = pitch * float(space_ratio)
    tooth_half = (pitch - gap) / 2.0
    if tooth_half <= 1e-9:
        tooth_half = pitch / 2.0
    poly = []
    for i in range(teeth):
        c = i * pitch
        a0 = c - tooth_half
        a1 = c + tooth_half
        # 齿顶弧(CCW)
        poly.extend(_arc((0.0, 0.0), r_out, a0, a1, tooth_steps)[:-1])
        # 齿槽:径向进 → 槽底弧 → 径向出
        g0 = a1
        g1 = a1 + gap
        poly.append((r_root * math.cos(g0), r_root * math.sin(g0)))
        poly.extend(_arc((0.0, 0.0), r_root, g0, g1, root_steps)[1:-1])
        poly.append((r_out * math.cos(g1), r_out * math.sin(g1)))
    if _dist(poly[0], poly[-1]) > 1e-9:
        poly.append(poly[0])
    return poly


def _spur_gear_outline(z, module, x=0.0, flank_steps=10, tip_steps=3, root_steps=4,
                       phase_deg=0.0):
    """正齿轮外轮廓(点列)—— 齿廓由 `gear_math.SpurGear` 算,真源在 s2-devices。

    ★ phase_deg(度,P-G1b):齿组相位。0 = 齿中心线沿局部 +u(旧口径);
      非零 = 由 `solve_gear_phases` 按**两轴几何**解出的啮合相位
      (齿顶对齿槽;不传即旧口径,机检 B13 会把错相位判红)。
    """
    import gear_math
    g = gear_math.SpurGear(z=z, module=module, face_width=3.0, x=x)
    return [(float(p[0]), float(p[1])) for p in g.outline(
        flank_steps=flank_steps, tip_steps=tip_steps, root_steps=root_steps,
        phase_deg=phase_deg)]


def _ear_clip(poly):
    """简单多边形三角化(耳切法)⇒ 动画的顶/底面三角形。"""
    pts = list(poly)
    if len(pts) > 1 and _dist(pts[0], pts[-1]) < 1e-9:
        pts.pop()
    n = len(pts)
    if n < 3:
        return []
    idx = list(range(n))
    if _poly_area(pts) < 0:
        idx.reverse()
    faces = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        d1 = cross(a, b, p)
        d2 = cross(b, c, p)
        d3 = cross(c, a, p)
        neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
        pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
        return not (neg and pos)

    guard = 0
    while len(idx) > 3 and guard < 10 * n * n:
        guard += 1
        ok = False
        for k in range(len(idx)):
            i0 = idx[(k - 1) % len(idx)]
            i1 = idx[k]
            i2 = idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if cross(a, b, c) <= 0:
                continue
            bad = False
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                if inside(pts[j], a, b, c):
                    bad = True
                    break
            if bad:
                continue
            faces.append((i0, i1, i2))
            idx.pop(k)
            ok = True
            break
        if not ok:
            break
    if len(idx) == 3:
        faces.append((idx[0], idx[1], idx[2]))
    return faces


# ---------------------------------------------------------------- 零件展开


# ==================================================================== #
#  ★ P-G14:孔的并集(互不重叠的片)
# ==================================================================== #

def _rect_box(h):
    """矩形孔 ⇒ (x0, y0, x1, y1);非矩形 ⇒ None。"""
    if h.get("type") not in ("rect", "slot"):
        return None
    x0 = float(h.get("u", 0.0))
    y0 = float(h.get("v", 0.0))
    return (x0, y0, x0 + float(h["w"]), y0 + float(h["h"]))


def _box_minus_box(a, b):
    """矩形 a 减去矩形 b ⇒ 0~4 块互不重叠的矩形(guillotine 切分)。"""
    if a[2] <= b[0] + 1e-12 or b[2] <= a[0] + 1e-12:
        return [a]
    if a[3] <= b[1] + 1e-12 or b[3] <= a[1] + 1e-12:
        return [a]
    ix0, ix1 = max(a[0], b[0]), min(a[2], b[2])
    iy0, iy1 = max(a[1], b[1]), min(a[3], b[3])
    out = []
    if a[0] < ix0 - 1e-12:
        out.append((a[0], iy0, ix0, iy1))
    if ix1 < a[2] - 1e-12:
        out.append((ix1, iy0, a[2], iy1))
    if a[1] < iy0 - 1e-12:
        out.append((ix0, a[1], ix1, iy0))
    if iy1 < a[3] - 1e-12:
        out.append((ix0, iy1, ix1, a[3]))
    return out


def disjoint_holes(holes, eps=1e-9):
    """把互相重叠的**矩形孔**拆成互不重叠的片 ⇒ 面积账精确(重叠区只扣一次)。

    ★ 圆孔原样保留;若圆孔与某个矩形孔相交 ⇒ **抛错**(不静默重复扣减)。
    ★ 拆出来的片继承母孔的 role / depth_mm / library_ref(账目不丢)。
    """
    out = []
    for h in holes:
        box = _rect_box(h)
        if box is None:
            # 圆孔:先确认它与已有片不相交
            cx, cy, r = float(h["u"]), float(h["v"]), float(h["d"]) / 2.0
            for prev in out:
                pb = _rect_box(prev)
                if pb is None:
                    continue
                nx = max(pb[0], min(cx, pb[2]))
                ny = max(pb[1], min(cy, pb[3]))
                if ((cx - nx) ** 2 + (cy - ny) ** 2) < (r - eps) ** 2:
                    raise ValueError("圆孔 %s 与矩形孔 %s 相交:并集口径需扩展"
                                     % (h.get("role"), prev.get("role")))
            out.append(h)
            continue
        pieces = [box]
        srcs = [h]
        for prev in out:
            pb = _rect_box(prev)
            if pb is None:
                continue
            nxt_pieces = []
            nxt_srcs = []
            for (bx, src) in zip(pieces, srcs):
                for s in _box_minus_box(bx, pb):
                    nh = dict(src)
                    nh["u"] = round(s[0], 6)
                    nh["v"] = round(s[1], 6)
                    nh["w"] = round(s[2] - s[0], 6)
                    nh["h"] = round(s[3] - s[1], 6)
                    nxt_pieces.append(s)
                    nxt_srcs.append(nh)
            pieces, srcs = nxt_pieces, nxt_srcs
        for nh in srcs:
            out.append(nh)
    return out


class Part(object):
    """一个零件的展开结果(局部 + 装配)。"""

    def __init__(self, raw):
        self.raw = raw
        self.id = raw["id"]
        self.name = raw.get("name", raw["id"])
        self.role = raw.get("role", "")
        self.material = raw.get("material", "ply")
        self.plane = raw["plane"]
        self.thickness = float(raw["thickness_mm"])
        self.origin = [float(x) for x in raw["origin"]]
        self.sign = [float(s) for s in raw.get("sign", [1, 1, 1])]
        self.notes = raw.get("notes", "")
        self.notches = raw.get("notches", [])
        self.holes = raw.get("holes", [])
        self.tabs = raw.get("tabs", [])
        self.through_holes, self.blind_holes = self._split_holes(self.holes)
        self.outline = self._expand(raw["outline"])
        if _poly_area(self.outline) < 0:
            self.outline.reverse()
        self.area_local = abs(_poly_area(self.outline))
        self.cx_local, self.cy_local = _poly_centroid(self.outline)
        self.bbox_local = self._bbox(self.outline)
        # ★P-G14:面积按**并集**算(重叠孔只扣一次)
        self.area_net = self.area_local - self._holes_area()
        self.cg = self._cg3()

    # -- 展开 ------------------------------------------------------------
    def _expand(self, spec):
        t = spec["type"]
        if t == "rect":
            return _rect_outline(float(spec["w"]), float(spec["h"]),
                                 float(spec.get("r", 0.0)), self.notches)
        if t == "tabbed_rect":
            return _tabbed_rect_outline(float(spec["w"]), float(spec["h"]),
                                        float(spec.get("r", 0.0)), self.notches,
                                        self.tabs)
        if t == "poly":
            return [(float(p[0]), float(p[1])) for p in spec["pts"]]
        if t == "disc":
            return _disc_outline(float(spec["d"]))
        if t == "spur_gear":
            return _spur_gear_outline(int(spec["z"]), float(spec["module"]),
                                      float(spec.get("x", 0.0)),
                                      phase_deg=float(spec.get("phase_deg", 0.0)))
        if t == "crown":
            return _crown_outline(float(spec["r_pitch"]), int(spec["teeth"]),
                                   float(spec["module"]), float(spec.get("x", 0.0)),
                                   float(spec.get("space_ratio", 0.5)))
        raise ValueError("未知轮廓类型:%s" % t)

    def _bbox(self, pts):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return [min(xs), min(ys), max(xs), max(ys)]

    def _split_holes(self, holes):
        """把 holes 拆成 (通孔, 盲槽)。

        ★ 盲槽判据:`type == "rect"` 且带 `"depth_mm"` ⇒ 盲槽(卯槽)。
          盲槽**照样**按整块矩形面积扣减(质量/面心),但它**不是**通孔,
          导出时不能当作通孔贯穿件 ⇒ 单独列在 `self.blind_holes`。
        """
        through, blind = [], []
        for h in holes:
            if h.get("type") == "rect" and h.get("depth_mm") is not None:
                blind.append(h)
            else:
                through.append(h)
        return through, blind

    def is_blind(self, hole):
        """该孔是否为盲槽(盲孔 / 卯槽)。"""
        return hole in self.blind_holes

    def _hole_area(self, h):
        if h["type"] == "circle":
            return math.pi * (float(h["d"]) / 2.0) ** 2
        if h["type"] == "rect":
            return float(h["w"]) * float(h["h"])
        if h["type"] == "slot":
            return float(h["w"]) * float(h["h"])
        return 0.0

    def _holes_area(self):
        """★P-G14:重叠的孔只扣一次 ⇒ 按**并集**算(拆成互不重叠的片)。"""
        return sum(self._hole_area(h) for h in disjoint_holes(self.holes))

    def _hole_center(self, h):
        if h["type"] == "circle":
            return float(h["u"]), float(h["v"])
        return float(h["u"]) + float(h["w"]) / 2.0, float(h["v"]) + float(h["h"]) / 2.0

    # -- 装配坐标 --------------------------------------------------------
    def _axes(self):
        return PLANE_AXES[self.plane]

    def to_assembly(self, u, v, n=0.0):
        au, av, an = self._axes()
        s = self.sign
        out = [0.0, 0.0, 0.0]
        out[au] = self.origin[au] + s[0] * u
        out[av] = self.origin[av] + s[1] * v
        out[an] = self.origin[an] + s[2] * n
        return out

    def assembly_outline(self, n=0.0):
        return [self.to_assembly(u, v, n) for (u, v) in self.outline]

    def bbox3d(self):
        pts = self.assembly_outline(0.0) + self.assembly_outline(self.thickness)
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        return [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)]

    def _cg3(self):
        """装配坐标下的净面心(孔按面积扣减)。"""
        au, av, an = self._axes()
        s = self.sign
        cx, cy = self.cx_local, self.cy_local
        a = self.area_local
        for h in self.holes:
            ha = self._hole_area(h)
            hx, hy = self._hole_center(h)
            cx = (cx * a - hx * ha) / (a - ha)
            cy = (cy * a - hy * ha) / (a - ha)
            a -= ha
        p = [0.0, 0.0, 0.0]
        p[au] = self.origin[au] + s[0] * cx
        p[av] = self.origin[av] + s[1] * cy
        p[an] = self.origin[an] + s[2] * (self.thickness / 2.0)
        return p

    # -- 网格(动画用) ----------------------------------------------------
    def mesh(self):
        verts = []
        faces = []
        idx = _ear_clip(self.outline)
        n = len(self.outline)
        base = len(verts)
        for (u, v) in self.outline:
            verts.append(self.to_assembly(u, v, 0.0))
        top = len(verts)
        for (u, v) in self.outline:
            verts.append(self.to_assembly(u, v, self.thickness))
        for (i0, i1, i2) in idx:
            faces.append((base + i0, base + i1, base + i2))
            faces.append((top + i0, top + i2, top + i1))
        for i in range(n):
            j = (i + 1) % n
            faces.append((base + i, base + j, top + j))
            faces.append((base + i, top + j, top + i))
        return verts, faces


# ---------------------------------------------------------------- 榫卯逐面几何(P-G9a)
#
# ★ 本节是**手画通榫**的几何解释器。榫头在真源里有**两种画法**,口径必须完全一致:
#     (a) `tabs` : tabbed_rect 的榫舌(登记式);
#     (b) `hand` : **poly 轮廓里凸出的矩形台阶**(手画通榫:榫头直接画在多边形上)。
#   卯槽 = holes 里 role 以 mortise_/slot_ 开头的 rect 孔:
#     带 depth_mm ⇒ 盲槽(深 depth_mm);不带 ⇒ 通槽(深 = 板厚)。
# ★ 一切换算到**装配坐标系**(3D)再配对 ⇒ 榫与槽靠**插入轴 + 方向 + 位置**认领,
#   不靠 role 名字猜,也不拿 joints.json 的声明当几何(声明只用于交叉核对)。
#
# 口径(与 design/joints.json meta.fit_semantics 的 mortise_chain 逐字一致):
#   切后榫宽 = 榫画宽 − 2δ(δ=kerf_comp_delta_mm=0.10/侧,画大)
#   切后槽宽 = 槽画宽 + kerf(kerf_3mm_mm=0.20;槽画宽已含"画小 0.30")
#   装配过盈 = 切后榫宽 − 切后槽宽
#   压入量   = 榫外伸 − 槽深
#   榫有效厚 = 板厚 − 2×焦层(char_layer_mm=0.10/侧)
#   有效承压面 = 切后榫宽 × 榫有效厚;抗拔上限 = 过盈 × 承压面 × 许用承压

AXIS_NAME = ("X", "Y", "Z")

DEFAULT_KERF_MM = 0.2       # 兜底:真源 parameters.kerf_3mm_mm 优先
DEFAULT_CHAR_MM = 0.1       # 兜底:parameters.char_layer_mm 优先
DEFAULT_DELTA_MM = 0.1      # 兜底:parameters.kerf_comp_delta_mm 优先(δ=+0.10/侧)


def _pval(params, name, default=None):
    """取 parameters.json 的参数值(params 形如 {name:[value,unit,label,...]})。"""
    if not params:
        return default
    v = params.get(name)
    if v is None:
        return default
    if isinstance(v, (list, tuple)):
        return v[0] if len(v) else default
    return v


def _point_in_poly(pt, poly):
    """奇偶规则:点是否落在多边形内(调用处只用**远离边界**的探针点)。"""
    x, y = float(pt[0]), float(pt[1])
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = float(poly[i][0]), float(poly[i][1])
        j = (i + 1) % n
        x1, y1 = float(poly[j][0]), float(poly[j][1])
        if (y0 > y) != (y1 > y):
            xin = (x1 - x0) * (y - y0) / (y1 - y0) + x0
            if x < xin:
                inside = not inside
    return inside


def poly_tenon_ears(pts, tol=1e-6, eps=0.01):
    """从闭合多边形里解析出**轴对齐的矩形凸出**(手画通榫的榫头)。

    判据(纯几何,不看零件语义):
      ① 形状:连续四条边 H,V,H,V(或 V,H,V,H),且第一条边起点与第四条边终点
        落在**同一基面**(榫根所在的板面线);
      ② 凸出:外缘再往外推 eps 的点**不在**多边形内(在 ⇒ 是缺口,不是榫头);
      ③ 挂得住:基线段上取 3 点、往板内推 eps 都仍在多边形内
        (⇒ 确是板面上的小凸耳,而不是"整块板自己"被误当成凸耳)。
    返回 [{axis, dir, base, out, w_lo, w_hi, width}, ...](局部 u/v 坐标)。
    """
    p = [(float(a), float(b)) for (a, b) in pts]
    if len(p) > 1 and _dist(p[0], p[-1]) < 1e-9:
        p.pop()
    n = len(p)
    if n < 5:
        return []
    out = []
    for i in range(n):
        q = [p[(i + k) % n] for k in range(5)]
        for A in (0, 1):
            B = 1 - A
            e = [(q[k + 1][A] - q[k][A], q[k + 1][B] - q[k][B]) for k in range(4)]
            if abs(e[0][A]) < tol or abs(e[0][B]) > tol:
                continue
            if abs(e[1][B]) < tol or abs(e[1][A]) > tol:
                continue
            if abs(e[2][A]) < tol or abs(e[2][B]) > tol:
                continue
            if abs(e[3][B]) < tol or abs(e[3][A]) > tol:
                continue
            if abs(q[0][A] - q[3][A]) > tol:
                continue
            depth = abs(q[1][A] - q[0][A])
            width = abs(q[2][B] - q[0][B])
            if depth < tol or width < tol:
                continue
            d = 1 if q[1][A] > q[0][A] else -1
            beyond = [0.0, 0.0]
            beyond[A] = q[1][A] + d * eps
            beyond[B] = 0.5 * (q[0][B] + q[2][B])
            if _point_in_poly(beyond, p):
                continue                       # ② 不是凸出(是缺口/板内)
            anchored = True
            for frac in (0.1, 0.5, 0.9):
                probe = [0.0, 0.0]
                probe[A] = q[0][A] - d * eps
                probe[B] = q[0][B] + frac * (q[2][B] - q[0][B])
                if not _point_in_poly(probe, p):
                    anchored = False
                    break
            if not anchored:
                continue                       # ③ 基面后没有料 ⇒ 不是板上的凸耳
            out.append({"axis": A, "dir": d, "base": q[0][A], "out": depth,
                        "w_lo": min(q[0][B], q[2][B]), "w_hi": max(q[0][B], q[2][B]),
                        "width": width})
    return out


def _part_axes(raw):
    return PLANE_AXES[raw["plane"]]


def _part_sign(raw):
    return [float(s) for s in raw.get("sign", [1, 1, 1])]


def _to_assembly(raw, u, v, n=0.0):
    """局部 (u, v[, n]) → 装配 (x, y, z)(法向 n)。"""
    au, av, an = _part_axes(raw)
    s = _part_sign(raw)
    o = [float(x) for x in raw["origin"]]
    out = [0.0, 0.0, 0.0]
    out[au] = o[au] + s[0] * u
    out[av] = o[av] + s[1] * v
    out[an] = o[an] + s[2] * n
    return out


def _local_axis_value(raw, axis_local, val):
    """局部轴(0=u, 1=v)上的一个值 → (装配轴号, 装配坐标)。"""
    au, av, an = _part_axes(raw)
    s = _part_sign(raw)
    o = [float(x) for x in raw["origin"]]
    a = au if axis_local == 0 else av
    return a, o[a] + s[axis_local] * val


def _local_span(raw, axis_local, lo, hi):
    """局部区间 [lo, hi] → (装配轴号, 装配下限, 装配上限)(已排序)。"""
    a, v1 = _local_axis_value(raw, axis_local, lo)
    _, v2 = _local_axis_value(raw, axis_local, hi)
    return a, min(v1, v2), max(v1, v2)


def _part_normal_span(raw):
    """件在法向轴上的装配区间(板厚方向):(轴号, 下限, 上限)。"""
    au, av, an = _part_axes(raw)
    s = _part_sign(raw)
    o = [float(x) for x in raw["origin"]]
    a = o[an]
    b = o[an] + s[2] * float(raw["thickness_mm"])
    return an, min(a, b), max(a, b)


def parse_hand_drawn_mortise(raw, params=None):
    """把一个零件真源解析成**榫头表 + 卯槽表**(装配坐标系)。

    ★ 榫头两种来源,口径完全一致:
        tabs : tabbed_rect 的榫舌(登记式);
        hand : poly 轮廓里凸出的矩形台阶(手画通榫 —— 榫头直接画在多边形上)。
    ★ 卯槽 = holes 里 role 以 mortise_/slot_ 开头的 rect 孔:
        带 depth_mm ⇒ 盲槽(深 depth_mm);不带 ⇒ 通槽(深 = 板厚)。
    返回 {'tenons': [...], 'slots': [...]};每个榫头:
        {role, source, tw(画宽), out(外伸), out_axis, out_dir, base(榫根面坐标),
         w_axis, w_lo, w_hi, th_axis, th_lo, th_hi};
    每个槽:
        {role, w, h, depth, blind, n_axis(切深轴),
         u_axis, u_dim, u_lo, u_hi, v_axis, v_dim, v_lo, v_hi}。
    """
    au, av, an = _part_axes(raw)
    s = _part_sign(raw)
    spec = raw.get("outline") or {}
    tenons = []
    # ① 登记式榫舌(tabbed_rect)
    for t in raw.get("tabs", []):
        edge = str(t.get("edge", ""))
        at = float(t.get("at", 0.0))
        tw = float(t.get("tw", 0.0))
        out = float(t.get("out", 0.0))
        if edge in ("v0", "v1"):
            out_local, w_local = 1, 0
            base_val = 0.0 if edge == "v0" else float(spec.get("h", 0.0))
        elif edge in ("u0", "u1"):
            out_local, w_local = 0, 1
            base_val = 0.0 if edge == "u0" else float(spec.get("w", 0.0))
        else:
            continue
        dir_local = -1 if edge in ("v0", "u0") else 1
        out_axis, _ = _local_axis_value(raw, out_local, 0.0)
        out_dir = s[out_local] * dir_local
        _, base = _local_axis_value(raw, out_local, base_val)
        w_axis, w_lo, w_hi = _local_span(raw, w_local, at - tw / 2.0, at + tw / 2.0)
        th_axis, th_lo, th_hi = _part_normal_span(raw)
        tenons.append({"role": str(t.get("role", "")), "source": "tabs",
                       "tw": tw, "out": out, "out_axis": out_axis, "out_dir": out_dir,
                       "base": base, "w_axis": w_axis, "w_lo": w_lo, "w_hi": w_hi,
                       "th_axis": th_axis, "th_lo": th_lo, "th_hi": th_hi})
    # ② 手画通榫(poly 轮廓里的矩形凸出)
    if spec.get("type") == "poly":
        for k, ear in enumerate(poly_tenon_ears(spec.get("pts", []))):
            A = ear["axis"]
            B = 1 - A
            out_axis, _ = _local_axis_value(raw, A, 0.0)
            out_dir = s[A] * ear["dir"]
            _, base = _local_axis_value(raw, A, ear["base"])
            w_axis, w_lo, w_hi = _local_span(raw, B, ear["w_lo"], ear["w_hi"])
            th_axis, th_lo, th_hi = _part_normal_span(raw)
            tenons.append({"role": "hand_%s_%d" % (raw.get("id", "?"), k + 1),
                           "source": "hand", "tw": ear["width"], "out": ear["out"],
                           "out_axis": out_axis, "out_dir": out_dir, "base": base,
                           "w_axis": w_axis, "w_lo": w_lo, "w_hi": w_hi,
                           "th_axis": th_axis, "th_lo": th_lo, "th_hi": th_hi})
    # ③ 卯槽(rect 孔:role 以 mortise_/slot_ 开头)
    slots = []
    for h in raw.get("holes", []):
        if h.get("type") != "rect":
            continue
        role = str(h.get("role", ""))
        if not (role.startswith("mortise") or role.startswith("slot_")):
            continue
        u = float(h.get("u", 0.0))
        v = float(h.get("v", 0.0))
        w = float(h.get("w", 0.0))
        hh = float(h.get("h", 0.0))
        blind = h.get("depth_mm") is not None
        depth = float(h["depth_mm"]) if blind else float(raw["thickness_mm"])
        u_axis, u_lo, u_hi = _local_span(raw, 0, u, u + w)
        v_axis, v_lo, v_hi = _local_span(raw, 1, v, v + hh)
        n_axis, _, _ = _part_normal_span(raw)
        slots.append({"role": role, "w": w, "h": hh, "depth": depth, "blind": blind,
                      "n_axis": n_axis,
                      "u_axis": u_axis, "u_dim": w, "u_lo": u_lo, "u_hi": u_hi,
                      "v_axis": v_axis, "v_dim": hh, "v_lo": v_lo, "v_hi": v_hi})
    return {"tenons": tenons, "slots": slots}


def mortise_face_accounts(male_raw, female_raw, params=None,
                          pos_tol=1e-6, face_tol=0.05):
    """male ↔ female 的**逐面(榫头-槽)配对** + 从几何重算的榫卯账。

    配对判据(全几何,不看 role 名字、不看 joints.json 声明):
      ① 榫的插入轴 == 槽的切深轴(装配轴号相同);
      ② 榫的**宽方向**与**板厚方向**分别对上槽的两个面内尺寸;
      ③ 两个方向的区间都重叠,且榫根面与槽开口面(件在切深轴的近侧)重合。
    每个面重算:
      切后榫宽 = 榫画宽 − 2δ;切后槽宽 = 槽画宽 + kerf;装配过盈 = 两者之差
      压入量 = 榫外伸 − 槽深;有效承压面 = 切后榫宽 × 榫有效厚
      抗拔上限 = 过盈 × 有效承压面 × 许用承压
    另给**逐边对位**(切后):单边过盈/单边间隙 + 板厚方向净间隙
    ⇒ 这才是"装不装得进去"的真实几何(总过盈相同、但单边偏心时结论不同)。
    """
    kerf = float(_pval(params, "kerf_3mm_mm", DEFAULT_KERF_MM))
    char = float(_pval(params, "char_layer_mm", DEFAULT_CHAR_MM))
    delta = float(_pval(params, "kerf_comp_delta_mm", DEFAULT_DELTA_MM))
    sigma = float(_pval(params, "sigma_allow_bearing_Pa", 3.0e6))
    t_plate = float(male_raw["thickness_mm"])
    t_eff = t_plate - 2.0 * char
    mten = parse_hand_drawn_mortise(male_raw, params)["tenons"]
    fslots = parse_hand_drawn_mortise(female_raw, params)["slots"]
    fn_axis, fn_lo, fn_hi = _part_normal_span(female_raw)
    faces = []
    for t in mten:
        for sl in fslots:
            if t["out_axis"] != sl["n_axis"]:
                continue
            fit = thk = None
            for key in ("u", "v"):
                if sl[key + "_axis"] == t["w_axis"]:
                    fit = (sl[key + "_dim"], sl[key + "_lo"], sl[key + "_hi"])
                if sl[key + "_axis"] == t["th_axis"]:
                    thk = (sl[key + "_dim"], sl[key + "_lo"], sl[key + "_hi"])
            if fit is None or thk is None:
                continue
            fit_dim, fit_lo, fit_hi = fit
            thk_dim, thk_lo, thk_hi = thk
            if not (t["w_lo"] < fit_hi - pos_tol and fit_lo < t["w_hi"] - pos_tol):
                continue
            if not (t["th_lo"] < thk_hi - pos_tol and thk_lo < t["th_hi"] - pos_tol):
                continue
            open_face = fn_lo if t["out_dir"] > 0 else fn_hi
            if abs(open_face - t["base"]) > face_tol:
                continue
            # ---- 逐面重算(口径见文件头) ----
            tenon_cut_w = t["tw"] - 2.0 * delta
            slot_cut_w = fit_dim + kerf
            exc = tenon_cut_w - slot_cut_w
            press = t["out"] - sl["depth"]
            area = tenon_cut_w * t_eff
            hold = exc * 1e-3 * area * 1e-6 * sigma
            # ---- 逐边对位(切后) ----
            k2 = kerf / 2.0
            t_lo2, t_hi2 = t["w_lo"] + k2, t["w_hi"] - k2
            s_lo2, s_hi2 = fit_lo - k2, fit_hi + k2
            inter_lo = max(s_lo2 - t_lo2, 0.0)
            inter_hi = max(t_hi2 - s_hi2, 0.0)
            gap_lo = max(t_lo2 - s_lo2, 0.0)
            gap_hi = max(s_hi2 - t_hi2, 0.0)
            thk_clear = (thk_dim + kerf) - (t_plate - kerf)
            faces.append({
                "tenon": t, "slot": sl,
                "tenon_role": t["role"], "tenon_source": t["source"],
                "slot_role": sl["role"],
                "tenon_drawn_w": t["tw"], "slot_drawn_w": fit_dim,
                "tenon_cut_w": tenon_cut_w, "slot_cut_w": slot_cut_w,
                "interference": exc, "press": press,
                "tenon_out": t["out"], "slot_depth": sl["depth"], "slot_blind": sl["blind"],
                "t_eff": t_eff, "area": area, "hold": hold,
                "inter_lo": inter_lo, "inter_hi": inter_hi,
                "gap_lo": gap_lo, "gap_hi": gap_hi, "thk_clear": thk_clear,
                "center_off": 0.5 * ((t["w_lo"] + t["w_hi"]) - (fit_lo + fit_hi)),
                "thk_center_off": 0.5 * ((t["th_lo"] + t["th_hi"]) - (thk_lo + thk_hi)),
            })
    return faces


# ---------------------------------------------------------------- 啮合相位 --

DERIVED_JSON = os.path.join(APP, "design", "derived.json")


def solve_gear_phases(parts_doc, derived_doc):
    """从**两轴几何**解出每对正齿啮合的相位(度)⇒ {part_id: phase_deg}。

    ★ 推法(P-G1b,从几何推、不硬编 15/5/9 度):
      零件轮廓里第 0 个齿的中心在**局部角度 0**,齿中心每 360/z 度重复一次
      ⇒ 相位为 phase 的齿轮,其齿中心集合 = {phase + k·360/z}、
      齿槽中心集合 = {phase + 180/z + k·360/z}(槽在两齿正中)。

      外啮合的正确装配位姿是「**线圆方向上齿-槽错位**」:
      在中心线方向上,主动轮的**齿**对准从动轮的**槽**(齿顶进齿槽,
      齿顶 R₁ + 齿根 R₂ = 中心距 − 径向隙,反过来亦然)。
      设中心线方向(主动轮指向从动轮)在两轮**共同局部系**里的角度为 φ:

        · 主动轮:齿中心须落在 φ 上 ⇒ phase₁ ≡ φ           (mod 360/z₁)
        · 从动轮:槽中心须落在 φ+180° 上
                  ⇒ phase₂ + 180/z₂ ≡ φ + 180°  (mod 360/z₂)
                  ⇒ phase₂ ≡ φ + 180° − 180/z₂  (mod 360/z₂)

      ⇒ 从动轮相对主动轮的相位差恒 ≡ 180/z₂(mod 360/z₂)——
      外啮合转向相反的半齿距错位,正是上一轮 DXF 实测缺的东西
      (z12→15°、z36→5°、z20→9°,全部由本式解出,不写死)。

      φ 在**零件局部系**里取:yz 平面、sign=[1,1,1] 时局部 (u,v) = 装配 (y,z),
      其余平面/镜像不支持(本件 8 个正齿全是 yz + [1,1,1],遇到即报错,
      不许静默错切)。

    ★ 真源:`parts_doc["meta"]["gear_train"]`(★P-G7 起**直接以真源为准**,不再从上一次
      的 derived.json 读 stage 列表 —— 否则真源改级(删冠级/加取力级)后旧 derived
      会带着已删的 stage 来对账,自举成死循环);z 与轮廓齿数逐对核对,不一致即报错;
      无 "z" 的级(stage_bevel 外购伞齿轮)不在此口径。
    """
    if not derived_doc and not parts_doc:
        return {}
    stages = (parts_doc.get("meta", {})
              .get("gear_train", []))
    part_raw = {p["id"]: p for p in parts_doc["parts"]}
    phases = {}
    for st in stages:
        if "z" not in st:                 # stage_bevel(外购伞齿轮)不在此口径
            continue
        ids = (st["pinion"], st["wheel"])
        zs = (int(st["z"][0]), int(st["z"][1]))
        axes = (st["axis_pinion"], st["axis_wheel"])
        for pid, z, ax in zip(ids, zs, axes):
            raw = part_raw[pid]
            if raw["plane"] != "yz" or raw.get("sign", [1, 1, 1]) != [1, 1, 1]:
                raise ValueError("齿轮 %s 的平面/镜像不支持相位解算(%s/%s)"
                                 % (pid, raw["plane"], raw.get("sign")))
            o = raw["outline"]
            if o.get("type") != "spur_gear" or int(o["z"]) != z:
                raise ValueError("齿轮 %s 的齿数与 stage %s 不一致(%s vs %d)"
                                 % (pid, st["id"], o.get("z"), z))
            if pid in phases:
                raise ValueError("零件 %s 属于两个啮合级,相位解算冲突" % pid)
        # φ = 中心线在局部系的角度(主动轮 → 从动轮);yz+镜像1 ⇒ 局部=装配(y,z)
        phi = math.atan2(axes[1]["z"] - axes[0]["z"], axes[1]["y"] - axes[0]["y"])
        pitch_p = 2.0 * math.pi / zs[0]
        pitch_w = 2.0 * math.pi / zs[1]
        phases[ids[0]] = math.degrees(phi % pitch_p)
        phases[ids[1]] = math.degrees((phi + math.pi - math.pi / zs[1]) % pitch_w)
    return phases


# ---------------------------------------------------------------- 载入


def load_parts(path=None):
    path = path or PARTS_JSON
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    derived = None
    if os.path.exists(DERIVED_JSON):
        with open(DERIVED_JSON, encoding="utf-8") as f:
            derived = json.load(f)
    # ★ P-G1b:把啮合相位解算结果注入各正齿零件的轮廓 spec(内存副本,
    #   不写回 parts.json —— 相位是**两轴几何的派生量**,真源在 meta.gear_train
    #   与 derived.gear_train 的轴坐标里,机检 B13 从轮廓复核)。
    phases = solve_gear_phases(doc, derived)
    doc["_gear_phases"] = phases
    for raw in doc["parts"]:
        o = raw.get("outline") or {}
        if o.get("type") == "spur_gear" and raw["id"] in phases:
            o["phase_deg"] = phases[raw["id"]]
    return doc, [Part(raw) for raw in doc["parts"]]


def part_by_id(parts, pid):
    for p in parts:
        if p.id == pid:
            return p
    raise KeyError(pid)


def main():
    if not os.path.exists(PARTS_JSON):
        print("未找到设计真源:%s" % PARTS_JSON)
        print("  (design/parts.json 尚未生成 —— 这是正常的,跳过自检)")
        return 0
    try:
        doc, parts = load_parts()
    except Exception as e:
        print("读取 %s 失败:%s" % (PARTS_JSON, e))
        return 0
    print("零件 %d 个" % len(parts))
    tot_area = 0.0
    for p in parts:
        bb = p.bbox3d()
        tot_area += p.area_net
        print("  %-16s %-8s %-5s 净面积 %8.1f mm²  包络 %6.1f×%6.1f×%6.1f  "
              "面心 (%7.2f,%7.2f,%7.2f)  榫 %d 孔 %d (通 %d / 盲 %d)"
              % (p.id, p.plane, p.material, p.area_net,
                 bb[3] - bb[0], bb[4] - bb[1], bb[5] - bb[2],
                 p.cg[0], p.cg[1], p.cg[2], len(p.tabs), len(p.holes),
                 len(p.through_holes), len(p.blind_holes)))
    print("净面积合计 %.1f mm²" % tot_area)
    return 0


if __name__ == "__main__":
    main()
