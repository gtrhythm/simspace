#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设计自检 —— 对**设计文档自身**的自动核对(不检查系统实现)。

纪律来源:LESSONS §6 "能力清单这种承诺型元数据,必须有一条自动检查把它钉在实现上,
否则它会退化成'看起来很专业的注释'";体检指标 M1(实现承诺 71% 落空)。
这里把同一条纪律用在设计文档上:每条声明都要被核对,核对不到就是缺陷。

用法:python3 docs/design/selfcheck.py     (在仓库根或 docs/design 下都可)
退出码:0 = 全过;1 = 有 FAIL
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(DOCS, ".."))

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def rel(*parts):
    return os.path.join(*parts)


# ---------- 1. 场景矩阵:四行齐全 + 裁决分布 + 修订引用 ----------
mx_path = rel(DOCS, "design", "scenario-matrix.md")
mx = read(mx_path)
cases = re.split(r"\n### ", mx)[1:]
kinds = {"原样通过": 0, "改设计后通过": 0, "明确不支持": 0}
missing_rows, no_rev, rev_refs = [], [], set()
for block in cases:
    cid = block.split("\n", 1)[0].strip()
    for mark in "①②③④":
        if f"**{mark}" not in block:
            missing_rows.append(f"{cid}: 缺 {mark}")
    m = re.search(r"\*\*③ 裁决\*\*: \*\*([^*]+)", block)
    if not m:
        missing_rows.append(f"{cid}: 裁决行无法解析")
        continue
    kind = m.group(1).strip()
    if kind.startswith("改设计后通过"):
        kinds["改设计后通过"] += 1
        found = re.findall(r"\*\*([A-Z]\d+)\*\*", block)
        rev_refs.update(found)
        if not found:
            no_rev.append(cid)
    elif kind.startswith("原样通过"):
        kinds["原样通过"] += 1
    elif kind.startswith("明确不支持"):
        kinds["明确不支持"] += 1
    else:
        missing_rows.append(f"{cid}: 裁决值 '{kind}' 不在三选一之内")

total = sum(kinds.values())
check("矩阵条数 = 汇总声明(38)", total == 38, f"实得 {total}")
check("每条案例四行齐全", not missing_rows, "; ".join(missing_rows[:5]))
check("每个『改设计后通过』都指到修订", not no_rev, "; ".join(no_rev))
check(
    "分布门槛(原样≤50% / 改设计≥25% / 不支持≤25%)",
    kinds["原样通过"] <= total / 2 and kinds["改设计后通过"] >= total / 4 and kinds["明确不支持"] <= total / 4,
    f"{kinds}",
)

# ---------- 2. 修订表:无孤儿修订 ----------
dt = read(rel(DOCS, "design", "decision-table.md"))
declared = set(re.findall(r"^\| \*\*(A\d+)\*\* \|", dt, re.M))
orphan = sorted(declared - rev_refs)
check("修订表里的每一处修订都被至少一条案例逼出", not orphan, f"孤儿: {orphan}")
check("案例引用的修订都在修订表里", not (rev_refs - declared), f"缺表: {sorted(rev_refs - declared)}")

# ---------- 3. 决策表:S1–S14 每条四列非空 ----------
dt_rows = re.findall(r"^\| \*\*(S\d+)\*\* \|.*$", dt, re.M)
check("决策表覆盖 S1–S14", set(dt_rows) == {f"S{i}" for i in range(1, 15)}, f"实得 {sorted(set(dt_rows))}")
thin = []
for line in dt.splitlines():
    if re.match(r"^\| \*\*S\d+\*\* \|", line):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or any(not c for c in cells):
            thin.append(cells[0] if cells else line[:20])
check("S1–S14 每行都有 答案/约束/代价/场景", not thin, "; ".join(thin))

# ---------- 4. 判定记录四槽固定 ----------
slots = ("结论", "见证点", "依赖", "未覆盖")
core = {p: read(rel(DOCS, "design", p)) for p in ("design-notes.md", "decision-table.md", "glossary.md")}
adr35 = read(rel(DOCS, "adr", "0035-empty-space-runtime.md"))
core["adr-0035"] = adr35
for p, txt in core.items():
    has = all(s in txt for s in slots)
    check(f"四槽齐全({p})", has, f"缺 {[s for s in slots if s not in txt]}")
    check(f"没有第五槽({p})", "第五槽" not in txt and "第五个槽" not in txt)

# ---------- 5. 被排除的词不得出现在核心设计里 ----------
# 允许出现在**排除语境**里(讨论"不做"什么):按"小节"与"行内标记"两重判定。
banned = ["保真度", "档位", "覆盖率", "契约五声明", "纯性标签", "证据分档"]
exclusion_sections = re.compile(r"刻意不做|明确排除|被排除|不做什么|禁用")
exclusion_markers = re.compile(
    r"作废|禁用|禁\"|不叫|不复活|不使用|不复用|替代|否决|上一轮|旧框架|禁议|"
    r"不新增|不作数|不是|改名|降级为参考|不提供|不承诺|该说什么|无\"|禁止"
)


def lines_outside_exclusion_sections(txt):
    """丢掉'排除语境'小节内的行(那些小节正是在列举不做什么)。"""
    keep, skip = [], False
    for line in txt.splitlines():
        if line.startswith("## "):
            skip = bool(exclusion_sections.search(line))
        if not skip:
            keep.append(line)
    return keep


for p, txt in core.items():
    hits = []
    for line in lines_outside_exclusion_sections(txt):
        if exclusion_markers.search(line):
            continue
        for w in banned:
            if w in line:
                hits.append(f"{w}@{line.strip()[:50]}")
    check(f"无被排除的词({p})", not hits, "; ".join(hits[:4]))

# ---------- 6. 机制归属表:三条『归不到⇒删』在位 ----------
notes = core["design-notes.md"]
check("机制归属表存在", "机制归属表" in notes)
for tag in ("J-12", "J-14", "D-5"):
    check(f"『明确不支持』有归因({tag})", re.search(rf"{tag}.*归不到|归不到.*{tag}", notes) is not None)

# ---------- 7. 需求编号连续(只看 §12 本轮新增) ----------
req = read(rel(DOCS, "REQUIREMENTS.md"))
sec12 = req.split("# 附录 §12", 1)[1] if "# 附录 §12" in req else ""
sp12 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec12)})
check("本轮 SP 编号连续(18–33)", sp12 == list(range(18, 34)), f"实得 {sp12}")
check("明确不支持三条入需求(SP-N1…N3)", all(f"SP-N{i}" in req for i in (1, 2, 3)))

# ---------- 8. ADR 编号与索引 ----------
adr_dir = rel(DOCS, "adr")
adrs = sorted(f for f in os.listdir(adr_dir) if re.match(r"^\d{4}-.*\.md$", f))
nums = [int(f[:4]) for f in adrs]
check("ADR 编号连续", nums == list(range(nums[0], nums[0] + len(nums))), f"{nums}")
adr_index = read(rel(adr_dir, "README.md"))
missing_idx = [f for f in adrs if f not in adr_index]
check("每篇 ADR 都在索引里", not missing_idx, f"缺: {missing_idx}")
for f in adrs:
    body = read(rel(adr_dir, f))
    check(f"{f[:4]} 有状态/日期/背景/决策/后果/备选", all(k in body for k in ("状态:", "日期:", "## 背景", "## 决策", "## 后果", "## 备选")))

# ---------- 9. 相对链接完好 ----------
broken = []
for root, dirs, files in os.walk(DOCS):
    if "archive" in root:
        continue
    for f in files:
        if not f.endswith(".md"):
            continue
        fp = os.path.join(root, f)
        for m in re.finditer(r"\]\((\.[^)#]*)(#[^)]*)?\)", read(fp)):
            t = m.group(1)
            if t and not os.path.exists(os.path.normpath(os.path.join(root, t))):
                broken.append(f"{os.path.relpath(fp, ROOT)}->{t}")
check("文档间相对链接无断裂", not broken, "; ".join(broken[:5]))

# ---------- 10. 场景清单含 M 组 ----------
cases_md = read(rel(DOCS, "CASES.md"))
check("CASES.md 含 M 组(用户新给场景)", "## 8. M 组" in cases_md and "M-1" in cases_md and "M-2" in cases_md)
check("CASES.md 含 N 组(覆盖空白场景,真条目)", "## 9. N 组" in cases_md and all(f"N-{i}" in cases_md for i in range(1, 6)))
rename_ctx = re.compile(r"自造|占位|已撤|更正|旧称|不可变|以 CASES|不再使用|撤掉")
lingering = []
for p in ("design/overview.md", "design/design-notes.md", "ROADMAP.md"):
    for line in read(rel(DOCS, p)).splitlines():
        if "L 组" in line and not rename_ctx.search(line):
            lingering.append(f"{p}: {line.strip()[:50]}")
check("自造占位名『L 组』已从现行文档撤掉(仅保留在改名说明里)", not lingering, "; ".join(lingering))

# ---------- 汇总 ----------
w = max(len(n) for n, _, _ in results)
fails = 0
for name, ok, detail in results:
    if not ok:
        fails += 1
    print(f"[{'PASS' if ok else 'FAIL'}] {name:<{w}}  {'' if ok else detail}")
print(f"\n{len(results) - fails}/{len(results)} 通过" + ("" if not fails else f" —— {fails} 项失败"))
sys.exit(1 if fails else 0)
