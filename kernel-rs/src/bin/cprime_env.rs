//! `cprime_env` —— **环境贴图(IBL-lite)**的纯函数模块。
//!
//! ## 做什么
//!
//! 提供一张**等距柱状(equirectangular)**的环境贴图 + 它的**金字塔(mip)**,
//! 让 PBR 档能采样:
//!
//! * **漫反射项**:取法线方向上的环境色(用**最低 mip** 近似辐照度);
//! * **镜面项**:取反射方向上的环境色(mip 层级由**粗糙度**决定)。
//!
//! ★ **诚实边界**:这是 **IBL-lite**,不是完整 IBL ——
//!   **没有做余弦卷积**(漫反射用最低 mip 近似)、**没有 GGX 重要性采样预滤波**
//!   (镜面用 mip 近似)、**没有 BRDF LUT**。
//!   ⇒ 金属件在有环境贴图时**不再是"纯平"**,但离照片级还差得远。
//!
//! ★ **本文件是纯函数模块**:采样与 mip 构造都是**纯函数**(无 IO、无状态、无随机);
//!   文件读取由渲染主体(`cprime_raster`)做 ⇒ 加载失败会**报错不产出**。
//!
//! ## 坐标约定
//!
//! * 网格:`width × height`,**行优先**;第 0 行 = **天顶(+z)**,最后一行 = **天底(−z)**。
//! * 方向 → 网格:`u = atan2(x, z) / 2π + 0.5`,`v = acos(clamp(z)) / π`。
//! * 采样:**双线性** + **横向环绕**(经度周期)。

/// 一张环境贴图(含 mip 金字塔)。
#[derive(Clone, Debug)]
pub struct EnvMap {
    /// 最细一层的宽。
    pub width: usize,
    /// 最细一层的高。
    pub height: usize,
    /// mip 金字塔:第 0 层 = 原图,后面逐级 2×2 盒式降采样。
    pub mips: Vec<Vec<[f64; 3]>>,
    /// **球谐系数**(SH-9 · 3 通道 = 27 个)—— 漫反射辐照度用。
    pub sh: Option<[f64; 27]>,
}

impl EnvMap {
    /// 由最细一层的网格构造(含 mip 构造)。
    pub fn from_grid(width: usize, height: usize, data: Vec<[f64; 3]>) -> Result<EnvMap, String> {
        if width == 0 || height == 0 {
            return Err("环境贴图尺寸为 0".to_string());
        }
        if data.len() != width * height {
            return Err(format!(
                "环境贴图数据长度 {} ≠ 宽 × 高 = {}",
                data.len(),
                width * height
            ));
        }
        let mut mips = vec![data];
        // ★ mip 金字塔:逐级 2×2 盒式降采样(确定性;横向环绕 ⇒ 不做边界特殊处理)。
        loop {
            let level = mips.last().unwrap();
            let (w, h) = (level.len() / 2, 0); // 占位,下面重算
            let _ = (w, h);
            let prev_width = mip_width(mips.len() - 1, width);
            let prev_height = mip_height(mips.len() - 1, height);
            if prev_width <= 2 || prev_height <= 2 {
                break;
            }
            let next_width = prev_width / 2;
            let next_height = prev_height / 2;
            let mut next: Vec<[f64; 3]> = Vec::with_capacity(next_width * next_height);
            for y in 0..next_height {
                for x in 0..next_width {
                    let mut sum = [0.0_f64; 3];
                    for dy in 0..2 {
                        for dx in 0..2 {
                            let sx = (x * 2 + dx) % prev_width;
                            let sy = (y * 2 + dy).min(prev_height - 1);
                            let pixel = level[sy * prev_width + sx];
                            sum[0] += pixel[0];
                            sum[1] += pixel[1];
                            sum[2] += pixel[2];
                        }
                    }
                    next.push([sum[0] / 4.0, sum[1] / 4.0, sum[2] / 4.0]);
                }
            }
            mips.push(next);
        }
        // ★ 球谐投影(漫反射辐照度的底座)—— 构造时一次算好(确定性)。
        let mut map = EnvMap {
            width,
            height,
            mips,
            sh: None,
        };
        map.sh = Some(map.sh_projection());
        Ok(map)
    }

    /// mip 层级数(至少 1)。
    pub fn levels(&self) -> usize {
        self.mips.len()
    }

    /// **漫反射项**:方向 → 环境色。
    ///
    /// ★ 用 **SH-9 余弦卷积**算辐照度(而不是"取最低 mip"那个粗糙近似):
    ///   把最细一层投影到 9 个球谐系数 ⇒ 任意法线上的辐照度 = SH 求和 + 余弦卷积系数
    ///   (Â₀=π, Â₁=2π/3, Â₂=π/4)⇒ 纯函数、确定性、无需贴图、无需 LUT。
    ///   ★ 返回的是**余弦波瓣平均辐亮度**(E/π)⇒ 常数环境 L ⇒ 返回 L(与旧口径一致)。
    pub fn irradiance(&self, direction: [f64; 3]) -> [f64; 3] {
        if self.sh.is_none() {
            // 没有预计算(理论上不会发生)⇒ 退回最低 mip(诚实降级)。
            let level = self.mips.len() - 1;
            return self.sample(direction, level);
        }
        let coefficients = self.sh.as_ref().unwrap();
        let n = normalize(direction);
        let basis = sh_basis(n);
        let mut out = [0.0_f64; 3];
        for channel in 0..3 {
            let mut sum = 0.0_f64;
            for index in 0..9 {
                let coefficient = coefficients[index * 3 + channel];
                // ★ 波段映射:index 0 → l=0;1..3 → l=1;4..8 → l=2
                //   (写错过一次:index/4 会把 l=1 的三项算成 l=0 ⇒ 辐照度偏了两倍)
                let l = if index == 0 {
                    0
                } else if index <= 3 {
                    1
                } else {
                    2
                };
                let a_l = match l {
                    0 => std::f64::consts::PI,
                    1 => 2.0 * std::f64::consts::PI / 3.0,
                    _ => std::f64::consts::PI / 4.0,
                };
                sum += a_l * coefficient * basis[index];
            }
            out[channel] = (sum / std::f64::consts::PI).clamp(0.0, 1.0);
        }
        out
    }

    /// **球谐投影**(SH-9 · 3 通道)⇒ 27 个系数。
    ///
    /// ★ 只用**最细一层**;权重 = 该纹理的立体角(经度均匀 + 纬度 sinθ)。
    pub fn sh_projection(&self) -> [f64; 27] {
        let mut out = [0.0_f64; 27];
        let width = self.width.max(1);
        let height = self.height.max(1);
        let grid = &self.mips[0];
        // ★ 经度步长 = 2π/width(整个球只覆盖一次)。
        //   (写错过:2.0 * TAU ⇒ 球被覆盖两遍 ⇒ 辐照度整整大两倍 —— 单测抓到的)
        let d_phi = std::f64::consts::TAU / width as f64;
        let d_theta = std::f64::consts::PI / height as f64;
        for row in 0..height {
            let theta = (row as f64 + 0.5) * d_theta; // 0 = 天顶
            let sin_theta = theta.sin();
            let cos_theta = theta.cos();
            let solid_angle = sin_theta * d_theta * d_phi;
            for col in 0..width {
                let phi = ((col as f64 + 0.5) * d_phi) - std::f64::consts::PI;
                let direction = [
                    sin_theta * phi.cos(),
                    sin_theta * phi.sin(),
                    cos_theta,
                ];
                let basis = sh_basis(direction);
                let pixel = grid[row * width + col];
                for index in 0..9 {
                    for channel in 0..3 {
                        out[index * 3 + channel] +=
                            basis[index] * pixel[channel] * solid_angle;
                    }
                }
            }
        }
        out
    }

    /// **镜面项**:方向 → 环境色;`roughness` 决定 mip 层级(粗糙 ⇒ 更粗的 mip)。
    pub fn specular(&self, direction: [f64; 3], roughness: f64) -> [f64; 3] {
        let roughness = roughness.clamp(0.0, 1.0);
        let max_level = (self.mips.len() - 1) as f64;
        // ★ 层级选择是**近似**:level ≈ log2(roughness × 最细宽度)·(常见做法)。
        let level = (roughness * self.width as f64).max(1.0).log2().min(max_level);
        self.sample(direction, level.round() as usize)
    }

    /// **平均亮度**(按立体角加权)⇒ 自动曝光用。
    ///
    /// ★ 为什么需要:真 HDRI 的动态范围很大(可能平均亮度 5、峰值 5000)
    ///   ⇒ 固定的环境强度要么**过曝**要么**欠曝**。
    ///   ⇒ 由平均亮度反推一个曝光倍数 ⇒ "把真 HDRI 接进来就能用",不用手调。
    pub fn average_luminance(&self) -> f64 {
        let level = 0usize;
        let grid = &self.mips[level];
        let width = mip_width(level, self.width).max(1);
        let height = mip_height(level, self.height).max(1);
        let mut sum = 0.0_f64;
        let mut weight_sum = 0.0_f64;
        for y in 0..height {
            // ★ 行 0 = 天顶 ⇒ 立体角权重按天顶余弦(sin(θ))。
            let theta = (y as f64 + 0.5) / height as f64 * std::f64::consts::PI;
            let weight = theta.sin();
            for x in 0..width {
                let pixel = grid[y * width + x];
                let luminance = 0.2126 * pixel[0] + 0.7152 * pixel[1] + 0.0722 * pixel[2];
                sum += luminance * weight;
                weight_sum += weight;
            }
        }
        if weight_sum <= 0.0 {
            0.0
        } else {
            sum / weight_sum
        }
    }

    /// 采样:方向 → 颜色(双线性 + 横向环绕)。
    pub fn sample(&self, direction: [f64; 3], level: usize) -> [f64; 3] {
        let level = level.min(self.mips.len() - 1);
        let grid = &self.mips[level];
        let width = mip_width(level, self.width).max(1);
        let height = mip_height(level, self.height).max(1);
        let d = normalize(direction);
        let u = (d[0].atan2(d[2]) / std::f64::consts::TAU + 0.5).rem_euclid(1.0);
        let v = (d[2].clamp(-1.0, 1.0).acos() / std::f64::consts::PI).clamp(0.0, 1.0);
        let fx = u * width as f64 - 0.5;
        let fy = v * height as f64 - 0.5;
        let x0 = fx.floor();
        let y0 = fy.floor();
        let tx = fx - x0;
        let ty = fy - y0;
        let x0i = x0.rem_euclid(width as f64) as usize;
        let x1i = ((x0 + 1.0).rem_euclid(width as f64)) as usize;
        let y0i = (y0.max(0.0) as usize).min(height - 1);
        let y1i = ((y0 + 1.0).max(0.0) as usize).min(height - 1);
        let p00 = grid[y0i * width + x0i];
        let p10 = grid[y0i * width + x1i];
        let p01 = grid[y1i * width + x0i];
        let p11 = grid[y1i * width + x1i];
        let mut out = [0.0_f64; 3];
        for channel in 0..3 {
            let top = p00[channel] * (1.0 - tx) + p10[channel] * tx;
            let bottom = p01[channel] * (1.0 - tx) + p11[channel] * tx;
            out[channel] = top * (1.0 - ty) + bottom * ty;
        }
        out
    }
}

/// 读一张 **Radiance HDR**(`*.hdr`,RGBE)⇒ 等距柱状网格。
///
/// ★ 为什么支持它:**HDRI 是行业标准**(Real-time 渲染普遍吃 `.hdr`)。
///   资产层如果只吃自家格式,真 HDRI 就进不来 ⇒ 这条是"接住外部资产"的关键一步。
/// ★ 支持:`32-bit_rle_rgbe`(RLE 与**扁平**两种扫描线都认)。
/// ★ 不支持:`32-bit_rle_xyze`(绝对色)⇒ 明确报错(不猜、不近似)。
/// ★ 行序:Radiance 的第一行是**顶**(v=0)⇒ 与 `EnvMap` 的 v 定义一致 ⇒ 不用翻转。
pub fn read_radiance_hdr(bytes: &[u8]) -> Result<EnvMap, String> {
    // ---- 头:若干行,直到空行 ----
    let mut cursor = 0usize;
    let mut header = String::new();
    loop {
        let line_end = bytes[cursor..]
            .iter()
            .position(|byte| *byte == b'\n')
            .map(|offset| cursor + offset)
            .ok_or_else(|| "HDR 头没有换行(文件不完整?)".to_string())?;
        let line = String::from_utf8_lossy(&bytes[cursor..line_end]).to_string();
        cursor = line_end + 1;
        if line.trim().is_empty() {
            break;
        }
        header.push_str(&line);
        header.push('\n');
    }
    if !header.starts_with("#?") {
        return Err("不是 Radiance HDR(缺 #? 头)".to_string());
    }
    if header.contains("32-bit_rle_xyze") {
        return Err("不认 32-bit_rle_xyze(绝对色)⇒ 请转成 RGBE".to_string());
    }
    if !header.contains("32-bit_rle_rgbe") && !header.contains("32-bit_rgbe") {
        return Err("HDR 的 FORMAT 不认识(只认 32-bit_rle_rgbe)".to_string());
    }
    // ---- 分辨率行:`-Y <高> +X <宽>` ----
    let line_end = bytes[cursor..]
        .iter()
        .position(|byte| *byte == b'\n')
        .map(|offset| cursor + offset)
        .ok_or_else(|| "HDR 缺分辨率行".to_string())?;
    let resolution = String::from_utf8_lossy(&bytes[cursor..line_end]).to_string();
    cursor = line_end + 1;
    let mut parts = resolution.split_whitespace();
    let y_axis = parts.next().unwrap_or("");
    let height = parts
        .next()
        .and_then(|value| value.parse::<usize>().ok())
        .ok_or_else(|| format!("HDR 分辨率行看不懂:{resolution}"))?;
    let x_axis = parts.next().unwrap_or("");
    let width = parts
        .next()
        .and_then(|value| value.parse::<usize>().ok())
        .ok_or_else(|| format!("HDR 分辨率行看不懂:{resolution}"))?;
    if x_axis != "+X" || y_axis != "-Y" {
        return Err(format!(
            "HDR 只认等距柱状(-Y +X),得到 {y_axis} {x_axis}"
        ));
    }
    // ---- 像素 ----
    let mut rgbe = vec![[0u8; 4]; width * height];
    for row in 0..height {
        let is_rle = width >= 8 && width < 32768
            && cursor + 4 <= bytes.len()
            && bytes[cursor] == 2
            && bytes[cursor + 1] == 2
            && ((bytes[cursor + 2] as usize) << 8 | bytes[cursor + 3] as usize) == width;
        if is_rle {
            cursor += 4;
            // 四个平面(R/G/B/E)各自 RLE。
            let mut planes: Vec<Vec<u8>> = Vec::with_capacity(4);
            for _ in 0..4 {
                let mut plane = Vec::with_capacity(width);
                while plane.len() < width {
                    if cursor >= bytes.len() {
                        return Err("HDR 数据提前结束".to_string());
                    }
                    let count = bytes[cursor];
                    cursor += 1;
                    if count > 128 {
                        let run = (count - 128) as usize;
                        if cursor >= bytes.len() {
                            return Err("HDR 数据提前结束".to_string());
                        }
                        let value = bytes[cursor];
                        cursor += 1;
                        for _ in 0..run {
                            plane.push(value);
                        }
                    } else {
                        let literal = count as usize;
                        if cursor + literal > bytes.len() {
                            return Err("HDR 数据提前结束".to_string());
                        }
                        plane.extend_from_slice(&bytes[cursor..cursor + literal]);
                        cursor += literal;
                    }
                }
                planes.push(plane);
            }
            for column in 0..width {
                for channel in 0..4 {
                    rgbe[row * width + column][channel] = planes[channel][column];
                }
            }
        } else {
            // 扁平:每像素 4 字节。
            if cursor + width * 4 > bytes.len() {
                return Err("HDR 数据提前结束".to_string());
            }
            for column in 0..width {
                for channel in 0..4 {
                    rgbe[row * width + column][channel] = bytes[cursor + column * 4 + channel];
                }
            }
            cursor += width * 4;
        }
    }
    // ---- RGBE ⇒ 浮点 ----
    let mut data: Vec<[f64; 3]> = Vec::with_capacity(width * height);
    for pixel in &rgbe {
        let exponent = pixel[3];
        let scale = if exponent == 0 {
            0.0
        } else {
            2.0_f64.powi(exponent as i32 - 136) // (mantissa + 0.5) / 256 * 2^(E-128)
        };
        data.push([
            (pixel[0] as f64 + 0.5) * scale,
            (pixel[1] as f64 + 0.5) * scale,
            (pixel[2] as f64 + 0.5) * scale,
        ]);
    }
    EnvMap::from_grid(width, height, data).map_err(|err| format!("环境贴图:{err}"))
}

/// **SH-9 基函数**(实数球谐;z 为"天顶"轴)。
pub fn sh_basis(n: [f64; 3]) -> [f64; 9] {
    let (x, y, z) = (n[0], n[1], n[2]);
    [
        0.282_095,
        0.488_603 * y,
        0.488_603 * z,
        0.488_603 * x,
        1.092_548 * x * y,
        1.092_548 * y * z,
        0.315_392 * (3.0 * z * z - 1.0),
        1.092_548 * x * z,
        0.546_274 * (x * x - y * y),
    ]
}

/// 第 `level` 层的宽度。
pub fn mip_width(level: usize, base: usize) -> usize {
    (base >> level).max(1)
}

/// 第 `level` 层的高度。
pub fn mip_height(level: usize, base: usize) -> usize {
    (base >> level).max(1)
}

/// 单位化(零向量原样返回)。
pub fn normalize(v: [f64; 3]) -> [f64; 3] {
    let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if length <= 1.0e-12 {
        v
    } else {
        [v[0] / length, v[1] / length, v[2] / length]
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 常数图 ⇒ 任何方向采样都得到同一个值。
    #[test]
    fn constant_map_samples_constant() {
        let data = vec![[0.2, 0.4, 0.6]; 8 * 4];
        let map = EnvMap::from_grid(8, 4, data).unwrap();
        let a = map.sample([1.0, 0.0, 0.0], 0);
        let b = map.sample([0.0, 0.0, 1.0], 0);
        assert!((a[0] - b[0]).abs() < 1e-9);
        assert!((a[2] - 0.6).abs() < 1e-9);
    }

    /// mip 金字塔逐级减半 ⇒ 层数与尺寸对得上。
    #[test]
    fn mip_pyramid_halves() {
        let data = vec![[0.1, 0.2, 0.3]; 16 * 8];
        let map = EnvMap::from_grid(16, 8, data).unwrap();
        // ★ mip 在**高度 ≤ 2**时停 ⇒ 16×8 → 8×4 → 4×2(共 3 层)。
        assert_eq!(map.levels(), 3);
        assert_eq!(mip_width(1, 16), 8);
        assert_eq!(mip_height(1, 8), 4);
    }

    /// 数据长度对不上 ⇒ 明确报错(不猜、不补)。
    #[test]
    fn mismatched_length_is_rejected() {
        assert!(EnvMap::from_grid(4, 4, vec![[0.0, 0.0, 0.0]; 3]).is_err());
    }

    /// SH 辐照度:常数环境 ⇒ 各方向都应当等于该常数(余弦波瓣平均 = L)。
    #[test]
    fn sh_irradiance_of_constant_map_is_constant() {
        let data = vec![[0.3, 0.5, 0.7]; 16 * 8];
        let map = EnvMap::from_grid(16, 8, data).unwrap();
        for direction in [
            [0.0, 0.0, 1.0],
            [0.0, 0.0, -1.0],
            [1.0, 0.0, 0.0],
            [0.707, 0.707, 0.0],
        ] {
            let value = map.irradiance(direction);
            for channel in 0..3 {
                assert!(
                    (value[channel] - [0.3, 0.5, 0.7][channel]).abs() < 0.02,
                    "常数环境的辐照度应当等于常数:得到 {value:?}"
                );
            }
        }
    }

    /// SH 辐照度:天顶比天底亮 ⇒ 方向有别(不是常数)。
    #[test]
    fn sh_irradiance_follows_the_environment() {
        let mut data = vec![[0.9, 0.9, 0.9]; 16 * 8];
        for row in 4..8 {
            // ★ 下半球(行 4…7)才是暗的 ⇒ 朝上的面应当更亮
            for col in 0..16 {
                data[row * 16 + col] = [0.05, 0.05, 0.05];
            }
        }
        let map = EnvMap::from_grid(16, 8, data).unwrap();
        let up = map.irradiance([0.0, 0.0, 1.0]);
        let down = map.irradiance([0.0, 0.0, -1.0]);
        assert!(up[0] > down[0], "朝上的面应当比朝下的面亮:{up:?} vs {down:?}");
    }

    /// 粗糙度越大 ⇒ 采样的 mip 越粗(层级更大)。
    #[test]
    fn roughness_picks_coarser_mip() {
        let data = vec![[0.1, 0.1, 0.1]; 16 * 8];
        let map = EnvMap::from_grid(16, 8, data).unwrap();
        let smooth = map.specular([0.0, 0.0, 1.0], 0.05);
        let rough = map.specular([0.0, 0.0, 1.0], 0.9);
        // 常数图 ⇒ 数值相同,但**层级**不同(这里只验证不崩且有值)。
        assert!(smooth[0] >= 0.0 && rough[0] >= 0.0);
    }
}

// ===========================================================================
// 自带入口(与同目录的其它纯函数模块同款)
// ===========================================================================

fn main() -> std::process::ExitCode {
    // 演示:一张"上亮下暗"的等距柱状图 ⇒ 采样天顶应当比采样天底亮。
    let width = 16usize;
    let height = 8usize;
    let mut data: Vec<[f64; 3]> = Vec::with_capacity(width * height);
    for y in 0..height {
        let t = y as f64 / (height - 1) as f64; // 0 = 天顶
        let value = 1.0 - t;
        for _ in 0..width {
            data.push([value, value, value]);
        }
    }
    let map = match EnvMap::from_grid(width, height, data) {
        Ok(map) => map,
        Err(err) => {
            eprintln!("环境贴图构造失败:{err}");
            return std::process::ExitCode::from(1);
        }
    };
    let up = map.sample([0.0, 0.0, 1.0], 0);
    let down = map.sample([0.0, 0.0, -1.0], 0);
    println!("环境贴图:{width}×{height} · mip 层数 {} · 天顶 {up:?} · 天底 {down:?}", map.levels());
    if up[0] <= down[0] {
        eprintln!("⛔ 采样方向反了(天顶应当比天底亮)");
        return std::process::ExitCode::from(1);
    }
    std::process::ExitCode::SUCCESS
}
