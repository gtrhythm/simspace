//! 全部用例(生成器的正文)。
//!
//! 分组口径与覆盖矩阵见 [`../../../../conformance/README.md`](../../../../conformance/README.md) §6。

use super::*;

/// 全部用例。
pub fn build_cases() -> Vec<Json> {
    let mut cases: Vec<Json> = Vec::new();

    // ===== 装载期诊断(16 条) =====

    let mut definition = scenario::make_definition(&Options::default());
    definition.set("unknown_section", jobj! { "x" => i(1) });
    cases.push(case(
        "load-unknown-top-level-section",
        "未知顶层段 ⇒ 装载期就报错(C2-B3 的防回归)",
        jobj! { "definition" => definition },
        load_error("UNKNOWN_TOP_LEVEL_SECTION"),
        Some(jobj! {
            "acceptance" => strs(&["M-1/5"]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_unknown_top_level_section_fails_at_load_time",
                "tests/test_loader.py::LoaderTest::test_unknown_top_level_section_is_rejected_at_load_time",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    definition.set("settings", Json::Null);
    if let Some(items) = definition.as_obj_mut() {
        items.retain(|(key, _)| key != "settings");
    }
    cases.push(case(
        "load-missing-settings-section",
        "缺少『设置』段 ⇒ 装载期报错",
        jobj! { "definition" => definition },
        load_error("MISSING_SECTION"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    remove_key(&mut definition, &["settings", "budget"]);
    cases.push(case(
        "load-missing-budget",
        "预算不许有默认值 ⇒ 缺了即报错",
        jobj! { "definition" => definition },
        load_error("MISSING_FIELD"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    remove_key(&mut definition, &["settings", "record_policy"]);
    cases.push(case(
        "load-missing-record-policy",
        "U-4:记录策略**显式必填** ⇒ 缺了即报错(不许写默认值)",
        jobj! { "definition" => definition },
        load_error("MISSING_FIELD"),
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_missing_record_policy_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    remove_key(&mut definition, &["settings", "read_ledger"]);
    cases.push(case(
        "load-missing-read-ledger",
        "U-5:读账阈值**显式必填** ⇒ 缺了即报错(不许写默认值)",
        jobj! { "definition" => definition },
        load_error("MISSING_FIELD"),
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_missing_read_ledger_threshold_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["criteria", "0", "params", "threshold"],
        jobj! {
            "value" => f(1.0),
            "dim" => Json::from_str("N"),
        },
    );
    cases.push(case(
        "load-dimension-mismatch",
        "定义层量纲不匹配 ⇒ 装载期毫秒级报错(SP-28)",
        jobj! { "definition" => definition },
        load_error("DIMENSION_MISMATCH"),
        Some(jobj! {
            "promise" => ints(&[10]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_dimension_mismatch_fails_at_load_time",
                "tests/test_falsify.py::Promise10DimensionTest::test_definition_level_mismatch_fails_at_load_time",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    for member in members_mut(&mut definition) {
        set_in(
            member,
            "vars",
            "cyc_x",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
        set_in(
            member,
            "vars",
            "cyc_y",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
    }
    append_function(
        &mut definition,
        jobj! {
            "id" => Json::from_str("cycle_a"),
            "impl" => ident("conf.setter"),
            "scope" => scope_member(),
            "reads" => quantities(&[("cyc_y", "member")]),
            "writes" => quantities(&[("cyc_x", "member")]),
        },
    );
    append_function(
        &mut definition,
        jobj! {
            "id" => Json::from_str("cycle_b"),
            "impl" => ident("conf.setter"),
            "scope" => scope_member(),
            "reads" => quantities(&[("cyc_x", "member")]),
            "writes" => quantities(&[("cyc_y", "member")]),
        },
    );
    cases.push(case(
        "load-dependency-cycle",
        "读写集成环 ⇒ 装载期报**语义错误**(不得伪装成资源失败)",
        jobj! { "definition" => definition },
        load_error("DEPENDENCY_CYCLE"),
        Some(jobj! {
            "acceptance" => strs(&["M-1/5"]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_dependency_cycle_fails_at_load_time",
                "tests/test_graph.py::GraphTest::test_cycle_is_a_structured_semantic_error",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    append_function(
        &mut definition,
        jobj! {
            "id" => Json::from_str("seat_shift2"),
            "impl" => ident("conf.setter"),
            "scope" => scope_member(),
            "reads" => arr(Vec::new()),
            "writes" => quantities(&[("seat_shift", "member")]),
        },
    );
    cases.push(case(
        "load-duplicate-writer",
        "一个量两个写者 ⇒ 装载期报错(写者唯一)",
        jobj! { "definition" => definition },
        load_error("DUPLICATE_WRITER"),
        Some(jobj! {
            "invariant" => ints(&[1]),
            "promise" => ints(&[1]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_two_writers_for_one_quantity_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    if let Some(member) = members_mut(&mut definition).first_mut() {
        set_in(
            member,
            "vars",
            "orphan",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
    }
    cases.push(case(
        "load-no-writer",
        "成员变量没有写者 ⇒ 装载期报错(不变的量请声明成属性)",
        jobj! { "definition" => definition },
        load_error("NO_WRITER"),
        Some(jobj! {
            "invariant" => ints(&[1]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_variable_without_writer_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    append_function(
        &mut definition,
        jobj! {
            "id" => Json::from_str("attr_writer"),
            "impl" => ident("conf.setter"),
            "scope" => scope_member(),
            "reads" => arr(Vec::new()),
            "writes" => quantities(&[("nominal_gap", "pair")]),
        },
    );
    cases.push(case(
        "load-attribute-write",
        "属性只读 ⇒ 声明写属性即装载期报错",
        jobj! { "definition" => definition },
        load_error("ATTRIBUTE_WRITE"),
        Some(jobj! {
            "invariant" => ints(&[2]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_writing_attribute_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["functions", "0", "reads"],
        quantities(&[("not_declared", "member")]),
    );
    cases.push(case(
        "load-undeclared-read",
        "读集里有没声明的量 ⇒ 装载期报错(读也要声明)",
        jobj! { "definition" => definition },
        load_error("UNDECLARED_READ"),
        Some(jobj! {
            "invariant" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_reading_undeclared_quantity_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["functions", "0", "writes"],
        quantities(&[("not_declared", "member")]),
    );
    cases.push(case(
        "load-undeclared-write",
        "写集里有没声明的量 ⇒ 装载期报错",
        jobj! { "definition" => definition },
        load_error("UNDECLARED_WRITE"),
        Some(jobj! {
            "invariant" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_writing_undeclared_quantity_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "scope", "predicate"],
        jobj! {
            "op" => Json::from_str("eq"),
            "read" => jobj! {
                "name" => Json::from_str("secret"),
                "mode" => Json::from_str("member"),
            },
            "value" => i(1),
        },
    );
    cases.push(case(
        "load-predicate-read-not-declared",
        "谓词读了没声明的量 ⇒ 装载期报错",
        jobj! { "definition" => definition },
        load_error("PREDICATE_READ_NOT_DECLARED"),
        Some(jobj! {
            "invariant" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_predicate_cannot_read_undeclared_quantity",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    if let Some(member) = members_mut(&mut definition).first_mut() {
        set_in(
            member,
            "vars",
            "pair_slot",
            jobj! {
                "dim" => Json::from_str("m"),
                "value" => f(0.0),
                "owner" => jobj! {
                    "pair" => arr(vec![
                        Json::from_str("m0"),
                        Json::from_str("m1"),
                    ]),
                    "id" => Json::from_str("face_x"),
                },
            },
        );
    }
    set_path(
        &mut definition,
        &["functions", "0", "reads"],
        quantities(&[("pair_slot", "pair")]),
    );
    set_path(
        &mut definition,
        &["functions", "0", "scope", "predicate"],
        jobj! {
            "op" => Json::from_str("eq"),
            "read" => jobj! {
                "name" => Json::from_str("pair_slot"),
                "mode" => Json::from_str("pair"),
            },
            "value" => i(1),
        },
    );
    cases.push(case(
        "load-predicate-mode-mismatch",
        "谓词读的归属模式与作用域类别不符 ⇒ 装载期报错",
        jobj! { "definition" => definition },
        load_error("PREDICATE_MODE_MISMATCH"),
        Some(jobj! {
            "invariant" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_predicate_mode_must_match_scope_kind",
            ]),
        }),
        1,
    ));

    // ★ **跨归属模式读**(ADR-0044 §子类 A):member 作用域的函数读 pair 级的量
    //   ⇒ 运行期那个槽全是 `NONE` ⇒ `ext::gather` 填 **0.0** ⇒ 扩展拿到**静默的 0**
    //   ⇒ 判据照样出"成立",**证据是错的**。
    //   ⇒ 现在在**装载期**就报错(单向规则:pair 作用域读 member 级量 = 两片布局,合法)。
    let mut definition = minimal_definition(2, 10, 100, "full");
    if let Some(member) = members_mut(&mut definition).first_mut() {
        set_in(
            member,
            "vars",
            "pair_slot",
            jobj! {
                "dim" => Json::from_str("m"),
                "value" => f(0.0),
                "owner" => jobj! {
                    "pair" => arr(vec![
                        Json::from_str("m0"),
                        Json::from_str("m1"),
                    ]),
                    "id" => Json::from_str("face_x"),
                },
            },
        );
    }
    set_path(
        &mut definition,
        &["functions", "0", "reads"],
        quantities(&[("pair_slot", "pair")]),
    );
    cases.push(case(
        "load-function-read-mode-mismatch",
        "member 作用域的函数读 pair 级的量 ⇒ 装载期报错(不许静默读成 0)",
        jobj! { "definition" => definition },
        load_error("FUNCTION_READ_MODE_MISMATCH"),
        Some(jobj! {
            "invariant" => ints(&[3, 4]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["attributes", "0", "owner"],
        jobj! {
            "pair" => arr(vec![
                Json::from_str("plate_01"),
                Json::from_str("bolt_01"),
            ]),
        },
    );
    cases.push(case(
        "load-pair-without-external-id",
        "成员对必须带**外部给定**的作用对象标识(A20)",
        jobj! { "definition" => definition },
        load_error("MISSING_TARGET_ID"),
        Some(jobj! {
            "invariant" => ints(&[7]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_pair_without_external_id_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    let duplicate = members_mut(&mut definition)[0].clone();
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "members" {
                if let Json::Arr(member_list) = value {
                    member_list.push(duplicate.clone());
                }
            }
        }
    }
    cases.push(case(
        "load-duplicate-member-id",
        "成员 id 重名 ⇒ 装载期报错",
        jobj! { "definition" => definition },
        load_error("DUPLICATE_NAME"),
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_duplicate_member_id_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    remove_key(&mut definition, &["members", "0", "pose"]);
    cases.push(case(
        "load-member-without-pose",
        "成员必须有位姿(即使只是采样点)",
        jobj! { "definition" => definition },
        load_error("MISSING_FIELD"),
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_member_without_pose_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["members", "0", "env_accept"],
        strs(&["not_declared"]),
    );
    cases.push(case(
        "load-unknown-env-assumption",
        "成员接受了未声明的环境假设 ⇒ 装载期报错",
        jobj! { "definition" => definition },
        load_error("UNKNOWN_ENV_ASSUMPTION"),
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_member_accepting_undeclared_env_assumption_is_rejected",
            ]),
        }),
        1,
    ));

    // ★ 外部扩展**没注册** ⇒ 装载期报错(ADR-0043 的另一面:
    //   注册表是**运行时**给的 ⇒ 引用一个没注册的扩展**必须**在装载期就报,
    //   而不是跑到判定期才"判不了")。
    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["settings", "load_time"],
        arr(vec![jobj! {
            "impl" => jobj! {
                "id" => Json::from_str("ext.unregistered"),
                "version" => Json::from_str("1.0"),
            },
            "params" => Json::obj(),
        }]),
    );
    cases.push(case(
        "load-extension-not-registered",
        "装载期扩展**没注册** ⇒ 装载期报错(而不是跑到运行期才判不了)",
        jobj! { "definition" => definition },
        load_error("EXTENSION_NOT_REGISTERED"),
        Some(jobj! {
            "invariant" => ints(&[15]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    for member in members_mut(&mut definition) {
        remove_key(member, &["vars", "slot"]);
        set_in(
            member,
            "vars",
            "x",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
        set_in(
            member,
            "vars",
            "y",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
        set_in(
            member,
            "vars",
            "z",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
    }
    definition.set(
        "functions",
        arr(vec![
            jobj! {
                "id" => Json::from_str("fw"),
                "impl" => ident("conf.setter"),
                "scope" => scope_member(),
                "reads" => arr(Vec::new()),
                "writes" => quantities(&[("x", "member")]),
            },
            jobj! {
                "id" => Json::from_str("f1"),
                "impl" => ident("conf.setter"),
                "scope" => scope_member(),
                "reads" => quantities(&[("x", "member")]),
                "writes" => quantities(&[("y", "member")]),
            },
            jobj! {
                "id" => Json::from_str("f2"),
                "impl" => ident("conf.setter"),
                "scope" => scope_member(),
                "reads" => quantities(&[("x", "member")]),
                "writes" => quantities(&[("z", "member")]),
            },
        ]),
    );
    set_path(
        &mut definition,
        &["criteria", "0", "reads"],
        quantities(&[("y", "member")]),
    );
    cases.push(case(
        "load-layer-conflict",
        "同层两个行为读写集相交 ⇒ 装载期报错(层内不相交是不变量)",
        jobj! { "definition" => definition },
        load_error("LAYER_CONFLICT"),
        Some(jobj! {
            "promise" => ints(&[1]),
            "invariant" => ints(&[3]),
        }),
        1,
    ));

    cases.push(case(
        "load-all-five-sections-accepted",
        "五段(成员/函数/属性/判据/设置)齐全 ⇒ 装载通过",
        jobj! {
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(20),
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_loader.py::LoaderTest::test_all_five_sections_are_accepted",
            ]),
        }),
        1,
    ));

    // ===== M-1 竖切(验收口径) =====

    cases.push(case(
        "m1-20-faces-20-records",
        "M-1 口径 1:20 个接触面 ⇒ **恰好 20 条**四槽判定记录",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "step" => i(1),
            "time" => f(0.1),
            "records_count" => i(20),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(20),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("face_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("gap"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(1e-07),
                        "threshold" => f(0.0005),
                        "margin" => f(0.0004999000000000001),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("m"),
                        "time" => f(0.1),
                    },
                    "dependency" => jobj! {
                        "definition" => Json::from_str("gap_within_tolerance"),
                        "extension" => ident("asm.gap_criterion"),
                        "window" => jobj! {
                            "gap@pair" => jobj! {
                                "mode" => Json::from_str("pair"),
                                "count" => i(1),
                                "entries" => arr(vec![jobj! {
                                    "time" => f(0.1),
                                    "value" => f(1e-07),
                                }]),
                            },
                        },
                    },
                    "uncovered" => jobj! {
                        "boundary" => jobj! { "$len" => i(6) },
                        "unevaluated_criteria" => arr(Vec::new()),
                        "unsatisfied_step_requests" => arr(Vec::new()),
                        "unresolved_contact_events" => arr(Vec::new()),
                    },
                },
                jobj! {
                    "key" => Json::from_str("face_20"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("gap"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(1e-07),
                        "threshold" => f(0.0005),
                        "margin" => f(0.0004999000000000001),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("m"),
                        "time" => f(0.1),
                    },
                },
            ]),
            "summary" => jobj! {
                "status" => Json::from_str("normal"),
                "conclusion_counts" => jobj! {
                    "成立" => i(20),
                    "不成立" => i(0),
                    "判不了" => i(0),
                },
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1/1"]),
            "promise" => ints(&[3, 7]),
            "invariant" => ints(&[6, 7, 8]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_twenty_faces_give_exactly_twenty_records",
                "tests/test_m1.py::M1VerticalSliceTest::test_every_record_has_exactly_four_slots",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-bad-face-only-one-record",
        "M-1 口径 2:1 个面超差 ⇒ **只有那 1 条**不成立,其余 19 条不受影响",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options {
                bad_face: Some(7),
                ..Options::default()
            }),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(1),
            "status" => Json::from_str("normal"),
            "records_count" => i(20),
            "conclusion_counts" => jobj! {
                "成立" => i(19),
                "不成立" => i(1),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("face_07"),
                    "conclusion" => Json::from_str("不成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("gap"),
                        "value" => f(0.0020001),
                        "threshold" => f(0.0005),
                        "margin" => f(-0.0015000999999999999),
                        "margin_saturated" => b(false),
                    },
                },
                jobj! {
                    "key" => Json::from_str("face_06"),
                    "conclusion" => Json::from_str("成立"),
                },
                jobj! {
                    "key" => Json::from_str("face_08"),
                    "conclusion" => Json::from_str("成立"),
                },
            ]),
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1/2"]),
            "promise" => ints(&[3]),
            "invariant" => ints(&[7]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_one_bad_face_only_affects_one_record",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-two-faces-only-one-clamped",
        "M-1 口径 2':两个抓取只夹住一个 ⇒ **另一个必须不成立**(C2-B5 的防回归)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options {
                faces: 2,
                bad_face: Some(2),
                ..Options::default()
            }),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(1),
            "status" => Json::from_str("normal"),
            "records_count" => i(2),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("face_01"),
                    "conclusion" => Json::from_str("成立"),
                },
                jobj! {
                    "key" => Json::from_str("face_02"),
                    "conclusion" => Json::from_str("不成立"),
                },
            ]),
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1/2"]),
            "promise" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_two_grips_clamping_only_one_makes_the_other_fail",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-aggregating-criterion-rejected",
        "M-1 口径 3:判据把 20 个面压成一个数 ⇒ **必须被拒**(C2-B5 的老坑)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options {
                aggregate_criterion: true,
                ..Options::default()
            }),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(20),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(19),
            },
            "failure_codes" => strs(&["CROSS_TARGET_READ"]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("face_01"),
                    "conclusion" => Json::from_str("成立"),
                },
                jobj! {
                    "key" => Json::from_str("face_20"),
                    "conclusion" => Json::from_str("判不了"),
                },
            ]),
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1/3"]),
            "promise" => ints(&[2, 3]),
            "invariant" => ints(&[7]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_aggregating_criterion_is_rejected",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-budget-exhausted-unknown",
        "M-1 口径 4:预算耗尽 ⇒ 结论 = **判不了**、退出码与『不成立』**不同**",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options {
                max_steps: 1,
                ..Options::default()
            }),
            "steps" => i(2),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(3),
            "status" => Json::from_str("budget"),
            "records_count" => i(20),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(0),
                "判不了" => i(20),
            },
            "summary" => jobj! {
                "failure_classes" => jobj! { "resource/BUDGET_STEPS" => i(1) },
            },
            "event_kinds" => jobj! { "$contains" => strs(&["truncation"]) },
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1/4"]),
            "promise" => ints(&[5]),
            "invariant" => ints(&[14]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_budget_exhaustion_gives_unknown_not_failure",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-two-runs-same-execution-order",
        "M-1 口径 6:两次跑同一份定义 ⇒ 执行顺序逐项相同(顺序可复核)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "probes" => strs(&["step_plan"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "execution_order_functions" => strs(&["seat_shift", "preload", "contact_eval", "friction"]),
            "execution_order_length" => i(1000),
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1/6"]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_two_runs_have_the_same_execution_order",
                "tests/test_step.py::StepTest::test_execution_order_is_stable_across_runs",
            ]),
        }),
        2,
    ));

    cases.push(case(
        "m1-execution-order-follows-dependency",
        "M-1 口径 6':执行顺序由读写集决定(写者在前),不是按声明顺序",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "probes" => strs(&["graph"]),
        },
        jobj! {
            "exit_code" => i(0),
            "execution_order_functions" => strs(&["seat_shift", "preload", "contact_eval", "friction"]),
            "probes" => jobj! {
                "graph" => jobj! {
                    "order" => strs(&["seat_shift", "preload", "contact_eval", "friction"]),
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[1]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_execution_order_follows_the_dependency_chain",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-two-criteria-record-count",
        "记录条数 = 判据数 × 作用对象数(聚合归调用方)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options {
                extra_criterion: true,
                ..Options::default()
            }),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(20),
        },
        Some(jobj! {
            "promise" => ints(&[3]),
            "invariant" => ints(&[7, 8]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_record_count_scales_with_criteria_times_objects",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "m1-products-events-snapshot-provenance",
        "一次运行要产出**事件流 / 快照 / 出处 / 摘要**",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records", "step_plan", "snapshots"]),
        },
        jobj! {
            "exit_code" => i(0),
            "events_count" => jobj! { "$gte" => i(1) },
            "provenance" => jobj! {
                "space_id" => jobj! { "$exists" => b(true) },
                "extensions" => jobj! { "$exists" => b(true) },
                "params" => jobj! { "$exists" => b(true) },
                "seed" => jobj! { "$exists" => b(true) },
                "step_sequence" => jobj! { "$exists" => b(true) },
                "record_policy" => jobj! { "$exists" => b(true) },
                "parallel" => jobj! { "$exists" => b(true) },
                "hash" => jobj! { "$exists" => b(true) },
                "params_hash" => jobj! { "$exists" => b(true) },
            },
            "summary" => jobj! {
                "conclusion_counts" => jobj! { "$exists" => b(true) },
                "failure_classes" => jobj! { "$exists" => b(true) },
                "budget_used" => jobj! { "$exists" => b(true) },
                "budget_limits" => jobj! { "$exists" => b(true) },
                "uncovered_count" => jobj! { "$exists" => b(true) },
                "next_hint" => jobj! { "$exists" => b(true) },
                "status" => jobj! { "$exists" => b(true) },
            },
            "probes" => jobj! {
                "step_plan" => jobj! { "$len" => i(1) },
                "snapshots" => jobj! { "$len" => i(1) },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[16]),
            "unit_tests" => strs(&[
                "tests/test_m1.py::M1VerticalSliceTest::test_run_produces_events_snapshot_and_provenance",
                "tests/test_m1.py::M1VerticalSliceTest::test_summary_reports_three_state_counts_and_budget",
            ]),
        }),
        1,
    ));

    // ===== 运行期语义 =====

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.overreach"),
    );
    cases.push(case(
        "runtime-capability-undeclared-read",
        "扩展读了它没声明的量 ⇒ **拿不到**(能力式供给)",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["UNDECLARED_READ"]),
        },
        Some(jobj! {
            "promise" => ints(&[2]),
            "invariant" => ints(&[4, 15]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_capability_supply_blocks_undeclared_read",
                "tests/test_falsify.py::Promise2CapabilityTest::test_extension_cannot_read_undeclared_quantity",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.cross_target"),
    );
    set_path(
        &mut definition,
        &["functions", "0", "reads"],
        quantities(&[("slot", "member")]),
    );
    cases.push(case(
        "runtime-capability-cross-target-read",
        "扩展试图读**别的作用对象**的量 ⇒ **拿不到**",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["CROSS_TARGET_READ"]),
        },
        Some(jobj! {
            "promise" => ints(&[2]),
            "invariant" => ints(&[4]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise2CapabilityTest::test_extension_cannot_read_another_objects_quantity",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.declared_no_write"),
    );
    cases.push(case(
        "runtime-write-not-performed",
        "声明写 X 却没写 ⇒ **写侧对账**报错(沉默失败不行)",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["WRITE_NOT_PERFORMED"]),
        },
        Some(jobj! {
            "invariant" => ints(&[5]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_write_side_reconciliation_catches_missing_write",
            ]),
        }),
        1,
    ));

    // ★ **读侧对账**(ADR-0061):声明读 X 却既不取值也不找槽 ⇒ 红。
    //   写侧是**干净的**(那个扩展把声明写的都写了)⇒ 红的只可能是读侧。
    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.declared_no_read"),
    );
    set_path(
        &mut definition,
        &["functions", "0", "reads"],
        quantities(&[("label", "member")]),
    );
    cases.push(case(
        "runtime-read-not-performed",
        "声明读 X 却既不取值也不找槽 ⇒ **读侧对账**报错(与写侧对偶)",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["READ_NOT_PERFORMED"]),
        },
        Some(jobj! {
            "invariant" => ints(&[5]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_read_side_reconciliation_catches_unused_read",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.undeclared_write"),
    );
    cases.push(case(
        "runtime-undeclared-write",
        "写了没声明的量 ⇒ 结构化错误",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["UNDECLARED_WRITE"]),
        },
        Some(jobj! {
            "invariant" => ints(&[5]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_undeclared_write_is_rejected",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.cross_target_write"),
    );
    cases.push(case(
        "runtime-cross-target-write",
        "写了不属于本次作用对象的量 ⇒ 结构化错误",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["CROSS_TARGET_WRITE"]),
        },
        Some(jobj! { "invariant" => ints(&[5]) }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.crash"),
    );
    cases.push(case(
        "runtime-extension-crash",
        "扩展崩溃 ⇒ **崩溃**分类(语义错误不伪装成资源失败)",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(4),
            "status" => Json::from_str("crash"),
            "failure_codes" => strs(&["EXTENSION_ERROR"]),
            "failure_categories" => strs(&["crash"]),
        },
        Some(jobj! {
            "promise" => ints(&[5]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_extension_crash_is_classified_as_crash",
                "tests/test_falsify.py::Promise5ThreeStatesTest::test_extension_crash_is_crash",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.bad_result"),
    );
    cases.push(case(
        "runtime-bad-extension-result",
        "扩展返回值不是对象 ⇒ 结构化错误",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["BAD_EXTENSION_RESULT"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["criteria", "0", "impl"],
        ident("conf.crash_criterion"),
    );
    cases.push(case(
        "runtime-criterion-error-not-process-failure",
        "判据自身崩了 ⇒ 该条判为 **判不了**、进程**正常退出**(错误是一种状态,不是结论)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(0),
                "判不了" => i(1),
            },
            "failure_codes" => strs(&["CRITERION_ERROR"]),
        },
        Some(jobj! {
            "promise" => ints(&[5]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_criteria.py::CriterionEvaluationTest::test_criterion_error_is_not_a_failure_of_the_process",
                "tests/test_falsify.py::Promise5ThreeStatesTest::test_criterion_error_is_error",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["criteria", "0", "impl"],
        ident("conf.bad_criterion"),
    );
    cases.push(case(
        "runtime-bad-criterion-conclusion",
        "判据返回的结论不合法 ⇒ 结构化错误",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! { "判不了" => i(1) },
            "failure_codes" => strs(&["BAD_CRITERION_RESULT"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["criteria", "0", "impl"],
        ident("conf.no_witness"),
    );
    cases.push(case(
        "runtime-missing-witness",
        "判据没给见证点 ⇒ 结构化错误(结论必须带证据)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! { "判不了" => i(1) },
            "failure_codes" => strs(&["MISSING_WITNESS"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["criteria", "0", "impl"],
        ident("conf.witness_outside"),
    );
    cases.push(case(
        "runtime-witness-outside-reads",
        "见证点引用读集外的量 ⇒ 结构化错误",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! { "判不了" => i(1) },
            "failure_codes" => strs(&["WITNESS_OUTSIDE_READS"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "failure_policy"],
        Json::from_str("continue"),
    );
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.crash"),
    );
    cases.push(case(
        "runtime-failure-policy-continue",
        "失败策略 = continue ⇒ 这一步仍走完(但状态仍要能反映失败)",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(4),
            "status" => Json::from_str("crash"),
            "step" => i(1),
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_failure_policy_continue_keeps_running",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "step_req"],
        jobj! {
            "from" => f(0.0),
            "to" => f(1.0),
            "max_step" => f(0.01),
            "reason" => Json::from_str("要更细"),
        },
    );
    cases.push(case(
        "runtime-step-request-is-upper-bound",
        "步长请求是**上限**:系统可更细、不得更粗",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "probes" => strs(&["step_plan"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "step_plan" => arr(vec![jobj! {
                    "macro_step" => f(0.1),
                    "substep_size" => f(0.01),
                    "substeps" => i(10),
                }]),
            },
        },
        Some(jobj! {
            "invariant" => ints(&[10]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_request_is_an_upper_bound_not_an_exact_value",
                "tests/test_step.py::StepTest::test_finer_substep_is_allowed",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "step_req"],
        jobj! {
            "from" => f(5.0),
            "to" => f(6.0),
            "max_step" => f(0.01),
            "reason" => Json::from_str("区间不覆盖本步"),
        },
    );
    cases.push(case(
        "runtime-step-request-refused-with-reason",
        "步长请求被拒 ⇒ **拒绝并说明原因**(不许静默降级)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "probes" => strs(&["step_plan"]),
        },
        jobj! {
            "exit_code" => i(0),
            "degradations_count" => jobj! { "$gte" => i(1) },
            "probes" => jobj! {
                "step_plan" => arr(vec![jobj! { "refusals" => jobj! { "$len" => i(1) } }]),
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_refused_step_request_is_reported_with_reason",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 2, "full");
    set_path(
        &mut definition,
        &["functions", "0", "step_req"],
        jobj! {
            "from" => f(0.0),
            "to" => f(1.0),
            "max_step" => f(0.001),
            "reason" => Json::from_str("很细"),
        },
    );
    cases.push(case(
        "runtime-substep-budget-refusal-visible",
        "细分次数超预算 ⇒ **按预算尽力而为并把拒绝写进降级**",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "probes" => strs(&["step_plan"]),
        },
        jobj! {
            "exit_code" => i(0),
            "degradations_count" => jobj! { "$gte" => i(1) },
            "probes" => jobj! {
                "step_plan" => arr(vec![jobj! { "substeps" => i(2) }]),
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_substep_budget_refusal_is_visible",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(&mut definition, &["settings", "step_requests"], arr(Vec::new()));
    cases.push(case(
        "runtime-missing-step-request",
        "没有覆盖当前时刻的步长请求 ⇒ 结构化错误",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "error" => jobj! { "code" => Json::from_str("NO_STEP_REQUEST") },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_missing_step_request_is_an_error",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "runtime-scope-frozen-within-step",
        "作用域**步初冻结**:步内的拓扑变化不影响本步的作用对象集合",
        jobj! { "definition" => toggle_definition(2), "steps" => i(1) },
        jobj! {
            "exit_code" => i(0),
            "execution_order_length" => i(4),
            "execution_order_functions" => strs(&["toggle", "work"]),
        },
        Some(jobj! {
            "promise" => ints(&[6]),
            "invariant" => ints(&[10]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_scope_is_frozen_within_the_step",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "runtime-topology-change-next-step",
        "拓扑变化**下一步**才生效(一步延迟)",
        jobj! { "definition" => toggle_definition(2), "steps" => i(2) },
        jobj! {
            "exit_code" => i(0),
            "execution_order_length" => i(6),
        },
        Some(jobj! {
            "promise" => ints(&[6]),
            "invariant" => ints(&[10]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise6ScopeFreezeTest::test_topology_change_takes_effect_next_step",
            ]),
        }),
        1,
    ));

    let mut definition = toggle_definition(2);
    set_path(
        &mut definition,
        &["functions", "1", "step_req"],
        jobj! {
            "from" => f(0.0),
            "to" => f(1.0),
            "max_step" => f(0.01),
            "reason" => Json::from_str("细子步"),
        },
    );
    cases.push(case(
        "runtime-substep-count-does-not-grow",
        "反复连断时步内细分次数**不得增长**(U-7 收口:终止可证)",
        jobj! {
            "definition" => definition,
            "steps" => i(4),
            "probes" => strs(&["step_plan"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "step_plan" => arr(vec![
                    jobj! { "substeps" => i(10) },
                    jobj! { "substeps" => i(10) },
                    jobj! { "substeps" => i(10) },
                    jobj! { "substeps" => i(10) },
                ]),
            },
        },
        Some(jobj! {
            "promise" => ints(&[6]),
            "invariant" => ints(&[10]),
            "unit_tests" => strs(&[
                "tests/test_step.py::StepTest::test_topology_change_does_not_grow_substep_count",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    if let Some(member) = members_mut(&mut definition).first_mut() {
        set_in(
            member,
            "vars",
            "slot",
            jobj! { "dim" => Json::from_str("mm"), "value" => f(0.5) },
        );
    }
    set_path(
        &mut definition,
        &["criteria", "0", "params", "threshold"],
        jobj! {
            "value" => f(0.001),
            "dim" => Json::from_str("m"),
        },
    );
    cases.push(case(
        "runtime-dimension-conversion-same-unit",
        "阈值换算到主读集的单位(m 与 mm 相容但不同单位)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(1),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("m0"),
                "conclusion" => Json::from_str("成立"),
                "witness" => jobj! {
                    "value" => f(1.0),
                    "threshold" => f(1.0),
                    "dimension" => Json::from_str("mm"),
                },
            }]),
        },
        Some(jobj! {
            "promise" => ints(&[10]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise10DimensionTest::test_dimension_conversion_happens_in_the_same_unit",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    for member in members_mut(&mut definition) {
        set_in(
            member,
            "vars",
            "slot",
            jobj! { "dim" => Json::Null, "value" => f(0.0) },
        );
    }
    cases.push(case(
        "runtime-undeclared-dimension-marked",
        "程序内的裸数字 ⇒ 证据里标成『未声明量纲』(SP-28 的另一半)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(1),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("m0"),
                "witness" => jobj! { "dimension" => Json::from_str("未声明量纲") },
            }]),
        },
        Some(jobj! {
            "promise" => ints(&[10]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise10DimensionTest::test_bare_number_inside_the_program_is_marked",
            ]),
        }),
        1,
    ));

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["criteria", "0", "params", "margin_cap"],
        f(0.0001),
    );
    cases.push(case(
        "runtime-margin-saturated",
        "裕度**触顶**必须被标出来(H-3)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(20),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("face_01"),
                "witness" => jobj! {
                    "margin" => f(0.0001),
                    "margin_saturated" => b(true),
                },
            }]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    // ===== 接触 =====

    cases.push(case(
        "contact-candidate-without-bounds",
        "没有自报包围信息的成员**永远进候选**(正确但慢,不能漏)",
        jobj! {
            "definition" => pair_definition(false),
            "steps" => i(1),
            "contacts" => b(true),
            "probes" => strs(&["contacts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "contacts" => jobj! {
                    "candidates" => i(1),
                    "pairs" => jobj! { "$len" => i(1) },
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_contacts.py::ContactTest::test_member_without_bounds_is_always_a_candidate",
            ]),
        }),
        1,
    ));

    let mut definition = pair_definition(true);
    set_path(
        &mut definition,
        &["members", "1", "bounds"],
        jobj! {
            "center" => arr(vec![f(100.0), f(0.0), f(0.0)]),
            "radius" => f(0.1),
        },
    );
    cases.push(case(
        "contact-self-reported-bounds-filter",
        "自报包围信息**起作用**(候选筛选是系统侧的事)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "contacts" => b(true),
            "probes" => strs(&["contacts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "contacts" => jobj! {
                    "candidates" => i(0),
                    "pairs" => jobj! { "$len" => i(0) },
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_contacts.py::ContactTest::test_self_reported_bounds_filter_candidates",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "contact-does-not-write-state",
        "求接触**不写状态**(只读、幂等)",
        jobj! {
            "definition" => pair_definition(true),
            "steps" => i(1),
            "contacts" => b(true),
            "probes" => strs(&["contacts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "contacts" => jobj! {
                    "state_digest_before" => jobj! { "$type" => Json::from_str("string") },
                    "state_digest_after" => jobj! { "$type" => Json::from_str("string") },
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_contacts.py::ContactTest::test_contact_evaluation_does_not_write_state",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "contact-returns-a-set",
        "接触返回**集合**(1:1 与 1:N 同一机制),不是布尔",
        jobj! {
            "definition" => pair_definition(true),
            "steps" => i(1),
            "contacts" => b(true),
            "probes" => strs(&["contacts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "contacts" => jobj! {
                    "pairs" => jobj! { "$len" => i(1) },
                    "witnesses" => jobj! { "$len" => i(1) },
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_contacts.py::ContactTest::test_contact_returns_a_set_not_a_boolean",
            ]),
        }),
        1,
    ));

    let mut definition = pair_definition(true);
    set_path(
        &mut definition,
        &["settings", "contact", "impl"],
        ident("conf.unresolved_contact"),
    );
    cases.push(case(
        "contact-unresolved-event-recorded",
        "未解析的接触事件**必须被记下来**(冲击未解析要写进未覆盖)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "contacts" => b(true),
            "probes" => strs(&["contacts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "contacts" => jobj! { "unresolved" => jobj! { "$len" => i(1) } },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_contacts.py::ContactTest::test_unresolved_contact_event_is_recorded",
            ]),
        }),
        1,
    ));

    let mut definition = pair_definition(true);
    set_path(&mut definition, &["settings", "contact", "reads"], arr(Vec::new()));
    cases.push(case(
        "contact-must-declare-reads",
        "接触定义必须声明它读哪些量(能力式供给)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "contacts" => b(true),
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "error" => jobj! { "code" => Json::from_str("CONTACT_READS_EMPTY") },
        },
        Some(jobj! {
            "invariant" => ints(&[4]),
            "unit_tests" => strs(&[
                "tests/test_contacts.py::ContactTest::test_contact_definition_must_declare_its_reads",
            ]),
        }),
        1,
    ));

    // ===== 状态 =====

    cases.push(case(
        "state-sharded-by-owner",
        "状态**按归属键分片**(通信点逐量交换的前提)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "probes" => strs(&["state_records", "state_shards"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "state_shards" => jobj! {
                    "member_shards" => i(2),
                    "pair_shards" => i(0),
                },
                "state_records" => jobj! { "$len" => i(2) },
            },
        },
        Some(jobj! {
            "promise" => ints(&[8]),
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_state_is_sharded_by_ownership_key",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "state-pair-level-in-own-shard",
        "成员对级的量**单独分片**(A1 的硬上限:关系级历史单独放)",
        jobj! {
            "definition" => pair_definition(true),
            "steps" => i(1),
            "probes" => strs(&["state_records", "state_shards"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "state_shards" => jobj! {
                    "member_shards" => i(2),
                    "pair_shards" => i(1),
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[8]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_pair_level_quantities_live_in_their_own_shards",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "state-records-addressable-per-quantity",
        "分片记录**按量可寻址**(逐量交换 / 对账的前提)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "state_records" => arr(vec![jobj! {
                    "key" => Json::from_str("slot@m0"),
                    "name" => Json::from_str("slot"),
                    "mode" => Json::from_str("member"),
                    "owner" => Json::from_str("m0"),
                    "owner_kind" => Json::from_str("member"),
                    "target_id" => Json::from_str("m0"),
                    "value" => f(1.0),
                    "dim" => Json::from_str("m"),
                    "writer" => Json::Null,
                    "keep" => Json::Null,
                }]),
            },
        },
        Some(jobj! {
            "promise" => ints(&[8]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_records_are_addressable_per_quantity",
                "tests/test_falsify.py::Promise8CommPointTest::test_state_is_addressable_per_quantity",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "state-snapshot-follows-policy",
        "快照**按记录策略**来(U-4:策略必须显式必填且真的生效)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "probes" => strs(&["state_records", "snapshots"]),
        },
        jobj! {
            "exit_code" => i(0),
            "snapshots_count" => jobj! { "$gte" => i(1) },
        },
        Some(jobj! {
            "invariant" => ints(&[16]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_snapshot_follows_the_explicit_policy",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "state-sampled-policy-schedule",
        "抽样策略**只在计划内**快照",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "sampled"),
            "steps" => i(2),
            "probes" => strs(&["state_records", "snapshots"]),
        },
        jobj! {
            "exit_code" => i(0),
            "snapshots_count" => jobj! { "$gte" => i(1) },
        },
        Some(jobj! {
            "invariant" => ints(&[16]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_sampled_policy_only_snapshots_on_schedule",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "state-events-append-only",
        "事件流**只追加**(回放/续算不可靠就完了)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(2),
        },
        jobj! {
            "exit_code" => i(0),
            "events_count" => jobj! { "$gte" => i(1) },
            "event_kinds" => jobj! { "$contains" => strs(&["step_begin", "step_end"]) },
        },
        Some(jobj! {
            "invariant" => ints(&[16]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_event_stream_is_append_only",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "state-external-slots-not-part-of-space",
        "外部状态槽**不属于空间**(A9)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "external_slots" => jobj! {
                "rng" => jobj! { "state" => i(7) },
            },
            "probes" => strs(&["external_slots"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "external_slots" => jobj! {
                    "rng" => jobj! { "state" => i(7) },
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_external_state_slots_are_not_part_of_the_space",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "writes"],
        quantities(&[("limit", "member")]),
    );
    cases.push(case(
        "state-attribute-write-rejected",
        "属性能被写 ⇒ 扩展也不行(属性只读);装载期就挡住",
        jobj! { "definition" => definition, "steps" => i(1) },
        load_error("ATTRIBUTE_WRITE"),
        Some(jobj! {
            "invariant" => ints(&[2]),
            "unit_tests" => strs(&[
                "tests/test_state.py::StateStoreTest::test_attribute_write_is_rejected",
            ]),
        }),
        1,
    ));

    // ===== 出处 / 承诺 9 =====

    cases.push(case(
        "provenance-changes-with-params",
        "换参数 ⇒ 出处**必不同**(G-2)",
        jobj! {
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("v_tight"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.0005) },
                },
                jobj! {
                    "id" => Json::from_str("v_loose"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.001) },
                },
            ]),
            "probes" => strs(&["variant_hashes"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "variant_hashes" => jobj! {
                    "distinct_params_hashes" => i(2),
                    "distinct_hashes" => i(2),
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[9]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise9ReproduceTest::test_provenance_changes_with_parameters",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "provenance-stable-for-same-params",
        "同参数 ⇒ 出处**相同**(可复核)",
        jobj! {
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("v_a"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.0005) },
                },
                jobj! {
                    "id" => Json::from_str("v_b"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.0005) },
                },
            ]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "variant_hashes" => jobj! {
                    "distinct_params_hashes" => i(1),
                    "distinct_hashes" => i(1),
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[9]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise9ReproduceTest::test_provenance_is_stable_for_the_same_parameters",
            ]),
        }),
        1,
    ));

    // ===== 依赖图 / 承诺 1 =====

    cases.push(case(
        "graph-same-layer-disjoint-read-write-sets",
        "承诺 1(前提):**同层**两个行为读写集不相交 ⇒ 同层可并行",
        jobj! {
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "probes" => strs(&["graph", "graph_conflicts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "graph" => jobj! {
                    "layers" => arr(vec![
                        strs(&["seat_shift"]),
                        strs(&["preload"]),
                        strs(&["contact_eval"]),
                        strs(&["friction"]),
                    ]),
                    "order" => strs(&["seat_shift", "preload", "contact_eval", "friction"]),
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[1]),
            "invariant" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise1NoRaceTest::test_same_layer_behaviours_have_disjoint_read_write_sets",
                "tests/test_graph.py::GraphTest::test_layer_functions_have_disjoint_read_write_sets",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "graph-conflicting-pairs-reported",
        "冲突对**算得出来**(M3 切分器的依据)",
        jobj! {
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "probes" => strs(&["graph_conflicts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "graph_conflicts" => jobj! { "$len" => i(3) },
            },
        },
        Some(jobj! {
            "promise" => ints(&[1]),
            "unit_tests" => strs(&[
                "tests/test_graph.py::GraphTest::test_conflicting_pairs_are_reported_for_the_splitter",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "graph-mode-level-survives-pair-instances",
        "承诺 1(前提):依赖图建在**模式**上 ⇒ 重连不产生新边(A19)",
        jobj! {
            "definition" => scenario::make_definition(&Options::default()),
            "steps" => i(1),
            "probes" => strs(&["graph"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "graph" => jobj! {
                    "edges" => jobj! {
                        "seat_shift" => strs(&["preload"]),
                        "preload" => strs(&["contact_eval"]),
                        "contact_eval" => strs(&["friction"]),
                        "friction" => arr(Vec::new()),
                    },
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[1]),
            "invariant" => ints(&[3]),
            "unit_tests" => strs(&[
                "tests/test_graph.py::GraphTest::test_mode_level_graph_survives_pair_instances",
            ]),
        }),
        1,
    ));

    // ===== 排他资源标签 / 承诺 7 =====

    let mut definition = scenario::make_definition(&Options::default());
    set_path(
        &mut definition,
        &["functions", "3", "res"],
        Json::from_str("file:shared"),
    );
    cases.push(case(
        "promise-exclusive-resource-label-accepted",
        "承诺 7(部分):排他资源标签**能被装载**、能进记录、**不带锁语义**",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "probes" => strs(&["res_labels"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "res_labels" => jobj! {
                    "friction" => Json::from_str("file:shared"),
                    "preload" => Json::Null,
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[7]),
            "unit_tests" => strs(&[
                "tests/test_falsify.py::Promise7ExclusiveResourceTest::test_label_is_accepted_and_recorded",
                "tests/test_falsify.py::Promise7ExclusiveResourceTest::test_label_carries_no_lock_semantics",
            ]),
        }),
        1,
    ));

    // ===== 装载期扩展 =====

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["settings", "load_time"],
        arr(vec![jobj! {
            "impl" => ident("conf.load_time"),
            "params" => Json::obj(),
        }]),
    );
    cases.push(case(
        "load-time-extension-produces-definition",
        "装载期扩展**产出定义**(成员/属性/变量初值)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "probes" => strs(&["definition_index"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "definition_index" => jobj! {
                    "members" => strs(&["gen_box", "m0", "m1"]),
                },
            },
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    // ===== 性能 =====

    let perf_definition = scenario::make_definition(&Options {
        faces: 50,
        ..Options::default()
    });
    cases.push(case(
        "performance-ns-per-member-step",
        "性能:每成员每步的**实测纳秒数**(预算写死在 ADR-0040,不放水)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => perf_definition.clone(),
            "steps" => i(1),
            "performance" => jobj! { "repeats" => i(5) },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "probes" => jobj! {
                "performance" => jobj! { "$type" => Json::from_str("object") },
                "budgets" => jobj! { "rust_kernel" => f(200.0) },
            },
        },
        Some(jobj! {
            "promise" => ints(&[]),
            "invariant" => ints(&[]),
        }),
        1,
    ));

    cases.push(case(
        "performance-hot-loop-only",
        "性能:**只量子步循环**的探针(把快照/接触/事件剔掉 ⇒ 固定开销与算法成本分开报)",
        jobj! {
            "space_id" => Json::from_str("m1-assembly"),
            "definition" => perf_definition,
            "steps" => i(1),
            "hot_loop" => jobj! { "repeats" => i(5) },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "probes" => jobj! {
                "hot_loop" => jobj! { "$type" => Json::from_str("object") },
            },
        },
        Some(jobj! {
            "promise" => ints(&[]),
            "invariant" => ints(&[]),
        }),
        1,
    ));

    // ===== 应用场景(不是 M-1 专用) =====

    cases.push(case(
        "app-bay-isolation-rotation",
        "**应用场景**:仓储货位的断电轮换 —— 内核不是 M-1 专用;同时把 A-4/A-19 顶出来(作用域**步内冻结** + 拓扑变化**一步延迟**)",
        jobj! {
            "space_id" => Json::from_str("bay-rotation"),
            "definition" => bay_rotation_definition(3),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("bay_isolated"),
                "targets" => strs(&["bay_01", "bay_02", "bay_03", "bay_04"]),
            },
            "probes" => strs(&["state_records", "snapshots"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "time" => f(1.5),
            "step" => i(3),
            "records_count" => i(4),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(4),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&["beat", "claim"]),
            "event_kinds" => strs(&[
                "step_begin", "scope_enter", "step_end", "scope_exit",
                "step_begin", "scope_enter", "scope_enter", "step_end",
                "scope_exit", "scope_exit",
                "step_begin", "scope_enter", "step_end", "scope_exit",
                "judgement", "judgement", "judgement", "judgement",
            ]),
            "snapshots_count" => i(3),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("bay_01"),
                "conclusion" => Json::from_str("成立"),
                "witness" => jobj! {
                    "quantity" => Json::from_str("connected"),
                    "mode" => Json::from_str("member"),
                    "value" => f(0.0),
                    "threshold" => f(0.0),
                    "margin" => f(0.0),
                    "margin_saturated" => b(false),
                    "time" => f(1.5),
                },
            }]),
        },
        Some(jobj! {
            "promise" => ints(&[3, 6]),
            "invariant" => ints(&[7, 8, 10]),
            "acceptance" => strs(&["M-1/6"]),
        }),
        1,
    ));

    cases.push(case(
        "app-tripod-legs-on-ground",
        "**应用场景**:三脚架三条腿落地 —— **复用 M-1 的行为库**(`asm.*` 一行没改),只换**定义 JSON**;拓扑从 M-1 的**匹配**换成**星形**(地面被三条腿共用)",
        jobj! {
            "space_id" => Json::from_str("tripod"),
            "definition" => tripod_definition(3, None),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("foot_settled"),
                "targets" => strs(&["foot_01", "foot_02", "foot_03"]),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(3),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(3),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&["seat_shift", "preload", "contact_eval", "friction"]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("foot_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("gap"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(1e-07),
                        "threshold" => f(0.0005),
                        "margin" => f(0.0004999000000000001),
                        "margin_saturated" => b(false),
                        "time" => f(0.1),
                    },
                },
                jobj! {
                    "key" => Json::from_str("foot_03"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("gap"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(1e-07),
                        "threshold" => f(0.0005),
                        "margin" => f(0.0004999000000000001),
                        "margin_saturated" => b(false),
                        "time" => f(0.1),
                    },
                },
            ]),
        },
        Some(jobj! {
            "promise" => ints(&[3]),
            "invariant" => ints(&[7, 8]),
            "acceptance" => strs(&["M-1/1", "M-1/2"]),
        }),
        1,
    ));

    cases.push(case(
        "app-tripod-one-bad-leg",
        "**应用场景**:三脚架里**一条**腿没坐实 ⇒ **只有那 1 条**不成立(换个领域再验一次 M-1 的验收口径 1)",
        jobj! {
            "space_id" => Json::from_str("tripod"),
            "definition" => tripod_definition(3, Some(2)),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("foot_settled"),
                "targets" => strs(&["foot_01", "foot_02", "foot_03"]),
            },
        },
        jobj! {
            "exit_code" => i(1),
            "status" => Json::from_str("normal"),
            "records_count" => i(3),
            "conclusion_counts" => jobj! {
                "成立" => i(2),
                "不成立" => i(1),
                "判不了" => i(0),
            },
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("foot_02"),
                "conclusion" => Json::from_str("不成立"),
                "witness" => jobj! {
                    "quantity" => Json::from_str("gap"),
                    "mode" => Json::from_str("pair"),
                    "value" => f(0.0020001),
                    "threshold" => f(0.0005),
                    "margin" => f(-0.0015000999999999999),
                    "margin_saturated" => b(false),
                    "time" => f(0.1),
                },
            }]),
        },
        Some(jobj! {
            "promise" => ints(&[3]),
            "invariant" => ints(&[7]),
            "acceptance" => strs(&["M-1/2"]),
        }),
        1,
    ));

    // ===== 归属键对不上(诊断必须逐字一致) =====

    // ★ **成员对作用域写成员级量**的两条路(ADR-0046 决策二):
    //   ① 两半里有**拥有**这个量的 ⇒ 写到那一半(合法);
    //   ② 两半都**不拥有** ⇒ 结构化错误 `QUANTITY_NOT_OWNED`(不许静默)。
    //   ⇒ 这里钉的是第 ② 条:`slot` 由**第三个成员 m2** 拥有,m0/m1 都不拥有它。
    let mut wrong_owner = minimal_definition(2, 10, 100, "full");
    if let Some(items) = wrong_owner.get("members").and_then(|m| m.as_arr().cloned()) {
        let mut members = items;
        for member in members.iter_mut() {
            if let Some(Json::Obj(vars)) = member.get("vars").cloned() {
                let mut vars = vars;
                vars.retain(|(key, _)| key != "slot");
                member.set("vars", Json::Obj(vars));
            }
        }
        members.push(jobj! {
            "id" => Json::from_str("m2"),
            "pose" => jobj! {
                "position" => arr(vec![f(2.0), f(0.0), f(0.0)]),
            },
            "env_accept" => strs(&["inertial"]),
            "vars" => jobj! {
                "slot" => jobj! {
                    "dim" => Json::from_str("m"),
                    "value" => f(0.0),
                },
            },
            "attrs" => jobj! {
                "label" => jobj! {
                    "dim" => Json::Null,
                    "value" => Json::from_str("x"),
                    "source" => ident("conf.src"),
                },
            },
        });
        wrong_owner.set("members", Json::Arr(members));
    }
    if let Some(member) = members_mut(&mut wrong_owner).first_mut() {
        set_in(
            member,
            "vars",
            "pair_slot",
            jobj! {
                "dim" => Json::from_str("m"),
                "value" => f(0.0),
                "owner" => jobj! {
                    "pair" => arr(vec![
                        Json::from_str("m0"),
                        Json::from_str("m1"),
                    ]),
                    "id" => Json::from_str("p_x"),
                },
            },
        );
    }
    wrong_owner.set(
        "functions",
        arr(vec![
            jobj! {
                "id" => Json::from_str("pair_writer"),
                "impl" => ident("conf.setter_zero"),
                "scope" => jobj! {
                    "kind" => Json::from_str("pair"),
                    "predicate" => jobj! { "op" => Json::from_str("always") },
                },
                "reads" => arr(Vec::new()),
                "writes" => quantities(&[("pair_slot", "pair")]),
                "time_scope" => Json::from_str("always"),
            },
            jobj! {
                // 成员对作用域里写**成员级**量 ⇒ 归属键对不上
                "id" => Json::from_str("wrong_owner"),
                "impl" => ident("conf.setter"),
                "scope" => jobj! {
                    "kind" => Json::from_str("pair"),
                    "predicate" => jobj! { "op" => Json::from_str("always") },
                },
                "reads" => arr(Vec::new()),
                "writes" => quantities(&[("slot", "member")]),
                "time_scope" => Json::from_str("always"),
            },
        ]),
    );
    wrong_owner.set("criteria", arr(Vec::new()));
    cases.push(case(
        "runtime-write-to-wrong-owner",
        "成员对作用域里写**成员级**量、而这一对的两个成员**都不拥有**它 ⇒ 归属键对不上 ⇒ 结构化错误(不是崩溃、不是静默;**错误明细也必须逐字一致**)",
        jobj! { "definition" => wrong_owner, "steps" => i(1) },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["QUANTITY_NOT_OWNED"]),
            "failure_categories" => strs(&["definition"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    // ① 的对照:两半里**有**人拥有它 ⇒ 写到那一半(ADR-0046 决策二)
    {
        let mut definition = minimal_definition(2, 10, 100, "full");
        // ★ 先把**成员对**建出来(挂一个对级变量)—— 否则 pair 作用域没有任何候选
        if let Some(member) = members_mut(&mut definition).first_mut() {
            set_in(
                member,
                "vars",
                "pair_slot",
                jobj! {
                    "dim" => Json::from_str("m"),
                    "value" => f(0.0),
                    "owner" => jobj! {
                        "pair" => arr(vec![
                            Json::from_str("m0"),
                            Json::from_str("m1"),
                        ]),
                        "id" => Json::from_str("p_x"),
                    },
                },
            );
        }
        definition.set(
            "functions",
            arr(vec![
                // ★ `pair_slot` 的**唯一写者**(成员变量必须有写者)⇒ 先把它写掉
                jobj! {
                    "id" => Json::from_str("pair_writer"),
                    "impl" => ident("conf.setter_zero"),
                    "scope" => jobj! {
                        "kind" => Json::from_str("pair"),
                        "predicate" => jobj! { "op" => Json::from_str("always") },
                    },
                    "reads" => arr(Vec::new()),
                    "writes" => quantities(&[("pair_slot", "pair")]),
                    "time_scope" => Json::from_str("always"),
                },
                jobj! {
                    "id" => Json::from_str("pair_member_writer"),
                    "impl" => ident("conf.setter"),
                    "scope" => jobj! {
                        "kind" => Json::from_str("pair"),
                        "predicate" => jobj! { "op" => Json::from_str("always") },
                    },
                    "reads" => arr(Vec::new()),
                    "writes" => quantities(&[("slot", "member")]),
                    "time_scope" => Json::from_str("always"),
                },
            ]),
        );
        cases.push(case(
            "runtime-write-member-in-pair-scope",
            "成员对作用域里写**成员级**量、而这一对的成员**拥有**它 ⇒ 写到那一半(两片写回)⇒ 不是错误(ADR-0046 决策二)",
            jobj! {
                "definition" => definition,
                "steps" => i(1),
                "probes" => strs(&["state_records"]),
            },
            jobj! {
                "exit_code" => i(0),
                "status" => Json::from_str("normal"),
                "probes" => jobj! {
                    "state_records" => arr(vec![
                        jobj! { "key" => Json::from_str("slot@m0"), "value" => f(1.0) },
                        jobj! { "key" => Json::from_str("slot@m1"), "value" => f(0.0) },
                    ]),
                },
            },
            Some(jobj! { "invariant" => ints(&[15]) }),
            1,
        ));
    }

    // -- 补齐对照表里缺的四个用例 -------------------------------------------

    cases.push(case(
        "judgement-does-not-write-state",
        "出判定**不写状态**(判定是纯读)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0", "m1"]),
            },
            "probes" => strs(&["judgement_digest"]),
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(2),
            "probes" => jobj! {
                "judgement_digest" => jobj! {
                    "before" => jobj! { "$type" => Json::from_str("string") },
                    "after" => jobj! { "$type" => Json::from_str("string") },
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_criteria.py::CriterionEvaluationTest::test_judgement_does_not_write_state",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "criteria" {
                if let Json::Arr(criteria) = value {
                    criteria.push(jobj! {
                        "id" => Json::from_str("other_ok"),
                        "impl" => ident("conf.criterion"),
                        "reads" => quantities(&[("slot", "member")]),
                        "window" => jobj! { "kind" => Json::from_str("final") },
                        "agg" => Json::from_str("last"),
                        "params" => jobj! {
                            "threshold" => jobj! {
                                "value" => f(1.0),
                                "dim" => Json::from_str("m"),
                            },
                        },
                    });
                }
            }
        }
    }
    cases.push(case(
        "unevaluated-criteria-listed",
        "第四槽要**列出未求值的判据**(调用方知道还剩什么没判)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(1),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("m0"),
                "uncovered" => jobj! {
                    "unevaluated_criteria" => strs(&["other_ok"]),
                },
            }]),
        },
        Some(jobj! {
            "invariant" => ints(&[9]),
            "unit_tests" => strs(&[
                "tests/test_criteria.py::CriterionEvaluationTest::test_unevaluated_criteria_are_listed",
            ]),
        }),
        1,
    ));

    cases.push(case(
        "unknown-target-structured-error",
        "判定一个**不存在**的作用对象 ⇒ 结构化错误(标识必须外部给定)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["no_such_target"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "error" => jobj! { "code" => Json::from_str("UNKNOWN_TARGET") },
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_criteria.py::CriterionEvaluationTest::test_unknown_target_is_a_structured_error",
            ]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    for member in members_mut(&mut definition) {
        remove_key(member, &["vars", "slot"]);
        set_in(
            member,
            "vars",
            "y",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
        set_in(
            member,
            "vars",
            "z",
            jobj! { "dim" => Json::from_str("m"), "value" => f(0.0) },
        );
    }
    definition.set(
        "functions",
        arr(vec![
            jobj! {
                "id" => Json::from_str("writes_y"),
                "impl" => ident("conf.setter"),
                "scope" => scope_member(),
                "reads" => arr(Vec::new()),
                "writes" => quantities(&[("y", "member")]),
            },
            jobj! {
                "id" => Json::from_str("writes_z"),
                "impl" => ident("conf.setter"),
                "scope" => scope_member(),
                "reads" => arr(Vec::new()),
                "writes" => quantities(&[("z", "member")]),
            },
        ]),
    );
    set_path(
        &mut definition,
        &["criteria", "0", "reads"],
        quantities(&[("y", "member")]),
    );
    cases.push(case(
        "same-layer-sorted-by-name",
        "同层的两个行为**按名字排序**⇒ 两次跑的顺序逐项相同",
        jobj! { "definition" => definition, "steps" => i(1) },
        jobj! {
            "exit_code" => i(0),
            "execution_order_functions" => strs(&["writes_y", "writes_z"]),
        },
        Some(jobj! {
            "invariant" => ints(&[15]),
            "unit_tests" => strs(&[
                "tests/test_graph.py::GraphTest::test_same_layer_is_sorted_by_function_name",
            ]),
        }),
        1,
    ));

    // ===== M2:装载期参数覆盖 · 批量运行 · 批量台账 =====

    let three_faces = scenario::make_definition(&Options {
        faces: 3,
        ..Options::default()
    });

    cases.push(case(
        "m2-single-variant-no-override",
        "一个变体、零覆盖 ⇒ 批量入口**不改变**单次运行的结果(回归)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![jobj! {
                "id" => Json::from_str("v_base"),
                "params" => Json::obj(),
            }]),
            "probes" => strs(&["ledger"]),
        },
        jobj! {
            "exit_code" => i(0),
            "records_count" => i(3),
            "ledger_rows_count" => i(3),
            "ledger_unjudged_count" => i(0),
            "ledger_variants_count" => i(1),
            "ledger_conclusion_counts" => jobj! { "成立" => i(3) },
            "ledger_rows_have_conclusion_and_ref" => b(true),
            "probes" => jobj! {
                "ledger" => jobj! { "rows" => jobj! { "$len" => i(3) } },
            },
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-override-changes-conclusion",
        "两个变体、覆盖不同 ⇒ 结论**不同**(覆盖真的生效了,不是只进出处)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("v_base"),
                    "params" => Json::obj(),
                },
                jobj! {
                    "id" => Json::from_str("v_loose"),
                    "params" => jobj! { "nominal_gap@pair:face_03" => f(0.002) },
                },
            ]),
            "probes" => strs(&["ledger"]),
        },
        jobj! {
            "exit_code" => i(0),
            "ledger_rows_count" => i(6),
            "ledger_unjudged_count" => i(0),
            "ledger_conclusion_counts" => jobj! {
                "成立" => i(5),
                "不成立" => i(1),
            },
            "probes" => jobj! {
                "ledger" => jobj! { "rows" => jobj! { "$len" => i(6) } },
            },
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let ten_faces = scenario::make_definition(&Options {
        faces: 20,
        ..Options::default()
    });
    let mut variants: Vec<Json> = Vec::new();
    for index in 1..=10 {
        variants.push(jobj! {
            "id" => Json::from_str(&format!("v_{:02}", index)),
            "params" => jobj! {
                format!("nominal_gap@pair:face_{:02}", index) => f(0.002),
            },
        });
    }
    let mut record_counts: Vec<(String, Json)> = Vec::new();
    for index in 1..=10 {
        record_counts.push((format!("v_{:02}", index), i(20)));
    }
    cases.push(case(
        "m2-ten-variants-twenty-faces",
        "十个变体 × 二十个面 ⇒ 台账行数 = 变体数 × 作用对象数;每行有结论 + 记录引用",
        jobj! {
            "definition" => ten_faces,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(variants),
            "probes" => strs(&["ledger"]),
        },
        jobj! {
            "exit_code" => i(0),
            "ledger_rows_count" => i(200),
            "ledger_unjudged_count" => i(0),
            "ledger_variants_count" => i(10),
            "ledger_rows_uniform" => b(true),
            "ledger_rows_have_conclusion_and_ref" => b(true),
            "ledger_record_counts" => Json::Obj(record_counts),
            "probes" => jobj! {
                "ledger" => jobj! { "rows" => jobj! { "$len" => i(200) } },
            },
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut tight = scenario::make_definition(&Options {
        faces: 3,
        ..Options::default()
    });
    set_path(
        &mut tight,
        &["settings", "budget"],
        jobj! {
            "max_steps" => i(0),
            "max_substeps" => i(100),
        },
    );
    cases.push(case(
        "m2-budget-exhausted-items-are-unjudged",
        "预算耗尽 ⇒ 那些项落进 `unjudged`,**不进 conclusion**(未判到 ≠ 不成立)",
        jobj! {
            "definition" => tight,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("v_base"),
                    "params" => Json::obj(),
                },
                jobj! {
                    "id" => Json::from_str("v_loose"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.002) },
                },
            ]),
            "probes" => strs(&["ledger"]),
        },
        jobj! {
            "exit_code" => i(3),
            "status" => Json::from_str("budget"),
            "ledger_rows_count" => i(0),
            "ledger_unjudged_count" => i(6),
            "ledger_conclusion_counts" => Json::obj(),
            "ledger_unjudged_have_no_conclusion" => b(true),
            "ledger_unjudged_uniform" => b(true),
            "ledger_unjudged_keys" => strs(&["criterion", "reason", "record_ref", "target", "variant"]),
            "ledger_unjudged_reasons" => strs(&["运行被截断(预算耗尽):系统没能把这次判定跑完"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-ledger-stable-across-runs",
        "同一批变体跑两遍 ⇒ 台账**逐行相同**(可复核;以后并行化不动输出)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("v_base"),
                    "params" => Json::obj(),
                },
                jobj! {
                    "id" => Json::from_str("v_loose"),
                    "params" => jobj! { "nominal_gap@pair:face_02" => f(0.002) },
                },
            ]),
            "probes" => strs(&["ledger"]),
        },
        jobj! {
            "exit_code" => i(0),
            "ledger_rows_count" => i(6),
            "ledger_conclusion_counts" => jobj! {
                "成立" => i(5),
                "不成立" => i(1),
            },
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        2,
    ));

    cases.push(case(
        "m2-override-changes-provenance",
        "换覆盖 ⇒ 出处必不同(G-2:覆盖值进出处)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("v_a"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.0005) },
                },
                jobj! {
                    "id" => Json::from_str("v_b"),
                    "params" => jobj! { "nominal_gap@pair:face_01" => f(0.002) },
                },
            ]),
            "probes" => strs(&["ledger", "variant_hashes"]),
        },
        jobj! {
            "exit_code" => i(0),
            "ledger_distinct_params_hashes" => i(2),
            "ledger_distinct_hashes" => i(2),
            "probes" => jobj! {
                "variant_hashes" => jobj! {
                    "distinct_params_hashes" => i(2),
                    "distinct_hashes" => i(2),
                },
            },
        },
        Some(jobj! {
            "promise" => ints(&[9]),
            "invariant" => ints(&[15]),
        }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "writes"],
        quantities(&[("limit", "member")]),
    );
    cases.push(case(
        "m2-override-does-not-open-attribute-writes",
        "覆盖了属性**也不许**在运行期写它(属性只读,铁律 2)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "params" => jobj! { "limit@member:m0" => f(2.0) },
        },
        load_error("ATTRIBUTE_WRITE"),
        Some(jobj! { "invariant" => ints(&[2]) }),
        1,
    ));

    cases.push(case(
        "m2-ledger-has-no-aggregate-verdict",
        "台账是**索引,不是总判断** ⇒ 里面没有『存在/不存在/整体合格』这种字段",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![jobj! {
                "id" => Json::from_str("v_base"),
                "params" => Json::obj(),
            }]),
            "probes" => strs(&["ledger"]),
        },
        jobj! {
            "exit_code" => i(0),
            "ledger_top_keys" => strs(&["budget_used", "records", "rows", "unjudged", "variants"]),
            "ledger_row_keys" => strs(&["conclusion", "criterion", "record_ref", "target", "variant"]),
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-variant-id-required",
        "变体的 `id` **必须显式给**(不许自动生成:台账的行要有稳定的名字)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![jobj! { "params" => Json::obj() }]),
            "probes" => strs(&["ledger"]),
        },
        load_error("MISSING_FIELD"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-override-unknown-quantity",
        "覆盖一个**不存在的量** ⇒ 装载期报错(不许静默忽略)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "params" => jobj! { "no_such_quantity@pair:face_01" => f(0.002) },
        },
        load_error("OVERRIDE_UNKNOWN_QUANTITY"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-override-not-attribute",
        "覆盖**成员变量** ⇒ 报错(覆盖只改属性值;参数是属性)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "params" => jobj! { "gap@pair:face_01" => f(0.002) },
        },
        load_error("OVERRIDE_NOT_ATTRIBUTE"),
        Some(jobj! {
            "invariant" => ints(&[2]),
            "invariant_note" => Json::from_str("属性只读 ⇒ 覆盖只能改属性"),
        }),
        1,
    ));

    cases.push(case(
        "m2-top-level-params-override",
        "请求里的 `params` 也是**装载期覆盖** ⇒ 换一组参数,结论真的变",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "params" => jobj! { "nominal_gap@pair:face_03" => f(0.002) },
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(1),
            "records_count" => i(3),
            "conclusion_counts" => jobj! {
                "成立" => i(2),
                "不成立" => i(1),
                "判不了" => i(0),
            },
        },
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-override-bad-key",
        "覆盖键写错(缺归属模式) ⇒ 装载期报错(不许自造语法)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "params" => jobj! { "nominal_gap:face_01" => f(0.002) },
        },
        load_error("OVERRIDE_BAD_KEY"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-override-unknown-target",
        "覆盖一个**不存在的作用对象** ⇒ 装载期报错(标识必须外部给定)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "params" => jobj! { "nominal_gap@pair:no_such_face" => f(0.002) },
        },
        load_error("OVERRIDE_UNKNOWN_TARGET"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-override-bad-value",
        "覆盖值的类型与属性不相容 ⇒ 装载期报错",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "params" => jobj! { "nominal_gap@pair:face_01" => Json::from_str("steel") },
        },
        load_error("OVERRIDE_BAD_VALUE"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-duplicate-variant-id",
        "两个变体用了同一个 `id` ⇒ 报错(台账的行名必须唯一)",
        jobj! {
            "definition" => three_faces.clone(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![
                jobj! { "id" => Json::from_str("v_a"), "params" => Json::obj() },
                jobj! { "id" => Json::from_str("v_a"), "params" => Json::obj() },
            ]),
            "probes" => strs(&["ledger"]),
        },
        load_error("DUPLICATE_NAME"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "m2-batch-unknown-criterion",
        "批量里的判据不存在 ⇒ 结构化错误(不许静默跳过这一批)",
        jobj! {
            "definition" => three_faces,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("no_such_criterion"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![jobj! {
                "id" => Json::from_str("v_base"),
                "params" => Json::obj(),
            }]),
            "probes" => strs(&["ledger"]),
        },
        load_error("UNKNOWN_CRITERION"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    let mut definition = minimal_definition(2, 10, 100, "full");
    for member in members_mut(&mut definition) {
        set_in(
            member,
            "vars",
            "pair_slot",
            jobj! {
                "dim" => Json::from_str("m"),
                "value" => f(0.0),
                "owner" => jobj! {
                    "pair" => arr(vec![
                        Json::from_str("m0"),
                        Json::from_str("m1"),
                    ]),
                    "id" => Json::from_str("face_x"),
                },
            },
        );
    }
    cases.push(case(
        "load-duplicate-pair-quantity",
        "同一个成员对上的成员对级量**声明了两次** ⇒ 装载期报错(不静默取一个)",
        jobj! { "definition" => definition },
        load_error("DUPLICATE_QUANTITY"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    cases.push(case(
        "runtime-bad-judge-targets",
        "不认识的 `targets` 口径 ⇒ 结构化错误(两套实现的**错误信封**逐字一致)",
        jobj! {
            "definition" => minimal_definition(2, 10, 100, "full"),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => Json::from_str("no_such_scope"),
            },
        },
        load_error("BAD_REQUEST"),
        Some(jobj! { "invariant" => ints(&[15]) }),
        1,
    ));

    // ===== M2-D:演练集(5 个真实场景端到端) =====
    //
    // 全部**复用既有行为库**(`asm.*` / `conf.*`)⇒ 框架一行没改。
    // 配方与结论见 docs/design/expression-matrix.md §4.1。

    // -- 场景一:B-2 带记忆的摩擦(关系级内部状态) -------------------------

    cases.push(case(
        "app-friction-memory-relation-state",
        "**应用场景**:带记忆的摩擦 —— 累计滑移是**关系级**状态(归属键 = 成员对);逐副一条记录,状态归属在产物里可见",
        jobj! {
            "space_id" => Json::from_str("friction-memory"),
            "definition" => scenario::friction_memory_definition(&FrictionOptions::default()),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("slip_within_budget"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(3),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(3),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("contact_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("slip"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(3.000000000000001e-05),
                        "threshold" => f(0.0001),
                        "margin" => f(7e-05),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("m"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "slip@pair" => jobj! { "count" => i(1) },
                        },
                    },
                },
            ]),
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "key" => Json::from_str("slip@shoe_01+wheel_01"),
                        "name" => Json::from_str("slip"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("contact_01"),
                        "value" => f(3.000000000000001e-05),
                    },
                ]),
            },
        },
        Some(jobj! {
            "invariant" => ints(&[7, 8]),
            "promise" => ints(&[3]),
        }),
        1,
    ));

    cases.push(case(
        "app-friction-memory-sweep",
        "**应用场景**:带记忆的摩擦 × 参数扫描 —— 换摩擦系数 ⇒ 结论真的变;台账**逐副逐变体**一行一条",
        jobj! {
            "space_id" => Json::from_str("friction-memory"),
            "definition" => scenario::friction_memory_definition(&FrictionOptions::default()),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("mu_not_over_design"),
                "targets" => Json::from_str("all_pairs"),
            },
            "variants" => arr(vec![
                jobj! {
                    "id" => Json::from_str("mu_low"),
                    "params" => jobj! { "target_friction@pair:contact_01" => f(0.2) },
                },
                jobj! {
                    "id" => Json::from_str("mu_high"),
                    "params" => jobj! { "target_friction@pair:contact_02" => f(0.5) },
                },
            ]),
            "probes" => strs(&["ledger", "variant_hashes"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(3),
            "ledger_rows_count" => i(6),
            "ledger_variants_count" => i(2),
            "ledger_unjudged_count" => i(0),
            "ledger_conclusion_counts" => jobj! {
                "成立" => i(5),
                "不成立" => i(1),
            },
            "ledger_distinct_params_hashes" => i(2),
            "ledger_distinct_hashes" => i(2),
            "probes" => jobj! {
                "variant_hashes" => jobj! {
                    "distinct_params_hashes" => i(2),
                    "distinct_hashes" => i(2),
                },
            },
        },
        Some(jobj! {
            "invariant" => ints(&[7, 8]),
            "promise" => ints(&[9]),
        }),
        1,
    ));

    // -- 场景二:E-4 时序判据(取法是定义层的选择) -------------------------

    cases.push(case(
        "app-temporal-criterion-final",
        "**应用场景**:时序判据 —— **只看终态**(`window=final`):同一份状态,取法写在判据里,证书回写实际用到的窗口",
        jobj! {
            "space_id" => Json::from_str("temporal"),
            "definition" => scenario::temporal_criterion_definition(&TemporalOptions::default()),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("final_view"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("m0"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("connected"),
                        "mode" => Json::from_str("member"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "connected@member" => jobj! { "count" => i(1) },
                        },
                    },
                    "uncovered" => jobj! {
                        "unevaluated_criteria" => strs(&["worst_view"]),
                    },
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[6, 9]),
        }),
        1,
    ));

    cases.push(case(
        "app-temporal-criterion-worst",
        "**应用场景**:时序判据 —— **全程最坏**(`window=full` + `agg=max`):同一份定义、换一个取法 ⇒ 结论**不同**(不是求值器的隐含行为)",
        jobj! {
            "space_id" => Json::from_str("temporal"),
            "definition" => scenario::temporal_criterion_definition(&TemporalOptions::default()),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("worst_view"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(1),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(1),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("m0"),
                    "conclusion" => Json::from_str("不成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("connected"),
                        "mode" => Json::from_str("member"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "connected@member" => jobj! { "count" => i(3) },
                        },
                    },
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[6, 9]),
        }),
        1,
    ));

    // -- 场景三:D-3 多速率(靠 step_req + 子步) ----------------------------

    cases.push(case(
        "app-multirate-step-plan",
        "**应用场景**:多速率 —— 快过程声明更细的步长需求,内核据此**细分子步**;两套判据各带自己的窗口",
        jobj! {
            "space_id" => Json::from_str("multirate"),
            "definition" => scenario::multirate_definition(&MultiRateOptions::default()),
            "steps" => i(2),
            "judge" => jobj! {
                "criterion" => Json::from_str("fast_window_ok"),
                "targets" => strs(&["m0"]),
            },
            "probes" => strs(&["step_plan"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("m0"),
                    "conclusion" => Json::from_str("成立"),
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "fast_state@member" => jobj! { "count" => i(1) },
                        },
                    },
                },
            ]),
            "probes" => jobj! {
                "step_plan" => arr(vec![
                    jobj! {
                        "macro_step" => f(0.1),
                        "substep_size" => f(0.005),
                        "substeps" => i(20),
                        "refusals" => arr(Vec::new()),
                    },
                    jobj! {
                        "macro_step" => f(0.1),
                        "substep_size" => f(0.005),
                        "substeps" => i(20),
                        "refusals" => arr(Vec::new()),
                    },
                ]),
            },
        },
        Some(jobj! {
            "invariant" => ints(&[10]),
        }),
        1,
    ));

    // -- 场景四:N-3 拓扑重连(关系"重新出现") ------------------------------

    cases.push(case(
        "app-reconnect-relation-reappears",
        "**应用场景**:拓扑重连 —— 关系**消失之后又重新出现**;重新出现是**运行期事实**,不需要新词汇",
        jobj! {
            "space_id" => Json::from_str("reconnect"),
            "definition" => scenario::reconnect_definition(&ReconnectOptions::default()),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("relation_released"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(2),
            "conclusion_counts" => jobj! {
                "成立" => i(2),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&["grip", "hold"]),
            "execution_order_length" => i(10),
            "execution_order" => arr(vec![
                jobj! {
                    "function" => Json::from_str("grip"),
                    "target" => Json::from_str("grip_01"),
                },
                jobj! {
                    "function" => Json::from_str("grip"),
                    "target" => Json::from_str("grip_02"),
                },
                jobj! {
                    "function" => Json::from_str("hold"),
                    "target" => Json::from_str("grip_01"),
                },
                jobj! {
                    "function" => Json::from_str("hold"),
                    "target" => Json::from_str("grip_02"),
                },
                // 第 2 步:关系**消失** ⇒ `hold` 不在作用域里(不执行)
                jobj! {
                    "function" => Json::from_str("grip"),
                    "target" => Json::from_str("grip_01"),
                },
                jobj! {
                    "function" => Json::from_str("grip"),
                    "target" => Json::from_str("grip_02"),
                },
                // 第 3 步:关系**重新出现** ⇒ `hold` 又执行了
                jobj! {
                    "function" => Json::from_str("grip"),
                    "target" => Json::from_str("grip_01"),
                },
                jobj! {
                    "function" => Json::from_str("grip"),
                    "target" => Json::from_str("grip_02"),
                },
                jobj! {
                    "function" => Json::from_str("hold"),
                    "target" => Json::from_str("grip_01"),
                },
                jobj! {
                    "function" => Json::from_str("hold"),
                    "target" => Json::from_str("grip_02"),
                },
            ]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("grip_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("connected"),
                        "mode" => Json::from_str("pair"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "connected@pair" => jobj! { "count" => i(3) },
                        },
                    },
                },
            ]),
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "key" => Json::from_str("connected@gripper_01+part_01"),
                        "name" => Json::from_str("connected"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("grip_01"),
                    },
                ]),
            },
        },
        Some(jobj! {
            "invariant" => ints(&[7, 10]),
            "promise" => ints(&[6]),
        }),
        1,
    ));

    // -- 场景五:C-3 混合方法(B 档:框架不越界) ----------------------------

    cases.push(case(
        "app-hybrid-methods-boundary",
        "**应用场景**:混合方法(刚体 + 质点 + 有限元同场)—— 跨剖面耦合在**外部**;外部那部分出错 ⇒ **结构化错误**,不是静默通过",
        jobj! {
            "space_id" => Json::from_str("hybrid"),
            "definition" => scenario::hybrid_methods_definition(&HybridOptions::default()),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("profile_ran"),
                "targets" => strs(&["body_01"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(0),
                "判不了" => i(1),
            },
            "failure_codes" => jobj! { "$contains" => strs(&["WRITE_NOT_PERFORMED"]) },
            "failure_categories" => strs(&["definition"]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("body_01"),
                    "conclusion" => Json::from_str("判不了"),
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[5, 15]),
        }),
        1,
    ));

    // ===== M2-E:数值健全性(ADR-0041)· 非局部关系的形态(B-5)============

    // -- 写侧:扩展写 NaN ⇒ 违约 ⇒ 结构化错误 + 那次写不生效 ------------------
    let mut definition = minimal_definition(2, 10, 100, "full");
    set_path(
        &mut definition,
        &["functions", "0", "impl"],
        ident("conf.non_finite"),
    );
    cases.push(case(
        "runtime-non-finite-write-rejected",
        "扩展写 NaN ⇒ **违约**:结构化错误(逐字段钉住)+ 退出码 2 + **那次写不生效**",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "failure_codes" => strs(&["NON_FINITE_VALUE"]),
            "failure_categories" => strs(&["definition"]),
            // **整个错误对象**逐字段钉住(分类/码/位置/原因/见证点/建议/细节)
            "summary" => jobj! {
                "failures" => arr(vec![jobj! {
                    "category" => Json::from_str("definition"),
                    "code" => Json::from_str("NON_FINITE_VALUE"),
                    "location" => Json::from_str("state/slot@member@m0"),
                    "reason" => Json::from_str("扩展写了非有限值:slot@member@m0 = NaN"),
                    "witness" => jobj! {
                        "function" => Json::from_str("setter"),
                        "quantity" => Json::from_str("slot@member"),
                        "owner" => Json::from_str("m0"),
                        "value" => Json::from_str("NaN"),
                    },
                    "suggestion" => Json::from_str(
                        "扩展自己发现数值坏了就返回非 0 状态,不要把非有限值写出来",
                    ),
                    "detail" => jobj! {
                        "function" => Json::from_str("setter"),
                        "quantity" => Json::from_str("slot@member"),
                        "owner" => Json::from_str("m0"),
                        "value" => Json::from_str("NaN"),
                    },
                }]),
            },
            // **那次写没生效**:状态里还是初值(不是 NaN,也不是被悄悄换成的 0)
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "owner" => Json::from_str("m0"),
                        "name" => Json::from_str("slot"),
                        "value" => f(0.0),
                    },
                    jobj! {
                        "owner" => Json::from_str("m1"),
                        "name" => Json::from_str("slot"),
                        "value" => f(0.0),
                    },
                ]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["F-4"]),
            "invariant" => ints(&[15]),
        }),
        1,
    ));

    // -- 聚合侧:判据读到非有限值 ⇒ 判不了(不是"不成立") ----------------------
    let mut definition = minimal_definition(1, 10, 100, "full");
    // 一个**属性**,值大到 mean 一定溢出(1e308 + 1e308 = Inf)
    if let Some(items) = definition.as_obj_mut() {
        for (key, value) in items.iter_mut() {
            if key == "attributes" {
                if let Json::Arr(list) = value {
                    list.push(jobj! {
                        "name" => Json::from_str("big"),
                        "owner" => jobj! { "member" => Json::from_str("m0") },
                        "dim" => Json::from_str("m"),
                        "value" => f(1e308),
                        "source" => ident("conf.src"),
                    });
                }
            }
        }
    }
    // 判据读它:窗口取全程、聚合用 mean ⇒ 聚合结果溢出成非有限数
    set_path(
        &mut definition,
        &["criteria", "0", "reads"],
        quantities(&[("big", "member")]),
    );
    set_path(
        &mut definition,
        &["criteria", "0", "window"],
        jobj! { "kind" => Json::from_str("full") },
    );
    set_path(&mut definition, &["criteria", "0", "agg"], Json::from_str("mean"));
    cases.push(case(
        "runtime-non-finite-not-swallowed-by-aggregate",
        "判据聚合遇到非有限值 ⇒ **判不了**(不是『不成立』);证据里看得出坏的是哪个量",
        jobj! {
            "definition" => definition,
            "steps" => i(2),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(0),
                "判不了" => i(1),
            },
            "failure_codes" => strs(&["NON_FINITE_HISTORY"]),
            "failure_categories" => strs(&["definition"]),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("m0"),
                "conclusion" => Json::from_str("判不了"),
                "uncovered" => jobj! {
                    "unsatisfied_step_requests" => jobj! {
                        "$contains" => strs(&["窗口里有非有限值:big@member@m0 ⇒ 判不了"]),
                    },
                },
            }]),
            "summary" => jobj! {
                "failures" => arr(vec![jobj! {
                    "category" => Json::from_str("definition"),
                    "code" => Json::from_str("NON_FINITE_HISTORY"),
                    "location" => Json::from_str("criteria/slot_ok"),
                    "reason" => Json::from_str(
                        "判据的窗口里有非有限值:big@member@m0 聚合结果不是有限数:Infinity",
                    ),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("big@member"),
                        "owner" => Json::from_str("m0"),
                        "value" => Json::from_str("Infinity"),
                        "agg" => Json::from_str("mean"),
                    },
                    "suggestion" => Json::from_str(
                        "数值故障不是『不成立』:先修好写这个量的扩展,再重判",
                    ),
                    "detail" => jobj! {
                        "criterion" => Json::from_str("slot_ok"),
                        "quantity" => Json::from_str("big@member"),
                        "owner" => Json::from_str("m0"),
                        "agg" => Json::from_str("mean"),
                    },
                }]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["F-4"]),
            "invariant" => ints(&[5, 15]),
        }),
        1,
    ));

    // -- 元用例:信封永远是合法 JSON(不许出现裸 NaN / Infinity) ---------------
    let mut definition = minimal_definition(1, 10, 100, "full");
    // 判据的实现换成"会写非有限值"的那个 ⇒ 它的返回值**不是合法 JSON**
    set_path(
        &mut definition,
        &["criteria", "0", "impl"],
        ident("conf.non_finite_result"),
    );
    cases.push(case(
        "runtime-envelope-is-always-valid-json",
        "**元用例**:信封永远是合法 JSON —— 判据算出的非有限裕度被拒收(没有裸 `NaN` / `Infinity`)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("slot_ok"),
                "targets" => strs(&["m0"]),
            },
            "probes" => strs(&["state_records", "snapshots"]),
        },
        jobj! {
            "exit_code" => i(2),
            "status" => Json::from_str("invalid"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(0),
                "判不了" => i(1),
            },
            "failure_codes" => strs(&["NON_FINITE_RESULT"]),
            "failure_categories" => strs(&["definition"]),
            "records" => arr(vec![jobj! {
                "key" => Json::from_str("m0"),
                "conclusion" => Json::from_str("判不了"),
            }]),
            "summary" => jobj! {
                "failures" => arr(vec![jobj! {
                    "category" => Json::from_str("definition"),
                    "code" => Json::from_str("NON_FINITE_RESULT"),
                    "location" => Json::from_str("criteria/slot_ok"),
                    "reason" => Json::from_str(
                        "判据返回值里有非有限值(不是合法 JSON):JSON 数字不是有限数: NaN",
                    ),
                    "witness" => Json::Null,
                    "suggestion" => Json::from_str(
                        "判据写错了是『错误』,不是『不成立』;数值坏了就返回非 0 状态",
                    ),
                    "detail" => Json::Null,
                }]),
            },
            // 状态与快照里**没有**非有限值(裸字面量会让整份信封读不回来)
            "probes" => jobj! {
                "state_records" => arr(vec![jobj! {
                    "owner" => Json::from_str("m0"),
                    "name" => Json::from_str("slot"),
                    "value" => f(1.0),
                }]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["F-4"]),
            "invariant" => ints(&[15]),
        }),
        1,
    ));

    // -- 接触:没声明的候选对**不许静默别名**到别的对 ------------------------
    let mut definition = pair_definition(true);
    {
        let members = members_mut(&mut definition);
        members.push(jobj! {
            "id" => Json::from_str("m2"),
            "pose" => jobj! {
                "position" => arr(vec![f(2.0), f(0.0), f(0.0)]),
            },
            "env_accept" => strs(&["inertial"]),
            "vars" => jobj! {
                "slot" => jobj! {
                    "dim" => Json::from_str("m"),
                    "value" => f(0.0),
                },
            },
            "bounds" => jobj! {
                "center" => arr(vec![f(0.0), f(0.0), f(0.0)]),
                "radius" => f(0.1),
            },
        });
    }
    cases.push(case(
        "contact-undeclared-pair-candidate-not-aliased",
        "几何上像候选、但**没声明**的成员对**不进候选**(不许静默别名到别的对)",
        jobj! {
            "definition" => definition,
            "steps" => i(1),
            "contacts" => b(true),
            "probes" => strs(&["contacts"]),
        },
        jobj! {
            "exit_code" => i(0),
            "probes" => jobj! {
                "contacts" => jobj! {
                    // 三个几何候选(m0+m1 · m0+m2 · m1+m2)⇒ 只有一个**已声明**
                    "candidates" => i(1),
                    "candidates_skipped" => i(2),
                    "pairs" => jobj! { "$len" => i(1) },
                    "target_ids" => arr(vec![Json::from_str("face_x")]),
                },
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["D-2"]),
            "invariant" => ints(&[15]),
        }),
        1,
    ));

    // ===== 走查手册轮:两个主线场景(拼接装配件 / 散热器 + 风扇) =====

    // -- 主线 A:拼接装配件(逐面:该接触的接触了 · 有受力 · 有摩擦) ----------------

    cases.push(case(
        "app-assembly-bolted-plates",
        "**应用场景(主线 A)**:拼接装配件 —— 板 + 栓 ⇒ 就位微移 → 预紧 → 接触 → 摩擦 ⇒ **逐面**看见『该接触的都接触了 + 有受力 + 有摩擦』;**状态归属 = 成员对**",
        jobj! {
            "space_id" => Json::from_str("assembly-bolted-plates"),
            "definition" => scenario::assembly_bolted_plates_definition(),
            "steps" => i(2),
            "judge" => jobj! {
                "criterion" => Json::from_str("gap_within_tolerance"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(20),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(20),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&[
                "seat_shift", "preload", "contact_eval", "friction",
            ]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("face_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("gap"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(1e-07),
                        "threshold" => f(0.0005),
                        "margin" => f(0.0004999000000000001),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("m"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "gap@pair" => jobj! { "count" => i(1) },
                        },
                    },
                    "uncovered" => jobj! {
                        "unevaluated_criteria" => strs(&["friction_within_design"]),
                    },
                },
            ]),
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "key" => Json::from_str("contact_state@bolt_01+plate_01"),
                        "name" => Json::from_str("contact_state"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("face_01"),
                        "value" => f(1.0),
                    },
                    jobj! {
                        "key" => Json::from_str("normal_force@bolt_01+plate_01"),
                        "name" => Json::from_str("normal_force"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("face_01"),
                        "value" => f(0.09999999999999999),
                    },
                    jobj! {
                        "key" => Json::from_str("friction_coeff@bolt_01+plate_01"),
                        "name" => Json::from_str("friction_coeff"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("face_01"),
                        "value" => f(0.3),
                    },
                    jobj! {
                        "key" => Json::from_str("slip@bolt_01+plate_01"),
                        "name" => Json::from_str("slip"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("face_01"),
                        "value" => f(2.0000000000000005e-05),
                    },
                    jobj! {
                        "key" => Json::from_str("seat_shift@plate_01"),
                        "name" => Json::from_str("seat_shift"),
                        "mode" => Json::from_str("member"),
                        "owner_kind" => Json::from_str("member"),
                        "value" => f(1e-07),
                    },
                ]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["M-1"]),
            "invariant" => ints(&[7, 8]),
            "promise" => ints(&[3]),
        }),
        1,
    ));

    // -- 主线 B:散热器 + 风扇(粗粒度:风扇当整体 + 风道阻力) ---------------------

    cases.push(case(
        "app-radiator-fan-lumped",
        "**应用场景(主线 B · 粗粒度)**:散热器 + 风扇 —— 风扇当**一个成员**(曲线出风量/压升)· 风道当**一对成员**(压降 ⇒ 流量)⇒ 判定『**总风量达标**』(下限判据)",
        jobj! {
            "space_id" => Json::from_str("radiator-fan"),
            "definition" => scenario::radiator_definition(&RadiatorOptions {
                fine: false,
                ..RadiatorOptions::default()
            }),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("airflow_ok"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&["fan_curve", "channel"]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("air_path_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("path_flow"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(0.3),
                        "threshold" => f(0.25),
                        "margin" => f(0.04999999999999999),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("m^3/s"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "path_flow@pair" => jobj! { "count" => i(1) },
                        },
                    },
                },
            ]),
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "key" => Json::from_str("fan_flow@fan_01"),
                        "name" => Json::from_str("fan_flow"),
                        "mode" => Json::from_str("member"),
                        "owner_kind" => Json::from_str("member"),
                        "value" => f(0.3),
                    },
                    jobj! {
                        "key" => Json::from_str("fan_dp@fan_01"),
                        "name" => Json::from_str("fan_dp"),
                        "mode" => Json::from_str("member"),
                        "owner_kind" => Json::from_str("member"),
                        "value" => f(18.0),
                    },
                    jobj! {
                        "key" => Json::from_str("path_flow@core_01+fan_01"),
                        "name" => Json::from_str("path_flow"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("air_path_01"),
                        "value" => f(0.3),
                    },
                    jobj! {
                        "key" => Json::from_str("path_dp@core_01+fan_01"),
                        "name" => Json::from_str("path_dp"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("air_path_01"),
                        "value" => f(18.0),
                    },
                ]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["N-1"]),
            "invariant" => ints(&[7, 8]),
            "promise" => ints(&[3]),
        }),
        1,
    ));

    // -- 主线 B:散热器 + 风扇(细粒度:风扇结构 + 空气流场) -----------------------

    cases.push(case(
        "app-radiator-fan-fine",
        "**应用场景(主线 B · 细粒度)**:散热器 + 风扇 —— 风扇结构 + **空气流场**(一维平流 ⇒ 风速/温升)+ 抽风力(⇒ 叶片受力)⇒ 判定『**温升**在限值内』",
        jobj! {
            "space_id" => Json::from_str("radiator-fan"),
            "definition" => scenario::radiator_definition(&RadiatorOptions {
                fine: true,
                ..RadiatorOptions::default()
            }),
            "steps" => i(10),
            "judge" => jobj! {
                "criterion" => Json::from_str("temp_rise_ok"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&[
                "fan_curve", "channel", "air_flow", "fan_force",
            ]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("air_path_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("temp_rise"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(1.1055831951354314),
                        "threshold" => f(2.0),
                        "margin" => f(0.8944168048645686),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("K"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "temp_rise@pair" => jobj! { "count" => i(1) },
                        },
                    },
                    "uncovered" => jobj! {
                        "unevaluated_criteria" => strs(&["airflow_ok", "thrust_ok"]),
                    },
                },
            ]),
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "key" => Json::from_str("v@core_01+fan_01"),
                        "name" => Json::from_str("v"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("air_path_01"),
                        "value" => f(14.91119206169499),
                    },
                    jobj! {
                        "key" => Json::from_str("blade_load@core_01+fan_01"),
                        "name" => Json::from_str("blade_load"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("air_path_01"),
                        "value" => f(16.008742706454406),
                    },
                    jobj! {
                        "key" => Json::from_str("temp_rise@core_01+fan_01"),
                        "name" => Json::from_str("temp_rise"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("air_path_01"),
                        "value" => f(1.1055831951354314),
                    },
                ]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["N-1", "N-2"]),
            "invariant" => ints(&[7, 8]),
            "promise" => ints(&[3]),
        }),
        1,
    ));

    // -- 主线 B · 变体三:邻座互热(非局部 —— 配方①) ------------------------------

    cases.push(case(
        "app-radiator-neighbor-heat",
        "**应用场景(主线 B · 变体三 · 非局部)**:同一台散热器上的三块邻座散热芯 —— 邻居关系在**装载期**落成**声明的关系对** ⇒ 邻座互热 ⇒ **逐对**一条四槽记录 + **逐对**一份累计(关系级历史)",
        jobj! {
            "space_id" => Json::from_str("radiator-neighbor"),
            "definition" => scenario::radiator_neighbor_definition(),
            "steps" => i(3),
            "judge" => jobj! {
                "criterion" => Json::from_str("cross_heat_within_limit"),
                "targets" => Json::from_str("all_pairs"),
            },
            "probes" => strs(&["state_records"]),
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(2),
            "record_slots" => strs(&["conclusion", "dependency", "uncovered", "witness"]),
            "conclusion_counts" => jobj! {
                "成立" => i(2),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "execution_order_functions" => strs(&["cross_heat"]),
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("nbr_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("cross_heat"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(10.0),
                        "threshold" => f(25.0),
                        "margin" => f(15.0),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("W"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "cross_heat@pair" => jobj! { "count" => i(1) },
                        },
                    },
                },
                jobj! {
                    "key" => Json::from_str("nbr_02"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("cross_heat"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(20.0),
                        "threshold" => f(25.0),
                        "margin" => f(5.0),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("W"),
                    },
                    "dependency" => jobj! {
                        "window" => jobj! {
                            "cross_heat@pair" => jobj! { "count" => i(1) },
                        },
                    },
                },
            ]),
            "probes" => jobj! {
                "state_records" => arr(vec![
                    jobj! {
                        "key" => Json::from_str("cross_heat@core_01+core_02"),
                        "name" => Json::from_str("cross_heat"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("nbr_01"),
                        "value" => f(10.0),
                    },
                    jobj! {
                        "key" => Json::from_str("cross_heat_total@core_01+core_02"),
                        "name" => Json::from_str("cross_heat_total"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("nbr_01"),
                        "value" => f(30.0),
                    },
                    jobj! {
                        "key" => Json::from_str("cross_heat@core_02+core_03"),
                        "name" => Json::from_str("cross_heat"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("nbr_02"),
                        "value" => f(20.0),
                    },
                    jobj! {
                        "key" => Json::from_str("cross_heat_total@core_02+core_03"),
                        "name" => Json::from_str("cross_heat_total"),
                        "mode" => Json::from_str("pair"),
                        "owner_kind" => Json::from_str("pair"),
                        "target_id" => Json::from_str("nbr_02"),
                        "value" => f(60.0),
                    },
                ]),
            },
        },
        Some(jobj! {
            "acceptance" => strs(&["N-4"]),
            "invariant" => ints(&[7, 8]),
            "promise" => ints(&[3]),
        }),
        1,
    ));

    // ===== 声明式公式(X2):材质律作为**函数** =====

    // ★ **三条真材质律**用**声明式公式**承载(ADR-0034 §2"材料…作为里面的函数来存在")。
    //   见证点与**手算逐位相同**:
    //   ① 滤材压降 `k·(v/v_ref)^n` = 30 × (0.9/0.6)^1.7 = 59.76905579745004 Pa
    //   ② 风机自由风量 `φ·u_tip·A` = 0.35 × 12 × 0.01 = 0.041999999999999996 m^3/s
    //   ③ 区域总压降 = ① + `ζ·½·ρ·v²` = 60.352255797450034 Pa
    cases.push(case(
        "app-formula-material-laws",
        "**声明式公式**承载三条真材质律(滤材压降 · 风机自由风量 · 区域收敛)—— 见证点与手算**逐位相同**",
        jobj! {
            "space_id" => Json::from_str("formula-laws"),
            "definition" => scenario::formula_material_laws_definition(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("filter_dp_ok"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("lane_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("filter_dp"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(59.76905579745004),
                        "threshold" => f(100.0),
                        "margin" => f(40.23094420254996),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("Pa"),
                    },
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[4, 15]),
        }),
        1,
    ));

    // ★ **同一个场景、两个实现**:`conf.channel` 与 `conf.formula` 算同一条风道流量律
    //   ⇒ 两个见证点**逐位一致** ⇒ "材质律写成公式"不多也不少。
    cases.push(case(
        "app-formula-channel-equivalent",
        "同一条风道流量律:通用函数 `conf.channel` 与声明式公式 `conf.formula` 的见证点**逐位一致**",
        jobj! {
            "space_id" => Json::from_str("formula-channel"),
            "definition" => scenario::formula_channel_equivalent_definition(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("channel_impl_ok"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("air_path_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("path_flow"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(0.3),
                        "threshold" => f(1.0),
                        "margin" => f(0.7),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("m^3/s"),
                    },
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[4, 15]),
        }),
        1,
    ));

    // ★ **换实现只改 `impl.id` 一行**:见证点随之改变,信封里**看得出用的是哪个实现**。
    cases.push(case(
        "app-formula-swap-implementation",
        "**换实现只改 `impl.id` 一行** ⇒ 见证点随之改变(信封 `provenance.extensions` 看得出用的是哪个实现)",
        jobj! {
            "space_id" => Json::from_str("formula-swap"),
            "definition" => scenario::formula_rounded_material_laws_definition(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("filter_dp_ok"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(1),
                "不成立" => i(0),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("lane_01"),
                    "conclusion" => Json::from_str("成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("filter_dp"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(59.769),
                        "threshold" => f(100.0),
                        "margin" => f(40.231),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("Pa"),
                    },
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[4, 15]),
        }),
        1,
    ));

    // ★ **文本槽"两片布局"保持位置**(ADR-0044 §子类 B 的正例)
    //   成员对作用域读成员级**文本**量(`part_role`);**第一半缺席**。
    //   ⇒ 旧行为:文本缓冲被压缩 ⇒ 第二半的值挪到第一半 ⇒ 扩展读到了**别人的值**
    //     ⇒ 见证点 `preload_force = 0`(错);
    //   ⇒ 新行为:缺席位**留在原位** ⇒ 扩展读到"不匹配" ⇒ 认出"板是第二半"
    //     ⇒ 见证点 `preload_force = 3e6 × 0.001 = 3000`(**对**)。
    cases.push(case(
        "app-text-slot-two-slice-position",
        "文本槽\"两片布局\"**保持位置**:缺席的那一半**不挪位**(扩展不会读到别人的值)",
        jobj! {
            "space_id" => Json::from_str("text-slot"),
            "definition" => scenario::text_slot_two_slice_definition(),
            "steps" => i(1),
            "judge" => jobj! {
                "criterion" => Json::from_str("force_ok"),
                "targets" => Json::from_str("all_pairs"),
            },
        },
        jobj! {
            "exit_code" => i(1),
            "status" => Json::from_str("normal"),
            "records_count" => i(1),
            "conclusion_counts" => jobj! {
                "成立" => i(0),
                "不成立" => i(1),
                "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! {
                    "key" => Json::from_str("p1"),
                    "conclusion" => Json::from_str("不成立"),
                    "witness" => jobj! {
                        "quantity" => Json::from_str("preload_force"),
                        "mode" => Json::from_str("pair"),
                        "value" => f(3000.0),
                        "threshold" => f(2999.0),
                        "margin" => f(-1.0),
                        "margin_saturated" => b(false),
                        "dimension" => Json::from_str("N"),
                    },
                },
            ]),
        },
        Some(jobj! {
            "invariant" => ints(&[4, 15]),
        }),
        1,
    ));


    // ===== 激光雕刻机(主线 C):行为库 `le-v1` =====
    //
    // ★ 这组用例钉住的是**机制**,不是某台机器的某组数字:
    //   * 把**热时间常数**压到 0.1 s ⇒ 0.6 s 内就出现"机器热透"的稳态
    //     (真实机器要几十分钟;机制一样,只是把时间轴压缩了)⇒ 用例跑得快、信封小;
    //   * 阈值一律用**判据里写的那个口径**(0.1 mm / 0.05 mm)。
    let fast_thermal = |value: f64| -> Json { f(value) };
    let laser_definition = || -> Json {
        laser::laser_engraver_definition(&laser::LaserOptions::default())
    };
    // 常规覆盖:细机器 + 丝杠 + 快热
    let base_params = || -> Json {
        jobj! {
            "travel@member:axis_x" => f(0.2),
            "travel@member:axis_y" => f(0.2),
            "travel@member:axis_z" => f(0.1),
            "lead@member:axis_x" => f(0.008),
            "lead@member:axis_y" => f(0.008),
            "lead@member:axis_z" => f(0.008),
            "lead@member:axis_a" => f(0.008),
            "thermal_tau@member:head" => fast_thermal(0.1),
        }
    };
    let axis_targets = || -> Json {
        strs(&["head_x", "head_y", "head_z", "head_a"])
    };
    // ★ **把时间轴压缩**:用例里的步长请求改成 10 ms(默认 2 ms)⇒ 同样的机器时间
    //   只要 1/5 的步数 ⇒ 信封(事件流 + 记录窗口)小 5 倍。
    //   ★ 机制不变:步长只影响积分粒度,不影响误差项与闭环逻辑。
    let coarse_step = |definition: &mut Json| {
        if let Some(requests) = definition
            .get("settings")
            .and_then(|settings| settings.get("step_requests"))
            .and_then(|requests| requests.as_arr())
            .cloned()
        {
            let mut requests = requests;
            for request in requests.iter_mut() {
                request.set("max_step", f(0.01));
            }
            if let Some(settings) = definition.get("settings").cloned() {
                let mut settings = settings;
                settings.set("step_requests", Json::Arr(requests));
                definition.set("settings", settings);
            }
        }
    };
    let laser_definition_coarse = || -> Json {
        let mut definition = laser_definition();
        coarse_step(&mut definition);
        definition
    };

    // ① 闭环:装了投影头 ⇒ 标定把倾斜偏置扣掉 ⇒ 全程误差 ≤ 0.1 mm
    cases.push(case(
        "le-laser-closed-loop",
        "**激光雕刻机**:闭环标定 + 投影头 ⇒ 全程定位误差 ≤ 0.1 mm(逐轴一条四槽记录)",
        jobj! {
            "space_id" => Json::from_str("laser-engraver"),
            "definition" => laser_definition_coarse(),
            "steps" => i(150),
            "params" => base_params(),
            "judge" => jobj! {
                "criterion" => Json::from_str("drift_bounded"),
                "targets" => axis_targets(),
            },
        },
        jobj! {
            "exit_code" => i(0),
            "status" => Json::from_str("normal"),
            "records_count" => i(4),
            "conclusion_counts" => jobj! {
                "成立" => i(4), "不成立" => i(0), "判不了" => i(0),
            },
            "records" => arr(vec![
                jobj! { "key" => Json::from_str("head_x"), "conclusion" => Json::from_str("成立") },
                jobj! { "key" => Json::from_str("head_y"), "conclusion" => Json::from_str("成立") },
                jobj! { "key" => Json::from_str("head_z"), "conclusion" => Json::from_str("成立") },
                jobj! { "key" => Json::from_str("head_a"), "conclusion" => Json::from_str("成立") },
            ]),
        },
        Some(jobj! {
            "acceptance" => strs(&["N-1"]),
            "invariant" => ints(&[6, 7, 8]),
        }),
        1,
    ));

    // ② 拆掉投影头:机器不知道自己歪了 ⇒ 残差里留一个 θ·h ⇒ 超预算
    {
        let mut params = base_params();
        params.set("proj_installed@member:projector", f(0.0));
        cases.push(case(
            "le-laser-without-projector-fails",
            "**激光雕刻机**:拆掉校正投影头 ⇒ 倾斜偏置扣不掉 ⇒ 全程误差超 0.1 mm(判据“不成立”)",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                "steps" => i(150),
                "params" => params,
                "judge" => jobj! {
                    "criterion" => Json::from_str("drift_bounded"),
                    "targets" => axis_targets(),
                },
            },
            jobj! {
                "exit_code" => i(1),
                "status" => Json::from_str("normal"),
                "records_count" => i(4),
                "conclusion_counts" => jobj! {
                    "成立" => i(0), "不成立" => i(4), "判不了" => i(0),
                },
                "records" => arr(vec![
                    jobj! { "key" => Json::from_str("head_x"), "conclusion" => Json::from_str("不成立") },
                    jobj! { "key" => Json::from_str("head_y"), "conclusion" => Json::from_str("不成立") },
                    jobj! { "key" => Json::from_str("head_z"), "conclusion" => Json::from_str("不成立") },
                    jobj! { "key" => Json::from_str("head_a"), "conclusion" => Json::from_str("不成立") },
                ]),
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7, 8]),
            }),
            1,
        ));
    }

    // ③ 大机器开环:不标定 ⇒ 导程误差 + 热漂移累积 ⇒ 超预算
    {
        let mut params = base_params();
        params.set("travel@member:axis_x", f(0.5));
        params.set("travel@member:axis_y", f(0.5));
        params.set("travel@member:axis_z", f(0.5));
        params.set("cal_interval@pair:head_x", f(1000000.0));
        params.set("cal_interval@pair:head_y", f(1000000.0));
        params.set("cal_interval@pair:head_z", f(1000000.0));
        params.set("cal_interval@pair:head_a", f(1000000.0));
        params.set("cal_temp_delta@pair:head_x", f(0.0));
        params.set("cal_temp_delta@pair:head_y", f(0.0));
        params.set("cal_temp_delta@pair:head_z", f(0.0));
        params.set("cal_temp_delta@pair:head_a", f(0.0));
        cases.push(case(
            "le-laser-open-loop-drifts",
            "**激光雕刻机**:大件(500 mm)+ 开环(不标定)⇒ 累积误差超 0.1 mm(判据“不成立”)",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                // ★ 步数比别的多:热漂移正比于**位置**⇒ 轴得先走到远端,误差才够大
                "steps" => i(400),
                "params" => params,
                "judge" => jobj! {
                    "criterion" => Json::from_str("drift_bounded"),
                    "targets" => axis_targets(),
                },
            },
            jobj! {
                "exit_code" => i(1),
                "status" => Json::from_str("normal"),
                "records_count" => i(4),
                // ★ **Z 轴仍然成立**:它只走 10 mm ⇒ 热漂移正比于位置 ⇒ 走得少漂得少
                //   ⇒ 这条对比说明"累积误差"是**行程/时间**的函数,不是机器的宿命。
                "conclusion_counts" => jobj! {
                    "成立" => i(1), "不成立" => i(3), "判不了" => i(0),
                },
                "records" => arr(vec![
                    jobj! { "key" => Json::from_str("head_x"), "conclusion" => Json::from_str("不成立") },
                    jobj! { "key" => Json::from_str("head_y"), "conclusion" => Json::from_str("不成立") },
                    jobj! { "key" => Json::from_str("head_z"), "conclusion" => Json::from_str("成立") },
                    jobj! { "key" => Json::from_str("head_a"), "conclusion" => Json::from_str("不成立") },
                ]),
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7, 8]),
            }),
            1,
        ));
    }

    // ④ 雕刻分辨率:光纤档(光斑 0.05 mm)⇒ ≤ 0.1 mm;355 nm 档(光斑 0.15 mm)⇒ 不成立
    {
        cases.push(case(
            "le-laser-resolution-fiber-0p1mm",
            "**激光雕刻机**:1064 nm 光纤 + F#4 焦镜(标称光斑 0.05 mm)⇒ 雕刻分辨率 ≤ 0.1 mm",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                "steps" => i(60),
                "params" => base_params(),
                "judge" => jobj! {
                    "criterion" => Json::from_str("resolution_ok"),
                    "targets" => strs(&["head_work"]),
                },
            },
            jobj! {
                "exit_code" => i(0),
                "status" => Json::from_str("normal"),
                "records_count" => i(1),
                "conclusion_counts" => jobj! {
                    "成立" => i(1), "不成立" => i(0), "判不了" => i(0),
                },
                "records" => arr(vec![
                    jobj! { "key" => Json::from_str("head_work"), "conclusion" => Json::from_str("成立") },
                ]),
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7]),
            }),
            1,
        ));
    }
    {
        let mut params = base_params();
        params.set("beam_dia@member:head", f(1.5e-4));
        params.set("wavelength@member:head", f(355e-9));
        params.set("focal_len@member:head", f(0.08));
        params.set("laser_power@member:head", f(5.0));
        params.set("feed_rate@member:head", f(0.15));
        cases.push(case(
            "le-laser-resolution-355-cannot",
            "**激光雕刻机**:355 nm DPSS + f=80 mm(标称光斑 0.15 mm)⇒ 雕刻分辨率进不了 0.1 mm(判据“不成立”)",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                "steps" => i(60),
                "params" => params,
                "judge" => jobj! {
                    "criterion" => Json::from_str("resolution_ok"),
                    "targets" => strs(&["head_work"]),
                },
            },
            jobj! {
                "exit_code" => i(1),
                "status" => Json::from_str("normal"),
                "records_count" => i(1),
                "conclusion_counts" => jobj! {
                    "成立" => i(0), "不成立" => i(1), "判不了" => i(0),
                },
                "records" => arr(vec![
                    jobj! { "key" => Json::from_str("head_work"), "conclusion" => Json::from_str("不成立") },
                ]),
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7]),
            }),
            1,
        ));
    }

    // ⑤ 改尺寸:同一份定义,覆盖 travel ⇒ 两台尺寸不同的机器(批量台账)
    {
        let mut small = base_params();
        let mut large = base_params();
        large.set("travel@member:axis_x", f(0.5));
        large.set("travel@member:axis_y", f(0.5));
        large.set("travel@member:axis_z", f(0.5));
        cases.push(case(
            "le-laser-travel-override-two-machines",
            "**激光雕刻机**:同一份定义覆盖 `travel` ⇒ 200 mm 与 500 mm 两台机器(批量台账:两台都成立)",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                "steps" => i(150),
                "judge" => jobj! {
                    "criterion" => Json::from_str("drift_bounded"),
                    "targets" => axis_targets(),
                },
                "variants" => arr(vec![
                    jobj! { "id" => Json::from_str("small-200"), "params" => small },
                    jobj! { "id" => Json::from_str("large-500"), "params" => large },
                ]),
                "probes" => strs(&["ledger"]),
            },
            jobj! {
                "exit_code" => i(0),
                "status" => Json::from_str("normal"),
                "ledger_variants_count" => i(2),
                "ledger_rows_count" => i(8),
                // ★ 台账的结论计数**只出现非零的键** ⇒ 这里只写"成立"
                "ledger_conclusion_counts" => jobj! {
                    "成立" => i(8),
                },
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7, 8]),
            }),
            1,
        ));
    }

    // ⑥ 功率扫描:批量台账里逐档给出切缝(功率 → 能量密度 → 切缝)
    {
        let mut variants: Vec<Json> = Vec::new();
        for (id, power) in [("p2", 2.0), ("p5", 5.0), ("p10", 10.0), ("p15", 15.0)] {
            let mut params = base_params();
            params.set("laser_power@member:head", f(power));
            variants.push(jobj! {
                "id" => Json::from_str(id),
                "params" => params,
            });
        }
        cases.push(case(
            "le-laser-power-scan-ledger",
            "**激光雕刻机**:功率扫描(2/5/10/15 W)⇒ 台账里逐档给出切缝(功率越大切缝越宽)",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                "steps" => i(60),
                "judge" => jobj! {
                    "criterion" => Json::from_str("kerf_ok"),
                    "targets" => strs(&["head_work"]),
                },
                "variants" => Json::Arr(variants),
                "probes" => strs(&["ledger"]),
            },
            jobj! {
                "exit_code" => i(0),
                "status" => Json::from_str("normal"),
                "ledger_variants_count" => i(4),
                "ledger_rows_count" => i(4),
                "ledger_conclusion_counts" => jobj! {
                    "成立" => i(4),
                },
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7]),
            }),
            1,
        ));
    }

    // ⑦ 旋转轴:A 轴用**同一套**行为函数(框架里没有"旋转"这个特殊类别)
    {
        let mut params = base_params();
        params.set("travel@member:axis_a", f(0.3141592653589793));
        cases.push(case(
            "le-laser-rotary-axis-same-behaviour",
            "**激光雕刻机**:A 轴(旋转工作台)用**同一套**行为函数 ⇒ 切向误差判据同样成立",
            jobj! {
                "space_id" => Json::from_str("laser-engraver"),
                "definition" => laser_definition_coarse(),
                "steps" => i(150),
                "params" => params,
                "judge" => jobj! {
                    "criterion" => Json::from_str("drift_bounded"),
                    "targets" => strs(&["head_a"]),
                },
            },
            jobj! {
                "exit_code" => i(0),
                "status" => Json::from_str("normal"),
                "records_count" => i(1),
                "conclusion_counts" => jobj! {
                    "成立" => i(1), "不成立" => i(0), "判不了" => i(0),
                },
                "records" => arr(vec![
                    jobj! { "key" => Json::from_str("head_a"), "conclusion" => Json::from_str("成立") },
                ]),
            },
            Some(jobj! {
                "acceptance" => strs(&["N-1"]),
                "invariant" => ints(&[6, 7, 8]),
            }),
            1,
        ));
    }

    cases
}
