#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""精确档装配导出（M2）—— 同一棵**声明树** ⇒ 解析 B-rep ⇒ 带层级的 STEP。

> 思想(spec f-assembly-spec §10)：**同一棵特征树，多档求值器**。
>   · 体素/面片档：资产层 mesh.json（三角面片）—— 已有
>   · **精确档（本脚本）**：读资产声明树 → **解析 B-rep**（真平面/圆柱面/圆角面）
>     ⇒ CAD 里不再需要"每三角一个平面"的 5 万个面。

装配组织沿用 M5 的口径（tools/validate/step_assembly.py）：
   局部几何 + 逐成员局部变换 ⇒ TopoDS 嵌套复合 ⇒ NAUO 真装配（父动子随）。

用法:
  python3 tools/validate/step_exact.py --app telehand [--out artifacts/telehand/assembly-exact.step]
                                         [--index artifacts/telehand/csg-tree.json]
"""
import argparse
import json
import math
import os
import re
import sys

ROOT = "/opt/simspace"

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
#   ⇒ 依据:精确档 STEP:四台各有 assembly-exact.step(实测 artifacts/*/assembly-exact.step)
MM = 1000.0


# ---------------------------------------------------------------------------
# 声明树 → OCCT 解析形状
# ---------------------------------------------------------------------------
def _opct():
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeSphere,
    )
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Common
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf
    return locals()



# ---------------------------------------------------------------------------
# 声明引用解析(与生成器同语义):{"$":"size[0]"} · {"$":"size:min"} ·
#   {"$part":"<资产名>","size_index":i} · {"ratio_of":{"$part":...},"ratio":k}
# ---------------------------------------------------------------------------
class DeclResolver:
    def __init__(self, assets, member_sizes=None, part_sizes=None):
        # assets: {资产名: resolved_params};member_sizes: {成员 id: [sx,sy,sz](米)}
        # part_sizes: {visual-map part_id: [sx,sy,sz](米)}——**权威口径**(生成器同款)
        self.assets = assets
        self.member_sizes = member_sizes or {}
        self.part_sizes = part_sizes or {}

    def value(self, ref, own_size, own_name=""):
        if ref is None:
            return None
        if isinstance(ref, (int, float)):
            return float(ref)
        if isinstance(ref, list):
            return [self.value(x, own_size, own_name) for x in ref]
        if not isinstance(ref, dict):
            return None
        if "$" in ref:
            spec = str(ref["$"])
            if spec == "size:min":
                return min(own_size) if own_size else None
            if spec == "size:max":
                return max(own_size) if own_size else None
            if spec.startswith("size["):
                i = int(spec[5:spec.index("]")])
                return own_size[i] if own_size and i < len(own_size) else None
            return None
        if "$part" in ref:
            name = ref["$part"]
            i = int(ref.get("size_index", 0))
            # ★ 先查资产表,再查**成员尺寸表**($part 可能指的是空间成员而非资产文件;
            #   实测 x_screw 是成员 ⇒ 只查资产会返回 None ⇒ 螺母座的孔径解析不出来)
            # ★ 权威:visual-map 的 part 尺寸(生成器 resolve_size 同款口径)
            psz = self.part_sizes.get(name)
            if psz and i < len(psz):
                return psz[i]
            other = self.assets.get(name, {})
            osz = other.get("size") or []
            if i < len(osz):
                return osz[i]
            msz = self.member_sizes.get(name) or []
            if i < len(msz):
                return msz[i]
            return None
        if "ratio_of" in ref:
            base = self.value(ref["ratio_of"], own_size, own_name)
            return base * float(ref.get("ratio", 1.0)) if base is not None else None
        return None


def _gen():
    """导入资产生成器(只取其**截面/几何函数**)⇒ 精确档与面片档**构造同源**。
    ★ 不重新实现轮廓:重写一遍就会出现"解析体 ≠ 面片体"(实测 bench 差 28%)。"""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "tools", "gen_mesh_parts.py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("_gen_mesh_parts", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_analytic(tree, params, radius_mm=3.5, resolver=None, own_name=""):
    """按算子构造解析形状(返回 OCCT shape 或 None=该算子无解析等价 ⇒ 走面片兜底)。"""
    O = _opct()
    if not tree:
        return None, "无声明树"
    op = tree.get("op")
    size = [float(x) * MM for x in (params.get("size") or [0, 0, 0])]
    sx, sy, sz = size

    def box(dx, dy, dz, cx=0.0, cy=0.0, cz=0.0):
        return O["BRepPrimAPI_MakeBox"](
            O["gp_Pnt"](cx - dx / 2, cy - dy / 2, cz - dz / 2), dx, dy, dz
        ).Shape()

    def cyl(axis, dia, length, cx=0.0, cy=0.0, cz=0.0):
        d = {"z": (0, 0, 1), "x": (1, 0, 0), "y": (0, 1, 0)}[axis]
        ax = O["gp_Ax2"](
            O["gp_Pnt"](cx, cy, cz),
            O["gp_Dir"](*d),
        )
        return O["BRepPrimAPI_MakeCylinder"](ax, dia / 2.0, length).Shape()

    if op == "rounded_box":
        # 盒 + 12 边圆角 ⇒ 真平面 + 真圆角面(圆柱面)
        # ★ 半径必须**与生成器同口径夹紧**:r = min(radius, min(half)*0.95)
        #   (薄件上 3.5mm 圆角几何不成立 ⇒ OCCT 圆角失败 ⇒ 退回方盒 ⇒ 体积偏大 33%)
        half = [sx / 2.0, sy / 2.0, sz / 2.0]
        radius_mm = min(radius_mm, min(half) * 0.95)
        shape = box(sx, sy, sz)
        try:
            from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
            from OCP.TopExp import TopExp_Explorer
            from OCP.TopAbs import TopAbs_EDGE
            from OCP.TopoDS import TopoDS
            mk = BRepFilletAPI_MakeFillet(shape)
            exp = TopExp_Explorer(shape, TopAbs_EDGE)
            n = 0
            while exp.More():
                # ★ 边要先下转成 TopoDS_Edge(直接传 Shape 会类型不匹配)
                mk.Add(float(radius_mm), TopoDS.Edge(exp.Current()))
                n += 1
                exp.Next()
            if n:
                shape = mk.Shape()
            return shape, f"圆角盒(解析:盒+{n} 边圆角 r={radius_mm:.2f}mm)"
        except Exception as e:  # 圆角失败 ⇒ 退回方盒(仍是解析面)
            return shape, f"圆角盒(解析:盒;圆角未施加 {e})"

    if op == "cylinder":
        axis = tree.get("axis", "z")
        R = resolver or DeclResolver({})
        own = [x for x in (params.get("size") or [])]   # ★ 真源单位是米;换算只做一次
        dia = R.value(tree.get("diameter"), own, own_name)
        length = R.value(tree.get("length"), own, own_name)
        if dia is None or length is None:
            return None, "圆柱:声明缺直径/长度引用"
        dia *= MM; length *= MM
        return cyl(axis, dia, length), f"圆柱(解析:∅{dia:.1f}×{length:.1f}mm)"

    if op == "washer":
        axis = tree.get("axis", "z")
        R = resolver or DeclResolver({})
        own = [x for x in (params.get("size") or [])]   # ★ 真源单位是米;换算只做一次
        od = R.value(tree.get("od"), own, own_name)
        idm = R.value(tree.get("id"), own, own_name)
        h = R.value(tree.get("h"), own, own_name)
        if od is None or idm is None or h is None:
            return None, "带孔件:声明缺 od/id/h 引用"
        od *= MM; idm *= MM; h *= MM
        outer = cyl(axis, od, h)
        inner = cyl(axis, idm, h * 1.2, cz=-h * 0.1 if axis == "z" else 0.0)
        return O["BRepAlgoAPI_Cut"](outer, inner).Shape(), f"带孔件(解析:∅{od:.1f}-∅{idm:.1f}×{h:.1f}mm)"

    if op == "threaded_rod":
        axis = tree.get("axis", "z")
        R = resolver or DeclResolver({})
        own = [x for x in (params.get("size") or [])]   # ★ 真源单位是米;换算只做一次
        dia = R.value(tree.get("diameter"), own, own_name)
        length = R.value(tree.get("length"), own, own_name)
        if dia is None or length is None:
            return None, "丝杠:声明缺直径/长度引用"
        dia *= MM; length *= MM
        # 诚实边界:螺纹**相位/牙型不解析表达**,精确档给**光杆圆柱**(真圆柱面)
        return cyl(axis, dia, length), f"丝杠(解析:光杆圆柱 ∅{dia:.1f}×{length:.1f}mm;螺纹牙型未解析表达)"

    if op == "shell":
        wall = float(tree.get("wall") or 0.003) * MM
        outer = box(sx, sy, sz)
        inner = box(max(sx - 2 * wall, 1), max(sy - 2 * wall, 1), max(sz - 2 * wall, 1))
        shape = O["BRepAlgoAPI_Cut"](outer, inner).Shape()
        win = tree.get("window")
        if win:
            w = float(win.get("w", 0)) * MM
            h = float(win.get("h", 0)) * MM
            cz = float(win.get("cz", 0)) * MM
            cut = box(w, h, 2 * wall, cx=-sx / 2 + w / 2, cz=cz)
            shape = O["BRepAlgoAPI_Cut"](shape, cut).Shape()
        return shape, f"薄壁壳(解析:盒−内腔 壁厚{wall:.1f}mm)"

    if op == "bench":
        # ★ 工作台 = 台面 + 四腿 + 搁板 + 两道横撑(生成器同构成;之前写成"盒−腔"
        #   ⇒ 解析体与面片体**不是同一个形状**,实测体积差 28% ⇒ E2 抓出)
        gen = _gen()
        top_t = 0.04 * MM
        leg = 0.05 * MM
        inset = 0.06 * MM
        leg_h = sz - top_t
        half_w, half_d = sx / 2.0, sy / 2.0
        parts = []
        parts.append(box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0))
        for sgx in (-1, 1):
            for sgy in (-1, 1):
                parts.append(box(leg, leg, leg_h,
                                 cx=sgx * (half_w - inset - leg / 2.0),
                                 cy=sgy * (half_d - inset - leg / 2.0),
                                 cz=0.0))
        parts.append(box(sx - 2 * inset, sy - 2 * inset, 0.02 * MM, cz=leg_h * 0.38))
        for sgy in (-1, 1):
            parts.append(box(sx - 2 * inset, leg * 0.6, leg * 0.6,
                             cy=sgy * (half_d - inset - leg / 2.0), cz=leg_h * 0.69))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台(解析:台面+四腿+搁板+两道横撑,{len(parts)} 块)"

    if op == "bed_shell":
        # 台面 = 上面板(厚) + 裙板(薄)一圈,底面开放
        top_t = float(tree.get("top") or 0.008) * MM
        wall = float(tree.get("wall") or 0.003) * MM
        parts = [box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0)]
        hh = sz - top_t
        parts.append(box(sx, wall, hh, cy=-(sy / 2.0 - wall / 2.0)))
        parts.append(box(sx, wall, hh, cy=(sy / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=-(sx / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=(sx / 2.0 - wall / 2.0)))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台面(解析:上面板 {top_t:.0f}mm + 裙板 {wall:.0f}mm,底面开放)"

    if op == "frame":
        # ★ 型材框架(12 根铝型材梁):**解析构造与生成器的 profile_frame 未对齐**
        #   (实测体积 3.89M vs 声明 14.73M mm³,差 3.8× ⇒ 疑似部分梁的截面/方向构造失败)
        #   ⇒ 按纪律**不冒充解析等价** ⇒ 走面片兜底(已是登记的诚实边界)。
        return None, "型材框架:解析构造与生成器形状未对齐(体积差 3.8×)⇒ 走面片兜底"

    if op == "shell":
        wall = float(tree.get("wall") or 0.003) * MM
        outer = box(sx, sy, sz)
        inner = box(max(sx - 2 * wall, 1), max(sy - 2 * wall, 1), max(sz - 2 * wall, 1))
        shape = O["BRepAlgoAPI_Cut"](outer, inner).Shape()
        win = tree.get("window")
        if win:
            w = float(win.get("w", 0)) * MM
            h = float(win.get("h", 0)) * MM
            cz = float(win.get("cz", 0)) * MM
            cut = box(w, h, 2 * wall, cx=-sx / 2 + w / 2, cz=cz)
            shape = O["BRepAlgoAPI_Cut"](shape, cut).Shape()
        return shape, f"薄壁壳(解析:盒−内腔 壁厚{wall:.1f}mm)"

    if op == "bench":
        # ★ 工作台 = 台面 + 四腿 + 搁板 + 两道横撑(生成器同构成;之前写成"盒−腔"
        #   ⇒ 解析体与面片体**不是同一个形状**,实测体积差 28% ⇒ E2 抓出)
        gen = _gen()
        top_t = 0.04 * MM
        leg = 0.05 * MM
        inset = 0.06 * MM
        leg_h = sz - top_t
        half_w, half_d = sx / 2.0, sy / 2.0
        parts = []
        parts.append(box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0))
        for sgx in (-1, 1):
            for sgy in (-1, 1):
                parts.append(box(leg, leg, leg_h,
                                 cx=sgx * (half_w - inset - leg / 2.0),
                                 cy=sgy * (half_d - inset - leg / 2.0),
                                 cz=0.0))
        parts.append(box(sx - 2 * inset, sy - 2 * inset, 0.02 * MM, cz=leg_h * 0.38))
        for sgy in (-1, 1):
            parts.append(box(sx - 2 * inset, leg * 0.6, leg * 0.6,
                             cy=sgy * (half_d - inset - leg / 2.0), cz=leg_h * 0.69))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台(解析:台面+四腿+搁板+两道横撑,{len(parts)} 块)"

    if op == "bed_shell":
        # 台面 = 上面板(厚) + 裙板(薄)一圈,底面开放
        top_t = float(tree.get("top") or 0.008) * MM
        wall = float(tree.get("wall") or 0.003) * MM
        parts = [box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0)]
        hh = sz - top_t
        parts.append(box(sx, wall, hh, cy=-(sy / 2.0 - wall / 2.0)))
        parts.append(box(sx, wall, hh, cy=(sy / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=-(sx / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=(sx / 2.0 - wall / 2.0)))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台面(解析:上面板 {top_t:.0f}mm + 裙板 {wall:.0f}mm,底面开放)"

    if op == "frame":
        # ★ 型材框架:**严格照生成器 profile_frame 的构造**(四立柱 + 顶/底各四道横梁,
        #   截面 alu_profile)⇒ 解析体与面片体**同一形状**(先前用近似方梁 ⇒ 体积差 15×)
        leg_m = float(tree.get("leg") or 0.04)
        leg = leg_m * MM
        hw = sx / 2.0 - leg / 2.0
        hd = sy / 2.0 - leg / 2.0
        hh = sz / 2.0
        gen = _gen()
        prof = None
        if gen is not None:
            try:
                prof = [(x * MM, y * MM) for (x, y) in gen.alu_profile(leg_m)]
            except Exception:
                prof = None
        if prof is None:
            return None, "型材框架:取不到 alu_profile 截面(生成器不可导入)⇒ 走面片兜底"
        try:
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
            from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
            from OCP.gp import gp_Pnt, gp_Vec

            def prism(pts2d, axis, length, off):
                """pts2d 截面 + 拉伸轴(与生成器 extrude_profile 同口径) + 中心偏移。"""
                poly = BRepBuilderAPI_MakePolygon()
                half = length / 2.0
                for (u, v) in pts2d:
                    if axis == "z":
                        poly.Add(gp_Pnt(off[0] + u, off[1] + v, off[2] - half))
                    elif axis == "x":
                        poly.Add(gp_Pnt(off[0] - half, off[1] + u, off[2] + v))
                    else:
                        poly.Add(gp_Pnt(off[0] + u, off[1] - half, off[2] + v))
                poly.Close()
                face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
                vec = {"z": (0, 0, length), "x": (length, 0, 0), "y": (0, length, 0)}[axis]
                return BRepPrimAPI_MakePrism(face, gp_Vec(*vec)).Shape()

            segs = []
            # 四立柱(沿 z,全高)
            for sxg in (-1.0, 1.0):
                for syg in (-1.0, 1.0):
                    segs.append(("z", sz, (sxg * hw, syg * hd, 0.0)))
            # 顶/底:前后沿 x(沿 y 的截面),左右沿 y(沿 x 的截面)
            for zz in (-hh + leg / 2.0, hh - leg / 2.0):
                for syg in (-1.0, 1.0):
                    segs.append(("x", sx - 2 * leg, (0.0, syg * hd, zz)))
                for sxg in (-1.0, 1.0):
                    segs.append(("y", sy - 2 * leg, (sxg * hw, 0.0, zz)))
            shp = prism(prof, *segs[0])
            for sg in segs[1:]:
                shp = O["BRepAlgoAPI_Fuse"](shp, prism(prof, *sg)).Shape()
            return shp, f"型材框架(解析:铝型材截面 {len(prof)} 点 × {len(segs)} 根)"
        except Exception as e:
            return None, f"型材框架:解析构造失败({e})⇒ 走面片兜底"

    if op == "shell":
        wall = float(tree.get("wall") or 0.003) * MM
        outer = box(sx, sy, sz)
        inner = box(max(sx - 2 * wall, 1), max(sy - 2 * wall, 1), max(sz - 2 * wall, 1))
        shape = O["BRepAlgoAPI_Cut"](outer, inner).Shape()
        win = tree.get("window")
        if win:
            w = float(win.get("w", 0)) * MM
            h = float(win.get("h", 0)) * MM
            cz = float(win.get("cz", 0)) * MM
            cut = box(w, h, 2 * wall, cx=-sx / 2 + w / 2, cz=cz)
            shape = O["BRepAlgoAPI_Cut"](shape, cut).Shape()
        return shape, f"薄壁壳(解析:盒−内腔 壁厚{wall:.1f}mm)"

    if op == "bench":
        # ★ 工作台 = 台面 + 四腿 + 搁板 + 两道横撑(生成器同构成;之前写成"盒−腔"
        #   ⇒ 解析体与面片体**不是同一个形状**,实测体积差 28% ⇒ E2 抓出)
        gen = _gen()
        top_t = 0.04 * MM
        leg = 0.05 * MM
        inset = 0.06 * MM
        leg_h = sz - top_t
        half_w, half_d = sx / 2.0, sy / 2.0
        parts = []
        parts.append(box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0))
        for sgx in (-1, 1):
            for sgy in (-1, 1):
                parts.append(box(leg, leg, leg_h,
                                 cx=sgx * (half_w - inset - leg / 2.0),
                                 cy=sgy * (half_d - inset - leg / 2.0),
                                 cz=0.0))
        parts.append(box(sx - 2 * inset, sy - 2 * inset, 0.02 * MM, cz=leg_h * 0.38))
        for sgy in (-1, 1):
            parts.append(box(sx - 2 * inset, leg * 0.6, leg * 0.6,
                             cy=sgy * (half_d - inset - leg / 2.0), cz=leg_h * 0.69))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台(解析:台面+四腿+搁板+两道横撑,{len(parts)} 块)"

    if op == "bed_shell":
        # 台面 = 上面板(厚) + 裙板(薄)一圈,底面开放
        top_t = float(tree.get("top") or 0.008) * MM
        wall = float(tree.get("wall") or 0.003) * MM
        parts = [box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0)]
        hh = sz - top_t
        parts.append(box(sx, wall, hh, cy=-(sy / 2.0 - wall / 2.0)))
        parts.append(box(sx, wall, hh, cy=(sy / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=-(sx / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=(sx / 2.0 - wall / 2.0)))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台面(解析:上面板 {top_t:.0f}mm + 裙板 {wall:.0f}mm,底面开放)"

    if op == "frame":
        # ★ 型材框架:解析拉伸与生成器的 profile_frame **不是同一个形状**(实测体积差 15×:
        #   解析 11,392 cm³ vs 资产 749 cm³)⇒ 按纪律**不冒充解析等价** ⇒ 走面片兜底。
        #   (另:铝型材棱柱拉伸在本 OCCT 版本会段错误)
        return None, "型材框架:解析形状与生成器不一致(体积差 15×)⇒ 走面片兜底"

    if op == "shell":
        wall = float(tree.get("wall") or 0.003) * MM
        outer = box(sx, sy, sz)
        inner = box(max(sx - 2 * wall, 1), max(sy - 2 * wall, 1), max(sz - 2 * wall, 1))
        shape = O["BRepAlgoAPI_Cut"](outer, inner).Shape()
        win = tree.get("window")
        if win:
            w = float(win.get("w", 0)) * MM
            h = float(win.get("h", 0)) * MM
            cz = float(win.get("cz", 0)) * MM
            cut = box(w, h, 2 * wall, cx=-sx / 2 + w / 2, cz=cz)
            shape = O["BRepAlgoAPI_Cut"](shape, cut).Shape()
        return shape, f"薄壁壳(解析:盒−内腔 壁厚{wall:.1f}mm)"

    if op == "bench":
        # ★ 工作台 = 台面 + 四腿 + 搁板 + 两道横撑(生成器同构成;之前写成"盒−腔"
        #   ⇒ 解析体与面片体**不是同一个形状**,实测体积差 28% ⇒ E2 抓出)
        gen = _gen()
        top_t = 0.04 * MM
        leg = 0.05 * MM
        inset = 0.06 * MM
        leg_h = sz - top_t
        half_w, half_d = sx / 2.0, sy / 2.0
        parts = []
        parts.append(box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0))
        for sgx in (-1, 1):
            for sgy in (-1, 1):
                parts.append(box(leg, leg, leg_h,
                                 cx=sgx * (half_w - inset - leg / 2.0),
                                 cy=sgy * (half_d - inset - leg / 2.0),
                                 cz=0.0))
        parts.append(box(sx - 2 * inset, sy - 2 * inset, 0.02 * MM, cz=leg_h * 0.38))
        for sgy in (-1, 1):
            parts.append(box(sx - 2 * inset, leg * 0.6, leg * 0.6,
                             cy=sgy * (half_d - inset - leg / 2.0), cz=leg_h * 0.69))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台(解析:台面+四腿+搁板+两道横撑,{len(parts)} 块)"

    if op == "bed_shell":
        # 台面 = 上面板(厚) + 裙板(薄)一圈,底面开放
        top_t = float(tree.get("top") or 0.008) * MM
        wall = float(tree.get("wall") or 0.003) * MM
        parts = [box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0)]
        hh = sz - top_t
        parts.append(box(sx, wall, hh, cy=-(sy / 2.0 - wall / 2.0)))
        parts.append(box(sx, wall, hh, cy=(sy / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=-(sx / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=(sx / 2.0 - wall / 2.0)))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台面(解析:上面板 {top_t:.0f}mm + 裙板 {wall:.0f}mm,底面开放)"

    if op == "frame":
        # ★ 型材框架(12 根铝型材梁):解析拉伸在本 OCP 版本**段错误**(实测 lab-thermal)⇒
        #   不冒充解析等价 ⇒ **走面片兜底**(诚实:精确档只覆盖能保证同形的那部分)。
        return None, "型材框架:解析拉伸在本版本不稳定(实测段错误)⇒ 走面片兜底"

    if op == "shell":
        wall = float(tree.get("wall") or 0.003) * MM
        outer = box(sx, sy, sz)
        inner = box(max(sx - 2 * wall, 1), max(sy - 2 * wall, 1), max(sz - 2 * wall, 1))
        shape = O["BRepAlgoAPI_Cut"](outer, inner).Shape()
        win = tree.get("window")
        if win:
            w = float(win.get("w", 0)) * MM
            h = float(win.get("h", 0)) * MM
            cz = float(win.get("cz", 0)) * MM
            cut = box(w, h, 2 * wall, cx=-sx / 2 + w / 2, cz=cz)
            shape = O["BRepAlgoAPI_Cut"](shape, cut).Shape()
        return shape, f"薄壁壳(解析:盒−内腔 壁厚{wall:.1f}mm)"

    if op == "bench":
        # ★ 工作台 = 台面 + 四腿 + 搁板 + 两道横撑(生成器同构成;之前写成"盒−腔"
        #   ⇒ 解析体与面片体**不是同一个形状**,实测体积差 28% ⇒ E2 抓出)
        gen = _gen()
        top_t = 0.04 * MM
        leg = 0.05 * MM
        inset = 0.06 * MM
        leg_h = sz - top_t
        half_w, half_d = sx / 2.0, sy / 2.0
        parts = []
        parts.append(box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0))
        for sgx in (-1, 1):
            for sgy in (-1, 1):
                parts.append(box(leg, leg, leg_h,
                                 cx=sgx * (half_w - inset - leg / 2.0),
                                 cy=sgy * (half_d - inset - leg / 2.0),
                                 cz=0.0))
        parts.append(box(sx - 2 * inset, sy - 2 * inset, 0.02 * MM, cz=leg_h * 0.38))
        for sgy in (-1, 1):
            parts.append(box(sx - 2 * inset, leg * 0.6, leg * 0.6,
                             cy=sgy * (half_d - inset - leg / 2.0), cz=leg_h * 0.69))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台(解析:台面+四腿+搁板+两道横撑,{len(parts)} 块)"

    if op == "bed_shell":
        # 台面 = 上面板(厚) + 裙板(薄)一圈,底面开放
        top_t = float(tree.get("top") or 0.008) * MM
        wall = float(tree.get("wall") or 0.003) * MM
        parts = [box(sx, sy, top_t, cz=sz / 2.0 - top_t / 2.0)]
        hh = sz - top_t
        parts.append(box(sx, wall, hh, cy=-(sy / 2.0 - wall / 2.0)))
        parts.append(box(sx, wall, hh, cy=(sy / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=-(sx / 2.0 - wall / 2.0)))
        parts.append(box(wall, sy - 2 * wall, hh, cx=(sx / 2.0 - wall / 2.0)))
        shp = parts[0]
        for p in parts[1:]:
            shp = O["BRepAlgoAPI_Fuse"](shp, p).Shape()
        return shp, f"工作台面(解析:上面板 {top_t:.0f}mm + 裙板 {wall:.0f}mm,底面开放)"

    if op == "frame":
        # ★ 型材框架:四立柱 + 顶/底横梁,截面 = 铝型材(生成器同款 alu_profile)
        #   之前用方梁近似 ⇒ 与面片体形状不同(实测体积差 22%)
        leg_m = float(tree.get("leg") or 0.04)
        leg = leg_m * MM
        gen = _gen()
        prof = None
        if gen is not None:
            try:
                prof = [(x * MM, y * MM) for (x, y) in gen.alu_profile(leg_m)]
            except Exception:
                prof = None
        if prof is None:
            prof = [(-leg / 2, -leg / 2), (leg / 2, -leg / 2), (leg / 2, leg / 2), (-leg / 2, leg / 2)]
        try:
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
            from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
            from OCP.gp import gp_Pnt, gp_Vec

            def prism_along(p0, direction, length):
                poly = BRepBuilderAPI_MakePolygon()
                for (px, py) in prof:
                    poly.Add(gp_Pnt(p0[0] + px, p0[1] + py, p0[2]))
                poly.Close()
                face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
                return BRepPrimAPI_MakePrism(face, gp_Vec(*[d * length for d in direction])).Shape()

            segs = []
            for dx in (-sx / 2 + leg / 2, sx / 2 - leg / 2):
                for dy in (-sy / 2 + leg / 2, sy / 2 - leg / 2):
                    segs.append(((-sx / 2 + leg / 2, dy, -sz / 2 + leg / 2), (0, 0, 1), sz - leg))
            for z in (-sz / 2 + leg / 2, sz / 2 - leg / 2):
                segs.append(((-sx / 2 + leg / 2, -sy / 2 + leg / 2, z), (1, 0, 0), sx - 2 * leg))
                segs.append(((-sx / 2 + leg / 2, sy / 2 - leg / 2, z), (1, 0, 0), sx - 2 * leg))
                segs.append(((-sx / 2 + leg / 2, -sy / 2 + leg / 2, z), (0, 1, 0), sy - 2 * leg))
                segs.append(((sx / 2 - leg / 2, -sy / 2 + leg / 2, z), (0, 1, 0), sy - 2 * leg))
            shp = prism_along(*segs[0])
            for sg in segs[1:]:
                shp = O["BRepAlgoAPI_Fuse"](shp, prism_along(*sg)).Shape()
            return shp, f"型材框架(解析:铝型材截面 {len(prof)} 点 × {len(segs)} 根)"
        except Exception as e:
            return None, f"型材框架:解析拉伸失败({e})"

    if op == "extrude_rail":
        # ★ 直线导轨/带条:12 点折线截面(底座+双腰+滚珠沟槽)沿轴拉伸 ⇒ **解析面**(平面拉伸体)
        #   截面点集与生成器 tools/gen_mesh_parts.py 的 rail_profile() **同一口径**
        #   (否则"精确档"与"面片档"就不是同一个形体 ⇒ E2 体积对账会红)。
        axis = tree.get("axis", "x")
        li = int(tree.get("length_i", 0))
        ci = tree.get("cross_i")
        own_m = [x for x in (params.get("size") or [])]
        if len(own_m) < 3:
            return None, "导轨:声明缺尺寸"
        L = own_m[li] * MM
        if ci:
            cw = own_m[int(ci[0])] * MM
            ch = own_m[int(ci[1])] * MM
        else:
            others = [own_m[i] * MM for i in range(3) if i != li]
            cw = ch = max(others)
        gen = _gen()
        if gen is not None:
            # ★ 生成器的截面函数吃**米**;这里传米、取回后再放大到 mm
            #   (之前传 mm ⇒ 截面大 1000× ⇒ 体积大 10^6 倍 ⇒ E2 对账抓出)
            pts2d = [(x * MM, y * MM) for (x, y) in gen.rail_profile(cw / MM, ch / MM)]
        else:
            w, h = cw / 2.0, ch / 2.0
            groove_w, waist = w * 0.62, h * 0.28
            pts2d = [
                (-w, -h), (w, -h), (w, -h + waist), (groove_w, -h + waist * 1.3),
                (groove_w, h - waist * 1.3), (w, h - waist), (w, h), (-w, h),
                (-w, h - waist), (-groove_w, h - waist * 1.3), (-groove_w, -h + waist * 1.3),
                (-w, -h + waist),
            ]
        try:
            from OCP.BRepBuilderAPI import (
                BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace,
                BRepBuilderAPI_MakeWire,
            )
            from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
            from OCP.gp import gp_Pnt
            # ★ 截面必须摆在**垂直于挤出轴**的平面上(之前统一放在 XY ⇒ 沿 x/y 挤出时
            #   形状退化、体积算成 0 ⇒ 实测踩过)。
            def to3(px, py):
                if axis == "x":
                    return gp_Pnt(0.0, px, py)
                if axis == "y":
                    return gp_Pnt(px, 0.0, py)
                return gp_Pnt(px, py, 0.0)
            poly = BRepBuilderAPI_MakePolygon()
            for (px, py) in pts2d:
                poly.Add(to3(px, py))
            poly.Close()
            face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
            vec = {"x": (L, 0, 0), "y": (0, L, 0), "z": (0, 0, L)}[axis]
            from OCP.gp import gp_Vec
            prism = BRepPrimAPI_MakePrism(face, gp_Vec(*vec)).Shape()
            return prism, f"导轨(解析:12 点截面拉伸 长{L:.0f}mm 截面{cw:.0f}×{ch:.0f}mm)"
        except Exception as e:
            return None, f"导轨:解析拉伸失败({e})"

    if op == "fan":
        # ★ 风机的叶片没有解析等价(筒体只是近似)⇒ 走面片兜底,避免"解析体 ≠ 面片体"
        return None, "风机:叶片无解析等价 ⇒ 走面片兜底"

    return None, f"算子 {op} 无解析等价 ⇒ 走面片兜底"


def radius_from_note(note):
    m = re.search(r"倒角\s*([0-9.]+)\s*mm", note or "")
    return float(m.group(1)) if m else 3.5


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--index")
    ap.add_argument("--out")
    args = ap.parse_args()

    app = args.app
    app_dir = os.path.join(ROOT, "apps", app)
    index_path = args.index or os.path.join(ROOT, "artifacts", app, "csg-tree.json")
    out_path = args.out or os.path.join(ROOT, "artifacts", app, "assembly-exact.step")

    index = json.load(open(index_path, encoding="utf-8"))
    members = index.get("members", [])

    from OCP.TopoDS import TopoDS_Compound, TopoDS_Builder
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.STEPControl import STEPControl_Writer, STEPControl_StepModelType

    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)

    # 资产尺寸表(供 $part 跨件引用用)
    import glob as _g
    assets = {}
    for af in _g.glob(os.path.join(app_dir, "assets", "meshes", "*.mesh.json")):
        try:
            ad = json.load(open(af, encoding="utf-8"))
        except Exception:
            continue
        gg = (ad.get("provenance") or {}).get("generation") or {}
        assets[os.path.splitext(os.path.basename(af))[0]] = gg.get("resolved_params") or {}
    # 成员尺寸表(米):$part 引用可能指向空间成员(如 x_screw 是成员不是资产)
    member_sizes = {}
    _space_files = list(_g.glob(os.path.join(app_dir, "space", "*.json")))
    if _space_files:
        try:
            # ★ 取**成员最多**的空间文件(字典序会取到 gear-train-A ⇒ 成员表缺 x_screw)
            def _nm(f):
                try:
                    return len(json.load(open(f, encoding="utf-8")).get("members", []))
                except Exception:
                    return -1
            _pick = max(_space_files, key=_nm)
            _sp = json.load(open(_pick, encoding="utf-8"))
            for _m in _sp.get("members", []):
                _a = _m.get("attrs", {})
                try:
                    member_sizes[_m["id"]] = [float(_a[f"geom_size_{k}"]["value"]) for k in "xyz"]
                except Exception:
                    pass
        except Exception:
            pass
    # ★ part 尺寸表(权威):生成器同款 resolve_size(part, geoms)
    part_sizes = {}
    try:
        gen = _gen()
        _vm = json.load(open(os.path.join(app_dir, "catalog", "visual-map.json"), encoding="utf-8"))
        _geoms = gen.member_geoms(_sp) if gen is not None and "_sp" in dir() else {}
        if gen is None:
            _geoms = {}
            for _m in (_sp or {}).get("members", []):
                _a = _m.get("attrs", {})
                if "geom_shape" in _a:
                    _geoms[_m["id"]] = (str(_a["geom_shape"]["value"]).lower(),
                                        [float(_a[f"geom_size_{k}"]["value"]) for k in "xyz"])
        for _p in _vm.get("parts", []):
            _sz = gen.resolve_size(_p, _geoms) if gen is not None else None
            if _sz:
                part_sizes[_p.get("part_id", "")] = _sz
    except Exception:
        part_sizes = {}
    resolver = DeclResolver(assets, member_sizes, part_sizes)

    stats = {"analytic": 0, "faceted": 0, "notes": [], "members": 0}
    shapes = []  # (member_id, shape, color, placement)

    for m in members:
        src = m.get("geometry_source", "")
        if not src.startswith("asset-mesh"):
            continue  # CSG/包络件走既有装配轨
        mp = re.search(r"asset-mesh\(([^;]+);", src)
        if not mp:
            continue
        rel = mp.group(1).strip()
        apath = os.path.join(app_dir, rel)
        if not os.path.exists(apath):
            stats["notes"].append(f"{m['member_id']}: 资产文件缺失 {rel}")
            continue
        adoc = json.load(open(apath, encoding="utf-8"))
        gen = (adoc.get("provenance") or {}).get("generation") or {}
        tree = gen.get("tree") or {}
        params = gen.get("resolved_params") or {}
        note = (adoc.get("provenance") or {}).get("note", "")
        radius = radius_from_note(note)
        own_name = os.path.splitext(os.path.basename(apath))[0]
        shape, how = build_analytic(tree, params, radius, resolver, own_name)
        if shape is None:
            stats["faceted"] += 1
            stats["notes"].append(f"{m['member_id']}: {how}")
            continue
        stats["analytic"] += 1
        stats["notes"].append(f"{m['member_id']}: {how}")
        # ★ 逐件体积:精确档实体体积 vs 声明解析体积(同一棵树的解析式)⇒ E2 对账
        try:
            from OCP.BRepGProp import BRepGProp
            from OCP.GProp import GProp_GProps
            gp = GProp_GProps()
            BRepGProp.VolumeProperties_s(shape, gp)
            v_exact = gp.Mass()
        except Exception:
            v_exact = None
        v_decl = None
        try:
            v_decl = float(params.get("volume_m3")) * 1e9  # m³ ⇒ mm³
        except Exception:
            v_decl = None
        stats.setdefault("volumes", []).append({
            "member_id": m["member_id"],
            "exact_mm3": v_exact,
            "declared_mm3": v_decl,
            "rel_err": (abs(v_exact - v_decl) / v_decl) if (v_exact and v_decl) else None,
            "how": how,
        })
        # ⚠ **2026-12-23 已回退一次「注入 visual-map 零件级位置」的尝试**:
        #   根因是**粒度不同**(精确档画的是**成员包络** · visual-map 写的是**零件**)
        #   ⇒ 两者混用会让子件被施加两次变换 ⇒ 详见 ADR-0066 §3.3(登记为已知缺口)
        shapes.append((m["member_id"], shape, m.get("color_rgb", [0.6, 0.6, 0.6]), m.get("placement") or {}))

    if not shapes:
        print(f"exact: {app} 没有可解析化的资产件")
        return 1

    # ---- 装配：局部几何 + 局部变换 ⇒ 嵌套复合(与 M5 同口径) ----
    from OCP.TopLoc import TopLoc_Location
    by_id = {mid: (sh, col, pl) for mid, sh, col, pl in shapes}

    def loc_of(pl):
        # 直接给变换(而不是 Location):BRepBuilderAPI_Transform 需要 Trsf
        t = gp_Trsf()
        off = pl.get("offset_m") or [0, 0, 0]
        t.SetTranslation(gp_Vec(off[0] * MM, off[1] * MM, off[2] * MM))
        return t

    def compound_of(mid, depth=0):
        """成员 → 复合体:**自身形状 + 各子件(各自按**世界位置**变换后并入)**。
        ★ 自身形状不能丢(丢了大件会消失 ⇒ 体积对账立刻能抓到)。
        ★★ **2026-12-23 修(根因)**:
          (a) **自身形状原先恒等在原点** ⇒ 自身 placement 从不应用 ⇒ 根成员(如 machine)
              的件全落在原点 ⇒ 与渲染通道(读 visual-map)对不上;
          (b) 子件原先用 `offset_m`(**相对父的局部偏移**)当世界变换 ⇒ 全错;
          ⇒ ★ 正确口径 = **visual-map 的零件级世界位置**(`parts[].offset`,已是世界坐标)
          ⇒ ★ 与渲染通道同口径(obs.rs:2166-2175 的 `c = base + offset`)⇒ 两者必须一致。"""
        sh, col, pl = by_id[mid]
        kids = [
            c for c, (_, _, p) in by_id.items()
            if (p or {}).get("parent") == mid
        ]
        parts = [sh]  # 自身(父级施加它的 offset)
        for k in kids:
            kcomp = compound_of(k)
            _, _, kpl = by_id[k]
            t = BRepBuilderAPI_Transform(kcomp, loc_of(kpl), True)
            parts.append(t.Shape())
        c = TopoDS_Compound()
        builder.MakeCompound(c)
        for p in parts:
            builder.Add(c, p)
        return c

    roots = [mid for mid, (_, _, p) in by_id.items() if not (p or {}).get("parent") or (p or {}).get("parent") not in by_id]
    for r in roots:
        builder.Add(comp, compound_of(r))

    # ---- 可打印网格:解析体 ⇒ 网格(BRepMesh)⇒ STL(制造用)**比面片版更"真圆"** ----
    mesh_dir = os.path.join(os.path.dirname(out_path), "exact-mesh")
    os.makedirs(mesh_dir, exist_ok=True)
    # ★ 先清空:否则**上一轮的旧网格会冒充本轮**(算子退回面片后,旧文件仍在 ⇒
    #   制造包会选中它 ⇒ 实测 lab 的 rack 就这样混进来,与资产差 15×)
    for _old in os.listdir(mesh_dir):
        if _old.endswith(".stl"):
            try:
                os.remove(os.path.join(mesh_dir, _old))
            except OSError:
                pass
    n_mesh = 0
    try:
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.StlAPI import StlAPI_Writer
        for mid, shp, _col, _pl in shapes:
            BRepMesh_IncrementalMesh(shp, 0.05, False, 0.5, True)
            w = StlAPI_Writer()
            w.ASCIIMode = False
            p_stl = os.path.join(mesh_dir, f"{mid}.stl")
            w.Write(shp, p_stl)
            # ★ **清掉零面积(退化)三角形**：OCCT 的 BRepMesh 在**相切圆柱的缝**处会生成
            #   零面积三角形 ⇒ STL 网格因此"不封闭"(实测 45/75 个精确档成员),
            #   而几何本身没问题(删掉即 watertight、欧拉数 2、**体积完全不变**)。
            #   ⇒ 打印可行性机检(tools/check_printability.py)才能判真实情况。
            try:
                import trimesh as _tm
                import numpy as _np
                _m = _tm.load(p_stl, process=True)
                _a = _m.area_faces
                _keep = _a > 1e-12
                if (~_keep).any():
                    _m2 = _tm.Trimesh(vertices=_m.vertices, faces=_m.faces[_keep], process=True)
                    _m2.export(p_stl, file_type="stl")
                    stats.setdefault("degenerate_faces_removed", {})[mid] = int((~_keep).sum())
            except Exception as _e:
                stats.setdefault("degenerate_cleanup_error", str(_e)[:120])
            n_mesh += 1
        stats["exact_mesh_files"] = n_mesh
        stats["exact_mesh_dir"] = mesh_dir
    except Exception as e:
        stats["exact_mesh_error"] = str(e)[:200]

    # ---- 写 STEP:XCAF(AddShape makeAssembly=True ⇒ NAUO + 层级)· 逐成员颜色 ----
    #   组件按**局部位移**匹配回成员(确定性:位移就是声明的 offset)。
    try:
        from OCP.TDocStd import TDocStd_Document
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
        from OCP.STEPCAFControl import STEPCAFControl_Writer
        from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
        from OCP.TDF import TDF_Label
        from OCP.collections import Sequence_TDF_Label

        doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
        st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
        root_label = st.AddShape(comp, True)

        # 成员 → 其子件(按声明)
        kids_of = {}
        for mid, (_sh, _c, pl) in by_id.items():
            par = (pl or {}).get("parent")
            if par:
                kids_of.setdefault(par, []).append(mid)

        from OCP.TDataStd import TDataStd_Name
        from OCP.TCollection import TCollection_ExtendedString

        def set_name(label, name):
            """给标签命名(成员名)⇒ CAD 装配树里能看到真名,不是 ASSEMBLY/SOLID。"""
            try:
                # ★ 静态 setter + bytes(OCP 这个版本只有这个形态有效;
                #   用 nm.Set()+AddAttribute() 不生效 ⇒ 名字全变 ASSEMBLY/SOLID)
                TDataStd_Name.Set_s(label, TCollection_ExtendedString(name.encode("utf-8")))
            except Exception:
                pass

        _col_cache = {}

        def color_label(col):
            """颜色定义标签(AddColor)——XCAF 的 SetColor 要的是**颜色标签**,不是 Quantity_Color。"""
            if not col or len(col) != 3:
                return None
            key = tuple(round(float(x), 6) for x in col)
            if key in _col_cache:
                return _col_cache[key]
            try:
                qc = Quantity_Color(col[0], col[1], col[2], Quantity_TOC_RGB)
                lab = ct.AddColor(qc)
                _col_cache[key] = lab
                return lab
            except Exception:
                return None

        def set_color(shape_label, col):
            """把颜色挂到**标签**上(SETCOLOR(L, colorL, type))。"""
            lab = color_label(col)
            if lab is None:
                return
            try:
                ct.SetColor(shape_label, lab, XCAFDoc_ColorType.XCAFDoc_ColorSurf)
            except Exception:
                pass

        def color_children(label, mid):
            """label 对应成员 mid 的复合体:分量 1 = 自身(恒等位姿),其余 = 子件(带 offset)。"""
            cs = Sequence_TDF_Label()
            st.GetComponents_s(label, cs)
            n_hit = 0
            kids = kids_of.get(mid, [])
            for i in range(1, cs.Length() + 1):
                cl = cs.Value(i)
                if i == 1:
                    # 自身:位姿恒等 ⇒ 按 mid 直接上色
                    set_color(cl, by_id.get(mid, (None, [0, 0, 0], None))[1])
                    set_name(cl, mid)
                    ref0 = TDF_Label()
                    st.GetReferredShape_s(cl, ref0)
                    if not ref0.IsNull():
                        set_color(ref0, by_id.get(mid, (None, [0, 0, 0], None))[1])
                        set_name(ref0, mid)
                    n_hit += 1
                    continue
                tr = st.GetShape_s(cl).Location().Transformation().TranslationPart()
                got = (tr.X(), tr.Y(), tr.Z())
                for kid in kids:
                    off = (by_id[kid][2] or {}).get("offset_m") or [0, 0, 0]
                    want = (off[0] * MM, off[1] * MM, off[2] * MM)
                    if max(abs(got[k] - want[k]) for k in range(3)) < 1e-6:
                        set_color(cl, by_id[kid][1])
                        set_name(cl, kid)
                        n_hit += 1
                        ref = TDF_Label()
                        st.GetReferredShape_s(cl, ref)
                        if not ref.IsNull():
                            set_color(ref, by_id[kid][1])
                            set_name(ref, kid)
                        color_children(ref if not ref.IsNull() else cl, kid)
                        break
            return n_hit

        def color_roots(root_label, roots_list):
            """顶层:复合体的分量 = 各 root 成员(恒等位姿)⇒ 按顺序匹配。"""
            cs = Sequence_TDF_Label()
            st.GetComponents_s(root_label, cs)
            n_hit = 0
            for i, r in enumerate(roots_list):
                if i >= cs.Length():
                    break
                cl = cs.Value(i + 1)
                set_color(cl, by_id.get(r, (None, [0, 0, 0], None))[1])
                set_name(cl, r)
                n_hit += 1
                ref = TDF_Label()
                st.GetReferredShape_s(cl, ref)
                if not ref.IsNull():
                    set_color(ref, by_id.get(r, (None, [0, 0, 0], None))[1])
                    set_name(ref, r)
                color_children(ref if not ref.IsNull() else cl, r)
            return n_hit

        # ★ 有多个 root(挂接树的根成员可能没有几何)⇒ 逐个上色
        stats["colored_members"] = color_roots(root_label, roots)
        w = STEPCAFControl_Writer()
        w.SetNameMode(True)
        w.SetColorMode(True)
        w.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
        w.Write(out_path)
        stats["colored"] = True
    except Exception as e:
        stats["color_error"] = str(e)[:200]
        w = STEPControl_Writer()
        w.Transfer(comp, STEPControl_StepModelType.STEPControl_AsIs)
        w.Write(out_path)

    stats["members"] = len(shapes)
    report = os.path.join(os.path.dirname(out_path), "assembly-exact.report.json")
    json.dump(stats, open(report, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(
        f"exact: {app} · 解析件 {stats['analytic']} · 兜底面片 {stats['faceted']} "
        f"⇒ {out_path}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
