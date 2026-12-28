# Digest-pinned base (manifest list for python:3.12-slim, 2026-12-23 build);
# bump deliberately, e.g. via Dependabot's docker ecosystem.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

COPY pyproject.toml README.md ./
COPY src ./src
# Runtime dependencies are declared (versioned) in pyproject.toml; do not
# add unpinned extras here (audit low, Round 15).
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)" || exit 1
CMD ["uvicorn", "crochet_checker.web.app:app", "--host", "0.0.0.0", "--port", "8000"]
