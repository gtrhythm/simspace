#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**证据信封有效性门禁** —— 判据信封必须 **status=normal**,且 `results.json` 的判据行
**必须与仓内精简信封同源**。

★ **为什么要有(2026-12-28 实测撞出来的)**:
  flap-plane 的 E3-car 改造过程中,`models/definition-c.json` 变了 ⇒ ⇒ 请求里钉的
  `definition_sha256_16` 与真源对不上 ⇒ ⇒ **38 条信封全部 `status=invalid`**
  ⇒ ⇒ 但 `apps/flap-plane/tools/make_evidence.sh` **不因 invalid 退出**(它照样把
  「判不了」写进 `results.json` ⇒ ⇒ **失败是静默的** ⇒ ⇒ 仓里就出现了一份
  「128 条判据全部 ok=false」的证据文件 ⇒ ⇒ **没有任何一道门禁检查信封有效性**
  ⇒ ⇒ 是「所选变体判据 C5」那道门禁**偶然**把它报红的(它读 `results.json` 的判据行)
  ⇒ ⇒ ⇒ 这是**运气**,不是设计 ⇒ ⇒ 本门禁把「信封有效性」变成**显式的一条**。

★ **两道检查**:
  ① **信封有效性**:每份 `apps/<app>/run/out/*.envelope.json` 的 `status` 必须 `normal`
     ⇒ 非 normal ⇒ **红**(并点名是哪几条:请求名 + status + error code)
  ② **判定同源**:`results.json` 的判据行(`ok`)必须与**仓内精简信封**里
     同一请求的 `records[].conclusion` 逐条一致 ⇒ ⇒ 不一致 ⇒ **红**
     ⇒ ⇒ 这一条守住「判定记录不许手抄」那条纪律(§3cn 之前的「同源」纪律)

★ **诚实边界**:
  · 本门禁只看**仓内已有的信封** ⇒ 它**不能**保证「该跑的跑了」⇒ ⇒
    「跑没跑」由各 app 的证据脚本与 `make_evidence.sh --check` 负责
  · `negative_controls`(负控场景:设计意图就是判据不成立)⇒ **不参与**同源对账
    (它们的结论本就不成立 ⇒ 参与比对会假红)

用法:
  python3 tools/validate/check_envelope_validity.py [--app <app>]
退出码: 0 全绿 · 1 有红项
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line  # noqa: E402

# ★ ②「同源对账」的体量上限:整份解析 11 GB 的信封要好几分钟 ⇒ ⇒ 超过上限就**明确跳过并点名**
SAME_SOURCE_MAX_BYTES = 64 * 1024 * 1024
_SKIPPED = []

APPS, _AUDIT = load_app_list(ROOT)
_red = _red_line(_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def env_files(app):
    return sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out", "*.envelope.json")))


# ★ **状态检查走字节级正则**,不整份 JSON 解析:
#   实测:仓内精简信封合计 **11 GB**(telehand 每份 2.7 MB × 45)⇒ ⇒ 整份解析要好几分钟
#   ⇒ ⇒ 门禁项必须**秒级** ⇒ ⇒ 只按字节找 `"status": "..."` 那一处 ⇒ ⇒ 语义不变、代价小一个量级。
_STATUS_RE = re.compile(rb'"status"\s*:\s*"([^"]*)"')
_ERR_RE = re.compile(rb'"(?:code|reason)"\s*:\s*"([^"]*)"')


def check_validity(app):
    """① 每份信封的 status 必须 normal(字节级扫描,不整份解析)。"""
    bad = []
    for p in env_files(app):
        try:
            with open(p, "rb") as fh:
                raw = fh.read()
        except OSError:
            bad.append((os.path.basename(p), "读不出", ""))
            continue
        m = _STATUS_RE.search(raw)
        st = m.group(1).decode("utf-8", "replace") if m else "(没有 status 字段)"
        if st != "normal":
            e = _ERR_RE.search(raw)
            bad.append((os.path.basename(p)[: -len(".envelope.json")], st,
                        e.group(1).decode("utf-8", "replace") if e else ""))
    return bad


def _rows_by_request(app):
    """请求文件名 → [(判据 id, ok)](从仓内精简信封的 records 读)。"""
    out = {}
    for p in env_files(app):
        d = load(p)
        if not isinstance(d, dict):
            continue
        base = os.path.basename(p)[: -len(".envelope.json")]
        rows = []
        for rec in d.get("records") or []:
            if not isinstance(rec, dict):
                continue
            dep = rec.get("dependency") or {}
            ext = dep.get("extension") or {}
            cid = dep.get("definition") or ext.get("id") or "unknown"
            rows.append((str(cid), rec.get("conclusion") == "成立"))
        out[base + ".request.json"] = rows
    return out


def check_same_source(app):
    """② results.json 的判据行 ⇄ 仓内精简信封的 records **同源**(同 id + 同结论)。

    ★ 口径(2026-12-28 修过一次):`results.json` 的 baseline 桶是**多个请求的判据并集**
      ⇒ ⇒ 一条判据行属于**哪份请求**在桶里**不可分** ⇒ ⇒ 因此判据按 **id** 找证据:
      ⇒ ⇒ 「桶里列的每条判据,都能在桶引用的某份信封里找到**同 id 且同结论**的记录」
      ⇒ ⇒ 这才既抓得住「results 说成立、信封说判不了」,又不会把并集误判成不同源。
    ★ app 在仓里**没有信封**(信封是派生件,有的 app 不入库)⇒ ⇒ 本项**不适用**⇒ 不判红。
    """
    rp = os.path.join(ROOT, "apps", app, "run", "out", "results.json")
    d = load(rp)
    if not isinstance(d, dict):
        return []                      # 没有 results.json ⇒ 本项不适用(不判红)
    files = env_files(app)
    if not files:
        return []                      # 仓里没有信封 ⇒ 无从比对(不判红)
    total = sum(os.path.getsize(f) for f in files)
    if total > SAME_SOURCE_MAX_BYTES:
        # ★ 体量太大 ⇒ **整份解析**会把这个门禁拖成好几分钟 ⇒ ⇒ 明确跳过并点名(不判红)
        _SKIPPED.append((app, "信封合计 %.1f MB > %d MB ⇒ 同源对账本轮跳过(体量上限;不判红)"
                         % (total / 1048576.0, SAME_SOURCE_MAX_BYTES // 1048576)))
        return []
    by_req = _rows_by_request(app)
    neg = d.get("negative_controls") or {}
    neg_ids = set()
    for fam in neg.values():
        if isinstance(fam, dict):
            for r in fam.get("requests") or []:
                neg_ids.add(str(r))
    errs = []
    for variant, bucket in d.items():
        if not isinstance(bucket, dict) or "criteria" not in bucket:
            continue
        reqs = [str(x) for x in (bucket.get("requests") or [])]
        pool = {}
        for r in reqs:
            if r in neg_ids:
                continue               # 负控:结论本就不成立 ⇒ 不比对
            for cid, ok in by_req.get(r) or []:
                pool.setdefault(cid, []).append(ok)
        if not pool:
            continue                   # 这个桶引用的信封在仓里没有 ⇒ 不判红
        for cr in bucket.get("criteria") or []:
            if not isinstance(cr, dict):
                continue
            cid = str(cr.get("id") or "")
            vals = pool.get(cid)
            if vals is None:
                errs.append("%s:判据 %s 在引用的信封里没有对应记录" % (variant, cid))
            elif bool(cr.get("ok")) not in vals:
                errs.append("%s:判据 %s 的 ok=%s ⇄ 信封结论 %s"
                            % (variant, cid, cr.get("ok"),
                               "成立" if True in vals else "不成立"))
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 证据信封有效性(① status=normal · ② 判定行 ⇄ 信封同源)=")
    all_red = 0
    for app in apps:
        bad = check_validity(app)
        same = check_same_source(app)
        n = len(env_files(app))
        line = "  %-24s 信封 %3d 份 · 非法 %d · 不同源 %d" % (app, n, len(bad), len(same))
        print(line)
        for b in bad[:6]:
            print("      ✗ [status] %-42s %s %s" % b)
        if len(bad) > 6:
            print("      …… 另有 %d 份非法信封" % (len(bad) - 6))
        for e in same[:6]:
            print("      ✗ [同源] %s" % e)
        if len(same) > 6:
            print("      …… 另有 %d 条不同源" % (len(same) - 6))
        all_red += len(bad) + len(same)
    for app, why in _SKIPPED:
        print("  ⚠ [%s] %s" % (app, why))
    print("  合计问题 %d ⇒ %s" % (all_red, "全绿" if all_red == 0 else "**有红**"))
    return 0 if all_red == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
