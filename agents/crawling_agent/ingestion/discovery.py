from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

from crawling_agent.domain import Source, utc_now
from crawling_agent.ingestion.url_safety import Resolver, UnsafeUrlError, default_resolver, validate_fetch_url


DiscoveryKind = Literal["feed", "sitemap", "article_url"]
SitemapKind = Literal["urlset", "sitemapindex", "unknown"]


@dataclass(frozen=True)
class DiscoveryItem:
    kind: DiscoveryKind
    url: str
    discovered_from: str
    lastmod: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "kind": self.kind,
            "url": self.url,
            "discovered_from": self.discovered_from,
        }
        if self.lastmod is not None:
            payload["lastmod"] = self.lastmod
        if self.metadata:
            payload["metadata"] = self.metadata
        return payload


@dataclass(frozen=True)
class SitemapParseResult:
    kind: SitemapKind
    discovered_from: str
    urls: list[DiscoveryItem] = field(default_factory=list)
    sitemaps: list[DiscoveryItem] = field(default_factory=list)


@dataclass(frozen=True)
class DiscoveryReport:
    source_id: str
    source_url: str
    checked_at: str
    feeds: list[DiscoveryItem] = field(default_factory=list)
    sitemaps: list[DiscoveryItem] = field(default_factory=list)
    sample_article_urls: list[DiscoveryItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "source_url": self.source_url,
            "checked_at": self.checked_at,
            "feeds": [item.to_dict() for item in self.feeds],
            "sitemaps": [item.to_dict() for item in self.sitemaps],
            "sample_article_urls": [item.to_dict() for item in self.sample_article_urls],
            "warnings": self.warnings,
        }


class DiscoveryAdapter:
    def __init__(
        self,
        timeout_seconds: float = 20.0,
        user_agent: str = "CrawlingAgent/0.1",
        opener: Any | None = None,
        resolver: Resolver = default_resolver,
        max_redirects: int = 5,
        max_sitemaps: int = 5,
        max_urls_per_sitemap: int = 100,
        max_response_bytes: int = 2_000_000,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.opener = opener or urllib.request.build_opener(_NoRedirectHandler)
        self.resolver = resolver
        self.max_redirects = max_redirects
        self.max_sitemaps = max_sitemaps
        self.max_urls_per_sitemap = max_urls_per_sitemap
        self.max_response_bytes = max_response_bytes

    def discover(self, source: Source) -> DiscoveryReport:
        if not source.url:
            raise ValueError(f"source {source.id} is missing url")

        base_url = _origin_url(str(source.metadata.get("homepage_url") or source.url))
        warnings: list[str] = []
        feeds: list[DiscoveryItem] = []
        sitemaps: list[DiscoveryItem] = []
        article_urls: list[DiscoveryItem] = []

        _append_unique(feeds, DiscoveryItem("feed", source.url, "source_url", metadata={"kind": "rss"}))

        for sitemap_url in self._discover_sitemap_urls(base_url, warnings):
            if len(sitemaps) >= self.max_sitemaps:
                break
            sitemap_item = DiscoveryItem("sitemap", sitemap_url, "robots_or_default")
            if not self._validate_discovered(sitemap_item, warnings):
                continue
            _append_unique(sitemaps, sitemap_item)
            self._collect_sitemap_urls(sitemap_item.url, sitemaps, article_urls, warnings)

        for feed in self._discover_feed_links(base_url, warnings):
            if self._validate_discovered(feed, warnings):
                _append_unique(feeds, feed)

        return DiscoveryReport(
            source_id=source.id,
            source_url=source.url,
            checked_at=utc_now().isoformat(),
            feeds=feeds,
            sitemaps=sitemaps[: self.max_sitemaps],
            sample_article_urls=article_urls[: self.max_urls_per_sitemap],
            warnings=warnings,
        )

    def _discover_sitemap_urls(self, base_url: str, warnings: list[str]) -> list[str]:
        sitemap_urls: list[str] = []
        robots_url = urllib.parse.urljoin(base_url, "/robots.txt")
        try:
            robots_response = self._download(robots_url)
        except (OSError, ResponseTooLargeError) as exc:
            warnings.append(f"unable to fetch robots.txt: {exc}")
        else:
            if robots_response.status < 400:
                sitemap_urls.extend(parse_robots_sitemaps(robots_response.body.decode("utf-8", errors="replace")))

        sitemap_urls.append(urllib.parse.urljoin(base_url, "/sitemap.xml"))
        return _dedupe_urls(sitemap_urls)

    def _collect_sitemap_urls(
        self,
        sitemap_url: str,
        sitemaps: list[DiscoveryItem],
        article_urls: list[DiscoveryItem],
        warnings: list[str],
    ) -> None:
        try:
            response = self._download(sitemap_url)
        except (OSError, ResponseTooLargeError) as exc:
            warnings.append(f"unable to fetch sitemap {sitemap_url}: {exc}")
            return
        if response.status >= 400:
            return

        try:
            parsed = parse_sitemap_xml(response.body, discovered_from=sitemap_url)
        except (SafeET.ParseError, DefusedXmlException) as exc:
            warnings.append(f"unable to parse sitemap {sitemap_url}: {exc}")
            return
        if parsed.kind == "sitemapindex":
            for child in parsed.sitemaps:
                if len(sitemaps) >= self.max_sitemaps:
                    break
                if self._validate_discovered(child, warnings):
                    _append_unique(sitemaps, child)
                    self._collect_sitemap_urls(child.url, sitemaps, article_urls, warnings)
            return

        for item in parsed.urls:
            if len(article_urls) >= self.max_urls_per_sitemap:
                break
            if self._validate_discovered(item, warnings):
                _append_unique(article_urls, item)

    def _discover_feed_links(self, base_url: str, warnings: list[str]) -> list[DiscoveryItem]:
        try:
            response = self._download(base_url)
        except (OSError, ResponseTooLargeError) as exc:
            warnings.append(f"unable to fetch homepage for feed autodiscovery: {exc}")
            return []
        if response.status >= 400:
            return []
        return parse_feed_links_from_html(response.body, base_url=base_url)

    def _validate_discovered(self, item: DiscoveryItem, warnings: list[str]) -> bool:
        try:
            validate_fetch_url(item.url, resolver=self.resolver)
        except UnsafeUrlError as exc:
            warnings.append(f"unsafe discovered {_display_kind(item.kind)}: {item.url}: {exc}")
            return False
        return True

    def _download(self, url: str) -> _DownloadResponse:
        current_url = url
        for _ in range(self.max_redirects + 1):
            validate_fetch_url(current_url, resolver=self.resolver)
            request = urllib.request.Request(current_url, headers={"User-Agent": self.user_agent})
            with self.opener.open(request, timeout=self.timeout_seconds) as response:
                status = getattr(response, "status", None)
                if status is None:
                    status = response.getcode()
                if 300 <= status < 400:
                    location = response.getheader("Location")
                    if not location:
                        raise ValueError(f"discovery redirect missing Location header: {current_url}")
                    current_url = urllib.parse.urljoin(current_url, location)
                    continue
                return _DownloadResponse(
                    status=status,
                    body=_read_limited(response, self.max_response_bytes),
                )
        raise ValueError(f"discovery redirect limit exceeded for {url}")


class ResponseTooLargeError(OSError):
    """Raised when a discovery response exceeds the configured byte limit."""


@dataclass(frozen=True)
class _DownloadResponse:
    status: int
    body: bytes


def parse_robots_sitemaps(text: str) -> list[str]:
    sitemaps: list[str] = []
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip().lower() == "sitemap":
            sitemap_url = value.strip()
            if sitemap_url:
                sitemaps.append(sitemap_url)
    return sitemaps


def parse_sitemap_xml(raw_bytes: bytes, discovered_from: str) -> SitemapParseResult:
    root = SafeET.fromstring(raw_bytes)
    root_name = _local_name(root.tag)
    if root_name == "sitemapindex":
        sitemaps = [
            DiscoveryItem(
                "sitemap",
                loc,
                discovered_from,
                lastmod=_child_text(node, "lastmod"),
            )
            for node in root
            if _local_name(node.tag) == "sitemap"
            for loc in [_child_text(node, "loc")]
            if loc
        ]
        return SitemapParseResult("sitemapindex", discovered_from, sitemaps=sitemaps)

    if root_name == "urlset":
        urls = [
            DiscoveryItem(
                "article_url",
                loc,
                discovered_from,
                lastmod=_child_text(node, "lastmod"),
            )
            for node in root
            if _local_name(node.tag) == "url"
            for loc in [_child_text(node, "loc")]
            if loc
        ]
        return SitemapParseResult("urlset", discovered_from, urls=urls)

    return SitemapParseResult("unknown", discovered_from)


def parse_feed_links_from_html(raw_bytes: bytes, base_url: str) -> list[DiscoveryItem]:
    parser = _FeedLinkParser(base_url)
    parser.feed(raw_bytes.decode("utf-8", errors="replace"))
    return parser.feeds


def write_discovery_report(reports: list[DiscoveryReport], output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": utc_now().isoformat(),
        "sources": [report.to_dict() for report in reports],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class _FeedLinkParser(HTMLParser):
    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.feeds: list[DiscoveryItem] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "link":
            return
        attr_map = {name.lower(): value for name, value in attrs if value is not None}
        rel = attr_map.get("rel", "").lower()
        link_type = attr_map.get("type", "").lower()
        href = attr_map.get("href")
        if not href or "alternate" not in rel:
            return
        if link_type not in {"application/rss+xml", "application/atom+xml"}:
            return
        kind = "atom" if "atom" in link_type else "rss"
        url = urllib.parse.urljoin(self.base_url, href)
        _append_unique(self.feeds, DiscoveryItem("feed", url, self.base_url, metadata={"kind": kind}))


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None

    def http_error_301(self, req: Any, fp: Any, code: int, msg: str, headers: Any) -> Any:
        return urllib.response.addinfourl(fp, headers, req.full_url, code)

    http_error_302 = http_error_303 = http_error_307 = http_error_308 = http_error_301


def _origin_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(f"source URL must be absolute: {url}")
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, "/", "", ""))


def _child_text(node: SafeET.Element, child_name: str) -> str | None:
    for child in node:
        if _local_name(child.tag) == child_name and child.text:
            return child.text.strip()
    return None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _append_unique(items: list[DiscoveryItem], item: DiscoveryItem) -> None:
    if item.url not in {existing.url for existing in items}:
        items.append(item)


def _dedupe_urls(urls: list[str]) -> list[str]:
    deduped: list[str] = []
    for url in urls:
        if url not in deduped:
            deduped.append(url)
    return deduped


def _display_kind(kind: DiscoveryKind) -> str:
    if kind == "article_url":
        return "article URL"
    return kind


def _read_limited(response: Any, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    chunk_size = min(64 * 1024, max_bytes + 1)
    while True:
        chunk = response.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ResponseTooLargeError(f"response exceeds max_response_bytes={max_bytes}")
        chunks.append(chunk)
    return b"".join(chunks)
