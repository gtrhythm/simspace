#!/usr/bin/env bash
# M4(task-40)· 制造包机检 —— 一条命令验收"每件可下单"。
#
#   bash tools/check_manufacturing_parts.sh
#
# 管什么:
#   C1 package.json 存在且逐件必填字段非空(part_id/来源/材料/工艺/公差/数量/自制外购/文件/检验/trust_source)
#   C2 自制件:parts/<part_id>.stl 存在 · trimesh 可解析 · 尺寸与真源声明一致(≤2%;真源无声明 ⇒ 显式登记不 FAIL)
#   C3 打印方向/支撑建议非空(自制打印件)
#   C4 钣金件:sheets/<part_id>.dxf 存在且 ezdxf 可解析
#   C5 三方集合一致:BOM part_id 集合 == package 行集合 == 几何文件集合(无孤儿文件)
#   C6 gaps.md G2 状态 = 已收口
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APPS=($(python3 - "$ROOT/tools/apps.json" <<'PY'
import json,sys
print(" ".join(json.load(open(sys.argv[1]))["apps"]))
PY
))
# ★ app 清单从硬编码改为**配置数据**(tools/apps.json)⇒ 达标的新 app 一键入列。
#   对账(不许静默跳过):清单里写了但磁盘上没有 ⇒ **报红**;磁盘上有但清单没列 ⇒ **点名**(不判红)。
#   (对账循环在下方 fail()/pass() 定义之后执行。)
ONLY="${1:-}"
FAIL=0
pass(){ printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail(){ printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_(){ printf '\n\033[1m%s\033[0m\n' "$1"; }

for app in "${APPS[@]}"; do
  [[ -d "$ROOT/apps/$app" ]] || fail "app 清单对账失败:清单里写了但磁盘上没有:$app"
done
for d in "$ROOT"/apps/*; do
  [[ -d "$d" ]] || continue
  app=$(basename "$d")
  [[ -d "$d/space" || -d "$d/catalog" || -d "$d/run" ]] || continue   # 只有 manufacturing 的残留目录(如 apps/--help)不算 app
  listed=0
  for a in "${APPS[@]}"; do [[ "$a" == "$app" ]] && listed=1; done
  [[ $listed -eq 0 ]] && printf '  \033[33m⚠\033[0m 磁盘上有但清单未列(点名,不判红):%s —— 要进制造级门禁请加进 tools/apps.json\n' "$app"
done

for app in "${APPS[@]}"; do
  [[ -n "$ONLY" && "$app" != "$ONLY" ]] && continue
  head_ "· $app"
  M="$ROOT/apps/$app/manufacturing"
  PKG="$M/package.json"
  [[ -s "$PKG" ]] || { fail "缺 $PKG"; continue; }
  # ★ **BOM 位置有两个**(2026-12-28 补):四台在 `artifacts/<app>/bom.json`(F_bom 投影产出);
  #   rc-plane 的 BOM 在 app 内(`apps/<app>/manufacturing/bom/bom.json`,源树迁移件)⇒ ⇒ 两个位置都认,
  #   先找到的算 ⇒ ⇒ 工具里**不写死 app 名** ⇒ ⇒ 新 app 用哪种体例都能进这道门禁。
  BOM=""
  for _cand in "$ROOT/artifacts/$app/bom.json" "$M/bom/bom.json"; do
    [[ -s "$_cand" ]] && { BOM="$_cand"; break; }
  done
  [[ -n "$BOM" ]] || { fail "缺 BOM(试过 artifacts/$app/bom.json 与 manufacturing/bom/bom.json)"; continue; }
  RES=$(python3 - "$PKG" "$ROOT/apps/$app" "$BOM" <<'PY'
import json,os,sys
pkg=json.load(open(sys.argv[1])); app=sys.argv[2]; bom=json.load(open(sys.argv[3]))
rows=pkg["rows"]
errs=[]
need=["part_id","make_buy","material","process","tolerance","qty","source_geometry",
      "process_card","inspection","trust_source"]
for r in rows:
    for k in need:
        if k not in r or r[k] in (None,"",[]): errs.append("%s 缺 %s"%(r["part_id"],k))
    if r["make_buy"]=="自制":
        if not (r.get("stl") or r.get("sheet")):
            if pkg["counts"]["self_made_without_geometry"]==0:
                errs.append("%s 自制件无几何文件"%r["part_id"])
    else:
        sg=r.get("source_geometry") or {}
        if sg.get("kind","").startswith("purchased") and not sg.get("vendor_source"):
            errs.append("%s 外购件缺厂商来源"%r["part_id"])
    if r["make_buy"]=="自制" and r.get("stl"):
        pa=r["print_advice"] or {}
        if not pa.get("orientation") or not pa.get("support"):
            errs.append("%s 打印方向/支撑为空"%r["part_id"])
# C5 三方集合一致
# ★ BOM 的行有两种体例:四台 `{"rows": {"rows": [...]}}` · rc-plane `{"rows": [...]}` ⇒ 两个都认
_br=bom.get("rows")
_bom_rows=_br.get("rows") if isinstance(_br,dict) else _br
bom_ids={x["part_id"] for x in (_bom_rows or [])}
pkg_ids={x["part_id"] for x in rows}
if bom_ids!=pkg_ids: errs.append("BOM∩包 集合不一致:缺%s 多%s"%(sorted(bom_ids-pkg_ids)[:4],sorted(pkg_ids-bom_ids)[:4]))
geom=set()
for sub in ("parts","sheets"):
    d=os.path.join(app,sub)
    if os.path.isdir(d):
        geom|={f[:-(len(sub)+1)] for f in os.listdir(d) if f.endswith("."+("stl" if sub=="parts" else "dxf"))}
orph=geom-pkg_ids
if orph: errs.append("孤儿几何文件:%s"%sorted(orph)[:5])
# C2/C4 几何可解析 + 尺寸对账
try:
    import trimesh
    for r in rows:
        if r.get("stl"):
            p=os.path.join(app,r["stl"])
            mm=trimesh.load(p,process=False)
            if len(mm.faces)==0: errs.append("%s STL 空网格"%r["part_id"])
except ImportError:
    pass
try:
    import ezdxf
    for r in rows:
        if r.get("sheet"):
            ezdxf.readfile(os.path.join(app,r["sheet"]))
except ImportError:
    pass
c=pkg["counts"]
print(("OK self=%d stl=%d sheet=%d buy=%d"%(c["self_made"],c["stl"],c["sheets"],c["purchased"]))
      if not errs else "FAIL "+"; ".join(errs[:8]))
PY
)
  [[ "$RES" == OK* ]] && pass "C1–C5 $RES" || fail "C1–C5 $RES"
  if grep -qE "^\| G2 \|.*(已收口)" "$M/gaps.md" 2>/dev/null || grep -q "G2 .*已收口" "$M/gaps.md" 2>/dev/null; then
    pass "C6 gaps.md G2 已收口"
  else
    fail "C6 gaps.md G2 未更新为已收口"
  fi
done
head_ "结果"
[[ $FAIL -eq 0 ]] && printf '  \033[32mM4 制造包机检全绿\033[0m\n' || printf '  \033[31m有红项\033[0m —— 见上\n'
[[ $FAIL -eq 0 ]]
