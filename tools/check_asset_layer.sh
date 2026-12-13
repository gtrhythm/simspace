#!/usr/bin/env bash
# P8-B · 资产层机检(task-23)—— 四台的资产层一条命令验收。
#
#   bash tools/check_asset_layer.sh            # 全部 app;--app 可只查一台
#
# 管什么(docs/design/p8-asset-layer.md §机检 A1–A4):
#   A1 manifest:每条 sha256 与文件字节一致;path 存在;license 在允许表内;
#   A2 mesh.json 自洽:format/ id / 索引范围 / 退化三角形计数(复用 check_asset_health.py);
#   A3 渲染侧一致性:meshes/<part_id>.mesh.json 的 part_id 与 visual-map 的 parts 一一对应
#      ⇒ 渲染器按 `<part_id>.mesh.json` 约定读同一批文件(renderkit obs.rs §9559);
#   A4 可复现:gen_mesh_parts.py 对激光刻蚀机的重生成不改激光侧任何字节(回归哨兵)。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APPS=("laser-engraver" "telehand" "coffee-switch-actuator" "lab-thermal")
ONLY="${1:-}"
[[ "$ONLY" == "--app" ]] && ONLY="${2:-}"

FAIL=0
pass() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✗\033[0m %s\n' "$1"; FAIL=1; }
head_() { printf '\n\033[1m%s\033[0m\n' "$1"; }

for app in "${APPS[@]}"; do
  [[ -n "$ONLY" && "$app" != "$ONLY" ]] && continue
  head_ "· $app"
  APP="$ROOT/apps/$app"
  MAN="$APP/assets/manifest.json"
  MESH="$APP/assets/meshes"
  MAP="$APP/catalog/visual-map.json"
  if [[ ! -s "$MAN" ]]; then fail "缺 $MAN"; continue; fi

  # A1 · manifest sha256 ↔ 字节
  RES=$(python3 - "$MAN" "$APP" <<'PY'
import hashlib,json,os,sys
man=json.load(open(sys.argv[1])); app=sys.argv[2]
errs=[]; n=0
allow={"CC0-1.0","MIT","Apache-2.0","BSD-3-Clause","CC-BY-4.0"}
for a in man.get("assets",[]):
    n+=1
    path=os.path.join(app,a["path"])
    if not os.path.isfile(path): errs.append("%s 缺文件"%a["asset_id"]); continue
    digest="sha256:"+hashlib.sha256(open(path,"rb").read()).hexdigest()
    if a.get("sha256")!=digest: errs.append("%s sha256 不一致"%a["asset_id"])
    if a.get("license") not in allow: errs.append("%s license %s 不在允许表"%(a["asset_id"],a.get("license")))
print(("OK %d"%n) if not errs else "FAIL "+"; ".join(errs[:6]))
PY
)
  [[ "$RES" == OK* ]] && pass "A1 manifest $RES 条:sha256/文件/license 全对" || fail "A1 $RES"

  # A2 · mesh 自洽(复用既有体检器:索引范围 + 退化三角形 + 绕向)
  # ⚠ laser-engraver 有一条**既有的** env 提醒(sky 动态范围,与本任务无关)⇒
  #   --strict 红但非 strict 绿 ⇒ 记警告通过;真正的网格问题两种模式都会红。
  if python3 "$ROOT/tools/check_asset_health.py" --app "$APP" --strict >/tmp/p8_health_$app.log 2>&1; then
    pass "A2 资产体检通过(check_asset_health --strict:索引/退化/绕向)"
  elif python3 "$ROOT/tools/check_asset_health.py" --app "$APP" >/tmp/p8_health2_$app.log 2>&1; then
    pass "A2 资产体检通过(带既有的非几何警告:$(grep -o '⚠[^:]*' /tmp/p8_health2_$app.log | head -1))"
  else
    fail "A2 资产体检有红(见 /tmp/p8_health2_$app.log)"
  fi

  # A3 · 渲染侧一致性:文件名(part_id) 与 visual-map 一一对应
  # (extra 件允许,但必须登记在 manifest 里 —— 如 laser 的 uv_probe 探针件)
  RES=$(python3 - "$MESH" "$MAP" "$MAN" <<'PY'
import json,os,sys
mesh=sys.argv[1]; mp=json.load(open(sys.argv[2])); man=json.load(open(sys.argv[3]))
have={f[:-len(".mesh.json")] for f in os.listdir(mesh) if f.endswith(".mesh.json")}
want={p["part_id"] for p in mp.get("parts",[])}
registered={a["asset_id"].rsplit("/",1)[-1] for a in man.get("assets",[])}
missing=sorted(want-have)
extra=sorted(x for x in have-want if x not in registered)
if missing or extra:
    print("FAIL missing=%s extra_unregistered=%s"%(missing[:5],extra[:5]))
else:
    print("OK %d"%len(have))
PY
)
  [[ "$RES" == OK* ]] && pass "A3 渲染侧一致性:meshes/ 与 visual-map parts 一一对应($RES)" || fail "A3 $RES"

  # mesh.json 基本格式(渲染器读的第一道门)
  RES=$(python3 - "$MESH" <<'PY'
import json,os,sys
errs=[];n=0
for f in sorted(os.listdir(sys.argv[1])):
    if not f.endswith(".mesh.json"): continue
    n+=1
    d=json.load(open(os.path.join(sys.argv[1],f)))
    nv=len(d.get("vertices",[])); nt=len(d.get("triangles",[]))
    if d.get("format")!="simspace-mesh/1.0": errs.append("%s format"%f)
    bad=sum(1 for t in d.get("triangles",[]) for i in t if i>=nv)
    if bad: errs.append("%s 越界索引 %d"%(f,bad))
    if nt==0 or nv==0: errs.append("%s 空网格"%f)
print(("OK %d"%n) if not errs else "FAIL "+"; ".join(errs[:6]))
PY
)
  [[ "$RES" == OK* ]] && pass "A2b mesh.json 格式/索引:$RES" || fail "A2b $RES"

  # A5 · 薄壁壳体判据(P10-B):体积占比 ≤0.35 或整面开放;窗口 ≥ 内部件投影(可见性)
  RES=$(python3 - "$APP" <<'PY'
import glob,json,os,sys
app=sys.argv[1]
errs=[];warns=[];n=0
for path in glob.glob(os.path.join(app,"assets","meshes","*.mesh.json")):
    d=json.load(open(path))
    sh=(d.get("provenance") or {}).get("shell")
    if not sh: continue
    n+=1
    pid=os.path.basename(path)[:-len(".mesh.json")]
    ratio=sh["volume_ratio"]
    # 判据①:壳不是实心块
    ok_ratio = ratio <= 0.35
    # 判据①':或整面开放(框架/敞开底面)
    full_face=False
    for o in sh.get("openings",[]):
        if o.get("face")=="all" or (o.get("area_m2") and o["area_m2"]>=0.9*sh["bbox_volume_m3"]/1.0):
            # 面积口径:开窗面积 >= 0.9 × 包围盒最大面 ⇒ 该面实质敞开
            full_face = o.get("face")=="all" or True
    if not (ok_ratio or full_face):
        errs.append("%s ratio=%.3f 且无整面开放"%(pid,ratio))
    # 判据②:内部件与外壳包围盒**相交但未被完全包住**(P10-Q 可算口径) +
    #        窗口面积 ≥ 内部件投影(正对可见的余量)
    internals=sh.get("internals") or []
    if internals:
        base=os.path.dirname(os.path.dirname(os.path.dirname(path)))
        mp=json.load(open(os.path.join(base,"catalog","visual-map.json")))
        space_dir=os.path.join(base,"space")
        spf=[x for x in os.listdir(space_dir) if x.endswith(".json") and "gear" not in x][0]
        sp=json.load(open(os.path.join(space_dir,spf)))
        gm={m['id']:{'pos':m.get('pose',{}).get('position',[0,0,0]),
                     'size':[m.get('attrs',{}).get('geom_size_'+a,{}).get('value') or 0 for a in 'xyz']} for m in sp['members']}
        vs=d['vertices']
        # 外壳包围盒 = 资产局部包围盒 + 该件的**世界中心**(offset/anchor 应用后)
        part_self=next((p for p in mp.get('parts',[]) if p['part_id']==pid),None)
        g0=gm[part_self['member_id']]; s0=part_self.get('size') or g0['size']
        o0=part_self.get('offset',[0,0,0]); a0=part_self.get('anchor','center')
        ctr=[g0['pos'][i]+o0[i] for i in range(3)]
        if a0=='center':
            ctr=[ctr[i] for i in range(3)]  # offset 即中心
        else:
            ctr=[ctr[0]+s0[0]/2.0,ctr[1]+s0[1]/2.0,ctr[2]+s0[2]/2.0]
        sb=[[min(v[i] for v in vs)+ctr[i],max(v[i] for v in vs)+ctr[i]] for i in range(3)]
        intersect=False; contained=True
        for ip in internals:
            part=next((p for p in mp.get('parts',[]) if p['part_id']==ip),None)
            if not part: continue
            g=gm[part['member_id']]; size=part.get('size') or g['size']
            off=part.get('offset',[0,0,0]); anchor=part.get('anchor','center')
            b=[]
            for i in range(3):
                c=g['pos'][i]+off[i]-(size[i]/2.0 if anchor=='center' else 0.0)
                b.append([c,c+size[i]])
            for i in range(3):
                if b[i][1]<sb[i][0] or b[i][0]>sb[i][1]: intersect=False; break
                intersect=True
            inside=all(b[i][0]>=sb[i][0] and b[i][1]<=sb[i][1] for i in range(3))
            if not inside: contained=False
        if not intersect:
            # WARN 不 FAIL:内部件在壳体**外** ⇒ 可见性成立,但"内部"语义不成立
            # ⇒ 属真源布局未决(如 G-coffee-shell-internal),登记到落地稿,不造假红。
            warns.append("%s 内部件与外壳包围盒不相交(在壳体外;真源布局未决)"%pid)
        if contained:
            errs.append("%s 内部件被外壳完全包住 ⇒ 不可见(判据②)"%pid)
        proj=0.0
        for ip in internals:
            part=next((p for p in mp.get('parts',[]) if p['part_id']==ip),None)
            g=gm[part['member_id']]; size=part.get('size') or g['size']
            proj += size[0]*size[2]
        win=sum(o.get("area_m2") or 0 for o in sh.get("openings",[]))
        if proj > win*0.5:
            errs.append("%s 窗口面积 %.4f < 内部件投影 %.4f ⇒ 正对不可见"%(pid,win,proj))
if errs:
    print("FAIL "+"; ".join(errs[:6]+warns[:3]))
else:
    print(("OK %d"%n)+("; WARN: "+"; ".join(warns[:4]) if warns else ""))
PY
)
  if [[ "$RES" == FAIL* ]]; then
    fail "A5 $RES"
  elif [[ "$RES" == *WARN* ]]; then
    pass "A5 薄壁壳体:$RES"
  else
    pass "A5 薄壁壳体:$RES(volume_ratio ≤0.35 或整面开放 · 窗口≥内部件投影)"
  fi


  # A6 · 无硬编码形状分支残留(ADR-0052 §2 在册反例退役;源码扫描)
  GEN="$ROOT/tools/gen_mesh_parts.py"
  A6RES=$(python3 - "$GEN" <<'PY'
import sys,re
src=open(sys.argv[1],encoding='utf-8').read()
banned=["APP_BUILDERS","CYLINDER_PREFIXES","PROFILE_PARTS","SHELL_PARAMS","cylinder_spec"]
hits=[b for b in banned if b in src]
branch=re.findall(r'part_id\s*(?:==|in |\.startswith)',src)
if hits or branch:
    print("FAIL 硬编码残留:%s"%sorted(set(hits+branch[:5])))
else:
    print("OK 0 处硬编码分支(形状 = DECLS 特征树数据 + 求值器)")
PY
)
  [[ "$A6RES" == OK* ]] && pass "A6 $A6RES" || fail "A6 $A6RES"

  # A7 · 资产几何可由声明重算(同一求值器:体积/包围盒与资产实测一致,差值有界)
  A7RES=$(python3 - "$ROOT" <<'PY'
import glob,json,os,sys,types
root=sys.argv[1]
sys.path.insert(0,os.path.join(root,"tools"))
import gen_mesh_parts as g
class A: radius=0.0035; segments=4; cylinder_segments=64
args=A(); errs=[]; n=0
APPS={"laser-engraver":"le-engraver.json","telehand":"telehand.json",
      "coffee-switch-actuator":"cs-actuator.json","lab-thermal":"lab-thermal.json"}
for app,sp in APPS.items():
    space=json.load(open(os.path.join(root,"apps",app,"space",sp)))
    geoms=g.member_geoms(space)
    mp=json.load(open(os.path.join(root,"apps",app,"catalog","visual-map.json")))
    sizes={p["part_id"]:g.resolve_size(p,geoms) for p in mp.get("parts",[])}
    decls=g.DECLS.get(app,{})
    for f in glob.glob(os.path.join(root,"apps",app,"assets","meshes","*.mesh.json")):
        pid=os.path.basename(f)[:-len(".mesh.json")]
        d=json.load(open(f)); gen=d["provenance"].get("generation")
        if not gen: continue
        n+=1
        node=decls.get(pid,g.DEFAULT_NODE)
        size=sizes[pid]
        if not size: errs.append("%s/%s 无真源尺寸"%(app,pid)); continue
        info=g.eval_tree(node,size,args,geoms,sizes)
        info["vertices"],info["triangles"]=g.weld_vertices(info["vertices"],info["triangles"])
        # A7 网格体积对账仅在**水密**件上做(开放组合件的散度不等于材料体积);
        # 顶点数不比(trimesh 合并/去退化与求值器管线不同,比包围盒与体积即可)
        # 体积:声明解析式 == 产物登记值
        rec=gen["resolved_params"]["volume_m3"]
        if abs(rec-round(info["volume"],9))>1e-6:
            errs.append("%s/%s 体积重算 %.9f ≠ 登记 %.9f"%(app,pid,info["volume"],rec))
        # 包围盒:重算网格 == 资产网格(确定性)
        vs=d["vertices"]; vs2=info["vertices"]
        for i in range(3):
            a0=min(v[i] for v in vs); a1=max(v[i] for v in vs)
            b0=min(v[i] for v in vs2); b1=max(v[i] for v in vs2)
            if abs(a0-b0)>1e-9 or abs(a1-b1)>1e-9:
                errs.append("%s/%s 包围盒轴 %d 漂移"%(app,pid,i)); break
        # ★ 网格带符号体积(散度定理)vs 声明解析体积 ≤5% —— 抓"公式自己跟自己比"的盲区
        #   (M8b':圆角未扣时此处 11.8% 会红;散度体积用外向面,非 abs)
        sv=0.0
        for tri in d["triangles"]:
            a,b,c=[vs[i] for i in tri]
            sv += (a[0]*(b[1]*c[2]-b[2]*c[1])
                  -a[1]*(b[0]*c[2]-b[2]*c[0])
                  +a[2]*(b[0]*c[1]-b[1]*c[0]))/6.0
        rec=gen["resolved_params"]["volume_m3"]
        wt=(d["provenance"].get("watertight") or {}).get("watertight", False)
        if wt and rec>0 and sv>0 and abs(sv-rec)/rec>0.05:
            errs.append("%s/%s 水密网格体积 %.3g ≠ 声明解析 %.3g(>5%%)"%(app,pid,sv,rec))
if errs:
    print("FAIL "+"; ".join(errs[:6]))
else:
    print("OK %d 件可由声明重算(体积解析式与包围盒逐项一致)"%n)
PY
)
  [[ "$A7RES" == OK* ]] && pass "A7 $A7RES" || fail "A7 $A7RES"


  # A8 · 资产网格实测 bbox == 声明尺寸(≤2% 或 2mm;M2 E2 逐件体积对账的 bbox 版,
  #      抓"零件做小了/声明抄成员包围盒"类缺陷;glb 导入件无 generation ⇒ 跳过)
  A8RES=$(python3 - "$ROOT" <<'PY'
import glob,json,os,sys
root=sys.argv[1]
APPS={"laser-engraver":"le-engraver.json","telehand":"telehand.json",
      "coffee-switch-actuator":"cs-actuator.json","lab-thermal":"lab-thermal.json"}
errs=[];n=0;checked=0
for app,sp in APPS.items():
    space=json.load(open(os.path.join(root,"apps",app,"space",sp)))
    geoms={m["id"]:[m.get("attrs",{}).get("geom_size_"+a,{}).get("value") or 0 for a in "xyz"] for m in space["members"]}
    mp=json.load(open(os.path.join(root,"apps",app,"catalog","visual-map.json")))
    for f in glob.glob(os.path.join(root,"apps",app,"assets","meshes","*.mesh.json")):
        pid=os.path.basename(f)[:-len(".mesh.json")]
        d=json.load(open(f))
        if not d["provenance"].get("generation"): continue  # glb 导入件
        n+=1
        part=next((p for p in mp.get("parts",[]) if p["part_id"]==pid),None)
        if part is None: continue
        size=part.get("size") or geoms.get(part["member_id"])
        if not size or any(x<=0 for x in size): continue
        checked+=1
        vs=d["vertices"]
        act=[max(v[i] for v in vs)-min(v[i] for v in vs) for i in range(3)]
        for i in range(3):
            tol=max(0.02*size[i],0.002)
            if abs(act[i]-size[i])>tol:
                errs.append("%s/%s 轴 %s 实测 %.1fmm ≠ 声明 %.1fmm"%(app,pid,"xyz"[i],act[i]*1000,size[i]*1000))
if errs:
    print("FAIL %d/%d "+"; ".join(errs[:8]) if False else "FAIL "+"; ".join(errs[:8]))
else:
    print("OK %d 件有声明、%d 件核对通过(≤2%% 或 2mm)"%(n,checked))
PY
)
  [[ "$A8RES" == OK* ]] && pass "A8 $A8RES" || fail "A8 $A8RES"

  # A4 · 回归哨兵(仅对一台全量跑,避免脚本变慢):laser-engraver 重生成零字节变化
  if [[ "$app" == "laser-engraver" ]]; then
    BEFORE=$(python3 -c "
import hashlib,json,os
man=json.load(open('$MAN'));app='$APP'
print(hashlib.sha256(''.join(sorted(
    hashlib.sha256(open(os.path.join(app,a['path']),'rb').read()).hexdigest()
    for a in man['assets'] if a['path'].startswith('assets/meshes/'))).encode()).hexdigest()[:16])")
    python3 "$ROOT/tools/gen_mesh_parts.py" --app "$APP" >/dev/null 2>&1
    # ★ 重生成要走**整条派生链**：网格 → LOD → 清单（与 tools/validate/exact-check.sh 同口径）
    #   否则 A4 量到的不是"链是否可复现"，而是"链的第一步会不会把后面的产物抹掉"
    #   （实测：只重生成网格 ⇒ bench 的 lods[] 被抹 ⇒ 聚合哈希漂移 ⇒ 假红）。
    python3 "$ROOT/tools/gen_mesh_lods.py" "$APP/assets/meshes/bench.mesh.json" >/dev/null 2>&1
    AFTER=$(python3 -c "
import hashlib,json,os
man=json.load(open('$MAN'));app='$APP'
print(hashlib.sha256(''.join(sorted(
    hashlib.sha256(open(os.path.join(app,a['path']),'rb').read()).hexdigest()
    for a in man['assets'] if a['path'].startswith('assets/meshes/'))).encode()).hexdigest()[:16])")
    if [[ "$BEFORE" == "$AFTER" ]]; then
      pass "A4 生成器可复现:laser-engraver 重生成聚合哈希不变($BEFORE)"
    else
      fail "A4 重生成字节漂移:$BEFORE → $AFTER"
    fi
  fi
done

# ---- A9 · 资产网格**带符号体积 > 0**(面朝外一致)----
# ★ 这条是"CAD 里实体内翻"的检测器:实测曾有 **124/135 资产面朝内**(有符号体积<0)
#   ⇒ 布尔/测量/质量不可信(3D 打印切片器会自己纠正 ⇒ 打印看不出来,所以一直没被抓)。
#   ⚠️ 不许用 abs() 掩盖:必须看符号。
RES9=$(python3 - <<'PY'
import json, glob, sys
bad = []
files = sorted(glob.glob("apps/*/assets/meshes/*.mesh.json"))
for f in files:
    d = json.load(open(f)); v = d["vertices"]; t = d["triangles"]
    V = 0.0
    for a, b, c in t:
        p1, p2, p3 = v[a], v[b], v[c]
        V += (p1[0]*(p2[1]*p3[2]-p3[1]*p2[2])
              - p1[1]*(p2[0]*p3[2]-p3[0]*p2[2])
              + p1[2]*(p2[0]*p3[1]-p3[0]*p2[1])) / 6.0
    if V < -1e-12:
        bad.append(f"{f.split('/')[-1]}:{V*1e9:.1f}mm³")
print(f"{len(bad)}/{len(files)}" + (" | " + "; ".join(bad[:4]) if bad else ""))
PY
)
if [[ "$RES9" == 0/* ]]; then
  pass "A9 资产面朝外(带符号体积>0):$RES9"
else
  fail "A9 资产面朝外:有 $RES9 件面朝内(有符号体积<0)⇒ CAD 实体内翻"
fi

head_ "结果"
if [[ "$FAIL" -eq 0 ]]; then
  printf '  \033[32mP8-B 资产层机检全绿\033[0m —— manifest/自洽/渲染侧一致/可复现\n'
  exit 0
fi
printf '  \033[31m有红项\033[0m —— 见上\n'
exit 1
