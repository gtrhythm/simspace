# 材质 DSL —— 程序化外观的可生成、可 lint、可测试、可跨后端的描述语言

> **状态**：**讨论稿**（2026-11-21）。**不是真源**，**不新增任何系统概念**。
> 真源在 [`../SPACE.md`](../SPACE.md) · [`../REQUIREMENTS.md`](../REQUIREMENTS.md)（R1–R7 · B-1…B-6 · SP-41…SP-47）· [`../CASES.md`](../CASES.md) · [`../LESSONS.md`](../LESSONS.md)。
> 推论坐标：本文把 [render-handoff-and-robustness.md](./render-handoff-and-robustness.md)（交接契约 · 不变量 I1–I7）· [engine-rendering-and-curriculum.md](./engine-rendering-and-curriculum.md)（引擎只当渲染后端 · E1–E3）· [visual-binding-spec.md](./visual-binding-spec.md)（可反查 · decorative）· [c-prime-rasterizer-feasibility.md](./c-prime-rasterizer-feasibility.md)（真实度旋钮顺序）里**已经拍板的结论**写成**可施工的规格**。
> 现状参照：程序化纹理的现有实现在 [`../../renderkit/src/tex.rs`](../../renderkit/src/tex.rs)（棋盘 / 条纹 / 渐变 / 同心圆 / 拉丝 / 木纹 / 六角 / 冲孔，零外部资源、纯函数、确定性）。
>
> **一句话**：**材质不是代码，也不是图，是一份数据。** 这份数据要能被模型生成、被机器 lint、被断言检验、并被多个后端读出同样的外观（C′ 自写求值 + 任何读 MaterialX 的后端）。

---

## 目录

- [0. 这份文档在做什么](#0-这份文档在做什么)
- [1. 问题陈述](#1-问题陈述)
- [2. 设计目标与非目标](#2-设计目标与非目标)
- [3. 材质的五层结构](#3-材质的五层结构)
- [4. 文件格式 `material-dsl/1.0`](#4-文件格式-material-dsl10)
- [5. 结构层：图层与图案](#5-结构层图层与图案)
- [6. 表面层：PBR 参数](#6-表面层pbr-参数)
- [7. 演化层：状态驱动的"脏"（I1 接口）](#7-演化层状态驱动的脏i1-接口)
- [8. 残差层：贴图/学习残差（I2 缝）](#8-残差层贴图学习残差i2-缝)
- [9. 环境层：HDRI / 程序化环境（I4 缝）](#9-环境层hdri--程序化环境i4-缝)
- [10. 确定性规则](#10-确定性规则)
- [11. 指令预算与 lint](#11-指令预算与-lint)
- [12. 可机检断言](#12-可机检断言)
- [13. 与现有仓库的迁移路径](#13-与现有仓库的迁移路径)
- [14. 纪律红线](#14-纪律红线)
- [15. 反例库](#15-反例库)
- [16. 落地清单与验收](#16-落地清单与验收)
- [17. 待人拍板](#17-待人拍板)
- [附录 A：完整样例](#附录-a完整样例)
- [附录 B：与 `cprime_tex.rs` 的对应表](#附录-b与-cprime_texrs-的对应表)
- [附录 C：术语中英对照](#附录-c术语中英对照)

---

## 0. 这份文档在做什么

**背景一句话**：现在程序化材质是**硬编码的 Rust 函数**（`cprime_tex.rs` 里的 `enum Texture`）。这在"人写一次、人调一次"的世界里没问题；但它**不能被模型生成**（模型写不出 Rust 的自由格式代码而不破坏确定性）、**不能被 lint**（没有成本模型）、**不能被跨后端读**（Blender/UE 读不了 Rust）。

**本文给出的东西**：一份**受限、结构化、确定性**的材质描述语言（DSL），使得：

| 目标 | 怎么达成 |
|---|---|
| 模型能生成 | 词汇表**封闭且小**（12 个图案 + 4 个噪声函数 + 有限参数）；生成器只能填参数与组合图层 |
| 机器能 lint | 每个图案有**成本模型**（指令数估算）⇒ 可以判"太贵" |
| 机器能测 | 材质可带**自证断言**（方向一致性、周期一致性、值域…） |
| 多后端同源 | DSL → **MaterialX**(中间表示)→ ①自写求值器/烘焙器(证据轨)②任意读 MaterialX 的后端(展示轨)；**同一份 DSL、同一份种子** |
| 未来可插 | **残差层（I2）与环境层（I4）两个缝现在就留**（§8、§9） |
| 演化可插 | **演化层（I1）现在就定义接口**，状态归属问题在 [stateful-soiling-minimal-proposition.md](./stateful-soiling-minimal-proposition.md) 单独处理 |

### 0.1 修订记录（实现时改了什么，为什么）

> 规格是**推论**；实现会反过来改规格。**改动必须留痕**（LESSONS §6 的纪律）。

| # | 原来写的 | 实现时改成 | 为什么 |
|---|---|---|---|
| R1 | 图案参数用 `period`（格距·米） | **`density`（每米多少格·1/m）** | 旧实现用的是"每米多少格"；`period` 要做倒数换算 ⇒ 浮点**不再逐位一致** ⇒ 迁移无法机器证明。改用同一个量 ⇒ **零误差** |
| R2 | 表面层只有 `base_color` | 加 **`base_color_b`** | 既有图案在**两色之间**混合；没有第二色就没法**逐字节**迁移 |
| R3 | 材质与装配件的绑定没定义 | 加 **`bindings: [part_id…]`** | 一个材质文件可绑多个件（也允许一件一文件） |
| R4 | 断言写在材质里（位置未定） | 顶层 **`assertions: [...]`** | 顶层字段才能被 lint 与校验器**统一处理**（不许藏在图案参数里） |
| R5 | 图案参数表含 `direction`/`jitter` 等 | **收窄成实际实现的那几个**（`density` + `scratch_density` / `rings_per_cell` / `cell_ratio` / `hole_ratio` / `octaves` / `seed`） | 参数表**封闭**且与实现**一一对应** ⇒ 迁移与断言都能落地 |
| R6 | 多层结构 | **只支持单层**（多层 → 明确拒收 `UNSUPPORTED_MULTI_LAYER`） | 半吊子的多层合成会让"逐字节一致"变成谎言；先拒收，后实现 |

**本文不做的事**：

| 不做 | 为什么 |
|---|---|
| 不定义"怎样生成材质"的模型流程 | 那是工具层的事，且有 reward hacking 风险（另文） |
| 不引入"外观"这个系统概念 | 材质是**只读属性**（SP-41）+ 观测侧旋钮（SP-55） |
| 不定义演化状态存哪 | 见 §7 与配套文档（这是**待拍板**项，本文只定接口） |
| 不写实现代码 | 本文是规格；实现由人另行排期 |
| 不改空间定义格式 | 材质挂**视觉映射表**（SP-55 口径），不进空间定义 |

---

## 1. 问题陈述

### 1.1 三种材质承载方式的对比

| 方式 | 例子 | 可生成 | 可 lint | 可跨后端 | 可复现 | 体积 |
|---|---|---|---|---|---|---|
| **硬编码代码** | 现状 `cprime_tex.rs` | ❌ 模型写不出保证确定性的自由代码 | ❌ 无成本模型 | ❌ 只有 C′ 能读 | ✅ | 代码量 |
| **贴图文件** | PNG / EXR | ⚠️ 模型能"画"但不能"参数化" | ❌ 只能查体积/直方图 | ✅ | ⚠️ 受解码/采样/驱动影响 | MB～GB |
| **DSL（本文）** | `material-dsl/1.0` | ✅ 词汇封闭、只填参数 | ✅ 每图案有成本 | ✅ 三后端读同一份 | ✅ 整数哈希 + 定点 | KB |

### 1.2 为什么"封闭词汇表"是关键

模型能写好程序化材质的前提不是"模型很聪明"，而是**问题被约束成了填空**：

| 不封闭（自由代码） | 封闭（DSL） |
|---|---|
| 模型可以引入随机源、时间源、浮点哈希、递归、动态分配 | **不可能** —— 词汇表里没有这些 |
| 成本不可知（20 层 FBM 谁知道多贵） | **可知** —— 每个图案有成本模型 |
| 跨后端翻译靠人肉 | **可机械翻译** —— 图案 → 后端节点 |
| 一次生成一批风格混乱的材质 | **共享结构**，风格差异来自参数 |

⇒ **DSL 的价值不在"表达力"，在"约束力"。** 这一点与框架的第一性是一致的（表达力与可信度是两件事，R3）。

---

## 2. 设计目标与非目标

### 2.1 目标（G）

| # | 目标 | 验收 |
|---|---|---|
| G1 | 同一份 DSL，在 C′ 与外部后端上给出**同一外观**（允许各自后端的采样差异，但结构一致） | 多后端同参数渲染的结构比对（层序、图案相位、方向） |
| G2 | 同一份 DSL + 同一份种子 ⇒ **逐字节可复现**（C′ 侧） | 两次渲染 diff = 0 |
| G3 | 每份材质有**可计算的成本** | lint 输出估算指令数 |
| G4 | 每份材质可带**自证断言**并可机检 | 断言跑全绿 |
| G5 | 模型只能填参数/组合图层 ⇒ **不可能破坏确定性** | 生成的 DSL 通过校验器（无未知字段、无非法值） |
| G6 | 未来可插入**贴图残差**与**程序化环境**而不改结构 | §8/§9 的槽位现在就有 |
| G7 | 材质是**只读属性**，换材质不动物理结论 | 判定记录逐字段不变（SP-46） |

### 2.2 非目标（N）

| # | 不做 | 为什么 |
|---|---|---|
| N1 | 不做通用着色语言（GLSL/HLSL/OSL） | 自由代码 = 不可 lint = 回到老问题 |
| N2 | 不做节点图/可视化编辑 | 那是工具层的事；DSL 是**序列化结果**，不是**编辑格式** |
| N3 | 不做 UV 展开 | 程序化默认用**盒投影/三平面投影**；UV 只在资产提供时用（§5.3） |
| N4 | 不做光谱/色散/次表面（第一版） | 复杂度爆炸；留 `extensions` 命名空间 |
| N5 | 不定义演化状态的**归属** | 另文（§7.4 引用） |
| N6 | 不定义"好看"的判据 | 美观不进判定（§14） |

---

## 3. 材质的五层结构

一份材质 = **五个可独立缺省的层**。层是**有序**的（求值顺序固定 ⇒ 确定性）。

```
┌──────────────────────────────────────────────────────────────┐
│ 第 5 层  environment   环境(光)                              │  ← 场景级,不放进材质
├──────────────────────────────────────────────────────────────┤
│ 第 4 层  residual      残差(贴图/学习残差)   ← I2 缝,现在空   │
├──────────────────────────────────────────────────────────────┤
│ 第 3 层  evolution     演化(状态驱动的脏/磨) ← I1 接口,现在空 │
├──────────────────────────────────────────────────────────────┤
│ 第 2 层  surface       表面(PBR 参数 + 表面级图案调制)        │
├──────────────────────────────────────────────────────────────┤
│ 第 1 层  structure     结构(几何级图案: 拉丝/冲孔/木纹/…)     │
└──────────────────────────────────────────────────────────────┘
```

**求值管线（固定顺序，C′ 与后端一致）**：

```
1. 取坐标   p ← 投影(world/object/box/triplanar/uv)
2. structure: 逐层求值 ⇒ (albedo0, rough0, normal_field)
3. evolution: 取 soiling 通道值 ⇒ (albedo1, rough1)      ← 状态驱动
4. surface:  合成 PBR 参数(base_color, metallic, roughness, normal…)
5. residual: 叠加残差(强度/模式)                        ← 数据驱动
6. environment: 不在材质里,由渲染器读场景环境
```

> **为什么 environment 不放进材质**：环境是**场景级**的（一次 HDRI 照亮所有件），不是材质属性。放进材质会造成 N 份重复声明与不一致。材质可以**引用**环境（如"镜面件要更亮的 IBL"），但环境本体在场景。

---

## 4. 文件格式 `material-dsl/1.0`

### 4.1 顶层字段表

| 字段 | 类型 | 必需 | 含义与约束 |
|---|---|---|---|
| `format` | string | 必需 | 恒为 `"material-dsl/1.0"`；不认识 ⇒ 拒绝（与 FHC-1 的 R-401 同款口径） |
| `id` | string | 必需 | 材质标识（**资产层键**，形状 `asset://<ns>/<name>`）；必须与资产清单里的 `asset_id` **字面相等**；被 `material_ref` 直接引用 |
| `version` | string | 必需 | 语义版本（如 `"1.0.0"`）；**改结构语义必须升版本** |
| `base` | object | 必需 | 表面层基线（PBR），见 §6 |
| `structure` | object | 可选 | 结构层，见 §5；缺省 = 无结构图案 |
| `evolution` | object | 可选 | 演化层，见 §7；缺省 = 无演化 |
| `residual` | object | 可选 | 残差层，见 §8；缺省 = 无残差 |
| `bindings` | array<string> | 必需¹ | 这个材质绑到哪些装配件（`part_id`）；¹ 目前必须非空（否则"材质没有主人"） |
| `assertions` | array<object> | 可选 | 自证断言（§12）；**顶层字段**，不许藏进图案参数 |
| `notes` | array<string> | 可选 | 人写的说明（**不影响渲染**） |
| `provenance` | object | 必需 | 出处，见 §4.3 |
| `x-<name>` | any | 可选 | 扩展命名空间；**接受但忽略**，且必须记进 `unknown_fields`（对齐 FHC-1 的 R-406） |

### 4.2 示例（最小完整材质）

```json
{
  "format": "material-dsl/1.0",
  "id": "asset://mat/alu.brushed.standard",
  "version": "1.0.0",
  "base": {
    "base_color": [0.50, 0.51, 0.53],
    "metallic": 1.0,
    "roughness": 0.42
  },
  "structure": {
    "layers": [
      {
        "id": "brush",
        "pattern": "brushed",
        "coords": "box",
        "params": {
          "period": 0.00035,
          "amplitude": 0.06,
          "direction": [1, 0, 0]
        }
      }
    ]
  },
  "provenance": {
    "kind": "procedural",
    "source": { "id": "procedural", "version": "1.0" },
    "license": "CC0-1.0",
    "author": "human",
    "created": "2026-11-21",
    "note": "铝型材出厂拉丝面:拉丝方向沿型材长轴"
  }
}
```

### 4.3 `provenance`（出处）

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `kind` | string | 必需 | `procedural` / `authored`（人写 DSL）/ `model_generated` / `derived`（从别的材质派生）/ `scanned`（真人扫描） |
| `source` | object | 必需 | `{id, version}`，沿用既有写法（与 `visual-map.json` 的 `source` 同款） |
| `license` | string | 必需 | SPDX 标识（如 `CC0-1.0` / `CC-BY-4.0` / `LicenseRef-Proprietary`） |
| `author` | string | 必需 | `human` / `model:<model-id>` / `scan:<source>` |
| `created` | string | 必需 | ISO 日期 |
| `generator` | object | 可选 | `kind=model_generated` 时**必需**：`{model, prompt_digest, judge_version, iteration_budget, iterations_used}` |
| `parent` | string | 可选 | `derived` 时必需：父材质 id |
| `note` | string | 可选 | 说明 |

> **`kind=model_generated` 的额外要求**：必须写 `generator`，否则**拒收**。理由：模型生成的材质必须能回答"谁生成、怎么评的、花了多少预算"，否则无法追责也无法复现。

### 4.4 校验器的十类拒绝理由（与错误对象一致）

对齐 [render-handoff-and-robustness.md](./render-handoff-and-robustness.md) §6.2 的错误 schema：

| `code` | 触发 |
|---|---|
| `UNSUPPORTED_FORMAT` | `format` 不认识 |
| `MISSING_FIELD` | 缺必需字段 |
| `TYPE_ERROR` | 类型错 |
| `UNKNOWN_PATTERN` | 图案名不在词汇表 |
| `UNKNOWN_PARAM` | 图案参数不在该图案的参数表 |
| `PARAM_OUT_OF_RANGE` | 参数越界（如 `period ≤ 0`） |
| `DIRECTION_NOT_UNIT` | 方向向量非单位或零 |
| `BUDGET_EXCEEDED` | 估算指令数超上限 |
| `ASSERTION_FAILED` | 自证断言不成立 |
| `PROVENANCE_INCOMPLETE` | `kind=model_generated` 缺 `generator` 等 |

---

## 5. 结构层：图层与图案

### 5.1 图层（layer）

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `id` | string | 必需 | 层内唯一 |
| `pattern` | string | 必需 | 图案名（封闭词汇表，§5.2） |
| `coords` | string | 必需 | 坐标空间：`world` / `object` / `box` / `triplanar` / `uv` |
| `params` | object | 必需 | 图案参数（**逐图案封闭**，§5.3） |
| `blend` | string | 可选 | 与下层的合成方式：`replace`（缺省） / `multiply` / `add` / `mix` |
| `weight` | number | 可选 | `mix` 时的权重 0…1，缺省 1 |
| `channel` | string | 可选 | 该层作用于哪个通道：`albedo`（缺省）/ `roughness` / `normal` / `height` |

### 5.2 图案词汇表（封闭）

**几何级图案**（描述"这件东西是怎么做出来的"）：

| 图案 | 语义 | 参数（全部必填，除注明） | 成本单位 |
|---|---|---|---|
| `brushed` | 拉丝/阳极氧化纹 | `density`(1/m) `scratch_density`(每格几道划痕) | 3 |
| `perforated` | 冲孔板/蜂窝板 | `density`(1/m) `hole_ratio`(孔半径/格,0…0.5) | 4 |
| `hex` | 六角网格 | `density`(1/m) `cell_ratio` | 3 |
| `wood` | 木纹/年轮 | `density`(1/m) `rings_per_cell` | 6 |
| `checker` | 棋盘 | `density`(1/m) | 1 |
| `stripe` | 条纹 | `density`(1/m) | 1 |
| `gradient` | 渐变 | `density`(1/m) | 1 |
| `rings` | 同心圆 | `density`(1/m) | 2 |

**噪声级图案**（通用基底；参数化噪声的组合）：

| 图案 | 语义 | 参数 | 成本单位 |
|---|---|---|---|
| `value_noise` | 值噪声场 | `density`(1/m) `octaves`(1–8) `seed`(u32) | 2×octaves |
| `worley` | 蜂窝/水磨石 | `density`(1/m) `seed`(u32) | 8 |
| `fbm_ridged` | 山脊/褶皱 | `density`(1/m) `octaves` `seed` | 3×octaves |
| `curl` | 卷曲流场（做拉丝/木纹的方向扰动） | `density`(1/m) `seed` | 8 |

**总量成本** = 各层成本之和（噪声按 `octaves` 折算）。

> **封闭的意义**：模型只能从这 12 个名字里选。跨后端翻译时，每个名字都有确定的映射（§附录 B）。

### 5.3 坐标空间

| 空间 | 定义 | 用途 | 注意 |
|---|---|---|---|
| `world` | 世界坐标（米） | 跨件对齐的图案（地面标线、机床上的连续拉丝） | 依赖件位姿 ⇒ **移动的件上图案会跟着走**（这通常是对的） |
| `object` | 物体局部坐标（米） | 随件运动的图案（铭牌、丝印） | 需要每件的逆变换 |
| `box` | **盒投影**（沿法线主轴取两个世界坐标） | 默认；免 UV、免接缝 | 与 `cprime_tex.rs` 现状一致 |
| `triplanar` | 三平面加权混合 | 圆柱/球面件的连续图案 | 成本 ×3 |
| `uv` | 资产自带 UV | 只有资产提供 UV 时用 | N3：不做 UV 展开 |

> **`box` 的平局规则**必须写死（现状：`|n.x| ≥ |n.y|` 且 `|n.x| ≥ |n.z|` → 取 `(y,z)`；否则 `|n.y| ≥ |n.z|` → `(x,z)`；否则 `(x,y)`；平局按 `x > y > z`）。**这是逐字节可复现的前提之一**（§10）。

### 5.4 图层合成

```
albedo = base.base_color
for layer in structure.layers (固定顺序):
    v = eval(pattern, coords, params)          # 标量 0…1
    apply(layer.channel, v, layer.blend, layer.weight)
```

- `replace`：用图层值替换通道值；
- `multiply` / `add`：按权重混合；
- `mix`：按 `weight` 在新旧之间线性插值（定点 16 位）。
- **顺序敏感 ⇒ 层的顺序即语义** ⇒ 校验器必须**保留层序**（不得重排、不得按 id 排序）。

---

## 6. 表面层：PBR 参数

### 6.1 参数表

| 字段 | 类型 | 缺省 | 含义 |
|---|---|---|---|
| `base_color` | [f64;3] | 必需 | 线性空间反照率 0…1（**不是 sRGB**；转换在渲染器色彩管理里做） |
| `base_color_b` | [f64;3] | 可选 | 图案混合的**第二色**（缺省 = 同 `base_color`）—— 既有图案在两色之间混合，迁移要**逐字节**就必须有它（修订 R2） |
| `metallic` | f64 | 0 | 0…1 —— ★ **已被 `--shading pbr` 消费**(金属度 ⇒ 漫反射减少 + 基色当 F0) |
| `roughness` | f64 | 0.5 | 0…1 —— ★ **已被 `--shading pbr` 消费**(GGX 的 α = roughness²) |
| `normal_strength` | f64 | 1 | 法线扰动强度 |
| `anisotropy` | f64 | 0 | 各向异性强度（拉丝面的高光拉伸）—— ★ **G4 已接上渲染器**(各向异性 GGX;需要**切线**⇒ 没有 UV 的面回落成各向同性) |
| `anisotropy_dir` | vec3 | ⊥ | 各向异性方向（世界坐标的单位向量）—— ★ **G4 已接上**:给了就用它当各向异性轴;没给 ⇒ 用**资产 UV 的切线** |
| `anisotropy_rotation` | f64 | 0 | 各向异性方向在**切空间**里绕法线的旋转角（弧度） |
| `ior` | f64 | 1.45 | 折射率 —— ★ **G4 已接上**(透射材质的 `F0 = ((ior−1)/(ior+1))²`;必须 ≥ 1) |
| `transmission` | f64 | 0 | 透射比例 0…1 —— ★ **G4 新增**(0 = 不透射;1 = 全透射/玻璃) |
| `clearcoat` | f64 | 0 | 清漆强度 0…1 —— ★ **G4 新增**(第二层 GGX;车漆/塑料) |
| `clearcoat_roughness` | f64 | 0.08 | 清漆的粗糙度 0.04…1 —— ★ **G4 新增** |
| `sss` | f64 | 0 | 次表面强度 0…1 —— ★ **G4 新增**(★ **近似**:屏幕空间扩散,不是真 BSSRDF) |
| `sss_radius` | f64 | 0.01 | 次表面的扩散半径（米;> 0）—— ★ **G4 新增** |
| `absorption` | [f64;3] | ⊥ | 体积吸收系数 σ_a（RGB,1/m;每个 ≥ 0）—— ★ **G4 新增**(均质介质的 Beer 定律) |
| `ao` | f64 | 1 | 烘焙式环境光遮蔽乘子 |
| `emissive` | [f64;3] | ⊥ | 自发光（**永远是 `decorative`**）—— ★ **G2 已接上渲染器**:三个 **≥ 0 且有限**的数 = **辐亮度**(可 > 1)⇒ 该件变成**真实面光源**(面积光)⇒ 路径追踪对它做**显式采样 + MIS 加权**;缺省 = 不发光 |

### 6.2 纪律

| 规则 | 理由 |
|---|---|
| `base_color` 必须是**线性** | sRGB 数值当反照率是常见错误；线性→显示的转换只发生在渲染器色彩管理里（Blender 的 AgX / UE 的色彩管理） |
| `metallic=1` 的材质 **不得**暗示任何物理属性 | 引擎文档 E3：画面暗示"这是金属" ⇒ 下游可能推断导热/电阻，而框架里**没有这个量** ⇒ 必须 `decorative` |
| 任何 `base` 参数**不得**进入判定记录 | SP-42 / B-2 |
| `emissive` 永远是 `decorative` | 自发光是纯观感 |
| ★ **`base` 段的键必须全在词汇表里**(L12) | 与图案参数表(L2)同一条纪律:"多一个键就报错"—— 不许静默丢掉渲染器不认识的字段 |
| ★ **表面层参数的值域有牙**(L13) | `transmission = 5` 这种越界必须在**校验期**被拒(不许渲出一张坏图) |

### 6.2b ★ `emissive` 的渲染侧口径(G2)

| 项 | 口径 |
|---|---|
| 取值 | 三个 **≥ 0 且有限**的数 = **辐亮度**(RGB);不是 0…1 的颜色(颜色会给出"很暗的灯") |
| 缺省 | 字段缺省 ⇒ **不发光**(旧行为逐字节不变) |
| 谁消费 | `renderkit/src/pt.rs` 的路径追踪:该件的三角面成为**发光面** ⇒ 面积光**显式采样(NEE)+ BRDF 采样的 MIS 加权** |
| 分组 | **一个件 = 一个光源组**(MIS 的光源侧密度用"总面积" ⇒ 按三角面当光源会让方差爆炸) |
| 校验 | `material_dsl validate` 报 `PARAM_OUT_OF_RANGE`(`$.base.emissive`);形态错/负数/非数 ⇒ **拒收不产出** |
| 边界 | **双面发光**(两侧都发光);**不参与光栅化的直接光**(件本身仍按漆色画);只影响**间接光与面积光直接项** |

★ 本轮**没有新增词汇**:`emissive` 早就在 §6.1 的表面层词汇表里 ⇒ 只是把它接上渲染器。

### 6.2c ★ **G4 的材质族:渲染侧口径**(2026-11-25)

> **推导**见 [`material-family-energy.md`](./material-family-energy.md)(能量账的公式 → 符号 → 判据)。

| 字段 | 缺省 | 谁消费 | 语义与边界 |
|---|---|---|---|
| `transmission` | 0 | `shade.rs::shade_pbr` + `obs.rs::apply_refraction_to_frame` | 透射比例;**透射材质没有漫反射**;折射(IOR)+ 菲涅耳反射;透射项由**屏幕空间折射**补上(玻璃后面看到的东西)⇒ 需要一遍"不画透射件"的**背景帧** |
| `ior` | 1.5 | 同上 | 折射率(≥ 1);`F0 = ((ior−1)/(ior+1))²`;**全反射** ⇒ 只剩反射 |
| `clearcoat` | 0 | `shade.rs::shade_pbr` | 第二层 GGX(`F0 = 0.04`);底层按 `(1 − F_cc)` 缩 ⇒ 能量不重复算 |
| `clearcoat_roughness` | 0.08 | 同上 | 清漆的粗糙度(0.04…1) |
| `anisotropy` | 0 | 同上 + `obs.rs::triangle_tangent` | 各向异性 GGX(`α_x = α(1+a)`、`α_y = α(1−a)`);**需要切线**:资产给了 UV ⇒ 由 UV 解出切线;没给 ⇒ **回落成各向同性** |
| `anisotropy_dir` | ⊥ | 同上 | 各向异性轴的世界坐标方向(单位向量);给了就用它,没给用 UV 切线 |
| `anisotropy_rotation` | 0 | 同上 | 在切空间里绕法线转的角(弧度) |
| `sss` | 0 | `obs.rs::apply_sss_to_frame` | ★ **近似**:屏幕空间扩散(把邻域的颜色混进来);**不是真 BSSRDF**;变化集中在轮廓 ⇒ 读起来像"边缘透光" |
| `sss_radius` | 0.01 | 同上 | 扩散半径(米)⇒ 换算成像素(按每像素多少米) |
| `absorption` | ⊥ | `obs.rs::apply_refraction_to_frame` | 介质内路程上的 Beer–Lambert 吸收(`exp(−σ_a·d)`)⇒ 染色玻璃 |

★ **场景级**的体积吸收(`--volume-absorption r,g,b`)是**旋钮**不是材质字段
  (它描述的是**场景里的大气**,不是某个件)⇒ 沿视线衰减 ⇒ 空气透视 / 雾。

★ **缺省即不变**:以上每个字段的缺省都是"关" ⇒ 既有 18 份材质**一个字节都不变**
  (机检 14d 的"证据轨不变"那条**结构性地**核对这一点)。

### 6.3 现有仓库的对应

现有 `visual-map.json` 的 `materials[]` 用的是 `color_a` / `color_b`（两色混合）+ `texture` + `uv_scale`，**没有 PBR 参数**。迁移见 §13。

---

## 7. 演化层：状态驱动的"脏"（I1 接口）

### 7.1 动机（长线 I1）

锈迹、油污、磨损边是**表面状态在时间上的积分**。本框架原生有状态、时间步、外部函数、成员变量 ⇒ "脏"可以被**演化**出来，而不是贴上去。

### 7.2 DSL 侧的接口（**只引用，不定义状态**）

```json
"evolution": {
  "channels": [
    {
      "id": "handling_oil",
      "source": "soiling.contact_history",
      "field": "wear_index",
      "channels_rgb": [0.18, 0.12, 0.05],
      "roughness_delta": 0.12,
      "coverage": 0.6,
      "params": { "rate": 1.0, "threshold": 0.15 }
    }
  ]
}
```

| 字段 | 含义 |
|---|---|
| `id` | 通道 id（材质内唯一） |
| `source` | **通道来源的命名空间**（如 `soiling.contact_history`）；取值由**演化侧**提供，DSL 只声明"我要哪个" |
| `field` | 来源里的具体标量场（如 `wear_index`） |
| `channels_rgb` | 该通道在**颜色**上的贡献（线性） |
| `roughness_delta` | 对粗糙度的贡献（可正可负） |
| `coverage` | 该通道的最大覆盖率 0…1（防止"全糊"） |
| `params` | 该通道自己的参数（速率、阈值…） |

### 7.3 语义约定

| 约定 | 说明 |
|---|---|
| **通道值是标量** | 0…1 的"脏污程度"；**空间分布由演化侧提供**（演化侧可以给标量场，DSL 只用标量接口接） |
| **演化侧缺失 ⇒ 通道取 0** | 缺通道不是错误（材质可能在静态场景用）；但必须记进帧出处的"声明消费表" |
| **演化值不改变深度/掩码** | 演化只改颜色/粗糙度 ⇒ 掩码归属不变（SP-44 的反查不受破坏） |
| **演化状态不是物理状态** | 见 §7.4 |

### 7.4 ⚠ 关键待决问题：演化状态存在哪

这是本 DSL **故意不解决**、留给配套文档的问题。三种候选：

| 方案 | 描述 | 优点 | 风险 |
|---|---|---|---|
| **S-A 物理侧状态** | 把"脏"作为成员变量放进物理状态 | 与物理同源、时间步天然对齐 | ⚠ **污染物理结论**（脏污会改变摩擦/传热 ⇒ 结论变了）⇒ **违反 R1 精神**，除非声明"脏污不影响物理"，那就纯属冗余 |
| **S-B 观测侧独立演化** | 独立的观测侧时间线，从物理状态**只读**派生 | 不污染结论；可声明"脏污仅观测" | 需要一条独立的演化线（与物理步对齐但不共用状态） |
| **S-C 纯渲染侧** | 渲染器自己演化 | 零框架改动 | 渲染器就要理解物理语义 ⇒ 违反 I1/I2 |

⇒ **本文的立场**：预留 **S-B**（观测侧独立演化），并在配套文档 [stateful-soiling-minimal-proposition.md](./stateful-soiling-minimal-proposition.md) 里给出设计与论证。**在拍板之前，S-B 的状态归属未定 ⇒ 本 DSL 的 `evolution` 段只能当作"接口预留"，不得据此实现演化功能。**

---

## 8. 残差层：贴图/学习残差（I2 缝）

```json
"residual": {
  "source": "asset://tex/detail_brushed",
  "mode": "overlay",
  "strength": 0.35,
  "scale": 220.0
}
```

| 字段 | 含义 |
|---|---|
| `source` | **资产 id 字符串**（如 `asset://tex/detail_brushed`）—— 与资产清单的 `asset_id` 同一套键；**必须能对账** |
| `mode` | `overlay` / `multiply` / `add`（`replace` 暂未实现） |
| `strength` | 0…1（**细节图的中灰 = 中性** ⇒ 强度 0 时完全不改基色） |
| `scale` | 贴图密度（每米多少格）；配合**盒投影**采样（**不需要 UV**）⇒ ★ **G3:资产给了 UV 时 `scale` 不参与**(UV 自己带尺度) |
| `roughness_strength` | 细节图的**粗糙度**通道的调制强度（0…1；缺省 0 ⇒ 不扰动） |
| `metallic_strength` | 细节图的**金属度**通道的调制强度（0…1；缺省 0 ⇒ 不扰动。**2026-11-24 落地**：`simspace-tex/1.0` 新增第四通道 `metallic`，128 = 中性 ⇒ 金属/粗糙工作流闭环） |
| `normal_strength` | 细节图的**法线**通道的扰动强度（0…2；缺省 0 ⇒ 不扰动） |

> ★ **G3(2026-11-25):贴图格式新增第五个通道 `height`** —— **专用高度图**(`128` = 中性 = 零位移),
> 只给 `--displace` 用(**不参与混色**);**没有它的老贴图回落成 albedo 亮度代理**(逐字节不变)。
> ★ 贴图的**段序固定**:`albedo | roughness | metallic | normal | height` ⇒ 加 `height` 只在**末尾**追加 ⇒ 老贴图字节不受影响。
> ★ **DSL 词汇表没有新增字段**(`height` 是**贴图格式**的事,不是材质的事)⇒ 封闭词汇表不受影响。

> ★ **实现与初稿的差异（2026-11-21，已落）**：
> `source` 从"对象（id+version）"改成**资产 id 字符串**（与资产清单的 `asset_id` 同一套键 ⇒ 解析规则只有一条）；
> `coords` / `channel` 两栏**暂未实现**（★ **G3:UV 坐标由**网格资产**决定,不由材质决定** —— 材质只说"用哪张图、怎么混")⇒ **不用假装支持**；
> `license` 不在材质里写（**许可由资产清单统一管**，材质只引用 id ⇒ 不会两处写、不会打架）。

### 8.0 ★ 实现现状（2026-11-21）

| 项 | 状态 |
|---|---|
| 细节贴图格式 `simspace-tex/1.0` | ✅ 已落（`cprime_tex.rs` 的 `DetailTexture`） |
| 渲染接入 `--texture-dir` | ✅ 已落（`asset://tex/<名字>` ⇒ `<目录>/<名字>.tex.json`；**找不到 ⇒ 报错不产出**） |
| lint（`residual` 段） | ✅ L11：`source` 必填 · `mode` ∈ {multiply, overlay, add} · `strength` ∈ 0…1 |
| 混合方式 | ✅ `multiply` / `overlay` / `add`；**中灰 = 中性** |
| 细节贴图生成器 | ✅ `tools/gen_detail_texture.py`（程序化 · 可复现 · 零许可） |
| 贴图**五通道**(G3) | ✅ `albedo` / `roughness` / `metallic` / `normal`（切空间法线）/ ★ **`height`**（专用高度图 · 128 = 中性 = 零位移）；贴图格式 `simspace-tex/1.0` 的头里声明 `channels`，体按 `albedo → roughness → metallic → normal → height` 排（后三个可选，缺省无；128 = 中性。**2026-11-24 落 metallic · 2026-11-25 落 height**） |
| **UV 映射**(G3) | ✅ 网格资产可选 `uvs[]`(+ `triangle_uvs[]`)⇒ 细节层按**插值 UV** 采样（真映射）；**没有 ⇒ 盒投影回落**（逐字节不变） |
| **各向异性过滤**(G3) | ✅ `--tex-filter aniso` ⇒ mip 层由足迹**短轴**定 + 沿**长轴**多抽样（导数是**解析梯度** ⇒ 线程数不改结果） |
| 渲染应用 | ✅ 混色 · 粗糙度调制 · **金属度调制**（`metallic_strength`，缺省 0 ⇒ 不动）· **盒投影切线基**下的法线扰动（只改颜色/粗糙度/金属度 ⇒ 掩码不动） |
| **mip / LOD** | ✅ 加载时生成 mip 金字塔；渲染时按"每像素覆盖多少纹素"选层 ⇒ 远处不再"沙沙响" |
| 生效条件 | ✅ **独立于结构层**：材质声明了 `residual` ⇒ 即便程序化图案是"无"也走材质路径（基色取**件的基色** ⇒ 与旧路径逐字节一致） |
| 贴图体积 | ✅ **二进制**（一行 JSON 头 + 裸 RGB）：256×256 从 900 KB → **192 KB** |

> ★ **工艺表**(`simspace-processes/1.0`):`base.metallic` / `base.roughness` 来自**工艺**(喷漆钢板 0 / 铝型材 0.65 / 阳极氧化铝 0.7 / 裸钢·不锈钢 1),
> `base.process` 记录工艺名(可查)。迁移脚本 `--processes <表>` ⇒ **迁移逐字节可复现**(机检第 3b 项)。
> ★ 这些值是**典型区间的起点**,**不是实测标定值**。

> ★ **基色取哪儿**(`base.color_source`):`material`(材质本色)/ `part`(装配件的漆色)。
>   喷漆件看的是**漆**(装配件颜色),裸金属件看的是**材质本色** ⇒ 画面里两类表面分得开。
>   ★ 旧路径(`materials[]`)也读同一个字段 ⇒ 两条路径一致 ⇒ **逐字节等价**仍然成立。

> ★ **一条重要的教训（本轮实测）**：材质里的 `metallic` **不能按"看起来像金属"给** ——
> 金属**没有漫反射** ⇒ 喷漆板件直接变黑 ⇒ **"外观像金属" ≠ "是金属"**（B-6 / E3 的现场版）。
> 现在默认 `metallic = 0`，真正的金属度**按工艺标定**（喷漆 0 / 阳极氧化铝 ≈0.7 / 裸钢 ≈1）⇒ **待美术标定**。

**纪律**：

1. 残差**只影响观感** ⇒ 永远 `decorative`。
2. 残差的存在**不得**改变深度/掩码（否则反查链断）。
3. 残差必须能**关掉**（`residual: null` ⇒ 画面仍成立）—— 这是"程序化为主、数据为辅"的技术前提。
4. 残差资产**不进 git 主仓**（体积与许可）；走资产清单 + 获取脚本（见配套的资产清单文档）。

---

## 9. 环境层：HDRI / 程序化环境（I4 缝）

**环境是场景级的**，不在材质文件里（§3）。材质侧只有两种与环境的耦合：

| 方式 | 写法 | 含义 |
|---|---|---|
| **引用** | `base.env_reflect = "env/studio_soft_04"` | 该材质优先采样指定环境（如镜面件用更亮的 IBL） |
| **程序化环境参数** | `base.env_params = {"model": "sky_hosek", "turbidity": 2.5, "sun_elev_deg": 35}` | 让渲染器用程序化天空模型代替 HDRI（长线 I4 的入口） |

> **程序化环境的接口现在就要留**，因为它的长期价值不是"替代 HDRI"，而是"**换天光不换资产**"—— 这是参数化产品渲染的刚需（同一台机器、出不同场景光照）。

---

## 10. 确定性规则

> **目标**：同一份 DSL + 同一份种子 ⇒ C′ 侧**逐字节相同**；且不同后端给出**结构一致**的外观。

### 10.1 硬规则

| # | 规则 | 理由 |
|---|---|---|
| D1 | **禁止时间源**（`time`、帧号、系统时钟） | 破坏复现 |
| D2 | **禁止真随机源**；随机一律来自显式 `seed`（u32） | 复现 |
| D3 | **禁止浮点哈希**；噪声用**整数哈希**（如 `hash32(x,y,z,seed) → u32`） | 跨平台一致 |
| D4 | **图案判定用整数定点**（坐标放大 10⁶ 取整）；混合用 16 位定点 | 与 `cprime_tex.rs` 现状一致 |
| D5 | **求值顺序固定**：层序不重排；噪声八度从低频到高频；多平面混合按 `x,y,z` 顺序 | 浮点加法不结合 ⇒ 顺序影响结果 |
| D6 | **禁止依赖容器遍历顺序**；所有按 id 的集合必须排序 | 现状 `cprime_raster` 已按 `part_id` 稳定排序 |
| D7 | **`uv_scale`/`period` 等长度量必须带量纲**（米） | ADR-0041 数值域契约 |
| D8 | 未知字段接受但**记录**（`unknown_fields`） | 前向兼容 + 不静默（对齐 R-406） |

### 10.2 定点约定（与现状对齐）

| 常量 | 值 | 用途 |
|---|---|---|
| `FIX` | 10⁶ | 坐标定点放大（1 米 = 10⁶ 单位） |
| `MIX` | 65 536 | 混合系数分母（16 位） |
| 噪声插值 | 五次平滑（quintic） | 整数定点实现 |

### 10.3 跨后端一致性怎么保证

| 后端 | 怎么执行 DSL |
|---|---|
| **自写求值器 / 烘焙器**（证据轨） | 直接求值 DSL（整数哈希 + 定点）⇒ 逐字节可复现；**这是主战场** |
| **自写烘焙器 → 贴图**（两轨都能用） | DSL → 贴图 ⇒ 任何后端只采样贴图 ⇒ 跨后端差异**提前收敛到一次**；**推荐** |
| **MaterialX**（中间表示，见 [dependency-and-reference-policy.md](./dependency-and-reference-policy.md) §10） | DSL → MaterialX → 各后端；一份翻译器，多后端 |
| **外部后端**（展示轨，可选、可删） | 读 MaterialX 或读烘焙贴图；**不得**承担管线主干 |

> **关键工程建议**：**跨后端一致性靠"烘焙"保证，不靠"翻译"保证。**
>
> ⚠ **2026-11-21 补充（依赖政策）**：本节把"Blender 节点/UE 材质实例"列为并列选项的做法**已收敛** —— 按 [`dependency-and-reference-policy.md`](./dependency-and-reference-policy.md)（自写为主 · 开源库为辅 · **外部软件整体不引入**）：**DSL 是源**、**MaterialX 是中间表示**、**烘焙器自写**；外部后端只作**可选、可删**的展示后端，且"**删掉全部可选后端仍能出图**"是一条硬机检。
> 翻译（DSL → 节点图）会引入每个后端各自的浮点与求值差异；烘焙则把差异**提前收敛到一次**。⇒ **DSL 的主战场是"烘焙器"**，不是"多后端解释器"。

---

## 11. 指令预算与 lint

### 11.1 成本模型

| 成本单位 | 含义 |
|---|---|
| 1 | 一次简单算术/查表 |
| 2 | 一次比较 + 分支 |
| 4 | 一次哈希 |
| 8 | 一次 3D 值噪声采样（含插值） |

**图案成本**（§5.2 表）按上表折算；噪声按 `octaves` 线性累加。

### 11.2 预算上限（第一版建议）

| 档 | 上限（成本单位） | 用途 |
|---|---|---|
| `evidence` | **≤ 24** | 证据轨（C′）—— 证据轨不需要好看，只需要可复现 |
| `display` | ≤ 96 | 展示轨（烘焙/引擎） |
| 硬上限 | 256 | 超过 ⇒ 拒收（`BUDGET_EXCEEDED`） |

> **为什么证据轨的预算这么紧**：C′ 是**CPU 逐像素**求值，成本直接乘以像素数。1600×1200×4 采样 × 96 单位 ⇒ 帧时间不可接受。**证据轨的美观必须让位于"能批量跑"**（这与"证据轨不需要好看"一致）。

### 11.3 lint 检查项

| # | 检查 | 失败码 |
|---|---|---|
| L1 | 图案名在词汇表 | `UNKNOWN_PATTERN` |
| L2 | 参数名与该图案的参数表**完全一致**（不多不少） | `UNKNOWN_PARAM` |
| L3 | 参数在值域内 | `PARAM_OUT_OF_RANGE` |
| L4 | 方向向量单位化 | `DIRECTION_NOT_UNIT` |
| L5 | 总成本 ≤ 档位上限 | `BUDGET_EXCEEDED` |
| L6 | 层 id 唯一 | `DUPLICATE_LAYER_ID` |
| L7 | 无时间/随机源关键词（静态扫描） | `NONDETERMINISTIC_SOURCE` |
| L8 | `residual`/`env_reflect` 引用能在资产清单里查到 | `UNRESOLVED_ASSET_REF` |
| L9 | 自证断言成立 | `ASSERTION_FAILED` |
| L10 | `provenance` 完整（`model_generated` ⇒ 有 `generator`） | `PROVENANCE_INCOMPLETE` |
| **L12** | ★ **G4**:`base` 段的键在**表面层封闭词汇表**里（多一个键就报错） | `UNKNOWN_PARAM` |
| **L13** | ★ **G4**:表面层参数的**值域**（`transmission`/`clearcoat`/`anisotropy`/`sss` ∈ 0…1;`ior` ≥ 1;`clearcoat_roughness` ∈ 0.04…1;`sss_radius` > 0;`absorption` = 三个 ≥ 0 的数） | `PARAM_OUT_OF_RANGE` |

> **L2 的严格性很重要**：参数表**封闭**（不多不少）意味着模型生成的材质不会"塞一个渲染器不认识的参数然后被静默忽略"——那正是"静默丢弃 = 撒谎"（§14）。

---

## 12. 可机检断言

材质可以自带**自证断言**（声明式，跑得起来）。这是"模型生成的材质"能被信任的**最低条件**：不能只靠"看起来对"。

### 12.1 断言类型

| 类型 | 声明 | 检查什么 | 例子 |
|---|---|---|---|
| `period` | `{"type":"period","layer":"brush","param":"period","expect":0.00035}` | 图案周期 == 声明值 | 拉丝间距与工艺一致 |
| `direction_orthogonal` | `{"type":"direction_orthogonal","layer":"brush","a":"direction","b":["0","0","1"]}` | 拉丝方向 ⟂ 某加工轴 | 拉丝方向 ⟂ 板材法向 |
| `value_range` | `{"type":"value_range","layer":"brush","min":0.0,"max":1.0}` | 图案输出值域 | 图案不越界 |
| `mean_in_range` | `{"type":"mean_in_range","layer":"brush","min":0.3,"max":0.7}` | 图案均值区间 | 图案不是"几乎全亮/全暗" |
| `monotone` | `{"type":"monotone","field":"height","direction":["0","0","1"]}` | 沿某方向单调 | 渐变方向正确 |
| `anisotropy_present` | `{"type":"anisotropy_present","min":0.1}` | 拉丝件必须带各向异性 | 拉丝材质的高光是拉长的 |
| `coverage_le` | `{"type":"coverage_le","layer":"grime","max":0.6}` | 覆盖率上限 | 脏污不会糊满 |

### 12.2 断言的地位

| 规则 | 理由 |
|---|---|
| 断言**失败 ⇒ 材质拒收**（不是警告） | 断言是"这条材质自称的性质成立"的证明；不成立就不能用 |
| 断言**不进判定记录** | 它是**资产自检**，不是物理结论（§14） |
| 断言在**烘焙前**跑（对 DSL 直接求值） | 避免"烘完才发现方向反了" |
| 断言可**声明豁免**（`waived: {by, reason}`） | 现实中有例外；豁免必须留痕，且**进出处** |

---

## 13. 与现有仓库的迁移路径

### 13.1 现状

`visual-map.json` 的 `materials[]` 形态：

```json
{ "part_id": "bed", "texture": "perforated", "uv_scale": [80.0, 80.0],
  "params": { "color_a": [0.4,0.43,0.46], "color_b": [0.26,0.28,0.3] },
  "source": { "id": "procedural", "version": "1.0" }, "note": "…" }
```

### 13.2 目标

```json
{ "part_id": "bed", "material_ref": "asset://mat/steel.perforated.bed", "note": "…" }
```

### 13.3 迁移的三步（**不破坏现状**）

| 步 | 做什么 | 兼容性 |
|---|---|---|
| 1 | 新增 DSL 文件（`materials/*.material.json`），**与现有 `materials[]` 并存** | 渲染器优先读 `material_ref`；没有则回落到现有 `texture` 字段 |
| 2 | 现有 18 条 `materials[]` **逐条翻译**成 DSL（附录 B 给了对照） | 翻译后**逐字节比对**：同一相机下，渲染输出 diff = 0（这是"翻译没改语义"的机器证明） |
| 3 | 全部改用 `material_ref`；`texture`/`color_a`/`color_b` 标记为 **legacy**（读但不出处） | 不删字段 ⇒ 老产物仍可解 |

> **第 2 步的"逐字节比对"是关键**：它是"DSL 化没有改变外观"的**可跑证明**，而不是"我觉得一样"。

### 13.4 谁放哪

| 东西 | 位置 | 理由 |
|---|---|---|
| DSL 文件 | `apps/<app>/materials/*.material.json` | 资产随应用走 |
| 材质**定义**（跨应用可复用的库） | `apps/<app>/materials/` 或独立 `assets/materials/` | 由人拍板 |
| 烘焙产物 | **不进 git**（走资产清单 + 获取脚本） | 体积 |
| 引用键 | `material_ref` = 材质 `id` = 清单里的 `asset_id`（**三者字面相等**） | 路径是实现细节；键才是契约（与资产清单文档 §7.2 一致） |
| ★ **G4 的新材质** | `apps/laser-engraver/materials-g4/*.material.json`（**新目录**） | ★ **不放进 `materials/`** —— 那个目录的每个文件都必须能由 `tools/migrate_materials_to_dsl.py`（映射表 + 工艺表）**逐字节复现**（`check_material_dsl.sh` 第 3b 条守着）⇒ 手写的新材质放进去会让"迁移可复现"变红 ⇒ 新目录 + 资产清单登记（45 → 50 条） |

> **注意（与资产清单对齐）**：`material_ref` **不是路径**，而是**资产层键**，且必须与资产清单里的 `asset_id` **字面相等**（形状 `asset://<ns>/<name>`）——与 FHC-1 的 `geometry_ref`（`glb://machine#column_left` 那种带命名空间的 URI）同一种风格。**不允许渲染器按名字查表兜底**（那是"私藏参数"，I6）。详见 [`asset-sources-and-license-manifest.md`](./asset-sources-and-license-manifest.md) §7.2。

---

## 14. 纪律红线

| # | 红线 | 落在哪 |
|---|---|---|
| R1 | 材质参数是**只读属性**（SP-41）；换材质**不动物理结论**（SP-46 / G7） | 判定记录逐字段不变可机检 |
| R2 | 材质/外观**不得**进入任何判定记录的作用对象（B-2 / SP-42） | 删掉资产目录重跑，结论不变 |
| R3 | 一切只影响观感的项（emissive、假 AO、residual、程序化环境）一律 **`decorative`** | SP-44 |
| R4 | 材质**不得**改深度/掩码归属 | 反查链（I5）不破 |
| R5 | **静默丢弃 = 撒谎**：未知参数、缺资产、通道缺失 → 必须**显式记录**（进出处/未覆盖槽），不能默默用默认值 | §4.4 / §11.3 |
| R6 | **美观不是判据**：材质断言与图像统计是**资产自检**，不进判定 | §12.2 |
| R7 | 演化层（I1）在 §7.4 拍板前**只作接口预留** | 配套文档 |
| R8 | 资产与烘焙产物**不进 git 主仓**；走清单 + 获取脚本 + sha256 lock | 资产清单文档 |

---

## 15. 反例库

| # | 错误做法 | 为什么错 |
|---|---|---|
| X1 | 允许模型写任意 GLSL 塞进材质 | 回到"自由代码"：不可 lint、不可复现、不可跨后端 |
| X2 | 图案参数**开放**（未知参数忽略） | 静默丢弃 = 撒谎；模型会以为参数生效了 |
| X3 | 层按 id 排序后求值 | 层序是语义；重排会改画面 |
| X4 | 用浮点 `hash()` | 跨平台不一致 ⇒ 逐字节复现破 |
| X5 | 用 `time`/帧号做动画 | 破坏复现 |
| X6 | 把 `base_color` 当 sRGB 值写 | 显示会偏色；转换只该在色彩管理里发生 |
| X7 | 把"金属感"写进物理属性 | 引入物理里不存在的量（B-6 / E3） |
| X8 | 证据轨材质也追求好看 | 成本 × 像素数 ⇒ 批量不可行；证据轨的美观让位于吞吐 |
| X9 | 把烘焙产物提交进 git | 体积 + 许可 + 无法复现环境 |
| X10 | 断言失败只报警告 | 断言是"自称性质的证明"；不成立就不能用 |
| X11 | 让 Blender/UE 直接解释 DSL（而非烘焙） | 每个后端各有浮点与求值差异 ⇒ 一致性靠烘焙收敛，不靠翻译 |
| X12 | 材质里塞环境贴图本体 | 环境是场景级的；放材质会造成 N 份不一致声明 |

---

## 16. 落地清单与验收

### 16.1 P0 · 契约（先做，不出图）

| # | 任务 | 验收 | 状态 |
|---|---|---|---|
| P0-1 | 写 `material-dsl/1.0` 的 JSON Schema | Schema 自校验通过；示例全过 | 🟡 校验器已落（**Rust 实现优先**：JSON Schema 另写一份就多一个真源） |
| P0-2 | 写**校验器**（十类拒绝理由，§4.4） | 对每类构造一个坏输入 → 拿到对应错误码 | ✅ **已落**（`material_dsl`；错误码：`UNSUPPORTED_FORMAT` / `MISSING_FIELD` / `TYPE_ERROR` / `UNKNOWN_PATTERN` / `UNKNOWN_PARAM` / `PARAM_OUT_OF_RANGE` / `DIRECTION_NOT_UNIT` / `DUPLICATE_PART_ID` / `DUPLICATE_LAYER_ID` / `BUDGET_EXCEEDED` / `NONDETERMINISTIC_SOURCE` / `PROVENANCE_INCOMPLETE`） |
| P0-3 | 写 **lint**（L1–L10） | 超预算/未知参数/时间源都能被拦下 | ✅ **已落** |
| P0-4 | 写**断言求值器**（§12.1 七种） | 七个类型各一例，坏材质被拒 | 🟡 **五种已落**（`value_range` / `mean_in_range` / `density` / `direction_orthogonal` / `anisotropy_present`）；`monotone` / `coverage_le` 未实现 ⇒ **明确报 `UNSUPPORTED_ASSERTION`(不许静默放过)** |
| P0-5 | 成本模型落成**可执行的估算器** | 估算值与实测指令数同量级（抽样 10 个材质校准） | 🟡 估算器已落；**与实测的校准还没做**（下一步） |
| P0-6 | 现有 `materials[]` **逐字节迁移** | 新旧路径渲出的帧**逐字节相同** | ✅ **已落**：18 份材质迁到 `apps/laser-engraver/materials/`；`tools/check_material_dsl.sh` 每次跑都验 |

### 16.2 P1 · 执行与迁移

| # | 任务 | 验收 |
|---|---|---|
| P1-1 | C′ 侧实现 DSL 求值（整数哈希 + 定点） | 与现状 `cprime_tex.rs` 逐字节一致（迁移第 2 步） |
| P1-2 | 现有 18 条 `materials[]` 全部翻译成 DSL | 渲染 diff = 0 |
| P1-3 | **烘焙器**（DSL → 贴图，**自写**；外部后端只作可选） | 烘焙产物 sha256 稳定（同一 DSL 两次烘焙同哈希，或差异被记录） |
| P1-4 | `material_ref` 引用解析 + 资产清单对账 | 悬空引用被 lint 拦下（L8） |

### 16.3 P2 · 长线接口

| # | 任务 | 验收 |
|---|---|---|
| P2-1 | `residual` 通道打通（贴图残差） | 关掉 residual 画面仍成立（§8.3） |
| P2-2 | `env_reflect` / `env_params` 打通 | 换环境不换资产可出图 |
| P2-3 | `evolution` 接口**冻结**（不实现） | §7.4 拍板后可直接实现，不需改 DSL 结构 |

### 16.4 风险

| 风险 | 处置 |
|---|---|
| DSL 变成"第二个着色语言"，越滚越大 | 词汇表**封闭**；新增图案必须走 ADR（改动成本可见） |
| 成本模型不准 ⇒ lint 形同虚设 | P0-5 要求抽样校准；超预算按**保守**估计 |
| 三后端不一致 | 一致性靠**烘焙**，不靠翻译（§10.3） |
| 模型生成材质质量不稳 | 断言 + 预算 + 人工评审（另文护栏） |

---

## 17. 待人拍板

| # | 问题 | 我的建议 |
|---|---|---|
| Q1 | 材质文件放**应用内**还是**全局库**？ | 库为主（`assets/materials/`）+ 应用内可覆盖；**引用统一用 `asset://<ns>/<name>`，且必须与资产清单的 `asset_id` 字面相等**（已在资产清单文档 §7.2 定，本文档 §13.4 同步） |
| Q2 | 证据轨的材质预算 24 单位是否太紧？ | 先按 24 试；若 C′ 帧时间不可接受，先**降采样**而不是升预算 |
| Q3 | 是否允许 DSL 里出现**自定义几何**（导入网格）？ | **不允许**（那是资产层，不是材质层）；几何走 `geometry_ref` |
| Q4 | `evolution` 的状态归属（§7.4） | 走 **S-B 观测侧独立演化**；配套文档给论证 |
| Q5 | 烘焙产物是否进 git？ | **不进**；走资产清单 + lockfile |
| Q6 | 是否现在就做 `kind=model_generated` 的 `generator` 字段？ | **现在就做**（哪怕暂不接模型）：字段一旦上线就难改 |
| Q7 | `assertion` 失败是"拒收"还是"警告 + 豁免"？ | 默认拒收；豁免必须留痕进出处 |
| Q8 | 是否把 **MaterialX** 定为材质中间表示、**烘焙器自写**？ | **是**（见 [dependency-and-reference-policy.md](./dependency-and-reference-policy.md) §10）：DSL 是源、MaterialX 是派生物、烘焙器自写（保证逐位可复现与零外部依赖） |

---

## 附录 A：完整样例

### A.1 铝型材立柱（拉丝）

见 §4.2。补充：`base.anisotropy = 0.6`，`anisotropy_dir = [1,0,0]`（沿型材长轴）。

### A.2 床身（冲孔排屑板）

```json
{
  "format": "material-dsl/1.0",
  "id": "asset://mat/steel.perforated.bed",
  "version": "1.0.0",
  "base": { "base_color": [0.40, 0.43, 0.46], "metallic": 0.9, "roughness": 0.55 },
  "structure": {
    "layers": [
      { "id": "holes", "pattern": "perforated", "coords": "world",
        "params": { "pitch": 0.0125, "hole_diameter": 0.006, "stagger": 1, "edge_softness": 0.2 },
        "channel": "albedo", "blend": "mix", "weight": 0.85 }
    ]
  },
  "notes": ["冲孔排屑板:孔阵是真实的减重/排屑做法;节距 12.5 mm"],
  "provenance": { "kind": "authored", "source": { "id": "procedural", "version": "1.0" },
    "license": "CC0-1.0", "author": "human", "created": "2026-11-21" }
}
```

### A.3 带演化接口（**接口预留，不实现**）

```json
{
  "format": "material-dsl/1.0",
  "id": "asset://mat/alu.used.worktable",
  "version": "1.0.0",
  "base": { "base_color": [0.48, 0.49, 0.51], "metallic": 1.0, "roughness": 0.40 },
  "structure": {
    "layers": [
      { "id": "brush", "pattern": "brushed", "coords": "object",
        "params": { "period": 0.0004, "amplitude": 0.05, "direction": [1, 0, 0] } }
    ]
  },
  "evolution": {
    "channels": [
      { "id": "handling", "source": "soiling.contact_history", "field": "wear_index",
        "channels_rgb": [0.20, 0.17, 0.14], "roughness_delta": 0.10, "coverage": 0.5 }
    ]
  },
  "provenance": { "kind": "authored", "source": { "id": "procedural", "version": "1.0" },
    "license": "CC0-1.0", "author": "human", "created": "2026-11-21",
    "note": "evolution 段为 I1 接口预留;状态归属未定(见 §7.4)⇒ 暂不实现" }
}
```

---

## 附录 B：与 `cprime_tex.rs` 的对应表

| 现有 `Texture` | DSL 图案 | 差异 |
|---|---|---|
| `none` | 无 `structure` 层 | — |
| `checker` | `checker` | DSL 增加 `cell`（米）而非 `uv_scale`（每米格数）⇒ **单位反过来了**，迁移时必须换算（§13.3 第 2 步的逐字节比对就是查这个） |
| `stripe` | `stripe` | DSL 用 `period` + `axis` |
| `gradient` | `gradient` | DSL 用 `axis` + `from`/`to` |
| `rings` | `rings` | DSL 用 `center` + `period` |
| `brushed` | `brushed` | DSL 增 `direction`/`jitter`；现状实现是固定方向的简版 |
| `wood` | `wood` | DSL 增 `distortion` 参数 |
| `hex` | `hex` | — |
| `perforated` | `perforated` | DSL 增 `stagger`/`edge_softness` |
| （无） | `value_noise` / `worley` / `fbm_ridged` / `curl` | **新增**：需要整数哈希噪声库（§10.1 D3） |

> ⚠ **`uv_scale` 的单位陷阱**：现状 `uv_scale: [80.0, 80.0]` 是"每米 80 格"；DSL 的 `period` 是"格距多少米"（1/80 = 12.5 mm）。**迁移必须换算，且要逐字节比对** —— 这类单位反转是最容易出错的地方。

---

## 附录 C：术语中英对照

| 中文 | English |
|---|---|
| 材质 | material |
| 结构层 | structure layer |
| 表面层 | surface layer |
| 演化层 | evolution layer |
| 残差层 | residual layer |
| 环境层 | environment layer |
| 图层 | layer |
| 图案 | pattern |
| 坐标空间 | coordinate space |
| 盒投影 | box projection |
| 三平面投影 | triplanar projection |
| 指令预算 | instruction budget |
| 可机检断言 | machine-checkable assertion |
| 烘焙 | bake |
| 残差 | residual |
| 演化状态 | evolving state |
| 逐字节可复现 | bit-exact reproducible |
| 装饰 | decorative |

---

**（完）**
