#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""设计自检 —— 对**设计文档自身**的自动核对(不检查系统实现)。

纪律来源:LESSONS §6 "能力清单这种承诺型元数据,必须有一条自动检查把它钉在实现上,
否则它会退化成'看起来很专业的注释'";体检指标 M1(实现承诺 71% 落空)。
这里把同一条纪律用在设计文档上:每条声明都要被核对,核对不到就是缺陷。

用法:python3 docs/design/selfcheck.py     (在仓库根或 docs/design 下都可)
退出码:0 = 全过;1 = 有 FAIL

检查范围(2026-10-22 起扩展到第二轮):
  · 第一轮:docs/design/{design-notes,decision-table,scenario-matrix,glossary}.md + ADR-0035
  · 第二轮:docs/design/round2/{design-notes,decision-table,scenario-matrix,glossary}.md
    —— 新增检查项见第 11 节(12 条)。
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.abspath(os.path.join(HERE, ".."))
ROOT = os.path.abspath(os.path.join(DOCS, ".."))
R2 = os.path.join("design", "round2")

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
R1_REVS = {f"A{i}" for i in range(1, 17)}
R2_REVS = {f"A{i}" for i in range(17, 24)}
orphan = sorted((declared & R1_REVS) - rev_refs)
check("第一轮修订(A1–A16)都被至少一条案例逼出", not orphan, f"孤儿: {orphan}")
check("案例引用的修订都在修订表里", not (rev_refs - declared), f"缺表: {sorted(rev_refs - declared)}")
check(
    "修订编号连续(A1–A23,第二轮从 A17 起)",
    declared == (R1_REVS | R2_REVS),
    f"实得 {sorted(declared, key=lambda x: int(x[1:]))}",
)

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
r2_core = {}
for p in ("design-notes.md", "decision-table.md", "scenario-matrix.md", "glossary.md"):
    r2_core["round2/" + p] = read(rel(DOCS, R2, p))
core.update(r2_core)
core["handbook"] = read(rel(DOCS, "design", "handbook.md")) if os.path.exists(rel(DOCS, "design", "handbook.md")) else ""
for p, txt in core.items():
    if not txt:
        continue
    has = all(s in txt for s in slots)
    check(f"四槽齐全({p})", has, f"缺 {[s for s in slots if s not in txt]}")
    # "没有第五槽"是**断言**(允许);真的多出第五槽才是问题
    bad = []
    for m in re.finditer(r"第五(个)?槽", txt):
        ctx = txt[max(0, m.start() - 14):m.start()]
        if not re.search(r"没有|不加|不许|无第五|第四|仍?是四", ctx):
            bad.append(ctx[-12:] + "第五槽")
    check(f"没有第五槽({p})", not bad, "; ".join(bad[:3]))

# ---------- 5. 被排除的词不得出现在核心设计里 ----------
# 允许出现在**排除语境**里(讨论"不做"什么):按"小节"与"行内标记"两重判定。
banned = ["保真度", "档位", "覆盖率", "契约五声明", "纯性标签", "证据分档"]
exclusion_sections = re.compile(r"刻意不做|明确排除|被排除|不做什么|禁用|没有\*\*新增")
exclusion_markers = re.compile(
    r"作废|禁用|禁\"|不叫|不复活|不使用|不复用|替代|否决|上一轮|第一轮|旧框架|禁议|"
    r"不新增|不作数|不是|改名|降级为参考|不提供|不承诺|该说什么|无\"|禁止|"
    r"没有|归不到|删|被排除"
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

# ---------- 7. 需求编号连续(只看 §12 本轮新增 + §13 第二轮) ----------
req = read(rel(DOCS, "REQUIREMENTS.md"))
sec12 = req.split("# 附录 §12", 1)[1].split("# 附录 §13", 1)[0] if "# 附录 §12" in req else ""
sec13 = req.split("# 附录 §13", 1)[1] if "# 附录 §13" in req else ""
sp12 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec12)})
check("第一轮 SP 编号连续(18–33)", sp12 == list(range(18, 34)), f"实得 {sp12}")
sp13 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec13)})
check("第二轮 SP 编号连续(34–40)", sp13 == list(range(34, 41)), f"实得 {sp13}")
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

# ---------- 10. 场景清单含 M 组 / N 组 ----------
cases_md = read(rel(DOCS, "CASES.md"))
check("CASES.md 含 M 组(用户新给场景)", "## 8. M 组" in cases_md and "M-1" in cases_md and "M-2" in cases_md)
check("CASES.md 含 N 组(覆盖空白场景,真条目)", "## 9. N 组" in cases_md and all(f"N-{i}" in cases_md for i in range(1, 6)))
rename_ctx = re.compile(r"自造|占位|已撤|更正|旧称|不可变|以 CASES|不再使用|撤掉")
lingering = []
scan_files = [
    "design/overview.md",
    "design/design-notes.md",
    "design/decision-table.md",
    "design/round2/design-notes.md",
    "design/round2/decision-table.md",
    "design/round2/scenario-matrix.md",
    "design/round2/glossary.md",
    "adr/0039-n-group-pressure.md",
    "ROADMAP.md",
]
for p in scan_files:
    for line in read(rel(DOCS, p)).splitlines():
        if "L 组" in line and not rename_ctx.search(line):
            lingering.append(f"{p}: {line.strip()[:50]}")
check("自造占位名『L 组』已从现行文档撤掉(仅保留在改名说明里)", not lingering, "; ".join(lingering))

# ---------- 11. 第二轮(N 组压测)专项检查 ----------
r2_mx = r2_core["round2/scenario-matrix.md"]
r2_notes = r2_core["round2/design-notes.md"]
r2_dt = r2_core["round2/decision-table.md"]
r2_gl = r2_core["round2/glossary.md"]

# 11.1 N-1…N-5 四行齐全
r2_cases = re.split(r"\n### ", r2_mx)[1:]
r2_ids = [b.split("\n", 1)[0].strip().split()[0] for b in r2_cases]
check("第二轮矩阵含 N-1…N-5 五条", r2_ids == [f"N-{i}" for i in range(1, 6)], f"实得 {r2_ids}")
r2_missing = []
for block in r2_cases:
    cid = block.split("\n", 1)[0].strip()
    for mark in "①②③④":
        if f"**{mark}" not in block:
            r2_missing.append(f"{cid}: 缺 {mark}")
check("第二轮每条案例四行齐全", not r2_missing, "; ".join(r2_missing))

# 11.2 裁决三选一 + 分布门槛
r2_kinds = {"原样通过": 0, "改设计后通过": 0, "明确不支持": 0}
r2_bad, r2_no_rev, r2_refs = [], [], set()
for block in r2_cases:
    cid = block.split("\n", 1)[0].strip()
    m = re.search(r"\*\*③ 裁决\*\*: \*\*([^*]+)", block)
    if not m:
        r2_bad.append(cid)
        continue
    kind = m.group(1).strip()
    if kind.startswith("改设计后通过"):
        r2_kinds["改设计后通过"] += 1
        found = re.findall(r"\*\*([A-Z]\d+)\*\*", block)
        r2_refs.update(found)
        if not found:
            r2_no_rev.append(cid)
    elif kind.startswith("原样通过"):
        r2_kinds["原样通过"] += 1
    elif kind.startswith("明确不支持"):
        r2_kinds["明确不支持"] += 1
    else:
        r2_bad.append(f"{cid}:'{kind}'")
r2_total = sum(r2_kinds.values())
check("第二轮裁决值都在三选一之内", not r2_bad, "; ".join(r2_bad))
check("第二轮每个『改设计后通过』都指到 A17–A23", not r2_no_rev, "; ".join(r2_no_rev))
check(
    "第二轮分布门槛(原样≤50% / 改设计≥25% / 不支持≤25%)",
    r2_kinds["原样通过"] <= r2_total / 2
    and r2_kinds["改设计后通过"] >= r2_total / 4
    and r2_kinds["明确不支持"] <= r2_total / 4,
    f"{r2_kinds}",
)

# 11.3 A17–A23 无孤儿(每一处都被至少一条 N 组案例逼出)
check(
    "第二轮修订(A17–A23)都被至少一条 N 组案例逼出",
    not (R2_REVS - r2_refs),
    f"孤儿: {sorted(R2_REVS - r2_refs)}",
)
check("第二轮案例只引用 A17–A23", not (r2_refs - R2_REVS), f"越界: {sorted(r2_refs - R2_REVS)}")

# 11.4 旧能力需求 C-1…C-9 逐条有裁决(41 条)
req2 = req.split("## 2. 能力需求", 1)[1].split("## 3. 硬约束", 1)[0]
req_ids = re.findall(r"(?:\*\*)?(C-\d+\.\d+)(?:\*\*)?", req2)
r2_ids_table = re.findall(r"^\| \*\*(C-\d+\.\d+)\*\*", r2_mx, re.M)
check("旧能力需求条目数 = 41", len(req_ids) == 41, f"实得 {len(req_ids)}")
check("第二轮逐条裁决覆盖全部旧需求", sorted(set(req_ids)) == sorted(set(r2_ids_table)), f"差: {sorted(set(req_ids) ^ set(r2_ids_table))}")
check("第二轮逐条裁决无重复", len(r2_ids_table) == len(set(r2_ids_table)), f"实得 {len(r2_ids_table)}")
disp = [l.split("|")[2].strip().strip("*") for l in r2_mx.splitlines() if re.match(r"^\| \*\*C-\d+\.\d+\*\*", l)]
check(
    "旧需求裁决只取四种(保留/细化/推翻/悬置)",
    all(d.startswith(("保留", "细化", "推翻", "悬置")) for d in disp),
    f"越界: {[d for d in disp if not d.startswith(('保留', '细化', '推翻', '悬置'))][:3]}",
)

# 11.5 第二轮决策表 S15–S21 每行四列非空
s_rows = re.findall(r"^\| \*\*(S\d+)\*\* \|.*$", r2_dt, re.M)
check("第二轮决策表覆盖 S15–S21", set(s_rows) == {f"S{i}" for i in range(15, 22)}, f"实得 {sorted(set(s_rows))}")
thin2 = []
for line in r2_dt.splitlines():
    if re.match(r"^\| \*\*S\d+\*\* \|", line):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or any(not c for c in cells):
            thin2.append(cells[0] if cells else line[:20])
check("S15–S21 每行都有 答案/约束/代价/场景", not thin2, "; ".join(thin2))

# 11.6 本轮要收的 7 条未决逐条有处置(U-6 已由 ADR-0036 闭合,不在本轮清单内)
u_missing = []
for u in (1, 2, 3, 4, 5, 7, 8):
    pat = re.compile(rf"^\| \*\*U-{u}\*\* \|.*$", re.M)
    line = pat.search(r2_notes)
    if not line or not re.search(r"收口|悬置|推翻", line.group(0)):
        u_missing.append(f"U-{u}")
check("本轮 7 条未决(U-1…U-5、U-7、U-8)逐条有处置", not u_missing, "; ".join(u_missing))

# 11.7 ADR-0039 在位;ADR-0038 状态已改
adr39 = read(rel(adr_dir, "0039-n-group-pressure.md"))
check("ADR-0039 存在且状态合法", "状态:Accepted" in adr39 or "状态:Superseded" in adr39)
adr38 = read(rel(adr_dir, "0038-no-locks-no-data-races.md"))
check("ADR-0038 状态 = Superseded by 0039", re.search(r"^- 状态:.*Superseded by 0039", adr38, re.M) is not None)
check("ADR-0038 正文未被改动(仍有主结论三件套)", all(k in adr38 for k in ("锁没有对象", "通信点", "空间内的数据竞争在构造上就不可能发生")))

# 11.8 第二轮术语表:每个新词/改动词都被用上(只取 §1 与 §2 两张表)
gl_terms_part = r2_gl.split("## 3.")[0]
terms = re.findall(r"^\| \*\*(.+?)\*\* \| ", gl_terms_part, re.M)
corpus = r2_notes + r2_dt + r2_mx
unused = [t for t in terms if t not in corpus]
check("第二轮术语表里的每个词都在第二轮文档中被用上", not unused, "; ".join(unused[:5]))

# 11.9 第二轮只新增 1 条机制(防"一轮加一串")
rows = [l for l in r2_dt.splitlines() if re.match(r"^\| \*\*A\d+\*\* \|", l)]
mech_rows = [l for l in rows if "新机制" in l.split("|")[-2]]
new_mech = [re.match(r"^\| \*\*(A\d+)\*\*", l).group(1) for l in mech_rows if "唯一新机制" in l]
check("第二轮新增机制恰好 1 条(A22)", new_mech == ["A22"], f"实得 {new_mech}")

# 11.10 硬约束 5 条逐条有处置
hard = re.findall(r"^\| ([1-5]) \| \*\*(.+?)\*\* \| .*?\*\*(守住[^|*]*|被推翻[^|*]*)\*\*", r2_notes, re.M)
check("N 组 5 条硬约束逐条有处置", len(hard) == 5, f"实得 {len(hard)}")

# 11.11 人话手册:覆盖全部场景条目,并把"没讨论的"写明
hb_path = rel(DOCS, "design", "handbook.md")
check("人话手册存在", os.path.exists(hb_path))
if os.path.exists(hb_path):
    hb = read(hb_path)
    for sec in ("## 4. 场景总表", "## 6. 明确不支持", "## 7. 还有哪些边界", "## 8. 未讨论的场景"):
        check(f"人话手册含章节『{sec.strip('# ')}』", sec in hb)
    # 场景覆盖:CASES.md 里的每个组号都要在手册里出现
    groups = {"A": 4, "B": 5, "C": 4, "D": 5, "E": 5, "F": 5, "G": 5, "H": 5, "I": 5,
              "J": 14, "K": 3, "M": 2, "N": 5}
    hb_missing = [f"{g}-{i}" for g, n in groups.items() for i in range(1, n + 1) if f"**{g}-{i}**" not in hb]
    check("人话手册覆盖全部 43+ 组场景条目", not hb_missing, "; ".join(hb_missing[:8]))
    probe_missing = [f"C2-B{i}" for i in range(1, 10) if f"**C2-B{i}**" not in hb]
    check("人话手册覆盖 9 条缺陷探针", not probe_missing, "; ".join(probe_missing))
    metric_missing = [f"M{i}" for i in range(1, 6) if f"**M{i}**" not in hb]
    check("人话手册覆盖 5 条体检指标", not metric_missing, "; ".join(metric_missing))
    # 辅案例 27 条:手册里要么逐条列出,要么在"未讨论"里点名
    sec22 = hb.split("### 8.2")[1].split("### 8.3")[0] if "### 8.2" in hb else ""
    aux = set()
    for line in sec22.splitlines():
        if line.startswith("|"):
            for cell in line.strip().strip("|").split("|"):
                if cell.strip().isdigit():
                    aux.add(int(cell.strip()))
    check("人话手册点名 27 条辅案例(在未讨论一节)", set(range(1, 28)) <= aux, f"缺 {sorted(set(range(1, 28)) - aux)}")
    # A–I 组 43 条:压过的(§4.3)+ 没压的(§8.1)= 43,且不重不漏
    def _ids(section):
        return re.findall(r"^\| \*\*(.+?)\*\*", section, re.M)

    s43 = hb.split("### 4.3")[1].split("### 4.4")[0] if "### 4.3" in hb else ""
    s81 = hb.split("### 8.1")[1].split("### 8.2")[0] if "### 8.1" in hb else ""
    pressed, unpressed = set(_ids(s43)), set(_ids(s81))
    ai_all = {f"{g}-{i}" for g, n in {"A": 4, "B": 5, "C": 4, "D": 5, "E": 5, "F": 5, "G": 5, "H": 5, "I": 5}.items() for i in range(1, n + 1)}
    check(
        "人话手册:A–I 43 条 = 压过 19 + 没压 24(不重不漏)",
        (pressed | unpressed) == ai_all and not (pressed & unpressed) and len(pressed) == 19 and len(unpressed) == 24,
        f"压过 {len(pressed)} / 没压 {len(unpressed)} / 交叠 {sorted(pressed & unpressed)}",
    )

# 11.12 施工路线:存在、含切换判据、含证伪测试清单
ip_path = rel(DOCS, "design", "implementation-plan.md")
check("施工路线文档存在", os.path.exists(ip_path))
if os.path.exists(ip_path):
    ip = read(ip_path)
    for sec in ("## 1. 切换判据", "## 2. 开工前必须定死", "## 4. 里程碑顺序", "## 5. 必须被实现证伪"):
        check(f"施工路线含章节『{sec.strip('# ')}』", sec in ip)
    sec5 = ip.split("## 5. 必须被实现证伪")[1].split("## 6.")[0] if "## 5. 必须被实现证伪" in ip else ""
    n_tests = len(re.findall(r"^\| \d+ \| \*\*", sec5, re.M))
    check("施工路线给出 10 条证伪测试", n_tests == 10, f"实得 {n_tests}")
    check("施工路线标出 U-4/U-5 留成必填、不许写默认值", "U-4" in ip and "必填" in ip)
    check("施工路线标出检查层不许顺手加厚", "检查层" in ip and "未决" in ip)

# 11.13 可施工规格(M0):存在、含四段、算法与不变量齐全
sp_path = rel(DOCS, "design", "implementation-spec.md")
check("可施工规格文档存在", os.path.exists(sp_path))
if os.path.exists(sp_path):
    sp = read(sp_path)
    for sec in ("# §1 预期实现的效果", "# §2 整体系统结构", "# §3 核心数据结构", "# §4 核心算法", "# §5 实现期必须守住的不变量"):
        check(f"可施工规格含章节『{sec.strip('# §')}』", sec in sp)
    algos = re.findall(r"^## A-(\d+) ", sp, re.M)
    check("可施工规格给出 16 个核心算法", len(algos) == 16, f"实得 {len(algos)}")
    inv = re.findall(r"^\| (\d+) \| .+? \| .+? \|$", sp.split("# §5 实现期必须守住的不变量")[1].split("# §6")[0], re.M)
    check("可施工规格给出 16 条实现期不变量", len(inv) == 16, f"实得 {len(inv)}")
    check("可施工规格标明 U-4/U-5 不许写默认值", "不许写默认值" in sp)
    check("可施工规格含可追溯表(每条设计结论落在哪)", "可追溯" in sp and "A19" in sp)

# 11.14 系统解剖:空间/定义的表示、范围、限制、接口齐全
an_path = rel(DOCS, "design", "system-anatomy.md")
check("系统解剖文档存在", os.path.exists(an_path))
if os.path.exists(an_path):
    an = read(an_path)
    for sec in ("# §1 最大的两个对象", "# §2 空间", "# §3 定义层", "# §4 接口层", "# §5 状态与时间", "# §6 并行层", "# §7 证据层", "# §8 大层次总表", "# §9 限制总表"):
        check(f"系统解剖含章节『{sec.strip('# §')}』", sec in an)
    check("系统解剖给出 Space/Run 分离", "Space" in an and "Run(一次运行" in an)
    check("系统解剖写出空间的范围与限制", "空间的范围" in an and "空间的四条硬限制" in an)
    check("系统解剖写出五段定义的字段", all(k in an for k in ("成员段", "函数段", "属性段", "判据段", "设置段")))
    check("系统解剖写出三个动作的接口", all(k in an for k in ("推进一步", "求接触", "出判定")))
    check("系统解剖写出扩展 ABI 两个时机", "装载期" in an and "运行期" in an and "扩展 ABI" in an)
    check("系统解剖含大层次总表与限制总表", "大层次总表" in an and "限制总表" in an)

# 11.15 文档地图:存在、登记了设计目录下每一个 .md
map_path = rel(DOCS, "design", "README.md")
check("设计文档地图存在", os.path.exists(map_path))
if os.path.exists(map_path):
    dmap = read(map_path)
    design_files = []
    for root, dirs, files in os.walk(rel(DOCS, "design")):
        for f in files:
            if f.endswith(".md"):
                relp = os.path.relpath(os.path.join(root, f), rel(DOCS, "design"))
                design_files.append(relp.replace(os.sep, "/"))
    unregistered = sorted(f for f in design_files if f != "README.md" and f"({f})" not in dmap and f"/{f}" not in dmap)
    check("文档地图登记了 design/ 下的每个 .md", not unregistered, f"漏登记: {unregistered}")
    for sec in ("## 1. 按读者选文档", "## 2. 文档地图", "## 3. 事实的唯一真源", "## 4. 四篇", "## 5. 改动规则"):
        check(f"文档地图含章节『{sec.strip('# ')}』", sec in dmap)

# 11.16 活提示词:存在、有结构;且至少有一个
pr_dir = rel(os.path.dirname(DOCS), "prompts", "design")
active = sorted(f for f in os.listdir(pr_dir) if f.endswith(".md") and f != "README.md")
check("prompts/design/ 里有待投喂的提示词", bool(active), f"实得 {active}")
for f in active:
    body = read(rel(pr_dir, f))
    for sec in ("【0. 输入与铁律】", "【6. 完成判据】", "【7. 不要做】"):
        check(f"提示词 {f} 含{sec}", sec in body)

# ---------- 12. M1 实现:文档与实现都在位 ----------
_m1_path = rel(DOCS, "design", "implementation-m1.md")
check("M1 实现文档存在", os.path.exists(_m1_path))
if os.path.exists(_m1_path):
    _m1 = read(_m1_path)
    check("M1 实现文档含 T0 三个决定", all(k in _m1 for k in ("T0", "语言与目录布局", "数值与单位表示", "状态存储布局")))
    check("M1 实现文档含 16 条不变量自查表", "16 条不变量的逐条自查" in _m1 and "怎么守住的" in _m1)
    check("M1 实现文档含 10 条承诺的可验/不可验交代", "证伪测试" in _m1 and "本轮验不了" in _m1)
    check("M1 实现文档写明与设计是否一致", "与设计不一致的地方" in _m1 and "ADR-0040" in _m1)

# ⚠ 2026-10-23(M2-C 纯 Rust 化):Python 内核与 Python 测试**已删除** ⇒ 这里检查它们**不在**。
_repo = os.path.dirname(DOCS)
for _gone in ("kernel", "tests"):
    check(f"Python 目录 {_gone}/ 已退役(不该存在)",
          not os.path.isdir(os.path.join(_repo, _gone)))

# 实现树里**不许再有 Python**(docs/ 下的归档与本自检脚本除外 —— 它们是文档,不是实现)。
_py_left = []
for _dir, _subdirs, _files in os.walk(_repo):
    _subdirs[:] = [d for d in _subdirs
                   if d not in (".git", "target", "docs", "dl", "viewer", "__pycache__")]
    for _f in _files:
        if _f.endswith(".py"):
            _py_left.append(os.path.relpath(os.path.join(_dir, _f), _repo))
check("实现树里没有 Python 实现", not _py_left, f"实得 {_py_left}")

# ---------- 13. M1-R(Rust 内核竖切)在位 ----------
_repo = os.path.dirname(DOCS)

_conf = os.path.join(_repo, "conformance")
check("语言中立验收套件目录存在", os.path.isdir(_conf))
if os.path.isdir(_conf):
    for _need in ("README.md", "envelope.md", "fixtures.md", "tools/traceability.md"):
        check(f"验收套件 {_need} 在位", os.path.exists(os.path.join(_conf, _need)))
    check("验收套件有快照目录", os.path.isdir(os.path.join(_conf, "snapshots")))
    _cases = [f for f in os.listdir(os.path.join(_conf, "cases")) if f.endswith(".json")]
    check("验收套件有用例集(≥ 70 个)", len(_cases) >= 70, f"实得 {len(_cases)}")
    for _gone in ("run.py", "fixtures_py.py", "adapters", "tools/gen_cases.py"):
        check(f"Python 产物 {_gone} 已退役(不该存在)",
              not os.path.exists(os.path.join(_conf, _gone)))
    _trace = read(os.path.join(_conf, "tools", "traceability.md"))
    check("对照表覆盖迁移前的 135 条单元测试", "135" in _trace and "合计" in _trace)
    check("对照表登记了 Rust 单元测试", "Rust 单元测试" in _trace and "已移植到 Rust 单元测试" in _trace)
    _abi_words = []
    _hdr = os.path.join(_repo, "kernel-rs", "include", "simspace_ext.h")
    if os.path.exists(_hdr):
        _hdr_text = read(_hdr)
        for _w in ("lock", "mutex", "acquire", "release", "wait("):
            if _w in _hdr_text.lower():
                _abi_words.append(_w)
    check("C ABI 头里没有锁/获取/释放", not _abi_words, f"出现: {_abi_words}")

_rs = os.path.join(_repo, "kernel-rs")
check("Rust 内核目录存在", os.path.isdir(_rs))
if os.path.isdir(_rs):
    check("Rust 内核有 Cargo.toml", os.path.exists(os.path.join(_rs, "Cargo.toml")))
    check("Rust 内核有稳定 C ABI 头", os.path.exists(os.path.join(_rs, "include", "simspace_ext.h")))
    _src = os.path.join(_rs, "src")
    if os.path.isdir(_src):
        _mods = sorted(f for f in os.listdir(_src) if f.endswith(".rs"))
        for _need in ("main.rs", "loader.rs", "graph.rs", "state.rs", "runtime.rs",
                      "criteria.rs", "contact.rs", "records.rs", "ext.rs", "fixtures.rs"):
            check(f"Rust 内核模块 {_need} 在位", _need in _mods, f"实得 {_mods}")
        _cargo = read(os.path.join(_rs, "Cargo.toml"))
        _dep = _cargo.split("[dependencies]", 1)
        _dep_body = _dep[1].split("[", 1)[0].strip() if len(_dep) > 1 else ""
        check("Rust 内核没有第三方依赖(依赖段为空)", bool(_dep) and not _dep_body,
              f"依赖段: {_dep_body!r}")
    _r1 = os.path.join(DOCS, "design", "implementation-r1.md")
    check("M1-R 实现文档存在", os.path.exists(_r1))
    if os.path.exists(_r1):
        _r1_text = read(_r1)
        check("M1-R 文档含 T0 三个落地决定",
              all(k in _r1_text for k in ("工具链怎么进容器", "C ABI 的形状", "数值与状态布局")))
        check("M1-R 文档写明性能差距(不放水)", "性能差距" in _r1_text and "未达标" in _r1_text)
        # 差分对拍的**规模不写死** —— 跟着套件走(用例数会变;写死就会漂)。
        # 查的是"文档里登记了一次**自洽的**差分对拍结果"。
        _m = re.search(r"差分对拍 python_ref ↔ rust_kernel:(\d+)/(\d+) 一致", _r1_text)
        check("M1-R 文档登记了差分对拍结果", bool(_m) and _m.group(1) == _m.group(2),
              "应有一行 '差分对拍 python_ref ↔ rust_kernel:N/N 一致'")

# ---------- 14. M2(批量台账)在位 ----------
_m2_path = rel(DOCS, "design", "implementation-m2.md")
check("M2 实现文档存在", os.path.exists(_m2_path))
if os.path.exists(_m2_path):
    _m2 = read(_m2_path)
    check("M2 文档含 T0 三个落地决定",
          all(k in _m2 for k in ("决定一:参数覆盖", "决定二:批量台账", "决定三:变体之间")))
    check("M2 文档写明台账是索引不是总判断", "台账是索引,不是总判断" in _m2)
    check("M2 文档写明未判到 ≠ 不成立", "未判到 ≠ 不成立" in _m2)
    check("M2 文档写明性能差距(不放水)", "性能实测" in _m2 and "不放水" in _m2)
    check("M2 文档写明 I-11/I-12/I-13 为什么未覆盖",
          all(k in _m2 for k in ("I-11", "I-12", "I-13")) and "未覆盖" in _m2)
    _m2m = re.search(r"差分对拍 python_ref ↔ rust_kernel:(\d+)/(\d+) 一致", _m2)
    check("M2 文档登记了差分对拍结果", bool(_m2m) and _m2m.group(1) == _m2m.group(2),
          "应有一行 '差分对拍 python_ref ↔ rust_kernel:N/N 一致'")

if os.path.isdir(_conf):
    check("验收套件有用例集(≥ 85 个)", len(_cases) >= 85, f"实得 {len(_cases)}")
    check("验收套件有批量台账用例", any("m2-" in name for name in _cases),
          "至少要有一个 m2-* 用例")
    _env = read(os.path.join(_conf, "envelope.md"))
    check("信封契约写明 params 是装载期覆盖",
          "装载期参数覆盖" in _env and "只进出处" not in _env)
    check("信封契约写明 ledger 探针", "ledger" in _env and "批量台账" in _env)
    check("信封契约写明 hot_loop 探针", "hot_loop" in _env and "只量子步循环" in _env)
    _runner = read(os.path.join(_repo, "kernel-rs", "src", "bin", "conformance", "matcher.rs"))
    check("跑测器有『错误明细逐字段钉住』的常设检查",
          "check_error_detail" in _runner and "ERROR_FIELDS" in _runner)

# ⚠ M2-C:Python 内核已退役 ⇒ 只查 Rust 侧(下面两条)。
_rs2 = os.path.join(os.path.dirname(DOCS), "kernel-rs")
if os.path.isdir(_rs2):
    _rloader = read(os.path.join(_rs2, "src", "loader.rs"))
    check("Rust 内核有装载期覆盖", "apply_overrides" in _rloader and "OVERRIDE_BAD_KEY" in _rloader)
    _rdefs = read(os.path.join(_rs2, "src", "definitions.rs"))
    check("Rust 内核的依赖图是共享的(Arc)", "Arc<crate::graph::DependencyGraph>" in _rdefs)
    _renv = read(os.path.join(_rs2, "src", "envelope.rs"))
    check("Rust 内核有批量台账探针", "ledger" in _renv and "run_batch" in _renv)

# ---------- 15. M2-C(纯 Rust 化清理计划)在位 ----------
_cleanup_path = rel(DOCS, "design", "cleanup-rust-only.md")
check("M2-C 清理计划文档存在", os.path.exists(_cleanup_path))
if os.path.exists(_cleanup_path):
    _cleanup = read(_cleanup_path)
    check("清理计划写明『先补能力,再删实现』",
          "先补能力,再删实现" in _cleanup and "顺序不能反" in _cleanup)
    check("清理计划写明删之前必须做的三件事",
          all(k in _cleanup for k in ("快照层", "白盒", "生成器")))
    check("清理计划写明删之后的验证能力变化",
          "验证能力的变化" in _cleanup and "独立第二意见" in _cleanup)
    check("清理计划有闸门与回填清单",
          "闸门" in _cleanup and "文档回填清单" in _cleanup)

# ---------- 15b. M2-C 已落成:快照齐 · 无 Python 内核 · 跑测器在 Rust ----------
_conf2 = os.path.join(_repo, "conformance")
_rs3 = os.path.join(_repo, "kernel-rs")
if os.path.isdir(_conf2):
    _cases2 = sorted(f for f in os.listdir(os.path.join(_conf2, "cases")) if f.endswith(".json"))
    _snaps = sorted(f for f in os.listdir(os.path.join(_conf2, "snapshots")) if f.endswith(".json")) \
        if os.path.isdir(os.path.join(_conf2, "snapshots")) else []
    check("快照齐(与用例一一对应)", len(_snaps) == len(_cases2) and len(_snaps) > 0,
          f"实得 用例 {len(_cases2)} 个 / 快照 {len(_snaps)} 个")
    _missing = [c for c in _cases2 if not os.path.exists(os.path.join(_conf2, "snapshots", c))]
    check("每个用例都有快照", not _missing, f"缺: {_missing[:5]}")
    _env2 = read(os.path.join(_conf2, "envelope.md"))
    check("信封契约登记了快照层", "快照层" in _env2 and "VOLATILE_PATHS" in _env2)
if os.path.isdir(_rs3):
    _runner2 = os.path.join(_rs3, "src", "bin", "conformance.rs")
    _gen2 = os.path.join(_rs3, "src", "bin", "gen_cases.rs")
    check("跑测器在 Rust", os.path.exists(_runner2))
    check("用例生成器在 Rust", os.path.exists(_gen2))
    if os.path.exists(_runner2):
        _rt = read(_runner2)
        check("旧命令(--adapter / --diff)明确报错『已移除』",
              "已移除" in _rt and "--adapter" in _rt and "--diff" in _rt)
    _scen = os.path.join(_rs3, "src", "scenario.rs")
    check("M-1 定义构造器在 Rust", os.path.exists(_scen))

# ---------- 16. 文档里记录的自检项数必须与实际一致(防止"承诺型元数据"漂移) ----------
# (放在最后:它数的是**全部**检查项)
_n = len(results) + 1  # 加上本项自己
_ov = read(rel(DOCS, "design", "overview.md"))
check(
    f"overview.md 记录的自检项数与实际一致({_n})",
    f"**{_n}/{_n} 通过**" in _ov,
    f"overview.md 里应出现 **{_n}/{_n} 通过**",
)

# ---------- 汇总 ----------
w = max(len(n) for n, _, _ in results)
fails = 0
for name, ok, detail in results:
    if not ok:
        fails += 1
    print(f"[{'PASS' if ok else 'FAIL'}] {name:<{w}}  {'' if ok else detail}")
print(f"\n{len(results) - fails}/{len(results)} 通过" + ("" if not fails else f" —— {fails} 项失败"))
sys.exit(1 if fails else 0)
