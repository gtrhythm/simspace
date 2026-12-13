//! **G7 · 降噪器** —— 自研**联合双边滤波**(联合双边 / 边缘感知均值滤波)。
//!
//! ## 为什么是"自研"而不是集成 OIDN
//!
//! ★ **纪律**:`renderkit` **零第三方运行时依赖**(与内核同一条纪律,ADR-0040)
//!   ⇒ 降噪器必须**自己写**。第三方(OIDN 之类)**只允许装在临时环境做对照**
//!   ⇒ 对照结果写在 `conformance/store-checks.md` §69,**不进仓库、不进运行时**。
//!
//! ## 算法(联合双边滤波 · 颜色 + 法线 + 深度)
//!
//! 对每个像素 `p`,在半径 `r` 的窗口里对每个邻居 `q` 算一个权重:
//!
//! ```text
//! w(p,q) = w_space(p,q)            —— 空间高斯(窗口内衰减)
//!       × w_color(p,q)             —— 颜色项:**对数亮度比**(对 HDR 稳健)
//!       × w_normal(p,q)            —— 法线项:1 − n_p·n_q(不同面 ⇒ 权重趋零)
//!       × w_depth(p,q)             —— 深度项:**相对**深度差(尺度无关)
//! ```
//!
//! 输出 = `Σ w·L / Σ w`(**逐通道**加权平均)。
//!
//! ★ **为什么颜色项用"对数比"而不是绝对差**:线性域的值可以差几十倍
//!   (高光 vs 暗部)⇒ 绝对差会把整片画面判成"颜色差很大"⇒ 滤波失效。
//!   对数比是**尺度无关**的:亮度差 2 倍 ⇒ 权重减半,与整幅画面的亮度无关。
//!
//! ★ **为什么深度项是"相对"的**:场景尺度会变(分米级机器 vs 毫米级零件)
//!   ⇒ 绝对阈值(比如 2 cm)在别的尺度上就失效了 ⇒ 用"深度差的**相对**比例"。
//!
//! ★ **边缘不会被造出来**:法线项 + 深度项把**跨边界**的邻居权重压到 ~0
//!   ⇒ 滤波只在**同一个表面**内部平均 ⇒ **不会把画面里没有的边缘抹平**,
//!   也**不会造出**新的边缘(机检 14g 有"边缘/纹理保真"那一项盯着)。
//!
//! ## 确定性
//!
//! · 纯函数:同样的输入 ⇒ 逐字节相同(没有随机数、没有并发归约)。
//! · 帧内并行只按**行带**切 ⇒ 每个像素只由一个线程算 ⇒ **线程数不改结果**。

use crate::parallel;

/// 降噪档。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum DenoiseMode {
    /// 关(缺省)⇒ 画面一个字节都不动。
    Off,
    /// 联合双边(颜色 + 法线 + 深度)。
    JointBilateral,
}

impl DenoiseMode {
    /// 解析 CLI 的取值(封闭词汇表 ⇒ 拼错就报错,不猜)。
    pub fn parse(text: &str) -> Option<DenoiseMode> {
        match text.trim() {
            "off" | "none" => Some(DenoiseMode::Off),
            "bilateral" | "joint-bilateral" | "joint_bilateral" => Some(DenoiseMode::JointBilateral),
            _ => None,
        }
    }

    /// 档名(写进出处 ⇒ 消费方知道这条画面过了什么)。
    pub fn name(self) -> &'static str {
        match self {
            DenoiseMode::Off => "off",
            DenoiseMode::JointBilateral => "joint-bilateral",
        }
    }
}

/// 降噪参数(全部是**观感旋钮**,不是物理量)。
#[derive(Clone, Copy, Debug)]
pub struct DenoiseParams {
    /// 档。
    pub mode: DenoiseMode,
    /// 窗口半径(像素)。`0` ⇒ **恒等映射**(只走线性重编码,不做滤波)
    ///   —— 这是"同管线无滤波"的**对照组口径**(机检 14g 用它隔离"滤波的效果")。
    pub radius: usize,
    /// 颜色项尺度(对数亮度比;`0.5` ⇒ 亮度差 2 倍时权重减半)。
    pub sigma_color: f64,
    /// 法线项尺度(`1 − n·n`;`0.05` ⇒ 夹角 18° 时权重减半)。
    pub sigma_normal: f64,
    /// 深度项尺度(**相对**深度差;`0.02` ⇒ 差 2% 深度时权重减半)。
    pub sigma_depth: f64,
    /// ★ **故障注入**:关掉 ⇒ **不用法线/深度**(纯颜色双边)⇒ 边缘会被抹平。
    ///   ⇒ 机检 14g 的**负向测试**用它造"坏样本"(证明边缘判据抓得住)。
    pub use_guides: bool,
}

impl Default for DenoiseParams {
    fn default() -> Self {
        DenoiseParams {
            mode: DenoiseMode::Off,
            radius: 2,
            // ★ **实测定的档**(见 conformance/store-checks.md §69 的对照表):
            //   颜色项 0.12 ⇒ 亮度差 ~1.3 倍就把邻居的权重压到 0.2 以下
            //   (再松就会把边缘抹掉;实测 sharpness_ratio 从 1.05 掉到 0.96);
            //   法线项 0.02 ⇒ 夹角 ~7° 就开始压权重;
            //   深度项 0.008 ⇒ 深度差 0.8% 就开始压权重(尺度无关)。
            sigma_color: 0.12,
            sigma_normal: 0.02,
            sigma_depth: 0.008,
            use_guides: true,
        }
    }
}

/// 背景深度哨兵:大于它就算"没有命中"(背景)。
pub const BACKGROUND_DEPTH: f64 = 1.0e20;

/// Rec.709 亮度(线性域)。
pub fn luminance(rgb: [f64; 3]) -> f64 {
    0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
}

/// 这个深度是不是"背景"(没有命中)。
pub fn is_background_depth(depth: f64) -> bool {
    !(depth.is_finite()) || depth >= BACKGROUND_DEPTH
}

/// ★ **联合双边滤波**(自研 · 零依赖)。
///
/// · `lin` —— **曝光后的线性辐亮度**(W×H,每像素 `[r,g,b]`)⇒ 这就是"降噪器吃 f64"的那份。
/// · `normals` —— 逐像素**世界坐标法线**(W×H)⇒ 边缘感知的第一件引导。
/// · `depths` —— 逐像素**相机空间 z**(米;`≥ BACKGROUND_DEPTH` = 背景)⇒ 第二件引导。
///
/// ★ **只改颜色**:深度/掩码/法线一个字节都不动(调用方拿到的还是调用方自己的缓冲)。
pub fn denoise_linear(
    lin: &[[f64; 3]],
    normals: &[[f64; 3]],
    depths: &[f64],
    width: usize,
    height: usize,
    params: &DenoiseParams,
    threads: usize,
) -> Vec<[f64; 3]> {
    let count = width * height;
    if params.mode == DenoiseMode::Off || count == 0 || params.radius == 0 {
        return lin.to_vec();
    }
    let mut out = vec![[0.0_f64; 3]; count];
    let row_bounds = parallel::band_bounds(height, threads);
    let out_parts = parallel::split_by_bounds(&mut out, &row_bounds, width);
    let mut tasks: Vec<(usize, usize, &mut [[f64; 3]])> = Vec::with_capacity(out_parts.len());
    {
        let mut iter = out_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0], window[1], iter.next().expect("带数一致")));
        }
    }
    parallel::run_on_items(tasks, |(y0, y1, out_rows)| {
        for y in y0..y1 {
            for x in 0..width {
                let index = y * width + x;
                filter_pixel(
                    lin, normals, depths, width, height, x, y, y0, params, out_rows, index,
                );
            }
        }
    });
    out
}

/// ★ **一个像素的滤波**(窗口内加权平均)。
#[allow(clippy::too_many_arguments)]
fn filter_pixel(
    lin: &[[f64; 3]],
    normals: &[[f64; 3]],
    depths: &[f64],
    width: usize,
    height: usize,
    x: usize,
    y: usize,
    y0: usize,
    params: &DenoiseParams,
    out_rows: &mut [[f64; 3]],
    index: usize,
) {
    let center = lin[index];
    let center_luma = luminance(center);
    let center_normal = normals[index];
    let center_depth = depths[index];
    let center_background = is_background_depth(center_depth);
    let radius = params.radius as i64;
    let sigma_space = (params.radius as f64 / 1.5).max(0.5);
    let eps = 1.0e-9;
    let mut weight_sum = 0.0_f64;
    let mut accum = [0.0_f64; 3];
    for dy in -radius..=radius {
        let ny = y as i64 + dy;
        if ny < 0 || ny >= height as i64 {
            continue;
        }
        for dx in -radius..=radius {
            let nx = x as i64 + dx;
            if nx < 0 || nx >= width as i64 {
                continue;
            }
            let neighbour = ny as usize * width + nx as usize;
            // —— 空间项 ——
            let distance = (dx * dx + dy * dy) as f64;
            let mut weight = (-distance / (2.0 * sigma_space * sigma_space)).exp();
            if weight <= 0.0 {
                continue;
            }
            // —— 颜色项(对数亮度比 · 尺度无关)——
            let neighbour_luma = luminance(lin[neighbour]);
            let ratio = ((neighbour_luma + eps) / (center_luma + eps)).max(1.0e-12);
            let log_ratio = ratio.ln();
            weight *= (-(log_ratio * log_ratio) / (2.0 * params.sigma_color * params.sigma_color)).exp();
            // —— 引导项(法线 + 深度)——
            if params.use_guides {
                let neighbour_depth = depths[neighbour];
                let neighbour_background = is_background_depth(neighbour_depth);
                if neighbour_background != center_background {
                    // 背景与实体**不互相平均**(否则物体会"洇"到背景里)。
                    weight = 0.0;
                } else if !center_background {
                    let neighbour_normal = normals[neighbour];
                    let dot = center_normal[0] * neighbour_normal[0]
                        + center_normal[1] * neighbour_normal[1]
                        + center_normal[2] * neighbour_normal[2];
                    if dot <= 0.0 {
                        // 法线相反 ⇒ 一定是跨了边 ⇒ 权重归零。
                        weight = 0.0;
                    } else {
                        weight *= (-(1.0 - dot) / (2.0 * params.sigma_normal * params.sigma_normal)).exp();
                        let scale = params.sigma_depth * center_depth.abs().max(1.0e-6);
                        let relative = (neighbour_depth - center_depth) / scale;
                        weight *= (-(relative * relative) / 2.0).exp();
                    }
                }
            }
            if weight <= 0.0 {
                continue;
            }
            weight_sum += weight;
            for channel in 0..3 {
                accum[channel] += weight * lin[neighbour][channel];
            }
        }
    }
    // ★ 带内下标(**行带起点** `y0` ⇒ 带内偏移 = (y − y0) × 宽 + x)。
    let local = (y - y0) * width + x;
    let target = &mut out_rows[local];
    if weight_sum <= 0.0 {
        *target = center;
        return;
    }
    for channel in 0..3 {
        target[channel] = accum[channel] / weight_sum;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn flat(width: usize, height: usize, value: f64) -> Vec<[f64; 3]> {
        vec![[value, value, value]; width * height]
    }

    #[test]
    fn mode_parse_is_closed() {
        assert_eq!(DenoiseMode::parse("off"), Some(DenoiseMode::Off));
        assert_eq!(
            DenoiseMode::parse("bilateral"),
            Some(DenoiseMode::JointBilateral)
        );
        assert_eq!(DenoiseMode::parse("oidn"), None);
    }

    #[test]
    fn off_mode_is_identity() {
        let lin = flat(4, 4, 0.5);
        let normals = vec![[0.0, 0.0, 1.0]; 16];
        let depths = vec![1.0; 16];
        let params = DenoiseParams {
            mode: DenoiseMode::Off,
            ..DenoiseParams::default()
        };
        let out = denoise_linear(&lin, &normals, &depths, 4, 4, &params, 1);
        assert_eq!(out, lin);
    }

    #[test]
    fn zero_radius_is_identity() {
        // ★ 对照组口径:半径 0 ⇒ 恒等映射(仍然走线性重编码的那条路)。
        let lin = flat(4, 4, 0.5);
        let normals = vec![[0.0, 0.0, 1.0]; 16];
        let depths = vec![1.0; 16];
        let params = DenoiseParams {
            mode: DenoiseMode::JointBilateral,
            radius: 0,
            ..DenoiseParams::default()
        };
        let out = denoise_linear(&lin, &normals, &depths, 4, 4, &params, 1);
        assert_eq!(out, lin);
    }

    #[test]
    fn uniform_image_is_unchanged() {
        let width = 8;
        let height = 8;
        let lin = flat(width, height, 0.25);
        let normals = vec![[0.0, 0.0, 1.0]; width * height];
        let depths = vec![2.0; width * height];
        let params = DenoiseParams {
            mode: DenoiseMode::JointBilateral,
            ..DenoiseParams::default()
        };
        let out = denoise_linear(&lin, &normals, &depths, width, height, &params, 1);
        for (a, b) in out.iter().zip(lin.iter()) {
            for channel in 0..3 {
                assert!(
                    (a[channel] - b[channel]).abs() < 1.0e-12,
                    "均匀画面被改了:{:?} vs {:?}",
                    a,
                    b
                );
            }
        }
    }

    #[test]
    fn noise_is_reduced() {
        // 一个带椒盐噪声的平面 ⇒ 滤波后与平面值的偏差必须变小。
        let width = 16;
        let height = 16;
        let mut lin = flat(width, height, 0.5);
        for index in 0..width * height {
            if index % 3 == 0 {
                lin[index][0] += 0.4;
            }
        }
        let normals = vec![[0.0, 0.0, 1.0]; width * height];
        let depths = vec![2.0; width * height];
        let params = DenoiseParams {
            mode: DenoiseMode::JointBilateral,
            ..DenoiseParams::default()
        };
        let out = denoise_linear(&lin, &normals, &depths, width, height, &params, 1);
        let before: f64 = lin
            .iter()
            .map(|pixel| (pixel[0] - 0.5).abs())
            .sum();
        let after: f64 = out.iter().map(|pixel| (pixel[0] - 0.5).abs()).sum();
        assert!(after < before, "滤波没有降低噪声:{} vs {}", after, before);
    }

    #[test]
    fn edge_is_preserved_with_guides() {
        // 左右两半亮度不同、法线也相反 ⇒ 有引导时**不许**跨边界平均。
        let width = 8;
        let height = 8;
        let mut lin = vec![[0.0; 3]; width * height];
        let mut normals = vec![[0.0, 0.0, 1.0]; width * height];
        let mut depths = vec![2.0; width * height];
        for y in 0..height {
            for x in 0..width {
                let index = y * width + x;
                if x < width / 2 {
                    lin[index][0] = 0.1;
                } else {
                    lin[index][0] = 0.9;
                    normals[index] = [0.0, 1.0, 0.0];
                    depths[index] = 5.0;
                }
            }
        }
        let params = DenoiseParams {
            mode: DenoiseMode::JointBilateral,
            ..DenoiseParams::default()
        };
        let out = denoise_linear(&lin, &normals, &depths, width, height, &params, 1);
        // 边界左边那一列必须还是暗的(不许被亮的一侧拖过去)。
        let left = 0 * width + (width / 2 - 1);
        assert!(
            out[left][0] < 0.3,
            "边缘被抹平了:{}",
            out[left][0]
        );
    }

    #[test]
    fn thread_count_does_not_change_result() {
        let width = 32;
        let height = 32;
        let mut lin = vec![[0.0; 3]; width * height];
        for index in 0..width * height {
            let value = 0.2 + ((index % 7) as f64) * 0.05;
            lin[index] = [value, value * 0.5, value * 0.25];
        }
        let normals = vec![[0.0, 0.0, 1.0]; width * height];
        let depths: Vec<f64> = (0..width * height)
            .map(|index| 1.0 + (index % 5) as f64 * 0.01)
            .collect();
        let params = DenoiseParams {
            mode: DenoiseMode::JointBilateral,
            ..DenoiseParams::default()
        };
        let single = denoise_linear(&lin, &normals, &depths, width, height, &params, 1);
        for threads in [2usize, 4, 8, 16] {
            let out = denoise_linear(&lin, &normals, &depths, width, height, &params, threads);
            assert_eq!(out, single, "线程数 {} 改了结果", threads);
        }
    }

    #[test]
    fn background_does_not_bleed_into_object() {
        let width = 8;
        let height = 8;
        let mut lin = vec![[1.0; 3]; width * height]; // 背景 = 白
        let normals = vec![[0.0, 0.0, 1.0]; width * height];
        let mut depths = vec![BACKGROUND_DEPTH; width * height];
        for y in 0..height {
            for x in 0..width {
                if x == 3 {
                    let index = y * width + x;
                    lin[index] = [0.2, 0.2, 0.2];
                    depths[index] = 2.0;
                }
            }
        }
        let params = DenoiseParams {
            mode: DenoiseMode::JointBilateral,
            ..DenoiseParams::default()
        };
        let out = denoise_linear(&lin, &normals, &depths, width, height, &params, 1);
        let index = 0 * width + 3;
        assert!(out[index][0] < 0.5, "背景洇进了物体:{}", out[index][0]);
    }
}
