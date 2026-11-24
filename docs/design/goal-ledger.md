# 目标达成台账（goal ledger）

> 这份台账把目标拆成**可核对的条目**：每一条都指向**可运行的证据**（文件 / 命令 / 机检），
> 而不是自我评价。台账本身也要被机检核对（引用的脚本必须存在）⇒ **文档与代码不会悄悄脱节**。
>
> 口径：
> - **落地物** = 仓库里真实存在的文件 / 命令；
> - **守它的机检** = 会因为它被破坏而**报红**的检查；
> - **诚实缺口** = 还没做到、或只做到一半的（写在 §4，不藏）。

---

## 0. 目标（原文口径）

> 把 `/opt/simspace` 推进到「**物理与渲染彻底分离 + 后端可换 + UE 级画面**」的目标状态，
> 按既定顺序迭代：
> 1. 落 **FHC-1 帧交接契约**（内核侧导出器 + 校验器 + 抗性用例，kernel-rs 保持零第三方依赖）；
> 2. 落**材质 DSL `material-dsl/1.0`**（Schema + lint + 可机检断言 + 自写烘焙器 + 现有 `materials[]` 逐字节迁移）；
> 3. 增强**证据轨渲染**（色调映射 / SSAA / 真圆柱不按盒近似）；
> 4. 接入**可删可换的展示后端与资产层**（真几何 / PBR / HDRI / 资产清单）；
> 5. 推进 **I1 观测侧演化脏污**的可机检命题。
>
> 每一步都必须保持：判定结论逐字段不变、`docs/design/selfcheck.py` 全绿、docs 与代码一致、
> 不新增系统概念、不破 ADR-0040 内核零依赖。

---

## 1. 目标五条 ⇒ 落地物 ⇒ 守它的机检

### ① FHC-1 帧交接契约

| 落地物 | 说明 |
|---|---|
| `renderkit/src/bin/export_pose.rs` | **导出器**：空间定义 + 映射表 ⇒ 交接面（位姿 / 相机 / 完整性 / 灯光 / 机位） |
| `kernel-rs/src/bin/verify_pose.rs` | **校验器**：9 类错误码，坏交接面必须被拒 |
| 交接面格式 | `simspace-frame-handoff/1.0`（JSON） |
| 内核零依赖 | `kernel-rs/Cargo.toml` 的 `[dependencies]` **为空**（ADR-0040） |

**守它的机检**：`tools/check_pose_handoff.sh`（契约 / 逐字节等价 / 抗性用例）·
`tools/check_checks.sh` 第 6c 项（坏交接面 ⇒ 必须被拒）。

### ② 材质 DSL `material-dsl/1.0`

| 落地物 | 说明 |
|---|---|
| `renderkit/src/material/` | **校验 + lint + 断言 + 编译**（`material-dsl/1.0`） |
| `renderkit/src/material/core.rs` | lint 规则 **L1–L11**（含 `residual` 段三条） |
| `tools/migrate_materials_to_dsl.py` | **迁移**：旧 `materials[]` ⇒ DSL，**逐字节可证** |
| `apps/laser-engraver/catalog/processes.json` | **工艺表**（`simspace-processes/1.0`）：金属度/粗糙度由工艺决定 |
| `apps/laser-engraver/materials/*.material.json` | 18 份 DSL（含 `residual` 细节层、`color_source`） |

**守它的机检**：`tools/check_material_dsl.sh`（校验 / **逐字节等价** / 确定性 / **迁移可复现** / 抗性）。

### ③ 证据轨渲染

| 能力 | 落地物 |
|---|---|
| 色调映射 | `cprime_shade::ToneMap`（ACES / Reinhard / none） |
| 超采样 | `--ssaa 2`（**视场不变**：2× 画布时焦距像素数翻倍） |
| 真圆柱不按盒近似 | `--geometry prism` + `cprime_tex` 的圆柱/棱柱实现 |
| PBR-lite | `cprime_shade::shade_pixel_with`（GGX + 有界 Schlick 菲涅耳） |
| IBL-lite | `cprime_env`：SH-9 辐照度 + mip + **Radiance `.hdr`** |
| SSAO | `--ssao N`（深度 + 法线缓冲 ⇒ 只改 RGB） |
| 阴影 | 第二遍几何的深度图 + **Poisson PCF** + 法线偏移 + 覆盖范围自动收紧 |
| 细节层 | `simspace-tex/1.0`（albedo / roughness / normal 三通道 + **mip/LOD**） |
| 质量档 | `--preset quality`（PBR + ACES + 2×SSAA + SSAO + 阴影 + 细节 + 环境） |

**守它的机检**：`tools/check_render_quality.sh`（**31 项**：缺省即不变 / 只改颜色 / 确定性 / 几何·环境·SSAO·细节·HDRI·机位·证据链 …）。

### ④ 可删可换的展示后端与资产层

| 落地物 | 说明 |
|---|---|
| `renderkit/src/bin/cprime_studio.rs` | **第二个后端**（光线追踪）⇒ A17 第一次真的跑过；**吃同一套材质**（细节层共用同一份读取代码） |
| `renderkit/src/bin/alt_raster.rs` | 第三个（画家算法）⇒ 故意画错，用来证明机检抓得住错误后端 |
| `tools/make_ab_pairs.py` + `tools/summarize_ab.py` | ★ **A/B 实验台**：刺激生成 + 问卷 + 汇总（偏好/辨识两条曲线 + **分离度**） |
| `renderkit/` | ★ **渲染侧组件**(crate · 零第三方运行时依赖):`shade`/`env`/`light`/`tex`/`material` 五个纯函数模块 + 全部外部程序;依赖方向 `renderkit → simspace-kernel`(内核零依赖不变) |
| `tools/check_review_record.py` + `tools/run_legibility_review.py` | ★ **评审记录**(`simspace-review/1.0`)与**可辨识度探针**：离散读解 + 可插拔评审者 + **与判定记录物理分开** |
| `tools/make_ab_pairs.py` + `tools/summarize_ab.py` | ★ **A/B 实验台**：刺激生成 + 问卷 + 汇总（偏好/辨识两条曲线 + **分离度**） |
| `tools/check_image_similarity.py` | ★ **图像相似度机检**(替代像素逐字节相等)：五个指标 + 分级阈值 + **意图区** |
| `tools/check_new_backend.sh` | ★ **后端契约的可执行验收**：任何后端一条命令验十项（布局 / 字段 / 轨声明 / **确定性枚举** / **模式自洽** / **能力词汇表** / 字节数 / 反查链 / 确定性兑现 / 判定不动） |
| `docs/design/how-to-add-a-backend.md` | ★ **怎么加一个新后端**：两件事 + 清单七样东西 + 最小骨架 + 两条纪律 |
| `renderkit/src/bin/cprime_raster.rs` | 证据轨后端（光栅化） |
| 资产层 | `simspace-mesh/1.0`（几何）/ `simspace-tex/1.0`（贴图）/ `simspace-env/1.0` + `.hdr`（环境）/ `material-dsl/1.0`（材质）/ `simspace-processes/1.0`（工艺） |
| **行业标准入口** | `tools/import_gltf.py`（**glTF 2.0** ⇒ 几何）、`cprime_shade::env::read_radiance_hdr`（**Radiance `.hdr`**） |
| 资产清单 | `apps/laser-engraver/assets/manifest.json`（39 条：哈希 / 许可 / 引用键 / 两栏开关） |
| 机位表 | `apps/laser-engraver/catalog/shots.json`（`simspace-shots/1.0`）⇒ 机位与灯光**写进交接面** |

**守它的机检**：`tools/check_backends.sh`（**两个后端出图 / 同一契约 / 掩码 IoU / A17 / 可删 / 装饰件不进判定 / 确定性声明对账**）。

### ⑤ I1 观测侧演化脏污

| 落地物 | 说明 |
|---|---|
| `renderkit/src/bin/soiling_evo.rs` | **观测侧演化**：从物理驱动量 ⇒ 脏污场（带衰减 ⇒ 允许"变干净" ⇒ 非单调 ⇒ 非平稳） |
| **面级** | 演化律声明 `faces`（`all` / `leading` / `top`）+ `motion_axis` ⇒ 脏污落到**面**上 |
| 渲染接入 | 渲染器按**像素法线的主轴**取那一面 ⇒ 与演化律**同一套面编号** |
| 可视化 | `tools/make_soiling_gif.sh` + `tools/make_gif.py`（**自写** GIF89a + LZW，零依赖）⇒ `media/demo/soiling.gif` |

**守它的机检**：`tools/check_soiling.sh`（演化可跑 / 只改颜色 / 确定性 / **面级** / 非均匀 + 跟着物理走 / 判定记录逐字段相同）。

---

## 2. 五条不变式 ⇒ 谁在守

| 不变式 | 守它的机检 | 怎么算"守住" |
|---|---|---|
| 判定结论**逐字段不变** | `check_soiling.sh` · `check_backends.sh`（A17） | 换后端 / 加脏污 / 加装饰件 ⇒ 判定记录**逐字段相同** |
| `docs/design/selfcheck.py` **全绿** | `python3 docs/design/selfcheck.py` | 388/388；新增文档必须登记在 `docs/design/README.md` §2 |
| **docs 与代码一致** | `selfcheck.py` + `tools/check_goal_ledger.sh` | 台账引用的脚本/文件必须存在 |
| **后端契约可执行** | `tools/check_new_backend.sh` | 任何后端一条命令验十项（不只"我们有两个") |
| **不新增系统概念** | 人审 + ADR | 新增的都是**观测侧资产格式**（mesh/tex/env/mesh/processes/shots），没有新的系统层概念 |
| **ADR-0040 内核零依赖** | `kernel-rs/Cargo.toml` 的 `[dependencies]` 为空 | 内核库不引第三方；工具链只用标准库 |

---

## 3. 能力矩阵（两个后端）

| 能力 | `cprime`（证据轨） | `cprime_studio`（展示轨） |
|---|---|---|
| 算法 | 光栅化 + z 缓冲 + 先写者胜 | 光线追踪（最近命中） |
| 抗锯齿 | 2×2 SSAA（**视场不变**） | 逐像素多采样（默认 4×4） |
| 阴影 | 深度图 + Poisson PCF + 法线偏移 | 阴影射线（硬阴影） |
| 光照 | Lambert / **PBR-lite** / **IBL-lite** | env 贴图 + 一盏平行光 |
| 细节层（三通道 + mip） | ✅ | ✅ **albedo + roughness**（法线扰动尚未接） |
| SSAO | ✅ | ❌ |
| 色调映射 / 几何资产 / HDRI / 材质 DSL | ✅ | 部分（env + 几何 + 材质） |
| 确定性 | 逐字节可复现 | 固定采样 ⇒ 逐字节可复现 |
| 用途 | **进结论链** | **给人看** |

★ 两个后端**共用同一份交接面与同一套帧契约** ⇒ 存储层与反查链都不用改。

---

## 4. 诚实的缺口（不藏）

### 3.5 ★ 帧契约 **1.1**（2026-11-23）

| 字段 | 变化 |
|---|---|
| `renderer.deterministic` | 布尔 → **枚举**：`byte-reproducible` / `statistical` / `free`（1.0 的 `true`/`false` 分别读作首/末） |
| `renderer.mode` | 新增：`deterministic` / `free` ⇒ 本次渲染**用**的模式 |
| `renderer.capabilities` | 新增：**受控词汇表**的能力声明（打错字 ⇒ 验收脚本报红） |

⇒ ★ **像素不必逐字节可复现**：判定链**不经过像素** ⇒ 渲染器可以放开采样与后期；**判定记录的逐字段不变照旧**。三个后端（证据轨 / 展示轨 / 证伪工具）都写 1.1 ⇒ 存储层通用。

| 缺口 | 现状 | 为什么还没做 |
|---|---|---|
| **真 CAD 几何** | 资产层能吃 **glTF 2.0**，但仓库里的样例是脚本生成的工字梁 | 本机没有 CAD 工具链；**通路**已通，**质量**要靠外部导出 |
| **展示轨后端功能少于证据轨** | 无 SSAO、细节层只用了 albedo + roughness | 展示轨的目标是"更好看"，不是"功能更全"；但要让 A17 更有分量，得继续补齐 |
| **金属度是典型区间** | 工艺表给了起点（喷漆 0 / 铝型材 0.65 / 裸钢 1.0） | 真值要"工艺 + 样板"实测回填（**数据**，不是代码） |
| **HDRI 是示例** | 读取器支持 Radiance RGBE（RLE + 扁平） | 仓库里的是脚本生成的天光，不是真 HDRI |
| **无各向异性过滤** | LOD 是"每像素覆盖纹素数"的近似估计；掠射角仍会糊 | 先把主干做对，再补渲染细节 |
| ~~无自动曝光~~ | ✅ 已落（`--auto-exposure on`，按平均亮度反推） | — |
| **阴影覆盖范围有限** | 深度图按投影体收紧 ⇒ 远处地面收不到机器的阴影 | 覆盖范围与纹素大小是一对矛盾 |
| **地面是布景不是支撑** | 渲染层补了摄影棚地面（装饰件） | 真源里仍没有支撑件 ⇒ 要补**物理**，不是渲染 |
| **脏污只到面，不到微观** | 面级分布 + 逐像素法线取面（**多面 + 权重**已落） | 微观污渍要贴图级方案 |
| **脏污的"擦干净"是声明式的** | 演化律的 `clean` 事件 | 它表达"有人擦过"，**不是**物理算出来的 |
| **GIF 调色板 216 色** | 渐变有 banding（换来确定性） | 演示轨够用；正式交付要真视频编码器 |

---

## 5. 怎么复核（一键）

```bash
cd /opt/simspace
export PATH="$HOME/.cargo/bin:$PATH"

# 内核白盒 + 验收套件
(cd kernel-rs && cargo test --release)
./kernel-rs/target/release/conformance

# 文档自检 + 六台机检（含负向测试）
python3 docs/design/selfcheck.py
for s in check_pose_handoff check_material_dsl check_render_quality \
         check_soiling check_backends check_checks; do
  bash tools/$s.sh
done

# 台账自身(引用的脚本必须存在)
bash tools/check_goal_ledger.sh
```

★ 全部命令**只读仓库或写临时目录**；负向测试用完即还原（`trap EXIT`）。

---

## 6. 与其它文档的关系

| 文档 | 管什么 |
|---|---|
| `render-handoff-and-robustness.md` | 交接面契约、不变式 I1–I7、最终形态 |
| `material-dsl-spec.md` | 材质 DSL 的语法、lint、细节层、工艺表 |
| `stateful-soiling-minimal-proposition.md` | I1 的命题与面级演化 |
| `asset-sources-and-license-manifest.md` | 资产分类、许可红线、glTF/HDRI 入口 |
| `dependency-and-reference-policy.md` | 零依赖口径、准入三层、库白名单 |
| `conformance/store-checks.md` | **每一轮的实测与踩坑**（含"机检抓到的真 bug"） |
| **本台账** | 目标 ⇒ 落地物 ⇒ 机检 ⇒ 缺口 |
