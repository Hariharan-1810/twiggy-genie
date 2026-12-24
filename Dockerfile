FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /srv

# Install libraries first: this layer is reused until the lock file changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

COPY app ./app

# Run as a normal user, so a break-in doesn't get admin rights in the container.
RUN useradd --no-create-home genie
USER genie

# The host tells us which port to use through PORT.
CMD ["sh", "-c", "exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
