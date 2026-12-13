//! **renderkit** —— SimSpace 的**渲染侧**组件(库级 crate · 零第三方运行时依赖)。
//!
//! # 它是什么
//!
//! 一份**可被独立调用的渲染实现**:吃**交接面**与**资产**,出**帧契约**。
//! 它**不进物理、不改结论、不参与判定** —— 判定链在内核那边,与本 crate 无关。
//!
//! # 里面的东西
//!
//! | 模块 | 是什么 |
//! |---|---|
//! | [`shade`] | 着色(Lambert / PBR-lite / 色调映射 / IBL 项) |
//! | [`env`] | 环境贴图(等距柱状网格 · SH-9 辐照度 · mip · **Radiance `.hdr`** 读取) |
//! | [`light`] | 平行光与阴影深度图(Poisson PCF) |
//! | [`tex`] | 程序化图案 + 细节贴图(三通道 + mip/LOD) |
//! | [`material`] | **材质 DSL**(`material-dsl/1.0`)的校验/lint/断言/编译 |
//! | [`parallel`] | **帧内并行**的小工具(分片 / 行带 / 线程数;只在 `statistical` 模式启用) |
//! | [`pt`] | ★ **多弹射路径追踪**(G2):MIS 加权 · 命中面真实采样(带阴影)· 发光体 |
//!
//! # 依赖方向(重要)
//!
//! ```text
//! simspace-kernel   (纯物理内核 · 零依赖)
//!        ▲
//!        │ 路径依赖(第一方)
//! renderkit        (本 crate · 零第三方依赖)
//! ```
//!
//! ⇒ **内核不知道渲染的存在**(ADR-0040 的边界不破);渲染侧可以换实现、可以被别的程序调用。

/// ★ **观测侧口径 + 渲染实现**(原 `cprime_raster.rs` 的实现部分)。
///   —— 视觉映射表的解析、装配件与几何类型、光栅化与着色编排。
///   —— 二进制 `cprime_raster` 只是它的一层壳;别的宿主程序可直接调这个模块。
pub mod obs;

// ★ **调用面**:宿主程序可以直接调它(不必起子进程、不必走 CLI)。
pub use obs::{render, FrameOutput, RenderOutput, RenderRequest};

/// ★ **G6:相机与镜头效果** —— 薄透镜景深(光圈多边形采样)+ 线性域多尺度光晕。
/// ★ **G7:自适应采样**(按逐像素方差分配样本预算 · 零第三方依赖)。
pub mod adaptive;
pub mod camera_fx;
/// ★ **G7:降噪器**(自研联合双边滤波 · 零第三方依赖)。
pub mod denoise;
pub mod env;
pub mod gi;
/// ★ **G5:线性 HDR 帧体**(`.exr` · half float RGB)—— 自写的写码器 + 读回器(零第三方依赖)。
pub mod hdr;
pub mod light;
pub mod material;
/// ★ **帧内并行的小工具**(G1):分片 / 线程数 / 行带切分(零第三方依赖)。
pub mod parallel;
/// ★ **多弹射路径追踪**(G2):MIS 加权 · 命中面真实采样 · 发光体(推导见 `docs/design/path-tracing-mis.md`)。
pub mod pt;
pub mod shade;
pub mod tex;
