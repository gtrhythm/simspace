#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**中心—投影**通用机检(ADR-0050「唯一中心 + 一切皆投影」的执行器)。

★ 这份工具是什么:那条约定的**执法者**。
  它**不认识任何具体应用** —— 不写死应用名、应用目录、量名 ⇒ **对任意应用同一套判据**。

★ 四条不变式(ADR-0050 §D2)与本工具判据的对应关系:
  · **CP-1 单源**       → 判据 3「单源性」    : 同一量名在中心只登记一次;跨投影引用同一量时值必须一致。
  · **CP-2 单向**       → 判据 4「单向性」    : 中心侧**不得回读**投影产物(``open``/``read_text``/
                                          ``load``/``Path`` 把投影当输入);不得出现投影产物的 sha256;
                                          **仅提到文件名不判红**;**校验脚本不算中心侧**。
  · **CP-3 完备可追源** → 判据 1「覆盖性」+ 判据 2「一致性」+ 判据 9「落点接地」
                                          : 投影出去的每个量都要在中心派生量表里找到**逐位相等**的来源,
                                          且**产物里那个数**确实等于登记值(三方一致才算闭环)。
  · **CP-4 判定隔离**   → 判据 5「判定隔离」  : 投影在场 / 移开,中心判定结论必须逐字段相同。
  另有三条附加判据:格式合规 / 投影文件存在 / 空投影检测。

★ 三种登记格式(字段名与语义照抄,不增不减):
  · 中心登记 `simspace-center/1.0`        —— 场景定义 + 内核信封 + 派生量表(+ 可选台账)
  · 投影登记 `simspace-projection/1.0`     —— 一个应用一份:投影清单(形态 / 产物文件 / 来源表)
  · 来源表 `simspace-projection-sources/1.0` —— 一个投影一份:被投影出去的量 → 中心派生量名 + 值 + 量纲
                                            + **target(落点,必填)**:该量在产物里的位置

★ 来源表条目的落点格式:
    "量名": {"value": 0.024, "dim": "m^3/s", "center_quantity": "量名",
             "target": {"file": "../simspace/v4-calc.json", "pointer": "/design/Q_m3_s"}}
  · JSON 产物:``pointer`` = **JSON Pointer**(``/a/b/0``;数组用下标)
  · CSV  产物:``{"file": "...", "row": 2, "column": "展开尺寸X"}``(row 含表头、1-based;column 为表头原文)
  · 文本类  :``pointer`` 为 ``null`` ⇒ 只校验"落点文件存在且条目已登记",值**不机器校验**
  · ``target.file`` 相对**来源表所在目录**解析

用法:
    python3 tools/check_projections.py --center <中心登记.json> --registry <投影登记.json> \
        [--judge-cmd "<跑中心判定的命令>"] [--scan-values] [--json]
    python3 tools/check_projections.py --self-test      # 内置样例自测(**不往仓库写任何文件**)

★ ``--judge-cmd`` 必须给**输出确定**的判定命令(建议用自检/台账这类只打印结论的命令);
  **别直接用内核信封** —— ``simspace-kernel --envelope`` 的输出带 ``wall_seconds``(逐次不同)
  ⇒ 会被判成 ERROR「判定命令本身不确定」,而不是"投影影响了判定"。

退出码:0 全绿 · 1 有 FAIL/ERROR · 2 用法错
"""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ---- 格式常量(判据 6「格式合规」的唯一依据) ---------------------------------

CENTER_FORMAT = "simspace-center/1.0"
REGISTRY_FORMAT = "simspace-projection/1.0"
SOURCES_FORMAT = "simspace-projection-sources/1.0"

#: 投影形态的受控词汇(ADR-0050 §D4)
#: ★ v6:新增 manufacture-cad —— **CAD 几何产物**也是投影(它的落点是几何量,不是 JSON Pointer)
PROJECTION_KINDS = ("physics", "manufacture", "manufacture-cad", "purchase",
                     "document", "visual", "verification")

#: 派生量的两个入口(ADR-0050 §D3):内核信封探针 / 求解器产物
# ★ v5:第三类出处 —— product(出处是**产物文件**:选型/采购类量不是求解器算出来的)
SOURCE_KINDS = ("envelope", "solver", "product")

SHA256_RE = re.compile(r"^sha256:[0-9a-fA-F]{64}$")

JUDGE_TIMEOUT = 300   #: 判定命令超时(秒)—— 宁可报错,不要挂死
TAIL_LEN = 200        #: 判定命令输出尾部保留字数(判据 5 失败时要"如实报告")
SCAN_SAMPLES = 10     #: --scan-values 最多列几个样例

#: 校验脚本的文件名样式(ADR-0050 CP-2 ④:校验脚本**不算中心侧** —— 机检读投影是它的职责)
VERIFY_SCRIPT_RE = re.compile(
    r"(^|[_\-.])(check|verify|verifier|test|selftest|selfcheck|audit)([_\-.]|$)", re.IGNORECASE)

#: 回读/写出 的调用样式(ADR-0050 CP-2 ①)
CALL_RE = re.compile(
    r"\b(open|read_text|read_bytes|readlines|load|loads|Path|read_csv|loadtxt"
    r"|dump|write_text|write_bytes|to_csv|writerow|writerows)\s*\(")
READ_CALLS = ("read_text", "read_bytes", "readlines", "load", "loads", "read_csv", "loadtxt")
WRITE_CALLS = ("dump", "write_text", "write_bytes", "to_csv", "writerow", "writerows")
OPEN_MODE_RE = re.compile(r"""['"]([rwax]\+?|rb|wb|ab|xb|r\+b|w\+b)['"]""")


# =============================================================================
# 小工具
# =============================================================================

def _tail(text, n=TAIL_LEN):
    """输出尾部(超长则截断并标出"前面被截掉")。"""
    if not text:
        return ""
    text = text.strip()
    if len(text) <= n:
        return text
    return "…(前 %d 字被截断)" % (len(text) - n) + text[-n:]


def _resolve(base_dir, rel):
    """把登记里的路径解析成绝对路径:相对路径相对 **base_dir**;已是绝对路径则原样使用。"""
    p = Path(str(rel))
    if not p.is_absolute():
        p = Path(base_dir) / p
    try:
        return p.resolve()
    except Exception:
        return p.absolute()


def _sha256_of(path):
    """文件内容的 sha256(十六进制,不带前缀)。"""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_text(path):
    """读文本文件;读不到返回 None(不抛异常)。"""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None


def _values_equal(a, b, tolerance):
    """逐位相等判定。
    · 中心**显式声明了** ``tolerance`` ⇒ 允许该容差(中心可有可无;没有就严格相等);
    · 没有容差 ⇒ 必须 ``==`` 成立(对 float 亦成立)。
    · ★ **数值 vs 带单位的文本**:登记值是数值、产物单元格是 "58.2%" 这类文本 ⇒
      先把文本解析成数值再比(允许中心声明的容差);解析不了才走严格相等。
    """
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        _na, _nb = _as_number(a), _as_number(b)
        if _na is not None and _nb is not None:
            a, b = _na, _nb
        else:
            return a == b
    if tolerance is not None:
        if not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
            return False
        return abs(a - b) <= tolerance
    return a == b


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# =============================================================================
# 落点(target):把来源表里的量接到产物的具体位置
# =============================================================================

def _json_pointer(doc, pointer):
    """按 RFC 6901 的 JSON Pointer 取值 ⇒ (found, value)。
    ``/a/b/0`` 取 ``doc["a"]["b"][0]``;``~1`` ⇒ ``/``、``~0`` ⇒ ``~``。
    """
    if pointer is None or pointer == "":
        return True, doc
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        return False, None
    node = doc
    for raw in pointer.split("/")[1:]:
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict):
            if token not in node:
                return False, None
            node = node[token]
        elif isinstance(node, list):
            if not token.isdigit():
                return False, None
            index = int(token)
            if index >= len(node):
                return False, None
            node = node[index]
        else:
            return False, None
    return True, node


def _pointer_of(parts):
    """给 JSON Pointer 片段做转义(``~`` ⇒ ``~0``、``/`` ⇒ ``~1``)。"""
    return str(parts).replace("~", "~0").replace("/", "~1")


def _json_leaves(doc, pointer=""):
    """遍历 JSON 的所有叶子 ⇒ 产出 (JSON Pointer, 值)。"""
    if isinstance(doc, dict):
        for key, value in doc.items():
            child = "%s/%s" % (pointer, _pointer_of(key))
            for item in _json_leaves(value, child):
                yield item
    elif isinstance(doc, list):
        for index, value in enumerate(doc):
            child = "%s/%d" % (pointer, index)
            for item in _json_leaves(value, child):
                yield item
    else:
        yield pointer, doc


def _csv_table(path):
    """读 CSV ⇒ (表头行, 全部行)。用 utf-8-sig 吃掉 BOM。"""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.reader(fh))


def _as_number(value):
    """单元格文本 ⇒ 能当数字就当数字(否则保持字符串)。

    ★ **允许带单位后缀**(CSV 里常见 "58.2%" / "1.0383 kg" / "4.146 K"):
      剥掉已知单位后缀再解析 ⇒ 登记值是数值、产物里是带单位的文本时也能逐位对上。
      只做"剥后缀取数",**不做任何单位换算**(58.2% 就是 58.2,不等于 0.582)。
    """
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if text and text.lower() not in ("nan", "inf", "-inf", "+inf", "infinity", "-infinity"):
            for unit in ("m³/s", "m^3/s", "m3/s", "mm", "cm", "kg", "mg", "kPa", "rpm",
                         "Hz", "kW", "Pa", "W", "N", "V", "A", "g", "m", "%", "°", "s", "ms"):
                if text.endswith(unit):
                    text = text[: -len(unit)].strip()
                    break
            try:
                return float(text)
            except ValueError:
                return value
    return value


def _same_value(a, b, tolerance):
    """产物值 vs 登记值:数值按数值比(可带容差),字符串按字符串相等。"""
    a = _as_number(a)
    b = _as_number(b)
    if _is_number(a) and _is_number(b):
        if tolerance is not None:
            return abs(a - b) <= tolerance
        return a == b
    return a == b


def _read_target(path, target):
    """按 target 取产物里的实际值 ⇒ (status, value, detail)。
    ``status`` ∈ {"ok", "missing", "error"}。
    ★ **三类落点**(ADR-0050 §D4):
      · JSON Pointer:``{"file":…, "pointer": "/a/b/0"}``
      · CSV 行列    :``{"file":…, "row": 2, "column": "展开尺寸X"}``
      · **几何落点**:``{"file": "…B1-1.dxf", "locator": {"type": "dxf_bbox", "layer": "CUT", "axis": "x"}}``
        —— CAD 产物不是 JSON ⇒ 没有 Pointer 可指 ⇒ 只能**回到几何里把那个数取出来**。
    """
    if not isinstance(target, dict):
        return "error", None, "target 不是对象"
    rel = target.get("file")
    if not isinstance(rel, str) or not rel.strip():
        return "error", None, "target 缺 file"
    file_path = path
    if "row" in target or "column" in target:
        # ---- CSV 落点:{row(含表头、1-based), column(表头原文)} ----
        row = target.get("row")
        column = target.get("column")
        if not isinstance(row, int) or isinstance(row, bool):
            return "error", None, "CSV 落点缺 row(应为含表头的 1-based 行号)"
        if not isinstance(column, str) or not column.strip():
            return "error", None, "CSV 落点缺 column(表头原文)"
        try:
            rows = _csv_table(file_path)
        except Exception as err:
            return "error", None, "CSV 读不出来:%s" % err
        if not rows:
            return "missing", None, "CSV 是空的"
        header = rows[0]
        if column not in header:
            return "missing", None, "落点不存在(表头里没有列 %r)" % column
        column_index = header.index(column)
        if row < 1 or row > len(rows):
            return "missing", None, "落点不存在(行号 %d 越界,共 %d 行)" % (row, len(rows))
        cells = rows[row - 1]
        if column_index >= len(cells):
            return "missing", None, "落点不存在(第 %d 行没有第 %d 列)" % (row, column_index + 1)
        return "ok", cells[column_index], None
    locator = target.get("locator")
    if locator is not None:
        # ---- 几何落点:{type, …} ⇒ 回 CAD 产物里把那个数取出来 ----------------
        if not isinstance(locator, dict):
            return "error", None, "几何落点不是对象"
        try:
            import cad_geom
        except Exception as err:      # pragma: no cover - 工具目录被改动时才会发生
            return "error", None, "几何落点不可用(导不进 cad_geom:%s)" % err
        value, why = cad_geom.resolve(locator, str(file_path))
        if value is None:
            return "missing", None, "几何落点取不到值(%s)" % why
        return "ok", value, None
    pointer = target.get("pointer")
    if pointer is None:
        return "error", None, "target 既没有 pointer 也没有 row/column"
    if not isinstance(pointer, str):
        return "error", None, "pointer 必须是字符串或 null"
    try:
        text = Path(file_path).read_text(encoding="utf-8", errors="replace")
        doc = json.loads(text)
    except Exception as err:
        return "error", None, "产物读不出/不是合法 JSON:%s" % err
    found, value = _json_pointer(doc, pointer)
    if not found:
        return "missing", None, "落点不存在(指针 %s 在产物里没有)" % pointer
    return "ok", value, None


# ---- 产物取数器:按投影 kind 决定"文本里的数"怎么取(ADR-0050 · CP-3 双向覆盖)----
#   strict        : 产物里的值必须是数值(默认:物理/制造/文档/渲染/验证)
#   text-tolerant : 产物里的值可能是**规格文本**(如 "22±0.2 mm"、"3 × 8")⇒ 从文本里取数
KIND_EXTRACTORS = {
    "physics": "strict",
    "manufacture": "strict",
    "manufacture-cad": "strict",    # CAD 几何产物:值必须是数值(几何量不藏在文本里)
    "document": "strict",
    "visual": "strict",
    "verification": "strict",
    "purchase": "text-tolerant",      # 采购件:规格/验收方法里的数藏在文本里
}
_NUM_RE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def numbers_in_text(text):
    """从一段文本里取出所有数字(处理 −(U+2212) 与千分位)"""
    if not isinstance(text, str):
        return []
    t = text.replace("\u2212", "-").replace(",", "")
    out = []
    for m in _NUM_RE.finditer(t):
        try:
            out.append(float(m.group(0)))
        except ValueError:
            pass
    return out


def value_matches_extracted(extracted, registered, tolerance, policy):
    """产物里的值 vs 登记值:按 kind 的取数器规则判"""
    if isinstance(extracted, str) and policy == "text-tolerant":
        nums = numbers_in_text(extracted)
        for n in nums:
            if tolerance is not None:
                if abs(n - registered) <= tolerance:
                    return True, "文本里的数 %g" % n
            elif n == registered:
                return True, "文本里的数 %g" % n
        return False, "文本 %r 里没有 %r" % (extracted[:40], registered)
    return _values_equal(extracted, registered, tolerance), ""

class JsonDoc:
    """读进来的一个 JSON 文档:内容 / 原文 / 错误 / 重复键。"""

    __slots__ = ("obj", "text", "error", "dups")

    def __init__(self):
        self.obj = None
        self.text = ""
        self.error = None
        self.dups = {}     # id(对象) → 该对象里的重复键名


def _read_json(path):
    """读 JSON。
    ★ 用 ``object_pairs_hook`` 把**重复键**抓出来:标准解析器遇到重复键会**静默保留最后一个**
      ⇒ "同一量名在中心只登记一次"这条不变式必须显式核对,不能指望解析器报错。
    """
    doc = JsonDoc()
    dups_by_id = {}

    def hook(pairs):
        table = {}
        repeated = []
        for key, value in pairs:
            if key in table:
                repeated.append(key)
            table[key] = value
        dups_by_id[id(table)] = repeated
        return table

    try:
        doc.text = Path(path).read_text(encoding="utf-8", errors="replace")
    except Exception as err:
        doc.error = "读取失败:%s" % err
        return doc
    try:
        doc.obj = json.loads(doc.text, object_pairs_hook=hook)
    except Exception as err:
        doc.error = "不是合法 JSON:%s" % err
        return doc
    doc.dups = dups_by_id
    return doc


def _walk_dups(doc, node, path="$"):
    """列出文档里所有重复键(位置 + 键名)。"""
    out = []
    if isinstance(node, dict):
        for key in doc.dups.get(id(node), []):
            out.append((path, key))
        for key, value in node.items():
            out.extend(_walk_dups(doc, value, "%s.%s" % (path, key)))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            out.extend(_walk_dups(doc, value, "%s[%d]" % (path, index)))
    return out


#: 构成"文件名"与"哈希"的字符(用于整词匹配,避免 'v.json' 命中 'env.json')
NAME_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")
HEX_CHARS = set("0123456789abcdefABCDEF")


def _find_token(text, token, word_chars):
    """在文本里找 ``token`` 的**整词出现** ⇒ 返回首次命中的位置(-1 = 没命中)。
    ★ 必须整词:投影产物叫 ``v.json`` 时,中心文件里的 ``env.json`` **不算**反向回写。
    """
    if not token:
        return -1
    start = 0
    while True:
        index = text.find(token, start)
        if index < 0:
            return -1
        before = text[index - 1] if index > 0 else ""
        after = text[index + len(token)] if index + len(token) < len(text) else ""
        # 前面:路径分隔符(= 文件名的开头)可以;构词字符不行
        before_ok = (not before) or before in "/\\" or before not in word_chars
        after_ok = (not after) or after not in word_chars
        if before_ok and after_ok:
            return index
        start = index + 1


# =============================================================================
# 判据结果
# =============================================================================

class CheckResult:
    """一条判据的结果:PASS / FAIL / ERROR / SKIP。"""

    __slots__ = ("cid", "title", "status", "detail")

    def __init__(self, cid, title, status, detail):
        self.cid = cid
        self.title = title
        self.status = status
        self.detail = detail

    def as_dict(self):
        return {"id": self.cid, "title": self.title, "status": self.status, "detail": self.detail}


# =============================================================================
# 判定命令的运行与比较
# =============================================================================

class JudgeRun:
    """一次判定命令的执行结果。"""

    __slots__ = ("returncode", "stdout", "stderr", "error")

    def __init__(self, returncode=None, stdout="", stderr="", error=None):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.error = error


def _run_judge(command):
    """在**当前目录**跑判定命令(投影产物在場的那一次)。"""
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=os.getcwd(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=JUDGE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return JudgeRun(error="判定命令超时(>%d 秒)" % JUDGE_TIMEOUT)
    except Exception as err:
        return JudgeRun(error="判定命令无法执行:%s" % err)
    return JudgeRun(returncode=proc.returncode, stdout=proc.stdout or "", stderr=proc.stderr or "")


def _try_json(text):
    """能当 JSON 解析就返回解析结果,否则 None。"""
    if text is None:
        return None
    stripped = text.strip()
    if not stripped or stripped[0] not in "{[":
        return None
    try:
        return json.loads(stripped)
    except Exception:
        return None


def _first_json_diff(a, b, path="$"):
    """两个 JSON 的首个差异位置(没有差异返回 None)。"""
    if isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if key not in a or key not in b:
                return "%s.%s" % (path, key)
            diff = _first_json_diff(a[key], b[key], "%s.%s" % (path, key))
            if diff:
                return diff
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return "%s(长度 %d vs %d)" % (path, len(a), len(b))
        for index, (left, right) in enumerate(zip(a, b)):
            diff = _first_json_diff(left, right, "%s[%d]" % (path, index))
            if diff:
                return diff
        return None
    if isinstance(a, bool) or isinstance(b, bool):
        if a is not b:
            return path
        return None
    if a != b:
        return path
    return None


def _compare_judge_runs(first, second):
    """比较两次判定输出 ⇒ (是否相同, 说明)。"""
    if first.returncode != second.returncode:
        return False, "退出码 %s vs %s 不同" % (first.returncode, second.returncode)
    left_json = _try_json(first.stdout)
    right_json = _try_json(second.stdout)
    if left_json is not None and right_json is not None:
        diff = _first_json_diff(left_json, right_json)
        if diff:
            return False, "判定输出是 JSON,但字段 %s 不同" % diff
        return True, "逐字段相同(JSON)"
    if first.stdout != second.stdout:
        return False, "标准输出逐字节不同(%d vs %d 字节)" % (
            len(first.stdout), len(second.stdout))
    if first.stderr != second.stderr:
        return False, "标准错误逐字节不同(%d vs %d 字节)" % (
            len(first.stderr), len(second.stderr))
    return True, "逐字节相同(%d 字节)" % len(first.stdout)


# =============================================================================
# 机检主体
# =============================================================================

class Checker:
    """中心 + 投影的机检器。"""

    def __init__(self, center_path, registry_path, judge_cmd=None):
        self.center_path = Path(center_path)
        self.registry_path = Path(registry_path)
        self.judge_cmd = judge_cmd

        self.center_doc = JsonDoc()
        self.registry_doc = JsonDoc()
        self.center = None
        self.registry = None
        self.derived = {}
        self.derived_present = False
        self.projections = []
        self.sources_cache = {}

    # ---- 读入 ---------------------------------------------------------------

    @property
    def center_dir(self):
        """中心登记所在目录(中心里的相对路径按它解析)。"""
        return self.center_path.parent

    @property
    def registry_dir(self):
        """投影登记所在目录(登记里的相对路径按它解析)。"""
        return self.registry_path.parent

    def load(self):
        """读入中心登记与投影登记。"""
        self.center_doc = _read_json(self.center_path)
        self.registry_doc = _read_json(self.registry_path)
        self.center = self.center_doc.obj if isinstance(self.center_doc.obj, dict) else None
        self.registry = self.registry_doc.obj if isinstance(self.registry_doc.obj, dict) else None

        if isinstance(self.center, dict):
            derived = self.center.get("derived")
            if isinstance(derived, dict):
                self.derived = derived
                self.derived_present = True

        if isinstance(self.registry, dict):
            projections = self.registry.get("projections")
            if isinstance(projections, list):
                self.projections = [p for p in projections if isinstance(p, dict)]

    def input_error(self):
        """输入层面的问题(读不到 ⇒ 什么都判不了 ⇒ 记 ERROR 而不是 FAIL)。"""
        problems = []
        if self.center_doc.error:
            problems.append("中心登记 %s:%s" % (self.center_path, self.center_doc.error))
        if self.registry_doc.error:
            problems.append("投影登记 %s:%s" % (self.registry_path, self.registry_doc.error))
        if self.center_doc.error is None and self.center is None:
            problems.append("中心登记 %s:顶层不是对象" % self.center_path)
        if self.registry_doc.error is None and self.registry is None:
            problems.append("投影登记 %s:顶层不是对象" % self.registry_path)
        return "; ".join(problems) if problems else None

    def sources_of(self, projection):
        """取某个投影的来源表(读一次,缓存)。"""
        pid = projection.get("id")
        if pid in self.sources_cache:
            return self.sources_cache[pid]
        entry = {"path": None, "obj": None, "error": None, "doc": None}
        rel = projection.get("sources")
        if not isinstance(rel, str) or not rel.strip():
            entry["error"] = "投影登记里没有 sources 路径"
        else:
            path = _resolve(self.registry_dir, rel)
            entry["path"] = path
            doc = _read_json(path)
            entry["doc"] = doc
            if doc.error:
                entry["error"] = doc.error
            elif not isinstance(doc.obj, dict):
                entry["error"] = "来源表顶层不是对象"
            else:
                entry["obj"] = doc.obj
        self.sources_cache[pid] = entry
        return entry

    def artifact_paths(self):
        """全部投影产物文件(相对投影登记目录解析)。"""
        out = []
        for projection in self.projections:
            files = projection.get("files")
            if not isinstance(files, list):
                continue
            for rel in files:
                if isinstance(rel, str) and rel.strip():
                    out.append((projection.get("id"), rel, _resolve(self.registry_dir, rel)))
        return out

    def center_side_files(self):
        """中心侧文件 = 中心登记自身 + 定义 + 信封 + 台账 + 求解器源文件。
        ★ **只扫中心侧** —— 投影登记/来源表里出现中心文件名是**允许**的(那是中心→投影的方向)。
        """
        out = [("中心登记", self.center_path)]
        if isinstance(self.center, dict):
            for key in ("definition", "envelope", "ledger"):
                rel = self.center.get(key)
                if isinstance(rel, str) and rel.strip():
                    out.append(("中心·%s" % key, _resolve(self.center_dir, rel)))
        # 求解器类来源:命令里提到的文件也要扫(求解器是中心侧 ⇒ 它也不许读投影)
        # ★ 去重:同一个求解器文件可能被几百个派生量引用 ⇒ 只登记一次(否则报告爆炸)
        # ★ 排除**校验脚本**:机检/测试脚本**读投影**是它们的职责(核对投影),不是反向依赖
        seen = set()
        for name, entry in self.derived.items():
            if not isinstance(entry, dict):
                continue
            source = entry.get("source")
            if not isinstance(source, dict) or source.get("kind") != "solver":
                continue
            command = source.get("command")
            if not isinstance(command, str):
                continue
            for token in _command_files(command):
                path = _resolve(self.center_dir, token)
                if not path.exists():
                    alternative = Path(os.getcwd()) / token
                    if alternative.exists():
                        path = alternative
                rp = str(path)
                if rp in seen:
                    continue
                seen.add(rp)
                base = path.name
                if re.match(r"^(check|test|verify|audit)|_(check|test|verify|audit)\.py$", base):
                    out.append(("旁证·校验脚本(不属中心侧,跳过:%s)" % base, None))
                    continue
                out.append(("中心·求解器(%s)" % name, path))
        # 去掉 None 占位
        return [(lbl, pth) for lbl, pth in out if pth is not None]

    # ---- 判据 1:覆盖性(CP-3 的"有源"那一半) --------------------------------

    def check_coverage(self):
        """**覆盖性**:来源表里每个 ``center_quantity`` 都必须存在于中心 ``derived``。
        ⇒ 不存在就是**无源数**(FAIL),并明确指出缺哪一个。
        """
        title = "覆盖性"
        problem = self.input_error()
        if problem:
            return CheckResult("coverage", title, "ERROR", "输入不可读:" + problem)

        problems = []
        total = 0
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                problems.append("%s:来源表不可用(%s)" % (pid, entry["error"]))
                continue
            quantities = entry["obj"].get("quantities")
            if not isinstance(quantities, dict):
                problems.append("%s:来源表里没有 quantities 对象" % pid)
                continue
            for qname, quantity in quantities.items():
                total += 1
                if not isinstance(quantity, dict):
                    problems.append("%s/%s:来源表条目不是对象" % (pid, qname))
                    continue
                center_quantity = quantity.get("center_quantity")
                if not isinstance(center_quantity, str) or not center_quantity:
                    problems.append("%s/%s:来源表条目缺 center_quantity" % (pid, qname))
                    continue
                if center_quantity not in self.derived:
                    problems.append("%s/%s:无源数 —— 中心派生量表里没有 %r" % (
                        pid, qname, center_quantity))
        if problems:
            return CheckResult("coverage", title, "FAIL",
                               "%d 个投影登记的 %d 个量中:%s" % (
                                   len(self.projections), total, "; ".join(problems)))
        if not self.derived_present:
            return CheckResult("coverage", title, "FAIL",
                               "中心登记里没有 derived 派生量表 ⇒ 没有任何量有源")
        return CheckResult("coverage", title, "PASS",
                           "%d 个投影 / %d 个登记量全部能在中心派生量表里找到来源" % (
                               len(self.projections), total))

    # ---- 判据 2:一致性(CP-3 的"值相等"那一半) ------------------------------

    def check_consistency(self):
        """**一致性**:来源表的 ``value`` 必须与中心 ``derived[center_quantity].value`` **逐位相等**;
        中心若显式声明了 ``tolerance`` 则允许该容差(中心可有可无);**量纲 dim 不一致也要 FAIL**。
        """
        title = "一致性"
        problem = self.input_error()
        if problem:
            return CheckResult("consistency", title, "ERROR", "输入不可读:" + problem)

        problems = []
        checked = 0
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                problems.append("%s:来源表不可用 ⇒ 值无法核对" % (pid, entry["error"]))
                continue
            quantities = entry["obj"].get("quantities")
            if not isinstance(quantities, dict):
                continue
            for qname, quantity in quantities.items():
                if not isinstance(quantity, dict):
                    continue
                center_quantity = quantity.get("center_quantity")
                if not isinstance(center_quantity, str) or center_quantity not in self.derived:
                    continue        # 无源数由「覆盖性」报,这里不重复
                center_entry = self.derived[center_quantity]
                if not isinstance(center_entry, dict):
                    problems.append("%s/%s:中心派生量 %r 不是对象" % (pid, qname, center_quantity))
                    continue
                if "value" not in center_entry:
                    problems.append("%s/%s:中心派生量 %r 缺 value" % (pid, qname, center_quantity))
                    continue
                checked += 1
                center_value = center_entry.get("value")
                source_value = quantity.get("value")
                tolerance = center_entry.get("tolerance")
                if tolerance is not None and not _is_number(tolerance):
                    problems.append("%s/%s:中心派生量 %r 的 tolerance 不是数字(%r)" % (
                        pid, qname, center_quantity, tolerance))
                    continue
                if not _values_equal(source_value, center_value, tolerance):
                    problems.append("%s/%s:投影值 %r ≠ 中心 %r 的值 %r(必须逐位相等)" % (
                        pid, qname, source_value, center_quantity, center_value))
                # 量纲:不一致也要 FAIL
                center_dim = center_entry.get("dim")
                source_dim = quantity.get("dim")
                if center_dim is not None and source_dim != center_dim:
                    problems.append("%s/%s:量纲 %r ≠ 中心 %r 的量纲 %r" % (
                        pid, qname, source_dim, center_quantity, center_dim))
        if problems:
            return CheckResult("consistency", title, "FAIL", "; ".join(problems))
        return CheckResult("consistency", title, "PASS",
                           "%d 个量与中心逐位相等、量纲一致" % checked)

    # ---- 判据 3:单源性(CP-1) ------------------------------------------------

    def check_single_source(self):
        """**单源性(CP-1 单源)**:同一量名在中心 ``derived`` 只登记一次;
        同一个中心量被多个投影引用时,各投影登记的值必须一致。
        """
        title = "单源性"
        problem = self.input_error()
        if problem:
            return CheckResult("single_source", title, "ERROR", "输入不可读:" + problem)

        problems = []
        # ① 中心派生量表内部的重复登记(JSON 解析器会静默保留最后一个 ⇒ 必须显式抓)
        derived_obj = self.center.get("derived") if isinstance(self.center, dict) else None
        if isinstance(derived_obj, dict):
            for _, key in _walk_dups(self.center_doc, derived_obj, "$.derived"):
                problems.append("中心派生量表里量名 %r 重复登记(全局不得存在第二份手改副本)" % key)

        # ② 跨投影引用同一中心量时值必须一致
        seen = {}      # center_quantity -> [(投影, 量名, 值)]
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                continue
            quantities = entry["obj"].get("quantities")
            if not isinstance(quantities, dict):
                continue
            for qname, quantity in quantities.items():
                if not isinstance(quantity, dict):
                    continue
                center_quantity = quantity.get("center_quantity")
                if not isinstance(center_quantity, str) or not center_quantity:
                    continue
                seen.setdefault(center_quantity, []).append(
                    (pid, qname, quantity.get("value")))
        for center_quantity, uses in sorted(seen.items()):
            if len(uses) < 2:
                continue
            values = [value for _, _, value in uses]
            if any(value != values[0] for value in values):
                detail = "; ".join("%s/%s=%r" % use for use in uses)
                problems.append("多投影对同一中心的值不一致:%s ⇒ %r" % (center_quantity, detail))
        if problems:
            return CheckResult("single_source", title, "FAIL", "; ".join(problems))
        return CheckResult("single_source", title, "PASS",
                           "中心派生量表 %d 个量名无重复登记;%d 个中心量被跨投影引用时值一致" % (
                               len(self.derived), sum(1 for v in seen.values() if len(v) > 1)))

    # ---- 判据 4:单向性(CP-2) ------------------------------------------------

    def check_unidirectional(self):
        """**单向性(CP-2 单向)**:中心侧**不得回读**投影产物。

        ★ 判据的精确含义(2026-11-24 修订 —— 原规则过粗,实测把每个求解器都误报成百条):

        1. **回读**(真正的反向依赖):中心侧的**求解器/生成器**代码里出现把投影产物**当输入**的写法
           ——``open("...v4-calc.json")`` / ``json.load(...v4-calc.json)`` / ``read_text(...)`` / ``Path(...)``
           ⇒ 中心依赖投影 ⇒ **FAIL**。
        2. **哈希回写**:中心侧文件里出现投影产物的 sha256 ⇒ **FAIL**(那是把投影结果抄回中心)。
        3. **仅提到文件名**(例如求解器的说明文字里写"生成 simspace/v4-calc.json")**不判红** ——
           那是**写出方向**的说明。只作 INFO 提示(去重后计数)。
        4. ★ **校验脚本/测试脚本不算中心侧**:机检当然要读投影来核对 ⇒ 读投影是它们的职责。
        """
        title = "单向性"
        problem = self.input_error()
        if problem:
            return CheckResult("unidirectional", title, "ERROR", "输入不可读:" + problem)

        artifacts = []
        for pid, rel, path in self.artifact_paths():
            names = {os.path.basename(str(rel)), path.name}
            digest = None
            if path.is_file():
                try:
                    digest = _sha256_of(path)
                except Exception:
                    digest = None
            artifacts.append((pid, rel, path, sorted(n for n in names if n), digest))

        # ★ v5:中心里允许出现**它自己声明的出处产物**的哈希:
        #   · product 源:出处就是那个产物文件 ⇒ 它的哈希必须在中心里
        #   · solver 源:products_hash 记录了产物哈希(用于复算核对)
        #   ⇒ 只有"**别的**投影产物的哈希"出现在中心,才是反向回写
        allowed_digests = set()
        try:
            _cdir = os.path.dirname(os.path.abspath(self.center_path))
            for _e in (self.derived or {}).values():
                _src = (_e or {}).get("source") or {}
                _prov = (_e or {}).get("provenance") or ""
                if _src.get("kind") == "product" and _prov.startswith("sha256:"):
                    allowed_digests.add(_prov.split(":", 1)[1])
                for _h in (_src.get("products_hash") or {}).values():
                    # ★ 哈希可能带 "sha256:" 前缀,也可能��裸十六进制 ⇒ 两种都收
                    if isinstance(_h, str) and _h:
                        allowed_digests.add(_h.split(":", 1)[1] if ":" in _h else _h)
                # ★ envelope 源:它的出处文件(那个信封)如果**同时是投影产物**,
                #   它的哈希出现在中心是**登记**而不是回写 ⇒ 同样放行
                _f = _src.get("file")
                if _src.get("kind") == "envelope" and _f:
                    _ap = _f if os.path.isabs(_f) else os.path.join(_cdir, _f)
                    if os.path.isfile(_ap):
                        allowed_digests.add(_sha256_of(_ap))
        except Exception:
            pass

        problems = []
        mentions = {}
        notes = []
        scanned = 0
        for label, path in self.center_side_files():
            text = _read_text(path)
            if text is None:
                notes.append("%s 读不到(跳过)" % path)
                continue
            scanned += 1
            for pid, rel, apath, names, digest in artifacts:
                for name in names:
                    # ① 回读:把投影产物**当输入**(open 写模式 / write_text 等**写出方向不算**)
                    for line_no, line in enumerate(text.splitlines(), 1):
                        start = 0
                        while True:
                            index = _find_token(line[start:], name, NAME_CHARS)
                            if index < 0:
                                break
                            index += start
                            kind = _usage_kind(line, index)
                            if kind == "read":
                                problems.append("反向回写:%s 里**读取**了投影产物 %r(第 %d 行 %r)" % (
                                    label, name, line_no, line.strip()[:80]))
                            else:
                                # "mention"(只是提到)/ "write"(写出方向)⇒ 都只作 INFO
                                key = (label, name)
                                mentions[key] = mentions.get(key, 0) + 1
                            start = index + 1
                # ② 哈希回写
                if digest and digest not in allowed_digests:
                    index = _find_token(text, digest, HEX_CHARS)
                    if index >= 0:
                        problems.append("反向回写:%s 里出现投影产物 %r 的 sha256(%s)" % (
                            label, rel, _context(text, index)))
        if problems:
            uniq = []
            for pr in problems:
                if pr not in uniq:
                    uniq.append(pr)
            head = uniq[:8]
            tail = "" if len(uniq) <= 8 else "(共 %d 条,只列前 8)" % len(uniq)
            return CheckResult("unidirectional", title, "FAIL", "; ".join(head) + tail)
        ment = ("; 另:中心侧有 %d 处**仅提到**投影文件名(写出方向的说明,不判红)"
                % sum(mentions.values())) if mentions else ""
        return CheckResult("unidirectional", title, "PASS",
                           "扫了 %d 个中心侧文件(%d 个投影产物):没有回读、没有哈希回写%s%s" % (
                               scanned, len(artifacts), ment,
                               "" if not notes else "(%s)" % "; ".join(notes)))

    # ---- 判据 5:判定隔离(CP-4) ----------------------------------------------

    def check_isolation(self):
        """**判定隔离(CP-4)**:给了 ``--judge-cmd`` 才跑。
        跑两次(产物在场 / 产物临时移开)⇒ 判定输出必须相同。
        ★ 命令失败(退出码非 0)**如实报 ERROR 而不是 PASS**,并把两次输出尾部各 200 字打出来。
        ★ 两次不同时再跑**第三次对照**(产物已归位)以分清"差异由投影造成"与"判定命令自己不确定"。
        """
        title = "判定隔离"
        if not self.judge_cmd:
            return CheckResult("isolation", title, "SKIP",
                               "未提供 --judge-cmd ⇒ 本次未验证 CP-4(判定隔离未覆盖)")
        problem = self.input_error()
        if problem:
            return CheckResult("isolation", title, "ERROR", "输入不可读:" + problem)

        # 第一次:投影产物在場
        first = _run_judge(self.judge_cmd)

        # 第二次:把投影产物临时移开(**移动到临时目录,绝不删除用户文件**)
        stash = None
        moved = []
        second = JudgeRun(error="未执行")
        restore_errors = []
        try:
            stash, moved = self._stash_artifacts()
            second = _run_judge(self.judge_cmd)
        except Exception as err:
            second = JudgeRun(error="判定命令无法执行:%s" % err)
        finally:
            if stash is not None:
                restore_errors = self._restore_artifacts(moved, stash)

        if restore_errors:
            return CheckResult("isolation", title, "ERROR",
                               "移开的投影产物没能全部还原:%s(请检查 %s)" % (
                                   "; ".join(restore_errors), stash))
        if first.error or second.error:
            return CheckResult("isolation", title, "ERROR",
                               "判定命令没能跑起来:在场=%s 移开=%s" % (
                                   first.error or "ok", second.error or "ok"))
        if first.returncode != 0 or second.returncode != 0:
            return CheckResult("isolation", title, "ERROR",
                               "判定命令退出码非 0(在场=%d,移开=%d)⇒ 判定失败,不能算隔离通过;"
                               "在场输出尾部:%s | 移开输出尾部:%s" % (
                                   first.returncode, second.returncode,
                                   _tail(first.stdout + first.stderr),
                                   _tail(second.stdout + second.stderr)))
        same, reason = _compare_judge_runs(first, second)
        if same:
            return CheckResult("isolation", title, "PASS",
                               "投影产物在场 / 移开,两次判定输出%s(移开了 %d 个产物)" % (
                                   reason, len(moved)))

        # ★ 两次不同 ⇒ 还要分清"是投影造成的"还是"判定命令本身不确定"。
        #   再跑**第三次对照**(产物已回到原位):第三次与第一次相同 ⇒ 差异确由投影造成;
        #   第三次也与第一次不同 ⇒ 判定命令自己就不确定(如含 wall_seconds/时间戳)⇒ 不能赖投影。
        third = _run_judge(self.judge_cmd)
        if third.error:
            return CheckResult("isolation", title, "ERROR",
                               "投影影响了判定:%s;但第三次对照没能跑起来:%s;"
                               "在场输出尾部:%s | 移开输出尾部:%s" % (
                                   reason, third.error,
                                   _tail(first.stdout + first.stderr),
                                   _tail(second.stdout + second.stderr)))
        stable, control_reason = _compare_judge_runs(first, third)
        if stable:
            return CheckResult("isolation", title, "FAIL",
                               "投影影响了判定:%s(第三次对照与第一次相同 ⇒ 差异确由投影造成);"
                               "在场输出尾部:%s | 移开输出尾部:%s" % (
                                   reason, _tail(first.stdout + first.stderr),
                                   _tail(second.stdout + second.stderr)))
        return CheckResult("isolation", title, "ERROR",
                           "判定命令本身不确定(%s)⇒ 无法把差异归因于投影,CP-4 判不了;"
                           "请换成确定性的判定命令(输出里不要带 wall_seconds/时间戳);"
                           "在场输出尾部:%s | 移开输出尾部:%s | 对照输出尾部:%s" % (
                               control_reason,
                               _tail(first.stdout + first.stderr),
                               _tail(second.stdout + second.stderr),
                               _tail(third.stdout + third.stderr)))

    def _stash_artifacts(self):
        """把投影产物**移动**到临时目录(不复制、不删除)⇒ 返回 (临时目录, 移动记录)。"""
        stash = tempfile.mkdtemp(prefix="simspace-projection-stash-")
        moved = []
        try:
            for pid, rel, path in self.artifact_paths():
                if not path.exists():
                    continue
                destination = os.path.join(stash, "artifact-%d" % len(moved))
                shutil.move(str(path), destination)
                moved.append((str(path), destination))
        except Exception:
            self._restore_artifacts(moved, stash)
            raise
        return stash, moved

    def _restore_artifacts(self, moved, stash):
        """把移开的产物**还原**回原位;还原不了就**保留**临时目录并如实报告(绝不删用户文件)。"""
        errors = []
        for original, destination in reversed(moved):
            try:
                if os.path.exists(original):
                    errors.append("%s 已被重新创建 ⇒ 没有覆盖(副本留在 %s)" % (original, destination))
                    continue
                shutil.move(destination, original)
            except Exception as err:
                errors.append("还原 %s 失败:%s(副本留在 %s)" % (original, err, destination))
        if not errors:
            shutil.rmtree(stash, ignore_errors=True)
        return errors

    # ---- 判据 6:格式合规 ----------------------------------------------------

    def check_format(self):
        """**格式合规**:三个文件的 ``format`` 字段必须是规定值;
        ``registry.center`` 指向的中心必须就是 ``--center`` 给的那个(或解析到同一真实路径)。
        """
        title = "格式合规"
        problem = self.input_error()
        if problem:
            return CheckResult("format", title, "ERROR", "输入不可读:" + problem)

        problems = []
        # ① 三个 format 字段
        if self.center.get("format") != CENTER_FORMAT:
            problems.append("中心登记 format=%r,应为 %r" % (
                self.center.get("format"), CENTER_FORMAT))
        if self.registry.get("format") != REGISTRY_FORMAT:
            problems.append("投影登记 format=%r,应为 %r" % (
                self.registry.get("format"), REGISTRY_FORMAT))
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                continue        # 读不到 ⇒ 由「投影文件存在」报
            if entry["obj"].get("format") != SOURCES_FORMAT:
                problems.append("投影 %s 的来源表 format=%r,应为 %r" % (
                    pid, entry["obj"].get("format"), SOURCES_FORMAT))
            declared = entry["obj"].get("projection")
            if declared is not None and declared != pid:
                problems.append("投影 %s 的来源表声明 projection=%r,与登记的 id 不符" % (
                    pid, declared))

        # ② registry.center 必须指向 --center 给的那个
        registry_center = self.registry.get("center")
        if not isinstance(registry_center, str) or not registry_center.strip():
            problems.append("投影登记缺 center(必须指向中心登记)")
        else:
            resolved = _resolve(self.registry_dir, registry_center)
            expected = self.center_path.resolve()
            if resolved != expected:
                problems.append("投影登记 center 指向 %s,与 --center 指向的 %s 不是同一个文件" % (
                    resolved, expected))

        # ③ 应用名必须一致(中心与投影登记说的是同一个应用)
        center_app = self.center.get("app")
        registry_app = self.registry.get("app")
        if not isinstance(center_app, str) or not center_app.strip():
            problems.append("中心登记缺 app(应用名)")
        if not isinstance(registry_app, str) or not registry_app.strip():
            problems.append("投影登记缺 app(应用名)")
        if isinstance(center_app, str) and isinstance(registry_app, str) and center_app != registry_app:
            problems.append("应用名不一致:中心登记 %r vs 投影登记 %r" % (center_app, registry_app))

        # ④ 投影清单 + 投影条目:受控词汇 + 必备字段
        if not isinstance(self.registry.get("projections"), list):
            problems.append("投影登记缺 projections(投影清单)")
        seen_ids = {}
        for projection in self.projections:
            pid = projection.get("id")
            if not isinstance(pid, str) or not pid.strip():
                problems.append("投影条目缺 id")
            else:
                if pid in seen_ids:
                    problems.append("投影 id %r 重复登记(来源表按 id 认领 ⇒ 必须唯一)" % pid)
                seen_ids[pid] = True
            kind = projection.get("kind")
            if kind not in PROJECTION_KINDS:
                problems.append("投影 %r 的 kind=%r,必须是 %s 之一" % (
                    pid, kind, "/".join(PROJECTION_KINDS)))
            files = projection.get("files")
            if not isinstance(files, list):
                problems.append("投影 %r 缺 files(产物文件清单)" % pid)
            elif any(not isinstance(item, str) or not item.strip() for item in files):
                problems.append("投影 %r 的 files 里有非路径项" % pid)
            if not isinstance(projection.get("sources"), str) or not projection.get("sources", "").strip():
                problems.append("投影 %r 缺 sources(来源表路径)" % pid)

        # ⑤ 中心派生量表:条目形状 + 来源入口 + provenance
        if not self.derived_present:
            problems.append("中心登记缺 derived(派生量表)")
        for name, entry in sorted(self.derived.items()):
            if not isinstance(entry, dict):
                problems.append("中心派生量 %r 不是对象" % name)
                continue
            if "value" not in entry:
                problems.append("中心派生量 %r 缺 value" % name)
            source = entry.get("source")
            if not isinstance(source, dict):
                problems.append("中心派生量 %r 缺 source(出处)" % name)
            else:
                kind = source.get("kind")
                if kind not in SOURCE_KINDS:
                    problems.append("中心派生量 %r 的 source.kind=%r,必须是 %s 之一" % (
                        name, kind, "/".join(SOURCE_KINDS)))
                elif kind == "solver" and not isinstance(source.get("command"), str):
                    problems.append("中心派生量 %r 是 solver 来源,必须给可复算 command" % name)
            provenance = entry.get("provenance")
            if provenance is not None and not SHA256_RE.match(str(provenance)):
                problems.append("中心派生量 %r 的 provenance=%r,应为 sha256:<64 位十六进制>" % (
                    name, provenance))

        # ⑥ 其它位置上的重复键(派生量表里的重复由「单源性」报)
        derived_obj = self.center.get("derived")
        for path, key in _walk_dups(self.center_doc, self.center, "$"):
            if isinstance(derived_obj, dict) and path == "$.derived":
                continue
            problems.append("中心登记里 %s 有重复键 %r(JSON 语义不明确)" % (path, key))

        if problems:
            return CheckResult("format", title, "FAIL", "; ".join(problems))
        return CheckResult("format", title, "PASS",
                           "中心/投影登记/来源表三种 format 合法,center 指向同一个中心,派生量表形状合规")

    # ---- 判据 7:投影文件存在 ------------------------------------------------

    def check_files_exist(self):
        """**投影文件存在**:投影登记里每个 ``files`` 与 ``sources`` 路径必须存在
        (相对投影登记所在目录解析)。
        """
        title = "投影文件存在"
        problem = self.input_error()
        if problem:
            return CheckResult("files_exist", title, "ERROR", "输入不可读:" + problem)

        problems = []
        total = 0
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            files = projection.get("files")
            if isinstance(files, list):
                for rel in files:
                    if not isinstance(rel, str) or not rel.strip():
                        continue
                    total += 1
                    path = _resolve(self.registry_dir, rel)
                    if not path.exists():
                        problems.append("投影 %s 的产物文件不存在:%s" % (pid, path))
                        continue
                    # 投影产物**指向中心文件** ⇒ 结构上就是反向通道
                    for _, center_file in self.center_side_files():
                        if center_file == path:
                            problems.append("投影 %s 的产物 %s 与中心文件是同一个文件" % (pid, path))
            rel = projection.get("sources")
            if isinstance(rel, str) and rel.strip():
                total += 1
                path = _resolve(self.registry_dir, rel)
                if not path.exists():
                    problems.append("投影 %s 的来源表不存在:%s" % (pid, path))
        if problems:
            return CheckResult("files_exist", title, "FAIL", "; ".join(problems))
        return CheckResult("files_exist", title, "PASS",
                           "%d 个登记路径全部存在" % total)

    # ---- 判据 8:空投影检测 --------------------------------------------------

    def check_empty_projection(self):
        """**空投影检测**:某投影的 ``quantities`` 为空 ⇒ FAIL「投影没有登记任何量」;
        除非该投影显式写了 ``"allow_empty": true`` ⇒ 那就只提示。
        """
        title = "空投影检测"
        problem = self.input_error()
        if problem:
            return CheckResult("empty_projection", title, "ERROR", "输入不可读:" + problem)

        problems = []
        hints = []
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                continue        # 读不到 ⇒ 由「投影文件存在」报
            quantities = entry["obj"].get("quantities")
            if isinstance(quantities, dict) and quantities:
                continue
            allow_empty = projection.get("allow_empty")
            if allow_empty is None and isinstance(entry["obj"], dict):
                allow_empty = entry["obj"].get("allow_empty")
            if allow_empty is True:
                hints.append("%s 显式声明 allow_empty ⇒ 允许空投影" % pid)
            else:
                problems.append("%s:投影没有登记任何量" % pid)
        if problems:
            return CheckResult("empty_projection", title, "FAIL", "; ".join(problems))
        if hints:
            return CheckResult("empty_projection", title, "PASS", "; ".join(hints))
        return CheckResult("empty_projection", title, "PASS", "每个投影都登记了至少一个量")

    # ---- 判据 9:落点接地(target_grounded · CP-3 的闭环那一半) ---------------

    def check_target_grounded(self):
        """**落点接地**:三方一致 —— **产物里的值 == 来源表登记值 == 中心派生量值**。
        ★ 这是 CP-3「投影里出现的每个数值都能追到源」的**闭环**:
          光比"来源表 ↔ 中心"只是**来源表自证**;必须把来源表指到的**产物里的那个数**也取出来比。
        ★ 落点格式(来源表条目新增 ``target``,必填):
          · JSON 产物:``{"file": "...", "pointer": "/a/b/0"}``(JSON Pointer)
          · CSV 产物:``{"file": "...", "row": 2, "column": "展开尺寸X"}``(row 含表头、1-based)
          · **几何产物(DXF/STL)**:``{"file": "...B1-1.dxf", "locator": {"type": "dxf_bbox", "layer": "CUT", "axis": "x"}}``
            —— 几何文件没有 JSON Pointer ⇒ 落点是**几何量**(bbox / 实体数 / 体积 / 三角面数…)
          · 文本类  :``{"file": "...", "pointer": null}`` ⇒ 只校验落点文件存在,值**不机器校验**
        """
        title = "落点接地"
        problem = self.input_error()
        if problem:
            return CheckResult("target_grounded", title, "ERROR", "输入不可读:" + problem)

        problems = []
        grounded = 0
        unverified = 0        # 文本类(pointer=null)⇒ 只校验落点文件存在
        checked = 0
        for projection in self.projections:
            pid = projection.get("id") or "<未命名投影>"
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                problems.append("%s:来源表不可用 ⇒ 落点无法核对(%s)" % (pid, entry["error"]))
                continue
            quantities = entry["obj"].get("quantities")
            if not isinstance(quantities, dict):
                continue
            # 落点文件相对**来源表所在目录**解析
            sources_dir = entry["path"].parent if entry["path"] else self.registry_dir
            for qname, quantity in quantities.items():
                if not isinstance(quantity, dict):
                    continue
                target = quantity.get("target")
                if not isinstance(target, dict):
                    problems.append("%s/%s:条目缺 target(落点)⇒ 无法证明产物里真的有这个数" % (
                        pid, qname))
                    continue
                rel = target.get("file")
                if not isinstance(rel, str) or not rel.strip():
                    problems.append("%s/%s:target 缺 file(落点文件)" % (pid, qname))
                    continue
                target_file = _resolve(sources_dir, rel)
                if not target_file.exists():
                    problems.append("%s/%s:落点文件不存在:%s" % (pid, qname, target_file))
                    continue
                if target.get("pointer", "") is None and "row" not in target \
                        and "locator" not in target:
                    # 文本类:只校验"落点文件存在 + 条目已登记",值不机器校验
                    unverified += 1
                    continue
                checked += 1
                status, value, detail = _read_target(target_file, target)
                _policy = KIND_EXTRACTORS.get((projection.get("kind") or ""), "strict")
                if status == "missing":
                    problems.append("%s/%s:落点不存在:%s(%s)" % (pid, qname, target_file, detail))
                    continue
                if status == "error":
                    problems.append("%s/%s:落点读不出来:%s(%s)" % (pid, qname, target_file, detail))
                    continue
                # ① 产物里的值 vs 来源表登记的值
                center_quantity = quantity.get("center_quantity")
                center_entry = self.derived.get(center_quantity) if isinstance(center_quantity, str) else None
                tolerance = center_entry.get("tolerance") if isinstance(center_entry, dict) else None
                registered = quantity.get("value")
                _ok, _why = value_matches_extracted(value, registered, tolerance, _policy)
                if not _ok:
                    problems.append("%s/%s:产物里的值 %r ≠ 登记值 %r(%s)%s" % (
                        pid, qname, value, registered, target_file,
                        "" if _why == "" else " · " + _why))
                    continue
                # ② 产物里的值 vs 中心派生量的值
                if isinstance(center_entry, dict) and "value" in center_entry:
                    _ok2, _why2 = value_matches_extracted(value, center_entry.get("value"), tolerance, _policy)
                    if not _ok2:
                        problems.append("%s/%s:产物 ≠ 中心:产物 %r ≠ 中心 %r 的值 %r" % (
                            pid, qname, value, center_quantity, center_entry.get("value")))
                        continue
                grounded += 1
        if problems:
            uniq = []
            for item in problems:
                if item not in uniq:
                    uniq.append(item)
            head = uniq[:8]
            tail = "" if len(uniq) <= 8 else "(共 %d 条,只列前 8)" % len(uniq)
            return CheckResult("target_grounded", title, "FAIL", "; ".join(head) + tail)
        note = ""
        if unverified:
            note = "(其中 %d 个文本类落点(pointer=null)未机器校验值)" % unverified
        return CheckResult("target_grounded", title, "PASS",
                           "%d 个落点已三方一致(产物 == 来源表 == 中心)%s" % (grounded, note))

    # ---- 附加:--scan-values(产物里"还没登记的数") ----------------------------

    def scan_ungrounded_values(self):
        """扫产物(JSON/CSV)里的**所有数值**,凡是没有落点对应的 ⇒ 列成 INFO 清单。
        ★ **默认不判红** —— 产物里必然有行号/计数之类的非物理数字。
        ★ 返回 (条数, 样例列表)。
        """
        samples = []
        total = 0
        # ① 落点覆盖表(**全局**:一个产物文件可能被别的投影登记 ⇒ 覆盖是按文件算的)
        covered = {}      # 文件真实路径 → {"pointers": set, "cells": set}
        for projection in self.projections:
            entry = self.sources_of(projection)
            if entry["obj"] is None:
                continue
            quantities = entry["obj"].get("quantities")
            if not isinstance(quantities, dict):
                continue
            sources_dir = entry["path"].parent if entry["path"] else self.registry_dir
            for quantity in quantities.values():
                if not isinstance(quantity, dict):
                    continue
                target = quantity.get("target")
                if not isinstance(target, dict):
                    continue
                rel = target.get("file")
                if not isinstance(rel, str) or not rel.strip():
                    continue
                key = str(_resolve(sources_dir, rel))
                marks = covered.setdefault(key, {"pointers": set(), "cells": set()})
                if "row" in target or "column" in target:
                    marks["cells"].add((target.get("row"), target.get("column")))
                elif target.get("pointer") is not None:
                    marks["pointers"].add(target.get("pointer"))
        # ② 每个产物扫一遍
        for pid, rel, path in self.artifact_paths():
            if not path.is_file():
                continue
            marks = covered.get(str(path), {"pointers": set(), "cells": set()})
            suffix = path.suffix.lower()
            if suffix == ".json":
                try:
                    doc = json.loads(path.read_text(encoding="utf-8", errors="replace"))
                except Exception:
                    continue
                for pointer, value in _json_leaves(doc):
                    if not _is_number(value):
                        continue
                    if pointer in marks["pointers"]:
                        continue
                    total += 1
                    if len(samples) < SCAN_SAMPLES:
                        samples.append("%s:%s%s=%r" % (pid, path.name, pointer, value))
            elif suffix == ".csv":
                try:
                    rows = _csv_table(path)
                except Exception:
                    continue
                if not rows:
                    continue
                header = rows[0]
                for row_no, cells in enumerate(rows[1:], start=2):
                    for column_index, cell in enumerate(cells):
                        value = _as_number(cell)
                        if not _is_number(value):
                            continue
                        column = header[column_index] if column_index < len(header) else ""
                        if (row_no, column) in marks["cells"]:
                            continue
                        total += 1
                        if len(samples) < SCAN_SAMPLES:
                            samples.append("%s:%s 第%d行/%s=%r" % (
                                pid, path.name, row_no, column, value))
        return total, samples

    # ---- 总入口 -------------------------------------------------------------

    def run_all(self):
        """按固定顺序跑完九条判据。"""
        return [
            self.check_coverage(),
            self.check_consistency(),
            self.check_single_source(),
            self.check_unidirectional(),
            self.check_isolation(),
            self.check_format(),
            self.check_files_exist(),
            self.check_empty_projection(),
            self.check_target_grounded(),
        ]


def _command_files(command):
    """从求解器命令里粗筛出**被提到的文件**(扩展名像样的 token;数字不算文件)。"""
    out = []
    for token in re.findall(r"[A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+", command):
        extension = token.rsplit(".", 1)[-1]
        if not extension or not extension[0].isalpha():
            continue
        if token not in out:
            out.append(token)
    return out


def _context(text, index, width=60):
    """命中处的上下文片段(便于人工复核)。"""
    start = text.rfind("\n", 0, index) + 1
    end = text.find("\n", index)
    if end < 0:
        end = len(text)
    snippet = text[start:end].strip()
    if len(snippet) > width:
        snippet = snippet[:width] + "…"
    return "第 %d 行 %r" % (text.count("\n", 0, index) + 1, snippet)


def _enclosing_call(line, index):
    """找出包含 ``index`` 的那个调用 ⇒ (函数名, 参数文本, 右括号位置);没有就 None。"""
    for match in CALL_RE.finditer(line):
        start = match.end()
        depth = 1
        index_end = start
        while index_end < len(line) and depth > 0:
            if line[index_end] == "(":
                depth += 1
            elif line[index_end] == ")":
                depth -= 1
            index_end += 1
        if start <= index < index_end:
            return match.group(1), line[start:index_end - 1], index_end
    return None


def _open_is_write(args):
    """``open(...)`` 的模式是不是写模式(w/a/x ⇒ 写出方向,不是回读)。"""
    match = OPEN_MODE_RE.search(args or "")
    if not match:
        return False
    return match.group(1)[0] in "wax"


def _usage_kind(line, index):
    """这一行对投影产物的用法 ⇒ "read"(回读) / "write"(写出) / "mention"(仅提到)。
    ★ ADR-0050 CP-2 ①:只有**回读**才是反向通道;
      ③ 仅提到文件名**不判红**(求解器说明文字里"生成 xxx.json"是写出方向)。
    """
    call = _enclosing_call(line, index)
    if call is None:
        return "mention"
    name, args, end = call
    if name == "open":
        return "write" if _open_is_write(args) else "read"
    if name in WRITE_CALLS:
        return "write"
    if name in READ_CALLS:
        return "read"
    if name == "Path":
        tail = line[end:end + 80]
        if re.search(r"\.(write_text|write_bytes)\s*\(", tail):
            return "write"
        opened = re.search(r"\.open\s*\(([^)]*)\)", tail)
        if opened and _open_is_write(opened.group(1)):
            return "write"
        return "read"
    return "mention"


def _is_verification_script(path):
    """校验脚本?ADR-0050 CP-2 ④:**校验脚本不算中心侧**(机检读投影是它的职责)。"""
    return bool(VERIFY_SCRIPT_RE.search(Path(path).name))


def check_projections(center_path, registry_path, judge_cmd=None):
    """机检入口:返回八条判据的结果列表。"""
    checker = Checker(center_path, registry_path, judge_cmd)
    checker.load()
    return checker.run_all()


# =============================================================================
# 输出
# =============================================================================

STATUS_MARK = {"PASS": "[PASS]", "FAIL": "[FAIL]", "ERROR": "[ERROR]", "SKIP": "[SKIP]"}


def _print_text(results):
    for result in results:
        print("%s %s %s · %s" % (
            STATUS_MARK.get(result.status, "[????]"), result.title, result.cid, result.detail))
    counts = _counts(results)
    print("")
    print("通过 %d 项,失败 %d 项,错误 %d 项" % (counts["pass"], counts["fail"], counts["error"]))
    if counts["skip"]:
        print("(另有 %d 项未检查:缺 --judge-cmd ⇒ CP-4 判定隔离未覆盖)" % counts["skip"])


def _counts(results):
    counts = {"pass": 0, "fail": 0, "error": 0, "skip": 0}
    for result in results:
        key = result.status.lower()
        if key in counts:
            counts[key] += 1
    return counts


def _exit_code(results):
    """有 FAIL 或 ERROR ⇒ 1;否则 0。"""
    counts = _counts(results)
    return 1 if (counts["fail"] or counts["error"]) else 0


# =============================================================================
# 自测(内置样例,临时目录,绝不往仓库写文件)
# =============================================================================

def _write_json(path, payload):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def _green_fixture(root):
    """搭一套"全绿"的样例:一个中心 + 两个投影 + 两张来源表 + 产物文件。"""
    root = Path(root)
    center_dir = root / "center"
    proj_dir = root / "proj"
    center_dir.mkdir(parents=True, exist_ok=True)
    proj_dir.mkdir(parents=True, exist_ok=True)

    provenance = "sha256:" + "ab" * 32
    center = {
        "format": CENTER_FORMAT,
        "app": "demo-app",
        "definition": "scene.json",
        "envelope": "envelope.json",
        "ledger": "ledger.json",
        "derived": {
            "duct_flow": {
                "value": 0.024,
                "dim": "m^3/s",
                "source": {"kind": "envelope", "probe": "state_records",
                           "owner": "pair:dock_duct_01", "quantity": "path_flow"},
                "provenance": provenance,
            },
            "duct_area": {
                "value": 0.012,
                "dim": "m^2",
                "source": {"kind": "envelope", "probe": "state_records",
                           "owner": "pair:dock_duct_01", "quantity": "path_area"},
                "provenance": provenance,
            },
            "memo.text": {
                "value": "见图纸",
                "dim": "",
                "source": {"kind": "envelope", "probe": "state_records",
                           "owner": "pair:dock_duct_01", "quantity": "memo"},
                "provenance": provenance,
            },
            "part.B1-1.unfold_x": {
                "value": 690.9,
                "dim": "mm",
                "source": {"kind": "envelope", "probe": "state_records",
                           "owner": "pair:dock_duct_01", "quantity": "unfold_x"},
                "provenance": provenance,
            },
        },
    }
    _write_json(center_dir / "center.json", center)
    _write_json(center_dir / "scene.json", {"format": "simspace-scene/1.0", "members": []})
    _write_json(center_dir / "envelope.json", {"format": "simspace-envelope/1.0", "state_records": []})
    _write_json(center_dir / "ledger.json", {"format": "simspace-ledger/1.0", "entries": []})

    registry = {
        "format": REGISTRY_FORMAT,
        "app": "demo-app",
        "center": "../center/center.json",
        "projections": [
            {"id": "physics.summary", "kind": "physics",
             "files": ["physics.summary.json"], "sources": "physics.summary.sources.json"},
            {"id": "document.report", "kind": "document",
             "files": ["doc.report.json"], "sources": "doc.report.sources.json"},
            {"id": "manufacture.parts", "kind": "manufacture",
             "files": ["parts.csv"], "sources": "parts.sources.json"},
        ],
    }
    _write_json(proj_dir / "registry.json", registry)
    # 产物 ①:JSON(落点用 JSON Pointer);顺带放一个**没登记**的数(给 --scan-values 用)
    _write_json(proj_dir / "physics.summary.json", {"flow": 0.024, "件号数": 3})
    _write_json(proj_dir / "physics.summary.sources.json", {
        "format": SOURCES_FORMAT,
        "projection": "physics.summary",
        "quantities": {
            "flow": {"value": 0.024, "dim": "m^3/s", "center_quantity": "duct_flow",
                     "target": {"file": "physics.summary.json", "pointer": "/flow"}},
            # 文本类:pointer=null ⇒ 只校验落点文件存在,值不机器校验
            "memo": {"value": "见图纸", "dim": "", "center_quantity": "memo.text",
                     "target": {"file": "physics.summary.json", "pointer": None}},
        },
    })
    _write_json(proj_dir / "doc.report.json", {"area": 0.012})
    _write_json(proj_dir / "doc.report.sources.json", {
        "format": SOURCES_FORMAT,
        "projection": "document.report",
        "quantities": {
            "area": {"value": 0.012, "dim": "m^2", "center_quantity": "duct_area",
                     "target": {"file": "doc.report.json", "pointer": "/area"}},
        },
    })
    # 产物 ②:CSV(落点用 row + column,row 含表头、1-based)
    (proj_dir / "parts.csv").write_text(
        "件号,名称,展开尺寸X,展开尺寸Y\n"
        "B1-1,底盘,690.9,478.5\n"
        "B1-2,后墙,466,137.5\n",
        encoding="utf-8")
    _write_json(proj_dir / "parts.sources.json", {
        "format": SOURCES_FORMAT,
        "projection": "manufacture.parts",
        "quantities": {
            "part.B1-1.unfold_x": {"value": 690.9, "dim": "mm",
                                   "center_quantity": "part.B1-1.unfold_x",
                                   "target": {"file": "parts.csv", "row": 2, "column": "展开尺寸X"}},
        },
    })
    return {"root": root, "center": center_dir / "center.json",
            "registry": proj_dir / "registry.json"}


def _patch_json(path, mutate):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    mutate(payload)
    _write_json(path, payload)


#: 一段最小 DXF:CUT 层一条闭合轮廓(0,0)→(690.9,478.5)
_CAD_DXF = (
    "0\nSECTION\n2\nENTITIES\n"
    "0\nLWPOLYLINE\n8\nCUT\n90\n4\n70\n1\n"
    "10\n0\n20\n0\n10\n690.9\n20\n0\n10\n690.9\n20\n478.5\n10\n0\n20\n478.5\n"
    "0\nCIRCLE\n8\nHOLE\n10\n100\n20\n100\n40\n1.5\n"
    "0\nENDSEC\n0\nEOF\n"
)


def _cad_fixture(root):
    """在"全绿"样例上加一个 **CAD 投影**(几何落点)。

    ★ 用途:证明"落点"不止 JSON Pointer / CSV 行列 —— 几何产物(DXF/STL)也能当投影,
      它的数要能**回到几何里取出来**再跟中心比。
    """
    fixture = _green_fixture(root)
    proj_dir = fixture["root"] / "proj"
    (proj_dir / "B1-1.dxf").write_text(_CAD_DXF, encoding="utf-8")
    _patch_json(fixture["registry"], lambda doc: doc["projections"].append({
        "id": "manufacture.cad", "kind": "manufacture-cad",
        "files": ["B1-1.dxf"], "sources": "manufacture.cad.sources.json"}))
    _write_json(proj_dir / "manufacture.cad.sources.json", {
        "format": SOURCES_FORMAT,
        "projection": "manufacture.cad",
        "quantities": {
            "cad.B1-1.unfold_x_mm": {
                "value": 690.9, "dim": "mm",
                "center_quantity": "part.B1-1.unfold_x",
                "target": {"file": "B1-1.dxf",
                           "locator": {"type": "dxf_bbox", "layer": "CUT", "axis": "x"}},
            },
            "cad.B1-1.hole_count": {
                "value": 1, "dim": "count",
                "center_quantity": "part.B1-1.hole_count",
                "target": {"file": "B1-1.dxf",
                           "locator": {"type": "dxf_count", "layer": "HOLE"}},
            },
        },
    })
    # 中心侧补上被引用的两个量
    _patch_json(fixture["center"], lambda doc: doc["derived"].__setitem__(
        "part.B1-1.hole_count",
        {"value": 1, "dim": "count",
         "source": {"kind": "envelope", "probe": "state_records",
                    "owner": "pair:dock_duct_01", "quantity": "hole_count"},
         "provenance": "sha256:" + "ab" * 32}))
    return fixture


def _suffix_collision_fixture(root):
    """产物叫 ``v.json``、中心侧有个 ``env.json`` ⇒ **不能**误报反向回写。
    ★ 这是"整词匹配"的回归样例:子串匹配会把 ``env.json`` 里的 ``v.json`` 当成命中。
    """
    fixture = _green_fixture(root)
    proj_dir = fixture["root"] / "proj"
    (proj_dir / "physics.summary.json").rename(proj_dir / "v.json")
    _patch_json(fixture["registry"],
                lambda doc: doc["projections"][0].__setitem__("files", ["v.json"]))
    _patch_json(proj_dir / "physics.summary.sources.json",
                lambda doc: [quantity["target"].__setitem__("file", "v.json")
                             for quantity in doc["quantities"].values()
                             if isinstance(quantity.get("target"), dict)])
    (fixture["root"] / "center" / "env.json").write_text(
        '{"format":"simspace-envelope/1.0"}\n', encoding="utf-8")
    _patch_json(fixture["center"], lambda doc: doc.__setitem__("envelope", "env.json"))
    return fixture


def _judge_scripts(root):
    """写两个判定脚本:一个会读投影产物(隔离必红),一个与投影无关(隔离必绿)。"""
    root = Path(root)
    dependent = root / "judge_dependent.py"
    dependent.write_text(
        "# 判定脚本:读投影产物并把摘要打进输出 ⇒ 产物在场/移开 ⇒ 输出必变\n"
        "import hashlib, os, sys\n"
        "path = 'proj/physics.summary.json'\n"
        "if os.path.exists(path):\n"
        "    data = open(path, 'rb').read()\n"
        "    print('artifact:' + hashlib.sha256(data).hexdigest())\n"
        "else:\n"
        "    print('artifact:absent')\n"
        "sys.exit(0)\n",
        encoding="utf-8")
    stable = root / "judge_stable.py"
    stable.write_text(
        "# 判定脚本:与投影无关 ⇒ 两次输出必须相同\n"
        "import sys\n"
        "print('verdict:pass')\n"
        "sys.exit(0)\n",
        encoding="utf-8")
    failing = root / "judge_failing.py"
    failing.write_text(
        "# 判定脚本:故意失败 ⇒ 机检必须报 ERROR 而不是 PASS\n"
        "import sys\n"
        "print('boom', file=sys.stderr)\n"
        "sys.exit(3)\n",
        encoding="utf-8")
    flaky = root / "judge_flaky.py"
    flaky.write_text(
        "# 判定脚本:输出**不确定**(带时钟)⇒ 两次必不同 ⇒ 那是判定命令自己的问题,不是投影\n"
        "import time\n"
        "print('verdict:pass at %r' % time.time())\n",
        encoding="utf-8")
    return dependent, stable, failing, flaky


def self_test():
    """内置样例自测:全绿样例 ⇒ 退出 0;含缺陷样例 ⇒ 退出 1。
    ★ 样例**全部写在临时目录**里,不往仓库写任何文件。
    """
    cases = []
    failures = []

    def record(name, ok, message):
        cases.append((name, ok, message))
        if not ok:
            failures.append("%s —— %s" % (name, message))

    with tempfile.TemporaryDirectory(prefix="simspace-projection-selftest-") as tmp:
        root = Path(tmp)
        dependent, stable, failing, flaky = _judge_scripts(root)

        # ---- ① 全绿样例(不跑判定) ⇒ 全过 ⇒ 退出 0 -------------------------
        green = _green_fixture(root / "green")
        cwd = os.getcwd()
        try:
            os.chdir(green["root"])
            results = check_projections(green["center"], green["registry"], None)
        finally:
            os.chdir(cwd)
        bad = [r for r in results if r.status in ("FAIL", "ERROR")]
        record("全绿样例 ⇒ 八条判据无 FAIL/ERROR",
               not bad,
               "全绿样例却红了:" + "; ".join("%s %s" % (r.cid, r.detail) for r in bad))
        record("全绿样例 ⇒ 退出码 0", _exit_code(results) == 0,
               "退出码 %d" % _exit_code(results))
        record("全绿样例 ⇒ 判定隔离标 SKIP(未给 --judge-cmd)",
               any(r.cid == "isolation" and r.status == "SKIP" for r in results),
               "判定隔离状态不对")

        # ---- ② 全绿样例 + 与投影无关的判定命令 ⇒ 隔离也绿 -----------------
        try:
            os.chdir(green["root"])
            results = check_projections(green["center"], green["registry"],
                                        "%s %s" % (sys.executable, stable))
        finally:
            os.chdir(cwd)
        record("全绿样例 + 无关判定命令 ⇒ 判定隔离 PASS",
               any(r.cid == "isolation" and r.status == "PASS" for r in results),
               "判定隔离状态不对")
        record("全绿样例 + 无关判定命令 ⇒ 退出码 0", _exit_code(results) == 0,
               "退出码 %d" % _exit_code(results))

        # ---- ③ 判定命令失败 ⇒ 报 ERROR 而不是 PASS ------------------------
        try:
            os.chdir(green["root"])
            results = check_projections(green["center"], green["registry"],
                                        "%s %s" % (sys.executable, failing))
        finally:
            os.chdir(cwd)
        record("判定命令退出码非 0 ⇒ 判定隔离 ERROR",
               any(r.cid == "isolation" and r.status == "ERROR" for r in results),
               "判定隔离状态不对")
        record("判定命令失败 ⇒ 退出码 1", _exit_code(results) == 1,
               "退出码 %d" % _exit_code(results))

        # ---- ③' 判定命令自己不确定 ⇒ 报 ERROR(不赖投影) -------------------
        try:
            os.chdir(green["root"])
            results = check_projections(green["center"], green["registry"],
                                        "%s %s" % (sys.executable, flaky))
        finally:
            os.chdir(cwd)
        record("判定命令不确定(带时钟) ⇒ 判定隔离 ERROR",
               any(r.cid == "isolation" and r.status == "ERROR" for r in results),
               "判定隔离状态不对:%s" % ",".join(
                   "%s=%s" % (r.cid, r.status) for r in results))
        record("判定命令不确定 ⇒ 退出码 1", _exit_code(results) == 1,
               "退出码 %d" % _exit_code(results))

        # ---- ④ 缺陷样例:每一条判据都要被抓到 -----------------------------
        defects = []

        def defect(name, cid, builder):
            defects.append((name, cid, builder))

        def break_coverage(fixture):
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"].__setitem__(
                            "center_quantity", "no_such_quantity"))

        def break_consistency(fixture):
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"].__setitem__("value", 0.025))

        def break_dim(fixture):
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"].__setitem__("dim", "m^3/min"))

        def break_single_source(fixture):
            _patch_json(fixture["root"] / "proj" / "doc.report.sources.json",
                        lambda doc: doc["quantities"].__setitem__(
                            "flow", {"value": 0.03, "dim": "m^3/s",
                                     "center_quantity": "duct_flow"}))

        def break_duplicate(fixture):
            path = fixture["root"] / "center" / "center.json"
            text = Path(path).read_text(encoding="utf-8")
            text = text.replace('"duct_area": {', '"duct_flow": {\n      "value": 0.9,'
                                                    '\n      "dim": "m^3/s"\n    },\n    "duct_area": {', 1)
            Path(path).write_text(text, encoding="utf-8")

        def break_unidirectional(fixture):
            # ★ 现在的规则(2026-11-24 精确化):**回读**才判红,仅提到文件名只作 INFO
            path = fixture["root"] / "center" / "scene.json"
            path.write_text(
                '"""中心侧脚本"""\n'
                'import json\n'
                'def 读投影():\n'
                '    with open("physics.summary.json", encoding="utf-8") as f:\n'
                '        return json.load(f)\n',
                encoding="utf-8")

        def break_target_missing_file(fixture):
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"]["target"].__setitem__(
                            "file", "nowhere.json"))

        def break_target_pointer(fixture):
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"]["target"].__setitem__(
                            "pointer", "/no/such/key"))

        def break_target_value(fixture):
            # 产物里的值 ≠ 来源表登记的值
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"].__setitem__("value", 0.099))

        def break_target_center(fixture):
            # 产物 == 登记值,但 ≠ 中心的值
            _patch_json(fixture["root"] / "center" / "center.json",
                        lambda doc: doc["derived"]["duct_flow"].__setitem__("value", 0.5))

        def break_target_column(fixture):
            _patch_json(fixture["root"] / "proj" / "parts.sources.json",
                        lambda doc: doc["quantities"]["part.B1-1.unfold_x"]["target"].__setitem__(
                            "column", "不存在的列"))

        def break_target_row(fixture):
            _patch_json(fixture["root"] / "proj" / "parts.sources.json",
                        lambda doc: doc["quantities"]["part.B1-1.unfold_x"]["target"].__setitem__(
                            "row", 99))

        def break_target_absent(fixture):
            # 条目里干脆没有 target
            _patch_json(fixture["root"] / "proj" / "physics.summary.sources.json",
                        lambda doc: doc["quantities"]["flow"].pop("target"))

        def break_format(fixture):
            _patch_json(fixture["root"] / "proj" / "registry.json",
                        lambda doc: doc.__setitem__("format", "simspace-projection/2.0"))

        def break_center_pointer(fixture):
            _patch_json(fixture["root"] / "proj" / "registry.json",
                        lambda doc: doc.__setitem__("center", "../center/other.json"))

        def break_files_exist(fixture):
            _patch_json(fixture["root"] / "proj" / "registry.json",
                        lambda doc: doc["projections"][0].__setitem__(
                            "files", ["missing-artifact.json"]))

        def break_empty(fixture):
            _patch_json(fixture["root"] / "proj" / "doc.report.sources.json",
                        lambda doc: doc.__setitem__("quantities", {}))

        defect("覆盖性:来源表指向中心不存在的量", "coverage", break_coverage)
        defect("一致性:投影值与中心不逐位相等", "consistency", break_consistency)
        defect("一致性:量纲不一致", "consistency", break_dim)
        defect("单源性:两个投影对同一中心的值不一致", "single_source", break_single_source)
        defect("单源性:中心派生量表里量名重复登记", "single_source", break_duplicate)
        defect("单向性:中心侧文件**回读**了投影产物", "unidirectional", break_unidirectional)
        defect("格式合规:format 字段写错", "format", break_format)
        defect("格式合规:registry.center 指向别的中心", "format", break_center_pointer)
        defect("投影文件存在:产物文件缺失", "files_exist", break_files_exist)
        defect("空投影检测:投影没有登记任何量", "empty_projection", break_empty)
        defect("落点接地:落点文件不存在", "target_grounded", break_target_missing_file)
        defect("落点接地:JSON 指针落点不存在", "target_grounded", break_target_pointer)
        defect("落点接地:产物里的值 ≠ 登记值", "target_grounded", break_target_value)
        defect("落点接地:产物 ≠ 中心", "target_grounded", break_target_center)
        defect("落点接地:CSV 列名不存在", "target_grounded", break_target_column)
        defect("落点接地:CSV 行号越界", "target_grounded", break_target_row)
        defect("落点接地:条目缺 target", "target_grounded", break_target_absent)

        for index, (name, cid, builder) in enumerate(defects):
            fixture = _green_fixture(root / ("defect-%d" % index))
            builder(fixture)
            try:
                os.chdir(fixture["root"])
                results = check_projections(fixture["center"], fixture["registry"], None)
            finally:
                os.chdir(cwd)
            hit = [r for r in results if r.cid == cid and r.status == "FAIL"]
            record(name + " ⇒ %s FAIL" % cid, bool(hit),
                   "没有抓到(判据 %s 状态:%s)" % (
                       cid, ",".join("%s=%s" % (r.cid, r.status) for r in results)))
            record(name + " ⇒ 退出码 1", _exit_code(results) == 1,
                   "退出码 %d" % _exit_code(results))

        # ---- ⑤ 判定隔离被破坏(判定命令读了投影产物) -----------------------
        fixture = _green_fixture(root / "isolation-defect")
        try:
            os.chdir(fixture["root"])
            results = check_projections(fixture["center"], fixture["registry"],
                                        "%s %s" % (sys.executable, dependent))
        finally:
            os.chdir(cwd)
        record("判定隔离:判定命令读了投影产物 ⇒ FAIL",
               any(r.cid == "isolation" and r.status == "FAIL" for r in results),
               "判定隔离状态不对")
        record("判定隔离:判定命令读了投影产物 ⇒ 退出码 1", _exit_code(results) == 1,
               "退出码 %d" % _exit_code(results))
        record("判定隔离:移开的产物已还原",
               (fixture["root"] / "proj" / "physics.summary.json").exists(),
               "产物没有还原回去")

        # ---- ⑥ 不得误报:产物叫 v.json,中心侧有 env.json -------------------
        fixture = _suffix_collision_fixture(root / "suffix-collision")
        try:
            os.chdir(fixture["root"])
            results = check_projections(fixture["center"], fixture["registry"], None)
        finally:
            os.chdir(cwd)
        hit = [r for r in results if r.cid == "unidirectional" and r.status == "FAIL"]
        record("不误报:产物 v.json vs 中心的 env.json ⇒ 单向性 PASS", not hit,
               "误报了:" + "; ".join(r.detail for r in hit))
        record("不误报样例 ⇒ 退出码 0", _exit_code(results) == 0,
               "退出码 %d" % _exit_code(results))

        # ---- ⑦ 不得误报:中心侧只是**提到**产物文件名(写出方向) -------------
        fixture = _green_fixture(root / "mention-only")
        (fixture["root"] / "center" / "scene.json").write_text(
            '"""中心侧脚本:§5 生成 physics.summary.json(给下游用)"""\n'
            'OUTPUT = "physics.summary.json"\n',
            encoding="utf-8")
        try:
            os.chdir(fixture["root"])
            results = check_projections(fixture["center"], fixture["registry"], None)
        finally:
            os.chdir(cwd)
        hit = [r for r in results if r.cid == "unidirectional" and r.status == "FAIL"]
        record("不误报:仅提到产物文件名 ⇒ 单向性 PASS", not hit,
               "误报了:" + "; ".join(r.detail for r in hit))

        # ---- ⑧ 不得误报:校验脚本读投影(机检的职责)不算中心侧 --------------
        fixture = _green_fixture(root / "verify-script")
        (fixture["root"] / "center" / "check_center.py").write_text(
            'import json\n'
            'def 核对():\n'
            '    with open("physics.summary.json", encoding="utf-8") as f:\n'
            '        return json.load(f)\n',
            encoding="utf-8")
        _patch_json(fixture["root"] / "center" / "center.json",
                    lambda doc: doc["derived"]["duct_flow"]["source"].__setitem__(
                        "kind", "solver") or doc["derived"]["duct_flow"]["source"].__setitem__(
                        "command", "python3 check_center.py"))
        try:
            os.chdir(fixture["root"])
            results = check_projections(fixture["center"], fixture["registry"], None)
        finally:
            os.chdir(cwd)
        hit = [r for r in results if r.cid == "unidirectional" and r.status == "FAIL"]
        record("不误报:校验脚本读投影 ⇒ 单向性 PASS", not hit,
               "误报了:" + "; ".join(r.detail for r in hit))

        # ---- ⑨ --scan-values:产物里没登记的数 ⇒ 只作 INFO,不影响退出码 ----
        fixture = _green_fixture(root / "scan-values")
        try:
            os.chdir(fixture["root"])
            checker = Checker(fixture["center"], fixture["registry"], None)
            checker.load()
            checker.run_all()
            total, samples = checker.scan_ungrounded_values()
        finally:
            os.chdir(cwd)
        record("--scan-values:找到产物里没落点对应的数", total > 0,
               "一个都没找到(总数 %d)" % total)
        record("--scan-values:不影响退出码", _exit_code(checker.run_all()) == 0,
               "退出码 %d" % _exit_code(checker.run_all()))

        # ---- ⑩ CAD 投影(几何落点):全绿 ⇒ 绿;登记值与几何不符 ⇒ 落点接地必红 ----
        cad = _cad_fixture(root / "cad")
        try:
            os.chdir(cad["root"])
            results = check_projections(cad["center"], cad["registry"], None)
        finally:
            os.chdir(cwd)
        bad = [r for r in results if r.status in ("FAIL", "ERROR")]
        record("CAD 投影:几何落点全绿 ⇒ 无 FAIL/ERROR",
               not bad,
               "却红了:" + "; ".join("%s %s" % (r.cid, r.detail) for r in bad))
        record("CAD 投影:落点接地判据 PASS",
               any(r.cid == "target_grounded" and r.status == "PASS" for r in results),
               "落点接地不是 PASS")
        # 缺陷:登记值改成 700 ⇒ 几何里是 690.9 ⇒ 必须被抓出来
        _patch_json(cad["root"] / "proj" / "manufacture.cad.sources.json",
                    lambda doc: doc["quantities"]["cad.B1-1.unfold_x_mm"].__setitem__(
                        "value", 700.0))
        try:
            os.chdir(cad["root"])
            results = check_projections(cad["center"], cad["registry"], None)
        finally:
            os.chdir(cwd)
        record("CAD 投影:登记值与几何不符 ⇒ 落点接地 FAIL",
               any(r.cid == "target_grounded" and r.status == "FAIL" for r in results),
               "没有抓到(状态:%s)" % ",".join(
                   "%s=%s" % (r.cid, r.status) for r in results))
        record("CAD 投影:几何不符 ⇒ 退出码 1", _exit_code(results) == 1,
               "退出码 %d" % _exit_code(results))

    # ---- 汇报 -------------------------------------------------------------
    for name, ok, message in cases:
        print("%s %s%s" % ("[PASS]" if ok else "[FAIL]", name,
                           "" if ok else "  ← " + message))
    print("")
    print("自测 %d 例:通过 %d,失败 %d" % (len(cases), len(cases) - len(failures), len(failures)))
    if failures:
        print("失败项:")
        for message in failures:
            print("  - %s" % message)
        return 1
    print("全绿。")
    return 0


# =============================================================================
# 命令行
# =============================================================================

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="中心—投影通用机检(ADR-0050:唯一中心 + 一切皆投影)")
    parser.add_argument("--center", help="中心登记文件(simspace-center/1.0)")
    parser.add_argument("--registry", help="投影登记文件(simspace-projection/1.0)")
    parser.add_argument("--judge-cmd", dest="judge_cmd",
                        help=("跑中心判定的命令(给了才跑 CP-4 判定隔离:两次输出必须相同)。"
                              "★ 判定命令必须**输出确定**:建议用自检/台账这类只打印结论的命令;"
                              "**别直接用内核信封**(`simspace-kernel --envelope` 的输出带 "
                              "wall_seconds,逐次不同 ⇒ 会被判成 ERROR)"))
    parser.add_argument("--scan-values", dest="scan_values", action="store_true",
                        help=("额外汇总产物(JSON/CSV)里**没有落点对应**的数值 ⇒ 只作 INFO 清单,"
                              "不影响退出码(默认关)"))
    parser.add_argument("--json", action="store_true", help="输出机器可读汇总(JSON)")
    parser.add_argument("--self-test", dest="self_test", action="store_true",
                        help="跑内置样例自测(不往仓库写任何文件)")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()
    if not args.center or not args.registry:
        parser.error("必须给 --center 与 --registry(或用 --self-test)")

    checker = Checker(args.center, args.registry, args.judge_cmd)
    checker.load()
    results = checker.run_all()

    # ★ --scan-values:产物里"还没登记的数"(只作 INFO,默认关)
    scan_info = None
    if args.scan_values:
        total, samples = checker.scan_ungrounded_values()
        scan_info = {"ungrounded": total, "samples": samples}

    if args.json:
        counts = _counts(results)
        payload = {
            "checks": [result.as_dict() for result in results],
            "summary": {"pass": counts["pass"], "fail": counts["fail"],
                        "error": counts["error"], "skip": counts["skip"]},
        }
        if scan_info is not None:
            payload["scan_values"] = scan_info
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_text(results)
        if scan_info is not None:
            print("")
            print("[INFO] 产物里没有落点对应的数值(无源数清单):%d 个" % scan_info["ungrounded"])
            for sample in scan_info["samples"]:
                print("       · %s" % sample)
            if scan_info["ungrounded"] > len(scan_info["samples"]):
                print("       …… 只列前 %d 个" % len(scan_info["samples"]))
    return _exit_code(results)


if __name__ == "__main__":
    raise SystemExit(main())
