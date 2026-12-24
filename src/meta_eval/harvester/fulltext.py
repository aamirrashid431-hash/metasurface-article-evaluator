"""Full-text XML / HTML / PDF fetcher with local disk caching."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import httpx

from meta_eval.models import PaperRecord

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; MetasurfaceArticleEvaluator/0.1; "
        "+https://github.com/aamirrashid431-hash/metasurface-article-evaluator)"
    )
}


@dataclass
class FullTextResult:
    content_type: str  # "xml" | "html" | "pdf" | "abstract_only"
    text: str
    raw_bytes: bytes | None = None
    source_url: str | None = None


def _cache_path(cache_dir: Path, url: str, ext: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return cache_dir / f"{digest}.{ext}"


def fetch_full_text(
    paper: PaperRecord,
    *,
    cache_dir: Path | None = None,
    timeout: float = 25.0,
    client: httpx.Client | None = None,
) -> FullTextResult:
    """Attempt to retrieve clean full text in priority order: JATS XML -> PDF -> HTML -> Abstract."""
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)

    candidates: list[tuple[str, str]] = []
    if paper.xml_url:
        candidates.append(("xml", paper.xml_url))
    if paper.oa_pdf_url:
        candidates.append(("pdf", paper.oa_pdf_url))
    if paper.url and paper.url not in {paper.xml_url, paper.oa_pdf_url}:
        candidates.append(("html", paper.url))

    close_client = client is None
    http = client or httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True)
    try:
        for kind, url in candidates:
            if cache_dir is not None:
                cpath = _cache_path(cache_dir, url, kind)
                if cpath.exists():
                    raw = cpath.read_bytes()
                    return _decode_result(kind, raw, url)

            try:
                resp = http.get(url)
                if resp.status_code != 200 or not resp.content:
                    continue
                ctype_header = (resp.headers.get("content-type") or "").lower()
                actual_kind = kind
                if "pdf" in ctype_header or resp.content[:4] == b"%PDF":
                    actual_kind = "pdf"
                elif "xml" in ctype_header or resp.content.lstrip()[:5] in (b"<?xml", b"<arti"):
                    actual_kind = "xml"
                elif "html" in ctype_header:
                    actual_kind = "html"

                if cache_dir is not None:
                    _cache_path(cache_dir, url, actual_kind).write_bytes(resp.content)
                return _decode_result(actual_kind, resp.content, str(resp.url))
            except httpx.HTTPError:
                continue
    finally:
        if close_client:
            http.close()

    fallback_text = f"{paper.title}\n\n{paper.abstract or ''}".strip()
    return FullTextResult(content_type="abstract_only", text=fallback_text, source_url=paper.url)


def _decode_result(kind: str, raw: bytes, url: str) -> FullTextResult:
    if kind == "pdf":
        return FullTextResult(content_type="pdf", text="", raw_bytes=raw, source_url=url)
    text = raw.decode("utf-8", errors="replace")
    return FullTextResult(content_type=kind, text=text, raw_bytes=raw, source_url=url)
