#!/usr/bin/env python3
"""树哈希快照 —— 在**没有版本控制**的工作区里,替代 `git diff` 的"改了什么"证据。

## 为什么有它

`/opt/simspace` **不在版本控制下**(整棵树上没有 `.git`)⇒ 每一轮施工之后,
"这一轮到底动了哪些文件、字节有没有变"**没有可查的出处**⇒ 交接时只能靠自述。

⇒ 这个脚本给每一轮留一份**可比的字节级快照**:
开工前留一份 `before`,收工后留一份 `after`,两份一比 ⇒ 改动清单**可复核**。

## 用法

```bash
python3 tools/tree_hashes.py --label before-G2 > artifacts/audit/tree-before-G2.txt
python3 tools/tree_hashes.py --label after-G2  > artifacts/audit/tree-after-G2.txt
diff artifacts/audit/tree-before-G2.txt artifacts/audit/tree-after-G2.txt
```

★ 输出是**排序稳定的** `sha256  相对路径` 清单 ⇒ 可以直接 `diff`。
★ 默认只扫"施工面"(渲染源码 / 机检 / 文档 / **整棵应用树** / 基准图)⇒
  不扫 `target/`、`__pycache__`、**运行产物目录**(`out/`)与**超大文件**(> 8 MiB)。
★ **G5.5 补全**:扫描面原先漏了 `apps/laser-engraver/space/`(空间定义 · 一等输入)与
  `apps/laser-engraver/materials-g4/` ⇒ 现在直接扫 `apps/laser-engraver` 整棵。
★ **G8.5 补全**:又漏了 `apps/benchmark/`(G8 的基准场景 · 对拍报告 · 13n 实验产物)
  ⇒ 现在直接扫 `apps/benchmark` 整棵(否则 G8 的产物在快照里"消失")。
★ `--paths` 可以自定义目录;`--include` 可以加后缀过滤。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys

# ★ 默认扫描面:**渲染源码 + 机检 + 文档 + 资产 + 基准图**。
# ★ **G5.5 补全**(lead 复核发现的工具缺口):原来的扫描面**漏了**
#   · `apps/laser-engraver/space/` —— **空间定义是一等输入**(渲染的机位/几何全从它来)⇒
#     漏了它 ⇒ "输入面变了"这件事**快照里看不见**;
#   · `apps/laser-engraver/materials-g4/` —— G4 的新材质(玻璃/清漆/丝绸/拉丝金属)。
#   ⇒ 现在**直接扫 `apps/laser-engraver`**(整棵应用树),再按下面的规则排掉
#     **运行产物目录**与**超大文件**。
DEFAULT_PATHS = (
    "renderkit/src",
    "tools",
    "docs/design",
    "conformance",
    "apps/laser-engraver",
    # ★ **G8.5 补全**:G8 的产物全在 `apps/benchmark/`(基准场景 · 对拍报告 ·
    #   13n 刺激对 · 分离度报告)⇒ 不扫它 ⇒ G8 的产物在快照里"消失"⇒
    #   归属对账会把它算到别的一轮头上。
    "apps/benchmark",
    "media/demo/quality/refs",
    "review",
)

# ★ 永远跳过的东西(构建产物 / 缓存 / **运行产物** / 体积大且与源码无关)。
SKIP_DIRS = {
    "target",
    "__pycache__",
    ".git",
    "node_modules",
    ".cargo",
    # ★ **运行产物**(每次跑都变 ⇒ 进了快照就是噪声):`apps/laser-engraver/run/out/`。
    "out",
    "tmp",
    "temp",
    ".venv",
    "venv",
}
SKIP_SUFFIXES = (".pyc", ".bak", ".orig")

# ★ **超大文件跳过**(与源码/输入无关的大块二进制 ⇒ 哈希它只会让快照变慢变肥)。
MAX_FILE_BYTES = 8 * 1024 * 1024


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect(paths: list[str], includes: list[str]) -> tuple[list[str], list[str]]:
    found: list[str] = []
    skipped_big: list[str] = []
    for root_path in paths:
        if not os.path.exists(root_path):
            continue
        if os.path.isfile(root_path):
            found.append(root_path)
            continue
        for dirpath, dirnames, filenames in os.walk(root_path):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for name in sorted(filenames):
                if name.endswith(SKIP_SUFFIXES):
                    continue
                if includes and not any(name.endswith(suffix) for suffix in includes):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    if os.path.getsize(full) > MAX_FILE_BYTES:
                        skipped_big.append(full)
                        continue
                except OSError:
                    continue
                found.append(full)
    return found, skipped_big


def main() -> int:
    parser = argparse.ArgumentParser(description="树哈希快照(替代 git diff 的证据)")
    parser.add_argument("--label", default="snapshot", help="快照标签(写进首行注释)")
    parser.add_argument("--paths", nargs="*", default=None, help="要扫的路径(缺省 = 施工面)")
    parser.add_argument("--include", nargs="*", default=None, help="只保留这些后缀")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(root)
    paths = args.paths if args.paths else list(DEFAULT_PATHS)
    includes = args.include or []

    print(f"# tree-hash snapshot · label={args.label} · paths={len(paths)}")
    rows = []
    found, skipped_big = collect(paths, includes)
    for path in found:
        try:
            rows.append((sha256_of(path), path))
        except OSError as error:  # 读不到就跳过,但要说出来
            print(f"# WARN 读不到:{path}({error})", file=sys.stderr)
    for digest, path in sorted(rows, key=lambda row: row[1]):
        print(f"{digest}  {path}")
    for path in sorted(skipped_big):
        print(f"# SKIP(> {MAX_FILE_BYTES} 字节):{path}", file=sys.stderr)
    print(f"# total={len(rows)} files", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
