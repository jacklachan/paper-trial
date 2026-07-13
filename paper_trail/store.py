"""SQLite decision ledger. One table, plus keyword search with relevance scoring."""
from __future__ import annotations

import os
import re
import sqlite3
import time
from dataclasses import dataclass, field

DB_PATH = os.environ.get("PAPER_TRAIL_DB", os.path.join(os.path.dirname(__file__), "..", "ledger.db"))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    decision TEXT NOT NULL,
    rationale TEXT DEFAULT '',
    alternatives TEXT DEFAULT '',
    deciders TEXT DEFAULT '',          -- comma-separated Slack user IDs
    tags TEXT DEFAULT '',
    channel_id TEXT DEFAULT '',
    channel_name TEXT DEFAULT '',
    message_ts TEXT DEFAULT '',        -- thread anchor for the permalink
    permalink TEXT DEFAULT '',
    logged_by TEXT DEFAULT '',
    created_at REAL NOT NULL,
    superseded_by INTEGER DEFAULT NULL REFERENCES decisions(id)
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    decision TEXT NOT NULL,
    rationale TEXT DEFAULT '',
    alternatives TEXT DEFAULT '',
    source TEXT DEFAULT 'mcp',
    status TEXT DEFAULT 'pending',     -- pending -> posted -> confirmed/rejected
    card_channel TEXT DEFAULT '',
    card_ts TEXT DEFAULT '',
    created_at REAL NOT NULL
);
"""

_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_STOP = {"the", "and", "for", "with", "was", "why", "did", "our", "are", "this",
         "that", "what", "when", "who", "how", "chose", "choose", "decided",
         "decision", "use", "using", "went"}


@dataclass
class Decision:
    id: int
    title: str
    decision: str
    rationale: str
    alternatives: str
    deciders: str
    tags: str
    channel_id: str
    channel_name: str
    message_ts: str
    permalink: str
    logged_by: str
    created_at: float
    superseded_by: int | None = None


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    return conn


def _row_to_decision(row: sqlite3.Row) -> Decision:
    return Decision(**{k: row[k] for k in row.keys()})


def add_decision(**fields) -> int:
    fields.setdefault("created_at", time.time())
    cols = ", ".join(fields)
    marks = ", ".join("?" * len(fields))
    with _connect() as conn:
        cur = conn.execute(
            f"INSERT INTO decisions ({cols}) VALUES ({marks})", list(fields.values())
        )
        return cur.lastrowid


def get_decision(decision_id: int) -> Decision | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        return _row_to_decision(row) if row else None


def list_decisions(channel_id: str | None = None, include_superseded: bool = False,
                   limit: int = 50) -> list[Decision]:
    q = "SELECT * FROM decisions"
    clauses, params = [], []
    if channel_id:
        clauses.append("channel_id = ?")
        params.append(channel_id)
    if not include_superseded:
        clauses.append("superseded_by IS NULL")
    if clauses:
        q += " WHERE " + " AND ".join(clauses)
    q += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    with _connect() as conn:
        return [_row_to_decision(r) for r in conn.execute(q, params).fetchall()]


def mark_superseded(old_id: int, new_id: int) -> None:
    with _connect() as conn:
        conn.execute("UPDATE decisions SET superseded_by = ? WHERE id = ?", (new_id, old_id))


def search_decisions(query: str, limit: int = 5) -> list[tuple[Decision, float]]:
    """Keyword search with simple relevance scoring across all text fields."""
    terms = [w for w in _WORD_RE.findall(query.lower()) if w not in _STOP]
    if not terms:
        return []
    results: list[tuple[Decision, float]] = []
    for d in list_decisions(include_superseded=True, limit=500):
        hay = " ".join([d.title, d.decision, d.rationale, d.alternatives, d.tags]).lower()
        score = sum(hay.count(t) for t in terms)
        # title hits count double; current decisions beat superseded ones
        score += sum(2 for t in terms if t in d.title.lower())
        if d.superseded_by:
            score *= 0.5
        if score > 0:
            results.append((d, score))
    results.sort(key=lambda x: -x[1])
    return results[:limit]


def add_proposal(**fields) -> int:
    fields.setdefault("created_at", time.time())
    cols = ", ".join(fields)
    marks = ", ".join("?" * len(fields))
    with _connect() as conn:
        cur = conn.execute(
            f"INSERT INTO proposals ({cols}) VALUES ({marks})", list(fields.values())
        )
        return cur.lastrowid


def get_proposal(proposal_id: int) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM proposals WHERE id = ?",
                           (proposal_id,)).fetchone()
        return dict(row) if row else None


def pending_proposals() -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM proposals WHERE status = 'pending' ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]


def mark_proposal(proposal_id: int, status: str,
                  card_channel: str = "", card_ts: str = "") -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE proposals SET status = ?, "
            "card_channel = COALESCE(NULLIF(?, ''), card_channel), "
            "card_ts = COALESCE(NULLIF(?, ''), card_ts) WHERE id = ?",
            (status, card_channel, card_ts, proposal_id),
        )


def channels_with_decisions() -> list[tuple[str, str]]:
    """Distinct (channel_id, channel_name) pairs present in the ledger."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT channel_id, channel_name FROM decisions "
            "WHERE channel_id != '' ORDER BY channel_name"
        ).fetchall()
        return [(r["channel_id"], r["channel_name"]) for r in rows]
