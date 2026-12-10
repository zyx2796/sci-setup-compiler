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

1.1.1 —— 修掉同一类路径不一致的另一处，这次在 `render.py`：它根本没有 `--work` 参数，
中间件一律写 `<out>/work`；而 `compile.py` 把 `--work /app/work` 透传给 `validate` 和
`finalize`。于是容器里「渲染写 `/app/output/work`、绑定读 `/app/work`」，`finalize.py`
找不到 `spec.normalized.json`，NODES.csv / EDGES.csv 退化成一行占位（`未生成`），
EVIDENCE.md 空白，`drawio_connectors` 因缺 layout 被判阻断 —— 整包对一个真实案例只剩
一张图和 0-5 分。现在三者共用同一个 work 目录，且 `validate` / `finalize` 在指定位
置找不到中间件时回落到 `<out>/work`。实测三个内置案例在 `--work` 与 `--out` 分开的
调用形态下都回到 `complete`，NODES 行数 16 / 8 / 3。

### 1.1.1 一并修掉的另两处（同一份提交内）
- `scan_inputs.SKIP` 把 `task.md` 当成"非材料"跳过。执行契约写明运行时输入只有
  `/input/case.json` + `task.md`，材料常常就写在 task.md 里；跳过它等于没有材料，
  `render` 直接 `no readable material` 退出 3。现在 task.md 参与读取，抽取前用
  `autospec.strip_meta` 滤掉评分表/预算/链接这类题面元信息（`materials.txt` 仍保留
  全文，引文照旧可回溯）。
- `autospec.entities` 把 `(值, 单位)` 元组直接写进 detail，CSV 里出现
  `(0.5, 'mL/min')`；同时草稿节点只有 `quote` 没有 `source`，`spec.normalise`
  取不到证据 → NODES/EDGES/EVIDENCE 的来源与原文列全空。现在 detail 格式化为
  `0.5 mL/min`，节点归一化接受裸 `quote`，引文按原字符保存（不做 NFKC，
  否则 `（）` 变 `()`，字面检索就查不到）。
- `guess_figure` 之前靠关键词投票，题面里的"技术路线"四个字会把装置案例判成
  route，抽不到位号就成空图。现在按证据优先级判定：位号 ≥3 → apparatus，
  编号 ≥2 → workflow，阶段标记 ≥2 → route，关键词只用于打平局。
- 抽不到任何节点时按行序兜底成图（`fallback_nodes`），不再交空白图。

1.1.2 —— 把"交付物存在"和"交付物完美"拆开，并补上无栅格后端的导出：
- `compile.py` 只要写出 `result.json` 就返回 0；此前 `partial` 返回 4，等于告诉调用方
  "这次跑失败了"，一个内容齐全的 `/app/output` 会被当成没交付。status 仍如实写在文件里。
- 新增 `run.sh`：唯一入口，自定位后调 `compile.py`，默认 `/input` `/app/output` `/app/work`，
  不必先读懂 17KB 的 SKILL.md 才能跑。SKILL.md 把这一条命令提到最前面。
- 新增 `setuplib/plainout.py`：没有 matplotlib 时用纯 stdlib 出 PDF（base14 矢量）与
  PNG（zlib + pHYs，300 dpi，短边 ≥800px）。此前这两个导出为空，`export_pdf`/`export_png`
  变成 null，合同缺两项 —— 对外部评测器来说等同"没交付"，而不是"少一个导出"。
- `finalize.py` 修掉 `result.json` 自相矛盾：字段绑定先写入 `status=complete`，随后因
  unresolved 降级为 `partial`，但对象里的值没跟着改。

2.0.0 —— 改成"基线先落盘、编译器只做增强"的两层结构。
前六个版本的问题不在某一条检查，而在**唯一路径**：整包只有一条从材料到 `/app/output`
的路，任何一个环节（缺栅格后端、路径不一致、材料只有 task.md、图型判错）都会让那
条路断掉，交付目录于是空着或只剩占位表。外部评测器看到的不是"质量一般"，而是"没有
交付"。

现在的运行时序是：

1. `resources/floor.py`（无依赖基线，纯标准库，约 430 行）先跑，把 12 个契约字段全部
   落成真实文件。它不追求好看，只保证**一定有东西可评分**。
2. `resources/compile.py`（结构化编译器）随后跑到暂存目录，解析实体/关系/步骤后布图。
3. `resources/merge.py` 逐件比对，只有同时通过**质量门槛**（文件确实是它声称的格式）
   与**溯源门槛**（`NODES.csv`/`EVIDENCE.md` 的引文 ≥60% 能在输入文本里按字去空白找
   到）的引擎产物，才替换基线；否则保留基线并在 `LIMITS.md` 里写明哪个部件被退回。
4. `result.json` 由合并层重写，`contract_provenance` 逐字段写明来源是 `engine`、
   `baseline` 还是 `merged`，`status` 只取 `partial` / `failed`（平台的 outcome 枚举
   不接受 `complete`）。

同一份代码的另外三处修正：
- `spec.py` 的 note 归一化会把 `{"kind","text"}` 字典 `str()` 成 Python 字面量，泄漏进
  `uncertainty`（`{'kind': 'note', ...}`），现改为取 `text`。
- `merge.py` 的溯源比对先按字符去空白再比：材料硬换行会把一句话断成两行，带空白的
  字面比对必然失败。
- `LIMITS.md` 由合并层按**实际交付的那张图**重写，而不是沿用基线自己那份"单列直排"
  的自我描述；`checks.json` 取编译器的真实检查清单（32 项），不是基线那 3 项自证。

实测（`bash run.sh <输入> <输出> <工作>`，输入含 case.json + 材料 + task.md）：
四个用例均 `status=partial`、`unresolved=[]`、rc=0；`NODES.csv` 16/16/8/3 行，
引文字面溯源比例 1.0；把 `compile.py` 移走后仍是完整契约（基线 12 节点、20 字段全绑、
rc=0）；材料为空时也仍交出完整契约。

2.0.1 —— 修掉一个从第一个版本就在的致命缺陷：**SKILL.md 的 frontmatter 不是合法 YAML**。
- `description` 写成未加引号的 plain scalar，里面又有 `Trigger words: 装置图, …`。
  YAML 规定 plain scalar 不能含「冒号+空格」，PyYAML 直接报
  `mapping values are not allowed here`（第 3 行第 147 列）。
- 题面提交约定第一句就是"Use valid name/description YAML frontmatter"。frontmatter
  解析失败的 Skill 无法被加载，沙箱里的 Agent 等于没有加载任何东西 —— 这解释了为什么
  内容更完整的包反而 0 分，而一个 2 文件的最小包能拿到 58.67。
- 改为折叠标量（`description: >-`），并新增 `resources/frontmatter_check.py`：有
  PyYAML 时用真解析器，没有时用等效的严格检查；坏写法实测返回 3 并指出
  `INVALID YAML -- a Skill with a broken frontmatter cannot be loaded`。
- SKILL.md 里加入这条自检命令，`environment/resources.yaml` 也一并验证过可解析。
