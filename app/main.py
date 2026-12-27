"""The web application: one FastAPI app that serves everything."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mcp.server.transport_security import RequestBodyLimitMiddleware
from starlette.routing import Route

from app.api import router
from app.browser_rules import BrowserRules
from app.config import Settings, get_settings
from app.errors import NotFound, Refused
from app.genie.api import router as genie_router
from app.genie.backup import ModelWithBackup
from app.genie.model import GeminiModel
from app.mcp_server import create_mcp_app, mcp
from app.status import router as status_router

# Real requests are well under 1 KB. Without a limit, one request of 20 MB used more memory
# than our server has.
LARGEST_REQUEST = 64 * 1024

# Made by `npm run build` in web/.
WEB_PAGES = Path(__file__).parent.parent / "web" / "dist"

mcp_app = create_mcp_app()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Start the MCP server and the connections to the AI models with the app, and stop them too."""
    settings = get_settings()
    key = settings.gemini_api_key.get_secret_value()
    names = [name for name in (settings.genie_model, settings.genie_backup_model) if key and name]
    # Only the last one waits when it is busy. The one before it has a backup.
    models = [GeminiModel(key, name, waits_its_turn=name == names[-1]) for name in names]
    # Without a key there is no model, and without a backup's name only the main one.
    app.state.genie_model = (
        ModelWithBackup(*models) if len(models) == 2 else models[0] if models else None
    )
    async with mcp.session_manager.run():
        yield
    for model in models:
        await model.close()


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
app.add_middleware(RequestBodyLimitMiddleware, max_body_size=LARGEST_REQUEST)
app.add_middleware(BrowserRules)
app.include_router(router)
app.include_router(genie_router)
app.include_router(status_router)
app.router.routes.append(Route("/mcp", endpoint=mcp_app))
# Without the pages, everything else still works. GitHub runs the Python tests that way.
if WEB_PAGES.exists():
    app.frontend("/", directory=WEB_PAGES, fallback=None)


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
