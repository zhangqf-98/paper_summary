# PaperScope 论文雷达

这个工具位于 paper_summary 目录下，功能是实时抓取以下来源的最新论文，并用前端页面统一展示：

- NeurIPS
- ICML
- JMLR
- arXiv
- PubMed

每篇论文卡片与 Markdown 导出会展示：

- 元信息
- 推荐理由
- 贡献
- 英文摘要
- 中文摘要
- 方法
- 实验结果
- 点评

## 运行方式

在 paper_summary 目录下执行：

```bash
python3 latest_papers_server.py
```

启动后访问：

```text
http://127.0.0.1:8765
```

## 说明

- 前端页面不会读取 top_papers_2025.md 的正文内容。
- 数据由后端在请求时实时抓取官方来源。
- 当前实现只抓取每个来源的最新论文，不做历史归档。
- NeurIPS 使用最新可用 proceedings 页面；ICML 优先使用 OpenReview API（失败时回退到 PMLR proceedings）。
- JMLR 使用官方 RSS。
- arXiv 使用官方 API。
- PubMed 使用 NCBI E-utilities（esearch + efetch）抓取医学 AI 相关最新论文。
- 后端会进一步抓取论文详情页中的摘要信息，并生成结构化解读。
- 默认提供规则提取回退模式，因此即使没有大模型接口，前端也会展示结构化字段。

## 启用大模型增强

如果希望生成更完整的：推荐理由、贡献、中文摘要、方法、实验结果，可以配置 OpenAI 兼容接口。

环境变量如下：

```bash
export PAPER_SUMMARY_LLM_API_KEY=your_api_key
export PAPER_SUMMARY_LLM_MODEL=your_model_name
export PAPER_SUMMARY_LLM_BASE_URL=https://your-endpoint/v1
```

也兼容以下通用变量：

```bash
export OPENAI_API_KEY=your_api_key
export OPENAI_MODEL=your_model_name
export OPENAI_BASE_URL=https://your-endpoint/v1
```

未配置时：

- 英文摘要优先直接使用原始摘要
- 中文摘要与其余结构化字段使用规则提取或占位说明
- 前端会显示当前是“规则提取”还是“大模型 + 规则回退”模式

## 依赖说明

- 项目依赖声明位于 paper_summary/requirements.txt。
- 当前版本运行时仅依赖 Python 标准库，因此 requirements.txt 中没有必需的第三方包。

## CLI 实时抓取与智能筛选

现在执行下面的命令，会默认启动本地 Web 界面，并自动打开浏览器：

```bash
cd paper_summary
python3 realtime_papers_cli.py
```

默认地址：

```text
http://127.0.0.1:8780
```

界面中可直接配置：

- 数据源
- 每源候选数
- 日期下限
- PubMed 查询预设与补充关键词
- 是否启用大模型
- API Key / Base URL / Model
- Markdown 导出路径

点击导出按钮后：

- Markdown：浏览器会直接下载到你的电脑本地，同时服务端也会按导出路径写出一份文件。
- Word：浏览器会直接下载一个可用 Word 打开的 `.doc` 文件。

如果你需要按固定 Markdown 模板做一次性命令行导出，而不是启动 Web 页面，可以使用 `once` 模式：

```bash
cd paper_summary
python3 realtime_papers_cli.py \
	--mode once \
	--sources arXiv,NeurIPS,ICML,JMLR,PubMed \
	--pubmed-query "transfusion,sepsis" \
	--max-results 8 \
	--date-from 2025-01-01 \
	--export-path ./outputs/paperscope_latest_papers.md
```

启用大模型翻译与点评：

```bash
cd paper_summary
python3 realtime_papers_cli.py \
	--mode once \
	--llm-enabled \
	--api-key "$OPENAI_API_KEY" \
	--llm-base-url https://api.openai.com/v1 \
	--llm-model gpt-4o-mini \
	--export-path ./outputs/paperscope_latest_papers.md
```

CLI 参数说明：

- `--llm-enabled`：开启标题/摘要翻译与精简点评。
- `--sources`：逗号分隔的数据源，支持 `arXiv,NeurIPS,ICML,JMLR,PubMed`。
- `--max-results`：每个数据源抓取的候选数，最终仍按评分输出 Top5。
- `--date-from`：仅保留不早于该日期的论文。
- `--pubmed-query`：PubMed 额外检索词，支持逗号分隔关键词（如 `transfusion,sepsis,perioperative`）。
- `--export-path`：Markdown 文件输出路径；不传则打印到终端。
- `--mode web|once`：`web` 为默认，启动本地界面；`once` 为单次抓取导出。
- `--host` / `--port`：Web 模式监听地址和端口。
- `--no-browser`：Web 模式下不自动打开浏览器。

实现说明：

- 内置请求限速、异常处理与指数退避重试。
- 评分器会综合发表时间、来源权重、创新性、可获取性和引用估计进行排序。
- 默认关闭大模型；启用时兼容 OpenAI 风格 `chat/completions` 接口。