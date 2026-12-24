# Autonomous IT Helpdesk Agent

A Databricks App where an agent takes over an IT ticket queue and works it on its own: it reads the ticket,
searches the knowledge base by similarity, replies to the requester by e-mail and closes the ticket. When no
article covers the problem, it escalates to the least busy analyst and posts an alert in Slack. Every step is
written to an audit table in Unity Catalog.

The point of the demo is the difference between a chatbot, which answers, and an agent, which acts inside the
system, and the audit trail that shows what it did. The UI imitates a ServiceNow queue.

Portuguese version: [README_pt.md](README_pt.md).

> All data is synthetic (fictional analysts, requesters, tickets and articles). E-mail and Slack are simulated:
> messages are stored in tables, nothing is sent to a real mailbox or channel.

## What it demonstrates

- **Tool calling loop**: a Claude model on Databricks Model Serving decides which of seven tools to call
  (search the knowledge base, check analyst load, resolve, reassign, e-mail, Slack).
- **Knowledge-base retrieval**: Vector Search over the articles, with a similarity decision (answer or escalate).
- **Governance**: every read and write is an `action_log` row in Unity Catalog.
- **Interoperability**: the same seven actions are exposed as an MCP server at `/mcp`.
- **Automation rate**: KPI at the top of the queue (AI-resolved / total resolved).

## Languages

The UI has an **EN | PT** selector in the header. English is the default. The choice is remembered in the browser,
and `?lang=pt` or `?lang=en` in the URL selects it directly. The selector changes the interface and the language in
which the agent writes to requesters and analysts. The queue and the knowledge base are seeded in English; they stay
in English in both modes.

## Architecture

| Component | Technology | Role |
|---|---|---|
| UI | Single HTML file served by FastAPI | Queue, knowledge base, Gmail/Slack sandbox, audit trail |
| Backend | FastAPI + uvicorn | REST API and MCP server on the same port |
| Agent | Claude on Databricks Model Serving (`LLM_ENDPOINT`) | Tool-calling loop |
| Search | Vector Search over `kb_articles` | Finds the article that answers the ticket |
| Data | Unity Catalog via a SQL warehouse | `tickets`, `analysts`, `kb_articles`, `sent_emails`, `slack_messages`, `action_log` |

## Repository layout

| Path | Contents |
|---|---|
| `app/app.py` | API, MCP mount and static frontend |
| `app/server/agent_runner.py` | Tool-calling loop against the model endpoint, with the reply language |
| `app/server/routes.py` | App endpoints, including the agent trigger |
| `app/server/servicenow_core.py` | Table access and Vector Search |
| `app/server/servicenow_server.py` | The seven tools exposed over MCP |
| `app/server/seed_data.py` | Synthetic analysts, knowledge base and queue |
| `app/server/demo_reset.py` | Resets the demo to its initial state |
| `app/setup.py` | Creates the schema and tables, loads the data, creates the index |
| `app/frontend/dist/index.html` | The whole UI (English and Portuguese strings) |
| `docs/demo-script.md` | Suggested 2-minute walkthrough |

## Run it

Requirements: a Databricks workspace with Unity Catalog, a SQL warehouse, a serving endpoint for a chat model
(the default is `databricks-claude-sonnet-5`), Vector Search, and the Databricks CLI configured with a profile.

```bash
# 1. Create the schema, tables, data and the Vector Search index.
#    Use a Vector Search endpoint that exists in your workspace.
cd app
python3 setup.py --profile <profile> --warehouse <warehouse-id> --vs-endpoint <vs-endpoint-name>

# 2. Create the app with the warehouse and the model endpoint as resources.
databricks apps create helpdesk-agente-autonomo -p <profile> --json '{"resources":[
  {"name":"sql-warehouse","sql_warehouse":{"id":"<warehouse-id>","permission":"CAN_USE"}},
  {"name":"llm","serving_endpoint":{"name":"databricks-claude-sonnet-5","permission":"CAN_QUERY"}}]}'

# 3. Upload the source and deploy. app.yaml reads the warehouse from the app resources.
databricks sync . /Workspace/Users/<you>/helpdesk-agente-autonomo/app -p <profile>
databricks apps deploy helpdesk-agente-autonomo \
  --source-code-path /Workspace/Users/<you>/helpdesk-agente-autonomo/app -p <profile>

# 4. Give the app's service principal access to the warehouse and the catalog.
#    Without this the app starts but the screen stays empty.
#    Get the client ID from: databricks apps get helpdesk-agente-autonomo -p <profile>
#    (field service_principal_client_id)
#    GRANT USE CATALOG ON CATALOG <catalog> TO `<sp-client-id>`;
#    GRANT USE SCHEMA, SELECT, MODIFY ON SCHEMA <catalog>.<schema> TO `<sp-client-id>`;
```

Locally, `DATABRICKS_PROFILE=<profile> WAREHOUSE_ID=<warehouse-id> uvicorn app:app --reload` from `app/`.

Between demo rounds, click **Reset demo** in the app (or run `setup.py` again).

## Known limitations

- **Knowledge-base updates from the UI.** When an analyst publishes a resolution, the article is written to the table
  and the app asks Vector Search to sync. The index syncs on demand, and the app's service principal is denied that
  sync even with MANAGE on the index and CAN_RUN on its pipeline; the app now reports the result in the audit trail
  (`index_sync`). So that the "learn from the analyst" loop works right away, `search_kb` also matches articles published at
  runtime (`KB-RT-*`) by keyword overlap until the next sync, run by the index owner (or switch the index to a
  continuous pipeline, at a higher cost).
- **Permissions.** The agent can close and reassign any ticket. There is no row-level security and no per-user
  identity. A real deployment should separate the roles that close tickets from those that reassign them.
- **Simulated channels.** E-mail and Slack are tables. Connecting them to real systems means replacing the
  functions in `servicenow_core.py` with API calls; the loop does not change.
- **Vector Search retention.** The source table keeps its Delta change history for 365 days (set by `setup.py`). If the
  index stops syncing with a retention error, recreate the index.

## License

Provided as an example for demonstrations. Adapt it to your data and governance before any real use.
