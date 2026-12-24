from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

ENV_EXAMPLE = Path(__file__).parent.parent / ".env.example"


def load(env_file: Path | None = None) -> Settings:
    """Load settings without reading the developer's real .env file."""
    return Settings(_env_file=env_file)


def test_commit_is_local_when_not_deployed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)

    assert load().render_git_commit == "local"


def test_commit_comes_from_the_host_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123")

    assert load().render_git_commit == "abc123"


def test_unknown_names_in_env_file_do_not_stop_the_app(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("SOMETHING_ELSE=1\nRENDER_GIT_COMMIT=from-file\n", encoding="utf-8")

    assert load(env_file).render_git_commit == "from-file"


def test_every_setting_is_listed_in_env_example() -> None:
    example = ENV_EXAMPLE.read_text(encoding="utf-8")

    missing = [name.upper() for name in Settings.model_fields if name.upper() not in example]

    assert missing == []


def test_app_refuses_to_start_without_a_database_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL")

    with pytest.raises(ValidationError, match="database_url"):
        load()


def test_printing_the_settings_hides_the_database_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://me:top-secret@db/x")

    assert "top-secret" not in repr(load())
