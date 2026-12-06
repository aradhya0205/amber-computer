"""Optional LLM integration (Anthropic Claude).

Role is deliberately limited: the LLM writes a plain-language executive
summary of the *already computed* decision. It never changes statuses,
totals or the outcome, and it is only active when AMBER_LLM_PROVIDER=anthropic
and ANTHROPIC_API_KEY is set. Without them AMBER runs in deterministic mode
and says so in the UI – it never pretends an LLM is connected.
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from ..config import settings

log = logging.getLogger("amber.llm")

SYSTEM = (
    "You are a procurement analyst writing a short executive summary of a supplier evaluation. "
    "Use ONLY the facts in the JSON provided. Do not change any status, number or outcome, do not add "
    "suppliers, prices or specifications that are not present, and state unresolved issues plainly. "
    "Write 4-7 sentences in plain English for a non-technical approver."
)


class ClaudeSummarizer:
    def __init__(self, model: Optional[str] = None):
        import anthropic  # imported lazily so the app runs without the SDK configured

        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
        self.model = model or settings.llm_model

    def summarize(self, decision: dict) -> dict:
        import anthropic

        facts = {k: decision[k] for k in ("outcome", "leading_candidate", "recommended_supplier", "base_currency",
                                          "explanation", "unresolved_issues", "confidence_level")}
        facts["suppliers"] = [{k: r[k] for k in ("supplier", "status", "comparable_total", "known_total_base", "reasons")}
                              for r in decision["suppliers"]]
        try:
            resp = self.client.beta.messages.create(
                model=self.model,
                max_tokens=2000,
                system=SYSTEM,
                output_config={"effort": "low"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                messages=[{"role": "user", "content": "Evaluation JSON:\n" + json.dumps(facts, default=str)}],
            )
        except anthropic.APIStatusError as exc:
            log.warning("LLM summary failed: %s", exc)
            return {"text": None, "model": self.model, "error": f"API error {exc.status_code}"}
        except anthropic.APIConnectionError as exc:
            return {"text": None, "model": self.model, "error": f"Connection error: {exc}"}
        if resp.stop_reason == "refusal":
            return {"text": None, "model": self.model, "error": "Model declined to summarise"}
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        return {"text": text, "model": self.model, "error": None,
                "label": "AI-generated summary of the rule-based result – verify against the evidence"}


def get_llm():
    """Return a summarizer when configured, else None (deterministic mode)."""
    if not settings.llm_enabled:
        return None
    try:
        return ClaudeSummarizer()
    except Exception as exc:  # pragma: no cover
        log.warning("LLM unavailable: %s", exc)
        return None


def llm_status() -> dict:
    if settings.llm_provider != "anthropic":
        return {"connected": False, "mode": "deterministic",
                "message": "Local deterministic mode – rule-based agents, no LLM connected (AMBER_LLM_PROVIDER=none)."}
    if not settings.anthropic_api_key_present:
        return {"connected": False, "mode": "deterministic",
                "message": "AMBER_LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set – running deterministic mode."}
    return {"connected": True, "mode": "llm-assisted", "model": settings.llm_model,
            "message": f"Claude ({settings.llm_model}) configured for executive summaries. Decisions remain rule-based. "
                       f"Connection is tested on first use."}
