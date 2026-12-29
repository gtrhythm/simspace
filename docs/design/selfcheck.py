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
import json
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
sec13 = req.split("# 附录 §13", 1)[1].split("# 附录 §14", 1)[0] if "# 附录 §13" in req else ""
sp12 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec12)})
check("第一轮 SP 编号连续(18–33)", sp12 == list(range(18, 34)), f"实得 {sp12}")
sp13 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec13)})
check("第二轮 SP 编号连续(34–40)", sp13 == list(range(34, 41)), f"实得 {sp13}")
sec14 = req.split("# 附录 §14", 1)[1].split("# 附录 §15", 1)[0] if "# 附录 §14" in req else ""
sp14 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec14)})
check("第三轮 SP 编号连续(41–47)", sp14 == list(range(41, 48)), f"实得 {sp14}")
check("视觉层没有新增系统概念(六类/三动作/四槽/归属键)",
      all(k in sec14 for k in ("六类", "三动作", "四槽", "归属键")))
check("视觉层的诚实边界在册(B-1…B-5)", all(f"**B-{i}**" in sec14 for i in range(1, 6)))
_cases = read(rel(DOCS, "CASES.md"))
check("V 组案例入册(6 条)", len(re.findall(r"\*\*V-\d\*\*", _cases)) == 6,
      f"实得 {len(re.findall(r'[*][*]V-[0-9][*][*]', _cases))}")
check("明确不支持三条入需求(SP-N1…N3)", all(f"SP-N{i}" in req for i in (1, 2, 3)))

# ---------- 7b. 第四轮(§15 引擎渲染接入与训练数据底座) ----------
sec15 = req.split("# 附录 §15", 1)[1] if "# 附录 §15" in req else ""
check("第四轮 §15 在册", bool(sec15.strip()))
sp15 = sorted({int(x) for x in re.findall(r"\*\*SP-(\d+)\*\*", sec15)})
check("第四轮 SP 编号连续(48–63 + 54b)", sp15 == list(range(48, 64)) and 54 in sp15, f"实得 {sp15}")
check("第四轮声明了观测灵敏度可测(SP-54b)", "SP-54b" in sec15 and "灵敏度" in sec15)
check("第四轮没有新增系统概念(六类/三动作/四槽/归属键)",
      all(k in sec15 for k in ("六类", "三动作", "四槽", "归属键")))
check("第四轮的诚实边界在册(B-6…B-14)", all(f"**B-{i}**" in sec15 for i in range(6, 15)))
check("第四轮声明了材质绑定在视觉层(SP-55)", "SP-55" in sec15 and "视觉层" in sec15)
check("第四轮声明了光源是观测声明(SP-56)", "SP-56" in sec15)
check("第四轮声明了样本自带观测尺度(SP-57)", "SP-57" in sec15 and "像素尺度" in sec15)
check("第四轮声明了样本质量闸门(SP-58)", "SP-58" in sec15 and "identical_to_prev" in sec15)
check("第四轮声明了渲染后端可替换(SP-59)", "SP-59" in sec15 and "后端" in sec15)
check("第四轮声明引擎物理不接(SP-48)", "SP-48" in sec15 and "引擎自带的那套物理一律不接" in sec15)
check("第四轮声明观测器一般化(SP-50)", "SP-50" in sec15)
check("第四轮声明运行与存储分离(SP-51)", "SP-51" in sec15 and "round-trip" in sec15)
check("第四轮声明自改观测不发强标签(SP-52)", "SP-52" in sec15 and "强标签" in sec15)
_w_ids = sorted({int(x) for x in re.findall(r"\*\*W-(\d+)\*\*", _cases)})
check("W 组案例入册(13 条 · W-1…W-13)", _w_ids == list(range(1, 14)), f"实得 {_w_ids}")
check("第四轮声明了动态几何(SP-53)", "SP-53" in sec15 and "动态几何" in sec15)
check("第四轮声明了真实度旋钮只改观测(SP-54)", "SP-54" in sec15 and "只改观测" in sec15)
check("W 组七条硬约束在册", _cases.count("### W 组对设计的硬性约束") == 1
      and "引擎的物理一律不接" in _cases and "观测方污染的样本不发强标签" in _cases)
check("第四轮未决 U11 / U13 已收口", "**U11**" in sec15 and "已决(2026-11-19)" in sec15
      and "**U13**" in sec15 and "ADR-0048" in sec15)
check("第四轮新增未决 U14–U16 在册", all(f"**U{i}**" in sec15 for i in (14, 15, 16)))
check("第一版路线已定为 C′(自研光栅化)", "C′" in sec15 and "零第三方依赖" in sec15)
# ---------- 7c. U13 收口:ADR-0048 与 0047 的状态行 ----------
_adr_dir = rel(DOCS, "adr")
_a47 = os.path.join(_adr_dir, "0047-storage-layers-and-binary-record-format.md")
_a48 = os.path.join(_adr_dir, "0048-frame-length-and-variable-resolution.md")
check("ADR-0048 在位", os.path.exists(_a48))
if os.path.exists(_a48):
    _t48 = read(_a48)
    check("ADR-0048 六键齐全", all(k in _t48 for k in ("状态:", "日期:", "## 背景", "## 决策", "## 后果", "## 备选")))
    check("ADR-0048 讲了帧表自带 offset/len", "offset" in _t48 and "len" in _t48)
    check("ADR-0048 明说对 0047 的处置", "0047" in _t48)
if os.path.exists(_a47):
    _t47 = read(_a47)
    check("ADR-0047 状态行已标被 0048 细化", re.search(r"^- 状态:.*0048", _t47, re.M) is not None)
_sf = os.path.join(os.path.dirname(DOCS), "conformance", "store-format.md")
check("存储格式规范在位", os.path.exists(_sf))
if os.path.exists(_sf):
    _tsf = read(_sf)
    check("存储规范已按 ADR-0048 改口径(帧表自带 offset/len)", "offset" in _tsf and "frame_len" in _tsf)
    check("存储规范说明段内定长只是快路径", "快路径" in _tsf or "优化" in _tsf)
_pf = rel(DOCS, "design", "c-prime-rasterizer-feasibility.md")
check("C′ 可行性评估在位", os.path.exists(_pf))
if os.path.exists(_pf):
    _tpf = read(_pf)
    check("C′ 评估给了放弃判据", "放弃判据" in _tpf)
    check("C′ 评估指到真实代码", "visual_model" in _tpf and "le_video" in _tpf)
# ---------- 7d. 观测侧竖切实现轮:三个二进制在位 + 检查清单是实测记录 ----------
# ★ 渲染侧的程序现在住在 **renderkit** crate 里(组件化:内核只管物理)⇒
#   观测侧竖切二进制在位要**两个包里都查**。
_rs_bin = rel(os.path.dirname(DOCS), "kernel-rs", "src", "bin")
_rk_bin = rel(os.path.dirname(DOCS), "renderkit", "src", "bin")
for _b in ("cprime_raster.rs", "frame_pack.rs", "store_roundtrip.rs"):
    _found = os.path.exists(os.path.join(_rs_bin, _b)) or os.path.exists(os.path.join(_rk_bin, _b))
    check(f"观测侧竖切二进制在位({_b})", _found)
_sc = os.path.join(os.path.dirname(DOCS), "conformance", "store-checks.md")
check("产物形态检查清单在位", os.path.exists(_sc))
if os.path.exists(_sc):
    _tsc = read(_sc)
    check("检查清单 C1–C9 齐全", all(f"C{i}" in _tsc for i in range(1, 10)))
    check("检查清单写明复跑方法", "复跑方法" in _tsc)
    check("检查清单的诚实表是实测记录", "已实测通过" in _tsc)
    check("检查清单列了本轮没做的", "没做" in _tsc)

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
# ★ 分两类,**不许混**:
#   ① **真断链** —— 目标本该入库却不在 ⇒ 判红
#   ② **工作区产物链接** —— 目标在 media/ plugins/ examples/ artifacts/ 等**产物目录**
#      (按体例不入版本控制)⇒ 仓内必然没有 ⇒ 公开仓里是 404。
#      ⇒ 不判红,但**必须计数并登记**(§3.1)⇒ 悄悄新增一条却不登记 ⇒ 判红。
#   ⇒ ★ 这里原来兜底到硬编码的 `/opt/simspace`(会话工作区):本地有那个路径 ⇒
#     "看起来没断";**CI 上没有 ⇒ 判红**(实测踩过:GitHub Actions 首个 run 就挂在这条)。
#     兜底路径是**机器特定的**,不能当判据 ⇒ 改成分类 + 登记。
broken = []
prod_links = []
_PROD_DIRS = ("media", "plugins", "examples", "artifacts")
for root, dirs, files in os.walk(DOCS):
    if "archive" in root:
        continue
    for f in files:
        if not f.endswith(".md"):
            continue
        fp = os.path.join(root, f)
        for m in re.finditer(r"\]\((\.[^)#]*)(#[^)]*)?\)", read(fp)):
            t = m.group(1)
            if not t:
                continue
            tgt = os.path.normpath(os.path.join(root, t))
            rel_t = os.path.relpath(tgt, ROOT)
            # ★ 分类**只看路径**,不问文件系统:产物目录按体例**永不入版本控制**
            #   ⇒ 链接指到那儿就是产物链接,无论本机工作区里它存不存在。
            #   (早先先问"文件在不在"再分类 ⇒ 本地 artifacts/ 有 2.9 GB ⇒ 少算一条,
            #    干净检出里没有 ⇒ 多算一条 ⇒ 同一份代码两处数不同 ⇒ 判据本身不可靠。)
            if rel_t.split(os.sep)[0] in _PROD_DIRS:
                prod_links.append(f"{os.path.relpath(fp, ROOT)}->{t}")
                continue
            if not os.path.exists(tgt):
                broken.append(f"{os.path.relpath(fp, ROOT)}->{t}")
check("文档间相对链接无断裂", not broken, "; ".join(broken[:5]))
# 产物链接不许静默:数必须与 §3.1 登记的一致(新增一条却没登记 ⇒ 判红)
_rd_links = read(rel(DOCS, "design", "README.md"))
check("★ 工作区产物链接数 = §3.1 登记的(%d 条)" % len(prod_links),
      "**%d**" % len(prod_links) in _rd_links and "工作区产物链接" in _rd_links,
      "§3.1 里应登记 **%d** 条工作区产物链接(公开仓里它们是 404)" % len(prod_links))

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

# 实现树里**不许再有 Python 实现**(docs/ 下的归档与本自检脚本除外 —— 它们是文档,不是实现)。
#
# ⚠ 2026-11-04(S14):`tools/` **豁免** —— 那一目录里放的是**测量与回归脚本**
#   (`contact_bench.py` 接触候选四象限/规模扫描 · `regress_apps.py` 跨仓只读回归),
#   **不是内核实现**:它们不定义语义、不参与运行期,只**跑**已编译的内核并比结果。
#   M2-C 的意图是"**不许有第二个内核实现**"⇒ 豁免的是"脚本",不是"实现"。
#   ⇒ `tools/` 之外**一处 Python 都不许有**(包括 `kernel/` · `tests/` · 任何子目录)。
_py_left = []
for _dir, _subdirs, _files in os.walk(_repo):
    _subdirs[:] = [d for d in _subdirs
                   if d not in (".git", "target", "docs", "dl", "viewer",
                                "__pycache__", "tools")]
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

# ---------- 16b. M2-D(词汇够不够用的实测 + 演练集 + 手册)在位 ----------
_expr = rel(DOCS, "design", "expression-matrix.md")
check("表达力矩阵文档存在", os.path.exists(_expr))
_cases_dir = os.path.join(_repo, "conformance", "cases")
_case_files = sorted(f for f in os.listdir(_cases_dir) if f.endswith(".json"))
_case_ids = set(f[:-5] for f in _case_files)
# 套件里真实存在的**错误码**:装载期在 `expect.error.code`,运行期在 `expect.failure_codes`。
_known_codes = set()
for _f in _case_files:
    try:
        _c = __import__("json").load(open(os.path.join(_cases_dir, _f), encoding="utf-8"))
    except Exception:
        continue
    _e = _c.get("expect", {}).get("error")
    if isinstance(_e, dict) and _e.get("code"):
        _known_codes.add(_e["code"])
    _fc = _c.get("expect", {}).get("failure_codes")
    if isinstance(_fc, list):
        _known_codes |= {x for x in _fc if isinstance(x, str)}
# **ABI 的状态码**也是真实的码(扩展用它们回报错误)⇒ 手册引用它们不算"凭空写的"。
_abi_header = os.path.join(_repo, "kernel-rs", "include", "simspace_ext.h")
if os.path.exists(_abi_header):
    _known_codes |= set(re.findall(r"SIMSPACE_ERR_[A-Z0-9_]+", read(_abi_header)))
if os.path.exists(_expr):
    _ex = read(_expr)
    # 主表行:"| <序号> | **<场景号>** …"
    _rows = re.findall(r"^\| \d+ \| \*\*(?:[A-I]-\d+|N-\d+)\*\*", _ex, re.M)
    check("表达力矩阵覆盖 49 条场景", len(_rows) == 49, f"实得 {len(_rows)}")
    _seg = _ex[_ex.index("## §1 主表"):_ex.index("## §2 附录")] if "## §1 主表" in _ex else _ex
    _main = [l for l in _seg.splitlines() if re.match(r"^\| \d+ \| \*\*", l)]
    check("表达力矩阵主表行数 = 49", len(_main) == 49, f"实得 {len(_main)}")
    _no_recipe = [l.split("|")[2].strip()[:14] for l in _main if not l.split("|")[4].strip()]
    check("表达力矩阵的配方列无空值", not _no_recipe, f"空: {_no_recipe[:5]}")
    _no_tier = [l.split("|")[2].strip()[:14] for l in _main if not l.split("|")[5].strip()]
    check("表达力矩阵的档列无空值", not _no_tier, f"空: {_no_tier[:5]}")
    _no_evid = [l.split("|")[2].strip()[:14] for l in _main if not l.split("|")[7].strip()]
    check("表达力矩阵的证据列无空值", not _no_evid, f"空: {_no_evid[:5]}")
    # 矩阵 · 用例 · 手册三者自洽:A 行要么有用例 id,要么注明"需真实外部程序";
    # B 行要写清"边界在哪一句话";C 行要指向 ADR 候选。
    _bad_a, _bad_b, _bad_c = [], [], []
    for _l in _main:
        _p = _l.split("|")
        _tier, _ev, _who = _p[5].strip(), _p[7].strip(), _p[2].strip()[:14]
        _has_case = bool(re.search(r"`[a-z0-9]+(?:-[a-z0-9]+)+`", _ev))
        if _tier.startswith("**A"):
            if not (_has_case or "需真实外部程序" in _ev):
                _bad_a.append(_who)
        elif _tier.startswith("**B"):
            if "边界" not in _ev:
                _bad_b.append(_who)
        elif "ADR 候选" not in _ev:
            _bad_c.append(_who)
    check("A 行都有用例 id 或注明『需真实外部程序 ⇒ 只写配方』", not _bad_a, f"缺: {_bad_a[:5]}")
    check("B 行都写清『边界在哪一句话』", not _bad_b, f"缺: {_bad_b[:5]}")
    check("C 行都指向 ADR 候选", not _bad_c, f"缺: {_bad_c[:5]}")
    _c_rows = [l for l in _main if l.split("|")[5].strip().startswith("**C")]
    check("C 档(词汇真缺一块)≤ 5 条", len(_c_rows) <= 5, f"实得 {len(_c_rows)}")
    # 每条 C 行都要有 ADR 候选(三道闸结论齐全)
    _adr = len(re.findall(r"^### ADR 候选", _ex, re.M))
    check("每条 C 行都有 ADR 候选条目", _adr >= len(_c_rows), f"候选 {_adr} 条 / C 行 {len(_c_rows)} 条")
    check("ADR 候选写明三道闸", _ex.count("组合闸") >= len(_c_rows) and _ex.count("外部闸") >= len(_c_rows)
          and _ex.count("频次闸") >= len(_c_rows))
    # M2-E:**候选不许悬着** —— 每条 ADR 候选都要有结论(否决 / 落成正式 ADR / 拍板)。
    _adr_sections = re.findall(r"^### ADR 候选.*?(?=^### |^## |\Z)", _ex, re.S | re.M)
    _adr_open = [s.splitlines()[0][:40] for s in _adr_sections
                 if not re.search(r"已否决|已落成|已拍板", s)]
    check("ADR 候选都有结论(已否决 / 已落成正式 ADR)—— 不留悬案", not _adr_open, f"悬着: {_adr_open[:3]}")
    # 演练集(§4.1)至少 3 行
    _drill = 0
    if "### §4.1 演练集" in _ex:
        _dseg = _ex[_ex.index("### §4.1 演练集"):_ex.index("### §4.2")]
        _drill = len([l for l in _dseg.splitlines() if l.startswith("| **")])
    check("演练集(§4.1)至少 3 个场景", _drill >= 3, f"实得 {_drill}")
    # 矩阵里引用的用例 id 都真实存在(`conf-v1` 是夹具库名,不是用例)
    _mids = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`", _ex)) - {"conf-v1"}
    _mmissing = sorted(i for i in _mids if i not in _case_ids)
    check("表达力矩阵里的用例 id 都存在", not _mmissing, f"缺: {_mmissing[:5]}")
    check("表达力矩阵给出一句话结论", "一句话" in _ex and "没有 C 行悬着" in _ex)
    check("表达力矩阵有并行就绪结论", "并行就绪结论" in _ex)

check("用例数 ≥ 103", len(_case_files) >= 103, f"实得 {len(_case_files)}")
check("快照数 = 用例数", len([f for f in os.listdir(os.path.join(_repo, "conformance", "snapshots"))
                             if f.endswith(".json")]) == len(_case_files))
_usage = rel(DOCS, "USAGE.md")
check("使用说明存在", os.path.exists(_usage))
if os.path.exists(_usage):
    _us = read(_usage)
    for _sec in ("编程模型一页纸", "最小可运行例子", "五段逐段怎么写", "扩展怎么写",
                 "覆盖 / 批量 / 台账", "证据怎么读", "常见错误表", "完整例子"):
        check(f"使用说明含节『{_sec}』", _sec in _us)
    # 只取**像用例 id 的**代码片段(至少一个连字符、全小写)⇒ 避开 members / step_req 这类词
    _ids = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)+)`", _us)) - {"conf-v1"}
    _missing = sorted(i for i in _ids if i not in _case_ids)
    check("使用说明里的用例 id 都存在", not _missing, f"缺: {_missing[:5]}")
    # 错误码:只查**全大写带下划线**的代码片段(避开 PASS / OK 这类词)
    _ucodes = set(re.findall(r"`([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)`", _us))
    _unknown = sorted(c for c in _ucodes if c not in _known_codes)
    check("使用说明里的错误码都真实存在", not _unknown, f"缺: {_unknown[:5]}")
    check("使用说明讲清『遇到新场景先问外部那部分是什么』",
          "外部那部分是什么" in _us and "不许因为" in _us)
    check("使用说明写明『未覆盖比结论更重要』", "未覆盖" in _us and "更重要" in _us)

# ---------- 16c. M2-E(契约收口:数值健全性 + 非局部关系的形态)在位 ----------
# ① 非有限值必须**报错**:契约(ABI)+ 诊断(内核)+ 用例(套件)三处都在。
if os.path.exists(_abi_header):
    _abi = read(_abi_header)
    check("ABI 头文件里有数值域契约", "有限" in _abi and "NON_FINITE" in _abi)
_rs4 = os.path.join(_repo, "kernel-rs", "src")
if os.path.isdir(_rs4):
    _rt2 = read(os.path.join(_rs4, "runtime.rs"))
    _rc2 = read(os.path.join(_rs4, "criteria.rs"))
    _rj2 = read(os.path.join(_rs4, "json.rs"))
    check("内核写侧有非有限值的诊断(那次写不生效)",
          "NON_FINITE_VALUE" in _rt2 and "is_finite" in _rt2)
    check("内核聚合侧有非有限值的兜底(判不了,不是不成立)",
          "NON_FINITE_HISTORY" in _rc2 and "is_finite" in _rc2)
    check("内核的 JSON 解析器拒收非有限数", "is_finite" in _rj2)
    _rf2 = read(os.path.join(_rs4, "fixtures.rs"))
    check("夹具库里有『会写非有限值的扩展』",
          "non_finite" in _rf2)
    _fixtures_md = os.path.join(_repo, "conformance", "fixtures.md")
    if os.path.exists(_fixtures_md):
        check("夹具规格登记了非有限值扩展", "conf.non_finite" in read(_fixtures_md))
# ② 数值健全性**有用例钉住**(三条:写侧 · 聚合侧 · 信封合法 JSON)
for _cid in ("runtime-non-finite-write-rejected",
             "runtime-non-finite-not-swallowed-by-aggregate",
             "runtime-envelope-is-always-valid-json"):
    check(f"数值健全性有用例钉住({_cid})", _cid in _case_ids)
# ③ **信封永远是合法 JSON**:跑测器里有一条**常设**检查(不是一条用例)
_runner3 = os.path.join(_repo, "kernel-rs", "src", "bin", "conformance.rs")
if os.path.exists(_runner3):
    _rt3 = read(_runner3)
    check("跑测器有『信封不许出现裸 NaN / Infinity』的常设检查",
          "NaN" in _rt3 and "Infinity" in _rt3)
# ④ B-5 必须有结论:矩阵里**已不是 C 行** + 手册里有"非局部怎么办"一节
if os.path.exists(_expr):
    _b5 = [l for l in _main if l.startswith("| 9 | **B-5**")]
    check("B-5 已收口(矩阵里不再是 C 行)",
          bool(_b5) and not _b5[0].split("|")[5].strip().startswith("**C"),
          f"档: {_b5[0].split('|')[5].strip() if _b5 else '缺行'}")
if os.path.exists(_usage):
    _us2 = read(_usage)
    check("手册有『非局部怎么办』一节(B-5 的答案)", "非局部怎么办" in _us2)
# ⑤ ADR-0041 在位(先写 ADR,再改实现)
_adr41 = os.path.join(DOCS, "adr", "0041-numeric-domain-contract.md")
check("ADR-0041(数值域契约)存在", os.path.exists(_adr41))
if os.path.exists(_adr41):
    check("ADR-0041 在索引里", "0041-numeric-domain-contract.md" in read(os.path.join(DOCS, "adr", "README.md")))

# ---------- 16c-2. 零件对账:模型属性 ↔ 零件目录(生成物 + 零对不上) ----------
#
# 纪律:模型里的每个属性值要么**对得上目录里的厂商标称**,要么写清依据(推导/估算/设计)
#      ⇒ "对不上"必须为空,且报告必须存在(报告由 `kernel-rs/src/bin/parts_audit.rs` 生成)。
_audit = rel(ROOT, "apps", "laser-engraver", "catalog", "audit.md")
check("零件对账报告存在", os.path.exists(_audit))
if os.path.exists(_audit):
    _audit_text = read(_audit)
    _m = re.search(r"⚠ 对不上 \*\*(\d+)\*\*", _audit_text)
    check("零件对账:没有『对不上』的属性", bool(_m) and _m.group(1) == "0",
          f"对不上 {_m.group(1) if _m else '?'} 条")
    _map = rel(ROOT, "apps", "laser-engraver", "catalog", "model-map.json")
    check("零件映射表存在", os.path.exists(_map))

# ---------- 16d. 走查手册(怎么造一个东西 + 全部用例索引)在位 ----------
#
# 纪律:手册里**每个例子都必须指向一条真用例**;每条用例都必须**在手册里出现**;
# 每条能力断言都必须带**状态标记** —— 三件事都要能机检。
_walk = rel(DOCS, "WALKTHROUGH.md")
check("走查手册存在", os.path.exists(_walk))
if os.path.exists(_walk):
    _wt = read(_walk)
    # ① 13 节齐全
    _sections = [
        "## §0 怎么读这份文档",
        "## §1 这个系统解决什么问题、凭什么解决",
        "## §2 词汇",
        "## §3 一次运行的骨架",
        "## §4 对外的全部接口",
        "## §5 怎么定义一个模型",
        "## §6 怎么定义行为",
        "## §7 主线 A",
        "## §8 主线 B",
        "## §9 全部判断过程中",
        "## §10 能力与边界总表",
        "## §11 怎么扩展",
        "## §12 全部用例索引",
        "## §13 诚实表",
    ]
    _miss_sec = [s for s in _sections if s not in _wt]
    check("走查手册 13 节齐全", not _miss_sec, f"缺: {_miss_sec}")
    # ② **每条用例 id 都被引用**(覆盖率 100%)
    _miss_ids = sorted(i for i in _case_ids if i not in _wt)
    check("走查手册覆盖全部用例 id(覆盖率 100%)",
          not _miss_ids, f"漏 {len(_miss_ids)} 条: {_miss_ids[:8]}")
    # ③ **反向**:手册里引用的 id 都真实存在
    _known_prefixes = ("load-", "runtime-", "state-", "contact-", "graph-", "m1-",
                       "m2-", "app-", "provenance-", "performance-", "promise-",
                       "same-", "judgement-", "unevaluated-", "unknown-")
    _refs = set(re.findall(r"`([a-z0-9][a-z0-9\-]{3,})`", _wt))
    _bad_refs = sorted(r for r in _refs if r.startswith(_known_prefixes) and r not in _case_ids)
    check("走查手册里引用的用例 id 都真实存在",
          not _bad_refs, f"不存在的 id: {_bad_refs[:8]}")
    # ④ 主线 A 要素在
    _a_words = ["拼接", "预紧", "接触", "摩擦", "见证点"]
    _miss_a = [w for w in _a_words if w not in _wt]
    check("主线 A(拼接装配件)要素在", not _miss_a, f"缺: {_miss_a}")
    # ⑤ 主线 B 要素在
    _b_words = ["风扇", "风道", "流场", "非局部", "两条变通"]
    _miss_b = [w for w in _b_words if w not in _wt]
    check("主线 B(散热器 + 风扇)要素在", not _miss_b, f"缺: {_miss_b}")
    # ⑥ 能力状态标记在(不许有"设计上能做"的裸断言)
    _marks = ["【已实现】", "【归外部】", "【需 M3】", "【不支持】", "【配方】"]
    _miss_marks = [m for m in _marks if m not in _wt]
    check("走查手册的能力状态标记齐全", not _miss_marks, f"缺: {_miss_marks}")
    # ⑦ §0 的"最小完整定义"是一条**真用例**
    _min_case = "judgement-does-not-write-state"
    check("走查手册的最小完整定义是一条真用例",
          _min_case in _wt and _min_case in _case_ids,
          f"{_min_case} 不在用例集里")
    # ⑧ 两个主线场景的新用例在位(且在套件里跑过)
    for _main_case in ("app-assembly-bolted-plates",
                       "app-radiator-fan-lumped",
                       "app-radiator-fan-fine"):
        check(f"主线用例存在({_main_case})", _main_case in _case_ids)
    # ⑨ 新夹具:**规格先改**(fixtures.md)· **实现后跟**(fixtures.rs)
    _fixtures_spec = read(os.path.join(_repo, "conformance", "fixtures.md"))
    _fixtures_impl = read(os.path.join(_repo, "kernel-rs", "src", "fixtures.rs"))
    _new_fixtures = ["conf.fan_curve", "conf.channel", "conf.air_flow",
                     "conf.fan_force", "conf.min_criterion"]
    for _fx in _new_fixtures:
        check(f"新夹具已登记规格({_fx})", _fx in _fixtures_spec)
        check(f"新夹具有同名实现({_fx})", _fx in _fixtures_impl)

# ---------- 16e. 非局部落成(配方① 从【配方】变成【已实现】)在位 ----------
#
# 纪律:这一轮**没有**新增系统概念 —— 只把一条**已经写好的配方**变成**跑过的用例**。
# 机检要盯住的是:① 新夹具**规格与实现同名** ② 新用例**在套件里**
# ③ 手册里**有变体三** ④ **配方② 仍然标【配方】**(不许把"两条都写出来了"说成"都支持了")。
_nb_case = "app-radiator-neighbor-heat"
_nb_fixture = "conf.cross_heat"
_nb_spec = os.path.join(_repo, "conformance", "fixtures.md")
_nb_impl = os.path.join(_repo, "kernel-rs", "src", "fixtures.rs")
check("非局部:新夹具已登记规格(conf.cross_heat)",
      os.path.exists(_nb_spec) and _nb_fixture in read(_nb_spec))
check("非局部:新夹具有同名实现(conf.cross_heat)",
      os.path.exists(_nb_impl) and _nb_fixture in read(_nb_impl))
check(f"非局部:新用例在套件里({_nb_case})", _nb_case in _case_ids)
if os.path.exists(_walk):
    _wt2 = read(_walk)
    _nb_words = ["邻座", "互热", "声明期"]
    _nb_hit = [w for w in _nb_words if w in _wt2]
    check("走查手册 §8 有变体三(邻座 / 互热 / 声明期)", len(_nb_hit) >= 2,
          f"只命中: {_nb_hit}")
    check("走查手册里两条变通都还标着(配方① 与 配方②)",
          "配方①" in _wt2 and "配方②" in _wt2)
    _r2_lines = [l for l in _wt2.splitlines() if "配方②" in l]
    _r2_tagged = [l for l in _r2_lines if "【配方】" in l or "**配方**" in l]
    check("配方② 仍然标【配方】(它把并行度压到 1 ⇒ M3 的考题)",
          bool(_r2_tagged),
          f"配方② 出现在 {len(_r2_lines)} 行,但没有一行标【配方】")

# ---------- 16f. 观测侧旋钮(2026-11-20):需求在册 + 旋钮在位 + 实测在册 ----------
#
# 纪律:「观测侧旋钮」是**纯观测**的东西 —— 它只改帧体 / 掩码 / manifest 里与观测有关的部分,
#       **不改**空间定义、内核推进、判定记录(任何字段)、判定记录的窗口与聚合口径(SP-60);
#       由真实状态派生出来的可视化**不是空间实体**(SP-61)⇒ 不得反推几何、不得进判定。
# ⇒ 这里只查**文档与源码里该有的字样在不在**(事实层);实测数字记在 conformance/store-checks.md §5。
_req15 = req.split("# 附录 §15", 1)[1] if "# 附录 §15" in req else ""
_sp60 = ""
for _line in _req15.splitlines():
    if _line.startswith("| **SP-60**"):
        _sp60 = _line
        break
_sp61 = ""
for _line in _req15.splitlines():
    if _line.startswith("| **SP-61**"):
        _sp61 = _line
        break
check("观测侧旋钮不动物理结论在册(SP-60)",
      bool(_sp60) and "观测侧旋钮" in _sp60
      and all(k in _sp60 for k in ("空间定义", "内核推进", "判定记录", "聚合口径")))
check("SP-60 的口径含『缺省时产物逐字节不变』",
      bool(_sp60) and "缺省时产物逐字节不变" in _sp60
      and "只写颜色" in _sp60 and "不写深度与掩码" in _sp60)
check("派生可视化不是空间实体在册(SP-61)",
      bool(_sp61) and "不是空间实体" in _sp61
      and all(k in _sp61 for k in ("不得反推几何", "不得进判定记录")))
check("SP-61 写清『来源真实状态』与『仍不是几何实体』两句并存",
      bool(_sp61) and "来源真实状态" in _sp61 and "仍不是几何实体" in _sp61)
check("SP-60 与 SP-61 有交叉引用(既有条目只做呼应)",
      "SP-60" in _req15 and "SP-61" in _req15
      and _req15.count("SP-60") >= 3 and _req15.count("SP-61") >= 3)

_raster_path = rel(ROOT, "renderkit", "src", "obs.rs")
if os.path.exists(_raster_path):
    _raster = read(_raster_path)
    check("光栅化器有三个观测侧旋钮(采样步长 / 相机轨迹 / 状态派生叠加)",
          all(k in _raster for k in ("--state-every", "--orbit-deg", "--carve-trail")))
    check("状态派生叠加只写 RGB(不写深度与掩码)",
          "只写 RGB" in _raster and "fb.depth" in _raster and "fb.mask" in _raster)
    check("状态派生叠加的落笔限制在有几何命中的像素(掩码反查不受影响)",
          "fb.mask[index] == 0" in _raster and "SP-44" in _raster)
    check("旋钮只在非缺省时写进 manifest(口径 A)",
          "if state_every != 1" in _raster and "if orbit_active" in _raster
          and "if carve_trail {" in _raster)
    check("采样步长的快照下标是 0,N,2N,…(最后一帧永远是最后一个快照)",
          "step_by(state_every as usize)" in _raster)

_store_checks_path = rel(ROOT, "conformance", "store-checks.md")
if os.path.exists(_store_checks_path):
    _sc = read(_store_checks_path)
    check("store-checks.md 有观测侧旋钮的实测小节(§5)",
          "## §5 观测侧旋钮的实测(2026-11-20)" in _sc)
    check("store-checks.md 记下了缺省即不变与只写颜色两处实测",
          "缺省即不变" in _sc and "39/40" in _sc and "255, 96, 32" in _sc)
    check("store-checks.md 记下了内核未动与零依赖未破",
          "32 + 6 = 38" in _sc and "[dependencies]" in _sc)
    check("store-checks.md 记下了『任意旋钮组合 ⇒ 判定记录逐字段相同』的总闸(K7)",
          "### K7 · 任意旋钮组合 ⇒ 判定记录逐字段相同(总闸)" in _sc
          and "174" in _sc and "逐字段差异 = 0" in _sc)
    check("K6 诚实表里已删掉『未直接对比判定记录』那条(它已被 K7 实测取代)",
          "旋钮对判定记录的影响" not in _sc)

# ---------- 16g. 视觉细节层与新表面纹理(2026-11-20):需求在册 + 绑定在位 + 实测在册 ----------
#
# 纪律:细节几何与新纹理都是**只影响观测**的视觉层绑定 —— 只住在视觉映射表、
#       不进空间定义、不被物理函数读到、像素归属宿主件、缺省时产物逐字节不变(SP-62);
#       纹理的特征密度由绑定表的缩放决定、纹理只改颜色(SP-63)。
_req15g = req.split("# 附录 §15", 1)[1] if "# 附录 §15" in req else ""
_sp62 = ""
_sp63 = ""
for _line in _req15g.splitlines():
    if _line.startswith("| **SP-62**"):
        _sp62 = _line
    elif _line.startswith("| **SP-63**"):
        _sp63 = _line
check("视觉细节层在册(SP-62):只住视觉绑定表 + 不进空间定义 + 不动物理",
      bool(_sp62) and "视觉细节层" in _sp62
      and all(k in _sp62 for k in ("不进空间定义", "不被任何物理函数读到", "判定记录")))
check("SP-62 写明『像素归属宿主件』与『缺省时产物逐字节不变』",
      bool(_sp62) and "像素归属宿主件" in _sp62 and "逐字节不变" in _sp62
      and "不新增序号" in _sp62)
check("SP-62 写明『细节不是更真的物理』(与 SP-61 呼应:不得反推几何)",
      bool(_sp62) and "不得反推几何" in _sp62 and "SP-61" in _sp62
      and "不合法输入必须报错" in _sp62)
check("表面纹理的特征密度由绑定表的缩放决定在册(SP-63)",
      bool(_sp63) and "特征密度" in _sp63
      and all(k in _sp63 for k in ("每格", "缩放", "不用改代码", "只影响颜色")))
check("§15.3 有 B-16(细节按基准档写、不随变体缩放)",
      "**B-16**" in _req15g and "不跟着缩放" in _req15g)

_map_path = rel(ROOT, "apps", "laser-engraver", "catalog", "visual-map.json")
if os.path.exists(_map_path):
    try:
        _map = __import__("json").load(open(_map_path, encoding="utf-8"))
        _details = _map.get("details")
        _items = _details.get("items") if isinstance(_details, dict) else _details
        check("视觉映射表有 details 段且 items 非空",
              isinstance(_items, list) and len(_items) > 0,
              f"实得 {type(_items).__name__} / {len(_items) if isinstance(_items, list) else '无'}")
        _hosts = {item.get("host") for item in (_items or []) if isinstance(item, dict)}
        _parts = {part.get("part_id") for part in _map.get("parts", []) if isinstance(part, dict)}
        check("视觉映射表的每条细节都挂在已存在的 part 上",
              bool(_items) and _hosts <= _parts,
              f"孤儿宿主: {sorted(_hosts - _parts)[:5]}")
    except Exception as exc:  # 解析失败 ⇒ 算不通过
        check("视觉映射表有 details 段且 items 非空", False, f"解析失败: {exc}")
else:
    check("视觉映射表存在", False, "文件不在")

_raster2 = rel(ROOT, "renderkit", "src", "obs.rs")
if os.path.exists(_raster2):
    _r2 = read(_raster2)
    check("光栅化器实现了视觉细节层(details / host / kind / cylinder)",
          all(k in _r2 for k in ('"details"', '"host"', '"kind"', '"cylinder"')))
    check("细节层在源码里写明『只影响观测』与『像素归属宿主件』",
          "只影响观测" in _r2 and "像素归属宿主件" in _r2 and "不进空间定义" in _r2)
    check("细节层的校验不通过时退出码 2(不静默忽略)",
          "退出码 2" in _r2 and "不静默忽略" in _r2)
_tex_path = rel(ROOT, "renderkit", "src", "tex.rs")
if os.path.exists(_tex_path):
    _tx = read(_tex_path)
    check("程序化纹理模块有四种新纹理(brushed / wood / hex / perforated)",
          all(k in _tx for k in ('"brushed"', '"wood"', '"hex"', '"perforated"')))
    check("程序化纹理模块保留了旧五种纹理",
          all(k in _tx for k in ('"none"', '"checker"', '"stripe"', '"gradient"', '"rings"')))
    check("纹理模块写明『每格几个特征』的密度口径",
          "每格" in _tx and "uv_scale" in _tx)
else:
    check("程序化纹理模块存在", False, "文件不在")

if os.path.exists(_store_checks_path):
    _sc6 = read(_store_checks_path)
    check("store-checks.md 有视觉细节层与新表面纹理的实测小节(§6)",
          "## §6 视觉细节层与新表面纹理(2026-11-20)" in _sc6)
    check("store-checks.md 记下了缺省逐字节不变与只影响观测两处实测",
          "完全无差异" in _sc6 and "174 叶子 vs 174 叶子" in _sc6)
    check("store-checks.md 记下了像素归属宿主与数据规模",
          "104 个像素" in _sc6 and "101 条细节" in _sc6 and "18 个装配件" in _sc6)
    check("store-checks.md 记下了错误路径的退出码 2",
          "退出码都是 2" in _sc6)
else:
    check("store-checks.md 存在", False, "文件不在")

# ---------- 跨文件数字口径(ADR-0050 · CP-1/CP-3:框架对自己也必须成立)----------
_rd = read(rel(DOCS, "design", "README.md"))

def _count_files(d, suffix):
    n = 0
    for _dp, _dn, _fn in os.walk(d):
        n += len([f for f in _fn if f.endswith(suffix)])
    return n

_n_cases = _count_files(os.path.join(ROOT, "conformance", "cases"), ".json")
_n_tests = _count_files(os.path.join(ROOT, "kernel-rs", "src"), ".rs")
_n_test_points = 0
for _dp, _dn, _fn in os.walk(os.path.join(ROOT, "kernel-rs", "src")):
    for _f in _fn:
        if _f.endswith(".rs"):
            with open(os.path.join(_dp, _f), encoding="utf-8", errors="ignore") as _fh:
                _n_test_points += _fh.read().count("#[test]")
_mx = read(rel(DOCS, "design", "expression-matrix.md"))
_mx_rows, _mx_a, _mx_b = 0, 0, 0
for _ln in _mx.splitlines():
    _c = [x.strip() for x in _ln.split("|")[1:-1]]
    if len(_c) >= 7 and _c[0].isdigit() and _c[1].startswith("**"):
        _mx_rows += 1
        if _c[4] == "**A**":
            _mx_a += 1
        elif _c[4] == "**B**":
            _mx_b += 1
try:
    with open(os.path.join(ROOT, "apps", "laser-engraver", "assets", "manifest.json"), encoding="utf-8") as _fh:
        _am = json.load(_fh)
    _n_assets = len(_am if isinstance(_am, list) else _am.get("assets", _am.get("entries", [])))
except Exception:
    _n_assets = -1

check("★ 数字口径表存在(README §3.1)", "### 3.1 跨文件数字口径" in _rd)
check("★ 数字口径表:验收用例数 = 实测(%d)" % _n_cases,
      "**%d**" % _n_cases in _rd and "验收用例数" in _rd, "表里应写 **%d**" % _n_cases)
check("★ 数字口径表:源码 #[test] 点 = 实测(%d)" % _n_test_points,
      "**%d**" % _n_test_points in _rd and "#[test]" in _rd, "表里应写 **%d**" % _n_test_points)
_mx_c = _mx_rows - _mx_a - _mx_b
check("★ 数字口径表:表达力矩阵 = 实测(%d 行 · A %d · B %d · C %d)" % (_mx_rows, _mx_a, _mx_b, _mx_c),
      "**%d 行 · A %d · B %d · C %d**" % (_mx_rows, _mx_a, _mx_b, _mx_c) in _rd,
      "表里应写 **%d 行 · A %d · B %d · C %d**" % (_mx_rows, _mx_a, _mx_b, _mx_c))
check("★ 数字口径表:资产清单条目 = 实测(%d)" % _n_assets,
      _n_assets > 0 and "**%d**" % _n_assets in _rd and "资产清单条目" in _rd,
      "表里应写 **%d**" % _n_assets)

# ---------- 18. 多语言 README:切换器完备 + 数字口径跨语言一致 ----------
# ★ 背景:README 有多语言版本 ⇒ **同一个数字出现在 N 处** ⇒ 漂移风险 N 倍
#   (英文版写了 169、中文版还留着 168 —— 这正是 §3.1 要防的那类漂移,只是换了个战场)
#   ⇒ 修法:**逐字节相同的「数字口径块」**把 N 处收敛成 1 处,再由机检守住:
#     ① 每个变体都必须带口径块
#     ② 各变体的口径块必须逐字节相同
#     ③ 每个变体的切换器必须列出**全部**变体(加语言时不许漏链接)
#     ④ 口径块里可量的那几个数必须与实测一致
#   ⇒ 跨文件数字的**唯一出处**仍是 docs/design/README.md §3.1(ADR-0050 · CP-1)
_README_VARIANTS = ["README.md", "README.zh-CN.md"]


def _readme_manifest(path):
    """抽出 README 里的「数字口径块」—— ```text 围栏里的 key = value 那几行。"""
    try:
        with open(path, encoding="utf-8") as fh:
            txt = fh.read()
    except OSError:
        return None
    m = re.search(r"```text\n(conformance_cases.*?)```", txt, re.S)
    return m.group(1).rstrip() if m else None


_variants_present = [f for f in _README_VARIANTS
                     if os.path.exists(os.path.join(ROOT, f))]
_mans = {f: _readme_manifest(os.path.join(ROOT, f)) for f in _variants_present}
_distinct = set(m for m in _mans.values() if m is not None)

# ① 每个变体都带口径块
_no_block = [f for f in _variants_present if _mans[f] is None]
check("★ 多语言 README:每个变体都带数字口径块",
      bool(_variants_present) and not _no_block,
      "缺口径块的变体: %s" % (", ".join(_no_block) or "(无)"))

# ② 各变体的口径块逐字节相同
check("★ 多语言 README:各语言口径块逐字节相同",
      len(_distinct) <= 1,
      "出现 %d 种不同版本(各变体必须一模一样)" % len(_distinct))

# ③ 每个变体的切换器都列出全部变体
_sw_bad = []
for _f in _variants_present:
    with open(os.path.join(ROOT, _f), encoding="utf-8") as _fh:
        _head = _fh.read(4000)
    for _other in _variants_present:
        if "(%s)" % _other not in _head:
            _sw_bad.append("%s 缺 %s 的链接" % (_f, _other))
check("★ 多语言 README:每个变体的切换器都列出全部语言",
      bool(_variants_present) and not _sw_bad,
      "; ".join(_sw_bad))

# ④ 口径块里可量的数必须与实测一致
_man = next(iter(_distinct), "") or ""


def _man_val(key):
    mm = re.search(r"^%s\s*=\s*(\S+)$" % re.escape(key), _man, re.M)
    return mm.group(1) if mm else None


# 应用数 = apps/ 下**有文件**的一级子目录数(空目录如 apps/--help 不算)
_n_apps = 0
_apps_dir = os.path.join(ROOT, "apps")
if os.path.isdir(_apps_dir):
    for _name in sorted(os.listdir(_apps_dir)):
        _sub = os.path.join(_apps_dir, _name)
        if not os.path.isdir(_sub):
            continue
        for _dp, _dn, _fn in os.walk(_sub):
            if _fn:
                _n_apps += 1
                break

check("★ 多语言 README 口径块:验收用例数 = 实测(%d)" % _n_cases,
      _man_val("conformance_cases") == str(_n_cases),
      "口径块里应写 conformance_cases = %d" % _n_cases)
check("★ 多语言 README 口径块:源码 #[test] 点 = 实测(%d)" % _n_test_points,
      _man_val("unit_tests") == str(_n_test_points),
      "口径块里应写 unit_tests = %d" % _n_test_points)
check("★ 多语言 README 口径块:应用数 = 实测(%d)" % _n_apps,
      _man_val("applications") == str(_n_apps),
      "口径块里应写 applications = %d" % _n_apps)
check("★ 多语言 README 口径块:性能预算 = 200.0 ns(ADR-0040 写死)",
      _man_val("budget_ns_per_member_step") == "200.0",
      "口径块里应写 budget_ns_per_member_step = 200.0")

# ⑤ 口径块里的自检项数 = overview.md 记的那个(= 实测,由第 17 项兜底)
#    ⇒ 链:实测 → overview.md → 口径块 ⇒ 三处不会各说各话
_ov_txt = read(rel(DOCS, "design", "overview.md"))
_ovm = re.search(r"\*\*(\d+)/\1 通过\*\*", _ov_txt)
check("★ 多语言 README 口径块:自检项数 = overview.md 记的(%s)" % (_ovm.group(1) if _ovm else "?"),
      bool(_ovm) and _man_val("design_selfcheck") == _ovm.group(1),
      "口径块里 design_selfcheck 应与 overview.md 的 **N/N 通过** 一致")


# ---------- 17. 文档里记录的自检项数必须与实际一致(防止"承诺型元数据"漂移) ----------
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
