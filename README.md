# IT helpdesk tickets solved by an agent, with an audit trail

An IT queue fills with the same questions: how to install Office, how to set up the VPN, access to a shared folder.
Each one waits for an analyst, and the urgent ones wait behind them. The cost is the time between the request and the
answer, and the analysts' day spent on questions that a knowledge base already answers.

This build puts an agent in the queue. It reads the ticket, searches the knowledge base by similarity, replies to the
requester by e-mail and closes the ticket when an article covers the problem. When none does, it escalates to the least
busy analyst and posts an alert in Slack. When the analyst publishes the fix as an article, the next similar ticket is
answered from it. Every step is written to an audit table: a chatbot answers, an agent acts in the system and leaves a
trail, and that trail is what the demo shows.

Everything runs on synthetic data: the analysts, the requesters, the tickets and the articles are fictitious, and
e-mail and Slack are simulated as tables. Nothing reaches a real mailbox or channel.

> **Languages.** The UI has an **EN | PT** selector in the header, and English is the default. The choice is remembered
> in the browser, and `?lang=pt` or `?lang=en` in the URL selects it directly. The selector changes the interface and
> the language in which the agent writes to requesters and analysts. The queue and the knowledge base are seeded in
> English and stay in English in both modes, because they are the demo's data. The Portuguese README is
> [README_pt.md](README_pt.md).

Two and a half minutes of the app ([video, MP4](docs/media/helpdesk-agente-autonomo-en.mp4)): the queue, a new ticket
that the agent answers from the knowledge base, an escalation to the least busy analyst, the analyst's article that the
next similar ticket uses, and the audit trail. The same seven actions are then shown over MCP.

## What it shows

The demo has no performance figures that stay fixed: the queue and the counters return to their starting state with
**Reset demo**. These are the steps of the video, and what each one proves.

| Step | What it shows |
|---|---|
| The queue | Thirteen tickets at four priorities (P1 to P4), the open count and the automation rate |
| The knowledge base | Eight articles, searched by similarity to the ticket |
| The agent answers | A ticket resolved from an article, with the reply sent to the requester |
| The escalation | No article covers it: the ticket goes to the least busy analyst, and an alert is posted in Slack |
| The new article | The analyst's fix is published, and the next similar ticket is resolved from it at once |
| The audit trail | Every read and write, as a row that can be read back |

## Architecture

![Architecture: the IT analyst, the requester and an optional MCP client, the Databricks App with the UI and API, the agent loop and the action log, Model Serving, Vector Search, the SQL warehouse and the Unity Catalog tables](docs/img/arquitetura.svg)

- The app is one Databricks App: FastAPI and uvicorn serve the single-file UI, the REST API and the MCP server at `/mcp`,
  on the same port.
- The agent loop calls a Claude endpoint on Model Serving. The model decides which of the seven tools to call on each
  step: searching the knowledge base, checking the analysts' load, replying and resolving, reassigning, e-mailing and
  posting to Slack.
- Vector Search indexes the `kb_articles` table. The search answers the ticket from an article, or the agent escalates.
- Every table is in Unity Catalog and is reached through a SQL warehouse: `tickets`, `analysts`, `kb_articles`,
  `sent_emails`, `slack_messages` and `action_log`. The app's service principal gets the grants listed in the setup steps.

## The app

**Queue.** The tickets by priority, the status counters and the automation rate, with the analysts' load on the left.

![Queue with the counters, the resolution split between the agent and the team, and the tickets by status](docs/img/01-fila-en.png)

**Knowledge base.** The articles the agent searches by similarity to each ticket.

![Knowledge base with its articles](docs/img/02-base-conhecimento-en.png)

**A ticket.** A ticket opens in a side panel with its number, priority, text and requester, which is a fictitious user.

![Ticket in the side panel: INC0010005, ERP integration with the carrier stopped syncing](docs/img/03-chamado-escalado-en.png)

## How to run

Requirements: a Databricks workspace with Unity Catalog, a SQL warehouse, a serving endpoint for a chat model (the default
is `databricks-claude-sonnet-5`), Vector Search, and the Databricks CLI configured with a profile.

```bash
# 1. Create the schema, the tables, the data and the Vector Search index.
#    Use a Vector Search endpoint that exists in your workspace.
cd app
python3 setup.py --profile <profile> --warehouse <warehouse-id> --vs-endpoint <vs-endpoint-name>

# 2. Create the app with the warehouse and the model endpoint as resources.
databricks apps create helpdesk-agente-autonomo -p <profile> --json '{"resources":[
  {"name":"sql-warehouse","sql_warehouse":{"id":"<warehouse-id>","permission":"CAN_USE"}},
  {"name":"llm","serving_endpoint":{"name":"databricks-claude-sonnet-5","permission":"CAN_QUERY"}}]}'

# 3. Upload the source and deploy. app.yaml reads the warehouse from the app resources.
databricks sync . /Workspace/Shared/helpdesk-agente-autonomo/app -p <profile>
databricks apps deploy helpdesk-agente-autonomo \
  --source-code-path /Workspace/Shared/helpdesk-agente-autonomo/app -p <profile>

# 4. Give the app's service principal access to the warehouse and the catalog.
#    Without this the app starts but the screen stays empty.
#    Get the client ID from: databricks apps get helpdesk-agente-autonomo -p <profile>
#    (field service_principal_client_id)
#    GRANT USE CATALOG ON CATALOG <catalog> TO `<sp-client-id>`;
#    GRANT USE SCHEMA, SELECT, MODIFY ON SCHEMA <catalog>.<schema> TO `<sp-client-id>`;
```

Locally, `DATABRICKS_PROFILE=<profile> WAREHOUSE_ID=<warehouse-id> uvicorn app:app --reload` from `app/`. Between demo
rounds, click **Reset demo** in the app, or run `setup.py` again.

## How it was built

The app is built around one loop: the model reads the ticket and chooses a tool, the app runs it against the tables,
and the result goes back to the model until the ticket is answered or escalated. These are the decisions and traps
that shaped it:

- **The channels are tables.** E-mail and Slack are `sent_emails` and `slack_messages`. To connect real systems, replace
  the functions in `servicenow_core.py` with API calls; the loop does not change.
- **Some model endpoints reject `temperature`.** The chat call retries without it when the endpoint refuses the parameter.
- **Publishing an article is searchable at once.** The knowledge base is synced on demand, but the app's service
  principal is denied that sync even with MANAGE on the index. Until the next sync, `search_kb` also matches articles
  published at runtime (`KB-RT-*`) by keyword overlap, so the "learn from the analyst" loop works in the demo.
- **Vector Search keeps history for 365 days.** `setup.py` sets the Delta change history of the source table, because
  an index that falls behind that retention stops syncing with an error and has to be recreated.
- **The agent's reply follows the language chosen in the header.** The queue and the articles are in English in both
  modes.

## Caveats

- Example for demonstrations. Adapt it to your data and your governance before any real use.
- The agent can close and reassign any ticket. There is no row-level security and no identity per user; a real
  deployment should separate the roles that close tickets from those that reassign them.
- E-mail and Slack are tables, not real channels.
- The index depends on the retention above. If it stops syncing, recreate it.
