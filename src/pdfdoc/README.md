# `pdfdoc` PDF 处理层

> - 来源：[原始 PDF 处理层设计](../../docs/2-raw-pdf-processing-layer-design.md)、当前 `src/pdfdoc/` 代码、四篇样本 PDF 实测
> - 时间：2026-10-24
> - 性质：当前实现索引与接口说明
> - 关联：[处理层设计文档](../../docs/2-raw-pdf-processing-layer-design.md)、[项目总设计](../../docs/1-paper-reading-agent-design.md)、[`pyproject.toml`](../../pyproject.toml)
> - 时效：适用于当前未发布版本 `pdf-pipeline-v1`；代码接口或产物 schema 变化后必须同步更新

## 0. 当前结论

`pdfdoc` 已经提供一条可运行的确定性 PDF 处理管线：接收 PDF、渲染页面、抽取原生文本、生成带 bbox 的单元、裁剪部分图像区域、写出结构化 artifact，并提供读取、重建和引文校验 CLI。

当前实现已在工作区 4 篇 PDF 上完成端到端运行。当前仍是基础版本：页眉页脚剔除、参考文献结构化、人工 overrides 和部分 CLI 参数尚未完整实现，样本通常会进入 `agent_ready: degraded`。图注配对已按同页几何邻近关系实现，重新 ingest 后会写入 `caption_unit_id`。

## 一、运行环境与入口

本节说明安装方式、依赖和可复制执行的最小命令。

### 1.1 环境

| 项目 | 当前要求 |
| --- | --- |
| Python | `>=3.11`，开发环境实测为 Python 3.13.7 |
| 构建 | `setuptools>=68` |
| PDF 文本与对象抽取 | `pdfplumber>=0.11` |
| PDF 渲染 | `pypdfium2>=4` |
| PDF 元数据与页数 | `pypdf>=5` |
| PNG 处理 | `Pillow>=10` |
| 测试 | `pytest>=8`，通过可选依赖 `test` 安装 |

安装当前包：

```powershell
python -m pip install -e ".[test]"
```

### 1.2 CLI 入口

`pyproject.toml` 将 `pdfdoc` 映射到 `pdfdoc.cli:main`。

```powershell
pdfdoc --help
pdfdoc ingest "papers\example.pdf" --out artifacts
```

所有需要读取已有 artifact 的命令默认从当前目录的 `artifacts/<paper_id>/` 读取。`ingest` 可以通过 `--out` 指定输出根目录，但当前其他子命令没有对应的 `--out` 参数，因此应从包含 `artifacts/` 的项目根目录执行。

## 二、代码结构

本节按数据流说明模块职责。模块之间使用普通函数和 dataclass 传递数据，没有插件层或多后端抽象。

```text
src/pdfdoc/
├── __init__.py    包版本标识
├── params.py      默认参数与配置哈希
├── schema.py      Span、Line、Unit 和 JSON 序列化
├── ingest.py      一次 ingest 的总编排、指纹和 staging
├── render.py      整页渲染与区域裁剪
├── extract.py     pdfplumber 字符和对象抽取、字符聚行
├── layout.py      分栏、基础区域过滤、行角色和标题评分
├── segment.py     文本归一化、段落切分、连字符修复
├── outline.py     标题转章节树
├── figures.py     图片/矢量区域裁剪和图表索引
├── quality.py     指标、硬门禁和软门禁
├── emit.py        JSON、JSONL、paper.md 和 rebuild
├── overrides.py   人工修正模块，占位实现
├── protocol.py    artifact 读取和预算截断
├── verify.py      evidence.jsonl 引文校验
└── cli.py         argparse 子命令和退出码
```

### 2.1 主数据流

```text
papers/<input>.pdf
  -> ingest.ingest
  -> source.pdf + manifest.json
  -> render.render_pages
  -> pages/page-*.png
  -> extract.extract_pages + group_lines
  -> layout.classify_lines
  -> segment.build_units
  -> outline.make_outline
  -> figures.extract_figures
  -> quality.assess
  -> emit.emit
  -> artifact root
```

`ingest()` 将构建过程写到 `artifacts/.staging/`。成功后整体移动到 `artifacts/<paper_id>/`。已存在目标且传入 `--force` 时，旧目录会先移动到 `artifacts/.trash/<timestamp>/`。

## 三、核心 Python 接口

本节记录当前代码实际提供的函数签名。新增调用方应优先复用这些函数，不要在 CLI 外重新实现一套 PDF 抽取逻辑。

### 3.1 管线入口

```python
from pathlib import Path
from pdfdoc.ingest import ingest

artifact_root = ingest(
    Path("papers/example.pdf"),
    Path("artifacts"),
    force=False,
    debug=False,
)
```

接口：

```python
def ingest(
    pdf_path: Path,
    out_root: Path,
    force: bool = False,
    debug: bool = False,
    params: Params | None = None,
) -> Path:
    ...
```

返回最终 artifact 根目录。失败时会尽量把 staging 目录移动到 `.failed/` 后重新抛出异常。

### 3.2 参数

```python
from pdfdoc.params import Params

params = Params()
config_hash = params.hash()
```

`Params` 是冻结 dataclass。默认值集中在 [`params.py`](params.py)，包括渲染 DPI、聚行阈值、分栏阈值、段落阈值、裁剪参数和质量门禁阈值。修改阈值时应只修改此处，并重新检查 `config_hash` 对稳定性的影响。

### 3.3 中间数据结构

[`schema.py`](schema.py) 是当前字段定义的唯一代码来源。

#### `Span`

```json
{
  "span_id": "span-0001-0001",
  "page": 1,
  "text": "A",
  "bbox": [72.0, 90.0, 78.0, 101.0],
  "size": 9.0,
  "font": "Helvetica",
  "upright": true,
  "source": "native"
}
```

`bbox` 使用 `[x0, top, x1, bottom]`，单位为 pt，原点在左上角。

#### `Line`

`Line` 是聚行后的内存结构，包含页面号、文本、bbox、字号、字符列表、栏编号、区域、行角色、标题分数和排序置信度。

#### `Unit`

`Unit` 是写入 `units/<unit_id>.json` 的正文单元，核心字段如下：

```json
{
  "schema_version": "unit.v1",
  "unit_id": "p-0001",
  "kind": "paragraph",
  "section_id": null,
  "section_path": [],
  "page_range": [1, 1],
  "bbox_list": [
    {"page_id": "page-0001", "bbox": [72.0, 90.0, 286.0, 110.0]}
  ],
  "text_normalized": "Text extracted from the PDF.",
  "text_original": "Text extracted from the PDF.",
  "chars": 31,
  "flags": [],
  "confidence": 1.0,
  "provenance": {
    "kind": "native_text",
    "span_ids": ["span-0001-0001"],
    "line_count": 1
  },
  "prev": null,
  "next": "p-0002"
}
```

当前代码会生成的 `kind` 主要是 `paragraph`、`heading`、`caption` 和 `equation`。图表资产会写入 `figures/figures.jsonl`，但尚未作为完整的图表 `Unit` 追加到 `units.jsonl`。

## 四、artifact 目录与文件契约

一次成功的 ingest 产生以下结构：

```text
artifacts/
├── .failed/                    失败 staging，便于诊断
├── .staging/                  构建中的临时目录
├── .trash/                    --force 移出的旧 artifact
└── <paper_id>/
    ├── source.pdf
    ├── manifest.json
    ├── paper.md
    ├── outline.json
    ├── units.jsonl
    ├── units/
    │   └── p-0001.json
    ├── figures/
    │   ├── figures.jsonl
    │   └── fig-01.png
    ├── pages/
    │   └── page-0001.png
    ├── quality.json
    └── runs/
        └── r_initial/run.json
```

### 4.1 `manifest.json`

manifest 保存输入指纹、页面几何、渲染设置、能力开关、计数和质量状态。

```json
{
  "schema_version": "manifest.v1",
  "contract_version": "pdf-artifact.v1",
  "paper_id": "p_<sha256-prefix>",
  "source": {
    "file_name": "example.pdf",
    "path": "source.pdf",
    "media_type": "application/pdf",
    "sha256": "<sha256>",
    "byte_size": 123456,
    "pdf_version": "1.7",
    "encrypted": false
  },
  "coord_system": "pt_top_left",
  "agent_ready": "ok"
}
```

读取已有 artifact 的 CLI 会重新计算 `source.pdf` SHA-256。哈希不匹配时返回退出码 `3`，不会继续输出正文。

### 4.2 `units.jsonl` 与 `units/<id>.json`

`units.jsonl` 是规划索引，每行包含 `unit_id`、`kind`、章节、页码范围、字符数、flags、置信度和相邻单元。完整正文与证据在 `units/<unit_id>.json`。

当前保证：

- 单元按当前阅读顺序写出。
- 生成的正文单元带非空 `bbox_list`。
- `paper.md` 的锚点来自单元 ID、页码、章节和 kind。
- `text_original` 保留行级原文，`text_normalized` 用于读取和匹配。

### 4.3 `paper.md`

文件首行固定为：

```markdown
<!-- generated from units.jsonl by pdf-pipeline-v1, do not edit -->
```

每个单元前写入锚点：

```text
<!-- unit: p-0001 page: 1 section: none kind: paragraph -->
```

`paper.md` 是单元数据的投影，不应直接编辑。使用以下命令重建：

```powershell
pdfdoc rebuild p_<sha256-prefix>
```

当前 `rebuild` 已通过样本 hash 对比验证，重建结果与 ingest 时的 `paper.md` 一致。

### 4.4 `figures/figures.jsonl`

图像对象或矢量对象会被裁剪为 PNG，并记录：

```json
{
  "figure_id": "fig-01",
  "kind": "figure",
  "label": "Figure 1",
  "page_id": "page-0001",
  "bbox": [50.0, 100.0, 550.0, 400.0],
  "asset": "figures/fig-01.png",
  "asset_dpi": 200,
  "caption_unit_id": null,
  "extraction_mode": "image_object",
  "confidence": 0.86,
  "warnings": []
}
```

当前图表裁剪是可用的，但图注配对仍不稳定。样本实测中 `caption_link_rate` 为 `0.0`，因此质量状态会被降级。

## 五、CLI 接口

### 5.1 `ingest`

```powershell
pdfdoc ingest <pdf> [--out artifacts] [--force] [--debug]
```

运行完整管线。`--force` 不直接删除旧 artifact，而是先移动到 `.trash/`。

### 5.2 `doctor`

```powershell
pdfdoc doctor <paper_id>
```

输出 `quality.json`。如果 `agent_ready == quarantine`，返回退出码 `3`，不输出正文。

### 5.3 `outline`

```powershell
pdfdoc outline <paper_id>
```

输出 `outline.json`。当前章节树来自规则标题识别，书签交叉校验尚未接入。

### 5.4 `units`

```powershell
pdfdoc units <paper_id> [--kind <kind>]
```

逐行输出 `units.jsonl`，可按当前单元 kind 过滤。`--section` 参数尚未实现。

### 5.5 `read`

```powershell
pdfdoc read <paper_id> [--budget <N>]
```

按 `units.jsonl` 顺序输出带锚点的正文。预算估算为 `ceil(chars * 0.25)`。预算不足时追加：

```json
{"truncated":["p-0050"],"budget_used":5780}
```

当前 `--units`、`--section` 和 `--with-figures` 参数尚未实现。

### 5.6 `rebuild`

```powershell
pdfdoc rebuild <paper_id>
```

从现有 `units/` 和 `units.jsonl` 重建 `paper.md`。

### 5.7 `figure`

```powershell
pdfdoc figure <paper_id> <figure_id>
```

当前 CLI 实现查找 `figures/<figure_id>.json`，而 ingest 当前只写出 `figures.jsonl` 和 PNG 文件，因此该子命令尚未完成可用闭环。后续应改为从 `figures.jsonl` 查找记录，或按设计文档补写独立 JSON 元数据文件。

### 5.8 `verify`

```powershell
pdfdoc verify <notes_dir>
```

读取：

```text
<notes_dir>/evidence.jsonl
<notes_dir>/reading.md
```

当前会检查：

- `unit_ids` 对应的单元是否存在。
- `quote` 归一化后是否能在单元文本中精确定位。
- 精确匹配失败时，最长窗口相似度是否达到 `0.85`。
- 引文至少包含 8 个词。
- 声明页码是否位于单元 `page_range`。
- artifact 的 `degradation_notice` 是否出现在 `reading.md` 前 200 个字符内。

返回 JSON 摘要。存在拒绝项或缺少降级声明时返回退出码 `1`。假引用拒绝已在当前工作区实测通过。

## 六、质量状态与降级行为

`quality.py` 将结果分为：

| 状态 | 当前条件 |
| --- | --- |
| `ok` | 没有硬门禁或软门禁命中 |
| `degraded` | 命中乱码、可疑单元、低置信度、图注关联率低或页数冲突等软问题 |
| `quarantine` | 文本不可用、页解析不完整或源文件加密等硬问题 |

当前质量指标包括：

- 页面解析成功比例
- 原生文本页面比例
- 总字符数
- 乱码比例
- 连字符修复数量
- 段落数量和平均字符数
- 可疑单元 ID
- 低置信度单元 ID
- 图注关联率
- 公式单元数量
- 跨页段落数量
- 页数冲突

当前代码没有实现完整的页眉页脚重复检测，因此 `header_footer_removed_lines` 仍不能作为可靠的剔除统计使用。

## 七、测试与已验证行为

在当前环境中执行：

```powershell
python -m compileall -q src
pytest -q
```

当前测试结果：`3 passed`。已实测的行为：

| 行为 | 结果 |
| --- | --- |
| 四篇工作区 PDF ingest | 通过，均生成 artifact |
| 同输入重跑的 `units.jsonl`、`outline.json`、`quality.json` 稳定性 | 通过 |
| `paper.md` rebuild hash 一致 | 通过 |
| 正文单元 bbox 完整性 | 当前样本通过 |
| 假引用拒绝 | 通过，退出码 `1` |
| `source.pdf` 哈希漂移拒绝 | 已实现，需继续补充自动化测试 |

样本产物示例：

```text
artifacts/p_4aa1200a78a6/
```

`artifacts/` 已加入根目录 [`.gitignore`](../../.gitignore)，不应提交生成的页面图、裁剪图和 PDF 副本。

## 八、继续优化时的建议顺序

以下顺序优先解决会影响 agent 可信度的契约问题：

1. 修复 `figure` CLI，使其直接读取 `figures.jsonl`，并补齐图表单元与 `units.jsonl` 的关联。
2. 实现页眉页脚重复检测，确保剔除行不进入正文单元并进入 debug/quality 统计。
3. 根据四篇样本调优 `layout.py` 和 `segment.py`，减少逐行短单元，特别是双栏和字体混排页面。
4. 完成图注配对、正文图表提及和 `caption_link_rate` 的真实校准。
5. 实现 `overrides.json` 的合并、拆分、章节修正和图注修正。
6. 完成 `verify` 的章节覆盖率、`skipped.json` 检查和 `char_span` 回填。
7. 为无文本、扫描件、加密 PDF、乱码 PDF 和无图注 PDF 增加 fixtures 与门禁测试。

不要在这些契约未稳定前引入模型、OCR、并发或新的 PDF 后端。

## 九、未完成、未验证与边界

- 图注配对当前未达到设计目标，样本实测关联率为 `0.0`。
- `figure` 子命令与当前 `figures.jsonl` 产物格式不匹配，尚未完成端到端验证。
- `overrides.py` 只有占位模块，人工修正尚未应用。
- 章节树未使用 `pypdf` 书签做相似度交叉验证。
- 表格结构化、LaTeX 公式、OCR 和扫描件处理明确不在当前实现范围内。
- 章节覆盖率校验、完整模糊匹配结果记录和 `char_span` 回填尚未完成。
- `quality.py` 的阈值仍是设计文档中的初始值，尚未经过人工标注校准。

## 十、待办

- [ ] 由 PDF 处理层维护者在下一次迭代中修复 `figure` CLI 与 `figures.jsonl` 的接口不一致。
- [ ] 由 PDF 处理层维护者为 4 篇样本标注图注配对，并在完成标注后校准质量阈值。
- [ ] 由 PDF 处理层维护者补齐 `overrides.json`、页眉页脚和章节覆盖率测试。
- [ ] 由项目维护者在接口稳定后同步更新 [`docs/2-raw-pdf-processing-layer-design.md`](../../docs/2-raw-pdf-processing-layer-design.md) 的完成状态。

## 十一、关联文档

- [原始 PDF 处理层设计](../../docs/2-raw-pdf-processing-layer-design.md)
- [论文阅读辅助程序设计](../../docs/1-paper-reading-agent-design.md)
- [项目依赖与 CLI 配置](../../pyproject.toml)
