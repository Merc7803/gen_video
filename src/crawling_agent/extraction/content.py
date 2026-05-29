from __future__ import annotations


def extract_text(html: str, url: str | None = None) -> str | None:
    """Optional article text extraction hook for future website adapters."""
    try:
        import trafilatura
    except ModuleNotFoundError:
        return None
    return trafilatura.extract(html, url=url)
