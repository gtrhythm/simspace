#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按变体**各跑一次判据** —— 给"产物按场景命名"的 app(laser)补齐变体级判定。

> **为什么**：laser 的判据产物按**场景**命名（closed-loop / kerf / large …），
> 而变体有 16 个（belt / screw / power-10 / optics-fiber …）⇒ 8 个变体**从来没有被判过**
> ⇒ 「所选变体的判据必须全过」这条机检对它们**判不了** ⇒ 选型没法机检。

## 做法（机械、不发明）
  ① 拿该 app 的**基线场景请求**（参数里**不含任何变体覆盖**的那一份）
  ② 把**变体的装载期覆盖**并进 `params` ⇒ 得到"这台变体在基线工况下"的请求
  ③ 用**内核**跑一次 ⇒ 出信封 ⇒ 判据记录就是这个变体的
  ⇒ 请求里带着变体覆盖 ⇒ `select_variant.judge` 的**按请求参数归属**就能对上它

用法:
  python3 tools/package/run_variant_judgement.py --app laser-engraver --variant power-10
  python3 tools/package/run_variant_judgement.py --app laser-engraver --all
"""
import argparse
import glob
import json
import os
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")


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


def variant_ids(app):
    d = os.path.join(ROOT, "apps", app, "variants")
    if not os.path.isdir(d):
        return []
    return [f[:-5] for f in sorted(os.listdir(d)) if f.endswith(".json") and f != "index.json"]


def variants(app):
    out = {}
    vd = os.path.join(ROOT, "apps", app, "variants")
    if os.path.isdir(vd):
        for f in sorted(os.listdir(vd)):
            if f.endswith(".json") and f != "index.json":
                out[f[:-5]] = load(os.path.join(vd, f)) or {}
    return out


def template_request(app):
    """基线场景请求:参数里**不含任何变体覆盖**的那一份。
    ★ 若一个都没有(laser:每个请求都带了某个变体的覆盖)⇒ 退而取**任意**请求,
      由 build_request 把**那个变体的键**替换掉 ⇒ 仍然得到"场景 + 目标变体"。"""
    ids = set(variant_ids(app))
    outs = []
    for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out", "*.request.json"))):
        q = load(f) or {}
        pr = q.get("params") or {}
        if not pr:
            continue
        # 与任一变体覆盖都不匹配 ⇒ 视为基线场景
        overlap = 0
        for vid in ids:
            ov = load(os.path.join(ROOT, "apps", app, "variants", vid + ".json"))
            if not isinstance(ov, dict):
                continue
            keys = {k: v for k, v in ov.items() if not str(k).startswith("_")}
            if keys and all(k in pr and pr[k] == v for k, v in keys.items()):
                overlap += 1
            if overlap == 0:
                outs.append((f, q))
    if not outs:
        for f in sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out", "*.request.json"))):
            q = load(f) or {}
            if q.get("params"):
                outs.append((f, q))
                break
    return outs


def build_request(app, vid, tpl_path, dry_run=False):
    ov = load(os.path.join(ROOT, "apps", app, "variants", vid + ".json"))
    if not isinstance(ov, dict):
        return None, "变体文件不是字典形态"
    overlay = {k: v for k, v in ov.items() if not str(k).startswith("_")}
    if not overlay:
        return None, "变体没有覆盖项(无法与基线区分)"
    q = load(tpl_path)
    if not q:
        return None, "模板请求读不出"
    pr = dict(q.get("params") or {})
    # ★ 模板可能自带**别的变体**的覆盖 ⇒ 先把那些键剔掉,再放目标变体的 ⇒ 避免混装
    for _vid, _ov in variants(app).items():
        if _vid == vid or not isinstance(_ov, dict):
            continue
        for _k, _v in _ov.items():
            if str(_k).startswith("_") or not isinstance(_k, str):
                continue
            if _k in pr and _k not in overlay:
                pr.pop(_k)
    pr.update(overlay)
    q["params"] = pr
    if dry_run:
        return os.path.join(ROOT, "apps", app, "run", "out", "%s.request.json" % vid), ""
    out = os.path.join(ROOT, "apps", app, "run", "out", "%s.request.json" % vid)
    dump(out, q)
    return out, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--variant")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    print("== 按变体各跑一次判据:%s ==" % args.app)
    tpls = template_request(args.app)
    if not tpls:
        print("  ✗ 找不到基线场景请求(参数里不含任何变体覆盖的那一份)")
        return 1
    tpl_path = tpls[0][0]
    print("   基线场景模板:%s(共 %d 份可用)" % (os.path.basename(tpl_path), len(tpls)))
    vids = variant_ids(args.app)
    if args.variant:
        vids = [args.variant]
    built = 0
    for vid in vids:
        out_dir = os.path.join(ROOT, "apps", args.app, "run", "out")
        env_p = os.path.join(out_dir, "%s.envelope.json" % vid)
        req_p = os.path.join(out_dir, "%s.request.json" % vid)
        if os.path.exists(env_p):
            print("   · %-24s 已有信封 ⇒ 跳过" % vid)
            continue
        # ★ 已能归属到判据(哪怕信封文件名叫别的场景)⇒ 不用重跑
        try:
            sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
            import select_variant as SV
            _rows, _src = SV.judge(app, vid)
            if _rows:
                print("   · %-24s 已能归属判据(%s)⇒ 跳过" % (vid, _src))
                continue
        except Exception:
            pass
        rq, err = build_request(args.app, vid, tpl_path, dry_run=args.dry_run)
        if not rq:
            print("   · %-24s %s ⇒ 跳过" % (vid, err))
            continue
        if args.dry_run:
            print("   · %-24s 已生成请求(dry-run)%s" % (vid, ""))
            built += 1
            continue
        if not os.path.exists(KERNEL):
            print("   ✗ 缺内核:%s" % KERNEL)
            return 1
        print("   · %-24s 跑内核(可能几分钟)…" % vid, flush=True)
        p = subprocess.run([KERNEL, "--request", rq, "--envelope"],
                           capture_output=True, text=True, timeout=3600)
        if p.returncode not in (0, 1) or not p.stdout.strip():
            print("      ✗ 内核未产出信封(rc=%d):%s" % (p.returncode, p.stderr[:120]))
            continue
        raw = p.stdout
        i = raw.find("{")
        if i < 0:
            print("      ✗ 输出不是 JSON")
            continue
        env = json.loads(raw[i:])
        with open(env_p, "w", encoding="utf-8") as fh:
            json.dump(env, fh, ensure_ascii=False, indent=1)
        recs = env.get("records") or []
        n_bad = sum(1 for r in recs if not str(r.get("conclusion") or "").startswith("成立"))
        print("      ✓ 信封已写(判据记录 %d 条 · 不成立 %d · exit_code=%s)"
              % (len(recs), n_bad, env.get("exit_code")))
        built += 1
    print("   本次生成 %d 份" % built)
    return 0


if __name__ == "__main__":
    sys.exit(main())
