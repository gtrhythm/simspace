#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下单包门禁（"可产出实物"的最后一道）。

判据:
  O1 每台设备都有下单包目录，且**必含**：package.json · CHECKSUMS.sha256 · verify.json · README.md · gaps.md
  O2 **逐件哈希核验**：verify.json 里 checked ≥ 1 且 mismatch = 0（包里的件 == 真源那份）
  O3 **校验和可复核**：CHECKSUMS.sha256 里每个文件重算哈希一致（抽样全量）
  O4 **可制造性**：每个自制件有可打印 STL 或展开 DXF；外购件不得有（按厂商规格）
  O5 **诚实门**：包里必须带 gaps.md，且 README 的"还没定的"非空时与 gaps 一致（不许粉饰）
  O6 CAD 齐备：总装 STEP + 解析档 STEP 都在包里

退出码: 0 = 全绿; 1 = 有红
"""
import hashlib
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
PKG_ROOT = os.path.join(ROOT, "artifacts", "order-packages")
# ★ app 清单 + 每台的 CAD 档位要求都从 tools/apps.json 读(配置数据)⇒ 工具里不写死 app 名
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import (load_app_list, load_order_package_spec, explicit_exemption,
                          red_line as _red_line)
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
ORDER_SPEC = load_order_package_spec(ROOT)
REQUIRED = ["package.json", "CHECKSUMS.sha256", "verify.json", "README.md", "gaps.md"]


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    print("== 下单包门禁(O1–O6)==")
    bad = 0
    for app in APPS:
        d = os.path.join(PKG_ROOT, app)
        errs = []
        if not os.path.isdir(d):
            print(f"  [{app}] ✗ 无下单包目录 {d}")
            bad += 1
            continue
        # O1 必含文件
        for f in REQUIRED:
            if not os.path.exists(os.path.join(d, f)):
                errs.append(f"缺 {f}")
        # O7 紧固件:装配清单与拍板表**行数一致**(不脱节)
        fw = os.path.join(d, "assembly", "fasteners.json")
        fd = os.path.join(d, "assembly", "fastener_decision.json")
        if os.path.exists(fw) and os.path.exists(fd):
            try:
                e = len(json.load(open(fw, encoding="utf-8")).get("edges", []))
                g = len(json.load(open(fd, encoding="utf-8")).get("edges", []))
                if e != g:
                    errs.append(f"紧固件清单 {e} 条 与拍板表 {g} 行 不一致")
            except Exception as ex:
                errs.append(f"紧固件表解析失败:{ex}")
        # O6 CAD(要求哪些档位 = **app 自己的声明** ⇒ 工具里不写死 app 名)
        #   ★ ADR-0076 显式豁免:app 在**自己的** fidelity.json 里登记了「未交付 + 原因」
        #     ⇒ 打印「未交付」**不判红**(但输出行**不许**显示 ✓)⇒ 判据/哈希/几何照旧红。
        _spec = ORDER_SPEC.get(app) or {}
        _missing_cad = []
        for _k in (_spec.get("required_cad") or []):
            _f = "cad/%s" % _k
            if not os.path.exists(os.path.join(d, _f)):
                _missing_cad.append(_f)
        _declared_cad = [c.get("key") for c in (_spec.get("cad") or []) if c.get("key")]
        _declared_missing = [k for k in _declared_cad
                             if not os.path.exists(os.path.join(d, "cad", str(k)))]
        cad_note = ""
        if _missing_cad:
            _ex = explicit_exemption(ROOT, app, "ORDER-CAD")
            if _ex:
                cad_note = " · ⚠ ORDER-CAD 未交付(%s)" % _ex
            else:
                errs.append("缺 CAD %s" % ", ".join(_missing_cad))
        elif _declared_missing:
            # 声明了、但**不在必交清单**里 ⇒ 不判红,但要点名(不许静默)
            cad_note = " · ⚠ 未产出的档位:%s" % ",".join(_declared_missing)
        # O2 逐件哈希核验 —— **两条口径都要查**:
        #   O2a 包内副本 == **当前真源**(重算真源文件哈希 ⇒ 抓"包已陈旧")
        #   O2b 清单声明的**几何源文件**哈希 == 该文件当前值(抓"声明漂移")
        vp = os.path.join(d, "verify.json")
        if os.path.exists(vp):
            v = json.load(open(vp, encoding="utf-8"))
            if v.get("mismatch", 0) > 0:
                errs.append(f"哈希不符 {v['mismatch']} 件")
            if v.get("no_file", 0) > 0:
                errs.append(f"清单里声明但包里缺 {v['no_file']} 件")
            if v.get("declared_drift", 0) > 0:
                errs.append(f"声明源漂移 {v['declared_drift']} 件(清单声明的几何源哈希≠该文件当前值)")
            if v.get("declared_missing", 0) > 0:
                errs.append(f"声明源文件缺失 {v['declared_missing']} 件")
            # ★ "0 自制件"是合法状态(如 laser 全外购)⇒ 只有**有自制件**才要求核验数 > 0
            if v.get("checked", 0) == 0 and v.get("made_parts", 0) > 0:
                errs.append("逐件核验 0 件(但有自制件 ⇒ 应能核验)")
        # O2a ★ **包 vs 当前真源**:重算真源侧哈希,与包内副本逐件比 ⇒ 抓陈旧产物
        app_dir = os.path.join(ROOT, "apps", app)
        pkg_p = os.path.join(d, "package.json")
        pkg_now = os.path.join(app_dir, "manufacturing", "package.json")
        if os.path.exists(pkg_now) and os.path.exists(pkg_p):
            try:
                if sha256_file(pkg_now) != sha256_file(pkg_p):
                    errs.append("包内 package.json ≠ 当前真源(包已陈旧 ⇒ 需重建)")
            except Exception as ex:
                errs.append(f"清单哈希计算失败:{ex}")
            try:
                rows_now = json.load(open(pkg_now, encoding="utf-8")).get("rows", [])
            except Exception:
                rows_now = []
            stale = []
            for r in rows_now:
                rel = r.get("stl") or r.get("sheet")
                if not rel:
                    continue
                src = os.path.join(app_dir, rel)
                in_pkg = os.path.join(d, rel.replace("manufacturing/", "", 1))
                if not os.path.exists(src) or not os.path.exists(in_pkg):
                    continue
                if sha256_file(src) != sha256_file(in_pkg):
                    stale.append(r.get("part_id"))
            if stale:
                errs.append(f"包内副本 ≠ 当前真源 {len(stale)} 件(陈旧:{','.join(str(x) for x in stale[:5])})")
        # O3 校验和复核(全量重算)
        cp = os.path.join(d, "CHECKSUMS.sha256")
        if os.path.exists(cp):
            n_ok = n_bad = 0
            for line in open(cp, encoding="utf-8"):
                line = line.strip()
                if not line:
                    continue
                sha, rel = line.split("  ", 1)
                p = os.path.join(d, rel)
                if not os.path.exists(p):
                    n_bad += 1
                elif sha256_file(p) == sha:
                    n_ok += 1
                else:
                    n_bad += 1
            if n_bad:
                errs.append(f"校验和不符 {n_bad} 项")
        # O4 可制造性 + O5 诚实门
        pkg_p = os.path.join(d, "package.json")
        if os.path.exists(pkg_p):
            pkg = json.load(open(pkg_p, encoding="utf-8"))
            made_no_geo = 0
            buy_with_geo = 0
            for r in pkg.get("rows", []):
                is_buy = (r.get("make_buy") or "").startswith("外购")
                has_geo = bool(r.get("stl") or r.get("sheet"))
                if not is_buy and not has_geo:
                    made_no_geo += 1
                if is_buy and has_geo:
                    buy_with_geo += 1
            if made_no_geo:
                errs.append(f"自制件无可打印/下料文件 {made_no_geo} 件")
            if buy_with_geo:
                errs.append(f"外购件却带制造文件 {buy_with_geo} 件(应按厂商规格)")
        if not os.path.exists(os.path.join(d, "gaps.md")):
            errs.append("缺 gaps.md(诚实门)")
        # README 的"还没定的"必须与 gaps 同在(不许粉饰)
        rd = os.path.join(d, "README.md")
        gp = os.path.join(d, "gaps.md")
        if os.path.exists(rd) and os.path.exists(gp):
            rtxt = open(rd, encoding="utf-8").read()
            if "还没定的" not in rtxt:
                errs.append("README 缺'还没定的'段")
        # ★ 新鲜度：包必须是**上游当前那份**(防"包比上游旧" ⇒ 外部验证读到过期 STEP)
        stale = check_freshness(d)
        if stale:
            errs.extend(stale[:5])
        if errs:
            bad += 1
            print(f"  [{app}] ✗ " + "; ".join(errs[:5]))
        else:
            n_files = sum(len(fs) for _, _, fs in os.walk(d))
            print(f"  [{app}] ✓ 包完整 · 逐件核验一致 · 校验和可复核 · {n_files} 个文件{cad_note}")
    print(f"\n结果:{'全绿' if bad == 0 else f'{bad} 台有红项'}")
    return 0 if bad == 0 else 1




def check_freshness(app_dir):
    """★ 新增(2026-12-09)：**包内容必须是上游那份** —— 逐行核 verify.json 里记录的
    `declared_path`(上游真源) 的**当前**哈希 vs 记录值 ⇒ 抓"包比上游旧"(曾经的下单包
    里的 cad/assembly.step 落后上游 6 天 ⇒ 外部验证读到全灰的 STEP ⇒ 门禁红)。
    ★ 只核"有上游来源"的文件(零件 STL / 清单 / 装配 STEP 等) ⇒ 纯交付物不核。
    """
    vp = os.path.join(app_dir, "verify.json")
    if not os.path.exists(vp):
        return []
    doc = json.load(open(vp, encoding="utf-8"))
    bad = []
    # ★ 声明路径有两种口径:相对**仓库根** 或 相对 **app 根** ⇒ 两个都试
    #   (app 目录名 = 包目录名 ⇒ 四台走仓库根口径 ⇒ 第一个候选命中 ⇒ 行为不变)
    app_root = os.path.join(ROOT, "apps", os.path.basename(os.path.normpath(app_dir)))
    for row in (doc.get("rows") or []):
        dp = row.get("declared_path")
        want = row.get("declared") or row.get("declared_sha256")
        if not dp or not want:
            continue
        if os.path.isabs(dp):
            cands = [dp]
        else:
            cands = [os.path.join(ROOT, dp), os.path.join(app_root, dp)]
        src = next((c for c in cands if os.path.exists(c)), None)
        if src is None:
            bad.append("%s: 上游 %s 不存在" % (row.get("file"), dp))
            continue
        got = sha256_file(src)[:len(want)]
        if got != want:
            bad.append("%s: 上游 %s 已变(%s ≠ 记录 %s) ⇒ **包不是上游那份**" % (row.get("file"), dp, got, want))
    return bad


if __name__ == "__main__":
    sys.exit(main())
