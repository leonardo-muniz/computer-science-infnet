FROM python:3.14-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --system app && useradd --system --gid app --home-dir /app app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .
RUN mkdir -p /app/logs && chown -R app:app /app
USER app
ENTRYPOINT ["python", "-m", "assessment"]
CMD ["--mode", "parallel", "--samples", "2000000", "--workers", "4", "--n-tasks", "16", "--chunk-size", "125000", "--log-file", "/app/logs/docker.jsonl"]

