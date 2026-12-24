"""Read access to the Unity Catalog tables for the UI (simulated ServiceNow + Gmail/Slack sandbox)."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from .config import (
    CATALOG,
    IS_DATABRICKS_APP,
    SCHEMA,
    WAREHOUSE_ID,
    get_workspace_client,
)


def FQ(t: str) -> str:
    return f"{CATALOG}.{SCHEMA}.{t}"


@contextmanager
def _conn():
    from databricks import sql as dbsql

    w = get_workspace_client()
    host = w.config.host.replace("https://", "").replace("http://", "").rstrip("/")
    http_path = f"/sql/1.0/warehouses/{WAREHOUSE_ID}"
    if IS_DATABRICKS_APP:
        hdr = w.config.authenticate()
        token = hdr.get("Authorization", "").replace("Bearer ", "")
        conn = dbsql.connect(server_hostname=host, http_path=http_path, access_token=token)
    else:
        conn = dbsql.connect(server_hostname=host, http_path=http_path,
                             credentials_provider=lambda: w.config.authenticate)
    try:
        yield conn
    finally:
        conn.close()


def query(sql: str) -> list[dict[str, Any]]:
    with _conn() as c, c.cursor() as cur:
        cur.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        return [dict(zip(cols, r)) for r in cur.fetchall()]


# ---- Reads for the UI -------------------------------------------------------
def tickets() -> list[dict]:
    return query(
        f"SELECT ticket_id, subject, description, category, subcategory, priority, status, "
        f"requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
        f"agent_processed, created_at, updated_at FROM {FQ('tickets')} ORDER BY created_at DESC"
    )


def analysts() -> list[dict]:
    return query(
        f"SELECT a.analyst_id, a.name, a.email, a.slack_user_id, a.specialties, a.active, "
        f"COUNT(t.ticket_id) AS open_tickets FROM {FQ('analysts')} a "
        f"LEFT JOIN {FQ('tickets')} t ON t.assigned_to = a.analyst_id AND t.status IN ('open','assigned') "
        f"GROUP BY a.analyst_id, a.name, a.email, a.slack_user_id, a.specialties, a.active "
        f"ORDER BY a.analyst_id"
    )


def kb_articles() -> list[dict]:
    return query(f"SELECT article_id, title, category, keywords, content FROM {FQ('kb_articles')} ORDER BY article_id")


def emails() -> list[dict]:
    return query(
        f"SELECT email_id, ticket_id, to_email, subject, body, sent_by, created_at "
        f"FROM {FQ('sent_emails')} ORDER BY created_at DESC"
    )


def slack_messages() -> list[dict]:
    return query(
        f"SELECT message_id, ticket_id, channel, text, created_at "
        f"FROM {FQ('slack_messages')} ORDER BY created_at DESC"
    )


def action_log() -> list[dict]:
    return query(
        f"SELECT id, ticket_id, step, action_type, outcome, detail, actor, created_at "
        f"FROM {FQ('action_log')} ORDER BY created_at DESC LIMIT 200"
    )
