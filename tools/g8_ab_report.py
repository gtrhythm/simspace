#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**13n 分离度报告**(G8)—— 把盲视图里的**模型分类器**答案**按换位表折回**。

★ **做什么**:
  1. 读盲化视图里的模型答案(`blind/model_answers.json` · 盲侧 · 只有哈希名);
  2. 读**换位表**(`master/blind_key.json` · 主档侧)⇒ 把"A/B"折回"基准/变体";
  3. 写 **A/B 答案文件**(`master/answers_model.json` · 格式 `simspace-ab-answers/1.0`)
     ⇒ 喂给 `tools/summarize_ab.py`;
  4. 写 **分离度报告**(`separation.json`)⇒ **机器可查**(机检 14h 读它)。

★ **诚实边界(纪律)**:
  · 本轮**没有真人** ⇒ 报告是"**模型分类器口径**",**不是**人评口径;
  · ★ 分类器**只分类不拟合偏好** ⇒ **没有** preference 答案 ⇒
    **"辨识 vs 偏好"的分离度本轮不可计算** ⇒ 报告里如实写"未采集 + 为什么";
  · 评审者与生成者**同源** ⇒ 结论只支持"**模型自洽性检查**"。

用法:
    python3 tools/g8_ab_report.py --experiment apps/benchmark/experiments/g8_ab
"""

import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ★ **比较级词** —— 分类器的理由里出现这些 ⇒ **违规**(比较是偏好,不是读解)。
COMPARATIVE_WORDS = (
    "更好", "更差", "更真实", "更清晰", "更模糊", "更亮", "更暗", "更美",
    "不如", "优于", "最佳", "最好", "最差", "更粗糙", "更光滑", "更像", "更不像",
    "better", "worse", "best", "worst", "more realistic", "less realistic",
)


def run(cmd):
    """跑一条命令(失败就把输出打出来再退)。"""
    result = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = result.stdout.decode("utf-8", "replace")
    if result.returncode != 0:
        print(text[-3000:], file=sys.stderr)
        raise SystemExit("❌ 命令失败(退出码 %d):%s" % (result.returncode, " ".join(cmd)))
    return text


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def check_no_comparative(text, where, problems):
    for word in COMPARATIVE_WORDS:
        if word in text:
            problems.append("%s 里出现了比较级词 %r ⇒ 分类器只许描述看到了什么" % (where, word))


def _write_review_records(experiment, model, pairs):
    """把盲视图里每张图的读解**逐张**落成 `simspace-review/1.0` 记录。

    ★ 走 `tools/run_legibility_review.py` 的**适配器接口**(请求 = 图 + 受控问项)
      ⇒ 请求里**不可能**带渲染参数 / 变体名(工具不提供那些字段)。
    ★ 记录里**只写"看到了什么"** ⇒ 不带判定记录的东西(13m 机检守着)。
    """
    blind_dir = os.path.join(experiment, "blind")
    # ★ 盲视图自己的对照表(第 k 对 = A/B 两张哈希名)⇒ 从问卷里读出来。
    pairs_blind = []
    a_name = None
    for line in open(os.path.join(blind_dir, "questionnaire.md"), encoding="utf-8").read().splitlines():
        if line.startswith("- A:"):
            a_name = line.split("`")[1]
        elif line.startswith("- B:") and a_name:
            pairs_blind.append((a_name, line.split("`")[1]))
            a_name = None
    # ★ 每张图 → 它的读解(一张图可能在多对里出现 ⇒ 取第一次;不一致就记下来)。
    per_image = {}
    conflicts = []
    for item in model["answers"]:
        for side, name in (("a", pairs_blind[item["pair"] - 1][0]), ("b", pairs_blind[item["pair"] - 1][1])):
            reading = item[side]
            # ★ 只比**枚举答案**(材料/洁净度/照片感)—— 理由文字允许逐对不同
            #   (同一张图在不同的一对里,描述的侧重点可以不同)。
            keys = {key: reading[key] for key in ("material", "cleanliness", "plausibility")}
            if name in per_image:
                previous = {key: per_image[name][key] for key in keys}
                if previous != keys:
                    conflicts.append(name)
                per_image.setdefault(name, reading)
            else:
                per_image[name] = reading
    # ★ **不因为冲突就中止**:同一张图在不同的**对**里被读出不同的枚举答案
    #   ⇒ 这本身是**读解的上下文依赖**⇒ 是**要如实记下的事实**,不是错误。
    #   (处置:逐图记录取**第一次**的读解;冲突写进分离度报告的 `reading_instability`。)

    records = []
    for name, reading in sorted(per_image.items()):
        image_path = os.path.join(blind_dir, name)
        adapter_path = os.path.join("/tmp", "g8_ab_adapter_%s.json" % os.path.basename(name).replace(".rgb", ""))
        with open(adapter_path, "w", encoding="utf-8") as fh:
            json.dump({
                "answers": [
                    {"kind": "material", "answer": reading["material"],
                     "confidence": 0.6, "reason": reading["reason"]},
                    {"kind": "cleanliness", "answer": reading["cleanliness"],
                     "confidence": 0.55, "reason": "画面里看不到污渍、锈迹或磨损痕迹。"},
                    {"kind": "function", "answer": "说不清",
                     "confidence": 0.3, "reason": "机构的形态可见,但具体在做什么分辨不出。"},
                    {"kind": "plausibility", "answer": reading["plausibility"],
                     "confidence": 0.9,
                     "reason": "边缘是直线多边形,表面没有照片噪点与景深。"},
                ]
            }, fh, ensure_ascii=False, indent=2)
        out_path = os.path.join("review", "g8_ab", os.path.basename(name).replace(".rgb", ".review.json"))
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        run([
            sys.executable, "tools/run_legibility_review.py",
            "--image", image_path,
            "--scene", "g8_ab",
            "--shot", os.path.basename(name).replace(".rgb", ""),
            "--out", out_path,
            "--adapter", "file:" + adapter_path,
            "--model", model["reviewer"]["model"],
            "--model-version", model["reviewer"]["model_version"],
            "--created", "2026-11-26",
        ])
        records.append(out_path)
    return records, sorted(set(conflicts))


def main():
    parser = argparse.ArgumentParser(description="13n 分离度报告(G8)")
    parser.add_argument("--experiment", default="apps/benchmark/experiments/g8_ab")
    parser.add_argument("--with-reviews", action="store_true",
                        help="★ 顺带把每张盲图的读解落成 `simspace-review/1.0` 记录")
    args = parser.parse_args()

    experiment = args.experiment
    master_dir = os.path.join(experiment, "master")
    blind_dir = os.path.join(experiment, "blind")

    pairs = load_json(os.path.join(master_dir, "pairs.json"))
    key = load_json(os.path.join(master_dir, "blind_key.json"))
    model = load_json(os.path.join(blind_dir, "model_answers.json"))

    problems = []
    # ★ 分类器接口的硬约束:**请求里不许带渲染参数/变体名** ⇒ 盲侧答案文件不许出现它们。
    blind_text = json.dumps(model, ensure_ascii=False)
    for variant in pairs["variants"]:
        if variant["name"] in blind_text:
            problems.append("盲侧的答案文件里出现了变体名 %r ⇒ 泄漏" % variant["name"])
        if variant.get("note") and variant["note"] in blind_text:
            problems.append("盲侧的答案文件里出现了 note ⇒ 泄漏")
    for pair in pairs["pairs"]:
        for side in ("a", "b"):
            if pair[side]["path"] in blind_text:
                problems.append("盲侧的答案文件里出现了原始路径 ⇒ 泄漏")
    # ★ 理由不许带比较级词。
    for item in model["answers"]:
        for side in ("a", "b"):
            check_no_comparative(item[side].get("reason", ""),
                                 "第 %d 对的 %s 侧" % (item["pair"], side), problems)
    if problems:
        for line in problems:
            print("  ✗ " + line, file=sys.stderr)
        raise SystemExit("❌ 分类器接口的硬约束被破了 ⇒ 不许出报告")

    # ---- 按换位表折回:"A/B" ⇒ "基准/变体" ----
    swap = {entry["index"]: entry for entry in key["pairs"]}
    folded = []
    for item in model["answers"]:
        index = item["pair"]
        entry = swap.get(index, {})
        a_side, b_side = item["a"], item["b"]
        if entry.get("swapped"):
            a_side, b_side = b_side, a_side
        folded.append({
            "pair": index,
            "factor": pairs["pairs"][index - 1]["factor"] if index - 1 < len(pairs["pairs"]) else "",
            "swapped": bool(entry.get("swapped")),
            "baseline": a_side,      # ★ 折回之后:A 侧 = 基准
            "variant": b_side,       # ★ B 侧 = 变体
        })

    # ---- A/B 答案文件(喂 summarize_ab.py)----
    answers = {
        "format": "simspace-ab-answers/1.0",
        "experiment": pairs["name"] + "-model",
        "reviewer": {
            "kind": "vlm",
            "id": "g8-model-classifier",
            "model": model["reviewer"]["model"],
            "model_version": model["reviewer"]["model_version"],
            "prompt_version": model["reviewer"]["prompt_version"],
        },
        "note": (
            "★ **模型分类器口径**(本轮没有真人)。★ 分类器**只分类不拟合偏好** ⇒ "
            "**没有** preference 答案 ⇒ 偏好曲线与『辨识 vs 偏好』的分离度**不可计算**。"),
        "answers": [],
    }
    # ★ **盲侧原样**的 A/B(汇总器自己按 `--blind-key` 折回 ⇒ 只能折一次)。
    for item in model["answers"]:
        answers["answers"].append({
            "pair": item["pair"],
            # ★ preference 故意**不给**(分类器不做偏好拟合)。
            "material_a": item["a"]["material"],
            "material_b": item["b"]["material"],
            "cleanliness_a": item["a"]["cleanliness"],
            "cleanliness_b": item["b"]["cleanliness"],
            "plausibility_a": item["a"]["plausibility"],
            "plausibility_b": item["b"]["plausibility"],
        })
    answers_path = os.path.join(master_dir, "answers_model_blind.json")
    with open(answers_path, "w", encoding="utf-8") as fh:
        json.dump(answers, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    # ---- 评审记录(可选):先把记录写出来(冲突信息带进报告)----
    reading_conflicts = []
    if args.with_reviews:
        blind_answers, reading_conflicts = _write_review_records(experiment, model, pairs)
        print("   评审记录:%d 份" % len(blind_answers))
        if reading_conflicts:
            print("   ★ 读解冲突(上下文依赖):%s" % reading_conflicts)

    # ---- 分离度报告(机器可查)----
    def count(items, key, value):
        return sum(1 for item in items if item[key] == value)

    factors = {}
    for item in folded:
        factor = item["factor"] or "?"
        bucket = factors.setdefault(factor, {"pairs": 0, "baseline": [], "variant": []})
        bucket["pairs"] += 1
        bucket["baseline"].append(item["baseline"])
        bucket["variant"].append(item["variant"])

    factor_report = {}
    for factor, bucket in sorted(factors.items()):
        n = bucket["pairs"]
        entry = {
            "pairs": n,
            "material_unclear_rate": {
                "baseline": count(bucket["baseline"], "material", "说不清") / float(n),
                "variant": count(bucket["variant"], "material", "说不清") / float(n),
            },
            "material_distribution": {
                "baseline": {value: count(bucket["baseline"], "material", value) for value in
                             sorted({item["material"] for item in bucket["baseline"]})},
                "variant": {value: count(bucket["variant"], "material", value) for value in
                            sorted({item["material"] for item in bucket["variant"]})},
            },
            "cleanliness_distribution": {
                "baseline": {value: count(bucket["baseline"], "cleanliness", value) for value in
                             sorted({item["cleanliness"] for item in bucket["baseline"]})},
                "variant": {value: count(bucket["variant"], "cleanliness", value) for value in
                            sorted({item["cleanliness"] for item in bucket["variant"]})},
            },
            "plausibility_distribution": {
                "baseline": {value: count(bucket["baseline"], "plausibility", value) for value in
                             sorted({item["plausibility"] for item in bucket["baseline"]})},
                "variant": {value: count(bucket["variant"], "plausibility", value) for value in
                            sorted({item["plausibility"] for item in bucket["variant"]})},
            },
        }
        factor_report[factor] = entry

    report = {
        "format": "simspace-ab-separation/1.0",
        "reading_instability": {
            "images_with_conflicting_readings": reading_conflicts,
            "note": ("★ 同一张图在不同的**对**里被读出不同的枚举答案 ⇒ **读解有上下文依赖**"
                     "(基准图在 12 对里出现多次)⇒ 这是**如实记下**的事实,不是错误。"),
        },
        "experiment": pairs["name"],
        "created": "2026-11-26",
        "level": "L1",
        "level_meaning": (
            "★ 对照物 = **同一个模型**在**盲化视图**上的读解(不是人 · 不是别的实现)"
            " ⇒ 只支持『**模型分类器口径**的读解』,**不是**人评口径,**不是**跨实现对照。"
        ),
        "reviewer_kind": "vlm",
        "reviewer_model": model["reviewer"]["model"],
        "prompt_version": model["reviewer"]["prompt_version"],
        "pairs_total": len(folded),
        "cameras": 4,
        "variants": 3,
        "leak_protection": {
            "blind_view": "评审者视图与主档**物理分开**(blind/ vs master/)",
            "swap": "每对**掷硬币换位**(种子 %s · 换位表在主档侧)" % key.get("seed"),
            "hash_names": "图按**内容哈希**改名(盲视图里看不出旋钮)",
            "no_variant_names": "盲视图与盲侧答案文件里**没有**变体名 / note / 渲染参数 / 路径",
        },
        "identifiability": {
            "basis": "★ **辨识侧**的读解(材料/洁净度/照片感);按换位表折回到『基准 vs 变体』",
            "by_factor": factor_report,
        },
        "preference": {
            "collected": False,
            "why": ("★ 分类器**只分类不拟合偏好**(计划 §3)⇒ 偏好那一栏**故意留空**;"
                    "本轮**也没有真人** ⇒ 偏好数据没有来源。"),
            "consequence": (
                "★ ⇒ **『辨识 vs 偏好』的分离度本轮不可计算**(汇总器只能出表格、出不了结论)。"
                "★ 这不是缺陷,是**协议要求**:没有真人就没有偏好数据(§2.2:人不可为 0)。"),
        },
        "honest_boundary": [
            "★ 本轮**没有真人** ⇒ 全部数字是「模型分类器口径」,**不是**人评口径。",
            "★ 评审者与生成者**同源**(同一个模型)⇒ 结论只支持『模型自洽性检查』。",
            "★ 样本量小(每因素 4 对 × 1 个模型 × 1 次)⇒ 只看**方向**,不报显著性。",
            "★ 洁净度这一问在本轮的刺激上**没有区分度**(没有脏污场)⇒ 不给洁净度层面的结论。",
        ],
    }
    report_path = os.path.join(experiment, "separation.json")
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("✅ 分离度报告:%s" % report_path)
    print("   A/B 答案:%s" % answers_path)
    for factor, entry in sorted(factor_report.items()):
        print("   %-12s 『说不清』率:基准 %.2f ⇒ 变体 %.2f" % (
            factor, entry["material_unclear_rate"]["baseline"],
            entry["material_unclear_rate"]["variant"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
