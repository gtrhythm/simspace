#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_request.py —— flap-plane 请求组装器(task-59 · Lead 去重方案的落地)。

**为什么有这个工具**:迁移副本里,完整内核请求被拆成了两层(源树是 `lib/build_models.py`
整发的完整请求;这里为了不把仓库撑到 59 MB,按 Lead 2026-12-26 的方案去重):
  ① **运行定义**(大,~256–804 KB):`models/definition-{a..e}.json` —— 由源树
     `lib/build_models.py` 从 `design/*.json` 生成的**派生产物**(生成器本身尚未迁入,
     见 README §「三层真源」);
  ② **薄覆盖**(小,~1 KB):`models*/<name>.request.json` —— 只有 `space_id` / `steps` /
     `judge` / `probes` / `params` / `_needs_registry` + `definition_ref` + `definition_sha256_16`。

用法:
  python3 apps/flap-plane/tools/assemble_request.py <name>          # 组装一个,写到 stdout
  python3 apps/flap-plane/tools/assemble_request.py <name> -o FILE  # 写到文件(/tmp)
  python3 apps/flap-plane/tools/assemble_request.py --check         # 全部覆盖:引用存在 + 哈希守卫

哈希守卫(`--check`,防"改了 design/ 但没重生成定义"的静默漂移):
  每份覆盖里的 `definition_sha256_16`(sha256(canonical_json(definition)) 前 16 位)
  必须与 `definition_ref` 指向的定义文件现算值一致;不一致 ⇒ 退出码 1。
  (先例:apps/telehand/tools/build_space.py 的 CATALOG_AS_OF + CATALOG_CONTENT_SHA256。)
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def load_cover(name):
    for sub in ("models-ext", "models"):
        p = os.path.join(APP, sub, name + ".request.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                return p, json.load(fh)
    raise SystemExit("找不到覆盖文件: %s.request.json(models/ 与 models-ext/ 都没有)" % name)


def assemble(name, verify=True):
    cover_path, cover = load_cover(name)
    ref = cover.get("definition_ref")
    if not ref:
        raise SystemExit("%s 没有 definition_ref(这不是薄覆盖格式)" % cover_path)
    def_path = os.path.join(APP, os.path.normpath(ref))
    with open(def_path, encoding="utf-8") as fh:
        defn = json.load(fh)
    digest = hashlib.sha256(canonical(defn)).hexdigest()[:16]
    expect = cover.get("definition_sha256_16")
    if verify and expect and expect != digest:
        raise SystemExit(
            "★ 哈希守卫失败: %s 声明 definition_sha256_16=%s,但 %s 现算=%s\n"
            "  ⇒ 定义文件被改过而覆盖没跟着重生成(静默漂移不许过)。"
            % (cover_path, expect, def_path, digest))
    req = {"definition": defn}
    for k, v in cover.items():
        if k not in ("definition_ref", "definition_sha256_16"):
            req[k] = v
    return req


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    if args[0] == "--check":
        import glob
        bad = 0
        covers = sorted(glob.glob(os.path.join(APP, "models-ext", "*.request.json"))) + \
                 sorted(glob.glob(os.path.join(APP, "models", "*.request.json")))
        for p in covers:
            name = os.path.basename(p)[: -len(".request.json")]
            try:
                assemble(name)
                print("  OK   %s" % name)
            except SystemExit as exc:
                bad += 1
                print("  FAIL %s: %s" % (name, exc))
        print("== assemble --check: %d 份覆盖, %d 份失败" % (len(covers), bad))
        return 1 if bad else 0
    name = args[0]
    req = assemble(name)
    text = json.dumps(req, ensure_ascii=False)
    if "-o" in args:
        out = args[args.index("-o") + 1]
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("已组装: %s (%d 字节)" % (out, len(text)))
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
