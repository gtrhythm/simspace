# `mat.removal@1.0` —— 材料去除 + 转移 + 碎屑

- 状态：**现行**（2026-12-17 立 · ADR-0064 八案例反推的 A 族第一条）
- 实现：[`kernel-rs/src/models/mat_removal.rs`](../../../kernel-rs/src/models/mat_removal.rs) · 登记：`kernel-rs/src/fixtures.rs`（清单 + 注册表）· `models/catalog.json`（目录 `entries`）
- 覆盖的案例现象（机器读：[`models/physics-coverage.json`](../../../models/physics-coverage.json)）：`abrasive_wear` · `material_removal` · `abrasive_removal` · `material_transfer` · `debris` · `transfer` · `tread_wear` —— **7 条现象、横跨 5 个案例**
- 实例：[`apps/benchmark/experiments/contact-models/`](../../../apps/benchmark/experiments/contact-models/README.md)（`wear-pair`）
- 抽象依据：[`segmented-abstraction.md`](./segmented-abstraction.md) §4 A 族

## 1 · 为什么是它（缺口从哪来）

ADR-0064 把八个真实案例拆成 50 条物理现象 ⇒ **32 条「需新条目」聚成七族**，
其中覆盖面最广的一族是「**A 材料去除 + 转移**」：**7 条现象、横跨 5 个案例**
（激光切木板的烧蚀/切屑 · 橡皮擦的磨削去除与铅粉转移 · 铅笔的石墨转移 · 轮胎的胎面磨损 · 海绵的表面磨损）。

⇒ ⇒ **一条条目吃掉一族** ⇒ 这是「按族建设、而非按案例逐个补」的第一次实证。

## 2 · 物理

```text
① Archard 磨损律:ΔV = k · F · v_slip · dt / H
     k 磨损系数(无量纲,材料对) · F 法向力(N) · v_slip 滑移速度(m/s) · H 硬度(Pa) · dt 步长(s)
② 转移:去掉的部分里被粘走的那一份 = adhesion_coefficient · ΔV
     ⇒ transferred_mass = ρ · (累积的转移体积)        ★ **累积**(与 removed_volume 同口径)
③ 碎屑:留在原处的 = ΔV − 粘走的那份                   ⇒ debris_volume
④ 磨损深度:wear_depth = 累计去除体积 / 接触面积
```

- **状态量 `removed_volume` 与 `transferred_mass` 都自读自写**（累积）⇒ 磨损是**时间积分**的结果 ⇒ **tier = T2**。
- 步长 `dt` 由扩展视图给（`view.step()`）⇒ **不改扩展 C ABI**。

## 3 · 口径（★ 三条都是踩出来的）

| # | 口径 | 为什么这么定 | 踩坑记录 |
|---|---|---|---|
| ① | **输入用独立命名**（`wear_normal_force` / `wear_contact_area` / `slip_velocity`），**不接装配链的 `normal_force`** | 装配链的 `normal_force` 是「**就位力**」口径（面贴合的初始接触力），与「工作接触压力」**不是一回事** | 第一版接了 `normal_force` ⇒ 0.1 N ⇒ 磨损量小 6 个数量级 ⇒ 换成工况给定的 200 N |
| ② | **`transferred_mass` 必须累积** | 与 `removed_volume` 同口径，否则「转移了多少」与「去掉了多少」对不上 | 第一版只写本步值 ⇒ 手算核对差 6000 倍 ⇒ 已改为自读自写 |
| ③ | **步数由工况推导**（时间跨度 ÷ max_step），不写死 | 磨损是时间积分 ⇒ 步数不够 ⇒ 累计量不够 | 第一版 `steps` 写死 10 ⇒ 60 s 工况只积了 10 步的量 ⇒ 实测值正好是 1/600 |

## 4 · 边界与拒判

- `hardness ≤ 0` ⇒ `BAD_RESULT`（**不**当 0 处理 —— 那会把「没填硬度」变成「不磨损」）。
- `adhesion_coefficient ∉ [0,1]`、`wear_coefficient < 0`、`density ≤ 0` ⇒ `BAD_RESULT`。
- 无接触（法向力或滑移为零）⇒ `ΔV = 0`；`wear_contact_area ≤ 0` ⇒ `wear_depth` 写 0（无接触 ⇒ 无磨损深度）。
- ★ 本条目**不改几何**：几何随状态演化属**机制缺口** `geometry-evolution`（ADR-0064 §4 G 族）⇒ 本条目只**报量**。

## 5 · 实测与独立算式对账

实例 `wear-pair`（钢滑块在铝缸体里往复滑动：200 N · 0.5 m/s · 60 s · k=1e-4 · H=3e8 Pa · 粘附 0.3）：

| 量 | 内核算 | 独立手算 | 一致 |
|---|---|---|---|
| `removed_volume` | 2.000e-09 m³ | k·F·v·T/H = 1e-4×200×0.5×60/3e8 = 2.0e-09 m³ | ✅ |
| `wear_depth` | 2.000e-05 m | 去除体积 / 1e-4 m² = 2.0e-05 m | ✅ |
| `transferred_mass` | 4.710e-06 kg | 0.3×7850×2e-9 = 4.71e-06 kg | ✅ |

⇒ 三条判据（磨损深度 ≤ 50 µm · 去除体积在预算内 · 转移质量在预算内）**全成立**。

## 6 · 诚实边界

- ★ **无逐字权威出处**：Archard 磨损律是**经典工程模型**，本仓库没有第三方逐字出处 ⇒ 目录里 `authority = null` ⇒ 计入「无独立权威出处」那一栏（**不是**「已对拍」）。
- `k`（磨损系数）是**材料对与工况的强依赖量**（干摩擦/润滑/磨粒介入差几个数量级）⇒ 实例里的 `k=1e-4` 是**磨粒介入工况**的取值，不是通用值 ⇒ 用它做外推要特别小心。
- 本条目只处理**接触面**的材料去除；**切削/烧蚀**（激光）虽然也归 A 族，但它的能量→去除关系是另一条律（`le.laser_cut` 已有）⇒ 两者的**去除机理不同** ⇒ 本条目不替代它。
