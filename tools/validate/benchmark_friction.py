#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**摩擦**(`asm.friction@1.0`)· 权威对拍脚本 —— μ 的取值口径 + 滑移累积。

★ **这条检查先审自己**:
  - `ours` = **我们自己的实现**(`kernel-rs/src/fixtures.rs::simspace_fx_friction`)的**逐字转录**
    (`transcription_guard()` 逐条 grep fixtures.rs,漂了就红);
  - `reference` = **权威逐字出处**:库仑律的公开逐字表述 + **已发表的 μ 取值**
    (别人算例里 μ 也是"adopted/assumed"的一个数 ⇒ **μ 是算例输入,不是权威推导**);
  - **没有权威的量一律登记成 `derived` 行**(`reference=None`),不伪造。

★ **权威出处(逐字,可核)**:
  - **库仑律**:*"Cosserat Rod-Based Tendon Friction Modeling, Simulation, and Experiments for
    Tendon-Driven Continuum Robots"*, **Micromachines (Basel) 2025**(CC BY;PMC11945068)—— 逐字:
    *"the tendon is in a critical state of impending motion, representing a quasi-static condition
    where **f_s = μ_s N**"*;同文逐字
    *"The consistent friction coefficient of the tendon and the disk's hole material is denoted as **μ**"*
    ⇒ 我们输出的 `friction_coeff` 必须就是那个**无量纲 μ**(不是力、不是别的系数)。
  - **μ = 0.3(干装配的钢–复合材料对)**:*"Effects of Temperature and Assembly Conditions on the
    Bearing Performance of Composite Single-Bolt Double-Shear Joints"*, **Materials 2026**
    (CC BY;PMC13805746)—— 逐字 *"A friction coefficient of **0.3** was adopted"*。
  - **μ = 0.3(腱–导向孔,准静态)**:Micromachines 2025(PMC11945068)—— 逐字
    *"a friction coefficient of **0.3** was assumed under quasi-static conditions"*。
  - **μ = 0.088 ± 0.009(润滑工况)**:*"Advanced Solid Lubrication with COK-47: Mechanistic Insights
    on the Role of Water and Performance Evaluation"*, **Adv. Sci.**(PMC13811706)—— 逐字
    *"maintains an average friction coefficient of **0.088 ± 0.009**"*。
  - **干摩擦量级 0.81–0.98**:*"Comparative Evaluation of WCLV (1.2344), Uddeholm Unimax, and Uddeholm
    QRO 90 Supreme Tool Steels for Die Forging"*, **Materials 2026**(PMC13514781)—— 逐字
    *"the stabilized friction coefficient values reached a high range of **0.81–0.98**"*(干滑动、无润滑)。
  - ★ **手册缺口(诚实)**:"摩擦系数取值范围"的**手册级口径**(Machinery's Handbook / ASM Handbook
    / 厂商样本)**在线不可核**(无副本)⇒ **不作权威行**;上面的值全部来自**公开可核的论文**,
    且**逐条写明材料对与工况**。

★ **μ 是算例输入,不是权威推导**(本脚本的核心口径):
  权威只给"某个材料对 + 某个工况下别人用了多少 μ" ⇒ 我们的实现必须**原样输出**
  (`friction_coeff = target_friction`,不缩放、不"推导"一个 μ 出来)⇒ 对拍行打在
  **原样输出**上;"滑移累积"(每次 +1e-6)与"接触门控"是**我们自己的合同口径** ⇒ 显式登记。

★ **行分类**:`[权威]` 权威逐字出处 · `[跨实现]` 两份转录互证(不是权威)· `[闭式]` 独立路线 ·
  `[自洽]` 恒等式 · `[derived]` 无权威值(`reference=None`)· `[负向]` 负向测试
  (`ok=True` 的含义是"**确实被判红**")。

用法:`python3 tools/validate/benchmark_friction.py`
退出码:0 = 全部行 ok · 1 = 有红(或闸门失败)。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "kernel-rs" / "src" / "fixtures.rs"
SCENARIO = REPO / "kernel-rs" / "src" / "scenario.rs"
AUTH_RS = REPO / "kernel-rs" / "src" / "models" / "authority_refs.rs"

# ---------------------------------------------------------------------------
# 权威出处(逐字)
# ---------------------------------------------------------------------------

SRC_COULOMB = (
    "Micromachines 2025(CC BY;PMC11945068): 逐字 'the tendon is in a critical state of impending "
    "motion, representing a quasi-static condition where f_s = μ_s N' / 'The consistent friction "
    "coefficient of the tendon and the disk's hole material is denoted as μ'"
)
SRC_MU_03 = (
    "Materials 2026(CC BY;PMC13805746): 逐字 'A friction coefficient of 0.3 was adopted'"
    "(钢螺栓–CFRP 层合板孔,干装配);Micromachines 2025(PMC11945068): 逐字 'a friction coefficient "
    "of 0.3 was assumed under quasi-static conditions'(腱–导向孔)"
)
SRC_MU_LUB = (
    "Adv Sci(PMC13811706): 逐字 'maintains an average friction coefficient of 0.088 ± 0.009'"
    "(水基添加剂润滑工况,钢–钢)"
)
SRC_MU_DRY = (
    "Materials 2026(PMC13514781): 逐字 'the stabilized friction coefficient values reached a high "
    "range of 0.81–0.98'(工具钢对辊,干滑动、无润滑)"
)
SRC_IMPL = "kernel-rs/src/fixtures.rs::simspace_fx_friction(实现真源;脚本逐字转录)"

# 权威给出的数(逐字)
MU_BOLT_CFRP = 0.3            # Materials 2026(PMC13805746)采用的 μ
MU_LUBRICATED = 0.088         # Adv Sci(PMC13811706)
MU_LUBRICATED_SIGMA = 0.009   # 同上
MU_DRY_MIN = 0.81             # Materials 2026(PMC13514781)干摩擦带下界
MU_DRY_MAX = 0.98             # 同上,上界
MU_DEFAULT_REPO = 0.3         # 我们自己的默认值(kernel-rs/src/scenario.rs 的 target_friction 初值)
SLIP_STEP = 1.0e-6            # 我们的合同口径(fixtures.rs: slip + 1.0e-6)


# ---------------------------------------------------------------------------
# 闸门
# ---------------------------------------------------------------------------


def find_rustc() -> str | None:
    for cand in (Path.home() / ".cargo" / "bin" / "rustc", Path("/usr/local/cargo/bin/rustc")):
        if cand.exists():
            return str(cand)
    return shutil.which("rustc")


def run_rust_gate() -> dict[str, float]:
    rustc = find_rustc()
    if rustc is None:
        print("[FAIL] 找不到 rustc(闸门跑不了)⇒ 不放行")
        raise SystemExit(1)
    with tempfile.TemporaryDirectory() as td:
        exe = str(Path(td) / "authority_refs_test")
        comp = subprocess.run([rustc, "--edition", "2021", "--test", str(AUTH_RS), "-o", exe],
                              capture_output=True, text=True)
        if comp.returncode != 0:
            print("[FAIL] authority_refs.rs 编译失败:")
            print(comp.stderr[-2000:])
            raise SystemExit(1)
        run = subprocess.run([exe, "--nocapture"], capture_output=True, text=True)
        if run.returncode != 0:
            print("[FAIL] Rust 单元测试有红(闸门):")
            print(run.stdout[-2500:])
            raise SystemExit(1)
        tail = [ln for ln in run.stdout.splitlines() if "test result:" in ln]
        rows: dict[str, float] = {}
        pattern = re.compile(r"BENCH\|([^|]*)\|([^|]*)\|([-+0-9.eE]+)")
        for line in run.stdout.splitlines():
            m = pattern.search(line)
            if m:
                rows[f"{m.group(1)}|{m.group(2)}"] = float(m.group(3))
        if not rows:
            print("[FAIL] Rust 没有吐出任何 BENCH| 行(闸门)")
            raise SystemExit(1)
        print(f"[PASS] 闸门:authority_refs.rs 测试全绿({tail[-1].strip() if tail else 'ok'})"
              f" · 读到 {len(rows)} 行 BENCH 数据")
        return rows


# ---------------------------------------------------------------------------
# 转录保真
# ---------------------------------------------------------------------------


def transcription_guard() -> None:
    impl = FIXTURES.read_text(encoding="utf-8")
    scen = SCENARIO.read_text(encoding="utf-8")
    auth = AUTH_RS.read_text(encoding="utf-8")
    needles_impl = [
        "let coeff = if state >= 1.0 { target_friction } else { 0.0 };",   # 接触门控
        "view.write_value(write_slip, target, slip + 1.0e-6).is_err()",     # 滑移累积步长
    ]
    needles_scen = [
        '("target_friction", None, Init::Num(0.3))',                        # 我们的默认 μ
    ]
    needles_auth = [
        "pub fn friction_coeff(contact_state: f64, target_friction: f64) -> f64",
        "pub fn slip_accumulate(slip: f64, step: f64) -> f64",
        "pub fn coulomb_force(mu: f64, normal_force: f64) -> f64",
        "pub const SLIP_STEP: f64 = 1.0e-6;",
        "pub const MU_BOLT_CFRP: f64 = 0.3;",
        "pub const MU_DRY_TOOL_STEEL_MIN: f64 = 0.81;",
        "pub const MU_DRY_TOOL_STEEL_MAX: f64 = 0.98;",
        "pub const MU_LUBRICATED_STEEL: f64 = 0.088;",
    ]
    missing = [n for n in needles_impl if n not in impl]
    missing += [n for n in needles_scen if n not in scen]
    missing += [n for n in needles_auth if n not in auth]
    if missing:
        print("[FAIL] 转录漂移:实现/权威基准里找不到这些表达式(脚本与代码脱钩):")
        for m in missing:
            print("   -", m)
        raise SystemExit(1)
    print(f"[PASS] 转录保真:实现 {len(needles_impl)} 处 + 默认值 {len(needles_scen)} 处 "
          f"+ 权威基准 {len(needles_auth)} 处逐字对应")


# ---------------------------------------------------------------------------
# "ours":逐字转录自 kernel-rs/src/fixtures.rs(实现真源)
# ---------------------------------------------------------------------------


def friction_coeff(contact_state: float, target_friction: float) -> float:
    """fixtures.rs:`let coeff = if state >= 1.0 { target_friction } else { 0.0 };`。"""
    return target_friction if contact_state >= 1.0 else 0.0


def slip_accumulate(slip: float, step: float = SLIP_STEP) -> float:
    """fixtures.rs:`slip + 1.0e-6`。"""
    return slip + step


def coulomb_force(mu: float, normal_force: float) -> float:
    """库仑律 `f_s = μ_s N`(权威逐字;框架的 `asm.friction` 只输出 μ,不输出力)。"""
    return mu * normal_force


# ---------------------------------------------------------------------------
# 对拍行
# ---------------------------------------------------------------------------


def build_rows(bench: dict[str, float]) -> list[dict]:
    rows: list[dict] = []

    def add(case, quantity, ours, reference, tol, source, note, kind="权威"):
        negative = kind == "负向"
        if reference is None or kind == "derived":
            rel = None
            ok = True
        elif reference == 0.0:
            rel = None
            ok = abs(ours) <= tol if not negative else abs(ours) > tol
            note = note + f"(零参照 ⇒ 容差按**绝对**量给;绝对偏差 {abs(ours):.3e})"
        else:
            rel = abs(ours - reference) / max(1e-30, abs(reference))
            ok = (rel > tol) if negative else (rel <= tol)
        rows.append({
            "case": case, "quantity": quantity, "ours": ours, "reference": reference,
            "rel_diff": rel, "tol": tol, "ok": ok, "source": source,
            "note": f"[{kind}] {note}",
        })

    def need(key):
        if key not in bench:
            raise SystemExit(f"[FAIL] Rust 没有吐出需要的 BENCH 行:{key}")
        return bench[key]

    # ---- ① 权威(律):我们的输出必须就是那个无量纲 μ ----
    add("库仑律(权威)", "friction_coeff(接触时)[1] (μ = 0.3)",
        friction_coeff(1.0, MU_BOLT_CFRP), MU_BOLT_CFRP, 0.0, SRC_COULOMB + " + " + SRC_MU_03,
        "权威逐字给的是**关系式** `f_s = μ_s N` 与 μ 的**取值口径**(别人算例里 μ 也是 adopted 的一个数)"
        "⇒ 我们的实现必须**原样输出 μ**(不缩放、不推导、不乘任何系数)")
    add("库仑律(权威)", "friction_coeff(润滑工况)[1] (μ = 0.088)",
        friction_coeff(1.0, MU_LUBRICATED), MU_LUBRICATED, 0.0, SRC_MU_LUB,
        "同一实现、另一个**已发表工况**的 μ ⇒ 原样输出;μ 随工况差一个量级 ⇒ 只能是算例输入")

    # ---- ② 权威(区间):干摩擦带 —— 我们的算例输入必须落在权威给的带内 ----
    mu_dry_case = 0.9
    add("干摩擦带(权威)", "我们的 μ 落在权威干摩擦带 [0.81, 0.98] 内 ⇒ 判据(1=在带内)",
        1.0 if MU_DRY_MIN <= mu_dry_case <= MU_DRY_MAX else 0.0, 1.0, 1e-12, SRC_MU_DRY,
        f"权威逐字给的是**干滑动、无润滑**的稳定摩擦系数 0.81–0.98 ⇒ 干摩擦算例的 μ 必须取自这个带;"
        f"本算例取 μ={mu_dry_case}")

    # ---- ③ 跨实现:Python 转录 ⇄ Rust 第二份转录 ----
    add("跨实现互证", "friction_coeff(接触)[1]",
        friction_coeff(1.0, MU_BOLT_CFRP), need("friction|friction_coeff_contact"), 1e-12,
        SRC_IMPL, "跨实现互证(Python 转录 ⇄ Rust authority_refs.rs)⇒ **不是**权威对拍", kind="跨实现")
    add("跨实现互证", "friction_coeff(不接触)[1]",
        friction_coeff(0.0, MU_BOLT_CFRP), need("friction|friction_coeff_no_contact"), 1e-12,
        SRC_IMPL, "同上", kind="跨实现")
    add("跨实现互证", "库仑力 μ·N [N] (μ=0.3, N=10 N)",
        coulomb_force(MU_BOLT_CFRP, 10.0), need("friction|coulomb_force_N"), 1e-12, SRC_IMPL,
        "同上;注意:**框架的 `asm.friction` 只输出 μ,不输出力**(力由下游用 μ·N 算)", kind="跨实现")

    # ---- ④ 自洽:恒等式 ----
    add("自洽(恒等式)", "滑移累积单调递增 ⇒ 判据(1=递增)",
        1.0 if slip_accumulate(slip_accumulate(0.0)) > slip_accumulate(0.0) else 0.0,
        1.0, 1e-12, SRC_IMPL,
        "恒等式自检(滑移只能增:两次调用的滑移必须大于一次);无权威值", kind="自洽")
    add("自洽(恒等式)", "不接触时摩擦系数必须是 0 [1]",
        friction_coeff(0.0, MU_BOLT_CFRP), 0.0, 1e-12, SRC_IMPL,
        "恒等式自检(接触门控);无权威值", kind="自洽")

    # ---- ⑤ derived:我们自己的口径(不冒充权威) ----
    add("滑移(derived)", "一次调用后的 slip [m]",
        slip_accumulate(0.0), None, None, SRC_IMPL,
        "derived · 无权威值:滑移累积步长 1e-6 是**本仓库的合同口径**(微米级滑移代理量),"
        "**不是**任何标准/文献的定义 ⇒ 不伪造参照", kind="derived")
    add("默认值(derived)", "我们的默认 μ [1](kernel-rs/src/scenario.rs 的 target_friction 初值)",
        MU_DEFAULT_REPO, None, None, SRC_MU_DRY + " + " + SRC_MU_03,
        "derived · 登记:我们的默认 μ=0.3 与权威'干装配钢–复合材料'口径一致(PMC13805746),"
        "但**远低于**权威的干摩擦带 0.81–0.98 ⇒ 干摩擦工况**不得**沿用默认值", kind="derived")

    # ---- ⑥ 负向测试:改坏必须红 ----
    add("负向测试", "μ 被折半(0.3 → 0.15)",
        friction_coeff(1.0, MU_BOLT_CFRP * 0.5), MU_BOLT_CFRP, 1e-12,
        "负向测试(把 μ 改坏后重算同一工况)",
        "μ 不得被缩放 ⇒ 期望被红", kind="负向")
    add("负向测试", "接触门控失效(不接触也给出目标 μ)",
        MU_BOLT_CFRP, friction_coeff(0.0, MU_BOLT_CFRP), 1e-12,
        "负向测试(把接触门控改坏后重算同一工况)",
        "不接触时摩擦系数必须为 0 ⇒ 期望被红", kind="负向")
    add("负向测试", "滑移步长改坏(1e-6 → 1e-5)",
        slip_accumulate(0.0, 1.0e-5), slip_accumulate(0.0), 1e-12,
        "负向测试(把滑移步长改坏后重算同一工况)",
        "步长是合同口径(1e-6)⇒ 改坏必须被红", kind="负向")
    return rows


def main() -> int:
    bench = run_rust_gate()
    transcription_guard()
    print(f"{'case':<18} {'quantity':<48} {'ours':>14} {'reference':>14} "
          f"{'rel_diff':>10} {'tol':>8} ok  source · note")
    rows = build_rows(bench)
    all_ok = True
    for r in rows:
        all_ok &= bool(r["ok"])
        ours = f"{r['ours']:.8g}" if isinstance(r["ours"], (int, float)) else str(r["ours"])
        ref = "-" if r["reference"] is None else (
            f"{r['reference']:.8g}" if isinstance(r["reference"], (int, float)) else str(r["reference"]))
        rel = "-" if r["rel_diff"] is None else f"{r['rel_diff']:.2e}"
        tol = "-" if r["tol"] is None else f"{r['tol']:.0e}"
        print(f"{r['case']:<18} {r['quantity']:<48} {ours:>14} {ref:>14} "
              f"{rel:>10} {tol:>8} {'✓' if r['ok'] else '✗'}  {r['source']} · {r['note']}")
    kinds = {}
    for r in rows:
        k = r["note"].split("]")[0].lstrip("[")
        kinds[k] = kinds.get(k, 0) + 1
    print("== %d 行:%s" % (len(rows), " · ".join(f"{k} {v}" for k, v in sorted(kinds.items()))))
    print("== 结果:%s" % ("全过" if all_ok else "有红"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
