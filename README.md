# sci-setup-figure-compiler

把实验方法、装置清单、工艺描述或研究计划，编译成一张**每个元素都能指回原句**的科研图稿，
同时交付可编辑源文件与导出件。

## 为什么需要它

现有 Agent 画装置图的失败，几乎都不是"画不出来"，而是"画得像却不对"。这个包针对的是
下面这七类可判分的具体缺陷：

| 失败形态 | 后果 | 这个包怎么处理 |
|---|---|---|
| 部件名称与材料对不上 | 读者按图买错设备 | `parts_grounded`：位号对上但设备名不对也算编造，直接阻断 |
| 管路连接被凭空补齐 | 工艺方案不成立 | 每条连线必须带 `quote`，且原句要能在材料里检索到 |
| 材料流向箭头反向 | 意思完全相反 | `flow_direction_consistent`：前进边指回上游即阻断 |
| 步骤编号与正文错位 | 无法逐条对照 | `step_numbering_continuous` + `step_numbering_matches_text` |
| 图例颜色与图形不一致 | 读者误读编码 | 图例由 spec 反推，填了编码就自动改写成"轮廓=类型，填充=字段" |
| 只有栅格截图 | 评审改一个字都要重画 | SVG（文字为 `<text>`+图层+id）、draw.io（真连接线）、PDF（字体嵌入） |
| 中文变方框 | 交付件不可用 | 按字形覆盖选字体；找不到就如实报 `missing_cjk_font`，不假装正常 |

判断是否做对，只看三件事：能追溯、连接与顺序成立、别人能改一个标注再导出。

## 设计取舍

**先抽取、再画。** `scan_inputs.py` 只写候选（位号、数值、编号步骤、单元名、回流/并行/
废料线索），把"材料到底说了什么"变成可核对的清单。它不做决定，也不补内容。

**图型由材料决定，不由模板决定。** 装置清单→`apparatus`（单元从左到右，部件在框内竖排）；
编号步骤+判断+回流→`workflow`（步骤从上到下，并行同排，回边走右侧走廊）；
阶段+里程碑→`route`（阶段成框，框内写目标/方法/产出）。

**布局是确定性的。** 同一份 spec 两次运行，坐标逐点相同。走廊布线只在列间空隙转弯，
所以管线不会从别的部件身上穿过去；标签按"避开节点、避开单元标题、避开已放标签"打分选位。

**图例不是写出来的，是算出来的。** `derive_legend()` 从实际画出的 kind/type/medium/evidence
和编码通道生成图例行；填了 fill 编码时实体行改成空心并加一行说明，避免"图例说泵是橙色、
图里泵是蓝色"。

**两套渲染后端，一个布局对象。** `svgout` 零依赖（容器没有 matplotlib 也能出图），
`mplout` 负责 PDF/PNG。两者读同一个 `layout`，所以 SVG 与 PDF 不可能画得不一样。

**"可编辑"要被验证，不是被声称。** `verify` 阶段会真的调用 `edit.py`：打开生成的 drawio，
改一个标签，重新导出 SVG，检查新标签出现且旧标签消失。跑不通就算失败。

## 架构

```
scan_inputs.py   材料 → CANDIDATES.json / TASK_PLAN.md / materials.txt
autospec.py      材料 → 首版 spec 草稿（部件/步骤/阶段 + 只保留说得出方向的关系）
render.py        spec（或 --auto 现起草）→ layout → SVG + drawio + PDF + PNG + layout.json
validate.py      32~33 项检查（grounded / semantics / export），阻断与提示分级
finalize.py      合同字段绑定 → result.json / REPORT.md / 三张 CSV / MANIFEST.json
edit.py          spec / drawio / svg 三种再编辑入口 + EDITS.md
traced.py        元素 → 原句，并判断原句是否真在材料里
selftest.py      18 项，含 7 条对抗/退化用例
setuplib/
  parts.py       唯一词表：部件类型、连线语义、介质、证据分级、单元预设、位号规则
  spec.py        归一化、图型推断、编码、图例反推、统计
  layout.py      分层布局（列式/行式/固定坐标）、走廊布线、标签避让、图例与脚注
  svgout.py      19 种符号、箭头/虚线/端点、图例、脚注、语义属性
  mplout.py      PDF/PNG，与 SVG 同布局
  drawio.py      mxGraph，顶点 + 真 connector
  geom.py        文字度量（CJK 1em，拉丁按字宽表）
  fonts.py       按字形覆盖选字体
```

## 覆盖范围与限制

覆盖：装置结构（部件/接口/管路/取样/控制回路/废料出口）、步骤顺序（编号/并行/判断/回流/
终止）、技术路线（阶段/目标/方法/产出/里程碑/依赖）、图例与编码、四类导出、源文件再编辑。

不覆盖：统计分析、拟合、实验方案本身的科学性判断、期刊模板排版。

已知限制：

- 部件超过约 30 个时，单画布会变稀；建议拆面板（本包支持多次渲染后人工拼版）。
- 连线自动布线保证"不穿框、只在走廊转弯"，但不保证最短路径；施工图仍需人工复核。
- draw.io 里顶点坐标保留，连线由 mxGraph 的 orthogonal 路由重画，与 SVG 的折点可能略有差异。
- 扫描版 PDF 无文字层时不 OCR 编造，宁可少画并在报告里说明。
- SVG 原位替换只改文字；若还要求 PDF 像素级一致，请用 `--source spec.json` 重出。

## 可复用资源

- `parts.py` 的词表可直接拿去做别的图（P&ID 符号、线型、介质色）。
- `layout.py` 的分层+走廊布线可复用于任何"实体+连线"的结构图。
- `svgout.py` 的 19 个符号函数（泵/阀/塔/罐/烧瓶/膜/废料/文档/旗标）是独立可调的。
- `validate.py` 的几何检查（穿框、端点贴边、文字溢出）与 `edit.py` 的三种再编辑入口，
  可以单独接到别的绘图流水线上。

## 版本

1.0.0 —— 见 `TEST_RESULTS.md` 的实测记录（含提交后第二轮自查修掉的 5 个缺陷）。

1.0.1 —— 新增 `autospec.py` 与 `render.py --auto`：材料直出草稿，零模型决策；
证据档位不再被 `source` 字典吞掉（`moderate` 保持虚线）；`finalize` 每次都写
`CHANGELOG.md`，`change_record` 不再落空；校验器在缺 `--material` 时回落
`work/materials.txt`；回流边纳入回边判定。

1.0.2 —— `render.py` 落一份诚实的草稿 `result.json`（`status=partial`，只绑已存在的产物）：
合同不再等到最后一步才出现，agent 预算耗尽时仍有可评分产物；`finalize` 覆盖之。

1.0.3 —— 草稿 `result.json` 的定位修正：`case.json` 在 `/input`、`/app/input`、`--auto` 目录
三种位置都能找到（此前容器里 `/input/case.json` 找不到，草稿实际不落地）。

1.1.0 —— 新增 `compile.py`：一条命令跑完扫描→草稿→渲染→校验→合同绑定，三个测试案例
都直接 `complete`。同时修掉「`validate.py` 写 `<out>/work/checks.json`、`finalize.py`
读 `/app/work/checks.json`」导致校验结果被忽略、阻断项被误报为 complete 的路径不一致。
