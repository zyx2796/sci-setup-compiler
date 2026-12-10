# 实测记录

运行环境：Windows 11 / Python 3.13 / matplotlib 3.11.2 / 无网络依赖。
全部数字由真实命令行跑出，可按下文命令复现。

## 1. 自检 `selftest.py`：17/17

| # | 用例 | 结果 |
|---|---|---|
| 1 | apparatus 端到端：渲染并通过校验 | PASS（status=ok_with_hints，blocked=0） |
| 2 | 合同字段全部绑定 | PASS（status=complete，unresolved=[]） |
| 3 | draw.io 每条连线都是真 connector | PASS（10 connectors / 10 links） |
| 4 | drawio 改名后重导出 | PASS（新标签出现，旧标签消失） |
| 5 | SVG 原位替换只改文字 | PASS（字节差 −2） |
| 6 | 元素反查命中材料原句 | PASS（quote_found=true） |
| 7 | **对抗**：凭空造部件 | PASS（`parts_grounded` 阻断） |
| 8 | **对抗**：数值不在材料里 | PASS（`values_grounded` 阻断） |
| 9 | workflow 编号 + 回边 | PASS（status=ok_with_hints） |
| 10 | **对抗**：回边指向前方 | PASS（`flow_direction_consistent` 阻断） |
| 11 | **对抗**：编号跳号 | PASS（`step_numbering_continuous` 阻断） |
| 12 | **对抗**：阶段缺产出 | PASS（`stage_complete` 阻断） |
| 13 | **对抗**：标签比框宽 | PASS（`text_inside_box` 阻断） |
| 14 | 无 matplotlib 时降级 | PASS（SVG + drawio 仍产出） |
| 15 | 合同含未知字段 | PASS（status=partial，字段进 unresolved） |
| 16 | 图例覆盖实体与连线语义 | PASS |
| 17 | **对抗**：空 spec | PASS（rc=3，无 traceback） |

复现：`python resources/selftest.py`（约 40 秒，含 3 次 PNG 渲染）。

## 2. 三类图端到端

| 案例 | 图型 | 规模 | 检查 | 结果 | 交付物 |
|---|---|---|---|---|---|
| 固定床反应器装置（含回流/取样/控制回路） | apparatus | 16 部件 / 18 连线 / 6 单元 | 32 项 | **32 通过、0 阻断** | svg 26,646 B；drawio 15,071 B；pdf 57,347 B；png 817,109 B |
| 催化剂制备流程（含 pH 判断与回流） | workflow | 10 节点 / 10 连线 | 33 项 | **33 通过、0 阻断** | svg 14,311 B；drawio 7,809 B；pdf 51,794 B；png 455,646 B |
| 三阶段技术路线（含里程碑与依赖） | route | 8 节点 / 8 连线 / 3 阶段 | 33 项 | **33 通过、0 阻断** | svg 11,161 B；drawio 7,692 B；pdf 41,477 B；png 378,550 B |

三例均为 `status=complete`、`unresolved_contract_fields=[]`、`degraded=[]`。

关键数值（可复核）：

- draw.io：三例连接线数分别 18 / 10 / 8，与 spec 连线数一致，且 100% 带 `source`+`target`。
- PDF：每例都含 3 个字体流（`/FontFile2`），说明 TrueType 子集已嵌入。
- PNG：默认 400 dpi；装置图 6407×3408 px。
- SVG：`<text>` 数分别为 65 / 33 / 30，均 ≥ 节点数，文字未转曲。

## 3. 开发中修掉的真实缺陷

全部由看渲染结果发现，不是想出来的：

1. **泵/阀标签压在符号上**：圆与蝶形阀画在整框里，文字居中即与图元重叠。改为
   "符号在左、标签在右"（`LABEL_RIGHT_KINDS`），宽度按"符号宽 + 文字宽"计算。
2. **管线从部件身上穿过**：同列三个部件时，竖线从列中心走会穿过中间那个。改为只在
   列间走廊转弯，并对每段做穿框测试（`_blocked`），必要时换走廊或绕到下方。
3. **跳过单元的长连线穿框**：跨两列以上的前进边，水平段会横穿中间列的部件。改为
   先出侧边、再在走廊下行、再横穿到目标行，逐段测试后才采用。
4. **纵向流程图被"转置"成 303×1855 pt 的纸条**：转置会把宽节点变成窄而高的行。
   改为独立的行式布局（每步一行、并行同排），画布按内容定宽。
5. **图例宽度按转置前的画布算**：图例挤成一列、整幅图 25 英寸高。改为先定画布再排图例。
6. **技术路线图没画阶段的三要素**：`goal/method/output` 存了却没渲染，等于丢信息。
   阶段框加 58 pt 表头，框内换行输出"目标/方法/产出"。
7. **图例注释互相压住**：两条注释按列宽排版，长句溢出到相邻列。改为注释独占整行。
8. **回流线压在图上**：画布下边界只算节点，没算绕到下方的回边，导致回流线穿过图例。
   下边界改为"节点 ∪ 连线"的并集。
9. **里程碑标签被穿过的连线划断**：外置标签没有底色。加白色描边（SVG `paint-order`
   与 matplotlib 白底 bbox）。
10. **`document` 符号的 SVG path 参数个数不对**：一渲染就 `TypeError`。重写该分支。
11. **"造部件"被判成"部分匹配"**：`H-101 微波消解仪`（材料只写"预热器"）因为位号对上
    就算通过。改为把位号与描述词分开判，描述词缺失即 `ungrounded`。
12. **空 `uncertainty` 让合同判 partial**：合同要 `uncertainty`，但我们确实没有"不确定"
    时给了空数组，被当成未落实。改为始终写方法学限制（布线非施工图、数值未换算等），
    而不是硬凑一句假的不确定性。
13. **自检里工作目录错位**：校验器写 `out/work/checks.json`，自检查的是 `work/checks.json`，
    于是"通过"的用例全被判失败。改为统一以 `<out>/work` 为工作目录。
14. **路线图被"回流"检查误伤**：技术路线图本来就不该有回流。改为按图型跳过该阻断项。


## 3b. 第二轮加固（提交后的自查，修掉 4 个真实缺陷）

| # | 缺陷 | 现象 | 修法 |
|---|---|---|---|
| 15 | 连线同时带 `source` 与 `evidence` 档位时，档位被丢掉 | 材料只说"材料支持"的关系一律渲染成 `strong` 的实线——过度断言，正是本题最忌讳的 | `normalise_links` 先读同级 `evidence` 字符串，再退回 `source.tier` |
| 16 | `change_record` 没有文件可绑 | 首版没有 `EDITS.md` 时该合同字段永远落空，`status` 永远 `partial` | `finalize` 每次写 `CHANGELOG.md`（首版也记一条 "created"），并把它排到 `change_log` 槽位 |
| 17 | `change_record` 被绑成路径字符串 | 合同声明 `array`，却给了个 `.md` 路径 | 槽位取值改回记录数组，文件路径只进 `artifacts` |
| 18 | 忘了 `--material` 就全判"原句查不到" | 校验器不读 `<out>/work/materials.txt`，`scan_inputs` 白扫 | 加兜底：没给 `--material` 时用 `work/materials.txt` |
| 19 | 回边判定漏掉 `reflux` | 装置图的回流线画了，`loop_present` 仍判"没有回边" | 回边集合纳入 `type in (loop, reflux)` |
| 20 | 合同只在最后一步才落盘 | 只跑到 render 就中断时，`/app/output` 里只有图、没有 `result.json`，评测侧看到"没有交付" | `render` 先写草稿 `result.json`（`partial`，只绑已存在产物），`finalize` 覆盖 |

新增 `autospec.py`：材料 → 首版 spec（零模型决策）。三份测试材料实测：

| 材料 | 自动识别 | 自动关系 | 结论 |
|---|---|---|---|
| 装置图（16 部件 / 6 单元） | 16/16 部件、种类全对（蠕动泵/背压阀/热电偶…） | 9 条，方向全部正确 | 6 条流向 + 1 条能量 + 2 条取样 |
| 流程图（8 步） | 8/8 步，第 3 步识别为判断 | 7 条（含 1 条回边指回第 2 步） | 编号连续、回边方向正确 |
| 技术路线图（3 阶段） | 3/3 阶段 + 目标/产出摘要 | 2 条 `next_stage` | 阶段顺序与文本一致 |

原则是**宁缺勿造**：材料点名但没说连接的部件（如 `V-201 背压阀`）留白并写进 `notes`，
不补一条看着像的线；自动生成的关系一律标 `moderate`（图例为「材料支持」的虚线），
要改 `strong` 得自己拿原句换。

## 4. 复现命令

```bash
# 自检
python resources/selftest.py

# 单案例（以装置图为例）
python resources/scan_inputs.py --input scratch/st1/input --work scratch/st1/out/work
python resources/render.py --spec scratch/st1/spec.json --out scratch/st1/out --dpi 400
python resources/validate.py --out scratch/st1/out \
        --material scratch/st1/out/work/materials.txt --case scratch/st1/input/case.json
python resources/finalize.py --case scratch/st1/input/case.json \
        --output scratch/st1/out --work scratch/st1/out/work

# 改一个标签再导出
python resources/edit.py --source scratch/st1/out/figure.drawio \
        --set 'node:P101=P-101 进料泵' --out scratch/st1/out/edit --stem figure
```

## frontmatter 合法性（v2.0.1）

```
$ python3 resources/frontmatter_check.py SKILL.md
{"file": "SKILL.md", "parser": "pyyaml", "keys": ["description", "name"], "ok": true, "problems": []}
frontmatter_check: ok (pyyaml, 2 keys)
```

反例回归（故意写回旧写法 `description: … Trigger words: 装置图`）：

```
{"error": "mapping values are not allowed here ... line 2, column 32", "ok": false}
frontmatter_check: INVALID YAML -- a Skill with a broken frontmatter cannot be loaded
rc=3
```

无 PyYAML 时走严格分支，同一份合法文件同样返回 rc=0（实测 `parser: strict`）。
