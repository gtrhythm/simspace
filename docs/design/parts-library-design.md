# 零件库(标准件库)设计稿

> **一句话**:框架已有两个「一等内容」的库(物理机制库 `models/`、几何与工艺真值 `catalog/`+`standards/`),
> 但**「件」本身没有库** ⇒ 于是同一件在十几个体例里各写各的(实测:六台 catalog 里零件相关文件有 **12 种体例**,
> 每台取其中几个),而**外购件那一格全是逐件从零补的**(实测:外购件 257 件里 **50 件不就绪**,自制件 **84/84 全就绪**)
> ⇒ ⇒ 本稿给出**一个库、三个层、条目五段**的形态,并把「建模期约束」落到可机检的两时机上。
>
> **状态**:**设计稿**(2026-12-29)· 状态 = 待拍板 · **本稿不改任何代码**。
> **边界**:★ **不新增系统概念** · 不改扩展 C ABI · 不动三动作 / 装载两阶段 / 判定记录四槽。
> 相关:[`object-projection-chain.md`](./object-projection-chain.md)(投影链与关系三落点)· [`../adr/0054-physical-model-library.md`](../adr/0054-physical-model-library.md)(物理模型库=第一等公民)· [`../adr/0067-object-first-class-and-export-pipeline.md`](../adr/0067-object-first-class-and-export-pipeline.md)(对象一等化)· [`../adr/0071-motion-expectation-contract.md`](../adr/0071-motion-expectation-contract.md)(运动期望契约)· [`../standards/README.md`](../../standards/README.md)(材料/工艺标准库骨架)。

---

## 1 · 动机:为什么是现在

### 1.1 三个落点,两处断点

| 落点 | 管什么 | 真源 | 现状 |
|---|---|---|---|
| **模型层** | 仿真算什么(成员/量/判据) | 空间定义 `apps/<app>/space/*.json` | 六台 315 个成员,材料声明覆盖 **telehand 20.0% · coffee 68.8% · laser 18.5% · lab-thermal 0% · flap-plane 0% · rc-plane 0%** |
| **装配层** | 装出来长什么样(件/挂接/配合) | `design/{parts,joints}.json` + `catalog/objects.json` | 只有 flap-plane 有零件表(65 件)与装配清单(96 条);其余四台**没有** |
| **制造层** | 能不能下单(材料/工艺/公差/出处/信任) | `manufacturing/**` + `catalog/parts-*.json` | 逐件写;就绪七项**只在这一层量** |

⇒ **断点一(建模期)**:制造层的约束**到不了模型层** ⇒ 「建模时只能用标准内的东西」今天**无法检查**。
⇒ **断点二(发布期)**:外购件属性**逐件从零补** ⇒ 257 件里 50 件不就绪。

### 1.2 实测基线(全部可复跑)

| 数字 | 值 | 怎么量的 |
|---|---|---|
| 六台制造件总数 / 就绪 | **453 / 403**(89%) | `python3 tools/package/order_readiness.py`(已入册 `apps/*/manufacturing/readiness.json`) |
| 自制件就绪 | **84/84**(coffee 18·lab 5·laser 2·flap 45·rc 14) | 同上 |
| 外购件就绪 | **207/257** ⇒ **50 件不就绪** | 同上(telehand 未拆分,但它 112/112 全就绪 ⇒ 不影响缺口数) |
| 缺口类型 | **出处未声明 ×32**(coffee)· **材料未声明 ×18**(flap 11 + rc 7)· **外购件缺订购链接/型号 ×7**(rc)⇒ 合计 **50 件 / 57 个缺口标签** | 同上 |
| 零件相关 catalog 体例 | **12 种**(`parts-made` / `parts-mechanics` / `parts-electronics` / `parts-motors` / `parts-gauge` / `parts-standard` / `parts-from-package` / `parts.json` / `part_members` / `objects` / `visual-map` / `motion-expectations`)⇒ 每台取其中 5–21 个 | `ls apps/*/catalog/`(2026-12-29) |
| 同一个「材料」的三种写法 | `parts-made.json` 里是自由文本 `"ply 3 mm"`;空间定义里是散文 `"铝 6061-T6 3 mm"`;受控 id 在 `standards/materials.json` 里是 `birch_plywood` | `apps/flap-plane/catalog/parts-made.json` · `apps/telehand/space/*.json` · `standards/materials.json` |
| 材料词表 | 模型侧 **9 种写法 → 9 个受控 id,未归一 0** | `python3 tools/validate/measure_material_conformance.py` |
| 界面参数 | **5 个材料对全部「未给」** ⇒ flap-plane 53 个面用的是**同一个广播默认值**(μ 0.15 · 承压 3.0 MPa · 抗拔 4.0 MPa,抗拔对胶/销/榫同值) | 同上 |
| 物理机制库 | **107 条**(`models/catalog.json`),每条带 `id@version`/`kind`/`tier`/`domain`/`scope`/`reads`/`writes`/`depends`/`supported`/`authority` | `models/catalog.json` |
| 库的三份表示 | 注册表 ⇄ 能力清单 ⇄ CLI 视图,**三方对齐机检已有** | `tools/validate/check_library_truth.py` |
| 材料声明可派生性 | flap-plane **58/160** 可从 `design/parts.json` 派生(`ply`/`steel`);其余五台无零件表 ⇒ 只能靠已有声明 | `python3 tools/validate/measure_material_conformance.py` |

### 1.3 现有原料:同一件事,十几个体例

| 现有文件 | 它已经是什么 | 离「库条目」差什么 |
|---|---|---|
| `catalog/parts-made.json` | 自制件清单:`item_no/id/name/material/process/qty/thickness_mm/net_area_mm2/mass_g/nested/cut_file/library_refs/source` | 材料/工艺是**自由文本**;没有物理机制引用;没有公差结构化;没有信任证据 |
| `catalog/parts-electronics.json` | 电子件清单:`vendor_model/key_specs/unit_price_cny/source_url/source_checked/uncertainty/make_or_buy/tolerance_band` | `key_specs` 是自由 dict;`tolerance` 写成字符串 `"未声明(目录未给)"`;**没有物理机制**;没有运动期望 |
| `catalog/parts-mechanics.json` | 力学件清单 | 体例与上面两套不同 |
| `catalog/parts-motors.json` / `parts-gauge.json` / `parts-standard.json` / `parts-from-package.json` / `parts.json` | 各台自选的一堆同类表 | 命名与字段各写各的;**没有统一 id 空间** |
| `catalog/part_members.json` | 件 ⇄ 成员映射 | 是映射,不是库 |
| `catalog/objects.json` | **对象 = 零件**,描述由生成器产出,字段带 `provenance`(ADR-0067) | 是**某台 app 的**对象清单,不是**跨 app 可复用的件库** |
| `catalog/motion-expectations.json` | ADR-0071 的运动期望:可证伪三件套 `source`/`applies_if`/`falsifiers` + `attribution` 四类 | ★ **只到「有没有动」**(`geometry`/`state`/`none` 三档)⇒ 「怎么动」没有 |

⇒ ⇒ **结论**:原料**齐全**,缺的是**一个统一的条目体例 + 一处真源 + 一道双向核对**。

---

## 2 · 设计原则(五条)

| # | 原则 | 依据 |
|---|---|---|
| **P1** | **一份真源 · 分层引用**:件库只**引用**材料/工艺/机制,不再各写一份数值 | ADR-0054 的「目录会漂 ⇒ 必须有双向核对机检」;§1.3 的三种写法 |
| **P2** | **条目 = 五段**(身份规格 / 几何 / 物理机制 / 运动期望 / 出处),缺哪段**显式写「未给」**,不许留空也不许编 | `catalog/mesh-props.json` 的先例:`"mass_props": {"判定":"不可判定","原因":"catalog 里查不到密度(候选:ble_board)"}` |
| **P3** | **机制不新写 —— 组合已有的 107 条** | ADR-0054 的先例:「齿轮啮合 = 几何 + 运动学 + 接触 + 强度四类条目挂一个成员对」⇒ **零件的力学 = 若干机制 id 的组合** |
| **P4** | **不支持的机制不进 ABI** ⇒ 件也不进 | ADR-0054:`supported=false` 的条目不进 ABI ⇒「调用方不会拿到看起来能跑、其实判不了的物理」⇒ 同理**件** |
| **P5** | **能查到的查得到,查不到的显式登记** ⇒ 「未给」是一等状态,不是失败 | `standards/` 的 39 条「未给」体例;`fidelity.json` 的 `known_boundaries` 体例(ADR-0076) |

---

## 3 · 库条目体例(核心)

### 3.1 总表

| 段 | 字段 | 取值来源 | 现状(2026-12-29) |
|---|---|---|---|
| **① 身份与规格** | `id` / `kind` / `name` / `vendor` / `vendor_model` / `spec` | 人写 | ✔ 散在 12 体例里 |
| | `material` | **引用** `standards/materials.json` 的 id | ⚠ 六台成员带材料仅 17/10/5/0/0/0 |
| | `process` | **引用** `standards/processes.json` 的 id | ⚠ 多为自由文本(`"激光切割"`) |
| | `interface` | **引用** `standards/interfaces.json` 的材料对 | ✘ 5 对全「未给」 |
| | `qty` / `tolerance_band` | 人写 | ⚠ `tolerance` 多为字符串 `"未声明(目录未给)"` |
| **② 几何引用** | `geometry_ref` / `geometry_sha256` / `materialization` | 网格资产 + DXF/STEP | ✔ `assets/meshes/` · `manufacturing/sheets/*.dxf` 已有 |
| **③ 物理机制** | `mechanics: [{id, role}]` | **引用** `models/catalog.json` 的 `id@version` | ✔ 107 条在册;✘ **目前没有件引用它们** |
| | `doF` / `interface_ports` | 声明 | ✘ **今天没有**(件不知道自己几个自由度) |
| **④ 运动模式期望** | `expectations: [{source, applies_if, falsifiers}]` + `attribution` | ADR-0071 三件套 | ⚠ 只有 3 台有 `motion-expectations.json`;且**只到 presence** |
| **⑤ 出处与信任** | `source` / `source_url` / `source_checked` / `trust_source` / `uncertainty` / `make_or_buy` | 人写 | ⚠ coffee 32 件「出处未声明」· rc-plane 7 件「缺链接/型号」 |

### 3.2 段一 · 身份与规格

```json
{
  "id": "screw_m3x8_iso4762_a2",
  "kind": "purchased",
  "name": "内六角圆柱头螺钉 M3×8 A2-70",
  "vendor": null, "vendor_model": null,
  "spec": {"thread":"M3×0.5","length_mm":8,"head":"ISO 4762","drive":"hex 2.5"},
  "material": "steel_1045",
  "process": null,
  "interface": null,
  "qty": 1, "unit_price_cny": null,
  "tolerance_band": {"nominal_mm": 3.0, "lower_mm": 2.979, "upper_mm": 3.021, "fit":"6H"},
  "source": {"id":"standards/purchased.json#screw_m3x8_iso4762_a2","checked":"未给"},
  "trust_source": null
}
```

- `id` 规范:`<族>_<规格>_<变体>`(全小写下划线)⇒ **跨 app 复用同一 id** ⇒ 这就是「不能一切都从零开始」的落点。
- `kind` 三值:`made`(自制)/ `purchased`(外购单件)/ `assembly`(成套件)⇒ **`assembly` 是你说的「成套零件」那一类**(见段四)。
- `tolerance_band` 必须是**结构化数值**(现 `parts-electronics.json` 是字符串)⇒ 与就绪七项第④项对齐。

### 3.3 段二 · 几何引用

- 复用 ADR-0067 的结论:**尺寸从规范网格包围盒算,不读手写 size** ⇒ 件的几何引用指向**网格资产 + sha256**,不写尺寸。
- 三种 `materialization`:`mesh`(有网格)/ `drawing`(只有 DXF/图纸)/ `proxy`(装配代理几何)⇒ flap-plane 的 15 件外购代理几何已在用这套口径(`catalog/fidelity.json` 的 `NON-MEMBER-PARTS`)⇒ **沿用,不新造**。

### 3.4 段三 · 物理机制(引用机制库,不自写)

```json
"mechanics": [
  {"id": "asm.contact_eval@1.0", "role": "接触求值"},
  {"id": "asm.friction@1.0",     "role": "摩擦"},
  {"id": "asm.preload@1.0",      "role": "预紧"}
],
"doF": [{"name": "theta_z", "kind": "revolute", "axis": "z"}],
"interface_ports": [{"name": "motor_01", "port": "shaft_out", "mate_with": "coupling_01"}]
```

- 每条 `mechanics.id` 必须**在 `models/catalog.json` 在册**且 `supported=true` ⇒ **引不到 / 不支持 ⇒ 该件不得进 ABI**(P4)。
- `doF` = 这个件(或成套件)带来几个自由度、写哪些量 ⇒ ★ **这正是今天缺的**:成套件进模型时「它有几个自由度、怎么动」无处声明。
- `interface_ports` = 件与件怎么对得上(轴/面/销孔)⇒ 与 `standards/connections.json` 的连接方式对齐。

### 3.5 段四 · 成套件的运动模式期望

沿用 **ADR-0071 的可证伪三件套**(`source` / `applies_if` / `falsifiers`)+ `attribution` 四类(仿真错/期望错/设计缺口/未覆盖):

```json
"expectations": [
  {"source": "vendor_datasheet@2026-01",
   "applies_if": "电机通电且供电 ≥ 12 V",
   "falsifiers": ["转速实测 < 标称 ×0.9", "空载电流 > 标称 ×1.3"],
   "attribution": "expectation-falsifier"}
]
```

⇒ ★ **诚实边界(必须原样写进设计)**:ADR-0071 自己写着 —— 现有 `motion.expected` 三档(`geometry`/`state`/`none`)**仍只表达 presence** ⇒ ⇒ 「推车没被带走」「没支撑的东西不往下掉」在今天的口径下**仍然必然通过** ⇒ ⇒ ⇒ **本段要表达的是「怎么动」,它需要 ADR-0071 的后续 ADR** ⇒ ⇒ **本稿只提出需要什么,不替它扩**(新增能力走 ADR;ADR 正文不可变)。

### 3.6 段五 · 出处与信任

- 与就绪七项第⑥⑦项**逐字对齐**:`source` / `source_url` / `source_checked` / `trust_source`。
- `source_checked` = 「哪天查过、查得到吗」⇒ telehand 的 `parts-electronics.json` 已有这个口径(`"source_checked": "2026-11-23 · 官网产品页可达;立创/淘宝行情"`)⇒ **沿用**。

### 3.7 「未给」的三条硬规矩

1. **不许编数** —— 查不到就写 `"未给"`,并给 `reason`(如 `catalog 里查不到密度(候选:ble_board)`)⇒ 沿用 `mesh-props.json` 先例。
2. **不许留空** —— 空 = 忘了填;「未给」= 查过没有 ⇒ 两者在机检里必须能分开(照 `known_uncovered` 的「恒 0 ≠ 没采到」纪律)。
3. **不许静默** —— 「未给」必须能被统计与点名 ⇒ 体检工具 `measure_material_conformance.py` 就是这个统计器(当前 **39 条**)。

---

## 4 · 分层:三个库,一条引用链

### 4.1 三层表

| 层 | 目录 | 是什么 | 现状 |
|---|---|---|---|
| **机制层** | `models/` | 物理机制(`id@version` + scope/reads/writes/tier) | ✔ **107 条**,三方对齐机检已有 |
| **材料工艺层** | `standards/` | 材料 / 工艺 / 界面 / 连接方式 / 外购件 | ⚠ **我上轮建的骨架**(5 张表 · 39 条「未给」) |
| **件层(本稿新增)** | `parts/` | **件**:身份规格 / 几何引用 / 物理机制引用 / 运动期望 / 出处 | ✘ **不存在**;今天散成 12 体例 |

⇒ ⇒ **「零件库」不是一个大对象,是三层的联合索引**:件层**只引用**下两层 ⇒ ⇒ **「材料库」与「标准件库」的关系 = 下层与上层的关系,不是两张平行的表。**

### 4.2 与 `standards/` 的关系(以及它的去留)

`standards/purchased.json` 现在只有 3 条(GA25 电机 / 舵机 / ⌀3 H7 销)⇒ **它是「件」的一个子集,不是同类** ⇒ ⇒ **处置**:
- `standards/` 保留**材料 / 工艺 / 界面 / 连接方式**四张表(它们确实是**下层**)⇒ ⇒ 名称改叫 `standards/`(材料与工艺标准)更准确,或保持并在本文件声明「它不含件」。
- `standards/purchased.json` **并入件层**(`parts/`),成为 `kind=purchased` 的初始条目 ⇒ ⇒ 避免「同一件事两处」。

⇒ ⇒ ★ **诚实说明**:`standards/` 是我在你拍板前先建的骨架(零风险、只读数据)。本稿给出它的定位与去留,**由你决定**:保留为下层 / 改名 / 整体并入 `parts/`。

### 4.3 与 `apps/*/catalog/*` 的关系(12 体例如何归位)

| 现有体例 | 归到件层的哪一段 | 处置 |
|---|---|---|
| `parts-made.json` | 段①(身份规格)+ 段②(几何:DXF/sha256)+ 段⑤ | **升为 `parts/` 条目**;app 侧保留**引用**(按 `id` 取)⇒ **一份真源** |
| `parts-electronics.json` / `parts-motors.json` / `parts-gauge.json` / `parts-standard.json` / `parts-from-package.json` / `parts.json` / `parts-mechanics.json` | 同上 | **逐个归位**;体例差异以**字段名映射表**消化 |
| `part_members.json` | 不属于件层 | 保留(它是**件⇄成员**映射,不是库) |
| `objects.json` | 段②(几何引用)+ 段①的实例投影 | 保留为**投影**(ADR-0067:对象 = 零件,生成器产出)⇒ **由件层派生**,不反向 |
| `visual-map.json` | 段②的实例投影 | 保留为投影 |
| `motion-expectations.json` | 段④ | 保留为**投影**(由件层的 `expectations` 派生)⇒ ⇒ ★ 今天它是**真源**(逐字节复制自源树)⇒ ⇒ 归位后**真源移到件层**,app 侧变投影 ⇒ ⇒ **这一步要小心**:它现在是源树副本,改真源位置涉及源树同步 ⇒ ⇒ 列为**档 2 的风险项** |

---

## 5 · 与既有 ADR 的关系

| ADR | 它已经定了什么 | 本稿怎么办 |
|---|---|---|
| **0054 物理模型库=第一等公民** | 库条目必登记 `id@version/kind/tier/domain/scope/reads/writes/time_scope`;`supported=false` 不进 ABI;目录必须有双向核对机检 | ★ **完全沿用**这六条 ⇒ 件层条目是**机制的组合**(P3)+ 同样受 P4 约束 |
| **0067 对象一等化 + 导出流水线** | 对象 = 零件;描述**由生成器产出**,不手写;每个字段带 `provenance`;尺寸从网格算 | ★ 件层**就是**这条原则的推广:件库的描述也是生成器产出、字段带出处 ⇒ ⇒ `objects.json` 降级为**投影** |
| **0065 件不是一等概念** | 件的身份/位置/尺寸**分散在三个文件各写一遍** | ⇒ 本稿正面解决:**件层是那「一份」**;app 侧三个文件变成投影 ⇒ ⇒ 补上 ADR-0065 登记的缺口 |
| **0071 运动期望契约** | 可证伪三件套 + `attribution` 四类 + 「期望先于仿真声明」 | ⇒ 段四**沿用三件套**;★ 「怎么动」(`doF`/`expectations` 覆盖 motion)需 **0071 的后续 ADR** ⇒ **本稿只提需求** |
| **0062 几何→物理参数导出** | 「几何 → 空间属性」**不需要新增系统概念**(装载期扩展 `SIMSPACE_CALL_LOAD`);先固化真值再谈接管 | ⇒ 件的物性(密度/μ/σ)**走同一条装载期通道** ⇒ ⇒ **不需要新机制** |
| **0043 外部扩展的装载面** | 扩展是加不是改内核 | ⇒ 标准件若需要运行期能力 ⇒ 走扩展 ABI ⇒ **不动 ABI** |
| **0076 门禁显式豁免** | 「未交付」要显式登记;豁免 ≠ 通过 | ⇒ 库条目的「未给」与 app 的豁免**同一纪律** ⇒ ⇒ 件层缺项 ⇒ app 侧登记 ⇒ **不许静默 0** |

---

## 6 · 「指导检查」:不是加一层,是**同一把尺子加一个时机**

### 6.1 两种模式与两个时机

| | 建模期(迭代中) | 发布期(收敛后) |
|---|---|---|
| **干什么** | 选型(只准用库里的)+ 派生(属性带出)+ 对账(声明与库一致) | 就绪七项 + 假定台账 + DFM 口径 |
| **量什么** | 「这个件在库里吗?」「这个声明与库一致吗?」「按标准能造吗?」 | 「这件能下单吗?」「结论依赖哪些假定?」 |
| **本仓现状** | ★ **没有**(制造层的约束到不了模型层) | ✔ 已有(`order_readiness.py` 七项 + `check_delivery_assumptions.py` 假定台账) |

⇒ ⇒ **你担心的「最后才给工艺材料」= 只做了发布期那一半。**
⇒ ⇒ **本稿的落点:把同一把尺子前移一个时机** —— 不是新增一层检查,而是让**就绪七项的「材料已声明 / 工艺已声明 / 出处可信 / 信任证据」四项在模型侧也能量**。

### 6.2 两时机的具体形态

**建模期(选型器)**
```
模型声明:  attrs.material = "birch_plywood"     (带 source)
                 │  派生(装载期扩展 / 生成器)
                 ▼
空间属性:  顶层 attributes 段: density_kg_m3 = 690, source = standards/materials.json#birch_plywood
                 │  物性(界面参数)按材料对派生 ⇒ μ / σ / 刚度
                 ▼
仿真:      判据读这些量 ⇒ 关系成立与否**有依据**
```
**发布期(已有的就绪七项)**:① 几何可制造 ② 材料已声明 ③ 工艺已声明 ④ 公差已结构化 ⑤ 工艺卡 ⑥ 出处可信 ⑦ 信任证据。

⇒ ⇒ ⇒ **两者用同一份数据**(件层)⇒ ⇒ ⇒ **⇒ 「建模期」与「发布期」不是两套口径,是同一套口径的两个时机** ⇒ ⇒ 这就是「指导检查环节」的准确形态。

### 6.3 行业做法对照(标注可信度)

> ★ **诚实标注**:本轮**外网调研受阻**(misumi / iso.org 返回 403,DuckDuckGo 与 solidworks.com fetch 失败或超时)⇒ ⇒ 下面这段是**通用工程实践**,**不是本次实抓的页面**⇒ ⇒ 不作为调研结果交差,只作为设计参照。

- 建模期:**选型器/配置器**模式 —— 选中目录条目 ⇒ 属性与几何自动带进模型;要改 ⇒ 必须显式建「自定义」条目并留痕。
- 发布期:**DFM/规则校核** + BOM 校核 + 假定台账。
- ⇒ 我们的对应物:建模期 = **派生**(先例 `apps/flap-plane/tools/derive_placement.py`)+ **对账**(先例 `tools/validate/check_joint_coverage.py`);发布期 = 就绪七项 + 假定台账。

---

## 7 · 落地路径(四档,每档有验收数字)

| 档 | 做什么 | 验收(机检 + 数字) | 依赖 |
|---|---|---|---|
| **0** | **本设计稿** + ADR 提案 | 拍板 | — |
| **1** | `parts/catalog.json` 骨架 + **双向核对机检**(照 `tools/model_catalog.py --validate`) | `python3 tools/model_catalog.py --validate` 同级检查全绿;**引用的机制 id 100% 在册且 supported** | 档 0 |
| **2** | 现有 12 体例**归位**(件 ⇄ 条目映射表)+ 门禁「同一件在两处 ⇒ 必须相等」 | 归位后**就绪度不得回退**(基线 **403/453**)· 缺口数不得增加 | 档 1 |
| **3** | **建模期那一档**:材料声明**派生**进定义(不手写)+ 物理机制引用 + 选型器 | **flap-plane D1 判定 32 条逐条不变** · 就绪度 **403/453 不变** · 材料声明覆盖从 0% 上升(flap-plane 可派生 **58/160**) | 档 2 |
| **4** | **运动期望段**(`doF` + `expectations`) | 需要 **ADR-0071 后续 ADR**;验收 = 「运动期望从 presence 升级到可判定」的用例 | 档 3 + ADR |

⇒ ⇒ ★ **每档都不动内核**:档 3 的派生走**装载期扩展**(ADR-0043/0062)⇒ ⇒ **扩展 C ABI 零改动**。

---

## 8 · 缺口登记(如实)

| # | 缺口 | 现状 | 谁能补 |
|---|---|---|---|
| 1 | **界面参数(材料对 → μ/σ/刚度)** | 5 个材料对全「未给」;flap-plane 53 个面用**同一个广播默认值** | ★ **人工**(材料手册/实测) |
| 2 | **工艺能力边界**(最小孔径/最小壁厚/切缝/公差/幅面) | `standards/processes.json` 里除「设备 + 补偿口径」外全「未给」 | ★ **人工**(设备能力 + 工艺卡) |
| 3 | **材料密度出处**(尤其椴木) | `parts.json` 只有钢 7850;椴木密度**反推得来但无出处** | ★ **人工**(台账 §3cr 已登记) |
| 4 | **外购件规格/链接/交期/备选** | 50 件不就绪(32 出处 + 18 材料 + 7 链接/型号) | ★ **人工**(可被件库接管,不再逐件散补) |
| 5 | **运动模式期望只到 presence** | ADR-0071 自陈「仍然必然通过」 | ★ **需 ADR-0071 后续** |
| 6 | **四台没有装配/零件真源** | 只有 flap-plane 有 `design/{parts,joints}.json` | ★ **人工**(写装配意图) |
| 7 | **模型侧材料声明覆盖低** | lab-thermal / flap-plane / rc-plane **0%** | 档 3 派生(可解 58/160) |
| 8 | **`motion-expectations.json` 现在是真源** | 归位后要变成投影 ⇒ 涉及源树同步 | ★ **风险项**,档 2 需专项 |

---

## 9 · 待拍板清单

1. **件层放哪** —— 新建 `parts/`(与 `models/`、`standards/` 并列)还是并进 `standards/`?
2. **`standards/` 的去留** —— 保留为「材料与工艺下层」/ 改名 / 整体并入件层?(它是上轮我先建的骨架)
3. **`parts/purchased.json` 并入件层** —— 同意吗?(避免「同一件事两处」)
4. **`objects.json` / `visual-map.json` / `motion-expectations.json` 降级为投影** —— 同意吗?特别是第 3 个现在是真源(源树副本)⇒ 风险最高
5. **建模期那一档的落地形态** —— 派生走**装载期扩展**(ADR-0043/0062)还是走**仓内生成器**(像 `derive_placement.py`)?★ 前者更贴框架语义,后者更省事
6. **档 4 何时提 ADR-0071 后续** —— 现在提,还是等档 3 的数据?
7. **谁来补 39 条「未给」** —— 这是**人工活**,机器只能守住不被静默略过 ⇒ 需要一个认领人与节奏

---

## 10 · 附录

### 10.1 条目字段速查

| 字段 | 段 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `id` | ① | string | ✔ | 全小写下划线;跨 app 复用 |
| `kind` | ① | enum | ✔ | `made` / `purchased` / `assembly` |
| `name` | ① | string | ✔ | 人读名 |
| `vendor` / `vendor_model` | ① | string/null | 外购件必填 | 不许编 |
| `spec` | ① | object | ✔ | 结构化规格(不许自由散文) |
| `material` | ① | string(受控 id) | 可为 `null` | 引用 `standards/materials.json` |
| `process` | ① | string(受控 id) | 可为 `null` | 引用 `standards/processes.json` |
| `interface` | ① | string | 可为 `null` | 引用 `standards/interfaces.json` 的材料对 |
| `qty` / `unit_price_cny` | ① | number/null | ✔/`null` | 不许编 |
| `tolerance_band` | ① | object | ✔ | 结构化数值(对齐就绪七项④) |
| `geometry_ref` / `geometry_sha256` | ② | string | 可为 `null` | 指向网格资产 + 哈希 |
| `materialization` | ② | enum | ✔ | `mesh` / `drawing` / `proxy` |
| `mechanics[]` | ③ | array | ✔(可空数组) | `{id, role}`;**id 必须 `models/catalog.json` 在册且 `supported=true`** |
| `doF[]` | ③ | array | ✔(可空数组) | `{name, kind, axis}` + 写哪些量 |
| `interface_ports[]` | ③ | array | ✔(可空数组) | 件与件的对得上关系 |
| `expectations[]` | ④ | array | ✔(可空数组) | ADR-0071 三件套 `source`/`applies_if`/`falsifiers` |
| `source` / `source_url` / `source_checked` | ⑤ | object | ✔ | 出处 + 查证时间(对齐就绪七项⑥) |
| `trust_source` | ⑤ | string/null | ✔ | 该件凭什么可信(对齐就绪七项⑦) |
| `uncertainty` | ⑤ | enum | ✔ | `low`/`medium`/`high`/`unknown` |

### 10.2 引用与实测命令(2026-12-29)

```bash
python3 tools/validate/measure_material_conformance.py        # 标准符合性体检(只读)
python3 tools/package/order_readiness.py                       # 就绪七项(逐件)
python3 tools/model_catalog.py --validate                      # 物理模型库双向核对
python3 tools/validate/check_library_truth.py                  # 库三份表示三方对齐
python3 tools/validate/check_joint_coverage.py                 # 关系三落点对账
bash tools/check_all.sh                                        # 总闸(r98 = PASS=72 FAIL=0)
```

### 10.3 术语

| 词 | 含义 |
|---|---|
| **件** | 可下单的物料单位(自制件 / 外购件 / 成套件)—— ADR-0067 的「对象 = 零件」 |
| **成员** | 仿真对象里的可求值单元 —— 与「件」不是一回事(ADR-0065) |
| **条目** | 件在**件层**里的一行 |
| **机制条目** | `models/catalog.json` 里的一行(物理机制) |
| **受控 id** | 来自某张受控词表的 id(材料 / 工艺 / 连接方式 / 件) |
| **未给** | 查过、没有 ⇒ 与「空」(忘了填)严格区分 |
| **投影** | 由真源派生的视图(可重算,不手改) |
