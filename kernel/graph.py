"""依赖图与稳定拓扑序(A-2)。

设计依据:``docs/design/implementation-spec.md`` §4 A-2·
``docs/design/system-anatomy.md`` §3.2(读写集为什么必须写归属模式)· ADR-0035 §3(顺序)·
ADR-0038(读写集装载期可判定 ⇒ 切分与无竞争保证的前提)。

规则:
1. **节点** = (量名, 归属模式)—— 模式级,不是实例级 ⇒ 重连不产生新边(A19/A20);
2. **边** = 写者 → 读者(F 写 X 且 G 读 X ⇒ F → G);
3. **成环 ⇒ 结构化错误**(语义错误,**不得伪装成资源失败**);
4. **同层按函数名排序** ⇒ 两次运行顺序一致(顺序可复核);
5. **不变量**:层内任意两个行为的读写集不相交 ⇒ 同层可并行(这是 M3 切分的**上界**,
   本轮只把前提守住,不做切分器)。
"""

from __future__ import annotations

from typing import Any, Dict, List, Set, Tuple

from .definitions import FunctionDecl, QuantityKey, quantity_text
from .errors import definition_error


class DependencyGraph:
    """模式级 DAG + 拓扑分层 + 稳定序。**装载期建好,运行期只实例化。**"""

    __slots__ = (
        "writers", "readers", "edges", "layers", "order",
        "_functions", "_quantity_owner_modes",
    )

    def __init__(self, functions: Dict[str, FunctionDecl]) -> None:
        self._functions = functions
        self.writers: Dict[QuantityKey, str] = {}
        self.readers: Dict[QuantityKey, List[str]] = {}
        self.edges: Dict[str, Set[str]] = {fid: set() for fid in functions}
        self.layers: List[List[str]] = []
        self.order: List[str] = []
        self._build()

    # -- 构造 ---------------------------------------------------------------

    def _build(self) -> None:
        for fid in sorted(self._functions):
            fn = self._functions[fid]
            for qkey in fn.writes:
                if qkey in self.writers:
                    other = self.writers[qkey]
                    raise definition_error(
                        "DUPLICATE_WRITER",
                        f"functions/{fid}",
                        f"量 {quantity_text(qkey)} 有两个写者:{other} 与 {fid}",
                        suggestion="成员变量写者唯一;要合并贡献请加一个汇合函数",
                        detail={"quantity": quantity_text(qkey), "writers": [other, fid]},
                    )
                self.writers[qkey] = fid
            for qkey in fn.reads:
                self.readers.setdefault(qkey, []).append(fid)

        for qkey, writer in self.writers.items():
            for reader in self.readers.get(qkey, ()):
                if reader == writer:
                    continue
                self.edges[writer].add(reader)

        self._detect_cycles()
        self._layer()

    def _detect_cycles(self) -> None:
        """DFS 检测环 ⇒ 结构化错误(语义错误)。"""
        WHITE, GREY, BLACK = 0, 1, 2
        color: Dict[str, int] = {fid: WHITE for fid in self._functions}
        stack: List[str] = []

        def visit(node: str) -> None:
            color[node] = GREY
            stack.append(node)
            for nxt in sorted(self.edges[node]):
                if color[nxt] == GREY:
                    cycle = stack[stack.index(nxt):] + [nxt]
                    raise definition_error(
                        "DEPENDENCY_CYCLE",
                        f"functions/{node}",
                        "读写集成环:" + " → ".join(cycle),
                        suggestion="环是语义错误:拆掉其中一个依赖,或把两个函数合成一个",
                        detail={"cycle": cycle},
                    )
                if color[nxt] == WHITE:
                    visit(nxt)
            stack.pop()
            color[node] = BLACK

        for fid in sorted(self._functions):
            if color[fid] == WHITE:
                visit(fid)

    def _layer(self) -> None:
        """Kahn 分层:层号 = 最长路径长度;层内按函数名稳定排。"""
        indeg: Dict[str, int] = {fid: 0 for fid in self._functions}
        for src, targets in self.edges.items():
            for dst in targets:
                indeg[dst] += 1
        level: Dict[str, int] = {fid: 0 for fid in self._functions}
        remaining = dict(indeg)
        ready = sorted(fid for fid, d in remaining.items() if d == 0)
        done: Set[str] = set()
        while ready:
            layer = [fid for fid in ready if fid not in done]
            layer.sort()
            if not layer:
                break
            self.layers.append(layer)
            done.update(layer)
            next_ready: List[str] = []
            for fid in layer:
                for dst in sorted(self.edges[fid]):
                    level[dst] = max(level[dst], level[fid] + 1)
                    remaining[dst] -= 1
                    if remaining[dst] == 0:
                        next_ready.append(dst)
            ready = sorted(set(next_ready))
        self.order = [fid for layer in self.layers for fid in layer]

    # -- 查询 ---------------------------------------------------------------

    def level_of(self, fid: str) -> int:
        for index, layer in enumerate(self.layers):
            if fid in layer:
                return index
        return -1

    def write_set(self, fid: str) -> Set[QuantityKey]:
        return set(self._functions[fid].writes)

    def read_set(self, fid: str) -> Set[QuantityKey]:
        return set(self._functions[fid].reads)

    def touch_set(self, fid: str) -> Set[QuantityKey]:
        """读写全集(切分与"层内不相交"检查用)。"""
        return self.read_set(fid) | self.write_set(fid)

    def conflicting_pairs(self) -> List[Tuple[str, str, Tuple[QuantityKey, ...]]]:
        """读写集**模式相交**的行为对(M3 切分的依据;本轮只算,不开切)。

        返回 ``[(f1, f2, 相交的量), …]``,按名称排序 ⇒ 可复核。
        """
        out: List[Tuple[str, str, Tuple[QuantityKey, ...]]] = []
        ids = sorted(self._functions)
        for i, f1 in enumerate(ids):
            touch1 = self.touch_set(f1)
            for f2 in ids[i + 1:]:
                touch2 = self.touch_set(f2)
                common = tuple(sorted(touch1 & touch2))
                if common:
                    out.append((f1, f2, common))
        return out

    def layer_violations(self) -> List[Tuple[str, str, Tuple[QuantityKey, ...]]]:
        """同层内读写集相交的行为对 —— 必须是空(A-2 的不变量)。"""
        out: List[Tuple[str, str, Tuple[QuantityKey, ...]]] = []
        for layer in self.layers:
            for i, f1 in enumerate(layer):
                touch1 = self.touch_set(f1)
                for f2 in layer[i + 1:]:
                    common = tuple(sorted(touch1 & self.touch_set(f2)))
                    if common:
                        out.append((f1, f2, common))
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {
            "writers": {quantity_text(q): fid for q, fid in sorted(self.writers.items())},
            "edges": {fid: sorted(self.edges[fid]) for fid in sorted(self.edges)},
            "layers": [list(layer) for layer in self.layers],
            "order": list(self.order),
        }
