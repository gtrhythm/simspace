#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**弹簧**(`mech.spring@1.0`)+ **预紧**(`asm.preload@1.0`)· 权威对拍脚本 —— 刚度链。

★ **这条检查先审自己**:
  - `ours` = **我们自己的实现**(`kernel-rs/src/fixtures.rs::simspace_fx_mech_spring` /
    `simspace_fx_preload`)的**逐字转录**(`transcription_guard()` 逐条 grep fixtures.rs,漂了就红);
  - `reference` = **权威逐字出处**:
    ① **Hooke 定律的定义式 + 一个公开实测算例**(Beilstein J. Nanotechnol. 2015,CC BY? OA,
       PMC4311649 / DOI 10.3762/bjnano.6.2);
    ② **公差带的标准做法**(ISO 286-1:2010 的标准公差 IT 表;本仓库的转录在
       `tools/validate/fit_chain.py::IT_TABLE`);
  - ★ **不把"我们自己定义的公式"写成权威**:预紧链的公式
    (`F = k·(名义间隙 + 就位微移)`)**是本仓库的合同口径** ⇒ 显式登记成 `derived` 行
    (`reference=None`),不冒充权威。

★ **权威出处(逐字,可核)**:
  - **Hooke 定律 + 实测算例**:*"The capillary adhesion technique: a versatile method for
    determining the liquid adhesion force and sample stiffness"*, **Beilstein J. Nanotechnol.
    2015**, 6:25671147(DOI 10.3762/bjnano.6.2;PMC4311649)—— 逐字:
    *"**Assuming Hooke's law**, its spring constant is [5]"*、
    *"the average value for the water adhesion force of the cantilever tip of
    **(11.8 ± 0.4 ± 0.3) µN** and a spring constant of **(0.195 ± 0.002 ± 0.011) N/m**"*、
    *"This is in agreement with the spring constant of **0.18 N/m** given by the manufacturer"*、
    *"The linear part of the F-z curve corresponds to the linear deformation of the system"*。
    ⇒ **回代口径**(k 与 F 同出权威,伸长量 Δy = F/k 由权威自身数字反推)⇒ 验的是"公式回代",
    **不是**独立对拍 ⇒ note 里写明。
  - **Hooke 律形(独立第二来源)**:*"The effect of constitutive representations and structural
    constituents of ligaments on knee joint mechanics"*, **Sci. Rep. 2018**(PMC5797142)—— 逐字:
    *"**Hooke's law** represents the relation between stresses (or forces) and strains
    (or elongations)"*。
  - **公差带的标准做法**:**ISO 286-1:2010**《Geometrical product specifications (GPS) —
    Part 1: Linear size specification — Tolerances and general tolerances》**标准公差 IT 表**
    (名义尺寸段 `>10 up to 18 mm` ⇒ `IT7 = 18 µm`;12 mm 落在该段,10 mm 落在 `>6 up to 10` 段 ⇒ IT7 = 15 µm);★ **条款号/表号未核** ⇒ 只按**表值**引用。
    独立旁证(逐字):*"Online measurement method for dimensions of disk parts based on machine
    vision"*, **PLOS ONE 2024**(PMC11271902)—— *"measurement accuracy of the method can meet the
    requirements for level **IT7** tolerance of hole and shaft dimensions in
    **GB/T 1800.1–2020 (eqv ISO 286–1: 2010)**"*。
  - ★ **手册缺口(诚实)**:弹簧刚度本身的**公差带**(如 EN 13906 系列)与厂商手册
    在线**不可核**(无副本)⇒ **不作权威行**,只登记为缺口。

★ **行分类**:`[权威]` 权威逐字出处 · `[跨实现]` 两份转录互证(不是权威)· `[闭式]` 独立路线 ·
  `[自洽]` 恒等式 · `[derived]` 无权威值(`reference=None`)· `[负向]` 负向测试
  (`ok=True` 的含义是"**确实被判红**")。

用法:`python3 tools/validate/benchmark_spring_preload.py`
退出码:0 = 全部行 ok · 1 = 有红(或闸门失败)。
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "kernel-rs" / "src" / "fixtures.rs"
AUTH_RS = REPO / "kernel-rs" / "src" / "models" / "authority_refs.rs"
sys.path.insert(0, os.path.join(str(REPO), "tools", "validate"))
from fit_chain import it_um  # noqa: E402  —— ISO 286-1 标准公差 IT 表(仓库单一转录)

# ---------------------------------------------------------------------------
# 权威出处(逐字)
# ---------------------------------------------------------------------------

SRC_HOOKE = (
    "Beilstein J Nanotechnol 2015, 6:25671147 (DOI 10.3762/bjnano.6.2; PMC4311649): "
    "'Assuming Hooke's law, its spring constant is [5]';k=(0.195±0.002±0.011) N/m;"
    "F=(11.8±0.4±0.3) µN;厂商 k=0.18 N/m"
)
SRC_HOOKE_FORM = (
    "Sci Rep 2018 (PMC5797142): 'Hooke's law represents the relation between stresses "
    "(or forces) and strains (or elongations)'(独立第二来源,只给律形)"
)
SRC_ISO286 = (
    "ISO 286-1:2010 标准公差 IT 表(名义尺寸 >10–18 mm ⇒ IT7 = 18 µm;★ 条款号/表号未核,按表值引用);"
    "旁证 PLOS ONE 2024 (PMC11271902): 'GB/T 1800.1–2020 (eqv ISO 286–1: 2010)' + IT7 级"
)
SRC_IMPL = ("kernel-rs/src/fixtures.rs::simspace_fx_mech_spring / simspace_fx_preload"
            "(实现真源;脚本逐字转录)")

# 权威给出的数(逐字)
K_AUTHORITY = 0.195          # N/m —— 权威实测弹簧常数
F_AUTHORITY = 11.8e-6        # N  —— 权威实测弹簧力
K_MANUFACTURER = 0.18        # N/m —— 权威转述的厂商标称值
IT7_AUTHORITY_UM = 18.0      # µm  —— ISO 286-1:2010 标准公差 IT7 @ >10–18 mm

# 算例(我们自己的取值,不是权威)
K_CASE = 2.0e6               # N/m —— 装配刚度算例值
GAP_CASE = 0.001             # m  —— 名义间隙算例值


# ---------------------------------------------------------------------------
# 闸门:Rust 侧权威基准 + 第二份转录必须先全绿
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
    auth = AUTH_RS.read_text(encoding="utf-8")
    needles_impl = [
        "let force = k * (len - free_len);",                       # mech.spring:F = k·(L−L0)
        "let gap = nominal + seat;",                               # asm.preload:间隙 = 名义 + 微移
        "let force = stiffness * gap;",                             # asm.preload:F = k·gap
        "let shift = 1.0e-7 / (stiffness / 1.0e6).max(1.0);",       # asm.seat_shift:纳米级微移
    ]
    needles_auth = [
        "pub fn hooke_force(k: f64, len: f64, free_len: f64) -> f64",
        "pub fn preload_force(stiffness: f64, nominal_gap: f64, seat: f64) -> f64",
        "pub fn seat_shift(stiffness: f64) -> f64",
        "pub const IT7_10_18_MM_UM: f64 = 18.0;",
        "pub const K_HOOKE_N_PER_M: f64 = 0.195;",
        "pub const F_HOOKE_N: f64 = 11.8e-6;",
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


def hooke_force(k: float, len_: float, free_len: float) -> float:
    """fixtures.rs::simspace_fx_mech_spring:`let force = k * (len - free_len);`。"""
    return k * (len_ - free_len)


def seat_shift(stiffness: float) -> float:
    """fixtures.rs::simspace_fx_seat_shift:`1.0e-7 / (stiffness / 1.0e6).max(1.0)`。"""
    return 1.0e-7 / max(stiffness / 1.0e6, 1.0)


def preload_force(stiffness: float, nominal_gap: float, seat: float) -> float:
    """fixtures.rs::simspace_fx_preload:`gap = nominal + seat; force = stiffness * gap;`。"""
    return stiffness * (nominal_gap + seat)


def preload_band(stiffness: float, it_um: float) -> f64:
    """公差带 ⇒ 预紧带宽:`ΔF = k·Δgap`(Δgap = ISO 286-1 的 IT 公差带)。"""
    return stiffness * it_um * 1e-6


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

    # ---- ① 权威(回代):Hooke 定律 ----
    delta_authority = F_AUTHORITY / K_AUTHORITY   # ★ 伸长量由权威自身数字反推 ⇒ 回代口径
    f_hooke = hooke_force(K_AUTHORITY, delta_authority, 0.0)
    add("Hooke(权威·回代)", "spring_force F [N] (k=0.195 N/m, Δy=F/k 回代)",
        f_hooke, F_AUTHORITY, 1e-9, SRC_HOOKE,
        "**回代口径**:k 与 F 同出权威,伸长量 Δy = F/k 由权威自身数字反推 ⇒ 验的是'公式回代',"
        "**不是**独立对拍(容差取 1e-9 相对)")
    add("Hooke(权威·一致性)", "权威实测 k vs 厂商标称 k [N/m]",
        K_AUTHORITY, K_MANUFACTURER, 0.10, SRC_HOOKE,
        "权威**之间**的一致性(不是我们的公式精度):权威逐字 'in agreement with the spring "
        "constant of 0.18 N/m given by the manufacturer' ⇒ 相对差 8.3%,按权威自己的说法给 10% 容差")
    add("Hooke(权威·律形)", "斜率 F/Δy 是否恒等于输入 k [N/m]",
        hooke_force(K_AUTHORITY, delta_authority, 0.0) / delta_authority, K_AUTHORITY, 1e-12,
        SRC_HOOKE_FORM,
        "律形行:Hooke 律 = '力/伸长的比 = 刚度'(独立第二来源逐字)⇒ 我们的实现必须给出同一个 k")

    # ---- ② 权威:公差带的标准做法(ISO 286-1) ----
    add("公差带(权威)", "ISO 286-1:2010 标准公差 IT7 @ 名义尺寸 12 mm(>10–18 mm 段) [µm]",
        it_um(12.0, 7), IT7_AUTHORITY_UM, 0.0, SRC_ISO286,
        "仓库的 IT 表转录(`tools/validate/fit_chain.py::IT_TABLE`)必须与标准表值**逐字**一致;"
        "★ 条款号/表号未核 ⇒ 只按表值引用")
    add("公差带(权威→闭式)", "预紧带宽 ΔF = k·Δgap [N] (k=2 MN/m, IT7=18 µm)",
        preload_band(K_CASE, it_um(12.0, 7)), K_CASE * IT7_AUTHORITY_UM * 1e-6, 1e-12,
        SRC_ISO286 + " + " + SRC_IMPL,
        "公差带 ⇒ 刚度链的**力带**:ΔF = k·Δgap(两条路线:我们的 band 函数 vs k×IT 表值)")

    # ---- ③ 跨实现:Python 转录 ⇄ Rust 第二份转录 ----
    add("跨实现互证", "spring_force [N](权威算例)",
        f_hooke, need("spring|hooke_force_N"), 1e-12, SRC_IMPL,
        "跨实现互证(Python 转录 ⇄ Rust authority_refs.rs)⇒ **不是**权威对拍", kind="跨实现")
    add("跨实现互证", "preload_force [N] (k=2 MN/m, 名义间隙 1 mm)",
        preload_force(K_CASE, GAP_CASE, seat_shift(K_CASE)),
        need("preload|preload_force_gap1mm_N"), 1e-12, SRC_IMPL, "同上", kind="跨实现")
    add("跨实现互证", "预紧带宽 [N] (k=2 MN/m, IT7)",
        preload_band(K_CASE, it_um(12.0, 7)), need("preload|preload_band_N"), 1e-12,
        SRC_IMPL, "同上", kind="跨实现")

    # ---- ④ 自洽:恒等式 ----
    seat = seat_shift(K_CASE)
    add("自洽(恒等式)", "预紧 == k·(名义间隙 + 就位微移) [N]",
        preload_force(K_CASE, GAP_CASE, seat), K_CASE * (GAP_CASE + seat), 1e-12, SRC_IMPL,
        "恒等式自检;**公式本身是我们自己的合同口径**(见下一行)", kind="自洽")

    # ---- ⑤ derived:我们自己的公式(不冒充权威) ----
    add("预紧链(derived)", "preload_force [N] (k=2 MN/m, 名义间隙 1 mm)",
        preload_force(K_CASE, GAP_CASE, seat), None, None, SRC_IMPL,
        "derived · 无权威值:`F = k·(名义间隙 + 就位微移)` 是**本仓库的合同口径**(装配语义),"
        "**不是**任何标准/文献的定义 ⇒ 不把它写成权威", kind="derived")
    add("预紧链(derived)", "就位微移 seat_shift [m] (k=2 MN/m)",
        seat, None, None, SRC_IMPL,
        "derived · 无权威值:纳米级就位微移是**我们自己定的装配口径**(让接触面先贴上)⇒ 不伪造参照",
        kind="derived")

    # ---- ⑥ 负向测试:改坏必须红 ----
    add("负向测试", "预紧丢掉就位微移(名义间隙为 0 的算例)",
        preload_force(K_CASE, 0.0, 0.0), preload_force(K_CASE, 0.0, seat), 1e-12,
        "负向测试(把就位微移改掉后重算同一工况)",
        "名义间隙为零时,丢掉微移 ⇒ 预紧直接归零(接触面没贴上)⇒ 期望被红", kind="负向")
    add("负向测试", "弹簧符号约定改坏(F = k·(L0−L))",
        K_AUTHORITY * (0.0 - delta_authority), F_AUTHORITY, 1e-12,
        "负向测试(把伸长方向的符号改反后重算同一工况)",
        "符号约定(正 = 伸长方向的拉力)改反 ⇒ 期望被红", kind="负向")
    add("负向测试", "刚度单位错(k 用 kN/mm 的数字 2 而不是 2e6)",
        preload_force(2.0, GAP_CASE, seat_shift(2.0)), preload_force(K_CASE, GAP_CASE, seat), 1e-12,
        "负向测试(把刚度的单位写错后重算同一工况)",
        "N/m ⇄ kN/mm 混用 ⇒ 差 10⁶ 倍 ⇒ 期望被红", kind="负向")
    return rows


def main() -> int:
    bench = run_rust_gate()
    transcription_guard()
    print(f"{'case':<20} {'quantity':<46} {'ours':>16} {'reference':>16} "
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
        print(f"{r['case']:<20} {r['quantity']:<46} {ours:>16} {ref:>16} "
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
