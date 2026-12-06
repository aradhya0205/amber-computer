"""LLM integration is optional, clearly labelled, and never changes decisions."""
from types import SimpleNamespace

from amber.agents import llm


def test_deterministic_mode_without_key():
    assert llm.get_llm() is None
    st = llm.llm_status()
    assert st["connected"] is False and "deterministic" in st["message"].lower()


def test_summarizer_uses_only_decision_facts(monkeypatch):
    captured = {}

    class FakeMessages:
        def create(self, **kw):
            captured.update(kw)
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Summary.")])

    s = llm.ClaudeSummarizer.__new__(llm.ClaudeSummarizer)
    s.client = SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages()))
    s.model = "claude-opus-5-5"
    decision = {"outcome": "RECOMMENDED", "leading_candidate": "A", "recommended_supplier": "A", "base_currency": "USD",
                "explanation": ["x"], "unresolved_issues": [], "confidence_level": "HIGH",
                "suppliers": [{"supplier": "A", "status": "QUALIFIED", "comparable_total": 1.0, "known_total_base": 1.0, "reasons": []}]}
    before = dict(decision)
    out = s.summarize(decision)
    assert out["text"] == "Summary." and "verify" in out["label"]
    assert decision == before  # summary never mutates the decision
    assert captured["model"] == "claude-opus-5-5" and "Do not change any status" in captured["system"]
