-- News articles ingested via Google News RSS, per-facility and per-county.
-- Run with: sqlite3 backend/data/atlas.sqlite < migrations/003_news.sql

CREATE TABLE IF NOT EXISTS news_articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER REFERENCES facilities(id),
    county TEXT,
    title TEXT NOT NULL,
    source TEXT,
    url TEXT NOT NULL UNIQUE,
    published_date TEXT,
    snippet TEXT,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_news_facility ON news_articles(facility_id);
CREATE INDEX IF NOT EXISTS idx_news_county ON news_articles(county);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_articles(published_date);
