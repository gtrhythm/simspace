#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**A/B 实验汇总** —— 从若干份答案里算出"偏好"与"辨识"两条曲线,并看它们**分不分**。

★ 要回答的那条假设:
  **辨识层与偏好层可以分开** —— 若某个变体"被读成明显是CG/脏污"的比例上升,
  但**偏好**没变 ⇒ 那"照片级"该优化的是**可辨识度**(可测),而不是"更讨好"(不可测)。

⇒ 输出:
  · 每个变体的**偏好胜率**(B 赢的比例);
  · 每个变体的**辨识指标**(例如"像渲染"的比例、"说不清"的比例、按正确材料读出的比例);
  · ★ **两层的分离度**:偏好变化与辨识变化之间的差(越大 ⇒ 越分得开);
  · 一句**结论**(分开了 / 没分开 / 样本太少)。

★ 只用标准库;只读答案与刺激清单。

用法:
    python3 tools/summarize_ab.py --experiment review/experiments/wear_distribution \
        --answers review/experiments/wear_distribution/answers_*.json
"""

import argparse
import glob
import json
import os
import sys
from collections import defaultdict


def load_answers(paths):
    """⇒ [(评审者, {pair_index: 答案})]。"""
    reviewers = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        reviewer = (data.get("reviewer") or {}).get("id") or os.path.basename(path)
        answers = {}
        for item in data.get("answers", []):
            answers[int(item.get("pair", 0))] = item
        reviewers.append((reviewer, answers))
    return reviewers


def main() -> int:
    parser = argparse.ArgumentParser(description="A/B 实验汇总")
    parser.add_argument("--experiment", required=True, help="实验目录")
    parser.add_argument("--answers", nargs="*", default=None, help="答案文件(可多个)")
    args = parser.parse_args()

    manifest_path = os.path.join(args.experiment, "pairs.json")
    if not os.path.isfile(manifest_path):
        raise SystemExit(f"❌ 没有刺激清单:{manifest_path}")
    with open(manifest_path, encoding="utf-8") as fh:
        manifest = json.load(fh)

    answer_files = args.answers
    if not answer_files:
        answer_files = sorted(glob.glob(os.path.join(args.experiment, "answers*.json")))
    answer_files = [p for p in answer_files if not p.endswith("answers_template.json")]
    if not answer_files:
        raise SystemExit(
            f"❌ 没有答案文件(把 answers_template.json 复制成 answers_<评审者>.json 填好)"
        )

    reviewers = load_answers(answer_files)
    pairs = manifest["pairs"]

    # 每个变体的累计
    preference = defaultdict(lambda: {"B": 0, "A": 0, "一样": 0})
    legibility = defaultdict(lambda: {"cg": 0, "unclear": 0, "total": 0})
    total = 0

    for _reviewer, answers in reviewers:
        for index, pair in enumerate(pairs, start=1):
            item = answers.get(index)
            if not item:
                continue
            total += 1
            factor = pair["factor"]
            choice = str(item.get("preference", "")).strip()
            if choice in ("A", "B", "一样"):
                preference[factor][choice] += 1
            else:
                continue
            # ★ 辨识指标:B 侧"像渲染/明显是CG"的比例 + "说不清"的比例
            plausibility_b = str(item.get("plausibility_b", ""))
            material_b = str(item.get("material_b", ""))
            legibility[factor]["total"] += 1
            if plausibility_b in ("像渲染", "明显是CG"):
                legibility[factor]["cg"] += 1
            if material_b == "说不清" or plausibility_b == "说不清":
                legibility[factor]["unclear"] += 1

    print(f"实验 {manifest['name']}(场景 {manifest['scene']})· 评审 {len(reviewers)} 人 · 有效回答 {total} 条")
    print()
    print(f"{'变体':16s} {'偏好B胜':>8s} {'偏好A胜':>8s} {'一样':>6s} {'B像渲染':>9s} {'B说不清':>9s}")
    print("-" * 64)
    rows = []
    # ★ **顺序按刺激清单**(第一个就是基准)⇒ 不能按字母排序(否则"基准"会变成别的变体)。
    order = []
    for pair in pairs:
        if pair["factor"] not in order:
            order.append(pair["factor"])
    for factor in order:
        pref = preference[factor]
        leg = legibility[factor]
        count = max(1, sum(pref.values()))
        b_rate = pref["B"] / count
        a_rate = pref["A"] / count
        cg_rate = leg["cg"] / max(1, leg["total"])
        unclear_rate = leg["unclear"] / max(1, leg["total"])
        same_rate = pref["一样"] / count
        print(
            f"{factor:16s} {b_rate:8.2f} {a_rate:8.2f} {same_rate:6.2f}"
            f" {cg_rate:9.2f} {unclear_rate:9.2f}"
        )
        rows.append((factor, b_rate, cg_rate, unclear_rate))

    # ★ 分离度:偏好变化 与 辨识变化 的差(按变体相对基准的偏移)
    print()
    if len(rows) < 2:
        print("⚠ 变体太少 ⇒ 还看不出分离")
        return 0
    base_preference, base_cg, base_unclear = rows[0][1], rows[0][2], rows[0][3]
    separations = []
    for factor, b_rate, cg_rate, unclear_rate in rows[1:]:
        preference_shift = b_rate - base_preference
        legibility_shift = max(cg_rate - base_cg, unclear_rate - base_unclear)
        separations.append((factor, preference_shift, legibility_shift))
        print(
            f"  {factor:16s} 偏好偏移 {preference_shift:+.2f} · 辨识偏移 {legibility_shift:+.2f}"
            f" · 分离度 {legibility_shift - abs(preference_shift):+.2f}"
        )
    best = max(separations, key=lambda item: item[2] - abs(item[1]))
    separation = best[2] - abs(best[1])
    print()
    if total < 10:
        print(f"⚠ 样本只有 {total} 条 ⇒ 先别下结论(目标 ≥30 对 ×5 人)")
    elif separation >= 0.2:
        print(f"✅ **辨识层与偏好层分得开**(最大分离度 {separation:+.2f},出现在 {best[0]})")
        print("   ⇒ '照片级'该优化的是**可辨识度**(可测),而不是'更讨好'。")
    else:
        print(f"ℹ 分离度只有 {separation:+.2f} ⇒ 暂时**分不开**(或效应太小)")
        print("   ⇒ 多半要更多样本,或换更有区分度的因素(材质/磨损/光照档)。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
