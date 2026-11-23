# 接入说明 —— 把 `cprime_light` 的光源与阴影接进 `cprime_raster`

> **本文件是"接入说明"**,不是一个要跑的程序。
> `cprime_raster.rs` 这一轮**有别的 agent 在改**(纹理那条线)⇒ **本文只描述"插哪几行、调用什么"**,
> 由合并方动手,避免两边同时改同一个文件。
>
> 依据:SP-56(渲染光源是**视觉层的观测声明**,不进空间定义)· W-10(场景)·
> B-12("看起来"与"是"不是一回事:纹理里的金属不会导电、光照里的热不会传热)·
> SP-54(真实度旋钮是纯观测侧)· SP-54b(观测对运动的灵敏度必须可测)·
> ADR-0036(并行管理的定位)· ADR-0039(N 组压测结论)· ADR-0040(内核语言与扩展边界)·
> ADR-0041(数值域契约)· ADR-0043(外部扩展装载面)· ADR-0047(存储分层与二进制记录格式)·
> ADR-0048(帧长与变长帧的定位)。

---

## 0. 交了什么

| 文件 | 是什么 |
|---|---|
| `kernel-rs/src/bin/cprime_light.rs` | **纯函数模块**(光源 · 光深度图 · 阴影因子 · 只改颜色的上色)+ 自带演示/自检的独立二进制入口 |
| `kernel-rs/src/bin/cprime_light.md` | 本文(接入说明) |
| `apps/laser-engraver/catalog/visual-map.json` | **加了 `lights` 段**(光源声明在视觉层,不在空间定义里) |

`cprime_raster.rs` **一个字都没有改**。

---

## 1. 范围与边界

* **光源是观测声明**:方向 / 强度 / 颜色 / 是否投影写在**视觉映射表的 `lights` 段**里
  ⇒ **不进空间定义**、**不进内核**。
  理由(SP-56):**相机是机器硬件**(所以它是成员、参数在空间定义里 —— SP-43),
  而**渲染光源不是机器硬件**(它是观测设置)⇒ 放视觉层。
* **光的几何若确实影响物理**(例如热源会传热)⇒ 那它就**不是渲染光源**,
  而是**物理量** ⇒ 走**成员 + 成员变量**那条路 ⇒ **本模块不碰**。
* **只做观测**:本模块只产出"阴影因子"与"像素颜色";不碰状态 · 判定记录 · 时间步
  ⇒ 换光源**不改变任何物理结论**(SP-56 的验收口径)。
* **阴影 ≠ 遮挡**(B-12):见 §4。

---

## 2. 模块接口(全部纯函数 · 零 IO · 零第三方依赖)

```rust
pub struct Tri { pub a: [f64;3], pub b: [f64;3], pub c: [f64;3] }   // 世界坐标三角形
pub struct Light {
    pub id: String,
    pub direction: [f64;3],   // 指向光源(世界坐标);用到之前单位化
    pub intensity: f64,      // 0…1
    pub color: [f64;3],      // RGB 0…1
    pub shadow: bool,        // 是否投影(第二遍几何)
    pub ortho_scale: f64,    // 光深度图覆盖半径(米)
    pub depth_bias: f64,     // 深度偏置(米)
    pub resolution: u32,     // 光深度图边长(像素)
    pub pcf_taps: u32,       // 1 = 硬阴影;2 = 2×2 PCF(边缘更软)
}
pub struct LightBasis { pub forward: [f64;3], pub right: [f64;3], pub up: [f64;3], pub origin: [f64;3] }
pub struct LightDepthMap { pub resolution: u32, pub scale: f64, pub depths: Vec<f64> }

pub fn light_basis(direction: [f64;3], origin: [f64;3]) -> LightBasis;
pub fn to_light_space(basis: &LightBasis, p: [f64;3]) -> [f64;3];
pub fn build_light_depth_map(triangles: &[Tri], light: &Light) -> LightDepthMap;  // 第二遍几何
pub fn shadow_factor(world_pos: [f64;3], light: &Light, map: &LightDepthMap) -> f64;  // 0=全暗 1=全亮
pub fn shadow_factor_in_light_space(lp: [f64;3], light: &Light, map: &LightDepthMap) -> f64;
pub fn occluded_by_geometry(p: [f64;3], direction: [f64;3], triangles: &[Tri]) -> bool;  // 对照实现
pub fn apply_shadow(rgb: [u8;3], factor: f64) -> [u8;3];     // ★ 只吃 RGB ⇒ 深度/掩码不可能被改
pub fn direct_light_factor(light: &Light, shadow_factor: f64) -> f64;
pub fn knob_pairs(light: &Light) -> Vec<(String,String)>;   // 出处用
pub fn knob_summary(light: &Light) -> String;
```

---

## 3. 为什么选"光深度图查询",而不是"每像素直接扫几何"

**主接口 = 光深度图查询**(`build_light_depth_map` + `shadow_factor`),理由:

| | 光深度图查询(选它) | 每像素直接扫几何 |
|---|---|---|
| 代价 | 第二遍几何 **一次** + 每像素 O(1) | 每像素 O(三角形数)⇒ **N 倍** |
| 与主渲染器的分工 | 几何由渲染器管(它已经有三角形与相机),模块只做"查表 + 比较" | 模块要自己理解几何 ⇒ 耦合更紧 |
| 确定性 | 深度图是定点遍历的产物 ⇒ 同输入逐字节相同 | 同样确定,但每像素的遍历顺序变多 ⇒ 更容易漂 |
| 扩展到别的光 | 换光 = 重渲一张深度图 | 换光 = 换一套遍历 |

**但两条路径都给了**:`occluded_by_geometry` 是**对照实现**(射线求交),
存在的意义是**自证** —— "光深度图查询"与"精确射线求交"给出同一个答案。
模块自测里就跑了这个对照(225 个地面采样点,一致率 **95.1% / 93.3%**;
不一致的都在**阴影边界**上 —— 纹素量化 vs 精确求交的固有差别)。

> ⇒ 建议:渲染器用深度图;**验收侧**可以拿 `occluded_by_geometry` 当独立第二意见
> (两条路径一致 ⇒ 阴影不是"随手涂的暗块")。

---

## 4. 阴影与遮挡怎么区分(这是本轮最要紧的一条)

| 机制 | 做法 |
|---|---|
| **阴影只改颜色** | `apply_shadow(rgb, factor)` **只吃 RGB** ⇒ 深度缓冲与掩码在**类型上**不可能被改 ⇒ 掩码仍然是"这个像素看得见的是哪个件"(SP-44 不受影响) |
| **出处写清** | `provenance` 里写:本帧含**渲染阴影**(光视角深度图)· **阴影只改亮度** · 光深度图分辨率与偏置 |
| **不把暗当遮挡** | 真实遮挡(件被挡住 ⇒ 看不见)体现在**掩码与可见像素数**里;渲染阴影只体现在**亮度**里 ⇒ 两者在数据上可分 |
| **并行度照旧声明** | 阴影 = **第二遍几何** ⇒ **帧内并行度仍是 1** ⇒ `provenance.parallelism_cost` 的口径照旧(不要改成"两遍 ⇒ 并行度 2") |

> ★ 这条是为了防"模型学到错的因果":画面上暗的地方,**可能只是被光挡住了**,
> 那个件其实好好地在那儿。模型若把"暗"读成"被遮挡",就会学到错的因果。

---

## 5. 接入(五处)

### 5.1 引入模块(`cprime_raster.rs` 顶部)

```rust
#[path = "cprime_light.rs"]
#[allow(dead_code)] // 模块里的 `fn main` 是它作为独立二进制时的入口;作为模块时不参与。
mod cprime_light;
use cprime_light::{Light, LightDepthMap, Tri};
```

### 5.2 读视觉映射表的 `lights` 段(新函数,放在读映射表的地方)

```rust
/// 读视觉映射表的**光源段**(视觉层的观测声明 —— SP-56)。
/// ★ 不在空间定义里 ⇒ 换光源**只改观测**。
fn collect_lights(map: &Json) -> Vec<Light> {
    let mut out = Vec::new();
    let Some(items) = map.get("lights").and_then(|v| v.as_arr()) else { return out; };
    for item in items {
        let id = item.get("id").and_then(|v| v.as_str()).unwrap_or("key").to_string();
        let kind = item.get("kind").and_then(|v| v.as_str()).unwrap_or("directional");
        if kind != "directional" {
            eprintln!("注意:光源 {id} 的 kind={kind} 本轮不认 ⇒ 跳过");
            continue;
        }
        let direction = item.get("direction").and_then(|v| v.as_arr()).map(|items| {
            let mut out = [0.0f64; 3];
            for (slot, value) in items.iter().take(3).enumerate() {
                out[slot] = value.as_f64().unwrap_or(0.0);
            }
            out
        }).unwrap_or([0.0, -1.0, 0.0]);
        let intensity = item.get("intensity").and_then(|v| v.as_f64()).unwrap_or(1.0);
        let color = item.get("color").and_then(|v| v.as_arr()).map(|items| {
            let mut out = [1.0f64; 3];
            for (slot, value) in items.iter().take(3).enumerate() {
                out[slot] = value.as_f64().unwrap_or(1.0);
            }
            out
        }).unwrap_or([1.0, 1.0, 1.0]);
        let shadow = item.get("shadow").and_then(|v| v.as_bool()).unwrap_or(false);
        let ortho_scale = item.get("ortho_scale").and_then(|v| v.as_f64()).unwrap_or(1.2);
        let depth_bias = item.get("depth_bias").and_then(|v| v.as_f64()).unwrap_or(0.002);
        let resolution = item.get("resolution").and_then(|v| v.as_i64()).unwrap_or(512) as u32;
        out.push(Light { id, direction, intensity, color, shadow, ortho_scale, depth_bias, resolution, pcf_taps: 1 });
    }
    out
}
```

### 5.3 CLI:旋钮名**不复用** `--light-dir`

| 参数 | 缺省 | 语义 |
|---|---|---|
| `--key-light-dir <x,y,z>` | **等于 `--light-dir`** | 阴影用光视角的方向 |
| `--key-light-intensity <f>` | 映射表里的值 | 阴影光的强度 |
| `--shadow on\|off` | 映射表里的值(`key` 灯是 on) | 是否渲阴影(第二遍几何) |

> ★ **为什么不用 `--light-dir` 这个名字**:`--light-dir` 已经被 **Lambert 漫反射**占用了
> (算"明暗")。阴影用的是"从哪个视角看过去被挡住了"(算"遮挡关系")。
> 两者**默认同源**(阴影光向缺省 = 漫反射光向)⇒ 一盏灯、两个用途、**默认一致**;
> 只有显式给 `--key-light-dir` 才分开 ⇒ 分开只用于"诊断:故意用另一个视角渲阴影图"。
> ⇒ 这样**不会出现"两个光语义打架"**:默认是一盏灯。

### 5.4 渲染:第二遍几何 + 只改颜色

```rust
// ---- 第二遍几何:从光视角渲一张深度图(纯函数;渲染器提供三角形) ----
let mut caster_triangles: Vec<Tri> = Vec::new();
for part in &parts {
    for triangle in part.triangles() {
        caster_triangles.push(Tri::new(triangle[0], triangle[1], triangle[2]));
    }
}
let key_light = /* 5.3 里的 --key-light-dir 等旋钮合成的那盏 */;
let shadow_map: LightDepthMap = if key_light.shadow {
    cprime_light::build_light_depth_map(&caster_triangles, &key_light)
} else {
    LightDepthMap::empty(1, key_light.ortho_scale)
};

// ---- 主帧:渲完之后,按世界坐标查阴影因子,只改颜色 ----
// (渲染器要记住每个像素命中的是哪个三角形/顶点 ⇒ 才能取到该点的世界坐标;
//  最省的做法:光栅化时把"命中点的世界坐标"写进一张附加缓冲。)
for pixel in 0..fb.rgb.len() / 3 {
    let world = world_position_buffer[pixel];       // ← 需要新增的一张缓冲
    let factor = cprime_light::shadow_factor(world, &key_light, &shadow_map);
    let offset = pixel * 3;
    let shaded = cprime_light::apply_shadow(
        [fb.rgb[offset], fb.rgb[offset + 1], fb.rgb[offset + 2]],
        factor,
    );
    fb.rgb[offset] = shaded[0];
    fb.rgb[offset + 1] = shaded[1];
    fb.rgb[offset + 2] = shaded[2];
    // ★ 深度与掩码**一个字节都没动** ⇒ 阴影 ≠ 遮挡。
}
```

> ⚠ **需要渲染器新增一张"命中点的世界坐标"缓冲**(现在只存了定点深度与掩码)。
> 这是接阴影的**唯一硬前提** —— 没有世界坐标就查不了阴影。
> ✔ 补法:光栅化时按重心坐标插值出世界坐标(正交/透视都要透视校正)⇒ 写进 `Vec<[f64;3]>`。
>
> ⚠ **投影者 ≠ 接收者**:建议**只有实体件进阴影投射集**(导轨/床身这类"大平面"可以不投),
> 否则"自己挡自己"的阴影痤疮(地面既接收又投影 ⇒ 大片误判为阴影)。
> 模块自测里就是这么做的(地面只接收,立方体与挡板才投影)⇒ 两条路径一致率 95.1%。

### 5.5 出处:光源参数 + "这是渲染阴影"

```rust
// ★ 光源进出处(SP-56:换光源 ⇒ 参数可查;判定结论逐字段相同)。
provenance.set("lights", Json::arr(lights_json));   // 每盏灯一组 knob_pairs
if any_light_has_shadow {
    provenance.set(
        "render_shadow",
        Json::from_str(
            "本帧含渲染阴影(光视角深度图)· 阴影只改亮度,不改深度与掩码 ⇒ 画面上的暗**不是**「那个件被遮住了」",
        ),
    );
    // ★ 帧内并行度仍是 1(阴影 = 第二遍几何)⇒ 口径照旧,不要改成 2。
}
```

---

## 6. 代价与口径

| 项 | 口径 |
|---|---|
| 第二遍几何 | 阴影 = 从光视角再渲一遍 ⇒ **帧内并行度仍是 1**;`provenance.parallelism_cost` 照旧声明 |
| 深度图分辨率 | 映射表里 `resolution`(本表 1024)⇒ 决定阴影边缘的精度 |
| 深度偏置 | `depth_bias`(本表 0.002 m)⇒ 太小会有"阴影痤疮",太大会有"阴影脱离物体" |
| 覆盖范围 | `ortho_scale`(本表 1.2 m)⇒ 超出范围的光深度图 ⇒ **明确按"不暗"处理**(不隐式猜) |
| 缺省 | `shadow: false` ⇒ `shadow_factor` 恒为 1 ⇒ `apply_shadow` 是恒等 ⇒ **产物逐字节不变** |

---

## 7. 缺省不变(口径)

* **模块层**:`Light { shadow: false, .. }` ⇒ `shadow_factor ≡ 1.0` ⇒ `apply_shadow(rgb, 1.0) == rgb`
  ⇒ **逐字节不变**(模块自测里有断言)。
* **渲染器层**:不接阴影 ⇒ 不渲第二遍几何、不查表、不改颜色 ⇒ 与现在**逐字节相同**。
* **映射表层**:加了 `lights` 段之后,现有渲染器(不认这个段)产物**逐字节不变**
  (已实测:加段前后 `diff -r` 无差异)。

---

## 8. 遗留问题

1. **光源要不要成员化?**(SP-56 的现状与将来的触发条件)
   * **现状**:**不**成员化。渲染光源是观测声明,写在视觉映射表里(SP-56)。
   * **触发条件**:一旦某盏光**真的影响物理**(例如热源 ⇒ 传热/辐射 ⇒ 改变被照物的温度),
     那它就**不是渲染光源** ⇒ 应当**成员化**(成员 + 成员变量 + 物理函数),
     走内核那条路;视觉层再从那个成员**读**光强去渲 ⇒ **一份真源,两处用**。
   * **判据一句话**:**光只改画面 ⇒ 视觉层;光改物理 ⇒ 成员**。
2. **热源 / 发光体(自发光材质)**:本轮只有方向光;点光与聚光没做。
3. **软阴影**:PCF 只做了 2×2(2 个档);更软要多档 Poisson 采样 ⇒ 更贵。
4. **环境光遮蔽(AO)**:没做(要第二遍几何 + 多方向采样 ⇒ 更贵);它是"看起来有体积"的关键一环。
5. **命中点世界坐标缓冲**:接入时必须新增(§5.4)—— 这是本轮接入唯一的硬前提。


---

## 9. 实际接线记录(已落地)

> 动态几何与纹理两条线收工后接线完成。落点如下(行号以接线后的 `cprime_raster.rs` 为准)。

| 落点 | 位置 | 做了什么 |
|---|---|---|
| 引入模块 | `cprime_raster.rs` 顶部 | `#[path = "cprime_light.rs"] #[allow(dead_code)] mod cprime_light;` + `use cprime_light::{Light, LightDepthMap, Tri};` |
| 读光源段 | 新函数 `collect_lights(map) -> Vec<Light>` | 读视觉映射表的 `lights` 段;不认的 `kind` ⇒ **明确跳过并提示**(不静默) |
| CLI | `main()` 参数循环 | `--key-light-dir <x,y,z>`(缺省 **= `--light-dir`**)· `--key-light-intensity <f>` · `--shadow on\|off`(**缺省 off** ⇒ 旧行为) |
| 关键灯的组装 | `main()`(读映射表之后) | 关键灯 = 声明里的 `key`;方向缺省 = 漫反射光向(**默认一盏灯、两个用途**)· 强度缺省 = 映射表值 · 投影开关 = `--shadow`;**偏置下限保护**:偏置至少 1.5 个纹素(`2·ortho_scale/resolution`)⇒ 避免斜面自遮挡 |
| 命中点世界坐标 | `Framebuffer` 新增 `world: Vec<[f64;3]>` + `capture_world` 标志 | 光栅化时按**透视校正**插值(复用纹理线已有的 `perspective_world`)⇒ 阴影查表有世界坐标可用;**只有开了阴影才记**(缺省不多花时间) |
| 第二遍几何 | 帧循环里 | 每帧:收集**投影者**三角形 ⇒ `build_light_depth_map` ⇒ `ShadowSetup` ⇒ 传给 `render_frame` / `render_frame_ssaa`(动态模式下件会动 ⇒ **每帧重建**) |
| 只改颜色 | 新函数 `apply_shadow_to_frame` | 逐像素查阴影因子 ⇒ **只写 `fb.rgb`**;深度缓冲与掩码一个字节都不动 ⇒ 暗 ≠ 被遮住(SP-44 不受影响) |
| 投影者 ≠ 接收者 | 新函数 `part_casts_shadow(role)` | 只有角色为 `structure` / `motion` 的件投影;`sensing` / `target` / `decorative` 不投影(小件多半悬空,投了也没用) |
| 出处 | `provenance` | `lights`(每盏灯的方向/强度/颜色/是否声明投影/是否真的投影/深度图分辨率/偏置)+ `render_shadow`(那句"阴影只改亮度"声明)+ `shadow_enabled`;**只在真的投影了时写** ⇒ 缺省产物逐字节不变 |

### 三个"为什么"(接线时定下来的)

1. **命中点世界坐标:选"光栅化时插值"(不是"按像素反投影")**
   —— 纹理线已经写好了**透视校正**的世界坐标插值(`perspective_world`),直接复用:
   精确、无额外几何、每个命中像素一次插值。
   反投影(用深度把像素变回世界坐标)要额外解投影方程、边界上还有误差 ⇒ 又慢又不准。
2. **阴影系数换算在渲染器侧做**:`effective = ambient + (1 − ambient) × factor`
   —— 阴影只压掉**直射项**,环境项保留 ⇒ 完全被挡的面仍有环境光的亮度(不是纯黑)。
   `shade` 模块是上一刀的产物、这一轮不改它 ⇒ 这层换算放在渲染器里,并在代码注释里写明。
3. **投影者 ≠ 接收者**:`structure` / `motion` 投影,其余不投。
   —— 模块自测里"地面也投影"时两条路径一致率只有 66%,改成"只接收"后升到 95% ⇒ 这条是必需的,不是口味。

### 诊断出口

* `--dump-envelope <路径>`(上一刀加的):导出内核信封(含判定记录)⇒ 核对"换光源不改判定结论";
* `CPREME_DUMP_DEPTH=1`:把**深度缓冲**导出成 `raw/frame_*.depth`(i64 LE)⇒ 核对"阴影只改颜色"。
  两者都是**诊断通道**,不影响产物(缺省不产生这些文件)。
