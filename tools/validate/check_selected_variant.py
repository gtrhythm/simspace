#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C5 · **所选变体的判据必须全过** —— "我们真要造的那台"能不能过判据,机器说了算。

> **为什么要有这一项**：变体一旦选定,它就是**这台设备的定义**。
> 以前"选型"只是文档里的一句话 ⇒ 没有任何机检保证**造的那台**判据成立。
> 本检查把这条纪律变成机检：
>   ① 所选变体必须**在变体表里**(不许写个不存在的 id)
>   ② 所选变体必须**有判据产物**(不然就是"造了但没验")
>   ③ 所选变体的判据**逐条必须成立**(有"不成立" ⇒ 红 ⇒ 不能造这台)
>
> **未记录所选变体 ⇒ 不算红**(那是待人拍板,不是缺陷)—— 但**必须显示**,不许悄悄跳过。
>
> 判据的阈值与"过没过"**全部从产物读**(app 的 results.json / 内核信封记录) ⇒ 本工具不编判据。

用法: python3 tools/validate/check_selected_variant.py
退出码: 0 = 无红项; 1 = 有红
"""
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json;对账:缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)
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
PASS_CONCL = ("成立", "pass", "ok", "true", "是", "通过")


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def variant_ids(app):
    d = os.path.join(ROOT, "apps", app, "variants")
    out = []
    if os.path.isdir(d):
        out = [f[:-5] for f in sorted(os.listdir(d))
               if f.endswith(".json") and f != "index.json"]
    return out


def judge(app, vid):
    """取该变体的判据 ⇒ (rows, 来源)。rows: [(id, value, ok, 说明, margin)]"""
    # ① app 自带结果文件(coffee)
    res = load(os.path.join(ROOT, "apps", app, "run", "out", "results.json"))
    if isinstance(res, dict) and isinstance(res.get(vid), dict):
        crits = res[vid].get("criteria")
        if isinstance(crits, list) and crits:
            return [(c.get("id") or "?", c.get("value"), c.get("ok"),
                     c.get("note") or "", c.get("margin")) for c in crits], "run/out/results.json"
    # ② 内核信封:<变体>.<判据>.envelope.json
    rows = []
    files = sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out",
                                          "%s.*.envelope.json" % vid)))
    for p in files:
        env = load(p) or {}
        for rec in (env.get("records") or []):
            concl = str(rec.get("conclusion") or rec.get("verdict") or "").strip()
            ok = any(concl.lower() == x.lower() for x in PASS_CONCL) or concl.startswith("成立")
            w = rec.get("witness") or {}
            rows.append((rec.get("criterion_id") or rec.get("criterion") or "?",
                         w.get("value"), ok, concl, w.get("margin")))
    if rows:
        return rows, "run/out/%s.*.envelope.json(%d)" % (vid, len(files))
    return [], ""


def variant_product_coverage(app):
    """该 app 的判据产物**能不能按变体归属** ⇒ (可归属?, 命中变体数, 变体总数)。
    ★ 只有**每个变体都有**按变体命名的判据产物 ⇒ 才算"可按变体归属";
      否则(例如 laser 的产物按**场景**命名、只有少数名字与变体重名)⇒ **不能**归属 ⇒ 不判红。"""
    d = os.path.join(ROOT, "apps", app, "run", "out")
    ids = variant_ids(app)
    if not os.path.isdir(d) or not ids:
        return False, 0, len(ids)
    hit = set()
    for f in os.listdir(d):
        if not f.endswith(".envelope.json"):
            continue
        head = f.split(".")[0]
        if head in ids:
            hit.add(head)
    return (len(hit) == len(ids)), len(hit), len(ids)


def selftest():
    """★ 负向测试：证明本检查**真的会因为判据不成立而红**(不是恒过)。
    在**临时目录**里造一份最小副本,不动真源。"""
    import shutil
    import tempfile
    app = "coffee-switch-actuator"
    tmp = tempfile.mkdtemp(prefix="c5-selftest.")
    try:
        for sub in ("catalog", "variants", "run"):
            s = os.path.join(ROOT, "apps", app, sub)
            d = os.path.join(tmp, "apps", app, sub)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copytree(s, d, dirs_exist_ok=True)
        # 工具源码也复制过去(⇒ 自测跑的是与生产同一份代码)
        shutil.copytree(os.path.join(ROOT, "tools", "package"),
                        os.path.join(tmp, "tools", "package"), dirs_exist_ok=True)
        # ★ **app 清单:临时副本要配一份「与副本相符」的清单**(2026-12-27 修)
        #   清单化之后,加载器有「清单里写了但磁盘上没有 ⇒ 报红」的对账规则 ⇒
        #   而临时副本**只拷了一台** ⇒ 若照抄真仓清单(四台)⇒ ⇒ 对账必然报红 ⇒ ⇒
        #   ⇒ 「判据全过的变体 J 应绿」被误判成红 ⇒ ⇒ **自测场景与清单规则天然冲突**。
        #   ⇒ 正确做法:临时副本就是一个小仓 ⇒ ⇒ **给它写一份只列这一台的清单**
        #   ⇒ ⇒ 于是它跑的仍然是**生产同一条路径**(读清单 + 磁盘扫描 + 对账)。
        os.makedirs(os.path.join(tmp, "tools"), exist_ok=True)
        with open(os.path.join(tmp, "tools", "apps.json"), "w", encoding="utf-8") as fh:
            json.dump({"apps": [app],
                       "note": "C5 负向自测的临时副本清单(只列被拷贝的那台)"},
                      fh, ensure_ascii=False, indent=1)
        # 同理:app_registry.py 本身
        _reg = os.path.join(ROOT, "tools", "app_registry.py")
        if os.path.exists(_reg):
            shutil.copy2(_reg, os.path.join(tmp, "tools", "app_registry.py"))
        sel = os.path.join(tmp, "apps", app, "catalog", "selected_variant.json")

        def run_with(vid):
            if vid is None:
                if os.path.exists(sel):
                    os.remove(sel)
            else:
                with open(sel, "w", encoding="utf-8") as fh:
                    json.dump({"schema": "simspace-selected-variant/1.0", "app": app,
                               "selected": vid, "decided_by": "selftest"}, fh)
            env = dict(os.environ)
            env["SIMSPACE_ROOT"] = tmp
            import subprocess
            p = subprocess.run([sys.executable, os.path.abspath(__file__)],
                               capture_output=True, text=True, env=env)
            # ★ **stderr 也要带回来**(2026-12-27 修):失败时把原因打印出来
            #   ⇒ 上一轮「J 应绿却红了」就是**因为 stderr 被吞** ⇒ ⇒ 查了半小时。
            if p.returncode != 0 and p.stderr.strip():
                print("    (stderr)%s" % p.stderr.strip()[:600])
            return p.returncode, p.stdout

        rc_bad, out_bad = run_with("K-belt2to1-screw-stepper")   # 判据不成立
        rc_ok, out_ok = run_with("J-belt-stepper40t-slide")      # 判据全过
        rc_ghost, out_ghost = run_with("NO-SUCH-VARIANT")         # 不存在的变体
        ok = True
        if rc_bad == 0:
            print("  ✗ 负向测试失败:选了判据不成立的变体 K ⇒ 门禁仍绿(应红)")
            ok = False
        else:
            print("  ✓ 负向测试:判据不成立的变体 K ⇒ 报红(退出码 %d)" % rc_bad)
        if rc_ok != 0:
            print("  ✗ 负向测试失败:判据全过的变体 J ⇒ 门禁红了(应绿)")
            ok = False
        else:
            print("  ✓ 负向测试:判据全过的变体 J ⇒ 放行(退出码 0)")
        if rc_ghost == 0:
            print("  ✗ 负向测试失败:不存在的变体 ⇒ 门禁仍绿(应红)")
            ok = False
        else:
            print("  ✓ 负向测试:不存在的变体 ⇒ 报红(退出码 %d)" % rc_ghost)
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    if "--selftest" in sys.argv:
        print("== C5 负向测试(证明门禁会红)==")
        return selftest()
    # ★ 判定口径**只用生产脚本写的那份产物**(不自己另立一套)⇒ 与 app 的判据汇总同源
    _pkg_dir = os.path.join(ROOT, "tools", "package")
    if not os.path.isdir(_pkg_dir):
        # 演练/自测时 ROOT 是副本 ⇒ 用本脚本所在仓库的 tools/package(同一份代码)
        _pkg_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "package")
    sys.path.insert(0, _pkg_dir)
    try:
        import select_variant as SV
    except Exception as ex:
        print("★ 判据读取器不可用(%s)⇒ 判不了 ⇒ 按红处理" % ex)
        return 1

    print("== C5 · 所选变体的判据(造的那台必须过判据)==")
    bad = 0
    pending = 0
    for app in APPS:
        sel_path = os.path.join(ROOT, "apps", app, "catalog", "selected_variant.json")
        doc = load(sel_path) or {}
        vid = doc.get("selected") or ""
        ids = SV.variants(app).keys()
        base = SV.baseline_variant(app)
        if vid and vid not in ids:
            print("  [%s] ✗ 所选变体 %s **不在变体表里**(有:%s)"
                  % (app, vid, ", ".join(sorted(ids))))
            bad += 1
            continue
        if not vid:
            # ★ 没记所选变体 ⇒ **按基线判**(基线 = 今天这台机器)⇒ 判据不过就是真缺口
            vid = base
            note = "（未记录所选变体 ⇒ 按**基线**判）"
        else:
            note = ""
        if not vid:
            print("  [%s] — 没有变体表(该 app 不用变体机制)" % app)
            pending += 1
            continue
        rows, src = SV.judge(app, vid)
        if not rows:
            # ★ 判据产物缺失:**该 app 别的变体有 ⇒ 归属约定存在 ⇒ 这一台缺就是真缺口 ⇒ 红**
            others = 0
            for ov in SV.variants(app):
                if ov == vid:
                    continue
                orows, _ = SV.judge(app, ov)
                if orows:
                    others += 1
            if others:
                print("  [%s] ✗ %s **没有判据产物**(该 app 另有 %d 个变体有判据产物 ⇒ 归属约定存在,"
                      "这一台是缺跑)⇒ 无法证明实物能过判据 ⇒ 不能下单" % (app, vid, others))
                bad += 1
            else:
                print("  [%s] ! %s 的判据产物**无法按变体归属**(该 app 没有任何变体能对到判据产物)"
                      "⇒ 暂不能据此证明实物过判据(需补变体→判据产物的映射)" % (app, vid))
                pending += 1
            continue
        n_bad = [r for r in rows if r[2] is False]
        if n_bad:
            sys_bad, own_bad, _ = SV.split_failures(app, vid, rows)
            kind = ("**设备级缺口**(基线也不成立)" if sys_bad else "变体特有")
            print("  [%s] ✗ %s 判据 %d 条 · **不成立 %d 条** ⇒ 造出来过不了自己的判据%s"
                  % (app, vid, len(rows), len(n_bad), note))
            for cid, val, ok, nt, mg in n_bad[:6]:
                print("        %-22s %s" % (cid, (nt or "")[:56]))
            print("        ⇒ %s:%s" % (kind, ",".join(sys_bad or own_bad)))
            bad += 1
        else:
            print("  [%s] ✓ %s 判据 %d 条**全过**(来源 %s)%s" % (app, vid, len(rows), src, note))
    print()
    print("结果:%s(待补判据归属 %d 台 · 红项 %d)"
          % ("全绿" if bad == 0 else "有红", pending, bad))
    if bad:
        print("★ 判据不成立 ⇒ 该设备不能按当前选型下单制造(缺口已登记在 apps/<app>/manufacturing/gaps.md)")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
