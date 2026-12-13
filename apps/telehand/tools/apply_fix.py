#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 telehand 线缆损耗缺口的**选定修法真的应用下去**并验证 —— 决策由人给，工具只负责改+验。

> **背景**：`cable_loss_ok`（沿程损耗 ≤25%）在基线上是 37.6% ⇒ 造出来过不了自己的判据。
> `tools/fix_options.py` 已经把两条修法各跑过一遍完整判据（都 9/9 全过、无回退）：
>   **A 换线缆**：`arm.cable.friction_coef` 取设计值（0.10，PTFE 内衬线缆的量级）⇒ 损耗 23.0%，**几何不变**
>   **B 改臂**：`arm.segments` 5→3（每节包角不变）⇒ 损耗 24.6%，**臂的构型变了**
> ⇒ 本工具把选中的那一条**落到真源**并跑完整验证链：
>   ① 改 `catalog/params.json`（唯一数值真源）② 重跑空间生成器（`tools/build_space.py`）
>   ⇒ **变体覆盖项跟着重算**（装载期参数覆盖里也有损耗值）③ 重跑预算（app 自己的算式）
>   ④ 重跑内核实跑（判据记录）⑤ 打印结论
> ⇒ **不许"看起来对"**：若改完预算判据仍不成立，工具如实报错并指出该选另一条。

用法:
  python3 apps/telehand/tools/apply_fix.py --option A --dry-run   # 只看会改什么
  python3 apps/telehand/tools/apply_fix.py --option A             # 真改 + 验证
  python3 apps/telehand/tools/apply_fix.py --option B
  python3 apps/telehand/tools/apply_fix.py --revert              # 回到基线(备份还原)
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import budget as B      # ★ app 自己的预算实现

PARAMS = os.path.join(APP, "catalog", "params.json")
BACKUP = os.path.join(APP, "catalog", "params.json.bak_fix")
BACKUP_DIR = os.path.join(APP, "catalog", ".fix_backup")


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def dump(p, o):
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def patch_params(opt, mu=None):
    """⇒ (改完的 params, 说明文字)"""
    p = load(PARAMS)
    if opt == "A":
        old = p["arm"]["cable"]["friction_coef"]
        if mu is None:
            new = p["arm"]["cable"].get("friction_coef_design") or 0.10
            basis = "设计值(目录无出处⇒ 仅作演示;真实值请 --mu)"
        else:
            new = float(mu)
            basis = "厂商/实测值"
        p["arm"]["cable"]["friction_coef"] = new
        return p, "arm.cable.friction_coef: %s → %s(%s;几何不变)" % (old, new, basis)
    if opt == "B":
        old = p["arm"]["segments"]
        p["arm"]["segments"] = 3
        return p, "arm.segments: %s → 3(臂的构型变了:总包角 150°→90°)" % old
    if opt == "C":
        old = p["arm"]["guide_pulley"]["wrap_deg_per_seg"]
        # ★ 目标值由**本 app 的模型**反解(β ≤ 91.6° ⇒ 每节 ≤ 91.6/段数)
        beta_need = 91.6
        n_seg = int(p["arm"]["segments"])
        new = round(beta_need / max(n_seg, 1), 1)
        p["arm"]["guide_pulley"]["wrap_deg_per_seg"] = new
        return p, ("arm.guide_pulley.wrap_deg_per_seg: %s → %s(臂长不变,仍是 %d 段;但**导轮与索路是几何变更**)"
                   % (old, new, n_seg))
    raise SystemExit("未知选项 %r(只支持 A/B/C)" % opt)


def budget_verdict(p):
    """app 自己的预算判据 ⇒ (不成立的判据列表, 线缆损耗值)"""
    res = B.evaluate(p, "A-baseline", B.load_variant("A-baseline"))
    bad = []
    loss = None
    for c in res.get("criteria") or []:
        cid = c.get("criterion_id") or "?"
        if not str(c.get("conclusion") or "").startswith("成立"):
            bad.append("%s(%s)" % (cid, c.get("value")))
        if cid == "cable_loss_ok":
            loss = c.get("value")
    return bad, loss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--option", choices=["A", "B", "C"])
    ap.add_argument("--mu", type=float, default=None,
                    help="★ A 方案用**真实**的摩擦系数(厂商数据表/实测值)⇒ 写进 "
                         "catalog/params.json(arm.cable.friction_coef) 与目录条目 "
                         "wire-rope-1p5-7x7 的 key_specs.friction_coef_mu")
    ap.add_argument("--mu-source", default="",
                    help="μ 的出处(厂商数据表页/实测记录)⇒ 写进目录条目的 friction_source")
    ap.add_argument("--i-accept-rebuild", action="store_true",
                    help="★ B 方案(段数 5→3)不是改参数:臂从 1.0 m 缩到 0.6 m(短 0.4 m),且**空间生成会失败**"
                         "(冻结量按成员 id 绑定)⇒ 需要**重新建模 + 重投影几何/装配/BOM** ⇒ 认这个代价才允许执行")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--revert", action="store_true")
    ap.add_argument("--skip-kernel", action="store_true",
                    help="只跑预算,不跑内核实跑(快,但只算模型侧结论)")
    args = ap.parse_args()

    if args.revert:
        src = os.path.join(BACKUP_DIR, "params.json")
        if not os.path.exists(src):
            print("✗ 没有备份可还原:%s" % src)
            return 1
        shutil.copy2(src, PARAMS)
        print("已还原 params.json(备份 %s)" % os.path.relpath(src, APP))
        print("⇒ 还需重跑:python3 tools/build_space.py && bash run/run.sh run")
        return 0

    if not args.option:
        print("用法: --option A|B [--dry-run] [--skip-kernel] | --revert")
        return 2
    if args.option == "C" and not (args.i_accept_rebuild or args.dry_run):
        print("★ C 方案(每节包角 30°→18.3°)= **几何变更**:导轮与索路要重做(臂长不变,仍是 5 段 1.0 m)")
        print("  ⇒ 认这个代价请加 --i-accept-rebuild")
        return 2
    if args.option == "B" and not (args.i_accept_rebuild or args.dry_run):
        print("★ B 方案(段数 5→3)**不是改参数**:")
        print("  · 臂从 1.0 m 缩到 0.6 m(短 0.4 m,行程缩水 40%)")
        print("  · 空间生成**会失败**(冻结量按成员 id 绑定:KeyError arm_guide_4)⇒ 需重新建模 + 重投影几何/装配/BOM")
        print("  · 预算模型不建模臂的行程/刚度 ⇒ 产品级后果未验证")
        print("  ⇒ 认这个代价请加 --i-accept-rebuild(否则只看 --dry-run)")
        return 2

    p_new, desc = patch_params(args.option, args.mu)
    print("== 应用修法 %s:%s ==" % (args.option, desc))
    bad, loss = budget_verdict(p_new)
    print("   预算判据:线缆损耗 %s · 不成立 %s"
          % ("%.1f%%" % (loss * 100) if isinstance(loss, (int, float)) else "?",
             ("、".join(bad) or "无")))
    if bad:
        print("   ✗ 改完预算判据仍不成立 ⇒ **不应用**(换另一条路或改设计)")
        # ★ 直接告诉用户**需要多少**才够(反解,别让人自己试)
        try:
            import math as _m
            _p = load(PARAMS)
            _arm = _p["arm"]
            _beta = _arm["segments"] * _arm["guide_pulley"]["wrap_deg_per_seg"] * _m.pi / 180.0
            _tg = float(_p["targets"]["cable_loss_max_frac"])
            _need = -_m.log(1.0 - _tg) / _beta if _beta > 0 and _tg < 1 else None
            if _need is not None:
                print("      ⇒ 需要 μ ≤ %.3f(当前设定 %s;β=%.0f° ⇒ 损耗上限 %.0f%%)"
                      % (_need, args.mu if args.mu is not None else "未指定", _beta / _m.pi * 180, _tg * 100))
                print("      ⇒ 请向厂家要**绳-导向轮对**的摩擦系数数据表(或实测),再跑一次 --mu <值> --mu-source <出处>")
        except Exception as _ex:
            print("      (反解失败:%s)" % _ex)
        return 1
    if args.dry_run:
        print("   (dry-run:未写盘)")
        return 0

    # 备份
    os.makedirs(BACKUP_DIR, exist_ok=True)
    shutil.copy2(PARAMS, os.path.join(BACKUP_DIR, "params.json"))
    dump(PARAMS, p_new)
    print("   ① 已改 catalog/params.json(备份: catalog/.fix_backup/params.json)")
    # ★ μ 的**出处**也写进目录条目(纪律:数字要有出处)
    if args.mu is not None or args.mu_source:
        _mp = os.path.join(APP, "catalog", "parts-mechanics.json")
        _md = load(_mp)
        if _md:
            _hit = 0
            for _it in (_md.get("items") or _md.get("parts") or []):
                if str(_it.get("id")) == "wire-rope-1p5-7x7":
                    _it.setdefault("key_specs", {})["friction_coef_mu"] = (
                        float(args.mu) if args.mu is not None else _it.get("key_specs", {}).get("friction_coef_mu"))
                    if args.mu_source:
                        _it["key_specs"]["friction_source"] = args.mu_source
                    _hit += 1
            if _hit:
                dump(_mp, _md)
                print("      · 目录条目 wire-rope-1p5-7x7 已登记 μ=%s · 出处=%s"
                      % (args.mu if args.mu is not None else "(沿用)",
                         args.mu_source or "(未填⇒ 待补)"))

    # ② 重跑空间生成器(变体覆盖项跟着重算)
    r = subprocess.run([sys.executable, os.path.join(HERE, "build_space.py")],
                       cwd=APP, capture_output=True, text=True, timeout=1800)
    print("   ② 空间/变体重生成:退出码 %d %s" % (r.returncode, r.stdout.strip()[-60:]))
    if r.returncode != 0:
        print("      ✗ 生成失败:%s" % r.stderr[-200:])
        return 1

    # ③ 预算(重算后的空间)
    p2 = load(PARAMS)
    bad2, loss2 = budget_verdict(p2)
    print("   ③ 预算判据(重算后):线缆损耗 %s · 不成立 %s"
          % ("%.1f%%" % (loss2 * 100) if isinstance(loss2, (int, float)) else "?",
             ("、".join(bad2) or "无")))

    # ④ 内核实跑(判据记录)
    if args.skip_kernel:
        print("   ④ 跳过内核实跑(--skip-kernel)⇒ 判据记录未复核")
    else:
        print("   ④ 内核实跑中(几分钟)…" , flush=True)
        r = subprocess.run(["bash", "run/run.sh", "run"], cwd=APP,
                           capture_output=True, text=True, timeout=7200)
        tail = (r.stdout or "")[-400:]
        print("      退出码 %d" % r.returncode)
        if r.returncode != 0:
            print("      ⚠ 内核实跑退出码非 0(判据不成立时内核会返回 1)⇒ 详见 run/out/kernel-run-summary.json")
        # 汇总 cable_loss_ok
        summ = load(os.path.join(APP, "run", "out", "kernel-run-summary.json")) or {}
        n_bad = 0
        for k, v in summ.items():
            if isinstance(v, dict) and v.get("criterion_failures"):
                n_bad += 1
        print("      判据汇总:有'不成立'记录的项目 %d 个 ⇒ %s"
              % (n_bad, "仍有缺口" if n_bad else "全过"))
    print("   ⇒ 完成。机检复核:python3 tools/validate/check_selected_variant.py")
    print("      (备份在 catalog/.fix_backup/params.json;还原:--revert)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
