"""Strict verification of one inbox snapshot bundle.

Verification is pure/read-only: it never moves or mutates files.  The caller
(the Sync Coordinator) decides whether to materialise a snapshot, quarantine
the bundle, or ignore it as a duplicate.  Every rejection has a stable code in
``result["codes"]`` and human-readable lines in ``result["messages"]``.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

from .config import limit
from .constants import (
    LINKS_CSV_SCHEMA,
    MANIFEST_SCHEMA,
    REQ_CSV_SCHEMA,
    REQUEST_TERMINAL_FAILURE,
    SUPPORTED_CSV_SCHEMAS,
)
from .csv_contract import validate_csv_bytes
from .util import (
    ManifestError,
    canonical_json_bytes,
    is_hex64,
    is_plain_int,
    is_safe_filename,
    is_safe_id,
    parse_utc,
    sha256_hex,
    strict_json_loads,
)

TOP_KEYS = {
    "manifest_schema",
    "snapshot_id",
    "request_id",
    "captured_at_utc",
    "export_mode",
    "baseline",
    "source_system_id",
    "source",
    "agent_version",
    "client_version",
    "scripts",
    "modules",
}
BASELINE_KEYS = {"kind", "requested", "resolved", "approved", "generation"}
SOURCE_KEYS = {"product", "export_host", "agent_name", "agent_id"}
MODULE_KEYS = {"role", "module_path", "module_version", "module_unique_id", "artifacts"}
ARTIFACT_KEYS = {
    "filename",
    "path",
    "schema",
    "bytes",
    "sha256",
    "data_rows",
    "skipped_without_id",
    "skipped_missing_endpoint_id",
    "skipped_unresolved_target",
}
SCRIPT_KEYS = {"role", "name", "sha256", "version"}
SCRIPT_REQUIRED_KEYS = {"role", "name", "sha256"}


def _text(value: Any, *, max_len: int = 512) -> bool:
    return isinstance(value, str) and 0 < len(value) <= max_len and not any(ord(c) < 32 or ord(c) == 127 for c in value)


def _unknown_keys(obj: dict, allowed: set[str], prefix: str, add) -> None:
    for key in sorted(set(obj) - allowed):
        add("E_MANIFEST_UNKNOWN_FIELD", f"{prefix}: unknown field {key!r}")


def _bad_timestamp(value: Any) -> bool:
    try:
        parse_utc(value)
        return False
    except ManifestError:
        return True


def content_fingerprint(modules: list[dict]) -> str:
    """Hash of role/filename/exact-artifact-sha256 tuples (order independent)."""
    items: list[list[str]] = []
    for module in modules:
        for artifact in module.get("artifacts", []):
            items.append([module.get("role", ""), artifact.get("filename", ""), artifact.get("sha256", "")])
    items.sort()
    return sha256_hex(canonical_json_bytes(items))


def verify_bundle(bundle_dir: Path, config: dict[str, Any], state: dict[str, Any], now_dt) -> dict[str, Any]:
    """Verify ``bundle_dir`` and return a verification report (no side effects)."""
    bundle_dir = Path(bundle_dir)
    errors: list[tuple[str, str]] = []
    warnings: list[str] = []
    manifest_sha: str | None = None
    rid_for_rejection: str | None = None

    def add(code: str, message: str) -> None:
        errors.append((code, message))

    def fail(extra: dict | None = None) -> dict[str, Any]:
        codes: list[str] = []
        for code, _ in errors:
            if code not in codes:
                codes.append(code)
        out: dict[str, Any] = {
            "ok": False,
            "codes": codes or ["E_UNKNOWN"],
            "messages": [f"{code}: {msg}" for code, msg in errors][:120],
            "manifest_sha256": manifest_sha,
            "request_id": rid_for_rejection,
        }
        if extra:
            out.update(extra)
        return out

    # ---- manifest file: regular, bounded, strict JSON ---------------------
    try:
        root_stat = os.lstat(bundle_dir)
    except OSError as exc:
        add("E_BUNDLE_UNREADABLE", f"cannot stat bundle: {exc}")
        return fail()
    if stat.S_ISLNK(root_stat.st_mode):
        add("E_SYMLINK", "bundle directory itself is a symbolic link")
        return fail()
    if not stat.S_ISDIR(root_stat.st_mode):
        add("E_NOT_A_DIRECTORY", "bundle entry is not a directory")
        return fail()
    manifest_path = bundle_dir / "manifest.json"
    try:
        mstat = os.lstat(manifest_path)
    except OSError:
        add("E_MANIFEST_MISSING", "manifest.json is absent")
        return fail()
    if stat.S_ISLNK(mstat.st_mode):
        add("E_SYMLINK", "manifest.json is a symbolic link")
        return fail()
    if not stat.S_ISREG(mstat.st_mode):
        add("E_MANIFEST_NOT_REGULAR", "manifest.json is not a regular file")
        return fail()
    max_manifest = limit(config, "max_manifest_bytes")
    if mstat.st_size > max_manifest:
        add("E_MANIFEST_TOO_LARGE", f"manifest is {mstat.st_size} bytes, limit {max_manifest}")
        return fail()
    try:
        with open(manifest_path, "rb") as handle:
            raw = handle.read(max_manifest + 1)
    except OSError as exc:
        add("E_MANIFEST_UNREADABLE", f"cannot read manifest: {exc}")
        return fail()
    if len(raw) > max_manifest:
        add("E_MANIFEST_TOO_LARGE", "manifest grew beyond its size limit while reading")
        return fail()
    manifest_sha = sha256_hex(raw)
    try:
        doc = strict_json_loads(raw, max_bytes=max_manifest)
    except ManifestError as exc:
        add("E_MANIFEST_JSON", str(exc))
        return fail()
    if not isinstance(doc, dict):
        add("E_MANIFEST_JSON", "manifest must be a JSON object")
        return fail()
    if doc.get("manifest_schema") != MANIFEST_SCHEMA:
        add("E_UNKNOWN_MANIFEST_SCHEMA", f"manifest_schema must be {MANIFEST_SCHEMA!r}; got {doc.get('manifest_schema')!r}")
        return fail()

    _unknown_keys(doc, TOP_KEYS, "manifest", add)
    missing = sorted(TOP_KEYS - set(doc))
    for key in missing:
        add("E_MANIFEST_FIELD", f"manifest is missing required field {key!r}")
    if missing:
        return fail()

    snapshot_id = doc.get("snapshot_id")
    request_id = doc.get("request_id")
    if not is_safe_id(snapshot_id):
        add("E_SNAPSHOT_ID", "snapshot_id must match ^[A-Za-z0-9][A-Za-z0-9._-]{2,95}$")
    elif snapshot_id != bundle_dir.name:
        add("E_BUNDLE_ID_MISMATCH", f"bundle directory name {bundle_dir.name!r} != manifest snapshot_id {snapshot_id!r}")
    if not is_safe_id(request_id):
        add("E_REQUEST_ID", "request_id has an invalid format")
        request_id = None
    request = state.get("requests", {}).get(request_id) if isinstance(request_id, str) else None
    if isinstance(request_id, str) and request_id in state.get("requests", {}):
        rid_for_rejection = request_id
    if request is None and isinstance(request_id, str):
        add("E_UNKNOWN_REQUEST", f"request_id {request_id!r} is not a known platform request")
    if errors:
        return fail()

    # ---- request state, timestamps ----------------------------------------
    now = now_dt
    skew = int(config.get("max_clock_skew_seconds", 300))
    captured = None
    if _bad_timestamp(doc.get("captured_at_utc")):
        add("E_TIMESTAMP", "captured_at_utc must be a strict UTC timestamp ending in Z")
    else:
        captured = parse_utc(doc["captured_at_utc"])
        if (captured - now).total_seconds() > skew:
            add("E_CAPTURED_IN_FUTURE", "captured_at_utc is later than platform time plus allowed clock skew")
        try:
            requested_at = parse_utc(request["created_at_utc"])
        except (KeyError, ManifestError):
            add("E_STATE_CORRUPT", "request has no valid created_at_utc")
        else:
            if (requested_at - captured).total_seconds() > skew:
                add("E_CAPTURE_BEFORE_REQUEST", "captured_at_utc predates the sync request beyond allowed clock skew")
    if request.get("status") in REQUEST_TERMINAL_FAILURE:
        add("E_REQUEST_NOT_OPEN", f"request {request_id!r} is {request.get('status')}; a late bundle is not accepted")
    if request.get("source_system_id") != doc.get("source_system_id"):
        add("E_SOURCE_SYSTEM_MISMATCH", "manifest source_system_id differs from the request")
    if doc.get("source_system_id") != config.get("source_system_id"):
        add("E_SOURCE_SYSTEM_MISMATCH", "manifest source_system_id differs from coordinator configuration")

    export_mode = doc.get("export_mode")
    if export_mode not in ("baseline", "working-preview"):
        add("E_EXPORT_MODE", "export_mode must be 'baseline' or 'working-preview'")

    agent_version = doc.get("agent_version")
    client_version = doc.get("client_version")
    if not _text(agent_version, max_len=128):
        add("E_AGENT_VERSION", "agent_version must be a non-empty string (max 128)")
    if not _text(client_version, max_len=256):
        add("E_CLIENT_VERSION", "client_version must be a non-empty string (max 256)")

    # ---- source -----------------------------------------------------------
    source = doc.get("source")
    if not isinstance(source, dict):
        add("E_SOURCE", "source must be an object")
    else:
        _unknown_keys(source, SOURCE_KEYS, "source", add)
        for key in ("product", "export_host", "agent_name"):
            if not _text(source.get(key), max_len=256):
                add("E_SOURCE", f"source.{key} must be a non-empty string")
        if "agent_id" in source and source["agent_id"] is not None and not _text(source["agent_id"], max_len=256):
            add("E_SOURCE", "source.agent_id must be null or a non-empty string")

    # ---- baseline / approval boundary ------------------------------------
    baseline = doc.get("baseline")
    resolved_label: str | None = None
    if not isinstance(baseline, dict):
        add("E_BASELINE", "baseline must be an object")
    else:
        _unknown_keys(baseline, BASELINE_KEYS, "baseline", add)
        for key in BASELINE_KEYS - set(baseline):
            add("E_BASELINE", f"baseline is missing {key!r}")
        kind = baseline.get("kind")
        requested = baseline.get("requested")
        resolved = baseline.get("resolved")
        approved = baseline.get("approved")
        generation = baseline.get("generation")
        if kind not in ("approved-baseline", "working-preview"):
            add("E_BASELINE_KIND", "baseline.kind must be 'approved-baseline' or 'working-preview'")
        if not _text(requested, max_len=128) or not _text(resolved, max_len=128):
            add("E_BASELINE", "baseline.requested and baseline.resolved must be non-empty strings")
        if not isinstance(approved, bool):
            add("E_BASELINE", "baseline.approved must be a boolean")
        if generation is not None and not (is_plain_int(generation) and generation >= 0):
            add("E_BASELINE", "baseline.generation must be null or a non-negative integer")
        if isinstance(resolved, str) and is_safe_filename(resolved):
            resolved_label = resolved
        req_mode = request.get("baseline", {}).get("mode")
        expected_requested = (
            request.get("baseline", {}).get("label")
            if req_mode == "pinned-baseline"
            else ("latest-approved" if req_mode == "latest-approved" else "CURRENT")
        )
        if kind == "approved-baseline":
            if export_mode != "baseline":
                add("E_BASELINE_MODE_MISMATCH", "approved-baseline kind requires export_mode 'baseline'")
            if approved is not True:
                add("E_BASELINE_NOT_APPROVED", "an approved-baseline manifest must set baseline.approved=true; self-declaration is still checked against coordinator config")
            if req_mode not in ("pinned-baseline", "latest-approved"):
                add("E_BASELINE_MODE_MISMATCH", "request asked for working-preview but manifest claims an approved baseline")
            if requested != expected_requested:
                add("E_BASELINE_REQUEST_MISMATCH", f"baseline.requested {requested!r} does not match request expectation {expected_requested!r}")
            if req_mode == "pinned-baseline" and resolved != expected_requested:
                add("E_BASELINE_REQUEST_MISMATCH", f"resolved baseline {resolved!r} differs from pinned request {expected_requested!r}")
            if isinstance(resolved, str):
                entry = config.get("approved_baselines", {}).get(resolved)
                if entry is None:
                    add("E_BASELINE_NOT_APPROVED", f"resolved baseline {resolved!r} is not in the coordinator's approved baseline registry")
                else:
                    if generation != entry.get("generation"):
                        add("E_BASELINE_GENERATION_MISMATCH", "manifest generation does not match the approved baseline registry")
                    if req_mode == "latest-approved" and approved is not True:
                        add("E_BASELINE_NOT_APPROVED", "latest-approved export must be an approved baseline")
        elif kind == "working-preview":
            if export_mode != "working-preview":
                add("E_BASELINE_MODE_MISMATCH", "working-preview kind requires export_mode 'working-preview'")
            if req_mode != "working-preview":
                add("E_BASELINE_MODE_MISMATCH", "working preview was not explicitly requested; it can never satisfy a pinned/latest-approved request")
            if requested != "CURRENT" or resolved != "CURRENT":
                add("E_BASELINE_MODE_MISMATCH", "working-preview must record requested=resolved='CURRENT'")
            if approved is not False:
                add("E_BASELINE_NOT_APPROVED", "working-preview must never claim baseline.approved=true")
            if generation is not None:
                add("E_BASELINE", "working-preview generation must be null")
            if resolved in config.get("approved_baselines", {}):
                add("E_BASELINE_MODE_MISMATCH", "CURRENT must not be registered as an approved baseline")
        if req_mode not in ("pinned-baseline", "latest-approved", "working-preview"):
            add("E_REQUEST_MODE", "request has an unsupported baseline mode")

    # ---- scripts metadata -------------------------------------------------
    scripts = doc.get("scripts")
    if not isinstance(scripts, list):
        add("E_SCRIPTS", "scripts must be a list")
    else:
        scripts_by_role: dict[str, str] = {}
        for index, entry in enumerate(scripts):
            if not isinstance(entry, dict):
                add("E_SCRIPTS", f"scripts[{index}] must be an object")
                continue
            _unknown_keys(entry, SCRIPT_KEYS, f"scripts[{index}]", add)
            for key in SCRIPT_REQUIRED_KEYS - set(entry):
                add("E_SCRIPTS", f"scripts[{index}] is missing {key!r}")
            if "version" in entry and not _text(entry["version"], max_len=64):
                add("E_SCRIPTS", f"scripts[{index}].version must be a non-empty string when present")
            role, name, digest = entry.get("role"), entry.get("name"), entry.get("sha256")
            if role not in config.get("roles", {}):
                add("E_SCRIPTS", f"scripts[{index}] has unknown role {role!r}")
            elif role in scripts_by_role:
                add("E_SCRIPTS", f"duplicate script entry for role {role!r}")
            if not _text(name, max_len=128):
                add("E_SCRIPTS", f"scripts[{index}].name must be a non-empty string")
            if not is_hex64(digest):
                add("E_SCRIPTS", f"scripts[{index}].sha256 must be 64 lower-case hex characters")
            elif role in config.get("roles", {}):
                scripts_by_role[role] = digest
        expected_scripts = config.get("expected_script_sha256", {})
        requested_roles = request.get("levels", [])
        for role, digest in expected_scripts.items():
            if role not in requested_roles:
                continue
            actual = scripts_by_role.get(role)
            if actual is None:
                add("E_SCRIPT_HASH_MISSING", f"coordinator requires a script hash for role {role}")
            elif actual != digest:
                add("E_SCRIPT_HASH_MISMATCH", f"script hash for role {role} does not match the coordinator's approved template hash")

    # ---- modules and artifacts (structure) -------------------------------
    modules = doc.get("modules")
    expected_roles: list[str] = list(request.get("levels", []))
    artifact_checks: list[dict[str, Any]] = []
    seen_roles: set[str] = set()
    declared_total = 0
    if not isinstance(modules, list) or not modules:
        add("E_MODULES", "modules must be a non-empty list")
        modules = []
    max_artifact = limit(config, "max_artifact_bytes")
    max_rows = limit(config, "max_rows_per_artifact")
    for index, module in enumerate(modules):
        if not isinstance(module, dict):
            add("E_MODULES", f"modules[{index}] must be an object")
            continue
        _unknown_keys(module, MODULE_KEYS, f"modules[{index}]", add)
        for key in ("role", "module_path", "module_version", "artifacts"):
            if key not in module:
                add("E_MODULES", f"modules[{index}] is missing {key!r}")
        role = module.get("role")
        if not isinstance(role, str) or role not in config.get("roles", {}):
            add("E_UNKNOWN_MODULE", f"modules[{index}].role {role!r} is not configured")
            continue
        if role in seen_roles:
            add("E_DUPLICATE_MODULE", f"role {role} appears more than once")
            continue
        seen_roles.add(role)
        if role not in expected_roles:
            add("E_UNEXPECTED_MODULE", f"role {role} was not requested")
        cfg_role = config["roles"][role]
        if isinstance(baseline, dict) and baseline.get("kind") == "approved-baseline" and cfg_role.get("baseline_aware", True) is False:
            add("E_ROLE_NOT_BASELINE_AWARE", f"{role}: coordinator marks this role baseline_aware=false; it may only appear in working-preview snapshots")
        if module.get("module_path") != cfg_role["module_path"]:
            add("E_MODULE_PATH_MISMATCH", f"{role}: module_path does not match coordinator configuration")
        if "module_unique_id" in module and module["module_unique_id"] is not None and not _text(module["module_unique_id"], max_len=128):
            add("E_MODULES", f"{role}: module_unique_id must be null or a non-empty string")
        if resolved_label is not None and module.get("module_version") != resolved_label:
            add("E_MODULE_VERSION_MISMATCH", f"{role}: module_version {module.get('module_version')!r} != resolved baseline {resolved_label!r}")
        artifacts = module.get("artifacts")
        if not isinstance(artifacts, list) or len(artifacts) != 1:
            add("E_ARTIFACT_COUNT", f"{role}: each module role must carry exactly one artifact")
            continue
        artifact = artifacts[0]
        if not isinstance(artifact, dict):
            add("E_ARTIFACTS", f"{role}: artifact must be an object")
            continue
        _unknown_keys(artifact, ARTIFACT_KEYS, f"artifacts[{role}]", add)
        for key in ("filename", "path", "schema", "bytes", "sha256", "data_rows"):
            if key not in artifact:
                add("E_ARTIFACTS", f"{role}: artifact is missing {key!r}")
        filename = artifact.get("filename")
        if not is_safe_filename(filename):
            add("E_UNSAFE_PATH", f"{role}: artifact.filename is not a safe filename")
            continue
        if filename != cfg_role["artifact"]:
            add("E_ARTIFACT_NAME_MISMATCH", f"{role}: filename {filename!r} != configured {cfg_role['artifact']!r}")
        path = artifact.get("path")
        if not isinstance(path, str) or path != f"artifacts/{filename}":
            add("E_UNSAFE_PATH", f"{role}: artifact.path must be exactly 'artifacts/{filename}' (no traversal, absolute, or alternate paths)")
            continue
        schema = artifact.get("schema")
        if schema not in SUPPORTED_CSV_SCHEMAS:
            add("E_UNKNOWN_SCHEMA", f"{role}: artifact schema {schema!r} is not supported")
            continue
        if schema != cfg_role["schema"]:
            add("E_SCHEMA_MISMATCH", f"{role}: artifact schema {schema!r} != configured {cfg_role['schema']!r}")
        size = artifact.get("bytes")
        digest = artifact.get("sha256")
        data_rows = artifact.get("data_rows")
        ok_shape = True
        if not is_plain_int(size) or size < 0 or size > max_artifact:
            add("E_SIZE", f"{role}: bytes must be an integer in [0, {max_artifact}]")
            ok_shape = False
        if not is_hex64(digest):
            add("E_HASH_FORMAT", f"{role}: sha256 must be 64 lower-case hex characters")
            ok_shape = False
        if not is_plain_int(data_rows) or data_rows < 0 or data_rows > max_rows:
            add("E_ROWS", f"{role}: data_rows must be an integer in [0, {max_rows}]")
            ok_shape = False
        for skip_key in ("skipped_without_id", "skipped_missing_endpoint_id", "skipped_unresolved_target"):
            if skip_key not in artifact:
                continue
            skip_value = artifact[skip_key]
            if not (is_plain_int(skip_value) and skip_value >= 0):
                add("E_SKIP_COUNT", f"{role}: {skip_key} must be a non-negative integer")
            elif skip_value > 0:
                if skip_key == "skipped_without_id":
                    warnings.append(f"W_SKIPPED_WITHOUT_ID: {role}/{filename}: {skip_value} object(s) had no configured ID and were intentionally omitted by the DXL template; reconcile against expected object counts")
                elif skip_key == "skipped_missing_endpoint_id":
                    warnings.append(f"W_SKIPPED_MISSING_ENDPOINT_ID: {role}/{filename}: {skip_value} link candidate(s) skipped because an endpoint had no business ID; reconcile")
                else:
                    warnings.append(f"W_SKIPPED_UNRESOLVED_TARGET: {role}/{filename}: {skip_value} link candidate(s) skipped because a target could not be resolved; reconcile")
        if ok_shape:
            declared_total += size
            artifact_checks.append({"role": role, "filename": filename, "path": path, "schema": schema, "bytes": size, "sha256": digest, "data_rows": data_rows})
    for role in expected_roles:
        if role not in seen_roles:
            add("E_MISSING_MODULE", f"requested role {role} is missing; a snapshot is all-or-nothing")
    if declared_total > limit(config, "max_total_artifact_bytes"):
        add("E_TOTAL_SIZE", "declared total artifact bytes exceed the configured limit")
    if len({a["path"] for a in artifact_checks}) != len(artifact_checks):
        add("E_DUPLICATE_ARTIFACT", "the same artifact path is declared more than once")

    # ---- bundle tree hygiene: only manifest + declared artifacts ----------
    allowed_files = {"manifest.json"} | {a["path"] for a in artifact_checks}

    def walk(rel: str) -> None:
        directory = bundle_dir if not rel else bundle_dir / rel
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError as exc:
            add("E_BUNDLE_UNREADABLE", f"cannot list {rel or '.'}: {exc}")
            return
        for entry in entries:
            child = entry.name if not rel else rel + "/" + entry.name
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError as exc:
                add("E_BUNDLE_UNREADABLE", f"cannot stat {child}: {exc}")
                continue
            if stat.S_ISLNK(st.st_mode):
                add("E_SYMLINK", f"symbolic link not allowed in bundle: {child}")
                continue
            if stat.S_ISDIR(st.st_mode):
                if child != "artifacts":
                    add("E_UNEXPECTED_ENTRY", f"unexpected directory in bundle: {child}")
                else:
                    walk(child)
                continue
            if not stat.S_ISREG(st.st_mode):
                add("E_UNEXPECTED_ENTRY", f"special file not allowed in bundle: {child}")
                continue
            if child not in allowed_files:
                add("E_UNEXPECTED_ENTRY", f"unlisted file in bundle: {child}")

    walk("")

    # ---- artifact bytes, CSV parsing, row-level checks --------------------
    files: dict[str, bytes] = {"manifest.json": raw}
    requirement_ids: set[str] = set()
    link_rows: list[list[str]] = []
    row_counts: dict[str, int] = {}
    if captured is not None:
        for check in artifact_checks:
            role, relpath, filename = check["role"], check["path"], check["filename"]
            target = bundle_dir / relpath
            try:
                lst = os.lstat(target)
            except OSError:
                add("E_ARTIFACT_MISSING", f"{role}: declared artifact {relpath} is missing")
                continue
            if stat.S_ISLNK(lst.st_mode) or not stat.S_ISREG(lst.st_mode):
                add("E_SYMLINK", f"{role}: artifact is not a regular file")
                continue
            if lst.st_size > max_artifact:
                add("E_ARTIFACT_TOO_LARGE", f"{role}: artifact exceeds {max_artifact} bytes")
                continue
            try:
                with open(target, "rb") as handle:
                    data = handle.read(max_artifact + 1)
            except OSError as exc:
                add("E_ARTIFACT_UNREADABLE", f"{role}: cannot read artifact: {exc}")
                continue
            if len(data) > max_artifact:
                add("E_ARTIFACT_TOO_LARGE", f"{role}: artifact exceeds {max_artifact} bytes")
                continue
            if len(data) != check["bytes"]:
                add("E_SIZE_MISMATCH", f"{role}/{filename}: manifest bytes={check['bytes']} actual={len(data)}")
            actual_digest = sha256_hex(data)
            if actual_digest != check["sha256"]:
                add("E_HASH_MISMATCH", f"{role}/{filename}: SHA-256 does not match manifest")
            files[relpath] = data
            csv_report = validate_csv_bytes(check["schema"], data)
            if csv_report is None:
                add("E_UNKNOWN_SCHEMA", f"{role}: no validator for schema {check['schema']!r}")
                continue
            if csv_report.errors:
                for line in csv_report.errors[:30]:
                    code = "E_CSV_" + line.split(":", 1)[0].strip()
                    add(code, f"{role}/{filename}: {line}")
                if len(csv_report.errors) > 30:
                    add("E_CSV_TOO_MANY", f"{role}/{filename}: {len(csv_report.errors) - 30} further CSV errors suppressed")
            for line in csv_report.warnings[:20]:
                if len(warnings) < 80:
                    warnings.append(f"{role}/{filename}: {line}")
            if csv_report.row_count != check["data_rows"]:
                add("E_ROW_COUNT_MISMATCH", f"{role}/{filename}: manifest data_rows={check['data_rows']} parsed={csv_report.row_count}")
            row_counts[role] = csv_report.row_count
            expected_version = resolved_label if resolved_label is not None else ""
            if check["schema"] == REQ_CSV_SCHEMA:
                cfg_module_path = config["roles"][role]["module_path"]
                for row in csv_report.rows:
                    if len(row) != 9:
                        continue
                    requirement_ids.add(row[0])
                    if row[3] != cfg_module_path:
                        add("E_ROW_MODULE_MISMATCH", f"{role}/{filename}: row ID {row[0]!r} Module {row[3]!r} != configured {cfg_module_path!r}")
                        break
                    if row[4] != expected_version:
                        add("E_ROW_VERSION_MISMATCH", f"{role}/{filename}: row ID {row[0]!r} Module Version {row[4]!r} != resolved baseline {expected_version!r}")
                        break
            elif check["schema"] == LINKS_CSV_SCHEMA:
                if csv_report.valid:
                    link_rows.extend(csv_report.rows)

    # ---- cross-artifact sanity (warnings only; never changes baseline) ----
    if link_rows:
        unresolved = 0
        for row in link_rows:
            if len(row) == 9 and (row[1] not in requirement_ids or row[2] not in requirement_ids):
                unresolved += 1
        if unresolved:
            warnings.append(f"W_UNRESOLVED_LINK_ENDPOINTS: {unresolved} link row(s) reference an ID not present in this snapshot's requirement modules")

    if errors:
        return fail()

    return {
        "ok": True,
        "codes": [],
        "messages": [],
        "manifest": doc,
        "manifest_sha256": manifest_sha,
        "content_fingerprint": content_fingerprint(modules),
        "files": files,
        "artifact_count": len(artifact_checks),
        "total_bytes": sum(a["bytes"] for a in artifact_checks),
        "row_counts": row_counts,
        "warnings": warnings[:80],
        "warning_count": len(warnings),
        "request_id": request_id,
        "snapshot_id": snapshot_id,
    }
