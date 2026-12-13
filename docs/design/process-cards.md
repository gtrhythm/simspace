# M6 · 工艺卡与检验 落地记录(2026-11-30 · task-39)

> **状态**:现行落地记录。规格见 [manufacturing-package-spec.md](./manufacturing-package-spec.md) §2(实物包清单 · 每件必填字段 · M6 门禁)。
> **承接**:p3-dxf。纪律继承:投影只读 · 声明读集 · 缺项显式登记(不许静默)。

## 1 · 交付物

| 件 | 位置 |
|---|---|
| 生成器 | `tools/process-cards/build_process_cards.py`(只读 catalog 真源 + projection-registry;只写 `apps/<app>/manufacturing/process-cards/`) |
| 机检 | `tools/process-cards/check_process_cards.sh`(P1–P6,一条命令全绿;`P6_SKIP_SELFCHECK=1` 可跳 selfcheck) |
| 产物 | 四台 `apps/<app>/manufacturing/process-cards/<part>.md` + 各自 `index.md`(按**装配-工序序列**排序:来料检验 → 下料/打印 → 装配) |

## 2 · 卡片结构(每件一张,机器可解析)

`# 工艺卡 · <part_id>` + 字段行(零件/app/类别/主工艺/材料/**主材料(匹配用)**/数量/几何文件/来源/**trust_source**)→ `## 工序`(编号表:工序 · 参数工程默认值)→ `## 关键尺寸与检验`(尺寸键(真源) · 名义 · 公差 · 检验方法(量具) · 判据)→ `## 上下游依赖` → `## 风险提示` → `## 缺项登记(不许静默)`。

**工艺类型**:自制 = `fdm`(层高 0.2 · 壁数 3 · 填充 40% · 打印方向)· `laser-cut`(板厚 · 去毛刺 · 折弯 ±1° · 攻丝底孔 M3/M4/M8)· 末道装配(扭矩默认 M3=1.2 · M4=2.8 · M8=20 N·m);外购 = `incoming-inspection`(来料检验:型号/外观/关键尺寸抽检 + 入库装配)。

**检验方法**:逐尺寸给量具(数显卡尺 / 内外径千分尺或塞规)与判据(名义 ± 公差带)。公差档:FDM ±0.2 · 激光孔位 ±0.2 · 来料抽检 ±0.5 mm —— 标称档,非配合链计算。

## 3 · 机检结果(`bash tools/process-cards/check_process_cards.sh`,EXIT=0)

| app | 工艺卡 | 工艺分布 | 缺项登记(全部显式) | 材料-工艺不匹配红项 |
|---|---|---|---|---|
| telehand | 112 | fdm 70 · laser-cut 6 · 来料 36 | 101 | **0** |
| coffee-switch-actuator | 84 | fdm 12 · laser-cut 6 · 来料 66 | 50 | **0** |
| lab-thermal | 5(自制:BOM part_id 口径) | fdm 4 · laser-cut 1(rack 下料) | 0 | **0** |
| laser-engraver | 76 | 来料 76 | 57 | **0** |
| **合计** | **277** | — | **212** | **0** |

门禁逐条:
- **P1 覆盖与完备**:目录条目数 == 卡数(112/84/4/76);每卡 ≥1 工序;关键尺寸为 0 的卡**必须**带「缺:关键尺寸…」显式登记(抓出 1 例静默并修复:heatshrink-kit);每尺寸行必须给检验方法+判据。
- **P2 尺寸可核**:工序 `@key:xxx` 引用与关键尺寸键逐一回查真源目录键 —— 全部存在。
- **P3 材料-工艺匹配**:金属 + FDM ⇒ 红;聚合物 + 金属激光切割 ⇒ 红;非外购材料未声明 ⇒ 红。当前红项 0。**负向测试(P5)**:合成「铝 6061-T6 + FDM」坏卡 ⇒ P3 判红(检测器有效)。
- **P4 索引对账**:index.md 统计行与逐卡实测一致。
- **P6 selfcheck.py**:398/398 全绿。

## 3b · lab-thermal 主键口径(2026-11-30 · M6 补缺口)

- 主键 = **M4 `manufacturing/package.json` 的 BOM part_id**:卡文件名与 part_id 一致(rack / sensor_01_probe..sensor_04_probe);口径错位的 dev_01..dev_04 卡已删除(被测设备是外购整机,免工艺卡)。
- **外购 10 件免工艺卡**,但 package.json 逐件显式登记来料检验方式(`inspection` 字段),index.md 附免卡清单 —— 与 M1 闸门 P4 口径(外购免卡但来料检验必须显式)一致;`process_card` 字段改指卡片路径/免卡说明。
- 自制 5 卡尺寸真源 = 空间成员 `geom_size_*`(尺寸键形态 `attr@member`,如 `geom_size_x@rack_01`);rack 的 max_load_kg 走载荷试验,sensor_bias 走温度校验 —— 非长度量不做卡尺判据。
- 机检 P1 对 lab 的覆盖口径改为「卡集合 == package.json 自制件集合」(不再是 catalog 条目数);M1 闸门 `tools/validate/check_manufacturing.py` P4 四台全绿。

## 4 · 匹配规则与推断的诚实登记

- **混合材料**:目录写「PA-CF + 钢销」= 聚合物本体 + 外购嵌件 ⇒ 主材料取 "+" 前段做匹配(机检 P3 口径),整体写入材料字段,嵌件在风险提示里登记「外购标准件,单独来料检验后压装」。
- **材料推断**:coffee 等目录无 `material` 字段的自制件,从目录 `vendor_model/notes` 文本推断(PA-CF / 6061-T6 …),卡内**显式登记推断来源**,不静默。
- **尺寸缺口的来源**:telehand 自制件的数值尺寸在旧管线生成器(`gen_cad.py` DESIGN)里、目录 `key_specs` 为空 ⇒ 按纪律**登记缺项**(101 条里的主要来源),不假造数字;这是 M3(轨道I,制造信息)的前置缺口,登记待收口。

## 5 · 诚实边界

1. **工艺参数是工程默认值**(层高/壁数/填充/切削余量/底孔径/扭矩均为行业通用推荐档),**不是该设备的实测工艺卡**;要变成实测卡需要出仓轮(真实打印/切割试切)。
2. **公差是标称档**(±0.2 / ±0.5 mm),不是配合链计算;链式公差与功能判据归 M7。
3. **外购件不是制造,是来料检验**:卡 = 验收单(型号核对 + 关键尺寸抽检 + 外观),依赖厂商规格页(来源 URL/访问日期随目录)。
4. **上游依赖是工序级声明**(下料→攻丝→装配;外购到货先于总装),装配树级的先后顺序(哪件先装哪件)归 M5 装配交付。
5. laser-engraver 76 件全外购 ⇒ 其自制工艺卡为 0 是目录真源现状,显式登记,不假造;lab-thermal 的自制件(rack + 4 探针)由 M4 package.json 口径承接(见 §3b),被测设备 dev_01..04 是外购整机免卡。

## 6 · 复核命令

```bash
python3 tools/process-cards/build_process_cards.py   # 重生成(幂等,只写本工具输出目录)
bash tools/process-cards/check_process_cards.sh      # P1–P6 全绿 EXIT=0
python3 tools/validate/check_manufacturing.py        # M1 闸门 P4 全绿(自制缺卡 0)
```
