"""OpenAlex harvester for systematic microwave and THz metasurface literature scanning."""

from __future__ import annotations

from typing import Any, Iterable

import httpx

from meta_eval.config import BAND_QUERIES, lookup_journal_policy
from meta_eval.harvester.crossref import (
    infer_band_from_text,
    infer_xml_url,
    is_comment_or_erratum_title,
    normalize_doi,
)
from meta_eval.models import FrequencyBand, PaperRecord

OPENALEX_WORKS_URL = "https://api.openalex.org/works"
DEFAULT_HEADERS = {
    "User-Agent": "MetasurfaceArticleEvaluator/0.1 (mailto:research@example.org)"
}


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    """Reconstruct plain-text abstract from OpenAlex's abstract_inverted_index."""
    if not inverted_index:
        return None
    max_pos = max((max(positions) for positions in inverted_index.values() if positions), default=-1)
    if max_pos < 0:
        return None
    words = [""] * (max_pos + 1)
    for word, positions in inverted_index.items():
        for pos in positions:
            if 0 <= pos <= max_pos:
                words[pos] = word
    return " ".join(w for w in words if w).strip() or None


def parse_openalex_work(work: dict[str, Any], band_hint: FrequencyBand = FrequencyBand.UNKNOWN) -> PaperRecord:
    """Convert an OpenAlex work JSON object into a normalized PaperRecord."""
    oa_id = work.get("id", "")
    short_id = oa_id.rsplit("/", 1)[-1] if oa_id else "unknown"
    doi = normalize_doi(work.get("doi"))
    title = (work.get("display_name") or work.get("title") or "Untitled").strip()
    abstract = reconstruct_abstract(work.get("abstract_inverted_index"))

    authors: list[str] = []
    for auth in work.get("authorships") or []:
        name = ((auth.get("author") or {}).get("display_name") or "").strip()
        if name:
            authors.append(name)

    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") or {}
    journal = source_obj.get("display_name")
    issns = [str(x).strip() for x in (source_obj.get("issn") or []) if x]
    if source_obj.get("issn_l") and source_obj["issn_l"] not in issns:
        issns.append(str(source_obj["issn_l"]).strip())
    publisher = source_obj.get("host_organization_name")
    landing_url = primary_loc.get("landing_page_url") or (f"https://doi.org/{doi}" if doi else oa_id)

    best_oa = work.get("best_oa_location") or {}
    oa_info = work.get("open_access") or {}
    oa_pdf_url = best_oa.get("pdf_url") or primary_loc.get("pdf_url") or oa_info.get("oa_url")
    oa_landing = best_oa.get("landing_page_url") or landing_url

    inferred_band = infer_band_from_text(title, abstract)
    if inferred_band == FrequencyBand.UNKNOWN:
        inferred_band = band_hint

    from meta_eval.wos_registry import lookup_wos_journal

    wos_entry = lookup_wos_journal(journal, issns)

    return PaperRecord(
        paper_id=doi or short_id,
        doi=doi,
        title=title,
        authors=authors,
        year=work.get("publication_year"),
        publication_date=work.get("publication_date"),
        journal=journal,
        issns=issns,
        publisher=publisher,
        wos_indexed=bool(wos_entry and wos_entry.has_active_wos_if),
        wos_edition=wos_entry.wos_edition if wos_entry else None,
        impact_factor=wos_entry.impact_factor if wos_entry else None,
        abstract=abstract,
        url=landing_url,
        oa_pdf_url=oa_pdf_url,
        xml_url=infer_xml_url(doi, oa_landing),
        is_open_access=bool(oa_info.get("is_oa")),
        cited_by_count=int(work.get("cited_by_count") or 0),
        band_hint=inferred_band,
        is_comment_or_erratum=is_comment_or_erratum_title(title),
        journal_policy=lookup_journal_policy(journal),
        source="openalex",
    )


class OpenAlexHarvester:
    """Systematic OpenAlex client for harvesting microwave & THz metasurface papers."""

    def __init__(
        self,
        mailto: str | None = None,
        api_key: str | None = None,
        timeout: float = 25.0,
        client: httpx.Client | None = None,
    ) -> None:
        import os

        headers = dict(DEFAULT_HEADERS)
        if mailto:
            headers["User-Agent"] = f"MetasurfaceArticleEvaluator/0.1 (mailto:{mailto})"
        self._owns_client = client is None
        self.client = client or httpx.Client(headers=headers, timeout=timeout, follow_redirects=True)
        self.mailto = mailto
        self.api_key = api_key or os.environ.get("OPENALEX_API_KEY")

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "OpenAlexHarvester":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _build_filters(
        self,
        from_year: int | None = None,
        to_year: int | None = None,
        open_access_only: bool = False,
        journal_issn: str | None = None,
    ) -> str:
        parts = ["type:article"]
        if from_year and to_year:
            parts.append(f"publication_year:{from_year}-{to_year}")
        elif from_year:
            parts.append(f"from_publication_date:{from_year}-01-01")
        elif to_year:
            parts.append(f"to_publication_date:{to_year}-12-31")
        if open_access_only:
            parts.append("open_access.is_oa:true")
        if journal_issn:
            parts.append(f"primary_location.source.issn:{journal_issn}")
        return ",".join(parts)

    def search_query(
        self,
        query: str,
        *,
        band_hint: FrequencyBand = FrequencyBand.UNKNOWN,
        from_year: int | None = 2018,
        to_year: int | None = None,
        open_access_only: bool = True,
        journal_issn: str | None = None,
        limit: int = 20,
        sort: str = "publication_date:desc",
        exclude_comments: bool = True,
        wos_only: bool = True,
        scie_only: bool = False,
        min_if: float = 0.0,
    ) -> list[PaperRecord]:
        """Run a single OpenAlex search query and return normalized PaperRecords."""
        from meta_eval.wos_registry import meets_wos_criteria

        per_page = min(max(limit * (4 if wos_only else 2), 20 if wos_only else 1), 100)
        params: dict[str, Any] = {
            "search": query,
            "filter": self._build_filters(from_year, to_year, open_access_only, journal_issn),
            "per-page": per_page,
            "sort": sort,
        }
        if self.mailto:
            params["mailto"] = self.mailto
        if self.api_key:
            params["api_key"] = self.api_key

        resp = self.client.get(OPENALEX_WORKS_URL, params=params)
        resp.raise_for_status()
        data = resp.json()

        papers: list[PaperRecord] = []
        for work in data.get("results") or []:
            rec = parse_openalex_work(work, band_hint=band_hint)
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
        """Check OpenAlex whether a 'Comment on ...' article already cites this paper."""
        if not paper.doi:
            return []
        try:
            resp = self.client.get(f"{OPENALEX_WORKS_URL}/https://doi.org/{paper.doi}")
            if resp.status_code != 200:
                return []
            oa_id = (resp.json().get("id") or "").rsplit("/", 1)[-1]
            if not oa_id:
                return []

            cites_resp = self.client.get(
                OPENALEX_WORKS_URL,
                params={
                    "filter": f"cites:{oa_id},title.search:comment",
                    "per-page": 10,
                },
            )
            if cites_resp.status_code != 200:
                return []
            comment_dois: list[str] = []
            for citing in cites_resp.json().get("results") or []:
                title = (citing.get("display_name") or "").strip()
                if is_comment_or_erratum_title(title):
                    c_doi = normalize_doi(citing.get("doi")) or citing.get("id", "")
                    if c_doi:
                        comment_dois.append(c_doi)
            return comment_dois
        except httpx.HTTPError:
            return []

    def harvest_bands(
        self,
        bands: Iterable[FrequencyBand] = (FrequencyBand.MICROWAVE, FrequencyBand.TERAHERTZ),
        *,
        from_year: int | None = 2020,
        to_year: int | None = None,
        open_access_only: bool = True,
        max_per_band: int = 25,
        check_comments: bool = False,
        custom_queries: list[str] | None = None,
        wos_only: bool = True,
        scie_only: bool = False,
        min_if: float = 0.0,
    ) -> list[PaperRecord]:
        """Harvest deduplicated papers across microwave and/or THz bands."""
        seen: dict[str, PaperRecord] = {}
        band_list = list(bands)

        if custom_queries:
            for q in custom_queries:
                for rec in self.search_query(
                    q,
                    band_hint=band_list[0] if len(band_list) == 1 else FrequencyBand.UNKNOWN,
                    from_year=from_year,
                    to_year=to_year,
                    open_access_only=open_access_only,
                    limit=max_per_band,
                    wos_only=wos_only,
                    scie_only=scie_only,
                    min_if=min_if,
                ):
                    seen.setdefault(rec.paper_id, rec)
        else:
            for band in band_list:
                queries = BAND_QUERIES.get(band, [])
                if not queries:
                    continue
                per_query = max(5, (max_per_band + len(queries) - 1) // len(queries))
                band_count = 0
                for q in queries:
                    if band_count >= max_per_band:
                        break
                    results = self.search_query(
                        q,
                        band_hint=band,
                        from_year=from_year,
                        to_year=to_year,
                        open_access_only=open_access_only,
                        limit=per_query,
                        wos_only=wos_only,
                        scie_only=scie_only,
                        min_if=min_if,
                    )
                    for rec in results:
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
                    p.existing_comment_dois = comments
        return papers
