import asyncio

import pytest

from src.services.research_linker import ResearchLinker, source_type

SUMMARY = (
    "Quantum computing uses qubits. Quantum computing relies on superposition and entanglement, "
    "and error correction remains the central obstacle for quantum computing hardware."
)


def results():
    return [
        {"url": "https://www.mit.edu/quantum", "title": "Quantum computing at MIT", "snippet": "qubits superposition"},
        {"url": "https://nist.gov/qc", "title": "NIST quantum program", "snippet": "error correction"},
        {"url": "https://physics.org/q", "title": "Quantum primer", "snippet": "entanglement"},
        {"url": "https://arxiv.org/abs/1", "title": "Surface codes for qubits", "snippet": "error correction"},
        {"url": "https://facebook.com/quantum", "title": "Quantum group", "snippet": ""},
        {"url": "https://en.wikipedia.org/wiki/Quantum", "title": "Quantum", "snippet": ""},
        {"url": "https://randomblog.com/q", "title": "Quantum blog", "snippet": ""},
        {"url": "https://notmit.edu.evil.com/q", "title": "phish", "snippet": ""},
        {"url": "https://www.mit.edu/other", "title": "Another MIT page", "snippet": "qubits"},
    ]


def test_source_type():
    assert source_type("cs.stanford.edu") == ".edu"
    assert source_type("nasa.gov") == ".gov"
    assert source_type("arxiv.org") == "publication"
    assert source_type("example.org") == ".org"
    assert source_type("example.com") is None
    assert source_type("evil.com") is None


def test_extract_concepts():
    c = ResearchLinker.extract_concepts(SUMMARY)
    assert "quantum computing" in c and "the" not in c


def test_rank_filters_and_dedups():
    linker = ResearchLinker("k")
    links = linker.rank(results(), ["quantum computing", "qubits"], 5)
    urls = [l.url for l in links]
    assert not any(x in u for u in urls for x in ("facebook", "wikipedia", "randomblog", "evil"))
    assert sum(u.startswith("https://www.mit.edu") for u in urls) == 1  # one per domain
    assert all(0 <= l.relevance_score <= 1 for l in links)
    assert [l.relevance_score for l in links] == sorted((l.relevance_score for l in links), reverse=True)
    assert all(l.source_type in (".edu", ".gov", ".org", "publication") for l in links)


def test_rank_limit():
    assert len(ResearchLinker("k").rank(results(), ["quantum"], 2)) == 2


async def test_generate_links(monkeypatch):
    linker = ResearchLinker("k", retry_delay=0)

    async def fake(self, session, q):
        return results()

    monkeypatch.setattr(ResearchLinker, "_search", fake)
    links = await linker.generate_links(SUMMARY, 5)
    assert 1 <= len(links) <= 5


async def test_search_failure_returns_empty(monkeypatch):
    async def boom(self, session, q):
        raise RuntimeError("down")

    monkeypatch.setattr(ResearchLinker, "_search", boom)
    assert await ResearchLinker("k").generate_links(SUMMARY) == []


async def test_disabled_provider():
    assert await ResearchLinker("", "none").generate_links(SUMMARY) == []


async def test_concurrent(monkeypatch):
    async def fake(self, session, q):
        await asyncio.sleep(0.01)
        return results()

    monkeypatch.setattr(ResearchLinker, "_search", fake)
    linker = ResearchLinker("k")
    out = await asyncio.gather(*(linker.generate_links(SUMMARY, 3) for _ in range(4)))
    assert all(len(o) <= 3 and o for o in out)


def test_parse_serpapi():
    l = ResearchLinker("k", "serpapi")
    assert l._parse({"organic_results": [{"link": "u", "title": "t", "snippet": "s"}]}) == [
        {"url": "u", "title": "t", "snippet": "s"}
    ]
