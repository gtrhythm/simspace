# contact.stiffness —— 接触刚度 k = F/δ(T1 闭式)

> **状态**:现行(2026-12-08 · task-45 · P1 缺口原语)。**模型库条目**,不是内核机制;
> 待 Lead 在 `kernel-rs/src/lib.rs` 接线后进入 `cargo test -p simspace-kernel` 回归集。
> **一句话**:把模型库 contact 域缺口清单
> ([model-library.md](../model-library.md) §3)里的第一条"**接触刚度 k=F/δ**"补成
> **T1 闭式**(代数式,一步算完),口径与 [`kernel-rs/src/hertz.rs`](../../../kernel-rs/src/hertz.rs)
> 完全一致(逐函数复用,不另起炉灶)。
> 实现:`kernel-rs/src/models/contact_stiffness.rs`(`contact.stiffness@1.0` · kind=contact ·
> domain=contact · scope=pair);对拍:`tools/validate/benchmark_contact_stiffness.py`。

## 1 · 律(闭式)

设法向力 `F`,接触长度 `L`,外切相对曲率半径 `R'`,约化模量 `E'`(全部 SI):

```text
b   = √(4 F R' / (π E' L))     —— 接触半宽(hertz.rs 同式,单一真源复用)
δ   = b² / (2R') = 2F / (π E' L)  —— 法向接近量(局部压平口径)
k   = F / δ      = π E' L / 2  —— 接触刚度(N/m)
p_max = 2F/(π b L)             —— 顺带输出,便于 4/π 自洽对拍(A = 2b·L ⇒ p_max/(F/A) = 4/π)
```

## 2 · 推导(不是抄结论;每步只用到 hertz.rs 已有的口径)

1. **未变形间隙**:两外切圆柱偏移 `x` 处的表面间隙(抛物线近似,Hertz 理论自己的几何假设,
   精确到二阶):
   `g(x) = x²·(1/R₁ + 1/R₂)/2 = x²/(2R')`,其中 `1/R' = 1/R₁ + 1/R₂`(**外切口径**,
   `R₂ = ∞` ⇒ 平面 —— hertz.rs 口径①)。
2. **接触区定义**:刚体贴近 `δ` 后,变形后间隙为 `δ − g(x)`;接触区 `|x| ≤ b` 即
   变形后间隙非负的区域。
3. **边界条件**:接触边缘 `x = ±b` 处变形后间隙恰为 0 ⇒ `δ = g(b) = b²/(2R')`。
4. **代入 hertz.rs 的 `b² = 4F R'/(π E' L)`** ⇒ `δ = 2F/(π E' L)`。
5. **定义即律**:`k = F/δ = π E' L / 2`。

## 3 · 物理含义:为什么这个 k 与 R'、F 无关

`b ∝ √(F R')` ⇒ `δ = b²/(2R') ∝ F`:载荷加倍,接触区加宽 √2,压平量恰好加倍
⇒ **局部压平口径下接触是线性弹簧**,k 只吃 `E'` 和 `L`(钢-钢 L=20 mm ⇒ k ≈ 3.6 GN/m;
Ciulli 算例 L=8 mm ⇒ k ≈ 0.77 GN/m)。**非线性在远场项里**:完整法向接近量(轴心到轴心)
还含一个**对数远场项**,其值依赖位移参考架、在 2D 弹性里本质发散 —— 那部分**不在本条目**
(见 §6 未建模)。给载荷分配链用的恰恰是这个**无歧义、无参考架、可闭式复算**的局部刚度。

## 4 · 与"齿轮载荷分配"链的关系

链:**单齿接触刚度 k** → 啮合中多齿同时接触时的**变形协调方程**(载荷按各齿 k 分配)
→ 齿轮误差/安装误差下的**载荷分配系数** → 齿根应力与胶合判据。
本条目是第一环:它把"一个 Hertz 线接触(齿带接触≈线接触)多硬"闭式化,给后续条目
(变形协调/载荷分配,均在模型库待登记清单里)一个可引用、可对拍、单位明确(N/m)的
输入量。**本条目自己不做载荷分配**,也不引用齿轮几何(齿带曲率由调用方折算成
`1/R' = 1/R₁ + 1/R₂` 的两个曲率传入 —— 齿面处"外切"口径与 hertz.rs 一致)。

## 5 · 权威对拍(逐行带出处;对拍脚本先审自己)

`python3 tools/validate/benchmark_contact_stiffness.py`(退出码 0;先跑 Rust 实现闸门,
再做脚本↔实现的**转录保真**检查,防止"自己跟自己比"):

| 量 | ours | reference | rel_diff | tol | 性质 |
|---|---|---|---|---|---|
| 接触带宽 2b | 6.600000e-05 m | **66 µm**(Ciulli 2019) | 1.29e-10 | 1e-9 | 权威**回代**(E′ 反推自权威自身数字,见下) |
| 最大压力 p_max | 7.23432e7 Pa | **73 MPa**(Ciulli 2019) | 9.0e-3 | 2e-2 | 权威取整级 ⇒ 容差按取整给 |
| p_max/(F/A) | 1.273239544735163 | **4/π**(解析) | 0 | 1e-12 | 口径自洽(A=2b·L,hertz.rs 同断言) |
| δ = 3.88929e-08 m · k = 7.71350e8 N/m | — | —(derived 行,reference=None) | — | — | **无权威值,显式登记**,不伪造参照 |

出处:Ciulli et al. 2019, *Lubricants* 7(4)29, DOI 10.3390/lubricants7040029(MDPI OA,
HTTP 200 · 访问 2026-12-04;原文逐字:"…contact width and pressure equal to 66 µm and
73 MPa respectively")。**诚实口径**:该论文不公布材料弹性常数 ⇒ 66 µm/73 MPa 对应的
E′ 只能由其自身数字反推(6.13820717e10 Pa,hertz.rs 单元测试同值)⇒ 宽度/压力两行是
**回代检验**,脚本 note 里逐行标明,不冒充独立对拍。

单元测试(`rustc --test`,12/12 绿 = 本模块 5 条 + 复用的 hertz.rs 7 条):

1. Ciulli 2019 回代:带宽 66 µm · 压力 72.343156 MPa(**权威**);
2. `p_max/(F/A) = 4/π`(**解析自洽**,口径②);
3. δ 两式恒等(`b²/(2R')` ⇔ `2F/(πE'L)`)· k 两式恒等(`F/δ` ⇔ `πE'L/2`)
   (**derived · 出处待核**:Johnson《Contact Mechanics》§5.3 线接触一章讨论同一几何,
   但所用版本/式号**未核**,不编式号);
4. 局部口径线性性质(k 与 F、R′ 无关;标注"仅局部口径成立");
5. 退化判不可:平面-平面 / 非正输入 ⇒ `Err`(与 hertz.rs 同纪律,不编数)。

## 6 · 未建模(显式登记,不许冒充有)

| 未建模项 | 说明 | 若要做 |
|---|---|---|
| **远场对数项**(完整轴心接近量) | 2D 弹性里线接触的接近量含对数项,依赖位移参考架、本质发散 ⇒ 无唯一闭式;本条目只给**局部压平**口径(无歧义) | 指定参考深度/有限体几何后可给修正闭式(T1)或走数值(T3) |
| **多点/齿面点接触** | 齿轮实际是有限长线接触+修形,端部卸载、点蚀后转点接触(Hertz 点接触是另一套式) | 单列点接触条目 |
| **接触疲劳** | p_max/τ_max 只是应力场;S-N、点蚀寿命归 strength 域(域空,已在 model-library.md §3 登记) | strength 域条目 |
| **温度依赖模量/弹流(EHL)** | E′ 视为常数;油膜、温升、摩擦热都在 contact 域缺口清单里(EHL 已登记) | contact 域后续条目 |
| **塑性/跑合/粗糙度** | 全 lines 假定理想光滑弹性;实际表面粗糙度会改变真实接触面积与刚度 | 承载曲线(Abusawwer)类条目 |
| **与 `settings.contact` 挂载** | 本条目**尚未接进**内核扩展挂载点与判定链(hertz.rs 同样的边界);当前只有库函数 + 测试 + 对拍 | Lead 接线 lib.rs/fixtures.rs 后由扩展挂载 |

## 7 · 接线建议(给 Lead;本任务不改共享文件)

```rust
// kernel-rs/src/lib.rs,紧跟 `pub mod hertz;`(第 23 行)之后:
pub mod models;          // 若走 models/mod.rs 形态
//   或一行直挂(不加 mod.rs):
// #[path = "models/contact_stiffness.rs"] pub mod contact_stiffness;
```

- 若走 `pub mod models;`:需要一份 `kernel-rs/src/models/mod.rs`(一行
  `pub mod contact_stiffness;`)——**该文件属我的写域,Lead 说一声即可由我补**;
- `fixtures.rs`:`library_manifest()` 里加一条 `contact.stiffness@1.0`(kind=contact ·
  scope=pair · reads: contact_force/contact_length/curvature_a/curvature_b/modulus/poisson ·
  writes: [] · summary:"接触刚度 k=F/δ(T1 闭式,局部压平口径 δ=b²/(2R'),k=πE'L/2)" ·
  spec: null · authority: benchmark_contact_stiffness.py(Ciulli 2019 回代))——
  具体行文以 fixtures.rs 现有条目格式为准,Lead 接线时对齐;
- `models/catalog.json`(task-44 的目录):同一条目 17 字段登记,`tier: "T1"`,
  `domain: "contact"`,`authority` 指向本对拍脚本 —— 同样待 Lead 拍板后由我或 g4-libs 补。
