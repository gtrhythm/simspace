#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""紧固件**确认**工作流：提议（机器生成）· 真源（fasteners.json）· 确认（人填）**三者分离**。

> 为什么分离：提议是我们**推**出来的（工程默认档 + 目录里真实存在的候选）⇒ 不是真源；
>   真源是 fasteners.json（连接级声明）⇒ 不该被机器改写；
>   **确认**由人做 ⇒ 只需填一个小文件（可按类批量确认，不必逐条）。

流程:
  ① 提议: python3 tools/package/torque_plan.py --app <app>
       ⇒ manufacturing/assembly/torque_plan.json(每条连接:建议紧固件/扭矩/候选/依据)
  ② 确认: 人填 manufacturing/assembly/fastener_confirmations.json
       {"classes": {"<类>": {"fastener_id": "...", "torque_nm": 0.6, "note": "按厂商件"}},
        "edges":  {"父|子": {"fastener_id": "...", "torque_nm": 0.6}}}
       (类级确认覆盖该类所有连接;边级优先)
  ③ 生效: python3 tools/package/apply_fastener_confirmations.py --app <app>
       ⇒ manufacturing/assembly/fastener_bindings.json(有效绑定:已确认 + 待确认提议)

用法: python3 tools/package/apply_fastener_confirmations.py [--app <dir>] [--template]
"""
import argparse
import json
import os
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
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(o, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def edge_class(row):
    """连接归类:建议紧固件族 + 单一首选(同类共享同一答案 ⇒ 可按类批量确认)。"""
    fam = str(row.get("fastener_family") or "")
    prim = str(row.get("primary_candidate") or "")
    return fam + "|" + prim


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--template", action="store_true", help="生成确认文件模板(按类)")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 紧固件确认 ==")
    for app in apps:
        adir = os.path.join(ROOT, "apps", app, "manufacturing", "assembly")
        os.makedirs(adir, exist_ok=True)
        plan = load(os.path.join(adir, "torque_plan.json")) or {}
        rows = plan.get("rows") or []
        conf_path = os.path.join(adir, "fastener_confirmations.json")
        conf = load(conf_path) or {}
        if args.template:
            classes = {}
            for r in rows:
                cls = edge_class(r)
                classes.setdefault(cls, {
                    "connections": 0,
                    "confirmed": False,                      # ★ 人签字位:改成 true 才生效
                    "fastener_id": (r.get("primary_candidate")
                                    or (r.get("catalog_candidates") or [""])[0]),
                    "torque_nm": (r.get("torque_nm") or [None, None])[0],
                    "basis": r.get("basis"),
                    "procurement_spec": r.get("procurement_spec"),   # 无候选时的规格建议
                })
                classes[cls]["connections"] += 1
            doc = {"schema": "simspace-fastener-confirmations/1.0", "app": app,
                   "note": "★ 确认 = 人签字:fastener_id 取目录真实条目;torque_nm 取建议值或按厂商件改;"
                           "classes 按类批量确认;edges 逐条覆盖(键=父|子)",
                   "classes": classes, "edges": {}}
            dump(conf_path, doc)
            print("  [%s] 确认模板已生成(%d 类)⇒ %s" % (app, len(classes), os.path.relpath(conf_path, ROOT)))
            continue
        # 应用确认
        edge_conf = conf.get("edges") or {}
        class_conf = conf.get("classes") or {}
        out = []
        n_conf = 0
        n_signed_no_id = 0     # ★ 人签了字但没给 fastener_id ⇒ **不生效**(此前静默丢弃)
        for r in rows:
            key = "%s|%s" % (r.get("parent"), r.get("child"))
            c = edge_conf.get(key)
            src = "edge"
            if not c:
                c = class_conf.get(edge_class(r))
                src = "class"
            # ★ 只有**显式 confirmed=true** 才算确认(模板里预填的建议不算)
            if c and c.get("confirmed") is True and c.get("fastener_id"):
                out.append({"parent": r["parent"], "child": r["child"],
                            "fastener_id": c["fastener_id"],
                            "torque_nm": c.get("torque_nm"),
                            "status": "confirmed", "confirmed_by": src,
                            "note": c.get("note", "")})
                n_conf += 1
            else:
                if c and c.get("confirmed") is True:
                    n_signed_no_id += 1
                out.append({"parent": r["parent"], "child": r["child"],
                            "fastener_family": r.get("fastener_family"),
                            "suggested_spec": r.get("suggested_spec"),
                            "catalog_candidates": r.get("catalog_candidates") or [],
                            "procurement_spec": r.get("procurement_spec"),
                            "torque_nm": r.get("torque_nm"),
                            "status": "proposed-pending-confirmation",
                            "basis": r.get("basis"),
                            "signed_without_id": bool(c and c.get("confirmed") is True)})
        doc = {"schema": "simspace-fastener-bindings/1.0", "app": app,
               "note": "★ confirmed = 人已确认(可据此标注装配图);proposed = 机器建议(待确认)",
               "counts": {"total": len(rows), "confirmed": n_conf,
                          "proposed": len(rows) - n_conf,
                          "signed_without_fastener_id": n_signed_no_id},
               "rows": out}
        dump(os.path.join(adir, "fastener_bindings.json"), doc)
        print("  [%s] 连接 %d · 已确认 %d · 待确认 %d"
              % (app, len(rows), n_conf, len(rows) - n_conf))
        if n_signed_no_id:
            # ★ 不静默:签了字却因为没有 fastener_id 而没生效 ⇒ 明说
            print("      ⚠ %d 条已签字但**无 fastener_id** ⇒ 未生效(需先选定目录里真实存在的紧固件)"
                  % n_signed_no_id)
    return 0


if __name__ == "__main__":
    sys.exit(main())
