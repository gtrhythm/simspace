#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把演示页 `index.html` 打成**自包含**的一份 `index-standalone.html`。

★ **为什么要它**:`index.html` 用**相对路径**引视频/图片 ⇒ 单独把 html 拷走(或放到
  别的目录下)就会**裂图**。自包含版把每个媒体文件**内联成 base64 的 data URI**
  ⇒ 一份 html 拷到任何地方都能放。

★ **怎么用**:
    python3 tools/make_standalone_html.py --html media/demo/index.html \
        --out media/demo/index-standalone.html

★ **只读输入 + 只写一个输出**:不改源 html、不改媒体文件。

★ 放 `tools/` 下 ⇒ 符合仓库纪律(`tools/` 之外一处 Python 都不许有):
  这里放的是**测量与打包脚本**,不是内核实现。

用法:
    python3 tools/make_standalone_html.py --html <源 html> [--out <输出 html>] [--base <基准目录>]
"""

import argparse
import base64
import os
import re
import sys

# 媒体类型 → (MIME, data URI 前缀)
MIME_BY_EXT = {
    ".mp4": ("video/mp4", "data:video/mp4;base64,"),
    ".png": ("image/png", "data:image/png;base64,"),
    ".jpg": ("image/jpeg", "data:image/jpeg;base64,"),
    ".jpeg": ("image/jpeg", "data:image/jpeg;base64,"),
    ".gif": ("image/gif", "data:image/gif;base64,"),
    ".webp": ("image/webp", "data:image/webp;base64,"),
}

# 匹配 src="..." / href="..."(只取双引号形式;本页就是双引号)
SRC_RE = re.compile(r'\b(src|href)="([^"]+)"')


def inline_media(html_text, base_dir):
    """把 html 里指向本地文件的 src/href 换成 base64 data URI。"""
    stats = {"inlined": 0, "skipped": 0}
    missing = []

    def replace(match):
        attr, url = match.group(1), match.group(2)
        # 只处理本地相对路径:跳过 http(s)://、data:、#锚点。
        if url.startswith(("http://", "https://", "data:", "#", "mailto:")):
            stats["skipped"] += 1
            return match.group(0)
        ext = os.path.splitext(url)[1].lower()
        if ext not in MIME_BY_EXT:
            stats["skipped"] += 1
            return match.group(0)
        path = os.path.normpath(os.path.join(base_dir, url))
        if not os.path.isfile(path):
            missing.append(url)
            stats["skipped"] += 1
            return match.group(0)
        with open(path, "rb") as handle:
            payload = base64.b64encode(handle.read()).decode("ascii")
        stats["inlined"] += 1
        return f'{attr}="{MIME_BY_EXT[ext][1]}{payload}"'

    out = SRC_RE.sub(replace, html_text)
    return out, stats, missing


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="把演示页打成自包含(内联 base64)的一份 html")
    parser.add_argument("--html", required=True, help="源 html(相对路径)")
    parser.add_argument("--out", help="输出 html(缺省 = <源>.standalone.html 同目录)")
    parser.add_argument("--base", help="媒体基准目录(缺省 = 源 html 所在目录)")
    args = parser.parse_args(argv)

    html_path = args.html
    if not os.path.isfile(html_path):
        print(f"✗ 读不到源 html:{html_path}", file=sys.stderr)
        return 1
    base_dir = args.base or os.path.dirname(os.path.abspath(html_path))
    out_path = args.out or os.path.join(
        os.path.dirname(os.path.abspath(html_path)), "index-standalone.html")

    with open(html_path, "r", encoding="utf-8") as handle:
        text = handle.read()

    out_text, stats, missing = inline_media(text, base_dir)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(out_text)

    size_in = os.path.getsize(html_path)
    size_out = os.path.getsize(out_path)
    print(f"内联媒体 {stats['inlined']} 个 · 跳过 {stats['skipped']} 个")
    if missing:
        print(f"⚠ 下列引用的文件不存在(保持原样未内联):{', '.join(missing)}", file=sys.stderr)
    print(f"源 {size_in} 字节 ⇒ 输出 {size_out} 字节({out_path})")
    if missing:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
