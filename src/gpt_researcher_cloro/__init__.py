"""cloro retrievers for GPT Researcher.

Install next to GPT Researcher (0.16.1 or later) and select a retriever by name::

    pip install gpt-researcher-cloro
    export CLORO_API_KEY=...
    export RETRIEVER=cloro               # Google organic results
    export RETRIEVER=cloro_bing          # Bing organic results
    export RETRIEVER=cloro_aimode        # Google AI Mode answer and its sources
    export RETRIEVER=cloro_bing_aimode   # Bing AI Mode answer and its sources
    export RETRIEVER=cloro_meta_ai       # Meta AI answer and its sources

The five retrievers are registered under the ``gpt_researcher.retrievers``
entry-point group. All return ``[]`` on any failure, so one provider cannot
stop a research run.
"""

from __future__ import annotations

import logging
import os
from typing import Any
from urllib.parse import quote_plus

import requests

__all__ = [
    "CloroAIModeSearch",
    "CloroBingAIModeSearch",
    "CloroBingSearch",
    "CloroMetaAISearch",
    "CloroSearch",
]
__version__ = "0.5.0"

logger = logging.getLogger(__name__)

API_BASE = "https://api.cloro.dev"
DEFAULT_COUNTRY = "US"
# The body of a link result is a preview. GPT Researcher scrapes the page.
MAX_BODY_CHARS = 500
# Search results arrive in a few seconds. AI answers can take a minute.
GOOGLE_TIMEOUT_SECONDS = 60
AIMODE_TIMEOUT_SECONDS = 180


def _settings() -> tuple[str, str]:
    api_key = (os.environ.get("CLORO_API_KEY") or "").strip()
    country = (os.environ.get("CLORO_COUNTRY") or DEFAULT_COUNTRY).strip().upper()
    return api_key, country


def _include_ads() -> bool:
    return (os.environ.get("CLORO_INCLUDE_ADS") or "").strip().lower() in ("1", "true", "yes", "on")


def _preview(text: Any) -> str:
    return " ".join(str(text or "").split())[:MAX_BODY_CHARS]


def _is_direct_link(url: Any) -> bool:
    # A link can be empty, a Google redirect (/goto) or a Google search or
    # shopping page (/search). Keep only direct links to a site.
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    return "google.com/goto" not in url and "google.com/search" not in url


def _post(path: str, payload: dict[str, Any], api_key: str, timeout: int) -> dict[str, Any] | None:
    """Send one request to the cloro API. Return ``result``, or None on any failure."""
    if not api_key:
        logger.error(
            "cloro: CLORO_API_KEY is not set. Get a key at https://dashboard.cloro.dev/api-keys?utm_source=gpt-researcher-cloro&utm_medium=byok"
        )
        return None
    try:
        response = requests.post(
            f"{API_BASE}{path}",
            json=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "User-Agent": f"gpt-researcher-cloro/{__version__}",
            },
            timeout=timeout,
        )
    except requests.RequestException as exc:
        logger.warning("cloro: request to %s failed: %s", path, type(exc).__name__)
        return None
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.status_code >= 400 or not isinstance(data, dict) or not data.get("success"):
        error = data.get("error") if isinstance(data, dict) else None
        code = error.get("code") if isinstance(error, dict) else None
        logger.warning("cloro: %s returned HTTP %s (%s)", path, response.status_code, code or "no error code")
        return None
    result = data.get("result")
    return result if isinstance(result, dict) else None


class CloroSearch:
    """Google organic results from ``POST /v1/monitor/google``.

    Results are links with a short snippet (``requires_scraping = True``).
    GPT Researcher scrapes each page for its content. One request costs
    5 cloro credits and returns one page of Google results (about 10 links).

    With ``CLORO_INCLUDE_ADS=true``, the last result lists the ads on the page
    as ``raw_content``. GPT Researcher must use that text without a scrape, so
    the instance then sets ``requires_scraping = False``. The organic results
    have no ``raw_content``, so GPT Researcher scrapes them in both cases.
    The ads are not links of their own, because a scrape of an ad URL is a
    click on the ad.
    """

    requires_scraping = True
    path = "/v1/monitor/google"
    engine = "Google"
    ads_source = "google_ad"
    results_url = "https://www.google.com/search?q="

    def __init__(self, query: str, query_domains: list[str] | None = None, **kwargs: Any):
        self.query = query
        self.query_domains = [d.strip() for d in (query_domains or []) if d and d.strip()]
        self.api_key, self.country = _settings()
        self.include_ads = _include_ads()
        if self.include_ads:
            self.requires_scraping = False

    def _query(self) -> str:
        if not self.query_domains:
            return self.query
        sites = " OR ".join(f"site:{domain}" for domain in self.query_domains)
        return f"{self.query} {sites}"

    def search(self, max_results: int = 7) -> list[dict[str, Any]]:
        limit = max(1, int(max_results or 7))
        result = _post(
            self.path,
            {"query": self._query(), "country": self.country},
            self.api_key,
            GOOGLE_TIMEOUT_SECONDS,
        )
        if result is None:
            return []
        results = [
            {
                "title": item.get("title") or "",
                "href": item["link"],
                "body": _preview(item.get("snippet")),
            }
            for item in result.get("organicResults") or []
            if isinstance(item, dict) and _is_direct_link(item.get("link"))
        ]
        results = results[:limit]
        if self.include_ads:
            ads = [self._ad_text(ad) for ad in result.get("ads") or [] if isinstance(ad, dict)]
            if ads:
                text = "\n\n".join(ads)
                results.append(
                    {
                        "title": f"{self.engine} ads: {self.query}",
                        "href": self.results_url + quote_plus(self._query()),
                        "body": _preview(text),
                        "raw_content": f"{self.engine} ads for: {self.query}\n\n{text}",
                        "source": self.ads_source,
                    }
                )
        return results

    def _ad_text(self, ad: dict[str, Any]) -> str:
        # Every field of an ad can be absent. Each ad names itself as an ad,
        # because GPT Researcher can split the text.
        place = " ".join(str(v) for v in (ad.get("type"), ad.get("blockPosition"), ad.get("position")) if v)
        price = ad.get("price")
        lines = [
            f"{self.engine} ad ({place}): {ad.get('title') or ''}".strip(),
            ad.get("url") if _is_direct_link(ad.get("url")) else None,
            ad.get("description"),
            price.get("raw") if isinstance(price, dict) else None,
            ad.get("store"),
        ]
        return "\n".join(line for line in lines if line)


class CloroBingSearch(CloroSearch):
    """Bing organic results from ``POST /v1/monitor/bing``.

    The same result shape as ``CloroSearch``. One request costs 5 cloro
    credits and returns one page of Bing results. Bing puts the query in the
    page URL, so cloro rejects a query longer than 3,500 characters after URL
    encoding. The retriever then returns ``[]``.
    """

    path = "/v1/monitor/bing"
    engine = "Bing"
    ads_source = "bing_ad"
    results_url = "https://www.bing.com/search?q="


class _AnswerSearch:
    """An AI answer and its cited sources from one cloro monitor endpoint.

    The first result is the answer text, given as ``raw_content`` so GPT
    Researcher uses it without a scrape. Its ``href`` is the engine's URL for
    the query. The other results are the sources that the answer cites. They
    have no ``raw_content``, so GPT Researcher scrapes them.
    ``query_domains`` is accepted but not applied.
    """

    requires_scraping = False
    path = ""
    engine = ""
    answer_url = ""

    def __init__(self, query: str, query_domains: list[str] | None = None, **kwargs: Any):
        self.query = query
        self.query_domains = list(query_domains or [])
        self.api_key, self.country = _settings()

    def search(self, max_results: int = 7) -> list[dict[str, Any]]:
        limit = max(1, int(max_results or 7))
        result = _post(
            self.path,
            {"prompt": self.query, "country": self.country, "include": {"markdown": True}},
            self.api_key,
            AIMODE_TIMEOUT_SECONDS,
        )
        if result is None:
            return []
        answer = result.get("markdown") or result.get("text") or ""
        results: list[dict[str, Any]] = []
        if answer.strip():
            results.append(
                {
                    "title": f"{self.engine}: {self.query}",
                    "href": self.answer_url + quote_plus(self.query),
                    "body": _preview(answer),
                    "raw_content": f"{self.engine} answer to: {self.query}\n\n{answer}",
                }
            )
        seen = set()
        for source in result.get("sources") or []:
            url = source.get("url") if isinstance(source, dict) else None
            if not _is_direct_link(url) or url in seen:
                continue
            seen.add(url)
            results.append(
                {
                    "title": source.get("label") or "",
                    "href": url,
                    "body": _preview(source.get("description")),
                }
            )
        return results[:limit]


class CloroAIModeSearch(_AnswerSearch):
    """Google AI Mode answer and its cited sources from ``POST /v1/monitor/aimode``.

    The answer ``href`` is the Google AI Mode URL for the query. One request
    costs 6 cloro credits.
    """

    path = "/v1/monitor/aimode"
    engine = "Google AI Mode"
    answer_url = "https://www.google.com/search?udm=50&q="


class CloroBingAIModeSearch(_AnswerSearch):
    """Bing AI Mode answer and its cited sources from ``POST /v1/monitor/bing/aimode``.

    The answer ``href`` is the Bing AI Mode URL (``bing.com/copilotsearch``)
    for the query. One request costs 6 cloro credits. Bing puts the prompt in
    the page URL, so cloro rejects a prompt longer than 3,500 characters after
    URL encoding. The retriever then returns ``[]``.
    """

    path = "/v1/monitor/bing/aimode"
    engine = "Bing AI Mode"
    answer_url = "https://www.bing.com/copilotsearch?q="


class CloroMetaAISearch(_AnswerSearch):
    """Meta AI answer and its cited sources from ``POST /v1/monitor/meta-ai``.

    The answer ``href`` is the Meta AI URL (``meta.ai/?q=``) for the query.
    One request costs 6 cloro credits. Meta AI gives no answer to some
    "best X" product prompts. cloro then returns an error, and the retriever
    returns ``[]``.
    """

    path = "/v1/monitor/meta-ai"
    engine = "Meta AI"
    answer_url = "https://www.meta.ai/?q="
