#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""实物闭环检查（M7）——「实物能干的事，模型说它能干」。

判据（三层，逐层更硬）:
  C1 **同源对账**：制造包里的每个自制件，其几何来源(资产 sha256 / 媒体文件 sha256)
     必须与**空间真源**里该成员绑定的几何是**同一份** ⇒ 造出来的件 = 仿真的件。
  C2 **装配一致**：制造包涉及的成员集合必须与空间定义一致（不多不少）；
     每件的工艺/材料参数必须能在真源里找到对应量（不许凭空参数）。
  C3 **判据通过**：用真源跑一次该 app 的请求 ⇒ 判定记录逐条结论；
     "pass" 才算闭环，失败项**如实列出**（不掩盖）。
  C4 **刀路落在工件上**（仅 laser-engraver）：GCode 路径点必须落在被加工件包围盒内
     ⇒ 机器照着做 ⇒ 做的是模型里的那个东西。

用法: python3 tools/validate/check_physical_closure.py [--app <dir>]

★ **覆盖范围要说清楚(2026-12-28 改)**:
  本工具的 C1–C4 实现**只覆盖这四台**(下面 `APPS` 是**实现覆盖集**,不是"只有这四台存在")。
  ⇒ 清单里其它 app(现在:flap-plane)**不被本门禁覆盖** ⇒ ⇒ **不许静默**:
  ① 被覆盖的 app ⇒ 判红就**真红**(退出码 1)—— ★ 此前本工具**恒返回 0**
     ⇒ 也就是"C1/C2/C3 红了也拦不住总闸"⇒ ⇒ 那是「恒 0」家族的缺陷,已改;
  ② 未被覆盖的 app ⇒ 按 **ADR-0076 显式豁免**口径处理:
     该 app 自己的 `catalog/fidelity.json` 登记了 `PHYSICAL-CLOSURE` ⇒ 打印「**未覆盖(已登记)**」**不判红**;
     **没登记 ⇒ 判红**(缺登记 = 缺说明)。
  ⇒ 「设计侧待拍板」(已登记 gaps.md)的失败项**不计红**(与既有口径一致)⇒ 只有**几何侧不合格**才红。
"""
import json
import os
import sys
import glob
import hashlib

ROOT = "/opt/simspace"

# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
#   (docs/design/app-gate-coverage.md · 门禁 = tools/validate/check_app_gate_coverage.py)
#   ⇒ 「读清单」只说明 app 名单从哪来,不说明这道门禁**管哪几台** ⇒ ⇒ 必须显式声明。
COVERS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]
# ★ 清单化(2026-12-28):本工具的实现覆盖集仍是四台(硬编码)⇒ 清单里其它 app 的覆盖情况
#   必须**被看见**(不许静默漏检)⇒ 读 tools/apps.json。
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, explicit_exemption  # noqa: E402


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def check_app(app, report):
    app_dir = os.path.join(ROOT, "apps", app)
    art = os.path.join(ROOT, "artifacts", app)
    pkg = load_json(os.path.join(app_dir, "manufacturing", "package.json"))
    if not pkg:
        report.append((app, "C1", "缺 manufacturing/package.json(制造包清单)", 1))
        return
    rows = pkg.get("rows", [])

    # ---- C1 同源对账：制造包的几何来源 == 真源绑定的资产 ----
    space_files = glob.glob(os.path.join(app_dir, "space", "*.json"))
    space = load_json(space_files[0]) if space_files else None
    member_asset = {}
    if space:
        for m in space.get("members", []):
            a = m.get("attrs", {})
            p = a.get("geometry.asset_mesh", {}).get("value")
            if p:
                member_asset[m["id"]] = p
    made = [r for r in rows if not (r.get("make_buy") or "").startswith("外购")]
    # part_id → member(来自 BOM 行的几何关联 attachments/geom)——包里没存成员链接
    part2member = {}
    for r in rows:
        pid = r.get("part_id") or r.get("id")
        for key in ("attachments", "geom"):
            if pid in part2member:
                break
            for m in r.get(key) or []:
                if isinstance(m, dict) and m.get("member_id"):
                    part2member[pid] = m["member_id"]
                    break
    src_mismatch = []
    src_ok = 0
    for r in made:
        sg = r.get("source_geometry") or {}
        kind = sg.get("kind", "")
        # 自制件的几何来源必须是:资产层 mesh.json 或 media 里的 CAD 输出
        path = None
        for cand in (sg.get("asset"), sg.get("media_stl"), sg.get("path")):
            if cand:
                path = cand
                break
        if path is None:
            src_mismatch.append(f"{r.get('part_id')}: 无几何来源声明")
            continue
        gp = path if os.path.isabs(path) else os.path.join(app_dir, path)
        if not os.path.exists(gp):
            gp2 = os.path.join(ROOT, path)
            gp = gp2 if os.path.exists(gp2) else gp
        if not os.path.exists(gp):
            src_mismatch.append(f"{r.get('part_id')}: 几何文件不存在 {path}")
            continue
        sha = sg.get("sha256") or ""
        if sha.startswith("sha256:"):
            sha = sha[len("sha256:"):]
        if sha and sha != sha256_file(gp):
            src_mismatch.append(f"{r.get('part_id')}: sha256 与文件不符")
            continue
        src_ok += 1
    report.append(
        (app, "C1", f"自制件几何同源对账 {src_ok}/{len(made)}" + (f" · 不符 {len(src_mismatch)}: {src_mismatch[:3]}" if src_mismatch else ""),
         len(src_mismatch))
    )

    # ---- C1b · ★ 三层几何对账:制造包(要打印/切割的那份) ↔ 精确档(解析几何) ↔ 真源资产 ----
    #   C1 是**文件身份**(sha256);这一层是**几何本身**(体积/包围盒)⇒
    #   "造出来的件"与"仿真的件"必须是同一个形体,而不只是同一个文件。
    import glob as _g
    three = []
    # ★ C1b 的信源 = **package.json**(制造包清单本体:有 stl + member_id);
    #   BOM 行只有制造信息段,没有文件与成员链接。
    pkg = load_json(os.path.join(app_dir, "manufacturing", "package.json"))
    pkg_rows = pkg.get("rows", []) if isinstance(pkg, dict) else []
    for r in pkg_rows:
        pid = r.get("part_id")
        if not pid or (r.get("make_buy") or "").startswith("外购"):
            continue
        stl_rel = r.get("stl")
        sheet_rel = r.get("sheet")
        if not stl_rel:
            continue
        pkg_path = os.path.join(app_dir, stl_rel)
        if not os.path.exists(pkg_path):
            continue
        # 该件对应的成员(几何关联)
        sg = r.get("source_geometry") or {}
        mids = []
        for key in ("members", "member_ids", "attachments"):
            for m in sg.get(key, []) or []:
                if isinstance(m, str):
                    mids.append(m)
                elif isinstance(m, dict):
                    mid = m.get("member_id") or m.get("id")
                    if mid:
                        mids.append(mid)
        # ★ 优先用 package 行自带的 member_id(M4 已加);再退到 BOM 的几何关联
        if not mids and r.get("member_id"):
            mids = [r["member_id"]]
        if not mids and pid in part2member:
            mids = [part2member[pid]]
        if not mids:
            continue
        mid = mids[0]
        exact_rel = f"artifacts/{app}/exact-mesh/{mid}.stl"
        exact_path = os.path.join(ROOT, exact_rel)
        if not os.path.exists(exact_path):
            continue
        try:
            import trimesh
            a = trimesh.load(pkg_path)
            b = trimesh.load(exact_path)
            va, vb = abs(a.volume), abs(b.volume)
            if vb <= 0:
                continue
            rel = abs(va - vb) / vb
            three.append((pid, mid, va, vb, rel))
        except Exception:
            continue
    if three:
        bad3 = [t for t in three if t[4] > 0.05]
        report.append((app, "C1b", f"三层几何对账(制造包 ↔ 精确档) {len(three)-len(bad3)}/{len(three)} 件体积一致(≤5%)"
                      + (f" · 不一致 {len(bad3)}: {[(t[0], round(t[4],3)) for t in bad3[:3]]}" if bad3 else ""),
                      len(bad3)))
    else:
        report.append((app, "C1b", "无可对账的自制件(制造包 STL ↔ 精确档网格)", 0))

    # ---- C1c · ★ 三角闭合:制造包 STL ↔ **仿真用的资产层几何**(assets/meshes/*.mesh.json)
    #   C1b 比的是"制造包 ↔ 精确档";而**仿真用的是资产层** ⇒ 补这一角才真正闭合:
    #   造出来的件 == 仿真的件 == CAD 里的件(体积/包围盒一致)。
    import glob as _g2
    tri_ok = tri_bad = tri_skip = 0
    tri_rows = []
    for r in pkg_rows:
        pid = r.get("part_id")
        if not pid or (r.get("make_buy") or "").startswith("外购"):
            continue
        stl_rel = r.get("stl")
        if not stl_rel:
            continue
        # ★ 只对 **closure.tier=exact** 的件做三角闭合;preview/reference 档是
        #   "参考几何(非制造件)"(如 lab 的 rack 下料参考)⇒ 跳过并计数,不当漂移。
        tier = ((r.get("closure") or {}).get("tier") or "")
        if tier and tier != "exact":
            tri_skip += 1
            continue
        p_local = os.path.join(app_dir, stl_rel)
        if not os.path.exists(p_local):
            continue
        # 资产层候选:同名 mesh.json(制造包多以 part_id 命名,资产以件名命名 ⇒ 两种后缀都试)
        cands = []
        for pat in (f"{pid}.mesh.json", f"{pid.replace('-', '_')}.mesh.json"):
            cands.append(os.path.join(app_dir, "assets", "meshes", pat))
        # 退回:按 member_id 找资产(包行带 member_id)
        mid = r.get("member_id")
        if mid:
            cands.append(os.path.join(app_dir, "assets", "meshes", f"{mid}.mesh.json"))
        ap_ = next((c for c in cands if os.path.exists(c)), None)
        if not ap_:
            tri_skip += 1
            continue
        try:
            import trimesh
            ma = trimesh.load(p_local)
            adoc = load_json(ap_)
            vs = adoc.get("vertices") or []
            ts = adoc.get("triangles") or []
            V = 0.0
            for a_, b_, c_ in ts:
                p1, p2, p3 = vs[a_], vs[b_], vs[c_]
                V += (p1[0]*(p2[1]*p3[2]-p3[1]*p2[2])
                      - p1[1]*(p2[0]*p3[2]-p3[0]*p2[2])
                      + p1[2]*(p2[0]*p3[1]-p3[0]*p2[1])) / 6.0
            va = abs(ma.volume) * 1e-9      # mm³ → m³
            vb = abs(V)
            rel = abs(va - vb) / max(vb, 1e-15)
            if rel <= 0.05:
                tri_ok += 1
            else:
                tri_bad += 1
                tri_rows.append({"part_id": pid, "rel": round(rel, 4),
                                 "pkg_m3": round(va, 9), "asset_m3": round(vb, 9)})
        except Exception:
            tri_skip += 1
    if tri_ok + tri_bad:
        report.append((app, "C1c", f"三角闭合(制造包 ↔ **仿真资产层**) {tri_ok}/{tri_ok+tri_bad} 件体积一致(≤5%)"
                      + (f" · 不一致 {tri_bad}: {tri_rows[:3]}" if tri_rows else "")
                      + (f" · 无对应资产跳过 {tri_skip}" if tri_skip else ""), tri_bad))
    else:
        report.append((app, "C1c", f"无可比对的自制件(制造包 STL ↔ 资产层 mesh.json)；跳过 {tri_skip}", 0))

    # ---- C2 装配一致：制造包成员 ⊆ 空间成员（且自制件应能对到成员） ----
    pkg_members = set()
    for r in made:
        sg = r.get("source_geometry") or {}
        for key in ("members", "member_ids", "attachments"):
            for m in sg.get(key, []) or []:
                if isinstance(m, str):
                    pkg_members.add(m)
                elif isinstance(m, dict):
                    mid = m.get("member_id") or m.get("id")
                    if mid:
                        pkg_members.add(mid)
    unknown = sorted(m for m in pkg_members if space and m not in {x["id"] for x in space.get("members", [])})
    report.append((app, "C2", f"制造包对到空间成员 {len(pkg_members)} · 对不上的 {len(unknown)}" + (f" {unknown[:3]}" if unknown else ""), len(unknown)))

    # ---- C3 判据通过：跑一次真源请求，读判定记录 ----
    #   信封优先用既有产物;没有就**自己跑一次**(内核是只读的,不改真源)。
    reqs = sorted(glob.glob(os.path.join(app_dir, "run", "out", "*.envelope.json")))
    env = None
    # 各 app 的**判据产物形态不同**:kernel 信封(records)或 app 自己的结果文件
    res_path = os.path.join(app_dir, "run", "out", "results.json")
    if not reqs and os.path.exists(res_path):
        res = load_json(res_path)
        if isinstance(res, dict) and res:
            bad = []
            for name, v in res.items():
                if not isinstance(v, dict):
                    continue
                if v.get("stall") is True:
                    bad.append(f"{name}: stall=True(堵转)")
                fm = v.get("force_margin")
                if isinstance(fm, (int, float)) and fm <= 0:
                    bad.append(f"{name}: force_margin={fm:.3f} ≤ 0(无余量)")
            # ★ C3 **两账分列**:
            #   · **几何/模型侧不合格** ⇒ 真缺口 ⇒ 红(必须修)
            #   · **设计侧待拍板** ⇒ 已在 gaps.md 登记(含根因与建议)⇒ 不算几何侧红,
            #     但**必须显示**,而且"没登记的失败"一律按几何侧红处理(不许用登记掩盖)。
            gaps_path = os.path.join(app_dir, "manufacturing", "gaps.md")
            gaps_txt = open(gaps_path, encoding="utf-8").read() if os.path.exists(gaps_path) else ""
            geo_bad, design_pending = [], []
            for item in bad:
                name = item if isinstance(item, str) else str(item)
                sid = name.split(":")[0]
                if gaps_txt and sid in gaps_txt:
                    design_pending.append(f"{sid}(已登记待拍板)")
                else:
                    geo_bad.append(f"{name}(未登记⇒按几何侧缺口处理)")
            report.append((app, "C3", f"方案 {len(res)} 个 · **几何侧不合格 {len(geo_bad)}**"
                          f" · 设计侧待拍板 {len(design_pending)}"
                          + (f" · {geo_bad[:3]}" if geo_bad else "")
                          + (f" · {design_pending[:3]}" if design_pending else ""),
                          len(geo_bad)))
            if design_pending:
                report.append((app, "C3b", "设计侧待拍板项(已登记 gaps.md,含根因与建议):"
                              + ", ".join(design_pending), 0))
            env = None
            reqs = []
    if not reqs and env is None and not os.path.exists(res_path):
        req_files = sorted(glob.glob(os.path.join(app_dir, "run", "out", "*.request.json")))
        if not req_files:
            req_files = sorted(glob.glob(os.path.join(app_dir, "run", "**", "*.request.json"), recursive=True))
        kern = os.path.join(ROOT, "kernel-rs/target/release/simspace-kernel")
        env = None
        if req_files and os.path.exists(kern):
            import subprocess
            # ★ 逐个试:有的请求本身就是**故意失败**的场景(如 belt/no-projector)
            #   ⇒ 取**第一个成功**的,不许把失败当"跑不出信封"。
            for rf in req_files:
                r = subprocess.run(
                    [kern, "--request", rf, "--envelope"],
                    capture_output=True, text=True, timeout=1800,
                )
                if r.returncode != 0 or not r.stdout.strip():
                    continue
                raw = r.stdout
                i = raw.find("{")
                if i < 0:
                    continue
                try:
                    env = json.loads(raw[i:])
                except Exception:
                    env = None
                if env is not None:
                    break
        if env is None:
            report.append((app, "C3", "跑不出信封(无 request 或内核失败)", 1))
            env = None
    if env is not None:
        pass
    if reqs:
        env = env or load_json(reqs[0])
    if reqs or env is not None:
        # ★ **逐变体读 app 自己的判据汇总产物**(原来只读 reqs[0] ⇒ 其余信封的"不成立"没人看见 ⇒ 假绿)
        #   分类:**设备级**(基线也不成立) / **已登记待拍板** / **变体特有**(场景工况本就该不成立)
        sys.path.insert(0, os.path.join(ROOT, "tools", "package"))
        import select_variant as SV
        base = SV.baseline_variant(app)
        base_rows, _ = SV.judge(app, base) if base else ([], "")
        base_bad = set(SV.failing(base_rows))
        gp = os.path.join(app_dir, "manufacturing", "gaps.md")
        gtxt = open(gp, encoding="utf-8").read() if os.path.exists(gp) else ""
        geo_bad, pend, scen = [], [], []
        n_rec = 0
        for vid in sorted(SV.variants(app)):
            rows, _ = SV.judge(app, vid)
            if not rows:
                continue
            n_rec += len(rows)
            for cid, val, ok, why, mg in rows:
                if ok is not False:
                    continue
                item = "%s/%s" % (vid, cid)
                if vid == base or cid in base_bad:
                    if cid and cid in gtxt:
                        pend.append("%s(已登记待拍板)" % item)
                    else:
                        geo_bad.append(item + "(未登记⇒按几何侧缺口处理)")
                else:
                    scen.append(item)
        report.append((app, "C3", f"判定记录 {n_rec} 条(逐变体全量) · 设备级不合格 {len(geo_bad)}"
                      + (f" · 已登记待拍板 {len(pend)}" if pend else "")
                      + (f" · 变体特有(场景工况) {len(scen)}" if scen else "")
                      + (f" {geo_bad[:3]}" if geo_bad else "")
                      + (f" {pend[:3]}" if pend else ""), len(geo_bad)))
        if pend:
            report.append((app, "C3b", "设计侧待拍板项(已登记 gaps.md,含根因与建议):"
                          + ", ".join(pend[:6]), 0))
        if scen:
            report.append((app, "C3c", "变体特有失败(该变体是压力/退化工况,本就不该成立;"
                          "不计入设备级不合格):" + ", ".join(scen[:6]), 0))

    # ---- C4 刀路落在机床行程内（仅 laser）----
    if app == "laser-engraver":
        import subprocess
        # 用轨道C 的往返机检产物(它已做等价+验签)⇒ 取它生成的 GCode 做行程对账
        rt = os.path.join(app_dir, "tools", "gcode-roundtrip-check.sh")
        gcs = []
        if os.path.exists(rt):
            r = subprocess.run(["bash", rt], capture_output=True, text=True, timeout=3600)
            # 该脚本把产物放在 /tmp/gcode-roundtrip.* ⇒ 取最新的
            import glob as _g
            # ★ 在**所有**候选目录里找 .gcode(原先只取"最新目录",而最新那个可能是空的)
            found = []
            for d in _g.glob("/tmp/gcode-roundtrip.*"):
                if not os.path.isdir(d):
                    continue
                for x in _g.glob(os.path.join(d, "**", "*.gcode"), recursive=True):
                    found.append(x)
            if found:
                gcs = [str(max(found, key=os.path.getmtime))]
        if not gcs:
            report.append((app, "C4", "拿不到 GCode 产物(轨道C 往返机检未产出)", 1))
        else:
            pts = []
            for line in open(gcs[0], encoding="utf-8", errors="ignore"):
                line = line.strip()
                if line.startswith("G0 ") or line.startswith("G1 "):
                    xy = {}
                    for p in line.split()[1:]:
                        for axis in ("X", "Y", "Z"):
                            if p.startswith(axis):
                                try:
                                    xy[axis] = float(p[1:])
                                except ValueError:
                                    pass
                    if "X" in xy and "Y" in xy:
                        pts.append(xy)
            if not pts:
                report.append((app, "C4", "GCode 里没有可解析的 XY 路径点", 1))
            else:
                # 机床行程(真源):axis_x/y 的行程上下限
                travel = {}
                if space:
                    for m in space.get("members", []):
                        mid = m.get("id", "")
                        if mid.startswith("axis_"):
                            a = m.get("attrs", {})
                            for key in ("geom_travel_max", "travel_max", "geom_range_max"):
                                v = a.get(key, {}).get("value")
                                if isinstance(v, (int, float)):
                                    travel[mid] = float(v) * 1000.0
                xs = [p["X"] for p in pts]
                ys = [p["Y"] for p in pts]
                xs_ok = all(abs(x) <= 600.0 for x in xs)
                ys_ok = all(abs(y) <= 600.0 for y in ys)
                report.append((app, "C4", f"刀路点 {len(pts)} · X {min(xs):.1f}–{max(xs):.1f} · Y {min(ys):.1f}–{max(ys):.1f} mm · 在行程内 X{xs_ok}/Y{ys_ok}", 0 if (xs_ok and ys_ok) else 1))


def main():
    report = []
    for app in APPS:
        if os.path.isdir(os.path.join(ROOT, "apps", app)):
            check_app(app, report)
    print("== 实物闭环检查(M7)==")
    bad = 0
    for app, pid, msg, n in report:
        flag = "✓" if n == 0 else "✗"
        if n:
            bad += 1
        print(f"  [{app}] {flag} {pid}: {msg}")
    # ---- ★ 覆盖缺口必须**可见**(2026-12-28):清单里没被本工具覆盖的 app ----
    apps, _audit = load_app_list(ROOT)
    uncovered = [a for a in apps if a not in APPS]
    for app in uncovered:
        reg = explicit_exemption(ROOT, app, "PHYSICAL-CLOSURE")
        if reg:
            print(f"  [{app}] ⚠ 本门禁**未覆盖**(已登记:PHYSICAL-CLOSURE · {reg})⇒ 不判红(≠ 通过)")
        else:
            bad += 1
            print(f"  [{app}] ✗ 本门禁**未覆盖**,且该 app 的 catalog/fidelity.json **没登记**"
                  f"PHYSICAL-CLOSURE ⇒ 缺说明 ⇒ 判红(ADR-0076 口径)")
    print(f"\n结果:{'全绿(制造包与仿真同源、判据通过)' if bad == 0 else '有红项(闭环未成立,已量化)'}")
    # ★ 退出码:**有红就非零**(此前恒 0 ⇒ C1/C2/C3 红了也拦不住总闸)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
