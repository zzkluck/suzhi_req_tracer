"""SSY TraceWeave three-level requirement hierarchy importer and query core.

Standard-library only.  The package never executes imported CSV/JSON content
and never talks to DOORS; it consumes read-only exported artifacts.
"""

__version__ = "1.0.0"
TOOL_NAME = "tw_hierarchy"
MODEL_SCHEMA = "traceweave/v1"
HIERARCHY_SCHEMA = "traceweave.hierarchy/v1"
RELATED_SCHEMA = "traceweave.related/v1"
LINK_SCHEMA = "doors-trace-links-v1"

LEVELS = [
    {
        "id": "TOP",
        "name": "顶层需求",
        "englishName": "Top-Level Requirements",
        "order": 1,
        "shortName": "顶层",
    },
    {
        "id": "HLR",
        "name": "高级需求",
        "englishName": "High-Level Requirements",
        "order": 2,
        "shortName": "高级",
    },
    {
        "id": "LLR",
        "name": "低级需求",
        "englishName": "Low-Level Requirements",
        "order": 3,
        "shortName": "低级",
    },
]
LEVEL_ORDER = {item["id"]: item["order"] for item in LEVELS}
LEVEL_BY_ORDER = {item["order"]: item["id"] for item in LEVELS}

RELATION_LABELS = {
    "derives": "派生分解",
    "derives_from": "派生自",
    "refines": "细化说明",
    "refines_to": "细化为",
    "allocates": "分配实现",
    "realizes": "实现验证",
    "elaborates": "详细阐述",
    "satisfies": "满足",
}
