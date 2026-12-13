#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""梁挠曲链(咖啡机承载结构)· 闭式 ↔ 数值积分对拍 + 手算复核(带负向自证)。

# 为什么要有这道检查(缺口在哪)

| 现在有什么 | 缺什么 |
|---|---|
| `apps/coffee-switch-actuator/docs/layout-and-fixture.md` §7 给了一条**手算**的挠曲链(悬臂+导轨+压指) | ★ **手算没有第二实现** ⇒ 算错了没人知道(实测:§7.2 的**导轨转角**项用了 `2EI` 而不是 `EI` ⇒ 全链路转角 0.209° 应为 **0.275°**,差 31%) |
| 交付台账 A-5 登记「挠曲链未进模型」 | ★ 数值取自那份手算 ⇒ **手算错 ⇒ 登记跟着错** ⇒ 制造方拿到的是错的数 |

⇒ ⇒ 本脚本做三件事:
  ① **闭式 ↔ 数值积分**对拍(欧拉–伯努利悬臂梁,端部集中力 F + 端部力矩 M):
     闭式 `δ = F·L³/(3EI) + M·L²/(2EI)`、`θ = F·L²/(2EI) + M·L/(EI)`
     ⇒ 数值法独立积分 `EI·v''(x) = M(x) = F(L−x) + M₀` ⇒ 两条**不同路径**必须一致;
  ② 算整条链(③ 悬臂 + ⑨ 导轨 + ⑪ 压指)的合计挠度/转角/横向力分量;
  ③ **把文档里的数钉住**:文档(`layout-and-fixture.md`)里写的合计值必须与算出来的一致
     ⇒ ★ 手算错了 ⇒ 这里就红 ⇒ 文档与登记都得改(而不是各说各话)。

# 出处(逐字)

* 链的几何/材料/算式/逐段结果:`apps/coffee-switch-actuator/docs/layout-and-fixture.md` §7.1–§7.4
* 几何真源(BOM):`apps/coffee-switch-actuator/docs/bom.csv` 004 立柱(铝方管 20×20×2)/ 005 悬臂(铝方管 20×20×2)
  / 008 滑架(PA-CF)/ ⑪ 压指(PA-CF 12×12)⇒ ★ §3.2 传动稿里「PA12 10×3 横杆立柱 8.02 mm」是**早期方案**(不在 BOM 里)

# 用法

    python3 tools/validate/benchmark_beam_chain.py            # 对拍 + 复核(退出码 0 = 一致)
    python3 tools/validate/benchmark_beam_chain.py --selftest  # 负向自证(故意算错必须被抓到)

退出码:0 = 全绿 · 1 = 有红项
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import Dict, List, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LAYOUT_DOC = os.path.join(
    ROOT, "apps", "coffee-switch-actuator", "docs", "layout-and-fixture.md")

# ---- 链的参数(逐字来自 layout-and-fixture.md §7.1)--------------------------
#
# ★ 每一段都是**悬臂**:端部集中力 F(横向 9.5 N)+ 端部力矩 M(= F·D,D = 力臂)。
#   `moment` 为该段的端部力矩(= F·D);`lever` 是力臂 D(m);`len` 是悬臂长度。
CHAIN: List[Dict[str, object]] = [
    {"id": "arm", "name": "③ 悬臂(铝方管 20×20×2)",
     "I": 7872e-12, "E": 69e9, "len": 0.185, "lever": 0.0},
    {"id": "rail", "name": "⑨ 导轨(Ø8 冷拉钢,中支撑 Y=120)",
     "I": 201e-12, "E": 200e9, "len": 0.095, "lever": 0.0575},
    {"id": "finger", "name": "⑪ 压指(PA-CF 12×12)",
     "I": 1728e-12, "E": 2.6e9, "len": 0.045, "lever": 0.0},
]
F_LAT = 9.5          # N · 最坏横向力(layout §1.1:F_lat 3–8 N,最坏 9.5 N)
G = 9.80665          # m/s²

# ---- 无中支撑的变体(拆掉 Y=120 的 U 形吊架)⇒ 导轨段变成整跨 ----------------
CHAIN_NO_SUPPORT = [
    dict(seg) for seg in CHAIN
]
CHAIN_NO_SUPPORT[1]["len"] = 0.185     # 导轨:中支撑 → 立柱前面(Y=210→压指 Y=25)

# ---- 判据阈值(出处见下)---------------------------------------------------
#   ① 合计端部挠度 ≤ 0.8 mm = 波形节距(8–10 mm)的 10%(layout §7.2 的原话:
#      "位置的误差比波形节距(8~10 mm)的 10% 还大" ⇒ 0.73 mm 不合格 ⇒ 阈值取 0.8 mm)
#   ② 横向力分量 ≤ 0.1 N = 最坏横向力的 1% ⇒ 远小于摩擦迟滞带来的位置误差力
#      (layout §2.6:ΔF_pos = 3.0×0.4 = 1.2 N)
THRESH_DEFLECTION = 0.0008     # m
THRESH_LAT_ERR = 0.1           # N

# ★ **求积容差**:中点法(4000 步)的截断误差是 O(dx²)⇒ 相对差 ~2e-4 ⇒ 容差取 1e-3
#   (真正的判据是**收敛性**(Richardson ~4)⇒ 见下)
QUAD_TOL = 1e-3


def closed_form(seg: Dict[str, object], force: float) -> Tuple[float, float]:
    """悬臂梁闭式:端部集中力 F + 端部力矩 M。

    δ = F·L³/(3EI) + M·L²/(2EI)   [m]
    θ = F·L²/(2EI) + M·L/(EI)     [rad](★ 力矩项是 **L/EI**,不是 L²/2EI —— 见 selftest)
    """
    inertia = float(seg["I"])
    modulus = float(seg["E"])
    length = float(seg["len"])
    moment = force * float(seg["lever"])
    ei = modulus * inertia
    delta = force * length ** 3 / (3.0 * ei) + moment * length ** 2 / (2.0 * ei)
    theta = force * length ** 2 / (2.0 * ei) + moment * length / ei
    return delta, theta


def numeric_integration(seg: Dict[str, object], force: float, steps: int = 4000
                        ) -> Tuple[float, float]:
    """数值积分(独立路径):解 `EI·v''(x) = M(x) = F(L−x) + M₀`。

    ⇒ 数值积分两次得 v(L) 与 v'(L)(中心差分的累积和形式):
       v''(x_i) = M(x_i)/EI; v'(x) = ∫v''; v(x) = ∫v'。
    """
    inertia = float(seg["I"])
    modulus = float(seg["E"])
    length = float(seg["len"])
    moment = force * float(seg["lever"])
    ei = modulus * inertia
    dx = length / steps
    # ★ **梯形法**(O(h²)):两次积分都用梯形 ⇒ 步数加倍 ⇒ 残差降到 1/4
    #   ⇒ Richardson 比值 ≈ 4 ⇒ 这就是「数值路径在向闭式收敛」的机器证据。
    def curvature(x: float) -> float:
        return (force * (length - x) + moment) / ei

    slope = 0.0
    deflection = 0.0
    previous_slope = 0.0
    previous_curvature = curvature(0.0)
    for index in range(1, steps + 1):
        x = index * dx
        current_curvature = curvature(x)
        slope = previous_slope + (previous_curvature + current_curvature) * 0.5 * dx
        deflection = deflection + (previous_slope + slope) * 0.5 * dx
        previous_slope = slope
        previous_curvature = current_curvature
    return deflection, slope


def chain_totals(chain: List[Dict[str, object]], force: float = F_LAT) -> Dict[str, object]:
    rows = []
    total_delta = 0.0
    total_theta = 0.0
    for seg in chain:
        delta, theta = closed_form(seg, force)
        num_delta, num_theta = numeric_integration(seg, force)
        # ★ **收敛性**(Richardson):步数加倍 ⇒ 差值应降到 1/4(中点法的 O(dx²))
        #   ⇒ 这证明「数值路径」真的在向闭式收敛,而不是碰巧接近。
        coarse_delta, coarse_theta = numeric_integration(seg, force, steps=2000)
        #   误差 ~ C·h² ⇒ 步数加倍 ⇒ 误差降到 1/4 ⇒ (粗-真)/(细-真) ≈ 4
        richardson = abs(coarse_delta - delta) / max(abs(num_delta - delta), 1e-30)
        rows.append({
            "id": seg["id"], "name": seg["name"],
            "delta_mm": delta * 1e3, "theta_deg": math.degrees(theta),
            "num_delta_mm": num_delta * 1e3, "num_theta_deg": math.degrees(num_theta),
            "rel_delta": abs(delta - num_delta) / max(abs(num_delta), 1e-18),
            "rel_theta": abs(theta - num_theta) / max(abs(num_theta), 1e-18),
            "richardson": richardson,
        })
        total_delta += delta
        total_theta += theta
    lat_err = force * math.sin(total_theta)
    return {
        "rows": rows,
        "total_delta_mm": total_delta * 1e3,
        "total_theta_deg": math.degrees(total_theta),
        "lat_err_N": lat_err,
        "lat_err_ratio": lat_err / force,
        "deflection_ok": total_delta <= THRESH_DEFLECTION,
        "lat_err_ok": lat_err <= THRESH_LAT_ERR,
    }


def check_docs(totals: Dict[str, object], path: str = LAYOUT_DOC) -> List[str]:
    """文档里的合计值必须与算出来的一致 ⇒ 手算错了 ⇒ 这里就红。"""
    problems: List[str] = []
    if not os.path.exists(path):
        return ["布局稿不存在:%s" % path]
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read()
    want_delta = "%.3f" % totals["total_delta_mm"]      # 0.230
    want_theta = "%.3f" % totals["total_theta_deg"]      # 0.275
    if want_delta not in text:
        problems.append("布局稿里没有合计挠度 %s mm(算出来是 %s)⇒ 文档里的数与算式对不上"
                        % (want_delta, totals["total_delta_mm"]))
    if want_theta not in text:
        problems.append("布局稿里没有合计转角 %s°(算出来是 %s)⇒ 文档里的数与算式对不上"
                        % (want_theta, totals["total_theta_deg"]))
    # ★ 只认**加粗的旧断言**(`**0.209°**` = 文档还在拿旧数当结论);
    #   改正说明里出现「0.209°」是正常的(那是"从多少改成多少"的记录)。
    if "**0.209°**" in text:
        problems.append("布局稿里还留着加粗的旧断言 **0.209°**(那是导轨力矩项用了 2EI 的滑差"
                        "⇒ 正确值 %s°)⇒ 必须改掉" % want_theta)
    return problems


def selftest() -> int:
    """负向自证:① 闭式与数值积分必须一致 ② 故意用错公式(2EI 的滑差)必须被抓到。"""
    import copy

    rc = 0
    seg = CHAIN[1]
    delta, theta = closed_form(seg, F_LAT)
    num_delta, num_theta = numeric_integration(seg, F_LAT)
    if abs(delta - num_delta) / abs(num_delta) >= QUAD_TOL:
        print("[FAIL] 基准:闭式与数值积分不一致(自证前提不成立)")
        return 1
    print("[OK] 基准:闭式与数值积分一致(导轨段 δ 相对差 %.2e · θ 相对差 %.2e)"
          % (abs(delta - num_delta) / abs(num_delta), abs(theta - num_theta) / abs(num_theta)))

    # ★ 滑差版:力矩项的转角用 M·L²/(2EI)(= 文档旧稿的写法)⇒ 闭式与数值积分必须对不上
    broken = copy.deepcopy(seg)
    inertia = float(broken["I"]); modulus = float(broken["E"])
    length = float(broken["len"]); moment = F_LAT * float(broken["lever"])
    ei = modulus * inertia
    bad_theta = F_LAT * length ** 2 / (2.0 * ei) + moment * length ** 2 / (2.0 * ei)
    num_theta2 = numeric_integration(broken, F_LAT)[1]
    if abs(bad_theta - num_theta2) / abs(num_theta2) > 1e-3:
        print("[OK] 滑差版公式(力矩转角项用 2EI)⇒ 与数值积分对不上(相对差 %.1e)⇒ 这道检查抓得住"
              % (abs(bad_theta - num_theta2) / abs(num_theta2)))
    else:
        print("[FAIL] 滑差版公式竟然与数值积分一致 ⇒ 这道检查抓不住它")
        rc = 1

    # ★ 文档漂移必须被抓到(**造一份漂移的副本**来测 ⇒ 不依赖仓库当前状态)
    import tempfile
    totals = chain_totals(CHAIN)
    with open(LAYOUT_DOC, "r", encoding="utf-8") as handle:
        good = handle.read()
    drifted = good.replace("**0.275°**", "**0.209°**")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as tmp:
        tmp.write(drifted)
        tmp_path = tmp.name
    try:
        problems = check_docs(totals, tmp_path)
    finally:
        os.unlink(tmp_path)
    if problems:
        print("[OK] 文档漂移检查抓到 %d 处(把合计转角改回旧值 ⇒ 变红)" % len(problems))
        for item in problems:
            print("      · %s" % item)
    else:
        print("[FAIL] 文档漂移检查没抓到 ⇒ 它没牙")
        rc = 1
    # ★ 而且**当前**的布局稿必须是绿的(否则仓库里就带着漂移)
    if check_docs(totals):
        print("[FAIL] 当前布局稿与算式对不上 ⇒ 先改文档")
        rc = 1
    else:
        print("[OK] 当前布局稿与算式一致")
    return rc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true", help="负向自证")
    parser.add_argument("--json", help="把报告写到该路径")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    print("== 梁挠曲链 · 闭式 ↔ 数值积分 对拍 + 手算复核 ==")
    totals = chain_totals(CHAIN)
    no_support = chain_totals(CHAIN_NO_SUPPORT)
    problems: List[str] = []

    print("  逐段(横向力 F=%.1f N):" % F_LAT)
    for row in totals["rows"]:
        flag = "" if max(row["rel_delta"], row["rel_theta"]) < QUAD_TOL else " ✗ 对拍不一致"
        print("    %-26s δ %7.4f mm(数值 %7.4f) · θ %7.4f°(数值 %7.4f)%s"
              % (row["name"], row["delta_mm"], row["num_delta_mm"],
                 row["theta_deg"], row["num_theta_deg"], flag))
        if max(row["rel_delta"], row["rel_theta"]) >= QUAD_TOL:
            problems.append("%s:闭式与数值积分不一致(δ 相对差 %.2e · θ 相对差 %.2e)"
                            % (row["name"], row["rel_delta"], row["rel_theta"]))
        # ★ **收敛性**:步数加倍 ⇒ 残差应降到 ~1/4(中点法 O(dx²))⇒ 否则「数值」不可信
        if not (3.0 < row["richardson"] < 5.0):
            problems.append("%s:数值积分的收敛性不对(残差比 %.2f,期望 ~4)⇒ 数值路径有问题"
                            % (row["name"], row["richardson"]))

    print("  合计:δ %.3f mm · θ %.3f° · 横向力分量 %.4f N(%.2f%% of %.1f N)"
          % (totals["total_delta_mm"], totals["total_theta_deg"], totals["lat_err_N"],
             100.0 * totals["lat_err_ratio"], F_LAT))
    print("  拆掉中支撑(导轨整跨 L=185 mm):δ %.3f mm · θ %.3f°"
          % (no_support["total_delta_mm"], no_support["total_theta_deg"]))

    print("  判据:合计挠度 ≤ %.1f mm ⇒ %s · 横向力分量 ≤ %.2f N ⇒ %s"
          % (THRESH_DEFLECTION * 1e3, "成立" if totals["deflection_ok"] else "**不成立**",
             THRESH_LAT_ERR, "成立" if totals["lat_err_ok"] else "**不成立**"))
    if not totals["deflection_ok"]:
        problems.append("合计挠度 %.3f mm > %.1f mm ⇒ 不成立"
                        % (totals["total_delta_mm"], THRESH_DEFLECTION * 1e3))
    if not totals["lat_err_ok"]:
        problems.append("横向力分量 %.4f N > %.2f N ⇒ 不成立"
                        % (totals["lat_err_N"], THRESH_LAT_ERR))
    if no_support["deflection_ok"]:
        problems.append("★ 拆掉中支撑后挠度 %.3f mm 仍判成立 ⇒ 阈值没抓住「中支撑必须装」"
                        % no_support["total_delta_mm"])

    problems.extend(check_docs(totals))

    report = {"check": "beam-chain closed-form vs numeric integration",
              "chain": CHAIN, "force_N": F_LAT,
              "totals": {k: v for k, v in totals.items() if k != "rows"},
              "no_support": {k: v for k, v in no_support.items() if k != "rows"},
              "problems": problems, "ok": not problems}
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1)

    for item in problems:
        print("  ✗ %s" % item)
    print("结果:%s" % ("全绿" if not problems else "有 %d 项不通过" % len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
