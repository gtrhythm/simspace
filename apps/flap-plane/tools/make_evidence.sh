#!/usr/bin/env bash
# make_evidence.sh —— E2 · 小车证据链(内核跑批 → 可核证据落盘)。
#
# 一次命令重造全部证据(幂等、可重跑;确定 ⇒ 跑两遍逐字节一致):
#   ① 内核跑批:models-ext 38 条请求(串行;每条全量信封落 /tmp,不入库);
#   ② 每条出**精简信封**(records + provenance + summary/status/step;
#      去掉 events(24 万条)与 execution_order(210 万条)—— 那 286 MB 的全部来源);
#      provenance 里补三件对账锚:内核 git 提交号 · 请求 sha256 · 全量信封 sha256;
#   ③ results.json(C5 门禁读的格式):值全部来自实跑信封的 records,note 带出处;
#
# ★ 纪律:源树只读;全量信封只落 /tmp;.gitignore 已覆盖 run/out/*.envelope.json;
#   本脚本不 cargo build(内核用副本;没有就从仓库 target 拷一份)。
#
# 用法(仓库根 /opt/simspace 下):
#   bash apps/flap-plane/tools/make_evidence.sh                 # 全量
#   bash apps/flap-plane/tools/make_evidence.sh car_moves       # 只跑匹配名
#   VERIFY_TWICE=1 bash apps/flap-plane/tools/make_evidence.sh  # 跑两遍对拍(确定性自检)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$(cd "$HERE/.." && pwd)"
ROOT="$(cd "$APP/../.." && pwd)"
SRC="${FLAP_PLANE_SRC:-/simspace-root/projects/simspace-apps/flap-plane}"
OUT="$APP/run/out"
WORK="${FP_EVIDENCE_OUT:-/tmp/fp-evidence}"
KERNEL="${FP_KERNEL:-/tmp/sp-kernel-evidence}"
FILTER="${1:-}"

if [ ! -x "$KERNEL" ]; then
  cp "$ROOT/kernel-rs/target/release/simspace-kernel" "$KERNEL"
fi
KERNEL_COMMIT="$(git -C "$ROOT" rev-parse --short=12 HEAD)"

# ---- 装载目录(两个来源目录的 .so 软链;源树只读)----
REG="$WORK/registry"; rm -rf "$WORK"; mkdir -p "$REG" "$OUT"
for so in "$SRC"/ext/libs/*.so; do
  ln -s "$so" "$REG/00_app_$(basename "$so")"
done
FAM="${FLAP_FAMILY_LIBS:-/simspace-root/lib/library/contact/ext/libs}"
if [ -d "$FAM" ]; then
  for so in "$FAM"/*.so; do
    ln -s "$so" "$REG/01_lib_$(basename "$so")"
  done
fi

# ---- ① 跑批(串行;全量信封落 /tmp)----
RUNS="$WORK/runs"; mkdir -p "$RUNS"
names=$( (ls "$APP"/models-ext/*.request.json 2>/dev/null;
          ls "$APP"/models/*.request.json 2>/dev/null) \
         | xargs -n1 basename | sed 's/\.request\.json$//' | sort -u)
total=0; ok=0
for name in $names; do
    [ -n "$FILTER" ] && [[ "$name" != *"$FILTER"* ]] && continue
    total=$((total+1))
    req="$WORK/$name.request.json"
    FP_APP="$APP" python3 "$HERE/assemble_request.py" "$name" -o "$req" > /dev/null
    reg_flag=""
    if python3 -c "import json,sys;sys.exit(0 if json.load(open('$req')).get('_needs_registry') else 1)"; then
      reg_flag="--registry $REG"
    fi
    "$KERNEL" --request "$req" --envelope $reg_flag > "$RUNS/$name.envelope.json" 2>"$RUNS/$name.err" || true
    # 记录该请求的 definition_ref(薄覆盖头部;baseline 聚合按它选族)
    mkdir -p "$WORK/refs"
    python3 -c "
import json
d=json.load(open('$APP/models-ext/$name.request.json')) if __import__('os').path.exists('$APP/models-ext/$name.request.json') else json.load(open('$APP/models/$name.request.json'))
print(d.get('definition_ref',''))
" > "$WORK/refs/$name.ref"
done

# ---- ② 精简信封 + ③ results.json ----
FP_KERNEL_COMMIT="$KERNEL_COMMIT" FP_RUNS="$RUNS/" FP_WORK="$WORK/" FP_OUT="$OUT/" \
FP_ROOT="$ROOT" python3 - "$FILTER" <<'PY'
import hashlib, json, os, sys, glob

run_dir = os.environ["FP_RUNS"]
work = os.environ["FP_WORK"]
out = os.environ["FP_OUT"]
kcommit = os.environ["FP_KERNEL_COMMIT"]
flt = sys.argv[1] if len(sys.argv) > 1 else ""

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

results = {}
ref2variant = {}
for env_path in sorted(glob.glob(os.path.join(run_dir, "*.envelope.json"))):
    base = os.path.basename(env_path)[: -len(".envelope.json")]
    if flt and flt not in base:
        continue
    env = json.load(open(env_path))
    req_path = os.path.join(work, base + ".request.json")
    slim = {
        "envelope_version": env.get("envelope_version"),
        "space_id": env.get("space_id"),
        "status": env.get("status"),
        "exit_code": env.get("exit_code"),
        "step": env.get("step"),
        "records": env.get("records", []),
        "summary": env.get("summary", {}),
        "provenance": dict(env.get("provenance", {})),
    }
    prov = slim["provenance"]
    prov["kernel_git_commit"] = kcommit
    prov["request_sha256"] = sha256(req_path) if os.path.exists(req_path) else None
    prov["full_envelope_sha256"] = sha256(env_path)
    prov["evidence_note"] = (
        "精简信封 = 全量信封去掉 events/execution_order;"
        "对账锚:full_envelope_sha256 对 /tmp 全量件,request_sha256 对请求,"
        "kernel_git_commit 对内核版本;重跑 request 即可逐位复算"
    )
    slim_path = os.path.join(out, base + ".envelope.json")
    with open(slim_path, "w") as f:
        json.dump(slim, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")

    variant = (slim.get("provenance", {}).get("definition_id")
               or slim.get("space_id") or base)
    # ★ C5 门禁按变体归属判据产物 ⇒ 基线装配请求(fit / fit-loose)统一归到
    #   变体 id **"baseline"**(check_selected_variant.py 对 flap-plane 打的
    #   「baseline 无法按变体归属」红项由此变绿);其余请求按 definition_id。
    criteria = []
    for rec in slim.get("records", []):
        wit = rec.get("witness", {}) or {}
        dep = rec.get("dependency", {}) or {}
        ext = dep.get("extension", {}) or {}
        criteria.append({
            "id": dep.get("definition") or ext.get("id") or "unknown",
            "value": wit.get("value"),
            "ok": rec.get("conclusion") == "成立",
            "margin": wit.get("margin"),
            "note": (
                f"结论={rec.get('conclusion')} · 请求={base}.request.json · "
                f"内核提交={kcommit} · 步数={slim.get('step')} · "
                f"扩展={ext.get('id')}@{ext.get('version')} · 全量信封 sha256={prov['full_envelope_sha256'][:12]}…"
            ),
        })
    bucket = results.setdefault(variant, {"criteria": [], "requests": [],
                                          "status": slim.get("status"), "step": slim.get("step")})
    bucket["criteria"].extend(criteria)
    bucket["requests"].append(base + ".request.json")
    ref2variant[base] = variant

# ---- baseline 聚合(Lead 拍板的精确规则):引用 models/definition-c.json 的
# ---- 那 34 条请求的判据并集(每条请求一行,不去重;note 带请求名可追溯)。
# ---- 排除 4 条专用/负控场景:a=fit-loose · b=fit · d=gear-mesh-flip ·
# ---- e=joint_face_hold-flip ⇒ 判据在那些工况下本就不成立(设计意图),
# ---- 进 baseline 会造成"造出来过不了自己判据"的假红 ⇒ 单独放 negative_controls。
BASELINE_DEF = "models/definition-c.json"
NEGATIVE = {"models/definition-a.json": "fit-loose",
            "models/definition-b.json": "fit",
            "models/definition-d.json": "gear-mesh-flip",
            "models/definition-e.json": "joint_face_hold-flip"}
baseline_rows, negative, baseline_requests = [], {}, []
for env_path in sorted(glob.glob(os.path.join(run_dir, "*.envelope.json"))):
    base = os.path.basename(env_path)[: -len(".envelope.json")]
    if flt and flt not in base:
        continue
    ref_path = os.path.join(work, "refs", base + ".ref")
    ref = open(ref_path).read().strip() if os.path.exists(ref_path) else ""
    bucket = results.get(ref2variant.get(base, ""), {"criteria": [], "requests": []})
    rows = bucket.get("criteria", [])
    if ref == BASELINE_DEF:
        baseline_rows.extend(rows)
        baseline_requests.append(base + ".request.json")
    elif ref in NEGATIVE:
        fam = negative.setdefault(NEGATIVE[ref], {"criteria": [], "requests": [],
                                                  "reason": "负控场景(设计意图:该工况下判据本就不成立)"})
        fam["criteria"].extend(rows)
        fam["requests"].append(base + ".request.json")

results["baseline"] = {
    "criteria": baseline_rows,
    "requests": baseline_requests,
    "definition_ref": BASELINE_DEF,
    "count": len(baseline_requests),
}
results["negative_controls"] = negative
results["meta"] = {
    "baseline_family": f"{BASELINE_DEF}(34 条整车基线场景;判据并集,每请求一行不去重)",
    "excluded_families": ("a=fit-loose(松配合负控)· b=fit(配合基准)· d=gear-mesh-flip(反向)· "
                          "e=joint_face_hold-flip(反向)—— 负控判据本就不成立 ⇒ 不进 baseline 判据集,"
                          "避免 C5 假红;证据保留在 negative_controls"),
    "nested_note": "父子相位/判据行不可加总;值全部来自实跑信封的 records(无手抄)",
    "kernel_commit": kcommit,
    "generated_by": "apps/flap-plane/tools/make_evidence.sh(幂等;两遍逐字节一致自检见 VERIFY_TWICE)",
}

with open(os.path.join(out, "results.json"), "w") as f:
    json.dump(results, f, ensure_ascii=False, indent=1, sort_keys=True)
    f.write("\n")
print(f"证据落盘:精简信封 + results.json → {out}({len(results)} 条判定)")
PY

# ---- 基线请求入库:models/ 下那几条是**薄覆盖**(definition_ref)⇒ 组装成
# ---- **可执行装配请求**(顶层 = space_id/definition/steps/params/judge/probes,
# ---- 即 request.schema.json 白名单)再放 run/out;每条 ≈578 KB,只放基线几条(≤5 MB)。
# ---- 其余 36 条用 models-ext/ 薄覆盖 + 本脚本复现(命令可重跑)。
for req in "$APP"/models/*.request.json; do
  name=$(basename "$req" .request.json)
  asm="$WORK/$name.assembled.request.json"
  FP_APP="$APP" python3 "$HERE/assemble_request.py" "$name" -o "$asm" > /dev/null
  cp "$asm" "$OUT/$name.request.json"
done

# ---- 自检:跑两遍逐字节一致(确定性;VERIFY_TWICE=1 开启,重跑约 5 分钟)----
if [ "${VERIFY_TWICE:-0}" = "1" ]; then
  # ★ 两份对拍快照放 $WORK **之外**(内层重跑会 rm -rf $WORK)
  FIRST="${WORK}-first-check"; SECOND="${WORK}-second-check"
  rm -rf "$FIRST" "$SECOND"; mkdir -p "$FIRST" "$SECOND"
  cp "$OUT"/*.envelope.json "$FIRST"/ 2>/dev/null || true
  cp "$OUT/results.json" "$FIRST"/
  # ★ 内层重跑必须关掉 VERIFY_TWICE(否则环境变量递归传染 ⇒ 2^n 层跑批)
  VERIFY_TWICE=0 bash "$HERE/make_evidence.sh" "$FILTER" > /dev/null 2>&1
  cp "$OUT"/*.envelope.json "$SECOND"/; cp "$OUT/results.json" "$SECOND"/
  # ★ 对拍口径:剔除**设计上易变**的锚再比 —— ① 墙钟(summary.budget_used.wall_seconds,
  #   快照层"易变量豁免"同先例);② kernel_git_commit 与 full_envelope_sha256(HEAD 会随
  #   他人提交移动,且全量件含墙钟 ⇒ sha 必随跑批时刻变);③ note 里内嵌的这两段。
  #   其余(records/判定值/margin/事件之外的全部结构)必须逐位一致,否则判红。
  python3 - "$FIRST" "$SECOND" <<'PY2'
import json, glob, os, sys
VOLATILE_PROV = ("kernel_git_commit", "full_envelope_sha256")
def norm_env(path):
    d = json.load(open(path))
    d.get("summary", {}).get("budget_used", {}).pop("wall_seconds", None)
    prov = d.get("provenance", {})
    for k in VOLATILE_PROV:
        prov.pop(k, None)
    return json.dumps(d, sort_keys=True, ensure_ascii=False)
def norm_results(path):
    d = json.load(open(path))
    d.get("meta", {}).pop("kernel_commit", None)
    def scrub(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "note" and isinstance(v, str):
                    # 掐掉 note 里的环境锚段(内核提交=… · 全量信封 sha256=…)
                    i = v.find("内核提交=")
                    if i >= 0:
                        v = v[:i].rstrip(" ·") + " · 全量信封 sha256=<见精简件 provenance>"
                    obj[k] = v
                else:
                    scrub(v)
        elif isinstance(obj, list):
            for v in obj:
                scrub(v)
    scrub(d)
    return json.dumps(d, sort_keys=True, ensure_ascii=False)
bad = 0
for f1 in sorted(glob.glob(os.path.join(sys.argv[1], "*.envelope.json"))):
    f2 = os.path.join(sys.argv[2], os.path.basename(f1))
    if norm_env(f1) != norm_env(f2):
        print("✗", os.path.basename(f1)); bad += 1
if norm_results(os.path.join(sys.argv[1], "results.json")) != \
   norm_results(os.path.join(sys.argv[2], "results.json")):
    print("✗ results.json"); bad += 1
if bad:
    print(f"✗ 自检:{bad} 个文件在剔除易变锚后仍不一致 ⇒ 判定不确定,证据不可用")
    sys.exit(1)
print("✓ 自检:剔除易变锚(墙钟/内核提交号/全量sha)后,38 份精简信封 + results.json 逐位一致 ⇒ 判定确定性成立")
PY2
fi
echo "== 证据生成完成(工作区 $WORK 保留全量信封供对账)"
