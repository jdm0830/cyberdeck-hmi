FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="CyberDeckOS Dev"
LABEL org.opencontainers.image.description="Development container for CyberDeckOS TUI"

# Install system dependencies for Textual and terminal emulation
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    build-essential \
    libgpm-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy dependency definitions first (cache layer)
COPY pyproject.toml README.md ./

# Install project dependencies in editable mode (dev extras included)
RUN pip install --no-cache-dir -e ".[dev]"

# Mount source code at runtime for live development
# Default command runs the app in windowed mode
ENV PYTHONUNBUFFERED=1
ENV TERM=xterm-256color

CMD ["python", "-m", "src.main", "--config", "./cyberdeck.yaml.example", "--windowed"]
