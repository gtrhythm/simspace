#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**可辨识度探针** —— 把"这张图被读成了什么"变成**可测、可复核**的记录。

★ 想法(来自长线 goal 的第 ④ 条):审美的"底层"不是"好看",而是
  **真实 / 可信 / 合宜** ⇒ 那些都能变成**离散的读解**:
  "这是什么材料?""这是刚保养过还是用旧的?""这个机构像在做什么?""像照片吗?"
  ⇒ 这比"打个分"稳(离散答案可复核、少量人评可校准),而且**直接服务"照片级"**:
  **照片级的本质 = 每一处表面都被读成了它声称的那个材料。**

★ **模型只做分类,不做偏好拟合** —— 偏好是另一层,另记(questions 里 kind="preference")。

★ 评审者接口(可插拔):一个命令,读 **JSON 请求**(提示词)于 stdin,写 **JSON 响应**于 stdout:
    {"answers": [{"kind": "material", "answer": "喷漆钢板", "confidence": 0.8}, ...]}
  ⇒ 接任何模型都只是换一个适配器;本机没模型时用 `--adapter file:<答案文件>`(人填/桩)。

★ 记录写进 `review/<场景>/<机位>.review.json` ⇒ **与判定记录物理分开**。

用法:
    python3 tools/run_legibility_review.py --image media/demo/quality/refs/hero.rgb \
        --scene hero --shot hero --out review/hero/hero.review.json \
        --adapter file:/tmp/answers.json
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys

# ---- 固定的问题模板(版本化 ⇒ 跨版本可比) ---------------------------------
PROMPT_VERSION = "legibility-v1"

QUESTIONS = [
    {
        "kind": "material",
        "question": "这台设备的主要表面看起来是什么材料?",
        "options": [
            "喷漆钢板", "阳极氧化铝", "铝型材", "裸钢", "不锈钢",
            "木", "塑料", "橡胶", "玻璃", "说不清",
        ],
    },
    {
        "kind": "cleanliness",
        "question": "这台设备看起来是刚保养过,还是用旧了?",
        "options": ["崭新", "保养过", "正常使用", "用旧了", "脏污", "说不清"],
    },
    {
        "kind": "function",
        "question": "画面里的机构看起来像在做什么?",
        "options": ["承载", "导向", "驱动", "夹持", "测量", "防护", "散热", "说不清"],
    },
    {
        "kind": "plausibility",
        "question": "这张图看起来像照片吗?",
        "options": ["像照片", "像渲染", "明显是CG", "说不清"],
    },
]


def sha256_of(path):
    with open(path, "rb") as fh:
        return "sha256:" + hashlib.sha256(fh.read()).hexdigest()


def build_request(image_path, scene, shot):
    return {
        "format": "simspace-legibility-request/1.0",
        "prompt_version": PROMPT_VERSION,
        "scene": scene,
        "shot": shot,
        "image": image_path,
        "questions": QUESTIONS,
    }


def call_adapter(adapter, request):
    """适配器:一个命令,读 stdin(JSON),写 stdout(JSON)。"""
    if adapter.startswith("file:"):
        path = adapter[len("file:") :]
        if not os.path.isfile(path):
            raise SystemExit(f"❌ 答案文件不存在:{path}")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    command = adapter.split()
    result = subprocess.run(
        command,
        input=json.dumps(request, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
    )
    if result.returncode != 0:
        raise SystemExit(
            f"❌ 评审适配器失败(退出码 {result.returncode}):"
            f"{result.stderr.decode('utf-8', 'replace')[:400]}"
        )
    return json.loads(result.stdout.decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="可辨识度探针")
    parser.add_argument("--image", required=True, help="要评审的图(裸 RGB8 或 PNG)")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--shot", required=True)
    parser.add_argument("--out", required=True, help="评审记录输出路径")
    parser.add_argument(
        "--adapter",
        required=True,
        help="评审者适配器:`file:<答案.json>` 或 一个命令(读 JSON 请求于 stdin,写 JSON 响应于 stdout)",
    )
    parser.add_argument("--model", default="unknown", help="模型名(写进记录,便于追责)")
    parser.add_argument("--model-version", default="unknown", help="模型版本")
    parser.add_argument("--kind", default="vlm", choices=("vlm", "human"))
    parser.add_argument("--created", default="2026-11-23")
    args = parser.parse_args()

    if not os.path.isfile(args.image):
        raise SystemExit(f"❌ 没有这张图:{args.image}")

    request = build_request(args.image, args.scene, args.shot)
    response = call_adapter(args.adapter, request)
    answers = response.get("answers")
    if not isinstance(answers, list) or not answers:
        raise SystemExit("❌ 适配器没有给出 answers 数组")

    # 把答案对回问题(留痕:问了什么、答了什么、依据)
    by_kind = {}
    for item in answers:
        by_kind.setdefault(item.get("kind"), item)
    questions = []
    for question in QUESTIONS:
        answer = by_kind.get(question["kind"], {})
        questions.append(
            {
                "kind": question["kind"],
                "question": question["question"],
                "options": question["options"],
                "answer": answer.get("answer", "说不清"),
                "confidence": float(answer.get("confidence", 0.0)),
                "reason": answer.get("reason", ""),
            }
        )

    record = {
        "format": "simspace-review/1.0",
        "scene": args.scene,
        "shot": args.shot,
        "image": {"path": args.image, "sha256": sha256_of(args.image)},
        "reviewer": {
            "kind": args.kind,
            "model": args.model,
            "model_version": args.model_version,
            "prompt_version": PROMPT_VERSION,
        },
        "questions": questions,
        "created": args.created,
        "note": "★ 观测侧的读解记录 ⇒ **不是判定记录**;不进结论链、不能被判据引用。",
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print(f"评审记录写好了:{args.out}({len(questions)} 个问项)")
    for item in questions:
        print(f"    {item['kind']:14s} → {item['answer']}(置信 {item['confidence']:.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
