"""TraceWeave project-onboarding -> DOORS handoff generator (stdlib only)."""

__version__ = "0.1.0"

GENERATOR_NAME = "tw-onboarding"
GENERATOR_LABEL = "TraceWeave Onboarding Handoff Generator"
HANDOFF_SCHEMA = "traceweave.doors-handoff/v1"
SCAN_SCHEMA = "traceweave.project-scan/v1"
EVIDENCE_SCHEMA = "traceweave/v1"
DECISIONS_SCHEMA = "traceweave.doors-review-decisions/v1"

# Stable machine values for the three human review dispositions of an
# unknown code reference. Only the first one is exportable.
DISP_NEW = "new_requirement_candidate"
DISP_TYPO = "suspect_typo"
DISP_REFRESH = "snapshot_to_refresh"
DISP_UNREVIEWED = "unreviewed"
KNOWN_DISPOSITIONS = (DISP_NEW, DISP_TYPO, DISP_REFRESH)
ALL_DISPOSITIONS = (DISP_UNREVIEWED,) + KNOWN_DISPOSITIONS

DISP_LABELS = {
    DISP_UNREVIEWED: "待人工核实",
    DISP_NEW: "真新增候选（待回填 DOORS）",
    DISP_TYPO: "疑似笔误（改代码注释）",
    DISP_REFRESH: "快照未含该 LLR（仅补导快照）",
}

DISP_STATUS_LABELS = {
    DISP_UNREVIEWED: "待人工核实 · 不导出",
    DISP_NEW: "真新增候选 · 待回填 DOORS",
    DISP_TYPO: "疑似笔误 · 改代码注释并重新评审",
    DISP_REFRESH: "快照未含该 LLR · 仅补导 DOORS 快照",
}

KIND_MATCHED = "already_matched"
KIND_GAP = "doors_gap"
KIND_UNKNOWN = "unknown_reference"
KIND_UNANNOTATED = "unannotated_source"
KIND_ORDER = (KIND_UNKNOWN, KIND_GAP, KIND_MATCHED, KIND_UNANNOTATED)
KIND_LABELS = {
    KIND_MATCHED: "已匹配 · 无需导入",
    KIND_GAP: "DOORS 需求缺口",
    KIND_UNKNOWN: "代码未知引用",
    KIND_UNANNOTATED: "未标注源码（可选）",
}

CANDIDATE_STATUS = "PROPOSED_NOT_APPROVED"
CANDIDATE_CSV_COLUMNS = (
    "CandidateID",
    "ObservedLLRID",
    "SuggestedTitleHint",
    "ProposedRequirementText",
    "DOORSTargetModule",
    "EvidenceFile",
    "EvidenceSymbol",
    "EvidenceLine",
    "AnnotationEvidence",
    "Status",
    "ReviewDisposition",
    "SourceConfig",
    "GeneratedAt",
    "Notes",
)
