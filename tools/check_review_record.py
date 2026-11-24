#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**评审记录**的校验器（`simspace-review/1.0`）。

★ 这份记录是什么:**观测侧的"读解"** —— 谁(或哪个模型)看了这张图,读成了什么。
  它**不是判定记录**:不进结论链、不进证据链、不能被任何判据引用。

★ 为什么要有格式:审美的度量要能被**复核** ⇒ 谁评的、用哪版提示词、问了什么、答了什么、
  依据是什么,都得落在文件里(否则"模型说好看"就是不可追责的口头禅)。

★ 校验什么:
  · 必备字段与**受控词汇**(问项/答项/评审者类型)⇒ 打错字就红;
  · **图像哈希**与磁盘上的文件一致 ⇒ 记录确实说的是这张图;
  · ★ **结构分离**:记录里**不得**出现判定记录的样子(结论/见证/阈值),
    也**不得**引用判定记录 ⇒ "评审是观测,不是判据"这条纪律落在机器上。

用法:
    python3 tools/check_review_record.py review/hero/hero.review.json
    python3 tools/check_review_record.py --dir review
退出码:0 全过 · 1 有问题 · 2 用法错
"""

import argparse
import hashlib
import json
import os
import sys

# ---- 受控词汇 ---------------------------------------------------------------
REVIEWER_KINDS = ("vlm", "human")
QUESTION_KINDS = ("material", "cleanliness", "function", "plausibility", "preference")

# 每类问项的**允许答案**(受控 ⇒ 不同人/不同模型答的是同一套东西 ⇒ 可比)
ANSWER_OPTIONS = {
    "material": [
        "喷漆钢板", "阳极氧化铝", "铝型材", "裸钢", "不锈钢", "木", "塑料", "橡胶", "玻璃", "说不清",
    ],
    "cleanliness": ["崭新", "保养过", "正常使用", "用旧了", "脏污", "说不清"],
    "function": ["承载", "导向", "驱动", "夹持", "测量", "防护", "散热", "说不清"],
    "plausibility": ["像照片", "像渲染", "明显是CG", "说不清"],
    "preference": ["A", "B", "一样"],
}

# 判定记录的样子 ⇒ 评审记录里出现这些就是**越界**(评审不得带结论)
JUDGMENT_KEYS = ("conclusion", "witness", "threshold", "margin", "判定", "结论", "见证")


def fail(problems, message):
    problems.append(message)


def sha256_of(path):
    with open(path, "rb") as fh:
        return "sha256:" + hashlib.sha256(fh.read()).hexdigest()


def check_record(path, problems):
    with open(path, encoding="utf-8") as fh:
        try:
            record = json.load(fh)
        except Exception as err:
            fail(problems, f"{path}: 不是合法 JSON:{err}")
            return
    if record.get("format") != "simspace-review/1.0":
        fail(problems, f"{path}: format 必须是 simspace-review/1.0")
    for key in ("scene", "shot", "image", "reviewer", "questions", "created"):
        if key not in record:
            fail(problems, f"{path}: 缺 {key}")
    image = record.get("image") or {}
    if "path" not in image:
        fail(problems, f"{path}: image.path 缺")
    elif "sha256" not in image:
        fail(problems, f"{path}: image.sha256 缺(记录必须钉住那张图)")
    elif os.path.isfile(image["path"]):
        actual = sha256_of(image["path"])
        if actual != image["sha256"]:
            fail(problems, f"{path}: 图的哈希与记录不符(记录说的不是这张图)")
    else:
        fail(problems, f"{path}: image.path 指向的文件不存在:{image['path']}")
    reviewer = record.get("reviewer") or {}
    if reviewer.get("kind") not in REVIEWER_KINDS:
        fail(problems, f"{path}: reviewer.kind 必须是 {REVIEWER_KINDS}")
    if reviewer.get("kind") == "vlm":
        for key in ("model", "model_version", "prompt_version"):
            if not reviewer.get(key):
                fail(problems, f"{path}: vlm 评审必须写 {key}(要能追责)")
    questions = record.get("questions")
    if not isinstance(questions, list) or not questions:
        fail(problems, f"{path}: questions 必须是非空数组")
    else:
        for index, item in enumerate(questions):
            kind = item.get("kind")
            if kind not in QUESTION_KINDS:
                fail(problems, f"{path}: questions[{index}].kind = {kind!r} 不认识(只认识 {QUESTION_KINDS})")
                continue
            answer = item.get("answer")
            allowed = ANSWER_OPTIONS.get(kind, [])
            if answer not in allowed:
                fail(problems, f"{path}: questions[{index}].answer = {answer!r} 不在允许答案里")
            confidence = item.get("confidence")
            if not isinstance(confidence, (int, float)) or not (0.0 <= float(confidence) <= 1.0):
                fail(problems, f"{path}: questions[{index}].confidence 必须是 0…1 的数")
            if not item.get("question"):
                fail(problems, f"{path}: questions[{index}].question 缺(问了什么必须留痕)")
    # ★ 结构分离:评审记录里**不得**带判定记录的东西
    text = json.dumps(record, ensure_ascii=False)
    for key in JUDGMENT_KEYS:
        if f'"{key}"' in text:
            fail(problems, f"{path}: 评审记录里出现了判定字段 {key!r} ⇒ 评审**不得**带结论")
    for key in ("records", "judge", "envelope"):
        if f'"{key}"' in text:
            fail(problems, f"{path}: 评审记录里引用了 {key!r} ⇒ 评审**不得**引用判定记录")


def main() -> int:
    parser = argparse.ArgumentParser(description="评审记录校验")
    parser.add_argument("path", nargs="?", help="评审记录文件")
    parser.add_argument("--dir", help="评审记录目录(递归找 *.review.json)")
    args = parser.parse_args()

    files = []
    if args.dir:
        for root, _dirs, names in os.walk(args.dir):
            for name in sorted(names):
                if name.endswith(".review.json"):
                    files.append(os.path.join(root, name))
    elif args.path:
        files.append(args.path)
    else:
        parser.error("要给 path 或 --dir")

    if not files:
        print("❌ 没有找到评审记录")
        return 1

    problems = []
    for path in files:
        check_record(path, problems)

    for message in problems:
        print(f"  ✗ {message}")
    if problems:
        print(f"❌ 评审记录:{len(files)} 份里 {len(problems)} 个问题")
        return 1
    print(f"✅ 评审记录全过({len(files)} 份 · 格式 + 图像哈希 + 结构分离)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
