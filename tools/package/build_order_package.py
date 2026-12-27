#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下单包构建器（"可产出实物"的最后一公里）。

> 把散在各处的制造产物**汇总成一个可下单的包**：
>   制造清单 package.json · 每件可打印 STL · 钣金展开 DXF · 装配 STEP（总装 + 解析档）
>   · BOM（自制/外购分开）· 工艺卡 · 装配顺序/紧固件（若已产出）· gaps.md（缺口如实在册）
>   · **CHECKSUMS.sha256**（逐文件校验和）· **下单说明 README**（含"还没定的"）
>   · **核验报告**（每个文件的哈希 vs 真源 ⇒ 证明包里就是真源那份）

用法: python3 tools/package/build_order_package.py [--app <dir>] [--out <目录>]
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
# ★ app 清单与 CAD 档位声明都从 tools/apps.json 读(配置数据)⇒ 工具里不写死 app 名
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import (load_app_list, load_order_package_spec,
                          red_line as _red_line)
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
ORDER_SPEC = load_order_package_spec(ROOT)


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path):
    """读 JSON(读不出就返回 None)⇒ 不静默崩。"""
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def build(app: str, out_root: str):
    app_dir = os.path.join(ROOT, "apps", app)
    art = os.path.join(ROOT, "artifacts", app)
    out = os.path.join(out_root, app)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out, exist_ok=True)

    manifest = []   # (相对路径, sha256, 来源说明)
    notes = []      # 未落地的项(显式)

    def add(rel_src, rel_dst, why):
        s = os.path.join(ROOT, rel_src) if not os.path.isabs(rel_src) else rel_src
        if not os.path.exists(s):
            notes.append(f"{why}:缺 {rel_src}")
            return False
        d = os.path.join(out, rel_dst)
        copy(s, d)
        manifest.append((rel_dst, sha256_file(d), why))
        return True

    # ① 制造清单
    add(f"apps/{app}/manufacturing/package.json", "package.json", "制造清单(逐件:几何/材料/工艺/公差/检验/trust_source)")
    # ② 可打印件 + 钣金展开
    n_parts = n_sheets = 0
    for f in sorted(os.listdir(os.path.join(app_dir, "manufacturing", "parts"))) \
            if os.path.isdir(os.path.join(app_dir, "manufacturing", "parts")) else []:
        if f.endswith(".stl"):
            add(f"apps/{app}/manufacturing/parts/{f}", f"parts/{f}", "可打印件(精确档解析几何)")
            n_parts += 1
    # ★ **不**为「0 件打印件」加提示行 ⇒ 四台里 laser 本来就是 0 件(全外购)
    #   ⇒ 加了会让四台的 README 逐字节变化 ⇒ 提示由「目录」表的 0 件本身承担。
    for f in sorted(os.listdir(os.path.join(app_dir, "manufacturing", "sheets"))) \
            if os.path.isdir(os.path.join(app_dir, "manufacturing", "sheets")) else []:
        if f.endswith(".dxf"):
            add(f"apps/{app}/manufacturing/sheets/{f}", f"sheets/{f}", "钣金下料图")
            n_sheets += 1
    # ③ 装配 CAD（档位按 **app 自己的声明** ⇒ 工具里不写死 app 名）
    #    声明在 tools/apps.json 的 `order_package` 段(每 app 一段,缺省用 default)。
    cad_rows = []          # README 的「目录」表里要印的行(只印真在包里的)
    cad_missing = []       # 声明了但没产出的档位(README 要如实写出来)
    _spec = ORDER_SPEC.get(app) or {}
    for _c in _spec.get("cad") or []:
        _key = _c.get("key")
        _src = str(_c.get("src") or "").replace("{app}", app)
        if not _key or not _src:
            continue
        _ok = add(_src, "cad/%s" % _key, "装配 CAD 档位:%s" % _key)
        if _ok:
            cad_rows.append(_c.get("row") or "| 装配 CAD | `cad/%s` | |" % _key)
        else:
            cad_missing.append(_key)
    if cad_missing:
        notes.append("装配 CAD 档位未产出:%s(见 README「装配 CAD」段与 gaps.md)" % ",".join(cad_missing))
    if os.path.exists(os.path.join(art, "assembly-tree.step")):
        add(f"artifacts/{app}/assembly-tree.step", "cad/assembly-tree.step", "层级装配(父动子随)")
    # ④ BOM / 工艺卡 / 缺口
    add(f"artifacts/{app}/bom.json", "bom.json", "BOM(制造信息 + 几何关联)")
    if os.path.exists(os.path.join(art, "bom.csv")):
        add(f"artifacts/{app}/bom.csv", "bom.csv", "BOM(CSV)")
    # ★ **BOM 的第二个位置**(2026-12-28 · 第六台 app 入列时补):app 自带的 `manufacturing/bom/*.csv`
    #   (与「装配三件」同体例:两个位置都认 ⇒ 先找到的算)⇒ ⇒ 四台**逐字节不变**(它们走上一条分支)
    #   ⇒ ⇒ rc-plane 的 BOM 在 app 内(源树迁移件)⇒ ⇒ 没有它 ⇒ 包里就少一份 BOM ⇒ ⇒ 那不是「不交付」而是「漏收」。
    _bom_dir = os.path.join(app_dir, "manufacturing", "bom")
    if os.path.isdir(_bom_dir):
        for f in sorted(os.listdir(_bom_dir)):
            if f.endswith(".csv"):
                add(f"apps/{app}/manufacturing/bom/{f}", f"bom.csv" if f.endswith("bom.csv") else f"bom/{f}",
                    "BOM(CSV · app 自带)")
            # ★ **机读 BOM(json)也收**(2026-12-28 补):app 自带的 `manufacturing/bom/bom.json`
            #   是**机器可读**的 BOM(逐件 part_id/make_buy/qty/category/material/member_id/…)
            #   ⇒ ⇒ 只收 CSV 就等于**把机读那份留在仓里不下单** ⇒ ⇒ 包里少一份可机读的 BOM
            #   ⇒ ⇒ 四台没有这个文件 ⇒ ⇒ **逐字节不变**;rc-plane 有 ⇒ ⇒ 包里多一份。
            if f.endswith(".json"):
                add(f"apps/{app}/manufacturing/bom/{f}", f"bom.json" if f == "bom.json" else f"bom/{f}",
                    "BOM(JSON · 机读 · app 自带)")
    cards = os.path.join(app_dir, "manufacturing", "process-cards")
    if os.path.isdir(cards):
        for f in sorted(os.listdir(cards)):
            if f.endswith(".md"):
                add(f"apps/{app}/manufacturing/process-cards/{f}", f"process-cards/{f}", "工艺卡")
    add(f"apps/{app}/manufacturing/gaps.md", "gaps.md", "缺口如实在册(未定的部分)")
    add(f"apps/{app}/catalog/fidelity.json", "model_fidelity.json", "模型粒度声明(现象覆盖/假定/不变量)")
    # ⑤ 装配顺序 / 紧固件（若已产出）
    #    ★ 体例有两个位置都认:`manufacturing/assembly/<f>`(四台)与 `manufacturing/<f>`(flap-plane)
    #      ⇒ 取**先找到的那个** ⇒ 四台逐字节不变。
    for _f, why in [
        ("order.json", "装配顺序"),
        ("fasteners.json", "紧固件清单"),
        ("exploded.step", "爆炸图"),
    ]:
        _cands = [f"apps/{app}/manufacturing/assembly/{_f}", f"apps/{app}/manufacturing/{_f}"]
        _src = next((c for c in _cands if os.path.exists(os.path.join(ROOT, c))), _cands[0])
        add(_src, "assembly/%s" % _f, why)   # add() 已记录缺失原因(去重在最后统一做)

    # ⑤' 采购清单(**"到底买什么"** ⇒ 按所选变体裁剪 + 缺什么逐件列清)
    n_purchase = 0
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import build_purchase_order as bpo
        _doc = bpo.build(app)
        if _doc["rows"]:
            _md = bpo.render(_doc)
            _d = os.path.join(out, "purchase-order.md")
            with open(_d, "w", encoding="utf-8") as fh:
                fh.write(_md)
            manifest.append(("purchase-order.md", sha256_file(_d), "采购清单(变体裁剪)"))
            import csv as _csv
            _d2 = os.path.join(out, "purchase-order.csv")
            with open(_d2, "w", encoding="utf-8", newline="") as fh:
                w = _csv.DictWriter(fh, fieldnames=list(_doc["rows"][0].keys()))
                w.writeheader()
                for _r in _doc["rows"]:
                    w.writerow(_r)
            manifest.append(("purchase-order.csv", sha256_file(_d2), "采购清单(CSV)"))
            n_purchase = len(_doc["rows"])
    except Exception as _ex:
        notes.append("采购清单生成失败:%s" % _ex)

    # ⑥ 校验和
    with open(os.path.join(out, "CHECKSUMS.sha256"), "w", encoding="utf-8") as fh:
        for rel, sha, _ in sorted(manifest):
            fh.write(f"{sha}  {rel}\n")

    # ⑦ 核验报告：逐件哈希 vs 制造清单声明
    pkg = json.load(open(os.path.join(app_dir, "manufacturing", "package.json"), encoding="utf-8"))
    made_parts = sum(1 for r in pkg.get("rows", []) if not (r.get("make_buy") or "").startswith("外购"))
    verify = {"package_sha256": sha256_file(os.path.join(app_dir, "manufacturing", "package.json")),
              "rows": [], "checked": 0, "ok": 0, "mismatch": 0, "no_file": 0,
              "made_parts": made_parts,
              "declared_ok": 0, "declared_drift": 0, "declared_missing": 0, "declared_unknown": 0,
              "note": "★ 三条口径:ok=包内副本==当前真源;declared_*=清单声明的**几何源文件**哈希与该文件当前值比对"}
    for r in pkg.get("rows", []):
        pid = r.get("part_id")
        for key in ("stl", "sheet"):
            rel = r.get(key)
            if not rel:
                continue
            sg = r.get("source_geometry") or {}
            declared = sg.get("sha256") or ""
            if not declared:
                # ★ 有些 app 的制造清单把几何哈希记在 `trust_source.geometry_sha256`
                #   (flap-plane 就是这样:它的 source_geometry 只带 path + sha256_16 截断值)
                #   ⇒ ⇒ 认这两个位置(**只加兜底**:四台走的是 source_geometry.sha256 ⇒ 行为不变)
                declared = (r.get("trust_source") or {}).get("geometry_sha256") or ""
            if declared.startswith("sha256:"):
                declared = declared[len("sha256:"):]
            declared_path = sg.get("path") or ""
            # 清单里的路径相对 app 根(manufacturing/parts/x.stl)⇒ 包内是 parts/x.stl
            rel_in_pkg = rel.replace("manufacturing/", "", 1)
            local = os.path.join(out, rel_in_pkg)
            if not os.path.exists(local):
                verify["no_file"] += 1
                verify["rows"].append({"part_id": pid, "file": rel_in_pkg, "status": "缺文件"})
                continue
            actual = sha256_file(local)
            # ★ 三条口径分开记(以前把"声明的几何源哈希"直接和"STL 哈希"比 ⇒ 苹果比橘子):
            #   ① actual  = 包内副本的哈希
            #   ② src_sha = **当前真源文件**(apps/<app>/<rel>)的哈希 ⇒ 副本 == 真源
            #   ③ declared= 清单声明的**几何源文件**哈希 ⇒ 要跟**那个源文件**比,不是跟 STL 比
            src_abs = os.path.join(app_dir, rel)
            src_sha = sha256_file(src_abs) if os.path.exists(src_abs) else None
            dec_file_sha = None
            if declared_path:
                # ★ 声明路径有两种口径:相对**仓库根**(artifacts/<app>/… · apps/<app>/…)
                #   或相对 **app 根**(manufacturing/dxf/x.dxf)⇒ 两个都试 ⇒ 谁存在用谁
                #   (四台的路径是仓库根口径 ⇒ 第一个候选命中 ⇒ 行为不变)
                _cands = ([declared_path] if os.path.isabs(declared_path)
                          else [os.path.join(ROOT, declared_path),
                                os.path.join(app_dir, declared_path)])
                for _dp_abs in _cands:
                    if os.path.exists(_dp_abs):
                        dec_file_sha = sha256_file(_dp_abs)
                        break
            verify["checked"] += 1
            same = (src_sha is None) or (src_sha == actual)
            if same:
                verify["ok"] += 1
            else:
                verify["mismatch"] += 1
            if not declared:
                verify["declared_unknown"] += 1
                dec_state = "未声明"
            elif dec_file_sha is None:
                verify["declared_missing"] += 1
                dec_state = "声明源文件缺失"
            elif dec_file_sha == declared:
                verify["declared_ok"] += 1
                dec_state = "声明源一致"
            else:
                verify["declared_drift"] += 1
                dec_state = "**声明源漂移**"
            verify["rows"].append({"part_id": pid, "file": rel_in_pkg,
                                    "status": "一致" if same else "**与当前真源不一致**",
                                    "src_path": rel, "src_sha": (src_sha or "")[:16],
                                    "declared": declared[:16], "declared_path": declared_path,
                                    "declared_state": dec_state,
                                    "actual": actual[:16]})
    json.dump(verify, open(os.path.join(out, "verify.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # ⑧ 下单说明
    lines = [
        f"# {app} · 可下单制造包（{time.strftime('%Y-%m-%d')} 生成）",
        "",
        "> 本包由**空间真源**投影而来：几何、制造信息、工艺卡、装配全部同源；",
        "> 逐文件校验和见 `CHECKSUMS.sha256`，逐件哈希核验见 `verify.json`。",
        "",
        "## 目录",
        "",
        "| 内容 | 目录/文件 | 说明 |",
        "|---|---|---|",
        f"| 制造清单 | `package.json` | 逐件:几何来源+哈希/材料/工艺/公差/数量/检验/trust_source |",
        f"| 可打印件 | `parts/*.stl` | {n_parts} 件（**精确档解析几何** ⇒ 真圆柱等） |",
        f"| 钣金展开 | `sheets/*.dxf` | {n_sheets} 件（下料用） |",
        *cad_rows,
        *([] if not cad_missing else ["| 装配 CAD（未产出的档位） | — | ⚠ %s —— **本包不含这些档位**(原因见 `gaps.md` 与该 app 的 `catalog/fidelity.json`) |"
                                   % " · ".join("`cad/%s`" % k for k in cad_missing)]),
        "| BOM | %s | 自制件与外购件分开 |" % (
            "`bom.json` / `bom.csv`" if os.path.exists(os.path.join(out, "bom.csv"))
            else ("`bom.json`" if os.path.exists(os.path.join(out, "bom.json")) else "⚠ 无 BOM 文件")),
        f"| 采购清单 | `purchase-order.md` / `.csv` | **按所选变体裁剪**的外购件:数量/型号/单价/交期/来源 + 缺什么(共 {n_purchase} 件) |",
        "| 工艺卡 | `process-cards/*.md` | 逐件工序/参数/关键尺寸/检验方法 |",
        "| 缺口 | `gaps.md` | **还没定的部分（如实在册）** |",
        "",
        "## 核验",
        "",
        f"- 逐件几何哈希核验：**{verify['ok']}/{verify['checked']} 一致**（包内副本 == 当前真源），不一致 {verify['mismatch']}，缺文件 {verify['no_file']}",
        f"- 声明源核验：**{verify['declared_ok']}/{verify['checked']} 声明源哈希与该文件当前值一致**，"
        f"漂移 {verify['declared_drift']}，源文件缺失 {verify['declared_missing']}，未声明 {verify['declared_unknown']}",
        f"- 文件总数：{len(manifest)}（校验和在 `CHECKSUMS.sha256`）",
        "",
        "## 模型粒度与假定（重要）",
        "",
    ]
    # ★ 粒度信息进包:供应商要知道"这包里的模型到什么程度、假定了什么、哪些现象不可判"
    _fid = os.path.join(app_dir, "catalog", "fidelity.json")
    if os.path.exists(_fid):
        _f = json.load(open(_fid, encoding="utf-8"))
        _order = {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4}
        _cur = _order.get(_f.get("model_level"), 1)
        lines += [
            f"- 本包模型的**当前粒度**：`{_f.get('model_level')}` —— {_f.get('model_level_reason','')}",
            "- 粒度 = **现象集合**（不是精度）：换更细的粒度换来的是**另一个现象集合**，而不是同一批现象算得更准。",
            "- 下列现象在当前粒度下**不可判**（记为**未覆盖**，**不算通过**）：",
            "",
        ]
        for _k in (_f.get("known_uncovered") or []):
            lines.append(f"  - {_k}")
        _cov = _f.get("coverage") or {}
        if _cov:
            lines += ["", "| 现象 | 需要粒度 | 当前是否可判 |", "|---|---|---|"]
            for _ph, _lv in sorted(_cov.items()):
                _b = str(_lv).split("+")[0]
                lines.append(f"| {_ph} | {_lv} | {'可判' if _order.get(_b, 99) <= _cur else '★不可判'} |")
        lines += ["",
                  "跨级一致性(不变量守恒 / 单调精化 / 覆盖声明)由 `tools/validate/fidelity_levels.py`"
                  " 与 `tools/validate/fidelity_guard.py` 机检复核。",
                  "",
                  "## 还没定的（必须先看 `gaps.md`）",
                  "",
              ]
    if notes:
        for n in sorted(set(notes)):
            lines.append(f"- ⚠ {n}")
    else:
        lines.append("- （无）")
    lines += ["", "## 怎么用", "",
              "1. 先读 `gaps.md`：里面是**尚未确定**的部分（缺什么、为什么缺、影响什么）。",
              "2. 按 `process-cards/` 的工序卡制造（每卡含关键尺寸与检验方法）。",
              "3. `parts/` 与 `sheets/` 直接下单（打印 / 激光切割）。",
              "4. 按 `purchase-order.md` 采购外购件（逐件状态：可下单 / 缺什么）；`bom.json` 是机器可读的同一份。",
              "5. 装配参考 `cad/assembly.step`；装配顺序与紧固件见 `assembly/`（若存在）。",
              ""]
    # ★ 装配速查:把**装配顺序**与**紧固件**直接印在 README 上 ⇒ 拿到包的人不用翻别的文件
    _ord = load(os.path.join(app_dir, "manufacturing", "assembly", "order.json")) or {}
    _steps = _ord.get("steps") or []
    if _steps:
        lines += ["## 装配速查（拓扑序：先父后子）", "",
                  "| # | 装什么 | 前置 | 工具 | 扭矩(N·m) |", "|---|---|---|---|---|"]
        for _s in _steps[:40]:
            _pre = _s.get("prerequisites") or _s.get("predecessors")
            _pre = ", ".join(str(x) for x in _pre) if isinstance(_pre, list) else (str(_pre) if _pre else "—")
            _tool = str(_s.get("tool") or "")
            _tool = _tool if "未声明" not in _tool else "（待确认）"
            lines.append("| %s | %s | %s | %s | %s |"
                         % (_s.get("step"), _s.get("member") or _s.get("action"),
                            _pre, _tool, _s.get("torque_nm") if _s.get("torque_nm") is not None else "—"))
        if len(_steps) > 40:
            lines.append("")
            lines.append(f"> （共 {len(_steps)} 步，完整见 `assembly/order.json`）")
        lines.append("")
    _fb = load(os.path.join(app_dir, "manufacturing", "assembly", "fastener_bindings.json")) or {}
    _cnt = _fb.get("counts") or {}
    # ★ 把**紧固件连接**挂到装配步上(即使还没签字也要看得见"这一步要几处紧固")
    _fb_by_member = {}
    for _r in (_fb.get("rows") or []):
        for _m in (_r.get("parent"), _r.get("child")):
            if _m:
                _fb_by_member.setdefault(str(_m), []).append(_r)
    if _steps and _fb_by_member:
        _lines_i = next((i for i, l in enumerate(lines) if l.startswith("| # | 装什么")), None)
        if _lines_i is not None:
            for _ln in list(lines[_lines_i + 2:]):
                if not _ln.startswith("|"):
                    break
                _cells = [c.strip() for c in _ln.strip("|").split("|")]
                if len(_cells) < 2:
                    continue
                _mem = _cells[1]
                _conns = _fb_by_member.get(_mem, [])
                if _conns:
                    _done = sum(1 for c in _conns if c.get("status") == "confirmed")
                    _txt = "%d 处紧固(%d 已确认)" % (len(_conns), _done)
                    if _done < len(_conns):
                        _txt += "·待确认"
                    _cells.append(_txt)
                else:
                    _cells.append("—")
                lines[_lines_i + 2 + lines[_lines_i + 2:].index(_ln)] = "| " + " | ".join(_cells) + " |"
            # 表头加一列
            lines[_lines_i] = "| # | 装什么 | 前置 | 工具 | 扭矩(N·m) | 紧固件 |"
    if _cnt:
        lines += ["## 紧固件（逐连接）", "",
                  "- 连接 **%d** 条 · 已确认 **%d** · 待确认 **%d**"
                  % (_cnt.get("total", 0), _cnt.get("confirmed", 0), _cnt.get("proposed", 0)),
                  "- 逐连接清单见 `assembly/fastener_bindings.json`（已确认的带 `fastener_id` 与扭矩）；"
                  "**拍板表**见 `assembly/fastener_decision.md`。", ""]
    open(os.path.join(out, "README.md"), "w", encoding="utf-8").write("\n".join(lines))

    return {"app": app, "out": out, "files": len(manifest), "parts": n_parts, "sheets": n_sheets,
            "verify_ok": verify["ok"], "verify_checked": verify["checked"],
            "verify_mismatch": verify["mismatch"], "verify_missing": verify["no_file"],
            "declared_drift": verify["declared_drift"], "declared_missing": verify["declared_missing"],
            "notes": sorted(set(notes))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--out", default=os.path.join(ROOT, "artifacts", "order-packages"))
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 可下单交付包构建 ==")
    for app in apps:
        r = build(app, args.out)
        print(f"  [{app}] {r['files']} 文件 · 打印件 {r['parts']} · 钣金 {r['sheets']} · "
              f"哈希核验 {r['verify_ok']}/{r['verify_checked']} 一致(不符 {r['verify_mismatch']} · 缺 {r['verify_missing']})"
              + (f" · 未落地 {len(r['notes'])} 项" if r["notes"] else ""))
        for n in r["notes"]:
            print(f"      ⚠ {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
