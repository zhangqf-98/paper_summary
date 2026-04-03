from __future__ import annotations

from datetime import datetime

from .models import PaperRecord, SourceResult


def _split_bullet_items(text: str) -> list[str]:
    normalized = (text or "").replace("；", ";").replace("。", ". ")
    parts = [part.strip(" -\n\t") for part in normalized.replace("\r", "\n").split("\n")]
    items: list[str] = []
    for part in parts:
        if not part:
            continue
        for chunk in part.split(";"):
            candidate = chunk.strip(" -\t")
            if candidate:
                items.append(candidate)
    if not items and text:
        items = [text.strip()]
    return items


def _bullet_lines(text: str) -> list[str]:
    items = _split_bullet_items(text)
    if not items:
        return ["- N/A"]
    return [f"- {item}" for item in items]


def render_markdown(
    papers: list[PaperRecord],
    source_results: list[SourceResult],
    *,
    llm_enabled: bool,
    generated_at: datetime,
    date_from: str,
    theme: str,
) -> str:
    enabled_text = "开启" if llm_enabled else "关闭"
    lines = [
        "# PaperScope 论文雷达",
        "",
        "学术论文实时抓取与智能筛选结果",
        "",
        f"- 生成时间：{generated_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 大模型增强：{enabled_text}",
        f"- 时间过滤：{date_from or '未设置'}",
        f"- 主题筛选：{theme or '未设置'}",
        f"- 成功来源：{', '.join(result.source for result in source_results if not result.error) or '无'}",
    ]
    failed = [f"{result.source}: {result.error}" for result in source_results if result.error]
    if failed:
        lines.append(f"- 失败来源：{' | '.join(failed)}")
    lines.append("")
    for index, paper in enumerate(papers, start=1):
        lines.extend(
            [
                f"## Top {index}: {paper.title}",
                "",
                f"- 中文标题：{paper.title_cn or '未生成'}",
                f"- 日期：{paper.date or '未知'}",
                f"- 期刊/会议：{paper.venue or '未知'}",
                f"- 影响因子：{paper.impact_factor if paper.impact_factor is not None else 'N/A'}",
                f"- DOI：{paper.doi or 'N/A'}",
                f"- 作者：{', '.join(paper.authors) or '未知'}",
                f"- 来源：{paper.source}",
                f"- 论文类型：{paper.paper_type}",
                f"- 优秀论文标记：{paper.excellence_tag or '无'}",
                f"- 综合评分：{paper.score:.2f}",
                f"- 原文链接：{paper.url or 'N/A'}",
                "",
                "### 摘要（英文）",
                paper.abstract or "N/A",
                "",
                "### 摘要（中文）",
                paper.abstract_cn or "N/A",
                "",
                "### 点评",
                paper.summary or "N/A",
                "",
                "### 方法",
                paper.methodology or "N/A",
                "",
                "#### 核心思路",
                paper.methodology_core or "N/A",
                "",
                "#### 模型结构",
                paper.methodology_architecture or "N/A",
                "",
                "#### 训练与推理流程",
                paper.methodology_process or "N/A",
                "",
                "### 实验结果",
                paper.experiments or "N/A",
                "",
                "#### 数据集与任务",
                paper.experiments_datasets or "N/A",
                "",
                "#### 指标与基线",
                paper.experiments_metrics or "N/A",
                "",
                "#### 主要结论",
                *_bullet_lines(paper.experiments_findings),
                "",
                "#### 局限性",
                *_bullet_lines(paper.experiments_limitations),
                "",
            ]
        )
    return "\n".join(lines).strip() + "\n"