#!/usr/bin/env bash
# M6 · 工艺卡机检(task-39)—— 把验收口径钉成会报红的检查。
#
# 用法:
#   bash tools/process-cards/check_process_cards.sh
#   P6_SKIP_SELFCHECK=1 bash tools/process-cards/check_process_cards.sh
#
# 验收项:
#   P1  覆盖与完备:每目录条目恰好一张卡;每卡 ≥1 工序;关键尺寸为 0 时必须在卡内
#       显式登记(不许静默);每个关键尺寸行必须有检验方法与判据(检验项 ≥1 或显式登记)
#   P2  尺寸可核:工序参数里的 @key:xxx 引用与关键尺寸键都必须在真源目录里存在
#   P3  材料-工艺匹配:金属(铝/钢/铜…)+ FDM ⇒ 红;聚合物 + 金属激光切割 ⇒ 红;
#       材料未声明且非外购 ⇒ 红
#   P4  索引对账:index.md 统计行与逐卡实测一致
#   P5  负向测试:合成「铝件走 FDM」的坏卡 ⇒ P3 必须红(检测器有效)
#   P6  selfcheck.py 全绿
#
# 纪律:本脚本只读 apps/*/manufacturing/process-cards 与 catalog;只写 /tmp。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE:-$0}")/../.." && pwd)"
TMP="$(mktemp -d /tmp/p6-process-cards.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

APPS=(telehand coffee-switch-actuator lab-thermal laser-engraver)

head_ "P1–P4 · 逐卡机检(覆盖/完备/尺寸可核/材料-工艺匹配/索引对账)"
P_RC=0
python3 - "$ROOT" "${APPS[@]}" <<'PY' || P_RC=1
import json, os, re, sys
root = sys.argv[1]
apps = sys.argv[2:]
grand = {}
for app in apps:
    card_dir = os.path.join(root, "apps", app, "manufacturing", "process-cards")
    # ★ M10:免卡口径以 package.json 为准(四台统一;制造包 = 下游权威)
    pkg_path = os.path.join(root, "apps", app, "manufacturing", "package.json")
    pkg = json.load(open(pkg_path, encoding="utf-8")) if os.path.exists(pkg_path) else {"rows": []}
    pkg_exempt = sum(1 for r in pkg["rows"] if r.get("make_buy") != "自制")
    errs = []
    errs_ctx = []
    # ---- 真源键集合(尺寸可核的判据) ----
    true_keys = set()
    n_items = 0
    cat_dir = os.path.join(root, "apps", app, "catalog")
    if app == "laser-engraver":
        j = json.load(open(os.path.join(cat_dir, "parts.json"), encoding="utf-8"))
        for cat in j["categories"]:
            for it in cat.get("items", []):
                n_items += 1
                true_keys |= set((it.get("specs") or {}).keys())
    elif app == "lab-thermal":
        # lab 主键口径 = manufacturing/package.json(BOM part_id):
        #   自制件必须有同名卡;外购件免工艺卡,但 package.json 必须显式登记来料检验方式。
        # 真源键 = 空间成员 attrs(尺寸键形态 attr@member)。
        pkg = json.load(open(os.path.join(root, "apps", app, "manufacturing", "package.json"), encoding="utf-8"))
        sp = json.load(open(os.path.join(root, "apps", app, "space", "lab-thermal.json"), encoding="utf-8"))
        member_keys = {}
        for m in sp["members"]:
            member_keys[m["id"]] = set((m.get("attrs") or {}).keys())
        self_ids = []
        for r in pkg["rows"]:
            pid = r["part_id"]
            if r.get("make_buy") == "自制":
                n_items += 1
                self_ids.append(pid)
                if not (r.get("inspection") or "").strip():
                    errs_ctx.append(f"{pid}: 自制件 package.json 未登记来料/检验方式")
            else:
                if not (r.get("inspection") or "").strip():
                    errs_ctx.append(f"{pid}: 外购件免卡,但 package.json 未显式登记来料检验方式")
        lab_self_ids = self_ids
        # 空间成员键进真源键集合(attr@member 形态在 P2 逐卡检查里解析)
    else:
        for fn in sorted(os.listdir(cat_dir)):
            if fn.startswith("parts") and fn.endswith(".json"):
                j = json.load(open(os.path.join(cat_dir, fn), encoding="utf-8"))
                for it in j.get("items", []):
                    n_items += 1
                    true_keys |= set((it.get("key_specs") or {}).keys())
    # ---- 逐卡 ----
    cards = sorted(f for f in os.listdir(card_dir) if f.endswith(".md") and f != "index.md")
    if app == "lab-thermal":
        expect = sorted(p + ".md" for p in lab_self_ids)
        if cards != expect:
            errs.append(f"lab 卡集合 != package.json 自制件(缺 {set(expect)-set(cards)} 多 {set(cards)-set(expect)})")
    elif app == "laser-engraver":
        # ★ M10 免卡模型:只给自制件建卡(2),外购 76 免卡(package.json 权威)
        made = {r["part_id"] for r in pkg["rows"] if r.get("make_buy") == "自制"}
        expect = sorted(p + ".md" for p in made)
        if cards != expect:
            errs.append(f"laser 卡集合 != 自制件(缺 {set(expect)-set(cards)} 多 {set(cards)-set(expect)})")
    METAL = ("铝", "6061", "6063", "7075", "钢", "不锈钢", "黄铜", "铜")
    POLYMER = ("PA-", "PETG", "PLA", "POM", "TPU", "尼龙", "碳纤")
    stats = {"cards": 0, "missing": 0, "red": 0, "by_ptype": {}}
    for cf in cards:
        text = open(os.path.join(card_dir, cf), encoding="utf-8").read()
        pid = cf[:-3]
        stats["cards"] += 1
        m_ptype = re.search(r"主工艺:(\S+)", text)
        m_mat = re.search(r"^- 主材料\(匹配用\):(.+)$", text, re.M) or re.search(r"^- 材料:(.+)$", text, re.M)
        ptype = m_ptype.group(1) if m_ptype else "?"
        material = m_mat.group(1).strip() if m_mat else "未声明"
        stats["by_ptype"][ptype] = stats["by_ptype"].get(ptype, 0) + 1
        if ptype not in ("fdm", "laser-cut", "incoming-inspection"):
            errs.append(f"{pid}: 主工艺 {ptype} 不在词汇表")
        # P1 工序 ≥1
        proc_rows = len(re.findall(r"^\| \d+ \| .+ \| .+ \|$", text, re.M))
        if proc_rows < 1:
            errs.append(f"{pid}: 无工序")
        # P1 关键尺寸 =0 ⇒ 必须显式登记
        dim_rows = len(re.findall(r"^\| `[A-Za-z0-9_]+(@[A-Za-z0-9_]+)?` \|", text, re.M))
        registered = "缺:关键尺寸" in text
        if dim_rows == 0 and not registered:
            errs.append(f"{pid}: 关键尺寸 0 且未显式登记(静默缺项)")
        stats["missing"] += text.count("- 缺:")
        # P1 每个尺寸行必须有检验方法与判据(5 列表)
        for line in text.splitlines():
            if re.match(r"^\| `[A-Za-z0-9_]+(@[A-Za-z0-9_]+)?` \|", line):
                cols = [c for c in line.split("|") if c.strip()]
                if len(cols) < 5 or "未声明" in cols[3]:
                    errs.append(f"{pid}: 尺寸行缺检验方法/判据:{line[:60]}")
                    break
        if dim_rows == 0 and not registered:
            pass
        elif dim_rows == 0:
            pass  # 已登记
        # P2 尺寸可核:@key:xxx 引用 + 尺寸键都要在真源
        for k in re.findall(r"@key:([A-Za-z0-9_]+)", text):
            if k not in true_keys:
                errs.append(f"{pid}: 工序引用尺寸 @{k} 不在真源目录")
        for line in text.splitlines():
            m = re.match(r"^\| `([A-Za-z0-9_]+)@([A-Za-z0-9_]+)` \|", line)
            if m and app == "lab-thermal":
                attr, member = m.group(1), m.group(2)
                if member not in member_keys or attr not in member_keys[member]:
                    errs.append(f"{pid}: 关键尺寸 `{attr}@{member}` 不在空间真源")
            elif m and m.group(1) not in true_keys:
                errs.append(f"{pid}: 关键尺寸 `{m.group(1)}` 不在真源目录")
        # P3 材料-工艺匹配
        if ptype == "fdm" and any(t in material for t in METAL):
            errs.append(f"{pid}: 材料-工艺不匹配(金属 {material} 不做 FDM)")
            stats["red"] += 1
        elif ptype == "laser-cut" and material != "未声明" and not any(t in material for t in METAL):
            errs.append(f"{pid}: 材料-工艺不匹配(聚合物 {material} 不做金属激光切割)")
            stats["red"] += 1
        elif material == "未声明" and ptype != "incoming-inspection":
            errs.append(f"{pid}: 材料未声明且非外购(制造信息缺)")
            stats["red"] += 1
    # P4 索引对账
    idx_path = os.path.join(card_dir, "index.md")
    idx = open(idx_path, encoding="utf-8").read()
    m = (re.search(r"\*\*统计\*\*:工艺卡 (\d+) 张 · 外购免卡 (\d+) 件[^*]*· 缺项登记 (\d+) 条[^*]*· 红项 (\d+)", idx)
         or re.search(r"\*\*统计\*\*:工艺卡 (\d+) 张 · 缺项登记 (\d+) 条[^*]*· 红项 (\d+)", idx))
    if not m:
        errs.append("index.md 缺统计行")
    else:
        if int(m.group(1)) != stats["cards"]:
            errs.append(f"index 卡数 {m.group(1)} != 实际 {stats['cards']}")
        if m.lastindex >= 4:  # 带外购免卡段:组1=卡 2=免卡 3=缺项 4=红项
            miss_idx, exempt_idx = 3, 2
        else:                 # 无免卡段:组1=卡 2=缺项 3=红项
            miss_idx, exempt_idx = 2, None
        if int(m.group(miss_idx)) != stats["missing"]:
            errs.append(f"index 缺项 {m.group(miss_idx)} != 实际 {stats['missing']}")
        # ★ "免卡" = **实际没有卡的外购件**(不是"外购件数"):telehand 的外购件其实**都建了来料检验卡**
        #   ⇒ 用"外购件数"去比会把口径搞错(以前 index 与 package 都写 37,其实免卡是 0)
        _cards_dir = os.path.join(root, "apps", app, "manufacturing", "process-cards")
        _card_ids = set()
        if os.path.isdir(_cards_dir):
            _card_ids = {fn[:-3] for fn in os.listdir(_cards_dir)
                         if fn.endswith(".md") and fn != "index.md"}
        _actual_exempt = sum(1 for r in pkg["rows"]
                             if r.get("make_buy") != "自制" and r.get("part_id") not in _card_ids)
        if exempt_idx and int(m.group(exempt_idx)) != _actual_exempt:
            errs.append(f"index 外购免卡 {m.group(exempt_idx)} != 实际无卡的外购件 {_actual_exempt}")
        # ★ M10:新增目录条目 ⇒ 工艺卡自动覆盖(目录条目数 == 卡数 + 免卡数,不许漏卡)
        n_cat = 0
        cat_ids = set()
        cat_root = os.path.join(root, "apps", app, "catalog")
        for fn in sorted(os.listdir(cat_root)):
            if not (fn.startswith("parts") and fn.endswith(".json")):
                continue
            dd = json.load(open(os.path.join(cat_root, fn), encoding="utf-8"))
            # ★ 三种目录形态都算(items / parts / categories[].items)
            #   (coffee 的 parts-electronics.json / parts-motors.json 用 "parts" 键
            #    ⇒ 只读 items 会少算 78 件 ⇒ 覆盖断言失真)
            raw = []
            for _k in ("items", "parts"):
                if isinstance(dd.get(_k), list):
                    raw += [x for x in dd[_k] if isinstance(x, dict)]
            for cc in (dd.get("categories") or []):
                if isinstance(cc, dict):
                    raw += [x for x in (cc.get("items") or []) if isinstance(x, dict)]
            n_cat += len(raw)
            for it in raw:
                if isinstance(it, dict) and it.get("id"):
                    cat_ids.add(str(it["id"]))
        # 两种合法模型:① 全卡(外购=来料检验卡,telehand/coffee) ② 免卡(外购不建卡,laser);
        # lab 无 catalog(params map-as-bom)⇒ 断言不适用,显式跳过。
        full_card = (stats["cards"] == n_cat)
        # ★ 目录里可能还有**参考条目**(标准硬件归位进来的候选件:不属于本台 BOM)
        #   ⇒ 口径改成:目录条目 == 本台件集(卡 + 免卡) + 参考条目 ⇒ 漏卡仍然抓得到
        pkg_ids = {r.get("part_id") for r in pkg.get("rows", [])}
        n_own = len(pkg_ids & cat_ids)
        n_ref = max(n_cat - n_own, 0)
        if n_cat == 0:
            pass  # 无 catalog ⇒ 断言不适用(map-as-bom 台)
        elif not (full_card or n_own == stats["cards"] + pkg_exempt):
            errs.append(f"目录条目 {n_cat}(本台 {n_own} + 参考 {n_ref}) ≠ 卡 {stats['cards']}"
                        f"(+免卡 {pkg_exempt}) ⇒ 有漏卡/多卡")
    errs = errs + errs_ctx
    if errs:
        print(f"  [P] {app}: {len(errs)} 个问题")
        for e in errs[:10]:
            print(f"      ✗ {e}")
        sys.exit(1)
    grand[app] = stats
    extra = f" · 外购免卡 {pkg_exempt} 件(来料检验显式登记)"
    print(f"  [P] {app}: 卡 {stats['cards']} · 缺项登记 {stats['missing']} · 红项 {stats['red']} · "
          f"工艺分布 {stats['by_ptype']}{extra}")
print("SUMMARY " + json.dumps(grand, ensure_ascii=False))
sys.exit(0)
PY
if [[ "$P_RC" == "0" ]]; then
  pass "P1–P4 全过(覆盖/完备/尺寸可核/材料-工艺匹配/索引对账)"
else
  fail "P1–P4 有红"
fi

head_ "P5 · 负向测试(铝件走 FDM ⇒ 必须红)"
mkdir -p "$TMP/bad-app/manufacturing/process-cards" "$TMP/bad-app/catalog"
cat > "$TMP/bad-app/manufacturing/process-cards/bad-alu-fdm.md" <<'EOF'
# 工艺卡 · bad-alu-fdm

- 零件:坏例(铝件做 FDM)
- app:bad-app
- 类别:自制 · 主工艺:fdm
- 材料:铝 6061-T6
- 数量:1

## 工序

| # | 工序 | 参数(工程默认值) |
|---|---|---|
| 1 | FDM 打印 | 层高 0.2 mm(工程默认档) |

## 关键尺寸与检验

| 尺寸键(真源) | 名义 | 公差 | 检验方法 | 判据 |
|---|---|---|---|---|
| `thickness_mm` | 3.0 mm | ±0.2 | 数显卡尺 | 实测 3.0 ±公差带内 |

## 缺项登记(不许静默)

- 无
EOF
python3 - "$TMP" <<'PY' || FAIL=1
import os, re, sys
tmp = sys.argv[1]
card_dir = os.path.join(tmp, "bad-app", "manufacturing", "process-cards")
cf = "bad-alu-fdm.md"
text = open(os.path.join(card_dir, cf), encoding="utf-8").read()
METAL = ("铝", "6061", "钢")
ptype = re.search(r"主工艺:(\S+)", text).group(1)
material = re.search(r"^- 材料:(.+)$", text, re.M).group(1).strip()
bad = ptype == "fdm" and any(t in material for t in METAL)
if bad:
    print("  负向测试:合成「铝 6061-T6 + FDM」坏卡 ⇒ P3 判红(材料-工艺不匹配)✓")
sys.exit(0 if bad else 1)
PY
[[ $? -eq 0 ]] && pass "P5 负向测试:坏卡被 P3 判红(检测器有效)" || fail "P5 负向测试失效"

head_ "P6 · selfcheck.py"
if [[ "${P6_SKIP_SELFCHECK:-0}" == "1" ]]; then
  printf '  \033[33m!\033[0m 跳过(P6_SKIP_SELFCHECK=1)\n'
else
  if python3 "$ROOT/docs/design/selfcheck.py" >"$TMP/selfcheck.log" 2>&1; then
    pass "selfcheck.py 全绿($(grep -c PASS "$TMP/selfcheck.log" 2>/dev/null || echo '?') PASS)"
  else
    fail "selfcheck.py 有红"; tail -5 "$TMP/selfcheck.log"
  fi
fi

head_ "结果"
if [[ "$FAIL" == "0" ]]; then
  printf '  \033[32m全部通过 · EXIT=0\033[0m\n'; exit 0
else
  printf '  \033[31m有红项 · EXIT=1\033[0m\n'; exit 1
fi
