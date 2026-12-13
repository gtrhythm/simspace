# 声明式公式律 · `law.material_energy@1.0`(定义语言第一个真实用例)

> **状态**:现行(2026-12-08/09 · `cargo test` 全绿 67/67)。
> **一句话**:把 `le.laser_cut@1.0`(MODEL.md §2.6)的**刻深与能量密度解析律**改写成
> "公式放空间(字符串属性)+ 参数放属性(带量纲)+ `formula.rs` 求值器求值"的形态
> ⇒ 定义语言从"有能力没案例"变成"有案例、有对拍、有机检"。

## 1 · 律与参数表

出处:**MODEL.md §2.6 `le.laser_cut@1.0`**(语义权威);参数含义同表。声明落在
`apps/laser-engraver/space/le-material-law.json`(新文件,不碰 `le-engraver.json`)。

| # | 属性(公式串) | 公式 | 结果量纲 |
|---|---|---|---|
| ① | `law_energy_density_expr` | `beam_power * absorbance / (feed_rate * beam_dia)` | J/m² |
| ② | `law_mark_depth_expr` | `min(thickness, thickness * energy_density / engrave_energy)` | m |
| ③ | `law_kerf_expr` | `beam_dia * kerf_factor * sqrt(max(0, energy_density / cut_energy))` | m |

参数(全部带量纲的属性):`beam_power[W]` · `absorbance[1]` · `feed_rate[m/s]` ·
`beam_dia[m]` · `thickness[m]` · `engrave_energy[J/m²]` · `cut_energy[J/m²]` · `kerf_factor[1]`。
求值顺序 = 依赖序(①→②→③);结果以**语义名**写回作用域(`energy_density` / `mark_depth` / `kerf`)
⇒ 后续公式直接引用语义名。

**示例工作点**(空间里逐属性登记,数值 = 工程值 **derived**,出处待核):
`beam_power=25W · absorbance=0.85 · feed_rate=0.05m/s · beam_dia=0.2mm · thickness=3mm ·
engrave_energy=3e7 J/m² · cut_energy=2e7 J/m² · kerf_factor=1.3`
⇒ `energy_density = 25·0.85/(0.05·2e-4) = 2.125e7 J/m²`;
`mark_depth = 3mm · min(1, 2.125/3) ≈ 2.125 mm`。

## 2 · 为什么"公式放空间、参数放属性"是"简单表达"的形态

1. **空间 = 真源**:公式是这台机器的**材料响应声明**,归属这台机器 ⇒ 放空间(和几何/判据同级);
   参数是**逐件可覆盖的量** ⇒ 带量纲属性(loader 的量纲机制原生接管:DIMENSION_MISMATCH 装载期报)。
2. **纯函数**:`formula.rs` 无赋值/无条件/无循环 ⇒ 一条公式 = 一个纯数值映射;
   依赖序显式列出(①→②→③),结果写回作用域 ⇒ 多步律也是纯的。
3. **零 loader 改动**:公式串本来就是合法的字符串属性值;求值器(`models/declared_law.rs`)
   只读属性 ⇒ 不碰装载两阶段、不碰扩展 C ABI、不新增系统概念。
4. **绑定约定(明确写死)**:**属性名即公式变量名**;输出以语义名写回
   (`energy_density` 等),后续公式引用语义名 —— 无隐式重命名、无前缀魔法。

## 3 · 与 `le.laser_cut`(行为实现版)的关系

| | `le.laser_cut@1.0`(le_v1) | `law.material_energy@1.0`(声明式) |
|---|---|---|
| 形态 | 运行期行为(读写槽、依赖图、`beam_power` 吃 `le.laser_heat` 热降额) | 纯函数求值(装载期/离线,无槽无依赖图) |
| 语义 | MODEL.md §2.6 ①–④ | ①②③ 同式(④ 见 §4 缺口) |
| 量纲 | 槽值不查量纲(实现层) | `formula.rs` 装载期量纲分析(错 = 报错不给数) |

**交叉校核(cross-check,非独立权威)**:单测 `cross_check_against_le_laser_cut_semantics`
用三个工作点(刻深不足支/中间支/全切深支)把两条路逐位对比(容差 1e-12 相对):
能量密度与刻深**全一致**。权威出处 = MODEL.md §2.6 语义文本 + le_v1 实现
(`kernel-rs/src/le_v1.rs::simspace_fx_le_laser_cut`),本模块的参考实现是对该语义的直译。

## 4 · 明确不支持(诚实边界)

1. **`min(1, E/E_e)` 的字面形式不可声明**:`1` 无量纲而比值是 J/m² ⇒ `formula.rs` 的
   `min` 要求 `same_dim` ⇒ 报错(按设计)。声明用 `min(thickness, thickness·E/E_e)`
   等价改写(derived;thickness>0 恒成立 ⇒ 逐位等价)。
2. **依赖历史的退化律不支持**(纯函数,无状态):如"逐刀热积累导致的刻深衰减"
   (上一刀的输出是这一刀的输入)—— 需要 members 级历史量,超出表达式语言。
3. **温度相关模量不支持**:E(T)、吸收率 α(T) 需要把 T 当输入并查表/分段 ——
   `formula.rs` 无查表/无条件分支 ⇒ 不声明(留实现版)。
4. **`engrave_res = max(beam_dia, kerf)` 未声明**:它引用 kerf 律的输出,本身可声明
   (`max(beam_dia, kerf)`,同量纲 ✓)—— 本批只声明了三条主律,res 留给下一个用例
   (登记为"可扩展",不是缺口)。
5. **示例参数数值是 derived**:absorbance 0.85、engrave/cut_energy 3e7/2e7 J/m² 等
   是**工程量级示例**(与 MODEL.md 的参数表口径一致),**不是实测权威值** ⇒ 真要下单
   须按钢种查权威材料表(出处待核,显式登记)。

## 5 · formula.rs 能力缺口(实测,如实报告)

| 缺口 | 影响 | 现状约定 |
|---|---|---|
| 无量纲字面量与带量纲量混写(`min(1, E/E_e)`) | 拒绝(same_dim) | 用等价改写(§4.1);**不改 min 语义** |
| 量纲文本不化简(`((m)·(1))·(1)`) | 证据可读性差 | 机检用**指数向量**判等,不用文本 |
| 无查表/分段/条件 | 温度律、材料表律不可声明 | 留实现版(§4.3) |
| 无"属性名→变量名"重命名机制 | 输出名与属性名两套 | 约定 = EXPR_ORDER 的三元组显式写死(§2.4) |

(注:早先判断"kerf 律的 sqrt(J/m²) 奇次幂开不了方"是**误判** —— sqrt 吃的是
**比值** `E/cut_energy`,同为 J/m² ⇒ 无量纲 ⇒ 量纲链通,kerf 律可声明;
测试 ④ 断言其结果量纲 = m。修正记录在此,不掩盖。)

## 6 · 验证与接线状态

* `cargo test --manifest-path kernel-rs/Cargo.toml --release`:**67/67 全绿**
  (新增 `declared_law` 4 测试:cross-check · 量纲 m + 不合报错 · 非法公式/未知变量报错 · kerf 量纲 = m)。
* 装载验证(loader ① 判据 PASS):
  `kernel-rs/target/release/definition_check --space apps/laser-engraver/space/le-material-law.json --variants <空目录>`
  ⇒ "① PASS 空间定义本身可装载(loader::load_space)· 成员 1 · 量 17"。
  (③a "导出链路"判 FAIL 属**预期**:该空间 0 函数,本就不是 `laser_export` 的运行体;④⑥ WARN 为口径说明。)
* **待 Lead 接线**:① `kernel-rs/src/fixtures.rs` 注册行
  `LibraryEntry { id: "law.material_energy", version: "1.0", … }`
  + fx 表接线(照 `("le.laser_cut","1.0",…)` 两处先例);
  ② `kernel-rs/src/lib.rs` 若有模型库 re-export 清单则补 `declared_law`
  (`models/mod.rs` 的 `pub mod declared_law;` 已就位)。
