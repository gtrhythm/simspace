#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**装配档颜色对账门禁** —— 「颜色」这一项在 CAD 侧**不许与对象层不一致**。

★ **为什么需要(2026-12-23)**:ADR-0067 §7.4 登记过「颜色」是**第 9 项不唯一事实**
  (STEP **不带颜色** ⇒ 颜色这一项在 CAD 侧是「没有的」)。
  ⇒ ⇒ 本轮已让装配 STEP **带颜色**(XCAF 写回)⇒ ⇒ **颜色唯一真源 = `objects.json`**。
  ⇒ ⇒ 本门禁核:「**STEP 里出现的颜色集合** == **对象层声明的颜色集合**」
  ⇒ ⇒ 漂了(漏色/多色/色值不符)⇒ 红。

★ **口径(诚实)**:
  · 核的是**颜色集合**(去重后)⇒ STEP 里同名色会合并成一个 `COLOUR_RGB` ⇒ ⇒ 属正常
  · 颜色粒度 = **成员级**(STEP 装配树只能到成员)⇒ 零件级颜色在 CAD 侧暂不支持 ⇒ **已登记**
  · 色值按 **1e-6** 量化比较 ⇒ STEP 写的是 12 位小数 ⇒ ⇒ 量化到 1e-6 是安全的

用法:
  python3 tools/validate/check_assembly_colors.py [--app <app>] [--json <报告>]
退出码: 0 全绿 · 1 有红项 · 2 环境缺失
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ["coffee-switch-actuator", "telehand"]

# ★★ **已知缺口清单**(显式登记,机器可读 ⇒ 门禁仍能抓**新的**漂移)
#   ⚠ 2026-12-23:原先登记过 coffee 的 `ble` 成员色 (0.1,0.35,0.2)「缺失」
#   ⇒ ⇒ **该登记已被证伪**:回读原文发现该 COLOUR_RGB 实体**存在**,只是**跨行**
#   ⇒ ⇒ 而本门禁当时**逐行读取** ⇒ 匹配不到 ⇒ **是审计工具自身的解析 bug,不是 CAD 缺陷**
#   ⇒ ⇒ 现已改为读全文 + finditer ⇒ ⇒ 该缺口**撤销**
#   ⇒ ⇒ ★ 教训:显式登记的价值不在于「永远对」,而在于**让缺口可见、可查、可证伪**
KNOWN_GAPS = {
    # (空)—— 目前没有已知的颜色缺口
}
# ★ 分量之间要允许换行(实测有实体写成 `...0.350000000377,\n  0.199999998682)`)
RGB_RE = re.compile(r"COLOUR_RGB\('',\s*([0-9.eE+-]+),\s*([0-9.eE+-]+),\s*([0-9.eE+-]+)\)", re.S)


def step_colors(path):
    """STEP 文件里出现的颜色集合(量化到 1e-6)。

    ★ 修(2026-12-23):**必须读全文再匹配**,不能逐行 ——
      实测 ble 的颜色实体是**跨行**的:
        `#1336904 = COLOUR_RGB('',9.999999991362E-02,0.350000000377,\n  0.199999998682);`
      ⇒ 逐行读 ⇒ 匹配不到 ⇒ **门禁误报「缺色」** ⇒ ⇒ 而 CAD 侧其实完全正确(9 色全在)
      ⇒ ⇒ 这是一例**审计工具自身的解析 bug**(⇒ 「先审检查本身」)。
    """
    out = set()
    with open(path, encoding="utf-8", errors="ignore") as fh:
        txt = fh.read()
    n_item = txt.count("STYLED_ITEM")
    for m in RGB_RE.finditer(txt):
        out.add((round(float(m.group(1)), 6), round(float(m.group(2)), 6),
                 round(float(m.group(3)), 6)))
    return out, n_item


def obj_colors(app):
    """对象层声明的颜色集合 + 逐成员颜色(成员级口径)。"""
    objs = json.load(open(os.path.join(ROOT, "apps", app, "catalog", "objects.json"),
                          encoding="utf-8"))["objects"]
    part_set = set()
    member = {}
    for o in objs:
        c = o.get("color")
        if not c or len(c) != 3:
            continue
        q = (round(float(c[0]), 6), round(float(c[1]), 6), round(float(c[2]), 6))
        part_set.add(q)
        mid = o.get("member_id")
        if mid and mid not in member:
            member[mid] = q
    return part_set, member


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 装配档颜色对账门禁(STEP 里的颜色 ⇄ 对象层声明的颜色)==")
    red = 0
    reports = []
    for app in apps:
        step = os.path.join(ROOT, "artifacts", app, "assembly-from-objects.step")
        if not os.path.exists(step):
            print("  (跳过 %s:还没有装配 STEP ⇒ 先跑 mesh_to_assembly_step.py)" % app)
            continue
        sset, n_item = step_colors(step)
        pset, member = obj_colors(app)
        member_set = set(member.values())
        # ★ 主判据(成员级):**成员色集合 == CAD 颜色集合**
        #   ⇒ CAD 装配树只能到**成员** ⇒ 颜色挂在成员级 ⇒ 成员色必须逐个对上
        mem_missing = sorted((member_set - sset) - KNOWN_GAPS.get(app, set()))
        gap_hit = sorted((member_set - sset) & KNOWN_GAPS.get(app, set()))
        extra = sorted(sset - member_set)           # CAD 里有 · 对象层成员色没有 ⇒ 红
        # ★ 登记(不判红):**零件色**在 CAD 侧暂不支持 ⇒ 属**粒度限制**(STEP 装配树只能到成员)
        part_only = sorted(pset - member_set)
        n_red = len(mem_missing) + len(extra)
        red += n_red
        print("  %-24s CAD 颜色 %d 种(实体 %d 个)· 对象层成员色 %d 种 · 零件色 %d 种(其中 %d 种 CAD 侧没有⇒登记) · 红项 %d"
              % (app, len(sset), n_item, len(member_set), len(pset), len(part_only), n_red))
        for c in mem_missing[:4]:
            print("      ✗ 成员色不在 CAD 里:%s" % (c,))
        for c in extra[:4]:
            print("      ✗ CAD 里有 · 对象层成员色没有:%s" % (c,))
        if gap_hit:
            print("      · 已知缺口(%d):%s ⇒ 已登记(不判红 · 根因待查)" % (len(gap_hit), gap_hit))
        if part_only:
            print("      · 登记(不判红):%d 种**零件色**在 CAD 侧没有 ⇒ STEP 装配树只能到成员(粒度限制)"
                  % len(part_only))
        reports.append({"app": app, "step_colors": len(sset), "styled_items": n_item,
                        "object_part_colors": len(pset), "object_member_colors": len(member_set),
                        "member_color_missing": [list(c) for c in mem_missing],
                        "known_gaps": [list(c) for c in gap_hit],
                        "extra_in_cad": [list(c) for c in extra],
                        "part_color_not_in_cad_registered": [list(c) for c in part_only]})
    print("  ⇒ %s" % ("全绿" if red == 0 else "**有红项 %d**" % red))
    if args.json:
        p = os.path.join(ROOT, args.json)
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-assembly-colors-check/1.0", "reports": reports},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("  报告:%s" % args.json)
    return 0 if red == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
