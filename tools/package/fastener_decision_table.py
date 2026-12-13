#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""紧固件**拍板表**生成器 —— 把"全部未声明"变成工程可逐条决策的形式。

> 现状：M8b 的紧固件清单里，telehand 76 / lab 14 / laser 10 = **100 条父子连接全部 `undeclared`**
> （真源没有连接级紧固依据 ⇒ 按纪律不编型号）。
> 本工具**不发明紧固件**，而是把决策拆成可执行的两步：
>   **第 1 步 · 定池子**：列出目录里**确实存在**的紧固件（id · 规格 · 材料 · 来源页 · 可用数量）
>     ⇒ 工程只需决定"用哪几个"。
>   **第 2 步 · 逐连接绑定**：每条连接列出**必须决定的项**（螺纹规格 / 长度 / 是否热熔螺母 /
>     是否沉孔 / 拧紧扭矩档 / 与被连接件材料的相容性），以及"连接级核算还缺什么"。
> ★ 候选只从 catalog 取；任何目录里没有的 ⇒ 归入"需选型(无目录依据)"，不猜。

用法: python3 tools/package/fastener_decision_table.py [--app <dir>] [--out <dir>]
"""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")   # 交付演练可在副本上跑
APPS = ["telehand", "coffee-switch-actuator", "lab-thermal", "laser-engraver"]

# 目录里"紧固件类"条目的判据:
#   ① 名称/编号命中紧固件词;② **有紧固件特征规格**(直径/螺纹/长度);
#   ③ 排除耗材(胶/漆/油/脂/带/绳/套管/热缩管 等)—— 否则候选池会混进一堆非紧固件。
FASTENER_HINTS = re.compile(
    r"(screw|bolt|washer|\bnut\b|shcs|fasten|thread|螺钉|螺栓|螺母|垫圈|紧固|嵌件|丝攻)", re.I)
CONSUMABLE_HINTS = re.compile(r"(热缩管|胶|漆|油|脂|带|绳|垫$|指垫|硅胶|助焊|焊锡|套件$)", re.I)


def load_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def catalog_fasteners(app):
    """目录里确实存在的紧固件候选(逐条带出处)。"""
    out = []
    cat_dir = os.path.join(ROOT, "apps", app, "catalog")
    for f in sorted(os.listdir(cat_dir)):
        if not f.endswith(".json"):
            continue
        d = load_json(os.path.join(cat_dir, f))
        if not isinstance(d, dict):
            continue
        for key in ("items", "parts", "categories"):
            for it in d.get(key) or []:
                if not isinstance(it, dict):
                    continue
                pid = str(it.get("id") or "")
                name = str(it.get("name") or "")
                if not (FASTENER_HINTS.search(pid) or FASTENER_HINTS.search(name)):
                    continue
                if CONSUMABLE_HINTS.search(name) or CONSUMABLE_HINTS.search(pid):
                    continue
                ks0 = it.get("key_specs") or {}
                # 类别(供人判断"能不能直接用")
                if "套件" in name or "-set" in pid:
                    kind = "套件(规格待选)"
                elif "nut" in pid.lower() or "螺母" in name:
                    kind = "嵌件/螺母"
                elif "washer" in pid.lower() or "垫圈" in name:
                    kind = "垫圈"
                else:
                    kind = "标准件"
                # 必须有紧固件特征规格,或本身是**规格待选的套件**(螺钉套件没有单一规格)
                if not any(k in ks0 for k in ("diameter_mm", "thread", "length_mm", "tolerance")) \
                        and kind != "套件(规格待选)":
                    continue
                ks = it.get("key_specs") or {}
                out.append({
                    "id": pid,
                    "name": name,
                    "catalog_file": f,
                    "material": it.get("material") or ks.get("material") or "",
                    "specs": {k: v for k, v in ks.items() if k in
                              ("diameter_mm", "length_mm", "thread", "tolerance", "material", "grade")},
                    "source": it.get("source") or it.get("source_ur") or it.get("source_checked") or "",
                    "kind": kind,
                })
    return out


def member_materials(app):
    """成员 → 材料(取自制造包/目录;缺则空)。"""
    pkg = load_json(os.path.join(ROOT, "apps", app, "manufacturing", "package.json")) or {}
    mat = {}
    for r in pkg.get("rows", []):
        mid = r.get("member_id")
        if mid:
            mat[mid] = (r.get("material") or "", r.get("make_buy") or "", r.get("part_id") or "")
    return mat


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app")
    ap.add_argument("--out")
    args = ap.parse_args()
    apps = [args.app] if args.app else APPS

    print("== 紧固件拍板表 ==")
    for app in apps:
        fw_path = os.path.join(ROOT, "apps", app, "manufacturing", "assembly", "fasteners.json")
        fw = load_json(fw_path)
        if not fw:
            print(f"  [{app}] — 无 fasteners.json(该 app 未产出装配紧固件清单)")
            continue
        edges = fw.get("edges") or []
        pool = catalog_fasteners(app)
        mats = member_materials(app)

        # 逐连接:需要决定的项 + 连接级核算缺口
        rows = []
        for e in edges:
            p, c = e.get("parent"), e.get("child")
            pm, _, ppart = mats.get(p, ("", "", ""))
            cm, _, cpart = mats.get(c, ("", "", ""))
            rows.append({
                "parent": p, "child": c,
                "parent_material": pm, "child_material": cm,
                "parent_part": ppart, "child_part": cpart,
                "frame": e.get("frame"),
                "must_decide": [
                    "螺纹规格(M3/M4/M5/…)",
                    "长度(按被连接件叠层厚度)",
                    "紧固方式(螺栓/螺钉+螺母/热熔螺母/自攻)",
                    "沉孔/通孔形式(决定是否要改零件几何)",
                    "拧紧扭矩档(与工艺卡默认档一致或特化)",
                ],
                "missing_for_calc": [
                    "被连接件的孔位与孔径(资产层未建模安装孔)",
                    "叠层厚度(取决于最终装配方案)",
                    "载荷方向与大小(该连接的工况)",
                ],
                "status": e.get("status", "undeclared"),
            })

        out_dir = args.out or os.path.join(ROOT, "apps", app, "manufacturing", "assembly")
        os.makedirs(out_dir, exist_ok=True)
        json_doc = {
            "schema": "simspace-fastener-decision/1.0",
            "app": app,
            "note": "★ 本表**不含任何编造的紧固件**：候选池只列目录里确实存在的条目;"
                    "每条连接列出必须由工程决定的项与连接级核算还缺的数据。",
            "pool": pool,
            "pool_count": len(pool),
            "edges": rows,
            "counts": {
                "edges_total": len(rows),
                "declared": sum(1 for r in rows if r.get("status") == "declared"),
                "to_decide": len(rows),
                "pool_available": len(pool),
            },
        }
        json_path = os.path.join(out_dir, "fastener_decision.json")
        json.dump(json_doc, open(json_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

        # 人读版
        md = [f"# {app} · 紧固件拍板表（{len(rows)} 条连接）", "",
              "> **本表不含编造的紧固件**。第 1 步：从**候选池**里圈定要用的件；",
              "> 第 2 步：逐连接绑定（每条列出必须决定的项与核算缺口）。", "",
              "## 第 1 步 · 候选池（目录里确实存在的紧固件）", "",
              "| id | 名称 | 类别 | 材料 | 规格 | 来源 |", "|---|---|---|---|---|---|"]
        if not pool:
            md.append("| — | **目录里没有紧固件条目** | | | | | ⇒ 全部需选型（无目录依据） |")
        for f in pool:
            md.append(f"| `{f['id']}` | {f['name']} | {f.get('kind','')} | {f['material']} | {f['specs']} | {f['source']} |")
        md += ["", "## 第 2 步 · 逐连接绑定", "",
               "| # | 父件 | 子件 | 父材料 | 子材料 | 必须决定 | 核算还缺 | 状态 |",
               "|---|---|---|---|---|---|---|---|"]
        for i, r in enumerate(rows, 1):
            md.append(f"| {i} | `{r['parent']}` | `{r['child']}` | {r['parent_material'] or '—'} | "
                      f"{r['child_material'] or '—'} | {'; '.join(r['must_decide'])} | "
                      f"{'; '.join(r['missing_for_calc'])} | {r['status']} |")
        md += ["", f"**统计**：连接 {len(rows)} 条 · 已声明 {out_doc_counts(json_doc)} · 待绑定 {len(rows)} · 候选池 {len(pool)} 个", ""]
        md_path = os.path.join(out_dir, "fastener_decision.md")
        open(md_path, "w", encoding="utf-8").write("\n".join(md))
        print(f"  [{app}] 连接 {len(rows)} 条 · 候选池 {len(pool)} 个 · 已声明 {out_doc_counts(json_doc)} "
              f"⇒ {md_path}")
    return 0


def out_doc_counts(doc):
    return doc["counts"]["declared"]


if __name__ == "__main__":
    sys.exit(main())
