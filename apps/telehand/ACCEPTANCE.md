# TeleHand · **验收证据**（由 `tools/acceptance.sh` 生成 · 2026-11-24）

> ★ 这份文件的每一行都是**命令 + 退出码 + 数字** ⇒ 可复算。
> 复现：`bash apps/telehand/tools/acceptance.sh`（生成后逐条对照上表）。

| # | 验收项 | 命令 | 退出码 | 关键数字 |
|---|---|---|---|---|
| 1 | 项目级机检 C1–C6 | `bash apps/telehand/tools/check_telehand.sh` | 0 | 判定记录 264 条 |
| 2 | 力学预算 + 判据 | `bash apps/telehand/run/run.sh budget` | 0 | 成立 44 / 不成立 8 / 判不了 2 · F1 上限 13.1°/节 |
| 3 | CAD 自检（STL/DXF/干涉/对账） | `python3 apps/telehand/tools/gen_cad.py --check` | 0 | STL 69 件 · DXF 6 个 |
| 4 | 长视频 ≥300 s | `ffprobe media/telehand-demo.mp4` | 0 | 340.000000 s · 6800 帧 · md5 b5b7c1dc |
| 5 | 框架验收套件 | `kernel-rs/target/release/conformance` | 0 | PASS 143 / FAIL 0 |
| 6 | 库清单对账 | `simspace-kernel --library check` | 0 | 注册 60 / 清单 60 · problems [] |
| 7 | 设计自检 | `python3 docs/design/selfcheck.py` | 1 | 388/389 通过 |
| 8 | 实验室首个场景机检 | `bash apps/lab-thermal/tools/check_lab_thermal.sh` | 0 | 102 条 |

## 装配级核对（35 条）

