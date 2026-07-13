"""Video-friendly MCP demo: connects to the Paper Trail MCP server exactly like
Claude Desktop or Cursor would (stdio), then exercises read + propose.

  python demo_mcp.py search redis
  python demo_mcp.py propose
"""
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROPOSAL = {
    "title": "Adopt OpenTelemetry for tracing",
    "decision": "Instrument all services with OpenTelemetry; export to Grafana Tempo.",
    "rationale": "Vendor-neutral, one SDK across Python and Node, free tier covers current volume.",
    "alternatives": "Datadog APM, homegrown logging",
}


def banner(text: str) -> None:
    print()
    print("=" * 62)
    print(f"  {text}")
    print("=" * 62)


async def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "search"
    query = sys.argv[2] if len(sys.argv) > 2 else "redis"

    banner("Connecting to Paper Trail MCP server (stdio) ...")
    params = StdioServerParameters(command=sys.executable, args=["mcp_server.py"])
    devnull = open("nul", "w")  # keep server logs off the demo screen
    async with stdio_client(params, errlog=devnull) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("  Tools:", ", ".join(t.name for t in tools.tools))

            if mode == "search":
                banner(f'search_decisions("{query}")')
                res = await session.call_tool("search_decisions", {"query": query})
                for item in res.content:
                    d = json.loads(item.text)
                    print(f"\n  [{d['id']}] {d['title']}  ({d['date']}, {d['channel']})")
                    print(f"      decided : {d['decision']}")
                    if d.get("rationale"):
                        print(f"      why     : {d['rationale']}")
                    if d.get("alternatives_rejected"):
                        print(f"      not     : {d['alternatives_rejected']}")
                    print(f"      receipt : {d['slack_thread'] or '(no thread link)'}")

            elif mode == "propose":
                banner("propose_decision(...)  — AI proposes, people decide")
                for k, v in PROPOSAL.items():
                    print(f"  {k:12}: {v}")
                res = await session.call_tool("propose_decision", PROPOSAL)
                print("\n  Server says:")
                print("  " + res.content[0].text)
                print("\n  >>> Now watch Slack: approval card incoming. <<<")


asyncio.run(main())
