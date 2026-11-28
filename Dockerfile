# syntax=docker/dockerfile:1

# Multi-stage build for the LendFlow API.
#
#   Lint/test gate:   docker build --target lint -t lendflow-api:lint .
#   Runtime image:    docker build -t lendflow-api:latest .
#
# The `lint` stage runs ruff, the formatter check, ty and pytest; a failure fails the build, so
# it doubles as a CI gate. The default (last) stage is a lean runtime image that carries only the
# application and its production dependencies, running as a non-root user.

# ---------------------------------------------------------------------------
# Builder: resolve and install dependencies into a self-contained virtualenv.
# The uv image is python:3.12-slim-bookworm plus uv, so the venv it builds runs
# unchanged on the python:3.12-slim-bookworm runtime below.
# ---------------------------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Install production dependencies first, from the lockfile only, so this layer is cached until
# the dependencies actually change.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

# Copy the source and install the project itself.
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---------------------------------------------------------------------------
# Lint/test gate: add dev dependencies and run the static checks and tests.
# Build this explicitly with `--target lint`; any failure stops the build.
# ---------------------------------------------------------------------------
FROM builder AS lint

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen

RUN uv run ruff check . \
    && uv run ruff format --check . \
    && uv run ty check \
    && uv run pytest -q

# ---------------------------------------------------------------------------
# Runtime: minimal image with just the app and the production virtualenv.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

# Which commit this image was built from. Without it, an image in the registry is a mystery the
# moment more than one has been pushed.
ARG GIT_SHA=unknown
ARG BUILD_TIME=unknown
LABEL org.opencontainers.image.title="lending-backend" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_TIME}"

# Run as an unprivileged user.
RUN useradd --create-home --uid 1000 app

WORKDIR /app

# The venv and the application, owned by the unprivileged user.
COPY --from=builder --chown=app:app /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=prod

USER app
EXPOSE 8000

# Liveness: the /health route returns 200 once the app is up.
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

# Serve with the FastAPI CLI (binds 0.0.0.0 by default in `run` mode).
CMD ["fastapi", "run", "lendflow/main.py", "--port", "8000"]
