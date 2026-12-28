# 贡献指南

感谢你愿意读这个仓库。先说一句实话:**这个项目的门槛不在代码,在纪律。**
代码只占它的一部分;更大的部分是"一条结论凭什么算结论"。

## 0. 先跑一遍基线

```bash
cargo build --release --manifest-path kernel-rs/Cargo.toml
cargo test --release --manifest-path kernel-rs/Cargo.toml   # 141 passed
./kernel-rs/target/release/conformance                       # 169/169
python3 docs/design/selfcheck.py                             # 421/421
```

**这四条必须先绿。** 如果在你动手之前它们就已经红了,那不是你的问题 —— 先开 issue。

## 1. 改动从哪儿开始

这个项目有一条固定的顺序,**不要跳**:

```
需求(SP-*)  →  案例  →  设计  →  实现  →  机检
```

- `docs/REQUIREMENTS.md` 与 `docs/CASES.md` 是**唯一真源**。
- 需求变了 ⇒ 案例要跟着变 ⇒ 设计要跟着变 ⇒ 最后才动代码。
- 反过来做(先写代码再补文档)在这个项目里被明确禁止。

## 2. 三条硬纪律

1. **ADR 正文不可变。** 推翻一个决策 = 加一个新 ADR + 旧的改成 `Superseded by NNNN`。
   历史不许改写 —— 用分支和标签。
2. **每条结论配机检。** "应该能跑"不是证据;**命令 + 日期 + 数字**才是。
   一个没人盯着的承诺,会退化成"看起来很专业的注释"。
3. **诚实边界。** 做不到的就写进 `B-*` 列表,不要藏。已知缺口写出来比补上更有用。

## 3. 提交信息

沿用仓库既有风格:

```
★★ <一句话>: <做了什么> —— <为什么>
```

`★` 的数量表示影响面(★ = 局部 / ★★ = 一个应用 / ★★★ = 跨应用或内核语义)。
正文里带上**实测数字**,不要只写结论。

## 4. 提交前自查

- [ ] `cargo test --release` 全绿
- [ ] `./kernel-rs/target/release/conformance` 全绿(快照逐字段)
- [ ] `python3 docs/design/selfcheck.py` 全绿
- [ ] 改了语义 ⇒ 显式重写快照**并人工评审**(`conformance --update-snapshots`)
- [ ] 没有把派生件(渲染帧、全量信封、逐姿态 STEP)提交进仓 —— 见 `.gitignore` 的说明

## 5. 提 PR

用 `.github/PULL_REQUEST_TEMPLATE.md` 的清单。CI 会跑上面那四条基线;
**CI 红了先别求合并**,先让它绿。

## 6. 许可

代码 MIT。资产全部自产、CC0-1.0,每个应用带 `assets/manifest.json` 记录来源与哈希。
如果你要引入第三方资产,先读
[`docs/design/asset-sources-and-license-manifest.md`](docs/design/asset-sources-and-license-manifest.md)
的许可红线一节。
