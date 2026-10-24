# Alpha 阅读产物契约

> - 来源：项目 Alpha 设计与当前 `pdfdoc` 引文协议
> - 时间：2026-10-23
> - 性质：接口设计
> - 关联：[执行指令](../SKILL.md)、[校验器](../scripts/validate_notes.py)
> - 时效：适用 `paper-reading-alpha`、`pdf-artifact.v1`

每个 run 必须生成五个文件。校验器检查证据和跳过项覆盖，不证明语义正确或全文已读。

## 一、文件与引用

```text
notes/<paper_id>/<run_id>/
├── outline.md
├── reading.md
├── evidence.jsonl
├── skipped.json
└── figures_used.json
```

| 文件 | 内容 |
| --- | --- |
| `outline.md` | 抽取结构、结构风险、证据支持的内容结构；断言带 note ID |
| `reading.md` | 降级声明第一行，随后研究问题、方法、结果、限制、必要的图表提示和实际读取范围 |
| `evidence.jsonl` | 每行一条断言，note ID 必须在两个 Markdown 文件之一出现 |
| `skipped.json` | 未完整阅读的每个单元，以及无证据覆盖的每个章节，写明具体原因 |
| `figures_used.json` | 仅记录实际打开并使用的图像；无图像时 `{"figures": []}` |

图像路径应相对于 `reading.md` 指向 artifact 中现有 PNG，不复制、不生成替代图。

## 二、证据字段

以下是格式示例，非真实论文证据，不允许复制成样本结论：

```json
{"note_id":"n-001","unit_ids":["p-0001"],"page":1,"claim":"The paper reports the result under the stated conditions.","quote":"The measured response increased under the specified experimental conditions.","visual_basis":false}
```

| 字段 | 类型 | 规则 |
| --- | --- | --- |
| `note_id` | string | 非空且 run 内唯一，Markdown 使用同一 ID |
| `unit_ids` | string[] | 非空、无重复，每个单元必须存在 |
| `page` | integer | 在每个引用单元的 `page_range` 闭区间内；跨多页断言拆为多条证据 |
| `claim` | string | 非空、只表达所引证据支持的断言 |
| `quote` | string | 至少 8 词，归一化后在每个引用单元的原文中连续命中；不同引文拆记录 |
| `visual_basis` | boolean | 为 `true` 时必须在图像记录中通过 `note_ids` 关联 |

低置信单元只列入人工复核，不作为 evidence。`evidence.jsonl` 允许为空以交付明确未得结论的部分结果，但必须记录全部未覆盖范围。

## 三、跳过与图像字段

```json
{
  "skipped": [
    {"section_id": "sec-2", "unit_ids": ["p-0042"], "reason": "Budget exhausted before this unit; no conclusion was drawn from it."}
  ]
}
```

每条需 `section_id`（字符串或 `null`）、`unit_ids`（数组）、非空 `reason`。无章节单元用 `null`。没有证据的章节可以单独写 `unit_ids: []`，但不能用它代替未读单元列表。完整已读但无适合断言的单元，在 reason 写明“Inspected; no claim retained”。部分单元必须记录实际未读分片，不算完整覆盖。

```json
{
  "figures": [
    {
      "figure_id": "fig-02",
      "asset": "figures/fig-02.png",
      "page_id": "page-0007",
      "visual_basis": true,
      "note_ids": ["n-002"],
      "reason": "Inspected the asset and source page; this observation is not assigned a paper figure number."
    }
  ]
}
```

图像的 `figure_id`、`asset`、`page_id` 必须与索引一致，资产必须位于 artifact 内。`note_ids` 关联 evidence，`visual_basis` 为布尔值，`reason` 非空。`visual_basis: false` 的记录用于已查看但只作导航提示的图像，可使用空 `note_ids`。

## 四、限制与待办

文本精确匹配不检测歪曲因果、遗漏条件或读图错误。覆盖检查把引用与明确跳过视为已交代，不等于全部已读。当前主程序的模糊匹配和目录定位不作为本契约的成功依据。

- [ ] Skill 维护者在 Beta 前人工核查每条 claim 与 quote 的语义关系。
- [ ] Skill 维护者在 PDF 图像绑定修复后补充可靠图注的实测案例。

关联：[执行指令](../SKILL.md)、[项目设计](../../../docs/3-paper-reading-skill-alpha-design.md)。
