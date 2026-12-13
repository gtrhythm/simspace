# 目录字段的**按类批量补录**工作流（2026-12-01）

> **为什么**：就绪度与下单前审计报出的缺口，多是**同类件共享同一组答案**
> （"全部电子模块的材料=PCB+元件" · "全部外购光学件的单价区间" · "这一类的交期"）。
> 逐件填 = 几百次重复劳动 ⇒ 改成**填一次 defaults，整类生效**。

## 1 · 三步

```bash
# ① 生成/刷新模板(按类归组;每个类一个文件)
python3 tools/package/batch_fill.py --app <app>

# ② 人工填写模板里的 defaults(字段空字符串 = 不改)
#    apps/<app>/catalog/fills/<类>.json
#    {"fields": [...], "defaults": {"material": "", "unit_price_cny": "", "lead_time_days": "", ...},
#     "items": ["part1", "part2", ...], "items_override": {}}

# ③ 写回目录条目(逐件例外用 items_override)
python3 tools/package/batch_fill.py --app <app> --apply
```

## 2 · 可填字段

| 字段 | 含义 | 谁用 |
|---|---|---|
| `material` | 材料牌号 | 就绪度② |
| `material_basis` | ��料依据(规格页/推断说明) | 出处可追溯 |
| `vendor_model` | 厂商型号 | 外购件下单 |
| `unit_price_cny` | 单价(元) | 报价 |
| `lead_time_days` | 交期(天) | 排产关键路径 |
| `alt_source` | 备选来源 | 断供风险 |
| `source_url` | 规格页链接 | 出处 |
| `gauge` | 检验量具 | 检验工位采购 |
| `print_time_h` | 打印工时(h) | 制造周期 |

## 3 · 纪律

- **模板只提供"往哪填"，不代填**：默认值必须由人填并负责（我们不编价格/交期/来源）；
- `--apply` 只写**非空**字段 ⇒ 不会用空值覆盖已有数据；
- 写回后跑 `python3 tools/package/order_readiness.py` 与 `python3 tools/package/preorder_audit.py` 看缺口变化；
- 就绪度**基线不许回退**（`readiness_baseline.json`）⇒ 补录只会让基线更严。

## 4 · 实测效果（laser 端到端验证）

填一条模板（`misc/linear-motion`，12 件）⇒ `--apply` ⇒ **外购件有交期 0/76 → 12/76**、有备选来源 0/76 → 12/76 ⇒ 审计立即可见（验证后已清空测试值，不留在真源）。
