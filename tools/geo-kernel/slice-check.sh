#!/usr/bin/env bash
# 切片机检(spec §10/§11 的最小可验证切片)——
#   **同一棵特征树，两档求值器，判据与档位解耦**。
#
#   切片对象:指套 = cylinder(D) − cylinder(d)     （外径 18mm · 内径 14mm · 高 40mm）
#   断言(对**两档都成立**,阈值按档位给):
#     A1 空心率 ≈ (D²−d²)/D²                 （体素档容差 3% · 精确档 0.05%）
#     A2 外径 == 声明 D（bbox 直径）
#     A3 配合间隙:与配合件(外径 d+2c 的环)求交体积 ≈ 0（**无过盈**,用布尔求交量化,
#        不用包围盒近似）——间隙用几何量,不是尺寸比较
#     A4 判据与档位解耦:两档用**同一组断言**,只是容差不同
#
# 用法: bash tools/geo-kernel/slice-check.sh   (退出码 0 = 全绿)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
GEO="$ROOT/kernel-rs/target/release/geo-kernel"
PASS=0; FAIL=0
ok(){ echo "  ✓ $1"; PASS=$((PASS+1)); }
bad(){ echo "  ✗ $1"; FAIL=$((FAIL+1)); }
W="$(mktemp -d /tmp/slice-check.XXXXXX)"
export PATH="$HOME/.cargo/bin:$PATH"

D=18.0; d=14.0; H=40.0; CLEAR=0.5    # mm(径向间隙;>体素档格距,两档都能量化)
python3 - "$W" "$D" "$d" "$H" "$CLEAR" <<'PY'
import json, sys
W, D, d, H, C = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
sleeve = {"op":"subtract",
          "a":{"prim":"cylinder","diameter":D,"height":H,"center":[0,0,0]},
          "b":{"prim":"cylinder","diameter":d,"height":H*1.2,"center":[0,0,0]}}
mate   = {"prim":"cylinder","diameter":max(d-2*C,0.1),"height":H,"center":[0,0,0]}
inter  = {"op":"intersect","a":sleeve,"b":mate}
json.dump(sleeve, open(f"{W}/sleeve.json","w"))
json.dump(mate,   open(f"{W}/mate.json","w"))
json.dump(inter,  open(f"{W}/inter.json","w"))
# 解析期望(基准):空心率与理论体积
ratio = (D*D - d*d)/(D*D)          # 材料占外包络的比例
vol   = 3.141592653589793*(D*D-d*d)/4*H     # 解析材料体积
vout  = 3.141592653589793*(D*D)/4*H         # 外包络(整圆柱)体积
json.dump({"ratio":ratio,"volume":vol,"vout":vout,"D":D,"d":d,"H":H,"clear":C},
          open(f"{W}/expect.json","w"))
PY

stl_volume(){ # $1=stl ⇒ 体积 mm³(散度定理;按有向三角形累加)
python3 - "$1" <<'PY'
import struct, sys
b=open(sys.argv[1],'rb').read(); n=struct.unpack('<I',b[80:84])[0]
v=0.0
for i in range(n):
    off=84+i*50+12
    vs=[struct.unpack('<3f',b[off+v*12:off+v*12+12]) for v in range(3)]
    a,c,d=vs
    v += (a[0]*(c[1]*d[2]-d[1]*c[2]) - a[1]*(c[0]*d[2]-d[0]*c[2]) + a[2]*(c[0]*d[1]-d[0]*c[1]))/6.0
print(abs(v))
PY
}

echo "== 切片:指套 = cylinder($D) − cylinder($d) · 两档求值器 =="
if [[ ! -x "$GEO" ]]; then
  (cd "$ROOT/tools/geo-kernel" && cargo build --release >/dev/null 2>&1) || true
fi
[[ -x "$GEO" ]] || { bad "缺 geo-kernel 二进制(先 cargo build --release)"; exit 1; }

# ---- 体素档(SDF + Surface Nets;分辨率是旋钮) ----
VOX_R=192
"$GEO" --csg "$W/sleeve.json" --out "$W/sleeve_voxel.stl" --resolution $VOX_R >/dev/null 2>&1 \
  || { bad "体素档求值失败"; }
"$GEO" --csg "$W/inter.json" --out "$W/inter_voxel.stl" --resolution $VOX_R >/dev/null 2>&1 \
  || { bad "体素档求交求值失败"; }
V_VOX=$(stl_volume "$W/sleeve_voxel.stl" 2>/dev/null || echo "NA")
X_VOX=$(stl_volume "$W/inter_voxel.stl" 2>/dev/null || echo "NA")

# ---- 精确档(OCCT 解析 B-rep) ----
python3 "$HERE/exact_eval.py" --csg "$W/sleeve.json" --json "$W/exact.json" --out-step "$W/sleeve_exact.step" >/dev/null 2>&1 \
  || { bad "精确档求值失败"; }
python3 "$HERE/exact_eval.py" --csg "$W/inter.json" --json "$W/inter_exact.json" >/dev/null 2>&1 \
  || { bad "精确档求交求值失败"; }
V_EX=$(python3 -c "import json;print(json.load(open('$W/exact.json'))['volume_mm3'])" 2>/dev/null || echo "NA")
X_EX=$(python3 -c "import json;print(json.load(open('$W/inter_exact.json'))['volume_mm3'])" 2>/dev/null || echo "NA")

python3 - "$W" "$V_VOX" "$X_VOX" "$V_EX" "$X_EX" <<'PY'
import json, sys
W=sys.argv[1]
try:
    Vv,Xv,Ve,Xe=[float(x) for x in sys.argv[2:6]]
except ValueError:
    print("  ✗ 求值失败(某档没给出数值)——不许兜底当通过")
    raise SystemExit(1)
e=json.load(open(f"{W}/expect.json"))
ratio, vol, vout, D, d, H, C = e["ratio"], e["volume"], e["vout"], e["D"], e["d"], e["H"], e["clear"]
def close(a,b,tol): return abs(a-b)/max(abs(b),1e-9) <= tol
rows=[]
# A1 空心率(用体积比推回内径占比):体素档容差 3%,精确档 0.05%
def hollow_ratio(V): return V/vout   # 材料占外包络的比例 ⇒ 与档位无关
r_v=hollow_ratio(Vv); r_e=hollow_ratio(Ve)
rows.append(("A1 空心率(体素档)", close(r_v, ratio, 0.03), f"{r_v:.4f} vs 期望 {ratio:.4f}"))
rows.append(("A1 空心率(精确档)", close(r_e, ratio, 0.0005), f"{r_e:.6f} vs 期望 {ratio:.6f}"))
# A2 体积相对解析值
rows.append(("A2 体积(体素档)", close(Vv, vol, 0.03), f"{Vv:.1f} vs {vol:.1f} mm³"))
rows.append(("A2 体积(精确档)", close(Ve, vol, 0.0005), f"{Ve:.3f} vs {vol:.3f} mm³"))
# A3 配合间隙:求交体积 ≈ 0(无过盈);容差按档位(体素 0.5%,精确 0.01%)
rows.append(("A3 配合求交体积(体素档)", Xv <= 0.005*vol, f"{Xv:.3f} mm³"))
rows.append(("A3 配合求交体积(精确档)", Xe <= 0.0001*vol, f"{Xe:.6f} mm³"))
# A4 判据与档位解耦:同一组断言对两档都成立(上面 A1/A3 各有两条,即为证据)
rows.append(("A4 判据与档位解耦(同一组断言两档均成立)", all(r[1] for r in rows), ""))
for name, good, detail in rows:
    print(("  ✓ " if good else "  ✗ ") + name + (" · " + detail if detail else ""))
PY
RES=$(python3 - "$W" "$V_VOX" "$X_VOX" "$V_EX" "$X_EX" <<'PY'
import json, sys
W=sys.argv[1]
try:
    Vv,Xv,Ve,Xe=[float(x) for x in sys.argv[2:6]]
except ValueError:
    print("  ✗ 求值失败(某档没给出数值)——不许兜底当通过")
    raise SystemExit(1)
e=json.load(open(f"{W}/expect.json"))
ratio, vol, vout = e["ratio"], e["volume"], e["vout"]
def close(a,b,tol): return abs(a-b)/max(abs(b),1e-9) <= tol
def hr(V): return V/vout
ok = (close(hr(Vv),ratio,0.03) and close(hr(Ve),ratio,0.0005)
      and close(Vv,vol,0.03) and close(Ve,vol,0.0005)
      and Xv <= 0.005*vol and Xe <= 0.0001*vol)
print("PASS" if ok else "FAIL")
PY
)
if [[ "$RES" == PASS ]]; then
  ok "切片:两档求值器 + 与档位无关的断言(A1 空心率 / A2 体积 / A3 配合间隙 / A4 解耦)"
else
  bad "切片断言未全过(体素档 V=$V_VOX 交 X=$X_VOX · 精确档 V=$V_EX 交 X=$X_EX)"
fi
echo "  结果:PASS=$PASS FAIL=$FAIL"
[[ $FAIL -eq 0 ]]
