# SimSpace

**An agent-facing multi-fidelity simulation runtime.**
面向 Agent 的多保真仿真运行时 —— 把"写模型 → 系统判定 → 返回**带证据的结论** → Agent 据此迭代"做成一条可复核的流水线。

[![CI](https://github.com/__GITHUB_OWNER__/simspace/actions/workflows/ci.yml/badge.svg)](https://github.com/__GITHUB_OWNER__/simspace/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Rust](https://img.shields.io/badge/rust-1.99.1%20pinned-orange.svg)

---

## TL;DR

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

The deliverable is **not a simulation**. It is a **reviewable verdict** — every
conclusion answers *"how far do I trust this / what was not checked / which run
produced it"*.

| | |
|---|---|
| **Kernel** | Rust, **zero third-party dependencies** ([ADR-0040](docs/adr/README.md)) · ~63k LOC |
| **Toolchain** | Pinned to `1.99.1` ([kernel-rs/rust-toolchain.toml](kernel-rs/rust-toolchain.toml)) |
| **Conformance** | **169 cases / 169 snapshots**, language-neutral ([conformance/](conformance/)) |
| **Unit tests** | **141 passing** (`cargo test --release`) |
| **Applications** | 7 real apps — RC plane · flap plane · laser engraver · teleop hand · coffee-machine actuator · lab thermal rig · benchmark |
| **License** | MIT (code) · CC0-1.0 (all assets, self-made, provenance in `assets/manifest.json`) |

---

## Quick start

```bash
git clone https://github.com/__GITHUB_OWNER__/simspace.git
cd simspace

# Build the kernel (no network needed — zero third-party crates)
cargo build --release --manifest-path kernel-rs/Cargo.toml

# Unit tests → 141 passed
cargo test --release --manifest-path kernel-rs/Cargo.toml

# Conformance suite → 169/169, snapshots compared field by field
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
├── tools/              #   packaging / validation / packaging scripts
└── viewer/             #   container front-end assets
```

**Two crates, one dependency direction.** `simspace-kernel` (pure physics) does not
know that rendering exists; `renderkit` (observation) can be swapped for another
implementation without touching the kernel.

---

## The seven requirements

These are the contract the system is built against ([`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)):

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

## Applications

Each app is a self-contained simulation space on top of the same kernel.

| App | What it is |
|---|---|
| `rc-plane` | RC aircraft — flap dynamics, ground run, fit and clearance checks |
| `flap-plane` | Flap-aerodynamics variant set — lift ratios, control-surface effectiveness |
| `laser-engraver` | Laser engraver — travel limits, focal calibration, closed-loop engraving, G-code export, dynamic CAD delivery |
| `telehand` | Wearable teleoperation hand — cable loss, tip force, assist gain, backlash |
| `coffee-switch-actuator` | Coffee-machine switch actuator — Bluetooth-driven actuator, fit & clearance |
| `lab-thermal` | Lab thermal / utility rig — thermal chains, sensor feedback |
| `benchmark` | Performance and regression benchmarks |

Every app keeps its own space definition, behavior library, catalog, criteria and
run scripts under `apps/<app>/`.

---

## Current status

Measured on the committed tree:

```
Rust unit tests    141 passed / 0 failed
Conformance        169 / 169 passed  (169 snapshots compared field by field)
```

**Known gap, stated rather than hidden** — the kernel's per-member-step cost is
`10533.6 ns` against the `200.0 ns` budget written into ADR-0040. The gap is
recorded and analysed in
[`docs/design/implementation-r1.md`](docs/design/implementation-r1.md) §6; the budget
is deliberately *not* relaxed.

Other honest boundaries are tracked as `B-*` entries in
[`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) and `docs/LESSONS.md`.

---

## Documentation

| Document | Read it when |
|---|---|
| [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) | **Source of truth #1** — the requirements (R1–R7 + SP-*) |
| [`docs/CASES.md`](docs/CASES.md) | **Source of truth #2** — the case battery every design must survive |
| [`docs/design/overview.md`](docs/design/overview.md) | **Plain-language overview** — what it is, how it works, how complete it is, what needs a human decision |
| [`docs/design/handbook.md`](docs/design/handbook.md) | **Plain-language handbook** — what each scenario can do, and why not |
| [`docs/USAGE.md`](docs/USAGE.md) | How to **write a definition** — the programming model in one page |
| [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) | How to **build a thing** — first principles → vocabulary → API → walk two scenarios end to end |
| [`docs/adr/README.md`](docs/adr/README.md) | Decision records — bodies are immutable; a reversal needs a new ADR |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Status board |
| [`docs/LESSONS.md`](docs/LESSONS.md) | The dead ends, and the list of topics that are not to be reopened |
| [`conformance/README.md`](conformance/README.md) | How the ruler works and how to run it |

---

## Assets and licensing

All binary assets in `apps/*/assets/` are **self-made and programmatically
generated** (`tools/gen_mesh_parts.py` and friends), licensed **CC0-1.0**, and each
app ships a provenance manifest recording origin, license and sha256:

```
apps/<app>/assets/manifest.json
```

The design rule is: *an asset is not a file — an asset is a bundle of bytes someone
else can re-acquire, plus a piece of paper saying where they came from.*

Code is **MIT** ([`LICENSE`](LICENSE)). The Rust kernel and the render side have
**zero third-party runtime dependencies**, so there is no transitive dependency
license to track.

---

## Contributing

1. Requirements and cases come **first** — a new capability starts as an `SP-*` in
   `docs/REQUIREMENTS.md` and a case in `docs/CASES.md`, then a design, then code.
2. **ADRs are immutable.** To overturn one, add a new ADR and mark the old
   `Superseded by NNNN`.
3. Every claim needs a **machine check**. "It should work" is not evidence; a
   command, a date and a number are.
4. Never rewrite published history; use branches and tags.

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

### 它和常见仿真系统有什么不一样

多数仿真系统自带刚体、布料、粒子、网格、碰撞这些类型,参数填进表里就能算。
SimSpace 反过来:**类型、方程、判据都是你写的**,系统只负责把它**跑起来、记下来、
判完、交出证据**。

核心要求是 **R1**:交付物是一次**可复核的判定结论**,不是一次仿真。
因此每条结论都必须能回答"信到哪一档 / 哪些没查 / 出自哪次运行"(**R4**),
失败也必须有界 —— **"跑不完"和"跑完没通过"必须分得开**(**R7**)。

完整需求见 [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)(R1–R7),
案例见 [`docs/CASES.md`](docs/CASES.md)(43 条主案例 + 27 条辅案例 + 9 条缺陷探针 + 5 条体检指标)。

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
`renderkit`(观测侧)可以被换实现,内核不受影响。

### 怎么跑

```bash
# 编内核(零第三方依赖 ⇒ 构建不依赖网络)
cargo build --release --manifest-path kernel-rs/Cargo.toml

# 单测 —— 141 条全过
cargo test --release --manifest-path kernel-rs/Cargo.toml

# 验收套件 —— 169/169,快照逐字段比对
./kernel-rs/target/release/conformance
```

### 已知缺口(诚实登记)

内核每成员每步实测 `10533.6 ns`,高于 ADR-0040 写死的 `200.0 ns` 预算。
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
