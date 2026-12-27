# app 清单硬编码站点清单(下一轮清单化的开工底稿)

> **状态**:登记稿(2026-12-27 · task-60 续)。**本文是清单,不是决策**——哪些站点值得清单化、
> 什么顺序,待派工时再定。
> ★ **2026-12-27 起,这份清单有了机器可查的版本**:`tools/validate/check_app_gate_coverage.py`
>   扫全仓**按 app 跑**的脚本 ⇒ 判每个脚本的 app 来源(清单化 / 硬编码)⇒ 输出 **app × 脚本 覆盖矩阵**
>   (✓/–)⇒ 两条硬红:① manifest 里的 app **一道门禁都没覆盖** ⇒ 清单在骗人;
>   ② 硬编码门禁列了 **manifest 里没有的 app** ⇒ 两套清单漂移;
>   另**点名(不判红)**:逐 app **字典表**缺 manifest 里的 app ⇒ 「若把它加进这道门禁,运行时会 KeyError」。
>   ⇒ 表落 `docs/design/app-gate-coverage.md`(由总闸刷新)⇒ **本文的人工清单与机器表对照着看**。
> **一句话**:全仓 `grep` "telehand 与 coffee-switch-actuator(与 laser-engraver)同现"的**清单类常量**
> 共 **82 个文件**;其中 **9 处已于 2026-12-27 清单化**(改读 `tools/apps.json`,见
> [goal-ledger-3.md](./goal-ledger-3.md) §3bq),本文登记**其余 73 处**(逐文件 + 示例行号),
> 下一轮按此开工 ⇒ 可检索、不重扫。
> 扫描口径:`grep -rl 'coffee-switch-actuator' tools | xargs grep -l laser-engraver`(2026-12-27 实测)。

## 1 · 已清单化的 9 处(2026-12-27,勿重复改)

`tools/package/order_readiness.py` · `tools/check_manufacturing_parts.sh` ·
`tools/validate/{check_objects,check_dynamic_cad_delivery,fidelity_guard,check_selected_variant,check_request_schema,check_multi_model}.py` ·
`tools/package/sync_export.py`(APPS 与 VIEW_APPS 两处)⇒ 全部改读
[`tools/apps.json`](../../tools/apps.json)(加载器 [`tools/app_registry.py`](../../tools/app_registry.py))。

## 2 · 清单化时的三条纪律(照 §3bq 的口径,别破)

1. **现有 app 的输出逐字节不回退**(改前留基线、改后 diff;注意个别脚本有自己的历史输出顺序,
   如 `check_multi_model.py` 是 telehand→coffee→laser→lab ⇒ 要保留);
2. **对账口径**:清单写了磁盘没有 ⇒ 报红;磁盘上有 app 但清单没列 ⇒ 点名不判红
   (加载器 `tools/app_registry.py::load_app_list`,勿在各脚本里各写一套);
3. **清单从调用方自己的 ROOT 读**(`SIMSPACE_ROOT` 副本可有副本清单)。

## 3 · 其余 73 处(逐文件;示例行号 = 该文件里 telehand 首次出现的行)

| 文件 | 语言 | telehand 出现行(示例) |
|---|---|---|
| `tools/bom-projection/p3-check.sh` | bash | :8 · :36 · :41 |
| `tools/check_all.sh` | bash | :86 · :145 · :158 |
| `tools/check_asset_layer.sh` | bash | :15 · :210 · :267 |
| `tools/check_checks.sh` | bash | :279 · :376 |
| `tools/check_printability.py` | python | :32 |
| `tools/check_tolerance_bands.sh` | bash | :34 · :128 |
| `tools/gen_manufacturing_package.py` | python | :17 · :116 |
| `tools/gen_mesh_parts.py` | python | :775 · :777 · :779 |
| `tools/geo-kernel/p6-check.sh` | bash | :148 · :152 · :153 |
| `tools/geo-kernel/world-check.sh` | bash | :49 |
| `tools/mesh-export/p3-check.sh` | bash | :11 · :34 · :70 |
| `tools/package/apply_fastener_confirmations.py` | python | :27 |
| `tools/package/apply_part_members.py` | python | :19 |
| `tools/package/batch_fill.py` | python | :22 |
| `tools/package/build_objects.py` | python | :18 · :36 · :96 |
| `tools/package/build_order_package.py` | python | :22 |
| `tools/package/build_purchase_order.py` | python | :31 |
| `tools/package/calibrate_shots.py` | python | :19 · :24 |
| `tools/package/check_order_package.py` | python | :22 |
| `tools/package/delivery_overview.py` | python | :15 · :262 · :265 |
| `tools/package/delivery_sheet.py` | python | :17 |
| `tools/package/derive_step_tools.py` | python | :31 |
| `tools/package/derive_variant_parts.py` | python | :32 |
| `tools/package/estimate_print_time.py` | python | :27 |
| `tools/package/export_exploded.py` | python | — |
| `tools/package/export_pipeline.py` | python | — |
| `tools/package/fastener_decision_table.py` | python | :23 |
| `tools/package/fix_material_from_vendor_model.py` | python | :25 |
| `tools/package/gen_acceptance_report.py` | python | :20 |
| `tools/package/gen_fill_checklist.py` | python | :20 |
| `tools/package/gen_gaps.py` | python | :27 |
| `tools/package/gen_part_member_table.py` | python | :28 |
| `tools/package/make_figures.py` | python | :30 · :31 · :52 |
| `tools/package/preorder_audit.py` | python | :18 |
| `tools/package/procurement_checklist.py` | python | :21 |
| `tools/package/refresh_source_hashes.py` | python | :27 |
| `tools/package/register_gauges.py` | python | :13 · :22 |
| `tools/package/rehearsal.py` | python | :34 · :373 · :453 |
| `tools/package/select_variant.py` | python | :37 · :96 · :143 |
| `tools/package/sync_standard_parts.py` | python | :26 |
| `tools/package/torque_plan.py` | python | :23 |
| `tools/package/variant_ownership.py` | python | :24 |
| `tools/package/variant_usage.py` | python | :21 · :68 |
| `tools/process-cards/build_process_cards.py` | python | :410 |
| `tools/process-cards/check_process_cards.sh` | bash | :30 · :171 · :204 |
| `tools/registry/check_registry.sh` | bash | :21 · :118 · :130 |
| `tools/registry/review-build.py` | python | :16 · :19 · :80 |
| `tools/registry/review-check.py` | python | :18 |
| `tools/render_orbit.py` | python | :21 |
| `tools/restore_envelopes.sh` | bash | :17 |
| `tools/validate/audit_single_source.py` | python | :29 |
| `tools/validate/check_assembly_vs_render.py` | python | — |
| `tools/validate/check_cross_channel.py` | python | :236 |
| `tools/validate/check_delivery_assumptions.py` | python | :27 |
| `tools/validate/check_exact_tier.py` | python | :22 |
| `tools/validate/check_geometry_determinism.py` | python | :8 · :25 |
| `tools/validate/check_information_budget.py` | python | :37 |
| `tools/validate/check_manufacturing.py` | python | :25 |
| `tools/validate/check_mesh_format.py` | python | :28 |
| `tools/validate/check_mesh_props.py` | python | :35 |
| `tools/validate/check_part_ownership.py` | python | :24 |
| `tools/validate/check_physical_closure.py` | python | :24 |
| `tools/validate/check_pose_world.py` | python | :26 |
| `tools/validate/check_source_agreement.py` | python | :24 |
| `tools/validate/check_step_assembly.py` | python | :52 |
| `tools/validate/exact-check.sh` | bash | :21 |
| `tools/validate/fit_chain.py` | python | :29 |
| `tools/validate/m5-check.sh` | bash | :4 · :24 · :94 |
| `tools/validate/measure_emission_profiles.py` | python | :19 · :29 |
| `tools/validate/register_part_findings.py` | python | :15 · :26 |
| `tools/validate/resolve_part_ownership.py` | python | :6 · :28 · :39 |
| `tools/validate/tolerance_stackup.py` | python | :36 |
| `tools/validate/validate_external.py` | python | :277 |
## 4 · 诚实边界

1. 行号是**登记时刻快照**(2026-12-27);文件在并行施工中会漂 ⇒ 开工前以当次 grep 重扫为准;
2. "清单类常量"的判定是**启发式**(三台同现 + 含列表/循环形态)⇒ 个别文件可能只是文档注释提到
   app 名,清单化时逐个甄别,不是 73 处全要改;
3. `tools/check_all.sh` 属**总闸编排**(逐行调门禁),它"硬编码"的是**调用清单**不是 app 清单 ⇒
   是否纳入由 Lead 拍板。
