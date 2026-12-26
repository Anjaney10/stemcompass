"""Registered non-bypassing source adapters for stemcompass."""

from __future__ import annotations

from pipeline.sources.base import SourceAdapter, SourceResult
from pipeline.sources.opportunities_circle_rss import OpportunitiesCircleRssAdapter
from pipeline.sources.oss_programs import OpenSourceProgramsAdapter
from pipeline.sources.scholars4dev_rss import Scholars4DevRssAdapter
from pipeline.sources.simplify_research import SimplifyResearchAdapter
from pipeline.sources.zapply_research import ZapplyResearchAdapter


def get_adapters(*, max_simplify: int = 60) -> dict[str, SourceAdapter]:
    """Return registry mapping adapter names to fresh instances."""
    adapters: list[SourceAdapter] = [
        ZapplyResearchAdapter(),
        OpenSourceProgramsAdapter(),
        SimplifyResearchAdapter(max_items=max_simplify),
        Scholars4DevRssAdapter(),
        OpportunitiesCircleRssAdapter(),
    ]
    return {a.name: a for a in adapters}


__all__ = [
    "SourceAdapter",
    "SourceResult",
    "get_adapters",
    "ZapplyResearchAdapter",
    "OpenSourceProgramsAdapter",
    "SimplifyResearchAdapter",
    "Scholars4DevRssAdapter",
    "OpportunitiesCircleRssAdapter",
]
