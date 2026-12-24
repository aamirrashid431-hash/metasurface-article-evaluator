"""Parsers for JATS XML, HTML, PDF, and plain text scholarly articles."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup
from pypdf import PdfReader

from meta_eval.harvester.fulltext import FullTextResult


@dataclass
class ParsedDocument:
    title: str = ""
    abstract: str = ""
    full_text: str = ""
    figure_captions: list[str] = field(default_factory=list)
    equations: list[str] = field(default_factory=list)
    source_format: str = "text"


def _clean_whitespace(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u2009", " ").replace("\u2013", "-").replace("\u2014", "-")
    text = text.replace("\u2212", "-")
    return re.sub(r"[ \t]+", " ", text).strip()


def parse_jats_xml(xml_text: str) -> ParsedDocument:
    """Parse JATS XML (MDPI, PLOS, PMC, Springer OA) into clean text, captions, and equations."""
    soup = BeautifulSoup(xml_text, "xml")

    title_el = soup.find("article-title")
    title = _clean_whitespace(title_el.get_text(" ", strip=True)) if title_el else ""

    abstract_el = soup.find("abstract")
    abstract = _clean_whitespace(abstract_el.get_text(" ", strip=True)) if abstract_el else ""

    captions: list[str] = []
    for fig in soup.find_all("fig"):
        cap = fig.find("caption")
        if cap:
            captions.append(_clean_whitespace(cap.get_text(" ", strip=True)))

    equations: list[str] = []
    for eq in soup.find_all(["disp-formula", "inline-formula"]):
        eq_txt = _clean_whitespace(eq.get_text(" ", strip=True))
        if eq_txt:
            equations.append(eq_txt)

    body = soup.find("body")
    body_text = _clean_whitespace(body.get_text("\n", strip=True)) if body else ""
    combined = "\n\n".join(part for part in (title, abstract, body_text) if part)

    return ParsedDocument(
        title=title,
        abstract=abstract,
        full_text=combined,
        figure_captions=captions,
        equations=equations,
        source_format="xml",
    )


def parse_html(html_text: str) -> ParsedDocument:
    """Parse HTML article landing/full-text page."""
    soup = BeautifulSoup(html_text, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
        tag.decompose()

    title_el = soup.find("h1") or soup.find("title")
    title = _clean_whitespace(title_el.get_text(" ", strip=True)) if title_el else ""

    captions: list[str] = []
    for figcap in soup.find_all(["figcaption"]):
        txt = _clean_whitespace(figcap.get_text(" ", strip=True))
        if txt:
            captions.append(txt)

    main = soup.find("article") or soup.find("main") or soup.body or soup
    full_text = _clean_whitespace(main.get_text("\n", strip=True))
    return ParsedDocument(
        title=title,
        abstract="",
        full_text=full_text,
        figure_captions=captions,
        source_format="html",
    )


def parse_pdf_bytes(pdf_bytes: bytes) -> ParsedDocument:
    """Extract text and figure captions from a PDF byte buffer."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages: list[str] = []
    for page in reader.pages:
        try:
            txt = page.extract_text() or ""
            if txt.strip():
                pages.append(_clean_whitespace(txt))
        except Exception:
            continue

    full_text = "\n\n".join(pages)
    captions = re.findall(
        r"(?:Fig(?:ure)?\.?\s*\d+[.:][^\n]{10,300})", full_text, flags=re.IGNORECASE
    )
    return ParsedDocument(
        full_text=full_text,
        figure_captions=[_clean_whitespace(c) for c in captions],
        source_format="pdf",
    )


def parse_file(path: Path) -> ParsedDocument:
    """Parse a local PDF, XML, HTML, or plain text file."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf_bytes(path.read_bytes())
    text = path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".xml":
        return parse_jats_xml(text)
    if suffix in (".html", ".htm"):
        return parse_html(text)
    return ParsedDocument(full_text=_clean_whitespace(text), source_format="text")


def parse_document(ft: FullTextResult, fallback_title: str = "", fallback_abstract: str = "") -> ParsedDocument:
    """Dispatch parser according to FullTextResult content type."""
    if ft.content_type == "xml" and ft.text:
        doc = parse_jats_xml(ft.text)
    elif ft.content_type == "pdf" and ft.raw_bytes:
        doc = parse_pdf_bytes(ft.raw_bytes)
    elif ft.content_type == "html" and ft.text:
        doc = parse_html(ft.text)
    else:
        doc = ParsedDocument(
            title=fallback_title,
            abstract=fallback_abstract,
            full_text=_clean_whitespace(ft.text or f"{fallback_title}\n\n{fallback_abstract}"),
            source_format="abstract_only",
        )

    if not doc.title and fallback_title:
        doc.title = fallback_title
    if not doc.abstract and fallback_abstract:
        doc.abstract = fallback_abstract
    if fallback_abstract and fallback_abstract[:80].lower() not in doc.full_text.lower():
        doc.full_text = f"{doc.title}\n\n{fallback_abstract}\n\n{doc.full_text}".strip()
    return doc
