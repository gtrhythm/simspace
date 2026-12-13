# 资产来源与许可清单 —— 规格（讨论稿）

> **状态**：**讨论稿**（2026-11-21）。**不是真源**，**不新增任何系统概念**。
> 真源在 [`../SPACE.md`](../SPACE.md)（第一性定义）· [`../REQUIREMENTS.md`](../REQUIREMENTS.md)（需求 · R1–R7 · B-1…B-6 · SP-41…SP-47）· [`../CASES.md`](../CASES.md)（场景）· [`../LESSONS.md`](../LESSONS.md)（走过的弯路）。
> 推论坐标：本文只把
> [`render-handoff-and-robustness.md`](./render-handoff-and-robustness.md)（交接契约 FHC-1 · 七条不变量 I1–I7 · 假象清单 §5.3 · 渲染产物契约 §8）·
> [`visual-binding-spec.md`](./visual-binding-spec.md)（视觉绑定 · 可反查 · 相机是成员）·
> [`engine-rendering-and-curriculum.md`](./engine-rendering-and-curriculum.md)（引擎只当渲染后端 · E1/E2/E3 作弊口径 · A17 换后端断言）
> 里**已经拍板的结论**写成一份**可施工的清单规格**。
> 配套规格：[`material-dsl-spec.md`](./material-dsl-spec.md)（材质 DSL · `material_ref` 与 `asset_id` 字面相等的约定）· [`stateful-soiling-minimal-proposition.md`](./stateful-soiling-minimal-proposition.md)（I1 演化脏污 · 观测侧演化的产物落点）。
>
> **一句话**：**资产不是"文件"，资产是"一串能被别人重新拿到、并且知道能不能用的字节 + 一张写着来路的纸"。**
> 纸（清单）进仓库；字节（资产本体）默认不进仓库；字节由脚本按纸取回，取回后按纸核对哈希。

---

## 目录

- [0. 这份文档怎么用](#0-这份文档怎么用)
- [1. 第一性问题：资产是什么](#1-第一性问题资产是什么)
- [2. 术语与记号](#2-术语与记号)
- [3. 五类资产](#3-五类资产)
- [4. 资产清单文件格式](#4-资产清单文件格式)
- [5. 获取方式纪律](#5-获取方式纪律)
- [6. 许可红线](#6-许可红线)
- [7. 目录与命名约定](#7-目录与命名约定)
- [8. CI 与机检](#8-ci-与机检)
- [9. 不做的事](#9-不做的事)
- [10. 与既有真源、ADR 的对应关系](#10-与既有真源adr-的对应关系)
- [11. 落地清单与验收标准](#11-落地清单与验收标准)
- [12. 反例库](#12-反例库)
- [13. 自检清单与待人拍板](#13-自检清单与待人拍板)
- [附录 A：一个资产条目的完整样例](#附录-a一个资产条目的完整样例)
- [附录 B：术语中英对照](#附录-b术语中英对照)

---

## 0. 这份文档怎么用

**读者**：要往仓库里放渲染资产（几何 / 贴图 / HDRI / 字体 / 声音）的人；审资产出处的人；跑 CI 的人。

**三句话摘要**：

1. **资产默认不进 git 主仓**。进仓的是**清单**（清单里有 SPDX 标识、URL、作者、日期、sha256、适用后端、是否可进证据轨），不是资产本体。
2. **字节的来源必须可重放**：一个获取脚本 + 一份清单 + 一份 sha256 lockfile，三件套齐了才算"这个资产是可复现的"。
3. **许可判断只由人给**。机器只能核对"SPDX 标识在不在白名单里""sha256 对不对""字段齐不齐"，**不能推断**"这个东西大概能商用"。

**本文不做的事**（完整清单见 §9）：**不新增系统概念**（六类 / 三动作 / 四槽一条不动，LESSONS §6）· **不改** [`../REQUIREMENTS.md`](../REQUIREMENTS.md) 的任何一条（真源只由人拍板）· **不改** [`render-handoff-and-robustness.md`](./render-handoff-and-robustness.md) 的 FHC-1 字段（资产清单是**另一个文件格式**，两者不互相污染）· **不做**资产市场 / 运行时下载 / 许可自动推断 · **不写实现代码**（伪代码只用于说明骨架）。

**与已有文档的关系**：

```
REQUIREMENTS(SP-41…SP-47 · R1–R7 · B-1…B-6) ──┐
render-handoff(FHC-1 · I1–I7 · §5.3 · §8) ───────┼──▶ 本文：把"资产从哪来、能不能用"写成可施工规格
visual-binding(可反查 · 相机是成员 · decorative) ──┤
engine-rendering(E1/E2/E3 · A17 · R3 外观真实性) ───┘
```

---

## 1. 第一性问题：资产是什么

### 1.1 三个角色

在本仓库的语境里，"资产"（asset）指的是**渲染/观测侧要用的、不是代码的、外部的字节集合**。它有三个角色，可以独立失败：

| 角色 | 是什么 | 产物 | 失败的后果 |
|---|---|---|---|
| **清单** | 一张纸：这个资产是谁、什么许可、从哪来、什么哈希、能不能进证据轨 | JSON 文件，**进仓库** | 不知道能不能用 ⇒ 资产不可用 |
| **获取器** | 一个脚本：按清单把字节取回来，并核对哈希 | 可跑脚本，**进仓库** | 资产不可得 ⇒ 复现断链 |
| **字节本体** | 网格 / 贴图 / HDRI / 字体 / 声音 | 文件，**默认不进仓库** | 渲染缺料（但**结论仍可用**，见 I4） |

> **这个三段拆分是全文的骨架**：仓库里必须有前两段，第三段是"可替换的缓存"。

### 1.2 为什么资产不该进主仓

| 理由 | 说明 |
|---|---|
| **体积 + 许可面** | 渲染资产动辄几百 MB～几 GB（主仓不是 CDN）；且进 git = 长期分发 —— 许可不明的资产一旦进仓并推送，就等于**已经分发过** ⇒ 事后追责很难 |
| **可复现性反向要求** | 进仓的字节会被人直接改（编辑器重存、格式转换）⇒ sha256 悄悄变了 ⇒ "证据轨逐位可复现"这条链断在**最便宜的那一环** |
| **证据轨/展示轨分离** | 资产是后端的一部分 ⇒ 资产不该是"结论的一部分" |

> 📌 注意：**清单要进仓，字节不进** —— 这不是"一半入库"的妥协，而是**分层**：真源（可审计的小文件）进仓，缓存（可重取的大文件）不进。

### 1.3 资产与既有纪律的关系（一条都不违反）

| 既有纪律 | 资产层怎么落 |
|---|---|
| **I4 结论隔离** | 资产**不得**进判定记录；资产缺失时物理流水线照跑、结论照旧（§5.5） |
| **I5 / I6 / I7** | 像素→件→成员的链不变（资产只是"长什么样"）；帧出处写"这帧用了哪些资产"；换后端时清单共享、结论不变（§5.6） |
| **R7 失败有界** | 获取脚本失败 ⇒ 结构化错误 + 非零退出码；不 hang |
| **B-1 / B-2** | 资产不得让"看起来对"变成结论；许可不明 ⇒ 直接**不用它**，不是"先用着" |

---

## 2. 术语与记号

| 术语 | 定义 | 别名 |
|---|---|---|
| **资产 / asset** | 渲染或观测侧使用的、非代码的、外部字节集合 | asset、素材 |
| **资产条目 / entry** | 清单里关于一个资产的一条记录 | entry |
| **资产 id** | 条目的稳定标识（清单内唯一） | `asset_id` |
| **来源出处 / source** | 这个资产从哪来：`{id, version}` | 沿用 `visual-map.json` 的既有写法 |
| **许可 / license** | SPDX 标识 + 义务说明 | SPDX id |
| **锁文件 / lockfile** | 资产 id → sha256 的锁定表 | lock |
| **获取器 / fetcher** | 按清单取回资产的脚本 | fetch script |
| **派生 / baked** | 由本仓库自己的生成器或外部工具从别的资产派生出来的资产 | derived |
| **装饰 / decorative** | 只影响观感、不影响任何物理的项（沿用既有口径） | decorative |
| **证据轨 / 展示轨** | 帧作为结论支撑 / 帧作为给人看的产物 | evidence / display track |

**记号约定**：

- `⟦X⟧` 表示"X 的内容"（元组式引用）。
- `⊥` 表示"该字段不适用/本类资产没有这项义务"。
- 表格里 `必需` = 缺了就是清单不合法；`可选` = 可省但省了要在 `notes` 里说明为什么。
- 本文出现的 `SP-nn` / `B-n` / `R-n` / `E-n` / `A-nn` / `I-n` / `FHC-1` 全部沿用既有文档编号，**不新增编号**。
- 本文自造的东西只有两个：**清单文件格式**（§4）与 **sha256 lockfile**（§5.2）—— 两个都是**文件格式**，不是系统概念。

---

## 3. 五类资产

### 3.1 总表

| 类 | 一句话定义 | 进仓方式 | 许可要求 | 可复现要求 | 落在哪个既有机制 |
|---|---|---|---|---|---|
| **① 程序化生成** | 由**纯函数**（无外部输入）算出来的字节 | 生成器**进仓**，字节**可进可不进**（若小且可逐位重算） | 无外部许可（代码许可即本仓 MIT） | **逐位可重算**是硬要求 | SP-55（纹理本体可以是程序化纹理）· 现有 `visual-map.json` 的 `materials[].source = {id:"procedural", version:"1.0"}` |
| **② 开源下载** | 从公开源下载的字节（CC0 / CC-BY / MIT 等） | **不进仓**；清单 + 获取脚本 + lockfile | **必须**有 SPDX 标识 + 义务履行记录 | sha256 锁定 + 获取脚本幂等 | `source: {id, version}` 既有出处写法 · FHC-1 §8 `provenance` |
| **③ 自采扫描** | 自己/委托扫描/实拍得到的字节（STL / 点云 / 贴图） | 视体积决定；小件可进仓 | **自产**：本仓许可，但必须声明采集条件 | 原始数据 + 处理脚本 + 参数都要留 | SP-41（几何是属性）· 视觉绑定 `details` 段 |
| **④ 模型生成** | 由生成模型（3D 生成 / 图像生成 / 扩散）产出的字节 | **不进仓** | **最复杂**：取决于模型服务的条款 + 训练数据风险 ⇒ 必须**人判** | 提示词 + 种子 + 模型标识 + 服务条款快照都要留 | 引擎文档 E3（假材质族）· B-12 |
| **⑤ 派生（烘焙）** | 由①②③④经本仓工具派生出来的字节（烘焙贴图 / 简化网格 / 预处理网格） | **不进仓**（大）或进仓（小且需长期稳定） | 继承上游全部义务（**最严的上游**原则） | 派生脚本 + 全部输入的哈希 | ADR-0037 · SP-41 |

### 3.2 各类细则

#### ① 程序化生成

字节 = `f(参数)`，`f` 是确定性纯函数，参数全部写在绑定表里（如 `materials[].params` + `uv_scale`）。

| 项 | 口径 |
|---|---|
| 进仓 | 生成器**必须**进仓（否则不可复现）；字节可以进仓，**只当缓存**（随时可删可重算） |
| 许可 | 本仓 MIT（见 `kernel-rs/Cargo.toml` 的 `license = "MIT"`）；若 `f` 抄了别人的算法/查表 ⇒ 那部分另算②类 |
| 可复现 | **整数定点**算出来的才允许叫"逐位可复现"（既有 `visual-map.json` 的纹理实现口径）；浮点生成器 ⇒ 只能说"近似可复现"，必须在 `notes` 里写明 |
| 出处 | `source: {id: "procedural", version: "<生成器版本>"}`（**沿用既有写法**） |
| 现有实例 | `visual-map.json` 的 `materials[]`：`{"id":"procedural","version":"1.0"}` · `lights[]`：`{"id":"visual-lights","version":"1.0"}` |

> 📌 **纪律**：程序化资产的"许可"问题只有一个 —— **生成器里有没有夹带别人的表/算法**。夹带了 ⇒ 那部分按②类登记。

#### ② 开源下载

从公开可访问的 URL 取回的字节。

| 项 | 口径 |
|---|---|
| 进仓 | **默认不进仓**。例外（须人拍板）：体积 < 1 MB 且许可为 CC0 / MIT 且**文件逐位稳定** ⇒ 可进仓，但**仍要在清单里登记**（进仓不等于免登记） |
| 许可 | **必须** SPDX 标识 + **义务履行记录**（§6.2）。CC-BY 必须记 `attribution`（署名文本怎么进产物） |
| 可复现 | ① 精确 URL（含版本/tag/commit，**禁止** `latest`）② sha256 锁定 ③ 获取脚本幂等 ④ **离线可校验**（`--verify` 只查本地缓存的哈希，不联网） |
| 不可得时 | 上游删了/改了 ⇒ 结构化错误 + "该资产不可得，已知最后可用哈希是 `sha256:…`"；**不许**用近似资产顶替 |
| 出处 | `source: {id: "<上游标识>", version: "<上游版本>"}` + 单独的 `source_url` 字段（既有写法没有 URL 字段 ⇒ **字段级扩展**，见 §4.3） |

#### ③ 自采扫描

实拍 / 扫描 / 手工测量得到的字节；**可能拍到别人的东西**（背景里带商标、路牌、人脸）⇒ 风险最高的一类。

| 项 | 口径 |
|---|---|
| 进仓 | 小件（< 5 MB）可进仓；大件走"清单 + 获取脚本"路线（哪怕来源是内网，也要登记） |
| 许可 | **自产**归本仓；但必须声明：① 采集日期 ② 设备/工具 ③ 地点/场景 ④ **画面里有没有第三方可识别物**（有 ⇒ 要么打码，要么要授权） |
| 可复现 | 原始数据（点云/原片）要保留；处理脚本（网格化/简化/烘焙）进仓；**处理参数**进 `notes` |
| 与物理的关系 | 扫描件是几何的一种来源，但几何**真源仍在空间定义的属性上**（SP-41）⇒ 扫描件是"长什么样"，不是"多大"；不一致进未覆盖槽（§6.5） |

#### ④ 模型生成

由生成式模型（3D 生成 / 图像生成 / 视频生成 / 扩散模型）产出的字节。

| 项 | 口径 |
|---|---|
| 进仓 | **一律不进仓**（字节大 + 服务条款可能变 + 可再生成）⇒ 走"清单 + 获取脚本 + lockfile"，脚本调**本地已安装的模型**（离线优先） |
| 许可 | **最复杂**，必须同时记三件事：① **模型/服务的许可与使用条款**（含商用条款）② **输出能否用于本用途**（部分服务禁止商用/禁止用于训练数据）③ **训练数据是否含可识别内容**（不可查 ⇒ 记"未核实"并降级使用） |
| 可复现 | 记：**模型标识 + 版本/哈希 + 提示词全文 + 负向提示词 + 种子 + 采样器与参数 + 生成日期**；随机性不可复现时 ⇒ 必须写"只能近似复现" |
| 硬纪律 | ④类**默认只准进展示轨**，**默认不准进证据轨**（§4.4）⇒ 除非人显式改这一位 |
| 与 E3 的关系 | E3（假材质/假物理）与 B-12（"看起来"≠"是"）同族：模型生成资产天生带"冒充"风险 ⇒ 只能当外观，不能被物理函数读 |

#### ⑤ 派生（烘焙）

由①②③④ + 本仓工具产生的字节（烘焙法线贴图 / 减面网格 / 预计算光照图 / 格式转换）。

| 项 | 口径 |
|---|---|
| 进仓 | 默认不进仓；小件（如 < 1 MB 的烘焙贴图）可进仓当缓存 |
| 许可 | **继承上游全部义务，取最严的那个**：上游 CC-BY-SA ⇒ 派生物 CC-BY-SA；上游禁商用 ⇒ 派生物也禁商用 |
| 可复现 | 派生脚本 + **全部输入的 sha256** + 工具版本 + 参数 ⇒ 写进条目的 `derivation` 段 |
| 与 A17 的关系 | 换后端时**派生链要重跑**；派生参数变了 ⇒ 帧变了但结论不变（这正是 A17 允许的差异） |

### 3.3 分类判定流程（人做，机器只做格式检查）

纯函数算出来的 ⇒ **①**；网上下载的 ⇒ **②**；自己扫/拍的 ⇒ **③**；生成模型吐的 ⇒ **④**；由上面某一类加工来的 ⇒ **⑤**（记上游）。

> **兜底规则**：**分不清就当②类**（要求 SPDX 标识 + URL + sha256），因为②类的字段要求最严。⇒ **"不知道" = "按最严的要求办"**，这是本文对"禁止把许可不明的资产带入"的操作化表达。

---

## 4. 资产清单文件格式

### 4.1 文件头

```jsonc
{
  "format": "simspace-asset-manifest/1.0",
  "manifest_id": "le-engraver-visual",
  "space_id": "le-engraver",
  "note": "本应用视觉层用到的全部外部资产。字节本体不进仓库；按本清单 + 获取脚本取回。",
  "policy": { /* 许可白名单与轨限制,见 §6.1 */ },
  "assets": [ /* 条目 */ ]
}
```

| 字段 | 类型 | 必需 | 含义与约束 |
|---|---|---|---|
| `format` | string | 必需 | 恒为 `"simspace-asset-manifest/1.0"`；**不认识 ⇒ 拒绝**（与 FHC-1 的 `UNSUPPORTED_FORMAT` 同口径） |
| `manifest_id` | string | 必需 | 清单标识；**全局唯一**（一个应用一份） |
| `space_id` | string | 必需 | 对应的空间标识（与 `le-engraver.json` 的空间一致）⇒ 清单与空间对得上 |
| `note` | string | 可选 | 人话说明；不参与机器判定 |
| `policy` | object | 必需 | 许可白名单与轨限制（§6.1） |
| `assets` | array | 必需 | 条目列表；**可为空数组**（表示"本应用没有外部资产"），但字段不可缺 |

### 4.2 `policy` 段字段

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `allowed_licenses` | array<string> | 必需 | 许可白名单（SPDX 标识数组）。**清单里的每条资产其 SPDX 必须在其中** |
| `deny_derivatives` | bool | 必需 | 是否禁止衍生（`true` ⇒ 只许用原样字节，不许烘焙、不许改格式） |
| `evidence_allowed` | bool | 必需 | 本清单整体是否允许进**证据轨**。逐条资产还有自己的 `evidence_allowed`（两者取**与**） |
| `require_attribution_file` | bool | 必需 | 是否要求生成 `ATTRIBUTION.md`（CC-BY 类必须为 `true`） |

### 4.3 条目（`assets[]` 元素）字段表

> **风格对齐**：所有出处字段都写成 `source: {id, version}`（沿用 `apps/laser-engraver/catalog/visual-map.json` 的既有写法：`"source": {"id": "procedural", "version": "1.0"}`）。
> 所有哈希都写成 `"<algo>:<hex>"`（沿用 FHC-1 的 `definition_hash` / `state_hash` 写法：`fnv1a64:…` 或 `sha256:…`）。

| 字段 | 类型 | 必需 | 含义与约束 | 示例 |
|---|---|---|---|---|
| `asset_id` | string | 必需 | **全局唯一**的资产标识；命名规则见 §7.3 | `"mat/bed/perforated"` |
| `kind` | string | 必需 | 资产形态：`geometry` / `texture` / `material` / `hdri` / `font` / `audio` / `other` | `"texture"` |
| `category` | string | 必需 | §3 的五类之一：`procedural` / `download` / `capture` / `model_generated` / `derived` | `"download"` |
| `format` | string | 必需 | 文件格式（`png` / `glb` / `hdr` / `obj` / `wav` / `ttf` …） | `"png"` |
| `bytes` | integer | 可选 | 字节数（下载类必填；程序化类可省） | `184320` |
| `sha256` | string | 必需 | 内容哈希 `"sha256:<64 hex>"`；**下载/派生/捕获/模型生成类必填**；程序化类填**生成器的哈希**（见下） | `"sha256:3f9a…"` |
| `license` | string | 必需 | **SPDX 标识**；必须在 `policy.allowed_licenses` 内。**禁止**写自由文本 | `"CC0-1.0"` |
| `license_obligations` | object | 必需 | 义务记录（§6.2）；按许可类型填对应子项 | `{ "attribution": "…", "share_alike": false }` |
| `source` | object | 必需 | 出处：`{id, version}`，**沿用既有写法** | `{"id":"ambientcg","version":"1.0"}` |
| `source_url` | string | 下载类必需 | 精确 URL（**必须**含版本/tag/commit，**禁止** `latest`）；其它类可省 | `"https://example.org/a/b@v1.0.png"` |
| `author` | string | 必需 | 作者/机构/发布者（人写的，不许空） | `"Jane Doe"` |
| `acquired_on` | string | 必需 | 获取日期（ISO 8601 日期 `YYYY-MM-DD`）；**人写的**，不是构建时间 | `"2026-11-03"` |
| `applies_to_backends` | array<string> | 必需 | 适用后端（`cprime` / `alt_raster` / `blender` / `ue5` / `any`）；`any` = 全部 | `["cprime","any"]` |
| `evidence_allowed` | bool | 必需 | **是否允许进证据轨**（§4.4） | `false` |
| `display_allowed` | bool | 必需 | 是否允许进展示轨 | `true` |
| `role` | string | 可选 | `physical` / `decorative`（沿用 visual-binding 的 `role` 语义）⇒ **`decorative` ⇒ 不得被任何物理函数读到**（B-12） | `"decorative"` |
| `used_by` | array<string> | 必需 | 使用它的件 id（`part_id`）或绑定项 id；**必须能在 `visual-map.json` 里查到** | `["bed"]` |
| `cache_path` | string | 必需 | 缓存内的相对路径（§7.1）；**必须是相对路径**（绝对路径 ⇒ 清单不合法） | `"download/le-engraver/bed_perforated.png"` |
| `derivation` | object | 派生类必需 | 派生链（§4.5） | 见 §4.5 |
| `capture` | object | 自采类必需 | 采集信息（§4.6） | 见 §4.6 |
| `generation` | object | 模型生成类必需 | 生成信息（§4.7） | 见 §4.7 |
| `notes` | array<string> | 可选 | 自由说明；**机检只把它当"为什么省了某个可选字段"的解释位** | `["上游站点已于 2026-11 改版"]` |

### 4.4 `evidence_allowed` 的口径（这条最容易出错）

| `evidence_allowed` | 含义 | 落点 |
|---|---|---|
| `true` | 该资产**可以**被证据轨的帧使用（帧会进证据目录、可入档、要求逐位可复现） | 帧出处里可以写它的 `asset_id`；资产的 sha256 进帧出处的资产段 |
| `false` | **只能**进展示轨 | 帧出处必须标 `evidence_role: display`（FHC-1 §8.4） |

**判定规则（机器可查）**：

| # | 规则 | 违反时 |
|---|---|---|
| E-1 | `evidence_allowed = true` ⇒ `sha256` 必须是**内容哈希**且 `category ≠ model_generated` | FAIL |
| E-2 | `evidence_allowed = true` ⇒ `license` ∈ `policy.allowed_licenses` | FAIL |
| E-3 | `evidence_allowed = true` ⇒ `source_url` 或 `capture`/`generation` 段**必须齐全**（可追溯） | FAIL |
| E-4 | `evidence_allowed = true` ⇒ `license` **不得**是"禁止衍生/禁止商用/署名待定"类 | FAIL |
| E-5 | `evidence_allowed = false` ⇒ `display_allowed` 必须为 `true`（否则该资产完全不可用）⇒ 报 **WARN** 并请人确认 | WARN |

> 📌 **为什么模型生成默认不许进证据轨**：其字节**不可逐位复现**（§3.2 ④）⇒ 证据轨的"逐位可复现"要求（渲染层 §10）就断了。⇒ 这是**结构性不允许**，不是不信任。

### 4.5 `derivation` 段（派生类）

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `from` | array<object> | 必需 | 上游输入列表，每项 `{asset_id, sha256}` |
| `tool` | string | 必需 | 派生工具名 + 版本（`"bake_normals/0.3"`） |
| `params` | object | 必需 | 派生参数（逐条可读） |
| `command` | array<string> | 可选 | 复现命令（**建议**给出，便于人工重跑） |

### 4.6 `capture` 段（自采类）

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `captured_on` / `device` / `location` | string | 必需 | 采集日期 / 设备工具 / 场景地点（人写） |
| `third_party_content` | bool | 必需 | **画面/场景里有没有第三方可识别物**（含商标、人脸、车牌） |
| `raw_retained` | bool | 必需 | 原始数据（照片/点云）是否保留及位置 |

### 4.7 `generation` 段（模型生成类）

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `model` | string | 必需 | 模型/服务标识（如 `"stable-diffusion-3.5"`、`"meshgen-2026-03"`） |
| `model_version` | string | 必需 | 版本或权重哈希 |
| `model_license` | string | 必需 | 模型/服务自身的许可或使用条款标识 |
| `prompt` | string | 必需 | **提示词全文**（不许写"见聊天记录"） |
| `negative_prompt` / `seed` / `sampler` | string / integer / string | 可选 | 负向提示词 / 随机种子 / 采样器与参数（**要能读懂**） |
| `service_terms_snapshot` | string | 必需 | 使用条款快照的**存放路径或 URL**（不许只写"同意过了"） |
| `output_license_judgement` | string | 必需 | **人给的判断**：`permitted` / `permitted_noncommercial` / `forbidden` / `unresolved` |

> ⚠ **"unresolved" 的后果**：`output_license_judgement = "unresolved"` ⇒ 该资产**不得**被任何渲染管线使用 ⇒ 清单校验直接 FAIL。**不许"先用着再说"**。

完整样例见 [附录 A](#附录-a一个资产条目的完整样例)。

---

## 5. 获取方式纪律

### 5.1 三件套

| 件 | 进不进仓库 | 位置 | 作用 |
|---|---|---|---|
| **清单** | **进** | `apps/<app>/catalog/asset-manifest.json`（§7.1） | 声明"要什么、什么许可、从哪来" |
| **获取脚本** | **进** | `tools/fetch_assets.py`（**Python 只许在 `tools/` 下**，§5.4） | 按清单把字节取回来 |
| **sha256 lockfile** | **进** | `apps/<app>/catalog/asset-lock.json` | 锁住"这个 id 对应这个哈希" |
| 字节本体 | **不进**（默认） | 缓存目录（§7.1） | 渲染时的输入 |

> **为什么清单和 lockfile 要分两个文件**：清单是**人写的意图**（含许可、作者、日期 —— 会随人的认知变化），lockfile 是**机器锁定的哈希**（只随字节变化）。分开 ⇒ 改清单描述不会碰哈希，改哈希不会污染人的判断记录。⇒ 这与 `visual-map.json`（人写）/`run/out/*.request.json`（机器生成）分层是同一条纪律。

### 5.2 lockfile 格式

| 字段 | 类型 | 必需 | 含义 |
|---|---|---|---|
| `format` | string | 必需 | `"simspace-asset-lock/1.0"` |
| `manifest_id` | string | 必需 | 与清单一致（不一致 ⇒ FAIL） |
| `manifest_sha256` | string | 必需 | 清单文件的哈希 ⇒ **锁的是"清单 + 哈希"这个组合** |
| `assets` | object | 必需 | `asset_id → {sha256, bytes}`；**键集合必须与清单条目集合相等**（多一个少一个都 FAIL） |

示例：`"assets": { "mat/bed/perforated": { "sha256": "sha256:3f9a…", "bytes": 184320 } }`

### 5.3 获取脚本的行为契约

> **以下为骨架说明，不是实现。**

| # | 义务 | 判据 |
|---|---|---|
| **G-1 幂等** | 跑两次 ⇒ 第二次不重新下载（若本地哈希已对） | 第二次运行时网络请求数 = 0 |
| **G-2 校验** | 下载后**立刻**算 sha256；**不符 ⇒ 报错退出**，并把坏文件挪走（不覆盖好文件） | 故意改一个字节 ⇒ 脚本报错、退出码 ≠ 0 |
| **G-3 离线可校验** | `--verify` **不联网**，只核对本地缓存的哈希 | 断网 ⇒ `--verify` 仍能全绿 |
| **G-4 不猜** | 上游 404 / 变了 ⇒ 报**结构化错误**（`code` / `expected` / `actual`），**不许**用近似文件顶替 | 上游改版 ⇒ 报"不可得"，不静默换文件 |
| **G-5 有界** | 超时 / 重试次数有上限；不 hang | 下载超时 ⇒ 按上限退出 |
| **G-6 确定性布局** | 缓存内路径由清单的 `cache_path` 决定 ⇒ 同样的清单 ⇒ 同样的布局 | 两次运行后目录树一致 |
| **G-7 幂等的清理** | `--clean` 只删缓存，**不碰清单与 lockfile** | 跑完 `--clean` 后 `git status` 干净 |
| **G-8 缺件可查** | 缺某个资产 ⇒ 列出"缺哪些 + 为什么 + 最后已知哈希" | 缺件报告可读 |

**退出码约定**（与 FHC-1 §6.2 错误对象的风格一致）：

| 码 | 含义 |
|---|---|
| `0` | 全部就绪（已是最新，或全部校验通过） |
| `1` | 用法错（参数不认） |
| `2` | 清单不合法（字段缺失 / 格式不认识 / SPDX 不在白名单） |
| `3` | 哈希不匹配（本地文件坏了，或上游变了） |
| `4` | 资产不可得（网络失败 / 404 / 超时） |
| `5` | 许可未决（`output_license_judgement = unresolved` 等） |

### 5.4 Python 的位置纪律

| 规则 | 说明 |
|---|---|
| Python 只允许出现在 **`tools/` 目录下**（仓库根 `tools/` 或应用侧 `apps/<app>/tools/`） | 与 `cleanup-rust-only.md` 的结论一致：内核（`kernel-rs/`）零第三方依赖、零 Python |
| **不得**在 `kernel-rs/` 里出现 `.py` | 内核 crate 只有 `std`（`Cargo.toml` 的 `[dependencies]` 是空的）；跑测器与生成器都在这个 crate 里 ⇒ 同样不许引 serde/serde_json ⇒ **同理不许引 Python** |
| 获取脚本必须是**独立工具**，不参与内核构建 | `kernel-rs/Cargo.toml` 不因资产获取多出任何依赖 |
| 既有实例 | `tools/make_video.py` · `tools/make_standalone_html.py` · `apps/laser-engraver/tools/preview_stl.py` —— 都在 `tools/` 下 |
| ⚠ **例外要人拍板** | 若将来需要在别处放 Python（例如某个外部渲染器的官方脚本），那是**新纪律**，须走 ADR；本文不预设 |

### 5.5 资产不可得时（对物理流水线的影响）

| 情形 | 物理流水线 | 渲染 | 结论 |
|---|---|---|---|
| 资产缺失 | **照跑、照得出同样的结论**（I4） | 缺件 → 跳过该件 → 进**未覆盖槽**（FHC-1 §8.3） | **不变** |
| 资产哈希不符 | 照跑 | 跳过该件 + 未覆盖槽 + 结构化错误 | **不变** |
| 资产许可未决 | 照跑 | 同上（且清单校验本身就会 FAIL） | **不变** |

> 📌 这正是 I4 的可跑形式：**删掉整个缓存目录重跑物理流水线，判定记录逐字段不变**（FHC-1 §6.4 的第三条）。

### 5.6 与 A17（换后端）的接口

| 资产层要做的事 | 为什么 |
|---|---|
| 清单是**跨后端共享**的 | 换后端只换渲染器，不换"这台机器长什么样"的声明 ⇒ 清单不动 |
| 帧出处里写"本帧用到的资产清单摘要"（如 `asset_manifest_id` + `asset_lock_sha256`） | 换后端时**允许**这个摘要不同（它是出处项）⇒ 符合 A17 的判定表（渲染层 §9.2：出处里的渲染项允许不同） |
| 判定记录里**不得**出现任何资产标识 | I4 / B-2：资产是观感量 |

---

## 6. 许可红线

### 6.1 许可白名单（由人定，机检只查"在不在里面"）

> **范围说明**：本节的白名单同时管**资产**与**库依赖**（Rust crate / vendored 代码 / 参考实现来源）。
> 库依赖的完整政策在 [`dependency-and-reference-policy.md`](./dependency-and-reference-policy.md)（分层准入 · 确定性策略 · CI 机检 C-1…C-10）；本文只负责"**许可义务要落到清单里**"这一条。

**建议默认白名单**（**待拍板**，§13.2）：

| SPDX 标识 | 可否进仓库 | 可否进证据轨 | 必须记录 |
|---|---|---|---|
| `CC0-1.0` | 可（小件可进） | 可 | 来源 URL / 作者 / 日期 / sha256 |
| `CC-BY-4.0` | 可（须生成署名文件） | 可 | **署名文本 + 署名落点** + 其余同上 |
| `CC-BY-SA-4.0` | **待拍板**（SA 对派生产物的传染性） | **待拍板** | 上游链 + SA 义务履行方式 |
| `MIT` / `Apache-2.0` / `BSD-3-Clause` | 可 | 可 | 上游文件内的版权声明**必须原样保留** |
| `CC-BY-NC-4.0` | **禁进仓库** | **禁进证据轨** | 若要用 ⇒ 只能本地展示，且**产物不得分发** |
| `CC-BY-ND-4.0` | **禁**（不许改） | **禁** | — |
| `Proprietary` / 未列出的 | **禁** | **禁** | — |
| `PublicDomain` | 视为 `CC0-1.0` 处理 | 同 | — |
| `SEE LICENSE IN <file>` / `LicenseRef-*` | **必须**把该文件原样收进仓库并登记 | 视该文件而定 | 该文件自身的哈希 |

> **白名单是清单里的 `policy.allowed_licenses`，不是硬编码在脚本里的。** 硬编码 ⇒ 改白名单要改代码；放清单 ⇒ 改白名单是**改一份数据**，且改动在 git diff 里看得见。

### 6.2 义务记录（`license_obligations` 段）

> **库依赖也要写进来**：引入一个 Apache-2.0 的 crate（如 MaterialX）⇒ 它的**署名义务**与**版本**必须能被查到 ⇒ 建议在清单里加一条 `kind = "library"` 的条目（`asset_id = "crate://renderkit/materialx"`），并把 `cargo deny licenses` 的报告作为该条目的 `evidence`。

| 许可族 | 必填子项 | 含义 |
|---|---|---|
| 无义务（`CC0-1.0` / MIT 类） | `attribution_required: false` | 声明"无义务"本身也要写（避免"忘了填"） |
| 署名类（`CC-BY-*`） | `attribution_required: true` + `attribution`（署名文本）+ `attribution_included_in`（署名出现在哪：仓库 `ATTRIBUTION.md` / 帧出处 / 文档） | **署名不是"我们记得提一句"，是"产物里能查到"** |
| 相同方式共享（`CC-BY-SA-*`） | `share_alike: true` + `share_alike_scope`（派生物要不要同许可发布） | ⚠ **这条必须由人判断**（§13.2） |
| 商用限制（`CC-BY-NC-*`） | `commercial_use: false` + `distribution_allowed: false` | 禁商用 ⇒ 产物不得对外分发 |
| 禁止衍生（`CC-BY-ND-*`） | `derivatives_allowed: false` | ⇒ 该资产不许被改格式、不许被烘焙、不许被减面 |
| 需保留声明（`LicenseRef-*` / 自定义） | `custom_terms_ref`（指向仓库内一份原样保留的条款文件） | ⇒ **不许摘要**条款，要**原样**存 |

### 6.3 红线（违反即 FAIL，不是 WARN）

| # | 红线 | 为什么 |
|---|---|---|
| **L-1** | **禁止把许可不明的资产带入** | "不明" ⇒ 无义务记录 ⇒ 无法履行 ⇒ 无法交付 ⇒ 不许进清单 |
| **L-2** | **禁止自造 SPDX 标识** | SPDX 是有限枚举；自造标识 ⇒ 机检失效 |
| **L-3** | **禁止用自由文本代替 SPDX** | 同上；自由文本无法机检 |
| **L-4** | **禁止 `evidence_allowed = true` 而许可义务未落实**（署名文件缺失 / 条款未原样保留） | 证据轨产物要入档、可分发给第三方 ⇒ 义务必须已履行 |
| **L-5** | **禁止把"模型生成"资产的 `output_license_judgement` 留成 `unresolved` 而继续使用** | 不确定 ⇒ 不用 |
| **L-6** | **禁止在派生链里"洗掉"上游义务**（上游 NC/ND，派生物标成 permissive） | §3.2 ⑤ 的"取最严"原则 |
| **L-7** | **禁止资产进入判定记录** | I4 / B-2 |
| **L-8** | **禁止在资产里夹带未登记的第三方内容**（扫描件里的商标/模型生成素材里的可识别物） | §3.2 ③ / ④ |

### 6.4 "许可不明"的三种实际形态（每种都有处置）

| 形态 | 例子 | 处置 |
|---|---|---|
| **来源不清** | "同事发来的一个 glb" | 进仓前查清来源；查不清 ⇒ 不进清单（L-1） |
| **许可存在但未抄录** | 站点写着 CC-BY，但没写是 4.0 还是 3.0 | 抄录**确切版本**；抄不清 ⇒ 不进 |
| **义务存在但未履行** | CC-BY 署名还没写进 `ATTRIBUTION.md` | 可进清单，但 `evidence_allowed = false`，直到义务履行 |

### 6.5 资产与物理真源冲突时的处置

| 冲突 | 处置 |
|---|---|
| 扫描件的尺寸与空间定义里的 `geom_size_*` 不一致 | **以空间定义为准**（SP-41：几何是属性、只读、带出处）⇒ 资产只是"长什么样"；不一致写进帧的**未覆盖槽** |
| 材质的 `params` 被物理函数读到 | **FAIL**（B-12 / E3）⇒ 材质参数只能在视觉层 |
| 资产的纹理密度影响"看得见/看不见"的结论 | ⇒ 这就是 SP-47 的可辨性问题：**纹理只影响观测**，结论必须逐字段不变；变了 ⇒ 是资产被物理读到了 |

---

## 7. 目录与命名约定

### 6.9 ★ 行业标准格式的入口:glTF 2.0(2026-11-22)

资产层**不只**吃自家格式:

| 环节 | 命令 | 说明 |
|---|---|---|
| 源资产 | 外部 CAD/三维软件导出 `.glb`/`.gltf` ⇒ 放进 `apps/<app>/assets/src/` | ★ 外部只负责**产出源文件** |
| 烘焙 | `python3 tools/import_gltf.py --gltf <源> --out apps/<app>/assets/meshes/<件>.mesh.json` | 转成 `simspace-mesh/1.0`；节点变换**烘进顶点** |
| 清单 | `python3 tools/build_asset_manifest.py --app apps/<app>` | 源资产与烘焙件**都**进清单(各自的 sha256) |
| 渲染 | `--geometry-assets apps/<app>/assets/meshes` | 渲染器只吃**烘焙件**(源文件不进渲染链) |

★ **可复现**:重跑导入 ⇒ 与仓库里的烘焙件**逐字节相同**(机检第 13f 项)。
★ **许可**:导入器**不替你判断许可** ⇒ 源资产的许可必须自己核对并写进清单。
★ 与"可以引用外部实现、但不把流水线交给外部软件"的口径一致:
**外部只负责产出源文件(标准格式),仓库自己烘焙、自己渲染、自己判定**。

### 7.0 ★ 本仓库的**第一个实例**(2026-11-21 落地)

| 件 | 是什么 | 位置 |
|---|---|---|
| 资产清单 | 应用的"资产台账"(19 条:1 个真几何资产 + 18 份材质 DSL) | `apps/laser-engraver/assets/manifest.json` |
| 清单生成器 | 扫描资产目录 ⇒ 写清单(带 sha256) | `tools/build_asset_manifest.py` |
| 清单校验器 | **尺子**:哈希 / 许可 / 引用键 / 两栏开关 | `tools/check_asset_manifest.py` |
| 真几何资产 | 圆柱(64 段)· 格式 `simspace-mesh/1.0` | `apps/laser-engraver/assets/meshes/rotary_table.mesh.json` |
| 几何生成器 | 程序化生成真圆柱(可复现) | `tools/gen_mesh_cylinder.py` |

**清单的路径基准**写在 `manifest.root`(相对清单文件自身)⇒ **不许靠猜**。

**几何资产格式 `simspace-mesh/1.0`**(最小面):

| 字段 | 含义 |
|---|---|
| `format` | 恒为 `"simspace-mesh/1.0"` |
| `id` | 资产层键(如 `asset://mesh/rotary_table`) |
| `unit` | 恒为 `"m"` |
| `coordinate_space` | 恒为 `"part-local"`(原点 = 件中心;渲染时平移) |
| `vertices` | `[[x,y,z], …]` |
| `normals` | `[[nx,ny,nz], …]`(**可选**;有 ⇒ 渲染器**逐像素插值** ⇒ 曲面平滑) |
| `triangles` | `[[i,j,k], …]`(顶点下标) |
| `provenance` | 来路与许可(与材质 DSL 同一套口径) |

★ **为什么自己定一个格式**(而不是直接用 glTF):glTF 是**交换标准**、但语义很宽;
  我们只需要"**件局部坐标的三角面**"这一件事 ⇒ 先立最小格式、**渲染器只消费它**;
  将来接 glTF 只需多写一个**转换器**(输出仍是这个格式)⇒ 渲染器与存储层都不用动。

**环境贴图资产格式 `simspace-env/1.0`**(最小面):

| 字段 | 含义 |
|---|---|
| `format` | 恒为 `"simspace-env/1.0"` |
| `id` | 资产层键(如 `asset://env/sky_procedural_01`) |
| `width` / `height` | 等距柱状网格;**第 0 行 = 天顶(+z)** |
| `layout` | 布局声明(行优先 · 行 0 = 天顶) |
| `data` | 行优先的 `[r,g,b]`(线性,0…1) |
| `provenance` | 来路与许可 |

★ 本轮的第一个实例是**程序化生成**的(`tools/gen_env_map.py`)⇒ 许可 CC0、46 KB、可复现;
真实 HDRI 将来走"下载 + lockfile"这条路(§5)。

### 6.10 ★ G8 的**跨实现参考帧**(mitsuba · BSD-3-Clause · 观测侧)

> ★ **这是"派生(⑤)"类**的一个实例:字节由**第三方渲染器**生成 ⇒ 继承上游的全部义务
>   (BSD-3-Clause ⇒ **署名义务** + 免责声明随附)。★ **第三方只在观测侧**:
>   mitsuba 装在 `/tmp` 的 venv 里 ⇒ **不进仓库、不进运行时、内核零依赖不破**。

| 项 | 内容 |
|---|---|
| 上游 | **mitsuba 3.9.1**(渲染器)· 许可 **BSD-3-Clause**(三条:不端称"mitsuba 的官方产品" / 保留版权声明 / 免责) |
| 派生字节(进仓) | `apps/benchmark/refs/<场景>/ours.rgb` · `theirs.rgb`(8bit sRGB 派生帧) · `report.json` · `reference_meta.json` |
| 生成器(进仓) | `tools/g8_mitsuba_render.py`(参考侧)· `tools/g8_bench.py`(三段流水线)· `tools/g8_compare.py`(对拍) |
| 场景(进仓) | `apps/benchmark/scenes/*`(程序化生成 · CC0-1.0)· `apps/benchmark/assets/meshes/sphere.mesh.json`(程序化 · CC0-1.0) |
| 义务记录 | `attribution_required: true` · **attribution**: `Reference frames rendered with mitsuba 3.9.1 (BSD-3-Clause); see apps/benchmark/refs/<scene>/reference_meta.json` · `attribution_included_in`: ① 每份 `reference_meta.json` 的 `renderer` / `mitsuba_version` / `note` 字段 ② 本节 ③ `docs/design/g8-cross-implementation-equivalence.md` 的抬头 |
| 免责声明 | BSD-3-Clause 的免责条款随附:THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND(逐帧元数据里已注明"观测侧产物 · 非交付件") |
| 不可复现的地方 | ★ **逐字节不可复现**:mitsuba 的采样是随机的(种子固定也依赖其内部序列)⇒ 仓库里的 `theirs.rgb` 是**一次**渲染的留存 ⇒ 复跑得到的是**统计意义上相同**的帧,不是逐字节相同 ⇒ 报告里的数有**采样噪声**(⇒ 阈值按实测留了余量) |
| 红线 | ★ L-1:不许把 mitsuba 的**字节本体**当我们的资产 ⇒ 只进**派生帧 + 元数据**;★ 第三方**不进** `Cargo.toml` / `kernel-rs` / `renderkit` 的依赖 |

### 7.1 目录布局

| 路径 | 进仓库？ | 谁写 | 说明 |
|---|---|---|---|
| `apps/<app>/catalog/asset-manifest.json` | **是** | 人 | §4 的清单 |
| `apps/<app>/catalog/asset-lock.json` | **是** | 工具 | §5.2 的锁文件 |
| `apps/<app>/catalog/ATTRIBUTION.md` | **是** | 人/工具生成 | 署名汇总（§6.2） |
| `<cache>/download/<space_id>/…` · `<cache>/generated/<space_id>/…` | **否** | 获取脚本 / 生成器 | 下载类 / 程序化·派生类字节 |
| `<cache>` 的根位置 | — | — | **默认在仓库外**（如 `~/.cache/simspace/assets/`）；若放仓库内，必须被 `.gitignore` 覆盖 |

> ⚠ **`.gitignore` 是这条纪律的最后一环**：缓存目录在仓库内时，**必须**确认它被忽略；CI 里加一条"缓存目录里的文件数 > 0 ⇒ 检查它没被 git 跟踪"的机检（§8 M-11）。

### 7.2 引用键的对应关系

> **关键约束**：资产清单里的 `asset_id` 与 FHC-1 的 `geometry_ref` / `material_ref` 必须是**同一套键**，否则渲染器要靠"猜"来对账。

| 既有键 | 出现在哪 | 形态 | 对应资产清单的什么 |
|---|---|---|---|
| `geometry_ref` | FHC-1 §4.2 `parts[].geometry_ref` | `glb://machine#column_left` | `asset_id` 里指向几何资产的条目（`kind = geometry`） |
| `material_ref` | FHC-1 §4.2 `parts[].material_ref` | 资产层键 | `asset_id` 里指向材质/纹理资产的条目（`kind = material` / `texture`） |
| `source: {id, version}` | `visual-map.json` 的 `parts[]` / `lights[]` / `materials[]` | `{id, version}` | **同名同形**：`source.id` 指"谁做的"，`source.version` 指"哪一版" |
| `definition_hash` / `state_hash` | FHC-1 §4.2 | `"<algo>:<hex>"` | 清单的 `manifest_sha256` 与 lockfile 用**同形**写法 |

**示例对照**：

```jsonc
// FHC-1 帧里（物理 → 渲染）
{ "part_id": "bed", "geometry_ref": "glb://machine#bed", "material_ref": "asset://mat/bed/perforated" }
// 资产清单里（人写的声明）
{ "asset_id": "mat/bed/perforated", "kind": "material", "category": "procedural",
  "license": "CC0-1.0", "source": {"id": "procedural", "version": "1.0"}, … }
```

| 规则 | 为什么 |
|---|---|
| 资产引用键**必须**带 `asset://` 或 `glb://` 前缀 ⇒ **命名空间可辨** | 否则"资源名"和"资产名"会撞车（既有渲染层已经用 `glb://` 这个形状） |
| `asset_id` 与 `material_ref` **必须字面相等** | 否则渲染器要查表 ⇒ 查表就是"私藏参数"（I6） |
| `asset_id` 与 `used_by` 里的 `part_id` **必须能互相查通** | 可反查（SP-44 / I5）的延伸：件 → 资产 → 清单条目 → 许可 |

### 7.3 命名规则

| 段 | 规则 | 例 |
|---|---|---|
| 前缀 | 按形态分：`geo/` `mat/` `tex/` `env/` `fnt/` `aud/` `gen/` | `mat/bed/perforated` |
| 归属 | 中段是宿主件 id（`part_id`）或绑定项 id | `mat/laser_head/brushed` |
| 变体 | 末段是变体名（无变体则省略） | `mat/bed/perforated@large-500` |
| 字符 | 小写 + `_` + `-`；**不许**空格、中文、路径分隔符 | — |
| 长度 | ≤ 64 字符 | — |
| 稳定性 | `asset_id` 一旦发布**不可改**（改了就断引用链）；内容变了 ⇒ **改 `sha256` + `version`，不改 id** | — |

### 7.4 与既有 `media/` 目录的关系

`apps/laser-engraver/media/` 里已有一批产物（`machine-model.*` · `visual-model.*` · `error-curves.*`）。它们**不是资产**，是**本仓生成的产物**：

| 判据 | 产物（media/） | 资产 |
|---|---|---|
| 谁生成 | 本仓的 Rust 二进制（`machine_model` / `visual_model` / `le_video`） | 外部来源 |
| 在清单里 | **不登记**（本仓自产 ⇒ 无外部许可） | 登记 |
| 能否重建 | 能（`media/README.md` 已给出重建命令） | 靠获取脚本 + lockfile |

> ⚠ **要分清的三件事**：**资产**（外部字节）· **产物**（本仓生成的字节）· **缓存**（本仓生成但可重算的字节）。只有第一类需要许可清单。

---

## 8. CI 与机检

### 8.1 机检项清单（每条都可写成一条检查）

| # | 检查 | 判据 | 严重度 | 落点 |
|---|---|---|---|---|
| **M-1** | 清单格式合法 | `format` 认识；必需字段齐全；类型对 | **FAIL** | 新增检查项（§11） |
| **M-2** | `asset_id` 唯一 | 无重复 | **FAIL** | 同上 |
| **M-9** | 缓存路径是相对路径 | 无绝对路径、无 `..` | **FAIL** | 同上 |
| **M-3** | SPDX 在白名单内 | 每条 `license` ∈ `policy.allowed_licenses` | **FAIL** | 同上 |
| **M-4** | 无自造/自由文本许可 | `license` 匹配 SPDX 标识形状 | **FAIL** | 同上 |
| **M-5** | 哈希形状对 | `sha256` 匹配 `^sha256:[0-9a-f]{64}$` | **FAIL** | 同上 |
| **M-6** | lockfile 键集合 == 清单条目集合 | 多一个少一个都判 | **FAIL** | 同上 |
| **M-7** | lockfile 哈希 == 清单哈希 | 逐条相等 | **FAIL** | 同上 |
| **M-8** | 本地缓存哈希 == lockfile | 跑 `--verify`（离线） | **FAIL** | 同上 |
| **M-10** | 引用键对得上 | `material_ref` / `geometry_ref` 在清单里有对应 `asset_id` | **FAIL** | 同上 |
| **M-11** | 缓存目录未被 git 跟踪 | 缓存里若有文件，`git ls-files` 必须为空 | **FAIL** | 同上 |
| **M-12** | 义务字段齐 | CC-BY ⇒ `attribution` 非空；`ND` ⇒ `derivatives_allowed=false`；自定义条款 ⇒ 条款文件在仓库里且哈希匹配 | **FAIL** | 同上 |
| **M-13** | 模型生成未决即禁用 | `output_license_judgement ∈ {unresolved}` ⇒ 该资产 `display_allowed` 必须为 `false` 且**不得被渲染管线引用** | **FAIL** | 同上 |
| **M-14** | 证据轨准入 | `evidence_allowed=true` ⇒ E-1…E-4 全过 | **FAIL** | 同上 |
| **M-15** | 派生链完整 | 派生类：上游 `from` 非空、工具版本非空、上游哈希与上游清单一致 | **FAIL** | 同上 |
| **M-16** | 许可未申的资产不得进主仓 | 仓库里出现清单外的二进制资产文件 ⇒ 报出来 | **WARN** | 同上 |
| **M-17** | 判据目录里没有资产标识 | 全部判定记录的作用对象里不出现 `asset_id` / `material_ref` | **FAIL** | 同上（I4 / B-2） |
| **M-18** | Python 只在 `tools/` 下 | `kernel-rs/` 下无 `.py`；新增 `.py` 不在 `tools/` ⇒ 报出来 | **FAIL** | 同上 |
| **M-19** | 帧出处可追到清单 | 帧 manifest 的资产段写的 `asset_id` 在清单中存在 | **FAIL** | 同上（I6） |
| **M-20** | 文档登记 | 本清单对应的设计文档在 `docs/design/README.md` §2 登记 | **FAIL** | `selfcheck.py`（既有机制） |

### 8.2 机检与人工判断的分界（**重要**）

> **库依赖的机检**（许可白名单 / 漏洞 / `Cargo.lock` 锁死 / 内核零依赖 / 可选后端可删）由 [`dependency-and-reference-policy.md`](./dependency-and-reference-policy.md) §9 承担（C-1…C-10）；本节只管**资产侧**。

| 能机检 | 只能人判 |
|---|---|
| 字段齐不齐、类型对不对、SPDX 在不在白名单 | 这个模型输出的许可条款到底允不允许商用 |
| 哈希对不对、引用键对不对得上 | 这份 CC-BY-SA 的派生物要不要同许可发布 |
| 义务字段有没有填 | 这张扫描图里有没有第三方可识别物 / "商用友好"是不是真的友好 |

> 📌 **本文的立场**：**不做许可自动推断**。机器查"字段齐不齐"，人给"能不能用"。这两件事混在一起 ⇒ 就会有人开始信机器的结论 ⇒ 那正是"看起来对"变成撒谎通道的路径（B-1）。

### 8.3 CI 的三条流水线

| 流水线 | 何时跑 | 做什么 | 失败后果 |
|---|---|---|---|
| **清单静态检查** | 每次提交 | M-1…M-7 · M-9…M-12 · M-14…M-20（**不需要网络**） | 拒绝合并 |
| **缓存校验**（`--verify`） | 每次提交 / 手动 | M-8（**离线**） | 拒绝合并 |
| **获取演练** | 手动 / 定期 | 删缓存 → 重新取 → 哈希对得上（**需要网络**，失败**不阻塞合并**，但发告警） | 告警 |

> **为什么"获取演练"不阻塞合并**：网络抖动是环境问题，不是资产问题 ⇒ 不该让人学会"绕过 CI"。但它必须**存在** ⇒ 否则"可复现获取"只是一句口号。

---

## 9. 不做的事

| 不做 | 为什么 |
|---|---|
| **不做资产市场** | 没有统一的注册、分发、版本协商机制；本仓库只需要"自己声明 + 自己取回" |
| **不做运行时下载** | ① 违反 R7（失败有界）：运行期依赖网络 ⇒ 结论不可复现 ② 渲染产物会依赖"那天的上游"（I4）③ 与"逐位可复现"（证据轨）冲突 |
| **不做许可自动推断** | §8.2：机器查格式，人给判断 |
| **不做"资产去重/优化"服务** | 美术工具链的事；本仓库只管"能不能用、能不能查" |
| **不在资产里存物理量** | 材质参数不得被物理函数读（B-12 / E3） |
| **不把资产写进判定记录** | I4 / B-2 |
| **不新增系统概念** | 六类 / 三动作 / 四槽一条不动；清单与 lockfile 只是**两个新文件格式** |
| **不规定具体引擎的资产商店** | 引擎可换（A17 / SP-48）；本清单是后端无关的声明层 |
| **不做"没登记就用"的兜底** | L-1：不明 ⇒ 不用 |

> 📌 **关于"不做运行时下载"要再说一句**：这是与"资产默认不进仓"配套的。若哪天允许运行期下载，**证据轨立刻失去逐位可复现性** ⇒ 那是一次架构级变更，须走 ADR，不是本文能定的。

---

## 10. 与既有真源、ADR 的对应关系

> **本文不新增任何系统概念**。下表逐条说明本文内容落在既有机制里。

| 本文内容 | 既有落点 | 是否新增 |
|---|---|---|
| 资产默认不进主仓 | §1.2 的三条理由（与 ADR-0047 的"产物分层"同族） | 否 |
| 资产只影响观测 | SP-41 / SP-54 / SP-55 / SP-56 / R3 | 否 |
| 资产不得进判定记录 | I4 / B-2 / SP-42 | 否 |
| 帧出处写资产出处 | I6 / SP-43 / FHC-1 §8.2 `provenance` | 否 |
| 换后端时资产清单不动 | A17 / SP-46 / SP-48 | 否 |
| 资产缺失不影响物理结论 | I4 / FHC-1 §6.4 | 否 |
| 材质/纹理/光源/细节只在视觉层 | SP-55 / SP-56 / SP-62 · visual-binding 的 `materials` / `lights` / `details` 段 | 否 |
| 资产缺料 ⇒ 进未覆盖槽 | SP-44 / SP-45 / FHC-1 §8.3 | 否 |
| `source: {id, version}` 出处风格 | `visual-map.json` 既有写法 | 否 |
| `"<algo>:<hex>"` 哈希风格 | FHC-1 `definition_hash` / `state_hash` | 否 |
| 结构化错误与退出码风格 | FHC-1 §6.2 · `conformance/store-format.md` | 否 |
| Python 只在 `tools/` | `cleanup-rust-only.md` · ADR-0040（内核零第三方依赖） | 否 |
| 渲染器是外部程序 / 产物分层 | ADR-0040 / ADR-0043 / ADR-0047 / ADR-0048 | 否 |
| **资产清单格式** | — | **一个新文件格式**（不是新概念） |
| **sha256 lockfile** | — | **一个新文件格式**（不是新概念） |
| **许可白名单（人定）** | — | **一份数据**（放在清单里，不在代码里） |

**若要落 ADR，建议拆两条**（正文不可变惯例）：

| ADR | 主题 | 状态 |
|---|---|---|
| ADR-00XX | 资产来源与许可清单（格式 + 获取纪律 + 许可红线） | 讨论稿 |
| ADR-00YY | 资产不进主仓、只进清单 + lockfile（可复现获取纪律） | 讨论稿 |

---

## 11. 落地清单与验收标准

### 11.1 P0 · 清单与机检（**先做，不放任何资产**）

| # | 任务 | 验收 |
|---|---|---|
| P0-1 | 定清单格式（§4）+ 写字段说明 | §4.3 的字段表逐条有示例；M-1/M-2/M-5 全过 |
| P0-2 | 写清单静态检查（可放 `tools/`，不破内核纪律） | M-1…M-7 · M-9…M-12 · M-14…M-18 全过 |
| P0-3 | 写 lockfile 与锁校验 | M-6 / M-7 全过 |
| P0-4 | 写获取脚本骨架（幂等 / 校验 / `--verify` / 有界） | G-1…G-8 全过；退出码表符合 §5.3 |
| P0-5 | 建 `ATTRIBUTION.md` 生成 + 引用键对账（`material_ref` ↔ `asset_id`） | CC-BY 类资产的署名文本逐条出现；M-10 全过 |

### 11.2 P1 · 接入第一个真实外部资产

| # | 任务 | 验收 |
|---|---|---|
| P1-1 | 挑一个**CC0 贴图**作为试点 | 清单条目字段全；M-14 全过 |
| P1-2 | 写获取脚本 | 断网时 `--verify` 仍全绿（G-3） |
| P1-3 | 在渲染侧挂上去 | 帧可出；帧出处有 `asset_id`；M-19 全过 |
| P1-4 | 跑抗性：删缓存重跑 | 物理结论逐字段不变（I4）；缺件进未覆盖槽 |

### 11.3 P2 · 扩展到其余四类

| # | 任务 | 验收 |
|---|---|---|
| P2-1 | 程序化类登记 | `sha256` 记生成器哈希；`source.id = "procedural"` |
| P2-2 | 自采类登记 | `capture` 段齐全；第三方可识别物已判 |
| P2-3 | 模型生成类登记 | `generation` 段齐全；默认 `evidence_allowed = false` |
| P2-4 | 派生类登记 | `derivation` 段齐全；上游哈希逐条对得上（M-15） |
| P2-5 | 四个 `used_by` 引用对账 | 每条的 `used_by` 都能在 `visual-map.json` 查到（M-10 的另一面） |

### 11.4 风险

| 风险 | 处置 |
|---|---|
| 清单长到没人维护 | 只登记**实际被引用**的资产；CI 查"清单里的条目没被任何 `used_by` 引用 ⇒ WARN" |
| 白名单被当成"自动许可" | 白名单是**默认拒绝**的白名单，不是"通过许可"；每条仍要人签字（`notes` 写理由） |
| 缓存被误提交 / 上游消失 / 资产进入判定记录 | M-11 + `.gitignore` 双保险；保留 lockfile 的最后已知哈希并**报不可得**、不顶替；M-17（红线不是配置项） |

---

## 12. 反例库

| # | 错误做法 | 为什么错 | 正确做法 |
|---|---|---|---|
| X1 | 把 HDRI 直接提交进仓库 / 清单里写 `"license": "free for personal use"` | 体积 + 许可面 + 会被改 / 不是 SPDX ⇒ 机检失效 | 清单 + 获取脚本 + lockfile；查确切条款，查不到 ⇒ 不进 |
| X3 | 清单里写 `"license": "MIT"` 但实际是 GPL | 撒谎 | 按真实条款写 |
| X4 | 下载后不校验哈希，"看着对就行" / 锁文件与清单各写各的哈希 | 上游可能换了 / 两份真源 | 立刻算 sha256，不符 ⇒ 报错退出；lockfile 锁清单 + 锁条目 |
| X6 | 渲染器内部按名字猜材质文件 / CC-BY 资产用了但没写署名 | 私藏参数（I6）/ 义务未履行 | `material_ref` 显式给；`ATTRIBUTION.md` + 帧出处可查 |
| X8 | 模型生成的图当"官方素材" / 扫描件当尺寸真源 | 许可未决 + 不可复现 / SP-41：几何真源在空间定义 | 标 ④ 类默认禁进证据轨；资产只是外观，不一致进未覆盖槽 |
| X10 | 派生资产洗掉上游的 NC 标记 | L-6 | 取最严上游 |
| X11 | 运行期去网上抓 HDRI | 破坏可复现 + R7 | 只在获取阶段取 |
| X12 | 用近似文件顶替下架的资产 / 在 `kernel-rs/` 里塞 Python 脚本做获取 | 静默换东西 / 破内核纪律（ADR-0040） | 报"不可得" + 保留最后已知哈希；脚本放 `tools/` |
| X13 | 把 `asset_id` 写进判定记录 / 资产名与 `material_ref` 对不上而查表兜底 | I4 / B-2；两个真源 | 只进帧出处；字面相等（M-10） |

---

## 13. 自检清单与待人拍板

### 13.1 实现者自检清单（贴墙）

- [ ] 清单文件里**每条**资产都有：SPDX 标识、来源 URL 或生成信息、作者、获取日期、sha256、适用后端、`evidence_allowed`
- [ ] 哈希全部写成 `"sha256:<64 hex>"`，与 lockfile 逐条相等；lockfile 的键集合与清单条目集合**完全相等**
- [ ] 获取脚本跑两次 ⇒ 第二次不下载；断网 ⇒ `--verify` 仍全绿；哈希不符 ⇒ **报错退出**且不覆盖好文件
- [ ] 缓存目录**未被 git 跟踪**（M-11）；Python 脚本只在 `tools/` 下（`kernel-rs/` 里没有 `.py`）
- [ ] `material_ref` / `geometry_ref` 与清单里的 `asset_id` **字面相等**
- [ ] CC-BY 类资产的署名出现在 `ATTRIBUTION.md` 与帧出处里
- [ ] 模型生成资产的 `output_license_judgement` **不是** `unresolved`
- [ ] 派生资产的 `derivation.from` 里每个上游哈希都对得上
- [ ] 判定记录里**没有**任何资产标识（M-17）
- [ ] 删掉整个缓存目录重跑 ⇒ 判定记录逐字段不变（I4）；换渲染后端 ⇒ 判定记录逐字段相同（A17）
- [ ] 缺件时帧的**未覆盖槽**里写清了缺了什么

### 13.2 待人拍板（3–6 条）

| # | 问题 | 选项 | 建议 | 影响 |
|---|---|---|---|---|
| **Q1** | **CC-BY-SA 允不允许进仓库 / 进证据轨？** | ①全禁 ②允许进仓但派生物必须同许可 ③允许且视为普通 BY | ②（SA 的传染性对"派生"这条链太危险，先禁派生） | 决定 §6.1 白名单两行 |
| **Q2** | **模型生成资产是否允许进证据轨？** | ①永不 ②人逐条放行 ③按生成服务白名单自动放行 | ①（默认永不，人可在清单里改这一位） | 决定 `evidence_allowed` 的默认与 §4.4 |
| **Q3** | **小件资产（< 1 MB）可否直接进仓库？** | ①一律不进 ②CC0/MIT 且逐位稳定可进 ③按应用自定阈值 | ②，且**进仓也要登记** | 决定 §3.2 ②的例外条款与 `.gitignore` 范围 |
| **Q4** | **缓存目录的默认位置？** | ①仓库外 `~/.cache/simspace/assets` ②仓库内 `.cache/`（靠 gitignore） | ①（仓库外 ⇒ 天然不会被提交） | 决定 §7.1 与获取脚本默认参数 |
| **Q5** | **清单归谁维护？** | ①应用作者自维护 ②统一由资产负责人维护 ③CI 只查不审 | ① + ③（CI 只做格式与白名单机检，**许可判断留给人**） | 决定 §8 的责任划分 |
| **Q6** | **本设计文档是否登记进 `docs/design/README.md` §2？** | ①登记（`selfcheck.py` 不报 FAIL）②不登记（本文声明自己是草稿） | ①（仓库纪律 §5.1 要求新增设计文档必须登记） | ⚠ **本次未登记**：本任务限定"只新建一个文件、严禁修改其他文件" ⇒ 登记动作留给下一轮 |

> **Q6 的说明**：[`design/README.md`](./README.md) §5 规则 1 写明"新增设计文档 ⇒ 在本表 §2 登记（否则 `selfcheck.py` 报 FAIL）"。本文作为新增设计文档**应当**登记，但登记意味着修改 `README.md` —— **与本次任务"只新建一个文件"的约束冲突**，故显式记下这条待办，**不自行修改**。

---
## 附录 A：一个资产条目的完整样例

> **骨架说明，不是实现。** 示例数据为占位。下面给三条（①程序化 / ②下载 / ④模型生成）；
> ③自采与⑤派生只在对应位置多一个 `capture` / `derivation` 段（字段见 §4.5–§4.7），条目其余字段完全同形。

```jsonc
{
  "format": "simspace-asset-manifest/1.0",
  "manifest_id": "le-engraver-visual",
  "space_id": "le-engraver",
  "note": "本应用视觉层用到的外部资产。字节本体不进仓库。",
  "policy": {
    "allowed_licenses": ["CC0-1.0", "CC-BY-4.0", "MIT", "Apache-2.0"],
    "deny_derivatives": false, "evidence_allowed": true, "require_attribution_file": true },
  "assets": [
    {                                    // ① 程序化
      "asset_id": "mat/bed/perforated",
      "kind": "material", "category": "procedural", "format": "procedural-texture",
      "sha256": "sha256:0000…",           // 程序化类:记生成器的哈希
      "license": "CC0-1.0",
      "license_obligations": { "attribution_required": false },
      "source": { "id": "procedural", "version": "1.0" },
      "author": "simspace (本仓)", "acquired_on": "2026-11-21",
      "applies_to_backends": ["cprime", "alt_raster", "any"],
      "evidence_allowed": true, "display_allowed": true,
      "role": "decorative", "used_by": ["bed"],
      "cache_path": "generated/le-engraver/bed_perforated",
      "notes": ["逐位可复现:整数定点纹理(SP-63 口径)"]
    },
    {                                    // ② 下载
      "asset_id": "env/studio_small_09",
      "kind": "hdri", "category": "download", "format": "hdr", "bytes": 2097152,
      "sha256": "sha256:9c11…",
      "license": "CC0-1.0",
      "license_obligations": { "attribution_required": false },
      "source": { "id": "ambientcg", "version": "1.0" },
      "source_url": "https://example.org/assets/studio_small_09_v1.0.hdr",
      "author": "Example Studio", "acquired_on": "2026-11-03",
      "applies_to_backends": ["blender", "ue5", "any"],
      "evidence_allowed": false, "display_allowed": true,
      "role": "decorative", "used_by": ["key", "fill"],
      "cache_path": "download/le-engraver/env/studio_small_09.hdr",
      "notes": ["环境光只影响观测;换它判定结论不变(SP-54)"]
    },
    {                                    // ④ 模型生成（generation 段字段见 §4.7）
      "asset_id": "tex/head/nozzle_ai@large-500",
      "kind": "texture", "category": "model_generated", "format": "png", "bytes": 1048576,
      "sha256": "sha256:7d3e…", "license": "LicenseRef-proprietary-generated",
      "license_obligations": {
        "custom_terms_ref": "apps/laser-engraver/catalog/ASSET-LICENSE-modelgen.md"
      },
      "source": { "id": "example-model-service", "version": "2026-03" },
      "author": "Example Model Service", "acquired_on": "2026-11-19",
      "applies_to_backends": ["blender"],
      "evidence_allowed": false, "display_allowed": true,
      "role": "decorative", "used_by": ["laser_head"],
      "cache_path": "download/le-engraver/tex/head/nozzle_ai_large-500.png",
      "generation": {
        "model": "example-model-service", "model_version": "2026-03",
        "model_license": "LicenseRef-proprietary-generated",
        "prompt": "anodized aluminium nozzle macro photo, neutral studio light, square",
        "negative_prompt": "text, watermark, logo", "seed": 12345,
        "sampler": "default/20 steps/cfg 7.0",
        "service_terms_snapshot": "apps/laser-engraver/catalog/ASSET-LICENSE-modelgen.md",
        "output_license_judgement": "permitted_noncommercial" },
      "notes": ["★ 模型生成:不可逐位复现 ⇒ 默认不进证据轨(§4.4)"]
    }
  ]
}
```

---

## 附录 B：术语中英对照

| 中文 | English | 中文 | English |
|---|---|---|---|
| 资产 | asset | 派生 / 烘焙 | derived / baked |
| 资产清单 / 条目 | asset manifest / entry | 证据轨 / 展示轨 | evidence track / display track |
| 出处 | provenance / source | 未覆盖槽 | uncovered slot |
| 许可 | license | 幂等 | idempotent |
| 锁文件 | lockfile | 离线可校验 | offline-verifiable |
| 获取器 / 获取脚本 | fetcher / fetch script | 程序化 / 自采 / 模型生成 | procedurally generated / captured / model-generated |

---

**（完）**
