"""Shared LLM factory for all agents."""

from __future__ import annotations

from google.adk.models.google_llm import Gemini

from app.config import settings


def make_llm() -> Gemini:
    return Gemini(model=settings.LLM_MODEL)
