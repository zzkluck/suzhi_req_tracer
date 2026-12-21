"""Wire contracts and constants for the DOORS snapshot exchange."""

PACKAGE_VERSION = "0.1.0"

MANIFEST_SCHEMA = "traceweave.doors.snapshot.v2"
REQUEST_SCHEMA = "traceweave.doors.sync.request.v1"
PENDING_SCHEMA = "traceweave.doors.sync.pending.v1"
RESULT_SCHEMA = "traceweave.doors.sync.result.v1"
PROGRESS_SCHEMA = "traceweave.doors.sync.progress.v1"
RESULT_SCHEMA_AGENT_STATE = "traceweave.doors.sync.agent_state.v1"
CONFIG_SCHEMA = "traceweave.doors.sync.config.v1"
STATE_SCHEMA = "traceweave.doors.sync.state.v1"
STATUS_SCHEMA = "traceweave.doors.sync.status.v1"
REJECTION_SCHEMA = "traceweave.doors.sync.rejection.v1"
DEMO_SOURCE_SCHEMA = "traceweave.doors.sync.demo_source.v1"

REQ_CSV_SCHEMA = "doors-csv-v1"
LINKS_CSV_SCHEMA = "doors-trace-links-v1"

REQ_MODES = ("pinned-baseline", "latest-approved", "working-preview")
REQ_HEADER = (
    "ID",
    "Title",
    "Text",
    "Module",
    "Module Version",
    "Absolute Number",
    "Object ID",
    "Status",
    "Modified",
)
# Final header from doors-dxl (2026-12-17 contract message).  The 8-column
# variant without the optional LinkType is accepted as a compatibility alias.
LINK_HEADER = (
    "LinkID",
    "SourceID",
    "TargetID",
    "Relation",
    "SourceModule",
    "TargetModule",
    "LinkModule",
    "LinkType",
    "Status",
)
LINK_HEADER_NO_TYPE = (
    "LinkID",
    "SourceID",
    "TargetID",
    "Relation",
    "SourceModule",
    "TargetModule",
    "LinkModule",
    "Status",
)

SUPPORTED_CSV_SCHEMAS = (REQ_CSV_SCHEMA, LINKS_CSV_SCHEMA)

SIMULATOR_AGENT_NAME = "tw-doors-sync-simulator"
WINDOWS_AGENT_NAME = "tw-doors-export-agent"

REQUEST_ACTIVE_STATUSES = ("queued", "running", "exported")
REQUEST_TERMINAL_FAILURE = ("failed", "timeout", "rejected", "cancelled")

ERROR_NEXT_STEP = {
    "E_HASH_MISMATCH": "哈希校验失败，不激活；保留隔离包并请导出站管理员排查传输/磁盘/模板。",
    "E_BASELINE_CONFLICT": "同一已批准基线出现不同内容，已隔离；请管理员核对 DOORS 基线与导出环境，不得静默替换。",
    "E_UNKNOWN_MANIFEST_SCHEMA": "清单 schema 不受支持，已隔离；请升级平台或改用已批准的代理版本。",
    "E_UNKNOWN_SCHEMA": "产物 schema 不受支持，已隔离；请核对代理与平台版本。",
}
