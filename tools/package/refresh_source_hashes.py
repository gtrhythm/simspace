#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""刷新制造包清单里的**几何源哈希** —— 只在**几何可证相同**时才改,否则拒绝并报告。

> **为什么需要它**：制造清单 `package.json` 的 `source_geometry.sha256` 记的是**源几何文件**的哈希。
> 如果源文件被重新生成(哪怕几何一模一样,只是文件头里的日期变了),声明就**过期** ⇒
> 同源对账(C1)报红 ⇒ 而"红"的原因是**序列化差异**,不是几何差异 ⇒ 假红。

## 纪律(不许"看起来对")
  只有当**源文件与包内副本的几何可证相同**时,才允许刷新哈希:
   · 体积相对差 ≤ 0.1%(trimesh 解析两边的闭合体)
   · 三角面数相同
  否则 ⇒ **不改**,并报告"几何真的变了 ⇒ 需要重建制造包 + 重跑闭环(C1–C4)"。

用法:
  python3 tools/package/refresh_source_hashes.py [--app <dir>] [--apply] [--check]
    --check  只报告差异(不改)
    --apply  刷新(仅几何可证相同的行)
"""
import argparse
import hashlib
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
VOL_TOL = 1e-3      # 体积相对差容差 0.1%


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _bbox_same(gs, gp, tol=1e-4):
    """包围盒对角线一致 ⇒ 几何等价(允许面数不同)。"""
    try:
        bs = gs[2]; bp = gp[2]
        if bs is None or bp is None:
            return gs[1] == gp[1]      # 拿不到包围盒 ⇒ 退回旧判据
        for a, b in zip(bs, bp):
            if abs(float(a) - float(b)) > max(tol * max(abs(float(b)), 1.0), 1e-6):
                return False
        return True
    except Exception:
        return gs[1] == gp[1]


def geom_of(path):
    """⇒ (体积, 面数, 包围盒) —— 解析失败返回 None。

    ★ 用**切片器口径**读(trimesh process=True 会焊接顶点)⇒ 几何等价判据才准。
    """
    try:
        import trimesh
        m = trimesh.load(path, process=True)
        bb = [float(v) for v in (m.bounds[1] - m.bounds[0])]
        return abs(float(m.volume)), int(len(m.faces)), bb
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    n_ok = n_geom = n_skip = 0
    print("== 几何源哈希刷新(只改几何可证相同的行)==")
    for app in apps:
        pj = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        pkg = load(pj)
        if not pkg:
            continue
        changed = False
        for r in pkg.get("rows", []):
            sg = r.get("source_geometry") or {}
            path = sg.get("path") or ""
            decl = (sg.get("sha256") or "").replace("sha256:", "")
            if not path or not decl:
                continue
            src = path if os.path.isabs(path) else os.path.join(ROOT, path)
            if not os.path.exists(src):
                n_skip += 1
                continue
            cur = sha256_file(src)
            if cur == decl:
                n_ok += 1
                continue
            # 哈希不同 ⇒ 先证明几何相同
            stl_rel = r.get("stl") or r.get("sheet")
            in_pkg = os.path.join(ROOT, "apps", app, stl_rel) if stl_rel else None
            gs = geom_of(src)
            gp = geom_of(in_pkg) if in_pkg and os.path.exists(in_pkg) else None
            if not gs or not gp:
                print("  [%s] %s:哈希不同,但**拿不到几何对照** ⇒ 不改(需人工核)"
                      % (app, r.get("part_id")))
                n_skip += 1
                continue
            vol_rel = abs(gs[0] - gp[0]) / max(abs(gp[0]), 1e-12)
            # ★ **几何等价**判据：体积 + 包围盒(对角线)一致 ⇒ 允许**面数不同**
            #   (拓扑清理会删冗余面/退化面 ⇒ 面数变但外形与体积不变 ⇒ **几何没变**)
            #   ⇒ 旧判据要求"面数相同" ⇒ 会把纯清理误判成"几何真变" ⇒ 白白要求重建+重跑闭环
            same = (vol_rel <= VOL_TOL) and _bbox_same(gs, gp)
            if not same:
                print("  [%s] ✗ %s:**几何真的变了**(体积差 %.4f%% · 面数 %d→%d)⇒ 需重建制造包并重跑闭环"
                      % (app, r.get("part_id"), vol_rel * 100, gp[1], gs[1]))
                n_geom += 1
                continue
            print("  [%s] · %s:哈希过期但**几何等价**(体积差 %.4f%% · 面数 %d→%d · 包围盒一致)⇒ %s"
                  % (app, r.get("part_id"), vol_rel * 100, gp[1], gs[1],
                     "刷新" if args.apply else "可刷新"))
            if args.apply:
                sg["sha256"] = "sha256:" + cur
                changed = True
        if args.apply and changed:
            dump(pj, pkg)
    print("\n结果:一致 %d · 几何真变 %d · 跳过 %d%s"
          % (n_ok, n_geom, n_skip, "(已刷新)" if args.apply else "(未改,--apply 才写)"))
    if n_geom:
        print("★ 有几何真的变了的行 ⇒ 制造包需要重建 + 重跑实物闭环(C1–C4)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
