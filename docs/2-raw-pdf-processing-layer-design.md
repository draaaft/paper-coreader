# 原始 PDF 处理层：实现提示词

> - 来源：[论文阅读辅助程序设计](1-paper-reading-agent-design.md)、方案 A 设计讨论、工作区 4 篇 PDF 的抽取实测
> - 时间：2026-10-21
> - 性质：实现提示词（接口设计 + 编码任务书）
> - 关联：[论文阅读辅助程序设计](1-paper-reading-agent-design.md)
> - 时效：适用于 `pdf-pipeline-v1`。第七节默认参数与第八节阈值为初始值，需在样本标注后校准

本文件既是这一层的设计，也是编码任务书。读完直接开始实现，不需要再写方案。本文件没有定义的字段不要发明，没有定义的规则按“保守降级 + 记 warning”处理，并把新增内容写回本文件。

## 0. 任务与完成定义

### 0.1 你要交付什么

一个把 PDF 论文转换成“带证据锚点的结构化产物”的确定性管线。它只做解析、切分、定位、评估，不做总结、不做语义理解、不调用任何模型。产物供下游阅读 agent 逐段读取，agent 依据产物写粗读笔记，并用产物里的坐标把每条结论核回原文。

一句话边界：**本层要让 agent 少犯错，不替 agent 思考。**

### 0.2 完成定义

- [ ] 4 篇样本论文都能一条命令跑完，各有 `artifacts/<paper_id>/` 产物
- [ ] 同输入同版本重跑两次，除 `manifest.json` 的 `ingested_at` 与 `runs/` 外，其余产物字节一致
- [ ] 每个单元都能通过 `bbox` 定位到具体页面区域，不存在无坐标的正文单元
- [ ] `paper.md` 可由 `units.jsonl` 完整重建
- [ ] `pdfdoc verify` 能拒绝人为构造的假引用，并返回非零退出码
- [ ] `quality.json` 能对人为构造的坏样本给出 `degraded` 或 `quarantine`

### 0.3 遇到冲突怎么办

| 情况 | 处理 |
| --- | --- |
| 本文件与实测冲突 | 以实测为准改实现，同一次提交里把本文件改对 |
| 本文件没写 | 按保守策略降级，写 `warning`，不要静默猜 |
| 依赖装不上 | 先记录阻塞点，把其余部分做完，不要为绕开依赖引入第二套实现 |
| 规则调不动 | 改第七节参数，不要散落魔法数到各模块 |

### 0.4 模型与人工的边界

本层不引入任何模型，这是设计决定，不是待办。三条理由：

1. 锚点稳定。模型切分每次结果不同，`unit_id` 一漂移，agent 已写的笔记就失去引用对象。
2. 可复现。接入模型后，“读得差”无法区分是解析错还是模型错。
3. 调试成本。4 篇论文要反复重跑调规则，过一遍模型会把秒级循环拖成分钟级。

语义理解属于下游 agent，本层只提供坐标、短段落、降级信号和可校验的引文。可以后置接入模型的只有三处，且必须同时满足：可关闭、结果标 `origin: llm_assisted` 并记录模型与提示词哈希、只写旁路文件不改主产物。

| 位置 | 规则基线 | 模型增益 | v1 是否纳入 |
| --- | --- | --- | --- |
| 图注与图配对 | 单图单注可用，同页多图会串 | 看整页图配对更准 | 否 |
| 标题定档 | 书签齐全时可用 | 版式花哨时有用 | 否 |
| 表格结构化 | 只能截图 | 截图转 markdown 表格 | 否 |

人工修正走 `overrides.json`（见 5.10），它比模型更便宜也更可靠：4 篇论文，人看一眼改一行即可。

## 一、硬约束

违反任意一条即返工。

| 编号 | 约束 | 理由 |
| --- | --- | --- |
| C1 | 不调用 LLM、不联网、不做 OCR、不做语义判断 | 产物必须可复现，锚点必须稳定 |
| C2 | 不修改、不移动、不改名 `source.pdf` | 唯一事实源 |
| C3 | 产物只写 `artifacts/`，绝不写 `papers/` | 输入区只读 |
| C4 | 同一输入同一配置，所有 id 与顺序必须完全一致 | agent 的笔记锚点依赖 id 稳定 |
| C5 | 任何单元不得缺失坐标 | 无坐标即不可引用，等价于无证据 |
| C6 | 失败不静默。降级必须写进 `quality.json` 并在产物里可读到 | 避免“看起来完整”的假产物 |
| C7 | 坐标统一 `pt`，原点左上，y 向下，数组顺序 `[x0, top, x1, bottom]` | 渲染与裁剪共用一套换算 |
| C8 | 产物根必须原子落盘，不允许半成品被读到 | 见 6.0 |
| C9 | 代码注释与日志用美式英文，函数文档注释用第三人称单数 | 仓库既有约定 |
| C10 | 不引入抽象层、不做多后端适配、不做插件系统、不做并发 | 单一实现，够用即止 |

## 二、技术选型与环境

| 用途 | 选型 | 许可证 | 说明 |
| --- | --- | --- | --- |
| 字符、行、矢量、图片对象抽取 | `pdfplumber` | MIT | 基于 `pdfminer.six`，给出 `chars`、`lines`、`rects`、`curves`、`images` |
| 页面与区域渲染 | `pypdfium2` | Apache-2.0 / BSD-3 | 唯一渲染路径 |
| 书签与页数交叉校验 | `pypdf` | BSD-3 | 读 `/Outlines` 与 trailer `/Count` |
| PNG 处理 | `Pillow` | MIT-CMU | 裁剪、缩放、落盘 |
| CLI | `argparse`（标准库） | — | 不引 `click`、不引 `rich` |

Python 3.11 及以上，`pyproject.toml` 管理，控制台脚本名 `pdfdoc`。禁止引入 `PyMuPDF`（AGPL）与任何深度学习框架。

`pypdfium2` 渲染接口：优先用 `render(scale=..., crop=...)` 直接按区域出图。当前版本若不支持 `crop` 参数，退化为整页高倍渲染后用 `Pillow` 按像素框裁剪，并在代码里注明该退化路径。

## 三、代码结构

### 3.1 改动文件表

| 文件 | 作用 |
| --- | --- |
| `pyproject.toml` | 依赖、`pdfdoc` 入口点 |
| `.gitignore` | 追加 `artifacts/` |
| `src/pdfdoc/schema.py` | 所有产物的 dataclass 与序列化，是字段的唯一真源 |
| `src/pdfdoc/params.py` | 第七节全部默认参数，单一定义处 |
| `src/pdfdoc/ingest.py` | 接收、指纹、profile、一次 run 的编排 |
| `src/pdfdoc/render.py` | 整页与区域渲染 |
| `src/pdfdoc/extract.py` | `pdfplumber` 对象转内存 span 与 line |
| `src/pdfdoc/layout.py` | 分栏、区域、页眉页脚剔除、阅读顺序 |
| `src/pdfdoc/segment.py` | 切段、连字符修复、单元构造 |
| `src/pdfdoc/outline.py` | 章节识别、打分、树组装 |
| `src/pdfdoc/figures.py` | 图表区域、图注配对、裁剪、提及关系 |
| `src/pdfdoc/quality.py` | 指标计算与门禁 |
| `src/pdfdoc/emit.py` | 原子落盘、`paper.md` 投影 |
| `src/pdfdoc/overrides.py` | 人工修正的应用 |
| `src/pdfdoc/protocol.py` | 读取原语、锚点拼装、预算截断 |
| `src/pdfdoc/verify.py` | 归一化、引文匹配、覆盖率检查 |
| `src/pdfdoc/cli.py` | 子命令与退出码 |
| `tests/` | 见第十三节 |

### 3.2 数据流

```text
papers/x.pdf
  │ 1 接收与指纹
  ├─→ source.pdf, manifest.json
  │ 2 逐页渲染
  ├─→ pages/page-0001.png
  │ 3 对象抽取
  ├─→ 内存: spans, image_boxes, vector_boxes
  │ 4 聚行 → 5 分栏 → 6 剔页眉页脚 → 7 排阅读顺序
  ├─→ 内存: ordered_lines, regions, order_confidence
  │ 8 切段与连字符 → 9 章节 → 10 图表
  ├─→ units.jsonl, units/*.json, outline.json, figures.jsonl, figures/*.png
  │ 11 指标与门禁
  ├─→ quality.json
  │ 12 投影
  └─→ paper.md
```

## 四、产物目录

```text
artifacts/
├── .staging/<run_id>/            # 构建中的产物，成功后整体改名
├── .failed/<run_id>/             # 失败产物，保留用于诊断
├── .trash/<timestamp>/           # --force 重跑时移走的旧产物
└── <paper_id>/
    ├── source.pdf
    ├── manifest.json
    ├── paper.md
    ├── outline.json
    ├── units.jsonl
    ├── units/
    │   ├── p-0042.json
    │   └── fig-02.json
    ├── figures/
    │   ├── figures.jsonl
    │   ├── fig-02.png
    │   ├── tab-01.png
    │   └── eq-07.png
    ├── pages/
    │   └── page-0001.png
    ├── overrides.json            # 可选，人工修正
    ├── debug/                    # 可选，--debug 时生成
    │   └── lines.jsonl
    ├── quality.json
    └── runs/
        └── <run_id>/run.json
```

文件职责：

| 文件 | 内容 | 谁读 |
| --- | --- | --- |
| `source.pdf` | 原件，只读 | 人类、裁剪兜底 |
| `manifest.json` | 契约版本、能力开关、页数几何、门禁结论、总计数 | agent 第一入口 |
| `paper.md` | 人类可读全文，段前带锚点 | 人、grep |
| `outline.json` | 章节树与前后置内容 | agent 规划 |
| `units.jsonl` | 全量单元索引，一行一个 | agent 规划 |
| `units/<id>.json` | 单单元全文与证据 | agent 逐段处理 |
| `figures/*.png` | 图表与公式的区域裁剪 | agent 看图、人类核对 |
| `figures/figures.jsonl` | 图表索引、图注、被引段 | agent 定位图 |
| `pages/page-*.png` | 整页图，兜底证据 | 人类、疑似错切时 |
| `debug/lines.jsonl` | 聚行、分栏、排序的中间结果 | 开发者调参与排障 |
| `quality.json` | 指标、门禁、降级声明 | agent 判可用性 |
| `runs/<run_id>/run.json` | 阶段耗时、工具版本、失败点 | 开发者排障 |

## 五、数据契约

### 5.1 通用规则

| 项 | 规则 |
| --- | --- |
| 编码 | UTF-8 无 BOM，换行 LF，文件末尾单换行 |
| JSON | `ensure_ascii=False`，字段顺序固定按本文件示例，浮点保留 2 位小数 |
| 时间 | UTC，ISO 8601 带 `Z`，只出现在 `manifest.json` 与 `runs/` |
| 排序 | `units.jsonl` 按全局阅读顺序；`figures.jsonl` 按 `page_id` 再按 `figure_id`；`sections` 按出现顺序 |
| 缺值 | 未知用 `null`，不要用 `""`、`-1`、`"unknown"` |
| 兼容 | 每个 JSON 带 `schema_version`，字段只增不改名，改名必须同步本文件 |

### 5.2 id 规则

| 对象 | 格式 | 示例 | 稳定性来源 |
| --- | --- | --- | --- |
| `paper_id` | `p_<sha256 前 12 位>` | `p_9f2c1a4b7e30` | 文件内容 |
| 页面 | `page-<4 位页码>` | `page-0004` | PDF 物理页序 |
| 字符跨度 | `span-<4 位页码>-<4 位页内序号>` | `span-0004-0187` | 页内 x 再 y |
| 段落单元 | `p-<4 位全局序号>` | `p-0042` | 全局阅读顺序 |
| 图 | `fig-<2 位图序>` | `fig-02` | 全文图标签数字 |
| 表 | `tab-<2 位表序>` | `tab-01` | 全文表标签数字 |
| 公式 | `eq-<2 位公式序>` | `eq-07` | 出现顺序 |
| 章节 | `sec-<层级序号链>` | `sec-2-2` | 标题编号，无编号用 `sec-u-0042` |
| 参考文献条目 | `ref-<4 位序号>` | `ref-0012` | 参考文献段内顺序 |
| 运行 | `r_<UTC 紧凑时间>_<config_hash 前 6 位>` | `r_20261021T090015Z_a1b2c3` | 运行时刻加配置 |

页面文件名用 `page-0001.png`，与段落 id `p-0042` 前缀不同，避免人和 agent 把两者混用。id 一旦分配不再变动，`overrides.json` 只改内容与边界，不改编号。

### 5.3 `manifest.json`

```json
{
  "schema_version": "manifest.v1",
  "contract_version": "pdf-artifact.v1",
  "paper_id": "p_9f2c1a4b7e30",
  "source": {
    "file_name": "Adv Funct Materials - 2024 - Li.pdf",
    "path": "source.pdf",
    "media_type": "application/pdf",
    "sha256": "9f2c1a4b7e30d5c1e8f7a6b4c2d1e0f9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2",
    "byte_size": 7009474,
    "pdf_version": "1.7",
    "encrypted": false
  },
  "pages": {
    "count": 12,
    "geometry": [
      {"page_id": "page-0001", "width_pt": 612.0, "height_pt": 792.0, "rotate": 0}
    ]
  },
  "render": {"dpi": 150, "color": "rgb", "renderer": "pypdfium2"},
  "coord_system": "pt_top_left",
  "profile": {
    "text_layer_status": "native",
    "layout_profile": "two_column",
    "ocr_required": false,
    "language": "en",
    "risk_flags": ["figure_dense", "formula_dense"]
  },
  "counts": {
    "units": 84, "paragraphs": 68, "figures": 15,
    "tables": 0, "equations": 4, "sections": 9, "references": 62
  },
  "agent_ready": "degraded",
  "capabilities": {
    "page_image_dpi": 150,
    "figure_crop": true,
    "crop_dpi": 200,
    "ocr": false,
    "latex": false,
    "table_structure": false,
    "reading_order_alternatives": false
  },
  "entrypoints": {
    "readable": "paper.md",
    "outline": "outline.json",
    "units": "units.jsonl",
    "figures": "figures/figures.jsonl",
    "quality": "quality.json"
  },
  "tool_versions": {
    "pipeline": "pdf-pipeline-v1",
    "pdfplumber": "0.x.y",
    "pypdfium2": "4.x.y",
    "pypdf": "5.x.y",
    "python": "3.11"
  },
  "config_hash": "a1b2c3d4",
  "overrides_sha256": null,
  "ingested_at": "2026-10-21T09:00:15Z"
}
```

字段来源：`sha256`、`byte_size`、`pdf_version`、`encrypted` 来自读文件。`pages.count` 来自解析器，必须与 `pypdf` 读到的 trailer `/Count` 交叉校验，不一致时 `quality.json` 记 `page_count_conflict`。`profile` 是推断，检测方法见 6.1。`overrides_sha256` 在应用了人工修正时写入 `overrides.json` 的哈希，否则为 `null`。

### 5.4 `units.jsonl`

索引模式，只放规划所需字段，单行不超过 400 字节。全文在 `units/<unit_id>.json`。

```json
{"unit_id":"p-0042","kind":"paragraph","section_id":"sec-2-2","page_start":4,"page_end":5,"chars":1130,"flags":["cross_page"],"confidence":0.88,"preview":"The Rc value of 123 Ω μm is still over 2 times higher than the","prev":"p-0041","next":"p-0043"}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `unit_id` | string | 见 5.2 |
| `kind` | enum | `title` `abstract` `heading` `paragraph` `caption` `equation` `figure` `table` `reference_entry` |
| `section_id` | string \| null | 所属章节，前置于 `## 0` 的单元为 `null` |
| `page_start` / `page_end` | int | 物理页码，从 1 开始 |
| `chars` | int | `len(text_normalized)`，含空格；图表单元为 0 |
| `flags` | string[] | 见 5.6 |
| `confidence` | float | 切分置信度，`0..1`，2 位小数 |
| `preview` | string | `text_normalized` 前 60 字符，压成单行；图表单元为 `label` |
| `prev` / `next` | string \| null | 全局阅读顺序上的邻居，图表单元同样参与链 |

### 5.5 `units/<unit_id>.json`

```json
{
  "schema_version": "unit.v1",
  "unit_id": "p-0042",
  "kind": "paragraph",
  "section_id": "sec-2-2",
  "section_path": ["2 Results", "2.2 Contact Resistance"],
  "page_range": [4, 5],
  "bbox_list": [
    {"page_id": "page-0004", "bbox": [72.0, 180.0, 286.0, 246.2]},
    {"page_id": "page-0005", "bbox": [72.0, 88.0, 286.0, 132.4]}
  ],
  "text_normalized": "The Rc value of 123 Ω μm is still over 2 times higher than the theoretical limit...",
  "text_original": "The Rc value of 123 Ω μm is still over 2 times higher than the theo-\nretical limit...",
  "chars": 1130,
  "flags": ["cross_page", "hyphen_joined"],
  "confidence": 0.88,
  "provenance": {
    "kind": "native_text",
    "span_ids": ["span-0004-0180", "span-0004-0187"],
    "line_count": 14
  },
  "prev": "p-0041",
  "next": "p-0043"
}
```

图表单元（`kind` 为 `figure`、`table`、`equation`）在 5.5 的对象上追加以下键，其余键不变：

```json
{
  "label": "Figure 2",
  "asset": "figures/fig-02.png",
  "asset_dpi": 200,
  "caption_unit_id": "p-0061",
  "mentioned_by": ["p-0064", "p-0071"]
}
```

图表单元的 `text_normalized` 与 `text_original` 为 `null`，`chars` 为 0，`bbox_list` 仍必须有值并指向裁剪区域。

`text_original` 与 `text_normalized` 必须同时保留。前者用于证据引用，后者用于检索与 agent 上下文。任何空格、连字符、Unicode 归一化的改动都只发生在后者。

`provenance.kind` 取值 `native_text`，为 v1 唯一取值。引入 OCR 之后才可能出现 `ocr_text`，届时必须同时记录引擎与语言。

### 5.6 flags 语义

| flag | 触发条件 | agent 义务 |
| --- | --- | --- |
| `hyphen_joined` | 行尾连字符被合并 | 引用长单词时留意 |
| `cross_page` | 跨页段落 | 引用时给出两个页码 |
| `has_math` | 含公式行或大量数学符号 | 数值与条件不许只凭文本断言 |
| `low_confidence` | `confidence < 0.6` | 不许据此做结构归纳 |
| `table_image_only` | 表格只有截图 | 只能说“表格图中可见”，不许转述成结论 |
| `caption_unlinked` | 图注未配对成功 | 不许自行指定图注 |
| `multi_panel` | 多面板图未拆 | 描述时指明是哪一幅子图 |

### 5.7 `outline.json`

```json
{
  "schema_version": "outline.v1",
  "paper_id": "p_9f2c1a4b7e30",
  "front_matter": {
    "title_unit_id": "p-0001",
    "authors_unit_id": "p-0002",
    "abstract_unit_ids": ["p-0005", "p-0006"],
    "keywords_unit_id": null
  },
  "sections": [
    {
      "section_id": "sec-2",
      "level": 1,
      "title": "2 Results",
      "unit_id": "p-0038",
      "page_id": "page-0003",
      "bbox": [72.0, 90.0, 300.0, 104.0],
      "unit_count": 14,
      "children": ["sec-2-1", "sec-2-2"],
      "confidence": 0.94,
      "evidence": ["bookmark", "numbering", "font_ratio"]
    }
  ],
  "back_matter": {
    "acknowledgements_unit_id": null,
    "references_section_id": "sec-6",
    "reference_entry_unit_ids": ["p-0075"]
  },
  "warnings": []
}
```

`evidence` 是证据来源的枚举子集，用来解释置信度而不是装饰。

### 5.8 `figures/figures.jsonl`

```json
{"figure_id":"fig-02","kind":"figure","label":"Figure 2","page_id":"page-0007","bbox":[58.0,320.0,554.0,612.0],"asset":"figures/fig-02.png","asset_dpi":200,"caption_unit_id":"p-0061","mentioned_by":["p-0064"],"extraction_mode":"image_object","confidence":0.86,"warnings":["multi_panel"]}
```

| 字段 | 取值 |
| --- | --- |
| `kind` | `figure` `table` `equation` |
| `extraction_mode` | `image_object` `vector_cluster` `page_crop` `line_crop` |
| `confidence` | `image_object` 与 `line_crop` 偏高，`page_crop` 固定 0.40 |
| `warnings` | `multi_panel` `caption_ambiguous` `cropped_by_margin` |

### 5.9 `quality.json`

```json
{
  "schema_version": "quality.v1",
  "paper_id": "p_9f2c1a4b7e30",
  "metrics": {
    "page_parse_success_rate": 1.0,
    "pages_with_native_text_ratio": 1.0,
    "total_chars": 89008,
    "garble_ratio": 0.0002,
    "hyphen_join_count": 42,
    "paragraph_count": 68,
    "avg_paragraph_chars": 980.4,
    "suspicious_unit_ids": ["p-0011"],
    "low_confidence_unit_ids": ["p-0051"],
    "caption_link_rate": 0.60,
    "equation_unit_count": 4,
    "equation_crop_failure_count": 0,
    "header_footer_removed_lines": 24,
    "cross_page_paragraph_count": 6,
    "overrides_applied": false,
    "page_count_conflict": false
  },
  "gates": {
    "hard": {"status": "passed", "failed": []},
    "soft": {
      "status": "triggered",
      "triggered": [
        {"code": "caption_link_low", "value": 0.60, "threshold": 0.70},
        {"code": "suspicious_units", "value": 1, "threshold": 0}
      ]
    }
  },
  "agent_ready": "degraded",
  "degradation_notice": "1 suspicious unit, 6 of 15 figures have ambiguous captions",
  "page_warnings": [
    {"page_id": "page-0007", "warnings": ["two_column_uncertain"]}
  ]
}
```

`degradation_notice` 由程序生成，agent 必须原文引用到笔记首部，不允许自己另写降级说明。

### 5.10 `overrides.json`

人工修正通道。存在时优先应用，应用顺序见 6.11。

```json
{
  "schema_version": "overrides.v1",
  "author": "<name>",
  "reviewed_at": "2026-10-21T09:00:00Z",
  "note": "manual fix after visual check of page 4",
  "unit_merges": [["p-0042", "p-0043"]],
  "unit_splits": [{"unit_id": "p-0051", "at_char": 412}],
  "section_fixes": [{"unit_id": "p-0038", "level": 1, "title": "2 Results"}],
  "figure_links": [{"figure_id": "fig-02", "caption_unit_id": "p-0061"}]
}
```

合并后保留第一个 id，被合并的 id 从产物中移除，但 **不重新编号** 后续单元，只在 `units.jsonl` 里把 `prev` / `next` 链修好。`manifest.json` 记录 `overrides_sha256`。

### 5.11 `runs/<run_id>/run.json`

```json
{
  "schema_version": "run.v1",
  "run_id": "r_20261021T090015Z_a1b2c3",
  "paper_id": "p_9f2c1a4b7e30",
  "pipeline_version": "pdf-pipeline-v1",
  "config_hash": "a1b2c3d4",
  "started_at": "2026-10-21T09:00:15Z",
  "finished_at": "2026-10-21T09:00:52Z",
  "status": "succeeded_with_warnings",
  "stages": [
    {"name": "ingest", "status": "succeeded", "ms": 310},
    {"name": "render", "status": "succeeded", "ms": 8600}
  ],
  "error": null
}
```

`status` 枚举：`not_started` `running` `succeeded` `succeeded_with_warnings` `failed` `skipped`。阶段失败不影响已完成阶段产物的保留，但整次 run 进 `.failed/`。

## 六、处理流程

### 6.0 主流程

```python
def ingest(pdf_path: Path, out_root: Path, force: bool, debug: bool) -> RunResult:
    """Runs the full pipeline and returns the run result."""
```

1. 在 `artifacts/.staging/<run_id>/` 下建立产物根。
2. 依次执行阶段：接收、渲染、抽取、聚行、分栏、剔页眉页脚、排序、切段、章节、图表、判定、投影。
3. 每个阶段成功即把状态写进内存的 run 记录，失败即写 `run.json` 并整体移到 `.failed/`。
4. 全部完成后，把 staging 目录整体改名为 `artifacts/<paper_id>/`。目标已存在时，若未给 `--force` 则报错退出，给了则先把旧目录移到 `.trash/<timestamp>/`。

### 6.1 阶段 1 接收

输入 PDF 路径，输出 `source.pdf` 与 `manifest.json` 的骨架。

| 步骤 | 做法 |
| --- | --- |
| 类型判定 | 读文件头前 5 字节是否为 `%PDF-`，不信扩展名 |
| 指纹 | 整文件 SHA-256，`paper_id` 由前 12 位生成 |
| 版本 | 从文件头取 `%PDF-<x.y>` |
| 页数 | 解析器页数，与 `pypdf` trailer `/Count` 交叉校验 |
| 加密 | 打开时抛 `PDFPasswordIncorrect` 或 `is_encrypted` 为真，直接判 `quarantine` |
| 损坏 | 任一项解析失败且无法定位到具体页，判 `quarantine` |

`profile` 的检测规则：

| 字段 | 判定 |
| --- | --- |
| `text_layer_status` | 抽样 5 页，`native` 若平均每页字符数 ≥ 500，`mixed` 若部分页为 0，`image_only` 若全部 < 40 |
| `layout_profile` | 抽样页的 `x0` 直方图，中部 20% 带宽内字符密度 < 5% 且两侧各有 ≥ 25% 字符密度判 `two_column`，否则 `single_column` |
| `ocr_required` | `image_only` 时为 `true`，v1 直接判 `quarantine`，因为不实现 OCR |
| `language` | 统计拉丁字母与 CJK 字符比例，只区分 `en`、`zh`、`mixed`，记录不确定性 |
| `risk_flags` | `figure_dense`（图 > 每 2 页 1 个）、`formula_dense`（每页数学符号行 ≥ 5）、`table_dense` |

### 6.2 阶段 2 渲染

逐页 `pypdfium2` 按 `render.dpi = 150` 渲 RGB，存 `pages/page-0001.png`。`rotate` 非 0 时先归零再渲染，同时把归零后的 `width_pt` / `height_pt` 写进 `manifest.pages.geometry`。

渲染参数固定，不允许按页自适应 dpi。像素换算统一用 `px = pt / 72 * dpi`。

### 6.3 阶段 3 对象抽取

`pdfplumber` 逐页取四类对象：`page.chars`（含 `x0` `top` `x1` `bottom` `fontname` `size` `upright`）、`page.images`、`page.lines` / `page.rects` / `page.curves`。

每个字符转成内部 span 记录，按 `span-<page>-<seq>` 编号，序号按 `top` 再 `x0` 递增。`source` 固定 `native`，`confidence` 固定 `1.0`。

`upright` 为假的字符单独标记 `rotated_char`，本页记 `rotated_text` 警告，参与排序但置信度打折。

### 6.4 阶段 4 聚行

按页聚行，两个字符归为同一行需满足 `y` 重叠比 ≥ 0.5（`overlap / min(height)`）。行内按 `x0` 升序，相邻字符间距 > `0.3 * size` 时插一个空格。

行记录：`x0, top, x1, bottom, size, bold, italic, chars[]`。`bold` 判定为字体名含 `Bold` 或字重标记，`italic` 同理，都允许为 `null`（无法判定）。

### 6.5 阶段 5 分栏与区域

对每页的行按 `x0` 与 `x1` 建 64 桶直方图，找“空档”：连续 ≥ 3 个桶的占用率低于 5%。判定顺序：

1. 存在宽度 ≥ 4% 页宽、位置在页面横向 30% 到 70% 区间的空档，判双栏，取该空档为栏间带。
2. 若一行的 `x1 - x0` > 0.8 × 页宽，或该行横跨栏间带，判跨栏块，标 `cross_column`，优先级高于栏内顺序。
3. 其余行按 `x0` 与栏间带的关系分到左栏或右栏。

区域类型枚举：`body` `header` `footer` `figure_region` `table_region` `caption` `equation_region` `reference_region`。

每页产出 `page_order_confidence`：

```text
col_conf  = 1.00 单栏 | 0.95 双栏且空档覆盖 ≥ 90% 页高 | 0.70 双栏但空档不连续
flow_conf = 1 - 0.10 * min(3, 跨栏块数量)
page_order_confidence = round(0.6 * col_conf + 0.4 * flow_conf, 2)
```

低于 0.75 的页写进 `quality.page_warnings`。

### 6.6 阶段 6 页眉页脚剔除

三组信号同时满足才剔除：

1. 行位于页面上下 8% 带内。
2. 该行文本在 ≥ 60% 页面的同位置带内重复出现，或匹配页码正则 `^\d{1,4}$`、`^[ivxlcdm]{1,8}$`、`^(Page|P\.)\s*\d+$`。
3. 字号与本页正文中位数相差 ≥ 1.5pt（`header_footer_size_delta_pt`）。

剔除结果不进入 units，但计入 `quality.metrics.header_footer_removed_lines`，并保留在 `debug/lines.jsonl`（`--debug` 时生成）。

### 6.7 阶段 7 阅读顺序与行角色

排序键：`(page, region_priority, column_index, top, x0)`。`region_priority` 保证跨栏块排在它覆盖的栏内正文之前：若跨栏块的 `top` 小于本栏后续正文首行的 `top`，则排在前面。

排序完成后给每一行打 `line_role`。角色判定只用行级特征，必须在切段之前完成，因为切段要依赖角色决定哪些行不参与合并。

`region_type` 是区域级判断（见 6.5），`line_role` 是行级判断，两者不能互相替代：前者决定排版归属，后者决定文字性质。

| 角色 | 判定 |
| --- | --- |
| `caption` | 匹配 `^(Fig(ure)?|Scheme|Table)\s*\.?\s*(\d+|[IVX]+)\b` |
| `equation` | 数学符号密度 ≥ 3 个，或字体名含 `CMMI` `CMSY` `Symbol` `Math` |
| `reference_entry` | 位于 `reference_region` 内，且以 `[<n>]`、`<n>.` 或 `[<n>,` 开头 |
| `heading` | `heading_score ≥ 0.80`，算法见下表 |
| `body` | 其余 |

`heading_score` 由四个证据源加权求和：

| 证据 | 权重 | 判定 |
| --- | --- | --- |
| 书签命中 | 0.40 | `pypdf` 的 `/Outlines` 里有标题文本与本行相似度 ≥ 0.9 的项 |
| 编号 | 0.25 | 匹配 `^\s*(\d+(\.\d+)*|[IVX]+\.)\s+\S`，层级取编号深度 |
| 字号 | 0.20 | `size / 全文中位字号`，比值映射到 `0..0.20` |
| 版式孤立 | 0.15 | 粗体、短于 15 词、不以句号结尾、上下间距 ≥ 1.6 倍行距，四项命中数 × 0.0375 |

分档：`≥ 0.80` 判 `heading`，`0.50 到 0.80` 判 `heading_candidate`（并入正文，不建章节，计入 `heading_candidate_count`），`< 0.50` 判 `body`。

跨页段落只在 6.8 合并，阅读顺序本身不跨页。

### 6.8 阶段 8 切段与连字符

相邻两行合并为同一段，需同时满足：

| 条件 | 阈值 |
| --- | --- |
| 两行 `line_role` 都是 `body` | 必须 |
| 同栏、同一 `region_type` | 必须 |
| 字号差异 | ≤ 0.5pt（`merge_size_delta_pt`） |
| 基线距离 | ≤ 1.3 倍本页基线距离中位数（`line_spacing_max_factor`） |
| 上一行为满行 | `x1 > 栏右界 - 1.5 * size`（`fill_line_tolerance_em`） |
| 当前行为缩进行 | `x0 > 栏左界 + 0.5 * size`（`indent_min_em`） |

缩进与满行冲突时，缩进优先。`line_role` 不是 `body` 的行一律独占一个单元，不与任何行合并。

跨页合并条件全部满足才做，并打 `cross_page`：上一页最后一段末行不满、下一页首段无缩进、字号与栏位一致、两页 `region_type` 都是 `body`、两行 `line_role` 都是 `body`。

连字符修复：上一行以 `-` 结尾且下一行首字符为小写字母，则删掉连字符直接拼接，打 `hyphen_joined`。原文保留在 `text_original` 的断行形态。

空段（`chars == 0`）不生成单元。

`confidence` 计算：以 1.0 起按命中项扣分，下限 0.30。

| 情形 | 扣分 |
| --- | --- |
| 缩进与满行信号冲突 | 0.15 |
| 基线距离落在 1.15 到 1.3 倍中位数的模糊区间 | 0.10 |
| 跨页合并 | 0.10 |
| 所在页 `page_order_confidence < 0.85` | 0.15 |
| 段内字号不一致 | 0.15 |

### 6.9 阶段 9 章节树组装

本阶段只做定档与建树，`heading_score` 已在 6.7 算完。

层级来源：编号深度优先，字号聚类作为补充。两者冲突时以字号为准，并写 `warnings`。无编号标题的 `section_id` 用 `sec-u-<unit_id 去掉前缀>`。

树组装按阅读顺序用栈压入：遇到 `level` 小于等于栈顶的标题就弹栈，直到找到父节点。

`front_matter` 的识别规则：

| 字段 | 规则 |
| --- | --- |
| `title_unit_id` | 第 1 页字号最大的行，5 到 30 词，不以句号结尾，不含 `Abstract` |
| `authors_unit_id` | 紧跟 title 的行，含逗号与至少两个专有名词，可含上标或邮箱符号 |
| `abstract_unit_ids` | `Abstract` 标题之后的连续 `body` 单元，直到遇见下一个 `heading` 或 `Keywords` |
| `keywords_unit_id` | 匹配 `^(Keywords|KEY WORDS)` 开头的行 |

`back_matter`：从匹配 `^(\d+\.?\s*)?(References|Bibliography)$` 的标题开始到文末，区域标 `reference_region`，每条 `reference_entry` 的起始是匹配 `^\[?\d+\]?[\.\)]?\s` 且满足悬挂缩进的行，生成 `ref-<seq>`。

### 6.10 阶段 10 图表与公式

区域来源按顺序尝试，成功即停：

1. `page.images` 的 bbox。垂直方向间距 < 12pt 且水平重叠 > 30% 的多个对象合并为一个区域。
2. 矢量簇：`lines` / `rects` / `curves` 的 bbox 并集，要求簇内对象数 ≥ 5 且包围面积 ≥ 页面面积 4%。
3. 版面空白：正文字块之间出现高度 ≥ 60pt 且被正文四面包围的空白带，作为低置信候选。

裁剪：区域外扩 4pt，按 `crop_dpi = 200` 渲染，存 `figures/<figure_id>.png`。

图注配对：实现按同页几何候选配对。图像对象生成的 `fig-NN` 仅是 artifact 内部序号，不能与论文打印的图号直接比较。候选图注需满足标签正则、同页、水平重叠和垂直距离条件；多个候选按垂直距离优先、水平重叠次优先进行一对一匹配。

| 条件 | 阈值 |
| --- | --- |
| 行文本正则 | `^(Fig(ure)?|Scheme|Table)\s*\.?\s*(\d+|[IVX]+)\b` |
| 垂直距离 | < 15% 页高 |
| 水平重叠 | > 50% 区域宽度 |
| 中间无正文行 | 必须 |
| 标签数字与区域标签一致 | 必须 |

配对成功则 `caption_unit_id` 指向该图注单元，图注单元的 `kind` 从 `paragraph` 改为 `caption`。失败则 `caption_unit_id: null`，图注单元打 `caption_unlinked`。

正文提及：在单元文本里搜 `Fig(ure)?\.?\s*(\d+)`、`Table\s*(\d+)`，命中即填 `mentioned_by`，去重后按阅读顺序排序。

公式：行内出现 `∑ ∫ √ ± ≤ ≥ ≈ → ∂ ∞ α β γ δ θ λ μ σ ω` 等符号密度 ≥ 3 个，或字体名含 `CMMI` `CMSY` `Symbol` `Math`，则该行所在单元打 `has_math`，并生成 `eq-<seq>` 裁剪，`extraction_mode: line_crop`。裁剪失败时单元仍打 `has_math`，但不产出资产，计入 `equation_crop_failure_count`。v1 不产出 LaTeX，`capabilities.latex` 恒为 `false`。

表格：即使能从 `rects` 的水平与垂直长条认出网格，也只做整区域截图，不做单元格结构化，单元打 `table_image_only`。

### 6.11 阶段 11 编号、overrides 与落盘

顺序固定为：先按阅读顺序分配全部 id，再应用 `overrides.json`，最后写产物。overrides 不得改变已有 id。

写盘顺序：`manifest.json` → `pages/` → `units/` → `units.jsonl` → `outline.json` → `figures/` → `quality.json` → `paper.md` → `runs/<run_id>/run.json`。`manifest.json` 最后回写一次，把 `counts` 与 `agent_ready` 填成终值。

## 七、默认参数

全部放在 `params.py` 的单一 dataclass 里，并参与 `config_hash` 计算。改阈值只改这里，正文出现的数值都只是引用。

| 参数 | 默认值 | 用途 |
| --- | --- | --- |
| `render_dpi` | 150 | 整页渲染 |
| `crop_dpi` | 200 | 图表与公式裁剪 |
| `profile_sample_pages` | 5 | profile 抽样页数 |
| `profile_native_chars_per_page` | 500 | 判 `native` 的每页字符下限 |
| `profile_image_only_chars_per_page` | 40 | 判 `image_only` 的每页字符上限 |
| `line_y_overlap_min` | 0.5 | 聚行 |
| `word_space_em` | 0.3 | 行内插空格 |
| `column_hist_bins` | 64 | 分栏直方图 |
| `column_gutter_min_bins` | 3 | 栏间带最少连续空桶 |
| `column_gutter_min_width_ratio` | 0.04 | 栏间带最小宽度 |
| `column_gutter_occupancy_max` | 0.05 | 栏间带最大占用 |
| `cross_column_width_ratio` | 0.8 | 跨栏块判定 |
| `header_footer_band` | 0.08 | 页眉页脚带 |
| `header_footer_repeat_min` | 0.6 | 页眉页脚重复率 |
| `header_footer_size_delta_pt` | 1.5 | 页眉页脚字号差 |
| `merge_size_delta_pt` | 0.5 | 同段字号差上限 |
| `line_spacing_max_factor` | 1.3 | 同段基线距离上限 |
| `indent_min_em` | 0.5 | 缩进判定 |
| `fill_line_tolerance_em` | 1.5 | 满行判定 |
| `heading_threshold_accept` | 0.80 | 标题定档 |
| `heading_threshold_candidate` | 0.50 | 候选标题定档 |
| `heading_candidate_count_max` | 2 | 候选标题软门禁上限 |
| `figure_pad_pt` | 4.0 | 裁剪外扩 |
| `figure_merge_gap_pt` | 12.0 | 多对象合并 |
| `vector_cluster_min_objects` | 5 | 矢量簇最少对象数 |
| `vector_cluster_min_area_ratio` | 0.04 | 矢量簇最小面积占比 |
| `blank_region_min_height_pt` | 60.0 | 空白候选最小高度 |
| `caption_vertical_max_ratio` | 0.15 | 图注垂直距离 |
| `caption_horizontal_overlap_min` | 0.5 | 图注水平重叠 |
| `min_chars_per_page` | 40 | 空页判定 |
| `min_total_chars` | 500 | 全文可用字符下限 |
| `confidence_low` | 0.6 | 低置信标记 |
| `suspicious_chars_min` | 120 | 过短段 |
| `suspicious_chars_max` | 3000 | 过长段 |
| `tokens_per_char` | 0.25 | 预算估算，即 `chars / 4` |
| `garble_ratio_soft` | 0.005 | 乱码软门禁 |
| `caption_link_rate_soft` | 0.70 | 图注关联率软门禁 |
| `page_order_confidence_soft` | 0.75 | 阅读顺序软门禁 |

## 八、质量门禁

### 8.1 指标定义

| 指标 | 算法 |
| --- | --- |
| `page_parse_success_rate` | 字符数 ≥ `min_chars_per_page` 的页数 / 总页数 |
| `pages_with_native_text_ratio` | 同上，但要求来源为原生文本 |
| `garble_ratio` | （U+FFFD + U+FFFE + 私用区 U+E000..U+F8FF 字符数）/ `total_chars` |
| `hyphen_join_count` | 打 `hyphen_joined` 的单元数 |
| `suspicious_unit_ids` | `chars < suspicious_chars_min` 或 `chars > suspicious_chars_max` 的段落单元 |
| `low_confidence_unit_ids` | `confidence < confidence_low` |
| `caption_link_rate` | 配对成功的图表数 / 图表总数，无图表时为 1.0 |
| `equation_unit_count` | 打 `has_math` 的单元数，信息项，不参与门禁 |
| `equation_crop_failure_count` | 打 `has_math` 但未生成 `eq-*` 裁剪的单元数 |
| `cross_page_paragraph_count` | 打 `cross_page` 的单元数 |
| `heading_candidate_count` | 判为候选标题的行数，信息项 |
| `overrides_applied` | 是否应用过 `overrides.json`，信息项 |
| `page_count_conflict` | 解析器页数与 trailer `/Count` 不一致 |

### 8.2 硬门禁

任一命中即 `agent_ready: quarantine`，禁止 agent 读取正文：

| 代码 | 条件 |
| --- | --- |
| `page_parse_incomplete` | `page_parse_success_rate < 1.0` |
| `no_usable_text` | `total_chars < min_total_chars` |
| `unit_without_bbox` | 存在 `bbox_list` 为空的正文单元 |
| `encrypted_source` | 源文件加密 |
| `unsupported_scan` | `profile.ocr_required` 为 `true`，v1 不实现 OCR |
| `corrupt_source` | 无法定位损坏页的解析失败 |

### 8.3 软门禁

任一命中即 `agent_ready: degraded`，可读但必须声明：

| 代码 | 条件 |
| --- | --- |
| `garble_ratio_high` | `garble_ratio > garble_ratio_soft`（0.005） |
| `reading_order_low_confidence` | 存在 `page_order_confidence < page_order_confidence_soft`（0.75）的页 |
| `caption_link_low` | `caption_link_rate < caption_link_rate_soft`（0.70） |
| `equation_crop_failed` | `equation_crop_failure_count > 0` |
| `table_image_only` | 存在表格且无结构化 |
| `suspicious_units` | `suspicious_unit_ids` 非空 |
| `heading_candidates` | `heading_candidate_count > 2` |

以上都不命中则为 `ok`。`degradation_notice` 按命中项模板生成，英文，单行，不超过 160 字符。`equation_unit_count` 与 `overrides_applied` 只进 `metrics`，不参与门禁判定。

### 8.4 阈值校准

第八节的门禁阈值（`garble_ratio_soft`、`caption_link_rate_soft`、`page_order_confidence_soft`、`heading_candidate_count_max`、`suspicious_chars_min`、`suspicious_chars_max`）都是初始猜测，未验证。校准方式：在第十三节的样本集上人工标注后重算，把实测值与结论写回本节，并标注测量日期。在完成校准前，任何“达标”说法都不成立。

## 九、`paper.md` 投影

`paper.md` 是 `units.jsonl` 的投影，不存任何独有信息。文件第一行必须是：

```markdown
<!-- generated from units.jsonl by pdf-pipeline-v1, do not edit -->
```

投影规则：

| 单元 kind | 输出 |
| --- | --- |
| `title` | `# <text>` |
| `heading` | `{"#" * min(level+1, 6)} <text>` |
| `abstract` | 保留原文段落 |
| `paragraph` | 保留 `text_normalized`，段间空行 |
| `caption` | `**<label>.** <text>` |
| `figure` | `![<label>](figures/<id>.png)` 后接图注单元 |
| `table` | 同上，前缀 `**<label>.**` |
| `equation` | `<!-- equation unresolved, see figures/<id>.png -->` 加图片引用 |
| `reference_entry` | `- <ref_id> <text>` |

每个单元前插锚点，格式见 11.2。不得插入目录、不得插入统计信息、不得改写文本。

`pdfdoc rebuild <paper_id>` 从 `units/` 与 `outline.json` 重新生成 `paper.md`，生成结果必须与 `ingest` 时一致；不一致视为 bug。

## 十、命令行契约

| 子命令 | 用法 | 行为 |
| --- | --- | --- |
| `ingest` | `pdfdoc ingest <pdf> [--out artifacts] [--force] [--debug]` | 跑完整管线 |
| `rebuild` | `pdfdoc rebuild <paper_id>` | 由 units 重建 `paper.md` |
| `outline` | `pdfdoc outline <paper_id>` | 打印章节树，附每节单元数 |
| `units` | `pdfdoc units <paper_id> [--section <id>] [--kind <k>]` | 打印单元索引行 |
| `read` | `pdfdoc read <paper_id> [--units a..b] [--section id] [--with-figures] [--budget N]` | 输出带锚点的可读片段 |
| `figure` | `pdfdoc figure <paper_id> <figure_id>` | 打印图表元信息与资产路径 |
| `doctor` | `pdfdoc doctor <paper_id>` | 打印 `quality.json` 摘要与门禁结论 |
| `verify` | `pdfdoc verify <notes_dir>` | 校验引文与覆盖率 |

通用规则：

1. 每个子命令在读取前重算 `source.pdf` 的 SHA-256，与 `paper_id` 不符直接报错退出。
2. 输出到 stdout 的是给 agent 的正文，日志一律走 stderr。
3. 退出码：`0` 成功，`1` 校验未通过，`2` 用法错误，`3` 产物不可用（`quarantine` 或产物缺失），`4` 内部错误。

`doctor`、`outline`、`units`、`read` 在 `agent_ready == "quarantine"` 时以退出码 `3` 结束，只输出门禁原因，不输出正文。

`read` 的预算行为：按阅读顺序累加 `ceil(chars * 0.25)` 估算 token，超出 `--budget` 即停，返回内容末尾附一行 JSON 说明：

```json
{"truncated":["p-0050","p-0051"],"budget_used":5780}
```

绝不静默截断。

## 十一、与阅读 agent 的通信协议

### 11.1 读取序列

固定四步，一步都不许跳：

1. 读 `manifest.json`，确认 `contract_version`、`agent_ready`、`capabilities`。
2. 读 `outline.json`，或 `pdfdoc outline`，规划要读哪些章节。
3. 读 `units.jsonl` 或 `pdfdoc units --section`，确定阅读顺序与范围。
4. 逐单元读 `units/<unit_id>.json`，或者用 `pdfdoc read` 批量装进来。

`agent_ready == "quarantine"` 时只允许读 `manifest.json` 与 `quality.json`，不允许读正文。

### 11.2 锚点语法

```text
anchor := "<!-- unit:" unit_id " page:" page_start " section:" section_id " kind:" kind " -->"
```

`section_id` 缺失时写 `none`。锚点必须能用单条正则匹配，不得使用 markdown 标题作为锚点。`paper.md` 里的锚点与 `pdfdoc read` 输出的锚点格式完全一致。

### 11.3 agent 的义务

产物只提供事实，义务写在这里，实现 `verify` 时按此判定：

| 义务 | 可检查点 |
| --- | --- |
| 每条断言必须引用至少一个 `unit_id` | `evidence.jsonl` 字段完整性 |
| 引文必须能在该单元文本中定位 | `verify` 的引文匹配 |
| 声明的页码必须在单元 `page_range` 内 | `verify` 的页码校验 |
| `low_confidence` 单元不得用于结构归纳 | 结构断言里不得出现该 unit |
| `table_image_only` 只能描述为“图中可见” | 人工抽查，不自动判定 |
| 降级声明必须原文引用 `degradation_notice` | `reading.md` 首部包含该字符串 |
| 被跳过的章节必须写原因 | `skipped.json` 覆盖 `outline` 缺项 |

### 11.4 写回格式

agent 只写自己的目录：

```text
notes/<paper_id>/<run_id>/
├── outline.md
├── reading.md
├── evidence.jsonl
├── skipped.json
└── figures_used.json
```

`evidence.jsonl` 一行：

```json
{"note_id":"n-017","unit_ids":["p-0042"],"page":4,"claim":"InSe FET reaches ballistic transport below 20 nm","quote":"an ultrashort channel, Ohmic contact, ballistic transport","visual_basis":false}
```

`skipped.json`：

```json
{"skipped":[{"section_id":"sec-5","reason":"section describes simulation methods only"}]}
```

### 11.5 校验算法

`pdfdoc verify <notes_dir>` 依次执行：

1. **归一化**。引文与单元文本都做：NFKC、Unicode 空白折叠为单空格、`-` 加换行合并、去 markdown 标记、去首尾空白。大小写不折叠，因为专有名词敏感。
2. **精确定位**。归一化后子串查找，命中记 `exact`，并回填 `char_span`。
3. **模糊回退**。失败则按词切分，求最长连续公共词序列，覆盖率 ≥ 0.85 记 `fuzzy` 并记 `score`，否则记 `rejected`。
4. **长度下限**。`quote` 归一化后少于 8 个词直接 `rejected`，不进入模糊匹配。
5. **页码校验**。`page` 不在单元的 `page_range` 内则 `rejected`。
6. **覆盖率检查**。`outline.json` 里的每个 `section_id`，必须至少有一条 `evidence` 记录落在该章节的单元上，或出现在 `skipped.json` 里，否则记 `uncovered_sections`。
7. **降级声明检查**。`agent_ready != "ok"` 时，`reading.md` 前 200 字符内必须包含 `degradation_notice` 原文。

输出：

```json
{"total":37,"verified":35,"fuzzy":2,"rejected":[{"note_id":"n-024","unit_id":"p-0051","reason":"quote_not_found","best_score":0.62}],"uncovered_sections":[],"notice_present":true}
```

任一 `rejected` 非空，或 `uncovered_sections` 非空，或 `notice_present` 为假，退出码 `1`。

### 11.6 一次完整交互

```text
agent  → pdfdoc doctor p_9f2c1a4b7e30
host   ← agent_ready=degraded, caption_link_rate=0.60, 1 suspicious unit

agent  → pdfdoc outline p_9f2c1a4b7e30
host   ← sec-1 到 sec-6，第 2 节 14 单元

agent  → pdfdoc read p_9f2c1a4b7e30 --section sec-2 --with-figures --budget 6000
host   ← 锚点片段 + {"truncated":["p-0050"],"budget_used":5780}

agent  → pdfdoc figure p_9f2c1a4b7e30 fig-02
host   ← asset=figures/fig-02.png, caption_unit_id=p-0061, warnings=[multi_panel]

agent  → 写 notes/p_9f2c1a4b7e30/r_20261021T0900/

agent  → pdfdoc verify notes/p_9f2c1a4b7e30/r_20261021T0900
host   ← rejected=[n-024], exit 1

agent  → 修正后重跑 verify
host   ← verified=35, uncovered_sections=[], exit 0
```

## 十二、实现顺序

每步都能单独验收，未通过不进下一步。

| 步 | 内容 | 验收 |
| --- | --- | --- |
| 1 | `schema.py`、`params.py`、`emit.py` 的原子落盘 | 单元测试能写出并读回全部 schema，字段顺序稳定 |
| 2 | 接收与 `manifest.json` | 4 篇都能算出哈希与页数，两路页数一致 |
| 3 | `render.py` | PNG 数等于页数，150dpi 下标题可辨认 |
| 4 | `extract.py` 与 `layout.py` 的聚行、分栏 | `--debug` 输出的 `lines.jsonl` 人工看顺序正确 |
| 5 | `segment.py` | 段落数与肉眼估计相差 < 15%，`garble_ratio < 0.001` |
| 6 | `outline.py` | 章节名与 PDF 目录基本一致，`heading_candidate` 数量可控 |
| 7 | `figures.py` | `caption_link_rate ≥ 0.80` |
| 8 | `quality.py` 与 `emit.py` 的 `paper.md` | 坏样本能触发 `degraded`，`rebuild` 结果与 `ingest` 一致 |
| 9 | `protocol.py` 与 `verify.py` | 假引用被拒绝，退出码为 1 |

第 4、5 步占全部工作量的一半左右，先在这 4 篇上调稳，再谈泛化。

## 十三、测试与样本

### 13.1 样本与关注点

| 样本 | 关注点 |
| --- | --- |
| `papers/Adv Funct Materials - 2024 - Li - Recent Experimental Breakthroughs on 2D Trans.pdf` | 双栏、图注密集、含大量公式行 |
| `papers/Adv Funct Materials - 2024 - Zhang - Reducing Atomic Defects in 2D Transition M.pdf` | 大图、跨栏图、参考文献密集 |
| `papers/Advanced Materials - 2023 - Feng - Two-Dimensional Oxide Crystals for Device Ap.pdf` | 版面差异、页眉页脚模式变化 |
| `papers/Review of Materials Research_2025.pdf` | 长文（约 44 页，字节探测估计）、图表多、需检查长文性能 |

已有同名 `.txt` 是旧抽取器的结果，只能当“错误长什么样”的对照，不得当基准真值。它的典型缺陷：U+FFFE 坏字符 194 个、行尾断词未合并、图注被切成两段。实现的产物不允许出现这三类问题。

### 13.2 单元测试

| 测试 | 断言 |
| --- | --- |
| `test_schema_roundtrip` | 每个 dataclass 序列化再反序列化后相等 |
| `test_id_stability` | 同一输入跑两次，全部 id 与顺序一致 |
| `test_line_grouping` | 构造三行两列的字符集，聚出正确的行 |
| `test_column_detection` | 构造双栏与单栏页，判定正确 |
| `test_header_footer` | 构造重复页眉与页码，被剔除且计数正确 |
| `test_segment_indent` | 构造缩进段落与满行段落，切分正确 |
| `test_hyphen_join` | 行尾连字符合并，`text_original` 保留断行 |
| `test_bbox_present` | 所有正文单元都有非空 `bbox_list` |
| `test_gate_hard` | 无文本样本判 `quarantine` |
| `test_gate_soft` | 乱码样本判 `degraded` |
| `test_verify_reject` | 假引用退出码 1，真引用退出码 0 |
| `test_budget_truncation` | 预算不足时返回 `truncated` 且内容顺序不变 |

### 13.3 验收指标

| 指标 | 目标 | 硬门禁 |
| --- | --- | --- |
| `page_parse_success_rate` | 1.0 | 必须 1.0 |
| `garble_ratio` | < 0.001 | > 0.005 触发降级 |
| 段落边界 F1 | ≥ 0.92 | 无 |
| 阅读顺序 pairwise 准确率 | ≥ 0.97 | < 0.90 的页触发降级 |
| `caption_link_rate` | ≥ 0.85 | < 0.70 触发降级 |
| 带 bbox 单元占比 | 1.0 | 必须 1.0 |
| 同输入重跑一致性 | 全部一致 | 必须一致 |

段落边界与阅读顺序需要人工标注，每篇标 40 个单元、8 个图、10 组顺序即可算 F1。标注前，这些目标值都是未验证的估计。

预期成本同样未验证，实现后按实测填回：12 页双栏论文单次 `ingest` 约 1 到 3 秒（纯 CPU，无模型），44 页长文约 10 到 20 秒。产物体积约为源文件的 1.5 到 2 倍，其中页图占主要部分，所以 `artifacts/` 必须忽略提交。

### 13.4 反例测试

必须人工构造并跑通以下样本，用来证明门禁真的会触发：

| 反例 | 构造方式 | 期望 |
| --- | --- | --- |
| 无文本 | 全白 PDF | `no_usable_text`，`quarantine` |
| 扫描件 | 把整页文字栅格化成图片 | `unsupported_scan`，`quarantine` |
| 加密 | 加密码的 PDF | `encrypted_source`，`quarantine` |
| 编码缺陷 | 把文本层字符改成 U+FFFE | `garble_ratio_high`，`degraded` |
| 无图注 | 删掉图注行 | `caption_link_low`，`degraded` |
| 假引用 | `evidence.jsonl` 写一句原文没有的话 | `verify` 拒绝，退出码 1 |

## 十四、编码规范

| 项 | 要求 |
| --- | --- |
| 注释与日志 | 美式英文，写“为什么”不写“做了什么” |
| 文档注释 | 第三人称单数，如 `Parses the page and returns ordered lines.` |
| 类型标注 | 全部函数必须有参数与返回类型标注 |
| 数据结构 | `dataclass`，不用裸 dict 传递中间结果 |
| 全局状态 | 禁止。参数从 `Params` 显式传入 |
| 日志 | `logging` 到 stderr，`--debug` 开 `DEBUG`，默认 `INFO` |
| 异常 | 库代码抛带上下文的异常，`cli.py` 统一转成退出码 |
| 依赖 | 只用第二节列出的库，新增依赖必须写进本文件 |
| 测试 | `pytest`，不联网，样本小于 1MB 的放 `tests/fixtures/`，大样本按路径读取 |

不要做的事：不要写多后端适配层，不要写插件注册表，不要让管线接受任意配置对象，不要为了“以后可能用到”预留参数。

## 十五、已知限制

| 限制 | 影响 | 处理 |
| --- | --- | --- |
| 不实现 OCR | 扫描件完全不可用 | `ocr_required` 为真时判 `unsupported_scan` |
| 不产出 LaTeX | 公式只能看图 | 打 `has_math` 并给裁剪 |
| 不做表格结构化 | 复杂表格只能看图 | 打 `table_image_only` |
| 规则基于本工作区 4 篇论文调参 | 对其他出版社泛化未知，未验证 | 新样本先跑 `doctor` 看门禁 |
| 多面板图不拆分 | 描述粒度粗 | 打 `multi_panel` |
| 双栏顺序靠直方图 | 特殊版式可能错序 | 低置信页进 `page_warnings` |
| 阈值未经标注校准 | 第八节阈值是估计 | 见 8.4 |

## 十六、待办

- [ ] 对 4 篇样本跑通第 1 到 5 步，记录页数、段落数、`garble_ratio`、耗时
- [ ] 人工标注 1 篇的段落边界、图注配对、阅读顺序，算出 F1
- [ ] 按标注结果校准 8.4 的阈值，并把实测值写回本篇
- [ ] 建 `tests/fixtures/` 的 6 个反例样本
- [ ] 决定是否引入方案 C 的按需 `crop`（`assets/crops/`），当前只做图表裁剪
- [ ] 在 `.gitignore` 确认 `artifacts/` 已忽略

## 十七、关联文档

- [论文阅读辅助程序设计](1-paper-reading-agent-design.md)
