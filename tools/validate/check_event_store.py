#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**事件存储机检 E1–E5** —— 列式事件流**真的省空间、真的可逆、真的能随机访问**。

★ **为什么要有**：信封瘦身（`sim_frames.py --strip`）之后，**剩下的大头就是事件流**
  （laser `small`：1,110,004 条事件 + 390,000 条执行顺序 ≈ **292 MB**）。
  ⇒ 本机检把「列式化」这件事**变成可核的断言**，不许"看起来小"：
  **E1 形状** · **E2 体积** · **E3 可逆** · **E4 随机访问** · **E5 sidecar/清单一致**。

★ **口径**：本机检只判**存储形态与自洽**；**事件的语义正确性**由内核的判据链负责（这里不越权）。

用法: python3 tools/validate/check_event_store.py --store <目录> --envelope <run 信封.json> [--min-ratio 2]
退出码: 0 全绿 · 1 有红项
"""
import json
import os
import sys

sys.path.insert(0, os.environ.get("SIMSPACE_ROOT", "/opt/simspace") + "/tools/package")
import sim_events  # noqa: E402

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")


def main():
    args = sys.argv[1:]
    store = args[args.index("--store") + 1]
    envelope = args[args.index("--envelope") + 1]
    min_ratio = float(args[args.index("--min-ratio") + 1]) if "--min-ratio" in args else 2.0

    print("== 事件存储 · 列式机检(E1–E5)==")
    bad = 0
    header = json.load(open(os.path.join(store, "header.json"), encoding="utf-8"))

    # ---- E1 形状：列定义 + 定长行 + 字典随文件走 ----
    if header.get("format") != sim_events.HEADER:
        print("      ✗ E1 format 不对:%r" % header.get("format"))
        bad += 1
    else:
        row_bytes = header.get("row_bytes")
        if row_bytes != sim_events.ROW.size:
            print("      ✗ E1 行宽与实现不符:头 %s vs 实现 %s" % (row_bytes, sim_events.ROW.size))
            bad += 1
        else:
            print("      ✓ E1 形状:format=%s · 定长 %d B/条 · 列=%s"
                  % (header["format"], row_bytes, header.get("row_layout")))
    dicts = header.get("dictionaries") or {}
    if not dicts or not all(dicts.get(k) is not None for k in ("kind", "function", "target", "reason")):
        print("      ✗ E1 字典没随文件走(缺 kind/function/target/reason)")
        bad += 1
    else:
        print("      ✓ E1 字典随文件走:kind %d · function %d · target %d · reason %d"
              % (len(dicts["kind"]), len(dicts["function"]), len(dicts["target"]), len(dicts["reason"])))

    # ---- E2 体积：比源信封小多少 ----
    store_bytes = sum(os.path.getsize(os.path.join(store, n))
                      for n in ("events.bin", "macro.bin", "targets.bin", "order.bin", "extra.json"))
    src_bytes = os.path.getsize(envelope)
    ratio = src_bytes / max(1, store_bytes)
    if ratio < min_ratio:
        print("      ✗ E2 体积比 %0.2f× < 要求的 %0.2f× ⇒ 没省下来" % (ratio, min_ratio))
        bad += 1
    else:
        print("      ✓ E2 体积:存储 %d B vs 源信封 %d B ⇒ %0.2f×" % (store_bytes, src_bytes, ratio))

    # ---- E3 可逆：逐条还原 ----
    res = sim_events.verify(store, envelope)
    if res["mismatches"] != 0:
        print("      ✗ E3 可逆:%d/%d 条还原不一致" % (res["mismatches"], res["checked"]))
        bad += 1
    else:
        print("      ✓ E3 可逆:%d 条(事件 %d + 执行顺序 %d)逐条一致" % (res["checked"], res["events"], res["order"]))

    # ---- E4 随机访问：取中间/末尾两条，与源信封同序号一致 ----
    n = header.get("event_count") or 0
    if n < 2:
        print("      ✗ E4 事件数太少(%d)⇒ 随机访问无从验" % n)
        bad += 1
    else:
        idxs = [0, n // 2, n - 1]
        src = sim_events.iter_json_array(envelope, "events")
        want = {}
        for i, e in enumerate(src):
            if i in idxs:
                want[i] = e
                if len(want) == len(idxs):
                    break
        ok = True
        for i in idxs:
            got = sim_events.at(store, i)
            if json.dumps(got, ensure_ascii=False, sort_keys=True) != \
               json.dumps(want.get(i), ensure_ascii=False, sort_keys=True):
                ok = False
                print("      ✗ E4 第 %d 条随机访问不一致" % i)
        if not ok:
            bad += 1
        else:
            print("      ✓ E4 随机访问:第 %s 条与源信封一致(不必整读文件)" % idxs)

    # ---- E5 sidecar/清单一致：哈希 + 字典条数 ----
    ok = True
    for name, meta in (header.get("files") or {}).items():
        p = os.path.join(store, name)
        if not os.path.exists(p):
            print("      ✗ E5 清单里的文件不存在:%s" % name)
            ok = False
            continue
        import hashlib
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest() != meta.get("sha256"):
            print("      ✗ E5 %s 的 sha256 与清单不符" % name)
            ok = False
    side = os.path.join(store, "sidecar.json")
    if not os.path.exists(side):
        print("      ✗ E5 sidecar.json 不存在")
        ok = False
    else:
        rel = (json.load(open(side, encoding="utf-8")) or {}).get("relations") or []
        total = sum(len(dicts.get(k) or []) for k in ("kind", "function", "target", "reason"))
        if len(rel) != total:
            print("      ✗ E5 sidecar 条目 %d ≠ 字典总条数 %d" % (len(rel), total))
            ok = False
    if ok:
        print("      ✓ E5 清单/sidecar 一致:各文件 sha256 相符 · 关系表 %d 条" % len(rel))
    else:
        bad += 1

    print("\n结果:%s" % ("全绿" if bad == 0 else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
