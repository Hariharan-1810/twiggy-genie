"""Is everything working? For the status page, so nobody has to guess."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.genie import usage
from app.models import Dish
from app.rate_limit import limit

router = APIRouter(prefix="/api")


class StatusOut(BaseModel):
    version: str
    database: bool
    dishes: int
    genie: bool
    genie_answers_left: int  # requests to the AI models, for everyone, in 24 hours


@router.get("/status", dependencies=[limit("status", 30)])
def status(request: Request, session: Annotated[Session, Depends(get_session)]) -> StatusOut:
    try:
        dishes = session.scalar(select(func.count()).select_from(Dish)) or 0
        left = usage.answers_left(session)
        database = True
    except SQLAlchemyError:
        dishes, left, database = 0, 0, False
    return StatusOut(
        version=get_settings().render_git_commit[:7],
        database=database,
        dishes=dishes,
        genie=database and left > 0 and request.app.state.genie_model is not None,
        genie_answers_left=left,
    )
