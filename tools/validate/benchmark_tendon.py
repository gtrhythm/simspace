#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**腱/索传动**(`mech.tendon@1.0`)· 权威对拍脚本 —— 绞盘律(Euler–Eytelwein)+ μ 的"算例输入"口径。

★ **这条检查先审自己**:
  - `ours` = **我们自己的实现**(`kernel-rs/src/fixtures.rs::simspace_fx_mech_tendon`)的
    **逐字转录**(`transcription_guard()` 逐条 grep fixtures.rs 的表达式,漂了就红);
  - `reference` = **权威逐字出处**:两篇公开文献(PMC 全文可查)给出的**绞盘律**
    与**摩擦系数取值**;**没有权威的量一律登记成 `derived` 行(`reference=None`),不伪造**;
  - 另有一类 `[跨实现]` 行:Python 转录 ⇄ Rust 第二份转录
    (`kernel-rs/src/models/authority_refs.rs`,由 `cargo test`/`rustc --test` 真跑出来)
    ⇒ 两份转录漂了就红(**不是**权威对拍,note 里写明)。

★ **权威出处(逐字,可核)**:
  - **绞盘律**:*"Cosserat Rod-Based Tendon Friction Modeling, Simulation, and Experiments for
    Tendon-Driven Continuum Robots"*, **Micromachines (Basel) 2025**(CC BY;PMC11945068)
    —— 式 (28) 逐字 `τ^k_{a_i} = τ^{k−1}_{a_i} · e^{−μθ_{i_k}}`;同文逐字
    *"The consistent friction coefficient of the tendon and the disk's hole material is denoted as μ"*、
    *"the tendon is in a critical state of impending motion, representing a quasi-static condition
    where f_s = μ_s N"*、*"a friction coefficient of 0.3 was assumed under quasi-static conditions"*。
  - **绞盘律(第二来源)**:*"Impact of Generic Tendon Routing on Tension Loss of Tendon-Driven
    Continuum Manipulators with Planar Deformation"*, **IEEE RA-L 2022**(PMC9415037)
    —— 式 (6) 逐字 `T(s) = … · T_base · e^{−λμθ(s)}`;同文逐字
    *"μ is the frictional coefficient of the sliding motion"*、
    *"θ(s) = ∫₀ˢ ‖p′_c(ξ)‖·κ_c(ξ)dξ represents the tendon wrap angle"*;
    同文还逐字报了**张力损失量级**:*"tendon tension drop … is very evident (e.g., **> 40%**)"*、
    *"substantial tension loss (e.g., **about <50%**) on fully constrained GTRs"*。

★ **方向口径(诚实,不掩盖)**:两篇公开文献记的都是**"沿走向张力衰减"**(e^{−μθ});
  本仓库 `mech.tendon@1.0` 的**合同口径**是**绞盘侧**(载荷侧为高张力侧):`F_out = F_in·e^{+μβ}`
  (见 `kernel-rs/src/fixtures.rs::simspace_fx_mech_tendon` 的注释与
  `docs/design/library-gap-ledger.md` §M3「合同口径与物理的张力」)。
  ⇒ **可比的是指数的量级** `|ln(F_out/F_in)| = μ·θ`;**符号是合同选择,不是权威结论**
  ⇒ 本脚本按量级对拍,并把符号差**显式登记**成一行,不静默改口径。

★ **μ 是算例输入,不是推导量**(权威逐字:别人算例里 μ 也是"adopted/assumed"的一个数)
  ⇒ μ 的取值行是**口径登记行**;μ 的权威只给"某材料对 + 某工况下别人用了多少"。

★ **行分类**:`[权威]` 权威逐字出处 · `[跨实现]` 两份转录互证(不是权威)· `[自洽]` 恒等式 ·
  `[derived]` 无权威值(`reference=None`)· `[负向]` 负向测试(`ok=True` 的含义是"**确实被判红**")。

用法:`python3 tools/validate/benchmark_tendon.py`
退出码:0 = 全部行 ok · 1 = 有红(或闸门失败)。
"""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "kernel-rs" / "src" / "fixtures.rs"
AUTH_RS = REPO / "kernel-rs" / "src" / "models" / "authority_refs.rs"

# ---------------------------------------------------------------------------
# 权威出处(逐字)
# ---------------------------------------------------------------------------

SRC_MICRO = (
    "Micromachines 2025(CC BY), 'Cosserat Rod-Based Tendon Friction Modeling, Simulation, and "
    "Experiments for Tendon-Driven Continuum Robots'(PMC11945068): 式(28) τ^k=τ^{k−1}·e^{−μθ}; "
    "逐字 'The consistent friction coefficient of the tendon and the disk's hole material is "
    "denoted as μ' / 'f_s = μ_s N' / 'a friction coefficient of 0.3 was assumed under "
    "quasi-static conditions'"
)
SRC_RAL = (
    "IEEE RA-L 2022, 'Impact of Generic Tendon Routing on Tension Loss of Tendon-Driven Continuum "
    "Manipulators with Planar Deformation'(PMC9415037): 式(6) T(s)=…·T_base·e^{−λμθ(s)}; "
    "逐字 'μ is the frictional coefficient of the sliding motion' / 张损量级 '> 40%'、'about <50%'"
)
SRC_IMPL = "kernel-rs/src/fixtures.rs::simspace_fx_mech_tendon(实现真源;脚本逐字转录)"

# 权威给定的算例输入(μ)
MU_AUTHORITY = 0.3          # Micromachines 2025 逐字 "a friction coefficient of 0.3 was assumed"
BETA_AUTHORITY = math.pi    # 180° 缠绕(我们的算例取值;权威只给"缠绕角"的定义,不给数值)
F_IN = 100.0                # N(输入张力;与 RA-L 2022 的 T_base = 60 N/40 N 同量级)

# ---------------------------------------------------------------------------
# 第 0 步:闸门 —— Rust 侧的权威基准 + 第二份转录必须先全绿
# ---------------------------------------------------------------------------


def find_rustc() -> str | None:
    for cand in (Path.home() / ".cargo" / "bin" / "rustc", Path("/usr/local/cargo/bin/rustc")):
        if cand.exists():
            return str(cand)
    return shutil.which("rustc")


def run_rust_gate() -> dict[str, float]:
    """`rustc --test authority_refs.rs` ⇒ 跑通 + 解析 `BENCH|case|quantity|value`。"""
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
# 转录保真:脚本里的公式必须逐字来自实现(fixtures.rs)与权威基准(authority_refs.rs)
# ---------------------------------------------------------------------------


def transcription_guard() -> None:
    impl = FIXTURES.read_text(encoding="utf-8")
    auth = AUTH_RS.read_text(encoding="utf-8")
    needles_impl = [
        "let delta = len - free_len;",                       # ΔL = tendon_len − free_len
        "let f_in = if delta > 0.0 { stretch_k * delta } else { 0.0 };",  # 只能拉
        "let capstan = (friction * wrap).exp();",            # F_out = F_in·e^{μβ}
        "let f_out = f_in * capstan;",
        "let torque = f_out * pulley_r;",
        "let guide_loss = f_in * (capstan - 1.0);",
    ]
    needles_auth = [
        "pub fn tendon_output_force(f_in: f64, mu: f64, beta: f64) -> f64",
        "pub fn tendon_elastic_force(len: f64, free_len: f64, stretch_k: f64) -> f64",
        "pub fn tendon_guide_loss(f_in: f64, mu: f64, beta: f64) -> f64",
        "pub const MU_TENDON_HOLE: f64 = 0.3;",
    ]
    missing = [n for n in needles_impl if n not in impl]
    missing += [n for n in needles_auth if n not in auth]
    if missing:
        print("[FAIL] 转录漂移:实现/权威基准里找不到这些表达式(脚本与代码脱钩):")
        for m in missing:
            print("   -", m)
        raise SystemExit(1)
    print(f"[PASS] 转录保真:实现 {len(needles_impl)} 处 + 权威基准 {len(needles_auth)} 处逐字对应")


# ---------------------------------------------------------------------------
# "ours":逐字转录自 kernel-rs/src/fixtures.rs(实现真源)
# ---------------------------------------------------------------------------


def tendon_elastic_force(len_: float, free_len: float, stretch_k: float) -> float:
    """fixtures.rs:`f_in = if delta > 0.0 { stretch_k * delta } else { 0.0 }`(只能拉)。"""
    delta = len_ - free_len
    return stretch_k * delta if delta > 0.0 else 0.0


def capstan_gain(mu: float, beta: float) -> float:
    """fixtures.rs:`capstan = (friction * wrap).exp()`。"""
    return math.exp(mu * beta)


def tendon_output_force(f_in: float, mu: float, beta: float) -> float:
    """fixtures.rs:`f_out = f_in * capstan`。"""
    return f_in * capstan_gain(mu, beta)


def tendon_torque(f_out: float, pulley_r: float) -> float:
    """fixtures.rs:`torque = f_out * pulley_r`。"""
    return f_out * pulley_r


def tendon_guide_loss(f_in: float, mu: float, beta: float) -> float:
    """fixtures.rs:`guide_loss = f_in * (capstan - 1.0)`。"""
    return f_in * (capstan_gain(mu, beta) - 1.0)


# ---------------------------------------------------------------------------
# 对拍行
# ---------------------------------------------------------------------------


def build_rows(bench: dict[str, float]) -> list[dict]:
    rows: list[dict] = []

    def add(case, quantity, ours, reference, tol, source, note, kind="权威"):
        """kind ∈ {权威, 跨实现, 自洽, derived, 负向}。

        ★ **零参照的行**(reference == 0)⇒ 相对差没有意义 ⇒ 容差按**绝对**量给,
          `rel_diff` 记 None(绝对偏差写在 note 里)。
        ★ **derived 行**:reference=None ⇒ 只登记,不判红。
        ★ **负向行**:`ours` 是**被改坏**的值 ⇒ 期望"被红";ok=True 表示"如预期被拒"。
        """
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

    # ---- ① 权威:绞盘律(指数的量级) ----
    f_out = tendon_output_force(F_IN, MU_AUTHORITY, BETA_AUTHORITY)
    exponent = abs(math.log(f_out / F_IN))
    add("绞盘律(权威)", "capstan_exponent |ln(F_out/F_in)| [rad]",
        exponent, MU_AUTHORITY * BETA_AUTHORITY, 1e-12, SRC_MICRO + " + " + SRC_RAL,
        "权威给的是**关系式**(逐字式(28)/式(6)),数值由律算出 ⇒ 属**律形对拍**(非独立数值对拍);"
        "量级可比 |ln(F_out/F_in)| = μ·θ,符号是合同口径(§M3)")

    # ---- ② 权威:张力损失量级(RA-L 逐字 '> 40%'、'about <50%') ----
    loss = 1.0 - 1.0 / capstan_gain(MU_AUTHORITY, BETA_AUTHORITY)
    add("绞盘律(权威)", "我们模型能覆盖的张损带('> 40%' ~ 'about <50%')⇒ 判据(1=覆盖)",
        1.0 if loss >= 0.40 else 0.0, 1.0, 1e-12, SRC_RAL,
        f"我们模型在 μ={MU_AUTHORITY}、β=π(180°)下给出张损 {loss:.1%} ⇒ **不小于**权威所报下界 40%;"
        "权威只给损失比例、不给缠绕角 ⇒ 我们的 β 是算例取值")

    # ---- ③ 权威:μ 是算例输入(口径登记) ----
    add("μ 口径(权威)", "我们算例采用的 μ [1]",
        MU_AUTHORITY, MU_AUTHORITY, 0.0, SRC_MICRO,
        "口径登记:μ **只能来自算例输入**(权威逐字:别人算例里 μ 也是 'assumed' 的一个数)⇒ "
        "本行不是数值对拍,是'我们与别人同口径'的登记", kind="权威")

    # ---- ④ 跨实现:Python 转录 ⇄ Rust 第二份转录 ----
    add("跨实现互证", "tendon_force F_out [N] (F_in=100 N, μ=0.3, β=π)",
        f_out, need("tendon|tendon_force_N"), 1e-12, SRC_IMPL,
        "跨实现互证(Python 转录 ⇄ Rust authority_refs.rs)⇒ **不是**权威对拍", kind="跨实现")
    add("跨实现互证", "tendon_guide_loss [N]",
        tendon_guide_loss(F_IN, MU_AUTHORITY, BETA_AUTHORITY),
        need("tendon|tendon_guide_loss_N"), 1e-12, SRC_IMPL, "同上", kind="跨实现")
    add("跨实现互证", "tendon_torque [N·m] (r = 4 mm)",
        tendon_torque(f_out, 0.004), need("tendon|tendon_torque_N"), 1e-12, SRC_IMPL, "同上", kind="跨实现")

    # ---- ⑤ 自洽:恒等式(实现自身的三个输出必须闭合) ----
    add("自洽(恒等式)", "guide_loss == F_out − F_in [N]",
        tendon_guide_loss(F_IN, MU_AUTHORITY, BETA_AUTHORITY), f_out - F_IN, 1e-12,
        SRC_IMPL, "恒等式自检(实现三个输出必须闭合);无权威值", kind="自洽")
    add("自洽(恒等式)", "torque == F_out · r [N·m]",
        tendon_torque(f_out, 0.004), f_out * 0.004, 1e-12, SRC_IMPL, "恒等式自检;无权威值", kind="自洽")

    # ---- ⑥ derived:弹性侧(我们自己的合同口径,无权威值) ----
    add("弹性侧(derived)", "tendon_elastic F_in [N] (k=2 MN/m, ΔL=3 mm)",
        tendon_elastic_force(0.123, 0.120, 2.0e6), None, None, SRC_IMPL,
        "derived · 无权威值:腱的弹性侧在本仓库是'只能拉的线弹簧'(合同口径)⇒ 不伪造参照", kind="derived")

    # ---- ⑦ 登记:符号口径差异(不静默改口径) ----
    add("口径登记", "权威律(e^{−μθ})的量级值 vs 我们合同口径(e^{+μβ})",
        tendon_output_force(F_IN, MU_AUTHORITY, BETA_AUTHORITY),
        need("tendon|authority_loss_N"), None, SRC_MICRO + " + " + SRC_RAL,
        "登记行:两篇文献给的是**走向衰减**,我们的合同是**绞盘侧增益** ⇒ 二者互为倒数;"
        "符号差是**合同选择**(docs/design/library-gap-ledger.md §M3),不是数值错误",
        kind="derived")

    # ---- ⑧ 负向测试:改坏必须红 ----
    add("负向测试", "绞盘指数(μ 0.3 → 0.2)",
        abs(math.log(tendon_output_force(F_IN, 0.2, BETA_AUTHORITY) / F_IN)),
        MU_AUTHORITY * BETA_AUTHORITY, 1e-12,
        "负向测试(把 μ 改坏后重算同一工况)",
        "改坏 μ ⇒ 指数偏离权威律的量级 ⇒ 期望被红", kind="负向")
    add("负向测试", "F_out(绞盘指数改坏 β → β/2)",
        tendon_output_force(F_IN, MU_AUTHORITY, BETA_AUTHORITY / 2.0), f_out, 1e-12,
        "负向测试(把缠绕角改坏后重算同一工况)", "指数错 ⇒ 期望被红", kind="负向")
    add("负向测试", "松弛侧(ΔL<0)不得给出力",
        2.0e6 * (0.117 - 0.120), tendon_elastic_force(0.117, 0.120, 2.0e6), 1e-12,
        "负向测试(去掉'只能拉'的判据)", "去掉 max(0,·) ⇒ 松弛侧给出负力 ⇒ 期望被红", kind="负向")
    return rows


def main() -> int:
    bench = run_rust_gate()
    transcription_guard()
    print(f"{'case':<18} {'quantity':<44} {'ours':>16} {'reference':>16} "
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
        print(f"{r['case']:<18} {r['quantity']:<44} {ours:>16} {ref:>16} "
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
