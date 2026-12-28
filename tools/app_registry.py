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


def load_app_manifest(root: str) -> dict:
    """读 `<root>/tools/apps.json` 的**完整**内容(缺文件 ⇒ 空字典)。

    ★ 为什么要「完整」而不是只用 `load_app_list`:
      清单里除了 app 名单,还有**配置数据段**(`names` 设备短名 · `manufacturing_generator`
      每台的制造包生成器命令)⇒ ⇒ 报告/清单类工具不许各自硬编码一张 NAME 表
      ⇒ ⇒ 读清单本体。★ 清单文件缺失 ⇒ 返回 {} ⇒ 调用方**不许**因此崩:
      名字缺失时退回 app id 本身(可见、不撒谎)。
    """
    path = os.path.join(root, MANIFEST)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_app_names(root: str) -> dict:
    """清单里的**设备短名**映射(`names` 段)。缺 ⇒ 空字典。

    ★ 用法:`NAME.get(app, app)` ⇒ 清单里没有的名字**退回 app id 本身**
      ⇒ 宁可显示 id(可见、可查),也不显示一个编出来的名字。
    """
    doc = load_app_manifest(root)
    names = doc.get("names")
    if not isinstance(names, dict):
        return {}
    return {str(k): str(v) for k, v in names.items()}


def load_manufacturing_generators(root: str) -> dict:
    """清单里的**每台制造包生成器命令**(`manufacturing_generator` 段)。缺 ⇒ 空字典。"""
    doc = load_app_manifest(root)
    gens = doc.get("manufacturing_generator")
    if not isinstance(gens, dict):
        return {}
    out = {}
    for k, v in gens.items():
        if isinstance(v, (list, tuple)) and v:
            out[str(k)] = [str(x) for x in v]
    return out


def load_order_package_spec(root: str) -> dict:
    """清单里的**下单包 CAD 声明**(`order_package` 段)⇒ 按 app 解析。

    ★ 返回 `{app: spec}`:`spec` = `{"cad": [{"key","src","row"}, …], "required_cad": [...], "cad_note": "..."}`。
    ★ app 没有自己的段 ⇒ 用 `default` 段 ⇒ ⇒ **四台不用在清单里逐台重写**。
    ★ 清单里没有 `order_package` 段 ⇒ 返回 `{}` ⇒ 调用方**不许**因此崩:
      拿不到声明 ⇒ 就没有 CAD 要带(而不是"带四台那三档")⇒ 缺件由调用方按未交付登记。
    """
    doc = load_app_manifest(root)
    block = doc.get("order_package")
    if not isinstance(block, dict):
        return {}
    default = block.get("default")
    default = default if isinstance(default, dict) else {}
    out: dict[str, dict] = {}
    for app in doc.get("apps") or []:
        spec = block.get(str(app))
        spec = spec if isinstance(spec, dict) else default
        if not isinstance(spec, dict):
            continue
        cad = []
        for c in spec.get("cad") or []:
            if isinstance(c, dict) and c.get("key"):
                cad.append({str(k): v for k, v in c.items()})
        req = spec.get("required_cad")
        out[str(app)] = {
            "cad": cad,
            "required_cad": [str(x) for x in req] if isinstance(req, list) else [c["key"] for c in cad],
            "cad_note": str(spec.get("cad_note") or ""),
        }
    return out


def explicit_exemption(root: str, app: str, code: str) -> str | None:
    """**显式豁免**(ADR-0076):该 app 是否在**自己的** `catalog/fidelity.json` 里登记了
    「这件交付物还没交 + 为什么」。

    ★ 口径(见 docs/adr/0076-gate-explicit-exemption.md):
      ① 登记写在 `apps/<app>/catalog/fidelity.json` 的 `known_boundaries` 里,
         条目 `{"code": "<交付物>", "level": "缺口"|"未交付", "detail": "<原因>"}`;
      ② **原因不许为空**(空的等于没登记);
      ③ 有登记 ⇒ 打印「未交付」(**不判红**)⇒ ⚠ **豁免 ≠ 通过**:输出行不许显示 ✓;
      ④ 没有登记 ⇒ **判红**;
      ⑤ 豁免只对「**交付物是否存在**」这一层有效 ⇒ 判据/哈希/几何 一律照旧红。
    ★ 返回 `"<detail>(<level>)"`;没有登记 ⇒ None。
    """
    p = os.path.join(root, "apps", str(app), "catalog", "fidelity.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    for b in (doc.get("known_boundaries") or []):
        if not isinstance(b, dict):
            continue
        if str(b.get("code") or "").strip() != str(code):
            continue
        detail = str(b.get("detail") or "").strip()
        if not detail:
            continue
        return "%s(%s)" % (detail, b.get("level") or "缺口")
    return None


def load_space_files(root: str) -> dict:
    """清单里的**每台 app 的空间定义文件名**(`space_file` 段)⇒ `{app: 文件名}`。

    ★ 文件名**相对** `apps/<app>/space/`(不带目录前缀)。
    ★ 为什么必须显式登记(2026-12-28 实测):文件名字面量**不等于 app id**
      (`coffee-switch-actuator` → `cs-actuator.json` · `laser-engraver` → `le-engraver.json`)
      ⇒ ⇒ 也**不能**用「目录里唯一的 json」当候选(激光雕刻机的 space/ 里有 **5** 个 json)
      ⇒ ⇒ 只能显式登记 ⇒ ⇒ 本函数是**唯一**读它的地方。
    """
    doc = load_app_manifest(root)
    sf = doc.get("space_file")
    if not isinstance(sf, dict):
        return {}
    return {str(k): str(v) for k, v in sf.items() if v}


def load_assembly_sources(root: str) -> dict:
    """清单里的**每台 app 的装配关系真源位置**(`assembly_source` 段)⇒ `{app: {"external": 路径, "note": …}}`。

    ★ 为什么要显式登记(2026-12-28 实测):装配真源**不一定在仓内**——
      flap-plane 的 `apps/flap-plane/design/joints.json` 是仓外源树
      `/simspace-root/projects/simspace-apps/flap-plane/design/joints.json` 的**副本**;
      rc-plane **只有仓外**(`…/simspace-apps/rc-plane/design/joints.json`,9 条:dowel 5 · slot_pin 2 · press 2)
      ⇒ ⇒ 门禁若只扫仓内 ⇒ **漏掉 rc-plane 的全部装配关系**(实测:门禁第一版把 rc-plane 打成「未声明」)
      ⇒ ⇒ 「装配真源在哪」必须是**配置数据**,不能靠约定猜。
    ★ 目录不存在(交付副本 / 演练副本)⇒ 调用方**跳过 + 点名**,**不许当成「没有关系」**。
    """
    doc = load_app_manifest(root)
    block = doc.get("assembly_source")
    if not isinstance(block, dict):
        return {}
    out: dict[str, dict] = {}
    for app, spec in block.items():
        if isinstance(spec, dict) and spec.get("external"):
            out[str(app)] = {"external": str(spec["external"]),
                             "note": str(spec.get("note") or "")}
    return out


def space_file_for(root: str, app: str) -> tuple[str | None, str]:
    """空间定义文件 = 清单 `space_file` 段 → 约定 `space/<app>.json` ⇒ `(路径|None, 状态)`。

    状态三态(★ 与「有没有声明 / 声明得对不对」同一纪律):
      ``ok``              ⇒ 路径存在(可读)
      ``declared-missing``⇒ **清单声明了但磁盘上没有** ⇒ ⇒ **真缺口** ⇒ 调用方**应判红**
      ``none``            ⇒ 没声明、约定也没命中 ⇒ ⇒ **尚未声明空间定义** ⇒ 调用方可**显式跳过**

    ★ 调用方不许把 `declared-missing` 当成 `none` 静默跳过 —— 那正是「静默漏检」:
      清单说了这台 app 有空间定义,磁盘上却没有 ⇒ 说明交付没落地 ⇒ 必须可见。
    """
    files = load_space_files(root)
    rel = files.get(app)
    if rel:
        p = os.path.join(root, "apps", app, "space", rel)
        return (p, "ok") if os.path.exists(p) else (p, "declared-missing")
    cand = os.path.join(root, "apps", app, "space", "%s.json" % app)
    if os.path.exists(cand):
        return cand, "ok"
    return None, "none"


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
