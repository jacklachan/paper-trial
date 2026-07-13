"""Block Kit builders — the Best-UX surface. Every screen judges see is built here."""
from __future__ import annotations

import json
from datetime import datetime

from .store import Decision, channels_with_decisions, get_decision


def _date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%b %d, %Y")


def _deciders_mentions(deciders: str) -> str:
    ids = [u.strip() for u in deciders.split(",") if u.strip()]
    return " ".join(f"<@{u}>" for u in ids) if ids else "_not recorded_"


# ------------------------------------------------------------------ modal

def decision_modal(prefill: dict, meta: dict) -> dict:
    """Log/supersede modal. `meta` rides in private_metadata (channel, ts, supersedes)."""
    supersedes = meta.get("supersedes")
    title_text = "Supersede decision" if supersedes else "Log a decision"
    return {
        "type": "modal",
        "callback_id": "decision_modal_submit",
        "private_metadata": json.dumps(meta),
        "title": {"type": "plain_text", "text": title_text},
        "submit": {"type": "plain_text", "text": "Save to ledger"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {
                "type": "context",
                "elements": [{
                    "type": "mrkdwn",
                    "text": (":sparkles: _Drafted from the thread — check it, fix it, save it. "
                             "AI drafts, you decide._" if prefill.get("decision")
                             else "_Fill in the decision details._"),
                }],
            },
            {
                "type": "input", "block_id": "title",
                "label": {"type": "plain_text", "text": "Decision title"},
                "element": {
                    "type": "plain_text_input", "action_id": "v",
                    "initial_value": prefill.get("title", "")[:150],
                    "placeholder": {"type": "plain_text", "text": "Use Postgres for the main DB"},
                    "max_length": 150,
                },
            },
            {
                "type": "input", "block_id": "decision",
                "label": {"type": "plain_text", "text": "What was decided?"},
                "element": {
                    "type": "plain_text_input", "action_id": "v", "multiline": True,
                    "initial_value": prefill.get("decision", "")[:1000],
                },
            },
            {
                "type": "input", "block_id": "rationale", "optional": True,
                "label": {"type": "plain_text", "text": "Why? (the part future-you will thank you for)"},
                "element": {
                    "type": "plain_text_input", "action_id": "v", "multiline": True,
                    "initial_value": prefill.get("rationale", "")[:1000],
                },
            },
            {
                "type": "input", "block_id": "alternatives", "optional": True,
                "label": {"type": "plain_text", "text": "Alternatives considered"},
                "element": {
                    "type": "plain_text_input", "action_id": "v",
                    "initial_value": prefill.get("alternatives", "")[:500],
                    "placeholder": {"type": "plain_text", "text": "MySQL, MongoDB"},
                },
            },
            {
                "type": "input", "block_id": "deciders", "optional": True,
                "label": {"type": "plain_text", "text": "Who decided?"},
                "element": {"type": "multi_users_select", "action_id": "v",
                            **({"initial_users": prefill["decider_ids"]}
                               if prefill.get("decider_ids") else {})},
            },
            {
                "type": "input", "block_id": "tags", "optional": True,
                "label": {"type": "plain_text", "text": "Tags"},
                "element": {
                    "type": "plain_text_input", "action_id": "v",
                    "initial_value": prefill.get("tags", ""),
                    "placeholder": {"type": "plain_text", "text": "infra, database"},
                },
            },
        ],
    }


# ------------------------------------------------------------------ cards

def decision_card(d: Decision, compact: bool = False) -> list[dict]:
    """One ledger entry as blocks."""
    status = ""
    if d.superseded_by:
        newer = get_decision(d.superseded_by)
        status = f"  ·  :leftwards_arrow_with_hook: _superseded by *{newer.title if newer else f'#{d.superseded_by}'}*_"
    header = f":pushpin: *{d.title}*{status}"
    body_lines = [f">{d.decision}"]
    if d.rationale and not compact:
        body_lines.append(f"*Why:* {d.rationale}")
    if d.alternatives and not compact:
        body_lines.append(f"*Instead of:* {d.alternatives}")
    meta_bits = [f"decided by {_deciders_mentions(d.deciders)}", _date(d.created_at)]
    if d.channel_name:
        meta_bits.append(f"#{d.channel_name}")
    if d.tags:
        meta_bits.append(" ".join(f"`{t.strip()}`" for t in d.tags.split(",") if t.strip()))

    blocks: list[dict] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": header + "\n" + "\n".join(body_lines)}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": "  ·  ".join(meta_bits)}]},
    ]
    buttons = []
    if d.permalink:
        buttons.append({
            "type": "button", "action_id": "open_thread",
            "text": {"type": "plain_text", "text": ":thread: Original thread"},
            "url": d.permalink,
        })
    if not d.superseded_by:
        buttons.append({
            "type": "button", "action_id": "supersede_decision",
            "text": {"type": "plain_text", "text": ":leftwards_arrow_with_hook: Supersede"},
            "value": str(d.id),
        })
    if buttons:
        blocks.append({"type": "actions", "elements": buttons})
    return blocks


# ------------------------------------------------------------------ home

def home_view(decisions: list[Decision], selected_channel: str | None = None,
              total_count: int = 0) -> dict:
    channel_options = [{"text": {"type": "plain_text", "text": "All channels"},
                        "value": "__all__"}]
    for cid, cname in channels_with_decisions():
        channel_options.append({
            "text": {"type": "plain_text", "text": f"#{cname or cid}"}, "value": cid,
        })
    selected = next((o for o in channel_options if o["value"] == (selected_channel or "__all__")),
                    channel_options[0])

    blocks: list[dict] = [
        {"type": "header", "text": {"type": "plain_text", "text": "📎 Paper Trail"}},
        {
            "type": "context",
            "elements": [{
                "type": "mrkdwn",
                "text": f"*{total_count}* decisions on record  ·  log one from any thread: "
                        "*⋮ → Log decision*  ·  ask me anything: *@Paper Trail why…?*",
            }],
        },
        {
            "type": "actions",
            "elements": [{
                "type": "static_select", "action_id": "home_filter_channel",
                "options": channel_options[:100], "initial_option": selected,
            }],
        },
        {"type": "divider"},
    ]
    if not decisions:
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn",
                     "text": ":seedling: *The ledger is empty.*\nFind a thread where something "
                             "got decided, hit *⋮ → Log decision*, and give your team a memory."},
        })
    for d in decisions:
        blocks.extend(decision_card(d))
        blocks.append({"type": "divider"})
    return {"type": "home", "blocks": blocks[:99]}  # Slack cap: 100 blocks


# ------------------------------------------------------------------ answers

def answer_blocks(question: str, hits: list, synthesized: str | None) -> list[dict]:
    if not hits:
        return [{
            "type": "section",
            "text": {"type": "mrkdwn",
                     "text": ":mag: Nothing in the ledger matches that. If this decision was "
                             "made, it wasn't logged — that's exactly the problem Paper Trail "
                             "exists to fix. *⋮ → Log decision* on the thread."},
        }]
    blocks: list[dict] = []
    if synthesized:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": synthesized}})
        blocks.append({"type": "context", "elements": [
            {"type": "mrkdwn", "text": ":receipt: _receipts below — every claim links to its thread_"}]})
    else:
        blocks.append({"type": "section", "text": {"type": "mrkdwn",
                       "text": f":mag: Here's what the ledger says about that:"}})
    blocks.append({"type": "divider"})
    for d, _score in hits[:3]:
        blocks.extend(decision_card(d, compact=True))
    return blocks[:50]


def proposal_card(p: dict) -> list[dict]:
    """Approval card for an MCP-proposed decision. AI proposes, people decide."""
    lines = [f":robot_face: *An AI tool proposed a decision* (via MCP)",
             f"*{p['title']}*", f">{p['decision']}"]
    if p.get("rationale"):
        lines.append(f"*Why:* {p['rationale']}")
    if p.get("alternatives"):
        lines.append(f"*Instead of:* {p['alternatives']}")
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {"type": "context", "elements": [{
            "type": "mrkdwn",
            "text": "_Nothing enters the ledger until a human confirms it._",
        }]},
        {"type": "actions", "elements": [
            {"type": "button", "action_id": "review_proposal", "style": "primary",
             "text": {"type": "plain_text", "text": "Review & confirm"},
             "value": str(p["id"])},
            {"type": "button", "action_id": "reject_proposal", "style": "danger",
             "text": {"type": "plain_text", "text": "Reject"},
             "value": str(p["id"])},
        ]},
    ]


def proposal_resolved(p: dict, outcome: str, user_id: str) -> list[dict]:
    icon = ":white_check_mark:" if outcome == "confirmed" else ":no_entry_sign:"
    return [{
        "type": "section",
        "text": {"type": "mrkdwn",
                 "text": f"{icon} MCP proposal *{p['title']}* — {outcome} by <@{user_id}>"},
    }]


def welcome_blocks() -> list[dict]:
    return [
        {"type": "section", "text": {"type": "mrkdwn",
         "text": ":pushpin: *Paper Trail is here.* Decisions made in this channel "
                 "can now be remembered.\n"
                 "• *⋮ → Log decision* on any message — AI drafts the record, you confirm\n"
                 "• I'll quietly offer to log things that sound like decisions\n"
                 "• Ask me anything: `@Paper Trail why did we choose …?`\n"
                 "• Browse the full ledger in my *Home tab*"}},
    ]


def log_prompt_blocks(channel: str, ts: str) -> list[dict]:
    """Proactive 'that looked like a decision' ephemeral prompt."""
    return [
        {
            "type": "section",
            "text": {"type": "mrkdwn",
                     "text": ":pushpin: That sounded like a *decision*. Want it on the record?"},
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button", "action_id": "log_from_prompt", "style": "primary",
                    "text": {"type": "plain_text", "text": "Log it"},
                    "value": json.dumps({"channel": channel, "ts": ts}),
                },
                {
                    "type": "button", "action_id": "dismiss_prompt",
                    "text": {"type": "plain_text", "text": "Not a decision"},
                },
            ],
        },
    ]
