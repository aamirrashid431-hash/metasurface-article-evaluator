"""Reporting utilities: Markdown audit reports and self-contained HTML triage dashboard."""

from meta_eval.reporting.dashboard import render_html_dashboard
from meta_eval.reporting.markdown import render_markdown_report

__all__ = ["render_markdown_report", "render_html_dashboard"]
