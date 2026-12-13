# 零件目录 —— 咖啡机开关执行器

> **一句话**:这里放**真实存在、买得到**的零件:型号 · 规格 · 价格 · 出处 · **不确定度**。
> 设计文档里的每个数字,都应该能在目录里找到出处;找不到的,标 `source_checked: false`。

## 目录

| 文件 | 里面是什么 | 条数 |
|---|---|---|
| [`parts-motors.json`](./parts-motors.json) | 电机与执行器(N20 直流减速 / 步进 / 舵机 / 空心杯 / 直线执行器 / BLDC…) | 见文件 |
| [`parts-mechanics.json`](./parts-mechanics.json) | 机械件(传动 / 接合 / 导向 / 紧固 / 胶垫 / 材料 / 拉索 / 磁件) | 62 条 / 14 类 |
| [`parts-electronics.json`](./parts-electronics.json) | 电气(BLE 模块 / 驱动芯片 / 降压 / 电流检测 / 限位 / 连接器 / 电源) | 见文件 |

## 字段口径

| 字段 | 含义 |
|---|---|
| `id` | 稳定短 id(算式与变体里引用它) |
| `name` | 中文品名 |
| `category` | 分类 id |
| `vendor_model` | **厂商 + 型号**(真实型号优先;没有单一厂商的写"通用件/行业标准") |
| `key_specs` | 关键规格,键名带单位后缀(`_mm` / `_n` / `_nm` / `_cny` / `_pct` / `_a` / `_v`) |
| `unit_price_cny` | 单件含税市场均价(2026-11 行情推算)**不是厂商报价**;标称件按公开零售价折算人民币 |
| `source_url` | 出处链接(厂商页 / 数据手册 / 商城) |
| `source_checked` | **是否真的打开核实过**(有些站点被 Cloudflare 拦截 ⇒ 记 `false` 并写明原因) |
| `uncertainty` | 不确定度与它对设计的影响 |
| `notes` | 备注(替代型号、装配注意、坑) |

## 三条使用纪律

1. **标称 vs 推算要分开**:目录里的 `key_specs` 是**标称**;由它们推出来的设计值(出力、行程、力)
   写在 [`../docs/force-and-tolerance-budget.md`](../docs/force-and-tolerance-budget.md) 里,标【推算】并给算式。
2. **`source_checked: false` 的条目不要直接当采购依据** —— 先在商城核对当日报价与现货。
3. **本目录不决定选型**:选型看 [`../docs/decision-table.md`](../docs/decision-table.md);
   目录只回答"这个零件长什么样、多少钱、去哪买"。

## 与模型的关系

目录里的零件 ⇒ 变成 [`../space/cs-actuator.json`](../space/cs-actuator.json) 里的**属性**
(装配与选型)⇒ 再由 [`../variants/`](../variants/) 的覆盖组合成**方案**
⇒ 由 [`../tools/budget.py`](../tools/budget.py) 算成**判据结论**。
**参数只有这一份来源**,改零件就是改属性。
