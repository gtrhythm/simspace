#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把整台执行器装配成一个 3D 模型 —— 一个文件就能打开看。

> **一句话**:分件的 STL/DXF 不好拼 ⇒ 这里按总装图(`docs/layout-and-fixture.md`)
> 把**零件件、标准件示意体、机器顶面、波形面**摆到装配坐标里,
> 导出 **一个整体的 STL + OBJ(带配色)+ 一张等轴预览 PNG**。
>
> ★ **诚实说明**:
> · 摆位来自总装图的尺寸表;少数**示意体**(立柱/悬臂/导轨/电机/机器本体/波形面)
>   是按尺寸生成的**简单体**,不是加工件;
> · 12 个零件件用现有的 STL(它们带 CSG 重合面,但**看**没问题 —— 网格缺陷只影响切片);
> · 三档限动块只装了**中间那一档**,其余是备件,不在装配里。
>
> 用法:
#     python3 tools/gen_assembly.py
"""
from __future__ import annotations

import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)

MEDIA = os.path.join(APP, "media")
STL_DIR = os.path.join(MEDIA, "stl")

# 配色(OBJ 的 o 行带 part_id + color)
C_MACHINE = (0.55, 0.56, 0.58)
C_BASE = (0.20, 0.45, 0.70)
C_ARM = (0.28, 0.52, 0.78)
C_RAIL = (0.30, 0.70, 0.40)
C_CARRIAGE = (0.85, 0.30, 0.30)
C_FINGER = (0.90, 0.45, 0.35)
C_SEAT = (0.55, 0.45, 0.80)
C_LATERAL = (0.45, 0.70, 0.75)
C_CAM = (0.50, 0.50, 0.52)
C_MOTOR = (0.95, 0.55, 0.10)
C_ELEC = (0.55, 0.35, 0.30)
C_SWITCH = (0.80, 0.20, 0.25)
C_PAD = (0.35, 0.75, 0.45)


def load_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = struct.unpack("<I", f.read(4))[0]
        data = f.read(n * 50)
    vals = (np.frombuffer(data, dtype=np.uint8).reshape(n, 50)[:, :48]
            .copy().view("<f4").reshape(n, 4, 3))
    return vals[:, 1:, :].astype(np.float64)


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
        f.write(b"CS-ACTUATOR assembly mm".ljust(80, b"\0"))
        f.write(struct.pack("<I", n))
        f.write(out.tobytes())


def write_obj(path, groups):
    """groups: [(part_id, color, tris)]"""
    with open(path, "w", encoding="utf-8") as f:
        f.write("# 咖啡机开关蓝牙执行器 · 整体装配(单位 mm)\n")
        f.write("# 由 tools/gen_assembly.py 生成;分件可按 o 行分组\n")
        v_off = 1
        for pid, color, tris in groups:
            f.write("o %s # color=%.3f,%.3f,%.3f\n" % (pid, color[0], color[1], color[2]))
            for v in tris.reshape(-1, 3):
                f.write("v %.3f %.3f %.3f\n" % (v[0], v[1], v[2]))
            for tri in tris:                      # tri: (3,3) = 三个顶点
                f.write("f %d %d %d\n" % (int(tri[0][0]) + v_off, int(tri[1][0]) + v_off,
                                           int(tri[2][0]) + v_off))
            v_off += len(tris) * 3


def box(x0, x1, y0, y1, z0, z1):
    v = np.array([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                  [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], dtype=float)
    f = np.array([[0, 1, 2], [0, 2, 3], [4, 6, 5], [4, 7, 6],
                  [0, 4, 5], [0, 5, 1], [1, 5, 6], [1, 6, 2],
                  [2, 6, 7], [2, 7, 3], [3, 7, 4], [3, 4, 0]], dtype=int)
    return v[f]


def cyl(cx, cy, r, z0, z1, seg=48):
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    x = cx + r * np.cos(ang)
    y = cy + r * np.sin(ang)
    v = np.concatenate([np.stack([x, y, np.full(seg, z0)], axis=1),
                        np.stack([x, y, np.full(seg, z1)], axis=1)])
    f = []
    for i in range(seg):
        j = (i + 1) % seg
        f.append([i, j, seg + j])
        f.append([i, seg + j, seg + i])
    for i in range(1, seg - 1):
        f.append([0, i + 1, i])
        f.append([seg, seg + i, seg + i + 1])
    return v[np.array(f, dtype=int)]


def wave_strip(y0, y1, z_fn, thick=0.8, seg=120):
    """沿 Y 的波形条(开关的波形面)。"""
    ys = np.linspace(y0, y1, seg)
    zs = z_fn(ys)
    v = []
    for y, z in zip(ys, zs):
        v.append([0.0, y, z])
        v.append([13.0, y, z])
    for y, z in zip(ys, zs):
        v.append([0.0, y, z - thick])
        v.append([13.0, y, z - thick])
    v = np.array(v, dtype=float)
    f = []
    n = len(ys)
    for i in range(n - 1):
        a = 2 * i
        f.append([a, a + 2, a + 1])          # 顶面
        f.append([a + 1, a + 2, a + 3])
        b = 2 * n + 2 * i
        f.append([b, b + 1, b + 2])          # 底面
        f.append([b + 1, b + 3, b + 2])
        f.append([a, a + 1, b])              # 侧面
        f.append([a + 1, b + 1, b])
        f.append([a + 2, b + 2, a])
        f.append([a + 2, b + 3, b + 2])
    return v[np.array(f, dtype=int)]


def envelope_for_preview(tris):
    """只给**预览**用:把零件换成它的**包络盒**。

    ★ 为什么:CSG 内核留下的**内部面**没法用后处理去掉(试过焊接/去重/补洞,都不 watertight),
      渲染出来是一团 z-fighting 毛刺。⇒ 预览用包络盒,干净且不误导;
      **精确几何仍在分件 STL / DXF 里**(那是加工用的)。
    """
    lo = tris.reshape(-1, 3).min(axis=0)
    hi = tris.reshape(-1, 3).max(axis=0)
    return box(lo[0], hi[0], lo[1], hi[1], lo[2], hi[2])


def place_part(stl_name, x0, x1, y0, y1, z0, z1, clean=False):
    """把分件 STL(局部坐标:底面中心在原点)摆到装配位置。"""
    tris = load_stl(os.path.join(STL_DIR, stl_name))
    if clean:
        tris = envelope_for_preview(tris)
    lo = tris.reshape(-1, 3).min(axis=0)
    hi = tris.reshape(-1, 3).max(axis=0)
    local_cx, local_cy = (lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0
    tgt_cx, tgt_cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    tris = tris.copy()
    tris[:, :, 0] += tgt_cx - local_cx
    tris[:, :, 1] += tgt_cy - local_cy
    tris[:, :, 2] += z0 - lo[2]
    return tris


def build(clean=False):
    import gen_cad as g
    P = g.PARTS
    M, R, C = P["machine"], P["ridge"], P["carriage"]
    MO, EL, CAM = P["motor"], P["elec"], P["cam"]
    yc = 15.0                       # 停放位滑架中点

    groups = []

    def add(pid, color, tris):
        groups.append((pid, color, np.asarray(tris, dtype=float)))

    # —— 机器本体:只画**顶面薄板**(画成实心块会把机构全挡住)——
    add("machine-top", C_MACHINE, box(0, M["width"], 0, M["depth"], -3, 0))
    # —— 夹持脊底板 + 胶垫 ——
    add("clamp-base", C_BASE, box(R["x0"], R["x1"], R["y0"], R["y1"], 0, R["t"]))
    for (px, py) in R["pads"]:
        add("pad", C_PAD, cyl(px, py, R["pad_d"] / 2.0, -R["pad_t"], 0))
    # —— 立柱 / 悬臂 / 导轨(示意体)——
    add("column", C_ARM, box(P["column"]["x0"], P["column"]["x1"],
                             P["column"]["y0"], P["column"]["y1"], 0, P["column"]["z1"]))
    add("arm", C_ARM, box(P["arm"]["x0"], P["arm"]["x1"],
                          P["arm"]["y0"], P["arm"]["y1"], 67.5, 87.5))
    add("rail", C_RAIL, box(24, 36, -20, 215, 63.5, 67.5))
    # —— 滑架 + 压指 + 压指座 + 侧向弹性座 ——
    add("carriage", C_CARRIAGE, place_part("carriage.stl", 15, 45, yc - 20, yc + 20, 51, 76.5, clean))
    add("finger-40", C_FINGER, place_part("finger-40.stl", 20, 40, yc - 6, yc + 6, 6, 46, clean))
    add("finger-seat", C_SEAT, place_part("finger-seat.stl", 18, 42, yc - 9, yc + 9, 41, 51, clean))
    add("lateral-seat", C_LATERAL, place_part("lateral-seat.stl", 36, 52, yc - 13, yc + 13, 30, 44, clean))
    add("lift-cam", C_CAM, place_part("lift-cam.stl", 24, 36, yc - 9, yc + 9, 6, 7.5, clean))
    add("limit-block-2", C_CAM, place_part("limit-block-2.stl", 20, 40, -18, -6, 67.5, 77.5, clean))
    # —— ★ 夹持件(回答"怎么固定在机器上"):后缘挂钩 P3 + 左缘挂扣 P4 ——
    #    P3:跨住机器**后缘的翻边**,吃 +Y 反力与俯仰力矩(几何限位)
    add("rear-hook(P3)", (0.85, 0.60, 0.25), box(5, 40, 294, 300, 0, 14))
    add("rear-hook-tab", (0.85, 0.60, 0.25), box(5, 40, 290, 294, 14, 22))
    #    P4:跨住机器**左缘**,吃 ±X(几何限位)
    add("left-clip(P4)", (0.85, 0.60, 0.25), box(-6, 0, 130, 180, 0, 14))
    #    P1/P2:顶面两个落点的胶垫(Ø14×3 硅胶)+ 预压螺钉头
    for (px, py) in R["pads"]:
        add("pad-Ø14x3", C_PAD, cyl(px, py, R["pad_d"] / 2.0, 0, R["pad_t"]))
        add("preload-screw", (0.35, 0.35, 0.38), cyl(px, py, 2.5, R["pad_t"], R["pad_t"] + 4))
    # —— 电机 + 电机座 + 电路仓 ——
    add("motor-mount", C_MOTOR, place_part("motor-mount.stl", MO["x"] - 22, MO["x"] + 22,
                                           MO["y0"], MO["y1"], 0, 14, clean))
    add("motor", C_MOTOR, cyl(MO["x"], (MO["y0"] + MO["y1"]) / 2.0, MO["od"] / 2.0,
                              14, 14 + MO["od"]))
    add("electronics-box", C_ELEC, place_part("electronics-box.stl", EL["x0"], EL["x1"],
                                              EL["y0"], EL["y1"], 0, 40, clean))
    # —— 开关体 + 波形面 ——
    add("switch-body", C_SWITCH, box(M["sw_cx"] - M["sw_hole_x"] / 2, M["sw_cx"] + M["sw_hole_x"] / 2,
                                     M["sw_cy"] - M["sw_hole_y"] / 2, M["sw_cy"] + M["sw_hole_y"] / 2,
                                     0, M["wave_z"]))

    def z_fn(ys):
        return (M["wave_z"] + M["wave_rise"] * 0.5
                * (1 + np.cos(2 * np.pi * (ys - M["sw_cy"]) / M["wave_pitch"])))

    wave = wave_strip(M["sw_cy"] - M["wave_span"] / 2.0,
                      M["sw_cy"] + M["wave_span"] / 2.0, z_fn)
    add("waveform", C_SWITCH, envelope_for_preview(wave) if clean else wave)
    return groups


# ---------------------------------------------------------------------------
# 等轴预览(画家算法,照抄 laser-engraver 的 preview_stl.py 的做法)
# ---------------------------------------------------------------------------

def render_png(groups, out, W=1500, H=1050, az=-58.0, el=24.0, crop=None,
               title="", legend=(), labels=()):
    from PIL import Image, ImageDraw, ImageFont

    def _font(size):
        for path in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                     "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
            if os.path.exists(path):
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    f_title = _font(26)
    f_leg = _font(17)
    az_r, el_r = np.radians(az), np.radians(el)

    def proj(p):
        x, y, z = p
        x1 = x * np.cos(az_r) - y * np.sin(az_r)
        y1 = x * np.sin(az_r) + y * np.cos(az_r)
        y2 = y1 * np.cos(el_r) - z * np.sin(el_r)
        z2 = y1 * np.sin(el_r) + z * np.cos(el_r)
        return np.array([x1, -y2, z2])

    all_tris = []
    all_cols = []
    kept_labels = []
    for pid, color, tris in groups:
        if crop is not None:
            # ★ 整件取舍(不是逐面):长条零件(如悬臂/导轨)的某几个面落在裁剪框内,
            #   逐面裁会把整根长条留在画面里 ⇒ 看着像"机构被拉长"
            x0, x1, y0, y1, z0, z1 = crop
            lo = tris.reshape(-1, 3).min(axis=0)
            hi = tris.reshape(-1, 3).max(axis=0)
            if not (lo[0] >= x0 and hi[0] <= x1 and lo[1] >= y0 and hi[1] <= y1
                    and lo[2] >= z0 and hi[2] <= z1):
                continue
        P = np.array([[proj(t) for t in tri] for tri in tris])
        all_tris.append(P)
        all_cols.extend([color] * len(tris))
        if labels is not None:
            kept_labels.append((pid, tris))
    P = np.concatenate(all_tris, axis=0)
    lo, hi = P.reshape(-1, 3).min(0), P.reshape(-1, 3).max(0)
    c = (lo + hi) / 2
    ext = max((hi - lo)[:2].max(), 1e-9) * 1.06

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
        r, g, b = all_cols[i]
        lam = max(0.22, 0.42 + 0.58 * abs(normals[i][2]))
        d.polygon(pts, fill=(int(r * 255 * lam), int(g * 255 * lam), int(b * 255 * lam)),
                  outline=(30, 30, 30))
    # 零件标签(投影后的质心;只画留在画面里的件)
    if labels:
        for label, tris in kept_labels:
            c = tris.reshape(-1, 3).mean(axis=0)
            p2 = proj(c)
            px, py = to_px(p2)
            d.text((px + 6, py - 8), label, fill=(20, 20, 20), font=f_leg)
    # 标题 + 图例
    d.text((28, 22), title, fill=(20, 20, 20), font=f_title)
    if legend:
        y = H - 34 - 16 * len(legend)
        for label, color in legend:
            d.rectangle([28, y, 46, y + 12], fill=(int(color[0] * 255), int(color[1] * 255),
                                                   int(color[2] * 255)), outline=(40, 40, 40))
            d.text((54, y - 2), label, fill=(30, 30, 30), font=f_leg)
            y += 16
    img.save(out)
    return len(P)


def main() -> int:
    groups = build(clean=False)
    preview = build(clean=True)
    stl_path = os.path.join(MEDIA, "assembly-model.stl")
    obj_path = os.path.join(MEDIA, "assembly-model.obj")
    png_path = os.path.join(MEDIA, "assembly-model.png")
    write_obj(obj_path, groups)
    tris = np.concatenate([g[2] for g in groups], axis=0)
    write_stl(stl_path, tris)
    legend = [(pid, color) for pid, color, _ in preview]
    labels = [(pid, t) for pid, _, t in groups]
    n = render_png(preview, png_path, title="咖啡机开关蓝牙执行器 · 整体装配(包络示意)",
                   legend=legend, labels=labels)
    detail_path = os.path.join(MEDIA, "assembly-model-detail.png")
    render_png(preview, detail_path, W=1500, H=1050, az=-68.0, el=30.0,
               crop=(-30, 80, -30, 60, -4, 92),
               title="机构特写:滑架 / 压指 / 波形面 / 抬起凸轮", legend=legend, labels=labels)
    contact_path = os.path.join(MEDIA, "assembly-model-contact.png")
    render_png(preview, contact_path, W=1500, H=1050, az=-78.0, el=18.0,
               crop=(16, 46, 2, 30, 0, 18),
               title="接触界面特写:压指(弹性随动)+ 硅胶垫 + 开关波形面",
               legend=legend, labels=labels)
    print("  PNG:%s (接触界面特写)" % contact_path)
    mount_path = os.path.join(MEDIA, "assembly-model-mounting.png")
    render_png(preview, mount_path, W=1500, H=1050, az=-125.0, el=26.0,
               crop=(-20, 60, 95, 305, -4, 30),
               title="夹持特写:后缘挂钩 P3 + 左缘挂扣 P4 + 顶面两个胶垫落点 P1/P2",
               legend=legend, labels=labels)
    print("  PNG:%s (夹持特写)" % mount_path)
    print("整体装配:")
    print("  STL:%s (%d 面, %.0f KB)" % (stl_path, len(tris), os.path.getsize(stl_path) / 1024))
    print("  OBJ:%s (%d 顶点,带配色分组)" % (obj_path, len(tris) * 3))
    print("  PNG:%s (%d 面投影)" % (png_path, n))
    print("  PNG:%s (机构特写)" % detail_path)
    print("  零件组:%d" % len(groups))
    for pid, color, t in groups:
        print("    %-16s %6d 面" % (pid, len(t)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
