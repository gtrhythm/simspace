# 执行流程硬保证(P12)—— 内核签发链 · 唯一构造点 · 不可绕过

> **状态**:现行(2026-11-30 · task-29)。ADR-0053 草案;规格见 f-assembly-spec §14.2。
> **一句话**:框架执行流程要像 C 的"必须编译链接才能得到可执行文件"那样由**硬约束**保证——不经内核,产不出带签信封;不经内核运行,投影出处无处引用。

## 四条保证

### ① 内核签发 kernel-issued

* 内核在信封构造完成时算 `kernel_issued = hex_xor(canonical_hash(信封去该字段), KERNEL_ISSUE_SALT)`;
* 盐是 envelope.rs 的**模块私有常量**(不导出、无 pub accessor)⇒ 内核 crate 之外**造不出**签发值;
* 信封**全部出口**都签(成功 / 装载期错误 / 运行期错误)——"信封必签"不变式;
* 非对抗密码学:盐不防逆向,防"不经内核手写形似 JSON"——与"缺 .o 文件链不出可执行"同级。
* **验签**:公开 API `envelope::kernel_verify`(盐仍在本 crate,验签逻辑与签发同一处,无第二份实现);工具 `kernel_verify <file>`(支持单信封对象 / run_batch 的信封数组)。

### ② 唯一构造点

信封 / records / provenance 只能在 `kernel-rs/src/envelope.rs` 构造;其余 public 路径薄封装(引用 `run.provenance()` 等)。**机检**:源码级扫描——除 envelope.rs 外内核源码 `set("records"|set("provenance"` 必须 0 处(tools/check_execution_flow.sh ②)。

### ③ 扩展 ABI 不可绕过

装载期扩展(ext.rs)只产出定义——**禁止写状态量**(无 advance/状态写路径,扫描 0 处);运行期扩展只由内核 runtime.rs 在步内调度(调度点唯一,扫描外泄 0 处)。

### ④ 投影必须引用签发值

"来自某次运行"的投影产物出处必须携带内核签发的信封哈希:已接入 gcode_export(provenance.kernel_issued ← 信封签发值)⇒ 无签发值即非内核运行产物,假导出/假证据被堵。其余投影(CAD/DXF/视频)按同口径逐个接入 = 后续候选(它们的来源是空间定义而非运行,出处当前用定义哈希;接运行出处时同口径接入)。

## 实测(check_execution_flow.sh · 全绿)

* kernel-verify 自检 6/0:正例(内核真跑 ⇒ 验签通过)+ 4 反例全红(手改 status 一字 / 手改 time / 删签发字段 / 手写形似 JSON 自造 deadbeef);
* 端到端:run_batch 产信封 ⇒ 验签 PASS ⇒ 手改一字节 ⇒ FAIL;
* 唯一构造点扫描:0 处外泄;扩展 ABI 扫描:0 处绕过;
* selfcheck 397/397 + conformance:内核语义零改动。

## 纪律

仅 std(ADR-0040)· 签发值只由内核产生(盐私有)· 内核语义零改动 · 验签公开路径与签发同一实现(无第二份逻辑)。
