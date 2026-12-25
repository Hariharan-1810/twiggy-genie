"""The web application: one FastAPI app that serves everything."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mcp.server.transport_security import RequestBodyLimitMiddleware
from starlette.routing import Route

from app.api import router
from app.config import Settings, get_settings
from app.errors import NotFound, Refused
from app.mcp_server import create_mcp_app, mcp

# Real requests are well under 1 KB. Without a limit, one request of 20 MB used more memory
# than our server has.
LARGEST_REQUEST = 64 * 1024

mcp_app = create_mcp_app()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Start the MCP server together with the app, and stop it with the app."""
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.add_middleware(RequestBodyLimitMiddleware, max_body_size=LARGEST_REQUEST)
app.include_router(router)
app.router.routes.append(Route("/mcp", endpoint=mcp_app))


@app.exception_handler(RequestValidationError)
def explain_bad_input(request: Request, error: RequestValidationError) -> JSONResponse:
    """Say which field is wrong and why.

    The standard answer also repeats what was sent, which could be a password.
    """
    problems = [
        {
            "field": ".".join(str(part) for part in problem["loc"][1:]) or "body",
            "message": problem["msg"].removeprefix("Value error, "),
        }
        for problem in error.errors()
    ]
    return JSONResponse({"detail": problems}, status_code=422)


@app.exception_handler(NotFound)
def not_found(request: Request, error: NotFound) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.exception_handler(Refused)
def refused(request: Request, error: Refused) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """Say the app is alive and which version is running.

    Never touch the database here. An uptime monitor calls this every few minutes
    to keep the server awake, and that must not keep the database awake too.
    """
    return {"status": "ok", "commit": settings.render_git_commit}
