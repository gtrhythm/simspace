# P3-bom · F_bom 零件配置合并视图投影器 · 落地记录

> **状态**:现行(2026-11-27 · task-10 · teammate p3-bom 承接)。
> **一句话**:**共享 crate** `tools/bom-projection/`(一台投影器服务全部 app)把 **BOM 真源
> (`catalog/parts-*.json`)× 空间成员几何(`space/*.json` 成员 `geom_*`)× 变体覆盖
> (`variants/*.json`)** 只读投影成"零件配置合并视图"——每零件一行
> (part_id · 类别 · 数量 · 挂接成员 · 来源文件+SHA-256 · geom 尺寸 · role),
> 三台设备全量,产物 `artifacts/<app>/bom.json + bom.csv` 带出处,机检
> `tools/bom-projection/p3-check.sh` 全绿。
> 真源仍是 [SPACE.md](../SPACE.md) 与各 app 自己的目录;本文只记投影器与它的口径。

## 1 · 交付物

| 件 | 路径 | 说明 |
|---|---|---|
| 投影器 | [`tools/bom-projection/`](../../tools/bom-projection/) | **Rust**,仅 std + `simspace-kernel` 路径依赖(独立小 workspace,不进根 workspace);schema `simspace-bom-projection/1.0`,projector `tools.bom-projection/1.0` |
| 机检 | [`tools/bom-projection/p3-check.sh`](../../tools/bom-projection/p3-check.sh) | C0–C5 五节,15 过 / 0 红(2026-11-27 实跑) |
| 产物 | `artifacts/{telehand,coffee-switch-actuator,lab-thermal}/bom.json + bom.csv` | 每零件一行 + 出处;CSV 同源同序(多挂接件逐成员展开,不丢) |

**不改**:renderkit / kernel 语义零改动;不改任何 app 的 catalog / space / variants(只读,
机检 C4 以 SHA-256 钉死)。

## 2 · 视图口径(每行怎么来)

- **part_id / 类别 / 数量**:取 BOM 目录条目。两代目录形态都吃(`items[]` 与 `parts[]`);
  类别取 `category`,缺则退 `type`(coffee 电机目录形态),再缺则 `unclassified`;
  数量取 `qty`(telehand / coffee 自制件目录),**目录无 qty 字段的件按 1 记**并在
  `qty_source=default_1(目录无数量字段)` 标明——不发明数量。
- **挂接成员**:引用发现,不是发明——目录 id 以**全词**(`[a-z0-9-_]` 边界)出现在
  `catalog/visual-map.json` 条目文本(其 note 即 `catalog/parts-*.json#/items[id=…]`
  引用形态)时记一条挂接 `attachments[]`(map_part_id · member_id · role)。全词边界防
  `rail-mgn12h` 撞 `rail-mgn12h-500` 这类前缀兄弟件。没有引用 ⇒ `linked=false`,
  进 `summary.unlinked_ids` 显式列出(机检 C2),**绝不静默丢弃**。
- **geom 尺寸**:挂接成员的 `attrs.geom_size_{x,y,z}`(dim 必须 "m",×1000 出 mm)+
  `geom_shape` / `geom_note`;这是空间成员**包络盒**,不是逐件 CAD 实测(诚实边界 ⑥)。
- **role**:挂接的 visual-map 条目 role。
- **出处**:每行 `source_file + source_sha256`(字节 SHA-256);报告级
  `provenance.report_canonical_sha256 = simspace_kernel::canonical::canonical_hash(报告体)`
  ——对 provenance 之外的整份报告体重算即可复核(机检 C4 用独立 Python 复算实现对过)。

## 3 · 三台设备的输入形态(全量,各按真源来)

| app | BOM 真源 | 条目数 | 挂接 | 未挂接 |
|---|---|---|---|---|
| telehand | `catalog/parts-{made,mechanics,motors,electronics}.json` | 112 | 6 件(远端指电机×5 成员、绕线轮×5、编码器×5、双相机、助力电机) | 106,显式列出 |
| coffee-switch-actuator | 同上四份 | 162 | 2 件(ESP32-C3 模组→ble、MGN12H 导轨→drive) | 160,显式列出 |
| lab-thermal | **无采购目录** ⇒ `--map-as-bom`:`catalog/visual-map.json parts[]` 即 BOM 真源 | 15 | 15 全挂接 | 0 |

未挂接比例高是**事实不是缺陷**:采购目录管"要买什么",visual-map 只登记进了空间几何的
装配件;两边本来就不重合。挂接的补法是把引用写进 visual-map 条目 note(纯增量,
真源修因走目录侧,投影器不发明)。

## 4 · 变体覆盖口径

读 `variants/*.json` 的 `attr@member:<id>` / `attr@pair:<id>` 键(只覆盖**声明读集内的量**):

- `geom_size_{x,y,z}@member:<id>` ⇒ 应用到该成员的 geom 尺寸,行标
  `geom_variant_overridden=true`(laser-engraver 系变体的既有机制,本投影器原生支持);
- 其余属性覆盖 ⇒ 只在**挂接成员**的行 `variant_overridden_attrs[]` **留痕**,不改行数、
  不改数量——变体改的是"几何/参数是什么",不改"买什么";
- 换变体 ⇒ 出处必不同(机检 C3 断言 `report_canonical_sha256` 变化)。

## 5 · 机检(`p3-check.sh`,一条命令)

| 节 | 验什么 | 结果 |
|---|---|---|
| C0 | cargo build --release;依赖声明仅 simspace-kernel 路径依赖 | PASS |
| C1 | 数量对账:112 / 162 / 15 条 BOM 条目 == 视图行数,合并不丢 | PASS |
| C2 | 未挂接零件显式列出:linked=false 行 ↔ summary.unlinked_ids 逐一对账;lab 全挂接 | PASS |
| C3 | 变体覆盖后视图随之变:coffee 变体 J(挂接成员 drive 被覆盖 ⇒ rail-mgn12h 行留痕变化)+ telehand E / lab B(视图整体变化)+ 出处必不同 | PASS |
| C4 | 只读(Space×3 + catalog×9 跑前跑后 SHA-256 不变)· 幂等(重跑逐字节一致)· 出处复算(canonical_hash 重算 + 逐行 source_sha256 对字节) | PASS |
| C5 | `docs/design/selfcheck.py` 全绿(395/395) | PASS |

## 6 · 诚实边界(缺口登记,不藏)

1. **G-bom-tele-1**:telehand 六个变体(A–F)只覆盖 `scenario_cond`/pair 上的物理量,
   不触任何挂接成员 ⇒ 行级不变,只有 overlay 段与出处变(机检 C3 已如实区分)。
   行级变化的最强现成案例在 coffee(变体 J/H/K 触挂接成员 `drive`/`bracket`)。
2. **G-bom-qty-1**:telehand / coffee 的采购目录(mechanics/motors/electronics)无 `qty`
   字段 ⇒ 按 1 记并标 `qty_source`;真实用量(如轴承×N)待目录侧补字段后由投影器自动吃。
3. **G-lab-bom-1**:lab-thermal 无采购目录,map-as-bom 以 visual-map parts[] 为 BOM 真源
   (qty=1、category=role);采购清单补齐后换 `--bom` 即可,投影器不用改。
4. **G-bom-link-1**:挂接 = visual-map 文本引用发现;目录与映射表 id 本不重合
   (telehand 0/112 交集),未挂接多数件待目录侧补引用后才可挂。
5. **G-bom-geom-1**:geom 尺寸是空间成员包络盒(mm),圆柱/异形件按盒近似,非 CAD 实测。
6. **G-bom-csv-1**:CSV 一行多挂接件逐成员展开(part_id 重复),CSV 行数 ≥ JSON 条目数;
   对账主口径在 bom.json(`summary.bom_entries == rows`)。

## 7 · 复核命令

```bash
tools/bom-projection/p3-check.sh          # 15 过 / 0 红
python3 docs/design/selfcheck.py          # 395/395
# 手工复算出处(任一 app):
# 对 artifacts/<app>/bom.json 去掉 provenance 段,重算 simspace_kernel::canonical::canonical_hash
```
