## 这个 PR 做了什么

<!-- 一句话。 -->

## 纪律核对(逐条打勾,不要留空)

- [ ] **需求先行** —— 新能力先落 `docs/REQUIREMENTS.md` 的 `SP-*`,再落 `docs/CASES.md` 的案例,然后才是代码
- [ ] **真源一致** —— 没有引入第三个真源;所有派生文档都能投影回 `REQUIREMENTS.md` / `CASES.md`
- [ ] **ADR** —— 推翻了既有决策 ⇒ 新增 ADR,旧的改 `Superseded by NNNN`(**正文不可变**)
- [ ] **机检** —— 每条结论都配了**可复跑的检查**(命令 + 日期 + 数字);"应该能跑"不算证据
- [ ] **基线不红** —— `cargo test --release` 与 `./kernel-rs/target/release/conformance` 全绿
- [ ] **诚实边界** —— 新出现的能力缺口登记为 `B-*`,不藏在正文里
- [ ] **无静默漏检** —— 失败要有结构化错误 + 见证点;"跑不完"与"跑完没通过"分得开

## 实测记录

<!-- 贴命令与输出。例:
     cargo test --release --manifest-path kernel-rs/Cargo.toml
     → test result: ok. 141 passed; 0 failed
     ./kernel-rs/target/release/conformance
     → Rust 内核:169/169 通过
-->

```
```

## 破坏性变更

<!-- 有没有?改变了判据、快照、ABI、文件格式? -->

- [ ] 无
- [ ] 有 —— 说明:______
