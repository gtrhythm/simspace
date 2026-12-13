# 交付文件清单（程序生成 · 2026-11-29）

> 由 `tools/gen_deliverable_inventory.py` 扫描工作区生成 —— **不含手写**，随真源变化重生成。

## 1 · 投影工具（Rust · 零第三方 · 只读真源）

| 工具 | 路径 | 形态 | CLI | 职责 |
|---|---|---|---|---|
| `mesh-export` | `tools/mesh-export/` | 可执行 | `--space --map --out --assembly-out --envelope --step --hide --only --explode --resolution --check-only --list-read-set` | 整机装配：STL/OBJ/PLY/STEP/csg-tree 一体导出（挂接树 + CSG + 资产层） |
| `geo-kernel` | `tools/geo-kernel/` | 库+可执行 | `--csg --out --resolution --attrs --report --selftest` | 几何函数接口：SDF 原语/布尔 · CSG 表达式树 · Surface Nets 等值面 · STEP 生成 |
| `step-validate` | `tools/step-validate/` | 可执行 | `--step --tree --selftest` | STEP 结构校验器（S1–S7：头/单位/引用/拓扑/索引对账/上下文链/面片链） |
| `registry` | `tools/registry/` | 库+可执行 | `--app --space --map --manifest --out --check --selftest` | 投影登记表：决策 + 论证 + 导出模式 + 机检 R1–R7 |
| `dxf-export` | `tools/dxf-export/` | 可执行 | `--app --space --catalog --params --out --check-only --list-read-set` | F_dxf：板件 2D 切割轮廓（ASCII DXF） |
| `bom-projection` | `tools/bom-projection/` | 可执行 | `--app --space --map --bom --map-as-bom --variant --out --check-only --list-read-set` | F_bom：零件配置合并视图（json/csv） |
| `gcode_export` | `kernel-rs/src/bin/gcode_export.rs` | 可执行 | `--compile --envelope --definition --request --out --reconcile --report --diff-records --selftest` | F_gcode：反向刀路导出 + 逐路径对账 |
| `world-render` | `tools/geo-kernel/src/bin/world_render.rs` | 可执行 | `--obj --out --width --height --fov --eye --target` | 世界函数渲染器（球体步进成像 · 证据轨纯平色） |

## 2 · 各设备产物（artifacts/<app>/）

| 设备 | 产物目录 | 主要文件 | 三角/行数 |
|---|---|---|---|
| telehand | `artifacts/telehand/` | assembly.entities.json, assembly.mtl, assembly.obj, assembly.ply, assembly.png, assembly.ppm, assembly.preview.png, assembly.step, asset-coverage.json | 76 成员 |
| coffee-switch-actuator | `artifacts/coffee-switch-actuator/` | assembly.entities.json, assembly.mtl, assembly.obj, assembly.ply, assembly.png, assembly.ppm, assembly.preview.png, assembly.step, asset-coverage.json | 6 成员 |
| lab-thermal | `artifacts/lab-thermal/` | assembly.entities.json, assembly.mtl, assembly.obj, assembly.ply, assembly.png, assembly.ppm, assembly.preview.png, assembly.step, asset-coverage.json | 15 成员 |
| laser-engraver | `artifacts/laser-engraver/` | assembly.entities.json, assembly.mtl, assembly.obj, assembly.ply, assembly.png, assembly.ppm, assembly.preview.png, assembly.step, asset-coverage.json |  |

## 3 · 资产层（几何唯一真源）

| 设备 | 资产清单 | mesh 件数 | 几何来源 |
|---|---|---|---|
| telehand | `apps/telehand/assets/manifest.json` (76 条) | 76 | asset-mesh（渲染与 CAD 同源） |
| coffee-switch-actuator | `apps/coffee-switch-actuator/assets/manifest.json` (50 条) | 20 | asset-mesh（渲染与 CAD 同源） |
| lab-thermal | `apps/lab-thermal/assets/manifest.json` (15 条) | 15 | asset-mesh（渲染与 CAD 同源） |
| laser-engraver | `apps/laser-engraver/assets/manifest.json` (47 条) | 21 | asset-mesh（渲染与 CAD 同源） |

## 4 · 投影登记表（活动台账）

| 文件 | 内容 |
|---|---|
| `artifacts/<app>/projection-registry.json` | 每设备 8 目标 × 成员逐格：决策 yes/no + 理由码 + 可核 evidence + 导出模式(mode/mapping/source/placement/appearance/outputs/verification) |
| `artifacts/projection-registry-index.json` | 四台汇总：yes 654 / no 218 · 理由码分布 |
| `tools/registry/overlays/<app>.json` | 人工复核 overlay（输入区）：overrides + corrections |
| `docs/design/projection-registry-reasoning.md` | 四台逐台论证稿（谁导/谁不导/依据/未决） |

## 5 · 文档（设计 · 规格 · 落地稿）

| 文件 | 主题 |
|---|---|
| `docs/design/goal-orchestration.md` | 编排稿 + 八批 ledger |
| `docs/design/projection-registry-spec.md` | 投影登记表规格 |
| `docs/design/projection-registry-reasoning.md` | 四台论证稿 |
| `docs/design/f-assembly-spec.md` | F_assembly 规格（挂接树 + 几何函数接口） |
| `docs/design/f-assembly-impl.md` | F_assembly 落地记录 + 诚实边界 |
| `docs/design/p8-asset-layer.md` | 资产层 = 几何唯一真源 |
| `docs/design/g1-gcode-export.md` | F_gcode |
| `docs/design/g2-cad-projection.md` | F_cad |
| `docs/design/g4-lib-sedimentation.md` | 库函数沉淀 |
| `docs/design/p2-lab-projection.md` | lab-thermal 投影化 |
| `docs/design/p2-coffee-projection.md` | coffee 投影化 |
| `docs/design/p2-tele-projection.md` | telehand 投影化 |
| `docs/design/p3-dxf-projection.md` | F_dxf |
| `docs/design/p3-bom-projection.md` | F_bom |
| `docs/design/p3-mesh-projection.md` | F_mesh / 装配 |
| `docs/design/material-dsl-spec.md` | 材质 DSL |
| `docs/design/visual-binding-spec.md` | 视觉绑定（成员↔装配件） |

## 6 · 机检入口（一条命令复跑）

| 脚本 | 判据 |
|---|---|
| `tools/registry/check_registry.sh` | 投影登记表 R1–R7（决策/论证/导出模式/索引） |
| `tools/validate/validate_external.py` | **外部解析器**（OCCT · trimesh · ezdxf） |
| `tools/mesh-export/p3-check.sh` | 装配 N 系列（颜色/位姿/旋钮/姿态/配合/齿轮/同源） |
| `tools/geo-kernel/p6-check.sh` | 几何函数接口 G/S 系列（CSG/收敛/STEP） |
| `tools/check_asset_layer.sh` | 资产层 A1–A4（sha256/自洽/渲染侧一致/可复现） |
| `docs/design/selfcheck.py` | 全局一致性 395 项 |

## 7 · 外部交付副本

`/simspace-root/export/simspace-deliverables-20261127/` —— 产物 + 工具源码 + 文档 + 登记表 + 资产（122 MB）。
