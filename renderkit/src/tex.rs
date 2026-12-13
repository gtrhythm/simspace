//! **程序化纹理(纯函数模块)** —— 材质绑定 · 盒投影 UV · 采样。
//!
//! ## 做什么
//!
//! 给 C′ 光栅化器提供**程序化纹理**:棋盘格 / 条纹 / 渐变 / 同心圆 /
//! **拉丝金属 / 木纹 / 六角蜂窝 / 冲孔板** ——
//! **纯函数、零外部资源、零第三方依赖、零 IO** ⇒ 纹理本体不进仓库、不进空间定义。
//!
//! ## 不做什么
//!
//! - **不读空间定义、不读状态**:纹理只是**观测侧**的旋钮(SP-55)⇒ 不改任何物理结论。
//! - **不碰几何**:纹理只影响**颜色**;深度、掩码归属、几何一律不变(SP-44 的反查不受影响)。
//! - **不存外部贴图**:第一版只做程序化纹理;外部贴图文件要在**视觉映射表的绑定段**里声明路径与出处
//!   (渲染器里不许硬编码路径)—— 那是下一档的事。
//!
//! ## 材质绑定在哪
//!
//! **在视觉映射表里**(与 `color` 同层)⇒ 不进空间定义、不进内核:
//!
//! ```jsonc
//! "materials": [
//!   { "part_id": "bed", "texture": "checker", "uv_scale": [20.0, 20.0],
//!     "params": { "color_a": [0.5,0.5,0.5], "color_b": [0.6,0.6,0.6] },
//!     "source": { "id": "procedural", "version": "1.0" } }
//! ]
//! ```
//!
//! ## UV 约定(盒投影 · box projection)
//!
//! 程序化纹理没有 UV ⇒ 用**盒投影**:按像素所在面的**法线主轴**选两个世界坐标当 2D 坐标。
//!
//! | 条件 | 取用的两个坐标 | 含义 |
//! |---|---|---|
//! | `|n.x| ≥ |n.y|` 且 `|n.x| ≥ |n.z|` | `(y, z)` | 面主要朝 ±X |
//! | 否则 `|n.y| ≥ |n.z|` | `(x, z)` | 面主要朝 ±Y |
//! | 否则 | `(x, y)` | 面主要朝 ±Z |
//!
//! **平局按 `x > y > z` 的优先级判**(写死 ⇒ 可复现)。随后乘以 `uv_scale`(单位:每米多少格)。
//!
//! ## 确定性
//!
//! 图案判定与颜色混合**全用整数**(坐标放大 10⁶ 倍取整;混合系数用 16 位定点)⇒
//! **同一输入 ⇒ 同字节**;浮点只出现在一次乘法里(且顺序固定)。

/// 纹理种类。
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Texture {
    /// 不上纹理(缺省 ⇒ 旧行为逐字节不变)。
    None,
    /// 棋盘格:`floor(u) + floor(v)` 的奇偶。
    Checker,
    /// 条纹:沿 u 方向交替(`floor(u)` 的奇偶)。
    Stripe,
    /// 渐变:`frac(v)` 从 `color_a` 渐到 `color_b`(每个格内一次锯齿渐变)。
    Gradient,
    /// 同心圆:`floor(√(u²+v²))` 的奇偶。
    Rings,
    /// **拉丝金属**:细密的平行划痕(高频) + 缓慢的亮度起伏(低频)。
    Brushed,
    /// **木纹**:年轮状条带(带扰动) + 低频色斑。
    Wood,
    /// **六角蜂窝**:六角格的边线(格内亮、格线暗)。
    Hex,
    /// **冲孔板**:规则圆孔阵列(孔内暗、孔外平)。
    Perforated,
}

impl Texture {
    /// 文本 → 纹理(不认识 ⇒ `None`)。
    pub fn parse(text: &str) -> Option<Texture> {
        match text {
            "none" => Some(Texture::None),
            "checker" => Some(Texture::Checker),
            "stripe" => Some(Texture::Stripe),
            "gradient" => Some(Texture::Gradient),
            "rings" => Some(Texture::Rings),
            "brushed" => Some(Texture::Brushed),
            "wood" => Some(Texture::Wood),
            "hex" => Some(Texture::Hex),
            "perforated" => Some(Texture::Perforated),
            _ => None,
        }
    }

    /// 纹理 → 文本(出处用)。
    pub fn as_str(self) -> &'static str {
        match self {
            Texture::None => "none",
            Texture::Checker => "checker",
            Texture::Stripe => "stripe",
            Texture::Gradient => "gradient",
            Texture::Rings => "rings",
            Texture::Brushed => "brushed",
            Texture::Wood => "wood",
            Texture::Hex => "hex",
            Texture::Perforated => "perforated",
        }
    }

    /// 这个纹理是否会产生颜色差异(= 非 `none`)。
    pub fn is_active(self) -> bool {
        self != Texture::None
    }
}

/// 坐标定点放大倍数(1 米 = 10⁶ 个定点单位)。
const FIX: f64 = 1.0e6;
/// 同上的**整数**形式(纹理新四种的定点运算用它)。
const FIXI: i64 = 1_000_000;
/// 混合系数的定点分母(16 位)。
const MIX: i64 = 65_536;

/// 一条**材质绑定**(来自视觉映射表的 `materials` 段)。
#[derive(Clone, Debug)]
pub struct Material {
    /// 这个绑定管哪个装配件。
    pub part_id: String,
    /// 纹理种类。
    pub texture: Texture,
    /// 盒投影的缩放(每米多少格)。
    pub uv_scale: [f64; 2],
    /// 图案的两种颜色(0…255)。
    pub color_a: [u8; 3],
    pub color_b: [u8; 3],
    /// 出处(程序化 ⇒ `procedural`;外部贴图 ⇒ 贴图路径的出处)。
    pub source_id: String,
    pub source_version: String,
    /// 绑定说明(可查)。
    pub note: String,
    /// **金属度** 0…1(PBR 档用;观感参数,不是物理量)。
    pub metallic: f64,
    /// **粗糙度** 0…1(PBR 档用)。
    pub roughness: f64,
    /// ★ **细节层**(材质 DSL 的 `residual` 段)—— 微观纹理的采样源。
    ///   缺省 = 没有细节层(旧行为)。
    pub residual: Option<Residual>,
    /// ★ **基色取哪儿**:`material`(材质的本色)/ `part`(装配件的漆色)。
    ///   ★ 喷漆件看的是**漆**(装配件的颜色),裸金属看的是**材质本色**。
    pub color_source: String,
    /// ★ **自发光辐亮度**(材质 DSL 的 `base.emissive` 段;G2)—— 缺省 = 不发光(旧行为)。
    ///
    /// ★ 这是"**把件变成真实面光源**"的入口:材质声明自发光 ⇒ 该件的三角面在路径追踪里
    ///   **发光**(辐亮度 = 这里给的值)⇒ 面积光可以**显式采样 + MIS 加权**(不再是
    ///   "方向光的角直径"近似)。规格见 `docs/design/material-dsl-spec.md` §6.1。
    pub emission: Option<[f64; 3]>,
    /// ★ **G4 的材质族参数**(透射 / 清漆 / 各向异性 / SSS / 体积吸收)。
    ///   缺省 = **全部关** ⇒ 旧行为**逐字节不变**。
    ///   规格见 `docs/design/material-dsl-spec.md` §6.2c。
    pub fx: crate::shade::MaterialFx,
}

/// **细节层**的声明(来自材质 DSL 的 `residual` 段)。
#[derive(Clone, Debug)]
pub struct Residual {
    /// 资产 id(如 `asset://tex/detail_brushed`)。
    pub source: String,
    /// 混合方式:`multiply` / `overlay` / `add`。
    pub mode: String,
    /// 强度 0…1。
    pub strength: f64,
    /// 贴图密度(每米多少格)。
    pub scale: f64,
    /// ★ **粗糙度**的调制强度(细节图的粗糙度 − 0.5)乘上它。
    pub roughness_strength: f64,
    /// ★ **法线**的扰动强度(切空间法线乘上它)。
    pub normal_strength: f64,
    /// ★ **金属度**的调制强度(细节图的金属度 − 0.5)乘上它;缺省 0 ⇒ 旧行为。
    pub metallic_strength: f64,
}

/// 双线性采样一张 RGB 网格。
pub fn bilinear_rgb(
    data: &[[u8; 3]],
    width: usize,
    height: usize,
    u: f64,
    v: f64,
) -> [f64; 3] {
    let (x0, y0, x1, y1, tx, ty) = bilinear_coords(data.len(), width, height, u, v);
    let mut out = [0.0_f64; 3];
    for channel in 0..3 {
        let value = data[y0 * width + x0][channel] as f64 * (1.0 - tx) * (1.0 - ty)
            + data[y0 * width + x1][channel] as f64 * tx * (1.0 - ty)
            + data[y1 * width + x0][channel] as f64 * (1.0 - tx) * ty
            + data[y1 * width + x1][channel] as f64 * tx * ty;
        out[channel] = value / 255.0;
    }
    out
}

/// 双线性采样的四个下标与两个权重(横向不环绕)。
pub fn bilinear_coords(
    len: usize,
    width: usize,
    height: usize,
    u: f64,
    v: f64,
) -> (usize, usize, usize, usize, f64, f64) {
    let _ = len;
    let fx = (u.rem_euclid(1.0)) * width as f64 - 0.5;
    let fy = (v.rem_euclid(1.0)) * height as f64 - 0.5;
    let x0 = fx.floor();
    let y0 = fy.floor();
    let tx = fx - x0;
    let ty = fy - y0;
    let clamp_x = |value: f64| -> usize { (value.max(0.0) as usize).min(width - 1) };
    let clamp_y = |value: f64| -> usize { (value.max(0.0) as usize).min(height - 1) };
    (
        clamp_x(x0),
        clamp_y(y0),
        clamp_x(x0 + 1.0),
        clamp_y(y0 + 1.0),
        tx,
        ty,
    )
}

/// 生成 **mip 金字塔**(2×2 盒式滤波;逐层减半)。
pub fn build_mips(texture: &DetailTexture) -> Vec<MipLevel> {
    let mut levels = Vec::new();
    let mut width = texture.width;
    let mut height = texture.height;
    let mut data = texture.data.clone();
    let mut roughness: Option<Vec<u8>> = texture.roughness.clone();
    let mut metallic: Option<Vec<u8>> = texture.metallic.clone();
    let mut normal: Option<Vec<[u8; 3]>> = texture.normal.clone();
    // ★ **height 通道**(G3):专用高度图 ⇒ 也进 mip 塔(否则远处的位移会闪)。
    let mut height_map: Option<Vec<u8>> = texture.height_map.clone();
    while width > 1 || height > 1 {
        let new_width = (width / 2).max(1);
        let new_height = (height / 2).max(1);
        let mut next_data: Vec<[u8; 3]> = Vec::with_capacity(new_width * new_height);
        let rough_grid = roughness.clone();
        let metallic_grid = metallic.clone();
        let normal_grid = normal.clone();
        let height_grid = height_map.clone();
        let mut next_roughness: Option<Vec<u8>> = rough_grid
            .as_ref()
            .map(|grid| Vec::with_capacity(new_width * new_height));
        let mut next_metallic: Option<Vec<u8>> = metallic_grid
            .as_ref()
            .map(|grid| Vec::with_capacity(new_width * new_height));
        let mut next_normal: Option<Vec<[u8; 3]>> =
            normal_grid.as_ref().map(|grid| Vec::with_capacity(new_width * new_height));
        let mut next_height: Option<Vec<u8>> =
            height_grid.as_ref().map(|grid| Vec::with_capacity(new_width * new_height));
        for y in 0..new_height {
            for x in 0..new_width {
                let x0 = (x * 2).min(width - 1);
                let y0 = (y * 2).min(height - 1);
                let x1 = (x * 2 + 1).min(width - 1);
                let y1 = (y * 2 + 1).min(height - 1);
                let mut pixel = [0u8; 3];
                for channel in 0..3 {
                    let sum = data[y0 * width + x0][channel] as u32
                        + data[y0 * width + x1][channel] as u32
                        + data[y1 * width + x0][channel] as u32
                        + data[y1 * width + x1][channel] as u32;
                    pixel[channel] = ((sum + 2) / 4) as u8;
                }
                next_data.push(pixel);
                if let Some(grid) = &rough_grid {
                    let sum = grid[y0 * width + x0] as u32
                        + grid[y0 * width + x1] as u32
                        + grid[y1 * width + x0] as u32
                        + grid[y1 * width + x1] as u32;
                    next_roughness
                        .as_mut()
                        .unwrap()
                        .push(((sum + 2) / 4) as u8);
                }
                if let Some(grid) = &metallic_grid {
                    let sum = grid[y0 * width + x0] as u32
                        + grid[y0 * width + x1] as u32
                        + grid[y1 * width + x0] as u32
                        + grid[y1 * width + x1] as u32;
                    next_metallic.as_mut().unwrap().push(((sum + 2) / 4) as u8);
                }
                if let Some(grid) = &normal_grid {
                    let mut pixel = [0u8; 3];
                    for channel in 0..3 {
                        let sum = grid[y0 * width + x0][channel] as u32
                            + grid[y0 * width + x1][channel] as u32
                            + grid[y1 * width + x0][channel] as u32
                            + grid[y1 * width + x1][channel] as u32;
                        pixel[channel] = ((sum + 2) / 4) as u8;
                    }
                    next_normal.as_mut().unwrap().push(pixel);
                }
                if let Some(grid) = &height_grid {
                    let sum = grid[y0 * width + x0] as u32
                        + grid[y0 * width + x1] as u32
                        + grid[y1 * width + x0] as u32
                        + grid[y1 * width + x1] as u32;
                    next_height.as_mut().unwrap().push(((sum + 2) / 4) as u8);
                }
            }
        }
        width = new_width;
        height = new_height;
        data = next_data;
        roughness = next_roughness;
        metallic = next_metallic;
        normal = next_normal;
        height_map = next_height;
        levels.push(MipLevel {
            width,
            height,
            data: data.clone(),
            roughness: roughness.clone(),
            metallic: metallic.clone(),
            normal: normal.clone(),
            height_map: height_map.clone(),
        });
    }
    levels
}

/// 一张**细节贴图**(`simspace-tex/1.0`)—— **平面网格**(与盒投影配套)。
///
/// ★ 三个通道(都可选):
/// · **albedo**:行优先 RGB(0…255;**中灰 = 中性**);
/// · **roughness**:行优先单通道(0…255;128 = 不改粗糙度);
/// · **normal**:行优先 RGB(**切空间法线**,128/128/255 = 不扰动)。
#[derive(Clone, Debug)]
pub struct DetailTexture {
    /// 宽(像素)。
    pub width: usize,
    /// 高(像素)。
    pub height: usize,
    /// 行优先的 RGB(0…255;**中灰 = 中性**)。
    pub data: Vec<[u8; 3]>,
    /// 可选:粗糙度图(0…255;128 = 中性)。
    pub roughness: Option<Vec<u8>>,
    /// ★ 可选:**金属度图**(0…255;128 = 不改金属度)—— 金属/粗糙工作流的第四通道。
    pub metallic: Option<Vec<u8>>,
    /// 可选:切空间法线图(0…255 ⇒ -1…1)。
    pub normal: Option<Vec<[u8; 3]>>,
    /// ★ **可选:高度图**(G3 · 专用高度通道;0…255;**128 = 中性 = 零位移**)。
    ///
    /// ★ 这是"**真位移**"的入口:位移不再拿 albedo 的亮度当代理。
    ///   老贴图**没有**这个通道 ⇒ 读取端回落成旧的亮度代理(缺省即不变)。
    pub height_map: Option<Vec<u8>>,
    /// ★ **mip 金字塔**(第 0 层 = 本体;后面每层减半)⇒ 远处不再"沙沙响"。
    pub levels: Vec<MipLevel>,
}

/// **一层 mip**(尺寸减半 ⇒ 同样面积覆盖更多纹素 ⇒ 远处用它)。
#[derive(Clone, Debug)]
pub struct MipLevel {
    /// 宽(像素)。
    pub width: usize,
    /// 高(像素)。
    pub height: usize,
    /// albedo。
    pub data: Vec<[u8; 3]>,
    /// 可选:粗糙度。
    pub roughness: Option<Vec<u8>>,
    /// 可选:金属度。
    pub metallic: Option<Vec<u8>>,
    /// 可选:法线。
    pub normal: Option<Vec<[u8; 3]>>,
    /// ★ 可选:高度图(G3;128 = 中性 = 零位移)。
    pub height_map: Option<Vec<u8>>,
}

// ===========================================================================
// ★ G3:各向异性过滤 —— 足迹(footprint)与多抽样
// ===========================================================================

/// ★ **像素足迹**(G3)—— 一个像素在贴图上覆盖的**椭圆**(用长轴/短轴描述)。
///
/// ★ **怎么来的**:屏幕空间的 UV 导数(`du/dx, dv/dx, du/dy, dv/dy`,单位 = UV/像素)
///   ⇒ 换算到**纹素空间**(u 方向乘宽、v 方向乘高)⇒ 得到两个像素步向量 `A`(屏幕 x 方向)
///   与 `B`(屏幕 y 方向)⇒ 足迹 = 它们张成的平行四边形。
///   它的两个**奇异值**就是足迹的**长轴**与**短轴**(纹素)——
///   `AᵀA = [[P,R],[R,Q]]` 的两个特征值 λ₁ ≥ λ₂ ⇒ 长轴 = √λ₁ · 短轴 = √λ₂。
///
/// ★ **为什么用"解析导数"而不是"邻像素差分"**:
///   邻像素差分要跨像素取值 ⇒ 在**分带并行**下会跨带 ⇒ 线程数会改结果。
///   解析导数**只依赖本三角面** ⇒ 同一个像素无论谁算都一样 ⇒ **线程数不改结果**。
#[derive(Clone, Copy, Debug)]
pub struct Footprint {
    /// 长轴长度(纹素)。
    pub major: f64,
    /// 短轴长度(纹素)。
    pub minor: f64,
    /// 长轴方向(纹素空间;x = U 方向、y = V 方向;单位向量)。
    pub direction: [f64; 2],
}

impl Footprint {
    /// ★ 由**屏幕空间 UV 导数**与贴图尺寸算出足迹(纹素空间)。
    ///
    /// * `dudx/dvdx` = 屏幕 x 方向走一个像素时 UV 的变化;
    /// * `dudy/dvdy` = 屏幕 y 方向走一个像素时 UV 的变化。
    pub fn from_derivatives(
        dudx: f64,
        dvdx: f64,
        dudy: f64,
        dvdy: f64,
        width: usize,
        height: usize,
    ) -> Footprint {
        // 屏幕一个像素步在**纹素空间**里的位移。
        let ax = dudx * width as f64;
        let ay = dvdx * height as f64;
        let bx = dudy * width as f64;
        let by = dvdy * height as f64;
        // AᵀA 的三个独立元素。
        let p = ax * ax + ay * ay;
        let q = bx * bx + by * by;
        let r = ax * bx + ay * by;
        let half = (p + q) * 0.5;
        let diff = (p - q) * 0.5;
        let root = (diff * diff + r * r).sqrt();
        let lambda1 = (half + root).max(0.0);
        let lambda2 = (half - root).max(0.0);
        let major = lambda1.sqrt();
        let minor = lambda2.sqrt();
        // 长轴方向 = AᵀA 对 λ₁ 的特征向量:(R, λ₁ − P)(R ≈ 0 时退化 ⇒ 取坐标轴)。
        let direction = if r.abs() > 1.0e-12 {
            let vx = r;
            let vy = lambda1 - p;
            let length = (vx * vx + vy * vy).sqrt();
            if length > 1.0e-12 {
                [vx / length, vy / length]
            } else {
                [1.0, 0.0]
            }
        } else if p >= q {
            [1.0, 0.0]
        } else {
            [0.0, 1.0]
        };
        Footprint {
            major,
            minor,
            direction,
        }
    }

    /// ★ **各向异性比**(长轴 / 短轴;1 = 各向同性)。
    pub fn ratio(&self) -> f64 {
        if self.minor > 1.0e-12 {
            self.major / self.minor
        } else {
            f64::INFINITY
        }
    }
}

/// ★ **一次采样出来的四个通道**(albedo / roughness / metallic / normal)。
#[derive(Clone, Debug)]
pub struct DetailSample {
    /// 基色(0…1)。
    pub albedo: [f64; 3],
    /// 粗糙度(0…1;没有粗糙度图 ⇒ None)。
    pub roughness: Option<f64>,
    /// 金属度(0…1;没有金属度图 ⇒ None)。
    pub metallic: Option<f64>,
    /// 切空间法线;没有法线图 ⇒ None。
    pub normal: Option<[f64; 3]>,
}

impl DetailTexture {
    /// 由网格构造(长度对不上 ⇒ 明确报错)。
    pub fn from_grid(width: usize, height: usize, data: Vec<[u8; 3]>) -> Result<DetailTexture, String> {
        if width == 0 || height == 0 {
            return Err("细节贴图尺寸为 0".to_string());
        }
        if data.len() != width * height {
            return Err(format!(
                "细节贴图数据长度 {} ≠ 宽 × 高 = {}",
                data.len(),
                width * height
            ));
        }
        Ok(DetailTexture {
            width,
            height,
            data,
            roughness: None,
            metallic: None,
            normal: None,
            height_map: None,
            levels: Vec::new(),
        })
    }

    /// 带**粗糙度 / 法线**通道的构造。
    pub fn with_channels(
        width: usize,
        height: usize,
        data: Vec<[u8; 3]>,
        roughness: Option<Vec<u8>>,
        normal: Option<Vec<[u8; 3]>>,
    ) -> Result<DetailTexture, String> {
        let mut texture = DetailTexture::from_grid(width, height, data)?;
        if let Some(grid) = &roughness {
            if grid.len() != width * height {
                return Err(format!(
                    "粗糙度图长度 {} ≠ 宽 × 高 = {}",
                    grid.len(),
                    width * height
                ));
            }
        }
        if let Some(grid) = &normal {
            if grid.len() != width * height {
                return Err(format!(
                    "法线图长度 {} ≠ 宽 × 高 = {}",
                    grid.len(),
                    width * height
                ));
            }
        }
        texture.roughness = roughness;
        texture.normal = normal;
        texture.levels = build_mips(&texture);
        Ok(texture)
    }

    /// 挂上**金属度图**(金属/粗糙工作流的第四通道;128 = 中性)。
    ///
    /// ★ 独立的挂载口(不动 `with_channels` 的签名)⇒ 旧调用方零改动。
    pub fn with_metallic(mut self, metallic: Option<Vec<u8>>) -> Result<DetailTexture, String> {
        if let Some(grid) = &metallic {
            if grid.len() != self.width * self.height {
                return Err(format!(
                    "金属度图长度 {} ≠ 宽 × 高 = {}",
                    grid.len(),
                    self.width * self.height
                ));
            }
        }
        self.metallic = metallic;
        self.levels = build_mips(&self);
        Ok(self)
    }

    /// ★ **挂上高度图**(G3 · 专用 height 通道;128 = 中性 = 零位移)。
    ///
    /// ★ 独立的挂载口(不动 `with_channels` 的签名)⇒ 旧调用方零改动;
    ///   老贴图**没有**这个通道 ⇒ 位移回落成旧的"albedo 亮度代理"(缺省即不变)。
    pub fn with_height(mut self, height: Option<Vec<u8>>) -> Result<DetailTexture, String> {
        if let Some(grid) = &height {
            if grid.len() != self.width * self.height {
                return Err(format!(
                    "高度图长度 {} ≠ 宽 × 高 = {}",
                    grid.len(),
                    self.width * self.height
                ));
            }
        }
        self.height_map = height;
        self.levels = build_mips(&self);
        Ok(self)
    }

    /// ★ **有没有高度通道**(G3)—— 位移据此选"真高度"还是"亮度代理"。
    pub fn has_height(&self) -> bool {
        self.height_map.is_some()
    }

    /// 按 **LOD** 采样 albedo(0 = 最细层)。
    ///
    /// ★ LOD 由渲染器按"一个像素覆盖多少纹素"算出来(见 `lod_for`)。
    pub fn sample_level(&self, u: f64, v: f64, lod: usize) -> [f64; 3] {
        if self.levels.is_empty() || lod == 0 {
            return self.sample(u, v);
        }
        let level = &self.levels[lod.min(self.levels.len() - 1)];
        bilinear_rgb(&level.data, level.width, level.height, u, v)
    }

    /// 按 **LOD** 采样粗糙度。
    pub fn sample_level_roughness(&self, u: f64, v: f64, lod: usize) -> Option<f64> {
        if self.levels.is_empty() || lod == 0 {
            return self.sample_roughness(u, v);
        }
        let level = &self.levels[lod.min(self.levels.len() - 1)];
        let grid = level.roughness.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = bilinear_coords(grid.len(), level.width, level.height, u, v);
        Some(
            (grid[y0 * level.width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * level.width + x1] as f64 * tx * (1.0 - ty)
                + grid[y1 * level.width + x0] as f64 * (1.0 - tx) * ty
                + grid[y1 * level.width + x1] as f64 * tx * ty)
                / 255.0,
        )
    }

    /// 按 **LOD** 采样金属度(0…1;128 = 中性 0.5)。
    pub fn sample_level_metallic(&self, u: f64, v: f64, lod: usize) -> Option<f64> {
        if self.levels.is_empty() || lod == 0 {
            return self.sample_metallic(u, v);
        }
        let level = &self.levels[lod.min(self.levels.len() - 1)];
        let grid = level.metallic.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = bilinear_coords(grid.len(), level.width, level.height, u, v);
        Some(
            (grid[y0 * level.width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * level.width + x1] as f64 * tx * (1.0 - ty)
                + grid[y1 * level.width + x0] as f64 * (1.0 - tx) * ty
                + grid[y1 * level.width + x1] as f64 * tx * ty)
                / 255.0,
        )
    }

    /// 按 **LOD** 采样法线。
    pub fn sample_level_normal(&self, u: f64, v: f64, lod: usize) -> Option<[f64; 3]> {
        if self.levels.is_empty() || lod == 0 {
            return self.sample_normal(u, v);
        }
        let level = &self.levels[lod.min(self.levels.len() - 1)];
        let grid = level.normal.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) =
            bilinear_coords(grid.len(), level.width, level.height, u, v);
        let mut out = [0.0_f64; 3];
        for channel in 0..3 {
            let value = grid[y0 * level.width + x0][channel] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * level.width + x1][channel] as f64 * tx * (1.0 - ty)
                + grid[y1 * level.width + x0][channel] as f64 * (1.0 - tx) * ty
                + grid[y1 * level.width + x1][channel] as f64 * tx * ty;
            out[channel] = value / 127.5 - 1.0;
        }
        Some(out)
    }

    /// 按 **LOD** 采样高度图(G3;0…1;**128 = 中性 = 零位移**;缺省图 ⇒ None)。
    pub fn sample_level_height(&self, u: f64, v: f64, lod: usize) -> Option<f64> {
        if self.levels.is_empty() || lod == 0 {
            return self.sample_height(u, v);
        }
        let level = &self.levels[lod.min(self.levels.len() - 1)];
        let grid = level.height_map.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = bilinear_coords(grid.len(), level.width, level.height, u, v);
        Some(
            (grid[y0 * level.width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * level.width + x1] as f64 * tx * (1.0 - ty)
                + grid[y1 * level.width + x0] as f64 * (1.0 - tx) * ty
                + grid[y1 * level.width + x1] as f64 * tx * ty)
                / 255.0,
        )
    }

    /// 采样**高度图**(G3;0…1;**128 = 中性 = 零位移**;缺省图 ⇒ None)。
    pub fn sample_height(&self, u: f64, v: f64) -> Option<f64> {
        let grid = self.height_map.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = self.bilinear_coords(u, v);
        let value = grid[y0 * self.width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
            + grid[y0 * self.width + x1] as f64 * tx * (1.0 - ty)
            + grid[y1 * self.width + x0] as f64 * (1.0 - tx) * ty
            + grid[y1 * self.width + x1] as f64 * tx * ty;
        Some(value / 255.0)
    }

    /// **mip 层数**(0 = 只有本体)。
    pub fn max_lod(&self) -> usize {
        self.levels.len()
    }

    /// ★ **某一 LOD 的数据**(LOD 0 = 本体;LOD n = `levels[n-1]`)。
    fn level_data(&self, lod: usize) -> (&[[u8; 3]], usize, usize) {
        if lod == 0 || self.levels.is_empty() {
            (&self.data, self.width, self.height)
        } else {
            let level = &self.levels[(lod - 1).min(self.levels.len() - 1)];
            (&level.data, level.width, level.height)
        }
    }

    /// ★ **某一 LOD 的粗糙度图**。
    fn level_roughness(&self, lod: usize) -> Option<&Vec<u8>> {
        if lod == 0 || self.levels.is_empty() {
            self.roughness.as_ref()
        } else {
            let level = &self.levels[(lod - 1).min(self.levels.len() - 1)];
            level.roughness.as_ref()
        }
    }

    /// ★ **某一 LOD 的金属度图**。
    fn level_metallic(&self, lod: usize) -> Option<&Vec<u8>> {
        if lod == 0 || self.levels.is_empty() {
            self.metallic.as_ref()
        } else {
            let level = &self.levels[(lod - 1).min(self.levels.len() - 1)];
            level.metallic.as_ref()
        }
    }

    /// ★ **某一 LOD 的法线图**。
    fn level_normal(&self, lod: usize) -> Option<&Vec<[u8; 3]>> {
        if lod == 0 || self.levels.is_empty() {
            self.normal.as_ref()
        } else {
            let level = &self.levels[(lod - 1).min(self.levels.len() - 1)];
            level.normal.as_ref()
        }
    }

    /// ★ **某一 LOD 的高度图**(G3)。
    fn level_height(&self, lod: usize) -> Option<&Vec<u8>> {
        if lod == 0 || self.levels.is_empty() {
            self.height_map.as_ref()
        } else {
            let level = &self.levels[(lod - 1).min(self.levels.len() - 1)];
            level.height_map.as_ref()
        }
    }

    /// ★ **单次采样(全部通道)**(给定 LOD;双线性)。
    pub fn sample_channels_at(&self, u: f64, v: f64, lod: usize) -> DetailSample {
        let (data, width, height) = self.level_data(lod);
        let albedo = bilinear_rgb(data, width, height, u, v);
        let roughness = self.level_roughness(lod).map(|grid| {
            let (x0, y0, x1, y1, tx, ty) = bilinear_coords(grid.len(), width, height, u, v);
            (grid[y0 * width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * width + x1] as f64 * tx * (1.0 - ty)
                + grid[y1 * width + x0] as f64 * (1.0 - tx) * ty
                + grid[y1 * width + x1] as f64 * tx * ty)
                / 255.0
        });
        let metallic = self.level_metallic(lod).map(|grid| {
            let (x0, y0, x1, y1, tx, ty) = bilinear_coords(grid.len(), width, height, u, v);
            (grid[y0 * width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * width + x1] as f64 * tx * (1.0 - ty)
                + grid[y1 * width + x0] as f64 * (1.0 - tx) * ty
                + grid[y1 * width + x1] as f64 * tx * ty)
                / 255.0
        });
        let normal = self.level_normal(lod).map(|grid| {
            let (x0, y0, x1, y1, tx, ty) = bilinear_coords(grid.len(), width, height, u, v);
            let mut out = [0.0_f64; 3];
            for channel in 0..3 {
                let value = grid[y0 * width + x0][channel] as f64 * (1.0 - tx) * (1.0 - ty)
                    + grid[y0 * width + x1][channel] as f64 * tx * (1.0 - ty)
                    + grid[y1 * width + x0][channel] as f64 * (1.0 - tx) * ty
                    + grid[y1 * width + x1][channel] as f64 * tx * ty;
                out[channel] = value / 127.5 - 1.0;
            }
            out
        });
        DetailSample {
            albedo,
            roughness,
            metallic,
            normal,
        }
    }

    /// ★ **按足迹采样**(G3 · 各向异性过滤)。
    ///
    /// * **各向同性**(`taps = 1`):LOD 由**长轴**决定 ⇒ 掠射角下宁可糊也不要闪
    ///   (经典做法:各向同性滤波按足迹的**最大**跨度选 mip)。
    /// * **各向异性**(`taps > 1`):LOD 由**短轴**决定(细的方向不欠采样)
    ///   + 沿**长轴**均匀抽 `taps` 个点(抽点数 = 长短轴比,钳到 `taps`)
    ///   ⇒ 长轴方向上的细节被**正确地平均掉**(不是随机采样 ⇒ 不闪)。
    ///
    /// ★ `taps = 1` ⇒ 单次双线性 ⇒ 与旧路径同口径。
    /// ★ 全部是**逐像素独立**的浮点运算(顺序固定)⇒ 确定性 ⇒ 线程数不改结果。
    pub fn sample_footprint(
        &self,
        u: f64,
        v: f64,
        footprint: &Footprint,
        taps: usize,
    ) -> DetailSample {
        let max_lod = self.max_lod();
        let span = if taps <= 1 {
            footprint.major
        } else {
            footprint.minor
        };
        let lod = if span > 1.0 {
            (span.log2().floor() as usize).min(max_lod)
        } else {
            0
        };
        let ratio = footprint.ratio();
        let count = if taps <= 1 || !ratio.is_finite() {
            1
        } else {
            (ratio.ceil() as usize).clamp(1, taps)
        };
        let mut acc_albedo = [0.0_f64; 3];
        let mut acc_roughness: Option<f64> = None;
        let mut acc_metallic: Option<f64> = None;
        let mut acc_normal: Option<[f64; 3]> = None;
        for index in 0..count {
            let step = if count == 1 {
                0.0
            } else {
                (index as f64 + 0.5) / count as f64 - 0.5
            };
            // 长轴上的偏移(纹素)⇒ 换回 UV。
            let offset = step * footprint.major;
            let du = footprint.direction[0] * offset / self.width as f64;
            let dv = footprint.direction[1] * offset / self.height as f64;
            let sample = self.sample_channels_at(u + du, v + dv, lod);
            for channel in 0..3 {
                acc_albedo[channel] += sample.albedo[channel];
            }
            if let Some(value) = sample.roughness {
                acc_roughness = Some(acc_roughness.unwrap_or(0.0) + value);
            }
            if let Some(value) = sample.metallic {
                acc_metallic = Some(acc_metallic.unwrap_or(0.0) + value);
            }
            if let Some(value) = sample.normal {
                let slot = acc_normal.get_or_insert([0.0_f64; 3]);
                for channel in 0..3 {
                    slot[channel] += value[channel];
                }
            }
        }
        let scale = 1.0 / count as f64;
        DetailSample {
            albedo: [
                acc_albedo[0] * scale,
                acc_albedo[1] * scale,
                acc_albedo[2] * scale,
            ],
            roughness: acc_roughness.map(|value| value * scale),
            metallic: acc_metallic.map(|value| value * scale),
            normal: acc_normal.map(|value| [value[0] * scale, value[1] * scale, value[2] * scale]),
        }
    }

    /// 采样**粗糙度**(0…1;缺省图 ⇒ 返回 None)。
    pub fn sample_roughness(&self, u: f64, v: f64) -> Option<f64> {
        let grid = self.roughness.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = self.bilinear_coords(u, v);
        let value = grid[y0 * self.width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
            + grid[y0 * self.width + x1] as f64 * tx * (1.0 - ty)
            + grid[y1 * self.width + x0] as f64 * (1.0 - tx) * ty
            + grid[y1 * self.width + x1] as f64 * tx * ty;
        Some(value / 255.0)
    }

    /// 采样**金属度**(0…1;128 = 中性 0.5;缺省图 ⇒ 返回 None)。
    pub fn sample_metallic(&self, u: f64, v: f64) -> Option<f64> {
        let grid = self.metallic.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = self.bilinear_coords(u, v);
        let value = grid[y0 * self.width + x0] as f64 * (1.0 - tx) * (1.0 - ty)
            + grid[y0 * self.width + x1] as f64 * tx * (1.0 - ty)
            + grid[y1 * self.width + x0] as f64 * (1.0 - tx) * ty
            + grid[y1 * self.width + x1] as f64 * tx * ty;
        Some(value / 255.0)
    }

    /// 采样**法线**(切空间,[-1,1] 分量;缺省图 ⇒ 返回 None)。
    pub fn sample_normal(&self, u: f64, v: f64) -> Option<[f64; 3]> {
        let grid = self.normal.as_ref()?;
        let (x0, y0, x1, y1, tx, ty) = self.bilinear_coords(u, v);
        let mut out = [0.0_f64; 3];
        for channel in 0..3 {
            let value = grid[y0 * self.width + x0][channel] as f64 * (1.0 - tx) * (1.0 - ty)
                + grid[y0 * self.width + x1][channel] as f64 * tx * (1.0 - ty)
                + grid[y1 * self.width + x0][channel] as f64 * (1.0 - tx) * ty
                + grid[y1 * self.width + x1][channel] as f64 * tx * ty;
            out[channel] = value / 127.5 - 1.0;
        }
        Some(out)
    }

    /// 双线性采样的四个下标与两个权重。
    fn bilinear_coords(&self, u: f64, v: f64) -> (usize, usize, usize, usize, f64, f64) {
        let fx = (u.rem_euclid(1.0)) * self.width as f64 - 0.5;
        let fy = (v.rem_euclid(1.0)) * self.height as f64 - 0.5;
        let x0 = fx.floor();
        let y0 = fy.floor();
        let tx = fx - x0;
        let ty = fy - y0;
        let clamp_x = |value: f64| -> usize {
            (value.max(0.0) as usize).min(self.width - 1)
        };
        let clamp_y = |value: f64| -> usize {
            (value.max(0.0) as usize).min(self.height - 1)
        };
        (
            clamp_x(x0),
            clamp_y(y0),
            clamp_x(x0 + 1.0),
            clamp_y(y0 + 1.0),
            tx,
            ty,
        )
    }

    /// 采样(双线性;u/v ∈ 0…1,横向**不**环绕)。
    pub fn sample(&self, u: f64, v: f64) -> [f64; 3] {
        let fx = (u.rem_euclid(1.0)) * self.width as f64 - 0.5;
        let fy = (v.rem_euclid(1.0)) * self.height as f64 - 0.5;
        let x0 = fx.floor();
        let y0 = fy.floor();
        let tx = fx - x0;
        let ty = fy - y0;
        let clamp_x = |value: f64| -> usize {
            (value.max(0.0) as usize).min(self.width - 1)
        };
        let clamp_y = |value: f64| -> usize {
            (value.max(0.0) as usize).min(self.height - 1)
        };
        let x0i = clamp_x(x0);
        let x1i = clamp_x(x0 + 1.0);
        let y0i = clamp_y(y0);
        let y1i = clamp_y(y0 + 1.0);
        let p00 = self.data[y0i * self.width + x0i];
        let p10 = self.data[y0i * self.width + x1i];
        let p01 = self.data[y1i * self.width + x0i];
        let p11 = self.data[y1i * self.width + x1i];
        let mut out = [0.0_f64; 3];
        for channel in 0..3 {
            let top = p00[channel] as f64 * (1.0 - tx) + p10[channel] as f64 * tx;
            let bottom = p01[channel] as f64 * (1.0 - tx) + p11[channel] as f64 * tx;
            out[channel] = (top * (1.0 - ty) + bottom * ty) / 255.0;
        }
        out
    }
}

impl Material {
    /// 把 RGB 0…1 转成 0…255(定点舍入 ⇒ 确定性)。
    pub fn to_u8(rgb: [f64; 3]) -> [u8; 3] {
        [
            (rgb[0].clamp(0.0, 1.0) * 255.0).round() as u8,
            (rgb[1].clamp(0.0, 1.0) * 255.0).round() as u8,
            (rgb[2].clamp(0.0, 1.0) * 255.0).round() as u8,
        ]
    }
}

/// **盒投影的 UV 约定**(见文件头表格)。
///
/// `normal` 是像素所在面的法线(世界坐标);`p` 是像素的世界坐标。
pub fn box_uv(p: [f64; 3], normal: [f64; 3], uv_scale: [f64; 2]) -> [f64; 2] {
    let ax = normal[0].abs();
    let ay = normal[1].abs();
    let az = normal[2].abs();
    // 平局按 x > y > z 的优先级判(写死 ⇒ 可复现)。
    let (u, v) = if ax >= ay && ax >= az {
        (p[1], p[2])
    } else if ay >= az {
        (p[0], p[2])
    } else {
        (p[0], p[1])
    };
    [u * uv_scale[0], v * uv_scale[1]]
}

/// 两个颜色按 16 位定点系数混合(`t` = 0 ⇒ `a`;`t` = 65535 ⇒ `b`)。
pub fn mix(a: [u8; 3], b: [u8; 3], t: i64) -> [u8; 3] {
    let t = t.clamp(0, MIX);
    let mut out = [0u8; 3];
    for index in 0..3 {
        let base = a[index] as i64;
        let delta = b[index] as i64 - base;
        let value = base + delta * t / MIX;
        out[index] = value.clamp(0, 255) as u8;
    }
    out
}

/// **采样**:给一个世界坐标与所在面的法线 ⇒ 该点的颜色。
///
/// * `None` ⇒ 返回 `color_a`(等价于纯色);
/// * 其它 ⇒ 按纹理种类在 `color_a` / `color_b` 之间取值(渐变是两者之间的连续插值)。
///
/// ★ **纹理只影响颜色**:调用方拿到的颜色再送去着色(`shade_pixel`)⇒ 深度与掩码不受影响。
/// 每格的**特征数**(高频成分的密度)⇒ 用来算"细节淡出"。
pub fn feature_density(texture: Texture) -> f64 {
    match texture {
        Texture::Brushed => 40.0,
        Texture::Wood => 8.0,
        Texture::Hex => 1.0,
        Texture::Perforated => 1.0,
        _ => 1.0,
    }
}

/// 采样程序化图案。
///
/// ★ `fade` = **细节淡出系数**(0 = 图案完整 · 1 = 高频成分完全淡出 ⇒ 退化成均色)。
///   动机:程序化图案是**解析式**的(没有 mip)⇒ 当"一个特征小于一个像素"时
///   必然**闪烁/摩尔纹**⇒ 按像素足迹把高频成分淡出(与贴图的 mip 同一目的)。
pub fn sample_faded(material: &Material, p: [f64; 3], normal: [f64; 3], fade: f64) -> [u8; 3] {
    let mut raw = sample_raw(material, p, normal);
    if fade <= 0.0 {
        return raw;
    }
    // ★ 淡出 ⇒ 往"两种基色的平均"靠。
    let average = [
        ((material.color_a[0] as f64 + material.color_b[0] as f64) / 2.0).round() as u8,
        ((material.color_a[1] as f64 + material.color_b[1] as f64) / 2.0).round() as u8,
        ((material.color_a[2] as f64 + material.color_b[2] as f64) / 2.0).round() as u8,
    ];
    for channel in 0..3 {
        let value = raw[channel] as f64 * (1.0 - fade) + average[channel] as f64 * fade;
        raw[channel] = value.round().clamp(0.0, 255.0) as u8;
    }
    raw
}

/// 采样程序化图案(不淡出)。
pub fn sample(material: &Material, p: [f64; 3], normal: [f64; 3]) -> [u8; 3] {
    sample_raw(material, p, normal)
}

fn sample_raw(material: &Material, p: [f64; 3], normal: [f64; 3]) -> [u8; 3] {
    if !material.texture.is_active() {
        return material.color_a;
    }
    let uv = box_uv(p, normal, material.uv_scale);
    // 定点化(坐标放大 10⁶ 倍后取整 ⇒ 图案边界可复现)。
    let u = (uv[0] * FIX).round() as i64;
    let v = (uv[1] * FIX).round() as i64;
    match material.texture {
        Texture::None => material.color_a,
        Texture::Checker => {
            let parity = cell(u) + cell(v);
            if parity.rem_euclid(2) == 0 {
                material.color_a
            } else {
                material.color_b
            }
        }
        Texture::Stripe => {
            if cell(u).rem_euclid(2) == 0 {
                material.color_a
            } else {
                material.color_b
            }
        }
        Texture::Gradient => {
            // frac(v) ∈ [0,1) ⇒ 16 位定点混合系数。
            let t = v.rem_euclid(FIX as i64) * MIX / FIX as i64;
            mix(material.color_a, material.color_b, t)
        }
        Texture::Rings => {
            // r = √(u² + v²)(定点:i128 平方和 ⇒ 不溢出)。
            let r2 = (u as i128) * (u as i128) + (v as i128) * (v as i128);
            let r = integer_sqrt(r2) as i64;
            if cell(r).rem_euclid(2) == 0 {
                material.color_a
            } else {
                material.color_b
            }
        }
        // ★ 以下四种是**物理尺度的表面**(2026-11-20 新增):坐标取 **uv(格)**,
        //   图案定义为"**每格**几个特征" ⇒ `uv_scale`(每米多少格)决定实际密度。
        //   全部用**整数**算 ⇒ 逐位可复现(与前四种同一纪律)。
        Texture::Brushed => {
            // 拉丝金属:细密的平行划痕(沿 u 方向延伸 ⇒ 沿 v 方向周期)
            //   + 沿 u 的低频亮度起伏(整片面的明暗)。
            //   特征密度:**每格 40 道划痕** + 每格 2 个起伏周期。
            let fine = triangle(v, FIXI / 40);
            let slow = triangle(u, FIXI / 2);
            // 细纹占 3/4、缓变占 1/4 ⇒ 整体亮度在两端之间,细纹是主要纹理。
            let t = (fine * 3 / 4 + slow * 1 / 4).clamp(0, FIXI);
            mix(material.color_a, material.color_b, t * MIX / FIXI)
        }
        Texture::Wood => {
            // 木纹:沿 u 的**年轮条带**(每格 6 道)+ 条带随 v 的**摆动**(扰动)
            //   + 一层低频色斑。摆动量 = v 方向三角波 ⇒ 条带看起来是"弯的"。
                // 摆动量换算成**整数个条带**(−3 … +3)⇒ 沿 u 走满一个条带周期时
                //   相位能回到原处(条带边界整齐,不会被切歪)。
                let warp_bands = (triangle(v, FIXI / 4) - FIXI / 2) * 8 / FIXI;
                let shifted = u + warp_bands * (FIXI / 8);
            let band = triangle(shifted, FIXI / 8);
            let blotch = triangle(v, FIXI / 2);
            let t = (band * 3 / 4 + blotch * 1 / 4).clamp(0, FIXI);
            mix(material.color_a, material.color_b, t * MIX / FIXI)
        }
        Texture::Hex => {
            // 六角蜂窝:**格线暗、格内亮**(冲孔铝型材 / 蜂窝板的样子)。
            //   局部坐标按六角格的标准算法取(两套候选里取离格心近的),
            //   再算"到格边的距离" ⇒ 越靠近格边越暗。
            let local = hex_local(u, v);
            let dist = hex_edge_distance(local.0, local.1);
            // dist:0(格边) … FIX/2(格心)⇒ 亮度随离边距离上升。
            let t = (dist * 2).clamp(0, FIXI);
            mix(material.color_a, material.color_b, t * MIX / FIXI)
        }
        Texture::Perforated => {
            // 冲孔板:**每格一个圆孔**(孔心在格中心)⇒ 孔内暗、孔外平。
            let cu = u.rem_euclid(FIXI) - FIXI / 2;
            let cv = v.rem_euclid(FIXI) - FIXI / 2;
            let d2 = (cu as i128) * (cu as i128) + (cv as i128) * (cv as i128);
            let r = FIXI * 32 / 100; // 孔半径 = 0.32 格
            let r2 = (r as i128) * (r as i128);
            // 边缘做一小段过渡(0.8r 以内全暗,0.8r…1.0r 渐变)⇒ 孔不是硬切。
                let inner = (r as i128) * 80 / 100; // 过渡带起点 = 0.8r
            let inner2 = inner * inner;
            let t = if d2 <= inner2 {
                0
            } else if d2 <= r2 {
                // 过渡带:线性从 0 到 FIX。
                ((d2 - inner2) * FIX as i128 / (r2 - inner2)) as i64
            } else {
                FIXI
            };
            mix(material.color_a, material.color_b, t * MIX / FIXI)
        }
    }
}

/// **三角波**:整数坐标 ⇒ `0 … period … 0` 的折返(整数 ⇒ 逐位可复现)。
///
/// 用途:代替正弦做"条纹 / 年轮 / 亮度起伏" —— 形状略"硬",但**确定性**与**速度**都比正弦好。
fn triangle(value: i64, period: i64) -> i64 {
    if period <= 0 {
        return 0;
    }
    let r = value.rem_euclid(period);
    // 归一化到 **0 … FIXI**(便于直接当"混合系数"用)。
    let half = if r * 2 < period { r * 2 } else { (period - r) * 2 };
    half * FIXI / period
}

/// **六角格的局部坐标**:返回该点到所在六角格中心的偏移(定点)。
///
/// 算法(标准做法):用两套候选偏移取"离格心更近"的那一套 ⇒ 六角 tiling 的格心坐标。
fn hex_local(u: i64, v: i64) -> (i64, i64) {
    // 六角格的两套基矢量(定点):s = (√3, 1) 的形式。
    let sx = (FIXI as f64 * 0.866_025_4).round() as i64;
    let sy = FIXI / 2;
    let hx = sx / 2;
    let hy = sy / 2;
    let au = u.rem_euclid(sx) - hx;
    let av = v.rem_euclid(sy) - hy;
    let bu = (u - hx).rem_euclid(sx) - hx;
    let bv = (v - hy).rem_euclid(sy) - hy;
    let da = (au as i128) * (au as i128) + (av as i128) * (av as i128);
    let db = (bu as i128) * (bu as i128) + (bv as i128) * (bv as i128);
    if da <= db {
        (au, av)
    } else {
        (bu, bv)
    }
}

/// **到六角格边的距离**:0(在格边) … FIX/2(在格心)。
fn hex_edge_distance(x: i64, y: i64) -> i64 {
    // 归一化方向 n = (1, √3)/2 = (0.5, 0.866)。
    let nx = FIXI / 2;
    let ny = (FIXI as f64 * 0.866_025_4).round() as i64;
    let ax = x.abs();
    let ay = y.abs();
    // dot(|p|, n) 与 |p.x| 取大者 = 到格边的距离(六角 tiling 的标准距离函数)。
    let dot = (ax as i128 * nx as i128 + ay as i128 * ny as i128) / FIX as i128;
    let by_x = ax as i128;
    let dist = if dot > by_x { dot } else { by_x };
    let limit = FIXI / 2;
    (limit - dist as i64).clamp(0, limit)
}

/// 定点坐标 ⇒ 格号(1 格 = 1 个定点单位 `FIX`;负数按向下取整 ⇒ 可复现)。
fn cell(value: i64) -> i64 {
    value.div_euclid(FIX as i64)
}

/// 整数平方根(牛顿法;纯整数 ⇒ 确定性)。
fn integer_sqrt(value: i128) -> i128 {
    if value <= 0 {
        return 0;
    }
    let mut guess = 1i128 << ((128 - value.leading_zeros()) / 2 + 1);
    loop {
        let next = (guess + value / guess) / 2;
        if next >= guess {
            return guess;
        }
        guess = next;
    }
}

/// 自检(独立二进制 `cprime_tex --selftest`):图案判定与混合的定点口径。
fn selftest() -> i64 {
    let mut failures = 0i64;
    let material = Material {
        part_id: "t".to_string(),
        texture: Texture::Checker,
        uv_scale: [1.0, 1.0],
        color_a: [0, 0, 0],
        color_b: [255, 255, 255],
        source_id: "procedural".to_string(),
        source_version: "1.0".to_string(),
        metallic: 0.0,
            roughness: 0.5,
            note: String::new(),
        residual: None,
        color_source: "material".to_string(),
        emission: None,
        // ★ **G4 的材质族参数**:自检材质不带新特性(全关)。
        fx: crate::shade::MaterialFx::default(),
    };
    // 棋盘格:同一格里同色,跨格换色(uv_scale = 1 ⇒ 一格 = 1 米)。
    let a = sample(&material, [0.1, 0.1, 0.0], [0.0, 0.0, 1.0]);
    let b = sample(&material, [0.9, 0.9, 0.0], [0.0, 0.0, 1.0]);
    let c = sample(&material, [1.1, 0.1, 0.0], [0.0, 0.0, 1.0]);
    if a != b || a == c {
        eprintln!("✘ 棋盘格判定不对:{a:?} {b:?} {c:?}");
        failures += 1;
    }
    // 渐变:格内线性插值(frac(v))⇒ 同一个 v 的小数部分不同 ⇒ 颜色不同。
    let mut gradient = material.clone();
    gradient.texture = Texture::Gradient;
    let g0 = sample(&gradient, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0]);
    let g1 = sample(&gradient, [0.0, 0.5, 0.0], [0.0, 0.0, 1.0]);
    if g0 == g1 || g0 == gradient.color_b {
        eprintln!("✘ 渐变判定不对:{g0:?} {g1:?}");
        failures += 1;
    }
    // 同心圆:半径跨过整数环 ⇒ 换色。
    let mut rings = material.clone();
    rings.texture = Texture::Rings;
    let r0 = sample(&rings, [0.1, 0.0, 0.0], [0.0, 0.0, 1.0]);
    let r1 = sample(&rings, [1.4, 0.0, 0.0], [0.0, 0.0, 1.0]);
    if r0 == r1 {
        eprintln!("✘ 同心圆判定不对:{r0:?} {r1:?}");
        failures += 1;
    }
    // ★ 拉丝金属:同相位点同色 + 沿 v 的周期结构(每格 40 道 ⇒ 周期 = FIX/40)。
    let mut brushed = material.clone();
    brushed.texture = Texture::Brushed;
    // 划痕周期 = 1/40 格 ⇒ 走满一个周期颜色应回到同相位。
    let b0 = sample(&brushed, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0]);
    let b1 = sample(&brushed, [0.0, 1.0 / 40.0, 0.0], [0.0, 0.0, 1.0]);
    let b2 = sample(&brushed, [0.0, 0.5 / 40.0, 0.0], [0.0, 0.0, 1.0]);
    if b0 != b1 {
        eprintln!("✘ 拉丝金属:走满一个划痕周期颜色应相同:{b0:?} {b1:?}");
        failures += 1;
    }
    if b0 == b2 {
        eprintln!("✘ 拉丝金属:半个划痕周期处颜色应不同:{b0:?} {b2:?}");
        failures += 1;
    }
    // ★ 木纹:方向性 —— 沿纹方向(每格 6 道)变化慢、垂直方向变化快。
    let mut wood = material.clone();
    wood.texture = Texture::Wood;
    // 年轮条带每格 8 道 ⇒ 沿 u 走满一个条带周期(1/8 格)颜色回到同相位。
    let w_along = sample(&wood, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0]);
    let w_along2 = sample(&wood, [1.0 / 8.0, 0.0, 0.0], [0.0, 0.0, 1.0]);
    // 垂直方向(v):摆动项 ⇒ 小步就换相位。
    let w_across = sample(&wood, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0]);
    let w_across2 = sample(&wood, [0.0, 1.0 / 60.0, 0.0], [0.0, 0.0, 1.0]);
    if w_along != w_along2 {
        eprintln!("✘ 木纹:沿纹走满一个条带周期颜色应相同:{w_along:?} {w_along2:?}");
        failures += 1;
    }
    if w_across == w_across2 {
        eprintln!("✘ 木纹:垂直纹理方向该变色:{w_across:?} {w_across2:?}");
        failures += 1;
    }
    // ★ 六角蜂窝:格心比格线亮。
    let mut hex = material.clone();
    hex.texture = Texture::Hex;
    let h_center = hex_edge_distance(hex_local(0, 0).0, hex_local(0, 0).1);
    let h_edge = hex_edge_distance(hex_local(FIXI / 2, 0).0, hex_local(FIXI / 2, 0).1);
    if h_center <= h_edge {
        eprintln!("✘ 六角蜂窝:格心到边距离应大于格线:{h_center} {h_edge}");
        failures += 1;
    }
    // ★ 冲孔板:孔心暗、孔外亮(孔半径 0.32 格 ⇒ 孔心 d2 = 0、孔外 d2 大)。
    let mut perf = material.clone();
    perf.texture = Texture::Perforated;
    // 孔心在**格中心**(uv = 0.5 格)⇒ 孔心暗;格角(uv = 0)⇒ 孔外亮。
    let p_hole = sample(&perf, [0.5, 0.5, 0.0], [0.0, 0.0, 1.0]);
    let p_solid = sample(&perf, [0.0, 0.0, 0.0], [0.0, 0.0, 1.0]);
    if p_hole != perf.color_a {
        eprintln!("✘ 冲孔板:孔心应取 color_a:{p_hole:?} {:?}", perf.color_a);
        failures += 1;
    }
    if p_solid != perf.color_b {
        eprintln!("✘ 冲孔板:孔外应取 color_b:{p_solid:?} {:?}", perf.color_b);
        failures += 1;
    }
    // 盒投影:法线主轴决定取哪两个坐标。
    let uv_x = box_uv([1.0, 2.0, 3.0], [1.0, 0.0, 0.0], [1.0, 1.0]);
    let uv_z = box_uv([1.0, 2.0, 3.0], [0.0, 0.0, 1.0], [1.0, 1.0]);
    if uv_x != [2.0, 3.0] || uv_z != [1.0, 2.0] {
        eprintln!("✘ 盒投影约定不对:{uv_x:?} {uv_z:?}");
        failures += 1;
    }
    // 混合:端点必须精确。
    let mixed = mix([10, 20, 30], [110, 120, 130], 0);
    let mixed_full = mix([10, 20, 30], [110, 120, 130], MIX);
    if mixed != [10, 20, 30] || mixed_full != [110, 120, 130] {
        eprintln!("✘ 定点混合不对:{mixed:?} {mixed_full:?}");
        failures += 1;
    }
    // 整数平方根。
    if integer_sqrt(0) != 0 || integer_sqrt(1) != 1 || integer_sqrt(144) != 12 {
        eprintln!("✘ 整数平方根不对");
        failures += 1;
    }
    if failures == 0 {
        println!("cprime_tex 自检:全部通过");
    } else {
        println!("cprime_tex 自检:{failures} 条不通过");
    }
    failures
}

#[cfg(test)]
mod mip_tests {
    use super::*;

    /// mip 金字塔:层数、尺寸、以及"平均后细节变少"。
    #[test]
    fn mip_pyramid_has_expected_levels() {
        let width = 16usize;
        let height = 16usize;
        let mut data = vec![[128u8; 3]; width * height];
        // 左半黑、右半白 ⇒ 平均后是灰 ⇒ 可以查"滤波确实发生了"。
        for y in 0..height {
            for x in 0..width {
                let value = if x < width / 2 { 0u8 } else { 255u8 };
                data[y * width + x] = [value; 3];
            }
        }
        let texture = DetailTexture::with_channels(width, height, data, None, None).unwrap();
        // 16 ⇒ 8 ⇒ 4 ⇒ 2 ⇒ 1 ⇒ 共 4 层。
        assert_eq!(texture.max_lod(), 4);
        assert_eq!(texture.levels[0].width, 8);
        assert_eq!(texture.levels[3].width, 1);
        // 最细的一层(第 4 层 = 1×1)应当是灰(平均过)。
        assert!((texture.levels[3].data[0][0] as i32 - 127).abs() <= 2);
    }

    /// LOD 为 0 时与直接采样一致(没有 mip 时行为不变)。
    #[test]
    fn level_zero_matches_direct_sampling() {
        let width = 4usize;
        let height = 4usize;
        let data: Vec<[u8; 3]> = (0..width * height)
            .map(|index| [(index * 7 % 256) as u8, 100, 200])
            .collect();
        let texture = DetailTexture::with_channels(width, height, data, None, None).unwrap();
        let direct = texture.sample(0.3, 0.7);
        let leveled = texture.sample_level(0.3, 0.7, 0);
        for channel in 0..3 {
            assert!((direct[channel] - leveled[channel]).abs() < 1e-12);
        }
    }

    /// ★ **金属度通道**(金属/粗糙工作流第四通道):采样、mip、中性值、长度校验。
    #[test]
    fn metallic_channel_samples_and_mips() {
        let width = 8usize;
        let height = 8usize;
        // 值 = 索引(0…63)⇒ 可核对插值;128 = 中性这条用单独的均匀图查。
        let data = vec![[128u8; 3]; width * height];
        let grid: Vec<u8> = (0..width * height).map(|i| (i * 4 % 256) as u8).collect();
        let texture = DetailTexture::with_channels(width, height, data, None, None)
            .unwrap()
            .with_metallic(Some(grid.clone()))
            .unwrap();
        // 直接采样:格点值 = 索引*4/255(取 (0,0) 纹素 = 0)。
        let v00 = texture.sample_metallic(0.0, 0.0).unwrap();
        assert!(v00.abs() < 1e-9, "格点 (0,0) 应为 0,实际 {v00}");
        // LOD 0 = 直接采样。
        let leveled = texture.sample_level_metallic(0.0, 0.0, 0).unwrap();
        assert!((leveled - v00).abs() < 1e-12);
        // mip:第 1 层 4×4;首纹素 = 8×8 上 2×2 块 (0,4,32,36) 的平均(带 +2 舍入)= 18。
        let level = &texture.levels[0];
        assert_eq!(level.width, 4);
        assert_eq!(level.metallic.as_ref().unwrap()[0], 18, "2×2 块平均(带舍入)应为 18");
        // 4×4 的 2×2 块 (18,26,82,90) ⇒ 第 2 层首纹素 = (216+2)/4 = 54。
        assert_eq!(texture.levels[1].metallic.as_ref().unwrap()[0], 54);
        // 角点采样因 clamp 收敛到单纹素 ⇒ 逐位等于该纹素。
        let m1 = texture.sample_level_metallic(0.0, 0.0, 1).unwrap();
        assert!(
            (m1 - texture.levels[1].metallic.as_ref().unwrap()[0] as f64 / 255.0).abs() < 1e-12,
            "角点采样应等于该纹素,实际 {m1}"
        );
        // 中性:均匀 128 的图 ⇒ 采样 ≈ 0.5。
        let neutral = DetailTexture::with_channels(width, height, vec![[128u8; 3]; width * height], None, None)
            .unwrap()
            .with_metallic(Some(vec![128u8; width * height]))
            .unwrap();
        let mid = neutral.sample_metallic(0.3, 0.3).unwrap();
        assert!((mid - 128.0 / 255.0).abs() < 1e-9, "128 应是中性 0.5,实际 {mid}");
        // 长度不对 ⇒ 明确报错(不许静默)。
        let bad = DetailTexture::with_channels(width, height, vec![[128u8; 3]; width * height], None, None)
            .unwrap()
            .with_metallic(Some(vec![0u8; 3]));
        assert!(bad.is_err(), "长度不匹配的金属度图必须报错");
    }

    /// ★ **height 通道**(G3):挂载 · 采样 · mip · 长度校验。
    #[test]
    fn height_channel_samples_and_mips() {
        let width = 8usize;
        let height = 8usize;
        let data = vec![[128u8; 3]; width * height];
        // 高度图 = 沿 v 的斜坡(第 y 行 = y×32)⇒ 可逐点核对。
        let grid: Vec<u8> = (0..width * height)
            .map(|i| ((i / width) * 32) as u8)
            .collect();
        let texture = DetailTexture::with_channels(width, height, data, None, None)
            .unwrap()
            .with_height(Some(grid.clone()))
            .unwrap();
        assert!(texture.has_height(), "挂了 height 通道就要认出来");
        // 采样:v = 0 ⇒ 第 0 行(高度 0);v = 0.5 ⇒ 第 3/4 行之间(3.5×32/255)。
        //   ★ 采样器按 mod 1 **环绕**(u/v 都绕)⇒ v = 1 与 v = 0 等价(不是 1)。
        let low = texture.sample_height(0.5, 0.0).unwrap();
        let mid = texture.sample_height(0.5, 0.5).unwrap();
        assert!(low < 0.01, "v=0 处高度应接近 0,实际 {low}");
        assert!(
            (mid - 3.5 * 32.0 / 255.0).abs() < 0.01,
            "v=0.5 处高度应 ≈ 3.5×32/255,实际 {mid}"
        );
        // mip:height 通道也进金字塔(否则远处的位移会闪)。
        assert!(texture.levels[0].height_map.is_some(), "mip 层里也该有 height");
        // 长度不对 ⇒ 明确报错。
        let bad = DetailTexture::with_channels(width, height, vec![[128u8; 3]; width * height], None, None)
            .unwrap()
            .with_height(Some(vec![0u8; 3]));
        assert!(bad.is_err(), "长度不匹配的 height 图必须报错");
    }

    /// ★ **足迹**(G3):长轴/短轴/方向 —— 用**已知的雅可比**核对。
    #[test]
    fn footprint_from_known_jacobian() {
        // 屏幕一个像素在纹素空间里走 (2, 0) 与 (0, 1) ⇒ 长轴 2、短轴 1、方向 = U 轴。
        let footprint = Footprint::from_derivatives(2.0 / 8.0, 0.0, 0.0, 1.0 / 8.0, 8, 8);
        assert!((footprint.major - 2.0).abs() < 1.0e-9, "长轴应 = 2,实际 {}", footprint.major);
        assert!((footprint.minor - 1.0).abs() < 1.0e-9, "短轴应 = 1,实际 {}", footprint.minor);
        assert!((footprint.ratio() - 2.0).abs() < 1.0e-9);
        assert!((footprint.direction[0].abs() - 1.0).abs() < 1.0e-9, "长轴方向应是 U 轴");
        // 各向同性:长轴 = 短轴。
        let iso = Footprint::from_derivatives(1.0 / 8.0, 0.0, 0.0, 1.0 / 8.0, 8, 8);
        assert!((iso.major - 1.0).abs() < 1.0e-9);
        assert!((iso.minor - 1.0).abs() < 1.0e-9);
    }

    /// ★ **各向异性抽样**:多抽样点沿长轴铺开 ⇒ 结果落在两个端点之间(不是随机)。
    #[test]
    fn anisotropic_taps_average_along_major_axis() {
        let width = 16usize;
        let height = 16usize;
        // 一张"横向渐变"的图(沿 u 线性)⇒ 沿长轴抽样会得到平均值。
        let data: Vec<[u8; 3]> = (0..width * height)
            .map(|i| [(i % width) as u8 * 16, 128, 128])
            .collect();
        let texture = DetailTexture::with_channels(width, height, data, None, None).unwrap();
        // 足迹:长轴沿 u(16 纹素)、短轴 1 纹素。
        let footprint = Footprint::from_derivatives(1.0, 0.0, 0.0, 1.0 / 16.0, width, height);
        let aniso = texture.sample_footprint(0.5, 0.5, &footprint, 8);
        let bilinear = texture.sample_footprint(0.5, 0.5, &footprint, 1);
        // 各向异性版本的 R 通道应低于单次采样(沿长轴平均掉了细节)但不为零。
        assert!(
            aniso.albedo[0] < bilinear.albedo[0] + 1.0e-9,
            "各向异性抽样应沿长轴平均(不是单点)"
        );
        assert!(aniso.albedo[0] >= 0.0);
    }
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.iter().any(|a| a == "--selftest") {
        let failures = selftest();
        return std::process::ExitCode::from(if failures == 0 { 0 } else { 1 });
    }
    println!(
        "cprime_tex:程序化纹理模块(纯函数)。纹理种类:none / checker / stripe / gradient / rings / brushed / wood / hex / perforated。\n\
         用法:cprime_tex --selftest(跑自检)"
    );
    std::process::ExitCode::from(0)
}
