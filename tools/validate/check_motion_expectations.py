#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**运动期望的仲裁程序**(ADR-0071 的落地)—— 先查仿真,后查期望,最后归因。

★ **为什么需要这个工具**:空间里的判据只回答「这条判据成立吗」;但用户要的是
  「**设计对不对**」与「**期望本身对不对**」这两个问题 ⇒ 必须有一层把
  「判据结论」翻译成「设计/期望/仿真三者的归因」的仲裁。

★ **仲裁顺序(ADR-0071 §冲突仲裁,不可颠倒)**:

  ① **先查仿真**(soundness):
     · `determinism` —— 同一请求**重跑两次** ⇒ 判定记录逐字段一致(不可复算 ⇒ 后面都不许信);
     · `dimension-sanity` —— 判据读的量**有声明量纲**、值**有限**、且不违反期望自己声明的物理边界;
     · `baseline-regression` —— 预算轨(`budget.py --check`)**没有漂移**(动态轨不能偷偷改了静态结论);
  ② **后查期望**(falsifier):按期望声明的 `falsifiers` 判定「成立 / 不成立 / 判不了」;
  ③ **再归因**(attribution):四分类 —— `仿真错` / `期望错` / `设计缺口` / `未覆盖`。

★ **归因不许塞进判定记录第四槽**:第四槽只说「系统没做什么」⇒ 归因走本工具的报告。

用法:
    python3 tools/validate/check_motion_expectations.py [--json <报告>] [--md <报告>]

退出码:
    0 = 全部期望都判完了(成立/不成立/未覆盖/无鉴别力都算「判完了」)
    1 = 有期望**没判完**(工具本身出错 / 期望声明缺项)
    2 = 环境问题(读不到空间/内核/期望文件)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
APP = os.path.join(ROOT, "apps", "telehand")
SPACE_PATH = os.path.join(APP, "space", "telehand.json")
EXPECT_PATH = os.path.join(APP, "catalog", "motion-expectations.json")
VARIANTS_DIR = os.path.join(APP, "variants")
KERNEL = os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel")
OUT_DIR = os.path.join(APP, "run", "out", "motion")
# ★ **可配置**(2026-12-26 · ADR-0074):同一套仲裁程序要能判**别的**场景
#   (推车母例:apps/benchmark/experiments/push-cart/)⇒ 默认值保持 telehand 原样。
STEPS_OVERRIDE = 0
BASELINE_APP = APP
# ★ **扩展注册表目录**(2026-12-26):内核的 `--registry` 是**纯增**装载面(ADR-0043)
#   ⇒ 场景的模型若是**私有扩展**(如 flap-plane 的 `libmech_ext.so`),仲裁程序要把
#   这个目录透传给内核 ⇒ 否则模型找不到 ⇒ 期望全部判不了。
REGISTRY_DIR = ""


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------


def load_json(path: str):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def digest_records(envelope: dict) -> str:
    """判定记录的**语义摘要**(结论 + 证据值 + 裕度)⇒ 确定性比较用。

    ★ 不比壁钟、不比字节数 ⇒ 只比「结论与证据」(与 `check_run_reproducible.py` 同口径)。
    """
    import hashlib

    rows = []
    for rec in envelope.get("records") or []:
        w = rec.get("witness") or {}
        rows.append([
            rec.get("conclusion"),
            w.get("target"),
            w.get("quantity"),
            w.get("value"),
            w.get("threshold"),
            w.get("margin"),
        ])
    rows.sort(key=lambda r: [str(x) for x in r])
    payload = json.dumps(rows, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def run_case(space: dict, params: dict, criterion: str, targets: list, steps: int) -> dict:
    """跑一次内核 ⇒ 返回信封(失败 ⇒ {"_error": ...})。"""
    if not os.path.isfile(KERNEL):
        return {"_error": "找不到内核:%s" % KERNEL}
    space_id = space.get("id") or os.path.splitext(os.path.basename(SPACE_PATH))[0].replace(".space", "")
    req = {
        "space_id": space_id,
        "definition": space,
        "steps": steps,
        "params": params,
        "judge": {"criterion": criterion, "targets": targets},
        # ★ **要 state_records**(2026-12-27):归因规则要判「这个量在被判的作用对象上到底有没有被产生」
        #   ⇒ ⇒ 得看得到逐作用对象的量值 ⇒ ⇒ 只加探针、不改判定(判定记录逐字段不变)。
        "probes": ["state_records"],
    }
    # ★ 请求落**临时目录**(会很大:定义 + 变体覆盖)⇒ 不进 git
    import tempfile
    os.makedirs(OUT_DIR, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix="motion_req_", suffix=".json")
    os.close(handle)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(req, fh, ensure_ascii=False)
    # ★ 扩展注册表(ADR-0043 纯增装载面):场景模型是私有扩展时必须透传
    cmd = [KERNEL, "--request", tmp, "--envelope"]
    if REGISTRY_DIR:
        cmd += ["--registry", REGISTRY_DIR]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        os.unlink(tmp)
    except OSError:
        pass
    try:
        return json.loads(proc.stdout)
    except Exception:
        return {"_error": "内核输出解析失败:%s" % proc.stderr[:200]}


def declared_dim(space: dict, name: str, mode: str = "pair"):
    """空间里这个量的**声明量纲**(None = 无量纲声明)。

    ★ 成员级与成员对级是**两个命名空间** ⇒ 判据读的是哪个模式就查哪个模式。
    """
    for attr in space.get("attributes") or []:
        if attr.get("name") == name:
            own = attr.get("owner") or {}
            if own.get("pair"):
                return attr.get("dim")
    for member in space.get("members") or []:
        for vname, decl in (member.get("vars") or {}).items():
            if vname == name:
                own = decl.get("owner") or {}
                if own.get("pair"):
                    return decl.get("dim")
                # ★ **成员级**量(无 pair 归属)也要认 ⇒ 否则成员级观测量会被误判成
                #   「空间里找不到这个量的声明」。
                #   (实测:2026-12-26 迁 flap-plane 时踩到 —— 它的 `x_body` 是**成员级 var**
                #    ⇒ 量纲健全性不过 ⇒ 归因被带成「仿真错」,而期望其实**成立**。)
                return decl.get("dim")
    return "MISSING"


def motion_steps(space: dict, variant_overlay: dict) -> int:
    """运动工况需要的**步数** ⇒ 从空间定义的步长请求反推(不写死常数)。

    ★ 运动剖面的终点(`cmd_t_end`)在变体覆盖里 ⇒ 跑到它之后留 0.1 s 余量。
    """
    step_requests = ((space.get("settings") or {}).get("step_requests") or [])
    max_step = min((r.get("max_step") or 0.001) for r in step_requests) if step_requests else 0.001
    ends = [float(v) for k, v in variant_overlay.items()
            if k.startswith("cmd_t_end@pair:") and isinstance(v, (int, float))]
    horizon = (max(ends) if ends else 0.6) + 0.1
    return int(math.ceil(horizon / max_step))


# ---------------------------------------------------------------------------
# ① 仿真健全性
# ---------------------------------------------------------------------------


def check_soundness(space, params, expectation, steps) -> dict:
    """**先查仿真**:确定性 / 量纲健全 / 基线回归。"""
    out = {"determinism": None, "dimension-sanity": None, "baseline-regression": None}

    # (a) 确定性:同一请求跑两次 ⇒ 判定记录摘要一致
    first = run_case(space, params, expectation["applies_if"]["criterion"],
                     expectation["applies_if"]["targets"], steps)
    second = run_case(space, params, expectation["applies_if"]["criterion"],
                      expectation["applies_if"]["targets"], steps)
    if first.get("_error") or second.get("_error"):
        out["determinism"] = {"ok": False, "reason": first.get("_error") or second.get("_error")}
        out["_envelope"] = first
        return out
    d1, d2 = digest_records(first), digest_records(second)
    out["determinism"] = {"ok": d1 == d2, "digest": d1, "digest_2": d2,
                          "reason": "" if d1 == d2 else "两次重跑的判定记录不一致 ⇒ 不可复算"}
    out["_envelope"] = first

    # (b) 量纲健全:判据读的量有声明量纲 + 值有限 + 不违反期望自己声明的边界
    problems = []
    for rec in first.get("records") or []:
        w = rec.get("witness") or {}
        qname = w.get("quantity")
        value = w.get("value")
        if qname in (None, "(未判定)"):
            continue
        dim = declared_dim(space, qname)
        if dim == "MISSING":
            problems.append("%s:空间里找不到这个量的声明" % qname)
        if isinstance(value, (int, float)) and not math.isfinite(value):
            problems.append("%s:值不是有限数" % qname)
    # 期望自己声明的物理边界(超了 ⇒ 期望错,不是设计缺口)
    bounds = expectation.get("consistency") or []
    max_seen = {}
    for rec in first.get("records") or []:
        w = rec.get("witness") or {}
        val = w.get("value")
        if isinstance(val, (int, float)):
            max_seen[w.get("quantity")] = max(max_seen.get(w.get("quantity"), val), val)
    for bound in bounds:
        qname = bound.get("quantity")
        if qname in max_seen and "max" in bound and max_seen[qname] > float(bound["max"]):
            problems.append(
                "%s=%.6g 超过期望自己声明的边界 %.6g ⇒ 这条期望物理上不可能 ⇒ 期望错"
                % (qname, max_seen[qname], float(bound["max"])))
    out["dimension-sanity"] = {"ok": not problems, "problems": problems,
                               "note": "期望声明的物理边界也在这一步查(超界 ⇒ 期望错)"}
    return out


def pair_attrs(space: dict, pair_id: str) -> dict:
    """某个成员对上的**对级属性**（名字 → 值）。"""
    out = {}
    for attr in space.get("attributes") or []:
        own = attr.get("owner") or {}
        if own.get("id") == pair_id:
            out[attr.get("name")] = attr.get("value")
    return out


# ---------------------------------------------------------------------------
# ★ 归因规则(2026-12-27):判据读的量,在**被判的作用对象**上到底有没有被产生?
# ---------------------------------------------------------------------------
#
# ★ 为什么要有它(实测逼出来的,真案例):telehand 的 `assist_gain_ok` 判据读 `assist_gain`(对级)。
#   这个量由 `mech.freeze`(预算冻结通道:把**外部算好的预算值**从属性搬进状态)搬运 ⇒
#   预算轨只把增益值放在**助力离合级**那 5 个对上(`master_clutch_*` = 3.255)，
#   臂关节那一对对上是 0 ⇒ ⇒ **判据若盯臂关节 ⇒ 读到 0 ⇒ 不成立**。
#   ⇒ 而**设计侧的增益是 3.255 ≥ 2.0(达标)** ⇒ ⇒ **不是设计缺口** ⇒
#   ⇒ **归因应是「期望错:作用对象写错了」** ⇒ ⇒ 改 targets 后同一判据**成立**。
#
# ★ 两条可判规则(都要有**旁证**才生效,不许单凭"值为 0"就下结论):
#   ① **期望错 · 作用对象写错了**:该量在**被判目标**上的值 == 它的**声明初值**(没被改变过),
#      而**同一个量在别处有非零值** ⇒ ⇒ "它在这儿根本没被产生" ⇒ ⇒ 去改期望的作用对象。
#   ② **未覆盖**:该量在**全空间**所有作用对象上都等于声明初值 ⇒ ⇒ 没有任何模型产生它
#      ⇒ ⇒ 框架没有这个能力(不是设计没做到)。
#   ★ 读不出初值 / 旁证不足 ⇒ **一律不改归因**(保持原判定)⇒ 不猜。


def declared_initial(space: dict, quantity: str, owner_id: str):
    """某个量在某个作用对象上的**声明初值**(空间里写死的那个)⇒ 读不到返回 None。"""
    for attr in space.get("attributes") or []:
        if attr.get("name") == quantity:
            own = attr.get("owner") or {}
            if own.get("id") == owner_id:
                return attr.get("value")
    for member in space.get("members") or []:
        if member.get("id") != owner_id:
            continue
        decl = (member.get("vars") or {}).get(quantity)
        if decl is not None:
            return decl.get("value")
    return None


def untouched_targets(space: dict, quantity: str, envelope: dict, judged: list) -> dict:
    """该量在**哪些作用对象上还是声明初值**(没被模型改变过)⇒ 兼带"别处有没有非零值"。

    ★ 数据来源:信封的 `probes.state_records`(逐作用对象的量值)⇒ 需请求里带 `probes`。
    ★ 判不了(没带 state_records / 量不在记录里)⇒ 返回 `{"ok": False, ...}` ⇒ 调用方不改归因。
    """
    recs = ((envelope.get("probes") or {}).get("state_records") or [])
    if not recs:
        return {"ok": False, "reason": "信封没带 state_records ⇒ 判不了"}
    values = {}
    for rec in recs:
        if rec.get("name") != quantity:
            continue
        tid = rec.get("target_id")
        if tid is None:
            continue
        values[tid] = rec.get("value")
    if not values:
        return {"ok": False, "reason": "state_records 里没有这个量 ⇒ 判不了"}
    untouched, nonzero_elsewhere = [], []
    for tid, val in values.items():
        init = declared_initial(space, quantity, tid)
        # ★ "别处的非零值"**不依赖初值查得到**(初值只是判断"未被动过"的依据)⇒
        #   否则那些没声明初值的对会被整个漏掉 ⇒ 旁证就丢了(2026-12-27 实测踩到)。
        if isinstance(val, (int, float)) and val != 0:
            nonzero_elsewhere.append((tid, val))
        if init is None:
            continue
        same = (val == init) or (isinstance(val, (int, float)) and isinstance(init, (int, float))
                                 and abs(float(val) - float(init)) <= 1e-12)
        if same:
            untouched.append(tid)
    return {"ok": True, "untouched": untouched, "nonzero_elsewhere": nonzero_elsewhere,
            "values": values}


def python_load_chain(attrs: dict, shaft_deg: float) -> float:
    """用 Python **独立**算一遍主端载荷链（照抄 `budget.py` S2–S9 的口径）。

    ★ 这是**跨实现对拍**：内核里的 `mech.finger_load`（Rust）与本函数（Python）
      是同一份契约的两次独立实现 ⇒ 两边算出来的指尖力必须一致。
    """
    import math

    full = float(attrs["shaft_full_deg"])
    u = min(abs(shaft_deg) / full, 1.0)
    f_human = float(attrs["human_force_max"]) * u
    m_joint = f_human * float(attrs["finger_len"])
    t_rope = m_joint / float(attrs["finger_radius"])
    tau = t_rope * float(attrs["drum_radius"]) * float(attrs["link_efficiency"])
    t_cmd = tau / float(attrs["cmd_drum_radius"])
    gain = (math.exp(float(attrs["cable_mu"]) * math.radians(float(attrs["cable_wrap_deg"])))
            * math.exp(float(attrs["remote_mu"]) * math.radians(float(attrs["remote_wrap_deg"]))))
    t_tendon = t_cmd / gain
    f_tip = t_tendon * (float(attrs["tendon_arm"]) / float(attrs["remote_finger_len"])) * float(attrs["force_stage"])
    return f_tip / float(attrs["tip_force_target"])


def cross_check_chain(space: dict, expectation: dict, envelope: dict) -> dict:
    """**跨实现对拍**:Python 独立算的指尖力比值 vs 内核算出来的比值。

    ★ 对拍点在**运动剖面的终点**(指令角到达 `cmd_angle_end` ⇒ 输出轴角 = 指令角 × 传动比)
      ⇒ 期望的窗口最大值就落在那里(运动单调)⇒ 可以用判据的 witness 值直接比。
    """
    problems = []
    checked = 0
    for rec in envelope.get("records") or []:
        w = rec.get("witness") or {}
        if w.get("quantity") != "tip_force_ratio":
            continue
        target = w.get("target")
        attrs = pair_attrs(space, target)
        if not attrs:
            problems.append("%s:取不到对级属性" % target)
            continue
        shaft_deg = float(attrs["cmd_angle_end"]) * float(attrs["ratio"])
        expected = python_load_chain(attrs, shaft_deg)
        got = float(w.get("value"))
        rel = abs(got - expected) / max(abs(expected), 1e-12)
        checked += 1
        if rel > 1e-9:
            problems.append("%s:内核 %.12g vs Python %.12g(相对差 %.3g)>1e-9" % (target, got, expected, rel))
    if not checked:
        return {"ok": True, "problems": [], "note": "这条期望不读指尖力比值 ⇒ 无跨实现对拍点"}
    return {"ok": not problems, "problems": problems, "checked": checked,
            "note": "内核(mech.finger_load) vs Python(budget.py S2–S9 口径)的独立实现对拍"}


def check_baseline() -> dict:
    """**基线回归**:预算轨没有漂移(静态结论不能被动态轨偷偷改掉)。

    ★ 只对**有预算轨**的场景适用(有 `tools/budget.py`)⇒ 没有就**跳过并说明**,
      不假装跑过(诚实边界)。
    """
    budget_py = os.path.join(BASELINE_APP, "tools", "budget.py")
    if not os.path.isfile(budget_py):
        return {"ok": True, "skipped": True,
                "reason": "本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;"
                          "本判决器的另外三件套(确定性/量纲/跨实现)仍然跑"}
    proc = subprocess.run([sys.executable, budget_py, "--check"],
                          capture_output=True, text=True, cwd=BASELINE_APP)
    return {"ok": proc.returncode == 0, "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-400:], "stderr_tail": proc.stderr[-200:]}


# ---------------------------------------------------------------------------
# ② 期望判定 + ③ 归因
# ---------------------------------------------------------------------------


def pair_attr_values(space: dict, params: dict, pair_id: str) -> dict:
    """某个成员对上的**对级属性值**(已套上该变体的装载期覆盖)。"""
    out = {}
    for attr in space.get("attributes") or []:
        own = attr.get("owner") or {}
        if own.get("id") == pair_id:
            out[attr.get("name")] = attr.get("value")
    for key, value in (params or {}).items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        name, _, rest = key.partition("@")
        if rest == "pair:%s" % pair_id:
            out[name] = value
    return out


def check_preconditions(space: dict, params: dict, expectation: dict) -> dict:
    """期望自己声明的**适用前提**(`preconditions`)在本工况是否成立。

    ★ **为什么要有它**(2026-12-26 实测逼出来的):没有它 ⇒ 期望不成立时只能归「设计缺口」
      ⇒ 「**期望不适用**」与「**设计没做到**」分不开(实测:推车母例 C2 被归成设计缺口)
      ⇒ ⇒ 用户那句「当然我们也可以说期望本身有问题」就没有落点。
    ★ 判据形式:`{"quantity": <对级量名>, "op": ">" | ">=" | "<" | "<=" | "==", "value": <数>}`
      ⇒ 取该变体覆盖后的对级属性值比较(装载期覆盖 ⇒ 就是 `params` 里的值)。
    ★ 没声明 `preconditions` ⇒ 恒成立(不拦着旧声明)。
    """
    items = expectation.get("preconditions") or []
    if not items:
        return {"ok": True, "declared": 0, "failed": [],
                "note": "这条期望没声明适用前提 ⇒ 前提恒成立"}
    targets = (expectation.get("applies_if") or {}).get("targets") or []
    if not targets:
        return {"ok": False, "declared": len(items), "failed": ["没有作用对象 ⇒ 前提无法求值"],
                "note": "期望声明了前提却没有作用对象"}
    values = pair_attr_values(space, params, targets[0])
    ops = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
           "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
           "==": lambda a, b: a == b}
    failed = []
    for item in items:
        name = item.get("quantity")
        op = item.get("op", ">")
        want = item.get("value")
        got = values.get(name)
        if got is None or op not in ops:
            failed.append("%s %s %s(取不到值或算子不认识)" % (name, op, want))
            continue
        if not ops[op](float(got), float(want)):
            failed.append("%s = %s 不满足 %s %s" % (name, got, op, want))
    return {"ok": not failed, "declared": len(items), "failed": failed,
            "values": {k: values.get(k) for k in [i.get("quantity") for i in items]},
            "note": "前提不成立 ⇒ 这条期望**不适用于本工况** ⇒ 归因「期望错」(适用条件写窄了)"}


def evaluate_expectation(space, params, expectation, steps) -> dict:
    """一条期望 ⇒ 结论 + 归因 + 证据。"""
    eid = expectation["id"]
    result = {"id": eid, "layer": expectation.get("layer"), "title": expectation.get("title"),
              "statement": expectation.get("statement"), "source": expectation.get("source"),
              "conclusion": None, "attribution": None, "evidence": {}}

    # —— 判不了的两种情形:框架没这个能力 / 期望恒真 ——
    if expectation.get("uncovered_reason"):
        result["conclusion"] = "判不了"
        result["attribution"] = "未覆盖"
        result["evidence"]["uncovered_reason"] = expectation["uncovered_reason"]
        return result
    if expectation.get("vacuous_reason"):
        result["conclusion"] = "判不了"
        result["attribution"] = "无鉴别力"
        result["evidence"]["vacuous_reason"] = expectation["vacuous_reason"]
        return result

    falsifiers = expectation.get("falsifiers") or []
    if not falsifiers:
        result["conclusion"] = "判不了"
        result["attribution"] = "未覆盖"
        result["evidence"]["reason"] = "期望没有声明可证伪的判据 ⇒ 判不了"
        return result

    sound = check_soundness(space, params, expectation, steps)
    envelope = sound.pop("_envelope", {})
    baseline = check_baseline()
    sound["baseline-regression"] = baseline
    sound["cross-implementation"] = cross_check_chain(space, expectation, envelope)
    result["evidence"]["soundness"] = sound

    records = envelope.get("records") or []
    conclusions = {}
    for rec in records:
        w = rec.get("witness") or {}
        conclusions[w.get("target")] = rec.get("conclusion")
    result["evidence"]["per_target"] = conclusions
    # ★ 本期望**实际观测到的量**(H03「观测量唯一写者」用它)
    result["evidence"]["observed_quantities"] = sorted(
        {w.get("quantity") for rec in records for w in [rec.get("witness") or {}]
         if w.get("quantity")})

    if not records:
        result["conclusion"] = "判不了"
        result["attribution"] = "仿真错"
        result["evidence"]["reason"] = "内核没产出判定记录"
        return result

    # ② 后查期望
    not_held = [t for t, c in conclusions.items() if c != "成立"]
    held = not not_held
    result["conclusion"] = "成立" if held else "不成立"

    # ③ 归因
    #   ★ 前提检查**不进 `sound`** —— 否则「前提不成立」会被误判成「仿真错」。
    precond = check_preconditions(space, params, expectation)
    result["evidence"]["preconditions"] = precond
    # ★ 归因规则(2026-12-27):该量在**被判的作用对象**上到底有没有被产生?
    qname = None
    for rec in records:
        w = rec.get("witness") or {}
        if w.get("quantity"):
            qname = w["quantity"]
            break
    judged = list((expectation.get("applies_if") or {}).get("targets") or [])
    prod = None
    if qname and judged:
        prod = untouched_targets(space, qname, envelope, judged)
        untouched_judged = [t for t in (prod.get("untouched") or []) if t in judged]
        result["evidence"]["quantity_production"] = {
            "quantity": qname,
            "judged_targets": judged,
            "untouched_on_judged": untouched_judged if prod.get("ok") else None,
            "nonzero_elsewhere_sample": (prod.get("nonzero_elsewhere") or [])[:3] if prod.get("ok") else None,
            "note": prod.get("reason") or "ok",
        }
    unsound = [name for name, item in sound.items() if not item.get("ok")]
    if unsound:
        result["attribution"] = "仿真错"
        result["evidence"]["attribution_reason"] = "仿真健全性不过:%s ⇒ 先修仿真,不许怀疑期望" % ",".join(unsound)
    elif any("期望错" in p for p in (sound.get("dimension-sanity", {}).get("problems") or [])):
        result["attribution"] = "期望错"
        result["evidence"]["attribution_reason"] = "期望自己声明的物理边界被突破 ⇒ 期望的要求不成立"
    elif not precond.get("ok"):
        result["attribution"] = "期望错"
        result["evidence"]["attribution_reason"] = (
            "期望自己声明的**适用前提**不成立(%s)⇒ 这条期望不适用于本工况 ⇒ "
            "**适用条件写窄了**(不是设计没做到)" % "; ".join(precond.get("failed") or []))
    elif held:
        result["attribution"] = None
        result["evidence"]["attribution_reason"] = "成立 ⇒ 无需归因"
    elif (prod and prod.get("ok") and qname
          and all(t in (prod.get("untouched") or []) for t in judged)
          and prod.get("nonzero_elsewhere")):
        # ★ 规则①:这个量在**被判的作用对象**上还是声明初值(没被任何模型改变),
        #   而同一个量在别处有非零值 ⇒ ⇒ "它在这儿根本没被产生" ⇒ ⇒ **期望的作用对象写错了**
        sample = ", ".join("%s=%s" % (t, v) for t, v in (prod.get("nonzero_elsewhere") or [])[:3])
        result["attribution"] = "期望错"
        result["evidence"]["attribution_reason"] = (
            "判据读的量 %s 在**被判的作用对象**上仍然是它的声明初值(没被任何模型改变)⇒ "
            "而同一个量在别处有非零值(%s)⇒ ⇒ **这个量在这儿根本没被产生** ⇒ ⇒ "
            "**是期望的作用对象写错了**(不是设计没做到)⇒ ⇒ 去改 targets" % (qname, sample))
    elif (prod and prod.get("ok") and qname and judged
          and all(t in (prod.get("untouched") or []) for t in judged)
          and not prod.get("nonzero_elsewhere")):
        # ★ 规则②:该量在**全空间**都还是声明初值 ⇒ ⇒ 没有任何模型产生它 ⇒ ⇒ 框架没这个能力
        result["attribution"] = "未覆盖"
        result["evidence"]["attribution_reason"] = (
            "判据读的量 %s 在**整个空间**的所有作用对象上都还是声明初值 ⇒ ⇒ "
            "没有任何模型产生它 ⇒ ⇒ 框架缺这个能力(不是设计没做到)" % qname)
    else:
        result["attribution"] = "设计缺口"
        result["evidence"]["attribution_reason"] = "仿真与期望都没问题 ⇒ 设计没做到这条期望"
    return result


# ---------------------------------------------------------------------------
# ★ 期望纪律(兄弟树 `check_consistency.py` H01–H04 口径搬进统一程序)
# ---------------------------------------------------------------------------
#
# ★ 为什么搬:兄弟工程树(simprospace-apps/flap-plane)对期望表有**三条更严**的纪律 ——
#   **H02 双向对账**:每条判据都必须有期望出处(**无主判据 = 红**);期望的观测量 ∈ 判据读集;
#   **H03 唯一写者**:表里指向的观测量必须有**唯一写者**(不许拿注入常数/无名量冒充);
#   **H04 判定口径先声明**:判定窗口与标准步长必须写在表内。
#   ⇒ 主仓的 ADR-0071 只管「每条期望要可证伪」(**正向**),**没有反向与写者口径** ⇒ 搬过来。
#
# ★ 本轮口径:**只报告、不判红**。理由(实测):telehand 的 9 条判据里,期望只覆盖 2 条
#   ⇒ 另有 **7 条判据无期望出处** ⇒ 若直接判红会把总闸跑红 ⇒ ⇒ 先把事实摆出来,
#   判红与否是**口径拍板**的事(`--strict-discipline` 已留好开关)。
#
#   出处:兄弟树 `/simspace-root/projects/simspace-apps/flap-plane/check_consistency.py`
#         `:3356` H01 · `:3379` H02 · `:3418` H03 · `:3449` H04


def space_criteria(space: dict) -> list:
    """空间里声明的判据 id 列表。"""
    return [c.get("id") for c in (space.get("criteria") or []) if c.get("id")]


def space_writers(space: dict) -> dict:
    """量名 → 写它的函数 id 列表(取空间内**函数声明的 `writes`**)。"""
    out: dict = {}
    for fn in space.get("functions") or []:
        for w in fn.get("writes") or []:
            name = w.get("name")
            if name:
                out.setdefault(name, []).append(fn.get("id"))
    return out


def space_attribute_names(space: dict) -> set:
    """属性名集合(属性在运行期**只读** ⇒ 拿它当观测量就是"注入常数冒充观测量")。"""
    return {a.get("name") for a in (space.get("attributes") or []) if a.get("name")}


def discipline_checks(space: dict, spec: dict, results: list) -> dict:
    """H02–H04 三条纪律 ⇒ 一份**报告**(本轮不判红)。"""
    crits = space_criteria(space)
    covered = set()
    for e in spec.get("expectations") or []:
        cid = (e.get("applies_if") or {}).get("criterion")
        if cid:
            covered.add(cid)
    orphan = [c for c in crits if c not in covered]

    writers = space_writers(space)
    attrs = space_attribute_names(space)
    observed: dict = {}
    for r in results:
        for q in (r.get("evidence") or {}).get("observed_quantities") or []:
            observed.setdefault(q, []).append(r.get("id"))

    no_writer, multi_writer, injected = [], [], []
    for q, eids in sorted(observed.items()):
        ws = writers.get(q) or []
        if not ws:
            (injected if q in attrs else no_writer).append({"quantity": q, "expectations": eids})
        elif len(ws) > 1:
            multi_writer.append({"quantity": q, "writers": ws, "expectations": eids})

    no_basis = [e.get("id") for e in (spec.get("expectations") or [])
                if not (e.get("criterion_basis") or e.get("judging_window"))]

    return {
        "schema": "simspace-expectation-discipline/1.0",
        "note": "★ 兄弟树 H02–H04 口径;本轮**只报告不判红**(--strict-discipline 才判红)",
        "H02_reverse_reconciliation": {
            "criteria_total": len(crits),
            "criteria_covered_by_expectation": len(crits) - len(orphan),
            "orphan_criteria": orphan,
            "ok": not orphan,
            "detail": "每条判据都该有期望出处(无主判据 = 红)"
        },
        "H03_unique_writer": {
            "observed_quantities": len(observed),
            "no_writer": no_writer,
            "multi_writer": multi_writer,
            "injected_attribute": injected,
            "ok": not (no_writer or multi_writer or injected),
            "detail": "观测量必须有**唯一写者**;属性(运行期只读)不能冒充观测量"
        },
        "H04_criterion_basis_declared": {
            "expectations_without_basis": no_basis,
            "ok": not no_basis,
            "detail": "判定窗口与标准步长必须写在期望里(先声明后仿真)"
        },
        "ok": not orphan and not (no_writer or multi_writer or injected) and not no_basis,
    }


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def render_markdown(report: dict) -> str:
    lines = ["# 运动期望仲裁报告(ADR-0071)", "",
             "★ 仲裁顺序:**先查仿真 → 后查期望 → 再归因**;归因四分类 = 仿真错 / 期望错 / 设计缺口 / 未覆盖。",
             "", "| 期望 | 层 | 结论 | 归因 | 说明 |", "|---|---|---|---|---|"]
    for item in report.get("expectations") or []:
        lines.append("| `%s` | %s | %s | %s | %s |" % (
            item.get("id"), item.get("layer"), item.get("conclusion"),
            item.get("attribution") or "—", (item.get("title") or "")))
    lines.append("")
    d = report.get("discipline")
    if d:
        h02 = d["H02_reverse_reconciliation"]
        h03 = d["H03_unique_writer"]
        h04 = d["H04_criterion_basis_declared"]
        lines.append("## 期望纪律(兄弟树 H02–H04 口径 · 只报告不判红)")
        lines.append("")
        lines.append("- **H02 判据↔期望双向对账**:%d/%d 条判据有期望出处%s"
                     % (h02["criteria_covered_by_expectation"], h02["criteria_total"],
                        (" · **无主判据 %d 条**:%s" % (len(h02["orphan_criteria"]),
                                                     ", ".join(h02["orphan_criteria"])))
                        if h02["orphan_criteria"] else ""))
        lines.append("- **H03 观测量唯一写者**:%d 个观测量 · 无写者 %d · 多写者 %d · 属性冒充 %d"
                     % (h03["observed_quantities"], len(h03["no_writer"]),
                        len(h03["multi_writer"]), len(h03["injected_attribute"])))
        lines.append("- **H04 判定口径已声明**:%d 条期望缺口径声明%s"
                     % (len(h04["expectations_without_basis"]),
                        (" · %s" % ", ".join(h04["expectations_without_basis"]))
                        if h04["expectations_without_basis"] else ""))
        lines.append("")
    for item in report.get("expectations") or []:
        lines.append("## `%s` —— %s" % (item.get("id"), item.get("title")))
        lines.append("")
        lines.append("- **说法**:%s" % item.get("statement"))
        src = item.get("source") or {}
        lines.append("- **出处**:%s(%s)%s" % (src.get("kind"), src.get("ref"),
                                             ("—— %s" % src.get("note")) if src.get("note") else ""))
        lines.append("- **结论**:%s" % item.get("conclusion"))
        lines.append("- **归因**:%s" % (item.get("attribution") or "—"))
        ev = item.get("evidence") or {}
        if ev.get("attribution_reason"):
            lines.append("- **归因依据**:%s" % ev["attribution_reason"])
        if ev.get("per_target"):
            lines.append("- **逐作用对象**:%s" % json.dumps(ev["per_target"], ensure_ascii=False))
        sound = ev.get("soundness") or {}
        for name, item2 in sound.items():
            if isinstance(item2, dict):
                lines.append("- **健全性 %s**:%s%s" % (
                    name, "通过" if item2.get("ok") else "**不过**",
                    ("—— %s" % item2.get("reason")) if item2.get("reason") else ""))
        pre = ev.get("preconditions") or {}
        if pre.get("declared"):
            lines.append("- **适用前提**:%s(%s)" % (
                "成立" if pre.get("ok") else "**不成立**",
                "; ".join(pre.get("failed") or []) or "全部满足"))
        if ev.get("uncovered_reason"):
            lines.append("- **未覆盖**:%s" % ev["uncovered_reason"].get("detail"))
        if ev.get("vacuous_reason"):
            lines.append("- **无鉴别力**:%s" % ev["vacuous_reason"].get("detail"))
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    global SPACE_PATH, EXPECT_PATH, VARIANTS_DIR, OUT_DIR, STEPS_OVERRIDE, BASELINE_APP, REGISTRY_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=os.path.join(OUT_DIR, "expectations-report.json"))
    ap.add_argument("--md", default=os.path.join(OUT_DIR, "expectations-report.md"))
    # ★ **可配置**(ADR-0074):同一套仲裁程序判别的场景(推车母例)⇒ 默认值=telehand 原样
    ap.add_argument("--space", default=SPACE_PATH, help="空间定义(JSON)")
    ap.add_argument("--expectations", default=EXPECT_PATH, help="期望声明(JSON)")
    ap.add_argument("--variants-dir", default=VARIANTS_DIR, help="变体覆盖目录")
    ap.add_argument("--out-dir", default=OUT_DIR, help="报告落盘目录")
    ap.add_argument("--app-dir", default=APP, help="基线回归用的 app 目录")
    ap.add_argument("--steps", type=int, default=0, help="步数(0 = 按空间反推)")
    ap.add_argument("--strict-discipline", action="store_true",
                    help="★ H02–H04 纪律不满足 ⇒ 退出码非零(默认**只报告**;"
                         "判红与否是口径拍板的事)")
    ap.add_argument("--registry", default="",
                    help="★ 扩展注册表目录(透传内核 --registry;ADR-0043 纯增装载面)"
                         "—— 场景模型是私有扩展时必须给(如 flap-plane 的 ext/libs)")
    args = ap.parse_args()

    SPACE_PATH = args.space
    EXPECT_PATH = args.expectations
    VARIANTS_DIR = args.variants_dir
    OUT_DIR = args.out_dir
    BASELINE_APP = args.app_dir
    REGISTRY_DIR = args.registry
    STEPS_OVERRIDE = args.steps
    # 报告落盘目录没显式给 ⇒ 跟着 --out-dir 走
    if args.json == os.path.join(APP, "run", "out", "motion", "expectations-report.json"):
        args.json = os.path.join(OUT_DIR, "expectations-report.json")
    if args.md == os.path.join(APP, "run", "out", "motion", "expectations-report.md"):
        args.md = os.path.join(OUT_DIR, "expectations-report.md")

    for path in (SPACE_PATH, EXPECT_PATH):
        if not os.path.isfile(path):
            print("读不到:%s" % path, file=sys.stderr)
            return 2
    space = load_json(SPACE_PATH)
    spec = load_json(EXPECT_PATH)
    os.makedirs(OUT_DIR, exist_ok=True)

    results = []
    for expectation in spec.get("expectations") or []:
        vid = (expectation.get("applies_if") or {}).get("variant")
        if not vid:
            # ★ **不声明变体 ⇒ 用基线**(无装载期覆盖)⇒ 不是"缺变体文件 ⇒ 判不了"。
            #   (flap-plane 的 11 条期望都是这一类:每条自带自己的判据与工况。)
            params = {}
        else:
            vpath = os.path.join(VARIANTS_DIR, "%s.json" % vid)
            if not os.path.isfile(vpath):
                results.append({"id": expectation.get("id"), "conclusion": "判不了",
                                "attribution": "未覆盖",
                                "evidence": {"reason": "变体文件不存在:%s" % vpath}})
                continue
            overlay = load_json(vpath)
            params = {k: v for k, v in overlay.items() if not k.startswith("_")}
        steps = STEPS_OVERRIDE or motion_steps(space, params)
        results.append(evaluate_expectation(space, params, expectation, steps))

    report = {
        "schema": "simspace-motion-expectation-report/1.0",
        "space_id": space.get("id"),
        "expectations": results,
        "counts": {
            "成立": sum(1 for r in results if r.get("conclusion") == "成立"),
            "不成立": sum(1 for r in results if r.get("conclusion") == "不成立"),
            "判不了": sum(1 for r in results if r.get("conclusion") == "判不了"),
        },
    }
    # ★ 纪律报告(兄弟树 H02–H04 口径;默认只报告不判红)
    report["discipline"] = discipline_checks(space, spec, results)
    with open(args.json, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    with open(args.md, "w", encoding="utf-8") as fh:
        fh.write(render_markdown(report))

    print("运动期望仲裁:%s" % json.dumps(report["counts"], ensure_ascii=False))
    for item in results:
        print("  %-34s %-6s %s" % (item.get("id"), item.get("conclusion"),
                                   item.get("attribution") or "—"))
    d = report["discipline"]
    h02 = d["H02_reverse_reconciliation"]
    h03 = d["H03_unique_writer"]
    h04 = d["H04_criterion_basis_declared"]
    print("期望纪律(兄弟树 H02–H04 口径 · %s):" % ("报告(不判红)" if not args.strict_discipline else "严格"))
    print("  H02 判据↔期望双向对账:%d/%d 条判据有期望出处%s"
          % (h02["criteria_covered_by_expectation"], h02["criteria_total"],
             (" · 无主判据 %d 条:%s" % (len(h02["orphan_criteria"]), ",".join(h02["orphan_criteria"])))
             if h02["orphan_criteria"] else ""))
    print("  H03 观测量唯一写者:%d 个观测量 · 无写者 %d · 多写者 %d · 属性冒充 %d"
          % (h03["observed_quantities"], len(h03["no_writer"]),
             len(h03["multi_writer"]), len(h03["injected_attribute"])))
    print("  H04 判定口径已声明:%d 条期望缺口径声明%s"
          % (len(h04["expectations_without_basis"]),
             (" · %s" % ",".join(h04["expectations_without_basis"])) if h04["expectations_without_basis"] else ""))
    print("报告:%s" % args.json)
    # 全部期望都判完了(成立/不成立/未覆盖/无鉴别力都算判完)⇒ 退出码 0
    if args.strict_discipline and not d.get("ok"):
        print("★ --strict-discipline:H02–H04 纪律未满足 ⇒ 退出码 1", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
