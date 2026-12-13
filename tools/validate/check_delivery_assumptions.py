#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**交付报告的「建模假定台账」机检** —— 关掉 L-12（制造方拿到"无条件的成立"）。

★ **为什么必须有这道检查**：交付报告里给的是"成立 / 不成立"，
  但**每条结论都依赖若干建模假定** ⇒ ⇒ 只看结论会被读成"**无条件的成立**"
  ⇒ ⇒ 制造方按"无条件成立"去下料/选型/验收 ⇒ ⇒ **这是交付里最容易被误读的一处**。

★ **台账是机器可读的**（`apps/<app>/manufacturing/assumptions.json`）⇒
  交付报告由 `tools/package/delivery_sheet.py` **从台账渲染** ⇒ ⇒ 不会手改漂移。

★ **本检查查什么**：
  1. 每台设备都有台账（**不许缺** ⇒ 缺了 = 交付报告在无条件地给结论）。
  2. 每条假定的必填字段齐（id / 假定 / 取值 / **出处** / 依赖的结论 / 方向 / 方向说明 / 兜办法）。
  3. `direction` 只能是三种之一（optimistic / conservative / unknown）。
  4. ★ **方向未知的必须有兜办法，且兜办法必须落到"实测或验收"**
     ⇒ ⇒ 因为"方向未知"⇒ **安全系数兜不住** ⇒ 只写"注意"就是没兜。
  5. 渲染出来的交付报告**确实带这一节**，且**条数与台账一致**（防止渲染漏项）。

用法: python3 tools/validate/check_delivery_assumptions.py
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
DIRECTIONS = ("optimistic", "conservative", "unknown")
REQUIRED = ("id", "assumption", "value", "source", "affects", "direction",
            "direction_note", "action")


def main():
    problems = []
    print("== 交付报告 · 建模假定台账机检（L-12） ==")
    for app in APPS:
        p = os.path.join(ROOT, "apps", app, "manufacturing", "assumptions.json")
        if not os.path.exists(p):
            problems.append("%s: 没有 assumptions.json ⇒ 交付报告在给「无条件的成立」" % app)
            print("  ✗ %-24s 缺台账" % app)
            continue
        with open(p, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        items = doc.get("assumptions") or []
        if not items:
            problems.append("%s: 台账为空 ⇒ 等于没有登记任何假定" % app)
        ids = set()
        n_unknown = 0
        for a in items:
            for k in REQUIRED:
                if not a.get(k) and a.get(k) != 0:
                    problems.append("%s/%s: 缺字段 %s" % (app, a.get("id", "?"), k))
            aid = a.get("id")
            if aid in ids:
                problems.append("%s: 假定 id 重复 %s" % (app, aid))
            ids.add(aid)
            d = a.get("direction")
            if d not in DIRECTIONS:
                problems.append("%s/%s: direction=%r 不在 %s" % (app, aid, d, "/".join(DIRECTIONS)))
            if d == "unknown":
                n_unknown += 1
                act = a.get("action") or ""
                if not any(k in act for k in ("实测", "验收", "仿真")):
                    problems.append("%s/%s: ★ 方向未知 ⇒ 兜办法必须落到「实测/验收/仿真」"
                                    "（只写'注意'等于没兜；现为 %r）" % (app, aid, act[:40]))
        # 渲染一致性
        doc_path = os.path.join(ROOT, "docs", "design", "delivery", "%s.md" % app)
        if os.path.exists(doc_path):
            with open(doc_path, "r", encoding="utf-8") as fh:
                txt = fh.read()
            if "## 结论所依赖的建模假定" not in txt:
                problems.append("%s: 交付报告里没有「结论所依赖的建模假定」这一节" % app)
            else:
                for a in items:
                    if a.get("id") and ("| %s |" % a["id"]) not in txt:
                        problems.append("%s: 交付报告里缺假定行 %s（渲染漏项？）" % (app, a["id"]))
        else:
            problems.append("%s: 交付报告不存在" % app)
        print("  %s %-24s 假定 %d 条（方向未知 %d 条）" % ("✓" if not problems else "·", app, len(items), n_unknown))
    print("结果:%s" % ("全绿" if not problems else "有 %d 项不通过" % len(problems)))
    for p in problems:
        print("  ✗ " + p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
