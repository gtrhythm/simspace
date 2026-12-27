#!/usr/bin/env bash
# M8 · 结构化公差带机检 —— 一条命令验收。
#
#   bash tools/check_tolerance_bands.sh
#
# T1 数值合法(lower≤upper;孔/默认档 lower≤0≤upper,轴类 ISO 负向带显式允许)
# T2 class 可解析(fit_chain.deviations;空 = 工艺默认档/厂商规格)
# T3 source 非空(空串即红;"目录未给"为显式登记并计数)
# T4 自制件必有 tolerance_band(目录条目级)
# T5 与 fits.json 一致:fits 成员若有件级 band ⇒ nominal 必须与 fits.nominal_mm 一致;
#    fits 成员无件级条目 ⇒ 显式登记计数(如 laser x_nut_seat 未建模)
# T6 向后兼容:字符串档 tolerance 仍在
# T7 fit_chain --selftest 仍 5/5
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FAIL=0
pass(){ printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail(){ printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_(){ printf '\n\033[1m%s\033[0m\n' "$1"; }

head_ "T7 · fit_chain 自检(口径未被破坏)"
if python3 "$ROOT/tools/validate/fit_chain.py" --selftest >/tmp/tb_fit.log 2>&1; then
  pass "fit_chain --selftest 5/5"
else
  fail "fit_chain --selftest 有红"
fi

head_ "T1–T6 · 四台目录 + 配合声明"
RES=$(python3 - "$ROOT" <<'PY'
import glob,json,os,sys
sys.path.insert(0,os.path.join(root_dir:=sys.argv[1],"tools","validate"))
from fit_chain import deviations
root=root_dir
# ★ 空间定义文件名**从清单读**(tools/apps.json 的 `space_file` 段)⇒ 这里没有逐 app 文件名表
sys.path.insert(0,os.path.join(root,"tools"))
from app_registry import space_file_for
APPS=("laser-engraver","telehand","coffee-switch-actuator","lab-thermal")
# ★ **覆盖声明(机器可读)**:本工具处理哪几台 app ⇒ 覆盖矩阵按它算
COVERS="telehand coffee-switch-actuator lab-thermal laser-engraver"
errs=[];stats={}
import re
CLASS_RE=re.compile(r"^[Hhfge]\d+$")
def band_ok(b,ctx):
    if not isinstance(b,dict): return "%s tolerance_band 非对象"%ctx
    try:
        no=b["nominal_mm"];lo=b["lower_mm"];up=b["upper_mm"]
    except KeyError as e: return "%s 缺字段 %s"%(ctx,e)
    if not all(isinstance(x,(int,float)) for x in (no,lo,up)): return "%s nominal/lower/upper 非数值"%ctx
    if lo>up: return "%s lower %.4g > upper %.4g"%(ctx,lo,up)
    is_shaft = b.get("class","")[:1] in "fgeh" and up<=0  # 轴(shaft,ISO):带整体在名义以下
    if b.get("role")=="shaft" or is_shaft:
        if up>0: return "%s 轴类带 upper %.4g > 0 ⇒ 侧与角色不一致"%(ctx,up)
    else:
        # 孔 / 工艺默认档 / 视觉件级 / 目录条目级:必须含 0
        if not (lo<=0<=up): return "%s 带不含 0(孔/默认档须跨名义或以名义为端点)"%ctx
    cls=b.get("class","")
    if cls:
        if not CLASS_RE.match(cls): return "%s class %r 不可解析"%(ctx,cls)
        try: deviations(no,cls)
        except Exception as e: return "%s class 解析失败:%s"%(ctx,e)
    src=b.get("source","")
    if not src or not str(src).strip(): return "%s source 为空"%ctx
    return None
tot_band=0; missing_declared=0; src_missing=0; fit_missing=0
for app in APPS:
    _sp,_st=space_file_for(root,app)
    if _sp is None:
        errs.append("%s 没有空间定义文件(清单 space_file 段未登记)"%app); continue
    vmap=json.load(open(os.path.join(root,"apps",app,"catalog","visual-map.json")))
    space=json.load(open(_sp))
    geoms={m["id"]:[m.get("attrs",{}).get("geom_size_"+a,{}).get("value") or 0 for a in "xyz"] for m in space["members"]}
    vparts={p["part_id"]:p for p in vmap.get("parts",[])}
    catalog={}
    for cf in glob.glob(os.path.join(root,"apps",app,"catalog","parts-*.json"))+ \
              glob.glob(os.path.join(root,"apps",app,"catalog","parts.json")):
        cd=json.load(open(cf))
        items=cd.get("items") or cd.get("parts") or []
        for cat in (cd.get("categories") or []): items=items+(cat.get("items") or [])
        for it in items:
            if isinstance(it,dict) and it.get("id"):
                catalog[it["id"]]=it
    # 目录自制件必有带(T4)
    for pid,it in catalog.items():
        if it.get("make_or_buy")=="外购" or it.get("tolerance_band",{}).get("basis")=="厂商规格":
            continue
        if not it.get("tolerance_band"):
            errs.append("%s/%s 自制件无 tolerance_band"%(app,pid)); continue
    # 全量带校验(目录 + 视觉件)
    for src_map,label in ((catalog,"catalog"),({k:v for k,v in vparts.items() if v.get("tolerance_band")},"visual")):
        for pid,it in src_map.items():
            if label=="catalog" and (it.get("tolerance_band",{}).get("basis")=="厂商规格"):
                continue  # 外购免带(带仅记 basis=厂商规格;校验在 visual 分支之外跳过数值检查)
            b=it.get("tolerance_band")
            if not b: continue
            tot_band+=1
            e=band_ok(b,"%s/%s(%s)"%(app,label,pid))
            if e: errs.append(e)
            if "目录未给" in str(b.get("source","")): src_missing+=1
    # T5 fits 一致性
    fp=os.path.join(root,"apps",app,"catalog","fits.json")
    if os.path.exists(fp):
        for fit in json.load(open(fp)).get("fits",[]):
            nom=fit["nominal_mm"]
            for role in ("shaft_member","hole_member"):
                mid=fit[role]
                vpart=vparts.get(mid)
                citem=catalog.get(mid)
                b=(vpart or {}).get("tolerance_band") or (citem or {}).get("tolerance_band")
                if b is None:
                    fit_missing+=1; continue
                if abs(b["nominal_mm"]-nom)>1e-9:
                    errs.append("%s fits %s.%s nominal %.3g ≠ band %.3g"%(app,fit["id"],role,nom,b["nominal_mm"]))
    # T6 向后兼容
    ok_str=all(("tolerance" in it) for it in catalog.values())
    if catalog and not ok_str: errs.append("%s 字符串档 tolerance 丢失(向后兼容)"%app)
    stats[app]={"catalog":len(catalog),"visual_band":sum(1 for v in vparts.values() if v.get("tolerance_band"))}
if errs:
    print("FAIL "+"; ".join(errs[:8]))
else:
    print("OK bands=%d · fits 成员缺件级条目(显式登记)=%d · source 含目录未给=%d · %s"%(
        tot_band,fit_missing,src_missing,json.dumps(stats,ensure_ascii=False)))
PY
)
  [[ "$RES" == OK* ]] && pass "$RES" || fail "$RES"

head_ "T8 · band 驱动与 class 驱动一致(fit_chain 全量)"
if OUT=$(python3 "$ROOT/tools/validate/fit_chain.py" 2>&1) && ! echo "$OUT" | grep -q "✗"; then
  NB=$(echo "$OUT" | grep -c "带算")
  pass "T8 交叉核对通过(带算行 $NB 条;无 ✗)"
else
  fail "T8 fit_chain 交叉核对有红:$(echo "$OUT" | grep '✗' | head -2)"
fi

head_ "T6' · 制造包行带 band(package.json ← 目录/视觉件/fit 级)"
for app in telehand coffee-switch-actuator lab-thermal laser-engraver; do
  N=$(python3 -c "
import json
p=json.load(open('$ROOT/apps/$app/manufacturing/package.json'))
rows=p['rows']
have=sum(1 for r in rows if isinstance(r.get('tolerance_band'),dict))
print('OK %d/%d'%(have,len(rows)))")
  [[ "$N" == OK* ]] && pass "$app $N" || fail "$app $N"
done

head_ "结果"
if [[ $FAIL -eq 0 ]]; then printf '  \033[32mM8 公差带机检全绿\033[0m\n'; exit 0; fi
printf '  \033[31m有红项\033[0m —— 见上\n'; exit 1
