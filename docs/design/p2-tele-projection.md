# P2-tele · 遥操作手投影化（F_render + F_cad）落地稿

> **任务**：task-7（第二批编排 · P2 三兄弟之一）。承接人：teammate `p2-tele`。
> **状态**：已交付，机检全绿（`apps/telehand/tools/p2-check.sh`）。
> **口径**：四纪律（[goal-orchestration.md](goal-orchestration.md) §2）+ [visual-binding-spec.md](visual-binding-spec.md)。
> **一句话**：telehand 第一次有了"由定义生成"的视觉与几何投影——装配件映射、渲染出帧、
> 制造级几何报告与装配对账，全部只读、带出处、可机检。

---

## 1 · 交付物

| # | 交付 | 落点 | 验收 |
|---|---|---|---|
| ① | **F_render 映射表** | [apps/telehand/catalog/visual-map.json](../../apps/telehand/catalog/visual-map.json) | `visual_audit` 投影层判据全 PASS · `cprime_raster` 出帧 |
| ② | **F_cad 投影器（Rust）** | [apps/telehand/tools/cad_project/](../../apps/telehand/tools/cad_project/)（自带 Cargo.toml，仅 std + simspace-kernel 路径依赖） | `cad-project-telehand` PASS：成员尺寸 76 条 · 投影包围盒 76 件 · 对账 37 组 0 FAIL · 量纲违例 0 |
| ③ | **机检脚本** | [apps/telehand/tools/p2-check.sh](../../apps/telehand/tools/p2-check.sh) | F1–F5 全绿（含项目级 check_telehand.sh 不破） |
| ④ | **产物** | [artifacts/telehand/](../../artifacts/telehand/)：`cad-report.json` · `sizes.csv` · `render/frame_00000.png`(+manifest/raw) | 出处 canonical SHA-256 可复算 · 重跑逐字节一致 |

## 2 · F_render：成员 ↔ 装配件映射

- **76 个成员全部登记**（`members` 段逐个声明 own_part 与理由；`scenario_cond` 是控制参数成员，
  按 spec §3.3 显式登记"无视觉件"，不静默）；76 个装配件条目（`parts` 段）。
- **role 五类齐用**：structure（指套/臂管/远端指身）· motion（绳鼓/万向节/电机/卷筒）·
  sensing（AS5600 ×5 · 双相机 + 主 `camera` 成员）· target（指垫 ×5 · 0.5 kg 抓取物）·
  decorative（Bowden 套管 ×5 —— 内索 ∅3 是物理件，套管只画不进物理，正是 SP-44 要的区分）。
- **几何单一真源在空间定义**（不是本表）：`parts[].size` 一律 `null` ⇒ 继承成员
  `geom_size_x/y/z`（dim="m"，dim 来源与数值来历在 `geom_note`）。这是 spec §2.1 的口径：
  **几何是带量纲的属性，住在成员上**；映射表只挂接、标 role、给偏移与颜色。
- **布局是视觉层声明**：空间成员位姿全为原点 ⇒ `layout` 段把主端（穿戴）/臂/助力/远端分区
  摆开（分区不是装配事实，写进了表头 note，防止"图上相邻"被读成"装配相邻"）。
- **数值出处**：每个 part 的 `note` 逐条写来历（`catalog/params.json#/...` 或
  `catalog/parts-*.json` 的条目 id）；`sources` 段登记三个来源文件。
- 出帧命令（渲染确定性：重渲逐字节相同）：
  ```
  kernel-rs/target/release/cprime_raster --space apps/telehand/space/telehand.json \
      --map apps/telehand/catalog/visual-map.json --out artifacts/telehand/render
  ```

## 3 · F_cad：Rust 制造级几何投影（Lead 2026-11-27 指令：投影器一律 Rust）

- **工具**：`apps/telehand/tools/cad_project/`（crate `cad-project-telehand`，独立小 workspace，
  零第三方依赖 = std + `simspace_kernel::{canonical, json}`；canonical_hash 直接用内核，G1 同做法）。
- **声明读集**（`--list-read-set`）：空间成员 `geom_shape/geom_size_x/y/z/geom_note` ·
  映射表 `parts[]` 接挂字段 · assembly-checks 的 `schema/status/evidence_kind` ·
  `media/stl/*.stl`（二进制 STL，**实测包围盒 mm**）。vars/functions/criteria 不读。
- **报告**（`--out artifacts/telehand`）：`cad-report.json`（尺寸表 / 投影包围盒（anchor 口径）/
  装配对账 / 清单盘点 / honest_bounds / provenance）+ `sizes.csv`（制造尺寸表，毫米）。
- **装配对账**：配对表写死在 `PAIRS`（37 组，每条带理由）——成员本体 ↔ 实测 STL
  （shaft-drum-*、sleeve-proximal-*、finger-pad-*、guide-pulley-bracket、joint-yoke、
  remote-link-prox-*、camera-mount-*、motor-box、clutch-housing、arm-tensioner-seat）。
  判据是**包络近似**：投影盒最长轴 ≥ 实测最长轴 且 投影盒体积 ≥ 实测体积（STL 建模坐标系
  各件不同 ⇒ 逐轴比对会假红；近似本身在报告 `_rule` 里声明）。几何包络值据此校准过
  （绳鼓厚 16 / 导向轮座 36×36×44 / 万向节 43×34×34 / 连杆板 50×39×6 / 助力电机 92×46×34 /
  腕相机 46×31×31）——**真源里改，不在报告里改**。
- **出处**（纪律 3）：`provenance.report_canonical_sha256 = canonical_hash(报告体)`
  （内核 canonical.rs 口径：键码点升序 · 浮点定点 17 位）；输入文件另带字节 SHA-256 完整性指纹。
  实测：重算一致 · 重跑逐字节一致 · `--check-only` 只算不写。

## 4 · 修因记录（本轮动过真源的两处 · 都按"修因不降级判据"）

真源改动在 `apps/telehand/tools/build_space.py`（生成器）→ 重新生成 space/variants，
`build_space.py --check` 一致；`check_telehand.sh` 全绿 ⇒ 判定链不变：

1. **补 `camera` 成员**（渲染向内参：1280×720 · 像元 2.2 μm · 焦距 3.0 mm，OpenMV H7 族
   工程估算）。**为什么动真源**：renderkit `read_camera` 按 `id=camera` 读内参
   （SP-43"传感器=成员"），telehand 生成器漏了这个成员 —— lab-thermal / le-engraver 空间都有，
   这是 authored 缺口不是 renderkit 缺口。全部属性渲染向，无物理函数读 ⇒ 判定不变（机检实证）。
2. **补成员 `geom_*` 属性**（77 成员中 76 个有本体；`scenario_cond` 无）。**为什么**：
   visual_audit 判据③（几何属性 dim="m" 且 >0）原本 FAIL —— telehand 空间一直没有几何属性，
   尺寸散在 catalog 里。按 spec §2.1 把几何搬进空间（`geom_note` 逐条写数值来历），
   映射表改继承 ⇒ 尺寸单一真源，`visual_audit` ③ 转 PASS。

## 5 · 登记进 ledger 的缺口（修不了 / 不该我修的）

| # | 缺口 | 证据 | 处置 |
|---|---|---|---|
| G-tele-1 | **物理量重复声明（既有）**：`backlash`（全局量）在 glove_link_* / master_shaft_* 共 10 个成员上重复声明且同值 0.25 —— visual_audit 判据⑥ FAIL，"物理函数读哪一份说不清" | `visual_audit` ⑥（修因需动 mech 函数读集 ⇒ 动物理语义，不在投影层授权内） | **登记不修**；应在物理真源侧专门一轮收口（对齐 spec §2.2 硬规则） |
| G-tele-2 | **装配对账的"实测"是 CAD 网格不是量具**：STL 包围盒来自 gen_cad.py 产物（assembly-checks A01 §6 同一证据形态），不是游标卡尺 | 本报告 honest_bounds ③ | 已声明，不冒充实测 |
| G-tele-3 | **有件无成员的历史件**：master-palm-plate / remote-palm-plate / shaft-tower / wrist-strap / cable-clip 等 STL 在空间里没有对应成员（掌板/塔座未立成员） | `cad-report.json` honest_bounds ④（STL 清单 69 件，对账只用 37 组配对） | 登记；按 spec §3.3 应在未来一轮"补成员或显式 decorative" |
| G-tele-4 | **遮挡**：本帧 encoder_*（5 件）可见像素 0 ⇒ 不可观测 | `cprime_raster` 遮挡提示（画家算法，Q6） | 按既有机制进未覆盖槽，不糊过去 |

## 6 · 纪律自查（四纪律逐条）

1. **投影只读** ✓：F_render/F_cad 只读 Space/变体/STL，产物只落 `--out`；渲染重跑判定链不变
   （F5：check_telehand.sh 全绿）。本轮对真源的改动是 **生成器侧的 authored 修因**（§4），
   不是投影器写空间——投影器进程仍零写入真源。
2. **声明读集** ✓：F_cad `READ_SET` 写进报告并在 `--list-read-set` 可查；物理向参数不读。
   visual_audit ⑥ 的重复声明缺口属物理侧，已登记（G-tele-1）。
3. **带出处** ✓：报告带 canonical SHA-256（与 canonical.rs 同口径，重算一致）+ 输入文件指纹
   + 投影器版本。
4. **机检验收** ✓：`p2-check.sh` F1–F5（真源一致 / 出帧+确定性 / visual_audit / F_cad+出处复算
   / 项目级机检不破），全绿。

## 7 · 诚实边界

- 渲染一帧是**静态基准工况**：telehand 判据是准静态预算（一步走完力学链），视觉件不随状态
  动（`--state` 动态模式留待"状态驱动视觉"一轮——telehand 的 mech-v1 尚未在内核注册，
  动态链路走不通是既有事实，不是本轮缺口）。
- role 五类的**颜色确定性**：同 part_id 恒同色（缺省按 role 固定色）——`visual_audit` ⑦ PASS。
- 变体段为空：六个工况变体（A–F）不覆盖几何量 ⇒ 装配件几何不随档位变，`visual_audit` ⑫ 判
  PASS 并提示该缺口——telehand 变体改的是工况参数不是行程，无"大件档"问题（与 le-engraver
  的 G6 不同）。
- 泵尺寸精度：映射表 note 里的数值来历精确到 catalog 路径；盒近似误差在 `honest_bounds` ①。
