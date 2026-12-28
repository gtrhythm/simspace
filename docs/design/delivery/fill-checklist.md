# 采购数据填写清单（**由 `tools/package/gen_fill_checklist.py` 生成**）

> **怎么用**：找到你负责的表 → 打开对应 `apps/<app>/catalog/fills/<类>.json` → 填 `defaults` 里**空着的字段** → 跑 `python3 tools/package/batch_fill.py --app <app> --apply` → 再跑 `python3 tools/package/preorder_audit.py` 看缺口变化。
> **纪律**：模板只提供"往哪填"，**不代填** —— 价格/交期/来源必须人填并负责。
> 合计 **71 个类 / 342 件**（全部 6 台）

## 遥操作手（`telehand`）

| 类 | 件数 | 还缺什么 | 填这个文件 |
|---|---|---|---|
| `adhesive` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/adhesive.json` |
| `bearing/linear-motion` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/bearing__linear-motion.json` |
| `belt` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/belt.json` |
| `cable_pull` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/cable_pull.json` |
| `camera` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/camera.json` |
| `driver/electronics-module` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/driver__electronics-module.json` |
| `encoder/electronics-module` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/encoder__electronics-module.json` |
| `fastener` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/fastener.json` |
| `gearmotor` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/gearmotor.json` |
| `material` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/material.json` |
| `mcu` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/mcu.json` |
| `misc` | 67 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/misc.json` |
| `misc/electronics-module` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/misc__electronics-module.json` |
| `misc/linear-motion` | 5 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/misc__linear-motion.json` |
| `misc/sensor` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/misc__sensor.json` |
| `pad_soft` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/pad_soft.json` |
| `power` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/power.json` |
| `sensor` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/sensor.json` |
| `spool` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/spool.json` |
| `spring` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/spring.json` |
| `tube` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/tube.json` |
| `wire` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/wire.json` |
| `wire/power` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/wire__power.json` |
| `wire/sensor` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/telehand/catalog/fills/wire__sensor.json` |

- 本台 **24 个类 / 112 件** ⇒ 填完跑：`python3 tools/package/batch_fill.py --app telehand --apply`
- 复核：`python3 tools/package/preorder_audit.py --app telehand`（看"外购件有交期/备选/规格页"三项计数）

## 咖啡机开关执行器（`coffee-switch-actuator`）

| 类 | 件数 | 还缺什么 | 填这个文件 |
|---|---|---|---|
| `adhesive` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/adhesive.json` |
| `bearing/linear-motion` | 5 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/bearing__linear-motion.json` |
| `belt_drive` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/belt_drive.json` |
| `belt_drive/linear-motion` | 6 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/belt_drive__linear-motion.json` |
| `ble-module/electronics-module` | 13 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/ble-module__electronics-module.json` |
| `cable_pull` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/cable_pull.json` |
| `connector` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/connector.json` |
| `connector/power` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/connector__power.json` |
| `consumable` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/consumable.json` |
| `consumable/linear-motion` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/consumable__linear-motion.json` |
| `current-sense` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/current-sense.json` |
| `current-sense/electronics-module` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/current-sense__electronics-module.json` |
| `current-sense/sensor` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/current-sense__sensor.json` |
| `fastener` | 6 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/fastener.json` |
| `gear` | 4 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/gear.json` |
| `gear/linear-motion` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/gear__linear-motion.json` |
| `joint` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/joint.json` |
| `lead_screw` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/lead_screw.json` |
| `lead_screw/linear-motion` | 4 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/lead_screw__linear-motion.json` |
| `linear_guide` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/linear_guide.json` |
| `linear_guide/linear-motion` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/linear_guide__linear-motion.json` |
| `magnet` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/magnet.json` |
| `material` | 5 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/material.json` |
| `material/optics` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/material__optics.json` |
| `material/sensor` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/material__sensor.json` |
| `misc` | 16 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/misc.json` |
| `misc/linear-motion` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/misc__linear-motion.json` |
| `misc/sensor` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/misc__sensor.json` |
| `motor-driver` | 12 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/motor-driver.json` |
| `motor-driver/electronics-module` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/motor-driver__electronics-module.json` |
| `pad_soft` | 7 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/pad_soft.json` |
| `passive` | 8 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/passive.json` |
| `power` | 5 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/power.json` |
| `power/electronics-module` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/power__electronics-module.json` |
| `sensor` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/sensor.json` |
| `sensor/electronics-module` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/sensor__electronics-module.json` |
| `software` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/software.json` |
| `spring` | 4 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/spring.json` |
| `wire` | 2 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/coffee-switch-actuator/catalog/fills/wire.json` |

- 本台 **39 个类 / 144 件** ⇒ 填完跑：`python3 tools/package/batch_fill.py --app coffee-switch-actuator --apply`
- 复核：`python3 tools/package/preorder_audit.py --app coffee-switch-actuator`（看"外购件有交期/备选/规格页"三项计数）

## 热学实验台（`lab-thermal`）

| 类 | 件数 | 还缺什么 | 填这个文件 |
|---|---|---|---|
| `motion` | 4 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/lab-thermal/catalog/fills/motion.json` |
| `sensing` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/lab-thermal/catalog/fills/sensing.json` |
| `structure` | 1 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/lab-thermal/catalog/fills/structure.json` |
| `target` | 4 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/lab-thermal/catalog/fills/target.json` |

- 本台 **4 个类 / 10 件** ⇒ 填完跑：`python3 tools/package/batch_fill.py --app lab-thermal --apply`
- 复核：`python3 tools/package/preorder_audit.py --app lab-thermal`（看"外购件有交期/备选/规格页"三项计数）

## 激光雕刻机（`laser-engraver`）

| 类 | 件数 | 还缺什么 | 填这个文件 |
|---|---|---|---|
| `misc` | 51 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/laser-engraver/catalog/fills/misc.json` |
| `misc/electronics-module` | 3 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/laser-engraver/catalog/fills/misc__electronics-module.json` |
| `misc/linear-motion` | 12 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/laser-engraver/catalog/fills/misc__linear-motion.json` |
| `misc/optics` | 10 | 厂商型号、单价(元)、交期(天)、备选来源、材料、材料依据、检验量具、规格页 | `apps/laser-engraver/catalog/fills/misc__optics.json` |

- 本台 **4 个类 / 76 件** ⇒ 填完跑：`python3 tools/package/batch_fill.py --app laser-engraver --apply`
- 复核：`python3 tools/package/preorder_audit.py --app laser-engraver`（看"外购件有交期/备选/规格页"三项计数）

## 已填好的类（不用管）

- 9 个字段全填的类：**0 个**（其余待填）
