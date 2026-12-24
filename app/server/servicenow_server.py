"""MCP server for the simulated ServiceNow (read + write) and the Gmail/Slack sandbox.

Exposes the functions of `servicenow_core` as MCP tools over streamable HTTP.
Each tool is annotated [READ] or [WRITE], so a connector can be read-only, or read + write with
permission policies.

Run standalone:
    uv run python -m server.servicenow_server     # http://0.0.0.0:8000/mcp
Mounted in the main FastAPI app:
    from server.servicenow_server import build_mcp_app
"""
# Do NOT use `from __future__ import annotations` here: FastMCP inspects the real parameter annotations
# of the tools (issubclass), and postponed annotations (strings) break that.

import json

from mcp.server.fastmcp import FastMCP

from server import servicenow_core as core

# stateless_http=True: each request is self-contained (ideal for an app mounted behind a proxy).
# streamable_http_path="/": since the sub-app is mounted at "/mcp", the final URL is exactly "/mcp".
# Works with older releases of the mcp package that do not accept these keyword arguments.
try:
    mcp = FastMCP("servicenow-helpdesk", stateless_http=True, streamable_http_path="/")
except TypeError:
    mcp = FastMCP("servicenow-helpdesk")
    for _k, _v in (("stateless_http", True), ("streamable_http_path", "/")):
        try:
            setattr(mcp.settings, _k, _v)
        except Exception:  # noqa: BLE001
            pass


@mcp.tool()
def list_open_tickets(only_it: bool = True) -> str:
    """[READ] List open tickets in the ServiceNow queue that the agent has not processed yet.

    Status 'new'/'open' and agent_processed=false. Use at the start of a cycle. only_it filters category 'IT'.
    """
    return json.dumps(core.list_open_tickets(only_it), ensure_ascii=False, default=str)


@mcp.tool()
def get_ticket(ticket_id: str) -> str:
    """[READ] Full details of one ticket by its number (for example INC0010001)."""
    return json.dumps(core.get_ticket(ticket_id), ensure_ascii=False, default=str)


@mcp.tool()
def get_analyst_load() -> str:
    """[READ] Workload of each IT analyst (open/assigned tickets), from least to most busy.

    Use it to pick the analyst with the FEWEST open tickets before escalating.
    """
    return json.dumps(core.get_analyst_load(), ensure_ascii=False, default=str)


@mcp.tool()
def reply_and_resolve(ticket_id: str, message: str) -> str:
    """[WRITE] Reply to the ticket with the knowledge-base fix and mark it as resolved."""
    return json.dumps(core.reply_and_resolve(ticket_id, message), ensure_ascii=False)


@mcp.tool()
def reassign_ticket(ticket_id: str, analyst_id: str, note: str) -> str:
    """[WRITE] Reassign the ticket to an analyst (analyst_id, for example ANL-03) and set status to 'assigned'."""
    return json.dumps(core.reassign_ticket(ticket_id, analyst_id, note), ensure_ascii=False)


@mcp.tool()
def send_email(to_email: str, subject: str, body: str, ticket_id: str = "") -> str:
    """[WRITE] Send an e-mail (Gmail sandbox via MCP): reply to the user or notify an analyst."""
    return json.dumps(core.send_email(to_email, subject, body, ticket_id), ensure_ascii=False)


@mcp.tool()
def post_slack(channel: str, text: str, ticket_id: str = "") -> str:
    """[WRITE] Post a Slack message (sandbox via MCP): alert an analyst (for example @dan.foster)."""
    return json.dumps(core.post_slack(channel, text, ticket_id), ensure_ascii=False)


def build_mcp_app():
    """ASGI app of the MCP server (streamable HTTP), to mount in the main FastAPI app."""
    return mcp.streamable_http_app()


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
