#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**模型粒度（保真度等级）跨级一致性检查器** —— 讨论稿的落地实现。

> **问题**（用户原话）："每一次模型力度的上升和下降……一方面要保证它的一致性，
> 就是一定要是同一个东西，不能说发生偏移（比如本来是直径 1 厘米的齿轮，
> 你做了粒度变换之后变成了直径 1.5 厘米的齿轮，这个就不对了）"。
>
> **本工具的定位**：把"跨级一致性"变成**可机检的跨级不变量检查**。
> 目前实现 **齿轮传动链**这一个样例（我们数据最全的一处），给出可扩展的机制。

## 粒度等级的定义（本工具采用的口径）

| 等级 | 名称 | 齿轮上"建模了什么" | 啮合是**结果**还是**假定** | 我们仓里的对应物 |
|---|---|---|---|---|
| **L0** | 机构级 | 什么都不建，**假定整套齿轮机构工作正常** | 假定 | 无（纯声明） |
| **L1** | 尺寸级 | 只给尺寸（Ø/齿宽/模数/齿数/压力角），齿轮 = **圆柱** | **假定** | `space/gear-train-A.json` 的 `geom_shape=cylinder` + `gear_*` 属性 |
| **L2** | 几何级 | **真渐开线齿廓**（点列/解析齿面） | 假定（接触用包络） | `artifacts/gear-design-A/profiles/*.csv` + `gear-report.json` |
| **L3** | 接触级 | 齿面**接触力学**（法向力/接触点/滑移） | **结果** | 尚未建模（诚实登记） |
| **L4** | 制造级 | 齿形公差/齿面粗糙/装配偏差 | 结果 + 不确定度 | 公差带已进模型（`fit_chain`），齿面粗糙未建模 |

## 跨级不变量（**必须守恒**，否则就是"漂移"）

对同一对齿轮，跨 L1/L2 必须一致的量：
**模数 m · 齿数 z · 压力角 α · 齿顶圆 d_a · 齿宽 b · 中心距 a · 传动比 i**。

## 现象覆盖表（粒度不是"精度轴"，是"**现象集合轴**"）

| 现象 | L0 | L1 | L2 | L3 | L4 |
|---|---|---|---|---|---|
| 传动比/转速 | 假定 | 可算 | 可算 | 可算 | 可算 |
| 中心距/装配 | 假定 | 可算 | 可算 | 可算 | 可算 |
| **根切/齿根干涉** | 不可见 | **不可见** | **可见** | 可见 | 可见 |
| 齿面接触应力 | 不可见 | 不可见 | 近似(包络) | 可见 | 可见 |
| 齿形公差影响 | 不可见 | 不可见 | 不可见 | 不可见 | 可见 |

⇒ **粗级看不到的现象，只能记"未覆盖"（判定记录第 4 槽），不能记"通过"。**
   这条是"看起来对"的反面，也是 L1 的 `gear_kind=involute_spur` 却 `geom_shape=cylinder` 的要害。

用法: python3 tools/validate/fidelity_levels.py [--json <报告>]
"""
import json
import math
import os
import sys

ROOT = "/opt/simspace"


def load(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def gear_invariants_l1(space):
    """L1：从空间定义取齿轮的标称量（米 ⇒ mm）。"""
    out = {}
    for m in space.get("members", []):
        a = m.get("attrs", {})
        if "gear_teeth" not in a:
            continue
        # ★ **单位口径**:只有长度类(米⇒毫米)才换算;**齿数(个)与压力角(度)不换算**
        #   (此前把齿数/压力角也 ×1000 ⇒ 报出 12 个假"漂移")
        def num(k):
            if k in a and isinstance(a[k].get("value"), (int, float)):
                return float(a[k]["value"])
            return None

        def mm(k):
            v = num(k)
            return None if v is None else v * 1000.0

        out[m["id"]] = {
            "z": num("gear_teeth"),
            "m": mm("gear_module"),
            "alpha": num("gear_pressure_angle_deg"),
            "shift": num("gear_profile_shift"),
            "d_a": mm("geom_size_x"),
            "b": mm("geom_size_z"),
            "shaft_d": mm("gear_shaft_dia"),
            "mate": a.get("gear_mate", {}).get("value"),
            "shape": a.get("geom_shape", {}).get("value"),
        }
    return out


def gear_invariants_l2(report):
    """L2：从真齿廓产物取解析量。"""
    out = {}
    for gid, g in (report.get("gears") or {}).items():
        out[gid] = {
            "z": g.get("teeth") or g.get("z"),
            "m": g.get("module_mm"),
            "alpha": g.get("pressure_angle_deg"),
            "d_a": g.get("d_a_mm"),
            "b": g.get("face_width_mm"),
            "pair_a": (g.get("pair") or {}).get("a_mm"),
            "eps_alpha": (g.get("pair") or {}).get("eps_alpha"),
            "defects": g.get("defects") or [],
        }
    return out


def rel(a, b):
    if a is None or b is None:
        return None
    return abs(a - b) / max(abs(b), 1e-12)


def main():
    space = load(os.path.join(ROOT, "apps/laser-engraver/space/gear-train-A.json"))
    report = load(os.path.join(ROOT, "artifacts/gear-design-A/gear-report.json"))
    if not space or not report:
        print("fidelity_levels: 缺齿轮数据(space/gear-train-A.json 或 artifacts/gear-design-A/gear-report.json)")
        return 2

    l1 = gear_invariants_l1(space)
    l2 = gear_invariants_l2(report)

    print("== 粒度跨级一致性(L1 尺寸级 ↔ L2 几何级 · 齿轮链)==")
    print(f"{'齿轮':22}{'不变量':10}{'L1':>14}{'L2':>14}{'相对差':>10}  判定")
    bad = 0
    checked = 0
    rows = []
    for gid, g1 in sorted(l1.items()):
        g2 = l2.get(gid)
        if not g2:
            print(f"{gid:22}{'—':10}{'L2 无此件':>14}")
            continue
        inv = [
            ("模数 m", g1["m"], g2["m"]),
            ("齿数 z", g1["z"], g2["z"]),
            ("压力角 α", g1["alpha"], g2["alpha"]),
            ("齿顶圆 d_a", g1["d_a"], g2["d_a"]),
            ("齿宽 b", g1["b"], g2["b"]),
        ]
        for name, v1, v2 in inv:
            if v1 is None or v2 is None:
                continue
            r = rel(v1, v2)
            ok = r <= 1e-6
            checked += 1
            if not ok:
                bad += 1
            print(f"{gid:22}{name:10}{v1:14.4f}{v2:14.4f}{r:10.2e}  {'✓' if ok else '✗ 漂移'}")
            rows.append({"gear": gid, "invariant": name, "L1": v1, "L2": v2, "rel_diff": r, "consistent": ok})
        # 中心距：L1 可由 m(z1+z2)/2 推导 ⇒ 与 L2 的 pair.a 比对
        mate = g1.get("mate")
        if mate and mate in l1 and l1[mate].get("m") and g1.get("m"):
            a_l1 = g1["m"] * (g1["z"] + l1[mate]["z"]) / 2.0
            a_l2 = g2.get("pair_a")
            if a_l2:
                r = rel(a_l1, a_l2)
                ok = r <= 1e-6
                checked += 1
                if not ok:
                    bad += 1
                print(f"{gid:22}{'中心距 a':10}{a_l1:14.4f}{a_l2:14.4f}{r:10.2e}  {'✓' if ok else '✗ 漂移'}  (由 L1 的 m/z 推导)")
                rows.append({"gear": gid, "invariant": "中心距 a", "L1_derived": a_l1, "L2": a_l2,
                             "rel_diff": r, "consistent": ok})

    print()
    print("== 现象覆盖表(粒度 = 现象集合轴,不是精度轴)==")
    # ★ 覆盖表**从真源读**(apps/laser-engraver/catalog/fidelity.json 的 coverage_tables)
    #   —— 原来这张表是本工具里的字面量 ⇒ 改了真源门禁也不会知道。
    cover = []
    cov_lv = ["L0", "L1", "L2", "L3", "L4"]
    try:
        _decl = json.load(open(os.path.join(ROOT, "apps", "laser-engraver", "catalog", "fidelity.json"),
                              encoding="utf-8"))
        _ct = (_decl.get("coverage_tables") or {}).get("gear-train-A") or {}
        cover = [tuple(r) for r in (_ct.get("rows") or [])]
        cov_lv = _ct.get("levels") or cov_lv
    except Exception as exc:
        print("!! 读不到真源覆盖表(apps/laser-engraver/catalog/fidelity.json):%s" % exc)
    if not cover:
        print("!! 真源里没有 coverage_tables[gear-train-A] ⇒ 覆盖表缺失(**不猜、不用默认值**)")
        return 1
    print(f"{'现象':18}" + "".join("%-10s" % c for c in cov_lv))
    for row in cover:
        print(f"{row[0]:18}" + "".join("%-10s" % c for c in row[1:1 + len(cov_lv)]))
    print()
    print("★ **L1 的齿轮是圆柱(`geom_shape=cylinder`)⇒ 根切/干涉在 L1 不可见**")
    print("  ⇒ 粗级对不可见现象只能记「未覆盖」(判定记录第 4 槽)，**不能记「通过」**。")
    l2_defects = [(gid, g.get("defects")) for gid, g in l2.items() if g.get("defects")]
    if l2_defects:
        print("★ L2 实际查出的缺陷(在 L1 不可见):")
        for gid, ds in l2_defects:
            for d in ds:
                print(f"    {gid}: {json.dumps(d, ensure_ascii=False)[:150]}")

    out = {"levels": ["L0 机构级", "L1 尺寸级", "L2 几何级", "L3 接触级(未建模)", "L4 制造级(部分)"],
           "checked": checked, "inconsistent": bad, "rows": rows,
           "coverage": [list(r) for r in cover]}
    if "--json" in sys.argv:
        p = sys.argv[sys.argv.index("--json") + 1]
        json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"\n报告:{p}")
    print(f"\n结果:{'跨级一致 ✓(检查 ' + str(checked) + ' 项,漂移 ' + str(bad) + ' 项)' if bad == 0 else f'有漂移 {bad}/{checked}'}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
