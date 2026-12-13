# P3-dxf · F_dxf 板件 2D 切割轮廓投影器落地记录(2026-11-27 · task-9)

> **状态**:现行落地记录。真源仍是各 app 的空间定义与 catalog;本稿只登记投影器的读集、口径、机检与诚实边界。
> **承接**:teammate p3-dxf(task-9 · P3-dxf),对照 [goal-orchestration.md](./goal-orchestration.md) §2 四纪律。

## 1 · 交付物

| 件 | 位置 |
|---|---|
| 共享 Rust crate | `tools/dxf-export/`(仅 std + `simspace-kernel` 路径依赖;独立 Cargo.toml;出处哈希直取内核 `canonical_hash`,与 G1/G2/P2/P3 系投影器同一做法) |
| 机检 | `tools/dxf-export/p3-check.sh`(D0–D7,一条命令全绿,`P3_SKIP_SELFCHECK=1` 可跳 selfcheck) |
| 产物 | `artifacts/telehand/dxf/`(6 DXF + `dxf-projection.json`)· `artifacts/coffee-switch-actuator/dxf/`(6 DXF + `dxf-projection.json`) |

覆盖 12 板件:telehand `master-backplate / remote-backplate / arm-joint-plate / motor-plate / wrist-bracket / assist-plate`(catalog `parts-made.json` group=="dxf");coffee `clamp-base / motor-plate / rail-support-rear / rail-support-mid / rear-hook / left-edge-clip`(category=="cut_metal" 且 primary_route=="laser_cut")。

## 2 · 声明读集(纪律 2;`--list-read-set` 可机检)

| 来源 | 读什么 | 用途 |
|---|---|---|
| catalog | 板件条目 `id/name/material/qty/file(s)/group/category/primary_route` | 板件注册表(投影哪些件、材料/厚度/数量) |
| params(仅 telehand) | `hand.finger_order` | 掌板孔位逐指展开的指序 |
| space(仅 coffee) | `machine.keepout_front`(dim 必须 "m") | clamp-base「前侧零落点」对账 |
| 旧管线 DXF(`--old-dir`) | `*.dxf` 逐字节 | **对账基准,不是真源** |
| BLUEPRINT 常量 | 布局设计取值(声明在源码,逐条注明依据) | 板件轮廓几何 |

物理向参数(vars / functions / criteria)不在读集;判定链结构上不经过本工具(运行结束后的独立进程)。**不改 renderkit/kernel;不写 Space/catalog**(D4 机检钉死:4 个输入文件跑前跑后 SHA-256 不变)。

## 3 · 对账口径与机检结果(纪律 4;`bash tools/dxf-export/p3-check.sh`)

| 项 | 判据 | 实测 |
|---|---|---|
| D1 实体计数对账 | 新旧 DXF 逐实体类型(LINE/ARC/CIRCLE/POLYLINE/TEXT)计数一致 | 12/12 PASS |
| D1 坐标范围对账 | 新旧实体几何字段(10/20/11/21)包围盒逐轴差 ≤ 1e-6 mm;POLYLINE 头部伪点(0,0)不计 | 12/12 PASS |
| D2 与旧 DXF 差异报告 | 逐字节 SHA-256 一致 = 轮廓一致(最强口径);不一致则逐件报差异 | **12/12 逐字节一致**(差异报告 = 零差异) |
| D3 空间真源对账 | clamp-base CUT 层最小 Y ≥ `machine.keepout_front`(0.1 m ⇒ 100 mm) | PASS(CUT 层 min Y = 100.0) |
| D4 只读 | space/catalog/params 跑前跑后 SHA-256 不变 | PASS(4 文件) |
| D5 幂等 | 两遍投影逐字节一致(DXF 12 件 + 报告 2 份) | PASS |
| D6 出处复算 | 报告里 `new_sha256/old_sha256` ↔ 落盘文件 ↔ 旧 DXF 三方复算一致;provenance 用内核 `canonical_hash`(报告体,不含 provenance 自身) | PASS |
| D6 负向测试 | 换 `finger_order` ⇒ 3/6 件产物 SHA 变化、出处哈希变化、对账转 FAIL(退出码非 0) | PASS |
| D7 selfcheck | `docs/design/selfcheck.py` | **395/395 全绿** |

## 4 · 出处(纪律 3)

每 app 一份 `dxf-projection.json`(schema `simspace-dxf-projection/1.0`):投影器 id+版本 · 声明读集 · 各输入文件 SHA-256 · 逐板件实体计数/坐标范围/新旧 SHA-256/状态 · `report_canonical_sha256 = simspace_kernel::canonical::canonical_hash(报告体)` —— 任何人可对报告体重算复核(浮点定点 · 键码点升序,内核同口径)。

## 5 · 诚实边界

1. **板件真源现状(★ 最重要的边界)**:两个 app 的 6 板件都**没有自己的空间成员**,空间 `geom_*` 不覆盖这些板件(telehand 77 成员无 plate 成员 —— 即 ledger 已登记的 **G-tele-3 族缺口**;cs-actuator 空间无 `geom_*` 属性)。板件**轮廓几何**的真源是旧管线生成器(`apps/*/tools/gen_cad.py`)里带依据注记的布局设计取值,本 crate 把它们声明成 `BLUEPRINT` 常量(值与注记逐条可溯源),catalog 登记材料/厚度/数量。这是投影层的真源现状,不是缺陷的掩盖;若后续空间给板件补 `geom_*` 成员,投影器应改为以空间为准。
2. **对账基准的地位**:旧 DXF 是对账基准不是真源;`$EXTMIN/$EXTMAX` 是占位 0..100,不作范围真源,范围口径用实体几何字段。
3. **两种轮廓输出口径是有意的**:coffee 圆弧按弦高 ≤ 0.02 mm 细分成交闭合 POLYLINE、圆孔也是 POLYLINE(旧管线同口径);telehand 圆弧走 LINE/ARC 实体(旧管线同口径)。分别与各自旧产物一致 ⇒ 12/12 逐字节。
4. **尺寸链**:掌板孔位 = `params.hand.finger_order` × BLUEPRINT 布局常数逐指展开;换指序/改布局常数 ⇒ 产物必变、出处哈希必不同(D6 负向测试钉死)。
5. **折弯件**(`rear-hook` / `left-edge-clip`):投影的是**折弯前的平面下料轮廓**;折弯角是工艺量,不在投影读集。
6. **DXF 方言**:R12 ASCII(AC1009),CUT/ENGRAVE 两图层,mm(`$INSUNITS=4`);能满足激光下料,但 B-rep/装配件级 DXF 不在范围。
7. **sha256 独立实现**:输入/产物文件的完整性指纹用 crate 内 SHA-256(FIPS 180-4);出处哈希一律内核 `canonical_hash`,两处口径不混用(与 P2 系投影器同构)。

## 6 · 复核命令

```bash
bash tools/dxf-export/p3-check.sh          # D0–D7 全绿 EXIT=0
cargo run -p dxf-export --bin dxf-export --manifest-path tools/dxf-export/Cargo.toml -- --list-read-set
```
