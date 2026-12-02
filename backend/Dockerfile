# Business API. Single uvicorn worker on purpose: the SSE event bus lives in process memory.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /srv/backend
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

FROM python:3.13-slim
ENV PATH="/srv/backend/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/backend
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /srv/backend/.venv .venv
COPY . .
USER app
EXPOSE 8000
# Behind a reverse proxy, uvicorn reads FORWARDED_ALLOW_IPS from the environment (comma-separated IPs
# or networks of the trusted proxy, default 127.0.0.1,::1) and then takes the client IP from
# X-Forwarded-For. Without it, every visitor shares the proxy's IP, hence the login and portal rate
# limits. Never "*" if port 8000 is reachable without the proxy: anyone could forge their IP.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
