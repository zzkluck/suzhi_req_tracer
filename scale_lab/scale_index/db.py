"""SQLite/FTS5 derived index for TraceWeave hierarchy snapshots.

Design rules
------------
* The canonical extended JSON stays the source of truth.  This database is a
  rebuildable derived artifact and records the source SHA-256 in ``meta``.
* No third-party modules.  ``sqlite3`` + FTS5 trigram is used when available;
  without FTS5 the same schema works with indexed prefix/ID lookups and LIKE
  substring scans (``tokenizer=like-fallback``).
* Read queries never materialise transitive closures for every node.  Direct
  adjacency is paginated in SQL; counts use a lazy in-memory BFS over the 14k
  edges; path totals use dynamic programming and only ``limit`` sample paths
  are ever enumerated.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Literal

INDEX_SCHEMA_VERSION = "scale_index/v1"
TOKENIZER = "trigram"
LEVELS = ("TOP", "HLR", "LLR")
_LEVEL_ORDER_SQL = "CASE r.level WHEN 'TOP' THEN 1 WHEN 'HLR' THEN 2 ELSE 3 END"


class IndexError_(Exception):
    """Domain error mapped to a 4xx response by the local API."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: str | os.PathLike[str]) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _detect_fts(conn: sqlite3.Connection) -> str:
    """Return 'trigram' when FTS5 with trigram tokenizer is usable, else 'like-fallback'."""
    try:
        conn.execute("CREATE VIRTUAL TABLE temp._fts_probe USING fts5(x, tokenize='trigram')")
        conn.execute("DROP TABLE temp._fts_probe")
        return "trigram"
    except sqlite3.Error:
        return "like-fallback"


def _gap_labels(mask: int) -> list[str]:
    out: list[str] = []
    if mask & 1:
        out.append("无上游溯源链接")
    if mask & 2:
        out.append("无下游分解链接")
    if mask & 4:
        out.append("无代码锚点")
    return out


def _status_word(mask: int) -> str:
    return "complete" if mask == 0 else "gap"


class IndexBuilder:
    """Build a read-only SQLite index atomically from a TraceModel extended JSON."""

    def __init__(self, source: str | os.PathLike[str], out: str | os.PathLike[str], *, force_tokenizer: str = "auto"):
        self.source = Path(source).resolve()
        self.out = Path(out).resolve()
        self.force_tokenizer = force_tokenizer

    def build(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        raw = self.source.read_bytes()
        source_sha = hashlib.sha256(raw).hexdigest()
        src_mtime = datetime.fromtimestamp(self.source.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        data = json.loads(raw)
        h = data.get("hierarchy") if isinstance(data, dict) else None
        if not isinstance(h, dict) or not isinstance(h.get("requirements"), list):
            raise IndexError_("source is not a TraceWeave extended model with hierarchy.requirements")
        reqs: list[dict[str, Any]] = h["requirements"]
        links: list[dict[str, Any]] = h.get("links") or []
        trace_gaps: list[dict[str, Any]] = h.get("traceGaps") or []
        code_locations: list[dict[str, Any]] = data.get("codeLocations") or h.get("codeLocations") or []
        if not reqs:
            raise IndexError_("hierarchy.requirements is empty")

        self.out.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{self.out.name}.", suffix=".building", dir=str(self.out.parent))
        os.close(fd)
        os.unlink(tmp_name)
        tmp = Path(tmp_name)
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(str(tmp))
            conn.execute("PRAGMA journal_mode=OFF")
            conn.execute("PRAGMA synchronous=OFF")
            conn.execute("PRAGMA temp_store=MEMORY")
            conn.execute("PRAGMA page_size=4096")
            conn.executescript(
                """
                CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE requirements(
                    rowid INTEGER PRIMARY KEY,
                    id TEXT NOT NULL UNIQUE,
                    level TEXT NOT NULL,
                    ord INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    text TEXT NOT NULL,
                    gap_mask INTEGER NOT NULL DEFAULT 0,
                    up_count INTEGER NOT NULL DEFAULT 0,
                    down_count INTEGER NOT NULL DEFAULT 0,
                    code_count INTEGER NOT NULL DEFAULT 0,
                    source_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE links(
                    seq INTEGER PRIMARY KEY,
                    upstream_id TEXT NOT NULL,
                    downstream_id TEXT NOT NULL,
                    relation TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE code_locations(
                    rowid INTEGER PRIMARY KEY,
                    uid TEXT NOT NULL UNIQUE,
                    requirement_id TEXT NOT NULL,
                    file TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    signature TEXT NOT NULL DEFAULT '',
                    anchor_line INTEGER NOT NULL DEFAULT 0,
                    tag_line INTEGER NOT NULL DEFAULT 0,
                    end_line INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'linked'
                );
                """
            )
            # ---- requirements -------------------------------------------------
            ids = {r["id"] for r in reqs}
            gap_by_req: dict[str, int] = {}
            for g in trace_gaps:
                rid = g.get("requirementId")
                missing = g.get("missing")
                bit = 1 if missing == "upstream" else 2 if missing == "downstream" else 0
                if rid in ids and bit:
                    gap_by_req[rid] = gap_by_req.get(rid, 0) | bit
            up_neighbors: dict[str, set[str]] = defaultdict(set)
            down_neighbors: dict[str, set[str]] = defaultdict(set)
            clean_links: list[tuple[int, str, str, str]] = []
            for seq, e in enumerate(links, 1):
                u, d = e.get("upstreamId"), e.get("downstreamId")
                if u not in ids or d not in ids or u == d:
                    continue
                up_neighbors[d].add(u)
                down_neighbors[u].add(d)
                clean_links.append((seq, u, d, str(e.get("relation") or "")))
            code_count: dict[str, int] = defaultdict(int)
            clean_code: list[tuple[Any, ...]] = []
            for i, loc in enumerate(code_locations, 1):
                rid = loc.get("requirementId", "")
                status = loc.get("status", "")
                if status == "linked":
                    code_count[rid] += 1
                clean_code.append(
                    (
                        i,
                        str(loc.get("uid") or f"loc-auto-{i:06d}"),
                        str(rid),
                        str(loc.get("file") or ""),
                        str(loc.get("symbol") or ""),
                        str(loc.get("signature") or ""),
                        int(loc.get("anchorLine") or 0),
                        int(loc.get("tagLine") or 0),
                        int(loc.get("endLine") or 0),
                        str(status),
                    )
                )
            req_rows = []
            top = high = low = 0
            for i, r in enumerate(reqs, 1):
                rid, level = r["id"], r["level"]
                if level == "TOP":
                    top += 1
                elif level == "HLR":
                    high += 1
                elif level == "LLR":
                    low += 1
                mask = gap_by_req.get(rid, 0)
                if level == "LLR" and code_count.get(rid, 0) == 0:
                    mask |= 4
                req_rows.append(
                    (
                        i, rid, level, i, str(r.get("title") or ""), str(r.get("text") or ""),
                        mask, len(up_neighbors.get(rid, ())), len(down_neighbors.get(rid, ())),
                        code_count.get(rid, 0), json.dumps(r.get("source") or {}, ensure_ascii=False, separators=(",", ":")),
                    )
                )
            conn.executemany(
                "INSERT INTO requirements(rowid,id,level,ord,title,text,gap_mask,up_count,down_count,code_count,source_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                req_rows,
            )
            conn.executemany("INSERT INTO links(seq,upstream_id,downstream_id,relation) VALUES(?,?,?,?)", clean_links)
            conn.executemany(
                "INSERT INTO code_locations(rowid,uid,requirement_id,file,symbol,signature,anchor_line,tag_line,end_line,status) VALUES(?,?,?,?,?,?,?,?,?,?)",
                clean_code,
            )
            # ---- secondary indexes -------------------------------------------
            conn.executescript(
                """
                CREATE INDEX idx_req_level_ord ON requirements(level, ord);
                CREATE INDEX idx_req_gap ON requirements(gap_mask);
                CREATE INDEX idx_links_up ON links(upstream_id);
                CREATE INDEX idx_links_down ON links(downstream_id);
                CREATE INDEX idx_code_req ON code_locations(requirement_id);
                CREATE INDEX idx_code_file ON code_locations(file);
                CREATE INDEX idx_code_symbol ON code_locations(symbol);
                """
            )
            # ---- full-text index ---------------------------------------------
            mode = "like-fallback"
            if self.force_tokenizer == "auto":
                mode = _detect_fts(conn)
            elif self.force_tokenizer == "trigram":
                try:
                    conn.execute("CREATE VIRTUAL TABLE temp._fts_probe USING fts5(x, tokenize='trigram')")
                    conn.execute("DROP TABLE temp._fts_probe")
                    mode = "trigram"
                except sqlite3.Error as exc:
                    raise IndexError_("this sqlite3 build lacks FTS5 trigram tokenizer") from exc
            elif self.force_tokenizer != "like":
                raise IndexError_("force_tokenizer must be auto|trigram|like")
            if mode == "trigram":
                conn.execute(
                    "CREATE VIRTUAL TABLE req_fts USING fts5(id, title, text, content='requirements', content_rowid='rowid', tokenize='trigram')"
                )
                conn.execute("INSERT INTO req_fts(rowid,id,title,text) SELECT rowid,id,title,text FROM requirements")
                try:
                    conn.execute("INSERT INTO req_fts(req_fts) VALUES('optimize')")
                except sqlite3.Error:
                    pass
            counts = {
                "requirements": len(req_rows), "TOP": top, "HLR": high, "LLR": low,
                "links": len(clean_links), "codeLocations": len(clean_code),
                "linkedCodeLocations": sum(1 for c in clean_code if c[9] == "linked"),
                "gapRequirements": sum(1 for r in req_rows if r[6] != 0),
                "completeRequirements": sum(1 for r in req_rows if r[6] == 0),
            }
            profile = ""
            if isinstance(h.get("fixture"), dict):
                profile = str(h["fixture"].get("profile") or "")
            meta = {
                "schema_version": INDEX_SCHEMA_VERSION,
                "source_sha256": source_sha,
                "source_bytes": str(len(raw)),
                "source_path": str(self.source),
                "source_mtime_utc": src_mtime,
                "source_profile": profile,
                "built_at_utc": _now_iso(),
                "sqlite_version": sqlite3.sqlite_version,
                "tokenizer": mode,
                "counts_json": json.dumps(counts, ensure_ascii=False, sort_keys=True),
            }
            conn.executemany("INSERT INTO meta(key,value) VALUES(?,?)", list(meta.items()))
            conn.execute(f"PRAGMA user_version={10000 + 1}")
            conn.commit()
            conn.execute("ANALYZE")
            conn.execute("VACUUM")
            conn.commit()
            conn.close()
            conn = None
            os.replace(tmp, self.out)
            os.chmod(self.out, 0o444)
        except Exception:
            if conn is not None:
                try:
                    conn.close()
                except sqlite3.Error:
                    pass
            if tmp.exists():
                tmp.unlink()
            raise
        elapsed = time.perf_counter() - t0
        manifest = {
            "schemaVersion": INDEX_SCHEMA_VERSION,
            "sourcePath": str(self.source),
            "sourceSha256": source_sha,
            "sourceBytes": len(raw),
            "dbPath": str(self.out),
            "dbBytes": self.out.stat().st_size,
            "buildSeconds": round(elapsed, 4),
            "builtAtUtc": meta["built_at_utc"],
            "sqliteVersion": meta["sqlite_version"],
            "tokenizer": meta["tokenizer"],
            "counts": counts,
            "derived": True,
            "note": "派生只读索引，可由同 SHA-256 的 canonical JSON 重建；不是权威数据源。",
        }
        manifest_path = self.out.with_name("index-manifest.json")
        tmp_manifest = manifest_path.with_name(f".{manifest_path.name}.tmp")
        tmp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp_manifest, manifest_path)
        return manifest


def _like_escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class ScaleIndex:
    """Read-only query object over a built ``scale-index.sqlite3``."""

    def __init__(self, db_path: str | os.PathLike[str], *, source_path: str | os.PathLike[str] | None = None):
        self.db_path = Path(db_path).resolve()
        if not self.db_path.is_file():
            raise IndexError_(f"index not found: {self.db_path}")
        uri = f"file:{self.db_path.as_posix()}?mode=ro&immutable=1"
        self.conn = sqlite3.connect(uri, uri=True)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA query_only=ON")
        self.meta = {row["key"]: row["value"] for row in self.conn.execute("SELECT key,value FROM meta")}
        if self.meta.get("schema_version") != INDEX_SCHEMA_VERSION:
            raise IndexError_(f"unsupported index schema: {self.meta.get('schema_version')!r}")
        self.tokenizer = self.meta.get("tokenizer", "like-fallback")
        self.counts: dict[str, Any] = json.loads(self.meta.get("counts_json", "{}"))
        self._levels: list[str] = []
        self._children: dict[str, list[str]] | None = None
        self._parents: dict[str, list[str]] | None = None
        self._level_by_id: dict[str, str] | None = None
        self._ways_up: dict[str, int] = {}
        self._ways_down: dict[str, int] = {}
        if source_path is not None:
            self.verify_source(source_path)

    # -- lifecycle / integrity -------------------------------------------------
    def close(self) -> None:
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def __enter__(self) -> "ScaleIndex":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def verify_source(self, source_path: str | os.PathLike[str]) -> bool:
        """Fail closed when the canonical JSON no longer matches the indexed SHA-256."""
        actual = sha256_file(source_path)
        expected = self.meta.get("source_sha256")
        if actual != expected:
            raise IndexError_(
                f"index is stale: canonical source sha256={actual[:16]}… does not match index meta sha256={str(expected)[:16]}…; rebuild the index"
            )
        return True

    def info(self) -> dict[str, Any]:
        return {
            "schemaVersion": INDEX_SCHEMA_VERSION,
            "derived": True,
            "sourceSha256": self.meta.get("source_sha256"),
            "sourceBytes": int(self.meta.get("source_bytes", "0")),
            "sourceProfile": self.meta.get("source_profile", ""),
            "sourcePath": self.meta.get("source_path", ""),
            "builtAtUtc": self.meta.get("built_at_utc", ""),
            "sqliteVersion": self.meta.get("sqlite_version", sqlite3.sqlite_version),
            "tokenizer": self.tokenizer,
            "dbBytes": self.db_path.stat().st_size,
            "counts": self.counts,
        }

    # -- helpers ---------------------------------------------------------------
    def _adjacency(self) -> None:
        if self._children is not None:
            return
        children: dict[str, list[str]] = defaultdict(list)
        parents: dict[str, list[str]] = defaultdict(list)
        for u, d in self.conn.execute("SELECT upstream_id,downstream_id FROM links ORDER BY seq"):
            children[u].append(d)
            parents[d].append(u)
        self._children = children
        self._parents = parents

    def _level_map(self) -> dict[str, str]:
        if self._level_by_id is None:
            self._level_by_id = {row["id"]: row["level"] for row in self.conn.execute("SELECT id,level FROM requirements")}
        return self._level_by_id

    def _validate_id(self, rid: str) -> bool:
        return self.conn.execute("SELECT 1 FROM requirements WHERE id=?", (rid,)).fetchone() is not None

    @staticmethod
    def _page_args(page: Any, page_size: Any, default_size: int = 50, max_size: int = 200) -> tuple[int, int]:
        try:
            p = int(page)
            s = int(page_size)
        except (TypeError, ValueError) as exc:
            raise IndexError_("page and pageSize must be integers") from exc
        if p < 0:
            raise IndexError_("page must be >= 0")
        if s < 1:
            raise IndexError_("pageSize must be >= 1")
        return p, min(s, max_size)

    @staticmethod
    def _level_list(levels: Any) -> list[str]:
        if levels is None or levels == "" or levels == "all":
            return []
        if isinstance(levels, str):
            raw = [part.strip() for part in levels.split(",") if part.strip()]
        else:
            raw = [str(part).strip() for part in levels]
        out: list[str] = []
        for lv in raw:
            up = lv.upper()
            if up not in LEVELS:
                raise IndexError_(f"unknown level: {lv!r}")
            if up not in out:
                out.append(up)
        return out

    @staticmethod
    def _status_clause(status: Any) -> tuple[str, list[Any]]:
        if status is None or status == "" or status == "all":
            return "", []
        if status == "complete":
            return " AND r.gap_mask=0", []
        if status == "gap":
            return " AND r.gap_mask<>0", []
        if status == "code-gap":
            return " AND (r.gap_mask & 4)<>0", []
        if status == "trace-gap":
            return " AND (r.gap_mask & 3)<>0", []
        raise IndexError_(f"unknown status filter: {status!r} (use all|complete|gap|code-gap|trace-gap)")

    @staticmethod
    def _snippet(text: str, tokens: list[str], width: int = 110) -> str:
        low = text.lower()
        pos = -1
        for token in tokens:
            idx = low.find(token.lower())
            if idx >= 0 and (pos < 0 or idx < pos):
                pos = idx
        if len(text) <= width:
            return text
        if pos < 0:
            return text[: width - 1] + "…"
        start = max(0, pos - max(12, (width - len(tokens[0])) // 3))
        end = min(len(text), start + width)
        if end == len(text):
            start = max(0, end - width)
        out = text[start:end]
        if start > 0:
            out = "…" + out
        if end < len(text):
            out = out + "…"
        return out

    # -- search ----------------------------------------------------------------
    def search(
        self,
        q: str = "",
        *,
        levels: Any = None,
        status: Any = "all",
        page: int = 0,
        page_size: int = 50,
        scope: str = "all",
        sort: str = "relevance",
    ) -> dict[str, Any]:
        """Ranked cross-layer search.

        Ranking for requirement hits: exact ID > ID prefix > exact title > title
        substring > body substring > other token hits.  Code symbol/file hits
        follow requirement hits in ``scope='all'``.  Results are paginated; the
        response carries only the requested page plus a short snippet, never the
        full body of every hit.
        """
        t0 = time.perf_counter_ns()
        q = (q or "").strip()
        if len(q) > 200:
            raise IndexError_("query is too long (max 200 characters)")
        tokens = q.split()[:8]
        if scope not in ("all", "requirements", "code"):
            raise IndexError_("scope must be all|requirements|code")
        if sort not in ("relevance", "id"):
            raise IndexError_("sort must be relevance|id")
        page, page_size = self._page_args(page, page_size)
        lv = self._level_list(levels)
        level_sql = ""
        level_params: list[Any] = []
        if lv:
            level_sql = " AND r.level IN (%s)" % ",".join("?" for _ in lv)
            level_params = lv
        status_sql, status_params = self._status_clause(status)
        where_tokens, token_params = self._token_where(tokens)
        base_where = "1=1" + level_sql + status_sql + where_tokens
        base_params = level_params + status_params + token_params

        want_req = scope in ("all", "requirements")
        want_code = scope in ("all", "code")
        req_total = 0
        code_total = 0
        items: list[dict[str, Any]] = []

        if want_req:
            req_total = int(self.conn.execute(f"SELECT COUNT(*) FROM requirements r WHERE {base_where}", base_params).fetchone()[0])
        if want_code and tokens:
            code_where, code_params = self._code_where(tokens)
            code_total = int(self.conn.execute(f"SELECT COUNT(*) FROM code_locations c WHERE {code_where}", code_params).fetchone()[0])

        offset = page * page_size
        if want_req and offset < req_total:
            order_sql = self._req_order_sql(q, tokens, sort)
            rows = self.conn.execute(
                f"""
                SELECT r.id,r.level,r.title,r.text,r.gap_mask,r.up_count,r.down_count,r.code_count
                FROM requirements r WHERE {base_where}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*base_params, *self._order_params(q, tokens, sort), page_size, offset],
            ).fetchall()
            for row in rows:
                items.append(self._req_item(row, tokens))
        # Code hits fill the remaining slots after all requirement hits.
        if want_code and tokens and code_total:
            code_offset = max(0, offset - req_total) if want_req else offset
            remaining = page_size - len(items)
            if remaining > 0 and code_offset < code_total:
                code_where, code_params = self._code_where(tokens)
                code_order, code_order_params = self._code_order_sql(q)
                rows = self.conn.execute(
                    f"""
                    SELECT c.uid,c.requirement_id,c.file,c.symbol,c.anchor_line,c.tag_line,c.end_line,c.status,
                           r.title AS requirement_title, r.level AS requirement_level
                    FROM code_locations c LEFT JOIN requirements r ON r.id=c.requirement_id
                    WHERE {code_where} ORDER BY {code_order} LIMIT ? OFFSET ?
                    """,
                    [*code_params, *code_order_params, remaining, code_offset],
                ).fetchall()
                for row in rows:
                    items.append({
                        "type": "code", "uid": row["uid"], "file": row["file"], "symbol": row["symbol"],
                        "anchorLine": row["anchor_line"], "tagLine": row["tag_line"], "endLine": row["end_line"],
                        "status": row["status"], "requirementId": row["requirement_id"],
                        "requirementTitle": row["requirement_title"], "requirementLevel": row["requirement_level"],
                    })
        total = req_total + code_total
        took = (time.perf_counter_ns() - t0) / 1e6
        return {
            "query": q, "tokens": tokens, "scope": scope, "levels": lv, "status": status or "all",
            "page": page, "pageSize": page_size, "total": total,
            "requirementTotal": req_total, "codeTotal": code_total,
            "hasMore": offset + len(items) < total,
            "items": items, "tookMs": round(took, 4),
        }

    def _token_where(self, tokens: list[str]) -> tuple[str, list[Any]]:
        if not tokens:
            return "", []
        clauses: list[str] = []
        params: list[Any] = []
        for token in tokens:
            like = "%" + _like_escape(token.lower()) + "%"
            parts = ["lower(r.id) LIKE ? ESCAPE '\\'", "lower(r.title) LIKE ? ESCAPE '\\'", "lower(r.text) LIKE ? ESCAPE '\\'"]
            clauses.append("(" + " OR ".join(parts) + ")")
            params.extend([like, like, like])
        # Trigram FTS is an additional, index-backed fast path.  It is not relied
        # on for correctness: short (<3 char) tokens use only the LIKE branches.
        if self.tokenizer == "trigram":
            rebuilt: list[str] = []
            rebuilt_params: list[Any] = []
            for ci, token in enumerate(tokens):
                if len(token) >= 3:
                    group = clauses[ci]
                    rebuilt.append(group[:-1] + " OR r.rowid IN (SELECT rowid FROM req_fts WHERE req_fts MATCH ?))")
                    rebuilt_params.extend(params[ci * 3: ci * 3 + 3])
                    rebuilt_params.append('"' + token.replace('"', '""') + '"')
                else:
                    rebuilt.append(clauses[ci])
                    rebuilt_params.extend(params[ci * 3: ci * 3 + 3])
            return " AND " + " AND ".join(rebuilt), rebuilt_params
        return " AND " + " AND ".join(clauses), params

    def _code_where(self, tokens: list[str]) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        for token in tokens:
            like = "%" + _like_escape(token.lower()) + "%"
            clauses.append("(lower(c.file) LIKE ? ESCAPE '\\' OR lower(c.symbol) LIKE ? ESCAPE '\\')")
            params.extend([like, like])
        return " AND ".join(clauses), params

    def _req_order_sql(self, q: str, tokens: list[str], sort: str) -> str:
        if sort == "id":
            return "r.id"
        if not tokens:
            return f"{_LEVEL_ORDER_SQL}, r.ord, r.id"
        return f"""{self._relevance_case(q, tokens)},
                   CASE WHEN r.gap_mask=0 THEN 1 ELSE 0 END,
                   {_LEVEL_ORDER_SQL}, r.ord, r.id"""

    def _order_params(self, q: str, tokens: list[str], sort: str) -> list[Any]:
        if sort == "id" or not tokens:
            return []
        whole = "%" + _like_escape(q.lower()) + "%"
        prefix = _like_escape(q.lower()) + "%"
        return [q.lower(), prefix, q.lower(), whole, whole]

    def _code_order_sql(self, q: str) -> tuple[str, list[Any]]:
        """Rank code anchors: exact symbol > exact file > symbol prefix > rest."""
        ql = q.lower()
        escaped = _like_escape(ql)
        order = """(CASE
            WHEN lower(c.symbol)=? THEN 0
            WHEN lower(c.file)=? THEN 1
            WHEN lower(c.symbol) LIKE ? ESCAPE '\\' THEN 2
            WHEN lower(c.file) LIKE ? ESCAPE '\\' THEN 3
            ELSE 4 END), c.file, c.anchor_line, c.uid"""
        return order, [ql, ql, escaped + "%", "%" + escaped + "%"]

    @staticmethod
    def _relevance_case(q: str, tokens: list[str]) -> str:
        return """(CASE
            WHEN lower(r.id)=? THEN 0
            WHEN lower(r.id) LIKE ? ESCAPE '\\' THEN 1
            WHEN lower(r.title)=? THEN 2
            WHEN lower(r.title) LIKE ? ESCAPE '\\' THEN 3
            WHEN lower(r.text) LIKE ? ESCAPE '\\' THEN 4
            ELSE 5 END)"""

    def _req_item(self, row: sqlite3.Row, tokens: list[str]) -> dict[str, Any]:
        mask = int(row["gap_mask"])
        title = row["title"]
        text = row["text"]
        if tokens:
            title_hit = any(t.lower() in title.lower() for t in tokens)
            text_hit = any(t.lower() in text.lower() for t in tokens)
            snippet = self._snippet(text, tokens) if not title_hit or text_hit else text[:96] + ("…" if len(text) > 96 else "")
        else:
            snippet = self._snippet(text, [], 96)
        return {
            "type": "requirement", "id": row["id"], "level": row["level"], "title": title,
            "snippet": snippet, "status": _status_word(mask), "gapMask": mask, "gaps": _gap_labels(mask),
            "upCount": row["up_count"], "downCount": row["down_count"], "codeCount": row["code_count"],
        }

    def facets(self, q: str = "") -> dict[str, Any]:
        """Counts for building filters; respects the current query tokens."""
        q = (q or "").strip()
        tokens = q.split()[:8]
        where_tokens, params = self._token_where(tokens)
        where = "1=1" + where_tokens
        total = 0
        by_level = {"TOP": 0, "HLR": 0, "LLR": 0}
        by_status = {"complete": 0, "gap": 0}
        by_gap = {"none": 0, "trace": 0, "code": 0, "both": 0}
        for row in self.conn.execute(f"SELECT level,gap_mask,COUNT(*) AS n FROM requirements r WHERE {where} GROUP BY level,gap_mask", params):
            n = int(row["n"])
            total += n
            by_level[row["level"]] = by_level.get(row["level"], 0) + n
            m = int(row["gap_mask"])
            by_status["complete" if m == 0 else "gap"] += n
            if m == 0:
                by_gap["none"] += n
            elif (m & 3) and (m & 4):
                by_gap["both"] += n
            elif m & 3:
                by_gap["trace"] += n
            else:
                by_gap["code"] += n
        return {"query": q, "tokens": tokens, "totalRequirements": total, "byLevel": by_level, "byStatus": by_status, "byGap": by_gap}

    # -- detail -----------------------------------------------------------------
    def get_requirement(self, rid: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT id,level,title,text,gap_mask,up_count,down_count,code_count,source_json FROM requirements WHERE id=?",
            (rid,),
        ).fetchone()
        if row is None:
            return None
        mask = int(row["gap_mask"])
        return {
            "id": row["id"], "level": row["level"], "title": row["title"], "text": row["text"],
            "source": json.loads(row["source_json"]),
            "status": _status_word(mask), "gapMask": mask, "gaps": _gap_labels(mask),
            "counts": {"upstream": row["up_count"], "downstream": row["down_count"], "code": row["code_count"]},
        }

    # -- direct adjacency, paginated ---------------------------------------------
    def neighbors(self, rid: str, direction: str, page: int = 0, page_size: int = 25) -> dict[str, Any] | None:
        if not self._validate_id(rid):
            return None
        direction = {"up": "upstream", "parents": "upstream", "ancestors": "upstream", "down": "downstream", "children": "downstream"}.get(direction, direction)
        if direction not in ("upstream", "downstream"):
            raise IndexError_("direction must be upstream or downstream")
        page, page_size = self._page_args(page, page_size, 25, 200)
        if direction == "upstream":
            sub, col, join_col = "upstream_id", "links.downstream_id", None
        else:
            sub, col = "downstream_id", "links.upstream_id"
        # Use a DISTINCT subquery so parallel edges with different relations do
        # not duplicate a neighbour row; totals are distinct-neighbour counts.
        where = "r.id IN (SELECT DISTINCT %s FROM links WHERE %s=?)" % (sub, col)
        total = int(self.conn.execute(f"SELECT COUNT(*) FROM requirements r WHERE {where}", (rid,)).fetchone()[0])
        rows = self.conn.execute(
            f"""SELECT r.id,r.level,r.title,r.gap_mask,r.up_count,r.down_count,r.code_count,r.text
                FROM requirements r WHERE {where}
                ORDER BY {_LEVEL_ORDER_SQL}, r.ord, r.id LIMIT ? OFFSET ?""",
            (rid, page_size, page * page_size),
        ).fetchall()
        items = []
        for row in rows:
            mask = int(row["gap_mask"])
            items.append({
                "type": "requirement", "id": row["id"], "level": row["level"], "title": row["title"],
                "snippet": self._snippet(row["text"], [], 84), "status": _status_word(mask),
                "gapMask": mask, "gaps": _gap_labels(mask), "upCount": row["up_count"],
                "downCount": row["down_count"], "codeCount": row["code_count"],
            })
        return {
            "focusId": rid, "direction": direction, "page": page, "pageSize": page_size,
            "total": total, "hasMore": (page + 1) * page_size < total, "items": items,
        }

    def code_locations(self, rid: str, page: int = 0, page_size: int = 25) -> dict[str, Any] | None:
        if not self._validate_id(rid):
            return None
        page, page_size = self._page_args(page, page_size, 25, 200)
        total = int(self.conn.execute("SELECT COUNT(*) FROM code_locations WHERE requirement_id=? AND status='linked'", (rid,)).fetchone()[0])
        rows = self.conn.execute(
            """SELECT uid,file,symbol,signature,anchor_line,tag_line,end_line FROM code_locations
               WHERE requirement_id=? AND status='linked' ORDER BY anchor_line,uid LIMIT ? OFFSET ?""",
            (rid, page_size, page * page_size),
        ).fetchall()
        return {
            "focusId": rid, "total": total, "page": page, "pageSize": page_size,
            "hasMore": (page + 1) * page_size < total, "items": [dict(r) for r in rows],
        }

    # -- aggregate reachability counts -------------------------------------------
    def reach_counts(self, rid: str, direction: str) -> dict[str, Any] | None:
        if not self._validate_id(rid):
            return None
        if direction in ("up", "upstream", "ancestors"):
            direction = "upstream"
        elif direction in ("down", "downstream", "descendants"):
            direction = "downstream"
        else:
            raise IndexError_("direction must be upstream or downstream")
        self._adjacency()
        adj = self._parents if direction == "upstream" else self._children
        levels = self._level_map()
        seen: set[str] = set()
        stack = list(adj.get(rid, ()))
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(adj.get(cur, ()))
        by_level = {"TOP": 0, "HLR": 0, "LLR": 0}
        for node in seen:
            by_level[levels[node]] = by_level.get(levels[node], 0) + 1
        return {"focusId": rid, "direction": direction, "total": len(seen), "byLevel": by_level}

    # -- bounded path samples + exact DP totals -----------------------------------
    def _prepare_ways(self) -> None:
        if self._ways_up:
            return
        self._adjacency()
        self._level_map()
        memo_up: dict[str, int] = {}
        memo_down: dict[str, int] = {}

        def ways(node: str, adj: dict[str, list[str]], memo: dict[str, int], visiting: set[str]) -> int:
            if node in memo:
                return memo[node]
            if node in visiting:
                raise IndexError_("cycle detected in trace links; path totals are undefined")
            visiting.add(node)
            nbrs = adj.get(node, ())
            total = 1 if not nbrs else sum(ways(nb, adj, memo, visiting) for nb in nbrs)
            visiting.discard(node)
            memo[node] = total
            return total

        for node in self._level_map():
            ways(node, self._parents, memo_up, set())
            ways(node, self._children, memo_down, set())
        self._ways_up = memo_up
        self._ways_down = memo_down

    def paths(self, rid: str, direction: str = "up", limit: int = 10, max_depth: int = 8) -> dict[str, Any] | None:
        """Return exact path totals plus at most ``limit`` concretely enumerated paths.

        ``direction='up'`` enumerates chains from the focus toward roots (TOP);
        ``direction='down'`` enumerates chains from the focus toward leaves.
        Totals are computed by DP in O(V+E); the enumerated sample is capped by
        ``limit`` (<= 50) and an internal expansion budget.  The response says
        whether the sample was truncated.  No API materialises all paths.
        """
        if not self._validate_id(rid):
            return None
        if direction in ("up", "upstream", "ancestors", "to-top"):
            direction = "up"
        elif direction in ("down", "downstream", "descendants", "to-bottom"):
            direction = "down"
        else:
            raise IndexError_("direction must be up or down")
        try:
            limit_i = int(limit)
            max_depth_i = int(max_depth)
        except (TypeError, ValueError) as exc:
            raise IndexError_("limit and maxDepth must be integers") from exc
        if limit_i < 1 or limit_i > 50:
            raise IndexError_("limit must be between 1 and 50")
        if max_depth_i < 1 or max_depth_i > 16:
            raise IndexError_("maxDepth must be between 1 and 16")
        self._prepare_ways()
        adj = self._parents if direction == "up" else self._children
        levels = self._level_map()
        # Bounded DP for the requested max_depth: number of paths that start at
        # node and either reach a leaf or hit the depth cut.  With the default
        # max_depth (>= graph depth) this equals the full ways() value.
        memo: dict[tuple[str, int], int] = {}

        def bounded(node: str, remaining: int) -> int:
            key = (node, remaining)
            if key in memo:
                return memo[key]
            nbrs = adj.get(node, ())
            if not nbrs or remaining == 0:
                memo[key] = 1
            else:
                memo[key] = sum(bounded(nb, remaining - 1) for nb in nbrs)
            return memo[key]

        total = bounded(rid, max_depth_i)
        paths: list[list[str]] = []
        expansions = 0
        budget = 20000
        budget_hit = False
        cut_hit = False
        stack: list[tuple[list[str], str]] = [([rid], rid)]
        while stack and len(paths) < limit_i:
            path, node = stack.pop()
            nbrs = adj.get(node, ())
            remaining = max_depth_i - (len(path) - 1)
            if not nbrs:
                paths.append(path)
            elif remaining == 0:
                cut_hit = True
                paths.append(path)
            else:
                expansions += len(nbrs)
                if expansions > budget:
                    budget_hit = True
                    break
                for nb in reversed(nbrs):
                    stack.append((path + [nb], nb))
        up_total = self._ways_up.get(rid, 0)
        down_total = self._ways_down.get(rid, 0)
        return {
            "focusId": rid, "focusLevel": levels.get(rid), "direction": direction,
            "limit": limit_i, "maxDepth": max_depth_i,
            "total": total, "upTotal": up_total, "downTotal": down_total,
            "throughTotal": up_total * down_total,
            "returned": len(paths), "truncated": total > len(paths),
            "budgetHit": budget_hit, "depthCut": cut_hit,
            "paths": [
                {
                    "ids": p,
                    "endsAtLeaf": not adj.get(p[-1], ()),
                    "endsAtGap": (levels.get(p[-1]) == "HLR") if direction == "down" else False,
                }
                for p in paths
            ],
            "note": "total 是精确计数（DP）；paths 只是至多 limit 条示例，完整路径集合从不物化。",
        }
