#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**真源一致性对账（P7）** —— 同一个量在**两个真源**里各有一个值 ⇒ 必须对得上。

★ **为什么要有**：Benchmark B6（丝杠）抓到的 **S2i** 就是这种矛盾：
  `variants/screw.json` 写 `backlash@member:axis_z = 50 µm`，
  而 `catalog/parts.json` 的 `nut-antibacklash-t8` 写 `specs.backlash_mm = 0.02 (=20 µm)`
  ⇒ **两个真源差 30 µm** ⇒ 验收单按哪个写都不确定 ⇒ **没人机检就会带着矛盾下单**。
  ⇒ 本工具把这类对账**声明成表**（`apps/<app>/catalog/source-agreement.json`）并**逐条核**：
    · 对得上 ⇒ ✓；
    · 对不上但**已登记**(`status=known_mismatch` + 理由) ⇒ 打印成「已知不一致(已登记)」⇒ **不红**；
    · 对不上且**没登记** ⇒ **红**（新冒出来的矛盾不许藏）。

★ **口径**：只核**声明过的**对账项（不猜、不全局乱扫 ⇒ 不产生噪声）· 长度一律折算成 **m** 再比。

用法: python3 tools/validate/check_source_agreement.py [--app <dir>]... [--json <报告>]
退出码: 0 全部对账项通过(或已登记) · 1 有未登记的矛盾/取值取不到
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def dotted(obj, path):
    """按 `a.b.c` 取值；缺失 ⇒ 返回 None。"""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
                continue
            except (ValueError, IndexError):
                return None
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def resolve(app, spec):
    """按声明取值 ⇒ (值, 单位说明)。取不到 ⇒ (None, 原因)。"""
    path = os.path.join(ROOT, "apps", app, spec["file"])
    if not os.path.exists(path):
        return None, "文件不存在:%s" % spec["file"]
    doc = json.load(open(path, encoding="utf-8"))
    if "part_id" in spec:
        cats = doc.get("categories") or []
        row = None
        for c in cats:
            for r in (c.get("items") or []):
                if r.get("id") == spec["part_id"]:
                    row = r
                    break
            if row:
                break
        if row is None:
            return None, "零件 id 不存在:%s" % spec["part_id"]
        val = dotted(row, spec["field"])
        if val is None:
            return None, "字段不存在:%s" % spec["field"]
    else:
        val = dotted(doc, spec["key"]) if "key" in spec else None
        if val is None:
            return None, "键不存在:%s" % spec.get("key")
    if not isinstance(val, (int, float)):
        return None, "取值不是数值:%r" % (val,)
    return float(val) * float(spec.get("scale", 1.0)), spec.get("unit", "")


def main():
    args = sys.argv[1:]
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
    if not apps:
        apps = APPS
    print("== 真源一致性对账(P7 · 同一量两个真源)==")
    rows = []
    bad = 0
    for app in apps:
        decl_path = os.path.join(ROOT, "apps", app, "catalog", "source-agreement.json")
        if not os.path.exists(decl_path):
            print("  [%s] — 无 catalog/source-agreement.json(该 app 未声明对账项 ⇒ 显式跳过)" % app)
            continue
        decl = json.load(open(decl_path, encoding="utf-8"))
        checks = decl.get("checks") or []
        print("  [%s] 声明对账 %d 项" % (app, len(checks)))
        for c in checks:
            a, aerr = resolve(app, c["a"])
            b, berr = resolve(app, c["b"])
            if a is None or b is None:
                bad += 1
                print("    ✗ %s: 取值取不到(a:%s / b:%s)" % (c.get("id"), aerr or berr, berr or aerr))
                rows.append({"app": app, "id": c.get("id"), "state": "unresolved"})
                continue
            diff = abs(a - b)
            tol = float(c.get("tol_m", 1e-6))
            if diff <= tol:
                print("    ✓ %s: %s ⇒ A=%g %s · B=%g %s · 差 %.3g m(≤%.3g)⇒ 对得上"
                      % (c.get("id"), c.get("quantity", ""), a, c["a"].get("unit", ""),
                         b, c["b"].get("unit", ""), diff, tol))
                state = "agree"
            elif c.get("status") == "known_mismatch":
                print("    ✓ %s: **已知不一致(已登记)** ⇒ A=%g %s · B=%g %s · 差 %.3g m ⇒ %s"
                      % (c.get("id"), a, c["a"].get("unit", ""), b, c["b"].get("unit", ""),
                         diff, c.get("reason", "")))
                state = "known_mismatch"
            else:
                bad += 1
                print("    ✗ %s: **未登记的矛盾** ⇒ A=%g %s · B=%g %s · 差 %.3g m ⇒ 门禁红"
                      % (c.get("id"), a, c["a"].get("unit", ""), b, c["b"].get("unit", ""), diff))
                state = "undeclared_mismatch"
            rows.append({"app": app, "id": c.get("id"), "quantity": c.get("quantity"),
                         "a_m": a, "b_m": b, "diff_m": diff, "tol_m": tol, "state": state,
                         "reason": c.get("reason", "")})
    if "--json" in args:
        out = args[args.index("--json") + 1]
        json.dump(rows, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  报告:%s" % out)
    print("\n结果:%s" % ("全绿(对得上或已登记)" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
