# P2-lab · 热实验室投影化落地记录（F_render + F_cad）

> **状态**：现行（2026-11-27 · task-5 承接 · 机检全绿）。
> **一句话**：给 lab-thermal 补齐两条只读投影 —— F_render（`visual-map.json` → cprime_raster 出帧）
> 与 F_cad（`geom_*` 属性 → 制造级几何报告）—— 四纪律逐条有机检钉死，renderkit/kernel 一行未改。
> 依据：[goal-orchestration.md](./goal-orchestration.md) §2/§3 · [visual-binding-spec.md](./visual-binding-spec.md)（绑定 schema 唯一定义）。

---

## 1 · F_render —— 成员 ↔ 装配件映射

**产物**：`apps/lab-thermal/catalog/visual-map.json`

* 15 成员 ↔ 15 装配件，一一对应（每成员 `own_part=true` + 恰好一条 `kind:"own"` 件 ⇒ 无几何重叠风险）；
* role 五类齐登记：`rack_01`/`power_01` → `structure`，`fan_01`/`exhaust_fan_01`/`heater_01`/`chiller_01`（执行器）→ `motion`，`sensor_01–04` + `camera` → `sensing`，`dev_01–04`（被测设备）→ `target`；**decorative 0 条**（场景里没有"只画不参与物理"的件，显式记录而不是缺省）；
* **尺寸零复制**：全部 `size: null`（继承成员 `geom_size_x/y/z`）⇒ 尺寸唯一真源仍是空间定义的 `geom_*` 属性；
* **布局声明**：全体成员 pose 在原点 ⇒ 装配摆位全部由 `offset`（`anchor:"base"`，件底坐台面/地面）声明 —— 摆位是视觉层数据，不反作用物理；
* `source` 统一 `lab-thermal.scenario/1.0`（与空间定义 `geom_*` 逐条同源，满足 SOURCE_MISMATCH 全局一致约束，spec §9-G8）；
* variants 段为空（本空间当前无变体），留 note：将来加变体必须逐 part 显式 size 或 `null`（spec §2.3.2 审计判据⑫）。

**出帧验证**（机检 L4）：

```bash
kernel-rs/target/release/cprime_raster \
  --space apps/lab-thermal/space/lab-thermal.json \
  --map apps/lab-thermal/catalog/visual-map.json \
  --out artifacts/lab-thermal/render --eye 2.6,2.9,2.2
# ⇒ 1 帧 1600×1200 · 15 个装配件 · manifest.json + frame_*.rgb + 掩码（像素↔成员反查链）
```

遮挡按 spec §5/Q6 口径留痕（可见像素为 0 的件在渲染日志里逐件列出 ⇒ 该帧不可观测写未覆盖槽），不糊过。

## 2 · F_cad —— 制造级几何投影（Rust）

**产物**：`apps/lab-thermal/tools/cad_project/`（独立小包，自带 Cargo.toml；`std + simspace-kernel` 路径依赖，零第三方，ADR-0040 不破）。

> ★ 依 Lead 指令（2026-11-27）：F_cad 用 Rust，出处哈希直接用内核 `simspace_kernel::canonical::canonical_hash`
> （同 G1 `gcode_export.rs` 的做法）；不复用 Python 的 `apps/laser-engraver/tools/provenance.py`（将被废弃），
> 产物 provenance 里以 `library: "simspace-provenance/1.0"` 字段记录它所引用的口径版本。

* **声明读集**（纪律 2，机检 L1 用 grep 对账）：只读成员属性 `part_role` / `geom_shape` / `geom_size_x/y/z` 五个名字；函数/判据/对级属性/变体/`geom_note` 一概不读；
* **量纲守门**：`geom_size_*` 必须 `dim:"m"` 且 >0，违者报错（spec §2.1）；`geom_shape` 只认 `box/cylinder/sphere`（U9 未决 ⇒ 词汇表外报错而不是猜）；
* **产物**：`artifacts/lab-thermal/cad/dimensions.csv`（逐成员制造尺寸 + 体积 m³ + 包围盒）与 `bbox.json`（逐成员包围盒 + 汇总包络[逐轴 max] + 出处）。布局 offset 不进 CAD 报告（视觉层概念，本工具连 visual-map 都不读）；
* **出处**（纪律 3）：provenance 段含空间定义 canonical SHA-256（对解析后的定义 JSON 算）、工具 id/版本、读集、CSV 文本哈希；`provenance_canonical_sha256` 对 provenance 对象自算，`--verify <bbox.json>` 用同一口径复算复核；重跑投影逐字节一致（确定性，机检 L2）；
* **只读**（纪律 1）：导出是运行结束后的独立进程，产物只落 `--out`；机检在跑前跑后对空间文件取 SHA-256 比对。

## 3 · 机检

**`apps/lab-thermal/tools/p2-check.sh`**（一条命令，只读，临时产物走 mktemp）：

| 段 | 管什么 |
|---|---|
| L1 | 声明读集 grep 对账（读集内的名字必须在、读集外的 `geom_*` 不得出现） |
| L2 | F_cad 构建 → `--selftest`（哈希口径/体积算式/量纲守门 5 条）→ 投影 → `--verify` 复算出处 → 重投影逐字节 diff → 只读 SHA-256 对账 |
| L3 | 映射表对账（part_id 唯一 · member_id 存在 · role 五类 · kind 合法 · members 段与空间成员一致 · own_part 规则 · `geom_size_*` 全带 `dim:"m"`） |
| L4 | cprime_raster 出帧 + 遮挡留痕 + 掩码/manifest 齐 + 渲染只读 SHA-256 对账 |
| L5 | `selfcheck.py` 全绿（395/395）+ 既有机检 `check_lab_thermal.sh` 不回归 |

**实测结果（2026-11-27）**：L1–L5 全绿；selfcheck 395/395；判定只读由"空间文件逐字节不变"钉死。

## 4 · 能力缺口（不藏，按编排纪律回报）

| # | 缺口 | 处置 |
|---|---|---|
| G-P2-1 | **lab-thermal 空间定义没有 camera 成员** ⇒ cprime_raster 拒绝出帧（"相机是成员，SP-43"）。这是**应用侧**缺口，不是 renderkit 缺口：光栅化器按既定口径从空间的 camera 成员读内参，而 lab-thermal 当初按热学台建模时没立相机 | **按 spec Q4 拍板路径在应用侧补成员**：`tools/build_space.py` 增 `camera` 成员（分辨率 1600×1200 · 像素 2.2 µm · 焦距 12 mm · 工作距离 1.5 m · 本体 40×30×20 mm，全部**渲染向**参数，本场景零物理函数读它 ⇒ 无 spec §2.2 的物理向重复声明风险），重生成空间定义后内核实跑 36 次 · 102 条判定记录 · 与外部算式不一致 0 条 ⇒ **物理结论零变化**。`visual-map.json` 同步登记 camera 件。**renderkit/kernel 零改动** |

> 附带记账：空间定义重生成 ⇒ definition hash 更新（`f4498db0…`）；`run/out/*` 已随 `run/run.sh run` 重跑刷新，`check_lab_thermal.sh` 全绿确认无回归。
> 另：F_cad 的 provenance 含空间文件**路径** ⇒ 从不同工作目录以不同路径实参重跑会得到不同 provenance 哈希（路径是出处的一部分，属预期口径；同参数重跑逐字节一致由机检钉死）。

## 5 · 文件清单

| 文件 | 是什么 |
|---|---|
| `apps/lab-thermal/catalog/visual-map.json` | F_render 映射表（15 parts · role 五类 · 尺寸全继承） |
| `apps/lab-thermal/tools/cad_project/{Cargo.toml,src/main.rs}` | F_cad（Rust · 零第三方 · canonical 出处 + `--selftest`/`--verify`） |
| `apps/lab-thermal/tools/p2-check.sh` | P2-lab 机检（对账 + 出处 + 出帧 + selfcheck 一条命令） |
| `artifacts/lab-thermal/cad/{dimensions.csv,bbox.json}` | F_cad 产物（带 canonical 出处） |
| `artifacts/lab-thermal/render/{manifest.json,raw/}` | F_render 出帧产物（1600×1200 · 掩码反查链） |
| `apps/lab-thermal/space/lab-thermal.json` + `tools/build_space.py` | 空间定义（G-P2-1：补 camera 成员并重生成） |
| `docs/design/README.md` | 文档地图登记本篇 |
