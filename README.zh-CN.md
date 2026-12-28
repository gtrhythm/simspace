<div align="center">

# SimSpace

**面向 Agent 的多保真仿真运行时**
**An agent-facing multi-fidelity simulation runtime**

*把零件、行为与判据放进一个空的三维空间 —— 拿回一份你能复核的判定结论。*

[![CI](https://github.com/__GITHUB_OWNER__/simspace/actions/workflows/ci.yml/badge.svg)](https://github.com/__GITHUB_OWNER__/simspace/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Rust 1.99.1](https://img.shields.io/badge/rust-1.99.1%20pinned-orange.svg)](kernel-rs/rust-toolchain.toml)
[![Zero deps](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](kernel-rs/Cargo.toml)

[English](README.md) · **[简体中文](README.zh-CN.md)**

![SimSpace —— 咖啡机开关执行器:布局、间隙与行程预算](apps/coffee-switch-actuator/media/usage-demo.gif)

</div>

---

## 一句话

> **SimSpace 是一个空的三维空间。**
> 你往里放**成员**(零件、零件堆、鸟、自行车、原子),给它**属性**(形状、材料、公差),
> 再放**函数**(怎么碰、怎么磨、怎么骑车、怎么保持平衡),最后放**判据**(什么算合格)。
> 系统只做五件事:**把时间推着走、把过程记下来、把步子调细、把活切开并行、把结论和日志统一交出去。**
> 它不认识刚体、不认识原子、不认识材料、不认识"什么算通过" —— 这些全是你放进去的。

**交付物不是一次仿真,是一次可复核的判定。**

---

## 你实际拿到什么

一次运行交回一个**信封**,每条记录回答四个问题 —— 第四个是多数仿真系统不做的那一个:

```jsonc
{
  "conclusion": "不成立",              // ① 成立 · 不成立 · 判不了
  "witness": {                        //   ← 不成立时,失败在哪里
    "quantity": "gap",
    "target":   "j_batt_in_bay",
    "dimension": "m",
    "value": 0.0002801,
    "threshold": 0.0002,
    "margin": -8.01e-05,               //   ← 差多少,带符号
    "time": 0.001,
    "mode": "pair"
  },
  "dependency": { … },                // ② 这个结论**站在**哪个定义、哪个扩展、
                                      //   哪组参数、哪个时间窗上
  "uncovered": {                      // ③ **哪些没查** —— 写出来,不是靠"没提到"
    "boundary": [
      "系统不核验物理正确性:物理模型的正确性由外部承担",
      "系统不核验连续性与逼近误差(那是外部函数的性质)",
      "…"
    ]
  }
}
```

三点让它和普通仿真结果不一样:

| | 普通仿真系统 | SimSpace |
|---|---|---|
| **结论有几种** | 通过 / 不通过 | **成立 · 不成立 · 判不了** —— "判不了"是**一等**结果,绝不悄悄算成通过 |
| **失败时给什么** | 一个数 | 一个**见证点**:哪个量、哪个时刻、哪个对象、实测 vs 阈值、差多少(带符号) |
| **信任怎么表达** | 隐含 | **分级** —— 每条结论都写明它的依赖,**以及它没覆盖的槽** |

> **第三种状态为什么重要。** 需求 R7:*"失败必须有界"* —— 任何程序(哪怕不终止)都要被截断成
> **结构化错误 + 见证点**。这就要求**"跑不完"和"跑完没通过"必须分得开**。
> 只报通过/不通过的系统分不开这两者,于是只好把不方便报的那一个报成通过。

---

## 它是怎么搭起来的

```
                       ┌──────────────────────────────────────┐
   agent 写下          │  空间定义 + 行为库 + 判据            │
   ───────────────────▶│  (五段:成员/函数/属性/判据/设置)    │
                       └───────────────┬──────────────────────┘
                                       │ 装载期检查
                                       ▼
   ┌───────────────────────────────────────────────────────────────────┐
   │  simspace-kernel            Rust · **零第三方依赖**              │
   │  推时间 · 记过程 · 调步子 · 切并行 · 作判定                     │
   └───┬───────────────────────────────────────────────┬───────────────┘
       │ 状态                                          │ 帧
       ▼                                               ▼
   ┌──────────────┐   ← 尺子(语言中立)                ┌──────────────┐
   │ conformance  │     169 用例 / 169 快照            │  renderkit   │
   │ cases+snapshots│    逐字段比对                    │   观测侧     │
   └──────────────┘                                    └──────────────┘
             │                                                 │
             ▼                                                 ▼
      判定结论 + 信封                             帧 / 网格 / CAD 交付件
```

**一条依赖方向。** `simspace-kernel` 是纯物理,**不知道渲染的存在**;`renderkit` 是观测侧,
可以被换实现 —— 内核、判定结论与存储层都不受"谁画的"影响。

**零第三方依赖。** 不只是内核 —— 跑测器与生成器也住在同一个 crate 里,所以仓里没有
`serde`、没有 `numpy`、没有 vendored 代码。构建可离线复现,也没有传递依赖许可要追。

---

## 快速开始

```bash
git clone https://github.com/__GITHUB_OWNER__/simspace.git
cd simspace

# 编内核 —— 不需要网络,零第三方 crate
cargo build --release --manifest-path kernel-rs/Cargo.toml

# 单测                → 141 passed
cargo test --release --manifest-path kernel-rs/Cargo.toml

# 那把尺子            → 169/169,快照逐字段比对
./kernel-rs/target/release/conformance

# 只跑一个用例 / 看细节 / 机读报告
./kernel-rs/target/release/conformance --case m1-20-faces --verbose
./kernel-rs/target/release/conformance --json
```

若语义变更是**有意**的,显式重写快照并**人工评审**:

```bash
./kernel-rs/target/release/conformance --update-snapshots
```

---

## 长什么样

内核产出的是几何、图纸与交付包,不只是数字。

<div align="center">

| | |
|---|---|
| ![激光雕刻机 —— 着色等轴测](apps/laser-engraver/media/visual-model.png) | ![激光雕刻机 —— 线框与图例](apps/laser-engraver/media/machine-model.png) |
| **激光雕刻机** —— 着色等轴测,由空间定义生成 | **激光雕刻机** —— 线框 + 图例;每个尺寸都能追回同一个出处 |

</div>

每个应用自带空间定义、行为库、目录、判据与运行脚本(`apps/<app>/`),
外加一份**动态 CAD 交付包**(逐姿态 STEP、GLB 动画、motion manifest、预览帧)——
由跑物理的同一条流水线产出。

---

## 应用

| 应用 | 是什么 |
|---|---|
| [`rc-plane`](apps/rc-plane/) | 遥控飞机 —— 襟翼动力学、地面滑跑、装配与间隙检查 |
| [`flap-plane`](apps/flap-plane/) | 扑翼变体集 —— 升力比、控制面有效性 |
| [`laser-engraver`](apps/laser-engraver/) | 激光雕刻机 —— 行程上限、焦点标定、闭环雕刻、G-code 导出、动态 CAD 交付 |
| [`telehand`](apps/telehand/) | 穿戴式遥操作手 —— 缆绳失效、末端力、助力增益、侧隙 |
| [`coffee-switch-actuator`](apps/coffee-switch-actuator/) | 咖啡机开关蓝牙执行器 —— 装配与间隙、3D 打印 BOM |
| [`lab-thermal`](apps/lab-thermal/) | 实验室热学/公用台 —— 热链、传感反馈 |
| [`benchmark`](apps/benchmark/) | 性能与回归基准 |

---

## 七条需求

系统据以建造的契约([`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)):

| # | 需求 |
|---|---|
| **R1** | 交付物是一次**可复核的判定结论**,不是一次仿真 |
| **R2** | 使用者是 **Agent**:系统对写下来的判据求值,不猜意图 |
| **R3** | **表达力不设上限** —— 表达力与可信度是两件独立的事 |
| **R4** | **信任是分级的量,不是布尔**:每条结论都写明它的信任档、哪些**没查**、出自哪次运行 |
| **R5** | **谁的问题归谁**:系统摆出可行候选、代价与适用范围,不替提问者做决定 |
| **R6** | **性能是一等约束**:决定性能的是调用粒度 + 编译资格,不是语言名字 |
| **R7** | **失败必须有界**:结构化错误 + 见证点;"跑不完"与"跑完没通过"必须分得开 |

---

## 仓库地图

```
simspace/
├── kernel-rs/          # ★ 物理内核 —— Rust,零第三方依赖
│   └── src/bin/        #   跑测器与生成器也住在同一个 crate 里
├── renderkit/          #   渲染侧 —— 观测侧口径 + 光栅化器
├── conformance/        # ★ 那把尺子:cases/ + snapshots/(语言中立)
├── apps/               #   7 个建在内核上的应用
├── docs/               #   REQUIREMENTS.md + CASES.md 是两份真源
│   ├── design/         #     现行设计
│   ├── adr/            #     决策记录(正文不可变)
│   └── archive/        #     上一轮框架,完整归档
├── prompts/            #   设计讨论提示词
├── tools/              #   打包 / 校验 / 交付脚本
└── viewer/             #   容器前端资产
```

---

## 当前状态

在已提交的树上实测:

```
Rust 单测      141 passed / 0 failed
验收套件        169 / 169 passed(169 个快照逐字段比对)
设计自检        429 / 429 passed
```

**已知缺口,写出来而不是藏起来** —— 内核每成员每步实测 **≈9.0–10.5 µs**
(空载 `8998.4 ns` · 并发时 `10533.6 ns`),而 ADR-0040 写死的预算是 `200.0 ns`。
差距已记录并分析于 [`docs/design/implementation-r1.md`](docs/design/implementation-r1.md) §6;
**预算刻意不放水**。

其余诚实边界登记为 `docs/REQUIREMENTS.md` 与 `docs/LESSONS.md` 里的 `B-*` 条目。

### 数字在多语言之间是机检的

本 README 有多个语言版本,数字很容易漂 —— 英文版写着 `169`,中文版还留着 `168`。
为了让这种事**不可能发生**,**每个语言版本都带完全相同的那份口径清单**,
[`docs/design/selfcheck.py`](docs/design/selfcheck.py) 会在各版本之间、或与实测之间
对不上时让构建变红。

```text
conformance_cases           = 169
unit_tests                  = 141
design_selfcheck            = 429
applications                = 7
budget_ns_per_member_step   = 200.0
measured_ns_per_member_step = 8998.4..10533.6
```

前四项从树上量出来;后两项是预算与实测区间。
跨文件数字的唯一出处是 [`docs/design/README.md`](docs/design/README.md) §3.1。

---

## 文档

| 文档 | 什么时候看 |
|---|---|
| [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) | **真源 #1** —— 需求(R1–R7 + SP-*) |
| [`docs/CASES.md`](docs/CASES.md) | **真源 #2** —— 每个设计都必须扛住的案例集 |
| [`docs/design/overview.md`](docs/design/overview.md) | **人话版总览** —— 系统是什么 · 怎么运转 · 完成度如何 · 哪些需要人拍板 |
| [`docs/design/handbook.md`](docs/design/handbook.md) | **人话手册** —— 每个场景能做什么、不能做什么(为什么) |
| [`docs/USAGE.md`](docs/USAGE.md) | 怎么**写定义** —— 编程模型一页纸 |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | 怎么**造一个东西** —— 第一性 → 词汇 → API → 两个场景走到底 |
| [`docs/adr/README.md`](docs/adr/README.md) | 决策记录 —— 正文不可变;推翻靠新 ADR |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | 状态看板 |
| [`docs/LESSONS.md`](docs/LESSONS.md) | 走过的弯路,以及不许重开的议题清单 |
| [`conformance/README.md`](conformance/README.md) | 那把尺子怎么工作、怎么跑 |

---

## 资产与授权

`apps/*/assets/` 下的全部二进制资产都是**自产且程序化生成**的,授权 **CC0-1.0**,
每个应用都带一份来源清单,记录出处、许可与 sha256:

```
apps/<app>/assets/manifest.json
```

设计上的规矩是:*资产不是"文件" —— 资产是一串别人能重新拿到、并且知道能不能用的字节,
加上一张写着来路的纸。*

代码是 **MIT**([`LICENSE`](LICENSE))。Rust 内核与渲染侧**零第三方运行时依赖**,
所以没有传递依赖许可要追。

---

## 贡献

1. 需求与案例**先行** —— 新能力先落 `docs/REQUIREMENTS.md` 的 `SP-*` 与 `docs/CASES.md` 的案例,
   再做设计,最后才写代码。
2. **ADR 不可变。** 推翻一个决策 = 加一个新 ADR + 旧的改成 `Superseded by NNNN`。
   不改写已发布的历史;用分支和标签。
3. 每条结论都要配**机检**。"应该能跑"不是证据;**命令 + 日期 + 数字**才是。
4. 别藏缺口 —— 登记成 `B-*` 诚实边界。

完整清单见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

CI 每次 push 都跑单测与全套验收。

---

<div align="center">
<sub>SimSpace · MIT · 2026</sub>
</div>
