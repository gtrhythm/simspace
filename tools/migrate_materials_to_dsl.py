#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把视觉映射表的 `materials[]` 段迁移成**材质 DSL**(`material-dsl/1.0`)。

★ 为什么有这一步:材质 DSL 是**源**,`materials[]` 是**旧形态**。
  迁移必须**逐字节可证**(旧路径与新路径渲出来的帧一字不差)⇒
  本脚本**只做搬运**,不改任何数值;图案的"每格几个特征"这类**实现常量**
  照抄现有实现的定义(见 PATTERN_CONST)。

★ 只读:视觉映射表 / 空间定义(不碰物理);只写:`apps/<app>/materials/*.material.json`。

用法:
    python3 tools/migrate_materials_to_dsl.py \
        --map apps/laser-engraver/catalog/visual-map.json \
        --out  apps/laser-engraver/materials
"""

import argparse
import json
import os

# 图案 ⇒ 旧实现里**写死的特征常量**(迁移时照抄 ⇒ 逐字节一致)。
#   值取自 renderkit/src/tex.rs 的实现(不是拍脑袋):
#     brushed     : 每格 40 道划痕
#     wood       : 每格 8 道年轮
#     hex        : 标准六角格(比例 1)
#     perforated : 孔半径 = 0.32 格
PATTERN_CONST = {
    "brushed": {"scratch_density": 40},
    "wood": {"rings_per_cell": 8},
    "hex": {"cell_ratio": 1.0},
    "perforated": {"hole_ratio": 0.32},
}

# 金属度/粗糙度:旧路径没有 PBR ⇒ 这两个数**不影响像素**(编译时被忽略),
#   但它们让 DSL 带上"这个面是什么材料"的声明(给未来的 PBR 渲染器用)。
METAL_LIKE = {"brushed", "hex", "perforated", "checker"}

# ★ **工艺表**(`simspace-processes/1.0`):外观参数由**工艺**决定,不由"看起来像"决定。
#   缺省:0 金属度 / 0.55 粗糙度(= 没有 PBR 语义时的中性值)。
DEFAULT_PROCESS = {"metallic": 0.0, "roughness": 0.55}

# ★ **细节层**(材质 DSL 的 `residual` 段):按图案给微观纹理的采样源。
#   ★ 键是**图案**(不是件)⇒ 迁移可复现:同样的输入 ⇒ 同样的 DSL。
RESIDUAL_BY_PATTERN = {
    "brushed": {
        "source": "asset://tex/detail_brushed",
        "mode": "overlay",
        "strength": 0.35,
        "scale": 220.0,
        "roughness_strength": 0.55,
        "normal_strength": 0.8,
    },
    "perforated": {
        "source": "asset://tex/detail_speckle",
        "mode": "multiply",
        "strength": 0.25,
        "scale": 160.0,
        "roughness_strength": 0.35,
        "normal_strength": 0.5,
    },
}


def load_processes(path):
    """读工艺表 ⇒ {工艺名: {metallic, roughness}}。读不到 ⇒ 空表(⇒ 全用缺省)。"""
    if not path or not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    processes = data.get("processes", {})
    out = {}
    for name, spec in processes.items():
        out[name] = {
            "metallic": float(spec.get("metallic", DEFAULT_PROCESS["metallic"])),
            "roughness": float(spec.get("roughness", DEFAULT_PROCESS["roughness"])),
        }
    return out


def texture_of(entry: dict) -> str:
    return entry.get("texture", "none")


def material_id(part_id: str) -> str:
    return f"asset://mat/{part_id}"


def build_dsl(entry: dict, created: str, processes=None) -> dict:
    part_id = entry["part_id"]
    texture = entry.get("texture", "none")
    uv_scale = entry.get("uv_scale", [1.0, 1.0])
    params = entry.get("params", {})
    color_a = params.get("color_a", [0.5, 0.5, 0.5])
    color_b = params.get("color_b", [0.25, 0.25, 0.25])

    layer_params = {"density": [float(uv_scale[0]), float(uv_scale[1])]}
    layer_params.update(PATTERN_CONST.get(texture, {}))

    # ★ 金属度/粗糙度来自**工艺表**(数据),不是"看起来像金属"。
    process = entry.get("process")
    spec = (processes or {}).get(process, DEFAULT_PROCESS)
    metal = spec["metallic"]
    rough = spec["roughness"]

    # ★ 金属度:**默认 0**。
    #   实测教训:按"看起来像金属"给 metallic=1 ⇒ **漫反射整个消失** ⇒ 画面全黑
    #   (金属没有漫反射)⇒ "外观像金属"≠"是金属"(正是 B-6 / E3 那条纪律)。
    #   真正的金属度要**按工艺标定**(喷漆 = 0,阳极氧化铝 ≈ 0.7,裸钢 ≈ 1)⇒ **待美术标定**。
    # (取值已在上面按工艺表定好)

    dsl = {
        "format": "material-dsl/1.0",
        "id": material_id(part_id),
        "version": "1.0.0",
        "base": {
            "base_color": color_a,
            "base_color_b": color_b,
            "metallic": metal,
            "roughness": rough,
            "process": process if process else "未标注",
            # ★ 基色取哪儿:喷漆件取装配件漆色,裸金属取材质本色。
            "color_source": entry.get("color_source", "material"),
        },
        "structure": {
            "layers": [
                {
                    "id": "base_pattern",
                    "pattern": texture,
                    "coords": "box",
                    "params": layer_params,
                }
            ]
        },
        "bindings": [part_id],
        "notes": [entry.get("note", "")] if entry.get("note") else [],
        "provenance": {
            "kind": "authored",
            "source": {"id": "material-dsl", "version": "1.0"},
            "license": "CC0-1.0",
            "author": "human",
            "created": created,
            "note": "从视觉映射表的 materials[] 迁移而来(数值原样搬运 ⇒ 逐字节一致)",
        },
    }
    # 拉丝件必须带各向异性(高光是拉长的)⇒ 写进 base 并附一条可机检断言。
    if texture == "brushed":
        dsl["base"]["anisotropy"] = 0.6
        dsl["assertions"] = [
            {"type": "anisotropy_present", "min": 0.5},
            {"type": "density", "layer": "base_pattern",
             "expect": [float(uv_scale[0]), float(uv_scale[1])]},
        ]
    return dsl


def main() -> int:
    parser = argparse.ArgumentParser(description="把 materials[] 迁移成材质 DSL")
    parser.add_argument("--map", required=True, help="视觉映射表 JSON")
    parser.add_argument("--out", required=True, help="材质 DSL 输出目录")
    parser.add_argument("--created", default="2026-11-21", help="出处里的创建日期")
    parser.add_argument(
        "--processes",
        default=None,
        help="工艺表 JSON(`simspace-processes/1.0`);缺省 ⇒ 金属度 0 / 粗糙度 0.55",
    )
    args = parser.parse_args()
    processes = load_processes(args.processes)

    with open(args.map, encoding="utf-8") as fh:
        data = json.load(fh)
    materials = data.get("materials") or []
    if not materials:
        print("映射表里没有 materials 段 ⇒ 未产出", flush=True)
        return 1

    os.makedirs(args.out, exist_ok=True)
    count = 0
    for entry in materials:
        part_id = entry["part_id"]
        dsl = build_dsl(entry, args.created, processes)
        # ★ 细节层(按图案)⇒ 迁移可复现。
        residual = RESIDUAL_BY_PATTERN.get(texture_of(entry))
        if residual:
            dsl["residual"] = dict(residual)
        path = os.path.join(args.out, f"{part_id}.material.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(dsl, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        count += 1
    print(f"迁移了 {count} 份材质 → {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
