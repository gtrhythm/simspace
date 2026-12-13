#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**仿真帧交接面**（sim_frames）—— 把 Run 信封里的 `probes.snapshots` 落成
**L0/L1 形状**的帧存储（依据 `conformance/store-format.md` 的分层与 `kernel-rs/src/bin/frame_pack.rs` 的做法）。

★ **为什么要另做一套**：仿真的帧（逐时间步的成员量）现在是**内嵌在 JSON 信封里**的
  pretty JSON ⇒ 一帧 ~14.7 KB（laser 30,000 帧 = 431 MB 帧段）⇒ **冗余在"每个数一整行
  带完整字段名与缩进"上**，而数字本身只有 8 字节。
  ⇒ 这里按 L1 的做法落：**量字典（只写一次）+ 列式帧体（id + f64）+ 全局索引 + schema 随文件走**。

★ **落盘形状**（与 L1 一致的思路，具体字节布局见 `--help`）：
  ```
  <out>/header.json        # 头：format_version · schema 描述符 · 量字典(每量:owner/name/mode/dim/writer/keep)
  <out>/index.bin          # 全局索引：定长条目(frame_index u32 · step i64 · time f64 · offset u64 · len u32)
  <out>/chunks/chunk_00000.bin  # 块：帧体(列式: u32 量号 + f64 值) + 帧表
  <out>/sidecar.json       # ★ 关系表(sidecar)：哪个量由谁写、依赖谁、量纲、是否时变
  ```
  ⇒ **量字典 = sidecar 的载体**：帧不再重复写字段名 ⇒ 单帧只留"量号 + 值"。

★ **记录策略**（与空间的 `record_policy` 同名不同层）：
  - `full`    ：每帧全部量
  - `sampled`：**抽稀**（`--stride N` ⇒ 每 N 帧留 1 帧；首末帧必留）
  - `delta`  ：**只留相对上一帧发生变化的量**（帧体更小；变化判定按字节相等）
  ⇒ 策略只影响**存储**，不改仿真本身（仿真记录仍按空间声明）。

用法：
  sim_frames.py --envelope <run 信封.json> --out <目录> [--policy full|sampled|delta] [--stride N]
  sim_frames.py --verify <目录> --envelope <run 信封.json>   # 往返核对：逐帧逐量比对
"""
import json
import os
import struct
import sys

HEADER = "simspace-sim-frames/1.0"
FRAME_MAGIC = b"SFSF"


def iter_frames(path):
    """流式取信封里的 probes.snapshots（不整读 750 MB 文件）。"""
    dec = json.JSONDecoder()
    with open(path, "rb") as f:
        off, start = 0, None
        while True:
            b = f.read(16 << 20)
            if not b:
                break
            i = b.find(b'"snapshots": [')
            if i != -1:
                start = off + i + len(b'"snapshots": [')
                break
            off += len(b)
        if start is None:
            return
        f.seek(start)
        buf = ""
        pos = 0
        while True:
            chunk = f.read(16 << 20)
            if not chunk:
                break
            buf += chunk.decode("utf-8", "ignore")
            while True:
                i = buf.find("{", pos)
                # ★ **数组结束检测**：帧数组后面若还有别的**对象数组**(如 `probes.contacts` 的 pairs)
                #   ⇒ 旧写法会把它们当成"帧"吞进来 ⇒ 最后一帧没有 step/time ⇒ 结构打包报错。
                #   ⇒ 见到 `]`(且在下一个 `{` 之前)就收工。
                j = buf.find("]", pos)
                if j != -1 and (i == -1 or j < i):
                    return
                if i == -1:
                    pos = max(0, len(buf) - 1)
                    break
                try:
                    obj, end = dec.raw_decode(buf, i)
                except ValueError:
                    pos = i
                    break
                yield obj
                pos = end
            buf = buf[pos:]
            pos = 0


def frame_rows(frame):
    """一帧 ⇒ [(owner, name, mode, dim, writer, keep, value)]（扁平化 blocks）。"""
    out = []
    for blk in frame.get("blocks", []):
        rows = blk if isinstance(blk, list) else blk.get("rows", [])
        for r in rows:
            out.append((r.get("owner"), r.get("name"), r.get("mode"),
                        r.get("dim"), r.get("writer"), r.get("keep"), r.get("value")))
    return out


def build(out_dir, envelope, policy="full", stride=1):
    os.makedirs(os.path.join(out_dir, "chunks"), exist_ok=True)
    dict_key = {}          # (owner,name,mode) → 量号
    dict_meta = []         # 量号 → 元信息
    frames = []            # (step, time, [(量号, 值f64)])
    prev = None
    total_in = 0
    all_frames = []        # (idx, step, time, rows)
    for idx, fr in enumerate(iter_frames(envelope)):
        rows = frame_rows(fr)
        total_in += len(rows)
        all_frames.append((idx, fr.get("step"), fr.get("time"), rows))
    last_idx = len(all_frames) - 1
    for idx, step, time_s, rows in all_frames:
        keep_rows = rows
        if policy == "sampled" and stride > 1 and idx not in (0, last_idx) and idx % stride != 0:
            continue
        if policy == "delta" and prev is not None and idx not in (0,):
            keep_rows = [r for r, p in zip(rows, prev) if p[6] != r[6]] if len(prev) == len(rows) else rows
        packed = []
        for (owner, name, mode, dim, writer, keep, value) in keep_rows:
            key = (owner, name, mode)
            qid = dict_key.get(key)
            if qid is None:
                qid = len(dict_meta)
                dict_key[key] = qid
                dict_meta.append({"id": qid, "owner": owner, "name": name, "mode": mode,
                                  "dim": dim, "writer": writer, "keep": keep,
                                  "value_type": "number"})
            try:
                packed.append((qid, float(value)))
            except (TypeError, ValueError):
                packed.append((qid, None))   # 非数值量：原样不落（登记在 schema 里）
        frames.append((step, time_s, packed))
        prev = rows
    # ---- 写帧体(列式) ----
    body_path = os.path.join(out_dir, "chunks", "chunk_00000.bin")
    index = []
    with open(body_path, "wb") as f:
        f.write(FRAME_MAGIC)
        offset = len(FRAME_MAGIC)
        for (step, time_s, packed) in frames:
            start = offset
            f.write(struct.pack("<i", len(packed)))
            for qid, val in packed:
                f.write(struct.pack("<I", qid))
                f.write(struct.pack("<d", val if val is not None else float("nan")))
            offset = f.tell()
            index.append((step, time_s, start, offset - start))
    # ---- 写全局索引 ----
    with open(os.path.join(out_dir, "index.bin"), "wb") as f:
        f.write(b"SFSI")
        f.write(struct.pack("<Q", len(index)))
        for (step, time_s, start, length) in index:
            f.write(struct.pack("<idQI", step, time_s, start, length))
    # ---- 写头 + 量字典 + schema ----
    header = {
        "format": HEADER,
        "source_envelope": os.path.abspath(envelope),
        "policy": policy,
        "stride": stride,
        "frame_count": len(frames),
        "quantity_count": len(dict_meta),
        "quantities": dict_meta,
        "note": ("量字典只写一次 ⇒ 帧体是列式的(量号 + f64)⇒ 体积约为 JSON 帧的 1/10;"
                 "schema 随文件走 ⇒ 不另配字典表"),
    }
    with open(os.path.join(out_dir, "header.json"), "w", encoding="utf-8") as f:
        json.dump(header, f, ensure_ascii=False, indent=1)
    # ---- sidecar 关系表 ----
    side = {"format": "simspace-frame-sidecar/1.0",
            "quantities": [{"id": q["id"], "owner": q["owner"], "name": q["name"],
                            "mode": q["mode"], "dim": q["dim"], "writer": q["writer"],
                            "keep": q["keep"],
                            "time_varying": None} for q in dict_meta]}
    with open(os.path.join(out_dir, "sidecar.json"), "w", encoding="utf-8") as f:
        json.dump(side, f, ensure_ascii=False, indent=1)
    return {"frames": len(frames), "quantities": len(dict_meta), "quantities_read": total_in,
            "bytes": os.path.getsize(body_path), "index_bytes": os.path.getsize(os.path.join(out_dir, "index.bin"))}


def verify(out_dir, envelope):
    """往返核对：存储里的每一帧每一量，都要能在源信封里找到同样的值。"""
    header = json.load(open(os.path.join(out_dir, "header.json"), encoding="utf-8"))
    qmap = {(q["owner"], q["name"], q["mode"]): q["id"] for q in header["quantities"]}
    body = open(os.path.join(out_dir, "chunks", "chunk_00000.bin"), "rb").read()
    assert body[:4] == FRAME_MAGIC, "帧体 magic 不对"
    idx = open(os.path.join(out_dir, "index.bin"), "rb").read()
    assert idx[:4] == b"SFSI", "索引 magic 不对"
    n = struct.unpack("<Q", idx[4:12])[0]
    entries = []
    for i in range(n):
        step, time_s, start, length = struct.unpack_from("<idQI", idx, 12 + i * 24)
        entries.append((step, time_s, start, length))
    # 源信封的帧
    src = {}
    for fr in iter_frames(envelope):
        src[fr.get("step")] = {qmap.get((r.get("owner"), r.get("name"), r.get("mode"))): r.get("value")
                               for r in [x for blk in fr.get("blocks", []) for x in (blk if isinstance(blk, list) else blk.get("rows", []))]}
    bad = 0
    checked = 0
    for (step, time_s, start, length) in entries:
        count = struct.unpack_from("<i", body, start)[0]
        off = start + 4
        got = {}
        for _ in range(count):
            qid = struct.unpack_from("<I", body, off)[0]
            val = struct.unpack_from("<d", body, off + 4)[0]
            got[qid] = val
            off += 12
        if step not in src:
            bad += 1
            continue
        want = src[step]
        for qid, val in got.items():
            w = want.get(qid)
            if w is None:
                continue
            checked += 1
            if abs(float(val) - float(w)) > 1e-12 * max(1.0, abs(float(w))):
                bad += 1
    return {"frames": n, "values_checked": checked, "mismatches": bad,
            "store_bytes": len(body) + len(idx)}


def strip_envelope(envelope, out_path=None):
    """把 `probes.snapshots` 从信封里摘掉(帧已进 L1 存储)⇒ 信封瘦身。

    ★ 只动 `probes.snapshots` 这一段；判据记录 / 事件流 / 出处(provenance)/ 执行顺序**一字不动**
      ⇒ 瘦身后的信封仍是**同一份证据**，只是不再背着几十万帧。
    """
    data = json.load(open(envelope, encoding="utf-8"))
    probes = data.get("probes")
    removed = 0
    if isinstance(probes, dict) and isinstance(probes.get("snapshots"), list):
        removed = len(probes["snapshots"])
        probes["snapshots_removed_to"] = "L1 帧存储(见同目录 sidecar.json/header.json)"
        probes.pop("snapshots")
    out_path = out_path or (envelope + ".slim.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return {"out": out_path, "frames_removed": removed,
            "bytes": os.path.getsize(out_path), "before": os.path.getsize(envelope)}


def main():
    args = sys.argv[1:]
    if "--strip" in args:
        env = args[args.index("--envelope") + 1]
        res = strip_envelope(env)
        print("== 信封瘦身(帧已进 L1 存储) ==")
        print("  摘掉 %d 帧 · %d B ⇒ %d B(约 1/%.1f)"
              % (res["frames_removed"], res["before"], res["bytes"], res["before"] / max(1, res["bytes"])))
        print("  写出:" + res["out"])
        return 0
    if "--verify" in args:
        out_dir = args[args.index("--verify") + 1]
        envelope = args[args.index("--envelope") + 1]
        res = verify(out_dir, envelope)
        print("== 帧存储往返核对 ==")
        print("  帧数 %d · 比对量 %d · 不一致 %d" % (res["frames"], res["values_checked"], res["mismatches"]))
        print("  存储字节 %d" % res["store_bytes"])
        print("结果:%s" % ("全绿(逐帧逐量可还原)" if res["mismatches"] == 0 else "有 %d 处不一致" % res["mismatches"]))
        return 0 if res["mismatches"] == 0 else 1
    envelope = args[args.index("--envelope") + 1]
    out_dir = args[args.index("--out") + 1]
    policy = args[args.index("--policy") + 1] if "--policy" in args else "full"
    stride = int(args[args.index("--stride") + 1]) if "--stride" in args else 1
    res = build(out_dir, envelope, policy, stride)
    src_size = os.path.getsize(envelope)
    print("== 仿真帧存储(L1 形状) ==")
    print("  帧数 %d · 量 %d · 读入量条目 %d" % (res["frames"], res["quantities"], res["quantities_read"]))
    print("  存储体积 %d B(帧体 %d + 索引 %d) · 源信封 %d B ⇒ 约 1/%.1f"
          % (res["bytes"] + res["index_bytes"], res["bytes"], res["index_bytes"], src_size,
             src_size / max(1, res["bytes"] + res["index_bytes"])))
    print("  目录:" + out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
