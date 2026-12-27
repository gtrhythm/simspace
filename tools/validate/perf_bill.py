#!/usr/bin/env python3
"""**每步成本账单**(perf bill)—— 用**消融法**把一个时间步的每一毫秒归因。

> **为什么有它**:仓库已有一份 `docs/design/perf-baseline.md`,但它只给了
> "advance / hot_loop / 固定开销"三个口径,**没有回答"剩下的是什么"**。
> 本脚本用**四组消融**把整步拆成可归因的账单:
>
> | 消融 | 手段 | 归因出 |
> |---|---|---|
> | `no_hertz` | 把 `foot_edge_radius` 置 0 ⇒ Hertz 在 4001 点扫描**之前**退出(`hertz.rs:184-187`) | **Hertz 峰值剪应力数值搜索** |
> | `no_snapshot` | `record_policy → sampled(every=N)` ⇒ 快照几乎不生成 | **快照与记录(渲染+落账)** —— 改的是 `record_policy`,差值含快照渲染**和**记录落账两笔 |
> | `no_skip` | 给所有成员对补上角色属性(值不匹配)⇒ 谓词读**成功** ⇒ **0 个 `scope_skip` 事件**,而**选中的目标集逐字相同** | **`scope_skip` 事件流** |
> | `no_l3` | 去掉 `settings.contact` + 依赖它的判据 + 只有它写的 4 个 var | **整个 L3 接触子系统** |
>
> ★ **只读**:本脚本只读仓库、只往 `/tmp` 写;**不碰仓库任何文件**。
> ★ **消融的等价性**:每个消融都**逐字保持语义**(`no_skip` 会核对第 0 步每个函数选中的
>   目标集合完全相同;`no_hertz` 只让 Hertz **拒绝**而不是算错)。
> ⇒ 因此 Δ 是**纯成本差**,不是"跑得更少所以更快"的假账。
>
> ★ **仪表纪律**(2026-12-26 Lead 复核后加,不许哑):
> 1. **变体生效自检**:每个消融函数返回"实际改到了什么"(计数);**effect=0 ⇒ 不许报 Δ**,
>    改报「变体无效 ⇒ Δ 无意义」并说明哪个名字没命中 —— 否则"消融没生效"会被读成"这笔钱是 0"。
> 2. **读不到不许哑**:`perf_probe` 失败 ⇒ 打印 exit 码与 stderr 前 5 行,主流程返回非零
>    (挂进 check_all.sh 时显示 ⚠ 而不是 ✓)。
> 3. **取数层级**:每次 repeat 取**均值**(`perf_probe.rs`),rounds 层再取**最小** ⇒
>    实为「**最小均值**」,不是每轮取最小。
> 4. **等价性核对覆盖第 0 步**(`scope_enter` 只取 `step==0`);变量谓词的函数在后续步
>    换目标集不在核对范围内 —— 口径如实声明。
> 5. P1b 落地后基线自己不再每步重发 skip ⇒ 基线 scope_skip/步 < 1 时 `no_skip` Δ→0 是**预期**,
>    脚本会打一行说明。

用法:
    python3 tools/validate/perf_bill.py                      # 两个负载都测,打印账单
    python3 tools/validate/perf_bill.py --repeats 3          # 少跑几遍(机器吵时)
    python3 tools/validate/perf_bill.py --only laser         # 只测一个
    python3 tools/validate/perf_bill.py --slots              # 槽位构成普查(读槽/gather 位的属性占比;P2 验收输入)
    python3 tools/validate/perf_bill.py --out /tmp/bill.json  # 落 JSON

★ **读数纪律**(照 ADR-0042 决策四):机器噪声大时**取多次的最小值**,不要取平均;
  每个消融的 Δ 必须在**两个独立会话**里复现才算数。
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PROBE = os.path.join(ROOT, "kernel-rs", "target", "release", "perf_probe")
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")

LOADS = {
    "laser": "apps/laser-engraver/run/out/open-loop.request.json",
    "telehand": "apps/telehand/run/out/A-baseline.assist_gain_ok.request.json",
}


# ---------------------------------------------------------------- 读数


def measure(request_path: str, steps: int, repeats: int):
    """跑一次 perf_probe。

    返回 (data, None) 或 (None, error_line)。**失败不许哑**:把 exit 码与 stderr
    前 5 行带回给调用方打印(这是"为什么读不到"的唯一线索)。
    """
    if not os.path.isfile(PROBE):
        return None, f"perf_probe 二进制不存在({PROBE});先 build release"
    proc = subprocess.run(
        [PROBE, "--request", request_path, "--steps", str(steps), "--repeats", str(repeats)],
        capture_output=True, text=True, cwd=ROOT,
    )
    if proc.returncode != 0:
        err_lines = [l for l in (proc.stderr or "").splitlines() if l.strip()][:5]
        return None, f"perf_probe exit={proc.returncode} · stderr: {' / '.join(err_lines) or '(空)'}"
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return None, f"perf_probe 输出不是合法 JSON({exc})"
    r = data["results"]
    return {
        "advance": r["advance"]["per_step_ms"],
        "hot": r["hot_loop"]["per_step_ms"],
        "fixed": r["fixed_overhead"]["per_step_ms"],
        "calls_per_step": r["advance"]["calls_per_step"],
    }, None


def best_of(path: str, steps: int, repeats: int, rounds: int, fail_log: list):
    """同一变体跑 `rounds` 次,取 advance 最小的那次(抗机器抖动)。

    ★ 取数层级:每次 repeat 取**均值**(perf_probe.rs),本函数再在 rounds 层取**最小**
      ⇒ 实为「**最小均值**」。
    失败时往 fail_log 里写错误行(调用方负责打印),返回 None。
    """
    best = None
    for _ in range(rounds):
        m, err = measure(path, steps, repeats)
        if m is None:
            fail_log.append(err or "未知错误")
            return None
        if best is None or m["advance"] < best["advance"]:
            best = m
    return best


# ---------------------------------------------------------------- 消融构造
# ★ 每个消融返回 (variant, effect);effect = 「实际改到了什么」的计数/列表。
#   effect 为空 ⇒ 变体没生效 ⇒ **不许报 Δ**(否则"消融没生效"会被读成"这笔钱是 0")。


def _pair_role_attrs(space: dict) -> list:
    """收集所有 `*_role` 属性的 (名字 → source),供 no_skip 复用同一 source。"""
    src = {}
    for a in space.get("attributes", []):
        name = a.get("name", "")
        if name.endswith("_role"):
            src.setdefault(name, a.get("source"))
    return src


def ab_no_hertz(req: dict):
    """让 Hertz 在 4001 点扫描之前就退出(相对曲率归零)。

    ⚠ 只对**成员 `attrs` 里存在的** `foot_edge_radius` 生效;空间里没有这个属性
      ⇒ effect=0 ⇒ 变体无效(不能读成"Hertz 不要钱")。
    """
    out = copy.deepcopy(req)
    changed = 0
    for m in out["definition"]["members"]:
        a = m.get("attrs") or {}
        if "foot_edge_radius" in a and a["foot_edge_radius"].get("value") != 0.0:
            a["foot_edge_radius"]["value"] = 0.0
            changed += 1
    return out, {"foot_edge_radius 置 0 的成员数": changed}


def ab_no_snapshot(req: dict, every: int = 1000):
    """快照几乎不生成 ⇒ 差值 = **快照与记录(渲染+落账)**(改的是 record_policy)。"""
    out = copy.deepcopy(req)
    settings = out["definition"].get("settings", {})
    before = settings.get("record_policy")
    settings["record_policy"] = {"mode": "sampled", "block_size": 16, "sample_every": every}
    return out, {"record_policy 被替换": 1 if before is not None else 0,
                 "原 policy 形态": json.dumps(before, ensure_ascii=False) if before else "(原本就没有)"}


def ab_no_skip(req: dict):
    """0 个 `scope_skip` 事件,而**选中的目标集逐字相同**。

    ★ 陷阱:补的属性必须**复用原属性的 `source`** —— 否则装载期报
      `SOURCE_MISMATCH`("同一个量 X 被声明了两个来源")。
    ★ 生效判据:对每个 pair 补了缺失的 `*_role` 属性;补了 0 个 ⇒ 变体无效
      (命名一变(比如不以 `_role` 结尾)就一个都补不上)。
    """
    out = copy.deepcopy(req)
    space = out["definition"]
    attrs = space.get("attributes", [])
    pair_of, roles_by_pair, src_of = {}, {}, {}
    for a in attrs:
        owner = a.get("owner") or {}
        if "pair" not in owner:
            continue
        pid = owner["id"]
        pair_of[pid] = owner["pair"]
        roles_by_pair.setdefault(pid, set())
        if a["name"].endswith("_role"):
            roles_by_pair[pid].add(a["name"])
            src_of.setdefault(a["name"], a.get("source"))
    added = []
    for pid, members in pair_of.items():
        for name in sorted(src_of):
            if name in roles_by_pair[pid]:
                continue
            added.append({
                "name": name, "owner": {"id": pid, "pair": members},
                "dim": None, "value": "none", "source": src_of[name],
            })
    space.setdefault("attributes", []).extend(added)
    return out, {"补上的角色属性数": len(added),
                 "pair 作用域对象数": len(pair_of),
                 "角色属性名样本": sorted(src_of)[:3]}


def ab_no_criteria(req: dict):
    """去掉全部判据 ⇒ 单独量「**判据求值 + judgement 记录**」(诊断臂)。

    ★ 口径:判据属于**判定**不属于**物理** —— 这是"物理 vs 记账"主线的一刀。
    ★ 这是**诊断臂**:它改信封(judgement 记录消失),只用于测成本,
      **不参与** no_skip 那样的等价性核对。effect 自检同款:一条都没去掉 ⇒ 变体无效。
    """
    out = copy.deepcopy(req)
    space = out["definition"]
    before = len(space.get("criteria", []))
    space["criteria"] = []
    return out, {"判据移除条数": before}


def ab_no_l3(req: dict):
    """去掉整个 L3 接触子系统。

    ★ 陷阱:必须同时去掉 ① `settings.contact` ② 依赖它的判据
      ③ **只有它写的** 4 个 var —— 否则报 `NO_WRITER`。
    """
    out = copy.deepcopy(req)
    space = out["definition"]
    had_contact = space.get("settings", {}).pop("contact", None) is not None
    crit_before = len(space.get("criteria", []))
    space["criteria"] = [
        c for c in space.get("criteria", [])
        if c.get("id") != "contact_pressure_below_tensile_ok"
    ]
    crit_removed = crit_before - len(space["criteria"])
    drop = {"contact_p_max", "contact_width", "contact_tau_max", "contact_von_mises"}
    vars_dropped = 0
    for m in space["members"]:
        for n in drop:
            if (m.get("vars") or {}).pop(n, None) is not None:
                vars_dropped += 1
    effect = {"settings.contact 移除": 1 if had_contact else 0,
              "判据移除条数": crit_removed,
              "var 移除个数": vars_dropped}
    return out, effect


ABLATIONS = {
    "no_hertz": ab_no_hertz,
    "no_snapshot": ab_no_snapshot,
    "no_skip": ab_no_skip,
    "no_l3": ab_no_l3,
    "no_criteria": ab_no_criteria,
}

# 每个消融归因出哪一笔(用于打印账单)
ATTR = {
    "no_hertz": ("Hertz 峰值剪应力扫描", "接触子系统内"),
    # ★ 口径:改的是 record_policy ⇒ 差值 = 快照渲染 + 记录落账,两笔合在一起
    "no_snapshot": ("快照与记录(渲染+落账)", "固定开销"),
    "no_skip": ("scope_skip 事件流", "hot_loop 内"),
    "no_l3": ("整个 L3 接触子系统", "固定开销"),
    "no_criteria": ("判据求值 + judgement 记录", "固定开销(诊断臂:改信封,只测成本)"),
}


def effect_is_empty(effect: dict) -> bool:
    """effect 里所有**计数值**全为 0 ⇒ 变体没生效。"""
    nums = [v for v in effect.values() if isinstance(v, (int, float))]
    return not nums or all(v == 0 for v in nums)


# ---------------------------------------------------------------- 等价性核对


ENVELOPE_STEP_LIMIT = 200  # 普查限步:laser 请求 steps=30000 ⇒ 全步普查 ~90 s/次、126 万事件;
                           # 限到 200 步 ⇒ ~1 s。事件/步是**比值**(分子分母同缩)⇒ 限步不改比值;
                           # scope_targets 取第 0 步 ⇒ 天然无影响。全步核对见 --full-census-check。


def kernel_envelope(request_path: str, step_limit: int | None = ENVELOPE_STEP_LIMIT):
    """跑内核 --envelope,返回 (env, err)。默认把 steps 限到 ENVELOPE_STEP_LIMIT(普查只看比值)。"""
    if not os.path.isfile(KERNEL):
        return None, f"内核二进制不存在({KERNEL});先 build release"
    path = request_path
    tmp = None
    if step_limit is not None:
        with open(os.path.join(ROOT, request_path)) as fh:
            req = json.load(fh)
        req["steps"] = min(int(req.get("steps", step_limit)), step_limit)
        fd, tmp = tempfile.mkstemp(suffix=".json", prefix="perf_bill_env_")
        with os.fdopen(fd, "w") as fh:
            json.dump(req, fh, ensure_ascii=False)
        path = tmp
    try:
        proc = subprocess.run(
            [KERNEL, "--request", path, "--envelope"],
            capture_output=True, text=True, cwd=ROOT,
        )
    finally:
        if tmp:
            os.unlink(tmp)
    if proc.returncode != 0:
        err_lines = [l for l in (proc.stderr or "").splitlines() if l.strip()][:5]
        return None, f"simspace-kernel --envelope exit={proc.returncode} · stderr: {' / '.join(err_lines) or '(空)'}"
    try:
        return json.loads(proc.stdout), None
    except json.JSONDecodeError as exc:
        return None, f"--envelope 输出不是合法 JSON({exc})"


def scope_targets(request_path: str):
    """取第 0 步每个函数选中的目标集合(用于核对消融的等价性)。

    ★ 口径:**只覆盖第 0 步**。变量谓词的函数在后续步可能换目标集,不在核对范围。
    """
    env, err = kernel_envelope(request_path)
    if env is None:
        return None, err
    out = {}
    for e in env.get("events", []):
        if e.get("kind") == "scope_enter" and e.get("step") == 0:
            out.setdefault(e["payload"]["function"], []).append(
                tuple(sorted(e["payload"]["targets"])))
    return {k: sorted(v) for k, v in out.items()}, None


def event_census(request_path: str, full: bool = False):
    """每步的事件构成(分母 = step_begin 事件数;runtime.rs:28 EV_STEP_BEGIN)。

    默认限步(ENVELOPE_STEP_LIMIT);full=True 跑全步一次,用于核对
    「限步口径与全步口径的每步比值一致」(比值分子分母同缩 ⇒ 理论上必同)。"""
    env, err = kernel_envelope(request_path, None if full else ENVELOPE_STEP_LIMIT)
    if env is None:
        return None, err
    steps = max(1, len([e for e in env.get("events", []) if e.get("kind") == "step_begin"]))
    c = Counter(e.get("kind") for e in env.get("events", []))
    return {k: round(v / steps, 2) for k, v in sorted(c.items())}, None


# ---------------------------------------------------------------- 槽位构成普查(P2 验收输入)


def _quantity_mode(entry: dict) -> str:
    """量声明里的归属模式:attribute ⇒ member;var 看 owner 有没有 pair。"""
    owner = entry.get("owner") or {}
    return "pair" if "pair" in owner else "member"


def slot_census(request_path: str):
    """**槽位构成普查**:读槽 / gather 位里有多少是"冻结属性"。

    口径(与 `runtime.rs::slot_plan` 同构,用第 0 步的实际目标集):
      · 每个函数的每个读/写声明 ⇒ 一个 SlotPlan;
      · 槽位数 = plan 的 indices 长度:量的归属模式 == 作用域类别 ⇒ len(targets);
        量是 member 级、作用域是 pair ⇒ 2×len(targets);其余 ⇒ len(targets)(全 NONE);
      · 「属性位」= 该量的 `is_attribute` 为真( attributes ⇒ 是;vars ⇒ 否)。
    ★ 这是 **P2 的验收输入**:`P2 改完后用同一条命令复测` ⇒
      「属性位占比 前→后」+「实测 Δadvance」+「理论预期(属性位占比×剩余搬运)」三件套对齐。
    """
    with open(os.path.join(ROOT, request_path)) as fh:
        req = json.load(fh)
    space = req["definition"]
    env, err = kernel_envelope(request_path)
    if env is None:
        return None, err
    targets_by_fn = {}
    for e in env.get("events", []):
        if e.get("kind") == "scope_enter" and e.get("step") == 0:
            targets_by_fn.setdefault(e["payload"]["function"], []).append(
                e["payload"]["targets"])
    # 量名 → (mode, is_attribute)
    qty = {}
    for a in space.get("attributes", []):
        qty[a["name"]] = ("member", True, "attribute")
    for m in space.get("members", []):
        for vn, vs in (m.get("vars") or {}).items():
            qty.setdefault(vn, (_quantity_mode(vs), False, f"var@{m.get('id','?')}"))
    for it in space.get("items", []):
        pass  # (对级 var 走 attributes 之外的对级声明;目前四台都没有)
    rows, totals = [], {"read_slots": 0, "read_attr": 0,
                        "gather_positions": 0, "gather_attr": 0}
    for fn in space.get("functions", []):
        fid = fn["id"]
        scope_kind = (fn.get("scope") or {}).get("kind", "member")
        tgts = targets_by_fn.get(fid) or [[]]
        ntgts = len(tgts[0])
        for side in ("reads", "writes"):
            for entry in fn.get(side, []):
                qname = entry["name"] if isinstance(entry, dict) else entry
                declared_mode = entry.get("mode") if isinstance(entry, dict) else None
                mode, is_attr, origin = qty.get(
                    qname,
                    (declared_mode or "member", False, "未归类(不在 attributes/members.vars 里)"))
                if mode == scope_kind:
                    n = ntgts
                elif mode == "member" and scope_kind == "pair":
                    n = 2 * ntgts
                else:
                    n = ntgts
                rows.append({"function": fid, "side": side[:-1], "quantity": qname,
                             "origin": origin, "mode": mode, "scope": scope_kind,
                             "targets": ntgts, "slots": n, "attribute": is_attr})
                totals[f"{side[:-1]}_slots" if side == "reads" else "write_slots"] = \
                    totals.get(f"{side[:-1]}_slots" if side == "reads" else "write_slots", 0) + n
                totals["gather_positions"] += n
                if is_attr:
                    totals["read_attr" if side == "reads" else "write_attr"] = \
                        totals.get("read_attr" if side == "reads" else "write_attr", 0) + n
                    totals["gather_attr"] += n
    return {"rows": rows, "totals": totals}, None


# ---------------------------------------------------------------- 主流程


def run_load(name: str, path: str, steps: int, repeats: int, rounds: int, work: str,
             fail_log: list, full_census_check: bool = False) -> dict | None:
    req_path = os.path.join(ROOT, path)
    if not os.path.isfile(req_path):
        line = f"[读不到] {name}:request 文件不存在({path})"
        print(line, file=sys.stderr)
        fail_log.append(line)
        return None
    with open(req_path) as fh:
        base_req = json.load(fh)

    results = {"load": name, "request": path, "variants": {}}
    fail_log.clear()

    base_file = os.path.join(work, f"{name}_base.json")
    with open(base_file, "w") as fh:
        json.dump(base_req, fh, ensure_ascii=False)
    base = best_of(base_file, steps, repeats, rounds, fail_log)
    if base is None:
        for err in fail_log:
            print(f"[读不到] {name}: {err}", file=sys.stderr)
        return None
    results["variants"]["base"] = base

    # 事件构成 + 第 0 步目标集(基线)
    results["events_per_step"], ev_err = event_census(base_file)
    if ev_err:
        print(f"[读不到] {name}: 事件普查失败: {ev_err}", file=sys.stderr)
    if full_census_check:
        full_ev, full_err = event_census(base_file, full=True)
        if full_ev is None:
            print(f"[读不到] {name}: 全步普查失败: {full_err}", file=sys.stderr)
        else:
            same = (full_ev == results.get("events_per_step"))
            print(f"[{'OK' if same else 'WARN'}] {name}: 限步 vs 全步 每步事件比值"
                  f"{'一致 ✓' if same else '不一致 ⚠ 限步=' + json.dumps(results.get('events_per_step'), ensure_ascii=False) + ' 全步=' + json.dumps(full_ev, ensure_ascii=False)}")
    base_targets, tg_err = scope_targets(base_file)
    if tg_err:
        print(f"[读不到] {name}: 目标集提取失败: {tg_err}", file=sys.stderr)

    for key, fn in ABLATIONS.items():
        variant, effect = fn(base_req)
        vfile = os.path.join(work, f"{name}_{key}.json")
        with open(vfile, "w") as fh:
            json.dump(variant, fh, ensure_ascii=False)
        if effect_is_empty(effect):
            # ★ 变体没生效 ⇒ **不许报 Δ**(否则"消融没生效"会被读成"这笔钱是 0")
            reasons = {
                "no_hertz": "空间成员 attrs 里没有 foot_edge_radius(或已为 0)⇒ Hertz 消融没改到任何东西",
                "no_snapshot": "definition.settings 里原本没有 record_policy ⇒ 替换无从谈起",
                "no_skip": "没有 pair 作用域对象或没有可补的 *_role 属性 ⇒ 一个角色属性都没补上",
                "no_l3": "settings.contact / 判据 / 4 个 var 一个都没命中 ⇒ L3 消融没改到任何东西",
                "no_criteria": "空间里本来就没有 criteria ⇒ 没东西可去",
            }
            results["variants"][key] = {"invalid": True, "effect": effect, "reason": reasons[key]}
            continue
        m = best_of(vfile, steps, repeats, rounds, fail_log)
        if m is None:
            for err in fail_log:
                print(f"[读不到] {name}/{key}: {err}", file=sys.stderr)
            results["variants"][key] = {"invalid": True, "effect": effect, "reason": "perf_probe 读不到(见上方错误行)"}
            continue
        m["delta_advance"] = base["advance"] - m["advance"]
        m["delta_hot"] = base["hot"] - m["hot"]
        m["delta_fixed"] = base["fixed"] - m["fixed"]
        m["effect"] = effect
        if key == "no_skip":
            t, err = scope_targets(vfile)
            m["targets_identical"] = (base_targets is not None and t == base_targets and err is None)
            m["events_per_step"], _ = event_census(vfile)
        if key == "no_l3":
            m["events_per_step"], _ = event_census(vfile)
        results["variants"][key] = m

    return results


def print_bill(res: dict) -> None:
    name = res.get("load")
    if not name:
        return
    base = res["variants"]["base"]
    print(f"\n=== {name} ===  advance {base['advance']:.4f} ms/步 · "
          f"hot {base['hot']:.4f} · fixed {base['fixed']:.4f} "
          f"({100 * base['fixed'] / max(base['advance'], 1e-9):.1f}%) · "
          f"{base['calls_per_step']:.0f} 调用/步")
    ev = res.get("events_per_step")
    if ev:
        print("  事件/步: " + " · ".join(f"{k}={v}" for k, v in ev.items()))
        print("  ★ 事件普查口径:限步(→%d 步)下的**比值**(分子分母同缩 ⇒ 限步不改比值);"
              "全步核对用 --full-census-check。" % ENVELOPE_STEP_LIMIT)
    print(f"  {'消融':<14}{'Δadvance':>11}{'占比':>8}   归因(含变体生效证据)")
    for key in ABLATIONS:
        m = res["variants"].get(key)
        if m is None:
            print(f"  {key:<14}{'(读不到)':>11}")
            continue
        if m.get("invalid"):
            eff = " · ".join(f"{k}={v}" for k, v in m.get("effect", {}).items())
            print(f"  {key:<14}{'(变体无效)':>11}   Δ 无意义 ⇒ 不报数 · 生效证据: {eff or '(空)'}"
                  f" · 原因: {m.get('reason','')}")
            continue
        d = m["delta_advance"]
        pct = 100 * d / max(base["advance"], 1e-9)
        label, bucket = ATTR[key]
        extra = ""
        if key == "no_skip":
            extra = "  [目标集逐字相同(第 0 步): %s]" % ("是" if m.get("targets_identical") else "**否**")
            evn = m.get("events_per_step") or {}
            if "scope_skip" in evn:
                extra += f"  [变体 scope_skip/步 = {evn['scope_skip']}]"
        eff = " · ".join(f"{k}={v}" for k, v in m.get("effect", {}).items())
        print(f"  {key:<14}{d:>10.4f}m{pct:>7.1f}%   {label}({bucket}){extra}")
        print(f"  {'':<14}{'':>11}{'':>8}   生效证据: {eff}")
    if (res.get("events_per_step") or {}).get("scope_skip", 0) < 1:
        print("  ★ 基线 scope_skip/步 < 1:若 P1b(跳过集变化才发事件)已落地,"
              "这是**预期** —— no_skip 变体的 Δ→0 不是「优化没生效」。")
    print("  ★ 取数层级 = 最小均值(repeat 取均值,rounds 取最小);等价性核对覆盖第 0 步。")
    print("  ★ 若某个 Δ 与本单 §1.2 的登记值差得多,**先看 rounds 够不够**(机器共享 ⇒ 至少 3)。")


def print_slots(name: str, path: str, census: dict) -> None:
    t = census["totals"]
    rs, gs = t.get("read_slots", 0), t["gather_positions"]
    ra, ga = t.get("read_attr", 0), t["gather_attr"]
    decl_reads = sum(1 for r in census["rows"] if r["side"] == "read")
    decl_reads_attr = sum(1 for r in census["rows"] if r["side"] == "read" and r["attribute"])
    print(f"\n=== 槽位构成普查 · {name} ===")
    print("  ★ 本普查按 runtime.rs::slot_plan 规则**用 Python 复算** ⇒ 内核改槽位规则时须同步此处;"
          "若怀疑漂移,先对 runtime.rs::slot_plan 逐条核对。")
    print(f"  ① 声明口径(不依赖槽位规则,稳健):读声明 {decl_reads} 条 · 其中属性 "
          f"{decl_reads_attr}({100*decl_reads_attr/max(decl_reads,1):.1f}%)")
    print(f"  ② 槽位展开口径(依赖复算):读槽 {rs} · 属性 {ra}({100*ra/max(rs,1):.1f}%) · "
          f"写槽 {t.get('write_slots',0)} · gather 位 {gs} · 属性位 {ga}({100*ga/max(gs,1):.1f}%)")
    print("  逐属性(名字 · 来源 · 侧 · 函数 · 槽位数):")
    for r in census["rows"]:
        if r["attribute"]:
            print(f"    · {r['quantity']} · {r['origin']} · {r['side']} · {r['function']} · {r['slots']} 槽")
    print("  ★ 这是 P2 的验收输入:P2 改完后用同一条命令复测 ⇒ 属性位占比(前→后)"
          " + 实测 Δadvance + 理论预期(占比×剩余搬运)三件套对齐。")


def main() -> int:
    ap = argparse.ArgumentParser(description="每步成本账单(消融法)")
    ap.add_argument("--repeats", type=int, default=5, help="perf_probe 每次的重复数")
    ap.add_argument("--rounds", type=int, default=4,
                    help="同一变体跑几遍取最小(★ 机器共享时**至少 3**;"
                         "实测同一消融在 rounds=1 与 rounds=9 之间的 Δ 能差 2 倍以上)")
    ap.add_argument("--steps", type=int, default=200, help="perf_probe 的步数")
    ap.add_argument("--only", choices=sorted(LOADS), help="只测一个负载")
    ap.add_argument("--out", help="把结果写成 JSON")
    ap.add_argument("--slots", action="store_true",
                    help="槽位构成普查(读槽/gather 位的冻结属性占比;P2 验收输入;不跑 perf_probe,秒级)")
    ap.add_argument("--full-census-check", action="store_true",
                    help="事件普查另跑一次全步版,核对限步口径与全步口径的每步比值一致"
                         "(laser 全步 ~90 s,默认关)")
    args = ap.parse_args()

    if args.slots:
        wanted = [n for n in LOADS if not args.only or args.only == n]
        rc = 0
        for name in wanted:
            census, err = slot_census(LOADS[name])
            if census is None:
                print(f"[读不到] {name}: {err}", file=sys.stderr)
                rc = 2
                continue
            print_slots(name, LOADS[name], census)
        skipped = [n for n in LOADS if n not in wanted]
        if skipped:
            print(f"(跳过负载:{', '.join(skipped)};--only {args.only} 只测 {args.only})")
        return rc

    if not os.path.isfile(PROBE):
        print(f"找不到 {PROBE}\n"
              f"先编:cd kernel-rs && cargo build --release "
              f"(cargo 可能不在 PATH:export PATH=\"$HOME/.cargo/bin:$PATH\")",
              file=sys.stderr)
        return 2

    wanted = [n for n in LOADS if not args.only or args.only == n]
    skipped = [n for n in LOADS if n not in wanted]
    print(f"测的负载:{', '.join(wanted)}"
          + (f" · 跳过:{', '.join(skipped)}(--only {args.only})" if skipped else ""))

    work = tempfile.mkdtemp(prefix="perf_bill_")
    out = {}
    failed = []
    try:
        for name, path in LOADS.items():
            if args.only and args.only != name:
                continue
            fail_log: list = []
            res = run_load(name, path, args.steps, args.repeats, args.rounds, work,
                           fail_log, full_census_check=args.full_census_check)
            if res is None:
                failed.append(name)
                continue
            out[name] = res
            print_bill(res)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if failed:
        print(f"\n[错误] 以下负载没测出来(错误行见上,不许静默):{', '.join(failed)}",
              file=sys.stderr)

    if args.out:
        with open(args.out, "w") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        print(f"\n已写 {args.out}")

    print("\n★ 纪律:Δ 必须在**两个独立会话**里复现才算数;跨机器绝对值不可比。")
    print("★ 本脚本只读仓库、只往 /tmp 写。")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
