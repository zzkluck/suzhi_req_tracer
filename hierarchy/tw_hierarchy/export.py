"""Spreadsheet-friendly export of normalized inter-level links."""

from __future__ import annotations

from typing import Any, Dict

from .csvio import BOM, csv_field


EXPORT_HEADER = [
    "Link ID",
    "Upstream ID",
    "Upstream Level",
    "Upstream Title",
    "Downstream ID",
    "Downstream Level",
    "Downstream Title",
    "Relation",
    "Relation Label",
    "Origin",
    "Source Row",
    "Raw Direction",
    "Raw Source ID",
    "Raw Target ID",
    "Status",
    "CSV Link ID",
]


def export_links_csv(model: Dict[str, Any]) -> bytes:
    """Render admitted normalized hierarchy links as BOM+CRLF CSV."""
    hierarchy = model["hierarchy"]
    req = {r["id"]: r for r in hierarchy["requirements"]}
    lines = [",".join(EXPORT_HEADER)]
    for link in hierarchy["links"]:
        row = [
            link["id"],
            link["upstreamId"],
            link["upstreamLevel"],
            req[link["upstreamId"]]["title"],
            link["downstreamId"],
            link["downstreamLevel"],
            req[link["downstreamId"]]["title"],
            link["relation"],
            link["relationLabel"],
            link["origin"],
            str(link["sourceRow"]),
            link["rawDirection"],
            link["rawSourceId"],
            link["rawTargetId"],
            link["status"],
            link["linkId"],
        ]
        lines.append(",".join(csv_field(cell) for cell in row))
    return BOM + ("\r\n".join(lines) + "\r\n").encode("utf-8")
