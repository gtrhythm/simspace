# 目标达成台账 · 第二册（粒度局部化 · 帧交接面与压缩 · 动态 CAD）

> 这份台账把**下一个目标**拆成可核对的条目：每条都指向**可运行的证据**（文件 / 命令 / 机检），而不是自我评价。
> 台账本身也要被机检核对（引用的脚本必须存在）⇒ 由 `tools/check_goal_ledger.sh` 守住。
>
> **口径**（沿用 `docs/design/goal-ledger.md`）：
> - **落地物** = 仓库里真实存在的文件 / 命令；
> - **守它的机检** = 会因为它被破坏而报红的检查；
> - **诚实缺口** = 还没做到、或只做到一半的（写在 §4，不藏）。
>
> **前册**：`docs/design/goal-ledger.md`（2026-11-22 的目标：物理与渲染分离 + FHC-1 帧交接契约 + 材质 DSL + 证据轨渲染 + 后端可换）。
> 前册已完成；本册接续。

---

## 0. 目标（原文口径 · 用户原话）

> 「我觉得这些内容，以及刚才说的那个**压缩**，都要放到接下来要做的目标里面，另外，**动态 cad 也是一个目标**，毕竟视频和图片都是不够的，静态 cad 也不太行。」

> 「每一个上层环节都应该有『**该层是最低的一层，该层以下不仿真**』……就是用这种直接暴露出每一个模型的**信赖基座**的模式来做。」

> 「这个等级应该是这种 L12345 吗，还是说对于**每一个零件，或者每一组关系**，或者对于更细粒度的一些设计，分别起效，比如有的可能只有一层，有的可能有十层。」

⇒ 本册三条线：**① 粒度局部化（信赖基座下沉）② 帧交接面与压缩 ③ 动态 CAD**。

---

## 1. 三条目标 ⇒ 落地物 ⇒ 守它的机检

### ① 粒度局部化：把「信赖基座」从 app 级下沉到成员 / 关系 / 函数级

| 环节 | 落地物（现状） | 本轮要做的 | 守它的机检 |
|---|---|---|---|
| 全局层表 | `apps/laser-engraver/catalog/fidelity.json` 的 `levels` 段（真源已写语义） | 去掉 `tools/validate/fidelity_guard.py` 里 `LEVEL_ORDER` 的硬编码 ⇒ **真源声明优先、工具只校验单调性** | `tools/check_goal_ledger.sh`（引用真实性） + 新的 G1′ 声明校验 |
| 成员级基座 | 同上 `members.<id>.{level,projection,coverage,assumes,invariants}` | 保留并**补齐**：每个成员必须声明 `assumes`（该成员的信赖基座） | G1 / G4（现有） |
| **关系级基座** | ✗ 无 | ✅ 已加：`relations`（pair 也有 `level`/`assumes`/`invariants`；啮合是**两个成员之间的关系**，不该挂在任一成员上）· **2026-12-04：telehand/coffee/lab 三台也补齐**（此前只有 laser 有 ⇒ 那三台的 G6 是**空跑**） | **G6**（已实现并验证有牙；负向测试已扩到 coffee） |
| **函数级基座** | ✗ 无（函数只有 `time_scope`） | ✅ 已加：`functions.<id>.base`（`level`/`assumes`/`not_modeled`）+ `scope_units` ⇒ 换实现即换级 · **2026-12-04：四台齐备**（每台 6–8 个函数，各带 `scope_units` ⇒ G9 整台下界对四台都真在跑） | **G6**（已实现并验证有牙；负向测试已扩到 coffee） |
| 覆盖表 | `tools/validate/fidelity_levels.py` 里的字面量表 | ✅ **已搬进真源**（`coverage_tables.gear-train-A`），工具只读；缺表即报错（不猜、不用默认值） | `tools/validate/fidelity_levels.py`（读不到真源 ⇒ 退出码 1） |
| 第 4 槽 `uncovered` | 手工登记（各台 `known_uncovered`） | **G7 基座直通 uncovered**：判据基座之下的现象必须显式登记（已实现） | **G7**（已实现） |
| 跨级结论一致 | ✗ 无 | ✅ **G8**：细级（L2 产物）检出的缺陷，其对应现象必须在粗级未覆盖清单里（已实现，负向测试已验） | **G8**（已实现） |
| 整台下界 | 手填 `model_level` | ✅ **G9**：判据触及的单元基座取最粗者；声明比机器推的更乐观 ⇒ 报红（已实现） | **G9**（已实现） |

★ **已落地的地基（不必重做）**：
- 逐成员粒度与基座：`apps/laser-engraver/catalog/fidelity.json`（`members` 段 + `coverage` + `known_uncovered`）
- 跨级不变量的**唯一实证样例**：`tools/validate/fidelity_levels.py`（4 齿轮 × 7 不变量 = 28 项，漂移 ≤1.4e-16）
- L2 才可见的真缺陷（根切 z=12<z_min 17.10、齿根圆 7.6mm<轴 ⌀8）：`artifacts/gear-design-A/gear-report.json`
- 粒度概念与三条契约：`docs/design/fidelity-levels-and-cross-level-invariants.md`

### ② 帧交接面与压缩：让仿真的帧变成可交换的产物

| 环节 | 落地物（现状） | 本轮要做的 | 守它的机检 |
|---|---|---|---|
| 形状规范 | `conformance/store-format.md`（L0 runtime wire / L1 canonical store / L2 training shard 三层） | 仿真的帧**按 L0/L1 形状落盘**（块自包含 + 全局索引 + schema 随文件走） | 新的帧交接面契约检查（C1–C9 扩展） |
| 现成的打包器 | `kernel-rs/src/bin/frame_pack.rs`（L0→L1）、`kernel-rs/src/bin/store_roundtrip.rs`（端到端 round-trip） | 复用来装**仿真帧**（不是渲染帧） | `tools/check_goal_ledger.sh` |
| 记录策略 | 空间 `settings.record_policy`（full / sampled / delta / key_events，四台现在全是 full） | **逐台定策略**（准静态台用 delta 或 sampled） | 帧体积上限门禁 |
| 关系表 | 帧行 `writer` 字段实测为 null | 帧带 **sidecar 关系表**（owner / 写者 / 依赖 / 量纲 / 是否时变）⇒ 帧自己讲得清运动关系 | sidecar 完备性检查 |
| 体积 | laser 带帧信封 751 MB（帧段 431 MB / 30,000 帧 ⇒ 14.7 KB/帧） | 目标 **≈1/10 量级**（列式/二进制 + 抽稀 ⇒ 单帧 ~1 KB、30,000 帧 ~30 MB） | 帧体积上限门禁 |
| 可逆性 | `conformance/store-checks.md` C1–C9 | 仿真帧也要过同一把尺子 | round-trip 机检 |

★ **关键事实（决定怎么做）**：渲染侧**已经有**这套分层与打包器，但服务的是图像帧；仿真的帧从未进过这套分层 ⇒ 缺口不是"造压缩"，而是"把仿真的帧接到已有的 L0/L1 形状上"。
★ **另一个关键事实**：L2 的压缩在 `kernel-rs/src/bin/frame_pack.rs` 里被明确排除（注释：不做 L2，压缩与重排不在本轮范围）⇒ 本册要把 L2 的 RLE/重排补上，或改用更省事的列式 + 二进制值。

### ③ 动态 CAD：让装配从"一张静态图"变成"随仿真走"

| 环节 | 落地物（现状） | 本轮要做的 | 守它的机检 |
|---|---|---|---|
| 位姿读 Run | 空间 `geometry.placement.read` + `geometry.placement.op`（telehand 已有；laser **0 个**） | laser 补绑定（三轴 `pos_target` → 装配位姿） | 新的 G10 |
| CAD 投影取帧 | `tools/mesh-export/src/main.rs`（`--envelope` + `--step k`，**只取一步**） | 支持**遍历全部快照** ⇒ 多姿态输出 | 门禁「CAD 末帧位姿 == 仿真末帧位姿」 |
| 输出形态 | 只有静态装配 STEP（`tools/validate/step_assembly.py`） | **多姿态 STEP / XCAF 动画文档 / GLB 关键帧**（XCAF 已用于上色：`tools/validate/xcaf_colorize.py` ⇒ 技术栈已具备） | 输出可被外部解析器验证（`tools/validate/validate_external.py`） |
| 帧交接契约 | 渲染侧已有 FHC-1（`tools/check_pose_handoff.sh` + `kernel-rs/src/bin/verify_pose.rs`） | **CAD 侧也要有交接契约**（STEP/XCAF 无现成位姿契约 ⇒ 自己定：单位 / 帧号单调 / 缺帧 / 末帧一致） | 新契约的抗性用例 |
| 真接触（L3） | 插槽已具备：`kernel-rs/src/contact.rs`（候选筛选 + 外部接触定义；`settings.contact` 是声明式的） | 以**声明式扩展**挂上去，`base` 声明为 L3 ⇒ 不改内核五件事边界 | 接触求值不变量（只读/幂等/返回集合） |

★ **现状的真相**：`apps/laser-engraver/space/le-engraver.json` 的 `geometry.placement.read` 绑定数 = **0**；而 telehand 的绑定有、但帧恒定 ⇒
**「有真帧的没接 CAD，接了 CAD 的没动态」** —— 这条不对称是本册第 ③ 条的起点。

---

## 2. 实施顺序与依赖

```
① 粒度局部化 ──┬─→ ② 帧交接面（sidecar 关系表要用①的基座/写者信息）
                └─→ ③ 动态 CAD（位姿读 Run；L3 的 base 声明依赖①的词汇）
② 帧交接面 ────→ ③ 动态 CAD（CAD 侧要消费帧交接面，而不是再读一遍 JSON 信封）
```

★ **先做 ② 的 sidecar 与 ① 的基座声明**，因为 ③ 的门禁（CAD 位姿 == 仿真位姿）需要两者都到位才有意义。

---

## 3. 本册明确**不做**的事（防止范围蔓延）

| 不做 | 理由 |
|---|---|
| 不做 AOT 编译器 / 不改内核五件事边界 | ADR-0040/0047 纪律；接触求解器作为扩展挂载即可 |
| 不把「层号」做成全局唯一真值 | 层号是**坐标系**；生效的是逐单元基座（已在 §1 写死口径） |
| 不把 L3 真接触做成"悄悄加进扩展" | handbook §6.3 已把冲击/互补接触列为**不支持**（有假 PASS 风险）⇒ 必须走"基座声明 + 覆盖登记" |
| 不为省体积牺牲帧的可复核性 | 帧要可逆、可随机访问 ⇒ 复用既有 L0/L1 形状而不是自定义格式 |
| 不动已交付的四台制造包与订单包 | 本册改的是**框架侧**；四台产物不动（改了就重投影一遍） |

---

## 4. 诚实缺口（还没做 / 只做了一半）

- **粒度局部化**：关系级(`relations`)与函数级(`functions`)基座**已加**(schema 2.0)；全局层表**已改为真源声明优先**(`levels` 顺序即层序,工具不再硬编码 `LEVEL_ORDER`)；齿轮链覆盖表**已搬进真源**；G6/G7/G8/G9 **已实现并各有负向测试**。· **2026-12-04：四台齐备**——telehand/coffee/lab 也升级到 schema 2.0 并补齐 `relations`/`functions`/`coverage_tables` ⇒ G6/G8/G9 对四台都真在跑（此前只有 laser 声明 ⇒ 那三台是**空跑**）；负向测试也扩到 coffee（破坏其函数基座 ⇒ G6 必须失败且命中**预期**那条错）。
  ★ **仍缺**：① 关系级/函数级基座**四台齐备**（2026-12-04 补齐 telehand/coffee/lab）⇒ 这一条**已闭合**；② G8 目前只对**齿轮链一个样例**成立(别的子模型没有两级产物)；③ G9 的约束力来自判据级 `scope_units` ⇒ **四台已补**（telehand 6 / coffee 8 / lab 6 / laser 2 条判据需求各带作用域单元）⇒ G9 对四台**真在跑**。
- ★★ **本轮查出的重大问题(已修，但值得单列)**：**laser 的空间定义在装载期失败**(`SOURCE_MISMATCH`：同一个量 `geom_shape`/`geom_size_*`/`geometry.mapping`/`geometry.placement`/`geom_note` 被声明了两个来源 —— 机器布局生成器与零件目录生成器各写一份)⇒ **12-02 之后落盘的激光产物全是旧状态下的过期证据**（12-01 早于空间改动、12-02 晚于但用的是旧内核 ⇒ 装载规则后来才收紧）⇒ **"激光判据全过"此前是基于过期产物的**。
  ⇒ 已修：真源里按**量名**统一出处（零件特有的量仍留零件出处）⇒ 空间**恢复可装载**；**重跑全部 20 个场景**（结论与旧产物数值一致 ⇒ 物理未变，只是出处声明修了）；并**新增 R9 门禁「运行产物可复现」**（重跑代表场景 ⇒ 与已落盘产物逐字段一致）⇒ 这类"证据过期"以后会被挡住。
  ★ **同一轮查出的另外两个真问题(已修)**：
  ① **两个齿轮变体放错了空间**：`apps/laser-engraver/variants/gear-train-A/gear-long-stroke.json`(覆盖 `geom_size_z@member:drum`)与 `apps/laser-engraver/variants/gear-train-A/gear-plan-b.json`(覆盖 `gear_module@member:…`)指向的是**齿轮子模型**的成员/量，不是 laser 空间里的 ⇒ 装载期预检(②)与导出链路(③a/⑦)全部 FAIL ⇒ 已移到 `apps/laser-engraver/variants/gear-train-A/`(子模型变体单独放，扫描不误吃)。
  ② **批量场景"一个失败吃掉其余证据"**：`run_batch` 少了容错 ⇒ 某个变体判据不成立(正常结果)就 `set -e` 中断**整批扫描**(后面的场景不再跑)⇒ 已修(失败照常打印、继续跑完)。
  ★ **诚实边界**：R9 目前覆盖 coffee / lab / laser 三台；**telehand 未纳入**(其 `apps/telehand/run/run.sh run` 需 ~8 分钟，代价过高)⇒ telehand 的产物可复现性**仍靠人工**，已登记。
- **跨级实证只有一个样例**：齿轮链 L1↔L2（28 项不变量、零漂移）；**L3/L4 无数据**；四台主设备**全是单级 L1**。
- **帧交接面**：✅ **已落地（2/3）** —— 新增 `tools/package/sim_frames.py`（把 Run 信封的 `probes.snapshots` 落成 **L1 形状**：列式帧体(量号+f64) + 定长全局索引 + **量字典随文件走** + sidecar 关系表(帧存储目录里的 sidecar.json)）与 `tools/validate/check_frame_store.py`（**F1 形状 / F2 体积 / F3 可逆 / F4 随机访问 / F5 sidecar**）。
  ⇒ **实测**：laser `small` 场景 30,000 帧 × 94 量 ⇒ 信封 787.6 MB ⇒ 存储 **34.7 MB（1/22.7）**，**单帧 14.7 KB ⇒ 1,156 B**；往返核对 2,820,000 个量**零不一致**。
  ✅ **信封瘦身已实现**（`sim_frames.py --strip`：只摘 `probes.snapshots`，判据/事件/出处**一字不动**）⇒ 实测 787.6 MB ⇒ 292.6 MB；★ **剩下的大头是事件流**(1.1M 条/step_begin…/execution_order 42 万条)⇒ 事件流还没有列式化/抽稀 ⇒ 下一步。
  ✅ **事件流已列式化（工具层，本轮）**：新增 `tools/package/sim_events.py`（**字典只写一次 + 定长 40 B/条 + schema 随文件走**，与帧存储同思路；额外的 payload 旁表兜住未知形态）+ `tools/validate/check_event_store.py`（**E1 形状/E2 体积/E3 可逆/E4 随机访问/E5 清单一致**）⇒ 实测 telehand **7.90×**、laser 存储 **47.2 MB**、往返核对**零不一致**；门禁项「事件存储 E1–E5」；文档 `docs/design/event-store.md`。
  ★ **仍缺**：① **事件 writer 下沉 Rust**（像帧存储那样进内核树；否则每次都要 Python 重扫 787 MB）② **事件流抽稀策略**（`record_policy` 目前只作用于帧存储）③ `events` 与 `execution_order` **合并成一张表**（二者同源）。
  ★ **仍缺**：① **帧还没有真正从信封里搬出去**——`kernel-rs/src/bin/laser_export.rs` 已加 `--probes`（可请求 `snapshots`）、`apps/laser-engraver/run/run.sh` 已接上，但**信封仍是带帧的大文件**（帧存储另存一份）⇒ 下一步要把信封瘦身（只留判据与出处，帧只存 L1 存储）；② 存储 writer 目前是 **Python 工具**（`tools/` 侧），**Rust 实现（进内核树、遵 ADR-0040）尚未做**；③ `record_policy` 的**逐台策略**还没落（现在策略作用于**存储**层：full/sampled/delta，仿真记录本身仍按空间声明）。
- **动态 CAD**：✅ **第一步已做** —— laser 空间补上 **5 个成员的位姿绑定**（`axis_x/y/z/a` 读 `pos_target@member:…` 作 `translate-x/y/z`、`rotate-z`；`head` 读 `tilt_x@member:head` 作 `rotate-x`；出处统一为 `laser-engraver.le-v1`）⇒ **CAD 位姿从此真的读自 Run**（此前 laser 的绑定数为 0 ⇒ 装配是死的）。
  ✅ **多姿态位姿表已做**：`tools/mesh-export/src/main.rs` 新增 `--poses N --pose-stride S --poses-out DIR` ⇒ 按抽样帧重算装配树的世界中心/累计角 ⇒ 每帧一份位姿表（每帧一个 pose_*.json，末帧必留）⇒ 实测 6 份位姿表，`head` 的累计角随帧从 8e-06 长到 2.778e-03 度 ⇒ **装配真的跟着仿真动了**。
  ✅ **门禁「CAD 位姿与仿真一致性」已做**：`tools/validate/check_frame_store.py` 之外新增 `tools/validate/check_cad_pose.py`（**P1 绑定存在 / P2 位姿确实随帧变 / P3 末帧一致 / P4 能力诚实**）⇒ 实测 P1/P2/P3 通过、P4 **显式报告** `translate-*` 尚未实现（见下）⇒ 门禁新增该项。
  ✅ **`translate-*` 已实现**（本轮）：`tools/mesh-export/src/main.rs` 的 `solve()` 现在区分 **rotate-\*（关节角，度）**与 **translate-\*（关节位移，米⇒毫米）** ⇒ 平移量先加到本级 offset、再随父链旋转带走 ⇒ 实测 laser 三轴**真的平移**（axis_x 160→340 mm、axis_y 250→440 mm、axis_z 100→102 mm）⇒ P3 已把平移纳入核对（比「末帧-首帧」差值，因为世界中心含布局偏移）。
  ✅ **多姿态 STEP 已生成**：新增 `tools/package/pose_step.py`（位姿表 ⇒ 逐位姿的装配树 ⇒ 逐份 STEP + 一份运动清单）⇒ 实测 3 份 STEP（42 MB/份），**哈希各不相同** ⇒ 各姿态的装配几何一致、位姿不同 ⇒ 可直接做运动研究。
  ✅ **GLB 关键帧动画已做**（"打开即播"的形态）：新增 `tools/package/pose_glb.py`（位姿表 + 成员网格 ⇒ **.glb 动画**：每成员一个节点，translation/rotation 两通道，LINEAR 插值）⇒ 实测 12 成员 / 5 关键帧 / 0.9 MB，**axis_x 的关键帧位置 0.16 m → 0.34 m**（真在动）⇒ **被仓内 `tools/import_gltf.py` 与 trimesh 双向读回通过**（32,556 顶点 / 10,852 三角）⇒ 门禁 **P5** 已加：GLB 末帧位姿 == 位姿表末帧 ⇒ **GLB ⇔ 位姿表 ⇔ 仿真帧 三方同源**。
  ✅ **多姿态 STEP / GLB 已进总闸**（本轮）：新增门禁项「**动态 CAD 产物 D1–D5**」⇒ `tools/validate/check_dynamic_cad.py`（多姿态 STEP 份数/头/体积/**内容互不相同** + GLB 头/长度/动画 channel/节点）⇒ 实测 4 份 STEP（哈希各不相同）+ GLB 24 个 channel / 12 节点 ⇒ 全绿。
  ★ **仍缺**：① **CAD 原生"运动研究"仍没有**（SolidWorks/Onshape 的运动研究要**配合(mate)+时间表**，而本仓的装配树只有 `parent/frame/offset` ⇒ **没有配合的表达** ⇒ 这条缺口是结构性的，不是脚本能补的）；② **XCAF 动画文档**未做（GLB 已是通用答案）；③ **CAD 侧交接契约**（STEP/XCAF 无现成位姿契约）未定义；④ 多姿态 STEP 每份 42 MB ⇒ 门禁里用**小规模抽样**(3 姿态)而不是全量。
- **真接触（L3）**：只有插槽与纪律，**没有求解器**；手册仍把 D-5 列为不支持。
  ✅ **但靶子已到位（本轮）**：标杆算例**凸轮组 M**（Ciulli 2019 / Kang 2023 / AmesWeb）**26/26 一致** ⇒ 其中**独立数值权威 3 行**（接触带宽 **66 µm** / 压力 **73 MPa** · τ_max 深度 **0.786b** · τ_max/σ_max=**0.304**）⇒ 这 26 行就是**内核侧回归集**：内核只要对上那 3 行 + 全部公式转写行即可判合格。
  ✅ **L3 的物理内核已落地（本轮）**：新增 `kernel-rs/src/hertz.rs`（Rust 线接触闭式：约化模量 / 相对半径(**外切**口径，`R₂=∞` ⇒ 平面) / 接触半宽 / 最大压力 / 接触面积(`A=2b·L`) / 体内主应力(与 AmesWeb 逐字同名) / 最大剪应力深度 + **5 条直接引用权威值的单元测试** ⇒ 权威值(66 µm/73 MPa · 0.786 b · 0.304)进了**内核的回归集**，`cargo test` 37/37 绿。
  ★ **仍缺**：① **挂到 `settings.contact` 与判据链**（⇒ 「齿面接触应力」在 L3 依然**不可见**）② **压力角 / 法向-切向力分解**（三个权威都不发布 ⇒ 需自己定义 + 用凸轮运动学权威单独打靶）③ 接触疲劳/寿命（本轮权威未涉及）。
- ★★ **本轮抓到的一个「假绿」（必须留档）**：标杆算例的两个门禁项一度被放进了**另一个项的 `bash -c '…'` 块里**⇒ 子 shell 里 `run` 这个函数**不存在** ⇒ 报 `run: command not found`，而那两行又在 `set -e` **之前**⇒ 块内继续跑完 ⇒ **该 Item 照样显示绿**，但**标杆对拍其实根本没在门禁里跑**。⇒ 已修（两个项提到顶层）并加了「日志里出现 `run: command not found` ⇒ 门禁红」的检查思路；★ **教训**：`bash -c` 块里**不允许**出现门禁项级别的 `run` 调用 —— 嵌套即失效，且失效是**静默**的。
- ★★ **本轮查到的第二个「假绿」（pre-existing 红）**：`conformance`（内核语义快照，144 个用例）**早就红了** —— 内核加了 `kernel_issued` 字段后**快照集没跟上** ⇒ 逐条比对 **0/144**；而 `tools/check_execution_flow.sh` 里写的是「失败就跳过」⇒ **没人看见**。⇒ 已修：① `kernel_issued` 是**含易变量**的签名 ⇒ 逐次运行都不同 ⇒ 列入 matcher 的易变量清单（语义一致性由**其余字段逐字段**保证）；② 快照集按现行内核**重新签发**（逐文件核过：**只多了 `$.kernel_issued` 一个字段 + 31 处 `wall_seconds` 抖动 ⇒ 内核语义零改动**）；③ 「失败就跳过」改成「**红就红**」⇒ 以后 conformance 红 ⇒ 门禁红 ⇒ **144/144 通过**。
- ★★ **第三个「假绿」：门禁跑的是**预编译二进制**，源码改了没人重建** —— 本轮 Rust 侧新增了 `le.hertz_contact@1.0`，但门禁里的 `mesh-export`/`simspace-kernel` 还是**前一天的产物** ⇒ **门禁验的是旧代码**。⇒ 已修：门禁最前面加一项「**重建 release 二进制**」(cargo build --release)⇒ 源码与二进制**不再能脱节**。
- **实物层**：本册全部在模型世界内；**真实打印/切割/装配后的实测仍然永久挂账**（本环境无设备）。
- ★★ **标杆对照（第三册台账之外，本轮新增）**：四个算例组 **齿轮 G / 丝杠 S / 曲柄 C / 凸轮 M** 全部落地，权威源分别是 **KHK(JIS B 1701-2)** · **THK(ISO 3408-3/JIS B 1192 口径)** · **Springer 开放论文三篇** · **MDPI 开放论文两篇 + AmesWeb** ⇒ 对拍行 **全过**（齿轮 31 + 丝杠 6 + 曲柄 12 + 凸轮 16），**机器级判定** 34 条里有 **10 条不成立**（丝杠）⇒ 全部**已登记**在 `apps/laser-engraver/catalog/fidelity.json` 的 `known_uncovered`。
  ⇒ 总闸 `tools/validate/benchmark_gate.py` 把行分成**对拍行**(公式错 ⇒ 红)与**判定行**(发现 ⇒ 必须已登记 ⇒ 未登记即红)；`tools/validate/benchmark_doc.py --check` 保证文档的表**永远等于脚本输出**（不许手抄漂移）。
  ★ **本轮查出的机器级结论（会影响下单）**：① **这台机是 C5/C7 级不是 C3 级**（Z 轴连 C5 都差 2 µm）② 反向间隙 50 µm **只够 G3**（过不了 G2/G1/G0）⇒ 落点换向回差 ±50 µm（20 步）③ **模型 50 µm vs 目录 20 µm 两个真源矛盾**（已做 P7 对账机检 `tools/validate/check_source_agreement.py`）④ 换向回差是最大单项误差源 ⑤ 目录 SFU1605 的 1000 mm 规格**造不出**。
  ★ **仍缺**：① 教材式"全输入+全输出"的凸轮/丝杠算例在本沙箱不可达（检索轨迹逐条留档在 `docs/design/benchmarks/*.md`）⇒ 凸轮组只有 3 行是**独立**数值权威，其余是**公式转写复核**；② ISO 3408-3 只核到**厂商转述**（iso.org 403 ⇒ 未核标准原文）且本机现役是 **T8×4 梯形丝杠**（标准不管它）⇒ 等级表只作**量级标尺**、不是合同指标；③ **公差累积只做到 tools 层**（链拓扑/力臂/公式出处缺）⇒ 判据链里仍算 L4 未建模。

---

## 5. 续跑入口

- 本册台账自检：`tools/check_goal_ledger.sh`
- 总闸门：`tools/check_all.sh`（**33 项**；含粒度覆盖守卫 **G1–G9**、帧交接面 F1–F5、**事件存储 E1–E5**、CAD 位姿 P1–P4、**动态 CAD 产物 D1–D5**、**标杆算例总闸 + 文档一致性**、**公差累积 stack-up**、**真源一致性 P7**、**门禁脚本自检 G1–G2**、**重建 release 二进制**、**定义一致性 definition_check**、**L3 接触交叉核对 E3x**）
- 文档一致性：`python3 docs/design/selfcheck.py`
- **标杆算例总闸**：`python3 tools/validate/benchmark_gate.py`（对拍行 vs 判定行；发现必须已登记）
- **标杆文档同步**：`python3 tools/validate/benchmark_doc.py [--check]`
- **公差累积**：`python3 tools/validate/tolerance_stackup.py`
- **事件存储（列式）**：`python3 tools/package/sim_events.py --envelope <run 信封.json> --out <目录> [--strip]` + 机检 `python3 tools/validate/check_event_store.py --store <目录> --envelope <信封>`
- **真源一致性对账(P7)**：`python3 tools/validate/check_source_agreement.py`
- 当前状态与待办：`docs/design/delivery/current-state.md`

---

## 附录 A · 接触与啮合的三层对照（谁负责什么、判据落点、L3 要补什么）

★ **为什么要有这张表**：CAD 的"接触/啮合"与我们的"啮合"是**不同层次**的东西，
  混着说会得出错误的路线判断（"CAD 会算齿轮，所以我们不用算" / "CAD 不算接触，所以我们也不必"）。

| 层 | 问题 | CAD 的做法（原理） | 本仓的做法（原理） | 谁是权威 |
|---|---|---|---|---|
| **几何层** | 会不会撞/装不装得上 | 三角化后**网格相交**（Möller–Trumbore/SAT）或 **GJK/EPA** 求最小距离与穿透深度；粗筛用 AABB/OBB + BVH 剪枝；**判定依赖容差** | `kernel-rs/src/contact.rs` **两段式**：① 候选筛选（**已声明的对** + 包围球相交，**O(N log N + D)**、**无 O(N²)**）② **外部接触定义**做精确求值（`settings.contact` 声明式挂载） | 都是几何算法；差别在**我们的接触模型是声明式的** |
| **运动学层** | 这样动对不对/传动比多少 | **装配约束求解**：位置方程组 Φ(q)=0（Newton/最小二乘）+ DOF 分析；**齿轮配合 = 角度比约束 θ₂=i·θ₁**（⇒ 可以拿两个圆柱配"齿轮配合"照样解出来 ⇒ **配合 ≠ 啮合**） | **不做闭链求解**；误差分解六项（回差/螺距/热/柔度/倾斜/丢步）⇒ 判据 `drift_bounded` 读 `err_abs`；**"装配能不能动"由 CAD 负责，"动了准不准"由我们负责** | CAD 管装得上；我们管用得准 |
| **几何真值层** | 这个齿轮**能不能真啮合、能不能造出来** | 装配求解器**一项都不做**；Toolbox 的 Gear Analysis 是**独立模块**，且输入仍是用户自建的齿廓 | **L2 真渐开线 + 五项判定**：① 根切 `z < z_min = 2h*/sin²α`（20° 无变位 ⇒ **17.1**）② 变位救回与代价（齿顶变尖/齿根变薄/侧隙变化）③ 重合度 ε（<1 ⇒ 连续传动中断）④ 齿顶干涉 ⑤ **齿根圆 vs 轴径**（d_f < d_shaft ⇒ 制造不可能）⇒ **已真抓出 D1 根切 z=12<17.10、D2 齿根圆 7.600<轴⌀8.0** | **我们赢在这里**：D1/D2 是 CAD 装配求解器**永远抓不到**的（它只看几何是否相交） |
| **力学层** | 压多大/磨多快/会不会失效 | **不做**（甩给 FEA/Adams/Romax） | **L3 插槽已备**（`settings.contact` + base 声明为 L3）⇒ 目标：沿啮合线扫掠 + Hertz 线接触近似 ⇒ 法向力 → 能量密度 → 刻深/切缝 ⇒ 反过来影响进给与判据 | **两边都没有** ⇒ 数据依赖（μ(T)/粗糙度/S-N）⇒ **数据缺 ⇒ 显式记"未覆盖"，不许用文献典型值冒充** |

★ **L3 要补什么（最小可行版）**：① 齿面接触对（由 L2 点列 + 啮合线求得）② 沿接触线扫掠出接触点与法向力（**不用新几何**）③ 滑动率 ⇒ 效率/发热 ④ 挂到 `settings.contact`（`impl:{id,version}`）⇒ **内核五件事边界不动**。
★ **数据缺口怎么管**：接触/磨损的标定数据（油品、粗糙度、S-N）**买不到、抄不来** ⇒ 这正是"覆盖声明 + 退化对照"比"更强的求解器"更重要的原因（参照 telehand 那一轮：μ 无出处 ⇒ 不猜 ⇒ 改有出处的规格 μ=0.10，损耗 37.6%→23.0%，同时保留退化对照 μ=0.18）。

---

## 附录 B · 标杆对拍给出的下一步设计建议（2026-12-04 齿轮算例 B1–B4）

★ **方法**：拿业界公开、有出处、可引用的标准算例（**KHK Gears 技术参考**，表 3.1 引用 **JIS B 1701-2:1999**）
  用我们的 L2 逐项打靶 ⇒ **34/34 项一致**；对不上的当场查清是"代码错 / 参考值错 / 口径不同"。

| 优先级 | 建议 | 依据（对拍发现） | 代价 |
|---|---|---|---|
| **P1** | **公差累积（stack-up）**：用 apps/laser-engraver/catalog/fits.json 的标准间隙带做蒙特卡洛传播 ⇒ 把"制造公差"接进"判据越界概率" | 限制表第 3 条：侧隙有简化模型、**公差累积未做** ⇒ "造出来会不会顶齿/卡死"**不可判** | 很小（几行 + 一张表） |
| **P2** | **补 DIN 3967 的 x_min(z) 极限表**（数据，非算法） | 限制表第 1 条：变位只能用解析式近似 ⇒ **不可查表核** | 小（一张表 + 出处） |
| **P3** | **L3 接触最小可行版**：沿啮合线扫掠 + Hertz 线接触近似（**不需要新几何**） | 限制表第 2 条：齿面接触应力/效率/温升**不存在** | 中（几百行 + 数据缺口登记） |
| **P4** | **齿形/齿距误差进误差分解**（现在只有轴的六项） | 限制表第 5 条：传动误差模型**不完整**（工业上齿形误差是主项之一） | 中（改误差分解 + 判据口径） |
| **P5** | **口径显式化**：基准算例先声明"坐标基准/单位/量纲"，再比数值 | 对拍第 3 条：我们的齿廓点在**齿坐标系**、KHK 表在**基圆坐标系** ⇒ 不显式化就会被人当 bug | 小（基准算例模板加三行声明） |

★ **对拍本身暴露并已修的五件事**：① **我的参考值错了**（z=16 会根切，KHK 原文"最少 17 齿"⇒ 改的是参考值不是代码）② 容差口径错（相对差 → **绝对容差按权威值末位**）③ 坐标基准不同（改比坐标无关不变量）④ 基圆行的 r 是四舍五入值（容差放宽并注明）⑤ **工具根目录发现不一致**（`tools/gear_design.py` 只靠"往上找 env.sh" ⇒ 另一套等价根路径视图下导入即失败 ⇒ 已改三级回落）。

### 附录 B2 · 第二轮对拍（丝杠组 S · 曲柄组 C · 2026-12-04）追加的建议

★ **这一轮换了个问题问法**：不是"公式对不对"（公式全对），而是**"我们的机器过不过得了权威门槛"**
  ⇒ 总闸据此把行分成两类：**对拍行**（公式 vs 权威值，红 ⇒ 公式错）与 **判定行**（机器 vs 权威门槛，
  红 ⇒ **发现**）⇒ 发现必须**有名字、有登记、有处置**（登记处 = app 的 `known_uncovered`，机检逐条核）。

| 优先级 | 建议 | 依据（第二轮发现） | 代价 |
|---|---|---|---|
| **P6** | **精度等级/间隙档成为合同项**：丝杠的 **C3/C5/C7** 等级与 **G0–G3** 间隙档写进验收单/目录 | S1b/S1e/S1f：本机**只到 C5/C7**，Z 轴连 C5 都差 2 µm ⇒ 按 C3 写的验收单**过不了**；S2b/S2c/S2d：间隙 50 µm 只够 G3 | 小（验收单字段 + 目录字段） |
| **P7** | **模型 / 目录 / 厂商规格三方一致性机检** | S2i：变体模型写 50 µm、目录抗间隙螺母标称 20 µm ⇒ **两个真源互相矛盾**，没人机检就会带着矛盾下单 | 小（一个比对器 + 负向测试） |
| **P8** | **机构选型表加"位置非线性"指标** | 曲柄组：峰值位置偏差 = 行程的 **11.6%–15.5%** ⇒ 曲柄轴**不是定位轴**；偏置 e/r=0.55 时 μ_max 155.19° 越界 | 小（一列 + 计算） |
| **P9** | **L3 接触最小可行版以 Hertz 线接触起步**（等凸轮组 M 落地 ⇒ 靶子就位） | 凸轮/从动件是接触求解器最干净的靶子；权威值落地后 L3 才有可对拍的目标 | 中（几百行 + 数据缺口登记） |

★ **第二轮的诚实边界**：丝杠/曲柄两侧都是 **tools 层参考实现，不是 Rust 内核**（内核今天没有机构运动学求解器）；
  ISO 3408-3 等级表只核到**厂商转述**（iso.org 403 ⇒ 未核标准原文），且本机现役 **T8×4 是梯形丝杠**
  （ISO 3408-3 不管它）⇒ 等级表只作**量级标尺**，不是合同指标。

### 附录 C · L3 挂载的落地方案（2026-12-05 · 物理与扩展已就位，差"挂上去"）

★ **现状**：`kernel-rs/src/hertz.rs`（Hertz 闭式 + **7 条权威单元测试**）与
  `le.hertz_contact@1.0`（**已注册**的接触扩展，`settings.contact` 的挂载点）都已落地；
  **但没有任何空间声明它** ⇒ 扩展从未被调用 ⇒ **L3 依然"不可见"**。

★ **落地方案（四步，顺序有依赖）**：

| 步 | 改哪 | 做什么 | 为什么这么切 |
|---|---|---|---|
| **1** | `kernel-rs/src/le_v1.rs` | 让 `le.support_contact@1.0` **额外写** 8 个接触输入量：`contact_force`(N) · `contact_length`(m) · `curvature_a`/`curvature_b`(1/m，**带号**) · `modulus_a`/`modulus_b`(Pa) · `poisson_a`/`poisson_b`(-) | ★ **不能另起一个同对函数**：同层两个函数读同一个量(`mass`) ⇒ 装载期 `LAYER_CONFLICT` ⇒ 只能**扩展既有函数**（一个成员对 ⇒ 一个函数） |
| **2** | `apps/laser-engraver/space/le-engraver.json` | ① frame/bench 成员补属性(`foot_length` · `foot_edge_radius` · `frame_modulus`/`frame_poisson` · `top_modulus`/`top_poisson`)；② `support_contact` 的 reads/writes 补齐；③ 新增 8 个**对级**量（owner = `[bench, frame]`）；④ `settings.contact` = `{impl: {id: "le.hertz_contact", version: "1.0"}, reads: [8 个对级读]}` | 接触输入**必须是对级量**（`settings.contact` 的读槽按**对**取数；成员级量取不到 ⇒ 读成 0 ⇒ 静默算错） |
| **3** | 同上 + `catalog/fidelity.json` | 判据：`contact_stress_ok`（阈值取自权威的许用接触压力）⇒ ★ **注意**：`settings.contact` 路径的扩展**没有写槽** ⇒ 接触结果**进不了判据** ⇒ 只能由**判据读对级量**，或先让扩展把结果**写回对级量**（需内核给接触路径开写槽 ⇒ **改内核 ABI ⇒ 本轮不做**） | ⇒ 诚实：**这一条是能力缺口**，不是"忘了配" |
| **4** | `catalog/fidelity.json` | 新增函数 `support_hertz_contact`：`base.level = "L3"` · `scope_units = ["frame_bench"]` · `base.assumes` 写明「Hertz 线接触按声明输入量计算（**不假定接触成立**）」 · `base.not_modeled` 写明「接触疲劳/寿命 · 温度依赖模量 · 多点接触与粗糙度」 | 关系 `frame_bench` 本身**仍留 L1**（它的 `seat_gap`/`bearing_margin` 是**装配事实**）⇒ 只有**接触机制**升 L3 ⇒ 不吹 |

★ **本方案的两个诚实边界**：
1. **接触结果进不了判据链**（扩展无写槽）⇒ 本轮最多做到"**接触力学是结果**（信封里有接触证据）"，
   做不到"**判据按接触应力判**"。后者要动内核 ABI ⇒ **另立一轮**（并登记为结构缺口）。
2. **候选对靠几何**：`(bench, frame)` 必须落进候选集（包围球相交）⇒ 若不落，扩展不会被调用
   ⇒ 装载期/运行期要有**可见的信号**（不能静默 0 个接触）。

### 附录 D · laser 定义的**真源只有一个**（2026-12-05 · 结论更正）

★ **先说结论**：**真源是 `apps/laser-engraver/space/le-engraver.json`**；
  `kernel-rs/src/laser.rs` 的 `laser_engraver_definition()` 是**参考实现**（机检 ⑥ 明确写着
  「只在**空间定义**里有的量(135 项)—— **预期内** ⇒ INFO,不是缺陷」）⇒ **改空间 JSON 就够了**。

★ **本轮的真实经过（留档）**：
1. 我先在空间 JSON 里加 L3 接触输入量与 `settings.contact` ⇒ ① ③a ⑤ ⑦ **都 PASS**，但 ④ **FAIL**；
2. 于是我**误判**成「有两个真源」并**回退**了改动 ⇒ 回退后 ④ 仍 FAIL ⇒ 说明**回退的理由是错的**；
3. 真因是另外两件事：① `definition_check` 的 ④ **把信封也当请求扫**（信封没有 `definition` 键 ⇒ **必然 FAIL**）
   —— 而它**从没被任何门禁项跑过** ⇒ 没人看见；② `run/out` 里躺着两个**造不出来的孤儿请求**
   （`gear-long-stroke` / `gear-plan-b`：属齿轮子模型，laser 空间装不了 ⇒ `laser_export` 退出码 2）。
4. 两处都修掉（④ 只扫 `*.request.json` + 删孤儿 + **把 `definition_check` 加进总闸**）⇒ ④ **PASS**；
   随后把空间改动**重新加回** ⇒ ① ③a ⑤ ⑦ 仍 PASS、④ 转 PASS ⇒ **L3 挂载成立**。

★ **教训**：**"检查红了"不等于"我错了"** —— 先把检查本身审一遍（它是不是扫错了东西？是不是没人跑它？），
  再决定改代码还是改检查；否则会**为了消红而回退正确的改动**。

### 附录 D2 · L3 挂载已落地（2026-12-05）

| 落点 | 内容 |
|---|---|
| `kernel-rs/src/le_v1.rs` | `le.support_contact@1.0` 额外写 **8 个 L3 接触输入量**（法向力=机架自重 · 接触长度=脚长 · 带号曲率=脚棱圆角 vs 平面台面 · 两边模量/泊松）⇒ 写读槽**可选** ⇒ 老空间照旧能跑 |
| `kernel-rs/src/hertz.rs` + `le.hertz_contact@1.0` | Hertz 闭式 + **7 条引用权威值的单元测试**；扩展是 `settings.contact` 的挂载点 |
| `apps/laser-engraver/space/le-engraver.json` | 成员属性（脚长/脚棱圆角/两边材料）+ **8 个对级量**(owner=`[bench,frame]`) + `support_contact` 读写集 + `settings.contact` |
| `apps/laser-engraver/catalog/fidelity.json` | 新增函数 `support_hertz_contact`：**base = L3**（`scope_units=[frame_bench]`）· 关系 `frame_bench` **仍留 L1**（它的 `seat_gap`/`bearing_margin` 是装配事实）⇒ 只有**接触机制**升 L3 |

★ **仍缺的（不吹）**：`settings.contact` 路径的扩展**没有写槽** ⇒ 接触结果**进不了判据链**
  ⇒ 本轮做到的是「**接触力学是结果**（信封里有接触证据）」，做不到「**判据按接触应力判**」⇒ 已登记为结构缺口。

### 附录 D2b · L3 挂载顺手**抓出一个潜伏 bug**（2026-12-05）

★ **现象**：L3 挂载后，门禁的「帧交接面 F1–F5」与「CAD 位姿一致性 P1–P4」双双变红
  ⇒ 报 `struct.error: required argument is not an integer`（帧的 `step`/`time` 是 `None`）。

★ **根因**：`tools/package/sim_frames.py` 的帧扫描器**只认 `{`**、**不认数组结束** ⇒ 帧数组后面
  若还有**别的对象数组**（这次是 `probes.contacts` 的 pairs）⇒ 它会把**下一个数组的第一个对象**
  当成"帧"吞进来 ⇒ 那一"帧"没有 `step`/`time` ⇒ 打包报错。
  ⇒ 修法与事件扫描器一致：**见到 `]`（且在下一个 `{` 之前）就收工** + 顺手改成**索引式扫描**（不再逐对象切片）。

★ **教训（与「假绿」那条同源）**：**加一个新探针/新段落，就可能把老扫描器的前提打破** ——
  ⇒ 扫描器必须**自己认数组边界**，不能靠"后面恰好不是对象数组"。

### 附录 D3 · L3 接触**真的算出来了**（2026-12-05 · 实证）

★ laser 空间声明 `settings.contact` ⇒ `le.hertz_contact@1.0` 对候选对逐对算 Hertz 线接触；
  请求侧两处配套也补上了：**① 请求带 `contacts: true`**（内核才会求接触）
  **② 探针列表带 `contacts`**（信封才会带它）⇒ 二者由**导出器按"空间有没有声明接触"自动补齐**。

★ **实测（laser `small`，信封 `probes.contacts`）**：(bench,frame) 对 ——

| 量 | 值 |
|---|---|
| 法向力 | **441.3 N**（= 机架自重 45 kg × g） |
| 接触长度 / 相对半径 | 40 mm / 2 mm（脚棱圆角 × 平面台面 ⇒ **线接触**） |
| 约化模量 | 1.1538e11 Pa（钢/钢） |
| 接触带宽 / 面积 | **31.2 µm** / 1.25e-6 m² |
| **最大接触压力 p_max** | **450 MPa** |
| 最大剪应力 / 深度 | 135 MPa / 12.3 µm |
| von Mises | 250 MPa |

★ **这 450 MPa 必须连着口径一起读**（已登记进 `known_uncovered`）：模型把「脚 × 台面」当作**圆角线接触**，
  而真实平底脚掌是**面接触** ⇒ 该值是**上界性质的模型值**，**不是实测**；且接触疲劳/温度依赖模量/
  多点接触与粗糙度**未建模** ⇒ 「支架会不会压溃」目前**只能读到模型值，不能当结论**。

★ **第三段补齐（L3 交叉核对）**：新增 `tools/validate/check_l3_contact.py`（门禁项「**L3 接触交叉核对 E3'**」）
  ⇒ 用**空间真源里声明的接触输入**在 Python 侧重算一遍 Hertz（口径与**内核的 Hertz 模块**逐字一致）
  ⇒ 与**内核**写进信封的结果**逐位比对**（相对差 ≤ 1e-9）：实测
  `relative_radius 0.002` · `reduced_modulus 1.1538e11` · `contact_half_width 1.56038836e-5` ·
  `contact_width 3.12077673e-5` · `contact_area 1.24831069e-6` · **`p_max 450112028`** 全部一致。
  ⇒ **三段串起来了**：权威（MDPI/AmesWeb）→ Rust 公式（7 条单元测试）→ 内核扩展 → 信封证据 → 手算复核
  ⇒ 「450 MPa」既不是"看起来对"，也不是"某篇文献说的"，而是**算出来对**。

★ **仍然缺的一环**：`settings.contact` 路径的扩展**没有写槽** ⇒ 接触力学是**结果**（信封证据）
  但**判据读不到它** ⇒ 「接触压力是否超限」这类判据**当前不可判** ⇒ 已登记为结构缺口（要动内核 ABI ⇒ 另立一轮）。

### 附录 D4 · **接触结果进判据链**（2026-12-05 · 闭合）

★ **用户点题**：接触结果应当**成为状态量**，让判据直接读 —— 这正是最初的设计意图。

★ **怎么做的（比预想的轻）**：**C ABI 一点没改** ——
  `CallInput` 里本来就有 `writes` + `write_slots`（普通行为一直在用），只是**接触路径**没填。
  ⇒ 于是：`settings.contact` 增加 `writes` 声明（与 `reads` 对称）→ 接触路径按普通行为的方式准备写槽
  → 扩展把结果写进槽 → **内核在步末把它们落成状态量**（`state.write_num_by_qid`）。
  ⇒ **没有改扩展契约、没有改三动作、没有改装载两阶段** ⇒ 「不改内核五件事边界」**仍然成立**。

| 落点 | 内容 |
|---|---|
| `kernel-rs/src/definitions.rs` | `ContactSpec` 增 `writes`（与 `reads` 对称） |
| `kernel-rs/src/loader.rs` | 解析 `settings/contact/writes`；★ 接触写集**也算"写者"**（否则报 NO_WRITER ⇒ 声明了也写不进去） |
| `kernel-rs/src/contact.rs` | 准备写槽 → 传给扩展 → **步末落成状态量**；写不进去时：**只写"拥有该量的那个对"**，一个都不拥有 ⇒ 结构化错误（不静默） |
| `kernel-rs/src/le_v1.rs` | `le.hertz_contact` 写 `contact_p_max`/`contact_width`/`contact_tau_max`/`contact_von_mises` |
| `apps/laser-engraver/space/le-engraver.json` | 4 个**对级**结果量 + `settings.contact.writes` + 判据 `contact_pressure_below_tensile_ok` |
| `tools/validate/check_l3_contact.py` | **第四段**：判据见证里读到的 `contact_p_max` 必须与手算**逐位一致** ⇒ 权威→内核→状态量→判据 **四段串起来** |

★ **实测**：(bench,frame) 的 `contact_p_max` = **450,112,027.79 Pa**（法向力 441 N = 机架自重 45 kg×g）
  ⇒ 判据 `contact_pressure_below_tensile_ok` 读到**同一个数**（阈值 690 MPa ⇒ 成立，裕度 240 MPa）。

★ **仍然诚实的边界**：阈值 690 MPa 是 **S45C 抗拉强度下限**（KHK 表 9.1）作**代理上限**
  ⇒ 「接触安全与否」**仍不可判**（许用接触压力无权威出处）⇒ 已登记；且 450 MPa 是**圆角线接触**的
  **上界性质模型值**（真实平底脚掌是面接触）。
