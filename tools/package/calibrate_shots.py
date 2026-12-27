#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""★ 机位标定 —— 按「该机位要框住的那部分件」+ 相机内参,算出**恰好装下**的瞄点与距离。

★ **为什么要有它(2026-12-25,实测)**:
  渲染器的 `subject_center` 是**各件中心的平均值**(`renderkit/src/bin/export_pose.rs:370`,
  排除 role=="decorative")⇒ ⇒ **不是包围盒中心**。
  telehand 改成穿戴态后:臂在 Y=-1018..-88、穿戴端手在 Y=-54..163 ⇒ ⇒ 平均瞄点偏到 Y≈-300
  ⇒ ⇒ 相机瞄偏 + 距离沿用旧标定(7.5 m)⇒ ⇒ 机器只占画面 0.6%(已登记缺口)。
  ⇒ ⇒ 本工具:**只改数据(shots.json)不改渲染器语义**。

★ **标定口径(2026-12-25 改:v2 · fit-to-frame)**:
  ① **瞄点** = 该机位所框件集合的**世界包围盒中心**(不是各件中心平均值)
  ② **距离** = 由**相机内参**与**包围盒八角点**解出:
       对每个角点 p:depth = D - (p-center)·v ;投影约束 |x| ≤ margin·depth·tan_h 、|y| ≤ margin·depth·tan_v
       ⇒ ⇒ D = max_p { (p-center)·v + max(|x|/(margin·tan_h), |y|/(margin·tan_v)) }
     ⇒ ⇒ **主体沿最紧的那个方向正好占满画面的 margin 倍** ⇒ ⇒ **画面占用率最大 ⇒ 信息量最大**
  ③ **内参**取空间定义里的相机成员(resolution_x_px / pixel_size_um / lens_focal_len),
     **视场按**出图分辨率**算**(telehand 声明 1280×720,实际出图 960×720 ⇒ 水平视场被裁 ⇒ 以出图为准)
  ④ **方向**取 shots.json 的 `camera.direction`(新声明字段;缺省则沿用旧 eye_offset 的方向)
  ⇒ ⇒ **只改数据 ⇒ 换机位不改判定结论**

用法:
  python3 tools/package/calibrate_shots.py --app telehand [--dry-run] [--resolution 960x720]
"""
import os
import sys

# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)
#   ⇒ 工具里不再有逐 app 文件名表 ⇒ 新 app 入列不会 KeyError
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_registry import space_file_for
import argparse
import fnmatch
import json
import math

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def norm(a):
    n = math.sqrt(dot(a, a)) or 1.0
    return [x / n for x in a]


def camera_intrinsics(space):
    """从空间定义里取相机成员的内参(找带 lens_focal_len 的成员)。"""
    for m in space.get("members", []):
        at = m.get("attrs") or {}

        def g(k):
            v = at.get(k)
            return (v or {}).get("value")

        foc = g("lens_focal_len")
        pix = g("pixel_size_um")
        if foc and pix:
            return {"member_id": m.get("id"),
                    "focal_len_m": float(foc),
                    "pixel_size_m": float(pix) * 1.0e-6,
                    "resolution_x_px": float(g("resolution_x_px") or 1280),
                    "resolution_y_px": float(g("resolution_y_px") or 720)}
    return None


def part_aabb(objs):
    """逐件的世界包围盒(口径与 objects.json 一致:world_position + local_center ± size/2)。"""
    out = []
    for o in objs:
        p = o["world_position_m"]
        c = o.get("local_center_m") or [0.0, 0.0, 0.0]
        s = o["size_m"]
        lo = [p[i] + c[i] - s[i] / 2.0 for i in range(3)]
        hi = [p[i] + c[i] + s[i] / 2.0 for i in range(3)]
        out.append((o, lo, hi))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--resolution", default="960x720",
                    help="出图分辨率(视场按它算;机位表声明的 1280×720 与它宽高比不同 ⇒ 水平视场被裁)")
    ap.add_argument("--margin", type=float, default=0.86,
                    help="主体在**最紧方向**上占画面的比例(留边)")
    args = ap.parse_args()
    base = os.path.join(ROOT, "apps", args.app)
    shots_path = os.path.join(base, "catalog", "shots.json")
    lay_path = os.path.join(base, "catalog", "shots-scope.json")
    if not os.path.exists(lay_path):
        lay_path = os.path.join(base, "catalog", "worn-layout.json")
    if not os.path.exists(lay_path):
        print("  ✗ 缺 %s(无机位框选声明)" % os.path.relpath(lay_path, ROOT))
        return 1
    shots = load(shots_path)
    lay = load(lay_path)
    dec = lay.get("shots") or {}
    objs = load(os.path.join(base, "catalog", "objects.json"))["objects"]
    _sp, _st = space_file_for(ROOT, args.app)
    space = load(_sp) if _sp else {}
    intr = camera_intrinsics(space)
    if intr is None:
        print("  ✗ 空间定义里找不到带 lens_focal_len 的相机成员")
        return 1
    rx, ry = [int(x) for x in args.resolution.lower().split("x")]
    focal_px = intr["focal_len_m"] / intr["pixel_size_m"]
    tan_h = (rx - 1.0) / 2.0 / focal_px
    tan_v = (ry - 1.0) / 2.0 / focal_px

    # 渲染器的 subject_center:非 decorative 件中心的**平均**(`export_pose.rs:370`
    #   用的是 `base + offset`,**不含**网格局部中心 ⇒ 这里也必须不含 ⇒ 否则瞄点会偏)
    aabbs = part_aabb(objs)
    cen = [[(lo[i] + hi[i]) / 2.0 for i in range(3)] for _o, lo, hi in aabbs]
    sumc = [0.0, 0.0, 0.0]
    n = 0
    for o, c in zip(objs, cen):
        if o.get("role") == "decorative":
            continue
        p = o["world_position_m"]
        for i in range(3):
            sumc[i] += p[i]
        n += 1
    subject_center = [s / n for s in sumc] if n else [0.0, 0.0, 0.0]

    changed = []
    for name, spec in (dec.get("frames") or {}).items():
        if name not in shots["shots"]:
            print("  · 机位 %s 不在 shots.json ⇒ 跳过" % name)
            continue
        sh = shots["shots"][name]
        pats = spec.get("parts") or ["*"]
        sel = [(o, lo, hi) for (o, lo, hi), c in zip(aabbs, cen)
               if any(fnmatch.fnmatch(o["object_id"], p) or fnmatch.fnmatch(o.get("member_id", ""), p)
                      for p in pats)]
        if not sel:
            print("  ✗ 机位 %s 的框选 %s 没命中任何件" % (name, pats))
            continue
        lo = [min(s[1][i] for s in sel) for i in range(3)]
        hi = [max(s[2][i] for s in sel) for i in range(3)]
        center = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
        margin = float(spec.get("margin", args.margin))

        cam = sh.get("camera") or {}
        d = cam.get("direction")
        if d:
            v = norm([float(x) for x in d])
        else:
            eo = cam.get("eye_offset") or [1.0, -1.0, 0.6]
            to = cam.get("target_offset") or [0.0, 0.0, 0.0]
            v = norm([eo[i] - to[i] for i in range(3)])
        up = norm([float(x) for x in (cam.get("up") or [0.0, 0.0, 1.0])])
        fwd = [-x for x in v]
        right = norm(cross(fwd, up))
        up2 = cross(right, fwd)

        D = 0.0
        for ix in (0, 1):
            for iy in (0, 1):
                for iz in (0, 1):
                    p = [lo[0] if ix == 0 else hi[0],
                         lo[1] if iy == 0 else hi[1],
                         lo[2] if iz == 0 else hi[2]]
                    dvec = [p[i] - center[i] for i in range(3)]
                    s = dot(dvec, v)
                    x = dot(dvec, right)
                    y = dot(dvec, up2)
                    D = max(D, s + abs(x) / (margin * tan_h), s + abs(y) / (margin * tan_v))
        # ★ `direction` = **由瞄点指向相机**的单位向量 ⇒ 相机在 瞄点 + direction × D
        eye_abs = [center[i] + v[i] * D for i in range(3)]
        new_eye = [round(eye_abs[i] - subject_center[i], 4) for i in range(3)]
        new_tgt = [round(center[i] - subject_center[i], 4) for i in range(3)]
        old_eye = list(cam.get("eye_offset") or [])
        sh["camera"]["eye_offset"] = new_eye
        sh["camera"]["target_offset"] = new_tgt
        cam["direction"] = [round(x, 4) for x in v]
        sh["note"] = ("%s 机位 · 瞄点=框选件世界包围盒中心 · 距离=fit-to-frame(内参 %.4g/%.4g m, 出图 %dx%d, margin %.2f)"
                      % (name, intr["focal_len_m"], intr["pixel_size_m"], rx, ry, margin))
        changed.append((name, old_eye, new_eye, new_tgt, lo, hi, len(sel), margin))
    for name, old, ne, nt, lo, hi, cnt, margin in changed:
        print("  · %-12s |eye| %.2f→%.2f m · 框 %d 件 · 包围盒 %s..%s mm · margin %.2f"
              % (name, math.dist(old, [0, 0, 0]) if old else 0.0,
                 math.dist(ne, [0, 0, 0]), cnt,
                 [round(x * 1000) for x in lo], [round(x * 1000) for x in hi], margin))
    if not changed:
        print("  ✗ 无机位被重标定")
        return 1
    if args.dry_run:
        return 0
    shots["note"] = (shots.get("note", "") +
                     " ★ 2026-12-25 v2 机位标定(fit-to-frame):瞄点=框选件世界包围盒中心;"
                     "距离由相机内参(3 mm 镜头 / 2.2 µm 像元)与包围盒八角点解出 ⇒ 主体在画面里恰好装下;"
                     "框选范围声明在 catalog/worn-layout.json 的 shots.frames ⇒"
                     " camera.direction 是机位方向的声明源,eye_offset/target_offset 是**本工具派生**的值。")
    with open(shots_path, "w", encoding="utf-8") as fh:
        json.dump(shots, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("  ⇒ 已写回 %s" % os.path.relpath(shots_path, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
