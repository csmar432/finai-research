# ─────────────────────────────────────────────────────────────────────────────
# Fed Data MCP Server
# 数据源：Federal Reserve Economic Data (FOMC/褐皮书/收益率曲线/联邦基金利率)
# ─────────────────────────────────────────────────────────────────────────────

FROM python:3.12-slim

WORKDIR /app

# Security: create non-root user
RUN groupadd --gid 1000 mcpuser \
    && useradd --uid 1000 --gid 1000 --shell /bin/bash --create-home mcpuser

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy server code and shared MCP helpers (build context: ./mcp_servers)
RUN mkdir -p /app/mcp_servers && touch /app/mcp_servers/__init__.py
COPY mcp_mock_helper.py /app/mcp_servers/mcp_mock_helper.py
COPY mcp_healthcheck.py /app/mcp_healthcheck.py
COPY user_fed_data/server.py .
COPY user_fed_data/SERVER_METADATA.json .
COPY user_fed_data/tools/ ./tools/

# Install Python dependencies (version-pinned)
RUN pip install --no-cache-dir --break-system-packages \
    mcp>=1.1.0 \
    requests>=2.31.0 \
    python-dotenv>=1.0.0

# Environment
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONFAULTHANDLER=1 \
    PYTHONPATH=/app

# Health check
HEALTHCHECK --interval=30s --timeout=15s --start-period=10s --retries=3 \
    CMD python /app/mcp_healthcheck.py --server-dir /app --timeout 10

# Labels
LABEL org.opencontainers.image.title="Fed Data MCP Server" \
      org.opencontainers.image.description="Federal Reserve Economic Data (FOMC/褐皮书/收益率曲线/联邦基金利率)" \
      org.opencontainers.image.source="https://github.com/csmar432/finai-research-workflow" \
      org.opencontainers.image.version="1.0.0" \
      finresearch.mcp.server="user_fed_data" \
      finresearch.mcp.api="API" \
      finresearch.mcp.apikey="none"

EXPOSE 8000

# Switch to non-root user
USER mcpuser

CMD ["python", "server.py"]
