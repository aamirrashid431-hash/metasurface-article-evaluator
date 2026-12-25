"""Crossref DOI resolver and Comment/Erratum relation checker."""

from __future__ import annotations

import re
from typing import Any

import httpx

from meta_eval.config import lookup_journal_policy
from meta_eval.models import FrequencyBand, PaperRecord

CROSSREF_API = "https://api.crossref.org/works"
DEFAULT_HEADERS = {
    "User-Agent": "MetasurfaceArticleEvaluator/0.1 (https://github.com/aamirrashid431-hash/metasurface-article-evaluator)"
}


def normalize_doi(raw: str | None) -> str | None:
    """Normalize a DOI string or URL into bare lowercase '10.xxxx/...' form."""
    if not raw:
        return None
    s = raw.strip()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^doi:\s*", "", s, flags=re.IGNORECASE)
    s = s.strip().rstrip(".")
    return s.lower() if s.startswith("10.") else None


def is_comment_or_erratum_title(title: str) -> bool:
    """Detect whether a title is itself a Comment, Reply, Erratum, Corrigendum, or Retraction."""
    t = title.strip().lower()
    prefixes = (
        "comment on",
        "comments on",
        "reply to",
        "response to",
        "erratum",
        "corrigendum",
        "retraction",
        "correction:",
        "matters arising",
    )
    return any(t.startswith(p) for p in prefixes)


def infer_band_from_text(title: str, abstract: str | None = None) -> FrequencyBand:
    """Infer microwave vs THz band from title and abstract keywords."""
    text = f"{title} {abstract or ''}".lower()
    has_thz = bool(re.search(r"\b(terahertz|thz)\b", text))
    has_mw = bool(
        re.search(
            r"\b(microwave|ghz|radar|x-band|ku-band|c-band|k-band|ka-band|s-band|millimeter[- ]wave)\b",
            text,
        )
    )
    if has_thz and not has_mw:
        return FrequencyBand.TERAHERTZ
    if has_mw and not has_thz:
        return FrequencyBand.MICROWAVE
    if has_thz:
        return FrequencyBand.TERAHERTZ
    if re.search(r"\b(optical|visible|infrared|nm|nanometer|plasmonic)\b", text):
        return FrequencyBand.OPTICAL
    return FrequencyBand.UNKNOWN


def _strip_xml_tags(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def infer_xml_url(doi: str | None, landing_url: str | None = None) -> str | None:
    """Derive open JATS XML endpoints for publishers that expose clean XML (MDPI, PLOS)."""
    if doi:
        if doi.startswith("10.1371/journal."):
            return f"https://journals.plos.org/plosone/article/file?id={doi}&type=manuscript"
    if landing_url and "mdpi.com/" in landing_url:
        clean = landing_url.split("?")[0].rstrip("/")
        if not clean.endswith("/xml"):
            return f"{clean}/xml"
    return None


def _parse_crossref_item(
    msg: dict[str, Any],
    band_hint: FrequencyBand = FrequencyBand.UNKNOWN,
) -> PaperRecord:
    """Convert a Crossref work item JSON dict into a normalized PaperRecord."""
    norm = normalize_doi(msg.get("DOI"))
    title_list = msg.get("title") or ["Untitled"]
    title = _strip_xml_tags(title_list[0]) or "Untitled"

    authors: list[str] = []
    for a in msg.get("author") or []:
        given = a.get("given", "").strip()
        family = a.get("family", "").strip()
        name = f"{given} {family}".strip() or a.get("name", "").strip()
        if name:
            authors.append(name)

    year: int | None = None
    pub_date: str | None = None
    for key in ("published-online", "published-print", "issued", "created"):
        parts = (msg.get(key) or {}).get("date-parts")
        if parts and parts[0]:
            year = int(parts[0][0])
            pub_date = "-".join(str(p).zfill(2) for p in parts[0])
            break

    container = msg.get("container-title") or []
    journal = container[0] if container else None
    issns = [str(x).strip() for x in (msg.get("ISSN") or []) if x]
    publisher = msg.get("publisher")
    abstract = _strip_xml_tags(msg.get("abstract"))
    url = msg.get("URL") or (f"https://doi.org/{norm}" if norm else None)

    oa_pdf_url: str | None = None
    for link in msg.get("link") or []:
        ctype = (link.get("content-type") or "").lower()
        if "pdf" in ctype and link.get("URL"):
            oa_pdf_url = link["URL"]
            break

    existing_comments: list[str] = []
    relation = msg.get("relation") or {}
    for rel_key in ("is-commented-by", "has-comment", "is-updated-by"):
        for item in relation.get(rel_key) or []:
            if item.get("id"):
                existing_comments.append(item["id"])

    inferred = infer_band_from_text(title, abstract)
    if inferred == FrequencyBand.UNKNOWN:
        inferred = band_hint

    from meta_eval.wos_registry import lookup_wos_journal

    wos_entry = lookup_wos_journal(journal, issns)

    return PaperRecord(
        paper_id=norm or title[:60],
        doi=norm,
        title=title,
        authors=authors,
        year=year,
        publication_date=pub_date,
        journal=journal,
        issns=issns,
        publisher=publisher,
        wos_indexed=bool(wos_entry and wos_entry.has_active_wos_if),
        wos_edition=wos_entry.wos_edition if wos_entry else None,
        impact_factor=wos_entry.impact_factor if wos_entry else None,
        abstract=abstract,
        url=url,
        oa_pdf_url=oa_pdf_url,
        xml_url=infer_xml_url(norm, url),
        is_open_access=oa_pdf_url is not None,
        cited_by_count=int(msg.get("is-referenced-by-count") or 0),
        band_hint=inferred,
        has_existing_comment=len(existing_comments) > 0,
        existing_comment_dois=existing_comments,
        is_comment_or_erratum=is_comment_or_erratum_title(title),
        journal_policy=lookup_journal_policy(journal),
        source="crossref",
    )


def fetch_crossref_paper(
    doi: str,
    timeout: float = 20.0,
    client: httpx.Client | None = None,
) -> PaperRecord:
    """Fetch structured metadata for a single DOI from Crossref."""
    norm = normalize_doi(doi)
    if not norm:
        raise ValueError(f"Invalid DOI: {doi!r}")

    close_client = client is None
    http = client or httpx.Client(headers=DEFAULT_HEADERS, timeout=timeout, follow_redirects=True)
    try:
        resp = http.get(f"{CROSSREF_API}/{norm}")
        resp.raise_for_status()
        msg: dict[str, Any] = resp.json().get("message", {})
    finally:
        if close_client:
            http.close()

    return _parse_crossref_item(msg)


class CrossrefHarvester:
    """Crossref Works Search harvester for microwave and THz metasurface articles."""

    def __init__(
        self,
        mailto: str | None = None,
        timeout: float = 25.0,
        client: httpx.Client | None = None,
    ) -> None:
        headers = dict(DEFAULT_HEADERS)
        if mailto:
            headers["User-Agent"] = f"MetasurfaceArticleEvaluator/0.1 (mailto:{mailto})"
        self._owns_client = client is None
        self.client = client or httpx.Client(headers=headers, timeout=timeout, follow_redirects=True)
        self.mailto = mailto

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "CrossrefHarvester":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def search_query(
        self,
        query: str,
        *,
        band_hint: FrequencyBand = FrequencyBand.UNKNOWN,
        from_year: int | None = 2020,
        to_year: int | None = None,
        has_abstract: bool = True,
        limit: int = 15,
        exclude_comments: bool = True,
        wos_only: bool = True,
        scie_only: bool = False,
        min_if: float = 0.0,
    ) -> list[PaperRecord]:
        from meta_eval.wos_registry import meets_wos_criteria

        filters = ["type:journal-article"]
        if from_year:
            filters.append(f"from-pub-date:{from_year}-01-01")
        if to_year:
            filters.append(f"until-pub-date:{to_year}-12-31")
        if has_abstract:
            filters.append("has-abstract:true")

        # Over-fetch rows when filtering to WoS journals so we still meet limit cleanly
        row_mult = 5 if wos_only else 2
        params: dict[str, Any] = {
            "query": query.replace('"', ""),
            "filter": ",".join(filters),
            "rows": min(max(limit * row_mult, 25 if wos_only else 10), 100),
            "sort": "relevance",
        }
        if self.mailto:
            params["mailto"] = self.mailto

        resp = self.client.get(CROSSREF_API, params=params)
        resp.raise_for_status()
        items = (resp.json().get("message") or {}).get("items") or []

        papers: list[PaperRecord] = []
        for item in items:
            rec = _parse_crossref_item(item, band_hint=band_hint)
            if exclude_comments and rec.is_comment_or_erratum:
                continue
            if wos_only and not meets_wos_criteria(
                rec.journal, rec.issns, scie_only=scie_only, min_if=min_if
            ):
                continue
            papers.append(rec)
            if len(papers) >= limit:
                break
        return papers

    def check_existing_comments(self, paper: PaperRecord) -> list[str]:
        """Search Crossref titles for 'Comment on <paper title>'."""
        short_title = " ".join(paper.title.split()[:8])
        if not short_title:
            return []
        try:
            resp = self.client.get(
                CROSSREF_API,
                params={"query.title": f"Comment on {short_title}", "rows": 5},
            )
            if resp.status_code != 200:
                return []
            found: list[str] = []
            target_words = {w.lower() for w in re.findall(r"[a-z0-9]{4,}", paper.title)}
            for item in (resp.json().get("message") or {}).get("items") or []:
                c_title = _strip_xml_tags((item.get("title") or [""])[0]) or ""
                if not is_comment_or_erratum_title(c_title):
                    continue
                c_words = {w.lower() for w in re.findall(r"[a-z0-9]{4,}", c_title)}
                overlap = len(target_words & c_words)
                if overlap >= max(3, int(0.5 * len(target_words))):
                    c_doi = normalize_doi(item.get("DOI"))
                    if c_doi and c_doi != paper.doi:
                        found.append(c_doi)
            return found
        except httpx.HTTPError:
            return []

    def harvest_bands(
        self,
        bands: list[FrequencyBand] | tuple[FrequencyBand, ...] = (FrequencyBand.MICROWAVE, FrequencyBand.TERAHERTZ),
        *,
        from_year: int | None = 2020,
        to_year: int | None = None,
        max_per_band: int = 15,
        check_comments: bool = False,
        wos_only: bool = True,
        scie_only: bool = False,
        min_if: float = 0.0,
    ) -> list[PaperRecord]:
        from meta_eval.config import BAND_QUERIES

        seen: dict[str, PaperRecord] = {}
        for band in bands:
            queries = BAND_QUERIES.get(band, [])
            if not queries:
                continue
            per_query = max(4, (max_per_band + len(queries) - 1) // len(queries))
            band_count = 0
            for q in queries:
                if band_count >= max_per_band:
                    break
                for rec in self.search_query(
                    q,
                    band_hint=band,
                    from_year=from_year,
                    to_year=to_year,
                    limit=per_query,
                    wos_only=wos_only,
                    scie_only=scie_only,
                    min_if=min_if,
                ):
                    if rec.paper_id not in seen:
                        seen[rec.paper_id] = rec
                        band_count += 1
                        if band_count >= max_per_band:
                            break

        papers = list(seen.values())
        if check_comments:
            for p in papers:
                comments = self.check_existing_comments(p)
                if comments:
                    p.has_existing_comment = True
                    p.existing_comment_dois = list(dict.fromkeys(p.existing_comment_dois + comments))
        return papers
