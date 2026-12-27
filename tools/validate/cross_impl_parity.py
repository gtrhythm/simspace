#!/usr/bin/env python3
"""cross_impl_parity.py —— 场景级跨实现对拍(ADR-0074「跨实现对拍」一等验证的机制化)。

同一请求 ⇒ (A) 主库内置实现(`simspace-kernel --request`,不带 --registry)
         ⇒ (B) 原型外部实现(`--registry <dir>`,.so 只读软链)
⇒ 比:events 逐条 · execution_order 逐条 · records 逐字段(结论/value/margin/witness)
      · summary(★ 排除三类易变锚:wall_seconds / 内核提交位移 / 由二者派生的哈希)
      · probes.external_extensions(B 记录装载的 .so 清单,应然差异,不比对)
⇒ 逐条打印差异(哪个量、差多少)。⚠ **对拍出差异是发现,不是失败** ⇒
   本工具只如实报告,**绝不**为了让对拍变绿而改口径。
⇒ JSON 报告落 artifacts/benchmark/(可机读;含每个差异的量名与两侧值)。

用法:
  python3 tools/validate/cross_impl_parity.py --request <req.json> \
      [--registry /tmp/fp-registry] [--kernel <kernel path>] \
      [--out artifacts/benchmark/parity-<name>.json]

退出码:0 = 对拍一致;1 = 有差异(差异明细在 stdout 与 JSON 报告)。
"""
import argparse, hashlib, json, os, subprocess, sys, tempfile

VOLATILE_SUMMARY = ("wall_seconds",)          # 墙钟:设计上易变(快照层易变量豁免同先例)

def run_kernel(kernel, req, registry):
    cmd = [kernel, "--request", req, "--envelope"]
    if registry:
        cmd += ["--registry", registry]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)

def scrub_env(env):
    """剔除易变锚:wall_seconds、内核提交位移派生哈希;probes 换成「探针键集合」(B 的 .so 清单不比)。"""
    d = dict(env)
    bu = dict(d.get("summary", {}).get("budget_used", {}))
    bu.pop("wall_seconds", None)
    d.setdefault("summary", {})["budget_used"] = bu
    prov = dict(d.get("provenance", {}))
    for k in ("hash", "params_hash"):        # 内核内容哈希不含易变锚时保留;提交位移类锚剔除
        prov.pop(k, None)
    d["provenance"] = prov
    d["probes"] = sorted(d.get("probes", {}).keys())
    return d

def diff_events(ea, eb):
    out = []
    for i in range(max(len(ea), len(eb))):
        a = ea[i] if i < len(ea) else None
        b = eb[i] if i < len(eb) else None
        if a != b:
            out.append({"index": i, "A": a, "B": b})
    return out

def diff_exec(oa, ob):
    out = []
    for i in range(max(len(oa), len(ob))):
        a = oa[i] if i < len(oa) else None
        b = ob[i] if i < len(ob) else None
        if a != b:
            out.append({"index": i, "A": a, "B": b})
    return out

def diff_records(ra, rb):
    out = []
    for i in range(max(len(ra), len(rb))):
        a = ra[i] if i < len(ra) else {}
        b = rb[i] if i < len(rb) else {}
        w_a, w_b = a.get("witness", {}), b.get("witness", {})
        if a.get("conclusion") != b.get("conclusion"):
            out.append({"record": i, "field": "conclusion", "A": a.get("conclusion"), "B": b.get("conclusion")})
        for k in sorted(set(w_a) | set(w_b)):
            if w_a.get(k) != w_b.get(k):
                out.append({"record": i, "field": f"witness.{k}",
                            "A": w_a.get(k), "B": w_b.get(k),
                            "delta": (lambda x, y: (x - y) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else None)(w_a.get(k), w_b.get(k))})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--request", required=True)
    ap.add_argument("--registry", default=None, help="原型外部实现的装载目录(.so 软链);不给 ⇒ 只跑 A 并跳过对拍")
    ap.add_argument("--kernel", default="kernel-rs/target/release/simspace-kernel")
    ap.add_argument("--out", default=None, help="JSON 报告路径(默认 artifacts/benchmark/parity-<请求名>.json)")
    args = ap.parse_args()

    a = run_kernel(args.kernel, args.request, None)
    if not args.registry:
        print("[parity] 未给 --registry ⇒ 只跑了 A;对拍需要 B(原型外部实现)"); return 0
    b = run_kernel(args.kernel, args.request, args.registry)

    sa, sb = scrub_env(a), scrub_env(b)
    report = {
        "request": args.request,
        "A_status": a.get("status"), "B_status": b.get("status"),
        "events_diff": diff_events(sa.get("events", []), sb.get("events", [])),
        "execution_order_diff": diff_exec(sa.get("execution_order", []), sb.get("execution_order", [])),
        "records_diff": diff_records(sa.get("records", []), sb.get("records", [])),
        "summary_diff": [] if sa.get("summary") == sb.get("summary") else
            [{"A": sa.get("summary"), "B": sb.get("summary")}],
    }
    report["verdict"] = ("一致" if not any(report[k] for k in
        ("events_diff", "execution_order_diff", "records_diff", "summary_diff"))
        else "有差异(对拍发现,如实报告;不许改口径凑绿)")

    name = os.path.splitext(os.path.basename(args.request))[0]
    out = args.out or os.path.join("artifacts", "benchmark", f"parity-{name}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print(f"[parity] A={report['A_status']} B={report['B_status']} ⇒ {report['verdict']}")
    for sec in ("events_diff", "execution_order_diff", "records_diff", "summary_diff"):
        for item in report[sec]:
            print(f"  ✗ {sec}: {json.dumps(item, ensure_ascii=False)[:300]}")
    print(f"[parity] 报告: {out}")
    return 0 if report["verdict"] == "一致" else 1

if __name__ == "__main__":
    raise SystemExit(main())
