from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .models import PaperRecord
from .sources import parse_date


VENUE_WEIGHTS = {
    "NeurIPS": 0.94,
    "ICML": 0.92,
    "JMLR": 0.86,
    "PubMed": 0.84,
    "arXiv": 0.72,
}

EXCELLENCE_PATTERNS = (
    ("Best Paper", ("best paper", "best student paper", "test of time award", "paper award winner"), 0.12),
    ("Outstanding", ("outstanding paper", "distinguished paper", "award candidate"), 0.1),
    ("Oral", ("oral presentation", "oral", "invited oral"), 0.08),
    ("Spotlight", ("spotlight", "highlight paper"), 0.06),
    ("Finalist", ("finalist", "nominee", "shortlist"), 0.04),
)


@dataclass(slots=True)
class PaperRater:
    now: datetime

    def rate(self, paper: PaperRecord) -> float:
        recency = self._recency_score(paper.date)
        venue = VENUE_WEIGHTS.get(paper.source, 0.65)
        innovation = self._innovation_score(paper)
        accessibility = self._accessibility_score(paper)
        citation_estimate = self._citation_estimate(paper, venue, recency)
        excellence_bonus = self._excellence_bonus(paper)
        weighted = (
            recency * 0.25
            + venue * 0.25
            + innovation * 0.22
            + accessibility * 0.13
            + citation_estimate * 0.15
        )
        weighted = min(weighted + excellence_bonus, 1.0)
        paper.score = round(weighted * 100, 2)
        return paper.score

    def _recency_score(self, date_value: str) -> float:
        parsed = parse_date(date_value)
        if parsed is None:
            return 0.45
        age_days = max((self.now - parsed).days, 0)
        if age_days <= 30:
            return 1.0
        if age_days <= 90:
            return 0.9
        if age_days <= 180:
            return 0.78
        if age_days <= 365:
            return 0.62
        return 0.45

    def _innovation_score(self, paper: PaperRecord) -> float:
        haystack = f"{paper.title} {paper.abstract}".lower()
        positive_keywords = (
            "novel",
            "new",
            "first",
            "scalable",
            "efficient",
            "unified",
            "framework",
            "foundation",
            "agent",
            "reasoning",
            "multimodal",
        )
        score = 0.45
        score += min(sum(keyword in haystack for keyword in positive_keywords) * 0.07, 0.35)
        if paper.paper_type == "survey":
            score -= 0.12
        if paper.paper_type == "resource":
            score += 0.05
        return max(0.0, min(score, 1.0))

    def _accessibility_score(self, paper: PaperRecord) -> float:
        score = 0.2
        if paper.url:
            score += 0.25
        if paper.abstract:
            score += 0.25
        if paper.doi:
            score += 0.15
        if paper.source in {"arXiv", "JMLR"}:
            score += 0.15
        return min(score, 1.0)

    def _citation_estimate(self, paper: PaperRecord, venue: float, recency: float) -> float:
        impact_component = min((paper.impact_factor or 0.0) / 50.0, 1.0)
        title_bonus = 0.1 if any(token in paper.title.lower() for token in ("benchmark", "foundation", "transformer", "agent")) else 0.0
        return min(0.35 * venue + 0.25 * recency + 0.3 * impact_component + title_bonus, 1.0)

    def _excellence_bonus(self, paper: PaperRecord) -> float:
        haystack = " ".join([paper.title, paper.venue, paper.abstract, paper.detail_text]).lower()
        for tag, keywords, bonus in EXCELLENCE_PATTERNS:
            if any(keyword in haystack for keyword in keywords):
                paper.excellence_tag = tag
                return bonus
        paper.excellence_tag = ""
        return 0.0


def rank_top_papers(papers: list[PaperRecord], top_k: int = 5) -> list[PaperRecord]:
    rater = PaperRater(now=datetime.utcnow())
    for paper in papers:
        rater.rate(paper)
    ranked = sorted(papers, key=lambda item: item.score, reverse=True)
    return ranked[:top_k]