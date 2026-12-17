FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Run as a non-root user; /srv stays writable for pytest and hypothesis caches
RUN useradd --system --uid 10001 app && chown -R app /srv
USER app
# Overload gives a fast 503 instead of collapse (PRD v1 8.4); access logs come from the app as JSON
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", \
     "--limit-concurrency", "2000", "--backlog", "2048", "--timeout-keep-alive", "5", "--no-access-log", "--no-server-header"]
