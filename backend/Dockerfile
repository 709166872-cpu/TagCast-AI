FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/uploads && \
    chmod +x /app/entrypoint.sh

EXPOSE 8000

# Use entrypoint to run migrations before starting the server
ENTRYPOINT ["/app/entrypoint.sh"]
