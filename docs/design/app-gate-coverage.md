# app × 门禁 覆盖矩阵

> 生成:`python3 tools/validate/check_app_gate_coverage.py --md <本文件>`
> ✓ = 该门禁覆盖这台 app · – = 不覆盖 · 来源:清单化 = 读 tools/apps.json;硬编码 = 脚本里写死
>
> ★ **覆盖集怎么来的(2026-12-28 起)**:门禁脚本里可以写一行**机器可读的覆盖声明**
>   `COVERS = ["telehand", …]`(就管这几台)或 `COVERS = "清单全集"`(跟清单走)⇒ ⇒ 矩阵按它算。
>   没有声明 ⇒ 按旧规则(清单化 ⇒ 清单全集;硬编码 ⇒ 代码里出现的 app 字面量)。
>   ⇒ **为什么必须显式声明**：「读清单」只说明 **app 名单从哪来**,不说明**这道门禁管哪几台** ⇒
>   ⇒ 一道清单化的门禁若自己只处理四台,矩阵按「清单全集」算就会**虚报覆盖** ⇒ ⇒ 反过来靠
>   「代码里出现过的 app 名」去猜也一样不可靠(实测:`_LEACY_ORDER` 是**排序**用的列表、不是覆盖集)。
>
> ★ **「来源」列说的是「app 清单从哪来」,不是「真跑了没有」** —— 一道门禁可以是「清单化」却**只覆盖清单里的一部分**(例:`tools/validate/check_physical_closure.py` 的**实现覆盖集仍是四台**(它的 `APPS` 是硬编码的),只是**额外**读了清单来把「没覆盖」显示出来 ⇒ ⇒ **真实覆盖情况由各门禁自己打印**(实物闭环对 flap-plane 会打印「⚠ 本门禁**未覆盖**(已登记…)⇒ 不判红」)⇒ ⇒ **矩阵的 ✓ 只表示「清单里含这台 app」** ⇒ ⇒ 真要确认某一台被哪几道门禁管 ⇒ **跑那几道门禁看它自己的输出**。

| 门禁 | 来源 | telehand | coffee-switch-actuator | lab-thermal | laser-engraver | flap-plane | rc-plane |
|---|---|---|---|---|---|---|---|
| `tools/check_asset_layer.sh` | glob 覆盖 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_space_library_reads.py` | glob 覆盖 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/app_registry.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/check_all.sh` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/check_manufacturing_parts.sh` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/check_tolerance_bands.sh` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/gen_manufacturing_package.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/gen_mesh_parts.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/build_objects.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/build_order_package.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/build_purchase_order.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/calibrate_shots.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/check_order_package.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/delivery_overview.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/delivery_sheet.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/derive_variant_parts.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/export_exploded.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/gen_acceptance_report.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/gen_fill_checklist.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/gen_gaps.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/gen_part_member_table.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/make_figures.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/order_readiness.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/package/select_variant.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/sync_export.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/render_orbit.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/screw_feed.py` | 清单化 | – | – | – | ✓ | – | – |
| `tools/validate/audit_single_source.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_assembly_vs_render.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_dynamic_cad_delivery.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_envelope_validity.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_geometry_determinism.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_joint_coverage.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_multi_model.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_objects.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_physical_closure.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_request_schema.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/check_selected_variant.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/fidelity_guard.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/validate/measure_material_conformance.py` | 清单化 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| `tools/authoring/attach_trees.py` | 硬编码 | – | – | ✓ | ✓ | – | – |
| `tools/bom-projection/p3-check.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/build_asset_manifest.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_asset_health.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_asset_manifest.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_backends.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_checks.sh` | 硬编码 | ✓ | ✓ | – | ✓ | – | – |
| `tools/check_goal_ledger.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_material_dsl.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_new_backend.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_parallel.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_pose_handoff.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_printability.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/check_render_quality.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/check_soiling.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/dump_observables.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/dxf-export/p3-check.sh` | 硬编码 | ✓ | ✓ | – | – | – | – |
| `tools/g3_uv_fixture.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/g4_material_fixture.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/g8_ab.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_benchmark_scenes.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_detail_texture.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_env_map.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_mesh_cylinder.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_mesh_lods.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_sample_gltf.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_sample_hdr.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/gen_uv_probe.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/geo-kernel/check_slice.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/geo-kernel/p6-check.sh` | 硬编码 | ✓ | ✓ | – | ✓ | – | – |
| `tools/geo-kernel/world-check.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/import_gltf.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/make_ab_pairs.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/make_soiling_gif.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/mesh-export/p3-check.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/migrate_materials_to_dsl.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/package/apply_fastener_confirmations.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/apply_part_members.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/batch_fill.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/build_dynamic_cad.py` | 硬编码 | – | – | – | – | ✓ | – |
| `tools/package/build_telehand_hand.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/package/build_telehand_worn.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/package/compare_evaluators.py` | 硬编码 | ✓ | ✓ | – | – | – | – |
| `tools/package/derive_step_tools.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/estimate_print_time.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/export_3mf.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/package/export_pipeline.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/fastener_decision_table.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/fix_material_from_vendor_model.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/make_catalog_from_package.py` | 硬编码 | – | – | ✓ | – | – | – |
| `tools/package/mesh_props_export.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/preorder_audit.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/procurement_checklist.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/refresh_source_hashes.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/register_gauges.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/rehearsal.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/run_variant_judgement.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/package/sync_standard_parts.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/torque_plan.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/variant_compare.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/package/variant_ownership.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/variant_usage.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/package/verify_fix_option.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/perf_gate.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/process-cards/build_process_cards.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/process-cards/check_process_cards.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/registry/check_registry.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/registry/review-build.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/registry/review-check.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/render_shots.sh` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/restore_envelopes.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/tree_hashes.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/benchmark_beam_chain.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/validate/benchmark_cs.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/validate/benchmark_dispatch_floor.py` | 硬编码 | ✓ | – | – | ✓ | – | – |
| `tools/validate/benchmark_gate.py` | 硬编码 | – | ✓ | – | ✓ | – | – |
| `tools/validate/benchmark_gear_mesh.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/benchmark_joint.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/benchmark_screw.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/check_assembly_colors.py` | 硬编码 | ✓ | ✓ | – | – | – | – |
| `tools/validate/check_cad_material.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/validate/check_cross_channel.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_delivery_assumptions.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_exact_tier.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_exchange_formats.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/validate/check_information_budget.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_interfaces.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/check_l3_contact.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/check_manufacturing.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_mesh_format.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_mesh_props.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_motion_expectations.py` | 硬编码 | ✓ | – | – | – | ✓ | – |
| `tools/validate/check_part_ownership.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_pose_world.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_run_reproducible.py` | 硬编码 | – | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_source_agreement.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/check_step_assembly.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/colorize_assembly.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/validate/exact-check.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/fidelity_levels.py` | 硬编码 | – | – | – | ✓ | – | – |
| `tools/validate/fit_chain.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/m5-check.sh` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/m5_check.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/validate/measure_emission_profiles.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/mesh_to_assembly_step.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/validate/mesh_to_exact_step.py` | 硬编码 | – | ✓ | – | – | – | – |
| `tools/validate/perf_bill.py` | 硬编码 | ✓ | – | – | ✓ | – | – |
| `tools/validate/register_part_findings.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/resolve_part_ownership.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/step_assembly.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/validate/step_exact.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/step_fingerprint.py` | 硬编码 | ✓ | – | – | – | – | – |
| `tools/validate/tolerance_stackup.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |
| `tools/validate/validate_external.py` | 硬编码 | ✓ | ✓ | ✓ | ✓ | – | – |

## 统计

- **telehand**:覆盖 102 道门禁
- **coffee-switch-actuator**:覆盖 102 道门禁
- **lab-thermal**:覆盖 90 道门禁
- **laser-engraver**:覆盖 133 道门禁
- **flap-plane**:覆盖 27 道门禁
- **rc-plane**:覆盖 25 道门禁
