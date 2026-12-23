#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**网格资产格式门禁** —— 「`simspace-mesh/1.0`」的**唯一形状**。

★ **为什么要有(2026-12-22/23)**:把 CAD(STEP)三角化回网格喂给渲染器时实测踩到:
  **工具写出的 mesh 与仓库的 mesh 格式不同**(vertices 嵌套 vs 扁平 · triangles 嵌套索引 vs 扁平索引 ·
  normals 逐顶点 vs 逐面)⇒ ⇒ **两边都「成功」**(生成器写成功 · 渲染器也「替换成功」)
  ⇒ ⇒ **没有任何一处会红** ⇒ ⇒ 图渲出来是白的 ⇒ ⇒ ★ **格式不唯一 = 静默错误**。
  ⇒ 本门禁把「格式」钉成单一真源。

★ **规范(`simspace-mesh/1.0`,以仓库既有资产为准)**:
  · `vertices`  : **嵌套** `[[x, y, z], …]`(长度 = 顶点数)
  · `normals`   : **嵌套** `[[nx, ny, nz], …]`,**逐顶点**(长度 = 顶点数)
  · `triangles` : **嵌套索引** `[[i0, i1, i2], …]`(长度 = 三角面数;索引指向 vertices)
  · `unit`      : `"m"`(米)· `coordinate_space`: `"part-local"`
  ⇒ ★ **单位是格式的一部分** ⇒ 换算由**生成器**负责 ⇒ 消费者一律假定 m。

用法: python3 tools/validate/check_mesh_format.py [--scan <目录> …] [--json <报告>]
退出码: 0 全绿 · 1 有不合规
"""
import argparse
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
DEFAULT_DIRS = [
    ("apps/telehand/assets/meshes", "telehand"),
    ("apps/coffee-switch-actuator/assets/meshes", "coffee-switch-actuator"),
    ("apps/lab-thermal/assets/meshes", "lab-thermal"),
    ("apps/laser-engraver/assets/meshes", "laser-engraver"),
]


def check_mesh(path):
    """返回 (ok, 错误列表, 摘要)"""
    errs = []
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as exc:
        return False, ["读不了:%s" % exc], {}
    if d.get("format") != "simspace-mesh/1.0":
        errs.append("format 应为 simspace-mesh/1.0,实际 %r" % d.get("format"))
    if d.get("unit") != "m":
        errs.append("unit 应为 m,实际 %r" % d.get("unit"))
    if d.get("coordinate_space") != "part-local":
        errs.append("coordinate_space 应为 part-local,实际 %r" % d.get("coordinate_space"))
    vs = d.get("vertices")
    if not isinstance(vs, list) or not vs:
        errs.append("vertices 缺失或为空")
        vs = []
    elif not isinstance(vs[0], (list, tuple)) or len(vs[0]) != 3:
        errs.append("vertices 应为**嵌套** [[x,y,z],…](实际是扁平数组)")
    ns = d.get("normals")
    if not isinstance(ns, list) or len(ns) != len(vs):
        errs.append("normals 应为**逐顶点**(长度 %d = 顶点数),实际长度 %s"
                    % (len(vs), len(ns) if isinstance(ns, list) else "无"))
    elif ns and (not isinstance(ns[0], (list, tuple)) or len(ns[0]) != 3):
        errs.append("normals 应为**嵌套** [[nx,ny,nz],…]")
    ts = d.get("triangles")
    tri_n = 0
    if not isinstance(ts, list) or not ts:
        errs.append("triangles 缺失或为空")
    elif not isinstance(ts[0], (list, tuple)) or len(ts[0]) != 3:
        errs.append("triangles 应为**嵌套索引** [[i0,i1,i2],…](实际是扁平数组)")
    else:
        tri_n = len(ts)
        mx = 0
        bad = 0
        for t in ts:
            if len(t) != 3:
                bad += 1
                continue
            mx = max(mx, max(t))
        if bad:
            errs.append("triangles 里有 %d 个不是三元组" % bad)
        if mx >= len(vs):
            errs.append("triangles 索引越界(最大 %d ≥ 顶点数 %d)" % (mx, len(vs)))
    summary = {"vertices": len(vs), "triangles": tri_n,
               "normals": len(ns) if isinstance(ns, list) else 0}
    return (not errs), errs, summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="append", default=None, help="额外扫描目录(可多次)")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()

    dirs = list(DEFAULT_DIRS)
    for d in args.scan or []:
        dirs.append((d, d))

    print("== 网格资产格式门禁(`simspace-mesh/1.0` 的唯一形状)==")
    bad = 0
    total = 0
    detail = []
    for rel, label in dirs:
        base = os.path.join(ROOT, rel) if not os.path.isabs(rel) else rel
        if not os.path.isdir(base):
            print("  (跳过 %s:目录不存在)" % label)
            continue
        files = sorted(f for f in os.listdir(base) if f.endswith(".mesh.json"))
        n_bad = 0
        for f in files:
            total += 1
            ok, errs, summary = check_mesh(os.path.join(base, f))
            if not ok:
                n_bad += 1
                bad += 1
                detail.append({"dir": label, "file": f, "errors": errs})
        print("  %-26s %3d 个 mesh · 不合规 %d" % (label, len(files), n_bad))
    for row in detail[:12]:
        print("    ✗ %s/%s" % (row["dir"], row["file"]))
        for e in row["errors"]:
            print("        - %s" % e)
    if len(detail) > 12:
        print("    …… 另有 %d 个不合规" % (len(detail) - 12))
    print("  合计 %d 个 mesh · 不合规 %d ⇒ %s"
          % (total, bad, "全绿" if bad == 0 else "**有红项**"))
    if args.json:
        p = os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-mesh-format-check/1.0",
                       "total": total, "bad": bad, "detail": detail},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("报告:%s" % args.json)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
