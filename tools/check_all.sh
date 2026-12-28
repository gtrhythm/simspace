#!/usr/bin/env bash
# 全链总闸门（一条命令看整套系统的健康度）。
#
#   bash tools/check_all.sh            # 跑全部机检
#   bash tools/check_all.sh --quick    # 跳过最慢的几项（精确档/装配层级/外部验证）
#
# 退出码 0 = 全绿；非 0 = 有红项（每项都会打印位置）。
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="$HOME/.cargo/bin:$PATH"
QUICK=0
[[ "${1:-}" == "--quick" ]] && QUICK=1

PASS=0; FAIL=0; declare -a FAILED
LOGDIR=/tmp/check_all_logs
mkdir -p "$LOGDIR"
# ★ 门禁把报告写在 artifacts/ 下 ⇒ **目录必须先在** ⇒ 否则真源/对账类机检会
#   因"目录不存在"报假红(实测:换一条工作区路径跑 ⇒ 12 项红,全是 FileNotFoundError)
#   ⇒ artifacts/ 是**派生产物目录**(不入版本库)⇒ 谁在哪个路径跑闸都先把它建出来
mkdir -p "$ROOT"/artifacts/{benchmark,audit,delivery,order-packages,telehand,lab-thermal,laser-engraver,coffee-switch-actuator,flap-plane} \
         "$ROOT"/artifacts/gear-design-A/profiles "$ROOT"/artifacts/laser-engraver/gear-train-A
run() { # run <名称> <命令...>
  local name="$1"; shift
  local t0=$(date +%s)
  # ★ 每项**各自**留日志(以前全写同一个文件 ⇒ 后一项覆盖前一项 ⇒ 查红项看不到原因)
  local log="$LOGDIR/$(echo "$name" | tr ' /' '__').log"
  if "$@" > "$log" 2>&1; then
    printf "  ✓ %-38s %3ss\n" "$name" "$(( $(date +%s) - t0 ))"
    PASS=$((PASS+1))
  else
    printf "  ✗ %-38s %3ss  (日志:%s)\n" "$name" "$(( $(date +%s) - t0 ))" "$log"
    FAIL=$((FAIL+1)); FAILED+=("$name")
  fi
}

# ★ **仓库冻结**(2026-12-29 r97 实测加):跑批期间**不许有新提交落进来**
#   ⇒ r97 的两个红项(精确档/登记表)根因就是「跑批期间落了三个 README 提交」⇒ 自检 421→429
#      ⇒ 门禁读到半新半旧的世界 ⇒ 重跑全绿 ⇒ 与产品无关
#   ⇒ 这条纪律原来只写在 AGENTS.md 里,没有机器拦 ⇒ 现在机器接管:起跑记 HEAD,收尾核对
GATE_HEAD_FILE="$LOGDIR/.gate_head_start"
git rev-parse HEAD > "$GATE_HEAD_FILE" 2>/dev/null || : > "$GATE_HEAD_FILE"

echo "== 全链总闸门 =="
echo "--- 派生刷新(从真源重算派生文件) ---"
# ★ 派生文件必须**在门禁之前**重算,否则读到的是上一轮的旧值(演练里抓到的假红):
#   torque_plan.json          ← fasteners.json + 目录
#   fastener_bindings.json    ← fastener_confirmations.json(人签字) + torque_plan
run "派生刷新:扭矩+紧固件绑定"   bash -c 'python3 tools/package/torque_plan.py >/dev/null && python3 tools/package/apply_fastener_confirmations.py >/dev/null'
# ★ **先把 release 二进制重建**：门禁里跑的 mesh-export / simspace-kernel / conformance 都是**预编译产物**
#   ⇒ 源码改了而二进制没重建 ⇒ **门禁验的是旧代码**(本轮真踩到：Rust 侧改了,二进制还是昨天的)
# ★ **两个 crate 都要重建**：渲染侧的 `export_pose`/`cprime_*` 在 **renderkit** crate 里
#   ⇒ 只重建 kernel-rs ⇒ 渲染侧的二进制**会留在旧版本** ⇒ 门禁拿旧二进制去跑 ⇒ 假红(本轮真踩到)
run "重建 release 二进制(源码改动必须进二进制)" bash -c 'PATH="$HOME/.cargo/bin:$PATH"; cd kernel-rs && cargo build --release >/dev/null 2>&1 && cd ../renderkit && cargo build --release >/dev/null 2>&1'
echo "--- 几何与资产 ---"
run "资产层 A1–A9"           bash tools/check_asset_layer.sh
run "几何可复现性(头部无日期+哈希对账)" python3 tools/validate/check_geometry_determinism.py
# ★ **定义一致性**(④ 陈旧产物 / ⑦ 导出链路自证)：以前这项**没人跑** ⇒ 它的红没人看见
#   (本轮修掉一个真 bug：它把**信封**也当请求扫 ⇒ 必然 FAIL)
run "定义一致性 definition_check" kernel-rs/target/release/definition_check --space apps/laser-engraver/space/le-engraver.json
# ★ **依赖顺序(2026-12-16 修正)**:装配产物的**生产者必须排在消费者前面**:
#   ① `p3-check` → 产 `artifacts/<app>/csg-tree.json` + `assembly.step`(裸 STEP)
#   ② `m5-check` → 读 csg-tree,产 `assembly-tree.step`(带 XCAF 装配与逐件颜色)
#   ③ 「精确档」回归段里的**外部验证** → 读上面两个产物核「装配子节点数/逐件颜色」
#   ⇒ 原顺序(精确档 → p3-check → m5-check)⇒ 外部验证读到的是**上一轮**的旧产物
#      ⇒ 必然报「产物陈旧」(假红)⇒ 已按依赖链重排。
run "装配投影 p3-check"        bash tools/mesh-export/p3-check.sh
run "装配层级+装配包 G8–G10"    bash tools/validate/m5-check.sh
run "精确档(解析 B-rep)+回归"  bash tools/validate/exact-check.sh
echo "--- 登记与结算 ---"
run "登记表 R1–R8"            bash tools/registry/check_registry.sh
echo "--- 制造包 ---"
run "制造包机检"               bash tools/check_manufacturing_parts.sh
run "打印可行性(封闭/体积/壁厚)"  python3 tools/check_printability.py
run "公差带 T1–T8"            bash tools/check_tolerance_bands.sh
# ★ 公差累积(stack-up):逐配合间隙带之上做蒙特卡洛 + 同轴 RSS ⇒ 机器级上界 + 数据缺口清单
run "公差累积 stack-up(机器级)" python3 tools/validate/tolerance_stackup.py --json artifacts/benchmark/stackup.json
run "工艺卡"                   bash tools/process-cards/check_process_cards.sh
echo "--- 装配与实物闭环 ---"
run "实物闭环 C1–C4"           python3 tools/validate/check_physical_closure.py
run "所选变体判据 C5(+负向测试)" bash -c 'python3 tools/validate/check_selected_variant.py; r1=$?; python3 tools/validate/check_selected_variant.py --selftest; r2=$?; [ $r1 -eq 0 ] && [ $r2 -eq 0 ]'
run "粒度覆盖守卫 G1–G9"        python3 tools/validate/fidelity_guard.py
# ★ R9 运行产物可复现：重跑代表场景 ⇒ 与已落盘的判据产物**逐字段一致**
#   (门禁读的是落盘产物 ⇒ 产物过期就等于"证据失效";这条把"可复现"变成每次都要验的事实)
run "运行产物可复现 R9"           python3 tools/validate/check_run_reproducible.py
# ★ **证据信封有效性**(2026-12-28 新增):① 每份判据信封 status 必须 normal
#   ② results.json 的判据行必须与仓内精简信封**同源**(不许手抄)
#   ⇒ 起因:flap-plane 改造过程中 38 条信封全 invalid,而证据脚本**照样**把「判不了」
#   写进 results.json ⇒ ⇒ **失败是静默的** ⇒ ⇒ 当时只有「所选变体判据 C5」偶然把它报红
#   ⇒ ⇒ ⇒ 把「信封有效性」变成**显式的一条**(别指望运气)。
run "证据信封有效性(有效+同源)"   python3 tools/validate/check_envelope_validity.py
# ★ **关系覆盖度对账**(2026-12-28 新增):关系的三个落点必须互相不矛盾
#   S1 物理侧(空间定义里带 attrs.joint_id 的成员)/ S2 装配侧(design/joints.json)/ S3 登记侧(fidelity.relations)
#   ⇒ 起因:用户问「仿真跑通了,摩擦/配合/不穿模这些关系应该都没问题,为什么还会出现"没有"?」
#   ⇒ ⇒ 实测:四台的关系写在 **fidelity.relations** 里(体例=假定+投影口径)⇒ **仿真不覆盖**
#   ⇒ ⇒ ⇒ 这道门禁把「关系降级为假定」变成**可见且已登记**的状态(不许静默 0)
run "关系覆盖度对账 S1⇄S2⇄S3"    python3 tools/validate/check_joint_coverage.py
# ★ 帧交接面(F1–F5)：仿真的帧必须落成 L1 形状(列式帧体 + 全局索引 + 量字典随文件走)
#   ⇒ 单帧体积降一个量级(实测 14.7 KB ⇒ 1,156 B)、可逆、可随机访问、sidecar 带关系表
run "帧交接面 F1–F5"                bash -c 'python3 tools/validate/check_frame_store.py --envelope apps/laser-engraver/run/out/small.envelope.json'
# ★ 事件流列式化：信封瘦身后的**大头**就是事件流(laser small = 111 万条事件 + 39 万条执行顺序 ≈ 292 MB)
#   ⇒ 列式存储(字典只写一次 + 定长行)⇒ 机检 E1 形状 / E2 体积 / E3 可逆 / E4 随机访问 / E5 清单一致
run "事件存储 E1–E5(列式)" bash -c '
  set -e
  EV=apps/telehand/run/out/A-baseline.tip_force_ok.envelope.json
  rm -rf /tmp/gate_ev
  python3 tools/package/sim_events.py --envelope "$EV" --out /tmp/gate_ev >/dev/null
  python3 tools/validate/check_event_store.py --store /tmp/gate_ev --envelope "$EV"
'
# ★ **L3 接触交叉核对**：内核算出来的接触结果，必须与**按权威公式手算**的一致
#   ⇒ 三段串起来：权威(MDPI/AmesWeb → hertz.rs 单元测试) → 内核扩展 → 信封证据 → 手算复核
run "L3 接触交叉核对 E3x"      python3 tools/validate/check_l3_contact.py --envelope apps/laser-engraver/run/out/contact.envelope.json
# ★ CAD 位姿与仿真一致性(P1–P4)：装配位姿必须真的读自 Run 的量
#   链路：帧存储(L1) ⇒ mesh-export 多姿态位姿表 ⇒ 逐成员核对(末帧关节量 == 仿真末帧值)
run "CAD 位姿一致性 P1–P4" bash -c '
  set -e
  ENV=apps/laser-engraver/run/out/small.envelope.json
  python3 tools/package/sim_frames.py --envelope "$ENV" --out /tmp/gate_frames >/dev/null
  kernel-rs/target/release/mesh-export --space apps/laser-engraver/space/le-engraver.json \
      --map apps/laser-engraver/catalog/visual-map.json --envelope "$ENV" \
      --out /tmp/gate_mesh --assembly-out /tmp/gate_asm --poses 4 --pose-stride 4000 \
      --poses-out /tmp/gate_poses >/dev/null
  python3 tools/validate/check_cad_pose.py --space apps/laser-engraver/space/le-engraver.json \
      --poses /tmp/gate_poses --frames /tmp/gate_frames
'
# ★ 标杆算例:用业界权威值给框架打靶(对不上 ⇒ 红)⇒ 这是"能力/限制"的可复算证据
#   ★ 总闸把行分成两类:**对拍行**(我们的公式 vs 权威值)红 ⇒ 公式错;
#     **判定行**(我们的机器 vs 权威门槛)红 ⇒ 是**发现**,必须已在 app 的 known_uncovered 登记(否则门禁红)
run "标杆算例(齿轮/丝杠/曲柄/凸轮)"  python3 tools/validate/benchmark_gate.py
# ★ 标杆算例的**文档**必须等于脚本输出(手抄的表会开始说谎 ⇒ 机检拦住)
run "标杆算例 · 文档一致性"         python3 tools/validate/benchmark_doc.py --check
# ★ **梁挠曲链**(咖啡机承载结构):闭式 ↔ 数值积分对拍 + **把文档里的数钉住**
#   ⇒ 2026-12-13 落地即抓到布局稿的一处**手算滑差**(导轨力矩项的转角少了 1/2 ⇒ 合计 0.209° 应为 0.275°)
run "梁挠曲链对拍(闭式↔数值积分)"   python3 tools/validate/benchmark_beam_chain.py
# ★ 动态 CAD 产物：多姿态 STEP(逐位姿装配) + GLB 关键帧动画 ⇒ 必须**真的产出且真的在动**
run "动态 CAD 产物 D1–D5" bash -c '
  set -e
  ENV=apps/laser-engraver/run/out/small.envelope.json
  kernel-rs/target/release/mesh-export --space apps/laser-engraver/space/le-engraver.json \
      --map apps/laser-engraver/catalog/visual-map.json --envelope "$ENV" \
      --out /tmp/gate_dcad_mesh --assembly-out /tmp/gate_dcad_asm --poses 3 --pose-stride 8000 \
      --poses-out /tmp/gate_dcad_poses >/dev/null
  python3 tools/package/pose_step.py --tree /tmp/gate_dcad_asm/csg-tree.json \
      --poses /tmp/gate_dcad_poses --assembly /tmp/gate_dcad_asm/assembly.step \
      --out /tmp/gate_dcad_steps >/dev/null
  python3 tools/package/pose_glb.py --meshes /tmp/gate_dcad_mesh --poses /tmp/gate_dcad_poses \
      --map apps/laser-engraver/catalog/visual-map.json \
      --out /tmp/gate_dcad_anim.glb >/dev/null
  python3 tools/validate/check_dynamic_cad.py --steps /tmp/gate_dcad_steps \
      --glb /tmp/gate_dcad_anim.glb --min-poses 3
  # ★ **材质/色彩/细节**(2026-12-13):D1–D5 只验"在动" ⇒ 一个全灰、无材质的 GLB 也能过
  #   ⇒ 补这一道：材质存在 · 颜色≥2 种 · PBR≥2 组 · 细节子节点>0 · STEP 带颜色
  python3 tools/validate/check_cad_material.py --glb /tmp/gate_dcad_anim.glb \
      --step /tmp/gate_dcad_steps/pose_00000.step
'
# ★ **四台设备的动态 CAD 交付包**(D6–D9)：D1–D5 只覆盖 laser ⇒ 交付口径是"每台一套"
#   ⇒ ⇒ 每台都要有包；"在动"按 **app 自己的声明**判(geometry/state/none)⇒ none 必须给逐字理由
run "动态 CAD 交付包 D6–D9(四台)"   python3 tools/validate/check_dynamic_cad_delivery.py
# ★ **请求通道契约**(P-B)：通道名/必填/类型不再靠"事实约定" ⇒ 一份 schema + 一个尺子
run "请求通道契约 R1–R3" python3 tools/validate/check_request_schema.py --json artifacts/benchmark/request-schema.json
# ★ **交付形态**(P-D)：信封只留判据与出处 ⇒ 事件/执行顺序/帧外置成列式存储 + 指针可解析
run "交付形态 R4–R6(信封只留判据与出处)" bash -c '
  set -e
  EV=apps/telehand/run/out/A-baseline.assist_gain_ok.envelope.json
  rm -rf /tmp/gate_delivery
  python3 tools/package/build_delivery.py --envelope "$EV" --out /tmp/gate_delivery >/dev/null
  python3 tools/validate/check_delivery_envelope.py --delivery /tmp/gate_delivery
'
# ★ **件→成员归属的覆盖缺口**(P-E1)：没做完的归属必须**有名字、有数字** ⇒ 不许悄悄变大
run "归属覆盖缺口 P-E1" python3 tools/validate/check_part_ownership.py --json artifacts/benchmark/part-ownership.json
run "真源一致性 P7(双真源对账)"    python3 tools/validate/check_source_agreement.py --json artifacts/benchmark/source-agreement.json
# ★ **下单包哈希必须跟着「精确档」重算**(2026-12-25 实测踩到):精确档这一步会**重生成网格资产**
#   ⇒ ⇒ 下单包里记的上游资产哈希**变陈旧**⇒ ⇒ 「包不是上游那份」红(顺序错,不是真缺陷)
#   ★ **制造清单也要先重算**:下单包记的是「制造清单声明的几何源哈希」⇒ ⇒ 制造清单陈旧 ⇒ 下单包必红
#   ★ **DXF 也要先重算**:钣金件的制造清单记的是 **DXF 展开**的几何源哈希 ⇒ ⇒ 尺寸真源一改 ⇒ DXF 陈旧 ⇒ 清单/下单包双红
run "派生刷新:DXF 展开 + 制造清单 + 下单包(哈希跟着精确档重算)" bash -c '
  kernel-rs/target/release/dxf-export --app telehand --catalog apps/telehand/catalog/parts-made.json --params apps/telehand/catalog/params.json --space apps/telehand/space/telehand.json --old-dir apps/telehand/media/dxf --out artifacts/telehand/dxf >/dev/null 2>&1
  kernel-rs/target/release/dxf-export --app coffee-switch-actuator --catalog apps/coffee-switch-actuator/catalog/parts-made.json --space apps/coffee-switch-actuator/space/cs-actuator.json --old-dir apps/coffee-switch-actuator/media/dxf --out artifacts/coffee-switch-actuator/dxf >/dev/null 2>&1
  # ★★ **装配包也要跟着「精确档」重出**(2026-12-28 实测撞到 ⇒ 与上面「下单包哈希要跟着重算」同一类):
  #   精确档这一步会**重生成网格资产**⇒ ⇒ 而「装配层级+装配包 G8–G10」(m5-check)跑在精确档**之前**
  #   ⇒ ⇒ 它产的 exploded.svg / exploded.manifest.json 用的是**上一轮**的资产
  #   ⇒ ⇒ 后果:① 同一份输入两次跑出**不同字节**(工作树每跑一次闸门就脏一次)
  #             ② 下单包里记的装配包哈希 = **陈旧**的那一份
  #   ⇒ ⇒ 这里在精确档之后**再跑一次装配包** ⇒ ⇒ 装配包用最终资产
  #   ⇒ ⇒ 顺序变成:精确档 → 装配包 → 制造清单 → 下单包 ⇒ ⇒ 下单包记的哈希才是最终那份
  for a in telehand lab-thermal laser-engraver coffee-switch-actuator; do
    case "$a" in
      telehand) sp="telehand.json";;
      lab-thermal) sp="lab-thermal.json";;
      laser-engraver) sp="le-engraver.json";;
      coffee-switch-actuator) sp="cs-actuator.json";;
    esac
    python3 tools/validate/assembly_pack.py "apps/$a" "apps/$a/space/$sp" \
      "artifacts/$a/csg-tree.json" "apps/$a/manufacturing/assembly" >/dev/null 2>&1
  done
  # ★ 制造清单:按**清单**里声明的生成器命令跑(配置数据)⇒ 新 app 入列只改 tools/apps.json
  #   ⇒ 清单里没有生成器的 app(如 flap-plane:制造包是源树冻结副本)⇒ 跳过,不是漏跑
  for a in $(python3 -c "import json;print(\" \".join(json.load(open(\"tools/apps.json\"))[\"apps\"]))"); do
    cmd=$(python3 -c "import json,sys;g=json.load(open(\"tools/apps.json\")).get(\"manufacturing_generator\",{}).get(sys.argv[1]);print(\" \".join(g) if g else \"\")" "$a")
    [ -n "$cmd" ] && $cmd >/dev/null 2>&1
  done
  # ★ 下单包:**所有**在清单里的 app 都重建(纯派生产物)⇒ 新 app 自动入列
  for a in $(python3 -c "import json;print(\" \".join(json.load(open(\"tools/apps.json\"))[\"apps\"]))"); do
    python3 tools/package/build_order_package.py --app "$a" >/dev/null 2>&1
  done
'
run "下单包 O1–O7"             python3 tools/package/check_order_package.py
# ★ **建模假定台账**(L-12)：交付报告里的「成立」必须是「**在这些前提下成立**」
#   ⇒ ⇒ 四台设备都要有台账 + 方向未知的必须落到实测/验收 ⇒ ⇒ 不许给"无条件的成立"
run "交付建模假定 L-12"        python3 tools/validate/check_delivery_assumptions.py
echo "  · 交付说明(报告,非门禁):"
python3 tools/package/delivery_sheet.py >/dev/null 2>&1 && echo "    已刷新 docs/design/delivery/*.md"
python3 tools/package/delivery_overview.py >/dev/null 2>&1 && echo "    已刷新 docs/design/delivery/overview.md"
python3 tools/package/gen_acceptance_report.py >/dev/null 2>&1 && echo "    已刷新 docs/design/m7-acceptance-report.md(从产物生成)"
python3 tools/package/gen_fill_checklist.py >/dev/null 2>&1 && echo "    已刷新 docs/design/delivery/fill-checklist.md(采购填写清单)"
run "订单就绪度 + 基线不回退"   python3 tools/package/order_readiness.py
echo "--- 全局与外部 ---"
# ★ 门禁脚本自检(G1–G2)：抓「门禁项其实没跑」这类**静默失效**(本轮真抓到过 ⇒ 嵌套在 bash -c 里的 run 会被子 shell 静默吞掉)
run "门禁脚本自检 G1–G2"          python3 tools/validate/check_gate_script.py
run "app × 门禁 覆盖对账(清单化 vs 硬编码)" python3 tools/validate/check_app_gate_coverage.py --json artifacts/benchmark/app-gate-coverage.json --md docs/design/app-gate-coverage.md
run "模型库目录对账"            python3 tools/model_catalog.py --validate
run "零件接口/类型层"          python3 tools/validate/check_interfaces.py
run "多模型同体体检(ADR-0057)"  python3 tools/validate/check_multi_model.py
run "多物理耦合对拍"            python3 tools/validate/benchmark_joint.py
run "流体 0-D 气路对拍"         python3 tools/validate/benchmark_gas.py
run "库真源三方一致"            python3 tools/validate/check_library_truth.py
# ★ **L-11**:空间声明的读集 ⇄ 模型库清单的读集 ⇒ 清单漏声明 / 量名漂移必须变红
#   (落地即抓到两处真缺陷:`heat.from_power` 的清单读集与实现不符、
#    `le.projector_pose` 的清单写着一个空间里根本不存在的量名 `projector_temp`)
run "库清单⇄空间读集对账 L-11"   python3 tools/validate/check_space_library_reads.py
# ★ **运动期望仲裁**(2026-12-26 · ADR-0073):穿戴态运动链的期望声明 + 仲裁程序
#   ⇒ 顺序:**先查仿真**(确定性/量纲/基线/跨实现对拍)→ **后查期望** → **归因四分类**
#   ⇒ 判据成立与否**不是**结论;「仿真错 / 期望错 / 设计缺口 / 未覆盖」才是。
run "运动期望仲裁(ADR-0073)"    python3 tools/validate/check_motion_expectations.py
# ★ **重力与平面运动**(2026-12-26 · ADR-0074):跨实现对拍(内核 Rust ⇄ 独立 Python)
#   + 自洽恒等式(落回发射平面/射程/机械能守恒/静摩擦阈值/一阶收敛)+ 负向反例 + 转录守卫
run "重力跨实现对拍(ADR-0074)"  python3 tools/validate/benchmark_gravity.py
# ★ **推车母例**(2026-12-26 · ADR-0074):用户 2026-12-25 原话那台车 ⇒ 真物理 + 可证伪期望 + 仲裁归因
#   ⇒ 「同一句断言换工况 ⇒ 期望不再恒真 ⇒ 归因『期望错:适用条件写窄了』」
run "推车母例 · 期望仲裁(ADR-0074)" bash -c 'python3 tools/validate/check_motion_expectations.py \
  --space apps/benchmark/experiments/push-cart/cart.space.json \
  --expectations apps/benchmark/experiments/push-cart/cart.expectations.json \
  --variants-dir apps/benchmark/experiments/push-cart/variants \
  --out-dir apps/benchmark/experiments/push-cart/out \
  --app-dir apps/benchmark/experiments/push-cart --steps 100' 

run "高速基线自洽"              bash tools/perf_gate.sh
# ★ **每步成本账单**(2026-12-26 · perf-workorder P0 §3.3):消融法把"一步的钱花在哪"落成账单
#   ⇒ ⚠ **只打印、不判红**:账单是**度量底座**,共享机慢/抖动不该把门禁跑红
#     (判"基线自洽"的红由上面的 perf_gate.sh(S1–S7)守;正式红项不含本条)
BILL_LOG="$LOGDIR/每步成本账单.log"
# ★ **两个负载都测**(2026-12-27):telehand 是记账病(上一轮 −57.6%)· laser 是数值病
#   ⇒ 只测 laser 看不出大头在哪儿 ⇒ ⇒ 两个都打(只打印、不判红 ⇒ 慢也不影响门禁成败)
if python3 tools/validate/perf_bill.py --rounds 1 --repeats 3 > "$BILL_LOG" 2>&1; then
  printf "  ✓ %-38s     (只打印不判红 · 日志:%s)\n" "每步成本账单" "$BILL_LOG"
else
  printf "  ⚠ %-38s     (账单跑失败,不计 FAIL;日志:%s)\n" "每步成本账单" "$BILL_LOG"
fi
# ★ **M8c 交付门禁**:CAD 装配 STEP 的**位置/结构/命名/在动**四档判定
#   (2026-12-14 用户实测「motion 里的 CAD 感觉不太对」⇒ 根因:资产分支没把世界中心烘进顶点
#    ⇒ 整机堆在原点 ⇒ 已修;此门禁把这类缺陷钉住:无参扫四台 apps/<app>/run/out/dynamic-cad/motion)
run "交付 STEP 位置/结构门禁 M8c" python3 tools/validate/check_pose_world.py
# ★ 同一条缺陷的**独立第二实现**（另一套取值口径：PRODUCT 名集 ∨ referred label + 逐叶子 bbox 并集）
#   ⇒ 两道门禁口径不同、互为交叉验证（一条改坏不会同时骗过两条）
run "装配 STEP 三档门禁(独立实现)" python3 tools/validate/check_step_assembly.py
# ★ **M8d 跨通道门禁**:渲染通道 ⇄ CAD 通道**成员级**对账(第三道 CAD 门禁)
#   第二实现 = **渲染器自己的输出**(交付包里的 render/manifest.json,件中心偏移已折 anchor)
#   ⇒ 与 CAD 的 Location/声明 offset/资产网格半高三方对照 ⇒ 位置错 = 红
#   ⇒ 降级档(没有渲染清单)只证自洽 ⇒ 退出码 2 ⇒ 不许被它哄绿
# ★ **姿势 STEP 必须是当轮的**(2026-12-25 实测踩到):M8d 读 `apps/<app>/run/out/dynamic-cad/motion/pose_*.step`
#   ⇒ ⇒ 布局真源(visual-map offset)一改,这个姿势 STEP 就是**上一轮的**⇒ ⇒ 位置对账必红(顺序错)
#   ⇒ ⇒ 先重生成 telehand 的动态 CAD(其余三台本轮真源未动 ⇒ 不必重生成)
run "派生刷新:telehand 动态 CAD(姿势 STEP 跟当轮布局)" bash -c '
  WHY=$(python3 -c "
import json
p=\"apps/telehand/run/out/dynamic-cad/manifest.json\"
print((json.load(open(p,encoding=\"utf-8\")).get(\"motion\") or {}).get(\"why\",\"\"))
")
  python3 tools/package/build_dynamic_cad.py --space apps/telehand/space/telehand.json \
    --map apps/telehand/catalog/visual-map.json \
    --envelope apps/telehand/run/out/pose-snapshots.envelope.json \
    --out apps/telehand/run/out/dynamic-cad --motion-expected none --motion-why "$WHY" >/dev/null 2>&1
'
run "跨通道对账门禁 M8d" python3 tools/validate/check_cross_channel.py
# ★ **几何→物理参数导出门禁**(2026-12-16 · ADR-0062):网格真值(外接球/体积/水密)必须
#   **可追溯**(sha256 对盘上字节)· **保守**(外接球必包住顶点 ⇒ 将来做包围信息不会漏检)·
#   **缺陷不藏**(非水密 / 体积离散误差>1% 的件必须显式登记)⇒ 这是「让物理吃到精确几何」的**第一步**
# ★ **网格真值台账必须跟着「精确档」重算**(2026-12-25 实测踩到):精确档会重生成网格资产
#   ⇒ ⇒ `catalog/mesh-props.json` 记的 bbox/半径变陈旧 ⇒ ⇒ 「导出件漂移」红(顺序错)
run "派生刷新:网格真值台账(mesh-props · 跟着精确档重算)" bash -c 'for a in telehand coffee-switch-actuator lab-thermal laser-engraver; do python3 tools/package/mesh_props_export.py --app "apps/$a" --write >/dev/null 2>&1; done'
run "几何→物理参数导出门禁(网格真值)" python3 tools/validate/check_mesh_props.py
# ★ **物理覆盖度对账**(2026-12-17 · ADR-0064;2026-12-26 加第九案例「飞行器」· ADR-0074):九案例现象清单 ⇄ 模型库 ⇄ 缺口登记
#   ⇒ 「物理做得出来」与「知道自己缺什么」同时被机检盯着:缺口既不许悄悄变大,也不许悄悄消失
run "物理覆盖度对账(九案例)" python3 tools/validate/check_physics_coverage.py
# ★ **「唯一对象」这一层不许漂**(2026-12-23):对象清单是**生成式**的 ⇒ 上游改了没重生成就会漂
#   ⇒ 六层重算:件集合 / 归属 / 位置 / 尺寸 / 资产哈希 / 网格格式 ⇒ 漂了红
run "对象清单对账门禁(六层重算)" python3 tools/validate/check_objects.py
# ★ **装配档 ⇄ 渲染通道交叉核对**(同一渲染器·同一机位·同一光照·只换几何)
#   ⇒ 装配档先从**对象清单**生成(不许混成员包络)⇒ 再三角化回网格 ⇒ 与渲染通道逐像素比
#   ⇒ 阈值 = max(绝对下限, 基线×倍数)⇒ 只对 coffee 有基线(其余三台缺机位表 ⇒ 登记在 ADR-0067 §9)
run "装配档(从对象清单生成 · coffee)" python3 tools/validate/mesh_to_assembly_step.py --app coffee-switch-actuator
run "装配档(从对象清单生成 · telehand)" python3 tools/validate/mesh_to_assembly_step.py --app telehand
run "装配档⇄渲染通道交叉核对(漂移检测)" python3 tools/validate/check_assembly_vs_render.py --app coffee-switch-actuator --gate
# ★ **颜色对账**(2026-12-23):STEP 里出现的颜色集合 ⇄ 对象层声明的**成员色**集合
#   ⇒ 颜色唯一真源 = objects.json(对象层)· 写入前做 sRGB→linear(口径对齐)
run "装配档颜色对账门禁" python3 tools/validate/check_assembly_colors.py
# ★ **精确档(第二模型)防恶化**(2026-12-23):差距是**已知差距**(见 ADR-0068)
#   ⇒ 门禁只核「不恶化」(基线×1.6)⇒ ⇒ 它现在是红的 ⇒ ⇒ **不宣称精确档已合格**
run "精确档⇄渲染通道(防恶化·第二模型)" python3 tools/validate/check_assembly_vs_render.py --app coffee-switch-actuator --step artifacts/coffee-switch-actuator/assembly-exact.step --baseline apps/coffee-switch-actuator/catalog/exact-xcheck-baseline.json --gate
# ★ **信息量门禁**(2026-12-24,ADR-0070):「每一层承载多少信息 / 画面有没有传达机械结构」
#   ⇒ 描述层 DOF 不许变 · 解析层损失清单不许与登记表不符 · 视觉层主视图指标不许低于阈值
#   ⇒ (已登记的缺口允许,但**不许恶化**)
run "信息量契约门禁(DOF/有损边/视觉信息量)" python3 tools/validate/check_information_budget.py
# ★ **交换格式回读对账**(2026-12-23):导出格式多 ⇒ 风险是「写出去像样、读回来不一样」
#   ⇒ ⇒ 逐格式**回读** ⇒ 与 objects.json + 规范几何基准对账(DXF/OBJ/MTL/STL/3MF)
run "3MF 导出(整机级·零件级颜色)" python3 tools/package/export_3mf.py --app coffee-switch-actuator
run "交换格式回读对账(DXF/OBJ/MTL/STL/3MF)" bash -c '
  python3 tools/package/export_pipeline.py --app coffee-switch-actuator --object machine_body --no-render >/dev/null
  python3 tools/validate/check_exchange_formats.py --app coffee-switch-actuator --object machine_body
'
# ★ **发射档产物 ⇄ 文档 对账**(2026-12-18):文档里每个数 == 产物实测
#   ⇒ 产物漂了 ⇒ 文档自动红 ⇒ 防「文档过时」(旧文档就漂过三处:精确档颜色/兜底件数/两档差异只给结论)
run "发射档产物⇄文档对账" python3 tools/validate/check_emission_profiles.py
run "全局一致性 selfcheck"      python3 docs/design/selfcheck.py
if [[ $QUICK -eq 0 ]]; then
  run "外部解析器(OCCT·trimesh·ezdxf)" python3 tools/validate/validate_external.py
  run "并行层(逐位一致+加速比)"   bash tools/check_parallel.sh
  run "执行流程硬保证"          bash tools/check_execution_flow.sh
fi

run "仓库冻结(跑批期间未落新提交)" python3 tools/validate/check_repo_frozen.py --start-file "$GATE_HEAD_FILE"

echo
echo "结果:PASS=$PASS FAIL=$FAIL"
if [[ $FAIL -gt 0 ]]; then
  echo "有红项:"; for f in "${FAILED[@]}"; do echo "  · $f"; done
  exit 1
fi
echo "全链全绿。"
