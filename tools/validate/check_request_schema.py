#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**请求通道契约机检 R1–R3** —— 每个 app 产出的 `*.request.json` 都必须符合 `conformance/request.schema.json`。

★ **为什么要有（P-B）**：请求的通道（definition/params/steps/judge/probes/contacts）此前是
  **各 app 导出器的事实约定** ⇒ 通道名/必填/类型没有**单一真源** ⇒ 改一个导出器就可能悄悄改契约。
  ⇒ 现在：一份 schema（真源）+ 一个校验器（尺子）+ 门禁项 ⇒ 约定变成**可核的**。

★ **纪律（与 J-13 同源）**：**顶层白名单**（顶层多出键 ⇒ 错）；**段内开放**（通道内部不校验白名单，
  未知段内字段**接受但记录**）—— 段内的字段由各自真源（空间定义 / 变体）定义，不在这里重复管。

用法: python3 tools/validate/check_request_schema.py [--app <dir>]... [--json <报告>]
退出码: 0 全部符合 · 1 有不符合
"""
import glob
import json
import os
import sys

ROOT = os.environ.get("SIMSPACE_ROOT", "/opt/simspace")
SCHEMA = os.path.join(ROOT, "conformance", "request.schema.json")
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json;对账:缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app_registry import load_app_list, red_line as _red_line, notice_line as _notice_line
APPS, _APP_AUDIT = load_app_list(ROOT)
_red = _red_line(_APP_AUDIT)
if _red:
    raise SystemExit(_red)
_notice = _notice_line(_APP_AUDIT)
if _notice:
    print(_notice, file=sys.stderr)


def type_ok(value, spec):
    """按 schema 的 type 判类型（支持 "string" / "object" / ["object","null"] 等）。"""
    types = spec if isinstance(spec, list) else [spec]
    for name in types:
        if name == "string" and isinstance(value, str):
            return True
        if name == "object" and isinstance(value, dict):
            return True
        if name == "array" and isinstance(value, list):
            return True
        if name == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if name == "boolean" and isinstance(value, bool):
            return True
        if name == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if name == "null" and value is None:
            return True
    return False


def check_file(path, channels):
    """返回 (错误列表, 记录列表)。"""
    errors = []
    notes = []
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except Exception as exc:
        return ["请求不是合法 JSON:%s" % exc], notes
    if not isinstance(doc, dict):
        return ["请求顶层不是对象"], notes
    # 顶层白名单
    for key in sorted(doc.keys()):
        if key not in channels:
            errors.append("顶层出现未列的通道 %r ⇒ 顶层是白名单(J-13 的纪律)" % key)
    # 必填与类型
    for name, spec in sorted(channels.items()):
        present = name in doc
        if spec.get("required") and not present:
            errors.append("缺必填通道 %r" % name)
            continue
        if not present:
            continue
        value = doc[name]
        if not type_ok(value, spec.get("type")):
            errors.append("通道 %r 类型不对(要 %s,实得 %s)" % (name, spec.get("type"), type(value).__name__))
            continue
        items = spec.get("items")
        if items == "string" and isinstance(value, list):
            for item in value:
                if not isinstance(item, str):
                    errors.append("通道 %r 的元素必须是字符串(实得 %s)" % (name, type(item).__name__))
    return errors, notes


def main():
    args = sys.argv[1:]
    apps = []
    for i, a in enumerate(args):
        if a == "--app" and i + 1 < len(args):
            apps.append(args[i + 1])
    if not apps:
        apps = APPS
    only_file = args[args.index("--file") + 1] if "--file" in args else None
    schema = json.load(open(SCHEMA, encoding="utf-8"))
    channels = schema.get("channels") or {}
    print("== 请求通道契约 R1–R3(schema=%s)=="
          % os.path.relpath(SCHEMA, ROOT))
    bad = 0
    checked = 0
    report = []
    if only_file:
        errors, _notes = check_file(only_file, channels)
        for e in errors:
            print("      ✗ %s: %s" % (os.path.basename(only_file), e))
        print("\n结果:%s" % ("全绿(通道契约一致)" if not errors else "%d 处不符合" % len(errors)))
        return 0 if not errors else 1
    for app in apps:
        files = sorted(glob.glob(os.path.join(ROOT, "apps", app, "run", "out", "*.request.json")))
        if not files:
            print("  [%s] — 该 app 没有落盘的请求(显式跳过)" % app)
            continue
        app_bad = 0
        for path in files:
            errors, _notes = check_file(path, channels)
            checked += 1
            if errors:
                app_bad += len(errors)
                for e in errors[:3]:
                    print("      ✗ %s: %s" % (os.path.basename(path), e))
            report.append({"app": app, "file": os.path.basename(path), "errors": errors})
        if app_bad == 0:
            print("  [%s] %d 个请求 **全部符合**通道契约 ✓" % (app, len(files)))
        bad += app_bad
    if "--json" in args:
        out = args[args.index("--json") + 1]
        json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("  报告:%s" % out)
    print("\n结果:%s" % ("全绿(通道契约一致)" if bad == 0 else "%d 处不符合" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
