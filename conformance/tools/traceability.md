# 单元测试 → 验收套件用例 的**逐条对照表**

> **为什么要这张表**:单元测试是**白盒**的(它能直接摸内核的私有结构),
> 验收套件是**黑盒**的(只看得见信封)。两层都要留 —— 单元测试守着实现细节,
> 套件守着**语义**。这张表证明**没有一条单元测试的意图被漏掉**。
>
> 生成时间:M2(2026-10-23,批量台账那一轮)· **M2-D 更新(2026-10-24,能力对账 + 演练集那一轮)**·
> **M2-E 更新(2026-10-24,契约收口:数值健全性 · 接触候选口径)**;用例集:`conformance/cases/*.json`。
> **2026-10-23(M2-C 纯 Rust 化)**:Python 单元测试与 Python 参考实现**一起删掉了** ⇒
> ①§2 的 135 条 Python 测试**留档**(它们各自的意图由哪条用例接住,没有丢);
> ②**7 条白盒已移植到 Rust 单元测试**(见 §2.1)⇒ 白盒层**没有空**;
> ③新增 §1.1(Rust 单元测试 → 用例)。

## §1 汇总

### §1.1 现在的白盒层(Rust 单元测试 —— `cargo test`)

| 位置 | 条数 | 全部有对应用例 |
|---|---|---|
| `kernel-rs/src/records.rs`(`tests`) | **2** | ✅ 白盒自身即是断言(见 §2.1) |
| `kernel-rs/src/loader.rs`(`tests`) | **3** | ✅ 白盒自身即是断言(见 §2.1) |
| `kernel-rs/src/json.rs`(`tests`) | **7** | 纯函数边界用例(读 JSON · 转义 · 排序 · 规范化 · **拒收非有限数**) |
| `kernel-rs/src/canonical.rs`(`tests`) | **4** | 纯函数边界用例(键排序 · 浮点文本 · 哈希稳定) |
| `kernel-rs/src/units.rs`(`tests`) | **6** | 纯函数边界用例(量纲相容 · 换算 · 前缀) |
| `kernel-rs/src/predicates.rs`(`tests`) | **7** | 纯函数边界用例(读集 · 布尔≠数字 · 分组) |
| `kernel-rs/src/sha256.rs`(`tests`) | **1** | 已知向量 |
| `kernel-rs/src/criteria.rs`(`tests`) | **2** | 聚合**不吞**非有限值(M2-E)· 聚合结果溢出 ⇒ 报错 |
| `kernel-rs/src/bin/conformance/`(`regex`) | **6** | 跑测器自带的最小正则引擎 |
| **合计** | **38** | |

> ⚠ **差分对拍已退役**(M2-C):Python 参考实现删掉了 ⇒ **没有第二套实现**了。
> 这张表里的 **135 条 Python 测试**是**迁移前**的对照(留档,不许当现状读)。

### §1.2 迁移前(Python 135 条 → 用例)

| 单元测试文件 | 条数 | 全部有对应用例 |
|---|---|---|
| `tests/test_cli.py` | 4 | ✅ |
| `tests/test_contacts.py` | 6 | ✅ |
| `tests/test_criteria.py` | 16 | ✅ |
| `tests/test_falsify.py` | 24 | ✅ |
| `tests/test_graph.py` | 6 | ✅ |
| `tests/test_loader.py` | 20 | ✅ |
| `tests/test_m1.py` | 14 | ✅ |
| `tests/test_m2.py` | 21 | ✅ |
| `tests/test_state.py` | 9 | ✅ |
| `tests/test_step.py` | 15 | ✅ |
| **合计** | **135** | **128 条有对应用例 + 7 条白盒**(4 条记录形状 —— Rust 侧**编译期**保证 + 2 条覆盖键切分 + 1 条台账分流 —— **已于 M2-C 移植成 Rust 单元测试**,见 §2.1) |

> **另有一条用例不是从单元测试来的**:`app-bay-isolation-rotation`
> (**应用场景**:仓储货位断电轮转)—— 它验的是"**换场景只需换定义 JSON**"
> ⇒ 内核不是 M-1 专用;它没有对应的单元测试(它是**跨实现**的黑盒断言)。

## §2 逐条对照(迁移前留档 —— Python 135 条)

> ⚠ 下面这张表记录的是**迁移前**的对应关系:每条 Python 单元测试的意图由哪条**验收用例**接住。
> 文件本身已随 Python 实现一起删掉(历史在 git 里)⇒ 这张表是**留档**,不是现状。

### §2.1 白盒 7 条 → 已移植到 Rust 单元测试

| Python 白盒测试 | 意图 | 现在的落点 |
|---|---|---|
| `tests/test_criteria.py::test_record_has_exactly_four_slots` | 判定记录**恰好四槽** | ✅ `kernel-rs/src/records.rs::tests::record_has_exactly_four_slots`(Rust 侧字段数本是编译期保证 ⇒ 钉成可执行断言) |
| `tests/test_criteria.py::test_fifth_slot_cannot_be_written` | 写不进第五个槽 | ✅ 同上(Rust 的 `JudgementRecord` 只有四个字段 ⇒ 编译期就写不进去) |
| `tests/test_criteria.py::test_fifth_slot_in_a_dict_is_rejected` | 从字典装配时塞不进第五个槽 | ✅ 同上 + 套件 `m1-20-faces-20-records` 的 `record_slots` 断言 |
| `tests/test_criteria.py::test_missing_slot_is_rejected` | 少一个槽要被拒 | ✅ 同上 |
| `tests/test_falsify.py::test_no_fifth_slot` | 承诺 4:四槽固定 | ✅ 同上 |
| `tests/test_m2.py::test_colon_is_taken_at_the_first_occurrence` | 覆盖键切分:`:` 取**第一个** | ✅ `kernel-rs/src/loader.rs::tests::colon_is_taken_at_the_first_occurrence` |
| `tests/test_m2.py::test_at_is_taken_at_the_last_occurrence` | 覆盖键切分:`@` 取**最后一个** | ✅ `kernel-rs/src/loader.rs::tests::at_is_taken_at_the_last_occurrence` |
| `tests/test_m2.py::test_unknown_conclusion_goes_to_unjudged` | "判不了"落进 `unjudged`、不进 `rows` | ✅ `kernel-rs/src/records.rs::tests::unknown_conclusion_goes_to_unjudged` |

> 顺带补了一条:`kernel-rs/src/loader.rs::tests::malformed_key_is_rejected`
> (键缺量名或归属模式 ⇒ 结构化错误)—— 与上面的切分口径同族。


### `tests/test_cli.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_bad_face_exits_one` | `m1-bad-face-only-one-record` |
| `test_budget_exhaustion_exits_three` | `m1-budget-exhausted-unknown` |
| `test_invalid_definition_exits_two` | `load-unknown-top-level-section` |
| `test_m1_scenario_runs_and_exits_zero` | `m1-20-faces-20-records` |

### `tests/test_contacts.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_contact_definition_must_declare_its_reads` | `contact-must-declare-reads` |
| `test_contact_evaluation_does_not_write_state` | `contact-does-not-write-state` |
| `test_contact_returns_a_set_not_a_boolean` | `contact-returns-a-set` |
| `test_member_without_bounds_is_always_a_candidate` | `contact-candidate-without-bounds` |
| `test_self_reported_bounds_filter_candidates` | `contact-self-reported-bounds-filter` |
| `test_unresolved_contact_event_is_recorded` | `contact-unresolved-event-recorded` |

### `tests/test_criteria.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_criterion_error_is_not_a_failure_of_the_process` | `runtime-criterion-error-not-process-failure` |
| `test_dependency_records_the_actual_window` | `m1-20-faces-20-records` |
| `test_held_and_not_held_are_distinguishable` | `m1-20-faces-20-records` / `m1-bad-face-only-one-record` |
| `test_judgement_does_not_write_state` | `judgement-does-not-write-state` |
| `test_record_count_equals_criteria_times_objects` | `m1-two-criteria-record-count` |
| `test_uncovered_slot_only_says_what_system_did_not_do` | `m1-20-faces-20-records` |
| `test_undeclared_dimension_is_marked` | `runtime-undeclared-dimension-marked` |
| `test_unevaluated_criteria_are_listed` | `unevaluated-criteria-listed` |
| `test_unknown_is_the_third_state` | `m1-budget-exhausted-unknown` |
| `test_unknown_target_is_a_structured_error` | `unknown-target-structured-error` |
| `test_witness_has_all_fields` | `m1-20-faces-20-records` |
| `test_conclusion_must_be_tri_state` | `runtime-bad-criterion-conclusion` |
| `test_fifth_slot_cannot_be_written` | ✅ 已移植到 Rust 单元测试(见 §2.1) |
| `test_fifth_slot_in_a_dict_is_rejected` | ✅ 已移植到 Rust 单元测试(见 §2.1) |
| `test_missing_slot_is_rejected` | ✅ 已移植到 Rust 单元测试(见 §2.1) |
| `test_record_has_exactly_four_slots` | `m1-20-faces-20-records` |

### `tests/test_falsify.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_bare_number_inside_the_program_is_marked` | `runtime-undeclared-dimension-marked` |
| `test_definition_level_mismatch_fails_at_load_time` | `load-dimension-mismatch` |
| `test_dimension_conversion_happens_in_the_same_unit` | `runtime-dimension-conversion-same-unit` |
| `test_overlapping_functions_are_ordered_not_parallel` | `m1-execution-order-follows-dependency` |
| `test_read_write_sets_are_decidable_at_load_time` | `load-layer-conflict` / `load-undeclared-read` / `load-undeclared-write` |
| `test_same_layer_behaviours_have_disjoint_read_write_sets` | `graph-same-layer-disjoint-read-write-sets` |
| `test_criterion_cannot_read_another_objects_quantity` | `runtime-capability-cross-target-read` |
| `test_extension_cannot_read_another_objects_quantity` | `runtime-capability-cross-target-read` |
| `test_extension_cannot_read_undeclared_quantity` | `runtime-capability-undeclared-read` |
| `test_one_object_one_record` | `m1-20-faces-20-records` |
| `test_records_are_not_sampled` | `m1-20-faces-20-records` |
| `test_no_fifth_slot` | ✅ 已移植到 Rust 单元测试(见 §2.1) |
| `test_criterion_error_is_error` | `runtime-criterion-error-not-process-failure` |
| `test_extension_crash_is_crash` | `runtime-extension-crash` |
| `test_four_exit_codes_are_distinguishable` | `m1-20-faces-20-records` / `m1-bad-face-only-one-record` / `m1-budget-exhausted-unknown` / `load-unknown-top-level-section` |
| `test_truncation_is_unknown` | `m1-budget-exhausted-unknown` |
| `test_substep_count_does_not_grow_with_topology_churn` | `runtime-substep-count-does-not-grow` |
| `test_topology_change_takes_effect_next_step` | `runtime-topology-change-next-step` |
| `test_label_carries_no_lock_semantics` | `promise-exclusive-resource-label-accepted` |
| `test_label_is_accepted_and_recorded` | `promise-exclusive-resource-label-accepted` |
| `test_exchange_ledger_is_per_quantity` | `state-records-addressable-per-quantity` |
| `test_state_is_addressable_per_quantity` | `state-records-addressable-per-quantity` |
| `test_provenance_changes_with_parameters` | `provenance-changes-with-params` |
| `test_provenance_is_stable_for_the_same_parameters` | `provenance-stable-for-same-params` |

### `tests/test_graph.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_conflicting_pairs_are_reported_for_the_splitter` | `graph-conflicting-pairs-reported` |
| `test_cycle_is_a_structured_semantic_error` | `load-dependency-cycle` |
| `test_dependency_chain_is_topologically_ordered` | `m1-execution-order-follows-dependency` |
| `test_layer_functions_have_disjoint_read_write_sets` | `graph-same-layer-disjoint-read-write-sets` |
| `test_mode_level_graph_survives_pair_instances` | `graph-mode-level-survives-pair-instances` |
| `test_same_layer_is_sorted_by_function_name` | `same-layer-sorted-by-name` |

### `tests/test_loader.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_all_five_sections_are_accepted` | `load-all-five-sections-accepted` |
| `test_compatible_but_different_units_are_accepted` | `runtime-dimension-conversion-same-unit` |
| `test_dimension_mismatch_is_rejected_at_load_time` | `load-dimension-mismatch` |
| `test_duplicate_member_id_is_rejected` | `load-duplicate-member-id` |
| `test_member_accepting_undeclared_env_assumption_is_rejected` | `load-unknown-env-assumption` |
| `test_member_without_pose_is_rejected` | `load-member-without-pose` |
| `test_missing_budget_is_rejected` | `load-missing-budget` |
| `test_missing_read_ledger_threshold_is_rejected` | `load-missing-read-ledger` |
| `test_missing_record_policy_is_rejected` | `load-missing-record-policy` |
| `test_pair_with_external_id_is_accepted` | `load-all-five-sections-accepted` |
| `test_pair_without_external_id_is_rejected` | `load-pair-without-external-id` |
| `test_predicate_mode_must_match_scope_kind` | `load-predicate-mode-mismatch` |
| `test_predicate_reading_undeclared_quantity_is_rejected` | `load-predicate-read-not-declared` |
| `test_reading_undeclared_quantity_is_rejected` | `load-undeclared-read` |
| `test_two_writers_for_one_quantity_is_rejected` | `load-duplicate-writer` |
| `test_undeclared_dimension_is_allowed_but_marked` | `runtime-undeclared-dimension-marked` |
| `test_unknown_top_level_section_is_rejected_at_load_time` | `load-unknown-top-level-section` |
| `test_variable_without_writer_is_rejected` | `load-no-writer` |
| `test_writing_attribute_is_rejected` | `load-attribute-write` |
| `test_writing_undeclared_quantity_is_rejected` | `load-undeclared-write` |

### `tests/test_m1.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_aggregating_criterion_is_rejected` | `m1-aggregating-criterion-rejected` |
| `test_budget_exhaustion_gives_unknown_not_failure` | `m1-budget-exhausted-unknown` |
| `test_dependency_cycle_fails_at_load_time` | `load-dependency-cycle` |
| `test_dimension_mismatch_fails_at_load_time` | `load-dimension-mismatch` |
| `test_every_record_has_exactly_four_slots` | `m1-20-faces-20-records` |
| `test_execution_order_follows_the_dependency_chain` | `m1-execution-order-follows-dependency` |
| `test_one_bad_face_only_affects_one_record` | `m1-bad-face-only-one-record` |
| `test_record_count_scales_with_criteria_times_objects` | `m1-two-criteria-record-count` |
| `test_run_produces_events_snapshot_and_provenance` | `m1-products-events-snapshot-provenance` |
| `test_summary_reports_three_state_counts_and_budget` | `m1-products-events-snapshot-provenance` |
| `test_twenty_faces_give_exactly_twenty_records` | `m1-20-faces-20-records` |
| `test_two_grips_clamping_only_one_makes_the_other_fail` | `m1-two-faces-only-one-clamped` |
| `test_two_runs_have_the_same_execution_order` | `m1-two-runs-same-execution-order` |
| `test_unknown_top_level_section_fails_at_load_time` | `load-unknown-top-level-section` |

### `tests/test_state.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_attribute_write_is_rejected` | `state-attribute-write-rejected` |
| `test_event_stream_is_append_only` | `state-events-append-only` |
| `test_external_state_slots_are_not_part_of_the_space` | `state-external-slots-not-part-of-space` |
| `test_pair_level_quantities_live_in_their_own_shards` | `state-pair-level-in-own-shard` |
| `test_records_are_addressable_per_quantity` | `state-records-addressable-per-quantity` |
| `test_sampled_policy_only_snapshots_on_schedule` | `state-sampled-policy-schedule` |
| `test_snapshot_follows_the_explicit_policy` | `state-snapshot-follows-policy` |
| `test_state_is_sharded_by_ownership_key` | `state-sharded-by-owner` |
| `test_state_records_are_serialisable` | `state-records-addressable-per-quantity` |

### `tests/test_step.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_budget_exhaustion_truncates_structurally` | `m1-budget-exhausted-unknown` |
| `test_capability_supply_blocks_undeclared_read` | `runtime-capability-undeclared-read` |
| `test_execution_order_is_stable_across_runs` | `m1-two-runs-same-execution-order` |
| `test_extension_crash_is_classified_as_crash` | `runtime-extension-crash` |
| `test_failure_policy_continue_keeps_running` | `runtime-failure-policy-continue` |
| `test_finer_substep_is_allowed` | `runtime-step-request-is-upper-bound` |
| `test_missing_step_request_is_an_error` | `runtime-missing-step-request` |
| `test_predicate_cannot_read_undeclared_quantity` | `load-predicate-read-not-declared` |
| `test_refused_step_request_is_reported_with_reason` | `runtime-step-request-refused-with-reason` |
| `test_request_is_an_upper_bound_not_an_exact_value` | `runtime-step-request-is-upper-bound` |
| `test_scope_is_frozen_within_the_step` | `runtime-scope-frozen-within-step` |
| `test_substep_budget_refusal_is_visible` | `runtime-substep-budget-refusal-visible` |
| `test_topology_change_does_not_grow_substep_count` | `runtime-substep-count-does-not-grow` |
| `test_undeclared_write_is_rejected` | `runtime-undeclared-write` |
| `test_write_side_reconciliation_catches_missing_write` | `runtime-write-not-performed` |

### `tests/test_m2.py`

| 单元测试 | 对应用例 |
|---|---|
| `test_key_is_split_into_name_mode_and_target` | `m2-override-changes-conclusion` |
| `test_colon_is_taken_at_the_first_occurrence` | ✅ 已移植到 Rust 单元测试(见 §2.1) |
| `test_at_is_taken_at_the_last_occurrence` | ✅ 已移植到 Rust 单元测试(见 §2.1) |
| `test_malformed_key_is_rejected` | `m2-override-bad-key` |
| `test_override_changes_the_value_the_run_reads` | `m2-override-changes-conclusion` / `m2-top-level-params-override` |
| `test_override_does_not_change_the_read_write_sets` | `m2-override-changes-conclusion` |
| `test_override_of_a_member_variable_is_rejected` | `m2-override-not-attribute` |
| `test_override_of_an_unknown_quantity_is_rejected` | `m2-override-unknown-quantity` |
| `test_override_of_an_unknown_target_is_rejected` | `m2-override-unknown-target` |
| `test_override_value_type_must_match_the_attribute` | `m2-override-bad-value` |
| `test_attribute_stays_read_only_after_an_override` | `m2-override-does-not-open-attribute-writes` |
| `test_override_enters_the_provenance` | `m2-override-changes-provenance` / `provenance-changes-with-params` |
| `test_row_count_is_variants_times_targets` | `m2-ten-variants-twenty-faces` |
| `test_rows_are_sorted_by_variant_then_target` | `m2-ledger-stable-across-runs` |
| `test_unjudged_items_are_not_counted_as_not_held` | `m2-budget-exhausted-items-are-unjudged` |
| `test_ledger_has_no_aggregate_verdict` | `m2-ledger-has-no-aggregate-verdict` |
| `test_ledger_is_identical_across_runs` | `m2-ledger-stable-across-runs` |
| `test_variant_id_must_be_explicit` | `m2-variant-id-required` |
| `test_duplicate_variant_id_is_rejected` | `m2-duplicate-variant-id` |
| `test_single_variant_matches_the_single_run` | `m2-single-variant-no-override` |
| `test_unknown_conclusion_goes_to_unjudged` | ✅ 已移植到 Rust 单元测试(见 §2.1) |

## §3 16 条不变量 → 用例

> 编号**照抄** [`../../docs/design/implementation-spec.md`](../../docs/design/implementation-spec.md) §5 的 16 条不变量。

| 不变量(spec §5) | 用例 | 状态 |
|---|---|---|
| I-1 成员变量**写者唯一** | `load-duplicate-writer` / `load-no-writer` | ✅ |
| I-2 属性**只读** | `load-attribute-write` / `state-attribute-write-rejected` / `m2-override-does-not-open-attribute-writes` / `m2-override-not-attribute` | ✅ |
| I-3 读写集**装载期**可判定 | `load-undeclared-read` / `load-undeclared-write` / `load-predicate-read-not-declared` / `load-predicate-mode-mismatch` | ✅ |
| I-4 能力式供给 | `runtime-capability-undeclared-read` / `runtime-capability-cross-target-read` / `contact-must-declare-reads` | ✅ |
| I-5 写侧对账 | `runtime-write-not-performed` / `runtime-undeclared-write` / `runtime-cross-target-write` / **`runtime-non-finite-write-rejected`**(写非有限值 ⇒ 违约 ⇒ 那次写不生效) | ✅ |
| I-6 判定记录**恰好四槽** | `m1-20-faces-20-records` | ✅ |
| I-7 一个作用对象一条记录、**不聚合** | `m1-20-faces-20-records` / `m1-two-criteria-record-count` / `m1-aggregating-criterion-rejected` / `m1-two-faces-only-one-clamped` / **`app-friction-memory-relation-state`**(3 个摩擦副 = 3 条) / **`app-radiator-neighbor-heat`**(2 个邻居对 = 2 条) | ✅ |
| I-8 判定记录**不抽样** | `m1-20-faces-20-records` / `m1-two-criteria-record-count` / **`app-friction-memory-relation-state`** / **`app-radiator-neighbor-heat`** | ✅ |
| I-9 第四槽**只说"系统没做什么"** | `unevaluated-criteria-listed` / `m1-products-events-snapshot-provenance` / **`app-hybrid-methods-boundary`** / **`runtime-non-finite-not-swallowed-by-aggregate`**(数值故障 ⇒ 判不了,不是不成立) | ✅ |
| I-10 作用域**步内冻结** | `runtime-scope-frozen-within-step` / `runtime-topology-change-next-step` / `runtime-substep-count-does-not-grow` / **`app-reconnect-relation-reappears`**(关系消失后重新出现) | ✅ |
| **I-11** 通信点**逐量记账** | —— | ⏸ **未覆盖**(跨单元交换要切分器 = M3;只守住了前提:状态按量可寻址 + 逐量回执) |
| **I-12** 同标签行为**同单元** | —— | ⏸ **未覆盖**(要切分器 = M3;只验了"标签能被装载 + 不带锁语义") |
| **I-13** 跨机:通信点之间**本地权威** | —— | ⏸ **未覆盖**(跨机 = M5) |
| I-14 预算耗尽 ⇒ **判不了**,不得 PASS | `m1-budget-exhausted-unknown` / `m2-budget-exhausted-items-are-unjudged` / **`app-hybrid-methods-boundary`**(外部违约 ⇒ 判不了,不是静默通过) | ✅ |
| I-15 错误**带证据 + 分类** | `load-unknown-top-level-section` / `runtime-missing-step-request` / `unknown-target-structured-error` / `m2-override-unknown-quantity` / `m2-override-bad-key` / `m2-override-unknown-target` / `m2-override-bad-value` / `m2-variant-id-required` / `m2-duplicate-variant-id` / **`load-duplicate-pair-quantity`** / **`app-hybrid-methods-boundary`** / **`runtime-non-finite-write-rejected`** / **`runtime-non-finite-not-swallowed-by-aggregate`** / **`runtime-envelope-is-always-valid-json`** | ✅ |
| I-16 事件流**只追加**;快照按策略 | `state-events-append-only` / `state-snapshot-follows-policy` | ✅ |

> **M2 补的映射**:批量台账是**新的产物**(索引)⇒ 落在不变量 16(产物格式固定)与
> 不变量 9(三态与失败分类 —— "未判到"与"不成立"必须分开)上:
> `m2-budget-exhausted-items-are-unjudged` · `m2-ledger-has-no-aggregate-verdict`。
>
> **I-11 / I-12 / I-13 仍未覆盖**:它们依赖**切分器**与**通信点**(M3/M5),
> 本轮只把**前提**守住(覆盖不改变读写集 ⇒ 依赖图可复用)。
>
> **M2-D 补的映射**(能力对账 + 演练集,**框架一行没改** ⇒ 不变量的落地情况**逐条不变**,
> 新增的是**覆盖面**):`app-friction-memory-relation-state` · `app-friction-memory-sweep` ·
> `app-temporal-criterion-final` · `app-temporal-criterion-worst` · `app-multirate-step-plan` ·
> `app-reconnect-relation-reappears` · `app-hybrid-methods-boundary` · `load-duplicate-pair-quantity`
> —— 逐条的落点见 [`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md) §1 的「证据」列
> 与 [`../../docs/USAGE.md`](../../docs/USAGE.md) §9。
>
> **走查手册轮补的映射**(主线场景可运行化 + 走查手册:**不改六类/三动作/四槽、不新增不变量** ——
> 只是**把两个主线场景真的跑起来** + **新增 3 条外部行为**(行为库变多,框架一行没改)
> ⇒ 不变量的落地情况**逐条不变**,新增的是**覆盖面**):
> `app-assembly-bolted-plates`(落 I-7 逐对象一条记录 · I-8 不抽样 · 承诺 3 聚合归调用方 ——
> **主线 A**:20 个面 = 20 条记录;逐面"接触了 + 有受力 + 有摩擦";**状态归属 = 成员对**)
> · `app-radiator-fan-lumped`(落 I-7 · I-8 · 承诺 3 —— **主线 B 粗粒度**:总风量达标,**下限判据**)
> · `app-radiator-fan-fine`(落 I-7 · I-8 · 承诺 3 —— **主线 B 细粒度**:一维平流 + 抽风力 ⇒ 温升判定;
> 第四槽明列**未求值的判据**)
> —— 逐条的落点见 [`../../docs/WALKTHROUGH.md`](../../docs/WALKTHROUGH.md) §7 / §8 / §12。
>
> **M2-E 补的映射**(契约收口 · ADR-0041:**不改六类/三动作/四槽、不新增不变量** ——
> 只是把**数值域**写成契约 + 两处诊断 ⇒ 不变量的落地情况**逐条不变**):
> `runtime-non-finite-write-rejected`(落 I-5 写侧对账 · I-15 错误带证据)·
> `runtime-non-finite-not-swallowed-by-aggregate`(落 I-9 第四槽 · I-14 判不了 ≠ 不成立)·
> `runtime-envelope-is-always-valid-json`(落 I-15 · 产物格式固定)·
> `contact-undeclared-pair-candidate-not-aliased`(落 I-15 · 接触候选的**口径**)——
> 逐条的落点见 [`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md) §4.3
> 与 [`../../docs/USAGE.md`](../../docs/USAGE.md) §4.4 / §8。
>
> **非局部落成轮补的映射**(把 **B-5 的配方①** 从【配方】变成【已实现】:
> **不改六类/三动作/四槽、不新增不变量、不加第四种归属键** ——
> 只是**多一个外部行为** + **一份定义** + **一条用例** ⇒ 不变量的落地情况**逐条不变**):
> `app-radiator-neighbor-heat`(落 **I-7** 逐对象一条记录(2 个邻居对 = 2 条)·
> **I-8** 不抽样 · **承诺 3** 聚合归调用方 —— **主线 B 变体三**:
> 声明期落成的邻居关系 ⇒ 邻座互热 ⇒ 逐对一份 `cross_heat_total`;
> `owner_kind = pair` · `target_id = nbr_01 / nbr_02` 在状态记录里可见)
> —— 逐条的落点见 [`../../docs/WALKTHROUGH.md`](../../docs/WALKTHROUGH.md) §8.6 / §12
> 与 [`../../docs/design/expression-matrix.md`](../../docs/design/expression-matrix.md) §1 的 **B-5 行**。
> ⚠ **本轮没有覆盖到新的不变量**;**配方②** 仍是【配方】 ⇒ 它是 **M3** 的考题。

## §4 两条**验不了**的承诺(写明原因,别假装验了)

| 承诺 | 为什么验不了 | 本轮验了什么 |
|---|---|---|
| #7 排他资源标签『不被切开』 | 『不被切开』要有**切分器**才能验(M3) | 标签能被装载、能进记录、**不带锁语义**(`promise-exclusive-resource-label-accepted`) |
| #8 通信点跨单元交换 | 单单元运行里**没有跨单元交换**(M3/M5) | 前提:状态**按量可寻址** + 交换回执**逐量**(`state-records-addressable-per-quantity`) |

> 更多见 [`../../conformance/README.md`](../../conformance/README.md) §7。

