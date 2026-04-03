from __future__ import annotations

import re
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape

from .http import HttpClient
from .models import PaperRecord, SourceResult


DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y-%m",
    "%Y",
)

SOURCE_IMPACT_FACTORS = {
    "JMLR": 8.8,
    "NeurIPS": None,
    "ICML": None,
    "arXiv": None,
    "PubMed": None,
}


def clean_text(text: str) -> str:
    text = unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def clean_page_text(text: str, limit: int = 8000) -> str:
    normalized = unescape(text or "")
    normalized = re.sub(r"<script[^>]*>.*?</script>", " ", normalized, flags=re.I | re.S)
    normalized = re.sub(r"<style[^>]*>.*?</style>", " ", normalized, flags=re.I | re.S)
    normalized = clean_text(normalized)
    return normalized[:limit]


def parse_date(value: str) -> datetime | None:
    candidate = (value or "").strip()
    if not candidate:
        return None
    for fmt in DATE_FORMATS:
        try:
            expected_length = {
                "%Y-%m-%d": 10,
                "%Y/%m/%d": 10,
                "%Y-%m": 7,
                "%Y": 4,
            }[fmt]
            return datetime.strptime(candidate[:expected_length], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(candidate.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    try:
        return parsedate_to_datetime(candidate).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def format_date(value: str) -> str:
    parsed = parse_date(value)
    return parsed.strftime("%Y-%m-%d") if parsed else value.strip()


def normalize_authors(text: str) -> list[str]:
    if not text:
        return []
    items = re.split(r",|;| and ", text)
    return [clean_text(item) for item in items if clean_text(item)]


def detect_paper_type(title: str, abstract: str) -> str:
    haystack = f"{title} {abstract}".lower()
    if any(keyword in haystack for keyword in ("survey", "review", "benchmark", "tutorial")):
        return "survey"
    if any(keyword in haystack for keyword in ("dataset", "corpus", "benchmark")):
        return "resource"
    if any(keyword in haystack for keyword in ("system", "platform", "toolkit", "pipeline")):
        return "system"
    return "research"


def filter_by_date(papers: list[PaperRecord], date_from: datetime | None) -> list[PaperRecord]:
    if date_from is None:
        return papers
    filtered: list[PaperRecord] = []
    for paper in papers:
        published_at = parse_date(paper.date)
        if published_at and published_at >= date_from:
            filtered.append(paper)
    return filtered


@dataclass(slots=True)
class BaseSource:
    client: HttpClient
    source_name: str

    def fetch(self, max_results: int, date_from: datetime | None = None) -> SourceResult:
        try:
            papers = self._fetch(max_results=max_results, date_from=date_from)
            return SourceResult(source=self.source_name, papers=filter_by_date(papers, date_from))
        except Exception as exc:
            return SourceResult(source=self.source_name, error=str(exc))

    def _fetch(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        raise NotImplementedError

    def _build_paper(
        self,
        *,
        title: str,
        abstract: str,
        authors: list[str],
        venue: str,
        date: str,
        doi: str,
        url: str,
        detail_text: str = "",
    ) -> PaperRecord:
        return PaperRecord(
            title=clean_text(title),
            abstract=clean_text(abstract),
            authors=authors,
            venue=venue,
            date=format_date(date),
            doi=doi.strip(),
            url=url.strip(),
            source=self.source_name,
            impact_factor=SOURCE_IMPACT_FACTORS.get(self.source_name),
            paper_type=detect_paper_type(title, abstract),
            detail_text=clean_page_text(detail_text or abstract),
        )

    def _safe_fetch_detail_text(self, url: str) -> str:
        try:
            return clean_page_text(self.client.get_text(url))
        except Exception:
            return ""


class ArxivSource(BaseSource):
    def __init__(self, client: HttpClient) -> None:
        super().__init__(client=client, source_name="arXiv")

    def _fetch(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        query = urllib.parse.urlencode(
            {
                "search_query": "cat:cs.AI",
                "start": 0,
                "max_results": max(max_results, 8),
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            }
        )
        xml_text = self.client.get_text(f"https://export.arxiv.org/api/query?{query}")
        root = ET.fromstring(xml_text)
        namespace = {"atom": "http://www.w3.org/2005/Atom"}
        papers: list[PaperRecord] = []
        for entry in root.findall("atom:entry", namespace):
            url_value = ""
            for link_node in entry.findall("atom:link", namespace):
                if link_node.attrib.get("rel") == "alternate":
                    url_value = link_node.attrib.get("href", "")
                    break
            papers.append(
                self._build_paper(
                    title=entry.findtext("atom:title", default="", namespaces=namespace),
                    abstract=entry.findtext("atom:summary", default="", namespaces=namespace),
                    authors=[
                        clean_text(author.text or "")
                        for author in entry.findall("atom:author/atom:name", namespace)
                    ],
                    venue="arXiv",
                    date=entry.findtext("atom:published", default="", namespaces=namespace),
                    doi=entry.findtext("atom:doi", default="", namespaces=namespace),
                    url=url_value,
                    detail_text=entry.findtext("atom:summary", default="", namespaces=namespace),
                )
            )
            if len(papers) >= max_results:
                break
        return papers


class NeurIPSSource(BaseSource):
    def __init__(self, client: HttpClient) -> None:
        super().__init__(client=client, source_name="NeurIPS")

    def _fetch(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        homepage = self.client.get_text("https://papers.nips.cc/")
        years = re.findall(r"/paper_files/paper/(\d{4})", homepage)
        if not years:
            raise RuntimeError("Unable to discover the latest NeurIPS proceedings year")
        latest_year = max(years)
        proceedings_html = self.client.get_text(f"https://papers.nips.cc/paper_files/paper/{latest_year}")
        items = re.findall(
            r'<a[^>]+class="paper-title"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
            r'<p[^>]+class="paper-authors"[^>]*>(.*?)</p>',
            proceedings_html,
            flags=re.S,
        )
        papers: list[PaperRecord] = []
        for href, title_html, authors_html in items[: max_results * 2]:
            detail_url = urllib.parse.urljoin("https://papers.nips.cc/", href)
            detail_html = self.client.get_text(detail_url)
            abstract = self._extract_first(r'<p class="paper-abstract">(.*?)</p>', detail_html)
            doi = self._extract_first(r'doi\.org/([^"<\s]+)', detail_html)
            papers.append(
                self._build_paper(
                    title=clean_text(title_html),
                    abstract=abstract,
                    authors=normalize_authors(clean_text(authors_html)),
                    venue=f"NeurIPS {latest_year}",
                    date=f"{latest_year}-12-01",
                    doi=doi,
                    url=detail_url,
                    detail_text=detail_html,
                )
            )
            if len(papers) >= max_results:
                break
        return papers

    def _extract_first(self, pattern: str, text: str) -> str:
        match = re.search(pattern, text, flags=re.I | re.S)
        return clean_text(match.group(1)) if match else ""


class ICMLSource(BaseSource):
    def __init__(self, client: HttpClient) -> None:
        super().__init__(client=client, source_name="ICML")

    def _fetch(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        try:
            return self._fetch_from_openreview(max_results=max_results, date_from=date_from)
        except Exception as openreview_exc:
            try:
                return self._fetch_from_pmlr(max_results=max_results, date_from=date_from)
            except Exception as pmlr_exc:
                raise RuntimeError(
                    "ICML fetch failed via OpenReview and PMLR fallback. "
                    f"OpenReview: {openreview_exc}; PMLR: {pmlr_exc}"
                ) from pmlr_exc

    def _fetch_from_openreview(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        current_year = datetime.utcnow().year
        papers: list[PaperRecord] = []
        # Probe recent years to find the latest ICML venue that has public accepted papers.
        for year in range(current_year, current_year - 6, -1):
            notes = self._query_openreview_notes(year=year, limit=max(max_results * 5, 60))
            if not notes:
                continue
            for note in notes:
                content = note.get("content") or {}
                title = self._extract_or_content_text(content.get("title"))
                abstract = self._extract_or_content_text(content.get("abstract"))
                authors = self._extract_or_content_list(content.get("authors"))
                note_id = note.get("id") or ""
                date_value = self._openreview_date_to_str(note, year)
                if not title or not abstract:
                    continue
                papers.append(
                    self._build_paper(
                        title=title,
                        abstract=abstract,
                        authors=authors,
                        venue=f"ICML {year}",
                        date=date_value,
                        doi=self._extract_or_content_text(content.get("doi")),
                        url=f"https://openreview.net/forum?id={note_id}" if note_id else "",
                        detail_text=abstract,
                    )
                )
                if len(papers) >= max_results:
                    return papers
            if papers:
                return papers[:max_results]
        raise RuntimeError("OpenReview did not return usable ICML papers")

    def _query_openreview_notes(self, year: int, limit: int) -> list[dict]:
        request_limit = min(max(limit, 20), 200)
        venue_id = f"ICML.cc/{year}/Conference"
        candidates = [
            {
                "content.venueid": venue_id,
                "details": "replyCount",
                "offset": 0,
                "limit": request_limit,
            },
            {
                "content.venue": f"ICML {year} Conference",
                "details": "replyCount",
                "offset": 0,
                "limit": request_limit,
            },
            {
                "invitation": f"ICML.cc/{year}/Conference/-/Blind_Submission",
                "details": "replyCount",
                "offset": 0,
                "limit": request_limit,
            },
            {
                "invitation": f"ICML.cc/{year}/Conference/-/Submission",
                "details": "replyCount",
                "offset": 0,
                "limit": request_limit,
            },
        ]
        api_hosts = [
            "https://api.openreview.net/notes?",
            "https://api2.openreview.net/notes?",
        ]
        for host in api_hosts:
            for params in candidates:
                try:
                    url = host + urllib.parse.urlencode(params)
                    payload = self.client.get_json(url)
                    notes = payload.get("notes")
                    if isinstance(notes, list) and notes:
                        return notes
                except Exception:
                    continue
        return []

    def _openreview_date_to_str(self, note: dict, fallback_year: int) -> str:
        for key in ("pdate", "cdate", "tcdate", "tmdate"):
            value = note.get(key)
            if isinstance(value, int) and value > 0:
                try:
                    dt = datetime.utcfromtimestamp(value / 1000.0)
                    return dt.strftime("%Y-%m-%d")
                except Exception:
                    continue
        return f"{fallback_year}-07-01"

    def _extract_or_content_text(self, value: object) -> str:
        if isinstance(value, str):
            return clean_text(value)
        if isinstance(value, dict):
            if isinstance(value.get("value"), str):
                return clean_text(value["value"])
            if isinstance(value.get("text"), str):
                return clean_text(value["text"])
        return ""

    def _extract_or_content_list(self, value: object) -> list[str]:
        if isinstance(value, list):
            return [clean_text(str(item)) for item in value if clean_text(str(item))]
        if isinstance(value, dict):
            inner = value.get("value")
            if isinstance(inner, list):
                return [clean_text(str(item)) for item in inner if clean_text(str(item))]
        return []

    def _fetch_from_pmlr(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        homepage = self.client.get_text("https://proceedings.mlr.press/")
        proceedings_url = self._discover_latest_proceedings_url(homepage)
        proceedings_html = self.client.get_text(proceedings_url)
        latest_year = self._extract_year(proceedings_html) or str(datetime.utcnow().year)
        items = re.findall(
            r'<div class="paper">\s*<p class="title">(.*?)</p>\s*<p class="details">\s*'
            r'<span class="authors">(.*?)</span>;\s*<span class="info">(.*?)</span>\s*</p>\s*'
            r'<p class="links">\s*\[<a href="([^"]+)">abs</a>\]'
            r'(?:\[<a href="([^"]+)"[^>]*>Download PDF</a>\])?.*?'
            r'(?:\[<a href="([^"]+)"[^>]*>Software</a>\])?',
            proceedings_html,
            flags=re.S | re.I,
        )
        papers: list[PaperRecord] = []
        for title_html, authors_html, info_html, abs_href, _pdf_href, _code_href in items[: max_results * 2]:
            detail_url = urllib.parse.urljoin(proceedings_url, abs_href)
            detail_html = self.client.get_text(detail_url)
            abstract = self._extract_first(r'<div id="abstract" class="abstract">(.*?)</div>', detail_html)
            doi = self._extract_first(r'doi\.org/([^"<\s]+)', detail_html)
            papers.append(
                self._build_paper(
                    title=clean_text(title_html),
                    abstract=abstract,
                    authors=normalize_authors(clean_text(authors_html)),
                    venue=f"ICML {latest_year}" if latest_year else clean_text(info_html) or "ICML",
                    date=f"{latest_year}-07-01",
                    doi=doi,
                    url=detail_url,
                    detail_text=detail_html,
                )
            )
            if len(papers) >= max_results:
                break
        return papers

    def _extract_first(self, pattern: str, text: str) -> str:
        match = re.search(pattern, text, flags=re.I | re.S)
        return clean_text(match.group(1)) if match else ""

    def _discover_latest_proceedings_url(self, homepage: str) -> str:
        icml_candidates: list[tuple[int, str]] = []
        all_volumes: list[tuple[int, str]] = []

        # Strategy 1: parse list blocks and search ICML keywords within each block.
        for block in re.findall(r"<li[^>]*>.*?</li>", homepage, flags=re.I | re.S):
            href_match = re.search(r'href="([^"]*?/v(\d+)/?)"', block, flags=re.I)
            if not href_match:
                continue
            volume = int(href_match.group(2))
            url = self._normalize_proceedings_url(href_match.group(1))
            all_volumes.append((volume, url))
            text = clean_text(block).lower()
            if "international conference on machine learning" in text or "icml" in text:
                icml_candidates.append((volume, url))

        # Strategy 2: fallback to anchor context scanning.
        if not icml_candidates:
            for match in re.finditer(r'href="([^"]*?/v(\d+)/?)"', homepage, flags=re.I):
                volume = int(match.group(2))
                url = self._normalize_proceedings_url(match.group(1))
                all_volumes.append((volume, url))
                start = max(0, match.start() - 260)
                end = min(len(homepage), match.end() + 420)
                context = clean_text(homepage[start:end]).lower()
                if "international conference on machine learning" in context or "icml" in context:
                    icml_candidates.append((volume, url))

        if icml_candidates:
            _, latest_url = max(icml_candidates, key=lambda item: item[0])
            return latest_url

        # Strategy 3: as a last resort, choose the latest available PMLR volume.
        if all_volumes:
            _, latest_url = max(all_volumes, key=lambda item: item[0])
            return latest_url

        raise RuntimeError("Unable to discover latest proceedings volume from PMLR homepage")

    def _normalize_proceedings_url(self, href: str) -> str:
        value = href.strip()
        if value.startswith("http://") or value.startswith("https://"):
            return value if value.endswith("/") else f"{value}/"
        return urllib.parse.urljoin("https://proceedings.mlr.press/", value if value.endswith("/") else f"{value}/")

    def _extract_year(self, text: str) -> str:
        matches = re.findall(r"(20\d{2})", text)
        if not matches:
            return ""
        return str(max(int(item) for item in matches))


class JMLRSource(BaseSource):
    def __init__(self, client: HttpClient) -> None:
        super().__init__(client=client, source_name="JMLR")

    def _fetch(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        xml_text = self.client.get_text("https://www.jmlr.org/jmlr.xml")
        root = ET.fromstring(xml_text)
        papers: list[PaperRecord] = []
        for item in root.findall("./channel/item")[: max_results * 2]:
            detail_url = item.findtext("link", default="")
            detail_text = self._safe_fetch_detail_text(detail_url)
            papers.append(
                self._build_paper(
                    title=item.findtext("title", default=""),
                    abstract=item.findtext("description", default=""),
                    authors=normalize_authors(item.findtext("author", default="")),
                    venue="JMLR",
                    date=item.findtext("pubDate", default=""),
                    doi=item.findtext("doi", default=""),
                    url=detail_url,
                    detail_text=detail_text,
                )
            )
            if len(papers) >= max_results:
                break
        return papers


class PubMedSource(BaseSource):
    BASE_QUERY = (
        "machine learning[Title/Abstract] OR "
        "artificial intelligence[Title/Abstract] OR "
        "deep learning[Title/Abstract] OR "
        "language model[Title/Abstract] OR "
        "clinical ai[Title/Abstract]"
    )

    QUERY_ALIASES = {
        "医学ai": ["medical ai", "clinical ai", "healthcare ai", "biomedical"],
        "围术期": ["perioperative", "anesthesia", "anaesthesia", "surgical"],
        "输血": ["transfusion", "blood transfusion", "hemorrhage", "blood loss", "bleeding"],
        "脓毒症": ["sepsis", "septic shock", "infection"],
        "低血压": ["hypotension", "intraoperative hypotension", "low blood pressure"],
    }

    MONTH_MAP = {
        "jan": 1,
        "feb": 2,
        "mar": 3,
        "apr": 4,
        "may": 5,
        "jun": 6,
        "jul": 7,
        "aug": 8,
        "sep": 9,
        "oct": 10,
        "nov": 11,
        "dec": 12,
    }

    def __init__(self, client: HttpClient, extra_query: str = "") -> None:
        super().__init__(client=client, source_name="PubMed")
        self.extra_query = extra_query.strip()

    def _fetch(self, max_results: int, date_from: datetime | None = None) -> list[PaperRecord]:
        search_params = {
            "db": "pubmed",
            "retmode": "json",
            "sort": "pub+date",
            "retmax": str(max(max_results * 3, 20)),
            "term": self._build_query_term(),
        }
        if date_from is not None:
            date_token = date_from.strftime("%Y/%m/%d")
            search_params["datetype"] = "pdat"
            search_params["mindate"] = date_token
            search_params["maxdate"] = datetime.utcnow().strftime("%Y/%m/%d")
        search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urllib.parse.urlencode(search_params)
        search_json = self.client.get_json(search_url)
        id_list = search_json.get("esearchresult", {}).get("idlist", [])
        if not id_list:
            raise RuntimeError("PubMed did not return usable recent papers")

        fetch_params = {
            "db": "pubmed",
            "retmode": "xml",
            "id": ",".join(id_list),
        }
        fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" + urllib.parse.urlencode(fetch_params)
        xml_text = self.client.get_text(fetch_url)
        root = ET.fromstring(xml_text)

        papers: list[PaperRecord] = []
        for article in root.findall(".//PubmedArticle"):
            pmid = self._extract_text(article.find("./MedlineCitation/PMID"))
            article_node = article.find("./MedlineCitation/Article")
            if article_node is None:
                continue
            title = self._extract_text(article_node.find("ArticleTitle"))
            abstract = self._extract_abstract(article_node.find("Abstract"))
            venue = self._extract_text(article_node.find("Journal/Title")) or "PubMed"
            doi = self._extract_doi(article)
            date = self._extract_pub_date(article_node)
            authors = self._extract_authors(article_node)
            url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else ""
            papers.append(
                self._build_paper(
                    title=title,
                    abstract=abstract,
                    authors=authors,
                    venue=venue,
                    date=date,
                    doi=doi,
                    url=url,
                    detail_text=abstract,
                )
            )
            if len(papers) >= max_results:
                break

        if not papers:
            raise RuntimeError("PubMed did not return parsable papers")
        return papers

    def _extract_text(self, node: ET.Element | None) -> str:
        if node is None:
            return ""
        return clean_text(" ".join(node.itertext()))

    def _extract_abstract(self, abstract_node: ET.Element | None) -> str:
        if abstract_node is None:
            return ""
        parts = [clean_text(" ".join(item.itertext())) for item in abstract_node.findall("AbstractText")]
        parts = [part for part in parts if part]
        if parts:
            return " ".join(parts)
        return clean_text(" ".join(abstract_node.itertext()))

    def _extract_authors(self, article_node: ET.Element) -> list[str]:
        authors: list[str] = []
        for author in article_node.findall("AuthorList/Author"):
            collective = self._extract_text(author.find("CollectiveName"))
            if collective:
                authors.append(collective)
                continue
            fore = self._extract_text(author.find("ForeName"))
            last = self._extract_text(author.find("LastName"))
            full_name = f"{fore} {last}".strip()
            if full_name:
                authors.append(full_name)
        return authors

    def _extract_doi(self, article: ET.Element) -> str:
        for id_node in article.findall(".//ArticleId"):
            if (id_node.attrib.get("IdType") or "").lower() == "doi":
                return self._extract_text(id_node)
        return ""

    def _extract_pub_date(self, article_node: ET.Element) -> str:
        article_date = article_node.find("ArticleDate")
        if article_date is not None:
            year = self._extract_text(article_date.find("Year"))
            month = self._extract_text(article_date.find("Month"))
            day = self._extract_text(article_date.find("Day"))
            if year:
                month_value = self._normalize_month(month)
                day_value = day if day.isdigit() else "01"
                return f"{year}-{month_value:02d}-{int(day_value):02d}"

        pub_date = article_node.find("Journal/JournalIssue/PubDate")
        if pub_date is None:
            return ""
        year = self._extract_text(pub_date.find("Year"))
        month = self._extract_text(pub_date.find("Month"))
        day = self._extract_text(pub_date.find("Day"))
        medline_date = self._extract_text(pub_date.find("MedlineDate"))
        if not year and medline_date:
            match = re.search(r"(19|20)\d{2}", medline_date)
            if match:
                year = match.group(0)
        if not year:
            return ""
        month_value = self._normalize_month(month)
        day_value = int(day) if day.isdigit() else 1
        return f"{year}-{month_value:02d}-{day_value:02d}"

    def _normalize_month(self, month: str) -> int:
        token = month.strip().lower()
        if token.isdigit():
            value = int(token)
            return value if 1 <= value <= 12 else 1
        if len(token) >= 3:
            return self.MONTH_MAP.get(token[:3], 1)
        return 1

    def _build_query_term(self) -> str:
        base = f"({self.BASE_QUERY})"
        extra = self._build_extra_query_clause(self.extra_query)
        if not extra:
            return base
        return f"{base} OR ({extra})"

    def _build_extra_query_clause(self, raw_query: str) -> str:
        if not raw_query:
            return ""
        normalized = raw_query.replace("；", ",").replace(";", ",")
        tokens = [item.strip() for item in normalized.split(",") if item.strip()]
        expanded: list[str] = []
        for token in tokens:
            lowered = token.lower()
            alias_values = self.QUERY_ALIASES.get(lowered)
            if alias_values:
                expanded.extend(alias_values)
            else:
                expanded.append(token)
        clauses: list[str] = []
        for token in expanded:
            cleaned = token.strip()
            if not cleaned:
                continue
            lowered = cleaned.lower()
            if "[title/abstract]" in lowered or "[tiab]" in lowered:
                clauses.append(cleaned)
            else:
                clauses.append(f"{cleaned}[Title/Abstract]")
        deduped: list[str] = []
        for clause in clauses:
            if clause not in deduped:
                deduped.append(clause)
        return " OR ".join(deduped)


SOURCE_BUILDERS = {
    "arxiv": ArxivSource,
    "neurips": NeurIPSSource,
    "icml": ICMLSource,
    "jmlr": JMLRSource,
    "pubmed": PubMedSource,
    "nature": PubMedSource,
}


def build_sources(client: HttpClient, names: list[str], pubmed_query: str = "") -> list[BaseSource]:
    sources: list[BaseSource] = []
    for name in names:
        normalized = name.strip().lower()
        builder = SOURCE_BUILDERS.get(normalized)
        if builder is None:
            raise ValueError(f"Unsupported source: {name}")
        if builder is PubMedSource:
            sources.append(builder(client, extra_query=pubmed_query))
        else:
            sources.append(builder(client))
    return sources