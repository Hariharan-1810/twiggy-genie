"""The web application: one FastAPI app that serves everything."""

from typing import Annotated

from fastapi import Depends, FastAPI

from app.config import Settings, get_settings

app = FastAPI(title="Twiggy Genie")


@app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def healthz(settings: Annotated[Settings, Depends(get_settings)]) -> dict[str, str]:
    """Say the app is alive and which version is running.

    Never touch the database here. An uptime monitor calls this every few minutes
    to keep the server awake, and that must not keep the database awake too.
    """
    return {"status": "ok", "commit": settings.render_git_commit}
