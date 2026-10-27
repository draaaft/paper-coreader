# 原始 HTML 处理层：实现提示词

> - 来源：[`docs/1-paper-reading-agent-design.md`](1-paper-reading-agent-design.md)、[`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md)、[`docs/3-paper-reading-skill-alpha-design.md`](3-paper-reading-skill-alpha-design.md)、当前 `src/htmldoc/` 实现与真实 HTML 样本实测
> - 时间：2026-10-25
> - 性质：接口设计 + 当前实现状态
> - 关联：[`docs/1-paper-reading-agent-design.md`](1-paper-reading-agent-design.md)、[`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md)、[`docs/3-paper-reading-skill-alpha-design.md`](3-paper-reading-skill-alpha-design.md)、[`src/htmldoc/README.md`](../src/htmldoc/README.md)、[`src/pdfdoc/README.md`](../src/pdfdoc/README.md)
> - 时效：适用于当前工作区 `html-pipeline-v1`；代码接口、artifact schema、下游读取协议或输入范围变化后必须同步更新

本文件是 HTML 处理模块的接口设计和当前实现记录。当前已实现 `src/htmldoc/` 基础闭环和 `htmldoc` CLI，但仍有未完成的专项测试与复杂结构能力，文中已用“当前实现”“未完成”明确区分。HTML 处理层只负责解析、清洗、结构化、切分、定位、资源归档和质量评估，不负责论文总结、语义推理、联网补全或调用模型。没有在本文件中定义的行为，采用“保守降级 + 写 warning”，不要静默猜测。

## 0. 任务与完成定义

### 0.1 任务边界

输入是本地 HTML 论文源文件，可能带同目录或子目录中的图片、CSS、MathML、SVG 和其他本地资源。输出是供论文阅读 agent 逐段读取的 artifact 目录。HTML 是结构化源文件，优先保留 DOM 语义、原始文本和资源引用；不把网页视觉布局误当成论文内容结构。

HTML 层不得：

- 访问网络、下载远程图片、执行 JavaScript 或加载浏览器扩展；
- 调用 LLM、OCR 或外部搜索；
- 根据论文主题、文件名或常识补全作者、章节、图注、公式含义；
- 修改输入 HTML 或输入资源；
- 复用 PDF 的 bbox 作为 HTML 的定位依据；
- 把网页导航、广告、推荐文章、Cookie 提示和脚本内容写入论文正文。

### 0.2 完成定义

- [x] 提供 `htmldoc ingest <html>` CLI，能生成 `artifacts/<paper_id>/`。实测样本：`artifacts/p_59e49d466076/`。
- [ ] 同一输入、同一配置、同一依赖版本重复运行时，除运行时间字段外，主产物字节一致。当前未完成独立双跑哈希测试，真实样本已完成单次端到端运行。
- [ ] 每个正文单元都有可复核的 DOM 锚点和输入文件来源，不能只有一个无法验证的全局序号。
- [x] `paper.md` 可以由 `units/` 单元 JSON 重建。当前 `rebuild` 按 `units/*.json` 重建；尚未验证仅保留 `units.jsonl` 时的独立重建。
- [x] 本地图片、SVG、公式和表格不会因为清洗正文而静默丢失。无法归档时写入 `quality.json` warning。修复带空格相对路径后，真实样本的 15 个本地资源均复制成功，状态为 `ok`。
- [x] `quality.json` 能区分 `ok`、`degraded` 和 `quarantine` 三种状态。
- [ ] 对含有导航噪声、重复正文、无标题、远程资源和损坏 HTML 的 fixtures 有自动化测试。当前只有现有仓库的 4 个基础测试，尚未新增 HTML 专项 fixture 测试。
- [x] HTML artifact 能按稳定顺序通过 `htmldoc.protocol.read_units` 和 `htmldoc read` 读取，并显示 `page: none` 与 `dom_path`。下游 Skill 的统一适配尚未完成。

### 0.3 成功标准的解释

HTML 论文的“证据”不是页面截图上的坐标，而是原始 HTML 中的结构锚点、节点路径、文本摘要哈希和资源文件。若后续确实需要视觉核对，可以额外保存浏览器渲染截图，但 v1 不把浏览器渲染作为正文解析前提。

## 一、硬约束

违反任意一条即返工。

| 编号 | 约束 | 理由 |
| --- | --- | --- |
| C1 | 不联网、不执行 JavaScript、不调用模型、不做 OCR | 保证可复现并避免将网页运行时内容当作论文事实 |
| C2 | 输入目录只读，产物只写 `artifacts/` | 输入是唯一事实源 |
| C3 | 同输入同配置时 id、顺序和正文内容必须稳定 | 下游笔记依赖稳定锚点 |
| C4 | 每个单元必须同时有 DOM 锚点、源文件相对路径和文本/资源摘要 | 防止只有不可复核的单元编号 |
| C5 | 原始文本和清洗文本必须同时保留 | 引用使用原始文本，检索使用规范化文本 |
| C6 | 清洗、去重、降噪、资源复制和降级都必须可追踪 | 防止“看起来完整”的假产物 |
| C7 | 远程 URL 不下载，原样记录并标记 `remote_resource_unfetched` | 不允许隐式联网 |
| C8 | 产物根目录原子落盘，失败产物移入 `.failed/` | 避免 agent 读到半成品 |
| C9 | JSON 使用 UTF-8、`ensure_ascii=False`、固定字段顺序；换行使用 LF | 保证跨平台稳定性 |
| C10 | 代码注释与日志使用美式英文，函数文档注释使用第三人称单数 | 遵循仓库约定 |
| C11 | v1 不引入浏览器自动化作为必需依赖 | 降低环境和渲染差异 |
| C12 | 不修改现有 `pdfdoc` 的行为；HTML 模块应复用 artifact 思路，不复制修改 PDF 实现 | 两个模块由不同 agent 维护 |

## 二、输入范围与解析策略

### 2.1 支持的输入

| 输入 | v1 行为 |
| --- | --- |
| `.html`、`.htm` | 支持 |
| 单个本地 HTML 文件 | 支持，资源根目录为 HTML 所在目录 |
| 包含 HTML 和资源的本地目录 | 支持，但 CLI 必须明确指定入口 HTML |
| JATS/XML | 不属于本模块，禁止按 HTML 猜测解析 |
| URL | 不支持，直接拒绝并说明需要先下载 |
| 压缩包 | v1 不直接支持，先解压后传入本地入口 HTML |
| JavaScript 生成正文 | 不支持，判为 `degraded` 或 `quarantine`，不得执行脚本 |

输入类型必须通过内容与扩展名共同判断。文件不是有效 HTML、无法按声明或探测到的编码解码、或入口文件为空时，返回非零退出码并写入失败记录。

### 2.2 编码与 DOM 解析

实现必须：

1. 读取原始字节并计算 SHA-256；
2. 按 BOM、HTTP 元数据（本地输入通常没有）、HTML `meta charset`、UTF-8、Windows-1252 的顺序尝试解码，并把最终编码与是否替换非法字节写入 manifest；
3. 保留解码后的原始 HTML 副本，至少保留 `source.html`；
4. 使用确定性的容错 HTML 解析器，不执行脚本，不加载外部实体；
5. 将标签名、属性名和实体处理规则固定在配置中，不能每次运行自适应改变；
6. 对 `<base>`、`<iframe>`、`<object>`、`<embed>`、`<script>` 和 `<style>` 做明确处理，不能把其内容当作正文段落。

当前实现使用 Python 标准库 `html.parser.HTMLParser`，不新增第三方 HTML 解析依赖。它在本地运行、默认不执行脚本，能够处理基础的不完整 HTML；复杂 HTML 容错能力和外部实体隔离尚未通过专项 fixture 完整验证。不要引入浏览器内核或需要联网的阅读器服务。

### 2.3 论文正文根节点识别

正文根节点识别采用规则评分，不调用模型。候选区域按以下顺序选择：

1. 明确的论文语义容器：`article`、`main`、`body` 中带 `article`/`main`/`content`/`paper`/`fulltext` 语义的节点；
2. JATS 转 HTML 常见容器：`article`、`section`、`abstract`、`ref-list`、`fig`、`table-wrap`；
3. 文本密度最高且包含标题、摘要和多个段落的候选区域；
4. 无法区分时使用 `body`，但写入 `content_root_uncertain` 并把 `agent_ready` 至少降为 `degraded`。

`nav`、`header`、`footer`、`aside`、`form`、`menu`、广告容器、推荐内容、登录提示、脚本模板和明显的站点版权区域默认排除。排除规则必须保留原因计数，不能只把节点静默删除。

## 三、代码结构与数据流

### 3.1 计划改动文件

| 文件 | 作用 |
| --- | --- |
| `pyproject.toml` | HTML 解析依赖和 `htmldoc` 入口；不得改变 `pdfdoc` 入口 |
| `src/htmldoc/__init__.py` | 包版本 |
| `src/htmldoc/README.md` | 当前实现、运行命令和已知限制 |
| `src/htmldoc/params.py` | 所有默认阈值、排除标签、稳定排序参数 |
| `src/htmldoc/schema.py` | HTML artifact 的 dataclass 与序列化唯一真源 |
| `src/htmldoc/ingest.py` | 接收、指纹、解析、编排、staging 和原子提交 |
| `src/htmldoc/parse.py` | 编码、DOM 构造、节点遍历和源摘要 |
| `src/htmldoc/clean.py` | 正文根识别、噪声过滤、文本规范化 |
| `src/htmldoc/segment.py` | 按语义块切分 unit、处理列表和跨节点文本 |
| `src/htmldoc/outline.py` | 标题层级和章节树 |
| `src/htmldoc/assets.py` | 本地资源复制、图片/SVG/公式/表格资产登记 |
| `src/htmldoc/quality.py` | 指标、warning、门禁和 `agent_ready` |
| `src/htmldoc/emit.py` | artifact 写盘、`paper.md` 投影和重建 |
| `src/htmldoc/protocol.py` | artifact 读取、预算截断和稳定顺序输出 |
| `src/htmldoc/verify.py` | HTML 单元锚点、引文和资源引用校验 |
| `src/htmldoc/cli.py` | `ingest`、`doctor`、`outline`、`units`、`read`、`rebuild`、`verify` |
| `tests/` | HTML fixtures、确定性、边界和契约测试 |

不要建立插件系统、后端适配层或并发框架。先实现单一、本地、确定性的 HTML 管线。

### 3.2 数据流

```text
papers/<input>.html + local assets/
  -> 接收、编码、指纹
  -> source.html + manifest.json
  -> 确定性 DOM 解析
  -> 正文根识别与噪声过滤
  -> 语义块切分、规范化、DOM 锚点生成
  -> 章节树、图表/表格/公式资产登记
  -> units.jsonl + units/*.json + outline.json
  -> quality.json
  -> paper.md
```

## 四、artifact 目录

```text
artifacts/
├── .staging/<run_id>/
├── .failed/<run_id>/
├── .trash/<timestamp>/
└── <paper_id>/
    ├── source.html
    ├── manifest.json
    ├── paper.md
    ├── outline.json
    ├── units.jsonl
    ├── units/
    │   ├── p-0001.json
    │   ├── fig-01.json
    │   └── tab-01.json
    ├── assets/
    │   ├── fig-01.png
    │   ├── fig-02.svg
    │   └── math-01.svg
    ├── quality.json
    └── runs/<run_id>/run.json
```

`source.html` 是解码后的输入副本，不能被下游编辑。HTML 资源只复制输入目录内、且能通过安全路径解析到的本地文件。资源命名必须由稳定的 DOM 出现顺序和内容扩展名生成，不能使用随机 UUID。

### 4.1 文件职责

| 文件 | 内容 | 谁读 |
| --- | --- | --- |
| `source.html` | 原始 HTML 解码副本 | 人类、verify |
| `manifest.json` | 输入指纹、编码、契约、能力、计数和门禁 | agent 第一入口 |
| `paper.md` | 带 HTML 锚点的可读投影 | 人、grep |
| `outline.json` | 章节树、前后置内容和结构 warning | agent 规划 |
| `units.jsonl` | 全量单元索引 | agent 规划 |
| `units/<id>.json` | 单元正文、HTML 锚点和资源证据 | agent 逐段读取 |
| `assets/*` | 本地图片、SVG、MathML 转存或原始资源 | agent、人类核对 |
| `quality.json` | 解析质量、过滤统计和降级声明 | agent 判断可用性 |
| `runs/*` | 阶段状态和工具版本 | 开发者排障 |

## 五、统一与 HTML 特有的数据契约

### 5.1 通用规则

沿用 PDF artifact 的通用规则：每个 JSON 带 `schema_version`，字段只增不改名；缺值使用 `null`；`units.jsonl` 按阅读顺序；时间只放在 manifest 和 run；输出 UTF-8、LF、末尾换行。

HTML 不使用 PDF 的 `pt_top_left` 坐标系统。`manifest.coord_system` 固定为 `dom_anchor`。如果未来增加渲染截图，截图坐标必须另设字段，不能把它伪装成 DOM 坐标。

### 5.2 id 规则

| 对象 | 格式 | 稳定性来源 |
| --- | --- | --- |
| `paper_id` | `p_<sha256 前 12 位>` | `source.html` 内容 |
| 正文单元 | `p-<4 位全局序号>` | 清洗后阅读顺序 |
| 图 | `fig-<2 位出现序>` | 正文中的图元素顺序 |
| 表 | `tab-<2 位出现序>` | 正文中的表元素顺序 |
| 公式 | `eq-<2 位出现序>` | 正文中的公式元素顺序 |
| 章节 | `sec-<层级序号链>` 或 `sec-u-<单元序号>` | 标题层级和出现顺序 |
| DOM 节点 | `node-<sha256 前 12 位>` | 文件相对路径、DOM path、节点摘要 |
| 运行 | `r_<UTC 紧凑时间>_<config_hash 前 6 位>` | 运行时间和配置 |

单元编号分配后不能因为资源绑定或 warning 改变。HTML 没有稳定的浏览器 XPath 作为唯一事实源，因此每个单元至少记录 `dom_path`、`node_id`、`source_file` 和 `text_sha256`。`dom_path` 从正文根节点开始，使用同名兄弟序号，例如 `/article/section[2]/p[3]`。

### 5.3 `manifest.json`

```json
{
  "schema_version": "manifest.v1",
  "contract_version": "html-artifact.v1",
  "paper_id": "p_9f2c1a4b7e30",
  "source": {
    "file_name": "paper.html",
    "path": "source.html",
    "media_type": "text/html",
    "sha256": "<sha256>",
    "byte_size": 123456,
    "detected_encoding": "utf-8",
    "decode_replacements": 0
  },
  "coord_system": "dom_anchor",
  "profile": {
    "content_root": "article",
    "language": "en",
    "has_mathml": true,
    "has_local_assets": true,
    "has_remote_assets": false,
    "risk_flags": ["table_html_mixed"]
  },
  "counts": {
    "units": 84,
    "paragraphs": 68,
    "figures": 15,
    "tables": 2,
    "equations": 4,
    "sections": 9,
    "references": 62,
    "assets": 21
  },
  "agent_ready": "degraded",
  "capabilities": {
    "dom_anchor": true,
    "local_asset_copy": true,
    "mathml": true,
    "latex": false,
    "table_structure": true,
    "browser_render": false,
    "remote_fetch": false
  },
  "entrypoints": {
    "readable": "paper.md",
    "outline": "outline.json",
    "units": "units.jsonl",
    "quality": "quality.json"
  },
  "tool_versions": {
    "pipeline": "html-pipeline-v1",
    "parser": "<package-version>",
    "python": "<version>"
  },
  "config_hash": "<config-hash>",
  "ingested_at": "2026-10-25T00:00:00Z"
}
```

`profile` 是规则推断，必须能由 `quality.json` 中的统计和 warning 解释。`agent_ready` 只表示 artifact 的可读取程度，不表示论文内容已经被语义验证。

### 5.4 `units.jsonl`

索引字段尽量保持与 PDF 一致，使下游 agent 可以复用读取逻辑。HTML 单元追加 `anchor` 和 `resource_ids`：

```json
{"unit_id":"p-0042","kind":"paragraph","section_id":"sec-2-2","page_start":null,"page_end":null,"chars":1130,"flags":["has_dom_anchor"],"confidence":0.96,"preview":"The Rc value of 123 Ω μm is still over 2 times higher than the","prev":"p-0041","next":"p-0043","anchor":{"source_file":"source.html","dom_path":"/article/section[2]/p[3]","node_id":"node-a1b2c3d4e5f6"},"resource_ids":[]}
```

HTML 中 `page_start` 与 `page_end` 固定为 `null`，不能伪造页码。下游输出应使用 `dom_path` 或 `source.html` 作为来源说明。若未来存在发行方页码，另加 `printed_page`，不复用 PDF 页码字段。

### 5.5 `units/<unit_id>.json`

```json
{
  "schema_version": "html-unit.v1",
  "unit_id": "p-0042",
  "kind": "paragraph",
  "section_id": "sec-2-2",
  "section_path": ["2 Results", "2.2 Contact Resistance"],
  "page_range": null,
  "bbox_list": null,
  "anchor": {
    "source_file": "source.html",
    "dom_path": "/article/section[2]/p[3]",
    "node_id": "node-a1b2c3d4e5f6",
    "text_sha256": "<sha256>",
    "outer_html_sha256": "<sha256>"
  },
  "text_normalized": "The Rc value of 123 Ω μm is still over 2 times higher than the theoretical limit...",
  "text_original": "The Rc value of 123 Ω μm is still over 2 times higher than the theoretical limit...",
  "chars": 1130,
  "flags": ["has_dom_anchor"],
  "confidence": 0.96,
  "provenance": {
    "kind": "html_text",
    "source_nodes": ["node-a1b2c3d4e5f6"],
    "source_file": "source.html",
    "text_content_mode": "dom_text"
  },
  "prev": "p-0041",
  "next": "p-0043",
  "resource_ids": []
}
```

`text_original` 保留去除外层标签后的原始文本顺序，`text_normalized` 才能进行空白折叠、Unicode 归一化和引用匹配。不得把 HTML 标签本身混进正文引句。若一个单元由多个节点组成，按 DOM 阅读顺序记录全部 `source_nodes` 和 `dom_paths`。

图、表和公式单元追加字段：

```json
{
  "unit_id": "fig-02",
  "kind": "figure",
  "label": "Figure 2",
  "asset": "assets/fig-02.png",
  "asset_dpi": null,
  "caption_unit_id": "p-0061",
  "mentioned_by": ["p-0064"],
  "resource_ids": ["asset-02"]
}
```

`asset_dpi` 在 HTML v1 通常为 `null`，因为输入资源没有统一 DPI。HTML 原生 `<table>` 可以保留结构化表格数据，但必须同时保留原始 HTML 摘要和 DOM 锚点。表格若包含图片或复杂布局，追加 `table_image_or_mixed` warning，不得强行转换为可靠的二维数据。

### 5.6 flags

至少支持以下 flag：

| flag | 触发条件 | agent 义务 |
| --- | --- | --- |
| `has_dom_anchor` | 单元有完整 DOM 锚点 | 引用时使用节点路径或单元 ID |
| `content_root_uncertain` | 正文根节点只能规则猜测 | 降低结构归纳强度 |
| `remote_resource_unfetched` | 资源 URL 不是本地文件 | 不把缺失资源当作不存在 |
| `asset_copy_failed` | 本地资源无法复制或解析 | 视觉结论必须人工核对原页面 |
| `caption_unlinked` | 图注和图元素无法可靠配对 | 不自行绑定图与图注 |
| `table_image_or_mixed` | 表格不是纯 HTML 结构 | 不生成未经核对的表格数据 |
| `has_mathml` | 单元包含 MathML | 数学含义回到 MathML 或资产核对 |
| `has_latex_source` | 节点含 LaTeX 源属性 | v1 保留源文本，不宣称已渲染 |
| `duplicate_content` | 内容疑似重复且只保留一个正文副本 | 查看 quality 中的去重记录 |
| `low_confidence` | 单元或根节点置信度低于阈值 | 不用于确定章节结构或核心结论 |
| `filtered_noise_nearby` | 单元附近存在被过滤网页噪声 | 需要时回看 source.html |

## 六、处理流程

### 6.1 接收、指纹与 staging

1. 校验输入路径存在、是普通文件且扩展名或内容表明为 HTML。
2. 读取原始字节，计算 SHA-256，生成 `paper_id`。
3. 在 `artifacts/.staging/<run_id>/` 建立产物根。
4. 写入 `source.html`，保留最终解码结果；在 manifest 记录原始字节大小和解码信息。
5. 所有阶段完成后整体移动到 `artifacts/<paper_id>/`。目标存在时，未给 `--force` 必须失败，给了 `--force` 先移动旧目录到 `.trash/`。

### 6.2 清洗与噪声过滤

按节点类型做确定性处理：

- 删除 `script`、`style`、`noscript`、`template`、`nav`、`form` 和明确的广告/推荐/登录节点；
- 忽略隐藏节点，包括 `hidden` 属性、`aria-hidden="true"`、`display:none` 和 `visibility:hidden` 的静态 CSS 信号；无法可靠判断时保留节点并写 warning；
- 保留 `article`、`main`、`section`、`h1` 到 `h6`、`p`、列表、引用、图、表、公式、参考文献等语义节点；
- 只合并相邻文本节点，不跨标题、图、表、列表和引用边界强行拼接；
- 空白规范化只作用于 `text_normalized`，不能覆盖 `text_original`；
- 对同一文本在正文和站点隐藏副本中重复出现时，优先保留正文根内的副本，并记录 `duplicate_content`。

去重必须保守。不能因为两个段落文本相似就删除其中一个，除非它们位于明确的重复容器或一方被标记为打印/屏幕备份。

### 6.3 语义块切分

默认独立单元：标题、段落、列表、列表项、块引用、代码/预格式文本、图、表、公式、参考文献条目。摘要可以由多个段落组成，但只有在 DOM 明确用 `abstract` 容器包裹时才合并为 `abstract` 单元。

以下内容不得混入普通段落：

- 图注、表注和公式说明；
- 参考文献条目；
- 列表项之间的边界；
- `<math>`、`<figure>`、`<table>` 及其 caption；
- 不能判定顺序的并列区域。

列表的 `text_normalized` 应保留项目顺序和层级标记。引用时必须能看出列表项边界，不要把整个列表压成无法复核的一段话。

### 6.4 标题与章节树

标题优先使用 `h1` 到 `h6` 和明确的 `section` 层级。只有没有语义标题时，才使用 `class`、`id` 或文本编号规则作为候选。标题文本过长、包含多个完整段落、URL 列表或明显参考文献内容时不得直接建章节，应标 `heading_candidate` 或 warning。

章节树按阅读顺序用栈组装。标题层级跳跃时保留实际 HTML 层级，并写 `heading_level_jump`。如果 DOM 层级与标题编号冲突，记录冲突，不凭经验修正标题。

`outline.json` 必须区分：

- `source`: HTML 结构直接提供的标题和节点锚点；
- `derived`: 由规则推断的章节关系；
- `warnings`: 结构冲突、缺少标题或根节点不确定。

### 6.5 图、表、公式与本地资源

#### 图片和 SVG

处理顺序：

1. 解析 `<img src>`、`<picture><source>`、SVG 内嵌内容和 `<figure>`；
2. 相对路径必须解析到入口 HTML 所在目录或其子目录；禁止路径穿越到输入根目录之外；
3. 本地文件复制到 `assets/`，并记录原始相对路径、媒体类型、字节哈希和复制状态；
4. `http://`、`https://`、`data:` 或无法解析的 URL 不下载，记录 `remote_resource_unfetched` 或 `asset_copy_failed`；
5. 图注优先来自同一 `<figure>` 内的 `<figcaption>`，其次才允许在相邻节点按标签和 DOM 顺序配对；失败时 `caption_unit_id` 为 `null`。

不要根据 `alt` 文本把图片内容写成论文结论。`alt` 只能作为图像辅助文本保存，并标记来源。

#### MathML 与 LaTeX

- `<math>` 或 MathML 节点保留原始 XML/HTML 片段摘要，并生成公式 unit；
- `annotation encoding="application/x-tex"`、`data-latex` 等属性只作为 `latex_source` 保存；
- v1 不保证 LaTeX 可渲染，不生成虚假的公式图片；
- 公式所在段落打 `has_mathml` 或 `has_latex_source`，下游不能仅凭纯文本解释变量关系。

#### 表格

原生 `<table>` 保留表头、行列和 `rowspan`/`colspan` 信息。表格结构化必须明确标出合并单元格和缺失单元格，不得用重复值静默填充。若表格是图片、CSS 布局或 HTML 与图片混合，生成资产记录或 warning，并将 `table_image_or_mixed` 写入 unit。

### 6.6 参考文献

优先识别 `ref-list`、`references`、`bibliography` 语义容器。容器内每个明确的 `ref`、`li` 或带编号块生成 `reference_entry`。没有明确容器时，只能根据标题和编号规则生成候选，低置信时保留为普通单元并写 warning。

不要解析 DOI、作者和期刊字段为事实字段，除非 HTML 明确提供对应结构。v1 可以保留 `text_original`，但不应从字符串猜测元数据。

### 6.7 资源和链接安全

记录论文正文中的链接，但不访问链接。对于外链：保存 `href`、所在单元 ID 和 `external_link` warning。对于 `javascript:`、`data:` 和危险协议，保留脱敏后的协议类型，不执行、不展开。

本地资源复制必须防止：路径穿越、符号链接逃逸输入根目录、同名文件覆盖和 MIME 类型伪造。遇到这些情况隔离资源并写明确 warning，不中断其他正文处理，除非资源是论文唯一正文。

### 6.8 质量门禁

建议初始指标：

- `html_parse_success`: 是否成功建立 DOM；
- `content_root_confidence`；
- `text_chars`、`paragraph_count`、`section_count`；
- `filtered_node_count` 与按类型统计；
- `duplicate_candidate_count`；
- `local_asset_success_rate`；
- `remote_resource_count`；
- `caption_link_rate`；
- `mathml_count`、`latex_source_count`；
- `table_count`、`mixed_table_count`；
- `unanchored_unit_count`；
- `invalid_encoding_replacement_count`；
- `suspicious_unit_ids`。

硬隔离条件：无法解析 HTML、无法读取正文根、解码后正文为空、所有正文单元都没有锚点。软降级条件：正文根不确定、资源缺失、图注配对不足、重复内容无法判定、结构化表格存在合并冲突或输入含大量脚本生成内容。

`quality.json` 示例：

```json
{
  "schema_version": "quality.v1",
  "paper_id": "p_9f2c1a4b7e30",
  "metrics": {
    "content_root_confidence": 0.92,
    "text_chars": 89008,
    "paragraph_count": 68,
    "section_count": 9,
    "filtered_node_count": 31,
    "local_asset_success_rate": 0.94,
    "remote_resource_count": 2,
    "caption_link_rate": 0.80,
    "unanchored_unit_count": 0,
    "invalid_encoding_replacement_count": 0
  },
  "gates": {
    "hard": {"status": "passed", "failed": []},
    "soft": {"status": "triggered", "triggered": [
      {"code": "remote_resource_unfetched", "value": 2}
    ]}
  },
  "agent_ready": "degraded",
  "degradation_notice": "2 remote resources were not fetched; visual evidence may be incomplete.",
  "warnings": []
}
```

`degradation_notice` 由程序生成，必须由下游 agent 原样保留，不由 agent 翻译、缩短或自行重写。

## 七、CLI 与读取协议

### 7.1 CLI

实现以下最小命令，参数风格尽量与 `pdfdoc` 一致：

```powershell
htmldoc ingest "papers\paper.html" --out artifacts
htmldoc doctor <paper_id>
htmldoc outline <paper_id>
htmldoc units <paper_id> [--kind <kind>]
htmldoc read <paper_id> [--budget <N>] [--units <id,id,...>]
htmldoc rebuild <paper_id>
htmldoc verify <notes_dir>
```

`read` 输出单元锚点、DOM 路径、kind 和正文。HTML 没有页码时必须显示 `page: none` 或等价明确字段，不得显示虚构页码。预算截断必须列出被截断单元 ID。

### 7.2 verify

至少验证：

- manifest 中的 `source.html` 哈希；
- evidence 中的 `unit_id` 是否存在；
- 引句是否能在 `text_original` 或规范化文本中定位；
- `dom_path`、`node_id` 和 `text_sha256` 是否匹配当前 source；
- 被引用资源是否存在，或是否明确标记为远程未获取；
- `degradation_notice` 是否出现在 reading note 开头；
- HTML artifact 的 page 字段不能被 evidence 伪造为 PDF 页码。

## 八、测试与验收

### 8.1 必须覆盖的 fixtures

| fixture | 预期 |
| --- | --- |
| 最小单篇论文 | 能识别标题、摘要、章节、段落和参考文献 |
| 带 `nav`、广告、脚本和 Cookie 提示 | 噪声不进入正文，过滤统计可见 |
| 缺少 `html`/`body` 闭合标签 | 容错解析且 DOM 锚点稳定 |
| 双重正文或打印/屏幕副本 | 保守去重，记录重复风险 |
| 本地 PNG、SVG、相对路径和路径穿越 | 合法资源复制，越界资源拒绝 |
| 远程图片和外链 | 不联网，保留 warning |
| MathML、LaTeX annotation、普通 Unicode 公式 | 原文保留，公式单元可定位 |
| `rowspan`/`colspan` 表格 | 结构不丢失，合并单元格不静默填充 |
| 图注缺失或图文分离 | `caption_unit_id: null`，不能猜绑定 |
| 没有标题的正文 | 顺序读取可用，outline 明确不确定 |
| 非 UTF-8 和非法字节 | 记录编码和替换数量；严重时隔离 |
| JavaScript 生成正文 | 不执行脚本，写出降级或隔离理由 |

### 8.2 验收命令

```powershell
python -m compileall -q src
pytest -q
htmldoc ingest "<fixture>" --out artifacts
htmldoc doctor <paper_id>
htmldoc rebuild <paper_id>
htmldoc verify "notes\<paper_id>\<run_id>"
```

至少验证：

- 同一 fixture 两次运行的 `units.jsonl`、`outline.json`、`quality.json` 和资源文件哈希稳定；
- `paper.md` 重建结果与首次生成一致；
- 被过滤的节点不会出现在正文；
- 所有正文单元都有 anchor；
- 远程资源不会造成网络请求；
- 修改 evidence 引句后 verify 返回非零；
- 资源缺失不会被报告为资源存在；
- HTML 没有页码时，notes 不会生成伪造页码。

## 九、实现取舍与未完成边界

- v1 不做浏览器像素级排版复现。网页 CSS 的视觉顺序与 DOM 顺序冲突时，以 DOM 语义顺序为主，并写 warning。
- v1 不执行 JavaScript，因此依赖脚本注入的正文不保证可读。
- v1 不联网。远程图片、字体、CSS 和 iframe 只记录引用，不作为已获取证据。
- v1 不承诺从图片、Canvas 或复杂 SVG 中识别文字。
- v1 不把所有 HTML 表格转为可靠科研数据。复杂表格必须保留原始结构和风险标记。
- v1 不把 MathML 自动转换为 LaTeX，也不对公式做语义解释。
- DOM path 依赖输入 HTML 结构；输入文件被重新格式化、节点插入或删除后，旧 anchor 可能失效。`text_sha256` 和 `outer_html_sha256` 用于发现失效，不用于强行匹配。
- PDF artifact 的 bbox、页码和页面截图契约不能直接套用到 HTML。若下游只支持 bbox，必须先扩展下游协议，不能填入虚假坐标。

以上是设计边界，不是“未来已支持”的能力。任何新增能力都要同步修改 manifest、schema、quality、verify 和本文件。

## 十、待办

- [x] HTML 处理层编码 agent：按本文件实现 `src/htmldoc/`、CLI、schema 和基础 artifact 管线。
- [x] HTML 处理层编码 agent：确定解析器为 Python 标准库 `html.parser`，无需新增依赖。
- [ ] HTML 处理层编码 agent：补充 fixtures，验证 DOM anchor、资源复制、远程资源拒绝和重建稳定性。真实样本已实测带空格文件名的本地资源复制。
- [x] HTML 处理层编码 agent：补充 `src/htmldoc/README.md`，记录当前 CLI 和 artifact 字段。
- [ ] 项目维护者：确认下游阅读 agent 是否接受 `page_range: null` 与 `coord_system: dom_anchor`。
- [ ] 项目维护者：决定 HTML 与 PDF 是否共用一个上层 artifact reader，还是由 `htmldoc.protocol` 提供兼容适配。
- [ ] 项目维护者：提供至少一份真实论文 HTML 和资源目录作为人工验收样本。
- [ ] 后续迭代：在真实样本标注后校准正文根识别、重复内容和图注配对阈值。

## 十一、关联文档

- [`docs/1-paper-reading-agent-design.md`](1-paper-reading-agent-design.md)：论文阅读 agent 的目标、输入和输出原则。
- [`docs/2-raw-pdf-processing-layer-design.md`](2-raw-pdf-processing-layer-design.md)：PDF artifact 的字段思想、读取协议和质量门禁，可作为兼容参考，不可直接复制 PDF 坐标假设。
- [`docs/3-paper-reading-skill-alpha-design.md`](3-paper-reading-skill-alpha-design.md)：下游 agent 的证据、降级和图表使用规则。
- [`src/htmldoc/README.md`](../src/htmldoc/README.md)：当前 HTML CLI、artifact 字段、实测结果和限制。
- [`src/pdfdoc/README.md`](../src/pdfdoc/README.md)：当前 PDF CLI 和 artifact 实现，可参考命令风格和重建约定。
- [`pyproject.toml`](../pyproject.toml)：当前项目配置与 `pdfdoc`、`htmldoc` 入口。
