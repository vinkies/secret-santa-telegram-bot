# Multi-stage build for production
FROM python:3.13-slim as builder

# Set working directory
WORKDIR /app

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Copy dependency files
COPY pyproject.toml uv.lock ./

# Install locked dependencies without the application code
ENV UV_PYTHON_DOWNLOADS=0
RUN uv sync --locked --no-dev --no-install-project


# Final production image
FROM python:3.13-slim

# Set working directory
WORKDIR /app

# Install runtime dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd -m -u 1000 botuser && chown -R botuser:botuser /app

# Copy locked Python environment from builder
COPY --from=builder /app/.venv /app/.venv

# Copy application code
COPY --chown=botuser:botuser bot/ ./bot/
COPY --chown=botuser:botuser run.py .

# Switch to non-root user
USER botuser

# Set Python to run in unbuffered mode (better for logging)
ENV PYTHONUNBUFFERED=1
ENV PATH="/app/.venv/bin:$PATH"

# Run the bot
CMD ["python", "run.py"]
