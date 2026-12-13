# 逐零件 CAD 映射检查表（程序生成 · 2026-11-29）

> 数据源：`artifacts/<app>/projection-registry.json`（决策/论证/导出模式）· `artifacts/<app>/csg-tree.json`（装配索引：几何来源/实体数/面数/颜色）· 外部验证结果。
> **判据**：每个应进 CAD 的零件都必须有自己的映射声明（映射族 + 来源 + 表达模式 + 位姿 + 颜色 + 验收判据），且在装配产物里能查到。

## 0 · 汇总

| 设备 | 成员数 | 进 CAD | 真资产(asset-mesh) | CSG | 包络兜底(无真几何) | 装配树节点 | 带色节点 |
|---|---|---|---|---|---|---|---|
| telehand | 76 | 76 | 75 | 1 | 0 | 76 | 76 |
| coffee-switch-actuator | 6 | 6 | 5 | 1 | 0 | 6 | 6 |
| lab-thermal | 15 | 15 | 15 | 0 | 0 | 15 | 15 |
| laser-engraver | 11 | 11 | 10 | 0 | 1 | 11 | 11 |

**合计**：真资产 105 · CSG 2 · 包络兜底 1（四台成员共 108，装配节点 108，全部带色）

## 1 · 逐零件明细

列含义：`决策` = 是否进 CAD（yes/no）· `映射族` = geometry.mapping（asset-mesh / csg / box…）· `模式` = 表达模式（faceted-brep / analytic-solid / boolean-leaves）· `来源` = 几何真源 + sha256 前 8 位 · `实体/面` = 该成员在装配里占几个实体、共几个面 · `装配节点` = CAD 装配树里的节点 · `颜色` = visual-map 配色 · `其它目标` = DXF / BOM / GCode 的决策。

### telehand

| 成员 | 决策 | 映射族 | 模式 | 来源(sha256前8) | 实体/面 | 装配节点 | 颜色 | DXF | BOM | GCode |
|---|---|---|---|---|---|---|---|---|---|---|
| `hand_finger_thumb` | yes | asset-mesh | faceted-brep | 79bd5b3f | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `glove_link_thumb` | yes | asset-mesh | faceted-brep | 7a37223a | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `master_shaft_thumb` | yes | asset-mesh | faceted-brep | 5cd71c95 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `encoder_thumb` | yes | asset-mesh | faceted-brep | ce813889 | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `cable_thumb` | yes | asset-mesh | faceted-brep | 999384e4 | 1/256 | ✓ | 0.55,0.55,0.58 | no | yes | no |
| `remote_motor_thumb` | yes | asset-mesh | faceted-brep | fd43967a | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_spool_thumb` | yes | asset-mesh | faceted-brep | e30e0f76 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_link_thumb` | yes | asset-mesh | faceted-brep | 2a098409 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_finger_thumb` | yes | asset-mesh | faceted-brep | cbfdf961 | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `pad_thumb` | yes | asset-mesh | faceted-brep | aa142fcd | 1/972 | ✓ | 0.60,0.35,0.20 | no | yes | no |
| `hand_finger_index` | yes | asset-mesh | faceted-brep | dd48948a | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `glove_link_index` | yes | asset-mesh | faceted-brep | f3a769d8 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `master_shaft_index` | yes | asset-mesh | faceted-brep | be083b4f | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `encoder_index` | yes | asset-mesh | faceted-brep | 1d4413cc | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `cable_index` | yes | asset-mesh | faceted-brep | 895f8878 | 1/256 | ✓ | 0.55,0.55,0.58 | no | yes | no |
| `remote_motor_index` | yes | asset-mesh | faceted-brep | 452b2580 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_spool_index` | yes | asset-mesh | faceted-brep | 3ebdb72b | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_link_index` | yes | asset-mesh | faceted-brep | 8ebe99a0 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_finger_index` | yes | asset-mesh | faceted-brep | c568b3a2 | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `pad_index` | yes | asset-mesh | faceted-brep | 5f9a00ac | 1/972 | ✓ | 0.60,0.35,0.20 | no | yes | no |
| `hand_finger_middle` | yes | asset-mesh | faceted-brep | c948fe42 | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `glove_link_middle` | yes | asset-mesh | faceted-brep | 7bd19f4d | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `master_shaft_middle` | yes | asset-mesh | faceted-brep | 787899d6 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `encoder_middle` | yes | asset-mesh | faceted-brep | a013189e | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `cable_middle` | yes | asset-mesh | faceted-brep | d150bac3 | 1/256 | ✓ | 0.55,0.55,0.58 | no | yes | no |
| `remote_motor_middle` | yes | asset-mesh | faceted-brep | 32e2efe2 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_spool_middle` | yes | asset-mesh | faceted-brep | aebee0a8 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_link_middle` | yes | asset-mesh | faceted-brep | 47481f69 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_finger_middle` | yes | asset-mesh | faceted-brep | 4bd735af | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `pad_middle` | yes | asset-mesh | faceted-brep | a22ae700 | 1/972 | ✓ | 0.60,0.35,0.20 | no | yes | no |
| `hand_finger_ring` | yes | asset-mesh | faceted-brep | afcf49da | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `glove_link_ring` | yes | asset-mesh | faceted-brep | 38e0fff8 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `master_shaft_ring` | yes | asset-mesh | faceted-brep | 241b42f8 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `encoder_ring` | yes | asset-mesh | faceted-brep | fd6e1296 | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `cable_ring` | yes | asset-mesh | faceted-brep | a0822156 | 1/256 | ✓ | 0.55,0.55,0.58 | no | yes | no |
| `remote_motor_ring` | yes | asset-mesh | faceted-brep | c8a43db4 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_spool_ring` | yes | asset-mesh | faceted-brep | df906cfb | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_link_ring` | yes | asset-mesh | faceted-brep | b6861ca5 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_finger_ring` | yes | asset-mesh | faceted-brep | 8cc670f7 | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `pad_ring` | yes | asset-mesh | faceted-brep | 929cb276 | 1/972 | ✓ | 0.60,0.35,0.20 | no | yes | no |
| `hand_finger_pinky` | yes | asset-mesh | faceted-brep | 9ae95fe7 | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `glove_link_pinky` | yes | asset-mesh | faceted-brep | dd1583a6 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `master_shaft_pinky` | yes | asset-mesh | faceted-brep | 38d1083d | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `encoder_pinky` | yes | asset-mesh | faceted-brep | 5b91e786 | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `cable_pinky` | yes | asset-mesh | faceted-brep | 6f11918e | 1/256 | ✓ | 0.55,0.55,0.58 | no | yes | no |
| `remote_motor_pinky` | yes | asset-mesh | faceted-brep | 17e14059 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_spool_pinky` | yes | asset-mesh | faceted-brep | a6a8d511 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_link_pinky` | yes | asset-mesh | faceted-brep | cb502812 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `remote_finger_pinky` | yes | asset-mesh | faceted-brep | 6206b030 | 1/972 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `pad_pinky` | yes | asset-mesh | faceted-brep | 9d999904 | 1/972 | ✓ | 0.60,0.35,0.20 | no | yes | no |
| `arm_seg_1` | yes | asset-mesh | faceted-brep | e5ab632d | 1/256 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `arm_seg_2` | yes | asset-mesh | faceted-brep | ce70865a | 1/256 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `arm_seg_3` | yes | asset-mesh | faceted-brep | 5687416c | 1/256 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `arm_seg_4` | yes | asset-mesh | faceted-brep | d9534e3e | 1/256 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `arm_seg_5` | yes | asset-mesh | faceted-brep | 4c9cec8e | 1/256 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `arm_joint_1` | yes | asset-mesh | faceted-brep | 055ba87d | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_joint_2` | yes | asset-mesh | faceted-brep | 223ef4a8 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_joint_3` | yes | asset-mesh | faceted-brep | 337869be | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_joint_4` | yes | asset-mesh | faceted-brep | 4b4eb403 | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_guide_1` | yes | asset-mesh | faceted-brep | 5fbf19b5 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_tensioner_1` | yes | asset-mesh | faceted-brep | 8ba03e51 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_guide_2` | yes | asset-mesh | faceted-brep | 34320949 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_tensioner_2` | yes | asset-mesh | faceted-brep | f651bd07 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_guide_3` | yes | asset-mesh | faceted-brep | b1f73dcf | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_tensioner_3` | yes | asset-mesh | faceted-brep | 9f93b65f | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_guide_4` | yes | asset-mesh | faceted-brep | 756639be | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_tensioner_4` | yes | asset-mesh | faceted-brep | a7bd0579 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_guide_5` | yes | asset-mesh | faceted-brep | aa0b8367 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `arm_tensioner_5` | yes | asset-mesh | faceted-brep | edb22415 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `clutch` | yes | asset-mesh | faceted-brep | 93fb7a08 | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `assist_spring` | yes | asset-mesh | faceted-brep | 5366866c | 1/256 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `assist_motor` | yes | asset-mesh | faceted-brep | 0ee6e85d | 1/972 | ✓ | 0.75,0.62,0.20 | no | yes | no |
| `object` | yes | csg | boolean-leaves | - | 2/32 | ✓ | 0.60,0.35,0.20 | no | yes | no |
| `camera_wrist` | yes | asset-mesh | faceted-brep | 683efe22 | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `camera_palm` | yes | asset-mesh | faceted-brep | a5375ced | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |
| `camera` | yes | asset-mesh | faceted-brep | f94d5aff | 1/972 | ✓ | 0.16,0.45,0.75 | no | yes | no |

### coffee-switch-actuator

| 成员 | 决策 | 映射族 | 模式 | 来源(sha256前8) | 实体/面 | 装配节点 | 颜色 | DXF | BOM | GCode |
|---|---|---|---|---|---|---|---|---|---|---|
| `drive` | yes | asset-mesh | faceted-brep | a6e556f5 | 1/972 | ✓ | 0.62,0.63,0.65 | no | yes | no |
| `machine` | yes | asset-mesh | faceted-brep | 77d4c53f | 1/8748 | ✓ | 0.32,0.30,0.28 | no | yes | no |
| `bracket` | yes | csg | boolean-leaves | - | 3/58 | ✓ | 0.55,0.57,0.60 | yes | yes | no |
| `camera` | yes | asset-mesh | faceted-brep | 24cfdc43 | 1/972 | ✓ | 0.15,0.15,0.18 | no | yes | no |
| `ble` | yes | asset-mesh | faceted-brep | 1c408501 | 1/972 | ✓ | 0.10,0.35,0.20 | no | yes | no |
| `power` | yes | asset-mesh | faceted-brep | d2abcb48 | 1/972 | ✓ | 0.20,0.20,0.22 | no | yes | no |

### lab-thermal

| 成员 | 决策 | 映射族 | 模式 | 来源(sha256前8) | 实体/面 | 装配节点 | 颜色 | DXF | BOM | GCode |
|---|---|---|---|---|---|---|---|---|---|---|
| `rack_01` | yes | asset-mesh | faceted-brep | 3c618f65 | 1/1344 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `power_01` | yes | asset-mesh | faceted-brep | 76db473b | 1/972 | ✓ | 0.55,0.58,0.60 | no | yes | no |
| `fan_01` | yes | asset-mesh | faceted-brep | 08570ef0 | 1/1292 | ✓ | 0.35,0.40,0.55 | no | yes | no |
| `exhaust_fan_01` | yes | asset-mesh | faceted-brep | a2b80a8c | 1/1292 | ✓ | 0.30,0.35,0.50 | no | yes | no |
| `heater_01` | yes | asset-mesh | faceted-brep | 04c35d6b | 1/972 | ✓ | 0.72,0.45,0.15 | no | yes | no |
| `chiller_01` | yes | asset-mesh | faceted-brep | 61a90fe5 | 1/972 | ✓ | 0.25,0.42,0.60 | no | yes | no |
| `dev_01` | yes | asset-mesh | faceted-brep | 06f48fe9 | 1/972 | ✓ | 0.78,0.36,0.25 | no | yes | no |
| `sensor_01` | yes | asset-mesh | faceted-brep | 65c567ec | 1/972 | ✓ | 0.25,0.55,0.35 | no | yes | no |
| `dev_02` | yes | asset-mesh | faceted-brep | 17b651c1 | 1/972 | ✓ | 0.78,0.36,0.25 | no | yes | no |
| `sensor_02` | yes | asset-mesh | faceted-brep | da5bf975 | 1/972 | ✓ | 0.25,0.55,0.35 | no | yes | no |
| `dev_03` | yes | asset-mesh | faceted-brep | baddf474 | 1/972 | ✓ | 0.78,0.36,0.25 | no | yes | no |
| `sensor_03` | yes | asset-mesh | faceted-brep | eefaa88a | 1/972 | ✓ | 0.25,0.55,0.35 | no | yes | no |
| `dev_04` | yes | asset-mesh | faceted-brep | 74765307 | 1/972 | ✓ | 0.78,0.36,0.25 | no | yes | no |
| `sensor_04` | yes | asset-mesh | faceted-brep | 79e3ca3a | 1/972 | ✓ | 0.25,0.55,0.35 | no | yes | no |
| `camera` | yes | asset-mesh | faceted-brep | cd96f929 | 1/972 | ✓ | 0.15,0.15,0.17 | no | yes | no |

### laser-engraver

| 成员 | 决策 | 映射族 | 模式 | 来源(sha256前8) | 实体/面 | 装配节点 | 颜色 | DXF | BOM | GCode |
|---|---|---|---|---|---|---|---|---|---|---|
| `axis_x` | yes | asset-mesh | faceted-brep | 1b5c4b4e | 1/48 | ✓ | 0.12,0.47,0.71 | no | yes | yes |
| `axis_y` | yes | asset-mesh | faceted-brep | 0eba115c | 1/48 | ✓ | 0.12,0.47,0.71 | no | yes | yes |
| `axis_z` | yes | envelope | analytic-solid | - | 1/6 | ✓ | 0.55,0.56,0.58 | no | yes | yes |
| `axis_a` | yes | asset-mesh | faceted-brep | 1db48476 | 1/256 | ✓ | 1.00,0.50,0.05 | no | yes | yes |
| `frame` | yes | asset-mesh | faceted-brep | 7229782e | 1/4860 | ✓ | 0.42,0.45,0.48 | no | yes | no |
| `bench` | yes | asset-mesh | faceted-brep | 6e2fda8f | 1/7776 | ✓ | 0.30,0.28,0.26 | no | yes | no |
| `head` | yes | asset-mesh | faceted-brep | 0b1f1d08 | 1/972 | ✓ | 0.54,0.54,0.54 | no | yes | yes |
| `camera` | yes | asset-mesh | faceted-brep | 921718d7 | 1/972 | ✓ | 1.00,0.50,0.05 | no | yes | no |
| `projector` | yes | asset-mesh | faceted-brep | 39b19ac5 | 1/972 | ✓ | 0.58,0.40,0.74 | no | yes | no |
| `cal_target` | yes | asset-mesh | faceted-brep | a27623d1 | 1/972 | ✓ | 0.20,0.60,0.55 | no | yes | no |
| `workpiece` | yes | asset-mesh | faceted-brep | 219a96ce | 1/972 | ✓ | 0.78,0.65,0.42 | no | yes | no |

## 2 · 未逐件映射的清单（诚实清单）

下列零件**没有自己的真几何映射**，在 CAD 里以包络体出现；每一条都在登记表里显式登记（`no` 或 `geometry_source=envelope`），不是遗漏：

| 设备 | 成员数 | 原因 | 后续动作 |
|---|---|---|---|
| laser-engraver | 1 (`axis_z`) | **Z 轴丝杠在 catalog/visual-map.json 里没有对应装配件**（资产目录只有 x_screw / y_screw）⇒ 无资产可引用 ⇒ 包络兜底 | ① 视觉绑定表补 axis_z 装配件（Z 丝杠 + 螺母座）② 生成器产 z_screw.mesh.json ③ 重出装配 |

## 3 · 检查方法（可复跑）

```bash
bash tools/registry/check_registry.sh        # 登记表 R1–R7（决策/论证/模式/索引）
python3 tools/validate/validate_external.py  # 外部解析器（OCCT 装配树 + 逐节点颜色）
bash tools/check_asset_layer.sh             # 资产层 A1–A5（含薄壁判据）
python3 docs/design/selfcheck.py           # 全局一致性
```
