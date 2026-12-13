# 制造信息轨(M3 / 轨道I)· 落地记录

> **状态**:现行(2026-11-30 · task-37 + task-38 · teammate p3-bom 承接)。
> **一句话**:给每台设备的每个零件挂上**可下单的制造信息**(材料牌号 · 工艺 · 公差 · 表面处理 ·
> 成本 · 来源(厂商规格页+访问日期) · **自制/外购** · 关联几何 · **trust_source**),与几何**同源
> 但不是几何**,独立成段、分开标注、不混进形状。规格依据
> [manufacturing-package-spec.md](./manufacturing-package-spec.md) §2(M1);纲领见
> [multi-granularity-push.md](./multi-granularity-push.md) §1 轨道 I。
> 机检:`tools/bom-projection/p3-check.sh` **25 过 / 0 红**(C0–C7,2026-11-30 实跑)。

## 1 · 与几何轨的分工(不混铁律)

| | 几何(轨道 A/B/G) | 制造信息(本轨 I/M3) |
|---|---|---|
| 真源 | space `geom_*` · asset-mesh · 特征树 | `catalog/parts-*.json`(BOM 真源) |
| 投影 | STEP/DXF/STL(形状) | bom.json/bom.csv 的 `manufacturing` 段(mode=table) |
| 在 CAD 里的形态 | 实体/面/装配树 | **只有颜色 + 逐成员 PRODUCT 命名**(实测 assembly.step:AP214,无 MATERIAL/TOLERANCE 属性)⇒ 工艺/公差**不进 STEP 形状**,在 BOM 侧,登记表 cad-bom 行如实声明 |
| 出处 | 几何真源 SHA-256 | 目录文件 + catalog_version + SHA-256(逐行 source_sha256 + trust_source) |

## 2 · 目录侧统一字段(向后兼容,纯增量)

对 9 份目录 × 350 条目做**只加不减**迁移(telehand/coffee 各 4 份 + laser-engraver parts.json;
lab-thermal 无采购目录,缺口 G-lab-bom-1 在案):

- 每条新增 `make_or_buy`(自制/外购;parts-made ⇒ 自制,其余 ⇒ 外购)、`tolerance`、
  `surface_treatment`(缺 ⇒ 显式 `"未声明(目录未给)"`,coffee 自制件已有 tolerance 的保留);
- 已有字段不动:材料(`material` / `key_specs.material` / `specs.material`)· 工艺(`process`)·
  成本(`unit_price_cny` / `price_cny_range` / `material_cost_cny+extended_cost_cny`)·
  来源(`source_url+source_checked` / `source{doc,accessed}` / 文档级 `generator`);
- 有 `field_spec` 段的目录同步登记新字段语义。

投影器(tools.bom-projection/1.1)统一读法:三代目录形态(items[]/parts[]/categories[]/nested)
→ 每行一个 `manufacturing` 段;**任何字段缺 ⇒ 显式"目录未给",不许静默空**。

## 3 · 逐台数字(2026-11-30 实测)

| app | 条目数 | source 完全未给(显式计数) | source 非空率 | 自制 | 外购 | 未声明 | 几何关联命中率(基线) |
|---|---|---|---|---|---|---|---|
| telehand | 112 | 0 | 100%(112/112 显式) | 75 | 37 | 0 | **81/112 = 72.3%**(基线 81) |
| coffee-switch-actuator | 162 | 32(目录自标"待核/404") | 100%(全部显式) | 18 | 144 | 0 | **2/162 = 1.2%**(基线 2) |
| lab-thermal | 15 | 0(map-as-bom) | 100% | 0 | 0 | 15(G-lab-bom-1) | **15/15 = 100%**(基线 15) |
| laser-engraver | 76 | 0 | 100%(source{doc,accessed} 最全) | 0 | 76 | 0 | **0/76 = 0%**(基线 0) |

命中率口径:行有挂接成员(visual-map 全词引用发现)**或**目录自带 `geometry_ref`(made 件 STL
真源)⇒ 命中。基线钉在机检 C7(`HIT_BASE`),**只许升不许降**。

## 4 · trust_source(ADR-0052 §3 同粒度证据)

每行挂 `trust_source`:`{catalog: {file, sha256, catalog_version}}` +
`{geometry: {file, sha256, via}}`(挂接 ⇒ 空间定义指纹;made ⇒ 目录 STL 指纹;两者皆无 ⇒ null
+ verdict 明说"仅目录指纹可复算,缺几何证据")——**制造级部件至少有目录字节指纹这一层证据,
机检 C4/C7 可独立复算**。

## 5 · cad-bom 登记行

bom.json `summary.cad_bom_registry_rows`:逐空间成员 `decision`(yes ⇔ 被至少一行挂接)+
`export_spec.mode="table"` + `source=catalog 文件+catalog_version+sha256`(逐文件)+
`verification=条目数对账 + source 非空率 + 几何关联命中率` + note(CAD 只带颜色与元数据引用,
工艺/公差在 BOM 侧)。telehand 实测 76 成员 18 yes。登记表轨(tools/registry,另一任务写域)
可直接引用本段;本轨不改 tools/registry。

## 6 · 机检(p3-check.sh,一条命令)

C0 构建/依赖口径 · C0.1 四 app 基准投影 · C1 条目数对账(112/162/15/76 零丢失)·
C2 未挂接显式列出 · C3 变体覆盖视图变化+出处必不同 · C4 只读/幂等/出处复算(独立 Python 重算
canonical_hash)· **C6** source 非空率 100%(显式口径)+ 无静默空字段 + CSV 29 列同构 +
trust_source 逐行在 · **C7** 自制/外购与目录**独立重算**一致 + 命中率 ≥ 基线 + cad-bom 行自洽
· C5 selfcheck 全绿(395/395)。

## 7 · 诚实边界(不藏)

1. **公差只有标称值**:目录里的 tolerance 是"有/未声明"两态 + 少数标称;真制造要**公差带/配合链**,
   未建模(M3→M6/M7 边界;检验与互换性按标称算 ⇒ 实物有偏差)。
2. **"可直接下单"以目录为准**:外购件的 vendor_model + order_url 是目录给的规格页/行情出处;
   coffee 32 件目录自标"待核/404" ⇒ 如实计数,下单前需人工复核;telehand 自制件的出处是
   生成器形态(generator/source_of_truth),不是厂商页。
3. **lab-thermal 无采购目录**:map-as-bom(make_or_buy=未声明,制造字段全"目录未给"),
   采购清单补齐后换 `--bom` 即可,投影器不用改(G-lab-bom-1)。
4. **laser-engraver 命中率 0**:其 76 条采购目录与 gear-train-A 空间成员零引用交集 ——
   目录管整台雕刻机的采购,空间只建了齿轮传动样例;补挂接 = 在 visual-map 条目 note 里加
   `#/items[id=…]` 引用(目录/映射侧增量,投影器不发明)。
5. **表面处理/工艺对绝大多数外购件是"目录未给"**:采购件工艺由供应商定,目录没写就不发明;
   自制件 150 件(telehand 75 + coffee 18 × 数量)工艺/材料齐,公差/表面处理显式未声明。
6. **成本口径混杂**:单价 / 行情区间 / 材料成本三种形态并存,`cost_text` 如实保留原口径,
   `cost_cny` 只在有数字时给;汇总成本(总价)不在本轨(避免把行情当报价)。
7. **STEP 元数据现状**:AP214 PRODUCT 命名 + 颜色已带;材料/工艺/公差属性未写(STEP 写入属
   轨道 B 写域);本轨以 cad-bom 行 note 如实声明,不虚报"CAD 已带制造信息"。

## 8 · 复核命令

```bash
tools/bom-projection/p3-check.sh       # 25 过 / 0 红
python3 docs/design/selfcheck.py       # 395/395
# 逐台数字:python3 -c "import json;print(json.load(open('artifacts/<app>/bom.json'))['summary']['manufacturing_m3'])"
```
