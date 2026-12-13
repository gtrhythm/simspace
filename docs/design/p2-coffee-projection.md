# P2-coffee · 咖啡机拨动器投影化落地记录(F_render + F_cad)

> **状态**:现行(2026-11-27 · task-6 · 承接人 p2-coffee)。**不是真源**:
> 需求在 [goal-orchestration.md](./goal-orchestration.md) §2/§3,绑定口径在
> [visual-binding-spec.md](./visual-binding-spec.md) §2;本文只记"怎么落的、边界在哪"。

## 1 · 一句话

给 `apps/coffee-switch-actuator`(咖啡机拨杆开关蓝牙执行器)补齐**视觉绑定**与
**CAD 投影**:空间定义的几何属性(带量纲带出处)是唯一尺寸真源 ⇒ 映射表把装配件挂上去、
renderkit 出帧;F_cad 从同一批 `geom_*` 属性只读投影制造级几何报告(尺寸表 + 包围盒,
带 canonical 出处)。**两条投影链互不回写,判定链不经过任何一条。**

## 2 · 交付物与验收

| # | 交付 | 路径 | 验收(机检) |
|---|---|---|---|
| ① | F_render 映射表 | `apps/coffee-switch-actuator/catalog/visual-map.json` | `visual_audit` **14/14 PASS**;`cprime_raster` 出帧 1600×1200(20 件),两遍渲染**逐字节相同** |
| ② | F_cad(Rust) | `apps/coffee-switch-actuator/tools/cs-cad-projection/`(自带 Cargo.toml;仅 std + `simspace-kernel` 路径依赖,零第三方) | `--selftest` 负向测试全过;`--check-only` 全绿;报告带 `definition_canonical_sha256`(canonical.rs 同口径,重算逐字节一致) |
| ③ | CAD 报告 | `artifacts/coffee-switch-actuator/cad-report.json` + `sizes.csv` | 两次投影报告逐字节相同(无墙钟);出处哈希 `25d7389a…36820a`(64 hex) |
| ④ | 渲染帧 | `artifacts/coffee-switch-actuator/render/`(manifest + raw RGB/掩码)+ `preview-frame_00000.png` | deterministic · evidence 轨;机检两遍逐字节一致 |
| ⑤ | 机检脚本 | `apps/coffee-switch-actuator/tools/p2-check.sh` | **11 步全绿**(构建/负测/机检/投影/复现/审计/悬浮度对账/出帧/复现/只读佐证/selfcheck 395/395;P4b 起含 6b 悬浮度对账) |

复核命令(编排稿三件套之一):

```bash
bash apps/coffee-switch-actuator/tools/p2-check.sh        # 10 步全绿
python3 docs/design/selfcheck.py                          # 395/395(脚本 step 10 亦跑)
```

## 3 · 空间定义的增量(几何属性进场,SP-41 · spec §2.1)

`tools/build_space.py`(参数真源)给六个成员补了只读几何属性,重新生成
`space/cs-actuator.json` —— **逐键比对纯增量**(0 改 / 0 删 / 新增全部落在成员 attrs):

| 成员 | geom_size_x/y/z (m) | 数值来历(geom_note 节选) |
|---|---|---|
| drive | 0.030 / 0.313 / 0.050 | 导轨 MGN12H 235+20(D15/D16)· 滑架 40 · 电机 Pololu 37D(§4.2) |
| machine | 0.300 × 3 | 纵深 300(D1);宽度/高度 300 为**占位待实测**(D2) |
| bracket | 0.070 / 0.200 / 0.0875 | 夹持脊 X0..45/Y100..300 · 立柱顶 67.5(§3.3)· 电机板 Z40..90(§4.2) |
| camera(**新增成员**) | 0.040 / 0.030 / 0.020 | 本体估算;**只带渲染向参数**(resolution/pixel/focal/work_distance,spec §2.2) |
| ble | 0.018 / 0.036 / 0.003 | ESP32-C3-MINI 载板占位(catalog/parts-electronics.json) |
| power | 0.055 / 0.045 / 0.030 | 9 V 适配器外壳占位(外接件) |

* 全部 `geom_*` 的 `source` 统一为 `coffee-switch-actuator.cs-v1@2.0`(框架硬约束
  `SOURCE_MISMATCH`:同名量来源必须全局一致),逐数值真实来历写进 `geom_note`。
* **camera 是新增成员**(SP-43 · Q4:相机立成成员):渲染向参数住在相机成员上;
  本空间 cs-v1 没有物理函数读相机量 ⇒ 无物理向参数复制问题(§2.2 的硬规则天然成立)。
* **判定不变佐证**:cs-v1 行为库未进内核(README §2:计算走外部算式 `tools/budget.py`)
  ⇒ 该空间不存在内核判定记录;几何属性与 camera 成员都不是任何函数读集成员 ⇒
  判定链结构上不经过本轮任何改动。

## 4 · F_render 口径(visual-map.json)

* **五类 role**:machine 三件 = `target`(被作用对象);bracket 七件 = `structure`;
  drive 的导轨/滑架/横杆/压指/电机/带轮/带 = `motion`;camera_body = `sensing`;
  decorative **0 条**(没有不参与物理却要画的东西)。
* **members 段**:六成员全 `own_part=false`(camera 除外,`own_part=true` + 唯一一条
  `kind:"own"`),本体一律由装配件拼出 ⇒ 无"整块 + 拼装"几何重叠。
* **dynamics 段**(SP-53):`rail_carriage` / `cross_bar` / `finger` 由
  `carriage_pos@pair:drive_machine` 驱动,沿世界 −Y(`scale:-1`,行程 ±15 mm = D14 总 30);
  其余件按静态几何画(它们不随状态平移)。
* **光源**(SP-56,视觉层):key(带阴影)+ fill(不投影),与 laser 同 schema;
  出帧需 `--shadow on`(evidence 轨缺省不渲第二遍几何,p2-check 已统一口径)。
* 坐标系 = 布局稿坐标系(X 左→右,Y 前→后,Z 顶面向上),成员 pose 全在原点 ⇒
  装配件位置全靠 offset 表达;尺寸来源分两档标注:
  `coffee-switch-actuator.layout`(布局稿/gen_cad PARTS)与 `coffee-switch-actuator.parts`(catalog/parts-*)。

## 4.5 · 布局口径(P4b 修订 · task-14 · 2026-11-28)

P4 装配预览暴露布局不自洽:装配视图里 machine 盒悬在 z∈[-450,-150]、bracket/drive 围绕
z≈0–90 设计 ⇒ 悬空 100–190 mm、camera 飞在 [450,-350,450]。**根因(真源侧,非投影缺陷)**:

1. 六成员 space pose 全 [0,0,0],成员级布局全靠 visual-map offsets 表达;
2. **两套消费端 offset 语义不同**:renderkit 按"逐件 anchor"画,而 mesh-export F_assembly
   的成员位姿 = 该成员**文件序第一条 part 的 offset**(按中心解释,米→mm;`anchor:base`
   的半高回填是死代码)——首轮 offsets 是逐件按 base 语义写的 ⇒ 装配侧整体错位。

**修法(只动真源与 catalog,不改 renderkit/kernel/mesh-export)**:

* **全表统一 anchor=center**,offset 一律是件中心;datum = 布局稿坐标系(z=0 机器顶面);
* **每成员文件序第一条 part 的 offset = 成员 geom 包络中心**(与 mesh-export 同口径):
  machine/ble/power/camera 的第一条就是本体件(本身即包络);drive/bracket 的包络是
  多件拼装、没有单个真实零件落在包络中心 ⇒ 各加一条 **1 mm³ 布局锚**
  (`a_bracket_layout` / `a_drive_layout`,kind=assembly,非真实零件、note 显式声明):
  装配侧靠它把成员包络放正;渲染侧 part_id 字典序最先 ⇒ 最先画 ⇒ 被后续真实件深度
  覆盖,不产生可见像素(残留进未覆盖槽,实测 0 px)。
* **camera 归位**(收 G-3 的一部分):装在悬臂前端顶面(arm 顶 87.5 / 前端 Y-20),
  工作距离 0.45→0.11 m(成员渲染向属性,同步改 build_space.py);
* **power 归位**(收 G-3):适配器坐在机器顶面右后区(X122.5..177.5 / Y227.5..272.5 /
  Z0..30),不再放在"机身外 z=-0.30 的虚空";
* **基准位对准工作点**:滑架/横杆/压指的谷底基准位从导轨几何中心(Y97.5)修正到开关
  波形面中心(Y25,离前缘 D3)——carriage_pos=0 时压指必须对准开关,原写法物理上蹭不到;
* **bracket 包络修正**(G-5 同族):geom_size_y 0.200→**0.320**、geom_size_z 0.0875→
  **0.090** —— 悬臂前伸(Y-20..215)与电机板顶(Z90)此前没进包络,真源几何自述错误;
* **悬浮度对账进机检**(p2-check step 6b,与 mesh-export 同口径读表):
  `fits`(face-contact:z 间隙 == gap_mm ± tol)+ `mounts`(装入/贴合锚定:成员包络盒距
  ≤ max_gap_mm,face-contact 类另验 contact_gap_mm)+ `free_standing`(基准件声明)——
  六成员必须全部有布局归属,任何悬空即 FAIL。当前声明:bracket/machine 贴合间隙 0、
  power/machine 贴合间隙 0(fits,xy 真包含)、drive/bracket、ble/bracket、camera/bracket
  锚定盒距 0、machine free_standing。bracket 的 xy 包含有意不走 fits:悬臂越前缘 20 mm
  (D16)是**设计性外挑**,不是悬浮。

**装配实测(assembly.obj 成员包络,P4b 后)**:

| 成员 | z (mm) | 说明 |
|---|---|---|
| machine | [-300, 0] | 顶面 = 世界 z=0 |
| bracket | [0, 90] | 底面贴合 machine 顶面(间隙 0) |
| drive | [40, 90] | 坐在悬臂/电机板区间 |
| camera | [87.5, 107.5] | 装在悬臂前端顶面 |
| ble | [45, 48] | 电路仓顶面 |
| power | [0, 30] | 坐在机器顶面 |

**判定链不受影响的实证**:改动前后各跑一次 `tools/budget.py`(该空间唯一的判定产出
路径;cs-v1 未进内核),`run/out/results.json` **逐字节相同**
(sha256 `c5116c48…a9f8e` 前后一致);space 属性改动只有 bracket 包络与 camera
work_distance 两处只读渲染/几何属性,无任何函数读它们。



## 4.6 · 挂接树布局(P5 修订 · task-16 · 2026-11-28)

成员级布局从"map 借道文件序"改写为**挂接树声明**(f-assembly-spec §8,引擎 task-15):
space 成员属性 `geometry.placement={parent, frame, offset(米)}`,求值
`placement(x) = placement(parent) ∘ Rigid[frame,offset]`;根 = 唯一非树成员(绝对位,
世界位取本表第一条 part 的包络中心)。逐边声明(offset 由 P4b 绝对位反推,父包络中心 →
子包络中心):

| child | parent | frame | offset (m) | 边间隙 |
|---|---|---|---|---|
| bracket | machine | `flush+z:0` | [-0.115,-0.010,0.195] | \|195\|−45−150 = **0**(底面贴顶面) |
| power | machine | `flush+z:0` | [0, 0.100, 0.165] | \|165\|−15−150 = **0**(坐在顶面) |
| drive | bracket | `mount` | [-0.005,-0.0035,0.020] | 包络交叠,盒距 0(滑架导轨关系) |
| camera | bracket | `mount` | [-0.005,-0.175,0.0525] | 贴悬臂前端,盒距 0 |
| ble | machine | `flush+z:45` | [-0.125,0.1225,0.1965] | **45 mm(如实声明)**:载板内嵌于 bracket 电路仓,到 machine 包络沿 z 间隙 45 —— 非贴合边,间隙如实写进 frame,不冒充贴合 |

* **G-8 退役**:1 mm³ 布局锚与"文件序第一条 part 当成员位姿"的借道形态随挂接树撤除
  (visual-map 回到纯逐件语义,20 件全真实);根 machine 的世界位仍取 machine_body 的
  offset(它本身就是包络中心,天然自洽)。
* **悬浮度对账改口径**(p2-check step 6b,与引擎 N8b/N8c 同口径):新增 step 6a 用
  mesh-export 重出 assembly.* + manifest;6b 读引擎输出的树行逐边复核 —— flush 边
  `|offset沿轴| − 子半 − 父半 == 声明值`(局部系)、mount 边世界包络盒距 == 0、
  解析中心 == 复合 world_center、根唯一、非根成员声明覆盖、N7 uncovered 空。
* **装配实测**(mesh-export 树求值,uncovered 空):world centers == P4b 绝对位逐毫米一致
  (machine [150,150,-150] · bracket [35,140,45] · drive [30,136.5,65] · camera
  [30,-35,97.5] · ble [25,272.5,46.5] · power [150,250,15] mm)。
* **判定链不变实证**:placement 属性进场前后各跑 budget.py,results.json 逐字节相同
  (sha256 `c5116c48…a9f8e`)。



* **声明读集**(纪律 2,报告里逐字写):每成员 `geom_shape · geom_size_x/y/z · geom_note`
  —— **物理向参数一概不读**(stroke / spring_k / detent_force … 不进报告)。
* **产出**:成员几何表(shape + 毫米尺寸 + note + 出处)· 包围盒并集
  (各成员盒以 pose 为中心)· 机检项清单;`--check-only` 只算不写。
* **机检**:量纲必须 `"m"` 且 > 0;`geom_*` source 全局一致;geom_note 必须在;
  `--selftest` 内置 6 个负向案例(坏量纲/无量纲/负尺寸/出处不一致/缺 note + 好案例)。
* **出处**(纪律 3):`definition_canonical_sha256` 用
  `simspace_kernel::canonical::canonical_hash` 自算(与 kernel-rs/src/canonical.rs 同口径,
  G1 gcode_export.rs 同一血统;**不 import** 已废弃路线的 Python provenance)。
* **只读**(纪律 1):写侧只有 `--out`;p2-check step 9 以 Space mtime 不变作机检佐证。

## 6 · 诚实边界与缺口登记(ledger 同步)

| # | 缺口 / 边界 | 处置 |
|---|---|---|
| G-1 | **role 五类词汇表没有通信/电源件的位置**:ble/power 是物理成员(supply 对),但五类里无对应角色 | 暂标 `structure` 并在 note 里写明;不冒充 sensing/target,也不标 decorative(那会谎称"不进物理结论")。若后续出现更多电子件,建议词汇表扩一类(登记,不擅自扩) |
| G-2 | **压指的 Z 向抬起(park_lift 1.5 mm)与绕峰姿态是未覆盖槽**:dynamics 只支持单轴平移 | 渲染为竖直悬垂包络;事实写进 dynamics_note 与本文 |
| G-3 | **power_adapter 在自动取景下 0 可见像素** | **P4b 已收口(2026-11-28)**:归位到机器顶面右后区后,未覆盖清单只剩布局锚(声明非真实零件,0 px 预期)与 ble_board(在实体电路仓包络内,真实遮挡);"该帧不可观测"清单恢复到信息缺失最小化 |
| G-4 | **变体不改装配件几何**:11 个变体全是传动/指令/误差参数(mech、gear_ratio、cmd_target、misfit_*),无尺寸型变体 ⇒ 无 variants 段 | 传动形态差异(齿条/丝杠/曲柄画法)未覆盖:一律按基准档 belt 画;映射表 note 顶部已声明 |
| G-5 | **machine 宽度/高度是占位**(D2 待实测) | 仍占位(待实测,物理不受影响);P4b 顺带修掉了同族的 **bracket 包络低估**(y 0.200→0.320、z 0.0875→0.090,见 §4.5)——真源几何自述与装配体一致已由悬浮度对账守着 |
| G-6 | **camera 为本轮新增成员** | 纯增量(逐键比对 0 改 0 删);无函数读它 ⇒ 判定不受影响;与 SP-43/Q4 同口径 |
| G-7 | **STL/CSG 资产未接**:本表用程序化盒/棱柱近似,`media/stl` 的真几何资产(有 CSG 重合面,README 已警告)没有进 mesh 路径 | 资产清洗是独立一轮;盒近似是**已声明近似**,掩码反查链不受影响 |
| G-8 | ~~成员级布局借道 parts 文件序~~ **已退役(P5 · task-16)**:挂接树 `geometry.placement` 进 space 后,布局锚与"文件序第一条 part 当成员位姿"的借道形态撤除;mesh-export 的成员级布局从此有正牌声明段(spec §8),p2-check step 6b 改逐边贴合对账(见 §4.6) |

## 7 · 记账

* **不改 renderkit/kernel**:renderkit 与内核本轮零改动(机检以既有二进制跑);
  编译产物按工作区约定落 `kernel-rs/target/release/`(`.cargo/config.toml` 的 target-dir 固定)。
* **F_cad 语言变更**:任务原始描述为 Python + import provenance.py;Lead 于 2026-11-27
  改口为 **Rust + canonical_hash 路径依赖**(provenance.py 将废弃)——按新口径交付,
  本文即权威记录。
* **visual_audit 判据⑨(几何 vs 物理行程)**:PASS —— `stroke@member:drive`(0.030 m)
  与几何包络自洽;逐件行程/高度栈与布局稿 D11/D12/D14/D15/D16 一一对应(§4)。
