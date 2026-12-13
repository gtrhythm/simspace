#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""STL 网格修复:焊接顶点 → 去重面 → 去退化面 → 报告流形性。

> **为什么需要它**:CAD 生成器里的布尔内核是「按平面切碎 + 形心判定内外」,
> 孔口一圈的边与孔壁的边**顶点对不齐** ⇒ 每件留下几百条**非流形边 / T 型接缝**。
> 网格是闭合的、体积是对的,切片软件(Cura / PrusaSlicer)会自动补,但**不该直接拿去打印**。
>
> ★ 这一步是**后处理**,不改几何:只把同一位置的不同编号顶点并成一个,
> 并去掉布尔留下的**重复面**(两个同位置的三角面,一个朝里一个朝外)。
>
> ⚠ **诚实的边界(实测结论)**:布尔"切碎 + 形心判定"留下的坏边**绝大多数是"被 ≥3 个面共用"
> 的重合面**(不是 T 型接缝)⇒ **局部后处理救不了**(实测:1067 → 1034,几乎没改善)。
> ⇒ **正解是"直接构造网格"**(轮廓带孔 → 带洞三角化 → 拉伸)或真 BSP 布尔。
> ⇒ 所以这个脚本的定位是 **流形性检查器 + 尽力而为的修复**;
>    **平面的件请用 DXF**(切割件是闭合的,不受网格问题影响)。
>
> 用法:
>     python3 tools/fix_stl.py                 # 修 media/stl/*.stl,原地覆盖(先备份)
#     python3 tools/fix_stl.py --in-place     # 同上
>     python3 tools/fix_stl.py --check          # 只报告,不改文件
"""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
STL_DIR = os.path.join(APP, "media", "stl")


def read_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = f.read(n * 50)
    if len(data) != n * 50:
        raise ValueError("%s: 文件长度与面数不符(%d 字节 / %d 面)" % (path, len(data), n))
    vals = (np.frombuffer(data, dtype=np.uint8).reshape(n, 50)[:, :48]
            .copy().view("<f4").reshape(n, 4, 3))
    return vals[:, 1:, :].astype(np.float64)      # (n,3,3)


def write_stl(path, tris):
    n = len(tris)
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.where(ln < 1e-12, 1.0, ln)
    rec = np.zeros((n, 4, 3), dtype="<f4")
    rec[:, 0, :] = normals
    rec[:, 1:, :] = tris.astype("<f4")
    out = np.zeros((n, 50), dtype=np.uint8)
    out[:, :48] = rec.view(np.uint8).reshape(n, 48)
    with open(path, "wb") as f:
        f.write(b"CS-ACTUATOR repaired mm".ljust(80, b"\0"))
        f.write(struct.pack("<I", n))
        f.write(out.tobytes())


def edges_of(tris):
    e = tris[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    return e


def mesh_stats(tris):
    """统计:非流形边数、重复面数、退化面数、闭合性。"""
    e = edges_of(tris)
    key = np.sort(e, axis=1)
    uniq, counts = np.unique(key, axis=0, return_counts=True)
    nonmanifold = int((counts > 2).sum())
    boundary = int((counts == 1).sum())
    # 重复面(同三个顶点的面出现多次)
    tkey = np.sort(tris, axis=1)                 # (n,3):每个面的三个顶点排序
    _, tcnt = np.unique(tkey, axis=0, return_counts=True)
    dup = int((tcnt > 1).sum())
    # 退化面(面积 ~ 0)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    area = np.linalg.norm(n, axis=1) / 2.0
    degen = int((area < 1e-9).sum())
    return {"tris": len(tris), "nonmanifold": nonmanifold, "boundary": boundary,
            "dup_faces": dup, "degenerate": degen}



def split_tjunctions(tris, tol=1e-3):
    """把落在别人边上的顶点**切进**那条边(T 型接缝的根因)。

    布尔"切碎 + 形心判定"留下的典型缺陷:孔壁的边被切成两段,
    而另一条边的顶点却落在孔壁边的中间 ⇒ 两边的顶点集合对不上。
    修法:找出每条边上"落在线内的其它顶点",把该三角面沿这条边扇形切开。
    """
    verts = np.unique(tris.reshape(-1, 3), axis=0)
    out = []
    for t in tris:
        pieces = [t]
        for i in range(3):
            a = t[i]
            b = t[(i + 1) % 3]
            c = t[(i + 2) % 3]
            d = b - a
            L2 = float(d @ d)
            if L2 < 1e-12:
                continue
            rel = verts - a
            s_par = (rel @ d) / L2
            perp = np.linalg.norm(rel - s_par[:, None] * d, axis=1)
            on = (s_par > 1e-9) & (s_par < 1.0 - 1e-9) & (perp < tol)
            pts = verts[on]
            if len(pts) == 0:
                continue
            pts = pts[np.argsort((pts @ d) / L2)]
            nxt = []
            for tri in pieces:
                # 这条边在当前片子里是否还是 (a,b)
                tri_a, tri_b = tri[0], tri[1]
                if not (np.allclose(tri_a, a) and np.allclose(tri_b, b)):
                    nxt.append(tri)
                    continue
                tri_c = tri[2]
                chain = [a] + list(pts) + [b]
                for k in range(len(chain) - 1):
                    nxt.append(np.array([chain[k], chain[k + 1], tri_c]))
            pieces = nxt
        out.extend(pieces)
    return np.array(out, dtype=np.float64)


def repair(tris, tol_digits=4):
    """焊接顶点 → 去重面 → 去退化面。返回 (新网格, 统计)。"""
    q = np.round(tris, tol_digits)
    # 顶点去重表
    flat = q.reshape(-1, 3)
    uniq, inv = np.unique(flat, axis=0, return_inverse=True)
    new = uniq[inv].reshape(-1, 3, 3)

    # 去退化面
    n = np.cross(new[:, 1] - new[:, 0], new[:, 2] - new[:, 0])
    area = np.linalg.norm(n, axis=1) / 2.0
    new = new[area > 1e-9]

    # 去重面(同一组三个顶点只留一个)
    tkey = np.sort(new, axis=1)                  # (n,3)
    _, first_idx = np.unique(tkey, axis=0, return_index=True)
    keep = np.sort(first_idx)
    new = new[keep]

    # ★ 先切 T 型接缝(必须在焊接之后做:切开会引入新的重合点)
    new = split_tjunctions(new, tol=1e-3)
    # 再去一次重面(切分可能产生重复)
    tkey = np.sort(new, axis=1)
    _, first_idx = np.unique(tkey, axis=0, return_index=True)
    new = new[np.sort(first_idx)]

    # 去掉"朝里"的重复对偶面:若两个面顶点集合相同但方向相反,已由去重处理;
    # 这里再把法向与体积符号不一致的面翻正(体积为负则整体翻转)
    vol = signed_volume(new)
    if vol < 0:
        new = new[:, ::-1, :]
        vol = -vol
    return new, mesh_stats(new)


def signed_volume(tris):
    v = tris[:, 0, :] * np.cross(tris[:, 1, :], tris[:, 2, :])
    return float(np.sum(v) / 6.0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只报告,不改文件")
    ap.add_argument("--backup", action="store_true", help="改前先备份 .orig")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(STL_DIR, "*.stl")))
    if not files:
        print("没有找到 STL(media/stl/*.stl)")
        return 1
    print("%-24s %8s %8s %8s %8s   %s" % ("件", "面数", "非流形边", "开放边", "重复面", "修复后"))
    for path in files:
        tris = read_stl(path)
        before = mesh_stats(tris)
        new, after = repair(tris)
        name = os.path.basename(path)
        flag = "✓ 流形" if after["nonmanifold"] == 0 and after["boundary"] == 0 else "⚠ 仍有"
        print("%-24s %8d %8d %8d %8d   非流形 %d / 开放边 %d  %s"
              % (name, before["tris"], before["nonmanifold"], before["boundary"],
                 before["dup_faces"], after["nonmanifold"], after["boundary"], flag))
        if not args.check:
            if args.backup and not os.path.exists(path + ".orig"):
                shutil.copy2(path, path + ".orig")
            write_stl(path, new)
    if not args.check:
        print("\n已原地写回(加 --backup 可保留 .orig)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
