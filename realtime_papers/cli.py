from __future__ import annotations

import argparse
import concurrent.futures
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .http import HttpClient
from .llm import OpenAIStyleEnhancer, apply_fallback_summary, build_llm_config
from .markdown_export import render_markdown
from .models import PaperRecord, SourceResult
from .rating import rank_top_papers
from .sources import build_sources, parse_date


DEFAULT_SOURCES = ["arXiv", "NeurIPS", "ICML", "JMLR", "PubMed"]
THEME_PRESETS = {
    "通用 AI": ["artificial intelligence", "ai", "intelligence"],
    "大语言模型": ["llm", "large language model", "language model", "gpt", "instruction tuning"],
    "智能体": ["agent", "agents", "tool use", "planning", "workflow"],
    "多模态": ["multimodal", "vision-language", "audio-text", "cross-modal"],
    "医学 AI": ["medical", "clinical", "healthcare", "ehr", "biomedical", "patient"],
    "强化学习": ["reinforcement learning", "rl", "policy", "reward", "offline rl"],
    "图学习": ["graph", "gnn", "knowledge graph", "graph neural network"],
    "生成模型": ["diffusion", "generative", "generation", "vae", "gan"],
}

THEME_ALIASES = {
    "输血": ["transfusion", "blood transfusion", "hemorrhage", "bleeding", "blood loss", "rbc"],
    "失血": ["hemorrhage", "blood loss", "bleeding"],
    "麻醉": ["anesthesia", "anaesthesia", "perioperative"],
    "低血压": ["hypotension", "low blood pressure", "ioh"],
    "脓毒症": ["sepsis", "septic shock", "infection"],
    "icu": ["intensive care", "critical care", "icu"],
}


@dataclass(slots=True)
class RunOptions:
    llm_enabled: bool = False
    api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    sources: str = ",".join(DEFAULT_SOURCES)
    theme: str = ""
    max_results: int = 8
    date_from: str = ""
    export_path: str = ""
    pubmed_query: str = ""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="学术论文实时抓取与智能筛选 CLI")
    parser.add_argument("--llm-enabled", action="store_true", help="启用 OpenAI 风格接口生成中文翻译与点评")
    parser.add_argument("--api-key", default="", help="大模型 API Key；也可通过 OPENAI_API_KEY 提供")
    parser.add_argument("--llm-base-url", default="", help="OpenAI 风格接口地址，默认 https://api.openai.com/v1")
    parser.add_argument("--llm-model", default="", help="模型名，默认 gpt-4o-mini")
    parser.add_argument("--sources", default=",".join(DEFAULT_SOURCES), help="逗号分隔的数据源列表")
    parser.add_argument("--theme", default="", help="主题筛选，支持预设名或自定义关键词，例如 医学 AI,agent")
    parser.add_argument("--max-results", type=int, default=8, help="每个来源最多抓取多少篇候选论文")
    parser.add_argument("--date-from", default="", help="只保留不早于该日期的论文，例如 2025-01-01")
    parser.add_argument("--export-path", default="", help="Markdown 输出路径；不传则打印到标准输出")
    parser.add_argument("--pubmed-query", default="", help="PubMed 额外检索词，可用逗号分隔关键词")
    parser.add_argument("--mode", choices=["web", "once"], default="web", help="默认启动 Web 界面；once 表示单次抓取并输出 Markdown")
    parser.add_argument("--host", default="127.0.0.1", help="Web 模式监听地址")
    parser.add_argument("--port", type=int, default=8780, help="Web 模式监听端口")
    parser.add_argument("--no-browser", action="store_true", help="Web 模式下不自动打开浏览器")
    return parser


def build_run_options(args) -> RunOptions:
    return RunOptions(
        llm_enabled=bool(args.llm_enabled),
        api_key=args.api_key,
        llm_base_url=args.llm_base_url,
        llm_model=args.llm_model,
        sources=args.sources,
        theme=args.theme,
        max_results=args.max_results,
        date_from=args.date_from,
        export_path=args.export_path,
        pubmed_query=args.pubmed_query,
    )


def normalize_theme_tokens(theme: str) -> list[str]:
    raw_parts = [part.strip() for part in theme.replace("；", ",").replace(";", ",").split(",") if part.strip()]
    tokens: list[str] = []
    for part in raw_parts:
        preset_keywords = THEME_PRESETS.get(part)
        if preset_keywords:
            tokens.extend(keyword.lower() for keyword in preset_keywords)
            continue
        alias_keywords = THEME_ALIASES.get(part.lower()) or THEME_ALIASES.get(part)
        if alias_keywords:
            tokens.extend(keyword.lower() for keyword in alias_keywords)
            tokens.append(part.lower())
            continue
        tokens.append(part.lower())
    deduped: list[str] = []
    for token in tokens:
        if token not in deduped:
            deduped.append(token)
    return deduped


def filter_papers_by_theme(papers: list[PaperRecord], theme: str) -> list[PaperRecord]:
    tokens = normalize_theme_tokens(theme)
    if not tokens:
        return papers
    filtered: list[PaperRecord] = []
    for paper in papers:
        haystack = " ".join([
            paper.title,
            paper.abstract,
            paper.summary,
            paper.methodology,
            paper.experiments,
            paper.venue,
            paper.paper_type,
            paper.detail_text,
        ]).lower()
        if any(token in haystack for token in tokens):
            filtered.append(paper)
    return filtered


def create_http_client() -> HttpClient:
    return HttpClient(
        timeout=35,
        retries=4,
        backoff_base=1.0,
        rate_limits={
            "export.arxiv.org": 3.0,
            "api.openreview.net": 1.0,
            "api2.openreview.net": 1.0,
            "papers.nips.cc": 1.0,
            "proceedings.mlr.press": 1.0,
            "www.jmlr.org": 1.0,
            "eutils.ncbi.nlm.nih.gov": 2.0,
            "*": 0.5,
        },
    )


def collect_papers(options: RunOptions) -> tuple[list[PaperRecord], list[SourceResult]]:
    source_names = [name.strip() for name in options.sources.split(",") if name.strip()]
    if not source_names:
        raise ValueError("--sources 不能为空")
    if options.max_results <= 0:
        raise ValueError("--max-results 必须大于 0")
    date_from = parse_date(options.date_from) if options.date_from else None
    if options.date_from and date_from is None:
        raise ValueError("--date-from 格式无效，建议使用 YYYY-MM-DD")

    client = create_http_client()
    llm_config = build_llm_config(options)
    enhancer = OpenAIStyleEnhancer(client, llm_config) if llm_config else None
    sources = build_sources(client, source_names, pubmed_query=options.pubmed_query)
    results: list[SourceResult] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(sources), 5)) as executor:
        future_map = {
            executor.submit(source.fetch, options.max_results, date_from): source.source_name
            for source in sources
        }
        for future in concurrent.futures.as_completed(future_map):
            results.append(future.result())

    ordered_results = sorted(results, key=lambda item: source_names.index(item.source))
    all_papers = [paper for result in ordered_results if not result.error for paper in result.papers]
    papers = filter_papers_by_theme(all_papers, options.theme)
    # 主题筛选无命中时返回空结果而非抛错，让界面展示“无结果”状态。
    if options.theme and not papers:
        return [], ordered_results
    if not papers:
        raise RuntimeError("未抓取到可评分的论文，请调整 --sources、--max-results 或 --date-from 后重试")
    top_papers = rank_top_papers(papers, top_k=5)

    for paper in top_papers:
        if enhancer is not None:
            try:
                enhancer.enrich(paper)
            except Exception as exc:
                paper.summary = f"大模型生成失败，已回退到基础说明：{exc}"
        apply_fallback_summary(paper)

    return top_papers, ordered_results


def export_markdown(options: RunOptions, top_papers: list[PaperRecord], source_results: list[SourceResult]) -> str:
    markdown = render_markdown(
        top_papers,
        source_results,
        llm_enabled=options.llm_enabled,
        generated_at=datetime.now(),
        date_from=options.date_from,
        theme=options.theme,
    )
    if options.export_path:
        output_path = Path(options.export_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8")
    return markdown


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    options = build_run_options(args)
    if args.mode == "web":
        from .webapp import run_web_app

        run_web_app(host=args.host, port=args.port, open_browser=not args.no_browser)
        return 0
    try:
        top_papers, source_results = collect_papers(options)
        markdown = export_markdown(options, top_papers, source_results)
    except Exception as exc:
        print(f"执行失败: {exc}")
        return 1
    if options.export_path:
        print(f"Markdown 已导出到: {options.export_path}")
    else:
        print(markdown)
    return 0