"""Search provider interface for the Research Agent.

Tavily is the default real provider (Bocha is also supported); without an API
key the mock returns clearly-labeled fixture results so the agent works offline.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import httpx
from pydantic import BaseModel


class SearchResult(BaseModel):
    title: str
    url: str
    snippet: str
    source: str = "mock"
    published_at: str | None = None


class SearchProvider(ABC):
    name: str

    @abstractmethod
    async def search(self, query: str, *, count: int = 5) -> list[SearchResult]: ...


class MockSearchProvider(SearchProvider):
    name = "mock"

    async def search(self, query: str, *, count: int = 5) -> list[SearchResult]:
        return [
            SearchResult(
                title=f"[Demo] {query} - trend overview #{i + 1}",
                url=f"https://example.com/demo/{i + 1}",
                snippet=f"Demo search result for '{query}'. Not real market data.",
                source="mock",
            )
            for i in range(min(count, 3))
        ]


class BochaSearchProvider(SearchProvider):
    name = "bocha"

    def __init__(self, api_key: str, base_url: str, *, timeout: float = 20.0) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    async def search(self, query: str, *, count: int = 5) -> list[SearchResult]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(
                f"{self._base_url}/v1/web-search",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"query": query, "count": count, "summary": True},
            )
            response.raise_for_status()
            data = response.json().get("data", {})
        items = data.get("webPages", {}).get("value", [])
        return [
            SearchResult(
                title=item.get("name", ""),
                url=item.get("url", ""),
                snippet=item.get("snippet", ""),
                source="bocha",
                published_at=item.get("datePublished"),
            )
            for item in items
        ]


class TavilySearchProvider(SearchProvider):
    name = "tavily"

    def __init__(self, api_key: str, base_url: str, *, timeout: float = 20.0) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    async def search(self, query: str, *, count: int = 5) -> list[SearchResult]:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(
                f"{self._base_url}/search",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={"query": query, "max_results": count, "search_depth": "basic"},
            )
            response.raise_for_status()
            items = response.json().get("results", [])
        return [
            SearchResult(
                title=item.get("title", ""),
                url=item.get("url", ""),
                snippet=item.get("content", ""),
                source="tavily",
                published_at=item.get("published_date"),
            )
            for item in items
        ]
