import os

import psycopg
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_engine, get_session


def test_session_can_query_the_database() -> None:
    for session in get_session():
        assert session.scalar(text("select 1")) == 1


def test_next_request_works_after_the_database_dropped_our_connection() -> None:
    # Neon goes to sleep when idle and closes connections we still hold.
    with Session(get_engine()) as before:
        connection_id = before.scalar(text("select pg_backend_pid()"))
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as admin:
        admin.execute("select pg_terminate_backend(%s)", [connection_id])

    with Session(get_engine()) as after:
        assert after.scalar(text("select 1")) == 1


def test_uncommitted_work_is_thrown_away() -> None:
    with Session(get_engine()) as first:
        first.execute(text("create table should_not_stay (id int)"))

    with Session(get_engine()) as second:
        assert second.scalar(text("select to_regclass('should_not_stay')")) is None
