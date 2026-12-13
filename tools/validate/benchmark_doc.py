#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**标杆算例文档同步器** —— 让 `docs/design/benchmark-cases.md` 的自动生成段**永远等于**脚本输出。

★ **为什么要有**：标杆算例的价值全在"我们算的 vs 权威值"那张表；
  如果表是手抄的 ⇒ 脚本改了、文档没改 ⇒ **文档开始说谎** ⇒ 正是这个仓库最怕的事。
  ⇒ 本工具把每个算例脚本的 `--markdown` 输出**收集起来**写进文档的自动段，
    并提供 `--check`（**文档与脚本不一致 ⇒ 退出码 1**）⇒ 文档漂移会被门禁抓住。

★ **口径**：文档的**自动段**由本工具生成；**手写段**（我们能算什么/暴露了什么问题/下一步建议）
  仍由人写，但其中的数字必须与自动段一致（人写段由 §4 的机检与自检核对）。

用法:
  python3 tools/validate/benchmark_doc.py            # 写回文档
  python3 tools/validate/benchmark_doc.py --check    # 只检查(门禁用) ⇒ 不一致 ⇒ 退出码 1
"""
import os
import subprocess
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
DOC = os.path.join(ROOT, "docs", "design", "benchmark-cases.md")
BEGIN = "<!-- BEGIN:GENERATED -->"
END = "<!-- END:GENERATED -->"

# ★ 算例清单 = **真源**(工具不硬编码算例内容,只认这份清单 ⇒ 加算例只改这一处)
CASES = [
    ("gear", "齿轮组 G1–G4(渐开线坐标/齿顶厚标准算例/根切界限/接触比)",
     "tools/validate/benchmark_gear.py"),
    ("screw", "丝杠组 S1–S6(导程精度/反向间隙/制造长度)",
     "tools/validate/benchmark_screw.py"),
    ("crank", "曲柄组 C1–C5(行程/传动角/快回比/位置非线性)",
     "tools/validate/benchmark_crank.py"),
    ("cam", "凸轮组 M(凸轮-从动件 Hertz 接触 · L3 靶子)",
     "tools/validate/benchmark_cam.py"),
]


def run_markdown(rel):
    """跑算例脚本并取它的 markdown 表(约定:`--markdown <文件>` ⇒ 写文件)。"""
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        return None, "脚本不存在:%s" % rel
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        md_path = os.path.join(td, "table.md")
        p = subprocess.run([sys.executable, path, "--markdown", md_path], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace").strip()
        if not os.path.exists(md_path):
            return None, "脚本没产出 markdown(退出码 %d)\n%s" % (p.returncode, out[-400:])
        return open(md_path, encoding="utf-8").read().strip(), None


def build_section():
    parts = []
    missing = []
    for key, title, rel in CASES:
        md, err = run_markdown(rel)
        if err:
            missing.append("%s: %s" % (key, err))
            continue
        parts.append("### %s\n\n%s\n" % (title, md))
    body = "\n".join(parts).strip() + "\n"
    return body, missing

def main():
    check_only = "--check" in sys.argv
    body, missing = build_section()
    # ★ 「脚本不存在」= 算例**还没接入**(文档 §0 已如实写"未做")⇒ 只警告;
    #   「脚本跑了但没产出表」= 算例**坏了** ⇒ 文档不得更新 ⇒ 红。
    absent = [m for m in missing if "脚本不存在" in m]
    broken = [m for m in missing if "脚本不存在" not in m]
    if absent:
        print("! 算例未接入(§0 已如实标注'未做')⇒ 自动段只写已接入的:")
        for m in absent:
            print("    - " + m)
    if broken:
        print("✗ 算例脚本**跑了但没产出表**⇒ 文档不能声称完整:")
        for m in broken:
            print("    - " + m)
        return 1
    if not os.path.exists(DOC):
        print("✗ 文档不存在:%s" % DOC)
        return 1
    text = open(DOC, encoding="utf-8").read()
    if BEGIN not in text or END not in text:
        print("✗ 文档里没有 %s / %s 标记 ⇒ 无法定位自动段" % (BEGIN, END))
        return 1
    head, rest = text.split(BEGIN, 1)
    old, tail = rest.split(END, 1)
    new = "\n%s\n%s\n%s" % (BEGIN, body, END)
    if check_only:
        if old.strip() == body.strip():
            print("✓ 标杆算例文档的自动段 == 脚本输出(未漂移)")
            return 0
        print("✗ 标杆算例文档的自动段与脚本输出**不一致** ⇒ 文档已漂移")
        print("    (修复: python3 tools/validate/benchmark_doc.py)")
        return 1
    open(DOC, "w", encoding="utf-8").write(head + new + tail)
    print("✓ 已更新文档自动段:%s(%d 算例)" % (DOC, len(CASES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
