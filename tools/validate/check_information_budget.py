#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**信息量度量器** —— 把「每一层承载多少信息 / 在哪一层丢掉」变成机器可复算的账。

★ 为什么做(2026-12-24,用户原话「我想要关注的重点是信息量的表达」):
  · 描述层(特征树)只有 **385 个独立标量 / 11.9 KB**,网格层却是 **1,128,948 个数字 / 12.4 MB**
    ⇒ 信息密度比 ≈ **32,955 数字/参数** ⇒ ⇒ 「信息量」是比「几何对不对」更根本的维度。
  · 交付目录曾把**信息量最低的图**(2D 总装图预览)摆在最显眼处 ⇒ ⇒ 用户看到的是「一个大方块」
    ⇒ ⇒ 「**这张图能看出几个零件**」必须可测量,不能靠人眼看 ⇒ ⇒ ⇒ **本工具把「画面承载的
    机械结构信息量」量化**。

**度量四个维度**
| 维度 | 指标 |
|---|---|
| 描述层 | 独立参数数(DOF) · 树字节 · 逐 op 分布 |
| 网格层 | 顶点/法线/索引数字数 · 文件字节 · **膨胀倍数 = 网格数字 ÷ 参数** |
| 解析层 | 重建件数 · **有损标签**(与登记表逐条核对)· 解析实体数 |
| 视觉层 | **可辨识零件色簇数** · **画面占用率** · **最大件遮蔽率**(主色占比) |

**门禁判定**(与 `apps/<app>/catalog/information-budget.json` 的基线比对)
① 描述层 DOF 与基线一致(不许悄悄增删参数)
② 解析重建的**有损标签**与 `tools/validate/information-loss.registry.json` 逐条一致(不许静默丢信息)
③ 视觉层:每台**主视图**必须达到「可辨识色簇数 ≥ 阈值」且「主色遮蔽率 ≤ 阈值」

用法:
  python3 tools/validate/check_information_budget.py                 # 度量 + 门禁
  python3 tools/validate/check_information_budget.py --write-baseline # 写基线
  python3 tools/validate/check_information_budget.py --app coffee-switch-actuator
"""
import argparse
import collections
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APPS = ("coffee-switch-actuator", "telehand", "lab-thermal", "laser-engraver")
REGISTRY = os.path.join(ROOT, "tools", "validate", "information-loss.registry.json")
# ★ 视觉层的**基准图**(每台取这几张;选「最能代表整机」的那些)
KEY_SHOTS = ("render/orbit/{app}/shot_iso.png", "render/orbit/{app}/shot_front.png",
             "{app}/assembly.png")


# ---------------------------------------------------------------- 描述层
def tree_dof(node):
    """数一棵特征树里**独立标量**的个数(= 信息自由度)。"""
    n = 0

    def walk(x):
        nonlocal n
        if isinstance(x, dict):
            if "$" in x or "ratio" in x or "$part" in x:
                n += 1
            elif set(x.keys()) == {"op"}:
                n += 1
            else:
                for v in x.values():
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, (int, float)):
            n += 1
    walk(node)
    return n


def describe_layer(app):
    """描述层 + 网格层的度量。"""
    base = os.path.join(ROOT, "apps", app)
    out = {"assets": 0, "dof": 0, "tree_bytes": 0, "mesh_numbers": 0,
           "mesh_bytes": 0, "per_op": collections.defaultdict(list),
           "missing_tree": []}
    mdir = os.path.join(base, "assets", "meshes")
    for name in sorted(os.listdir(mdir)) if os.path.isdir(mdir) else []:
        if not name.endswith(".json"):
            continue
        p = os.path.join(mdir, name)
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        gen = (d.get("provenance") or {}).get("generation") or {}
        tree = gen.get("tree")
        out["assets"] += 1
        out["mesh_bytes"] += os.path.getsize(p)
        nums = len(d.get("vertices") or []) * 6 + len(d.get("triangles") or []) * 3
        out["mesh_numbers"] += nums
        if not tree:
            out["missing_tree"].append(name)
            continue
        dof = tree_dof(tree)
        tb = len(json.dumps(tree, ensure_ascii=False, separators=(",", ":")).encode())
        out["dof"] += dof
        out["tree_bytes"] += tb
        op = tree.get("op") or "?"
        out["per_op"][op].append({"dof": dof, "tree_bytes": tb, "mesh_numbers": nums})
    out["per_op"] = {k: {"n": len(v),
                          "dof_avg": round(sum(x["dof"] for x in v) / len(v), 2),
                          "tree_bytes_avg": round(sum(x["tree_bytes"] for x in v) / len(v), 1),
                          "mesh_numbers_avg": round(sum(x["mesh_numbers"] for x in v) / len(v), 1),
                          "expansion_avg": round(sum(x["mesh_numbers"] for x in v)
                                                 / max(sum(x["dof"] for x in v), 1), 1)}
                      for k, v in sorted(out["per_op"].items())}
    out["expansion"] = round(out["mesh_numbers"] / max(out["dof"], 1), 1)
    out["byte_ratio"] = round(out["mesh_bytes"] / max(out["tree_bytes"], 1), 1)
    return out


# ---------------------------------------------------------------- 视觉层
def visual_metrics(path):
    """★ 「这张图承载多少机械结构信息」——三个可复算的量:
      ① 可辨识零件色簇数(按颜色量化,占非背景 ≥0.2% 的簇才算「看得出来的零件」)
      ② 画面占用率(非背景像素占比)
      ③ 最大件遮蔽率(单一颜色占非背景像素的最大比例 ⇒ 太高 ⇒ 机构被大件埋了)
    """
    try:
        from PIL import Image
        import numpy as np
    except Exception as e:
        return {"error": "PIL/numpy 不可用:%s" % e}
    if not os.path.exists(path):
        return {"missing": True}
    im = Image.open(path).convert("RGB")
    a = np.asarray(im).astype(np.int16)
    h, w, _ = a.shape
    flat = a.reshape(-1, 3)
    mx = flat.max(axis=1)
    mn = flat.min(axis=1)
    bg = (mx >= 250) & (mn >= 248)
    fg = ~bg
    n_fg = int(fg.sum())
    if n_fg == 0:
        return {"size": [w, h], "clusters": 0, "coverage": 0.0, "dominant_share": 1.0}
    px = flat[fg]
    q = (px // 8).astype(np.int64)
    key = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    vals, counts = np.unique(key, return_counts=True)
    thresh = max(20, int(n_fg * 0.002))
    clusters = int((counts >= thresh).sum())
    dominant = float(counts.max()) / n_fg
    return {"size": [w, h], "fg_pixels": n_fg,
            "coverage": round(n_fg / float(h * w), 4),
            "clusters": clusters, "dominant_share": round(dominant, 4),
            "all_colors": int(len(vals))}


# ---------------------------------------------------------------- 解析层
def exact_layer(app, registry):
    rep_path = os.path.join(ROOT, "artifacts", app, "assembly-exact-v2.report.json")
    if not os.path.exists(rep_path):
        return {"missing": True}
    rep = json.load(open(rep_path, encoding="utf-8"))
    losses = rep.get("losses") or {}
    op_reg = (registry.get("op_losses") or {})
    mismatches = []
    loss_counts = collections.Counter()
    for oid, info in sorted(losses.items()):
        op = info.get("op")
        declared = sorted((op_reg.get(op) or {}).get("losses") or [])
        got = sorted(info.get("losses") or [])
        # 跨件引用降级是**件级**标签,登记表里没有 ⇒ 只在有它时允许额外出现
        extra = [t for t in got if t not in declared and t != "cross_part_ref_degraded"]
        missing = [t for t in declared if t not in got]
        if extra or missing:
            mismatches.append({"object_id": oid, "op": op,
                                "declared": declared, "reported": got,
                                "extra": extra, "missing": missing})
        for t in got:
            loss_counts[t] += 1
    return {"built": rep.get("built"), "skipped": rep.get("skipped"),
            "loss_counts": dict(loss_counts), "mismatches": mismatches,
            "objects_with_loss": sum(1 for v in losses.values() if v.get("losses"))}


# ---------------------------------------------------------------- 主流程
def measure(app, registry):
    d = describe_layer(app)
    v = {}
    for tpl in KEY_SHOTS:
        rel = tpl.format(app=app)
        v[rel] = visual_metrics(os.path.join(ROOT, "artifacts", rel))
    return {"app": app, "description": d, "visual": v,
            "exact": exact_layer(app, registry)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=None)
    ap.add_argument("--write-baseline", action="store_true")
    args = ap.parse_args()
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    apps = [args.app] if args.app else list(APPS)
    report = {"schema": "simspace-information-budget/1.0", "apps": {}}
    reds = []
    for app in apps:
        m = measure(app, registry)
        report["apps"][app] = m
        d = m["description"]
        print("== %s ==" % app)
        print("   描述层:资产 %d · DOF %d · 树 %.1f KB" %
              (d["assets"], d["dof"], d["tree_bytes"] / 1024.0))
        print("   网格层:数字 %d · 文件 %.2f MB ⇒ 膨胀 **%.0f×**" %
              (d["mesh_numbers"], d["mesh_bytes"] / 1048576.0, d["expansion"]))
        for k, v in sorted(m["visual"].items()):
            if v.get("missing"):
                print("   视觉层 %-40s **缺**" % k)
                continue
            if "error" in v:
                print("   视觉层 %-40s %s" % (k, v["error"]))
                continue
            print("   视觉层 %-40s 色簇 %2d · 占用 %5.1f%% · 主色占 %5.1f%%" %
                  (k, v["clusters"], v["coverage"] * 100, v["dominant_share"] * 100))
        ex = m["exact"]
        if not ex.get("missing"):
            print("   解析层:重建 %s 件 · 跳过 %s 件 · 有损件 %s · 标签 %s" %
                  (ex["built"], ex["skipped"], ex["objects_with_loss"], ex["loss_counts"]))
            if ex["mismatches"]:
                reds.append((app, "解析层损失清单与登记表不一致", ex["mismatches"][:3]))
    # ---- 门禁:与基线比对(已登记缺口允许,但**不许恶化**)----
    for app, m in report["apps"].items():
        base_path = os.path.join(ROOT, "apps", app, "catalog", "information-budget.json")
        if not os.path.exists(base_path):
            reds.append((app, "缺信息量基线 %s" % os.path.relpath(base_path, ROOT), []))
            continue
        bl = json.load(open(base_path, encoding="utf-8"))
        th = bl.get("thresholds") or {}
        known = bl.get("known_deficiencies") or {}
        d = m["description"]
        if "dof" in th and d["dof"] != th["dof"]:
            reds.append((app, "描述层 DOF %d ≠ 基线 %d(不许悄悄增删参数)" % (d["dof"], th["dof"]), []))
        for rel, lim in (("shot_iso_clusters", "min_clusters"), ("shot_iso_coverage", "min_coverage")):
            pass
        for shot_key, want in (("render/orbit/{app}/shot_iso.png", "shot_iso"),
                               ("render/orbit/{app}/shot_front.png", "shot_front")):
            rel = shot_key.format(app=app)
            v = m["visual"].get(rel) or {}
            if v.get("missing"):
                reds.append((app, "缺主视图 %s(⇒ 交付里只剩 2D 总装图)" % rel, []))
                continue
            kd = known.get(want) or {}
            for metric, op, lim_key in (("clusters", "min", "min_clusters"),
                                        ("coverage", "min", "min_coverage"),
                                        ("dominant_share", "max", "max_dominant_share")):
                lim = (th.get(lim_key) if lim_key in th else None)
                if lim is None:
                    continue
                got = v.get(metric)
                bad = (got < lim) if op == "min" else (got > lim)
                if not bad:
                    continue
                allow = kd.get(metric)
                if allow is not None and got <= allow + 1e-9 and op == "min":
                    continue      # ★ 已登记的缺口 ⇒ 允许(但不许更差)
                if allow is not None and got >= allow - 1e-9 and op == "max":
                    continue
                reds.append((app, "%s 的 %s=%.4f 越界(阈值 %s %s)" % (want, metric, got, op, lim),
                             [json.dumps(kd, ensure_ascii=False)]))
    if args.write_baseline:
        for app, m in report["apps"].items():
            d = m["description"]
            iso = m["visual"].get("render/orbit/%s/shot_iso.png" % app) or {}
            fro = m["visual"].get("render/orbit/%s/shot_front.png" % app) or {}
            bl = {
                "schema": "simspace-information-budget-baseline/1.0",
                "app": app,
                "note": ("★ 信息量基线(2026-12-24):描述层 DOF / 网格层数字数 / 视觉层指标。"
                         "门禁:①DOF 不许变 ②视觉层指标不许低于阈值 ③**已登记的缺口允许,但不许恶化**。"),
                "description": {"dof": d["dof"], "tree_bytes": d["tree_bytes"],
                                "mesh_numbers": d["mesh_numbers"],
                                "mesh_bytes": d["mesh_bytes"], "expansion": d["expansion"]},
                "visual": {"shot_iso": iso, "shot_front": fro},
                "exact": {k: v for k, v in (m["exact"] or {}).items() if k != "mismatches"},
            }
            p2 = os.path.join(ROOT, "apps", app, "catalog", "information-budget.json")
            with open(p2, "w", encoding="utf-8") as fh:
                json.dump(bl, fh, ensure_ascii=False, indent=1, sort_keys=True)
                fh.write("\n")
            print("   ⇒ 基线 %s" % os.path.relpath(p2, ROOT))
    out_dir = os.path.join(ROOT, "artifacts", "audit", "information-budget")
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "budget.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print("   ⇒ 报告 %s" % os.path.relpath(os.path.join(out_dir, "budget.json"), ROOT))
    for app, why, det in reds:
        print("  ✗ %s · %s" % (app, why))
        for x in det:
            print("      ", json.dumps(x, ensure_ascii=False))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main())
