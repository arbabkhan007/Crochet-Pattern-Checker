FROM python:3.12-slim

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
CMD ["uvicorn", "crochet_checker.web.app:app", "--host", "0.0.0.0", "--port", "8000"]
