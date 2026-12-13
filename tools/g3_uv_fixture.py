#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G3 的 UV 探针夹具** —— 给 `tools/check_render_quality.sh` 的 14c 用。

★ 做什么:在临时目录里造一套**只有探针件**的场景(映射表 + 交接面 + 网格 + 材质 + 贴图),
  用来机检"真 UV 映射 / 各向异性过滤 / 真位移"。
  ★ **不碰仓库里的任何文件**(只读仓库里的资产 ⇒ 拷进临时目录)。
  ★ 探针件是**装饰件**(role=decorative)⇒ 没有成员、也不投影 ⇒ 画面里只有它自己。

★ 场景:
  · `uv_probe.mesh.json` —— 仓库里的探针网格(带 UV);另做一份**去掉 uvs[]** 的副本
    ⇒ 用来对照"盒投影回落"。
  · 贴图:`uv_ramp`(把 UV 编进 albedo ⇒ 能从画面反解 UV)· `detail_fine`(细噪声 ⇒ 测各向异性)。
  · 材质:白底 + `multiply` 细节层 ⇒ **渲出来的颜色就是贴图采样值**。

用法:
    python3 tools/g3_uv_fixture.py --work /tmp/g3 --app apps/laser-engraver
"""

import argparse
import json
import os
import shutil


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
                "part_id": "uv_probe",
                "member_id": "uv_probe",
                "pose": {"position": [0.0, 0.0, 0.0], "orientation": [1.0, 0.0, 0.0, 0.0]},
                "visible": True,
                "decorative": True,
            }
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
            "key": {"direction": [0.4, -0.6, 0.7], "intensity": 1.0},
            "fill": {"direction": [-0.3, -0.6, 0.42], "weight": 0.4},
        },
    }


def material(asset_id, part_id, texture, note):
    return {
        "format": "material-dsl/1.0",
        "id": asset_id,
        "version": "1.0.0",
        "base": {
            "base_color": [1.0, 1.0, 1.0],
            "base_color_b": [1.0, 1.0, 1.0],
            "metallic": 0.0,
            "roughness": 0.9,
            "process": "测试件(G3 探针)",
            "color_source": "material",
        },
        # ★ 结构层用 `checker` + **很低的密度**(每格 2 m)⇒ 探针(0.2 m)整个落在**一格里**
        #   ⇒ 程序化图案给出**常数**(白)⇒ 画面里只有细节层在说话。
        "structure": {
            "layers": [
                {
                    "id": "base_pattern",
                    "pattern": "checker",
                    "coords": "box",
                    "params": {"density": [0.5, 0.5]},
                }
            ]
        },
        "bindings": [part_id],
        "notes": [note],
        "residual": {
            "source": f"asset://tex/{texture}",
            "mode": "multiply",
            "strength": 1.0,
            "scale": 1.0,
            "roughness_strength": 0.0,
            "normal_strength": 0.0,
        },
        "provenance": {
            "kind": "authored",
            "source": {"id": "material-dsl", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": "2026-11-25",
            "note": "G3 14c 的测试材质(临时目录 · 不进仓库)",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="G3 UV 探针夹具")
    parser.add_argument("--work", required=True, help="临时目录(会被创建)")
    parser.add_argument("--app", default="apps/laser-engraver", help="应用目录(读资产)")
    args = parser.parse_args()
    work = args.work
    app = args.app

    os.makedirs(work, exist_ok=True)
    # 1) 极简映射表:只有探针(装饰件 ⇒ 不需要成员)。
    write_json(
        os.path.join(work, "map.json"),
        {
            "map_version": "1.0",
            "note": "G3 UV 探针的极简映射表(只有一个装饰件 ⇒ 没有别的几何挡镜头)",
            "parts": [
                {
                    "part_id": "uv_probe",
                    "kind": "assembly",
                    "role": "decorative",
                    "anchor": "center",
                    "size": [0.2, 0.2, 0.01],
                    "offset": [0.0, 0.0, 0.0],
                    "color": [1.0, 1.0, 1.0],
                    "source": {"id": "g3-uv-probe", "version": "1.0"},
                }
            ],
        },
    )
    # 2) 两个机位:斜视(看 UV 落位)与掠射(看各向异性)。
    write_json(
        os.path.join(work, "pose", "oblique.json"),
        pose([0.7, -1.7, 1.1], [0.0, 0.0, 0.0]),
    )
    write_json(
        os.path.join(work, "pose", "grazing.json"),
        pose([1.8, -3.0, 0.40], [0.0, 0.0, 0.0]),
    )
    # 3) 网格:带 UV / 不带 UV(盒投影回落)。
    src = os.path.join(app, "assets", "meshes", "uv_probe.mesh.json")
    mesh_dir = os.path.join(work, "meshes")
    mesh_plain = os.path.join(work, "meshes_nouv")
    os.makedirs(mesh_dir, exist_ok=True)
    os.makedirs(mesh_plain, exist_ok=True)
    shutil.copy(src, os.path.join(mesh_dir, "uv_probe.mesh.json"))
    with open(src, encoding="utf-8") as fh:
        doc = json.load(fh)
    doc.pop("uvs", None)
    with open(os.path.join(mesh_plain, "uv_probe.mesh.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
    # 4) 贴图:仓库里的三张(uv_ramp / detail_fine / detail_bump_height)拷进临时目录。
    tex_dir = os.path.join(work, "tex")
    os.makedirs(tex_dir, exist_ok=True)
    for name in ("uv_ramp", "detail_fine", "detail_bump_height"):
        shutil.copy(
            os.path.join(app, "assets", "tex", f"{name}.tex.json"),
            os.path.join(tex_dir, f"{name}.tex.json"),
        )
    # 4b) 同一张 bump 贴图的**"没有 height 通道"版本**⇒ 位移回落成亮度代理 ⇒ 做 A/B 对照。
    with open(os.path.join(tex_dir, "detail_bump_height.tex.json"), "rb") as fh:
        blob = fh.read()
    newline = blob.find(b"\n")
    header = json.loads(blob[:newline].decode("utf-8"))
    pixels = header["width"] * header["height"]
    keep = pixels * 3 + pixels + pixels * 3   # albedo | roughness | normal(去掉 metallic 与 height)
    header["channels"] = ["albedo", "roughness", "normal"]
    head = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    with open(os.path.join(tex_dir, "detail_bump_nohgt.tex.json"), "wb") as fh:
        fh.write(head)
        fh.write(blob[newline + 1:newline + 1 + keep])
    # 5) 材质:三个(各自绑定到同一个探针件 ⇒ 每次渲只用一个 ⇒ 材质目录里只有一份时更干净)。
    mat_dir = os.path.join(work, "materials")
    os.makedirs(mat_dir, exist_ok=True)
    write_json(
        os.path.join(mat_dir, "uv_probe.material.json"),
        material(
            "asset://mat/g3_uv_probe",
            "uv_probe",
            "uv_ramp",
            "白底 + uv_ramp 贴图 ⇒ 渲出来的颜色**就是**采样点的 UV",
        ),
    )
    # 各向异性/位移用的材质放在**各自的目录**里(免得同名绑定打架)。
    write_json(
        os.path.join(work, "materials_fine", "uv_probe.material.json"),
        material(
            "asset://mat/g3_fine_probe",
            "uv_probe",
            "detail_fine",
            "白底 + 细噪声贴图 ⇒ 测各向异性过滤",
        ),
    )
    write_json(
        os.path.join(work, "materials_bump", "uv_probe.material.json"),
        material(
            "asset://mat/g3_bump_probe",
            "uv_probe",
            "detail_bump_height",
            "白底 + 带 height 通道的贴图 ⇒ 测真位移",
        ),
    )
    write_json(
        os.path.join(work, "materials_nohgt", "uv_probe.material.json"),
        material(
            "asset://mat/g3_nohgt_probe",
            "uv_probe",
            "detail_bump_nohgt",
            "白底 + **同一张**贴图但**没有 height 通道** ⇒ 位移回落成亮度代理(A/B 对照)",
        ),
    )
    print(f"G3 夹具就绪:{work}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
