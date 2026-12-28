FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    MCP_AUTH_MODE=jwt \
    MCP_BACKEND=bigquery

WORKDIR /app

COPY server/requirements-cloud.txt ./requirements-cloud.txt
RUN pip install --no-cache-dir -r requirements-cloud.txt

COPY server/ ./server/
COPY dist/ ./dist/

# Run as non-root user
RUN useradd --create-home --shell /usr/sbin/nologin appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

CMD ["sh", "-c", "uvicorn server.http_app:app --host 0.0.0.0 --port ${PORT}"]
