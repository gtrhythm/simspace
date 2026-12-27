#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""几何文件**必须逐字节可复现** —— 头里不许带生成日期。

> **为什么**：制造清单声明的 `source_geometry.sha256` 记的是**源几何文件**的哈希。
> 文件头里若带生成日期(比如 `TELEHAND xxx 2026-12-02 mm`)⇒ **每天重生成哈希就变**
> ⇒ 声明天天过期 ⇒ 同源对账(C1)假红 ⇒ 而且"真源"与"声明"永远对不上。
> 实测(2026-12-02):telehand 23 个件因日期戳被误判"几何不同源"⇒ 已把日期从文件头去掉。

本检查(快,不用重生成):
  ① 扫所有几何文件的**头部**,若含日期 ⇒ 红(这是根因)
  ② 制造清单声明的源哈希 == 当前文件哈希 ⇒ 不一致则提示用 `refresh_source_hashes.py` 刷新
     (若几何确实变了,则提示需要重建制造包 + 重跑实物闭环)

退出码: 0 = 全绿; 1 = 有红
"""
import datetime
import hashlib
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
# ★ 清单化(2026-12-28):app 清单从硬编码改为**配置数据**(tools/apps.json)。
#   ⇒ 此前本门禁**只查四台** ⇒ 第五台(flap-plane)的 60 份网格**不在检查范围内**
#   ⇒ ⇒ 「头部不许带日期」这条纪律对新 app **没人守** ⇒ 现在按清单走(缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)。
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_APP_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)
DATE_RE = re.compile(rb"(19|20)\d{2}[-/]\d{2}[-/]\d{2}")   # ASCII 日期(年-月-日)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def geom_files(app):
    out = []
    base = os.path.join(ROOT, "apps", app)
    for sub in ("media/stl", "assets/meshes"):
        d = os.path.join(base, sub)
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.endswith(".stl") or f.endswith(".mesh.json"):
                out.append(os.path.join(d, f))
    return out


def main():
    print("== 几何文件可复现性(头部不许带日期)+ 声明哈希对账 ==")
    bad = 0
    today = datetime.date.today().isoformat().encode()
    for app in APPS:
        n_date = 0
        n_files = 0
        ex = []
        for p in geom_files(app):
            n_files += 1
            try:
                with open(p, "rb") as fh:
                    head = fh.read(256)
            except Exception:
                continue
            m = DATE_RE.search(head)
            if m:
                n_date += 1
                if len(ex) < 3:
                    ex.append("%s(%s)" % (os.path.relpath(p, ROOT),
                                          m.group(0).decode("ascii", "ignore")))
        # 声明哈希对账
        stale = []
        pj = os.path.join(ROOT, "apps", app, "manufacturing", "package.json")
        pkg = load(pj) or {}
        for r in pkg.get("rows", []):
            sg = r.get("source_geometry") or {}
            path = sg.get("path") or ""
            decl = (sg.get("sha256") or "").replace("sha256:", "")
            if not path or not decl:
                continue
            src = path if os.path.isabs(path) else os.path.join(ROOT, path)
            if not os.path.exists(src):
                continue
            if sha256_file(src) != decl:
                stale.append(r.get("part_id"))
        if n_date:
            print("  [%s] ✗ %d/%d 个几何文件的头里带日期 ⇒ 哈希天天变 ⇒ 声明必失效:%s"
                  % (app, n_date, n_files, "; ".join(ex)))
            bad += 1
        else:
            print("  [%s] ✓ 几何文件头部无日期(%d 个文件)" % (app, n_files))
        if stale:
            print("        ⚠ 声明哈希过期 %d 件(%s)⇒ 用 tools/package/refresh_source_hashes.py --check 看是"
                  "「几何真变」还是「仅重序列化」" % (len(stale), ", ".join(str(x) for x in stale[:5])))
    print()
    print("结果:%s" % ("全绿" if bad == 0 else "有红"))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
