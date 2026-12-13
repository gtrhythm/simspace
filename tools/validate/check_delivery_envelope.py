#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**交付形态机检 R4–R6** —— 信封"只留判据与出处"这件事，要能被核。

★ **为什么要有（P-D）**：信封曾经同时装着 **1.29M 条事件 + 39 万条执行顺序 + 3 万帧**
  ⇒ 一次运行 ~787 MB，而**判定证据**（四槽 + 出处 + 签名）只有几十 KB。
  ⇒ 交付形态：事件/执行顺序/帧**外置成列式存储**，信封里只留**指针**。
  ⇒ 本机检按 `conformance/envelope-channels.json`（**通道契约**）逐条核：

| 编号 | 断言 |
|---|---|
| **R4** | **必留通道**都在（records / provenance / summary / 状态 / 签名），且类型对 |
| **R5** | **可剥通道**：数组已剥 ⇒ 必须有**指针**；指针的文件**存在**、**条数**与存储一致、**sha256** 相符 |
| **R6** | 剥掉的通道**没有凭空消失**（manifest 里在、条数 > 0 ⇒ 指针存在）⇒ 不静默丢证据 |

★ **口径**：本机检只判**形态与可复核性**；证据的**内容正确性**由判据链与 conformance 负责。

用法: python3 tools/validate/check_delivery_envelope.py --delivery <交付目录>
退出码: 0 形态合规 · 1 有问题
"""
import hashlib
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
CONTRACT = os.path.join(ROOT, "conformance", "envelope-channels.json")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    args = sys.argv[1:]
    delivery = args[args.index("--delivery") + 1]
    contract = json.load(open(CONTRACT, encoding="utf-8"))
    keep = (contract.get("channels") or {}).get("keep") or {}
    strippable = (contract.get("channels") or {}).get("strippable") or {}

    print("== 交付形态机检 R4–R6(合同=%s)==" % os.path.relpath(CONTRACT, ROOT))
    bad = 0
    env_path = os.path.join(delivery, "envelope.json")
    if not os.path.exists(env_path):
        print("      ✗ 交付信封不存在:%s" % env_path)
        return 1
    doc = json.load(open(env_path, encoding="utf-8"))

    # ---- R4 必留通道 ----
    for name, spec in sorted(keep.items()):
        if name not in doc:
            print("      ✗ R4 必留通道缺 %r" % name)
            bad += 1
            continue
        value = doc[name]
        want = spec.get("kind")
        ok = True
        if want == "array":
            ok = isinstance(value, list)
        elif want == "object":
            ok = isinstance(value, dict)
        elif want == "object|null":
            ok = value is None or isinstance(value, dict)
        elif want == "scalar":
            ok = isinstance(value, (str, int, float)) and not isinstance(value, bool)
        if not ok:
            print("      ✗ R4 通道 %r 类型不对(要 %s,实得 %s)" % (name, want, type(value).__name__))
            bad += 1
    if bad == 0:
        print("      ✓ R4 必留通道 %d 条都在(判据/出处/状态/签名)" % len(keep))

    # ---- R5 可剥通道：剥了就要有能解析的指针 ----
    manifest_path = os.path.join(delivery, "manifest.json")
    manifest = {}
    if os.path.exists(manifest_path):
        manifest = json.load(open(manifest_path, encoding="utf-8"))
    channels = manifest.get("channels") or {}
    for name, spec in sorted(strippable.items()):
        value = doc
        for part in name.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        externalized = (channels.get(name) or {}).get("count") not in (None, 0)
        if not externalized:
            # ★ **没被外置** ⇒ 留在信封里是合法的(小体量通道:接触证据/台账)
            if value is not None:
                size = len(value) if isinstance(value, (list, dict)) else 1
                print("      · %s 留在信封里(%s)⇒ 未外置" % (name, size))
            continue
        if value is None:
            print("      ✗ R5 %s 已在 manifest 里外置,但信封里没指针 ⇒ 证据丢了" % name)
            bad += 1
            continue
        if not isinstance(value, dict):
            print("      ✗ R5 %s 已是外置形态,信封里却还是%s ⇒ 形态不自洽"
                  % (name, "数组" if isinstance(value, list) else type(value).__name__))
            bad += 1
            continue
        store = value.get("store")
        if not store:
            print("      ✗ R5 %s 已剥但**没有指针**(store 缺)⇒ 证据丢了" % name)
            bad += 1
            continue
        path = os.path.join(delivery, store)
        if not os.path.exists(path):
            print("      ✗ R5 %s 的指针解析不到文件:%s" % (name, store))
            bad += 1
            continue
        # 条数与哈希
        count = value.get("count")
        entry = channels.get(name) or {}
        if entry.get("count") is not None and count is not None and entry["count"] != count:
            print("      ✗ R5 %s 的条数不一致(指针 %s vs manifest %s)" % (name, count, entry["count"]))
            bad += 1
        digest = value.get("sha256")
        if digest and digest != sha256(path):
            print("      ✗ R5 %s 的存储 sha256 与指针不符 ⇒ 存储被动过" % name)
            bad += 1
        # 存储自身声明的条数也要对
        man = value.get("manifest")
        if man:
            man_path = os.path.join(delivery, man)
            if os.path.exists(man_path):
                head = json.load(open(man_path, encoding="utf-8"))
                key = spec.get("count_key") or "event_count"
                declared = head.get(key)
                if declared is not None and count is not None and declared != count:
                    print("      ✗ R5 %s 的条数与存储清单不符(指针 %s vs 存储 %s)" % (name, count, declared))
                    bad += 1
        print("      ✓ R5 %s ⇒ 指针可解析:%s(%s 条)" % (name, store, count))

    # ---- R6 不静默丢 ----
    for name, entry in sorted(channels.items()):
        if entry.get("count") in (None, 0):
            continue
        value = doc
        for part in name.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if value is None or isinstance(value, list):
            print("      ✗ R6 %s 在 manifest 里已外置(%s 条)但信封里%s ⇒ 形态不自洽"
                  % (name, entry.get("count"),
                     "没指针" if value is None else "还是数组(该换指针)"))
            bad += 1
    print("\n结果:%s" % ("全绿(交付形态合规)" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
