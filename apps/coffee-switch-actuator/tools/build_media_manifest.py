#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「咖啡机开关执行器」的**资产清单**(`simspace-asset-manifest/1.0`)。

> 框架纪律:资产(几何、材质、将来的贴图/HDRI)要能被别人**重新拿到**,并且**知道能不能用**(许可)
> ⇒ 一张清单 + 一串 sha256。
> ★ 本应用的资产全是**仓库内自产的**(程序化生成)⇒ 许可 `CC0-1.0`,`source: procedural`。
> ★ 校验用仓库的尺子:`python3 tools/check_asset_manifest.py apps/coffee-switch-actuator/assets/manifest.json`

用法:
    python3 tools/build_media_manifest.py
"""

from __future__ import annotations

import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
OUT = os.path.join(APP, "assets", "manifest.json")

MANIFEST_FORMAT = "simspace-asset-manifest/1.0"
LICENSE_ALLOWLIST = ("CC0-1.0", "MIT", "Apache-2.0", "BSD-3-Clause", "CC-BY-4.0")

# (说明, kind) —— 路径**自动发现**(CAD 生成器新增件时不用改这里)
NOTE = {
    "finger-30": "弹性压指本体 30 mm 档(PA-CF 12×12;**平放打印**;I_x=1748 mm⁴ ≥ 1500)",
    "finger-35": "弹性压指本体 35 mm 档",
    "finger-40": "弹性压指本体 40 mm 档(目标档;配 45 mm 横杆高)",
    "finger-seat": "压指座(装柱塞弹簧 + 硅胶垫)",
    "lateral-seat": "侧向弹性座(k=4 N/mm、预压 1.5 N、限位 2 mm ⇒ 横向力封顶 9.5 N)",
    "carriage": "滑架(横杆)",
    "lift-cam": "抬起凸轮(复位抬起 1.5 mm ⇒ 残余力 0 N)",
    "limit-block-1": "限动块 1 档(压缩上限 0.8 mm ⇒ 4.7 N)",
    "limit-block-2": "限动块 2 档(1.2 mm ⇒ 6.3 N)",
    "limit-block-3": "限动块 3 档(2.0 mm ⇒ 9.5 N)",
    "motor-mount": "电机座(NEMA17 42×42 面板)",
    "electronics-box": "后侧电路仓",
    "clamp-base": "夹持底板(2D 切割)",
    "left-edge-clip": "左缘挂扣(吃 ±X 反力)",
    "motor-plate": "电机安装板",
    "rail-support-mid": "导轨支撑座(中段;竖向长圆孔 ±5 mm)",
    "rail-support-rear": "导轨支撑座(后段)",
    "rear-hook": "后缘挂钩(吃 +Y 反力与俯仰力矩)",
}


def discover():
    out = []
    stl_dir = os.path.join(APP, "media", "stl")
    if os.path.isdir(stl_dir):
        for name in sorted(os.listdir(stl_dir)):
            if name.endswith(".stl"):
                stem = name[:-4]
                out.append(("asset://cad/%s" % stem, "media/stl/%s" % name, "geometry",
                            NOTE.get(stem, "自制件(3D 打印)")))
    dxf_dir = os.path.join(APP, "media", "dxf")
    if os.path.isdir(dxf_dir):
        for name in sorted(os.listdir(dxf_dir)):
            if name.endswith(".dxf"):
                stem = name[:-4]
                out.append(("asset://cad/%s" % stem, "media/dxf/%s" % name, "geometry",
                            NOTE.get(stem, "自制件(2D 切割/机加)")))
    for rel, asset_id, note in (
            ("media/assembly.svg", "asset://cad/assembly-drawing",
             "总装图(带尺寸标注;俯视 + 侧视)"),
            ("media/assembly.png", "asset://cad/assembly-preview", "总装图预览(PNG)"),
            ("media/usage-demo.mp4", "asset://media/usage-demo",
             "使用说明视频(设计说明动画;数据来自 tools/budget.py 的仿真轨迹)"),
            ("media/usage-demo.gif", "asset://media/usage-demo-gif",
             "使用说明视频的轻量版(12 fps)")):
        if os.path.exists(os.path.join(APP, rel)):
            out.append((asset_id, rel, "library" if "media" in asset_id else "geometry", note))
    return out


def sha256_of(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def main() -> int:
    assets = []
    missing = []
    for asset_id, rel, kind, note in discover():
        full = os.path.join(APP, rel)
        if not os.path.exists(full):
            missing.append(rel)
            continue
        assets.append({
            "asset_id": asset_id,
            "kind": kind,
            "path": rel,
            "sha256": sha256_of(full),
            "license": "CC0-1.0",
            "source": {"id": "procedural", "version": "1.0"},
            "author": "human",
            "acquired_on": "2026-11-22",
            "applies_to_backends": ["cprime"],
            "evidence_allowed": True,
            "display_allowed": True,
            "note": note,
        })

    manifest = {
        "format": MANIFEST_FORMAT,
        "app": "coffee-switch-actuator",
        "root": "..",
        "created": "2026-11-22",
        "policy": {
            "license_allowlist": list(LICENSE_ALLOWLIST),
            "bytes_in_repo": "本清单里的资产都是仓库内自产的(程序化生成)⇒ 字节在仓库里;"
                             "重新生成用 `tools/gen_cad.py` 与 `tools/gen_video.py`",
            "evidence_allowed": "能不能进证据轨(可反查 + 可复现)",
            "display_allowed": "能不能进展示轨(只影响观感)",
        },
        "assets": assets,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=1)
    print("写入 %s:%d 条资产%s" % (OUT, len(assets),
                                   ("(缺 %d 个未生成的: %s)" % (len(missing), ", ".join(missing)))
                                   if missing else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
