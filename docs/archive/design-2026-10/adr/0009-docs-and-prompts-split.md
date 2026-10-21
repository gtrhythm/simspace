# 0009. 文档分两组:prompts/ 与 docs/

- 状态:Accepted
- 日期:2026-10-20
- 相关:docs/README.md, docs/ROADMAP.md

## 背景
设计相关的材料原本散在项目根:`docs/DESIGN.md`、`docs/ARCHITECTURE_v1.md`、`docs/BASELINE.md`,
而"给下一个 session 的提示词"在 `prompts/`。两者生命周期完全不同:
提示词是一次性消费的(做完即归档),设计文档是长期累积的(每 session 追加)。
混在一起会导致:提示词被当成文档维护、文档被当成任务清单改。

## 决策
分成两组:
- `prompts/` —— 给 Session 的提示词(执行任务用),含依赖图与公共约定。
- `docs/` —— 全局设计文档(唯一真源):`docs/DESIGN.md`(为什么)/`docs/ARCHITECTURE_v1.md`(提案与缺口表)/
  `docs/BASELINE.md`(行为契约)/`ROADMAP.md`(状态看板)/`adr/`(决策记录)。
- 项目根保留 `docs/DESIGN.md` / `docs/ARCHITECTURE_v1.md` / `docs/BASELINE.md` 三个**符号链接**指向 `docs/`,
  历史引用不失效,内容只有一份。

累积机制:每个 session 结束前做四件事 —— 更新 ROADMAP、写 ADR(有决策时)、
同步正文文档(语义→DESIGN / 行为→BASELINE / 提案落地→ARCHITECTURE 缺口表)、提交。

## 后果
- "设计文档一定要有、而且逐步累积"有了**机制**而不只是愿望:ADR 编号递增不可变,
  ROADMAP 是状态看板,正文文档按"改了什么→更新哪篇"的表路由。
- 代价:多一层目录与符号链接;跨文档引用的路径要写 `docs/...`。
- 归档的提示词留在 `prompts/` 里不动,它们记录的是"当时为什么那么做"。

## 备选
- **全部放项目根**:简单,但"任务清单"和"设计真源"会互相污染。
- **只留一份 README 汇总**:省文件,但设计文档需要能独立演进与被引用,汇总页会变成垃圾场。
