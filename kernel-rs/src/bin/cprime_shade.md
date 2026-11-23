# 接入说明 —— 把 `cprime_shade` 的旋钮接进 `cprime_raster`

> **本文件是"接入说明"**,不是一个要跑的程序。
> 目的:`cprime_raster.rs` 同时有另一条线在改(动态几何)⇒ **本文只描述"插哪几行、调用什么"**,
> 由合并方动手,避免两边同时改同一个文件。
>
> 依据:SP-54(真实度旋钮是纯观测侧:只改观测,不改任何物理结论;旋钮组合必须进帧的出处)·
> W-8(场景)· B-6(更真的渲染 ≠ 更真的物理)· ADR-0047(存储分层)· ADR-0048(帧长与变长帧的定位)。

---

## 0. 交了什么

| 文件 | 是什么 |
|---|---|
| `kernel-rs/src/bin/cprime_shade.rs` | **纯函数模块**(Lambert · 2×2 SSAA · 掩码归约)+ 一个自带演示/自检的独立二进制入口 |
| `kernel-rs/src/bin/cprime_shade.md` | 本文(接入说明 + 实际接线记录) |

> ★ **已接线**:动态几何那条线收工后,本模块按本文 §2 接进了 `cprime_raster.rs`
> (见 §7 的落地记录)。本文的 §2 仍是"照着做"的原始说明,§7 是实际结果。

---

## 1. 模块接口(全部纯函数 · 零 IO · 零第三方依赖)

```rust
pub enum Shading { Flat, Lambert }              // "flat" / "lambert"
pub enum MaskRule { NearestDepth, Mode }         // SSAA 下掩码的归约规则
pub struct ShadeParams {
    pub shading: Shading,
    pub ambient: f64,          // 环境光项(缺省 0.25)
    pub light_dir: [f64; 3],   // 光向(世界坐标;用到之前单位化)
    pub ssaa: u32,             // 1 = 不抗锯齿;2 = 2×2 SSAA
    pub mask_rule: MaskRule,
}
impl ShadeParams { pub fn flat_default() -> Self; pub fn lambert(ambient, light_dir) -> Self; }

pub fn knob_pairs(params: &ShadeParams) -> Vec<(String, String)>;  // 旋钮组合 ⇒ 键值对(出处用)
pub fn knob_summary(params: &ShadeParams) -> String;

pub fn triangle_normal(a: [f64;3], b: [f64;3], c: [f64;3]) -> [f64;3];  // 右手系;退化 ⇒ 零向量
pub fn normalize(v: [f64;3]) -> [f64;3];
pub fn lambert_intensity(normal: [f64;3], light_dir: [f64;3], ambient: f64) -> f64;
pub fn shade_pixel(base: [u8;3], normal: [f64;3], params: &ShadeParams) -> [u8;3];

pub struct Sample { pub id: u16, pub depth: f64, pub rgb: [u8;3], pub normal: [f64;3] }
pub fn mask_by_nearest_depth(samples: &[Sample]) -> u16;   // 深度最近的那件
pub fn mask_by_mode(samples: &[Sample]) -> u16;            // 众数(平局 ⇒ 深度最小者的 id;再平局 ⇒ 较小 id)
pub fn reduce_mask(samples: &[Sample], rule: MaskRule) -> u16;
pub fn average_rgb(samples: &[Sample]) -> [u8;3];          // 定点求和 + 定点舍入
```

---

## 2. 接入(五处,每处都是小改动)

### 2.1 引入模块(`cprime_raster.rs` 顶部,其它 `use` 之后)

```rust
#[path = "cprime_shade.rs"]
mod cprime_shade;
use cprime_shade::{MaskRule, ShadeParams, Shading};
```

> ⚠ `cprime_shade.rs` 里的 `fn main` 会变成模块里的一个**未用函数**(一条 `dead_code` 警告)——
> 它同时还是一个独立二进制(`cprime_shade --demo` / `--selftest`)。若不想留这条警告,
> 把该文件末尾的 `fn main` 段删掉即可(纯函数段不受影响)。

### 2.2 CLI 加四个旋钮(缺省 ⇒ 旧行为)

| 参数 | 缺省 | 语义 |
|---|---|---|
| `--shading <flat\|lambert>` | `flat` | 着色方式 |
| `--ambient <f>` | `0.25` | Lambert 的环境光项 |
| `--light-dir <x,y,z>` | `0.4,-0.6,0.7` | 光向(**世界坐标**,指向光源) |
| `--ssaa <1\|2>` | `1` | 抗锯齿子采样数 |

解析后组装:

```rust
let params = ShadeParams {
    shading: match shading_arg.as_str() { "flat" => Shading::Flat, "lambert" => Shading::Lambert,
                                          other => { eprintln!("用法错:--shading 不认识:{other}"); return ExitCode::from(2); } },
    ambient: ambient_arg,
    light_dir: light_arg,
    ssaa: ssaa_arg,
    mask_rule: MaskRule::NearestDepth,   // 缺省:深度最近(见 §4)
};
```

### 2.3 `render_frame` 里上色(法线在**世界坐标**算)

现状(`render_frame` 内):每个 part 一个 `color`,逐三角形调 `rasterize_triangle(&mut fb, vertices, color, part_index)`。

改法(**只加三行**,不动物理、不动几何):

```rust
for triangle in part.triangles() {
    // ↓ 新增:三角形在世界坐标下的法线(光照方向也在世界坐标 ⇒ 两者同系)
    let normal = cprime_shade::triangle_normal(triangle[0], triangle[1], triangle[2]);
    let camera_space: Vec<[f64; 3]> = triangle.iter().map(|p| basis.to_camera(*p)).collect();
    ...
    // ↓ 改这一行:单色时 shade_pixel 原样返回基色 ⇒ 旧行为逐字节不变
    let shaded = cprime_shade::shade_pixel(color, normal, &params);
    rasterize_triangle(&mut fb, vertices, shaded, part_index);
}
```

> ★ **法线为什么在世界坐标算**:`--light-dir` 是世界坐标的方向;若在相机坐标算法线,
> 光向就得跟着相机转 ⇒ 旋钮含义会随相机变 ⇒ 不可查。
> ★ 本档是**逐面(flat)法线** ⇒ 同一个面内部亮度均匀;平滑法线(顶点法线)属于下一档。

### 2.4 SSAA 2:先渲到 2× 分辨率,再逐像素归约

**不要**在现有扫描填充里加"边缘特殊处理"。做法:

```rust
// 渲染:SSAA 2 ⇒ 先渲到 2× 尺寸(投影本身与分辨率无关 ⇒ focal_px/cx/cy 会自动跟着变)
let (sw, sh) = if params.ssaa >= 2 { (width * 2, height * 2) } else { (width, height) };
let big = render_frame(parts, camera, basis, sw, sh);   // 现有函数,不用改它的内部

// 归约:每个输出像素取 2×2 个子样本
let mut rgb = vec![0u8; width * height * 3];
let mut mask = vec![0u16; width * height];
for y in 0..height {
    for x in 0..width {
        let mut samples = Vec::with_capacity(4);
        for dy in 0..2 { for dx in 0..2 {
            let idx = (y * 2 + dy) * sw + (x * 2 + dx);
            let off = idx * 3;
            samples.push(cprime_shade::Sample {
                id: big.mask[idx],
                depth: big.depth[idx] as f64 / DEPTH_SCALE,   // 定点深度 ⇒ 定点整数
                rgb: [big.rgb[off], big.rgb[off + 1], big.rgb[off + 2]],
                normal: [0.0, 0.0, 0.0],
            });
        }}
        let averaged = cprime_shade::average_rgb(&samples);      // 颜色:求平均
        let id = cprime_shade::reduce_mask(&samples, params.mask_rule); // 掩码:按规则归约
        let out = y * width + x;
        mask[out] = id;
        rgb[out * 3..out * 3 + 3].copy_from_slice(&averaged);
    }
}
```

> ⚠ **`ssaa = 1` 时不要走这段**:直接用 `render_frame(..., width, height)` 的结果 ⇒ 旧行为逐字节不变。
> ⚠ 帧体的**长度不变**(仍是 `width × height × channels × bytes_per_channel`)⇒ 与 ADR-0048 无关,
> 混分辨率仍然是常态;SSAA 只影响**采样密度**,不改变帧的尺寸。

### 2.5 旋钮组合进出处(manifest 的 `provenance`)

`provenance` 那个 `jobj!` 里**只增字段**:

```rust
// ↓ 新增(SP-54):旋钮组合必须可查
"shading"    => Json::from_str(params.shading.as_str()),
"ambient"    => json_f64(params.ambient),
"light_dir"  => json_vec3(cprime_shade::normalize(params.light_dir)),
"ssaa"       => Json::from_i64(params.ssaa as i64),
"mask_rule"  => Json::from_str(params.mask_rule.as_str()),
```

> **旧行为逐字节不变的两种口径**(请选一种并写进 PR 说明):
> * **A(推荐)**:上面五个字段**只在旋钮组合不是缺省时**才写 ⇒ 不带参数跑 ⇒ 产物(帧体 + manifest)**逐字节不变**;
>   缺省组合由"字段不存在"表示。
> * **B**:五个字段**always 写** ⇒ 帧体逐字节不变,但 manifest 字节会变(出处变了)⇒
>   与"旧行为逐字节不变"冲突,只适合"允许产物格式前进一格"的场合。
>
> 无论哪种,**帧体在缺省旋钮下逐字节不变**。

---

## 3. 这一轮做到哪一档 · 为什么

**做到:Lambert + 2×2 SSAA**(旋钮顺序里排第 2、3 档)。

| 档 | 这一轮 | 理由 |
|---|---|---|
| 单色(现状) | 已有 | 只能反查、不能训练 |
| **Lambert** | ✅ 做 | 便宜(每像素一次点积),让**形状可读**(背光面更暗);**带环境光项**,否则背光面纯黑 ⇒ 既没法看,也会让"可辨性"变差(SP-47 的可辨性判据会受影响) |
| **2×2 SSAA** | ✅ 做 | 边缘不锯齿;顺带解决"掩码在边缘二值跳变"的问题(子样本归约后边缘像素的掩码更稳) |
| Blinn-Phong | ❌ 不做 | 需要高光项与视线向量;本轮目标是"形状可读",高光收益小、参数多(再加一个旋钮) |
| 纹理 | ❌ 不做 | 要材质与 UV;而 UV / 材质是**材质参数**,按 SP-41 应由**外部**(成员属性)声明 ⇒ 这一轮没有 UV 来源 |
| 阴影 | ❌ 不做 | 要**第二遍几何**(阴影图)与"光源是什么"的声明 ⇒ 超范围(且光源目前没有成员化) |
| PBR | ❌ 不做 | 依赖纹理 + 材质模型 |
| 景深 | ❌ 不做 | 依赖孔径/焦距的完整相机内参声明 + 逐样本深度 ⇒ 收益低于成本 |

⇒ 下一档的候选是 **Blinn-Phong**(纯着色侧,不动几何)⇒ 下一轮可做;
**纹理**要等"材质与 UV 怎么声明"有答案(材料外置,SP-41);**阴影**要等"光源是不是成员"有答案(相机已经是成员了,SP-43)。

---

## 4. 掩码在 SSAA 下的口径(取舍)

SSAA 让一个输出像素对应 2×2 个子样本 ⇒ **子样本可能命中不同的件**(边缘像素)⇒
"这个像素记哪个件"必须**定死且确定**。

| 规则 | 口径 | 优点 | 代价 |
|---|---|---|---|
| **`NearestDepth`(缺省)** | 取**深度最近**的那个子样本所属的件 | 与"这个像素看得见的是哪个件"一致;**反查**(SP-44)语义最稳 | 边缘像素的件 id 可能随视角抖(该像素正好在边缘上) |
| `Mode` | 取**出现次数最多**的件;平局 ⇒ 取其中深度最小者的 id;再平局 ⇒ 取较小 id | 边缘更"稳"(少数派被抹掉) | 细结构(细杆、细缝)可能被背景(0)吃掉 ⇒ **反查会丢件** ⇒ 不可当缺省 |

⇒ **缺省取 `NearestDepth`**;`Mode` 作为可选项(命令行 `--mask-rule`)。
两者都是**确定性**的(固定遍历序 + 明确的平局规则)⇒ 同参数逐字节相同。

> ★ 这条取舍是**观测侧**的:掩码只影响"反查得到哪一件",**不影响任何判定结论**(SP-54)。

---

## 5. 确定性

* 模块里所有求和都是**定点**(整数累加 + 定点舍入)⇒ 顺序固定 ⇒ 逐字节可复现;
* `triangle_normal` / `lambert_intensity` 是 `f64` 运算,但**同一输入必得同一结果**(同一二进制、同一遍历序);
* 着色只写**像素颜色**,不写状态、不写判定记录 ⇒ 换旋钮组合**不改变任何物理结论**(SP-54)。

---

## 6. 合并后的自证清单

1. 不带新参数跑一次 ⇒ 帧体与合并前的产物**逐字节相同**(manifest 按 §2.5 的口径 A 也相同);
2. `--shading flat` vs `--shading lambert` ⇒ 帧**不同**,且**背光的面更暗、正对光的面更亮**;
3. `--ssaa 1` vs `--ssaa 2` ⇒ 帧不同;边缘**梯度分位数下降**(边缘被摊到两个像素上)、**颜色种数上升**(边缘出现中间色);
4. 同参数跑两次 ⇒ 逐字节相同;
5. 换旋钮组合 ⇒ **判定记录逐字段相同**(旋钮只改观测;出处里能看到旋钮组合 ⇒ 可查、可归因);
6. `cargo test --release` ⇒ 32 + 6 = 38 全过。


---

## 7. 实际接线记录(已落地)

| 落点 | 文件:行(接线时) | 做了什么 |
|---|---|---|
| 引入模块 | `cprime_raster.rs` 顶部 | `#[path = "cprime_shade.rs"] #[allow(dead_code)] mod cprime_shade;` + `use cprime_shade::{MaskRule, ShadeParams, Shading};` |
| CLI | `main()` 的参数循环 | `--shading <flat\|lambert>`(缺省 flat)· `--ambient <f>`(缺省 0.25)· `--light-dir <x,y,z>`(缺省 0.4,-0.6,0.7)· `--ssaa <1\|2>`(缺省 1);取值不认识 ⇒ **退出码 2** |
| 上色 | `render_frame()` | 签名加 `params: &ShadeParams`;循环里用 `cprime_shade::triangle_normal(triangle[0], triangle[1], triangle[2])` 在**世界坐标**算法线(用平移后的坐标)⇒ `shade_pixel(color, normal, params)`;单色时原样返回基色 |
| 抗锯齿 | 新增 `render_frame_ssaa()` | 先渲 2× 再归约:`average_rgb` + `reduce_mask`;`ssaa == 1` 时**原路走** |
| 出处 | `provenance` 的构造处 | **口径 A**:只在组合不是缺省时写 `shading / ambient / light_dir / ssaa / mask_rule` ⇒ 缺省跑产物逐字节不变 |

**定点深度在归约里怎么处理**:帧缓冲里的深度是**定点整数**(相机空间 z × `DEPTH_SCALE`),
归约时换算回米(`depth as f64 / DEPTH_SCALE`)再交给模块比较 —— **大小关系不变**(越小越近)
⇒ 与模块"深度最近"的口径一致;背景像素的 `i64::MAX` 换算后是个大数 ⇒ 永远不会当选"最近"。

**掩码规则最终选哪个**:`MaskRule::NearestDepth`(深度最近)⇒ 与"这个像素看得见的是哪个件"一致,
反查(SP-44)语义最稳;`Mode` 作为备选(细结构可能被背景吃掉 ⇒ 不当缺省)。

**诊断用的额外出口**:`--dump-envelope <路径>` —— 把动态模式那次内核跑的**信封**(含判定记录)导出来,
用来核对"换旋钮不改判定结论"(SP-54);不影响产物。
