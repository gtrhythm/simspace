#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按目录**自带的 vendor_model 明示**校正自制件的材料 —— 修掉"关键词误推断"造成的错材料。

> **为什么**：目录里有些材料的 `material_basis` 写着"推断:由 id/类别词元…匹配规则…" ⇒
> **词元匹配会误伤**：coffee 的 `made-motor-plate`（电机安装板·铝 6061-T6 激光切割）与
> `made-motor-mount`（电机座·PA-CF 打印）都因为 id 里带 "motor" ⇒ 被判成电机 ⇒
> 材料写成"铁壳 + 铜绕组(复合)" ⇒ 工艺卡机检判「材料-工艺不匹配」。
>
> 本工具的修法**不用猜测**：目录条目自己的 `vendor_model` 就写着材料
> （`自制件:PA-CF FDM 打印` / `自制件:铝 6061-T6 3 mm 激光切割`）⇒
> 以它为准，并把 `material_basis` 改成「**目录 vendor_model 明示**」⇒ 可复核。

用法:
  python3 tools/package/fix_material_from_vendor_model.py [--app <dir>] [--check] [--apply]
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
# ★ "自制件:<材料> <工艺>" ⇒ 材料就是冒号后到工艺词之前的那一段
VM_RE = re.compile(r"^自制件[:：]\s*([^·]{1,40}?)\s*(FDM|激光切割|激光|车削|铣削|钣金|注塑|3D打印|打印)")

# ★ 只修**与工艺明显矛盾**的材料(不做"统一口径"式的大改)
METAL = ("铝", "钢", "铜", "黄铜", "6061", "304", "316", "钛")
POLY = ("PA-CF", "PA", "PETG", "PLA", "ABS", "尼龙", "聚", "TPU")
MOTORISH = ("铁壳 + 铜绕组", "绕组", "永磁", "电刷")


def mat_class(m):
    m = str(m or "")
    # ★ 电机类材料**先判**(它含"铜"等金属字样,否则会被当成金属 ⇒ 错判为"与工艺一致")
    if any(k in m for k in MOTORISH):
        return "motorish"
    if any(k in m for k in METAL):
        return "metal"
    if any(k in m for k in POLY):
        return "poly"
    return "other"


def proc_class(proc):
    p = str(proc or "").lower()
    if "laser" in p or "cut" in p or "钣金" in p or "车" in p or "铣" in p:
        return "metal"
    if "fdm" in p or "打印" in p:
        return "poly"
    return None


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 按 vendor_model 明示校正自制件材料 ==")
    n_fix = 0
    for app in apps:
        for cf in sorted(glob.glob(os.path.join(ROOT, "apps", app, "catalog", "parts*.json"))):
            doc = load(cf)
            if not doc:
                continue
            changed = False
            for key in ("parts", "items"):
                for it in (doc.get(key) or []):
                    if not isinstance(it, dict):
                        continue
                    vm = str(it.get("vendor_model") or "")
                    mat = str(it.get("material") or "")
                    basis = str(it.get("material_basis") or "")
                    if not vm.startswith("自制件"):
                        continue
                    if "推断" not in basis:
                        continue          # 只修"推断"来的(人工填的不动)
                    m = VM_RE.match(vm)
                    if not m:
                        continue
                    new_mat = m.group(1).strip()
                    pc = proc_class(it.get("process"))
                    if pc is None or mat_class(mat) == pc:
                        continue          # 不矛盾 ⇒ 不动(避免把对的改坏)
                    if mat_class(new_mat) != pc:
                        continue          # vendor_model 也对不上 ⇒ 留给人工
                    print("  [%s] %s:材料 %r → %r(工艺=%s 要求 %s;依据:目录 vendor_model 明示)"
                          % (app, it.get("id"), mat[:24], new_mat[:24], it.get("process"),
                             pc))
                    it["material"] = new_mat
                    it["material_basis"] = "目录 vendor_model 明示(%s)" % vm[:60]
                    changed = True
                    n_fix += 1
            for c in doc.get("categories") or []:
                if not isinstance(c, dict):
                    continue
                for it in (c.get("items") or []):
                    if not isinstance(it, dict):
                        continue
                    vm = str(it.get("vendor_model") or "")
                    mat = str(it.get("material") or "")
                    basis = str(it.get("material_basis") or "")
                    if not vm.startswith("自制件") or "推断" not in basis:
                        continue
                    m = VM_RE.match(vm)
                    if not m:
                        continue
                    new_mat = m.group(1).strip()
                    pc = proc_class(it.get("process"))
                    if pc is None or mat_class(mat) == pc:
                        continue
                    if mat_class(new_mat) != pc:
                        continue
                    print("  [%s] %s:材料 %r → %r(工艺=%s 要求 %s;依据:目录 vendor_model 明示)"
                          % (app, it.get("id"), mat[:24], new_mat[:24], it.get("process"),
                             pc))
                    it["material"] = new_mat
                    it["material_basis"] = "目录 vendor_model 明示(%s)" % vm[:60]
                    changed = True
                    n_fix += 1
            if changed and args.apply:
                dump(cf, doc)
                print("      已写入:%s" % os.path.relpath(cf, ROOT))
    print("   共 %d 处%s" % (n_fix, "已修正" if args.apply else "待修正(加 --apply)"))
    if not args.apply:
        print("   (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
