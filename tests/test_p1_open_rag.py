"""Open-channel RAG regression: local research leads, not model assertions."""
import pytest

from demo_server import legal_corpus, rag_citations
from test_citation_rag import isolated_retrieval


@pytest.mark.parametrize("evidence", [
    "安全出口处有横杆，疏散通道可能受阻",
    "An emergency exit is crossed by a metal bar.",
    "A blocked doorway obstructs access to the escape route.",
])
def test_open_egress_candidates_are_grounded(monkeypatch, evidence):
    isolated_retrieval(monkeypatch)
    findings = [{"visible_fact": evidence, "risk_candidate": "Requires verification"}]
    summary = rag_citations.retrieve_open_candidates(findings)
    refs = findings[0]["rag_reference_candidates"]
    assert refs and summary["findings_with_candidates"] == 1
    assert {x["source_id"] for x in refs} <= {"fire_law:28", "fire_law:16"}
    assert all(x["citation_status"] == "LOCAL_RETRIEVAL_CANDIDATE_NOT_LEGAL_CONCLUSION"
               and x["applicability"] == "NOT_EVALUATED" for x in refs)
    assert summary["model_selected"] is False
    assert findings[0]["visible_fact"] == evidence


def test_unrelated_or_missing_corpus_never_fabricates(monkeypatch):
    isolated_retrieval(monkeypatch)
    findings = [{"visible_fact": "一张模糊照片", "risk_candidate": "尚不明确"}]
    result = rag_citations.retrieve_open_candidates(findings)
    assert result["status"] == "NO_RELEVANT_ARTICLE_FOUND"
    assert not findings[0]["rag_reference_candidates"]
    monkeypatch.setattr(legal_corpus, "corpus_status", lambda: {"ready": False})
    findings = [{"visible_fact": "安全出口", "risk_candidate": "可能堵塞"}]
    result = rag_citations.retrieve_open_candidates(findings)
    assert result["status"] == "CORPUS_UNAVAILABLE"
    assert not findings[0]["rag_reference_candidates"]
