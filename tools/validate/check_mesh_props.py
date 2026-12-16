#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**几何→物理参数导出门禁** —— 网格真值必须可追溯、必须保守、必须与盘上字节一致。

★ **为什么要有（2026-12-16 查实的事实链）**:
  ① 四个主 app 的成员 `pose.position` **几乎全是 (0,0,0)** ⇒ **内核眼里的零件全堆在原点**;
  ② 全仓 `bounds` 声明数 = **0** ⇒ 接触候选筛选走的是「没有包围信息 ⇒ 永远进候选」这条**安全默认**;
  ③ 于是接触几何（脚长/脚棱圆角/曲率半径）是**人手填的属性**,网格的真实外形完全不参与物理。
  ⇒ 本门禁是这条链的**第一块地基**:把「几何真源算出来的量」固化成**可追溯的数据**,
     并保证它 ① 与盘上网格字节一致 ② **保守**(外接球必包住真几何 ⇒ 将来用它做候选筛选不会漏检)
     ③ 与手填值**并列显形**(差异登记,不擅自接管物理值 ⇒ 采信哪个是**人的决定**)。

★ **本门禁判红的四件事**:
  - `catalog/mesh-props.json` 缺失 ⇒ 红(导出件必须入库,否则几何真值无处可查)
  - 导出值与**重算值**不一致(逐项,容差 1e-9)⇒ 红(导出件漂移)
  - 外接球**包不住**网格顶点 ⇒ 红(这个球将来会被用作包围信息 ⇒ 包不住 = 会漏检)
  - 网格 sha256 与盘上字节不一致 ⇒ 红(几何改了但导出没更新)

★ **本门禁不判红、只登记的事**:
  - **手填值 vs 网格真值的差异**(质量/惯量/接触几何)⇒ 登记 ⇒ 采信哪个由人裁决
  - 密度/映射**不可判定**的成员 ⇒ 登记「不可判定」⇒ **不猜、不兜底**

用法: python3 tools/validate/check_mesh_props.py [--app <dir>]... [--json <报告>] [--selftest]
退出码: 0 全绿 · 1 有红项
"""
import json
import math
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
import mesh_props_export as mpe  # noqa: E402

APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
TOL = 1e-9
# ★ 体积离散化误差的登记阈值:网格三角面是**低模近似** ⇒ 网格算的体积必然与特征树解析体积有差。
#   差 >1% ⇒ 这个件的**体积/惯量不能直接当物理真值用**(惯量对形状更敏感)⇒ 必须显式登记。
VOL_GAP_RATIO = 0.01


def geometry_gaps(truth):
    """几何质量缺口集合 = {成员: 原因}。

    缺口有两类(都**不是**工具的错,是几何本身的性质):
      - **非水密网格**:壳体/开口件 ⇒ 散度定理算不出真实体积 ⇒ 体积与惯量不可信;
      - **体积离散误差 > 1%**:网格是低模近似 ⇒ 与特征树解析体积差太多。
    """
    gaps = {}
    for sp_name, sp in sorted((truth.get("spaces") or {}).items()):
        for mid, e in sorted(sp["members"].items()):
            if e.get("kind") != "asset-mesh":
                continue
            reasons = []
            if e.get("watertight") is False:
                reasons.append("非水密网格(边界边 %s)" % e.get("boundary_edges"))
            rel = e.get("volume_rel_diff")
            if rel is not None and rel > VOL_GAP_RATIO:
                reasons.append("体积离散误差 %.1f%%" % (rel * 100))
            if reasons:
                gaps["%s/%s" % (sp_name, mid)] = reasons
    return gaps


def _num_close(a, b, tol=TOL):
    if a is None or b is None:
        return a == b
    return abs(float(a) - float(b)) <= tol


def _member_geometry_points(app_dir, member):
    kind, payload = mpe.member_geometry(app_dir, member)
    return kind, payload


def check_app(app_dir, report):
    app = os.path.basename(os.path.abspath(app_dir))
    props_path = os.path.join(app_dir, "catalog", "mesh-props.json")
    bad = 0
    if not os.path.exists(props_path):
        print("  [FAIL] %s: 缺 catalog/mesh-props.json ⇒ 几何真值无处可查(先跑 "
              "tools/package/mesh_props_export.py --app %s --write)" % (app, app))
        return 1
    stored = json.load(open(props_path, encoding="utf-8"))
    truth = mpe.export_app(app_dir)
    # ---- ① 逐项对照(漂移检测) ----
    for sp_name, sp_truth in sorted((truth.get("spaces") or {}).items()):
        sp_stored = (stored.get("spaces") or {}).get(sp_name)
        if sp_stored is None:
            print("  [FAIL] %s/%s: 导出件里没有这个空间 ⇒ 漂移" % (app, sp_name))
            bad += 1
            continue
        for mid, e_truth in sorted(sp_truth["members"].items()):
            e_stored = (sp_stored.get("members") or {}).get(mid)
            if e_stored is None:
                print("  [FAIL] %s/%s/%s: 导出件缺该成员 ⇒ 漂移" % (app, sp_name, mid))
                bad += 1
                continue
            if e_truth.get("kind") != e_stored.get("kind"):
                print("  [FAIL] %s/%s/%s: 来源类型不一致(%s vs %s)" % (
                    app, sp_name, mid, e_truth.get("kind"), e_stored.get("kind")))
                bad += 1
                continue
            if e_truth.get("kind") in ("asset-mesh", "envelope(box)"):
                for key in ("radius",):
                    if not _num_close(e_truth.get(key), e_stored.get(key)):
                        print("  [FAIL] %s/%s/%s: %s 与重算不一致(%s vs %s)⇒ 导出件漂移" % (
                            app, sp_name, mid, key, e_truth.get(key), e_stored.get(key)))
                        bad += 1
                for key in ("bbox_center", "bbox_size"):
                    a, b = e_truth.get(key), e_stored.get(key)
                    if not a or not b or len(a) != len(b) or any(
                            not _num_close(x, y) for x, y in zip(a, b)):
                        print("  [FAIL] %s/%s/%s: %s 与重算不一致 ⇒ 导出件漂移" % (
                            app, sp_name, mid, key))
                        bad += 1
    # ---- ② 包含性(不漏检的地基) + ③ 哈希一致 ----
    n_bounded = 0
    n_unbounded = 0
    for sp_name, sp_truth in sorted((truth.get("spaces") or {}).items()):
        sp_path = os.path.join(ROOT, sp_truth["path"])
        if not os.path.exists(sp_path):
            continue
        doc = json.load(open(sp_path, encoding="utf-8"))
        for m in doc.get("members", []):
            mid = m["id"]
            kind, payload = _member_geometry_points(app_dir, m)
            if kind not in ("asset-mesh", "envelope(box)"):
                n_unbounded += 1
                continue
            n_bounded += 1
            pts = payload["points"]
            c, r, _ = mpe.sphere_from_points(pts)
            worst = max(math.dist(p, c) for p in pts)
            if worst > r * (1 + 1e-12) + 1e-15:
                print("  [FAIL] %s/%s/%s: 外接球**包不住**网格顶点(最远 %.12g > r %.12g)⇒ "
                      "将来用作包围信息会漏检" % (app, sp_name, mid, worst, r))
                bad += 1
            if kind == "asset-mesh":
                path = os.path.join(app_dir, payload["path"])
                if os.path.exists(path):
                    live = mpe.sha256_file(path)
                    e = (stored.get("spaces", {}).get(sp_name, {}).get("members", {})
                         .get(mid, {}))
                    if e.get("sha256") and e["sha256"] != live:
                        print("  [FAIL] %s/%s/%s: 网格 sha256 与盘上字节不一致 ⇒ 几何改了但导出没更新"
                              % (app, sp_name, mid))
                        bad += 1
    # ---- ③b 空间定义里的 bounds 必须与重算一致(内核**装载期**直接用它 ⇒ 漂移=物理错) ----
    n_bound = 0
    for sp_name, sp_truth in sorted((truth.get("spaces") or {}).items()):
        sp_path = os.path.join(ROOT, sp_truth["path"])
        if not os.path.exists(sp_path):
            continue
        doc = json.load(open(sp_path, encoding="utf-8"))
        for m in doc.get("members", []):
            e_truth = (sp_truth.get("members") or {}).get(m["id"]) or {}
            bl = e_truth.get("bounds_local")
            got = m.get("bounds")
            if not bl and not got:
                continue
            if bl and not got:
                print("  [FAIL] %s/%s/%s: 空间定义里**缺 bounds** ⇒ 候选筛选退化回「全进候选」"
                      % (app, sp_name, m["id"]))
                bad += 1
                continue
            if got and not bl:
                print("  [FAIL] %s/%s/%s: 空间定义里有 bounds 但**重算不出来** ⇒ 几何真源与空间脱节"
                      % (app, sp_name, m["id"]))
                bad += 1
                continue
            want_c, want_r = bl["center"], float(bl["radius"])
            gc = got.get("center") or []
            gr = got.get("radius")
            if len(gc) != 3 or not _num_close(gr, want_r) or any(
                    not _num_close(x, y) for x, y in zip(gc, want_c)):
                print("  [FAIL] %s/%s/%s: 空间里的 bounds 与重算不一致(重算 center=%s r=%.9g)⇒ "
                      "**漂移**(内核会拿它做候选筛选)" % (
                          app, sp_name, m["id"], [round(v, 6) for v in want_c], want_r))
                bad += 1
            else:
                n_bound += 1
    # ---- ④ 几何质量缺口必须**显式登记**(缺陷不许藏) ----
    gaps = geometry_gaps(truth)
    fid_path = os.path.join(app_dir, "catalog", "fidelity.json")
    registered = {}
    if os.path.exists(fid_path):
        fid = json.load(open(fid_path, encoding="utf-8"))
        reg = fid.get("mesh_geometry_gaps") or {}
        if isinstance(reg, dict):
            registered = set(reg.get("members") or [])
        elif isinstance(reg, list):
            registered = set(reg)
    missing = sorted(set(gaps) - registered)
    extra = sorted(registered - set(gaps))
    if missing:
        print("  [FAIL] %s: %d 件几何质量缺口**未登记**(非水密 / 体积离散误差>1%%)⇒ "
              "缺陷不许藏 ⇒ 请写进 catalog/fidelity.json 的 mesh_geometry_gaps.members" % (app, len(missing)))
        for key in missing[:4]:
            print("      · %s: %s" % (key, " · ".join(gaps[key])))
        bad += 1
    if extra:
        print("  [FAIL] %s: fidelity.json 登记了 %d 件**已不存在**的几何缺口 ⇒ 登记要跟着事实更新"
              % (app, len(extra)))
        for key in extra[:4]:
            print("      · %s" % key)
        bad += 1
    if gaps and not missing and not extra:
        print("  %s: ✓ %d 件几何质量缺口**已登记且数字一致**(%s)" % (
            app, len(gaps), " · ".join("%s:%s" % (k.split("/")[-1], "".join(v)[:26])
                                       for k, v in list(gaps.items())[:2])))
    # ---- ⑤ 手填值 vs 网格真值(登记,不判红) ----
    mass_rows = mass_comparison(app_dir, truth)
    groups = {}
    for r in mass_rows:
        groups.setdefault(r["判定"], []).append(r)
    undetermined = groups.get("不可判定", [])
    differ = groups.get("差异", [])
    agree = groups.get("一致", [])
    untrusted = groups.get("不可信", [])
    report.setdefault("mass_comparison", {})[app] = mass_rows
    print("  %s: 质量对照 %d 个(一致 %d · 差异 %d · 体积不可信 %d · 不可判定 %d) · 有包围球成员 %d · 无几何 %d"
          % (app, len(mass_rows), len(agree), len(differ), len(untrusted),
             len(undetermined), n_bounded, n_unbounded))
    for row in differ[:4]:
        print("      · [登记] %s: 手填 %s vs 网格真值 %s(差 %s%%)⇒ **待人工裁决**" % (
            row["成员"], row["手填"], row["真值"], row["相对差%"]))
    for row in untrusted[:4]:
        print("      · [登记] %s: 手填 %s vs 网格真值 %s(差 %s%%)· 网格**非水密** ⇒ 体积不可信" % (
            row["成员"], row["手填"], row["真值"], row["相对差%"]))
    if undetermined:
        reasons = {}
        for r in undetermined:
            reasons.setdefault(r.get("原因", "?"), []).append(r["成员"])
        for reason, members in sorted(reasons.items(), key=lambda kv: -len(kv[1]))[:3]:
            print("      · [登记] %d 个不可判定(%s)例:%s" % (len(members), reason, ", ".join(members[:3])))
    if bad:
        print("  %s: ✗ %d 项红" % (app, bad))
    else:
        print("  %s: ✓ 导出值与重算一致 · 外接球保守 · 网格字节一致" % app)
    return bad


def _density_lookup(app_dir):
    """{可匹配的键(小写) → 密度 kg/m³};找不到就空 ⇒ **不猜**"""
    out = {}
    cat = os.path.join(app_dir, "catalog")
    if not os.path.isdir(cat):
        return out
    for name in sorted(os.listdir(cat)):
        if not name.endswith(".json"):
            continue
        try:
            doc = json.load(open(os.path.join(cat, name), encoding="utf-8"))
        except Exception:
            continue
        items = []
        if isinstance(doc, dict):
            for key in ("parts", "items"):
                if isinstance(doc.get(key), list):
                    items = doc[key]
                    break
        for it in items:
            if not isinstance(it, dict):
                continue
            dens = None
            for key in ("density_kg_per_m3", "density_kg_m3", "density"):
                if isinstance(it.get(key), (int, float)):
                    dens = float(it[key])
                    break
            if dens is None:
                continue
            for key in ("id", "name", "member_id", "part_id"):
                v = it.get(key)
                if isinstance(v, str) and v:
                    out[v.strip().lower()] = dens
    return out


def mass_comparison(app_dir, truth):
    """手填 mass vs 网格体积×密度 ⇒ 登记行(判定 = 一致/差异/不可判定)"""
    rows = []
    dens = _density_lookup(app_dir)
    spaces = truth.get("spaces") or {}
    for sp_name, sp_truth in sorted(spaces.items()):
        sp_path = os.path.join(ROOT, sp_truth["path"])
        if not os.path.exists(sp_path):
            continue
        doc = json.load(open(sp_path, encoding="utf-8"))
        for m in doc.get("members", []):
            mid = m["id"]
            attrs = m.get("attrs") or {}
            hand = None
            for key in ("mass", "mass_kg"):
                v = attrs.get(key)
                if isinstance(v, dict) and isinstance(v.get("value"), (int, float)):
                    hand = float(v["value"])
                    break
            e = sp_truth["members"].get(mid) or {}
            vol = e.get("volume_m3")
            if hand is None:
                rows.append({"成员": mid, "判定": "不可判定", "原因": "空间里没有手填质量"})
                continue
            if vol is None:
                rows.append({"成员": mid, "判定": "不可判定", "原因": "网格没有解析体积(只有bbox)"})
                continue
            mat = None
            for mkey in ("material", "frame_material", "part_material", "mat"):
                cand = attrs.get(mkey)
                if isinstance(cand, dict) and isinstance(cand.get("value"), str):
                    mat = cand
                    break
            mat_v = mat.get("value") if isinstance(mat, dict) else None
            d = None
            if isinstance(mat_v, str):
                d = dens.get(mat_v.strip().lower())
                if d is None:
                    for key, val in dens.items():
                        if key and key in mat_v.strip().lower():
                            d = val
                            break
            if d is None:
                rows.append({"成员": mid, "判定": "不可判定",
                             "原因": "材料 %r 在 catalog 里查不到密度" % mat_v})
                continue
            calc = vol * d
            rel = abs(calc - hand) / hand * 100.0 if hand else 0.0
            # ★ 非水密网格 ⇒ 散度定理给的体积**不是真实体积**(壳体/开口件)⇒ 该行标"不可信"
            geo = "非水密(体积不可信)" if e.get("watertight") is False else "水密"
            verdict = "不可信" if e.get("watertight") is False else (
                "一致" if rel <= 10.0 else "差异")
            rows.append({"成员": mid, "判定": verdict, "几何": geo,
                         "手填": "%.6g kg" % hand, "真值": "%.6g kg" % calc,
                         "相对差%": round(rel, 2), "密度 kg/m³": d, "体积 m³": vol})
    return rows


def selftest():
    """负向自证:改坏导出值 ⇒ 门禁必须红;改坏 sha256 ⇒ 必须红。"""
    print("== --selftest:负向自证(改坏导出件 ⇒ 必须红)==")
    import shutil
    import tempfile
    app_dir = os.path.join(ROOT, "apps", "lab-thermal")
    tmp = tempfile.mkdtemp(prefix="meshprops-selftest-")
    try:
        shutil.copytree(app_dir, os.path.join(tmp, "lab-thermal"))
        work = os.path.join(tmp, "lab-thermal")
        props = os.path.join(work, "catalog", "mesh-props.json")
        if not os.path.exists(props):
            print("[FAIL] selftest · 缺少 lab-thermal/catalog/mesh-props.json(先跑导出器 --write)")
            return 1
        doc = json.load(open(props, encoding="utf-8"))
        sp = sorted(doc["spaces"])[0]
        mids = sorted(doc["spaces"][sp]["members"])
        target = None
        for mid in mids:
            if doc["spaces"][sp]["members"][mid].get("kind") == "asset-mesh":
                target = mid
                break
        if target is None:
            print("[FAIL] selftest · 没有 asset-mesh 成员可测")
            return 1
        entry = doc["spaces"][sp]["members"][target]
        # 破坏①:半径改小 ⇒ 与重算不一致 ⇒ 红
        original = entry.get("radius")
        entry["radius"] = (original or 1.0) * 0.5
        json.dump(doc, open(props, "w", encoding="utf-8"), ensure_ascii=False)
        rep = {}
        bad = check_app(work, rep)
        ok1 = bad > 0
        print("[%s] selftest · 半径被改小 ⇒ 门禁报红" % ("PASS" if ok1 else "FAIL"))
        # 破坏②:哈希改错 ⇒ 红
        entry["radius"] = original
        if entry.get("sha256"):
            entry["sha256"] = "0" * 64
            json.dump(doc, open(props, "w", encoding="utf-8"), ensure_ascii=False)
            rep2 = {}
            bad2 = check_app(work, rep2)
            ok2 = bad2 > 0
        else:
            ok2 = False
        print("[%s] selftest · 网格 sha256 被改错 ⇒ 门禁报红" % ("PASS" if ok2 else "FAIL"))
        # 还原后必须绿
        shutil.copy(os.path.join(app_dir, "catalog", "mesh-props.json"), props)
        rep3 = {}
        bad3 = check_app(work, rep3)
        ok3 = bad3 == 0
        print("[%s] selftest · 还原后 ⇒ 门禁绿" % ("PASS" if ok3 else "FAIL"))
        return 0 if (ok1 and ok2 and ok3) else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    args = sys.argv[1:]
    if "--selftest" in args:
        return selftest()
    apps = []
    out = None
    i = 0
    while i < len(args):
        if args[i] == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
            i += 2
        elif args[i] == "--json" and i + 1 < len(args):
            out = args[i + 1]
            i += 2
        else:
            i += 1
    if not apps:
        apps = [os.path.join(ROOT, "apps", a) for a in APPS]
    print("== 几何→物理参数导出门禁(网格真值可追溯 · 保守 · 与盘上字节一致)==")
    report = {"schema": "simspace-mesh-props-gate/1.0"}
    bad = 0
    for app_dir in apps:
        bad += check_app(app_dir, report)
    if out:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("报告:%s" % out)
    print("\n结果:%s" % ("全绿(几何真值一致 · 保守 · 字节可追溯;差异已登记待裁决)" if bad == 0
                          else "%d 项红" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
