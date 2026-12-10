---
name: sci-setup-figure-compiler
description: >-
  把实验方法、装置清单、工艺描述或研究计划编译成可编辑的科研图稿（实验装置图、
  步骤流程图、技术路线图），并交付 SVG / draw.io / PDF / PNG 与逐元素溯源。
  用于绘制实验装置、画流程图、画技术路线图、改已有图稿后重新导出。
  触发词：装置图、实验装置、流程图、步骤图、技术路线图、工艺流程图、
  apparatus diagram、workflow diagram、process flow、technical route、roadmap、
  setup figure、改图重导出。
---

## 第一条命令（照这个跑，不要先读完全文）

```bash
bash /skills/weekly-skill/run.sh
```

若技能没装在 `/skills/weekly-skill`，先定位再跑（唯一例外）：

```bash
D="$(dirname "$(find /skills /app -maxdepth 6 -name run.sh 2>/dev/null | head -1)")"
bash "$D/run.sh"
```

默认参数就是 `/input`、`/app/output`、`/app/work`，不用传；也可显式给 `bash run.sh <输入> <输出> <工作>`。

**退出码 0 = `/app/output/result.json` 已在磁盘上，且题面要求的契约字段全部有值。**
这条保证不依赖运气：`run.sh` 先跑无依赖的基线层（`resources/floor.py`），它一定跑得完、
一定把每个契约字段落到文件；再跑结构化编译器层（`resources/compile.py`）到暂存目录，
**只有通过质量与溯源门槛的条目才会替换基线**。任何一层失败都不会把已落盘的交付物带走。

`result.json` 里的 `status` 只有两个诚实取值：
- `partial`：交付完整，但带未解决项（`uncertainty` 与 `LIMITS.md` 会写清哪些关系仍未说明）；
- `failed`：阻断性检查未过（此时 `qa_report.blocked > 0`，具体条目可查）。

`status` 不会写 `complete`：平台的结果状态枚举接受 `success/partial/failed/stuck`，
`complete` 不在其中。交付完整性与是否有保留意见是两件事，前者看文件，后者看 `status`。

跑完先看这三样，能对上就结束，不必再读后面的章节：

```bash
python3 -c "import json;d=json.load(open('/app/output/result.json'));print(d['status'],d['summary'])"
head -3 /app/output/NODES.csv
grep -c '|' /app/output/EVIDENCE.md
```

提交前先跑这一条，它会用真正的 YAML 解析器（有 PyYAML 时）或等效的严格检查
校验 frontmatter。`description` 里写 `Trigger words: ...` 这种未加引号的
「冒号+空格」会让整块 frontmatter 解析失败，而**解析失败的 Skill 根本无法被加载**：

```bash
python3 /skills/weekly-skill/resources/frontmatter_check.py /skills/weekly-skill/SKILL.md
```

要看每个字段最终由哪一层提供：`result.json` 的 `contract_provenance` 逐条写明
（`engine` = 结构化编译器，`baseline` = 无依赖基线）。

# 实验装置图 / 流程步骤图 / 技术路线图 编译器

这个 Skill 把一段实验方法或工艺描述变成一张**能被逐条质疑**的图：每个部件、每条管路、
每个步骤编号、每个数值都必须指回材料里的一句话；图例由图形本身反推；同时交付可编辑
源文件与导出件，并支持「打开源文件改一个标签再导出」。

判分口径不是"画得漂亮"，而是三件事：

1. 图上每个实体能追溯到输入材料；
2. 实体之间的连接与先后顺序成立；
3. 别人能打开源文件改一个标注并重新导出。

## 什么时候用

- 材料里有**装置清单、装配说明、管路连接、接口** → 做 `apparatus`（装置图）
- 材料里有**操作步骤、编号、判断分支、循环回流** → 做 `workflow`（步骤流程图）
- 材料里有**阶段、里程碑、目标/方法/产出、阶段依赖** → 做 `route`（技术路线图）
- 已经有一张 **draw.io / SVG 源文件**，只想改标注再导出 → 用 `edit.py`

不适用：统计分析、拟合曲线、论文排版（这些是相邻课题）。

## 路径约定

```bash
SKILL_DIR="/skills/weekly-skill"
[ -f "$SKILL_DIR/resources/render.py" ] || SKILL_DIR="$(
  cd "$(dirname "$(find /skills /app -maxdepth 5 -name render.py 2>/dev/null | head -1)")/.." && pwd)"
```

输入在 `/input`（`case.json`、`task.md`、材料 md/txt/pdf/csv），工作目录 `/app/work`，
交付在 `/app/output`。

## 一条命令（推荐）

```bash
python3 "$SKILL_DIR/resources/compile.py" --input /input --out /app/output --work /app/work
```

扫描 → 不需要你写 spec（材料直出草稿）→ 渲染 SVG/drawio/PDF/PNG → 校验 → 合同绑定，
输出 `result.json`、`NODES/EDGES/STEPS.csv`、`EVIDENCE.md`、`REPORT.md`、`CHANGELOG.md`。
退出码 0 = `complete`，4 = `partial`（原因在 `result.json.status_reason`），3 = 画不出来。

**能只跑这一条就跑这一条**：它每一步都做完了，剩下的时间是拿去核对图面，而不是补流程。
需要逐项控制（改 spec、逐条看阻断项）时再用下面的四条命令。

## 四条命令（逐项控制）

```bash
python3 "$SKILL_DIR/resources/scan_inputs.py" --input /input --work /app/work
# 看 work/TASK_PLAN.md 与 work/CANDIDATES.json，再写 work/spec.json（本文件第 3 节）

python3 "$SKILL_DIR/resources/render.py" --spec /app/work/spec.json --out /app/output \
        --formats svg,drawio,pdf,png --dpi 400

python3 "$SKILL_DIR/resources/validate.py" --out /app/output \
        --material /app/work/materials.txt --case /input/case.json

python3 "$SKILL_DIR/resources/finalize.py" --case /input/case.json \
        --output /app/output --work /app/work
```

`render.py` 会顺手在 `/app/output/result.json` 落一份**草稿**（`status=partial`，只绑已经
存在的产物）。这样即使中途没时间收尾，交付目录里也有带 `case_id` 与合同字段的产物；
`finalize.py` 随后会用真实校验结果覆盖它。

`validate.py` 返回 2 表示有阻断项：先读 `/app/output/work/checks.json` 里那条 `detail`，
改 spec 再重跑，不要绕过。`finalize.py` 之后可再跑一次 `validate.py`（此时 `result.json`
已存在，`result_json_present` 会变绿）。

**没时间写 spec 时**：`--auto` 直接由材料生成首版图稿，把「部件识别 + 编号步骤」这类机械
活包掉，你只需要核对与修正：

```bash
python3 "$SKILL_DIR/resources/autospec.py" --input /input --out /app/work/spec.json
# 或一步到位：不给 --spec，让 render 自己起草（草稿同时留在 work/spec.json）
python3 "$SKILL_DIR/resources/render.py" --auto /input --out /app/output \
        --formats svg,drawio,pdf,png --dpi 400
```

`autospec` 的取舍是**宁缺勿造**：它只画材料里点名且说得出连接的部件，关系一律标
`evidence: moderate`（图例显示为「材料支持」的虚线）；材料点到却没说明怎么接的部件，
会写进 `notes` 与 `result.json.uncertainty`，**不会补一条看着像的线**。所以拿到草稿后
必做两件事：一是把 `moderate` 改成 `strong` 的地方要有原句支撑，二是补上它列为
「未说明连接」的那几条。

反查某个元素出自哪句话：

```bash
python3 "$SKILL_DIR/resources/traced.py" --out /app/output --element node:R201
python3 "$SKILL_DIR/resources/traced.py" --out /app/output --element edge:S301->W401
```

## 1. 先扫描，不要先画

`scan_inputs.py` 只做抽取，不做决定：设备位号（`P-101` 这种）、带单位的数值、材料里的
编号步骤、单元名（进料/反应/分离/分析/废料…）、以及"回流""同时""废液""接口"这些
必须表达的线索，都会写进 `work/CANDIDATES.json` 与 `work/TASK_PLAN.md`。材料读不出正文
（例如扫描版 PDF 且无文字层）会记在 `unreadable` 里，**不要凭文件名的想象补内容**。

## 2. 选图型

| 图型 | 版式 | 关键检查 |
|---|---|---|
| `apparatus` | 单元从左到右（物料流向），单元框内竖排部件 | 同类部件必须有编号区分；跨膜/接口端点对齐；回流绕行 |
| `workflow` | 步骤从上到下，并行支路同排 | 编号连续且与正文顺序一致；回边必须指回更早的步骤 |
| `route` | 阶段从左到右成框，框内写目标/方法/产出 | 阶段三要素齐全；里程碑独立成节点 |

## 3. 写 spec.json

最小骨架（只有 `nodes` 是必需的）：

```json
{
  "figure_type": "apparatus",
  "title": "固定床反应器实验装置",
  "subtitle": "物料自左向右；虚线为信号与取样",
  "zones": [{"id": "feed", "label": "进料单元", "order": 10},
            {"id": "reaction", "label": "反应单元", "order": 20}],
  "nodes": [
    {"id": "P101", "label": "P-101 蠕动泵", "kind": "pump", "zone": "feed",
     "detail": "0.5 mL/min",
     "source": {"quote": "两台蠕动泵 P-101、P-102", "locator": "3.2 段 2"}}
  ],
  "links": [
    {"from": "P101", "to": "M101", "type": "feed", "medium": "liquid",
     "label": "0.5 mL/min", "evidence": "strong",
     "source": {"quote": "分别输送去离子水（0.5 mL/min）", "locator": "3.2 段 2"}}
  ],
  "notes": ["所有管路为 1/8 英寸不锈钢管（3.2 段末）"]
}
```

### 节点字段

| 字段 | 说明 |
|---|---|
| `id` | 稳定标识，会成为 SVG 的 `node-<id>` 与 draw.io 顶点 id |
| `label` | 图中文字。硬件类建议 `位号 + 名称`（`P-101 蠕动泵`），位号用于同类区分 |
| `kind` | 见下表；决定图形符号与颜色槽 |
| `zone` | 所属单元/阶段；`apparatus`/`route` 会据此画框并定左右顺序 |
| `order` | 步骤序号（`workflow` 必填），左上角编号徽标由它生成 |
| `detail` | 第二行小字（参数/规格）。一旦写了数值，就必须能在材料里找到 |
| `source.quote` / `source.locator` | 原文片段与位置；这是溯源检查的依据 |
| `branch` | 并行组名；同组同排 |

`kind` 取值（共 20 余种，常用如下）：

- 硬件：`pump` `reactor` `vessel` `tank` `flask` `column` `valve` `sensor` `instrument`
  `analyzer` `controller` `heater` `cooler` `mixer` `membrane` `filter` `gas_cylinder`
  `syringe` `sample` `reagent` `waste` `vent`
- 流程：`step` `decision` `terminal` `start` `end` `input` `output` `checkpoint` `parallel`
- 路线：`stage` `goal` `deliverable` `milestone`
- 通用：`component` `note` `data` `entity`

### 连线字段

| 字段 | 说明 |
|---|---|
| `from` / `to` | 端点 id；不存在会被丢弃并计数（`dropped_links`） |
| `type` | 见下表，决定箭头与线型 |
| `medium` | `liquid` `gas` `solid` `slurry` `energy` `signal` `data` `material`，决定颜色 |
| `label` | 线旁标注（流量、压降、条件）。会做防重叠摆放 |
| `evidence` | `strong` 实线 / `moderate` 虚线 / `weak`、`putative`、`unknown` 点线 |
| `direction` | 可选，写 `forward`/`back` 时用于自检 |

`type` 取值：`pipe` `tube` `fastening` `flow` `feed` `withdraw` `reflux` `waste_out`
`vent_out` `signal` `control` `energy` `data_link` `sampling` `sequence` `parallel`
`loop` `yes` `no` `terminate` `next_stage` `dependency` `contributes` `association`
`indirect` `containment` `callout` `unknown`。

关键约定：

- **管路也要方向**：`pipe`/`feed`/`flow` 都带箭头。装配关系用 `fastening`（无箭头）。
- **信号/控制用虚线**：`signal`/`control` 默认 dashed；不要用实线画信号。
- **回边必须真的回**：`loop`/`reflux` 的 `to` 必须是更早的步骤或上游单元，否则阻断。
- **不确定就降级**：材料说"可能/推测/未说明"的连接，`evidence` 填 `weak`/`unknown`。

## 4. 数据编码（可选）

```json
"encoding": {"fill": {"field": "温度", "unit": "°C", "values": {"R201": 350}},
             "width": {"field": "流量", "unit": "mL/min"}}
```

填了 `fill` 时，图例会**自动**改成"轮廓=类型，填充=该字段（min–max）"，不会留下
"橙色=泵"这种与图面矛盾的说明。`width` 作用在连线上（管径/流量）。

## 三条硬规则（违反即阻断）

1. **不许凭空造部件**：`label` 里的每个名词都要在材料里出现（或该元素的 `quote` 能在
   材料里检索到）。位号对但设备名不对（材料写"预热器"，图上写"微波消解仪"）算编造。
2. **方向必须与材料一致**：前进边不能指回更早的步骤；回边不能指向更晚的步骤；
   物料不能逆着单元顺序走。
3. **图例必须覆盖图面语言**：画了哪些实体类型、哪些连线语义、哪些介质、哪些证据线型，
   图例就要有对应行。图例由 spec 反推，不要手写。

## 检查项与修法

阻断项（`checks.json` 里 `level=block`）：

| 检查 | 含义 | 修法 |
|---|---|---|
| `parts_grounded` | 有部件在材料里找不到、也没有可核对的原文 | 删掉或补原文；改名成材料里的说法 |
| `values_grounded` | 图上的数值在材料里没有 | 删数值或改成材料原文的数值 |
| `links_traceable` | 连线的 `quote` 在材料里查不到 | 换成真实句子；不要写 `（1）…（2）` 这种占位 |
| `flow_direction_consistent` | 方向与步骤/单元顺序矛盾 | 改 `from/to`，或把类型改成 `loop` |
| `step_numbering_continuous` | 编号有跳号或重复 | 重新编号 1..n |
| `stage_complete` | 阶段缺目标/方法/产出 | 补齐三项 |
| `interface_attached` | 端点没落在目标框边界上 | 通常是 `via` 里给了坏坐标，删掉 |
| `no_edge_through_node` | 连线穿过别的部件 | 改 `via` 或调整 `order`，让布线有走廊 |
| `legend_covers_*` | 图例缺语言 | 补齐 `kind`/`type`/`medium`；不要删图例行 |
| `text_inside_box` | 标签比框宽 | 缩短 `label`、或加 `"width": 200` |
| `svg_text_editable` / `svg_ids_complete` | 文字被转曲 / 缺 id | 不要用位图替代；重跑 render |
| `content_in_canvas` | 图元超出画布 | 减少元素、拆面板、或调 `style.margin` |
| `pdf_fonts_embedded` | PDF 没嵌字体 | 装 fontTools + 有 CJK 字体；或 `DIAG_FONT` 指定 |
| `png_resolution` | <300 dpi | `--dpi 400` |
| `drawio_connectors` | draw.io 里不是真连接线 | 重跑 render（不要手改 XML） |
| `edit_roundtrip` | 改标签后导出失败 | 检查 `edit.py` 是否可写输出目录 |
| `contract_fields` | 合同字段没落实 | 见下节；确实没有就让它留在 `unresolved` |

提示项（`level=hint`，不阻断，但会写进 `result.json.uncertainty`）：`labels_partial_match`、
`links_have_quote`、`waste_outlet_present`、`parallel_declared`、`control_loop_closed`、
`milestones_present`、`legend_covers_media`、`step_numbering_matches_text`。

## 合同字段绑定

`finalize.py` 按字段名做**最长关键词**匹配，不写死字段表。常见对应：

| 合同字段可能写法 | 实际产物 |
|---|---|
| `figure` / `diagram` / `figure_image` | `figure.svg` |
| `editable_source` / `svg` / `vector_source` | `figure.svg` |
| `drawio_source` / `mxgraph` | `figure.drawio` |
| `export_pdf` / `print_export` | `figure.pdf` |
| `export_png` / `preview` / `thumbnail` | `figure.png` |
| `node_table` / `part_table` / `components` | `NODES.csv` |
| `relation_table` / `edge_table` / `pipe_table` | `EDGES.csv` |
| `step_table` / `steps` | `STEPS.csv`（路线图回落 `STAGES.csv`） |
| `evidence_map` / `provenance` / `traceability` | `EVIDENCE.md` |
| `qa_report` / `checks` / `export_checks` | `work/checks.json` 摘要 |
| `change_record` / `edits` / `revision` | `CHANGELOG.md`（有编辑则并上 `EDITS.md` 的前后对照） |
| `uncertainty` / `limitation` | 提示项 + 方法学限制 |

字段没有任何产物可绑时**保持 `null` 并进 `unresolved_contract_fields`**，`status` 降为
`partial`——不要为了凑字段把别的文件路径塞进去。

## 改图：打开已有源文件改一个标注

```bash
# draw.io 源文件：顶点坐标原样保留，只换标签并重导出
python3 "$SKILL_DIR/resources/edit.py" --source /app/output/figure.drawio \
        --set 'node:P101=P-101 进料泵' --out /app/output/edit --stem figure --formats svg,pdf,png

# SVG 源文件：原位替换 <text>，其余字节不动
python3 "$SKILL_DIR/resources/edit.py" --source /app/output/figure.svg \
        --set 'node:W401=W-401 排空' --out /app/output/edit

# 列出可改的元素
python3 "$SKILL_DIR/resources/edit.py" --source /app/output/figure.drawio --list
```

三种模式的区别写在 `EDITS.md` 里：spec 模式会重排，drawio 模式保留顶点坐标，
svg 模式只改文字。**不要**用"重新画一张"冒充"改原图"。

## 兜底与降级

| 情况 | 行为 |
|---|---|
| 没有 matplotlib | 只出 SVG + drawio，`status=partial`，`result.json.degraded` 写明 |
| 没有覆盖中文的字体 | 照常出图，`font.status=missing_cjk_font` 并写进 `uncertainty` |
| 材料是扫描 PDF 无文字层 | `scan_inputs.unreadable` 记录；不编造内容，报告里写明哪部分没画 |
| spec 为空 | `render.py` 返回 3，`status=unable`，输出说明而不是空白图 |
| 来不及写 spec | `render.py --auto /input` 出草稿，`partial` 也好过空手交卷 |
| 材料里点名但没说明连接 | 不补线，写进 `notes` 与 `uncertainty`，图上留白 |
| 字段超 50 或总量超 2MB | 先删 `examples/` 大图与本文件里的冗余，不要删 `resources/` |

## 自检

```bash
python3 "$SKILL_DIR/resources/selftest.py"        # 17 项，含 6 条对抗用例
```

自检会真的跑命令行：把一个不存在的部件写进图里要求被阻断、把回边指向前方要求被阻断、
把编号跳号要求被阻断、把标签写得比框宽要求被阻断、在没有 matplotlib 时要求仍然出图。

## 资源

```
SKILL.md                     本文件：调用契约与判据
README.md                    为什么这样设计、架构、限制
TEST_RESULTS.md              一次真实运行的自检输出与修掉的缺陷
examples/minimal_example.md  最小输入 + spec + 示意输出
environment/resources.yaml   文件清单、依赖、配额
resources/scan_inputs.py     材料扫描 → 候选实体/步骤/线索
resources/autospec.py        材料 → 首版 spec 草稿（零模型决策，宁缺勿造）
resources/render.py          spec → SVG / draw.io / PDF / PNG + 布局 sidecar
resources/validate.py        32~33 项检查，分组 grounded / semantics / export
resources/finalize.py        合同绑定 → result.json / REPORT.md / 三张 CSV
resources/edit.py            源文件再编辑（spec / drawio / svg 三种）
resources/traced.py          元素 → 原句反查
resources/compile.py         一条命令跑完扫描→渲染→校验→合同绑定
resources/selftest.py        18 项自检
resources/setuplib/          领域词表、规格归一、布局、双后端渲染、drawio
```
