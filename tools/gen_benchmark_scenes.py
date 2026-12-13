#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**生成 G8 的标准测试场景**(空间定义 + 视觉映射 + 材质 DSL + 网格)—— 程序化生成 · CC0-1.0。

★ 为什么要有这个脚本:路线图的 G8 要"同场景、同材质"地跟**参考渲染器**对拍。
  ⇒ 场景必须有**一份真源**。本脚本是那份真源的**生成器**:
  它同时产出**我们这一侧**要吃的文件(空间定义 / 视觉映射 / 材质 DSL / 网格)
  和**参考渲染器那一侧**要读的**同一批文件**(`tools/g8_mitsuba_render.py` 直接读它们)
  ⇒ **几何/材质/光/相机在两侧天然一致**,不是"两边各写一遍、 hope 差不多"。

★ 纪律:
  - **只用标准库**(仓库实现树里不许有第三方依赖);
  - **程序化生成** ⇒ 许可干净(CC0-1.0),按 `docs/design/asset-sources-and-license-manifest.md` 登记;
  - **确定性**:同样的输入 ⇒ 逐字节相同的文件(无随机、无时间戳);
  - **不改既有资产**:只写 `apps/benchmark/**` ⇒ 13l 的基准图与全部既有基线一字不动。

用法:
    python3 tools/gen_benchmark_scenes.py            # 写到 apps/benchmark/
    python3 tools/gen_benchmark_scenes.py --check    # 只校验"生成的 == 盘上的"(不写)
"""

import argparse
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_ROOT = os.path.join(ROOT, "apps", "benchmark")

# =============================================================================
# 一、通用约定(与 `apps/laser-engraver/` 的既有格式一致)
# =============================================================================

# ★ **相机内参**:针孔模型 ⇒ `focal_px = lens_focal_len / pixel_size`。
#   10 µm 像素 + 4.396 mm 镜头 ⇒ focal_px = 439.6 ⇒ 320 px 宽 ⇒ 水平视场 **40.000°**。
#   (参考渲染器那一侧用同一组内参换算成 fov ⇒ 两侧的投影完全一致。)
PIXEL_SIZE_UM = 10.0
LENS_FOCAL_LEN_M = 0.004396
RESOLUTION = (320, 240)

# ★ **Cornell 盒的标准 sRGB 基色**(Cornell 原始论文那一套的通行取值)。
#   ★ 我们这一侧:渲染器把件色按 sRGB **解码**成线性反照率(色彩管理 = srgb);
#     参考渲染器那一侧:适配器把**同一个 sRGB 值解码**后直接当线性反照率 ⇒ 两侧同值。
CORNELL_WHITE = (0.73, 0.73, 0.73)
CORNELL_RED = (0.65, 0.05, 0.05)
CORNELL_GREEN = (0.12, 0.45, 0.15)

# ★ **墙厚 / 房间内腔**(米)。
WALL = 0.02
ROOM = 1.0


def srgb_to_linear(value):
    """sRGB → 线性(标准传递函数)—— 与渲染器 `shade::srgb_to_linear` 同一口径。"""
    value = max(0.0, min(1.0, value))
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def member(member_id, position, attrs=None, note=""):
    """空间定义里的一个成员(静态场景 ⇒ 没有状态变量)。"""
    out = {
        "id": member_id,
        "pose": {"position": [float(v) for v in position]},
        "env_accept": ["inertial"],
        "groups": ["scene"],
        "vars": {},
        "attrs": attrs or {},
    }
    if note:
        out["note"] = note
    return out


def attr(value, dim=None, source_id="simspace.benchmark_scenes", version="1.0"):
    out = {"dim": dim, "value": value, "source": {"id": source_id, "version": version}}
    return out


def camera_member(resolution=RESOLUTION):
    return member(
        "camera",
        [0.0, 0.0, 0.0],
        {
            "part_role": attr("camera"),
            "resolution_x_px": attr(float(resolution[0])),
            "resolution_y_px": attr(float(resolution[1])),
            "pixel_size_um": attr(PIXEL_SIZE_UM, "m"),
            "lens_focal_len": attr(LENS_FOCAL_LEN_M, "m"),
        },
        note="相机是成员(SP-43):内参在这里;外参(眼点/目标)由机位表或命令行给。",
    )


def part_entry(part_id, member_id, size, offset, color, role="structure", note=""):
    out = {
        "part_id": part_id,
        "member_id": member_id,
        "kind": "own",
        "role": role,
        "anchor": "center",
        "size": [float(v) for v in size],
        "offset": [float(v) for v in offset],
        "color": [float(v) for v in color],
        "source": {"id": "simspace.benchmark_scenes", "version": "1.0"},
    }
    if note:
        out["note"] = note
    return out


def material_file(material_id, part_id, base_color, roughness, metallic=0.0,
                  emissive=None, clearcoat=None, clearcoat_roughness=None,
                  transmission=None, ior=None, process="", note=""):
    """材质 DSL 文件(`material-dsl/1.0`)—— 词汇表封闭,多一个键就报错。"""
    base = {
        "base_color": [float(v) for v in base_color],
        "base_color_b": [float(v) for v in base_color],
        "metallic": float(metallic),
        "roughness": float(roughness),
        "process": process,
        "color_source": "material",
    }
    if emissive is not None:
        base["emissive"] = [float(v) for v in emissive]
    if clearcoat is not None:
        base["clearcoat"] = float(clearcoat)
        base["clearcoat_roughness"] = float(clearcoat_roughness)
    if transmission is not None:
        base["transmission"] = float(transmission)
        base["ior"] = float(ior)
    out = {
        "format": "material-dsl/1.0",
        "id": "asset://mat/" + material_id,
        "version": "1.0.0",
        "base": base,
        # ★ 图案词汇表是封闭的(没有 "none")⇒ 这里给一个**密度极高**的 checker:
        #   渲染时用 `--texture none` 把它整体关掉 ⇒ 画面是纯基色(与参考渲染器同一口径)。
        "structure": {
            "layers": [
                {
                    "id": "base_pattern",
                    "pattern": "checker",
                    "coords": "box",
                    "params": {"density": [1.0, 1.0]},
                }
            ]
        },
        "bindings": [part_id],
        "notes": [note or process],
        "provenance": {
            "kind": "procedural",
            "source": {"id": "gen_benchmark_scenes", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": "2026-11-26",
            "note": "G8 标准测试场景的材质(程序化生成 · 逐字节可复现)",
        },
    }
    return out


def uv_sphere_mesh(radius=0.25, lon=64, lat=32, mesh_id="asset://mesh/sphere"):
    """UV 球(经纬网格)—— **两侧用同一份网格文件** ⇒ 几何逐点相同。

    ★ **半径 = 0.25 m**(件尺寸 0.5 m 的一半)—— ★ 渲染器**不**把网格缩放到件尺寸
      (网格顶点按**件局部**坐标用,再由件中心平移)⇒ 半径必须自己对上件的尺寸,
      否则球会比盒大四倍。★ 文件名必须是 `<part_id>.mesh.json`(渲染器与参考那一侧
      都按这个名字找)⇒ `sphere.mesh.json`。
    """
    vertices = []
    normals = []
    for row in range(lat + 1):
        phi = math.pi * row / lat
        for col in range(lon):
            theta = 2.0 * math.pi * col / lon
            nx = math.sin(phi) * math.cos(theta)
            ny = math.sin(phi) * math.sin(theta)
            nz = math.cos(phi)
            vertices.append([radius * nx, radius * ny, radius * nz])
            normals.append([nx, ny, nz])
    triangles = []
    for row in range(lat):
        for col in range(lon):
            a = row * lon + col
            b = row * lon + (col + 1) % lon
            c = (row + 1) * lon + (col + 1) % lon
            d = (row + 1) * lon + col
            triangles.append([a, b, c])
            triangles.append([a, c, d])
    return {
        "format": "simspace-mesh/1.0",
        "id": mesh_id,
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": vertices,
        "normals": normals,
        "triangles": triangles,
        "provenance": {
            "kind": "procedural",
            "source": {"id": "gen_benchmark_scenes", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": "2026-11-26",
            "note": "UV 球:%d×%d 经纬网格 · 半径 %g m · 程序化生成(两侧共用同一份网格)" % (lon, lat, radius),
        },
    }


# =============================================================================
# 二、三个标准测试场景
# =============================================================================

def scene_cornell_box():
    """Cornell 盒 —— ★ **L2 对拍的主场景**(我们走路径追踪,对面也走路径追踪)。

    ★ 面光源放在天花板**前缘之外** ⇒ 相机看不到发光面本身:
      我们这一侧的路径追踪**不把发光体画出来**(诚实边界:见 `apps/benchmark/docs/equivalence.md`),
      对面那一侧会画 ⇒ 放在画外 ⇒ 这个**机制差异不进入比较口径**。
    """
    white = CORNELL_WHITE
    red = CORNELL_RED
    green = CORNELL_GREEN
    t = WALL
    r = ROOM
    # ★ **整个房间以世界原点为中心**(内腔 x,y,z ∈ [-0.5, 0.5])。
    #   原因:我们这一侧的**阴影贴图的正交投影固定以世界原点为中心**
    #   (`light::build_light_depth_map` 里写死 `[0,0,0]`)⇒ 场景偏离原点时
    #   阴影覆盖会漏 ⇒ 直射光穿过本该遮挡的件(实测:右墙的影子整片丢失)。
    #   基准场景一律归位 ⇒ 两边的阴影口径才可比(这条差距单列在总账里)。
    cx = cy = cz = 0.0
    parts = [
        # ★ 内腔:x,y,z ∈ [-0.5, 0.5];地面顶面在 z = -0.5;墙的内面在 |x| = 0.5 / y = 0.5。
        part_entry("floor", "floor", (r + 2 * t, r + 2 * t, t), (cx, cy, cz - r / 2 - t / 2), white,
                   note="地面(白)· 顶面 z = -0.5"),
        part_entry("back_wall", "back_wall", (r + 2 * t, t, r), (cx, cy + r / 2 + t / 2, cz), green,
                   note="后墙(绿)· 内面 y = 0.5"),
        part_entry("left_wall", "left_wall", (t, r, r), (cx - r / 2 - t / 2, cy, cz), red,
                   note="左墙(红)· 内面 x = -0.5"),
        part_entry("right_wall", "right_wall", (t, r, r), (cx + r / 2 + t / 2, cy, cz), white,
                   note="右墙(白)· 内面 x = 0.5"),
        part_entry("box_tall", "box_tall", (0.2, 0.2, 0.35), (cx - 0.2, cy - 0.15, cz - r / 2 + 0.175), white,
                   note="高盒(白)· 坐在地面上"),
        part_entry("box_short", "box_short", (0.2, 0.2, 0.2), (cx + 0.2, cy + 0.15, cz - r / 2 + 0.1), white,
                   note="矮盒(白)· 坐在地面上"),
    ]
    materials = {
        "white.material.json": material_file(
            "bench_white", "floor", white, 0.9,
            process="Cornell 盒白墙:朗伯白 · 粗糙度 0.9(镜面瓣关 ⇒ 纯漫反射)",
            note="Cornell 盒的白(地板/天花板/右墙/两个盒)"),
        "red.material.json": material_file(
            "bench_red", "left_wall", red, 0.9,
            process="Cornell 盒红墙:朗伯红 · 粗糙度 0.9",
            note="Cornell 盒的左墙(红)"),
        "green.material.json": material_file(
            "bench_green", "back_wall", green, 0.9,
            process="Cornell 盒绿墙:朗伯绿 · 粗糙度 0.9",
            note="Cornell 盒的后墙(绿)"),
    }
    # ★ 绑定:白墙材质绑到**每一个白件**(视觉映射表的 `materials[]` 是旧路径;
    #   材质 DSL 的 `bindings` 是新路径 ⇒ 一件一个文件、多个绑定更啰嗦 ⇒ 这里白件共用一份)。
    materials["white.material.json"]["bindings"] = [
        "floor", "right_wall", "box_tall", "box_short",
    ]
    members = [
        camera_member(),
        member("floor", [0.0, 0.0, 0.0], note="地板"),
        member("back_wall", [0.0, 0.0, 0.0], note="后墙"),
        member("left_wall", [0.0, 0.0, 0.0], note="左墙"),
        member("right_wall", [0.0, 0.0, 0.0], note="右墙"),
        member("box_tall", [0.0, 0.0, 0.0], note="高盒"),
        member("box_short", [0.0, 0.0, 0.0], note="矮盒"),
    ]
    lights = [
        {
            "id": "key",
            "kind": "directional",
            # ★ 方向(指向光源):**从敞开的正面斜上方**射进来。
            #   ★ **本场景没有天花板**(经典 Cornell 盒有)—— 原因见
            #     `apps/benchmark/docs/equivalence.md` §3:我们这一侧的阴影贴图口径
            #     与参考渲染器的精确阴影**不等价**(实测差一个数量级)⇒ 留着天花板
            #     会让"对拍"变成"比谁的阴影更对"⇒ 这里去掉天花板,把这条差距单列。
            "direction": [0.25, -0.55, 0.80],
            "intensity": 1.0,
            "color": [1.0, 1.0, 1.0],
            "shadow": True,
            "ortho_scale": 2.0,
            "depth_bias": 0.0015,
            "resolution": 2048,
            "source": {"id": "simspace.benchmark_scenes", "version": "1.0"},
            "note": ("★ 主光(平行光 · 强度 1.0)。**为什么不是天花板面光源**:"
                     "我们这一侧的路径追踪**主命中点不做 NEE**(直接光归光栅路径)⇒ "
                     "面光源会**两边都算**(重复计光)⇒ 平行光没有这个问题。"
                     "这条偏离经典 Cornell 盒的地方写进等价性表。"),
        },
    ]
    return {
        "name": "cornell_box",
        "members": members,
        "parts": parts,
        "materials": materials,
        "lights": lights,
        "camera": {
            "eye": [0.0, -1.05, 0.12],
            "target": [0.0, 0.0, -0.03],
            "up": [0.0, 0.0, 1.0],
        },
        "note": "Cornell 盒(标准基色 · 单面光源 · 灯在视锥外)—— L2 对拍主场景",
    }


def scene_crystal_sphere():
    """水晶球 —— ★ **退到 L1/L3**(我们这一侧的透射是**屏幕空间近似**,对面是真 BTDF)。

    ★ 场景:地面 + 竖直背景板 + 玻璃球 ⇒ 球后面有东西可折射 ⇒ 透射机制差异**看得见**。
    """
    floor_color = (0.62, 0.62, 0.63)
    backdrop_color = (0.78, 0.76, 0.72)
    parts = [
        part_entry("floor", "floor", (6.0, 6.0, 0.04), (0.0, 0.0, -0.02), floor_color,
                   note="地面(浅灰)"),
        part_entry("backdrop", "backdrop", (6.0, 0.04, 4.0), (0.0, 2.0, 2.0), backdrop_color,
                   note="背景板(米灰)—— 玻璃球后面有东西可折射"),
        part_entry("sphere", "sphere", (0.5, 0.5, 0.5), (0.0, 0.0, 0.25), (1.0, 1.0, 1.0),
                   note="水晶球(半径 0.25 m · 网格资产)"),
    ]
    materials = {
        "floor.material.json": material_file(
            "bench_crystal_floor", "floor", floor_color, 0.85,
            process="地面:朗伯 · 粗糙度 0.85", note="水晶球场景的地面"),
        "backdrop.material.json": material_file(
            "bench_crystal_backdrop", "backdrop", backdrop_color, 0.9,
            process="背景板:朗伯 · 粗糙度 0.9", note="水晶球场景的背景板"),
        "glass.material.json": material_file(
            "bench_crystal_glass", "sphere", (1.0, 1.0, 1.0), 0.03,
            transmission=1.0, ior=1.5,
            process="光学玻璃:透射 1.0 · 折射率 1.5 · 粗糙度 0.03",
            note="水晶球(玻璃)—— ★ 我们这一侧是**屏幕空间折射近似**"),
    }
    members = [
        camera_member(),
        member("floor", [0.0, 0.0, 0.0], note="地面"),
        member("backdrop", [0.0, 0.0, 0.0], note="背景板"),
        member("sphere", [0.0, 0.0, 0.0], note="水晶球"),
    ]
    lights = [
        {
            "id": "key",
            "kind": "directional",
            "direction": [0.45, -0.62, 0.64],
            "intensity": 1.0,
            "color": [1.0, 1.0, 1.0],
            "shadow": True,
            "ortho_scale": 4.0,
            "depth_bias": 0.002,
            "resolution": 2048,
            "source": {"id": "simspace.benchmark_scenes", "version": "1.0"},
            "note": ("★ 主光(平行光 · 强度 1.0)—— 与参考渲染器那一侧的 `directional` "
                     "发光体一一对应(强度 = 辐照度)。**不设补光**:补光在我们这一侧的"
                     "口径与主光不同(不除 π)⇒ 加了就没法一一对应。"),
        },
    ]
    return {
        "name": "crystal_sphere",
        "members": members,
        "parts": parts,
        "materials": materials,
        "lights": lights,
        "camera": {
            "eye": [0.9, -1.5, 0.62],
            "target": [0.0, 0.0, 0.25],
            "up": [0.0, 0.0, 1.0],
        },
        "note": "水晶球(玻璃球 + 地面 + 背景板)—— ★ 透射机制不同 ⇒ 退到 L1/L3",
    }


def scene_car_paint_sphere():
    """车漆球 —— ★ **L2(带保留)**:两边都是"漫反射 + GGX 基底 + F0=0.04 的第二层清漆"。

    ★ 场景:孤零零一颗球 + 黑背景 + 一盏平行光 ⇒ 比较的是**材质响应**,不是构图。
    """
    paint = (0.55, 0.05, 0.05)
    parts = [
        part_entry("sphere", "sphere", (0.5, 0.5, 0.5), (0.0, 0.0, 0.0), paint,
                   note="车漆球(半径 0.25 m · 网格资产)"),
    ]
    materials = {
        "car_paint.material.json": material_file(
            "bench_car_paint", "sphere", paint, 0.5, metallic=0.0,
            clearcoat=1.0, clearcoat_roughness=0.12,
            process="车漆:深红底色 + 清漆(第二层 GGX · F0 = 0.04)· 基底粗糙度 0.5",
            note="车漆球 —— ★ 清漆层在两侧的**实现不同**(我们是单次散射近似)"),
    }
    members = [
        camera_member(),
        member("sphere", [0.0, 0.0, 0.0], note="车漆球"),
    ]
    lights = [
        {
            "id": "key",
            "kind": "directional",
            "direction": [0.42, -0.58, 0.70],
            "intensity": 1.0,
            "color": [1.0, 1.0, 1.0],
            # ★ **不投影**:孤球是凸的 ⇒ 阴影贴图只会带来自阴影痤疮( acne),
            #   而参考渲染器那一侧的平行光对凸物体没有自阴影 ⇒ 关掉才是**同口径**。
            "shadow": False,
            "ortho_scale": 1.5,
            "depth_bias": 0.0015,
            "resolution": 2048,
            "source": {"id": "simspace.benchmark_scenes", "version": "1.0"},
            "note": "★ 主光(平行光 · 强度 1.0 · 不投影)",
        },
    ]
    return {
        "name": "car_paint_sphere",
        "members": members,
        "parts": parts,
        "materials": materials,
        "lights": lights,
        "camera": {
            "eye": [0.0, -1.6, 0.55],
            "target": [0.0, 0.0, 0.0],
            "up": [0.0, 0.0, 1.0],
        },
        "note": "车漆球(孤球 · 黑背景 · 单主光)—— L2(带实现差异的保留)",
    }


SCENES = [scene_cornell_box, scene_crystal_sphere, scene_car_paint_sphere]


# =============================================================================
# 三、落盘
# =============================================================================

def visual_map(scene):
    members = [{"member_id": "camera", "own_part": False,
                "note": "相机是成员,本体不画(它不是几何件)"}]
    for entry in scene["parts"]:
        members.append({
            "member_id": entry["member_id"],
            "own_part": True,
            "note": "静态场景:本体就是这一个件",
        })
    out = {
        "map_version": "1.0",
        "note": ("★ **G8 标准测试场景的视觉映射表**(程序化生成 · CC0-1.0)。"
                 "约定与 `apps/laser-engraver/catalog/visual-map.json` 一致:"
                 "(1) size 单位米(length);(2) offset 的含义由 anchor 决定(这里一律 center);"
                 "(3) color 是 sRGB 0–1(渲染器按色彩管理解码成线性反照率);"
                 "(4) 几何数值来自 `tools/gen_benchmark_scenes.py`;"
                 "(5) 每个件都是自己成员的本��(kind=own)。"),
        "roles": {
            "structure": "承载结构",
            "motion": "运动件",
            "sensing": "传感器",
            "target": "靶标/工件",
            "decorative": "只画,不进物理结论",
            "support": "支撑物",
            "light": "面光源(自发光)",
        },
        "anchor_convention": {
            "center": "offset = 件中心相对成员原点的偏移(本表全部用这个)",
            "base": "offset = 件底面相对成员 z=0 平面的偏移",
        },
        "members": members,
        "parts": scene["parts"],
        "variants": {},
        "dynamics": [],
        "dynamics_note": "静态场景:没有动力学声明。",
        "lights": scene["lights"],
        "materials": [],
        "materials_note": ("★ 材质走**材质 DSL**(新路径)⇒ 本段留空;"
                           "旧路径的 `materials[]` 不与新路径混用。"),
        "details": {"note": "本表没有细节层(细节层是**装配件**级的子几何,基准场景不需要)。", "items": []},
        "scene_note": scene["note"],
    }
    return out


def space_definition(scene):
    return {
        "members": scene["members"],
        "functions": [],
        "attributes": [],
        "criteria": [],
        # ★ `settings` 段:**内核不许有缺省值**(U-4/U-5)⇒ 每一条上限都显式写出来。
        "settings": {
            "frame": {"name": "benchmark_scene", "units": {"length": "m"}},
            "env_assumptions": [{"id": "inertial"}],
            "step_requests": [
                {
                    "from": 0.0,
                    "to": 1.0,
                    "max_step": 0.5,
                    "reason": "静态场景:只需要一步(渲染器只取第 0 帧的静态几何)",
                }
            ],
            "budget": {"max_steps": 4, "max_substeps": 64},
            "record_policy": {"mode": "full", "block_size": 16},
            "read_ledger": {"max_entries": 8},
            "seed": 20261126,
            "parallel": {"units": 1},
        },
        # ★ **顶层只放内核认识的段** ⇒ 多一个键内核就报 UNKNOWN_TOP_LEVEL_SECTION
        #   (实测踩到)⇒ 场景说明写在 `visual-map.json` 与 `apps/benchmark/README.md` 里。
    }


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1) + "\n"


def build_files():
    """⇒ {相对路径: 文本内容}"""
    files = {}
    for factory in SCENES:
        scene = factory()
        base = "apps/benchmark/scenes/" + scene["name"]
        files[base + "/space.json"] = dumps(space_definition(scene))
        files[base + "/visual-map.json"] = dumps(visual_map(scene))
        for name, material in scene["materials"].items():
            files[base + "/materials/" + name] = dumps(material)
        # 机位表(外参)—— 与 `apps/laser-engraver/catalog/shots.json` 同格式。
        files[base + "/shots.json"] = dumps({
            "format": "simspace-shots/1.0",
            "note": ("★ 机位表:**相机外参**在这里(观测声明 · 不进物理)。"
                     "内参(分辨率 / 像素尺寸 / 焦距)在空间定义的 camera 成员里。"),
            "shots": {
                scene["name"]: {
                    "camera": {
                        "relative_to": "absolute",
                        "eye": scene["camera"]["eye"],
                        "target": scene["camera"]["target"],
                        "up": scene["camera"]["up"],
                    },
                    "light": {
                        "note": "灯光声明在视觉映射表的 `lights[]` 里(渲染光源是视觉层的观测声明)",
                    },
                    "note": scene["note"],
                }
            },
        })
    # ★ 网格资产的**文件名 = 装配件 id**(`<part_id>.mesh.json`)——
    #   渲染器(`--geometry-assets`)与参考那一侧(`g8_mitsuba_render.py`)都按这个名字找。
    files["apps/benchmark/assets/meshes/sphere.mesh.json"] = dumps(
        uv_sphere_mesh())
    return files


def main():
    parser = argparse.ArgumentParser(description="生成 G8 的标准测试场景")
    parser.add_argument("--check", action="store_true",
                        help="只校验盘上的文件与生成结果一致(不写)")
    args = parser.parse_args()

    files = build_files()
    problems = []
    for relative, text in sorted(files.items()):
        path = os.path.join(ROOT, relative)
        if args.check:
            if not os.path.isfile(path):
                problems.append("缺文件:" + relative)
                continue
            with open(path, encoding="utf-8") as fh:
                if fh.read() != text:
                    problems.append("内容不一致:" + relative)
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            print("  ✓ " + relative)
    if args.check:
        if problems:
            for line in problems:
                print("  ✗ " + line)
            return 1
        print("✅ 场景文件与生成器一致(%d 个)" % len(files))
        return 0
    print("✅ 生成完毕:%d 个文件" % len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
