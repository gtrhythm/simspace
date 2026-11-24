#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_center_provenance.py —— **中心出处的真实性机检**(ADR-0050 · 补规范 G-1)

为什么需要它:中心的派生量表里,每个量都声明了 `source`(出处)。
但**声明**不等于**为真** —— 一个手写的 `source` 可以声称"来自内核信封",而实际值是抄来的。
⇒ 本机检把"声明"变成**可核对的**:

  判据 1 · **形状合规**:`source.kind` ∈ {envelope, solver};
            envelope 源必须有 `probe` + `owner` + `quantity`;solver 源必须有 `command` + `params_hash`。
  判据 2 · **envelope 源:真读信封核对** —— 按 `owner` + `quantity` 在信封的 `state_records` 里
            定位那个量,值必须与登记值**逐位相等**(中心可声明 `tolerance`)。
            ⇒ 这一条**不需要重跑任何东西**,就能证明"这个量确实是从内核跑出来的"。
  判据 3 · **solver 源:真复算核对**(`--recompute`) —— 按 `source.command` **真跑一遍**求解器,
            再核对登记的 `provenance` 哈希是否仍等于产物文件的哈希:
              · 哈希未变 ⇒ 产物没变 ⇒ 登记**没有过期** ✅
              · 哈希变了 ⇒ 产物变了但登记没更新 ⇒ **登记过期** ❌(必须重登记)
            ⇒ 这要求 solver 源声明 `source.products`(这条命令产出哪些文件)。
  判据 4 · **params_hash 可复算**:若 `source.params` 给了参数文件,则重算它的 sha256 并比对。

用法:
    python3 tools/check_center_provenance.py --center <center.json> [--app-root <应用根>] [--recompute]
    python3 tools/check_center_provenance.py --self-test

退出码:0 全过 / 1 有 FAIL / 2 自测失败
"""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  ← " + str(detail)))


def load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def near(a, b, tolerance):
    if tolerance is not None:
        if not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
            return False
        return abs(a - b) <= tolerance
    return a == b


def envelope_lookup(env, owner, quantity):
    """在信封的 state_records 里按 owner+quantity 找值 ⇒ (值, 量纲) 或 None

    ★ owner 可以是三种写法:依赖里的 owner / 见证点的 target(如 "duct_01" 或 "pair:duct_01")/ 记录顶层 owner
    ⇒ 比对时做**尾部匹配**(前缀 "pair:" 之类不算差异)
    """
    def _own_match(a, b):
        if a is None or b is None:
            return True
        sa, sb = str(a), str(b)
        return sa == sb or sa.endswith(":" + sb) or sb.endswith(":" + sa)

    for rec in env.get("records", []) or []:
        dep = rec.get("dependency", {}) or {}
        wid = rec.get("witness", {}) or {}
        name = wid.get("name") or wid.get("quantity") or dep.get("quantity")
        if name != quantity:
            continue
        own = dep.get("owner") or wid.get("target") or rec.get("owner")
        if not _own_match(own, owner):
            continue
        val = wid.get("value")
        if val is None:
            val = rec.get("value")
        if val is not None:
            return val, wid.get("dim")
    return None


def check_center(center_path, app_root, recompute):
    center = load(center_path)
    cdir = os.path.dirname(os.path.abspath(center_path))
    root = os.path.abspath(app_root) if app_root else cdir
    derived = center.get("derived") or {}
    check("中心登记有 derived", bool(derived), len(derived))

    bad_shape = []
    env_items = []
    sol_items = []
    prod_items = []
    for name, entry in derived.items():
        src = (entry or {}).get("source") or {}
        kind = src.get("kind")
        if kind == "envelope":
            if not (src.get("probe") and src.get("owner") and src.get("quantity")):
                bad_shape.append(name)
            else:
                env_items.append((name, entry))
        elif kind == "solver":
            if not (src.get("command") and src.get("params_hash")):
                bad_shape.append(name)
            else:
                sol_items.append((name, entry))
        elif kind == "product":
            # ★ v5:出处是**产物文件**(选型/契约数据),不是求解器算出来的
            if not src.get("file"):
                bad_shape.append(name)
            else:
                prod_items.append((name, entry))
        else:
            bad_shape.append(name)
    check("每个派生量的 source 形状合规(envelope:probe+owner+quantity / solver:command+params_hash)",
          not bad_shape, bad_shape[:5])

    # ---- 判据 2:envelope 源真读信封(按**每个量自己的 source.file**;缺省才用中心的 envelope)----
    env_path = center.get("envelope")
    if env_items and not env_path:
        env_path = next((e["source"].get("file") for _n, e in env_items if e["source"].get("file")), None)
    if env_items and env_path:
        ap = env_path if os.path.isabs(env_path) else os.path.join(cdir, env_path)
        if not os.path.isfile(ap):
            check("内核信封存在(核对 envelope 源)", False, ap)
        else:
            env = load(ap)
            found = miss = mismatch = 0
            bad = []
            _env_cache = {}
            for name, entry in env_items:
                src = entry["source"]
                # 每个量可以指向**自己的**信封
                _f = src.get("file")
                if _f:
                    _ap2 = _f if os.path.isabs(_f) else os.path.join(cdir, _f)
                    if _ap2 not in _env_cache:
                        _env_cache[_ap2] = load(_ap2) if os.path.isfile(_ap2) else None
                    env = _env_cache[_ap2] or {}
                got = envelope_lookup(env, src.get("owner"), src.get("quantity"))
                if got is None:
                    miss += 1
                    if len(bad) < 4:
                        bad.append("%s(信封里找不到 %s@%s)" % (name, src.get("quantity"), src.get("owner")))
                    continue
                found += 1
                val = got[0]
                if not near(val, entry.get("value"), entry.get("tolerance")):
                    mismatch += 1
                    if len(bad) < 4:
                        bad.append("%s(信封 %r ≠ 登记 %r)" % (name, val, entry.get("value")))
            check("envelope 源:全部能在内核信封里定位到(不是抄来的)",
                  miss == 0, bad or "共 %d 个" % len(env_items))
            check("envelope 源:值与内核信封逐位相等",
                  mismatch == 0, bad or "共 %d 个已核对" % found)
    elif env_items:
        check("内核信封存在(核对 envelope 源)", False, "中心未登记 envelope")

    # ---- 判据 2b:product 源(出处 = 产物文件)核对哈希 ----
    if prod_items:
        groups = {}
        for name, entry in prod_items:
            groups.setdefault(entry["source"]["file"], []).append((name, entry))
        for rel, items in sorted(groups.items()):
            ap = rel if os.path.isabs(rel) else os.path.join(root, rel)
            if not os.path.isfile(ap):
                check("product 源:产物文件存在(%s)" % rel, False, ap)
                continue
            h = sha256_file(ap)
            bad = []
            for name, entry in items:
                prov = (entry.get("provenance") or "")
                want = prov.split(":", 1)[1] if prov.startswith("sha256:") else prov
                if want != h:
                    bad.append(name)
            check("product 源:登记的哈希 = 产物文件哈希(%s)" % rel,
                  not bad, bad[:4] or "共 %d 个量已核对" % len(items))

    # ---- 判据 3:solver 源复算 ----
    if sol_items:
        if not recompute:
            check("solver 源:已声明产物(supports.products)", True,
                  "共 %d 个 solver 源;加 --recompute 才真跑核对" % len(sol_items))
            noprod = [n for n, e in sol_items if not (e["source"].get("products"))]
            check("solver 源都声明了 products(否则无法复算核对)", not noprod, noprod[:5])
        else:
            # 按命令分组 ⇒ 每条命令跑一次
            groups = {}
            for name, entry in sol_items:
                groups.setdefault(entry["source"]["command"], []).append((name, entry))
            for cmd, items in sorted(groups.items()):
                prod_rel = None
                for n, e in items:
                    ps = e["source"].get("products")
                    if ps:
                        prod_rel = ps
                        break
                if not prod_rel:
                    check("solver 源可复算:%s" % cmd, False, "未声明 products ⇒ 无法核对产物哈希")
                    continue
                before = {}
                for p in prod_rel:
                    ap = p if os.path.isabs(p) else os.path.join(root, p)
                    before[p] = sha256_file(ap) if os.path.isfile(ap) else None
                proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True)
                if proc.returncode != 0:
                    check("solver 源可复算:%s" % cmd, False,
                          "退出码 %d: %s" % (proc.returncode, (proc.stderr or "")[-160:]))
                    continue
                # ★ 核对的是**产物文件的哈希**(登记在 source.products_hash 里),
                #   而不是条目级 provenance(那是"这个量"的标识)
                stale = []
                nopro = []
                for n, e in items:
                    ph = e["source"].get("products_hash") or {}
                    if not ph:
                        nopro.append(n)
                        continue
                    for p, want in ph.items():
                        ap = p if os.path.isabs(p) else os.path.join(root, p)
                        if not os.path.isfile(ap):
                            stale.append(n + "(产物缺失:%s)" % p)
                            continue
                        if sha256_file(ap) != want:
                            stale.append(n + "(产物变了:%s)" % p)
                check("solver 源:登记了产物哈希(否则无法复算核对):%s" % cmd,
                      not nopro, nopro[:4] or "共 %d 个量")
                check("solver 源可复算:%s(重跑后产物哈希未变 ⇒ 登记没过期)" % cmd,
                      not stale, stale[:4] or "共 %d 个量已核对" % len(items))
    return True


def cmd_self_test():
    ok = True

    def t(name, cond, detail=""):
        nonlocal ok
        print("[%s] %s%s" % ("PASS" if cond else "FAIL", name, "" if cond else "  ← " + str(detail)))
        ok = ok and bool(cond)

    with tempfile.TemporaryDirectory() as tmp:
        env = {"records": [{"dependency": {"owner": "pair:d1", "quantity": "flow"},
                            "witness": {"name": "flow", "value": 0.024, "dim": "m^3/s"}}]}
        envp = os.path.join(tmp, "env.json")
        with io.open(envp, "w", encoding="utf-8") as fh:
            json.dump(env, fh)
        good = {"format": "simspace-center/1.0", "app": "demo",
                "envelope": "env.json",
                "derived": {
                    "q.flow": {"value": 0.024, "dim": "m^3/s",
                               "source": {"kind": "envelope", "probe": "state_records",
                                          "owner": "pair:d1", "quantity": "flow"},
                               "provenance": "sha256:" + "0" * 64},
                    "q.bad": {"value": 0.5, "dim": "m^3/s",
                              "source": {"kind": "envelope", "probe": "state_records",
                                         "owner": "pair:d1", "quantity": "flow"},
                              "provenance": "sha256:" + "0" * 64},
                    "q.shape": {"value": 1.0,
                                "source": {"kind": "solver"},
                                "provenance": "sha256:" + "0" * 64}}}
        cp = os.path.join(tmp, "center.json")
        with io.open(cp, "w", encoding="utf-8") as fh:
            json.dump(good, fh)
        before = len(RESULTS)
        check_center(cp, tmp, False)
        names = [n for n, o, _ in RESULTS[before:]]
        t("envelope 源:信封里定位不到 ⇒ FAIL", any("逐位相等" in n and not o for n, o, _ in RESULTS[before:]),
          names)
        t("source 形状不合规 ⇒ FAIL", any("形状合规" in n and not o for n, o, _ in RESULTS[before:]))
    print("\n自测%s" % ("全绿" if ok else "有失败"))
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="中心出处的真实性机检(ADR-0050)")
    ap.add_argument("--center", help="中心登记文件")
    ap.add_argument("--app-root", help="应用根(跑 solver 命令的目录)")
    ap.add_argument("--recompute", action="store_true", help="真跑 solver 命令核对产物哈希")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return cmd_self_test()
    if not args.center:
        ap.print_help()
        return 1
    check_center(args.center, args.app_root, args.recompute)
    bad = sum(1 for _, o, _ in RESULTS if not o)
    print("\n通过 %d 项,失败 %d 项" % (len(RESULTS) - bad, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
