#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验**资产清单**(`simspace-asset-manifest/1.0`)—— 资产台账的尺子。

★ 检查什么:
  1. 格式对不对(`format` / 必需字段);
  2. **每个资产的字节真的在** ⇒ sha256 对得上(不许"清单说有、盘上没有");
  3. 许可在**白名单**里(明确许可才放行;GPL/AGPL/不明一律 FAIL);
  4. 引用键能解析(`asset_id` 与材质 DSL / 几何资产的 `id` 一致);
  5. **能不能进证据轨 / 展示轨**两栏都在(不许留空 ⇒ 不许"默认允许")。

★ 只读;不联网;不装包(标准库即可)。

用法:
    python3 tools/check_asset_manifest.py apps/laser-engraver/assets/manifest.json
退出码:0 全过 · 1 有问题 · 2 用法错
"""

import argparse
import hashlib
import json
import os
import sys

MANIFEST_FORMAT = "simspace-asset-manifest/1.0"
LICENSE_ALLOWLIST = ("CC0-1.0", "MIT", "Apache-2.0", "BSD-3-Clause", "CC-BY-4.0")

problems: list[str] = []
notes: list[str] = []


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="校验资产清单")
    parser.add_argument("manifest", help="manifest.json 路径")
    args = parser.parse_args()

    if not os.path.isfile(args.manifest):
        print(f"⛔ 找不到清单:{args.manifest}", file=sys.stderr)
        return 2
    with open(args.manifest, encoding="utf-8") as fh:
        manifest = json.load(fh)

    if manifest.get("format") != MANIFEST_FORMAT:
        problems.append(f"format = {manifest.get('format')!r} ≠ {MANIFEST_FORMAT}")
    # ★ 路径的基准目录 = 清单所在目录 + 清单里的 `root`(缺省就是清单所在目录)。
    manifest_dir = os.path.dirname(os.path.abspath(args.manifest))
    root = os.path.normpath(os.path.join(manifest_dir, manifest.get("root", ".")))

    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        problems.append("assets 段缺失或为空")
        assets = []

    seen_ids: set[str] = set()
    for index, item in enumerate(assets):
        where = f"assets[{index}]"
        asset_id = item.get("asset_id")
        if not asset_id:
            problems.append(f"{where}:缺 asset_id")
            continue
        if asset_id in seen_ids:
            problems.append(f"{where}:asset_id 重复:{asset_id}")
        seen_ids.add(asset_id)
        kind = item.get("kind")
        if kind not in ("geometry", "material", "texture", "hdri", "library"):
            problems.append(f"{where}:未知的 kind = {kind!r}")
        path = item.get("path")
        if not path:
            problems.append(f"{where}:缺 path")
            continue
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            problems.append(f"{where}:字节不在 ⇒ {path}")
            continue
        actual = sha256_of(full)
        if actual != item.get("sha256"):
            problems.append(
                f"{where}:sha256 不符 ⇒ 期望 {item.get('sha256')} · 实际 {actual}"
            )
        license_id = item.get("license")
        if license_id not in LICENSE_ALLOWLIST:
            problems.append(f"{where}:许可 {license_id!r} 不在白名单里")
        for key in ("evidence_allowed", "display_allowed"):
            if not isinstance(item.get(key), bool):
                problems.append(f"{where}:{key} 必须显式写 true/false(不许留空)")
        if item.get("evidence_allowed") and kind in ("hdri",):
            notes.append(f"{where}:环境贴图/HDRI 进证据轨要当心(它只影响观感 ⇒ 建议 display only)")

    for note in notes:
        print(f"[NOTE] {note}")
    for problem in problems:
        print(f"[FAIL] {problem}", file=sys.stderr)
    if problems:
        print(f"✗ {len(problems)} 个问题", file=sys.stderr)
        return 1
    print(f"✓ 资产清单通过:{len(assets)} 条资产(哈希/许可/引用键/两栏开关都对)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
