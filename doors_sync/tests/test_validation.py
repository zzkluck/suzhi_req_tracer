"""Adversarial bundle validation: integrity, schema, paths, symlinks, atomicity."""

from __future__ import annotations

import hashlib
import os
import shutil
import unittest

from _support import CAP_T, REQ_T, SYNC_T, SyncTestCase, plus
from tw_doors_sync.constants import REQ_HEADER
from tw_doors_sync.coordinator import activate_snapshot, sync_once
from tw_doors_sync.csv_contract import validate_csv_bytes, validate_links_bytes, validate_requirements_bytes
from tw_doors_sync.exchange import Exchange
from tw_doors_sync.util import SyncError, pretty_json_bytes, sha256_hex, strict_json_loads


def _artifact_path(bundle, role: str, manifest: dict):
    for module in manifest["modules"]:
        if module["role"] == role:
            return bundle / module["artifacts"][0]["path"]
    raise AssertionError(f"role {role} not in manifest")


def _module_entry(manifest: dict, role: str) -> dict:
    for module in manifest["modules"]:
        if module["role"] == role:
            return module
    raise AssertionError(f"role {role} not in manifest")


class IntegrityAndSchemaTests(SyncTestCase):
    def test_skip_counters_and_template_versions_are_carried_and_surface_warnings(self):
        self.init()
        self.export("req-skip-0001")
        rec = self.state()["snapshots"]["snap-skip-0001"]
        self.assertEqual({s["role"]: s.get("version") for s in rec["scripts"]}, {"TOP": "1.0.0", "HLR": "1.0.0", "LLR": "1.0.0", "LINKS": "1.0.0"})
        artifacts = {m["role"]: m["artifacts"][0] for m in rec["modules"]}
        self.assertEqual(artifacts["TOP"]["skipped_without_id"], 1)
        self.assertEqual(artifacts["HLR"]["skipped_without_id"], 1)
        self.assertEqual(artifacts["LLR"]["skipped_without_id"], 2)
        self.assertEqual(artifacts["LINKS"]["skipped_missing_endpoint_id"], 0)
        self.assertEqual(artifacts["LINKS"]["skipped_unresolved_target"], 0)
        warnings = rec["warnings"]
        self.assertEqual(sum(1 for w in warnings if "W_SKIPPED_WITHOUT_ID" in w), 3)
        self.assertFalse(any("W_SKIPPED_UNRESOLVED_TARGET" in w for w in warnings))
        self.assertGreaterEqual(rec["warning_count"], 3)
        status = self.status(plus(SYNC_T, 1))
        cand = status["staged"][0]
        self.assertEqual(cand["warnings"], rec["warnings"][:10])
        by_role = {a["role"]: a for a in cand["artifact_hashes"]}
        self.assertEqual(by_role["TOP"]["skips"], {"skipped_without_id": 1})
        self.assertEqual(by_role["LINKS"]["skips"], {"skipped_missing_endpoint_id": 0, "skipped_unresolved_target": 0})

    def test_invalid_skip_counter_is_rejected_and_nonzero_link_skip_warns(self):
        self.init()
        self.export("req-skip-bad-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        _module_entry(manifest, "LINKS")["artifacts"][0]["skipped_missing_endpoint_id"] = -1
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertIn("E_SKIP_COUNT", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})
        # Non-zero link skip count (unresolved endpoints) is metadata, not a silent drop: accept with warning.
        self.export("req-skip-warn-0001", do_sync=False, req_time=plus(SYNC_T, 1), cap=plus(SYNC_T, 5))
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        _module_entry(manifest, "LINKS")["artifacts"][0]["skipped_unresolved_target"] = 2
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=plus(SYNC_T, 6))
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], ["snap-skip-warn-0001"])
        rec = self.state()["snapshots"]["snap-skip-warn-0001"]
        self.assertTrue(any("W_SKIPPED_UNRESOLVED_TARGET: LINKS/TRACE_LINKS.doors.csv: 2" in w for w in rec["warnings"]))
        self.assertEqual(rec["modules"][3]["artifacts"][0]["skipped_unresolved_target"], 2)

    def test_hash_tamper_is_quarantined_rejected_and_never_activated(self):
        self.init()
        self.export("req-tamper-0001", do_sync=False)
        bundle = self.single_bundle()
        sid = bundle.name
        target = bundle / "artifacts" / "TOP.doors.csv"
        data = target.read_bytes()
        tampered = data.replace(b"TOP-001", b"TOP-00X", 1)
        self.assertEqual(len(tampered), len(data))
        target.write_bytes(tampered)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertEqual(len(out["rejected"]), 1)
        codes = out["rejected"][0]["codes"]
        self.assertIn("E_HASH_MISMATCH", codes)
        self.assertNotIn("E_SIZE_MISMATCH", codes)
        self.assertEqual(self.state()["snapshots"], {})
        self.assertIsNone(self.state()["active_snapshot_id"])
        req = self.state()["requests"]["req-tamper-0001"]
        self.assertEqual(req["status"], "rejected")
        self.assertEqual(req["error"]["code"], "E_HASH_MISMATCH")
        qid = out["rejected"][0]["quarantine_id"]
        qdir = Exchange(self.root).quarantine / qid
        self.assertTrue((qdir / "rejection.json").exists())
        self.assertTrue((qdir / "bundle" / "manifest.json").exists())
        rejection = strict_json_loads((qdir / "rejection.json").read_bytes())
        self.assertEqual(rejection["codes"], ["E_HASH_MISMATCH"])
        self.assertEqual(rejection["manifest_sha256"], sha256_hex(pretty_json_bytes(self.manifest_from_quarantine(qdir))))
        self.assertEqual((qdir / "bundle" / "artifacts" / "TOP.doors.csv").read_bytes(), tampered)
        self.assertEqual(self.inbox_dirs(), [])
        self.assertEqual(self.audit()[-1]["event"], "bundle_rejected")
        self.assertEqual(self.audit()[-1]["data"]["quarantine_id"], qid)
        with self.assertRaises(SyncError) as ctx:
            activate_snapshot(self.root, snapshot_id=sid, actor="reviewer", now=plus(SYNC_T, 1))
        self.assertEqual(ctx.exception.code, "SNAPSHOT_NOT_FOUND")
        status = self.status(plus(SYNC_T, 2))
        self.assertEqual(status["active"], None)
        self.assertEqual(status["last_failure"]["code"], "E_HASH_MISMATCH")
        self.assertIn("哈希校验失败", status["last_failure"]["next_step"])
        self.assertEqual(status["quarantine"]["count_total"], 1)

    @staticmethod
    def manifest_from_quarantine(qdir) -> dict:
        return strict_json_loads((qdir / "bundle" / "manifest.json").read_bytes())

    def test_declared_size_mismatch_is_rejected(self):
        self.init()
        self.export("req-size-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        manifest["modules"][0]["artifacts"][0]["bytes"] += 1
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertIn("E_SIZE_MISMATCH", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})

    def test_unknown_manifest_schema_and_unknown_field_are_rejected(self):
        self.init()
        self.export("req-schema-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        manifest["manifest_schema"] = "traceweave.doors.snapshot.v999"
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["rejected"][0]["codes"], ["E_UNKNOWN_MANIFEST_SCHEMA"])
        self.assertEqual(self.state()["snapshots"], {})
        self.export("req-schema-0002", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        manifest["unexpected_extension"] = {"trust": "me"}
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertIn("E_MANIFEST_UNKNOWN_FIELD", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})

    def test_unknown_artifact_schema_is_rejected(self):
        self.init()
        self.export("req-schema-art-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        _module_entry(manifest, "LLR")["artifacts"][0]["schema"] = "doors-csv-v999"
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertIn("E_UNKNOWN_SCHEMA", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})

    def test_missing_module_and_missing_artifact_file_are_rejected(self):
        self.init()
        self.export("req-missing-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        manifest["modules"] = [m for m in manifest["modules"] if m["role"] != "HLR"]
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertIn("E_MISSING_MODULE", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})
        req = self.state()["requests"]["req-missing-0001"]
        self.assertEqual(req["status"], "rejected")
        self.assertEqual(req["error"]["code"], "E_MISSING_MODULE")
        # A manifest that declares everything but one file never reached disk.
        self.export("req-missing-0002", do_sync=False)
        bundle = self.single_bundle()
        os.unlink(bundle / "artifacts" / "HLR.doors.csv")
        out = sync_once(self.root, now=SYNC_T)
        self.assertIn("E_ARTIFACT_MISSING", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})

    def test_extra_unlisted_file_in_bundle_is_rejected(self):
        self.init()
        self.export("req-extra-0001", do_sync=False)
        bundle = self.single_bundle()
        (bundle / "artifacts" / "extra.bin").write_bytes(b"not declared")
        (bundle / "README.txt").write_text("unlisted", encoding="utf-8")
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertIn("E_UNEXPECTED_ENTRY", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})

    def test_script_hash_mismatch_or_missing_script_entry_is_rejected(self):
        self.init()
        self.export("req-script-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        manifest["scripts"][0]["sha256"] = "0" * 64
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertIn("E_SCRIPT_HASH_MISMATCH", out["rejected"][0]["codes"])
        self.export("req-script-0002", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        manifest["scripts"] = [x for x in manifest["scripts"] if x["role"] != "LLR"]
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertIn("E_SCRIPT_HASH_MISSING", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})


class CsvSemanticRejectionTests(SyncTestCase):
    def test_bad_csv_semantics_is_rejected_even_when_manifest_hash_is_updated(self):
        self.init()
        self.export("req-csv-0001", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        target = _artifact_path(bundle, "LLR", manifest)
        data = target.read_bytes().replace(b"LLR-001", b"LLR-002", 1)
        target.write_bytes(data)
        art = _module_entry(manifest, "LLR")["artifacts"][0]
        art["bytes"] = len(data)
        art["sha256"] = sha256_hex(data)
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        codes = out["rejected"][0]["codes"]
        self.assertIn("E_CSV_E_DUPLICATE_ID", codes)
        self.assertEqual(self.state()["snapshots"], {})
        self.assertEqual(self.state()["requests"]["req-csv-0001"]["status"], "rejected")

    def test_row_count_and_baseline_version_mismatch_are_rejected(self):
        self.init()
        self.export("req-csv-0002", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        # Corrupt the CSV's Module Version cell while keeping the file valid UTF-8/quoted CSV.
        target = _artifact_path(bundle, "HLR", manifest)
        data = target.read_bytes().replace(b'"1.2"', b'"1.9"')
        target.write_bytes(data)
        art = _module_entry(manifest, "HLR")["artifacts"][0]
        art["bytes"] = len(data)
        art["sha256"] = sha256_hex(data)
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertIn("E_ROW_VERSION_MISMATCH", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})
        # Row count metadata mismatch is also detected.
        self.export("req-csv-0003", do_sync=False)
        bundle = self.single_bundle()
        manifest = self.manifest(bundle)
        _module_entry(manifest, "TOP")["artifacts"][0]["data_rows"] += 1
        self.write_manifest(bundle, manifest)
        out = sync_once(self.root, now=SYNC_T)
        self.assertIn("E_ROW_COUNT_MISMATCH", out["rejected"][0]["codes"])
        self.assertEqual(self.state()["snapshots"], {})

    def test_duplicate_ids_missing_bom_and_bare_lf_fail_validator(self):
        # Use a tiny independent valid artifact built with the strict writer.
        header = ",".join(REQ_HEADER).encode("ascii")
        row = '"R-1","T","X","/M","1.0","1","OID-1","Approved","1"'.encode("ascii")
        good = b"\xef\xbb\xbf" + header + b"\r\n" + row + b"\r\n"
        self.assertTrue(validate_requirements_bytes(good).valid)
        cases = {
            "missing BOM": good[3:],
            "bad UTF-8": good + b"\xff",
            "bare LF": good.replace(b"\r\n", b"\n"),
            "no final CRLF": good[:-2],
            "wrong header": good.replace(b"ID,Title", b"ID,Name ", 1),
            "NUL": good + b"\x00",
        }
        for name, bad in cases.items():
            with self.subTest(name=name):
                report = validate_requirements_bytes(bad)
                self.assertFalse(report.valid)
                self.assertTrue(report.errors)
        empty = b"\xef\xbb\xbf" + header + b"\r\n"
        self.assertFalse(validate_requirements_bytes(empty).valid)
        self.assertIn("E_EMPTY", validate_requirements_bytes(empty).errors[0])

    def test_link_schema_accepts_optional_linktype_and_zero_links_with_warning(self):
        header = "LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,LinkType,Status"
        row = '"L-1","A-1","B-1","refines","/A","/B","/L","traceability","Approved"'
        data = b"\xef\xbb\xbf" + (header + "\r\n" + row + "\r\n").encode()
        r = validate_csv_bytes("doors-trace-links-v1", data)
        self.assertTrue(r.valid)
        self.assertEqual(r.rows[0][7], "traceability")
        # LinkType omitted: 8-column alias still normalizes to 9 columns.
        header8 = "LinkID,SourceID,TargetID,Relation,SourceModule,TargetModule,LinkModule,Status"
        row8 = '"L-1","A-1","B-1","refines","/A","/B","/L","Approved"'
        d8 = b"\xef\xbb\xbf" + (header8 + "\r\n" + row8 + "\r\n").encode()
        r8 = validate_links_bytes(d8, "doors-trace-links-v1")
        self.assertTrue(r8.valid, r8.errors)
        self.assertEqual(r8.rows[0][7], "")
        self.assertEqual(len(r8.rows[0]), 9)
        # Zero links is valid but warns; duplicate LinkID is invalid.
        z = validate_links_bytes(b"\xef\xbb\xbf" + (header + "\r\n").encode(), "doors-trace-links-v1")
        self.assertTrue(z.valid)
        self.assertTrue(any("W_EMPTY_LINKS" in w for w in z.warnings))
        dup = b"\xef\xbb\xbf" + (header + "\r\n" + row + "\r\n" + row + "\r\n").encode()
        rd = validate_links_bytes(dup, "doors-trace-links-v1")
        self.assertFalse(rd.valid)
        self.assertTrue(any("E_DUPLICATE_LINK_ID" in e for e in rd.errors))


class PathAndSymlinkTests(SyncTestCase):
    def test_path_traversal_variants_are_rejected_and_nothing_is_written_outside(self):
        self.init()
        cases = [
            ("parent path", {"path": "../outside.doors.csv"}),
            ("dotdot in artifacts", {"path": "artifacts/../TOUCH.doors.csv"}),
            ("absolute path", {"path": "/tmp/abs.doors.csv"}),
            ("nested path", {"path": "artifacts/sub/TOP.doors.csv"}),
            ("backslash", {"path": "artifacts\\..\\TOP.doors.csv"}),
            ("unsafe filename", {"filename": "../TOP.doors.csv", "path": "artifacts/../TOP.doors.csv"}),
        ]
        sentinel = self.tmp / "outside.doors.csv"
        sentinel.write_bytes(b"DO NOT TOUCH")
        for index, (name, patch) in enumerate(cases):
            with self.subTest(name=name):
                req_id = f"req-path-{index:04d}"
                self.export(req_id, do_sync=False)
                bundle = self.single_bundle()
                manifest = self.manifest(bundle)
                manifest["modules"][0]["artifacts"][0].update(patch)
                self.write_manifest(bundle, manifest)
                out = sync_once(self.root, now=SYNC_T)
                self.assertEqual(out["verified"], [])
                self.assertEqual(len(out["rejected"]), 1)
                self.assertIn("E_UNSAFE_PATH", out["rejected"][0]["codes"])
                self.assertEqual(self.state()["snapshots"], {})
                self.assertEqual(self.state()["requests"][req_id]["status"], "rejected")
                self.assertEqual(sentinel.read_bytes(), b"DO NOT TOUCH")
        self.assertEqual([p.name for p in Exchange(self.root).snapshots.iterdir()], [])
        self.assertFalse((self.tmp / "TOUCH.doors.csv").exists())

    def test_symlink_artifact_or_manifest_is_quarantined_without_following(self):
        self.init()
        outside = self.tmp / "outside-secret.txt"
        outside.write_text("synthetic outside secret", encoding="utf-8")
        # Artifact replaced by symlink to a perfectly valid external CSV.
        self.export("req-link-0001", do_sync=False)
        bundle = self.single_bundle()
        target = bundle / "artifacts" / "TOP.doors.csv"
        os.unlink(target)
        os.symlink(self.source / "baseline-1.2" / "TOP.doors.csv", target)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertIn("E_SYMLINK", out["rejected"][0]["codes"])
        qdir = Exchange(self.root).quarantine / out["rejected"][0]["quarantine_id"]
        self.assertTrue(os.path.islink(qdir / "bundle" / "artifacts" / "TOP.doors.csv"))
        self.assertTrue((qdir / "rejection.json").exists())
        self.assertEqual(outside.read_text(encoding="utf-8"), "synthetic outside secret")
        # manifest.json replaced by a symlink.
        self.export("req-link-0002", do_sync=False)
        bundle = self.single_bundle()
        external_manifest = self.tmp / "external-manifest.json"
        shutil.copyfile(bundle / "manifest.json", external_manifest)
        os.unlink(bundle / "manifest.json")
        os.symlink(external_manifest, bundle / "manifest.json")
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertEqual(out["rejected"][0]["codes"], ["E_SYMLINK"])
        self.assertEqual(self.state()["snapshots"], {})
        self.assertEqual(external_manifest.read_bytes(), pretty_json_bytes(strict_json_loads(external_manifest.read_bytes())))

    def test_top_level_inbox_symlink_is_quarantined_as_link_itself(self):
        self.init()
        outside = self.tmp / "outside-secret.txt"
        outside.write_text("do not read through me", encoding="utf-8")
        link = Exchange(self.root).inbox / "snap-evil-link"
        os.symlink(outside, link)
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual(out["verified"], [])
        self.assertEqual(out["rejected"][0]["codes"], ["E_SYMLINK"])
        self.assertFalse(os.path.lexists(link))
        qdir = Exchange(self.root).quarantine / out["rejected"][0]["quarantine_id"]
        self.assertTrue(os.path.islink(qdir / "bundle"))
        self.assertEqual(outside.read_text(encoding="utf-8"), "do not read through me")
        self.assertEqual(self.state()["snapshots"], {})
        self.assertEqual(self.state()["active_snapshot_id"], None)

    def test_partial_hidden_and_incomplete_entries_are_ignored(self):
        self.init()
        self.export("req-partial-0001", do_sync=False)
        inbox = Exchange(self.root).inbox
        ready = self.single_bundle()
        self.assertEqual(ready.name, "snap-partial-0001")
        not_ready = inbox / "in-progress.partial"
        not_ready.mkdir()
        (not_ready / "artifacts").mkdir()
        (not_ready / "artifacts" / "TOP.doors.csv").write_bytes(b"partial bytes")
        (inbox / "manifest.partial").write_bytes(b"{not json")
        hidden = inbox / ".incoming-hidden"
        hidden.mkdir()
        (hidden / "secret").write_bytes(b"hidden")
        visible_no_manifest = inbox / "still-uploading"
        visible_no_manifest.mkdir()
        (visible_no_manifest / "TOP.doors.csv").write_bytes(b"in progress")
        out = sync_once(self.root, now=SYNC_T)
        self.assertEqual([x["snapshot_id"] for x in out["verified"]], ["snap-partial-0001"])
        self.assertEqual(out["rejected"], [])
        self.assertGreaterEqual(out["ignored_partial"], 3)  # .staging, in-progress.partial, manifest.partial
        self.assertEqual(out["ignored_incomplete"], 1)
        self.assertTrue(not_ready.exists() and hidden.exists() and visible_no_manifest.exists())
        self.assertFalse(ready.exists())
        self.assertEqual(self.state()["rejections"], [])
        status = self.status(plus(SYNC_T, 1))
        self.assertEqual([s["snapshot_id"] for s in status["staged"]], ["snap-partial-0001"])


if __name__ == "__main__":
    unittest.main()
