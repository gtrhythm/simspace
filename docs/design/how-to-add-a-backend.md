# 怎么加一个新的渲染后端

> 目标里有一条是「**后端可换**」。本文是那条断言的**可执行版本**：
> 任何人写一个后端，都能用一条命令验它合不合契约。

---

## 0. 一句话

**后端 = 一个吃交接面、出帧契约的程序。** 它不进物理、不改结论、不参与判定。

```bash
tools/check_new_backend.sh /path/to/my_backend
```

⇒ 全绿 ⇒ 这个后端可以进任何存储层与判定流水线；报红 ⇒ 差哪条写着。

---

## 1. 后端要做的事（只有两件）

| # | 做什么 | 契约 |
|---|---|---|
| 1 | **读交接面**（`simspace-frame-handoff/1.0`） | 位姿 / 相机 / 完整性 / （可选）灯光与机位 |
| 2 | **出帧契约**（`cprime-frames/1.0`） | `manifest.json` + `raw/frame_%05d.rgb` + `raw/frame_%05d.mask` |

**就这样。** 不读空间定义、不跑物理、不写判定记录。

---

## 2. 帧契约的目录布局

```text
<out>/
  manifest.json          # 帧清单(字段名固定 ⇒ 存储层认契约,不认谁渲的)
  raw/frame_%05d.rgb     # 帧体:行优先,每像素 3 字节(RGB8),W×H
  raw/frame_%05d.mask    # 掩码:每像素 u16 = 装配件序号(0 = 背景),W×H
```

---

## 3. 清单里必须有七样东西

| 字段 | 要求 | 为什么 |
|---|---|---|
| `format` | `"cprime-frames/1.0"` 或 `"1.1"` | 契约名;**后端身份在 `renderer.name`** |
| `renderer.name` / `.version` | 字符串 | 「换了后端」在产物里**可查** |
| `renderer.track` | `"evidence"` / `"display"` | 这份产物**能不能进结论链** |
| `renderer.deterministic` | **枚举**（1.1；1.0 是布尔） | `byte-reproducible` / `statistical` / `free` ⇒ 声明**可复现到什么程度** |
| `renderer.mode` | 枚举 | `deterministic` / `free` ⇒ 本次渲染用的模式 |
| `renderer.capabilities` | 对象 | **受控词汇表**的能力声明（`shading`/`aa`/`tone_mapping`/`geometry`/`asset_formats` + 布尔项 + `post`） |
| `renderer.deterministic_claim` | 字符串 | 「什么被保证了」的具体文字(免得被过度解读) |
| `camera` | `member_id` / `resolution_x_px` / `resolution_y_px` / `pixel_size_um` / `lens_focal_len_m` / `extrinsics{eye,target,up}` | 相机参数**不在渲染器里私藏** |
| `parts[]` | 每件 `part_id` / `member_id` / `role` / `mask_id` | **反查链**:掩码里的序号能查回件 |

---

## 4. 验收脚本查什么（七项）

| # | 查什么 | 抓什么 |
|---|---|---|
| 1 | 目录布局 | 存储层读不到帧 |
| 2 | 清单必备字段 | 消费方读不到该读的 |
| 3 | **轨声明 + 确定性声明** | 「声明了但没做」 |
| 4 | 帧体/掩码的字节数 | 尺寸与清单对不上 |
| 5 | **反查链** | 掩码里的件序号查不回件 |
| 6 | 确定性声明兑现 | 声明 `true` 却两遍不同 |
| 7 | 判定记录(若支持 `--dump-envelope`) | 这个后端**动到了结论** ⇒ 不该进证据轨 |

---

## 5. 一个最小后端长什么样

```rust
// 读交接面 → 取第 0 帧的位姿与相机 → 画 → 写 manifest + rgb + mask
fn main() -> std::process::ExitCode {
    let pose = read_json(&pose_path)?;          // simspace-frame-handoff/1.0
    let parts = pose.get("parts")?;             // 位姿
    let camera = pose.get("camera")?;           // 内外参
    // ……你的渲染算法……
    write_manifest(out_dir, "my_backend", "1.0", "display", true,
                   "同样的输入 ⇒ 逐字节相同(无时间、无随机)")?;
    write_rgb(out_dir, &rgb)?;
    write_mask(out_dir, &mask)?;
}
```

★ 仓库里的两个参考实现：
- [`cprime_raster.rs`](../../kernel-rs/src/bin/cprime_raster.rs) —— **证据轨**（光栅化 · 定点 · 先写者胜）
- [`cprime_studio.rs`](../../kernel-rs/src/bin/cprime_studio.rs) —— **展示轨**（光线追踪 · 多采样）

---

## 6. 两条纪律

1. **渲染层不许改结论** —— 后端只出帧与清单；判定记录来自内核。
   ⇒ 验收脚本第 7 项就是查这条。
2. **声明要能被证实** —— `deterministic = true` 不是自我介绍，验收脚本会渲两遍比字节。

---

## 7. 不做的事

| 不做 | 为什么 |
|---|---|
| 不要求后端支持物理/动力学 | 后端吃的是**交接面**（位姿已经算好了） |
| 不要求后端的画面"好看" | 证据轨刻意**丑但诚实**；好看是展示轨的事 |
| 不规定用什么语言/库 | 工具链层面可引库（见[依赖政策](./dependency-and-reference-policy.md)）；**内核零依赖**是另一回事 |
| 不允许后端写判定记录 | 判定是内核的职责 |
