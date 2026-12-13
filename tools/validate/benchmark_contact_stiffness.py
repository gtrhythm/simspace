#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""接触刚度 k=F/δ(T1 闭式)· 权威对拍脚本(task-45 · P1 缺口原语)。

★ **这条检查先审自己**:每一行输出里 `ours` 用的是**我们实现的公式**
  (逐字转录自 `kernel-rs/src/models/contact_stiffness.rs` + 其复用的
  `kernel-rs/src/hertz.rs`),`reference` 只放**权威给出的值**:
    - Ciulli et al. 2019(*Lubricants* 7(4)29,DOI 10.3390/lubricants7040029,
      访问 2026-12-04,HTTP 200)给出 66 µm / 73 MPa —— 只此两个数字是权威;
    - `p_max/(F/A) = 4/π` 是接触面积口径(A = 2b·L)的自洽恒等式(解析真值,
      hertz.rs 已有同类断言),权威 = 解析值 4/π,不是文献数字;
    - δ(法向接近量)与 k(接触刚度)**没有权威值** ⇒ 输出为 **derived 行**
      (reference=None,不伪造参照),只在自洽口径下互检。

★ **回代口径(诚实)**:Ciulli 论文不公布材料弹性常数 ⇒ 66 µm/73 MPa 对应的 E'
  只能由其自身数字反推(6.13820717e10 Pa;hertz.rs 单元测试同值)。
  "宽度/压力"两行因此是**回代检验**(我们的公式喂回权威数字 ⇒ 出权威数字),
  脚本在 note 里逐行标明,不冒充"独立对拍"。

★ 实现正确性闸门:跑本脚本前先用 `rustc --test` 编译并运行 Rust 单元测试
  (5 条:权威回代 ×2 · 自洽 · 线性口径 · 退化判不可),失败 ⇒ 本脚本直接红。

用法:`python3 tools/validate/benchmark_contact_stiffness.py`
退出码 0 = 全部行 ok。
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RS = REPO / "kernel-rs" / "src" / "models" / "contact_stiffness.rs"

# ---------------------------------------------------------------------------
# 第 0 步:实现正确性闸门 —— 我们的 Rust 实现(含权威回代测试)必须先全绿
# ---------------------------------------------------------------------------

def run_rust_tests() -> None:
    rustc = None
    for cand in (
        Path.home() / ".cargo" / "bin" / "rustc",
        Path("/usr/local/cargo/bin/rustc"),
    ):
        if cand.exists():
            rustc = str(cand)
            break
    if rustc is None:
        import shutil
        rustc = shutil.which("rustc")
    if rustc is None:
        print("[FAIL] 找不到 rustc(实现闸门跑不了)⇒ 不放行")
        raise SystemExit(1)
    with tempfile.TemporaryDirectory() as td:
        exe = str(Path(td) / "contact_stiffness_test")
        compile_ = subprocess.run(
            [rustc, "--edition", "2021", "--test", str(RS), "-o", exe],
            capture_output=True, text=True,
        )
        if compile_.returncode != 0:
            print("[FAIL] contact_stiffness.rs 编译失败:")
            print(compile_.stderr[-2000:])
            raise SystemExit(1)
        run = subprocess.run([exe], capture_output=True, text=True)
        tail = run.stdout.strip().splitlines()[-1:] or ["(no output)"]
        if run.returncode != 0:
            print("[FAIL] Rust 单元测试有红:")
            print(run.stdout[-2000:], run.stderr[-1000:])
            raise SystemExit(1)
        print(f"[PASS] 实现闸门:rustc --test 通过({tail[0]})")

# ---------------------------------------------------------------------------
# "ours":逐字转录自 kernel-rs/src/models/contact_stiffness.rs(+ hertz.rs 复用)
# 口径:1/R'=1/R1+1/R2(外切) · b=sqrt(4F R'/(πE'L)) · A=2bL · p_max=2F/(πbL)
#       δ=b²/(2R')=2F/(πE'L) · k=F/δ=πE'L/2
# ---------------------------------------------------------------------------

PI = math.pi

def relative_radius(r1: float, r2: float) -> float:
    """hertz.rs::relative_radius(外切口径;∞ ⇒ 平面)。"""
    c2 = 0.0 if r2 == math.inf else 1.0 / r2
    return 1.0 / (1.0 / r1 + c2)

def contact_half_width(f_n: float, length: float, r_prime: float, e_prime: float) -> float:
    """hertz.rs::contact_half_width。"""
    return math.sqrt(4.0 * f_n * r_prime / (PI * length * e_prime))

def max_pressure(f_n: float, b: float, length: float) -> float:
    """hertz.rs::max_pressure。"""
    return 2.0 * f_n / (PI * b * length)

def contact_stiffness(f_n: float, length: float, r_prime: float, e_prime: float):
    """contact_stiffness.rs::contact_stiffness(δ 局部压平口径;k=F/δ)。"""
    if not (f_n > 0 and length > 0 and e_prime > 0 and r_prime > 0):
        raise ValueError("退化/非物理输入 ⇒ 不可判(Rust 侧同纪律:Err 不编数)")
    b = contact_half_width(f_n, length, r_prime, e_prime)
    delta = b * b / (2.0 * r_prime)
    return b, 2.0 * b * length, max_pressure(f_n, b, length), delta, f_n / delta

# ---------------------------------------------------------------------------
# 对拍行
# ---------------------------------------------------------------------------

def rows():
    out = []
    # ---- 权威算例:Ciulli et al. 2019(R=14 mm · L=8 mm · F=30 N ⇒ 66 µm / 73 MPa)----
    F, L, R1 = 30.0, 0.008, 0.014
    E_REV = 6.13820717e10  # E' 反推自权威自身数字(论文未公布弹性常数)⇒ 回代口径
    Rp = relative_radius(R1, math.inf)
    b, area, p_max, delta, k = contact_stiffness(F, L, Rp, E_REV)

    def add(case, quantity, ours, reference, tol, source, note, ok=None):
        if reference is None or isinstance(reference, str):
            rel = None
            ok = True if ok is None else ok  # derived 行:无参照,只登记
        else:
            rel = abs(ours - reference) / abs(reference)
            ok = rel <= tol if ok is None else ok
        out.append({
            "case": case, "quantity": quantity,
            "ours": ours, "reference": reference,
            "rel_diff": rel, "tol": tol, "ok": ok,
            "source": source, "note": note,
        })

    ciu = ("Ciulli et al. 2019, Lubricants 7(4)29, DOI 10.3390/lubricants7040029 "
           "(访问 2026-12-04)")
    add("Ciulli2019 cam/disc", "contact_width_2b [m]",
        2.0 * b, 66e-6, 1e-9, ciu,
        "回代口径:E' 反推自权威自身数字(6.13820717e10 Pa)⇒ 验公式回代,非独立对拍")
    add("Ciulli2019 cam/disc", "p_max [Pa]",
        p_max, 73e6, 2e-2, ciu,
        "权威取整到 2 位有效数字(73 MPa)⇒ 容差按取整级给(2%);回代精确值 72.343156 MPa")
    add("Ciulli2019 cam/disc", "p_max/(F/A) [-]",
        p_max / (F / area), 4.0 / PI, 1e-12,
        "解析恒等式(A=2b·L ⇒ p_max/p_mean=4/π;hertz.rs 同口径断言)",
        "自洽(解析真值),不是文献数字")

    # ---- derived 行:δ 与 k 无权威值 ⇒ 只登记,不伪造参照 ----
    derived_note = ("derived · 无权威值(Johnson《Contact Mechanics》§5.3 线接触法向接近量,"
                    "所用版本式号未核 ⇒ 出处待核;远场对数项依赖位移参考架,不在本口径)")
    add("Ciulli2019 cam/disc", "approach_delta [m] (derived)",
        delta, None, None, "kernel-rs/src/models/contact_stiffness.rs(推导 §2)", derived_note)
    add("Ciulli2019 cam/disc", "stiffness_k [N/m] (derived)",
        k, None, None, "kernel-rs/src/models/contact_stiffness.rs(推导 §2)", derived_note)
    # 自洽(闭式 vs 定义):k == πE'L/2 == F/δ —— 参照是另一条闭式,不是权威
    add("Ciulli2019 cam/disc", "k_closed_form_vs_F_over_delta [-]",
        math.pi * E_REV * L / 2.0, k, 1e-12,
        "自洽闭式(πE'L/2 vs F/δ)", "两条 T1 路必须一个数;无权威值,derived")
    # 钢-钢工程口径(hertz.rs Kang2023 同参数)的 k,derived 行
    E_STEEL = 1.15384615e11  # 钢-钢 210 GPa/ν=0.30(hertz.rs::reduced_modulus 同值)
    add("steel-steel 210GPa ν=.30 L=20mm", "stiffness_k [N/m] (derived)",
        math.pi * E_STEEL * 0.020 / 2.0, None, None,
        "kernel-rs/src/models/contact_stiffness.rs(闭式 πE'L/2)", derived_note)
    return out

# ---------------------------------------------------------------------------
# 转录保真:脚本里的公式必须真的来自 rs 文件(防"自己跟自己比"漂移)
# ---------------------------------------------------------------------------

def transcription_guard() -> None:
    own = RS.read_text(encoding="utf-8")
    hertz = (REPO / "kernel-rs" / "src" / "hertz.rs").read_text(encoding="utf-8")
    # (表达式, 所在文件)——δ/k 两式必须在本文件;b/A/p_max 允许在复用的 hertz.rs
    needles = [
        ("b * b / (2.0 * r_prime)", own),                                            # δ = b²/(2R')
        ("std::f64::consts::PI * e_prime * length / 2.0", own),                      # k = πE'L/2
        ("4.0 * f_n * r_prime / (std::f64::consts::PI * length * e_prime)", hertz),  # b(复用)
        ("2.0 * f_n / (std::f64::consts::PI * b * length)", hertz),                  # p_max(复用)
        ("2.0 * b * length", hertz),                                                 # A = 2b·L(复用)
        ("use crate::hertz::{contact_half_width, max_pressure, relative_radius};", own),  # 单一真源复用
    ]
    missing = [n for n, t in needles if n not in t]
    if missing:
        print("[FAIL] 转录漂移:rs 文件里找不到这些表达式(脚本与实现脱钩):")
        for m in missing:
            print("   -", m)
        raise SystemExit(1)
    print("[PASS] 转录保真:脚本公式与 rs 实现 6 处核心表达式逐字对应(δ/k 在本文件,b/A/p_max 在复用的 hertz.rs)")

def main() -> int:
    run_rust_tests()
    transcription_guard()
    print(f"{'case':<28} {'quantity':<34} {'ours':>14} {'reference':>14} "
          f"{'rel_diff':>10} {'tol':>8} ok  source/note")
    all_ok = True
    for r in rows():
        all_ok &= bool(r["ok"])
        ours = f"{r['ours']:.6g}" if isinstance(r["ours"], (int, float)) else str(r["ours"])
        ref = "-" if r["reference"] is None else (
            f"{r['reference']:.6g}" if isinstance(r["reference"], (int, float)) else str(r["reference"]))
        rel = "-" if r["rel_diff"] is None else f"{r['rel_diff']:.2e}"
        tol = "-" if r["tol"] is None else f"{r['tol']:.0e}"
        print(f"{r['case']:<28} {r['quantity']:<34} {ours:>14} {ref:>14} "
              f"{rel:>10} {tol:>8} {'✓' if r['ok'] else '✗'}  {r['source']} · {r['note']}")
    n = len(rows())
    print(f"== {sum(1 for r in rows() if r['ok'])}/{n} ok · "
          f"权威行 3(2 回代 + 1 解析自洽)· derived 行 4(无权威值,显式登记)")
    return 0 if all_ok else 1

if __name__ == "__main__":
    sys.exit(main())
