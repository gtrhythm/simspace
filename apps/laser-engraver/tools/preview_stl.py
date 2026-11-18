#!/usr/bin/env python3
"""把 visual_model 产出的 STL/OBJ 光栅化成 PNG 预览(等轴测 · 画家算法)。

用法(在仓库根目录跑):
    python3 apps/laser-engraver/tools/preview_stl.py \
        apps/laser-engraver/media/visual-model.stl \
        apps/laser-engraver/media/visual-model.png

说明:这是**预览工具**,不是仓库的权威产物 —— 权威产物是 STL/OBJ/SVG;
颜色从 OBJ 的 `o <part_id> # ... color=r,g,b` 注释里取(与 visual_model 的清单同源)。
"""
import re
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw


def load_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = f.read(n * 50)
    tris = np.zeros((n, 3, 3))
    for i in range(n):
        off = i * 50
        vals = struct.unpack("<12f", data[off:off + 48])
        tris[i] = np.array(vals[3:12]).reshape(3, 3)
    return tris


def colors_from_obj(obj_path):
    """按面顺序给出每个三角形的颜色(OBJ 的 `o` 行带 part_id 与 color)。"""
    cols, cur = [], (0.6, 0.6, 0.6)
    with open(obj_path, encoding="utf-8") as f:
        for line in f:
            if line.startswith("o "):
                m = re.search(r"color=([\d.]+),([\d.]+),([\d.]+)", line)
                if m:
                    cur = tuple(float(x) for x in m.groups())
            elif line.startswith("f "):
                cols.append(cur)
    return cols


def render(tris, cols, out, W=1200, H=900, az=-58.0, el=22.0):
    az_r, el_r = np.radians(az), np.radians(el)

    def proj(p):
        x, y, z = p
        x1 = x * np.cos(az_r) - y * np.sin(az_r)
        y1 = x * np.sin(az_r) + y * np.cos(az_r)
        y2 = y1 * np.cos(el_r) - z * np.sin(el_r)
        z2 = y1 * np.sin(el_r) + z * np.cos(el_r)
        return np.array([x1, -y2, z2])

    P = np.array([[proj(t) for t in tri] for tri in tris])
    lo, hi = P.reshape(-1, 3).min(0), P.reshape(-1, 3).max(0)
    c = (lo + hi) / 2
    ext = max((hi - lo)[:2].max(), 1e-9) * 1.10

    def to_px(p):
        return ((p[0] - c[0]) / ext * W / 2 + W / 2, (p[1] - c[1]) / ext * H / 2 + H / 2)

    normals = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.where(ln == 0, 1.0, ln)
    depth = (P.mean(axis=1) * normals).sum(axis=1)
    order = np.argsort(depth)

    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    for i in order:
        pts = [to_px(P[i, k]) for k in range(3)]
        r, g, b = cols[i] if i < len(cols) else (0.6, 0.6, 0.6)
        lam = max(0.20, 0.40 + 0.60 * abs(normals[i][2]))
        d.polygon(pts, fill=(int(r * 255 * lam), int(g * 255 * lam), int(b * 255 * lam)),
                  outline=(35, 35, 35))
    img.save(out)
    print("wrote", out)


if __name__ == "__main__":
    stl, out = sys.argv[1], sys.argv[2]
    render(load_stl(stl), colors_from_obj(stl.replace(".stl", ".obj")), out)
