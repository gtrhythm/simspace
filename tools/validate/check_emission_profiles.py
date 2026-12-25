#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**发射档产物 ⇄ 文档 对账门禁** —— 「文档里的数 == 产物实测」。

★ **为什么要有(2026-12-18)**:用户要求「每个算法的说明文档」要写**发射出来的结果**
  (不是源码/函数名)⇒ 我写了 `docs/design/emission-profiles.md` ⇒ ★ 但**文档会漂**:
  旧文档就漂过三处(精确档颜色「0 色」实际 4 色/27 带色成员 · 兜底「部分件」实际 0 件 ·
  「两档不是同一形体」只给结论没给数)⇒ ⇒ 所以本文档的每个数必须有**机检盯着**。

★ **本门禁做什么**:重跑产物实测(tools/validate/measure_emission_profiles.py 的同一套口径)
  ⇒ 与 `docs/design/emission-profiles.expected.json`(**期望值**,人工审定)逐项对账
  ⇒ 差一个数 ⇒ **红** ⇒ ⇒ 「产物漂了 ⇒ 文档自动红」。

★ **查哪些指标**(选**由几何决定、产物重跑应稳定**的;**文件大小不查**——它随压缩/格式微动):
  每档:实体数 · 面数 · 命名覆盖 · 颜色覆盖 · 装配层级 · 缺件数
  外加:精确档逐件体积 rel_err 的中位与最大(精度边界的实测值)

用法: python3 tools/validate/check_emission_profiles.py [--json <报告>]
退出码: 0 全绿 · 1 有红项
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
EXPECTED = os.path.join(ROOT, "docs", "design", "emission-profiles.expected.json")
sys.path.insert(0, os.path.join(ROOT, "tools", "validate"))
import measure_emission_profiles as mep  # noqa: E402

# 逐档查的指标(精确相等)
PER_PROFILE = [("solids", "实体数"), ("faces", "面数"),
                ("product_names", "命名覆盖"), ("colour_rgb", "颜色覆盖"),
                ("nauo", "装配层级")]
# 精确档额外查
EXTRA = [("solid_gap", "缺件数")]


def measure_all():
    out = {}
    for app in mep.APPS:
        rec = mep.measure_app(app)
        prof = {}
        for key in ("facet_profile", "flat_profile", "tree_profile", "exact_profile"):
            if key in rec:
                prof[key] = rec[key]
        out[app] = prof
    return out


def exact_profile_extras(art, prof):
    """精确档的缺件数 + 逐件 rel_err 中位/最大(从该台自己的精确档报告读)。"""
    ex = prof.get("exact_profile")
    if not ex:
        return
    rep = os.path.join(art, "assembly-exact.report.json")
    if os.path.exists(rep):
        try:
            d = json.load(open(rep, encoding="utf-8"))
            errs = sorted(v["rel_err"] for v in (d.get("volumes") or [])
                          if v.get("rel_err") is not None)
            if errs:
                ex["rel_err_median"] = errs[len(errs) // 2]
                ex["rel_err_max"] = errs[-1]
            ex["analytic"] = d.get("analytic")
            ex["faceted"] = d.get("faceted")
            ex["colored_members"] = d.get("colored_members")
        except Exception as exc:
            ex["report_error"] = str(exc)[:120]


def main():
    out = None
    if "--json" in sys.argv:
        i = sys.argv.index("--json")
        if i + 1 < len(sys.argv):
            out = sys.argv[i + 1]
    measured = measure_all()
    for app, prof in measured.items():
        art = os.path.join(ROOT, "artifacts", app)
        exact_profile_extras(art, prof)

    # ★ `--write`:把当前实测落成**期望值**(第一次用;之后产物漂了 ⇒ 门禁红 ⇒ 人来审定)
    if "--write" in sys.argv:
        exp = {"schema": "simspace-emission-profiles-expected/1.0",
               "note": ("★ **期望值**(人工审定)⇒ 门禁重跑实测并逐项对账 ⇒ "
                        "产物漂了 ⇒ 文档与本文件都红 ⇒ 防止『文档里的数』过时。"
                        "★ 不查文件大小(随压缩/格式微动);查几何计数与精度边界的实测值。"),
               "apps": {}}
        for app, prof in sorted(measured.items()):
            rec = {}
            for pkey, pdata in prof.items():
                if not isinstance(pdata, dict):
                    continue
                sub = {}
                for key, label in PER_PROFILE:
                    if pdata.get(key) is not None:
                        sub[key] = pdata[key]
                if pkey == "exact_profile":
                    for key in ("solid_gap", "rel_err_median", "rel_err_max",
                                "analytic", "faceted", "colored_members"):
                        if pdata.get(key) is not None:
                            sub[key] = pdata[key]
                if sub:
                    rec[pkey] = sub
            exp["apps"][app] = rec
        with open(EXPECTED, "w", encoding="utf-8") as fh:
            json.dump(exp, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("已写期望值:%s" % os.path.relpath(EXPECTED, ROOT))
        return 0

    if not os.path.exists(EXPECTED):
        print("  [FAIL] 缺 %s ⇒ 第一次用 --write 生成期望值"
              % os.path.relpath(EXPECTED, ROOT))
        return 1
    expected = json.load(open(EXPECTED, encoding="utf-8"))

    print("== 发射档产物 ⇄ 文档 期望值 对账 ==")
    bad = 0
    checked = 0
    for app, prof in sorted(measured.items()):
        exp_app = (expected.get("apps") or {}).get(app) or {}
        if not exp_app:
            print("  [FAIL] %s: 期望值里没有这台 ⇒ 文档/产物不同步" % app)
            bad += 1
            continue
        for pkey, pdata in prof.items():
            if not isinstance(pdata, dict):
                continue
            exp_sub = exp_app.get(pkey) or {}
            for key, label in PER_PROFILE:
                exp = exp_sub.get(key)
                if exp is None:
                    continue
                got = pdata.get(key)
                checked += 1
                if got != exp:
                    print("  [FAIL] %s · %s · %s: 文档写 %r,产物实测 %r ⇒ **文档已过时**"
                          % (app, pkey, label, exp, got))
                    bad += 1
        for key, label in EXTRA:
            if key not in prof.get("exact_profile", {}):
                continue
            exp = (exp_app.get("exact_profile") or {}).get(key)
            if exp is None:
                continue
            got = prof["exact_profile"].get(key)
            checked += 1
            if got != exp:
                print("  [FAIL] %s · 精确档 · %s: 文档写 %r,产物实测 %r ⇒ **文档已过时**"
                      % (app, label, exp, got))
                bad += 1
        # 逐件 rel_err 的中位/最大(浮点 ⇒ 容差)
        # ★ **容差按「精确档 STEP 的实体编号顺序非确定」的实测漂移定,不是按 1e-6**:
        #   实测(2026-12-25):同一份空间与资产跑两次 `step_exact.py` ⇒ STEP **实体编号顺序不同**
        #   (OCCT XCAF 的形状迭代序 ⇒ 字节不同:417e58f4… vs c75af33…)⇒ ⇒ 逐件读回的配对序不同
        #   ⇒ ⇒ rel_err_median 实测在 **1.08456e-05 ↔ 1.09652e-05** 之间漂(相对 ~1.1%)
        #   ⇒ ⇒ 期望值门禁若用 1e-6 相对容差 ⇒ **每次重导出都随机红**(实测真红过)
        #   ⇒ ⇒ 这里用 **5% 相对容差**(覆盖实测漂移的 ~4 倍余量)⇒ 真正的几何漂移(≫5%)仍会红
        for key in ("rel_err_median", "rel_err_max"):
            exp = (exp_app.get("exact_profile") or {}).get(key)
            got = (prof.get("exact_profile") or {}).get(key)
            if exp is None or got is None:
                continue
            checked += 1
            if abs(exp - got) > max(1e-12, abs(exp) * 5e-2):
                print("  [FAIL] %s · 精确档 · %s: 文档写 %.6g,产物实测 %.6g ⇒ **文档已过时**"
                      % (app, key, exp, got))
                bad += 1

    print("  对账 %d 项 · %s" % (checked, "全绿(文档里的数 == 产物实测)" if bad == 0 else "%d 项红" % bad))
    if out:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-emission-profile-check/1.0",
                       "checked": checked, "errors": bad, "measured": measured},
                      fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("报告:%s" % out)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
