#!/usr/bin/env python3
"""预览渲染器：把 mesh-export 的 assembly.obj/mtl 画成 PNG（仅预览用，不是投影器）。"""
import sys, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

def load_obj_mtl(base):
    verts, faces, face_colors, cur = [], [], [], None
    mtl = {}
    with open(base + ".mtl") as f:
        name = None
        for line in f:
            t = line.split()
            if not t: continue
            if t[0] == "newmtl": name = t[1]
            elif t[0] == "Kd": mtl[name] = tuple(float(x) for x in t[1:4])
    with open(base + ".obj") as f:
        for line in f:
            t = line.split()
            if not t: continue
            if t[0] == "v": verts.append([float(x) for x in t[1:4]])
            elif t[0] == "usemtl": cur = mtl.get(t[1], (0.6, 0.6, 0.6))
            elif t[0] == "f":
                idx = [int(p.split("/")[0]) - 1 for p in t[1:]]
                faces.append(idx); face_colors.append(cur)
    return np.array(verts), faces, face_colors

def render(base, out):
    verts, faces, fcolors = load_obj_mtl(base)
    polys, colors = [], []
    for idx, c in zip(faces, fcolors):
        polys.append(verts[idx]); colors.append(c if c else (0.6, 0.6, 0.6))
    fig = plt.figure(figsize=(12, 9), dpi=110)
    ax = fig.add_subplot(111, projection="3d")
    pc = Poly3DCollection(polys, facecolors=colors, edgecolors=(0,0,0,0.06), linewidths=0.2)
    ax.add_collection3d(pc)
    lo, hi = verts.min(0), verts.max(0)
    ctr, span = (lo + hi) / 2, (hi - lo).max() * 0.6
    ax.set_xlim(ctr[0]-span, ctr[0]+span); ax.set_ylim(ctr[1]-span, ctr[1]+span); ax.set_zlim(ctr[2]-span, ctr[2]+span)
    ax.set_box_aspect([1, 1, 1]); ax.view_init(elev=22, azim=-55)
    ax.set_axis_off()
    lo_mm, hi_mm = lo*1000, hi*1000
    ax.set_title(os.path.basename(os.path.dirname(base)) + f"  (bbox {lo_mm.round(0)}–{hi_mm.round(0)} mm)", fontsize=10)
    plt.tight_layout(); plt.savefig(out); plt.close()

for arg in sys.argv[1:]:
    out = arg.replace(".obj", ".preview.png")
    render(arg[:-4] if arg.endswith(".obj") else arg, out)
    print("rendered", out)
