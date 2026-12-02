# MCP tool server (one endpoint per agent). Never published on the host.
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
WORKDIR /srv/mcp-server
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.13-slim
ENV PATH="/srv/mcp-server/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/mcp-server
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /srv/mcp-server/.venv .venv
COPY . .
USER app
EXPOSE 8100
CMD ["python", "-m", "server"]
