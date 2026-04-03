from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass

from .http import HttpClient
from .models import PaperRecord


@dataclass(slots=True)
class LLMConfig:
    api_key: str
    base_url: str
    model: str


class OpenAIStyleEnhancer:
    def __init__(self, client: HttpClient, config: LLMConfig) -> None:
        self.client = client
        self.config = config

    def enrich(self, paper: PaperRecord) -> None:
        payload = {
            "model": self.config.model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是学术论文助手。请只依据给定论文信息进行翻译与点评，不要杜撰。"
                        "返回 JSON，字段必须包括 title_cn、abstract_cn、summary、methodology、methodology_core、"
                        "methodology_architecture、methodology_process、experiments、experiments_datasets、"
                        "experiments_metrics、experiments_findings、experiments_limitations。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "请将标题和摘要翻译为中文，并生成 3 到 5 句精简点评。"
                        "点评请覆盖创新点、潜在应用和阅读建议。"
                        "另外请分别总结论文的方法和实验结果。"
                        "请再把方法拆成 methodology_core、methodology_architecture、methodology_process 三个字段。"
                        "请把实验拆成 experiments_datasets、experiments_metrics、experiments_findings、experiments_limitations 四个字段。"
                        "methodology 字段写 4 到 6 句总述；experiments 字段写 3 到 5 句总述。"
                        "如果给定信息不足，请明确写‘给定信息未明确说明’，不要编造。\n\n"
                        f"Title: {paper.title}\n"
                        f"Abstract: {paper.abstract}\n"
                        f"Detail Text: {paper.detail_text[:6000]}\n"
                        f"Venue: {paper.venue}\n"
                        f"Date: {paper.date}\n"
                        f"Authors: {', '.join(paper.authors)}"
                    ),
                },
            ],
        }
        response = self.client.post_json(
            url=f"{self.config.base_url.rstrip('/')}/chat/completions",
            payload=payload,
            headers={"Authorization": f"Bearer {self.config.api_key}"},
        )
        content = response["choices"][0]["message"]["content"]
        parsed = self._extract_json(content)
        paper.title_cn = self._clean(parsed.get("title_cn", ""))
        paper.abstract_cn = self._clean(parsed.get("abstract_cn", ""))
        paper.summary = self._clean(parsed.get("summary", ""))
        paper.methodology = self._clean(parsed.get("methodology", ""))
        paper.methodology_core = self._clean(parsed.get("methodology_core", ""))
        paper.methodology_architecture = self._clean(parsed.get("methodology_architecture", ""))
        paper.methodology_process = self._clean(parsed.get("methodology_process", ""))
        paper.experiments = self._clean(parsed.get("experiments", ""))
        paper.experiments_datasets = self._clean(parsed.get("experiments_datasets", ""))
        paper.experiments_metrics = self._clean(parsed.get("experiments_metrics", ""))
        paper.experiments_findings = self._clean(parsed.get("experiments_findings", ""))
        paper.experiments_limitations = self._clean(parsed.get("experiments_limitations", ""))

    def _extract_json(self, content: str) -> dict:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
            cleaned = re.sub(r"```$", "", cleaned).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, flags=re.S)
            if not match:
                raise RuntimeError("LLM response is not valid JSON")
            return json.loads(match.group(0))

    def _clean(self, value: object) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip()


def build_llm_config(args) -> LLMConfig | None:
    if not args.llm_enabled:
        return None
    api_key = args.api_key or os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise ValueError("启用 --llm-enabled 时必须通过 --api-key 或 OPENAI_API_KEY 提供 API Key")
    base_url = args.llm_base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
    model = args.llm_model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    return LLMConfig(api_key=api_key, base_url=base_url, model=model)


def apply_fallback_summary(paper: PaperRecord) -> None:
    if not paper.summary:
        paper.summary = (
            f"该论文来自 {paper.source} / {paper.venue}，当前评分 {paper.score:.2f}。"
            "在未启用大模型时，建议优先阅读标题和英文摘要判断与当前方向的匹配度。"
        )
    if not paper.title_cn:
        paper.title_cn = "未启用大模型翻译"
    if not paper.abstract_cn:
        paper.abstract_cn = "未启用大模型翻译。可通过 --llm-enabled 打开中文翻译与点评生成。"
    if not paper.methodology:
        paper.methodology = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(
                ("propose", "present", "introduce", "framework", "method", "approach", "model", "algorithm"),
                ("architecture", "module", "component", "pipeline", "training", "inference", "optimization"),
                ("we use", "consists of", "built on", "based on", "designed to"),
            ),
            fallback="给定信息未明确说明完整方法细节，当前只能确认论文围绕题目所述问题提出了相应模型或方法，建议结合原文方法章节进一步阅读。",
        )
    if not paper.methodology_core:
        paper.methodology_core = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("propose", "present", "introduce", "aim", "goal", "task", "problem"),),
            fallback="给定信息未明确说明方法的核心问题定义与总体思路。",
        )
    if not paper.methodology_architecture:
        paper.methodology_architecture = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("architecture", "module", "component", "framework", "block", "network", "pipeline"),),
            fallback="给定信息未明确说明模型结构或关键模块设计。",
        )
    if not paper.methodology_process:
        paper.methodology_process = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("training", "train", "inference", "optimization", "decode", "sampling", "pipeline"),),
            fallback="给定信息未明确说明训练、推理或优化流程。",
        )
    if not paper.experiments:
        paper.experiments = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(
                ("experiment", "result", "evaluate", "outperform", "performance", "accuracy", "benchmark", "demonstrate"),
                ("dataset", "baseline", "metric", "comparison", "ablation", "sota", "state-of-the-art"),
                ("improve", "gain", "better", "robust", "generalization"),
            ),
            fallback="给定信息未明确说明完整实验设置与结果，当前只能确认论文包含实验验证或结果报告，建议查看原文实验章节获取数据集、指标和对比细节。",
        )
    if not paper.experiments_datasets:
        paper.experiments_datasets = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("dataset", "datasets", "benchmark", "corpus", "task", "evaluation set"),),
            fallback="给定信息未明确说明实验所用数据集或评测任务。",
        )
    if not paper.experiments_metrics:
        paper.experiments_metrics = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("metric", "metrics", "accuracy", "f1", "auc", "bleu", "rouge", "baseline", "comparison"),),
            fallback="给定信息未明确说明评测指标或对比基线。",
        )
    if not paper.experiments_findings:
        paper.experiments_findings = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("outperform", "improve", "better", "gain", "result", "performance", "robust", "generalization"),),
            fallback="给定信息未明确说明主要实验结论。",
        )
    if not paper.experiments_limitations:
        paper.experiments_limitations = _compose_detailed_section(
            text=paper.detail_text or paper.abstract,
            keyword_groups=(("limitation", "limitations", "future work", "however", "cost", "trade-off", "challenging"),),
            fallback="给定信息未明确说明实验局限性或后续改进方向。",
        )


def _pick_sentence_groups(text: str, keywords: tuple[str, ...], max_sentences: int = 2) -> list[str]:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return []
    sentences = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+", cleaned) if part.strip()]
    matched: list[str] = []
    for sentence in sentences:
        lowered = sentence.lower()
        if any(keyword in lowered for keyword in keywords):
            if sentence not in matched:
                matched.append(sentence)
            if len(matched) >= max_sentences:
                break
    return matched


def _compose_detailed_section(
    *,
    text: str,
    keyword_groups: tuple[tuple[str, ...], ...],
    fallback: str,
) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return fallback
    selected: list[str] = []
    for keywords in keyword_groups:
        for sentence in _pick_sentence_groups(cleaned, keywords, max_sentences=2):
            if sentence not in selected:
                selected.append(sentence)
            if len(selected) >= 4:
                break
        if len(selected) >= 4:
            break
    if len(selected) < 2:
        sentences = [part.strip() for part in re.split(r"(?<=[.!?。！？])\s+", cleaned) if part.strip()]
        for sentence in sentences:
            if sentence not in selected:
                selected.append(sentence)
            if len(selected) >= 3:
                break
    if not selected:
        return fallback
    return " ".join(selected)