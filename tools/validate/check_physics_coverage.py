#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**物理覆盖度对账** —— 八案例现象清单 ⇄ 模型库 ⇄ 缺口登记。

★ **为什么要有(2026-12-17 用户指令)**:「多找几个真实案例 ⇒ 看什么样的方案能做好这些 ⇒ 反思建模是否合理」。
  ⇒ 先把案例拆成**现象清单**(机器读)⇒ 再逐条问「库里有没有 / 要新条目 / 要新机制」
  ⇒ ⇒ **缺口不许悄悄变大,也不许悄悄消失** —— 与「零件覆盖 P-E1」同一纪律。

★ **本门禁判红的五件事**:
  ① 现象的三态标注不合法(必须 covered / model:<id> / mechanism:<id>);
  ② `covered_by` 里列的条目**在模型库里不存在** ⇒ 登记漂移(假装覆盖);
  ③ 现象清单里出现的缺口 **没在** `models/physics-gaps.json` 登记 ⇒ 漏登记;
  ④ 登记的缺口**在现象清单里没出现** ⇒ 多登记(或者清单过期)⇒ 两边都要一致;
  ⑤ 登记的缺口**在文档里没有规格**(按 id 在规格文档里出现)⇒ 登记了但没落规格 = 假登记;
  另:粒度(grain)与计算档(tier)取值必须在合法集合内。

用法: python3 tools/validate/check_physics_coverage.py [--json <报告>]
退出码: 0 全绿 · 1 有红项
"""
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
CASES = os.path.join(ROOT, "models", "physics-cases.json")
COVERAGE = os.path.join(ROOT, "models", "physics-coverage.json")
GAPS = os.path.join(ROOT, "models", "physics-gaps.json")
CATALOG = os.path.join(ROOT, "models", "catalog.json")
SPEC_DOCS = [
    "docs/design/model-library/segmented-abstraction.md",
    "docs/design/model-library/irregular-body-modeling.md",
    "docs/design/model-library/t3-mounts.md",
]
GRAINS = {"L0", "L1", "L2", "L3"}
TIERS = {"T1", "T2", "T3"}
TYPES = {"model", "mechanism"}


def load(path, what):
    if not os.path.exists(path):
        print("  [FAIL] 缺 %s(%s)⇒ 先跑生成脚本" % (os.path.relpath(path, ROOT), what))
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main():
    out = None
    if "--json" in sys.argv:
        i = sys.argv.index("--json")
        if i + 1 < len(sys.argv):
            out = sys.argv[i + 1]
    cases = load(CASES, "现象清单")
    gaps = load(GAPS, "缺口登记")
    catalog = load(CATALOG, "模型库目录")
    cover = load(COVERAGE, "覆盖台账")
    if not (cases and gaps and catalog and cover):
        return 1

    items = catalog.get("models") or []
    if not items:
        for k, v in catalog.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                items = v
                break
    lib_ids = {m.get("id") for m in items if isinstance(m, dict)}
    real_ids = {m.get("id") for m in items if isinstance(m, dict)
                and str(m.get("tier")) in ("T1", "T2")
                and not str(m.get("id")).startswith("sub.")}

    # 文档正文(用于核「登记了但没规格」)
    doc_text = ""
    for rel in SPEC_DOCS:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                doc_text += fh.read()

    print("== 物理覆盖度对账(八案例需求侧 ⇄ 覆盖台账 ⇄ 模型库 ⇄ 缺口登记)==")
    # ★ **计数器必须先初始化**(2026-12-27 修):原来 `bad = 0` 写在第一处 `bad += 1` **之后**
    #   ⇒ 一旦两侧不一致就抛 UnboundLocalError **崩掉**(而不是干净地报红)⇒ ⇒ 门禁变成"崩"而不是"红"。
    bad = 0
    # ⓪ **需求侧与覆盖台账必须一致** ⇒ 否则「重生成需求侧」会静默抹掉已实现的覆盖状态
    #   (2026-12-17 实测踩过:改完 physics-cases.json 又跑生成脚本 ⇒ 覆盖数被抹回 14)
    cov_map = cover.get("phenomena") or {}
    case_map = {}
    for case in cases.get("cases", []):
        for ph in case.get("phenomena", []):
            case_map[ph.get("id")] = ph
    for pid, entry in sorted(cov_map.items()):
        ph = case_map.get(pid)
        if ph is None:
            print("  [FAIL] 覆盖台账里有现象 %r,但现象清单里**没有** ⇒ 两边不一致" % pid)
            bad += 1
            continue
        if ph.get("gap") != entry.get("gap"):
            print("  [FAIL] 现象 %r 的覆盖状态:清单=%r 台账=%r ⇒ 两边不一致"
                  " (重生成需求侧不会改台账 ⇒ 现状以**台账**为准)"
                  % (pid, ph.get("gap"), entry.get("gap")))
            bad += 1
        if list(ph.get("covered_by") or []) != list(entry.get("covered_by") or []):
            print("  [FAIL] 现象 %r 的 covered_by:清单=%s 台账=%s ⇒ 两边不一致"
                  % (pid, ph.get("covered_by"), entry.get("covered_by")))
            bad += 1
    used_gaps = set()
    n_phen = 0
    stats = {"covered": 0, "partial": 0, "model": 0, "mechanism": 0}
    for case in cases.get("cases", []):
        for p in case.get("phenomena", []):
            n_phen += 1
            pid = p.get("id")
            gap = p.get("gap")
            # ① 三态合法
            partial = bool(p.get("partial"))
            if gap == "covered":
                if partial:
                    print("  [FAIL] %s/%s: 标了 partial 却又写 covered ⇒ 自相矛盾" % (case.get("id"), pid))
                    bad += 1
                stats["covered"] += 1
            elif partial:
                stats["partial"] += 1
                # ★ partial 必须写明「缺的那一环」(note)且要有 covered_by(已覆盖的部分)
                if not (p.get("note") or "").strip():
                    print("  [FAIL] %s/%s: 部分覆盖但**没写明缺哪一环** ⇒ 不可判"
                          % (case.get("id"), pid))
                    bad += 1
                if not (p.get("covered_by") or []):
                    print("  [FAIL] %s/%s: 部分覆盖但 covered_by 为空 ⇒ 那就不是部分覆盖"
                          % (case.get("id"), pid))
                    bad += 1
                # ★ partial 的 gap 仍指向「缺的那一环」⇒ 也要计入缺口集合
                if isinstance(gap, str) and ":" in gap:
                    used_gaps.add(gap.split(":", 1)[1])
            elif isinstance(gap, str) and gap.startswith("model:"):
                stats["model"] += 1
                used_gaps.add(gap.split(":", 1)[1])
            elif isinstance(gap, str) and gap.startswith("mechanism:"):
                stats["mechanism"] += 1
                used_gaps.add(gap.split(":", 1)[1])
            else:
                print("  [FAIL] %s/%s: 缺口标注不合法:%r(必须 covered / model:<id> / mechanism:<id>)"
                      % (case.get("id"), pid, gap))
                bad += 1
            # ② covered_by 必须真实存在(且是已实现的真物理模型)
            for entry in (p.get("covered_by") or []):
                if entry not in lib_ids:
                    print("  [FAIL] %s/%s: covered_by 列了库里没有的条目 %r ⇒ 登记漂移"
                          % (case.get("id"), pid, entry))
                    bad += 1
                elif entry not in real_ids:
                    print("  [FAIL] %s/%s: covered_by 列的 %r 不是已实现的真物理模型(夹具/T3 不算覆盖)"
                          % (case.get("id"), pid, entry))
                    bad += 1
            # 粒度/档取值合法
            if p.get("grain") not in GRAINS:
                print("  [FAIL] %s/%s: grain=%r 不合法(%s)" % (case.get("id"), pid, p.get("grain"),
                                                               "/".join(sorted(GRAINS))))
                bad += 1
            if p.get("tier") not in TIERS:
                print("  [FAIL] %s/%s: tier=%r 不合法(%s)" % (case.get("id"), pid, p.get("tier"),
                                                              "/".join(sorted(TIERS))))
                bad += 1

    # ③④ 缺口双向对账
    reg = {g.get("id"): g for g in gaps.get("gaps", [])}
    for gid in sorted(used_gaps - set(reg)):
        print("  [FAIL] 缺口 %r 在现象清单里出现,但**没在 models/physics-gaps.json 登记** ⇒ 漏登记"
              % gid)
        bad += 1
    for gid in sorted(set(reg) - used_gaps):
        g = reg[gid]
        # 多登记也允许(规格先行,现象后补)⇒ 但必须登记 phenomena 为空且有出处
        if not g.get("phenomena"):
            print("  [info] 缺口 %r 已登记但现象清单里还没用到(规格先行)⇒ 允许" % gid)
        else:
            print("  [FAIL] 缺口 %r 登记了现象 %s,但现象清单里**没有对应标注** ⇒ 两边不一致"
                  % (gid, ",".join(g["phenomena"])))
            bad += 1
    # ⑤ 登记了就要有规格
    for gid, g in sorted(reg.items()):
        if g.get("type") not in TYPES:
            print("  [FAIL] 缺口 %r 的 type=%r 不合法(model/mechanism)" % (gid, g.get("type")))
            bad += 1
        if gid not in doc_text:
            print("  [FAIL] 缺口 %r **在规格文档里找不到**(登记了但没落规格 ⇒ 假登记)" % gid)
            bad += 1
        if not g.get("spec"):
            print("  [FAIL] 缺口 %r 没有 spec 出处" % gid)
            bad += 1

    print("  现象 %d 条 · 已覆盖 %d · 部分覆盖 %d · 需新条目 %d · 需新机制 %d"
          % (n_phen, stats["covered"], stats["partial"], stats["model"], stats["mechanism"]))
    print("  登记缺口 %d 条 · 现象用到的 %d 条" % (len(reg), len(used_gaps)))
    print("\n结果:%s" % ("全绿(覆盖度对账一致;缺口既不增也不减,且都有规格)"
                          if bad == 0 else "%d 项红" % bad))
    if out:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump({"schema": "simspace-physics-coverage-report/1.0",
                       "phenomena": n_phen, "stats": stats,
                       "registered_gaps": sorted(reg), "used_gaps": sorted(used_gaps),
                       "errors": bad}, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("报告:%s" % out)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
