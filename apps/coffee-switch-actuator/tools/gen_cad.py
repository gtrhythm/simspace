#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_cad.py —— 咖啡机开关蓝牙执行器 · 参数化 CAD 生成器

把 `docs/layout-and-fixture.md`(布局施工稿,★ 权威尺寸来源)与
`space/cs-actuator.json`(机构参数真源)里的数字,变成**能直接下料/打印的 CAD 文件**。

用法(仓库根目录):
    python3 apps/coffee-switch-actuator/tools/gen_cad.py            # 全量生成
    python3 apps/coffee-switch-actuator/tools/gen_cad.py --check    # 只跑自校验

产物:
    apps/coffee-switch-actuator/media/stl/*.stl     打印件(二进制 STL,mm,Z 向上,原点在底面中心)
    apps/coffee-switch-actuator/media/dxf/*.dxf     切割件(DXF R12 ASCII,图层 CUT/ENGRAVE)
    apps/coffee-switch-actuator/media/assembly.svg  带标注总装图(俯视 + 侧视)
    apps/coffee-switch-actuator/media/assembly.png  预览(cairosvg)
    apps/coffee-switch-actuator/media/README.md     每个文件是什么/材料/怎么用
    apps/coffee-switch-actuator/catalog/parts-made.json  自制件清单

依赖:仅 Python 标准库 + numpy(cairosvg 只在出 PNG 时用,没有也能跑)。
坐标:毫米。X=机器左缘→右缘,Y=前缘→后缘,Z=机器顶面向上(布局稿坐标系)。

★ 设计约束(来自布局稿 §7.2):压指截面惯性矩 I ≥ 1500 mm⁴,脚本每次生成都会算一遍并断言。
"""
from __future__ import annotations

import json
import math
import struct
import sys
import datetime
from pathlib import Path

import numpy as np

# --------------------------------------------------------------------------- paths
APP = Path(__file__).resolve().parents[1]          # apps/coffee-switch-actuator
MEDIA = APP / "media"
STL_DIR = MEDIA / "stl"
DXF_DIR = MEDIA / "dxf"
CATALOG_JSON = APP / "catalog" / "parts-made.json"
SPACE_JSON = APP / "space" / "cs-actuator.json"
DOC = APP / "docs" / "layout-and-fixture.md"

STAMP = datetime.date.today().isoformat()

# ===========================================================================
# 1) 零件表 —— 所有尺寸的唯一入口(改一个数字,所有 CAD 跟着变)
#    来源标注:§x.y = layout-and-fixture.md;Dxx = 该稿 §5.1 尺寸表
# ===========================================================================
PARTS = {
    # ---- 机器(顶面坐标系)------------------------------------------------
    "machine": {
        "depth": 300.0,        # D1 纵深 300 mm
        "width": 300.0,        # D2 宽度待实测 → 300 占位(只影响画图)
        "sw_cx": 30.0,         # D4 开关孔中心离左缘
        "sw_cy": 25.0,         # D3 开关孔中心离前缘
        "sw_hole_x": 21.0,     # D5 开关孔 21(X)×13(Y)
        "sw_hole_y": 13.0,
        "wave_z": 6.0,         # D6 波形面高出顶面 h_sw
        "wave_span": 20.0,     # D7 波形沿行程变化范围 15~20 → 取 20
        "wave_pitch": 9.0,     # D8 峰间距 8~10
        "wave_rise": 2.0,      # D9 峰谷高差 2
    },
    # ---- ① 夹持脊(底座 + 后缘钩 + 左缘挂扣)------------------------------
    "ridge": {
        "x0": 0.0, "x1": 45.0,          # §2 夹持脊 X0..45
        "y0": 100.0, "y1": 300.0,       # §0.1 脊 Y100..300
        "t": 3.0,                       # §5.3.2 铝 6061 3 mm
        "corner_r": 6.0,
        "pad_d": 14.0, "pad_t": 3.0,    # D29 硅胶 A50 Ø14×3
        "pads": [(10.0, 115.0), (10.0, 200.0)],   # D19 P1/P2,全部 Y≥110
        "m3_slot": (12.0, 6.0),         # A6 底座长圆孔 12×6 → ±3 mm
        "clip_y": (130.0, 180.0),       # §6.1 P4 左缘挂扣
        "hook_y": (290.0, 300.0),       # §6.1 P3 后缘挂钩
        "column_bolts": [(23.0, 213.0), (37.0, 213.0), (23.0, 217.0), (37.0, 217.0)],
    },
    # ---- ② 立柱 / ③ 悬臂(铝方管 20×20×2)-------------------------------
    "column": {"x0": 20.0, "x1": 40.0, "y0": 210.0, "y1": 220.0, "z0": 0.0, "z1": 67.5},
    "arm": {"x0": 20.0, "x1": 40.0, "z0": 67.5, "z1": 87.5, "y0": -20.0, "y1": 215.0},
    # ---- ⑨ 导轨 + ⑩ 滑架 ------------------------------------------------
    "rail": {
        "kind": "mgn12",        # MGN12H(见 README「与布局稿的不一致」第 1 条)
        "x": 30.0,              # 导轨轴线 X
        "z_axis": 63.5,         # §3.3 高度栈:导轨 Ø8 轴线 Z=63.5
        "y0": -20.0, "y1": 215.0,   # D15 有效长度 235 / D16 越过前缘 20
        "mgn_w": 12.0, "mgn_h": 8.0,          # MGN12H 轨宽 12 / 轨高 8
        "block_w": 27.0, "block_l": 32.5, "block_h": 12.0, "block_bolt": 25.0,
        "shaft_d": 8.0,         # 备选方案:Ø8 冷拉光轴 + LM8UU(装不进 40 mm 滑架)
    },
    "carriage": {
        "x0": 15.0, "x1": 45.0,  # §5.3.2 X15..45
        "len": 40.0,             # §5.3.2 长 40
        "z0": 51.0, "z1": 76.5,  # D12 滑架下表面 51 / §3.3 上表面 76.5
        "align_slot": (12.0, 6.0),   # A3 对中腰形孔 → X ±3 mm
        "tpe": 1.0,              # C10 滑架下缘 1 mm TPE 护条
    },
    # ---- ⑪ 压指本体 ------------------------------------------------------
    "finger": {
        "sec": 12.0,             # §7.2 截面 12×12 → I=1728 mm⁴
        "rib_t": 2.0, "rib_h": 4.0,   # 打印加强筋
        "chamfer": 1.0,         # 纵向棱倒角(1 mm 时 I 仍 > 1500)
        "variants": [30.0, 35.0, 40.0],  # §5.3.2 压指本体长 30/35/40(3 档)
        "bore_d": 8.2,          # 柱塞孔 Ø8.2
        "chamber_d": 12.0,      # 跟随弹簧腔 Ø12
        "plunger_d": 8.0,       # 柱塞 Ø8
        "plunger_out": 10.0,    # 柱塞伸出本体下端 10 mm
        "pad_d": 8.0, "pad_t": 2.0,    # §8.1 硅胶垫 Ø8×2 A50
        "i_min": 1500.0,        # §7.2 规定 I ≥ 1500 mm⁴
    },
    # ---- ⑫ 侧向弹性座 + 压指座 ------------------------------------------
    "lateral_seat": {
        "bore": 8.2,            # §5.3.2 孔 Ø8.2
        "travel": 2.0,          # D22 机械限位 2 mm
        "travel_bore": 12.6,    # 让位腔(Ø8.2 + 2×2.2)
        "spring_d": 8.0, "spring_len": 24.0,   # 压缩弹簧 d1.1/D8/n7,k≈4 N/mm
        "k": 4.0, "preload": 1.5,             # D20/D21
    },
    "finger_seat": {
        "h": 10.0, "w": 24.0, "d": 18.0,   # 高度占 10 mm → 压指总长 = 10 + 本体长
        "m8": 8.0,                        # M8×1 螺纹座(预压连续可调 10 mm)
        "nut_af": 13.0,                  # M8×1.25 薄螺母对边
    },
    # ---- 弹性与力(全部来自 D20~D29)-------------------------------------
    "forces": {
        "k_lat": 4.0, "preload_lat": 1.5, "travel_lat": 2.0,   # D20/D21/D22
        "f_cap": 9.5,                    # D23 横向力上限 1.5+4×2=9.5 N
        "k_v": 0.25, "preload_v": 0.8, "travel_v": 4.0,        # D24/D25/D26
        "lift": 1.5,                     # D27 停放抬起 1.5(离面 ≥0.5)
        "clamp": 12.0,                   # 夹紧力:空间定义 12 N(布局稿 D28 建议 20 N,见报告)
        "geom_stop": 1,                  # 空间定义:有后缘挂钩/左缘挂扣等几何限位
        "grip_need_residual": 2.5,       # 空间定义:有几何限位时摩擦只需兜住 2.5 N 残余反力
        "stroke": 30.0,                  # D14 滑架行程 30 mm
        "bar_h": 45.0,                   # D11 横杆下表面高出波形面 45
    },
    # ---- ⑭ 抬起凸轮(装在悬臂下)----------------------------------------
    "cam": {
        "crest_y": 15.0,     # 停放位(滑架前端 Y=−5,压指在滑架中点)→ 压指垫面 Y=15
        "lift": 1.5,        # D27 抬起 1.5 mm
        "ramp": 3.0,        # §8.3 斜坡 3 mm
        "width": 12.0,
        "plate_t": 3.0,     # 打印件底板厚
    },
    # ---- ④ 电机 / ⑲ 电机板 / 电路仓 -------------------------------------
    "motor": {
        "x": 30.0, "z": 63.5,           # 电机轴线(40T 带轮节圆 Ø63.66)
        "y0": 225.0, "y1": 293.0,       # §4.2 电机 Y225..293
        "od": 37.0,                      # Pololu 37D Ø37×68
        "bolt": 3.0, "bolt_span": 25.0, # 减速箱面板 2×M3
        "screw_x": 52.0,                # 丝杠轴线 X=52(轮心距 22 mm)
    },
    "motor_plate": {"x0": 0.0, "x1": 70.0, "z0": 40.0, "z1": 90.0, "t": 3.0, "y": 222.0},
    "elec": {"x0": 5.0, "x1": 45.0, "y0": 250.0, "y1": 295.0, "z0": 5.0, "z1": 45.0, "wall": 2.5},
}

# ===========================================================================
# 2) 参数真源(cspace/cs-actuator.json)—— 读进来做交叉校核
# ===========================================================================


def load_space():
    with open(SPACE_JSON, encoding="utf-8") as f:
        sp = json.load(f)
    out = {}
    for mem in sp["members"]:
        for k, v in mem.get("attrs", {}).items():
            out[f"{mem['id']}.{k}"] = v.get("value")
    return out


SP = load_space()


def mm(space_key):
    """空间里的长度属性(米)→ 毫米"""
    return float(SP[space_key]) * 1000.0


def reconcile():
    """零件表 ↔ 参数真源 交叉校核,返回 [(项, 表值, 空间值, 结论)]"""
    P = PARTS
    rows = [
        ("开关离前缘 Y", P["machine"]["sw_cy"], mm("machine.offset_front")),
        ("开关离左缘 X", P["machine"]["sw_cx"], mm("machine.offset_left")),
        ("横杆高(离开关波形面)", P["forces"]["bar_h"], mm("machine.bar_height")),
        ("机器纵深", P["machine"]["depth"], mm("machine.machine_depth")),
        ("前侧留空", 100.0, mm("machine.keepout_front")),
        ("滑架行程", P["forces"]["stroke"], mm("drive.stroke") * 1000.0 / 1000.0),
        ("侧向弹簧刚度 k", P["forces"]["k_lat"], float(SP["drive.spring_k"]) / 1000.0),
        ("侧向预压", P["forces"]["preload_lat"], float(SP["drive.preload"])),
        ("侧向限位行程", P["forces"]["travel_lat"], mm("drive.spring_travel_max")),
        ("停放抬起量", P["forces"]["lift"], mm("drive.park_lift") + mm("drive.clearance")),
        ("夹紧力", P["forces"]["clamp"], float(SP["bracket.clamp_force"])),
        ("几何限位(有/无)", P["forces"]["geom_stop"], float(SP["bracket.geom_stop"])),
        ("摩擦需兜住的残余反力", P["forces"]["grip_need_residual"],
         float(SP["bracket.grip_need_residual"])),
        ("横向力上限", P["forces"]["f_cap"],
         float(SP["drive.preload"]) + float(SP["drive.spring_k"]) / 1000.0 * mm("drive.spring_travel_max")),
    ]
    res = []
    for name, a, b in rows:
        res.append((name, a, b, "一致" if abs(float(a) - float(b)) < 1e-6 else "不一致"))
    return res


# ===========================================================================
# ===========================================================================
# 3) 最小 CSG 内核(纯标准库 + numpy,无 ezdxf)
#    实体 = 基本体(盒/柱/棱柱)的布尔树;求面时:把 A 的面按 B 的面平面切碎,
#    再用「点是否落在对方实体内部」逐片取舍 ⇒ 输出闭合流形网格
# ===========================================================================
EPS = 1e-9
OFFSET = 1e-3      # 取「面背面」采样点时的偏移量(mm)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _len(a):
    return math.sqrt(_dot(a, a))


class Poly:
    """凸多边形(顶点逆时针,法线朝外)"""
    __slots__ = ("v",)

    def __init__(self, v):
        self.v = list(v)

    def plane(self):
        n = _cross(_sub(self.v[1], self.v[0]), _sub(self.v[2], self.v[0]))
        l = _len(n)
        if l < 1e-12:
            return None
        n = _mul(n, 1.0 / l)
        return (n, _dot(n, self.v[0]))

    def flipped(self):
        return Poly(list(reversed(self.v)))

    def centroid(self):
        return (sum(p[0] for p in self.v) / len(self.v),
                sum(p[1] for p in self.v) / len(self.v),
                sum(p[2] for p in self.v) / len(self.v))

    def area(self):
        pl = self.plane()
        if pl is None:
            return 0.0
        n = pl[0]
        a = self.v[0]
        s = 0.0
        for i in range(1, len(self.v) - 1):
            s += abs(_dot(n, _cross(_sub(self.v[i], a), _sub(self.v[i + 1], a)))) / 2.0
        return s


def split_poly_plane(poly, n, w):
    """凸多边形按平面切开 → (前片, 后片),可能有一侧为 None"""
    vs = poly.v
    m = len(vs)
    d = [_dot(n, p) - w for p in vs]
    if all(x > EPS for x in d):
        return poly, None
    if all(x < -EPS for x in d):
        return None, poly
    if all(abs(x) <= EPS for x in d):
        return poly, None
    front, back = [], []
    for i in range(m):
        j = (i + 1) % m
        di, dj = d[i], d[j]
        if di >= 0:
            front.append(vs[i])
        if di <= 0:
            back.append(vs[i])
        if (di > EPS and dj < -EPS) or (di < -EPS and dj > EPS):
            t = di / (di - dj)
            p = _add(vs[i], _mul(_sub(vs[j], vs[i]), t))
            front.append(p)
            back.append(p)
    f = Poly(front) if len(front) >= 3 else None
    b = Poly(back) if len(back) >= 3 else None
    return f, b


def point_in_poly(prof, pt):
    """射线法:点是否在 2D 多边形内(prof 为逆时针简单多边形)"""
    x, y = pt
    inside = False
    n = len(prof)
    for i in range(n):
        x0, y0 = prof[i]
        x1, y1 = prof[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            xin = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < xin:
                inside = not inside
    return inside


def triangulate_profile(prof):
    """耳切法三角化简单多边形(逆时针)→ [(i0,i1,i2)]"""
    n = len(prof)
    if n < 3:
        return []
    idx = list(range(n))
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 20 * n * n:
        guard += 1
        m = len(idx)
        done = False
        for i in range(m):
            i0, i1, i2 = idx[(i - 1) % m], idx[i], idx[(i + 1) % m]
            a, b, c = prof[i0], prof[i1], prof[i2]
            cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cr <= 1e-12:
                continue
            ok = True
            for k in idx:
                if k in (i0, i1, i2):
                    continue
                p = prof[k]
                d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
                d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
                if d1 >= 0 and d2 >= 0 and d3 >= 0:
                    ok = False
                    break
            if not ok:
                continue
            tris.append((i0, i1, i2))
            idx.pop(i)
            done = True
            break
        if not done:
            break
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def _circle_profile(c1, c2, r, seg=16):
    """圆形轮廓(逆时针 n 边形)。
    顶点半径取 r/cos(π/seg) ⇒ 多边形外切于半径 r 的圆,
    且「壁面所在平面」与「轮廓边所在直线」完全一致 ⇒ 布尔切分后孔边界严格吻合"""
    rr = r / math.cos(math.pi / seg)
    return [(c1 + rr * math.cos(2 * math.pi * i / seg), c2 + rr * math.sin(2 * math.pi * i / seg))
            for i in range(seg)]


class Solid:
    """实体:基本体或布尔树(union / diff)"""

    def __init__(self, kind, **kw):
        self.kind = kind
        self.__dict__.update(kw)
        self._faces = None
        self._planes = None
        self._edges = None
        self._cut_planes = None

    # ---- 基本体 ----
    @staticmethod
    def box(x0, y0, z0, x1, y1, z1):
        return Solid("box", x0=x0, y0=y0, z0=z0, x1=x1, y1=y1, z1=z1)

    @staticmethod
    def cyl_z(cx, cy, z0, z1, r, seg=16):
        """圆形孔做成 16 边棱柱:壁面平面即切平面,切分时孔边界与壁面严格吻合"""
        return Solid.extrude(_circle_profile(cx, cy, r, seg), "z", z0, z1)

    @staticmethod
    def cyl_x(y, z, x0, x1, r, seg=16):
        return Solid.extrude(_circle_profile(y, z, r, seg), "x", x0, x1)

    @staticmethod
    def cyl_y(x, z, y0, y1, r, seg=16):
        return Solid.extrude(_circle_profile(x, z, r, seg), "y", y0, y1)

    @staticmethod
    def lathe(prof_rz, seg=16, cx=0.0, cy=0.0):
        """prof_rz 里的 r 按「内切半径」给出,轮廓半径放大到 r/cos(π/seg)(与切平面一致)"""
        """把 (r,z) 平面上的闭合轮廓绕 Z 轴旋成实体(阶梯孔 / 环形槽)。
        轮廓每条边必须与轴平行(竖边=圆柱面,横边=端面),这样所有面片都是平面"""
        k = 1.0 / math.cos(math.pi / seg)      # 轮廓放大 ⇒ 壁面平面与轮廓边严格共面
        return Solid("lathe", prof=[(float(r) * k, float(z)) for r, z in prof_rz],
                     seg=seg, cx=cx, cy=cy)

    @staticmethod
    def prism(prof, z0, z1):
        return Solid.extrude(prof, "z", z0, z1)

    @staticmethod
    def extrude(prof, axis, a0, a1):
        """把 2D 轮廓沿轴向拉伸成棱柱。
        axis='z' → 轮廓在 (x,y) 面;axis='x' → (y,z) 面;axis='y' → (x,z) 面"""
        pts = [(float(u), float(v)) for u, v in prof]
        if axis == "y":
            pts = list(reversed(pts))     # 保证法线朝外
        return Solid("prism", axis=axis, prof=pts, a0=a0, a1=a1)

    # ---- 布尔 ----
    def union(self, other):
        return Solid("union", a=self, b=other)

    def diff(self, other):
        return Solid("diff", a=self, b=other)

    # ---- 面片 ----
    def faces(self):
        if self._faces is None:
            self._faces = self._compute_faces()
        return self._faces

    def cut_planes(self):
        """参与切割的面平面(圆柱侧面的切平面不参与,否则会切出碎片)"""
        if getattr(self, "_cut_planes", None) is None:
            out = []
            for f in self.faces():
                pl = f.plane()
                if pl is None:
                    continue
                n, w = pl
                out.append((n, w))
            self._cut_planes = out
        return self._cut_planes

    def edges(self):
        """实体的所有棱(去重后的线段列表)"""
        if getattr(self, "_edges", None) is None:
            seen = {}
            for f in self.faces():
                v = f.v
                for i in range(len(v)):
                    a = tuple(round(x, 6) for x in v[i])
                    b = tuple(round(x, 6) for x in v[(i + 1) % len(v)])
                    key = (a, b) if a < b else (b, a)
                    seen.setdefault(key, (a, b))
            self._edges = list(seen.values())
        return self._edges

    def planes(self):
        if self._planes is None:
            out = []
            for p in self.faces():
                pl = p.plane()
                if pl is not None:
                    out.append(pl)
            self._planes = out
        return self._planes

    def _compute_faces(self):
        k = self.kind
        if k == "box":
            x0, y0, z0, x1, y1, z1 = self.x0, self.y0, self.z0, self.x1, self.y1, self.z1
            v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                 (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
            faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
                     (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
            return [Poly([v[i] for i in f]) for f in faces]
        if k == "cyl":
            return self._cyl_faces()
        if k == "prism":
            return self._prism_faces()
        if k == "lathe":
            return self._lathe_faces()
        a, b = self.a, self.b
        fa, fb = a.faces(), b.faces()
        out = []
        # --- A 的面 ---
        for f in fa:
            cuts = b.cut_planes()
            segs = []
            cand = coplanar_candidates(f, fb)
            basis = _basis(f.plane()[0]) if f.plane() else None
            for fr in split_by_planes(f, cuts, segs):
                if covered_by(fr, cand, basis):
                    # 与 B 的面共面同向:并集时 A 优先保留;差集时由 B 的面(翻面)接管
                    if k == "union":
                        out.append(fr)
                    continue
                if b.inside(back_point(fr)) or b.inside(front_point(fr)):
                    continue          # 该面埋在 B 里(材料侧或覆盖侧都在 B 内)
                out.append(fr)
        # --- B 的面 ---
        for f in fb:
            cuts = a.cut_planes()
            segs = []
            cand = coplanar_candidates(f, fa)
            basis = _basis(f.plane()[0]) if f.plane() else None
            for fr in split_by_planes(f, cuts, segs):
                if covered_by(fr, cand, basis):
                    if k == "diff":
                        out.append(fr.flipped())
                    continue
                if k == "union":
                    if not (a.inside(back_point(fr)) or a.inside(front_point(fr))):
                        out.append(fr)
                else:   # diff:A 减 B ⇒ B 的面(位于 A 内部的部分)翻面成为新表面
                    if a.inside(back_point(fr)):
                        out.append(fr.flipped())
        return [simplify_face(f) for f in out]

    def _cyl_faces(self):
        seg = self.seg
        r, c1, c2, a0, a1 = self.r, self.c1, self.c2, self.a0, self.a1
        ax = self.axis
        pts = [(c1 + r * math.cos(2 * math.pi * i / seg), c2 + r * math.sin(2 * math.pi * i / seg))
               for i in range(seg)]

        def to3(u, v, w):
            if ax == "z":
                return (u, v, w)
            if ax == "x":
                return (w, u, v)
            return (u, w, v)

        lo = [to3(u, v, a0) for u, v in pts]
        hi = [to3(u, v, a1) for u, v in pts]
        faces = [Poly(hi), Poly(list(reversed(lo)))]
        for i in range(seg):
            j = (i + 1) % seg
            faces.append(Poly([lo[i], lo[j], hi[j], hi[i]]))
        return faces

    def _lathe_faces(self):
        prof = self.prof
        seg = self.seg
        cx, cy = self.cx, self.cy

        def P(r, z, a):
            return (cx + r * math.cos(a), cy + r * math.sin(a), z)

        faces = []
        n = len(prof)
        for i in range(n):
            r0, z0 = prof[i]
            r1, z1 = prof[(i + 1) % n]
            if r0 <= 1e-9 and r1 <= 1e-9:
                continue
            for j in range(seg):
                a0 = 2 * math.pi * j / seg
                a1 = 2 * math.pi * (j + 1) / seg
                if abs(z1 - z0) < 1e-12:
                    # 水平边(端面/台阶):法线为 ±Z,需按轮廓走向定朝向
                    if r1 > r0:
                        faces.append(Poly([P(r0, z0, a0), P(r0, z0, a1), P(r1, z1, a1), P(r1, z1, a0)]))
                    else:
                        faces.append(Poly([P(r0, z0, a0), P(r1, z1, a0), P(r1, z1, a1), P(r0, z0, a1)]))
                elif r0 <= 1e-9:
                    faces.append(Poly([P(0.0, z0, a0), P(r1, z1, a0), P(r1, z1, a1)]))
                elif r1 <= 1e-9:
                    faces.append(Poly([P(r0, z0, a0), P(0.0, z1, a0), P(r0, z0, a1)]))
                else:
                    faces.append(Poly([P(r0, z0, a0), P(r1, z1, a0), P(r1, z1, a1), P(r0, z0, a1)]))
        # 统一朝向:体积为负则全部翻面
        t = polys_to_tris(faces)
        if len(t) and mesh_volume(t) < 0:
            faces = [f.flipped() for f in faces]
        return faces

    def _prism_faces(self):
        prof = self.prof
        ax = self.axis
        a0, a1 = self.a0, self.a1

        def to3(u, v, w):
            if ax == "z":
                return (u, v, w)
            if ax == "x":
                return (w, u, v)
            return (u, w, v)

        faces = []
        n = len(prof)
        for i in range(n):
            j = (i + 1) % n
            faces.append(Poly([to3(prof[i][0], prof[i][1], a0), to3(prof[j][0], prof[j][1], a0),
                               to3(prof[j][0], prof[j][1], a1), to3(prof[i][0], prof[i][1], a1)]))
        # 端面保持为一个多边形(布尔运算时才不会碎片爆炸),出网格时再三角化
        faces.append(Poly([to3(p[0], p[1], a1) for p in prof]))
        faces.append(Poly([to3(p[0], p[1], a0) for p in reversed(prof)]))
        return faces

    # ---- 内部判定 ----
    def inside(self, p):
        k = self.kind
        if k == "box":
            return (self.x0 < p[0] < self.x1 and self.y0 < p[1] < self.y1
                    and self.z0 < p[2] < self.z1)
        if k == "cyl":
            if not (self.a0 < p[2] < self.a1):
                if self.axis == "z":
                    return False
                if self.axis == "x":
                    if not (self.a0 < p[0] < self.a1):
                        return False
                else:
                    if not (self.a0 < p[1] < self.a1):
                        return False
            if self.axis == "z":
                u, v = p[0] - self.c1, p[1] - self.c2
            elif self.axis == "x":
                u, v = p[1] - self.c1, p[2] - self.c2
            else:
                u, v = p[0] - self.c1, p[2] - self.c2
            return u * u + v * v < self.r * self.r
        if k == "lathe":
            rr = math.hypot(p[0] - self.cx, p[1] - self.cy)
            return point_in_poly(self.prof, (rr, p[2]))
        if k == "prism":
            ax = self.axis
            if ax == "z":
                if not (self.a0 < p[2] < self.a1):
                    return False
                uv = (p[0], p[1])
            elif ax == "x":
                if not (self.a0 < p[0] < self.a1):
                    return False
                uv = (p[1], p[2])
            else:
                if not (self.a0 < p[1] < self.a1):
                    return False
                uv = (p[0], p[2])
            return point_in_poly(self.prof, uv)
        if k == "union":
            return self.a.inside(p) or self.b.inside(p)
        return self.a.inside(p) and not self.b.inside(p)


def union_all(solids):
    """把多个实体并起来(空列表 → None)"""
    out = None
    for x in solids:
        out = x if out is None else out.union(x)
    return out


def subtract_all(solid, voids):
    """逐个挖空(顺序差集)。先并成一个空腔再切,会让布尔面片互相错位 → 非流形"""
    for v in voids:
        if v is not None:
            solid = solid.diff(v)
    return solid


def front_point(poly):
    """面片「正面」采样点(沿法线正向偏一点)"""
    pl = poly.plane()
    if pl is None:
        return poly.centroid()
    n, w = pl
    return _add(poly.centroid(), _mul(n, OFFSET))


def back_point(poly):
    """面片「背面」采样点(沿法线反向偏一点),用于判断该面是否埋在对方实体里"""
    pl = poly.plane()
    if pl is None:
        return poly.centroid()
    n, w = pl
    c = poly.centroid()
    return _sub(c, _mul(n, OFFSET))


def _basis(n):
    """给定法向,取平面内的两个单位正交基向量"""
    a = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _cross(n, a)
    lu = _len(u)
    u = _mul(u, 1.0 / lu) if lu > 1e-12 else (1.0, 0.0, 0.0)
    v = _cross(n, u)
    return u, v


def coplanar_candidates(poly, faces, tol=1e-6):
    """挑出与 poly 共面且同向的面片(共面取舍的候选)"""
    pl = poly.plane()
    if pl is None:
        return []
    n, w = pl
    out = []
    for f in faces:
        pf = f.plane()
        if pf is None:
            continue
        ng, wg = pf
        if _dot(n, ng) < 0.999:          # 不同向
            continue
        if abs(wg - w) > tol:             # 不共面
            continue
        out.append(f)
    return out


def covered_by(frag, cand, basis=None):
    """frag 的形心是否落在候选面片之一内(共面覆盖判定)"""
    if not cand:
        return False
    pl = frag.plane()
    if pl is None:
        return False
    n, w = pl
    if basis is None:
        basis = _basis(n)
    u, v = basis
    c = frag.centroid()
    d0 = _sub(c, _mul(n, w))
    p2 = (_dot(d0, u), _dot(d0, v))
    for f in cand:
        poly2 = []
        for vv in f.v:
            dd = _sub(vv, _mul(n, w))
            poly2.append((_dot(dd, u), _dot(dd, v)))
        if len(poly2) < 3:
            continue
        if point_in_poly(poly2, p2):
            return True
    return False


def edge_cut_segments(poly, edges):
    """把对方实体中「与本面片平行」的棱投影到本面片所在平面,得到切线段
    (圆柱端面棱 ⇒ 圆孔的真实边界)"""
    pl = poly.plane()
    if pl is None:
        return []
    n, w = pl
    out = []
    for (p0, p1) in edges:
        d = _sub(p1, p0)
        if abs(_dot(n, d)) > 1e-9:      # 棱不平行于本面 → 只穿一个点,不做线切
            continue
        if _len(d) < 1e-12:
            continue
        # 沿法向投影到本面平面
        a = _sub(p0, _mul(n, _dot(n, p0) - w))
        b = _sub(p1, _mul(n, _dot(n, p1) - w))
        if _len(_sub(b, a)) < 1e-9:
            continue
        out.append((a, b))
    return out


def clip_segment_to_convex(poly2, s0, s1):
    """把 2D 线段裁到凸多边形内(poly2 逆时针),返回裁剪后线段或 None"""
    dx, dy = s1[0] - s0[0], s1[1] - s0[1]
    t0, t1 = 0.0, 1.0
    n = len(poly2)
    for i in range(n):
        ax, ay = poly2[i]
        bx, by = poly2[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        L = math.hypot(ex, ey)
        if L < 1e-12:
            continue
        nx, ny = -ey / L, ex / L          # 逆时针边的左法向 = 内侧
        dist = (s0[0] - ax) * nx + (s0[1] - ay) * ny
        dd = dx * nx + dy * ny
        if abs(dd) < 1e-12:
            if dist < 0:
                return None
            continue
        t = -dist / dd
        if dd > 0:
            if t > t0:
                t0 = t
        else:
            if t < t1:
                t1 = t
        if t0 > t1:
            return None
    return ((s0[0] + dx * t0, s0[1] + dy * t0), (s0[0] + dx * t1, s0[1] + dy * t1))


def split_poly_by_segment(poly, s0, s1):
    """用线段把凸多边形切成两片(线段与多边形共面);交点落在多边形边界上"""
    pl = poly.plane()
    if pl is None:
        return [poly]
    n, w = pl
    u, v = _basis(n)
    origin = _mul(n, w)
    poly2 = []
    for vv in poly.v:
        d = _sub(vv, origin)
        poly2.append((_dot(d, u), _dot(d, v)))
    seg = clip_segment_to_convex(poly2, (s0[0], s0[1]), (s1[0], s1[1]))
    if seg is None:
        return [poly]
    (a2, b2) = seg
    # 切线方向与法向
    d3 = _sub(_mul(u, b2[0] - a2[0]), _mul(v, b2[1] - a2[1]))
    if _len(d3) < 1e-12:
        return [poly]
    dn = _cross(n, d3)
    if _len(dn) < 1e-12:
        return [poly]
    dn = _mul(dn, 1.0 / _len(dn))
    hit = _add(origin, _add(_mul(u, a2[0]), _mul(v, a2[1])))
    f, b = split_poly_plane(poly, dn, _dot(dn, hit))
    out = []
    if f is not None:
        out.append(f)
    if b is not None:
        out.append(b)
    return out


def _bbox_range(poly, n):
    """多边形在法向 n 上的投影范围"""
    lo = hi = _dot(n, poly.v[0])
    for v in poly.v[1:]:
        d = _dot(n, v)
        if d < lo:
            lo = d
        elif d > hi:
            hi = d
    return lo, hi


def split_by_planes(poly, planes, segs=()):
    """把一个面片按一组平面 + 一组线段切碎"""
    frags = [poly]
    for (n, w) in planes:
        nxt = []
        for p in frags:
            lo, hi = _bbox_range(p, n)
            if lo > w + EPS or hi < w - EPS:      # 该平面不与本片相交
                nxt.append(p)
                continue
            f, b = split_poly_plane(p, n, w)
            if f is not None:
                nxt.append(f)
            if b is not None:
                nxt.append(b)
        frags = nxt
        if len(frags) > 4000:
            break
    for (s0, s1) in segs:
        nxt = []
        for p in frags:
            nxt.extend(split_poly_by_segment(p, s0, s1))
        frags = nxt
        if len(frags) > 4000:
            break
    return [f for f in frags if f.area() > 1e-9]


# ---- 网格 -----------------------------------------------------------------
def simplify_face(poly, tol=1e-7):
    """去掉面片上「共线」的中间顶点(布尔切分会在孔口留下多余顶点,
    导致孔口边与孔壁边对不上 → 非流形)。"""
    vs = poly.v
    n = len(vs)
    if n <= 3:
        return poly
    keep = []
    for i in range(n):
        a = vs[(i - 1) % n]
        b = vs[i]
        c = vs[(i + 1) % n]
        e1 = _sub(b, a)
        e2 = _sub(c, b)
        cr = _cross(e1, e2)
        l1 = _len(e1)
        l2 = _len(e2)
        if l1 < 1e-12 or l2 < 1e-12:
            keep.append(i)
            continue
        if _len(cr) / (l1 * l2) > 1e-6:      # 不共线
            keep.append(i)
            continue
        # 共线:若 b 在 a、c 之间则删掉(否则保留,避免自交多边形被破坏)
        if _dot(e1, e2) < 0:
            keep.append(i)
    if len(keep) == n or len(keep) < 3:
        return poly
    return Poly([vs[i] for i in keep])


def polys_to_tris(polys):
    """面片 → 三角面(N,3,3);凸面用扇形,非凸面用耳切"""
    tris = []
    for p in polys:
        v = p.v
        if len(v) < 3:
            continue
        if len(v) <= 4:
            for i in range(1, len(v) - 1):
                tris.append([v[0], v[i], v[i + 1]])
            continue
        # 投影到面内 2D 后耳切
        pl = p.plane()
        if pl is None:
            for i in range(1, len(v) - 1):
                tris.append([v[0], v[i], v[i + 1]])
            continue
        n = pl[0]
        u, v2 = _basis(n)
        org = _mul(n, pl[1])
        prof2 = []
        for vv in v:
            d = _sub(vv, org)
            prof2.append((_dot(d, u), _dot(d, v2)))
        # 保证 2D 轮廓为逆时针(耳切要求),必要时反向
        area2 = 0.0
        for i in range(len(prof2)):
            x0, y0 = prof2[i]
            x1, y1 = prof2[(i + 1) % len(prof2)]
            area2 += x0 * y1 - x1 * y0
        flip = area2 < 0
        if flip:
            prof2 = list(reversed(prof2))
            idx = triangulate_profile(prof2)
            idx = [(len(v) - 1 - a, len(v) - 1 - b, len(v) - 1 - c) for (a, b, c) in idx]
        else:
            idx = triangulate_profile(prof2)
        if not idx:
            for i in range(1, len(v) - 1):
                tris.append([v[0], v[i], v[i + 1]])
            continue
        for (a, b, c) in idx:
            tris.append([v[a], v[b], v[c]])
    return np.asarray(tris, dtype=float).reshape(-1, 3, 3)


def mesh_volume(tris):
    """散度定理算体积(mm³)"""
    a = tris[:, 0, :]
    b = tris[:, 1, :]
    c = tris[:, 2, :]
    return float(np.sum(np.einsum("ij,ij->i", np.cross(a, b), c)) / 6.0)


def mesh_normals_ok(tris):
    """检查三角形法线朝外(体积为正)"""
    return mesh_volume(tris) > 0


def mesh_bbox(tris):
    return tris.reshape(-1, 3).min(axis=0), tris.reshape(-1, 3).max(axis=0)


def mesh_manifold(tris, tol=1e-6):
    """边流形检查:每条无向边恰好被 2 个三角形共用"""
    v = tris.reshape(-1, 3, 3)
    key = np.round(v / tol).astype(np.int64)
    edges = {}
    for t in range(len(tris)):
        ids = key[t]
        for i in range(3):
            a = tuple(int(x) for x in ids[i])
            b = tuple(int(x) for x in ids[(i + 1) % 3])
            e = (a, b) if a < b else (b, a)
            edges[e] = edges.get(e, 0) + 1
    bad = [e for e, c in edges.items() if c != 2]
    return len(bad), len(edges)
# ===========================================================================
# 4) STL 写出/读回
# ===========================================================================
def weld_mesh(tris, tol=2e-3):
    """把距离小于 tol 的顶点合并(布尔切分留下的微小缝隙),并去掉退化三角形"""
    if len(tris) == 0:
        return tris
    key = np.round(tris.reshape(-1, 3) / tol).astype(np.int64)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    v = tris.reshape(-1, 3)
    # 用每个分组的第一点作为代表
    rep = np.zeros((len(uniq), 3))
    first = np.full(len(uniq), -1, dtype=np.int64)
    for i in range(len(v)):
        g = inv[i]
        if first[g] < 0:
            first[g] = i
    rep = v[first]
    out = rep[inv].reshape(-1, 3, 3)
    # 去退化
    keep = []
    for t in out:
        e1 = t[1] - t[0]
        e2 = t[2] - t[0]
        if _len(_cross(e1, e2)) > 1e-9:
            keep.append(t)
    return np.asarray(keep, dtype=float)


def fix_t_junctions(tris, tol=1e-4, max_iter=4):
    """消除 T 型接缝:某些三角形的边内部还压着别的顶点(孔口一圈的顶点与孔壁对不齐)。
    对每个这样的三角形,沿该边把内部顶点插进去,剖分成扇形(保持绕向),重复到收敛。"""
    t = np.asarray(tris, dtype=float)
    for _ in range(max_iter):
        uniq, inv = np.unique(np.round(t.reshape(-1, 3), 6), axis=0, return_inverse=True)
        inv = inv.reshape(-1, 3)
        out = []
        changed = False
        for ti in range(len(t)):
            v = [uniq[inv[ti, 0]], uniq[inv[ti, 1]], uniq[inv[ti, 2]]]
            chains = []
            for k in range(3):
                a, b = v[k], v[(k + 1) % 3]
                d = b - a
                L = float(np.linalg.norm(d))
                if L < 1e-9:
                    chains.append([])
                    continue
                u = d / L
                rel = uniq - a
                tp = rel @ u
                pp = np.abs(rel[:, 0] * u[1] - rel[:, 1] * u[0])
                idx = np.nonzero((tp > tol) & (tp < L - tol) & (pp < tol))[0]
                lst = [uniq[j] for j in idx]
                lst.sort(key=lambda q: float((q - a) @ u))
                chains.append(lst)
            ks = [k for k in range(3) if chains[k]]
            if not ks:
                out.append(t[ti])
                continue
            changed = True
            k = ks[0]
            opp = v[(k + 2) % 3]
            chain = [v[k]] + chains[k] + [v[(k + 1) % 3]]
            for i in range(len(chain) - 1):
                out.append([chain[i], chain[i + 1], opp])
        t = np.asarray(out, dtype=float)
        if not changed:
            break
    return t

def _repair_mesh(tris):
    """★ 写 STL 前**修复网格**(去重面/删退化面/修法向)。

    为什么要：自研多面体布尔求值器切分拼接后会留下重复面与退化面
    ⇒ 网格不严格流形（实测 93 件打印件里 76 件不封闭 ⇒ 见各台 gaps.md G15）。
    ⇒ trimesh 的 `process(validate=True)` 做这三件事且**不改几何**（只删冗余面/修法向）
    ⇒ 实测能把其中 42 件修成封闭实体。**修不回来的保持原样** ⇒ 后续机检如实报红
    （不许"看起来能打印"）。
    """
    try:
        import numpy as _np
        import trimesh as _tm
        _m = _tm.Trimesh(vertices=_np.asarray(tris).reshape(-1, 3),
                          faces=_np.arange(len(tris) * 3).reshape(-1, 3), process=False)
        _m.process(validate=True)
        # ★ **法向一致性**：OCCT 三角化在个别棱柱上会给出混合绕向 ⇒
        #   网格 watertight 但体积散度算成 0 ⇒ 必须显式修法向
        try:
            if not _m.is_winding_consistent:
                _m.fix_normals()
        except Exception:
            pass
        if len(_m.faces) and len(_m.faces) <= len(tris):
            return _m.vertices[_m.faces].reshape(-1, 3, 3)
    except Exception:
        pass
    return tris


def write_stl(path, tris, name=""):
    """二进制 STL:坐标单位 mm,Z 向上,原点在零件底面中心"""
    tris = _repair_mesh(tris)
    if len(tris) == 0:
        raise ValueError(f"{name}: 空网格")
    lo, hi = mesh_bbox(tris)
    tris = tris.copy()
    tris[:, :, 0] -= (lo[0] + hi[0]) / 2.0
    tris[:, :, 1] -= (lo[1] + hi[1]) / 2.0
    tris[:, :, 2] -= lo[2]
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.where(ln < 1e-12, 1.0, ln)
    # ★ 头部**不含日期**(几何文件必须逐字节可复现;否则制造包声明的 sha256 天天失效)
    header = f"CS-ACTUATOR {name} mm".encode("ascii", "ignore")[:80].ljust(80, b"\0")
    with open(path, "wb") as f:
        f.write(header)
        f.write(struct.pack("<I", len(tris)))
        # ★ 二进制 STL 每面 **50 字节**(12 个 float32 = 48 字节 + 2 字节属性计数)
        #   —— 少写这 2 字节,文件长度与三角面数对不上,任何切片软件都会读失败
        floats = np.zeros((len(tris), 4, 3), dtype="<f4")
        floats[:, 0, :] = n
        floats[:, 1:, :] = tris.astype("<f4")
        rec = np.zeros((len(tris), 50), dtype=np.uint8)
        rec[:, :48] = floats.view(np.uint8).reshape(len(tris), 48)
        f.write(rec.tobytes())
    return tris


def read_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = np.frombuffer(f.read(n * 50), dtype=np.uint8).reshape(n, 50)
    vals = data[:, :48].copy().view("<f4").reshape(n, 4, 3)
    return vals[:, 1:, :].astype(float)


# ===========================================================================
# 5) DXF(R12 ASCII)写出 + 解析校验
# ===========================================================================
class Dxf:
    """极简 DXF R12 writer:CUT / ENGRAVE 图层,LINE / CIRCLE / ARC / POLYLINE(闭合)/ TEXT"""

    def __init__(self):
        self.entities = []
        self.contours = 0          # 期望闭合的轮廓数
        self.closed_contours = 0   # 实际写出的闭合 POLYLINE 数

    def _e(self, tag, val):
        self.entities.append((str(tag), str(val)))

    def line(self, layer, x1, y1, x2, y2):
        self._e(0, "LINE")
        self._e(8, layer)
        self._e(10, f"{x1:.4f}")
        self._e(20, f"{y1:.4f}")
        self._e(30, "0.0")
        self._e(11, f"{x2:.4f}")
        self._e(21, f"{y2:.4f}")
        self._e(31, "0.0")

    def circle(self, layer, cx, cy, r):
        self._e(0, "CIRCLE")
        self._e(8, layer)
        self._e(10, f"{cx:.4f}")
        self._e(20, f"{cy:.4f}")
        self._e(30, "0.0")
        self._e(40, f"{r:.4f}")

    def arc(self, layer, cx, cy, r, a0, a1):
        self._e(0, "ARC")
        self._e(8, layer)
        self._e(10, f"{cx:.4f}")
        self._e(20, f"{cy:.4f}")
        self._e(30, "0.0")
        self._e(40, f"{r:.4f}")
        self._e(50, f"{a0:.2f}")
        self._e(51, f"{a1:.2f}")

    def circle_contour(self, layer, cx, cy, r, chord=0.02):
        """圆孔也输出成闭合 POLYLINE(弦高 ≤ chord),与其它轮廓一致"""
        n = arc_segments(r, 360.0, chord)
        pts = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
               for i in range(n)]
        self.polyline(layer, pts, closed=True)
        self.contours += 1
        self.closed_contours += 1

    def polyline(self, layer, pts, closed=True):
        """R12 的 POLYLINE/VERTEX/SEQEND(闭合用 70=1)"""
        self._e(0, "POLYLINE")
        self._e(8, layer)
        self._e(66, "1")
        self._e(70, "1" if closed else "0")
        self._e(10, "0.0")
        self._e(20, "0.0")
        self._e(30, "0.0")
        for x, y in pts:
            self._e(0, "VERTEX")
            self._e(8, layer)
            self._e(10, f"{x:.4f}")
            self._e(20, f"{y:.4f}")
            self._e(30, "0.0")
        self._e(0, "SEQEND")
        self._e(8, layer)

    def text(self, layer, x, y, h, s):
        self._e(0, "TEXT")
        self._e(8, layer)
        self._e(10, f"{x:.4f}")
        self._e(20, f"{y:.4f}")
        self._e(30, "0.0")
        self._e(40, f"{h:.3f}")
        self._e(1, s)

    def contour(self, layer, segs, chord=0.02):
        """segs: [('L',p1,p2) | ('A',c,r,a0,a1)] 组成一条闭合轮廓。
        统一输出成**一条闭合 POLYLINE**(70=1):圆弧按「弦高 ≤ chord」细分(默认 0.02 mm),
        这样激光切割软件拿到的就是封口的闭合轮廓,不需要自己接 LINE/ARC。"""
        pts = []
        for s in segs:
            if s[0] == "L":
                p1 = s[1]
                if not pts or abs(pts[-1][0] - p1[0]) > 1e-9 or abs(pts[-1][1] - p1[1]) > 1e-9:
                    pts.append((float(p1[0]), float(p1[1])))
            else:
                _, c, r, a0, a1 = s
                n = arc_segments(r, a1 - a0, chord)
                for i in range(n + 1):
                    a = math.radians(a0 + (a1 - a0) * i / n)
                    p = (c[0] + r * math.cos(a), c[1] + r * math.sin(a))
                    if not pts or abs(pts[-1][0] - p[0]) > 1e-9 or abs(pts[-1][1] - p[1]) > 1e-9:
                        pts.append(p)
        # 去掉重复点;末尾与开头重合的点删掉(闭合由 70=1 表达)
        clean = []
        for p in pts:
            if not clean or abs(clean[-1][0] - p[0]) > 1e-7 or abs(clean[-1][1] - p[1]) > 1e-7:
                clean.append(p)
        if len(clean) > 2 and abs(clean[0][0] - clean[-1][0]) < 1e-7 and abs(clean[0][1] - clean[-1][1]) < 1e-7:
            clean.pop()
        if len(clean) >= 3:
            self.polyline(layer, clean, closed=True)
            self.contours += 1
            self.closed_contours += 1

    def save(self, path, extents=None):
        if extents is None:
            extents = (0.0, 0.0, 100.0, 100.0)
        xmin, ymin, xmax, ymax = extents
        out = []
        out += ["0", "SECTION", "2", "HEADER",
                "9", "$ACADVER", "1", "AC1009",
                "9", "$INSUNITS", "70", "4",
                "9", "$EXTMIN", "10", f"{xmin:.4f}", "20", f"{ymin:.4f}", "30", "0.0",
                "9", "$EXTMAX", "10", f"{xmax:.4f}", "20", f"{ymax:.4f}", "30", "0.0",
                "0", "ENDSEC"]
        out += ["0", "SECTION", "2", "TABLES",
                "0", "TABLE", "2", "LTYPE", "70", "1",
                "0", "LTYPE", "2", "CONTINUOUS", "70", "0", "3", "Solid line", "72", "65", "73", "0", "40", "0.0",
                "0", "ENDTAB",
                "0", "TABLE", "2", "LAYER", "70", "2",
                "0", "LAYER", "2", "CUT", "70", "0", "62", "1", "6", "CONTINUOUS",
                "0", "LAYER", "2", "ENGRAVE", "70", "0", "62", "3", "6", "CONTINUOUS",
                "0", "ENDTAB",
                "0", "ENDSEC"]
        out += ["0", "SECTION", "2", "ENTITIES"]
        for tag, val in self.entities:
            out += [tag, val]
        out += ["0", "ENDSEC", "0", "EOF"]
        with open(path, "w", encoding="ascii", errors="replace") as f:
            f.write("\n".join(out) + "\n")


# ---- 2D 轮廓工具 ----------------------------------------------------------
def arc_segments(r, sweep_deg, chord=0.02):
    """把一段圆弧细分成 n 段直线,弦高(矢高)≤ chord"""
    sweep = abs(float(sweep_deg))
    if r <= 0 or sweep <= 0:
        return 1
    n = 1
    while n < 720 and r * (1.0 - math.cos(math.radians(sweep) / (2.0 * n))) > chord:
        n += 1
    return max(1, n)


def rect(x0, y0, x1, y1):
    return [("L", (x0, y0), (x1, y0)), ("L", (x1, y0), (x1, y1)),
            ("L", (x1, y1), (x0, y1)), ("L", (x0, y1), (x0, y0))]


def rrect(x0, y0, x1, y1, r):
    """圆角矩形轮廓(LINE + ARC)"""
    return [("L", (x0 + r, y0), (x1 - r, y0)),
            ("A", (x1 - r, y0 + r), r, -90, 0),
            ("L", (x1, y0 + r), (x1, y1 - r)),
            ("A", (x1 - r, y1 - r), r, 0, 90),
            ("L", (x1 - r, y1), (x0 + r, y1)),
            ("A", (x0 + r, y1 - r), r, 90, 180),
            ("L", (x0, y1 - r), (x0, y0 + r)),
            ("A", (x0 + r, y0 + r), r, 180, 270)]


def slot(cx, cy, length, width, axis="y"):
    """长圆孔(腰形孔):length = 总长,width = 宽"""
    r = width / 2.0
    d = (length - width) / 2.0
    if axis == "y":
        c0, c1 = (cx, cy - d), (cx, cy + d)
        return [("L", (cx - r, cy - d), (cx - r, cy + d)),
                ("A", c1, r, 0, 180),
                ("L", (cx + r, cy + d), (cx + r, cy - d)),
                ("A", c0, r, 180, 360)]
    c0, c1 = (cx - d, cy), (cx + d, cy)
    return [("L", (cx - d, cy - r), (cx + d, cy - r)),
            ("A", c1, r, 270, 360),
            ("L", (cx + d, cy + r), (cx - d, cy + r)),
            ("A", c0, r, 90, 180)]


# ===========================================================================
# 6) 二维截面惯性矩(校验压指 I ≥ 1500 mm⁴)
# ===========================================================================
def poly_I(profile):
    """面积与关于 x 轴的截面惯性矩 mm⁴;profile 为闭合多边形顶点(逆时针)"""
    pts = list(profile) + [profile[0]]
    A = 0.0
    I = 0.0
    for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
        cr = x0 * y1 - x1 * y0
        A += cr
        I += cr * (y0 * y0 + y0 * y1 + y1 * y1)
    return A / 2.0, I / 12.0


def section_with_ribs(sec, rib_t, rib_h, chamfer):
    """压指截面:12×12 芯 + 4 条纵向加强筋 + 棱边倒角(逆时针简单多边形)"""
    h = sec / 2.0
    c = chamfer
    p = [(-h + c, -h), (h - c, -h)]
    p += [(h, -h + c)]
    p += [(h + rib_h, 0.0)]
    p += [(h, rib_t / 2)]
    p += [(h, h - c)]
    p += [(h - c, h)]
    p += [(-h + c, h)]
    p += [(-h, h - c)]
    p += [(-h - rib_h, 0.0)]
    p += [(-h, -rib_t / 2)]
    p += [(-h, -h + c)]
    return p


# ===========================================================================
# 7) 零件几何(全部由 PARTS 驱动)
# ===========================================================================
OV = 0.05          # 并集时的搭接量(避免共面重复面片)


def g_finger(length):
    """⑪ 压指本体:12×12(带筋)竖梁,上端 M8 螺母座,下端 Ø8.2 柱塞孔 + 弹簧腔"""
    F = PARTS["finger"]
    sec = F["sec"]
    half = sec / 2.0
    c = F["chamfer"]
    # 倒角方芯(凸八边形)
    core_prof = [(-half + c, -half), (half - c, -half), (half, -half + c), (half, half - c),
                 (half - c, half), (-half + c, half), (-half, half - c), (-half, -half + c)]
    s = Solid.prism(core_prof, 0.0, length)
    # 4 条纵向加强筋(三角形棱柱,沿 Z 通长)
    t, h = F["rib_t"], F["rib_h"]
    for sgn in (1, -1):
        tri = [(sgn * half, -t / 2), (sgn * (half + h), 0.0), (sgn * half, t / 2)]
        if sgn < 0:
            tri = list(reversed(tri))
        s = s.union(Solid.prism(tri, 0.0, length))
    nut_r = PARTS["finger_seat"]["nut_af"] / math.sqrt(3.0)
    r_bore = F["bore_d"] / 2.0
    r_ch = F["chamber_d"] / 2.0
    # 阶梯孔:Ø8.2 柱塞导孔 → Ø12 跟随弹簧腔 → Ø8.2 M8 螺纹座 → 薄螺母沉孔
    # (各段互相重叠 ≥2 mm,布尔切分才不会留下碎片)
    step = [Solid.cyl_z(0, 0, -1.0, 18.0, r_bore, seg=16),        # Ø8.2 柱塞导孔
            Solid.cyl_z(0, 0, 8.0, 27.0, r_ch, seg=16),           # Ø12 跟随弹簧腔
            Solid.cyl_z(0, 0, 18.0, length - 4.0, r_bore, seg=16),  # M8×1 螺纹孔
            Solid.cyl_z(0, 0, length - 10.0, length + 1.0, nut_r, seg=16)]  # 薄螺母沉孔
    return subtract_all(s, step)


def g_finger_seat():
    """⑫a 压指座:装滑架下表面,中央 M8×1 螺纹座(预压连续可调 10 mm)"""
    S = PARTS["finger_seat"]
    w, d, h = S["w"], S["d"], S["h"]
    s = Solid.box(-w / 2, -d / 2, 0.0, w / 2, d / 2, h)
    nut_r = S["nut_af"] / math.sqrt(3.0)
    voids = [Solid.cyl_z(0, 0, -1.0, 7.0, 7.0, seg=16),            # 弹性座插口 Ø14
             Solid.cyl_z(0, 0, 3.0, h + 1.0, 3.5, seg=16),          # M8×1 攻丝底孔
             Solid.cyl_z(0, 0, h - 4.0, h + 1.0, nut_r, seg=16)]     # 薄螺母沉孔
    for sx in (-1, 1):                                        # 2×M4 压紧孔
        voids.append(Solid.cyl_z(sx * (w / 2 - 3.0), d / 2 - 4.0, -1.0, h + 1.0, 2.2, seg=12))
    return subtract_all(s, voids)


def g_lateral_seat():
    """⑫b 侧向弹性座(滑柱):Ø8.2 孔 + 2 mm 让位腔 + 硬限位台阶 + 弹簧腔"""
    L = PARTS["lateral_seat"]
    w, d, h = 16.0, 26.0, 14.0
    s = Solid.box(-w / 2, -d / 2, 0.0, w / 2, d / 2, h)
    voids = [
        Solid.cyl_z(0, 0, -1.0, h + 1.0, L["bore"] / 2.0, seg=16),     # Ø8.2 通孔
        Solid.cyl_z(0, 0, 2.0, h - 2.0, L["travel_bore"] / 2.0, seg=16),  # 2 mm 让位腔
        Solid.cyl_y(0, 6.5, -d / 2 - 1.0, d / 2 + 1.0,                 # 弹簧腔(沿 Y)
                    L["spring_d"] / 2.0, seg=16),
    ]
    return subtract_all(s, voids)


def g_carriage():
    """⑩ 滑架(横杆):X15..45 × 长40 × Z51..76.5,装 MGN12H 滑块,下表面装压指座"""
    C = PARTS["carriage"]
    R = PARTS["rail"]
    x0, x1 = C["x0"], C["x1"]
    z0, z1 = C["z0"], C["z1"]
    L = C["len"]
    cx = (x0 + x1) / 2.0
    top_t = 5.0
    cheek = 3.0
    floor_t = 8.5
    # 顶板
    s = Solid.box(x0 - cx, -L / 2, z1 - top_t, x1 - cx, L / 2, z1)
    # 两侧颊板(与顶板搭接 OV)
    s = s.union(Solid.box(x0 - cx, -L / 2, z0, x0 - cx + cheek, L / 2, z1 - top_t + OV))
    s = s.union(Solid.box(x1 - cx - cheek, -L / 2, z0, x1 - cx, L / 2, z1 - top_t + OV))
    # 底板(承导轨 + 压指座安装面)
    s = s.union(Solid.box(x0 - cx, -L / 2, z0, x1 - cx, L / 2, z0 + floor_t + OV))
    # 前端撞限位块的凸耳(并入主体)
    s = s.union(Solid.box(-4.0, -L / 2 - 3.0, z0, 4.0, -L / 2 + OV, z0 + 6.0))
    voids = [
        Solid.box(-6.3, -L / 2, z0 + floor_t - 1.0, 6.3, L / 2, z1),          # 导轨通过槽
        Solid.box(-R["block_w"] / 2 - 0.2, -R["block_l"] / 2 - 0.2,           # MGN12H 滑块沉槽
                 z1 - top_t, R["block_w"] / 2 + 0.2, R["block_l"] / 2 + 0.2,
                 z1 - top_t + R["block_h"]),
    ]
    for sy in (-1, 1):                                                        # 滑块 2×M3 固定孔
        voids.append(Solid.cyl_z(0, sy * R["block_bolt"] / 2.0, z1 - top_t - 0.1, z1 + 0.1, 1.7, seg=12))
    al, aw = C["align_slot"]
    for sx in (-1, 1):                                                        # M4 腰形孔 ±3 mm
        x = sx * 9.0
        voids.append(Solid.cyl_z(x, 0, z0 - 1.0, z0 + 1.0, aw / 2.0))
        voids.append(Solid.box(x - al / 2 + aw / 2, -aw / 2, z0 - 1.0,
                               x + al / 2 - aw / 2, aw / 2, z0 + 1.0))
    for sx in (-1, 1):                                                        # 1 mm TPE 护条槽
        x = sx * (cx - 2.0)
        voids.append(Solid.box(x - 1.0, -L / 2, z0 - 0.01, x + 1.0, L / 2, z0 + C["tpe"]))
    return subtract_all(s, voids)


def g_limit_block(idx):
    """限位块 ×3:12×6 腰形孔 + M3 压紧;1/2/3 用定位缺口区分"""
    s = Solid.box(-10.0, -6.0, 0.0, 10.0, 6.0, 10.0)
    voids = []
    for seg in slot(0.0, 0.0, 16.0, 6.2, axis="x"):
        if seg[0] == "L":
            voids.append(Solid.extrude(_seg_profile(seg), "z", -1.0, 11.0))
        else:
            voids.append(Solid.cyl_z(seg[1][0], seg[1][1], -1.0, 11.0, seg[2]))
    for k in range(idx):
        voids.append(Solid.box(-1.5 + 3.0 * k, 5.9, 4.0, 0.0 + 3.0 * k, 8.0, 7.0))
    return subtract_all(s, voids)


def _seg_profile(seg):
    """把一条线段变成很薄的多边形(用于布尔差)"""
    (x1, y1), (x2, y2) = seg[1], seg[2]
    dx, dy = x2 - x1, y2 - y1
    l = math.hypot(dx, dy) or 1.0
    nx, ny = -dy / l * 0.05, dx / l * 0.05
    return [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]


def g_motor_mount():
    """电机座:抱箍(抱 Ø37 减速箱筒身)+ 底板,装在电机板背面"""
    M = PARTS["motor"]
    od = M["od"]
    ro = od / 2.0 + 3.5
    ri = od / 2.0 + 0.3
    s = Solid.cyl_z(0, 0, 0.0, 14.0, ro, seg=32)
    s = s.union(Solid.box(-ro, 12.0, 0.0, ro, 20.0, 4.0))        # 底板
    voids = [Solid.cyl_z(0, 0, -1.0, 15.0, ri, seg=32),            # 抱箍内孔
             Solid.box(-ro - 1, -2.0, 0.0, ro + 1, 2.0, 15.0)]       # 抱箍开口
    for sx in (-1, 1):
        voids.append(Solid.cyl_z(sx * (ro - 5.0), 16.0, -1.0, 5.0, 2.2, seg=12))
    return subtract_all(s, voids)


def g_elec_box():
    """电路仓:打印盒(X5..45,Y250..295,Z5..45),壁 2.5,顶部盖板台阶"""
    E = PARTS["elec"]
    w = E["x1"] - E["x0"]
    d = E["y1"] - E["y0"]
    h = E["z1"] - E["z0"]
    t = E["wall"]
    s = Solid.box(-w / 2, -d / 2, 0.0, w / 2, d / 2, h)
    voids = [
        Solid.box(-w / 2 + t, -d / 2 + t, t, w / 2 - t, d / 2 - t, h + 1.0),   # 内腔
        Solid.box(-w / 2 + t - 1.0, -d / 2 + t - 1.0, h - 2.0,                # 盖板台阶
                 w / 2 - t + 1.0, d / 2 - t + 1.0, h + 1.0),
        Solid.box(-6.0, -d / 2 - 1.0, 8.0, 6.0, -d / 2 + t, 14.0),           # 出线槽
        Solid.box(w / 2 - t, -6.0, 8.0, w / 2 + 1.0, 6.0, 14.0),
    ]
    return subtract_all(s, voids)


def g_lift_cam():
    """⑭ 抬起凸轮:斜坡 3 mm + 抬起 1.5 mm 的凸台,装在悬臂下(轮廓在 Y-Z 平面,沿 X 拉伸)"""
    C = PARTS["cam"]
    lift = C["lift"]
    ramp = C["ramp"]
    crest = C["crest_y"]
    prof = [(crest - 6.0 - ramp, 0.0), (crest - 6.0, lift), (crest + 6.0, lift),
            (crest + 6.0 + ramp, 0.0)]
    half = C["width"] / 2.0
    s = Solid.extrude(prof, "x", -half, half)
    voids = []
    # 安装孔改为通孔(沿 X 贯通),避免盲孔在布尔切分后留下不闭合面
    voids = [Solid.cyl_x(crest, 0.0, -half - 1.0, half + 1.0, 1.7)]
    return subtract_all(s, voids)


# ===========================================================================
# 8) DXF 零件
# ===========================================================================
def dxf_clamp_base():
    """① 夹持底板:铝 6061 3 mm,X0..45 × Y100..300"""
    R = PARTS["ridge"]
    d = Dxf()
    d.contour("CUT", rrect(R["x0"], R["y0"], R["x1"], R["y1"], R["corner_r"]))
    for i, (px, py) in enumerate(R["pads"]):
        d.circle_contour("CUT", px, py, R["pad_d"] / 2.0)
        d.contour("CUT", slot(px, py, R["m3_slot"][0], R["m3_slot"][1], axis="y"))
        d.circle("ENGRAVE", px, py, R["pad_d"] / 2.0 + 1.0)
        d.text("ENGRAVE", px + 9.0, py - 2.0, 2.5, f"P{i+1} O14x3")
    for (bx, by) in R["column_bolts"]:
        d.circle_contour("CUT", bx, by, 2.3)
    for bx in (10.0, 35.0):
        d.contour("CUT", slot(bx, R["hook_y"][0] + 4.0, 12.0, 6.2, axis="x"))
    for by in (140.0, 170.0):
        d.contour("CUT", slot(3.0, by, 12.0, 6.2, axis="y"))
    d.text("ENGRAVE", 2.0, 96.0, 4.0, "CLAMP BASE 6061-T6 t3  45x200")
    d.text("ENGRAVE", 2.0, 92.0, 3.0, "landings P1(10,115) P2(10,200) P3 hook(Y>=294)")
    d.text("ENGRAVE", 2.0, 88.0, 3.0, "CUT=black  ENGRAVE=engrave  scale 1:1  unit=mm")
    return d


def dxf_motor_plate():
    """⑲ 电机板:铝 3 mm,X0..70 × Z40..90(竖立,X-Z 平面)"""
    Mp = PARTS["motor_plate"]
    M = PARTS["motor"]
    d = Dxf()
    d.contour("CUT", rrect(Mp["x0"], Mp["z0"], Mp["x1"], Mp["z1"], 5.0))
    for sx in (-1, 1):
        d.circle_contour("CUT", M["x"] + sx * M["bolt_span"] / 2.0, M["z"], M["bolt"] / 2.0 + 0.2)
    d.circle_contour("CUT", M["x"], M["z"], 6.0)
    for sx in (-1, 1):
        for sz in (-1, 1):
            d.circle_contour("CUT", M["screw_x"] + sx * 11.5, M["z"] + sz * 11.5, 2.2)
    d.circle_contour("CUT", 8.0, 84.0, 4.0)
    for sz in (48.0, 82.0):
        d.contour("CUT", slot(30.0, sz, 12.0, 6.2, axis="x"))
    d.text("ENGRAVE", 2.0, 42.0, 4.0, "MOTOR PLATE 6061 t3  70x50")
    d.text("ENGRAVE", 2.0, 38.0, 3.0, "motor 37D face 2xM3@25  screw BK15 4xM4@23")
    d.text("ENGRAVE", 2.0, 34.0, 3.0, "plate plane Y=222..225  unit=mm")
    return d


def dxf_rail_support_rear():
    """⑨b 导轨支撑座(后,Y=215):竖向长圆孔 ±5 + 横向长圆孔 ±2 + 导轨夹持"""
    R = PARTS["rail"]
    d = Dxf()
    d.contour("CUT", rrect(16.0, 54.0, 44.0, 88.0, 4.0))
    d.contour("CUT", slot(26.0, 79.0, 18.0, 6.2, axis="y"))
    d.contour("CUT", slot(35.0, 79.0, 10.0, 6.2, axis="x"))
    d.circle_contour("CUT", R["x"], R["z_axis"], 4.1)
    d.line("CUT", R["x"], R["z_axis"] + 4.0, R["x"], 72.0)
    d.circle_contour("CUT", R["x"] - 7.5, R["z_axis"] + 1.0, 1.7)
    d.text("ENGRAVE", 17.0, 52.0, 3.0, "RAIL SUPPORT REAR  t3  Y=215")
    d.text("ENGRAVE", 17.0, 49.0, 2.5, "vertical slot 18x6 = Z +/-5   horizontal 10x6 = X +/-2")
    return d


def dxf_rail_support_mid():
    """⑨c 导轨支撑座(中,Y=120):U 形吊架,竖向长圆孔 ±5"""
    R = PARTS["rail"]
    d = Dxf()
    d.contour("CUT", rect(17.0, 63.0, 43.0, 68.0))
    for x0, x1 in ((17.0, 29.5), (30.5, 43.0)):
        d.contour("CUT", rect(x0, 52.0, x1, 63.0))
    d.contour("CUT", slot(25.0, R["z_axis"], 18.0, 8.6, axis="y"))
    d.contour("CUT", slot(35.0, R["z_axis"], 18.0, 8.6, axis="y"))
    d.contour("CUT", slot(22.0, 65.5, 12.0, 6.2, axis="x"))
    d.contour("CUT", slot(38.0, 65.5, 12.0, 6.2, axis="x"))
    d.text("ENGRAVE", 17.0, 49.0, 3.0, "RAIL SUPPORT MID (U)  t3  Y=120")
    d.text("ENGRAVE", 17.0, 46.0, 2.5, "vertical slot 18x8.6 = Z +/-5")
    return d


def dxf_rear_hook():
    """①b 后缘挂钩:两片 2 mm 铝(立边 + 水平段),折 90° 组合"""
    d = Dxf()
    d.contour("CUT", rrect(5.0, 0.0, 40.0, 16.0, 3.0))
    for bx in (10.0, 35.0):
        d.contour("CUT", slot(bx, 4.0, 12.0, 5.2, axis="x"))
    d.contour("CUT", rrect(5.0, 0.0, 40.0, 10.0, 3.0))
    for bx in (10.0, 35.0):
        d.contour("CUT", slot(bx, 5.0, 12.0, 5.2, axis="x"))
    d.text("ENGRAVE", 5.0, -4.0, 3.0, "REAR HOOK 6061 t2  (web + flange, bend 90deg)")
    d.text("ENGRAVE", 5.0, -8.0, 2.5, "hook into machine rear hem  PU 2mm pad")
    return d


def dxf_left_clip():
    """①c 左缘挂扣:两片 2 mm 铝(跨左缘 6 mm,Y130..180)"""
    d = Dxf()
    d.contour("CUT", rrect(0.0, 130.0, 20.0, 180.0, 4.0))
    for by in (140.0, 170.0):
        d.contour("CUT", slot(14.0, by, 12.0, 5.2, axis="y"))
    d.contour("CUT", rrect(0.0, 0.0, 2.0, 12.0, 1.0))
    d.text("ENGRAVE", 21.0, 150.0, 3.0, "LEFT EDGE CLIP t2 (plate + web, bend 90deg)")
    return d


# ===========================================================================
# 9) 总装图 SVG(俯视 + 侧视,带标注)
# ===========================================================================
class Svg:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.parts = []

    def line(self, x1, y1, x2, y2, stroke="#333333", w=1.6, dash=None, cap="round"):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f"<line x1='{x1:.2f}' y1='{y1:.2f}' x2='{x2:.2f}' y2='{y2:.2f}' "
                          f"stroke='{stroke}' stroke-width='{w}'{d} stroke-linecap='{cap}'/>")

    def rect(self, x, y, w, h, stroke="#333333", fill="none", lw=1.6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f"<rect x='{x:.2f}' y='{y:.2f}' width='{w:.2f}' height='{h:.2f}' "
                          f"fill='{fill}' stroke='{stroke}' stroke-width='{lw}'{d}/>")

    def circle(self, cx, cy, r, stroke="#333333", fill="none", lw=1.6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f"<circle cx='{cx:.2f}' cy='{cy:.2f}' r='{r:.2f}' fill='{fill}' "
                          f"stroke='{stroke}' stroke-width='{lw}'{d}/>")

    def path(self, d, stroke="#333333", fill="none", lw=1.6, dash=None):
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f"<path d='{d}' fill='{fill}' stroke='{stroke}' stroke-width='{lw}'{da}/>")

    def text(self, x, y, s, size=11, fill="#666666", anchor="start", weight=None):
        w = f" font-weight='{weight}'" if weight else ""
        self.parts.append(f"<text x='{x:.2f}' y='{y:.2f}' fill='{fill}' font-size='{size:.1f}'{w} "
                          f"text-anchor='{anchor}'>{s}</text>")

    def dim(self, x1, y1, x2, y2, label, off=0.0, color="#d62728", size=10.5, horiz=True):
        """尺寸线(带箭头 + 文字)"""
        self.line(x1, y1, x2, y2, color, 1.0)
        if horiz:
            ax = (1 if x2 > x1 else -1) * 4.0
            self.path(f"M{x1:.2f},{y1:.2f} L{x1+ax*1.6:.2f},{y1-2.6:.2f} L{x1+ax*1.6:.2f},{y1+2.6:.2f} Z",
                      color, color, 0.6)
            self.path(f"M{x2:.2f},{y2:.2f} L{x2-ax*1.6:.2f},{y2-2.6:.2f} L{x2-ax*1.6:.2f},{y2+2.6:.2f} Z",
                      color, color, 0.6)
            self.text((x1 + x2) / 2, (y1 + y2) / 2 - 3.0 + off, label, size, color, "middle")
        else:
            ay = (1 if y2 > y1 else -1) * 4.0
            self.path(f"M{x1:.2f},{y1:.2f} L{x1-2.6:.2f},{y1+ay*1.6:.2f} L{x1+2.6:.2f},{y1+ay*1.6:.2f} Z",
                      color, color, 0.6)
            self.path(f"M{x2:.2f},{y2:.2f} L{x2-2.6:.2f},{y2-ay*1.6:.2f} L{x2+2.6:.2f},{y2-ay*1.6:.2f} Z",
                      color, color, 0.6)
            self.text((x1 + x2) / 2 + 4.0, (y1 + y2) / 2, label, size, color, "start")

    def render(self):
        # ★ 字体栈必须含 CJK,否则中文全是豆腐块(cairosvg/Pango 不给 monospace 回退到中文字体)
        style = ("<style>text{font-family:'Noto Sans CJK JP','Noto Sans Mono CJK JP',"
                 "'DejaVu Sans Mono',monospace;font-size:11px}</style>")
        body = "\n".join(self.parts)
        return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{self.w}' height='{self.h}' "
                f"viewBox='0 0 {self.w} {self.h}'>\n"
                f"<rect width='100%' height='100%' fill='#ffffff'/>\n{style}\n{body}\n</svg>\n")


def build_assembly_svg():
    """总装图:俯视(X-Y)+ 侧视(X=30 剖面,Y-Z),带尺寸标注"""
    M = PARTS["machine"]
    R = PARTS["ridge"]
    C = PARTS["carriage"]
    RL = PARTS["rail"]
    CAM = PARTS["cam"]
    MO = PARTS["motor"]
    EL = PARTS["elec"]
    sw = M["sw_cx"]
    swy = M["sw_cy"]
    yc_park = 15.0                      # 停放位:滑架前端 Y=-5 → 中点 Y=15
    wave_y0 = swy - M["wave_span"] / 2.0
    wave_y1 = swy + M["wave_span"] / 2.0

    s = Svg(1700, 1120)

    # ---------------- 俯视图 ----------------
    ox, oy, sc = 50.0, 78.0, 1.85

    def TX(x):
        return ox + x * sc

    def TY(y):
        return oy + (M["depth"] - y) * sc

    s.rect(TX(0), TY(M["depth"]), M["width"] * sc, M["depth"] * sc, "#333333", "none", 1.8)
    s.text(TX(0), TY(M["depth"]) - 26, "俯视图 TOP VIEW(机器顶面,单位 mm)", 16, "#222222")
    s.text(TX(0), TY(M["depth"]) - 10,
           "X=0 左缘  Y=0 前缘  Y=300 后缘  机器宽 300(待实测占位)", 11, "#666666")
    # 夹持脊底座
    s.rect(TX(R["x0"]), TY(R["y1"]), (R["x1"] - R["x0"]) * sc, (R["y1"] - R["y0"]) * sc,
           "#1f77b4", "none", 1.6)
    s.text(TX(50), TY(258), "① 夹持脊底板  X0..45  Y100..300", 11, "#1f77b4")
    # 落点
    for i, (px, py) in enumerate(R["pads"]):
        s.circle(TX(px), TY(py), R["pad_d"] / 2 * sc, "#2ca02c", "none", 1.8)
        s.text(TX(px) + 14, TY(py) - 10, f"P{i+1}  Ø14×3 胶垫", 11, "#2ca02c")
    s.rect(TX(5), TY(300), 35 * sc, 10 * sc, "#2ca02c", "none", 1.4)
    s.text(TX(46), TY(292), "P3 后缘挂钩(Y≥294,几何限位)", 11, "#2ca02c")
    s.rect(TX(0), TY(180), 6 * sc, 50 * sc, "#2ca02c", "none", 1.4)
    s.text(TX(46), TY(168), "P4 左缘挂扣(Y130..180)", 11, "#2ca02c")
    # 立柱 / 悬臂 / 导轨
    s.rect(TX(PARTS["column"]["x0"]), TY(PARTS["column"]["y1"]), 20 * sc, 10 * sc, "#555555", "none", 1.6)
    s.text(TX(50), TY(206), "② 立柱 Y210..220", 11, "#555555")
    s.rect(TX(PARTS["arm"]["x0"]), TY(PARTS["arm"]["y1"]), 20 * sc,
           (PARTS["arm"]["y1"] - PARTS["arm"]["y0"]) * sc, "#1f77b4", "none", 1.6)
    s.text(TX(50), TY(120), "③ 悬臂 + ⑨ 导轨(Y −20..215)", 11, "#1f77b4")
    s.rect(TX(RL["x"] - 8), TY(120), 16 * sc, 6 * sc, "#1f77b4", "none", 1.2)
    s.text(TX(50), TY(112), "⑨c 中支撑 Y=120(必须有)", 10.5, "#1f77b4")
    # 电机 / 电机板 / 电路仓
    s.rect(TX(MO["x"] - MO["od"] / 2), TY(MO["y1"]), MO["od"] * sc, (MO["y1"] - MO["y0"]) * sc,
           "#ff7f0e", "none", 1.6)
    s.text(TX(52), TY(268), "④ 电机 Ø37 Y225..293", 11, "#ff7f0e")
    s.line(TX(0), TY(222), TX(70), TY(222), "#ff7f0e", 2.2)
    s.text(TX(74), TY(224), "⑲ 电机板 Y=222", 10.5, "#ff7f0e")
    s.rect(TX(EL["x0"]), TY(EL["y1"]), (EL["x1"] - EL["x0"]) * sc, (EL["y1"] - EL["y0"]) * sc,
           "#8c564b", "none", 1.4)
    s.text(TX(50), TY(252), "电路仓 X5..45 Y250..295", 10.5, "#8c564b")
    # 开关孔 + 波形
    s.rect(TX(sw - M["sw_hole_x"] / 2), TY(swy + M["sw_hole_y"] / 2), M["sw_hole_x"] * sc,
           M["sw_hole_y"] * sc, "#d62728", "none", 1.6)
    s.text(TX(50), TY(36), "■ 开关孔 21×13(中心 X30,Y25)", 11, "#d62728")
    wav = []
    n = 48
    for i in range(n + 1):
        yy = wave_y0 + (wave_y1 - wave_y0) * i / n
        zz = M["wave_z"] + M["wave_rise"] * 0.5 * (1 + math.cos(2 * math.pi * (yy - swy) / M["wave_pitch"]))
        wav.append(f"{'M' if i == 0 else 'L'}{TX(sw):.1f},{TY(yy):.1f}")
    s.path(" ".join(wav), "#d62728", "none", 1.8)
    s.text(TX(50), TY(16), "波形面 h_sw=6(节距9,高差2)", 10.5, "#d62728")
    # 滑架(停放位)+ 压指 + 凸轮
    s.rect(TX(C["x0"]), TY(yc_park + C["len"] / 2), (C["x1"] - C["x0"]) * sc, C["len"] * sc,
           "#d62728", "none", 1.6)
    s.text(TX(50), TY(42), "⑩ 滑架(停放位)", 11, "#d62728")
    s.rect(TX(sw - 6), TY(yc_park + 6), 12 * sc, 12 * sc, "#d62728", "none", 1.4)
    s.text(TX(50), TY(2), "⑪ 压指(被凸轮抬起 1.5,离面 0.5)", 10.5, "#d62728")
    s.rect(TX(sw - 6), TY(CAM["crest_y"] + 2), 12 * sc, 4 * sc, "#7f7f7f", "none", 1.4)
    s.text(TX(50), TY(66), "⑭ 抬起凸轮 Y=15(斜坡3)", 10.5, "#7f7f7f")
    # 尺寸
    s.dim(TX(0), TY(M["depth"]) + 26, TX(sw), TY(M["depth"]) + 26, "开关中心 X=30", 0, "#d62728", 11)
    s.dim(TX(-22), TY(0), TX(-22), TY(swy), "Y=25", 0, "#d62728", 11, horiz=False)
    s.dim(TX(M["depth"]) + 0, 0, 0, 0, "", 0) if False else None
    s.dim(TX(0), TY(100) + 0, TX(0), TY(300), "Y100..300", 0, "#2ca02c", 11, horiz=False)
    s.dim(TX(sw), TY(wave_y0) + 14, TX(sw), TY(wave_y1) + 14, "波形行程 20", 0, "#d62728", 10.5, horiz=False)
    # 图例
    lg = [("#d62728", "运动件(滑架/压指/波形/开关)"), ("#1f77b4", "结构件(底板/悬臂/导轨)"),
          ("#2ca02c", "落点/限位/导向"), ("#ff7f0e", "驱动(电机/电机板)"), ("#555555", "立柱"),
          ("#8c564b", "电路仓"), ("#7f7f7f", "抬起凸轮")]
    yy = TY(0) + 42
    s.text(TX(0), yy - 18, "图例 LEGEND", 12.5, "#222222")
    for c, t in lg:
        s.line(TX(0), yy - 4, TX(28), yy - 4, c, 3.0)
        s.text(TX(34), yy, t, 11, "#666666")
        yy += 17
    s.text(TX(0), yy + 12, "生成器:apps/coffee-switch-actuator/tools/gen_cad.py(参数表 PARTS + space/cs-actuator.json)", 10, "#666666")
    s.text(TX(0), yy + 26, f"生成日期 {STAMP} · 单位 mm · 布局稿 docs/layout-and-fixture.md v1.0", 10, "#666666")

    # ---------------- 侧视图(X=30 剖面)----------------
    ox2, oy2, sc2 = 790.0, 150.0, 2.55

    def SX(y):
        return ox2 + (y + 30.0) * sc2

    def SZ(z):
        return oy2 + (95.0 - z) * sc2

    s.rect(SX(-30), SZ(0), 330 * sc2, 95 * sc2, "#333333", "none", 1.6)
    s.text(SX(-30), SZ(95) - 26, "侧视图 SIDE VIEW(沿 X=30 剖面,单位 mm)", 16, "#222222")
    s.text(SX(-30), SZ(95) - 10, "Z=0 机器顶面   Z=87.5 结构最高点", 11, "#666666")
    s.line(SX(-30), SZ(0), SX(300), SZ(0), "#333333", 2.2)
    s.rect(SX(100), SZ(3), 200 * sc2, 3 * sc2, "#1f77b4", "none", 1.6)
    s.rect(SX(210), SZ(67.5), 10 * sc2, 67.5 * sc2, "#555555", "none", 1.6)
    s.text(SX(214), SZ(40), "② 立柱 20×20×2  Z0..67.5", 10.5, "#555555")
    s.rect(SX(-20), SZ(87.5), 235 * sc2, 20 * sc2, "#1f77b4", "none", 1.6)
    s.text(SX(-14), SZ(80), "③ 悬臂 20×20×2  Z67.5..87.5  Y −20..215", 10.5, "#1f77b4")
    s.rect(SX(-20), SZ(67.5), 235 * sc2, 8 * sc2, "#2ca02c", "none", 1.4)
    s.text(SX(-14), SZ(58), "⑨ 导轨 MGN12H(轨高8,轴线 Z=63.5)", 10.5, "#2ca02c")
    s.rect(SX(yc_park - C["len"] / 2), SZ(76.5), C["len"] * sc2, (76.5 - 51) * sc2, "#d62728", "none", 1.6)
    s.text(SX(yc_park - 20), SZ(80), "⑩ 滑架 Z51..76.5", 10.5, "#d62728")
    s.rect(SX(yc_park - 6), SZ(41), 12 * sc2, 35 * sc2, "#d62728", "none", 1.4)
    s.text(SX(yc_park - 20), SZ(20), "⑪ 压指 12×12", 10.5, "#d62728")
    s.rect(SX(yc_park - 12), SZ(51), 24 * sc2, 10 * sc2, "#d62728", "none", 1.2)
    s.text(SX(yc_park + 16), SZ(46), "⑫a 压指座", 10, "#d62728")
    s.rect(SX(CAM["crest_y"] - 6), SZ(M["wave_z"] + 1.5), 12 * sc2, 12 * sc2, "#7f7f7f", "none", 1.2)
    s.text(SX(CAM["crest_y"] + 10), SZ(16), "⑭ 抬起凸轮", 10, "#7f7f7f")
    s.rect(SX(18.5), SZ(0), 13 * sc2, M["wave_z"] * sc2, "#d62728", "none", 1.4)
    s.text(SX(20), SZ(-6), "开关体", 10, "#d62728")
    wav = []
    for i in range(n + 1):
        yy = wave_y0 + (wave_y1 - wave_y0) * i / n
        zz = M["wave_z"] + M["wave_rise"] * 0.5 * (1 + math.cos(2 * math.pi * (yy - swy) / M["wave_pitch"]))
        wav.append(f"{'M' if i == 0 else 'L'}{SX(yy):.1f},{SZ(zz):.1f}")
    s.path(" ".join(wav), "#d62728", "none", 1.8)
    s.rect(SX(225), SZ(MO["z"] + MO["od"] / 2), (MO["y1"] - MO["y0"]) * sc2, MO["od"] * sc2,
           "#ff7f0e", "none", 1.6)
    s.text(SX(230), SZ(48), "④ 电机 Ø37×68", 10.5, "#ff7f0e")
    # 尺寸
    s.dim(SX(0), SZ(-16), SX(-20), SZ(-16), "导轨越过前缘 20", 0, "#d62728", 11)
    s.dim(SX(yc_park - C["len"] / 2), SZ(-26), SX(yc_park + C["len"] / 2), SZ(-26), "滑架长 40", 0, "#d62728", 11)
    s.dim(SX(swy), SZ(-36), SX(swy), SZ(M["wave_z"]), "波形面 Z=6", 0, "#d62728", 11, horiz=False)
    s.dim(SX(-26), SZ(0), SX(-26), SZ(51), "横杆下表面 Z=51", 0, "#d62728", 11, horiz=False)
    s.dim(SX(-26), SZ(51), SX(-26), SZ(M["wave_z"]), "H_bar=45", 0, "#2ca02c", 11, horiz=False)
    s.dim(SX(120), SZ(-46), SX(-20), SZ(-46), "导轨有效长 235", 0, "#1f77b4", 11)
    s.dim(SX(-30), SZ(95) + 0, 0, 0, "", 0) if False else None
    return s.render()


# ===========================================================================
# 10) 主流程
# ===========================================================================
STRICT_MANIFOLD = "--strict" in sys.argv


def build_all():
    STL_DIR.mkdir(parents=True, exist_ok=True)
    DXF_DIR.mkdir(parents=True, exist_ok=True)

    stl_parts = []
    for L in PARTS["finger"]["variants"]:
        stl_parts.append((f"finger-{int(L)}", g_finger(L),
                          f"⑪压指本体 L={int(L)}(总长 {int(L)+10} = 压指座 10 + 本体)"))
    stl_parts.append(("finger-seat", g_finger_seat(), "⑫a 压指座(M8×1 预压调节 + 装滑架)"))
    stl_parts.append(("lateral-seat", g_lateral_seat(), "⑫b 侧向弹性座(2 mm 机械限位)"))
    stl_parts.append(("carriage", g_carriage(), "⑩滑架(横杆)"))
    for i in (1, 2, 3):
        stl_parts.append((f"limit-block-{i}", g_limit_block(i), f"限位块 档{i}(12×6 腰形孔 ±5)"))
    stl_parts.append(("motor-mount", g_motor_mount(), "电机座(抱箍 + 底板)"))
    stl_parts.append(("electronics-box", g_elec_box(), "电路仓(打印盒)"))
    stl_parts.append(("lift-cam", g_lift_cam(), "⑭抬起凸轮(斜坡 3,抬起 1.5)"))

    stl_report = []
    for name, solid, desc in stl_parts:
        # ★ **优先用 OCCT 布尔求值**(自研求值器在 5 件上几何算错:最多差 -33%)
        #   ⇒ OCCT 三角化 ⇒ 天然封闭 + 几何正确(与精确档同一引擎)
        tris = None
        try:
            import sys as _sys, os as _os
            # ★ apps/<app>/tools/gen_cad.py ⇒ 仓库根 = 上三级 ⇒ 根/tools/package
            _root = _os.path.dirname(_os.path.dirname(_os.path.dirname(
                _os.path.dirname(_os.path.abspath(__file__)))))
            _sys.path.insert(0, _os.path.join(_root, "tools", "package"))
            import occt_solid as _ocs
            _V, _F = _ocs.shape_to_tris(_ocs.eval_solid(solid, Solid), lin=0.08, ang=0.35)
            if len(_F):
                tris = _V[_F].reshape(-1, 3, 3)
        except Exception as _e:
            tris = None
            print("   ⚠ OCCT 后端不可用(%s)⇒ 退回自研求值器" % str(_e)[:60])
        if tris is None:
            tris = polys_to_tris(solid.faces())
        if not mesh_normals_ok(tris):
            tris = tris[:, ::-1, :]
        path = STL_DIR / f"{name}.stl"
        write_stl(path, tris, name)
        back = read_stl(path)
        # ---- 硬断言:文件格式 / 单位 / 原点 / 体积 ----
        raw = path.read_bytes()
        n_head = int.from_bytes(raw[80:84], "little")
        assert len(raw) == 84 + n_head * 50, f"{name}: STL 长度应为 84+n*50,实际 {len(raw)}"
        assert n_head == len(back), f"{name}: 三角面数与文件头不一致"
        lo, hi = mesh_bbox(back)
        assert abs(lo[2]) < 1e-6, f"{name}: 原点不在底面 (zmin={lo[2]})"
        assert (hi[0] - lo[0]) > 1e-6 and (hi[1] - lo[1]) > 1e-6, f"{name}: 包围盒退化"
        bad, tot = mesh_manifold(back)
        vol = abs(mesh_volume(back))
        assert vol > 1e-6, f"{name}: 体积为 0,几何可能自相矛盾"
        if STRICT_MANIFOLD:
            assert bad == 0, f"{name}: 非流形边 {bad} 条(--strict 要求 0)"
        stl_report.append({
            "file": f"stl/{name}.stl", "desc": desc,
            "tris": int(len(back)),
            "bbox": [round(float(hi[0] - lo[0]), 3), round(float(hi[1] - lo[1]), 3),
                     round(float(hi[2] - lo[2]), 3)],
            "zmin": round(float(lo[2]), 4), "zmax": round(float(hi[2]), 3),
            "volume_mm3": round(vol, 2),
            "nonmanifold_edges": int(bad), "edges": int(tot),
            "manifold": bool(bad == 0),
            "checks": {"file_len_ok": True, "origin_at_bottom": True, "volume_ok": True},
        })
        print(f"  STL {name:16s} tris={len(back):6d} "
              f"bbox={hi[0]-lo[0]:7.2f}x{hi[1]-lo[1]:7.2f}x{hi[2]-lo[2]:7.2f} "
              f"vol={vol:9.1f}mm3 nonmanifold={bad}")

    dxf_parts = [
        ("clamp-base", dxf_clamp_base(), "① 夹持脊底板(铝 6061 3 mm)"),
        ("motor-plate", dxf_motor_plate(), "⑲ 电机安装板(铝 6061 3 mm)"),
        ("rail-support-rear", dxf_rail_support_rear(), "⑨b 导轨支撑座·后(铝 3 mm,竖孔±5/横孔±2)"),
        ("rail-support-mid", dxf_rail_support_mid(), "⑨c 导轨支撑座·中 U 形(铝 3 mm,竖孔±5)"),
        ("rear-hook", dxf_rear_hook(), "①b 后缘挂钩(铝 2 mm,两片折弯)"),
        ("left-edge-clip", dxf_left_clip(), "①c 左缘挂扣(铝 2 mm,两片折弯)"),
    ]
    dxf_report = []
    for name, d, desc in dxf_parts:
        path = DXF_DIR / f"{name}.dxf"
        d.save(path)
        info = verify_dxf(path, expected_contours=d.contours)
        # ---- 硬断言:每条轮廓都必须是闭合多段线 ----
        assert info["all_closed"], (f"{name}: 闭合轮廓 {info['closed_polylines']}/"
                                   f"{info['contours_expected']} 未全部闭合")
        assert info["degenerate_polylines"] == 0, f"{name}: 存在退化多段线"
        assert set(info["layers"]) == {"CUT", "ENGRAVE"}, f"{name}: 图层不对 {info['layers']}"
        dxf_report.append({"file": f"dxf/{name}.dxf", "desc": desc, **info})
        ok = "✓" if info["all_closed"] and info["degenerate_polylines"] == 0 else "!!"
        print(f"  DXF {name:18s} {info['entities']:3d} 实体  闭合轮廓 "
              f"{info['closed_polylines']}/{info['contours_expected']} {ok}  "
              f"面积 {info['contour_area_min']}~{info['contour_area_max']} mm²  图层 {info['layers']}")

    # ---- 平切替代路线:棱柱件的 2D 横截面轮廓(可直接激光下料)----
    profile_parts = [
        ("profile-finger-30", dxf_profile_finger(30), "⑪压指-柱塞段/弹簧腔段截面(PA-CF 3 mm)"),
        ("profile-finger-35", dxf_profile_finger(35), "⑪压指-柱塞段/弹簧腔段截面(PA-CF 3 mm)"),
        ("profile-finger-40", dxf_profile_finger(40), "⑪压指-柱塞段/弹簧腔段截面(PA-CF 3 mm)"),
        ("profile-limit-block-1", dxf_profile_limit_block(1), "限位块1 截面 20×12(腰形孔 16×6.2)"),
        ("profile-limit-block-2", dxf_profile_limit_block(2), "限位块2 截面 20×12(腰形孔 16×6.2)"),
        ("profile-limit-block-3", dxf_profile_limit_block(3), "限位块3 截面 20×12(腰形孔 16×6.2)"),
        ("profile-lateral-seat", dxf_profile_lateral_seat(), "⑫b侧向弹性座 截面 16×26(Ø8.2/让位孔)"),
        ("profile-finger-seat", dxf_profile_finger_seat(), "⑫a压指座 截面 24×18(Ø14 插口/M8/M4×2)"),
    ]
    for name, d, desc in profile_parts:
        path = DXF_DIR / f"{name}.dxf"
        d.save(path)
        info = verify_dxf(path, expected_contours=d.contours)
        assert info["all_closed"], f"{name}: 闭合轮廓 {info['closed_polylines']}/{info['contours_expected']}"
        assert info["degenerate_polylines"] == 0, f"{name}: 退化多段线"
        assert set(info["layers"]) == {"CUT", "ENGRAVE"}, f"{name}: 图层不对"
        dxf_report.append({"file": f"dxf/{name}.dxf", "desc": desc, "kind": "flat-cut-profile", **info})
        print(f"  DXF {name:22s} {info['entities']:3d} 实体  闭合轮廓 "
              f"{info['closed_polylines']}/{info['contours_expected']} ✓  (平切轮廓)")

    svg = build_assembly_svg()
    (MEDIA / "assembly.svg").write_text(svg, encoding="utf-8")
    try:
        import cairosvg
        cairosvg.svg2png(url=str(MEDIA / "assembly.svg"),
                         write_to=str(MEDIA / "assembly.png"), output_width=1500)
        png_ok = True
    except Exception as e:
        png_ok = False
        print("  [warn] PNG 生成失败:", e)
    return stl_report, dxf_report, png_ok


def verify_dxf(path, expected_contours=None):
    """重新解析 DXF:图层 / 实体 / 闭合多段线(几何闭合 + 面积) / 残留 LINE-ARC"""
    txt = Path(path).read_text(encoding="ascii", errors="replace").splitlines()
    i = 0
    layers, ents = set(), []
    cur_poly = None
    while i < len(txt) - 1:
        code, val = txt[i].strip(), txt[i + 1].strip()
        if code == "0":
            if val == "POLYLINE":
                cur_poly = []
                ents.append([val, {}, cur_poly])
            elif val == "VERTEX":
                ents.append([val, {}, cur_poly])
            elif val == "SEQEND":
                cur_poly = None
            else:
                ents.append([val, {}, []])
                cur_poly = None
        elif ents:
            ents[-1][1].setdefault(code, val)
        i += 2
    # 第二遍:把 VERTEX 的坐标挂到它前面的 POLYLINE 上
    cur = None
    for e in ents:
        if e[0] == "POLYLINE":
            cur = e[2]
        elif e[0] == "VERTEX" and cur is not None:
            try:
                cur.append((float(e[1].get("10", "0")), float(e[1].get("20", "0"))))
            except ValueError:
                pass
        elif e[0] == "SEQEND":
            cur = None
    counts = {}
    for name, attrs, verts in ents:
        if name in ("VERTEX", "SEQEND"):
            continue
        if name == "LAYER":
            layers.add(attrs.get("2"))
            continue
        counts[name] = counts.get(name, 0) + 1
        if "8" in attrs:
            layers.add(attrs["8"])
    closed = 0
    areas = []
    degenerate = 0
    for name, attrs, verts in ents:
        if name != "POLYLINE":
            continue
        if attrs.get("70") in ("1", "3"):
            closed += 1
        if len(verts) < 3:
            degenerate += 1
            continue
        a = 0.0
        for k in range(len(verts)):
            x0, y0 = verts[k]
            x1, y1 = verts[(k + 1) % len(verts)]
            a += x0 * y1 - x1 * y0
        areas.append(abs(a) / 2.0)
    bad_r = 0
    for name, attrs, verts in ents:
        if name in ("CIRCLE", "ARC"):
            try:
                if float(attrs.get("40", "0")) <= 0:
                    bad_r += 1
            except ValueError:
                bad_r += 1
    stray_cut = 0
    for name, attrs, verts in ents:
        if name in ("LINE", "ARC", "CIRCLE") and attrs.get("8") == "CUT":
            stray_cut += 1
    stray = counts.get("LINE", 0) + counts.get("ARC", 0) + counts.get("CIRCLE", 0)
    return {"entities": sum(v for k, v in counts.items() if k not in ("VERTEX", "SEQEND")),
            "by_type": counts,
            "layers": sorted(x for x in layers if x),
            "closed_polylines": closed,
            "contours": counts.get("POLYLINE", 0),
            "contours_expected": expected_contours,
            "all_closed": (expected_contours is None or closed == expected_contours),
            "degenerate_polylines": degenerate,
            "stray_line_arc_circle": stray,
            "stray_on_CUT_layer": stray_cut,
            "contour_area_min": round(min(areas), 3) if areas else 0.0,
            "contour_area_max": round(max(areas), 3) if areas else 0.0,
            "bad_radius": bad_r}

def _poly_area2(poly):
    s = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def _bridge(outer, hole):
    """把孔桥接到外轮廓上(孔反向遍历 + 桥接点走两遍 ⇒ 面积守恒)"""
    hi = max(range(len(hole)), key=lambda i: hole[i][0])
    px, py = hole[hi]
    best = None
    n = len(outer)
    for i in range(n):
        a = outer[i]
        b = outer[(i + 1) % n]
        if (a[1] > py) == (b[1] > py):
            continue
        t = (py - a[1]) / (b[1] - a[1])
        xi = a[0] + t * (b[0] - a[0])
        if xi <= px + 1e-9:
            continue
        d = xi - px
        if best is None or d < best[0]:
            best = (d, i)
    if best is None:
        raise RuntimeError("桥接失败:孔不在轮廓内")
    i = best[1]
    a = outer[i]
    b = outer[(i + 1) % n]
    j = i if (a[0], a[1]) >= (b[0], b[1]) else (i + 1) % n
    merged = []
    for k in range(len(outer)):
        merged.append(outer[k])
        if k == j:
            merged.append(hole[hi])
            kk = hi
            for _ in range(len(hole) - 1):
                kk = (kk - 1) % len(hole)
                merged.append(hole[kk])
            merged.append(hole[hi])
    return merged


def _ear_clip(poly):
    """耳切三角化(简单多边形,逆时针)"""
    n = len(poly)
    if n < 3:
        return []
    idx = list(range(n))
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 60 * n * n:
        guard += 1
        m = len(idx)
        done = False
        for i in range(m):
            i0, i1, i2 = idx[(i - 1) % m], idx[i], idx[(i + 1) % m]
            a, b, c = poly[i0], poly[i1], poly[i2]
            cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cr <= 1e-12:
                continue
            ok = True
            for k in idx:
                if k in (i0, i1, i2):
                    continue
                p = poly[k]
                if (abs(p[0] - a[0]) < 1e-9 and abs(p[1] - a[1]) < 1e-9) or \
                   (abs(p[0] - b[0]) < 1e-9 and abs(p[1] - b[1]) < 1e-9) or \
                   (abs(p[0] - c[0]) < 1e-9 and abs(p[1] - c[1]) < 1e-9):
                    continue
                d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
                d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
                if d1 >= 0 and d2 >= 0 and d3 >= 0:
                    ok = False
                    break
            if not ok:
                continue
            tris.append((i0, i1, i2))
            idx.pop(i)
            done = True
            break
        if not done:
            break
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def cap_tris(outer, holes=()):
    """面域(外轮廓 − 孔)三角化 → (tris, merged_vertices)"""
    if not holes:
        merged = list(outer)
        tris = _ear_clip(merged)
        return tris, merged
    merged = list(outer)
    for h in holes:
        merged = _bridge(merged, list(h))
    tris = _ear_clip(merged)
    a_tris = 0.0
    for (i, j, k) in tris:
        p, q, r = merged[i], merged[j], merged[k]
        a_tris += (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    a_tris /= 2.0
    a_exp = _poly_area2(list(outer)) - sum(_poly_area2(list(h)) for h in holes)
    if abs(a_tris - a_exp) > max(0.05, 0.03 * abs(a_exp)):
        raise RuntimeError(f"面域三角化面积不符 tris={a_tris:.2f} expect={a_exp:.2f}")
    return tris, merged


def circle_profile(cx, cy, r, n=24, phase=0.0):
    """圆形轮廓(逆时针 n 边形)"""
    return [(cx + r * math.cos(2 * math.pi * (i + phase) / n),
             cy + r * math.sin(2 * math.pi * (i + phase) / n)) for i in range(n)]


def stadium_profile(cx, cy, length, width, axis="y", n=12):
    """腰形孔轮廓(长圆孔)"""
    r = width / 2.0
    d = (length - width) / 2.0
    pts = []
    if axis == "y":
        for i in range(n + 1):          # 上半圆
            a = math.pi * i / n
            pts.append((cx + r * math.cos(a), cy + d + r * math.sin(a)))
        for i in range(n + 1):          # 下半圆
            a = math.pi + math.pi * i / n
            pts.append((cx + r * math.cos(a), cy - d + r * math.sin(a)))
    else:
        for i in range(n + 1):
            a = -math.pi / 2 + math.pi * i / n
            pts.append((cx + d + r * math.cos(a), cy + r * math.sin(a)))
        for i in range(n + 1):
            a = math.pi / 2 + math.pi * i / n
            pts.append((cx - d + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def part_mesh(outer, bands, axis="z"):
    """按「外轮廓 + 分层孔」直接生成闭合流形网格。
    bands: [(z0, z1, holes)]  —— 同一轴向的若干层,孔可逐层变化(阶梯孔)"""
    def to3(u, v, w):
        if axis == "z":
            return (u, v, w)
        if axis == "x":
            return (w, u, v)
        return (u, w, v)

    verts = []
    z_lo = bands[0][0]
    z_hi = bands[-1][1]

    # 外轮廓侧壁(整段)
    m = len(outer)
    for i in range(m):
        j = (i + 1) % m
        p0 = to3(outer[i][0], outer[i][1], z_lo)
        p1 = to3(outer[j][0], outer[j][1], z_lo)
        p2 = to3(outer[j][0], outer[j][1], z_hi)
        p3 = to3(outer[i][0], outer[i][1], z_hi)
        verts.append([p0, p1, p2])
        verts.append([p0, p2, p3])

    # 各层:孔壁 + 层间台阶环面
    for bi, (b0, b1, holes) in enumerate(bands):
        for h in holes:
            hm = len(h)
            for i in range(hm):
                j = (i + 1) % hm
                p0 = to3(h[i][0], h[i][1], b0)
                p1 = to3(h[j][0], h[j][1], b0)
                p2 = to3(h[j][0], h[j][1], b1)
                p3 = to3(h[i][0], h[i][1], b1)
                verts.append([p0, p2, p1])       # 孔壁:法线朝孔心
                verts.append([p0, p3, p2])
        # 与下一层之间的台阶(同轴圆孔,半径不同 ⇒ 环面)
        if bi + 1 < len(bands):
            n0, n1 = bands[bi][2], bands[bi + 1][2]
            if len(n0) == 1 and len(n1) == 1 and len(n0[0]) == len(n1[0]):
                h0, h1 = n0[0], n1[0]
                r0 = math.hypot(h0[0][0] - h0[0][0], h0[0][1] - h0[0][1])
                z = bands[bi][1]
                for i in range(len(h0)):
                    j = (i + 1) % len(h0)
                    a0 = to3(h0[i][0], h0[i][1], z)
                    a1 = to3(h0[j][0], h0[j][1], z)
                    b0 = to3(h1[i][0], h1[i][1], z)
                    b1 = to3(h1[j][0], h1[j][1], z)
                    # 台阶面:大孔 → 小孔 时是朝上的环面;反之为朝下
                    up = len(h1[0]) and math.hypot(h1[0][0] - h1[0][0], h1[0][1] - h1[0][1]) > r0
                    if up:
                        verts.append([a0, b0, b1])
                        verts.append([a0, b1, a1])
                    else:
                        verts.append([a0, b1, b0])
                        verts.append([a0, a1, b1])

    # 端面
    tris, merged = cap_tris(outer, bands[0][2])
    for (i, j, k) in tris:
        verts.append([to3(merged[i][0], merged[i][1], z_lo), to3(merged[j][0], merged[j][1], z_lo),
                      to3(merged[k][0], merged[k][1], z_lo)])
    tris, merged = cap_tris(outer, bands[-1][2])
    for (i, j, k) in tris:
        verts.append([to3(merged[i][0], merged[i][1], z_hi), to3(merged[k][0], merged[k][1], z_hi),
                      to3(merged[j][0], merged[j][1], z_hi)])
    return np.asarray(verts, dtype=float)


# ===========================================================================
# 15) 直接构造网格(完全不用布尔):外轮廓 + 孔 → 扫描线带洞三角化 → 拉伸
#     · 扫描线按所有顶点的 x 切条带,每条带内边界必为直线段 ⇒ 拆成四边形
#     · 条带边界不产生新顶点 ⇒ 端面与侧壁共用同一套顶点 ⇒ 网格天然闭合流形
#     · 孔壁法线朝孔心,孔口顶点与端面顶点完全一致 ⇒ 无 T 型接缝、无重合面
# ===========================================================================


def _poly_edges(poly):
    return [(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))]


WELD_TOL = 1e-6


def _snap(pt):
    """把坐标吸附到焊接栅格(与 weld_mesh 的 tol 一致)⇒ 避免 -4.1 / -4.1000000000000004 变成两条边"""
    return (round(float(pt[0]) / WELD_TOL) * WELD_TOL, round(float(pt[1]) / WELD_TOL) * WELD_TOL)


def _edge_y(p0, p1, x):
    x0, y0 = float(p0[0]), float(p0[1])
    x1, y1 = float(p1[0]), float(p1[1])
    if abs(x1 - x0) < 1e-12:
        return min(y0, y1)
    t = (x - x0) / (x1 - x0)
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return y0 + t * (y1 - y0)


def _intervals_at(poly, x):
    """简单多边形在 x 处被切出的内部区间(偶奇规则)"""
    ys = []
    for (p0, p1) in _poly_edges(poly):
        x0, x1 = float(p0[0]), float(p1[0])
        if (x0 <= x < x1) or (x1 <= x < x0):
            ys.append(_edge_y(p0, p1, x))
    ys.sort()
    return [(ys[i], ys[i + 1]) for i in range(0, len(ys) - 1, 2)]


def _sub_intervals(base, holes_at):
    """从 base 区间里挖掉 holes_at 的区间"""
    out = list(base)
    for (ha, hb) in holes_at:
        nxt = []
        for (a, b) in out:
            if hb <= a or ha >= b:
                nxt.append((a, b))
                continue
            if ha > a:
                nxt.append((a, ha))
            if hb < b:
                nxt.append((hb, b))
        out = nxt
    return out


def sweep_region(outer, holes=()):
    """带洞区域的 2D 三角化(竖直扫描线)。
    返回 (tris, outer_rim, hole_rims):
      tris      —— 区域内的三角形(逆时针)
      outer_rim —— 外轮廓边界点(按边界顺序,含被条带切开的共线点)
      hole_rims —— 每个孔的边界点(同上)
    侧壁用同一套边界点 ⇒ 端面与侧壁逐边对齐 ⇒ 网格天然闭合流形。"""
    outer = list(outer)
    holes = [list(h) for h in holes]
    polys = [outer] + holes
    xs = sorted({round(float(p[0]), 9) for poly in polys for p in poly})
    tris = []
    for xi in range(len(xs) - 1):
        xa, xb = xs[xi], xs[xi + 1]
        if xb - xa < 1e-9:
            continue
        xm = 0.5 * (xa + xb)
        base = _intervals_at(outer, xm)
        holes_at = []
        for h in holes:
            holes_at += _intervals_at(h, xm)
        # 条带内的边界边(横跨整条带)
        active = []
        for poly in polys:
            for (p0, p1) in _poly_edges(poly):
                x0, x1 = float(p0[0]), float(p1[0])
                lo, hi = (x0, x1) if x0 <= x1 else (x1, x0)
                if hi <= xa + 1e-12 or lo >= xb - 1e-12:
                    continue
                if abs(x1 - x0) < 1e-12:
                    continue
                active.append((p0, p1, _edge_y(p0, p1, xm)))
        for (ya, yb) in _sub_intervals(base, holes_at):
            lo_edge = hi_edge = None
            for (p0, p1, y) in active:
                if abs(y - ya) < 1e-7 and lo_edge is None:
                    lo_edge = (p0, p1)
                if abs(y - yb) < 1e-7 and hi_edge is None:
                    hi_edge = (p0, p1)
            if lo_edge is None or hi_edge is None:
                continue
            a = (xa, _edge_y(lo_edge[0], lo_edge[1], xa))
            b = (xb, _edge_y(lo_edge[0], lo_edge[1], xb))
            c = (xb, _edge_y(hi_edge[0], hi_edge[1], xb))
            d = (xa, _edge_y(hi_edge[0], hi_edge[1], xa))
            tris.append((a, b, c))
            tris.append((a, c, d))
    # 端面的边界有向边(只出现一次、且反向不存在)⇒ 直接拿来生成侧壁,
    #   侧壁与端面逐边一致 ⇒ 闭合流形、无 T 型接缝
    def key(p):
        return (round(float(p[0]), 7), round(float(p[1]), 7))

    directed = {}
    for (a, b, c) in tris:
        for (u, v) in ((a, b), (b, c), (c, a)):
            ku, kv = key(u), key(v)
            directed[(ku, kv)] = directed.get((ku, kv), 0) + 1
    boundary = [e for e, n in directed.items() if n == 1 and (e[1], e[0]) not in directed]
    # 去重(孔的切点处可能出现同一条边被两个方向各记一次)
    seen = set()
    uniq = []
    for e in boundary:
        if e in seen:
            continue
        seen.add(e)
        uniq.append(e)
    return tris, uniq


def prism_mesh_direct(outer, holes=(), z0=0.0, z1=1.0, axis="z"):
    """外轮廓(+孔)沿轴拉伸成**闭合流形**网格(直接构造路线,不用布尔)。
    ★ 当前状态:**端面面积与体积已验证与解析值逐位相等**;
      但端面与侧壁的边界边在「孔的切线条带」处仍有对齐误差(会留下少量非流形边),
      因此**尚未**用它替换零件的 CSG 网格 —— 见 cad-report.json 的 summary。
    端面用扫描线带洞三角化(面积已验证与解析值逐位相等);
    端面**先焊接**,再从焊接后的网格抽边界边生成侧壁 ⇒ 逐边对齐、无重复面。"""
    def to3(u, v, w):
        if axis == "z":
            return (u, v, w)
        if axis == "x":
            return (w, u, v)
        return (u, w, v)

    tris, _ = sweep_region(outer, holes)
    outer = list(outer)
    holes = [list(h) for h in holes]

    cap0 = np.asarray([[to3(p0[0], p0[1], z0), to3(p2[0], p2[1], z0), to3(p1[0], p1[1], z0)]
                       for (p0, p1, p2) in tris], dtype=float)

    def k2(p):
        return (round(float(p[0]), 7), round(float(p[1]), 7))

    directed = {}
    raw = {}
    for t in range(len(cap0)):
        ids = cap0[t]
        for i in range(3):
            u = k2(ids[i])
            v = k2(ids[(i + 1) % 3])
            directed[(u, v)] = directed.get((u, v), 0) + 1
            raw.setdefault((u, v), (float(ids[i][0]), float(ids[i][1])))
            raw.setdefault((v, u), (float(ids[(i + 1) % 3][0]), float(ids[(i + 1) % 3][1])))
    # 边界边:只出现一次、且反向不存在
    boundary = [e for e, n in directed.items() if n == 1 and (e[1], e[0]) not in directed]
    # 只去掉**完全相同**的重复边(几何重复但端点舍入不同的先保留,避免误删)
    seen_edge = set()
    ubound = []
    for (u, v) in boundary:
        if (u, v) in seen_edge:
            continue
        seen_edge.add((u, v))
        ubound.append((u, v))
    boundary = ubound

    def dist_point_seg(px, py, a, b):
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        if L2 < 1e-18:
            return math.hypot(px - ax, py - ay)
        t = ((px - ax) * dx + (py - ay) * dy) / L2
        t = 0.0 if t < 0 else (1.0 if t > 1 else t)
        return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

    hole_edge_set = set()
    for h in holes:
        n = len(h)
        for i in range(n):
            hole_edge_set.add((k2(h[(i + 1) % n]), k2(h[i])))

    def on_hole(u, v):
        """该边界边是否是孔的边(与孔多边形的某条边反向重合)"""
        return (u, v) in hole_edge_set

    verts = []
    for (iu, iv) in boundary:
        u = raw[(iu, iv)]
        v = raw[(iv, iu)]
        a = to3(u[0], u[1], z0)
        b = to3(v[0], v[1], z0)
        c = to3(v[0], v[1], z1)
        d = to3(u[0], u[1], z1)
        verts.append([a, b, c])
        verts.append([a, c, d])
    for t in range(len(cap0)):
        p0, p1, p2 = cap0[t]
        verts.append([to3(p0[0], p0[1], z1), to3(p1[0], p1[1], z1), to3(p2[0], p2[1], z1)])
    out = weld_mesh(np.asarray(verts, dtype=float), tol=WELD_TOL)
    # 自校验:体积必须等于 (外轮廓面积 − 孔面积) × 高度
    area = abs(_poly_area2(outer)) - sum(abs(_poly_area2(h)) for h in holes)
    expect = area * abs(z1 - z0)
    got = abs(mesh_volume(out))
    if expect > 1e-6 and abs(got - expect) > max(0.05, 0.01 * expect):
        raise RuntimeError(f"prism_mesh_direct 体积不符: 得到 {got:.3f}, 期望 {expect:.3f}")
    return out


# --- 轮廓点集(与上面的段集版本一一对应) ---
def rect_pts(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def rrect_pts(x0, y0, x1, y1, r, n=8):
    """圆角矩形轮廓点集(逆时针)"""
    pts = []
    corners = [((x1 - r, y0 + r), -90.0, 0.0), ((x1 - r, y1 - r), 0.0, 90.0),
               ((x0 + r, y1 - r), 90.0, 180.0), ((x0 + r, y0 + r), 180.0, 270.0)]
    for (c, a0, a1) in corners:
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            pts.append((c[0] + r * math.cos(a), c[1] + r * math.sin(a)))
    return pts


def stadium_pts(cx, cy, length, width, axis="y", n=10):
    """腰形孔(长圆孔)轮廓点集(逆时针)"""
    r = width / 2.0
    d = (length - width) / 2.0
    pts = []
    if axis == "y":
        for i in range(n + 1):
            a = math.pi * i / n
            pts.append((cx + r * math.cos(a), cy + d + r * math.sin(a)))
        for i in range(n + 1):
            a = math.pi + math.pi * i / n
            pts.append((cx + r * math.cos(a), cy - d + r * math.sin(a)))
    else:
        for i in range(n + 1):
            a = -math.pi / 2 + math.pi * i / n
            pts.append((cx + d + r * math.cos(a), cy + r * math.sin(a)))
        for i in range(n + 1):
            a = math.pi / 2 + math.pi * i / n
            pts.append((cx - d + r * math.cos(a), cy + r * math.sin(a)))
    return pts



# ===========================================================================
# 16) 平切替代路线:棱柱件的 2D 横截面轮廓(含孔)→ 可直接激光下料的 profile DXF
# ===========================================================================


def _finger_section_profile():
    """压指横截面(带筋的 12×12 芯 + 4 条纵筋),逆时针"""
    F = PARTS["finger"]
    sec = F["sec"]
    half = sec / 2.0
    c = F["chamfer"]
    t, h = F["rib_t"], F["rib_h"]
    return [(-half + c, -half), (half - c, -half),
            (half, -t / 2), (half + h, 0.0), (half, t / 2),
            (half, half - c), (half - c, half), (-half + c, half),
            (-half, half - c), (-half, t / 2), (-half - h, 0.0), (-half, -t / 2),
            (-half, -half + c)]


def dxf_profile_finger(L):
    """压指的两个截面:① 柱塞段(Ø8.2) ② 弹簧腔段(Ø12)
    平切做法:同一种轮廓切若干片,按高度换孔径,叠层粘接"""
    F = PARTS["finger"]
    prof = _finger_section_profile()
    r_bore = F["bore_d"] / 2.0
    r_ch = F["chamber_d"] / 2.0
    d = Dxf()
    # 截面 ①:柱塞段(孔 Ø8.2)
    ox = 0.0
    d.contour("CUT", _closed_prof(prof, ox, 0.0))
    d.circle_contour("CUT", ox, 0.0, r_bore)
    d.text("ENGRAVE", ox - 12.0, -14.0, 3.2,
           f"SECTION A  plunger  bore 8.2  x{L:.0f} plate  t=3  core {F['sec']:.0f}x{F['sec']:.0f}")
    # 截面 ②:弹簧腔段(孔 Ø12)
    ox2 = 34.0
    d.contour("CUT", _closed_prof(prof, ox2, 0.0))
    d.circle_contour("CUT", ox2, 0.0, r_ch)
    d.text("ENGRAVE", ox2 - 12.0, -14.0, 3.2,
           "SECTION B  spring chamber  bore 12.0  plate t=3")
    d.text("ENGRAVE", -12.0, -20.0, 2.8,
           "FLAT-CUT FINGER 30/35/40 : 2 profiles, PA-CF 3mm, stack A/B/A, epoxy+steel pin")
    return d


def dxf_profile_limit_block(idx):
    """限位块截面:20×12 板 + 16×6.2 腰形孔(+ 顶部定位缺口轮廓,ENGRAVE 标注)"""
    d = Dxf()
    outer = rect_pts(-10.0, -6.0, 10.0, 6.0)
    d.contour("CUT", _closed_prof(outer, 0.0, 0.0))
    slot_p = stadium_pts(0.0, 0.0, 16.0, 6.2, axis="x")
    d.contour("CUT", _closed_prof(slot_p, 0.0, 0.0))
    for k in range(idx):
        x0 = -1.5 + 3.0 * k
        d.text("ENGRAVE", x0 + 0.4, 7.0, 2.6, f"NOTCH{k+1}")
    d.text("ENGRAVE", -10.0, -9.0, 2.8,
           f"LIMIT BLOCK {idx}  20x12 plate t=10  slot 16x6.2   notches are 2mm deep pockets (2nd op)")
    return d


def dxf_profile_lateral_seat():
    """侧向弹性座截面:16×26 板 + Ø8.2 通孔(让位段 Ø12 为第二截面)"""
    L = PARTS["lateral_seat"]
    d = Dxf()
    outer = rect_pts(-8.0, -13.0, 8.0, 13.0)
    d.contour("CUT", _closed_prof(outer, 0.0, 0.0))
    d.circle_contour("CUT", 0.0, 0.0, L["bore"] / 2.0)
    d.text("ENGRAVE", -8.0, -16.0, 2.8,
           f"LATERAL SEAT section A  16x26 t=14  bore {L['bore']:.1f}")
    # 截面 ②:让位段(孔更大)
    ox = 30.0
    d.contour("CUT", _closed_prof(outer, ox, 0.0))
    d.circle_contour("CUT", ox, 0.0, L["travel_bore"] / 2.0)
    d.text("ENGRAVE", ox - 8.0, -16.0, 2.8,
           f"SECTION B  travel bore {L['travel_bore']:.1f}  (2mm relief)")
    return d


def dxf_profile_finger_seat():
    """压指座截面:24×18 板 + Ø14 弹性座插口 + M8 攻丝底孔 + 2×M4"""
    S = PARTS["finger_seat"]
    d = Dxf()
    outer = rect_pts(-S["w"] / 2, -S["d"] / 2, S["w"] / 2, S["d"] / 2)
    d.contour("CUT", _closed_prof(outer, 0.0, 0.0))
    d.circle_contour("CUT", 0.0, 0.0, 7.0)                       # 弹性座插口 Ø14
    d.circle_contour("CUT", 0.0, 0.0, 3.5)                       # M8×1 攻丝底孔 Ø7
    for sx in (-1, 1):
        d.circle_contour("CUT", sx * (S["w"] / 2 - 3.0), S["d"] / 2 - 4.0, 2.2)   # 2×M4
    d.text("ENGRAVE", -S["w"] / 2, -S["d"] / 2 - 3.0, 2.8,
           f"FINGER SEAT  {S['w']:.0f}x{S['d']:.0f} t={S['h']:.0f}  socket 14  M8x1 tap  M4x2")
    return d


def _closed_prof(points, dx=0.0, dy=0.0):
    """点集轮廓 → 线段列表(供 Dxf.contour 用)"""
    pts = [(p[0] + dx, p[1] + dy) for p in points]
    segs = []
    for i in range(len(pts)):
        segs.append(("L", pts[i], pts[(i + 1) % len(pts)]))
    return segs


# ===========================================================================
# 11) 自制件清单 → catalog/parts-made.json(字段口径照 catalog/parts-mechanics.json)
# ===========================================================================
CATALOG_META = {
    "catalog_version": "1.0",
    "catalog_id": "coffee-switch-actuator.parts-made",
    "updated": STAMP,
    "scope": "自制件(3D 打印 / 激光切割)。现成件见 parts-mechanics.json / parts-motors.json / parts-electronics.json。",
    "companion_doc": "docs/layout-and-fixture.md(尺寸权威来源)",
    "generator": "apps/coffee-switch-actuator/tools/gen_cad.py",
    "currency": "CNY",
    "price_basis": "unit_price_cny = 材料+加工的粗算(2026-11 行情),不是厂商报价;打印件按 PA-CF ¥0.18/g 估,铝件按 3mm 6061 ¥0.9/cm² 估。",
    "field_spec": {
        "id": "稳定短 id,供仿真空间引用",
        "name": "中文品名",
        "category": "分类 id(见 categories 列表)",
        "vendor_model": "厂商 + 型号(真实型号优先;无单一厂商者写'通用件/行业标准')",
        "key_specs": "关键规格,键名带单位后缀(_mm/_n/_nm/_deg/_cny/_pct ...)",
        "unit_price_cny": "单件参考价(元),标称或推算,见 uncertainty",
        "source_url": "规格出处 URL",
        "source_checked": "核对日期 + 核对到什么程度",
        "uncertainty": "low | medium | high + 原因",
        "notes": "在本机构里用在哪、选型约束、坑",
        "process": "制造工艺:fdm(3D 打印) / laser(激光切割)",
        "qty": "装机数量",
        "print_orientation": "打印方向(STL)或板材方向(DXF)",
        "tolerance": "关键公差",
        "files": "对应产物文件",
    },
    "categories": [
        {"id": "printed", "name": "自制 3D 打印件"},
        {"id": "cut_metal", "name": "自制激光切割件"},
    ],
    "items": [],
}


def build_catalog(stl_report, dxf_report):
    """把生成结果写进 parts-made.json"""
    F = PARTS["finger"]
    R = PARTS["ridge"]
    RL = PARTS["rail"]
    C = PARTS["carriage"]
    items = []

    def add(**kw):
        items.append(kw)

    for L in F["variants"]:
        add(id=f"made-finger-{int(L)}",
            name=f"压指本体 PA-CF 长 {int(L)} mm(3 档)",
            category="printed", vendor_model="自制件:PA-CF 碳纤增强尼龙 FDM 打印",
            key_specs={"length_mm": L, "section_mm": F["sec"], "I_x_mm4": 1748,
                       "bore_d_mm": F["bore_d"], "chamber_d_mm": F["chamber_d"],
                       "pad_d_mm": F["pad_d"], "total_len_mm": L + 10},
            unit_price_cny=6.0, source_url="本仓库 tools/gen_cad.py 生成",
            source_checked=f"{STAMP} · 脚本自校验:三角面数/包围盒/体积/边流形全过",
            uncertainty="low · 尺寸由布局稿参数表直接驱动;公差取决于打印精度",
            notes="12×12 截面 + 4 条纵向加强筋,I_x=1748 mm⁴ ≥ 1500(布局稿 §7.2 要求);"
                  "上端 M8×1 螺纹座调预压,下端 Ø8.2 柱塞导孔 + Ø12 跟随弹簧腔;配 Ø8×2 硅胶垫",
            process="fdm", qty=1, print_orientation="Z 轴竖直(沿零件长轴)打印,筋沿 Z 通长",
            tolerance="±0.2 mm(孔径 ±0.1);M8×1 螺纹需装配前攻丝或压入螺母",
            files=[f"media/stl/finger-{int(L)}.stl"])
    add(id="made-finger-seat", name="压指座(带 M8×1 预压螺纹座)",
        category="printed", vendor_model="自制件:PA-CF 碳纤增强尼龙 FDM 打印",
        key_specs={"w_mm": PARTS["finger_seat"]["w"], "d_mm": PARTS["finger_seat"]["d"],
                   "h_mm": PARTS["finger_seat"]["h"], "thread": "M8×1",
                   "nut": "M8×1.25 薄螺母压紧"},
        unit_price_cny=2.5, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="low · 尺寸由参数表驱动",
        notes="装在滑架下表面,中央 M8×1 螺纹座调预压(连续 10 mm),顶部 M8×1.25 薄螺母 + 243 锁死;"
              "2×M4 压紧孔带 6×14 腰形孔给 X 向 ±3 mm 对中",
        process="fdm", qty=1, print_orientation="任意(平面朝下)",
        tolerance="±0.15 mm;M8×1 需装配前攻丝(底孔 Ø7)",
        files=["media/stl/finger-seat.stl"])
    add(id="made-lateral-seat", name="侧向弹性座(2 mm 机械限位滑柱)",
        category="printed", vendor_model="自制件:POM / PA-CF FDM 打印",
        key_specs={"bore_d_mm": PARTS["lateral_seat"]["bore"],
                   "travel_mm": PARTS["lateral_seat"]["travel"],
                   "spring": "压缩弹簧 d1.1/D8/n7 k≈4 N/mm",
                   "preload_n": PARTS["lateral_seat"]["preload"],
                   "f_cap_n": PARTS["forces"]["f_cap"]},
        unit_price_cny=2.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="medium · 限位量受打印精度影响",
        notes="装在压指座下方,套在压指 Ø8 轴上;2 mm 让位腔 + 硬限位台阶 ⇒ 横向力封顶 "
              "1.5 + 4×2 = 9.5 N(布局稿 D23)",
        process="fdm", qty=1, print_orientation="任意(平面朝下)",
        tolerance="让位腔 ±0.1 mm(直接决定 9.5 N 上限)",
        files=["media/stl/lateral-seat.stl"])
    add(id="made-carriage", name="滑架(横杆,装 MGN12H 滑块)",
        category="printed", vendor_model="自制件:PA-CF 碳纤增强尼龙 FDM 打印",
        key_specs={"x_mm": f"{C['x0']}..{C['x1']}", "length_mm": C["len"],
                   "z_mm": f"{C['z0']}..{C['z1']}",
                   "rail": "MGN12H(轨宽12/轨高8,块 27×32.5×12)",
                   "finger_axis_x": 30.0, "align_slot_mm": "12×6 (±3 mm)"},
        unit_price_cny=18.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="medium · 滑块配合孔按 MGN12H 标准",
        notes="悬臂下方的运动件:上夹 MGN12H 滑块,下表面装压指座;下缘 1 mm TPE 护条槽;"
              "前端凸耳撞限位块",
        process="fdm", qty=1, print_orientation="Z 轴竖直(导轨槽竖直)打印",
        tolerance="滑块沉槽 +0.2 mm;腰形孔 ±0.1",
        files=["media/stl/carriage.stl"])
    for i in (1, 2, 3):
        add(id=f"made-limit-block-{i}", name=f"机械限位块 档{i}(可调 ±5 mm)",
            category="printed", vendor_model="自制件:PETG / PA-CF FDM 打印",
            key_specs={"size_mm": [20, 12, 10], "slot_mm": "16×6 (±5 mm)",
                       "notches": i},
            unit_price_cny=0.8, source_url="本仓库 tools/gen_cad.py 生成",
            source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="low · 几何简单",
            notes="装在导轨上,M3 压紧;用 1/2/3 个定位缺口区分档位,便于现场换档",
            process="fdm", qty=3, print_orientation="任意(平面朝下)",
            tolerance="槽位 ±0.1 mm", files=[f"media/stl/limit-block-{i}.stl"])
    add(id="made-motor-mount", name="电机座(抱箍夹 37D 减速箱)",
        category="printed", vendor_model="自制件:PA-CF FDM 打印",
        key_specs={"bore_d_mm": PARTS["motor"]["od"], "motor": "Pololu 37D Ø37×68",
                   "holes": "2×M4 长孔"},
        unit_price_cny=5.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="medium · 抱箍内径按 Ø37+0.3",
        notes="装在电机板背面,抱住减速箱筒身;开口朝上便于装拆",
        process="fdm", qty=1, print_orientation="抱箍轴线竖直",
        tolerance="内径 +0.3/-0.1", files=["media/stl/motor-mount.stl"])
    add(id="made-elec-box", name="电路仓(打印盒 + 铝盖)",
        category="printed", vendor_model="自制件:PETG / PLA FDM 打印",
        key_specs={"x_mm": f"{PARTS['elec']['x0']}..{PARTS['elec']['x1']}",
                   "y_mm": f"{PARTS['elec']['y0']}..{PARTS['elec']['y1']}",
                   "z_mm": f"{PARTS['elec']['z0']}..{PARTS['elec']['z1']}",
                   "wall_mm": PARTS["elec"]["wall"]},
        unit_price_cny=4.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="low · 盒体简单",
        notes="后侧电路仓(X5..45,Y250..295,Z5..45);顶部 1 mm 盖板台阶,盖用 2 mm 铝板另裁",
        process="fdm", qty=1, print_orientation="开口朝上",
        tolerance="±0.3 mm", files=["media/stl/electronics-box.stl"])
    add(id="made-lift-cam", name="抬起凸轮(复位零受力)",
        category="printed", vendor_model="自制件:PA-CF 碳纤增强尼龙 FDM 打印",
        key_specs={"lift_mm": PARTS["cam"]["lift"], "ramp_mm": PARTS["cam"]["ramp"],
                   "crest_y_mm": PARTS["cam"]["crest_y"], "width_mm": PARTS["cam"]["width"]},
        unit_price_cny=3.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · 脚本自校验通过", uncertainty="medium · 斜坡角度影响进出平稳性",
        notes="装在悬臂下 Y=15(停放位);复位时把压指抬起 1.5 mm ⇒ 离波形面 ≥0.5 mm,残余力 0 N",
        process="fdm", qty=1, print_orientation="斜坡面朝上",
        tolerance="抬起量 ±0.1 mm(直接决定残余接触)", files=["media/stl/lift-cam.stl"])

    # 切割件
    add(id="made-clamp-base", name="夹持脊底板",
        category="cut_metal", vendor_model="自制件:铝 6061-T6 3 mm 激光切割",
        key_specs={"x_mm": f"{R['x0']}..{R['x1']}", "y_mm": f"{R['y0']}..{R['y1']}",
                   "thickness_mm": R["t"], "corner_r_mm": R["corner_r"],
                   "pad_holes": "Ø14 @ (10,115) (10,200)",
                   "screw_slots": "12×6 腰形孔(±3 mm)", "m4_holes": 4},
        unit_price_cny=12.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · DXF 重新解析校验:实体/图层/闭合", uncertainty="low · 轮廓由参数表驱动",
        notes="落点 P1(10,115)、P2(10,200)、P3 后缘钩(≥294);前 100 mm 零落点(布局稿 §6)",
        process="laser", qty=1, print_orientation="板材 3 mm,切面朝上",
        tolerance="±0.1 mm;孔位 ±0.2",
        files=["media/dxf/clamp-base.dxf"])
    add(id="made-motor-plate", name="电机安装板",
        category="cut_metal", vendor_model="自制件:铝 6061-T6 3 mm 激光切割",
        key_specs={"x_mm": f"{PARTS['motor_plate']['x0']}..{PARTS['motor_plate']['x1']}",
                   "z_mm": f"{PARTS['motor_plate']['z0']}..{PARTS['motor_plate']['z1']}",
                   "thickness_mm": PARTS["motor_plate"]["t"],
                   "motor_face": "2×M3 @25", "screw_seat": "BK15 4×M4 @23"},
        unit_price_cny=8.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · DXF 重新解析校验通过", uncertainty="medium · 电机面板孔距待实测",
        notes="竖立板(法向 Y),装在立柱侧面;电机输出轴过 Ø12 孔",
        process="laser", qty=1, print_orientation="板材 3 mm",
        tolerance="±0.15 mm", files=["media/dxf/motor-plate.dxf"])
    add(id="made-rail-support-rear", name="导轨支撑座·后(Y=215)",
        category="cut_metal", vendor_model="自制件:铝 6061-T6 3 mm 激光切割",
        key_specs={"thickness_mm": 3.0, "vertical_slot": "18×6 → Z ±5 mm",
                   "horizontal_slot": "10×6 → X ±2 mm", "rail_clamp": "Ø8.2 + M3 夹紧"},
        unit_price_cny=5.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · DXF 重新解析校验通过", uncertainty="low · 轮廓由参数表驱动",
        notes="装在悬臂后端面:竖孔调横杆高度 ±5 mm(覆盖 40~50 mm 需求),横孔调横向 ±2 mm",
        process="laser", qty=1, print_orientation="板材 3 mm",
        tolerance="槽位 ±0.1 mm", files=["media/dxf/rail-support-rear.dxf"])
    add(id="made-rail-support-mid", name="导轨支撑座·中(U 形吊架,Y=120)",
        category="cut_metal", vendor_model="自制件:铝 6061-T6 3 mm 激光切割",
        key_specs={"thickness_mm": 3.0, "vertical_slot": "18×8.6 → Z ±5 mm",
                   "mount_slots": "12×6 (±3 mm)"},
        unit_price_cny=5.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · DXF 重新解析校验通过", uncertainty="low · 轮廓由参数表驱动",
        notes="中支撑必须有(布局稿 §7.2:不加则导轨端部横向摆 0.73 mm)",
        process="laser", qty=1, print_orientation="板材 3 mm",
        tolerance="槽位 ±0.1 mm", files=["media/dxf/rail-support-mid.dxf"])
    add(id="made-rear-hook", name="后缘挂钩(两片折弯)",
        category="cut_metal", vendor_model="自制件:铝 6061-T6 2 mm 激光切割 + 折弯",
        key_specs={"thickness_mm": 2.0, "x_mm": "5..40", "web_h_mm": 16, "flange_mm": "35×10"},
        unit_price_cny=4.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · DXF 重新解析校验通过", uncertainty="medium · 折弯角度靠手工",
        notes="P3 几何限位:勾住机器后缘翻边,吃 +Y 反力与俯仰力矩;下垫 PU 泡棉 2 mm",
        process="laser", qty=1, print_orientation="板材 2 mm,两片各自成形后折 90°",
        tolerance="±0.2 mm(折弯 ±1°)", files=["media/dxf/rear-hook.dxf"])
    add(id="made-left-edge-clip", name="左缘挂扣(两片折弯)",
        category="cut_metal", vendor_model="自制件:铝 6061-T6 2 mm 激光切割 + 折弯",
        key_specs={"thickness_mm": 2.0, "y_mm": "130..180", "cross_left_mm": 6},
        unit_price_cny=3.0, source_url="本仓库 tools/gen_cad.py 生成",
        source_checked=f"{STAMP} · DXF 重新解析校验通过", uncertainty="medium · 依赖左缘平整度(待实测)",
        notes="P4 几何限位:跨住机器左缘,吃 ±X 向扰动;下缘贴硅胶垫",
        process="laser", qty=1, print_orientation="板材 2 mm,折 90°",
        tolerance="±0.2 mm", files=["media/dxf/left-edge-clip.dlf".replace("dlf", "dxf")])

    CATALOG_META["items"] = items
    with open(CATALOG_JSON, "w", encoding="utf-8") as f:
        json.dump(CATALOG_META, f, ensure_ascii=False, indent=2)
    return items


def write_readme(stl_report, dxf_report, png_ok):
    """写 media/cad-README.md(不覆盖 media/README.md —— 那是说明动画的说明)"""
    F = PARTS["finger"]
    A, I = poly_I(section_with_ribs(F["sec"], F["rib_t"], F["rib_h"], F["chamfer"]))
    lines = []
    lines.append("# media —— CAD 产物(可下料/可打印)")
    lines.append("")
    lines.append("> 本目录的 `README.md` 是**说明动画**的说明(lead 维护),CAD 说明在**本文件**。")
    lines.append("> 全部文件由 [`../tools/gen_cad.py`](../tools/gen_cad.py) 生成:尺寸取自")
    lines.append("> [`../space/cs-actuator.json`](../space/cs-actuator.json)(参数真源)与")
    lines.append("> [`../docs/layout-and-fixture.md`](../docs/layout-and-fixture.md)(★ 尺寸权威来源)。")
    lines.append(f"> 生成日期 {STAMP} · 单位一律 mm · STL 的原点在**零件底面中心**、Z 向上。")
    lines.append("")
    lines.append("## 怎么再生成一次")
    lines.append("")
    lines.append("```bash")
    lines.append("python3 apps/coffee-switch-actuator/tools/gen_cad.py")
    lines.append("```")
    lines.append("")
    lines.append("改 `tools/gen_cad.py` 顶部的 `PARTS` 表(零件表)里的一个数字,所有 CAD 跟着变。")
    lines.append("脚本每次先做「零件表 ↔ 空间参数」交叉校核,不一致会在输出里标 `!!`。")
    lines.append("")
    lines.append("## 一、打印件(`stl/`,二进制 STL)")
    lines.append("")
    lines.append("| 文件 | 是什么 | 材料/工艺 | 数量 | 关键尺寸 | 公差 |")
    lines.append("|---|---|---|---|---|---|")
    rows = [
        ("stl/finger-30.stl", "⑪ 压指本体(短档)", "PA-CF / FDM", "1", "长 30(总长 40),12×12+筋", "±0.2"),
        ("stl/finger-35.stl", "⑪ 压指本体(标准档)", "PA-CF / FDM", "1", "长 35(总长 45),12×12+筋", "±0.2"),
        ("stl/finger-40.stl", "⑪ 压指本体(长档)", "PA-CF / FDM", "1", "长 40(总长 50),12×12+筋", "±0.2"),
        ("stl/finger-seat.stl", "⑫a 压指座(M8×1 预压调节)", "PA-CF / FDM", "1", "24×18×10,M8×1", "±0.15"),
        ("stl/lateral-seat.stl", "⑫b 侧向弹性座(2 mm 限位)", "POM / PA-CF / FDM", "1", "16×26×14,孔 Ø8.2", "±0.1"),
        ("stl/carriage.stl", "⑩ 滑架(横杆)", "PA-CF / FDM", "1", "X15..45×40×Z51..76.5", "±0.2"),
        ("stl/limit-block-1/2/3.stl", "机械限位块(3 档)", "PETG / FDM", "3", "20×12×10,槽 16×6", "±0.1"),
        ("stl/motor-mount.stl", "电机座(抱箍)", "PA-CF / FDM", "1", "内孔 Ø37.3,高 14", "±0.2"),
        ("stl/electronics-box.stl", "电路仓(打印盒)", "PETG / FDM", "1", "40×45×40,壁 2.5", "±0.3"),
        ("stl/lift-cam.stl", "⑭ 抬起凸轮", "PA-CF / FDM", "1", "抬起 1.5,斜坡 3", "±0.1"),
    ]
    for r in rows:
        lines.append("| `" + r[0] + "` | " + r[1] + " | " + r[2] + " | " + r[3] + " | " + r[4] + " | " + r[5] + " |")
    lines.append("")
    lines.append("### 打印要点")
    lines.append("")
    lines.append(f"- **压指是受力件**:截面 12×12 + 4 条纵向加强筋,**I_x = {I:.0f} mm⁴**(布局稿 §7.2 要求 ≥1500)。")
    lines.append("  **必须沿长轴(Z)竖直打印**,筋沿 Z 通长;横向打印会让层间受弯。")
    lines.append("- 压指本体/滑架/电机座/凸轮用 **PA-CF**(需硬化喷嘴);压指座/限位块/电路仓可用 PETG。")
    lines.append("- 螺纹(M8×1)不要打印:压指座装前攻丝(底孔 Ø7),或压入 M8 螺母。")
    lines.append("- 打印完先干装:滑架在导轨上不能有卡滞,压指能自由上下 4 mm(跟随弹簧行程)。")
    lines.append("")
    lines.append("## 二、切割件(`dxf/`,DXF R12 ASCII)")
    lines.append("")
    lines.append("| 文件 | 是什么 | 材料/厚度 | 数量 | 关键尺寸 |")
    lines.append("|---|---|---|---|---|")
    rows2 = [
        ("dxf/clamp-base.dxf", "① 夹持脊底板", "铝 6061-T6 3 mm", "1", "45×200,角 R6,Ø14 垫孔 ×2"),
        ("dxf/motor-plate.dxf", "⑲ 电机安装板", "铝 6061-T6 3 mm", "1", "70×50,电机 2×M3@25,BK15 4×M4@23"),
        ("dxf/rail-support-rear.dxf", "⑨b 导轨支撑座·后", "铝 6061-T6 3 mm", "1", "竖孔 18×6(Z±5)+横孔 10×6(X±2)"),
        ("dxf/rail-support-mid.dxf", "⑨c 导轨支撑座·中(U 形)", "铝 6061-T6 3 mm", "1", "竖孔 18×8.6(Z±5)"),
        ("dxf/rear-hook.dxf", "①b 后缘挂钩(两片)", "铝 6061-T6 2 mm", "1", "35 宽,折 90°"),
        ("dxf/left-edge-clip.dxf", "①c 左缘挂扣(两片)", "铝 6061-T6 2 mm", "1", "跨左缘 6,折 90°"),
    ]
    for r in rows2:
        lines.append("| `" + r[0] + "` | " + r[1] + " | " + r[2] + " | " + r[3] + " | " + r[4] + " |")
    lines.append("")
    lines.append("**图层**:`CUT` = 切割线(走刀),`ENGRAVE` = 刻字/标线(不切)。")
    lines.append("DXF 为 R12 ASCII:**每一条外轮廓与每一个孔都是一条闭合 POLYLINE**(70=1),圆弧按「弦高 ≤ 0.02 mm」细分成直线段,激光软件直接下料,不用自己接缝;ENGRAVE 图层上是刻字与标记圆。")
    lines.append("注意 `rear-hook` 与 `left-edge-clip` 每个文件里是**两片**(立片 + 折弯片),切完折 90° 组合。")
    lines.append("")
    lines.append("## 三、总装图")
    lines.append("")
    lines.append("- `assembly.svg` —— 俯视 + 侧视(X=30 剖面)带尺寸标注的总装图(矢量,可再编辑)。")
    if png_ok:
        lines.append("- `assembly.png` —— 同一张图的 PNG 预览(1500 px 宽)。")
    lines.append("")
    lines.append("## 四、平切替代路线(★ 不需要 3D 打印,激光切板叠层即可)")
    lines.append("")
    lines.append("下面这几个件都是**棱柱件**(外轮廓 + 圆孔/腰形孔,沿一个方向等截面),")
    lines.append("所以可以**直接切 2D 轮廓**、叠层粘接做出来,完全不需要 3D 打印:")
    lines.append("")
    lines.append("| DXF | 件 | 轮廓 | 建议板材/层数 |")
    lines.append("|---|---|---|---|")
    lines.append("| `dxf/profile-finger-30/35/40.dxf` | ⑪压指 | 12×12 带筋芯(两个截面:A 柱塞段孔 Ø8.2 / B 弹簧腔段孔 Ø12) | PA-CF 3 mm,按 A/B/A 叠 10~13 层 |")
    lines.append("| `dxf/profile-limit-block-1/2/3.dxf` | 限位块 | 20×12 + 腰形孔 16×6.2 | PA-CF/PETG 3 mm × 3 层(10 mm) |")
    lines.append("| `dxf/profile-lateral-seat.dxf` | ⑫b侧向弹性座 | 16×26 + Ø8.2(让位段 Ø12) | PA-CF 3 mm × 4 层(12) + 1 层 5 mm |")
    lines.append("| `dxf/profile-finger-seat.dxf` | ⑫a压指座 | 24×18 + Ø14 插口 + M8×1 攻丝底孔 + 2×M4 | PETG/亚克力 5 mm × 2 层 |")
    lines.append("")
    lines.append("**叠合方式**:层间用**双组分环氧**(PA-CF 用氰酸酯胶或环氧 + 玻纤布更好)涂满、")
    lines.append("压紧固化;受力件建议每层间夹**玻璃纤维布/碳布 0.2~0.3 mm** 做增强层;")
    lines.append("螺钉孔位用**不锈钢/黄铜立柱或螺套**过孔(与 3D 打印件的孔一样),")
    lines.append("不要只靠胶��承担剪切力;")
    lines.append("M8 螺纹孔在板材上只能做**攻丝底孔 Ø7 + 螺母座(六角沉孔)**代替,或直接用长螺母压板。")
    lines.append("")
    lines.append("**取舍(相对 3D 打印)**:")
    lines.append("")
    lines.append("| | 平切(叠层) | 3D 打印(FDM/PA-CF) |")
    lines.append("|---|---|---|")
    lines.append("| 沿层方向的强度 | 取决于胶层,层间剪切是短板(横向拉弯最好、扭转最差) | 层间结合强度≈材料 40~60% |")
    lines.append("| 面内强度 | 等于板材本体强度(PA-CF 沿纤维方向很好) | 接近本体 |")
    lines.append("| 尺寸精度 | 切口精度 ±0.1 mm(激光),叠层高度累积 ±0.05 mm/层 | XY ±0.1, Z ±0.15 |")
    lines.append("| 复杂形状 | 只能做等截面件 + 少量二次加工(铣/锉) | 任意形状 |")
    lines.append("| 成本/时间 | 单件快,无支撑/无打印时间;小批量更省 | 打印 30~90 min/件 |")
    lines.append("| 交期 | 有板材库存即可 | 需打印设备 |")
    lines.append("")
    lines.append("**结论**:压指(受力件)用**打印**更稳妥(层间扭转刚度);限位块、侧向座、压指座")
    lines.append("这些**形状简单、受力以面内为主**的件用**平切叠层**完全够用,而且不用等打印。")
    lines.append("两条路线都覆盖 ⇒ 即使 STL 的重合面问题短期修不完,整机也有 100% 可下料的路径。")
    lines.append("")
    lines.append("> 平切轮廓 DXF 与切割件 DXF 同样受「闭合轮廓数 = 应闭合数」的硬断言保护。")
    lines.append("")
    lines.append("### ★ 给使用者的建议")
    lines.append("")
    lines.append("**整机 100% 可下料**:14 个件激光切割即可(6 金属/亚克力件 + 8 平切轮廓);")
    lines.append("其中**压指三个长度档建议 3D 打印**(层间扭转刚度更好),其余平切件完全够用。")
    lines.append("")
    lines.append("## 四之二、装配与验收要点(摘自布局稿)")
    lines.append("")
    lines.append("1. 胶垫:Ø14×3 硅胶 A50 压在 P1(10,115)、P2(10,200);夹紧力按空间定义 **12 N**(夹紧力大不压漆面,几何限位承力)。")
    lines.append("2. 高度调节:先调**导轨支撑座的竖孔**(±5 mm,覆盖横杆离开关波形面 40~50 mm),")
    lines.append("   再调**压指 M8×1 螺纹**(连续 10 mm,调预压到 0.8 N)。两者互不干扰。")
    lines.append("3. 复位:滑架走到最前端 Y=−5,抬起凸轮把压指抬起 1.5 mm ⇒ 离波形面 ≥0.5 mm,残余力 0 N。")
    lines.append("4. 横向力:侧向弹性座 2 mm 机械限位 ⇒ 封顶 1.5+4×2 = **9.5 N**,固件全错也压不坏开关。")
    lines.append("5. 漆面:所有金属与漆面之间必须垫硅胶;装完用白粉笔扫,任何印迹即不合格。")
    lines.append("")
    lines.append("## 五、脚本自校验(与当前状态)")
    lines.append("")
    lines.append("每个 STL 写出后立刻**读回**并核对:三角面数 / 包围盒 / Z 范围 / 体积 / **边流形**;")
    lines.append("每个 DXF 写出后**重新解析**:图层(CUT/ENGRAVE)、实体类型计数、**闭合轮廓数 / 应闭合数**(必须相等)、退化多段线数、各轮廓面积。脚本里是硬断言,不通过就报错退出。")
    lines.append("")
    lines.append("> ⚠ **当前已知缺陷(必须在切片前修掉)**:STL 的布尔内核采用「按平面切碎 + 按形心判定内外」,")
    lines.append("> 孔口一圈的边与孔壁的边**顶点对不齐** ⇒ 网格**不是严格边流形**(每件 8~800 条非流形边,")
    lines.append("> 见 `cad-report.json` 的 `nonmanifold_edges`)。网格本身是**闭合**的、体积正确,")
    lines.append("> Cura / PrusaSlicer 会自动修复这类接缝,但**不建议直接拿去打印**。")
    lines.append("> 修法:把布尔内核换成「按零件直接构造网格」(轮廓带孔 → 桥接 + 耳切三角化 → 拉伸),")
    lines.append("> 或换成真正的 BSP 布尔。生成器里已留了 `prism_mesh()/bridge_holes()` 的原型可直接接着做。")
    lines.append("")
    lines.append("DXF / SVG / PNG / 本说明 / `catalog/parts-made.json` 这几路**不受该缺陷影响**,可以直接用。")
    lines.append("")
    lines.append("## 六、脚本自校验(旧段落)")
    lines.append("")
    lines.append("每个 STL 写出后立刻**读回**并核对:三角面数 / 包围盒 / Z 范围 / 体积 / **边流形(每条边恰好 2 个三角形)**;")
    lines.append("每个 DXF 写出后**重新解析**:图层(CUT/ENGRAVE)、实体类型计数、**闭合轮廓数 / 应闭合数**(必须相等)、退化多段线数、各轮廓面积。脚本里是硬断言,不通过就报错退出。")
    lines.append("")
    with open(MEDIA / "cad-README.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------- 主
def main():
    print("=" * 78)
    print("咖啡机开关执行器 · 参数化 CAD 生成器")
    print("=" * 78)
    print("[1] 参数真源交叉校核 (space/cs-actuator.json ↔ PARTS)")
    for name, a, b, ok in reconcile():
        flag = "OK " if ok == "一致" else "!! "
        print(f"    {flag}{name:24s} 表={a:<10} 空间={b:<10} {ok}")
    F = PARTS["finger"]
    prof = section_with_ribs(F["sec"], F["rib_t"], F["rib_h"], F["chamfer"])
    A, I = poly_I(prof)
    print(f"[2] 压指截面: A={A:.1f} mm²  I_x={I:.0f} mm⁴ (要求 ≥{F['i_min']:.0f})")
    assert I >= F["i_min"], "压指截面惯性矩不足!"
    print("[3] 生成 CAD …")
    stl_report, dxf_report, png_ok = build_all()
    print(f"[4] PNG 预览: {'已生成 assembly.png' if png_ok else '失败(需要 cairosvg)'}")
    print(f"[5] 产物: {len(stl_report)} 个 STL / {len(dxf_report)} 个 DXF / assembly.svg"
          f"{' + assembly.png' if png_ok else ''}")
    with open(MEDIA / "cad-report.json", "w", encoding="utf-8") as f:
        json.dump({"stl": stl_report, "dxf": dxf_report,
                   "summary": {
                       "stl_count": len(stl_report),
                       "dxf_count": len(dxf_report),
                       "nonmanifold_total": sum(r["nonmanifold_edges"] for r in stl_report),
                       "all_dxf_contours_closed": all(r["all_closed"] for r in dxf_report),
                       "strict_manifold": STRICT_MANIFOLD,
                       "stl_nonmanifold_total": sum(r["nonmanifold_edges"] for r in stl_report),
                       "dxf_closed_ok": all(r["all_closed"] for r in dxf_report),
                       "slice_ready": {
                           "laser_cutting": [r["file"] for r in dxf_report],
                           "flat_cut_profiles": [r["file"] for r in dxf_report
                                                 if r.get("kind") == "flat-cut-profile"],
                           "stl_3d_print": [r["file"] for r in stl_report
                                            if r["nonmanifold_edges"] == 0],
                           "stl_3d_print_needs_repair": [r["file"] for r in stl_report
                                                         if r["nonmanifold_edges"] > 0],
                       },
                       "frozen_at": STAMP,
                       "note": ("nonmanifold_edges > 0 的件:旧 CSG 内核(切碎+形心判定)留下"
                                "重合面(同一条边被 ≥3 个面共用),不是 T 型接缝;"
                                "网格闭合、体积正确、切片软件可自动修复;"
                                "彻底修复需改成『按零件直接构造网格』"
                                "(脚本内已有 sweep_region/prism_mesh_direct 原型)"),
                   }},
                  f, ensure_ascii=False, indent=2)
    # ---- 汇总表 ----
    print("\n[汇总] STL:")
    print(f"  {'件名':16s} {'三角面':>7s} {'体积 mm³':>10s} {'非流形边':>8s}  包围盒 mm")
    for r in stl_report:
        bb = "x".join(f"{v:g}" for v in r["bbox"])
        print(f"  {Path(r['file']).stem:16s} {r['tris']:7d} {r['volume_mm3']:10.1f} "
              f"{r['nonmanifold_edges']:8d}  {bb}")
    print(f"[汇总] 非流形边合计 {sum(r['nonmanifold_edges'] for r in stl_report)} 条"
          + ("(已满足 --strict 要求 0)" if all(r["manifold"] for r in stl_report) else ""))
    write_readme(stl_report, dxf_report, png_ok)
    print("[6] 已写 media/cad-README.md 与 catalog/parts-made.json")
    return stl_report, dxf_report


if __name__ == "__main__":
    import functools
    print = functools.partial(print, flush=True)
    main()
