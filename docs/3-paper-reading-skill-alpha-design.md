# 论文阅读 Skill Alpha：设计与接口

> - 来源：[`docs/1-paper-reading-agent-design.md`](1-paper-reading-agent-design.md)、[`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md)、[`docs/4-raw-html-processing-layer-design.md`](4-raw-html-processing-layer-design.md)、当前 `src/pdfdoc/` 与 `src/htmldoc/` 实现及实测产物
> - 时间：2026-10-25
> - 性质：接口设计
> - 关联：[`src/pdfdoc/`](../src/pdfdoc/)、[`src/htmldoc/`](../src/htmldoc/)、[`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md)、[`docs/4-raw-html-processing-layer-design.md`](4-raw-html-processing-layer-design.md)
> - 时效：PDF 适用于 `pdf-artifact.v1`，HTML 适用于 `html-artifact.v1` 与当前 alpha 阶段；任一 artifact 协议或宿主 agent 能力变化后需重新核对

本 Skill 的 alpha 版本可以现在开始实现，但只承诺“受证据约束的论文粗读”，不承诺自动得到可靠的完整论文理解。它读取 `pdfdoc` 或 `htmldoc` 产物，检查质量状态，按单元提供原文上下文，生成带 `unit_id`、页码或 DOM anchor 和引文的阅读笔记，并在证据不足时主动降级或拒绝结论。HTML artifact 使用 `page_range: null`、`coord_system: dom_anchor` 和 `anchor.dom_path`，不得伪造页码或 bbox。

## 一、范围与成功标准

本节定义 alpha 的职责边界，避免把 PDF 解析问题伪装成语义理解能力。

### 1.1 目标

| 目标 | Alpha 行为 | 验收方式 |
| --- | --- | --- |
| 安全读取 | 先检查 `manifest.json` 与 `quality.json`，再读取正文 | `quarantine` 产物不读取正文 |
| 粗读 | 输出内容结构、章节级要点和待细读位置 | 每条核心断言带证据记录 |
| 可核查 | PDF 记录 `unit_id`、页码和原文引句；HTML 记录 `unit_id`、`dom_path` 和原文引句 | `evidence.jsonl` 可由对应的 `pdfdoc verify` 或 `htmldoc verify` 检查 |
| 保守降级 | 原样保留 `degradation_notice`，降低不确定内容的断言强度 | `reading.md` 前 200 字符包含该声明 |
| 图表辅助 | 提供已存在的图表资产和读取提示 | 不把未绑定图表当作确定证据 |

### 1.2 非目标

Alpha 不负责 OCR、PDF 修复、HTML 浏览器渲染、图表重绘、表格结构化、公式转 LaTeX、自动建立长期知识库或跨论文知识推理。语义判断属于 Skill 的上层工作，但任何语义结论都必须回指对应 PDF 或 HTML artifact 中的证据。HTML 证据应优先使用 `anchor.dom_path`、`anchor.node_id`、`text_sha256` 和资源记录。

### 1.3 当前状态判定

下表是 2026-10-23 的实测或代码核对结果，不是未来目标。

| 能力 | 当前状态 | 证据与影响 |
| --- | --- | --- |
| PDF artifact 生成 | 已存在，实测可生成 | `artifacts/p_*` 含 `manifest.json`、`units.jsonl`、页面图和图表图像 |
| 质量状态 | 已存在，实测四个样本均为 `degraded` | 四个 `quality.json` 均出现 `caption_link_low`，部分出现 `suspicious_units` |
| 章节导航 | 可读取，但可信度不足 | `p_a6de2d6394ad` 只有一个章节，标题混入参考文献内容 |
| 图注绑定 | 当前不可作为可靠前提 | 四个样本的 `caption_link_rate` 实测为 `0.0` |
| 按章节读取 CLI | 设计中，当前 CLI 未完整实现 | `src/pdfdoc/cli.py` 当前 `read` 只接受 `--budget`，未实现 `--section` |
| 引文核对 | 有基础实现，覆盖检查未完整实现 | `src/pdfdoc/verify.py` 当前校验引文和降级声明，但 `uncovered_sections` 固定为空 |

因此 Alpha 必须把 `outline.json` 当作导航线索，而不是事实来源；图表绑定必须采用保守策略；读取流程不能依赖当前尚未实现的 `--section` 参数。

## 二、调用约定

Skill 的输入是一个 `artifacts/<paper_id>/` 目录和用户的阅读目标，输出是一次独立的 notes run。

### 2.1 输入

```json
{
  "artifact_root": "artifacts/p_9f2c1a4b7e30",
  "task": "粗读论文，说明研究问题、方法、主要结果和限制",
  "language": "en",
  "budget_tokens": 6000,
  "focus": ["method", "evidence", "limitations"]
}
```

### 2.2 输入字段

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `artifact_root` | string | 是 | — | 必须指向包含 `manifest.json` 的 artifact 目录 |
| `task` | string | 是 | — | 用户要求；不得被 Skill 自行扩展为未请求的任务 |
| `language` | string | 否 | `en` | Alpha 只保证英文输出，其他值应报告不支持 |
| `budget_tokens` | integer | 否 | 宿主默认预算 | 仅用于控制读取量，不允许静默截断 |
| `focus` | string[] | 否 | `[]` | 读取优先级提示，不改变证据规则 |

未知字段、非法语言和小于 1 的预算值应由宿主拒绝，不做静默修正。

### 2.3 输出目录

```text
notes/<paper_id>/<run_id>/
├── outline.md
├── reading.md
├── evidence.jsonl
├── skipped.json
└── figures_used.json
```

该目录结构沿用 [`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md) 第 11.4 节。Skill 只写 `notes/`，不修改 `papers/` 或 `artifacts/<paper_id>/`。

### 2.4 evidence 记录

对于 HTML artifact，evidence 中的 `page` 必须为 `null` 或省略，并追加 `dom_path`；不得把 DOM 路径写入 PDF 页码字段。

```json
{
  "note_id": "n-017",
  "unit_ids": ["p-0042"],
  "page": 4,
  "claim": "The paper reports a lower contact resistance after the proposed treatment.",
  "quote": "...",
  "visual_basis": false
}
```

| 字段 | 类型 | 必填 | 规则 |
| --- | --- | --- | --- |
| `note_id` | string | 是 | 当前 run 内稳定且唯一 |
| `unit_ids` | string[] | 是 | 至少一个已存在的单元 ID |
| `page` | integer | 是 | 必须落在所引用单元的 `page_range` 内 |
| `claim` | string | 是 | Skill 输出的可核查断言，不能超出引文支持范围 |
| `quote` | string | 是 | 来自单元原文的连续引句，建议至少 8 个词 |
| `visual_basis` | boolean | 是 | 结论是否依赖图表视觉观察；依赖时必须有图表记录 |

## 三、数据来源与证据规则

Skill 只消费 artifact 中已有字段，不从论文主题、文件名或模型常识补造事实。

### 3.1 固定读取顺序

```text
manifest.json
  → quality.json
  → outline.json
  → units.jsonl
  → units/<unit_id>.json
  → figures/figures.jsonl 与 figures/*.png（按需）
```

每一步的职责如下：

| 阶段 | 读取内容 | 处理规则 |
| --- | --- | --- |
| 可用性检查 | `manifest.json`、`quality.json` | 确认契约版本、门禁状态、能力开关和降级声明 |
| 结构规划 | `outline.json` | 只作导航；标题与单元文本冲突时标记结构不确定 |
| 范围选择 | `units.jsonl` | 依据阅读顺序、`kind`、页码和用户目标选取单元 |
| 证据阅读 | `units/<id>.json` | 以 `text_original` 作引用依据，以 `text_normalized` 作理解和检索 |
| 图表读取 | `figures.jsonl`、PNG | 先检查绑定状态和 warning，再决定是否使用视觉证据 |

### 3.2 门禁行为

| `agent_ready` | Skill 行为 | 输出要求 |
| --- | --- | --- |
| `quarantine` | 停止正文读取 | 只说明 `quality.json` 中的原因，不生成论文结论 |
| `degraded` | 允许读取，但降低结论强度 | `reading.md` 开头原样包含 `degradation_notice` |
| `ok` | 按普通 Alpha 流程读取 | 仍须逐条记录证据，不代表语义质量已验证 |

`degradation_notice` 必须复制程序生成的原文，不由 Skill 改写、翻译或缩短。

### 3.3 断言强度

| 证据情况 | 允许写法 | 禁止写法 |
| --- | --- | --- |
| 原文直接陈述且引文匹配 | “The paper reports ...” | 把报告结果改写成普遍规律 |
| 由多个单元归纳 | “Across the cited sections, the paper presents ...” | 不给单元 ID 的全篇结论 |
| 单元带 `low_confidence` | “The extracted text suggests ...; verification is needed.” | 用于确定章节结构或核心结论 |
| 带 `has_math` | 描述原文明确给出的变量、数值和条件 | 仅凭文本推导未明确写出的数值关系 |
| `table_image_only` | “The table image shows ...” | 把截图内容转写成未经核对的结构化数据 |
| `caption_unlinked` 或无 caption 绑定 | “A figure asset is available for visual checking.” | 指定该图就是某个 Figure 编号 |
| 证据不存在 | “The paper does not specify ...” 或 “I do not know.” | 依据常识补全论文结论 |

## 四、结构与时序

Alpha 使用以下工作流，每批读取不超过宿主给定预算；默认建议 10 到 20 个单元一批。

```text
用户任务
  │
  ├─ 1. 检查 manifest / quality
  │      ├─ quarantine → 只输出不可用原因
  │      └─ degraded / ok → 继续
  │
  ├─ 2. 读取 outline 与 units 索引
  │      └─ 发现结构异常时切换为顺序导航
  │
  ├─ 3. 按小批量读取 unit JSON
  │      └─ 记录跳过项、预算截断和风险 flag
  │
  ├─ 4. 按证据写 outline.md / reading.md
  │      └─ 每条重要断言同步写 evidence.jsonl
  │
  ├─ 5. 按需读取图表资产
  │      └─ 只在绑定和 warning 足够可靠时使用视觉证据
  │
  └─ 6. 运行 verify，修正 rejected 项后再交付
```

### 4.1 结构规划

Skill 应先尝试使用 `outline.json`。以下任一条件成立时，必须转为 `units.jsonl` 顺序导航，并在 `outline.md` 标注结构不确定：

- 章节数为 0，或只有一个明显异常的章节；
- 标题文本包含长正文、参考文献 URL 或多个不相邻主题；
- 标题单元与章节 `title` 不一致；
- `agent_ready` 为 `degraded` 且质量问题涉及阅读顺序或可疑单元。

### 4.2 小批量读取

当前 `src/pdfdoc/cli.py` 尚未完整实现设计中的 `--section`、`--units` 和 `--with-figures` 参数。因此 Alpha 不得把这些参数当作可用前提。实现上优先读取 `units.jsonl`，再直接读取对应的 `units/<unit_id>.json`。

每批处理完成后，Skill 应记录：

- 已读单元 ID 和页码；
- 被跳过的章节或单元及原因；
- `low_confidence`、`has_math`、`cross_page`、`table_image_only` 等风险 flag；
- 是否因预算停止，以及被截断的单元 ID。

### 4.3 输出顺序

`reading.md` 的推荐顺序为：

1. 原样降级声明（仅 `degraded` 时）；
2. 论文内容结构；
3. 研究问题与方法；
4. 主要结果与证据；
5. 局限、未说明内容和待人工核对项；
6. 图表阅读提示；
7. 读取范围与跳过说明。

## 五、图表与特殊单元规则

当前四个样本的 `caption_link_rate` 实测均为 `0.0`，因此 Alpha 默认采用“资产可见、语义不绑定”的策略。

### 5.1 图表使用条件

只有满足以下条件才允许把图表作为结论证据：

1. `figures.jsonl` 中存在对应记录；
2. PNG 资产存在；
3. `caption_unit_id` 非空，或用户明确要求人工查看该资产；
4. `warnings` 不包含会改变解释范围的未处理风险；
5. `figures_used.json` 记录资产、页码、图表 ID 和使用理由。

没有满足条件时，只能输出资产位置和“需要直接核对图像”的提示。

### 5.2 公式、表格和跨页段落

| 标记 | 处理方式 |
| --- | --- |
| `has_math` | 数值、符号和条件必须回到原文或公式裁剪确认 |
| `table_image_only` | 只能描述图中可见内容，不生成结构化表格结论 |
| `cross_page` | 引用时同时检查 `page_range`，不要只写起始页 |
| `low_confidence` | 不用于章节归纳；必要时列为人工复核项 |
| `caption_unlinked` | 不自行建立 caption 与图像的绑定 |

## 六、写回契约

Skill 只写 notes 目录，不编辑 PDF artifact。`outline.md`、`reading.md`、`evidence.jsonl`、`skipped.json` 和 `figures_used.json` 必须使用 UTF-8、LF 换行，并在文件末尾保留换行。

### 6.1 `skipped.json`

```json
{
  "skipped": [
    {
      "section_id": "sec-5",
      "unit_ids": ["p-0091", "p-0092"],
      "reason": "Outside the requested focus and not required for the reported method."
    }
  ]
}
```

跳过章节必须有明确原因。预算耗尽、结构异常和质量门禁都必须分别说明，不使用“not needed”这类不可核对的空泛原因。

### 6.2 `figures_used.json`

```json
{
  "figures": [
    {
      "figure_id": "fig-02",
      "asset": "figures/fig-02.png",
      "page_id": "page-0007",
      "visual_basis": true,
      "reason": "The user requested a direct visual check of the trend."
    }
  ]
}
```

### 6.3 `outline.md` 最小内容

`outline.md` 必须区分“抽取结构”和“Skill 判断”。抽取结构来自 `outline.json`，Skill 判断必须标注依据单元；结构异常时必须写明采用顺序导航的原因。

## 七、测试与验收

Alpha 的验收重点是“不越过证据边界”，而不是一次性验证所有 PDF 版式。

### 7.1 设计级测试

| 测试 | 输入 | 预期 |
| --- | --- | --- |
| 隔离门禁 | `agent_ready=quarantine` artifact | 不读取 `units/`，不生成正文结论 |
| 降级声明 | 当前任一 `degraded` artifact | `reading.md[:200]` 包含完整 `degradation_notice` |
| 结构异常 | `p_a6de2d6394ad` | 不把唯一异常章节直接当作可靠目录 |
| 图表保守 | 当前任一样本 | `caption_link_rate=0` 时不自动断言图号对应关系 |
| 引文失败 | 人工修改 `quote` | `pdfdoc verify` 返回非零，记录 rejected |
| 预算截断 | 小 `budget_tokens` | 输出截断单元 ID，不静默丢弃 |
| 跳过记录 | 跳过任一章节 | `skipped.json` 含 section、范围和原因 |

### 7.2 最小人工验收

使用现有四个 artifact，各执行一次完整 Alpha 阅读，并逐条检查：

- 核心结论是否都有 `unit_id`；
- 页码是否落在引用单元的 `page_range`；
- 引文是否能在单元文本中找到；
- `degraded` 声明是否原样保留；
- 图表结论是否有 `visual_basis` 和资产记录；
- 被跳过的章节是否有原因；
- 低置信和公式相关单元是否被正确降级。

## 八、已知限制

- 当前 `outline.json` 在已有样本上可能包含正文污染的标题，章节导航未验证为可靠。
- 旧版 artifact 的图注关联率实测为 `0.0`。当前 PDF 管线已改为按同页几何邻近关系配对图注，需重新 ingest 样本后评估关联率；图表自动语义解释仍不可仅凭配对结果获得。
- 当前 `pdfdoc` CLI 尚未实现设计文档声明的全部筛选参数，Skill 需要直接读取 artifact 文件。
- 当前 `verify` 没有实现章节覆盖率检查，验证通过不等于整篇论文已覆盖。
- 段落过长和 `suspicious_units` 会影响预算与逐段阅读，阈值尚未经过人工标注校准。
- Alpha 只支持英文输出目标；其他语言输出需要单独定义契约和验收样本。

以上限制均来自当前代码或已有产物的实测与核对。未完成的能力不得在 Skill 描述中写成“支持”。

## 九、待办

- [ ] 由 PDF 层维护者补齐 `pdfdoc read --section/--units/--with-figures`，并用当前四篇样本验证输出顺序。
- [ ] 由 PDF 层维护者修正章节识别，至少人工标注一篇论文的标题边界和章节树后重新评估。
- [ ] 由 PDF 层维护者修正图表区域与 caption 配对，并将四篇样本的 `caption_link_rate` 记录到实测表。
- [ ] 由 Skill 实现者用四个现有 artifact 跑通 Alpha，提交四份 `notes/<paper_id>/<run_id>/` 样例。
- [ ] 由 Skill 实现者补充章节覆盖率检查，避免 `verify` 返回固定的空 `uncovered_sections`。
- [ ] 在 Alpha 样例完成后，再决定是否将 Skill 提升为 Beta；在此之前不承诺通用论文阅读质量。

## 十、关联文档

- [`docs/1-paper-reading-agent-design.md`](1-paper-reading-agent-design.md)：论文阅读 agent 的目标、输入和输出原则。
- [`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md)：PDF artifact 的数据契约、读取协议和质量门禁。
- [`pyproject.toml`](../pyproject.toml)：`pdfdoc` 依赖与 CLI 入口。
- [`src/pdfdoc/cli.py`](../src/pdfdoc/cli.py)：当前 CLI 实际参数。
- [`src/pdfdoc/verify.py`](../src/pdfdoc/verify.py)：当前引文校验实现。
