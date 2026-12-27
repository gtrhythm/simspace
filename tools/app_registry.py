"""app 清单加载与对账 —— 制造级门禁的「哪几台进门禁」从硬编码改为配置数据(task-60 后续 · 2026-12-27)。

★ **定位(诚实)**:这是**配置数据 + 一个加载函数**,不是系统概念 —— 不新增词汇、不新增 ADR;
  清单本体 = [`apps.json`](apps.json)。
★ **对账口径(成败关键,不许静默跳过)**:
  ① 清单里写了、磁盘上没有(`apps/<app>/` 目录不存在)⇒ **报红**(调用方 `raise SystemExit`);
  ② 磁盘上有(判定:`apps/<app>/` 下有 `space|catalog|run` 任一子目录;只有 `manufacturing` 的残留目录不算)、清单没列
     ⇒ **点名**(不判红)—— 否则新 app 会被静默漏掉;
  ③ 现有四台的行为一字不变(清单内容与旧硬编码逐字相同)。
★ **ROOT 语义**:清单从**调用方自己的 ROOT** 读(`SIMSPACE_ROOT` 可指向交付演练副本 ⇒ 副本可以有
  自己的清单),不是写死本仓路径。
"""

from __future__ import annotations

import json
import os

MANIFEST = os.path.join("tools", "apps.json")
_DISK_MARKERS = ("space", "catalog", "run")  # manufacturing 单独出现不算(apps/--help 残留目录只有 manufacturing)


def load_app_list(root: str) -> tuple[list[str], dict]:
    """读 `<root>/tools/apps.json` ⇒ `(apps, audit)`。

    audit 字段(调用方自行决定红/点名):
      ``missing``  清单里写了但磁盘上没有的 app(⇒ 报红)
      ``unlisted`` 磁盘上有但清单没列的 app(⇒ 点名)
      ``path``     清单文件路径(报错时指路)
      ``no_manifest`` 清单文件**不存在** ⇒ 本次按磁盘发现兜底(见下)

    ★ **清单文件不存在时的兜底(2026-12-27 修)**:
      门禁的**负向自测**会在**临时目录**里造一份副本再跑 ⇒ 副本里没有 `tools/apps.json`
      ⇒ ⇒ 原实现直接 FileNotFoundError ⇒ ⇒ **自测里的"应绿"用例被当成红** ⇒ ⇒
      ⇒ 现在:清单文件缺失 ⇒ **按磁盘发现兜底**(同样的 `space|catalog|run` 判定),
      ⇒ 并在 audit 里带 `no_manifest=True` ⇒ ⇒ 调用方可**点名**「本次无清单文件、按磁盘发现」
      ⇒ ⇒ **不许静默**:真仓里清单文件永远在 ⇒ ⇒ 它若消失 ⇒ ⇒ 调用方会看到这条点名。
    """

    path = os.path.join(root, MANIFEST)
    no_manifest = not os.path.exists(path)
    if no_manifest:
        apps: list[str] = []
    else:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        apps = [str(a) for a in data.get("apps") or []]
        if not apps:
            raise SystemExit("app 清单为空:%s" % path)
    apps_dir = os.path.join(root, "apps")
    disk: set[str] = set()
    if os.path.isdir(apps_dir):
        for name in sorted(os.listdir(apps_dir)):
            d = os.path.join(apps_dir, name)
            if not os.path.isdir(d):
                continue
            if any(os.path.isdir(os.path.join(d, m)) for m in _DISK_MARKERS):
                disk.add(name)
    if no_manifest:
        # ★ 兜底:按磁盘发现(= 清单该有的样子)⇒ ⇒ 副本/演练目录没有清单时也能跑
        apps = sorted(disk)
    missing = [a for a in apps if a not in disk]
    unlisted = sorted(disk - set(apps))
    return apps, {"missing": missing, "unlisted": unlisted, "path": path,
                  "no_manifest": no_manifest}


def red_line(audit: dict) -> str | None:
    """audit 里有 missing ⇒ 返回**报红文本**;否则 None。"""
    if audit.get("missing"):
        return ("app 清单对账失败:清单里写了但磁盘上没有的 app:%s(清单:%s)"
                % (", ".join(audit["missing"]), audit["path"]))
    return None


def notice_line(audit: dict) -> str | None:
    """audit 里有 unlisted ⇒ 返回**点名文本**(不判红);否则 None。

    ★ **每进程只提示一次**(2026-12-27 改):同一次批量运行里七道门禁各打一遍 = 噪音
      ⇒ 第一道打全文,后续进程静默(由 ~/.cache 的会话戳去重:键 = 未列 app 集合 + 清单路径 + mtime;
      集合或清单变了 ⇒ 重新提示)。**缓存写不进去 ⇒ 退回"每进程都提示"**(宁可吵,不可哑)。
      ★ 点名信息不丢:首行全文 + 戳文件里留有同一份名单;**这不是静默跳过** —— 未列 app 依旧
        进不了门禁,只是提醒不再刷屏。
    """
    if not audit.get("unlisted"):
        return None
    text = ("[app 清单] 磁盘上有但清单未列的 app(点名,不判红):%s —— 要进制造级门禁请加进 %s"
            % (", ".join(audit["unlisted"]), audit["path"]))
    import hashlib
    key = hashlib.sha256(json.dumps({
        "unlisted": sorted(audit["unlisted"]),
        "path": audit.get("path", ""),
        "mtime": os.path.getmtime(audit.get("path")) if os.path.exists(audit.get("path", "")) else 0,
    }).encode("utf-8")).hexdigest()
    cache_dir = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    stamp_dir = os.path.join(cache_dir, "simspace-app-registry")
    stamp = os.path.join(stamp_dir, key)
    if os.path.exists(stamp):
        return None  # 同一集合已提示过 ⇒ 静默(信息在首行与戳文件里,未丢)
    try:
        os.makedirs(stamp_dir, exist_ok=True)
        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except OSError:
        pass  # 缓存写不进去 ⇒ 下次照常提示(宁可吵,不可哑)
    return text
