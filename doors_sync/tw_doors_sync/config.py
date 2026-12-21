"""Coordinator site configuration loading and validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .constants import CONFIG_SCHEMA, REQ_CSV_SCHEMA, SUPPORTED_CSV_SCHEMAS
from .util import ManifestError, SyncError, is_hex64, is_plain_int, is_safe_filename, strict_json_loads

DEFAULT_CONFIG_PATH = Path(__file__).resolve().with_name("default_config.json")
MAX_CONFIG_BYTES = 1024 * 1024


def _bad(message: str) -> SyncError:
    return SyncError("INVALID_CONFIG", message, exit_code=2)


def validate_config(config: Any) -> dict:
    """Validate the fields used by the prototype; return the same object."""
    if not isinstance(config, dict):
        raise _bad("config must be a JSON object")
    if config.get("config_schema") != CONFIG_SCHEMA:
        raise _bad(f"config_schema must be {CONFIG_SCHEMA}")
    if not isinstance(config.get("source_system_id"), str) or not config["source_system_id"].strip():
        raise _bad("source_system_id must be a non-empty string")
    if config.get("exchange_mode", "production") not in ("simulation", "production"):
        raise _bad("exchange_mode must be 'simulation' or 'production'")
    approved = config.get("approved_baselines")
    if not isinstance(approved, dict):
        raise _bad("approved_baselines must be an object")
    generations: set[int] = set()
    for label, entry in approved.items():
        if not isinstance(label, str) or not label or label == "CURRENT" or not isinstance(entry, dict):
            raise _bad("each approved baseline needs a non-CURRENT label and an object entry")
        if entry.get("approved") is not True:
            raise _bad(f"approved_baselines[{label!r}].approved must be true; omit unapproved baselines")
        if not is_plain_int(entry.get("generation")) or entry["generation"] < 0:
            raise _bad(f"approved_baselines[{label!r}].generation must be a non-negative integer")
        if entry["generation"] in generations:
            raise _bad("approved baseline generations must be unique")
        generations.add(entry["generation"])
    roles = config.get("roles")
    if not isinstance(roles, dict) or not roles:
        raise _bad("roles must be a non-empty object")
    artifacts: set[str] = set()
    for role, entry in roles.items():
        if not isinstance(role, str) or not role or role != role.upper() or not isinstance(entry, dict):
            raise _bad("role names must be upper-case strings with object entries")
        if not isinstance(entry.get("module_path"), str) or not entry["module_path"].startswith("/"):
            raise _bad(f"roles[{role}].module_path must be an absolute DOORS path")
        filename = entry.get("artifact")
        if not is_safe_filename(filename):
            raise _bad(f"roles[{role}].artifact must be a safe filename")
        if filename in artifacts:
            raise _bad("artifact filenames must be unique across roles")
        artifacts.add(filename)
        schema = entry.get("schema")
        if schema not in SUPPORTED_CSV_SCHEMAS:
            raise _bad(f"roles[{role}].schema {schema!r} is not a supported CSV schema")
        if role != "LINKS" and schema != REQ_CSV_SCHEMA:
            raise _bad(f"roles[{role}] must use {REQ_CSV_SCHEMA}")
        if "baseline_aware" in entry and not isinstance(entry["baseline_aware"], bool):
            raise _bad(f"roles[{role}].baseline_aware must be a boolean when present")
    defaults = config.get("default_levels")
    if not isinstance(defaults, list) or not defaults or any(level not in roles for level in defaults) or len(set(defaults)) != len(defaults):
        raise _bad("default_levels must be a non-empty list of unique configured roles")
    policy = config.get("freshness_policy")
    if not isinstance(policy, dict):
        raise _bad("freshness_policy is required")
    warn = policy.get("warn_after_hours")
    stale = policy.get("stale_after_hours")
    if not isinstance(warn, (int, float)) or isinstance(warn, bool) or not isinstance(stale, (int, float)) or isinstance(stale, bool) or warn < 0 or stale < warn:
        raise _bad("freshness_policy requires 0 <= warn_after_hours <= stale_after_hours")
    timeout = config.get("request_timeout_seconds", 3600)
    if not is_plain_int(timeout) or timeout <= 0:
        raise _bad("request_timeout_seconds must be a positive integer")
    skew = config.get("max_clock_skew_seconds", 300)
    if not is_plain_int(skew) or skew < 0:
        raise _bad("max_clock_skew_seconds must be a non-negative integer")
    limits = config.get("limits", {})
    for key, default in (("max_manifest_bytes", 1048576), ("max_artifact_bytes", 33554432), ("max_total_artifact_bytes", 134217728), ("max_rows_per_artifact", 200000)):
        value = limits.get(key, default)
        if not is_plain_int(value) or value <= 0:
            raise _bad(f"limits.{key} must be a positive integer")
    expected = config.get("expected_script_sha256", {})
    if not isinstance(expected, dict):
        raise _bad("expected_script_sha256 must be an object")
    for role, digest in expected.items():
        if role not in roles or not is_hex64(digest):
            raise _bad(f"expected_script_sha256[{role!r}] must be a lower-case SHA-256 for a configured role")
    return config


def load_config_file(path: Path) -> dict:
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise _bad(f"cannot read config {path}: {exc}") from exc
    try:
        return validate_config(strict_json_loads(raw, max_bytes=MAX_CONFIG_BYTES))
    except ManifestError as exc:
        raise _bad(f"invalid config JSON: {exc}") from exc


def default_config() -> dict:
    return load_config_file(DEFAULT_CONFIG_PATH)


def limit(config: dict, key: str) -> int:
    defaults = {
        "max_manifest_bytes": 1048576,
        "max_artifact_bytes": 33554432,
        "max_total_artifact_bytes": 134217728,
        "max_rows_per_artifact": 200000,
    }
    return int(config.get("limits", {}).get(key, defaults[key]))
