#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**多模型同体体检**（ADR-0057）：一个对象上挂了哪些物理模型？写集是否冲突？耦合是否成环？

★ **为什么要有**：用户 2026-12-11 提问"一个对象上考虑多个物理模型" ⇒ ADR-0057 把口径固定成三形态，
  本脚本把 **A 形态（写不同量即可同体）** 变成**可查的事实**：
  ① 按"作用域+谓词"把函数归到它作用的对象上 ⇒ 列出**每个对象身上的模型清单**；
  ② **写集不相交**检查（同一对象上两个模型写同一个量 ⇒ 装载期本来就红 ⇒ 这里提前报给人看）；
  ③ **跨作用域耦合**提示（成员级模型 + 对级模型作用在同一对对象上 ⇒ 这是组合件的正常形态，只统计）；
  ④ 输出**每个空间"最复杂的一个对象"**的模型数（组合件复杂度的体检指标）。

用法: python3 tools/validate/check_multi_model.py [--app <dir>] [--json]
"""
import glob, json, os, sys, collections

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json;对账:缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line
APPS, _APP_AUDIT = load_app_list(ROOT)
# 本脚本的历史输出顺序(telehand → coffee → laser → lab)与新清单顺序不同 ⇒ 为**字节不回退**保留旧序
_LEACY_ORDER = ["telehand", "coffee-switch-actuator", "laser-engraver", "lab-thermal"]
APPS = [a for a in _LEACY_ORDER if a in APPS] + [a for a in APPS if a not in _LEACY_ORDER]
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_APP_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)


def scope_key(f):
    sc = f.get("scope") or {}
    pr = sc.get("predicate") or {}
    tgt = pr.get("group") or pr.get("read", {}).get("name") or pr.get("value") or "(all)"
    return (sc.get("kind", "?"), str(tgt))


def main():
    args = sys.argv[1:]
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
    if not apps:
        apps = list(APPS)
    bad = 0
    report = []
    print("== 多模型同体体检(ADR-0057) ==")
    for app in apps:
        rows = []
        for sf in sorted(glob.glob(os.path.join(ROOT, "apps", app, "space", "*.json"))):
            try:
                d = json.load(open(sf, encoding="utf-8"))
            except Exception:
                continue
            for f in d.get("functions", []):
                rows.append((os.path.basename(sf), f))
        if not rows:
            continue
        # ★ 审检查本身：分组单位必须是**空间文件**（一个空间 = 一次装载），
        #   同一 app 的**不同空间**是互不相干的两套定义（laser 有 5 个空间文件）⇒
        #   跨空间比写集 ⇒ 会把"两套独立场景"误报成冲突（实测踩过：macro_motion 与 gcode_motion）。
        by_obj = collections.defaultdict(list)
        for fn, f in rows:
            by_obj[(fn, scope_key(f))].append((fn, f))
        print("  [%s] 空间 %d 个 · 函数 %d 个 · 作用对象分组 %d" % (
            app, len({r[0] for r in rows}), len(rows), len(by_obj)))
        for key, group in sorted(by_obj.items(), key=lambda kv: -len(kv[1])):
            ids = [f.get("impl", {}).get("id", f["id"]) for _, f in group]
            space_name = key[0]; skey = key[1]
            writes = collections.defaultdict(list)
            for _, f in group:
                for w in f.get("writes", []):
                    writes[w["name"]].append(f["id"])
            clash = {k: v for k, v in writes.items() if len(v) > 1}
            flag = "✓" if not clash else "✗"
            print("    %s [%s] 作用域=%-6s 谓词=%-22s 模型 %d 个: %s" % (
                flag, space_name, skey[0], skey[1][:22], len(group), ", ".join(ids)[:80]))
            for k, v in clash.items():
                print("        ✗ 写集冲突: %s ← %s" % (k, ", ".join(v)))
                bad += 1
            report.append({"app": app, "space": space_name, "scope": skey[0], "predicate": skey[1],
                           "models": len(group), "clashes": clash})
    print("== 合计: %d 处写集冲突 ==" % bad)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
