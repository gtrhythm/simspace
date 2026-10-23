# prompts —— 只剩"还没投喂"的提示词

> **当前:`prompts/design/` 里有一个待投喂的提示词**:
> [`design/capability-and-manual.md`](./design/capability-and-manual.md) ——
> **能力对账 + 表达力用例 + 编程模型手册**(并行之前的准备轮):
> ①框架**符不符合设计预期**(表达力矩阵:43 条主案例逐条判"能不能表达")·
> ②**更多例子看表达能力与效果**(≥ 8 条正向用例)·
> ③**使用说明**(`docs/USAGE.md` —— 编程模型手册)。
> ⚠ **这一轮是并行的底座**:并行要在这些用例上证明"切分前后输出不变" ⇒ 做完它,M3 才该开工。
> —— 刚消费掉的那份是
> [`design/cleanup-rust-only.md`](./design/cleanup-rust-only.md) ——
> **纯 Rust 化**(2026-10-23 消费完):把仓库里最后一点 Python 去掉(内核 · 测试 · 夹具 · 适配器 · **跑测器** · **生成器**)
> ⇒ **一个 `.py` 都不留**。⚠ **先补网,再删实现**:删掉差分对拍之前,
> 必须先把**逐字段快照 + Rust 白盒测试 + Rust 生成器**补上。
> 施工图与产出:[`../docs/design/cleanup-rust-only.md`](../docs/design/cleanup-rust-only.md)。
> 再上一份:[`design/implementation-m2-batch.md`](./design/implementation-m2-batch.md) ——
> **实现 M2(批量台账)**:参数覆盖在**装载期**做(原来只进出处、不改定义)
> ⇒ 一批变体各跑各的 ⇒ 出一份**批量台账**
> ((变体 × 作用对象) → 记录引用 + 未判到项 + 预算消耗);
> **台账是索引,不是总判断** —— "存在/不存在"归调用方在台账上组装。
> 产出在 [`../docs/design/implementation-m2.md`](../docs/design/implementation-m2.md)。
> 更上一轮的 [`design/implementation-r1-rust.md`](./design/implementation-r1-rust.md)(M1-R)已消费
> —— 产出是**正式内核(Rust)** + **语言中立验收套件(81 个用例)** + **差分对拍逐字段一致**
> (⚠ **差分对拍已于 2026-10-23 退役**);
> 再往后的 O 组(检查层 / 量纲 / 承诺对账 / 过拟合可见性)提示词**待写**。
>
> ⚠ **M1-R 已经做完了**(2026-10-22):Rust 内核 + 81 个用例的验收套件 + 差分对拍 81/81(⚠ **差分对拍 2026-10-23 起已退役**)+
> 热路径重做(每成员每步 ≈ 38 µs ⇒ ≈ 7–13 µs)+ 三个应用场景用例。
> **续做的交接单**:[`handoff-m1r-rust.md`](./handoff-m1r-rust.md)
> (现状 · 已定的约定 · 还差什么 · 怎么验证 · 不要做什么);
> 本轮的完整说明:[`../docs/design/implementation-r1.md`](../docs/design/implementation-r1.md)。

## 目录

| 目录 | 是什么 |
|---|---|
| [`design/`](./design/README.md) | **活提示词**:还没投喂的提示词(当前 = **能力对账 + 表达力用例 + 编程模型手册**) |
| [`archive/`](./archive/README.md) | **已消费**的提示词:投喂过、使命结束 |

## 公共约定(下一轮 session 仍然适用)

| # | 约定 |
|---|---|
| 1 | **只做设计推演,不做实现**:不讨论改哪个文件、工时、类图、函数签名 |
| 2 | **真源 = 第一性定义(`docs/SPACE.md`)+ 场景清单(`docs/CASES.md`)+ 需求口径(`docs/REQUIREMENTS.md`)**;归档件只作对照材料,**不自动继承结论**;**不要重开 `docs/LESSONS.md` §6 的 8 个议题** |
| 3 | **每条结论配一个具体反例**;每条结论标来源(需求条目号或案例编号) |
| 4 | **不许收在"取决于场景"**:每个问题选一条路并说明代价 |
| 5 | **拿不准外部事实就标"待核实"**,不许凭记忆断言 |
| 6 | **ADR 正文不可变**:要推翻就写新 ADR,并把旧的"状态"改成 `Superseded by NNNN` |
| 7 | **文档路由**:需求变更 ⇒ 改 `docs/REQUIREMENTS.md`;案例变更 ⇒ 改 `docs/CASES.md`;设计产出 ⇒ 新建 `docs/design/`;**既有文档末尾追加,不改既有章节** |
| 8 | **提交**:一条分支 `session/<名字>`、一次提交、里程碑 tag;不改历史、不 force push |
| 9 | **验收**:文档链接 0 断链;若本轮有实现改动,则 `selftest` 必须全绿 |

## 环境

- 项目根:`/data/wyc/for_docker/simspace`;容器内:`/opt/simspace/{viewer,prompts,docs,kernel-rs,conformance}`(除 viewer 外热挂载);
- ✅ **正式内核 = Rust**(`kernel-rs/`;M2-C 之后**仓库里只剩 Rust** —— 内核 · 验收套件 · 跑测器 · 用例生成器全是 Rust);
  ⚠ **Python 版(`kernel/`)已于 2026-10-23 删除** ⇒ **差分对拍随之退役**(没有第二套实现了)⇒ 它的位置由**快照层**接管:
  套件 **100 个用例** + 快照 **100 个** + **Rust 单元测试 35 条**;**仍然没有 HTTP 服务**(按设计关闭);
  ⇒ **现在的下一步 = M3 切分器**,路线见 [`../docs/design/implementation-plan.md`](../docs/design/implementation-plan.md);
  M1-R 的续做交接单见 [`handoff-m1r-rust.md`](./handoff-m1r-rust.md);
- 宿主机现成工具链:`gcc/g++ 11.4`、`python3 3.10`、**`rustc/cargo 1.99.1`**(rustup 装的,`~/.cargo/bin`;
  走 TUNA 镜像,直连 static.rust-lang.org 会超时);版本**钉死**在 `kernel-rs/rust-toolchain.toml`;
- 查外部资料:宿主机有代理(经 clash)—— 容器内用 `http://host.docker.internal:17890`;优先 GitHub API / arXiv API / 官方文档。
