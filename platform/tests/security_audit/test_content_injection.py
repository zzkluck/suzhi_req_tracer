"""Content-injection probes: HTML escaping, spreadsheet formulas, regex metacharacters, headers."""

from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.fakes import requirement_payload


try:
    from ._support import REPO_ROOT, AuditCase
except ImportError:  # direct execution
    from _support import REPO_ROOT, AuditCase  # type: ignore[no-redef]

CONSOLE_APP = REPO_ROOT / "platform" / "console" / "app.js"
STUDIO_SRC = REPO_ROOT / "studio" / "src"


def run_node_ts(body: str, script: str) -> str:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("node executable is required for this TypeScript probe")
    import tempfile

    # The extracted helpers use only simple parameter/return annotations; strip
    # those so the probe also runs on older Node versions without type stripping.
    plain_js = re.sub(r"(?<=value): [A-Za-z0-9_ |]+", "", body)
    plain_js = re.sub(r"\): [A-Za-z0-9_ |]+\s*\{", ") {", plain_js)
    with tempfile.TemporaryDirectory(prefix="tw-audit-node-") as tmp:
        path = Path(tmp) / "probe.js"
        path.write_text(plain_js + "\n" + script + "\n", encoding="utf-8")
        proc = subprocess.run([node, str(path)], capture_output=True, text=True, timeout=20)
        if proc.returncode != 0:
            raise AssertionError(f"node probe failed rc={proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}")
        return proc.stdout


def extract_function(source: str, name: str) -> str:
    match = re.search(rf"function {re.escape(name)}\([^)]*\)(?:: [^{{]+)? \{{", source)
    if not match:
        raise AssertionError(f"could not locate function {name}")
    start = match.start()
    depth = 0
    for index in range(match.end() - 1, len(source)):
        ch = source[index]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start : index + 1]
    raise AssertionError(f"unterminated function {name}")


class ContentInjectionTests(AuditCase):
    def test_console_and_studio_sources_have_no_dangerous_raw_html_sinks(self) -> None:
        app = CONSOLE_APP.read_text(encoding="utf-8")
        for forbidden in ("dangerouslySetInnerHTML", "document.write(", "eval(", "new Function(", "javascript:"):
            self.assertNotIn(forbidden, app, forbidden)
        # Console uses innerHTML as an explicit template sink; dynamic API fields
        # must go through esc().  Check the escaper and the high-risk sink lines.
        self.assertIn("function esc(value)", app)
        for fragment in ("'&amp;'", "'&lt;'", "'&gt;'", "'&quot;'", "'&#39;'"):
            self.assertIn(fragment, app, fragment)
        for marker in (
            "esc(e.message)",
            "esc(e.details)",
            "esc(p.name)",
            "esc(snap.label",
            "esc(s.error",
            "esc(item.title",
            "esc(t.changedArtifactId",
            "esc(file.name)",
            "esc(message)",
        ):
            self.assertIn(marker, app, marker)
        # Studio is React/TSX and never injects raw HTML.  Requirement IDs must be
        # regex-escaped before being joined into the clickable-token pattern.
        for path in sorted(STUDIO_SRC.rglob("*.ts")) + sorted(STUDIO_SRC.rglob("*.tsx")):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("dangerouslySetInnerHTML", "innerHTML", "document.write(", "eval(", "new Function("):
                self.assertNotIn(forbidden, text, f"{path.relative_to(STUDIO_SRC)} contains {forbidden}")
        code_viewer = (STUDIO_SRC / "components" / "CodeViewer.tsx").read_text(encoding="utf-8")
        self.assertIn("value.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&')", code_viewer)
        self.assertIn(".map(escape)", code_viewer)

    def test_escaped_console_escaper_neutralises_html_and_quotes(self) -> None:
        app = CONSOLE_APP.read_text(encoding="utf-8")
        body = extract_function(app, "esc")
        payloads = [
            '<img src=x onerror=alert(1)>',
            '<script>alert("x")</script>',
            "'\"&<>",
            "普通项目名",
        ]
        out = run_node_ts(
            body,
            "const inputs=" + json.dumps(payloads, ensure_ascii=False) + ";\n"
            "console.log(JSON.stringify(inputs.map((x) => esc(x))));",
        )
        escaped = json.loads(out.strip())
        for original, result in zip(payloads, escaped):
            self.assertNotIn("<", result)
            self.assertNotIn(">", result)
            self.assertNotIn('"', result)
            self.assertNotIn("'", result)
            if original == "'\"&<>":
                self.assertEqual(result, "&#39;&quot;&amp;&lt;&gt;")
        self.assertEqual(escaped[-1], "普通项目名")

    def test_requirement_ids_with_regex_metacharacters_do_not_break_token_highlighter(self) -> None:
        code_viewer = (STUDIO_SRC / "components" / "CodeViewer.tsx").read_text(encoding="utf-8")
        # Extract the actual escaping arrow function and verify its JS runtime output
        # contains backslash escapes for every regex metacharacter in a hostile ID.
        match = re.search(r"const escape = \(value: string\) => ([^;]+);", code_viewer)
        self.assertIsNotNone(match, "escape helper missing")
        assert match is not None
        body = "const escape = (value: string) => " + match.group(1) + ";"
        ids = ["(a+)+$", "A|B.*", "X[Y]", "normal-ID_1"]
        out = run_node_ts(
            body,
            "const ids=" + json.dumps(ids) + ";\n"
            "const p = new RegExp('(@[A-Za-z]+(?:\\\\[[^\\\\]]*\\\\])?' + (ids.length ? '|' + ids.map(escape).join('|') : '') + ')', 'g');\n"
            "console.log(JSON.stringify({pattern:p.source, matchX: p.exec('@satisfies (a+)+$')?.[0] || null}));",
        )
        result = json.loads(out.strip())
        # The hostile ID must be matched as a literal and must not become an unbounded nested quantifier.
        self.assertEqual(result["matchX"], "@satisfies")
        self.assertIn("\\(a\\+\\)\\+\\$", result["pattern"])
        self.assertNotIn("(a+)+", result["pattern"])

    def test_csv_formula_injection_in_trace_matrix_export_is_neutralised(self) -> None:
        """Studio's flagship CSV export must not emit spreadsheet-executable cells."""

        model_ts = STUDIO_SRC / "data" / "model.ts"
        source = model_ts.read_text(encoding="utf-8")
        # The export path must keep routing every cell through csvCell().
        self.assertRegex(source, r"rows\.map\(\(row\) => row\.map\(csvCell\)\.join\(','\)\)")
        self.assertIn("buildTraceMatrixCsv", source)
        body = extract_function(source, "csvCell")
        payloads = [
            '=HYPERLINK("http://attacker.example","click me")',
            "+1+1",
            "-2+3",
            "@SUM(1,1)",
            "\t=cmd|' /C calc'!A0",
            "\r=cmd|' /C calc'!A0",
            "\n=cmd|' /C calc'!A0",
            "normal title",
            'quote " and, comma',
        ]
        out = run_node_ts(
            body,
            "const inputs=" + json.dumps(payloads, ensure_ascii=False) + ";\n"
            "console.log(JSON.stringify(inputs.map((x) => csvCell(x))));",
        )
        cells = json.loads(out.strip())
        for payload, raw_cell in zip(payloads, cells):
            parsed = list(csv.reader(io.StringIO(raw_cell)))
            self.assertEqual(len(parsed), 1, (payload, raw_cell))
            cell = parsed[0][0] if parsed[0] else ""
            self.assertFalse(
                cell[:1] in ("=", "+", "-", "@", "\t", "\r", "\n"),
                f"formula-leading cell survived for {payload!r}: {raw_cell!r} -> {cell!r}",
            )
        # Ordinary values and RFC4180 quoting are unchanged.
        self.assertEqual(list(csv.reader(io.StringIO(cells[-2])))[0][0], "normal title")
        self.assertEqual(list(csv.reader(io.StringIO(cells[-1])))[0][0], 'quote " and, comma')
        # The download filename is built from the user-controlled baseline; path
        # separators / markup / controls must be sanitised before anchor.download.
        fn_body = extract_function(source, "csvFilenamePart")
        unsafe = '基线/../a:b*c?d"e<f>g|h\\i\x00j\x1fk'
        out = run_node_ts(
            fn_body,
            "console.log(JSON.stringify(csvFilenamePart(" + json.dumps(unsafe) + ")));",
        )
        safe_name = json.loads(out.strip())
        for ch in "/\\:*?\"<>|\x00\x1f":
            self.assertNotIn(ch, safe_name)
        self.assertLessEqual(len(safe_name), 80)
        self.assertTrue(safe_name)
        out = run_node_ts(
            fn_body,
            "console.log(JSON.stringify([csvFilenamePart('ADM-SYNTHETIC-1.0'), csvFilenamePart(''), csvFilenamePart('中文基线 A')]));",
        )
        restored = json.loads(out.strip())
        self.assertEqual(restored[0], "ADM-SYNTHETIC-1.0")
        self.assertEqual(restored[1], "baseline")
        self.assertEqual(restored[2], "中文基线 A")

    def test_malicious_project_and_snapshot_strings_round_trip_as_json_not_html(self) -> None:
        """@verifies TW-LLR-114"""

        self.start()
        xss_name = '<img src=x onerror="alert(1)"> & <script>alert(2)</script>'
        xss_desc = '<svg onload=alert(3)> "quoted" \'single\''
        status, _headers, data, raw = self.json_request(
            "POST", "/api/projects", {"name": xss_name, "description": xss_desc}
        )
        self.assertEqual(status, 201, raw[:300])
        pid = data["project"]["id"]
        self.assertEqual(data["project"]["name"], xss_name)
        self.assertEqual(data["project"]["description"], xss_desc)
        # API responses are JSON with nosniff, never an HTML document.
        status, headers, _raw = self.request("GET", f"/api/projects/{pid}")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("content-type", ""))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertNotIn("text/html", headers.get("content-type", ""))
        # Ingest a snapshot with active markup in label/baseline and verify it is
        # preserved as data (the console must escape it at render time).
        body = requirement_payload(label='<img src=x onerror=alert(4)>', baseline='=HYPERLINK("u")')
        status, _headers, snap_data, raw = self.json_request(
            "POST", f"/api/projects/{pid}/requirement-snapshots", body
        )
        self.assertEqual(status, 201, raw[:300])
        self.assertEqual(snap_data["requirementSnapshot"]["label"], '<img src=x onerror=alert(4)>')
        self.assertEqual(snap_data["requirementSnapshot"]["baseline"], '=HYPERLINK("u")')
        detail = self.detail(pid)
        decoded = json.dumps(detail, ensure_ascii=False)
        self.assertIn("onerror", decoded)
        # Requirements title/content are also free text and must survive as data.
        title_payload = '<script>fetch("//evil")</script>'
        body = requirement_payload(label="xss-title")
        body["files"]["low"]["content"] = (
            "id,title,text\nFAKE-LLR-001," + title_payload + ",<img src=x onerror=alert(5)>\n"
        )
        status, headers2, _snap2, raw = self.json_request(
            "POST", f"/api/projects/{pid}/requirement-snapshots", body
        )
        self.assertEqual(status, 201, raw[:300])
        self.assertNotIn("text/html", headers2.get("content-type", ""))

    def test_model_json_download_headers_cannot_be_header_injected(self) -> None:
        """@verifies TW-LLR-114"""

        self.start()
        ctx = self.prepare_active("下载头")
        pid, eid = ctx["pid"], ctx["evidenceRevisionId"]
        status, headers, raw = self.request("GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?download=1")
        self.assertEqual(status, 200)
        cd = headers.get("content-disposition", "")
        self.assertEqual(cd, f'attachment; filename="traceweave-{eid}-extended.json"')
        self.assertRegex(cd, r'^[A-Za-z0-9 ;=._"-]+$')
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertIn("application/json", headers.get("content-type", ""))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        # The JSON body is real data and does not start an HTML document.
        self.assertEqual(json.loads(raw.decode("utf-8"))["schemaVersion"], "traceweave/v1")
        # Query cannot alter the fixed kind/filename mapping.
        status, headers, raw = self.request(
            "GET", f"/api/projects/{pid}/evidence-revisions/{eid}/model?download=1&filename=../../evil%0d%0aX:1"
        )
        self.assertEqual(status, 200)
        self.assertNotIn("x", headers.get("x", ""))
        self.assertEqual(headers.get("content-disposition"), f'attachment; filename="traceweave-{eid}-extended.json"')


if __name__ == "__main__":
    unittest.main()
