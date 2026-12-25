# Step 1: build the web pages. Node stays out of the final image.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

# Step 2: the app.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/srv/.venv/bin:$PATH"

WORKDIR /srv

# Install libraries first: this layer is reused until the lock file changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

COPY migrations ./migrations
COPY app ./app
COPY --from=web /web/dist ./web/dist

# Run as a normal user, so a break-in doesn't get admin rights in the container.
RUN useradd --no-create-home genie
USER genie

# Update the database tables first. If that fails, the app doesn't start,
# so Render keeps the previous version running.
# The host tells us which port to use through PORT. On a new deploy, open answers get
# up to 20 seconds. One that still needs a tool may end with an error.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 20"]
