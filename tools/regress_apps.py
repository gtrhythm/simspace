#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""regress_apps.py —— **跨仓只读回归**:把 57 个真实应用实例"守住"

★ **问题**:应用侧 `projects/simspace-apps/s2-devices/models/` 有 57 套成对实例
  (`.request` + `.scene`)。它们**跑得通**,但**不在框架的验收套件里**
  ⇒ 内核一改,**没有任何自动机制**发现它们变了。

★ **本脚本做什么**:只读地跑这 57 个实例,把**结论分布 + 每条记录的作用对象/结论/见证点**
  与**基线**比对;不符就报。

★ **只读**:一个字节都不写 `projects/simspace-apps/**` —— 只读它们的模型、跑它们、记结论。
  基线文件落在**框架自己的地盘**(`projects/simspace/tools/apps-baseline.json`)。

用法:
  python3 regress_apps.py                 # 比对(默认)
  python3 regress_apps.py --update        # 重新生成基线(有意为之才用)
  python3 regress_apps.py --root <路径>   # 指定家族根
  python3 regress_apps.py --verbose       # 打印每个实例的一行

退出码: 0 = 与基线一致; 1 = 有差异; 2 = 环境不对(找不到内核/模型目录)
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SIMSPACE = os.path.abspath(os.path.join(HERE, ".."))
FAMILY = os.path.abspath(os.path.join(SIMSPACE, "..", ".."))
BASELINE = os.path.join(HERE, "apps-baseline.json")
MODELS = os.path.join(FAMILY, "projects", "simspace-apps", "s2-devices", "models")
KERNEL = os.path.join(SIMSPACE, "kernel-rs", "target", "release", "simspace-kernel")

# 参与比对的结论名(三态)
CONCLUSIONS = ("成立", "不成立", "判不了")


def sha256_of(value):
    """稳定的 JSON 指纹(排序键 + 不变分隔符)。"""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(envelope):
    """从信封里抽出**该比的那些**(不含易变量:墙钟时间等)。"""
    records = []
    for record in envelope.get("records") or []:
        witness = record.get("witness") or {}
        dependency = record.get("dependency") or {}
        extension = dependency.get("extension") or {}
        records.append({
            "conclusion": record.get("conclusion"),
            "target": witness.get("target"),
            "quantity": witness.get("quantity"),
            "mode": witness.get("mode"),
            "value": witness.get("value"),
            "threshold": witness.get("threshold"),
            "margin": witness.get("margin"),
            "definition": dependency.get("definition"),
            "extension": "%s@%s" % (extension.get("id"), extension.get("version")),
        })
    summary = envelope.get("summary") or {}
    counts = summary.get("conclusion_counts") or {}
    provenance = envelope.get("provenance") or {}
    return {
        "status": envelope.get("status"),
        "exit_code": envelope.get("exit_code"),
        "conclusion_counts": {key: counts.get(key, 0) for key in CONCLUSIONS},
        "records": records,
        "provenance_hash": provenance.get("hash"),
    }


def run_instance(kernel, request_path):
    """跑一个实例 ⇒ 指纹(失败 ⇒ 抛异常)。"""
    proc = subprocess.run([kernel, "--request", request_path, "--envelope"],
                          capture_output=True, text=True)
    if proc.returncode not in (0, 1, 2, 3, 4):
        raise RuntimeError("内核退出码 %d: %s" % (proc.returncode, proc.stderr[-300:]))
    try:
        envelope = json.loads(proc.stdout)
    except Exception as exc:
        raise RuntimeError("信封解析失败: %s" % exc)
    return fingerprint(envelope)


def collect(kernel, models_dir):
    """跑全部实例 ⇒ {实例名: 指纹}。"""
    if not os.path.isdir(models_dir):
        raise RuntimeError("模型目录不存在: %s" % models_dir)
    names = sorted(n[:-len(".request.json")]
                   for n in os.listdir(models_dir) if n.endswith(".request.json"))
    result = {}
    for name in names:
        path = os.path.join(models_dir, name + ".request.json")
        result[name] = run_instance(kernel, path)
    return result


def distribution(fingerprints):
    """结论分布(成立 / 不成立 / 判不了)+ 实例数。"""
    counts = {key: 0 for key in CONCLUSIONS}
    for fingerprint in fingerprints.values():
        for key in CONCLUSIONS:
            counts[key] += fingerprint["conclusion_counts"].get(key, 0)
    return counts


def instance_distribution(fingerprints):
    """**实例级**分布:按信封的 `exit_code` 归类(0 成立 / 1 不成立 / 3 判不了)。"""
    buckets = {key: 0 for key in CONCLUSIONS}
    for fingerprint in fingerprints.values():
        code = fingerprint.get("exit_code")
        if code == 0:
            buckets["成立"] += 1
        elif code == 1:
            buckets["不成立"] += 1
        elif code == 3:
            buckets["判不了"] += 1
    return buckets


# ---- 框架特性的**应用侧覆盖率**(W4:哪些框架能力在真实实例里"零使用") ----------

def _walk(node, out):
    if isinstance(node, dict):
        for value in node.values():
            _walk(value, out)
    elif isinstance(node, list):
        for value in node:
            _walk(value, out)


def feature_coverage(models_dir):
    """扫 57 个请求文件 ⇒ 每个框架特性的使用情况(实例数 / 用法)。"""
    counters = {
        "bounds(成员自报包围信息)": (0, set()),
        "窗口≠final": (0, set()),
        "聚合≠last": (0, set()),
        "time_scope≠always": (0, set()),
        "step_req(步长需求)": (0, set()),
        "res(排他资源标签)": (0, set()),
        "函数 params(参数表)": (0, set()),
        "部署形态≠inproc": (0, set()),
        "谓词 op≠eq/in_group": (0, set()),
        "variants(批量台账)": (0, set()),
    }

    def bump(key, detail=None):
        count, details = counters[key]
        counters[key] = (count + 1, details)
        if detail is not None:
            details.add(detail)

    for name in sorted(n for n in os.listdir(models_dir) if n.endswith(".request.json")):
        with open(os.path.join(models_dir, name), encoding="utf-8") as fh:
            request = json.load(fh)
        definition = request.get("definition") or request
        for member in definition.get("members") or []:
            if member.get("bounds"):
                bump("bounds(成员自报包围信息)")
        for criterion in definition.get("criteria") or []:
            window = (criterion.get("window") or {}).get("kind")
            if window and window != "final":
                bump("窗口≠final", window)
            agg = criterion.get("agg")
            if agg and agg != "last":
                bump("聚合≠last", agg)
        for function in definition.get("functions") or []:
            scope = function.get("time_scope")
            if scope and scope != "always":
                bump("time_scope≠always", json.dumps(scope, ensure_ascii=False))
            if function.get("step_req"):
                bump("step_req(步长需求)")
            if function.get("res"):
                bump("res(排他资源标签)", str(function.get("res")))
            params = function.get("params")
            if params:
                bump("函数 params(参数表)")
            deployment = (function.get("impl") or {}).get("deployment")
            if deployment and deployment != "inproc":
                bump("部署形态≠inproc", deployment)
            predicate = ((function.get("scope") or {}).get("predicate") or {})
            op = predicate.get("op")
            if op and op not in ("eq", "in_group"):
                bump("谓词 op≠eq/in_group", op)
        if request.get("variants"):
            bump("variants(批量台账)")

    return counters


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=FAMILY,
                    help="家族根(simspace-root)")
    ap.add_argument("--update", action="store_true",
                    help="重新生成基线(有意为之才用)")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--coverage", action="store_true",
                    help="附带报出'框架特性的应用侧覆盖率'(零使用的特性 = 采用缺口)")
    args = ap.parse_args()

    family = os.path.abspath(args.root)
    simspace = os.path.join(family, "projects", "simspace")
    baseline_path = os.path.join(simspace, "tools", "apps-baseline.json")
    models_dir = os.path.join(family, "projects", "simspace-apps", "s2-devices", "models")
    kernel = os.path.join(simspace, "kernel-rs", "target", "release", "simspace-kernel")

    if not os.path.isfile(kernel):
        print("内核不在: %s\n(先 cargo build --release --manifest-path "
              "projects/simspace/kernel-rs/Cargo.toml)" % kernel)
        return 2

    print("=== 跨仓只读回归:真实应用实例 ===")
    print("内核: %s" % kernel)
    print("模型: %s" % models_dir)
    try:
        current = collect(kernel, models_dir)
    except RuntimeError as exc:
        print("跑实例失败: %s" % exc)
        return 2

    print("实例数: %d" % len(current))
    counts = distribution(current)
    buckets = instance_distribution(current)
    print("记录级分布: 成立 %d · 不成立 %d · 判不了 %d"
          % (counts["成立"], counts["不成立"], counts["判不了"]))
    print("实例级分布: 成立 %d · 不成立 %d · 判不了 %d"
          % (buckets["成立"], buckets["不成立"], buckets["判不了"]))

    if args.coverage:
        print()
        print("=== 框架特性的应用侧覆盖率(零使用 ⇒ 归 T2 的采用缺口) ===")
        for key, (count, details) in feature_coverage(models_dir).items():
            mark = "✔" if count else "⛔"
            extra = ("  用法: %s" % ", ".join(sorted(details)[:4])) if details else ""
            print("  %s %-28s %d 个实例%s" % (mark, key, count, extra))

    if args.update:
        payload = {
            "_comment": "跨仓只读回归的基线 —— 由 regress_apps.py --update 生成;"
                        "勿手改。比对口径:结论分布 + 每条记录的作用对象/结论/见证点 + 出处哈希。",
            "_generated_by": "projects/simspace/tools/regress_apps.py",
            "instances": current,
            "distribution": counts,
            "instance_distribution": buckets,
        }
        with open(baseline_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
        print("基线已重写: %s" % baseline_path)
        return 0

    if not os.path.isfile(baseline_path):
        print("✗ 没有基线: %s\n(第一次跑请加 --update 生成)" % baseline_path)
        return 1
    with open(baseline_path, encoding="utf-8") as fh:
        baseline = json.load(fh)
    expected = baseline.get("instances") or {}

    fails = []
    for name in sorted(set(expected) | set(current)):
        if name not in expected:
            fails.append("%s: 基线里没有(新增实例)" % name)
        elif name not in current:
            fails.append("%s: 现在跑不出来(实例消失)" % name)
        elif expected[name] != current[name]:
            fails.append("%s: 指纹变了\n     基线 %s\n     现在 %s"
                         % (name,
                            json.dumps(expected[name], ensure_ascii=False,
                                       sort_keys=True),
                            json.dumps(current[name], ensure_ascii=False,
                                       sort_keys=True)))
        elif args.verbose:
            print("  ✔ %s  %s" % (name, current[name]["conclusion_counts"]))

    baseline_counts = baseline.get("distribution") or {}
    if baseline_counts and baseline_counts != counts:
        fails.append("记录级结论分布变了: 基线 %s / 现在 %s"
                     % (json.dumps(baseline_counts, ensure_ascii=False),
                        json.dumps(counts, ensure_ascii=False)))
    baseline_buckets = baseline.get("instance_distribution") or {}
    if baseline_buckets and baseline_buckets != buckets:
        fails.append("实例级结论分布变了: 基线 %s / 现在 %s"
                     % (json.dumps(baseline_buckets, ensure_ascii=False),
                        json.dumps(buckets, ensure_ascii=False)))

    print()
    if fails:
        print("RESULT: FAIL —— %d 处不符" % len(fails))
        for item in fails:
            print("  - %s" % item)
        return 1
    print("RESULT: OK —— %d 个实例与基线逐项一致"
          "(实例级 成立 %d / 不成立 %d / 判不了 %d)"
          % (len(current), buckets["成立"], buckets["不成立"], buckets["判不了"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
