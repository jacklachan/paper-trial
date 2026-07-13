"""Paper Trail MCP server — your team's decision ledger, available to every AI tool.

Exposes read-only tools over the same SQLite ledger the Slack agent writes to.
Add to Claude Desktop / Cursor / any MCP client:

  {
    "mcpServers": {
      "paper-trail": {
        "command": "python",
        "args": ["D:/claude stuff/slack hackathon/mcp_server.py"]
      }
    }
  }
"""
from __future__ import annotations

from datetime import datetime

from mcp.server.fastmcp import FastMCP

from paper_trail import store

mcp = FastMCP("paper-trail")


def _fmt(d: store.Decision) -> dict:
    return {
        "id": d.id,
        "title": d.title,
        "decision": d.decision,
        "rationale": d.rationale,
        "alternatives_rejected": d.alternatives,
        "channel": f"#{d.channel_name}" if d.channel_name else "",
        "date": datetime.fromtimestamp(d.created_at).strftime("%Y-%m-%d"),
        "slack_thread": d.permalink,
        "superseded_by": d.superseded_by,
        "tags": d.tags,
    }


@mcp.tool()
def list_decisions(limit: int = 20) -> list[dict]:
    """List the team's most recent decisions from the Paper Trail ledger
    (decisions logged in Slack, with title, rationale, and thread links)."""
    return [_fmt(d) for d in store.list_decisions(limit=limit)]


@mcp.tool()
def search_decisions(query: str) -> list[dict]:
    """Search the team's decision ledger by keyword. Use before proposing
    changes — e.g. search_decisions("database") to learn why Postgres was chosen."""
    return [_fmt(d) for d, _score in store.search_decisions(query, limit=8)]


@mcp.tool()
def get_decision(decision_id: int) -> dict | str:
    """Fetch one decision by id, including full rationale, rejected
    alternatives, and the link to the original Slack thread."""
    d = store.get_decision(decision_id)
    return _fmt(d) if d else f"No decision with id {decision_id}"


@mcp.tool()
def propose_decision(title: str, decision: str, rationale: str = "",
                     alternatives: str = "") -> str:
    """Propose a new decision for the team's ledger. This does NOT write to
    the ledger directly — it posts an approval card in Slack and a human must
    review and confirm it there. AI proposes, people decide."""
    store.add_proposal(title=title, decision=decision, rationale=rationale,
                       alternatives=alternatives, source="mcp")
    return ("Proposal submitted. A human will see it in Slack (Paper Trail "
            "posts an approval card) and must confirm before it enters the "
            "ledger. It is NOT yet a decision of record.")


if __name__ == "__main__":
    mcp.run()
