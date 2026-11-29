"""Validated assistant and batch output records."""
from typing import Any
from pydantic import BaseModel, Field


class Source(BaseModel):
    document: str
    page: int = Field(ge=1)


class AssistantResult(BaseModel):
    answer: str
    sources: list[Source] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    stopped: bool = False
    error: str | None = None
    trace: list[dict[str, Any]] = Field(default_factory=list)
    model_calls: int = Field(default=0, ge=0)
    diagnostics: list[str] = Field(default_factory=list)
    citation_resolutions: list[dict[str, Any]] = Field(default_factory=list)
    evidence_checks: list[dict[str, Any]] = Field(default_factory=list)
    stage_trace: list[dict[str, Any]] = Field(default_factory=list)
    tool_outputs: list[dict[str, Any]] = Field(default_factory=list)


class AnswerRecord(AssistantResult):
    question_id: str
