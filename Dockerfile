# Zero-dependency stdio MCP server image for ai-teams (Glama & Docker compatible).
FROM python:3.12-slim

LABEL org.opencontainers.image.title="ai-teams" \
      org.opencontainers.image.description="Zero-dependency MCP server for cross-vendor blind code review, rate-limit failover, and session handoffs." \
      org.opencontainers.image.source="https://github.com/risingsunabc-byte/ai-teams" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="2.5.2"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CLAUDE_STRICT_MCP_CONFIG=1

# git is used by claude_runner.py for non-invasive GIT_INDEX_FILE checkpoints and handoffs.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -r -m -u 10001 -s /sbin/nologin mcp \
    && mkdir -p /app/.agents/plugins/claude-executor \
    && chown -R mcp:mcp /app

WORKDIR /app

COPY --chown=mcp:mcp .agents/plugins/claude-executor/mcp_server.py \
    .agents/plugins/claude-executor/claude_runner.py \
    .agents/plugins/claude-executor/agy_runner.py \
    .agents/plugins/claude-executor/plugin.json \
    .agents/plugins/claude-executor/mcp_config.json \
    /app/.agents/plugins/claude-executor/
COPY --chown=mcp:mcp LICENSE README.md /app/

USER mcp

CMD ["python3", "-B", "/app/.agents/plugins/claude-executor/mcp_server.py"]
