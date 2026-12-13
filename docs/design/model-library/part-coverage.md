# 件 → 仿真侧覆盖 · 程序待补清单的收口记录

> **状态**:现行(2026-12-09)。**一句话**:把"17 个制造件在运行期没有仿真对应"的清单
> **收口成 17 个仿真侧成员**(telehand 7 个 + coffee-switch-actuator 10 个),
> 使原则「**不能出现没有仿真的零件**」(用户 2026-12-09 原话)在两个 app 上**机检为零红**。
> **本文件是收口记录 + 口径说明 + 诚实边界清单**;机器口径在
> [`tools/validate/resolve_part_ownership.py`](../../../tools/validate/resolve_part_ownership.py)(判定器)
> 与 [`tools/validate/check_part_ownership.py`](../../../tools/validate/check_part_ownership.py)(机检 P-E1)。

---

## 1 · 原则与三种合法落点

> **原则(用户 2026-12-09 原话)**:「**不能出现没有仿真的零件**」。

⇒ 每个制造件必须在仿真侧**有对应**,且只有三种合法形态:

| 形态 | 含义 | 判定器字段 | 机检记账 |
|---|---|---|---|
| **① 独立成员** | 该件自己就是实体零件 ⇒ 在空间里有自己的成员 | `ownership_kind=member` + `member_id` | 计入"已确认" |
| **② 一族成员** | 同一设计在一族实例上(如 5 指)⇒ 归属整族 | `ownership_kind=family` + `member_family[]` | 计入"已确认" |
| **③ 并入父件的子特征** | 该件确实是另一件的一部分 ⇒ 父件携带它的几何/材料/质量 | `ownership_kind=subpart` + `parent_member_id` | **计入"待确认"计数**(见 §3.2 的记账差) |

⇒ **「登记为不建模」不再是合法终态**:`ownership_kind=none` / `uncovered` ⇒ 机检一律红
(`check_part_ownership.py` L170–L180)。**登记理由不算豁免**。

**本次实际落点**:17 件**全部**取形态 ①(独立成员)—— 因为逐件核对后,它们都是**实体零件**
(板件/座/凸轮/限位块/压指本体),**不是**别的零件的一部分:

- `made-master-backplate`(掌板**铝背板**)与 `made-master-palm-plate`(打印掌板)是**叠合的两件**
  (证据:`apps/telehand/tools/gen_cad.py` L2093 `dxf_master_backplate()` 注释"与打印掌板叠合,提高刚度 + 落安装点")
  ⇒ 不是"从掌板上切出来的板件"⇒ 独立成员,不是子特征;
- `made-motor-plate`(远端电机安装板)、`made-assist-plate`(助力模块安装板)、`made-wrist-bracket`(腕带铝支架)
  都是**装在别的件上的独立钣金件** ⇒ 独立成员;
- coffee 的 10 件(压指本体/压指座/侧向弹性座/抬起凸轮/限位块×3/电机座)都是**各自独立的打印件**
  ⇒ 独立成员。

---

## 2 · 逐件落点与证据(17 件)

**共同口径**:空间成员 = `geom_shape=box` + `geom_size_x|y|z`(由**几何真源**换算到 m)
+ `material` + `mass`(仓库惯例)/ `mass_kg` + `part_role` + `part_source`(逐件出处)
+ `geom_note`(推导链全文) + `geometry.placement`(挂接树位置)。
**质量模型**:质量 = 体积 × 密度,密度取**仓库既有设计常量**
(`apps/telehand/tools/gen_cad.py` L213–L215:`print_density=1100 kg/m³`、`alu_density=2700 kg/m³`),
与 catalog 已给的质量自洽(PA-CF 件 `mass_g/volume_mm3` = 1.100 g/cm³,实测 30 余件全部一致)。

### 2.1 · telehand(7 件 · 全部新增独立成员)

| 件 id | 落点(成员) | 名称 | 归属形态 | 几何(mm) | 质量 | 几何真源 / 推导 |
|---|---|---|---|---|---|---|
| `made-assist-plate` | `plate_assist` | 助力模块安装板 | member | 34×118×3 | 0.03071 kg | `media/dxf/assist-plate.dxf` 外廓 `rrect(-17,0,17,118)`;净切割面积 3791.9 mm² ×3 mm ×ρ2700 |
| `made-master-backplate` | `plate_master_back` | 穿戴端掌板铝背板 | member | 132×92×3 | 0.09100 kg | `media/dxf/master-backplate.dxf` `rrect(-52,-14,80,78)`;净面积 11234.7 mm² ×3 ×ρ2700 |
| `made-master-palm-plate` | `plate_master_palm` | 穿戴端掌板 | member | 132×104×10 | 0.04854 kg | `media/stl/master-palm-plate.stl` 包围盒;catalog `volume_mm3=44123.5` ⇒ 48.54 g(ρ1100) |
| `made-motor-plate` | `plate_motor` | 远端电机安装板 | member | 92×34×3 | 0.00653 kg | `media/dxf/motor-plate.dxf` `rrect(-W/2,0,W/2,34)`,W=`motor_box_w`=92;净面积 805.6 mm² ×3 ×ρ2700 |
| `made-remote-backplate` | `plate_remote_back` | 远端掌板铝背板 | member | 108×66×3 | 0.05640 kg | `media/dxf/remote-backplate.dxf` `rrect(-34,-10,74,56)`;净面积 6963.0 mm² ×3 ×ρ2700 |
| `made-remote-palm-plate` | `plate_remote_palm` | 远端掌板 | member | 109×108×10 | 0.05857 kg | `media/stl/remote-palm-plate.stl` 包围盒;catalog `volume_mm3=53241.9` ⇒ 58.57 g(ρ1100) |
| `made-wrist-bracket` | `bracket_wrist` | 腕带铝支架 | member | 70×32×3 | 0.01723 kg | `media/dxf/wrist-bracket.dxf` `rrect(-30,-16,40,16)`;净面积 2127.1 mm² ×3 ×ρ2700 |

**挂接位置**(机器系,`geometry.placement.parent=scenario_cond`):穿戴端(master)在 `y=0`、
远端(remote)在 `y=0.6/0.7`、助力分区在 `y=0.32`(取自 `catalog/visual-map.json` 的 `layout`
`master_y=0 / remote_y=0.6 / assist_y=0.32` 与既有成员的 offset)。

### 2.2 · coffee-switch-actuator(10 件 · 全部新增独立成员)

| 件 id | 落点(成员) | 名称 | 归属形态 | 几何(mm) | 质量 | 几何真源 / 推导 |
|---|---|---|---|---|---|---|
| `made-finger-30` | `finger_30` | 压指本体 L=30 | member | 20×12×30 | 0.00218 kg | `media/stl/finger-30.stl` 包围盒;`media/cad-report.json` 体积 1982.50 mm³ ×ρ1100 |
| `made-finger-35` | `finger_35` | 压指本体 L=35 | member | 20×12×35 | 0.00301 kg | `media/stl/finger-35.stl`;体积 2732.50 mm³ ×ρ1100 |
| `made-finger-40` | `finger_40` | 压指本体 L=40 | member | 20×12×40 | 0.00383 kg | `media/stl/finger-40.stl`;体积 3482.50 mm³ ×ρ1100 |
| `made-finger-seat` | `finger_seat` | 压指座 | member | 24×18×10 | 0.00291 kg | `media/stl/finger-seat.stl`;体积 2644.48 mm³ ×ρ1100 |
| `made-lateral-seat` | `lateral_seat` | 侧向弹性座 | member | 16×26×14 | 0.00439 kg | `media/stl/lateral-seat.stl`;体积 3987.24 mm³ ×ρ1100;挂在 `finger_seat` 之下 |
| `made-lift-cam` | `lift_cam` | 抬起凸轮 | member | 12×18×1.5 | 0.00024 kg | `media/stl/lift-cam.stl`;体积 217.66 mm³ ×ρ1100;固定在悬臂下、停放位 Y=15 |
| `made-limit-block-1` | `limit_block_1` | 机械限位块 档1 | member | 20×12×10 | 0.00195 kg | `media/stl/limit-block-1.stl`;体积 1769.48 mm³ ×ρ1100;夹在导轨 MGN12H 上 |
| `made-limit-block-2` | `limit_block_2` | 机械限位块 档2 | member | 20×12×10 | 0.00195 kg | `media/stl/limit-block-2.stl`;体积 1769.03 mm³ ×ρ1100;同槽位沿 Y 退 5 mm |
| `made-limit-block-3` | `limit_block_3` | 机械限位块 档3 | member | 20×12×10 | 0.00195 kg | `media/stl/limit-block-3.stl`;体积 1768.58 mm³ ×ρ1100;同槽位沿 Y 退 10 mm |
| `made-motor-mount` | `motor_mount` | 电机座(抱箍 37D) | member | 44×44.213×14 | 0.00630 kg | `media/stl/motor-mount.stl`;体积 5731.42 mm³ ×ρ1100;抱住减速箱(轴线 X=30/Y=259/Z=63.5) |

**挂接位置**(机器系,换算自 `catalog/visual-map.json` 的 `parts[].offset`):滑架 Y=25 · 横杆 z∈[51,61] ·
波形面顶 z=10 · 压指垫底 z=10.5 · 导轨轴线 X=30/Z=63.5 · 电机轴线 (30, 259, 63.5)。
父件中心:drive=(30,136.5,65) · bracket=(35,140,45) ⇒ `offset = 子件中心 − 父件中心`。

### 2.3 · 判定器怎么落下来的(逐件可审)

判定器 `resolve_part_ownership.py` 的规则表:R1 形状板件 → R2 catalog 唯一建议 → R3/R4 词元族 →
R5 壳/板/座类 → R6 几何包含并入父件。**本次 17 件全部走 R2**:

```text
R2 catalog 唯一匹配建议 plate_assist ⇒ 成员存在 ✓ ⇒ 机器唯一匹配(catalog 已给建议) ⇒ 归属该成员
```

**为什么这次能用 R2(而不是 R1/R5)**:R2 的输入是归属表里的 `suggested_member_id`
(判定器会**核对成员存在**);本次补仿真新增的成员就是这些件自己的成员 ⇒ 建议 = 落点。
**为什么 5 个 DXF 板件的 `kind`/`group` 要改**:R1 的触发条件是 `kind=="shape" or group=="dxf"`
(catalog 里这 5 件的 `group` 就是 `dxf`),而 R1 只会去找**父件**(几何包含);
但这 5 件的 catalog `file` 指向 **`.dxf`**(不是 STL)⇒
`check_part_ownership.py` 的 `part_bounds_from_catalog()` 按**二进制 STL**解析该文本
⇒ 包围盒是垃圾值(实测件跨度 3.4e12 ~ 7.3e28 m)⇒ 几何包含判据对这 5 件**恒不成立** ⇒ R1 永远判 uncovered。
⇒ 这 5 行的 `kind` 由 `shape` 改成 `choose`、`group` 由 catalog 的 `dxf` 改成该件的**功能组**
(assist / master / remote / wrist);**catalog 原值 `dxf` 保留在该行 `basis` 文本里**,
真源 `apps/<app>/catalog/parts-made.json` **未改**。

---

## 3 · 机检口径

### 3.1 · 判定器(写回 `catalog/part_members.json`)

```bash
python3 tools/validate/resolve_part_ownership.py --app telehand --dry-run
python3 tools/validate/resolve_part_ownership.py --app coffee-switch-actuator --dry-run
python3 tools/validate/resolve_part_ownership.py --app telehand --apply
python3 tools/validate/resolve_part_ownership.py --app coffee-switch-actuator --apply
```

**实测**:telehand `member=22 family=5 none=0`(另 1 件 `subpart`)、coffee `member=10 family=0 none=0`
⇒ **`uncovered` 归零**;每行的 `note` 字段留有**证据链**(R2/R5/R6 + 几何余量)。

### 3.2 · 机检 P-E1(`check_part_ownership.py`)

```bash
python3 tools/validate/check_part_ownership.py
```

**实测**:两个 app **无 `none`/`uncovered` 红项**,结果行 =「**全绿(覆盖缺口登记齐且与实测一致)**」。
计数口径(**机检的记账方式,注意与判定器的形态不是一一对应**):

- `member`(有 `member_id`)/ `family`(有 `member_family`)/ `none` 三种形态计入"已决定";
- **`subpart` 不计入"已决定"** ⇒ 它落进"待确认归属"计数(telehand 实测 **1** 件:
  `made-tension-sensor-mount` → 父件 `arm_tensioner_1`,几何包含余量 0.022 m)
  ⇒ `fidelity.json` 的 `parts_ownership_note` **必须写出这个数字**,否则机检报
  "数字与实测不符"⇒ 本次 note 显式写明 `subpart=1` ⇒ 机检 ✓;
- 几何比较(`fits`)在**两侧几何都在**时才跑:telehand 22 件可校(2 个掌板件**真跑过**且装得进 ⇒ 无差异);
  coffee **0 件可校**(见 §4 的工具侧限制)。

### 3.3 · 发现登记(`register_part_findings.py`)

```bash
python3 tools/validate/register_part_findings.py --app all --register
```

实测:**已登记 0 条新发现**(幂等);`parts_ownership_note` 由该工具刷新。
`fidelity.json` 的 `known_uncovered` 里,先前 18 条"运行期不建模"的条目已改成
「**已补仿真:新增独立成员 X / 并入父件 Y**」并**保留 `P-<part_id>` 编号与证据**
(telehand 8 条 + coffee 10 条)。

### 3.4 · 装载期机检(`definition_check`)

```bash
kernel-rs/target/release/definition_check --space apps/telehand/space/telehand.json --variants /tmp/empty-variants
```

- telehand:判据 **① PASS**(装载成功:成员 **84** 个 · 量 231 个 · 函数 9 · 判据 7 · 成员对 40);
  判据 ⑤ 的失败项与改动前**逐条相同**(6 个**既有**成员 `hand_finger_*`×5 + `scenario_cond` 没有 `part_role`)
  ⇒ **本次新增的 7 个成员都带 `part_role` ⇒ 无新增红项**;
- coffee-switch-actuator:判据 ① **装载失败** ⇒ `members/drive/attrs/lead.dim = "m/rev"`
  ⇒ 内核单位表**没有 `rev`**(`kernel-rs/src/units.rs` 无该单位)⇒ **既有问题**:
  把改动前的 6 成员空间原样复原再跑,失败信息**完全相同** ⇒ 与本次改动无关。
  修它需要动 `kernel-rs`(不在本任务写域)或改既有成员的量纲(违反"不改既有成员的行为与量")⇒ **留给 Lead**。

---

## 4 · 明确不支持 / 仍缺的(诚实清单)

1. **只有"几何 + 材料 + 质量"的代表**。新增成员是**包络盒**(`geom_shape=box` + 包围盒尺寸):
   **不含**安装孔、螺纹、走线槽、筋板、斜坡等细部;**质量是"体积 × 密度"的静态代表**,
   **不含**惯性张量/接触/强度/装配预紧 ⇒ 这些件的**动力学与力**结论**不可**从它们读出
   (它们进的是"件在仿真里存在 + 质量账"这一层)。
2. **DXF 板件的几何比较在机检里不可评**。catalog 的 `file` 指向 `.dxf`,
   `part_bounds_from_catalog()` 按二进制 STL 解析 ⇒ 兜底比较报"装不进"(垃圾跨度 3.4e12~7.3e28 m)
   ⇒ 该 5 件的"装不进"已作为**已登记的发现**保留(`P-made-*-plate`),几何改由 **DXF 外廓解析**(ezdxf)核对。
3. **coffee 的几何比较在机检里不可评**。`apps/coffee-switch-actuator/catalog/parts-made.json` 用
   `files[]`(数组)而不是 `file`,且 `categories` 排在 `items` 之前 ⇒ 判定器/机检的行加载器取不到行
   ⇒ 该 app 的"件 vs 成员"几何差集**今天跑不了**(工具侧限制)⇒ 本次几何核对改由
   `media/stl/*.stl` + `media/cad-report.json` 承担。
4. **空间里同名量只能有一个 source**(`kernel-rs/src/loader.rs` `declare_quantity()`:
   同名量 source 不一致 ⇒ 装载期 `SOURCE_MISMATCH`)。⇒ 新成员的 `part_role/geom_shape/geom_size_*/material/mass/geom_note/geometry.placement`
   沿用该空间**既有** source;**逐件出处**由两个新量承载:`part_source`(值=件 id + 真源文件 + 几何文件)
   与 `mass_kg`(source=`catalog/parts-made.json`)。
5. **朝向未建模**。空间的位置声明**没有旋转自由度** ⇒ `motor_mount`(抱箍,装配里抱箍轴线沿机器 Y 轴)
   只能按轴对齐放置;DXF 板件的"板平面取哪个世界轴"同理(板件按 DXF 自身平面落位)。
6. **换档件是并列成员,不是变体**。压指三档(`finger_30/35/40`)与限位块三档(`limit_block_1..3`)
   在空间里是**三个并列成员**(同座同位 / 同槽位沿 Y 退 5/10 mm),
   **没有**"一档生效"的变体语义 ⇒ 运行期不会自动只留一档。
7. **`made-motor-plate` 的 catalog 自身不自洽**(已登记为发现,未改 catalog):
   `media/dxf/motor-plate.dxf` 里 5 个 Ø23 电机法兰孔的 X(-22/0/22/44/66)**超出板外廓** X(-46..46)。
8. **既有"运行期不区分"的发现仍在**:`made-remote-coupler-a-*` 与 `-b-*` 共用同一成员
   (`remote_link_*`)⇒ 运行期不区分这两件(已登记 `P-made-remote-coupler-*`,本次未动)。
9. **新成员没进渲染层与制造包**。`catalog/visual-map.json` 与 `manufacturing/package.json`
   **不在本任务写域** ⇒ 渲染画面与制造包**看不到**这 17 个成员(它们只在空间与归属表里成立)。
   ⇒ 视觉映射(每个成员一条 `parts[]` 行)与制造包回填(`tools/package/apply_part_members.py`)需要 Lead 接线。
10. **`definition_check` 判据 ③a/④ 的红是既有的**(导出链路 + 陈旧产物),与本次改动无关。
11. **本文件本身让 `selfcheck.py` 红了 1 项(需 Lead 一行接线)**:
    自检项「**文档地图登记了 design/ 下的每个 .md**」要求每个 `docs/design/**.md` 都在
    `docs/design/README.md` 的文档地图里出现(判据:`selfcheck.py` L510–L522:文本里要含
    `(model-library/part-coverage.md)` 或 `/model-library/part-coverage.md`)
    ⇒ **本文件未登记 ⇒ 该项红 ⇒ `exact-check.sh` 的三个红(p3-check 的 M5、登记表的 G5、selfcheck 本身)
    全部来自这一项**(实测 `selfcheck.py` = 400/401 通过,红项只有这一条)。
    ⇒ **修法**:在 `docs/design/README.md` 的文档地图表里加一行
    `[`model-library/part-coverage.md`](./part-coverage.md) | …`
    ⇒ **该文件在本任务的禁止改动清单里** ⇒ 本次**不能**自行登记 ⇒ 留给 Lead(见 §6)。

---

## 6 · 门禁前后对比(实测)

| 门禁 | 改前(基线) | 改后 | 差异 |
|---|---|---|---|
| `resolve_part_ownership.py --dry-run` | telehand `uncovered=7` · coffee `uncovered=10` | telehand `member=22 family=5 none=0`(另 1 件 subpart)· coffee `member=10 family=0 none=0` ⇒ **uncovered 归零** | ✔ 目标达成 |
| `check_part_ownership.py` | **18 项红**(8 none + 10 none) | **全绿**(两个 app 无 none/uncovered 红项) | ✔ 目标达成 |
| `definition_check`(telehand) | ① PASS(77 成员)· ⑤ FAIL(6 个既有成员无 `part_role`) | ① PASS(**84 成员**)· ⑤ FAIL(**同样 6 个既有成员**) | ✔ 无新增 |
| `definition_check`(coffee) | ① FAIL(`lead` dim `m/rev` ⇒ 内核单位表无 `rev`) | ① FAIL(**同一处**) | ✔ 无新增(既有问题) |
| `exact-check.sh` | **PASS=13 FAIL=0** | **PASS=10 FAIL=3** | ✗ 3 个红**同源**:selfcheck 的「文档地图漏登记本文件」⇒ 见 §4 第 11 条(需 Lead 在 `docs/design/README.md` 加一行) |
| ├ `step_exact` + `check_exact_tier` | 四台全绿 | 四台全绿;**面片档实体数随新成员变**(telehand 77→**84** · coffee 16→**26**;体积 2630564→**2971520** / 3684620→**3754724** mm³ = 17 个新成员的包络盒体积)⇒ **新成员确实进了装配体**;精确档解析面不变(仍是 930/60) | ✔ |
| ├ `tools/mesh-export/p3-check.sh`(装配投影) | 全绿 | **M0–M4 / N1–N9 全绿**;telehand **84 组件**、coffee **18 组件**;S1–S7 10/9 项 PASS;M1 网格规则 136 件 PASS;M2 逐成员尺寸一致 | ✔ **新增成员进了装配轨且没破投影** |
| ├ `tools/registry/check_registry.sh` | R1–R8 全绿 | **R1–R8 全过**(四台各 8 项 PASS;yes 852 / no 300)· 仅 G5(selfcheck)红 | ✔ 同源 |
| ├ `validate_external.py`(OCCT/trimesh/ezdxf) | 全绿 | 全绿 | ✔ |
| └ `selfcheck.py` | 401/401 | 400/401(红项 = 文档地图) | ✗ 同源 |
| `tolerance_stackup.py`(公差) | 已算完 | 已算完(telehand 1 对配合;coffee 无 fits.json 显式跳过) | ✔ 未受影响 |

---

## 7 · 复现(全部只读/可回滚)

```bash
# 1) 判定器(先审机检本身是否在按当前数据工作)
python3 tools/validate/resolve_part_ownership.py --app telehand --dry-run
python3 tools/validate/resolve_part_ownership.py --app coffee-switch-actuator --dry-run
# 2) 写回归属表
python3 tools/validate/resolve_part_ownership.py --app telehand --apply
python3 tools/validate/resolve_part_ownership.py --app coffee-switch-actuator --apply
# 3) 机检
python3 tools/validate/check_part_ownership.py
# 4) 发现登记(幂等)
python3 tools/validate/register_part_findings.py --app all --register
# 5) 装载期
kernel-rs/target/release/definition_check --space apps/telehand/space/telehand.json --variants /tmp/empty-variants
kernel-rs/target/release/definition_check --space apps/coffee-switch-actuator/space/cs-actuator.json --variants /tmp/empty-variants
# 6) 精确档门禁(改空间前后各跑一次比对)
bash tools/validate/exact-check.sh
```

**写域**(本次只动这些):`apps/telehand/space/telehand.json`(只加成员/属性)·
`apps/coffee-switch-actuator/space/cs-actuator.json`(只加成员/属性)·
`apps/<app>/catalog/part_members.json`(判定器 `--apply` 写)·
`apps/<app>/catalog/fidelity.json`(只改本任务相关条目 + `parts_ownership_note`)· 本文件。

---

## 8 · 资产层接线(2026-12-10)

> **一句话**:上面 §2 的 17 个成员**只进了空间**,没进**资产层** ⇒ 门禁「资产层 A1–A9」的
> **A3** 红(telehand 缺 7 件、coffee 缺 10 件)。本节记录**审检查 → 改派生链 → 验证**的
> 全过程与诚实边界。

### 8.1 · 先审检查本身:A3 到底要什么

`tools/check_asset_layer.sh` 的 A3 判据(逐字义):

| 项 | 判据 | 代码出处 |
|---|---|---|
| `want` | `catalog/visual-map.json` 的 `parts[].part_id` 全集 | A3 内联 Python |
| `have` | `assets/meshes/*.mesh.json` 的文件名(去 `.mesh.json`)全集 | 同上 |
| `missing = want − have` | **非空即红** | 同上 |
| `extra = have − want` | **只有"没在 manifest 里登记"的 extra 才红** | 同上 |

⇒ **A3 要求的是"网格文件存在",不是"manifest 里有条目"**。所以
「只登记不建网格」**过不了 A3**(缺文件仍红);反过来,**多余的网格文件只要在
`assets/manifest.json` 里登记了就不红**(laser 的 `uv_probe` 探针件就是这个口径)。
另两条相关判据:**A1** 只查"已登记条目"的 sha256/文件存在/license ⇒ 漏登记一个网格
**不会**让 A1 红;**A2/A2b** 查网格自洽(格式/索引/退化三角形/绕向);
**A7/A8** 用**同一个求值器**重算 ⇒ 新网格必须**可由声明重算**且**实测包围盒 == 声明尺寸**。

### 8.2 · 改的是哪一段派生链

既有链:`tools/gen_mesh_parts.py`(特征树 → `assets/meshes/<part_id>.mesh.json`)
→ `tools/gen_mesh_lods.py`(LOD 链,只有 laser 的 bench)→
`tools/build_asset_manifest.py --app … --created 2026-11-21`(清单)。
本次**只加一段**:一个新算子 + 17 条声明。

- **新算子 `made_source`**(`tools/gen_mesh_parts.py`):声明只给**件 id**(catalog 条目),
  算子在运行时**读真源**:
  - `.stl` ⇒ 解析顶点包围盒 ⇒ **包络盒代表**(形状用资产层既有的 `rounded_box` 原语);
  - `.dxf` ⇒ 用 **ezdxf** 把 `LINE/ARC` 实体串成闭合环、取**面积最大**的那个(=外廓)
    ⇒ 按 **catalog 材料规格里的板厚**拉伸成板件(圆角就在 DXF 的弧里 ⇒ 是真几何)。
  - 算子**不接收尺寸入参** ⇒ 尺寸永远来自真源文件 ⇒ **不存在第二份尺寸真源**。
- **17 条声明**:`DECLS["telehand"]` / `DECLS["coffee-switch-actuator"]` 里逐件登记
  `{"op": "made_source", "app": …, "catalog_id": …}` ⇒ **不写死任何毫米数**
  (A6 的"零硬编码分支"纪律不变)。
- **清单登记说明**:`tools/build_asset_manifest.py` 在条目 `note` 末尾追加
  `provenance.derived_from.summary` ⇒ 清单里能直接读到
  「**包络盒代表**」还是「**外廓板件(真几何)**」+ 真源文件 + 真源体积;
  `source` 字段另带 `derivation / source_file / source_sha256`。
  (只有带 `derived_from` 的资产会变;其余资产的清单**逐字节不变**。)

### 8.3 · 17 件的网格来源与命名

命名沿用既有约定:**`apps/<app>/assets/meshes/<part_id>.mesh.json`**(A3 的 `have` 就是按
这个约定找的;`part_id` = catalog 条目 id,与 §2 的件 id 同名)。

| 件 id | app | 真源(`catalog/parts-made.json` 的 `file`/`files`) | 派生口径 | 尺寸(mm) |
|---|---|---|---|---|
| `made-assist-plate` | telehand | `media/dxf/assist-plate.dxf` | 外廓闭合环 r6 + 板厚 3 | 34×118×3 |
| `made-master-backplate` | telehand | `media/dxf/master-backplate.dxf` | 外廓闭合环 r8 + 板厚 3 | 132×92×3 |
| `made-motor-plate` | telehand | `media/dxf/motor-plate.dxf` | 外廓闭合环 r5 + 板厚 3 | 92×34×3 |
| `made-remote-backplate` | telehand | `media/dxf/remote-backplate.dxf` | 外廓闭合环 r7 + 板厚 3 | 108×66×3 |
| `made-wrist-bracket` | telehand | `media/dxf/wrist-bracket.dxf` | 外廓闭合环 r5 + 板厚 3 | 70×32×3 |
| `made-master-palm-plate` | telehand | `media/stl/master-palm-plate.stl` | 顶点包围盒(包络盒代表) | 132×104×10 |
| `made-remote-palm-plate` | telehand | `media/stl/remote-palm-plate.stl` | 顶点包围盒(包络盒代表) | 109×108×10 |
| `made-finger-30/35/40` | coffee | `media/stl/finger-30/35/40.stl` | 顶点包围盒(包络盒代表) | 20×12×30/35/40 |
| `made-finger-seat` | coffee | `media/stl/finger-seat.stl` | 顶点包围盒(包络盒代表) | 24×18×10 |
| `made-lateral-seat` | coffee | `media/stl/lateral-seat.stl` | 顶点包围盒(包络盒代表) | 16×26×14 |
| `made-lift-cam` | coffee | `media/stl/lift-cam.stl` | 顶点包围盒(包络盒代表) | 12×18×1.5 |
| `made-limit-block-1/2/3` | coffee | `media/stl/limit-block-1/2/3.stl` | 顶点包围盒(包络盒代表) | 20×12×10 |
| `made-motor-mount` | coffee | `media/stl/motor-mount.stl` | 顶点包围盒(包络盒代表) | 44×44.213×14 |

⇒ 17/17 的**派生尺寸 == §2 空间成员的 `geom_size_*`**(逐轴相等,A8 判据 0 余量)——
因为 §2 的成员尺寸本来就是从同一批真源算出来的(见 §2.1/§2.2 的"几何真源/推导"列)。

### 8.4 · 字节稳定性(自证)

派生链连续跑三遍(`gen_mesh_parts` ×2 app → `build_asset_manifest --created 2026-11-21` ×2 app),
逐文件 sha256 清单的聚合哈希:

| app | 第 1 遍 | 第 2 遍 | 第 3 遍 |
|---|---|---|---|
| telehand(83 个资产文件) | `12dcdc63517883f7…` | 同 | 同 |
| coffee-switch-actuator(30 个资产文件) | `ae7054dc53a40f6a…` | 同 | 同 |

⇒ **同输入 ⇒ 同字节**(网格 `json.dump(..., sort_keys=True, separators=(",", ":"))`,
清单 `json.dump(..., ensure_ascii=False, indent=2)` + 资产按文件名排序 ⇒ 顺序确定)。

**顺带一条实测**(不是本次改动引入的):telehand/coffee 的**既有**网格文件是 2026-12-01
生成的**插入序**序列化(没有 `sort_keys`),本次重生成后统一成 `sort_keys` 口径 ⇒
**既有件的字节变了**。两条对照证明**与本次改动无关**:

- **改动中立性**:把本次新增的段落反向摘掉(得到"改动前的生成器"),在同一份空间上跑
  ⇒ **既有 76 件(telehand)/20 件(coffee)逐字节相同**,只有新增的 7/10 件不同
  ⇒ 本次改动对既有件**零影响**。
- **内容等价性**(未改动的对照 app):lab-thermal 的 12-01 旧文件 vs 本次同一生成器重生成
  ⇒ **15/15 件解析后内容逐字段相同**(只有键序不同)。

A4 哨兵(laser)不受影响(它的文件本来就是 `sort_keys` 口径,聚合哈希
`15cfa8524c1bb161` 前后不变)。

### 8.5 · 门禁实测

| 门禁 | 结果 |
|---|---|
| `bash tools/check_asset_layer.sh` | **A1–A9 全绿**;A3:telehand `OK 83` / coffee `OK 30`(原 76 / 20);A7/A8:150 件(原 133);A9 `0/153` |
| `bash tools/validate/exact-check.sh` | **PASS=13 FAIL=0** |
| `python3 tools/model_catalog.py --validate` | **0 项失败** |

### 8.6 · 诚实边界与 Lead 接线点

1. **12 件是"包络盒代表"**(STL 顶点包围盒):渲染里**看不到真形状**(压指/座/凸轮/限位块/
   电机座/两块掌板都是盒子);真形状在 `media/stl/*.stl` 里。清单与 `provenance` 都写明了
   「包络盒代表」并附**真源网格体积**(如 finger-30 = 1982.5 mm³)⇒ 不会被误当成真件体积。
2. **5 件 DXF 板件是"外廓板件"**:孔与槽**未扣** ⇒ 资产体积 = 实心外廓(assist-plate
   11940.6 mm³,而净切割面积口径是 3791.9 mm²×3);**质量口径仍以空间成员为准**
   (§2 的净面积×板厚×ρ),两者不要混用。
3. **精确档没有这 17 件**:`made_source` 没有 OCCT 解析等价 ⇒ `step_exact` 对它们只能
   "面片兜底";且它们在 `artifacts/<app>/csg-tree.json` 里的 `geometry_source` 仍是
   `envelope(box)` ⇒ 精确档 STEP 不含它们(**与改前一致,没有回退**)。要让它们进精确档,
   需要 Lead 决定"面片兜底"还是"给该算子补解析等价"。
4. **空间构建器还没登记这 17 个成员**:`apps/<app>/tools/build_space.py` 的 `geom` 表里
   **没有** `plate_assist`/`finger_30`/…(这 17 个成员是 2026-12-09 直接写进
   `space/*.json` 的)⇒ **下次重建空间会丢掉这 17 个成员** ⇒ **Lead 接线点 ①**:
   把 §2.1/§2.2 的几何与挂接位置补进 `build_space.py`。
   ⇒ **已闭合(2026-12-10)**:两个构建器都补进了这 17 个成员(几何/材料/质量**从 catalog 真源读**)
   ⇒ 重建空间**逐字节**等于落库文件 ⇒ 见 **§9.1**。
5. **`catalog/fidelity.json` 的 `known_uncovered` 里那几条"件装不进成员"的发现现在
   不再触发**(网格包围盒 == 成员尺寸)⇒ 那几条登记变成"历史发现";`fidelity.json`
   本次**禁止修改** ⇒ **Lead 接线点 ②**:要不要把"已补仿真 + 资产层已接线"写进去。
   ⇒ **已闭合(2026-12-10)**:5 条 DXF 板件的发现已改写成「**历史发现 · 已闭合**」(保留原编号与原描述)
   ⇒ 见 **§9.2**。
6. **制造包未重建**:`apps/<app>/manufacturing/package.json` 本次没动;两 app 的制造包
   **没有**引用 `assets/meshes/*`(只有 lab-thermal 的 `rack` 引用,而 lab 未动)⇒
   `check_manufacturing_parts.sh` / `check_geometry_determinism.py` 不受影响。
7. **lab-thermal 的既有网格仍是 12-01 的插入序序列化**(没重生成,避免无关字节漂移)⇒
   该 app 的网格不是 `sort_keys` 口径;若 Lead 要全仓统一,重跑一次
   `gen_mesh_parts --app apps/lab-thermal` + `build_asset_manifest` 即可(语义不变)。

---

## 9 · 已知边界登记(2026-12-10)与两个 Lead 接线点的闭合

> **一句话**:§8 把 17 件接进了**资产层**;§9 把剩下的两件事钉死:
> ① **空间构建器**已登记这 17 个成员 ⇒ 重建空间不再丢件(逐字节对账);
> ② `fidelity.json` 里 5 条"装不进成员"的发现改写成**历史发现 · 已闭合**;
> ③ 三条**已知边界**(不是"已解决")原样登记在案 —— 它们**仍然是边界**。

### 9.1 · 构建器接线(§8.6 接线点 ① —— **已闭合**)

**改了什么**(两个文件,只写这两个):

| app | 文件 | 改动 |
|---|---|---|
| telehand | `apps/telehand/tools/build_space.py` | 新增 `MADE_PART_MEMBERS` 表(7 件)+ 真源读数器(`_parts_made_index` / `_plate_thickness_mm` / `_material_density` / `_stl_bbox_mm` / `_dxf_cut_loops` / `_dxf_cut_geometry`)+ `build_made_part_members()`;`build_members()` 末尾 `members.extend(...)` |
| coffee-switch-actuator | `apps/coffee-switch-actuator/tools/build_space.py` | 新增 `MADE_PART_MEMBERS` 表(10 件)+ `_material_density()` / `_cad_report_rows()` / `build_made_part_members()`;`build_space()` 末尾 `members.extend(...)`;读集去重 `_dedup()`;空间文件按 `sort_keys` 落盘 |

**尺寸/材料/质量从哪读(不许手填第二份)**:

| 量 | telehand(7 件) | coffee(10 件) |
|---|---|---|
| 几何文件 | `catalog/parts-made.json` 的 `file`(DXF 5 + STL 2) | `catalog/parts-made.json` 的 `files[0]`(STL 10) |
| 包围盒 | DXF ⇒ CUT 层**外廓闭合环**的包围盒;STL ⇒ 顶点包围盒 | `media/cad-report.json` 的 `bbox`(网格实测) |
| 体积 | DXF ⇒ **净切割面积 × 板厚**(逐环解析,孔/槽已扣);STL ⇒ catalog `volume_mm3` | `media/cad-report.json` 的 `volume_mm3` |
| 密度 | `catalog/parts-made.json` 的 `materials[<material>].density_kg_m3`(PA-CF 1100 / 铝 2700) | `catalog/parts-mechanics.json` 的 `material-pa-cf-filament.key_specs.density_kg_per_m3`(1100) |
| 板厚 | catalog **材料规格**里的 "N mm"(与 `tools/gen_mesh_parts.py` 同口径) | — |
| 材料 | catalog 条目的 `material` | catalog 条目的 `material`(去括号取牌号) |
| 挂接位置 / `part_role` | **装配决策**(与既有 `TREE` 表同一性质)⇒ 写在表里 | 同左 |

⇒ 改 DXF/STL/catalog ⇒ 重跑构建器即跟随;**没有"手填尺寸"的入口**。
(§2 的 `rrect(...)` 与孔清单是**生成器出处的引用文本**;面积/体积/质量是**真源算出来的**。)

**等价性检查(实测)**:

```text
# 备份 → 重建 → 逐字节对账
telehand : space/telehand.json      与备份 **逐字节相同**(84 成员)
coffee   : space/cs-actuator.json   与备份 **逐字节相同**(16 成员)
两者     : python3 tools/build_space.py --check ⇒ 一致 ✓   (改前:不一致 ⇒ 重建会丢 17 个成员)
装载期   : definition_check telehand ⇒ ① PASS(84 成员)
           definition_check coffee   ⇒ 报 UNDECLARED_READ(avg_current@pair)——
           **与改前完全相同的同一条错误**(既有缺口,见 §9.4)⇒ 行为零变化
```

⇒ 语义等价(成员数、每个成员的 `attrs` 键值与 `source` 全等)成立,且比语义等价更强:**逐字节相同**。

**★ 版本戳钉在"内容版本"上(不是构建戳)**:`catalog/parts-made.json` 的 `generated` 字段是
**CAD 生成器的构建戳**(`apps/telehand/tools/gen_cad.py`:`STAMP = datetime.date.today().isoformat()`)
⇒ 每跑一次 `gen_cad.py --check`(门禁 `apps/telehand/tools/check_telehand.sh` 就会跑)
它就变成当天 ⇒ 若拿它当 `part_source.source.version`,**空间定义每天漂移**
(且 `p2-check.sh` 的 F1「build_space --check」会红)。
⇒ 构建器里把版本串钉成 `schema + 内容 as-of 日期`(2026-12-03),并用**内容哈希自检**
(`schema`+`materials`+`items` 的 sha256,不含 `generated`):内容真变了 ⇒ **直接报错**
(提示更新版本戳并重建空间),不悄悄说谎。
实测:重跑 `gen_cad.py --check` 后 `build_space.py --check` 仍「一致 ✓」⇒ **零漂移**。
(coffee 的 `catalog/parts-made.json` 不被 `gen_cad.py --check` 改写 ⇒ 它的 `updated` 稳定 ⇒ 无此问题。)

### 9.2 · 发现登记改写(§8.6 接线点 ② —— **已闭合**)

`apps/telehand/catalog/fidelity.json` 的 `known_uncovered` 里,5 条 DXF 板件的
"装不进成员"发现已改写成:

> **历史发现 · 已闭合(2026-12-10:派生链补 `made_source` 算子后,网格 bbox 与成员声明尺寸逐轴相等)**
> ⇒ `P-made-assist-plate` / `P-made-master-backplate` / `P-made-motor-plate` /
> `P-made-remote-backplate` / `P-made-wrist-bracket`

**原编号与原描述一个字未删**(整条原文保留在标记之后);**其余条目未动**
(`known_uncovered` 条数 27 → 27)。
`parts_ownership_note` 由 `python3 tools/validate/register_part_findings.py --app all --register`
刷新(幂等:两次都是"已登记 **0** 条新发现")。
**telehand 触发中的发现数:12 → 7**(实测 `check_part_ownership.py` 打印"已登记发现 7";
7 = 5 个 `made-shaft-tower-*` + 2 个 `made-remote-coupler-*`,都是**仍在触发**的)。

### 9.3 · 三条**已知边界**(不是"已解决")

> 这三条**在 2026-12-10 仍然成立**;本节只是把它们**登记成边界**,不是宣布解决。

1. **12 件是"包络盒代表"**(STL 顶点包围盒):渲染里**看不到真形状**
   (压指/压指座/侧向座/凸轮/限位块×3/电机座 + 两块掌板 = 12 件都只是盒子);
   **真形状在 `media/stl/*.stl` 里**。资产清单与 `provenance.derived_from` 都写明了
   「**包络盒代表**」并附**真源网格体积**(如 `made-finger-30` = 1982.5 mm³;
   `made-master-palm-plate` = 44123.5 mm³)⇒ 不会被误当成真件体积。
   ⇒ **空间成员的 `geom_size_*` 与这个包络盒一致**(逐轴相等),但**渲染画面 ≠ 真零件**。
2. **5 件板件(钣金)的体积按"实心外廓"计**:**孔与槽未扣**
   (如 `made-assist-plate` 资产体积 11940.63 mm³,而净切割面积口径 = 3791.9 mm² × 3 mm
   = 11375.7 mm³)。⇒ **两套体积口径不要混用**:
   **质量口径以空间成员为准**(净切割面积 × 板厚 × ρ,见 §2.1 与各成员的 `geom_note`),
   资产层的 `source_volume_mm3` 只用于说明"包络/实心外廓"的体积量级。
3. **精确档 STEP 不含这 17 件**:`made_source` **没有 OCCT 解析等价** ⇒ `step_exact`
   对它们只能"面片兜底";它们在 `artifacts/<app>/csg-tree.json` 里的 `geometry_source`
   **仍是 `envelope(box)`**(telehand 7 个 / coffee 10 个,实测全部命中)
   ⇒ 精确档(analytic)只含 75 个(telehand)/ 5 个(coffee)成员
   (`artifacts/<app>/assembly-exact.report.json` 的 `members` 段里**查不到**这 17 个 id)。
   ⇒ 精确档 STEP **与改前一致,没有回退**;要让它们进精确档,需要 Lead 决定
   "面片兜底"还是"给该算子补解析等价"。

### 9.4 · 诚实缺口(**既有**,不是本次引入)

- ~~**coffee 的空间装载不起来**~~ ⇒ ✅ **已修(2026-12-12)**:三个量(`energy_action` /
  `avg_current` / `battery_days`)改成**对级 `ble_power` 量**(`supply` 读/写它们 ⇒ 必须对级);
  装载期报 `UNDECLARED_READ: avg_current@pair` 与其后被挡住的 `LAYER_CONFLICT` **都已消除**
  ⇒ 口径与差异登记见 [`../../apps/coffee-switch-actuator/MODEL.md`](../../../apps/coffee-switch-actuator/MODEL.md) §8。
- ~~**`MODEL.md` 与空间定义不一致**~~ ⇒ ✅ **已对齐(2026-12-12)**:以 **`MODEL.md` 为准**
  (它自己的抬头就是"这份文件是契约")⇒ 空间定义改成:`energy_action` 进 `supply` 的写集
  (MODEL.md §3.3 说 `cs.supply` 产它)· 三个量挂到对级 `ble_power`(MODEL.md §1.2)·
  角色量按 M4 拆成 `actuation_role` / `mounting_role` / `supply_role`。
  ⇒ ⚠ **仍需 Lead 接线**:`apps/coffee-switch-actuator/tools/build_space.py` **未同步**
  (它会重新生成改前的定义)⇒ **重建空间 ⇒ 会把这次改动覆盖掉**。
- **`docs/design/README.md` 的文档地图**:本文件此前未登记 ⇒ selfcheck 401/401 的那一红;
  该文件不在本次写域 ⇒ 仍需 Lead 加一行(本次 selfcheck 实测已全绿,说明 Lead 已接线)。

### 9.5 · 输入源口径(2026-12-12 · ADR-0059)

> **一句话**:空间定义里,属性条目上写 `"kind": "input"` 的那个量 = **输入源**
> = **外部给定、不是任何行为算出来的量**。

| 项 | 口径 |
|---|---|
| **表达位** | 属性条目(顶层 `attributes` 与成员 `attrs` 都行)上的**可选** `kind: "input"` |
| **只读** | 行为写它 ⇒ 装载期报 `INPUT_SOURCE_WRITE`;运行期写它 ⇒ `ATTRIBUTE_WRITE`(它就是只读常量) |
| **不需要写者** | 不参与"一个量一个写者"的竞争(与属性同口径)⇒ 不会撞 `NO_WRITER` |
| **能进读集** | 装载期能引用 ⇒ **不再报 `UNDECLARED_READ`** |
| **不参与依赖图** | 没有写者 ⇒ 依赖图里没有它的边 |
| **判据** | ⚠ **判据不能直接判它**(窗口里没有历史 ⇒ `EMPTY_WINDOW`)⇒ 输入源是**供给侧**的槽,给行为消费 |

**咖啡机空间的两个使用者**(它们是**使用假设**,不是机器的物性):

| 量 | 是什么 | 出处 |
|---|---|---|
| `power.actions_per_day`(12 次/天) | 使用强度假设 | `apps/coffee-switch-actuator/docs/electrical-and-control.md`("每天 12 次 ⇒ 0.035 Ah/天")· `docs/drive-and-transmission.md`("12 次/天 × 365 天 × 3 年") |
| `ble.app_latency_ms`(120 ms) | 手机 App 侧的延迟假设 | `apps/coffee-switch-actuator/tools/budget.py:483`(算式读它) |

**反过来**:`energy_action` / `avg_current` / `battery_days` **不是**输入源 ——
它们由 `tools/budget.py:485-487` **算出来** ⇒ 是**模型结论** ⇒ 用"对级量 + 唯一写者"表达
(逐条理由见 [`../../apps/coffee-switch-actuator/MODEL.md`](../../../apps/coffee-switch-actuator/MODEL.md) §8.2)。

⇒ 决策与论证:**[ADR-0059](../../adr/0059-input-source-slot.md)** ·
⇒ 零破坏实测:关掉这个特性的前后,七个空间文件的装载结果**逐字段空 diff**。
