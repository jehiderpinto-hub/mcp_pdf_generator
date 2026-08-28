from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastmcp import FastMCP

from .tools import load_tools
from .utils import header_store

mcp_server = FastMCP(name="pdf-generator-mcp")

STATIC_DIR = Path(__file__).parent / "../static"

load_tools(mcp_server)

# stateless_http=True: algunos clientes MCP (p.ej. Databricks Assistant) no
# envían el header mcp-session-id, lo que rompe el modo stateful con HTTP 400.
# También evita problemas cuando la App escala a varias réplicas.
mcp_app = mcp_server.http_app(stateless_http=True)

app = FastAPI(
    title="pdf-generator-mcp",
    description="Guarda PDFs en un volumen de databricks",
    version="0.1.0",
    lifespan=mcp_app.lifespan,
)


@app.get("/", include_in_schema=False)
async def serve_index():
    if STATIC_DIR.exists() and (STATIC_DIR / "index.html").exists():
        return FileResponse(STATIC_DIR / "index.html")
    return {"message": "pdf-generator-mcp MCP server is running", "status": "healthy"}


combined_app = FastAPI(
    title="pdf-generator-mcp",
    routes=[
        *mcp_app.routes,
        *app.routes,
    ],
    lifespan=mcp_app.lifespan,
)


@combined_app.middleware("http")
async def capture_headers(request: Request, call_next):
    # Guarda los headers del request (incluye x-forwarded-access-token del
    # usuario) para que utils.get_user_authenticated_workspace_client() los use.
    header_store.set(dict(request.headers))
    return await call_next(request)
