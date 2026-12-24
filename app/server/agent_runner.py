"""In-process runner for the triage agent (behind the demo's 'Run agent' button).

Runs the same decision flow as the scheduled job, but inside the app (a background thread), which avoids
a job cold start: the demo is instant, the agent works the queue one ticket at a time, and the UI reflects
progress by polling /api/state.

The language of the agent's replies follows the language selected in the UI (en or pt). The prompt itself is
in English; only the user-facing messages (e-mails, Slack alerts, resolution notes) change language.
"""
from __future__ import annotations

import json
import os
import threading
import traceback

import requests

from . import servicenow_core as core
from .config import get_workspace_client

LLM_ENDPOINT = os.environ.get("LLM_ENDPOINT", "databricks-claude-sonnet-5")
MAX_TOOL_ITERATIONS = int(os.environ.get("MAX_TOOL_ITERATIONS", "10"))

SUPPORTED_LANGS = {"en": "English", "pt": "Brazilian Portuguese"}

_STATE = {"running": False, "last_summary": "", "error": ""}
_LOCK = threading.Lock()


# ---- Tools (bound to the core functions, also exposed over MCP) --------------
def _t_search_kb(question: str, num_results: int = 3) -> str:
    return json.dumps(core.search_kb(question, num_results), ensure_ascii=False, default=str)


def _t_get_analyst_load() -> str:
    return json.dumps(core.get_analyst_load(), ensure_ascii=False, default=str)


def _t_reply_and_resolve(ticket_id: str, message: str) -> str:
    return json.dumps(core.reply_and_resolve(ticket_id, message), ensure_ascii=False)


def _t_reassign(ticket_id: str, analyst_id: str, note: str) -> str:
    return json.dumps(core.reassign_ticket(ticket_id, analyst_id, note), ensure_ascii=False)


def _t_send_email(to_email: str, subject: str, body: str, ticket_id: str = "") -> str:
    return json.dumps(core.send_email(to_email, subject, body, ticket_id), ensure_ascii=False)


def _t_post_slack(channel: str, text: str, ticket_id: str = "") -> str:
    return json.dumps(core.post_slack(channel, text, ticket_id), ensure_ascii=False)


TOOLS = [
    ("search_kb", "Search the IT knowledge base (Vector Search) for the fix to a user's question.",
     {"type": "object", "properties": {
         "question": {"type": "string"}, "num_results": {"type": "integer", "default": 3}},
      "required": ["question"]}, _t_search_kb),
    ("get_analyst_load", "Current workload of the IT analysts, from least to most busy.",
     {"type": "object", "properties": {}, "required": []}, _t_get_analyst_load),
    ("reply_and_resolve", "Mark the ticket as resolved in ServiceNow with the fix note.",
     {"type": "object", "properties": {"ticket_id": {"type": "string"}, "message": {"type": "string"}},
      "required": ["ticket_id", "message"]}, _t_reply_and_resolve),
    ("reassign_ticket", "Reassign the ticket to an analyst (for example ANL-03) and set status to assigned.",
     {"type": "object", "properties": {
         "ticket_id": {"type": "string"}, "analyst_id": {"type": "string"}, "note": {"type": "string"}},
      "required": ["ticket_id", "analyst_id", "note"]}, _t_reassign),
    ("send_email", "Send an e-mail (Gmail, via MCP) to the requester or to an analyst.",
     {"type": "object", "properties": {
         "to_email": {"type": "string"}, "subject": {"type": "string"}, "body": {"type": "string"},
         "ticket_id": {"type": "string", "default": ""}},
      "required": ["to_email", "subject", "body"]}, _t_send_email),
    ("post_slack", "Post a Slack message (via MCP) to an analyst's handle (for example @dan.foster).",
     {"type": "object", "properties": {
         "channel": {"type": "string"}, "text": {"type": "string"}, "ticket_id": {"type": "string", "default": ""}},
      "required": ["channel", "text"]}, _t_post_slack),
]

_TOOL_SCHEMAS = [{"type": "function", "function": {"name": n, "description": d, "parameters": p}} for (n, d, p, _) in TOOLS]
_TOOL_FNS = {n: fn for (n, _, _, fn) in TOOLS}


SYSTEM_PROMPT = """You are the Autonomous IT Helpdesk Agent of the company. You work autonomously, but ALWAYS
within the guardrails below. Your mission is to triage ONE IT ticket at a time.

REQUIRED FLOW (follow the order):
1. Read the ticket (subject + description).
2. Call search_kb with the user's question to look for the fix in the knowledge base.
3. DECIDE whether any returned article really solves the problem:
   - IF YES (the article has the step-by-step fix):
     a) Call send_email to the requester's address with a clear, courteous reply that cites the article's
        steps. Subject: "Re: [ticket_id] <subject>".
     b) Call reply_and_resolve with a summary of the fix to record it and close the ticket.
   - IF NO (no article covers the problem, for example a system error, an integration, SAP, Power BI):
     a) Call get_analyst_load and pick the analyst with the FEWEST open tickets (the first in the list).
     b) Call reassign_ticket to that analyst_id, with a short note explaining why.
     c) Call send_email to the analyst's address announcing the ticket (ticket, subject, summary).
     d) Call post_slack to the analyst's slack_user_id with a short alert and the ticket number.
4. At the end, write a 2-3 sentence summary of what you did and why.

GUARDRAILS:
- Never invent a fix that is not in the knowledge base. If you find none, escalate.
- {LANGUAGE_RULE}
- One action at a time. Use the tools for real: do not describe an action, execute it."""

LANGUAGE_RULES = {
    "en": "Write every message to the requester and to the analysts in English, in a professional and courteous tone.",
    "pt": "Escreva todas as mensagens ao solicitante e aos analistas em português do Brasil, em tom profissional e cordial.",
}


def _system_prompt(lang: str) -> str:
    return SYSTEM_PROMPT.replace("{LANGUAGE_RULE}", LANGUAGE_RULES[lang])


# Newer reasoning models (Claude 5, for example) reject `temperature` with HTTP 400. Instead of keeping a
# list of models that ages, we discover it on the first call and remember it, so switching endpoints only
# means editing app.yaml.
_SEND_TEMPERATURE = True


def _chat_completion(messages: list, temperature: float = 0.1, max_tokens: int = 1500) -> dict:
    global _SEND_TEMPERATURE

    w = get_workspace_client()
    host = w.config.host.rstrip("/")
    headers = {"Content-Type": "application/json"}
    auth = w.config.authenticate()
    if not auth:
        raise RuntimeError("Authentication with the Databricks workspace failed")
    headers.update(auth)
    url = f"{host}/serving-endpoints/{LLM_ENDPOINT}/invocations"

    def _post(with_temperature: bool):
        payload = {"messages": messages, "tools": _TOOL_SCHEMAS, "tool_choice": "auto",
                   "max_tokens": max_tokens}
        if with_temperature:
            payload["temperature"] = temperature
        return requests.post(url, headers=headers, json=payload, timeout=120)

    resp = _post(_SEND_TEMPERATURE)
    if resp.status_code == 400 and "temperature" in resp.text.lower() and _SEND_TEMPERATURE:
        _SEND_TEMPERATURE = False
        resp = _post(False)

    if resp.status_code != 200:
        raise RuntimeError(f"LLM endpoint returned {resp.status_code}: {resp.text[:500]}")
    data = resp.json()
    if "choices" not in data or not data["choices"]:
        raise RuntimeError(f"Unexpected LLM response (no 'choices'): {json.dumps(data)[:500]}")
    return data


def _process_ticket(ticket: dict, lang: str) -> str:
    user_prompt = (
        f"Process this IT ticket:\n"
        f"- Number: {ticket['ticket_id']}\n"
        f"- Subject: {ticket['subject']}\n"
        f"- Description: {ticket['description']}\n"
        f"- Requester: {ticket['requester_name']} <{ticket['requester_email']}>\n"
        f"- Priority: {ticket.get('priority', 'P3')}\n"
    )
    messages = [{"role": "system", "content": _system_prompt(lang)}, {"role": "user", "content": user_prompt}]
    final_text = ""
    for _ in range(MAX_TOOL_ITERATIONS):
        resp = _chat_completion(messages)
        msg = resp["choices"][0]["message"]
        tool_calls = msg.get("tool_calls") or []
        am = {"role": "assistant", "content": msg.get("content") or ""}
        if tool_calls:
            am["tool_calls"] = [{"id": tc["id"], "type": "function",
                                 "function": {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}}
                                for tc in tool_calls]
        messages.append(am)
        if not tool_calls:
            final_text = msg.get("content") or ""
            break
        for tc in tool_calls:
            name = tc["function"]["name"]
            raw = tc["function"].get("arguments") or ""
            try:
                args = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                args = {}
            fn = _TOOL_FNS.get(name)
            try:
                result = fn(**args) if fn else json.dumps({"error": f"unknown tool: {name}"})
            except Exception as e:  # noqa: BLE001
                result = json.dumps({"error": f"{type(e).__name__}: {e}"})
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": str(result)[:8000]})
    return final_text


def _run_queue(lang: str):
    try:
        tickets = core.list_open_tickets()
        if not tickets:
            with _LOCK:
                _STATE["last_summary"] = "No pending tickets in the queue." if lang == "en" else "Nenhum chamado pendente na fila."
            return
        summaries = []
        for tk in tickets:
            try:
                summaries.append(_process_ticket(tk, lang))
            except Exception as e:  # noqa: BLE001
                err_msg = f"[error in {tk.get('ticket_id')}] {type(e).__name__}: {e}"
                summaries.append(err_msg)
                print(f"[agent_runner] {err_msg}\n{traceback.format_exc()[-1000:]}")
        with _LOCK:
            _STATE["last_summary"] = "\n\n".join(summaries)
            _STATE["error"] = ""
    except Exception as e:  # noqa: BLE001
        with _LOCK:
            _STATE["error"] = f"{type(e).__name__}: {e}"
            _STATE["last_summary"] = ""
        print(f"[agent_runner] Fatal error: {e}\n{traceback.format_exc()[-1500:]}")
    finally:
        with _LOCK:
            _STATE["running"] = False


def start(lang: str = "en") -> dict:
    """Start processing the queue in the background. Idempotent while it is running."""
    lang = lang if lang in SUPPORTED_LANGS else "en"
    with _LOCK:
        if _STATE["running"]:
            return {"ok": True, "already_running": True}
        _STATE["running"] = True
        _STATE["error"] = ""
    threading.Thread(target=_run_queue, args=(lang,), daemon=True).start()
    return {"ok": True, "started": True, "lang": lang}


def status() -> dict:
    with _LOCK:
        return dict(_STATE)
