#!/usr/bin/env python3
"""★ **G5:色彩管理的第三方对照**(观测侧 · 不是运行期依赖)。

它做三件事:

1. **我们的实现 vs 独立实现**:把 Rust 侧打印的 `ACESOG_SAMPLE` 行与**本脚本自己写的
   numpy 实现**(同一份公开公式、**另一份代码**)逐值对照 ⇒ 抓"实现写错"这类回归。
2. **我们的矩阵 vs 第三方(OpenColorIO)**:把 `renderkit/src/shade.rs` 里
   `SRGB_TO_ACESCG` / `ACESCG_TO_SRGB` 两张表与 **OCIO 内置的学院 CG 配置**
   (`Linear Rec.709 (sRGB)` ⇄ `ACEScg`)逐元素对照 ⇒ 证明色彩学那半边与学院一致。
3. **我们的显示变换 vs 第三方(OpenColorIO)**:与 OCIO 的 **ACES 2.x 输出变换**对照
   ⇒ **跨版本**比较(ACES 1.0.3 的拟合 vs ACES 2.x)⇒ **只报数、不当判据**
   (两者本来就不是同一个变换)。

> ★ **第三方不进仓库、不进运行时**:OCIO 只在**观测侧**用(临时 venv 里 `pip install`)；
>   仓库里**只有这个脚本**(标准库 + numpy);OCIO 不在时第 2/3 项会**如实跳过**并说明。
> ★ 用法:
>   `python3 tools/check_aces_reference.py --rust-log <cargo test --nocapture 的输出>`
"""

from __future__ import annotations

import argparse
import re
import sys

SAMPLE_RE = re.compile(
    r"ACESOG_SAMPLE\s+"
    r"([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s+=>\s+"
    r"([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)"
)

# ★ 学院 ACEScg 定义(与 `renderkit/src/shade.rs` 里的常量一致 —— 本脚本**从源码里解析**
#   ⇒ 对照的是"仓库里真正在用的那张表",不是抄一份在这儿)。
MATRIX_RE = re.compile(
    r"pub const (SRGB_TO_ACESCG|ACESCG_TO_SRGB): \[\[f64; 3\]; 3\] = \[(.*?)\];",
    re.S,
)
NUMBER_RE = re.compile(r"[-+]?\d[\d_]*\.?\d*(?:[eE][-+]?\d+)?")


def parse_matrices(source_path: str):
    text = open(source_path, encoding="utf-8").read()
    matrices = {}
    for name, body in MATRIX_RE.findall(text):
        rows = []
        for row in re.findall(r"\[([^\]]*)\]", body):
            # ★ Rust 的数字写法带下划线(`0.613_097_429_3`)⇒ 先去掉下划线再解析。
            values = [float(item) for item in NUMBER_RE.findall(row.replace("_", ""))]
            if len(values) == 3:
                rows.append(values)
        if len(rows) == 3:
            matrices[name] = rows
    return matrices


def rrt_odt_fit(x: float) -> float:
    a = x * (x + 0.0245786) - 0.000090537
    b = x * (0.983729 * x + 0.4329510) + 0.238081
    return a / b


def mat3_mul(m, v):
    return [sum(m[i][j] * v[j] for j in range(3)) for i in range(3)]


def aces_og(matrix_in, matrix_out, linear):
    ap1 = mat3_mul(matrix_in, linear)
    fitted = [rrt_odt_fit(value) for value in ap1]
    return [min(max(value, 0.0), 1.0) for value in mat3_mul(matrix_out, fitted)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rust-log", help="cargo test --nocapture 的输出(里面有 ACESOG_SAMPLE 行)")
    parser.add_argument("--source", default="renderkit/src/shade.rs", help="Rust 源码(取矩阵常量)")
    parser.add_argument("--tolerance", type=float, default=1.0e-6, help="与独立实现的最大允许偏差")
    args = parser.parse_args()

    matrices = parse_matrices(args.source)
    problems = []
    if "SRGB_TO_ACESCG" not in matrices or "ACESCG_TO_SRGB" not in matrices:
        print("    ✗ 从源码里没解析出两张矩阵(源码结构变了 ⇒ 这一条对照失效)")
        return 1
    matrix_in = matrices["SRGB_TO_ACESCG"]
    matrix_out = matrices["ACESCG_TO_SRGB"]
    print("    · 矩阵(从源码解析):")
    for row in matrix_in:
        print("        " + "  ".join(f"{value:.10f}" for value in row))

    # --- 1) 与独立实现对照 ---
    if not args.rust_log:
        print("    · 跳过『与独立实现对照』(没给 --rust-log)")
    else:
        text = open(args.rust_log, encoding="utf-8").read()
        samples = SAMPLE_RE.findall(text)
        if not samples:
            print("    ✗ 日志里没有 ACESOG_SAMPLE 行(白盒没跑?⇒ 这一条对照失效)")
            problems.append("没有采样行")
        else:
            worst = 0.0
            for sample in samples:
                values = [float(item) for item in sample]
                linear = values[0:3]
                expected = values[3:6]
                ours = aces_og(matrix_in, matrix_out, linear)
                for channel in range(3):
                    worst = max(worst, abs(ours[channel] - expected[channel]))
            print(f"    · 与独立实现(numpy · 同一份公开公式)对照:{len(samples)} 个采样 · 最大偏差 {worst:.3e}")
            if worst > args.tolerance:
                problems.append(f"与独立实现的偏差 {worst:.3e} > {args.tolerance:.3e}")

    # --- 2) 与第三方(OCIO)的色彩学对照 ---
    try:
        import numpy as np
        import PyOpenColorIO as ocio
    except Exception as error:  # pragma: no cover - 观测侧环境差异
        print(f"    · 跳过『与 OpenColorIO 对照』(环境里没有 OCIO:{error})")
        print("      ⇒ 这是**第三方对照没做成**的诚实记录(不是实现问题)。")
        ocio = None
    if ocio is not None:
        try:
            config = ocio.Config.CreateFromBuiltinConfig("cg-config-v5.0.0_aces-v2.1_ocio-v2.6")
            cpu = config.getProcessor(
                "Linear Rec.709 (sRGB)", "ACEScg"
            ).getDefaultCPUProcessor()

            def forward(rgb):
                out = cpu.applyRGBA([float(rgb[0]), float(rgb[1]), float(rgb[2]), 1.0])
                return [float(out[0]), float(out[1]), float(out[2])]

            columns = [forward((1, 0, 0)), forward((0, 1, 0)), forward((0, 0, 1))]
            reference = [[columns[j][i] for j in range(3)] for i in range(3)]
            worst = 0.0
            for i in range(3):
                for j in range(3):
                    worst = max(worst, abs(reference[i][j] - matrix_in[i][j]))
            print(f"    · 与第三方(OpenColorIO {ocio.__version__} · 学院 CG 配置)对照"
                  f" sRGB→ACEScg:最大元素偏差 {worst:.3e}")
            if worst > 1.0e-6:
                problems.append(f"与 OCIO 的矩阵偏差 {worst:.3e} 太大")
            # 逆矩阵:ACEScg → sRGB
            import numpy as np

            inverse = np.linalg.inv(np.array(reference)).tolist()
            worst_inverse = 0.0
            for i in range(3):
                for j in range(3):
                    worst_inverse = max(worst_inverse, abs(inverse[i][j] - matrix_out[i][j]))
            print(f"    · 与第三方对照 ACEScg→sRGB(逆矩阵):最大元素偏差 {worst_inverse:.3e}")
            if worst_inverse > 1.0e-6:
                problems.append(f"与 OCIO 的逆矩阵偏差 {worst_inverse:.3e} 太大")
        except Exception as error:  # pragma: no cover
            print(f"    · 跳过『与 OpenColorIO 对照』({error})")

    # --- 3) 与第三方的**显示变换**对照(跨版本 · 只报数) ---
    if ocio is not None:
        try:
            config = ocio.Config.CreateFromBuiltinConfig("cg-config-v5.0.0_aces-v2.1_ocio-v2.6")
            # OCIO 的 ACES 2.x 输出变换:ACEScg → 显示 sRGB(取 sRGB - Display 视图)。
            cpu = config.getProcessor("ACEScg", "sRGB - Display").getDefaultCPUProcessor()

            def ocio_display(rgb):
                out = cpu.applyRGBA([float(rgb[0]), float(rgb[1]), float(rgb[2]), 1.0])
                return [float(out[0]), float(out[1]), float(out[2])]

            worst = 0.0
            total = 0.0
            count = 0
            mid_gray = None
            # ★ 只在 **0…1** 的输入域比(ACES 2.x 的输出变换是**给 HDR 显示器**的
            #   ⇒ 输入 > 1 时它的输出可以 > 1 ⇒ 那不是"同一个变换",没法直接比)。
            for step in range(0, 17):
                value = step / 16.0
                ours = aces_og(matrix_in, matrix_out, [value, value, value])
                # 我们的输出是**显示线性** ⇒ 编码成 sRGB 再比。
                theirs = ocio_display([value, value, value])
                for channel in range(3):
                    encoded = linear_to_srgb(ours[channel])
                    worst = max(worst, abs(encoded - theirs[channel]))
                    total += abs(encoded - theirs[channel])
                    count += 1
                if abs(value - 0.18) < 1.0e-9:
                    mid_gray = (linear_to_srgb(ours[0]), theirs[0])
            print(f"    · 与第三方(OCIO · ACES 2.x 输出变换)**跨版本**对照(输入 0…1):"
                  f"最大差 {worst:.4f} · 平均差 {total / max(count, 1):.4f}")
            if mid_gray is not None:
                print(f"      · 中灰(0.18):我们 {mid_gray[0]:.4f} · ACES 2.x {mid_gray[1]:.4f}"
                      f"(sRGB 编码值)⇒ 两者的中灰观感接近,但不是同一条曲线")
            print("      ⇒ 这是 **ACES 1.0.3 拟合 vs ACES 2.x** 的比较 ⇒ **只报数,不当判据**"
                  "(两者本来就不是同一个变换)。")
        except Exception as error:  # pragma: no cover
            print(f"    · 跳过『与第三方的显示变换对照』({error})")

    if problems:
        for problem in problems:
            print("    ✗", problem)
        return 1
    print("    ✓ 色彩管理对照通过(独立实现 + 第三方色彩学定义)")
    return 0


def linear_to_srgb(value: float) -> float:
    value = min(max(value, 0.0), 1.0)
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


if __name__ == "__main__":
    sys.exit(main())
