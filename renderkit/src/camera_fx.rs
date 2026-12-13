//! ★ **G6:相机与镜头效果** —— 薄透镜景深(Depth of Field)+ 线性域光晕(Bloom)。
//!
//! ★ **零第三方依赖**(只用标准库 + 本 crate 的 `parallel`)。
//! ★ **只改 RGB**:深度缓冲与掩码一个字节都不动(⇒ 反查链 / 结论隔离都不破)。
//! ★ **确定性**:采样序列是**固定序列**(Halton(2,3))+ **按像素 / 按 salt 旋转**
//!   ⇒ 不用真随机 ⇒ 同输入必同输出(逐字节可复现)。
//! ★ **salt 命名空间独立**:景深的旋转量用自己的常数派生 ⇒ **不碰**阴影 / GI / PT
//!   的采样序列 ⇒ 加了景深不会改动既有通道的字节。
//!
//! ## 薄透镜模型(景深)
//!
//! 薄透镜:镜头在 `x = 0`、光圈半径 `A`、焦距 `f`;**对焦距离** `F` ⇒ 成像面在
//! `v = f·F/(F−f)`。距镜头轴向距离 `z` 的点,其**弥散圆直径**(成像面上)为
//!
//! ```text
//!   c(z) = A · f · |F − z| / ( z · (F − f) )
//! ```
//!
//! (推导:该点的像距 `v_z = f·z/(z−f)` ⇒ 弥散圆 = `A·|v_z − v| / v_z` ⇒ 化简即上式。)
//! `z = F` 时 `c = 0` ⇒ **对焦面锐利**;`c` 随 `|F − z|` 增长 ⇒ 离焦越远越糊。
//!
//! ★ **口径**:本实现把弥散圆当作**在像面上的多边形(光圈形状)卷积核**,
//!   用**光圈多边形采样**做 gather(见 [`gather_dof`])。
//! ★ **近似(诚实边界)**:gather 假定"邻域内的场景与中心像素同深度"
//!   ⇒ 这是"单深度精确、多深度近似"的经典后处理景深;真正的逐光线薄透镜
//!   需要在光栅化时改射线起点(本轮没做,见 §66 诚实边界)。
//!
//! ## 光晕(Bloom)
//!
//! 物理口径:镜头/传感器里的**遮蔽眩光(veiling glare)** ⇒ 它是**加性**的、
//!   发生在**线性辐亮度域**(曝光后的线性值)⇒ 阈值必须在线性域取。
//! 阈值 `1.0` 的含义:**"显示域会溢出(被裁掉)的部分"** —— 曝光后的线性辐亮度
//! 超过 1 ⇒ 显示变换之后必然被压到白 ⇒ 只有这部分才该产生眩光。
//!
//! 多尺度:逐级 2× 降采样 ⇒ 每级做**可分离高斯** ⇒ 逐级上采样后按 `1/L` 加权求和
//!   (权重和为 1 ⇒ **直流增益 = 1** ⇒ 光晕不凭空造能量,只是把已有的能量摊开)。

use crate::parallel;

/// ★ **深度定点比例**(1 米 = 10⁶)—— 与 `obs.rs` 共用**同一份定义**
/// (obs.rs 的 `DEPTH_SCALE` 引用这里 ⇒ 不会两边漂移)。
pub const DEPTH_SCALE: f64 = 1.0e6;

/// 背景像素的深度哨兵(`obs.rs` 用 `i64::MAX`)。
const DEPTH_FAR: i64 = i64::MAX;

/// 背景当作"很远"(米)⇒ 弥散圆取到它的**最大值**。
const FAR_DISTANCE_M: f64 = 1.0e6;

/// ★ **景深参数**。
#[derive(Clone, Copy, Debug)]
pub struct DofParams {
    /// ★ **光圈半径**(米)—— 薄透镜里的 `A`。
    pub aperture_radius_m: f64,
    /// ★ **对焦距离**(米)—— 薄透镜里的 `F`。
    pub focus_distance_m: f64,
    /// 焦距(米)—— 相机内参。
    pub focal_len_m: f64,
    /// 像素尺寸(米)—— 相机内参(弥散圆要换算成像素)。
    pub pixel_size_m: f64,
    /// ★ **光圈多边形的边数**(`0`/`1`/`2` ⇒ 圆;`≥3` ⇒ 正 N 边形 ⇒ bokeh 是多边形)。
    pub blades: usize,
    /// ★ **每像素的光圈采样数**(景深的蒙特卡洛样本数)。
    pub samples: usize,
    /// ★ **弥散圆半径上限**(像素)—— 防止半径爆掉时采样太稀(上限即"近似"处)。
    pub max_radius_px: f64,
}

impl DofParams {
    /// ★ **缺省即不变**:光圈半径 0 ⇒ 完全不景深。
    pub fn off() -> DofParams {
        DofParams {
            aperture_radius_m: 0.0,
            focus_distance_m: 0.0,
            focal_len_m: 0.0,
            pixel_size_m: 0.0,
            blades: 0,
            samples: 0,
            max_radius_px: 0.0,
        }
    }

    /// 这个配置**是否真的会改画面**。
    pub fn is_on(&self) -> bool {
        self.aperture_radius_m > 0.0
            && self.focal_len_m > 0.0
            && self.pixel_size_m > 0.0
            && self.focus_distance_m > self.focal_len_m
            && self.samples > 0
    }
}

/// ★ **薄透镜的弥散圆直径**(米)—— `c(z) = A·f·|F − z| / (z·(F − f))`。
///
/// ★ `z = F`(对焦面)⇒ **0**;`z → ∞` ⇒ 趋近 `A·f/(F − f)`(焦外的上限)。
pub fn coc_diameter_m(
    aperture_radius_m: f64,
    focal_len_m: f64,
    focus_distance_m: f64,
    z: f64,
) -> f64 {
    if !(aperture_radius_m > 0.0) || !(focal_len_m > 0.0) {
        return 0.0;
    }
    // 对焦距离必须大于焦距(否则成像面在镜头后方 ⇒ 没有物理意义)。
    if !(focus_distance_m > focal_len_m) {
        return 0.0;
    }
    if !(z > 0.0) {
        return 0.0;
    }
    aperture_radius_m * focal_len_m * (focus_distance_m - z).abs()
        / (z * (focus_distance_m - focal_len_m))
}

/// ★ **弥散圆半径**(像素)。
pub fn coc_radius_px(params: &DofParams, z: f64) -> f64 {
    if params.pixel_size_m <= 0.0 {
        return 0.0;
    }
    let diameter = coc_diameter_m(
        params.aperture_radius_m,
        params.focal_len_m,
        params.focus_distance_m,
        z,
    );
    // 直径 → 半径 → 像素。
    let radius_px = diameter / (2.0 * params.pixel_size_m);
    if radius_px > params.max_radius_px {
        params.max_radius_px
    } else {
        radius_px
    }
}

/// ★ **正 N 边形的径向函数** `ρ(θ)`(外接圆半径 = 1)。
///
/// `ρ(θ) = cos(π/N) / cos(θ' )`,其中 `θ'` 是 `θ` 折到 `[-π/N, π/N]` 的角度
/// ⇒ `ρ ∈ [cos(π/N), 1]` ⇒ 面积均匀地把单位圆映成正 N 边形。
pub fn polygon_radius(blades: usize, theta: f64) -> f64 {
    if blades < 3 {
        return 1.0;
    }
    let n = blades as f64;
    let segment = std::f64::consts::TAU / n;
    let half = segment * 0.5;
    let folded = (theta + half).rem_euclid(segment) - half;
    (std::f64::consts::PI / n).cos() / folded.cos()
}

/// ★ **基础采样序列的长度**(Halton(2,3) 的前 64 项)。
const SEQ_LEN: usize = 64;

/// ★ **采样步长**(与 `SEQ_LEN` 互素 ⇒ 旋转后仍铺满整个序列)。
const SEQ_STRIDE: usize = 13;

/// ★ **景深自己的 salt 命名空间** —— 与阴影 / GI / PT 的常数**刻意不同**
/// ⇒ 景深的旋转量不会改变别的通道的采样。
const DOF_NAMESPACE: u64 = 0x5D0F_1EAF_9E37_79B9;

/// Halton 序列(基数 `base` 的第 `index` 项)。
fn halton(index: u32, base: u32) -> f64 {
    let mut f = 1.0_f64;
    let mut result = 0.0_f64;
    let mut i = index;
    while i > 0 {
        f /= base as f64;
        result += f * (i % base) as f64;
        i /= base;
    }
    result
}

/// ★ **确定性的抖动量**(`[0, 1)`)—— 纯函数(帧号 + 层号)⇒ 不用真随机。
///
/// ★ 运动模糊的"时间抖动"用它:每层的子帧时刻落在自己那一层里 ⇒
///   分层 ⇒ 覆盖均匀;抖动 ⇒ 不是固定网格(不会看出规律)。
pub fn deterministic_jitter(index: u64, salt: u64) -> f64 {
    let key = index
        .wrapping_mul(0x9E37_79B9_7F4A_7C15)
        ^ salt.wrapping_mul(0xD1B5_4A32_D192_ED03);
    let mixed = mix64(key);
    // 取高 24 位 ⇒ 24 bit 的分辨率(比 f64 的尾数少,但足够;且跨平台一致)。
    ((mixed >> 40) as f64) / ((1u64 << 24) as f64)
}

/// ★ **基础采样点**:均匀的单位圆点(极坐标 `半径 / 角度`)。
///
/// 半径用 `sqrt(u1)` ⇒ **面积均匀**(不是半径均匀)。
fn base_sequence() -> [(f64, f64); SEQ_LEN] {
    let mut out = [(0.0_f64, 0.0_f64); SEQ_LEN];
    for (index, slot) in out.iter_mut().enumerate() {
        let u1 = halton(index as u32 + 1, 2);
        let u2 = halton(index as u32 + 1, 3);
        *slot = (u1.sqrt(), std::f64::consts::TAU * u2);
    }
    out
}

/// splitmix64 的收尾混合(纯函数 ⇒ 逐字节可复现)。
fn mix64(value: u64) -> u64 {
    let mut x = value;
    x ^= x >> 33;
    x = x.wrapping_mul(0xff51_afd7_ed55_8ccd);
    x ^= x >> 33;
    x = x.wrapping_mul(0xc4ce_b9fe_1a85_ec53);
    x ^= x >> 33;
    x
}

/// ★ **逐像素的旋转量** —— 纯函数(只依赖 x · y · salt)⇒ 线程数不影响结果。
fn pixel_rotation(x: usize, y: usize, salt: u64) -> usize {
    let key = (x as u64)
        .wrapping_mul(0x9E37_79B9_7F4A_7C15)
        ^ (y as u64).wrapping_mul(0xC2B2_AE3D_27D4_EB4F)
        ^ salt.wrapping_mul(DOF_NAMESPACE);
    (mix64(key) % SEQ_LEN as u64) as usize
}

/// 深度(定点)→ 米;背景哨兵 ⇒ `FAR_DISTANCE_M`。
fn depth_to_meters(raw: i64) -> f64 {
    if raw == DEPTH_FAR {
        return FAR_DISTANCE_M;
    }
    let z = raw as f64 / DEPTH_SCALE;
    if z > 0.0 {
        z
    } else {
        FAR_DISTANCE_M
    }
}

/// ★ **双线性取样**(边界夹取)—— 让 bokeh 的边缘是平滑的,不是锯齿的。
fn sample_bilinear(colors: &[[f64; 3]], width: usize, height: usize, x: f64, y: f64) -> [f64; 3] {
    let x = x.clamp(0.0, (width - 1) as f64);
    let y = y.clamp(0.0, (height - 1) as f64);
    let x0 = x.floor() as usize;
    let y0 = y.floor() as usize;
    let x1 = (x0 + 1).min(width - 1);
    let y1 = (y0 + 1).min(height - 1);
    let tx = x - x0 as f64;
    let ty = y - y0 as f64;
    let mut out = [0.0_f64; 3];
    for channel in 0..3 {
        let top = colors[y0 * width + x0][channel] * (1.0 - tx) + colors[y0 * width + x1][channel] * tx;
        let bottom =
            colors[y1 * width + x0][channel] * (1.0 - tx) + colors[y1 * width + x1][channel] * tx;
        out[channel] = top * (1.0 - ty) + bottom * ty;
    }
    out
}

/// ★ **景深的 gather** —— **一份计算,两个域都用它**(G5.5 的纪律)。
///
/// · `colors` —— 要卷积的颜色(线性辐亮度域,或 sRGB 线性化后的显示值)。
/// · `depth`  —— 深度(定点,`i64::MAX` = 背景)⇒ **只读** ⇒ 掩码/深度一个字节都不动。
/// · `salt`   —— 累积迭代号(旋转量)⇒ 每遍换采样子集 ⇒ 累积能收敛。
///
/// ★ **逐像素独立** ⇒ 线程数不影响结果(逐字节相同)。
pub fn gather_dof(
    colors: &[[f64; 3]],
    depth: &[i64],
    width: usize,
    height: usize,
    params: &DofParams,
    salt: u64,
    threads: usize,
) -> Vec<[f64; 3]> {
    let count = width * height;
    if count == 0 || colors.len() < count || depth.len() < count || !params.is_on() {
        return colors.to_vec();
    }
    let sequence = base_sequence();
    let mut out = colors.to_vec();
    let row_bounds = parallel::band_bounds(height, threads);
    let out_parts = parallel::split_by_bounds(&mut out, &row_bounds, width);
    let mut tasks: Vec<(usize, usize, &mut [[f64; 3]])> = Vec::with_capacity(out_parts.len());
    {
        let mut iter = out_parts.into_iter();
        for window in row_bounds.windows(2) {
            tasks.push((window[0], window[1], iter.next().expect("带数一致")));
        }
    }
    parallel::run_on_items(tasks, |(y0, y1, band)| {
        for y in y0..y1 {
            for x in 0..width {
                let index = y * width + x;
                let z = depth_to_meters(depth[index]);
                let radius = coc_radius_px(params, z);
                // ★ **对焦面(与足够锐利的像素)一个字节都不动** —— 这是机检 14f 的判据。
                if radius < 0.5 {
                    continue;
                }
                let rotation = pixel_rotation(x, y, salt);
                let mut acc = [0.0_f64; 3];
                let mut weight_sum = 0.0_f64;
                for tap in 0..params.samples {
                    let slot = (tap * SEQ_STRIDE + rotation) % SEQ_LEN;
                    let (unit_radius, theta) = sequence[slot];
                    // ★ **光圈多边形**:把单位圆上的均匀点映成正 N 边形 ⇒ bokeh 是多边形。
                    let radial = polygon_radius(params.blades, theta) * unit_radius * radius;
                    let dx = radial * theta.cos();
                    let dy = radial * theta.sin();
                    let sx = x as f64 + dx;
                    let sy = y as f64 + dy;
                    if sx < -0.5 || sy < -0.5 {
                        continue;
                    }
                    if sx > width as f64 - 0.5 || sy > height as f64 - 0.5 {
                        continue;
                    }
                    let distance = dx.hypot(dy);
                    let sample_radius = coc_radius_px(params, depth_to_meters(depth[sy as usize * width + sx as usize]));
                    // ★ **两侧弥散圆判据**(散射-聚集的经典近似):
                    //   · `d ≤ 自身半径` ⇒ 中心像素的弥散圆够得到这个邻居;
                    //   · `d ≤ 邻居半径` ⇒ 邻居自己的弥散圆够得到中心(⇒ 清晰的前景不会漏到糊的背景上)。
                    if distance > radius || distance > sample_radius {
                        continue;
                    }
                    let value = sample_bilinear(colors, width, height, sx, sy);
                    for channel in 0..3 {
                        acc[channel] += value[channel];
                    }
                    weight_sum += 1.0;
                }
                if weight_sum > 0.0 {
                    band[(y - y0) * width + x] = [
                        acc[0] / weight_sum,
                        acc[1] / weight_sum,
                        acc[2] / weight_sum,
                    ];
                }
            }
        }
    });
    out
}

/// ★ **光晕参数**。
#[derive(Clone, Copy, Debug)]
pub struct BloomParams {
    /// ★ **线性域阈值**(曝光后的线性辐亮度)—— `1.0` = "显示域会溢出的部分"。
    pub threshold: f64,
    /// ★ **强度** —— 加回去的比例(0 = 关)。
    pub intensity: f64,
    /// ★ **多尺度层数**(1 = 只做一级)。
    pub levels: usize,
    /// ★ **每级的高斯半径**(该级像素)—— 级别越粗,晕的世界尺寸越大。
    pub radius_px: f64,
}

impl BloomParams {
    /// ★ **缺省即不变**:强度 0 ⇒ 完全不发光。
    pub fn off() -> BloomParams {
        BloomParams {
            threshold: 1.0,
            intensity: 0.0,
            levels: 0,
            radius_px: 0.0,
        }
    }

    /// 这个配置**是否真的会改画面**。
    pub fn is_on(&self) -> bool {
        self.intensity > 0.0 && self.levels > 0 && self.radius_px > 0.0
    }
}

/// ★ **阈值提取**(线性域)—— 超过阈值的部分才进光晕。
///
/// ★ 口径:`max(0, L − threshold)`,`L` = **曝光后的线性辐亮度**。
///   阈值 `1.0` ⇒ 只有"显示域会溢出"的部分发光(⇒ 阈值有物理含义)。
pub fn bloom_extract(linear: &[[f64; 3]], threshold: f64) -> Vec<[f64; 3]> {
    linear
        .iter()
        .map(|value| {
            [
                (value[0] - threshold).max(0.0),
                (value[1] - threshold).max(0.0),
                (value[2] - threshold).max(0.0),
            ]
        })
        .collect()
}

/// 2× 降采样(盒式平均;边界按存在的像素算)。
fn downsample_half(source: &[[f64; 3]], width: usize, height: usize) -> (Vec<[f64; 3]>, usize, usize) {
    let new_width = width.div_ceil(2);
    let new_height = height.div_ceil(2);
    let mut out = vec![[0.0_f64; 3]; new_width * new_height];
    for y in 0..new_height {
        for x in 0..new_width {
            let mut acc = [0.0_f64; 3];
            let mut count = 0.0_f64;
            for dy in 0..2usize {
                let sy = y * 2 + dy;
                if sy >= height {
                    continue;
                }
                for dx in 0..2usize {
                    let sx = x * 2 + dx;
                    if sx >= width {
                        continue;
                    }
                    let value = source[sy * width + sx];
                    for channel in 0..3 {
                        acc[channel] += value[channel];
                    }
                    count += 1.0;
                }
            }
            for channel in 0..3 {
                out[y * new_width + x][channel] = acc[channel] / count.max(1.0);
            }
        }
    }
    (out, new_width, new_height)
}

/// 双线性上采样到全分辨率。
fn upsample_bilinear(
    source: &[[f64; 3]],
    width: usize,
    height: usize,
    target_width: usize,
    target_height: usize,
) -> Vec<[f64; 3]> {
    let mut out = vec![[0.0_f64; 3]; target_width * target_height];
    for y in 0..target_height {
        let sy = if target_height > 1 {
            (y as f64 + 0.5) * height as f64 / target_height as f64 - 0.5
        } else {
            0.0
        };
        for x in 0..target_width {
            let sx = if target_width > 1 {
                (x as f64 + 0.5) * width as f64 / target_width as f64 - 0.5
            } else {
                0.0
            };
            out[y * target_width + x] = sample_bilinear(source, width, height, sx, sy);
        }
    }
    out
}

/// ★ **可分离高斯模糊**(边界夹取;核固定 ⇒ 确定性)。
fn blur_separable(source: &[[f64; 3]], width: usize, height: usize, sigma: f64) -> Vec<[f64; 3]> {
    let radius = (sigma * 3.0).ceil().max(0.0) as usize;
    if radius == 0 {
        return source.to_vec();
    }
    let taps = radius * 2 + 1;
    let mut kernel = vec![0.0_f64; taps];
    let mut sum = 0.0_f64;
    for (index, slot) in kernel.iter_mut().enumerate() {
        let offset = index as f64 - radius as f64;
        let value = (-0.5 * offset * offset / (sigma * sigma)).exp();
        *slot = value;
        sum += value;
    }
    for slot in kernel.iter_mut() {
        *slot /= sum;
    }
    // 横向
    let mut temp = vec![[0.0_f64; 3]; width * height];
    for y in 0..height {
        for x in 0..width {
            let mut acc = [0.0_f64; 3];
            for (tap, weight) in kernel.iter().enumerate() {
                let sx = (x as isize + tap as isize - radius as isize)
                    .clamp(0, width as isize - 1) as usize;
                let value = source[y * width + sx];
                for channel in 0..3 {
                    acc[channel] += value[channel] * weight;
                }
            }
            temp[y * width + x] = acc;
        }
    }
    // 纵向
    let mut out = vec![[0.0_f64; 3]; width * height];
    for y in 0..height {
        for x in 0..width {
            let mut acc = [0.0_f64; 3];
            for (tap, weight) in kernel.iter().enumerate() {
                let sy = (y as isize + tap as isize - radius as isize)
                    .clamp(0, height as isize - 1) as usize;
                let value = temp[sy * width + x];
                for channel in 0..3 {
                    acc[channel] += value[channel] * weight;
                }
            }
            out[y * width + x] = acc;
        }
    }
    out
}

/// ★ **多尺度模糊** —— 降采样金字塔 + 每级高斯 + 上采样加权求和。
///
/// ★ 权重 `1/L` ⇒ **直流增益 = 1** ⇒ 光晕**不凭空造能量**(只是把已有的能量摊开)。
/// ★ 逐像素独立 ⇒ 线程数不影响结果。
pub fn multi_scale_blur(
    source: &[[f64; 3]],
    width: usize,
    height: usize,
    levels: usize,
    radius_px: f64,
    _threads: usize,
) -> Vec<[f64; 3]> {
    if width == 0 || height == 0 || levels == 0 || radius_px <= 0.0 {
        return source.to_vec();
    }
    // 1) 降采样金字塔
    let mut pyramid: Vec<(usize, usize, Vec<[f64; 3]>)> = Vec::new();
    let mut current = source.to_vec();
    let mut current_width = width;
    let mut current_height = height;
    for level in 0..levels {
        if level == 0 {
            pyramid.push((current_width, current_height, current.clone()));
        } else {
            let (data, w, h) = downsample_half(&current, current_width, current_height);
            current_width = w;
            current_height = h;
            current = data;
            pyramid.push((w, h, current.clone()));
        }
        if current_width <= 2 || current_height <= 2 {
            break;
        }
    }
    // 2) 每级高斯 + 3) 上采样加权求和
    let count = pyramid.len();
    let weight = 1.0 / count as f64;
    let mut out = vec![[0.0_f64; 3]; width * height];
    for (level_width, level_height, data) in pyramid {
        let blurred = blur_separable(&data, level_width, level_height, radius_px);
        let upsampled = upsample_bilinear(&blurred, level_width, level_height, width, height);
        for index in 0..width * height {
            for channel in 0..3 {
                out[index][channel] += upsampled[index][channel] * weight;
            }
        }
    }
    out
}

/// ★ **光晕的完整算子**:阈值提取 ⇒ 多尺度模糊 ⇒ 乘强度。
pub fn bloom_contribution(
    linear: &[[f64; 3]],
    width: usize,
    height: usize,
    params: &BloomParams,
    threads: usize,
) -> Vec<[f64; 3]> {
    if !params.is_on() || linear.len() < width * height {
        return vec![[0.0_f64; 3]; width * height];
    }
    let source = bloom_extract(linear, params.threshold);
    let blurred = multi_scale_blur(&source, width, height, params.levels, params.radius_px, threads);
    blurred
        .into_iter()
        .map(|value| {
            [
                value[0] * params.intensity,
                value[1] * params.intensity,
                value[2] * params.intensity,
            ]
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn params(aperture: f64, focus: f64, focal: f64, pixel: f64) -> DofParams {
        DofParams {
            aperture_radius_m: aperture,
            focus_distance_m: focus,
            focal_len_m: focal,
            pixel_size_m: pixel,
            blades: 0,
            samples: 16,
            max_radius_px: 64.0,
        }
    }

    #[test]
    fn coc_is_zero_on_the_focus_plane() {
        let p = params(0.01, 4.0, 0.012, 2.2e-6);
        let diameter = coc_diameter_m(p.aperture_radius_m, p.focal_len_m, p.focus_distance_m, 4.0);
        assert!(diameter.abs() < 1.0e-12, "对焦面必须是 0:{diameter}");
    }

    #[test]
    fn coc_grows_with_defocus() {
        let p = params(0.01, 4.0, 0.012, 2.2e-6);
        let near = coc_radius_px(&p, 3.0);
        let far = coc_radius_px(&p, 20.0);
        assert!(near > 0.0 && far > near, "离焦越远越糊:{near} vs {far}");
        // ★ 薄透镜的一个对称性:`|F − z| / z` 在 `z = F − d` 与 `z = F·d/(d − F)`…
        //   实践口径:z = 3 与 z = 6(焦点 4 m)给出**同样**的弥散圆(前景与背景一样糊)。
        assert!((near - coc_radius_px(&p, 6.0)).abs() < 1.0e-12, "前后对称性");
        // 薄透镜的量纲:半径(像素) = A·f·|Δz| / (z·(F−f)·2·像素尺寸)
        let expect = 0.01 * 0.012 * 16.0 / (20.0 * (4.0 - 0.012) * 2.0 * 2.2e-6);
        assert!((far - expect).abs() < 1.0e-9, "公式对不上:{far} vs {expect}");
    }

    #[test]
    fn polygon_radius_stays_inside_the_ngon() {
        for blades in [3usize, 5, 6, 8] {
            let inner = (std::f64::consts::PI / blades as f64).cos();
            for step in 0..64 {
                let theta = step as f64 * std::f64::consts::TAU / 64.0;
                let rho = polygon_radius(blades, theta);
                assert!(rho >= inner - 1.0e-12 && rho <= 1.0 + 1.0e-12, "{blades} 边:{rho}");
            }
        }
        // 少于 3 边 ⇒ 圆。
        assert!((polygon_radius(0, 0.3) - 1.0).abs() < 1.0e-12);
    }

    /// 造一个"远处一个亮斑、焦点处一条清晰竖线"的合成场景。
    fn synthetic(width: usize, height: usize, focus_z: f64, far_z: f64) -> (Vec<[f64; 3]>, Vec<i64>) {
        let mut colors = vec![[0.0_f64; 3]; width * height];
        let mut depth = vec![0_i64; width * height];
        for y in 0..height {
            for x in 0..width {
                let index = y * width + x;
                if x == width / 2 {
                    colors[index] = [1.0, 1.0, 1.0];
                    depth[index] = (focus_z * DEPTH_SCALE) as i64;
                } else if x.abs_diff(width / 4) < 2 && y.abs_diff(height / 2) < 2 {
                    colors[index] = [1.0, 0.0, 0.0];
                    depth[index] = (far_z * DEPTH_SCALE) as i64;
                } else {
                    depth[index] = (far_z * DEPTH_SCALE) as i64;
                }
            }
        }
        (colors, depth)
    }

    #[test]
    fn dof_leaves_the_focus_plane_untouched() {
        let width = 64;
        let height = 48;
        let p = params(0.05, 4.0, 0.012, 2.2e-6);
        let (colors, depth) = synthetic(width, height, 4.0, 9.0);
        let out = gather_dof(&colors, &depth, width, height, &p, 0, 1);
        // 对焦面上的竖线一个字节都不许动。
        for y in 0..height {
            let index = y * width + width / 2;
            assert_eq!(out[index], colors[index], "对焦面被改了");
        }
    }

    #[test]
    fn dof_blurs_the_out_of_focus_region() {
        let width = 64;
        let height = 48;
        let p = params(0.05, 4.0, 0.012, 2.2e-6);
        let (colors, depth) = synthetic(width, height, 4.0, 9.0);
        let out = gather_dof(&colors, &depth, width, height, &p, 0, 1);
        let index = height / 2 * width + width / 4;
        assert!(
            (out[index][0] - colors[index][0]).abs() > 1.0e-6,
            "焦外应当被糊:{:?} vs {:?}",
            out[index],
            colors[index]
        );
    }

    #[test]
    fn dof_is_thread_count_independent() {
        let width = 64;
        let height = 48;
        let p = params(0.05, 4.0, 0.012, 2.2e-6);
        let (colors, depth) = synthetic(width, height, 4.0, 9.0);
        let one = gather_dof(&colors, &depth, width, height, &p, 3, 1);
        let many = gather_dof(&colors, &depth, width, height, &p, 3, 7);
        assert_eq!(one, many, "线程数改了结果");
    }

    #[test]
    fn dof_salt_changes_the_sample_set_but_stays_deterministic() {
        let width = 64;
        let height = 48;
        let p = params(0.05, 4.0, 0.012, 2.2e-6);
        let (colors, depth) = synthetic(width, height, 4.0, 9.0);
        let a = gather_dof(&colors, &depth, width, height, &p, 0, 1);
        let b = gather_dof(&colors, &depth, width, height, &p, 1, 1);
        let a2 = gather_dof(&colors, &depth, width, height, &p, 0, 1);
        assert_eq!(a, a2, "同一 salt 必须逐字节相同");
        assert_ne!(a, b, "不同 salt 应当换采样子集(累积才收敛)");
    }

    #[test]
    fn gather_sampling_decisions_do_not_depend_on_the_values() {
        // ★ **G5.5 的纪律**:"共用同一份计算"必须配一条**逐字节对拍**。
        //   这里景深的**采样计算**(哪些像素被糊、糊向谁)被**显示域**与**线性辐亮度域**
        //   **共用**(同一个 `gather_dof`)⇒ 两个域的**采样决策必须完全一样**,
        //   只有输入的**值**不同。
        //   判据:把输入整体乘 2 ⇒ "被改动的像素集合"必须一模一样。
        let width = 64;
        let height = 48;
        let p = params(0.05, 4.0, 0.012, 2.2e-6);
        let (colors, depth) = synthetic(width, height, 4.0, 9.0);
        let doubled: Vec<[f64; 3]> = colors
            .iter()
            .map(|value| [value[0] * 2.0, value[1] * 2.0, value[2] * 2.0])
            .collect();
        let a = gather_dof(&colors, &depth, width, height, &p, 5, 1);
        let b = gather_dof(&doubled, &depth, width, height, &p, 5, 1);
        let touched_a: Vec<usize> = (0..width * height)
            .filter(|index| a[*index] != colors[*index])
            .collect();
        let touched_b: Vec<usize> = (0..width * height)
            .filter(|index| b[*index] != doubled[*index])
            .collect();
        assert_eq!(touched_a, touched_b, "两个域的采样决策不一致 ⇒ 计算被抄成了两份");
        assert!(!touched_a.is_empty(), "这个判据没有牙齿(什么都没变)");
        // ★ 而且值本身是线性算子:gather(2x) == 2·gather(x)(没被触动的像素也成立)。
        for index in 0..width * height {
            for channel in 0..3 {
                let expect = a[index][channel] * 2.0;
                assert!(
                    (b[index][channel] - expect).abs() < 1.0e-12,
                    "gather 不是线性算子:{:?} vs {expect}",
                    b[index]
                );
            }
        }
    }

    #[test]
    fn bloom_threshold_is_linear_and_physical() {
        let linear = vec![[0.5_f64, 0.5, 0.5], [2.0, 2.0, 2.0]];
        let source = bloom_extract(&linear, 1.0);
        assert_eq!(source[0], [0.0, 0.0, 0.0], "阈值以下不发光");
        assert_eq!(source[1], [1.0, 1.0, 1.0], "阈值以上只留超出部分");
    }

    #[test]
    fn bloom_keeps_energy_and_spreads_it() {
        let width = 64;
        let height = 64;
        let mut linear = vec![[0.0_f64; 3]; width * height];
        linear[32 * width + 32] = [8.0, 8.0, 8.0];
        let params = BloomParams {
            threshold: 1.0,
            intensity: 1.0,
            levels: 4,
            radius_px: 2.0,
        };
        let bloom = bloom_contribution(&linear, width, height, &params, 1);
        let total: f64 = bloom.iter().map(|value| value[0]).sum();
        let source_total: f64 = bloom_extract(&linear, 1.0).iter().map(|value| value[0]).sum();
        assert!(
            (total - source_total).abs() < source_total * 0.05,
            "光晕的能量应当守恒(只摊开):{total} vs {source_total}"
        );
        // 晕必须摊开(不能全挤在原像素)。
        let mut spread = 0;
        for (index, value) in bloom.iter().enumerate() {
            if value[0] > 1.0e-9 && index != 32 * width + 32 {
                spread += 1;
            }
        }
        assert!(spread > 10, "光晕没有摊开:{spread}");
    }

    #[test]
    fn bloom_is_deterministic() {
        let width = 16;
        let height = 16;
        let mut linear = vec![[0.0_f64; 3]; width * height];
        linear[5 * width + 5] = [3.0, 2.0, 1.0];
        let params = BloomParams {
            threshold: 1.0,
            intensity: 0.5,
            levels: 3,
            radius_px: 1.5,
        };
        let a = bloom_contribution(&linear, width, height, &params, 1);
        let b = bloom_contribution(&linear, width, height, &params, 4);
        assert_eq!(a, b, "线程数改了光晕");
    }

    #[test]
    fn off_params_change_nothing() {
        let width = 8;
        let height = 8;
        let colors = vec![[0.5_f64; 3]; width * height];
        let depth = vec![(2.0 * DEPTH_SCALE) as i64; width * height];
        let out = gather_dof(&colors, &depth, width, height, &DofParams::off(), 0, 1);
        assert_eq!(out, colors);
        let bloom = bloom_contribution(&colors, width, height, &BloomParams::off(), 1);
        assert!(bloom.iter().all(|value| value == &[0.0, 0.0, 0.0]));
    }
}
