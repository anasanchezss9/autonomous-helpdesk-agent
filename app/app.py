"""IT helpdesk demo with an autonomous agent: FastAPI entrypoint.

Mounts:
  * REST API under /api/*
  * MCP server (streamable HTTP) under /mcp (ServiceNow read/write tools + Gmail/Slack sandbox)
  * the static single-file UI (frontend/dist/index.html) at /

Local run (from the app/ folder):
    DATABRICKS_PROFILE=<profile> WAREHOUSE_ID=<warehouse-id> uvicorn app:app --reload
"""
from __future__ import annotations

import traceback
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from server.routes import router as api_router


# ---- Load the MCP sub-app (streamable HTTP) ----------------------------------
_MCP_ERR = ""


def _load_mcp_app():
    global _MCP_ERR
    try:
        from server.servicenow_server import build_mcp_app
        return build_mcp_app()
    except Exception:  # noqa: BLE001
        _MCP_ERR = traceback.format_exc()
        print(f"[mcp] not loaded:\n{_MCP_ERR}")
    return None


_MCP_APP = _load_mcp_app()
_MCP_OK = _MCP_APP is not None


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if _MCP_APP is not None and hasattr(_MCP_APP, "router"):
        lf = getattr(_MCP_APP.router, "lifespan_context", None)
        if lf:
            async with lf(_app):
                yield
                return
    yield


app = FastAPI(title="IT Helpdesk - Autonomous Agent (simulated ServiceNow)", version="0.2.0", lifespan=_lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(api_router)

if _MCP_APP is not None:
    app.mount("/mcp", _MCP_APP)

    from starlette.responses import RedirectResponse

    @app.api_route("/mcp", methods=["GET", "POST", "DELETE", "OPTIONS"])
    async def _mcp_no_slash():
        # 307 (not 302) keeps the method and body, so MCP POST requests are not turned into GET.
        return RedirectResponse(url="/mcp/", status_code=307)


@app.get("/healthz")
def healthz():
    return {"ok": True, "service": "helpdesk-autonomous-agent", "mcp_mounted": _MCP_OK}


@app.get("/api/mcp-diag")
def mcp_diag():
    return {"mcp_mounted": _MCP_OK, "error": _MCP_ERR}


# ---- Static frontend ---------------------------------------------------------
HERE = Path(__file__).parent.resolve()
FRONTEND_DIST = HERE / "frontend" / "dist"

if FRONTEND_DIST.exists():
    _assets_dir = FRONTEND_DIST / "assets"
    if _assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        if full_path.startswith(("api/", "mcp")) or full_path == "healthz":
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if full_path:
            candidate = (FRONTEND_DIST / full_path).resolve()
            try:
                candidate.relative_to(FRONTEND_DIST.resolve())
                if candidate.is_file():
                    return FileResponse(candidate)
            except ValueError:
                pass
        index = FRONTEND_DIST / "index.html"
        return FileResponse(index) if index.exists() else JSONResponse(
            {"detail": "frontend not built"}, status_code=503)
else:
    @app.get("/")
    def root():
        return {"ok": True, "message": "Frontend not found at frontend/dist/index.html."}
