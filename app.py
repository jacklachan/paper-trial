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

import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dotenv import load_dotenv
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from paper_trail import blocks, store
from paper_trail.listeners import register

load_dotenv()
logging.basicConfig(level=logging.INFO)

# On ephemeral hosts (Render free tier) the disk resets on restart. If the
# ledger is missing, restore the committed snapshot so judges never see an
# empty app; fall back to demo seeding.
_here = os.path.dirname(os.path.abspath(__file__))
_db = os.environ.get("PAPER_TRAIL_DB", os.path.join(_here, "ledger.db"))
_snapshot = os.path.join(_here, "ledger.seed.db")
if not os.path.exists(_db) and os.path.exists(_snapshot):
    shutil.copyfile(_snapshot, _db)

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


class _Health(BaseHTTPRequestHandler):
    def _ok(self, body: bool):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", "14")
        self.end_headers()
        if body:
            self.wfile.write(b"paper trail ok")

    def do_GET(self):
        self._ok(body=True)

    def do_HEAD(self):  # uptime pingers use HEAD
        self._ok(body=False)

    def log_message(self, *args):
        pass  # keep pinger noise out of the logs


def health_server() -> None:
    """Keeps free-tier hosts (Render) alive: an uptime pinger hits this port."""
    port = int(os.environ.get("PORT", "10000"))
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), _Health)
        logging.info("health server listening on :%d", port)
        server.serve_forever()
    except Exception:
        logging.exception("health server died")


if __name__ == "__main__":
    threading.Thread(target=proposal_poller, daemon=True).start()
    threading.Thread(target=health_server, daemon=True).start()
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    print("Paper Trail is listening...")
    handler.start()
