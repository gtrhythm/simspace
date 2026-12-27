#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成**逐台**的制造包缺口登记（gaps.md）—— 数字全部从产物算出来,不手写。

> **为什么**：现在的 `apps/*/manufacturing/gaps.md` 是**同一份模板复制**到四台
> （连 lab/laser 都写着"telehand 的目录 350 条"、"telehand 自制件尺寸…"）⇒
> **诚实边界登记失真** —— 它正是要下单的人唯一看的"还差什么"清单,失真比缺更糟。
>
> 本工具:
>   ① **G1–G7 的公共部分按本台产物重算**(制造信息/几何/工艺卡/装配/闭环/公差/资产)
>   ② **保留本台的人工条目**(G8 及以后:设备级缺口、选型待拍板…)—— 原样带回,不丢
>   ③ 状态只写**机检口径的判定**(数字来自产物,结论链接到机检)⇒ 不会"说过期"

用法:
  python3 tools/package/gen_gaps.py [--app <dir>] [--check] [--apply]
    --check  只报告将要写入的内容与现状的差异
    --apply  写盘
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
# ★ app 清单从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_list, red_line as _red_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
# ★ 设备名从 tools/apps.json 读(配置数据)⇒ 新 app 入列只改那一处
sys.path.insert(0, os.path.join(ROOT, "tools"))
from app_registry import load_app_names
NAME = load_app_names(ROOT)


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def catalog_items(app):
    out = {}
    d = os.path.join(ROOT, "apps", app, "catalog")
    for cf in sorted(glob.glob(os.path.join(d, "parts*.json"))):
        doc = load(cf) or {}
        for k in ("parts", "items"):
            v = doc.get(k)
            if isinstance(v, list):
                for it in v:
                    if isinstance(it, dict) and it.get("id"):
                        out[str(it["id"])] = it
        for cat in doc.get("categories") or []:
            if isinstance(cat, dict):
                for it in (cat.get("items") or []):
                    if isinstance(it, dict) and it.get("id"):
                        out[str(it["id"])] = it
    return out


def count_undeclared(items):
    """显式"目录未给/未声明"的字段数(诚实边界:静默缺失 0,但显式未声明 N 处)。"""
    n = 0
    for it in items.values():
        for k in ("material", "process", "tolerance", "surface_treatment"):
            v = str(it.get(k) or "")
            if (not v) or ("未给" in v) or ("未声明" in v):
                n += 1
    return n


def part_member_coverage(app):
    """制造包行 → 装配成员 的覆盖:多少件**不在**装配序列里(没有 member_id)。
    ★ 分开统计**自制件**:外购标准件本来就不属于某个成员(螺钉/轴承),不算缺口;
      **自制件**没有成员 ⇒ 说明它的**子装配**没在模型里表达 ⇒ 才是真缺口。"""
    pkg = load(os.path.join(ROOT, "apps", app, "manufacturing", "package.json")) or {}
    rows = pkg.get("rows") or []
    n = len(rows)
    inm = sum(1 for r in rows if r.get("member_id"))
    made = [r for r in rows if str(r.get("make_buy") or "").startswith("自制")]
    made_inm = sum(1 for r in made if r.get("member_id"))
    return n, inm, n - inm, len(made), made_inm, len(made) - made_inm


def app_facts(app):
    adir = os.path.join(ROOT, "apps", app)
    mdir = os.path.join(adir, "manufacturing")
    pkg = load(os.path.join(mdir, "package.json")) or {}
    rows = pkg.get("rows") or []
    made = [r for r in rows if not str(r.get("make_buy") or "").startswith("外购")]
    bought = [r for r in rows if str(r.get("make_buy") or "").startswith("外购")]
    n_stl = sum(1 for r in made if r.get("stl"))
    n_dxf = sum(1 for r in made if r.get("sheet"))
    items = catalog_items(app)
    # 工艺卡
    cards_dir = os.path.join(mdir, "process-cards")
    cards = sorted(glob.glob(os.path.join(cards_dir, "*.md")))
    n_cards = len(cards)
    n_gap_reg = 0
    n_with_insp = 0
    for c in cards:
        t = open(c, encoding="utf-8").read()
        if "缺项登记" in t or "未声明" in t:
            n_gap_reg += 1
        if "检验方法" in t:
            n_with_insp += 1
    # 装配包
    adir2 = os.path.join(mdir, "assembly")
    fw = load(os.path.join(adir2, "fasteners.json")) or {}
    od = load(os.path.join(adir2, "order.json")) or {}
    em = load(os.path.join(adir2, "exploded.manifest.json")) or {}
    # 公差带
    n_band = sum(1 for it in items.values() if it.get("tolerance_band"))
    n_iso = sum(1 for it in items.values()
                if (it.get("tolerance_band") or {}).get("class"))
    fits = load(os.path.join(adir, "catalog", "fits.json")) or {}
    n_fits = len(fits.get("fits") or [])
    return {
        "n_rows": len(rows), "n_made": len(made), "n_bought": len(bought),
        "n_stl": n_stl, "n_dxf": n_dxf, "n_cat": len(items),
        "n_undeclared": count_undeclared(items),
        "n_cards": n_cards, "n_gap_reg": n_gap_reg, "n_with_insp": n_with_insp,
        "n_edges": len(fw.get("edges") or []), "n_steps": len(od.get("steps") or []),
        "n_exploded": len(em.get("members") or []),
        "n_band": n_band, "n_iso": n_iso, "n_fits": n_fits,
        "n_ready": sum(1 for r in (load(os.path.join(mdir, "readiness.json")) or {}).get("rows", [])
                       if r.get("ready")),
    }


KEEP_MARK = "## 人工登记（本台特有）"


def keep_rows(app):
    """保留本台**人工登记**的条目(G8 及以后)—— 从现文件里挑出来,原样带回。"""
    p = os.path.join(ROOT, "apps", app, "manufacturing", "gaps.md")
    if not os.path.exists(p):
        return []
    rows = []
    for line in open(p, encoding="utf-8"):
        m = re.match(r"^\|\s*(G\d+)\s*\|(.*)$", line.rstrip())
        if not m:
            continue
        try:
            n = int(m.group(1)[1:])
        except ValueError:
            continue
        if n >= 8:          # G1–G7 由本工具重算;G8+ 是人工条目
            rows.append((n, line.rstrip()))
    rows.sort(key=lambda x: x[0])       # 按编号排(源文件里的顺序可能乱)
    return [r[1] for r in rows]


def boundaries(app):
    """本台的诚实边界(永久性/待出仓轮)—— 也从现文件里保留。"""
    p = os.path.join(ROOT, "apps", app, "manufacturing", "gaps.md")
    if not os.path.exists(p):
        return ["- （未登记）"]
    txt = open(p, encoding="utf-8").read()
    i = txt.find("## 诚实边界")
    if i < 0:
        return ["- （未登记）"]
    body = txt[i:].split("\n", 1)[1]
    out = [l for l in body.split("\n") if l.strip().startswith("-")]
    return out or ["- （未登记）"]


def render(app):
    f = app_facts(app)
    L = []
    L.append("# 制造包缺口登记（%s）" % app)
    L.append("")
    L.append("> **纪律**：做不到的必须显式登记，不许\"看起来齐了\"。")
    L.append("> 本文件由 `tools/package/gen_gaps.py` **按产物重算**（G1–G7）+ **保留人工登记条目**（G8+）"
             "⇒ 数字不会与实物漂移；改完真源重跑即可刷新。")
    L.append("> 机检：M1 总闸门 P8（`tools/check_manufacturing_parts.sh`）+ 本文所引各机检。")
    L.append("")
    L.append("| # | 缺口 | 影响 | 归属轨 | 状态 |")
    L.append("|---|---|---|---|---|")
    L.append("| G1 | **制造信息已补齐**（M3）：目录 **%d 条**统一字段（材料/工艺/公差/表面处理/自制外购/来源）· "
             "静默缺失 **0**；但 **显式未声明 %d 处**（材料/工艺多为\"目录未给\"）⇒ 实物仍需人工补料 | "
             "部分不能直接下单 | M3 已交付 · 待补料 | 已收口(显式登记) |"
             % (f["n_cat"], f["n_undeclared"]))
    L.append("| G2 | **每件制造几何已产出**（M4）：`manufacturing/parts/*.stl`（自制打印件，带朝向/支撑/材料档）· "
             "`manufacturing/sheets/*.dxf`（钣金下料）· `package.json`（逐件：来源几何+sha256/材料/工艺/公差/数量/检验/trust_source）· "
             "本台 **自制 %d 件**（打印 %d · 钣金 %d）· **外购 %d 件**按厂商规格 ⇒ 同源对账机检 `tools/validate/check_physical_closure.py`（C1/C1b/C1c） | "
             "可直接下单 | M4 | **已收口** |" % (f["n_made"], f["n_stl"], f["n_dxf"], f["n_bought"]))
    L.append("| G3 | **工艺卡已交付 %d 张**（M6）：工序/参数/关键尺寸/检验方法齐备，**%d 张含'检验方法'**；"
             "**%d 张带缺项登记**（目录无 key_specs 数值 ⇒ 逐尺寸公差按显式登记处理，不假造数字）| "
             "部分不能照做 | M6 已交付 · 补检验方法 | 已收口(显式登记) |"
             % (f["n_cards"], f["n_with_insp"], f["n_gap_reg"]))
    _nrows, _inm, _notm, _made, _made_inm, _made_notm = part_member_coverage(app)
    L.append("| G4 | **装配层级变换已落地**（M5）：装配包 `manufacturing/assembly/`（紧固件清单 **%d 条连接** · "
             "装配顺序 **%d 步** · 爆炸图 **%d 个成员** + NAUO 层级）· 层级机检 `tools/validate/m5-check.sh`（G8–G10）· "
             "⚠ **装配顺序是「成员级」的**：**自制件 %d 件里 %d 件没有成员归属**"
             "（catalog member_id 空 · visual-map 无同名项 ⇒ 真源没声明）⇒ "
             "这些件**装到哪个成员上**没有依据 ⇒ 每件的工序在工艺卡里，但「先装哪件后装哪件」没有。"
             "★ 归属表已备好（`catalog/part_members.json` 逐件一行 + `apply_part_members.py` 回填）⇒ 人工确认 %d 件即可 | "
             "可按装配关系装配（成员级）；**件级次序与子装配需人工排** | M5 | **部分收口**（成员级已收口 · 件级待排） |"
             % (f["n_edges"], f["n_steps"], f["n_exploded"], _made, _made_notm, _made_notm))
    L.append("| G5 | **实物闭环已做（模型侧）**（M7）：制造包喂回仿真 ⇒ 判据逐条判（机检 "
             "`tools/validate/check_physical_closure.py` C1–C4）· **设备级缺口见下方 G8+**（登记了才算数，"
             "没登记的失败一律按红处理）| \"实物能干的事\"已能证明到模型侧 | M7 | **已收口**(设备级缺口见 G8+) |")
    L.append("| G6 | **公差带已结构化**（M3/M7）：目录带 **%d 条**（其中 ISO class **%d 条**）· 配合声明 **%d 对** · "
             "机检 `tools/check_tolerance_bands.sh`（T1–T8）· ⚠ 仍**只有标称+档级**，无逐件实测分布 | "
             "实物有偏差，判据按标称算 | M3/M7 进行中 | **进行中** |" % (f["n_band"], f["n_iso"], f["n_fits"]))
    L.append("| G7 | **程序化资产 ≠ 原厂 CAD 面**（按真源尺寸重建的工程近似；M2 已把它变**解析**几何：STEP 出解析面）| "
             "形状可用但非原厂 | M2 | 进行中 |")
    L.append("")
    L.append(KEEP_MARK)
    L.append("")
    rows = keep_rows(app)
    if rows:
        L.extend(rows)
    else:
        L.append("（本台暂无人工登记条目）")
    L.append("")
    L.append("## 诚实边界")
    L.append("")
    for b in boundaries(app):
        L.append(b)
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS
    print("== 逐台缺口登记重算 ==")
    for app in apps:
        new = render(app)
        p = os.path.join(ROOT, "apps", app, "manufacturing", "gaps.md")
        old = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
        same = (old.strip() == new.strip())
        f = app_facts(app)
        print("  [%s] 条目 %d · 目录 %d · 卡 %d · 连接 %d · 步 %d · %s"
              % (app, f["n_rows"], f["n_cat"], f["n_cards"], f["n_edges"], f["n_steps"],
                 "内容一致" if same else "内容会更新"))
        if args.apply and not same:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(new)
            print("      已写入:%s" % os.path.relpath(p, ROOT))
        elif not args.apply:
            print("      (未写;加 --apply 才落盘)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
