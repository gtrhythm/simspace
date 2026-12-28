<div align="center">

# SimSpace

**An agent-facing multi-fidelity simulation runtime.**
**面向 Agent 的多保真仿真运行时**

*Put parts, behaviours and criteria into an empty 3D space — get back a verdict you can check.*

[![CI](https://github.com/__GITHUB_OWNER__/simspace/actions/workflows/ci.yml/badge.svg)](https://github.com/__GITHUB_OWNER__/simspace/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Rust 1.99.1](https://img.shields.io/badge/rust-1.99.1%20pinned-orange.svg)](kernel-rs/rust-toolchain.toml)
[![Zero deps](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](kernel-rs/Cargo.toml)

![SimSpace — coffee-machine actuator: layout, clearance, and travel budget](apps/coffee-switch-actuator/media/usage-demo.gif)

</div>

---

## The short version

> **SimSpace is an empty 3D space.**
> You put *members* into it (parts, part-stacks, birds, bicycles, atoms), give them
> *properties* (shape, material, tolerance), add *functions* (how they touch, grind,
> ride, stay balanced), and finally add *criteria* (what counts as passing).
>
> The system does exactly five things: **advance time · record the process · refine the
> step size · cut the work into parallel pieces · hand back the conclusion and the log
> in one envelope.**
>
> It does not know rigid bodies, atoms, materials, or what "passing" means — you put
> all of that in.

**The deliverable is not a simulation. It is a reviewable verdict.**

---

## What you actually get back

A run returns an **envelope**. Every record in it answers four questions — and the
fourth one is the one most simulators skip.

```jsonc
{
  "conclusion": "不成立",              // ① holds · does not hold · CANNOT JUDGE
  "witness": {                        //   ← when it fails, WHERE it failed
    "quantity": "gap",
    "target":   "j_batt_in_bay",
    "dimension": "m",
    "value": 0.0002801,
    "threshold": 0.0002,
    "margin": -8.01e-05,               //   ← how far it missed, signed
    "time": 0.001,
    "mode": "pair"
  },
  "dependency": { … },                // ② WHICH definition, extension, parameters,
                                      //   and time-window this conclusion rests on
  "uncovered": {                      // ③ WHAT WAS NOT CHECKED — stated, not implied
    "boundary": [
      "系统不核验物理正确性:物理模型的正确性由外部承担",
      "系统不核验连续性与逼近误差(那是外部函数的性质)",
      "…"
    ]
  }
}
```

Three things make this different from a normal simulation result:

| | Normal simulator | SimSpace |
|---|---|---|
| **Verdict states** | pass / fail | **holds · does not hold · cannot judge** — "could not decide" is a *first-class* outcome, never silently a pass |
| **On failure** | a number | a **witness**: which quantity, at what instant, on which target, measured vs threshold, and the signed margin |
| **Trust** | implicit | **graded** — every conclusion names its dependencies *and* the slots it did not cover |

> **Why the third state matters.** Requirement R7: *"failure must be bounded"* — a
> non-terminating program must produce a structured error plus a witness point.
> That means **"did not finish" and "finished and failed" must be distinguishable.**
> A simulator that reports only pass/fail cannot tell those apart, so it is forced
> to report the inconvenient one as a pass.

---

## How it is put together

```
                       ┌──────────────────────────────────────┐
   agent writes        │  space definition + behaviour library │
   ───────────────────▶│  + criteria  (five sections)         │
                       └───────────────┬──────────────────────┘
                                       │  load-time checks
                                       ▼
   ┌───────────────────────────────────────────────────────────────────┐
   │  simspace-kernel            Rust · ZERO third-party dependencies  │
   │  advance time · record · refine step · parallelise · adjudicate   │
   └───┬───────────────────────────────────────────────┬───────────────┘
       │                                               │
       │ state                                         │ frames
       ▼                                               ▼
   ┌──────────────┐   ← the ruler (language-neutral)  ┌──────────────┐
   │ conformance  │     169 cases / 169 snapshots       │  renderkit   │
   │ cases+snapshots│    field-by-field comparison     │  observation │
   └──────────────┘                                    └──────────────┘
             │                                                 │
             ▼                                                 ▼
      verdict + envelope                            frames / mesh / CAD
```

**One dependency direction.** `simspace-kernel` is pure physics and does not know
that rendering exists. `renderkit` is the observation side and can be swapped for a
different implementation — the kernel, the verdicts and the store layer are unaffected
by who drew the picture.

**Zero third-party dependencies.** Not just the kernel — the test runner and the
generators live in the same crate, so there is no `serde`, no `numpy`, no vendored
code anywhere. The build is reproducible offline, and there is no transitive
dependency licence to track.

---

## Quick start

```bash
git clone https://github.com/__GITHUB_OWNER__/simspace.git
cd simspace

# Build the kernel — no network needed, zero third-party crates
cargo build --release --manifest-path kernel-rs/Cargo.toml

# Unit tests            → 141 passed
cargo test --release --manifest-path kernel-rs/Cargo.toml

# The ruler             → 169/169, snapshots compared field by field
./kernel-rs/target/release/conformance

# One case, verbose / machine-readable
./kernel-rs/target/release/conformance --case m1-20-faces --verbose
./kernel-rs/target/release/conformance --json
```

If a semantic change is intentional, rewrite the snapshots **and review them by hand**:

```bash
./kernel-rs/target/release/conformance --update-snapshots
```

---

## What it looks like

The kernel produces geometry, drawings and delivery packages — not just numbers.

<div align="center">

| | |
|---|---|
| ![Laser engraver — isometric assembly](apps/laser-engraver/media/visual-model.png) | ![Laser engraver — wireframe with part legend](apps/laser-engraver/media/machine-model.png) |
| **Laser engraver** — shaded isometric, generated from the space definition | **Laser engraver** — wireframe + legend; every dimension traces back to one source |

</div>

Each app ships its own space definition, behaviour library, catalogue, criteria and run
scripts under `apps/<app>/` — plus a **dynamic CAD delivery package** (per-pose STEP,
GLB animation, motion manifest, preview frames) produced by the same pipeline that
ran the physics.

---

## Applications

| App | What it is |
|---|---|
| [`rc-plane`](apps/rc-plane/) | RC aircraft — flap dynamics, ground run, fit and clearance checks |
| [`flap-plane`](apps/flap-plane/) | Flap-aerodynamics variant set — lift ratios, control-surface effectiveness |
| [`laser-engraver`](apps/laser-engraver/) | Laser engraver — travel limits, focal calibration, closed-loop engraving, G-code export, dynamic CAD delivery |
| [`telehand`](apps/telehand/) | Wearable teleoperation hand — cable loss, tip force, assist gain, backlash |
| [`coffee-switch-actuator`](apps/coffee-switch-actuator/) | Coffee-machine switch actuator — Bluetooth-driven actuator, fit & clearance, 3D-printed BOM |
| [`lab-thermal`](apps/lab-thermal/) | Lab thermal / utility rig — thermal chains, sensor feedback |
| [`benchmark`](apps/benchmark/) | Performance and regression benchmarks |

---

## The seven requirements

The contract the system is built against ([`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)):

| # | Requirement |
|---|---|
| **R1** | The deliverable is a **reviewable verdict**, not a simulation |
| **R2** | The user is an **agent**: the system evaluates written criteria, it does not guess intent |
| **R3** | **Expressiveness is unbounded** — and expressiveness and trustworthiness are two independent things |
| **R4** | **Trust is graded, not boolean**: every conclusion states its confidence tier, what was *not* checked, and which run produced it |
| **R5** | **The physics question belongs to the asker**: the system lays out candidates, costs and applicable ranges; it does not decide |
| **R6** | **Performance is a first-class constraint**: what decides it is call granularity + compile eligibility, not the language name |
| **R7** | **Failure must be bounded**: structured error + witness point; *"did not finish"* and *"finished and failed"* must be distinguishable |

---

## Repository map

```
simspace/
├── kernel-rs/          # ★ the physics kernel — Rust, zero third-party deps
│   └── src/bin/        #   the test runner & generators live in the same crate
├── renderkit/          #   render side — observation contract + rasterizer
├── conformance/        # ★ the ruler: cases/ + snapshots/ (language-neutral)
├── apps/               #   7 applications built on the kernel
├── docs/               #   REQUIREMENTS.md + CASES.md are the two sources of truth
│   ├── design/         #     current design
│   ├── adr/            #     decision records (immutable bodies)
│   └── archive/        #     the previous framework, fully archived
├── prompts/            #   design-discussion prompts
├── tools/              #   packaging / validation / delivery scripts
└── viewer/             #   container front-end assets
```

---

## Current status

Measured on the committed tree:

```
Rust unit tests    141 passed / 0 failed
Conformance        169 / 169 passed  (169 snapshots compared field by field)
Design self-check  421 / 421 passed
```

**Known gap, stated rather than hidden** — the kernel's per-member-step cost measures
**≈9.0–10.5 µs** (`8998.4 ns` idle · `10533.6 ns` under concurrent load) against the
`200.0 ns` budget written into ADR-0040. The gap is recorded and analysed in
[`docs/design/implementation-r1.md`](docs/design/implementation-r1.md) §6; the budget is
deliberately *not* relaxed.

Other honest boundaries are tracked as `B-*` entries in
[`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) and [`docs/LESSONS.md`](docs/LESSONS.md).

---

## Documentation

| Document | Read it when |
|---|---|
| [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) | **Source of truth #1** — the requirements (R1–R7 + SP-*) |
| [`docs/CASES.md`](docs/CASES.md) | **Source of truth #2** — the case battery every design must survive |
| [`docs/design/overview.md`](docs/design/overview.md) | **Plain-language overview** — what it is, how it works, how complete it is, what needs a human decision |
| [`docs/design/handbook.md`](docs/design/handbook.md) | **Plain-language handbook** — what each scenario can do, and why not |
| [`docs/USAGE.md`](docs/USAGE.md) | How to **write a definition** — the programming model in one page |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | How to **build a thing** — first principles → vocabulary → API → two scenarios end to end |
| [`docs/adr/README.md`](docs/adr/README.md) | Decision records — bodies are immutable; a reversal needs a new ADR |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Status board |
| [`docs/LESSONS.md`](docs/LESSONS.md) | The dead ends, and the list of topics that are not to be reopened |
| [`conformance/README.md`](conformance/README.md) | How the ruler works and how to run it |

---

## Assets and licensing

All binary assets in `apps/*/assets/` are **self-made and programmatically
generated**, licensed **CC0-1.0**, and each app ships a provenance manifest recording
origin, licence and sha256:

```
apps/<app>/assets/manifest.json
```

The design rule is: *an asset is not a file — an asset is a bundle of bytes someone
else can re-acquire, plus a piece of paper saying where they came from.*

Code is **MIT** ([`LICENSE`](LICENSE)). The Rust kernel and the render side have
**zero third-party runtime dependencies**, so there is no transitive dependency
licence to track.

---

## Contributing

1. Requirements and cases come **first** — a new capability starts as an `SP-*` in
   `docs/REQUIREMENTS.md` and a case in `docs/CASES.md`, then a design, then code.
2. **ADRs are immutable.** To overturn one, add a new ADR and mark the old
   `Superseded by NNNN`. Never rewrite published history; use branches and tags.
3. Every claim needs a **machine check**. "It should work" is not evidence; a
   command, a date and a number are.
4. Never hide a gap — register it as a `B-*` boundary.

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the full checklist.

CI runs the unit tests and the full conformance suite on every push.

---

<div align="center">

## 中文说明

</div>

### 一句话

> **SimSpace 是一个空的三维空间。**
> 你往里放**成员**(零件、零件堆、鸟、自行车、原子),给它**属性**(形状、材料、公差),
> 再放**函数**(怎么碰、怎么磨、怎么骑车、怎么保持平衡),最后放**判据**(什么算合格)。
> 系统只做五件事:**把时间推着走、把过程记下来、把步子调细、把活切开并行、把结论和日志统一交出去。**
> 它不认识刚体、不认识原子、不认识材料、不认识"什么算通过" —— 这些全是你放进去的。

### 交付物不是一次仿真,是一次**可复核的判定**

一次运行交回一个**信封**,每条记录回答四个问题 —— 第四个是多数仿真系统不做的那一个:

| 槽 | 内容 |
|---|---|
| ① 结论 | **成立 / 不成立 / 判不了** —— "判不了"是一等公民,绝不悄悄算成通过 |
| ② 见证点 | 不成立时:**哪个量、哪个时刻、哪个对象、实测 vs 阈值、差多少(带符号)** |
| ③ 依赖 | 这个结论**站在**哪个定义、哪个扩展、哪组参数、哪个时间窗上 |
| ④ 未覆盖 | **明确写出哪些没查** —— 不靠"没提到"来暗示 |

失败也必须有界(**R7**):任何程序(哪怕不终止)都要被截断成**结构化错误 + 见证点**,
所以**"跑不完"和"跑完没通过"必须分得开**。只报 pass/fail 的系统分不开这两者,
于是只好把不方便报的那一个报成通过。

### 目录

```
simspace/
├── kernel-rs/       # ★ 纯物理内核 —— Rust,零第三方依赖;跑测器与生成器也在这个 crate 里
├── renderkit/       #   渲染侧 —— 观测侧口径 + 渲染核心 + 外部程序
├── conformance/     # ★ 唯一的尺子 —— 用例(cases)+ 金标快照(snapshots),语言中立
├── apps/            #   7 个应用:rc-plane / flap-plane / laser-engraver / telehand
│                    #   / coffee-switch-actuator / lab-thermal / benchmark
├── docs/            #   两份真源(REQUIREMENTS.md + CASES.md)+ 现行设计 + ADR + 归档
├── prompts/         #   设计讨论提示词
├── tools/           #   打包 / 校验 / 交付脚本
└── viewer/          #   容器前端资产
```

**两个 crate,一条依赖方向**:`simspace-kernel`(纯物理)**不知道渲染的存在**;
`renderkit`(观测侧)可以被换实现,内核、判定结论与存储层都不受"谁画的"影响。

### 怎么跑

```bash
# 编内核(零第三方依赖 ⇒ 构建不依赖网络)
cargo build --release --manifest-path kernel-rs/Cargo.toml

# 单测 —— 141 条全过
cargo test --release --manifest-path kernel-rs/Cargo.toml

# 验收套件 —— 169/169,快照逐字段比对
./kernel-rs/target/release/conformance

# 设计文档自检 —— 421/421
python3 docs/design/selfcheck.py
```

### 已知缺口(诚实登记)

内核每成员每步实测 **≈9.0–10.5 µs**(空载 `8998.4 ns` · 并发时 `10533.6 ns`),
高于 ADR-0040 写死的 `200.0 ns` 预算。
差距已记录并分析于 [`docs/design/implementation-r1.md`](docs/design/implementation-r1.md) §6
—— **预算不放水**。其余诚实边界登记在 `docs/REQUIREMENTS.md` 的 `B-*` 与
[`docs/LESSONS.md`](docs/LESSONS.md)。

### 规约

- **需求与案例是唯一真源**;归档件不参与推演;
- **ADR 正文不可变**:推翻靠新 ADR + 旧的改 `Superseded by NNNN`;
- 每条结论必须配**机检** —— "应该能跑"不是证据,命令 + 日期 + 数字才是;
- 不改写已发布的历史,用分支和标签。

---

<div align="center">
<sub>SimSpace · MIT · 2026</sub>
</div>
