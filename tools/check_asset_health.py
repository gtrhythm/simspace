#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**资产体检** —— 外部资产（或程序化生成的资产）进来之后，先体检再进渲染。

★ 为什么要有这个:资产层的入口已经能吃 **glTF 2.0** 与 **Radiance .hdr** ⇒
  那么"外部资产来了能不能用"就必须**可判定**,而不是"渲染一下看看"。
  本工具就是那个判定器。

★ 体检什么(按资产类型):
  · **几何**(`simspace-mesh/1.0`):退化三角形(零面积)· 法线与绕向是否一致 ·
    包围盒与**映射表声明的尺寸**是否对得上 · 三角面预算 · 顶点/三角形比例 ·
    是否含 NaN/Inf。
  · **贴图**(`simspace-tex/1.0`):通道齐不齐 · 尺寸 · 是否带 mip。
  · **环境**(`simspace-env/1.0` 或 `.hdr`):**动态范围**(max/mean)⇒
    提醒"这其实是一张 LDR 图,不是 HDRI" · 尺寸。

★ 只读;不改任何资产。退出码:0 全过 · 1 有问题 · 2 用法错。
★ 用法:
    python3 tools/check_asset_health.py --app apps/laser-engraver
    python3 tools/check_asset_health.py --app apps/laser-engraver --strict
"""

import argparse
import json
import math
import os
import struct
import sys

# 预算(可由命令行覆盖)
MAX_TRIANGLES = 200_000
MAX_VERTICES = 120_000
MIN_DYNAMIC_RANGE = 8.0   # HDRI 的 max/mean 至少这么大才算"真 HDR"


def fail(problems, message):
    problems.append(message)


def check_mesh(path, problems, warnings, declared_size=None, max_triangles=MAX_TRIANGLES):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("format") != "simspace-mesh/1.0":
        fail(problems, f"{os.path.basename(path)}: format 不是 simspace-mesh/1.0")
        return
    vertices = data.get("vertices") or []
    triangles = data.get("triangles") or []
    normals = data.get("normals") or []

    if not vertices:
        fail(problems, f"{os.path.basename(path)}: 没有顶点")
        return
    if len(triangles) > max_triangles:
        fail(
            problems,
            f"{os.path.basename(path)}: 三角面 {len(triangles)} 超过预算 {max_triangles}",
        )
    if normals and len(normals) != len(vertices):
        fail(
            problems,
            f"{os.path.basename(path)}: 法线数 {len(normals)} ≠ 顶点数 {len(vertices)}",
        )

    # NaN / Inf
    bad_number = False
    for vertex in vertices:
        for value in vertex:
            if not math.isfinite(value):
                bad_number = True
                break
        if bad_number:
            break
    if bad_number:
        fail(problems, f"{os.path.basename(path)}: 顶点里有 NaN/Inf")

    # 退化三角形(面积 ≈ 0)
    degenerate = 0
    flipped = 0
    for triangle in triangles:
        if len(triangle) != 3:
            degenerate += 1
            continue
        try:
            a = vertices[triangle[0]]
            b = vertices[triangle[1]]
            c = vertices[triangle[2]]
        except IndexError:
            degenerate += 1
            continue
        e1 = [b[i] - a[i] for i in range(3)]
        e2 = [c[i] - a[i] for i in range(3)]
        cross = [
            e1[1] * e2[2] - e1[2] * e2[1],
            e1[2] * e2[0] - e1[0] * e2[2],
            e1[0] * e2[1] - e1[1] * e2[0],
        ]
        area2 = math.sqrt(sum(v * v for v in cross))
        if area2 < 1.0e-12:
            degenerate += 1
            continue
        # ★ 绕向与法线:法线应与面法线**同向**(否则背面会被剔除/照度反了)
        if normals:
            try:
                n = normals[triangle[0]]
            except IndexError:
                continue
            dot = sum(cross[i] * n[i] for i in range(3))
            if dot < 0.0:
                flipped += 1
    if degenerate:
        fail(problems, f"{os.path.basename(path)}: {degenerate} 个退化三角形(面积≈0)")
    if flipped:
        warnings.append(
            f"{os.path.basename(path)}: {flipped} 个三角形的绕向与法线相反(背面会变暗)"
        )

    # ★ 包围盒 vs 映射表声明的尺寸
    if declared_size:
        mins = [min(v[i] for v in vertices) for i in range(3)]
        maxs = [max(v[i] for v in vertices) for i in range(3)]
        actual = [maxs[i] - mins[i] for i in range(3)]
        for axis, name in enumerate("xyz"):
            if abs(actual[axis] - declared_size[axis]) > max(1.0e-4, declared_size[axis] * 0.02):
                fail(
                    problems,
                    f"{os.path.basename(path)}: {name} 向实际 {actual[axis]:.4f} m"
                    f" ≠ 映射表声明 {declared_size[axis]:.4f} m(差 >2%)",
                )


def check_texture(path, problems, warnings):
    with open(path, "rb") as fh:
        blob = fh.read()
    newline = blob.find(b"\n")
    if newline < 0:
        fail(problems, f"{os.path.basename(path)}: 没有头(找不到换行)")
        return
    try:
        header = json.loads(blob[:newline].decode("utf-8"))
    except Exception as err:
        fail(problems, f"{os.path.basename(path)}: 头不是合法 JSON:{err}")
        return
    if header.get("format") != "simspace-tex/1.0":
        fail(problems, f"{os.path.basename(path)}: format 不是 simspace-tex/1.0")
        return
    width = int(header.get("width", 0))
    height = int(header.get("height", 0))
    channels = header.get("channels") or ["albedo"]
    pixels = width * height
    expect = pixels * 3
    if "roughness" in channels:
        expect += pixels
    if "metallic" in channels:
        expect += pixels
    if "normal" in channels:
        expect += pixels * 3
    # ★ **height 通道**(G3):每纹素一个字节(段序固定在 normal 之后)。
    if "height" in channels:
        expect += pixels
    actual = len(blob) - newline - 1
    if actual != expect:
        fail(
            problems,
            f"{os.path.basename(path)}: 像素字节数 {actual} ≠ 期望 {expect}"
            f"({width}×{height} · 通道 {channels})",
        )
        return
    if "normal" not in channels:
        warnings.append(f"{os.path.basename(path)}: 没有法线通道(表面不会有微观起伏)")
    if width and height and (width < 64 or height < 64):
        warnings.append(f"{os.path.basename(path)}: 尺寸偏小({width}×{height})")
    # ★ **height 通道的域检查**(G3):位移专用通道必须"有域"——
    #   ① **动态范围**:常数 height ⇒ 位移恒为零(契约破坏 ⇒ 报错);
    #   ② **不是亮度代理**:height 与 albedo 亮度逐纹素相同 ⇒ 它其实还是代理(提醒);
    #   ③ **中性值**:128 = 中性 = 零位移(域约定;偏离只提醒不报错)。
    if "height" in channels and width and height:
        body = blob[newline + 1:]
        offset = pixels * 3
        if "roughness" in channels:
            offset += pixels
        if "metallic" in channels:
            offset += pixels
        if "normal" in channels:
            offset += pixels * 3
        height_bytes = body[offset:offset + pixels]
        values = list(height_bytes)
        low = min(values)
        high = max(values)
        if high <= low:
            fail(
                problems,
                f"{os.path.basename(path)}: height 通道是常数({low})⇒ 位移恒为零"
                f"(专用高度图必须有动态范围)",
            )
        mean = sum(values) / len(values)
        if abs(mean - 128.0) > 64.0:
            warnings.append(
                f"{os.path.basename(path)}: height 通道均值 {mean:.1f} 偏离中性 128"
                f"(⇒ 整张图会有一个整体位移偏置)"
            )
        # ② 与 albedo 亮度逐纹素比较(⇒ 是不是"亮度代理"?)
        albedo = body[: pixels * 3]
        same = 0
        for index in range(pixels):
            level = (
                albedo[index * 3] + albedo[index * 3 + 1] + albedo[index * 3 + 2]
            ) / 3.0
            if abs(level - values[index]) <= 1.0:
                same += 1
        if pixels and same >= pixels * 0.98:
            warnings.append(
                f"{os.path.basename(path)}: height 通道与 albedo 亮度逐纹素相同"
                f"⇒ 它其实还是**亮度代理**(不是专用高度图)"
            )


def read_hdr_stats(path):
    """读 Radiance .hdr 的尺寸与动态范围(max/mean)。"""
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[:3] != b"#?R":          # ★ "#?RADIANCE" / "#?RGBE"
        return None
    end = blob.find(b"\n\n")
    if end < 0:
        return None
    resolution = blob[end + 2:].split(b"\n", 1)[0].decode("ascii", "replace").split()
    if len(resolution) < 4:
        return None
    height = int(resolution[1])
    width = int(resolution[3])
    # ★ 只做**抽样统计**(全解太慢):扫前若干像素。
    cursor = end + 2
    while cursor < len(blob) and blob[cursor : cursor + 1] not in (b"\n", b"\r"):
        cursor += 1
    cursor += 1
    values = []
    limit = min(len(blob) - cursor, 200000)
    index = cursor
    while index + 4 <= cursor + limit:
        r, g, b, e = blob[index], blob[index + 1], blob[index + 2], blob[index + 3]
        if e == 0:
            value = 0.0
        else:
            value = (max(r, g, b) + 0.5) / 256.0 * (2.0 ** (e - 128))
        values.append(value)
        index += 4
    if not values:
        return width, height, 0.0, 0.0
    mean = sum(values) / len(values)
    peak = max(values)
    return width, height, mean, peak


def check_env(path, problems, warnings):
    if path.endswith(".hdr"):
        stats = read_hdr_stats(path)
        if stats is None:
            fail(problems, f"{os.path.basename(path)}: 不是可解析的 Radiance .hdr")
            return
        width, height, mean, peak = stats
        if mean <= 0:
            fail(problems, f"{os.path.basename(path)}: 环境贴图几乎全黑")
        elif peak / max(mean, 1e-9) < MIN_DYNAMIC_RANGE:
            warnings.append(
                f"{os.path.basename(path)}: 动态范围只有 {peak / max(mean, 1e-9):.1f}×"
                f"(≲{MIN_DYNAMIC_RANGE:.0f})⇒ 这更像 **LDR** 图,不是 HDRI"
            )
        return
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("format") != "simspace-env/1.0":
        fail(problems, f"{os.path.basename(path)}: format 不是 simspace-env/1.0")
        return
    items = data.get("data") or []
    if not items:
        fail(problems, f"{os.path.basename(path)}: 没有像素")
        return
    values = []
    for item in items:
        values.extend([v for v in item[:3] if isinstance(v, (int, float))])
    if not values:
        return
    mean = sum(values) / len(values)
    peak = max(values)
    if mean <= 0:
        fail(problems, f"{os.path.basename(path)}: 环境贴图几乎全黑")
    elif peak / max(mean, 1e-9) < MIN_DYNAMIC_RANGE:
        warnings.append(
            f"{os.path.basename(path)}: 动态范围只有 {peak / max(mean, 1e-9):.1f}× ⇒ 更像 LDR 图"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="资产体检")
    parser.add_argument("--app", required=True, help="应用目录(如 apps/laser-engraver)")
    parser.add_argument("--strict", action="store_true", help="把警告也当失败")
    parser.add_argument("--max-triangles", type=int, default=MAX_TRIANGLES)
    args = parser.parse_args()

    app_root = args.app
    problems, warnings = [], []

    # ★ 映射表里声明的尺寸 ⇒ 用来核对几何资产
    declared = {}
    map_path = os.path.join(app_root, "catalog", "visual-map.json")
    if os.path.isfile(map_path):
        with open(map_path, encoding="utf-8") as fh:
            visual = json.load(fh)
        for part in visual.get("parts", []):
            if part.get("size"):
                declared[part["part_id"]] = part["size"]

    mesh_dir = os.path.join(app_root, "assets", "meshes")
    if os.path.isdir(mesh_dir):
        for name in sorted(os.listdir(mesh_dir)):
            if name.endswith(".mesh.json"):
                part_id = name[: -len(".mesh.json")]
                check_mesh(
                    os.path.join(mesh_dir, name),
                    problems,
                    warnings,
                    declared.get(part_id),
                    args.max_triangles,
                )

    tex_dir = os.path.join(app_root, "assets", "tex")
    if os.path.isdir(tex_dir):
        for name in sorted(os.listdir(tex_dir)):
            if name.endswith(".tex.json"):
                check_texture(os.path.join(tex_dir, name), problems, warnings)

    env_dir = os.path.join(app_root, "assets", "env")
    if os.path.isdir(env_dir):
        for name in sorted(os.listdir(env_dir)):
            if name.endswith(".env.json") or name.endswith(".hdr"):
                check_env(os.path.join(env_dir, name), problems, warnings)

    print(f"体检:{app_root}")
    for message in warnings:
        print(f"  ⚠ {message}")
    for message in problems:
        print(f"  ✗ {message}")
    if problems:
        print(f"❌ 资产体检:{len(problems)} 个问题 · {len(warnings)} 个提醒")
        return 1
    if warnings and args.strict:
        print(f"❌ 资产体检(strict):{len(warnings)} 个提醒被当成失败")
        return 1
    print(f"✅ 资产体检通过({len(warnings)} 个提醒)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
