# `mat.constitutive@1.0` —— 塑性本构（刚塑性 + 线性各向同性硬化）

- 状态：**现行（已实现）**（2026-12-17 立 · ADR-0064 §4 B 族）
- 缺口登记：[`models/physics-gaps.json`](../../../models/physics-gaps.json) 的 `mat.constitutive` · 抽象依据：[`segmented-abstraction.md`](./segmented-abstraction.md) §4 B 族
- 覆盖的案例现象：`plastic_scratch`（铅笔划痕）· `hysteresis`（海绵滞回的一半）· `tearing`（撕裂的应力判据）—— **3 条现象、3 个案例**

## 1 · 为什么是它

框架的**弹性只有线性**（`mech.spring`：F = k(L − L₀)）⇒ ⇒ 一切「**被压出痕**」的物理都表达不了：

| 案例 | 现象 | 线性弹簧为什么不行 |
|---|---|---|
| 铅笔写字 | 铅芯在纸上压出沟槽 | 沟槽深度**不随力线性回弹** ⇒ 需要**塑性**（残余变形） |
| 海绵 | 加载-卸载曲线不同（滞回） | 线性弹簧卸载后**完全回原位** ⇒ 真实海绵有残余变形 ⇒ 需要**塑性/黏弹** |
| 橡皮/轮胎 | 表面被磨掉 | 需要**塑性**（材料被推走）⇒ 与 `mat.removal` 的去除量耦合 |

⇒ ⇒ **塑性是框架里完全缺失的一族本构** ⇒ 它是「时变演化」在**材料侧**的最小形态。

## 2 · 物理（1D · 库层通用）

```text
① 弹性应变:εe = ε − εp
② 试算应力:σ_trial = E · εe
③ 屈服判别:|σ_trial| > σy ?
④ 塑性流动(线性各向同性硬化):
     Δεp = (|σ_trial| − σy) / H · dt      (H = 硬化模量,Pa)
     εp ← εp + sign(σ_trial)·Δεp
⑤ 实际应力:σ = E · (ε − εp)
```

⇒ **状态量**（跨步延续 ⇒ 按分段抽象准则 ★1 落成变量、★2 自读自写）：
`plastic_strain`（当前塑性应变，自读自写）· `accumulated_plastic_strain`（累积塑性应变，自读自写 ⇒ 供疲劳/裂纹判据用）。

⇒ **读集**：`total_strain`（总应变，工况给）· `elastic_modulus` · `yield_stress` · `hardening_modulus` · `plastic_strain`（自读）· `accumulated_plastic_strain`（自读）。
⇒ **写集**：`plastic_strain` · `accumulated_plastic_strain` · `elastic_strain` · `stress` · `residual_strain`。

## 3 · 口径

| # | 口径 | 为什么 |
|---|---|---|
| ① | **输入用独立命名**（`total_strain` 等），**不接 `mech.spring` 的长度量** | 长度 ⇒ 应变的换算依赖自由长度，而自由长度是**装置**的属性不是**材料**的 ⇒ 混用会让本构与具体装置耦合 |
| ② | **`plastic_strain` 自读自写** | 塑性是路径依赖的 ⇒ 不带历史就退化成线弹性 ⇒ 同 `mech.gear_ratio` 的 `last_dir` |
| ③ | **粘弹不塞进本条目** | 黏弹需要**内部变量 + 指数积分**（标准线性固体）⇒ 另立 `mat.viscoelastic`（P2）⇒ 「一个条目一个物理」 |
| ④ | **H 必须 > 0** | H = 0 是理想塑性 ⇒ εp 会无限增长 ⇒ 拒绝（H ≤ 0 ⇒ `BAD_RESULT`） |
| ⑤ | **E > 0、σy > 0** | 否则「没填材料参数」会被当成「无强度」⇒ 拒绝 |

## 4 · 判据（用库里的通用判据，不新增判据条目）

| 判据 | 量 | 阈值 | 语义 |
|---|---|---|---|
| `stress_below_yield` | `stress` | ≤ `yield_stress` | 不压溃（**不等于**「安全」） |
| `residual_strain_within_limit` | `residual_strain` | ≤ 允许残余应变 | 卸载后的永久变形在预算内 |
| `accumulated_plastic_strain_below_limit` | `accumulated_plastic_strain` | ≤ 允许 | 为疲劳/裂纹判据留口 |

⇒ ★ 三条判据都用 `le.abs_criterion` / `mech.range_criterion` ⇒ **不新增判据条目**（守「库不因设备而膨胀」）。

## 5 · 粒度与档

- **粒度 L2**：要看见「压出多深的沟」，需要**真外形/真接触面**（L1 的圆柱代理看不见）⇒
- **档 T2**：塑性是**时间积分**的结果（`dt` 由 `view.step()` 给）⇒
- ⇒ 与 `mat.removal` 同为 T2；两者可**串联**（接触压力 ⇒ 应力 ⇒ 塑性流动 ⇒ 表面被推走 ⇒ 去除量）。

## 6 · 实现与实测（2026-12-17 已落地）

- 实现：[`kernel-rs/src/models/mat_constitutive.rs`](../../../kernel-rs/src/models/mat_constitutive.rs) · 登记：`fixtures.rs`（清单 + 注册表）· `models/catalog.json`（目录 `entries`）
- 实例：`apps/benchmark/experiments/contact-models/pencil-scratch`（铅笔尖压在纸上，**恒定夹持** 60 s）
- ★ **「流过头」的物理边界（实现时补的）**：恒定夹持下塑性流动是**无界的**（蠕变）⇒
  不钳制的话 `εp` 会超过总应变 `ε` ⇒ 应力反号 ⇒ 数值荒谬 ⇒ ⇒ **钳制 `εp ≤ ε`**（材料压到零应变就不能再流）。

**与独立手算逐位一致**（参数：ε=1.1e-3 · E=1e10 Pa · σy=1e7 Pa · H=1e10 Pa · 60 s）：

| 量 | 内核算 | 独立手算 | 一致 |
|---|---|---|---|
| `plastic_strain`（残余） | **1.000e-04** | 平衡点 εp = ε − σy/E = 1.1e-3 − 1e-3 = **1.0e-4** | ✅ |
| `stress` | **1.000e+07 Pa** | E(ε − εp) = 1e10×1e-3 = **1e7 Pa**（= 屈服值） | ✅ |

⇒ 物理自洽：**恒定夹持下塑性流动一直进行到「应力降到屈服值」为止**（硬化与蠕变达到平衡）⇒
⇒ 残余塑性应变 0.01%、应力降到 10 MPa ⇒ 两条判据（应力 ≤ 30 MPa · 残余应变 ≤ 1%）**全成立**。

## 6b · 实现要点（存档）

1. 文件：`kernel-rs/src/models/mat_constitutive.rs`（照 `mat_removal.rs` 的形状）。
2. 接线四处：`models/mod.rs` · `fixtures.rs`（清单 + 注册表）· `models/catalog.json`（`entries`）⇒ ★ `summary` 必须与源码**逐字一致**（`tools/model_catalog.py --validate` 会核）。
3. **读侧对账**：空间里函数的 `reads` 必须**逐项**与实现读的量一致（ADR-0061）⇒ 自读的 `plastic_strain` 也要列进 `reads`。
4. **实例**：铅笔划痕（压入深度随时间增加 ⇒ 残余沟槽深度）+ 拉伸-卸载循环（残余应变）。
5. **对账**：用 1D 手算（ε、σy、H、E 给定 ⇒ 逐步算 εp）核对 ⇒ **两条独立算式互相对上**才算数（`mat.removal` 的做法）。

## 7 · 邻条：`mat.viscoelastic`（黏弹 · 已登记规格）

海绵的**滞回**（加载-卸载路径依赖）只靠塑性表达不了 ⇒ 需要**内部变量 + 指数积分**（标准线性固体）
⇒ 另立条目（**一个条目一个物理**）：读 `total_strain`/`elastic_modulus`/`viscous_coef`/`relaxation_time`/`visco_strain`；
写 `visco_strain`/`stress`/`hysteresis_energy`；判据：滞回环面积在预算内、残余变形 ≤ 允许。粒度 L2 · 档 T2。

## 8 · 诚实边界

- 本条目是**1D 标量**本构（单轴）⇒ 真实材料是**多轴 + 路径相关 + 率相关**（von Mises / 各向同性硬化 / 粘塑性）⇒ ⇒ 只在「单轴加载 + 小变形」下可用。
- **无逐字权威出处**：线性各向同性硬化的 1D 形式是教科书模型 ⇒ 目录 `authority = null`。
- 不处理**断裂/裂纹扩展**（撕裂判据要靠 `stress` vs 强度，不是本构）。
