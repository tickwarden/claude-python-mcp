# Claude Python MCP Server
FROM python:3.12-slim

WORKDIR /app

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install the package
COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN pip install --no-cache-dir .

# Runtime
ENV HOST=0.0.0.0
ENV PORT=8000
ENV WORK_ROOT=/data/sessions
ENV REQUIRE_AUTH=false
ENV USE_DOCKER=false

VOLUME /data

EXPOSE 8000

CMD ["claude-python-mcp"]
