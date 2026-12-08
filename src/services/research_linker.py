"""Async research-link discovery via a web search API."""

import asyncio
import logging
import re
from collections import Counter
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import aiohttp

from src.models.schemas import ResearchLink
from src.utils.error_handlers import ExternalServiceError, retry_async

logger = logging.getLogger(__name__)

STOPWORDS = frozenset(
    """a about above after again all also an and any are as at be because been before being between both but by can
    could did do does doing down during each few for from further had has have having he her here hers him his how i if
    in into is it its just like make many may more most much my no nor not now of off on once only or other our out over
    own said same she should so some such than that the their theirs them then there these they this those through to too
    under until up use used very was we were what when where which while who whom why will with would you your video
    speaker discusses explains however within across among often especially""".split()
)
EXCLUDED = (
    "facebook.com", "twitter.com", "x.com", "instagram.com", "tiktok.com", "youtube.com", "youtu.be",
    "reddit.com", "pinterest.com", "quora.com", "linkedin.com", "medium.com", "wikipedia.org", "wikia.com",
    "fandom.com", "stackexchange.com", "stackoverflow.com", "amazon.com", "ebay.com",
)
PUBLISHERS = (
    "arxiv.org", "jstor.org", "pubmed.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov", "nature.com", "science.org",
    "sciencedirect.com", "springer.com", "ieee.org", "acm.org", "plos.org", "wiley.com",
)
NEWS = ("reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "npr.org", "nytimes.com", "theguardian.com")


_COUNTRY_SLD = re.compile(r"\.(?:edu|gov)\.[a-z]{2}$")  # e.g. .edu.au, .gov.uk


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def _matches(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def source_type(host: str) -> Optional[str]:
    if _COUNTRY_SLD.search(host) and host.split(".")[-2] == "edu" or host.endswith(".edu"):
        return ".edu"
    if _COUNTRY_SLD.search(host) and host.split(".")[-2] == "gov" or host.endswith(".gov"):
        return ".gov"
    if _matches(host, PUBLISHERS):
        return "publication"
    if host.endswith(".org"):
        return ".org"
    if _matches(host, NEWS):
        return "news"
    return None


AUTHORITY = {".edu": 1.0, ".gov": 0.95, "publication": 0.95, ".org": 0.8, "news": 0.6}


class ResearchLinker:
    """Stateless between calls: each generate_links() opens (and closes) its own HTTP session."""

    def __init__(self, api_key: str = "", provider: str = "serpapi", timeout: float = 10.0, retry_delay: float = 1.0):
        self.api_key = api_key
        self.provider = provider.lower()
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        self.retry_delay = retry_delay

    async def generate_links(self, summary: str, num_links: int = 5) -> List[ResearchLink]:
        if self.provider == "none" or not self.api_key:
            logger.warning("Research search disabled (provider=%s, key set=%s)", self.provider, bool(self.api_key))
            return []

        concepts = self.extract_concepts(summary)
        if not concepts:
            return []
        queries = self.build_queries(concepts)

        async with aiohttp.ClientSession(timeout=self.timeout) as session:
            batches = await asyncio.gather(*(self._search(session, q) for q in queries), return_exceptions=True)

        raw: List[Dict[str, str]] = []
        for q, batch in zip(queries, batches):
            if isinstance(batch, Exception):
                logger.warning("Search failed for %r: %s", q, batch)
            else:
                raw.extend(batch)
        return self.rank(raw, concepts, num_links)

    @staticmethod
    def extract_concepts(text: str, limit: int = 8) -> List[str]:
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-']{2,}", text)]
        lowered = [w.lower() for w in words]
        unigrams = Counter(w for w in lowered if w not in STOPWORDS)
        bigrams: Counter = Counter()
        for a, b in zip(lowered, lowered[1:]):
            if a not in STOPWORDS and b not in STOPWORDS:
                bigrams[f"{a} {b}"] += 1
        phrases = [p for p, c in bigrams.most_common(limit) if c >= 2]
        singles = [w for w, _ in unigrams.most_common(limit * 2) if not any(w in p for p in phrases)]
        return (phrases + singles)[:limit]

    @staticmethod
    def build_queries(concepts: List[str]) -> List[str]:
        core = " ".join(concepts[:3])
        return [
            f"{core} research site:.edu",
            f"{core} site:.gov OR site:.org",
            f"{core} peer-reviewed study",
        ]

    def rank(self, results: List[Dict[str, str]], concepts: List[str], limit: int) -> List[ResearchLink]:
        scored: List[ResearchLink] = []
        seen_hosts: set = set()
        seen_titles: List[set] = []
        terms = {t for c in concepts for t in c.split()}
        candidates = []
        for r in results:
            url = r.get("url") or ""
            host = _host(url)
            stype = source_type(host)
            if not url.startswith(("http://", "https://")) or not host or stype is None or _matches(host, EXCLUDED):
                continue
            blob = f"{r.get('title', '')} {r.get('snippet', '')}".lower()
            overlap = sum(1 for t in terms if t in blob) / max(len(terms), 1)
            score = round(min(1.0, 0.55 * AUTHORITY[stype] + 0.45 * min(1.0, overlap * 2)), 3)
            candidates.append((score, url, host, stype, r.get("title") or url))

        for score, url, host, stype, title in sorted(candidates, key=lambda c: c[0], reverse=True):
            tokens = set(re.findall(r"\w+", title.lower()))
            if host in seen_hosts or any(self._jaccard(tokens, t) > 0.8 for t in seen_titles):
                continue
            seen_hosts.add(host)
            seen_titles.append(tokens)
            scored.append(ResearchLink(url=url, title=title, source_type=stype, relevance_score=score))
            if len(scored) == limit:
                break
        return scored

    @staticmethod
    def _jaccard(a: set, b: set) -> float:
        return len(a & b) / len(a | b) if a and b else 0.0

    async def _search(self, session: aiohttp.ClientSession, query: str) -> List[Dict[str, str]]:
        async def call() -> List[Dict[str, str]]:
            url, params, headers = self._request(query)
            try:
                async with session.get(url, params=params, headers=headers) as resp:
                    if resp.status == 429 or resp.status >= 500:
                        raise ExternalServiceError(f"Search API returned {resp.status}")
                    if resp.status != 200:
                        logger.error("Search API returned %d (not retrying)", resp.status)
                        return []
                    return self._parse(await resp.json(content_type=None))
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                raise ExternalServiceError(str(exc)) from exc

        return await retry_async(call, attempts=3, base_delay=self.retry_delay, retry_on=(ExternalServiceError,))

    def _request(self, query: str):
        if self.provider == "serpapi":
            return "https://serpapi.com/search.json", {"q": query, "api_key": self.api_key, "num": 10}, {}
        if self.provider == "bing":
            return (
                "https://api.bing.microsoft.com/v7.0/search",
                {"q": query, "count": 10},
                {"Ocp-Apim-Subscription-Key": self.api_key},
            )
        if self.provider == "google":
            cx, _, key = self.api_key.partition(":")  # SEARCH_API_KEY="<cx>:<key>"
            return "https://www.googleapis.com/customsearch/v1", {"q": query, "cx": cx, "key": key, "num": 10}, {}
        raise ExternalServiceError(f"Unknown search provider '{self.provider}'")

    def _parse(self, data: Dict[str, Any]) -> List[Dict[str, str]]:
        if self.provider == "serpapi":
            return [
                {"url": r.get("link", ""), "title": r.get("title", ""), "snippet": r.get("snippet", "")}
                for r in data.get("organic_results", [])
            ]
        if self.provider == "bing":
            return [
                {"url": r.get("url", ""), "title": r.get("name", ""), "snippet": r.get("snippet", "")}
                for r in data.get("webPages", {}).get("value", [])
            ]
        return [
            {"url": r.get("link", ""), "title": r.get("title", ""), "snippet": r.get("snippet", "")}
            for r in data.get("items", [])
        ]
