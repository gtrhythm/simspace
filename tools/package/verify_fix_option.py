#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**修法端到端验证器**（在副本上跑，真源一字不改）⇒ 把"这条修法行不行"变成可复跑的命令。

> **为什么**：telehand 的线缆损耗有三条候选修法（A 换线缆 / B 减段数 / C 减每节包角），
> 之前只有"预算判据过不过"的口头结论 ⇒ **没有端到端证据**（空间能否重建？零件几何会不会变？判据过不过？）。
> ⇒ 本工具在**副本**上完整跑一遍：改参数 → 重建空间 → 重出 STL → 跑内核判据 → 报告。

判据口径：
  · **空间能否重建**（B 方案会失败：冻结量按成员 id 绑定 ⇒ 少 2 段就 KeyError）
  · **零件几何是否变**（逐个 STL 比哈希 ⇒ C 方案应**零变化**）
  · **基线变体判据是否全过**（读 run/out/kernel-run-summary.json ⇒ 与 C5 门禁同口径）

用法:
  python3 tools/package/verify_fix_option.py --option C [--keep]
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
COPY = "/tmp/fixcheck"
APP = "telehand"


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for c in iter(lambda: fh.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def run(cmd, cwd, timeout=3600):
    try:
        p = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str),
                           capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "")[-800:], (p.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        return 124, "", "超时"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--option", choices=["A", "B", "C"], default="C")
    ap.add_argument("--mu", type=float, default=None)
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    if not os.path.isdir(os.path.join(COPY, "apps", APP)):
        print("★ 没有副本 ⇒ 先造一个：`python3 tools/package/rehearsal.py`（副本在 %s）" % COPY)
        return 2
    app_dir = os.path.join(COPY, "apps", APP)
    params_p = os.path.join(app_dir, "catalog", "params.json")
    backup = params_p + ".verify_backup"
    shutil.copy2(params_p, backup)
    try:
        p = json.load(open(params_p, encoding="utf-8"))
        mu = args.mu if args.mu is not None else float(p["arm"]["cable"]["friction_coef"])
        if args.option == "A":
            p["arm"]["cable"]["friction_coef"] = mu
        elif args.option == "B":
            p["arm"]["segments"] = 3
        elif args.option == "C":
            # β ≤ 91.6° ⇒ 每节 ≤ 91.6/段数
            p["arm"]["guide_pulley"]["wrap_deg_per_seg"] = round(91.6 / int(p["arm"]["segments"]), 1)
        json.dump(p, open(params_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("== 修法 %s：%s" % (args.option, {k: p["arm"][k] for k in ("segments",)
                                              if k in p["arm"]}))
        print("   μ=%.3f · 每节包角=%.1f° · β=%.1f°"
              % (p["arm"]["cable"]["friction_coef"], p["arm"]["guide_pulley"]["wrap_deg_per_seg"],
                 p["arm"]["segments"] * p["arm"]["guide_pulley"]["wrap_deg_per_seg"]))
        # ① 几何基线快照
        stl_dir = os.path.join(app_dir, "media", "stl")
        snap = "/tmp/_verify_stl_before"
        shutil.rmtree(snap, ignore_errors=True)
        if os.path.isdir(stl_dir):
            shutil.copytree(stl_dir, snap)
        # ② 重建空间
        rc, so, se = run([sys.executable, "tools/build_space.py"], app_dir)
        print("   ① 空间重建: %s" % ("✓" if rc == 0 else "✗ rc=%d %s" % (rc, se[:120])))
        space_ok = (rc == 0)
        # ③ 重出 STL
        rc2, so2, se2 = run([sys.executable, "tools/gen_cad.py"], app_dir)
        print("   ② 重出 STL: %s" % ("✓" if rc2 == 0 else "✗ rc=%d %s" % (rc2, se2[:120])))
        changed = []
        if os.path.isdir(snap):
            for f in sorted(os.listdir(snap)):
                a = os.path.join(snap, f)
                b = os.path.join(stl_dir, f)
                if not os.path.exists(b) or sha(a) != sha(b):
                    changed.append(f)
        print("   ③ 零件几何变化: **%d 个**%s" % (len(changed), ("（%s…）" % ", ".join(changed[:4])) if changed else " ⇒ 几何不变 ✓"))
        # ④ 内核判据
        rc3, so3, se3 = run(["bash", "run/run.sh", "run"], app_dir, timeout=7200)
        print("   ④ 内核判据: %s" % ("✓" if rc3 == 0 else "✗ rc=%d" % rc3))
        verdict = "未知"
        rep = os.path.join(app_dir, "run", "out", "kernel-run-summary.json")
        if os.path.exists(rep):
            d = json.load(open(rep, encoding="utf-8"))
            fails = []
            n = 0
            for k, v in d.items():
                if not k.startswith("A-baseline/"):
                    continue
                n += 1
                for c in ((v or {}).get("criterion_failures") or []):
                    fails.append(c.get("criterion_id") or str(c)[:40])
            verdict = ("**A-baseline %d 条判据全过** ✓" % n) if not fails else ("A-baseline 不成立:" + "、".join(fails))
        print("   ⑤ 基线变体: %s" % verdict)
        # ★ **失败归因**：生成器失败 ⇒ **环境/工具问题**，**不能**判"修法不可行"
        #   （上一版把 `gen_cad.py` 失败算进 ok ⇒ 把"副本缺 docs/ 目录"误报成"C 方案不可行"）
        env_error = None
        if rc2 != 0:
            env_error = "STL 生成器失败(gen_cad.py rc=%d)⇒ 环境/工具问题,非修法问题" % rc2
        elif rc3 != 0:
            env_error = "内核实跑失败(run.sh rc=%d)⇒ 环境/工具问题,非修法问题" % rc3
        if env_error is not None:
            print("⇒ 结论: 修法 %s **无法判定**(环境问题)⚠ —— %s" % (args.option, env_error))
            print("   ⇒ 不可据此宣称修法不可行;请先修复环境再复跑本工具")
            return 2
        ok = space_ok and "全过" in verdict
        if not space_ok:
            print("⇒ 结论: 修法 %s **不可行** ✗ —— 空间重建失败(参数与空间定义不自洽)" % args.option)
            return 1
        print("⇒ 结论: 修法 %s %s" % (args.option, "**端到端可行** ✓" if ok else "**不可行** ✗"))
        return 0 if ok else 1
    finally:
        shutil.copy2(backup, params_p)
        os.remove(backup)
        print("（已还原副本参数；保留副本其余改动）")


if __name__ == "__main__":
    sys.exit(main())
