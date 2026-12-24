"""Business logic of the simulated ServiceNow (read/write) + Gmail/Slack sandbox.

Pure Python functions over the Unity Catalog tables. Reused by:
  * servicenow_server.py  -> exposed as MCP tools (streamable HTTP)
  * the FastAPI app       -> REST routes for the UI

Status codes (stored in the table): new, open, assigned, replied, resolved.
Category code: IT. Resolution source: kb (agent) or analyst (human).
"""
from __future__ import annotations

import json
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import CATALOG, IS_DATABRICKS_APP, SCHEMA, WAREHOUSE_ID, get_workspace_client

SENDER_ADDRESS = "it-agent@example.com"


def FQ(t: str) -> str:
    return f"{CATALOG}.{SCHEMA}.{t}"


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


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


def query(sql: str) -> list[dict]:
    with _conn() as c, c.cursor() as cur:
        cur.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def execute(sql: str) -> None:
    with _conn() as c, c.cursor() as cur:
        cur.execute(sql)


def _esc(v) -> str:
    if v is None:
        return "NULL"
    return "'" + str(v).replace("'", "''") + "'"


def log_action(ticket_id: str, step: str, action_type: str, outcome: str, detail: dict) -> None:
    """Append one row to the audit trail (action_log)."""
    execute(
        f"INSERT INTO {FQ('action_log')} (id, ticket_id, step, action_type, outcome, detail, actor, created_at) "
        f"VALUES ('log_{uuid.uuid4().hex[:12]}', {_esc(ticket_id)}, {_esc(step)}, {_esc(action_type)}, "
        f"{_esc(outcome)}, {_esc(json.dumps(detail, ensure_ascii=False))}, 'agent', "
        f"timestamp'{_now():%Y-%m-%d %H:%M:%S}')"
    )


# ---- READ --------------------------------------------------------------------
def list_open_tickets(only_it: bool = True) -> list[dict]:
    where = "status IN ('new','open') AND agent_processed = false"
    if only_it:
        where += " AND category = 'IT'"
    return query(
        f"SELECT ticket_id, subject, description, subcategory, priority, requester_name, requester_email "
        f"FROM {FQ('tickets')} WHERE {where} ORDER BY created_at ASC"
    )


def get_ticket(ticket_id: str) -> dict:
    tid = ticket_id.replace("'", "")
    rows = query(f"SELECT * FROM {FQ('tickets')} WHERE ticket_id = '{tid}'")
    return rows[0] if rows else {}


def get_analyst_load() -> list[dict]:
    return query(
        f"SELECT a.analyst_id, a.name, a.email, a.slack_user_id, a.specialties, "
        f"COUNT(t.ticket_id) AS open_tickets "
        f"FROM {FQ('analysts')} a "
        f"LEFT JOIN {FQ('tickets')} t ON t.assigned_to = a.analyst_id "
        f"AND t.status IN ('open','assigned') "
        f"WHERE a.active = true "
        f"GROUP BY a.analyst_id, a.name, a.email, a.slack_user_id, a.specialties "
        f"ORDER BY open_tickets ASC, a.analyst_id ASC"
    )


# ---- WRITE -------------------------------------------------------------------
def reply_and_resolve(ticket_id: str, message: str) -> dict:
    tid = ticket_id.replace("'", "")
    execute(
        f"UPDATE {FQ('tickets')} SET status='resolved', resolution_source='kb', "
        f"resolution_note={_esc(message)}, agent_processed=true, "
        f"updated_at=timestamp'{_now():%Y-%m-%d %H:%M:%S}' WHERE ticket_id='{tid}'"
    )
    log_action(tid, "resolve", "write", "ticket resolved from the knowledge base", {"message": message[:300]})
    return {"ok": True, "ticket_id": tid, "status": "resolved"}


def reassign_ticket(ticket_id: str, analyst_id: str, note: str) -> dict:
    tid = ticket_id.replace("'", "")
    aid = analyst_id.replace("'", "")
    execute(
        f"UPDATE {FQ('tickets')} SET status='assigned', assigned_to={_esc(aid)}, "
        f"resolution_note={_esc(note)}, agent_processed=true, "
        f"updated_at=timestamp'{_now():%Y-%m-%d %H:%M:%S}' WHERE ticket_id='{tid}'"
    )
    log_action(tid, "reassign", "write", f"ticket escalated to {aid}", {"analyst_id": aid, "note": note[:300]})
    return {"ok": True, "ticket_id": tid, "assigned_to": aid, "status": "assigned"}


def send_email(to_email: str, subject: str, body: str, ticket_id: str = "") -> dict:
    """Sandbox e-mail: the message is stored in a table, nothing is sent to a real mailbox."""
    eid = f"eml_{uuid.uuid4().hex[:12]}"
    execute(
        f"INSERT INTO {FQ('sent_emails')} (email_id, ticket_id, to_email, subject, body, sent_by, created_at) "
        f"VALUES ({_esc(eid)}, {_esc(ticket_id or None)}, {_esc(to_email)}, {_esc(subject)}, {_esc(body)}, "
        f"'{SENDER_ADDRESS}', timestamp'{_now():%Y-%m-%d %H:%M:%S}')"
    )
    log_action(ticket_id or eid, "email_reply", "write", f"e-mail sent to {to_email}",
               {"to": to_email, "subject": subject})
    return {"ok": True, "email_id": eid, "to": to_email}


def post_slack(channel: str, text: str, ticket_id: str = "") -> dict:
    """Sandbox Slack: the message is stored in a table, nothing is posted to a real workspace."""
    mid = f"msg_{uuid.uuid4().hex[:12]}"
    execute(
        f"INSERT INTO {FQ('slack_messages')} (message_id, ticket_id, channel, text, created_at) "
        f"VALUES ({_esc(mid)}, {_esc(ticket_id or None)}, {_esc(channel)}, {_esc(text)}, "
        f"timestamp'{_now():%Y-%m-%d %H:%M:%S}')"
    )
    log_action(ticket_id or mid, "slack_notify", "write", f"Slack message to {channel}", {"channel": channel})
    return {"ok": True, "message_id": mid, "channel": channel}


# ---- KB retrieval (Vector Search) --------------------------------------------
VS_INDEX = os.environ.get("VS_INDEX", f"{CATALOG}.{SCHEMA}.kb_index")


def search_kb(question: str, num_results: int = 3) -> list[dict]:
    """Query the knowledge-base Vector Search index."""
    w = get_workspace_client()
    try:
        res = w.vector_search_indexes.query_index(
            index_name=VS_INDEX,
            columns=["article_id", "title", "category", "content"],
            query_text=question,
            num_results=num_results,
        )
    except Exception as e:
        return [{"error": f"Vector Search unavailable: {type(e).__name__}: {e}"}]
    out = []
    rows = res.result.data_array if (res.result and res.result.data_array) else []
    for r in rows:
        out.append({"article_id": r[0], "title": r[1], "category": r[2], "content": r[3], "score": r[-1]})
    return _recent_articles(question, {o["article_id"] for o in out}) + out


_STOP = {"the", "and", "for", "with", "when", "during", "does", "not", "my", "on", "in", "of", "to", "a",
         "an", "is", "it", "i", "how", "do", "o", "a", "de", "da", "do", "e", "em", "no", "na", "com", "para",
         "não", "nao", "meu", "minha", "um", "uma", "erro", "error"}


def _words(text: str) -> set[str]:
    import re
    return {w for w in re.findall(r"[\w-]+", (text or "").lower()) if len(w) > 1 and w not in _STOP}


def _recent_articles(question: str, seen: set[str]) -> list[dict]:
    """Articles published by analysts at runtime (KB-RT-*) that the index has not picked up yet.

    The index syncs on demand (TRIGGERED), and the app's service principal cannot trigger the sync,
    so a just-published article would only become searchable at the next sync. To keep the learning
    loop immediate, runtime articles are also matched here by keyword overlap with the question."""
    try:
        rows = query(f"SELECT article_id, title, category, content, keywords FROM {FQ('kb_articles')} "
                     "WHERE article_id LIKE 'KB-RT-%' ORDER BY updated_at DESC LIMIT 50")
    except Exception:  # noqa: BLE001
        return []
    q = _words(question)
    found = []
    for r in rows:
        if r["article_id"] in seen:
            continue
        hits = q & _words(f"{r.get('title', '')} {r.get('keywords', '')}")
        if len(hits) >= 2:
            found.append({"article_id": r["article_id"], "title": r["title"], "category": r["category"],
                          "content": r["content"], "score": round(0.5 + 0.1 * len(hits), 2),
                          "source": "published by an analyst, not yet in the Vector Search index"})
    return found[:2]


# ---- Flywheel: human resolution + knowledge capture --------------------------
def resolve_by_human(ticket_id: str, resolution: str, analyst_id: str = "") -> dict:
    """The human analyst resolves an escalated ticket (closes it with the fix)."""
    tid = ticket_id.replace("'", "")
    execute(
        f"UPDATE {FQ('tickets')} SET status='resolved', resolution_source='analyst', "
        f"resolution_note={_esc(resolution)}, agent_processed=true, "
        f"updated_at=timestamp'{_now():%Y-%m-%d %H:%M:%S}' WHERE ticket_id='{tid}'"
    )
    log_action(tid, "human_resolve", "write", "resolved by the human analyst",
               {"analyst_id": analyst_id, "resolution": resolution[:300]})
    return {"ok": True, "ticket_id": tid, "status": "resolved"}


def add_kb_article(title: str, category: str, content: str, keywords: str = "", source_ticket: str = "") -> dict:
    """Publish a new knowledge-base article and trigger a Vector Search sync.

    The KB-RT- prefix marks articles created at runtime (the demo removes them on reset)."""
    aid = f"KB-RT-{uuid.uuid4().hex[:8]}"
    execute(
        f"INSERT INTO {FQ('kb_articles')} (article_id, title, category, content, keywords, updated_at) "
        f"VALUES ({_esc(aid)}, {_esc(title)}, {_esc(category)}, {_esc(content)}, {_esc(keywords)}, "
        f"timestamp'{_now():%Y-%m-%d %H:%M:%S}')"
    )
    # A CONTINUOUS index picks the change up within seconds; the explicit sync is only a nudge.
    sync = "ok"
    try:
        get_workspace_client().vector_search_indexes.sync_index(VS_INDEX)
    except Exception as e:  # noqa: BLE001
        sync = f"{type(e).__name__}: {e}"[:300]
    log_action(source_ticket or aid, "kb_capture", "write", "new article published to the knowledge base",
               {"article_id": aid, "title": title, "index_sync": sync})
    return {"ok": True, "article_id": aid, "title": title, "index_sync": sync}


def create_ticket(subject: str, description: str, subcategory: str = "general", priority: str = "P3",
                  requester_name: str = "", requester_email: str = "") -> dict:
    """Create a new IT ticket in the queue (status 'new'), ready for the agent to process.

    The INC-RT- prefix marks tickets created at runtime (the demo removes them on reset)."""
    nid = f"INC-RT-{uuid.uuid4().hex[:6].upper()}"
    execute(
        f"INSERT INTO {FQ('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
        f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
        f"agent_processed, created_at, updated_at) VALUES ("
        f"{_esc(nid)}, {_esc(subject)}, {_esc(description)}, 'IT', {_esc(subcategory or 'general')}, "
        f"{_esc(priority or 'P3')}, 'new', {_esc(requester_name)}, {_esc(requester_email)}, "
        f"NULL, NULL, NULL, FALSE, timestamp'{_now():%Y-%m-%d %H:%M:%S}', timestamp'{_now():%Y-%m-%d %H:%M:%S}')"
    )
    log_action(nid, "new_ticket", "write", "new ticket opened in the queue", {"subject": subject})
    return {"ok": True, "ticket_id": nid}


def spawn_similar_ticket(source_ticket_id: str) -> dict:
    """Create a new 'new' ticket with the same problem as an already resolved one.

    Used to demonstrate learning: once the human publishes the article, a new employee opens a
    similar ticket and the agent starts resolving it on its own."""
    src = get_ticket(source_ticket_id)
    if not src:
        return {"ok": False, "error": "source ticket not found"}
    nid = f"INC-RT-{uuid.uuid4().hex[:6].upper()}"
    subject = src.get("subject", "")
    execute(
        f"INSERT INTO {FQ('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
        f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
        f"agent_processed, created_at, updated_at) VALUES ("
        f"{_esc(nid)}, {_esc(subject)}, {_esc(src.get('description'))}, 'IT', {_esc(src.get('subcategory'))}, "
        f"{_esc(src.get('priority', 'P3'))}, 'new', {_esc(src.get('requester_name'))}, "
        f"{_esc(src.get('requester_email'))}, NULL, NULL, NULL, FALSE, "
        f"timestamp'{_now():%Y-%m-%d %H:%M:%S}', timestamp'{_now():%Y-%m-%d %H:%M:%S}')"
    )
    log_action(nid, "new_ticket", "write", f"new ticket similar to {source_ticket_id}",
               {"source": source_ticket_id})
    return {"ok": True, "ticket_id": nid}
