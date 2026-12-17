# 两个不规则物体的物理建模例子（2026-12-17）

> **这两个例子不属任何交付设备** ⇒ 放在 `apps/benchmark/experiments/` 下，**不污染四台交付包**，
> 但用的是**同一套契约**（成员 / 成员对 / 谓词 / 读集写集 / 判据）⇒ **能被内核真跑**。

| 模型 | 文件 | 状态 |
|---|---|---|
| ① 螺丝螺母（M8 螺栓 + 螺母） | `bolt-nut.space.json` | ✅ **5 条判据全成立** |
| ② 人形海绵（垫 + 压上去的物体） | `sponge.space.json` | ✅ **1 条判据成立**；吸水性**库里没有**；磨损已由 `mat.removal` 部分覆盖 |
| ③ 磨损副（钢滑块 ⇄ 铝缸体，往复滑动） | `wear-pair.space.json` | ✅ **3 条判据成立**，三个量与**独立手算逐位一致** |
| ④ 铅笔划痕（铅芯恒定夹持在纸上） | `pencil-scratch.space.json` | ✅ **2 条判据成立**，残余应变/应力与**独立手算逐位一致** |

**跑法**（每条判据一个 request ⇒ 每条判据留一份独立信封）：

```bash
cd /simspace-root/projects/simspace
for f in apps/benchmark/experiments/contact-models/*.request.json; do
  kernel-rs/target/release/simspace-kernel --request "$f" --envelope > /tmp/out.json
done
```

重新生成（改参数后）：`python3 apps/benchmark/experiments/contact-models/make_models.py`

---

## 1 · 螺丝螺母：三个需求分别落在哪

| 用户需求 | 在框架里怎么表达 | 落到哪个量 | 实测 |
|---|---|---|---|
| **摩擦力** | `asm.friction`：接触时取目标摩擦系数 + **累计滑移**（自读自写 ⇒ 有记忆） | `friction_coeff` · `slip` | **μ = 0.15**（钢-钢油润滑） |
| **刚性** | **不给柔性自由度** ⇒ 位置方程里螺杆/螺母是刚体 ⇒ 「刚性」不是某个模型，而是**没有形变自由度**这个事实 | — | — |
| **微弱形变** | 形变发生在**接触层**（螺纹牙的接触变形）⇒ `contact.stiffness` 给出接触刚度 k，`conf.formula` 给出 δ = F/k | `contact_stiffness` · `thread_deflection` | **k = 3.556e9 N/m** · **δ = 3.09 µm** |

**参数出处**（全部写进空间定义，不藏在代码里）：
M8×1.25 · 6g 配合 · **8.8 级**（拧紧力矩 12.5 N·m ⇒ 预紧力 **11 kN**）· S45C（E = 206 GPa, ν = 0.3）·
牙顶圆弧 r = 0.1372·P（ISO 68-1 基本三角形 H = 0.866P）· 啮合长度 **20 mm** · 钢-钢油润滑 μ = 0.15。

### 跑出来的 5 条判据（全成立）

| 判据 | 量 | 值 | 阈值 | 裕度 |
|---|---|---|---|---|
| `thread_seat_within_tolerance` | `gap` | 3.33e-10 m | ≤ 1e-5 m | 1.0e-5 |
| `friction_within_design` | `friction_coeff` | 0.15 | ≤ 0.20 | 0.05 |
| `contact_stiffness_above_min` | `contact_stiffness` | **3.5559e9 N/m** | ≥ 1e9 N/m | 2.56e9 |
| `preload_force_in_range` | `contact_force` | 11 000 N | 8 000–14 000 N | 3 000 |
| `thread_elastic_deflection_ok` | `thread_deflection` | **3.093e-6 m** | ≤ 1e-5 m | 6.91e-6 |

★ **两个关键量都有独立算式互相对上**（不是同一个公式自证）：

```
k  = π·E′·L/2 = π·(206e9/(2·(1−0.3²)))·0.02/2 = 3.556e9 N/m   ← 手算
k  = 3.55587e9 N/m                                        ← 内核算
δ  = F/k = 11000/3.5559e9 = 3.093e-6 m                    ← 两边一致
```

---

## 2 · 人形海绵：三个需求里，**只有一个现在能做**

| 用户需求 | 现状 | 依据 |
|---|---|---|
| **弹性** | ✅ 用 `mech.spring` 表达（线性可恢复）：等效刚度 k + 当前厚度 + 自由厚度 ⇒ 压 2 mm 得 **80 N** | 邵氏 A30 ⇒ 等效刚度 4e4 N/m（量级） |
| **磨损** | ⚠️ **已部分覆盖**：`mat.removal@1.0`（Archard 去除 + 粘附转移 + 碎屑 + 磨损深度）⇒ 见 §4 与 [`mat-removal.md`](../../../../docs/design/model-library/mat-removal.md) | 2026-12-17 落地 |
| **吸水性 / 透气性** | ❌ **库里没有** ⇒ 见 §4 的 `mat.sorption` 规格 | 同上 |

**为什么海绵只能做到弹性这一步**：框架的成员几何是**静态**的（网格/尺寸在定义里定死）⇒
磨损会**改变形状**、吸水会**改变材料** ⇒ 要表达它们，框架需要「几何/材料随状态演化」的能力 ⇒
这是**机制级缺口**（见 §4 末尾），不是补一条模型就够。

---

## 3 · 建模时踩到的四件事（都是框架的真实约束，踩了才知道）

1. **库里的装配链把角色名写死了**：`asm.preload` 实测报「成员对里没有 `part_role=plate` 的成员」
   ⇒ 螺母只能标成 `plate` 角色才能跑 ⇒ ★ `part_role` 是**角色**不是类别
   ⇒ **螺纹连接其实需要专用条目**（§4 的 `asm.thread_pair`）。
2. **`settings.contact` 是单挂载点**：装配链要用 `asm.contact` ⇒ **L3 的 `le.hertz_contact` 挂不进来**
   ⇒ 「螺纹牙接触压力」这条判据在本例拿不到输出（登记为框架限制）。
3. **属性只读、变量可写**：把 `pad_gap` 声明成属性 ⇒ 函数写它被拒（`ATTRIBUTE_WRITE`）；
   声明成**变量**又要求**必须有写者**（`NO_WRITER`）⇒ ⇒ 想让某个量被函数写，它就得是「有写者的变量」。
4. **声明式公式没有时间源**：`conf.formula` 读不到 `t`（报「公式要读的量 elapsed_time@pair 没在读集里」）
   ⇒ ⇒ 「随时间加载/卸载曲线」这条（弹性恢复、滞回、疲劳）**现在做不了**。

---

## 3.5 · ③ 磨损副（`mat.removal` 的实例）—— 2026-12-17 落地

钢滑块在铝缸体里往复滑动：200 N · 0.5 m/s · 60 s · k=1e-4 · H=3e8 Pa · 粘附系数 0.3。

| 量 | 内核算 | 独立手算 | 一致 |
|---|---|---|---|
| `removed_volume` | 2.000e-09 m³ | k·F·v·T/H = 2.0e-09 m³ | ✅ |
| `wear_depth` | 2.000e-05 m | 去除体积 / 1e-4 m² = 2.0e-05 m | ✅ |
| `transferred_mass` | 4.710e-06 kg | 0.3×7850×2e-9 = 4.71e-06 kg | ✅ |

⇒ 三条判据（磨损深度 ≤ 50 µm · 去除体积在预算内 · 转移质量在预算内）**全成立**。
⇒ ★ **踩了三个坑（都已修，详见 `mat-removal.md` §3）**：① 输入必须**独立命名**
（不接装配链的 `normal_force` —— 那是「就位力」口径，混用会让量级差 6 个数量级）
② `transferred_mass` 必须**累积**（否则与 `removed_volume` 对不上）③ 步数必须**按工况推导**（写死 10 步 ⇒ 60 s 工况只积了 1/600 的量）。

## 3.6 · ④ 铅笔划痕（`mat.constitutive` 的实例）—— 2026-12-17 落地

铅芯**恒定夹持**在纸上 60 s：ε=1.1e-3 · E=1e10 Pa · σy=1e7 Pa · H=1e10 Pa。

| 量 | 内核算 | 独立手算 | 一致 |
|---|---|---|---|
| `plastic_strain`（残余） | 1.000e-04 | 平衡点 εp = ε − σy/E = **1.0e-4** | ✅ |
| `stress` | 1.000e+07 Pa | E(ε − εp) = **1e7 Pa**（= 屈服值） | ✅ |

⇒ 物理自洽：**恒定夹持下塑性流动一直进行到「应力降到屈服值」为止**（硬化与蠕变平衡）。
⇒ ★ 实现时补了一条**物理边界**：恒定夹持下塑性流动是**无界的**（蠕变）⇒ 不钳制的话
`εp` 会超过总应变 `ε` ⇒ 应力反号 ⇒ ⇒ **钳制 `εp ≤ ε`**（材料压到零应变就不能再流）。

## 4 · 要补什么（三个新模型条目 + 一个机制级缺口）

详见 [`docs/design/model-library/irregular-body-modeling.md`](../../../../docs/design/model-library/irregular-body-modeling.md)：

| 条目 | 干什么 | 粒度 | 关键读/写集 |
|---|---|---|---|
| `asm.thread_pair@1.0` | 螺纹连接专用：旋合长度/圈数、预紧力↔拧紧力矩、**自锁**（μ·cos30° vs tanλ） | L2 | 读 `thread_pitch`/`thread_length`/`preload_torque`/`torque_coef`/`target_friction`；写 `axial_preload`/`thread_moment`/`self_lock_margin` |
| `mat.wear@1.0` | Archard 磨损：V̇ = k·F·v/H ⇒ 材料去除 ⇒ 尺寸变化 ⇒ 影响刚度与摩擦 | L2 + T2 | 读 `normal_force`/`slip_velocity`/`hardness`/`wear_coefficient`；写 `wear_volume`/`wear_depth`/`contact_size_change` |
| `mat.sorption@1.0` | 吸湿/透气：含湿量状态 ⇒ 质量↑模量↓；达西渗流 ⇒ 湿交换 | T2 | 读 `moisture_gradient`/`permeability`/`saturation_capacity`/`temperature`；写 `moisture_content`/`absorbed_mass`/`effective_modulus`/`vapor_flux` |

★ **机制级缺口（新发现）**：「**几何随状态演化**」—— 磨损与软化都要更新成员的几何/材料，
而框架目前 `members[].attrs.geometry` 是**静态**的 ⇒ 需要一条「派生几何随状态更新」的机制
（与 D-5 的互补接触是**两件事**，别混）。

---

## 5 · 诚实边界

- 这里的「物理」**都是闭式/一维近似**：螺纹是**线接触 Hertz**（牙顶圆弧），
  不是真螺纹副的多点接触载荷分布；海绵是**线性弹簧**，不是超弹性本构（Mooney-Rivlin）。
- 螺纹预紧力是**设计输入**（拧紧力矩给），不是由接触链回算的 ⇒ 两个口径**不混用**
  （装配链的 `preload_force` 是「面贴合就位力」）。
- 这些例子**不构成四台交付设备的结论**，只是「机制怎么用」的示范。
