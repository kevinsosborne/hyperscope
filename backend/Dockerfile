FROM python:3.13-slim

WORKDIR /app

# System deps for lxml + httpx ssl + sqlite cli (optional)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libxml2-dev libxslt1-dev sqlite3 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# SQLite atlas pre-seeded into the image. Cloud Run is stateless across
# instances so writes won't persist — for demo this is fine since the demo
# uses pre-cached data.
RUN test -f data/atlas.sqlite || echo "WARNING: atlas.sqlite not in image"

ENV PORT=8080
EXPOSE 8080

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
