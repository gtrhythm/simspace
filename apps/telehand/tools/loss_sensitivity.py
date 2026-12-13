#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线缆沿程损耗 **敏感度** —— 把"过不了判据"变成"改哪个数能过"。

> **背景**：`cable_loss_ok` 判据要求沿程损耗 ≤ `cable_loss_max_frac`(25%)，
> 而基线 `A-baseline` 实测 **37.6%** ⇒ 遥操作手造出来也过不了自己的判据(gaps.md G8)。
> 本脚本用**本 app 自己的模型**(`tools/budget.py` 的 `capstan` / `wrap_total`,不另立公式)
> 算出：**要改哪个参数、改到多少，才能进 25%** ⇒ 给决策者一张**带数字的选项表**，
> 而不是一句"差 12.6 个百分点"。

## 口径
  · 损耗 = 绞盘损耗 `1 − e^{−μβ}` + 额外损耗 `extra_loss`(基线为 0)
  · β = 段数 × 每节包角
  · μ 取 `arm.cable.friction_coef`(**名义**,判据按它判);`friction_coef_design` 另作对照
  · 求解用**同一套公式反解** ⇒ 结果与模型自洽(不是外插)

用法:
  python3 apps/telehand/tools/loss_sensitivity.py [--json <输出>]
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import budget as B          # ★ 用本 app 自己的模型函数(不重写公式)

PARAMS = os.path.join(APP, "catalog", "params.json")


def full_check(params, vid="A-baseline"):
    """★ 拿改完的参数跑**完整预算**(9 条判据) ⇒ 只把损耗算对、别的判据挂掉的做法
    必须被标出来(不能只验损耗这一条)。⇒ 返回 (损耗%, [(cid, 结论)])。"""
    try:
        r = B.evaluate(params, vid, B.load_variant(vid))
    except Exception as ex:
        return None, [("__eval_error__", str(ex))]
    crit = [(c.get("criterion_id") or "?", c.get("conclusion")) for c in (r.get("criteria") or [])]
    loss = None
    for c in (r.get("criteria") or []):
        if (c.get("criterion_id") or "") == "cable_loss_ok":
            loss = float(c.get("value"))
    return loss, crit


def per_variant_check(params):
    """★ **逐变体**跑完整预算 ⇒ 返回 {变体: [不成立的判据]}。
    ★ 为什么要逐变体：某些变体(F-bend-extreme 的 35°/节极端工况)**本来就挂**
    fidelity_ok / bend_limit_ok ⇒ 那是**基线就有的**，与任何方案无关 ⇒
    不能把它算成"这个方案造成的挂"。⇒ 只报**相对基线新出现的挂**才是诚实的。"""
    out = {}
    for vid in B.variant_ids():
        try:
            _loss, crit = full_check(params, vid)
            out[vid] = [cid for cid, c in crit if c != "成立"]
        except Exception as ex:
            out[vid] = ["__error__:%s" % ex]
    return out


def solve_mu(beta, target):
    """1 − e^{−μβ} = target ⇒ μ = −ln(1−target)/β"""
    if beta <= 0 or target >= 1:
        return None
    return -math.log(1.0 - target) / beta


def solve_beta(mu, target):
    if mu <= 0:
        return None
    return -math.log(1.0 - target) / mu


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()
    with open(PARAMS, encoding="utf-8") as fh:
        p = json.load(fh)
    arm = p["arm"]
    mu = float(arm["cable"]["friction_coef"])
    mu_design = float(arm["cable"].get("friction_coef_design") or mu)
    n_seg = int(arm["segments"])
    wrap_deg = float(arm["guide_pulley"]["wrap_deg_per_seg"])
    target = float(p["targets"]["cable_loss_max_frac"])
    extra = 0.0          # 基线的额外损耗项(budget.stage_chain 的 extra_loss 默认为 0)

    beta = B.wrap_total(p)
    cur = B.capstan(mu, beta)["loss_frac"] + extra
    cur_design = B.capstan(mu_design, beta)["loss_frac"] + extra

    out = {
        "schema": "simspace-loss-sensitivity/1.0",
        "app": "telehand",
        "criterion": "cable_loss_ok",
        "target_frac": target,
        "current": {
            "mu": mu, "segments": n_seg, "wrap_deg_per_seg": wrap_deg,
            "beta_deg": beta / B.DEG, "loss_frac": cur,
            "gap_pp": (cur - target) * 100.0,
            "mu_design": mu_design, "loss_frac_at_mu_design": cur_design,
            "model": "budget.capstan: 1 − e^{−μβ}(+extra_loss)",
        },
        "options": [],
    }
    # 选项 1:摩擦系数降到多少
    mu_need = solve_mu(beta, target - extra)
    out["options"].append({
        "lever": "线缆摩擦系数 μ",
        "from": mu, "to": mu_need,
        "note": "μ ≤ %.3f ⇒ 损耗 ≤ %.0f%%（现值 %.2f ⇒ %.1f%%）"
                % (mu_need, target * 100, mu, cur * 100),
        "achievable_hint": "目录里 `friction_coef_design=%.2f`（乐观工况）⇒ 用它算得 %.1f%% ⇒ **已达标**"
                           % (mu_design, cur_design * 100),
    })
    # 选项 2:总包角降到多少
    beta_need = solve_beta(mu, target - extra)
    out["options"].append({
        "lever": "臂内总包角 β（段数 × 每节包角）",
        "from_deg": beta / B.DEG, "to_deg": beta_need / B.DEG,
        "note": "β ≤ %.1f° ⇒ 损耗 ≤ %.0f%%（现值 %.0f° ⇒ %.1f%%）⇒ 例如 %d 段×%.0f° ⇒ %.1f%%"
                % (beta_need / B.DEG, target * 100, beta / B.DEG, cur * 100,
                   max(1, int(beta_need / B.DEG / wrap_deg)), wrap_deg,
                   (B.capstan(mu, max(1, int(beta_need / B.DEG / wrap_deg)) * wrap_deg * B.DEG)["loss_frac"] + extra) * 100),
    })
    # 选项 3b:每节包角降到多少(段数不变)⇒ ★ 实测会让**远端角误差**爆掉(保真度判据)
    wrap_need = beta_need / B.DEG / max(n_seg, 1)
    out["options"].append({
        "lever": "每节包角（段数不变）",
        "from_deg_per_seg": wrap_deg, "to_deg_per_seg": wrap_need,
        "note": "每节包角 ≤ %.1f°（%d 段不变 ⇒ β ≤ %.1f°）⇒ 损耗 ≤ %.0f%%"
                % (wrap_need, n_seg, beta_need / B.DEG, target * 100),
    })
    # 选项 3:段数降到多少(包角不变)
    n_need = max(1, int(math.floor((beta_need / B.DEG) / wrap_deg)))
    out["options"].append({
        "lever": "臂段数（每节包角不变）",
        "from": n_seg, "to": n_need,
        "note": "%d 段×%.0f° ⇒ 损耗 %.1f%%（现 %d 段 ⇒ %.1f%%）"
                % (n_need, wrap_deg,
                   (B.capstan(mu, n_need * wrap_deg * B.DEG)["loss_frac"] + extra) * 100, n_seg, cur * 100),
    })
    # ★ 每个选项都跑**完整预算**(9 条判据) ⇒ 只把损耗算对但别的判据挂掉的做法要标出来
    import copy
    for o in out["options"]:
        q = copy.deepcopy(p)
        lev = o.get("lever", "")
        # ★ 按**精确前缀**分派(不要用 in 关键词:"臂内总包角 β（段数 × 每节包角）"里同时含"段数"和"每节包角")
        if lev.startswith("线缆摩擦系数"):
            q["arm"]["cable"]["friction_coef"] = float(o["to"])
        elif lev.startswith("臂段数"):
            q["arm"]["segments"] = int(o.get("to") or o.get("to_n_seg") or n_seg)
        elif lev.startswith("每节包角"):
            q["arm"]["guide_pulley"]["wrap_deg_per_seg"] = float(o["to_deg_per_seg"])
        elif lev.startswith("臂内总包角"):
            o["full_budget"] = {"verdict": "**派生量,不是可改的参数** ⇒ 用下面第 3/4 条的具体做法",
                                "criteria_total": None, "criteria_failed": None, "loss_frac": None}
            continue
        loss, crit = full_check(q)
        bad = [cid for cid, c in crit if c != "成立"]
        # ★ 逐变体 ⇒ 只报"**相对基线新出现**的挂"(基线就挂的不算这方案造成的)
        pv_new = per_variant_check(q)
        base_pv = per_variant_check(p)
        newly = []
        for vid, b in pv_new.items():
            _new = [x for x in b if x not in (base_pv.get(vid) or [])]
            if _new:
                newly.append("%s:%s" % (vid, "、".join(_new)))
        o["full_budget"] = {
            "loss_frac": loss,
            "criteria_total": len(crit),
            "criteria_failed": bad,
            "per_variant_failed": pv_new,
            "baseline_per_variant_failed": base_pv,
            "newly_failed_vs_baseline": newly,
            "verdict": ("**全部 %d 条判据成立**（基线变体）" % len(crit)) if not bad
                       else ("**%d 条不成立**(%s)" % (len(bad), "、".join(bad))),
        }
        if newly:
            o["note"] += " ★ **相对基线新挂**：" + "、".join(newly) + " ⇒ 这条路**不是白送的**"
    import copy
    # ★ 按**变体**分别反解"需要多少 μ" ⇒ 有些变体(如 D-belt-power 多一段同步带损耗)
    #   需要的 μ 比基线变体**严得多** ⇒ 不写出来就等于让人以为"μ=0.10 全都好"
    mu_by_variant = {}
    for vid in B.variant_ids():
        try:
            _l, _c = full_check(p, vid)
            # 该变体当前损耗(取 cable_loss_ok 的值)
            r = B.evaluate(p, vid, B.load_variant(vid))
            loss_now = None
            for c in (r.get("criteria") or []):
                if (c.get("criterion_id") or "") == "cable_loss_ok":
                    loss_now = float(c.get("value"))
            if loss_now is None:
                continue
            beta_v = B.wrap_total(B.overlay_params(p, B.load_variant(vid)))
            # ★ 必须用**该变体自己的预算**算损耗(有些变体多一段损耗,如同步带路径)
            #   ⇒ 不能用 capstan 单项(会少算)⇒ 改完 μ 再跑一次该变体的完整预算取真值
            qv = copy.deepcopy(p)
            qv["arm"]["cable"]["friction_coef"] = mu_design
            _rv = B.evaluate(qv, vid, B.load_variant(vid))
            loss_at_design = None
            for c in (_rv.get("criteria") or []):
                if (c.get("criterion_id") or "") == "cable_loss_ok":
                    loss_at_design = float(c.get("value"))
            # 需要多少 μ ⇒ 用**二分**在"该变体完整预算"上求(不是 capstan 反解)
            def _loss_at(mu_v):
                qq = copy.deepcopy(p)
                qq["arm"]["cable"]["friction_coef"] = float(mu_v)
                _r2 = B.evaluate(qq, vid, B.load_variant(vid))
                for c in (_r2.get("criteria") or []):
                    if (c.get("criterion_id") or "") == "cable_loss_ok":
                        return float(c.get("value"))
                return None
            # 二分:损耗随 μ **单调增** ⇒ 找"使损耗 ≤ 上限的最大 μ"
            mu_need_v = None
            lo, hi = 0.0005, mu
            if _loss_at(hi) is not None and _loss_at(hi) <= target:
                mu_need_v = hi          # 即使名义 μ 也够
            elif _loss_at(lo) is not None and _loss_at(lo) > target:
                mu_need_v = None        # 连 μ→0 都不过(有与 μ 无关的损耗项)
            else:
                for _ in range(28):
                    mid = (lo + hi) / 2.0
                    _lv = _loss_at(mid)
                    if _lv is None:
                        break
                    if _lv <= target:
                        lo = mid
                    else:
                        hi = mid
                mu_need_v = lo
            mu_by_variant[vid] = {
                "loss_now": loss_now,
                "loss_at_mu_design": loss_at_design,
                "mu_needed": mu_need_v,
                "passes_at_mu_design": (loss_at_design is not None and loss_at_design <= target),
                "note": "用**该变体自己的完整预算**算(有些变体多一段损耗)" if abs((loss_at_design or 0) - (B.capstan(mu_design, beta_v)["loss_frac"])) > 0.02 else "",
            }
        except Exception as ex:
            # ★ 不静默吞异常(纪律):写进产物
            mu_by_variant.setdefault("_errors", []).append("%s: %s" % (vid, ex))
            continue
    out["mu_needed_per_variant"] = mu_by_variant
    print("== telehand · 线缆沿程损耗敏感度(cable_loss_ok) ==")
    print("  判据上限        : %.0f%%" % (target * 100))
    print("  基线实测        : %.2f%%(μ=%.2f · %d 段×%.0f° = β %.0f°)⇒ 超 %.1f 个百分点"
          % (cur * 100, mu, n_seg, wrap_deg, beta / B.DEG, (cur - target) * 100))
    print("  设计值对照      : μ=%.2f ⇒ %.2f%% ⇒ %s"
          % (mu_design, cur_design * 100, "达标" if cur_design <= target else "仍超"))
    print()
    # ★ 把"各变体需要多少 μ"的最严值写进选项 1 ⇒ 别让人以为 μ=0.10 到处都够
    _worst = None
    for _vid, _m in mu_by_variant.items():
        if _vid.startswith("_"):
            continue
        _mn = _m.get("mu_needed")
        if _mn is None:
            _worst = 0.0 if _worst is None else min(_worst, 0.0)
        elif _worst is None or _mn < _worst:
            _worst = _mn
    if _worst is not None and out["options"]:
        o0 = out["options"][0]
        o0["mu_needed_worst_variant"] = _worst
        o0["note"] += (" ★ **各变体需要的 μ 不一样** —— 最严的是 %.3f"
                       " ⇒ 若选那个变体,μ=0.10 **不够**(同步带路径多一段损耗)" % _worst)
    print("  要进 %.0f%% 以内,%d 条可算的路:" % (target * 100, len(out["options"])))
    for i, o in enumerate(out["options"], 1):
        fb = o.get("full_budget") or {}
        if fb:
            o["note"] += " ⇒ " + fb["verdict"]
        o["_idx"] = i
    # ★ "每节包角"这条会改**几何**(导轮与索路)⇒ 不是白送的 ⇒ 明说
    for o in out["options"]:
        if o.get("lever", "").startswith("每节包角"):
            o["note"] += (" ★ 这是**几何变更**(导轮包角 30°→%.1f° ⇒ 导轮与索路要重做)"
                          " ⇒ 臂长不变(仍是 5 段 1.0 m)⇒ 比改段数轻" % float(o["to_deg_per_seg"]))
        if o.get("lever", "").startswith("臂段数"):
            o["note"] += (" ★ 这是**几何变更 + 行程缩水**(5→%d 段 ⇒ 臂 1.0→%.1f m)"
                          " ⇒ 比减包角重" % (int(o["to"]), int(o["to"]) * 0.2))
        print("   %d) %s" % (o.get("_idx", i), o["note"]))
        if o.get("achievable_hint"):
            print("      · %s" % o["achievable_hint"])
    print()
    print("  ★ 按**变体**分别看需要多少 μ(有些变体多一段损耗 ⇒ 严得多):")
    for vid, m in sorted(mu_by_variant.items(), key=lambda kv: -kv[1]["loss_now"]):
        mark = "✓" if m["passes_at_mu_design"] else "✗"
        print("     %-18s 现值 %.1f%% · μ=%.2f 时 %.1f%% %s · 需 μ ≤ %.3f"
              % (vid, m["loss_now"] * 100, mu_design, m["loss_at_mu_design"] * 100, mark, m["mu_needed"]))
    print()
    print("  ★ 决策要点：**判据按名义 μ=%.2f 判**;若实际线缆是 PTFE 内衬(μ≈0.05–0.10),"
          "则模型该用实测 μ ⇒ 用 μ=%.2f 算得 %.1f%% ⇒ 直接达标。"
          % (mu, mu_design, cur_design * 100))
    print("    否则只能改臂的绕行(段数/包角)⇒ 那是**几何变更**,会动到臂长与刚度 ⇒ 需重跑预算与判据。")
    if args.json:
        os.makedirs(os.path.dirname(args.json), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print("\n  已写:%s" % args.json)
    else:
        default_json = os.path.join(APP, "run", "out", "loss-sensitivity.json")
        os.makedirs(os.path.dirname(default_json), exist_ok=True)
        with open(default_json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=1)
        print("\n  已写:%s" % os.path.relpath(default_json, APP))
    return 0


if __name__ == "__main__":
    sys.exit(main())
