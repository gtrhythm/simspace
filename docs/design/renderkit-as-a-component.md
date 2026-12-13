# renderkit —— 把渲染器收成「可独立调用的组件」

> **这份文档是落地记录 + 规格**,不是真源。它回答:
> 渲染器怎么变成一个**能被别人调用的库**,而不是"内核旁边的一个脚本"?
> 以及:组件化之后,**哪些边界被守住了**?

---

## 0. 一句话

```
simspace-kernel   纯物理内核 · 零第三方依赖(ADR-0040)
        ▲
        │ 路径依赖(第一方)
renderkit        渲染侧:观测侧口径 + 渲染核心 + 外部程序 · 零第三方运行时依赖
```

⇒ **内核不知道渲染的存在**;渲染侧是一个**可以单独调用、可以换实现**的组件。

---

## 1. 之前是什么样（组件化要解决什么）

| 问题 | 表现 |
|---|---|
| **渲染器是"脚本"不是"组件"** | 调用方只能起子进程 + 传路径;错误只能靠退出码 + stderr |
| **一份实现被当模块复制** | `cprime_studio.rs` 用 `#[path = "cprime_raster.rs"] mod obs;` 把光栅化器**当模块 include 进来** ⇒ 6k 行的实现被复制进另一个二进制 |
| **依赖方向含糊** | 渲染模块(`cprime_shade/env/light/tex`)住在 `kernel-rs/src/bin/` 里 ⇒ 它们其实**不是内核**,却住在内核包里 |
| **框架侧程序反过来依赖渲染器** | `export_pose` / `soiling_evo` 也 include 了光栅化器(为了共用"视觉映射表解析"这一份口径)⇒ 依赖方向不清 |

---

## 2. 现在是什么样

### 2.1 两个包，一条依赖方向

| 包 | 里面 | 依赖 |
|---|---|---|
| `simspace-kernel`（`kernel-rs/`） | 物理内核库 + 它的 CLI | **零第三方**（`[dependencies]` 仍为空 ✓） |
| `renderkit`（`renderkit/`） | 观测侧口径 · 渲染核心 · 全部外部程序 | 只依赖 `simspace-kernel`（路径依赖 · 第一方） |

⇒ **内核那一份一个字节没改** ⇒ ADR-0040 的边界不破。

### 2.2 搬了什么

| 从 | 到 | 说明 |
|---|---|---|
| `kernel-rs/src/bin/cprime_shade.rs` | `renderkit/src/shade.rs` | 着色(Lambert / PBR-lite / 色调映射) |
| `kernel-rs/src/bin/cprime_env.rs` | `renderkit/src/env.rs` | 环境贴图(SH-9 · mip · **Radiance `.hdr`**) |
| `kernel-rs/src/bin/cprime_light.rs` | `renderkit/src/light.rs` | 平行光与阴影深度图 |
| `kernel-rs/src/bin/cprime_tex.rs` | `renderkit/src/tex.rs` | 程序化图案 + 细节贴图 |
| `kernel-rs/src/bin/material_dsl/core.rs` | `renderkit/src/material/core.rs` | 材质 DSL 的校验/lint/断言/编译 |
| `cprime_raster.rs` · `cprime_studio.rs` · `alt_raster.rs` · `material_dsl.rs` · `export_pose.rs` · `soiling_evo.rs` | `renderkit/src/bin/` | 外部程序 |
| `cprime_raster.rs`（实现部分） | `renderkit/src/obs.rs` | ★ 观测侧口径 + 渲染实现 ⇒ **CLI 退成薄壳** |

### 2.3 ★ 二进制路径**没变**

工作区根在仓库根，但 `.cargo/config.toml` 把 target 目录**钉**在 `kernel-rs/target`：

```toml
[build]
target-dir = "kernel-rs/target"
```

⇒ `kernel-rs/target/release/cprime_raster` **照旧** ⇒ 既有脚本、机检、文档**一处都不用改路径**。

---

### 2.4 ★ CLI 退成了**薄壳**

```rust
// renderkit/src/bin/cprime_raster.rs —— 全部内容
use std::process::ExitCode;

fn main() -> ExitCode {
    renderkit::obs::run_cli()
}
```

⇒ 6k 行的实现住在**库**里（`renderkit::obs`）⇒ 二进制只做一件事：转交。
⇒ 另外三个程序（`cprime_studio` / `export_pose` / `soiling_evo`）**不再 `#[path]` 复制源码**
⇒ 改成 `use renderkit::obs;` ⇒ **"实现被当模块复制"这个毛病治好了**。

## 3. 组件的接口长什么样

```rust
// renderkit 的库接口(第一版)
pub mod env;      // 环境贴图:网格 · SH-9 · mip · .hdr
pub mod light;    // 光与阴影深度图
pub mod material; // 材质 DSL:校验/lint/断言/编译
pub mod shade;    // 着色:Lambert / PBR-lite / 色调映射
pub mod tex;      // 程序化图案 + 细节贴图(三通道 + mip/LOD)
```

⇒ 库里的模块都是**纯函数**（零 IO · 零状态）⇒ 可被任何宿主程序调用。

★ **下一步（还没做）**：把"读交接面 → 渲 → 写帧契约"这条**流水线**也提到库层，
暴露一个 `render(request) -> Result<RenderOutput>` ⇒ 那时"独立调用"才是真的
（现在还只是"库 + CLI"）。

---

## 3.1 ★ 调用面:宿主程序**不经过 CLI** 也能用引擎

```rust
use renderkit::{render, RenderRequest};

let mut request = RenderRequest::standard();
request.pose_path = Some(pose_path);      // 只读交接面(渲染器不跑内核)
request.out_dir = std::path::PathBuf::from("/tmp/out");
request.extra_args = vec!["--preset".into(), "quality".into()];

let output = render(&request)?;           // ⇒ 清单 + 帧(**在内存里**)
for frame in &output.frames {
    // 宿主自己决定怎么存:存帧契约 / 存别的引擎的格式 / 传进 GPU …
}
```

⇒ **引擎不产出"产物目录"，它产出帧；存储与分发是宿主的事。**

★ 可运行的证明：[`renderkit/examples/host.rs`](../../renderkit/examples/host.rs)
⇒ `cargo run --release -p renderkit --example host -- <交接面.json>`
（它调库、拿帧、自己写文件 —— 全程**不经过 CLI**）。

★ 顺带把退出码从 `ExitCode` 改成 `i32`（内部）⇒ 库层能比较、能包装成结构化错误；CLI 那层再转回 `ExitCode` ⇒ **对外行为一字未变**。

## 4. 验证（组件化必须**行为不变**）

| 测 | 结果 |
|---|---|
| 内核零依赖 | ✅ `kernel-rs/Cargo.toml` 的 `[dependencies]` **仍为空** |
| 内核语义 | ✅ `cargo test --release` **149 条**（22 组）全过 |
| 验收套件 | ✅ **144/144** |
| 文档自检 | ✅ **389/389** |
| 机检 | ✅ 七套全绿（交接面 / 材质 DSL / 渲染质量 / I1 / 后端可换 / 台账 / 负向测试） |
| ★ **画面没变** | ✅ 图像相似度机检对着**重构前**的基准图**照样通过** ⇒ 像素级行为不变 |

---

## 5. 诚实的边界

* **旋钮还是 CLI 形状**（`extra_args`）⇒ 调用面成形了，但请求对象还没完全自洽 ⇒
  下一步把每个旋钮变成一个字段 + 一份默认值表；
* **参数解析还在库里**（`run_with_args`）⇒ 二进制已是薄壳，但"库"里还混着 CLI 解析 ⇒ 下一步分开；
* `export_pose` / `soiling_evo` 现在用 `use renderkit::obs;` ⇒ 依赖方向变成了"框架侧程序依赖渲染侧库"
  ⇒ **方向仍然是反的** ⇒ 那份"观测侧口径"（视觉映射表解析、装配件与几何类型）最终要独立成第三个包
  （物理内核 / 观测侧口径 / 渲染核心），否则"渲染器是组件"这句话只对渲染器成立、对框架侧不成立；
* 搬包**没有**改变任何产物格式 ⇒ 帧契约、交接面契约、资产格式全部照旧；
* 目标目录被**钉**在 `kernel-rs/target` ⇒ 这是过渡期的安排；将来若改成仓库根的 `target/`，要一次性改所有脚本路径。

---

## 6. 与其它文档的关系

| 文档 | 关系 |
|---|---|
| `dependency-and-reference-policy.md` | 本文是它那句"新增 `renderkit` crate 而内核不动"的**落地** |
| `render-handoff-and-robustness.md` | 交接面契约（不变）· 帧契约 1.1（不变） |
| `goal-ledger.md` | 长线 goal 第 ① 条的落地 |
| `how-to-add-a-backend.md` | 怎么加**后端**（在 renderkit 里加一个 bin）；本文是**组件**本身的形状 |
