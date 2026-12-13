#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**A/B 盲化视图** —— 按 `docs/design/legibility-ruler-plan.md` §2.4 把"哪边是真"藏起来。

★ **要堵的四个泄漏通道**(§2.4 的表):
  1. **变体名 / note 进问卷** ⇒ 盲化问卷里**只有**盲图文件名 + 问项;
  2. **位置恒定(基准恒 A)** ⇒ **每对掷硬币换位**(可复现:种子 + 对号);
  3. **文件路径可读出旋钮** ⇒ 盲图**按内容哈希改名**(`<sha256[:16]>.rgb`);
  4. **评审者与生成者同源** ⇒ 这一点**堵不住**(同一个模型)⇒ 结论必须降级
     ("模型自洽性检查"),由报告如实标注。

★ **物理分开**:主档案(谁是谁、换位表)在 `--experiment` 目录;**评审者视图**在 `--out` 目录。
  ⇒ 评审者只看得到 `--out`;换位表**不进**盲化视图。

★ 另外生成一张 **接触印相(contact sheet)**:把所有盲图拼成一张 PNG
  ⇒ 模型分类器可以一次看完(而不是一张张看)⇒ 也让"逐张回答"变成"按格子回答"。

★ 只用标准库;不装包;不联网。
"""

import argparse
import hashlib
import json
import os
import struct
import sys
import zlib


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        digest.update(fh.read())
    return digest.hexdigest()


# =============================================================================
# PNG(纯标准库)—— 接触印相用
# =============================================================================

def write_png(path, width, height, pixels):
    """`pixels` = 每像素 3 字节的 RGB 行优先。"""
    raw = bytearray()
    for row in range(height):
        raw.append(0)          # ★ 每行的滤波类型 = 0(None)
        raw.extend(pixels[row * width * 3:(row + 1) * width * 3])

    def chunk(tag, payload):
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
        fh.write(chunk(b"IHDR", header))
        fh.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        fh.write(chunk(b"IEND", b""))


def contact_sheet(images, width, height, columns, path, label_height=16):
    """把若干张图拼成一张 PNG(每格上面一条黑条 ⇒ 格子顺序可数)。"""
    rows = (len(images) + columns - 1) // columns
    sheet_width = columns * width
    sheet_height = rows * (height + label_height)
    canvas = bytearray(sheet_width * sheet_height * 3)
    for index, blob in enumerate(images):
        column = index % columns
        row = index // columns
        origin_x = column * width
        origin_y = row * (height + label_height)
        for y in range(height):
            source = y * width * 3
            target = ((origin_y + y) * sheet_width + origin_x) * 3
            canvas[target:target + width * 3] = blob[source:source + width * 3]
        # 标签条(黑)⇒ 上面的黑条就是"第几格"。
        for y in range(label_height):
            target = ((origin_y + height + y) * sheet_width) * 3
            for x in range(sheet_width):
                offset = target + x * 3
                canvas[offset] = 0
                canvas[offset + 1] = 0
                canvas[offset + 2] = 0
    write_png(path, sheet_width, sheet_height, canvas)


def main():
    parser = argparse.ArgumentParser(description="生成 A/B 盲化视图(防泄漏)")
    parser.add_argument("--experiment", required=True, help="实验目录(主档案那一侧)")
    parser.add_argument("--out", required=True, help="盲化视图输出目录(评审者只看得到这里)")
    parser.add_argument("--seed", type=int, default=20261126, help="换位种子(可复现)")
    parser.add_argument("--resolution", default="320x240", help="WxH(接触印相的格子尺寸)")
    parser.add_argument("--columns", type=int, default=4, help="接触印相的列数")
    args = parser.parse_args()

    manifest_path = os.path.join(args.experiment, "pairs.json")
    if not os.path.isfile(manifest_path):
        raise SystemExit("❌ 没有刺激清单:%s" % manifest_path)
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)
    pairs = manifest["pairs"]
    questions = manifest["questions"]

    os.makedirs(args.out, exist_ok=True)
    images_dir = os.path.join(args.out, "images")
    os.makedirs(images_dir, exist_ok=True)

    # ★ **内容哈希命名**:同一张图 ⇒ 同一个盲名(可核对);看不出旋钮。
    blind_of = {}
    for variant in manifest["variants"]:
        source = variant["image"]
        digest = sha256_of(source)
        blind_name = digest[:16] + ".rgb"
        target = os.path.join(images_dir, blind_name)
        if not os.path.isfile(target):
            with open(source, "rb") as src, open(target, "wb") as dst:
                dst.write(src.read())
        blind_of[variant["name"]] = blind_name

    # ★ **每对掷硬币换位**:种子 + 对号 ⇒ 可复现;基准**不再恒在 A 位**。
    swap_table = []
    blind_pairs = []
    for index, pair in enumerate(pairs, start=1):
        # ★ 确定性"掷硬币":用 sha256(seed, 对号) 的最低位 ⇒ 同参数必得同结果。
        digest = hashlib.sha256(("%d:%d" % (args.seed, index)).encode("utf-8")).digest()
        swapped = (digest[0] & 1) == 1
        a_name = pair["a"]["variant"]
        b_name = pair["b"]["variant"]
        if swapped:
            a_name, b_name = b_name, a_name
        blind_pairs.append({
            "index": index,
            "a_blind": blind_of[a_name],
            "b_blind": blind_of[b_name],
            "swapped": swapped,
        })
        swap_table.append({
            "index": index,
            "a_variant": a_name,
            "b_variant": b_name,
            "swapped": swapped,
            "a_path": pair["a"]["path"],
            "b_path": pair["b"]["path"],
        })

    # ★ **盲化问卷**:没有 factor / note / 原始路径 —— 只有盲图文件名。
    lines = [
        "# A/B 评审(盲化视图)",
        "",
        "★ 每对两张图请按顺序回答下面的问题(**先答偏好,再答读解** —— 顺序固定,别调)。",
        "★ 图的文件名是**内容哈希** ⇒ 不含任何变体信息;哪张是哪边**不要猜**。",
        "",
        "## 对照",
        "",
    ]
    for entry in blind_pairs:
        lines.append("### 第 %d 对" % entry["index"])
        lines.append("")
        lines.append("- A:`images/%s`" % entry["a_blind"])
        lines.append("- B:`images/%s`" % entry["b_blind"])
        lines.append("")
    lines.append("## 逐对回答")
    lines.append("")
    for entry in blind_pairs:
        lines.append("### 第 %d 对" % entry["index"])
        lines.append("")
        for question in questions:
            lines.append("- %s → ______" % question["question"])
        lines.append("")
    with open(os.path.join(args.out, "questionnaire.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")

    template = {
        "format": "simspace-ab-answers/1.0",
        "experiment": manifest["name"] + "-blind",
        "reviewer": {"kind": "human", "id": ""},
        "answers": [
            {
                "pair": entry["index"],
                "preference": "A|B|一样",
                "material_a": "说不清",
                "material_b": "说不清",
                "cleanliness_a": "说不清",
                "cleanliness_b": "说不清",
                "plausibility_a": "说不清",
                "plausibility_b": "说不清",
            }
            for entry in blind_pairs
        ],
    }
    with open(os.path.join(args.out, "answers_template.json"), "w", encoding="utf-8") as fh:
        json.dump(template, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    # ★ **接触印相**:按对号顺序 ⇒ 第 2·k 格 = 第 k 对的 A,第 2·k+1 格 = B。
    width, height = (int(v) for v in args.resolution.lower().split("x"))
    sheet_images = []
    for entry in blind_pairs:
        for key in ("a_blind", "b_blind"):
            with open(os.path.join(images_dir, entry[key]), "rb") as fh:
                sheet_images.append(fh.read())
    sheet_path = os.path.join(args.out, "contact_sheet.png")
    contact_sheet(sheet_images, width, height, args.columns, sheet_path)

    # ★ **换位表**(主档案那一侧 · **不进盲化视图**)。
    key = {
        "format": "simspace-ab-blind-key/1.0",
        "experiment": manifest["name"],
        "seed": args.seed,
        "created": "2026-11-26",
        "note": ("★ **换位表 + 盲名对照**(主档案侧)。评审者视图里**没有**这份文件 ⇒ "
                 "评审者看不到哪边是基准、也看不到旋钮名。"),
        "blind_of_variant": blind_of,
        "pairs": swap_table,
        "sheet_layout": {
            "columns": args.columns,
            "cell_width": width,
            "cell_height": height,
            "order": "按对号:第 2k 格 = 第 k 对的 A,第 2k+1 格 = B(0 起数)",
        },
    }
    key_path = os.path.join(args.experiment, "blind_key.json")
    with open(key_path, "w", encoding="utf-8") as fh:
        json.dump(key, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    # ★ **自检**:盲化视图里不许出现 factor / note / 原始路径。
    leaked = []
    for name in ("questionnaire.md", "answers_template.json"):
        with open(os.path.join(args.out, name), encoding="utf-8") as fh:
            text = fh.read()
        for pair in pairs:
            if pair.get("factor") and pair["factor"] in text:
                leaked.append("%s 里出现了变体名 %s" % (name, pair["factor"]))
            if pair.get("note") and pair["note"] in text:
                leaked.append("%s 里出现了 note" % name)
        for path in [pair["a"]["path"], pair["b"]["path"]]:
            if path in text:
                leaked.append("%s 里出现了原始路径 %s" % (name, path))
    if leaked:
        for line in leaked:
            print("  ✗ 泄漏:" + line, file=sys.stderr)
        raise SystemExit("❌ 盲化视图里仍有泄漏 ⇒ 不许发给评审者")

    print("✅ 盲化视图写好了:%s" % args.out)
    print("   %d 对 · %d 张盲图 · 换位表在 %s(主档案侧)" % (len(blind_pairs), len(sheet_images), key_path))
    print("   接触印相:%s" % sheet_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
