"""Paper Trail — your team's decisions, with receipts.

Socket Mode entry point. Needs:
  SLACK_BOT_TOKEN  (xoxb-…)  from OAuth & Permissions after installing the app
  SLACK_APP_TOKEN  (xapp-…)  app-level token with connections:write scope
  ANTHROPIC_API_KEY optional — AI prefill/answers; heuristic fallback without it
"""
import logging
import os
import sys

# Windows consoles often default to cp1252; don't let emoji kill the process.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

import threading
import time

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from paper_trail import blocks, store
from paper_trail.listeners import register

load_dotenv()
logging.basicConfig(level=logging.INFO)

app = App(token=os.environ["SLACK_BOT_TOKEN"])
register(app)

PROPOSAL_CHANNEL = os.environ.get("PAPER_TRAIL_PROPOSAL_CHANNEL", "general")


def _resolve_channel_id(name: str) -> str | None:
    try:
        cursor = None
        while True:
            resp = app.client.conversations_list(types="public_channel",
                                                 limit=200, cursor=cursor)
            for ch in resp["channels"]:
                if ch["name"] == name:
                    return ch["id"]
            cursor = resp.get("response_metadata", {}).get("next_cursor")
            if not cursor:
                return None
    except Exception:
        return None


def proposal_poller() -> None:
    """MCP server writes proposals into SQLite from its own process; this loop
    turns them into approval cards in Slack. AI proposes, people decide."""
    channel_id = None
    while True:
        try:
            pending = store.pending_proposals()
            if pending and channel_id is None:
                channel_id = _resolve_channel_id(PROPOSAL_CHANNEL)
            for p in pending:
                if not channel_id:
                    break
                resp = app.client.chat_postMessage(
                    channel=channel_id,
                    text=f"AI-proposed decision: {p['title']}",
                    blocks=blocks.proposal_card(p),
                )
                store.mark_proposal(p["id"], "posted",
                                    card_channel=channel_id, card_ts=resp["ts"])
        except Exception as e:
            logging.warning("proposal poller: %s", e)
        time.sleep(8)


if __name__ == "__main__":
    threading.Thread(target=proposal_poller, daemon=True).start()
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    print("Paper Trail is listening...")
    handler.start()
