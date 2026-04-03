#!/usr/bin/env python3

from __future__ import annotations

import concurrent.futures
import dataclasses
import html
import json
import os
import re
import socketserver
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
from typing import Callable


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "latest_papers_web"
CACHE_FILE = BASE_DIR / ".latest_papers_cache.json"
DEFAULT_LIMIT = 5
REQUEST_TIMEOUT = 20
DETAIL_TEXT_LIMIT = 12000

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

cache_lock = threading.Lock()


@dataclasses.dataclass
class Paper:
    source: str
    title: str
    authors: list[str]
    link: str
    published: str = ""
    summary: str = ""
    pdf_url: str = ""
    code_url: str = ""
    meta: str = ""
    venue: str = ""
    recommendation_reason: str = ""
    contributions: list[str] = dataclasses.field(default_factory=list)
    abstract_en: str = ""
    abstract_zh: str = ""
    methodology: str = ""
    experiments: str = ""
    enrichment_mode: str = "basic"
    enrichment_note: str = ""
    detail_text: str = dataclasses.field(default="", repr=False)

    def to_dict(self) -> dict:
        payload = dataclasses.asdict(self)
        payload.pop("detail_text", None)
        return payload


def load_cache_state() -> dict:
    if not CACHE_FILE.exists():
        return {"detail": {}, "llm": {}}
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            payload.setdefault("detail", {})
            payload.setdefault("llm", {})
            return payload
    except Exception:
        pass
    return {"detail": {}, "llm": {}}


CACHE_STATE = load_cache_state()


def persist_cache_state() -> None:
    with cache_lock:
        CACHE_FILE.write_text(
            json.dumps(CACHE_STATE, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def fetch_text(url: str, headers: dict[str, str] | None = None, data: bytes | None = None) -> str:
    request_headers = {"User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers, data=data)
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def strip_tags(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def clean_text(value: str) -> str:
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def parse_namespaced_text(element: ET.Element | None, names: list[str]) -> str:
    if element is None:
        return ""
    for name in names:
        child = element.find(name)
        if child is not None and child.text:
            return clean_text(child.text)
    return ""


def extract_first(pattern: str, text: str) -> str:
    match = re.search(pattern, text, flags=re.S | re.I)
    if not match:
        return ""
    return clean_text(strip_tags(match.group(1)))


def split_sentences(text: str) -> list[str]:
    normalized = clean_text(text)
    if not normalized:
        return []
    parts = re.split(r"(?<=[。！？.!?])\s+", normalized)
    return [part.strip() for part in parts if part.strip()]


def mostly_ascii(text: str) -> bool:
    if not text:
        return False
    ascii_count = sum(1 for char in text if ord(char) < 128)
    return ascii_count / max(len(text), 1) > 0.75


def pick_sentence(text: str, keywords: tuple[str, ...], fallback: str = "") -> str:
    lowered_keywords = tuple(keyword.lower() for keyword in keywords)
    for sentence in split_sentences(text):
        lowered = sentence.lower()
        if any(keyword in lowered for keyword in lowered_keywords):
            return sentence
    return fallback


def find_code_url(text: str) -> str:
    patterns = (
        r"https?://github\.com/[^\s\]\)\"'<>]+",
        r"https?://gitlab\.com/[^\s\]\)\"'<>]+",
        r"https?://bitbucket\.org/[^\s\]\)\"'<>]+",
        r"https?://huggingface\.co/[^\s\]\)\"'<>]+",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return match.group(0)
    return ""


def latest_neurips(limit: int) -> list[Paper]:
    home = fetch_text("https://papers.nips.cc/")
    years = re.findall(r'https://papers\.nips\.cc/paper_files/paper/(\d{4})', home)
    if not years:
        raise RuntimeError("未找到 NeurIPS 年度 proceedings")
    latest_year = max(years)
    page = fetch_text(f"https://papers.nips.cc/paper_files/paper/{latest_year}")
    matches = re.findall(
        r'<a[^>]+class="paper-title"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'<p[^>]+class="paper-authors"[^>]*>(.*?)</p>',
        page,
        flags=re.S,
    )
    papers: list[Paper] = []
    for href, title_html, authors_html in matches[:limit]:
        papers.append(
            Paper(
                source="NeurIPS",
                title=clean_text(strip_tags(title_html)),
                authors=[clean_text(part) for part in strip_tags(authors_html).split(",") if clean_text(part)],
                link=urllib.parse.urljoin("https://papers.nips.cc/", href),
                published=latest_year,
                venue=f"NeurIPS {latest_year}",
                meta="Latest available proceedings",
            )
        )
    return papers


def latest_icml(limit: int) -> list[Paper]:
    home = fetch_text("https://proceedings.mlr.press/")
    candidates = re.findall(
        r'\[Volume\s+(\d+)\]\(https://proceedings\.mlr\.press/v\d+\) Proceedings of ICML (\d{4})',
        home,
    )
    if not candidates:
        raise RuntimeError("未找到 ICML 最新 volume")
    latest_volume, latest_year = max(candidates, key=lambda item: int(item[1]))
    page = fetch_text(f"https://proceedings.mlr.press/v{latest_volume}/")
    matches = re.findall(
        r'<div class="paper">\s*<p class="title">(.*?)</p>\s*<p class="details">\s*'
        r'<span class="authors">(.*?)</span>;\s*<span class="info">(.*?)</span>\s*</p>\s*'
        r'<p class="links">\s*\[<a href="([^"]+)">abs</a>\]'
        r'(?:\[<a href="([^"]+)"[^>]*>Download PDF</a>\])?.*?'
        r'(?:\[<a href="([^"]+)"[^>]*>Software</a>\])?',
        page,
        flags=re.S,
    )
    papers: list[Paper] = []
    for title_html, authors_html, info_html, abs_link, pdf_link, code_link in matches[:limit]:
        papers.append(
            Paper(
                source="ICML",
                title=clean_text(strip_tags(title_html)),
                authors=[clean_text(part) for part in strip_tags(authors_html).split(",") if clean_text(part)],
                link=abs_link,
                pdf_url=pdf_link or "",
                code_url=code_link or "",
                published=latest_year,
                venue=f"ICML {latest_year}",
                meta=clean_text(strip_tags(info_html)),
            )
        )
    return papers


def latest_jmlr(limit: int) -> list[Paper]:
    xml_text = fetch_text("https://www.jmlr.org/jmlr.xml")
    root = ET.fromstring(xml_text)
    papers: list[Paper] = []
    for item in root.findall("./channel/item")[:limit]:
        papers.append(
            Paper(
                source="JMLR",
                title=clean_text(item.findtext("title", default="")),
                authors=[
                    clean_text(part)
                    for part in item.findtext("author", default="").split(",")
                    if clean_text(part)
                ],
                link=clean_text(item.findtext("link", default="")),
                pdf_url=clean_text(item.findtext("pdf", default="")),
                summary=clean_text(item.findtext("description", default="")),
                published=clean_text(item.findtext("pubDate", default="")),
                venue="JMLR",
            )
        )
    return papers


def latest_arxiv(limit: int) -> list[Paper]:
    query = (
        "https://export.arxiv.org/api/query?search_query=cat:cs.AI"
        f"&start=0&max_results={limit}&sortBy=submittedDate&sortOrder=descending"
    )
    xml_text = fetch_text(query)
    root = ET.fromstring(xml_text)
    namespace = {"atom": "http://www.w3.org/2005/Atom"}
    papers: list[Paper] = []
    for entry in root.findall("atom:entry", namespace):
        link = ""
        pdf_url = ""
        for node in entry.findall("atom:link", namespace):
            rel = node.attrib.get("rel", "")
            href = node.attrib.get("href", "")
            title_attr = node.attrib.get("title", "")
            if rel == "alternate" and href:
                link = href
            if title_attr.lower() == "pdf" and href:
                pdf_url = href
        papers.append(
            Paper(
                source="arXiv",
                title=clean_text(entry.findtext("atom:title", default="", namespaces=namespace)),
                authors=[clean_text(node.text or "") for node in entry.findall("atom:author/atom:name", namespace)],
                link=link,
                pdf_url=pdf_url,
                summary=clean_text(entry.findtext("atom:summary", default="", namespaces=namespace)),
                published=clean_text(entry.findtext("atom:published", default="", namespaces=namespace))[:10],
                venue="arXiv cs.AI",
            )
        )
    return papers


def latest_nature(limit: int) -> list[Paper]:
    xml_text = fetch_text("https://www.nature.com/nature.rss")
    root = ET.fromstring(xml_text)
    keywords = (
        "ai",
        "machine learning",
        "artificial intelligence",
        "neural",
        "transformer",
        "language model",
        "llm",
    )
    items = root.findall("{http://purl.org/rss/1.0/}item")
    papers: list[Paper] = []
    for item in items:
        title = parse_namespaced_text(item, ["{http://purl.org/rss/1.0/}title", "{http://purl.org/dc/elements/1.1/}title"])
        summary_html = parse_namespaced_text(item, ["{http://purl.org/rss/1.0/modules/content/}encoded"])
        summary = strip_tags(summary_html)
        haystack = f"{title} {summary}".lower()
        if not any(keyword in haystack for keyword in keywords):
            continue
        papers.append(
            Paper(
                source="Nature",
                title=title,
                authors=[clean_text(node.text or "") for node in item.findall("{http://purl.org/dc/elements/1.1/}creator")],
                link=parse_namespaced_text(item, ["{http://purl.org/rss/1.0/}link", "{http://prismstandard.org/namespaces/basic/2.0/}url"]),
                summary=summary,
                published=parse_namespaced_text(item, ["{http://purl.org/dc/elements/1.1/}date"]),
                meta=parse_namespaced_text(item, ["{http://prismstandard.org/namespaces/basic/2.0/}doi"]),
                venue="Nature",
            )
        )
        if len(papers) >= limit:
            break
    if not papers:
        raise RuntimeError("Nature RSS 中未找到 AI/ML 相关最新论文")
    return papers


SCRAPERS: dict[str, Callable[[int], list[Paper]]] = {
    "NeurIPS": latest_neurips,
    "ICML": latest_icml,
    "JMLR": latest_jmlr,
    "arXiv": latest_arxiv,
    "Nature": latest_nature,
}


def get_detail_cache_key(paper: Paper) -> str:
    return f"{paper.source}|{paper.link}"


def enrich_neurips_detail(paper: Paper, page: str) -> Paper:
    paper.summary = paper.summary or extract_first(r'<p class="paper-abstract">(.*?)</p>\s*</section>', page)
    paper.meta = paper.meta or extract_first(r'<p class="paper-meta">(.*?)</p>', page)
    if not paper.pdf_url:
        relative = extract_first(r'href="([^"]+-Paper-Conference\.pdf)"', page)
        if relative:
            paper.pdf_url = urllib.parse.urljoin(paper.link, relative)
    paper.code_url = paper.code_url or find_code_url(page)
    return paper


def enrich_icml_detail(paper: Paper, page: str) -> Paper:
    paper.summary = paper.summary or extract_first(r'<div id="abstract" class="abstract">(.*?)</div>', page)
    paper.meta = paper.meta or extract_first(r'<div id="info">(.*?)</div>', page)
    paper.code_url = paper.code_url or find_code_url(page)
    return paper


def enrich_jmlr_detail(paper: Paper, page: str) -> Paper:
    paper.summary = paper.summary or extract_first(r'<p class="abstract">(.*?)</p>', page)
    if not paper.meta:
        paper.meta = extract_first(r'<p><b><i>.*?</i></b>;\s*(.*?)</p>', page)
    paper.code_url = paper.code_url or find_code_url(page)
    return paper


def enrich_nature_detail(paper: Paper, page: str) -> Paper:
    paper.summary = paper.summary or extract_first(r'<meta[^>]+name="description"[^>]+content="([^"]+)"', page)
    if not paper.summary:
        paper.summary = extract_first(r'<meta[^>]+property="og:description"[^>]+content="([^"]+)"', page)
    paper.code_url = paper.code_url or find_code_url(page)
    return paper


DETAIL_EXTRACTORS: dict[str, Callable[[Paper, str], Paper]] = {
    "NeurIPS": enrich_neurips_detail,
    "ICML": enrich_icml_detail,
    "JMLR": enrich_jmlr_detail,
    "Nature": enrich_nature_detail,
}


def fetch_paper_detail(paper: Paper) -> Paper:
    if paper.source == "arXiv":
        paper.detail_text = paper.summary
        return paper

    cache_key = get_detail_cache_key(paper)
    cached = CACHE_STATE["detail"].get(cache_key)
    if isinstance(cached, dict):
        paper.summary = cached.get("summary", paper.summary)
        paper.meta = cached.get("meta", paper.meta)
        paper.pdf_url = cached.get("pdf_url", paper.pdf_url)
        paper.code_url = cached.get("code_url", paper.code_url)
        paper.detail_text = cached.get("detail_text", paper.detail_text)
        return paper

    page = fetch_text(paper.link)
    extractor = DETAIL_EXTRACTORS.get(paper.source)
    if extractor:
        paper = extractor(paper, page)
    paper.detail_text = clean_text(strip_tags(page))[:DETAIL_TEXT_LIMIT]
    CACHE_STATE["detail"][cache_key] = {
        "summary": paper.summary,
        "meta": paper.meta,
        "pdf_url": paper.pdf_url,
        "code_url": paper.code_url,
        "detail_text": paper.detail_text,
    }
    persist_cache_state()
    return paper


def basic_enrich_paper(paper: Paper) -> Paper:
    text = paper.summary or paper.detail_text or ""
    english_abstract = text if mostly_ascii(text) else ""
    chinese_abstract = text if not mostly_ascii(text) and re.search(r"[\u4e00-\u9fff]", text) else ""
    method_text = pick_sentence(
        text,
        ("propose", "present", "introduce", "approach", "framework", "method", "model", "algorithm"),
        fallback="当前仅拿到摘要级信息，建议配置大模型后生成更精确的方法总结。",
    )
    experiment_text = pick_sentence(
        text,
        ("show", "demonstrate", "result", "experiment", "evaluate", "outperform", "performance", "accuracy"),
        fallback="当前来源返回的信息不足以可靠总结实验结果。",
    )
    contributions = split_sentences(text)[:3]
    if not contributions:
        contributions = [
            f"该论文来自 {paper.venue or paper.source} 的最新条目。",
            "当前回退模式仅基于摘要和元信息做结构化整理。",
        ]

    paper.abstract_en = english_abstract
    paper.abstract_zh = chinese_abstract or "未配置大模型时，不自动生成中文摘要。"
    paper.recommendation_reason = (
        f"该论文来自 {paper.venue or paper.source} 的最新论文列表，标题聚焦“{paper.title}”，"
        "适合用于快速跟踪该来源当前的研究主题和方法趋势。"
    )
    paper.contributions = contributions
    paper.methodology = method_text
    paper.experiments = experiment_text
    paper.enrichment_mode = "basic"
    paper.enrichment_note = "使用规则提取生成；配置大模型后可获得更完整的中文摘要与结构化解读。"
    return paper


def get_llm_config() -> dict[str, str] | None:
    api_key = os.getenv("PAPER_SUMMARY_LLM_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    model = os.getenv("PAPER_SUMMARY_LLM_MODEL") or os.getenv("OPENAI_MODEL", "")
    base_url = os.getenv("PAPER_SUMMARY_LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    if not api_key or not model:
        return None
    return {
        "api_key": api_key,
        "model": model,
        "base_url": base_url.rstrip("/"),
    }


def describe_llm_config(config: dict[str, str] | None) -> dict:
    if not config:
        return {
            "enabled": False,
            "model": "未配置",
            "baseUrl": "未配置",
        }
    return {
        "enabled": True,
        "model": config["model"],
        "baseUrl": config["base_url"],
    }


def extract_json_object(text: str) -> dict:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?", "", candidate).strip()
        candidate = re.sub(r"```$", "", candidate).strip()
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", candidate, flags=re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def llm_enrich_paper(paper: Paper, config: dict[str, str]) -> Paper:
    cache_key = f"{config['model']}|{paper.source}|{paper.link}"
    cached = CACHE_STATE["llm"].get(cache_key)
    if isinstance(cached, dict):
        paper.recommendation_reason = cached.get("recommendation_reason", "")
        paper.contributions = cached.get("contributions", [])
        paper.abstract_en = cached.get("abstract_en", "")
        paper.abstract_zh = cached.get("abstract_zh", "")
        paper.methodology = cached.get("methodology", "")
        paper.experiments = cached.get("experiments", "")
        paper.enrichment_mode = cached.get("enrichment_mode", "llm")
        paper.enrichment_note = cached.get("enrichment_note", "由大模型基于摘要和详情页生成。")
        return paper

    source_text = clean_text(
        f"标题: {paper.title}\n"
        f"来源: {paper.source}\n"
        f"会议/期刊: {paper.venue}\n"
        f"作者: {', '.join(paper.authors)}\n"
        f"元信息: {paper.meta}\n"
        f"摘要或详情: {(paper.summary or paper.detail_text)[:DETAIL_TEXT_LIMIT]}"
    )
    body = {
        "model": config["model"],
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": (
                    "你是严谨的论文解读助手。只能基于给定论文信息生成结构化内容，不要杜撰。"
                    "如果原文信息不足，请明确说明‘文中未明确说明’。只返回 JSON。"
                ),
            },
            {
                "role": "user",
                "content": (
                    "请基于下面的论文信息，输出 JSON，字段包括: "
                    "recommendation_reason(string), contributions(array of strings, max 3), "
                    "abstract_en(string), abstract_zh(string), methodology(string), experiments(string).\n\n"
                    f"{source_text}"
                ),
            },
        ],
    }
    response_text = fetch_text(
        f"{config['base_url']}/chat/completions",
        headers={
            "Authorization": f"Bearer {config['api_key']}",
            "Content-Type": "application/json",
        },
        data=json.dumps(body).encode("utf-8"),
    )
    response_payload = json.loads(response_text)
    content = response_payload["choices"][0]["message"]["content"]
    parsed = extract_json_object(content)

    paper.recommendation_reason = clean_text(parsed.get("recommendation_reason", ""))
    paper.contributions = [clean_text(item) for item in parsed.get("contributions", []) if clean_text(str(item))][:3]
    paper.abstract_en = clean_text(parsed.get("abstract_en", ""))
    paper.abstract_zh = clean_text(parsed.get("abstract_zh", ""))
    paper.methodology = clean_text(parsed.get("methodology", ""))
    paper.experiments = clean_text(parsed.get("experiments", ""))
    paper.enrichment_mode = "llm"
    paper.enrichment_note = "由大模型基于摘要和详情页生成。"

    CACHE_STATE["llm"][cache_key] = {
        "recommendation_reason": paper.recommendation_reason,
        "contributions": paper.contributions,
        "abstract_en": paper.abstract_en,
        "abstract_zh": paper.abstract_zh,
        "methodology": paper.methodology,
        "experiments": paper.experiments,
        "enrichment_mode": paper.enrichment_mode,
        "enrichment_note": paper.enrichment_note,
    }
    persist_cache_state()
    return paper


def enrich_paper(paper: Paper, llm_config: dict[str, str] | None) -> Paper:
    paper = fetch_paper_detail(paper)
    paper = basic_enrich_paper(paper)
    if not llm_config:
        return paper
    try:
        return llm_enrich_paper(paper, llm_config)
    except Exception as exc:
        paper.enrichment_mode = "basic"
        paper.enrichment_note = f"大模型生成失败，已回退到规则提取: {exc}"
        return paper


def collect_latest(limit: int, source_filter: str = "", keyword: str = "") -> dict:
    selected_sources = [name for name in SCRAPERS if not source_filter or name.lower() == source_filter.lower()]
    results: dict[str, list[dict]] = {}
    errors: dict[str, str] = {}
    llm_config = get_llm_config()

    def run_scraper(source_name: str) -> tuple[str, list[Paper]]:
        papers = SCRAPERS[source_name](limit)
        if keyword:
            lowered = keyword.lower()
            papers = [
                paper
                for paper in papers
                if lowered in paper.title.lower()
                or lowered in paper.summary.lower()
                or any(lowered in author.lower() for author in paper.authors)
            ]
        papers = [enrich_paper(paper, llm_config) for paper in papers]
        return source_name, papers

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, len(selected_sources) or 1)) as executor:
        futures = {executor.submit(run_scraper, source_name): source_name for source_name in selected_sources}
        for future in concurrent.futures.as_completed(futures):
            source_name = futures[future]
            try:
                _, papers = future.result()
                results[source_name] = [paper.to_dict() for paper in papers]
            except Exception as exc:
                errors[source_name] = str(exc)

    ordered = {name: results.get(name, []) for name in selected_sources}
    return {
        "updatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "limit": limit,
        "keyword": keyword,
        "llmEnabled": bool(llm_config),
        "llmConfig": describe_llm_config(llm_config),
        "sources": ordered,
        "errors": errors,
    }


class ThreadingHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class LatestPapersHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/papers":
            self.handle_api(parsed.query)
            return
        if parsed.path in ("/", ""):
            self.path = "/index.html"
        return super().do_GET()

    def log_message(self, format: str, *args):
        return

    def handle_api(self, query: str):
        params = urllib.parse.parse_qs(query)
        source = params.get("source", [""])[0]
        keyword = params.get("q", [""])[0].strip()
        try:
            limit = int(params.get("limit", [str(DEFAULT_LIMIT)])[0])
        except ValueError:
            limit = DEFAULT_LIMIT
        limit = max(1, min(limit, 20))

        try:
            payload = collect_latest(limit=limit, source_filter=source, keyword=keyword)
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
        except Exception as exc:
            body = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.INTERNAL_SERVER_ERROR)

        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    port = 8765
    server = ThreadingHTTPServer(("0.0.0.0", port), LatestPapersHandler)
    print(f"Latest papers server running at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
