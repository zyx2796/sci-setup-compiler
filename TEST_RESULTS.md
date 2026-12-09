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
