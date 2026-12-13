#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**交付形态构建器**（P-D）—— 把一次运行的**真源信封**变成"只留判据与出处"的交付信封。

★ **为什么要做**：信封里同时装着 **1.29M 条事件 + 39 万条执行顺序 + 3 万帧** ⇒ 一次运行 ~787 MB；
  而**判定证据**（四槽 + 出处 + 签名）只有几十 KB。
  ⇒ 交付形态：**判据与出处留在信封里**，**事件/执行顺序/帧外置成列式存储**，信封里只留**指针**
  （通道名 + 条数 + 文件 + 哈希）⇒ **证据一条不少，信封小两个量级**。
  ⇒ 通道契约见 `conformance/envelope-channels.json`；机检见 `tools/validate/check_delivery_envelope.py`。

★ **口径**：**真源信封一字未改**（这是交换形态，不是把证据删掉）；指针可解析、条数可核 ⇒ 交付形态**可复核**。

用法:
  python3 tools/package/build_delivery.py --envelope <run 信封.json> --out <交付目录>
"""
import hashlib
import json
import os
import shutil
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
import sim_events  # noqa: E402
import sim_frames  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    args = sys.argv[1:]
    envelope = args[args.index("--envelope") + 1]
    out_dir = args[args.index("--out") + 1]
    os.makedirs(out_dir, exist_ok=True)

    doc = json.load(open(envelope, encoding="utf-8"))
    manifest = {
        "format": "simspace-delivery-manifest/1.0",
        "source_envelope": os.path.abspath(envelope),
        "source_sha256": sha256(envelope),
        "channels": {},
    }

    # ---- ① 事件流 + 执行顺序 ⇒ 列式存储 ----
    events = doc.get("events")
    order = doc.get("execution_order")
    if isinstance(events, list):
        res = sim_events.build(os.path.join(out_dir, "events"), envelope, strip=False)
        ev_header = json.load(open(os.path.join(out_dir, "events", "header.json"), encoding="utf-8"))
        doc["events"] = {
            "format": sim_events.HEADER,
            "count": res["events"],
            "store": "events/events.bin",
            "manifest": "events/header.json",
            "sha256": ev_header["files"]["events.bin"]["sha256"],
            "note": "事件流已落成列式存储(字典只写一次 + 定长行)⇒ 真源信封一字未改",
        }
        manifest["channels"]["events"] = {"where": "events/events.bin", "count": res["events"],
                                          "sha256": ev_header["files"]["events.bin"]["sha256"]}
    if isinstance(order, list):
        order_header = json.load(open(os.path.join(out_dir, "events", "header.json"), encoding="utf-8"))
        doc["execution_order"] = {
            "format": sim_events.HEADER,
            "count": len(order),
            "store": "events/order.bin",
            "manifest": "events/header.json",
            "sha256": order_header["files"]["order.bin"]["sha256"],
            "note": "执行顺序与事件同一批列式存储",
        }
        manifest["channels"]["execution_order"] = {"where": "events/order.bin", "count": len(order),
                                                   "sha256": order_header["files"]["order.bin"]["sha256"]}

    # ---- ② 帧 ⇒ L1 帧存储 ----
    probes = doc.get("probes")
    snapshots = probes.get("snapshots") if isinstance(probes, dict) else None
    if isinstance(snapshots, list):
        res = sim_frames.build(os.path.join(out_dir, "frames"), envelope, policy="full", stride=1)
        frame_header = json.load(open(os.path.join(out_dir, "frames", "header.json"), encoding="utf-8"))
        probes.pop("snapshots", None)
        probes["snapshots"] = {
            "format": "simspace-frame-store/1.0",
            "count": res["frames"],
            "store": "frames/chunks/chunk_00000.bin",
            "index": "frames/index.bin",
            "manifest": "frames/header.json",
            "note": "帧已落成 L1 形状的帧存储(量字典 + 列式帧体 + 全局索引)",
        }
        manifest["channels"]["probes.snapshots"] = {"where": "frames/chunks/chunk_00000.bin",
                                                    "count": res["frames"],
                                                    "manifest": "frames/header.json"}

    # ---- ③ 写交付信封(只留判据与出处 + 指针) ----
    out_env = os.path.join(out_dir, "envelope.json")
    with open(out_env, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    manifest["delivery_envelope"] = {"where": "envelope.json", "sha256": sha256(out_env)}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    print("== 交付形态构建 ==")
    print("  源信封 %d B ⇒ 交付信封 %d B"
          % (os.path.getsize(envelope), os.path.getsize(out_env)))
    for name, info in manifest["channels"].items():
        print("  · %s ⇒ %s (%s 条)" % (name, info["where"], info.get("count", "?")))
    print("  目录:" + out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
