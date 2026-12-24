"""Configuration and authentication (local profile vs the Databricks Apps service principal)."""
from __future__ import annotations

import os
from functools import lru_cache

IS_DATABRICKS_APP = bool(os.environ.get("DATABRICKS_APP_NAME"))

CATALOG = os.environ.get("CATALOG", "field_toolbox_catalog")
SCHEMA = os.environ.get("SCHEMA", "it_helpdesk")
# Set by app.yaml (valueFrom: sql-warehouse) when deployed; set it yourself when running locally.
WAREHOUSE_ID = os.environ.get("WAREHOUSE_ID", "")
LOCAL_PROFILE = os.environ.get("DATABRICKS_PROFILE", "DEFAULT")

AGENT_JOB_ID = os.environ.get("AGENT_JOB_ID", "")


@lru_cache(maxsize=1)
def get_workspace_client():
    from databricks.sdk import WorkspaceClient

    if IS_DATABRICKS_APP:
        return WorkspaceClient()
    return WorkspaceClient(profile=LOCAL_PROFILE)


def get_workspace_host() -> str:
    if IS_DATABRICKS_APP:
        host = os.environ.get("DATABRICKS_HOST", "").strip()
        if host and not host.startswith("http"):
            host = f"https://{host}"
        return host
    return get_workspace_client().config.host


def get_oauth_token() -> str:
    """Return a bearer token for SQL connections."""
    w = get_workspace_client()
    if w.config.token:
        return w.config.token
    hdr = w.config.authenticate()
    if not hdr:
        raise RuntimeError("Could not get an authentication token for the workspace")
    auth_value = hdr.get("Authorization", "")
    if auth_value.startswith("Bearer "):
        return auth_value[7:]
    return auth_value
