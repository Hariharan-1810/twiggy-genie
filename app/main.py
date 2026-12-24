"""The web application: one FastAPI app that serves everything."""

from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import router
from app.config import Settings, get_settings

app = FastAPI(title="Twiggy Genie")
app.include_router(router)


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


@app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """Say the app is alive and which version is running.

    Never touch the database here. An uptime monitor calls this every few minutes
    to keep the server awake, and that must not keep the database awake too.
    """
    return {"status": "ok", "commit": settings.render_git_commit}
