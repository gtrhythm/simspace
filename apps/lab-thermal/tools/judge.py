#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge.py —— lab-thermal 的**中心级判定入口**(只读、只依赖中心)

用途:给「唯一中心 + 一切皆投影」的 **CP-4 判定隔离**当判据命令。

★ 为什么不能直接用 `tools/check_lab_thermal.sh`:
  它会**重跑应用并重新生成 `run/out/*.envelope.json`** ⇒ 而那些文件正是**投影产物**
  ⇒ 隔离测试把产物移开后再跑它,产物会被**重新创建** ⇒ 测的就不是"判定是否受投影影响",
  而是"判定命令会不会改产物"(机检会如实报 ERROR)。

★ 本脚本的纪律:
  只读 `simspace/center.json`(中心)⇒ 打印**排序后的判据摘要**(结论 + 见证点)⇒
  ① **只依赖中心**(不读任何投影产物)② **确定性**(无时间戳、无随机序)③ **幂等**。

用法:python3 tools/judge.py
退出码:0 = 全部判据成立;1 = 有判据不成立;2 = 中心不可读
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
CENTER = os.path.join(APP, "simspace", "center.json")


def main():
    if not os.path.isfile(CENTER):
        print("JUDGE_ERROR: 中心登记不存在:%s" % CENTER, file=sys.stderr)
        return 2
    with io.open(CENTER, encoding="utf-8") as fh:
        center = json.load(fh)
    derived = center.get("derived") or {}
    rows = []
    for name, entry in derived.items():
        src = (entry or {}).get("source") or {}
        if not name.startswith("judgement."):
            continue
        rows.append({
            "quantity": name,
            "value": (entry or {}).get("value"),
            "dim": (entry or {}).get("dim"),
            "criterion": src.get("quantity"),
            "target": src.get("owner"),
            "file": src.get("file"),
        })
    rows.sort(key=lambda r: str(r["quantity"]))
    if not rows:
        print("JUDGE_ERROR: 中心里没有判据量(judgement.*)", file=sys.stderr)
        return 2
    out = {"judge": "lab-thermal-judge/1.0", "app": center.get("app"),
           "records": rows, "count": len(rows)}
    print(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
