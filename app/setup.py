"""Create the demo schema, load the queue and make sure the Vector Search index exists.

    python3 setup.py --profile <profile> --warehouse <warehouse-id>

Idempotent: recreates the transactional tables with the synthetic data from `server/seed_data.py` and,
if the index already exists, only triggers a sync.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState
from databricks.sdk.service.vectorsearch import (
    DeltaSyncVectorIndexSpecRequest,
    EmbeddingSourceColumn,
    PipelineType,
    VectorIndexType,
)

sys.path.insert(0, str(Path(__file__).parent / "server"))
import seed_data  # noqa: E402

TABLES = {
    "tickets": (
        "IT helpdesk ticket queue (simulated ServiceNow)",
        """ticket_id STRING COMMENT 'Ticket number, for example INC0010001',
        subject STRING COMMENT 'Ticket subject/title',
        description STRING COMMENT 'Detailed description of the problem reported by the user',
        category STRING COMMENT 'Ticket category: IT or Other',
        subcategory STRING COMMENT 'Subcategory: access, network, hardware, software, e-mail',
        priority STRING COMMENT 'Priority: P1, P2, P3, P4',
        status STRING COMMENT 'State: new, open, assigned, replied, resolved',
        requester_name STRING COMMENT 'Name of the person who opened the ticket',
        requester_email STRING COMMENT 'E-mail of the person who opened the ticket',
        assigned_to STRING COMMENT 'analyst_id of the responsible analyst (NULL if not assigned)',
        resolution_source STRING COMMENT 'How it was resolved: kb (agent), analyst (human) or NULL',
        resolution_note STRING COMMENT 'Reply/resolution note sent to the user',
        agent_processed BOOLEAN COMMENT 'Whether the autonomous agent has already processed this ticket',
        created_at TIMESTAMP COMMENT 'Opening date/time',
        updated_at TIMESTAMP COMMENT 'Last update date/time'""",
    ),
    "analysts": (
        "IT analysts who can receive escalated tickets",
        """analyst_id STRING COMMENT 'Unique analyst ID, for example ANL-01',
        name STRING COMMENT 'Full name of the IT analyst',
        email STRING COMMENT 'Work e-mail of the analyst',
        slack_user_id STRING COMMENT 'Slack handle/ID of the user',
        specialties STRING COMMENT 'Areas of expertise (for example network, access, hardware)',
        active BOOLEAN COMMENT 'Whether the analyst is available to receive tickets'""",
    ),
    "kb_articles": (
        "IT knowledge base - indexed in Vector Search for RAG",
        """article_id STRING COMMENT 'Unique article ID, for example KB-001',
        title STRING COMMENT 'Knowledge-base article title',
        category STRING COMMENT 'Category: access, network, hardware, software, e-mail',
        content STRING COMMENT 'Full article content with the step-by-step fix',
        keywords STRING COMMENT 'Comma-separated keywords',
        updated_at TIMESTAMP COMMENT 'Last update of the article'""",
    ),
    "sent_emails": (
        "E-mails sent by the agent (Gmail sandbox, exposed via MCP)",
        """email_id STRING COMMENT 'Sent e-mail ID',
        ticket_id STRING COMMENT 'Related ticket',
        to_email STRING COMMENT 'Recipient',
        subject STRING COMMENT 'E-mail subject',
        body STRING COMMENT 'E-mail body',
        sent_by STRING COMMENT 'Sender (agent)',
        created_at TIMESTAMP COMMENT 'Send timestamp'""",
    ),
    "slack_messages": (
        "Slack messages sent by the agent (sandbox, exposed via MCP)",
        """message_id STRING COMMENT 'Slack message ID',
        ticket_id STRING COMMENT 'Related ticket',
        channel STRING COMMENT 'Destination channel or user',
        text STRING COMMENT 'Message text',
        created_at TIMESTAMP COMMENT 'Send timestamp'""",
    ),
    "action_log": (
        "Audit trail of every action taken by the autonomous agent",
        """id STRING COMMENT 'Audit event ID',
        ticket_id STRING COMMENT 'Related ticket',
        step STRING COMMENT 'Agent step: read_queue, kb_search, email_reply, reassign, slack_notify, resolve',
        action_type STRING COMMENT 'Type: read or write',
        outcome STRING COMMENT 'Short summary of the step result',
        detail STRING COMMENT 'Detail as JSON (payload, destination, etc.)',
        actor STRING COMMENT 'Who performed it: agent or human',
        created_at TIMESTAMP COMMENT 'Event timestamp'""",
    ),
}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--profile", default="DEFAULT")
    p.add_argument("--warehouse", required=True, help="SQL warehouse ID")
    p.add_argument("--catalog", default="field_toolbox_catalog")
    p.add_argument("--schema", default="it_helpdesk")
    p.add_argument("--vs-endpoint", required=True, help="Vector Search endpoint name")
    a = p.parse_args()

    w = WorkspaceClient(profile=a.profile)
    fq = f"{a.catalog}.{a.schema}"

    def sql(stmt: str) -> None:
        r = w.statement_execution.execute_statement(warehouse_id=a.warehouse, statement=stmt, wait_timeout="50s")
        while r.status.state in (StatementState.PENDING, StatementState.RUNNING):
            time.sleep(2)
            r = w.statement_execution.get_statement(r.statement_id)
        if r.status.state != StatementState.SUCCEEDED:
            raise RuntimeError(f"{r.status.error.message if r.status.error else r.status.state}\n{stmt[:300]}")

    sql(f"CREATE SCHEMA IF NOT EXISTS {fq} COMMENT 'IT helpdesk demo with an autonomous agent (synthetic data)'")
    for name, (comment, columns) in TABLES.items():
        cdf = " TBLPROPERTIES (delta.enableChangeDataFeed = true)" if name == "kb_articles" else ""
        # kb_articles is not recreated: the Vector Search index is bound to it.
        verb = "CREATE TABLE IF NOT EXISTS" if name == "kb_articles" else "CREATE OR REPLACE TABLE"
        sql(f"{verb} {fq}.{name} ({columns}) COMMENT '{comment}'{cdf}")
    # The Vector Search sync needs the source table's change history. Keep it longer than the gap between
    # syncs, otherwise the index stops updating and has to be recreated.
    sql(f"ALTER TABLE {fq}.kb_articles SET TBLPROPERTIES ("
        "'delta.logRetentionDuration' = 'interval 365 days', "
        "'delta.deletedFileRetentionDuration' = 'interval 365 days')")
    for stmt in seed_data.build_insert_statements(a.catalog, a.schema):
        sql(stmt)
    print(f"tables loaded in {fq}")

    index_name = f"{fq}.kb_index"
    try:
        w.vector_search_indexes.get_index(index_name)
        w.vector_search_indexes.sync_index(index_name)
        print(f"index {index_name} already exists, sync triggered")
    except Exception:  # noqa: BLE001
        w.vector_search_indexes.create_index(
            name=index_name,
            endpoint_name=a.vs_endpoint,
            primary_key="article_id",
            index_type=VectorIndexType.DELTA_SYNC,
            delta_sync_index_spec=DeltaSyncVectorIndexSpecRequest(
                source_table=f"{fq}.kb_articles",
                pipeline_type=PipelineType.TRIGGERED,
                embedding_source_columns=[
                    EmbeddingSourceColumn(name="content", embedding_model_endpoint_name="databricks-gte-large-en")
                ],
            ),
        )
        print(f"index {index_name} created on endpoint {a.vs_endpoint}")


if __name__ == "__main__":
    main()
