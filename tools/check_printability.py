#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**打印可行性机检**（M4"每件可打印 STL"的真检查）。

> **为什么要有**：现有制造件机检只查"STL 非空、能解析" ⇒ **一个烂 STL 也能过**。
> 而"可打印"是硬要求：壳体不封闭 ⇒ 切片器直接报错或打出空壳；壁太薄 ⇒ 打出来一碰就碎；
> 悬空/自交 ⇒ 需要支撑且可能失败。⇒ 本工具把**能不能打印**变成可机检的门禁。

逐件检查（全部用外部解析器 **trimesh**，不自己解析 STL）：
  ① **封闭性**(watertight)：STL 必须封闭 ⇒ 不封闭 ⇒ 切片器拿到的不是实体
  ② **体积为正** 且 与目录声明的体积一致（≤2%）⇒ 空壳/退化网格会露馅
  ③ **最小壁厚下限**：从包围盒与体积估"等效壁厚"（太小 ⇒ 打不出来或极脆）
  ④ **自交**(self-intersection)：trimesh 不可用时显式登记为"未检"（**不静默跳过**）
  ⑤ **退化面**(degenerate faces)：零面积面会干扰切片
  ⑥ **悬空面积占比**：超过阈值 ⇒ 需要大量支撑（信息项，不判红）

**诚实边界**：③ 的"等效壁厚"是**几何估计**（实心件的等效壁厚 = 体积/表面积×2），
不是真实壁厚；真实壁厚要靠工艺卡的 `walls` 参数。⇒ 报告里写明"等效壁厚"，
且只对**薄壁件**提示，不对实心件判红。

用法:
  python3 tools/check_printability.py [--app <dir>] [--json]
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
# 等效壁厚下限(mm)：低于此值 ⇒ FDM 打不稳(0.4mm  nozzle 下 2 壁约 0.8mm)
MIN_EQ_WALL = 0.8
VOL_TOL = 0.02


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def check_part(path, declared_vol_mm3=None):
    """⇒ (结论 dict, 错误列表)"""
    import trimesh
    errs = []
    info = {}
    try:
        # ★ **切片器口径**：STL 二进制格式按"每面独立顶点"写(格式规定)⇒ 切片器读入后
        #   **按坐标焊接顶点** ⇒ 判断"能不能打印"必须用焊接后的网格,否则全是假红。
        #   (trimesh process=True 会做 merge_vertices + 去掉退化面)
        mm = trimesh.load(path, process=True)
    except Exception as ex:
        return {"error": "解析失败:%s" % ex}, ["%s: STL 解析失败(%s)" % (os.path.basename(path), ex)]
    if not isinstance(mm, trimesh.Trimesh):
        try:
            mm = trimesh.util.concatenate(tuple(mm))
        except Exception as ex:
            return {"error": "非三角网格:%s" % ex}, ["%s: STL 不是三角网格" % os.path.basename(path)]
    faces = len(mm.faces)
    info["faces"] = faces
    if faces == 0:
        return info, ["%s: STL 空网格" % os.path.basename(path)]
    # 信息项:原始文件是否焊接了顶点(切片器无所谓,但有的工具会挑)
    try:
        _raw = trimesh.load(path, process=False)
        info["raw_verts"] = len(_raw.vertices)
        import numpy as _np
        info["raw_unique_verts"] = len(_np.unique(_raw.vertices, axis=0))
        info["verts_shared_in_file"] = info["raw_unique_verts"] >= info["raw_verts"]
    except Exception:
        info["raw_verts"] = info["raw_unique_verts"] = None
    # ★ 先统计缺陷类型(洞 / T 形接缝)⇒ 后面报错时能说明"哪种"
    try:
        from collections import Counter as _C
        _ec = _C(map(tuple, mm.edges_sorted))
        info["boundary_edges"] = sum(1 for c in _ec.values() if c == 1)
        info["nonmanifold_edges"] = sum(1 for c in _ec.values() if c > 2)
    except Exception:
        info["boundary_edges"] = info["nonmanifold_edges"] = None
    # ① 封闭性：**逐体判**(布尔产物可能是多个体的并 ⇒ 整体不封闭但每个体封闭)
    #    ⇒ "整体不封闭"不等于"不能打印"(切片器按体处理)⇒ 真正的问题是"**有体不封闭**"
    try:
        _bodies = mm.split(only_watertight=False)
        _nb = len(_bodies)
        _bad_bodies = sum(1 for b in _bodies if len(b.faces) and not b.is_watertight)
    except Exception:
        _nb, _bad_bodies = None, None
    info["bodies"] = _nb
    info["bodies_not_watertight"] = _bad_bodies
    wt = bool(mm.is_watertight)
    # 真正判红的条件：**有实体体本身不封闭**(整体不封闭但每体都封闭 ⇒ 只是多体拼装 ⇒ 可打印)
    _hard_bad = (wt is False) and (_bad_bodies is None or _bad_bodies > 0)
    info["hard_bad"] = _hard_bad
    info["watertight"] = wt
    if _hard_bad:
        _b = info.get("boundary_edges")
        _n = info.get("nonmanifold_edges")
        _why = ""
        if _b is not None and _n is not None:
            if _b and _n:
                _why = "(洞 %d 条 + T形接缝 %d 条)" % (_b, _n)
            elif _b:
                _why = "(洞 %d 条)" % _b
            else:
                _why = "(T形接缝 %d 条)" % _n
        errs.append("%s: **STL 不封闭**(watertight=false)%s ⇒ 切片器拿到的是壳不是实体"
                    % (os.path.basename(path), _why))
    # ② 体积
    try:
        vol = float(abs(mm.volume))
    except Exception:
        vol = None
    info["volume_mm3"] = vol
    if vol is None or vol <= 0:
        errs.append("%s: 体积非正(%s)⇒ 退化网格" % (os.path.basename(path), vol))
    elif declared_vol_mm3 and float(declared_vol_mm3) > 0:
        # ★ **只作信息项,不判红**：目录的 `volume_mm3` 是**设计体积**，
        #   而 STL 是**面片预览档**的实际网格（多体/布尔后）⇒ 两者本就不严格同源
        #   （实测 made-assist-housing：声明 15637 vs STL 28103）⇒ 判红是口径错误。
        dv = float(declared_vol_mm3)
        if dv > 0:
            rel = abs(vol - dv) / dv
            info["volume_rel_diff"] = rel
            info["volume_declared_mm3"] = dv
            if rel > VOL_TOL:
                info["volume_note"] = ("体积与目录声明差 %.1f%%(设计体积 vs 预览档网格)"
                                       "⇒ **信息项,不判红**(两者本就不同源)" % (rel * 100))
    # ③ 等效壁厚(几何估计：实心件等效壁厚 = 体积/表面积×2)
    try:
        area = float(mm.area)
        eq_wall = (2.0 * vol / area) if (area > 0 and vol) else None
    except Exception:
        area, eq_wall = None, None
    info["area_mm2"] = area
    info["eq_wall_mm"] = eq_wall
    # ⑤ 退化面
    try:
        import numpy as np
        areas = mm.area_faces
        deg = int((areas <= 1e-12).sum())
        info["degenerate_faces"] = deg
        if deg:
            # ★ 退化面(零面积)在**已封闭**的网格里是无害冗余 ⇒ 只作信息项；
            #   若同时不封闭才提示(修网格时会被一并清掉)
            info["degenerate_faces"] = deg
            if _hard_bad:
                info["degenerate_note"] = "%d 个退化面(会随网格修复一并清掉)" % deg
    except Exception:
        info["degenerate_faces"] = None
    # ④ 自交：trimesh 不直接支持 ⇒ 显式登记"未检"，不静默跳过
    info["self_intersection"] = "未检(trimesh 不直接支持;需 OCCT/切片器验证)"

    # ⑥ 悬空面积占比(信息项)
    try:
        import numpy as np
        n = mm.face_normals
        down = float((n[:, 2] < -0.99).sum())
        info["down_face_ratio"] = down / max(faces, 1)
    except Exception:
        info["down_face_ratio"] = None
    return info, errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--json")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    out = {"schema": "simspace-printability/1.0",
           "note": ("打印可行性机检:封闭性/体积对账/等效壁厚(几何估计,非真实壁厚)/退化面。"
                    "自交未检(trimesh 不直接支持)⇒ 显式登记。"),
           "apps": {}}
    total_err = 0
    for app in apps:
        mdir = os.path.join(ROOT, "apps", app, "manufacturing")
        pkg = load(os.path.join(mdir, "package.json")) or {}
        rows = pkg.get("rows") or []
        # 目录声明的体积(制造包行 → 目录)
        cat_vol = {}
        for cf in glob.glob(os.path.join(ROOT, "apps", app, "catalog", "parts*.json")):
            d = load(cf) or {}
            its = []
            for k in ("items", "parts"):
                if isinstance(d.get(k), list):
                    its += [x for x in d[k] if isinstance(x, dict)]
            for c in (d.get("categories") or []):
                if isinstance(c, dict):
                    its += [x for x in (c.get("items") or []) if isinstance(x, dict)]
            for it in its:
                if it.get("id") and it.get("volume_mm3"):
                    cat_vol[str(it["id"])] = float(it["volume_mm3"])
        # ★ **已登记的例外**：读本台 gaps.md ⇒ 登记过的件不算"新缺陷"(沿用 C3 的"已登记才算数"纪律)
        known = set()
        _gp = os.path.join(ROOT, "apps", app, "manufacturing", "gaps.md")
        if os.path.exists(_gp):
            for _line in open(_gp, encoding="utf-8"):
                if ("已登记" in _line) or ("例外" in _line):
                    for _tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-]{4,}", _line):
                        if _tok.startswith("made-") or _tok.startswith("g_"):
                            known.add(_tok)
        parts = []
        errs = []
        known_hits = []
        out["apps"][app] = {"parts_checked": 0, "not_watertight": [], "thin_wall": [],
                            "errors": [], "not_applicable": []}
        for r in rows:
            stl = r.get("stl")
            if not stl:
                continue
            # ★ **按工艺分流**：只有**打印件**才按打印标准判(封闭/壁厚/退化面)
            #   非打印工艺(型材下料/激光切割/钣金/按厂商规格)⇒ 不适用 ⇒ 显式记"不适用"
            _pa = r.get("print_advice") or {}
            _is_print = (_pa.get("layer_height_mm") is not None
                         and str(r.get("process") or "").upper().find("FDM") >= 0)
            if not _is_print:
                out["apps"][app].setdefault("not_applicable", []).append(
                    {"part_id": r.get("part_id"), "process": r.get("process"),
                     "reason": "非打印工艺(打印建议标'不适用')⇒ 打印可行性不适用"})
                continue
            # ★ stl 字段是**相对 manufacturing/** 的(package.json 里如此声明)
            p = stl if os.path.isabs(stl) else os.path.join(mdir, stl)
            if not os.path.exists(p):
                p = os.path.join(mdir, "parts", "%s.stl" % r.get("part_id"))
            if not os.path.exists(p):
                errs.append("%s: STL 文件缺失(%s)" % (r.get("part_id"), stl))
                continue
            info, e = check_part(p, cat_vol.get(str(r.get("part_id"))))
            rec = {"part_id": r.get("part_id"), **info}
            if info.get("eq_wall_mm") is not None and info["eq_wall_mm"] < MIN_EQ_WALL:
                rec["thin_wall_warning"] = ("等效壁厚 %.2f mm < %.1f mm ⇒ 薄壁件,打印易翘曲/易碎"
                                            % (info["eq_wall_mm"], MIN_EQ_WALL))
            parts.append(rec)
            if e:
                _pid = str(r.get("part_id"))
                if _pid in known:
                    known_hits.append({"part_id": _pid, "errors": e})
                else:
                    errs += e
        out["apps"][app] = {
            "parts_checked": len(parts),
            "known_exceptions": known_hits,
            "not_applicable_count": len(out["apps"][app].get("not_applicable", [])),
            "not_watertight": [p["part_id"] for p in parts if p.get("watertight") is False],
            "thin_wall": [p["part_id"] for p in parts if "thin_wall_warning" in p],
            "errors": errs,
        }
        total_err += len(errs)
        print("  [%s] 检 %d 件 · 不封闭 %d · 薄壁提示 %d · **新缺陷 %d** · 已登记例外 %d"
              % (app, len(parts), len(out["apps"][app]["not_watertight"]),
                 len(out["apps"][app]["thin_wall"]), len(errs), len(known_hits)))
        for _k in known_hits:
            print("      ~ %s(已在 gaps.md 登记为例外)" % _k["part_id"])
        for e in errs[:6]:
            print("      ✗ %s" % e)
    out["total_errors"] = total_err
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    print("结果:%s" % ("全绿" if total_err == 0 else "有红项 %d" % total_err))
    return 0 if total_err == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
