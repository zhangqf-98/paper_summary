from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(slots=True)
class PaperRecord:
    title: str
    title_cn: str = ""
    abstract: str = ""
    abstract_cn: str = ""
    authors: list[str] = field(default_factory=list)
    venue: str = ""
    date: str = ""
    doi: str = ""
    url: str = ""
    source: str = ""
    impact_factor: float | None = None
    paper_type: str = "research"
    excellence_tag: str = ""
    score: float = 0.0
    summary: str = ""
    methodology: str = ""
    methodology_core: str = ""
    methodology_architecture: str = ""
    methodology_process: str = ""
    experiments: str = ""
    experiments_datasets: str = ""
    experiments_metrics: str = ""
    experiments_findings: str = ""
    experiments_limitations: str = ""
    detail_text: str = ""

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload.pop("detail_text", None)
        return payload


@dataclass(slots=True)
class SourceResult:
    source: str
    papers: list[PaperRecord] = field(default_factory=list)
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "papers": [paper.to_dict() for paper in self.papers],
            "error": self.error,
        }