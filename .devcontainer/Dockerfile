FROM python:3.12-slim

# Install system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    git curl build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace

# Copy Hatchling force-included paths and package sources before editable install
# so build failures surface loudly instead of being masked.
COPY pyproject.toml requirements.txt README.md .env.example ./
COPY config/ ./config/
COPY templates/ ./templates/
COPY knowledge/ ./knowledge/
COPY mcp_servers/ ./mcp_servers/
COPY scripts/ ./scripts/
RUN pip install --no-cache-dir -e ".[all]"

COPY . .

ENV PYTHONPATH=/workspace
ENV PIPELINE_ENV=codespaces
