#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""门禁 D6–D9：**四台设备**都必须有**可打开的动态 CAD 交付包**。

★ 为什么要这道门禁：
  之前的 D1–D5 只验"某个 app 能产出在动的 CAD" ⇒ **只覆盖 laser**。
  ⇒ ⇒ 交付口径是"四台设备各一套可下单制造包" ⇒ ⇒ **每台都得有包**。

★ 口径按 **app 自己的声明**判，不硬套：
  - expected=geometry ⇒ 几何（位姿/旋转）真的在动
  - expected=state   ⇒ 状态（温度/流量/力…）真的在变
  - expected=none    ⇒ 两者都不动 ⇒ **必须给出理由**，且该理由要**逐字出现在
                       该 app 的 catalog/fidelity.json 里** ⇒ 不许临时编一个理由过门禁。

用法： python3 tools/validate/check_dynamic_cad_delivery.py
退出码：0=全过；1=有红项。
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json;对账:缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_APP_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)
REQUIRED_FILES = [
    "manifest.json",
    "animation.glb",
    os.path.join("motion", "pose_00000.step"),
    os.path.join("preview", "frame_00000.png"),
]


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def exemption(app, code):
    """★ **显式豁免**(ADR-0076):该 app 是否在**自己的** `fidelity.json` 里登记了
    「这件交付物还没交 + 为什么」。

    ★ 口径(见 docs/adr/0076-gate-explicit-exemption.md):
      ① 登记写在 `apps/<app>/catalog/fidelity.json` 的 `known_boundaries` 里,
         条目 `{"code": "<交付物>", "level": "缺口"|"未交付", "detail": "<原因>"}`;
      ② **原因不许为空**(空的等于没登记);
      ③ 有登记 ⇒ 打印「未交付」(**不判红**)⇒ ⚠ **豁免 ≠ 通过**:输出行不许显示 ✓;
      ④ 没有登记 ⇒ **判红**(本 ADR 之前的行为一字不变);
      ⑤ 豁免只对「**交付物是否存在**」这一层有效 ⇒ 判据/哈希/几何 一律照旧判红。
    """
    p = os.path.join(ROOT, "apps", app, "catalog", "fidelity.json")
    if not os.path.exists(p):
        return None
    try:
        doc = json.loads(_read(p))
    except Exception:
        return None
    for b in (doc.get("known_boundaries") or []):
        if not isinstance(b, dict):
            continue
        if str(b.get("code") or "").strip() != code:
            continue
        detail = str(b.get("detail") or "").strip()
        if not detail:
            continue
        return "%s(%s)" % (detail, b.get("level") or "缺口")
    return None


def check_app(app):
    """返回 (problems, info_lines)"""
    problems = []
    info = []
    pkg = os.path.join(ROOT, "apps", app, "run", "out", "dynamic-cad")
    mp = os.path.join(ROOT, "apps", app, "catalog", "visual-map.json")
    fid = os.path.join(ROOT, "apps", app, "catalog", "fidelity.json")

    if not os.path.isdir(pkg):
        exc = exemption(app, "DYNAMIC-CAD")
        if exc:
            # ★ 显式豁免 ⇒ 报「未交付」,**不判红**;但也不许显示成「齐备」
            info.append("未交付动态 CAD 交付包(ADR-0076 显式豁免 · 已在该 app 的 fidelity.json 登记:%s)" % exc)
            return problems, info
        problems.append("%s: 没有动态 CAD 交付包(%s)" % (app, os.path.relpath(pkg, ROOT)))
        return problems, info

    for rel in REQUIRED_FILES:
        p = os.path.join(pkg, rel)
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            problems.append("%s: 交付包缺文件或为空 · %s" % (app, rel))

    man_path = os.path.join(pkg, "manifest.json")
    motion = {}
    if os.path.exists(man_path):
        try:
            man = json.loads(_read(man_path))
        except Exception as exc:
            problems.append("%s: manifest.json 读不了(%s)" % (app, exc))
            man = {}
        motion = man.get("motion") or {}
        exp = motion.get("expected")
        if exp not in ("geometry", "state", "none"):
            problems.append("%s: manifest.motion.expected 缺或取值非法(%r)⇒ 须为 geometry/state/none" % (app, exp))
        why = motion.get("why") or ""
        if exp == "none":
            if not why.strip():
                problems.append("%s: 声明『无时间演化』⇒ 必须给 --motion-why 理由" % app)
            elif os.path.exists(fid) and why not in _read(fid):
                problems.append("%s: 理由**不在该 app 的 fidelity.json 里逐字出现**⇒ 不许编理由过门禁" % app)
        state = man.get("state") or {}
        glb = man.get("glb") or {}
        info.append("动在:%s · 状态变更量:%d · 成员:%d · 材质:%d · 细节:%d · 位姿:%d" % (
            exp or "?", state.get("changed_count") or 0,
            glb.get("members", 0), glb.get("materials", 0), glb.get("detail_nodes", 0),
            (man.get("contents") or {}).get("poses", 0)))
        if why.strip():
            info.append("  理由:" + why[:90])

    # ★ 复用**同一道**材质/色彩/细节检查 ⇒ 交付包本身必须过(不另写一套口径)
    if os.path.exists(mp) and os.path.exists(man_path):
        cmd = [sys.executable, os.path.join(ROOT, "tools", "validate", "check_cad_material.py"),
               "--glb", os.path.join(pkg, "animation.glb"),
               "--step", os.path.join(pkg, "motion", "pose_00000.step"),
               "--map", mp, "--manifest", man_path]
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        if proc.returncode != 0:
            tail = (proc.stdout + proc.stderr).strip().splitlines()
            bad = [ln for ln in tail if ln.strip().startswith("✗")]
            problems.append("%s: 交付包没过 check_cad_material ⇒ %s" % (
                app, ("；".join(bad)[:160] if bad else "退出码 %d" % proc.returncode)))
    return problems, info


def main():
    problems = []
    lines = []
    for app in APPS:
        probs, info = check_app(app)
        problems.extend(probs)
        lines.append("  · %-24s %s" % (app, "；".join(info) if info else "—"))
    print("== 动态 CAD 交付包(app 清单 %d 台)==" % len(APPS))
    for ln in lines:
        print(ln)
    if problems:
        print("结果:有 %d 项不通过" % len(problems))
        for p in problems:
            print("  ✗ " + p)
        return 1
    print("结果:清单内各 app 的动态 CAD 交付包齐备且口径自洽(「未交付」项已在各 app 的 fidelity.json 登记)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
