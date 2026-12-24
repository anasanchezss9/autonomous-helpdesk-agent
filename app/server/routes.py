"""REST routes for the helpdesk UI: simulated ServiceNow, Gmail/Slack sandbox and the agent trigger."""
from __future__ import annotations

from fastapi import APIRouter, Body

from . import seed_data, servicenow_core as core, store
from .config import AGENT_JOB_ID, get_workspace_client

router = APIRouter(prefix="/api")


@router.get("/state")
def state():
    """Full snapshot for the UI (one call, simple polling)."""
    return {
        "tickets": store.tickets(),
        "analysts": store.analysts(),
        "emails": store.emails(),
        "slack": store.slack_messages(),
        "audit": store.action_log(),
        "kb": store.kb_articles(),
    }


@router.get("/tickets")
def tickets():
    return store.tickets()


@router.get("/analysts")
def analysts():
    return store.analysts()


@router.get("/kb")
def kb():
    return store.kb_articles()


@router.get("/emails")
def emails():
    return store.emails()


@router.get("/slack")
def slack():
    return store.slack_messages()


@router.get("/audit")
def audit():
    return store.action_log()


@router.post("/agent/run")
def run_agent(mode: str = "inline", lang: str = "en"):
    """Trigger the agent on the queue.

    * mode=inline (default): runs in-process in the background, instant, ideal for a live demo.
    * mode=job: triggers the scheduled 'always-on' Job (agents/driver_job.py), the production narrative.
    * lang: language of the agent's replies to requesters and analysts ("en" or "pt").
    """
    if mode == "job":
        if not AGENT_JOB_ID:
            return {"ok": False, "error": "AGENT_JOB_ID is not configured"}
        w = get_workspace_client()
        run = w.jobs.run_now(job_id=int(AGENT_JOB_ID))
        return {"ok": True, "mode": "job", "run_id": run.run_id}

    from . import agent_runner

    return {"mode": "inline", **agent_runner.start(lang)}


@router.get("/agent/status")
def agent_status():
    from . import agent_runner

    return agent_runner.status()


@router.post("/ticket/resolve-human")
def resolve_human(payload: dict = Body(...)):
    """The human analyst resolves the escalated ticket and (optionally) publishes the learning to the
    knowledge base, closing the agent's loop."""
    import traceback

    ticket_id = (payload.get("ticket_id") or "").strip()
    resolution = (payload.get("resolution") or "").strip()
    if not ticket_id or not resolution:
        return {"ok": False, "error": "ticket_id and resolution are required"}
    try:
        t = core.get_ticket(ticket_id)
        if not t:
            return {"ok": False, "error": "ticket not found"}

        # 1) Reply to the requester by e-mail
        core.send_email(
            to_email=t.get("requester_email", ""),
            subject=f"Re: [{ticket_id}] {t.get('subject', '')}",
            body=resolution,
            ticket_id=ticket_id,
        )
        # 2) Close the ticket (resolved by the human analyst)
        core.resolve_by_human(ticket_id, resolution, analyst_id=payload.get("analyst_id", ""))

        # 3) (optional) Publish the learning to the knowledge base
        kb = None
        if payload.get("publish_kb"):
            kb = core.add_kb_article(
                title=(payload.get("kb_title") or t.get("subject", "")).strip(),
                category=(payload.get("kb_category") or t.get("subcategory") or "general").strip(),
                content=resolution,
                keywords=payload.get("kb_keywords", ""),
                source_ticket=ticket_id,
            )
        return {"ok": True, "ticket_id": ticket_id, "kb": kb}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}


@router.post("/demo/reset")
def demo_reset():
    """Reset the demo to its initial state (queue, e-mails, Slack, audit trail and runtime articles)."""
    import traceback

    try:
        from . import demo_reset as dr

        return dr.reset()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}


@router.post("/ticket/spawn-similar")
def spawn_similar(payload: dict = Body(...)):
    """Create a new ticket with the same problem (to demonstrate that the agent has already learned it)."""
    import traceback

    ticket_id = (payload.get("ticket_id") or "").strip()
    if not ticket_id:
        return {"ok": False, "error": "ticket_id is required"}
    try:
        return core.spawn_similar_ticket(ticket_id)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}


@router.post("/ticket/create")
def create_ticket(payload: dict = Body(...)):
    """Open a new IT ticket in the queue (shows ticket creation live)."""
    import traceback

    subject = (payload.get("subject") or "").strip()
    description = (payload.get("description") or "").strip()
    if not subject or not description:
        return {"ok": False, "error": "subject and description are required"}
    try:
        return core.create_ticket(
            subject=subject,
            description=description,
            subcategory=(payload.get("subcategory") or "general").strip(),
            priority=(payload.get("priority") or "P3").strip(),
            requester_name=(payload.get("requester_name") or seed_data.DEMO_REQUESTER_NAME).strip(),
            requester_email=(payload.get("requester_email") or seed_data.DEMO_REQUESTER_EMAIL).strip(),
        )
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
