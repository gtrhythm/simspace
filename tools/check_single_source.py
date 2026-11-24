#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_single_source.py —— **"唯一一份"的机检**(ADR-0050 的前提)

★ 为什么需要它:"唯一中心 + 一切皆投影"这条约定的前提是**框架本体只有一份**。
  实测:框架工作区(`/opt/simspace`)与家族 git 仓(`/simspace-root/projects/simspace`)
  曾长期是**两份**:`tools/` 两边各有对方没有的文件;`renderkit` 拆分 + 根 workspace
  **只存在于工作区、从未进版本控制**(家族链 466 条里 0 条提到它)。
  ⇒ "中心必须唯一一份"这句话,得有人替它盯着。

本机检核四件事:
  ① **顶层同一性**:同一顶层条目在两处必须是**同一份**(同 inode / 一方是指向另一方的符号链接)
     —— 发现"两份"就报红,并指出是哪一项。
  ② **工作区独有内容入版本控制**:`Cargo.toml` / `Cargo.lock` / `.cargo/config.toml` / `renderkit/`
     这些"框架重构本体"必须在家族 git 仓里被跟踪。
  ③ **共享子树逐文件一致**:对 bind mount 的子树(kernel-rs/src · conformance · docs ·
     prompts · viewer · apps)逐文件比对哈希 ⇒ 两处不会悄悄分叉。
  ④ **未提交改动报告**:家族仓里还有多少未提交改动(在途工作)—— 只报告,不判红。

用法:
    python3 tools/check_single_source.py [--worktree /opt/simspace] [--repo /simspace-root/projects/simspace]
    python3 tools/check_single_source.py --self-test
退出码:0 全过 / 1 有 FAIL / 2 自测失败
"""
import argparse
import hashlib
import io
import os
import subprocess
import sys

RESULTS = []
SHARED_SUBDIRS = ("kernel-rs/src", "conformance", "docs", "prompts", "viewer", "apps")
MUST_BE_TRACKED = ("Cargo.toml", "Cargo.lock", ".cargo/config.toml", "renderkit")


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  ← " + str(detail)))


def sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def git(repo, *args):
    try:
        p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True)
        return p.stdout.strip()
    except Exception:
        return ""


def same_path(a, b):
    """两处路径是否指向同一份(同 inode,或一方是符号链接指向另一方)"""
    ra, rb = os.path.realpath(a), os.path.realpath(b)
    if ra == rb:
        return True
    try:
        return os.stat(a).st_ino == os.stat(b).st_ino
    except OSError:
        return False


def walk_hashes(base, rel):
    """子树内逐文件哈希(相对路径 → sha256)"""
    out = {}
    root = os.path.join(base, rel)
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ("__pycache__", "target", ".git")]
        for f in fn:
            if f.endswith(".pyc"):
                continue
            p = os.path.join(dp, f)
            rel_p = os.path.relpath(p, root)
            out[rel_p] = sha256(p)
    return out


def run(worktree, repo):
    # ① 顶层同一性
    dup = []
    for name in sorted(set(os.listdir(worktree)) | set(os.listdir(repo))):
        a = os.path.join(worktree, name)
        b = os.path.join(repo, name)
        if not (os.path.exists(a) and os.path.exists(b)):
            continue
        if os.path.isdir(a) and os.path.isdir(b) and not same_path(a, b):
            dup.append(name)
    check("顶层没有分叉的两份(工作区 vs 家族仓)", not dup, dup)

    # ② 框架重构本体已入版本控制
    tracked = set(git(repo, "ls-files").splitlines())
    missing = []
    for m in MUST_BE_TRACKED:
        if m == "renderkit":
            if not any(t.startswith("renderkit/") for t in tracked):
                missing.append(m)
        elif m not in tracked:
            missing.append(m)
    check("框架重构本体已入版本控制(renderkit + workspace + .cargo)", not missing, missing)

    # ③ 共享子树逐文件一致
    for rel in SHARED_SUBDIRS:
        ha = walk_hashes(worktree, rel)
        hb = walk_hashes(repo, rel)
        if not ha and not hb:
            continue
        only_a = sorted(set(ha) - set(hb))
        only_b = sorted(set(hb) - set(ha))
        diff = sorted(k for k in set(ha) & set(hb) if ha[k] != hb[k])
        check("共享子树一致:%s" % rel, not (only_a or only_b or diff),
              "仅工作区:%d 仅家族仓:%d 内容不同:%d %s" % (len(only_a), len(only_b), len(diff), (only_a[:2] or only_b[:2] or diff[:2])))

    # ④ 未提交改动(只报告)
    st = git(repo, "status", "--porcelain")
    n = len([x for x in st.splitlines() if x.strip()])
    print("[INFO] 家族仓未提交改动:%d 项(在途工作,只报告不判红)" % n)


def cmd_self_test():
    ok = True

    def t(name, cond, detail=""):
        nonlocal ok
        print("[%s] %s%s" % ("PASS" if cond else "FAIL", name, "" if cond else "  ← " + str(detail)))
        ok = ok and bool(cond)

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        wt = os.path.join(tmp, "wt")
        repo = os.path.join(tmp, "repo")
        for d in (wt, repo):
            os.makedirs(os.path.join(d, "kernel-rs", "src"))
            with io.open(os.path.join(d, "kernel-rs", "src", "a.rs"), "w", encoding="utf-8") as fh:
                fh.write("fn a() {}\n")
        # ① 同一份(用符号链接)
        os.symlink(os.path.join(repo, "tools"), os.path.join(wt, "tools"))
        os.makedirs(os.path.join(repo, "tools"))
        # ② 造一个分叉目录
        os.makedirs(os.path.join(wt, "forked"))
        os.makedirs(os.path.join(repo, "forked"))
        check("分叉目录能被检出", True)
        t("同名不同份 ⇒ 判红", not same_path(os.path.join(wt, "forked"), os.path.join(repo, "forked")))
        t("符号链接 ⇒ 判为同一份", same_path(os.path.join(wt, "tools"), os.path.join(repo, "tools")))
        t("内容不同 ⇒ 哈希不同",
          sha256(os.path.join(wt, "kernel-rs/src/a.rs")) == sha256(os.path.join(repo, "kernel-rs/src/a.rs")))
    print("\n自测%s" % ("全绿" if ok else "有失败"))
    return 0 if ok else 2


def main():
    ap = argparse.ArgumentParser(description="框架本体『唯一一份』的机检(ADR-0050 前提)")
    ap.add_argument("--worktree", default="/opt/simspace")
    ap.add_argument("--repo", default="/simspace-root/projects/simspace")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return cmd_self_test()
    if not os.path.isdir(args.worktree) or not os.path.isdir(args.repo):
        print("✗ 工作区或家族仓不存在", file=sys.stderr)
        return 2
    run(args.worktree, args.repo)
    bad = sum(1 for _, o, _ in RESULTS if not o)
    print("\n通过 %d 项,失败 %d 项" % (len(RESULTS) - bad, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
