#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**G8 的入册机检**:对拍报告 + 13n 分离度报告(机器可查)。

★ **为什么要有它**:G8 的结论写在**报告文件**里 ⇒ 结论要能被**机器**复核,
  也要能在**报告被改坏**时报红(负向测试)。
★ **判据**来自 `tools/g8_thresholds.json`(实测 ⇒ 不是拍脑袋)。

★ **查什么**:
  1. 每个场景的报告**都在册** · `level` 与 `level_meaning` 都在(纪律:每个结论都要分级);
  2. 相似度阈值(显示域)+ 能量直方图偏差 + 能量比 + 线性域 RMSE(光传输口径)⇒ 逐项卡;
  3. 分离度报告**在册** + **诚实标注**在(「模型分类器口径」/「不是人评口径」/「模型自洽性检查」)
     + ★ **偏好数据必须标成"没有"**(分类器只分类不拟合偏好 ⇒ 偏好缺失 ⇒ 分离度不可计算);
  4. ★ **可证伪的预测**:某个因素的「说不清率」必须**变体 > 基准** ⇒ 验不出来就红。

用法:
    python3 tools/check_g8_reports.py
    python3 tools/check_g8_reports.py --refs <报告目录> --separation <分离度报告>
退出码:0 全过 · 1 有问题
"""

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THRESHOLDS = os.path.join(ROOT, "tools", "g8_thresholds.json")


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def check_scene(name, rules, report, problems):
    """一个场景的报告 ⇒ 逐项卡。"""
    def fail(message):
        problems.append("%s:%s" % (name, message))

    if report.get("level") != rules["level"]:
        fail("级别不对(报告 %r · 判据 %r)" % (report.get("level"), rules["level"]))
    if not report.get("level_meaning"):
        fail("缺 level_meaning(每个结论都要说清它站在哪一级)")
    similarity = report.get("image_similarity") or {}
    energy = report.get("energy") or {}
    checks = (
        ("ssim", similarity.get("ssim"), rules["min_ssim"], "min"),
        ("pixel_diff_ratio", similarity.get("pixel_diff_ratio"), rules["max_pixel_diff_ratio"], "max"),
        ("histogram_l1", energy.get("histogram_l1"), rules["max_histogram_l1"], "max"),
        ("energy_ratio", energy.get("energy_ratio"), rules["min_energy_ratio"], "min"),
        ("energy_ratio", energy.get("energy_ratio"), rules["max_energy_ratio"], "max"),
        ("rmse_linear", energy.get("rmse_linear"), rules["max_rmse_linear"], "max"),
        ("rmse_linear_clipped", energy.get("rmse_linear_clipped"), rules["max_rmse_linear_clipped"], "max"),
    )
    for label, value, bound, kind in checks:
        if value is None:
            fail("报告里缺 %s" % label)
            continue
        ok = value >= bound if kind == "min" else value <= bound
        if not ok:
            fail("%s = %.6f 不满足 %s %.6f" % (label, value, kind, bound))
    # ★ 两个数各是什么口径 ⇒ 报告里必须写明。
    if "basis" not in (similarity or {}) or "basis" not in (energy or {}):
        fail("报告里没有写明每个数是**显示域**还是**线性域**口径(basis)")


def check_separation(rules, report, problems):
    def fail(message):
        problems.append("separation:%s" % message)

    if not report:
        fail("没有分离度报告")
        return
    if report.get("level") != rules["require_level"]:
        fail("级别不对(%r)" % report.get("level"))
    # ★ 归一化:报告里的标注常带 markdown 粗体标记(★ **不是**人评口径)⇒ 比之前先去掉 `*`。
    text = json.dumps(report, ensure_ascii=False).replace("*", "")
    for label in rules["require_honest_labels"]:
        if label.replace("*", "") not in text:
            fail("报告里没有诚实标注 %r(本轮没有真人 ⇒ 必须写清是『模型分类器口径』)" % label)
    preference = report.get("preference") or {}
    if rules.get("preference_must_be_absent") and preference.get("collected") is not False:
        fail("偏好数据被标成了『已采集』⇒ 分类器**只分类不拟合偏好** + 本轮没有真人 ⇒ 必须标成没有")
    if preference.get("collected") is False and "不可计算" not in text:
        fail("偏好数据缺失 ⇒ 报告里必须写明『分离度不可计算』")
    pairs = report.get("pairs_total") or 0
    if pairs < rules["min_pairs"]:
        fail("刺激对只有 %d 对(判据要求 ≥ %d)" % (pairs, rules["min_pairs"]))
    prediction = rules["falsifiable_prediction"]
    factors = ((report.get("identifiability") or {}).get("by_factor") or {})
    bucket = factors.get(prediction["factor"])
    if not bucket:
        fail("分离度报告里没有因素 %r(可证伪的预测没法验)" % prediction["factor"])
        return
    metric = bucket.get(prediction["metric"]) or {}
    baseline = metric.get("baseline")
    variant = metric.get("variant")
    if baseline is None or variant is None:
        fail("%s.%s 缺 baseline/variant" % (prediction["factor"], prediction["metric"]))
        return
    if not variant > baseline:
        fail("★ 可证伪的预测被推翻:%s.%s 变体(%.3f)没有高于基准(%.3f)⇒ "
             "这个分类器在这个问项上的资格要撤" % (
                 prediction["factor"], prediction["metric"], variant, baseline))


def main():
    parser = argparse.ArgumentParser(description="G8 的入册机检(对拍报告 + 分离度报告)")
    parser.add_argument("--refs", default=os.path.join(ROOT, "apps", "benchmark", "refs"),
                        help="对拍报告目录(每个场景一个子目录)")
    parser.add_argument("--separation", default=os.path.join(
        ROOT, "apps", "benchmark", "experiments", "g8_ab", "separation.json"))
    parser.add_argument("--thresholds", default=THRESHOLDS)
    args = parser.parse_args()

    thresholds = load(args.thresholds)
    problems = []

    for name, rules in sorted(thresholds["scenes"].items()):
        path = os.path.join(args.refs, name, "report.json")
        if not os.path.isfile(path):
            problems.append("%s:报告不在册(%s)" % (name, path))
            continue
        check_scene(name, rules, load(path), problems)

    separation_path = args.separation
    report = None
    if os.path.isfile(separation_path):
        report = load(separation_path)
    check_separation(thresholds["separation"], report, problems)

    if problems:
        for line in problems:
            print("  ✗ " + line)
        print("❌ G8 的入册机检没过(%d 条)" % len(problems))
        return 1
    print("✅ G8 的入册机检全过(%d 个场景的对照报告 + 分离度报告)"
          % len(thresholds["scenes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
