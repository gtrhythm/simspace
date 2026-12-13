# G2 · CAD 投影器(F_cad)落地记录

> **状态**:现行(2026-11-26 · task-2 承接记录)。**不是真源**:算式真源是 [`gear-train-A-production-package.md`](./gear-train-A-production-package.md),几何真源是 `apps/laser-engraver/space/gear-train-A.json` + 变体覆盖;本文记的是投影器怎么读真源、怎么算、怎么机检。
> **一句话**:从 Space 定义的 `geom_shape` / `geom_size_x/y/z` 属性 + 装载期变体覆盖,**只读投影**出制造级几何(逐点齿廓 CSV + 带出处的报告);框架侧一行不改,ADR-0040 内核零依赖不破。

---

## 1 · 落地物

| 件 | 说明 |
|---|---|
| `apps/laser-engraver/space/gear-train-A.json` | 设备 A(电动卷扬)的 Space 定义真源:9 成员(motor / motor_shaft / motor_pinion_z12 / gearbox_housing / driven_gear_z60 / output_sprocket_z30 / drum / drum_sprocket_z30 / payload_12kg),几何按 [`visual-binding-spec.md`](./visual-binding-spec.md) §2.1 口径住在成员属性上(`geom_*` 带 `dim:"m"`;全部属性统一标一个来源 `gear-train-A.parts@1.0`,来历写 `geom_note`) |
| `apps/laser-engraver/variants/gear-plan-b.json` | **换尺寸**变体 = 生产包 §3 方案 B:m0.8→m1.0 · x₁=+0.3/x₂=−0.3 · geom_size 跟随变体覆盖(与 large-500 同一模式) |
| `apps/laser-engraver/variants/gear-long-stroke.json` | **换行程**变体:卷筒 ⌀80×60→⌀80×90(筒长加大 ⇒ 吊挂行程按比例加大) |
| `apps/laser-engraver/tools/cad_project/` | **F_cad 投影器**(`simspace-cad-projection/1.0`)· **Rust 版(task-8 P3,2026-11-27 起为唯一实现)**:独立小 crate,仅 std + `simspace-kernel` 路径依赖(ADR-0040 同族);出处哈希**直接调内核 `simspace_kernel::canonical::canonical_hash`**;`--check-only` 只算不写。二进制:`kernel-rs/target/release/cad-project`(CARGO_TARGET_DIR 钉在 kernel-rs/target,与既有口径一致) |
| `apps/laser-engraver/tools/g2-cad-check.sh` | **G2 机检脚本**(bash 化调 Rust 二进制):三套 check-only · 逐字节回归(CSV×12 + 报告×3)· 只读纪律(space 字节不变)· 出处(G-2:换变体 ⇒ hash 必不同) |
| ~~`apps/laser-engraver/tools/cad_project.py`~~ | **已废弃删除**(2026-11-27,Lead 指令"投影器一律 Rust");迁移验收 = Rust 产物与 Python 版既有产物**逐字节一致**(基准 + gear-plan-b + gear-long-stroke 三套全比,CSV 与报告含 canonical hash 全同) |
| ~~`apps/laser-engraver/tools/provenance.py`~~ | **已废弃删除**(2026-11-27):G4 沉淀的 Python 共享库;Rust 侧直接复用内核 canonical_hash(单点实现),不再需要第二份口径 |
| `artifacts/gear-design-A/` | 产物:`gear-report.json` + `profiles/<member_id>.csv`(CAM 可用的逐点齿廓)+ `variants/<变体名>/` 同构一套(2026-11-27 起由 Rust 工具产出,与 Python 版逐字节一致) |

## 2 · 声明读集(纪律 2)

投影器像函数一样声明读集(`READ_SET`,工具源码顶部):

```
geom_shape · geom_size_x/y/z · geom_note
gear_kind · gear_teeth · gear_module · gear_profile_shift
gear_pressure_angle_deg · gear_shaft_dia · gear_mate
+ 装载期变体覆盖(attr@member:<id>)
```

不读 vars / functions / criteria / poses —— 物理向参数不重复声明。变体覆盖沿用 le-engraver 同一格式(`"gear_module@member:motor_pinion_z12": 0.001`),只改属性值 ⇒ 新几何。

## 3 · 算式与生产包逐条对账(验收①)

| 量 | 算式 | 生产包出处 | 实测(基准) | 实测(方案 B) |
|---|---|---|---|---|
| 分度圆 d | m·z | §1.2 / §3.2 | 9.6 / 48.0 | 12.0 / 60.0 |
| 基圆 d_b | d·cosα | §1.2 / §3.2 | 9.021 / 45.103 | 11.276 / 56.382 |
| 齿顶圆 d_a | m(z+2+2x) | §1.2 / §3.2 | 11.2 / 49.6 | **14.6 / 61.4** |
| 齿根圆 d_f | m(z−2.5+2x) | §1.2 / §3.2 | 7.6 / 46.0 | **10.1 / 56.9** |
| 分度圆齿厚 s | πm/2 + 2x·m·tanα | §3.2 | 1.2566 | **1.7892 / 1.3524** |
| 中心距 a | m(z₁+z₂)/2(xΣ=0) | §1.2 / §3.2 | 28.8 | **36.0** |
| 重合度 ε_α | [√(ra1²−rb1²)+√(ra2²−rb2²)−a·sinα]/(π·m·cosα) | §1.2 / §3.2 | **1.603** | **1.518** |
| 根切判据 | z_min = 2/sin²α = 17.10;x_min = 1 − z·sin²α/2(计入变位) | §2 D1 / §3 | z12,x=0 ⇒ **D1** | x=0.3 > 0.2981 ⇒ 无 |
| 齿根↔轴 | d_f vs gear_shaft_dia | §2 D2 | 7.6 < 8.0 ⇒ **D2** | 余 **2.10 mm** ✔ |

链轮(z30,m1.6)按 CAD 口径直齿投影,生产包 §2 D4(BOM p=5.0 与 CAD m=1.6 的矛盾)记在成员 `geom_note` 与投影报告里,投影器不裁决这个矛盾(判定归外部)。

### 3.1 齿廓 CSV(格式 = 生产包 §6.1,CAM 直接吃)

列:`tooth_index, x_mm, y_mm, r_mm, angle_deg`;单齿齿中心线在 +X,整圈按 2π/z 旋转铺开;文件名用**成员 id**(`motor_pinion_z12.csv` 等,可反查到空间定义)。

**逐点机检是非循环的**:工作齿廓点由 ψ(r) = π/(2z) + inv(α) − inv(α_r)(α_r = acos(r_b/r))半角式生成;复核时改走**参数化渐开线构造**(x = r_b(cos t + t·sin t),y = −r_b(sin t − t·cos t),整体旋转 C = π/(2z)+inv(α),再镜像/齿位旋转),两条代码路径的坐标逐点对账 ≤ 1e-9 mm。齿顶弧点极径 = r_a,根弧点极径 = r_f,同机检。已知边界(生产包 §6.2 边界 1):齿根过渡是相切圆弧近似,不是滚刀包络的摆线;工作齿廓(渐开线)精确。

## 4 · 出处(纪律 3)

`gear-report.json` 的 `provenance` 段记:schema · projector(id+version)· **read_set** · inputs(space/variant 的路径 + 字节 SHA-256)· **overrides 逐条清单**(旧值→新值)· params(投影实际用的齿参数)· `hash`。

`hash` = canonical SHA-256,**Rust 侧直接调 `simspace_kernel::canonical::canonical_hash`**(不另立口径;Python 时代与 kernel-rs/src/canonical.rs 逐字对齐,现单点实现 = 内核):键按码点升序 · 分隔符不带空格 · 字符串转义同 `json.dumps(ensure_ascii=False)` · 整数十进制 · **浮点 → 定点 17 位小数字符串**;输入 = provenance 除 `hash` 自身外的全部字段(信封 §3.3 口径)。⇒ 变体覆盖改一个值,hash 必不同(G-2"换参数 ⇒ 出处必不同")。

## 3b · 迁移登记(task-8 P3 · 2026-11-27)

Python 版(`cad_project.py` + G4 沉淀的 `provenance.py`)→ Rust(`apps/laser-engraver/tools/cad_project/`),Lead 2026-11-27 指令"投影器一律 Rust"。**最强回归验收 = 逐字节一致**:三套(基准 / gear-plan-b / gear-long-stroke)的 CSV×12 与 `gear-report.json`×3 与 Python 版既有产物 `cmp` 全同 —— 报告同 ⇒ provenance 结构同值同 ⇒ canonical hash 同(基准 hash `64325301defc1b56…` 逐字不变),内核 canonical_hash 直调即验。Python 侧两文件已删除,确认无残留引用(p2-lab/p2-coffee/p2-tele 早已各自改用内核 canonical_hash;`g1-gcode-check.sh` 的 "provenance" 字样是 GCode 信封字段名,非本库引用)。

## 5 · 机检验收(验收④)与复跑命令

```bash
cd /opt/simspace
# 一键机检(bash 化,调 Rust 二进制):check-only×3 + 逐字节回归 + 只读 + 出处
bash apps/laser-engraver/tools/g2-cad-check.sh
# 单独跑(重写产物)
cargo build --release --manifest-path apps/laser-engraver/tools/cad_project/Cargo.toml
kernel-rs/target/release/cad-project \
  --space apps/laser-engraver/space/gear-train-A.json --out artifacts/gear-design-A
kernel-rs/target/release/cad-project \
  --space apps/laser-engraver/space/gear-train-A.json \
  --variant apps/laser-engraver/variants/gear-plan-b.json \
  --out artifacts/gear-design-A/variants/gear-plan-b
# 全仓机检(验收④)
python3 docs/design/selfcheck.py
```

2026-11-26 实测(Python 版):基准 15/15 · 方案 B 16/16 · 长行程 16/16 全过。
2026-11-27 实测(Rust 版,逐字节等价迁移):三套 check-only 15/15 · 16/16 · 16/16;逐字节回归 15 项全过;`g2-cad-check.sh` 全绿;`selfcheck.py` 全绿。

## 6 · 四条纪律的守法

| 纪律 | 守法 |
|---|---|
| 投影只读 | 投影器只写 `--out` 产物目录;Space/变体文件一个字节不写;判定链不经过产物(框架无新概念、无新词汇) |
| 声明读集 | `READ_SET` 十二个属性 + 覆盖清单;物理向参数(vars/functions/criteria)不在读集 |
| 带出处 | §4 的 provenance + canonical hash(canonical.rs 同口径) |
| 机检验收 | 每次运行逐点独立构造对账(§3.1)+ 变体产物 diff 必不同 + `selfcheck.py` 全绿 |

## 7 · 诚实边界

1. **强度/接触/干涉不在本投影器** —— σ_H/σ_F、包围盒干涉(D5/D6)与制动(D7)归外部算式(生产包 §5 的既有分工);报告只带 D1/D2 两个纯几何缺陷。
2. **链轮按直齿投影** —— ISO 606 真链轮齿形没有做(节距未拍板,生产包 §4.6);矛盾记录在案。
3. **齿根过渡是近似** —— 相切圆弧,不是摆线(§6.2 边界 1)。
4. **减薄后齿厚不在报告里** —— 侧隙减薄(生产包 §3.2 的 1.7465/1.3098)是工艺量,进工艺卡,不进几何投影。
5. **变体覆盖只支持成员属性** —— 与内核装载期覆盖同一能力;几何派生量(d_a 等)由投影器按"空间+变体"现算,不写回真源。
