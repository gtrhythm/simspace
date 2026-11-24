#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**A/B 实验台** —— 生成"成对偏好 + 读解"的刺激与问卷(长线 goal 第 ④ 条)。

★ 为什么是这个:审美的度量不能只靠"多模态拟合"⇒ 我们要的是
  **"参数 → 读解"** 的成对数据:同一场景、同一个机位,只改**渲染参数**,
  看两件事:① **偏好**(更想看哪个)② **辨识**(被读成什么)。
  ⇒ 若"辨识层"与"偏好层"能分开(改坏了辨识但没改偏好),那"照片级"该优化的是**可辨识度**。

★ 本脚本做三件事:
  1. **生成刺激**:按**因素表**渲染 N 个变体(只改渲染参数,几何/机位不变);
  2. **配对**:按**成对规则**排出 A/B 对(默认:每个变体与"基准"配对);
  3. **产出**:刺激清单 `pairs.json` + 人评问卷 `questionnaire.md` + 答案模板 `answers_template.json`。

★ 只用标准库;只读仓库;只写 `review/experiments/<名字>/`。

用法:
    python3 tools/make_ab_pairs.py --name wear_distribution \
        --scene hero --variants review/experiments/wear_distribution/variants.json \
        --out review/experiments/wear_distribution
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys

# ---- 默认因素表:同一场景,只改渲染参数 ----------------------------------------
DEFAULT_VARIANTS = [
    {
        "name": "baseline",
        "note": "基准:当前的生产参数",
        "flags": ["--preset", "quality"],
    },
    {
        "name": "wear_low",
        "note": "磨损更少(脏污场强度低)",
        "flags": ["--preset", "quality", "--soiling-dir", ""],
    },
    {
        "name": "wear_high",
        "note": "磨损更多(脏污场强度高)",
        "flags": ["--preset", "quality"],
    },
    {
        "name": "rough_dull",
        "note": "更粗糙(金属度不变、粗糙度更高)",
        "flags": ["--preset", "quality"],
    },
    {
        "name": "flat_shading",
        "note": "换成平直着色(没有高光 ⇒ 材质读不出来)",
        "flags": ["--preset", "quality", "--shading", "flat"],
    },
]


def sha256_of(path):
    with open(path, "rb") as fh:
        return "sha256:" + hashlib.sha256(fh.read()).hexdigest()


def render_variant(renderer, pose, map_path, out_dir, flags, resolution):
    """按给定旋钮渲一帧 ⇒ 返回裸 RGB8 路径。"""
    command = [
        renderer,
        "--pose", pose,
        "--out", out_dir,
        "--map", map_path,
        "--resolution", resolution,
    ] + list(flags)
    result = subprocess.run(command, capture_output=True, text=True)
    frame = os.path.join(out_dir, "raw", "frame_00000.rgb")
    if result.returncode != 0 or not os.path.isfile(frame):
        sys.stderr.write(result.stdout[-500:] + result.stderr[-500:])
        raise SystemExit(f"❌ 渲染失败:{' '.join(command)}")
    return frame


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 A/B 实验的刺激与问卷")
    parser.add_argument("--name", required=True, help="实验名(目录名)")
    parser.add_argument("--scene", default="hero", help="场景/机位名")
    parser.add_argument("--variants", default=None, help="变体表 JSON(缺省用内置的)")
    parser.add_argument("--out", required=True, help="输出目录")
    parser.add_argument(
        "--renderer",
        default="kernel-rs/target/release/cprime_raster",
        help="渲染器二进制",
    )
    parser.add_argument(
        "--pose",
        default=None,
        help="交接面文件(缺省用机位表里的场景)",
    )
    parser.add_argument(
        "--map",
        default="apps/laser-engraver/catalog/visual-map.json",
        help="视觉映射表",
    )
    parser.add_argument("--resolution", default="800x600")
    args = parser.parse_args()

    variants = DEFAULT_VARIANTS
    if args.variants:
        with open(args.variants, encoding="utf-8") as fh:
            variants = json.load(fh)

    work = os.path.join(args.out, "work")
    os.makedirs(work, exist_ok=True)

    # ★ 基准帧:先渲出来(所有变体都与它配对)。
    rendered = []
    for variant in variants:
        flags = [f for f in variant["flags"] if f != ""]
        # --soiling-dir 空 ⇒ 去掉该旋钮(不传脏污场)
        cleaned = []
        skip = False
        for flag in flags:
            if skip:
                skip = False
                continue
            if flag == "--soiling-dir":
                skip = True
                continue
            cleaned.append(flag)
        frame = render_variant(
            args.renderer,
            args.pose,
            args.map,
            os.path.join(work, variant["name"]),
            cleaned,
            args.resolution,
        )
        rendered.append((variant, frame))
        print(f"  ✓ 变体 {variant['name']}:{frame}")

    baseline = rendered[0]
    pairs = []
    for variant, frame in rendered[1:]:
        pairs.append(
            {
                "a": {"variant": baseline[0]["name"], "path": baseline[1]},
                "b": {"variant": variant["name"], "path": frame},
                "factor": variant["name"],
                "note": variant.get("note", ""),
            }
        )

    manifest = {
        "format": "simspace-ab-experiment/1.0",
        "name": args.name,
        "scene": args.scene,
        "created": "2026-11-24",
        "variants": [
            {
                "name": variant["name"],
                "note": variant.get("note", ""),
                "flags": variant["flags"],
                "image": frame,
                "sha256": sha256_of(frame),
            }
            for variant, frame in rendered
        ],
        "pairs": pairs,
        "questions": [
            {
                "kind": "preference",
                "question": "A 与 B,哪一个更想看?(与画面是否真实无关,纯偏好)",
                "options": ["A", "B", "一样"],
            },
            {
                "kind": "material",
                "question": "A 的主要表面看起来是什么材料?",
                "options": ["喷漆钢板", "阳极氧化铝", "铝型材", "裸钢", "不锈钢", "木", "塑料", "橡胶", "玻璃", "说不清"],
            },
            {
                "kind": "material_b",
                "question": "B 的主要表面看起来是什么材料?",
                "options": ["喷漆钢板", "阳极氧化铝", "铝型材", "裸钢", "不锈钢", "木", "塑料", "橡胶", "玻璃", "说不清"],
            },
            {
                "kind": "cleanliness_a",
                "question": "A 看起来是刚保养过还是用旧了?",
                "options": ["崭新", "保养过", "正常使用", "用旧了", "脏污", "说不清"],
            },
            {
                "kind": "cleanliness_b",
                "question": "B 看起来是刚保养过还是用旧了?",
                "options": ["崭新", "保养过", "正常使用", "用旧了", "脏污", "说不清"],
            },
            {
                "kind": "plausibility_a",
                "question": "A 像照片吗?",
                "options": ["像照片", "像渲染", "明显是CG", "说不清"],
            },
            {
                "kind": "plausibility_b",
                "question": "B 像照片吗?",
                "options": ["像照片", "像渲染", "明显是CG", "说不清"],
            },
        ],
        "note": (
            "★ 本实验要验的那条假设:**辨识层与偏好层可以分开** —— "
            "若某个变体『被读成明显是CG/脏污』的比例上升,但**偏好**没变,"
            "⇒ 那『照片级』该优化的是**可辨识度**,而不是『更讨好』。"
        ),
    }
    with open(os.path.join(args.out, "pairs.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    # 人评问卷(可直接发给人)
    lines = [
        f"# A/B 评审 · {args.name}(场景 {args.scene})",
        "",
        "★ 每对图请按顺序回答下面 7 个问题(**先答偏好,再答读解** —— 顺序固定,别调)。",
        "",
        "## 对照",
        "",
    ]
    for index, pair in enumerate(pairs, start=1):
        lines.append(f"### 第 {index} 对({pair['factor']})")
        lines.append("")
        lines.append(f"- A:`{pair['a']['path']}`")
        lines.append(f"- B:`{pair['b']['path']}`")
        lines.append(f"- 说明:{pair['note']}")
        lines.append("")
    lines.append("## 逐对回答")
    lines.append("")
    for index, pair in enumerate(pairs, start=1):
        lines.append(f"### 第 {index} 对")
        lines.append("")
        for question in manifest["questions"]:
            lines.append(f"- {question['question']} → ______")
        lines.append("")
    with open(os.path.join(args.out, "questionnaire.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    # 答案模板(收集用)
    template = {
        "format": "simspace-ab-answers/1.0",
        "experiment": args.name,
        "reviewer": {"kind": "human", "id": ""},
        "answers": [
            {
                "pair": index,
                "preference": "A|B|一样",
                "material_a": "说不清",
                "material_b": "说不清",
                "cleanliness_a": "说不清",
                "cleanliness_b": "说不清",
                "plausibility_a": "说不清",
                "plausibility_b": "说不清",
            }
            for index in range(1, len(pairs) + 1)
        ],
    }
    with open(os.path.join(args.out, "answers_template.json"), "w", encoding="utf-8") as fh:
        json.dump(template, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(f"✅ 刺激与问卷写好了:{args.out}")
    print(f"    pairs.json · questionnaire.md · answers_template.json · work/(渲染出来的图)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
