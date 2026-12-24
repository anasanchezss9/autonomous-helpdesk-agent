"""Synthetic demo data: 3 IT analysts, a knowledge base and the ticket queue.

The queue is built on purpose so that:
  * some tickets HAVE an answer in the knowledge base (the agent resolves them on its own);
  * some do NOT (the agent escalates to the analyst with the lightest load);
  * the load is unbalanced across analysts (ANL-03 has the fewest, so escalations go there).

All names, e-mail addresses and text are fictional (example.com). Exposed as data structures
plus `build_insert_statements(catalog, schema)`.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

NOW = datetime.now(timezone.utc).replace(tzinfo=None)

# Requester used for the NEW tickets of the demo and for live-created tickets.
# Replies from the agent are written to the sandbox outbox (table), so this address is never contacted.
DEMO_REQUESTER_NAME = os.environ.get("DEMO_REQUESTER_NAME", "Demo User")
DEMO_REQUESTER_EMAIL = os.environ.get("DEMO_REQUESTER_EMAIL", "demo.user@example.com")


def _ago(minutes: int) -> str:
    return (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


# --- IT analysts --------------------------------------------------------------
ANALYSTS = [
    {
        "analyst_id": "ANL-01",
        "name": "Ben Adams",
        "email": "ben.adams@example.com",
        "slack_user_id": "@ben.adams",
        "specialties": "access, e-mail, user accounts",
        "active": True,
    },
    {
        # The presenter's analyst: during a live demo, the presenter resolves the escalated ticket.
        "analyst_id": "ANL-02",
        "name": "Jordan Lee",
        "email": "jordan.lee@example.com",
        "slack_user_id": "@jordan.lee",
        "specialties": "network, hardware, infrastructure",
        "active": True,
    },
    {
        "analyst_id": "ANL-03",
        "name": "Dan Foster",
        "email": "dan.foster@example.com",
        "slack_user_id": "@dan.foster",
        "specialties": "software, enterprise systems, ERP",
        "active": True,
    },
]


# --- Knowledge base (source of the Vector Search index) ----------------------
KB_ARTICLES = [
    {
        "article_id": "KB-001",
        "title": "Reset your network password and unlock your account",
        "category": "access",
        "keywords": "password, forgot password, account locked, unlock, reset, login",
        "content": (
            "To reset your network password: 1) Go to the self-service portal at https://password.example.com; "
            "2) Click 'Forgot my password'; 3) Enter your network username and confirm with the code sent to your "
            "work e-mail; 4) Set a new password of at least 10 characters, with one uppercase letter and one number. "
            "If the account was locked by failed attempts, it unlocks automatically after the reset. Access comes "
            "back within 5 minutes of the change."
        ),
    },
    {
        "article_id": "KB-002",
        "title": "Set up the corporate VPN on a new laptop",
        "category": "network",
        "keywords": "vpn, remote access, home office, connection, new laptop",
        "content": (
            "To set up the corporate VPN: 1) Open the GlobalConnect app (already installed on company laptops); "
            "2) In the server field enter vpn.example.com; 3) Sign in with your network username and password; "
            "4) Approve the notification in the MFA app on your phone. If GlobalConnect is not installed, download "
            "it from the Software Center (icon in the taskbar). The VPN is required to reach internal systems from "
            "outside the company network."
        ),
    },
    {
        "article_id": "KB-003",
        "title": "Printer does not print: diagnostic steps",
        "category": "hardware",
        "keywords": "printer, not printing, print queue, toner, paper",
        "content": (
            "If the printer does not print: 1) Check that it is switched on and connected to the network (green "
            "light); 2) Confirm there is paper and toner; 3) On Windows, open 'Devices and Printers', right-click the "
            "printer and choose 'See what is printing' - cancel stuck jobs; 4) Restart the print spooler. If the "
            "problem persists, note the asset tag on the front of the device to open a ticket with the vendor."
        ),
    },
    {
        "article_id": "KB-004",
        "title": "Install or update Microsoft Office",
        "category": "software",
        "keywords": "office, word, excel, install, update, license, m365",
        "content": (
            "To install Microsoft Office: 1) Open the Software Center from the taskbar; 2) Search for "
            "'Microsoft 365 Apps'; 3) Click Install - the installation is silent and takes about 15 minutes; "
            "4) When it finishes, open Word and sign in with your work e-mail to activate the license. Updates are "
            "applied automatically; to force one, go to File > Account > Update Options > Update Now."
        ),
    },
    {
        "article_id": "KB-005",
        "title": "Set up your Outlook account and signature",
        "category": "e-mail",
        "keywords": "outlook, email, signature, set up account, mailbox",
        "content": (
            "To set up your Outlook account: 1) Open Outlook; 2) It detects your work e-mail automatically - confirm "
            "and sign in with your network password; 3) For the default signature, go to File > Options > Mail > "
            "Signatures and paste the official template from the intranet (HR > Brand Identity). The mailbox syncs "
            "within 10 minutes."
        ),
    },
    {
        "article_id": "KB-006",
        "title": "Request access to a shared folder",
        "category": "access",
        "keywords": "shared folder, access, permission, drive, network, share",
        "content": (
            "To request access to a shared folder: 1) Go to the access portal at https://access.example.com; "
            "2) Choose 'Request folder access'; 3) Enter the folder path (for example \\\\files\\finance) and the "
            "reason; 4) The request goes to the manager who owns the folder for approval. Once approved, access is "
            "granted within 1 business day. Folders with sensitive data need additional approval from Information "
            "Security."
        ),
    },
    {
        "article_id": "KB-007",
        "title": "Corporate Wi-Fi is slow or disconnects",
        "category": "network",
        "keywords": "wifi, wi-fi, slow internet, no connection, wireless network",
        "content": (
            "If the corporate Wi-Fi is slow: 1) Connect to the 'Corp' network (do not use 'Guest'); 2) Forget the "
            "network and reconnect, entering the network password again; 3) Move closer to the access point; "
            "4) Restart the network adapter (Settings > Network > Wi-Fi > turn off and on). If the slowness affects "
            "the whole floor, it is probably an infrastructure incident - check the status dashboard before opening "
            "a ticket."
        ),
    },
    {
        "article_id": "KB-008",
        "title": "Microsoft Teams does not open or keeps freezing",
        "category": "software",
        "keywords": "teams, does not open, freezes, meeting, cache, update",
        "content": (
            "If Microsoft Teams does not open or freezes: 1) Quit Teams completely from the system tray; 2) Clear the "
            "cache by deleting the folder %appdata%\\Microsoft\\Teams; 3) Reopen Teams; 4) If it asks for an update, "
            "apply it. For meetings, test audio and video under Settings > Devices. If the problem persists, reinstall "
            "from the Software Center."
        ),
    },
]


# --- Ticket queue -------------------------------------------------------------
# PRE-ASSIGNED tickets (they create the load imbalance between analysts).
# ANL-01: 3 | ANL-02: 1 | ANL-03: 0  -> new escalations go to ANL-03.
_PREEXISTING = [
    ("INC0009001", "Error accessing the time-clock system", "access", "ANL-01"),
    ("INC0009002", "New network user request", "access", "ANL-01"),
    ("INC0009003", "Defective keyboard - replacement needed", "hardware", "ANL-01"),
    ("INC0009004", "Intermittent port on the distribution center switch", "network", "ANL-02"),
]

# NEW tickets the agent will process in this round.
# match_kb=True  -> the knowledge base has an answer -> the agent resolves and replies by e-mail
# match_kb=False -> no answer in the knowledge base -> the agent escalates to the least busy analyst
_NEW = [
    {
        "ticket_id": "INC0010001",
        "subject": "Forgot my password and my account is locked",
        "description": (
            "I tried to log in to my computer this morning and my account is locked. I think I mistyped my password "
            "several times. I need to unlock it and reset the password so I can get to work."
        ),
        "subcategory": "access",
        "priority": "P3",
        "match_kb": True,
    },
    {
        "ticket_id": "INC0010002",
        "subject": "Need to set up the VPN on my new laptop",
        "description": (
            "I got a new laptop and need to reach the internal systems from home. I don't know how to set up the "
            "VPN. How do I do it?"
        ),
        "subcategory": "network",
        "priority": "P3",
        "match_kb": True,
    },
    {
        "ticket_id": "INC0010003",
        "subject": "SAP billing returns error Z999 when issuing invoices",
        "description": (
            "When I issue an invoice in SAP, error Z999 appears - an ABAP dump in transaction VF01. The whole billing "
            "team has been affected since 8am and the month-end close is blocked. Urgent."
        ),
        "subcategory": "software",
        "priority": "P1",
        "match_kb": False,
    },
    {
        "ticket_id": "INC0010004",
        "subject": "Printer on floor 3 does not print",
        "description": (
            "The printer next to the meeting room on floor 3 is not printing. I sent the document and nothing comes "
            "out, but it is switched on."
        ),
        "subcategory": "hardware",
        "priority": "P4",
        "match_kb": True,
    },
    {
        "ticket_id": "INC0010005",
        "subject": "ERP integration with the carrier stopped syncing",
        "description": (
            "The integration that sends ERP orders to the carrier stopped running at 2am. No new orders have been "
            "transmitted since then and the yard is waiting for the shipping labels."
        ),
        "subcategory": "software",
        "priority": "P1",
        "match_kb": False,
    },
    {
        "ticket_id": "INC0010006",
        "subject": "How do I install Office on my computer?",
        "description": "I need Word and Excel to build a spreadsheet. How do I install Office?",
        "subcategory": "software",
        "priority": "P4",
        "match_kb": True,
    },
    {
        "ticket_id": "INC0010007",
        "subject": "I need access to the shared finance folder",
        "description": (
            "I joined the controllership team and need access to the shared finance folder on the network. How do I "
            "request that access?"
        ),
        "subcategory": "access",
        "priority": "P3",
        "match_kb": True,
    },
    {
        "ticket_id": "INC0010008",
        "subject": "Power BI sales dashboard does not match the ERP numbers",
        "description": (
            "The sales report in Power BI shows different revenue from the management system. Leadership uses this "
            "dashboard in tomorrow's meeting. I need to understand the gap."
        ),
        "subcategory": "software",
        "priority": "P2",
        "match_kb": False,
    },
]

# --- Ticket already ESCALATED to the presenter (ANL-02) ----------------------
# There is no knowledge-base article for this problem, so the ticket arrives already escalated to the
# human analyst. In the demo, the presenter resolves it live and publishes the learning; then a similar
# ticket (created live) is resolved by the agent itself.
# It is pre-assigned (status 'assigned') to ANL-02 so the demo is deterministic.
_ESCALATED = [
    {
        "ticket_id": "INC0010009",
        "subject": "Warehouse Zebra scanner fails with error X-45 during inventory sync",
        "description": (
            "The Zebra barcode scanner used in the warehouse fails with error X-45 every time I try to sync the "
            "inventory with the WMS. I restarted the device and it still happens. I cannot receive goods without it."
        ),
        "subcategory": "hardware",
        "priority": "P2",
        "requester_name": "Riley Chen",
        "requester_email": "riley.chen@example.com",
        "assigned_to": "ANL-02",
    },
]


def _sql_str(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    return "'" + str(v).replace("'", "''") + "'"


def build_insert_statements(catalog: str, schema: str) -> list[str]:
    """Return the seed SQL statements (idempotent: deletes the existing rows first)."""
    t = lambda name: f"{catalog}.{schema}.{name}"  # noqa: E731
    stmts: list[str] = []

    # Clear everything so the provisioning can be repeated
    for tbl in ("analysts", "kb_articles", "tickets", "action_log", "sent_emails", "slack_messages"):
        stmts.append(f"DELETE FROM {t(tbl)} WHERE 1=1")

    # Analysts
    for a in ANALYSTS:
        stmts.append(
            f"INSERT INTO {t('analysts')} (analyst_id, name, email, slack_user_id, specialties, active) "
            f"VALUES ({_sql_str(a['analyst_id'])}, {_sql_str(a['name'])}, {_sql_str(a['email'])}, "
            f"{_sql_str(a['slack_user_id'])}, {_sql_str(a['specialties'])}, {_sql_str(a['active'])})"
        )

    # Knowledge base
    for k in KB_ARTICLES:
        stmts.append(
            f"INSERT INTO {t('kb_articles')} (article_id, title, category, content, keywords, updated_at) "
            f"VALUES ({_sql_str(k['article_id'])}, {_sql_str(k['title'])}, {_sql_str(k['category'])}, "
            f"{_sql_str(k['content'])}, {_sql_str(k['keywords'])}, timestamp'{_ago(60*24*7)}')"
        )

    # Pre-assigned tickets (existing workload)
    for i, (tid, subj, sub, anl) in enumerate(_PREEXISTING):
        stmts.append(
            f"INSERT INTO {t('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
            f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
            f"agent_processed, created_at, updated_at) VALUES ("
            f"{_sql_str(tid)}, {_sql_str(subj)}, {_sql_str(subj)}, 'IT', {_sql_str(sub)}, 'P3', "
            f"'assigned', 'Internal User', 'internal.user@example.com', {_sql_str(anl)}, "
            f"NULL, NULL, TRUE, timestamp'{_ago(600 + i*30)}', timestamp'{_ago(500 + i*30)}')"
        )

    # New tickets to process
    for i, tk in enumerate(_NEW):
        stmts.append(
            f"INSERT INTO {t('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
            f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
            f"agent_processed, created_at, updated_at) VALUES ("
            f"{_sql_str(tk['ticket_id'])}, {_sql_str(tk['subject'])}, {_sql_str(tk['description'])}, 'IT', "
            f"{_sql_str(tk['subcategory'])}, {_sql_str(tk['priority'])}, 'new', "
            f"{_sql_str(DEMO_REQUESTER_NAME)}, {_sql_str(DEMO_REQUESTER_EMAIL)}, NULL, NULL, NULL, FALSE, "
            f"timestamp'{_ago(30 - i*2)}', timestamp'{_ago(30 - i*2)}')"
        )

    # Ticket escalated to the presenter (status 'assigned', no resolution yet).
    for tk in _ESCALATED:
        stmts.append(
            f"INSERT INTO {t('tickets')} (ticket_id, subject, description, category, subcategory, priority, "
            f"status, requester_name, requester_email, assigned_to, resolution_source, resolution_note, "
            f"agent_processed, created_at, updated_at) VALUES ("
            f"{_sql_str(tk['ticket_id'])}, {_sql_str(tk['subject'])}, {_sql_str(tk['description'])}, 'IT', "
            f"{_sql_str(tk['subcategory'])}, {_sql_str(tk['priority'])}, 'assigned', "
            f"{_sql_str(tk['requester_name'])}, {_sql_str(tk['requester_email'])}, {_sql_str(tk['assigned_to'])}, "
            f"NULL, NULL, TRUE, timestamp'{_ago(45)}', timestamp'{_ago(40)}')"
        )

    return stmts


if __name__ == "__main__":
    for s in build_insert_statements("field_toolbox_catalog", "it_helpdesk"):
        print(s + ";")
