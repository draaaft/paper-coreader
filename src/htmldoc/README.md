# `htmldoc` HTML 处理层

> - 来源：[`docs/4-raw-html-processing-layer-design.md`](../../docs/4-raw-html-processing-layer-design.md)、当前 `src/htmldoc/` 代码与真实 HTML 样本实测
> - 时间：2026-10-25
> - 性质：当前实现索引与接口说明
> - 关联：[`docs/1-paper-reading-agent-design.md`](../../docs/1-paper-reading-agent-design.md)、[`src/pdfdoc/README.md`](../pdfdoc/README.md)、[`pyproject.toml`](../../pyproject.toml)
> - 时效：适用于当前工作区 `html-pipeline-v1`；代码接口或 artifact schema 变化后需同步更新

## 0. 当前结论

当前 `htmldoc` 已提供可运行的本地 HTML artifact 基础管线。它使用 Python 标准库解析 HTML，不联网、不执行 JavaScript，输出 DOM anchor、正文单元、章节树、质量状态和本地资源记录。

实测命令：

```powershell
$env:PYTHONPATH="src"
python -m htmldoc.cli ingest "papers\html\Dynamics of random recurrent neural networks_ colored noise and sublinear activations.html" --out artifacts --force
```

实测产物：`artifacts/p_59e49d466076/`。该真实样本的 15 个本地图片/SVG 资源均已复制成功，`quality.json` 为 `ok`，图单元包含对应的 `asset` 和 `resource_ids`。

当前状态不是完整 HTML 论文兼容层。复杂表格展开、精细图注配对、重复正文判定、完整 source-anchor 反向校验和 HTML 专项 fixture 测试仍未完成。

## 一、环境与命令

安装开发依赖后，入口由 `pyproject.toml` 注册：

```powershell
python -m pip install -e ".[test]"
htmldoc --help
```

从项目根目录读取已有 artifact：

```powershell
htmldoc doctor p_59e49d466076
htmldoc outline p_59e49d466076
htmldoc units p_59e49d466076 --kind paragraph
htmldoc read p_59e49d466076 --budget 4000
htmldoc rebuild p_59e49d466076
htmldoc verify "notes\p_59e49d466076"
```

`ingest` 支持 `--out` 和 `--force`。其他读取命令当前从项目根目录的 `artifacts/<paper_id>/` 读取。

## 二、代码结构

```text
src/htmldoc/
├── __init__.py    包版本
├── params.py      默认配置和配置哈希
├── schema.py      HTML unit 字段与 JSON 序列化
├── parse.py       字节读取、编码处理、DOM 构造和路径遍历
├── clean.py       正文根选择、可见性和噪声判定
├── segment.py     语义块切分和 anchor 生成
├── outline.py     标题章节树
├── assets.py      本地资源复制和远程资源记录
├── quality.py     指标、硬门禁和降级状态
├── emit.py        artifact 写盘、paper.md 和 rebuild
├── protocol.py    artifact 读取和预算截断
├── verify.py      基础 source hash、unit 和 quote 校验
├── ingest.py      总编排、staging 和原子提交
└── cli.py         argparse CLI
```

## 三、artifact 契约

```text
artifacts/<paper_id>/
├── source.html
├── manifest.json
├── paper.md
├── outline.json
├── units.jsonl
├── units/<unit_id>.json
├── assets/
├── assets.jsonl
├── quality.json
└── runs/<run_id>/run.json
```

正文 unit 的主要 HTML anchor 为：

```json
{
  "source_file": "source.html",
  "dom_path": "/article/p[1]",
  "node_id": "node-<sha256-prefix>",
  "text_sha256": "<sha256>",
  "outer_html_sha256": "<sha256>"
}
```

HTML unit 固定使用：

```json
{
  "page_range": null,
  "bbox_list": null,
  "flags": ["has_dom_anchor"],
  "resource_ids": []
}
```

`htmldoc read` 明确输出 `page: none`，来源定位使用 `dom_path`，不伪造 PDF 页码或 bbox。

## 四、当前处理行为

| 能力 | 当前行为 | 当前限制 |
| --- | --- | --- |
| 输入 | `.html` / `.htm` 普通本地文件 | URL、压缩包、JATS/XML 不支持 |
| 编码 | BOM、meta charset、UTF-8、fallback 解码 | 编码专项测试尚未补齐 |
| 解析 | 标准库 `html.parser` | 复杂 HTML 容错能力尚未完整验证 |
| 正文根 | 语义标签、文本密度规则评分 | 重复正文和特殊站点模板仍可能误选 |
| 清洗 | 脚本、样式、导航、页眉页脚、广告等默认排除 | 去重目前仅保留风险统计，未实现完整重复副本判定 |
| 单元 | 标题、段落、列表项、引用、代码、图、表、公式、参考文献 | 图注没有完整独立配对协议 |
| 图片资源 | 本地安全路径复制，远程 URL 不下载；支持带空格的相对文件名 | 远程、`data:` 和越界路径仍只记录 warning |
| MathML | 生成 `equation` 单元并保留文本 | 尚未提取完整 LaTeX annotation 字段 |
| 表格 | 生成 `table` 单元并保留 DOM 文本 | 尚未输出 rowspan/colspan 结构化矩阵 |
| 读取 | 按 `units.jsonl` 顺序读取，可预算截断 | `--out` 尚未用于读取命令 |
| 校验 | source hash、unit ID、quote 基础校验 | 尚未完成 dom_path/node_id 与 source DOM 的完整反向校验 |

## 五、质量状态

`quality.json` 使用三种状态：

- `ok`：硬门禁通过且没有当前软降级条件。
- `degraded`：正文可读，但正文根、资源或结构存在风险。
- `quarantine`：无法建立可用正文、正文为空或存在无锚点单元。

所有资源复制失败和远程资源未获取都必须保留在 `quality.json`。下游应原样保留 `degradation_notice`。

## 六、验证命令

```powershell
python -m compileall -q src
pytest -q
$env:PYTHONPATH="src"
python -m htmldoc.cli ingest "<local-html>" --out artifacts
python -m htmldoc.cli doctor <paper_id>
python -m htmldoc.cli rebuild <paper_id>
python -m htmldoc.cli verify "notes\<paper_id>"
```

当前仓库实测结果：`pytest -q` 为 `4 passed`，真实 HTML 样本 ingest、doctor 和 rebuild 成功；15 个本地资源复制成功，图片单元资源关联成功。

## 七、未完成项

- [ ] 增加 HTML 专项 fixtures 和自动化测试。
- [ ] 修复并测试同一输入重复运行时的完整字节稳定性。
- [ ] 将 `rebuild` 明确收敛为由 `units.jsonl` 和 unit JSON 共同重建，并增加一致性测试。
- [ ] 补充 rowspan/colspan 表格结构化信息。
- [ ] 补充图注、表注和资源 unit 的可靠关联。
- [ ] 完成 DOM anchor 与当前 `source.html` 的反向校验。
- [ ] 评估 `docs/3-paper-reading-skill-alpha-design.md` 对 HTML artifact 的统一读取适配。
