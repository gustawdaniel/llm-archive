# syntax=docker/dockerfile:1
# Etap 1: środowisko Pythona (uv); wszystkie zależności mają gotowe wheele,
# więc bez kompilatora i bez narzędzi systemowych w obrazie.
FROM python:3.12-slim-bookworm AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
# README.md jest wskazany jako readme pakietu w pyproject.toml
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

# Etap 2: obraz uruchomieniowy — Python, venv, kod.
FROM python:3.12-slim-bookworm
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY src/ src/
COPY db/ db/
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
RUN python -c "import src.service.api; print('app ok')"
EXPOSE 8080
CMD ["uvicorn", "src.service.api:app", "--host", "0.0.0.0", "--port", "8080"]
