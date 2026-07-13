"""All Slack event wiring: shortcut, modal, home, mentions, proactive prompts."""
from __future__ import annotations

import json
import re

from . import ai, blocks, store

_user_name_cache: dict[str, str] = {}


def _user_names(client, user_ids: set[str]) -> dict[str, str]:
    out = {}
    for uid in user_ids:
        if uid not in _user_name_cache:
            try:
                info = client.users_info(user=uid)
                _user_name_cache[uid] = info["user"].get("real_name") or info["user"]["name"]
            except Exception:
                _user_name_cache[uid] = uid
        out[uid] = _user_name_cache[uid]
    return out


def _channel_name(client, channel_id: str) -> str:
    try:
        return client.conversations_info(channel=channel_id)["channel"]["name"]
    except Exception:
        return ""


def _fetch_thread(client, channel: str, ts: str) -> list[dict]:
    """Thread replies if it's a thread, else just the message."""
    try:
        resp = client.conversations_replies(channel=channel, ts=ts, limit=60)
        return resp.get("messages", [])
    except Exception:
        return []


def _open_decision_modal(client, trigger_id: str, channel: str, ts: str,
                         supersedes: int | None = None):
    messages = _fetch_thread(client, channel, ts)
    uids = {m.get("user", "") for m in messages if m.get("user")}
    names = _user_names(client, uids)
    prefill = ai.prefill_from_thread(messages, names)
    prefill["decider_ids"] = [u for u in uids if u][:8]
    if supersedes and (old := store.get_decision(supersedes)):
        prefill.setdefault("tags", old.tags)
        if not prefill.get("title"):
            prefill["title"] = old.title
    meta = {"channel": channel, "ts": ts, "supersedes": supersedes}
    client.views_open(trigger_id=trigger_id, view=blocks.decision_modal(prefill, meta))


def _publish_home(client, user_id: str, channel_filter: str | None = None):
    selected = None if channel_filter in (None, "__all__") else channel_filter
    decisions = store.list_decisions(channel_id=selected, include_superseded=True, limit=15)
    total = len(store.list_decisions(limit=1000))
    client.views_publish(user_id=user_id,
                         view=blocks.home_view(decisions, channel_filter, total))


def register(app):
    # ---- message shortcut: Log decision
    @app.shortcut("log_decision")
    def on_shortcut(ack, shortcut, client):
        ack()
        msg = shortcut["message"]
        ts = msg.get("thread_ts") or msg["ts"]
        _open_decision_modal(client, shortcut["trigger_id"], shortcut["channel"]["id"], ts)

    # ---- modal submit
    @app.view("decision_modal_submit")
    def on_modal_submit(ack, body, view, client):
        ack()
        meta = json.loads(view["private_metadata"] or "{}")
        vals = view["state"]["values"]

        def val(block, default=""):
            v = vals.get(block, {}).get("v", {})
            return v.get("value") or default

        deciders = ",".join(vals.get("deciders", {}).get("v", {}).get("selected_users", []))
        channel, ts = meta.get("channel", ""), meta.get("ts", "")
        permalink = ""
        if channel and ts:
            try:
                permalink = client.chat_getPermalink(channel=channel, message_ts=ts)["permalink"]
            except Exception:
                pass
        new_id = store.add_decision(
            title=val("title"), decision=val("decision"), rationale=val("rationale"),
            alternatives=val("alternatives"), deciders=deciders, tags=val("tags"),
            channel_id=channel, channel_name=_channel_name(client, channel) if channel else "",
            message_ts=ts, permalink=permalink, logged_by=body["user"]["id"],
        )
        if meta.get("supersedes"):
            store.mark_superseded(meta["supersedes"], new_id)
        # MCP proposal confirmed by a human — close the loop on the card
        if meta.get("proposal"):
            p = store.get_proposal(meta["proposal"])
            store.mark_proposal(meta["proposal"], "confirmed")
            if p and p.get("card_channel") and p.get("card_ts"):
                try:
                    client.chat_update(
                        channel=p["card_channel"], ts=p["card_ts"],
                        text="Proposal confirmed",
                        blocks=blocks.proposal_resolved(p, "confirmed", body["user"]["id"]),
                    )
                except Exception:
                    pass
        # confirm in the thread it came from (visible receipt for the team)
        if channel and ts:
            try:
                client.chat_postMessage(
                    channel=channel, thread_ts=ts,
                    text=f":pushpin: Logged to the Paper Trail ledger: *{val('title')}*",
                )
            except Exception:
                pass
        _publish_home(client, body["user"]["id"])

    # ---- App Home
    @app.event("app_home_opened")
    def on_home_opened(event, client):
        if event.get("tab") == "home":
            _publish_home(client, event["user"])

    @app.action("home_filter_channel")
    def on_filter(ack, body, client):
        ack()
        selected = body["actions"][0]["selected_option"]["value"]
        _publish_home(client, body["user"]["id"], selected)

    @app.action("supersede_decision")
    def on_supersede(ack, body, client):
        ack()
        old_id = int(body["actions"][0]["value"])
        old = store.get_decision(old_id)
        channel = old.channel_id if old else ""
        ts = old.message_ts if old else ""
        _open_decision_modal(client, body["trigger_id"], channel, ts, supersedes=old_id)

    @app.action("open_thread")
    def on_open_thread(ack):
        ack()  # url button — nothing to do

    # ---- ask Paper Trail (@mention)
    @app.event("app_mention")
    def on_mention(event, client):
        question = re.sub(r"<@[^>]+>", "", event.get("text", "")).strip()
        hits = store.search_decisions(question) if question else []
        synthesized = ai.synthesize_answer(question, hits)
        client.chat_postMessage(
            channel=event["channel"],
            thread_ts=event.get("thread_ts") or event["ts"],
            text="Paper Trail answer",
            blocks=blocks.answer_blocks(question, hits, synthesized),
        )

    # ---- proactive capture: decision-looking messages get a nudge
    @app.event("message")
    def on_message(event, client):
        if event.get("subtype") or event.get("bot_id"):
            return
        text = event.get("text", "")
        if not ai.looks_like_decision(text):
            return
        try:
            client.chat_postEphemeral(
                channel=event["channel"], user=event["user"],
                text="That sounded like a decision — log it?",
                blocks=blocks.log_prompt_blocks(event["channel"],
                                                event.get("thread_ts") or event["ts"]),
            )
        except Exception:
            pass

    @app.action("log_from_prompt")
    def on_log_from_prompt(ack, body, client, respond):
        ack()
        ref = json.loads(body["actions"][0]["value"])
        _open_decision_modal(client, body["trigger_id"], ref["channel"], ref["ts"])
        respond(delete_original=True)

    @app.action("dismiss_prompt")
    def on_dismiss(ack, respond):
        ack()
        respond(delete_original=True)

    # ---- MCP proposals: human review loop
    @app.action("review_proposal")
    def on_review_proposal(ack, body, client):
        ack()
        p = store.get_proposal(int(body["actions"][0]["value"]))
        if not p:
            return
        prefill = {"title": p["title"], "decision": p["decision"],
                   "rationale": p["rationale"], "alternatives": p["alternatives"]}
        meta = {"channel": "", "ts": "", "supersedes": None, "proposal": p["id"]}
        client.views_open(trigger_id=body["trigger_id"],
                          view=blocks.decision_modal(prefill, meta))

    @app.action("reject_proposal")
    def on_reject_proposal(ack, body, client):
        ack()
        p = store.get_proposal(int(body["actions"][0]["value"]))
        if not p:
            return
        store.mark_proposal(p["id"], "rejected")
        try:
            client.chat_update(
                channel=body["channel"]["id"], ts=body["message"]["ts"],
                text="Proposal rejected",
                blocks=blocks.proposal_resolved(p, "rejected", body["user"]["id"]),
            )
        except Exception:
            pass

    # ---- welcome message when Paper Trail joins a channel
    @app.event("member_joined_channel")
    def on_member_joined(event, client, context):
        if event.get("user") == context.get("bot_user_id"):
            try:
                client.chat_postMessage(channel=event["channel"],
                                        text="Paper Trail is here.",
                                        blocks=blocks.welcome_blocks())
            except Exception:
                pass
