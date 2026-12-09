# 最小示例（示例，不是正式案例结果）

## 输入

`/input/material.md`：

```
反应在固定床反应器 R-201 中进行，由管式炉 H-201 加热至 350 °C。
进料由蠕动泵 P-101 以 0.5 mL/min 送入反应器。
反应器出口气体经冷凝器 E-301 冷却后进入分离器 S-301，气相经尾气出口 W-401 排出。
```

`/input/case.json`：

```json
{"case_id": "demo-01",
 "output_contract": {"figure": "string", "editable_source": "string",
                     "node_table": "string", "evidence_map": "string", "status": "string"}}
```

## spec

```json
{
  "figure_type": "apparatus",
  "title": "微型固定床反应装置",
  "zones": [{"id": "feed", "label": "进料单元", "order": 10},
            {"id": "reaction", "label": "反应单元", "order": 20},
            {"id": "separation", "label": "分离单元", "order": 30},
            {"id": "waste", "label": "尾气出口", "order": 40}],
  "nodes": [
    {"id": "P101", "label": "P-101 蠕动泵", "kind": "pump", "zone": "feed", "detail": "0.5 mL/min",
     "source": {"quote": "进料由蠕动泵 P-101 以 0.5 mL/min 送入反应器", "locator": "材料 1 段"}},
    {"id": "R201", "label": "R-201 固定床反应器", "kind": "reactor", "zone": "reaction",
     "source": {"quote": "反应在固定床反应器 R-201 中进行", "locator": "材料 1 段"}},
    {"id": "H201", "label": "H-201 管式炉", "kind": "heater", "zone": "reaction", "detail": "350 °C",
     "source": {"quote": "由管式炉 H-201 加热至 350 °C", "locator": "材料 1 段"}},
    {"id": "E301", "label": "E-301 冷凝器", "kind": "cooler", "zone": "separation",
     "source": {"quote": "经冷凝器 E-301 冷却", "locator": "材料 3 段"}},
    {"id": "S301", "label": "S-301 分离器", "kind": "vessel", "zone": "separation",
     "source": {"quote": "进入分离器 S-301", "locator": "材料 3 段"}},
    {"id": "W401", "label": "W-401 尾气出口", "kind": "vent", "zone": "waste",
     "source": {"quote": "气相经尾气出口 W-401 排出", "locator": "材料 3 段"}}
  ],
  "links": [
    {"from": "P101", "to": "R201", "type": "feed", "medium": "liquid", "label": "0.5 mL/min",
     "source": {"quote": "以 0.5 mL/min 送入反应器", "locator": "材料 1 段"}},
    {"from": "H201", "to": "R201", "type": "energy", "medium": "energy", "label": "350 °C",
     "source": {"quote": "加热至 350 °C", "locator": "材料 1 段"}},
    {"from": "R201", "to": "E301", "type": "pipe", "medium": "gas",
     "source": {"quote": "出口气体经冷凝器 E-301 冷却", "locator": "材料 3 段"}},
    {"from": "E301", "to": "S301", "type": "pipe", "medium": "material",
     "source": {"quote": "冷却后进入分离器 S-301", "locator": "材料 3 段"}},
    {"from": "S301", "to": "W401", "type": "vent_out", "medium": "gas", "label": "气相",
     "source": {"quote": "气相经尾气出口 W-401 排出", "locator": "材料 3 段"}}
  ]
}
```

## 调用

```bash
python3 resources/scan_inputs.py --input /input --work /app/work
python3 resources/render.py --spec /app/work/spec.json --out /app/output --dpi 400
python3 resources/validate.py --out /app/output --material /app/work/materials.txt --case /input/case.json
python3 resources/finalize.py --case /input/case.json --output /app/output --work /app/work
```

## 示意输出（示例）

```
{"status": "ok", "formats": ["drawio", "pdf", "png", "svg"],
 "layout": {"canvas_w": 612.0, "canvas_h": 414.0, "nodes": 6, "edges": 5, "zones": 4}}
{"total": 32, "passed": 32, "blocked": 0, "status": "ok"}
{"status": "complete", "reason": "全部阻断性检查通过，源文件与导出件均已生成", "unresolved": []}
```

产物：`figure.svg`（6 个 `node-*` 分组、5 条 `data-relation` 连线）、`figure.drawio`
（6 顶点 5 真连接线）、`figure.pdf`、`figure.png`、`NODES.csv`、`EDGES.csv`、`EVIDENCE.md`、
`REPORT.md`、`result.json`。

改一个标签：

```bash
python3 resources/edit.py --source /app/output/figure.drawio \
        --set 'node:P101=P-101 进料计量泵' --out /app/output/edit --stem figure
```

示意输出：`{"status": "ok", "mode": "drawio", "written": ["pdf", "png", "svg"], "missing": []}`，
并写出 `EDITS.md` 记录 `P-101 蠕动泵 → P-101 进料计量泵`。
