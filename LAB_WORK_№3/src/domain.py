from hashlib import sha256
import json
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class MessageInput(BaseModel):
    author: Literal['business', 'csm', 'support', 'assistant', 'system']
    text: str  # Оригинал: не strip, не lower.

    @field_validator('author', mode='before')
    @classmethod
    def normalize_author(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class DialogInput(BaseModel):
    sample_id: str = Field(min_length=1, max_length=200)
    business_id: str = Field(min_length=1, max_length=200)
    segment: str | None = Field(default=None, max_length=200)
    messages: list[MessageInput] = Field(min_length=1)

    @field_validator('sample_id', 'business_id', 'segment', mode='before')
    @classmethod
    def normalize_metadata(cls, value):
        return value.strip() if isinstance(value, str) else value


def content_hash(dialog: DialogInput) -> str:
    canonical = json.dumps(dialog.model_dump(), ensure_ascii=False,
                           sort_keys=True, separators=(',', ':'))
    return sha256(canonical.encode()).hexdigest()


class EvidenceCandidate(BaseModel):
    message_ref: int  # Позиция сообщения внутри Dialog, с нуля.
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1)
    source: Literal['business', 'csm']
    csm_experience: Literal['direct', 'retelling'] | None = None
    quality: Literal['low', 'medium', 'high']
    confidence: float = Field(ge=0, le=1)
    severity: Literal['low', 'medium', 'high']
    taxonomy_tags: list[str]


class Extraction(BaseModel):
    types: list[str] = Field(min_length=1)
    noise: bool
    evidence: list[EvidenceCandidate]


class JobCandidate(BaseModel):
    situation: str = Field(min_length=1)
    desired_progress: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    evidence_refs: list[int]  # Индексы в переданном списке валидной фактуры.
    proposed_solutions: list[str] = Field(default_factory=list)


class JobExtraction(BaseModel):
    jobs: list[JobCandidate]


class EvidenceValidator:
    def __init__(self, taxonomy_tags: frozenset[str]):
        self.taxonomy_tags = taxonomy_tags

    def validate(self, candidate: EvidenceCandidate, messages: list[dict]) -> str | None:
        if not 0 <= candidate.message_ref < len(messages):
            return 'unknown_message'
        message = messages[candidate.message_ref]
        if message['author'] not in {'business', 'csm'} or candidate.source != message['author']:
            return 'invalid_author'
        if (candidate.source == 'csm') != (candidate.csm_experience is not None):
            return 'invalid_source_type'
        text = message['text']
        if not 0 <= candidate.start < candidate.end <= len(text) or text[candidate.start:candidate.end] != candidate.quote:
            return 'invalid_quote'
        if not set(candidate.taxonomy_tags) <= self.taxonomy_tags:
            return 'unknown_taxonomy_tag'
        return None


def job_review_reason(candidate: JobCandidate, evidence_count: int, threshold: float) -> str | None:
    if candidate.confidence < threshold:
        return 'low_confidence'
    if not candidate.evidence_refs or any(not 0 <= ref < evidence_count for ref in candidate.evidence_refs):
        return 'insufficient_evidence'
    if not candidate.situation.strip() or not candidate.desired_progress.strip():
        return 'empty_need'
    return None
