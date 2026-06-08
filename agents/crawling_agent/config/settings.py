from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from crawling_agent.relevance import (
    DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD,
    DEFAULT_RELEVANCE_FILTER_MODE,
    DEFAULT_RELEVANCE_FILTER_MODEL,
)


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    database_path: Path = Path("data/crawling_agent.sqlite3")
    sources_path: Path = Path("config/sources.yaml")
    raw_payload_store_path: Path = Path("data/raw-payloads")
    crawl_interval_seconds: int = 1800
    http_timeout_seconds: float = 20.0
    http_user_agent: str = "CrawlingAgent/0.1 (+local)"
    log_level: str = "INFO"
    openai_api_key: str | None = None
    relevance_filter_model: str = DEFAULT_RELEVANCE_FILTER_MODEL
    relevance_filter_confidence_threshold: float = DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD
    relevance_filter_mode: str = DEFAULT_RELEVANCE_FILTER_MODE

    @classmethod
    def from_env(cls, env_file: str | Path = ".env") -> "Settings":
        _load_dotenv(Path(env_file))
        values = {
            "database_path": Path(os.getenv("DATABASE_PATH", "data/crawling_agent.sqlite3")),
            "sources_path": Path(os.getenv("SOURCES_PATH", "config/sources.yaml")),
            "raw_payload_store_path": Path(os.getenv("RAW_PAYLOAD_STORE_PATH", "data/raw-payloads")),
            "crawl_interval_seconds": int(os.getenv("CRAWL_INTERVAL_SECONDS", "1800")),
            "http_timeout_seconds": float(os.getenv("HTTP_TIMEOUT_SECONDS", "20")),
            "http_user_agent": os.getenv("HTTP_USER_AGENT", "CrawlingAgent/0.1 (+local)"),
            "log_level": os.getenv("LOG_LEVEL", "INFO").upper(),
            "relevance_filter_model": os.getenv("RELEVANCE_FILTER_MODEL", DEFAULT_RELEVANCE_FILTER_MODEL),
            "relevance_filter_confidence_threshold": float(
                os.getenv(
                    "RELEVANCE_FILTER_CONFIDENCE_THRESHOLD",
                    str(DEFAULT_RELEVANCE_FILTER_CONFIDENCE_THRESHOLD),
                )
            ),
            "relevance_filter_mode": os.getenv("RELEVANCE_FILTER_MODE", DEFAULT_RELEVANCE_FILTER_MODE).lower(),
        }
        values["openai_api_key"] = os.getenv("OPENAI_API_KEY") or None
        return cls(**values)
