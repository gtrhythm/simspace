# telehand · 交付说明（遥操作手（穿戴式主从手））

- **能否直接下单造出来**：**112/112 件就绪**（七项：几何可制造 · 材料 · 工艺 · 公差结构化 · 工艺卡含关键尺寸与检验方法 · 出处 · trust_source）
- **模型粒度**：`L1` —— 空间里的绳传动/齿轮为尺寸与包络;绳弹性、齿面接触为假定
- **几何档**：精确档解析件 75 · 面片兜底 0
- **制造包**：`apps/telehand/manufacturing/`（package.json · parts/ · sheets/ · process-cards/ · assembly/ · gaps.md）
- **下单包**：`artifacts/order-packages/telehand/`（CHECKSUMS.sha256 + 逐件核验 verify.json）

## 逐件就绪度缺口（工程可直接照此补）

（无 —— 全部就绪）

## 装配紧固件与扭矩

| 层级 | 件数 | 含义 |
|---|---|---|
| **已确认绑定** | 0 | 装配图可直接标注该处用什么紧 |
| **有目录候选**(待确认) | 84 | 候选只引用目录里真实存在的条目 ⇒ 确认即成正式绑定 |
| **无候选**(需采购选型) | 0 | 目录无对应规格 ⇒ 需先选型 |

扭矩建议表：`manufacturing/assembly/torque_plan.json`（工程默认档，**待确认**，不编型号）

## 采购清单（一次查一批，不是逐件从零查）

| 采购项 | 件数 | 做法 |
|---|---|---|
| 外购件缺厂商规格页 URL | 3 | 型号/材料/单价多已就绪 ⇒ 只补 URL 与核对日期 |
| 外购件缺交期 | 40 | 标准件填目录标称交期；定制/长尾件向供应商确认 |
| 外购件缺备选来源 | 40 | 同规格国产替代/同类不同品牌各记一条(型号+链接) |
| 检验量具未登记采购来源 | 见清单 | 量具名在工艺卡里都有，缺的是在哪里买 |
| 外购件目录**质量字段与尺寸自相矛盾** | 1 | `alu-tube-6061-od25x2` 的 `mass_g_m=160 g/m` 等价壁厚 0.78 mm(声明 2 mm ⇒ 390.2 g/m)⇒ 本仿真**以尺寸为准**⇒ 该字段需向厂商复核 |

## 下单前审计（能不能真的下单给外部厂）

| 检查项 | 通过 | 总数 | 缺口 |
|---|---|---|---|
| 紧固件连接**已确认绑定**(人签字生效) | 0 | 84 | 读 fastener_bindings.json ⇒ 与签字工作流同源;确认数 ⇒ 装配图可直接标注紧固件 |
| 紧固件连接**真源已声明** | 0 | 84 | fasteners.json 里 status=declared 的连接(装配图真源) |
| 紧固件连接**有目录候选**(待确认) | 84 | 84 | 候选只引用目录里真实存在的条目 ⇒ 人工确认即成正式绑定 |
| 紧固件连接**无候选**(需采购选型) | 0 | 84 | 目录里没有对应规格的紧固件 ⇒ 需先采购选型 |
| 装配步骤工具/扭矩**已确认** | 0 | 85 | 未确认 ⇒ 装配工时与工具采购无法预估(工具尚未推出(需先签紧固件)) |
| 装配扭矩**有依据的建议**(待确认) | 84 | 84 | 工程默认档建议已生成(见 assembly/torque_plan.json)⇒ 需按实际厂商件确认后转正式声明 |
| 检验量具可在目录采购(有厂商+规格页) | 0 | 0 | 未采购登记的量具(无)⇒ 检验工位需另行采购,交期不可控 |
| 外购件有单价 | 37 | 40 | 无单价 ⇒ 无法报价/比价 |
| 外购件有交期 | 0 | 40 | 无交期 ⇒ 无法排产(采购期通常是关键路径) |
| 打印件有材料档 | 69 | 69 | 无材料档 ⇒ 耗材成本不可估 |
| 打印件有工时估算 | 0 | 69 | 无工时估算 ⇒ 制造周期不可估(估算由 tools/package/estimate_print_time.py 按几何算) |
| 非打印工艺件(单列·不计入打印工时) | 1 | 1 | 工艺=激光切割/型材下料 ⇒ 下料工时另计 |
| **所选变体**已记录 | 0 | 1 | 未记录 ⇒ 采购清单无法按变体裁剪(可能多报;J/K 两套传动件会同时在包里) |
| 外购件有备选来源 | 0 | 40 | 无备选 ⇒ 断供风险无处落(采购最常见的风险) |

## 结论所依赖的建模假定（★ 制造方必读：下面每条结论都是「**有条件的成立**」）

> **为什么必须有这一节**：本报告前面给的是「成立 / 不成立」。
> ⇒ 但**每一条都依赖若干建模假定** ⇒ ⇒ 只看结论会读成「**无条件的成立**」 ⇒ ⇒
> 制造方就会按「无条件成立」去下料、选型、验收 ⇒ ⇒ **这是交付里最容易被误读的一处**。
> ⇒ ⇒ 这一节把依赖**逐条写出来**，并标出**假定方向 ⇒ 对结论的影响方向**：
> - **方向已知且偏乐观** ⇒ 制造方**加安全系数**就能兜住 ⇒ ⇒ **可以继续下单**。
> - **方向未知** ⇒ **不能靠系数兜** ⇒ ⇒ 要么实测，要么在验收里补一项实测。

| # | 建模假定 | 当前取值 / 口径 | 出处 | 依赖它的结论 | 假定方向 ⇒ 对结论的影响 | 兜办法 |
|---|---|---|---|---|---|---|
| A-1 | **齿侧间隙对回差的影响未建模** | 公差带仅覆盖配合件；装配间隙链未叠加 | `apps/telehand/catalog/fidelity.json` `known_uncovered`；L-4 未建模 | `backlash_ok` | ⚠ **偏乐观** —— 真实装配的间隙叠加 ⇒ **实际回差大于**给定参数 ⇒ 回差判定偏乐观 | 回差按**公差链叠加上限**加系数 |
| A-2 | **真实接触力学未建模**（gear_contact / pad_contact） | L1 接触为刚性接触 | `apps/telehand/catalog/fidelity.json` `known_uncovered` | `接触力相关判据` | ★ **方向未知** —— 接触刚度/摩擦未建模 ⇒ 接触力与温升**方向判不出来** | ★ **验收加「接触温升」实测项**，或做 L3 接触级仿真 |
| A-3 | 绳路弯曲摩擦是**静态标定**系数（动态/热耦合未建模） | 静态标定 | `apps/telehand/catalog/fidelity.json` `known_uncovered` | `arm_bend_loss_run`、`motor_run` | ⚠ **偏乐观** —— 热态摩擦**大于**静态标定值 ⇒ 实际出力更小 | 出力按**热态**折算（连续握持场景） |
| A-4 | **公差/装配叠加链未建模** | 仅模型给定的回差参数 | `apps/telehand/catalog/fidelity.json` `known_uncovered` | `backlash_ok`、`装配相关判据` | ⚠ **偏乐观** —— 实际装配误差叠加 ⇒ 各判据**只覆盖给定参数**，不覆盖装配后的分布 | 按**公差带**做抽样验收（不是只测标称件） |
| A-5 | **关节等效惯量按「直链全展开」上界算，且远端手部/负载质量未折合** | 远端段 Σ(m·d²+I_cm)(直链上界)· 远端件质量未计入 | `apps/telehand/catalog/fidelity.json` `known_uncovered`；`docs/design/geometry-to-mass-inertia.md` | `arm_joint_run`（关节动态类结论） | ⚠ **偏乐观** —— 实际弯曲构型惯量更小 + 远端质量未计 ⇒ 惯量被**高估** ⇒ 响应/余量判断偏乐观 | 按实际构型与远端质量补算惯量，或对动态类结论加安全系数 |

★ **怎么用这一节**：
1. **方向已知且偏乐观**的（4 条）⇒ 制造方按对应项**加安全系数** ⇒ ⇒ 结论可继续用于下单。
2. **方向未知**的（1 条）⇒ ⇒ **不能靠系数兜** ⇒ ⇒ 二选一：**做实测**，或**在验收里加实测项**。
3. 标「不影响判据结论」的项 ⇒ 只影响**采购/使用参数**（如续航）⇒ 按保守值选型。

★ **本节不改变任何判据结论本身** —— 它改变的是「结论**能不能被无条件引用**」：
**这一节写上，「成立」就是「在这些前提下成立」**；没写上，它就会被读成「无条件的成立」。

## 本级不可判的现象（记为未覆盖，不算通过）

- `assist_gain_ok`（需 L1）：助力增益=弹簧/电机力矩÷张力 ⇒ L1 可见
- `backlash_ok`（需 L1）：判据量 backlash_deg 是**集中参数**(成对回差),L1 即可判;但**制造级间隙链**(公差/装配)属 L4,当前不可判 ⇒ 已登记在 known_uncovered
- `cable_loss_ok`（需 L1）：摩擦损失=系数式(集中参数) ⇒ L1 可见
- `energy_ok`（需 L1）：能耗=各环节功率的集中累加 ⇒ L1 可见
- `tension_variation_ok`（需 L1）：张力波动=绳路长度差与摩擦的集中算式 ⇒ L1 可见
- `tip_force_ok`（需 L1）：指尖力=绳张力×几何半径 ⇒ L1 可见;但力链上的**接触成立**仍是假定
- backlash(齿侧间隙对回差的影响):L4 未建模(公差带仅覆盖配合件)
- gear_contact/pad_contact 的真实接触力学:L3 未建模
- backlash_ok(backlash_deg 集中参数)在 **L4 制造间隙链**下不可判:公差/装配叠加未建模 ⇒ 结论只覆盖'模型给定的回差参数'
- arm_bend_loss_run(绳路弯曲摩擦)与 motor_run 的**动态/热**耦合未建模:系数为静态标定
- 历史发现 · 已闭合（2026-12-10：派生链补 `made_source` 算子后，网格 bbox 与成员声明尺寸逐轴相等） ⇒ P-made-assist-plate: 件 made-assist-plate(助力模块安装板)⇒ **已补仿真:新增独立成员 plate_assist**(几何 34×118×3 mm 取自 media/dxf/assist-plate.dxf 外廓 rrect(-17,0,17,118);质量 30.71 g = 净切割面积 3791.9 mm² × 3 mm × ρ2700 kg/m³(apps/telehand/tools/gen_cad.py DESIGN.alu_density))⇒ 该件不再「运行期不建模」;★ 证据边界:本件 catalog `file` 指向 **.dxf**(非 STL)⇒ tools/validate/check_part_ownership.py 的 part_bounds_from_catalog() 按二进制 STL 解析该文本 ⇒ 兜底几何比较对本件**不可评**(报「装不进」是工具侧限制)⇒ 几何改由 DXF 外廓(ezdxf 解析)核对
- 历史发现 · 已闭合（2026-12-10：派生链补 `made_source` 算子后，网格 bbox 与成员声明尺寸逐轴相等） ⇒ P-made-master-backplate: 件 made-master-backplate(穿戴端掌板铝背板)⇒ **已补仿真:新增独立成员 plate_master_back**(几何 132×92×3 mm 取自 media/dxf/master-backplate.dxf 外廓 rrect(-52,-14,80,78);质量 91.00 g = 净切割面积 11234.7 mm² × 3 mm × ρ2700)⇒ 与打印掌板 made-master-palm-plate **叠合**(gen_cad.py dxf_master_backplate 注释)⇒ 是独立件而非掌板的一部分 ⇒ 独立成员;★ 同上:DXF 件的兜底几何比较不可评(工具按二进制 STL 解析 .dxf)
- P-made-master-palm-plate: 件 made-master-palm-plate(穿戴端掌板(平板 + 走线槽 + 腕带座))⇒ **已补仿真:新增独立成员 plate_master_palm**(几何 132×104×10 mm 取自 media/stl/master-palm-plate.stl 包围盒;质量 48.54 g 取自 catalog volume_mm3=44123.5 ⇒ ρ1.10 g/cm³=1100 kg/m³)⇒ **该件的几何比较由机检真跑过**(装得进 ⇒ 无差异)
- 历史发现 · 已闭合（2026-12-10：派生链补 `made_source` 算子后，网格 bbox 与成员声明尺寸逐轴相等） ⇒ P-made-motor-plate: 件 made-motor-plate(远端电机安装板)⇒ **已补仿真:新增独立成员 plate_motor**(几何 92×34×3 mm 取自 media/dxf/motor-plate.dxf 外廓 rrect(-W/2,0,W/2,34)、W=motor_box_w=92;质量 6.53 g = 净切割面积 805.6 mm² × 3 mm × ρ2700)⇒ ★ 附登记发现:DXF 内 5 个 Ø23 电机法兰孔的 X(-22/0/22/44/66)**超出板外廓** X(-46..46)⇒ 生成器与板外形不自洽(catalog 未改,登记为发现);★ DXF 件的兜底几何比较不可评(工具侧限制)
- 历史发现 · 已闭合（2026-12-10：派生链补 `made_source` 算子后，网格 bbox 与成员声明尺寸逐轴相等） ⇒ P-made-remote-backplate: 件 made-remote-backplate(远端掌板铝背板)⇒ **已补仿真:新增独立成员 plate_remote_back**(几何 108×66×3 mm 取自 media/dxf/remote-backplate.dxf 外廓 rrect(-34,-10,74,56);质量 56.40 g = 净切割面积 6963.0 mm² × 3 mm × ρ2700)⇒ 与打印掌板 made-remote-palm-plate 叠合 ⇒ 独立件 ⇒ 独立成员;★ DXF 件的兜底几何比较不可评(工具侧限制)
- P-made-remote-palm-plate: 件 made-remote-palm-plate(远端掌板)⇒ **已补仿真:新增独立成员 plate_remote_palm**(几何 109×108×10 mm 取自 media/stl/remote-palm-plate.stl 包围盒;质量 58.57 g 取自 catalog volume_mm3=53241.9 ⇒ ρ1100 kg/m³)⇒ 该件的几何比较由机检真跑过(装得进 ⇒ 无差异)
- P-made-tension-sensor-mount: 件 made-tension-sensor-mount(拉力传感器座(弹簧片 + 霍尔))⇒ **已补仿真:并入父件 arm_tensioner_1 的子特征**(判定器 R5+R6:几何包含证据=件包围盒装得进该成员,余量 0.022 m)⇒ 该件在仿真里由父件承载 ⇒ 不再是「运行期不建模」
- 历史发现 · 已闭合（2026-12-10：派生链补 `made_source` 算子后，网格 bbox 与成员声明尺寸逐轴相等） ⇒ P-made-wrist-bracket: 件 made-wrist-bracket(腕带铝支架)⇒ **已补仿真:新增独立成员 bracket_wrist**(几何 70×32×3 mm 取自 media/dxf/wrist-bracket.dxf 外廓 rrect(-30,-16,40,16);质量 17.23 g = 净切割面积 2127.1 mm² × 3 mm × ρ2700)⇒ ★ DXF 件的兜底几何比较不可评(工具侧限制)
- P-made-remote-coupler-a-index: 件 made-remote-coupler-a-index 与 made-remote-coupler-b-index 共用运行期成员 remote_link_index ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-b-index: 件 made-remote-coupler-b-index 与 made-remote-coupler-a-index 共用运行期成员 remote_link_index ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-a-middle: 件 made-remote-coupler-a-middle 与 made-remote-coupler-b-middle 共用运行期成员 remote_link_middle ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-b-middle: 件 made-remote-coupler-b-middle 与 made-remote-coupler-a-middle 共用运行期成员 remote_link_middle ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-a-pinky: 件 made-remote-coupler-a-pinky 与 made-remote-coupler-b-pinky 共用运行期成员 remote_link_pinky ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-b-pinky: 件 made-remote-coupler-b-pinky 与 made-remote-coupler-a-pinky 共用运行期成员 remote_link_pinky ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-a-ring: 件 made-remote-coupler-a-ring 与 made-remote-coupler-b-ring 共用运行期成员 remote_link_ring ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-b-ring: 件 made-remote-coupler-b-ring 与 made-remote-coupler-a-ring 共用运行期成员 remote_link_ring ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-a-thumb: 件 made-remote-coupler-a-thumb 与 made-remote-coupler-b-thumb 共用运行期成员 remote_link_thumb ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-remote-coupler-b-thumb: 件 made-remote-coupler-b-thumb 与 made-remote-coupler-a-thumb 共用运行期成员 remote_link_thumb ⇒ 运行期**不区分**这些件 ⇒ 差异未建模
- P-made-shaft-tower-index: 件 made-shaft-tower-index(STL 真源)装不进成员 master_shaft_index ⇒ 轴 y: 件跨度 0.0453327 m > 成员 0.034 m ⇒ **两套真源的差异**(catalog 实物 vs 运行期声明尺寸) ⇒ 登记为发现
- P-made-shaft-tower-middle: 件 made-shaft-tower-middle(STL 真源)装不进成员 master_shaft_middle ⇒ 轴 y: 件跨度 0.0453327 m > 成员 0.034 m ⇒ **两套真源的差异**(catalog 实物 vs 运行期声明尺寸) ⇒ 登记为发现
- P-made-shaft-tower-pinky: 件 made-shaft-tower-pinky(STL 真源)装不进成员 master_shaft_pinky ⇒ 轴 y: 件跨度 0.0453327 m > 成员 0.034 m ⇒ **两套真源的差异**(catalog 实物 vs 运行期声明尺寸) ⇒ 登记为发现
- P-made-shaft-tower-ring: 件 made-shaft-tower-ring(STL 真源)装不进成员 master_shaft_ring ⇒ 轴 y: 件跨度 0.0453327 m > 成员 0.034 m ⇒ **两套真源的差异**(catalog 实物 vs 运行期声明尺寸) ⇒ 登记为发现
- P-made-shaft-tower-thumb: 件 made-shaft-tower-thumb(STL 真源)装不进成员 master_shaft_thumb ⇒ 轴 y: 件跨度 0.0453327 m > 成员 0.034 m ⇒ **两套真源的差异**(catalog 实物 vs 运行期声明尺寸) ⇒ 登记为发现
- 本 app 的**基线工况**(A-baseline.assist_gain_ok)在内核 20 步内 **418 个声明量逐帧全不变** ⇒ 内核侧**无逐帧时间演化**(每步同一组量)⇒ ⇒ 动态 CAD 的几何与状态都是**静态**的 ⇒ 这是口径不是缺陷 ⇒ 与 lab(状态动)/laser(几何动)不同
- 臂管段质量口径:2026-12-27 起由**规范几何算**(外购目录 alu-tube-6061-od25x2 的 ∅25×壁2 × 长180 mm × ρ2700 ⇒ 0.070233 kg)⇒ 替代原手填 0.095 kg ⇒ 详见 docs/design/geometry-to-mass-inertia.md
- 导出网格是**实心代理**(Ø25×180 实心柱 ⇒ 网格真值 0.238182 kg,体积是物理件的 3.397 倍)⇒ 网格真值**不可当质量用** ⇒ 门禁「质量对照」对 arm_seg_1..5 报差异 239.13% 属**口径差**、非手填错 ⇒ 网格口径改空心管**待拍板**
- 万向节等效惯量按**直链全展开 = 上界**算(远端段 Σ(m·d²+I_cm))⇒ 弯曲构型下更小 ⇒ 属性运行期只读 ⇒ 表达不了构型相关惯量 ⇒ 结论**偏乐观**(高估响应快慢的余量)
- 远端手部/掌板/被抓物(0.5 kg)的质量**未折合**进关节等效惯量 ⇒ 关节惯量**偏小** ⇒ 结论**偏乐观**
- 重量对动力学的影响(自重下垂/放下/穿戴保持)**不可判**:内核无重力/自由落体/静置/自持原语 ⇒ 质量·惯量已备好输入,但**重力本身缺** ⇒ 需另立 ADR 加原语
- 外购目录 alu-tube-6061-od25x2 的 mass_g_m=160 g/m 与声明壁厚 2 mm **自相矛盾**(160 g/m 等价壁厚 0.78 mm;2 mm ⇒ 390.2 g/m)⇒ 本仿真**以尺寸为准** ⇒ 目录质量字段**待厂商复核**

## 还没定的

- 见 `apps/telehand/manufacturing/gaps.md`（逐条在册）

## 复核命令

```bash
bash tools/check_all.sh                       # 全链机检
python3 tools/package/order_readiness.py      # 逐件就绪度
python3 tools/package/preorder_audit.py       # 下单前审计
python3 tools/validate/fidelity_guard.py      # 粒度覆盖守卫
```
