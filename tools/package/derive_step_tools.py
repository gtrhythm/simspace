#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""装配步骤的**工具与扭矩** —— 从**已确认的紧固件**推出来(并留出人的确认位)。

> **为什么**：下单前审计第 ② 项「装配步骤工具/扭矩已确认」长期 0/N。
> 查下来它**不是独立工作** ⇒ 步骤的工具跟着**该连接的紧固件**走
> ⇒ 而紧固件本身还没签字 ⇒ 所以顺序是：**先签紧固件 → 工具/扭矩自动推出来 → 再一次性确认**。
> 本工具把中间那步自动化,并把"建议"与"确认"**分开**:
>   · 建议写在 `order.json` 的步骤里(`tool` + `torque_nm` + `tool_basis`)
>   · **确认**写在 `assembly/step_tool_confirmations.json`(人填 `confirmed: true`)
> ⇒ 没确认 ⇒ 审计项仍是红(机器建议不算人确认)。

工具名口径(按紧固件规格 ⇒ 通用工程写法):
  M2/M2.5 → "内六角扳手 2 mm + 扭力扳手(小量程)"
  M3      → "内六角扳手 3 mm(长柄)+ 扭力扳手(小量程)"
  M4      → "内六角扳手 4 mm + 扭力扳手(中量程)"
  M6/M8   → "内六角扳手 6/8 mm + 扭力扳手(大量程)"
  螺母/垫圈类 → "套筒扳手 + 扭力扳手"
  其它     → "通用工具(待人工指定)"

用法:
  python3 tools/package/derive_step_tools.py [--app <dir>] [--apply] [--check]
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def dump(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def tool_for(fastener_id, spec):
    """紧固件 id/规格 ⇒ 工具写法(通用工程默认档)。"""
    s = ("%s %s" % (fastener_id or "", spec or "")).lower()
    m = re.search(r"\bm(\d+(?:\.\d+)?)\b", s)
    size = m.group(1) if m else None
    if "nut" in s or "螺母" in s or "washer" in s or "垫圈" in s:
        return "套筒扳手 + 扭力扳手", size
    if size:
        mm = float(size)
        if mm <= 2.5:
            return "内六角扳手 %d mm(短柄)+ 扭力扳手(小量程)" % round(mm), size
        if mm <= 3.5:
            return "内六角扳手 %d mm(长柄)+ 扭力扳手(小量程)" % round(mm), size
        if mm <= 4.5:
            return "内六角扳手 %d mm + 扭力扳手(中量程)" % round(mm), size
        return "内六角扳手 %d mm + 扭力扳手(大量程)" % round(mm), size
    return "通用工具(待人工指定)", size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 装配步骤工具/扭矩(从已确认紧固件推导)==")
    for app in apps:
        adir = os.path.join(ROOT, "apps", app, "manufacturing", "assembly")
        order = load(os.path.join(adir, "order.json")) or {}
        fb = load(os.path.join(adir, "fastener_bindings.json")) or {}
        conf_path = os.path.join(adir, "step_tool_confirmations.json")
        conf = load(conf_path) or {}
        confirmed = {str(k): v for k, v in (conf.get("steps") or {}).items()
                     if isinstance(v, dict) and v.get("confirmed") is True}
        # 步骤 ↔ 连接:用 parent|child 作键
        by_key = {}
        for r in (fb.get("rows") or []):
            if r.get("status") == "confirmed" and r.get("fastener_id"):
                by_key["%s|%s" % (r.get("parent"), r.get("child"))] = r
        steps = order.get("steps") or []
        n_prop = n_conf = 0
        changed = False
        for st in steps:
            key = "%s|%s" % (st.get("parent"), st.get("member"))
            if st.get("child"):
                key = "%s|%s" % (st.get("parent"), st.get("child"))
            r = by_key.get(key)
            if not r:
                continue
            tool, size = tool_for(r.get("fastener_id"), r.get("suggested_spec"))
            basis = ("由已确认紧固件 %s%s 推导(通用工程默认档)"
                     % (r.get("fastener_id"),
                        (" · 规格 %s" % r.get("suggested_spec")) if r.get("suggested_spec") else ""))
            if st.get("tool") != tool or st.get("torque_nm") != r.get("torque_nm"):
                st["tool"] = tool
                st["torque_nm"] = r.get("torque_nm")
                st["tool_basis"] = basis
                changed = True
            n_prop += 1
            c = confirmed.get(str(st.get("step")))
            if c or conf.get("confirm_all") is True:
                st["tool_confirmed"] = True
                st["tool_confirmed_by"] = (c.get("by") if c else "confirm_all")
                n_conf += 1
            else:
                st["tool_confirmed"] = False
        # 确认文件模板(★ **整批确认**:工具/扭矩是**由紧固件推导**出来的,不是逐步判断
        #   ⇒ 人只需**一个开关**;真要逐步改,才在 steps 里单独确认)
        if not conf and steps:
            conf = {"schema": "simspace-step-tool-confirmations/1.0", "app": app,
                    "note": "★ 确认 = 人签字:`confirm_all: true` ⇒ 整批工具/扭矩按已确认紧固件的推导生效;"
                            "个别步骤要改 ⇒ 在 `steps` 里单独写 {step, confirmed:true, tool, torque_nm}",
                    "confirm_all": False,
                    "steps": {}}
        print("  [%s] 步骤 %d · 可由已确认紧固件推导 **%d** 步 · 已人工确认 **%d** 步"
              % (app, len(steps), n_prop, n_conf))
        if n_prop and not n_conf:
            print("      ⇒ 需要人签字(改 assembly/step_tool_confirmations.json 的 confirmed:true)")
        if args.apply and changed:
            dump(os.path.join(adir, "order.json"), order)
            print("      已写入 order.json")
        if args.apply:
            conf.setdefault("confirm_all", False)
            conf.setdefault("steps", {})
            conf["derived_steps"] = n_prop
            dump(conf_path, conf)
            print("      已写入 step_tool_confirmations.json(★ 一个 confirm_all 开关 ⇒ 整批 %d 步生效)" % n_prop)
    if not args.apply:
        print("  (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
