"""Reset the demo to its initial state (the app's 'Reset demo' button).

Resets ONLY the transactional data to the initial state (same logic as setup.py, executed inside the app
through servicenow_core.execute):
  * the ticket queue goes back to the initial 'new' / 'assigned' state;
  * e-mails, Slack messages and the audit trail are cleared;
  * articles published at runtime by the flywheel (KB-RT-%) are removed; the original knowledge base is kept.
"""
from __future__ import annotations

from . import seed_data
from . import servicenow_core as core


def _fq(name: str) -> str:
    return f"{core.CATALOG}.{core.SCHEMA}.{name}"


def _statements() -> list[str]:
    _s = seed_data._sql_str
    _ago = seed_data._ago
    stmts: list[str] = []

    # Clear transactional tables
    for tbl in ("tickets", "action_log", "sent_emails", "slack_messages"):
        stmts.append(f"DELETE FROM {_fq(tbl)} WHERE 1=1")
    # Remove articles published at runtime by the flywheel (the original knowledge base stays intact).
    stmts.append(f"DELETE FROM {_fq('kb_articles')} WHERE article_id LIKE 'KB-RT-%'")

    # Pre-assigned tickets (existing workload)
    for i, (tid, subj, sub, anl) in enumerate(seed_data._PREEXISTING):
        stmts.append(
            f"INSERT INTO {_fq('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
            f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
            f"agent_processed, created_at, updated_at) VALUES ("
            f"{_s(tid)}, {_s(subj)}, {_s(subj)}, 'IT', {_s(sub)}, 'P3', "
            f"'assigned', 'Internal User', 'internal.user@example.com', {_s(anl)}, "
            f"NULL, NULL, TRUE, timestamp'{_ago(600 + i*30)}', timestamp'{_ago(500 + i*30)}')"
        )

    # New tickets to process
    for i, tk in enumerate(seed_data._NEW):
        stmts.append(
            f"INSERT INTO {_fq('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
            f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
            f"agent_processed, created_at, updated_at) VALUES ("
            f"{_s(tk['ticket_id'])}, {_s(tk['subject'])}, {_s(tk['description'])}, 'IT', "
            f"{_s(tk['subcategory'])}, {_s(tk['priority'])}, 'new', "
            f"{_s(seed_data.DEMO_REQUESTER_NAME)}, {_s(seed_data.DEMO_REQUESTER_EMAIL)}, NULL, NULL, NULL, FALSE, "
            f"timestamp'{_ago(30 - i*2)}', timestamp'{_ago(30 - i*2)}')"
        )

    # Ticket escalated to the presenter (ANL-02).
    for tk in seed_data._ESCALATED:
        stmts.append(
            f"INSERT INTO {_fq('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
            f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
            f"agent_processed, created_at, updated_at) VALUES ("
            f"{_s(tk['ticket_id'])}, {_s(tk['subject'])}, {_s(tk['description'])}, 'IT', "
            f"{_s(tk['subcategory'])}, {_s(tk['priority'])}, 'assigned', "
            f"{_s(tk['requester_name'])}, {_s(tk['requester_email'])}, {_s(tk['assigned_to'])}, "
            f"NULL, NULL, TRUE, timestamp'{_ago(45)}', timestamp'{_ago(40)}')"
        )
    return stmts


def reset() -> dict:
    stmts = _statements()
    for s in stmts:
        core.execute(s)
    return {"ok": True, "statements": len(stmts)}


# Alias kept for compatibility (the route calls reset(); infra jobs may call run()).
run = reset
