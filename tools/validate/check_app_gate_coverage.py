#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**app × 门禁 覆盖对账** —— 「哪台设备过了哪些门禁」从散文变成**表**。

★ **为什么需要(2026-12-27 · 小车入列触发)**:
  `tools/apps.json` 落地后,「制造级门禁覆盖哪几台」有了**唯一真源**;
  但仓里还有 **73 处硬编码清单站点**(`docs/design/app-list-sites.md`登记)⇒ ⇒
  现状是**两套并存**:清单化的门禁(9 处)会跟着 manifest 走,硬编码的门禁不会 ⇒ ⇒
  「某台 app 到底被哪些门禁检查过」**没有任何机器可查的答案** ⇒ ⇒
  新 app 入列时,「没被检查到」与「被检查到且通过」在纸面上长得一样 ⇒ ⇒ **静默漏掉**。

★ **本门禁做什么(只报告 + 两条硬红)**:
  ① 扫全仓门禁脚本(`tools/**.py` · `tools/**.sh`)⇒ 判定每个门禁的 app 来源:
     - **清单化**:脚本读 `load_app_list` / `tools/apps.json` ⇒ 覆盖 = manifest 的 app 集合;
     - **硬编码**:脚本里出现 app 名字面量 ⇒ 覆盖 = 扫到的 app 集合;
  ② 输出 **门禁 × app 矩阵**(✓ = 覆盖 · – = 不覆盖)⇒ 这就是"信息量"的表;
  ③ **硬红 1**:manifest 里的某个 app **一道门禁都没覆盖** ⇒ 清单在骗人(它说自己进了门禁);
  ④ **硬红 2**:硬编码门禁列了 **manifest 里没有的 app** ⇒ 两套清单漂移(该门禁会检查一台没人知道存在的设备);
  ⑤ **点名(不判红)**:硬编码门禁里带**逐 app 表**(SPACE_FILE / NAME / APP_CN 之类)却缺 manifest 里的 app
     ⇒ ⇒ 「若把这个 app 加进这道门禁,表里没有条目 ⇒ 运行时会 KeyError 崩」
     ⇒ ⇒ 这是**入列前置**的机器清单(不判红,因为那道门禁本来就没收它)。

★ **诚实边界**:
  · 本门禁只回答「**谁被检查**」,**不回答「检查结果如何」** ⇒ 结果看各门禁自己的输出;
  · ★★ **覆盖矩阵是「下界」,不是全集**:判定依据是 ① app **名字面量** ② `apps/*/` **目录通配**
    ⇒ ⇒ 某道门禁若用**别的**方式覆盖(别的通配、间接构造、读目录清单)⇒ 矩阵会显示「不覆盖」⇒
    ⇒ **「不覆盖」不等于「真没检查」** ⇒ ⇒ 本表只能用来**找缺口**,不能用来证明「没查过」。
    ⇒ ★ **实测佐证**:小车入列时,资产层 A9(`glob("apps/*/assets/meshes/*.mesh.json")`)与
    L-11(`SPACE_GLOB = apps/*/space/*.json`)**都是「glob 覆盖」** ⇒ ⇒ 本表已把 glob 单列成一类
    (第三种来源),但**别的形态仍可能漏报** ⇒ ⇒ 诚实边界照旧。
  · 扫描是**字面量级**的:一个门禁若把 app 名单藏在别处(间接构造),本工具会显示「不覆盖」
    ⇒ ⇒ 那属于**点名**,不是断言「它没检查」(不许把启发式结论说成事实);
  · 只报告 + 两条硬红 ⇒ **不改任何门禁脚本**(改门禁是另一件事,按 app-list-sites.md 的开工顺序来)。

用法:
  python3 tools/validate/check_app_gate_coverage.py [--json <报告>] [--md <表>]
退出码: 0 无硬红 · 1 有硬红 · 2 环境缺失
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line  # noqa: E402

# ★ 门禁脚本的**目录白名单**:只扫「会按 app 跑」的地方
GATE_DIRS = ("tools/validate", "tools/package", "tools/process-cards", "tools/registry",
             "tools/mesh-export", "tools/bom-projection", "tools/geo-kernel", "tools")
# ★ 逐 app 表的识别:变量名里含这些词 ⇒ 里面是「app → 值」的字典/列表
PER_APP_TABLES = ("SPACE_FILE", "APPS", "NAME", "APP_CN", "VIEW_APPS", "SPACE", "APPS_DIR")
# ★ 排除:不是门禁的工具(生成器/打包器)—— 它们的 app 列表不构成「检查」
APP_LITERAL = re.compile(r"[\"']?(telehand|coffee-switch-actuator|lab-thermal|laser-engraver|flap-plane)[\"']?")
MANIFEST_MARK = ("load_app_list", "apps.json")


def scan_gates():
    """扫出门禁脚本 ⇒ [(相对路径, 文本, 来源类型, 覆盖的 app 集合)]。"""
    out = []
    seen = set()
    for d in GATE_DIRS:
        base = os.path.join(ROOT, d)
        if not os.path.isdir(base):
            continue
        for dirpath, _dn, fn in os.walk(base):
            for f in sorted(fn):
                if not (f.endswith(".py") or f.endswith(".sh")):
                    continue
                p = os.path.join(dirpath, f)
                rel = os.path.relpath(p, ROOT)
                if rel in seen:
                    continue
                seen.add(rel)
                if "__pycache__" in rel:
                    continue
                # ★ **不把自己算进去**:本工具就是「测覆盖」的那个 ⇒ 计入自己是自指噪音
                if rel.endswith("check_app_gate_coverage.py"):
                    continue
                try:
                    text = open(p, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
                # ★ **先判来源**:清单化的脚本**不该**出现 app 字面量(那正是清单化的意义)
                #   ⇒ 所以「必须扫到 app 字面量」这条过滤**只对硬编码脚本成立**。
                kind = "清单化" if any(m in text for m in MANIFEST_MARK) else "硬编码"
                apps = set(APP_LITERAL.findall(text))
                if kind == "硬编码" and not apps:
                    continue
                # ★ **第三种来源:按目录通配覆盖**(`apps/*/...` 的 glob)
                #   ⇒ 这类脚本**不出现 app 名字面量**,但**覆盖所有 app**
                #   ⇒ ⇒ 矩阵若只按名字面量判,就会**低报**它(实测:资产层 A9 与 L-11 都是这种)
                # ★ 只认**真 glob**(那一行里出现 glob 调用)⇒ 注释/文档里写的
                #   「apps/*/...」不算(否则全是假阳性)
                globbed = set()
                for line in text.splitlines():
                    if "glob" not in line.lower():
                        continue
                    if "apps" not in line:
                        continue
                    for m in re.finditer(r"apps/\*/[A-Za-z0-9_.*/-]+", line):
                        globbed.add(m.group(0))
                    # ★ **拆成几段写**的路径(如 os.path.join(ROOT, "apps", "*", "space", "*.json"))
                    if ('"*"' in line or "'*'" in line) and not globbed:
                        globbed.add("apps/*/…(拆段写法)")
                globbed = sorted(globbed)
                if globbed:
                    kind = "清单化" if kind == "清单化" else "glob 覆盖"
                out.append((rel, text, kind, apps, globbed))
    return out


def per_app_tables(text):
    """找出脚本里的**逐 app 字典表**(SPACE_FILE / NAME / APP_CN 之类)。

    ★ **只认字典(`{`)**:列表(`[...]`)缺个 app 只是「少覆盖一台」⇒ 矩阵里已经看得出来
      ⇒ ⇒ 不会 KeyError ⇒ ⇒ 不该混进「入列前置」点名里(否则 69 条噪音 ⇒ 真信号被埋)。
    """
    names = set()
    for m in re.finditer(r"^\s*([A-Z_][A-Z0-9_]*)\s*=\s*\{", text, re.M):
        nm = m.group(1)
        if any(k in nm for k in PER_APP_TABLES):
            names.add(nm)
    return names


def table_app_keys(text, name):
    """取某个逐 app 表里**出现的 app 键**(只统计紧邻该表定义的行)。"""
    keys = set()
    pat = re.compile(r"^\s*%s\s*=\s*[\{\[]" % re.escape(name), re.M)
    m = pat.search(text)
    if not m:
        return keys
    tail = text[m.end(): m.end() + 4000]
    # 表体结束:遇到下一个顶层赋值或 `}` 收尾
    for line in tail.splitlines():
        if re.match(r"^\s{0,4}[A-Za-z_][A-Za-z0-9_]*\s*=", line) and line.strip() and not line.startswith((" ", "\t")):
            break
        for a in APP_LITERAL.findall(line):
            keys.add(a)
        if line.strip() in ("}", "}", ")", "}}"):
            break
    return keys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default="")
    ap.add_argument("--md", default="")
    args = ap.parse_args()

    apps, audit = load_app_list(ROOT)
    red = _red_line(audit)
    if red:
        print(red, file=sys.stderr)
        return 2
    manifest = list(apps)
    gates = scan_gates()

    rows = []
    hard_red = []
    notices = []
    for rel, text, kind, found, globbed in gates:
        # 「glob 覆盖」⇒ 实际覆盖**所有** app(不管清单里有没有它)
        covered = (set(manifest) if kind == "清单化"
                   else (set(manifest) if kind == "glob 覆盖" else found))
        tables = per_app_tables(text)
        tinfo = {}
        for t in sorted(tables):
            keys = table_app_keys(text, t)
            tinfo[t] = sorted(keys)
            miss = [a for a in manifest if a not in keys]
            if kind == "硬编码" and miss and keys:
                notices.append("%s · 表 %s 缺 manifest 里的 %s ⇒ 若把该 app 加进这道门禁,运行时会 KeyError"
                               % (rel, t, ", ".join(miss)))
        rows.append({"gate": rel, "source": kind, "covered": sorted(covered),
                     "tables": tinfo, "found_literals": sorted(found),
                     "globs": globbed})

    # ★ 硬红 1:manifest 里的 app 一道门禁都没覆盖
    for a in manifest:
        cov = [r["gate"] for r in rows if a in r["covered"]]
        if not cov:
            hard_red.append("app %s 在 manifest 里,但**一道门禁都没覆盖** ⇒ 清单在骗人" % a)
    # ★ 硬红 2:硬编码门禁列了 manifest 里没有的 app ⇒ 两套清单漂移
    for r in rows:
        if r["source"] != "硬编码":
            continue
        extra = [a for a in r["found_literals"] if a not in manifest]
        if extra:
            hard_red.append("%s 硬编码列了 manifest 里没有的 app:%s ⇒ 两套清单漂移"
                            % (r["gate"], ", ".join(extra)))

    # ---- 输出矩阵 ----
    print("== app × 脚本 覆盖矩阵(%d 个按 app 跑的脚本 · %d 台 app)=="
          % (len(rows), len(manifest)))
    hdr = "  %-52s %-6s " % ("门禁", "来源") + " ".join("%-8s" % a[:8] for a in manifest)
    print(hdr)
    for r in sorted(rows, key=lambda x: (x["source"], x["gate"])):
        cells = " ".join("%-8s" % ("✓" if a in r["covered"] else "–") for a in manifest)
        print("  %-52s %-6s %s" % (r["gate"][:52], r["source"], cells))
    # 统计
    print()
    for a in manifest:
        cov = [r["gate"] for r in rows if a in r["covered"]]
        man = [r["gate"] for r in rows if r["source"] == "清单化" and a in r["covered"]]
        hard = [r["gate"] for r in rows if r["source"] == "硬编码" and a in r["covered"]]
        glb = [r["gate"] for r in rows if r["source"] == "glob 覆盖" and a in r["covered"]]
        print("  [%s] 覆盖 %d 道(清单化 %d · 硬编码 %d · glob %d)"
              % (a, len(cov), len(man), len(hard), len(glb)))

    if notices:
        print()
        print("== 点名(不判红):逐 app 表缺条目 ⇒ 入列前置 ==")
        for n in notices:
            print("  · " + n)
    if hard_red:
        print()
        print("== 硬红 ==")
        for h in hard_red:
            print("  ✗ " + h)

    report = {"schema": "simspace-app-gate-coverage/1.0",
              "generated": "2026-12-27",
              "manifest": manifest,
              "gates": rows,
              "notices": notices,
              "red": hard_red}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
        print("\n报告:%s" % args.json)
    if args.md:
        lines = ["# app × 门禁 覆盖矩阵", "",
                 "> 生成:`python3 tools/validate/check_app_gate_coverage.py --md <本文件>`",
                 "> ✓ = 该门禁覆盖这台 app · – = 不覆盖 · 来源:清单化 = 读 tools/apps.json;硬编码 = 脚本里写死",
                 ">",
                 "> ★ **「来源」列说的是「app 清单从哪来」,不是「真跑了没有」** —— 一道门禁可以是「清单化」"
                 "却**只覆盖清单里的一部分**(例:`tools/validate/check_physical_closure.py` 的**实现覆盖集仍是四台**"
                 "(它的 `APPS` 是硬编码的),只是**额外**读了清单来把「没覆盖」显示出来 ⇒ ⇒ "
                 "**真实覆盖情况由各门禁自己打印**(实物闭环对 flap-plane 会打印「⚠ 本门禁**未覆盖**(已登记…)⇒ 不判红」)"
                 "⇒ ⇒ **矩阵的 ✓ 只表示「清单里含这台 app」** ⇒ ⇒ 真要确认某一台被哪几道门禁管 ⇒ **跑那几道门禁看它自己的输出**。", "",
                 "| 门禁 | 来源 | " + " | ".join(manifest) + " |",
                 "|---|---|" + "---|" * len(manifest)]
        for r in sorted(rows, key=lambda x: (x["source"], x["gate"])):
            cells = " | ".join(("✓" if a in r["covered"] else "–") for a in manifest)
            lines.append("| `%s` | %s | %s |" % (r["gate"], r["source"], cells))
        lines += ["", "## 统计", ""]
        for a in manifest:
            cov = [r["gate"] for r in rows if a in r["covered"]]
            lines.append("- **%s**:覆盖 %d 道门禁" % (a, len(cov)))
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        print("表:%s" % args.md)

    print()
    if hard_red:
        print("结果:有 %d 项硬红" % len(hard_red))
        return 1
    print("结果:无硬红(点名 %d 条)" % len(notices))
    return 0


if __name__ == "__main__":
    sys.exit(main())
