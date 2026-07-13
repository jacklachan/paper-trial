"""Seed the ledger with realistic demo decisions so judges land in a living app.
Run once: python seed_demo.py   (safe to re-run — skips if ledger not empty)"""
import time

from paper_trail import store

DAY = 86400
NOW = time.time()

SEED = [
    dict(title="Use Postgres for the main database",
         decision="Postgres 16 is our primary datastore for all product services.",
         rationale="Team already knows it, JSONB covers our semi-structured needs, and managed options exist on every cloud we'd consider.",
         alternatives="MySQL, MongoDB, DynamoDB",
         tags="infra,database", channel_name="eng-architecture",
         created_at=NOW - 21 * DAY),
    dict(title="Launch pricing: $12/seat/month, annual only at launch",
         decision="Single paid tier at $12 per seat per month, billed annually. Monthly billing ships post-launch.",
         rationale="Simplifies the launch page and billing integration; annual-only reduces churn modeling work for v1.",
         alternatives="Freemium with usage caps, $9 monthly tier",
         tags="pricing,launch", channel_name="go-to-market",
         created_at=NOW - 14 * DAY),
    dict(title="Ship the mobile app as a PWA, not native",
         decision="v1 mobile experience is a progressive web app; native apps revisited after 10k MAU.",
         rationale="One codebase with the web app, no app-store review latency during our fastest iteration period.",
         alternatives="React Native, separate iOS-first native app",
         tags="mobile,frontend", channel_name="eng-architecture",
         created_at=NOW - 10 * DAY),
    dict(title="Move standup to async, Tuesdays and Thursdays",
         decision="Written async standup in #team-updates twice a week replaces the daily call.",
         rationale="Three timezones on the team now; daily sync call was costing the IST folks their morning focus block.",
         alternatives="Keep daily call at rotating times, drop standups entirely",
         tags="process,team", channel_name="team-ops",
         created_at=NOW - 7 * DAY),
    dict(title="Q3 launch slips to September 9",
         decision="Public launch moves from Aug 26 to Sep 9.",
         rationale="SOC 2 audit fieldwork landed in the same week as launch; two enterprise prospects require the report before signing.",
         alternatives="Launch Aug 26 without SOC 2 messaging",
         tags="launch,compliance", channel_name="go-to-market",
         created_at=NOW - 3 * DAY),
]


def main() -> None:
    if store.list_decisions(limit=1):
        print("ledger not empty — skipping seed")
        return
    for row in SEED:
        store.add_decision(**row)
    # demonstrate a supersede chain: pricing decision revised
    new_id = store.add_decision(
        title="Launch pricing v2: add monthly billing at $15/seat",
        decision="Keep $12/seat annual; add $15/seat monthly at launch after prospect feedback.",
        rationale="Four of six design-partner prospects asked for monthly to get budget approval without an annual commit.",
        alternatives="Stay annual-only",
        tags="pricing,launch", channel_name="go-to-market",
        created_at=NOW - 1 * DAY,
    )
    pricing = next(d for d in store.list_decisions(include_superseded=True, limit=100)
                   if d.title.startswith("Launch pricing: $12"))
    store.mark_superseded(pricing.id, new_id)
    print(f"seeded {len(SEED) + 1} decisions (incl. one supersede chain)")


if __name__ == "__main__":
    main()
