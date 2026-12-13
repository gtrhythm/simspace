#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G4 的材质族夹具** —— 给 `tools/check_render_quality.sh` 的 14d 用。

★ 做什么:在临时目录里造一套**只有探针件**的场景(映射表 + 交接面 + 网格 + 材质),
  用来机检"透射 / 清漆 / 各向异性 / SSS / 体积吸收"。
★ **不碰仓库里的任何文件**(几何与材质**全部程序化生成** ⇒ 许可干净、不进资产清单)。
★ 探针件是**装饰件**(role=decorative)⇒ 没有成员、也不投影 ⇒ 画面里只有它们自己。

★ 场景(一个机位看四个球 + 一块条纹背景板):
  · `bg`      —— 条纹背景板(给"折射把背景挪位"当参照物)
  · `glass`   —— **透射**玻璃球(transmission + ior)
  · `coat`    —— **清漆**球(第二层 GGX)
  · `brushed` —— **各向异性**拉丝金属球(各向异性 GGX + UV 切线)
  · `skin`    —— **次表面**球(屏幕空间扩散的近似)

用法:
    python3 tools/g4_material_fixture.py --work /tmp/g4 --app apps/laser-engraver
"""

import argparse
import json
import math
import os


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def pose(eye, target):
    """一份**交接面**(相机 + 探针件的位置 + 灯)。"""
    return {
        "format": "simspace-frame-handoff/1.0",
        "step": 0,
        "time_s": 0.0,
        "parts": [
            {
                "part_id": "bg",
                "member_id": "bg",
                "pose": {"position": [0.0, 0.45, 0.0], "orientation": [1.0, 0.0, 0.0, 0.0]},
                "visible": True,
                "decorative": True,
            },
            {
                "part_id": "glass",
                "member_id": "glass",
                "pose": {"position": [-0.09, 0.0, 0.0], "orientation": [1.0, 0.0, 0.0, 0.0]},
                "visible": True,
                "decorative": True,
            },
            {
                "part_id": "coat",
                "member_id": "coat",
                "pose": {"position": [-0.03, 0.0, 0.0], "orientation": [1.0, 0.0, 0.0, 0.0]},
                "visible": True,
                "decorative": True,
            },
            {
                "part_id": "brushed",
                "member_id": "brushed",
                "pose": {"position": [0.03, 0.0, 0.0], "orientation": [1.0, 0.0, 0.0, 0.0]},
                "visible": True,
                "decorative": True,
            },
            {
                "part_id": "skin",
                "member_id": "skin",
                "pose": {"position": [0.09, 0.0, 0.0], "orientation": [1.0, 0.0, 0.0, 0.0]},
                "visible": True,
                "decorative": True,
            },
        ],
        "camera": {
            "member_id": "camera",
            "intrinsics": {
                "resolution_x_px": 800,
                "resolution_y_px": 600,
                "pixel_size_um": 2.2,
                "lens_focal_len_m": 0.012,
            },
            "extrinsics": {"eye": eye, "target": target, "up": [0.0, 0.0, 1.0]},
        },
        "light": {
            "key": {"direction": [0.25, -0.9, 0.35], "intensity": 1.0},
            "fill": {"direction": [-0.6, -0.5, 0.6], "weight": 0.35},
        },
    }


def uv_sphere(radius=0.03, rings=24, segments=32):
    """**UV 球**(带 UV 与法线)⇒ 各向异性高光有切线可用(G3 的接口)。"""
    vertices = []
    normals = []
    uvs = []
    # 顶点 0 = 北极(退化),最后一行 = 南极(退化)。
    for ring in range(rings + 1):
        theta = math.pi * ring / rings
        for segment in range(segments + 1):
            phi = 2.0 * math.pi * segment / segments
            x = math.sin(theta) * math.cos(phi)
            y = math.sin(theta) * math.sin(phi)
            z = math.cos(theta)
            vertices.append([round(radius * x, 9), round(radius * y, 9), round(radius * z, 9)])
            normals.append([round(x, 9), round(y, 9), round(z, 9)])
            uvs.append([round(segment / segments, 9), round(1.0 - ring / rings, 9)])
    triangles = []
    for ring in range(rings):
        for segment in range(segments):
            a = ring * (segments + 1) + segment
            b = a + segments + 1
            triangles.append([a, b, a + 1])
            triangles.append([a + 1, b, b + 1])
    return vertices, normals, triangles, uvs


def plane(half=1.6):
    """**背景板**(带 UV;在 **XZ 平面**上,法线朝 −y ⇒ 正对相机)。"""
    vertices = [
        [-half, 0.0, -half],
        [half, 0.0, -half],
        [half, 0.0, half],
        [-half, 0.0, half],
    ]
    normals = [[0.0, -1.0, 0.0]] * 4
    uvs = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
    triangles = [[0, 1, 2], [0, 2, 3]]
    return vertices, normals, triangles, uvs


def plate(half=0.04):
    """**平板**(在 **XZ 平面**上,法线朝 −y ⇒ 正对相机;UV 的切线 = 水平方向)。"""
    vertices = [
        [-half, 0.0, -half],
        [half, 0.0, -half],
        [half, 0.0, half],
        [-half, 0.0, half],
    ]
    normals = [[0.0, -1.0, 0.0]] * 4
    uvs = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
    triangles = [[0, 1, 2], [0, 2, 3]]
    return vertices, normals, triangles, uvs


def mesh_doc(asset_id, vertices, normals, triangles, uvs, note):
    return {
        "format": "simspace-mesh/1.0",
        "id": asset_id,
        "unit": "m",
        "coordinate_space": "part-local",
        "vertices": vertices,
        "normals": normals,
        "triangles": triangles,
        "uvs": uvs,
        "provenance": {
            "kind": "procedural",
            "source": {"id": "g4-fixture", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": "2026-11-25",
            "note": note,
        },
    }


def material(asset_id, part_id, texture, density, note, base_extra=None, color_a=None, color_b=None):
    """一份材质 DSL(表面层字段由 `base_extra` 给)。"""
    base = {
        "base_color": color_a or [0.8, 0.8, 0.8],
        "base_color_b": color_b or [0.25, 0.25, 0.25],
        "metallic": 0.0,
        "roughness": 0.5,
        "process": "测试件(G4 探针)",
        "color_source": "material",
    }
    base.update(base_extra or {})
    return {
        "format": "material-dsl/1.0",
        "id": asset_id,
        "version": "1.0.0",
        "base": base,
        "structure": {
            "layers": [
                {
                    "id": "base_pattern",
                    "pattern": texture,
                    "coords": "box",
                    "params": {"density": [density, density]},
                }
            ]
        },
        "bindings": [part_id],
        "notes": [note],
        "provenance": {
            "kind": "authored",
            "source": {"id": "material-dsl", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": "2026-11-25",
            "note": "G4 14d 的测试材质(临时目录 · 不进仓库)",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="G4 材质族夹具")
    parser.add_argument("--work", required=True, help="临时目录(会被创建)")
    parser.add_argument("--app", default="apps/laser-engraver", help="应用目录(读资产)")
    args = parser.parse_args()
    work = args.work

    os.makedirs(work, exist_ok=True)
    # 1) 极简映射表:只有探针(装饰件 ⇒ 没有成员、也不投影)。
    write_json(
        os.path.join(work, "map.json"),
        {
            "map_version": "1.0",
            "note": "G4 材质族探针的极简映射表(只有装饰件 ⇒ 没有别的几何挡镜头)",
            "parts": [
                {
                    "part_id": "bg",
                    "kind": "assembly",
                    "role": "decorative",
                    "anchor": "center",
                    "size": [3.2, 3.2, 0.1],
                    "offset": [0.0, 0.0, 0.0],
                    "color": [1.0, 1.0, 1.0],
                    "source": {"id": "g4-probe", "version": "1.0"},
                },
                {
                    "part_id": "glass",
                    "kind": "assembly",
                    "role": "decorative",
                    "anchor": "center",
                    "size": [3.2, 3.2, 0.1],
                    "offset": [0.0, 0.0, 0.0],
                    "color": [1.0, 1.0, 1.0],
                    "source": {"id": "g4-probe", "version": "1.0"},
                },
                {
                    "part_id": "coat",
                    "kind": "assembly",
                    "role": "decorative",
                    "anchor": "center",
                    "size": [0.1, 0.1, 0.1],
                    "offset": [0.0, 0.0, 0.0],
                    "color": [0.8, 0.1, 0.1],
                    "source": {"id": "g4-probe", "version": "1.0"},
                },
                {
                    "part_id": "brushed",
                    "kind": "assembly",
                    "role": "decorative",
                    "anchor": "center",
                    "size": [0.1, 0.1, 0.1],
                    "offset": [0.0, 0.0, 0.0],
                    "color": [0.85, 0.85, 0.88],
                    "source": {"id": "g4-probe", "version": "1.0"},
                },
                {
                    "part_id": "skin",
                    "kind": "assembly",
                    "role": "decorative",
                    "anchor": "center",
                    "size": [0.1, 0.1, 0.1],
                    "offset": [0.0, 0.0, 0.0],
                    "color": [0.9, 0.6, 0.5],
                    "source": {"id": "g4-probe", "version": "1.0"},
                },
            ],
        },
    )
    # 2) 机位:正对四个球(折射偏移/双高光/高光拉伸/边缘透光都在这个机位量)。
    write_json(os.path.join(work, "pose", "front.json"), pose([0.0, -2.2, 0.3], [0.0, 0.0, 0.0]))
    # 3) 网格:一块背景板 + 四个 UV 球。
    mesh_dir = os.path.join(work, "meshes")
    os.makedirs(mesh_dir, exist_ok=True)
    write_json(
        os.path.join(mesh_dir, "bg.mesh.json"),
        mesh_doc("asset://mesh/g4_bg", *plane(), note="G4 14d 的背景板(程序化)"),
    )
    for name in ("glass", "coat", "skin"):
        write_json(
            os.path.join(mesh_dir, f"{name}.mesh.json"),
            mesh_doc(
                f"asset://mesh/g4_{name}",
                *uv_sphere(),
                note=f"G4 14d 的 {name} 探针球(程序化 · 带 UV)",
            ),
        )
    # ★ 拉丝金属用**球**:UV 的切线绕着球转 ⇒ 各向异性高光成"环" ⇒ 环在屏幕上
    #   **横向更宽** ⇒ "拉长"可量(平板的切线是常量 ⇒ 高光要么整块要么没有 ⇒ 量不出来)。
    write_json(
        os.path.join(mesh_dir, "brushed.mesh.json"),
        mesh_doc(
            "asset://mesh/g4_brushed",
            *uv_sphere(),
            note="G4 14d 的拉丝金属探针球(程序化 · 带 UV)",
        ),
    )
    # 4) 材质:**两套** —— G4 版(带新字段)与对照版(同样几何、同样基色,但没有新字段)。
    g4_dir = os.path.join(work, "materials")
    ctrl_dir = os.path.join(work, "materials_ctrl")
    os.makedirs(g4_dir, exist_ok=True)
    os.makedirs(ctrl_dir, exist_ok=True)
    # 背景板:条纹(密度 8/m ⇒ 板宽 3.2 m ⇒ 约 25 道条纹)⇒ 折射偏移量得出来。
    write_json(
        os.path.join(g4_dir, "bg.material.json"),
        material(
            "asset://mat/g4_bg",
            "bg",
            "stripe",
            40.0,
            "条纹背景板(给折射当参照)",
            color_a=[1.0, 1.0, 1.0],
            color_b=[0.05, 0.05, 0.08],
        ),
    )
    write_json(
        os.path.join(ctrl_dir, "bg.material.json"),
        material(
            "asset://mat/g4_bg",
            "bg",
            "stripe",
            40.0,
            "条纹背景板(给折射当参照)",
            color_a=[1.0, 1.0, 1.0],
            color_b=[0.05, 0.05, 0.08],
        ),
    )
    # 玻璃:透射 1.0 · 折射率 1.5 · 极光滑。
    write_json(
        os.path.join(g4_dir, "glass.material.json"),
        material(
            "asset://mat/g4_glass",
            "glass",
            "checker",
            0.5,
            "玻璃:透射 + 折射(IOR 1.5)",
            base_extra={"transmission": 1.0, "ior": 1.5, "roughness": 0.03, "metallic": 0.0},
            color_a=[1.0, 1.0, 1.0],
            color_b=[1.0, 1.0, 1.0],
        ),
    )
    write_json(
        os.path.join(ctrl_dir, "glass.material.json"),
        material(
            "asset://mat/g4_glass",
            "glass",
            "checker",
            0.5,
            "玻璃的对照组:不透明、同样粗糙度",
            base_extra={"roughness": 0.03, "metallic": 0.0},
            color_a=[1.0, 1.0, 1.0],
            color_b=[1.0, 1.0, 1.0],
        ),
    )
    # 清漆:深红车漆 + 清漆层。
    write_json(
        os.path.join(g4_dir, "coat.material.json"),
        material(
            "asset://mat/g4_coat",
            "coat",
            "checker",
            0.5,
            "车漆:底色 + 清漆(第二层 GGX)",
            base_extra={
                "roughness": 0.5,
                "metallic": 0.0,
                "clearcoat": 1.0,
                "clearcoat_roughness": 0.12,
            },
            color_a=[0.55, 0.05, 0.05],
            color_b=[0.55, 0.05, 0.05],
        ),
    )
    write_json(
        os.path.join(ctrl_dir, "coat.material.json"),
        material(
            "asset://mat/g4_coat",
            "coat",
            "checker",
            0.5,
            "车漆的对照组:没有清漆",
            base_extra={"roughness": 0.5, "metallic": 0.0},
            color_a=[0.55, 0.05, 0.05],
            color_b=[0.55, 0.05, 0.05],
        ),
    )
    # 拉丝金属:各向异性 0.9(切线来自 UV)。
    write_json(
        os.path.join(g4_dir, "brushed.material.json"),
        material(
            "asset://mat/g4_brushed",
            "brushed",
            "checker",
            0.5,
            "拉丝金属:各向异性 GGX(切线 = 资产 UV 的切线)",
            base_extra={"roughness": 0.25, "metallic": 1.0, "anisotropy": 0.9},
            color_a=[0.85, 0.85, 0.88],
            color_b=[0.85, 0.85, 0.88],
        ),
    )
    write_json(
        os.path.join(ctrl_dir, "brushed.material.json"),
        material(
            "asset://mat/g4_brushed",
            "brushed",
            "checker",
            0.5,
            "拉丝金属的对照组:各向同性",
            base_extra={"roughness": 0.25, "metallic": 1.0},
            color_a=[0.85, 0.85, 0.88],
            color_b=[0.85, 0.85, 0.88],
        ),
    )
    # 次表面:暖色 + 屏幕空间扩散(近似)。
    write_json(
        os.path.join(g4_dir, "skin.material.json"),
        material(
            "asset://mat/g4_skin",
            "skin",
            "checker",
            0.5,
            "次表面:屏幕空间扩散(近似 · 不是真 BSSRDF)",
            base_extra={"roughness": 0.6, "metallic": 0.0, "sss": 0.9, "sss_radius": 0.03},
            color_a=[0.9, 0.55, 0.45],
            color_b=[0.9, 0.55, 0.45],
        ),
    )
    write_json(
        os.path.join(ctrl_dir, "skin.material.json"),
        material(
            "asset://mat/g4_skin",
            "skin",
            "checker",
            0.5,
            "次表面的对照组:没有扩散",
            base_extra={"roughness": 0.6, "metallic": 0.0},
            color_a=[0.9, 0.55, 0.45],
            color_b=[0.9, 0.55, 0.45],
        ),
    )
    print(f"G4 夹具就绪:{work}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
