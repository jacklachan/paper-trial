# 📎 Paper Trail

**Your team's decisions, with receipts.**

Code has `git blame`. Decisions have… someone's fading memory and a thread
nobody can find. Paper Trail is a Slack agent that turns the place where
decisions happen into the place where they're remembered.

Built for the **Slack Agent Builder Challenge 2026** — track: *New Slack Agent*.
Qualifying technology: **MCP server integration** (bidirectional, human-gated).

## What it does

- **Log from any thread** — *⋮ → Log decision*. AI reads the thread and
  prefills the record: what was decided, why, rejected alternatives, who
  decided. You confirm before anything is written. **AI drafts, people decide.**
- **It notices decisions happening** — messages like "final call…" or "let's
  go with…" trigger a private *"log this?"* nudge. One click, logged.
- **Browse the ledger** — the App Home is a filterable wall of decision cards,
  each linking back to its original thread. Decisions are never deleted:
  superseding creates a v2 linked to the v1, history preserved.
- **Ask with receipts** — `@Paper Trail why did we choose Postgres?` returns a
  sourced answer. Every claim links to the thread it came from. If the ledger
  doesn't know, it says so — it never invents.
- **MCP server, both directions** — external AI tools (Claude, Cursor, any MCP
  client) can *read* the ledger mid-task (`list_decisions`, `search_decisions`,
  `get_decision`) and *propose* new decisions (`propose_decision`) — but a
  proposal only posts an approval card in Slack. A human reviews, edits, and
  confirms. **Nothing enters the ledger without a person.**

## Architecture

```
Slack workspace
  ├─ message shortcut "Log decision" ─► AI prefill (thread → who/what/why) ─► confirm modal
  ├─ decision-looking message ─► ephemeral "log this?" prompt
  ├─ App Home ─► Block Kit ledger: cards, channel filter, supersede chains
  ├─ @Paper Trail question ─► retrieval ─► sourced answer (+LLM synthesis)
  └─ approval cards for AI-proposed decisions ─► human confirm/reject
                        │
              Ledger (SQLite)  ◄── shared by both processes
                        │
  mcp_server.py ─► read: list / search / get   write: propose_decision
                        └─► Claude Desktop, Cursor, any MCP client
```

(Full diagram: open `architecture.html` in a browser.)

## Setup (10 minutes)

Prereqs: Python 3.11+, a Slack workspace you can install apps to
(for judging: the provided developer sandbox).

### 1. Create the Slack app
1. Go to [api.slack.com/apps](https://api.slack.com/apps) → **Create New App**
   → **From a manifest** → pick your workspace.
2. Paste the contents of [`manifest.json`](manifest.json) → Create.
3. **Install App** → allow. Copy the **Bot User OAuth Token** (`xoxb-…`) from
   *OAuth & Permissions*.
4. *Basic Information* → **App-Level Tokens** → Generate one with scope
   `connections:write` → copy it (`xapp-…`).

### 2. Run Paper Trail
```powershell
git clone https://github.com/jacklachan/paper-trial
cd paper-trial
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt       # mac/linux: .venv/bin/pip
copy .env.example .env                                 # mac/linux: cp
# edit .env — paste the two Slack tokens
.\.venv\Scripts\python seed_demo.py                    # optional demo data
.\.venv\Scripts\python app.py                          # "Bolt app is running!"
```

Socket Mode — no public URL or tunnel needed.

**AI keys (optional):** set `GEMINI_API_KEY` (free at
[aistudio.google.com](https://aistudio.google.com)) and/or `GROQ_API_KEY`
(free at [console.groq.com](https://console.groq.com)) in `.env` for AI
prefill and answer synthesis. Without any key Paper Trail falls back to
heuristic extraction — every feature still works.

### 3. Try it (2-minute tour)
1. In any channel: `/invite @Paper Trail` — it introduces itself.
2. Post: `final call: let's go with redis for caching, pubsub wins`
   → a private *"That sounded like a decision"* prompt appears → **Log it**
   → the modal opens already filled in → **Save to ledger**.
3. Open the **Paper Trail App Home** → browse the ledger, filter by channel,
   follow a supersede chain, jump to an original thread.
4. Ask: `@Paper Trail why did we choose redis?` → sourced answer with receipts.

### 4. MCP (the best part)
Add to any MCP client — e.g. Claude Desktop `claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "paper-trail": {
      "command": "<repo>/.venv/Scripts/python",
      "args": ["<repo>/mcp_server.py"]
    }
  }
}
```
Or explore it visually with the MCP Inspector:
```powershell
npx @modelcontextprotocol/inspector .venv\Scripts\python mcp_server.py
```
- `search_decisions("redis")` → the team's decision history, with Slack thread
  receipts, inside your AI tool.
- `propose_decision(...)` → watch Slack: Paper Trail posts an approval card
  (defaults to `#general`; set `PAPER_TRAIL_PROPOSAL_CHANNEL` to change).
  Click **Review & confirm** — only then does it enter the ledger.

`app.py` and `mcp_server.py` share the same SQLite ledger — run both at once.

## Stack

Python 3.11+ · Bolt for Python (Socket Mode) · Block Kit · SQLite ·
MCP (FastMCP) · AI provider chain: Gemini → Groq → heuristic fallback

## Project layout

```
app.py                    Slack agent entry (Socket Mode) + proposal poller
mcp_server.py             MCP server over the same ledger
paper_trail/store.py      SQLite ledger: decisions, proposals, search
paper_trail/ai.py         AI prefill + answer synthesis, provider chain
paper_trail/blocks.py     every Block Kit surface (modal, home, cards)
paper_trail/listeners.py  Slack event wiring
manifest.json             one-paste Slack app definition
seed_demo.py              demo decisions incl. a supersede chain
architecture.html         architecture diagram
```
