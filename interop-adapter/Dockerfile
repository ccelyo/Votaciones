# syntax=docker/dockerfile:1
# Una imagen, dos procesos: `python run.py` (Adapter) y `python run.py registry` (registro
# externo simulado). El mock vive aquí solo para la demo del Prototipo 4.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM python:3.13-slim
RUN useradd --system --uid 10001 --home-dir /app interop
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY app ./app
COPY registry_mock ./registry_mock
COPY contracts ./contracts
COPY run.py ./
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1
USER interop
EXPOSE 8000 8443
CMD ["python", "run.py"]
