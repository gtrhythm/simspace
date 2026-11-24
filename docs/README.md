# docs —— 文档地图与归档决定

> **一句话**:`docs/` 里只有**两份真源** + **现行设计** + **决策记录**;其余全是历史归档。
> 2026-10-22 做过一次**整合**(把已消费的提示词与旧框架的实测证据移进归档),见 §3。

---

## 1. 入口(先看这两篇)

| 文档 | 什么时候看 |
|---|---|
| **[`design/overview.md`](./design/overview.md)** | **设计总览(人话版)**:系统是什么 · 设计思路 · 完成度 · **需要人决策的清单** |
| **[`design/handbook.md`](./design/handbook.md)** | **人话手册**:整体设计 · **每个场景怎么跑** · 支持什么 / 不支持什么(为什么)· **哪些还没讨论** |
| **[`design/implementation-plan.md`](./design/implementation-plan.md)** | **施工路线**:能不能开始实现 · 第一刀切哪 · **10 条必须被证伪的设计承诺** |
| **[`design/implementation-spec.md`](./design/implementation-spec.md)** | **可施工规格(M0)**:预期实现的效果 → 系统分层与模块 → **六类的字段** → **16 个核心算法**(步骤/不变量/复杂度/失败模式)→ 16 条实现期不变量 → 性能热点 |
| **[`design/system-anatomy.md`](./design/system-anatomy.md)** | **系统解剖**:空间容器怎么表示 · 有什么范围与限制 → 五段定义的字段 → 接口(三个动作 + 扩展 ABI)→ 状态/时间/并行/证据各层怎么存 → 大层次总表 + 限制总表 |
| **[`USAGE.md`](./USAGE.md)** | **使用说明**(要**写定义**的人 / Agent 读这本):编程模型一页纸 · 最小可运行例子 · 五段逐段怎么写 · 扩展怎么写(C ABI)· 覆盖/批量/台账 · 证据怎么读(四槽)· 常见错误表 · 完整例子 —— **每个例子都指向一个真实的用例 id** |
| **[`WALKTHROUGH.md`](./WALKTHROUGH.md)** | **走查手册**(会建模的人读这本):**怎么造一个东西** —— 第一性 → 词汇 → 对外接口全集 → 五段怎么写 → 行为怎么定义 → **两个主线场景走到底**(拼接装配件 / 散热器 + 风扇)→ 框架在判断里做了什么 → 能力与边界总表 → **全部用例逐条索引** —— **每个例子都指向一条真用例** |

---

## 2. 目录与状态

| 路径 | 是什么 | 状态 |
|---|---|---|
| [`SPACE.md`](./SPACE.md) | **第一性定义**:系统是什么、不管什么 | ✅ 真源(§1–§10 不可变;§11/§12 是追加的落地形态) |
| [`REQUIREMENTS.md`](./REQUIREMENTS.md) | **需求**:要满足什么 | ✅ 真源(§1–§9 旧轨 · §11 空间观 · §12 第一轮 · §13 第二轮) |
| [`CASES.md`](./CASES.md) | **场景清单**:A–I 43 条 + 辅案例 27 条 + 9 探针 + 5 指标 + J/K/M/N/V/W 组 | ✅ 真源 |
| [`LESSONS.md`](./LESSONS.md) | 走过的弯路 + **禁议清单**(§6 的 8 个议题不许重开) | ✅ 真源 |
| [`USAGE.md`](./USAGE.md) | **使用说明**:编程模型 + 五段怎么写 + 扩展怎么写 + 证据怎么读 + 常见错误表(写定义的人 / Agent 的入口) | ✅ 现行(M2-D 新增) |
| [`WALKTHROUGH.md`](./WALKTHROUGH.md) | **走查手册**:怎么造一个东西 + 两个主线场景走到底(散热器那条主线**三变体**:细 / 粗 / **非局部**)+ **全部用例逐条索引**(会建模的人的入口) | ✅ 现行(走查手册轮新增 · 非局部落成轮加了第三变体) |
| [`design/`](./design/) | **现行设计**:第一轮四件 + [`round2/`](./design/round2/)(第二轮) + 人话/施工文档(总览 · 手册 · 路线 · 规格 · 解剖)—— 入口见 [`design/README.md`](./design/README.md) | ✅ 推论(现行) |
| [`adr/`](./adr/README.md) | **决策记录**(一条决策一篇,编号递增,正文不可变) | ✅ 推论(现行) |
| [`ROADMAP.md`](./ROADMAP.md) | 状态看板:版本、待决策、变更记录 | ✅ 看板 |
| [`archive/design-2026-10/`](./archive/design-2026-10/) | **上一轮(被取代的框架)的全部**:设计、调研、ADR、**旧内核的实测证据** | 🗄 归档(可整体删,见 ROADMAP D-1) |
| `verification/`(旧) | → 已并入 `archive/design-2026-10/verification/` | 🗄 归档 |

> **回归基线已就位(2026-10-25,非局部落成轮更新)** —— **三层基线**:①**语言中立的验收套件** `conformance/cases/` **144 个用例**(黑盒的权威层)②**快照层** `conformance/snapshots/` **116 个快照**(逐字段的金标 + 人工评审)③**Rust 单元测试 38 条** `kernel-rs/`(白盒)。
> ⚠ **差分对拍已退役**:Python 参考实现删掉了 ⇒ **没有第二套实现**了 ⇒ 语义变更必须走"**改期望 + 改快照 + 写理由**"的流程。
> 怎么跑见 [`design/implementation-plan.md`](./design/implementation-plan.md) §9。

### 目录树

```
simspace/
├── docs/
│   ├── SPACE.md             ← 第一性定义(系统是什么/不管什么)
│   ├── REQUIREMENTS.md      ← 需求(真源)
│   ├── CASES.md             ← 案例(真源)
│   ├── LESSONS.md           ← 走过的弯路 + 禁议清单
│   ├── WALKTHROUGH.md       ← 走查手册(怎么造一个东西 + 全部用例索引)
│   ├── design/              ← 现行设计(入口:design/README.md)
│   │   ├── overview.md      ←   设计总览(人话)
│   │   ├── handbook.md      ←   人话手册(场景怎么跑/支持什么/还没讨论什么)
│   │   ├── implementation-plan.md ← 施工路线(能不能开工/第一刀/证伪清单)
│   │   ├── implementation-spec.md ← 可施工规格(M0):效果/结构/数据结构/核心算法
│   │   ├── system-anatomy.md  ← 系统解剖:空间怎么表示/范围/限制 + 各层接口与细节
│   │   ├── design-notes.md · decision-table.md · scenario-matrix.md · glossary.md   ← 第 1 轮
│   │   ├── round2/          ←   第 2 轮(N 组压测)
│   │   └── selfcheck.py     ←   内部一致性自动核对(300 项)
│   ├── adr/                 ← 决策记录(0033…0039,正文不可变)
│   ├── ROADMAP.md           ← 状态看板
│   └── archive/             ← 上一轮(被取代的框架)的全部
│       └── design-2026-10/  ←   设计 / 调研 / ADR / 旧实测证据
├── apps/                   ← **应用空间**(框架外的用法:换一份定义就是一台新机器)
│   ├── laser-engraver/      ←   DIY 激光雕刻机(真实零件目录 · 精度预算 · 闭环标定)
│   └── coffee-switch-actuator/ ← 咖啡机拨杆开关的蓝牙执行器(方案对比 · 力/公差预算 · 判据)
├── prompts/
│   ├── design/              ← 活提示词(纯 Rust 化那份已消费;下一轮 M3 并行待写)
│   └── archive/             ← 已消费的提示词
├── conformance/             ← 验收套件(语言中立 · 权威的尺子)
├── kernel-rs/               ← 内核(Rust)· 行为库(夹具)· 跑测器 · 生成器
├── viewer/                     ← 容器前端资产(保留)
└── ...
```

---

## 3. 归档决定(2026-10-22,一次整合)

> 判据:**还在被现行文档引用 / 还在演进 ⇒ 保留**;**使命结束 ⇒ 归档**(归档件全在 git 里,确认无用后可整体删)。

| 对象 | 决定 | 理由 |
|---|---|---|
| `docs/verification/`(C2_* / TC_* / V* 旧实测证据) | **归档** → `docs/archive/design-2026-10/verification/` | 属于**旧框架**的证据:模型格式(`simspace/model@1`)与新设计不兼容,不能当新内核的基线;留在顶层会让人误以为是当前的可跑证据。它的价值(9 缺陷 / 5 指标 / 27 案例的出处)已写进 `CASES.md` 与 `REQUIREMENTS.md` |
| `prompts/design/space-design.md`、`n-group-design.md` | **归档** → `prompts/archive/` | 投喂过、使命结束;`prompts/design/` 只留"还没投喂的" |
| `prompts/design/turing-complete-design.md` | **归档** → `prompts/archive/` | 旧框架的提示词,**已作废**(ADR-0033 被 0034 取代)—— 留着会有人照旧投喂已知错误方向 |
| `docs/archive/design-2026-10/`(旧设计 / 调研 / ADR) | **保留在归档位** | 决策的上下文比结论更值钱;ROADMAP D-1 决定"先保留,确认无用后 `git rm -r`" |
| `docs/design/`(第 1 轮四件) | **保留在原位** | ⚠ **不能移动**:ADR-0035/0036/0037 的正文里直接链到 `docs/design/*.md`,而 **ADR 正文不可变** ⇒ 移动会制造断链 |
| `docs/design/round2/`(第 2 轮四件) | **保留** | 现行设计的一部分(ADR-0039 的推导过程) |
| `docs/design/overview.md` / `handbook.md` / `implementation-plan.md` | **保留** | 三个不同读者的入口:设计总览 / 场景手册 / 施工路线 |
| `docs/design/selfcheck.py` | **保留并扩展** | "每条声明都要被自动核对"这条纪律的载体(86 项) |
| `docs/adr/0038` 正文 | **不动** | 已被 ADR-0039 取代的那一行**只改状态行**,正文保持原样(仓库规约) |

---

## 4. 真源与推论的关系

```
SPACE.md(第一性)  ──┬──▶ REQUIREMENTS.md(要什么)  ──┐
                    └──▶ CASES.md(场景)          ──┴──▶ design/(怎么设计) ──▶ adr/(定下来的决策)
                                                              │
                                                              └──▶ implementation-plan.md(怎么施工)
```

- **真源 = SPACE + REQUIREMENTS + CASES**;`design/` 与 `adr/` 是**推论**,可以随时被新 ADR 取代(取代时只改旧 ADR 的状态行);
- **归档件不是约束** —— 它们是上下文(引用即可,不要继承结论)。

---

## 5. 下一轮的输入与产出(现在是实现)

| | 内容 |
|---|---|
| **输入** | `docs/SPACE.md` + `docs/CASES.md` + `docs/REQUIREMENTS.md` §11–§13 + `docs/design/`(现行设计) |
| **过程** | **M0 规格 → M1 竖切 → M2 批量 →(M2-C 纯 Rust 化)→ M3 并行 → M4 复核 → M5 跨机**(见 [`design/implementation-plan.md`](./design/implementation-plan.md)) |
| **产出** | 可跑的内核 + 新回归基线 + 每次里程碑回填"实测 vs 设计承诺" |
| **状态** | ✅ **设计已定(两轮)· M1-R(Rust 内核竖切)· M2(批量台账)· M2-C(纯 Rust 化)都已落成** —— 语义全部保留(四槽格式 · 16 条不变量 · 能力式供给 · 逐对象判定 · **参数覆盖在装载期** · **批量台账是索引不是总判断**);正式内核 = **Rust**([ADR-0040](./adr/0040-rust-core-and-extension-boundary.md));**仓库里只剩 Rust**(Python 参考实现与**差分对拍已退役** —— 见 [`design/cleanup-rust-only.md`](./design/cleanup-rust-only.md))⇒ 差分对拍的位置由**快照层**接管;下一步 **M3 切分器** |
| **当前提示词** | ★ **当前没有待投喂的提示词** —— 刚消费掉的那份是 [`../prompts/design/cleanup-rust-only.md`](../prompts/design/cleanup-rust-only.md)(**纯 Rust 化**:内核 · 验收套件 · 跑测器 · 生成器全是 Rust),产出在 [`design/cleanup-rust-only.md`](./design/cleanup-rust-only.md);**下一轮(M3 并行)的提示词待写** |
| **再往后的提示词** | 待写(M2 之后是 **M3 并行/切分** / M4 复核 / M5 跨机)· 更远:O 组(检查层 / 量纲 / 承诺对账 / 过拟合可见性)—— 放 [`../prompts/design/`](../prompts/design/README.md) |

---

## 6. 规约(仍然有效)

| # | 规约 | 来源 |
|---|---|---|
| 1 | **需求与案例是唯一真源**;任何结论都要能追溯到需求条目或案例编号 | 本轮决定 |
| 2 | **ADR 一条决策一篇,编号递增,正文不可变**;推翻靠新 ADR + 旧的状态改 `Superseded by NNNN` | ADR-0009 / 0010 |
| 3 | **归档不删**:归档件保留在 git 与 `archive/`,但**不参与推演**;确认无用后可整体删除 | 本轮决定 |
| 4 | **文档与提示词分组**:`docs/` 长期真源,`prompts/` 一次性 | ADR-0009 |
| 5 | **工程独立成 git 仓库**:分支 + 里程碑 tag,不改历史,不 force push | ADR-0010 |
| 6 | **回归基线必须钉住"预期失败"**;每 session 结束必须 `selftest` 全绿 | ADR-0007 |
| 7 | **设计文档的声明要有自动核对**(`python3 docs/design/selfcheck.py`) | LESSONS §6 |
