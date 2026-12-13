#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**仿真事件存储**（sim_events）—— 把 Run 信封里的 `events` / `execution_order` 落成
**列式**的二进制存储（与 `sim_frames.py` 同思路：字典只写一次 + 列式体 + 定长行 + schema 随文件走）。

★ **为什么要做**：信封瘦身（`sim_frames.py --strip`）之后，**剩下的大头就是事件流**：
  实测 laser `small` 场景 = **1,110,004 条事件 + 390,000 条执行顺序 ≈ 292 MB**
  （每个事件 JSON 都重复写 `kind`/`time`/`step`/`payload` 这些字段名，
    而 `scope_skip` 的 `reason` 文本、函数名、目标名**高度重复** ⇒ 列式 + 字典能压一个量级）。

★ **形状**（与帧存储一致）：
  ```
  <out>/header.json    # 头：format · 列定义 · 字典(kind/function/target/reason) · 计数 · 各文件 sha256
  <out>/events.bin     # 列式事件体：**定长 40 B/条**（kind/函数码/目标码/原因码/时间/步号/…）
  <out>/macro.bin      # 变长旁表：step_begin/step_end 的 macro_step（f64）
  <out>/targets.bin    # 变长旁表：scope_enter 的 targets 列表（目标码 u16）
  <out>/order.bin      # 执行顺序的列式表（函数码 + 目标码，定长 4 B/条）
  <out>/sidecar.json   # 关系表：码 ↔ 字面量（谁写/什么含义）· 随文件走
  <out>/envelope.stripped.json  # 瘦身信封：events/execution_order 换成**指向本存储的引用**
  ```
  ⇒ 信封里不再背着几十万条重复字段名 ⇒ **体积降到 1/8 量级**，而**信息一字不少**（可逆核对）。

★ **口径**：`events` 的**语义一字未改**（同一批事件、同一顺序、同一字段）；只是**存法**变了。
  ⇒ 真源信封**不动**；本工具产出的是**交换形态**（与帧存储同理）。

用法：
  sim_events.py --envelope <run 信封.json> --out <目录> [--strip]   # 建存储（+ 瘦身信封）
  sim_events.py --verify <目录> --envelope <run 信封.json>          # 往返核对：逐条一致
  sim_events.py --at <目录> <序号>                                  # 随机访问：取第 N 条
"""
import hashlib
import json
import os
import struct
import sys

HEADER = "simspace-sim-events/1.0"
EVENT_MAGIC = b"SFSE"
ORDER_MAGIC = b"SFSO"
# 定长行：kind,substeps,tgt_len,pad | fn,tgt,reason,pad | count | tgt_off,macro_idx,step,extra_idx | time
ROW = struct.Struct("<4B3HHi4Id")
ORDER_ROW = struct.Struct("<2H")
NONE = 0xFFFF


def iter_json_array(path, key):
    """流式取信封里某个数组的每个元素（不整读几百 MB 文件）。

    ★ **索引式扫描**（不是反复切片）：每个 16 MB 块只做一次 `buf = buf[pos:]` ⇒ O(文件大小)，
      不会退化成 O(n²)（早期版本按元素切片 ⇒ 1.1M 条事件要拷几百 GB ⇒ 卡死）。
    """
    dec = json.JSONDecoder()
    key_mark = ('"%s"' % key).encode("utf-8")
    with open(path, "rb") as f:
        off = 0
        start = None
        while True:
            b = f.read(16 << 20)
            if not b:
                break
            i = b.find(key_mark)
            if i != -1:
                j = b.find(b"[", i)
                if j != -1:
                    start = off + j + 1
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
                j = buf.find("]", pos)
                if j != -1 and (i == -1 or j < i):
                    return          # ★ 数组结束(否则会把**下一个数组**的对象也吃进来)
                if i == -1:
                    pos = max(0, len(buf) - 1)
                    break
                try:
                    obj, end = dec.raw_decode(buf, i)
                except ValueError:
                    pos = i          # 不完整 ⇒ 等下一块
                    break
                yield obj
                pos = end
            buf = buf[pos:]
            pos = 0


class Dict(object):
    """字符串字典：字面量只写一次，事件体里只留 2 B 的码（0xFFFF = 无）。"""

    def __init__(self, limit=0xFFFF):
        self.limit = limit
        self.items = []
        self.index = {}

    def code(self, s):
        if s is None:
            return NONE
        c = self.index.get(s)
        if c is None:
            if len(self.items) >= self.limit:
                raise ValueError("字典超过 %d 项(需换更宽的码)" % self.limit)
            c = len(self.items)
            self.items.append(s)
            self.index[s] = c
        return c

    def get(self, c):
        return None if c >= self.limit else self.items[c]


def build(out_dir, envelope, strip=True):
    os.makedirs(out_dir, exist_ok=True)
    kinds, funcs, tgts, reasons = Dict(), Dict(), Dict(), Dict()
    macro = []          # step_begin/step_end 的 macro_step
    targets = []        # scope_enter 的 targets 码
    extra = []          # ★ 已知列之外的 payload 形态(如 judgement 的 criterion/conclusion)⇒ 原样存 JSON
    order = []          # (fn 码, tgt 码)
    KNOWN = {"function", "target", "reason", "targets", "count", "substeps", "macro_step"}
    body_path = os.path.join(out_dir, "events.bin")
    n_rows = 0
    # ★ 边扫边写(不把 1.1M 行攒在内存里)⇒ 峰值内存只有字典 + 旁表
    with open(body_path, "wb") as fb:
        fb.write(EVENT_MAGIC)
        fb.write(struct.pack("<Q", 0))          # 占位：行数最后回填
        for e in iter_json_array(envelope, "events"):
            p = e.get("payload") or {}
            # ★ 已知形态走列；**未知形态**(payload 里有列没覆盖的键)⇒ 原样存 extra 表
            if any(k not in KNOWN for k in p.keys()):
                extra.append(p)
                eidx = len(extra) - 1
            else:
                eidx = 0xFFFFFFFF
            kc = kinds.code(e.get("kind"))
            fc = funcs.code(p.get("function"))
            tc = tgts.code(p.get("target"))
            rc = reasons.code(p.get("reason"))
            tg = p.get("targets")
            if isinstance(tg, list):
                off = len(targets)
                for t in tg:
                    targets.append(tgts.code(t))
                tlen, toff = len(tg), off
            else:
                tlen, toff = 0, 0
            m = p.get("macro_step")
            if m is not None:
                midx = len(macro)
                macro.append(float(m))
            else:
                midx = 0xFFFFFFFF
            sub = p.get("substeps")
            cnt = p.get("count")
            fb.write(ROW.pack(kc, int(sub or 0), tlen, 0, fc, tc, rc, 0,
                              int(cnt) if cnt is not None else 0, toff, midx,
                              int(e.get("step") or 0), eidx, float(e.get("time") or 0.0)))
            n_rows += 1
        fb.seek(4)
        fb.write(struct.pack("<Q", n_rows))
    for o in iter_json_array(envelope, "execution_order"):
        order.append((funcs.code(o.get("function")), tgts.code(o.get("target"))))
    with open(os.path.join(out_dir, "macro.bin"), "wb") as f:
        f.write(struct.pack("<Q", len(macro)))
        for m in macro:
            f.write(struct.pack("<d", m))
    with open(os.path.join(out_dir, "targets.bin"), "wb") as f:
        f.write(struct.pack("<Q", len(targets)))
        for t in targets:
            f.write(struct.pack("<H", t))
    with open(os.path.join(out_dir, "extra.json"), "w", encoding="utf-8") as f:
        json.dump(extra, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "order.bin"), "wb") as f:
        f.write(ORDER_MAGIC)
        f.write(struct.pack("<Q", len(order)))
        for fn, tg in order:
            f.write(ORDER_ROW.pack(fn, tg))

    def sha(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    header = {
        "format": HEADER,
        "source_envelope": os.path.abspath(envelope),
        "event_count": n_rows,
        "order_count": len(order),
        "row_bytes": ROW.size,
        "row_layout": "kind,substeps,tgt_len,pad,fn,tgt,reason,pad,count,tgt_off,macro_idx,step,pad,time",
        "dictionaries": {
            "kind": kinds.items, "function": funcs.items,
            "target": tgts.items, "reason": reasons.items,
        },
        "files": {},
        "note": ("字典只写一次 ⇒ 事件体是列式的(码 + f64)⇒ 体积约为 JSON 事件的 1/8;"
                 "schema/字典随文件走 ⇒ 不另配字典表;真源信封一字未改"),
    }
    for name in ("events.bin", "macro.bin", "targets.bin", "order.bin", "extra.json"):
        header["files"][name] = {"sha256": sha(os.path.join(out_dir, name)),
                                 "bytes": os.path.getsize(os.path.join(out_dir, name))}
    with open(os.path.join(out_dir, "header.json"), "w", encoding="utf-8") as f:
        json.dump(header, f, ensure_ascii=False, indent=1)
    side = {"format": "simspace-event-sidecar/1.0",
            "relations": [{"dict": "kind", "code": i, "value": v} for i, v in enumerate(kinds.items)] +
                         [{"dict": "function", "code": i, "value": v} for i, v in enumerate(funcs.items)] +
                         [{"dict": "target", "code": i, "value": v} for i, v in enumerate(tgts.items)] +
                         [{"dict": "reason", "code": i, "value": v} for i, v in enumerate(reasons.items)],
            "note": "码 ↔ 字面量；事件体里只有码 ⇒ 关系表随文件走"}
    with open(os.path.join(out_dir, "sidecar.json"), "w", encoding="utf-8") as f:
        json.dump(side, f, ensure_ascii=False, indent=1)

    res = {"events": n_rows, "order": len(order),
           "store_bytes": sum(os.path.getsize(os.path.join(out_dir, n))
                              for n in ("events.bin", "macro.bin", "targets.bin", "order.bin", "extra.json")),
           "out_dir": out_dir}
    if strip:
        res["strip"] = strip_envelope(envelope, os.path.join(out_dir, "envelope.stripped.json"))
    return res


def strip_envelope(envelope, out_path):
    """把 `events` / `execution_order` 换成**指向事件存储的引用** ⇒ 信封瘦身（证据不丢，指向存储）。"""
    data = json.load(open(envelope, encoding="utf-8"))
    ev = data.get("events")
    od = data.get("execution_order")
    if isinstance(ev, list):
        data["events"] = {"format": HEADER, "count": len(ev),
                          "store": "events.bin", "note": "事件体已落成列式存储(见 header.json/sidecar.json)"}
    if isinstance(od, list):
        data["execution_order"] = {"format": HEADER, "count": len(od),
                                   "store": "order.bin", "note": "执行顺序已落成列式存储"}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return {"out": out_path, "bytes": os.path.getsize(out_path), "before": os.path.getsize(envelope)}


def load_store(out_dir):
    header = json.load(open(os.path.join(out_dir, "header.json"), encoding="utf-8"))
    body = open(os.path.join(out_dir, "events.bin"), "rb").read()
    n = struct.unpack_from("<Q", body, 4)[0]
    rows = [ROW.unpack_from(body, 12 + i * ROW.size) for i in range(n)]
    mb = open(os.path.join(out_dir, "macro.bin"), "rb").read()
    macro = [struct.unpack_from("<d", mb, 8 + i * 8)[0] for i in range(struct.unpack_from("<Q", mb, 0)[0])]
    tb = open(os.path.join(out_dir, "targets.bin"), "rb").read()
    ttargets = [struct.unpack_from("<H", tb, 8 + i * 2)[0] for i in range(struct.unpack_from("<Q", tb, 0)[0])]
    extra = json.load(open(os.path.join(out_dir, "extra.json"), encoding="utf-8"))
    ob = open(os.path.join(out_dir, "order.bin"), "rb").read()
    on = struct.unpack_from("<Q", ob, 4)[0]
    order = [ORDER_ROW.unpack_from(ob, 12 + i * ORDER_ROW.size) for i in range(on)]
    return header, rows, macro, ttargets, order, extra


def decode_event(header, row, macro, targets, extra=()):
    (kc, sub, tlen, _p0, fc, tc, rc, _p1, cnt, toff, midx, step, eidx, time_s) = row
    d = header["dictionaries"]
    e = {"kind": d["kind"][kc], "time": time_s, "step": step}
    p = {}
    fn = d["function"][fc] if fc < len(d["function"]) else None
    if fn is not None:
        p["function"] = fn
    tg = d["target"][tc] if tc < len(d["target"]) else None
    if tg is not None:
        p["target"] = tg
    rs = d["reason"][rc] if rc < len(d["reason"]) else None
    if rs is not None:
        p["reason"] = rs
    if cnt:
        p["count"] = cnt
    if sub:
        p["substeps"] = sub
    if midx != 0xFFFFFFFF:
        p["macro_step"] = macro[midx]
    if tlen:
        p["targets"] = [d["target"][c] for c in targets[toff:toff + tlen]]
    if eidx != 0xFFFFFFFF and eidx < len(extra):
        p = dict(extra[eidx])          # ★ 未知形态 ⇒ 原样还原
    if p:
        e["payload"] = p
    return e


def verify(out_dir, envelope):
    """往返核对：存储里的每一条事件/顺序，都要能在源信封里找到同样的内容。"""
    header, rows, macro, targets, order, extra = load_store(out_dir)
    d = header["dictionaries"]
    bad = 0
    checked = 0
    src = iter_json_array(envelope, "events")
    for i, row in enumerate(rows):
        want = next(src, None)
        if want is None:
            bad += 1
            continue
        got = decode_event(header, row, macro, targets, extra)
        checked += 1
        if json.dumps(got, ensure_ascii=False, sort_keys=True) != \
           json.dumps(want, ensure_ascii=False, sort_keys=True):
            bad += 1
            if bad <= 3:
                print("    ✗ 第 %d 条不一致:\n      存:%s\n      源:%s"
                      % (i, json.dumps(got, ensure_ascii=False)[:200],
                         json.dumps(want, ensure_ascii=False)[:200]))
    src_o = iter_json_array(envelope, "execution_order")
    for i, (fn, tg) in enumerate(order):
        want = next(src_o, None)
        if want is None:
            bad += 1
            continue
        checked += 1
        got_fn = d["function"][fn] if fn < len(d["function"]) else None
        got_tg = d["target"][tg] if tg < len(d["target"]) else None
        if got_fn != want.get("function") or got_tg != want.get("target"):
            bad += 1
    return {"events": len(rows), "order": len(order), "checked": checked, "mismatches": bad}


def at(out_dir, index):
    """随机访问：取第 index 条（不必整读文件）。"""
    header = json.load(open(os.path.join(out_dir, "header.json"), encoding="utf-8"))
    with open(os.path.join(out_dir, "events.bin"), "rb") as f:
        f.seek(4)
        n = struct.unpack("<Q", f.read(8))[0]
        f.seek(12 + index * ROW.size)
        row = ROW.unpack(f.read(ROW.size))
    midx = row[10]
    eidx = row[12]
    macro = []
    if midx != 0xFFFFFFFF:
        mb = open(os.path.join(out_dir, "macro.bin"), "rb").read()
        macro = [struct.unpack_from("<d", mb, 8 + midx * 8)[0]]
    tlen, toff = row[2], row[9]
    targets = []
    if tlen:
        tb = open(os.path.join(out_dir, "targets.bin"), "rb").read()
        targets = [struct.unpack_from("<H", tb, 8 + (toff + i) * 2)[0] for i in range(tlen)]
    extra = json.load(open(os.path.join(out_dir, "extra.json"), encoding="utf-8"))
    return decode_event(header, row, macro, targets, extra)


def main():
    args = sys.argv[1:]
    if "--verify" in args:
        out_dir = args[args.index("--verify") + 1]
        envelope = args[args.index("--envelope") + 1]
        res = verify(out_dir, envelope)
        print("== 事件存储往返核对 ==")
        print("  事件 %d · 执行顺序 %d · 比对条目 %d · 不一致 %d"
              % (res["events"], res["order"], res["checked"], res["mismatches"]))
        print("结果:%s" % ("全绿(逐条可还原)" if res["mismatches"] == 0 else "有 %d 处不一致" % res["mismatches"]))
        return 0 if res["mismatches"] == 0 else 1
    if "--at" in args:
        out_dir = args[args.index("--at") + 1]
        idx = int(args[args.index("--at") + 2])
        print(json.dumps(at(out_dir, idx), ensure_ascii=False))
        return 0
    envelope = args[args.index("--envelope") + 1]
    out_dir = args[args.index("--out") + 1]
    res = build(out_dir, envelope, strip=("--strip" in args))
    print("== 仿真事件存储(列式) ==")
    print("  事件 %d · 执行顺序 %d" % (res["events"], res["order"]))
    print("  存储体积 %d B" % res["store_bytes"])
    if "strip" in res:
        print("  瘦身信封 %d B(源 %d B)⇒ 约 1/%.1f"
              % (res["strip"]["bytes"], res["strip"]["before"],
                 res["strip"]["before"] / max(1, res["strip"]["bytes"])))
    print("  目录:" + out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
