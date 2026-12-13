# P9-Q · 四台投影登记论证（复核交付 · overlay）

> **状态**：**复核完成**（2026-11-29 · task-25 · overlay 校验全绿；骨架=task-24 工具产出）。
> **规格**：[projection-registry-spec.md](./projection-registry-spec.md)（§1 登记项 / §2 no 白名单 / §2a yes 码 / §3 yes 模式词汇 / §4 机检 R1–R7）。
> **一句话**：task-24 骨架逐格复核完毕——**212 处修正**（四台合计）+ 全部 yes 格补齐理由码与全字段 export_spec/verification，
> 交付为四份 review overlay（`tools/registry/overlays/<app>.json`，schema `simspace-projection-registry-review/1.0`），
> 由 registry 工具合并接线（p2-tele）或临时校验器 `tools/registry/review-check.py` 校验（当前全绿）。
> **清单是活动的**：overlay provenance 记真源哈希，真源一变 R5 报红重生成。

---

## 0 · 备料实测快照（2026-11-29，只读盘点，机检会重验）

| 事实 | 值 | 依据（文件 · 字段） |
|---|---|---|
| 四台成员数 / 无几何成员 | laser 11/0 · telehand 77/**1**(`scenario_cond`) · coffee 6/0 · lab 15/0 | `apps/<app>/space/*.json` `members[].attrs` 无 `geom_shape` |
| CAD 装配管线 geometry_source（csg-tree.json） | laser **envelope×11**（task-22 未收口）· telehand **asset-mesh×75 + csg×1** · coffee **asset-mesh×5 + csg×1** · lab **asset-mesh×15** | `artifacts/<app>/csg-tree.json` `.members[].geometry_source` · `.assembly_solid_count` |
| ⚠ 旧覆盖表已过期 | `artifacts/<app>/asset-coverage.json` 仍写 envelope（如 lab 15/15 envelope）⇒ 与 csg-tree 矛盾 ⇒ 登记表 provenance 须以 csg-tree/装配索引为准 | 同上两文件对比 |
| ★ 旧覆盖表处置（Lead 裁定 2026-11-29） | 四台 `asset-coverage.json` 已**标注 deprecated**（文件内 `"deprecated"` 段指明取代者 = 投影登记表 + csg-tree/装配索引；成因 = 生成代码在 p2-tele 崩溃中丢失，文件停在 10:20 envelope 版）⇒ 不静默保留矛盾数据；登记表落地后由其取代 | 四台 `asset-coverage.json` `.deprecated` 段 |
| 外部验证 | OCCT: telehand solid 32+shell 302/成员 76 ✓ · coffee solid 3+shell/索引 8 ✓ · trimesh: telehand obj/ply 76076 三角形==stl 76 ✓ · ezdxf: 6 板件实体数/范围 ✓ | `tools/validate/validate_external.py` 输出（逐 app 断言 + ✓） |
| mesh-stl 产物 | telehand 76 · coffee 6 · lab 15 · laser 0（见 §1 未决项） | `artifacts/<app>/mesh/*.stl` |
| cad-dxf 产物 | telehand 6 板件 · coffee 7 件；laser/lab 无 | `artifacts/{telehand,coffee-switch-actuator}/dxf/` |
| cad-bom 产物 | telehand/coffee/lab 各一份（rows 内含零件行 + honest_bounds）；laser 无 | `artifacts/{telehand,coffee-switch-actuator,lab-thermal}/bom.json` |
| gcode | 仅 laser-engraver（le_v1 判据族）；其余三台 functions 无刀路词汇 | `apps/laser-engraver` space functions / `docs/design/g1-gcode-export.md` |
| render | 四台 visual-map 齐备、cprime_raster/studio 均出过帧（lab 实证见 p2-lab-projection.md §1） | `apps/<app>/catalog/visual-map.json` |

---

## 1 · laser-engraver（11 成员）

**谁导**：全部 11 成员对 `cad-step`/`csg-tree`/`render` 决策 **yes**（几何来源：现 envelope×11，task-22 收口后转 asset-mesh；登记表 verification 按 R2 与当时管线一致）。
**谁不导 / 预期 no**：

| 目标 | 预期 | evidence |
|---|---|---|
| `cad-dxf` | no · `superseded-by-richer-target` | 板件轮廓已由 `artifacts/laser-engraver/gear-train-A/profiles/*.csv`（G2 逐点齿廓，2D 已有更完整表达）；整机无下料板件需求（无板件 catalog） |
| `cad-bom` | **yes · `target-applicable`（Lead 第二次裁定，推翻首轮 no）** · mode=`table` | 真源在案：`apps/laser-engraver/catalog/parts.json`（catalog_version 1.0 · **16 类目** · 每条带厂商规格页 source+访问日期）⇒ 产物已生成：`artifacts/laser-engraver/bom.json + bom.csv`（**76 行/76 · 挂接 0 未挂接 76 · 每条 source 非空** · 出处 3d13882cd14b；tools/bom-projection 增 categories[] 读法）。首轮"无 parts-\*.json/无产物 ⇒ no"不成立：文件是 `parts.json` 非 `parts-*.json`，且"没做"不能当"不适用" |
| `gcode` | **yes（机器级 + 运动链成员）· `toolpath`** | ★ **Lead 裁定（2026-11-29）**：gcode 对本设备适用 ⇒ **不写 target-not-applicable**。刀路是**机器级**产物（运动程序 + 机头执行）：`axis_x/axis_y/axis_z/axis_a/head` 五个运动链成员 decision=**yes**、mode=`toolpath`、source=`le.gcode_motion` 行为 + 运动程序（`fixtures/g1-square.gcode`），verification 引 G1 逐路径对账（16/16 · 最大误差 7.82e-11 m，见 `docs/design/g1-gcode-export.md`）；**其余 6 成员** decision=no、code=`represented-by-other-member`，evidence="该成员几何不进入刀路；刀路由 {axis_x,axis_y,axis_z,axis_a,head} 的运动链给出" |

**未决项**：① task-22（asset-mesh 族）收口后 laser 11 件 geometry_source 由 envelope→asset-mesh，登记表 R5 会报过期 ⇒ 重生成（预期行为，不是缺陷）；② 成员级 gcode 行的粒度（整机 vs 头成员）待与 task-24 骨架对齐后拍板。

## 2 · telehand（77 成员，1 无几何）

**谁导**：76 有几何成员对 `cad-step`/`mesh-stl`/`csg-tree`/`render` 全 **yes**；geometry_source 主体 asset-mesh（75/76，唯一 csg = 某板件，见 csg-tree.json），STEP 走 FACETED_BREP（task-21 口径：面片 ⇒ faceted，OCCT 实证）。
**谁不导 / 预期 no**：

| 成员/目标 | 预期 | evidence |
|---|---|---|
| `scenario_cond` × 全部目标 | no · `not-a-geometric-entity` | space 成员 attrs **无 `geom_*`**（逻辑根/条件节点） |
| 多数成员 × `cad-dxf` | no · `superseded-by-richer-target` 或 `target-not-applicable` | 仅 6 板件有 2D 下料需求：`artifacts/telehand/dxf/{master-backplate,motor-plate,arm-joint-plate,assist-plate,remote-backplate,wrist-bracket}.dxf`（ezdxf 实体数 34/24/12/14/20/18 ✓）；其余 70 件非板件（`catalog/parts-mechanics.json` 类别字段） |
| 非板件成员 × `cad-bom` | 仍 yes（BOM 是行级视图，成员经挂接出现） | `bom.json` `.rows`（未挂接零件显式列出，p3-bom 机检②） |
| 运动件 × `render`/`cad-step` | yes + **verification.note 带已知限制**（★ Lead 裁定：限制只写 verification.note，rationale 只放白名单 code，两者不混）：`已知限制(G-asset-2state):资产为静态形态，未做运动两态；本项验证只覆盖静态形态的导出与几何有效性` | `docs/design/p8-asset-layer.md` §4-2 |

## 3 · coffee-switch-actuator（6 成员）

**谁导**：6/6 对 `cad-step`/`mesh-stl`/`csg-tree`/`render` yes（asset-mesh×5 + csg×1：`bracket` 走 geo-kernel SDF 带孔板，resolution=48，参数引用带量纲属性）。
**谁不导 / 预期 no**：

| 目标 | 预期 | evidence |
|---|---|---|
| `cad-dxf` | **7 板件 yes**（clamp-base/left-edge-clip/motor-plate/rail-support-mid/rail-support-rear/rear-hook 等，`dxf-projection.json` plate_registry）· 其余 no·`target-not-applicable`（无 2D 下料需求） | `artifacts/coffee-switch-actuator/dxf/` |
| `cad-bom` | yes（machine/bracket/drive/ble/power/camera 经 parts-*.json 挂接） | `bom.json` + `catalog/parts-*.json` 四份 |
| `gcode` | no · `target-not-applicable` | 设备能力：space functions 为开关/按压动力学族，**无加工刀路能力**（`apps/coffee-switch-actuator/space/cs-actuator.json` functions 列表 + `MODEL.md` 功能节） |

**未决项**：OCCT 对 coffee 报 solid 3 / 索引 8（差异 = 退化面丢弃，task-21 已登记口径）⇒ 登记表 verification 引用该口径。

## 4 · lab-thermal（15 成员）

**谁导**：15/15 对 `cad-step`/`mesh-stl`/`csg-tree`/`render` yes，geometry_source 全 asset-mesh（task-23 资产层：rack=型材框架/风机=fan 构造器/其余圆角盒，sha256 见 `assets/manifest.json`）。
**谁不导 / 预期 no**：

| 目标 | 预期 | evidence |
|---|---|---|
| `cad-dxf` | no · `target-not-applicable` | 场景为热学台（`apps/lab-thermal/catalog/params.json` meta），无板件下料；无 `dxf/` 产物目录 |
| `cad-bom` | yes（p3-bom 已产 `bom.json/csv`） | `artifacts/lab-thermal/bom.json` `.rows` |
| `gcode` | no · `target-not-applicable` | space functions = fan_curve/channel/air_flow/fan_force/cross_heat/exhaust_margin/sensor_deviation/power_headroom（热学族，无刀路） |

**未决项**：① `asset-coverage.json` 过期（§0 ⚠）⇒ 随登记表 R5 一起刷新；② 传感器四件为 sensing，render 可见性受遮挡留痕口径约束（p2-lab §1）。

## 5 · 复核结果（overlay · 2026-11-29 实测）

| app | 骨架格数 | 修正 | 有效 yes/no | 主要修正 |
|---|---|---|---|---|
| laser-engraver | 88 | 17 | 71/17 | ① gcode：6 非运动链成员 yes→no·represented-by-other-member（运动链 5 成员 yes·toolpath-actor，Lead 裁定）；② cad-bom：**维持 yes 并补全**（Lead 第二次裁定推翻首轮 no：parts.json 是真 BOM 源，已产出 bom.json/csv 76 行 · mode=table · 每条 source 非空）；③ cad-dxf 证据具体化（齿轮轮廓属 gear-train-A 空间） |
| telehand | 616 | 154 | 456/160 | ④ scenario_cond×cad-bom yes→no·not-a-geometric-entity（bom rows 112 行无它）；⑤ cad-dxf 全表 yes→no·target-not-applicable（板件是**零件级** made-\*，bom rows[].linked=false ⇒ 成员粒度无 DXF 可导，产物在 artifacts/telehand/dxf/ 六件）；⑥ gcode no 证据补 functions 词汇 |
| coffee-switch-actuator | 48 | 11 | 37/11 | ⑦ cad-dxf：仅 **bracket 维持 yes**（visual-map parts[motor_plate].member_id=bracket ⇒ motor-plate.dxf，mode=contour-2d）；其余 5 成员 yes→no·target-not-applicable（其余板件是 catalog 零件级，非成员 visual-map part）；⑧ gcode no 证据补 MODEL.md 功能节 |
| lab-thermal | 120 | 30 | 90/30 | ⑨ 决策全维持，no 证据具体化（params meta 热学台 / functions 热学族清单）、yes 补码+全字段 spec |

**逐格覆盖**：全部 872 格（四台合计）有效决策均有 rationale{code∈白名单,text,evidence≥1 可核}；全部有效 yes 均有 export_spec{mode∈§3 词汇,mapping,source(资产路径+sha256+license 或表达式/行为),placement(挂接树/Run@step),appearance(visual-map part color),outputs[],verification{断言,实测}}。校验器：`python3 tools/registry/review-check.py`（Q1–Q5 全绿；Q4 抽样断言"修成 no 的格产物确实不存在"）。

**登记表的"登记"边界（诚实）**：overlay 是**论证与修正**的交付形态；`tools/registry` 尚未接线合并（task-24 收口中）⇒ 最终 `check_registry.sh` 全绿需在合并接线后复跑；本篇与 overlay 由 R5（真源哈希）与 Q3（from 一致性）钉在当前真源上，真源变更即过期。

## 6 · 填充规程（已执行；真源再变时照此重跑）

1. 跑 `tools/registry` 生成骨架 ⇒ 逐格与本篇 §1–§4 预期对比；不一致 ⇒ **以工程判断修正工具输出**，`rationale.text` 写明"工具判 X、修正为 Y，理由 + 本篇 §N 行号"；
2. yes 项逐格补 `export_spec`：mode（asset-mesh ⇒ `faceted-brep`；CSG ⇒ `boolean-leaves`；DXF ⇒ `contour-2d`；gcode ⇒ `toolpath`；解析盒/棱柱 ⇒ `analytic-solid`——**离散轮廓不得 analytic**）/ source（资产路径+sha256+license）/ placement（挂接树 parent/frame/offset，动件 Run@step）/ appearance（visual-map part color）/ outputs（§0 路径）/ verification（外部验证断言+实测数）；
3. no 项逐格核 code 白名单 + evidence ≥1 条可核（§0/§1–§4 已备）；
4. 验收：`tools/registry/check_registry.sh` 全绿 + `tools/validate/validate_external.py` 全绿 + selfcheck 395/395；
5. 本篇从"骨架"转"现行"，每台节补"工具复核差异记录"。
