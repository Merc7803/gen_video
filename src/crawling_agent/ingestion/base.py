from __future__ import annotations

from abc import ABC, abstractmethod

from crawling_agent.domain import ArticleCandidate, Source


class SourceFetchError(Exception):
    """Base error for source fetch failures that should be logged cleanly."""


class RateLimitError(SourceFetchError):
    def __init__(self, message: str, retry_after_seconds: int | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class SourceAdapter(ABC):
    @abstractmethod
    def fetch(self, source: Source) -> list[ArticleCandidate]:
        raise NotImplementedError
