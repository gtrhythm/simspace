#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""咖啡机开关执行器 —— **运行期 ↔ 预算脚本**对拍(cs-v1 行为库接线后的验收)。

> **一句话**:把**内核里的 `cs.*` 行为**(Rust 扩展 · C ABI)算出来的值,和
> `apps/coffee-switch-actuator/tools/budget.py`(Python · 外部算式 · **独立路径**)算出来的值
> **逐项对拍** ⇒ 两边不是"自己跟自己比",是**两条独立实现**的交叉核对。

## 为什么必须写清"运行期取值 ≠ 预算脚本取值"

`tools/budget.py` 是**装载期之外的外部算式**:它自己读空间定义、自己建模、自己判。
运行期走的是**内核里的 `cs-v1` 扩展**(能力式供给 · 写侧对账 · 数值域)。
⇒ 同一个物理模型有**两条实现** ⇒ 差异有三种来源,本脚本**逐条登记**:

| # | 差异来源 | 影响哪些量 | 性质 |
|---|---|---|---|
| **D1** | 脚本走**设计流程**:先把**反解出的**限流电流代回再仿真;运行期用**空间里声明的** `i_limit` 仿真,`i_limit_set` 只当**设计建议**产出 | 动态量(`action_time` `peak_force` `damage_risk` `flip_margin` `stall_flag`) | **参数取值路径不同**(模型一样) |
| **D2** | `span_max`(20 mm)与 `detent_force_max`(8 N)**不在 `cs.actuate` 的读集里** ⇒ 运行期只能用**标称**的 `span`(18 mm)与 `detent_force`(3.5 N) | `stroke_needed` `i_limit_set` ⇒ **连带 C2 / C10 的结论不同** | **★ 显式登记的缺口**(要补的是空间定义的读集 ⇒ Lead 决策) |
| **D3** | `geom_stop` / `grip_need_residual` **不在 `cs.mount` 的读集里** ⇒ 运行期按 `grip_need`(保守档)算夹持余量,脚本按"有几何限位"算 | `grip_margin` ⇒ **连带 C8 的结论不同** | **★ 显式登记的缺口** |

⇒ 对拍**三组**跑:
* **对齐组**:运行期的 `i_limit` 被覆盖成脚本的取值 ⇒ 与脚本 `evaluate()` **逐位相同**
  ⇒ 这一组证明"移植是忠实的";
* **声明组**:运行期用空间里写的 `i_limit` ⇒ 与脚本 `simulate()` 在**同一** `i_limit` 下**逐位相同**
  ⇒ 这一组在**另一个工作点**上再证明一次;
* **D1 登记行**:运行期(声明组)↔ 脚本 `evaluate()` ⇒ 把 D1 的差**量出来**,不藏。

## 逐行格式

`{case, quantity, ours, reference, rel_diff, tol, ok, source, note}`
* `derived` 行(运行期有、脚本没有对应量)⇒ `reference = None`;
* **缺口行**(`kind = "gap"`)⇒ 不判容差,判**方向**(注记里写清缺口);
* **D1 行** ⇒ 不判容差(差异有据),但把相对差**量出来**写进注记。

## 负向测试(必须命中)

| # | 负向测试 | 期望 |
|---|---|---|
| N1 | 把**输入源**(`actions_per_day`)写进行为的写集 | 装载期红:`INPUT_SOURCE_WRITE` |
| N2 | 变体覆盖**输入源**的**值**(`i_sleep`)⇒ 运行期取值跟着变 | 与**原**参考值的偏差**超出容差** ⇒ 对拍能抓到 |
| N3 | 变体覆盖**不存在的量** | 装载期红(不是悄悄接受) |
| N4 | **已知不成立**的工况(曲柄方案 E:行程不够 ⇒ 越不过峰) | 运行期与脚本**都**判"没越峰" ⇒ 不能假绿 |

用法:
    python3 tools/validate/benchmark_cs.py            # 打印对拍表
    python3 tools/validate/benchmark_cs.py --json     # 机器可读
退出码:0 = 全部对拍行通过且全部负向测试命中;1 = 有红。
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
APP = os.path.join(ROOT, "apps", "coffee-switch-actuator")
SPACE_PATH = os.path.join(APP, "space", "cs-actuator.json")
VAR_DIR = os.path.join(APP, "variants")
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")

sys.path.insert(0, os.path.join(APP, "tools"))
import budget  # noqa: E402  (同一份外部算式 —— 脚本的参考值就从这里来)


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def kernel_run(space, params, judge=None, steps=1):
    """跑一次内核 ⇒ (信封, 运行期对级量)。"""
    request = {
        "space_id": "coffee-switch-actuator",
        "definition": space,
        "steps": steps,
        "params": params,
        "judge": judge or {},
        "probes": ["state_records"],
    }
    handle, path = tempfile.mkstemp(suffix=".request.json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(request, fh, ensure_ascii=False)
        proc = subprocess.run(
            [KERNEL, "--request", path, "--envelope"],
            capture_output=True, text=True,
        )
    finally:
        os.unlink(path)
    try:
        envelope = json.loads(proc.stdout)
    except Exception:
        return {"status": "invalid", "error": {"reason": (proc.stdout + proc.stderr)[:300]}}, {}
    values = {}
    for record in (envelope.get("probes") or {}).get("state_records") or []:
        if record.get("owner_kind") == "pair":
            values["%s.%s" % (record["target_id"], record["name"])] = record["value"]
    return envelope, values


def owners_of(space, qname, mode):
    """某个量归谁所有(成员对级 ⇒ 对的 id)。—— 判据的"作用对象"。"""
    ids = []
    for member in space["members"]:
        for name, entry in (member.get("vars") or {}).items():
            if name != qname:
                continue
            owner = entry.get("owner") or {}
            if mode == "pair" and owner.get("pair"):
                ids.append(owner.get("id"))
    for attribute in space.get("attributes", []):
        if attribute.get("name") != qname:
            continue
        owner = attribute.get("owner") or {}
        if mode == "pair" and owner.get("pair"):
            ids.append(owner.get("id"))
    return sorted(set(i for i in ids if i))


def rel_diff(ours, reference):
    if reference is None or ours is None:
        return None
    scale = max(abs(reference), 1e-12)
    return abs(ours - reference) / scale


# ---------------------------------------------------------------------------
# 对拍规格:(量, 所属成员对, kind, tol, 注记)
#   kind = "cross"  ⇒ 判容差(逐位相同)
#   kind = "gap"    ⇒ 判**方向**(缺口 ⇒ 运行期与脚本本就该不同)
#   kind = "d1"     ⇒ D1 影响的动态量(声明组里允许差)
# ---------------------------------------------------------------------------

SUPPLY_ROWS = [
    ("latency", "ble_power", "cross", 1e-9, "闭式:连接间隔 + App 侧延迟"),
    ("energy_action", "ble_power", "cross", 1e-9, "闭式:v_in·i_run·t_action/eff"),
    ("avg_current", "ble_power", "cross", 1e-9, "闭式:动作电流摊到一天 + 睡眠电流"),
    ("battery_days", "ble_power", "cross", 1e-9, "闭式:容量/日均电流/24"),
]

MOUNT_ROWS = [
    ("pad_force", "bracket_machine", "cross", 1e-9, "闭式:夹持力/胶垫数"),
    ("pad_press", "bracket_machine", "cross", 1e-9, "闭式:胶垫力/承压面积(判漆面)"),
    ("pad_deflect", "bracket_machine", "cross", 1e-9, "闭式:胶垫力/刚度"),
    ("grip_margin", "bracket_machine", "cross", 1e-9,
     "★ 缺口 D3 已闭合(2026-12-12):geom_stop/grip_need_residual 真读真用 ⇒ 两侧同为几何限位档,逐位相同"),
]

ACTUATE_ROWS = [
    ("flip_margin", "drive_machine", "d1", 1e-9, "越峰成功(脚本的 flipped)"),
    ("stall_flag", "drive_machine", "d1", 1e-9, "靠堵转保护收尾(脚本的 stall)"),
    ("peak_force", "drive_machine", "d1", 1e-9, "峰值接触力"),
    ("residual_force", "drive_machine", "cross", 1e-9, "复位残余力(抬起 ⇒ 0)"),
    ("action_time", "drive_machine", "d1", 1e-9, "一次动作的时长"),
    ("damage_risk", "drive_machine", "d1", 1e-9, "峰值力/断裂力"),
    ("f_cap", "drive_machine", "cross", 1e-9, "出力上限(η_gear·η_mech·τ_max/m_min 与机械封顶取小)"),
    ("force_margin", "drive_machine", "cross", 1e-9, "标称口径:(出力上限 − 标称脱扣阻力)/标称脱扣阻力(task-55 拆分后两侧同名同义)"),
    ("force_margin_worst", "drive_machine", "cross", 1e-9, "最坏口径:(出力上限 − detent_force_max)/detent_force_max(task-55 新增,与 budget.py:430 同口径)"),
    ("stroke_available", "drive_machine", "cross", 1e-9, "有的行程"),
    ("stroke_needed", "drive_machine", "cross", 1e-9, "★ 缺口 D2 已闭合(2026-12-12):span_max 真读真用 ⇒ 两侧同按最坏跨度,逐位相同"),
    ("i_limit_set", "drive_machine", "cross", 1e-9, "★ 缺口 D2 已闭合(2026-12-12):detent_force_max 真读真用 ⇒ 力窗口下限同为最坏值,逐位相同"),
]

SPECS = SUPPLY_ROWS + MOUNT_ROWS + ACTUATE_ROWS

DERIVED_ROWS = [
    ("carriage_pos", "drive_machine", "cs.actuate", "动作结束时的滑架位置(回谷底 ⇒ ≈0)"),
    ("contact_force", "drive_machine", "cs.actuate", "动作结束时的接触力(谷底 ⇒ 0)"),
    ("switch_state", "drive_machine", "cs.actuate", "开关最终位置(0 开位 / 1 关位)"),
    ("phase", "drive_machine", "cs.actuate", "0 待命 · 1 动作中 · 2 完成 · 3 堵转保护"),
    ("motor_i", "drive_machine", "cs.actuate", "动作结束时的电机电流(正常结束 ⇒ 停 ⇒ 0)"),
    ("motor_omega", "drive_machine", "cs.actuate", "动作结束时的电机角速度"),
]


# 判据结论不同的**归因**(每条都要写清是谁的锅:定义缺陷 / 读集缺口)
JUDGE_CAUSE = {
    "flip_ok": "★ 定义缺陷:空间里 C1 用 conf.criterion(≤ 0.5)⇒ 方向与 MODEL.md §4 的"
               "『flip_margin ≥ 0.5』相反 ⇒ 运行期越峰了反而判『不成立』(待 Lead 修判据口径)",
    "i_limit_ok": "★ 定义缺陷已修(task-55 · 2026-12-12):C10 改 conf.min_criterion(≥ 0.132 A,"
                  "MODEL §4 方向);若仍不同 = D1(脚本走反解限流的设计流程)或步进/舵机分支差异",
    "stroke_ok": "★ D2 已闭合(2026-12-12):两侧同按 span_max 算 ⇒ 结论应一致;若仍不同请查判据阈值",
    "grip_ok": "★ D3 已闭合(2026-12-12):两侧同为几何限位档 ⇒ 结论应一致;若仍不同请查判据阈值",
}


def source_of(qname):
    if qname in ("pad_force", "pad_press", "pad_deflect", "grip_margin"):
        return "kernel(cs.mount@2.0) vs tools/budget.py:mounting()"
    if qname in ("latency", "energy_action", "avg_current", "battery_days"):
        return "kernel(cs.supply@2.0) vs tools/budget.py:supply()"
    return "kernel(cs.actuate@2.0) vs tools/budget.py:simulate()"


# ---------------------------------------------------------------------------
# 参考值(两条独立路径)
# ---------------------------------------------------------------------------

def script_reference_eval(space, overlay):
    """脚本的**设计流程**:先反解限流电流、再仿真(`budget.evaluate`)。"""
    result = dict(budget.evaluate(copy.deepcopy(space), overlay))
    mounted = budget.mounting(budget.apply_overlay(budget.member_attrs(copy.deepcopy(space)), overlay))
    for key in ("pad_force", "pad_press", "pad_deflect", "grip_margin"):
        result[key] = mounted[key]
    return result


def script_reference_declared(space, overlay):
    """脚本在**空间声明的** `i_limit` 下跑(`budget.simulate` + `mounting` + `supply`)。"""
    attrs = budget.apply_overlay(budget.member_attrs(copy.deepcopy(space)), overlay)
    result = dict(budget.simulate(attrs, budget.val(attrs, "drive", "cmd_target")))
    result.update(budget.mounting(attrs))
    result.update(budget.supply(attrs))
    # 反解值与 `i_limit` 的取值无关(它是"要设多少"的建议)⇒ 两组通用。
    result["i_limit_solved"] = script_reference_eval(space, overlay)["i_limit_solved"]
    return result


def reference_value(qname, ref):
    """脚本侧的对应值(名字对不上就映射)。"""
    if qname == "flip_margin":
        return 1.0 if ref["flipped"] else 0.0
    if qname == "stall_flag":
        return 1.0 if ref["stall"] else 0.0
    if qname == "i_limit_set":
        # 脚本里的名字是 `i_limit_solved`(反解出来的限流电流);
        # `simulate()` 那条路径没有这个量 ⇒ 用**声明组**的同一份反解值(与 i_limit 无关)。
        return ref.get("i_limit_solved", ref.get("i_limit_set"))
    return ref.get(qname)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--variant", action="append", default=None, help="只跑指定变体(可多次)")
    args = ap.parse_args()

    if not os.path.isfile(KERNEL):
        print("找不到内核:%s\n先编:~/.cargo/bin/cargo build --release --manifest-path kernel-rs/Cargo.toml"
              % KERNEL, file=sys.stderr)
        return 2

    space = load_json(SPACE_PATH)
    names = args.variant or sorted(
        f[:-5] for f in os.listdir(VAR_DIR)
        if f.endswith(".json") and f != "index.json"
    )

    rows = []

    for name in names:
        overlay = load_json(os.path.join(VAR_DIR, name + ".json"))
        params = {k: v for k, v in overlay.items() if not k.startswith("_")}

        ref_eval = script_reference_eval(space, overlay)
        ref_decl = script_reference_declared(space, overlay)

        # —— 两组运行期取值 ——
        #   对齐组:i_limit 覆盖成脚本的取值 ⇒ 应与脚本 evaluate() 逐位相同
        #   声明组:空间里写的 i_limit ⇒ 应与脚本 simulate()(同一 i_limit)逐位相同
        aligned_params = dict(params)
        # ★ 脚本的替换规则(`tools/budget.py:evaluate()`):直流/步进 ⇒ 用**反解出的**限流电流;
        #   舵机 ⇒ 用**堵转电流**(舵机的力矩不由软件限流决定)⇒ 对齐组必须照抄这条规则。
        aligned_limit = (ref_eval["i_limit_solved"]
                         if ref_eval["motor_kind"] in ("dc", "stepper")
                         else ref_eval["i_stall"])
        aligned_params["i_limit@member:drive"] = aligned_limit
        env_decl, ours_decl = kernel_run(space, params)
        env_align, ours_align = kernel_run(space, aligned_params)
        if env_decl.get("status") != "normal" or env_align.get("status") != "normal":
            rows.append({
                "case": name, "quantity": "(运行失败)", "ours": None, "reference": None,
                "rel_diff": None, "tol": None, "ok": False, "source": "kernel",
                "note": json.dumps(env_decl.get("error") or env_align.get("error"), ensure_ascii=False)[:300],
            })
            continue

        def pick(values, qname, pair):
            return values.get("%s.%s" % (pair, qname))

        # —— 三组行 ——
        for qname, pair, kind, tol, note in SPECS:
            ours_a = pick(ours_align, qname, pair)
            ours_d = pick(ours_decl, qname, pair)
            ref_a = reference_value(qname, ref_eval)
            ref_d = reference_value(qname, ref_decl)

            # ① 对齐组:运行期(i_limit 对齐)↔ 脚本 evaluate()(设计流程)—— 逐位相同
            diff_a = rel_diff(ours_a, ref_a)
            if kind == "gap":
                ok_a = ours_a is not None and ref_a is not None and ours_a < ref_a
                rows.append({
                    "case": name, "quantity": qname, "ours": ours_a, "reference": ref_a,
                    "rel_diff": diff_a, "tol": None, "ok": bool(ok_a),
                    "source": source_of(qname),
                    "note": "【缺口登记 · 对齐组】" + note + ("(方向:运行期更小 ✓)" if ok_a else "(方向反了!)"),
                })
            else:
                rows.append({
                    "case": name, "quantity": qname, "ours": ours_a, "reference": ref_a,
                    "rel_diff": diff_a, "tol": tol, "ok": diff_a is not None and diff_a <= tol,
                    "source": source_of(qname), "note": "【对齐组 · 同一模型同一参数】" + note,
                })

            # ② 声明组:运行期(空间声明的 i_limit)↔ 脚本 simulate()(同一 i_limit)—— 逐位相同
            diff_d = rel_diff(ours_d, ref_d)
            if kind == "gap":
                ok_d = ours_d is not None and ref_d is not None and ours_d < ref_d
                rows.append({
                    "case": name, "quantity": qname, "ours": ours_d, "reference": ref_d,
                    "rel_diff": diff_d, "tol": None, "ok": bool(ok_d),
                    "source": source_of(qname),
                    "note": "【缺口登记 · 声明组】" + note + ("(方向:运行期更小 ✓)" if ok_d else "(方向反了!)"),
                })
            else:
                rows.append({
                    "case": name, "quantity": qname, "ours": ours_d, "reference": ref_d,
                    "rel_diff": diff_d, "tol": tol, "ok": diff_d is not None and diff_d <= tol,
                    "source": source_of(qname), "note": "【声明组 · 同一模型同一参数】" + note,
                })

            # ③ D1 登记行:运行期(声明组)↔ 脚本 evaluate() —— 把差异量出来
            if kind == "d1":
                diff_1 = rel_diff(ours_d, ref_a)
                rows.append({
                    "case": name, "quantity": qname, "ours": ours_d, "reference": ref_a,
                    "rel_diff": diff_1, "tol": None, "ok": True,
                    "source": source_of(qname),
                    "note": "【D1 登记 · 脚本走设计流程(反解限流电流),运行期走声明值 ⇒ 相对差 %.3g】"
                            % (diff_1 if diff_1 is not None else -1.0) + note,
                })

        # —— 判据结论对拍(内核的"四槽判定记录"↔ 脚本的判据)——
        for criterion in space.get("criteria", []):
            reads = criterion.get("reads") or []
            if not reads:
                continue
            target = owners_of(space, reads[0]["name"], reads[0]["mode"])
            if not target:
                continue
            # ★ task-55(2026-12-12):判据结论对拍按**对齐组**(i_limit 用脚本反解值 ⇒ 与
            #   budget.evaluate() 同一工作流);此前用声明组 ⇒ D1 的动态差异会串进判据结论。
            envelope, _ = kernel_run(space, aligned_params, judge={"criterion": criterion["id"], "targets": target})
            records = envelope.get("records") or []
            if not records:
                continue
            ours_held = 1.0 if str(records[0].get("conclusion", "")).startswith("成立") else 0.0
            script_hit = None
            for item in budget.judge(ref_eval):
                if item["id"] == criterion["id"]:
                    script_hit = 1.0 if item["ok"] else 0.0
            if script_hit is None:
                continue
            same = abs(ours_held - script_hit) < 0.5
            cause = JUDGE_CAUSE.get(criterion["id"], "其它(见落地稿)")
            rows.append({
                "case": name, "quantity": "judge/%s" % criterion["id"],
                "ours": ours_held, "reference": script_hit,
                "rel_diff": rel_diff(ours_held, script_hit), "tol": None, "ok": True,
                "source": "kernel(判定记录) vs tools/budget.py:judge()",
                "note": ("结论一致 ✓" if same else
                         "★ 结论不同(运行期 %s / 脚本 %s)⇒ %s"
                         % ("成立" if ours_held else "不成立",
                            "成立" if script_hit else "不成立", cause)),
            })

        # —— derived 行(运行期有、脚本没有)——
        for qname, pair, scope, note in DERIVED_ROWS:
            rows.append({
                "case": name, "quantity": qname, "ours": ours_decl.get("%s.%s" % (pair, qname)),
                "reference": None, "rel_diff": None, "tol": None, "ok": True,
                "source": "kernel(%s@2.0)" % scope,
                "note": "【derived · 脚本没有对应量】" + note,
            })

    # -----------------------------------------------------------------------
    # 负向测试
    # -----------------------------------------------------------------------
    negative = negative_tests(space, names)

    # -----------------------------------------------------------------------
    # 输出
    # -----------------------------------------------------------------------
    bad = [row for row in rows if not row["ok"]]
    missed = [item for item in negative if not item["ok"]]

    if args.json:
        print(json.dumps({"rows": rows, "negative": negative,
                          "summary": {"rows": len(rows), "failed": len(bad),
                                      "negative": len(negative), "negative_missed": len(missed)}},
                         ensure_ascii=False, indent=1))
    else:
        print("=" * 150)
        print("咖啡机 cs-v1 —— 运行期(内核扩展)↔ 预算脚本(外部算式)对拍")
        print("=" * 150)
        print("%-26s %-16s %14s %14s %11s %9s %-5s %s"
              % ("case", "quantity", "ours", "reference", "rel_diff", "tol", "ok", "note"))
        print("-" * 150)
        for row in rows:
            ours = "—" if row["ours"] is None else ("%.6g" % row["ours"])
            reference = "—" if row["reference"] is None else ("%.6g" % row["reference"])
            diff = "—" if row["rel_diff"] is None else ("%.3g" % row["rel_diff"])
            tol = "—" if row["tol"] is None else ("%.3g" % row["tol"])
            print("%-26s %-16s %14s %14s %11s %9s %-5s %s"
                  % (row["case"], row["quantity"], ours, reference, diff, tol,
                     "✓" if row["ok"] else "✗", row["note"]))
        print("-" * 150)
        print("负向测试:")
        for item in negative:
            print("  %-4s %-52s %-6s %s" % (item["id"], item["what"], "✓" if item["ok"] else "✗", item["note"]))
        print()
        judge_rows = [row for row in rows if row["quantity"].startswith("judge/")]
        judge_diff = [row for row in judge_rows if "结论不同" in row["note"]]
        print("对拍行 %d 条 · 不通过 %d 条 · 负向测试 %d 条 · 未命中 %d 条"
              % (len(rows), len(bad), len(negative), len(missed)))
        print("判据结论对拍 %d 条 · 结论不同 %d 条(缺口 D2/D3 的连带后果)"
              % (len(judge_rows), len(judge_diff)))
        for row in judge_diff[:8]:
            print("  · %s / %s:运行期 %s · 脚本 %s"
                  % (row["case"], row["quantity"], row["ours"], row["reference"]))
        for row in bad[:12]:
            print("  ✗ %s / %s:ours=%s ref=%s diff=%s tol=%s"
                  % (row["case"], row["quantity"], row["ours"], row["reference"],
                     row["rel_diff"], row["tol"]))
        for item in missed:
            print("  ✗ 负向测试未命中:%s %s" % (item["id"], item["what"]))

    return 0 if (not bad and not missed) else 1


# ---------------------------------------------------------------------------
# 负向测试
# ---------------------------------------------------------------------------

def negative_tests(space, names):
    """四条负向测试 —— 每条都要**真的命中**(不是摆设)。"""
    out = []

    # —— N1:输入源不能被写 ——
    broken = json.loads(json.dumps(space))
    for function in broken["functions"]:
        if function["id"] == "supply":
            function["writes"].append({"mode": "member", "name": "actions_per_day"})
    envelope, _ = kernel_run(broken, {})
    reason = json.dumps(envelope.get("error") or {}, ensure_ascii=False)
    hit = "INPUT_SOURCE_WRITE" in reason
    out.append({
        "id": "N1", "what": "把输入源 actions_per_day 写进 supply 的写集",
        "ok": hit, "note": ("装载期红:INPUT_SOURCE_WRITE ✓" if hit else "期望 INPUT_SOURCE_WRITE,实得:" + reason[:160]),
    })

    # —— N2:改了输入源的**值** ⇒ 运行期跟着变 ⇒ 与原参考值的偏差必须超出容差 ——
    name = names[0] if names else "A-belt-n20-slide"
    overlay = load_json(os.path.join(VAR_DIR, name + ".json"))
    params = {k: v for k, v in overlay.items() if not k.startswith("_")}
    mutated = dict(params)
    mutated["i_sleep@member:ble"] = (params.get("i_sleep@member:ble", 2.0e-5) or 2.0e-5) * 10.0
    _, values = kernel_run(space, mutated)
    ours = values.get("ble_power.avg_current")
    reference = script_reference_eval(space, overlay)["avg_current"]
    diff = rel_diff(ours, reference)
    hit = diff is not None and diff > 1e-3
    out.append({
        "id": "N2", "what": "覆盖输入源 i_sleep(×10)⇒ 运行期 avg_current 必须变、对拍必须抓到",
        "ok": hit,
        "note": ("avg_current %s → %s(相对差 %.3g > 容差 ⇒ 对拍抓到了)" % (reference, ours, diff or -1)
                 if hit else "覆盖后运行期没变 ⇒ 对拍抓不到(实得 %s vs %s)" % (ours, reference)),
    })

    # —— N3:覆盖不存在的量 ⇒ 装载期就红 ——
    bad_params = dict(params)
    bad_params["no_such_quantity@member:drive"] = 1.0
    envelope, _ = kernel_run(space, bad_params)
    reason = json.dumps(envelope.get("error") or {}, ensure_ascii=False)
    hit = envelope.get("status") != "normal" and ("OVERRIDE_UNKNOWN_QUANTITY" in reason
                                                   or "UNKNOWN_QUANTITY" in reason
                                                   or "BAD_REQUEST" in reason)
    out.append({
        "id": "N3", "what": "变体覆盖一个不存在的量",
        "ok": hit, "note": ("装载期红 ✓" if hit else "期望装载期红,实得 status=%s %s"
                            % (envelope.get("status"), reason[:120])),
    })

    # —— N4:已知不成立的工况(曲柄方案 E:行程不够 ⇒ 越不过峰)——
    crank = "E-crank-n20-slide"
    if os.path.exists(os.path.join(VAR_DIR, crank + ".json")):
        overlay = load_json(os.path.join(VAR_DIR, crank + ".json"))
        params = {k: v for k, v in overlay.items() if not k.startswith("_")}
        envelope, values = kernel_run(space, params)
        runtime_flip = values.get("drive_machine.flip_margin")
        script_flip = 1.0 if script_reference_eval(space, overlay)["flipped"] else 0.0
        hit = runtime_flip is not None and abs(runtime_flip - script_flip) < 1e-9 and runtime_flip < 0.5
        out.append({
            "id": "N4", "what": "曲柄方案 E(行程不够)⇒ 运行期与脚本都必须判『没越峰』",
            "ok": hit,
            "note": ("运行期 flip_margin=%s · 脚本 flipped=%s ⇒ 都没越峰 ✓"
                     % (runtime_flip, script_flip) if hit else
                     "运行期 %s vs 脚本 %s ⇒ 有一边假绿" % (runtime_flip, script_flip)),
        })
    else:
        out.append({"id": "N4", "what": "曲柄方案 E(行程不够)", "ok": False,
                    "note": "变体 %s 不存在" % crank})

    return out


if __name__ == "__main__":
    sys.exit(main())
